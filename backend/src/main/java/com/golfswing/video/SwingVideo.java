package com.golfswing.video;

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

/** Uploaded swing video (erd.md swing_video). Analysis settings live on AnalysisJob. */
@Entity
@Table(name = "swing_video")
public class SwingVideo {

    @Id
    @Column(name = "video_id")
    private UUID id;

    @Column(name = "user_id", nullable = false)
    private UUID userId;

    @Column(name = "s3_key", nullable = false, length = 512)
    private String s3Key;

    @Column(name = "original_file_name", nullable = false, length = 255)
    private String originalFileName;

    @Column(name = "content_type", nullable = false, length = 64)
    private String contentType;

    @Column(name = "file_size_bytes", nullable = false)
    private Long fileSizeBytes;

    @Enumerated(EnumType.STRING)
    @Column(name = "upload_status", nullable = false, length = 16)
    private UploadStatus uploadStatus;

    @Column(name = "uploaded_at")
    private Instant uploadedAt;

    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    @Column(name = "updated_at", nullable = false)
    private Instant updatedAt;

    protected SwingVideo() {
    }

    public static SwingVideo awaitingUpload(UUID id, UUID userId, String s3Key, String originalFileName,
                                            String contentType, long fileSizeBytes, Instant now) {
        SwingVideo v = new SwingVideo();
        v.id = id;
        v.userId = userId;
        v.s3Key = s3Key;
        v.originalFileName = originalFileName;
        v.contentType = contentType;
        v.fileSizeBytes = fileSizeBytes;
        v.uploadStatus = UploadStatus.AWAITING_UPLOAD;
        v.createdAt = now;
        v.updatedAt = now;
        return v;
    }

    /** First confirmation (HeadObject) only. */
    public void markUploaded(Instant now) {
        if (uploadStatus != UploadStatus.UPLOADED) {
            uploadStatus = UploadStatus.UPLOADED;
            uploadedAt = now;
        }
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

    public UUID getUserId() {
        return userId;
    }

    public String getS3Key() {
        return s3Key;
    }

    public String getOriginalFileName() {
        return originalFileName;
    }

    public String getContentType() {
        return contentType;
    }

    public long getFileSizeBytes() {
        return fileSizeBytes;
    }

    public UploadStatus getUploadStatus() {
        return uploadStatus;
    }

    public Instant getUploadedAt() {
        return uploadedAt;
    }

    public Instant getCreatedAt() {
        return createdAt;
    }
}
