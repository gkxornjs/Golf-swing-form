package com.golfswing.support;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.fail;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Collectors;

import org.springframework.mock.web.MockHttpServletResponse;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.dataformat.yaml.YAMLFactory;
import com.networknt.schema.JsonSchema;
import com.networknt.schema.JsonSchemaFactory;
import com.networknt.schema.SpecVersion;
import com.networknt.schema.ValidationMessage;

/**
 * Access to ../contracts (path from the Gradle system property contracts.dir) and contract assertions.
 * <p>
 * API responses are checked against openapi.yaml by converting its OpenAPI 3.0 schemas to JSON Schema 2020-12
 * ({@code nullable} -> type/enum with null, boolean {@code exclusiveMinimum} -> numeric) and validating with
 * networknt. Checks: the status code is documented for the operation, the content type is declared, and the
 * body matches that schema.
 */
public final class Contracts {

    private static final ObjectMapper MAPPER = new ObjectMapper();
    private static final JsonNodeFactory NODES = JsonNodeFactory.instance;
    private static final String API_BASE = "/api/v1";
    private static final String OPENAPI_REF_PREFIX = "#/components/schemas/";
    private static final String DEFS_REF_PREFIX = "#/$defs/";
    /** Formats kept for validation; OpenAPI-only formats (int64, int32, double, float) are dropped. */
    private static final Set<String> KEPT_FORMATS = Set.of("date-time", "uri", "uuid");

    private static volatile OpenApi openApi;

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

    /** Validates a JSON document against a contracts/ JSON Schema (draft 2020-12). */
    public static void assertMatchesSchema(String schemaRelative, JsonNode document) {
        Set<ValidationMessage> errors = validate(read(schemaRelative), document);
        assertThat(errors).as("%s violations for %s", schemaRelative, document).isEmpty();
    }

    /** Validates status, content type and body of an API response against openapi.yaml. */
    public static void assertMatchesOpenApi(String method, String requestPath, MockHttpServletResponse response) {
        String body;
        try {
            body = response.getContentAsString(StandardCharsets.UTF_8);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        String where = method + " " + requestPath + " -> " + response.getStatus();

        JsonNode operation = openApi().operation(method, requestPath);
        if (operation == null) {
            fail("openapi.yaml has no operation for " + method + " " + requestPath);
        }
        JsonNode responseSpec = openApi().resolve(operation.path("responses").get(String.valueOf(response.getStatus())));
        if (responseSpec == null) {
            fail("openapi.yaml does not document status " + response.getStatus() + " for " + method + " " + requestPath
                    + "\nbody: " + body);
        }
        JsonNode content = responseSpec.get("content");
        if (content == null || content.isEmpty()) {
            assertThat(body).as("%s: no content declared but body present", where).isEmpty();
            return;
        }
        String contentType = response.getContentType() == null ? null
                : response.getContentType().split(";")[0].trim().toLowerCase(Locale.ROOT);
        JsonNode media = contentType == null ? null : content.get(contentType);
        if (media == null) {
            List<String> declared = new ArrayList<>();
            content.fieldNames().forEachRemaining(declared::add);
            fail(where + ": content type " + contentType + " not declared (declared: " + declared + ")");
        }
        JsonNode bodyJson;
        try {
            bodyJson = MAPPER.readTree(body);
        } catch (IOException e) {
            throw new AssertionError(where + ": body is not JSON: " + body, e);
        }
        Set<ValidationMessage> errors = validate(openApi().jsonSchemaFor(media.get("schema")), bodyJson);
        if (!errors.isEmpty()) {
            String messages = errors.stream().map(ValidationMessage::toString).collect(Collectors.joining("\n"));
            fail("Response of " + where + " violates openapi.yaml:\n" + messages + "\nbody: " + body);
        }
    }

    private static Set<ValidationMessage> validate(String schemaJson, JsonNode document) {
        JsonSchema schema = JsonSchemaFactory.getInstance(SpecVersion.VersionFlag.V202012).getSchema(schemaJson);
        return schema.validate(document);
    }

    private static OpenApi openApi() {
        if (openApi == null) {
            synchronized (Contracts.class) {
                if (openApi == null) {
                    openApi = new OpenApi(read("api/openapi.yaml"));
                }
            }
        }
        return openApi;
    }

    /** openapi.yaml loaded once; schemas converted to JSON Schema 2020-12 under $defs. */
    static final class OpenApi {

        private final JsonNode spec;
        private final ObjectNode defs;
        private final List<PathTemplate> paths = new ArrayList<>();

        OpenApi(String yaml) {
            try {
                this.spec = new ObjectMapper(new YAMLFactory()).readTree(yaml);
            } catch (IOException e) {
                throw new UncheckedIOException(e);
            }
            this.defs = NODES.objectNode();
            Iterator<Map.Entry<String, JsonNode>> it = spec.path("components").path("schemas").fields();
            while (it.hasNext()) {
                Map.Entry<String, JsonNode> e = it.next();
                defs.set(e.getKey(), convert(e.getValue()));
            }
            spec.path("paths").fieldNames().forEachRemaining(p -> paths.add(new PathTemplate(p)));
        }

        JsonNode operation(String method, String requestPath) {
            String path = requestPath.startsWith(API_BASE) ? requestPath.substring(API_BASE.length()) : requestPath;
            int q = path.indexOf('?');
            if (q >= 0) {
                path = path.substring(0, q);
            }
            // Prefer literal paths over templated ones (e.g. /videos/upload-url vs /videos/{videoId}/...)
            PathTemplate best = null;
            for (PathTemplate t : paths) {
                if (t.matches(path) && (best == null || t.variableCount < best.variableCount)) {
                    best = t;
                }
            }
            if (best == null) {
                return null;
            }
            return spec.path("paths").path(best.template).get(method.toLowerCase(Locale.ROOT));
        }

        /** Follows a $ref to #/components/responses/... (one level, as used in openapi.yaml). */
        JsonNode resolve(JsonNode node) {
            if (node != null && node.has("$ref")) {
                String ref = node.get("$ref").asText();
                String prefix = "#/components/responses/";
                if (ref.startsWith(prefix)) {
                    return spec.path("components").path("responses").get(ref.substring(prefix.length()));
                }
                throw new IllegalStateException("Unsupported $ref " + ref);
            }
            return node;
        }

        String jsonSchemaFor(JsonNode openApiSchema) {
            ObjectNode root = NODES.objectNode();
            root.put("$schema", "https://json-schema.org/draft/2020-12/schema");
            JsonNode converted = convert(openApiSchema);
            if (converted.isObject()) {
                root.setAll((ObjectNode) converted);
            }
            root.set("$defs", defs);
            return root.toString();
        }

        /** OpenAPI 3.0 Schema Object -> JSON Schema 2020-12. */
        static JsonNode convert(JsonNode node) {
            if (node == null || !node.isObject()) {
                return node;
            }
            ObjectNode out = NODES.objectNode();
            Iterator<Map.Entry<String, JsonNode>> it = node.fields();
            while (it.hasNext()) {
                Map.Entry<String, JsonNode> e = it.next();
                String key = e.getKey();
                JsonNode value = e.getValue();
                if (key.startsWith("x-") || key.equals("example") || key.equals("nullable")
                        || key.equals("exclusiveMinimum") || key.equals("exclusiveMaximum")) {
                    continue;
                }
                switch (key) {
                    case "$ref" -> out.put("$ref", value.asText().replace(OPENAPI_REF_PREFIX, DEFS_REF_PREFIX));
                    case "properties" -> {
                        ObjectNode props = NODES.objectNode();
                        value.fields().forEachRemaining(p -> props.set(p.getKey(), convert(p.getValue())));
                        out.set("properties", props);
                    }
                    case "items", "not" -> out.set(key, convert(value));
                    case "additionalProperties" -> out.set(key, value.isObject() ? convert(value) : value);
                    case "allOf", "anyOf", "oneOf" -> {
                        ArrayNode arr = NODES.arrayNode();
                        value.forEach(v -> arr.add(convert(v)));
                        out.set(key, arr);
                    }
                    case "format" -> {
                        if (KEPT_FORMATS.contains(value.asText())) {
                            out.put(key, value.asText());
                        }
                    }
                    default -> out.set(key, value.deepCopy());
                }
            }
            // OpenAPI 3.0 boolean exclusiveMinimum/Maximum -> 2020-12 numeric form
            convertExclusive(node, out, "exclusiveMinimum", "minimum");
            convertExclusive(node, out, "exclusiveMaximum", "maximum");

            if (node.path("nullable").asBoolean(false)) {
                return makeNullable(out);
            }
            return out;
        }

        private static void convertExclusive(JsonNode source, ObjectNode out, String exclusiveKey, String boundKey) {
            JsonNode exclusive = source.get(exclusiveKey);
            if (exclusive != null && exclusive.isBoolean() && exclusive.asBoolean() && source.has(boundKey)) {
                out.remove(boundKey);
                out.set(exclusiveKey, source.get(boundKey));
            }
        }

        private static JsonNode makeNullable(ObjectNode schema) {
            if (schema.has("type") && schema.get("type").isTextual()) {
                ArrayNode types = NODES.arrayNode().add(schema.get("type").asText()).add("null");
                schema.set("type", types);
                if (schema.has("enum")) {
                    ArrayNode values = (ArrayNode) schema.get("enum");
                    boolean hasNull = false;
                    for (JsonNode v : values) {
                        hasNull |= v.isNull();
                    }
                    if (!hasNull) {
                        values.addNull();
                    }
                }
                return schema;
            }
            // $ref / allOf / untyped: wrap so that null is also accepted
            ObjectNode wrapper = NODES.objectNode();
            wrapper.set("anyOf", NODES.arrayNode().add(schema).add(NODES.objectNode().put("type", "null")));
            return wrapper;
        }
    }

    /** /analyses/{analysisId} -> ^/analyses/[^/]+$ */
    private static final class PathTemplate {
        final String template;
        final Pattern pattern;
        final int variableCount;

        PathTemplate(String template) {
            this.template = template;
            StringBuilder regex = new StringBuilder("^");
            int vars = 0;
            for (String part : template.split("(?=\\{)|(?<=\\})")) {
                if (part.startsWith("{") && part.endsWith("}")) {
                    regex.append("[^/]+");
                    vars++;
                } else {
                    regex.append(Pattern.quote(part));
                }
            }
            this.pattern = Pattern.compile(regex.append("$").toString());
            this.variableCount = vars;
        }

        boolean matches(String path) {
            return pattern.matcher(path).matches();
        }
    }
}
