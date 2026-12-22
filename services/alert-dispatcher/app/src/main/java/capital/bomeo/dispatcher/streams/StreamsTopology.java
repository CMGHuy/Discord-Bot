package capital.bomeo.dispatcher.streams;

import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import capital.bomeo.dispatcher.kafka.KafkaConfig;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import java.time.Duration;
import java.util.List;
import org.apache.kafka.common.serialization.Deserializer;
import org.apache.kafka.common.serialization.Serde;
import org.apache.kafka.common.serialization.Serdes;
import org.apache.kafka.common.serialization.Serializer;
import org.apache.kafka.streams.StreamsBuilder;
import org.apache.kafka.streams.kstream.Consumed;
import org.apache.kafka.streams.kstream.Grouped;
import org.apache.kafka.streams.kstream.Materialized;
import org.apache.kafka.streams.kstream.Produced;
import org.apache.kafka.streams.kstream.Suppressed;
import org.apache.kafka.streams.kstream.TimeWindows;
import org.apache.kafka.streams.state.Stores;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.annotation.EnableKafkaStreams;

/// v276: the Kafka Streams topology over `plan-events.v1` and `delivery-results.v1`.
public final class StreamsTopology {

    public static final String PLAN_EVENTS = "plan-events.v1";
    static final String PLAN_STATE = "plan-state.v1";
    static final String LATE_EVENTS_DROPPED = "late_events_dropped";
    static final String DELIVERY_STATS = "delivery-stats.v1";
    public static final String STATS_STORE = "delivery-stats-store";
    public static final String STATS_KEY = "all";
    static final Duration STATS_WINDOW = Duration.ofMinutes(1);
    static final Duration STATS_GRACE = Duration.ofSeconds(30);
    static final Duration STATS_RETENTION = Duration.ofHours(24);

    private static final Logger LOG = LoggerFactory.getLogger(StreamsTopology.class);

    private final MeterRegistry registry;

    public StreamsTopology(MeterRegistry registry) {
        this.registry = registry;
    }

    /// Adds every branch to the builder.
    public void build(StreamsBuilder builder) {
        planState(builder);
        deliveryStats(builder);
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

    /// `delivery-results.v1` -> one-minute windows in `delivery-stats-store` -> `delivery-stats.v1`, one
    /// final record per closed window. The constant key merges every partition into one count.
    private void deliveryStats(StreamsBuilder builder) {
        builder.stream(KafkaConfig.TOPIC_RESULTS, Consumed.with(Serdes.String(), Serdes.ByteArray())
                        .withTimestampExtractor(new DeliveryStats.CompletedAtExtractor()))
                .flatMapValues(StreamsTopology::parseOrSkip)
                .selectKey((_, _) -> STATS_KEY)
                .groupByKey(Grouped.with("delivery-stats", Serdes.String(),
                        jsonSerde(DeliveryStats.DeliveryResultView.class)))
                .windowedBy(TimeWindows.ofSizeAndGrace(STATS_WINDOW, STATS_GRACE))
                // Streams hands the initializer's value straight to the aggregator, which opens the window.
                .aggregate(() -> null,
                        (_, view, stats) -> (stats == null ? new DeliveryStats(view.minute()) : stats).add(view),
                        Materialized.<String, DeliveryStats>as(Stores.inMemoryWindowStore(
                                        STATS_STORE, STATS_RETENTION, STATS_WINDOW, false))
                                .withKeySerde(Serdes.String())
                                .withValueSerde(jsonSerde(DeliveryStats.class)))
                .suppress(Suppressed.untilWindowCloses(Suppressed.BufferConfig.unbounded()))
                .toStream((window, _) -> window.window().startTime().toString())
                .to(DELIVERY_STATS, Produced.with(Serdes.String(), jsonSerde(DeliveryStats.class)));
    }

    /// An unreadable result yields nothing, so it never stops the stream thread.
    private static List<DeliveryStats.DeliveryResultView> parseOrSkip(byte[] value) {
        try {
            return List.of(DeliveryStats.DeliveryResultView.parse(value));
        } catch (InvalidEnvelopeException e) {
            LOG.warn("delivery result dropped cause={}", e.reason());
            return List.of();
        }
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

    /// Hands the topology to Spring Kafka's `StreamsBuilderFactoryBean`, which starts it.
    @Configuration(proxyBeanMethods = false)
    @EnableKafkaStreams
    static class Wiring {

        @Bean
        StreamsTopology streamsTopology(StreamsBuilder builder, MeterRegistry registry) {
            StreamsTopology topology = new StreamsTopology(registry);
            topology.build(builder);
            return topology;
        }
    }
}
