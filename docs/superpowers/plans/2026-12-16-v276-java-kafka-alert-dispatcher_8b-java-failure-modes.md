# v276 — Java 25 + Kafka alert dispatcher, part 8b: failure-mode integration tests

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.
**Part 8:** [2026-12-16-v276-java-kafka-alert-dispatcher_8-java-dispatch.md](2026-12-16-v276-java-kafka-alert-dispatcher_8-java-dispatch.md) — its header lists the part 7 contracts (and the `DeliveryResult` components) these tests rely on.

Tasks V276-31 and V276-31b (ledger row V276-31, split at the 20 KB cap; this file exists only because part 8 would pass 1500 lines with them). They add no production code: they drive the whole service, `alerts.v1` in and `delivery-results.v1` / `alerts.v1.dlq` out, against a Testcontainers broker and a WireMock Discord, through every row of the spec's error-handling table that Java owns.

Abbreviations: `J` = `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher`. Verification: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=<Class>` (Docker Desktop running).

# Phase 8b — Failure modes end to end

### Task V276-31: Failure-mode integration tests: shared base, ordering, 429, 5xx, expiry

**Model:** sonnet — tests only, over a broker and a fake Discord; every expected outcome is already pinned by V276-29 and V276-30.

First half of ledger row V276-31 (split at the 20 KB cap): the shared base and four failure modes. V276-31b appends the partial, lost-response, crash and tampered-value tests.

**Files:**
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/support/KafkaWireMockBase.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/DispatchFailureModesIT.java`

**Interfaces:**
- Consumes: V276-30/30b the whole listener (`alerts.v1` → `delivery-results.v1`, DLQ), beans `discordClient`, `discordTokens`, `dispatcherClock`; V276-29 `Dispatcher` (public 4-argument constructor, overridable `dispatch`); V276-26 `EnvelopeVerifier.topicKey`; V276-21 fixtures `alert-event/alert-single.json` (mirror + full) and `alert-event/trade_closed-single.json` (one `single` post).
- Produces (ledger, final): `public abstract class KafkaWireMockBase` (`@SpringBootTest`): one Kafka container (`KAFKA_IMAGE = "apache/kafka:4.1.1"`) and one `WireMockServer` started once per JVM, the six topics created once (`TOPICS`), `SECRET = "it-secret"`, `dispatcher.discord.read-timeout` 1 s, a `@BeforeEach` that resets WireMock and waits until the `alert-dispatcher` listener holds all three `alerts.v1` partitions (so a short deadline never runs out during a rebalance), and the helpers `uniqueId(String prefix)`, `envelope(String fixture, String eventId, String key, Duration deadlineIn, Consumer<ObjectNode> edit) -> byte[]`, `sign(byte[], String) -> String`, `publish(String key, byte[] value)` (signed with `SECRET`), `publish(String key, byte[] value, String sig)`, `awaitResult(String eventId) -> JsonNode`, `resultsFor(String eventId, Duration window) -> List<JsonNode>`, `deadLetters(String key) -> List<ConsumerRecord<String, byte[]>>`, `discordRequests() -> List<LoggedRequest>` (arrival order), `payload(LoggedRequest) -> JsonNode` (the JSON body, or the `payload_json` part of a multipart one). Part 9's `InteractiveQueriesIT` and V276-37's `ReplayDlqShadowIT` may extend it.

**Decisions this task pins (spec § Testing, Java Testcontainers list; § Error handling summary):**
- `envelope` starts from the named fixture and sets `event_id`, `plan_id` = `key` (so each test's records share one partition and its dead letters are filterable), `handed_off_at` = now, `deadline` = now + `deadlineIn`. Every test uses fresh ids from `uniqueId`, so tests sharing the broker never read each other's records.
- Discord's nonce de-duplication is simulated by WireMock returning the same `id` for a repeated request; the test then proves the repeat carried the same `nonce`.
- The spec's "5xx retry then `expired`" is pinned in Global Constraints' terms: a 5xx whose retry would start past the deadline is `retryable`; an envelope whose deadline has already passed is `expired`. Both are tested.

- [ ] **Step 1: Write the base class**

Create `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/support/KafkaWireMockBase.java`:

```java
package capital.bomeo.dispatcher.support;

import static com.github.tomakehurst.wiremock.core.WireMockConfiguration.wireMockConfig;
import static java.nio.charset.StandardCharsets.UTF_8;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import com.github.tomakehurst.wiremock.WireMockServer;
import com.github.tomakehurst.wiremock.verification.LoggedRequest;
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
    protected static final WireMockServer DISCORD = new WireMockServer(wireMockConfig().dynamicPort());
    protected static final JsonMapper JSON = JsonMapper.builder().build();
    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event");

    static {
        KAFKA.start();
        DISCORD.start();
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(TOPICS).all().get();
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
```

- [ ] **Step 2: Write the failure-mode tests**

Create `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/DispatchFailureModesIT.java`:

```java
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
```

- [ ] **Step 3: Run the tests**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DispatchFailureModesIT`
Expected: PASS, `Tests run: 4, Failures: 0, Errors: 0`. These tests add no production code: each pins behaviour V276-29 and V276-30 already built. A failure here is a defect in those tasks, so fix it there, with a unit test in `DispatcherTest` or `AlertListenerIT` that reproduces it, and never by loosening an assertion here.

Run it a second time with the same command: it must pass again, which shows that the tests do not depend on each other's broker state.

- [ ] **Step 4: Commit**

```bash
git add services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/support/KafkaWireMockBase.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/DispatchFailureModesIT.java
git commit -m "test(v276): Kafka + WireMock base and the first dispatcher failure modes"
```

### Task V276-31b: Failure-mode integration tests: partial, lost response, crash before commit, tampered value

**Model:** sonnet — tests only; the crash test needs care with the transaction, but its outcome is fixed by V276-30 and V276-30b.

Second half of ledger row V276-31 (split at the 20 KB cap).

**Files:**
- Modify: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/DispatchFailureModesIT.java` (imports, a nested `@TestConfiguration`, four tests)

**Interfaces:**
- Consumes: V276-31's `KafkaWireMockBase` helpers and the IT's `POSTS`, `OK`, `ROOMY`, `single`, `nonces`; V276-30 beans `discordClient`, `discordTokens`, `dispatcherClock`; V276-29 `Dispatcher` (public 4-argument constructor, overridable `dispatch`); V276-30b's after-rollback processor (re-seek after 1 s, two retries) and DLQ shape.
- Produces: nothing later tasks consume.

**Decisions this task pins (spec § Testing; § Error handling summary rows "Lost Discord response", "Java crashes after the Discord ack, before the result", "Bad envelope"):**
- **Partial** runs the two-post `alert-single` envelope: WireMock acks the mirror, then answers 503 until the 3 s deadline. The result is `partial` with the mirror alone and error `discord_503` (the part 6 literal V276-17b reads).
- **Lost response.** The first request is answered after 2 s, past the base's 1 s read timeout, so the client sees `transport_timeout`; the retry gets the same `id`. Both requests carry the same `nonce`.
- **Crash before commit** is a nested `@TestConfiguration` with a `@Primary` `Dispatcher` that calls `super.dispatch` (Discord acks) and then throws `IllegalStateException("simulated crash after the Discord ack")` once per event id starting `crash-`. The exception aborts the listener transaction with no result and no offset. V276-30b's after-rollback processor re-seeks after 1 s, and the record is dispatched again with the same nonce. Exactly one committed result appears, and a `read_committed` reader sees nothing from the aborted attempt. The nested configuration gives this class its own Spring context, so no other IT gets the crashing bean.
- **Tampered value.** The signature is computed over the original bytes and a changed price is published: `rejected` with reason `bad_signature`, one DLQ record holding the tampered bytes, and no request to Discord. (A wrong key is covered by V276-30's `aWrongKeyOrATamperedValueIsRejectedWithoutPosting` and V276-30b's DLQ test.)

- [ ] **Step 1: Write the tests**

In `DispatchFailureModesIT.java`, add these imports:

```java
import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.dispatch.Dispatcher;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.result.DeliveryResult;
import java.time.Clock;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.random.RandomGenerator;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Primary;
```

Add the nested configuration directly under the class's constants:

```java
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
```

Append these tests at the end of the class:

```java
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
    void aTamperedValueIsDeadLetteredAndNeverPosted() throws Exception {
        String id = uniqueId("tamper"), key = uniqueId("p");
        byte[] original = single(id, key, ROOMY, "sell at 182");
        byte[] tampered = single(id, key, ROOMY, "sell at 128");
        publish(key, tampered, sign(original, SECRET));

        assertThat(awaitResult(id).get("reason").asString()).isEqualTo("bad_signature");
        assertThat(deadLetters(key)).hasSize(1).first().satisfies(r -> assertThat(r.value()).isEqualTo(tampered));
        assertThat(discordRequests()).isEmpty();
    }
```

`uniqueId("crash")` yields `crash-<uuid>`, which is the prefix the crashing bean reacts to; no other test's id starts with it.

- [ ] **Step 2: Run the tests**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=DispatchFailureModesIT`
Expected: PASS, `Tests run: 8, Failures: 0, Errors: 0`. As in V276-31, a failure is a defect in V276-29, V276-30 or V276-30b: fix it there with a unit test in `DispatcherTest` or `AlertListenerIT` that reproduces it, and never loosen an assertion here. If `aCrashAfterTheAck…` sees two results, the result send escaped the listener transaction (check that `AlertListener` sends through the transactional `KafkaTemplate` and never calls `executeInTransaction`).

Run the same command a second time: it must pass again.

- [ ] **Step 3: Commit**

```bash
git add services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/kafka/DispatchFailureModesIT.java
git commit -m "test(v276): partial, lost response, crash-before-commit and tampered-value failure modes"
```

