package capital.bomeo.dispatcher.envelope;

import com.networknt.schema.Error;
import com.networknt.schema.Schema;
import com.networknt.schema.SchemaRegistry;
import com.networknt.schema.SpecificationVersion;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;
import tools.jackson.core.JacksonException;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/// v276: reads contract records, validating each against its schema before mapping it.
public final class EnvelopeCodec {

    /// Schema name of the alert envelope.
    public static final String ALERT_EVENT = "alert-event.v1";

    /// Schema name of a plan fact.
    public static final String PLAN_EVENT = "plan-event.v1";

    /// Schema name of a delivery result.
    public static final String DELIVERY_RESULT = "delivery-result.v1";

    /// Default Jackson 3 settings: integers stay integral, decimals become `Double`.
    public static final JsonMapper MAPPER = JsonMapper.builder().build();

    private static final int MAX_REPORTED_ERRORS = 3;

    private static final SchemaRegistry REGISTRY =
            SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12);

    private static final Map<String, Schema> SCHEMAS = new ConcurrentHashMap<>();

    private EnvelopeCodec() {
    }

    /// Decodes an `alert-event.v1` record, or throws [InvalidEnvelopeException].
    public static AlertEvent decode(byte[] value) {
        Map<String, byte[]> pngs = new HashMap<>();
        JsonNode doc = validated(ALERT_EVENT, parseWithCharts(value, pngs));
        List<Post> posts = new ArrayList<>();
        for (JsonNode item : doc.get("posts").values()) {
            posts.add(post(item, pngs));
        }
        return new AlertEvent(
                doc.get("schema_version").intValue(),
                doc.get("event_id").stringValue(),
                Kind.fromWire(doc.get("kind").stringValue()),
                textOrNull(doc, "plan_id"),
                doc.get("lease_token").stringValue(),
                instantOrNull(doc, "deadline"),
                instantOrNull(doc, "queued_at"),
                instantOrNull(doc, "analysed_at"),
                instantOrNull(doc, "handed_off_at"),
                doc.get("shadow").booleanValue(),
                Phase.fromWire(doc.get("phase").stringValue()),
                posts);
    }

    /// Parses `value` and checks it against the named schema.
    public static JsonNode readValidated(String schemaName, byte[] value) {
        return validated(schemaName, parse(value));
    }

    private static JsonNode validated(String schemaName, JsonNode doc) {
        List<String> errors = errors(schemaName, doc);
        if (!errors.isEmpty()) {
            throw new InvalidEnvelopeException(InvalidEnvelopeException.REASON_SCHEMA,
                    errors.stream().limit(MAX_REPORTED_ERRORS).collect(Collectors.joining("; ")));
        }
        return doc;
    }

    /// The schema violations of `doc`; empty when it is valid. Each names the broken rule and where
    /// the schema states it, never the document's own names or values.
    public static List<String> errors(String schemaName, JsonNode doc) {
        return SCHEMAS.computeIfAbsent(schemaName, EnvelopeCodec::load)
                .validate(doc).stream().map(EnvelopeCodec::describe).toList();
    }

    /// The string at `field`, or null when it is absent or JSON null.
    public static String textOrNull(JsonNode doc, String field) {
        JsonNode node = doc.path(field);
        return node.isMissingNode() || node.isNull() ? null : node.stringValue();
    }

    /// The timestamp at `field`, or null when it is absent or JSON null.
    public static Instant instantOrNull(JsonNode doc, String field) {
        String text = textOrNull(doc, field);
        if (text == null) {
            return null;
        }
        try {
            return OffsetDateTime.parse(text).toInstant();
        } catch (DateTimeParseException e) {
            // No cause: the parser's message quotes the text.
            throw new InvalidEnvelopeException(InvalidEnvelopeException.REASON_SCHEMA,
                    field + " is not a real timestamp");
        }
    }

    /// Reads `value` with its charts decoded into `pngs` (see [ChartParser]). A record that cannot be read
    /// that way is read as plain text instead, which names the JSON error or keeps the broken chart's text.
    private static JsonNode parseWithCharts(byte[] value, Map<String, byte[]> pngs) {
        if (value == null) {
            throw notJson(null);
        }
        try (ChartParser parser = new ChartParser(MAPPER.createParser(value))) {
            JsonNode doc = MAPPER.readTree(parser);
            if (doc != null && !doc.isMissingNode() && parser.nextToken() == null) {
                pngs.putAll(parser.pngs());
                return doc;
            }
        } catch (JacksonException _) {
            // the plain read below reports it
        }
        return parse(value);
    }

    private static JsonNode parse(byte[] value) {
        if (value == null) {
            throw notJson(null);
        }
        try {
            JsonNode doc = MAPPER.readTree(value);
            if (doc == null || doc.isMissingNode()) {
                throw notJson(null);
            }
            return doc;
        } catch (JacksonException e) {
            throw notJson(sanitised(e));
        }
    }

    private static String describe(Error error) {
        return error.getKeyword() + " at " + error.getSchemaLocation();
    }

    /// The parser's class and position only: its message and location source can quote the record.
    private static Throwable sanitised(JacksonException e) {
        String where = e.getLocation() == null ? "unknown" : String.valueOf(e.getLocation().getByteOffset());
        return new IllegalArgumentException(e.getClass().getSimpleName() + " at byte " + where);
    }

    /// A fixed message: the parser's own can quote the record.
    private static InvalidEnvelopeException notJson(Throwable cause) {
        return new InvalidEnvelopeException(InvalidEnvelopeException.REASON_JSON, "record is not JSON", cause);
    }

    private static Schema load(String name) {
        try (InputStream in = EnvelopeCodec.class.getResourceAsStream("/contracts/" + name + ".schema.json")) {
            if (in == null) {
                throw new IllegalArgumentException("unknown schema: " + name);
            }
            return REGISTRY.getSchema(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    private static Post post(JsonNode node, Map<String, byte[]> pngs) {
        JsonNode components = node.get("components");
        return new Post(
                Role.fromWire(node.get("role").stringValue()),
                node.get("channel_id").stringValue(),
                textOrNull(node, "content"),
                maps(node.get("embeds")),
                components.isNull() ? null : maps(components),
                node.get("flags").intValue(),
                attachment(node.get("attachment"), pngs),
                node.get("nonce").stringValue(),
                textOrNull(node, "already_posted_message_id"));
    }

    private static Attachment attachment(JsonNode node, Map<String, byte[]> pngs) {
        if (node.isNull()) {
            return null;
        }
        String filename = node.get("filename").stringValue();
        String text = node.get("png_base64").stringValue();
        byte[] png = pngs.get(text);
        return png == null ? Attachment.ofBase64(filename, text) : Attachment.ofPng(filename, png);
    }

    private static List<Map<String, Object>> maps(JsonNode array) {
        List<Map<String, Object>> items = new ArrayList<>();
        for (JsonNode item : array.values()) {
            items.add(MAPPER.convertValue(item, new TypeReference<Map<String, Object>>() {}));
        }
        return items;
    }
}
