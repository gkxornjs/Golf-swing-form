package com.golfswing.analysis;

import java.time.Clock;
import java.time.Instant;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.OptimisticLockingFailureException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.golfswing.common.config.AppProperties;

/**
 * Fails analyses that never get a result file (erd.md "타임아웃 스위퍼"):
 * PROCESSING older than APP_ANALYSIS_TIMEOUT (PT120M) since publishedAt -> ANALYSIS_TIMEOUT,
 * PENDING older than 10 minutes since requestedAt -> QUEUE_PUBLISH_FAILED. Both retryable.
 * A late result.json still turns these into COMPLETED (priority rule).
 */
@Component
public class TimeoutSweeper {

    private static final Logger log = LoggerFactory.getLogger(TimeoutSweeper.class);

    private final AnalysisJobRepository jobs;
    private final AnalysisResultIngestionService ingestion;
    private final AppProperties props;
    private final Clock clock;

    public TimeoutSweeper(AnalysisJobRepository jobs, AnalysisResultIngestionService ingestion, AppProperties props,
                          Clock clock) {
        this.jobs = jobs;
        this.ingestion = ingestion;
        this.props = props;
        this.clock = clock;
    }

    @Scheduled(fixedDelay = 60_000, initialDelay = 30_000)
    public void sweep() {
        Instant now = clock.instant();
        int failed = 0;
        for (UUID id : jobs.findProcessingPublishedBefore(now.minus(props.analysisTimeout()))) {
            failed += fail(id, FailureCodes.ANALYSIS_TIMEOUT, FailureCodes.ANALYSIS_TIMEOUT_MESSAGE);
        }
        for (UUID id : jobs.findPendingRequestedBefore(now.minus(props.pendingTimeout()))) {
            failed += fail(id, FailureCodes.QUEUE_PUBLISH_FAILED, FailureCodes.QUEUE_PUBLISH_FAILED_MESSAGE);
        }
        if (failed > 0) {
            log.warn("Timeout sweeper marked {} analyses FAILED", failed);
        }
    }

    private int fail(UUID id, String code, String message) {
        try {
            return ingestion.markFailed(id, code, message, true) ? 1 : 0;
        } catch (OptimisticLockingFailureException e) {
            log.info("Sweeper lost a race on {} (concurrent update), will re-check next run", id);
            return 0;
        }
    }
}
