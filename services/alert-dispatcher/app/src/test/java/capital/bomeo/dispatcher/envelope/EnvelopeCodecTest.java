package capital.bomeo.dispatcher.envelope;

import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.params.provider.Arguments.arguments;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Arrays;
import java.util.Base64;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-25: the Java decoder reads exactly what Python's envelope builder wrote.
class EnvelopeCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static byte[] fixture(String rel) {
        try {
            return Files.readAllBytes(FIXTURES.resolve(rel));
        } catch (IOException e) {
            throw new AssertionError(rel, e);
        }
    }

    static byte[] single() {
        return fixture("alert-event/alert-single.json");
    }

    static byte[] mutate(byte[] json, Consumer<ObjectNode> edit) {
        ObjectNode root = (ObjectNode) EnvelopeCodec.MAPPER.readTree(json);
        edit.accept(root);
        return EnvelopeCodec.MAPPER.writeValueAsBytes(root);
    }

    static ObjectNode post0(ObjectNode root) {
        return (ObjectNode) root.get("posts").get(0);
    }

    static Stream<Arguments> fixtures() {
        List<Role> single = List.of(Role.SINGLE);
        return Stream.of(
                arguments("alert-single", Phase.SINGLE, List.of(Role.MIRROR, Role.FULL)),
                arguments("alert-simple", Phase.SIMPLE, List.of(Role.MIRROR)),
                arguments("alert-full", Phase.FULL, List.of(Role.FULL)),
                arguments("trade_closed-single", Phase.SINGLE, single),
                arguments("plan_transition-single", Phase.SINGLE, single),
                arguments("market_shock-single", Phase.SINGLE, single),
                arguments("bear_regime-single", Phase.SINGLE, single),
                arguments("intraday_trend-single", Phase.SINGLE, single));
    }

    @ParameterizedTest
    @MethodSource("fixtures")
    void everyFixtureDecodes(String name, Phase phase, List<Role> roles) {
        AlertEvent event = EnvelopeCodec.decode(fixture("alert-event/" + name + ".json"));
        assertEquals(name.substring(0, name.lastIndexOf('-')), event.kind().wire());
        assertEquals(phase, event.phase());
        assertEquals(roles, event.posts().stream().map(Post::role).toList());
        assertEquals(Instant.parse("2026-12-16T15:00:05Z"), event.handedOffAt());
        assertEquals(event.handedOffAt().plusSeconds(20), event.deadline());
        assertEquals("fixture-lease-token", event.leaseToken());
        assertFalse(event.shadow());
        assertEquals(event.posts().size(), event.posts().stream().map(Post::nonce).distinct().count());
    }

    @Test
    void theRecordKeyIsThePlanIdOrTheKind() {
        AlertEvent alert = EnvelopeCodec.decode(single());
        assertNotNull(alert.planId());
        assertEquals(alert.planId(), alert.recordKey());
        AlertEvent shock = EnvelopeCodec.decode(fixture("alert-event/market_shock-single.json"));
        assertNull(shock.planId());
        assertEquals("market_shock", shock.recordKey());
    }

    @Test
    void theFullAlertCarriesThePngAndTheButtons() {
        Post full = EnvelopeCodec.decode(single()).posts().getLast();
        assertEquals("AAPL_2w.png", full.attachment().filename());
        assertArrayEquals(new byte[] {(byte) 0x89, 'P', 'N', 'G'}, Arrays.copyOf(full.attachment().png(), 4));
        assertFalse(full.components().isEmpty());
        assertFalse(full.embeds().isEmpty());
        assertThrows(UnsupportedOperationException.class, () -> full.embeds().clear());
    }

    /// v276 V276-36b: the image is held once, as bytes. Its base64 text would cost the heap 1.9 MB more per listener.
    @Test
    void theChartIsHeldAsBytesNotDecodedPerCall() {
        Attachment chart = EnvelopeCodec.decode(single()).posts().getLast().attachment();
        assertSame(chart.png(), chart.png());
        String base64 = EnvelopeCodec.MAPPER.readTree(single()).at("/posts/1/attachment/png_base64").stringValue();
        assertArrayEquals(Base64.getDecoder().decode(base64), chart.png());
    }

    @Test
    void aPngKeyAnywhereElseKeepsItsText() {
        byte[] json = mutate(single(), root -> ((ObjectNode) post0(root).withArray("embeds").get(0))
                .putObject("attachment").put("png_base64", "AAAA"));
        Post mirror = EnvelopeCodec.decode(json).posts().getFirst();
        assertEquals(Map.of("png_base64", "AAAA"), mirror.embeds().getFirst().get("attachment"));
    }

    /// The listener retries it and then dead-letters it, so it must decode and only fail when it is read.
    @Test
    void aChartThatIsNotBase64FailsWhenItIsRead() {
        byte[] json = mutate(single(), root -> post0(root).putObject("attachment")
                .put("filename", "c.png").put("png_base64", "%%%"));
        Post mirror = EnvelopeCodec.decode(json).posts().getFirst();
        assertThrows(IllegalArgumentException.class, () -> mirror.attachment().png());
    }

    @Test
    void anEmptyChartAndTrailingContentAreRejected() {
        byte[] empty = mutate(single(), root -> post0(root).putObject("attachment")
                .put("filename", "c.png").put("png_base64", ""));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA,
                assertThrows(InvalidEnvelopeException.class, () -> EnvelopeCodec.decode(empty)).reason());
        byte[] trailing = (new String(single(), StandardCharsets.UTF_8) + " {}").getBytes(StandardCharsets.UTF_8);
        assertEquals(InvalidEnvelopeException.REASON_JSON,
                assertThrows(InvalidEnvelopeException.class, () -> EnvelopeCodec.decode(trailing)).reason());
    }

    @Test
    void snowflakesStayStringsDigitForDigit() {
        JsonNode raw = EnvelopeCodec.MAPPER.readTree(single());
        AlertEvent event = EnvelopeCodec.decode(single());
        for (int i = 0; i < event.posts().size(); i++) {
            assertEquals(raw.get("posts").get(i).get("channel_id").stringValue(), event.posts().get(i).channelId());
        }
        byte[] max = mutate(single(), root -> post0(root).put("channel_id", "18446744073709551615")
                .put("already_posted_message_id", "18446744073709551614"));
        Post first = EnvelopeCodec.decode(max).posts().getFirst();
        assertEquals("18446744073709551615", first.channelId());
        assertEquals("18446744073709551614", first.alreadyPostedMessageId());
        assertTrue(first.alreadyPosted());
    }

    static Stream<Arguments> invalid() {
        return Stream.of(
                arguments("snowflake as a JSON number", (Consumer<ObjectNode>) r -> post0(r).put("channel_id", 123456789012345678L)),
                arguments("message id as a JSON number", (Consumer<ObjectNode>) r -> post0(r).put("already_posted_message_id", 99L)),
                arguments("an order field", (Consumer<ObjectNode>) r -> r.putObject("order").put("side", "buy")),
                arguments("upper-case nonce", (Consumer<ObjectNode>) r -> post0(r).put("nonce", "0123456789ABCDEF012345678")),
                arguments("v273 phase name", (Consumer<ObjectNode>) r -> r.put("phase", "two_phase")),
                arguments("naive timestamp", (Consumer<ObjectNode>) r -> r.put("handed_off_at", "2026-12-16T15:00:05")),
                arguments("missing lease token", (Consumer<ObjectNode>) r -> r.remove("lease_token")));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("invalid")
    void schemaViolationsAreRejected(String label, Consumer<ObjectNode> edit) {
        InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode(mutate(single(), edit)));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, e.reason());
    }

    @Test
    void brokenJsonAndNonObjectsAreRejected() {
        InvalidEnvelopeException json = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode("{\"event_id\":".getBytes(StandardCharsets.UTF_8)));
        assertEquals(InvalidEnvelopeException.REASON_JSON, json.reason());
        InvalidEnvelopeException array = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode("[]".getBytes(StandardCharsets.UTF_8)));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, array.reason());
    }

    @Test
    void aTombstoneAndAnEmptyValueAreNotJson() {
        for (byte[] value : new byte[][] {null, new byte[0]}) {
            InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class, () -> EnvelopeCodec.decode(value));
            assertEquals(InvalidEnvelopeException.REASON_JSON, e.reason());
        }
    }

    /// Every message a logger would print for `thrown`, causes and suppressed included.
    static String chain(Throwable thrown) {
        StringBuilder text = new StringBuilder();
        for (Throwable t = thrown; t != null; t = t.getCause()) {
            text.append(t).append('\n');
            for (Throwable suppressed : t.getSuppressed()) {
                text.append(chain(suppressed));
            }
        }
        return text.toString();
    }

    @Test
    void theJsonErrorNeverQuotesTheRecordAnywhereInItsCauseChain() {
        InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode("{\"a\": s3cretvalue}".getBytes(StandardCharsets.UTF_8)));
        assertFalse(chain(e).contains("s3cret"), chain(e));
        assertTrue(e.getCause().getMessage().contains("byte "), e.getCause().getMessage());
    }

    @Test
    void theSchemaErrorNamesTheRuleButNeverTheRecordsPropertyNames() {
        byte[] bad = mutate(single(), root -> {
            root.put("s3cretRoot", 1);
            post0(root).put("s3cretPost", 2);
        });
        InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class, () -> EnvelopeCodec.decode(bad));
        assertFalse(chain(e).contains("s3cret"), chain(e));
        assertTrue(e.getMessage().contains("additionalProperties"), e.getMessage());
    }

    @Test
    void anImpossibleDateIsASchemaViolationNotACrash() {
        byte[] bad = mutate(single(), r -> r.put("handed_off_at", "2026-13-45T15:00:05Z"));
        InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class, () -> EnvelopeCodec.decode(bad));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, e.reason());
        assertFalse(chain(e).contains("2026-13-45"), chain(e));
    }

    @Test
    void wireNamesRoundTripAndUnknownOnesFail() {
        for (Kind kind : Kind.values()) {
            assertEquals(kind, Kind.fromWire(kind.wire()));
        }
        assertEquals("plan_transition", Kind.PLAN_TRANSITION.wire());
        assertEquals(Role.MIRROR, Role.fromWire("mirror"));
        assertThrows(IllegalArgumentException.class, () -> Phase.fromWire("two_phase"));
    }
}
