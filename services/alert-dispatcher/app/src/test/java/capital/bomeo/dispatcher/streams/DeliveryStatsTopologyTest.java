package capital.bomeo.dispatcher.streams;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.*;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;
import org.apache.kafka.common.serialization.*;
import org.apache.kafka.streams.*;
import org.apache.kafka.streams.state.WindowStore;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-33: delivery-results.v1 -> one-minute windows -> delivery-stats.v1, and the histogram maths.
class DeliveryStatsTopologyTest {

    static final Path RESULTS = Path.of(System.getProperty("contracts.dir"), "fixtures", "delivery-result");
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Instant T0 = Instant.parse("2026-12-16T15:00:00Z");
    static final Map<String, Long> TWO_POSTS = new LinkedHashMap<>(Map.of("mirror", 1000L, "full", 2000L));

    TopologyTestDriver driver;
    TestInputTopic<String, byte[]> results;
    TestOutputTopic<String, DeliveryStats> stats;
    WindowStore<String, DeliveryStats> windows;

    @BeforeEach
    void start() {
        StreamsBuilder builder = new StreamsBuilder();
        new StreamsTopology(new SimpleMeterRegistry()).build(builder);
        Properties props = new Properties();
        props.put(StreamsConfig.APPLICATION_ID_CONFIG, "delivery-stats-test");
        props.put(StreamsConfig.BOOTSTRAP_SERVERS_CONFIG, "unused:9092");
        driver = new TopologyTestDriver(builder.build(), props, T0);
        results = driver.createInputTopic("delivery-results.v1", new StringSerializer(), new ByteArraySerializer());
        stats = driver.createOutputTopic(StreamsTopology.DELIVERY_STATS, new StringDeserializer(),
                StreamsTopology.jsonSerde(DeliveryStats.class).deserializer());
        windows = driver.getWindowStore(StreamsTopology.STATS_STORE);
    }

    @AfterEach
    void stop() {
        driver.close();
    }

    /// A fixture result of `kind`, completed at `completedAt`, one landed post per role with the given hop latency.
    static byte[] result(String kind, String eventId, Instant completedAt, Map<String, Long> latencyByRole)
            throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(RESULTS.resolve(kind + ".json")));
        Instant handedOff = completedAt.minusSeconds(30);
        node.put("event_id", eventId);
        node.put("handed_off_at", handedOff.toString());
        node.put("completed_at", completedAt.toString());
        ArrayNode posts = (ArrayNode) node.get("posts");
        ObjectNode template = posts.isEmpty() ? null : (ObjectNode) posts.get(0).deepCopy();
        posts.removeAll();
        latencyByRole.forEach((role, ms) -> posts.add(template.deepCopy()
                .put("role", role).put("acked_at", handedOff.plusMillis(ms).toString())));
        return JSON.writeValueAsBytes(node);
    }

    void pipe(String kind, String eventId, Instant completedAt, Map<String, Long> latencies) throws Exception {
        results.pipeInput(eventId, result(kind, eventId, completedAt, latencies));
    }

    @Test
    void resultsUnderDifferentKeysMergeIntoOneWindow() throws Exception {
        pipe("delivered", "e-1", T0.plusSeconds(10), TWO_POSTS);
        pipe("delivered", "e-2", T0.plusSeconds(20), TWO_POSTS);
        pipe("delivered", "e-3", T0.plusSeconds(30), TWO_POSTS);
        pipe("rejected", "e-4", T0.plusSeconds(40), Map.of());
        DeliveryStats window = windows.fetch(StreamsTopology.STATS_KEY, T0.toEpochMilli());
        assertEquals(T0, window.windowStart());
        assertEquals(3, window.count("delivered"));
        assertEquals(1, window.count("rejected"));
        assertEquals(0, window.count("expired"));
        assertEquals(6, window.latency().total());
        assertEquals(3, window.byRole().get("mirror").total());
        assertEquals(2000L, window.byRole().get("full").percentile(0.95));
    }

    @Test
    void aLateRecordInsideTheGraceCountsAndOnePastItIsDropped() throws Exception {
        pipe("delivered", "e-1", T0.plusSeconds(10), TWO_POSTS);
        pipe("delivered", "e-2", T0.plusSeconds(80), TWO_POSTS);       // stream time 15:01:20
        pipe("delivered", "e-3", T0.plusSeconds(50), TWO_POSTS);       // late, window closes at 15:01:30
        assertEquals(2, windows.fetch(StreamsTopology.STATS_KEY, T0.toEpochMilli()).count("delivered"));
        pipe("delivered", "e-4", T0.plusSeconds(125), TWO_POSTS);      // stream time past the grace
        pipe("delivered", "e-5", T0.plusSeconds(55), TWO_POSTS);       // too late
        assertEquals(2, windows.fetch(StreamsTopology.STATS_KEY, T0.toEpochMilli()).count("delivered"));
    }

    @Test
    void suppressionEmitsOneFinalRecordPerClosedWindow() throws Exception {
        pipe("delivered", "e-1", T0.plusSeconds(5), TWO_POSTS);
        pipe("partial", "e-2", T0.plusSeconds(15), Map.of("mirror", 700L));
        pipe("delivered", "e-3", T0.plusSeconds(70), TWO_POSTS);
        assertTrue(stats.isEmpty(), "the 15:00 window is still inside its grace");
        pipe("delivered", "e-4", T0.plusSeconds(121), TWO_POSTS);
        var emitted = stats.readKeyValuesToList();
        assertEquals(1, emitted.size());
        assertEquals("2026-12-16T15:00:00Z", emitted.getFirst().key);
        DeliveryStats closed = emitted.getFirst().value;
        assertEquals(1, closed.count("delivered"));
        assertEquals(1, closed.count("partial"));
        assertEquals(3, closed.latency().total());
    }

    @Test
    void anUnreadableResultIsSkipped() throws Exception {
        results.pipeInput("e-x", "{".getBytes(UTF_8));
        pipe("delivered", "e-1", T0.plusSeconds(10), TWO_POSTS);
        assertEquals(1, windows.fetch(StreamsTopology.STATS_KEY, T0.toEpochMilli()).count("delivered"));
    }

    @Test
    void thePercentileComesFromTheMergedHistogramNeverTheMeanOfMinutes() {
        LatencyHistogram first = LatencyHistogram.empty();
        for (int i = 0; i < 19; i++) first = first.record(100);
        first = first.record(5000);
        LatencyHistogram second = LatencyHistogram.empty();
        for (int i = 0; i < 20; i++) second = second.record(4000);
        assertEquals(100L, first.percentile(0.95));
        assertEquals(4000L, second.percentile(0.95));
        assertEquals(5000L, first.merge(second).percentile(0.95));      // the mean of minutes would say 2050
        DeliveryStats a = new DeliveryStats(T0), b = new DeliveryStats(T0.plusSeconds(60));
        assertEquals(T0, a.merge(b).windowStart());
    }

    @Test
    void mergingAnEarlierWindowIntoALaterOneSumsBothAndKeepsTheEarlierStart() {
        LatencyHistogram fast = LatencyHistogram.empty().record(100);
        LatencyHistogram slow = LatencyHistogram.empty().record(4000);
        DeliveryStats earlier = new DeliveryStats(T0, Map.of("delivered", 2L, "rejected", 1L),
                fast.merge(slow), Map.of("mirror", fast, "full", slow));
        DeliveryStats later = new DeliveryStats(T0.plusSeconds(60), Map.of("delivered", 3L, "expired", 4L),
                slow.merge(slow), Map.of("mirror", slow, "single", slow));

        DeliveryStats merged = later.merge(earlier);

        assertEquals(T0, merged.windowStart());
        assertEquals(Map.of("delivered", 5L, "rejected", 1L, "expired", 4L), merged.counts());
        assertEquals(fast.merge(slow).merge(slow).merge(slow), merged.latency());
        assertEquals(Map.of("mirror", fast.merge(slow), "full", slow, "single", slow), merged.byRole());
    }

    @Test
    void bucketsBoundsAndEdges() {
        LatencyHistogram h = LatencyHistogram.empty().record(100).record(101).record(30000).record(30001).record(-5);
        assertEquals(List.of(2L, 1L, 0L, 0L, 0L, 0L, 0L, 0L, 1L, 1L), h.counts());
        assertEquals(30001L, h.max());
        assertEquals(900L, LatencyHistogram.empty().record(900).percentile(0.95));      // capped at the max seen
        assertEquals(45000L, LatencyHistogram.empty().record(45000).percentile(0.99));  // the +inf bucket
        assertNull(LatencyHistogram.empty().percentile(0.95));
        assertThrows(IllegalArgumentException.class, () -> h.percentile(0.0));
        assertThrows(IllegalArgumentException.class, () -> new LatencyHistogram(List.of(1L), 0));
    }

    @Test
    void theWindowConstructorValidatesBeforeDelegatingAndTheJsonIsSnakeCase() {
        assertThrows(NullPointerException.class, () -> new DeliveryStats((Instant) null));
        assertThrows(IllegalArgumentException.class, () -> new DeliveryStats(T0.plusSeconds(1)));
        DeliveryStats empty = new DeliveryStats(T0);
        assertEquals(0, empty.count("delivered"));
        assertEquals(0, empty.latency().total());
        var serde = StreamsTopology.jsonSerde(DeliveryStats.class);
        byte[] bytes = serde.serializer().serialize("t", empty);
        String json = new String(bytes, UTF_8);
        assertTrue(json.contains("\"window_start\":\"2026-12-16T15:00:00Z\"") && json.contains("\"by_role\""), json);
        assertEquals(empty, serde.deserializer().deserialize("t", bytes));
    }
}
