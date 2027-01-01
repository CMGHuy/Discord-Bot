package capital.bomeo.dispatcher.dispatch;

import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordResponse;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.result.PostDigest;
import capital.bomeo.dispatcher.result.PostedMessage;
import java.time.Clock;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.random.RandomGenerator;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/// v276: turns one [AlertEvent] into one [DeliveryResult]. Posts go out in envelope order and the first one
/// that fails ends the pass, so a full alert never goes out after its mirror failed. No request starts at or
/// past the event's deadline: from then on the bot may post the row itself.
public class Dispatcher {

    static final Duration MIN_WAIT = Duration.ofMillis(100);
    static final Duration BACKOFF_BASE = Duration.ofMillis(250);
    static final Duration BACKOFF_CAP = Duration.ofSeconds(4);

    private static final Logger LOG = LoggerFactory.getLogger(Dispatcher.class);
    private static final String TOKEN_MISSING = "token_missing";
    /// The message of the [DiscordClient]'s exception for a token that cannot be a header value.
    private static final String TOKEN_MALFORMED = "token_malformed";
    private static final int MAX_DOUBLINGS = 10;    // far past the cap, and no shift can overflow

    private final DiscordClient client;
    private final DiscordTokens tokens;
    private final Clock clock;
    private final RandomGenerator random;
    private final Sleeper sleeper;

    /// Waits between two requests for the same post.
    interface Sleeper {
        void sleep(Duration d) throws InterruptedException;
    }

    private sealed interface Step permits Landed, Failed {
    }

    private record Landed(PostedMessage message) implements Step {
    }

    private record Failed(Failure failure) implements Step {
    }

    private sealed interface Failure permits Deadline, Transient, Refused {
    }

    /// The deadline passed before the post's first request.
    private record Deadline() implements Failure {
    }

    /// Another attempt may succeed. `retryAfter` is null unless Discord named one.
    private record Transient(String error, Duration retryAfter) implements Failure {
    }

    /// No attempt can succeed.
    private record Refused(String error, String reason) implements Failure {
    }

    /// A dispatcher that really sleeps between retries.
    public Dispatcher(DiscordClient client, DiscordTokens tokens, Clock clock, RandomGenerator random) {
        this(client, tokens, clock, random, Thread::sleep);
    }

    Dispatcher(DiscordClient client, DiscordTokens tokens, Clock clock, RandomGenerator random, Sleeper sleeper) {
        this.client = client;
        this.tokens = tokens;
        this.clock = clock;
        this.random = random;
        this.sleeper = sleeper;
    }

    /// Posts what the event still owes and says how that ended. An unusable token is a rejection, never an
    /// exception, so the bot delivers the alert itself.
    public DeliveryResult dispatch(AlertEvent event) {
        var landed = new ArrayList<PostedMessage>();
        DeliveryResult result = deliver(event, landed);
        LOG.info("dispatched result={} landed={}/{}", result.kind(), landed.size(), event.posts().size());
        return result;
    }

    private DeliveryResult deliver(AlertEvent event, List<PostedMessage> landed) {
        String token;
        try {
            token = tokens.forShadow(event.shadow());
        } catch (IllegalStateException e) {
            return new DeliveryResult.Rejected(e.getMessage(), TOKEN_MISSING);
        }
        // All of them before the first request: a throw here aborts the record, which is then consumed again,
        // and would repeat whatever Discord had accepted.
        List<String> digests = event.posts().stream().map(PostDigest::of).toList();
        for (int i = 0; i < digests.size(); i++) {
            switch (sendOne(event, event.posts().get(i), digests.get(i), token)) {
                case Landed(var message) -> landed.add(message);
                case Failed(var failure) -> {
                    return result(landed, failure);
                }
            }
        }
        return new DeliveryResult.Delivered(landed);
    }

    /// Lands one post, retrying with its own nonce for as long as the next request starts before the deadline.
    private Step sendOne(AlertEvent event, Post post, String digest, String token) {
        if (post.alreadyPosted()) {
            return new Landed(posted(post, post.alreadyPostedMessageId(), digest));
        }
        if (!startsInTime(event, Duration.ZERO)) {
            return new Failed(new Deadline());
        }
        for (int attempt = 1; ; attempt++) {
            DiscordResponse response;
            try {
                response = client.send(post, token);
            } catch (IllegalStateException e) {
                return new Failed(refusedToken(e, post, attempt));
            }
            if (response instanceof DiscordResponse.Ok(var id)) {
                return new Landed(posted(post, id, digest));
            }
            LOG.warn("post role={} attempt={} response={}", post.role().wire(), attempt, response);
            if (response instanceof DiscordResponse.ClientError) {
                return new Failed(new Refused(errorOf(response), DeliveryResult.REASON_DISCORD_4XX));
            }
            Duration wait = waitFor(response, attempt);
            // Checked again after the sleep, which may overrun.
            if (!startsInTime(event, wait) || !slept(wait) || !startsInTime(event, Duration.ZERO)) {
                return new Failed(new Transient(errorOf(response), retryAfterOf(response)));
            }
        }
    }

    /// Only the client's own token check is a rejection; any other illegal state is a bug and propagates.
    private static Refused refusedToken(IllegalStateException e, Post post, int attempt) {
        if (!TOKEN_MALFORMED.equals(e.getMessage())) {
            throw e;
        }
        LOG.warn("post role={} attempt={} response={}", post.role().wire(), attempt, TOKEN_MALFORMED);
        return new Refused(TOKEN_MALFORMED, TOKEN_MALFORMED);
    }

    private PostedMessage posted(Post post, String messageId, String digest) {
        return new PostedMessage(post.role(), post.channelId(), messageId, clock.instant(), digest);
    }

    private boolean startsInTime(AlertEvent event, Duration wait) {
        return clock.instant().plus(wait).isBefore(event.deadline());
    }

    /// False when the wait was interrupted; the thread keeps its interrupt flag.
    private boolean slept(Duration wait) {
        try {
            sleeper.sleep(wait);
            return true;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return false;
        }
    }

    private Duration waitFor(DiscordResponse response, int failures) {
        Duration wait = switch (response) {
            case DiscordResponse.RateLimited(var retryAfter, _) -> retryAfter;
            case DiscordResponse.ServerError _, DiscordResponse.TransportError _ -> backoff(failures);
            case DiscordResponse.Ok _, DiscordResponse.ClientError _ ->
                throw new IllegalArgumentException("never retried");
        };
        return wait.compareTo(MIN_WAIT) < 0 ? MIN_WAIT : wait;
    }

    /// Equal jitter: half of the exponential base is certain, the other half random.
    private Duration backoff(int failures) {
        long doubled = BACKOFF_BASE.toMillis() << Math.min(failures - 1, MAX_DOUBLINGS);
        long half = Math.min(doubled, BACKOFF_CAP.toMillis()) / 2;
        return Duration.ofMillis(half + random.nextLong(half + 1));
    }

    private static String errorOf(DiscordResponse response) {
        return switch (response) {
            case DiscordResponse.RateLimited _ -> DeliveryResult.discordError(429);
            case DiscordResponse.ServerError(var status) -> DeliveryResult.discordError(status);
            case DiscordResponse.ClientError(var status, _) -> DeliveryResult.discordError(status);
            case DiscordResponse.TransportError(var error) -> error;
            case DiscordResponse.Ok _ -> throw new IllegalArgumentException("not a failure");
        };
    }

    private static Duration retryAfterOf(DiscordResponse response) {
        return response instanceof DiscordResponse.RateLimited(var retryAfter, _) ? retryAfter : null;
    }

    private static DeliveryResult result(List<PostedMessage> landed, Failure failure) {
        return switch (failure) {
            case Refused(var error, var reason) -> new DeliveryResult.Rejected(landed, error, reason);
            case Deadline _ -> landed.isEmpty()
                    ? new DeliveryResult.Expired()
                    : new DeliveryResult.Partial(landed, DeliveryResult.REASON_DEADLINE);
            case Transient(var error, var retryAfter) -> landed.isEmpty()
                    ? new DeliveryResult.Retryable(error, retryAfter)
                    : new DeliveryResult.Partial(landed, error);
        };
    }
}
