package com.golfswing.video;

import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface SwingVideoRepository extends JpaRepository<SwingVideo, UUID> {

    Optional<SwingVideo> findByIdAndUserId(UUID id, UUID userId);

    /** Removes presign rows never confirmed as uploaded (erd.md swing_video: 24h cleanup). */
    @Modifying
    @Query("delete from SwingVideo v where v.uploadStatus = :status and v.createdAt < :cutoff")
    int deleteByStatusCreatedBefore(@Param("status") UploadStatus status, @Param("cutoff") Instant cutoff);
}
