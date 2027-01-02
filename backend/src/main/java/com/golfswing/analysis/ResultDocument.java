package com.golfswing.analysis;

import java.util.UUID;

import com.fasterxml.jackson.databind.JsonNode;

/** A validated result.json ready to be stored. */
public record ResultDocument(
        UUID analysisId,
        String resultS3Key,
        String detailS3Key,
        String schemaVersion,
        String rulesVersion,
        JsonNode json) {
}
