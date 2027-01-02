package com.golfswing.video;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;

/**
 * openapi.yaml CreateUploadUrlRequest. contentType allow-list and the 200MiB cap are checked in the service
 * so they get their own codes (UNSUPPORTED_CONTENT_TYPE, FILE_TOO_LARGE). Unknown fields are ignored.
 */
public record CreateUploadUrlRequest(
        @NotNull(message = "필수 값입니다.") @Size(max = 255, message = "255자 이하여야 합니다.") String fileName,
        @NotBlank(message = "필수 값입니다.") String contentType,
        @NotNull(message = "필수 값입니다.") @Min(value = 1, message = "1 이상이어야 합니다.") Long contentLength) {
}
