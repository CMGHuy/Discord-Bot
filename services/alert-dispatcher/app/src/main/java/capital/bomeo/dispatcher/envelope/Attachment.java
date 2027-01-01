package capital.bomeo.dispatcher.envelope;

import java.util.Arrays;
import java.util.Base64;
import java.util.Objects;

/// v276: a chart image carried inline with a post, held once as bytes. Two are equal when their filename
/// and image are.
public final class Attachment {

    private final String filename;
    private final byte[] png;          // null when the base64 text is broken
    private final String brokenBase64;

    private Attachment(String filename, byte[] png, String brokenBase64) {
        if (filename == null || png == null && brokenBase64 == null) {
            throw new IllegalArgumentException("attachment needs a filename and png data");
        }
        this.filename = filename;
        this.png = png;
        this.brokenBase64 = brokenBase64;
    }

    /// Keeps `png` itself, not a copy.
    static Attachment ofPng(String filename, byte[] png) {
        return new Attachment(filename, png, null);
    }

    /// Text that is not base64 is kept, and [#png] throws for it.
    public static Attachment ofBase64(String filename, String pngBase64) {
        byte[] decoded = null;
        String broken = null;
        try {
            decoded = pngBase64 == null ? null : Base64.getDecoder().decode(pngBase64);
        } catch (IllegalArgumentException _) {
            broken = pngBase64;
        }
        return new Attachment(filename, decoded, broken);
    }

    public String filename() {
        return filename;
    }

    /// The image bytes, not to be changed. Throws [IllegalArgumentException] when they were not base64.
    public byte[] png() {
        return png == null ? Base64.getDecoder().decode(brokenBase64) : png;
    }

    @Override
    public boolean equals(Object other) {
        return other instanceof Attachment that && filename.equals(that.filename) && Arrays.equals(png, that.png)
                && Objects.equals(brokenBase64, that.brokenBase64);
    }

    @Override
    public int hashCode() {
        return 31 * Objects.hash(filename, brokenBase64) + Arrays.hashCode(png);
    }

    /// Never the image or its text.
    @Override
    public String toString() {
        return "Attachment[filename=" + filename + "]";
    }
}
