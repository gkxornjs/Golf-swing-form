package com.golfswing.analysis.web;

import java.util.List;

import com.fasterxml.jackson.databind.JsonNode;

/** openapi.yaml AnalysisListSummary (BE-005-5). Values are copied from result.json summary, never computed. */
public record AnalysisListSummary(
        ScoreScheme scoreScheme,
        JsonNode overallScore,
        JsonNode overallUnavailableReason,
        JsonNode overallUnavailableMessage,
        JsonNode verdictCounts,
        List<PhaseScoreBrief> phaseScores) {

    public enum ScoreScheme { PHASE_WEIGHTED, LEGACY_PASS_RATE }
}
