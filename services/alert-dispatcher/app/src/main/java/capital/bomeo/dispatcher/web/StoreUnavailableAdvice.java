package capital.bomeo.dispatcher.web;

import java.lang.management.ManagementFactory;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;
import org.apache.kafka.streams.KafkaStreams;
import org.apache.kafka.streams.StoreQueryParameters;
import org.apache.kafka.streams.errors.InvalidStateStoreException;
import org.apache.kafka.streams.errors.StreamsNotStartedException;
import org.apache.kafka.streams.state.QueryableStoreType;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/// v276: a state store that cannot be queried yet (restoring, rebalancing, not started) answers 503 with
/// `Retry-After`, never 500. The body's `started_at` lets the ops watch forgive a fresh restart.
@RestControllerAdvice
public class StoreUnavailableAdvice {

    static final Duration RETRY_AFTER = Duration.ofSeconds(5);

    private static final Logger LOG = LoggerFactory.getLogger(StoreUnavailableAdvice.class);

    private final Instant startedAt;

    /// Reports the JVM's start.
    public StoreUnavailableAdvice() {
        this(processStart());
    }

    StoreUnavailableAdvice(Instant startedAt) {
        this.startedAt = startedAt;
    }

    /// When this JVM started.
    static Instant processStart() {
        return Instant.ofEpochMilli(ManagementFactory.getRuntimeMXBean().getStartTime());
    }

    /// The named store of the running topology; throws `InvalidStateStoreException` while it cannot be read.
    static <T> T store(StreamsBuilderFactoryBean streams, String name, QueryableStoreType<T> type) {
        KafkaStreams running = streams.getKafkaStreams();
        if (running == null) {
            throw new StreamsNotStartedException("dispatcher-streams is not running");
        }
        return running.store(StoreQueryParameters.fromNameAndType(name, type));
    }

    @ExceptionHandler(InvalidStateStoreException.class)
    ResponseEntity<Map<String, Object>> unavailable(InvalidStateStoreException e) {
        LOG.info("store unavailable: {}", e.getMessage());
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("status", "unavailable");
        body.put("started_at", startedAt.toString());
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .header(HttpHeaders.RETRY_AFTER, String.valueOf(RETRY_AFTER.toSeconds()))
                .body(body);
    }
}
