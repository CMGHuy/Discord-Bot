package capital.bomeo.dispatcher.kafka;

import java.nio.charset.StandardCharsets;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.header.Headers;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.listener.ListenerExecutionFailedException;

/// v276: writes the records the dispatcher refuses to `alerts.v1.dlq`.
///
/// A dead letter keeps the source record's key, value and every header, `x-sig` included, and adds
/// `x-exception-class` (the cause's fully qualified class) and `x-exception-message` (its message, cut to
/// [#MESSAGE_LIMIT] characters, empty when it has none) beside Spring's own `kafka_dlt-*` headers.
@Configuration
public class DeadLetterConfig {

    public static final String EXCEPTION_CLASS_HEADER = "x-exception-class";
    public static final String EXCEPTION_MESSAGE_HEADER = "x-exception-message";
    public static final int MESSAGE_LIMIT = 500;

    /// The producer picks the partition: the topic has one, so the source's partition number may not exist there.
    private static final int ANY_PARTITION = -1;

    /// Joins the caller's Kafka transaction when there is one.
    @Bean
    DeadLetterPublishingRecoverer deadLetterRecoverer(KafkaTemplate<String, byte[]> kafkaTemplate) {
        var recoverer = new DeadLetterPublishingRecoverer(kafkaTemplate,
                (record, exception) -> new TopicPartition(KafkaConfig.TOPIC_DLQ, ANY_PARTITION));
        recoverer.addHeadersFunction(DeadLetterConfig::headers);
        return recoverer;
    }

    private static Headers headers(ConsumerRecord<?, ?> record, Exception exception) {
        Throwable cause = exception instanceof ListenerExecutionFailedException && exception.getCause() != null
                ? exception.getCause() : exception;
        String message = cause.getMessage() == null ? "" : cause.getMessage();
        return new RecordHeaders()
                .add(EXCEPTION_CLASS_HEADER, cause.getClass().getName().getBytes(StandardCharsets.UTF_8))
                .add(EXCEPTION_MESSAGE_HEADER, message.substring(0, Math.min(message.length(), MESSAGE_LIMIT))
                        .getBytes(StandardCharsets.UTF_8));
    }
}
