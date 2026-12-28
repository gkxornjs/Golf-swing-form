package com.golfswing.analysis;

import java.time.Clock;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Optional;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import com.golfswing.analysis.web.RequestAnalysisRequest;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.infra.queue.AnalysisRequestPublisher;
import com.golfswing.infra.storage.ObjectStorage;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.user.CurrentUser;
import com.golfswing.video.SwingVideo;
import com.golfswing.video.SwingVideoRepository;

/**
 * POST /videos/{videoId}/analyses (openapi.yaml requestAnalysis):
 * video 404 -> handedness default -> baseline 422 checks -> HeadObject 409 -> UPLOADED -> PENDING (committed)
 * -> SQS publish -> PROCESSING. Same video + settings in progress -> that analysis (200).
 */
@Service
public class AnalysisRequestService {

    private static final Logger log = LoggerFactory.getLogger(AnalysisRequestService.class);

    private final SwingVideoRepository videos;
    private final AnalysisJobRepository jobs;
    private final AnalysisResultRepository results;
    private final AnalysisResultIngestionService ingestion;
    private final AnalysisRequestMessageFactory messageFactory;
    private final AnalysisRequestPublisher publisher;
    private final ObjectStorage storage;
    private final CurrentUser currentUser;
    private final TransactionTemplate tx;
    private final Clock clock;

    public AnalysisRequestService(SwingVideoRepository videos, AnalysisJobRepository jobs,
                                  AnalysisResultRepository results, AnalysisResultIngestionService ingestion,
                                  AnalysisRequestMessageFactory messageFactory, AnalysisRequestPublisher publisher,
                                  ObjectStorage storage, CurrentUser currentUser, TransactionTemplate tx, Clock clock) {
        this.videos = videos;
        this.jobs = jobs;
        this.results = results;
        this.ingestion = ingestion;
        this.messageFactory = messageFactory;
        this.publisher = publisher;
        this.storage = storage;
        this.currentUser = currentUser;
        this.tx = tx;
        this.clock = clock;
    }

    public record Outcome(AnalysisJob job, boolean created) {
    }

    public Outcome requestAnalysis(UUID videoId, RequestAnalysisRequest request) {
        UUID userId = currentUser.id();
        SwingVideo video = videos.findByIdAndUserId(videoId, userId)
                .orElseThrow(() -> new ApiException(ErrorCode.VIDEO_NOT_FOUND));

        Handedness handedness = request.handedness() != null ? request.handedness() : currentUser.defaultHandedness();
        UUID baselineId = request.baselineAnalysisId() == null ? null : UUID.fromString(request.baselineAnalysisId());
        if (baselineId != null) {
            validateBaseline(baselineId, userId, request.cameraView());
        }

        Optional<Long> size = storage.headContentLength(video.getS3Key());
        if (size.isEmpty() || size.get() != video.getFileSizeBytes()) {
            throw new ApiException(ErrorCode.UPLOAD_NOT_FOUND);
        }

        Outcome outcome = createOrFindInProgress(videoId, request.cameraView(), request.clubType(), handedness, baselineId);
        if (!outcome.created()) {
            return outcome;
        }

        AnalysisJob job = outcome.job();
        String body = messageFactory.build(job, video, size.get(), storage.bucket());
        String messageId;
        try {
            messageId = publisher.publish(body);
        } catch (RuntimeException e) {
            log.error("SQS publish failed for analysis {}", job.getId(), e);
            ingestion.markFailed(job.getId(), FailureCodes.QUEUE_PUBLISH_FAILED, FailureCodes.QUEUE_PUBLISH_FAILED_MESSAGE, true);
            throw new ApiException(ErrorCode.QUEUE_PUBLISH_FAILED);
        }
        ingestion.markPublished(job.getId(), messageId, now());
        AnalysisJob current = jobs.findById(job.getId()).orElse(job);
        return new Outcome(current, true);
    }

    private Outcome createOrFindInProgress(UUID videoId, CameraView cameraView, ClubType clubType,
                                           Handedness handedness, UUID baselineId) {
        try {
            return tx.execute(status -> {
                Optional<AnalysisJob> existing = jobs.findInProgress(videoId, cameraView, clubType, handedness, baselineId);
                if (existing.isPresent()) {
                    return new Outcome(existing.get(), false);
                }
                Instant now = now();
                SwingVideo video = videos.findById(videoId).orElseThrow(() -> new ApiException(ErrorCode.VIDEO_NOT_FOUND));
                video.markUploaded(now);
                AnalysisJob job = AnalysisJob.pending(UUID.randomUUID(), videoId, cameraView, clubType, handedness,
                        baselineId, now);
                jobs.saveAndFlush(job);
                return new Outcome(job, true);
            });
        } catch (DataIntegrityViolationException e) {
            // Lost a race on ux_analysis_job_in_progress: return the winner
            return jobs.findInProgress(videoId, cameraView, clubType, handedness, baselineId)
                    .map(j -> new Outcome(j, false))
                    .orElseThrow(() -> e);
        }
    }

    /** 422 checks, first violation only (openapi.yaml "baseline 검증"). */
    private void validateBaseline(UUID baselineId, UUID userId, CameraView cameraView) {
        String field = "baselineAnalysisId";
        AnalysisJob baseline = jobs.findForUser(baselineId, userId)
                .orElseThrow(() -> ApiException.field(ErrorCode.BASELINE_NOT_FOUND,
                        ErrorCode.BASELINE_NOT_FOUND.defaultMessage(), field, "내 분석 중 존재하는 분석이어야 합니다."));
        if (baseline.getStatus() != AnalysisStatus.COMPLETED) {
            throw ApiException.field(ErrorCode.BASELINE_NOT_COMPLETED,
                    "비교할 이전 분석이 완료되지 않았습니다. (현재 상태 " + baseline.getStatus() + ")",
                    field, "COMPLETED 상태의 분석이어야 합니다.");
        }
        if (baseline.getCameraView() != cameraView) {
            throw ApiException.field(ErrorCode.BASELINE_VIEW_MISMATCH,
                    "비교할 이전 분석(" + baseline.getCameraView() + ")과 이번 촬영 각도(" + cameraView
                            + ")가 다릅니다. 같은 각도의 분석을 골라 주세요.",
                    field, "cameraView가 " + cameraView + "인 분석이어야 합니다.");
        }
        boolean poseGuaranteed = results.findById(baselineId)
                .map(r -> ResultVersions.hasGuaranteedPose(r.getResultSchemaVersion()))
                .orElse(false);
        if (!poseGuaranteed || storage.headContentLength(S3Keys.poseJson(baselineId)).isEmpty()) {
            throw ApiException.field(ErrorCode.BASELINE_POSE_UNAVAILABLE,
                    ErrorCode.BASELINE_POSE_UNAVAILABLE.defaultMessage(), field,
                    "결과 schemaVersion 0.3.0 이상이고 pose.json이 남아 있는 분석이어야 합니다.");
        }
    }

    private Instant now() {
        return clock.instant().truncatedTo(ChronoUnit.MILLIS);
    }
}
