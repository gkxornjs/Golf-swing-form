package com.golfswing.metrics;

import java.util.List;

public record MetricHistory(String metricId, List<MetricHistoryItem> items) {
}
