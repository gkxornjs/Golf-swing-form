package com.golfswing.analysis;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface AnalysisJobRepository extends JpaRepository<AnalysisJob, UUID> {

    /** A job that belongs to the user (through its video). */
    @Query("""
            select j from AnalysisJob j
            where j.id = :id
              and exists (select v.id from SwingVideo v where v.id = j.videoId and v.userId = :userId)
            """)
    Optional<AnalysisJob> findForUser(@Param("id") UUID id, @Param("userId") UUID userId);

    /** In-progress job with the same video + settings (ux_analysis_job_in_progress, NULLS NOT DISTINCT). */
    default Optional<AnalysisJob> findInProgress(UUID videoId, CameraView cameraView, ClubType clubType,
                                                 Handedness handedness, UUID baselineId) {
        return baselineId == null
                ? findInProgressWithoutBaseline(videoId, cameraView, clubType, handedness)
                : findInProgressWithBaseline(videoId, cameraView, clubType, handedness, baselineId);
    }

    @Query("""
            select j from AnalysisJob j
            where j.videoId = :videoId
              and j.cameraView = :cameraView
              and j.clubType = :clubType
              and j.handedness = :handedness
              and j.baselineAnalysisId is null
              and j.status in (com.golfswing.analysis.AnalysisStatus.PENDING, com.golfswing.analysis.AnalysisStatus.PROCESSING)
            """)
    Optional<AnalysisJob> findInProgressWithoutBaseline(@Param("videoId") UUID videoId,
                                                        @Param("cameraView") CameraView cameraView,
                                                        @Param("clubType") ClubType clubType,
                                                        @Param("handedness") Handedness handedness);

    @Query("""
            select j from AnalysisJob j
            where j.videoId = :videoId
              and j.cameraView = :cameraView
              and j.clubType = :clubType
              and j.handedness = :handedness
              and j.baselineAnalysisId = :baselineId
              and j.status in (com.golfswing.analysis.AnalysisStatus.PENDING, com.golfswing.analysis.AnalysisStatus.PROCESSING)
            """)
    Optional<AnalysisJob> findInProgressWithBaseline(@Param("videoId") UUID videoId,
                                                     @Param("cameraView") CameraView cameraView,
                                                     @Param("clubType") ClubType clubType,
                                                     @Param("handedness") Handedness handedness,
                                                     @Param("baselineId") UUID baselineId);

    /** PENDING -> PROCESSING only if still PENDING (erd.md design decision 7). */
    @Modifying(flushAutomatically = true, clearAutomatically = true)
    @Query("""
            update AnalysisJob j
               set j.status = com.golfswing.analysis.AnalysisStatus.PROCESSING,
                   j.publishedAt = :publishedAt,
                   j.sqsMessageId = :messageId,
                   j.version = j.version + 1,
                   j.updatedAt = :publishedAt
             where j.id = :id
               and j.status = com.golfswing.analysis.AnalysisStatus.PENDING
            """)
    int markPublished(@Param("id") UUID id, @Param("messageId") String messageId,
                      @Param("publishedAt") Instant publishedAt);

    @Query("""
            select j.id from AnalysisJob j
            where j.status = com.golfswing.analysis.AnalysisStatus.PROCESSING and j.publishedAt < :cutoff
            """)
    List<UUID> findProcessingPublishedBefore(@Param("cutoff") Instant cutoff);

    @Query("""
            select j.id from AnalysisJob j
            where j.status = com.golfswing.analysis.AnalysisStatus.PENDING and j.requestedAt < :cutoff
            """)
    List<UUID> findPendingRequestedBefore(@Param("cutoff") Instant cutoff);
}
