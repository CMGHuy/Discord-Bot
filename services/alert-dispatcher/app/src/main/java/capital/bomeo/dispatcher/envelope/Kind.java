package capital.bomeo.dispatcher.envelope;

import java.util.Locale;

/// v276: what an alert event is about.
public enum Kind {
    TRADE_CLOSED, PLAN_TRANSITION, MARKET_SHOCK, BEAR_REGIME, INTRADAY_TREND, ALERT;

    /// The lower-case value the schema uses.
    public String wire() {
        return name().toLowerCase(Locale.ROOT);
    }

    /// Inverse of [#wire()]; an unknown value throws [IllegalArgumentException].
    public static Kind fromWire(String value) {
        for (Kind candidate : values()) {
            if (candidate.wire().equals(value)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException("unknown Kind: " + value);
    }
}
