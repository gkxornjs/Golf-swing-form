package com.golfswing.analysis.ingest;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.Optional;
import java.util.UUID;
import java.util.regex.Pattern;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.analysis.AnalysisJob;
import com.golfswing.analysis.AnalysisJobRepository;
import com.golfswing.analysis.AnalysisResultIngestionService;
import com.golfswing.analysis.AnalysisStatus;
import com.golfswing.analysis.FailureCodes;
import com.golfswing.analysis.ResultDocument;
import com.golfswing.analysis.ResultVersions;
import com.golfswing.infra.storage.ObjectNotFoundException;
import com.golfswing.infra.storage.ObjectStorage;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.infra.storage.S3Keys.ResultEventKey;
import com.golfswing.infra.storage.S3Keys.ResultFileKind;

/**
 * Handles one result-queue message (erd.md "메시지 1개 처리 순서").
 * Returns normally when the message may be deleted; throws when it must be retried
 * (S3 5xx/throttling, DB errors, optimistic lock conflicts).
 */
@Component
public class ResultEventProcessor {

    private static final Logger log = LoggerFactory.getLogger(ResultEventProcessor.class);
    private static final int LARGE_RESULT_BYTES = 256 * 1024;
    private static final Pattern FAILURE_CODE = Pattern.compile("^[A-Z][A-Z0-9_]{0,63}$");

    private final ObjectMapper mapper;
    private final ObjectStorage storage;
    private final AnalysisJobRepository jobs;
    private final AnalysisResultIngestionService ingestion;

    public ResultEventProcessor(ObjectMapper mapper, ObjectStorage storage, AnalysisJobRepository jobs,
                                AnalysisResultIngestionService ingestion) {
        this.mapper = mapper;
        this.storage = storage;
        this.jobs = jobs;
        this.ingestion = ingestion;
    }

    public void process(String body) {
        JsonNode root;
        try {
            root = mapper.readTree(body);
        } catch (JsonProcessingException e) {
            log.warn("Result event is not JSON, dropping: {}", abbreviate(body));
            return;
        }
        JsonNode records = root == null ? null : root.get("Records");
        if (records == null || !records.isArray()) {
            // s3:TestEvent and anything else without Records
            log.info("Result event without Records (e.g. s3:TestEvent), dropping: {}", abbreviate(body));
            return;
        }
        for (JsonNode record : records) {
            processRecord(record);
        }
    }

    private void processRecord(JsonNode record) {
        String bucket = record.path("s3").path("bucket").path("name").asText(null);
        String rawKey = record.path("s3").path("object").path("key").asText(null);
        if (rawKey == null) {
            log.warn("S3 event record without object key, skipped");
            return;
        }
        String key = URLDecoder.decode(rawKey, StandardCharsets.UTF_8);
        if (!storage.bucket().equals(bucket)) {
            log.warn("S3 event for unexpected bucket {} (key {}), skipped", bucket, key);
            return;
        }
        Optional<ResultEventKey> parsed = S3Keys.parseResultEventKey(key);
        if (parsed.isEmpty()) {
            log.warn("S3 event key {} is not results/{{uuid}}/(result|error).json, skipped", key);
            return;
        }
        UUID analysisId = parsed.get().analysisId();
        ResultFileKind kind = parsed.get().kind();

        AnalysisJob job = jobs.findById(analysisId).orElse(null);
        if (job == null) {
            log.warn("S3 event for unknown analysis {}, skipped", analysisId);
            return;
        }
        // Priority rule: nothing to do without reading S3
        if (job.getStatus() == AnalysisStatus.COMPLETED
                || (job.getStatus() == AnalysisStatus.FAILED && kind == ResultFileKind.ERROR)) {
            log.info("Analysis {} is {}, ignoring {} event", analysisId, job.getStatus(), kind);
            return;
        }

        byte[] bytes;
        try {
            bytes = storage.getBytes(key);
        } catch (ObjectNotFoundException e) {
            log.warn("{} no longer exists, event dropped", key);
            return;
        }

        if (kind == ResultFileKind.RESULT) {
            applyResultFile(analysisId, key, bytes);
        } else {
            applyErrorFile(analysisId, key, bytes);
        }
    }

    private void applyResultFile(UUID analysisId, String key, byte[] bytes) {
        JsonNode json;
        try {
            json = mapper.readTree(bytes);
        } catch (Exception e) {
            invalid(analysisId, key, "not valid JSON");
            return;
        }
        String problem = validateResult(analysisId, json);
        if (problem != null) {
            invalid(analysisId, key, problem);
            return;
        }
        if (bytes.length > LARGE_RESULT_BYTES) {
            log.warn("{} is {} bytes (> 256KB); stored anyway", key, bytes.length);
        }
        ResultDocument doc = new ResultDocument(analysisId, key, json.path("detailRef").path("key").asText(),
                json.path("schemaVersion").asText(), json.path("pipeline").path("rulesVersion").asText(), json);
        ingestion.applyResult(analysisId, doc);
    }

    /** @return a problem description, or null when the document can be stored. Content is not validated. */
    String validateResult(UUID analysisId, JsonNode json) {
        if (json == null || !json.isObject()) {
            return "root is not an object";
        }
        if (!analysisId.toString().equals(json.path("analysisId").asText(null))) {
            return "analysisId does not match the key";
        }
        String schemaVersion = json.path("schemaVersion").asText(null);
        if (!ResultVersions.isSupportedResultVersion(schemaVersion)) {
            return "unsupported schemaVersion " + schemaVersion;
        }
        if (!"COMPLETED".equals(json.path("status").asText(null))) {
            return "status is not COMPLETED";
        }
        String detailKey = json.path("detailRef").path("key").asText(null);
        if (detailKey == null || !detailKey.startsWith(S3Keys.resultPrefix(analysisId))) {
            return "detailRef.key missing or outside results/{analysisId}/";
        }
        String rulesVersion = json.path("pipeline").path("rulesVersion").asText(null);
        if (!ResultVersions.isSemVer(rulesVersion)) {
            return "pipeline.rulesVersion is not x.y.z";
        }
        if (json.has("checks") && !json.get("checks").isArray()) {
            return "checks is not an array";
        }
        if (json.has("summary") && !json.get("summary").isObject()) {
            return "summary is not an object";
        }
        if (ResultVersions.isResult04(schemaVersion) && !json.path("summary").path("phaseScores").isArray()) {
            return "summary.phaseScores is not an array (0.4.x)";
        }
        return null;
    }

    private void applyErrorFile(UUID analysisId, String key, byte[] bytes) {
        JsonNode json;
        try {
            json = mapper.readTree(bytes);
        } catch (Exception e) {
            invalid(analysisId, key, "not valid JSON");
            return;
        }
        String problem = validateError(analysisId, json);
        if (problem != null) {
            invalid(analysisId, key, problem);
            return;
        }
        log.info("error.json for {}: errorCode={} occurredAt={} attempt={} detail={}", analysisId,
                json.path("errorCode").asText(), json.path("occurredAt").asText(null),
                json.path("attempt").asText(null), json.path("detail"));
        ingestion.markFailed(analysisId, json.get("errorCode").asText(), json.get("message").asText(),
                json.get("retryable").asBoolean());
    }

    String validateError(UUID analysisId, JsonNode json) {
        if (json == null || !json.isObject()) {
            return "root is not an object";
        }
        if (!analysisId.toString().equals(json.path("analysisId").asText(null))) {
            return "analysisId does not match the key";
        }
        if (json.has("schemaVersion") && !ResultVersions.isSupportedErrorVersion(json.get("schemaVersion").asText(null))) {
            return "unsupported schemaVersion " + json.get("schemaVersion").asText(null);
        }
        if (!"FAILED".equals(json.path("status").asText(null))) {
            return "status is not FAILED";
        }
        JsonNode code = json.get("errorCode");
        if (code == null || !code.isTextual() || !FAILURE_CODE.matcher(code.asText()).matches()) {
            return "errorCode missing or malformed";
        }
        JsonNode message = json.get("message");
        if (message == null || !message.isTextual() || message.asText().isBlank()) {
            return "message missing";
        }
        JsonNode retryable = json.get("retryable");
        if (retryable == null || !retryable.isBoolean()) {
            return "retryable missing";
        }
        return null;
    }

    private void invalid(UUID analysisId, String key, String reason) {
        log.warn("{} rejected: {} -> RESULT_INVALID", key, reason);
        ingestion.markFailed(analysisId, FailureCodes.RESULT_INVALID, FailureCodes.RESULT_INVALID_MESSAGE, false);
    }

    private static String abbreviate(String s) {
        if (s == null) return "null";
        return s.length() <= 300 ? s : s.substring(0, 300) + "...";
    }
}
