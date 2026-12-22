package capital.bomeo.dispatcher.kafka;

import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.discord.RateLimiter;
import capital.bomeo.dispatcher.dispatch.Dispatcher;
import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import java.time.Clock;
import java.time.Duration;
import java.util.random.RandomGenerator;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.kafka.autoconfigure.ConcurrentKafkaListenerContainerFactoryConfigurer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.config.ConcurrentKafkaListenerContainerFactory;
import org.springframework.kafka.core.ConsumerFactory;
import org.springframework.kafka.core.ProducerFactory;
import org.springframework.kafka.transaction.KafkaTransactionManager;
import org.springframework.web.client.RestClient;

/// v276: topic names, the listener's transactional container factory and the beans the listener dispatches with.
@Configuration
public class KafkaConfig {

    public static final String TOPIC_ALERTS = "alerts.v1";
    public static final String TOPIC_RESULTS = "delivery-results.v1";
    public static final String TOPIC_DLQ = "alerts.v1.dlq";
    public static final String GROUP_ID = "alert-dispatcher";
    public static final String SIG_HEADER = EnvelopeVerifier.SIG_HEADER;

    @Bean
    Clock dispatcherClock() {
        return Clock.systemUTC();
    }

    @Bean
    RateLimiter rateLimiter(Clock dispatcherClock) {
        return new RateLimiter(dispatcherClock);
    }

    @Bean
    DiscordTokens discordTokens(@Value("${dispatcher.discord.token}") String live,
            @Value("${dispatcher.discord.shadow-token}") String shadow) {
        return new DiscordTokens(live, shadow);
    }

    @Bean
    DiscordClient discordClient(RestClient.Builder builder, RateLimiter rateLimiter,
            @Value("${dispatcher.discord.base-url}") String baseUrl,
            @Value("${dispatcher.discord.connect-timeout}") Duration connectTimeout,
            @Value("${dispatcher.discord.read-timeout}") Duration readTimeout) {
        return new DiscordClient(builder, rateLimiter, baseUrl, connectTimeout, readTimeout);
    }

    @Bean
    Dispatcher dispatcher(DiscordClient discordClient, DiscordTokens discordTokens, Clock dispatcherClock) {
        return new Dispatcher(discordClient, discordTokens, dispatcherClock, RandomGenerator.getDefault());
    }

    @Bean
    EnvelopeVerifier envelopeVerifier(@Value("${dispatcher.signing.secret}") String secret,
            @Value("${dispatcher.signing.previous-secret}") String previousSecret) {
        return new EnvelopeVerifier(secret, previousSecret);
    }

    @Bean
    KafkaTransactionManager<String, byte[]> kafkaTransactionManager(ProducerFactory<String, byte[]> producerFactory) {
        return new KafkaTransactionManager<>(producerFactory);
    }

    /// Boot's settings plus one Kafka transaction per record: what the listener sends and the record's offset
    /// commit together or not at all.
    @Bean
    @SuppressWarnings({"unchecked", "rawtypes"})    // Boot's configurer only takes <Object, Object>
    ConcurrentKafkaListenerContainerFactory<String, byte[]> alertListenerContainerFactory(
            ConcurrentKafkaListenerContainerFactoryConfigurer configurer,
            ConsumerFactory<Object, Object> consumerFactory,
            KafkaTransactionManager<String, byte[]> kafkaTransactionManager) {
        var factory = new ConcurrentKafkaListenerContainerFactory<String, byte[]>();
        configurer.configure((ConcurrentKafkaListenerContainerFactory) factory, consumerFactory);
        factory.getContainerProperties().setKafkaAwareTransactionManager(kafkaTransactionManager);
        return factory;
    }
}
