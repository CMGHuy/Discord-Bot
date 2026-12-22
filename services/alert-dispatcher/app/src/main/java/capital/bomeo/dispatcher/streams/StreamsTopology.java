package capital.bomeo.dispatcher.streams;

import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import java.util.List;
import org.apache.kafka.common.serialization.Deserializer;
import org.apache.kafka.common.serialization.Serde;
import org.apache.kafka.common.serialization.Serdes;
import org.apache.kafka.common.serialization.Serializer;
import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.kstream.Consumed;
import org.apache.kafka.streams.kstream.Produced;
import org.apache.kafka.streams.state.Stores;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/// v276: the Kafka Streams topology over `plan-events.v1`.
final class StreamsTopology {

    static final String PLAN_EVENTS = "plan-events.v1";
    static final String PLAN_STATE = "plan-state.v1";
    static final String LATE_EVENTS_DROPPED = "late_events_dropped";

    private static final Logger LOG = LoggerFactory.getLogger(StreamsTopology.class);

    private final MeterRegistry registry;

    StreamsTopology(MeterRegistry registry) {
        this.registry = registry;
    }

    /// Adds every branch to the builder.
    void build(StreamsBuilder builder) {
        planState(builder);
    }

    /// `plan-events.v1` -> `plan-state-store` -> `plan-state.v1`.
    private void planState(StreamsBuilder builder) {
        Counter lateEventsDropped = Counter.builder(LATE_EVENTS_DROPPED)
                .description("plan events dropped because their plan was already evicted")
                .register(registry);
        builder.addStateStore(Stores.keyValueStoreBuilder(
                Stores.inMemoryKeyValueStore(PlanStateProcessor.STORE),
                Serdes.String(), jsonSerde(PlanState.class)));
        builder.addStateStore(Stores.keyValueStoreBuilder(
                Stores.inMemoryKeyValueStore(PlanStateProcessor.ENDED_STORE),
                Serdes.String(), Serdes.Long()));
        builder.stream(PLAN_EVENTS, Consumed.with(Serdes.String(), Serdes.ByteArray()))
                .flatMapValues(StreamsTopology::decodeOrSkip)
                .filter((_, event) -> !(event instanceof PlanEvent.MarketStatusChanged))
                .process(() -> new PlanStateProcessor(lateEventsDropped),
                        PlanStateProcessor.STORE, PlanStateProcessor.ENDED_STORE)
                .to(PLAN_STATE, Produced.with(Serdes.String(), jsonSerde(PlanState.class)));
    }

    /// An unreadable record yields nothing, so it never stops the stream thread.
    private static List<PlanEvent> decodeOrSkip(byte[] value) {
        try {
            return List.of(PlanEvent.decode(value));
        } catch (InvalidEnvelopeException e) {
            LOG.warn("plan event dropped cause={}", e.reason());
            return List.of();
        }
    }

    /// JSON through the shared mapper; null passes both ways, so tombstones do too.
    static <T> Serde<T> jsonSerde(Class<T> type) {
        Serializer<T> serializer = (_, value) ->
                value == null ? null : EnvelopeCodec.MAPPER.writeValueAsBytes(value);
        Deserializer<T> deserializer = (_, bytes) ->
                bytes == null ? null : EnvelopeCodec.MAPPER.readValue(bytes, type);
        return Serdes.serdeFrom(serializer, deserializer);
    }
}
