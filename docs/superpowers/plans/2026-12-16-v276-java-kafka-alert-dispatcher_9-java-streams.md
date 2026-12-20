# v276 — Java 25 + Kafka alert dispatcher, part 9: Streams projections, interactive queries, health and metrics

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-32..V276-35. V276-32 builds the plan-state projection with the Processor API: `plan-events.v1` → an in-memory `plan-state-store` → the compacted `plan-state.v1`, with a wall-clock punctuator that evicts ended plans and a guard store that keeps an evicted plan from coming back. V276-33 adds the delivery-stats windows (one constant key, 1-minute tumbling windows, fixed-bucket latency histograms, suppression to `delivery-stats.v1`) and wires the Streams app into Spring. V276-34 serves both stores over HTTP, answering 503 with `Retry-After` while a store restores; its body keys are the contract the ops watch (V276-23) reads. V276-35 adds the Actuator health the compose healthcheck calls and the Micrometer meters, logged once a minute.

Abbreviations: `SVC` = `services/alert-dispatcher`, `J` = `SVC/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `SVC/app/src/test/java/capital/bomeo/dispatcher`. Every task verifies with `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=<Class>` from the repo root (naming an `*IT` class runs it through surefire too), then `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check` for the complexity gate. No task runs the whole Maven build or the Python suite.

**Contracts from other parts these tasks consume (rely on these names):**
- V276-24: `app/pom.xml` already has `kafka-streams`, `spring-boot-starter-actuator` (Micrometer), `spring-boot-starter-webmvc`, and in test scope `kafka-streams-test-utils`, `spring-boot-starter-test`, Testcontainers Kafka. No task in this part edits a pom. `application.yml` holds `spring.threads.virtual.enabled: true` and `server.port: 8080`.
- V276-25: `streams.PlanEvent` (sealed) with nested records `PlanCreated(String eventId, String planId, Instant queuedAt, String ticker, String direction, String strategy, double entry, double stop, List<Double> targets, Double riskR, String horizon, Instant analysedAt)`, `PlanEnded(eventId, planId, queuedAt, String reason)`, `PlanCancelled(eventId, planId, queuedAt, String reason)`, `TradeClosed(eventId, planId, queuedAt, String ticker, String direction, String outcome, double entry, Double exit, Double realisedR)`, `MarketStatusChanged(String eventId, Instant queuedAt, String statusKind, Map<String, Object> state)`; `PlanEvent.decode(byte[])` throws `envelope.InvalidEnvelopeException`. `envelope.EnvelopeCodec.MAPPER` (Jackson 3 `JsonMapper`), `EnvelopeCodec.readValidated(String schema, byte[])`, `EnvelopeCodec.DELIVERY_RESULT`, `EnvelopeCodec.instantOrNull`, `EnvelopeCodec.textOrNull`.
- V276-25b: `delivery-result.v1` documents: `kind` ∈ `delivered`/`partial`/`retryable`/`expired`/`rejected`, `handed_off_at`, `completed_at`, `posts[]` of `{role, channel_id, message_id, acked_at, digest}`.
- V276-30: bean `dispatcherClock` (`Clock`); the `spring.kafka` block (bootstrap `${KAFKA_BOOTSTRAP:kafka:9092}`); properties `dispatcher.discord.base-url`, `dispatcher.discord.token`, `dispatcher.discord.shadow-token`, `dispatcher.signing.secret`, `dispatcher.signing.previous-secret`; bean `discordTokens` (`DiscordTokens(String live, String shadow)`); `KafkaConfig.TOPIC_RESULTS`, `KafkaConfig.TOPIC_DLQ`.
- V276-31: `support.KafkaWireMockBase` (`@SpringBootTest`, protected static `KAFKA`, `DISCORD`, `JSON`; the six topics created once).
- V276-21 fixtures: `contracts/fixtures/plan-event/<Type>.json` (bare `plan-event.v1` value; `PlanCreated` is plan `p-AAPL`, entry 187.5, stop 182.0, targets `[196.0, 204.0]`) and `contracts/fixtures/delivery-result/<kind>.json` (the `alert-single` envelope; `delivered` has posts `mirror` then `full`, acked 1 s and 2 s after `handed_off_at` `2026-12-16T15:00:05+00:00`; `completed_at` 3 s after it).
- **V276-23 (part 6) reads this part's 503 and 200 bodies:** `counts.rejected`, `p95_ms` (null = an empty window), `p99_ms`, `window_minutes`, and the 503 body's `started_at`. V276-34 must expose exactly those keys.

# Phase 9 — Streams projections and operations

### Task V276-32: Plan-state projection: processor, eviction, ended-plan guard

**Model:** opus — a stateful exactly-once processor with wall-clock eviction and out-of-order merging; a wrong merge rule silently shows a wrong plan state.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanState.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanStateProcessor.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/StreamsTopology.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/PlanStateProcessorTest.java`

**Interfaces:**
- Consumes: V276-25 `PlanEvent` and its five nested records, `PlanEvent.decode(byte[])`, `InvalidEnvelopeException.reason()`, `EnvelopeCodec.MAPPER`; V276-21 `contracts/fixtures/plan-event/*.json`; Micrometer `MeterRegistry` (actuator, V276-24).
- Produces (V276-33, V276-34 and V276-45 rely on these exact names):
  - `record PlanState(String planId, String ticker, String direction, String strategy, Double entry, Double stop, List<Double> targets, Double initialRisk, String horizon, Instant analysedAt, Instant createdAt, Status status, String reason, String outcome, Double exit, Double realisedR, Instant endedAt, String lastEventId)`, annotated `@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)`, so its JSON (store, `plan-state.v1`, and V276-34's `GET /plans/{id}/state`) has the keys `plan_id`, `ticker`, `direction`, `strategy`, `entry`, `stop`, `targets`, `initial_risk`, `horizon`, `analysed_at`, `created_at`, `status`, `reason`, `outcome`, `exit`, `realised_r`, `ended_at`, `last_event_id`. Instants are ISO strings. Nested `enum Status { OPEN, CLOSED, CANCELLED }`. Members: `PlanState(PlanCreated created)` (JEP 513, below), `static PlanState unseen(String planId)`, `boolean ended()`, `PlanState apply(PlanEvent event)`.
  - `final class PlanStateProcessor implements Processor<String, PlanEvent, String, PlanState>`, constructor `PlanStateProcessor(Counter lateEventsDropped)`, constants `STORE = "plan-state-store"`, `ENDED_STORE = "ended-plan-ids"`, `PUNCTUATE_EVERY = Duration.ofMinutes(10)`, `EVICT_AFTER = Duration.ofDays(7)`, `GUARD_FOR = Duration.ofDays(30)`.
  - `final class StreamsTopology` with `PLAN_EVENTS = "plan-events.v1"`, `PLAN_STATE = "plan-state.v1"`, `LATE_EVENTS_DROPPED = "late_events_dropped"`; constructor `StreamsTopology(MeterRegistry registry)`; `void build(StreamsBuilder builder)` (V276-33 adds the stats branch and the Spring wiring); `static <T> Serde<T> jsonSerde(Class<T> type)` (`EnvelopeCodec.MAPPER`; a null value serialises to null bytes and null bytes deserialise to null, so tombstones pass).

**Decisions this task pins (spec § Java side `streams/`, Plan state; § Testing, Streams):**
- **Topology:** `plan-events.v1` (`Consumed.with(Serdes.String(), Serdes.ByteArray())`) → `flatMapValues` decoding with `PlanEvent.decode`; an `InvalidEnvelopeException` logs one WARN `plan event dropped cause=<reason()>` and yields no element, so a bad record never stops the stream thread → `filter` drops `MarketStatusChanged` (status events never enter the plan store) → `process(() -> new PlanStateProcessor(counter), STORE, ENDED_STORE)` → `to(PLAN_STATE, Produced.with(Serdes.String(), jsonSerde(PlanState.class)))`. Both stores are `Stores.inMemoryKeyValueStore` (no RocksDB) with changelogging left on, so a restart rebuilds them: `STORE` holds `String → PlanState` (`jsonSerde`), `ENDED_STORE` holds `String → Long` (epoch ms the plan was evicted). `counter` = `Counter.builder(LATE_EVENTS_DROPPED).description("plan events dropped because their plan was already evicted").register(registry)`.
- **`process(record)`** uses `event.planId()` as the key (it equals the record key; a null id returns at once):
  1. The id is in `ENDED_STORE` → increment the counter, log INFO `late plan event dropped plan=<id> type=<type()>`, forward nothing. A late event never resurrects a partial state.
  2. `state = STORE.get(id)`. `next` = `state.apply(event)` when `state` is not null; otherwise `new PlanState(created)` for a `PlanCreated`, or `PlanState.unseen(id).apply(event)` for an end event that outran its creation.
  3. An `IllegalArgumentException` from the JEP 513 constructor logs WARN `plan event dropped plan=<id> cause=<message>` and forwards nothing.
  4. `next.equals(state)` (a replayed event) → forward nothing. Otherwise `STORE.put(id, next)` and `context.forward(record.withKey(id).withValue(next))`.
- **Merge rules in `apply`** (an exhaustive pattern `switch`; every rule is idempotent, so a duplicate publish changes nothing):
  - `PlanCreated`: when `createdAt` is already set, return `this`. Otherwise take every creation field from `new PlanState(created)` and keep this state's end fields (`status`, `reason`, `outcome`, `exit`, `realisedR`, `endedAt`) when it has already ended.
  - `PlanEnded` → `CLOSED`, `PlanCancelled` → `CANCELLED`, `TradeClosed` → `CLOSED`. **The first terminal event sets `status` and `endedAt`** (its `queuedAt`); a later terminal event only fills `reason`, `outcome`, `exit`, `realisedR` (and `ticker`, `direction`, `entry` from a `TradeClosed`) where they are still null.
  - `MarketStatusChanged _` → `this` (filtered upstream; the case keeps the switch exhaustive without a `default`).
  - `lastEventId` becomes the applied event's `eventId()`, except where the rule returns `this`.
- **Eviction** (wall-clock punctuator, `context.schedule(PUNCTUATE_EVERY, PunctuationType.WALL_CLOCK_TIME, this::evict)`; `evict(long nowMs)` uses its argument as "now"): every state with `ended()` and `endedAt` strictly before `now - EVICT_AFTER` is deleted from `STORE`, its id is put in `ENDED_STORE` with `nowMs`, and a tombstone `new Record<>(id, null, nowMs)` is forwarded so the compacted topic forgets it too. Then every `ENDED_STORE` entry older than `now - GUARD_FOR` (the event topic's retention) is deleted. Ids are collected from a closed `KeyValueIterator` before any delete.

- [ ] **Step 1: Write the failing test**

Create `JT/streams/PlanStateProcessorTest.java`:

```java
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
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=PlanStateProcessorTest`
Expected: FAIL at `testCompile`: `cannot find symbol … StreamsTopology`.

- [ ] **Step 3: Implement `PlanState`**

`J/streams/PlanState.java`: the Produces record with a `///` Markdown doc comment (a plan's latest facts, display data only, Postgres stays the truth). The compact constructor requires `planId` and `status` non-null and stores `targets` as `List.copyOf` (empty list for null). `unseen(planId)` is every field null except `planId`, `status` `OPEN` and `targets` empty. `ended()` is `status != Status.OPEN` (not a bean getter, so it never appears in the JSON). `apply` is the Decisions' exhaustive switch, each branch a private helper so `apply` stays far under complexity 15.

The JEP 513 constructor is the one place in the service where work before `this(...)` matters; write it as:

```java
    /// A new plan from its creation event. JEP 513: the argument is validated and the initial risk is
    /// derived in statements before delegating, so no half-built state ever exists.
    public PlanState(PlanEvent.PlanCreated created) {
        Objects.requireNonNull(created, "created");
        if (!Double.isFinite(created.entry()) || !Double.isFinite(created.stop())) {
            throw new IllegalArgumentException("entry and stop must be finite");
        }
        double initialRisk = Math.abs(created.entry() - created.stop());
        if (initialRisk == 0.0) {
            throw new IllegalArgumentException("entry equals stop: no initial risk");
        }
        this(created.planId(), created.ticker(), created.direction(), created.strategy(),
                created.entry(), created.stop(), created.targets(), initialRisk, created.horizon(),
                created.analysedAt(), created.queuedAt(), Status.OPEN, null, null, null, null, null,
                created.eventId());
    }
```

`@JsonNaming` and `PropertyNamingStrategies` come from Jackson 3 (`tools.jackson.databind.annotation.JsonNaming`, `tools.jackson.databind.PropertyNamingStrategies`).

- [ ] **Step 4: Implement `PlanStateProcessor` and `StreamsTopology`**

`J/streams/PlanStateProcessor.java`: the Decisions' `init` (both stores from `context.getStateStore`, the punctuator), `process` and package-private `evict(long nowMs)`. SLF4J logger; no log line carries a record value. `///` doc comment naming the two stores, the 7 d eviction and the 30 d guard.

`J/streams/StreamsTopology.java`: the Decisions' topology in `build`, a private `planState(StreamsBuilder)` that `build` calls (V276-33 adds a sibling), the private static `decodeOrSkip(byte[]) -> List<PlanEvent>`, and `jsonSerde` via `Serdes.serdeFrom(serializer, deserializer)` with lambdas over `EnvelopeCodec.MAPPER.writeValueAsBytes` / `readValue(bytes, type)`. This task adds no Spring annotation: nothing starts the Streams app until V276-33 adds its configuration.

- [ ] **Step 5: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=PlanStateProcessorTest`
Expected: PASS, `Tests run: 10, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: exit 0, no `CyclomaticComplexity` line.

- [ ] **Step 6: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanState.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanStateProcessor.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/StreamsTopology.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/PlanStateProcessorTest.java
git commit -m "feat(v276): plan-state projection with wall-clock eviction and an ended-plan guard"
```

### Task V276-33: Delivery-stats windows: constant-key repartition, histogram, suppression

**Model:** sonnet — a DSL windowed aggregate whose window, grace and percentile rules are all pinned below and by `TopologyTestDriver` tests.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/LatencyHistogram.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/DeliveryStats.java`
- Modify: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/StreamsTopology.java` (stats branch, Spring wiring)
- Modify: `services/alert-dispatcher/app/src/main/resources/application.yml` (add `spring.kafka.streams`)
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/DeliveryStatsTopologyTest.java`

**Interfaces:**
- Consumes: V276-32 `StreamsTopology` (`build`, `jsonSerde`, the private `planState` branch); V276-30 `KafkaConfig.TOPIC_RESULTS` and the `spring.kafka` block; V276-25 `EnvelopeCodec.readValidated`, `DELIVERY_RESULT`, `MAPPER`, `textOrNull`, `instantOrNull`, `InvalidEnvelopeException`; V276-21 `contracts/fixtures/delivery-result/*.json`.
- Produces (V276-34 and V276-35 rely on these exact names):
  - `record LatencyHistogram(List<Long> counts, long max)`: `static final List<Long> BOUNDS_MS = List.of(100L, 250L, 500L, 1000L, 2000L, 5000L, 8000L, 15000L, 30000L)` (bucket upper bounds, inclusive; a tenth bucket holds everything above 30000, the `+inf` bucket); the compact constructor requires `counts.size() == BOUNDS_MS.size() + 1`, no negative count and `max >= 0`, and stores `List.copyOf`. Members: `static LatencyHistogram empty()`, `LatencyHistogram record(long ms)` (a negative value counts as 0), `LatencyHistogram merge(LatencyHistogram other)`, `long total()`, `Long percentile(double p)`.
  - `record DeliveryStats(Instant windowStart, Map<String, Long> counts, LatencyHistogram latency, Map<String, LatencyHistogram> byRole)`, `@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)` (JSON `window_start`, `counts`, `latency`, `by_role`); `static final List<String> KINDS = List.of("delivered", "partial", "retryable", "expired", "rejected")`; the JEP 513 constructor `DeliveryStats(Instant windowStart)`; `DeliveryStats add(DeliveryResultView view)`; `DeliveryStats merge(DeliveryStats other)` (sums counts and histograms, keeps the earlier `windowStart`); `long count(String kind)` (0 when absent).
  - Nested `record DeliveryStats.DeliveryResultView(String kind, Instant completedAt, List<RoleLatency> latencies)` with nested `record RoleLatency(String role, long ms)`, `static DeliveryResultView parse(byte[] value)` (throws `InvalidEnvelopeException`) and `Instant minute()` (`completedAt` truncated to minutes).
  - Nested `static final class DeliveryStats.CompletedAtExtractor implements TimestampExtractor`.
  - `StreamsTopology` constants `DELIVERY_STATS = "delivery-stats.v1"`, `STATS_STORE = "delivery-stats-store"`, `STATS_KEY = "all"`, `STATS_WINDOW = Duration.ofMinutes(1)`, `STATS_GRACE = Duration.ofSeconds(30)`, `STATS_RETENTION = Duration.ofHours(24)`; nested `@Configuration(proxyBeanMethods = false) @EnableKafkaStreams static class Wiring` with `@Bean StreamsTopology streamsTopology(StreamsBuilder builder, MeterRegistry registry)` (constructs, calls `build`, returns it). Spring Kafka's `StreamsBuilderFactoryBean` (bean `defaultKafkaStreamsBuilder`) then starts the app; V276-34 and V276-35 read the running `KafkaStreams` from it.

**Decisions this task pins (spec § Java side `streams/`, Delivery stats and Percentiles; Global Constraints, client budgets):**
- **Event time is `completed_at`.** `CompletedAtExtractor` reads `completed_at` from the record value (`EnvelopeCodec.instantOrNull(MAPPER.readTree(value), "completed_at")`); an unreadable value falls back to `partitionTime` when it is `>= 0`, else the record timestamp. With windows aligned to the epoch, a result's 1-minute window start is exactly `view.minute()`, which is how the aggregate learns its own window start.
- **Latency** of a landed post = `acked_at - handed_off_at` in ms (the spec's hop, hand-off → Discord ack), per post, recorded into `latency` and into `byRole[role]`. `retryable`, `expired` and `rejected` results have no posts and only count.
- **Topology** (`private void deliveryStats(StreamsBuilder)`, called by `build` after `planState`): `stream(KafkaConfig.TOPIC_RESULTS, Consumed.with(Serdes.String(), Serdes.ByteArray()).withTimestampExtractor(new CompletedAtExtractor()))` → `flatMapValues` parsing with `DeliveryResultView.parse` (an `InvalidEnvelopeException` logs WARN `delivery result dropped cause=<reason()>` and yields nothing) → `selectKey((k, v) -> STATS_KEY)` → `groupByKey(Grouped.with("delivery-stats", Serdes.String(), jsonSerde(DeliveryResultView.class)))` (the repartition merges the three input partitions into one count) → `windowedBy(TimeWindows.ofSizeAndGrace(STATS_WINDOW, STATS_GRACE))` → `aggregate(() -> null, (k, view, agg) -> (agg == null ? new DeliveryStats(view.minute()) : agg).add(view), Materialized.<String, DeliveryStats>as(Stores.inMemoryWindowStore(STATS_STORE, STATS_RETENTION, STATS_WINDOW, false)).withKeySerde(Serdes.String()).withValueSerde(jsonSerde(DeliveryStats.class)))`. Streams calls the initializer and hands its value to the aggregator for a window's first record, so the `null` start is replaced by a real window there → `suppress(Suppressed.untilWindowCloses(BufferConfig.unbounded()))` (one key and a 30 s grace keep at most two windows buffered) → `toStream((windowed, stats) -> windowed.window().startTime().toString())` → `to(DELIVERY_STATS, Produced.with(Serdes.String(), jsonSerde(DeliveryStats.class)))`. The window store keeps 24 h, which bounds V276-34's `minutes` at 1440.
- **Percentile** (`LatencyHistogram.percentile(p)`): `p` outside `(0, 1]` → `IllegalArgumentException`; an empty histogram → `null`; otherwise `rank = ceil(p * total)`, walk the buckets until the running count reaches `rank`, and return that bucket's upper bound capped at `max` (the `+inf` bucket returns `max`). Percentiles over a span always come from the **merged** histogram, never from averaging per-minute percentiles.
- **`DeliveryStats(Instant windowStart)`** (JEP 513): `Objects.requireNonNull(windowStart, "windowStart")`; a value not on a whole minute → `IllegalArgumentException("window start must be on a whole minute")`; the empty histogram is built in a statement before `this(windowStart, Map.of(), empty, Map.of())`. The compact constructor copies both maps (`Map.copyOf`).
- **`application.yml`**, merged under V276-30's `spring.kafka` (do not repeat a key):

```yaml
spring:
  kafka:
    streams:
      application-id: dispatcher-streams
      state-dir: ${java.io.tmpdir}/kafka-streams-${random.uuid}
      properties:
        processing.guarantee: exactly_once_v2
        num.stream.threads: 1
        statestore.cache.max.bytes: 2097152
        producer.buffer.memory: 4194304
        consumer.fetch.max.bytes: 4194304
        consumer.max.partition.fetch.bytes: 2621440
```

  The random state directory keeps two Spring test contexts in one JVM (the ITs) from sharing a directory; every store is in memory, so nothing in it outlives the process.

- [ ] **Step 1: Write the failing test**

Create `JT/streams/DeliveryStatsTopologyTest.java`:

```java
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
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DeliveryStatsTopologyTest`
Expected: FAIL at `testCompile`: `cannot find symbol … LatencyHistogram`.

- [ ] **Step 3: Implement `LatencyHistogram` and `DeliveryStats`**

Both records carry `///` doc comments. `LatencyHistogram` follows Produces and the Percentile decision; `record` and `merge` return new instances (the records are immutable, and Streams stores their JSON). `DeliveryStats` follows Produces and the constructor decision; `add` increments `counts[view.kind()]` and records every `RoleLatency` into `latency` and `byRole[role]` (a role's histogram starts at `LatencyHistogram.empty()`). `DeliveryResultView.parse` reads `kind`, `handed_off_at`, `completed_at` and each post's `role` and `acked_at` from `EnvelopeCodec.readValidated(EnvelopeCodec.DELIVERY_RESULT, value)`; `ms = max(0, Duration.between(handedOffAt, ackedAt).toMillis())`. `CompletedAtExtractor` follows the Event-time decision and never throws.

- [ ] **Step 4: Add the stats branch, the Spring wiring and the Streams settings**

In `StreamsTopology`: the Produces constants, the private `deliveryStats(StreamsBuilder)` from the Topology decision (called by `build` after `planState`), and the nested `Wiring` configuration. Add the `application.yml` block from the Decisions under V276-30's `spring.kafka`.

- [ ] **Step 5: Run the tests to verify they pass, and that the listener still starts beside Streams**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest='DeliveryStatsTopologyTest,PlanStateProcessorTest'`
Expected: PASS, `Tests run: 17, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: PASS with the same count as V276-30b left it. Its context now also starts `dispatcher-streams` against the test broker (the IT already creates `plan-events.v1` and `delivery-results.v1`); a context failure naming `KafkaStreams` or `exactly_once_v2` here means the Streams settings are wrong.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/LatencyHistogram.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/DeliveryStats.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/StreamsTopology.java services/alert-dispatcher/app/src/main/resources/application.yml services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/DeliveryStatsTopologyTest.java
git commit -m "feat(v276): delivery-stats windows with merged latency histograms and suppression"
```

### Task V276-34: Interactive-query endpoints and moving percentiles

**Model:** sonnet — two read-only controllers over the stores; the body keys are pinned by the ops-watch contract and the tests below.

First half of ledger row V276-34 (split at the 20 KB cap): the controllers, the 503 advice and their unit tests over `TopologyTestDriver` stores. V276-34b adds `InteractiveQueriesIT` against a real broker.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StoreUnavailableAdvice.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StateController.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StatsController.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/web/StatsControllerTest.java`

**Interfaces:**
- Consumes: V276-32 `PlanState`, `PlanStateProcessor.STORE`, `StreamsTopology` (`build`, `PLAN_EVENTS`); V276-33 `DeliveryStats` (`KINDS`, `count`, `merge`, `latency`, `byRole`, the minute constructor), `LatencyHistogram.percentile`, `StreamsTopology.STATS_STORE`, `STATS_KEY`; the `defaultKafkaStreamsBuilder` `StreamsBuilderFactoryBean` V276-33 enables; V276-30 bean `dispatcherClock`; V276-21 fixtures `plan-event/PlanCreated.json`, `delivery-result/{delivered,rejected}.json`.
- Produces (V276-23 in part 6, V276-37's `ReplayDlq show` and V276-45 read these):
  - `GET /stats/delivery?minutes=N` (default 5, `1..1440`, else 400 `{"error": "minutes must be between 1 and 1440"}`) → 200, keys in this order: `window_minutes` (N), `from` (ISO start of the oldest minute in the span), `to` (ISO "now"), `started_at` (ISO JVM start), `counts` (all five `DeliveryStats.KINDS`, 0 when none), `p95_ms`, `p99_ms` (integers, or `null` for a span with no landed post), `by_role` (`{role: {"p95_ms", "p99_ms"}}`, only roles with a landed post, in `mirror`, `full`, `single` order), `moving_p95_ms` (list of `{"to", "p95_ms"}`, below).
  - `GET /plans/{id}/state` → 200 with `PlanState`'s snake_case JSON (V276-32), or 404 with no body.
  - Either endpoint, while its store is restoring, rebalancing or not started (`InvalidStateStoreException`, which includes `StreamsNotStartedException`): 503, header `Retry-After: 5`, body `{"status": "unavailable", "started_at": <ISO JVM start>}`. Never 500.
  - `StoreUnavailableAdvice` (`@RestControllerAdvice`): `RETRY_AFTER = Duration.ofSeconds(5)`; `static Instant processStart()` (`Instant.ofEpochMilli(ManagementFactory.getRuntimeMXBean().getStartTime())`); `static <T> T store(StreamsBuilderFactoryBean streams, String name, QueryableStoreType<T> type)` (throws `StreamsNotStartedException("dispatcher-streams is not running")` when `getKafkaStreams()` is null); public no-argument constructor (uses `processStart()`) and package-private `StoreUnavailableAdvice(Instant startedAt)`.
  - `StatsController`: `DEFAULT_MINUTES = 5`, `MAX_MINUTES = 1440` (the window store's 24 h), `MOVING_MINUTES = 5`; package-private `StatsController(Supplier<ReadOnlyWindowStore<String, DeliveryStats>> store, Clock clock, Instant startedAt)` and the Spring constructor `public StatsController(StreamsBuilderFactoryBean streams, Clock clock)`, annotated `@Autowired` (a class with two constructors and no default one needs it). `StateController`: package-private `StateController(Supplier<ReadOnlyKeyValueStore<String, PlanState>> store)` and `@Autowired public StateController(StreamsBuilderFactoryBean streams)`.

**Decisions this task pins (spec § Java side `streams/`, Percentiles and Interactive queries; Global Constraints, Ops watch):**
- **The span** is whole minutes ending with the open one: `last = now.truncatedTo(MINUTES)`, `first = last - (N - 1) min`. `store.fetch(STATS_KEY, first, last)` returns the windows that exist (the open window included: ops never waits on suppression); every missing minute becomes `new DeliveryStats(minute)`, so the list is dense, oldest first, exactly N long.
- **Totals** come from `merge` over the whole list. `p95_ms` and `p99_ms` are `percentile(0.95)` and `percentile(0.99)` of the merged `latency` histogram, and the same for each role's merged histogram. Never a mean of per-minute percentiles.
- **`moving_p95_ms`** (the spec's moving p95; one entry the ops watch ignores): `minutes.stream().gather(Gatherers.windowSliding(MOVING_MINUTES))`, each window merged; `to` = `window.getLast().windowStart() + 1 min`, `p95_ms` = the merged p95 or null. A span shorter than 5 minutes yields one entry over the whole span (that is what `windowSliding` emits for a short stream).
- `from`, `to` and `started_at` are `Instant.toString()` (`Z`), which the ops watch's `parse_moment` reads. The body is a `LinkedHashMap`, so nulls stay in it as JSON `null`.

- [ ] **Step 1: Write the failing test**

Create `JT/web/StatsControllerTest.java`:

```java
package capital.bomeo.dispatcher.web;

import static org.hamcrest.Matchers.nullValue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

import capital.bomeo.dispatcher.streams.*;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Map;
import java.util.Properties;
import java.util.function.Supplier;
import org.apache.kafka.common.serialization.*;
import org.apache.kafka.streams.*;
import org.apache.kafka.streams.errors.InvalidStateStoreException;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-34: the interactive-query endpoints over TopologyTestDriver stores; the ops watch's body keys.
class StatsControllerTest {

    static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Instant T0 = Instant.parse("2026-12-16T15:00:00Z");
    static final Instant STARTED = Instant.parse("2026-12-16T09:00:00Z");

    TopologyTestDriver driver;
    TestInputTopic<String, byte[]> results;
    TestInputTopic<String, byte[]> events;

    @BeforeEach
    void start() {
        StreamsBuilder builder = new StreamsBuilder();
        new StreamsTopology(new SimpleMeterRegistry()).build(builder);
        Properties props = new Properties();
        props.put(StreamsConfig.APPLICATION_ID_CONFIG, "stats-controller-test");
        props.put(StreamsConfig.BOOTSTRAP_SERVERS_CONFIG, "unused:9092");
        driver = new TopologyTestDriver(builder.build(), props, T0);
        results = driver.createInputTopic("delivery-results.v1", new StringSerializer(), new ByteArraySerializer());
        events = driver.createInputTopic(StreamsTopology.PLAN_EVENTS, new StringSerializer(), new ByteArraySerializer());
    }

    @AfterEach
    void stop() {
        driver.close();
    }

    MockMvc mvc(Instant now) {
        return mvc(now, () -> driver.getWindowStore(StreamsTopology.STATS_STORE),
                () -> driver.getKeyValueStore(PlanStateProcessor.STORE));
    }

    static MockMvc mvc(Instant now, Supplier<org.apache.kafka.streams.state.ReadOnlyWindowStore<String, DeliveryStats>> stats,
                       Supplier<org.apache.kafka.streams.state.ReadOnlyKeyValueStore<String, PlanState>> plans) {
        return MockMvcBuilders.standaloneSetup(
                        new StatsController(stats, Clock.fixed(now, ZoneOffset.UTC), STARTED),
                        new StateController(plans))
                .setControllerAdvice(new StoreUnavailableAdvice(STARTED)).build();
    }

    void result(String kind, String eventId, Instant completedAt, Map<String, Long> latencyByRole) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve("delivery-result/" + kind + ".json")));
        Instant handedOff = completedAt.minusSeconds(30);
        node.put("event_id", eventId);
        node.put("handed_off_at", handedOff.toString());
        node.put("completed_at", completedAt.toString());
        ArrayNode posts = (ArrayNode) node.get("posts");
        ObjectNode template = posts.isEmpty() ? null : (ObjectNode) posts.get(0).deepCopy();
        posts.removeAll();
        latencyByRole.forEach((role, ms) -> posts.add(template.deepCopy()
                .put("role", role).put("acked_at", handedOff.plusMillis(ms).toString())));
        results.pipeInput(eventId, JSON.writeValueAsBytes(node));
    }

    void seedThreeMinutes() throws Exception {
        result("delivered", "e-1", T0.plusSeconds(10), Map.of("mirror", 1000L, "full", 2000L));
        result("rejected", "e-2", T0.plusSeconds(130), Map.of());
        result("delivered", "e-3", T0.plusSeconds(250), Map.of("mirror", 1000L, "full", 2000L));  // the open minute
    }

    @Test
    void theBodyCarriesEveryKeyTheOpsWatchReads() throws Exception {
        seedThreeMinutes();
        mvc(T0.plusSeconds(270)).perform(get("/stats/delivery").param("minutes", "5"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.window_minutes").value(5))
                .andExpect(jsonPath("$.from").value("2026-12-16T15:00:00Z"))
                .andExpect(jsonPath("$.to").value("2026-12-16T15:04:30Z"))
                .andExpect(jsonPath("$.started_at").value("2026-12-16T09:00:00Z"))
                .andExpect(jsonPath("$.counts.delivered").value(2))
                .andExpect(jsonPath("$.counts.rejected").value(1))
                .andExpect(jsonPath("$.counts.expired").value(0))
                .andExpect(jsonPath("$.p95_ms").value(2000))
                .andExpect(jsonPath("$.p99_ms").value(2000))
                .andExpect(jsonPath("$.by_role.mirror.p95_ms").value(1000))
                .andExpect(jsonPath("$.by_role.single").doesNotExist())
                .andExpect(jsonPath("$.moving_p95_ms.length()").value(1));
    }

    @Test
    void theDefaultSpanIsFiveMinutesAndAShortSpanLeavesOlderMinutesOut() throws Exception {
        seedThreeMinutes();
        MockMvc mvc = mvc(T0.plusSeconds(270));
        mvc.perform(get("/stats/delivery")).andExpect(jsonPath("$.window_minutes").value(5));
        mvc.perform(get("/stats/delivery").param("minutes", "1"))
                .andExpect(jsonPath("$.from").value("2026-12-16T15:04:00Z"))
                .andExpect(jsonPath("$.counts.delivered").value(1))
                .andExpect(jsonPath("$.counts.rejected").value(0));
    }

    @Test
    void anEmptySpanIsQuiet() throws Exception {
        mvc(T0.plusSeconds(270)).perform(get("/stats/delivery").param("minutes", "5"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.p95_ms").value(nullValue()))
                .andExpect(jsonPath("$.p99_ms").value(nullValue()))
                .andExpect(jsonPath("$.counts.rejected").value(0))
                .andExpect(jsonPath("$.by_role").isEmpty());
    }

    @Test
    void theMovingPercentileSlidesOverMinuteBuckets() throws Exception {
        result("delivered", "e-1", T0.plusSeconds(10), Map.of("mirror", 9000L));
        mvc(T0.plusSeconds(570)).perform(get("/stats/delivery").param("minutes", "10"))
                .andExpect(jsonPath("$.moving_p95_ms.length()").value(6))
                .andExpect(jsonPath("$.moving_p95_ms[0].to").value("2026-12-16T15:05:00Z"))
                .andExpect(jsonPath("$.moving_p95_ms[0].p95_ms").value(9000))
                .andExpect(jsonPath("$.moving_p95_ms[5].to").value("2026-12-16T15:10:00Z"))
                .andExpect(jsonPath("$.moving_p95_ms[5].p95_ms").value(nullValue()));
    }

    @Test
    void minutesOutsideTheRetentionAreRefused() throws Exception {
        MockMvc mvc = mvc(T0);
        mvc.perform(get("/stats/delivery").param("minutes", "0")).andExpect(status().isBadRequest());
        mvc.perform(get("/stats/delivery").param("minutes", "1441")).andExpect(status().isBadRequest());
    }

    @Test
    void aRestoringStoreAnswers503WithRetryAfterOnBothEndpoints() throws Exception {
        MockMvc mvc = mvc(T0, () -> { throw new InvalidStateStoreException("restoring"); },
                () -> { throw new InvalidStateStoreException("rebalancing"); });
        for (String url : new String[] {"/stats/delivery?minutes=5", "/plans/p-1/state"}) {
            mvc.perform(get(url))
                    .andExpect(status().isServiceUnavailable())
                    .andExpect(header().string("Retry-After", "5"))
                    .andExpect(jsonPath("$.status").value("unavailable"))
                    .andExpect(jsonPath("$.started_at").value("2026-12-16T09:00:00Z"));
        }
    }

    @Test
    void aPlanStateIsServedInSnakeCaseOr404() throws Exception {
        ObjectNode created = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve("plan-event/PlanCreated.json")));
        created.put("plan_id", "p-1");
        events.pipeInput("p-1", JSON.writeValueAsBytes(created));
        MockMvc mvc = mvc(T0);
        mvc.perform(get("/plans/p-1/state"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.plan_id").value("p-1"))
                .andExpect(jsonPath("$.status").value("OPEN"))
                .andExpect(jsonPath("$.initial_risk").value(5.5));
        mvc.perform(get("/plans/p-404/state")).andExpect(status().isNotFound());
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=StatsControllerTest`
Expected: FAIL at `testCompile`: `cannot find symbol … StatsController`.

- [ ] **Step 3: Implement the advice and the two controllers**

- `J/web/StoreUnavailableAdvice.java`: `@RestControllerAdvice` with the Produces members and one `@ExceptionHandler(InvalidStateStoreException.class)` returning `ResponseEntity.status(503).header(HttpHeaders.RETRY_AFTER, String.valueOf(RETRY_AFTER.toSeconds())).body(...)`. It logs one INFO line `store unavailable: <message>`.
- `J/web/StatsController.java`: `@RestController`, `@GetMapping("/stats/delivery")` with `@RequestParam(defaultValue = "5") int minutes`. The Spring constructor passes `() -> StoreUnavailableAdvice.store(streams, StreamsTopology.STATS_STORE, QueryableStoreTypes.windowStore())`, the clock and `StoreUnavailableAdvice.processStart()`. Split the work into private helpers `span(Instant now, int minutes) -> List<DeliveryStats>` (closing the `WindowStoreIterator`), `percentiles(LatencyHistogram) -> Map<String, Object>` and `moving(List<DeliveryStats>) -> List<Map<String, Object>>`, so no method nears complexity 15.
- `J/web/StateController.java`: `@RestController`, `@GetMapping("/plans/{id}/state")` returning `ResponseEntity<PlanState>` (`ok` or `notFound().build()`), with the store supplier built the same way over `PlanStateProcessor.STORE` and `QueryableStoreTypes.keyValueStore()`.

All three carry `///` doc comments; the stats one names the ops-watch keys it must keep.

- [ ] **Step 4: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=StatsControllerTest`
Expected: PASS, `Tests run: 7, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StoreUnavailableAdvice.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StateController.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/web/StatsController.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/web/StatsControllerTest.java
git commit -m "feat(v276): plan-state and delivery-stats endpoints with merged percentiles and a 503 while restoring"
```

### Task V276-34b: Interactive queries against a real broker: the answer, a 503 while stopped, the restored answer

**Model:** sonnet — one Testcontainers test over the shared base; every expected value is pinned by V276-32..V276-34.

Second half of ledger row V276-34 (split at the 20 KB cap).

**Files:**
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/web/InteractiveQueriesIT.java`

**Interfaces:**
- Consumes: V276-31 `support.KafkaWireMockBase` (protected static `KAFKA`, `JSON`; the six topics; the `@BeforeEach` assignment wait); V276-34's endpoints and 503 body; V276-33's `defaultKafkaStreamsBuilder` (`StreamsBuilderFactoryBean`); V276-21 fixtures `plan-event/PlanCreated.json`, `delivery-result/delivered.json`.
- Produces: nothing later tasks consume.

**Decisions this task pins (spec § Testing, "one Testcontainers test for the interactive-query endpoints returning 503 during restore and then the right answer"):**
- **Same Spring context as the other ITs.** The test adds no annotation that changes the context key (no `webEnvironment`, no `@AutoConfigureMockMvc`): a second context in the same JVM would put a second `alert-dispatcher` listener and a second `dispatcher-streams` instance in the same groups on the shared broker, splitting the partitions under `DispatchFailureModesIT`. HTTP goes through `MockMvcBuilders.webAppContextSetup(context)`, which needs nothing beyond `spring-test`.
- **Restore** is forced with `StreamsBuilderFactoryBean.stop()` then `start()`. While stopped, both endpoints answer 503. After `start()` the in-memory stores rebuild from their changelogs; the test polls until the plan answers 200 again and checks it is the same state. `start()` runs in a `finally`, so a failing assertion never leaves the shared context without its Streams app.
- **Shared broker.** Results from other ITs land on the same `delivery-results.v1`, so the stats assertion is `counts.delivered >= 1` with a non-null `p95_ms`, never an exact count. The plan id is unique per run.
- Polling: every 250 ms, at most 90 s, accepting 503 and 404 while waiting.

- [ ] **Step 1: Write the test**

Create `JT/web/InteractiveQueriesIT.java`:

```java
package capital.bomeo.dispatcher.web;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import capital.bomeo.dispatcher.support.KafkaWireMockBase;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.function.Predicate;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;
import org.springframework.web.context.WebApplicationContext;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ArrayNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-34b: the interactive-query endpoints over the running Streams app, through a stop and a restore.
class InteractiveQueriesIT extends KafkaWireMockBase {

    static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");
    static final Duration WAIT = Duration.ofSeconds(90);

    @Autowired
    WebApplicationContext context;

    @Autowired
    StreamsBuilderFactoryBean streams;

    MockMvc mvc;

    @BeforeEach
    void mockMvc() {
        mvc = MockMvcBuilders.webAppContextSetup(context).build();
    }

    static void send(String topic, String key, byte[] value, String eventId) throws Exception {
        try (var producer = new KafkaProducer<>(Map.<String, Object>of("bootstrap.servers", KAFKA.getBootstrapServers()),
                new StringSerializer(), new ByteArraySerializer())) {
            var record = new ProducerRecord<>(topic, key, value);
            record.headers().add("event_id", eventId.getBytes(UTF_8));
            producer.send(record).get();
        }
    }

    static byte[] planCreated(String planId, String eventId) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve("plan-event/PlanCreated.json")));
        node.put("plan_id", planId);
        node.put("event_id", eventId);
        node.put("queued_at", Instant.now().toString());
        return JSON.writeValueAsBytes(node);
    }

    static byte[] delivered(String eventId) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve("delivery-result/delivered.json")));
        Instant handedOff = Instant.now().minusSeconds(3);
        node.put("event_id", eventId);
        node.put("handed_off_at", handedOff.toString());
        node.put("completed_at", Instant.now().toString());
        for (var post : (ArrayNode) node.get("posts")) {
            ((ObjectNode) post).put("acked_at", handedOff.plusMillis(1200).toString());
        }
        return JSON.writeValueAsBytes(node);
    }

    MockHttpServletResponse fetch(String url) throws Exception {
        return mvc.perform(get(url)).andReturn().getResponse();
    }

    MockHttpServletResponse awaitUntil(String url, Predicate<MockHttpServletResponse> done) throws Exception {
        long until = System.nanoTime() + WAIT.toNanos();
        MockHttpServletResponse last = fetch(url);
        while (!done.test(last)) {
            int status = last.getStatus();
            assertTrue(status == 200 || status == 404 || status == 503, "unexpected " + status + " " + last.getContentAsString());
            if (System.nanoTime() > until) fail(url + " never answered as expected; last " + status);
            Thread.sleep(250);
            last = fetch(url);
        }
        return last;
    }

    static JsonNode body(MockHttpServletResponse response) throws Exception {
        return JSON.readTree(response.getContentAsString());
    }

    @Test
    void theEndpointsAnswerThenServe503WhileStoppedThenTheRestoredState() throws Exception {
        String planId = uniqueId("p-iq");
        String url = "/plans/" + planId + "/state";
        send("plan-events.v1", planId, planCreated(planId, uniqueId("e")), "e-created");
        send("delivery-results.v1", "e-stats", delivered(uniqueId("e-stats")), "e-stats");

        JsonNode before = body(awaitUntil(url, r -> r.getStatus() == 200));
        assertEquals(planId, before.get("plan_id").asString());
        assertEquals("OPEN", before.get("status").asString());
        assertEquals(5.5, before.get("initial_risk").asDouble());

        JsonNode stats = body(awaitUntil("/stats/delivery?minutes=5", r -> {
            try {
                return r.getStatus() == 200 && body(r).path("counts").path("delivered").asLong() >= 1;
            } catch (Exception e) {
                return false;
            }
        }));
        assertFalse(stats.get("p95_ms").isNull());
        assertEquals(5, stats.get("window_minutes").asInt());

        try {
            streams.stop();
            for (String during : new String[] {url, "/stats/delivery?minutes=5"}) {
                MockHttpServletResponse unavailable = fetch(during);
                assertEquals(503, unavailable.getStatus(), during);
                assertEquals("5", unavailable.getHeader("Retry-After"));
                assertEquals("unavailable", body(unavailable).get("status").asString());
                Instant started = Instant.parse(body(unavailable).get("started_at").asString());
                assertTrue(started.isBefore(Instant.now()));
            }
        } finally {
            streams.start();
        }

        JsonNode after = body(awaitUntil(url, r -> r.getStatus() == 200));
        assertEquals(before, after, "the store rebuilt from its changelog");
    }
}
```

- [ ] **Step 2: Run it**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=InteractiveQueriesIT`
Expected: PASS, `Tests run: 1, Failures: 0, Errors: 0`. It needs Docker (Testcontainers). A 500 instead of a 503 while stopped means `StoreUnavailableAdvice.store` let a `NullPointerException` or a non-`InvalidStateStoreException` escape; fix the controller, never the assertion.

Run it together with the other end-to-end test so the shared context is exercised in one JVM:

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest='InteractiveQueriesIT,DispatchFailureModesIT'`
Expected: PASS for both classes, with `DispatchFailureModesIT`'s count as V276-31b left it.

- [ ] **Step 3: Commit**

```bash
git add services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/web/InteractiveQueriesIT.java
git commit -m "test(v276): interactive queries through a Streams stop and changelog restore"
```

### Task V276-35: Health and metrics

**Model:** sonnet — three health indicators and a meter binder with pinned names; the only judgement (what is DOWN versus UNKNOWN) is decided below.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops/DiscordHealthIndicator.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops/SigningSecretHealthIndicator.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops/KafkaHealthIndicator.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops/DispatchMetrics.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops/MetricsLogger.java`
- Modify: `services/alert-dispatcher/app/src/main/resources/application.yml` (add `management`)
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/ops/HealthIndicatorsTest.java`

**Interfaces:**
- Consumes: V276-28 `DiscordTokens(String live, String shadow)` (bean `discordTokens`); V276-30 property `dispatcher.discord.base-url`, `dispatcher.signing.secret`, `dispatcher.signing.previous-secret`, bean `dispatcherClock`, `KafkaConfig.TOPIC_RESULTS`, `KafkaConfig.TOPIC_DLQ`, and Boot's auto-configured `KafkaTemplate` (V276-30's `AlertListener` and V276-30b's recoverer send through it); V276-33 `DeliveryStats.DeliveryResultView.parse` and the `defaultKafkaStreamsBuilder` `StreamsBuilderFactoryBean`; V276-21 fixture `delivery-result/delivered.json` (mirror acked 1000 ms and full 2000 ms after hand-off).
- Produces (V276-36's smoke test and V276-39's compose healthcheck call it; V276-38's README names the meters):
  - `GET /actuator/health` on port 8080: the aggregate of `discord`, `signingSecret` and `kafka` (bean names `discordHealthIndicator`, `signingSecretHealthIndicator`, `kafkaHealthIndicator`); HTTP 200 for `UP` and `UNKNOWN`, 503 for `DOWN`. Details are shown (internal network only) and never carry a token or a secret.
  - `DiscordHealthIndicator`: `CHECK_EVERY = Duration.ofMinutes(5)`; `@Autowired` Spring constructor `DiscordHealthIndicator(RestClient.Builder builder, DiscordTokens tokens, @Value("${dispatcher.discord.base-url}") String baseUrl, Clock clock)`; package-private `DiscordHealthIndicator(RestClient client, DiscordTokens tokens, Clock clock)`.
  - `SigningSecretHealthIndicator(@Value("${dispatcher.signing.secret:}") String secret, @Value("${dispatcher.signing.previous-secret:}") String previous)`.
  - `KafkaHealthIndicator`: `@Autowired` Spring constructor `KafkaHealthIndicator(KafkaAdmin admin, StreamsBuilderFactoryBean streams)`; package-private `KafkaHealthIndicator(Callable<String> clusterId, Supplier<KafkaStreams.State> streamsState)`.
  - `DispatchMetrics implements ProducerListener<Object, Object>` (`@Component`), constructor `DispatchMetrics(MeterRegistry registry)`; meters `dispatch.latency` (Timer, tag `role`), `dispatch.result` (Counter, tag `kind`, all five kinds registered at 0), `dispatch.dlq` (Counter), `dispatch.consumer.lag` (Gauge); methods `void recordResult(byte[] value)`, `void recordDeadLetter()`.
  - `MetricsLogger` (`@Configuration(proxyBeanMethods = false)`, `@EnableScheduling`), constructor `MetricsLogger(MeterRegistry registry)`, `@Scheduled(fixedRate = 60_000, initialDelay = 60_000) void log()`, package-private `String line()`.

**Decisions this task pins (spec § Java side `ops/`; Global Constraints, Discord HTTP):**
- **Discord probe.** `GET /users/@me` with `Authorization: Bot <token>` for each configured token (`live`, then `shadow`; a blank token is `absent` and not probed). Per token: 200 → `ok`; 401 or 403 → `token_rejected`; anything else, or a transport error → `unreachable`. Aggregate: no configured token → `DOWN` with `reason: no_token`; any `token_rejected` → `DOWN` with `reason: token_rejected`; else any `unreachable` → `UNKNOWN` with `reason: discord_unreachable` (a Discord outage must not mark the container unhealthy: posts retry inside their deadline and the bot falls back on its own); else `UP`. Details `live`, `shadow` (each `ok`/`token_rejected`/`unreachable`/`absent`) and `checked_at` (ISO). The result is cached for `CHECK_EVERY` by the injected clock, so the compose healthcheck never costs a Discord call. The Spring constructor builds its client from the builder with `baseUrl` and a `JdkClientHttpRequestFactory` over an `HttpClient` with a 3 s connect timeout and a 5 s read timeout.
- **Signing secret.** Blank `secret` → `DOWN` with `reason: signing_secret_missing` (every envelope would be refused as `bad_signature`); otherwise `UP` with `previous: configured` or `previous: absent`. Neither value ever appears.
- **Kafka.** `clusterId.call()` (the Spring constructor: one `Admin` created lazily from `admin.getConfigurationProperties()`, `describeCluster(new DescribeClusterOptions().timeoutMs(2000)).clusterId().get(3, SECONDS)`, closed in a `@PreDestroy`). A throw → `DOWN` with `reason: broker_unreachable` and `error: <exception class simple name>`. The Streams state (`streams.getKafkaStreams()`, null → reported `NOT_STARTED`) is detail `streams`; `ERROR` or `PENDING_ERROR` → `DOWN` with `reason: streams_error`. `REBALANCING` is healthy: restoring is normal and the endpoints answer 503 for it.
- **Metrics.** `DispatchMetrics` is a `ProducerListener`, so Boot's `KafkaTemplate` calls it (it replaces Boot's default `LoggingProducerListener`, and keeps its job: `onError` logs ERROR `kafka send failed topic=<t> key=<k> cause=<exception class>`, never the value). `onSuccess` on `KafkaConfig.TOPIC_RESULTS` with a `byte[]` value → `recordResult`; on `KafkaConfig.TOPIC_DLQ` → `recordDeadLetter`; any other topic → nothing. `recordResult` increments `dispatch.result{kind}` and records each landed post's hop (`acked_at - handed_off_at`) into `dispatch.latency{role}`; an unreadable value is ignored with a DEBUG line. A send acknowledged inside a transaction that later aborts is still counted: these are ops numbers, and the replay re-counts. `dispatch.consumer.lag` = the largest finite value among the registry's `kafka.consumer.fetch.manager.records.lag.max` gauges (Spring Kafka binds them), 0 when there is none.
- **The minute log line** (`line()`), cumulative since start, one INFO line from `log()`: `dispatch-metrics delivered=<n> partial=<n> retryable=<n> expired=<n> rejected=<n> dlq=<n> lag=<n> mirror_max_ms=<n> full_max_ms=<n> single_max_ms=<n>`. Counts and lag are whole numbers; `*_max_ms` is the role timer's `max(MILLISECONDS)` rounded, 0 when the timer does not exist yet.
- **`application.yml`**, a new top-level block:

```yaml
management:
  endpoints:
    web:
      exposure:
        include: health
  endpoint:
    health:
      show-details: always
```

Boot 4 keeps `HealthIndicator`, `Health` and `Status` in `org.springframework.boot.health.contributor`; confirm the package against the resolved jar before writing the imports.

- [ ] **Step 1: Write the failing test**

Create `JT/ops/HealthIndicatorsTest.java`:

```java
package capital.bomeo.dispatcher.ops;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.discord.DiscordTokens;
import com.github.tomakehurst.wiremock.WireMockServer;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.*;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.streams.KafkaStreams;
import org.junit.jupiter.api.*;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.Status;
import org.springframework.web.client.RestClient;

/// v276 V276-35: the three health indicators, the dispatch meters and the minute log line.
class HealthIndicatorsTest {

    static final WireMockServer DISCORD = new WireMockServer(wireMockConfig().dynamicPort());
    static final Instant T0 = Instant.parse("2026-12-16T15:00:00Z");
    static final Path DELIVERED = Path.of(System.getProperty("contracts.dir"), "fixtures", "delivery-result", "delivered.json");

    /// A clock the test moves by hand.
    static final class MutableClock extends Clock {
        Instant now = T0;
        void advance(Duration by) { now = now.plus(by); }
        @Override public Instant instant() { return now; }
        @Override public ZoneId getZone() { return ZoneOffset.UTC; }
        @Override public Clock withZone(ZoneId zone) { return this; }
    }

    MutableClock clock;

    @BeforeAll
    static void startDiscord() {
        DISCORD.start();
    }

    @AfterAll
    static void stopDiscord() {
        DISCORD.stop();
    }

    @BeforeEach
    void stubs() {
        DISCORD.resetAll();
        clock = new MutableClock();
        DISCORD.stubFor(get(urlEqualTo("/users/@me")).withHeader("Authorization", equalTo("Bot tok-live-secret"))
                .willReturn(okJson("{\"id\":\"1\"}")));
        DISCORD.stubFor(get(urlEqualTo("/users/@me")).withHeader("Authorization", equalTo("Bot tok-shadow-bad"))
                .willReturn(aResponse().withStatus(401)));
        DISCORD.stubFor(get(urlEqualTo("/users/@me")).withHeader("Authorization", equalTo("Bot tok-outage"))
                .willReturn(aResponse().withStatus(503)));
    }

    DiscordHealthIndicator discord(String live, String shadow) {
        return new DiscordHealthIndicator(RestClient.builder().baseUrl(DISCORD.baseUrl()).build(),
                new DiscordTokens(live, shadow), clock);
    }

    int probes() {
        return DISCORD.findAll(getRequestedFor(urlEqualTo("/users/@me"))).size();
    }

    @Test
    void aGoodLiveTokenIsUpAndAnEmptyShadowIsAbsent() {
        Health health = discord("tok-live-secret", "").health();
        assertEquals(Status.UP, health.getStatus());
        assertEquals("ok", health.getDetails().get("live"));
        assertEquals("absent", health.getDetails().get("shadow"));
        assertFalse(health.toString().contains("tok-live-secret"));
    }

    @Test
    void aRejectedTokenIsDownWithoutShowingIt() {
        Health health = discord("tok-live-secret", "tok-shadow-bad").health();
        assertEquals(Status.DOWN, health.getStatus());
        assertEquals("token_rejected", health.getDetails().get("reason"));
        assertEquals("token_rejected", health.getDetails().get("shadow"));
        assertFalse(health.toString().contains("tok-shadow-bad"));
    }

    @Test
    void aDiscordOutageIsUnknownAndNoTokenIsDown() {
        Health outage = discord("tok-outage", "").health();
        assertEquals(Status.UNKNOWN, outage.getStatus());
        assertEquals("discord_unreachable", outage.getDetails().get("reason"));
        Health none = discord("", "").health();
        assertEquals(Status.DOWN, none.getStatus());
        assertEquals("no_token", none.getDetails().get("reason"));
    }

    @Test
    void theProbeIsCachedForFiveMinutes() {
        DiscordHealthIndicator indicator = discord("tok-live-secret", "");
        indicator.health();
        indicator.health();
        assertEquals(1, probes());
        clock.advance(DiscordHealthIndicator.CHECK_EVERY.minusSeconds(1));
        indicator.health();
        assertEquals(1, probes());
        clock.advance(Duration.ofSeconds(1));
        indicator.health();
        assertEquals(2, probes());
    }

    @Test
    void theSigningSecretIsRequiredAndNeverShown() {
        Health missing = new SigningSecretHealthIndicator("", "").health();
        assertEquals(Status.DOWN, missing.getStatus());
        assertEquals("signing_secret_missing", missing.getDetails().get("reason"));
        Health set = new SigningSecretHealthIndicator("s3cret-value", "old-value").health();
        assertEquals(Status.UP, set.getStatus());
        assertEquals("configured", set.getDetails().get("previous"));
        assertFalse(set.toString().contains("s3cret-value") || set.toString().contains("old-value"));
        assertEquals("absent", new SigningSecretHealthIndicator("s3cret-value", "").health().getDetails().get("previous"));
    }

    @Test
    void kafkaIsDownWhenTheBrokerOrTheStreamsAppFails() {
        Health up = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.REBALANCING).health();
        assertEquals(Status.UP, up.getStatus());
        assertEquals("REBALANCING", up.getDetails().get("streams"));
        Health noBroker = new KafkaHealthIndicator(() -> { throw new TimeoutException("2 s"); },
                () -> KafkaStreams.State.RUNNING).health();
        assertEquals(Status.DOWN, noBroker.getStatus());
        assertEquals("broker_unreachable", noBroker.getDetails().get("reason"));
        assertEquals("TimeoutException", noBroker.getDetails().get("error"));
        Health streamsFailed = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.ERROR).health();
        assertEquals(Status.DOWN, streamsFailed.getStatus());
        assertEquals("streams_error", streamsFailed.getDetails().get("reason"));
        assertEquals("NOT_STARTED", new KafkaHealthIndicator(() -> "c", () -> null).health().getDetails().get("streams"));
    }

    @Test
    void resultsAndDeadLettersAreMeteredFromTheProducerListener() throws Exception {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        DispatchMetrics metrics = new DispatchMetrics(registry);
        byte[] delivered = Files.readAllBytes(DELIVERED);
        metrics.onSuccess(new ProducerRecord<>("delivery-results.v1", "e-1", delivered), null);
        metrics.onSuccess(new ProducerRecord<>("alerts.v1.dlq", "p-1", new byte[] {1}), null);
        metrics.onSuccess(new ProducerRecord<>("plan-events.v1", "p-1", delivered), null);
        metrics.recordResult("{".getBytes());
        assertEquals(1.0, registry.get("dispatch.result").tag("kind", "delivered").counter().count());
        assertEquals(0.0, registry.get("dispatch.result").tag("kind", "rejected").counter().count());
        assertEquals(1.0, registry.get("dispatch.dlq").counter().count());
        assertEquals(1000.0, registry.get("dispatch.latency").tag("role", "mirror").timer().totalTime(TimeUnit.MILLISECONDS));
        assertEquals(2000.0, registry.get("dispatch.latency").tag("role", "full").timer().totalTime(TimeUnit.MILLISECONDS));
    }

    @Test
    void theLagGaugeIsTheLargestFiniteConsumerLag() {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        new DispatchMetrics(registry);
        assertEquals(0.0, registry.get("dispatch.consumer.lag").gauge().value());
        Gauge.builder("kafka.consumer.fetch.manager.records.lag.max", () -> 7.0).tag("client.id", "a").register(registry);
        Gauge.builder("kafka.consumer.fetch.manager.records.lag.max", () -> Double.NaN).tag("client.id", "b").register(registry);
        assertEquals(7.0, registry.get("dispatch.consumer.lag").gauge().value());
    }

    @Test
    void theMinuteLineIsCumulativeAndFixedInShape() throws Exception {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        DispatchMetrics metrics = new DispatchMetrics(registry);
        MetricsLogger logger = new MetricsLogger(registry);
        assertEquals("dispatch-metrics delivered=0 partial=0 retryable=0 expired=0 rejected=0 dlq=0 lag=0"
                + " mirror_max_ms=0 full_max_ms=0 single_max_ms=0", logger.line());
        metrics.recordResult(Files.readAllBytes(DELIVERED));
        metrics.recordDeadLetter();
        assertEquals("dispatch-metrics delivered=1 partial=0 retryable=0 expired=0 rejected=0 dlq=1 lag=0"
                + " mirror_max_ms=1000 full_max_ms=2000 single_max_ms=0", logger.line());
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=HealthIndicatorsTest`
Expected: FAIL at `testCompile`: `cannot find symbol … DiscordHealthIndicator`.

- [ ] **Step 3: Implement the indicators, the meters, the logger and the `management` block**

Each class follows its Produces line and Decision, with a `///` doc comment; `@Component` on the three indicators and on `DispatchMetrics`. The indicators keep each branch in a private helper (`probe(String token) -> String`, `aggregate(String live, String shadow) -> Health`; `streamsHealth(KafkaStreams.State)`), so no method nears complexity 15. `DiscordHealthIndicator` keeps the last `Health` and its check instant in fields guarded by `synchronized health()` (the compose healthcheck and an operator's curl can overlap). `MetricsLogger.line()` reads counters with `registry.find(...).counter()` and timers with `registry.find("dispatch.latency").tag("role", r).timer()`, treating a missing meter as 0. Add the `management` block to `application.yml`.

- [ ] **Step 4: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=HealthIndicatorsTest`
Expected: PASS, `Tests run: 9, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: PASS: the context now also builds the three indicators, the producer listener and the scheduler.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/ops services/alert-dispatcher/app/src/main/resources/application.yml services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/ops/HealthIndicatorsTest.java
git commit -m "feat(v276): dispatcher health (Discord, signing secret, Kafka) and per-minute dispatch metrics"
```

