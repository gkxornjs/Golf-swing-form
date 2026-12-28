package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.core.io.ClassPathResource;

import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.support.IntegrationTestSupport;

/** Result queue handling (erd.md "결과 반영"): parsing, priority rule, idempotency, version checks. */
class ResultIngestionTest extends IntegrationTestSupport {

    @Test
    void s3TestEvent_isIgnored() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        processor.process(sample("sqs/s3-test-event.json"));
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.PROCESSING);
    }

    @Test
    void sampleResultEvent_storesExampleResult() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        ObjectNode result = exampleResultFor(id, null);
        storage.put(S3Keys.resultJson(id), result.toString().getBytes(StandardCharsets.UTF_8));

        processor.process(sample("sqs/result-created.json").replace("{analysisId}", id.toString()));

        AnalysisJob job = job(id);
        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job.getCompletedAt()).isNotNull();
        var row = jdbc.queryForMap("SELECT result_schema_version, rules_version, detail_s3_key, result_s3_key, "
                + "CAST(result_json AS text) AS json FROM analysis_result WHERE analysis_id = ?", id);
        assertThat(row.get("result_schema_version")).isEqualTo("0.4.0");
        assertThat(row.get("rules_version")).isEqualTo("0.2.0");
        assertThat(row.get("detail_s3_key")).isEqualTo("results/" + id + "/detail.json");
        assertThat(row.get("result_s3_key")).isEqualTo("results/" + id + "/result.json");
        assertThat(mapper.readTree((String) row.get("json"))).isEqualTo(result);
    }

    @Test
    void sampleErrorEvent_marksFailedWithAiFields() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        storage.put(S3Keys.errorJson(id), exampleErrorFor(id).toString().getBytes(StandardCharsets.UTF_8));

        processor.process(sample("sqs/error-created.json").replace("{analysisId}", id.toString()));

        AnalysisJob job = job(id);
        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job.getFailureCode()).isEqualTo("VIDEO_TOO_LONG");
        assertThat(job.getFailureMessage()).startsWith("영상이 15초보다 깁니다");
        assertThat(job.getFailureRetryable()).isFalse();
    }

    @Test
    void sameResultTwice_isIdempotent() {
        UUID id = newProcessingAnalysisUnchecked();
        ObjectNode result = exampleResultFor(id, null);
        deliverResult(id, result);
        Long version = job(id).getVersion();

        deliverResult(id, result);

        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job(id).getVersion()).isEqualTo(version);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM analysis_result WHERE analysis_id = ?", Long.class, id)).isEqualTo(1);
    }

    @Test
    void resultAfterFailed_overridesToCompleted() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverError(id, exampleErrorFor(id));
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.FAILED);

        deliverResult(id, exampleResultFor(id, null));

        AnalysisJob job = job(id);
        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job.getFailureCode()).isNull();
        assertThat(job.getFailureMessage()).isNull();
        assertThat(job.getFailureRetryable()).isNull();
    }

    @Test
    void errorAfterCompleted_isIgnored() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, null));

        deliverError(id, exampleErrorFor(id));

        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
    }

    @Test
    void secondErrorKeepsFirstReason() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverError(id, exampleErrorFor(id));
        ObjectNode other = exampleErrorFor(id);
        other.put("errorCode", "INTERNAL_ERROR");
        other.put("retryable", true);

        deliverError(id, other);

        assertThat(job(id).getFailureCode()).isEqualTo("VIDEO_TOO_LONG");
    }

    @Test
    void transitionalResult03_isAccepted() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, r -> {
            r.put("schemaVersion", "0.3.1");
            ((ObjectNode) r.get("pipeline")).put("rulesVersion", "0.1.1");
            ((ObjectNode) r.get("summary")).remove("phaseScores");
        }));
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
    }

    @Test
    void unsupportedVersion_isResultInvalid() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, r -> r.put("schemaVersion", "0.2.0")));
        assertResultInvalid(id);

        UUID future = newProcessingAnalysisUnchecked();
        deliverResult(future, exampleResultFor(future, r -> r.put("schemaVersion", "0.5.0")));
        assertResultInvalid(future);
    }

    @Test
    void mismatchedAnalysisId_isResultInvalid() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, r -> r.put("analysisId", UUID.randomUUID().toString())));
        assertResultInvalid(id);
    }

    @Test
    void result04WithoutPhaseScores_isResultInvalid() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, r -> ((ObjectNode) r.get("summary")).remove("phaseScores")));
        assertResultInvalid(id);
    }

    @Test
    void detailKeyOutsidePrefix_isResultInvalid() {
        UUID id = newProcessingAnalysisUnchecked();
        deliverResult(id, exampleResultFor(id, r -> ((ObjectNode) r.get("detailRef")).put("key", "results/other/detail.json")));
        assertResultInvalid(id);
    }

    @Test
    void malformedErrorJson_isResultInvalid() {
        UUID id = newProcessingAnalysisUnchecked();
        ObjectNode error = exampleErrorFor(id);
        error.remove("retryable");
        deliverError(id, error);
        assertResultInvalid(id);
    }

    @Test
    void eventForDeletedObject_isDropped() {
        UUID id = newProcessingAnalysisUnchecked();
        processor.process(com.golfswing.infra.local.S3EventJson.objectCreated(mapper, storage.bucket(), S3Keys.resultJson(id), 10));
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.PROCESSING);
    }

    @Test
    void eventsForOtherBucketsOrKeysOrUnknownAnalyses_areSkipped() {
        UUID id = newProcessingAnalysisUnchecked();
        storage.put(S3Keys.resultJson(id), exampleResultFor(id, null).toString().getBytes(StandardCharsets.UTF_8));

        processor.process(com.golfswing.infra.local.S3EventJson.objectCreated(mapper, "someone-elses-bucket", S3Keys.resultJson(id), 10));
        processor.process(com.golfswing.infra.local.S3EventJson.objectCreated(mapper, storage.bucket(), S3Keys.detailJson(id), 10));
        processor.process(com.golfswing.infra.local.S3EventJson.objectCreated(mapper, storage.bucket(), S3Keys.resultJson(UUID.randomUUID()), 10));
        processor.process("not json");

        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.PROCESSING);
    }

    @Test
    void resultBeforePublishUpdate_staysCompleted() {
        UUID id = newProcessingAnalysisUnchecked();
        // Simulate the race: result arrives while the row is still PENDING
        jdbc.update("UPDATE analysis_job SET status = 'PENDING', published_at = NULL WHERE analysis_id = ?", id);
        deliverResult(id, exampleResultFor(id, null));

        ingestionMarkPublished(id);

        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job(id).getPublishedAt()).isNull();
    }

    // ---- helpers ----

    @org.springframework.beans.factory.annotation.Autowired
    private AnalysisResultIngestionService ingestion;

    private void ingestionMarkPublished(UUID id) {
        assertThat(ingestion.markPublished(id, "late-message-id", java.time.Instant.now())).isFalse();
    }

    private UUID newProcessingAnalysisUnchecked() {
        try {
            return newProcessingAnalysis("FACE_ON", "IRON");
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    private void assertResultInvalid(UUID id) {
        AnalysisJob job = job(id);
        assertThat(job.getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job.getFailureCode()).isEqualTo("RESULT_INVALID");
        assertThat(job.getFailureRetryable()).isFalse();
        assertThat(jdbc.queryForObject("SELECT count(*) FROM analysis_result WHERE analysis_id = ?", Long.class, id)).isZero();
    }

    private static String sample(String path) throws IOException {
        return new ClassPathResource(path).getContentAsString(StandardCharsets.UTF_8);
    }
}
