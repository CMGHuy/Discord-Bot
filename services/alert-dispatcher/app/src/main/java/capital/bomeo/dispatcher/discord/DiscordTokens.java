package capital.bomeo.dispatcher.discord;

/// The two bot tokens. A shadow envelope never posts with the live one; `toString` masks both.
public record DiscordTokens(String live, String shadow) {

    public String forShadow(boolean shadow) {
        return shadow ? required(this.shadow, "shadow_token_missing") : required(live, "live_token_missing");
    }

    private static String required(String token, String error) {
        if (token == null || token.isBlank()) {
            throw new IllegalStateException(error);
        }
        return token;
    }

    @Override
    public String toString() {
        return "DiscordTokens[live=***, shadow=***]";
    }
}
