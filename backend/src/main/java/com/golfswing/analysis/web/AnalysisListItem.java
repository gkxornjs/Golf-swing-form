package com.golfswing.analysis.web;

import java.time.Instant;
import java.util.UUID;

import com.golfswing.analysis.AnalysisStatus;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.analysis.Handedness;

/** openapi.yaml AnalysisListItem. */
public record AnalysisListItem(
        UUID analysisId,
        UUID videoId,
        AnalysisStatus status,
        CameraView cameraView,
        ClubType clubType,
        Handedness handedness,
        UUID baselineAnalysisId,
        String resultSchemaVersion,
        String rulesVersion,
        String rulesLine,
        AnalysisListSummary summary,
        AnalysisFailureDto failure,
        Instant requestedAt,
        Instant completedAt) {
}
