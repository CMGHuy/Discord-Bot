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
    void p99ReachesTheSlowTailThatP95LeavesOut() throws Exception {
        for (int i = 0; i < 24; i++) {
            result("delivered", "fast-" + i, T0.plusSeconds(10), Map.of("mirror", 1000L));
        }
        result("delivered", "slow", T0.plusSeconds(10), Map.of("mirror", 8000L));
        mvc(T0.plusSeconds(270)).perform(get("/stats/delivery"))
                .andExpect(jsonPath("$.p95_ms").value(1000))
                .andExpect(jsonPath("$.p99_ms").value(8000))
                .andExpect(jsonPath("$.by_role.mirror.p95_ms").value(1000))
                .andExpect(jsonPath("$.by_role.mirror.p99_ms").value(8000));
    }

    @Test
    void minutesOutsideTheRetentionAreRefused() throws Exception {
        MockMvc mvc = mvc(T0);
        mvc.perform(get("/stats/delivery").param("minutes", "0")).andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.error").value("minutes must be between 1 and 1440"));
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
