# v276 — Java 25 + Kafka alert dispatcher, part 10b: the Java 25 feature map and the README

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-38 and V276-38b, split from part 10 (`_10-java-image-cli.md`) for the 1500-line cap; that part's header (abbreviations, consumed contracts, image decisions) applies here too. V276-38 proves every row of the spec's Java 25 feature map with one test: a behavioural test where the feature has observable behaviour, the JVM's own evidence through V276-36's smoke test for the runtime rows, and source or class-file evidence for syntax-only rows. V276-38b writes the recruiter-facing README and ties its feature table to that test.

Abbreviations (index): `SVC` = `services/alert-dispatcher`, `J` = `SVC/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `SVC/app/src/test/java/capital/bomeo/dispatcher`.

Every Java task verifies with `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=<Class>`. No task runs the full Python suite. The controller commits, and each commit step names the files and the message only.

# Phase 10b — Feature map and README

### Task V276-38: Java 25 feature-map test: one test per row

**Model:** sonnet — each row's evidence is pinned below; the work is reading the right file or calling the right type.

First half of ledger row V276-38 (split at the 20 KB cap). V276-38b writes `SVC/README.md` and adds the test that ties its table to this one.

**Files:**
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/FeatureMapTest.java`

**Interfaces:**
- Consumes (all by the names in the ledger and the part 10 header): `AlertEvent`, `Post`, `Attachment`, `EnvelopeCodec.decode(byte[])`, `EnvelopeVerifier.topicKey(String)` (`J/envelope`); `DiscordResponse` (`J/discord`); `DeliveryResult`, `ResultCodec` (`J/result`); `PlanEvent` and its nested records, `PlanState(PlanEvent.PlanCreated)` (throws `NullPointerException` on null), `DeliveryStats(Instant)` (throws `NullPointerException` on null and `IllegalArgumentException` off a whole minute) (`J/streams`); `LogContext.run`, `LogContext.EVENT_ID` (`J/dispatch`); `StatsController` (`J/web`); V276-24's `application.yml` (`spring.threads.virtual.enabled: true`); V276-36's `Dockerfile`, `entrypoint.sh`, `smoke-test.sh` and the `profiling` profile; V276-37's `tools/ReplayDlq.java`.
- Produces: `FeatureMapTest`, with constants `APP`, `SVC`, `MAIN` (the main source root) and `CONTRACTS`, and the helper `static String source(String relativeToMain)`. V276-38b appends one test that uses them.

**Decisions this task pins (spec § Java side, "Java 25 feature map"):**
- **Evidence per row.** A behavioural assertion wherever the feature has behaviour (records, sealed hierarchies, scoped values, JEP 513 constructors, the KDF). Runtime rows (AOT cache, compact headers, JFR) are proven by `smoke-test.sh` from the JVM's own output. This test pins that the entrypoint sets them and that the smoke test checks them, so neither can drift away silently. Syntax-only rows (patterns, module imports, compact source, Markdown comments) get source evidence. The "final features only in production" rule gets class-file evidence: every production class has minor version 0, never the preview marker `0xFFFF`.
- Unnamed variables (456) need no test (spec). The unnamed pattern in `ResultCodec` is asserted anyway, because the same regex scan reads that file.

- [ ] **Step 1: Write the test**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/FeatureMapTest.java`:

```java
package capital.bomeo.dispatcher;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import capital.bomeo.dispatcher.discord.DiscordResponse;
import capital.bomeo.dispatcher.dispatch.LogContext;
import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.Attachment;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.result.DeliveryResult;
import capital.bomeo.dispatcher.streams.DeliveryStats;
import capital.bomeo.dispatcher.streams.PlanEvent;
import capital.bomeo.dispatcher.streams.PlanState;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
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
        Stream.of(AlertEvent.class, Post.class, Attachment.class, PlanState.class, DeliveryStats.class,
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
        assertThat(state).doesNotContainPattern("\\bdefault\\s*(->|:)");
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
        return (int) m.group(1).chars().filter(c -> c == ';').count();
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
                "-XX:StartFlightRecording=", "maxsize=16m", "method-timing=", "-Xlog:aot",
                "DiscordClient::send", "PlanStateProcessor::process");
        String smoke = Files.readString(SVC.resolve("smoke-test.sh"));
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
        try (InputStream in = DispatcherApplication.class.getResourceAsStream("DispatcherApplication.class")) {
            byte[] head = in.readNBytes(8);
            int minor = ((head[4] & 0xFF) << 8) | (head[5] & 0xFF);
            int major = ((head[6] & 0xFF) << 8) | (head[7] & 0xFF);
            assertThat(major).as("class-file major version").isEqualTo(69);   // Java 25
            assertThat(minor).as("preview class files carry 0xFFFF").isZero();
        }
    }
}
```

- [ ] **Step 2: Run it**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=FeatureMapTest`
Expected: PASS, `Tests run: 14, Failures: 0, Errors: 0`. This task adds evidence over code that V276-25..V276-37b already wrote, so it passes on first run when they followed their plans.

Any failure is a drift between a task and the spec's feature map. Fix the production file to match the spec (a `default` in `PlanState.apply`, a `/**` comment, a missing flag), never the assertion. The one allowed test change: a multi-line annotation above a public type may need `jep467…` to skip its continuation lines. Report the fix to the controller.

- [ ] **Step 3: Prove the test bites**

Temporarily replace `MarketStatusChanged _ -> this;` in `J/streams/PlanState.java` with `default -> this;`, then run the Step 2 command.
Expected: FAIL in `jep441And440And456PatternSwitchesAreExhaustiveWithoutDefault`. Revert, and check that `git diff services/alert-dispatcher/app/src/main` is empty.

- [ ] **Step 4: Commit**

```bash
git add services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/FeatureMapTest.java
git commit -m "test(v276): one test per Java 25 feature-map row, final-only class files in production"
```

### Task V276-38b: The recruiter-facing README, tied to the feature-map test

**Model:** sonnet — technical writing from the spec's own sections; the feature table and its links are fixed below and checked by a test.

Second half of ledger row V276-38 (split at the 20 KB cap).

**Files:**
- Create: `services/alert-dispatcher/README.md`
- Modify: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/FeatureMapTest.java` (one test)

**Interfaces:**
- Consumes: V276-38's `FeatureMapTest` (`SVC`, `APP`); every file the README links to (created by V276-24..V276-37b); the spec's § Shape diagram, § Kafka topology table, § Fencing, § Capacity gate and § Recruiter-facing README; Handoff 14 (the host listener `localhost:29092`).
- Produces: `services/alert-dispatcher/README.md`. V276-46's deploy docs may link to it.

**Decisions this task pins (spec § Recruiter-facing README):**
- **Audience:** an engineer reading the repository cold. The README explains the job, the design and its trade-offs. It contains no secret, no production host and no token, and it says paper trades only: no consumer places an order.
- **Sections, in this order:**
  1. `# alert-dispatcher`: one paragraph. A Java 25 / Spring Boot 4 service that takes Discord delivery of every trade-alert row out of the Python bot over Kafka. Postgres stays the source of truth; the service holds no database connection and no trading rule.
  2. `## Shape`: the spec's § Shape diagram, verbatim in a `text` fence, then its "commands vs domain events" paragraph.
  3. `## Why Kafka here`: five bullets. It decouples the scan from Discord's rate limits. It runs an outbox → `alerts.v1` → `delivery-results.v1` loop with exactly-once consume-process-produce (the result and the consumed offset commit in one transaction). Commands are kept apart from domain events. Kafka Streams projections serve plan state and delivery stats, read-only. The `etoro-demo-executor` consumer group is reserved and no consumer ships, so the event stream gains consumers without touching the bot.
  4. `## Topology`: the spec's topic table, verbatim (six topics, key, partitions, retention, producer → consumers).
  5. `## Java 25 feature map`: the table below, verbatim, then the "Not used, on purpose" list below, then one sentence on why previews stay out of production: production runs final features only, and preview class files would not load without `--enable-preview`, so previews live in the CLI and its tests, where the flag costs nothing (`FeatureMapTest` checks the class-file versions).
  6. `## Fencing in five lines`: the spec's five fencing rules, one line each (deadline per post; no reclaim before `deadline + 15 s`; nonces with `enforce_nonce`; a `delivered` result always wins; the wait is bounded at `ALERT_HELD_MAX_S` with the delayed banner).
  7. `## Footprint and why`: the measured box (2 vCPU, 3814 MiB RAM, no swap, 1.14 GB minimum `MemAvailable`), the first capacity gate that failed, and the answer: tuned HotSpot over a native image, `-Xmx72m` with SerialGC, compact headers, the AOT cache, a 280 MiB RSS bar under a 320m cap, the broker at 512m, and a 2 GB swap file as a safety net. Name the two-pass gate (baseline, then the new services running idle) and its bars: `MemAvailable` ≥ 300 MB, swap ≤ 200 MB, scan p95 ≤ baseline × 1.10.
  8. `## Run it locally`: in `.env`, set `ALERT_DELIVERY=shadow`, `ALERT_SIGNING_SECRET=<any random string>`, `ALERT_SHADOW_CHANNEL_ID=<a test channel>` and `ALERT_SHADOW_DISCORD_TOKEN=<a test bot's token>`. Then run `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .` and `docker compose --profile dispatcher up`. For host-side Kafka tests, add `services: kafka: ports: ["127.0.0.1:29092:29092"]` to your own untracked `docker-compose.override.yml` and set `KAFKA_TEST_BOOTSTRAP=localhost:29092`.
  9. `## Build, test, inspect`: `bash services/alert-dispatcher/mvn-docker.sh -B verify` (the JDK 25 build on any host, with PMD failing at cyclomatic complexity 15), `bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local` (the JVM-evidence and burst checks), `docker build --target profiling …` (JEP 509, a dev machine only), and the `ReplayDlq` command line with its four subcommands. Say that `replay-shadow` only ever posts to the shadow channel.
- **The feature table**, verbatim (links are relative to `services/alert-dispatcher/`; `J` below stands for `app/src/main/java/capital/bomeo/dispatcher`, and the README writes the full path):

| Feature (JEP) | Where | The job it does |
|---|---|---|
| Records (JEP 395) | [`AlertEvent`](J/envelope/AlertEvent.java), [`Post`](J/envelope/Post.java), [`PlanState`](J/streams/PlanState.java), [`DeliveryStats`](J/streams/DeliveryStats.java) | immutable wire and state types |
| Sealed interfaces (JEP 409) | [`DiscordResponse`](J/discord/DiscordResponse.java), [`DeliveryResult`](J/result/DeliveryResult.java), [`PlanEvent`](J/streams/PlanEvent.java) | closed hierarchies the compiler checks |
| Pattern-matching `switch` + record patterns (JEP 441, 440) | [`ResultCodec`](J/result/ResultCodec.java), [`Dispatcher`](J/dispatch/Dispatcher.java), [`PlanState.apply`](J/streams/PlanState.java) | exhaustive dispatch; a new case fails compilation |
| Unnamed variables and patterns (JEP 456) | the same switches | ignore components a branch does not read |
| Sequenced collections (JEP 431) | [`Dispatcher`](J/dispatch/Dispatcher.java) | first and last without index arithmetic |
| Virtual threads (JEP 444) | [`application.yml`](app/src/main/resources/application.yml) | one cheap thread per in-flight send |
| Scoped values (JEP 506) | [`LogContext`](J/dispatch/LogContext.java), [`ScopedValueConverter`](J/dispatch/ScopedValueConverter.java) | log correlation that ends with its scope |
| Flexible constructor bodies (JEP 513) | [`PlanState(PlanCreated)`](J/streams/PlanState.java), [`DeliveryStats(Instant)`](J/streams/DeliveryStats.java) | validate and derive before `this(...)` |
| Key Derivation Function API (JEP 510) | [`EnvelopeVerifier`](J/envelope/EnvelopeVerifier.java) | HKDF key for the envelope HMAC |
| Stream gatherers (JEP 485) | [`StatsController`](J/web/StatsController.java), [`ReplayDlq`](tools/ReplayDlq.java) | moving p95 over minute buckets; CLI pages |
| Module import declarations (JEP 511) | [`ReplayDlq`](tools/ReplayDlq.java) | short imports in a single-file tool |
| Compact source files + instance `main` (JEP 512), source launcher (JEP 458) | [`ReplayDlq`](tools/ReplayDlq.java) | an ops CLI with no build step |
| Markdown doc comments (JEP 467) | every public type | readable `///` docs |
| AOT cache, ergonomics, method profiling (JEP 483, 514, 515) | [`Dockerfile`](Dockerfile), [`entrypoint.sh`](entrypoint.sh) | fast start, warm JIT after a deploy |
| Compact object headers (JEP 519) | [`entrypoint.sh`](entrypoint.sh) | a smaller heap on a tight box |
| JFR cooperative sampling (JEP 518), method timing (JEP 520) | [`entrypoint.sh`](entrypoint.sh), [`smoke-test.sh`](smoke-test.sh) | latency evidence without attaching a profiler |
| *Experimental:* JFR CPU-time profiling (JEP 509) | [`Dockerfile`](Dockerfile) `profiling` target, [`app/pom.xml`](app/pom.xml) `profiling` profile | dev machines only, never production |
| *Preview:* structured concurrency (JEP 505), stable values (JEP 502) | [`ReplayDlq`](tools/ReplayDlq.java) | `show`'s three lookups fail together; clients built only when needed |

- **"Not used, on purpose"** (spec, verbatim reasons): the Foreign Function & Memory API (no native library to call), the Class-File API (no bytecode to generate), the Vector API (incubator, nothing to vectorise), Generational Shenandoah (SerialGC is the right collector for a 72 MB heap), and primitive types in patterns (JEP 507: nothing switches over primitives in a way that reads better with it).

- [ ] **Step 1: Write the failing test**

Append to `FeatureMapTest`:

```java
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
```

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=FeatureMapTest`
Expected: FAIL, with `NoSuchFileException` on `README.md`.

- [ ] **Step 2: Write `services/alert-dispatcher/README.md`**

Follow the Decisions' sections and order. Write the table with full link paths, check that it renders as a table, and keep the prose short: a reader should get the design in five minutes.

- [ ] **Step 3: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=FeatureMapTest`
Expected: PASS, `Tests run: 15, Failures: 0, Errors: 0`.

- [ ] **Step 4: Commit**

```bash
git add services/alert-dispatcher/README.md services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/FeatureMapTest.java
git commit -m "docs(v276): alert-dispatcher README with the Java 25 feature map, tested link by link"
```

