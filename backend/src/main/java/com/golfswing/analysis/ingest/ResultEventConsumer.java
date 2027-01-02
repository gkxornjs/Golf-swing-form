package com.golfswing.analysis.ingest;

import java.time.Duration;
import java.util.List;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;

import com.golfswing.infra.queue.ReceivedMessage;
import com.golfswing.infra.queue.ResultEventSource;

/**
 * Long-polls golf-analysis-result-events on one virtual thread (erd.md "ResultEventConsumer").
 * A message is deleted only after its DB change is committed; on error it stays and comes back after the
 * visibility timeout (60 s), going to the DLQ after 5 receives.
 */
@Component
@ConditionalOnProperty(name = "app.result-consumer.enabled", havingValue = "true", matchIfMissing = true)
public class ResultEventConsumer implements SmartLifecycle {

    private static final Logger log = LoggerFactory.getLogger(ResultEventConsumer.class);
    private static final Duration ERROR_BACKOFF = Duration.ofSeconds(5);
    private static final Duration STOP_WAIT = Duration.ofSeconds(25);

    private final ResultEventSource source;
    private final ResultEventProcessor processor;

    private volatile boolean running;
    private Thread worker;

    public ResultEventConsumer(ResultEventSource source, ResultEventProcessor processor) {
        this.source = source;
        this.processor = processor;
    }

    @Override
    public synchronized void start() {
        if (running) {
            return;
        }
        running = true;
        worker = Thread.ofVirtual().name("result-event-consumer").start(this::loop);
        log.info("Result event consumer started");
    }

    @Override
    public synchronized void stop() {
        running = false;
        if (worker != null) {
            try {
                // Let the current batch finish (a receive can block up to 20 s)
                if (!worker.join(STOP_WAIT)) {
                    worker.interrupt();
                }
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        log.info("Result event consumer stopped");
    }

    @Override
    public boolean isRunning() {
        return running;
    }

    private void loop() {
        while (running) {
            try {
                pollOnce();
            } catch (RuntimeException e) {
                log.warn("Result queue receive failed, retrying in {}", ERROR_BACKOFF, e);
                sleep(ERROR_BACKOFF);
            }
        }
    }

    /** One receive + process batch. Visible for tests. */
    public int pollOnce() {
        List<ReceivedMessage> messages = source.receive();
        int deleted = 0;
        for (ReceivedMessage message : messages) {
            if (handle(message)) {
                deleted++;
            }
        }
        return deleted;
    }

    private boolean handle(ReceivedMessage message) {
        try {
            processor.process(message.body());
        } catch (RuntimeException e) {
            log.warn("Result event {} not processed, will be retried after visibility timeout", message.messageId(), e);
            return false;
        }
        try {
            source.delete(message);
            return true;
        } catch (RuntimeException e) {
            // Processing is idempotent; a redelivery is harmless.
            log.warn("Result event {} processed but delete failed", message.messageId(), e);
            return false;
        }
    }

    private static void sleep(Duration d) {
        try {
            Thread.sleep(d);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
