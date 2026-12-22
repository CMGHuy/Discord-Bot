package capital.bomeo.dispatcher.envelope;

import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.params.provider.Arguments.arguments;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;
import java.util.HexFormat;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;

/// v276 V276-26: the same keys and signatures as swingbot/core/infra/envelope_signing.py.
class EnvelopeVerifierTest {

    private static final HexFormat HEX = HexFormat.of();
    private static final byte[] IKM = HEX.parseHex("0b".repeat(22));
    private static final byte[] VALUE = "{\"a\":1}".getBytes(StandardCharsets.UTF_8);
    private static final String KEY_TEST_SECRET = "657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0";
    private static final String SIG_TEST_SECRET = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390";
    private static final String SIG_OLD_SECRET = "b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8";
    private static final Path SIGNED = Path.of(System.getProperty("contracts.dir"),
            "fixtures", "signed", "alert-event.signed.json");

    @Test
    void rfc5869Case3NoSaltNoInfo() {
        assertEquals("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8",
                HEX.formatHex(EnvelopeVerifier.hkdf(IKM, null, new byte[0], 42)));
    }

    @Test
    void rfc5869Case1WithSaltAndInfo() {
        byte[] okm = EnvelopeVerifier.hkdf(IKM, HEX.parseHex("000102030405060708090a0b0c"),
                HEX.parseHex("f0f1f2f3f4f5f6f7f8f9"), 42);
        assertEquals("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865",
                HEX.formatHex(okm));
    }

    @Test
    void noSaltEqualsTheZeroFilledDefault() {
        byte[] info = "x".getBytes(StandardCharsets.UTF_8);
        assertArrayEquals(EnvelopeVerifier.hkdf(IKM, new byte[32], info, 32), EnvelopeVerifier.hkdf(IKM, null, info, 32));
    }

    @Test
    void theTopicKeyAndSignaturesArePythons() {
        assertEquals(KEY_TEST_SECRET, HEX.formatHex(EnvelopeVerifier.topicKey("test-secret")));
        assertEquals(SIG_TEST_SECRET, EnvelopeVerifier.sign(VALUE, "test-secret"));
        assertEquals(SIG_OLD_SECRET, EnvelopeVerifier.sign(VALUE, "old-secret"));
        assertEquals("x-sig", EnvelopeVerifier.SIG_HEADER);
        assertThrows(IllegalArgumentException.class, () -> EnvelopeVerifier.sign(VALUE, ""));
    }

    @Test
    void theCurrentOrThePreviousSecretVerifies() {
        EnvelopeVerifier rotating = new EnvelopeVerifier("test-secret", "old-secret");
        assertTrue(rotating.verify(VALUE, SIG_TEST_SECRET));
        assertTrue(rotating.verify(VALUE, SIG_OLD_SECRET));
        assertTrue(rotating.hasSecret());
    }

    static Stream<Arguments> rejected() {
        String nonAscii = SIG_TEST_SECRET.substring(0, 63) + "é";
        return Stream.of(
                arguments("tampered value", "{\"a\":2}", SIG_TEST_SECRET, "test-secret", null),
                arguments("wrong key", "{\"a\":1}", SIG_TEST_SECRET, "wrong-key", null),
                arguments("previous cleared", "{\"a\":1}", SIG_OLD_SECRET, "test-secret", ""),
                arguments("header missing", "{\"a\":1}", null, "test-secret", null),
                arguments("header empty", "{\"a\":1}", "", "test-secret", null),
                arguments("upper-case hex", "{\"a\":1}", SIG_TEST_SECRET.toUpperCase(), "test-secret", null),
                arguments("non-ASCII header", "{\"a\":1}", nonAscii, "test-secret", null),
                arguments("truncated", "{\"a\":1}", SIG_TEST_SECRET.substring(1), "test-secret", null),
                arguments("no secret configured", "{\"a\":1}", SIG_TEST_SECRET, null, null),
                arguments("only empty secrets", "{\"a\":1}", SIG_TEST_SECRET, "", ""));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("rejected")
    void rejects(String label, String value, String signature, String secret, String previous) {
        assertFalse(new EnvelopeVerifier(secret, previous).verify(value.getBytes(StandardCharsets.UTF_8), signature));
    }

    @Test
    void noSecretMeansNoTrust() {
        assertFalse(new EnvelopeVerifier("", null).hasSecret());
    }

    @Test
    void theSharedSignedFixtureVerifies() throws IOException {
        JsonNode signed = EnvelopeCodec.MAPPER.readTree(Files.readAllBytes(SIGNED));
        String secret = signed.get("secret").stringValue();
        byte[] value = Base64.getDecoder().decode(signed.get("value_b64").stringValue());
        String sig = signed.get("x-sig").stringValue();

        assertEquals(signed.get("key_hex").stringValue(), HEX.formatHex(EnvelopeVerifier.topicKey(secret)));
        assertEquals(sig, EnvelopeVerifier.sign(value, secret));
        EnvelopeVerifier verifier = new EnvelopeVerifier(secret, null);
        assertTrue(verifier.verify(value, sig));

        byte[] flipped = value.clone();
        flipped[flipped.length / 2] ^= 1;
        assertFalse(verifier.verify(flipped, sig));
        assertFalse(new EnvelopeVerifier("not-" + secret, null).verify(value, sig));

        AlertEvent fromSigned = EnvelopeCodec.decode(value);
        AlertEvent fromFixture = EnvelopeCodec.decode(Files.readAllBytes(
                SIGNED.getParent().resolveSibling("alert-event").resolve("alert-single.json")));
        assertEquals(fromFixture, fromSigned);
    }
}
