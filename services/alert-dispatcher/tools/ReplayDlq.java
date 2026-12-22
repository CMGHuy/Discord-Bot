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
/// to a live channel. Exit codes: 0 done, 2 refused, 3 no record at that offset, 64 usage.
/// Settings and secrets come from the environment only, never from the command line.
import module java.base;
import module java.net.http;

import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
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
/// Python's `isoformat()` form of a UTC time, which the bot writes.
static final DateTimeFormatter STAMP =
        DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss.SSSSSSxxx").withZone(ZoneOffset.UTC);
static final JsonMapper JSON = JsonMapper.builder().build();

final StableValue<Map<String, String>> env = StableValue.of();
final StableValue<KafkaConsumer<String, byte[]>> consumer = StableValue.of();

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
    if (command.equals("replay-shadow") && args.size() > 1 && args.get(1).matches("[0-9]{1,18}")) {
        return replayShadow(Long.parseLong(args.get(1)), out, err);
    }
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
    List<ConsumerRecord<String, byte[]>> found = read(offset, offset + 1, UnaryOperator.identity());
    if (found.isEmpty()) {
        err.println("no record at offset " + offset);
        return 3;
    }
    ConsumerRecord<String, byte[]> dead = found.getFirst();
    String channel = setting("ALERT_SHADOW_CHANNEL_ID", "");
    byte[] value;
    try {
        value = shadowValue(dead.value(), channel, Instant.now(), handoffDeadline());
    } catch (IllegalArgumentException e) {
        return refuse(e.getMessage(), err);
    }
    produce(dead.key(), value, setting("ALERT_SIGNING_SECRET", ""));
    out.println("replayed offset=" + offset + " event_id=" + eventId(value) + " as shadow to channel " + channel);
    return 0;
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
/// Assigns and seeks only, so it never joins a consumer group and never commits.
List<ConsumerRecord<String, byte[]>> read(long from, long until, UnaryOperator<ConsumerRecord<String, byte[]>> keep) {
    var partition = new TopicPartition(TOPIC_DLQ, 0);
    var only = List.of(partition);
    KafkaConsumer<String, byte[]> kafka = consumer.orElseSet(this::newConsumer);
    kafka.assign(only);
    long start = Math.max(from, kafka.beginningOffsets(only).get(partition));
    long stop = Math.min(until, kafka.endOffsets(only).get(partition));
    var records = new ArrayList<ConsumerRecord<String, byte[]>>();
    if (start >= stop) {
        return records;
    }
    kafka.seek(partition, start);
    Instant giveUp = Instant.now().plus(STALL_LIMIT);
    for (long at = start; at < stop; at = kafka.position(partition)) {
        var polled = kafka.poll(Duration.ofMillis(500));
        polled.forEach(r -> {
            if (r.offset() < stop) {
                records.add(keep.apply(r));
            }
        });
        if (!polled.isEmpty()) {
            giveUp = Instant.now().plus(STALL_LIMIT);
        } else if (Instant.now().isAfter(giveUp)) {
            throw new IllegalStateException("no progress reading " + TOPIC_DLQ + " at offset " + at);
        }
    }
    return records;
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

void produce(String key, byte[] value, String secret) throws Exception {
    Map<String, Object> config = Map.of(
            ProducerConfig.BOOTSTRAP_SERVERS_CONFIG, setting("KAFKA_BOOTSTRAP", "kafka:9092"),
            ProducerConfig.ACKS_CONFIG, "all",
            ProducerConfig.ENABLE_IDEMPOTENCE_CONFIG, true,
            ProducerConfig.MAX_REQUEST_SIZE_CONFIG, 2_097_152,
            ProducerConfig.BUFFER_MEMORY_CONFIG, 4_194_304L);
    List<Header> headers = List.of(new RecordHeader("x-sig", sign(value, secret).getBytes(StandardCharsets.UTF_8)));
    try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
        producer.send(new ProducerRecord<>(TOPIC_ALERTS, null, key, value, headers)).get(10, TimeUnit.SECONDS);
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
