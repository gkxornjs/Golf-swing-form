package com.golfswing.analysis;

import static com.golfswing.support.Contracts.assertMatchesOpenApi;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.put;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MvcResult;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.support.Contracts;
import com.golfswing.support.IntegrationTestSupport;

/**
 * Endpoint behaviour + contract tests: every response is validated against contracts/api/openapi.yaml,
 * every published SQS message against contracts/messages/analysis-request.schema.json.
 */
class AnalysisApiTest extends IntegrationTestSupport {

    private static final String FACE_ON_IRON = "{\"cameraView\":\"FACE_ON\",\"clubType\":\"IRON\",\"handedness\":\"RIGHT\"}";

    // ---- POST /videos/upload-url ----

    @Test
    void uploadUrl_createsAwaitingUploadVideo() throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"my-driver-faceon.mov\",\"contentType\":\"video/quicktime\",\"contentLength\":18350080}"))
                .andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(201);
        assertMatchesOpenApi("POST", "/api/v1/videos/upload-url", res.getResponse());
        JsonNode body = json(res);
        UUID videoId = UUID.fromString(body.get("videoId").asText());
        assertThat(body.get("uploadMethod").asText()).isEqualTo("PUT");
        assertThat(body.get("uploadHeaders").get("Content-Type").asText()).isEqualTo("video/quicktime");
        assertThat(body.get("contentLength").asLong()).isEqualTo(18350080L);
        assertThat(body.get("uploadUrl").asText()).contains("uploads/" + com.golfswing.user.CurrentUser.SEED_USER_ID + "/" + videoId + ".mov");

        String status = jdbc.queryForObject("SELECT upload_status FROM swing_video WHERE video_id = ?", String.class, videoId);
        assertThat(status).isEqualTo("AWAITING_UPLOAD");
    }

    @Test
    void uploadUrl_rejectsUnsupportedContentType() throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"a.avi\",\"contentType\":\"video/x-msvideo\",\"contentLength\":100}"))
                .andReturn();
        assertProblem(res, 400, "UNSUPPORTED_CONTENT_TYPE");
        assertMatchesOpenApi("POST", "/api/v1/videos/upload-url", res.getResponse());
    }

    @Test
    void uploadUrl_rejectsFilesOver200MiB() throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"a.mp4\",\"contentType\":\"video/mp4\",\"contentLength\":209715201}"))
                .andReturn();
        assertProblem(res, 400, "FILE_TOO_LARGE");
        assertThat(json(res).get("errors").get(0).get("field").asText()).isEqualTo("contentLength");
        assertMatchesOpenApi("POST", "/api/v1/videos/upload-url", res.getResponse());
    }

    @Test
    void uploadUrl_rejectsMissingFields() throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"contentType\":\"video/mp4\",\"contentLength\":0}"))
                .andReturn();
        assertProblem(res, 400, "VALIDATION_FAILED");
        assertMatchesOpenApi("POST", "/api/v1/videos/upload-url", res.getResponse());
    }

    @Test
    void localPresignedPut_storesTheObject() throws Exception {
        MvcResult res = mvc.perform(post("/api/v1/videos/upload-url").with(auth())
                        .contentType(MediaType.APPLICATION_JSON)
                        .content("{\"fileName\":\"a.mp4\",\"contentType\":\"video/mp4\",\"contentLength\":3}"))
                .andReturn();
        String uploadUrl = json(res).get("uploadUrl").asText();
        String pathAndQuery = uploadUrl.substring("http://localhost:8080".length());

        mvc.perform(put(pathAndQuery).contentType("video/mp4").content(new byte[] {1, 2, 3}))
                .andReturn();

        UUID videoId = UUID.fromString(json(res).get("videoId").asText());
        String key = jdbc.queryForObject("SELECT s3_key FROM swing_video WHERE video_id = ?", String.class, videoId);
        assertThat(storage.headContentLength(key)).contains(3L);
    }

    // ---- POST /videos/{videoId}/analyses ----

    @Test
    void requestAnalysis_publishesSchemaValidMessageAndReturns202() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");

        MvcResult res = requestAnalysis(video.videoId(), FACE_ON_IRON);

        assertThat(res.getResponse().getStatus()).isEqualTo(202);
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", res.getResponse());
        JsonNode body = json(res);
        UUID analysisId = UUID.fromString(body.get("analysisId").asText());
        assertThat(body.get("status").asText()).isEqualTo("PROCESSING");
        assertThat(body.get("publishedAt").isNull()).isFalse();
        assertThat(body.get("failure").isNull()).isTrue();
        assertThat(res.getResponse().getHeader("Location")).isEqualTo("/api/v1/analyses/" + analysisId);

        assertThat(sentMessages()).hasSize(1);
        JsonNode message = mapper.readTree(sentMessages().get(0));
        Contracts.assertMatchesSchema("messages/analysis-request.schema.json", message);
        assertThat(message.get("schemaVersion").asText()).isEqualTo("0.3.1");
        assertThat(message.get("analysisId").asText()).isEqualTo(analysisId.toString());
        assertThat(message.get("video").get("key").asText()).isEqualTo(video.key());
        assertThat(message.get("video").get("sizeBytes").asLong()).isEqualTo(VIDEO_BYTES);
        assertThat(message.get("output").get("prefix").asText()).isEqualTo("results/" + analysisId + "/");
        assertThat(message.get("output").get("bucket").asText()).isEqualTo("golf-media-test");
        assertThat(message.has("baseline")).isFalse();

        assertThat(jdbc.queryForObject("SELECT upload_status FROM swing_video WHERE video_id = ?", String.class,
                video.videoId())).isEqualTo("UPLOADED");
        assertThat(job(analysisId).getSqsMessageId()).isNotBlank();
    }

    @Test
    void requestAnalysis_defaultsHandednessFromUser() throws Exception {
        UploadedVideo video = uploadVideo("video/quicktime");
        MvcResult res = requestAnalysis(video.videoId(), "{\"cameraView\":\"DOWN_THE_LINE\",\"clubType\":\"DRIVER\"}");
        assertThat(json(res).get("handedness").asText()).isEqualTo("RIGHT");
        assertThat(mapper.readTree(sentMessages().get(0)).get("handedness").get("user").asText()).isEqualTo("RIGHT");
        assertThat(mapper.readTree(sentMessages().get(0)).get("video").get("key").asText()).endsWith(".mov");
    }

    @Test
    void requestAnalysis_sameSettingsInProgress_returnsExisting200() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        UUID first = UUID.fromString(json(requestAnalysis(video.videoId(), FACE_ON_IRON)).get("analysisId").asText());

        MvcResult again = requestAnalysis(video.videoId(), FACE_ON_IRON);

        assertThat(again.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", again.getResponse());
        assertThat(json(again).get("analysisId").asText()).isEqualTo(first.toString());
        assertThat(sentMessages()).hasSize(1);

        MvcResult otherClub = requestAnalysis(video.videoId(), "{\"cameraView\":\"FACE_ON\",\"clubType\":\"DRIVER\",\"handedness\":\"RIGHT\"}");
        assertThat(otherClub.getResponse().getStatus()).isEqualTo(202);
        assertThat(json(otherClub).get("analysisId").asText()).isNotEqualTo(first.toString());
    }

    @Test
    void requestAnalysis_afterFailure_createsNewAnalysis() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        UUID first = UUID.fromString(json(requestAnalysis(video.videoId(), FACE_ON_IRON)).get("analysisId").asText());
        deliverError(first, exampleErrorFor(first));

        MvcResult retry = requestAnalysis(video.videoId(), FACE_ON_IRON);

        assertThat(retry.getResponse().getStatus()).isEqualTo(202);
        assertThat(json(retry).get("analysisId").asText()).isNotEqualTo(first.toString());
    }

    @Test
    void requestAnalysis_unknownVideo_404() throws Exception {
        UUID videoId = UUID.randomUUID();
        MvcResult res = requestAnalysis(videoId, FACE_ON_IRON);
        assertProblem(res, 404, "VIDEO_NOT_FOUND");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + videoId + "/analyses", res.getResponse());
    }

    @Test
    void requestAnalysis_invalidBody_400() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        MvcResult res = requestAnalysis(video.videoId(), "{\"cameraView\":\"SIDE\",\"clubType\":\"IRON\"}");
        assertProblem(res, 400, "VALIDATION_FAILED");
        MvcResult missing = requestAnalysis(video.videoId(), "{\"clubType\":\"IRON\"}");
        assertProblem(missing, 400, "VALIDATION_FAILED");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", missing.getResponse());
    }

    @Test
    void requestAnalysis_objectMissingOrWrongSize_409() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        storage.delete(video.key());
        MvcResult res = requestAnalysis(video.videoId(), FACE_ON_IRON);
        assertProblem(res, 409, "UPLOAD_NOT_FOUND");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", res.getResponse());

        storage.put(video.key(), new byte[VIDEO_BYTES + 1]);
        assertProblem(requestAnalysis(video.videoId(), FACE_ON_IRON), 409, "UPLOAD_NOT_FOUND");
        assertThat(sentMessages()).isEmpty();
    }

    // ---- baseline (422) ----

    @Test
    void baseline_notFound_422() throws Exception {
        UploadedVideo video = uploadVideo("video/mp4");
        MvcResult res = requestAnalysis(video.videoId(), withBaseline("FACE_ON", UUID.randomUUID()));
        assertProblem(res, 422, "BASELINE_NOT_FOUND");
        assertThat(json(res).get("errors").get(0).get("field").asText()).isEqualTo("baselineAnalysisId");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", res.getResponse());
    }

    @Test
    void baseline_notCompleted_422() throws Exception {
        UUID baseline = newProcessingAnalysis("FACE_ON", "IRON");
        UploadedVideo video = uploadVideo("video/mp4");
        MvcResult res = requestAnalysis(video.videoId(), withBaseline("FACE_ON", baseline));
        assertProblem(res, 422, "BASELINE_NOT_COMPLETED");
        assertThat(json(res).get("detail").asText()).contains("PROCESSING");
    }

    @Test
    void baseline_viewMismatch_422() throws Exception {
        UUID baseline = completedAnalysis("DOWN_THE_LINE");
        UploadedVideo video = uploadVideo("video/mp4");
        MvcResult res = requestAnalysis(video.videoId(), withBaseline("FACE_ON", baseline));
        assertProblem(res, 422, "BASELINE_VIEW_MISMATCH");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", res.getResponse());
    }

    @Test
    void baseline_poseMissing_422() throws Exception {
        UUID baseline = completedAnalysis("FACE_ON");
        storage.delete(S3Keys.poseJson(baseline));
        UploadedVideo video = uploadVideo("video/mp4");
        assertProblem(requestAnalysis(video.videoId(), withBaseline("FACE_ON", baseline)), 422, "BASELINE_POSE_UNAVAILABLE");
    }

    @Test
    void baseline_valid_isPublishedInMessage() throws Exception {
        UUID baseline = completedAnalysis("FACE_ON");
        UploadedVideo video = uploadVideo("video/mp4");

        MvcResult res = requestAnalysis(video.videoId(), withBaseline("FACE_ON", baseline));

        assertThat(res.getResponse().getStatus()).isEqualTo(202);
        assertThat(json(res).get("baselineAnalysisId").asText()).isEqualTo(baseline.toString());
        JsonNode message = mapper.readTree(sentMessages().get(sentMessages().size() - 1));
        Contracts.assertMatchesSchema("messages/analysis-request.schema.json", message);
        assertThat(message.get("baseline").get("analysisId").asText()).isEqualTo(baseline.toString());
        assertThat(message.get("baseline").get("key").asText()).isEqualTo("results/" + baseline + "/pose.json");
    }

    // ---- GET /analyses/{id} and /result ----

    @Test
    void status_unknownAnalysis_404() throws Exception {
        UUID id = UUID.randomUUID();
        MvcResult res = mvc.perform(get("/api/v1/analyses/" + id).with(auth())).andReturn();
        assertProblem(res, 404, "ANALYSIS_NOT_FOUND");
        assertMatchesOpenApi("GET", "/api/v1/analyses/" + id, res.getResponse());
    }

    @Test
    void status_failedAnalysis_hasFailure() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        deliverError(id, exampleErrorFor(id));

        MvcResult res = mvc.perform(get("/api/v1/analyses/" + id).with(auth())).andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("GET", "/api/v1/analyses/" + id, res.getResponse());
        JsonNode body = json(res);
        assertThat(body.get("status").asText()).isEqualTo("FAILED");
        assertThat(body.get("failure").get("errorCode").asText()).isEqualTo("VIDEO_TOO_LONG");
        assertThat(body.get("failure").get("retryable").asBoolean()).isFalse();
        assertThat(body.get("completedAt").isNull()).isFalse();
    }

    @Test
    void result_beforeCompletion_409() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        MvcResult res = mvc.perform(get("/api/v1/analyses/" + id + "/result").with(auth())).andReturn();
        assertProblem(res, 409, "ANALYSIS_NOT_COMPLETED");
        assertMatchesOpenApi("GET", "/api/v1/analyses/" + id + "/result", res.getResponse());
    }

    @Test
    void result_returnsStoredResultJsonAsIs() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        ObjectNode resultJson = exampleResultFor(id, null);
        deliverResult(id, resultJson);

        MvcResult res = mvc.perform(get("/api/v1/analyses/" + id + "/result").with(auth())).andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("GET", "/api/v1/analyses/" + id + "/result", res.getResponse());
        JsonNode body = json(res);
        assertThat(body.get("result")).isEqualTo(resultJson);
        assertThat(body.get("resultSchemaVersion").asText()).isEqualTo("0.4.0");
        assertThat(body.get("rulesLine").asText()).isEqualTo("0.2");
        assertThat(body.get("detail").get("url").asText()).contains("results/" + id + "/detail.json");
        assertThat(body.get("videoAvailable").asBoolean()).isTrue();
        assertThat(body.get("userVideo").get("url").asText()).contains("uploads/");
    }

    @Test
    void result_videoDeletedAfter30Days_videoUnavailable() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        deliverResult(id, exampleResultFor(id, null));
        String videoKey = jdbc.queryForObject(
                "SELECT v.s3_key FROM swing_video v JOIN analysis_job j ON j.video_id = v.video_id WHERE j.analysis_id = ?",
                String.class, id);
        storage.delete(videoKey);

        MvcResult res = mvc.perform(get("/api/v1/analyses/" + id + "/result").with(auth())).andReturn();

        assertMatchesOpenApi("GET", "/api/v1/analyses/" + id + "/result", res.getResponse());
        assertThat(json(res).get("videoAvailable").asBoolean()).isFalse();
        assertThat(json(res).get("userVideo").isNull()).isTrue();
    }

    // ---- GET /analyses ----

    @Test
    void list_returnsSummaryPickedFromResult() throws Exception {
        UUID completed = completedAnalysis("FACE_ON");
        UUID failed = newProcessingAnalysis("DOWN_THE_LINE", "DRIVER");
        deliverError(failed, exampleErrorFor(failed));

        MvcResult res = mvc.perform(get("/api/v1/analyses").with(auth())).andReturn();

        assertThat(res.getResponse().getStatus()).isEqualTo(200);
        assertMatchesOpenApi("GET", "/api/v1/analyses", res.getResponse());
        JsonNode body = json(res);
        assertThat(body.get("totalElements").asLong()).isEqualTo(2);
        JsonNode items = body.get("items");
        // requestedAt DESC: the failed one was requested last
        assertThat(items.get(0).get("analysisId").asText()).isEqualTo(failed.toString());
        assertThat(items.get(0).get("summary").isNull()).isTrue();
        assertThat(items.get(0).get("failure").get("errorCode").asText()).isEqualTo("VIDEO_TOO_LONG");
        assertThat(items.get(0).get("rulesLine").isNull()).isTrue();

        JsonNode item = items.get(1);
        assertThat(item.get("analysisId").asText()).isEqualTo(completed.toString());
        assertThat(item.get("rulesVersion").asText()).isEqualTo("0.2.0");
        assertThat(item.get("rulesLine").asText()).isEqualTo("0.2");
        JsonNode summary = item.get("summary");
        JsonNode expected = Contracts.readJson("messages/analysis-result.example.json").get("summary");
        assertThat(summary.get("scoreScheme").asText()).isEqualTo("PHASE_WEIGHTED");
        assertThat(summary.get("overallScore")).isEqualTo(expected.get("overallScore"));
        assertThat(summary.get("verdictCounts")).isEqualTo(expected.get("verdictCounts"));
        assertThat(summary.get("phaseScores")).hasSize(expected.get("phaseScores").size());
        assertThat(summary.get("phaseScores").get(0).get("phaseId")).isEqualTo(expected.get("phaseScores").get(0).get("phaseId"));
        assertThat(summary.get("phaseScores").get(0).has("deductions")).isFalse();
        assertThat(summary.has("topImprovements")).isFalse();
    }

    @Test
    void list_filtersByStatusViewAndRulesLine() throws Exception {
        completedAnalysis("FACE_ON");
        UUID legacy = newProcessingAnalysis("FACE_ON", "IRON");
        deliverResult(legacy, legacyResultFor(legacy));
        newProcessingAnalysis("DOWN_THE_LINE", "IRON");

        assertThat(listCount("?status=COMPLETED")).isEqualTo(2);
        assertThat(listCount("?cameraView=DOWN_THE_LINE")).isEqualTo(1);
        assertThat(listCount("?rulesLine=0.2")).isEqualTo(1);
        assertThat(listCount("?rulesLine=0.1&status=COMPLETED")).isEqualTo(1);

        MvcResult res = mvc.perform(get("/api/v1/analyses?rulesLine=0.1").with(auth())).andReturn();
        assertMatchesOpenApi("GET", "/api/v1/analyses", res.getResponse());
        JsonNode summary = json(res).get("items").get(0).get("summary");
        assertThat(summary.get("scoreScheme").asText()).isEqualTo("LEGACY_PASS_RATE");
        assertThat(summary.get("overallScore").isNull()).isTrue();
        assertThat(summary.get("phaseScores")).isEmpty();
    }

    @Test
    void list_rejectsBadParameters() throws Exception {
        assertProblem(mvc.perform(get("/api/v1/analyses?rulesLine=0.2.0").with(auth())).andReturn(), 400, "VALIDATION_FAILED");
        assertProblem(mvc.perform(get("/api/v1/analyses?size=51").with(auth())).andReturn(), 400, "VALIDATION_FAILED");
        MvcResult res = mvc.perform(get("/api/v1/analyses?status=DONE").with(auth())).andReturn();
        assertProblem(res, 400, "VALIDATION_FAILED");
        assertMatchesOpenApi("GET", "/api/v1/analyses", res.getResponse());
    }

    @Test
    void list_paginates() throws Exception {
        for (int i = 0; i < 3; i++) {
            newProcessingAnalysis("FACE_ON", i == 0 ? "IRON" : i == 1 ? "DRIVER" : "WEDGE");
        }
        JsonNode page = json(mvc.perform(get("/api/v1/analyses?page=1&size=2").with(auth())).andReturn());
        assertThat(page.get("items")).hasSize(1);
        assertThat(page.get("totalElements").asLong()).isEqualTo(3);
        assertThat(page.get("totalPages").asInt()).isEqualTo(2);
        assertThat(page.get("page").asInt()).isEqualTo(1);
    }

    // ---- helpers ----

    private long listCount(String query) throws Exception {
        return json(mvc.perform(get("/api/v1/analyses" + query).with(auth())).andReturn()).get("totalElements").asLong();
    }

    private UUID completedAnalysis(String cameraView) throws Exception {
        UUID id = newProcessingAnalysis(cameraView, "IRON");
        deliverResult(id, exampleResultFor(id, null));
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        return id;
    }

    /** A 0.3.x-style result (rules 0.1.x): no phaseScores, pass-rate overallScore. */
    private ObjectNode legacyResultFor(UUID id) {
        return exampleResultFor(id, r -> {
            r.put("schemaVersion", "0.3.1");
            ((ObjectNode) r.get("pipeline")).put("rulesVersion", "0.1.1");
            ObjectNode summary = (ObjectNode) r.get("summary");
            summary.remove("phaseScores");
            summary.remove("overallUnavailableReason");
            summary.remove("overallUnavailableMessage");
            summary.put("overallScore", 77.8);
        });
    }

    private static String withBaseline(String cameraView, UUID baseline) {
        return "{\"cameraView\":\"" + cameraView + "\",\"clubType\":\"IRON\",\"baselineAnalysisId\":\"" + baseline + "\"}";
    }

    private void assertProblem(MvcResult res, int status, String code) throws Exception {
        assertThat(res.getResponse().getStatus()).as(res.getResponse().getContentAsString()).isEqualTo(status);
        assertThat(res.getResponse().getContentType()).startsWith("application/problem+json");
        JsonNode body = json(res);
        assertThat(body.get("code").asText()).isEqualTo(code);
        assertThat(body.get("status").asInt()).isEqualTo(status);
        assertThat(body.get("type").asText()).isEqualTo("about:blank");
        assertThat(body.hasNonNull("timestamp")).isTrue();
    }
}
