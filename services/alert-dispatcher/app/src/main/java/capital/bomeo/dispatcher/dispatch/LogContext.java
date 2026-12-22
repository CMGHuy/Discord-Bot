package capital.bomeo.dispatcher.dispatch;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import java.util.concurrent.Callable;

/// The ids every log line of one alert carries, held as scoped values (JEP 506).
/// A binding ends with the call that made it and does not cross threads, so code on
/// another thread that logs for the same event has to call [#run] again.
public final class LogContext {

    public static final ScopedValue<String> EVENT_ID = ScopedValue.newInstance();
    public static final ScopedValue<String> PLAN_ID = ScopedValue.newInstance();

    private LogContext() {
    }

    /// Runs `body` with the event's ids bound; an event without a plan binds `-` as its plan id.
    public static <T> T run(AlertEvent event, Callable<T> body) throws Exception {
        String planId = event.planId() == null ? "-" : event.planId();
        return ScopedValue.where(EVENT_ID, event.eventId())
                .where(PLAN_ID, planId)
                .call(body::call);
    }
}
