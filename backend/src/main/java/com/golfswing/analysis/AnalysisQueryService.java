package com.golfswing.analysis;

import java.sql.ResultSet;
import java.sql.SQLException;
import java.sql.Timestamp;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.analysis.web.AnalysisFailureDto;
import com.golfswing.analysis.web.AnalysisListItem;
import com.golfswing.analysis.web.AnalysisListSummary;
import com.golfswing.analysis.web.AnalysisPage;
import com.golfswing.analysis.web.AnalysisResultResponse;
import com.golfswing.analysis.web.AnalysisStatusResponse;
import com.golfswing.common.config.AppProperties;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.infra.storage.ObjectStorage;
import com.golfswing.infra.storage.PresignedUrl;
import com.golfswing.user.CurrentUser;
import com.golfswing.video.SwingVideo;
import com.golfswing.video.SwingVideoRepository;

/** Read side: status, result, list (openapi.yaml analyses tag). */
@Service
public class AnalysisQueryService {

    private final AnalysisJobRepository jobs;
    private final AnalysisResultRepository results;
    private final SwingVideoRepository videos;
    private final ObjectStorage storage;
    private final CurrentUser currentUser;
    private final AppProperties props;
    private final NamedParameterJdbcTemplate jdbc;
    private final ObjectMapper mapper;
    private final ListSummaryMapper summaryMapper;

    public AnalysisQueryService(AnalysisJobRepository jobs, AnalysisResultRepository results,
                                SwingVideoRepository videos, ObjectStorage storage, CurrentUser currentUser,
                                AppProperties props, NamedParameterJdbcTemplate jdbc, ObjectMapper mapper,
                                ListSummaryMapper summaryMapper) {
        this.jobs = jobs;
        this.results = results;
        this.videos = videos;
        this.storage = storage;
        this.currentUser = currentUser;
        this.props = props;
        this.jdbc = jdbc;
        this.mapper = mapper;
        this.summaryMapper = summaryMapper;
    }

    @Transactional(readOnly = true)
    public AnalysisStatusResponse getStatus(UUID analysisId) {
        return AnalysisStatusResponse.of(findJob(analysisId));
    }

    @Transactional(readOnly = true)
    public AnalysisResultResponse getResult(UUID analysisId) {
        AnalysisJob job = findJob(analysisId);
        if (job.getStatus() != AnalysisStatus.COMPLETED) {
            throw new ApiException(ErrorCode.ANALYSIS_NOT_COMPLETED,
                    "분석이 아직 완료되지 않았습니다. (현재 상태 " + job.getStatus() + ")");
        }
        AnalysisResultEntity result = results.findById(analysisId)
                .orElseThrow(() -> new IllegalStateException("COMPLETED analysis without result row: " + analysisId));
        SwingVideo video = videos.findById(job.getVideoId())
                .orElseThrow(() -> new IllegalStateException("Analysis without video: " + analysisId));

        PresignedUrl detail = storage.presignGet(result.getDetailS3Key(), props.s3().presignResultGetTtl());
        boolean videoAvailable = storage.headContentLength(video.getS3Key()).isPresent();
        PresignedUrl userVideo = videoAvailable
                ? storage.presignGet(video.getS3Key(), props.s3().presignVideoGetTtl())
                : null;

        return new AnalysisResultResponse(job.getId(), job.getVideoId(), job.getStatus(), job.getCameraView(),
                job.getClubType(), job.getHandedness(), job.getBaselineAnalysisId(), result.getResultSchemaVersion(),
                ResultVersions.rulesLine(result.getRulesVersion()), result.getResultJson(), detail, videoAvailable,
                userVideo, job.getRequestedAt(), job.getCompletedAt());
    }

    public record ListFilter(AnalysisStatus status, CameraView cameraView, ClubType clubType, String rulesLine,
                             int page, int size) {
    }

    /** erd.md design decision 8 list query; requested_at DESC fixed (no score sorting). */
    @Transactional(readOnly = true)
    public AnalysisPage list(ListFilter f) {
        MapSqlParameterSource params = new MapSqlParameterSource()
                .addValue("userId", currentUser.id())
                .addValue("status", f.status() == null ? null : f.status().name())
                .addValue("cameraView", f.cameraView() == null ? null : f.cameraView().name())
                .addValue("clubType", f.clubType() == null ? null : f.clubType().name())
                .addValue("rulesLine", f.rulesLine())
                .addValue("limit", f.size())
                .addValue("offset", (long) f.page() * f.size());

        String where = """
                FROM analysis_job j
                JOIN swing_video v ON v.video_id = j.video_id
                LEFT JOIN analysis_result r ON r.analysis_id = j.analysis_id
                WHERE v.user_id = :userId
                  AND (CAST(:status AS varchar) IS NULL OR j.status = CAST(:status AS varchar))
                  AND (CAST(:cameraView AS varchar) IS NULL OR j.camera_view = CAST(:cameraView AS varchar))
                  AND (CAST(:clubType AS varchar) IS NULL OR j.club_type = CAST(:clubType AS varchar))
                  AND (CAST(:rulesLine AS varchar) IS NULL OR r.rules_version LIKE CAST(:rulesLine AS varchar) || '.%')
                """;

        Long total = jdbc.queryForObject("SELECT count(*) " + where, params, Long.class);
        long totalElements = total == null ? 0 : total;

        List<AnalysisListItem> items = jdbc.query("""
                SELECT j.analysis_id, j.video_id, j.status, j.camera_view, j.club_type, j.handedness,
                       j.baseline_analysis_id, j.failure_code, j.failure_message, j.failure_retryable,
                       j.requested_at, j.completed_at,
                       r.result_schema_version, r.rules_version,
                       CAST(r.result_json -> 'summary' AS text) AS summary_json
                """ + where + """
                ORDER BY j.requested_at DESC, j.analysis_id
                LIMIT :limit OFFSET :offset
                """, params, (rs, i) -> mapListRow(rs));

        int totalPages = (int) ((totalElements + f.size() - 1) / f.size());
        return new AnalysisPage(items, f.page(), f.size(), totalElements, totalPages);
    }

    private AnalysisListItem mapListRow(ResultSet rs) throws SQLException {
        AnalysisStatus status = AnalysisStatus.valueOf(rs.getString("status"));
        String rulesVersion = rs.getString("rules_version");
        String rulesLine = ResultVersions.rulesLine(rulesVersion);
        AnalysisListSummary summary = null;
        if (status == AnalysisStatus.COMPLETED && rulesVersion != null) {
            summary = summaryMapper.toListSummary(rulesLine, parse(rs.getString("summary_json")));
        }
        Boolean retryable = (Boolean) rs.getObject("failure_retryable");
        return new AnalysisListItem(
                rs.getObject("analysis_id", UUID.class),
                rs.getObject("video_id", UUID.class),
                status,
                CameraView.valueOf(rs.getString("camera_view")),
                ClubType.valueOf(rs.getString("club_type")),
                Handedness.valueOf(rs.getString("handedness")),
                rs.getObject("baseline_analysis_id", UUID.class),
                status == AnalysisStatus.COMPLETED ? rs.getString("result_schema_version") : null,
                status == AnalysisStatus.COMPLETED ? rulesVersion : null,
                status == AnalysisStatus.COMPLETED ? rulesLine : null,
                summary,
                AnalysisFailureDto.of(status, rs.getString("failure_code"), rs.getString("failure_message"), retryable),
                toInstant(rs.getTimestamp("requested_at")),
                toInstant(rs.getTimestamp("completed_at")));
    }

    private JsonNode parse(String json) {
        if (json == null) {
            return null;
        }
        try {
            return mapper.readTree(json);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("Stored summary is not JSON", e);
        }
    }

    private static Instant toInstant(Timestamp ts) {
        return ts == null ? null : ts.toInstant();
    }

    private AnalysisJob findJob(UUID analysisId) {
        return jobs.findForUser(analysisId, currentUser.id())
                .orElseThrow(() -> new ApiException(ErrorCode.ANALYSIS_NOT_FOUND));
    }
}
