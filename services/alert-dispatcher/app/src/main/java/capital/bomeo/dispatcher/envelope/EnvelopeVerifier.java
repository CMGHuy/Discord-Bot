package capital.bomeo.dispatcher.envelope;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;
import java.util.stream.Stream;
import javax.crypto.KDF;
import javax.crypto.Mac;
import javax.crypto.spec.HKDFParameterSpec;
import javax.crypto.spec.SecretKeySpec;

/// Verifies the signature of an alert envelope, as swingbot/core/infra/envelope_signing.py signs it.
///
/// What is signed: the exact value bytes of the `alerts.v1` record.
/// The signature is the lower-case hex HMAC-SHA256 of those bytes under the topic key:
/// HKDF-SHA256 of the UTF-8 secret, no salt, info `alerts.v1`, 32 bytes.
///
/// Rotation: the current secret is tried first, then `ALERT_SIGNING_SECRET_PREVIOUS`.
/// A null or empty secret is skipped. No secret, key or signature is ever logged.
public final class EnvelopeVerifier {

    public static final String SIG_HEADER = "x-sig";
    public static final String INFO = "alerts.v1";
    public static final int KEY_BYTES = 32;

    private static final String MAC_ALGORITHM = "HmacSHA256";

    private final List<byte[]> keys;

    public EnvelopeVerifier(String secret, String previousSecret) {
        keys = Stream.of(secret, previousSecret)
                .filter(s -> s != null && !s.isEmpty())
                .map(EnvelopeVerifier::topicKey)
                .toList();
    }

    /// True iff `signatureHex` is the signature of `value` under any configured secret.
    public boolean verify(byte[] value, String signatureHex) {
        if (signatureHex == null || signatureHex.isEmpty() || keys.isEmpty()) {
            return false;
        }
        byte[] given = signatureHex.getBytes(StandardCharsets.UTF_8);
        for (byte[] key : keys) {
            if (MessageDigest.isEqual(hmacHex(key, value).getBytes(StandardCharsets.US_ASCII), given)) {
                return true;
            }
        }
        return false;
    }

    public boolean hasSecret() {
        return !keys.isEmpty();
    }

    public static byte[] topicKey(String secret) {
        return hkdf(secret.getBytes(StandardCharsets.UTF_8), null,
                INFO.getBytes(StandardCharsets.UTF_8), KEY_BYTES);
    }

    public static String sign(byte[] value, String secret) {
        if (secret == null || secret.isEmpty()) {
            throw new IllegalArgumentException("signing secret is empty");
        }
        return hmacHex(topicKey(secret), value);
    }

    /// RFC 5869 extract-and-expand; a null or empty salt means the RFC's zero-filled one.
    static byte[] hkdf(byte[] ikm, byte[] salt, byte[] info, int length) {
        HKDFParameterSpec.Builder extract = HKDFParameterSpec.ofExtract().addIKM(ikm);
        if (salt != null && salt.length > 0) {
            extract.addSalt(salt);
        }
        try {
            return KDF.getInstance("HKDF-SHA256").deriveData(extract.thenExpand(info, length));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("HKDF-SHA256 is unavailable", e);
        }
    }

    private static String hmacHex(byte[] key, byte[] value) {
        try {
            Mac mac = Mac.getInstance(MAC_ALGORITHM);
            mac.init(new SecretKeySpec(key, MAC_ALGORITHM));
            return HexFormat.of().formatHex(mac.doFinal(value));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("HmacSHA256 is unavailable", e);
        }
    }
}
