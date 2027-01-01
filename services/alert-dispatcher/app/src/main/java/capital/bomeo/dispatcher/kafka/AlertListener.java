package capital.bomeo.dispatcher.kafka;

import capital.bomeo.dispatcher.dispatch.Dispatcher;
import capital.bomeo.dispatcher.dispatch.LogContext;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.result.ResultCodec;
import java.nio.charset.StandardCharsets;
import java.time.Clock;
import java.util.concurrent.CompletableFuture;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.header.Header;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.kafka.listener.DeadLetterPublishingRecoverer;
import org.springframework.kafka.support.SendResult;
import org.springframework.stereotype.Component;

/// v276: consumes `alerts.v1`, posts each signed envelope and answers on `delivery-results.v1`.
///
/// The container runs each record in one Kafka transaction holding the result, the dead letter of a
/// refused record and the record's offset. An exception aborts them all and the record is consumed again; its
/// deadline and its posts' nonces absorb the replay.
@Component
public class AlertListener {

    /// The listener container's id in the endpoint registry.
    public static final String LISTENER_ID = "alert-dispatcher";

    private static final Logger LOG = LoggerFactory.getLogger(AlertListener.class);

    private final Dispatcher dispatcher;
    private final EnvelopeVerifier verifier;
    private final KafkaTemplate<String, byte[]> template;
    private final DeadLetterPublishingRecoverer deadLetterRecoverer;
    private final Clock clock;

    public AlertListener(Dispatcher dispatcher, EnvelopeVerifier verifier, KafkaTemplate<String, byte[]> template,
            DeadLetterPublishingRecoverer deadLetterRecoverer, Clock clock) {
        this.dispatcher = dispatcher;
        this.verifier = verifier;
        this.template = template;
        this.deadLetterRecoverer = deadLetterRecoverer;
        this.clock = clock;
    }

    /// Discord refused the alert for good.
    public static final class RejectedByDiscordException extends RuntimeException {

        public RejectedByDiscordException(String error, String reason) {
            super(error + " " + reason);
        }
    }

    /// Exactly one of the two is set: the event, or why there is none.
    private record Decoded(AlertEvent event, InvalidEnvelopeException refusal) {
    }

    /// Nothing is posted for a record whose signature is refused. One that cannot be decoded gets no result
    /// either, for want of an event id: its lease runs out and the bot posts it.
    @KafkaListener(id = LISTENER_ID, topics = KafkaConfig.TOPIC_ALERTS, groupId = KafkaConfig.GROUP_ID,
            containerFactory = "alertListenerContainerFactory", concurrency = "3")
    public void onAlert(ConsumerRecord<String, byte[]> record) throws Exception {
        Decoded decoded = decode(record.value());
        AlertEvent event = decoded.event();
        if (!verifier.verify(record.value(), signature(record))) {
            warnRefused(InvalidEnvelopeException.REASON_SIGNATURE, record);
            if (event != null) {
                LogContext.run(event, () ->
                        publish(event, new DeliveryResult.Rejected(null, InvalidEnvelopeException.REASON_SIGNATURE)));
            }
            deadLetter(record, new InvalidEnvelopeException(InvalidEnvelopeException.REASON_SIGNATURE,
                    "x-sig does not verify"));
            return;
        }
        if (event == null) {
            warnRefused(decoded.refusal().reason(), record);
            deadLetter(record, decoded.refusal());
            return;
        }
        LogContext.run(event, () -> {
            DeliveryResult result = dispatcher.dispatch(event);
            publish(event, result);
            if (result instanceof DeliveryResult.Rejected(_, var error, var reason)) {
                deadLetter(record, new RejectedByDiscordException(error, reason));
            }
            return null;
        });
    }

    private static String signature(ConsumerRecord<String, byte[]> record) {
        Header header = record.headers().lastHeader(KafkaConfig.SIG_HEADER);
        return header == null || header.value() == null ? null : new String(header.value(), StandardCharsets.UTF_8);
    }

    private static Decoded decode(byte[] value) {
        try {
            return new Decoded(EnvelopeCodec.decode(value), null);
        } catch (InvalidEnvelopeException e) {
            return new Decoded(null, e);
        }
    }

    private static void warnRefused(String cause, ConsumerRecord<String, byte[]> record) {
        LOG.warn("cause={} partition={} offset={}", cause, record.partition(), record.offset());
    }

    /// Joins the record's transaction. The send is not awaited: a failed one makes the commit fail.
    private CompletableFuture<SendResult<String, byte[]>> publish(AlertEvent event, DeliveryResult result) {
        return template.send(new ProducerRecord<>(KafkaConfig.TOPIC_RESULTS, event.eventId(),
                ResultCodec.encode(event, result, clock.instant())));
    }

    /// Joins the record's transaction too.
    private void deadLetter(ConsumerRecord<String, byte[]> record, Exception cause) {
        LOG.warn("dead_letter cause={} partition={} offset={}", cause.getClass().getSimpleName(), record.partition(),
                record.offset());
        deadLetterRecoverer.accept(record, cause);
    }
}
