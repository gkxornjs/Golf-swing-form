package com.golfswing.infra.local;

import java.io.IOException;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.core.io.FileSystemResource;
import org.springframework.core.io.Resource;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import jakarta.servlet.http.HttpServletRequest;

/**
 * Plays the role of S3 for "presigned" URLs in local mode, so the frontend can PUT a video and play it back
 * without AWS. Outside /api/**, so no API key is needed (like a real presigned URL).
 */
@RestController
@ConditionalOnProperty(name = "app.infra-mode", havingValue = "local")
public class LocalS3Controller {

    private final LocalObjectStorage storage;

    public LocalS3Controller(LocalObjectStorage storage) {
        this.storage = storage;
    }

    @PutMapping("/local-s3/**")
    public ResponseEntity<Void> put(HttpServletRequest request,
                                    @RequestParam(name = LocalObjectStorage.EXPIRES_PARAM, required = false) String expires)
            throws IOException {
        if (storage.isExpired(expires)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).build();
        }
        storage.put(keyOf(request), request.getInputStream());
        return ResponseEntity.ok().build();
    }

    @GetMapping("/local-s3/**")
    public ResponseEntity<Resource> get(HttpServletRequest request,
                                        @RequestParam(name = LocalObjectStorage.EXPIRES_PARAM, required = false) String expires)
            throws IOException {
        if (storage.isExpired(expires)) {
            return ResponseEntity.status(HttpStatus.FORBIDDEN).build();
        }
        Path p = storage.resolve(keyOf(request));
        if (!Files.isRegularFile(p)) {
            return ResponseEntity.notFound().build();
        }
        return ResponseEntity.ok().contentType(mediaTypeOf(p)).body(new FileSystemResource(p));
    }

    private static String keyOf(HttpServletRequest request) {
        String uri = request.getRequestURI().substring(request.getContextPath().length());
        String encodedKey = uri.substring(LocalObjectStorage.URL_PREFIX.length());
        return URLDecoder.decode(encodedKey.replace("+", "%2B"), StandardCharsets.UTF_8);
    }

    private static MediaType mediaTypeOf(Path p) {
        String name = p.getFileName().toString();
        if (name.endsWith(".mp4")) return MediaType.parseMediaType("video/mp4");
        if (name.endsWith(".mov")) return MediaType.parseMediaType("video/quicktime");
        if (name.endsWith(".json")) return MediaType.APPLICATION_JSON;
        return MediaType.APPLICATION_OCTET_STREAM;
    }
}
