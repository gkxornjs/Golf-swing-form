package com.golfswing.infra.queue;

import java.util.List;

/** The result event queue golf-analysis-result-events (S3 ObjectCreated events). */
public interface ResultEventSource {

    /** Long poll (up to 20 s, up to 10 messages). */
    List<ReceivedMessage> receive();

    /** Called only after the DB change is committed. */
    void delete(ReceivedMessage message);
}
