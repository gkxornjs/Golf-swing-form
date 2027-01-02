package com.golfswing.common.config;

import java.util.ArrayList;
import java.util.List;

import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

import jakarta.annotation.PostConstruct;

/**
 * Refuses to start the prod profile with missing settings
 * (openapi.yaml: "운영 프로필(prod)에서 APP_ORIGIN_VERIFY_SECRET이 비어 있으면 서버가 기동하지 않는다").
 */
@Component
@Profile("prod")
public class ProdStartupGuard {

    private final AppProperties props;

    public ProdStartupGuard(AppProperties props) {
        this.props = props;
    }

    @PostConstruct
    void check() {
        List<String> missing = new ArrayList<>();
        if (isBlank(props.apiKey())) missing.add("APP_API_KEY");
        if (isBlank(props.originVerifySecret())) missing.add("APP_ORIGIN_VERIFY_SECRET");
        if (isBlank(props.s3().bucket())) missing.add("APP_S3_BUCKET");
        if (isBlank(props.sqs().analysisRequestQueueUrl())) missing.add("APP_SQS_ANALYSIS_REQUEST_QUEUE_URL");
        if (isBlank(props.sqs().analysisResultEventsQueueUrl())) missing.add("APP_SQS_ANALYSIS_RESULT_EVENTS_QUEUE_URL");
        if (!missing.isEmpty()) {
            throw new IllegalStateException("prod profile requires environment variables: " + missing);
        }
        if (props.infraMode() != AppProperties.InfraMode.AWS) {
            throw new IllegalStateException("prod profile must use app.infra-mode=aws");
        }
    }

    private static boolean isBlank(String s) {
        return s == null || s.isBlank();
    }
}
