package capital.bomeo.dispatcher.ops;

import jakarta.annotation.PreDestroy;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.Supplier;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.DescribeClusterOptions;
import org.apache.kafka.streams.KafkaStreams;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.kafka.core.KafkaAdmin;
import org.springframework.stereotype.Component;

/// v276 V276-35: the broker answers and the Streams application has not failed. `REBALANCING` is healthy:
/// restoring is normal.
@Component
public class KafkaHealthIndicator implements HealthIndicator {

    private final Callable<String> clusterId;
    private final Supplier<KafkaStreams.State> streamsState;

    /// The Spring constructor: asks the broker through one admin client of its own.
    @Autowired
    public KafkaHealthIndicator(KafkaAdmin admin, StreamsBuilderFactoryBean streams) {
        this(new ClusterId(admin), () -> state(streams));
    }

    KafkaHealthIndicator(Callable<String> clusterId, Supplier<KafkaStreams.State> streamsState) {
        this.clusterId = clusterId;
        this.streamsState = streamsState;
    }

    private static KafkaStreams.State state(StreamsBuilderFactoryBean streams) {
        KafkaStreams running = streams.getKafkaStreams();
        return running == null ? null : running.state();
    }

    @Override
    public Health health() {
        try {
            clusterId.call();
        } catch (Exception e) {
            if (e instanceof InterruptedException) {
                Thread.currentThread().interrupt();
            }
            return Health.down().withDetail("reason", "broker_unreachable")
                    .withDetail("error", e.getClass().getSimpleName()).build();
        }
        return streamsHealth(streamsState.get());
    }

    private static Health streamsHealth(KafkaStreams.State state) {
        boolean failed = state == KafkaStreams.State.ERROR || state == KafkaStreams.State.PENDING_ERROR;
        Health.Builder health = failed ? Health.down().withDetail("reason", "streams_error") : Health.up();
        return health.withDetail("streams", state == null ? "NOT_STARTED" : state.name()).build();
    }

    /// Closes the admin client, if one was ever created.
    @PreDestroy
    void close() {
        if (clusterId instanceof ClusterId owned) {
            owned.close();
        }
    }

    /// The cluster id, from an admin client created on the first call.
    private static final class ClusterId implements Callable<String> {

        private static final int REQUEST_TIMEOUT_MS = 2000;
        private static final int WAIT_SECONDS = 3;

        private final KafkaAdmin settings;
        private Admin admin;

        ClusterId(KafkaAdmin settings) {
            this.settings = settings;
        }

        @Override
        public String call() throws InterruptedException, ExecutionException, TimeoutException {
            return admin().describeCluster(new DescribeClusterOptions().timeoutMs(REQUEST_TIMEOUT_MS))
                    .clusterId().get(WAIT_SECONDS, TimeUnit.SECONDS);
        }

        private synchronized Admin admin() {
            if (admin == null) {
                admin = Admin.create(settings.getConfigurationProperties());
            }
            return admin;
        }

        synchronized void close() {
            if (admin != null) {
                admin.close();
            }
        }
    }
}
