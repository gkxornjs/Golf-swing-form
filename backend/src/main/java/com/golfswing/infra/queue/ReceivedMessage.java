package com.golfswing.infra.queue;

public record ReceivedMessage(String messageId, String body, String receiptHandle) {
}
