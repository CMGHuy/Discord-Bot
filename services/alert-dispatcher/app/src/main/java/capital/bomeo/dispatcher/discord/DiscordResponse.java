package capital.bomeo.dispatcher.discord;

import java.time.Duration;

/// The closed set of outcomes of one create-message call (v276).
public sealed interface DiscordResponse {

    /// Discord created the message (or matched the nonce); `messageId` keeps every digit of the snowflake.
    record Ok(String messageId) implements DiscordResponse {}

    /// Nothing was created: wait `retryAfter`. `global` marks the bot-wide limit.
    record RateLimited(Duration retryAfter, boolean global) implements DiscordResponse {}

    /// A 5xx answer.
    record ServerError(int status) implements DiscordResponse {}

    /// A 4xx answer other than 429; `body` is Discord's error text, cut to 500 characters.
    record ClientError(int status, String body) implements DiscordResponse {}

    /// No usable answer: `transport_timeout`, `transport_io` or `transport_bad_body`.
    record TransportError(String error) implements DiscordResponse {}
}
