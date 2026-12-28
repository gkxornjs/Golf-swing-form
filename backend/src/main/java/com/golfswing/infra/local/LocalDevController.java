package com.golfswing.infra.local;

import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Profile;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.golfswing.analysis.AnalysisJob;
import com.golfswing.analysis.AnalysisJobRepository;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;

/**
 * Development-only endpoints (local profile): play the Lambda by hand. Results go through the same path as
 * in AWS (file in storage -> S3 event -> result consumer). Not part of the API contract.
 */
@RestController
@Profile("local")
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
@RequestMapping("/api/v1/dev")
public class LocalDevController {

    private final LocalResultSimulator simulator;
    private final LocalAnalysisRequestPublisher publisher;
    private final AnalysisJobRepository jobs;

    public LocalDevController(LocalResultSimulator simulator, LocalAnalysisRequestPublisher publisher,
                              AnalysisJobRepository jobs) {
        this.simulator = simulator;
        this.publisher = publisher;
        this.jobs = jobs;
    }

    /** Writes a result.json (from the AI example) or error.json (from the AI example) for this analysis. */
    @PostMapping("/analyses/{analysisId}/simulate")
    public ResponseEntity<Map<String, String>> simulate(@PathVariable UUID analysisId,
                                                        @RequestParam(defaultValue = "COMPLETED") LocalResultSimulator.Outcome outcome) {
        AnalysisJob job = jobs.findById(analysisId).orElseThrow(() -> new ApiException(ErrorCode.ANALYSIS_NOT_FOUND));
        simulator.simulate(new LocalResultSimulator.Request(job.getId(), job.getVideoId(), job.getCameraView().name(),
                job.getClubType().name(), job.getHandedness().name()), outcome);
        return accepted(analysisId, outcome.name());
    }

    /** Stores the body as results/{analysisId}/result.json and emits the S3 event. */
    @PostMapping(path = "/analyses/{analysisId}/result", consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<Map<String, String>> injectResult(@PathVariable UUID analysisId, @RequestBody byte[] body) {
        simulator.injectResult(analysisId, body);
        return accepted(analysisId, "result.json");
    }

    /** Stores the body as results/{analysisId}/error.json and emits the S3 event. */
    @PostMapping(path = "/analyses/{analysisId}/error", consumes = MediaType.APPLICATION_JSON_VALUE)
    public ResponseEntity<Map<String, String>> injectError(@PathVariable UUID analysisId, @RequestBody byte[] body) {
        simulator.injectError(analysisId, body);
        return accepted(analysisId, "error.json");
    }

    /** Recent analysis request messages "sent" to SQS. */
    @GetMapping("/sent-messages")
    public List<String> sentMessages() {
        return publisher.sentMessages();
    }

    private static ResponseEntity<Map<String, String>> accepted(UUID analysisId, String what) {
        return ResponseEntity.status(HttpStatus.ACCEPTED).body(Map.of("analysisId", analysisId.toString(), "queued", what));
    }
}
