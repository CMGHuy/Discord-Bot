import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.MethodOrderer.OrderAnnotation;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-37b: ReplayDlq against a real broker. The read-only modes join the DLQ record to its
/// result; replay-shadow republishes it, signed, to the shadow channel only, and refuses without one.
@Testcontainers
@TestMethodOrder(OrderAnnotation.class)
class ReplayDlqShadowIT {

    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:4.1.1");
    static final String SHADOW = "555000111";
    static JsonNode signed;
    static byte[] value;
    static String key;
    static String eventId;

    @BeforeAll
    static void seed() throws Exception {
        signed = ReplayDlqTest.signedFixture();
        value = Base64.getDecoder().decode(signed.get("value_b64").asString());
        JsonNode doc = ReplayDlqTest.JSON.readTree(value);
        eventId = doc.get("event_id").asString();
        key = doc.get("plan_id").isNull() ? doc.get("kind").asString() : doc.get("plan_id").asString();
        Map<String, String> big = Map.of("max.message.bytes", "2097152");
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(new NewTopic("alerts.v1", 3, (short) 1).configs(big),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1).configs(big),
                    new NewTopic("delivery-results.v1", 3, (short) 1))).all().get();
        }
        ObjectNode rejected = (ObjectNode) ReplayDlqTest.JSON.readTree(Files.readAllBytes(
                ReplayDlqTest.CONTRACTS.resolve("fixtures/delivery-result/rejected.json")));
        rejected.put("event_id", eventId);
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers());
        try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
            var dead = new ProducerRecord<>("alerts.v1.dlq", key, value);
            dead.headers().add("x-sig", signed.get("x-sig").asString().getBytes(UTF_8));
            dead.headers().add("x-exception-class", "capital.bomeo.dispatcher.kafka.AlertListener$RejectedByDiscordException".getBytes(UTF_8));
            dead.headers().add("x-exception-message", "discord_400".getBytes(UTF_8));
            producer.send(dead).get();
            producer.send(new ProducerRecord<>("delivery-results.v1", eventId,
                    ReplayDlqTest.JSON.writeValueAsBytes(rejected))).get();
        }
    }

    static Map<String, String> env(String channel) {
        var env = new HashMap<String, String>(Map.of("KAFKA_BOOTSTRAP", KAFKA.getBootstrapServers(),
                "ALERT_SIGNING_SECRET", signed.get("secret").asString(), "DISPATCHER_URL", "http://127.0.0.1:1"));
        if (channel != null) {
            env.put("ALERT_SHADOW_CHANNEL_ID", channel);
        }
        return env;
    }

    static List<ConsumerRecord<String, byte[]>> alertsV1() {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                "isolation.level", "read_committed", "enable.auto.commit", "false");
        List<ConsumerRecord<String, byte[]>> found = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            List<TopicPartition> parts = List.of(new TopicPartition("alerts.v1", 0),
                    new TopicPartition("alerts.v1", 1), new TopicPartition("alerts.v1", 2));
            consumer.assign(parts);
            consumer.seekToBeginning(parts);
            Map<TopicPartition, Long> end = consumer.endOffsets(parts);
            long until = System.nanoTime() + Duration.ofSeconds(10).toNanos();
            while (parts.stream().anyMatch(p -> consumer.position(p) < end.get(p)) && System.nanoTime() < until) {
                consumer.poll(Duration.ofMillis(200)).forEach(found::add);
            }
        }
        return found;
    }

    static String hmacHex(String keyHex, byte[] bytes) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(HexFormat.of().parseHex(keyHex), "HmacSHA256"));
        return HexFormat.of().formatHex(mac.doFinal(bytes));
    }

    @Test
    @Order(1)
    void listShowsTheDeadLetter() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "list");
        assertThat(run.exit()).isZero();
        assertThat(run.out()).contains("# offsets 0..0")
                .contains("0\t").contains("\t" + key + "\t" + eventId + "\t")
                .contains("AlertListener$RejectedByDiscordException\tdiscord_400");
    }

    @Test
    @Order(2)
    void exportJoinsTheResultAndReportsAnUnreachableDispatcher() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "export", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        JsonNode doc = ReplayDlqTest.JSON.readTree(run.out());
        assertThat(doc.get("offset").asLong()).isZero();
        assertThat(doc.get("value").get("event_id").asString()).isEqualTo(eventId);
        assertThat(doc.get("signature").asString()).isEqualTo("valid (current)");
        assertThat(doc.get("result").get("kind").asString()).isEqualTo("rejected");
        assertThat(doc.get("plan_state").asString()).matches("unavailable \\(.+\\)|n/a \\(status row\\)");
    }

    @Test
    @Order(3)
    void showPrintsTheLabelledLines() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "show", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        assertThat(run.out()).contains("event_id", eventId, "signature", "valid (current)", "rejected", "plan state");
    }

    @Test
    @Order(4)
    void anUnknownOffsetExits3() throws Exception {
        assertThat(ReplayDlqTest.cli(env(null), "show", "99")).satisfies(run -> {
            assertThat(run.exit()).isEqualTo(3);
            assertThat(run.err()).contains("no record at offset 99");
        });
        assertThat(ReplayDlqTest.cli(env(SHADOW), "replay-shadow", "99").exit()).isEqualTo(3);
    }

    @Test
    @Order(5)
    void aRefusedReplayPublishesNothing() throws Exception {
        assertThat(ReplayDlqTest.cli(env(null), "replay-shadow", "0").exit()).isEqualTo(2);
        assertThat(alertsV1()).isEmpty();
    }

    @Test
    @Order(6)
    void replayShadowRepublishesSignedToTheShadowChannelOnly() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(SHADOW), "replay-shadow", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        assertThat(run.out()).contains("replayed offset=0 event_id=" + eventId + " as shadow to channel " + SHADOW);

        List<ConsumerRecord<String, byte[]>> records = alertsV1();
        assertThat(records).hasSize(1);
        ConsumerRecord<String, byte[]> replayed = records.getFirst();
        assertThat(replayed.key()).isEqualTo(key);
        assertThat(new String(replayed.headers().lastHeader("x-sig").value(), UTF_8))
                .isEqualTo(hmacHex(signed.get("key_hex").asString(), replayed.value()));

        JsonNode doc = ReplayDlqTest.JSON.readTree(replayed.value());
        assertThat(doc.get("shadow").asBoolean()).isTrue();
        assertThat(doc.get("event_id").asString()).isEqualTo(eventId);
        for (JsonNode post : doc.get("posts")) {
            assertThat(post.get("channel_id").asString()).isEqualTo(SHADOW);
            assertThat(post.get("already_posted_message_id").isNull()).isTrue();
        }
        OffsetDateTime handedOff = OffsetDateTime.parse(doc.get("handed_off_at").asString());
        OffsetDateTime deadline = OffsetDateTime.parse(doc.get("deadline").asString());
        assertThat(Duration.between(handedOff, deadline)).isEqualTo(Duration.ofSeconds(20));
        assertThat(Duration.between(handedOff.toInstant(), Instant.now()).abs()).isLessThan(Duration.ofSeconds(30));
    }
}
