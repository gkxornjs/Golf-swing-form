package com.golfswing.video;

import java.time.Clock;
import java.time.Duration;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/**
 * Deletes swing_video rows still AWAITING_UPLOAD after 24 hours (erd.md swing_video). Objects that did get
 * uploaded are left to the 30-day uploads/ lifecycle rule.
 */
@Component
public class StaleUploadCleaner {

    private static final Logger log = LoggerFactory.getLogger(StaleUploadCleaner.class);
    static final Duration MAX_AGE = Duration.ofHours(24);

    private final SwingVideoRepository videos;
    private final Clock clock;

    public StaleUploadCleaner(SwingVideoRepository videos, Clock clock) {
        this.videos = videos;
        this.clock = clock;
    }

    @Scheduled(cron = "0 17 3 * * *", zone = "UTC")
    @Transactional
    public int clean() {
        int deleted = videos.deleteByStatusCreatedBefore(UploadStatus.AWAITING_UPLOAD, clock.instant().minus(MAX_AGE));
        if (deleted > 0) {
            log.info("Deleted {} stale AWAITING_UPLOAD videos", deleted);
        }
        return deleted;
    }
}
