package capital.bomeo.dispatcher.streams;

import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.streams.processor.TimestampExtractor;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.PropertyNamingStrategies;
import tools.jackson.databind.annotation.JsonNaming;

/// v276: delivery outcomes and latencies over a window that starts on a whole minute.
///
/// `counts` is keyed by result kind; `latency` covers every landed post and `byRole` splits it by role.
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record DeliveryStats(Instant windowStart, Map<String, Long> counts, LatencyHistogram latency,
        Map<String, LatencyHistogram> byRole) {

    /// The result kinds of `delivery-result.v1`.
    public static final List<String> KINDS = List.of("delivered", "partial", "retryable", "expired", "rejected");

    /// Takes unmodifiable copies of the maps.
    public DeliveryStats {
        counts = Map.copyOf(counts);
        byRole = Map.copyOf(byRole);
    }

    /// An empty window. JEP 513: the start is validated before delegating.
    public DeliveryStats(Instant windowStart) {
        Objects.requireNonNull(windowStart, "windowStart");
        if (!windowStart.equals(windowStart.truncatedTo(ChronoUnit.MINUTES))) {
            throw new IllegalArgumentException("window start must be on a whole minute");
        }
        LatencyHistogram empty = LatencyHistogram.empty();
        this(windowStart, Map.of(), empty, Map.of());
    }

    /// This window plus one result.
    DeliveryStats add(DeliveryResultView view) {
        Map<String, Long> nextCounts = new HashMap<>(counts);
        nextCounts.merge(view.kind(), 1L, Long::sum);
        LatencyHistogram nextLatency = latency;
        Map<String, LatencyHistogram> nextByRole = new HashMap<>(byRole);
        for (DeliveryResultView.RoleLatency post : view.latencies()) {
            nextLatency = nextLatency.record(post.ms());
            nextByRole.put(post.role(),
                    nextByRole.getOrDefault(post.role(), LatencyHistogram.empty()).record(post.ms()));
        }
        return new DeliveryStats(windowStart, nextCounts, nextLatency, nextByRole);
    }

    /// Both windows' results, under the earlier start.
    public DeliveryStats merge(DeliveryStats other) {
        Map<String, Long> sum = new HashMap<>(counts);
        other.counts.forEach((kind, count) -> sum.merge(kind, count, Long::sum));
        Map<String, LatencyHistogram> roles = new HashMap<>(byRole);
        other.byRole.forEach((role, histogram) -> roles.merge(role, histogram, LatencyHistogram::merge));
        Instant start = windowStart.isBefore(other.windowStart) ? windowStart : other.windowStart;
        return new DeliveryStats(start, sum, latency.merge(other.latency), roles);
    }

    /// The number of results of `kind`.
    public long count(String kind) {
        return counts.getOrDefault(kind, 0L);
    }

    /// The parts of one `delivery-result.v1` record that the statistics need.
    public record DeliveryResultView(String kind, Instant completedAt, List<RoleLatency> latencies) {

        /// One landed post's hand-off-to-ack time.
        public record RoleLatency(String role, long ms) {
        }

        /// Takes an unmodifiable copy of the latencies.
        public DeliveryResultView {
            latencies = List.copyOf(latencies);
        }

        /// Reads a schema-checked record; throws `InvalidEnvelopeException` when it is not one.
        public static DeliveryResultView parse(byte[] value) {
            JsonNode doc = EnvelopeCodec.readValidated(EnvelopeCodec.DELIVERY_RESULT, value);
            Instant handedOffAt = EnvelopeCodec.instantOrNull(doc, "handed_off_at");
            List<RoleLatency> latencies = new ArrayList<>();
            for (JsonNode post : doc.get("posts").values()) {
                Instant ackedAt = EnvelopeCodec.instantOrNull(post, "acked_at");
                latencies.add(new RoleLatency(post.get("role").stringValue(),
                        Math.max(0, Duration.between(handedOffAt, ackedAt).toMillis())));
            }
            return new DeliveryResultView(doc.get("kind").stringValue(),
                    EnvelopeCodec.instantOrNull(doc, "completed_at"), latencies);
        }

        /// The one-minute window this result falls in.
        Instant minute() {
            return completedAt.truncatedTo(ChronoUnit.MINUTES);
        }
    }

    /// Event time is `completed_at`. Never throws: an unreadable record keeps the partition's time.
    static final class CompletedAtExtractor implements TimestampExtractor {

        @Override
        public long extract(ConsumerRecord<Object, Object> record, long partitionTime) {
            long fallback = partitionTime >= 0 ? partitionTime : record.timestamp();
            try {
                Instant completedAt = EnvelopeCodec.instantOrNull(
                        EnvelopeCodec.MAPPER.readTree((byte[]) record.value()), "completed_at");
                return completedAt == null ? fallback : completedAt.toEpochMilli();
            } catch (RuntimeException e) {
                return fallback;
            }
        }
    }
}
