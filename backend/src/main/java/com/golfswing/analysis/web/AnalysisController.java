package com.golfswing.analysis.web;

import java.net.URI;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.golfswing.analysis.AnalysisQueryService;
import com.golfswing.analysis.AnalysisQueryService.ListFilter;
import com.golfswing.analysis.AnalysisRequestService;
import com.golfswing.analysis.AnalysisStatus;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.common.web.QueryParams;

import jakarta.validation.Valid;

@RestController
@RequestMapping("/api/v1")
public class AnalysisController {

    private final AnalysisRequestService requestService;
    private final AnalysisQueryService queryService;

    public AnalysisController(AnalysisRequestService requestService, AnalysisQueryService queryService) {
        this.requestService = requestService;
        this.queryService = queryService;
    }

    /** 202 when a new analysis was created and published, 200 when the same in-progress analysis is returned. */
    @PostMapping("/videos/{videoId}/analyses")
    public ResponseEntity<AnalysisStatusResponse> requestAnalysis(@PathVariable UUID videoId,
                                                                  @Valid @RequestBody RequestAnalysisRequest request) {
        AnalysisRequestService.Outcome outcome = requestService.requestAnalysis(videoId, request);
        AnalysisStatusResponse body = AnalysisStatusResponse.of(outcome.job());
        if (!outcome.created()) {
            return ResponseEntity.ok(body);
        }
        return ResponseEntity.status(HttpStatus.ACCEPTED)
                .location(URI.create("/api/v1/analyses/" + outcome.job().getId()))
                .body(body);
    }

    @GetMapping("/analyses")
    public AnalysisPage list(@RequestParam(required = false) AnalysisStatus status,
                             @RequestParam(required = false) CameraView cameraView,
                             @RequestParam(required = false) ClubType clubType,
                             @RequestParam(required = false) String rulesLine,
                             @RequestParam(required = false) Integer page,
                             @RequestParam(required = false) Integer size) {
        int p = QueryParams.intInRange("page", page, 0, 0, Integer.MAX_VALUE);
        int s = QueryParams.intInRange("size", size, 20, 1, 50);
        String line = QueryParams.rulesLine(rulesLine);
        return queryService.list(new ListFilter(status, cameraView, clubType, line, p, s));
    }

    @GetMapping("/analyses/{analysisId}")
    public AnalysisStatusResponse status(@PathVariable UUID analysisId) {
        return queryService.getStatus(analysisId);
    }

    @GetMapping("/analyses/{analysisId}/result")
    public AnalysisResultResponse result(@PathVariable UUID analysisId) {
        return queryService.getResult(analysisId);
    }
}
