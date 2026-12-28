package com.golfswing.support;

import static io.zonky.test.db.AutoConfigureEmbeddedDatabase.DatabaseProvider.ZONKY;
import static io.zonky.test.db.AutoConfigureEmbeddedDatabase.DatabaseType.POSTGRES;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;
import java.util.function.Consumer;

import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;
import org.springframework.test.web.servlet.request.RequestPostProcessor;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.analysis.AnalysisJob;
import com.golfswing.analysis.AnalysisJobRepository;
import com.golfswing.analysis.ingest.ResultEventProcessor;
import com.golfswing.common.security.ApiKeyFilter;
import com.golfswing.infra.local.LocalAnalysisRequestPublisher;
import com.golfswing.infra.local.LocalObjectStorage;
import com.golfswing.infra.local.S3EventJson;
import com.golfswing.infra.queue.AnalysisRequestPublisher;
import com.golfswing.infra.storage.S3Keys;

import io.zonky.test.db.AutoConfigureEmbeddedDatabase;

/** Spring context + embedded PostgreSQL 16 + MockMvc + helpers for the upload -> analysis -> result flow. */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
@AutoConfigureEmbeddedDatabase(type = POSTGRES, provider = ZONKY)
public abstract class IntegrationTestSupport {

    public static final String API_KEY = "test-api-key";
    public static final String ORIGIN_SECRET = "test-origin-secret";
    public static final int VIDEO_BYTES = 4096;

    @Autowired protected MockMvc mvc;
    @Autowired protected ObjectMapper mapper;
    @Autowired protected JdbcTemplate jdbc;
    @Autowired protected LocalObjectStorage storage;
    @Autowired protected AnalysisRequestPublisher publisher;
    @Autowired protected ResultEventProcessor processor;
    @Autowired protected AnalysisJobRepository jobs;

    @BeforeEach
    void resetState() {
        jdbc.update("DELETE FROM analysis_result");
        jdbc.update("DELETE FROM analysis_job");
        jdbc.update("DELETE FROM swing_video");
        if (publisher instanceof LocalAnalysisRequestPublisher local) {
            local.clear();
        }
    }

    /** Both request headers as CloudFront + frontend would send them. */
    protected static RequestPostProcessor auth() {
        return request -> {
            request.addHeader(ApiKeyFilter.ORIGIN_HEADER, ORIGIN_SECRET);
            request.addHeader(ApiKeyFilter.API_KEY_HEADER, API_KEY);
            return request;
        };
    }

    protected List<String> sentMessages() {
        return ((LocalAnalysisRequestPublisher) publisher).sentMessages();
    }

    protected JsonNode json(MvcResult result) throws Exception {
        return mapper.readTree(result.getResponse().getContentAsString(StandardCharsets.UTF_8));
    }

    public record UploadedVideo(UUID videoId, String key) {
    }

    /** POST /videos/upload-url, then "uploads" bytes of the signed size to local storage. */
    protected UploadedVideo uploadVideo(String contentType) throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"swing.mp4\",\"contentType\":\"" + contentType + "\",\"contentLength\":"
                                + VIDEO_BYTES + "}"))
                .andExpect(status().isCreated())
                .andReturn();
        UUID videoId = UUID.fromString(json(res).get("videoId").asText());
        String key = jdbc.queryForObject("SELECT s3_key FROM swing_video WHERE video_id = ?", String.class, videoId);
        storage.put(key, new byte[VIDEO_BYTES]);
        return new UploadedVideo(videoId, key);
    }

    protected MvcResult requestAnalysis(UUID videoId, String body) throws Exception {
        return mvc.perform(post("/api/v1/videos/" + videoId + "/analyses").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andReturn();
    }

    /** Upload + analysis request; returns the analysisId (PROCESSING). */
    protected UUID newProcessingAnalysis(String cameraView, String clubType) throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        MvcResult res = requestAnalysis(video.videoId(),
                "{\"cameraView\":\"" + cameraView + "\",\"clubType\":\"" + clubType + "\"}");
        return UUID.fromString(json(res).get("analysisId").asText());
    }

    /** The AI 0.4.0 example adapted to this analysis (ids, keys, settings), optionally modified. */
    protected ObjectNode exampleResultFor(UUID analysisId, Consumer<ObjectNode> modifier) {
        AnalysisJob job = jobs.findById(analysisId).orElseThrow();
        ObjectNode result = (ObjectNode) Contracts.readJson("messages/analysis-result.example.json");
        result.put("analysisId", analysisId.toString());
        result.put("videoId", job.getVideoId().toString());
        result.put("cameraView", job.getCameraView().name());
        result.put("clubType", job.getClubType().name());
        ((ObjectNode) result.get("detailRef")).put("key", S3Keys.detailJson(analysisId));
        ((ObjectNode) result.get("poseRef")).put("key", S3Keys.poseJson(analysisId));
        if (modifier != null) {
            modifier.accept(result);
        }
        return result;
    }

    /** Lambda success: pose.json -> detail.json -> result.json, then the S3 event is processed. */
    protected void deliverResult(UUID analysisId, JsonNode resultJson) {
        storage.put(S3Keys.poseJson(analysisId), "{}".getBytes(StandardCharsets.UTF_8));
        storage.put(S3Keys.detailJson(analysisId), "{}".getBytes(StandardCharsets.UTF_8));
        byte[] bytes = resultJson.toString().getBytes(StandardCharsets.UTF_8);
        storage.put(S3Keys.resultJson(analysisId), bytes);
        processor.process(S3EventJson.objectCreated(mapper, storage.bucket(), S3Keys.resultJson(analysisId), bytes.length));
    }

    /** Lambda handled failure: error.json only, then the S3 event is processed. */
    protected void deliverError(UUID analysisId, JsonNode errorJson) {
        byte[] bytes = errorJson.toString().getBytes(StandardCharsets.UTF_8);
        storage.put(S3Keys.errorJson(analysisId), bytes);
        processor.process(S3EventJson.objectCreated(mapper, storage.bucket(), S3Keys.errorJson(analysisId), bytes.length));
    }

    protected ObjectNode exampleErrorFor(UUID analysisId) {
        AnalysisJob job = jobs.findById(analysisId).orElseThrow();
        ObjectNode error = (ObjectNode) Contracts.readJson("messages/analysis-error.example.json");
        error.put("analysisId", analysisId.toString());
        error.put("videoId", job.getVideoId().toString());
        return error;
    }

    protected AnalysisJob job(UUID analysisId) {
        return jobs.findById(analysisId).orElseThrow();
    }
}
