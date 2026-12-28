package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class ResultVersionsTest {

    @Test
    void resultVersionSupport_is04AndTransitional03() {
        assertThat(ResultVersions.isSupportedResultVersion("0.4.0")).isTrue();
        assertThat(ResultVersions.isSupportedResultVersion("0.4.7")).isTrue();
        assertThat(ResultVersions.isSupportedResultVersion("0.3.1")).isTrue();
        assertThat(ResultVersions.isSupportedResultVersion("0.2.0")).isFalse();
        assertThat(ResultVersions.isSupportedResultVersion("0.5.0")).isFalse();
        assertThat(ResultVersions.isSupportedResultVersion("1.4.0")).isFalse();
        assertThat(ResultVersions.isSupportedResultVersion("0.4")).isFalse();
        assertThat(ResultVersions.isSupportedResultVersion(null)).isFalse();
    }

    @Test
    void rulesLineIsMajorMinor() {
        assertThat(ResultVersions.rulesLine("0.2.0")).isEqualTo("0.2");
        assertThat(ResultVersions.rulesLine("10.12.3")).isEqualTo("10.12");
        assertThat(ResultVersions.rulesLine("bad")).isNull();
        assertThat(ResultVersions.isValidRulesLine("0.2")).isTrue();
        assertThat(ResultVersions.isValidRulesLine("0.2.0")).isFalse();
        assertThat(ResultVersions.isValidRulesLine("x.2")).isFalse();
    }

    @Test
    void baselinePoseGuaranteedFrom030() {
        assertThat(ResultVersions.hasGuaranteedPose("0.3.0")).isTrue();
        assertThat(ResultVersions.hasGuaranteedPose("0.4.0")).isTrue();
        assertThat(ResultVersions.hasGuaranteedPose("0.2.9")).isFalse();
    }
}
