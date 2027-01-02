package com.golfswing.analysis.web;

import com.golfswing.analysis.AnalysisJob;
import com.golfswing.analysis.AnalysisStatus;

/** openapi.yaml AnalysisFailure (field names follow AI error.json). */
public record AnalysisFailureDto(String errorCode, String message, boolean retryable) {

    public static AnalysisFailureDto of(AnalysisJob job) {
        return of(job.getStatus(), job.getFailureCode(), job.getFailureMessage(), job.getFailureRetryable());
    }

    public static AnalysisFailureDto of(AnalysisStatus status, String code, String message, Boolean retryable) {
        if (status != AnalysisStatus.FAILED || code == null) {
            return null;
        }
        return new AnalysisFailureDto(code, message == null ? "" : message, Boolean.TRUE.equals(retryable));
    }
}
