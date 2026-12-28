package com.golfswing.analysis;

import static com.golfswing.support.Contracts.assertMatchesOpenApi;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.when;

import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MvcResult;

import com.golfswing.infra.queue.AnalysisRequestPublisher;
import com.golfswing.support.IntegrationTestSupport;

class QueuePublishFailureTest extends IntegrationTestSupport {

    @MockitoBean
    private AnalysisRequestPublisher failingPublisher;

    @Test
    void publishFailure_marksFailedAndReturns503_thenRetryCreatesNewAnalysis() throws Exception {
        when(failingPublisher.publish(anyString())).thenThrow(new RuntimeException("SQS down"));
        UploadedVideo video = uploadVideo("video/mp4");
        String body = "{\"cameraView\":\"FACE_ON\",\"clubType\":\"IRON\"}";

        MvcResult res = requestAnalysis(video.videoId(), body);

        assertThat(res.getResponse().getStatus()).isEqualTo(503);
        assertThat(json(res).get("code").asText()).isEqualTo("QUEUE_PUBLISH_FAILED");
        assertMatchesOpenApi("POST", "/api/v1/videos/" + video.videoId() + "/analyses", res.getResponse());
        UUID failed = jdbc.queryForObject("SELECT analysis_id FROM analysis_job WHERE video_id = ?", UUID.class, video.videoId());
        assertThat(job(failed).getStatus()).isEqualTo(AnalysisStatus.FAILED);
        assertThat(job(failed).getFailureCode()).isEqualTo("QUEUE_PUBLISH_FAILED");
        assertThat(job(failed).getFailureRetryable()).isTrue();

        // doReturn: when(mock.publish(..)) would invoke the stub above and throw while re-stubbing
        doReturn("msg-1").when(failingPublisher).publish(anyString());
        MvcResult retry = requestAnalysis(video.videoId(), body);
        assertThat(retry.getResponse().getStatus()).isEqualTo(202);
        assertThat(json(retry).get("analysisId").asText()).isNotEqualTo(failed.toString());
        assertThat(json(retry).get("status").asText()).isEqualTo("PROCESSING");
    }
}
