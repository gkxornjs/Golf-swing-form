package com.golfswing.common.error;

import org.springframework.http.HttpStatus;

/** API error codes (openapi.yaml components.schemas.ErrorCode) with their HTTP status and default message. */
public enum ErrorCode {
    UNAUTHORIZED(HttpStatus.UNAUTHORIZED, "유효한 API 키가 필요합니다."),
    ORIGIN_NOT_VERIFIED(HttpStatus.FORBIDDEN, "허용되지 않은 경로의 요청입니다."),
    VALIDATION_FAILED(HttpStatus.BAD_REQUEST, "요청 형식이 올바르지 않습니다."),
    UNSUPPORTED_CONTENT_TYPE(HttpStatus.BAD_REQUEST, "지원하지 않는 영상 형식입니다. MP4(video/mp4) 또는 MOV(video/quicktime)만 올릴 수 있습니다."),
    FILE_TOO_LARGE(HttpStatus.BAD_REQUEST, "영상 파일은 200MiB(209,715,200바이트) 이하여야 합니다."),
    VIDEO_NOT_FOUND(HttpStatus.NOT_FOUND, "영상을 찾을 수 없습니다."),
    ANALYSIS_NOT_FOUND(HttpStatus.NOT_FOUND, "분석을 찾을 수 없습니다."),
    METRIC_NOT_FOUND(HttpStatus.NOT_FOUND, "지표를 찾을 수 없습니다."),
    UPLOAD_NOT_FOUND(HttpStatus.CONFLICT, "업로드된 영상을 찾을 수 없습니다. 업로드가 끝났는지 확인하세요."),
    BASELINE_NOT_FOUND(HttpStatus.UNPROCESSABLE_ENTITY, "비교할 이전 분석을 찾을 수 없습니다."),
    BASELINE_NOT_COMPLETED(HttpStatus.UNPROCESSABLE_ENTITY, "비교할 이전 분석이 완료되지 않았습니다."),
    BASELINE_VIEW_MISMATCH(HttpStatus.UNPROCESSABLE_ENTITY, "비교할 이전 분석과 이번 촬영 각도가 다릅니다. 같은 각도의 분석을 골라 주세요."),
    BASELINE_POSE_UNAVAILABLE(HttpStatus.UNPROCESSABLE_ENTITY, "비교할 이전 분석의 자세 데이터가 없어 비교할 수 없습니다. 다른 분석을 골라 주세요."),
    ANALYSIS_NOT_COMPLETED(HttpStatus.CONFLICT, "분석이 아직 완료되지 않았습니다."),
    QUEUE_PUBLISH_FAILED(HttpStatus.SERVICE_UNAVAILABLE, "분석 요청을 보내지 못했습니다. 잠시 후 다시 시도해 주세요."),
    INTERNAL_ERROR(HttpStatus.INTERNAL_SERVER_ERROR, "서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."),

    // Not in the contract's ErrorCode enum: requests outside the documented paths/methods (reported as a contract gap).
    NOT_FOUND(HttpStatus.NOT_FOUND, "요청한 경로를 찾을 수 없습니다."),
    METHOD_NOT_ALLOWED(HttpStatus.METHOD_NOT_ALLOWED, "허용되지 않은 메서드입니다.");

    private final HttpStatus status;
    private final String defaultMessage;

    ErrorCode(HttpStatus status, String defaultMessage) {
        this.status = status;
        this.defaultMessage = defaultMessage;
    }

    public HttpStatus status() {
        return status;
    }

    public String defaultMessage() {
        return defaultMessage;
    }
}
