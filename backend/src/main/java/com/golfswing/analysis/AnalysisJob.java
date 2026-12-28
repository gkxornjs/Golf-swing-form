package com.golfswing.analysis;

import java.time.Instant;
import java.util.UUID;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.PrePersist;
import jakarta.persistence.PreUpdate;
import jakarta.persistence.Table;
import jakarta.persistence.Version;

/**
 * One analysis request (erd.md analysis_job). State changes go through AnalysisResultIngestionService only.
 * Allowed transitions: PENDING -> PROCESSING -> COMPLETED|FAILED, PENDING -> COMPLETED|FAILED, FAILED -> COMPLETED.
 */
@Entity
@Table(name = "analysis_job")
public class AnalysisJob {

    public static final int FAILURE_MESSAGE_MAX = 500;

    @Id
    @Column(name = "analysis_id")
    private UUID id;

    @Column(name = "video_id", nullable = false)
    private UUID videoId;

    @Enumerated(EnumType.STRING)
    @Column(name = "camera_view", nullable = false, length = 16)
    private CameraView cameraView;

    @Enumerated(EnumType.STRING)
    @Column(name = "club_type", nullable = false, length = 8)
    private ClubType clubType;

    @Enumerated(EnumType.STRING)
    @Column(name = "handedness", nullable = false, length = 8)
    private Handedness handedness;

    @Column(name = "baseline_analysis_id")
    private UUID baselineAnalysisId;

    @Enumerated(EnumType.STRING)
    @Column(name = "status", nullable = false, length = 16)
    private AnalysisStatus status;

    @Column(name = "failure_code", length = 64)
    private String failureCode;

    @Column(name = "failure_message", length = 500)
    private String failureMessage;

    @Column(name = "failure_retryable")
    private Boolean failureRetryable;

    @Column(name = "sqs_message_id", length = 128)
    private String sqsMessageId;

    @Column(name = "requested_at", nullable = false)
    private Instant requestedAt;

    @Column(name = "published_at")
    private Instant publishedAt;

    @Column(name = "completed_at")
    private Instant completedAt;

    @Version
    @Column(name = "version", nullable = false)
    private Long version;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected AnalysisJob() {
    }

    public static AnalysisJob pending(UUID id, UUID videoId, CameraView cameraView, ClubType clubType,
                                      Handedness handedness, UUID baselineAnalysisId, Instant requestedAt) {
        AnalysisJob j = new AnalysisJob();
        j.id = id;
        j.videoId = videoId;
        j.cameraView = cameraView;
        j.clubType = clubType;
        j.handedness = handedness;
        j.baselineAnalysisId = baselineAnalysisId;
        j.status = AnalysisStatus.PENDING;
        j.requestedAt = requestedAt;
        j.createdAt = requestedAt;
        j.updatedAt = requestedAt;
        return j;
    }

    /** -> COMPLETED; clears failure fields (FAILED -> COMPLETED is allowed by the priority rule). */
    void complete(Instant now) {
        status = AnalysisStatus.COMPLETED;
        failureCode = null;
        failureMessage = null;
        failureRetryable = null;
        completedAt = now;
    }

    /** -> FAILED. Caller checks that the job is not terminal. */
    void fail(String code, String message, boolean retryable, Instant now) {
        status = AnalysisStatus.FAILED;
        failureCode = code;
        failureMessage = truncate(message);
        failureRetryable = retryable;
        completedAt = now;
    }

    private static String truncate(String message) {
        if (message == null || message.isBlank()) {
            return null;
        }
        return message.length() <= FAILURE_MESSAGE_MAX ? message : message.substring(0, FAILURE_MESSAGE_MAX);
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

    public UUID getId() {
        return id;
    }

    public UUID getVideoId() {
        return videoId;
    }

    public CameraView getCameraView() {
        return cameraView;
    }

    public ClubType getClubType() {
        return clubType;
    }

    public Handedness getHandedness() {
        return handedness;
    }

    public UUID getBaselineAnalysisId() {
        return baselineAnalysisId;
    }

    public AnalysisStatus getStatus() {
        return status;
    }

    public String getFailureCode() {
        return failureCode;
    }

    public String getFailureMessage() {
        return failureMessage;
    }

    public Boolean getFailureRetryable() {
        return failureRetryable;
    }

    public String getSqsMessageId() {
        return sqsMessageId;
    }

    public Instant getRequestedAt() {
        return requestedAt;
    }

    public Instant getPublishedAt() {
        return publishedAt;
    }

    public Instant getCompletedAt() {
        return completedAt;
    }

    public Long getVersion() {
        return version;
    }
}
