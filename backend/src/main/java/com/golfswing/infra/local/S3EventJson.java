package com.golfswing.infra.local;

import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.time.Instant;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;

/** Builds S3 ObjectCreated event messages in the AWS format (s3-keys.md 7) for local mode and tests. */
public final class S3EventJson {

    private S3EventJson() {
    }

    public static String objectCreated(ObjectMapper mapper, String bucket, String key, long size) {
        ObjectNode root = mapper.createObjectNode();
        ObjectNode record = root.putArray("Records").addObject();
        record.put("eventVersion", "2.1");
        record.put("eventSource", "aws:s3");
        record.put("awsRegion", "local");
        record.put("eventTime", Instant.now().toString());
        record.put("eventName", "ObjectCreated:Put");
        ObjectNode s3 = record.putObject("s3");
        s3.put("s3SchemaVersion", "1.0");
        s3.put("configurationId", key.endsWith("/error.json") ? "analysis-error-created" : "analysis-result-created");
        s3.putObject("bucket").put("name", bucket).put("arn", "arn:aws:s3:::" + bucket);
        // S3 event keys are URL-encoded (form encoding, spaces as '+')
        s3.putObject("object").put("key", URLEncoder.encode(key, StandardCharsets.UTF_8).replace("%2F", "/")).put("size", size);
        return root.toString();
    }
}
