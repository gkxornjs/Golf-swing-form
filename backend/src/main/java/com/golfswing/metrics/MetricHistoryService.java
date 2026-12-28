package com.golfswing.metrics;

import java.sql.Timestamp;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.analysis.CameraView;
import com.golfswing.analysis.ClubType;
import com.golfswing.analysis.ResultVersions;
import com.golfswing.common.error.ApiException;
import com.golfswing.common.error.ErrorCode;
import com.golfswing.user.CurrentUser;

/** GET /metrics/{metricId}/history: JSONB query from erd.md design decision 4 (no extra table). */
@Service
public class MetricHistoryService {

    private final NamedParameterJdbcTemplate jdbc;
    private final MetricCatalog catalog;
    private final CurrentUser currentUser;
    private final ObjectMapper mapper;

    public MetricHistoryService(NamedParameterJdbcTemplate jdbc, MetricCatalog catalog, CurrentUser currentUser,
                                ObjectMapper mapper) {
        this.jdbc = jdbc;
        this.catalog = catalog;
        this.currentUser = currentUser;
        this.mapper = mapper;
    }

    public record Filter(String metricId, CameraView cameraView, ClubType clubType, String rulesLine, int limit) {
    }

    @Transactional(readOnly = true)
    public MetricHistory history(Filter f) {
        if (!catalog.contains(f.metricId())) {
            throw new ApiException(ErrorCode.METRIC_NOT_FOUND, "지표를 찾을 수 없습니다. (" + f.metricId() + ")");
        }
        MapSqlParameterSource params = new MapSqlParameterSource()
                .addValue("userId", currentUser.id())
                .addValue("metricId", f.metricId())
                .addValue("cameraView", f.cameraView() == null ? null : f.cameraView().name())
                .addValue("clubType", f.clubType() == null ? null : f.clubType().name())
                .addValue("rulesLine", f.rulesLine())
                .addValue("limit", f.limit());

        // checks[].metricId is unique per result (AI 0.3.1); jsonb_path_query_first takes the first defensively.
        List<MetricHistoryItem> items = new ArrayList<>(jdbc.query("""
                SELECT j.analysis_id, j.video_id, j.camera_view, j.club_type, j.requested_at, j.completed_at,
                       r.result_schema_version, r.rules_version,
                       CAST(jsonb_path_query_first(r.result_json, '$.checks[*] ? (@.metricId == $m)',
                                                   jsonb_build_object('m', CAST(:metricId AS text))) AS text) AS check_item
                FROM analysis_job j
                JOIN swing_video v ON v.video_id = j.video_id
                JOIN analysis_result r ON r.analysis_id = j.analysis_id
                WHERE v.user_id = :userId
                  AND j.status = 'COMPLETED'
                  AND (CAST(:cameraView AS varchar) IS NULL OR j.camera_view = CAST(:cameraView AS varchar))
                  AND (CAST(:clubType AS varchar) IS NULL OR j.club_type = CAST(:clubType AS varchar))
                  AND (CAST(:rulesLine AS varchar) IS NULL OR r.rules_version LIKE CAST(:rulesLine AS varchar) || '.%')
                  AND jsonb_path_exists(r.result_json, '$.checks[*] ? (@.metricId == $m)',
                                        jsonb_build_object('m', CAST(:metricId AS text)))
                ORDER BY j.completed_at DESC, j.analysis_id
                LIMIT :limit
                """, params, (rs, i) -> new MetricHistoryItem(
                rs.getObject("analysis_id", UUID.class),
                rs.getObject("video_id", UUID.class),
                CameraView.valueOf(rs.getString("camera_view")),
                ClubType.valueOf(rs.getString("club_type")),
                rs.getString("result_schema_version"),
                rs.getString("rules_version"),
                ResultVersions.rulesLine(rs.getString("rules_version")),
                toInstant(rs.getTimestamp("requested_at")),
                toInstant(rs.getTimestamp("completed_at")),
                readTree(rs.getString("check_item")))));
        // Latest N, returned oldest first for charts
        Collections.reverse(items);
        return new MetricHistory(f.metricId(), items);
    }

    private com.fasterxml.jackson.databind.JsonNode readTree(String json) {
        try {
            return mapper.readTree(json);
        } catch (JsonProcessingException e) {
            throw new IllegalStateException(e);
        }
    }

    private static Instant toInstant(Timestamp ts) {
        return ts == null ? null : ts.toInstant();
    }
}
