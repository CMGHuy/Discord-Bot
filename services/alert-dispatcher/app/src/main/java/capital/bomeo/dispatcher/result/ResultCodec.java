package capital.bomeo.dispatcher.result;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.result.DeliveryResult.Delivered;
import capital.bomeo.dispatcher.result.DeliveryResult.Expired;
import capital.bomeo.dispatcher.result.DeliveryResult.Partial;
import capital.bomeo.dispatcher.result.DeliveryResult.Rejected;
import capital.bomeo.dispatcher.result.DeliveryResult.Retryable;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/// v276: writes `delivery-result.v1` as the Python side would, byte for byte.
public final class ResultCodec {

    private static final DateTimeFormatter SECONDS =
            DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ss", Locale.ROOT).withZone(ZoneOffset.UTC);

    private ResultCodec() {
    }

    /// The canonical bytes of the result of one delivery attempt.
    public static byte[] encode(AlertEvent event, DeliveryResult result, Instant completedAt) {
        Map<String, Object> doc = new TreeMap<>();
        doc.put("schema_version", 1);
        doc.put("event_id", event.eventId());
        doc.put("plan_id", event.planId());
        doc.put("lease_token", event.leaseToken());
        doc.put("shadow", event.shadow());
        doc.put("phase", event.phase().wire());
        doc.put("kind", result.kind());
        doc.put("posts", result.posts().stream().map(ResultCodec::postDoc).toList());
        doc.put("handed_off_at", iso(event.handedOffAt()));
        doc.put("completed_at", iso(completedAt));
        putFailure(doc, result);
        return PostDigest.canonicalJson(doc);
    }

    /// Python's `isoformat()` of a UTC time, truncated to microseconds.
    public static String iso(Instant instant) {
        int micros = instant.getNano() / 1_000;
        String fraction = micros == 0 ? "" : String.format(Locale.ROOT, ".%06d", micros);
        return SECONDS.format(instant) + fraction + "+00:00";
    }

    private static Map<String, Object> postDoc(PostedMessage post) {
        return Map.of("role", post.role().wire(), "channel_id", post.channelId(), "message_id", post.messageId(),
                "acked_at", iso(post.ackedAt()), "digest", post.digest());
    }

    /// The `error`, `retry_after_s` and `reason` of each outcome; expiry always names the deadline.
    private static void putFailure(Map<String, Object> doc, DeliveryResult result) {
        switch (result) {
            case Delivered _ -> putFailure(doc, null, null, null);
            case Partial(List<PostedMessage> _, String error) -> putFailure(doc, error, null, null);
            case Retryable(String error, Duration after) -> putFailure(doc, error, after, null);
            case Expired _ -> putFailure(doc, null, null, DeliveryResult.REASON_DEADLINE);
            case Rejected(List<PostedMessage> _, String error, String reason) -> putFailure(doc, error, null, reason);
        }
    }

    private static void putFailure(Map<String, Object> doc, String error, Duration retryAfter, String reason) {
        doc.put("error", error);
        doc.put("retry_after_s", retryAfter == null ? null : retryAfter.toNanos() / 1e9);
        doc.put("reason", reason);
    }
}
