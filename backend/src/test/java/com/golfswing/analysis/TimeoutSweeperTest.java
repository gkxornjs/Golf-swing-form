package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;

import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

import com.golfswing.support.IntegrationTestSupport;

class TimeoutSweeperTest extends IntegrationTestSupport {

    @Autowired
    private TimeoutSweeper sweeper;

    @Test
    void failsStaleProcessingAndPending_onlyPastTheirTimeouts() throws Exception {
        UUID staleProcessing = newProcessingAnalysis("FACE_ON", "IRON");
        UUID freshProcessing = newProcessingAnalysis("FACE_ON", "DRIVER");
        UUID stalePending = newProcessingAnalysis("FACE_ON", "WEDGE");
        UUID freshPending = newProcessingAnalysis("DOWN_THE_LINE", "IRON");
        Instant now = Instant.now();
        setPublishedAt(staleProcessing, now.minus(Duration.ofMinutes(121)));
        setPublishedAt(freshProcessing, now.minus(Duration.ofMinutes(119)));
        setPending(stalePending, now.minus(Duration.ofMinutes(11)));
        setPending(freshPending, now.minus(Duration.ofMinutes(9)));

        sweeper.sweep();

        assertThat(job(staleProcessing).getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job(staleProcessing).getFailureCode()).isEqualTo("ANALYSIS_TIMEOUT");
        assertThat(job(staleProcessing).getFailureRetryable()).isTrue();
        assertThat(job(freshProcessing).getStatus()).isEqualTo(AnalysisStatus.PROCESSING);
        assertThat(job(stalePending).getFailureCode()).isEqualTo("QUEUE_PUBLISH_FAILED");
        assertThat(job(freshPending).getStatus()).isEqualTo(AnalysisStatus.PENDING);
    }

    @Test
    void lateResultAfterTimeout_stillCompletes() throws Exception {
        UUID id = newProcessingAnalysis("FACE_ON", "IRON");
        setPublishedAt(id, Instant.now().minus(Duration.ofHours(3)));
        sweeper.sweep();
        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.FAILED);

        deliverResult(id, exampleResultFor(id, null));

        assertThat(job(id).getStatus()).isEqualTo(AnalysisStatus.COMPLETED);
        assertThat(job(id).getFailureCode()).isNull();
    }

    private void setPublishedAt(UUID id, Instant publishedAt) {
        jdbc.update("UPDATE analysis_job SET published_at = ? WHERE analysis_id = ?", Timestamp.from(publishedAt), id);
    }

    private void setPending(UUID id, Instant requestedAt) {
        jdbc.update("UPDATE analysis_job SET status = 'PENDING', published_at = NULL, requested_at = ? WHERE analysis_id = ?",
                Timestamp.from(requestedAt), id);
    }
}
