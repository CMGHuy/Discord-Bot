package capital.bomeo.dispatcher.discord;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
import java.util.Map;
import java.util.function.Function;

/// Discord's rate limits as the last responses reported them. It never sleeps itself: the caller
/// waits for whatever [#waitFor] returns and asks again.
///
/// A request is limited under a seed key, one per `(route, channel_id)`, until a response names the
/// route's bucket; from then on the state is per `(bucket, channel_id)`, shared by every route that
/// reports that bucket. A global 429 blocks every send until its reset.
public final class RateLimiter {

    static final String CREATE_MESSAGE = "POST /channels/{channel.id}/messages";

    /// The rate limit headers of one response; every component but `global` is null when absent.
    public record RateLimitHeaders(String bucket, Integer remaining, Duration resetAfter, Duration retryAfter,
            boolean global) {

        static final RateLimitHeaders NONE = new RateLimitHeaders(null, null, null, null, false);

        /// Reads the headers through `header`, which returns null for an absent one. Never throws:
        /// a malformed or negative number becomes null.
        static RateLimitHeaders parse(Function<String, String> header) {
            boolean global = "true".equalsIgnoreCase(header.apply("X-RateLimit-Global"))
                    || "global".equals(header.apply("X-RateLimit-Scope"));
            return new RateLimitHeaders(header.apply("X-RateLimit-Bucket"),
                    parseCount(header.apply("X-RateLimit-Remaining")),
                    parseSeconds(header.apply("X-RateLimit-Reset-After")),
                    parseSeconds(header.apply("Retry-After")),
                    global);
        }

        private static Integer parseCount(String value) {
            if (value == null) {
                return null;
            }
            try {
                int count = Integer.parseInt(value);
                return count < 0 ? null : count;
            } catch (NumberFormatException e) {
                return null;
            }
        }

        private static Duration parseSeconds(String value) {
            if (value == null) {
                return null;
            }
            try {
                double seconds = Double.parseDouble(value);
                if (!Double.isFinite(seconds) || seconds < 0) {
                    return null;
                }
                return Duration.ofNanos(Math.round(seconds * 1e9));
            } catch (NumberFormatException e) {
                return null;
            }
        }
    }

    private static final class Window {
        private int remaining;
        private final Instant resetAt;

        private Window(int remaining, Instant resetAt) {
            this.remaining = remaining;
            this.resetAt = resetAt;
        }
    }

    private final Clock clock;
    private final Map<String, String> routeBuckets = new HashMap<>();
    private final Map<String, Window> windows = new HashMap<>();
    private Instant globalUntil = Instant.MIN;

    public RateLimiter(Clock clock) {
        this.clock = clock;
    }

    /// Zero means "send now" and reserves one request from the bucket. A non-zero wait reserves
    /// nothing.
    public synchronized Duration waitFor(String route, String channelId) {
        Instant now = clock.instant();
        if (globalUntil.isAfter(now)) {
            return Duration.between(now, globalUntil);
        }
        return remainingWait(now, key(route, channelId));
    }

    /// Records what a response said about the request's bucket.
    public synchronized void observe(String route, String channelId, RateLimitHeaders headers) {
        Instant now = clock.instant();
        if (headers.bucket() != null) {
            routeBuckets.put(route, headers.bucket());
            windows.remove(seedKey(route, channelId));
        }
        if (headers.global() && headers.retryAfter() != null) {
            blockEverythingUntil(now.plus(headers.retryAfter()));
        } else if (headers.retryAfter() != null) {
            windows.put(key(route, channelId), new Window(0, now.plus(headers.retryAfter())));
        } else if (headers.remaining() != null && headers.resetAfter() != null) {
            windows.put(key(route, channelId), new Window(headers.remaining(), now.plus(headers.resetAfter())));
        }
    }

    private void blockEverythingUntil(Instant until) {
        if (until.isAfter(globalUntil)) {
            globalUntil = until;
        }
    }

    private Duration remainingWait(Instant now, String key) {
        Window window = windows.get(key);
        if (window == null || !window.resetAt.isAfter(now)) {
            windows.remove(key);
            return Duration.ZERO;
        }
        if (window.remaining > 0) {
            window.remaining--;
            return Duration.ZERO;
        }
        return Duration.between(now, window.resetAt);
    }

    private String key(String route, String channelId) {
        String bucket = routeBuckets.get(route);
        return bucket == null ? seedKey(route, channelId) : bucket + "|" + channelId;
    }

    private static String seedKey(String route, String channelId) {
        return route + "|" + channelId;
    }
}
