package com.golfswing.analysis.web;

import com.fasterxml.jackson.databind.JsonNode;

/** openapi.yaml PhaseScoreBrief: phaseId, label, score, unavailableReason copied from summary.phaseScores[]. */
public record PhaseScoreBrief(JsonNode phaseId, JsonNode label, JsonNode score, JsonNode unavailableReason) {
}
