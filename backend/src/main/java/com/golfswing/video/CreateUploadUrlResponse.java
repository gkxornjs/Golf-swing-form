package com.golfswing.video;

import java.time.Instant;
import java.util.Map;
import java.util.UUID;

public record CreateUploadUrlResponse(
        UUID videoId,
        String uploadUrl,
        String uploadMethod,
        Map<String, String> uploadHeaders,
        long contentLength,
        Instant expiresAt) {
}
