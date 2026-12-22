package capital.bomeo.dispatcher.result;

import capital.bomeo.dispatcher.envelope.Attachment;
import capital.bomeo.dispatcher.envelope.Post;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/// v276: the canonical JSON and post digest of the Python publisher, byte for byte
/// (`json.dumps` with sorted keys, compact separators and `ensure_ascii=False`).
public final class PostDigest {

    private PostDigest() {
    }

    /// SHA-256 of what Discord receives, so a shadow post and its live twin match.
    public static String of(Post post) {
        Map<String, Object> doc = new TreeMap<>();
        doc.put("attachment", attachmentDoc(post.attachment()));
        doc.put("components", post.components());
        doc.put("content", post.content());
        doc.put("embeds", post.embeds());
        doc.put("flags", post.flags());
        return sha256Hex(canonicalJson(doc));
    }

    /// The canonical UTF-8 bytes of maps, lists, strings, booleans, numbers and null.
    public static byte[] canonicalJson(Object value) {
        StringBuilder out = new StringBuilder();
        write(out, value);
        return out.toString().getBytes(StandardCharsets.UTF_8);
    }

    /// A finite double as Python's `repr` prints it.
    public static String pythonFloat(double value) {
        if (!Double.isFinite(value)) {
            throw new IllegalArgumentException("canonical JSON has no non-finite numbers");
        }
        String sign = Double.doubleToRawLongBits(value) < 0 ? "-" : "";
        if (value == 0) {
            return sign + "0.0";
        }
        BigDecimal shortest = new BigDecimal(Double.toString(Math.abs(value))).stripTrailingZeros();
        String digits = shortest.unscaledValue().toString();
        int exponent = digits.length() - 1 - shortest.scale();
        if (exponent >= -4 && exponent < 16) {
            return sign + positional(shortest);
        }
        return sign + scientific(digits, exponent);
    }

    /// Lowercase hex SHA-256.
    public static String sha256Hex(byte[] bytes) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is unavailable", e);
        }
    }

    private static Map<String, Object> attachmentDoc(Attachment attachment) {
        if (attachment == null) {
            return null;
        }
        return Map.of("filename", attachment.filename(), "sha256", sha256Hex(attachment.png()));
    }

    private static String positional(BigDecimal number) {
        String plain = number.toPlainString();
        return plain.contains(".") ? plain : plain + ".0";
    }

    private static String scientific(String digits, int exponent) {
        String mantissa = digits.length() == 1 ? digits : digits.charAt(0) + "." + digits.substring(1);
        String sign = exponent < 0 ? "-" : "+";
        int magnitude = Math.abs(exponent);
        return mantissa + "e" + sign + (magnitude < 10 ? "0" : "") + magnitude;
    }

    private static void write(StringBuilder out, Object value) {
        switch (value) {
            case null -> out.append("null");
            case Boolean flag -> out.append(flag.booleanValue());
            case Integer number -> out.append(number.intValue());
            case Long number -> out.append(number.longValue());
            case BigInteger number -> out.append(number);
            case Double number -> out.append(pythonFloat(number));
            case Float number -> out.append(pythonFloat(number.doubleValue()));
            case String text -> writeString(out, text);
            case List<?> items -> writeList(out, items);
            case Map<?, ?> entries -> writeMap(out, entries);
            default -> throw new IllegalArgumentException(
                    "canonical JSON cannot hold a " + value.getClass().getSimpleName());
        }
    }

    private static void writeList(StringBuilder out, List<?> items) {
        out.append('[');
        String separator = "";
        for (Object item : items) {
            out.append(separator);
            write(out, item);
            separator = ",";
        }
        out.append(']');
    }

    private static void writeMap(StringBuilder out, Map<?, ?> entries) {
        out.append('{');
        String separator = "";
        for (Map.Entry<String, Object> entry : sorted(entries).entrySet()) {
            out.append(separator);
            writeString(out, entry.getKey());
            out.append(':');
            write(out, entry.getValue());
            separator = ",";
        }
        out.append('}');
    }

    private static Map<String, Object> sorted(Map<?, ?> entries) {
        Map<String, Object> byKey = new TreeMap<>();
        for (Map.Entry<?, ?> entry : entries.entrySet()) {
            if (!(entry.getKey() instanceof String key)) {
                throw new IllegalArgumentException("canonical JSON keys are strings");
            }
            byKey.put(key, entry.getValue());
        }
        return byKey;
    }

    private static void writeString(StringBuilder out, String text) {
        out.append('"');
        for (int i = 0; i < text.length(); i++) {
            writeChar(out, text.charAt(i));
        }
        out.append('"');
    }

    private static void writeChar(StringBuilder out, char c) {
        switch (c) {
            case '"' -> out.append("\\\"");
            case '\\' -> out.append("\\\\");
            case '\n' -> out.append("\\n");
            case '\r' -> out.append("\\r");
            case '\t' -> out.append("\\t");
            case '\b' -> out.append("\\b");
            case '\f' -> out.append("\\f");
            default -> writeLiteral(out, c);
        }
    }

    private static void writeLiteral(StringBuilder out, char c) {
        if (c < 0x20) {
            out.append(String.format("\\u%04x", (int) c));
        } else {
            out.append(c);
        }
    }
}
