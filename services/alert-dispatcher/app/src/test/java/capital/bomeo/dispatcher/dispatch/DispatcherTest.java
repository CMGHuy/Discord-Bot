package capital.bomeo.dispatcher.dispatch;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import capital.bomeo.dispatcher.discord.DiscordClient;
import capital.bomeo.dispatcher.discord.DiscordResponse;
import capital.bomeo.dispatcher.discord.DiscordResponse.*;
import capital.bomeo.dispatcher.discord.DiscordTokens;
import capital.bomeo.dispatcher.discord.RateLimiter;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.envelope.Role;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.result.DeliveryResult.*;
import capital.bomeo.dispatcher.result.PostDigest;
import capital.bomeo.dispatcher.result.PostedMessage;
import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.*;
import java.util.*;
import java.util.function.Consumer;
import java.util.random.RandomGenerator;
import org.junit.jupiter.api.Test;
import org.slf4j.LoggerFactory;
import org.springframework.web.client.RestClient;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-29: one envelope -> one DeliveryResult (spec § Fencing rules 1 and 3; Global Constraints, Result).
class DispatcherTest {

    static final Instant NOW = Instant.parse("2026-12-16T15:00:05Z");
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final RandomGenerator ZERO = () -> 0L;

    static final class MutableClock extends Clock {
        Instant now = NOW;
        public Instant instant() { return now; }
        public ZoneId getZone() { return ZoneOffset.UTC; }
        public Clock withZone(ZoneId zone) { return this; }
    }

    record Call(Role role, String nonce, String token, Instant at) {}

    /// A DiscordClient that answers from a script; each answer may take time on the clock.
    static final class Scripted extends DiscordClient {
        final MutableClock clock;
        final Deque<Object[]> script = new ArrayDeque<>();
        final List<Call> calls = new ArrayList<>();
        Scripted(MutableClock clock) {
            super(RestClient.builder(), new RateLimiter(clock), "http://unused.invalid");
            this.clock = clock;
        }
        Scripted then(DiscordResponse response) { return then(response, Duration.ZERO); }
        Scripted then(DiscordResponse response, Duration takes) { script.add(new Object[] {response, takes}); return this; }
        @Override public DiscordResponse send(Post post, String token) {
            calls.add(new Call(post.role(), post.nonce(), token, clock.now));
            Object[] next = Objects.requireNonNull(script.poll(), "unscripted send");
            clock.now = clock.now.plus((Duration) next[1]);
            return (DiscordResponse) next[0];
        }
    }

    final MutableClock clock = new MutableClock();
    final Scripted discord = new Scripted(clock);
    final List<Duration> waits = new ArrayList<>();

    Dispatcher dispatcher(DiscordTokens tokens, RandomGenerator random) {
        return new Dispatcher(discord, tokens, clock, random, d -> { waits.add(d); clock.now = clock.now.plus(d); });
    }

    DeliveryResult dispatch(AlertEvent event) { return dispatcher(new DiscordTokens("live", "shadow"), ZERO).dispatch(event); }

    /// The committed fixture, re-timed to NOW and edited, decoded through the real codec.
    static AlertEvent event(String fixture, Duration deadlineIn, Consumer<ObjectNode> edit) throws Exception {
        Path file = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", fixture + ".json");
        ObjectNode node = (ObjectNode) JSON.readTree(Files.readAllBytes(file));
        node.put("handed_off_at", NOW.toString());
        node.put("deadline", NOW.plus(deadlineIn).toString());
        edit.accept(node);
        return EnvelopeCodec.decode(JSON.writeValueAsBytes(node));
    }

    static AlertEvent twoPosts(Duration deadlineIn) throws Exception { return event("alert-single", deadlineIn, n -> {}); }

    PostedMessage landed(Post post, String id, Instant at) {
        return new PostedMessage(post.role(), post.channelId(), id, at, PostDigest.of(post));
    }

    @Test
    void deliversEveryPostInOrderWithItsNonceAndDigest() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new Ok("501"), Duration.ofMillis(300)).then(new Ok("502"), Duration.ofMillis(400));

        DeliveryResult result = dispatch(event);

        Post mirror = event.posts().getFirst(), full = event.posts().getLast();
        assertThat(result).isEqualTo(new Delivered(List.of(
                landed(mirror, "501", NOW.plusMillis(300)), landed(full, "502", NOW.plusMillis(700)))));
        assertThat(discord.calls).extracting(Call::role).containsExactly(Role.MIRROR, Role.FULL);
        assertThat(discord.calls).extracting(Call::nonce).containsExactly(mirror.nonce(), full.nonce());
        assertThat(discord.calls).extracting(Call::token).containsOnly("live");
    }

    @Test
    void aShadowEnvelopeUsesTheShadowToken() throws Exception {
        discord.then(new Ok("1")).then(new Ok("2"));
        dispatch(event("alert-single", Duration.ofSeconds(20), n -> n.put("shadow", true)));
        assertThat(discord.calls).extracting(Call::token).containsOnly("shadow");
    }

    @Test
    void aMissingShadowTokenIsRejectedBeforeAnyRequest() throws Exception {
        AlertEvent event = event("alert-single", Duration.ofSeconds(20), n -> n.put("shadow", true));
        DeliveryResult result = dispatcher(new DiscordTokens("live", ""), ZERO).dispatch(event);
        assertThat(result).isEqualTo(new Rejected("shadow_token_missing", "token_missing"));
        assertThat(discord.calls).isEmpty();
    }

    @Test
    void aPassedDeadlineExpiresWithoutARequest() throws Exception {
        assertThat(dispatch(twoPosts(Duration.ofSeconds(-1)))).isEqualTo(new Expired());
        assertThat(discord.calls).isEmpty();
    }

    @Test
    void theDeadlineIsCheckedBeforeEveryPost() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new Ok("501"), Duration.ofSeconds(21));
        assertThat(dispatch(event)).isEqualTo(new Partial(
                List.of(landed(event.posts().getFirst(), "501", NOW.plusSeconds(21))), "deadline_passed"));
        assertThat(discord.calls).hasSize(1);
    }

    @Test
    void a429IsRetriedInPlaceAfterRetryAfterWithTheSameNonce() throws Exception {
        discord.then(new RateLimited(Duration.ofMillis(2500), false)).then(new Ok("501")).then(new Ok("502"));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(20)))).isInstanceOf(Delivered.class);
        assertThat(waits).containsExactly(Duration.ofMillis(2500));
        assertThat(discord.calls.get(0).nonce()).isEqualTo(discord.calls.get(1).nonce());
    }

    @Test
    void a429WhoseRetryWouldPassTheDeadlineIsRetryable() throws Exception {
        discord.then(new RateLimited(Duration.ofMillis(2500), false));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(2)))).isEqualTo(new Retryable("discord_429", Duration.ofMillis(2500)));
        assertThat(waits).isEmpty();
    }

    @Test
    void aZeroRetryAfterStillWaitsTheMinimum() throws Exception {
        discord.then(new RateLimited(Duration.ZERO, true)).then(new Ok("1")).then(new Ok("2"));
        dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(waits).containsExactly(Dispatcher.MIN_WAIT);
    }

    @Test
    void serverErrorsBackOffWithEqualJitterUntilTheDeadline() throws Exception {
        for (int i = 0; i < 4; i++) discord.then(new ServerError(503));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(1)))).isEqualTo(new Retryable("discord_503", null));
        assertThat(waits).containsExactly(Duration.ofMillis(125), Duration.ofMillis(250), Duration.ofMillis(500));
        assertThat(discord.calls).extracting(Call::role).containsOnly(Role.MIRROR);   // the full alert never goes alone
    }

    @Test
    void jitterStaysBetweenHalfAndTheWholeBase() throws Exception {
        discord.then(new ServerError(502)).then(new Ok("1")).then(new Ok("2"));
        dispatcher(new DiscordTokens("live", "shadow"), new SplittableRandom(7)).dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(waits.getFirst()).isBetween(Duration.ofMillis(125), Duration.ofMillis(250));
    }

    @Test
    void aLostResponseIsRetriedWithTheSameNonceAndReturnsTheSameMessage() throws Exception {
        discord.then(new TransportError("transport_timeout"), Duration.ofSeconds(10)).then(new Ok("777")).then(new Ok("778"));
        DeliveryResult result = dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(result.posts()).extracting(PostedMessage::messageId).containsExactly("777", "778");
        assertThat(discord.calls.get(0).nonce()).isEqualTo(discord.calls.get(1).nonce());
    }

    @Test
    void aMirrorThenA503UntilTheDeadlineIsPartial() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(1));
        discord.then(new Ok("501"));
        for (int i = 0; i < 4; i++) discord.then(new ServerError(503));
        assertThat(dispatch(event)).isEqualTo(new Partial(
                List.of(landed(event.posts().getFirst(), "501", NOW)), "discord_503"));
    }

    @Test
    void aClientErrorIsRejectedAndStops() throws Exception {
        discord.then(new ClientError(400, "{\"code\":50035}"));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(20)))).isEqualTo(new Rejected("discord_400", "discord_4xx"));
        assertThat(discord.calls).hasSize(1);
        assertThat(waits).isEmpty();
    }

    /// The bot posts the rest itself, and must know the mirror is already out.
    @Test
    void aClientErrorAfterALandedMirrorCarriesTheMirror() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new Ok("501")).then(new ClientError(400, "{\"code\":50035}"));
        DeliveryResult result = dispatch(event);
        assertThat(result.kind()).isEqualTo("rejected");
        assertThat(result.posts()).containsExactly(landed(event.posts().getFirst(), "501", NOW));
        assertThat(discord.calls).hasSize(2);
        assertThat(waits).isEmpty();
    }

    /// A digest that cannot be computed must fail before Discord accepts anything: the record is consumed again.
    @Test
    void aPostWithoutADigestFailsBeforeAnyRequest() throws Exception {
        String json = JSON.writeValueAsString(JSON.readTree(Files.readAllBytes(
                Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json"))));
        int lastEmbeds = json.lastIndexOf("\"embeds\":[{") + "\"embeds\":[{".length();
        byte[] edited = (json.substring(0, lastEmbeds) + "\"x\":1e400," + json.substring(lastEmbeds))
                .replaceAll("\"deadline\":\"[^\"]*\"", "\"deadline\":\"" + NOW.plusSeconds(20) + "\"")
                .getBytes(java.nio.charset.StandardCharsets.UTF_8);
        AlertEvent event = EnvelopeCodec.decode(edited);
        discord.then(new Ok("501")).then(new Ok("502"));
        assertThatThrownBy(() -> dispatch(event)).isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("non-finite");
        assertThat(discord.calls).isEmpty();
    }

    @Test
    void anAlreadyPostedMirrorIsEchoedWithoutARequest() throws Exception {
        AlertEvent event = event("alert-single", Duration.ofSeconds(20),
                n -> ((ObjectNode) n.get("posts").get(0)).put("already_posted_message_id", "1300000000000000001"));
        discord.then(new Ok("502"));
        DeliveryResult result = dispatch(event);
        assertThat(result.posts()).extracting(PostedMessage::messageId).containsExactly("1300000000000000001", "502");
        assertThat(discord.calls).extracting(Call::role).containsExactly(Role.FULL);
    }

    @Test
    void anInterruptedWaitEndsAsTheFailureItWasWaitingOn() throws Exception {
        discord.then(new ServerError(503));
        Dispatcher d = new Dispatcher(discord, new DiscordTokens("live", "shadow"), clock, ZERO,
                w -> { throw new InterruptedException(); });
        assertThat(d.dispatch(twoPosts(Duration.ofSeconds(20)))).isEqualTo(new Retryable("discord_503", null));
        assertThat(Thread.interrupted()).isTrue();                     // restored, and cleared for the next test
    }

    @Test
    void aMissingLiveTokenIsRejectedBeforeAnyRequest() throws Exception {
        DeliveryResult result = dispatcher(new DiscordTokens(" ", "shadow"), ZERO).dispatch(twoPosts(Duration.ofSeconds(20)));
        assertThat(result).isEqualTo(new Rejected("live_token_missing", "token_missing"));
        assertThat(discord.calls).isEmpty();
    }

    /// The real client refuses the token before any request; the bot then posts the row itself.
    @Test
    void aMalformedTokenIsRejectedAndNeverLogged() throws Exception {
        DiscordClient real = new DiscordClient(RestClient.builder(), new RateLimiter(clock), "http://unused.invalid");
        Dispatcher d = new Dispatcher(real, new DiscordTokens("sec\nret", "shadow"), clock, ZERO, waits::add);
        AlertEvent event = twoPosts(Duration.ofSeconds(20));

        List<String> lines = logged(() -> assertThat(d.dispatch(event))
                .isEqualTo(new Rejected("token_malformed", "token_malformed")));

        assertThat(waits).isEmpty();
        assertThat(lines).isNotEmpty().noneMatch(line -> line.contains("sec") || line.contains("ret\n"));
    }

    @Test
    void theBackoffStopsGrowingAtItsCap() throws Exception {
        for (int i = 0; i < 7; i++) discord.then(new ServerError(503));
        discord.then(new Ok("1")).then(new Ok("2"));
        assertThat(dispatch(twoPosts(Duration.ofSeconds(20)))).isInstanceOf(Delivered.class);
        assertThat(waits).extracting(Duration::toMillis).containsExactly(125L, 250L, 500L, 1000L, 2000L, 2000L, 2000L);
    }

    @Test
    void logsOneWarnPerFailedRequestAndOneInfoPerEnvelope() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new ServerError(503)).then(new Ok("1")).then(new Ok("2"));
        assertThat(logged(() -> dispatch(event))).containsExactly(
                "WARN post role=mirror attempt=1 response=ServerError[status=503]",
                "INFO dispatched result=delivered landed=2/2");
    }

    /// A sleep may overrun: nothing is sent at or past the deadline, when the bot may already post the row.
    @Test
    void anOversleptWaitSendsNothingAtTheDeadline() throws Exception {
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        discord.then(new RateLimited(Duration.ofMillis(2500), false)).then(new Ok("501")).then(new Ok("502"));
        Dispatcher d = new Dispatcher(discord, new DiscordTokens("live", "shadow"), clock, ZERO,
                w -> clock.now = event.deadline());
        assertThat(d.dispatch(event)).isEqualTo(new Retryable("discord_429", Duration.ofMillis(2500)));
        assertThat(discord.calls).hasSize(1);
    }

    @Test
    void anyOtherIllegalStateOfTheClientPropagates() throws Exception {
        DiscordClient broken = new DiscordClient(RestClient.builder(), new RateLimiter(clock), "http://unused.invalid") {
            @Override public DiscordResponse send(Post post, String token) { throw new IllegalStateException("other"); }
        };
        Dispatcher d = new Dispatcher(broken, new DiscordTokens("live", "shadow"), clock, ZERO, waits::add);
        AlertEvent event = twoPosts(Duration.ofSeconds(20));
        assertThatThrownBy(() -> d.dispatch(event)).isInstanceOf(IllegalStateException.class).hasMessage("other");
    }

    static List<String> logged(Runnable action) {
        Logger logger = (Logger) LoggerFactory.getLogger(Dispatcher.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        logger.addAppender(appender);
        try {
            action.run();
        } finally {
            logger.detachAppender(appender);
        }
        return appender.list.stream().map(e -> e.getLevel() + " " + e.getFormattedMessage()).toList();
    }
}
