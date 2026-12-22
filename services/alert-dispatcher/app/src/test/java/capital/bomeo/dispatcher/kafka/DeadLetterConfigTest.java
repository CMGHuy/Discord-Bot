package capital.bomeo.dispatcher.kafka;

import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;

import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.MockProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.Test;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.ListenerExecutionFailedException;

/// v276 V276-30b: the shape of an alerts.v1.dlq record, which ReplayDlq reads back.
class DeadLetterConfigTest {

    private static ProducerRecord<String, byte[]> deadLetter(Exception exception) {
        var producer = new MockProducer<>(true, null, new StringSerializer(), new ByteArraySerializer());
        var recoverer = new DeadLetterConfig().deadLetterRecoverer(new KafkaTemplate<>(() -> producer));
        var source = new ConsumerRecord<>(KafkaConfig.TOPIC_ALERTS, 2, 7L, "p-AAPL", "value".getBytes(UTF_8));
        source.headers().add(KafkaConfig.SIG_HEADER, "abc".getBytes(UTF_8));
        recoverer.accept(source, exception);
        assertThat(producer.history()).hasSize(1);
        return producer.history().getFirst();
    }

    private static String header(ProducerRecord<String, byte[]> record, String name) {
        return new String(record.headers().lastHeader(name).value(), UTF_8);
    }

    @Test
    void theRecordKeepsItsKeyValueAndHeadersAndLeavesThePartitionToTheProducer() {
        var dead = deadLetter(new IllegalStateException("boom"));

        assertThat(dead.topic()).isEqualTo("alerts.v1.dlq");
        assertThat(dead.partition()).isNull();                  // the source's partition 2 does not exist there
        assertThat(dead.key()).isEqualTo("p-AAPL");
        assertThat(dead.value()).isEqualTo("value".getBytes(UTF_8));
        assertThat(header(dead, "x-sig")).isEqualTo("abc");
        assertThat(header(dead, "x-exception-class")).isEqualTo("java.lang.IllegalStateException");
        assertThat(header(dead, "x-exception-message")).isEqualTo("boom");
    }

    @Test
    void theContainersWrapperIsRemoved() {
        var dead = deadLetter(new ListenerExecutionFailedException("listener failed", new IllegalStateException("boom")));

        assertThat(header(dead, "x-exception-class")).isEqualTo("java.lang.IllegalStateException");
        assertThat(header(dead, "x-exception-message")).isEqualTo("boom");
    }

    @Test
    void aWrapperWithoutACauseIsReportedItself() {
        assertThat(header(deadLetter(new ListenerExecutionFailedException("listener failed")), "x-exception-class"))
                .isEqualTo(ListenerExecutionFailedException.class.getName());
    }

    @Test
    void aMissingMessageIsEmpty() {
        assertThat(header(deadLetter(new IllegalStateException()), "x-exception-message")).isEmpty();
    }

    @Test
    void aLongMessageIsCut() {
        assertThat(header(deadLetter(new IllegalStateException("m".repeat(501))), "x-exception-message"))
                .isEqualTo("m".repeat(500));
    }
}
