package com.golfswing.infra.storage;

/** The object does not exist (S3 NoSuchKey / 404). Permanent: callers should not retry. */
public class ObjectNotFoundException extends RuntimeException {

    public ObjectNotFoundException(String key) {
        super("Object not found: " + key);
    }
}
