package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.analysis.web.AnalysisListSummary;
import com.golfswing.analysis.web.AnalysisListSummary.ScoreScheme;
import com.golfswing.support.Contracts;

class ListSummaryMapperTest {

    private final ListSummaryMapper mapper = new ListSummaryMapper();
    private final JsonNode summary = Contracts.readJson("messages/analysis-result.example.json").get("summary");

    @Test
    void phaseWeighted_copiesScoresAndDropsDetails() {
        AnalysisListSummary s = mapper.toListSummary("0.2", summary);

        assertThat(s.scoreScheme()).isEqualTo(ScoreScheme.PHASE_WEIGHTED);
        assertThat(s.overallScore()).isEqualTo(summary.get("overallScore"));
        assertThat(s.verdictCounts()).isEqualTo(summary.get("verdictCounts"));
        assertThat(s.phaseScores()).hasSize(summary.get("phaseScores").size());
        JsonNode firstPhase = summary.get("phaseScores").get(0);
        assertThat(s.phaseScores().get(0).phaseId()).isEqualTo(firstPhase.get("phaseId"));
        assertThat(s.phaseScores().get(0).score()).isEqualTo(firstPhase.get("score"));
        String json = new ObjectMapper().valueToTree(s).toString();
        assertThat(json).doesNotContain("deductions").doesNotContain("topImprovements");
    }

    @Test
    void legacyAndUnknownLines_hideScores() {
        for (String line : new String[] {"0.1", "0.3", null}) {
            AnalysisListSummary s = mapper.toListSummary(line, summary);
            assertThat(s.scoreScheme()).isEqualTo(ScoreScheme.LEGACY_PASS_RATE);
            assertThat(s.overallScore().isNull()).isTrue();
            assertThat(s.phaseScores()).isEmpty();
        }
    }
}
