package com.golfswing.infra.storage;

import java.time.Duration;
import java.util.Optional;

/**
 * The media bucket (s3-keys.md). Implementations: S3 (aws) and local filesystem (local profile, tests).
 * Keys only; the bucket comes from APP_S3_BUCKET.
 */
public interface ObjectStorage {

    String bucket();

    /** Presigned PUT that signs Content-Type and Content-Length (s3-keys.md 4). */
    PresignedUrl presignPut(String key, String contentType, long contentLength, Duration ttl);

    PresignedUrl presignGet(String key, Duration ttl);

    /** HeadObject: content length, or empty when the object does not exist (404). */
    Optional<Long> headContentLength(String key);

    /** GetObject as bytes (result.json / error.json are small). Throws ObjectNotFoundException on 404. */
    byte[] getBytes(String key);
}
