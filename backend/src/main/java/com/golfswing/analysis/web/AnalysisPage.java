package com.golfswing.analysis.web;

import java.util.List;

/** openapi.yaml AnalysisPage. */
public record AnalysisPage(List<AnalysisListItem> items, int page, int size, long totalElements, int totalPages) {
}
