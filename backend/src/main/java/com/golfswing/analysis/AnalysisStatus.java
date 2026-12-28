package com.golfswing.analysis;

/** Analysis state (erd.md design decision 2). */
public enum AnalysisStatus {
    PENDING, PROCESSING, COMPLETED, FAILED;

    public boolean isTerminal() {
        return this == COMPLETED || this == FAILED;
    }
}
