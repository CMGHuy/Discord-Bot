package capital.bomeo.dispatcher.envelope;

import java.time.Instant;
import java.util.List;

/// v276: one `alert-event.v1` envelope. `planId` and `analysedAt` are nullable.
public record AlertEvent(
        int schemaVersion,
        String eventId,
        Kind kind,
        String planId,
        String leaseToken,
        Instant deadline,
        Instant queuedAt,
        Instant analysedAt,
        Instant handedOffAt,
        boolean shadow,
        Phase phase,
        List<Post> posts) {

    private static final int MAX_POSTS = 3;

    /// Holds an unmodifiable list of one to three posts.
    public AlertEvent {
        if (posts == null || posts.isEmpty() || posts.size() > MAX_POSTS) {
            throw new IllegalArgumentException("an alert event carries 1 to " + MAX_POSTS + " posts");
        }
        posts = List.copyOf(posts);
    }

    /// The Kafka record key: the plan, or the kind for events without one.
    public String recordKey() {
        return planId != null ? planId : kind.wire();
    }
}
