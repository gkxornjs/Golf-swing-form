package com.golfswing.metrics;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.LinkedHashSet;
import java.util.Set;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.golfswing.analysis.ResultVersions;

/**
 * The AI-owned metric catalog (contracts/rules/swing-metrics.catalog.json), copied into the jar at build time.
 * Read once at startup and served byte-for-byte. Only catalogVersion and unique metrics[].metricId are checked.
 */
@Component
public class MetricCatalog {

    public static final String RESOURCE = "rules/swing-metrics.catalog.json";

    private final byte[] bytes;
    private final String etag;
    private final String catalogVersion;
    private final Set<String> metricIds;

    @Autowired
    public MetricCatalog(ObjectMapper mapper) {
        this(mapper, RESOURCE);
    }

    MetricCatalog(ObjectMapper mapper, String resource) {
        try (InputStream in = new ClassPathResource(resource).getInputStream()) {
            this.bytes = in.readAllBytes();
        } catch (IOException e) {
            throw new UncheckedIOException("Metric catalog " + resource + " is missing (copied from ../contracts by processResources)", e);
        }
        JsonNode root;
        try {
            root = mapper.readTree(bytes);
        } catch (IOException e) {
            throw new IllegalStateException("Metric catalog is not valid JSON", e);
        }
        this.catalogVersion = root.path("catalogVersion").asText(null);
        if (!ResultVersions.isSemVer(catalogVersion)) {
            throw new IllegalStateException("Metric catalog catalogVersion must be x.y.z, was " + catalogVersion);
        }
        Set<String> ids = new LinkedHashSet<>();
        JsonNode metrics = root.path("metrics");
        if (!metrics.isArray() || metrics.isEmpty()) {
            throw new IllegalStateException("Metric catalog has no metrics[]");
        }
        for (JsonNode m : metrics) {
            String id = m.path("metricId").asText(null);
            if (id == null || id.isBlank() || !ids.add(id)) {
                throw new IllegalStateException("Metric catalog metricId missing or duplicated: " + id);
            }
        }
        this.metricIds = Set.copyOf(ids);
        this.etag = "\"" + sha256(bytes).substring(0, 32) + "\"";
    }

    public byte[] bytes() {
        return bytes.clone();
    }

    public String etag() {
        return etag;
    }

    public String catalogVersion() {
        return catalogVersion;
    }

    public boolean contains(String metricId) {
        return metricIds.contains(metricId);
    }

    public Set<String> metricIds() {
        return metricIds;
    }

    private static String sha256(byte[] data) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
