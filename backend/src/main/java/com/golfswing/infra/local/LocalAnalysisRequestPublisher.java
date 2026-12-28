package com.golfswing.infra.local;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.common.config.AppProperties;
import com.golfswing.infra.queue.AnalysisRequestPublisher;

/**
 * Local stand-in for SQS SendMessage: logs the message, keeps it in memory, and (app.local.auto-result)
 * asks the simulator to produce a result after a delay so the frontend sees PROCESSING -> COMPLETED.
 */
@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
public class LocalAnalysisRequestPublisher implements AnalysisRequestPublisher {

    private static final Logger log = LoggerFactory.getLogger(LocalAnalysisRequestPublisher.class);
    private static final int KEEP = 50;

    private final List<String> sent = new ArrayList<>();
    private final ObjectMapper mapper;
    private final LocalResultSimulator simulator;
    private final AppProperties.Local local;

    public LocalAnalysisRequestPublisher(ObjectMapper mapper, LocalResultSimulator simulator, AppProperties props) {
        this.mapper = mapper;
        this.simulator = simulator;
        this.local = props.local();
    }

    @Override
    public synchronized String publish(String messageBody) {
        String messageId = UUID.randomUUID().toString();
        log.info("[local] SQS SendMessage golf-analysis-request id={} body={}", messageId, messageBody);
        sent.add(messageBody);
        if (sent.size() > KEEP) {
            sent.remove(0);
        }
        if (local.autoResult() != AppProperties.AutoResult.NONE) {
            simulator.schedule(toSimulatorRequest(messageBody),
                    local.autoResult() == AppProperties.AutoResult.COMPLETED
                            ? LocalResultSimulator.Outcome.COMPLETED : LocalResultSimulator.Outcome.FAILED,
                    local.autoResultDelay());
        }
        return messageId;
    }

    public synchronized List<String> sentMessages() {
        return List.copyOf(sent);
    }

    public synchronized void clear() {
        sent.clear();
    }

    private LocalResultSimulator.Request toSimulatorRequest(String body) {
        try {
            JsonNode m = mapper.readTree(body);
            return new LocalResultSimulator.Request(
                    UUID.fromString(m.path("analysisId").asText()),
                    UUID.fromString(m.path("videoId").asText()),
                    m.path("cameraView").asText(),
                    m.path("clubType").asText(),
                    m.path("handedness").path("user").asText());
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }
}
