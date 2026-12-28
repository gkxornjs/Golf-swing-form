package com.golfswing.analysis;

/** Backend-only failure codes (openapi.yaml AnalysisFailureCode x-backend-only-codes) and their messages. */
public final class FailureCodes {

    public static final String ANALYSIS_TIMEOUT = "ANALYSIS_TIMEOUT";
    public static final String QUEUE_PUBLISH_FAILED = "QUEUE_PUBLISH_FAILED";
    public static final String RESULT_INVALID = "RESULT_INVALID";

    public static final String ANALYSIS_TIMEOUT_MESSAGE =
            "분석 시간이 초과되었습니다. 같은 영상으로 다시 분석을 요청해 주세요.";
    public static final String QUEUE_PUBLISH_FAILED_MESSAGE =
            "분석 요청을 보내지 못했습니다. 같은 영상으로 다시 분석을 요청해 주세요.";
    public static final String RESULT_INVALID_MESSAGE =
            "분석 결과를 처리하지 못했습니다. 영상을 다시 촬영해 업로드해 주세요.";

    private FailureCodes() {
    }
}
