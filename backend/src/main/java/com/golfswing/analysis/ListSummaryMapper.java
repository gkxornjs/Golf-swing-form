package com.golfswing.analysis;

import java.util.ArrayList;
import java.util.List;

import org.springframework.stereotype.Component;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.NullNode;
import com.golfswing.analysis.web.AnalysisListSummary;
import com.golfswing.analysis.web.AnalysisListSummary.ScoreScheme;
import com.golfswing.analysis.web.PhaseScoreBrief;

/**
 * Picks the list-view fields out of result.json summary (openapi.yaml AnalysisListSummary, erd.md design
 * decision 8). Copies values only; never computes scores. Unknown rulesLines are treated like
 * LEGACY_PASS_RATE (no score) until a mapping is added here.
 */
@Component
public class ListSummaryMapper {

    public static ScoreScheme scoreScheme(String rulesLine) {
        return ResultVersions.PHASE_WEIGHTED_RULES_LINE.equals(rulesLine)
                ? ScoreScheme.PHASE_WEIGHTED
                : ScoreScheme.LEGACY_PASS_RATE;
    }

    public AnalysisListSummary toListSummary(String rulesLine, JsonNode summary) {
        JsonNode s = summary == null ? NullNode.getInstance() : summary;
        ScoreScheme scheme = scoreScheme(rulesLine);
        if (scheme != ScoreScheme.PHASE_WEIGHTED) {
            return new AnalysisListSummary(scheme, NullNode.getInstance(),
                    valueOrNull(s, "overallUnavailableReason"), valueOrNull(s, "overallUnavailableMessage"),
                    valueOrNull(s, "verdictCounts"), List.of());
        }
        List<PhaseScoreBrief> phases = new ArrayList<>();
        for (JsonNode p : s.path("phaseScores")) {
            phases.add(new PhaseScoreBrief(valueOrNull(p, "phaseId"), valueOrNull(p, "label"),
                    valueOrNull(p, "score"), valueOrNull(p, "unavailableReason")));
        }
        return new AnalysisListSummary(scheme, valueOrNull(s, "overallScore"),
                valueOrNull(s, "overallUnavailableReason"), valueOrNull(s, "overallUnavailableMessage"),
                valueOrNull(s, "verdictCounts"), phases);
    }

    private static JsonNode valueOrNull(JsonNode node, String field) {
        JsonNode v = node.get(field);
        return v == null ? NullNode.getInstance() : v;
    }
}
