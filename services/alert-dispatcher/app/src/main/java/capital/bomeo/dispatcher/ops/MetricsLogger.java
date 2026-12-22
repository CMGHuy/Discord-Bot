package capital.bomeo.dispatcher.ops;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

/// v276 V276-35: one log line a minute with the dispatch meters, cumulative since start.
@Configuration(proxyBeanMethods = false)
@EnableScheduling
public class MetricsLogger {

    private static final long EVERY_MS = 60_000;
    private static final Logger LOG = LoggerFactory.getLogger(MetricsLogger.class);

    private final MeterRegistry registry;

    /// Reads the meters [DispatchMetrics] registers.
    public MetricsLogger(MeterRegistry registry) {
        this.registry = registry;
    }

    /// Writes the minute line.
    @Scheduled(fixedRate = EVERY_MS, initialDelay = EVERY_MS)
    public void log() {
        if (LOG.isInfoEnabled()) {
            LOG.info(line());
        }
    }

    String line() {
        StringBuilder line = new StringBuilder("dispatch-metrics");
        for (String kind : DispatchMetrics.KINDS) {
            Counter counter = registry.find(DispatchMetrics.RESULT).tag("kind", kind).counter();
            append(line, kind, counter == null ? 0 : counter.count());
        }
        Counter deadLetters = registry.find(DispatchMetrics.DEAD_LETTERS).counter();
        append(line, "dlq", deadLetters == null ? 0 : deadLetters.count());
        Gauge lag = registry.find(DispatchMetrics.LAG).gauge();
        append(line, "lag", lag == null ? 0 : lag.value());
        append(line, "mirror_max_ms", maxMs("mirror"));
        append(line, "full_max_ms", maxMs("full"));
        append(line, "single_max_ms", maxMs("single"));
        return line.toString();
    }

    private double maxMs(String role) {
        Timer timer = registry.find(DispatchMetrics.LATENCY).tag("role", role).timer();
        return timer == null ? 0 : timer.max(TimeUnit.MILLISECONDS);
    }

    private static void append(StringBuilder line, String name, double value) {
        line.append(' ').append(name).append('=').append(Math.round(value));
    }
}
