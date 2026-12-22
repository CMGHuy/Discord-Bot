package capital.bomeo.dispatcher.discord;

import capital.bomeo.dispatcher.envelope.Post;
import java.io.IOException;
import java.net.SocketTimeoutException;
import java.net.http.HttpClient;
import java.net.http.HttpTimeoutException;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.client.ResourceAccessException;
import org.springframework.web.client.RestClient;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/// Creates one Discord message per [Post]: JSON, or multipart when it carries a chart. The token is used
/// for the `Authorization` header only and appears in no log line or exception message.
public class DiscordClient {

    public static final String ROUTE = "POST /channels/{channel_id}/messages";
    public static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(3);
    public static final Duration READ_TIMEOUT = Duration.ofSeconds(10);

    /// Discord's required form, `DiscordBot ($url, $version)`; the version is this module's.
    private static final String USER_AGENT = "DiscordBot (https://bomeo-capital.com, 1.0.0)";
    private static final int ERROR_BODY_LIMIT = 500;
    private static final JsonMapper MAPPER = JsonMapper.builder().build();

    private final RestClient http;
    private final RateLimiter limiter;

    public DiscordClient(RestClient.Builder builder, RateLimiter limiter, String baseUrl) {
        this(builder, limiter, baseUrl, CONNECT_TIMEOUT, READ_TIMEOUT);
    }

    public DiscordClient(RestClient.Builder builder, RateLimiter limiter, String baseUrl, Duration connectTimeout,
            Duration readTimeout) {
        var factory = new JdkClientHttpRequestFactory(HttpClient.newBuilder().connectTimeout(connectTimeout).build());
        factory.setReadTimeout(readTimeout);
        this.http = builder.baseUrl(baseUrl).requestFactory(factory).build();
        this.limiter = limiter;
    }

    /// Sends `post` unless the channel's bucket says to wait, in which case nothing leaves.
    public DiscordResponse send(Post post, String token) {
        requireHeaderSafe(token);
        Duration wait = limiter.waitFor(ROUTE, post.channelId());
        if (wait.isPositive()) {
            return new DiscordResponse.RateLimited(wait, false);
        }
        try {
            return exchange(post, token);
        } catch (ResourceAccessException e) {
            return transportError(e);
        }
    }

    /// The JDK client quotes a header value it refuses in its exception message, so refuse it here first.
    private static void requireHeaderSafe(String token) {
        if (token.chars().anyMatch(c -> c < ' ' || c > '~')) {
            throw new IllegalStateException("token_malformed");
        }
    }

    private DiscordResponse exchange(Post post, String token) {
        boolean multipart = post.attachment() != null;
        return http.post()
                .uri("/channels/{channelId}/messages", post.channelId())
                .header(HttpHeaders.AUTHORIZATION, "Bot " + token)
                .header(HttpHeaders.USER_AGENT, USER_AGENT)
                .contentType(multipart ? MediaType.MULTIPART_FORM_DATA : MediaType.APPLICATION_JSON)
                .body(body(post))
                .exchange((request, response) -> {
                    limiter.observe(ROUTE, post.channelId(),
                            RateLimiter.RateLimitHeaders.parse(response.getHeaders()::getFirst));
                    return map(response.getStatusCode().value(), response.getHeaders(),
                            response.getBody().readAllBytes());
                });
    }

    static Map<String, Object> payload(Post post) {
        var payload = new LinkedHashMap<String, Object>();
        putIfPresent(payload, "content", post.content());
        payload.put("embeds", post.embeds());
        putIfPresent(payload, "components", post.components());
        payload.put("flags", post.flags());
        payload.put("nonce", post.nonce());
        payload.put("enforce_nonce", true);
        if (post.attachment() != null) {
            payload.put("attachments", List.of(Map.of("id", 0, "filename", post.attachment().filename())));
        }
        return payload;
    }

    private static void putIfPresent(Map<String, Object> payload, String key, Object value) {
        if (value != null) {
            payload.put(key, value);
        }
    }

    private static Object body(Post post) {
        byte[] json = MAPPER.writeValueAsBytes(payload(post));
        return post.attachment() == null ? json : parts(post, json);
    }

    private static MultiValueMap<String, HttpEntity<?>> parts(Post post, byte[] json) {
        var jsonHeaders = new HttpHeaders();
        jsonHeaders.setContentType(MediaType.APPLICATION_JSON);
        var pngHeaders = new HttpHeaders();
        pngHeaders.setContentType(MediaType.IMAGE_PNG);
        var file = new ByteArrayResource(post.attachment().png()) {
            @Override
            public String getFilename() {
                return post.attachment().filename();
            }
        };
        var parts = new LinkedMultiValueMap<String, HttpEntity<?>>();
        parts.add("payload_json", new HttpEntity<>(new ByteArrayResource(json), jsonHeaders));
        parts.add("files[0]", new HttpEntity<>(file, pngHeaders));
        return parts;
    }

    static DiscordResponse map(int status, HttpHeaders headers, byte[] body) {
        if (status >= 200 && status < 300) {
            return created(body);
        }
        if (status == 429) {
            return rateLimited(headers, body);
        }
        if (status >= 500) {
            return new DiscordResponse.ServerError(status);
        }
        String text = new String(body, StandardCharsets.UTF_8);
        return new DiscordResponse.ClientError(status, text.substring(0, Math.min(text.length(), ERROR_BODY_LIMIT)));
    }

    private static DiscordResponse created(byte[] body) {
        JsonNode id = tree(body).path("id");
        if (id.isString() || id.isNumber()) {
            return new DiscordResponse.Ok(id.asString());
        }
        return new DiscordResponse.TransportError("transport_bad_body");
    }

    private static DiscordResponse rateLimited(HttpHeaders headers, byte[] body) {
        JsonNode json = tree(body);
        JsonNode inBody = json.path("retry_after");
        Duration retryAfter = inBody.isNumber() ? seconds(inBody.asDouble()) : headerRetryAfter(headers);
        boolean global = json.path("global").asBoolean(false)
                || "true".equalsIgnoreCase(headers.getFirst("X-RateLimit-Global"));
        return new DiscordResponse.RateLimited(retryAfter, global);
    }

    private static Duration headerRetryAfter(HttpHeaders headers) {
        Duration parsed = RateLimiter.RateLimitHeaders.parse(headers::getFirst).retryAfter();
        return parsed == null ? Duration.ofSeconds(1) : parsed;
    }

    private static Duration seconds(double value) {
        return Duration.ofMillis((long) Math.ceil(value * 1000));
    }

    /// An empty or non-JSON body reads as a missing node, so every lookup on it falls back.
    private static JsonNode tree(byte[] body) {
        try {
            return MAPPER.readTree(body);
        } catch (JacksonException e) {
            return MAPPER.missingNode();
        }
    }

    private static DiscordResponse transportError(ResourceAccessException error) {
        for (Throwable cause = error.getCause(); cause != null; cause = cause.getCause()) {
            if (cause instanceof HttpTimeoutException || cause instanceof SocketTimeoutException) {
                return new DiscordResponse.TransportError("transport_timeout");
            }
        }
        return new DiscordResponse.TransportError("transport_io");
    }
}
