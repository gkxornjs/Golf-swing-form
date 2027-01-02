package com.golfswing.analysis.web;

import java.time.Instant;
import java.util.UUID;

import com.fasterxml.jackson.databind.JsonNode;
import com.golfswing.analysis.AnalysisStatus;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.analysis.Handedness;
import com.golfswing.infra.storage.PresignedUrl;

/** openapi.yaml AnalysisResult. {@code result} is result.json as stored, not interpreted. */
public record AnalysisResultResponse(
        UUID analysisId,
        UUID videoId,
        AnalysisStatus status,
        CameraView cameraView,
        ClubType clubType,
        Handedness handedness,
        UUID baselineAnalysisId,
        String resultSchemaVersion,
        String rulesLine,
        JsonNode result,
        PresignedUrl detail,
        boolean videoAvailable,
        PresignedUrl userVideo,
        Instant requestedAt,
        Instant completedAt) {
}
