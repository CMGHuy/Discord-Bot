package capital.bomeo.dispatcher.kafka;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static com.github.tomakehurst.wiremock.stubbing.Scenario.STARTED;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import com.github.tomakehurst.wiremock.WireMockServer;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.*;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.header.Header;
import org.apache.kafka.common.serialization.*;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-30: alerts.v1 -> Discord (WireMock) -> delivery-results.v1, with the offset in the same transaction.
@SpringBootTest
class AlertListenerIT {

    static final String KAFKA_IMAGE = "apache/kafka:4.1.1";       // keep equal to the production broker's tag
    static final KafkaContainer KAFKA = new KafkaContainer(DockerImageName.parse(KAFKA_IMAGE));
    static final WireMockServer DISCORD =                         // no h2c: Discord is HTTPS (ALPN)
            new WireMockServer(wireMockConfig().dynamicPort().http2PlainDisabled(true));
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final String SECRET = "it-secret", PREVIOUS = "it-previous";
    static final int ALERT_LIMIT = 2_097_152, DLQ_LIMIT = 2_359_296;     // a dead letter adds exception headers
    static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static {
        KAFKA.start();
        DISCORD.start();
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(
                    new NewTopic("alerts.v1", 3, (short) 1).configs(Map.of("max.message.bytes", "" + ALERT_LIMIT)),
                    new NewTopic("delivery-results.v1", 3, (short) 1),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1).configs(Map.of("max.message.bytes", "" + DLQ_LIMIT)),
                    new NewTopic("plan-events.v1", 3, (short) 1),
                    new NewTopic("plan-state.v1", 3, (short) 1).configs(Map.of("cleanup.policy", "compact")),
                    new NewTopic("delivery-stats.v1", 1, (short) 1))).all().get();
            warmUpHttp();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    /// The first exchange of a JVM can outlast the 2 s read timeout, and its retry would add a third request.
    static void warmUpHttp() throws Exception {
        try (HttpClient client = HttpClient.newHttpClient()) {
            client.send(HttpRequest.newBuilder(URI.create(DISCORD.baseUrl() + "/warm-up")).build(),
                    HttpResponse.BodyHandlers.discarding());
        }
    }

    @DynamicPropertySource
    static void properties(DynamicPropertyRegistry registry) {
        registry.add("spring.kafka.bootstrap-servers", KAFKA::getBootstrapServers);
        registry.add("dispatcher.discord.base-url", DISCORD::baseUrl);
        registry.add("dispatcher.discord.token", () -> "live-token");
        registry.add("dispatcher.discord.shadow-token", () -> "shadow-token");
        registry.add("dispatcher.discord.read-timeout", () -> "2s");
        registry.add("dispatcher.signing.secret", () -> SECRET);
        registry.add("dispatcher.signing.previous-secret", () -> PREVIOUS);
    }

    @BeforeEach
    void discordAnswersWithTheFixtureIds() {
        DISCORD.resetAll();
        DISCORD.stubFor(post(urlPathMatching("/channels/\\d+/messages")).inScenario("posts").whenScenarioStateIs(STARTED)
                .willSetStateTo("second").willReturn(okJson("{\"id\":\"1300000000000000001\"}")));
        DISCORD.stubFor(post(urlPathMatching("/channels/\\d+/messages")).inScenario("posts").whenScenarioStateIs("second")
                .willReturn(okJson("{\"id\":\"1300000000000000002\"}")));
    }

    static byte[] envelope(String eventId, Consumer<ObjectNode> edit) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve("alert-event/alert-single.json")));
        Instant now = Instant.now();
        node.put("event_id", eventId);
        node.put("handed_off_at", now.toString());
        node.put("deadline", now.plusSeconds(20).toString());
        edit.accept(node);
        return JSON.writeValueAsBytes(node);
    }

    static String sign(byte[] value, String secret) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(EnvelopeVerifier.topicKey(secret), "HmacSHA256"));
        return HexFormat.of().formatHex(mac.doFinal(value));
    }

    static RecordMetadata publish(String key, byte[] value, String sig) throws Exception {
        try (var producer = new KafkaProducer<>(Map.<String, Object>of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ProducerConfig.MAX_REQUEST_SIZE_CONFIG, ALERT_LIMIT),
                new StringSerializer(), new ByteArraySerializer())) {
            var record = new ProducerRecord<String, byte[]>("alerts.v1", key, value);
            if (sig != null) record.headers().add("x-sig", sig.getBytes(UTF_8));
            return producer.send(record).get();
        }
    }

    static JsonNode awaitResult(String eventId) {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "it-" + UUID.randomUUID(), ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed");
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of("delivery-results.v1"));
            long until = System.nanoTime() + Duration.ofSeconds(30).toNanos();
            while (System.nanoTime() < until) {
                for (var record : consumer.poll(Duration.ofMillis(500))) {
                    if (eventId.equals(record.key())) return JSON.readTree(record.value());
                }
            }
        }
        throw new AssertionError("no committed result for " + eventId);
    }

    static void await(BooleanSupplier condition) throws InterruptedException {
        long until = System.nanoTime() + Duration.ofSeconds(30).toNanos();
        while (!condition.getAsBoolean()) {
            if (System.nanoTime() > until) throw new AssertionError("condition not met in 30 s");
            Thread.sleep(200);
        }
    }

    static long committedOffset(RecordMetadata sent) {
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            var offsets = admin.listConsumerGroupOffsets("alert-dispatcher").partitionsToOffsetAndMetadata().get();
            var committed = offsets.get(new TopicPartition(sent.topic(), sent.partition()));
            return committed == null ? -1 : committed.offset();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    @Test
    void aSignedEnvelopeIsPostedInOrderAndItsResultCommitsWithTheOffset() throws Exception {
        String eventId = "it-" + UUID.randomUUID();
        byte[] value = envelope(eventId, n -> {});
        RecordMetadata sent = publish("p-AAPL", value, sign(value, SECRET));

        JsonNode result = awaitResult(eventId);

        JsonNode fixture = JSON.readTree(Files.readAllBytes(FIXTURES.resolve("delivery-result/delivered.json")));
        assertThat(result.get("kind").asString()).isEqualTo("delivered");
        assertThat(result.get("shadow").asBoolean()).isFalse();
        for (int i = 0; i < 2; i++) {                                   // same posts, same digests as Python's
            for (String field : List.of("role", "channel_id", "message_id", "digest")) {
                assertThat(result.get("posts").get(i).get(field)).isEqualTo(fixture.get("posts").get(i).get(field));
            }
        }
        var requests = DISCORD.findAll(postRequestedFor(urlPathMatching("/channels/\\d+/messages")));
        assertThat(requests).hasSize(2);
        assertThat(requests.get(0).getHeader("Content-Type")).contains("application/json");
        assertThat(requests.get(1).getHeader("Content-Type")).contains("multipart/form-data");
        assertThat(requests).allMatch(r -> r.getHeader("Authorization").equals("Bot live-token"));
        await(() -> committedOffset(sent) == sent.offset() + 1);
    }

    @Test
    void aShadowEnvelopePostsWithTheShadowTokenAndSaysShadow() throws Exception {
        String eventId = "it-" + UUID.randomUUID();
        byte[] value = envelope(eventId, n -> n.put("shadow", true));
        publish("p-AAPL", value, sign(value, SECRET));

        JsonNode result = awaitResult(eventId);
        assertThat(result.get("kind").asString()).isEqualTo("delivered");
        assertThat(result.get("shadow").asBoolean()).isTrue();
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).hasSize(2)
                .allMatch(r -> r.getHeader("Authorization").equals("Bot shadow-token"));
    }

    @Test
    void thePreviousSecretIsStillAccepted() throws Exception {
        String eventId = "it-" + UUID.randomUUID();
        byte[] value = envelope(eventId, n -> {});
        publish("p-AAPL", value, sign(value, PREVIOUS));
        assertThat(awaitResult(eventId).get("kind").asString()).isEqualTo("delivered");
    }

    @Test
    void aWrongKeyOrATamperedValueIsRejectedWithoutPosting() throws Exception {
        String wrongKey = "it-" + UUID.randomUUID();
        byte[] value = envelope(wrongKey, n -> {});
        publish("p-AAPL", value, sign(value, "not-the-secret"));

        String tampered = "it-" + UUID.randomUUID();
        byte[] original = envelope(tampered, n -> {});
        byte[] changed = envelope(tampered, n -> ((ObjectNode) n.get("posts").get(0)).put("content", "BUY NOW"));
        publish("p-AAPL", changed, sign(original, SECRET));

        for (String eventId : List.of(wrongKey, tampered)) {
            JsonNode result = awaitResult(eventId);
            assertThat(result.get("kind").asString()).isEqualTo("rejected");
            assertThat(result.get("reason").asString()).isEqualTo("bad_signature");
            assertThat(result.get("error").isNull()).isTrue();
            assertThat(result.get("posts").isEmpty()).isTrue();
        }
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).isEmpty();
    }

    @Test
    void aSignedValueThatIsNoEnvelopeIsSkippedWithoutPosting() throws Exception {
        byte[] value = "not json".getBytes(UTF_8);
        RecordMetadata sent = publish("p-AAPL", value, sign(value, SECRET));

        await(() -> committedOffset(sent) == sent.offset() + 1);

        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).isEmpty();
    }

    static List<ConsumerRecord<String, byte[]>> deadLetters(String key) {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "it-dlq-" + UUID.randomUUID(), ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed");
        List<ConsumerRecord<String, byte[]>> found = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of("alerts.v1.dlq"));
            long until = System.nanoTime() + Duration.ofSeconds(20).toNanos();
            while (found.isEmpty() && System.nanoTime() < until) {
                consumer.poll(Duration.ofMillis(500)).forEach(r -> { if (key.equals(r.key())) found.add(r); });
            }
        }
        return found;
    }

    static String header(ConsumerRecord<String, byte[]> record, String name) {
        Header header = record.headers().lastHeader(name);
        return header == null ? null : new String(header.value(), UTF_8);
    }

    @Test
    void aBadSignatureIsDeadLetteredWithItsOriginalHeaders() throws Exception {
        String key = "k-" + UUID.randomUUID();
        String eventId = "it-" + UUID.randomUUID();
        byte[] value = envelope(eventId, n -> n.put("plan_id", key));
        String sig = sign(value, "not-the-secret");
        publish(key, value, sig);

        assertThat(awaitResult(eventId).get("reason").asString()).isEqualTo("bad_signature");
        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(dead.getFirst().value()).isEqualTo(value);
        assertThat(header(dead.getFirst(), "x-sig")).isEqualTo(sig);
        assertThat(header(dead.getFirst(), "x-exception-class")).isEqualTo(InvalidEnvelopeException.class.getName());
        assertThat(header(dead.getFirst(), "x-exception-message")).isNotEmpty().doesNotContain(eventId);
    }

    @Test
    void anUndecodableRecordIsDeadLetteredAndDoesNotBlockItsKey() throws Exception {
        String key = "k-" + UUID.randomUUID();
        byte[] poison = "{not json".getBytes(UTF_8);
        publish(key, poison, sign(poison, SECRET));
        String eventId = "it-" + UUID.randomUUID();
        byte[] good = envelope(eventId, n -> n.put("plan_id", key));
        publish(key, good, sign(good, SECRET));

        assertThat(awaitResult(eventId).get("kind").asString()).isEqualTo("delivered");
        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(dead.getFirst().value()).isEqualTo(poison);
        assertThat(header(dead.getFirst(), "x-exception-class")).isEqualTo(InvalidEnvelopeException.class.getName());
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).hasSize(2);          // only the good envelope's posts
    }

    @Test
    void aSnowflakeSentAsANumberIsDeadLetteredBeforeAnyPost() throws Exception {
        String key = "k-" + UUID.randomUUID();
        byte[] value = envelope("it-" + UUID.randomUUID(), n -> {
            n.put("plan_id", key);
            ((ObjectNode) n.get("posts").get(0)).put("channel_id", 1234567890123456789L);
        });
        publish(key, value, sign(value, SECRET));

        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(header(dead.getFirst(), "x-exception-class")).isEqualTo(InvalidEnvelopeException.class.getName());
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).isEmpty();
    }

    @Test
    void aDiscordRejectionIsDeadLetteredWithTheRejectedResult() throws Exception {
        DISCORD.resetAll();
        DISCORD.stubFor(post(anyUrl()).willReturn(aResponse().withStatus(403).withBody("{\"code\":50013}")));
        String key = "k-" + UUID.randomUUID();
        String eventId = "it-" + UUID.randomUUID();
        byte[] value = envelope(eventId, n -> n.put("plan_id", key));
        publish(key, value, sign(value, SECRET));

        JsonNode result = awaitResult(eventId);
        assertThat(result.get("kind").asString()).isEqualTo("rejected");
        assertThat(result.get("error").asString()).isEqualTo("discord_403");
        assertThat(result.get("reason").asString()).isEqualTo("discord_4xx");
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).hasSize(1);        // the full alert is never sent
        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(header(dead.getFirst(), "x-exception-class"))
                .isEqualTo(AlertListener.RejectedByDiscordException.class.getName());
        assertThat(header(dead.getFirst(), "x-exception-message")).isEqualTo("discord_403 discord_4xx");
    }

    /// The attachment only breaks when it is encoded for Discord, so each attempt posts the mirror and then throws.
    @Test
    void aRecordWhoseProcessingThrowsIsDeadLetteredAfterThreeAttempts() throws Exception {
        String key = "k-" + UUID.randomUUID();
        byte[] value = envelope("it-" + UUID.randomUUID(), n -> {
            n.put("plan_id", key);
            ((ObjectNode) n.get("posts").get(1)).putObject("attachment").put("filename", "c.png").put("png_base64", "%%%");
        });
        RecordMetadata sent = publish(key, value, sign(value, SECRET));

        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(dead.getFirst().value()).isEqualTo(value);
        assertThat(header(dead.getFirst(), "x-exception-class")).isEqualTo(IllegalArgumentException.class.getName());
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl()))).hasSize(3);        // one mirror per attempt
        await(() -> committedOffset(sent) == sent.offset() + 1);
    }

    @Test
    void aRecordCloseToTheSizeLimitStillFitsTheDeadLetterTopic() throws Exception {
        String key = "k-" + UUID.randomUUID();
        byte[] value = new byte[ALERT_LIMIT - 512];                     // the rest holds the key, x-sig and framing
        Arrays.fill(value, (byte) 'x');
        RecordMetadata sent = publish(key, value, sign(value, "not-the-secret"));

        var dead = deadLetters(key);
        assertThat(dead).hasSize(1);
        assertThat(Arrays.equals(dead.getFirst().value(), value)).isTrue();     // no 2 MiB dump on failure
        assertThat(header(dead.getFirst(), "x-exception-class")).isEqualTo(InvalidEnvelopeException.class.getName());
        await(() -> committedOffset(sent) == sent.offset() + 1);
    }
}
