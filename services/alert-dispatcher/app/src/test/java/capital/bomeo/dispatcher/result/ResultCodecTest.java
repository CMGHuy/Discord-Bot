package capital.bomeo.dispatcher.result;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.result.DeliveryResult.Delivered;
import capital.bomeo.dispatcher.result.DeliveryResult.Expired;
import capital.bomeo.dispatcher.result.DeliveryResult.Partial;
import capital.bomeo.dispatcher.result.DeliveryResult.Rejected;
import capital.bomeo.dispatcher.result.DeliveryResult.Retryable;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.JsonNode;

/// v276 V276-25b: Java's results and digests equal Python's, byte for byte.
class ResultCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static byte[] fixture(String rel) {
        try {
            return Files.readAllBytes(FIXTURES.resolve(rel));
        } catch (IOException e) {
            throw new AssertionError(rel, e);
        }
    }

    static AlertEvent single() {
        return EnvelopeCodec.decode(fixture("alert-event/alert-single.json"));
    }

    static List<PostedMessage> landed(AlertEvent event, int count) {
        List<PostedMessage> posts = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            Post post = event.posts().get(i);
            posts.add(new PostedMessage(post.role(), post.channelId(), String.valueOf(1300000000000000001L + i),
                    event.handedOffAt().plusSeconds(i + 1), PostDigest.of(post)));
        }
        return posts;
    }

    static DeliveryResult result(String kind, AlertEvent event) {
        return switch (kind) {
            case "delivered" -> new Delivered(landed(event, 2));
            case "partial" -> new Partial(landed(event, 1), DeliveryResult.discordError(503));
            case "retryable" -> new Retryable(DeliveryResult.discordError(429), Duration.ofMillis(2500));
            case "expired" -> new Expired();
            case "rejected" -> new Rejected(DeliveryResult.discordError(400), DeliveryResult.REASON_DISCORD_4XX);
            default -> throw new IllegalArgumentException(kind);
        };
    }

    @Test
    void everyPostDigestEqualsPythons() throws IOException {
        List<Path> files;
        try (Stream<Path> list = Files.list(FIXTURES.resolve("alert-event"))) {
            files = list.sorted().toList();
        }
        List<Post> posts = files.stream()
                .flatMap(f -> EnvelopeCodec.decode(fixture("alert-event/" + f.getFileName())).posts().stream())
                .toList();
        JsonNode pairs = EnvelopeCodec.MAPPER.readTree(fixture("digest/posts.json"));
        assertEquals(pairs.size(), posts.size());
        for (int i = 0; i < posts.size(); i++) {
            assertEquals(pairs.get(i).get("digest").stringValue(), PostDigest.of(posts.get(i)), "post " + i);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"delivered", "partial", "retryable", "expired", "rejected"})
    void everyResultFixtureEncodesByteForByte(String kind) {
        AlertEvent event = single();
        byte[] actual = ResultCodec.encode(event, result(kind, event), event.handedOffAt().plusSeconds(3));
        Object doc = EnvelopeCodec.MAPPER.readValue(fixture("delivery-result/" + kind + ".json"), Map.class);
        assertEquals(new String(PostDigest.canonicalJson(doc), StandardCharsets.UTF_8),
                new String(actual, StandardCharsets.UTF_8));
        assertEquals(List.of(), EnvelopeCodec.errors(EnvelopeCodec.DELIVERY_RESULT, EnvelopeCodec.MAPPER.readTree(actual)));
    }

    @Test
    void aRejectionAfterALandedMirrorCarriesItsPost() {
        AlertEvent event = single();
        byte[] actual = ResultCodec.encode(event, new Rejected(landed(event, 1), "discord_400",
                DeliveryResult.REASON_DISCORD_4XX), event.handedOffAt().plusSeconds(3));
        JsonNode doc = EnvelopeCodec.MAPPER.readTree(actual);
        assertEquals("rejected", doc.get("kind").stringValue());
        assertEquals("mirror", doc.get("posts").get(0).get("role").stringValue());
        assertEquals("discord_400", doc.get("error").stringValue());
        assertEquals(List.of(), EnvelopeCodec.errors(EnvelopeCodec.DELIVERY_RESULT, doc));
    }

    @Test
    void kindsAndPostsComeFromTheSealedType() {
        AlertEvent event = single();
        assertEquals("partial", result("partial", event).kind());
        assertEquals(List.of(), new Expired().posts());
        assertEquals(1, result("partial", event).posts().size());
        assertThrows(IllegalArgumentException.class, () -> new Partial(List.of(), "discord_503"));
    }

    @ParameterizedTest
    @CsvSource({"187.5,187.5", "100.0,100.0", "1e16,1e+16", "1.5e-05,1.5e-05", "0.0001,0.0001",
            "1e15,1000000000000000.0", "123456789012345.6,123456789012345.6", "0.1,0.1", "-2.5,-2.5",
            "0.0,0.0", "-0.0,-0.0", "1e-7,1e-07", "1.7976931348623157e308,1.7976931348623157e+308"})
    void floatsPrintAsPythonRepr(double value, String python) {
        assertEquals(python, PostDigest.pythonFloat(value));
    }

    @Test
    void stringsEscapeAsPythonJsonDumps() {
        Object doc = Map.of("b", "é\"\\\n\u0001/\u2028📈", "a", Arrays.asList(1, true, null, 2.5));
        assertEquals("{\"a\":[1,true,null,2.5],\"b\":\"é\\\"\\\\\\n\\u0001/\u2028📈\"}",
                new String(PostDigest.canonicalJson(doc), StandardCharsets.UTF_8));
        assertThrows(IllegalArgumentException.class, () -> PostDigest.canonicalJson(Double.NaN));
        assertThrows(IllegalArgumentException.class, () -> PostDigest.canonicalJson(Instant.EPOCH));
    }

    @Test
    void isoMatchesPythonIsoformat() {
        assertEquals("2026-12-16T15:00:05+00:00", ResultCodec.iso(Instant.parse("2026-12-16T15:00:05Z")));
        assertEquals("2026-12-16T15:00:05.123000+00:00", ResultCodec.iso(Instant.parse("2026-12-16T15:00:05.123Z")));
        assertEquals("2026-12-16T15:00:05.000001+00:00",
                ResultCodec.iso(Instant.parse("2026-12-16T15:00:05.000001999Z")));
    }

    @Test
    void aShadowTwinHashesEqual() {
        Post live = single().posts().getFirst();
        Post shadow = new Post(live.role(), "1", live.content(), live.embeds(), live.components(), live.flags(),
                live.attachment(), "ffffffffffffffffffffffff0", "2");
        assertEquals(PostDigest.of(live), PostDigest.of(shadow));
    }
}
