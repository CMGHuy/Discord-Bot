package capital.bomeo.dispatcher.support;

import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static java.nio.charset.StandardCharsets.UTF_8;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import com.github.tomakehurst.wiremock.WireMockServer;
import com.github.tomakehurst.wiremock.verification.LoggedRequest;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.*;
import java.util.function.Consumer;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.*;
import org.apache.kafka.clients.producer.*;
import org.apache.kafka.common.serialization.*;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-31: one Kafka broker (Testcontainers) and one fake Discord (WireMock) for the end-to-end tests.
@SpringBootTest
public abstract class KafkaWireMockBase {

    public static final String KAFKA_IMAGE = "apache/kafka:4.1.1";   // same tag as docker-compose.yml's kafka service
    public static final String SECRET = "it-secret";
    public static final List<NewTopic> TOPICS = List.of(
            new NewTopic("alerts.v1", 3, (short) 1), new NewTopic("delivery-results.v1", 3, (short) 1),
            new NewTopic("alerts.v1.dlq", 1, (short) 1), new NewTopic("plan-events.v1", 3, (short) 1),
            new NewTopic("plan-state.v1", 3, (short) 1).configs(Map.of("cleanup.policy", "compact")),
            new NewTopic("delivery-stats.v1", 1, (short) 1));
    protected static final KafkaContainer KAFKA = new KafkaContainer(DockerImageName.parse(KAFKA_IMAGE));
    protected static final WireMockServer DISCORD = new WireMockServer(wireMockConfig().dynamicPort().http2PlainDisabled(true));   // no h2c: Discord is HTTPS
    protected static final JsonMapper JSON = JsonMapper.builder().build();
    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event");

    static {
        KAFKA.start();
        DISCORD.start();
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(TOPICS).all().get();
            warmUpHttp();
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    /// The first exchange of a JVM can outlast the 1 s read timeout, and its retry would add a request.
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
        registry.add("dispatcher.discord.read-timeout", () -> "1s");
        registry.add("dispatcher.signing.secret", () -> SECRET);
    }

    @Autowired
    KafkaListenerEndpointRegistry listeners;

    /// Fresh WireMock state, and the listener owns all three alerts.v1 partitions before a deadline starts ticking.
    @BeforeEach
    void resetDiscordAndAwaitAssignment() throws InterruptedException {
        DISCORD.resetAll();
        var container = Objects.requireNonNull(listeners.getListenerContainer("alert-dispatcher"));
        long until = System.nanoTime() + Duration.ofSeconds(30).toNanos();
        while (container.getAssignedPartitions().size() < 3) {
            if (System.nanoTime() > until) throw new AssertionError("alerts.v1 partitions not assigned in 30 s");
            Thread.sleep(100);
        }
    }

    protected static String uniqueId(String prefix) {
        return prefix + "-" + UUID.randomUUID();
    }

    protected static byte[] envelope(String fixture, String eventId, String key, Duration deadlineIn,
                                     Consumer<ObjectNode> edit) throws Exception {
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(FIXTURES.resolve(fixture + ".json")));
        Instant now = Instant.now();
        node.put("event_id", eventId);
        node.put("plan_id", key);
        node.put("handed_off_at", now.toString());
        node.put("deadline", now.plus(deadlineIn).toString());
        edit.accept(node);
        return JSON.writeValueAsBytes(node);
    }

    protected static String sign(byte[] value, String secret) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(EnvelopeVerifier.topicKey(secret), "HmacSHA256"));
        return HexFormat.of().formatHex(mac.doFinal(value));
    }

    protected static RecordMetadata publish(String key, byte[] value) throws Exception {
        return publish(key, value, sign(value, SECRET));
    }

    protected static RecordMetadata publish(String key, byte[] value, String sig) throws Exception {
        try (var producer = new KafkaProducer<>(Map.<String, Object>of("bootstrap.servers", KAFKA.getBootstrapServers()),
                new StringSerializer(), new ByteArraySerializer())) {
            var record = new ProducerRecord<String, byte[]>("alerts.v1", key, value);
            record.headers().add("x-sig", sig.getBytes(UTF_8));
            return producer.send(record).get();
        }
    }

    private static <T> List<T> read(String topic, Duration window, java.util.function.Function<ConsumerRecord<String, byte[]>, T> pick,
                                    java.util.function.Predicate<List<T>> done) {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, uniqueId("it"), ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed");
        List<T> found = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of(topic));
            long until = System.nanoTime() + window.toNanos();
            while (!done.test(found) && System.nanoTime() < until) {
                for (var record : consumer.poll(Duration.ofMillis(500))) {
                    T picked = pick.apply(record);
                    if (picked != null) found.add(picked);
                }
            }
        }
        return found;
    }

    protected static List<JsonNode> resultsFor(String eventId, Duration window) {
        return read("delivery-results.v1", window, r -> eventId.equals(r.key()) ? JSON.readTree(r.value()) : null, l -> false);
    }

    protected static JsonNode awaitResult(String eventId) {
        var found = read("delivery-results.v1", Duration.ofSeconds(30),
                r -> eventId.equals(r.key()) ? JSON.readTree(r.value()) : null, l -> !l.isEmpty());
        if (found.isEmpty()) throw new AssertionError("no committed result for " + eventId);
        return found.getFirst();
    }

    protected static List<ConsumerRecord<String, byte[]>> deadLetters(String key) {
        return read("alerts.v1.dlq", Duration.ofSeconds(20), r -> key.equals(r.key()) ? r : null, l -> !l.isEmpty());
    }

    protected static List<LoggedRequest> discordRequests() {
        return DISCORD.getAllServeEvents().stream().map(e -> e.getRequest())
                .sorted(Comparator.comparing(LoggedRequest::getLoggedDate)).toList();
    }

    protected static JsonNode payload(LoggedRequest request) {
        String type = Objects.requireNonNullElse(request.getHeader("Content-Type"), "");
        String body = type.startsWith("multipart/") ? request.getPart("payload_json").getBody().asString()
                : request.getBodyAsString();
        return JSON.readTree(body);
    }
}
