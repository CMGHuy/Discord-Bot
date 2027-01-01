package capital.bomeo.dispatcher;

import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.okJson;
import static com.github.tomakehurst.wiremock.client.WireMock.post;
import static com.github.tomakehurst.wiremock.client.WireMock.postRequestedFor;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathMatching;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.fail;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import com.github.tomakehurst.wiremock.client.WireMock;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.SplittableRandom;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.MethodOrderer.OrderAnnotation;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.Network;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-36b: the built image under the spec's burst, inside its compose caps.
/// Runs only in the `image-it` profile (`smoke-test.sh`), because it needs the image built first.
@TestMethodOrder(OrderAnnotation.class)
class MemoryBudgetIT {

    static final long RSS_LIMIT_KB = 280L * 1024;
    static final long CAP_BYTES = 320L * 1024 * 1024;
    static final String SECRET = "burst-secret";
    static final int SMALL = 300;
    static final int LARGE = 30;
    static final int LARGE_PNG_BYTES = 1_400_000;
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Network NET = Network.newNetwork();
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:4.1.1")
            .withNetwork(NET).withListener("kafka:19092");
    static final GenericContainer<?> DISCORD = new GenericContainer<>("wiremock/wiremock:3.13.1")
            .withNetwork(NET).withNetworkAliases("discord").withExposedPorts(8080)
            .withCommand("--disable-http2-plain"); // DiscordClient would otherwise attempt h2c
    static GenericContainer<?> app;
    static WireMock wiremock;

    @BeforeAll
    static void start() throws Exception {
        String image = System.getProperty("dispatcher.image", "");
        if (image.isBlank()) {
            fail("set -Ddispatcher.image (smoke-test.sh passes it)");
        }
        KAFKA.start();
        DISCORD.start();
        createTopics();
        wiremock = new WireMock(DISCORD.getHost(), DISCORD.getMappedPort(8080));
        wiremock.register(post(urlPathMatching("/channels/[0-9]+/messages"))
                .willReturn(okJson("{\"id\":\"1300000000000000001\"}")));
        wiremock.register(get(urlPathEqualTo("/users/@me"))
                .willReturn(okJson("{\"id\":\"1\",\"username\":\"burst\"}")));
        app = new GenericContainer<>(DockerImageName.parse(image))
                .withNetwork(NET)
                .withEnv(Map.of("KAFKA_BOOTSTRAP", "kafka:19092", "ALERT_SIGNING_SECRET", SECRET,
                        "DISCORD_TOKEN", "burst-token", "ALERT_SHADOW_DISCORD_TOKEN", "burst-shadow",
                        "DISPATCHER_DISCORD_BASEURL", "http://discord:8080"))
                .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig()
                        .withMemory(CAP_BYTES).withMemorySwap(CAP_BYTES))
                .waitingFor(Wait.forLogMessage(".*Started DispatcherApplication.*", 1)
                        .withStartupTimeout(Duration.ofSeconds(120)));
        app.start();
    }

    @AfterAll
    static void stop() {
        if (app != null) {
            app.stop();
        }
        DISCORD.stop();
        KAFKA.stop();
        NET.close();
    }

    static void createTopics() throws Exception {
        Map<String, String> big = Map.of("max.message.bytes", "2097152");
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(
                    new NewTopic("alerts.v1", 3, (short) 1).configs(big),
                    new NewTopic("delivery-results.v1", 3, (short) 1),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1).configs(big),
                    new NewTopic("plan-events.v1", 3, (short) 1),
                    new NewTopic("plan-state.v1", 3, (short) 1).configs(Map.of("cleanup.policy", "compact")),
                    new NewTopic("delivery-stats.v1", 1, (short) 1))).all().get();
        }
    }

    static long rssKb() throws Exception {
        var out = app.execInContainer("awk", "/^VmRSS:/ {print $2}", "/proc/1/status");
        return Long.parseLong(out.getStdout().trim());
    }

    static byte[] envelope(int i, String pngBase64) throws Exception {
        Path fixture = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json");
        ObjectNode doc = (ObjectNode) JSON.readTree(Files.readAllBytes(fixture));
        Instant now = Instant.now().truncatedTo(ChronoUnit.MICROS);
        doc.put("event_id", "burst-" + i);
        doc.put("plan_id", "plan-burst-" + i);
        doc.put("handed_off_at", now.toString());
        doc.put("deadline", now.plusSeconds(180).toString());
        for (JsonNode post : doc.withArray("posts")) {
            ((ObjectNode) post).putNull("already_posted_message_id");
        }
        if (pngBase64 != null) {
            ObjectNode first = (ObjectNode) doc.withArray("posts").get(0);
            first.putObject("attachment").put("filename", "chart.png").put("png_base64", pngBase64);
        }
        return JSON.writeValueAsBytes(doc);
    }

    static int postsPerEvent() throws Exception {
        Path fixture = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json");
        return JSON.readTree(Files.readAllBytes(fixture)).get("posts").size();
    }

    static void publishBurst() throws Exception {
        byte[] png = new byte[LARGE_PNG_BYTES];
        new SplittableRandom(7).nextBytes(png);
        String large = Base64.getEncoder().encodeToString(png);
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ProducerConfig.MAX_REQUEST_SIZE_CONFIG, 2_097_152, ProducerConfig.ACKS_CONFIG, "all");
        try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
            for (int i = 0; i < SMALL + LARGE; i++) {
                byte[] value = envelope(i, i < LARGE ? large : null);
                var record = new ProducerRecord<>("alerts.v1", "plan-burst-" + i, value);
                record.headers().add(EnvelopeVerifier.SIG_HEADER, EnvelopeVerifier.sign(value, SECRET).getBytes(UTF_8));
                producer.send(record);
            }
            producer.flush();
        }
    }

    static Set<String> deliveredWithin(Duration window) {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "burst-reader", ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed");
        Set<String> delivered = new HashSet<>();
        List<String> other = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of("delivery-results.v1"));
            long until = System.nanoTime() + window.toNanos();
            while (delivered.size() < SMALL + LARGE && System.nanoTime() < until) {
                for (var r : consumer.poll(Duration.ofMillis(500))) {
                    JsonNode result = JSON.readTree(r.value());
                    if ("delivered".equals(result.get("kind").asString())) {
                        delivered.add(result.get("event_id").asString());
                    } else {
                        other.add(result.get("event_id").asString() + "=" + result.get("kind").asString());
                    }
                }
            }
        }
        assertThat(other).as("non-delivered results").isEmpty();
        return delivered;
    }

    @Test
    @Order(1)
    void idleRssIsWithinTheBudgetAndTheHealthcheckPasses() throws Exception {
        long until = System.nanoTime() + Duration.ofSeconds(60).toNanos();
        int exit = -1;
        while (exit != 0 && System.nanoTime() < until) {
            exit = app.execInContainer("/app/entrypoint.sh", "healthcheck").getExitCode();
            Thread.sleep(1000);
        }
        assertThat(exit).as("entrypoint.sh healthcheck").isZero();
        long idle = rssKb();
        System.out.println("burst: idle RSS " + idle + " kB (limit " + RSS_LIMIT_KB + " kB)");
        assertThat(idle).isLessThanOrEqualTo(RSS_LIMIT_KB);
    }

    @Test
    @Order(2)
    void aBurstOfSmallAndNearTwoMibAlertsStaysWithinTheBudget() throws Exception {
        AtomicLong maxRss = new AtomicLong(rssKb());
        AtomicBoolean sampling = new AtomicBoolean(true);
        Thread sampler = Thread.ofVirtual().start(() -> {
            while (sampling.get()) {
                try {
                    maxRss.accumulateAndGet(rssKb(), Math::max);
                    Thread.sleep(500);
                } catch (InterruptedException _) {
                    return;
                } catch (Exception _) {
                    // the container is gone; the isRunning assertion below reports it
                }
            }
        });

        publishBurst();
        Set<String> delivered = deliveredWithin(Duration.ofSeconds(240));
        sampling.set(false);
        sampler.join();

        System.out.println("burst: peak RSS " + maxRss.get() + " kB (limit " + RSS_LIMIT_KB + " kB)");
        assertThat(delivered).hasSize(SMALL + LARGE);
        assertThat(maxRss.get()).as("max VmRSS kB during the burst").isLessThanOrEqualTo(RSS_LIMIT_KB);
        assertThat(app.isRunning()).isTrue();
        assertThat(app.getDockerClient().inspectContainerCmd(app.getContainerId()).exec()
                .getState().getOOMKilled()).isNotEqualTo(Boolean.TRUE);
        assertThat(app.getLogs()).doesNotContain("OutOfMemoryError");
        assertThat(wiremock.find(postRequestedFor(urlPathMatching("/channels/[0-9]+/messages"))))
                .hasSize((SMALL + LARGE) * postsPerEvent());
    }
}
