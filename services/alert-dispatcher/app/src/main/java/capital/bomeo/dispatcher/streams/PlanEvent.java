package capital.bomeo.dispatcher.streams;

import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import tools.jackson.core.JacksonException;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.JsonNode;

/// v276: one `plan-event.v1` fact about a plan or the market.
public sealed interface PlanEvent {

    /// Unique id of this fact.
    String eventId();

    /// The plan the fact is about; null for market-wide facts.
    String planId();

    /// When the bot queued the fact.
    Instant queuedAt();

    /// The wire `type`, which is the record's simple name.
    default String type() {
        return getClass().getSimpleName();
    }

    /// A plan was published. `riskR`, `horizon` and `analysedAt` are nullable.
    record PlanCreated(String eventId, String planId, Instant queuedAt, String ticker, String direction,
            String strategy, double entry, double stop, List<Double> targets, Double riskR, String horizon,
            Instant analysedAt) implements PlanEvent {

        /// Takes an unmodifiable copy of the targets.
        public PlanCreated {
            targets = List.copyOf(targets);
        }
    }

    /// A plan closed. `reason` is nullable.
    record PlanEnded(String eventId, String planId, Instant queuedAt, String reason) implements PlanEvent {
    }

    /// A plan was cancelled. `reason` is nullable.
    record PlanCancelled(String eventId, String planId, Instant queuedAt, String reason) implements PlanEvent {
    }

    /// A trade finished. `exit` and `realisedR` are nullable.
    record TradeClosed(String eventId, String planId, Instant queuedAt, String ticker, String direction,
            String outcome, double entry, Double exit, Double realisedR) implements PlanEvent {
    }

    /// A market-wide status changed; it belongs to no plan.
    record MarketStatusChanged(String eventId, Instant queuedAt, String statusKind, Map<String, Object> state)
            implements PlanEvent {

        /// Takes an unmodifiable copy that keeps JSON nulls.
        public MarketStatusChanged {
            state = Collections.unmodifiableMap(new LinkedHashMap<>(state));
        }

        @Override
        public String planId() {
            return null;
        }
    }

    /// Decodes a `plan-event.v1` record, or throws `InvalidEnvelopeException`.
    static PlanEvent decode(byte[] value) {
        JsonNode doc = EnvelopeCodec.readValidated(EnvelopeCodec.PLAN_EVENT, value);
        String type = doc.get("type").stringValue();
        return switch (type) {
            case "PlanCreated" -> planCreated(doc);
            case "PlanEnded" -> planEnded(doc);
            case "PlanCancelled" -> planCancelled(doc);
            case "TradeClosed" -> tradeClosed(doc);
            case "MarketStatusChanged" -> marketStatusChanged(doc);
            default -> throw new IllegalStateException("schema admitted an unknown type: " + type);
        };
    }

    private static PlanCreated planCreated(JsonNode doc) {
        JsonNode data = doc.get("data");
        List<Double> targets = new ArrayList<>();
        for (JsonNode target : data.get("targets").values()) {
            targets.add(asDouble(target, "targets"));
        }
        return new PlanCreated(eventId(doc), planId(doc), queuedAt(doc),
                data.get("ticker").stringValue(),
                data.get("direction").stringValue(),
                data.get("strategy").stringValue(),
                number(data, "entry"),
                number(data, "stop"),
                targets,
                numberOrNull(data, "risk_r"),
                EnvelopeCodec.textOrNull(data, "horizon"),
                EnvelopeCodec.instantOrNull(data, "analysed_at"));
    }

    private static PlanEnded planEnded(JsonNode doc) {
        return new PlanEnded(eventId(doc), planId(doc), queuedAt(doc),
                EnvelopeCodec.textOrNull(doc.get("data"), "reason"));
    }

    private static PlanCancelled planCancelled(JsonNode doc) {
        return new PlanCancelled(eventId(doc), planId(doc), queuedAt(doc),
                EnvelopeCodec.textOrNull(doc.get("data"), "reason"));
    }

    private static TradeClosed tradeClosed(JsonNode doc) {
        JsonNode data = doc.get("data");
        return new TradeClosed(eventId(doc), planId(doc), queuedAt(doc),
                data.get("ticker").stringValue(),
                data.get("direction").stringValue(),
                data.get("outcome").stringValue(),
                number(data, "entry"),
                numberOrNull(data, "exit"),
                numberOrNull(data, "realised_r"));
    }

    private static MarketStatusChanged marketStatusChanged(JsonNode doc) {
        JsonNode data = doc.get("data");
        return new MarketStatusChanged(eventId(doc), queuedAt(doc),
                data.get("status_kind").stringValue(),
                EnvelopeCodec.MAPPER.convertValue(data.get("state"), new TypeReference<Map<String, Object>>() {}));
    }

    private static String eventId(JsonNode doc) {
        return doc.get("event_id").stringValue();
    }

    private static String planId(JsonNode doc) {
        return doc.get("plan_id").stringValue();
    }

    private static Instant queuedAt(JsonNode doc) {
        return EnvelopeCodec.instantOrNull(doc, "queued_at");
    }

    private static Double numberOrNull(JsonNode data, String field) {
        JsonNode node = data.get(field);
        return node.isNull() ? null : asDouble(node, field);
    }

    private static double number(JsonNode data, String field) {
        return asDouble(data.get(field), field);
    }

    /// The schema bounds no magnitude; Jackson's own refusal quotes the whole number.
    private static double asDouble(JsonNode node, String field) {
        try {
            return node.doubleValue();
        } catch (JacksonException e) {
            throw new InvalidEnvelopeException(InvalidEnvelopeException.REASON_SCHEMA, field + " is out of range");
        }
    }
}
