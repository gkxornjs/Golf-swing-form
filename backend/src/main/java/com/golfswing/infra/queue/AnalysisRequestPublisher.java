package com.golfswing.infra.queue;

/** Sends the analysis request message (analysis-request.schema.json) to golf-analysis-request. */
public interface AnalysisRequestPublisher {

    /** @return the SQS MessageId. Throws on failure. */
    String publish(String messageBody);
}
