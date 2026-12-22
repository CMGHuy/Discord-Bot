package capital.bomeo.dispatcher.ops;

import capital.bomeo.dispatcher.discord.DiscordTokens;
import java.net.http.HttpClient;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.health.contributor.Health;
import org.springframework.boot.health.contributor.HealthIndicator;
import org.springframework.http.HttpHeaders;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

/// v276 V276-35: does Discord accept the configured bot tokens. The answer is cached for [#CHECK_EVERY],
/// so a health probe does not cost a Discord call. An outage is `UNKNOWN`, never `DOWN`.
@Component
public class DiscordHealthIndicator implements HealthIndicator {

    static final Duration CHECK_EVERY = Duration.ofMinutes(5);
    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(3);
    private static final Duration READ_TIMEOUT = Duration.ofSeconds(5);

    private static final String OK = "ok";
    private static final String REJECTED = "token_rejected";
    private static final String UNREACHABLE = "unreachable";
    private static final String ABSENT = "absent";

    private final RestClient client;
    private final DiscordTokens tokens;
    private final Clock clock;
    private Health last;
    private Instant checkedAt;

    /// The Spring constructor: a client of its own with short timeouts.
    @Autowired
    public DiscordHealthIndicator(RestClient.Builder builder, DiscordTokens tokens,
            @Value("${dispatcher.discord.base-url}") String baseUrl, Clock clock) {
        this(client(builder, baseUrl), tokens, clock);
    }

    DiscordHealthIndicator(RestClient client, DiscordTokens tokens, Clock clock) {
        this.client = client;
        this.tokens = tokens;
        this.clock = clock;
    }

    private static RestClient client(RestClient.Builder builder, String baseUrl) {
        var factory = new JdkClientHttpRequestFactory(HttpClient.newBuilder().connectTimeout(CONNECT_TIMEOUT).build());
        factory.setReadTimeout(READ_TIMEOUT);
        return builder.baseUrl(baseUrl).requestFactory(factory).build();
    }

    @Override
    public synchronized Health health() {
        Instant now = clock.instant();
        if (last == null || !now.isBefore(checkedAt.plus(CHECK_EVERY))) {
            last = aggregate(probe(tokens.live()), probe(tokens.shadow()), now);
            checkedAt = now;
        }
        return last;
    }

    private String probe(String token) {
        if (token.isBlank()) {
            return ABSENT;
        }
        try {
            int status = client.get().uri("/users/@me").header(HttpHeaders.AUTHORIZATION, "Bot " + token)
                    .exchange((request, response) -> response.getStatusCode().value());
            return verdict(status);
        } catch (RuntimeException e) {
            // The message is dropped on purpose: a malformed header value is quoted in it.
            return UNREACHABLE;
        }
    }

    private static String verdict(int status) {
        return switch (status) {
            case 200 -> OK;
            case 401, 403 -> REJECTED;
            default -> UNREACHABLE;
        };
    }

    private static Health aggregate(String live, String shadow, Instant now) {
        List<String> results = List.of(live, shadow);
        Health.Builder health;
        if (results.stream().allMatch(ABSENT::equals)) {
            health = Health.down().withDetail("reason", "no_token");
        } else if (results.contains(REJECTED)) {
            health = Health.down().withDetail("reason", REJECTED);
        } else if (results.contains(UNREACHABLE)) {
            health = Health.unknown().withDetail("reason", "discord_unreachable");
        } else {
            health = Health.up();
        }
        return health.withDetail("live", live).withDetail("shadow", shadow)
                .withDetail("checked_at", now.toString()).build();
    }
}
