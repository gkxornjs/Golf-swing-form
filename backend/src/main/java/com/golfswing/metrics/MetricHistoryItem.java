package com.golfswing.metrics;

import java.time.Instant;
import java.util.UUID;

import com.fasterxml.jackson.databind.JsonNode;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;

/** openapi.yaml MetricHistoryItem. {@code check} is the checks[] entry as stored. */
public record MetricHistoryItem(
        UUID analysisId,
        UUID videoId,
        CameraView cameraView,
        ClubType clubType,
        String resultSchemaVersion,
        String rulesVersion,
        String rulesLine,
        Instant requestedAt,
        Instant completedAt,
        JsonNode check) {
}
