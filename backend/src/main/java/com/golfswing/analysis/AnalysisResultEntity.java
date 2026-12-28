package com.golfswing.analysis;

import java.time.Instant;
import java.util.UUID;

import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import com.fasterxml.jackson.databind.JsonNode;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;

/**
 * result.json stored as-is (erd.md analysis_result, design decision 3). Exists only for COMPLETED jobs.
 * The backend interprets only schemaVersion, analysisId, status, detailRef.key, pipeline.rulesVersion,
 * parts of summary (list) and checks[].metricId (history).
 */
@Entity
@Table(name = "analysis_result")
public class AnalysisResultEntity {

    @Id
    @Column(name = "analysis_id")
    private UUID analysisId;

    @Column(name = "result_s3_key", nullable = false, length = 512)
    private String resultS3Key;

    @Column(name = "detail_s3_key", nullable = false, length = 512)
    private String detailS3Key;

    @Column(name = "result_schema_version", nullable = false, length = 16)
    private String resultSchemaVersion;

    @Column(name = "rules_version", nullable = false, length = 16)
    private String rulesVersion;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "result_json", nullable = false, columnDefinition = "jsonb")
    private JsonNode resultJson;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected AnalysisResultEntity() {
    }

    public AnalysisResultEntity(UUID analysisId, String resultS3Key, String detailS3Key, String resultSchemaVersion,
                                String rulesVersion, JsonNode resultJson) {
        this.analysisId = analysisId;
        this.resultS3Key = resultS3Key;
        this.detailS3Key = detailS3Key;
        this.resultSchemaVersion = resultSchemaVersion;
        this.rulesVersion = rulesVersion;
        this.resultJson = resultJson;
    }

    void replaceWith(AnalysisResultEntity other) {
        this.resultS3Key = other.resultS3Key;
        this.detailS3Key = other.detailS3Key;
        this.resultSchemaVersion = other.resultSchemaVersion;
        this.rulesVersion = other.rulesVersion;
        this.resultJson = other.resultJson;
    }

    @PrePersist
    void onCreate() {
        Instant now = Instant.now();
        if (createdAt == null) createdAt = now;
        if (updatedAt == null) updatedAt = now;
    }

    @PreUpdate
    void onUpdate() {
        updatedAt = Instant.now();
    }

    public UUID getAnalysisId() {
        return analysisId;
    }

    public String getResultS3Key() {
        return resultS3Key;
    }

    public String getDetailS3Key() {
        return detailS3Key;
    }

    public String getResultSchemaVersion() {
        return resultSchemaVersion;
    }

    public String getRulesVersion() {
        return rulesVersion;
    }

    public JsonNode getResultJson() {
        return resultJson;
    }
}
