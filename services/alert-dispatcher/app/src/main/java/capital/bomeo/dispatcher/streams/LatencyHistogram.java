package capital.bomeo.dispatcher.streams;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/// v276: fixed-bucket hand-off-to-ack latencies in milliseconds. Unlike percentiles, histograms merge
/// exactly, so a percentile over a span always comes from the merged histogram.
///
/// `counts` has one bucket per bound in `BOUNDS_MS` plus a last one for everything above it; `max` is the
/// largest latency recorded.
public record LatencyHistogram(List<Long> counts, long max) {

    /// Inclusive upper bounds of the buckets.
    static final List<Long> BOUNDS_MS =
            List.of(100L, 250L, 500L, 1000L, 2000L, 5000L, 8000L, 15000L, 30000L);

    /// Requires one non-negative count per bucket and takes an unmodifiable copy.
    public LatencyHistogram {
        counts = List.copyOf(counts);
        if (counts.size() != BOUNDS_MS.size() + 1) {
            throw new IllegalArgumentException("one count per bucket is required");
        }
        if (max < 0 || counts.stream().anyMatch(count -> count < 0)) {
            throw new IllegalArgumentException("counts and max must not be negative");
        }
    }

    /// No latencies yet.
    static LatencyHistogram empty() {
        return new LatencyHistogram(Collections.nCopies(BOUNDS_MS.size() + 1, 0L), 0);
    }

    /// This histogram plus one latency; a negative one counts as 0.
    LatencyHistogram record(long ms) {
        long latency = Math.max(0, ms);
        List<Long> next = new ArrayList<>(counts);
        int bucket = bucket(latency);
        next.set(bucket, next.get(bucket) + 1);
        return new LatencyHistogram(next, Math.max(max, latency));
    }

    /// Both histograms' latencies.
    LatencyHistogram merge(LatencyHistogram other) {
        List<Long> sum = new ArrayList<>(counts);
        for (int i = 0; i < sum.size(); i++) {
            sum.set(i, sum.get(i) + other.counts.get(i));
        }
        return new LatencyHistogram(sum, Math.max(max, other.max));
    }

    /// The number of latencies recorded.
    long total() {
        return counts.stream().mapToLong(Long::longValue).sum();
    }

    /// The upper bound of the bucket holding the `p` percentile, capped at `max`; null when empty.
    public Long percentile(double p) {
        if (!(p > 0 && p <= 1)) {
            throw new IllegalArgumentException("percentile must be in (0, 1]");
        }
        long rank = (long) Math.ceil(p * total());
        if (rank == 0) {
            return null;
        }
        int bucket = 0;
        long running = counts.get(0);
        while (running < rank) {
            running += counts.get(++bucket);
        }
        return bucket < BOUNDS_MS.size() ? Math.min(BOUNDS_MS.get(bucket), max) : max;
    }

    private static int bucket(long ms) {
        int bucket = 0;
        while (bucket < BOUNDS_MS.size() && ms > BOUNDS_MS.get(bucket)) {
            bucket++;
        }
        return bucket;
    }
}
