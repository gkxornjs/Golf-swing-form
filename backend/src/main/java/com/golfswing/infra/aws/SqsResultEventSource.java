package com.golfswing.infra.aws;

import java.util.List;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import com.golfswing.common.config.AppProperties;
import com.golfswing.infra.queue.ReceivedMessage;
import com.golfswing.infra.queue.ResultEventSource;

import software.amazon.awssdk.services.sqs.SqsClient;
import software.amazon.awssdk.services.sqs.model.DeleteMessageRequest;
import software.amazon.awssdk.services.sqs.model.ReceiveMessageRequest;

@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "aws", matchIfMissing = true)
public class SqsResultEventSource implements ResultEventSource {

    private static final int WAIT_SECONDS = 20;
    private static final int MAX_MESSAGES = 10;

    private final SqsClient sqs;
    private final String queueUrl;

    public SqsResultEventSource(SqsClient sqs, AppProperties props) {
        this.sqs = sqs;
        this.queueUrl = props.sqs().analysisResultEventsQueueUrl();
    }

    @Override
    public List<ReceivedMessage> receive() {
        return sqs.receiveMessage(ReceiveMessageRequest.builder()
                        .queueUrl(queueUrl)
                        .waitTimeSeconds(WAIT_SECONDS)
                        .maxNumberOfMessages(MAX_MESSAGES)
                        .build())
                .messages().stream()
                .map(m -> new ReceivedMessage(m.messageId(), m.body(), m.receiptHandle()))
                .toList();
    }

    @Override
    public void delete(ReceivedMessage message) {
        sqs.deleteMessage(DeleteMessageRequest.builder()
                .queueUrl(queueUrl)
                .receiptHandle(message.receiptHandle())
                .build());
    }
}
