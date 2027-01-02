package com.golfswing.common.error;

import java.util.List;

/** Business error mapped to an RFC 7807 response with {@code code}. */
public class ApiException extends RuntimeException {

    private final ErrorCode code;
    private final List<FieldErrorItem> errors;

    public ApiException(ErrorCode code) {
        this(code, code.defaultMessage(), List.of());
    }

    public ApiException(ErrorCode code, String detail) {
        this(code, detail, List.of());
    }

    public ApiException(ErrorCode code, String detail, List<FieldErrorItem> errors) {
        super(detail);
        this.code = code;
        this.errors = errors == null ? List.of() : List.copyOf(errors);
    }

    public static ApiException field(ErrorCode code, String detail, String field, String reason) {
        return new ApiException(code, detail, List.of(new FieldErrorItem(field, reason)));
    }

    public ErrorCode code() {
        return code;
    }

    public List<FieldErrorItem> errors() {
        return errors;
    }
}
