package capital.bomeo.dispatcher.discord;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.Attachment;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.envelope.Role;
import com.github.tomakehurst.wiremock.junit5.WireMockExtension;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.RegisterExtension;
import org.springframework.web.client.RestClient;

/// v276 V276-28: the Discord HTTP adapter against WireMock (spec § Java side, `discord/`).
class DiscordClientTest {

    @RegisterExtension
    static WireMockExtension wm = WireMockExtension.newInstance()      // no h2c: Discord is HTTPS (ALPN)
            .options(wireMockConfig().dynamicPort().http2PlainDisabled(true)).build();

    static final String CHANNEL = "1234567890123456789";          // above 2^53: must stay a string
    static final String PATH = "/channels/" + CHANNEL + "/messages";
    static final String NONCE = "0123456789abcdef012345678";
    static final byte[] PNG = Base64.getDecoder().decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==");

    final RateLimiter limiter = new RateLimiter(Clock.fixed(Instant.parse("2026-12-16T15:00:00Z"), ZoneOffset.UTC));

    DiscordClient client() {
        return client(Duration.ofSeconds(10));       // generous: a cold, loaded container answers slowly
    }

    DiscordClient client(Duration readTimeout) {
        return new DiscordClient(RestClient.builder(), limiter, wm.baseUrl(), Duration.ofSeconds(1), readTimeout);
    }

    static Post alertPost(String content, int flags, Attachment attachment, List<Map<String, Object>> components) {
        return new Post(Role.MIRROR, CHANNEL, content, List.of(Map.of("title", "AAPL long")), components, flags,
                attachment, NONCE, null);
    }

    @Test
    void jsonPostCarriesNonceEnforceNonceFlagsAndComponents() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1300000000000000001\"}")));
        var components = List.<Map<String, Object>>of(Map.of("type", 1, "components",
                List.of(Map.of("type", 2, "style", 2, "label", "Chart", "custom_id", "chart:p-AAPL"))));

        var response = client().send(alertPost("hello", 4096, null, components), "live-token");

        assertThat(response).isEqualTo(new DiscordResponse.Ok("1300000000000000001"));
        wm.verify(postRequestedFor(urlEqualTo(PATH))
                .withHeader("Authorization", equalTo("Bot live-token"))
                .withHeader("User-Agent", equalTo("DiscordBot (https://bomeo-capital.com, 1.0.0)"))
                .withHeader("Content-Type", containing("application/json"))
                .withRequestBody(matchingJsonPath("$.nonce", equalTo(NONCE)))
                .withRequestBody(matchingJsonPath("$.enforce_nonce", equalTo("true")))
                .withRequestBody(matchingJsonPath("$.flags", equalTo("4096")))
                .withRequestBody(matchingJsonPath("$.content", equalTo("hello")))
                .withRequestBody(matchingJsonPath("$.embeds[0].title", equalTo("AAPL long")))
                .withRequestBody(matchingJsonPath("$.components[0].components[0].custom_id", equalTo("chart:p-AAPL"))));
    }

    @Test
    void nullContentAndComponentsAreOmitted() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1\"}")));
        client().send(alertPost(null, 0, null, null), "t");
        wm.verify(postRequestedFor(urlEqualTo(PATH))
                .withRequestBody(notContaining("\"content\""))
                .withRequestBody(notContaining("\"components\""))
                .withRequestBody(matchingJsonPath("$.flags", equalTo("0"))));
    }

    @Test
    void anAttachmentGoesMultipartWithPayloadJsonAndTheFile() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"7\"}")));
        var attachment = Attachment.ofBase64("AAPL_2w.png", Base64.getEncoder().encodeToString(PNG));

        assertThat(client().send(alertPost("chart", 0, attachment, null), "t")).isEqualTo(new DiscordResponse.Ok("7"));

        wm.verify(postRequestedFor(urlEqualTo(PATH))
                .withHeader("Content-Type", containing("multipart/form-data"))
                .withRequestBodyPart(aMultipart().withName("payload_json")
                        .withBody(matchingJsonPath("$.attachments[0].filename", equalTo("AAPL_2w.png"))).build())
                .withRequestBodyPart(aMultipart().withName("payload_json")
                        .withBody(matchingJsonPath("$.nonce", equalTo(NONCE))).build())
                .withRequestBodyPart(aMultipart().withName("files[0]")
                        .withHeader("Content-Disposition", containing("filename=\"AAPL_2w.png\""))
                        .withBody(binaryEqualTo(PNG)).build()));
    }

    @Test
    void theFixturePostsGoOutWithTheirFlagsAndButtons() throws Exception {
        wm.stubFor(post(urlPathMatching("/channels/\\d+/messages")).willReturn(okJson("{\"id\":\"9\"}")));
        Path file = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json");
        AlertEvent event = EnvelopeCodec.decode(Files.readAllBytes(file));

        for (Post p : event.posts()) {
            assertThat(client().send(p, "t")).isEqualTo(new DiscordResponse.Ok("9"));
        }

        Post full = event.posts().getLast();
        wm.verify(postRequestedFor(urlEqualTo("/channels/" + full.channelId() + "/messages"))
                .withRequestBodyPart(aMultipart().withName("payload_json")
                        .withBody(matchingJsonPath("$.flags", equalTo(String.valueOf(full.flags())))).build())
                .withRequestBodyPart(aMultipart().withName("payload_json")
                        .withBody(matchingJsonPath("$.components[0].components")).build()));
    }

    @Test
    void aNumericIdKeepsEveryDigit() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":1300000000000000001}")));
        assertThat(client().send(alertPost("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.Ok("1300000000000000001"));
    }

    @Test
    void a2xxWithoutAnIdIsATransportError() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{}")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_bad_body"));
    }

    @Test
    void a429ReadsTheBodyRetryAfterBeforeTheHeader() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429).withHeader("Retry-After", "3")
                .withHeader("Content-Type", "application/json").withBody("{\"retry_after\":2.5,\"global\":false}")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofMillis(2500), false));
    }

    @Test
    void aGlobal429IsFlaggedAndAHeaderOnly429UsesTheHeader() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429).withHeader("Retry-After", "4")
                .withHeader("X-RateLimit-Global", "true")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofSeconds(4), true));
    }

    @Test
    void a429BodyAloneCanFlagTheLimitAsGlobal() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429)
                .withHeader("Content-Type", "application/json").withBody("{\"retry_after\":1.0,\"global\":true}")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofSeconds(1), true));
    }

    @Test
    void serverAndClientErrorsMapToTheirRecords() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(503)));
        assertThat(client().send(alertPost("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.ServerError(503));

        String longBody = "{\"code\":50035,\"message\":\"" + "x".repeat(600) + "\"}";
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(400).withBody(longBody)));
        var response = (DiscordResponse.ClientError) client().send(alertPost("x", 0, null, null), "t");
        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body()).hasSize(500).startsWith("{\"code\":50035");
    }

    @Test
    void aSlowResponseIsATimeoutAndARefusedConnectionIsIo() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1\"}").withFixedDelay(1500)));
        assertThat(client(Duration.ofMillis(300)).send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_timeout"));

        var refused = new DiscordClient(RestClient.builder(), limiter, "http://127.0.0.1:1",
                Duration.ofSeconds(1), Duration.ofMillis(300));
        assertThat(refused.send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_io"));
    }

    @Test
    void anExhaustedBucketWaitsWithoutSendingAgain() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1\"}")
                .withHeader("X-RateLimit-Bucket", "abc")
                .withHeader("X-RateLimit-Remaining", "0")
                .withHeader("X-RateLimit-Reset-After", "5.0")));
        assertThat(client().send(alertPost("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.Ok("1"));

        var second = client().send(alertPost("y", 0, null, null), "t");

        assertThat(second).isInstanceOf(DiscordResponse.RateLimited.class);
        assertThat(((DiscordResponse.RateLimited) second).retryAfter()).isPositive().isLessThanOrEqualTo(Duration.ofSeconds(5));
        wm.verify(1, postRequestedFor(urlEqualTo(PATH)));
    }

    @Test
    void aBodyThatIsNotJsonStillMapsToARecord() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(200).withBody("<html>")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_bad_body"));

        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429).withBody("<html>")));
        assertThat(client().send(alertPost("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofSeconds(1), false));
    }

    @Test
    void aTokenTheHeaderCannotCarryNeverReachesTheExceptionMessage() {
        assertThatThrownBy(() -> client().send(alertPost("x", 0, null, null), "secret-token\n"))
                .isInstanceOf(IllegalStateException.class).hasMessage("token_malformed").hasNoCause();
        wm.verify(0, postRequestedFor(urlEqualTo(PATH)));
    }

    @Test
    void tokensAreChosenByShadowAndNeverPrinted() {
        var tokens = new DiscordTokens("live-secret", "shadow-secret");
        assertThat(tokens.forShadow(false)).isEqualTo("live-secret");
        assertThat(tokens.forShadow(true)).isEqualTo("shadow-secret");
        assertThat(tokens.toString()).isEqualTo("DiscordTokens[live=***, shadow=***]");
        assertThatThrownBy(() -> new DiscordTokens("live-secret", "").forShadow(true))
                .isInstanceOf(IllegalStateException.class).hasMessage("shadow_token_missing");
        assertThatThrownBy(() -> new DiscordTokens(" ", "s").forShadow(false))
                .isInstanceOf(IllegalStateException.class).hasMessage("live_token_missing");
    }
}
