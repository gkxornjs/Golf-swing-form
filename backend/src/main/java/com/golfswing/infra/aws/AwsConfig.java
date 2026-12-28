package com.golfswing.infra.aws;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import software.amazon.awssdk.http.urlconnection.UrlConnectionHttpClient;
import software.amazon.awssdk.services.s3.S3Client;
import software.amazon.awssdk.services.s3.presigner.S3Presigner;
import software.amazon.awssdk.services.sqs.SqsClient;

/**
 * AWS clients. Region comes from AWS_REGION and credentials from the default chain (EC2 instance role);
 * no access keys are configured (architecture.md 7.1).
 */
@Configuration
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "aws", matchIfMissing = true)
public class AwsConfig {

    @Bean(destroyMethod = "close")
    public S3Client s3Client() {
        return S3Client.builder().httpClientBuilder(UrlConnectionHttpClient.builder()).build();
    }

    @Bean(destroyMethod = "close")
    public S3Presigner s3Presigner() {
        return S3Presigner.create();
    }

    @Bean(destroyMethod = "close")
    public SqsClient sqsClient() {
        // Long polling waits 20 s; keep the socket timeout above that.
        return SqsClient.builder()
                .httpClientBuilder(UrlConnectionHttpClient.builder().socketTimeout(java.time.Duration.ofSeconds(30)))
                .build();
    }
}
