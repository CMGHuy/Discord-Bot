package capital.bomeo.dispatcher.envelope;

import java.util.Base64;
import java.util.Objects;

/// v276: a chart image carried inline with a post.
public record Attachment(String filename, String pngBase64) {

    /// Both parts are required.
    public Attachment {
        if (filename == null || pngBase64 == null) {
            throw new IllegalArgumentException("attachment needs a filename and png data");
        }
    }

    /// The decoded image bytes.
    public byte[] png() {
        return Base64.getDecoder().decode(pngBase64);
    }
}
