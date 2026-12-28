package com.golfswing.infra.local;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import com.golfswing.infra.queue.ReceivedMessage;
import com.golfswing.infra.queue.ResultEventSource;

/** In-memory stand-in for golf-analysis-result-events. Messages are S3 event JSON, same as in AWS. */
@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
public class LocalResultEventSource implements ResultEventSource {

    private final LinkedBlockingQueue<ReceivedMessage> queue = new LinkedBlockingQueue<>();

    public void send(String body) {
        String id = UUID.randomUUID().toString();
        queue.add(new ReceivedMessage(id, body, id));
    }

    @Override
    public List<ReceivedMessage> receive() {
        List<ReceivedMessage> out = new ArrayList<>();
        try {
            ReceivedMessage first = queue.poll(1, TimeUnit.SECONDS);
            if (first == null) {
                return out;
            }
            out.add(first);
            queue.drainTo(out, 9);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        return out;
    }

    @Override
    public void delete(ReceivedMessage message) {
        // already removed by receive()
    }
}
