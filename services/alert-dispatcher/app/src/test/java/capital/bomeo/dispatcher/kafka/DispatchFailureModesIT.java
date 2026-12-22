package capital.bomeo.dispatcher.kafka;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.stubbing.Scenario.STARTED;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doAnswer;

import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.dispatch.Dispatcher;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.support.KafkaWireMockBase;
import java.time.Clock;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.random.RandomGenerator;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-31: the spec's failure modes end to end (spec § Testing; § Error handling summary).
class DispatchFailureModesIT extends KafkaWireMockBase {

    static final String POSTS = "/channels/\\d+/messages";
    static final String OK = "{\"id\":\"1300000000000000001\"}";
    static final Duration ROOMY = Duration.ofSeconds(20);

    /// Spied so one test can abort the listener transaction after the result is sent.
    @MockitoSpyBean(name = "kafkaTemplate")
    @SuppressWarnings("rawtypes")    // Boot declares KafkaTemplate<?, ?>, which no parameterised field matches
    KafkaTemplate template;

    @TestConfiguration
    static class CrashOnceAfterTheAck {
        @Bean
        @Primary
        Dispatcher crashOnceDispatcher(DiscordClient client, DiscordTokens tokens, Clock clock) {
            Set<String> crashed = ConcurrentHashMap.newKeySet();
            return new Dispatcher(client, tokens, clock, RandomGenerator.getDefault()) {
                @Override
                public DeliveryResult dispatch(AlertEvent event) {
                    DeliveryResult result = super.dispatch(event);
                    if (event.eventId().startsWith("crash-") && crashed.add(event.eventId())) {
                        throw new IllegalStateException("simulated crash after the Discord ack");
                    }
                    return result;
                }
            };
        }
    }

    static byte[] single(String eventId, String key, Duration deadlineIn, String content) throws Exception {
        return envelope("trade_closed-single", eventId, key, deadlineIn,
                n -> ((ObjectNode) n.get("posts").get(0)).put("content", content));
    }

    static List<String> nonces() {
        return discordRequests().stream().map(r -> payload(r).get("nonce").asString()).toList();
    }

    @Test
    void aPlansEnvelopesArePostedInQueueOrder() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).withRequestBody(containing("\"first\""))
                .willReturn(okJson(OK).withFixedDelay(500)));
        DISCORD.stubFor(post(urlPathMatching(POSTS)).withRequestBody(notContaining("\"first\"")).willReturn(okJson(OK)));
        String key = uniqueId("p");
        List<String> ids = List.of(uniqueId("order"), uniqueId("order"), uniqueId("order"));
        List<String> contents = List.of("first", "second", "third");
        for (int i = 0; i < 3; i++) publish(key, single(ids.get(i), key, ROOMY, contents.get(i)));

        for (String id : ids) assertThat(awaitResult(id).get("kind").asString()).isEqualTo("delivered");
        assertThat(discordRequests()).extracting(r -> payload(r).get("content").asString())
                .containsExactly("first", "second", "third");
        var requests = discordRequests();
        assertThat(requests.get(1).getLoggedDate().getTime() - requests.get(0).getLoggedDate().getTime())
                .isGreaterThanOrEqualTo(500);   // the second waits for the first's delayed ack
    }

    @Test
    void a429IsRetriedAfterRetryAfterWithTheSameNonce() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("429").whenScenarioStateIs(STARTED).willSetStateTo("ok")
                .willReturn(aResponse().withStatus(429).withHeader("Retry-After", "1")
                        .withHeader("Content-Type", "application/json").withBody("{\"retry_after\":0.3,\"global\":false}")));
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("429").whenScenarioStateIs("ok").willReturn(okJson(OK)));
        String id = uniqueId("rl"), key = uniqueId("p");
        publish(key, single(id, key, ROOMY, "rate limited"));

        assertThat(awaitResult(id).get("kind").asString()).isEqualTo("delivered");
        var requests = discordRequests();
        assertThat(requests).hasSize(2);
        assertThat(nonces().get(0)).isEqualTo(nonces().get(1));
        assertThat(requests.get(1).getLoggedDate().getTime() - requests.get(0).getLoggedDate().getTime())
                .isGreaterThanOrEqualTo(1000);   // the header's 1 s, not the body's 0.3 s
    }

    @Test
    void a5xxIsRetriedUntilTheDeadlineThenRetryable() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).willReturn(aResponse().withStatus(503)));
        String id = uniqueId("5xx"), key = uniqueId("p");
        publish(key, single(id, key, Duration.ofSeconds(3), "server error"));

        JsonNode result = awaitResult(id);
        assertThat(result.get("kind").asString()).isEqualTo("retryable");
        assertThat(result.get("error").asString()).isEqualTo("discord_503");
        assertThat(discordRequests().size()).isGreaterThanOrEqualTo(2);
    }

    @Test
    void aPassedDeadlineExpiresWithoutARequest() throws Exception {
        String id = uniqueId("exp"), key = uniqueId("p");
        publish(key, single(id, key, Duration.ofSeconds(-1), "too late"));

        JsonNode result = awaitResult(id);
        assertThat(result.get("kind").asString()).isEqualTo("expired");
        assertThat(result.get("reason").asString()).isEqualTo("deadline_passed");
        assertThat(discordRequests()).isEmpty();
    }

    @Test
    void aMirrorThatLandedBeforeA503IsPartial() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("partial").whenScenarioStateIs(STARTED)
                .willSetStateTo("full").willReturn(okJson(OK)));
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("partial").whenScenarioStateIs("full")
                .willReturn(aResponse().withStatus(503)));
        String id = uniqueId("partial"), key = uniqueId("p");
        publish(key, envelope("alert-single", id, key, Duration.ofSeconds(3), n -> {}));

        JsonNode result = awaitResult(id);
        assertThat(result.get("kind").asString()).isEqualTo("partial");
        assertThat(result.get("error").asString()).isEqualTo("discord_503");
        assertThat(result.get("posts")).hasSize(1);
        assertThat(result.get("posts").get(0).get("role").asString()).isEqualTo("mirror");
    }

    @Test
    void aLostResponseIsRetriedWithTheSameNonceAndKeepsTheMessage() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("lost").whenScenarioStateIs(STARTED)
                .willSetStateTo("replayed").willReturn(okJson(OK).withFixedDelay(2000)));   // past the 1 s read timeout
        DISCORD.stubFor(post(urlPathMatching(POSTS)).inScenario("lost").whenScenarioStateIs("replayed")
                .willReturn(okJson(OK)));
        String id = uniqueId("lost"), key = uniqueId("p");
        publish(key, single(id, key, ROOMY, "lost response"));

        JsonNode result = awaitResult(id);
        assertThat(result.get("kind").asString()).isEqualTo("delivered");
        assertThat(result.get("posts").get(0).get("message_id").asString()).isEqualTo("1300000000000000001");
        assertThat(nonces()).hasSize(2).containsOnly(nonces().getFirst());
    }

    @Test
    void aCrashAfterTheAckReplaysWithTheSameNonceAndCommitsOneResult() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).willReturn(okJson(OK)));
        String id = uniqueId("crash"), key = uniqueId("p");
        publish(key, single(id, key, ROOMY, "crash"));

        assertThat(awaitResult(id).get("kind").asString()).isEqualTo("delivered");
        assertThat(resultsFor(id, Duration.ofSeconds(5))).hasSize(1);
        assertThat(nonces()).hasSize(2).containsOnly(nonces().getFirst());
    }

    @Test
    void aCrashAfterTheResultSendAbortsItAndCommitsOnlyTheReplays() throws Exception {
        DISCORD.stubFor(post(urlPathMatching(POSTS)).willReturn(okJson(OK)));
        String id = uniqueId("abort"), key = uniqueId("p");
        Set<String> aborted = ConcurrentHashMap.newKeySet();
        doAnswer(call -> {
            var sent = (CompletableFuture<?>) call.callRealMethod();
            if (id.equals(call.<ProducerRecord<Object, Object>>getArgument(0).key()) && aborted.add(id)) {
                sent.get(10, TimeUnit.SECONDS);   // the broker holds the result before the abort
                throw new IllegalStateException("simulated crash after the result send");
            }
            return sent;
        }).when(template).send(any(ProducerRecord.class));
        publish(key, single(id, key, ROOMY, "abort"));

        assertThat(awaitResult(id).get("kind").asString()).isEqualTo("delivered");
        assertThat(resultsFor(id, Duration.ofSeconds(5))).hasSize(1);
        assertThat(aborted).containsExactly(id);
        assertThat(nonces()).hasSize(2).containsOnly(nonces().getFirst());
    }

    @Test
    void aTamperedValueIsDeadLetteredAndNeverPosted() throws Exception {
        String id = uniqueId("tamper"), key = uniqueId("p");
        byte[] original = single(id, key, ROOMY, "sell at 182");
        byte[] tampered = new String(original, UTF_8).replace("sell at 182", "sell at 128").getBytes(UTF_8);
        publish(key, tampered, sign(original, SECRET));

        assertThat(awaitResult(id).get("reason").asString()).isEqualTo("bad_signature");
        assertThat(deadLetters(key)).hasSize(1).first().satisfies(r -> assertThat(r.value()).isEqualTo(tampered));
        assertThat(discordRequests()).isEmpty();
    }
}
