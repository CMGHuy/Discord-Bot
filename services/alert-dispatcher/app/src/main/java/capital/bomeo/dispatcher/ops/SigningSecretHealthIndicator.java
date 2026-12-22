package capital.bomeo.dispatcher.ops;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.stereotype.Component;

/// v276 V276-35: without a signing secret every envelope is refused as `bad_signature`. Neither secret
/// is kept or shown, only whether it is set.
@Component
public class SigningSecretHealthIndicator implements HealthIndicator {

    private final boolean secretSet;
    private final boolean previousSet;

    /// Reads the current and the previous signing secret; both default to blank.
    public SigningSecretHealthIndicator(@Value("${dispatcher.signing.secret:}") String secret,
            @Value("${dispatcher.signing.previous-secret:}") String previous) {
        this.secretSet = !secret.isBlank();
        this.previousSet = !previous.isBlank();
    }

    @Override
    public Health health() {
        if (!secretSet) {
            return Health.down().withDetail("reason", "signing_secret_missing").build();
        }
        return Health.up().withDetail("previous", previousSet ? "configured" : "absent").build();
    }
}
