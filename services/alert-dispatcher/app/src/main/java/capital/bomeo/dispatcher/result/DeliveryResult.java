package capital.bomeo.dispatcher.result;

import java.time.Duration;
import java.util.List;

/// v276: how one delivery attempt of an alert event ended. Errors are short
/// literals such as `discord_503`, never anything read from the record.
public sealed interface DeliveryResult {

    /// `reason` of a rejection: the event's deadline passed.
    String REASON_DEADLINE = "deadline_passed";

    /// `reason` of a rejection: Discord refused the request.
    String REASON_DISCORD_4XX = "discord_4xx";

    /// The `error` literal for a Discord HTTP status.
    static String discordError(int status) {
        return "discord_" + status;
    }

    /// The wire name of this outcome.
    default String kind() {
        return switch (this) {
            case Delivered _ -> "delivered";
            case Partial _ -> "partial";
            case Retryable _ -> "retryable";
            case Expired _ -> "expired";
            case Rejected _ -> "rejected";
        };
    }

    /// The messages that landed; empty when nothing did.
    default List<PostedMessage> posts() {
        return List.of();
    }

    /// v276: every post landed.
    record Delivered(List<PostedMessage> posts) implements DeliveryResult {

        /// Takes an unmodifiable copy of the posts.
        public Delivered {
            posts = List.copyOf(posts);
        }
    }

    /// v276: some posts landed before an error.
    record Partial(List<PostedMessage> posts, String error) implements DeliveryResult {

        /// Takes an unmodifiable copy of the posts, of which there is at least one.
        public Partial {
            posts = List.copyOf(posts);
            if (posts.isEmpty()) {
                throw new IllegalArgumentException("a partial result needs at least one post");
            }
        }
    }

    /// v276: nothing landed and another attempt may succeed. `retryAfter` is nullable.
    record Retryable(String error, Duration retryAfter) implements DeliveryResult {
    }

    /// v276: the deadline passed before anything was posted.
    record Expired() implements DeliveryResult {
    }

    /// v276: retrying cannot help, though posts may have landed first. `error` and `reason` are nullable.
    record Rejected(List<PostedMessage> posts, String error, String reason) implements DeliveryResult {

        /// Takes an unmodifiable copy of the posts.
        public Rejected {
            posts = List.copyOf(posts);
        }

        /// A rejection before anything landed.
        public Rejected(String error, String reason) {
            this(List.of(), error, reason);
        }
    }
}
