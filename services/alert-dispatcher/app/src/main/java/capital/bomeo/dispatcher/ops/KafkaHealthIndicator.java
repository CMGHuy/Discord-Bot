package capital.bomeo.dispatcher.ops;

import capital.bomeo.dispatcher.kafka.AlertListener;
import jakarta.annotation.PreDestroy;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.function.BooleanSupplier;
import java.util.function.Supplier;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.DescribeClusterOptions;
import org.apache.kafka.streams.KafkaStreams;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.kafka.config.KafkaListenerEndpointRegistry;
import org.springframework.kafka.config.StreamsBuilderFactoryBean;
import org.springframework.kafka.core.KafkaAdmin;
import org.springframework.kafka.listener.MessageListenerContainer;
import org.springframework.stereotype.Component;

/// v276 V276-35: the broker answers, the `alerts.v1` listener runs and the Streams application has
/// not failed. `REBALANCING` is healthy:
/// restoring is normal.
@Component
public class KafkaHealthIndicator implements HealthIndicator {

    private final Callable<String> clusterId;
    private final Supplier<KafkaStreams.State> streamsState;
    private final BooleanSupplier listening;

    /// The Spring constructor: asks the broker through one admin client of its own.
    @Autowired
    public KafkaHealthIndicator(KafkaAdmin admin, StreamsBuilderFactoryBean streams,
            KafkaListenerEndpointRegistry listeners) {
        this(new ClusterId(admin), () -> state(streams), () -> listening(listeners));
    }

    KafkaHealthIndicator(Callable<String> clusterId, Supplier<KafkaStreams.State> streamsState,
            BooleanSupplier listening) {
        this.clusterId = clusterId;
        this.streamsState = streamsState;
        this.listening = listening;
    }

    private static KafkaStreams.State state(StreamsBuilderFactoryBean streams) {
        KafkaStreams running = streams.getKafkaStreams();
        return running == null ? null : running.state();
    }

    /// True while the container runs and none of its consumers died: one that stops for good leaves its
    /// partitions to the others, or the topic to nobody, in a process that looks healthy.
    private static boolean listening(KafkaListenerEndpointRegistry listeners) {
        MessageListenerContainer container = listeners.getListenerContainer(AlertListener.LISTENER_ID);
        return container != null && container.isRunning() && container.isInExpectedState();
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
        return appHealth(streamsState.get(), listening.getAsBoolean());
    }

    private static Health appHealth(KafkaStreams.State state, boolean listening) {
        boolean failed = state == KafkaStreams.State.ERROR || state == KafkaStreams.State.PENDING_ERROR;
        Health.Builder health = Health.up();
        if (!listening) {
            health = Health.down().withDetail("reason", "listener_stopped");
        } else if (failed) {
            health = Health.down().withDetail("reason", "streams_error");
        }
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
