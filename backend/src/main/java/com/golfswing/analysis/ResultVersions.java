package com.golfswing.analysis;

import java.util.Optional;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Version rules for AI result files and score comparability (erd.md "결과 반영" 5, design decision 8).
 */
public final class ResultVersions {

    private static final Pattern SEMVER = Pattern.compile("^(\\d+)\\.(\\d+)\\.(\\d+)$");
    private static final Pattern RULES_LINE = Pattern.compile("^\\d+\\.\\d+$");

    /** rulesLine whose scores use the phase-weighted formula (rules 0.2.x = result 0.4.x). */
    public static final String PHASE_WEIGHTED_RULES_LINE = "0.2";

    private ResultVersions() {
    }

    public record SemVer(int major, int minor, int patch) {
        public boolean atLeast(int maj, int min, int pat) {
            if (major != maj) return major > maj;
            if (minor != min) return minor > min;
            return patch >= pat;
        }
    }

    public static Optional<SemVer> parse(String version) {
        if (version == null) {
            return Optional.empty();
        }
        Matcher m = SEMVER.matcher(version);
        if (!m.matches()) {
            return Optional.empty();
        }
        try {
            return Optional.of(new SemVer(Integer.parseInt(m.group(1)), Integer.parseInt(m.group(2)),
                    Integer.parseInt(m.group(3))));
        } catch (NumberFormatException e) {
            return Optional.empty();
        }
    }

    public static boolean isSemVer(String version) {
        return parse(version).isPresent();
    }

    /**
     * result.json versions stored by this backend: 0.4.x (current) and 0.3.x (transition, removed in a later
     * backend release once Lambda 0.4 is deployed and the request queue is drained).
     */
    public static boolean isSupportedResultVersion(String version) {
        return parse(version).map(v -> v.major() == 0 && (v.minor() == 4 || v.minor() == 3)).orElse(false);
    }

    public static boolean isResult04(String version) {
        return parse(version).map(v -> v.major() == 0 && v.minor() == 4).orElse(false);
    }

    /**
     * error.json versions: 0.3.x (current, analysis-error.schema.json 0.3.0). 0.4.x is also accepted because
     * the AI schemas say result and error share one version line (contract inconsistency, see README).
     */
    public static boolean isSupportedErrorVersion(String version) {
        return parse(version).map(v -> v.major() == 0 && (v.minor() == 3 || v.minor() == 4)).orElse(false);
    }

    /** Baseline needs a result from Lambda 0.3+ (pose.json guaranteed, AI request BE-004-2). */
    public static boolean hasGuaranteedPose(String resultSchemaVersion) {
        return parse(resultSchemaVersion).map(v -> v.atLeast(0, 3, 0)).orElse(false);
    }

    /** major.minor of pipeline.rulesVersion, e.g. "0.2.0" -> "0.2". */
    public static String rulesLine(String rulesVersion) {
        return parse(rulesVersion).map(v -> v.major() + "." + v.minor()).orElse(null);
    }

    public static boolean isValidRulesLine(String rulesLine) {
        return rulesLine != null && RULES_LINE.matcher(rulesLine).matches();
    }
}
