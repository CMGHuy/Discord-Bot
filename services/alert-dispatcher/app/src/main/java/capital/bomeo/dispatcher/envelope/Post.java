package capital.bomeo.dispatcher.envelope;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/// v276: one Discord message to send. `content`, `components`, `attachment` and
/// `alreadyPostedMessageId` are nullable; snowflakes stay strings.
public record Post(
        Role role,
        String channelId,
        String content,
        List<Map<String, Object>> embeds,
        List<Map<String, Object>> components,
        int flags,
        Attachment attachment,
        String nonce,
        String alreadyPostedMessageId) {

    /// Discord's "suppress notifications" message flag.
    public static final int SILENT_FLAG = 4096;

    private static final Pattern SNOWFLAKE = Pattern.compile("\\d{1,20}");

    /// Checks the required parts and takes unmodifiable copies of the lists.
    public Post {
        if (role == null || channelId == null || embeds == null || nonce == null) {
            throw new IllegalArgumentException("post needs a role, channel id, embeds and nonce");
        }
        if (!SNOWFLAKE.matcher(channelId).matches()) {
            throw new IllegalArgumentException("channel id is not a snowflake");
        }
        embeds = frozen(embeds);
        components = components == null ? null : frozen(components);
    }

    /// Whether Discord should deliver this without a notification.
    public boolean silent() {
        return (flags & SILENT_FLAG) != 0;
    }

    /// Whether an earlier attempt already created the message.
    public boolean alreadyPosted() {
        return alreadyPostedMessageId != null;
    }

    private static <T> List<T> frozen(List<T> items) {
        return Collections.unmodifiableList(new ArrayList<>(items));
    }
}
