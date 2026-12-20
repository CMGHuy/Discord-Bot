# v276 — Java 25 + Kafka alert dispatcher, part 8: Discord client, dispatcher, transactional listener

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-28..V276-30b (with V276-29b and V276-30b, split at the 20 KB cap). The failure-mode tests, V276-31 and V276-31b, are in [`_8b-java-failure-modes.md`](2026-12-16-v276-java-kafka-alert-dispatcher_8b-java-failure-modes.md) to keep this file under 1500 lines. V276-28 is the one class that talks HTTP to Discord: JSON or multipart, the per-post `nonce` with `enforce_nonce`, and every response mapped onto a sealed `DiscordResponse`. V276-29 turns one verified envelope into one `DeliveryResult`: posts in order, a deadline check before every post, retries inside the deadline, the mirror skip, and `event_id`/`plan_id` bound as scoped values for the log pattern. V276-30 wires the `alerts.v1` listener inside a `KafkaTransactionManager`, so the result record and the consumed offset commit together, and dead-letters what it cannot trust. V276-31 proves the failure modes end to end against a real broker and a fake Discord.

Abbreviations: `SVC` = `services/alert-dispatcher`, `J` = `SVC/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `SVC/app/src/test/java/capital/bomeo/dispatcher`. Every Java task verifies with `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=<Class>` from the repo root (naming the class runs a Testcontainers `*IT` through surefire too), then `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check` for the complexity gate; no task runs the whole Maven build or the Python suite.

**Contracts from other parts these tasks consume (ledger, rely on these names):**
- V276-24: `mvn-docker.sh <mvn args>` (repo root at `/w`, Docker socket for Testcontainers); system property `contracts.dir` = repo `contracts/` in surefire and failsafe; `application.yml` exists (this part adds keys, never removes V276-24's); PMD `CyclomaticComplexity` at 15 fails `verify`.
- V276-25 (as written in part 7): `envelope.AlertEvent(int schemaVersion, String eventId, Kind kind, String planId, String leaseToken, Instant deadline, Instant queuedAt, Instant analysedAt, Instant handedOffAt, boolean shadow, Phase phase, List<Post> posts)` with `recordKey()`; `envelope.Post(Role role, String channelId, String content, List<Map<String,Object>> embeds, List<Map<String,Object>> components, int flags, Attachment attachment, String nonce, String alreadyPostedMessageId)` with `silent()`, `alreadyPosted()`; `envelope.Attachment(String filename, String pngBase64)` with `byte[] png()`; enums `Kind`, `Phase`, `Role` (`MIRROR`, `FULL`, `SINGLE`) with `wire()`; static-only `EnvelopeCodec` with `MAPPER` (Jackson 3 `JsonMapper`) and `decode(byte[]) -> AlertEvent`; `InvalidEnvelopeException(String reason, String message[, Throwable cause])` with `reason()` and `REASON_JSON = "invalid_json"`, `REASON_SCHEMA = "invalid_schema"`, `REASON_SIGNATURE = "bad_signature"` (its message never carries the record value).
- V276-25b: `result.PostedMessage(Role, String channelId, String messageId, Instant ackedAt, String digest)`; `result.PostDigest.of(Post) -> String`; `result.ResultCodec.encode(AlertEvent, DeliveryResult, Instant completedAt) -> byte[]`; sealed `result.DeliveryResult` (below).
- V276-26: `EnvelopeVerifier(String secret, String previousSecret)`, `boolean verify(byte[] value, String signatureHex)` (false for a null or malformed signature, or no configured secret), `static byte[] topicKey(String secret)`, `static String sign(byte[] value, String secret)`.
- V276-27: `discord.RateLimiter(Clock clock)`, `Duration waitFor(String route, String channelId)` (`Duration.ZERO` = send now, and reserves one request; a positive wait reserves nothing), `void observe(String route, String channelId, RateLimiter.RateLimitHeaders headers)`, `record RateLimitHeaders(String bucket, Integer remaining, Duration resetAfter, Duration retryAfter, boolean global)` with `NONE` and `static RateLimitHeaders parse(Function<String, String> header)`.
- V276-21: `contracts/fixtures/alert-event/alert-single.json` (posts `mirror`, `full`; the `full` post carries the 1×1 PNG and the plan buttons), `contracts/fixtures/digest/posts.json`, `contracts/fixtures/signed/alert-event.signed.json` (`secret` `"fixture-secret"`), and the shared literals: errors `discord_503`, `discord_429`, `discord_400`; reasons `deadline_passed`, `discord_4xx`.

**`DeliveryResult` as V276-25b defines it** (part 7): nested records `Delivered(List<PostedMessage> posts)`, `Partial(List<PostedMessage> posts, String error)` (at least one post), `Retryable(String error, Duration retryAfter)` (`retryAfter` nullable), `Expired()` (encoded with reason `deadline_passed`) and `Rejected(String error, String reason)`; `posts()` is empty unless delivered or partial. Literals `DeliveryResult.REASON_DEADLINE = "deadline_passed"`, `REASON_DISCORD_4XX = "discord_4xx"`, `static String discordError(int status)` → `"discord_" + status`. `ResultCodec.encode` writes `retry_after_s` from `retryAfter`.

# Phase 8 — Discord delivery in Java

### Task V276-28: `DiscordClient`: JSON or multipart, nonce, response mapping

**Model:** sonnet — one HTTP adapter with a closed response mapping, every branch pinned by a WireMock test.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordResponse.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordTokens.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordClient.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/discord/DiscordClientTest.java`

**Interfaces:**
- Consumes: V276-25 `Post`, `Attachment`, `Role`, `EnvelopeCodec.decode`; V276-27 `RateLimiter`, `RateLimiter.RateLimitHeaders`; V276-21 `contracts/fixtures/alert-event/alert-single.json`.
- Produces (ledger, final):
  - `sealed interface DiscordResponse` with records `Ok(String messageId)`, `RateLimited(Duration retryAfter, boolean global)`, `ServerError(int status)`, `ClientError(int status, String body)`, `TransportError(String error)`.
  - `public class DiscordClient` (not final, `send` overridable: V276-29's tests script it): `public static final String ROUTE = "POST /channels/{channel_id}/messages"`, `CONNECT_TIMEOUT = Duration.ofSeconds(3)`, `READ_TIMEOUT = Duration.ofSeconds(10)`; `public DiscordClient(RestClient.Builder builder, RateLimiter limiter, String baseUrl)` (the two default timeouts) and `public DiscordClient(RestClient.Builder builder, RateLimiter limiter, String baseUrl, Duration connectTimeout, Duration readTimeout)` (V276-30 binds it to properties, V276-31 shortens the read timeout); `public DiscordResponse send(Post post, String token)`.
  - `public record DiscordTokens(String live, String shadow)` with `String forShadow(boolean shadow)`; `toString()` masks both values.

**Decisions this task pins:**
- **Request.** `POST {baseUrl}/channels/{post.channelId()}/messages` with `Authorization: Bot <token>`. `baseUrl` is `https://discord.com/api/v10` in production (V276-30's default) and WireMock's base URL in tests. The JSON payload carries `content` (omitted when null), `embeds` (as given, possibly empty), `components` (omitted when null), `flags`, `nonce` and `enforce_nonce: true`. A post with an `attachment` adds `attachments: [{"id": 0, "filename": <filename>}]` and goes as `multipart/form-data`: part `payload_json` (`application/json`) with that payload, and part `files[0]` (`image/png`, the attachment's filename, the decoded `pngBase64` bytes). The payload is serialised by the class's own `JsonMapper` and sent as bytes, so no message-converter choice changes the wire.
- **HTTP client.** `RestClient` on `JdkClientHttpRequestFactory` over `HttpClient.newBuilder().connectTimeout(connectTimeout)`, with `setReadTimeout(readTimeout)`. The status is read through `exchange(...)`, so no 4xx or 5xx becomes an exception.
- **Rate limits before the request.** `send` first asks `limiter.waitFor(ROUTE, channelId)`. A positive wait returns `RateLimited(wait, false)` and sends nothing; the dispatcher decides whether to wait (V276-29). After every HTTP response, including a 429, `limiter.observe(ROUTE, channelId, RateLimiter.RateLimitHeaders.parse(responseHeaders::getFirst))`; a transport error observes nothing.
- **Response mapping** (one static, package-private `map(int status, HttpHeaders headers, byte[] body)`, under complexity 15):

| Response | `DiscordResponse` |
|---|---|
| 2xx with a string or number `id` | `Ok(id as text)`; ids are never read through a `double` |
| 2xx without `id` | `TransportError("transport_bad_body")`; the dispatcher retries with the same nonce |
| 429 | `RateLimited(retryAfter, global)`: body `retry_after` (seconds, fractional) first, else header `Retry-After` (seconds), else 1 s; `global` = body `global` or header `X-RateLimit-Global: true` |
| 5xx | `ServerError(status)` |
| other 4xx | `ClientError(status, body as UTF-8, cut to 500 chars)` |
| `ResourceAccessException` whose cause chain holds an `HttpTimeoutException` or `SocketTimeoutException` | `TransportError("transport_timeout")` |
| any other `ResourceAccessException` | `TransportError("transport_io")` |

- **Tokens never leave the class.** No log line carries a token or the `Authorization` header; `DiscordTokens.toString()` prints `DiscordTokens[live=***, shadow=***]`. `forShadow(false)` returns `live`, `forShadow(true)` returns `shadow`; a blank one throws `IllegalStateException("live_token_missing")` or `IllegalStateException("shadow_token_missing")`, so a shadow envelope never posts with the live token.

- [ ] **Step 1: Write the failing tests**

Create `JT/discord/DiscordClientTest.java`:

```java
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
    static WireMockExtension wm = WireMockExtension.newInstance().options(wireMockConfig().dynamicPort()).build();

    static final String CHANNEL = "1234567890123456789";          // above 2^53: must stay a string
    static final String PATH = "/channels/" + CHANNEL + "/messages";
    static final String NONCE = "0123456789abcdef012345678";
    static final byte[] PNG = Base64.getDecoder().decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==");

    final RateLimiter limiter = new RateLimiter(Clock.fixed(Instant.parse("2026-12-16T15:00:00Z"), ZoneOffset.UTC));

    DiscordClient client() {
        return new DiscordClient(RestClient.builder(), limiter, wm.baseUrl(), Duration.ofSeconds(1), Duration.ofMillis(300));
    }

    static Post post(String content, int flags, Attachment attachment, List<Map<String, Object>> components) {
        return new Post(Role.MIRROR, CHANNEL, content, List.of(Map.of("title", "AAPL long")), components, flags,
                attachment, NONCE, null);
    }

    @Test
    void jsonPostCarriesNonceEnforceNonceFlagsAndComponents() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1300000000000000001\"}")));
        var components = List.<Map<String, Object>>of(Map.of("type", 1, "components",
                List.of(Map.of("type", 2, "style", 2, "label", "Chart", "custom_id", "chart:p-AAPL"))));

        var response = client().send(post("hello", 4096, null, components), "live-token");

        assertThat(response).isEqualTo(new DiscordResponse.Ok("1300000000000000001"));
        wm.verify(postRequestedFor(urlEqualTo(PATH))
                .withHeader("Authorization", equalTo("Bot live-token"))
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
        client().send(post(null, 0, null, null), "t");
        wm.verify(postRequestedFor(urlEqualTo(PATH))
                .withRequestBody(notContaining("\"content\""))
                .withRequestBody(notContaining("\"components\""))
                .withRequestBody(matchingJsonPath("$.flags", equalTo("0"))));
    }

    @Test
    void anAttachmentGoesMultipartWithPayloadJsonAndTheFile() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"7\"}")));
        var attachment = new Attachment("AAPL_2w.png", Base64.getEncoder().encodeToString(PNG));

        assertThat(client().send(post("chart", 0, attachment, null), "t")).isEqualTo(new DiscordResponse.Ok("7"));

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
        assertThat(client().send(post("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.Ok("1300000000000000001"));
    }

    @Test
    void a2xxWithoutAnIdIsATransportError() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{}")));
        assertThat(client().send(post("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_bad_body"));
    }

    @Test
    void a429ReadsTheBodyRetryAfterBeforeTheHeader() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429).withHeader("Retry-After", "3")
                .withHeader("Content-Type", "application/json").withBody("{\"retry_after\":2.5,\"global\":false}")));
        assertThat(client().send(post("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofMillis(2500), false));
    }

    @Test
    void aGlobal429IsFlaggedAndAHeaderOnly429UsesTheHeader() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(429).withHeader("Retry-After", "4")
                .withHeader("X-RateLimit-Global", "true")));
        assertThat(client().send(post("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.RateLimited(Duration.ofSeconds(4), true));
    }

    @Test
    void serverAndClientErrorsMapToTheirRecords() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(503)));
        assertThat(client().send(post("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.ServerError(503));

        String longBody = "{\"code\":50035,\"message\":\"" + "x".repeat(600) + "\"}";
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(aResponse().withStatus(400).withBody(longBody)));
        var response = (DiscordResponse.ClientError) client().send(post("x", 0, null, null), "t");
        assertThat(response.status()).isEqualTo(400);
        assertThat(response.body()).hasSize(500).startsWith("{\"code\":50035");
    }

    @Test
    void aSlowResponseIsATimeoutAndARefusedConnectionIsIo() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1\"}").withFixedDelay(1500)));
        assertThat(client().send(post("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_timeout"));

        var refused = new DiscordClient(RestClient.builder(), limiter, "http://127.0.0.1:1",
                Duration.ofSeconds(1), Duration.ofMillis(300));
        assertThat(refused.send(post("x", 0, null, null), "t"))
                .isEqualTo(new DiscordResponse.TransportError("transport_io"));
    }

    @Test
    void anExhaustedBucketWaitsWithoutSendingAgain() {
        wm.stubFor(post(urlEqualTo(PATH)).willReturn(okJson("{\"id\":\"1\"}")
                .withHeader("X-RateLimit-Bucket", "abc")
                .withHeader("X-RateLimit-Remaining", "0")
                .withHeader("X-RateLimit-Reset-After", "5.0")));
        assertThat(client().send(post("x", 0, null, null), "t")).isEqualTo(new DiscordResponse.Ok("1"));

        var second = client().send(post("y", 0, null, null), "t");

        assertThat(second).isInstanceOf(DiscordResponse.RateLimited.class);
        assertThat(((DiscordResponse.RateLimited) second).retryAfter()).isPositive().isLessThanOrEqualTo(Duration.ofSeconds(5));
        wm.verify(1, postRequestedFor(urlEqualTo(PATH)));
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
```

Note: each `RateLimiter` above is fresh per test instance (JUnit 5 creates one instance per test method), so bucket state never leaks between tests. `anExhaustedBucketWaitsWithoutSendingAgain` relies on V276-27's rule that a bucket with `remaining` 0 waits until `resetAfter` has passed on its clock.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DiscordClientTest`
Expected: FAIL at compile: `cannot find symbol: class DiscordClient` (and `DiscordResponse`, `DiscordTokens`).

- [ ] **Step 3: Implement the three types**

- `J/discord/DiscordResponse.java`: the sealed interface and its five records (Interfaces), with `///` Markdown doc comments (JEP 467) on the interface and each record.
- `J/discord/DiscordTokens.java`: the record, `forShadow` and the masked `toString` (Decisions).
- `J/discord/DiscordClient.java`: the constants and both constructors (Interfaces); `send(Post, String)` as the Decisions describe, split into private helpers so each method stays under complexity 15: `payload(Post) -> Map<String, Object>` (package-private, an insertion-ordered map), `body(Post)` (JSON bytes or the `MultipartBodyBuilder` map), `map(int, HttpHeaders, byte[])`, `transportError(ResourceAccessException)`. Read the 2xx `id` with the mapper's tree model as text (`JsonNode` `asString()` in Jackson 3), so a numeric id keeps its digits. Every method returns a `DiscordResponse`; the only exception `send` lets through is an `IllegalArgumentException` from a malformed `pngBase64` (the schema already guarantees base64, so that is a bug, not a Discord outcome).

- [ ] **Step 4: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DiscordClientTest`
Expected: PASS, `Tests run: 12, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: `BUILD SUCCESS` (no method at complexity 15).

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordResponse.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordTokens.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/DiscordClient.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/discord/DiscordClientTest.java
git commit -m "feat(v276): Java DiscordClient with nonce, multipart and response mapping"
```

### Task V276-29: `Dispatcher`: posts in order, deadline per post, retries

**Model:** opus — the fencing rules live here: a post started past the deadline, or a full alert sent after its mirror failed, is a double or a silent alert on a live account.

First half of ledger row V276-29 (split at the 20 KB cap): the dispatcher. V276-29b adds `LogContext`, `ScopedValueConverter` and `logback-spring.xml`.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/Dispatcher.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/dispatch/DispatcherTest.java`

**Interfaces:**
- Consumes: V276-28 `DiscordClient.send(Post, String)`, `DiscordResponse` (five records), `DiscordTokens.forShadow(boolean)`; V276-25 `AlertEvent`, `Post`, `Role`, `EnvelopeCodec.decode`; V276-25b `PostedMessage`, `PostDigest.of(Post)`, `DeliveryResult` (header of this part); V276-27 `RateLimiter(Clock)` (only to construct the scripted client).
- Produces (ledger, final):
  - `public class Dispatcher` (not final: V276-31 subclasses it to crash after Discord's ack): `public Dispatcher(DiscordClient client, DiscordTokens tokens, Clock clock, RandomGenerator random)`, `public DeliveryResult dispatch(AlertEvent event)`. Package-private for tests: `interface Sleeper { void sleep(Duration d) throws InterruptedException; }` and `Dispatcher(DiscordClient, DiscordTokens, Clock, RandomGenerator, Sleeper)`; the public constructor passes `Thread::sleep`.
  - Constants: `MIN_WAIT = Duration.ofMillis(100)`, `BACKOFF_BASE = Duration.ofMillis(250)`, `BACKOFF_CAP = Duration.ofSeconds(4)`. Error and reason text comes from `DeliveryResult`'s literals.

**Decisions this task pins (Global Constraints, Result; spec § Fencing rules 1 and 3):**
- **One pass, posts in envelope order.** For each post: a non-null `alreadyPostedMessageId` lands without a request, as `PostedMessage(role, channelId, alreadyPostedMessageId, clock.instant(), PostDigest.of(post))` (the mirror skip). Otherwise the post is sent with `tokens.forShadow(event.shadow())`, and each `Ok(id)` lands as `PostedMessage(role, channelId, id, clock.instant() after send returned, PostDigest.of(post))`. The first post that fails ends the pass; no later post is tried, so a mirror that cannot post never leaves a full alert behind.
- **Deadline per post.** Before a post's first request: `!clock.instant().isBefore(event.deadline())` is a deadline failure. After a failed request the wait is computed first, and the post is retried only when `clock.instant().plus(wait).isBefore(event.deadline())`; otherwise that request's failure is final.
- **Waits.** `RateLimited(d, _)` waits `max(d, MIN_WAIT)`. `ServerError` and `TransportError` wait with equal jitter: for the post's `n`-th failure (1-based), `base = min(BACKOFF_BASE × 2^(n-1), BACKOFF_CAP)` in ms and `wait = max(base/2 + random.nextLong(base/2 + 1), MIN_WAIT)`. A `ClientError` is never retried. Every retry reuses the post's `nonce`, so a lost response returns the message Discord already created.
- **Error text** (the part 6 shared literals): `RateLimited(d, _)` → `discordError(429)` with `retryAfter = d`; `ServerError(s)` and `ClientError(s)` → `discordError(s)`; `TransportError(e)` → `e`; an interrupted sleep → the failed request's error, with the thread's interrupt flag set again.
- **Result** (`landed` = posts landed so far, in order):

| Final failure | `landed` empty | `landed` non-empty |
|---|---|---|
| none | — | `Delivered(landed)` |
| deadline before a post started | `Expired()` | `Partial(landed, REASON_DEADLINE)` |
| 429 / 5xx / transport whose retry would start past the deadline | `Retryable(error, retryAfter)` | `Partial(landed, error)` |
| `ClientError` (any 4xx but 429) | `Rejected(error, REASON_DISCORD_4XX)` | the same `Rejected` |
| `forShadow` threw (blank token) | `Rejected("shadow_token_missing"` or `"live_token_missing", "token_missing")`, before any request | — |

  `retryAfter` is null unless the final failure was a 429. A `Rejected` carries no posts (V276-25b): the bot then posts the row directly with the same nonces, so a mirror that had landed comes back from Discord as the existing message instead of a second one.
- **Logging.** One INFO line per envelope, `dispatched result=<kind> landed=<n>/<posts>`, and one WARN per failed request, `post role=<role> attempt=<n> response=<record>`; tokens never appear (V276-28's records hold none). `dispatch` itself binds nothing: V276-30's listener wraps it in `LogContext.run`, so the result publish logs carry the ids too.
- [ ] **Step 1: Write the failing tests**

Create `JT/dispatch/DispatcherTest.java`:

```java
package capital.bomeo.dispatcher.dispatch;

import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordResponse;
import capital.bomeo.dispatcher.discord.DiscordResponse.*;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.discord.RateLimiter;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.envelope.Role;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.result.DeliveryResult.*;
import capital.bomeo.dispatcher.result.PostDigest;
import capital.bomeo.dispatcher.result.PostedMessage;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.*;
import java.util.*;
import java.util.function.Consumer;
import java.util.random.RandomGenerator;
import org.junit.jupiter.api.Test;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-29: one envelope -> one DeliveryResult (spec § Fencing rules 1 and 3; Global Constraints, Result).
class DispatcherTest {

    static final Instant NOW = Instant.parse("2026-12-16T15:00:05Z");
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final RandomGenerator ZERO = () -> 0L;

    static final class MutableClock extends Clock {
        Instant now = NOW;
        public Instant instant() { return now; }
        public ZoneId getZone() { return ZoneOffset.UTC; }
        public Clock withZone(ZoneId zone) { return this; }
    }

    record Call(Role role, String nonce, String token, Instant at) {}

    /// A DiscordClient that answers from a script; each answer may take time on the clock.
    static final class Scripted extends DiscordClient {
        final MutableClock clock;
        final Deque<Object[]> script = new ArrayDeque<>();
        final List<Call> calls = new ArrayList<>();
        Scripted(MutableClock clock) {
            super(RestClient.builder(), new RateLimiter(clock), "http://unused.invalid");
            this.clock = clock;
        }
        Scripted then(DiscordResponse response) { return then(response, Duration.ZERO); }
        Scripted then(DiscordResponse response, Duration takes) { script.add(new Object[] {response, takes}); return this; }
        @Override public DiscordResponse send(Post post, String token) {
            calls.add(new Call(post.role(), post.nonce(), token, clock.now));
            Object[] next = Objects.requireNonNull(script.poll(), "unscripted send");
            clock.now = clock.now.plus((Duration) next[1]);
            return (DiscordResponse) next[0];
        }
    }

    final MutableClock clock = new MutableClock();
    final Scripted discord = new Scripted(clock);
    final List<Duration> waits = new ArrayList<>();

    Dispatcher dispatcher(DiscordTokens tokens, RandomGenerator random) {
        return new Dispatcher(discord, tokens, clock, random, d -> { waits.add(d); clock.now = clock.now.plus(d); });
    }

    DeliveryResult dispatch(AlertEvent event) { return dispatcher(new DiscordTokens("live", "shadow"), ZERO).dispatch(event); }

    /// The committed fixture, re-timed to NOW and edited, decoded through the real codec.
    static AlertEvent event(String fixture, Duration deadlineIn, Consumer<ObjectNode> edit) throws Exception {
        Path file = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", fixture + ".json");
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(file));
        node.put("handed_off_at", NOW.toString());
        node.put("deadline", NOW.plus(deadlineIn).toString());
        edit.accept(node);
        return EnvelopeCodec.decode(JSON.writeValueAsBytes(node));
    }

    static AlertEvent twoPosts(Duration deadlineIn) throws Exception { return event("alert-single", deadlineIn, n -> {}); }

    PostedMessage landed(Post post, String id, Instant at) {
        return new PostedMessage(post.role(), post.channelId(), id, at, PostDigest.of(post));
    }

    @Test
    void deliversEveryPostInOrderWithItsNonceAndDigest() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new Ok("501"), Duration.ofMillis(300)).then(new Ok("502"), Duration.ofMillis(400));

        DeliveryResult result = dispatch(event);

        Post mirror = event.posts().getFirst(), full = event.posts().getLast();
        assertThat(result).isEqualTo(new Delivered(List.of(
                landed(mirror, "501", NOW.plusMillis(300)), landed(full, "502", NOW.plusMillis(700)))));
        assertThat(discord.calls).extracting(Call::role).containsExactly(Role.MIRROR, Role.FULL);
        assertThat(discord.calls).extracting(Call::nonce).containsExactly(mirror.nonce(), full.nonce());
        assertThat(discord.calls).extracting(Call::token).containsOnly("live");
    }

    @Test
    void aShadowEnvelopeUsesTheShadowToken() throws Exception {
        discord.then(new Ok("1")).then(new Ok("2"));
        dispatch(event("alert-single", Duration.ofSeconds(20), n -> n.put("shadow", true)));
        assertThat(discord.calls).extracting(Call::token).containsOnly("shadow");
    }

    @Test
    void aMissingShadowTokenIsRejectedBeforeAnyRequest() throws Exception {
        AlertEvent event = event("alert-single", Duration.ofSeconds(20), n -> n.put("shadow", true));
        DeliveryResult result = dispatcher(new DiscordTokens("live", ""), ZERO).dispatch(event);
        assertThat(result).isEqualTo(new Rejected("shadow_token_missing", "token_missing"));
        assertThat(discord.calls).isEmpty();
    }

    @Test
    void aPassedDeadlineExpiresWithoutARequest() throws Exception {
        assertThat(dispatch(twoPosts(Duration.ofSeconds(-1)))).isEqualTo(new Expired());
        assertThat(discord.calls).isEmpty();
    }

    @Test
    void theDeadlineIsCheckedBeforeEveryPost() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new Ok("501"), Duration.ofSeconds(21));
        assertThat(dispatch(event)).isEqualTo(new Partial(
                List.of(landed(event.posts().getFirst(), "501", NOW.plusSeconds(21))), "deadline_passed"));
        assertThat(discord.calls).hasSize(1);
    }

    @Test
    void a429IsRetriedInPlaceAfterRetryAfterWithTheSameNonce() throws Exception {
        discord.then(new RateLimited(Duration.ofMillis(2500), false)).then(new Ok("501")).then(new Ok("502"));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(20)))).isInstanceOf(Delivered.class);
        assertThat(waits).containsExactly(Duration.ofMillis(2500));
        assertThat(discord.calls.get(0).nonce()).isEqualTo(discord.calls.get(1).nonce());
    }

    @Test
    void a429WhoseRetryWouldPassTheDeadlineIsRetryable() throws Exception {
        discord.then(new RateLimited(Duration.ofMillis(2500), false));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(2)))).isEqualTo(new Retryable("discord_429", Duration.ofMillis(2500)));
        assertThat(waits).isEmpty();
    }

    @Test
    void aZeroRetryAfterStillWaitsTheMinimum() throws Exception {
        discord.then(new RateLimited(Duration.ZERO, true)).then(new Ok("1")).then(new Ok("2"));
        dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(waits).containsExactly(Dispatcher.MIN_WAIT);
    }

    @Test
    void serverErrorsBackOffWithEqualJitterUntilTheDeadline() throws Exception {
        for (int i = 0; i < 4; i++) discord.then(new ServerError(503));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(1)))).isEqualTo(new Retryable("discord_503", null));
        assertThat(waits).containsExactly(Duration.ofMillis(125), Duration.ofMillis(250), Duration.ofMillis(500));
        assertThat(discord.calls).extracting(Call::role).containsOnly(Role.MIRROR);   // the full alert never goes alone
    }

    @Test
    void jitterStaysBetweenHalfAndTheWholeBase() throws Exception {
        discord.then(new ServerError(502)).then(new Ok("1")).then(new Ok("2"));
        dispatcher(new DiscordTokens("live", "shadow"), new SplittableRandom(7)).dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(waits.getFirst()).isBetween(Duration.ofMillis(125), Duration.ofMillis(250));
    }

    @Test
    void aLostResponseIsRetriedWithTheSameNonceAndReturnsTheSameMessage() throws Exception {
        discord.then(new TransportError("transport_timeout"), Duration.ofSeconds(10)).then(new Ok("777")).then(new Ok("778"));
        DeliveryResult result = dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(result.posts()).extracting(PostedMessage::messageId).containsExactly("777", "778");
        assertThat(discord.calls.get(0).nonce()).isEqualTo(discord.calls.get(1).nonce());
    }

    @Test
    void aMirrorThenA503UntilTheDeadlineIsPartial() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(1));
        discord.then(new Ok("501"));
        for (int i = 0; i < 4; i++) discord.then(new ServerError(503));
        assertThat(dispatch(event)).isEqualTo(new Partial(
                List.of(landed(event.posts().getFirst(), "501", NOW)), "discord_503"));
    }

    @Test
    void aClientErrorIsRejectedAndStops() throws Exception {
        discord.then(new Ok("501")).then(new ClientError(400, "{\"code\":50035}"));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(20)))).isEqualTo(new Rejected("discord_400", "discord_4xx"));
        assertThat(discord.calls).hasSize(2);
        assertThat(waits).isEmpty();
    }

    @Test
    void anAlreadyPostedMirrorIsEchoedWithoutARequest() throws Exception {
        AlertEvent event = event("alert-single", Duration.ofSeconds(20),
                n -> ((ObjectNode) n.get("posts").get(0)).put("already_posted_message_id", "1300000000000000001"));
        discord.then(new Ok("502"));
        DeliveryResult result = dispatch(event);
        assertThat(result.posts()).extracting(PostedMessage::messageId).containsExactly("1300000000000000001", "502");
        assertThat(discord.calls).extracting(Call::role).containsExactly(Role.FULL);
    }

    @Test
    void anInterruptedWaitEndsAsTheFailureItWasWaitingOn() throws Exception {
        discord.then(new ServerError(503));
        Dispatcher d = new Dispatcher(discord, new DiscordTokens("live", "shadow"), clock, ZERO,
                w -> { throw new InterruptedException(); });
        assertThat(d.dispatch(twoPosts(Duration.ofSeconds(20)))).isEqualTo(new Retryable("discord_503", null));
        assertThat(Thread.interrupted()).isTrue();                     // restored, and cleared for the next test
    }
}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DispatcherTest`
Expected: FAIL at compile: `cannot find symbol: class Dispatcher`.

- [ ] **Step 3: Implement `J/dispatch/Dispatcher.java`**

 `dispatch` resolves the token (catching the `IllegalStateException`), then loops over `event.posts()`. Keep each method under complexity 15 with private helpers and a private sealed step type, for example `sealed interface Step permits Landed, Failed` with `record Landed(PostedMessage message)` and `record Failed(Failure failure)`, and `sealed interface Failure permits Deadline, Transient, Refused` with `record Transient(String error, Double retryAfterS)` and `record Refused(String error)`. `sendOne(event, post, token) -> Step` owns the deadline and retry loop. `waitFor(DiscordResponse, int failures) -> Duration` and `errorOf(DiscordResponse) -> String` are exhaustive pattern-matching `switch`es over the sealed `DiscordResponse` (JEP 441/440; `_` for components a branch ignores, JEP 456). `result(List<PostedMessage> landed, Failure f) -> DeliveryResult` is the table. Public types carry `///` doc comments.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DispatcherTest`
Expected: PASS, `Tests run: 15, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/Dispatcher.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/dispatch/DispatcherTest.java
git commit -m "feat(v276): Java Dispatcher with per-post deadline and retries"
```

### Task V276-29b: Scoped log context: `LogContext`, the Logback converter, `logback-spring.xml`

**Model:** sonnet — two small classes and one config file; the scoping rule is pinned by tests.

Second half of ledger row V276-29 (split at the 20 KB cap). V276-30 consumes `LogContext.run`.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/LogContext.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/ScopedValueConverter.java`
- Create: `services/alert-dispatcher/app/src/main/resources/logback-spring.xml`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/dispatch/LogContextTest.java`

**Interfaces:**
- Consumes: V276-25 `AlertEvent` (`eventId()`, `planId()`), `EnvelopeCodec.decode`; V276-21 fixtures `alert-single`, `market_shock-single`.
- Produces (ledger, final):
  - `public final class LogContext`: `public static final ScopedValue<String> EVENT_ID`, `PLAN_ID`; `public static <T> T run(AlertEvent event, Callable<T> body) throws Exception` (binds both around `body`; a null `planId` binds `"-"`).
  - `public class ScopedValueConverter extends ClassicConverter`: conversion word `sv`, option `event_id` or `plan_id`, prints the bound value or `-`.

**Decisions this task pins (spec § Java side, feature map row "Scoped values (506, final)"):**
- `LogContext.run` is `ScopedValue.where(EVENT_ID, event.eventId()).where(PLAN_ID, planOrDash).call(body::call)`. Nothing is ever `put` or `remove`d: the binding ends with the call, by construction.
- The converter resolves its option once in `start()` and reads `orElse("-")` of that scoped value in `convert`; an unknown or missing option prints `-`.
- **Logging stays synchronous on the bound thread.** `logback-spring.xml` has no `AsyncAppender`, because an async appender formats on another thread, where nothing is bound. A Kafka client callback that logs must call `LogContext.run` again, because a binding does not cross threads; no callback in this service logs today.
- **`logback-spring.xml`:** `<include resource="org/springframework/boot/logging/logback/defaults.xml"/>`, `<conversionRule conversionWord="sv" class="capital.bomeo.dispatcher.dispatch.ScopedValueConverter"/>`, one `ConsoleAppender` named `CONSOLE` with pattern `%d{yyyy-MM-dd'T'HH:mm:ss.SSSXXX,UTC} %-5level [%thread] %logger{36} event=%sv{event_id} plan=%sv{plan_id} - %msg%n`, and root level `INFO` on `CONSOLE`.

- [ ] **Step 1: Write the failing tests**

Create `JT/dispatch/LogContextTest.java`:

```java
package capital.bomeo.dispatcher.dispatch;

import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import ch.qos.logback.classic.spi.LoggingEvent;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.Test;

/// v276 V276-29b: event_id / plan_id as scoped values (JEP 506) in every log line.
class LogContextTest {

    static AlertEvent fixture(String name) throws Exception {
        Path file = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", name + ".json");
        return EnvelopeCodec.decode(Files.readAllBytes(file));
    }

    static ScopedValueConverter converter(String option) {
        var converter = new ScopedValueConverter();
        if (option != null) converter.setOptionList(List.of(option));
        converter.start();
        return converter;
    }

    @Test
    void bothIdsAreBoundOnlyInsideTheScope() throws Exception {
        AlertEvent event = fixture("alert-single");
        var eventId = converter("event_id");
        var planId = converter("plan_id");

        String inside = LogContext.run(event,
                () -> eventId.convert(new LoggingEvent()) + "|" + planId.convert(new LoggingEvent()));

        assertThat(inside).isEqualTo(event.eventId() + "|" + event.planId());
        assertThat(LogContext.EVENT_ID.isBound()).isFalse();
        assertThat(LogContext.PLAN_ID.isBound()).isFalse();
        assertThat(eventId.convert(new LoggingEvent())).isEqualTo("-");
    }

    @Test
    void aStatusNoticeWithoutAPlanBindsADash() throws Exception {
        AlertEvent status = fixture("market_shock-single");
        assertThat(status.planId()).isNull();
        assertThat(LogContext.run(status, () -> converter("plan_id").convert(new LoggingEvent()))).isEqualTo("-");
    }

    @Test
    void anUnknownOrMissingOptionPrintsADash() throws Exception {
        AlertEvent event = fixture("alert-single");
        assertThat(LogContext.run(event, () -> converter("ticker").convert(new LoggingEvent()))).isEqualTo("-");
        assertThat(LogContext.run(event, () -> converter(null).convert(new LoggingEvent()))).isEqualTo("-");
    }

    @Test
    void theBindingEndsEvenWhenTheBodyThrows() throws Exception {
        AlertEvent event = fixture("alert-single");
        try {
            LogContext.run(event, () -> { throw new IllegalStateException("boom"); });
        } catch (IllegalStateException expected) {
            // the body's own exception comes through unchanged
        }
        assertThat(LogContext.EVENT_ID.isBound()).isFalse();
    }

    @Test
    void aBindingDoesNotCrossIntoAnotherThread() throws Exception {
        AlertEvent event = fixture("alert-single");
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            String seen = LogContext.run(event, () -> pool.submit(() -> LogContext.EVENT_ID.orElse("-")).get());
            assertThat(seen).isEqualTo("-");
        }
    }

    @Test
    void theShippedConfigUsesTheConverterAndNoAsyncAppender() throws Exception {
        String xml = new String(Objects.requireNonNull(
                getClass().getResourceAsStream("/logback-spring.xml")).readAllBytes(), StandardCharsets.UTF_8);
        assertThat(xml).contains("conversionWord=\"sv\"",
                        "class=\"capital.bomeo.dispatcher.dispatch.ScopedValueConverter\"",
                        "%sv{event_id}", "%sv{plan_id}")
                .doesNotContain("AsyncAppender");
    }
}
```

The converter is called directly, on the thread that holds the binding, which is exactly where the synchronous `ConsoleAppender` calls it in production; the config test pins that no async appender moves formatting elsewhere.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=LogContextTest`
Expected: FAIL at compile: `cannot find symbol: class LogContext` (and `ScopedValueConverter`).

- [ ] **Step 3: Implement the three files**

`J/dispatch/LogContext.java` and `J/dispatch/ScopedValueConverter.java` as the Decisions describe, with `///` doc comments; `SVC/app/src/main/resources/logback-spring.xml` with the Decisions' content. Spring Boot picks `logback-spring.xml` up from the classpath with no property.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=LogContextTest`
Expected: PASS, `Tests run: 6, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/LogContext.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/dispatch/ScopedValueConverter.java services/alert-dispatcher/app/src/main/resources/logback-spring.xml services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/dispatch/LogContextTest.java
git commit -m "feat(v276): scoped-value log context for event_id and plan_id"
```

### Task V276-30: Transactional listener: verify, dispatch, result and offset in one transaction

**Model:** opus — exactly-once hand-back: a result committed without its offset, or an offset without its result, is a lost or doubled alert.

First half of ledger row V276-30 (split at the 20 KB cap): the beans, the client budgets, the listener and its happy and refusal paths. V276-30b adds `DeadLetterConfig`, the dead-letter publishing and the after-rollback processor.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/KafkaConfig.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/AlertListener.java`
- Modify: `services/alert-dispatcher/app/src/main/resources/application.yml` (add `spring.kafka` and `dispatcher`; keep V276-24's keys)
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/AlertListenerIT.java`

**Interfaces:**
- Consumes: V276-29 `Dispatcher`, V276-29b `LogContext.run`; V276-28 `DiscordClient` (5-argument constructor), `DiscordTokens`; V276-27 `RateLimiter`; V276-26 `EnvelopeVerifier`; V276-25 `EnvelopeCodec.decode`, `InvalidEnvelopeException`; V276-25b `ResultCodec.encode`, `DeliveryResult.Rejected`; V276-21 fixtures `alert-event/alert-single.json`, `delivery-result/delivered.json`.
- Produces (ledger, final):
  - `KafkaConfig` constants `TOPIC_ALERTS = "alerts.v1"`, `TOPIC_RESULTS = "delivery-results.v1"`, `TOPIC_DLQ = "alerts.v1.dlq"`, `GROUP_ID = "alert-dispatcher"`, `SIG_HEADER = "x-sig"`; beans `dispatcherClock` (`Clock.systemUTC()`), `rateLimiter`, `discordTokens`, `discordClient`, `dispatcher`, `envelopeVerifier`, `kafkaTransactionManager` (`KafkaTransactionManager<String, byte[]>`), `alertListenerContainerFactory` (`ConcurrentKafkaListenerContainerFactory<String, byte[]>`).
  - `@Component AlertListener` with `@KafkaListener(id = "alert-dispatcher", topics = KafkaConfig.TOPIC_ALERTS, groupId = KafkaConfig.GROUP_ID, containerFactory = "alertListenerContainerFactory", concurrency = "3")` on `public void onAlert(ConsumerRecord<String, byte[]> record) throws Exception`; a nested `public static final class RejectedByDiscordException extends RuntimeException` (V276-30b dead-letters with it).
  - Property keys (V276-35 and V276-39 read them): `dispatcher.discord.base-url` (default `https://discord.com/api/v10`), `dispatcher.discord.token` (`${DISCORD_TOKEN:}`), `dispatcher.discord.shadow-token` (`${ALERT_SHADOW_DISCORD_TOKEN:}`), `dispatcher.discord.connect-timeout` (`3s`), `dispatcher.discord.read-timeout` (`10s`), `dispatcher.signing.secret` (`${ALERT_SIGNING_SECRET:}`), `dispatcher.signing.previous-secret` (`${ALERT_SIGNING_SECRET_PREVIOUS:}`).

**Decisions this task pins (spec § Java side `kafka/`; Global Constraints, Java client budgets):**
- **`application.yml` additions**, verbatim values:

```yaml
spring:
  kafka:
    bootstrap-servers: ${KAFKA_BOOTSTRAP:kafka:9092}
    consumer:
      group-id: alert-dispatcher
      auto-offset-reset: earliest
      enable-auto-commit: false
      isolation-level: read-committed
      key-deserializer: org.apache.kafka.common.serialization.StringDeserializer
      value-deserializer: org.apache.kafka.common.serialization.ByteArrayDeserializer
      properties:
        fetch.max.bytes: 4194304
        max.partition.fetch.bytes: 2621440
    producer:
      key-serializer: org.apache.kafka.common.serialization.StringSerializer
      value-serializer: org.apache.kafka.common.serialization.ByteArraySerializer
      acks: all
      buffer-memory: 4194304
      transaction-id-prefix: alert-dispatcher-tx-
      properties:
        enable.idempotence: true
        max.request.size: 2097152
    listener:
      concurrency: 3
dispatcher:
  discord:
    base-url: https://discord.com/api/v10
    token: ${DISCORD_TOKEN:}
    shadow-token: ${ALERT_SHADOW_DISCORD_TOKEN:}
    connect-timeout: 3s
    read-timeout: 10s
  signing:
    secret: ${ALERT_SIGNING_SECRET:}
    previous-secret: ${ALERT_SIGNING_SECRET_PREVIOUS:}
```

  `max.request.size` 2 MiB lets V276-30b re-publish the largest alert to the DLQ. V276-24's `spring.threads.virtual.enabled: true` puts the listener containers on virtual threads.
- **Transactions.** `kafkaTransactionManager` wraps Boot's transactional `ProducerFactory`; the container factory is configured through Boot's `ConcurrentKafkaListenerContainerFactoryConfigurer` and then gets `getContainerProperties().setKafkaAwareTransactionManager(kafkaTransactionManager)`. The container starts a transaction per record; the listener's `KafkaTemplate.send` of the result joins it; the container sends the consumed offset to the same transaction (`sendOffsetsToTransaction`) and commits both. A crash or exception before the commit aborts both: a `read_committed` reader never sees a result without its offset, and the record is consumed again (deadline and nonces absorb the replay; V276-31).
- **`onAlert` flow**, in this order (each step a private helper so `onAlert` stays far under complexity 15):
  1. `sig` = the last `x-sig` header as UTF-8, or null.
  2. `event` = `EnvelopeCodec.decode(record.value())`, or null when it throws `InvalidEnvelopeException` (kept for step 4).
  3. If `!verifier.verify(record.value(), sig)`: WARN `cause=bad_signature partition=<p> offset=<o>`; when `event` is not null, publish `Rejected(null, InvalidEnvelopeException.REASON_SIGNATURE)` for it; return. Nothing is posted: an unsigned or tampered record never reaches Discord.
  4. If `event` is null: WARN `cause=<reason()> partition=<p> offset=<o>` and return. No result can be built without an `event_id`; the row's lease returns it to Python at `lease_until`, which posts it directly with the nonces.
  5. `result = LogContext.run(event, () -> dispatcher.dispatch(event))`, then, inside a second `LogContext.run`, publish it.
- **Publish** = `template.send(new ProducerRecord<>(TOPIC_RESULTS, event.eventId(), ResultCodec.encode(event, result, clock.instant())))`, inside the listener's transaction (no `.get()`: a send failure surfaces at commit and aborts the whole record). The key is `event_id` (Global Constraints, Keys).
- **No `catch (Exception)` around the dispatch:** an unexpected exception aborts the transaction (V276-30b bounds the retries).

- [ ] **Step 1: Write the failing integration test**

Create `JT/kafka/AlertListenerIT.java`:

```java
package capital.bomeo.dispatcher.kafka;

import static com.github.tomakehurst.wiremock.client.WireMock.*;
import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static com.github.tomakehurst.wiremock.stubbing.Scenario.STARTED;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import com.github.tomakehurst.wiremock.WireMockServer;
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
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.*;
import org.apache.kafka.common.TopicPartition;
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

    static final String KAFKA_IMAGE = "apache/kafka:4.1.1";       // same tag as docker-compose.yml's kafka service
    static final KafkaContainer KAFKA = new KafkaContainer(DockerImageName.parse(KAFKA_IMAGE));
    static final WireMockServer DISCORD = new WireMockServer(wireMockConfig().dynamicPort());
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final String SECRET = "it-secret", PREVIOUS = "it-previous";
    static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static {
        KAFKA.start();
        DISCORD.start();
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(
                    new NewTopic("alerts.v1", 3, (short) 1), new NewTopic("delivery-results.v1", 3, (short) 1),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1), new NewTopic("plan-events.v1", 3, (short) 1),
                    new NewTopic("plan-state.v1", 3, (short) 1).configs(Map.of("cleanup.policy", "compact")),
                    new NewTopic("delivery-stats.v1", 1, (short) 1))).all().get();
        } catch (Exception e) {
            throw new IllegalStateException(e);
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
        try (var producer = new KafkaProducer<>(Map.<String, Object>of("bootstrap.servers", KAFKA.getBootstrapServers()),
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

        assertThat(awaitResult(eventId).get("shadow").asBoolean()).isTrue();
        assertThat(DISCORD.findAll(postRequestedFor(anyUrl())))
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
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: FAIL: no listener exists, so every `awaitResult` throws `AssertionError: no committed result for it-…`.

- [ ] **Step 3: Implement `KafkaConfig`, `AlertListener` and the `application.yml` keys**

- `application.yml`: add the Decisions' block under V276-24's keys (merge `spring:`; do not repeat the key).
- `J/kafka/KafkaConfig.java` (`@Configuration`): the constants and beans of Produces. `discordClient` binds `dispatcher.discord.base-url`, `connect-timeout` and `read-timeout` (as `Duration`) into V276-28's 5-argument constructor with Boot's `RestClient.Builder`. `dispatcher` uses `RandomGenerator.getDefault()`. `envelopeVerifier` binds the two signing properties. `kafkaTransactionManager(ProducerFactory<String, byte[]>)`; `alertListenerContainerFactory(ConcurrentKafkaListenerContainerFactoryConfigurer, ConsumerFactory<Object, Object>, KafkaTransactionManager<String, byte[]>)` as the Decisions describe. `///` doc comments.
- `J/kafka/AlertListener.java` (`@Component`, constructor-injected `Dispatcher`, `EnvelopeVerifier`, `KafkaTemplate<String, byte[]>`, `Clock`): `onAlert` with the Decisions' five steps and helpers `signature(ConsumerRecord) -> String`, `decodeOrNull(byte[]) -> AlertEvent`, `publish(AlertEvent, DeliveryResult)`. `RejectedByDiscordException(String error, String reason)` with message `error + " " + reason`; this task declares it, V276-30b throws it.

- [ ] **Step 4: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: PASS, `Tests run: 4, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/KafkaConfig.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/AlertListener.java services/alert-dispatcher/app/src/main/resources/application.yml services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/AlertListenerIT.java
git commit -m "feat(v276): transactional alerts.v1 listener with signed envelopes and results"
```

### Task V276-30b: Dead letters: `DeadLetterConfig`, DLQ writes in the transaction, after-rollback bound

**Model:** opus — what the dispatcher refuses must land in the DLQ in the same transaction as its offset, or a poison record blocks a partition or vanishes.

Second half of ledger row V276-30 (split at the 20 KB cap).

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/DeadLetterConfig.java`
- Modify: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/AlertListener.java` (dead-letter calls in steps 3–5)
- Modify: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/KafkaConfig.java` (after-rollback processor on `alertListenerContainerFactory`)
- Modify: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/AlertListenerIT.java` (append)

**Interfaces:**
- Consumes: V276-30 `KafkaConfig.TOPIC_DLQ`, `AlertListener` and its helpers, `AlertListener.RejectedByDiscordException`, the IT's `envelope`, `sign`, `publish`, `awaitResult`, `DISCORD`, `KAFKA`, `SECRET`, `JSON`; V276-25 `InvalidEnvelopeException`.
- Produces (ledger, final): bean `deadLetterRecoverer` (`DeadLetterPublishingRecoverer`); `DeadLetterConfig.EXCEPTION_CLASS_HEADER = "x-exception-class"`, `EXCEPTION_MESSAGE_HEADER = "x-exception-message"`, `MESSAGE_LIMIT = 500`. A DLQ record keeps the source key, value and every original header (including `x-sig`), plus those two headers. V276-37's `ReplayDlq` reads exactly this shape.

**Decisions this task pins (spec § Java side `kafka/`; Global Constraints, Result `rejected`):**
- **Destination.** `new DeadLetterPublishingRecoverer(kafkaTemplate, (record, ex) -> new TopicPartition(KafkaConfig.TOPIC_DLQ, -1))`. Partition `-1` lets the producer pick, because `alerts.v1.dlq` has one partition while `alerts.v1` has three; the default resolver would aim at the source partition number, which does not exist for partitions 1 and 2.
- **Headers.** `addHeadersFunction` adds `x-exception-class` (the fully qualified class of the cause, unwrapping a `ListenerExecutionFailedException`) and `x-exception-message` (its message cut to 500 chars; `""` when null). The recoverer's own `kafka_dlt-*` headers stay; nothing removes the originals.
- **What is dead-lettered, and with what:**

| Case | Exception | Result published |
|---|---|---|
| signature fails (step 3) | `new InvalidEnvelopeException(InvalidEnvelopeException.REASON_SIGNATURE, "x-sig does not verify")` | `rejected`, reason `bad_signature`, when the value decodes |
| value does not decode (step 4) | the decoder's `InvalidEnvelopeException` (`invalid_json` or `invalid_schema`) | none |
| dispatch returned `Rejected` (step 5) | `new RejectedByDiscordException(r.error(), r.reason())` | that `rejected` result |
| processing threw 3 times | the cause, via the after-rollback processor | none |

  Every `rejected` result therefore has its DLQ record. A case with no result relies on the row's lease returning it to Python at `lease_until`.
- **One transaction.** Steps 3–5 call `deadLetterRecoverer.accept(record, exception)` on the listener thread. The recoverer's `KafkaTemplate` is the transactional one, and inside the listener it is `inTransaction()`, so the DLQ record, the result and the consumed offset commit or abort together.
- **After-rollback bound.** `alertListenerContainerFactory` gets `setAfterRollbackProcessor(new DefaultAfterRollbackProcessor<>(deadLetterRecoverer, new FixedBackOff(1000L, 2L), kafkaTemplate, true))`: a record that throws is re-seeked and retried twice, 1 s apart, then dead-lettered with its offset committed (`commitRecovered`), so a bug never blocks a partition. V276-31's crash test relies on the first retry.

- [ ] **Step 1: Write the failing tests**

Append to `JT/kafka/AlertListenerIT.java` (new imports: `org.apache.kafka.clients.consumer.ConsumerRecord`, `org.apache.kafka.common.header.Header`, `capital.bomeo.dispatcher.envelope.InvalidEnvelopeException`):

```java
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
```

The schema test uses `plan_id` as the record key so each test reads only its own dead letters; `plan_id` is a free string in the schema.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: the four new tests FAIL with `Expecting actual not to be empty` / `Expected size: 1 but was: 0` from `deadLetters`; the four V276-30 tests still PASS.

- [ ] **Step 3: Implement**

- `J/kafka/DeadLetterConfig.java` (`@Configuration`): the constants and the `deadLetterRecoverer(KafkaTemplate<String, byte[]>)` bean as the Decisions describe, with a private static `headers(ConsumerRecord<?, ?>, Exception) -> Headers` helper and a `///` doc comment that names the DLQ record shape (Produces).
- `AlertListener`: inject `DeadLetterPublishingRecoverer`; add a private `deadLetter(ConsumerRecord<String, byte[]>, Exception)` that logs WARN `dead_letter cause=<class simple name> partition=<p> offset=<o>` and calls `accept`; call it in steps 3, 4 and 5 per the table. In step 5 the check is a type pattern, `if (result instanceof DeliveryResult.Rejected(var error, var reason))` (record pattern, JEP 440), and it runs inside the same `LogContext.run` as the publish.
- `KafkaConfig.alertListenerContainerFactory`: take `DeadLetterPublishingRecoverer` and `KafkaTemplate<String, byte[]>` as extra parameters and set the after-rollback processor.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=AlertListenerIT`
Expected: PASS, `Tests run: 8, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app pmd:check`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/DeadLetterConfig.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/AlertListener.java services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/kafka/KafkaConfig.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/AlertListenerIT.java
git commit -m "feat(v276): dead-letter refused envelopes in the listener transaction"
```

