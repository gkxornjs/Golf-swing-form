package com.golfswing.common.config;

import java.time.Duration;
import java.util.List;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Application settings. Environment variable names follow contracts/infra/architecture.md 7.1
 * (mapped explicitly in application.yml, e.g. APP_ANALYSIS_TIMEOUT -> app.analysis-timeout).
 */
@ConfigurationProperties(prefix = "app")
public record AppProperties(
        String apiKey,
        String originVerifySecret,
        S3 s3,
        long uploadMaxBytes,
        Sqs sqs,
        Duration analysisTimeout,
        Duration pendingTimeout,
        List<String> corsAllowedOrigins,
        InfraMode infraMode,
        Local local) {

    public enum InfraMode { AWS, LOCAL }

    public record S3(String bucket, Duration presignPutTtl, Duration presignVideoGetTtl, Duration presignResultGetTtl) {
    }

    public record Sqs(String analysisRequestQueueUrl, String analysisResultEventsQueueUrl) {
    }

    /** Settings used only when infraMode = LOCAL (local profile and tests). */
    public record Local(String storageDir, String publicBaseUrl, AutoResult autoResult, Duration autoResultDelay) {
    }

    public enum AutoResult { COMPLETED, FAILED, NONE }

    public List<String> corsAllowedOriginsOrEmpty() {
        if (corsAllowedOrigins == null) {
            return List.of();
        }
        return corsAllowedOrigins.stream().map(String::trim).filter(s -> !s.isEmpty()).toList();
    }
}
