import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.net.InetSocketAddress;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.Future;
import java.util.stream.LongStream;
import com.sun.net.httpserver.HttpServer;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.MockProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.clients.producer.RecordMetadata;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.apache.kafka.common.record.TimestampType;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/// v276 V276-37: the DLQ CLI's read-only modes, its rewrite and its refusals, without a broker.
class ReplayDlqTest {

    static final Path CONTRACTS = Path.of(System.getProperty("contracts.dir"));
    static final Path TOOL = Path.of(System.getProperty("tool.source"));
    static final Path SVC = Path.of(System.getProperty("svc.dir"));
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Instant NOW = Instant.parse("2026-12-17T10:00:00Z");
    static final String CLASS = "capital.bomeo.dispatcher.envelope.InvalidEnvelopeException";

    /// The tool is an implicitly declared class (JEP 512), which code cannot name, so the tests
    /// reach its members by reflection on a fresh instance per call.
    static Object call(String method, Object... args) throws Exception {
        return invoke(newTool(), method, args);
    }

    /// As `call`, on a tool whose environment is set, as `run` sets it.
    @SuppressWarnings("unchecked")
    static Object callWith(Map<String, String> env, String method, Object... args) throws Exception {
        Object tool = newTool();
        Field field = tool.getClass().getDeclaredField("env");
        field.setAccessible(true);
        ((StableValue<Map<String, String>>) field.get(tool)).setOrThrow(env);
        return invoke(tool, method, args);
    }

    static Object newTool() throws Exception {
        Constructor<?> ctor = Class.forName("ReplayDlq").getDeclaredConstructor();
        ctor.setAccessible(true);
        return ctor.newInstance();
    }

    static Object invoke(Object tool, String method, Object... args) throws Exception {
        for (Method m : tool.getClass().getDeclaredMethods()) {
            if (m.getName().equals(method) && m.getParameterCount() == args.length) {
                m.setAccessible(true);
                try {
                    return m.invoke(tool, args);
                } catch (InvocationTargetException e) {
                    throw e.getCause() instanceof Exception x ? x : e;
                }
            }
        }
        throw new NoSuchMethodException(method);
    }

    record Run(int exit, String out, String err) {}

    static Run cli(Map<String, String> env, String... args) throws Exception {
        var out = new ByteArrayOutputStream();
        var err = new ByteArrayOutputStream();
        int exit = (int) call("run", List.of(args), env, new PrintStream(out, true, UTF_8), new PrintStream(err, true, UTF_8));
        return new Run(exit, out.toString(UTF_8), err.toString(UTF_8));
    }

    static JsonNode signedFixture() throws Exception {
        return JSON.readTree(Files.readAllBytes(CONTRACTS.resolve("fixtures/signed/alert-event.signed.json")));
    }

    static byte[] alertSingle() throws Exception {
        return Files.readAllBytes(CONTRACTS.resolve("fixtures/alert-event/alert-single.json"));
    }

    static ConsumerRecord<String, byte[]> dead(long offset, byte[] value, String exceptionClass, String message) {
        var headers = new RecordHeaders();
        headers.add("x-sig", "00".getBytes(UTF_8));
        if (exceptionClass != null) {
            headers.add("x-exception-class", exceptionClass.getBytes(UTF_8));
            headers.add("x-exception-message", message.getBytes(UTF_8));
        }
        return new ConsumerRecord<>("alerts.v1.dlq", 0, offset, Instant.parse("2026-12-16T15:00:05Z").toEpochMilli(),
                TimestampType.CREATE_TIME, -1, -1, "plan-key", value, headers, Optional.empty());
    }

    @Test
    void theKeyAndTheSignatureMatchTheSharedFixture() throws Exception {
        JsonNode f = signedFixture();
        String secret = f.get("secret").asString();
        byte[] value = Base64.getDecoder().decode(f.get("value_b64").asString());
        assertThat(HexFormat.of().formatHex((byte[]) call("topicKey", secret))).isEqualTo(f.get("key_hex").asString());
        assertThat(call("sign", value, secret)).isEqualTo(f.get("x-sig").asString());
    }

    @Test
    void aListLineCarriesOffsetTimeKeyEventAndException() throws Exception {
        String eventId = JSON.readTree(alertSingle()).get("event_id").asString();
        assertThat(call("listLine", dead(7, alertSingle(), CLASS, "x-sig does not verify")))
                .isEqualTo("7\t2026-12-16T15:00:05Z\tplan-key\t" + eventId + "\tInvalidEnvelopeException\tx-sig does not verify");
    }

    @Test
    void anUndecodableValueAndMissingHeadersListAsDashes() throws Exception {
        assertThat(call("listLine", dead(0, "{nope".getBytes(UTF_8), null, null)))
                .isEqualTo("0\t2026-12-16T15:00:05Z\tplan-key\t-\t-\t-");
    }

    @Test
    void aLongMessageIsCutTo80CharactersOnOneLine() throws Exception {
        String line = (String) call("listLine", dead(1, alertSingle(), CLASS, "line one\n\tline two " + "x".repeat(200)));
        String message = line.substring(line.lastIndexOf('\t') + 1);
        assertThat(message).hasSize(80).startsWith("line one line two x").doesNotContain("\n");
    }

    @Test
    @SuppressWarnings("unchecked")
    void listPagesGroupsTwentyRecordsPerPage() throws Exception {
        List<ConsumerRecord<String, byte[]>> records = LongStream.range(0, 45)
                .mapToObj(i -> dead(i, "{}".getBytes(UTF_8), null, null)).toList();
        List<String> lines = (List<String>) call("listPages", records, 20);
        assertThat(lines).hasSize(48);
        assertThat(lines.stream().filter(l -> l.startsWith("# ")))
                .containsExactly("# offsets 0..19", "# offsets 20..39", "# offsets 40..44");
    }

    /// Envelopes carry chart images, and `list` holds every record at once under -Xmx48m.
    @Test
    @SuppressWarnings("unchecked")
    void listKeepsOnlyTheEventIdOfEachValueSoALargeTopicFitsTheHeap() throws Exception {
        var full = dead(7, alertSingle(), CLASS, "x-sig does not verify");
        var slim = (ConsumerRecord<String, byte[]>) call("slim", full);
        assertThat(slim.value().length).isLessThan(100);
        assertThat(call("listLine", slim)).isEqualTo(call("listLine", full));
    }

    @Test
    void theShadowValueRewritesChannelsTimesAndEchoesOnly() throws Exception {
        JsonNode before = JSON.readTree(alertSingle());
        JsonNode after = JSON.readTree((byte[]) call("shadowValue", alertSingle(), "555000111", NOW, Duration.ofSeconds(20)));
        assertThat(after.get("shadow").asBoolean()).isTrue();
        assertThat(after.get("handed_off_at").asString()).isEqualTo("2026-12-17T10:00:00.000000+00:00");
        assertThat(after.get("deadline").asString()).isEqualTo("2026-12-17T10:00:20.000000+00:00");
        assertThat(after.get("posts").size()).isEqualTo(before.get("posts").size());
        for (int i = 0; i < after.get("posts").size(); i++) {
            JsonNode post = after.get("posts").get(i);
            assertThat(post.get("channel_id").asString()).isEqualTo("555000111");
            assertThat(post.get("already_posted_message_id").isNull()).isTrue();
            assertThat(post.get("nonce")).isEqualTo(before.get("posts").get(i).get("nonce"));
            assertThat(post.get("embeds")).isEqualTo(before.get("posts").get(i).get("embeds"));
        }
        for (String field : List.of("event_id", "plan_id", "kind", "phase", "lease_token", "queued_at", "schema_version")) {
            assertThat(after.get(field)).as(field).isEqualTo(before.get(field));
        }
    }

    @Test
    void aValueThatIsNotAnEnvelopeIsRefused() {
        assertThatThrownBy(() -> call("shadowValue", "{nope".getBytes(UTF_8), "1", NOW, Duration.ofSeconds(20)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("not an envelope");
        assertThatThrownBy(() -> call("shadowValue", "[]".getBytes(UTF_8), "1", NOW, Duration.ofSeconds(20)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("not an envelope");
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', nullValues = "null", value = {
            "null      | s    | ALERT_SHADOW_CHANNEL_ID is empty",
            "'  '      | s    | ALERT_SHADOW_CHANNEL_ID is empty",
            "abc       | s    | ALERT_SHADOW_CHANNEL_ID is not a channel id",
            "555000111 | null | ALERT_SIGNING_SECRET is empty"})
    void replayShadowIsRefusedBeforeAnyBrokerIsContacted(String channel, String secret, String reason) {
        var env = new java.util.HashMap<String, String>(Map.of("KAFKA_BOOTSTRAP", "127.0.0.1:1"));
        if (channel != null) env.put("ALERT_SHADOW_CHANNEL_ID", channel);
        if (secret != null) env.put("ALERT_SIGNING_SECRET", secret);
        Run run = assertTimeoutPreemptively(Duration.ofSeconds(5), () -> cli(env, "replay-shadow", "0"));
        assertThat(run.exit()).isEqualTo(2);
        assertThat(run.err()).contains("replay-shadow refused: " + reason);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {"''|", "nope|", "show|", "show|x", "export|", "replay-shadow|"})
    void badArgumentsPrintTheUsageAndExit64(String first, String second) throws Exception {
        String[] args = first.isEmpty() ? new String[0] : second == null ? new String[] {first} : new String[] {first, second};
        Run run = cli(Map.of(), args);
        assertThat(run.exit()).isEqualTo(64);
        assertThat(run.err()).contains("usage: ReplayDlq.java list | show <offset> | export <offset> | replay-shadow <offset>");
    }

    @Test
    void thePythonVectorsHold() throws Exception {
        byte[] value = "{\"a\":1}".getBytes(UTF_8);
        assertThat(HexFormat.of().formatHex((byte[]) call("topicKey", "test-secret")))
                .isEqualTo("657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0");
        assertThat(call("sign", value, "test-secret"))
                .isEqualTo("e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390");
        assertThat(call("sign", value, "old-secret"))
                .isEqualTo("b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8");
    }

    @Test
    void verifyRejectsUpperCaseTamperedAndMissing() throws Exception {
        byte[] value = "{\"a\":1}".getBytes(UTF_8);
        String sig = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390";
        assertThat(call("verify", value, sig, "test-secret")).isEqualTo(true);
        assertThat(call("verify", value, sig.toUpperCase(), "test-secret")).isEqualTo(false);
        assertThat(call("verify", "{\"a\":2}".getBytes(UTF_8), sig, "test-secret")).isEqualTo(false);
        assertThat(call("verify", value, null, "test-secret")).isEqualTo(false);
        assertThat(call("verify", value, "", "test-secret")).isEqualTo(false);
    }

    @Test
    void exportCarriesHeadersAndTheParsedValueOrItsBytes() throws Exception {
        JsonNode doc = (JsonNode) call("exportDoc", dead(3, alertSingle(), CLASS, "boom"), "invalid", null, "not found");
        assertThat(doc.get("offset").asLong()).isEqualTo(3);
        assertThat(doc.get("headers").get("x-exception-class").asString()).isEqualTo(CLASS);
        assertThat(doc.get("value").get("event_id").asString()).isEqualTo(JSON.readTree(alertSingle()).get("event_id").asString());
        assertThat(doc.has("value_b64")).isFalse();
        assertThat(doc.get("signature").asString()).isEqualTo("invalid");
        assertThat(doc.get("result").isNull()).isTrue();
        assertThat(doc.get("plan_state").asString()).isEqualTo("not found");

        JsonNode raw = (JsonNode) call("exportDoc", dead(4, "{nope".getBytes(UTF_8), null, null), "missing", null, "n/a (status row)");
        assertThat(raw.get("value").isNull()).isTrue();
        assertThat(raw.get("value_b64").asString()).isEqualTo(Base64.getEncoder().encodeToString("{nope".getBytes(UTF_8)));
    }

    @Test
    void showUsesOneStructuredScopeAndALazyHttpClient() throws Exception {
        String src = Files.readString(TOOL);
        assertThat(src).contains("StructuredTaskScope.open(", "awaitAllSuccessfulOrThrow()", "StableValue.supplier(");
    }

    @Test
    void theDispatcherUrlDefaultsToTheComposeServiceAndTheEnvironmentOverridesIt() throws Exception {
        assertThat(call("dispatcherUrl", Map.of())).isEqualTo("http://alert-dispatcher:8080");
        assertThat(call("dispatcherUrl", Map.of("DISPATCHER_URL", "  "))).isEqualTo("http://alert-dispatcher:8080");
        assertThat(call("dispatcherUrl", Map.of("DISPATCHER_URL", "http://127.0.0.1:1"))).isEqualTo("http://127.0.0.1:1");
    }

    /// close() would flush the pending record, so a tool that reported failure could still deliver it.
    @Test
    void anUnacknowledgedSendIsAbandonedWithoutAFlushAndReportedAsUnknown() {
        var closedWith = new java.util.ArrayList<Duration>();
        var producer = new MockProducer<String, byte[]>(false, null, new StringSerializer(), new ByteArraySerializer()) {
            @Override
            public void close(Duration timeout) {
                closedWith.add(timeout);
                super.close(timeout);
            }
        };
        var record = new ProducerRecord<>("alerts.v1", "plan-key", "{}".getBytes(UTF_8));
        assertThatThrownBy(() -> call("send", producer, record, Duration.ofMillis(50)))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("outcome unknown")
                .hasMessageContaining("check alerts.v1 before rerunning");
        assertThat(closedWith).containsExactly(Duration.ZERO);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', nullValues = "null", value = {
            "current | test-secret | old-secret | valid (current)",
            "old     | test-secret | old-secret | valid (previous)",
            "old     | test-secret | null       | invalid",
            "junk    | test-secret | old-secret | invalid",
            "null    | test-secret | old-secret | missing",
            "current | null        | null       | unchecked (no secret)"})
    void theSignatureStatusNamesTheSecretThatVerifies(String signedWith, String current, String previous, String status)
            throws Exception {
        byte[] value = "{\"a\":1}".getBytes(UTF_8);
        var headers = new RecordHeaders();
        if (signedWith != null) {
            String signature = switch (signedWith) {
                case "current" -> "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390";
                case "old" -> "b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8";
                default -> "00";
            };
            headers.add("x-sig", signature.getBytes(UTF_8));
        }
        var env = new java.util.HashMap<String, String>();
        if (current != null) env.put("ALERT_SIGNING_SECRET", current);
        if (previous != null) env.put("ALERT_SIGNING_SECRET_PREVIOUS", previous);
        var record = new ConsumerRecord<>("alerts.v1.dlq", 0, 0, 0L, TimestampType.CREATE_TIME, -1, -1,
                "plan-key", value, headers, Optional.<Integer>empty());
        assertThat(callWith(env, "signatureStatus", record)).isEqualTo(status);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
            "200 | {\"status\":\"sent\"} | {\"status\":\"sent\"}",
            "404 | nothing here       | not found",
            "503 | busy               | unavailable (503)"})
    void thePlanStateIsTheDispatchersAnswer(int status, String body, String expected) throws Exception {
        var asked = new java.util.ArrayList<String>();
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", exchange -> {
            asked.add(exchange.getRequestMethod() + " " + exchange.getRequestURI().getPath());
            byte[] reply = body.getBytes(UTF_8);
            exchange.sendResponseHeaders(status, reply.length);
            try (var out = exchange.getResponseBody()) {
                out.write(reply);
            }
        });
        server.start();
        try {
            var env = Map.of("DISPATCHER_URL", "http://127.0.0.1:" + server.getAddress().getPort());
            assertThat(callWith(env, "planState", dead(0, alertSingle(), null, null))).isEqualTo(expected);
            assertThat(asked).containsExactly("GET /plans/plan-key/state");
        } finally {
            server.stop(0);
        }
    }

    @Test
    void aFailedSendIsStatedAndExits5() throws Exception {
        var failure = new org.apache.kafka.common.errors.TimeoutException("Topic alerts.v1 not present in metadata");
        var producer = new MockProducer<String, byte[]>(false, null, new StringSerializer(), new ByteArraySerializer()) {
            @Override
            public synchronized Future<RecordMetadata> send(ProducerRecord<String, byte[]> record) {
                return CompletableFuture.failedFuture(failure);
            }
        };
        var err = new ByteArrayOutputStream();
        var record = new ProducerRecord<>("alerts.v1", "plan-key", "{}".getBytes(UTF_8));
        assertThat(call("deliver", producer, record, Duration.ofSeconds(1), new PrintStream(err, true, UTF_8)))
                .isEqualTo(5);
        assertThat(err.toString(UTF_8)).contains("replay-shadow: send failed: TimeoutException: "
                + "Topic alerts.v1 not present in metadata; check alerts.v1 before rerunning");
    }

    /// The client may also throw from `send` itself, and an illegal state there is not the unknown outcome.
    @Test
    void aSendThatThrowsIsAFailedSendToo() throws Exception {
        for (RuntimeException failure : List.of(new org.apache.kafka.common.errors.SerializationException("bad value"),
                new IllegalStateException("producer is closed"))) {
            var producer = new MockProducer<String, byte[]>(false, null, new StringSerializer(), new ByteArraySerializer()) {
                @Override
                public synchronized Future<RecordMetadata> send(ProducerRecord<String, byte[]> record) {
                    throw failure;
                }
            };
            var err = new ByteArrayOutputStream();
            var record = new ProducerRecord<>("alerts.v1", "plan-key", "{}".getBytes(UTF_8));
            assertThat(call("deliver", producer, record, Duration.ofSeconds(1), new PrintStream(err, true, UTF_8)))
                    .isEqualTo(5);
            assertThat(err.toString(UTF_8)).contains("replay-shadow: send failed: "
                    + failure.getClass().getSimpleName() + ": " + failure.getMessage());
        }
    }

    /// The default 60 s wait for metadata would outlast the limit the tool states.
    @Test
    @SuppressWarnings("unchecked")
    void theProducerWaitsForMetadataNoLongerThanTheSendLimit() throws Exception {
        var config = (Map<String, Object>) call("producerConfig", "kafka:9092");
        assertThat(config.get("max.block.ms")).isEqualTo(10_000L);
    }

    @Test
    void theToolStaysOneCompactSourceFileOutsideTheProductionJar() throws Exception {
        String src = Files.readString(TOOL);
        assertThat(src).contains("import module java.base;", "import module java.net.http;",
                "StableValue.", "Gatherers.windowFixed(", "KDF.getInstance(\"HKDF-SHA256\")");
        assertThat(src).containsPattern("(?m)^void main\\(String\\[\\] args\\)");
        assertThat(src).doesNotContainPattern("(?m)^\\s*(public\\s+|final\\s+)*class\\s+ReplayDlq\\b");
        assertThat(src).doesNotContain("--secret");
        assertThat(Files.readString(SVC.resolve("app/pom.xml"))).doesNotContain("tools/ReplayDlq");
    }
}
