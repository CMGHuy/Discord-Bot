package capital.bomeo.dispatcher.ops;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.discord.DiscordTokens;
import com.github.tomakehurst.wiremock.WireMockServer;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.net.ServerSocket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.*;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.streams.KafkaStreams;
import org.junit.jupiter.api.*;
import org.junit.jupiter.api.extension.ExtendWith;
import org.springframework.boot.test.system.CapturedOutput;
import org.springframework.boot.test.system.OutputCaptureExtension;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.Status;
import org.springframework.web.client.RestClient;

/// v276 V276-35: the three health indicators, the dispatch meters and the minute log line.
@ExtendWith(OutputCaptureExtension.class)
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
    void aForbiddenTokenIsRejected() {
        DISCORD.stubFor(get(urlEqualTo("/users/@me")).withHeader("Authorization", equalTo("Bot tok-forbidden"))
                .willReturn(aResponse().withStatus(403)));
        Health health = discord("tok-forbidden", "").health();
        assertEquals(Status.DOWN, health.getStatus());
        assertEquals("token_rejected", health.getDetails().get("reason"));
        assertEquals("token_rejected", health.getDetails().get("live"));
    }

    @Test
    void aTransportErrorIsUnknownWithoutShowingTheToken() throws Exception {
        int closedPort;
        try (ServerSocket socket = new ServerSocket(0)) {
            closedPort = socket.getLocalPort();
        }
        Health health = new DiscordHealthIndicator(RestClient.builder().baseUrl("http://localhost:" + closedPort).build(),
                new DiscordTokens("tok-live-secret", ""), clock).health();
        assertEquals(Status.UNKNOWN, health.getStatus());
        assertEquals("unreachable", health.getDetails().get("live"));
        assertFalse(health.toString().contains("tok-live-secret"));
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
        Health up = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.REBALANCING, () -> true).health();
        assertEquals(Status.UP, up.getStatus());
        assertEquals("REBALANCING", up.getDetails().get("streams"));
        Health noBroker = new KafkaHealthIndicator(() -> { throw new TimeoutException("2 s"); },
                () -> KafkaStreams.State.RUNNING, () -> true).health();
        assertEquals(Status.DOWN, noBroker.getStatus());
        assertEquals("broker_unreachable", noBroker.getDetails().get("reason"));
        assertEquals("TimeoutException", noBroker.getDetails().get("error"));
        Health streamsFailed = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.ERROR, () -> true).health();
        assertEquals(Status.DOWN, streamsFailed.getStatus());
        assertEquals("streams_error", streamsFailed.getDetails().get("reason"));
        Health streamsFailing = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.PENDING_ERROR, () -> true).health();
        assertEquals(Status.DOWN, streamsFailing.getStatus());
        assertEquals("streams_error", streamsFailing.getDetails().get("reason"));
        assertEquals("NOT_STARTED", new KafkaHealthIndicator(() -> "c", () -> null, () -> true).health().getDetails().get("streams"));
    }

    @Test
    void kafkaIsDownWhenTheAlertListenerHasStopped() {
        Health stopped = new KafkaHealthIndicator(() -> "cluster-1", () -> KafkaStreams.State.RUNNING, () -> false).health();
        assertEquals(Status.DOWN, stopped.getStatus());
        assertEquals("listener_stopped", stopped.getDetails().get("reason"));
        assertEquals("RUNNING", stopped.getDetails().get("streams"));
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

    @Test
    void aFailedSendIsLoggedWithoutItsValue(CapturedOutput output) {
        new DispatchMetrics(new SimpleMeterRegistry()).onError(
                new ProducerRecord<>("delivery-results.v1", "e-1", "private-value"), null, new TimeoutException("2 s"));
        assertTrue(output.getAll().contains("kafka send failed topic=delivery-results.v1 key=e-1 cause=TimeoutException"));
        assertFalse(output.getAll().contains("private-value"));
    }
}
