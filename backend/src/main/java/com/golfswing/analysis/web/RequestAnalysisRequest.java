package com.golfswing.analysis.web;

import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.analysis.Handedness;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;

/** openapi.yaml RequestAnalysisRequest. baselineAnalysisId null = omitted. */
public record RequestAnalysisRequest(
        @NotNull(message = "필수 값입니다.") CameraView cameraView,
        @NotNull(message = "필수 값입니다.") ClubType clubType,
        Handedness handedness,
        @Pattern(regexp = "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
                message = "소문자 UUID 형식이어야 합니다.") String baselineAnalysisId) {
}
