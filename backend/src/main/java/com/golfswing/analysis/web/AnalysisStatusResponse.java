package com.golfswing.analysis.web;

import java.time.Instant;
import java.util.UUID;

import com.golfswing.analysis.AnalysisJob;
import com.golfswing.analysis.AnalysisStatus;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.analysis.Handedness;

/** openapi.yaml AnalysisStatus (AnalysisSettings + status fields). Nulls are serialized. */
public record AnalysisStatusResponse(
        UUID analysisId,
        UUID videoId,
        CameraView cameraView,
        ClubType clubType,
        Handedness handedness,
        UUID baselineAnalysisId,
        AnalysisStatus status,
        AnalysisFailureDto failure,
        Instant requestedAt,
        Instant publishedAt,
        Instant completedAt) {

    public static AnalysisStatusResponse of(AnalysisJob job) {
        return new AnalysisStatusResponse(job.getId(), job.getVideoId(), job.getCameraView(), job.getClubType(),
                job.getHandedness(), job.getBaselineAnalysisId(), job.getStatus(), AnalysisFailureDto.of(job),
                job.getRequestedAt(), job.getPublishedAt(), job.getCompletedAt());
    }
}
