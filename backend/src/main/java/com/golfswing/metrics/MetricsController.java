package com.golfswing.metrics;

import java.util.regex.Pattern;

import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.common.web.QueryParams;

@RestController
@RequestMapping("/api/v1/metrics")
public class MetricsController {

    private static final Pattern METRIC_ID = Pattern.compile("^[A-Za-z0-9_.-]{1,64}$");
    private static final String CACHE_CONTROL = "private, max-age=3600";

    private final MetricCatalog catalog;
    private final MetricHistoryService historyService;

    public MetricsController(MetricCatalog catalog, MetricHistoryService historyService) {
        this.catalog = catalog;
        this.historyService = historyService;
    }

    /** The catalog file as-is, with ETag and Cache-Control: private, max-age=3600; 304 on If-None-Match. */
    @GetMapping
    public ResponseEntity<byte[]> catalog(@RequestHeader(name = HttpHeaders.IF_NONE_MATCH, required = false) String ifNoneMatch) {
        if (matchesEtag(ifNoneMatch, catalog.etag())) {
            return ResponseEntity.status(HttpStatus.NOT_MODIFIED).eTag(catalog.etag())
                    .header(HttpHeaders.CACHE_CONTROL, CACHE_CONTROL).build();
        }
        return ResponseEntity.ok()
                .eTag(catalog.etag())
                .header(HttpHeaders.CACHE_CONTROL, CACHE_CONTROL)
                .contentType(MediaType.APPLICATION_JSON)
                .body(catalog.bytes());
    }

    @GetMapping("/{metricId}/history")
    public MetricHistory history(@PathVariable String metricId,
                                 @RequestParam(required = false) CameraView cameraView,
                                 @RequestParam(required = false) ClubType clubType,
                                 @RequestParam(required = false) String rulesLine,
                                 @RequestParam(required = false) Integer limit) {
        if (!METRIC_ID.matcher(metricId).matches()) {
            throw ApiException.field(ErrorCode.VALIDATION_FAILED, ErrorCode.VALIDATION_FAILED.defaultMessage(),
                    "metricId", "영문·숫자·_.- 1~64자여야 합니다.");
        }
        int l = QueryParams.intInRange("limit", limit, 30, 1, 100);
        String line = QueryParams.rulesLine(rulesLine);
        return historyService.history(new MetricHistoryService.Filter(metricId, cameraView, clubType, line, l));
    }

    static boolean matchesEtag(String ifNoneMatch, String etag) {
        if (ifNoneMatch == null || ifNoneMatch.isBlank()) {
            return false;
        }
        for (String candidate : ifNoneMatch.split(",")) {
            String c = candidate.trim();
            if (c.startsWith("W/")) {
                c = c.substring(2);
            }
            if (c.equals("*") || c.equals(etag)) {
                return true;
            }
        }
        return false;
    }
}
