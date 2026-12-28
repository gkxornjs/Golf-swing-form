package com.golfswing.infra.aws;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import com.golfswing.common.config.AppProperties;
import com.golfswing.infra.queue.AnalysisRequestPublisher;

import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.SendMessageRequest;

@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "aws", matchIfMissing = true)
public class SqsAnalysisRequestPublisher implements AnalysisRequestPublisher {

    private final SqsClient sqs;
    private final String queueUrl;

    public SqsAnalysisRequestPublisher(SqsClient sqs, AppProperties props) {
        this.sqs = sqs;
        this.queueUrl = props.sqs().analysisRequestQueueUrl();
    }

    @Override
    public String publish(String messageBody) {
        // Message body only; MessageAttributes are not used (analysis-request.schema.json $comment).
        return sqs.sendMessage(SendMessageRequest.builder().queueUrl(queueUrl).messageBody(messageBody).build())
                .messageId();
    }
}
