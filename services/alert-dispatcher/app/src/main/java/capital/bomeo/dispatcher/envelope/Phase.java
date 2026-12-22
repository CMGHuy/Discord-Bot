package capital.bomeo.dispatcher.envelope;

import java.util.Locale;

/// v276: which part of a two-step alert an event delivers.
public enum Phase {
    SINGLE, SIMPLE, FULL;

    /// The lower-case value the schema uses.
    public String wire() {
        return name().toLowerCase(Locale.ROOT);
    }

    /// Inverse of [#wire()]; an unknown value throws [IllegalArgumentException].
    public static Phase fromWire(String value) {
        for (Phase candidate : values()) {
            if (candidate.wire().equals(value)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException("unknown Phase: " + value);
    }
}
