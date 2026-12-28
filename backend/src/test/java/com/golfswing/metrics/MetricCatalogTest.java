package com.golfswing.metrics;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.support.Contracts;

class MetricCatalogTest {

    @Test
    void loadsTheContractCatalogCopiedAtBuildTime() {
        MetricCatalog catalog = new MetricCatalog(new ObjectMapper());
        JsonNode contract = Contracts.readJson("rules/swing-metrics.catalog.json");

        assertThat(catalog.catalogVersion()).isEqualTo(contract.get("catalogVersion").asText());
        assertThat(catalog.metricIds()).hasSize(contract.get("metrics").size());
        assertThat(catalog.contains("SPINE_TILT_IMPACT")).isTrue();
        assertThat(catalog.contains("NOPE")).isFalse();
        assertThat(catalog.etag()).matches("^\"[0-9a-f]{32}\"$");
    }

    @Test
    void catalogMatchesItsSchema() {
        Contracts.assertMatchesSchema("rules/swing-metrics.catalog.schema.json",
                Contracts.readJson("rules/swing-metrics.catalog.json"));
    }

    @Test
    void ifNoneMatchHandling() {
        assertThat(MetricsController.matchesEtag("\"abc\"", "\"abc\"")).isTrue();
        assertThat(MetricsController.matchesEtag("W/\"abc\", \"x\"", "\"abc\"")).isTrue();
        assertThat(MetricsController.matchesEtag("*", "\"abc\"")).isTrue();
        assertThat(MetricsController.matchesEtag("\"other\"", "\"abc\"")).isFalse();
        assertThat(MetricsController.matchesEtag(null, "\"abc\"")).isFalse();
    }
}
