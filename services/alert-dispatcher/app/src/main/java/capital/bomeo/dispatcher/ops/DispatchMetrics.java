package capital.bomeo.dispatcher.ops;

import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import capital.bomeo.dispatcher.kafka.KafkaConfig;
import capital.bomeo.dispatcher.streams.DeliveryStats.DeliveryResultView;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.clients.producer.RecordMetadata;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.support.ProducerListener;
import org.springframework.stereotype.Component;

/// v276 V276-35: the dispatch meters, fed by what the `KafkaTemplate` sends. These are operations numbers:
/// a send in a transaction that later aborts is counted, and the replay counts again.
@Component
public class DispatchMetrics implements ProducerListener<Object, Object> {

    static final List<String> KINDS = List.of("delivered", "partial", "retryable", "expired", "rejected");
    static final String RESULT = "dispatch.result";
    static final String LATENCY = "dispatch.latency";
    static final String DEAD_LETTERS = "dispatch.dlq";
    static final String LAG = "dispatch.consumer.lag";
    private static final String CONSUMER_LAG = "kafka.consumer.fetch.manager.records.lag.max";

    private static final Logger LOG = LoggerFactory.getLogger(DispatchMetrics.class);

    private final MeterRegistry registry;
    private final Map<String, Counter> results;
    private final Counter deadLetters;

    /// Registers every meter but the per-role timers, so that the counts start at 0.
    public DispatchMetrics(MeterRegistry registry) {
        this.registry = registry;
        this.results = KINDS.stream().collect(Collectors.toMap(Function.identity(),
                kind -> Counter.builder(RESULT).tag("kind", kind).register(registry)));
        this.deadLetters = Counter.builder(DEAD_LETTERS).register(registry);
        Gauge.builder(LAG, registry, DispatchMetrics::largestLag).register(registry);
    }

    @Override
    public void onSuccess(ProducerRecord<Object, Object> record, RecordMetadata metadata) {
        if (KafkaConfig.TOPIC_RESULTS.equals(record.topic()) && record.value() instanceof byte[] value) {
            recordResult(value);
        } else if (KafkaConfig.TOPIC_DLQ.equals(record.topic())) {
            recordDeadLetter();
        }
    }

    @Override
    public void onError(ProducerRecord<Object, Object> record, RecordMetadata metadata, Exception exception) {
        LOG.error("kafka send failed topic={} key={} cause={}", record.topic(), record.key(),
                exception.getClass().getSimpleName());
    }

    /// Counts one delivery result and times each post that landed.
    public void recordResult(byte[] value) {
        DeliveryResultView result;
        try {
            result = DeliveryResultView.parse(value);
        } catch (InvalidEnvelopeException e) {
            LOG.debug("unreadable delivery result not metered", e);
            return;
        }
        results.get(result.kind()).increment();
        for (DeliveryResultView.RoleLatency latency : result.latencies()) {
            Timer.builder(LATENCY).tag("role", latency.role()).register(registry)
                    .record(Duration.ofMillis(latency.ms()));
        }
    }

    /// Counts one record sent to the dead-letter topic.
    public void recordDeadLetter() {
        deadLetters.increment();
    }

    private static double largestLag(MeterRegistry registry) {
        return registry.find(CONSUMER_LAG).gauges().stream()
                .mapToDouble(Gauge::value)
                .filter(Double::isFinite)
                .max()
                .orElse(0);
    }
}
