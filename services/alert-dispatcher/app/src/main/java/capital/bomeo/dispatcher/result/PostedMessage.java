package capital.bomeo.dispatcher.result;

import capital.bomeo.dispatcher.envelope.Role;
import java.time.Instant;
import java.util.regex.Pattern;

/// v276: one Discord message that was created, with the digest of what was sent.
public record PostedMessage(Role role, String channelId, String messageId, Instant ackedAt, String digest) {

    private static final Pattern SNOWFLAKE = Pattern.compile("\\d{1,20}");

    private static final Pattern SHA256 = Pattern.compile("[0-9a-f]{64}");

    /// Every part is required; the ids and the digest must be well formed.
    public PostedMessage {
        if (role == null || ackedAt == null) {
            throw new IllegalArgumentException("posted message needs a role and an ack time");
        }
        require(SNOWFLAKE, channelId, "channel id is not a snowflake");
        require(SNOWFLAKE, messageId, "message id is not a snowflake");
        require(SHA256, digest, "digest is not a lowercase SHA-256");
    }

    private static void require(Pattern shape, String value, String problem) {
        if (value == null || !shape.matcher(value).matches()) {
            throw new IllegalArgumentException(problem);
        }
    }
}
