package com.golfswing.analysis;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.Test;

import com.golfswing.analysis.ingest.ResultEventConsumer;
import com.golfswing.analysis.ingest.ResultEventProcessor;
import com.golfswing.infra.queue.ReceivedMessage;
import com.golfswing.infra.queue.ResultEventSource;

/** Delete only after successful processing; failures stay on the queue for redelivery. */
class ResultEventConsumerTest {

    @Test
    void deletesProcessedMessagesAndKeepsFailedOnes() {
        ResultEventSource source = mock(ResultEventSource.class);
        ResultEventProcessor processor = mock(ResultEventProcessor.class);
        ReceivedMessage ok = new ReceivedMessage("1", "ok", "h1");
        ReceivedMessage bad = new ReceivedMessage("2", "bad", "h2");
        when(source.receive()).thenReturn(List.of(ok, bad));
        doThrow(new RuntimeException("db down")).when(processor).process("bad");

        int deleted = new ResultEventConsumer(source, processor).pollOnce();

        assertThat(deleted).isEqualTo(1);
        verify(source).delete(ok);
        verify(source, never()).delete(bad);
    }
}
