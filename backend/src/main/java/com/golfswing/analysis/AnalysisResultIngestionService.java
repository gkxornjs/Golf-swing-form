package com.golfswing.analysis;

import java.time.Clock;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.UUID;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * The only writer of analysis state (erd.md "결과 반영"). Used by the request flow, the result event consumer
 * and the timeout sweeper. Priority rule: result.json (COMPLETED) always wins, even over FAILED;
 * error.json on a COMPLETED job is ignored; terminal states are otherwise left unchanged.
 * Optimistic lock conflicts propagate so the caller can retry (result queue message is not deleted).
 */
@Service
public class AnalysisResultIngestionService {

    private static final Logger log = LoggerFactory.getLogger(AnalysisResultIngestionService.class);

    private final AnalysisJobRepository jobs;
    private final AnalysisResultRepository results;
    private final Clock clock;

    public AnalysisResultIngestionService(AnalysisJobRepository jobs, AnalysisResultRepository results, Clock clock) {
        this.jobs = jobs;
        this.results = results;
        this.clock = clock;
    }

    /** PENDING -> PROCESSING right after SendMessage. No-op if the job already left PENDING. */
    @Transactional
    public boolean markPublished(UUID analysisId, String sqsMessageId, Instant publishedAt) {
        int updated = jobs.markPublished(analysisId, sqsMessageId, publishedAt);
        if (updated == 0) {
            log.info("markPublished skipped for {} (no longer PENDING)", analysisId);
        }
        return updated == 1;
    }

    /** Stores result.json -> COMPLETED. Ignored when COMPLETED; overrides FAILED. */
    @Transactional
    public boolean applyResult(UUID analysisId, ResultDocument result) {
        AnalysisJob job = jobs.findById(analysisId).orElse(null);
        if (job == null) {
            log.warn("applyResult: analysis {} not found", analysisId);
            return false;
        }
        if (job.getStatus() == AnalysisStatus.COMPLETED) {
            log.info("applyResult: {} already COMPLETED, ignored", analysisId);
            return false;
        }
        if (job.getStatus() == AnalysisStatus.FAILED) {
            log.warn("applyResult: {} was FAILED ({}), overriding with COMPLETED", analysisId, job.getFailureCode());
        }
        AnalysisResultEntity incoming = new AnalysisResultEntity(analysisId, result.resultS3Key(), result.detailS3Key(),
                result.schemaVersion(), result.rulesVersion(), result.json());
        AnalysisResultEntity existing = results.findById(analysisId).orElse(null);
        if (existing == null) {
            results.save(incoming);
        } else {
            existing.replaceWith(incoming);
        }
        job.complete(now());
        jobs.save(job);
        return true;
    }

    /** -> FAILED. Ignored when the job is already terminal (COMPLETED or FAILED keeps its first reason). */
    @Transactional
    public boolean markFailed(UUID analysisId, String errorCode, String message, boolean retryable) {
        AnalysisJob job = jobs.findById(analysisId).orElse(null);
        if (job == null) {
            log.warn("markFailed: analysis {} not found", analysisId);
            return false;
        }
        if (job.getStatus().isTerminal()) {
            log.info("markFailed({}): {} already {}, ignored", errorCode, analysisId, job.getStatus());
            return false;
        }
        job.fail(errorCode, message, retryable, now());
        jobs.save(job);
        return true;
    }

    private Instant now() {
        return clock.instant().truncatedTo(ChronoUnit.MILLIS);
    }
}
