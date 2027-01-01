/// v276: inspect the alert dispatcher's dead-letter topic, alerts.v1.dlq.
///
/// Run it in a short-lived container of its own (working directory /app). The running service's
/// memory cap has no room for a second JVM, so never `exec` it there:
///
///     docker compose run --rm --entrypoint java alert-dispatcher -Xmx48m -XX:-FlightRecorder \
///       --enable-preview --source 25 -cp '/app/lib/*' tools/ReplayDlq.java \
///       list|show <offset>|export <offset>|replay-shadow <offset>
///
/// Read-only except `replay-shadow`, which re-queues one record as a shadow copy and never posts
/// to a live channel. Exit codes: 0 done, 1 `show` or `export` failed, 2 refused, 3 no record at
/// that offset, 4 `replay-shadow` sent without an acknowledgement (outcome unknown), 5
/// `replay-shadow` send failed (the broker or client reported why), 64 usage.
/// Settings and secrets come from the environment only, never from the command line.
import module java.base;
import module java.net.http;

import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.Producer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.clients.producer.RecordMetadata;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.header.Header;
import org.apache.kafka.common.header.internals.RecordHeader;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

static final String TOPIC_ALERTS = "alerts.v1";
static final String TOPIC_DLQ = "alerts.v1.dlq";
static final String USAGE = "usage: ReplayDlq.java list | show <offset> | export <offset> | replay-shadow <offset>";
static final int PAGE_SIZE = 20;
static final int MESSAGE_CHARS = 80;
static final Duration STALL_LIMIT = Duration.ofSeconds(30);
static final Duration SEND_LIMIT = Duration.ofSeconds(10);
static final Duration SCOPE_LIMIT = Duration.ofSeconds(20);
static final Duration STATE_LIMIT = Duration.ofSeconds(5);
static final String TOPIC_RESULTS = "delivery-results.v1";
static final int RESULT_PARTITIONS = 3;
/// Python's `isoformat()` form of a UTC time, which the bot writes.
static final DateTimeFormatter STAMP =
        DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSSSSSxxx").withZone(ZoneOffset.UTC);
static final JsonMapper JSON = JsonMapper.builder().build();

final StableValue<Map<String, String>> env = StableValue.of();
final StableValue<KafkaConsumer<String, byte[]>> consumer = StableValue.of();
final Supplier<HttpClient> http = StableValue.supplier(
        () -> HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build());

void main(String[] args) throws Exception {
    // -cp '/app/lib/*' has Logback but no configuration for it, so the Kafka client would log into
    // this tool's output. Failures still surface as exceptions.
    System.setProperty("slf4j.provider", "org.slf4j.helpers.NOP_FallbackServiceProvider");
    System.setProperty("slf4j.internal.verbosity", "WARN");
    System.exit(run(List.of(args), System.getenv(), System.out, System.err));
}

int run(List<String> args, Map<String, String> environment, PrintStream out, PrintStream err) throws Exception {
    env.setOrThrow(environment);
    try {
        return dispatch(args, out, err);
    } finally {
        if (consumer.isSet()) {
            consumer.orElseThrow().close();
        }
    }
}

int dispatch(List<String> args, PrintStream out, PrintStream err) throws Exception {
    String command = args.isEmpty() ? "" : args.getFirst();
    if (command.equals("list")) {
        return list(out);
    }
    if (args.size() < 2 || !args.get(1).matches("[0-9]{1,18}")) {
        return usage(err);
    }
    long offset = Long.parseLong(args.get(1));
    return switch (command) {
        case "show", "export" -> inspect(command, offset, out, err);
        case "replay-shadow" -> replayShadow(offset, out, err);
        default -> usage(err);
    };
}

int usage(PrintStream err) {
    err.println(USAGE);
    return 64;
}

/// `list`: one tab-separated line per dead-lettered record, oldest first, 20 to a page.
int list(PrintStream out) {
    listPages(read(0, Long.MAX_VALUE, this::slim), PAGE_SIZE).forEach(out::println);
    return 0;
}

/// `replay-shadow <offset>`: re-queues the record at that offset onto alerts.v1, freshly signed,
/// with every post redirected to the shadow channel. Refuses before touching Kafka when the
/// shadow channel or the signing secret is not usable.
int replayShadow(long offset, PrintStream out, PrintStream err) throws Exception {
    String reason = refusal(env.orElseThrow());
    if (reason != null) {
        return refuse(reason, err);
    }
    Optional<ConsumerRecord<String, byte[]>> found = deadLetter(offset);
    if (found.isEmpty()) {
        return absent(offset, err);
    }
    ConsumerRecord<String, byte[]> dead = found.get();
    String channel = setting("ALERT_SHADOW_CHANNEL_ID", "");
    byte[] value;
    try {
        value = shadowValue(dead.value(), channel, Instant.now(), handoffDeadline());
    } catch (IllegalArgumentException e) {
        return refuse(e.getMessage(), err);
    }
    int sent = produce(dead.key(), value, setting("ALERT_SIGNING_SECRET", ""), err);
    if (sent != 0) {
        return sent;
    }
    out.println("replayed offset=" + offset + " event_id=" + eventId(value) + " as shadow to channel " + channel);
    return 0;
}

/// `show <offset>` and `export <offset>`: the dead-lettered record joined to its signature check,
/// its delivery result and the plan's state. The three are looked up side by side and fail together.
int inspect(String command, long offset, PrintStream out, PrintStream err) throws Exception {
    Optional<ConsumerRecord<String, byte[]>> found = deadLetter(offset);
    if (found.isEmpty()) {
        return absent(offset, err);
    }
    ConsumerRecord<String, byte[]> record = found.get();
    try (var scope = StructuredTaskScope.open(StructuredTaskScope.Joiner.<Object>awaitAllSuccessfulOrThrow(),
            cf -> cf.withTimeout(SCOPE_LIMIT))) {
        var signature = scope.fork(() -> signatureStatus(record));
        var result = scope.fork(() -> resultFor(eventId(record.value())));
        var state = scope.fork(() -> planState(record));
        scope.join();
        out.println(command.equals("show")
                ? showText(record, signature.get(), result.get(), state.get())
                : JSON.writerWithDefaultPrettyPrinter()
                        .writeValueAsString(exportDoc(record, signature.get(), result.get(), state.get())));
        return 0;
    } catch (StructuredTaskScope.FailedException | StructuredTaskScope.TimeoutException e) {
        Throwable cause = Objects.requireNonNullElse(e.getCause(), e);
        err.println("show failed: " + cause.getClass().getSimpleName() + ": " + cause.getMessage());
        return 1;
    }
}

Optional<ConsumerRecord<String, byte[]>> deadLetter(long offset) {
    return read(offset, offset + 1, UnaryOperator.identity()).stream().findFirst();
}

int absent(long offset, PrintStream err) {
    err.println("no record at offset " + offset);
    return 3;
}

/// Which secret, if either, the record's `x-sig` verifies under. The current one is tried first.
String signatureStatus(ConsumerRecord<String, byte[]> r) throws GeneralSecurityException {
    String signature = header(r, "x-sig");
    if (signature.isEmpty()) {
        return "missing";
    }
    String current = setting("ALERT_SIGNING_SECRET", "");
    String previous = setting("ALERT_SIGNING_SECRET_PREVIOUS", "");
    if (current.isEmpty() && previous.isEmpty()) {
        return "unchecked (no secret)";
    }
    byte[] value = Objects.requireNonNullElse(r.value(), new byte[0]);
    if (!current.isEmpty() && verify(value, signature, current)) {
        return "valid (current)";
    }
    return !previous.isEmpty() && verify(value, signature, previous) ? "valid (previous)" : "invalid";
}

/// Constant-time, and exact: an upper-cased header does not verify.
boolean verify(byte[] value, String signatureHex, String secret) throws GeneralSecurityException {
    if (signatureHex == null || signatureHex.isEmpty()) {
        return false;
    }
    return MessageDigest.isEqual(sign(value, secret).getBytes(StandardCharsets.US_ASCII),
            signatureHex.getBytes(StandardCharsets.US_ASCII));
}

/// The last delivery result keyed by this event id, or null when there is none.
JsonNode resultFor(String eventId) {
    if (eventId.equals("-")) {
        return null;
    }
    List<TopicPartition> partitions = IntStream.range(0, RESULT_PARTITIONS)
            .mapToObj(i -> new TopicPartition(TOPIC_RESULTS, i))
            .toList();
    var last = new AtomicReference<byte[]>();
    scan(partitions, 0, Long.MAX_VALUE, r -> {
        if (eventId.equals(r.key())) {
            last.set(r.value());
        }
    });
    return parsed(last.get()).orElse(null);
}

/// The dispatcher's answer for the record's plan. Not reaching it is an answer too, never a failure.
String planState(ConsumerRecord<String, byte[]> r) throws InterruptedException {
    if (jsonObject(r.value()).map(o -> o.get("plan_id")).filter(id -> !id.isNull()).isEmpty()) {
        return "n/a (status row)";
    }
    try {
        var request = HttpRequest.newBuilder(URI.create(dispatcherUrl(env.orElseThrow()) + "/plans/" + r.key() + "/state"))
                .timeout(STATE_LIMIT)
                .build();
        var response = http.get().send(request, HttpResponse.BodyHandlers.ofString());
        return switch (response.statusCode()) {
            case 200 -> response.body();
            case 404 -> "not found";
            default -> "unavailable (" + response.statusCode() + ")";
        };
    } catch (IOException | IllegalArgumentException e) {
        return "unavailable (" + e.getClass().getSimpleName() + ")";
    }
}

/// The dispatcher's address on the compose network, which this tool's own container joins.
String dispatcherUrl(Map<String, String> environment) {
    String url = environment.get("DISPATCHER_URL");
    return url == null || url.isBlank() ? "http://alert-dispatcher:8080" : url;
}

/// `show`: one labelled line each.
String showText(ConsumerRecord<String, byte[]> r, String signature, JsonNode result, String planState) {
    return String.join("\n",
            "offset: " + r.offset(),
            "key: " + Objects.toString(r.key(), "-"),
            "exception: " + exceptionText(r),
            "event_id: " + eventId(r.value()),
            "signature: " + signature,
            "result: " + resultText(result),
            "plan state: " + planState);
}

String exceptionText(ConsumerRecord<String, byte[]> r) {
    String type = header(r, "x-exception-class");
    String message = header(r, "x-exception-message").replaceAll("\\s+", " ");
    return type.isEmpty() ? "-" : type + ": " + message;
}

String resultText(JsonNode result) {
    if (result == null) {
        return "none";
    }
    var text = new StringBuilder(result.path("kind").asString("-"));
    for (String name : List.of("reason", "error")) {
        JsonNode field = result.path(name);
        if (field.isString()) {
            text.append(' ').append(name).append('=').append(field.asString());
        }
    }
    return text.toString();
}

/// `export`: the whole record and what is known about it. A value that is not JSON travels as base64.
ObjectNode exportDoc(ConsumerRecord<String, byte[]> r, String signature, JsonNode result, String planState) {
    ObjectNode doc = JSON.createObjectNode();
    doc.put("topic", r.topic());
    doc.put("partition", r.partition());
    doc.put("offset", r.offset());
    doc.put("timestamp", Instant.ofEpochMilli(r.timestamp()).toString());
    doc.put("key", r.key());
    ObjectNode headers = doc.putObject("headers");
    r.headers().forEach(h -> headers.put(h.key(),
            h.value() == null ? null : new String(h.value(), StandardCharsets.UTF_8)));
    Optional<JsonNode> value = parsed(r.value());
    doc.set("value", value.orElse(null));
    if (value.isEmpty() && r.value() != null) {
        doc.put("value_b64", Base64.getEncoder().encodeToString(r.value()));
    }
    doc.put("signature", signature);
    doc.set("result", result);
    doc.put("plan_state", planState);
    return doc;
}

/// The bytes as any JSON value, or empty when they are not one.
Optional<JsonNode> parsed(byte[] value) {
    if (value == null) {
        return Optional.empty();
    }
    try {
        return Optional.of(JSON.readTree(value)).filter(node -> !node.isMissingNode());
    } catch (JacksonException e) {
        return Optional.empty();
    }
}

int refuse(String reason, PrintStream err) {
    err.println("replay-shadow refused: " + reason);
    return 2;
}

/// Why `replay-shadow` may not run, or null when it may.
String refusal(Map<String, String> environment) {
    String channel = environment.getOrDefault("ALERT_SHADOW_CHANNEL_ID", "");
    if (channel.isBlank()) {
        return "ALERT_SHADOW_CHANNEL_ID is empty";
    }
    if (!channel.matches("[0-9]{1,20}")) {
        return "ALERT_SHADOW_CHANNEL_ID is not a channel id";
    }
    return environment.getOrDefault("ALERT_SIGNING_SECRET", "").isBlank() ? "ALERT_SIGNING_SECRET is empty" : null;
}

String setting(String name, String fallback) {
    String value = env.orElseThrow().get(name);
    return value == null || value.isBlank() ? fallback : value;
}

Duration handoffDeadline() {
    return Duration.ofMillis(Math.round(Double.parseDouble(setting("ALERT_HANDOFF_DEADLINE_S", "20")) * 1000));
}

/// The record cut down to what `list` shows of it: envelopes carry chart images, and a whole topic
/// of them does not fit the heap. The headers are copied too, because a consumed record's headers
/// are views that keep its whole fetched batch alive.
ConsumerRecord<String, byte[]> slim(ConsumerRecord<String, byte[]> r) {
    byte[] value = JSON.writeValueAsBytes(Map.of("event_id", eventId(r.value())));
    var headers = new RecordHeaders();
    for (String name : List.of("x-exception-class", "x-exception-message")) {
        headers.add(name, header(r, name).getBytes(StandardCharsets.UTF_8));
    }
    return new ConsumerRecord<>(r.topic(), r.partition(), r.offset(), r.timestamp(), r.timestampType(),
            r.serializedKeySize(), value.length, r.key(), value, headers, r.leaderEpoch());
}

/// The DLQ records with offsets in [from, until) that exist now, each passed through `keep`.
List<ConsumerRecord<String, byte[]>> read(long from, long until, UnaryOperator<ConsumerRecord<String, byte[]>> keep) {
    var records = new ArrayList<ConsumerRecord<String, byte[]>>();
    scan(List.of(new TopicPartition(TOPIC_DLQ, 0)), from, until, r -> records.add(keep.apply(r)));
    return records;
}

/// Hands `sink` every record that exists now in these partitions with an offset in [from, until).
/// Assigns and seeks only, so it never joins a consumer group and never commits.
void scan(List<TopicPartition> partitions, long from, long until,
        java.util.function.Consumer<ConsumerRecord<String, byte[]>> sink) {
    KafkaConsumer<String, byte[]> kafka = consumer.orElseSet(this::newConsumer);
    kafka.assign(partitions);
    var stops = new HashMap<TopicPartition, Long>();
    var first = kafka.beginningOffsets(partitions);
    kafka.endOffsets(partitions).forEach((partition, end) -> {
        long stop = Math.min(until, end);
        stops.put(partition, stop);
        kafka.seek(partition, Math.min(Math.max(from, first.get(partition)), stop));
    });
    Instant giveUp = Instant.now().plus(STALL_LIMIT);
    while (partitions.stream().anyMatch(p -> kafka.position(p) < stops.get(p))) {
        var polled = kafka.poll(Duration.ofMillis(500));
        polled.forEach(r -> {
            if (r.offset() < stops.get(new TopicPartition(r.topic(), r.partition()))) {
                sink.accept(r);
            }
        });
        if (!polled.isEmpty()) {
            giveUp = Instant.now().plus(STALL_LIMIT);
        } else if (Instant.now().isAfter(giveUp)) {
            throw new IllegalStateException("no progress reading " + partitions.getFirst().topic());
        }
    }
}

KafkaConsumer<String, byte[]> newConsumer() {
    Map<String, Object> config = Map.of(
            ConsumerConfig.BOOTSTRAP_SERVERS_CONFIG, setting("KAFKA_BOOTSTRAP", "kafka:9092"),
            ConsumerConfig.ENABLE_AUTO_COMMIT_CONFIG, false,
            ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed",
            ConsumerConfig.FETCH_MAX_BYTES_CONFIG, 4_194_304,
            ConsumerConfig.MAX_PARTITION_FETCH_BYTES_CONFIG, 2_621_440);
    return new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer());
}

/// Publishes the record; 0 when it was acknowledged, else the exit code for what went wrong.
int produce(String key, byte[] value, String secret, PrintStream err) throws Exception {
    Map<String, Object> config = producerConfig(setting("KAFKA_BOOTSTRAP", "kafka:9092"));
    List<Header> headers = List.of(new RecordHeader("x-sig", sign(value, secret).getBytes(StandardCharsets.UTF_8)));
    try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
        return deliver(producer, new ProducerRecord<>(TOPIC_ALERTS, null, key, value, headers), SEND_LIMIT, err);
    }
}

/// `max.block.ms` bounds the wait for metadata inside `send`, which is otherwise a minute.
Map<String, Object> producerConfig(String bootstrap) {
    return Map.of(
            ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, bootstrap,
            ProducerConfig.ACKS_CONFIG, "all",
            ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true,
            ProducerConfig.MAX_BLOCK_MS_CONFIG, SEND_LIMIT.toMillis(),
            ProducerConfig.MAX_REQUEST_SIZE_CONFIG, 2_097_152,
            ProducerConfig.BUFFER_MEMORY_CONFIG, 4_194_304L);
}

int deliver(Producer<String, byte[]> producer, ProducerRecord<String, byte[]> record, Duration limit,
        PrintStream err) throws Exception {
    try {
        send(producer, record, limit);
        return 0;
    } catch (IllegalStateException e) {
        err.println("replay-shadow: " + e.getMessage());
        return 4;
    } catch (ExecutionException e) {
        Throwable cause = e.getCause();
        err.println("replay-shadow: send failed: " + cause.getClass().getSimpleName() + ": " + cause.getMessage()
                + "; check " + record.topic() + " before rerunning");
        return 5;
    }
}

/// One record, acknowledged within `limit`. Past it the producer is closed at once: an ordinary
/// close flushes, which could deliver the record after this tool had reported failure.
void send(Producer<String, byte[]> producer, ProducerRecord<String, byte[]> record, Duration limit) throws Exception {
    try {
        start(producer, record).get(limit.toMillis(), TimeUnit.MILLISECONDS);
    } catch (TimeoutException e) {
        producer.close(Duration.ZERO);
        throw new IllegalStateException("outcome unknown: no acknowledgement within " + limit.toMillis()
                + " ms; check " + record.topic() + " before rerunning", e);
    }
}

/// The client may throw from `send` itself; that too is a failed send.
Future<RecordMetadata> start(Producer<String, byte[]> producer, ProducerRecord<String, byte[]> record)
        throws ExecutionException {
    try {
        return producer.send(record);
    } catch (RuntimeException e) {
        throw new ExecutionException(e);
    }
}

/// Pages of `listLine`s, each under a header naming its first and last offset.
List<String> listPages(List<ConsumerRecord<String, byte[]>> records, int pageSize) {
    return records.stream()
            .gather(Gatherers.windowFixed(pageSize))
            .flatMap(page -> Stream.concat(
                    Stream.of("# offsets " + page.getFirst().offset() + ".." + page.getLast().offset()),
                    page.stream().map(this::listLine)))
            .toList();
}

/// Offset, record time, key, event id, exception class and message, tab-separated.
String listLine(ConsumerRecord<String, byte[]> r) {
    String exception = header(r, "x-exception-class");
    String message = header(r, "x-exception-message").replaceAll("\\s+", " ");
    return String.join("\t",
            Long.toString(r.offset()),
            Instant.ofEpochMilli(r.timestamp()).toString(),
            Objects.toString(r.key(), "-"),
            eventId(r.value()),
            exception.isEmpty() ? "-" : exception.substring(exception.lastIndexOf('.') + 1),
            message.isEmpty() ? "-" : message.substring(0, Math.min(message.length(), MESSAGE_CHARS)));
}

String header(ConsumerRecord<String, byte[]> r, String name) {
    Header header = r.headers().lastHeader(name);
    return header == null || header.value() == null ? "" : new String(header.value(), StandardCharsets.UTF_8);
}

/// The value as a JSON object, or empty when it is anything else.
Optional<ObjectNode> jsonObject(byte[] value) {
    if (value == null) {
        return Optional.empty();
    }
    try {
        return JSON.readTree(value) instanceof ObjectNode object ? Optional.of(object) : Optional.empty();
    } catch (JacksonException e) {
        return Optional.empty();
    }
}

String eventId(byte[] value) {
    return jsonObject(value).map(o -> o.get("event_id")).filter(JsonNode::isString).map(JsonNode::asString).orElse("-");
}

/// The envelope rewritten for a shadow replay: shadow flag on, every post aimed at the shadow
/// channel with no earlier message to echo, and a fresh handoff time and deadline.
byte[] shadowValue(byte[] value, String shadowChannel, Instant now, Duration deadlineIn) {
    ObjectNode envelope = jsonObject(value)
            .filter(o -> o.path("posts").isArray())
            .orElseThrow(() -> new IllegalArgumentException("not an envelope"));
    for (JsonNode post : envelope.get("posts")) {
        if (!(post instanceof ObjectNode object)) {
            throw new IllegalArgumentException("not an envelope");
        }
        object.put("channel_id", shadowChannel);
        object.putNull("already_posted_message_id");
    }
    envelope.put("shadow", true);
    envelope.put("handed_off_at", STAMP.format(now));
    envelope.put("deadline", STAMP.format(now.plus(deadlineIn)));
    return JSON.writeValueAsBytes(envelope);
}

/// HKDF-SHA256 of the shared secret for the alerts.v1 topic, as the dispatcher derives it.
byte[] topicKey(String secret) throws GeneralSecurityException {
    var extract = HKDFParameterSpec.ofExtract().addIKM(secret.getBytes(StandardCharsets.UTF_8));
    return KDF.getInstance("HKDF-SHA256")
            .deriveData(extract.thenExpand(TOPIC_ALERTS.getBytes(StandardCharsets.UTF_8), 32));
}

/// The `x-sig` header value: lower-case hex HMAC-SHA256 of the record value under the topic key.
String sign(byte[] value, String secret) throws GeneralSecurityException {
    var mac = Mac.getInstance("HmacSHA256");
    mac.init(new SecretKeySpec(topicKey(secret), "HmacSHA256"));
    return HexFormat.of().formatHex(mac.doFinal(value));
}
