package com.golfswing.infra.storage;

import java.util.Locale;
import java.util.Optional;
import java.util.UUID;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Key rules from contracts/storage/s3-keys.md 2. UUIDs are lowercase (UUID.toString()). */
public final class S3Keys {

    public static final String CONTENT_TYPE_MP4 = "video/mp4";
    public static final String CONTENT_TYPE_QUICKTIME = "video/quicktime";

    private static final Pattern RESULT_EVENT_KEY = Pattern.compile(
            "^results/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/(result|error)\\.json$");

    private S3Keys() {
    }

    public static Optional<String> extensionFor(String contentType) {
        if (contentType == null) {
            return Optional.empty();
        }
        return switch (contentType) {
            case CONTENT_TYPE_MP4 -> Optional.of("mp4");
            case CONTENT_TYPE_QUICKTIME -> Optional.of("mov");
            default -> Optional.empty();
        };
    }

    public static String upload(UUID userId, UUID videoId, String contentType) {
        String ext = extensionFor(contentType)
                .orElseThrow(() -> new IllegalArgumentException("Unsupported content type: " + contentType));
        return "uploads/" + userId + "/" + videoId + "." + ext;
    }

    public static String resultPrefix(UUID analysisId) {
        return "results/" + analysisId + "/";
    }

    public static String resultJson(UUID analysisId) {
        return resultPrefix(analysisId) + "result.json";
    }

    public static String errorJson(UUID analysisId) {
        return resultPrefix(analysisId) + "error.json";
    }

    public static String detailJson(UUID analysisId) {
        return resultPrefix(analysisId) + "detail.json";
    }

    public static String poseJson(UUID analysisId) {
        return resultPrefix(analysisId) + "pose.json";
    }

    public enum ResultFileKind { RESULT, ERROR }

    public record ResultEventKey(UUID analysisId, ResultFileKind kind) {
    }

    /** Parses results/{uuid}/(result|error).json; anything else is empty. */
    public static Optional<ResultEventKey> parseResultEventKey(String key) {
        if (key == null) {
            return Optional.empty();
        }
        Matcher m = RESULT_EVENT_KEY.matcher(key);
        if (!m.matches()) {
            return Optional.empty();
        }
        ResultFileKind kind = ResultFileKind.valueOf(m.group(2).toUpperCase(Locale.ROOT));
        return Optional.of(new ResultEventKey(UUID.fromString(m.group(1)), kind));
    }
}
