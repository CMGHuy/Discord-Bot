package capital.bomeo.dispatcher.dispatch;

import static org.assertj.core.api.Assertions.assertThat;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import ch.qos.logback.classic.spi.LoggingEvent;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.Executors;
import org.junit.jupiter.api.Test;

/// v276 V276-29b: event_id / plan_id as scoped values (JEP 506) in every log line.
class LogContextTest {

    static AlertEvent fixture(String name) throws Exception {
        Path file = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", name + ".json");
        return EnvelopeCodec.decode(Files.readAllBytes(file));
    }

    static ScopedValueConverter converter(String option) {
        var converter = new ScopedValueConverter();
        if (option != null) converter.setOptionList(List.of(option));
        converter.start();
        return converter;
    }

    @Test
    void bothIdsAreBoundOnlyInsideTheScope() throws Exception {
        AlertEvent event = fixture("alert-single");
        var eventId = converter("event_id");
        var planId = converter("plan_id");

        String inside = LogContext.run(event,
                () -> eventId.convert(new LoggingEvent()) + "|" + planId.convert(new LoggingEvent()));

        assertThat(inside).isEqualTo(event.eventId() + "|" + event.planId());
        assertThat(LogContext.EVENT_ID.isBound()).isFalse();
        assertThat(LogContext.PLAN_ID.isBound()).isFalse();
        assertThat(eventId.convert(new LoggingEvent())).isEqualTo("-");
    }

    @Test
    void aStatusNoticeWithoutAPlanBindsADash() throws Exception {
        AlertEvent status = fixture("market_shock-single");
        assertThat(status.planId()).isNull();
        assertThat(LogContext.run(status, () -> converter("plan_id").convert(new LoggingEvent()))).isEqualTo("-");
    }

    @Test
    void anUnknownOrMissingOptionPrintsADash() throws Exception {
        AlertEvent event = fixture("alert-single");
        assertThat(LogContext.run(event, () -> converter("ticker").convert(new LoggingEvent()))).isEqualTo("-");
        assertThat(LogContext.run(event, () -> converter(null).convert(new LoggingEvent()))).isEqualTo("-");
    }

    @Test
    void theBindingEndsEvenWhenTheBodyThrows() throws Exception {
        AlertEvent event = fixture("alert-single");
        try {
            LogContext.run(event, () -> { throw new IllegalStateException("boom"); });
        } catch (IllegalStateException expected) {
            // the body's own exception comes through unchanged
        }
        assertThat(LogContext.EVENT_ID.isBound()).isFalse();
    }

    @Test
    void aBindingDoesNotCrossIntoAnotherThread() throws Exception {
        AlertEvent event = fixture("alert-single");
        try (var pool = Executors.newVirtualThreadPerTaskExecutor()) {
            String seen = LogContext.run(event, () -> pool.submit(() -> LogContext.EVENT_ID.orElse("-")).get());
            assertThat(seen).isEqualTo("-");
        }
    }

    @Test
    void theShippedConfigUsesTheConverterAndNoAsyncAppender() throws Exception {
        String xml = new String(Objects.requireNonNull(
                getClass().getResourceAsStream("/logback-spring.xml")).readAllBytes(), StandardCharsets.UTF_8);
        assertThat(xml).contains("conversionWord=\"sv\"",
                        "class=\"capital.bomeo.dispatcher.dispatch.ScopedValueConverter\"",
                        "%sv{event_id}", "%sv{plan_id}")
                .doesNotContain("AsyncAppender");
    }
}
