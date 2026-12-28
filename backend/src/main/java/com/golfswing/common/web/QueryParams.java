package com.golfswing.common.web;

import com.golfswing.analysis.ResultVersions;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;

/** Query parameter checks that map to 400 VALIDATION_FAILED with errors[].field. */
public final class QueryParams {

    private QueryParams() {
    }

    public static int intInRange(String name, Integer value, int defaultValue, int min, int max) {
        if (value == null) {
            return defaultValue;
        }
        if (value < min || value > max) {
            String reason = max == Integer.MAX_VALUE ? min + " 이상이어야 합니다." : min + "~" + max + " 사이여야 합니다.";
            throw ApiException.field(ErrorCode.VALIDATION_FAILED, ErrorCode.VALIDATION_FAILED.defaultMessage(), name, reason);
        }
        return value;
    }

    /** RulesLine: ^\d+\.\d+$ (e.g. "0.2"); null when absent. */
    public static String rulesLine(String value) {
        if (value == null) {
            return null;
        }
        if (!ResultVersions.isValidRulesLine(value)) {
            throw ApiException.field(ErrorCode.VALIDATION_FAILED, ErrorCode.VALIDATION_FAILED.defaultMessage(),
                    "rulesLine", "major.minor 형식(예 0.2)이어야 합니다.");
        }
        return value;
    }
}
