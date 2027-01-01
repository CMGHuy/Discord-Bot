package capital.bomeo.dispatcher.web;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;

import capital.bomeo.dispatcher.ops.KafkaHealthIndicator;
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
import org.springframework.boot.health.contributor.Status;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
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

    @Autowired
    KafkaListenerEndpointRegistry registry;

    @Autowired
    KafkaHealthIndicator kafkaHealth;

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
    void healthFollowsTheAlertListenerContainer() {
        var listener = registry.getListenerContainer("alert-dispatcher");
        assertEquals(Status.UP, kafkaHealth.health().getStatus());
        try {
            listener.stop();
            assertEquals("listener_stopped", kafkaHealth.health().getDetails().get("reason"));
        } finally {
            listener.start();
        }
        assertEquals(Status.UP, kafkaHealth.health().getStatus());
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
