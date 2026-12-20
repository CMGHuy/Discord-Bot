# v276 — Java 25 + Kafka alert dispatcher, part 7: Java core

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-24..V276-27 (with V276-25b). V276-24 creates the Maven build: every version pinned, Java 25 enforced, PMD failing `mvn verify` at cyclomatic complexity 15, and `mvn-docker.sh`, because this Windows host's JDK is 8. V276-25 parses the envelope and the plan events into records, validating them against the committed JSON Schemas. V276-25b encodes delivery results and computes the parity digest, byte for byte as Python does. V276-26 checks the `x-sig` HMAC with the JDK 25 KDF API, and V276-27 is the Discord rate limiter, which runs on an injected clock.

Abbreviations (index): `SVC` = `services/alert-dispatcher`, `J` = `SVC/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `SVC/app/src/test/java/capital/bomeo/dispatcher`.

**Contracts from other parts these tasks consume (ledger; rely on these names):**
- V276-3 pins, which Java must reproduce: `topic_key("test-secret").hex() == "657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0"`; `sign(b'{"a":1}', "test-secret") == "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390"`; with `"old-secret"` it is `"b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8"`. RFC 5869 case 3 (IKM `0b`×22, no salt, no info, L=42) is `8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8`, and case 1 is `3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865`.
- V276-4: `contracts/alert-event.v1.schema.json`, `plan-event.v1.schema.json` and `delivery-result.v1.schema.json` (Draft 2020-12, every object closed except embed/component items and `MarketStatusChanged.data.state`, snowflakes `^[0-9]{1,20}$` strings, timestamps `…(Z|+00:00)`). Plan-event fields: `{schema_version, event_id, type, plan_id, queued_at, data}`. The `data` keys per type are `PlanCreated {ticker, direction, strategy, entry, stop, targets, risk_r, horizon, analysed_at}`, `PlanEnded {new_status "CLOSED", reason}`, `PlanCancelled {new_status "CANCELLED", reason}`, `TradeClosed {ticker, direction, outcome, entry, exit, realised_r}` and `MarketStatusChanged {status_kind, state}`.
- V276-12: the wire-bytes rule `json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`. The post digest is `sha256` over the canonical JSON of `{"attachment": null | {"filename", "sha256": sha256(b64decode(png_base64)).hexdigest()}, "components", "content", "embeds", "flags"}`.
- V276-21 fixtures (`contracts/fixtures/`, LF, `indent=2`): eight `alert-event/<kind>-<phase>.json` files, five `plan-event/<Type>.json`, five `delivery-result/<kind>.json` (all on the `alert-single` envelope; `handed_off_at` `2026-12-16T15:00:05+00:00`, `completed_at` +3 s, landed post `i` has `message_id` `str(1300000000000000001 + i)` and `acked_at` = `handed_off_at` + `(i + 1)` s), `signed/alert-event.signed.json` `{"secret", "value_b64", "x-sig", "key_hex"}` and `digest/posts.json` `[{"post", "digest"}]` (every post of every alert-event fixture, in file-name order and then post order). Shared literals: result errors `discord_503` (partial), `discord_429` (retryable, `retry_after_s` 2.5), `discord_400` (rejected), and reasons `deadline_passed` (expired), `discord_4xx` (rejected). V276-17b's ops note prints a rejected result's `reason`, for example `bad_signature`.

**Versions** (Maven Central, checked 2026-12-17): Spring Boot 4.2.0. It manages Kafka 4.4.0, Spring Kafka 4.2.0, Jackson 3.1.8 (`tools.jackson.*`), JUnit Jupiter 6.1.3 and Testcontainers 2.0.5. The build adds `com.networknt:json-schema-validator` 3.0.9 (Jackson 3 based), `org.wiremock:wiremock-standalone` 3.13.3, PMD 7.30.0 under `maven-pmd-plugin` 3.28.0, and the build image `maven:3.9.16-eclipse-temurin-25`.

Every Java task verifies with `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=<Class>` (Docker Desktop must be running). No task runs the full Python suite. The controller commits, and each commit step names the files and the message only.

# Phase 7 — Java core

### Task V276-24: Maven build: pinned versions, Java 25 check, PMD at 15, `mvn-docker.sh`

**Model:** sonnet — build scaffolding with exact pins and one programmatic PMD check; no domain logic.

**Files:**
- Create: `services/alert-dispatcher/pom.xml` (aggregator)
- Create: `services/alert-dispatcher/app/pom.xml`
- Create: `services/alert-dispatcher/pmd-ruleset.xml`
- Create: `services/alert-dispatcher/mvn-docker.sh`
- Create: `services/alert-dispatcher/.gitignore`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/DispatcherApplication.java`
- Create: `services/alert-dispatcher/app/src/main/resources/application.yml`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/ComplexityFixture.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/BuildSmokeTest.java`

**Interfaces:**
- Consumes: `contracts/*.schema.json` (V276-4). The fixtures (V276-21) are not needed yet: this task runs in wave 2.
- Produces (every later Java task builds on these):
  - Aggregator `capital.bomeo:alert-dispatcher-parent:1.0.0` (`packaging` `pom`, `<modules><module>app</module></modules>`; V276-37 adds `tools-test`), with parent `org.springframework.boot:spring-boot-starter-parent:4.2.0`.
  - Properties in the aggregator, all literal: `java.version` 25, `spring-boot.version` 4.2.0 (the same value as the parent, which Maven cannot take from a property), `kafka.version` 4.4.0, `testcontainers.version` 2.0.5, `wiremock.version` 3.13.3, `json-schema-validator.version` 3.0.9, `pmd.version` 7.30.0, `maven-pmd-plugin.version` 3.28.0. A version is never a range, `LATEST` or `-SNAPSHOT`.
  - Module `capital.bomeo:alert-dispatcher` (`app/`), jar `alert-dispatcher.jar` (`<finalName>alert-dispatcher</finalName>`). Its classpath carries `contracts/<name>.schema.json` for the three schemas. Surefire and failsafe set system property `contracts.dir` to the repo's `contracts/` folder.
  - Surefire runs `*Test`, failsafe runs `*IT` in `mvn verify`, and PMD `check` fails `verify`.
  - `services/alert-dispatcher/mvn-docker.sh <mvn args>` runs `mvn -B <args>` in `maven:3.9.16-eclipse-temurin-25`. The repo root is mounted at `/w`, the working dir is `/w/services/alert-dispatcher`, the Docker socket is mounted for Testcontainers, and a named volume `swing-alert-dispatcher-m2` caches `~/.m2`.

- [ ] **Step 1: Confirm Java 25 and the pins resolve before writing code**

Write `services/alert-dispatcher/mvn-docker.sh` (LF; `*.sh` is already `eol=lf` in `.gitattributes`):

```bash
#!/usr/bin/env bash
# v276: run Maven for the alert dispatcher in a Temurin 25 container.
# This Windows host's JDK is 8, so every local Java build goes through here; CI uses
# actions/setup-java instead. Usage: bash services/alert-dispatcher/mvn-docker.sh <mvn args>
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) repo="$(cd "$repo" && pwd -W)"; export MSYS_NO_PATHCONV=1 ;;
esac

exec docker run --rm \
  -v "$repo:/w" -w /w/services/alert-dispatcher \
  -v swing-alert-dispatcher-m2:/root/.m2 \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -e TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal \
  --add-host=host.docker.internal:host-gateway \
  "${MVN_IMAGE:-maven:3.9.16-eclipse-temurin-25}" mvn -B "$@"
```

Write the aggregator `services/alert-dispatcher/pom.xml` with the Produces parent, coordinates, module and properties. Under `<build><plugins>`, add `maven-enforcer-plugin` (version from the Boot parent) with one execution `enforce-build` that has the rules `requireJavaVersion` `[25,)` and `requireMavenVersion` `[3.9,)`.

Write `services/alert-dispatcher/app/pom.xml`. Parent is the aggregator, `<finalName>alert-dispatcher</finalName>`. Dependencies (versions from the Boot BOM unless a property is named):
- compile: `spring-boot-starter-webmvc`, `spring-boot-starter-actuator`, `spring-boot-starter-kafka`, `spring-boot-starter-restclient`, `org.apache.kafka:kafka-streams`, `com.networknt:json-schema-validator:${json-schema-validator.version}`.
- test: `spring-boot-starter-test`, `org.apache.kafka:kafka-streams-test-utils`, `org.testcontainers:testcontainers-kafka`, `org.testcontainers:testcontainers-junit-jupiter`, `org.wiremock:wiremock-standalone:${wiremock.version}`, `net.sourceforge.pmd:pmd-java:${pmd.version}`.

Build section:
- `<resources>`: the default `src/main/resources`, plus `${project.basedir}/../../../contracts` with `<includes><include>*.schema.json</include></includes>` and `<targetPath>contracts</targetPath>`.
- `maven-surefire-plugin` and `maven-failsafe-plugin` (Boot-managed versions). Both get `<systemPropertyVariables><contracts.dir>${project.basedir}/../../../contracts</contracts.dir></systemPropertyVariables>`. Failsafe also gets the `integration-test` and `verify` goals.
- `spring-boot-maven-plugin` at `${spring-boot.version}`, `repackage` as the parent configures it.
- `maven-pmd-plugin` `${maven-pmd-plugin.version}`, with `pmd-core` and `pmd-java` `${pmd.version}` as plugin dependencies. Configuration: `<rulesets><ruleset>${project.basedir}/../pmd-ruleset.xml</ruleset></rulesets>`, `<targetJdk>25</targetJdk>`, `<includeTests>false</includeTests>`, `<printFailingErrors>true</printFailingErrors>`, `<failOnViolation>true</failOnViolation>`, `<linkXRef>false</linkXRef>`. One execution `pmd-check`, phase `verify`, goal `check`.

`services/alert-dispatcher/.gitignore`:

```
target/
*.jfr
app.aot
```

Run: `bash services/alert-dispatcher/mvn-docker.sh -v`
Expected: `Apache Maven 3.9.16` and `Java version: 25`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app dependency:resolve dependency:resolve-plugins`
Expected: exit 0. If a pin does not resolve, stop and report it. Never float the pin to a range.

- [ ] **Step 2: Write the failing test and its fixture**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/ComplexityFixture.java`: a `final class ComplexityFixture` whose `///` comment says it exists only so `BuildSmokeTest` can prove PMD's level. It has two package-private static methods taking `int a` and returning `int`:
- `atFourteen`: the 13 statements `if (a == 1) { return 1; }` … `if (a == 13) { return 13; }`, then `return 0;`. That is cyclomatic complexity 14.
- `atFifteen`: the same pattern for 1..14, then `return 0;`. That is cyclomatic complexity 15.

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/BuildSmokeTest.java`:

```java
package capital.bomeo.dispatcher;

import static org.junit.jupiter.api.Assertions.assertArrayEquals;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import net.sourceforge.pmd.PMDConfiguration;
import net.sourceforge.pmd.PmdAnalysis;
import net.sourceforge.pmd.lang.java.JavaLanguageModule;
import net.sourceforge.pmd.reporting.Report;
import net.sourceforge.pmd.reporting.RuleViolation;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/// v276 V276-24: the build itself — Java 25, literal pins, packaged schemas, PMD at 15.
class BuildSmokeTest {

    private static final Path APP = Path.of(System.getProperty("basedir", ".")).toAbsolutePath().normalize();
    private static final Path SVC = APP.getParent();
    private static final Path CONTRACTS = Path.of(System.getProperty("contracts.dir")).toAbsolutePath().normalize();

    @Test
    void runsOnJava25OrLater() {
        assertTrue(Runtime.version().feature() >= 25, Runtime.version().toString());
    }

    @ParameterizedTest
    @ValueSource(strings = {"spring-boot", "kafka", "testcontainers", "wiremock",
            "json-schema-validator", "pmd", "maven-pmd-plugin"})
    void everyVersionIsALiteralPin(String name) throws IOException {
        String pom = Files.readString(SVC.resolve("pom.xml"));
        Matcher m = Pattern.compile("<" + Pattern.quote(name) + "\\.version>([^<]*)<").matcher(pom);
        assertTrue(m.find(), name + ".version missing");
        assertTrue(m.group(1).matches("\\d+(\\.\\d+)+"), name + " is not a literal pin: " + m.group(1));
    }

    @Test
    void theBootParentIsTheSpringBootVersion() throws IOException {
        String pom = Files.readString(SVC.resolve("pom.xml"));
        Matcher parent = Pattern.compile(
                "<parent>\\s*<groupId>org.springframework.boot</groupId>\\s*"
                + "<artifactId>spring-boot-starter-parent</artifactId>\\s*<version>([^<]+)</version>")
                .matcher(pom);
        Matcher prop = Pattern.compile("<spring-boot\\.version>([^<]+)<").matcher(pom);
        assertTrue(parent.find() && prop.find());
        assertEquals("4.2.0", parent.group(1));
        assertEquals(parent.group(1), prop.group(1));
    }

    @ParameterizedTest
    @ValueSource(strings = {"alert-event.v1", "plan-event.v1", "delivery-result.v1"})
    void schemasArePackagedVerbatim(String name) throws IOException {
        try (InputStream in = getClass().getResourceAsStream("/contracts/" + name + ".schema.json")) {
            assertNotNull(in, name + " not on the classpath");
            assertArrayEquals(Files.readAllBytes(CONTRACTS.resolve(name + ".schema.json")), in.readAllBytes());
        }
    }

    @Test
    void pmdReportsAtFifteenAndNotAtFourteen() {
        PMDConfiguration config = new PMDConfiguration();
        config.addRuleSet(SVC.resolve("pmd-ruleset.xml").toString());
        config.setDefaultLanguageVersion(JavaLanguageModule.getInstance().getVersion("25"));
        config.addInputPath(APP.resolve("src/test/java/capital/bomeo/dispatcher/ComplexityFixture.java"));
        try (PmdAnalysis pmd = PmdAnalysis.create(config)) {
            Report report = pmd.performAnalysisAndCollectReport();
            assertEquals(List.of(), report.getProcessingErrors());
            assertEquals(List.of(), report.getConfigurationErrors());
            List<String> hits = report.getViolations().stream()
                    .map(v -> v.getRule().getName() + ":" + v.getAdditionalInfo().get(RuleViolation.METHOD_NAME))
                    .toList();
            assertEquals(List.of("CyclomaticComplexity:atFifteen"), hits);
        }
    }

    @Test
    void theDockerWrapperFailsFastWithLfEndings() throws IOException {
        String script = Files.readString(SVC.resolve("mvn-docker.sh"));
        assertTrue(script.startsWith("#!/usr/bin/env bash\n"));
        assertTrue(Pattern.compile("^set -euo pipefail$", Pattern.MULTILINE).matcher(script).find());
        assertFalse(script.contains("\r"));
    }

    @Test
    void theApplicationIsASpringBootApplication() {
        assertNotNull(DispatcherApplication.class.getAnnotation(SpringBootApplication.class));
    }
}
```

- [ ] **Step 3: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=BuildSmokeTest`
Expected: FAIL at `testCompile`: `cannot find symbol … DispatcherApplication`.

- [ ] **Step 4: Write the ruleset, the application class and `application.yml`**

`services/alert-dispatcher/pmd-ruleset.xml`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<ruleset name="alert-dispatcher"
         xmlns="http://pmd.sourceforge.net/ruleset/2.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://pmd.sourceforge.net/ruleset/2.0.0 https://pmd.sourceforge.io/ruleset_2_0_0.xsd">
  <description>v276: the repo's complexity bar for Java. PMD reports a method at cyclomatic
    complexity 15 or more, the same bar as scripts/dev/complexity_gate.py's "below 15".</description>
  <rule ref="category/java/design.xml/CyclomaticComplexity">
    <properties>
      <property name="methodReportLevel" value="15"/>
      <property name="classReportLevel" value="999"/>
    </properties>
  </rule>
</ruleset>
```

`DispatcherApplication.java` in package `capital.bomeo.dispatcher`: `@SpringBootApplication public class DispatcherApplication` with `public static void main(String[] args)` calling `SpringApplication.run(DispatcherApplication.class, args)`. Spring Boot's main-class finder needs it `public static`. Add a `///` Markdown doc comment saying that the service posts `alerts.v1` envelopes to Discord and projects `plan-events.v1` and `delivery-results.v1`, and that Postgres stays the truth.

`services/alert-dispatcher/app/src/main/resources/application.yml`:

```yaml
# v276: alert-dispatcher. V276-30 adds kafka, V276-33 streams, V276-35 management.
spring:
  application:
    name: alert-dispatcher
  main:
    banner-mode: "off"
  threads:
    virtual:
      enabled: true
server:
  port: 8080
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=BuildSmokeTest`
Expected: PASS, `Tests run: 15, Failures: 0, Errors: 0` (the two parameterized tests expand to 7 and 3 cases).

- [ ] **Step 6: Prove the PMD gate fails `verify`, then restore**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app`
Expected: `BUILD SUCCESS`.

Temporarily copy `atFifteen` from `ComplexityFixture` into `DispatcherApplication` as a `static int atFifteen(int a)`. Run the same command.
Expected: `BUILD FAILURE`, with a `PMD Failure: … CyclomaticComplexity` line naming `atFifteen`. Remove the method, then rerun the command and expect `BUILD SUCCESS`. Make sure `git diff services/alert-dispatcher/app/src/main` shows nothing beyond the new files.

- [ ] **Step 7: Commit**

```bash
git add services/alert-dispatcher/pom.xml services/alert-dispatcher/app/pom.xml services/alert-dispatcher/pmd-ruleset.xml services/alert-dispatcher/mvn-docker.sh services/alert-dispatcher/.gitignore services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/DispatcherApplication.java services/alert-dispatcher/app/src/main/resources/application.yml services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/ComplexityFixture.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/BuildSmokeTest.java
git commit -m "feat(v276): alert-dispatcher Maven build with pinned versions and the PMD complexity gate"
```

### Task V276-25: Envelope and plan-event types, the schema-validating decoder, fixtures parsed

**Model:** sonnet — records and a decoder pinned by the committed fixtures; the schemas already decide every rule.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/Kind.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/Phase.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/Role.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/Attachment.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/Post.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/AlertEvent.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/InvalidEnvelopeException.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/EnvelopeCodec.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanEvent.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeCodecTest.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/PlanEventCodecTest.java`

(The ledger row's result side is in V276-25b, split for the 20 KB cap.)

**Interfaces:**
- Consumes: V276-24's build (`contracts.dir`, classpath `contracts/*.schema.json`, `json-schema-validator` 3.0.9, Jackson 3); V276-21's `contracts/fixtures/alert-event/*.json` and `plan-event/*.json`.
- Produces (part 8, part 9 and V276-25b rely on these exact names):
  - `enum Kind { TRADE_CLOSED, PLAN_TRANSITION, MARKET_SHOCK, BEAR_REGIME, INTRADAY_TREND, ALERT }`, `enum Phase { SINGLE, SIMPLE, FULL }`, `enum Role { MIRROR, FULL, SINGLE }`. Each has `String wire()` (the lower-case schema value) and a static `fromWire(String)` returning its own type (`Kind.fromWire`, `Phase.fromWire`, `Role.fromWire`; `IllegalArgumentException` for an unknown value).
  - `record Attachment(String filename, String pngBase64)` with `byte[] png()` (Base64-decoded).
  - `record Post(Role role, String channelId, String content, List<Map<String, Object>> embeds, List<Map<String, Object>> components, int flags, Attachment attachment, String nonce, String alreadyPostedMessageId)`, with `static final int SILENT_FLAG = 4096`, `boolean silent()` and `boolean alreadyPosted()`. `content`, `components`, `attachment` and `alreadyPostedMessageId` are nullable. The lists are unmodifiable copies.
  - `record AlertEvent(int schemaVersion, String eventId, Kind kind, String planId, String leaseToken, Instant deadline, Instant queuedAt, Instant analysedAt, Instant handedOffAt, boolean shadow, Phase phase, List<Post> posts)`, with `String recordKey()` (`planId`, or `kind.wire()` when it is null). `planId` and `analysedAt` are nullable, and `posts` is an unmodifiable list of 1 to 3.
  - `class InvalidEnvelopeException extends RuntimeException` with `String reason()` and the constants `REASON_JSON = "invalid_json"`, `REASON_SCHEMA = "invalid_schema"`, `REASON_SIGNATURE = "bad_signature"` (V276-30 throws the last one after `EnvelopeVerifier` refuses a record). Its message never carries the record value.
  - `final class EnvelopeCodec` (static only): `ALERT_EVENT = "alert-event.v1"`, `PLAN_EVENT = "plan-event.v1"`, `DELIVERY_RESULT = "delivery-result.v1"`; `JsonMapper MAPPER` (default Jackson 3 settings: integers become `Integer`/`Long`/`BigInteger`, decimals become `Double`; V276-25b's canonical writer relies on this); `static AlertEvent decode(byte[] value)`; `static JsonNode readValidated(String schemaName, byte[] value)`; `static List<String> errors(String schemaName, JsonNode doc)` (empty when valid); `static String textOrNull(JsonNode doc, String field)`; `static Instant instantOrNull(JsonNode doc, String field)`.
  - `sealed interface PlanEvent` with nested records `PlanCreated(String eventId, String planId, Instant queuedAt, String ticker, String direction, String strategy, double entry, double stop, List<Double> targets, Double riskR, String horizon, Instant analysedAt)`, `PlanEnded(String eventId, String planId, Instant queuedAt, String reason)`, `PlanCancelled(String eventId, String planId, Instant queuedAt, String reason)`, `TradeClosed(String eventId, String planId, Instant queuedAt, String ticker, String direction, String outcome, double entry, Double exit, Double realisedR)` and `MarketStatusChanged(String eventId, Instant queuedAt, String statusKind, Map<String, Object> state)`. The interface declares `eventId()`, `planId()` (`MarketStatusChanged` returns null), `queuedAt()` and `default String type()` (the record's simple name, which equals the wire `type`), plus `static PlanEvent decode(byte[] value)`, which throws `InvalidEnvelopeException`.

Rules: timestamps parse with `OffsetDateTime.parse(text).toInstant()` (`Z` and `+00:00` both). Snowflakes stay `String` end to end (Review Focus). Every public type has a `///` doc comment (JEP 467).

- [ ] **Step 1: Write the failing tests**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeCodecTest.java`:

```java
package capital.bomeo.dispatcher.envelope;

import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.params.provider.Arguments.arguments;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Arrays;
import java.util.List;
import java.util.function.Consumer;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-25: the Java decoder reads exactly what Python's envelope builder wrote.
class EnvelopeCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static byte[] fixture(String rel) {
        try {
            return Files.readAllBytes(FIXTURES.resolve(rel));
        } catch (IOException e) {
            throw new AssertionError(rel, e);
        }
    }

    static byte[] single() {
        return fixture("alert-event/alert-single.json");
    }

    static byte[] mutate(byte[] json, Consumer<ObjectNode> edit) {
        ObjectNode root = (ObjectNode) EnvelopeCodec.MAPPER.readTree(json);
        edit.accept(root);
        return EnvelopeCodec.MAPPER.writeValueAsBytes(root);
    }

    static ObjectNode post0(ObjectNode root) {
        return (ObjectNode) root.get("posts").get(0);
    }

    static Stream<Arguments> fixtures() {
        List<Role> single = List.of(Role.SINGLE);
        return Stream.of(
                arguments("alert-single", Phase.SINGLE, List.of(Role.MIRROR, Role.FULL)),
                arguments("alert-simple", Phase.SIMPLE, List.of(Role.MIRROR)),
                arguments("alert-full", Phase.FULL, List.of(Role.FULL)),
                arguments("trade_closed-single", Phase.SINGLE, single),
                arguments("plan_transition-single", Phase.SINGLE, single),
                arguments("market_shock-single", Phase.SINGLE, single),
                arguments("bear_regime-single", Phase.SINGLE, single),
                arguments("intraday_trend-single", Phase.SINGLE, single));
    }

    @ParameterizedTest
    @MethodSource("fixtures")
    void everyFixtureDecodes(String name, Phase phase, List<Role> roles) {
        AlertEvent event = EnvelopeCodec.decode(fixture("alert-event/" + name + ".json"));
        assertEquals(name.substring(0, name.lastIndexOf('-')), event.kind().wire());
        assertEquals(phase, event.phase());
        assertEquals(roles, event.posts().stream().map(Post::role).toList());
        assertEquals(Instant.parse("2026-12-16T15:00:05Z"), event.handedOffAt());
        assertEquals(event.handedOffAt().plusSeconds(20), event.deadline());
        assertEquals("fixture-lease-token", event.leaseToken());
        assertFalse(event.shadow());
        assertEquals(event.posts().size(), event.posts().stream().map(Post::nonce).distinct().count());
    }

    @Test
    void theRecordKeyIsThePlanIdOrTheKind() {
        AlertEvent alert = EnvelopeCodec.decode(single());
        assertNotNull(alert.planId());
        assertEquals(alert.planId(), alert.recordKey());
        AlertEvent shock = EnvelopeCodec.decode(fixture("alert-event/market_shock-single.json"));
        assertNull(shock.planId());
        assertEquals("market_shock", shock.recordKey());
    }

    @Test
    void theFullAlertCarriesThePngAndTheButtons() {
        Post full = EnvelopeCodec.decode(single()).posts().getLast();
        assertEquals("AAPL_2w.png", full.attachment().filename());
        assertArrayEquals(new byte[] {(byte) 0x89, 'P', 'N', 'G'}, Arrays.copyOf(full.attachment().png(), 4));
        assertFalse(full.components().isEmpty());
        assertFalse(full.embeds().isEmpty());
        assertThrows(UnsupportedOperationException.class, () -> full.embeds().clear());
    }

    @Test
    void snowflakesStayStringsDigitForDigit() {
        JsonNode raw = EnvelopeCodec.MAPPER.readTree(single());
        AlertEvent event = EnvelopeCodec.decode(single());
        for (int i = 0; i < event.posts().size(); i++) {
            assertEquals(raw.get("posts").get(i).get("channel_id").stringValue(), event.posts().get(i).channelId());
        }
        byte[] max = mutate(single(), root -> post0(root).put("channel_id", "18446744073709551615")
                .put("already_posted_message_id", "18446744073709551614"));
        Post first = EnvelopeCodec.decode(max).posts().getFirst();
        assertEquals("18446744073709551615", first.channelId());
        assertEquals("18446744073709551614", first.alreadyPostedMessageId());
        assertTrue(first.alreadyPosted());
    }

    static Stream<Arguments> invalid() {
        return Stream.of(
                arguments("snowflake as a JSON number", (Consumer<ObjectNode>) r -> post0(r).put("channel_id", 123456789012345678L)),
                arguments("message id as a JSON number", (Consumer<ObjectNode>) r -> post0(r).put("already_posted_message_id", 99L)),
                arguments("an order field", (Consumer<ObjectNode>) r -> r.putObject("order").put("side", "buy")),
                arguments("upper-case nonce", (Consumer<ObjectNode>) r -> post0(r).put("nonce", "0123456789ABCDEF012345678")),
                arguments("v273 phase name", (Consumer<ObjectNode>) r -> r.put("phase", "two_phase")),
                arguments("naive timestamp", (Consumer<ObjectNode>) r -> r.put("handed_off_at", "2026-12-16T15:00:05")),
                arguments("missing lease token", (Consumer<ObjectNode>) r -> r.remove("lease_token")));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("invalid")
    void schemaViolationsAreRejected(String label, Consumer<ObjectNode> edit) {
        InvalidEnvelopeException e = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode(mutate(single(), edit)));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, e.reason());
    }

    @Test
    void brokenJsonAndNonObjectsAreRejected() {
        InvalidEnvelopeException json = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode("{\"event_id\":".getBytes(StandardCharsets.UTF_8)));
        assertEquals(InvalidEnvelopeException.REASON_JSON, json.reason());
        InvalidEnvelopeException array = assertThrows(InvalidEnvelopeException.class,
                () -> EnvelopeCodec.decode("[]".getBytes(StandardCharsets.UTF_8)));
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA, array.reason());
    }

    @Test
    void wireNamesRoundTripAndUnknownOnesFail() {
        for (Kind kind : Kind.values()) {
            assertEquals(kind, Kind.fromWire(kind.wire()));
        }
        assertEquals("plan_transition", Kind.PLAN_TRANSITION.wire());
        assertEquals(Role.MIRROR, Role.fromWire("mirror"));
        assertThrows(IllegalArgumentException.class, () -> Phase.fromWire("two_phase"));
    }
}
```

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/PlanEventCodecTest.java`:

```java
package capital.bomeo.dispatcher.streams;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.envelope.InvalidEnvelopeException;
import capital.bomeo.dispatcher.streams.PlanEvent.MarketStatusChanged;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanCancelled;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanCreated;
import capital.bomeo.dispatcher.streams.PlanEvent.PlanEnded;
import capital.bomeo.dispatcher.streams.PlanEvent.TradeClosed;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/// v276 V276-25: plan-event.v1 facts parse into the sealed hierarchy.
class PlanEventCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures", "plan-event");

    static byte[] fixture(String type) throws IOException {
        return Files.readAllBytes(FIXTURES.resolve(type + ".json"));
    }

    /// Exhaustive without `default`: a sixth event type fails compilation here.
    static String describe(PlanEvent event) {
        return switch (event) {
            case PlanCreated c -> "created " + c.ticker();
            case PlanEnded _ -> "ended";
            case PlanCancelled _ -> "cancelled";
            case TradeClosed t -> "closed " + t.outcome();
            case MarketStatusChanged m -> "status " + m.statusKind();
        };
    }

    @ParameterizedTest
    @ValueSource(strings = {"PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged"})
    void everyFixtureDecodesToItsType(String type) throws IOException {
        PlanEvent event = PlanEvent.decode(fixture(type));
        assertEquals(type, event.type());
        assertEquals(type, event.getClass().getSimpleName());
        assertNotNull(event.eventId());
        assertNotNull(event.queuedAt());
        assertFalse(describe(event).isBlank());
    }

    @Test
    void planCreatedCarriesTheFixturePlan() throws IOException {
        PlanCreated created = (PlanCreated) PlanEvent.decode(fixture("PlanCreated"));
        assertEquals("AAPL", created.ticker());
        assertEquals(187.5, created.entry());
        assertEquals(182.0, created.stop());
        assertEquals(List.of(196.0, 204.0), created.targets());
        assertEquals(5.5, created.riskR());
        assertNotNull(created.planId());
    }

    @Test
    void aStatusChangeHasNoPlan() throws IOException {
        MarketStatusChanged status = (MarketStatusChanged) PlanEvent.decode(fixture("MarketStatusChanged"));
        assertNull(status.planId());
        assertEquals("market_shock", status.statusKind());
        assertFalse(status.state().isEmpty());
    }

    @Test
    void anOrderInstructionOrBrokenJsonIsRejected() throws IOException {
        String created = new String(fixture("PlanCreated"), StandardCharsets.UTF_8);
        byte[] withOrder = created.replaceFirst("\"data\": \\{", "\"data\": {\"order_type\": \"limit\", ")
                .getBytes(StandardCharsets.UTF_8);
        assertEquals(InvalidEnvelopeException.REASON_SCHEMA,
                assertThrows(InvalidEnvelopeException.class, () -> PlanEvent.decode(withOrder)).reason());
        assertEquals(InvalidEnvelopeException.REASON_JSON,
                assertThrows(InvalidEnvelopeException.class,
                        () -> PlanEvent.decode("{".getBytes(StandardCharsets.UTF_8))).reason());
    }
}
```

- [ ] **Step 2: Run them to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest='EnvelopeCodecTest,PlanEventCodecTest'`
Expected: FAIL at `testCompile`: `package capital.bomeo.dispatcher.envelope does not exist`.

- [ ] **Step 3: Implement the enums, `Attachment`, `Post`, `AlertEvent` and `InvalidEnvelopeException`**

The enums map `wire()` to `name().toLowerCase(Locale.ROOT)`, and `fromWire` loops over `values()`. Each record's compact constructor checks its own invariants and throws `IllegalArgumentException`: in `Post`, `role`, `channelId`, `embeds` and `nonce` are non-null, `channelId` matches `\d{1,20}`, and `embeds`/`components` are wrapped with `Collections.unmodifiableList(new ArrayList<>(…))` (Jackson maps may hold null values, which `List.copyOf`'s maps would refuse). In `AlertEvent`, `posts` is `List.copyOf` with a size of 1 to 3. `Attachment.png()` uses `Base64.getDecoder()`. `InvalidEnvelopeException(String reason, String message)` and `(String reason, String message, Throwable cause)`.

- [ ] **Step 4: Implement `EnvelopeCodec`**

- `MAPPER = JsonMapper.builder().build()` (`tools.jackson.databind.json.JsonMapper`).
- Schemas are loaded once per name from the classpath (`/contracts/<name>.schema.json`) through `SchemaRegistry.withDefaultDialect(SpecificationVersion.DRAFT_2020_12).getSchema(InputStream)` (`com.networknt.schema`) and cached in a `ConcurrentHashMap<String, Schema>`. An unknown name throws `IllegalArgumentException`.
- `errors(name, doc)` returns `schema(name).validate(doc)` mapped to `Error::getMessage`.
- `readValidated(name, value)`: `MAPPER.readTree(value)`. A `JacksonException`, or a null or missing node, throws `REASON_JSON` with the parser's message (cause attached). Non-empty `errors` throw `REASON_SCHEMA` with the first three messages joined by `"; "`.
- `decode(value)`: `readValidated(ALERT_EVENT, value)`, then map every field. `embeds` and `components` items go through `MAPPER.convertValue(item, new TypeReference<Map<String, Object>>() {})`. Use one private helper per record, `post(JsonNode)` and `attachment(JsonNode)`, so each method stays far below complexity 15.

- [ ] **Step 5: Implement `PlanEvent`**

A `sealed interface PlanEvent` in `capital.bomeo.dispatcher.streams` whose nested records implement it (the compiler infers `permits`). `decode(value)`: `EnvelopeCodec.readValidated(EnvelopeCodec.PLAN_EVENT, value)`, then a `switch` on the `type` text to one private factory per type, each reading `data`. Numbers read with `doubleValue()`. Nullable numbers (`risk_r`, `exit`, `realised_r`) become `null` on a JSON null. `targets` is an unmodifiable `List<Double>`. `state` goes through `MAPPER.convertValue` into an unmodifiable map. The `default` branch is unreachable after schema validation and throws `IllegalStateException`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest='EnvelopeCodecTest,PlanEventCodecTest'`
Expected: PASS, `Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -DskipTests`
Expected: `BUILD SUCCESS` (PMD finds no method at 15).

- [ ] **Step 7: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/streams/PlanEvent.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeCodecTest.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/streams/PlanEventCodecTest.java
git commit -m "feat(v276): alert-event and plan-event records with a schema-validating decoder"
```

### Task V276-25b: Delivery results, the result encoder and the parity digest, byte-equal to Python

**Model:** sonnet — the canonical-JSON writer must reproduce Python's `json.dumps` byte for byte; the fixtures and the pinned float cases make it checkable.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/result/DeliveryResult.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/result/PostedMessage.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/result/ResultCodec.java`
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/result/PostDigest.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/result/ResultCodecTest.java`

**Interfaces:**
- Consumes: V276-25 `AlertEvent`, `Post`, `Role`, `Phase`, `EnvelopeCodec.decode`, `EnvelopeCodec.MAPPER`, `EnvelopeCodec.errors`, `EnvelopeCodec.DELIVERY_RESULT`; V276-21 `contracts/fixtures/alert-event/*.json`, `delivery-result/*.json` and `digest/posts.json`.
- Produces (part 8's `Dispatcher` and `AlertListener`, and part 9's stats, rely on these exact names):
  - `sealed interface DeliveryResult` with nested records `Delivered(List<PostedMessage> posts)`, `Partial(List<PostedMessage> posts, String error)`, `Retryable(String error, Duration retryAfter)` (`retryAfter` nullable), `Expired()` and `Rejected(String error, String reason)` (either may be null). It also declares `default String kind()` (`delivered`/`partial`/`retryable`/`expired`/`rejected`) and `default List<PostedMessage> posts()` (empty unless delivered or partial). `Partial` needs at least one post. The lists are `List.copyOf`.
  - Literals on `DeliveryResult` (the shared literals of part 6, which the fixtures carry): `REASON_DEADLINE = "deadline_passed"`, `REASON_DISCORD_4XX = "discord_4xx"`, and `static String discordError(int status)` → `"discord_" + status`.
  - `record PostedMessage(Role role, String channelId, String messageId, Instant ackedAt, String digest)`. Both ids match `\d{1,20}`, and `digest` matches `[0-9a-f]{64}`.
  - `ResultCodec.encode(AlertEvent event, DeliveryResult result, Instant completedAt) -> byte[]` (canonical bytes of a valid `delivery-result.v1`), and `ResultCodec.iso(Instant) -> String`.
  - `PostDigest.of(Post post) -> String` (64 lowercase hex), `PostDigest.canonicalJson(Object value) -> byte[]`, `PostDigest.pythonFloat(double) -> String`, and `PostDigest.sha256Hex(byte[]) -> String`.

**Decisions this task pins:**
- **Canonical JSON = Python's wire rule** (`sort_keys=True, separators=(",", ":"), ensure_ascii=False`, UTF-8). `canonicalJson` accepts `Map<String, ?>` (keys sorted with `String.compareTo`, which matches Python's code-point order for the ASCII keys the contracts use), `List`, `String`, `Boolean`, `null`, `Integer`/`Long`/`BigInteger` (`toString()`) and `Double`/`Float` (`pythonFloat`). Anything else, or a non-finite double, throws `IllegalArgumentException`. Strings escape exactly as Python does: `"` → `\"`, `\` → `\\`, `\n` `\r` `\t` `\b` `\f` keep their short forms, any other char below `0x20` becomes `\u00xx` in lower-case hex, and everything else is written literally (`/`, non-ASCII, U+2028, surrogate pairs as UTF-8).
- **`pythonFloat` = Python `repr(float)`.** `0.0`/`-0.0` are written as such. Otherwise `new BigDecimal(Double.toString(Math.abs(d))).stripTrailingZeros()` gives the shortest digits (`unscaledValue()`) and the decimal exponent `e = digits.length() - 1 - scale()`. When `-4 <= e < 16`, the output is `toPlainString()`, with `.0` appended when there is no `.`. Otherwise it is `d[.ddd]e±XX`: the first digit, then `.` and the rest when there are more, then `e`, a sign and at least two exponent digits. A minus sign leads negatives.
- **Timestamps in results use Python's `isoformat()`.** `iso(Instant)` truncates to microseconds and writes `yyyy-MM-ddTHH:mm:ss+00:00`, with `.ffffff` (always six digits) before the offset when the microseconds are non-zero. Both forms pass the schema, and this one makes a Java result byte-equal to the fixture's canonical bytes.
- **Digest:** `of(post)` = `sha256Hex(canonicalJson(doc))` where `doc` = `{"attachment": null | {"filename": …, "sha256": sha256Hex(attachment.png())}, "components": …, "content": …, "embeds": …, "flags": …}`. Role, channel, nonce and the echoed id are left out, so a shadow post hashes equal to its live twin.
- **Encoding:** `encode` builds a `TreeMap` with every `delivery-result.v1` key: `schema_version` 1, `event_id`, `plan_id`, `lease_token` and `shadow` from the event, `phase` = `event.phase().wire()`, `kind`, `posts` (each `{role, channel_id, message_id, acked_at, digest}`), `handed_off_at` = `iso(event.handedOffAt())`, `completed_at`, `error`, `retry_after_s` (`retryAfter.toNanos() / 1e9` as a `Double`, or null) and `reason`. It returns `canonicalJson(doc)`. The mapping is one exhaustive `switch` with record patterns (JEP 440/441) and unnamed patterns where a component is unused (JEP 456), for example `case Retryable(String error, Duration after) -> …`, `case Expired _ -> …`.

- [ ] **Step 1: Write the failing test**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/result/ResultCodecTest.java`:

```java
package capital.bomeo.dispatcher.result;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.envelope.AlertEvent;
import capital.bomeo.dispatcher.envelope.EnvelopeCodec;
import capital.bomeo.dispatcher.envelope.Post;
import capital.bomeo.dispatcher.result.DeliveryResult.Delivered;
import capital.bomeo.dispatcher.result.DeliveryResult.Expired;
import capital.bomeo.dispatcher.result.DeliveryResult.Partial;
import capital.bomeo.dispatcher.result.DeliveryResult.Rejected;
import capital.bomeo.dispatcher.result.DeliveryResult.Retryable;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import tools.jackson.databind.JsonNode;

/// v276 V276-25b: Java's results and digests equal Python's, byte for byte.
class ResultCodecTest {

    private static final Path FIXTURES = Path.of(System.getProperty("contracts.dir"), "fixtures");

    static byte[] fixture(String rel) {
        try {
            return Files.readAllBytes(FIXTURES.resolve(rel));
        } catch (IOException e) {
            throw new AssertionError(rel, e);
        }
    }

    static AlertEvent single() {
        return EnvelopeCodec.decode(fixture("alert-event/alert-single.json"));
    }

    static List<PostedMessage> landed(AlertEvent event, int count) {
        List<PostedMessage> posts = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            Post post = event.posts().get(i);
            posts.add(new PostedMessage(post.role(), post.channelId(), String.valueOf(1300000000000000001L + i),
                    event.handedOffAt().plusSeconds(i + 1), PostDigest.of(post)));
        }
        return posts;
    }

    static DeliveryResult result(String kind, AlertEvent event) {
        return switch (kind) {
            case "delivered" -> new Delivered(landed(event, 2));
            case "partial" -> new Partial(landed(event, 1), DeliveryResult.discordError(503));
            case "retryable" -> new Retryable(DeliveryResult.discordError(429), Duration.ofMillis(2500));
            case "expired" -> new Expired();
            case "rejected" -> new Rejected(DeliveryResult.discordError(400), DeliveryResult.REASON_DISCORD_4XX);
            default -> throw new IllegalArgumentException(kind);
        };
    }

    @Test
    void everyPostDigestEqualsPythons() throws IOException {
        List<Path> files;
        try (Stream<Path> list = Files.list(FIXTURES.resolve("alert-event"))) {
            files = list.sorted().toList();
        }
        List<Post> posts = files.stream()
                .flatMap(f -> EnvelopeCodec.decode(fixture("alert-event/" + f.getFileName())).posts().stream())
                .toList();
        JsonNode pairs = EnvelopeCodec.MAPPER.readTree(fixture("digest/posts.json"));
        assertEquals(pairs.size(), posts.size());
        for (int i = 0; i < posts.size(); i++) {
            assertEquals(pairs.get(i).get("digest").stringValue(), PostDigest.of(posts.get(i)), "post " + i);
        }
    }

    @ParameterizedTest
    @ValueSource(strings = {"delivered", "partial", "retryable", "expired", "rejected"})
    void everyResultFixtureEncodesByteForByte(String kind) {
        AlertEvent event = single();
        byte[] actual = ResultCodec.encode(event, result(kind, event), event.handedOffAt().plusSeconds(3));
        Object doc = EnvelopeCodec.MAPPER.readValue(fixture("delivery-result/" + kind + ".json"), Map.class);
        assertEquals(new String(PostDigest.canonicalJson(doc), StandardCharsets.UTF_8),
                new String(actual, StandardCharsets.UTF_8));
        assertEquals(List.of(), EnvelopeCodec.errors(EnvelopeCodec.DELIVERY_RESULT, EnvelopeCodec.MAPPER.readTree(actual)));
    }

    @Test
    void kindsAndPostsComeFromTheSealedType() {
        AlertEvent event = single();
        assertEquals("partial", result("partial", event).kind());
        assertEquals(List.of(), new Expired().posts());
        assertEquals(1, result("partial", event).posts().size());
        assertThrows(IllegalArgumentException.class, () -> new Partial(List.of(), "discord_503"));
    }

    @ParameterizedTest
    @CsvSource({"187.5,187.5", "100.0,100.0", "1e16,1e+16", "1.5e-05,1.5e-05", "0.0001,0.0001",
            "1e15,1000000000000000.0", "123456789012345.6,123456789012345.6", "0.1,0.1", "-2.5,-2.5",
            "0.0,0.0", "-0.0,-0.0", "1e-7,1e-07", "1.7976931348623157e308,1.7976931348623157e+308"})
    void floatsPrintAsPythonRepr(double value, String python) {
        assertEquals(python, PostDigest.pythonFloat(value));
    }

    @Test
    void stringsEscapeAsPythonJsonDumps() {
        Object doc = Map.of("b", "é\"\\\n\u0001/\u2028📈", "a", Arrays.asList(1, true, null, 2.5));
        assertEquals("{\"a\":[1,true,null,2.5],\"b\":\"é\\\"\\\\\\n\\u0001/\u2028📈\"}",
                new String(PostDigest.canonicalJson(doc), StandardCharsets.UTF_8));
        assertThrows(IllegalArgumentException.class, () -> PostDigest.canonicalJson(Double.NaN));
        assertThrows(IllegalArgumentException.class, () -> PostDigest.canonicalJson(Instant.EPOCH));
    }

    @Test
    void isoMatchesPythonIsoformat() {
        assertEquals("2026-12-16T15:00:05+00:00", ResultCodec.iso(Instant.parse("2026-12-16T15:00:05Z")));
        assertEquals("2026-12-16T15:00:05.123000+00:00", ResultCodec.iso(Instant.parse("2026-12-16T15:00:05.123Z")));
        assertEquals("2026-12-16T15:00:05.000001+00:00",
                ResultCodec.iso(Instant.parse("2026-12-16T15:00:05.000001999Z")));
    }

    @Test
    void aShadowTwinHashesEqual() {
        Post live = single().posts().getFirst();
        Post shadow = new Post(live.role(), "1", live.content(), live.embeds(), live.components(), live.flags(),
                live.attachment(), "ffffffffffffffffffffffff0", "2");
        assertEquals(PostDigest.of(live), PostDigest.of(shadow));
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=ResultCodecTest`
Expected: FAIL at `testCompile`: `package capital.bomeo.dispatcher.result does not exist`.

- [ ] **Step 3: Implement `DeliveryResult` and `PostedMessage`**

Write the records with compact-constructor checks (`IllegalArgumentException`) and the literals from Produces. `kind()` is a pattern `switch` over `this`, with no `default`.

- [ ] **Step 4: Implement `PostDigest`**

Use the Decisions' canonical writer, as a `StringBuilder` walk with one private method per value type, so no method reaches complexity 15. `pythonFloat` follows the rule above, and `sha256Hex` is `HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes))`.

- [ ] **Step 5: Implement `ResultCodec`**

`encode` and `iso` per the Decisions (`DateTimeFormatter` `uuuu-MM-dd'T'HH:mm:ss` on `ZoneOffset.UTC`, plus the six-digit microsecond suffix when it is non-zero, then `+00:00`). The posts' `acked_at` uses `iso` too.

- [ ] **Step 6: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest='ResultCodecTest,EnvelopeCodecTest'`
Expected: PASS, `Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -DskipTests`
Expected: `BUILD SUCCESS`.

- [ ] **Step 7: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/result services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/result/ResultCodecTest.java
git commit -m "feat(v276): delivery results and the parity digest, byte-equal to the Python fixtures"
```

### Task V276-26: `EnvelopeVerifier` on the KDF API; the shared signed fixture

**Model:** sonnet — security-relevant, but every byte is pinned by V276-3's vectors and V276-21's signed fixture.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifier.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifierTest.java`

**Interfaces:**
- Consumes: V276-3's pinned hex values (part header); V276-21's `contracts/fixtures/signed/alert-event.signed.json` and `alert-event/alert-single.json`; V276-25 `EnvelopeCodec.decode`.
- Produces (V276-30's listener verifies every record with it; V276-31, V276-35 and V276-37 use the rest):
  - `EnvelopeVerifier(String secret, String previousSecret)`. Either may be null or empty, and an empty secret is skipped (the current secret is tried first). The constructor derives each key once.
  - `boolean verify(byte[] value, String signatureHex)`: true iff `signatureHex` equals, compared in constant time, the lower-case hex HMAC-SHA256 of `value` under any configured key. It is false for a null or empty header, upper-case hex, any other length, non-ASCII, or no configured secret.
  - `boolean hasSecret()`: false when both secrets are empty (V276-35's `SigningSecretHealthIndicator` reads it).
  - `static byte[] topicKey(String secret)`: HKDF-SHA256 through `javax.crypto.KDF` (JEP 510). IKM = UTF-8 of `secret`, no salt, `info` = `INFO` (`"alerts.v1"` UTF-8), 32 bytes.
  - `static String sign(byte[] value, String secret)`: lower-case hex HMAC-SHA256 under `topicKey(secret)`. `IllegalArgumentException` for an empty secret. (An additive name: tests produce signed records with it, and V276-37's `replay-shadow` re-signs with it.)
  - Constants `SIG_HEADER = "x-sig"`, `INFO = "alerts.v1"`, `KEY_BYTES = 32`.
  - Package-private `static byte[] hkdf(byte[] ikm, byte[] salt, byte[] info, int length)` (`salt` null means none), for the RFC vectors.

**Decisions this task pins:**
- **KDF call:** `KDF.getInstance("HKDF-SHA256").deriveData(spec)` with `spec = HKDFParameterSpec.ofExtract().addIKM(ikm)[.addSalt(salt)].thenExpand(info, length)`. `addSalt` is skipped when the salt is null or empty, and the JDK then uses RFC 5869's zero-filled salt, which is the same key Python's `hkdf_sha256(..., salt=b"")` derives. A checked `GeneralSecurityException` becomes `IllegalStateException`: the algorithm ships with JDK 25, so a failure means a broken runtime.
- **HMAC:** `Mac.getInstance("HmacSHA256")` with `SecretKeySpec(key, "HmacSHA256")`, one new `Mac` per call (a `Mac` is not thread-safe and the listener runs at concurrency 3), hex through `HexFormat.of()`.
- **Constant time:** `MessageDigest.isEqual(expectedHex.getBytes(US_ASCII), signatureHex.getBytes(UTF_8))`, for each key in turn. Unequal lengths make `isEqual` false. The header is never lower-cased first, because Python's `verify` rejects upper-case and the two must agree.
- No secret, key or signature is ever logged or put into an exception message.

- [ ] **Step 1: Write the failing test**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifierTest.java`:

```java
package capital.bomeo.dispatcher.envelope;

import static org.junit.jupiter.api.Assertions.*;
import static org.junit.jupiter.params.provider.Arguments.arguments;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;
import java.util.HexFormat;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.MethodSource;
import tools.jackson.databind.JsonNode;

/// v276 V276-26: the same keys and signatures as swingbot/core/infra/envelope_signing.py.
class EnvelopeVerifierTest {

    private static final HexFormat HEX = HexFormat.of();
    private static final byte[] IKM = HEX.parseHex("0b".repeat(22));
    private static final byte[] VALUE = "{\"a\":1}".getBytes(StandardCharsets.UTF_8);
    private static final String KEY_TEST_SECRET = "657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0";
    private static final String SIG_TEST_SECRET = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390";
    private static final String SIG_OLD_SECRET = "b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8";
    private static final Path SIGNED = Path.of(System.getProperty("contracts.dir"),
            "fixtures", "signed", "alert-event.signed.json");

    @Test
    void rfc5869Case3NoSaltNoInfo() {
        assertEquals("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8",
                HEX.formatHex(EnvelopeVerifier.hkdf(IKM, null, new byte[0], 42)));
    }

    @Test
    void rfc5869Case1WithSaltAndInfo() {
        byte[] okm = EnvelopeVerifier.hkdf(IKM, HEX.parseHex("000102030405060708090a0b0c"),
                HEX.parseHex("f0f1f2f3f4f5f6f7f8f9"), 42);
        assertEquals("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865",
                HEX.formatHex(okm));
    }

    @Test
    void noSaltEqualsTheZeroFilledDefault() {
        byte[] info = "x".getBytes(StandardCharsets.UTF_8);
        assertArrayEquals(EnvelopeVerifier.hkdf(IKM, new byte[32], info, 32), EnvelopeVerifier.hkdf(IKM, null, info, 32));
    }

    @Test
    void theTopicKeyAndSignaturesArePythons() {
        assertEquals(KEY_TEST_SECRET, HEX.formatHex(EnvelopeVerifier.topicKey("test-secret")));
        assertEquals(SIG_TEST_SECRET, EnvelopeVerifier.sign(VALUE, "test-secret"));
        assertEquals(SIG_OLD_SECRET, EnvelopeVerifier.sign(VALUE, "old-secret"));
        assertEquals("x-sig", EnvelopeVerifier.SIG_HEADER);
        assertThrows(IllegalArgumentException.class, () -> EnvelopeVerifier.sign(VALUE, ""));
    }

    @Test
    void theCurrentOrThePreviousSecretVerifies() {
        EnvelopeVerifier rotating = new EnvelopeVerifier("test-secret", "old-secret");
        assertTrue(rotating.verify(VALUE, SIG_TEST_SECRET));
        assertTrue(rotating.verify(VALUE, SIG_OLD_SECRET));
        assertTrue(rotating.hasSecret());
    }

    static Stream<Arguments> rejected() {
        String nonAscii = SIG_TEST_SECRET.substring(0, 63) + "é";
        return Stream.of(
                arguments("tampered value", "{\"a\":2}", SIG_TEST_SECRET, "test-secret", null),
                arguments("wrong key", "{\"a\":1}", SIG_TEST_SECRET, "wrong-key", null),
                arguments("previous cleared", "{\"a\":1}", SIG_OLD_SECRET, "test-secret", ""),
                arguments("header missing", "{\"a\":1}", null, "test-secret", null),
                arguments("header empty", "{\"a\":1}", "", "test-secret", null),
                arguments("upper-case hex", "{\"a\":1}", SIG_TEST_SECRET.toUpperCase(), "test-secret", null),
                arguments("non-ASCII header", "{\"a\":1}", nonAscii, "test-secret", null),
                arguments("truncated", "{\"a\":1}", SIG_TEST_SECRET.substring(1), "test-secret", null),
                arguments("no secret configured", "{\"a\":1}", SIG_TEST_SECRET, null, null),
                arguments("only empty secrets", "{\"a\":1}", SIG_TEST_SECRET, "", ""));
    }

    @ParameterizedTest(name = "{0}")
    @MethodSource("rejected")
    void rejects(String label, String value, String signature, String secret, String previous) {
        assertFalse(new EnvelopeVerifier(secret, previous).verify(value.getBytes(StandardCharsets.UTF_8), signature));
    }

    @Test
    void noSecretMeansNoTrust() {
        assertFalse(new EnvelopeVerifier("", null).hasSecret());
    }

    @Test
    void theSharedSignedFixtureVerifies() throws IOException {
        JsonNode signed = EnvelopeCodec.MAPPER.readTree(Files.readAllBytes(SIGNED));
        String secret = signed.get("secret").stringValue();
        byte[] value = Base64.getDecoder().decode(signed.get("value_b64").stringValue());
        String sig = signed.get("x-sig").stringValue();

        assertEquals(signed.get("key_hex").stringValue(), HEX.formatHex(EnvelopeVerifier.topicKey(secret)));
        assertEquals(sig, EnvelopeVerifier.sign(value, secret));
        EnvelopeVerifier verifier = new EnvelopeVerifier(secret, null);
        assertTrue(verifier.verify(value, sig));

        byte[] flipped = value.clone();
        flipped[flipped.length / 2] ^= 1;
        assertFalse(verifier.verify(flipped, sig));
        assertFalse(new EnvelopeVerifier("not-" + secret, null).verify(value, sig));

        AlertEvent fromSigned = EnvelopeCodec.decode(value);
        AlertEvent fromFixture = EnvelopeCodec.decode(Files.readAllBytes(
                SIGNED.getParent().resolveSibling("alert-event").resolve("alert-single.json")));
        assertEquals(fromFixture, fromSigned);
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=EnvelopeVerifierTest`
Expected: FAIL at `testCompile`: `cannot find symbol … class EnvelopeVerifier`.

- [ ] **Step 3: Implement `EnvelopeVerifier`**

A `public final class` with a `///` doc comment. The comment names what is signed (the exact `alerts.v1` record value bytes), the pinned parameters, the rotation order (the current secret, then `ALERT_SIGNING_SECRET_PREVIOUS`), and the rule that no secret is logged. The fields are a `List<byte[]>` of derived keys, built in the constructor from the non-empty secrets in order. Write `hkdf`, `topicKey`, `sign` and `verify` per the Decisions. `verify` returns false early for a null or empty signature or an empty key list.

- [ ] **Step 4: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=EnvelopeVerifierTest`
Expected: PASS, `Tests run: 17, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -DskipTests`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifier.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifierTest.java
git commit -m "feat(v276): envelope HMAC verifier on the JDK 25 KDF API, matching Python's keys"
```

### Task V276-27: Rate limiter with injected clock

**Model:** sonnet — a small stateful class; the semantics are pinned below and every branch is tested without sleeping.

**Files:**
- Create: `services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/RateLimiter.java`
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/discord/RateLimiterTest.java`

**Interfaces:**
- Consumes: V276-24's build only (needs nothing from V276-25/26; it runs in wave 3).
- Produces (V276-28's `DiscordClient` calls `waitFor` before each request and `observe` after each response; V276-29's `Dispatcher` sleeps on the returned wait through its injected `Clock`-aware sleeper):
  - `RateLimiter(Clock clock)`.
  - `Duration waitFor(String route, String channelId)`: `Duration.ZERO` means "send now", and a zero return reserves one request from the bucket. A non-zero return reserves nothing: the caller waits that long and asks again.
  - `void observe(String route, String channelId, RateLimitHeaders headers)`.
  - Nested `public record RateLimitHeaders(String bucket, Integer remaining, Duration resetAfter, Duration retryAfter, boolean global)` (every component but `global` nullable), with `static final RateLimitHeaders NONE` (all null, `false`) and `static RateLimitHeaders parse(Function<String, String> header)`. `header` returns a response header's value, or null when the header is absent. Referenced as `RateLimiter.RateLimitHeaders`.
  - `static final String CREATE_MESSAGE = "POST /channels/{channel.id}/messages"` (the one route the dispatcher calls).

**Decisions this task pins (spec § Java side, `discord/`):**
- **Keys.** Until a response names its bucket, a request is limited under the seed key `route + "|" + channelId`, so there is one seed bucket per `(route, channel_id)`. Once `observe` sees `bucket != null`, the route maps to that bucket id, the seed state for that channel is dropped, and the state key becomes `bucket + "|" + channelId` (Discord buckets are per major parameter, which is the channel). Two routes that report the same bucket share one state.
- **`waitFor`:** with `now = clock.instant()`, a global block still in force returns `globalUntil - now`. Otherwise, a state that is missing or whose `resetAt <= now` is dropped and returns `ZERO`. If the state has `remaining > 0`, `remaining` is decremented and the call returns `ZERO`. Otherwise it returns `resetAt - now`.
- **`observe`:** a bucket id is recorded first, as above. Then the first matching rule applies:
  1. `global` with a `retryAfter` sets `globalUntil = max(globalUntil, now + retryAfter)`, leaving the bucket untouched.
  2. A `retryAfter` alone (a route 429) sets the state to `remaining 0, resetAt now + retryAfter`.
  3. `remaining` and `resetAfter` together set the state to exactly those values (`resetAt = now + resetAfter`).
  4. Anything else leaves the state as it is.
- **`parse`:** `X-RateLimit-Bucket`, `X-RateLimit-Remaining` (an int), `X-RateLimit-Reset-After` and `Retry-After` (decimal seconds, converted to `Duration.ofNanos(Math.round(seconds * 1e9))`). `global` is true when `X-RateLimit-Global` is `true` (any case) or `X-RateLimit-Scope` is `global`. A malformed or negative number becomes null; `parse` never throws.
- **Threads.** Both public methods are `synchronized` (since JDK 24, JEP 491, `synchronized` no longer pins a virtual thread). The maps are `HashMap`s, bounded by the number of channels × routes the bot posts to.

- [ ] **Step 1: Write the failing test**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/discord/RateLimiterTest.java`:

```java
package capital.bomeo.dispatcher.discord;

import static org.junit.jupiter.api.Assertions.*;

import capital.bomeo.dispatcher.discord.RateLimiter.RateLimitHeaders;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.Test;

/// v276 V276-27: seed buckets, named buckets, 429s and the global block, on a clock the test moves.
class RateLimiterTest {

    static final class MutableClock extends Clock {
        private Instant now = Instant.parse("2026-12-16T15:00:00Z");

        void advance(Duration by) {
            now = now.plus(by);
        }

        @Override
        public Instant instant() {
            return now;
        }

        @Override
        public ZoneId getZone() {
            return ZoneOffset.UTC;
        }

        @Override
        public Clock withZone(ZoneId zone) {
            return this;
        }
    }

    private static final String ROUTE = RateLimiter.CREATE_MESSAGE;
    private static final String OTHER_ROUTE = "PATCH /channels/{channel.id}/messages/{message.id}";
    private static final String A = "111111111111111111";
    private static final String B = "222222222222222222";

    private final MutableClock clock = new MutableClock();
    private final RateLimiter limiter = new RateLimiter(clock);

    static RateLimitHeaders window(String bucket, int remaining, Duration resetAfter) {
        return new RateLimitHeaders(bucket, remaining, resetAfter, null, false);
    }

    @Test
    void anUnknownRouteSendsAtOnce() {
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void seedBucketsArePerRouteAndChannel() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(2)));
        assertEquals(Duration.ofSeconds(2), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ZERO, limiter.waitFor(OTHER_ROUTE, A));
        clock.advance(Duration.ofSeconds(2));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void aZeroWaitReservesOneRequest() {
        limiter.observe(ROUTE, A, window(null, 2, Duration.ofSeconds(1)));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));   // a wait reserves nothing
    }

    @Test
    void aNamedBucketReplacesTheSeedAndIsShared() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(5)));
        limiter.observe(ROUTE, A, window("abc", 1, Duration.ofSeconds(1)));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(ROUTE, A));
        limiter.observe(OTHER_ROUTE, A, new RateLimitHeaders("abc", null, null, null, false));
        assertEquals(Duration.ofSeconds(1), limiter.waitFor(OTHER_ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
    }

    @Test
    void aRoute429BlocksThatChannelForRetryAfter() {
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofMillis(1500), false));
        assertEquals(Duration.ofMillis(1500), limiter.waitFor(ROUTE, A));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        clock.advance(Duration.ofMillis(1500));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, A));
    }

    @Test
    void aGlobal429BlocksEverySendUntilItsReset() {
        limiter.observe(ROUTE, A, window(null, 0, Duration.ofSeconds(6)));
        limiter.observe(ROUTE, B, new RateLimitHeaders(null, null, null, Duration.ofSeconds(4), true));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(OTHER_ROUTE, "333333333333333333"));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, A));   // the global block first
        clock.advance(Duration.ofSeconds(4));
        assertEquals(Duration.ZERO, limiter.waitFor(ROUTE, B));
        assertEquals(Duration.ofSeconds(2), limiter.waitFor(ROUTE, A));   // then the bucket's own reset
    }

    @Test
    void aShorterGlobalNeverShortensALongerOne() {
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofSeconds(4), true));
        limiter.observe(ROUTE, A, new RateLimitHeaders(null, null, null, Duration.ofSeconds(1), true));
        assertEquals(Duration.ofSeconds(4), limiter.waitFor(ROUTE, A));
    }

    @Test
    void headersParseAndMalformedValuesBecomeNull() {
        Map<String, String> ok = Map.of("X-RateLimit-Bucket", "abc", "X-RateLimit-Remaining", "4",
                "X-RateLimit-Reset-After", "1.25", "Retry-After", "2", "X-RateLimit-Scope", "global");
        assertEquals(new RateLimitHeaders("abc", 4, Duration.ofMillis(1250), Duration.ofSeconds(2), true),
                RateLimitHeaders.parse(ok::get));
        assertTrue(RateLimitHeaders.parse(Map.of("X-RateLimit-Global", "True")::get).global());
        Map<String, String> bad = Map.of("X-RateLimit-Remaining", "many", "X-RateLimit-Reset-After", "-1",
                "Retry-After", "soon");
        assertEquals(RateLimitHeaders.NONE, RateLimitHeaders.parse(bad::get));
        assertEquals(RateLimitHeaders.NONE, RateLimitHeaders.parse(name -> null));
    }

    @Test
    void concurrentSendsNeverOverdrawABucket() throws Exception {
        limiter.observe(ROUTE, A, window(null, 150, Duration.ofSeconds(10)));
        List<Future<Integer>> sends = new ArrayList<>();
        try (ExecutorService threads = Executors.newVirtualThreadPerTaskExecutor()) {
            for (int t = 0; t < 3; t++) {
                sends.add(threads.submit(() -> {
                    int granted = 0;
                    for (int i = 0; i < 100; i++) {
                        granted += limiter.waitFor(ROUTE, A).isZero() ? 1 : 0;
                    }
                    return granted;
                }));
            }
        }
        int total = 0;
        for (Future<Integer> send : sends) {
            total += send.get();
        }
        assertEquals(150, total);
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=RateLimiterTest`
Expected: FAIL at `testCompile`: `package capital.bomeo.dispatcher.discord does not exist`.

- [ ] **Step 3: Implement `RateLimiter`**

`public final class RateLimiter` with a `///` doc comment that summarises the Decisions and says it never sleeps itself. State: a private `static final class Window { int remaining; Instant resetAt; }`, a `Map<String, String> routeBuckets`, a `Map<String, Window> windows` and an `Instant globalUntil` (initially `Instant.MIN`). Private helpers `key(route, channelId)`, `remainingWait(now, key)` and `parseSeconds(String) -> Duration` (null on a `NumberFormatException`, a negative value, a NaN or infinity) keep every method well below complexity 15. `parse` reads header names exactly as in the Decisions. The test passes them in that case, and V276-28 passes a case-insensitive lookup.

- [ ] **Step 4: Run the test to verify it passes**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl app -Dtest=RateLimiterTest`
Expected: PASS, `Tests run: 9, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -DskipTests`
Expected: `BUILD SUCCESS`.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/app/src/main/java/capital/bomeo/dispatcher/discord/RateLimiter.java services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/discord/RateLimiterTest.java
git commit -m "feat(v276): Discord rate limiter with seed and named buckets and a global block"
```
