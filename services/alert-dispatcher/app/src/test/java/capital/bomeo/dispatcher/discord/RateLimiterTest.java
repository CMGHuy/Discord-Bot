package capital.bomeo.dispatcher.discord;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.discord.RateLimiter.RateLimitHeaders;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.Test;

/// v276 V276-27: seed buckets, named buckets, 429s and the global block, on a clock the test moves.
class RateLimiterTest {

    static final class MutableClock extends Clock {
        private Instant now = Instant.parse("2026-12-16T15:00:00Z");

        void advance(Duration by) {
            now = now.plus(by);
        }

        @Override
        public Instant instant() {
            return now;
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }
    }

    private static final String ROUTE = RateLimiter.CREATE_MESSAGE;
    private static final String OTHER_ROUTE = "PATCH /channels/{channel.id}/messages/{message.id}";
    private static final String A = "111111111111111111";
    private static final String B = "222222222222222222";

    private final MutableClock clock = new MutableClock();
    private final RateLimiter limiter = new RateLimiter(clock);

    static RateLimitHeaders window(String bucket, int remaining, Duration resetAfter) {
        return new RateLimitHeaders(bucket, remaining, resetAfter, null, false);
    }

    @Test
    void anUnknownRouteSendsAtOnce() {
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void seedBucketsArePerRouteAndChannel() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(2)));
        assertEquals(Duration.ofSeconds(2), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ZERO, limiter.waitFor(OTHER_ROUTE, A));
        clock.advance(Duration.ofSeconds(2));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void aZeroWaitReservesOneRequest() {
        limiter.observe(ROUTE, A, window(null, 2, Duration.ofSeconds(1)));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));   // a wait reserves nothing
    }

    @Test
    void aNamedBucketReplacesTheSeedAndIsShared() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(5)));
        limiter.observe(ROUTE, A, window("abc", 1, Duration.ofSeconds(1)));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));
        limiter.observe(OTHER_ROUTE, A, new RateLimitHeaders("abc", null, null, null, false));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(OTHER_ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
    }

    @Test
    void aRoute429BlocksThatChannelForRetryAfter() {
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofMillis(1500), false));
        assertEquals(Duration.ofMillis(1500), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        clock.advance(Duration.ofMillis(1500));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void aGlobal429BlocksEverySendUntilItsReset() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(6)));
        limiter.observe(ROUTE, B, new RateLimitHeaders(null, null, null, Duration.ofSeconds(4), true));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(OTHER_ROUTE, "333333333333333333"));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, A));   // the global block first
        clock.advance(Duration.ofSeconds(4));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ofSeconds(2), limiter.waitFor(ROUTE, A));   // then the bucket's own reset
    }

    @Test
    void aShorterGlobalNeverShortensALongerOne() {
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofSeconds(4), true));
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofSeconds(1), true));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, A));
    }

    @Test
    void headersParseAndMalformedValuesBecomeNull() {
        Map<String, String> ok = Map.of("X-RateLimit-Bucket", "abc", "X-RateLimit-Remaining", "4",
                "X-RateLimit-Reset-After", "1.25", "Retry-After", "2", "X-RateLimit-Scope", "global");
        assertEquals(new RateLimitHeaders("abc", 4, Duration.ofMillis(1250), Duration.ofSeconds(2), true),
                RateLimitHeaders.parse(ok::get));
        assertTrue(RateLimitHeaders.parse(Map.of("X-RateLimit-Global", "True")::get).global());
        Map<String, String> bad = Map.of("X-RateLimit-Remaining", "many", "X-RateLimit-Reset-After", "-1",
                "Retry-After", "soon");
        assertEquals(RateLimitHeaders.NONE, RateLimitHeaders.parse(bad::get));
        assertEquals(RateLimitHeaders.NONE, RateLimitHeaders.parse(name -> null));
        assertNull(RateLimitHeaders.parse(Map.of("X-RateLimit-Remaining", "-1")::get).remaining());
        for (String notFinite : List.of("NaN", "Infinity")) {
            RateLimitHeaders parsed = RateLimitHeaders.parse(
                    Map.of("Retry-After", notFinite, "X-RateLimit-Reset-After", notFinite)::get);
            assertNull(parsed.retryAfter(), notFinite);
            assertNull(parsed.resetAfter(), notFinite);
        }
    }

    @Test
    void concurrentSendsNeverOverdrawABucket() throws Exception {
        limiter.observe(ROUTE, A, window(null, 150, Duration.ofSeconds(10)));
        List<Future<Integer>> sends = new ArrayList<>();
        try (ExecutorService threads = Executors.newVirtualThreadPerTaskExecutor()) {
            for (int t = 0; t < 3; t++) {
                sends.add(threads.submit(() -> {
                    int granted = 0;
                    for (int i = 0; i < 100; i++) {
                        granted += limiter.waitFor(ROUTE, A).isZero() ? 1 : 0;
                    }
                    return granted;
                }));
            }
        }
        int total = 0;
        for (Future<Integer> send : sends) {
            total += send.get();
        }
        assertEquals(150, total);
    }
}
