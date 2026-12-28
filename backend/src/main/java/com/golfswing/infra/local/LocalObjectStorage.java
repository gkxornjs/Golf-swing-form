package com.golfswing.infra.local;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Optional;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;

import com.golfswing.common.config.AppProperties;
import com.golfswing.infra.storage.ObjectNotFoundException;
import com.golfswing.infra.storage.ObjectStorage;
import com.golfswing.infra.storage.PresignedUrl;

/**
 * Filesystem stand-in for the media bucket (local profile and tests). Keys map to files under
 * app.local.storage-dir. "Presigned" URLs point at {@link LocalS3Controller} (/local-s3/{key}).
 */
@Component
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
public class LocalObjectStorage implements ObjectStorage {

    public static final String URL_PREFIX = "/local-s3/";
    public static final String EXPIRES_PARAM = "X-Local-Expires";

    private final Path root;
    private final String bucket;
    private final String publicBaseUrl;
    private final Clock clock;

    public LocalObjectStorage(AppProperties props, Clock clock) {
        this.root = Path.of(props.local().storageDir()).toAbsolutePath().normalize();
        this.bucket = props.s3().bucket();
        this.publicBaseUrl = stripTrailingSlash(props.local().publicBaseUrl());
        this.clock = clock;
        try {
            Files.createDirectories(root);
        } catch (IOException e) {
            throw new UncheckedIOException("Cannot create local storage dir " + root, e);
        }
    }

    @Override
    public String bucket() {
        return bucket;
    }

    @Override
    public PresignedUrl presignPut(String key, String contentType, long contentLength, Duration ttl) {
        return presign(key, ttl);
    }

    @Override
    public PresignedUrl presignGet(String key, Duration ttl) {
        return presign(key, ttl);
    }

    private PresignedUrl presign(String key, Duration ttl) {
        Instant expiresAt = clock.instant().plus(ttl).truncatedTo(ChronoUnit.SECONDS);
        String url = publicBaseUrl + URL_PREFIX + encodePath(key) + "?" + EXPIRES_PARAM + "=" + expiresAt.getEpochSecond();
        return new PresignedUrl(url, expiresAt);
    }

    @Override
    public Optional<Long> headContentLength(String key) {
        Path p = resolve(key);
        try {
            return Files.isRegularFile(p) ? Optional.of(Files.size(p)) : Optional.empty();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    @Override
    public byte[] getBytes(String key) {
        Path p = resolve(key);
        if (!Files.isRegularFile(p)) {
            throw new ObjectNotFoundException(key);
        }
        try {
            return Files.readAllBytes(p);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public void put(String key, byte[] bytes) {
        Path p = resolve(key);
        try {
            Files.createDirectories(p.getParent());
            Files.write(p, bytes);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public void put(String key, InputStream in) {
        Path p = resolve(key);
        try {
            Files.createDirectories(p.getParent());
            Files.copy(in, p, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public void delete(String key) {
        try {
            Files.deleteIfExists(resolve(key));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    /** Resolves a key under the root; rejects path traversal. */
    public Path resolve(String key) {
        Path p = root.resolve(key).normalize();
        if (!p.startsWith(root) || p.equals(root)) {
            throw new IllegalArgumentException("Invalid key: " + key);
        }
        return p;
    }

    public boolean isExpired(String expiresParam) {
        if (expiresParam == null) {
            return true;
        }
        try {
            return clock.instant().getEpochSecond() > Long.parseLong(expiresParam);
        } catch (NumberFormatException e) {
            return true;
        }
    }

    private static String encodePath(String key) {
        StringBuilder sb = new StringBuilder();
        for (String segment : key.split("/", -1)) {
            if (!sb.isEmpty()) sb.append('/');
            sb.append(URLEncoder.encode(segment, StandardCharsets.UTF_8).replace("+", "%20"));
        }
        return sb.toString();
    }

    private static String stripTrailingSlash(String s) {
        return s.endsWith("/") ? s.substring(0, s.length() - 1) : s;
    }
}
