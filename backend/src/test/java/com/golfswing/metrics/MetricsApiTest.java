package com.golfswing.metrics;

import static com.golfswing.support.Contracts.assertMatchesOpenApi;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import java.nio.file.Files;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MvcResult;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.support.Contracts;
import com.golfswing.support.IntegrationTestSupport;

class MetricsApiTest extends IntegrationTestSupport {

    @Test
    void catalog_isServedByteForByteWithEtag() throws Exception {
        MvcResult res = mvc.perform(get("/api/v1/metrics").with(auth())).andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("GET", "/api/v1/metrics", res.getResponse());
        byte[] expected = Files.readAllBytes(Contracts.path("rules/swing-metrics.catalog.json"));
        assertThat(res.getResponse().getContentAsByteArray()).isEqualTo(expected);
        assertThat(res.getResponse().getHeader("Cache-Control")).isEqualTo("private, max-age=3600");
        String etag = res.getResponse().getHeader("ETag");
        assertThat(etag).startsWith("\"");

        MvcResult notModified = mvc.perform(get("/api/v1/metrics").with(auth()).header("If-None-Match", etag)).andReturn();
        assertThat(notModified.getResponse().getStatus()).isEqualTo(304);
        assertThat(notModified.getResponse().getContentAsByteArray()).isEmpty();
    }

    @Test
    void history_returnsChecksOldestFirst() throws Exception {
        UUID first = completed("IRON");
        UUID second = completed("IRON");
        UUID legacy = newProcessingAnalysis("FACE_ON", "IRON");
        deliverResult(legacy, exampleResultFor(legacy, r -> {
            r.put("schemaVersion", "0.3.1");
            ((ObjectNode) r.get("pipeline")).put("rulesVersion", "0.1.1");
            ((ObjectNode) r.get("summary")).remove("phaseScores");
        }));

        MvcResult res = mvc.perform(get("/api/v1/metrics/SPINE_TILT_IMPACT/history").with(auth())).andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("GET", "/api/v1/metrics/SPINE_TILT_IMPACT/history", res.getResponse());
        JsonNode body = json(res);
        assertThat(body.get("metricId").asText()).isEqualTo("SPINE_TILT_IMPACT");
        JsonNode items = body.get("items");
        assertThat(items).hasSize(3);
        assertThat(items.get(0).get("analysisId").asText()).isEqualTo(first.toString());
        assertThat(items.get(1).get("analysisId").asText()).isEqualTo(second.toString());
        assertThat(items.get(2).get("rulesLine").asText()).isEqualTo("0.1");

        JsonNode expectedCheck = null;
        for (JsonNode c : Contracts.readJson("messages/analysis-result.example.json").get("checks")) {
            if (c.get("metricId").asText().equals("SPINE_TILT_IMPACT")) {
                expectedCheck = c;
            }
        }
        assertThat(items.get(0).get("check")).isEqualTo(expectedCheck);

        JsonNode filtered = json(mvc.perform(get("/api/v1/metrics/SPINE_TILT_IMPACT/history?rulesLine=0.2&limit=1")
                .with(auth())).andReturn());
        assertThat(filtered.get("items")).hasSize(1);
        assertThat(filtered.get("items").get(0).get("analysisId").asText()).isEqualTo(second.toString());
    }

    @Test
    void history_noMatchingAnalyses_isEmpty() throws Exception {
        completed("IRON");
        MvcResult res = mvc.perform(get("/api/v1/metrics/SPINE_TILT_IMPACT/history?cameraView=DOWN_THE_LINE")
                .with(auth())).andReturn();
        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertThat(json(res).get("items")).isEmpty();
    }

    @Test
    void history_unknownMetric_404_andBadParams_400() throws Exception {
        MvcResult unknown = mvc.perform(get("/api/v1/metrics/NOT_A_METRIC/history").with(auth())).andReturn();
        assertThat(unknown.getResponse().getStatus()).isEqualTo(404);
        assertThat(json(unknown).get("code").asText()).isEqualTo("METRIC_NOT_FOUND");
        assertMatchesOpenApi("GET", "/api/v1/metrics/NOT_A_METRIC/history", unknown.getResponse());

        MvcResult badLimit = mvc.perform(get("/api/v1/metrics/TEMPO_RATIO/history?limit=101").with(auth())).andReturn();
        assertThat(badLimit.getResponse().getStatus()).isEqualTo(400);
        assertThat(json(badLimit).get("code").asText()).isEqualTo("VALIDATION_FAILED");
        assertMatchesOpenApi("GET", "/api/v1/metrics/TEMPO_RATIO/history", badLimit.getResponse());
    }

    private UUID completed(String club) throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", club);
        deliverResult(id, exampleResultFor(id, null));
        return id;
    }
}
