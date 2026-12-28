package com.golfswing.support;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.fail;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Set;
import java.util.stream.Collectors;

import org.springframework.mock.web.MockHttpServletResponse;

import com.atlassian.oai.validator.OpenApiInteractionValidator;
import com.atlassian.oai.validator.model.Request;
import com.atlassian.oai.validator.model.SimpleResponse;
import com.atlassian.oai.validator.report.ValidationReport;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.networknt.schema.JsonSchema;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import com.networknt.schema.ValidationMessage;

/**
 * Access to ../contracts (path from the Gradle system property contracts.dir) and contract assertions:
 * responses against openapi.yaml, messages against JSON Schemas (draft 2020-12).
 */
public final class Contracts {

    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static volatile OpenApiInteractionValidator openApi;

    private Contracts() {
    }

    public static Path dir() {
        return Path.of(System.getProperty("contracts.dir", "../contracts")).toAbsolutePath().normalize();
    }

    public static Path path(String relative) {
        return dir().resolve(relative);
    }

    public static String read(String relative) {
        try {
            return Files.readString(path(relative), StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public static JsonNode readJson(String relative) {
        try {
            return MAPPER.readTree(read(relative));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static OpenApiInteractionValidator openApi() {
        if (openApi == null) {
            synchronized (Contracts.class) {
                if (openApi == null) {
                    openApi = OpenApiInteractionValidator
                            .createForInlineApiSpecification(read("api/openapi.yaml"))
                            .withBasePathOverride("/api/v1")
                            .build();
                }
            }
        }
        return openApi;
    }

    /** Validates status, content type and body of an API response against openapi.yaml. */
    public static void assertMatchesOpenApi(String method, String path, MockHttpServletResponse response) {
        String body;
        try {
            body = response.getContentAsString(StandardCharsets.UTF_8);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
        SimpleResponse.Builder builder = SimpleResponse.Builder.status(response.getStatus());
        if (response.getContentType() != null) {
            builder.withContentType(response.getContentType());
        }
        if (!body.isEmpty()) {
            builder.withBody(body);
        }
        for (String name : response.getHeaderNames()) {
            builder.withHeader(name, response.getHeaders(name).toArray(String[]::new));
        }
        ValidationReport report = openApi().validateResponse(path, Request.Method.valueOf(method), builder.build());
        if (report.hasErrors()) {
            String messages = report.getMessages().stream()
                    .map(m -> m.getLevel() + " " + m.getKey() + ": " + m.getMessage())
                    .collect(Collectors.joining("\n"));
            fail("Response of " + method + " " + path + " violates openapi.yaml:\n" + messages + "\nbody: " + body);
        }
    }

    /** Validates a JSON document against a contracts/ JSON Schema (draft 2020-12). */
    public static void assertMatchesSchema(String schemaRelative, JsonNode document) {
        JsonSchema schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(read(schemaRelative));
        Set<ValidationMessage> errors = schema.validate(document);
        assertThat(errors).as("%s violations for %s", schemaRelative, document).isEmpty();
    }
}
