package com.golfswing.common.error;

import java.net.URI;
import java.time.Clock;
import java.time.temporal.ChronoUnit;
import java.util.List;

import org.springframework.http.MediaType;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;

/** Builds the contract's Problem body: RFC 7807 fields + code, timestamp, errors. */
@Component
public class ProblemFactory {

    private final Clock clock;

    public ProblemFactory(Clock clock) {
        this.clock = clock;
    }

    public ProblemDetail build(ErrorCode code, String detail, List<FieldErrorItem> errors, String path) {
        ProblemDetail problem = ProblemDetail.forStatusAndDetail(code.status(), detail);
        problem.setTitle(code.status().getReasonPhrase());
        if (path != null) {
            try {
                problem.setInstance(URI.create(path));
            } catch (IllegalArgumentException ignored) {
                // leave instance empty for unparsable paths
            }
        }
        problem.setProperty("code", code.name());
        problem.setProperty("timestamp", clock.instant().truncatedTo(ChronoUnit.SECONDS).toString());
        if (errors != null && !errors.isEmpty()) {
            problem.setProperty("errors", errors);
        }
        return problem;
    }

    public ResponseEntity<ProblemDetail> response(ErrorCode code, String detail, List<FieldErrorItem> errors, String path) {
        return ResponseEntity.status(code.status())
                .contentType(MediaType.APPLICATION_PROBLEM_JSON)
                .body(build(code, detail, errors, path));
    }
}
