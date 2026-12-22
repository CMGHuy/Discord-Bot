package capital.bomeo.dispatcher.streams;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.streams.PlanEvent.PlanCreated;
import capital.bomeo.dispatcher.streams.PlanState.Status;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Properties;
import org.apache.kafka.common.serialization.*;
import org.apache.kafka.streams.*;
import org.apache.kafka.streams.state.KeyValueStore;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-32: plan-events.v1 -> plan-state-store and plan-state.v1; eviction; the ended-plan guard.
class PlanStateProcessorTest {

    static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures", "plan-event");
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Instant T0 = Instant.parse("2026-12-16T15:00:00Z");

    SimpleMeterRegistry registry;
    TopologyTestDriver driver;
    TestInputTopic<String, byte[]> events;
    TestOutputTopic<String, PlanState> states;
    KeyValueStore<String, PlanState> store;
    KeyValueStore<String, Long> ended;

    @BeforeEach
    void start() {
        registry = new SimpleMeterRegistry();
        StreamsBuilder builder = new StreamsBuilder();
        new StreamsTopology(registry).build(builder);
        Properties props = new Properties();
        props.put(StreamsConfig.APPLICATION_ID_CONFIG, "plan-state-test");
        props.put(StreamsConfig.BOOTSTRAP_SERVERS_CONFIG, "unused:9092");
        driver = new TopologyTestDriver(builder.build(), props, T0);
        events = driver.createInputTopic(StreamsTopology.PLAN_EVENTS, new StringSerializer(), new ByteArraySerializer());
        states = driver.createOutputTopic(StreamsTopology.PLAN_STATE, new StringDeserializer(),
                StreamsTopology.jsonSerde(PlanState.class).deserializer());
        store = driver.getKeyValueStore(PlanStateProcessor.STORE);
        ended = driver.getKeyValueStore(PlanStateProcessor.ENDED_STORE);
    }

    @AfterEach
    void stop() {
        driver.close();
    }

    static byte[] event(String type, String planId, String eventId, Instant queuedAt) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve(type + ".json")));
        node.put("event_id", eventId);
        node.put("queued_at", queuedAt.toString());
        if (planId != null) node.put("plan_id", planId);
        return JSON.writeValueAsBytes(node);
    }

    void pipe(String type, String planId, String eventId, Instant at) throws Exception {
        events.pipeInput(planId == null ? "market_shock" : planId, event(type, planId, eventId, at));
    }

    double lateDropped() {
        return registry.get(StreamsTopology.LATE_EVENTS_DROPPED).counter().count();
    }

    @Test
    void aCreatedPlanIsOpenWithItsInitialRisk() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        PlanState state = store.get("p-1");
        assertEquals(Status.OPEN, state.status());
        assertEquals("AAPL", state.ticker());
        assertEquals(5.5, state.initialRisk());
        assertEquals(List.of(196.0, 204.0), state.targets());
        assertEquals(T0, state.createdAt());
        assertEquals("e-1", state.lastEventId());
        assertEquals(state, states.readValue());
    }

    @Test
    void eachEndEventSetsItsStatus() throws Exception {
        pipe("PlanCreated", "p-c", "e-1", T0);
        pipe("PlanCancelled", "p-c", "e-2", T0.plusSeconds(60));
        pipe("PlanCreated", "p-e", "e-3", T0);
        pipe("PlanEnded", "p-e", "e-4", T0.plusSeconds(60));
        pipe("PlanCreated", "p-t", "e-5", T0);
        pipe("TradeClosed", "p-t", "e-6", T0.plusSeconds(90));
        assertEquals(Status.CANCELLED, store.get("p-c").status());
        assertEquals(Status.CLOSED, store.get("p-e").status());
        PlanState traded = store.get("p-t");
        assertEquals(Status.CLOSED, traded.status());
        assertNotNull(traded.outcome());
        assertEquals(T0.plusSeconds(90), traded.endedAt());
    }

    @Test
    void theFirstTerminalEventWinsAndLaterOnesOnlyFillGaps() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        pipe("TradeClosed", "p-1", "e-2", T0.plusSeconds(60));
        pipe("PlanCancelled", "p-1", "e-3", T0.plusSeconds(120));
        PlanState state = store.get("p-1");
        assertEquals(Status.CLOSED, state.status());
        assertEquals(T0.plusSeconds(60), state.endedAt());
        assertEquals("e-3", state.lastEventId());
    }

    @Test
    void anEndThatOutranItsCreationIsMergedNotOverwritten() throws Exception {
        pipe("PlanEnded", "p-1", "e-2", T0.plusSeconds(60));
        assertEquals(Status.CLOSED, store.get("p-1").status());
        assertNull(store.get("p-1").createdAt());
        pipe("PlanCreated", "p-1", "e-1", T0);
        PlanState state = store.get("p-1");
        assertEquals(Status.CLOSED, state.status());
        assertEquals("AAPL", state.ticker());
        assertEquals(5.5, state.initialRisk());
        assertEquals(T0.plusSeconds(60), state.endedAt());
    }

    @Test
    void aTradeClosedForAnUnseenPlanFillsTickerDirectionAndEntry() throws Exception {
        pipe("TradeClosed", "p-1", "e-1", T0);
        PlanState state = store.get("p-1");
        assertEquals("NVDA", state.ticker());
        assertEquals("bullish", state.direction());
        assertEquals(100.0, state.entry());
        assertNull(state.createdAt());
    }

    @Test
    void aReplayedEventForwardsNothing() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        pipe("PlanCreated", "p-1", "e-1", T0);
        assertEquals(1, states.readValuesToList().size());
    }

    @Test
    void statusEventsAndUnreadableRecordsNeverEnterTheStore() throws Exception {
        pipe("MarketStatusChanged", null, "e-9", T0);
        events.pipeInput("p-x", "{".getBytes(UTF_8));
        assertTrue(states.isEmpty());
        assertNull(store.get("market_shock"));
        assertNull(store.get("p-x"));
    }

    @Test
    void anEndedPlanIsEvictedAfterSevenDaysWithATombstone() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        pipe("PlanEnded", "p-1", "e-2", T0);
        pipe("PlanCreated", "p-open", "e-3", T0);
        states.readValuesToList();
        driver.advanceWallClockTime(Duration.ofDays(7));                 // ended exactly 7 d ago: kept
        assertNotNull(store.get("p-1"));
        driver.advanceWallClockTime(PlanStateProcessor.PUNCTUATE_EVERY);
        assertNull(store.get("p-1"));
        assertNotNull(store.get("p-open"));                              // open plans are never evicted
        var tombstone = states.readKeyValue();
        assertEquals("p-1", tombstone.key);
        assertNull(tombstone.value);
        assertNotNull(ended.get("p-1"));
    }

    @Test
    void aLateEventForAnEvictedPlanIsDroppedAndCountedUntilTheGuardExpires() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        pipe("PlanCancelled", "p-1", "e-2", T0);
        driver.advanceWallClockTime(Duration.ofDays(7).plus(PlanStateProcessor.PUNCTUATE_EVERY));
        states.readValuesToList();
        pipe("TradeClosed", "p-1", "e-3", T0.plusSeconds(60));
        assertNull(store.get("p-1"));
        assertTrue(states.isEmpty());
        assertEquals(1.0, lateDropped());
        driver.advanceWallClockTime(Duration.ofDays(30).plus(PlanStateProcessor.PUNCTUATE_EVERY));
        assertNull(ended.get("p-1"));
    }

    @Test
    void theCreationConstructorValidatesBeforeDelegating() {
        assertThrows(NullPointerException.class, () -> new PlanState((PlanCreated) null));
        PlanCreated flat = new PlanCreated("e", "p", T0, "AAPL", "bullish", "RSI", 100.0, 100.0,
                List.of(110.0), 0.0, "2w", null);
        assertThrows(IllegalArgumentException.class, () -> new PlanState(flat));
        PlanCreated nan = new PlanCreated("e", "p", T0, "AAPL", "bullish", "RSI", Double.NaN, 99.0,
                List.of(110.0), null, "2w", null);
        assertThrows(IllegalArgumentException.class, () -> new PlanState(nan));
        PlanCreated shortPlan = new PlanCreated("e", "p", T0, "AAPL", "bearish", "RSI", 100.0, 104.0,
                List.of(90.0), null, "2w", null);
        assertEquals(4.0, new PlanState(shortPlan).initialRisk());
    }

    @Test
    void theStateIsSnakeCaseJsonAndRoundTrips() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        PlanState state = store.get("p-1");
        var serde = StreamsTopology.jsonSerde(PlanState.class);
        byte[] bytes = serde.serializer().serialize("t", state);
        String json = new String(bytes, UTF_8);
        assertTrue(json.contains("\"plan_id\":\"p-1\""), json);
        assertTrue(json.contains("\"initial_risk\":5.5"), json);
        assertTrue(json.contains("\"created_at\":\"2026-12-16T15:00:00Z\""), json);
        assertEquals(state, serde.deserializer().deserialize("t", bytes));
        assertNull(serde.serializer().serialize("t", null));
        assertNull(serde.deserializer().deserialize("t", null));
    }

    @Test
    void anOlderEndReplayedAfterALaterOneChangesNothing() throws Exception {
        pipe("PlanCreated", "p-1", "e-1", T0);
        pipe("PlanEnded", "p-1", "e-2", T0.plusSeconds(60));
        pipe("TradeClosed", "p-1", "e-3", T0.plusSeconds(90));
        states.readValuesToList();
        pipe("PlanEnded", "p-1", "e-2", T0.plusSeconds(60));
        assertTrue(states.isEmpty());
        assertEquals("e-3", store.get("p-1").lastEventId());
    }

    @Test
    void aPlanWithNoInitialRiskIsDroppedNotStored() throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(event("PlanCreated", "p-1", "e-1", T0));
        ObjectNode data = (ObjectNode) node.get("data");
        data.set("stop", data.get("entry"));
        events.pipeInput("p-1", JSON.writeValueAsBytes(node));
        assertNull(store.get("p-1"));
        assertTrue(states.isEmpty());
    }
}
