package capital.bomeo.dispatcher.envelope;

import java.util.Locale;

/// v276: the part a single Discord post plays within its event.
public enum Role {
    MIRROR, FULL, SINGLE;

    /// The lower-case value the schema uses.
    public String wire() {
        return name().toLowerCase(Locale.ROOT);
    }

    /// Inverse of [#wire()]; an unknown value throws [IllegalArgumentException].
    public static Role fromWire(String value) {
        for (Role candidate : values()) {
            if (candidate.wire().equals(value)) {
                return candidate;
            }
        }
        throw new IllegalArgumentException("unknown Role: " + value);
    }
}
