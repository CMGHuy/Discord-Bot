package capital.bomeo.dispatcher;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import capital.bomeo.dispatcher.discord.DiscordResponse;
import capital.bomeo.dispatcher.dispatch.LogContext;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.streams.DeliveryStats;
import capital.bomeo.dispatcher.streams.PlanEvent;
import capital.bomeo.dispatcher.streams.PlanState;
import java.io.IOException;
import java.io.InputStream;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.yaml.snakeyaml.Yaml;

/// v276 V276-38: one test per row of the Java 25 feature map (spec § Java side). Behaviour where
/// a feature has some; the smoke test's JVM evidence for runtime rows; source or class-file
/// evidence for syntax-only rows.
class FeatureMapTest {

    static final Path APP = Path.of(System.getProperty("basedir", ".")).toAbsolutePath().normalize();
    static final Path SVC = APP.getParent();
    static final Path MAIN = APP.resolve("src/main/java/capital/bomeo/dispatcher");
    static final Path CONTRACTS = Path.of(System.getProperty("contracts.dir")).toAbsolutePath().normalize();

    static String source(String relativeToMain) throws IOException {
        return Files.readString(MAIN.resolve(relativeToMain));
    }

    static List<Path> mainSources() throws IOException {
        try (Stream<Path> files = Files.walk(MAIN)) {
            return files.filter(p -> p.toString().endsWith(".java")).sorted().toList();
        }
    }

    static String allMainSources() throws IOException {
        StringBuilder all = new StringBuilder();
        for (Path p : mainSources()) {
            all.append(Files.readString(p)).append('\n');
        }
        return all.toString();
    }

    static List<String> permitted(Class<?> sealed) {
        return Arrays.stream(sealed.getPermittedSubclasses()).map(Class::getSimpleName).sorted().toList();
    }

    static AlertEvent single() throws Exception {
        return EnvelopeCodec.decode(Files.readAllBytes(CONTRACTS.resolve("fixtures/alert-event/alert-single.json")));
    }

    @Test
    void jep395RecordsCarryTheWireAndStateTypes() {
        Stream.of(AlertEvent.class, Post.class, PlanState.class, DeliveryStats.class,
                PlanEvent.PlanCreated.class, PlanEvent.PlanEnded.class, PlanEvent.PlanCancelled.class,
                PlanEvent.TradeClosed.class, PlanEvent.MarketStatusChanged.class)
                .forEach(type -> assertThat(type.isRecord()).as(type.getName()).isTrue());
    }

    @Test
    void jep409SealedHierarchiesAreClosed() {
        assertThat(DiscordResponse.class.isSealed()).isTrue();
        assertThat(permitted(DiscordResponse.class))
                .containsExactly("ClientError", "Ok", "RateLimited", "ServerError", "TransportError");
        assertThat(permitted(DeliveryResult.class))
                .containsExactly("Delivered", "Expired", "Partial", "Rejected", "Retryable");
        assertThat(permitted(PlanEvent.class))
                .containsExactly("MarketStatusChanged", "PlanCancelled", "PlanCreated", "PlanEnded", "TradeClosed");
    }

    @Test
    void jep441And440And456PatternSwitchesAreExhaustiveWithoutDefault() throws IOException {
        String codec = source("result/ResultCodec.java");
        assertThat(codec).containsPattern("case\\s+\\w+\\(\\s*\\w+\\s+\\w+");   // a record pattern
        assertThat(codec).containsPattern("case\\s+\\w+\\s+_\\s*->");           // an unnamed pattern
        String state = source("streams/PlanState.java");
        for (String type : List.of("PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged")) {
            assertThat(state).containsPattern("case\\s+(PlanEvent\\.)?" + type + "\\b");
        }
        for (String src : List.of(state, codec, source("dispatch/Dispatcher.java"))) {
            assertThat(src).doesNotContainPattern("\\bdefault\\s*(->|:)");
        }
    }

    @Test
    void jep431SequencedCollectionsReplaceIndexArithmetic() throws IOException {
        assertThat(allMainSources()).containsPattern("\\.get(First|Last)\\(\\)");
    }

    @Test
    @SuppressWarnings("unchecked")
    void jep444VirtualThreadsAreOn() throws IOException {
        Map<String, Object> yml;
        try (InputStream in = Files.newInputStream(APP.resolve("src/main/resources/application.yml"))) {
            yml = new Yaml().load(in);
        }
        Map<String, Object> threads = (Map<String, Object>) ((Map<String, Object>) yml.get("spring")).get("threads");
        assertThat(((Map<String, Object>) threads.get("virtual")).get("enabled")).isEqualTo(true);
    }

    @Test
    void jep506ScopedValuesAreBoundOnlyInsideTheScope() throws Exception {
        AlertEvent event = single();
        String inside = LogContext.run(event, LogContext.EVENT_ID::get);
        assertThat(inside).isEqualTo(event.eventId());
        assertThat(LogContext.EVENT_ID.isBound()).isFalse();
        assertThat(allMainSources()).doesNotContain("ThreadLocal", "MDC.put");
    }

    @Test
    void jep513ConstructorsValidateBeforeDelegating() throws IOException {
        assertThatThrownBy(() -> new PlanState((PlanEvent.PlanCreated) null)).isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new DeliveryStats((Instant) null)).isInstanceOf(NullPointerException.class);
        assertThatThrownBy(() -> new DeliveryStats(Instant.parse("2026-12-17T10:00:30Z")))
                .isInstanceOf(IllegalArgumentException.class);
        assertThat(statementsBeforeThis(source("streams/PlanState.java"), "PlanState\\((PlanEvent\\.)?PlanCreated\\s+\\w+\\)"))
                .isGreaterThanOrEqualTo(2);
        assertThat(statementsBeforeThis(source("streams/DeliveryStats.java"), "DeliveryStats\\(Instant\\s+\\w+\\)"))
                .isGreaterThanOrEqualTo(2);
    }

    /// Counts the `;`-terminated statements between a constructor's `{` and its `this(` call.
    static int statementsBeforeThis(String src, String signature) {
        Matcher m = Pattern.compile("(?s)" + signature + "\\s*\\{(.*?)\\bthis\\(").matcher(src);
        assertThat(m.find()).as("constructor " + signature + " delegating with this(...)").isTrue();
        // The last group is the body: `signature` may hold groups of its own.
        return (int) m.group(m.groupCount()).chars().filter(c -> c == ';').count();
    }

    @Test
    void jep510TheKdfApiDerivesThePythonKey() throws IOException {
        assertThat(HexFormat.of().formatHex(EnvelopeVerifier.topicKey("test-secret")))
                .isEqualTo("657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0");
        assertThat(source("envelope/EnvelopeVerifier.java")).contains("KDF.getInstance(\"HKDF-SHA256\")");
    }

    @Test
    void jep485GatherersWindowTheStatsAndTheCli() throws IOException {
        assertThat(source("web/StatsController.java")).contains("Gatherers.windowSliding(");
        assertThat(Files.readString(SVC.resolve("tools/ReplayDlq.java"))).contains("Gatherers.windowFixed(");
    }

    @Test
    void jep511And512And458TheCliIsOneCompactSourceFile() throws IOException {
        String cli = Files.readString(SVC.resolve("tools/ReplayDlq.java"));
        assertThat(cli).contains("import module java.base;", "import module java.net.http;");
        assertThat(cli).containsPattern("(?m)^void main\\(String\\[\\] args\\)");
        assertThat(cli).doesNotContainPattern("(?m)^\\s*(public\\s+|final\\s+)*class\\s+ReplayDlq\\b");
    }

    @Test
    void jep467EveryPublicTypeHasAMarkdownDocComment() throws IOException {
        Pattern publicType = Pattern.compile("(?m)^public\\s+(final\\s+|abstract\\s+|sealed\\s+|non-sealed\\s+)*"
                + "(class|interface|record|enum|@interface)\\s");
        for (Path file : mainSources()) {
            String src = Files.readString(file);
            assertThat(src).as(file + " uses /** */").doesNotContain("/**");
            Matcher m = publicType.matcher(src);
            if (m.find()) {
                List<String> before = src.substring(0, m.start()).lines()
                        .filter(l -> !l.isBlank() && !l.strip().startsWith("@")).toList();
                assertThat(before.getLast().strip()).as(file + ": line above the public type").startsWith("///");
            }
        }
    }

    @Test
    void jep483And514And515And519And518And520TheEntrypointSetsWhatTheSmokeTestChecks() throws IOException {
        String entrypoint = Files.readString(SVC.resolve("entrypoint.sh"));
        assertThat(entrypoint).contains("-XX:AOTCache=", "-XX:AOTCacheOutput=", "-XX:+UseCompactObjectHeaders",
                "-XX:StartFlightRecording=", "maxsize=16m", "jdk.InitialEnvironmentVariable#enabled=false", "method-timing=", "-Xlog:aot",
                "DiscordClient::send", "PlanStateProcessor::process");
        // Code only: the header comments name the same evidence.
        String smoke = Files.readString(SVC.resolve("smoke-test.sh")).lines()
                .filter(l -> !l.strip().startsWith("#")).collect(Collectors.joining("\n"));
        for (String check : List.of("check_aot", "check_flags", "check_jfr")) {
            assertThat(smoke).as(check + " is called").containsPattern("(?m)^" + check + "$");
        }
        assertThat(smoke).contains("VM.flags", "-XX:+UseCompactObjectHeaders", "jdk.MethodTiming", "[aot", "VmRSS");
        assertThat(Files.readString(SVC.resolve("Dockerfile"))).contains("entrypoint.sh train");
    }

    @Test
    void jep509CpuTimeProfilingStaysOutOfTheProductionImage() throws IOException {
        String dockerfile = Files.readString(SVC.resolve("Dockerfile"));
        List<String> froms = dockerfile.lines().filter(l -> l.startsWith("FROM ")).toList();
        assertThat(froms.getLast()).isEqualTo("FROM base AS runtime");
        int profiling = dockerfile.indexOf("FROM base AS profiling");
        int runtime = dockerfile.indexOf("FROM base AS runtime");
        assertThat(dockerfile.indexOf("jdk.CPUTimeSample")).isBetween(profiling, runtime);
        assertThat(dockerfile.lastIndexOf("jdk.CPUTimeSample")).isBetween(profiling, runtime);
        assertThat(Files.readString(SVC.resolve("entrypoint.sh"))).doesNotContain("CPUTimeSample");
        String pom = Files.readString(APP.resolve("pom.xml"));
        int profile = pom.indexOf("<id>profiling</id>");
        assertThat(profile).isPositive();
        assertThat(pom.indexOf("jdk.CPUTimeSample")).isBetween(profile, pom.indexOf("</profile>", profile));
    }

    @Test
    void jep505And502PreviewsStayInTheCliAndProductionClassesAreFinalOnly() throws IOException {
        assertThat(allMainSources()).doesNotContain("StructuredTaskScope", "StableValue");
        assertThat(Files.readString(APP.resolve("pom.xml"))).doesNotContain("--enable-preview");
        assertThat(Files.readString(SVC.resolve("tools/ReplayDlq.java"))).contains("StructuredTaskScope", "StableValue");
        List<Path> classes;
        try (Stream<Path> files = Files.walk(APP.resolve("target/classes"))) {
            classes = files.filter(p -> p.toString().endsWith(".class")).toList();
        }
        assertThat(classes).hasSizeGreaterThanOrEqualTo(mainSources().size());
        for (Path file : classes) {
            ByteBuffer head = ByteBuffer.wrap(Files.readAllBytes(file));
            int minor = Short.toUnsignedInt(head.getShort(4));
            assertThat(Short.toUnsignedInt(head.getShort(6))).as(file + ": major (Java 25)").isEqualTo(69);
            assertThat(minor).as(file + ": preview class files carry 0xFFFF").isZero();
        }
    }

    static final List<Integer> JEPS = List.of(395, 409, 441, 440, 456, 431, 444, 506, 513, 510, 485, 511, 512,
            458, 467, 483, 514, 515, 519, 518, 520, 509, 505, 502);

    @Test
    void theReadmeCarriesEveryRowAndEveryLinkResolves() throws IOException {
        String readme = Files.readString(SVC.resolve("README.md"));
        for (int jep : JEPS) {
            assertThat(readme).as("JEP " + jep).containsPattern("\\b" + jep + "\\b");
        }
        assertThat(readme).contains("Foreign Function & Memory", "Class-File API", "Vector API", "Shenandoah", "507",
                "docker compose --profile dispatcher up", "alerts.v1.dlq", "plan-state.v1", "delivery-stats.v1",
                "etoro-demo-executor");
        Matcher link = Pattern.compile("\\]\\(([^)#]+)(#[^)]*)?\\)").matcher(readme);
        int links = 0;
        while (link.find()) {
            String target = link.group(1);
            if (!target.startsWith("http")) {
                assertThat(SVC.resolve(target)).as("README link " + target).exists();
                links++;
            }
        }
        assertThat(links).isGreaterThanOrEqualTo(20);
        assertThat(readme).doesNotContainPattern("(?i)discord(app)?\\.com/api/webhooks|167\\.233\\.");
    }
}
