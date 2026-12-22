package capital.bomeo.dispatcher.envelope;

/// v276: a record that cannot be accepted. The message never carries the record value.
public class InvalidEnvelopeException extends RuntimeException {

    /// The bytes are not JSON.
    public static final String REASON_JSON = "invalid_json";

    /// The JSON does not satisfy its schema.
    public static final String REASON_SCHEMA = "invalid_schema";

    /// The record's signature was refused.
    public static final String REASON_SIGNATURE = "bad_signature";

    private final String reason;

    /// @param reason one of the `REASON_*` constants
    public InvalidEnvelopeException(String reason, String message) {
        super(message);
        this.reason = reason;
    }

    /// @param reason one of the `REASON_*` constants
    public InvalidEnvelopeException(String reason, String message, Throwable cause) {
        super(message, cause);
        this.reason = reason;
    }

    /// Which `REASON_*` constant applies.
    public String reason() {
        return reason;
    }
}
