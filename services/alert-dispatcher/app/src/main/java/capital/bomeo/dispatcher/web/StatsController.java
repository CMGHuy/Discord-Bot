package capital.bomeo.dispatcher.web;

import capital.bomeo.dispatcher.streams.DeliveryStats;
import capital.bomeo.dispatcher.streams.LatencyHistogram;
import capital.bomeo.dispatcher.streams.StreamsTopology;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Supplier;
import java.util.stream.Gatherers;
import org.apache.kafka.streams.state.QueryableStoreTypes;
import org.apache.kafka.streams.state.ReadOnlyWindowStore;
import org.apache.kafka.streams.state.WindowStoreIterator;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/// v276: `GET /stats/delivery?minutes=N`, an interactive query over the one-minute delivery windows.
///
/// The bot's ops watch (`ops_watch_dispatcher.py`) reads `window_minutes`, `started_at`,
/// `counts.rejected`, `p95_ms` and `p99_ms`: keep those keys.
@RestController
public class StatsController {

    static final int DEFAULT_MINUTES = 5;
    /// The window store keeps 24 h.
    static final int MAX_MINUTES = 1440;
    static final int MOVING_MINUTES = 5;

    private static final Duration MINUTE = Duration.ofMinutes(1);
    private static final List<String> ROLES = List.of("mirror", "full", "single");

    private final Supplier<ReadOnlyWindowStore<String, DeliveryStats>> store;
    private final Clock clock;
    private final Instant startedAt;

    /// Reads the running topology's store.
    @Autowired
    public StatsController(StreamsBuilderFactoryBean streams, Clock clock) {
        this(() -> StoreUnavailableAdvice.store(
                streams, StreamsTopology.STATS_STORE, QueryableStoreTypes.windowStore()),
                clock, StoreUnavailableAdvice.processStart());
    }

    StatsController(Supplier<ReadOnlyWindowStore<String, DeliveryStats>> store, Clock clock, Instant startedAt) {
        this.store = store;
        this.clock = clock;
        this.startedAt = startedAt;
    }

    /// Counts and latency percentiles over the last `minutes` whole minutes, the open one included.
    @GetMapping("/stats/delivery")
    ResponseEntity<Map<String, Object>> delivery(
            @RequestParam(name = "minutes", defaultValue = "" + DEFAULT_MINUTES) int minutes) {
        if (minutes < 1 || minutes > MAX_MINUTES) {
            return ResponseEntity.badRequest()
                    .body(Map.of("error", "minutes must be between 1 and " + MAX_MINUTES));
        }
        Instant now = clock.instant();
        List<DeliveryStats> span = span(now, minutes);
        DeliveryStats total = span.stream().reduce(DeliveryStats::merge).orElseThrow();
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("window_minutes", minutes);
        body.put("from", span.getFirst().windowStart().toString());
        body.put("to", now.toString());
        body.put("started_at", startedAt.toString());
        body.put("counts", counts(total));
        body.putAll(percentiles(total.latency()));
        body.put("by_role", byRole(total));
        body.put("moving_p95_ms", moving(span));
        return ResponseEntity.ok(body);
    }

    /// One entry per minute of the span, oldest first; a minute without a window is empty.
    private List<DeliveryStats> span(Instant now, int minutes) {
        Instant last = now.truncatedTo(ChronoUnit.MINUTES);
        Instant first = last.minus(MINUTE.multipliedBy(minutes - 1L));
        Map<Instant, DeliveryStats> found = new HashMap<>();
        try (WindowStoreIterator<DeliveryStats> windows =
                store.get().fetch(StreamsTopology.STATS_KEY, first, last)) {
            windows.forEachRemaining(window -> found.put(window.value.windowStart(), window.value));
        }
        List<DeliveryStats> span = new ArrayList<>(minutes);
        for (Instant minute = first; !minute.isAfter(last); minute = minute.plus(MINUTE)) {
            DeliveryStats window = found.get(minute);
            span.add(window == null ? new DeliveryStats(minute) : window);
        }
        return span;
    }

    private static Map<String, Long> counts(DeliveryStats total) {
        Map<String, Long> counts = new LinkedHashMap<>();
        DeliveryStats.KINDS.forEach(kind -> counts.put(kind, total.count(kind)));
        return counts;
    }

    private static Map<String, Object> percentiles(LatencyHistogram latency) {
        Map<String, Object> percentiles = new LinkedHashMap<>();
        percentiles.put("p95_ms", latency.percentile(0.95));
        percentiles.put("p99_ms", latency.percentile(0.99));
        return percentiles;
    }

    private static Map<String, Object> byRole(DeliveryStats total) {
        Map<String, Object> roles = new LinkedHashMap<>();
        for (String role : ROLES) {
            LatencyHistogram latency = total.byRole().get(role);
            if (latency != null) {
                roles.put(role, percentiles(latency));
            }
        }
        return roles;
    }

    /// The p95 of each sliding run of `MOVING_MINUTES` minutes; a shorter span is one run.
    private static List<Map<String, Object>> moving(List<DeliveryStats> span) {
        return span.stream()
                .gather(Gatherers.windowSliding(MOVING_MINUTES))
                .map(run -> {
                    DeliveryStats merged = run.stream().reduce(DeliveryStats::merge).orElseThrow();
                    Map<String, Object> point = new LinkedHashMap<>();
                    point.put("to", run.getLast().windowStart().plus(MINUTE).toString());
                    point.put("p95_ms", merged.latency().percentile(0.95));
                    return point;
                })
                .toList();
    }
}
