package com.golfswing.analysis;

import java.util.UUID;

import org.springframework.stereotype.Component;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.golfswing.infra.storage.S3Keys;
import com.golfswing.video.SwingVideo;

/** Builds the SQS body for contracts/messages/analysis-request.schema.json 0.3.1. */
@Component
public class AnalysisRequestMessageFactory {

    public static final String SCHEMA_VERSION = "0.3.1";

    private final ObjectMapper mapper;

    public AnalysisRequestMessageFactory(ObjectMapper mapper) {
        this.mapper = mapper;
    }

    /**
     * @param videoSizeBytes object size confirmed by HeadObject
     */
    public String build(AnalysisJob job, SwingVideo video, long videoSizeBytes, String bucket) {
        ObjectNode m = mapper.createObjectNode();
        m.put("schemaVersion", SCHEMA_VERSION);
        m.put("analysisId", job.getId().toString());
        m.put("videoId", video.getId().toString());
        m.put("userId", video.getUserId().toString());

        ObjectNode v = m.putObject("video");
        v.put("bucket", bucket);
        v.put("key", video.getS3Key());
        v.put("contentType", video.getContentType());
        v.put("sizeBytes", videoSizeBytes);

        m.put("cameraView", job.getCameraView().name());
        m.put("clubType", job.getClubType().name());
        m.putObject("handedness").put("user", job.getHandedness().name());

        UUID baselineId = job.getBaselineAnalysisId();
        if (baselineId != null) {
            ObjectNode b = m.putObject("baseline");
            b.put("analysisId", baselineId.toString());
            b.put("bucket", bucket);
            b.put("key", S3Keys.poseJson(baselineId));
        }

        ObjectNode out = m.putObject("output");
        out.put("bucket", bucket);
        out.put("prefix", S3Keys.resultPrefix(job.getId()));

        m.put("requestedAt", job.getRequestedAt().toString());
        return m.toString();
    }
}
