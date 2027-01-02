package com.golfswing.infra.local;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.time.Duration;
import java.time.temporal.ChronoUnit;
import java.util.UUID;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.infra.storage.S3Keys;

import jakarta.annotation.PreDestroy;

/**
 * Plays the Lambda in local mode: writes pose.json -> detail.json -> result.json (or error.json) under
 * results/{analysisId}/ and enqueues the S3 event, exactly like AWS. Templates are the AI contract examples
 * (copied into the jar at build time).
 */
@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
public class LocalResultSimulator {

    private static final Logger log = LoggerFactory.getLogger(LocalResultSimulator.class);
    private static final String RESULT_TEMPLATE = "contracts/messages/analysis-result.example.json";
    private static final String ERROR_TEMPLATE = "contracts/messages/analysis-error.example.json";

    private final LocalObjectStorage storage;
    private final LocalResultEventSource events;
    private final ObjectMapper mapper;
    private final Clock clock;
    private final ScheduledExecutorService scheduler = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "local-result-simulator");
        t.setDaemon(true);
        return t;
    });

    public LocalResultSimulator(LocalObjectStorage storage, LocalResultEventSource events, ObjectMapper mapper, Clock clock) {
        this.storage = storage;
        this.events = events;
        this.mapper = mapper;
        this.clock = clock;
    }

    public enum Outcome { COMPLETED, FAILED }

    /** Settings echoed into the simulated result (taken from the request message or the job). */
    public record Request(UUID analysisId, UUID videoId, String cameraView, String clubType, String handedness) {
    }

    public void schedule(Request request, Outcome outcome, Duration delay) {
        scheduler.schedule(() -> {
            try {
                simulate(request, outcome);
            } catch (RuntimeException e) {
                log.error("Local result simulation failed for {}", request.analysisId(), e);
            }
        }, delay.toMillis(), TimeUnit.MILLISECONDS);
    }

    public void simulate(Request request, Outcome outcome) {
        if (outcome == Outcome.COMPLETED) {
            injectResult(request.analysisId(), buildResult(request));
        } else {
            injectError(request.analysisId(), buildError(request));
        }
    }

    /** Writes pose.json/detail.json placeholders (if missing), then result.json, then the event. */
    public void injectResult(UUID analysisId, byte[] resultJson) {
        if (storage.headContentLength(S3Keys.poseJson(analysisId)).isEmpty()) {
            storage.put(S3Keys.poseJson(analysisId), placeholder("pose", analysisId));
        }
        if (storage.headContentLength(S3Keys.detailJson(analysisId)).isEmpty()) {
            storage.put(S3Keys.detailJson(analysisId), placeholder("detail", analysisId));
        }
        String key = S3Keys.resultJson(analysisId);
        storage.put(key, resultJson);
        events.send(S3EventJson.objectCreated(mapper, storage.bucket(), key, resultJson.length));
        log.info("[local] wrote {} and queued its S3 event", key);
    }

    public void injectError(UUID analysisId, byte[] errorJson) {
        String key = S3Keys.errorJson(analysisId);
        storage.put(key, errorJson);
        events.send(S3EventJson.objectCreated(mapper, storage.bucket(), key, errorJson.length));
        log.info("[local] wrote {} and queued its S3 event", key);
    }

    public byte[] buildResult(Request r) {
        ObjectNode result = (ObjectNode) readTemplate(RESULT_TEMPLATE);
        result.put("analysisId", r.analysisId().toString());
        result.put("videoId", r.videoId().toString());
        result.put("cameraView", r.cameraView());
        result.put("clubType", r.clubType());
        ObjectNode handedness = result.putObject("handedness");
        handedness.put("value", r.handedness());
        handedness.put("assumed", false);
        result.put("completedAt", clock.instant().truncatedTo(ChronoUnit.SECONDS).toString());
        ((ObjectNode) result.get("detailRef")).put("key", S3Keys.detailJson(r.analysisId()));
        ((ObjectNode) result.get("poseRef")).put("key", S3Keys.poseJson(r.analysisId()));
        result.remove("baselineComparison");
        return toBytes(result);
    }

    public byte[] buildError(Request r) {
        ObjectNode error = (ObjectNode) readTemplate(ERROR_TEMPLATE);
        error.put("analysisId", r.analysisId().toString());
        error.put("videoId", r.videoId().toString());
        error.put("occurredAt", clock.instant().truncatedTo(ChronoUnit.SECONDS).toString());
        return toBytes(error);
    }

    private byte[] placeholder(String kind, UUID analysisId) {
        ObjectNode node = mapper.createObjectNode();
        node.put("$comment", "local placeholder " + kind + ".json (not AI output)");
        node.put("analysisId", analysisId.toString());
        return toBytes(node);
    }

    private JsonNode readTemplate(String path) {
        try (InputStream in = new ClassPathResource(path).getInputStream()) {
            return mapper.readTree(in);
        } catch (IOException e) {
            throw new UncheckedIOException("Missing template " + path + " (copied from ../contracts at build time)", e);
        }
    }

    private byte[] toBytes(JsonNode node) {
        return node.toString().getBytes(StandardCharsets.UTF_8);
    }

    @PreDestroy
    void shutdown() {
        scheduler.shutdownNow();
    }
}
