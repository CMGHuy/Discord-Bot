package capital.bomeo.dispatcher.kafka;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.stubbing.Scenario.STARTED;
import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.support.KafkaWireMockBase;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-31: the spec's failure modes end to end (spec § Testing; § Error handling summary).
class DispatchFailureModesIT extends KafkaWireMockBase {

    static final String POSTS = "/channels/\\d+/messages";
    static final String OK = "{\"id\":\"1300000000000000001\"}";
    static final Duration ROOMY = Duration.ofSeconds(20);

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
                .isGreaterThanOrEqualTo(300);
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
}
