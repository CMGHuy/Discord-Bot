package capital.bomeo.dispatcher.dispatch;

import ch.qos.logback.classic.pattern.ClassicConverter;
import ch.qos.logback.classic.spi.ILoggingEvent;

/// Logback conversion word `sv`: prints the [LogContext] value named by its option,
/// `event_id` or `plan_id`, and `-` when nothing is bound or the option is not one of those.
/// It reads the binding of the formatting thread, so the appender must be synchronous.
public class ScopedValueConverter extends ClassicConverter {

    private ScopedValue<String> value;

    @Override
    public void start() {
        value = switch (String.valueOf(getFirstOption())) {
            case "event_id" -> LogContext.EVENT_ID;
            case "plan_id" -> LogContext.PLAN_ID;
            default -> null;
        };
        super.start();
    }

    @Override
    public String convert(ILoggingEvent event) {
        return value == null ? "-" : value.orElse("-");
    }
}
