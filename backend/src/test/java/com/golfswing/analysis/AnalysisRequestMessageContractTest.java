package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.util.UUID;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.support.Contracts;
import com.golfswing.video.SwingVideo;

/** The SQS body must satisfy contracts/messages/analysis-request.schema.json (0.3.1). */
class AnalysisRequestMessageContractTest {

    private static final String SCHEMA = "messages/analysis-request.schema.json";
    private final ObjectMapper mapper = new ObjectMapper();
    private final AnalysisRequestMessageFactory factory = new AnalysisRequestMessageFactory(mapper);

    private final UUID userId = UUID.randomUUID();
    private final UUID videoId = UUID.randomUUID();
    private final SwingVideo video = SwingVideo.awaitingUpload(videoId, userId, S3Keys.upload(userId, videoId, "video/quicktime"),
            "a.mov", "video/quicktime", 22020096L, Instant.parse("2026-12-31T09:30:00Z"));

    @Test
    void messageWithoutBaseline_matchesSchema() throws Exception {
        AnalysisJob job = AnalysisJob.pending(UUID.randomUUID(), videoId, CameraView.FACE_ON, ClubType.DRIVER,
                Handedness.RIGHT, null, Instant.parse("2026-12-31T09:31:00.123Z"));

        JsonNode message = mapper.readTree(factory.build(job, video, 22020096L, "golf-media-123456789012"));

        Contracts.assertMatchesSchema(SCHEMA, message);
        assertThat(message.has("baseline")).isFalse();
        assertThat(message.get("requestedAt").asText()).isEqualTo("2026-12-31T09:31:00.123Z");
    }

    @Test
    void messageWithBaseline_matchesSchema() throws Exception {
        UUID baseline = UUID.randomUUID();
        AnalysisJob job = AnalysisJob.pending(UUID.randomUUID(), videoId, CameraView.DOWN_THE_LINE, ClubType.WEDGE,
                Handedness.LEFT, baseline, Instant.parse("2026-12-31T09:31:00Z"));

        JsonNode message = mapper.readTree(factory.build(job, video, 22020096L, "golf-media-123456789012"));

        Contracts.assertMatchesSchema(SCHEMA, message);
        assertThat(message.get("baseline").get("key").asText()).isEqualTo("results/" + baseline + "/pose.json");
        assertThat(message.get("handedness").get("user").asText()).isEqualTo("LEFT");
    }

    @Test
    void schemaExamplesStillValidate() {
        for (JsonNode example : Contracts.readJson(SCHEMA).get("examples")) {
            Contracts.assertMatchesSchema(SCHEMA, example);
        }
    }

    @Test
    void aiExamplesMatchTheirSchemas() {
        Contracts.assertMatchesSchema("messages/analysis-result.schema.json",
                Contracts.readJson("messages/analysis-result.example.json"));
        Contracts.assertMatchesSchema("messages/analysis-error.schema.json",
                Contracts.readJson("messages/analysis-error.example.json"));
    }
}
