# v276 — Java 25 + Kafka alert dispatcher, part 10: image, DLQ CLI, feature map

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-36..V276-37b (V276-38 and V276-38b are in part file `_10b-java-feature-map.md`, for the 1500-line cap). V276-36 builds the image: an extracted layered jar, an AOT cache trained during the build, the JFR ring, an entrypoint that owns every JVM flag, and `smoke-test.sh`, which checks the evidence the JVM itself emits. V276-36b adds the burst test that holds the image to the 280 MiB RSS bar under its compose caps. V276-37 is the `ReplayDlq` single-file CLI and the `tools-test` module that compiles it with `--enable-preview`, and V276-37b is its Testcontainers test for `replay-shadow`. V276-38 (in `_10b`) pins the Java 25 feature map with one test per row, and V276-38b writes the recruiter-facing README.

Abbreviations (index): `SVC` = `services/alert-dispatcher`, `J` = `SVC/app/src/main/java/capital/bomeo/dispatcher`, `JT` = `SVC/app/src/test/java/capital/bomeo/dispatcher`.

**Contracts from other parts these tasks consume (ledger and part files; rely on these names):**
- V276-24: aggregator `SVC/pom.xml` (`<modules><module>app</module></modules>`, Boot parent 4.2.0, properties `testcontainers.version`, `wiremock.version`, …), `SVC/app/pom.xml` (`<finalName>alert-dispatcher</finalName>`, surefire and failsafe with `contracts.dir`, PMD `check` in `verify`), `mvn-docker.sh <mvn args>` (image `maven:3.9.16-eclipse-temurin-25`, repo root at `/w`, Docker socket mounted, `TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal`), `SVC/.gitignore` (`target/`, `*.jfr`, `app.aot`). Tests use JUnit 6 and AssertJ from `spring-boot-starter-test`.
- V276-30 property keys and their environment variables: `dispatcher.discord.base-url` (env `DISPATCHER_DISCORD_BASEURL`, default `https://discord.com/api/v10`), `DISCORD_TOKEN`, `ALERT_SHADOW_DISCORD_TOKEN`, `ALERT_SIGNING_SECRET`, `ALERT_SIGNING_SECRET_PREVIOUS`, `KAFKA_BOOTSTRAP` (default `kafka:9092`).
- V276-26: `EnvelopeVerifier.sign(byte[] value, String secret) -> String`, `topicKey(String) -> byte[]`, `SIG_HEADER = "x-sig"`. V276-3's pinned vectors: `topic_key("test-secret")` = `657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0`, `sign(b'{"a":1}', "test-secret")` = `e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390`, and with `"old-secret"` it is `b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8`.
- V276-30b: a DLQ record on `alerts.v1.dlq` (1 partition) keeps the source key (`plan_id`, or the `kind` for status rows), the value and every original header, including `x-sig`, plus `x-exception-class` and `x-exception-message` (at most 500 chars).
- V276-21 fixtures: `contracts/fixtures/alert-event/alert-single.json` (a full envelope, phase `single`) and `contracts/fixtures/signed/alert-event.signed.json` `{"secret", "value_b64", "x-sig", "key_hex"}`.
- V276-25/25b/28/29/29b/32..35 type names, as the ledger gives them: records `AlertEvent`, `Post`, `Attachment` (`J/envelope`), `PlanState`, `DeliveryStats` (`J/streams`); sealed `DiscordResponse` (`J/discord`), `DeliveryResult` (`J/result`), `PlanEvent` (`J/streams`, nested records); `LogContext.run(AlertEvent, Callable<T>)` and `LogContext.EVENT_ID`; `PlanStateProcessor::process`, `DeliveryStats::add`, `DiscordClient::send`; `StatsController` (`J/web`), which uses `Gatherers.windowSliding`; `/actuator/health` on port 8080.
- Global Constraints: the JVM flags, the RSS bar of 280 MiB, compose `mem_limit: 320m`, the six topics with their partition counts, the IT broker image `apache/kafka:4.1.1` (Handoff, part 8).

**Decisions this part pins (check in review):**
- **The runtime base is `eclipse-temurin:25-jdk-noble`, not the JRE.** The spec runs `ReplayDlq.java` through the source launcher, which needs `jdk.compiler`, and the smoke test needs `jcmd` and `jfr` inside the container. Neither ships in the JRE. The major version is pinned and the patch comes with the monthly rebuild, the same policy as V276-24's `maven:3.9.16-eclipse-temurin-25`. The AOT cache is trained inside the image, so it always matches its JDK. The extra disk does not count against RSS.
- **The extracted layout is `/app/alert-dispatcher.jar` (the thin jar, whose manifest `Class-Path` points at `lib/`) plus `/app/lib/*.jar`.** The application's own classes are therefore *not* on `-cp '/app/lib/*'`, so `ReplayDlq` uses only Kafka clients, Jackson and the JDK, and derives the HKDF key itself with `javax.crypto.KDF`. Its tests check it against the same shared signed fixture that `EnvelopeVerifier` passes.
- **The image runs as root, like the bot image.** The JFR ring goes to `/app/logs`, which V276-39 bind-mounts from the host's `logs/`.
- **Compose healthcheck, for V276-39:** `["CMD", "/app/entrypoint.sh", "healthcheck"]` (bash `/dev/tcp`, because the image has no curl). **CI, for V276-40:** after the image build, run `MVN=mvn bash services/alert-dispatcher/smoke-test.sh <image>`.

Every Java task verifies with `bash services/alert-dispatcher/mvn-docker.sh …` (Docker Desktop must be running). No task runs the full Python suite. The controller commits, and each commit step names the files and the message only.

# Phase 10 — Java image, DLQ CLI, feature map

### Task V276-36: Image: layered jar, AOT cache, JFR, entrypoint; the smoke test

**Model:** sonnet — Dockerfile and shell with every flag and check pinned below; the JVM evidence it greps for is the only judgement, and the smoke run settles it.

First half of ledger row V276-36 (split at the 20 KB cap): the image and its idle smoke test. V276-36b adds `MemoryBudgetIT` and the burst.

**Files:**
- Create: `services/alert-dispatcher/Dockerfile`
- Create: `services/alert-dispatcher/Dockerfile.dockerignore`
- Create: `services/alert-dispatcher/entrypoint.sh`
- Create: `services/alert-dispatcher/smoke-test.sh`
- Create: `services/alert-dispatcher/tools/.gitkeep` (empty; the `COPY` of `tools/` needs the directory before V276-37 adds `ReplayDlq.java`)
- Modify (created by V276-24, part 7): `services/alert-dispatcher/app/pom.xml` (the `profiling` profile)
- Modify: `.dockerignore` (add `services/`)
- Read only: `Dockerfile` (the bot image: its `COPY . .` is why `services/` must leave the root context)

**Interfaces:**
- Consumes: V276-24's `app/pom.xml` and `mvn-docker.sh`; V276-30's environment keys; V276-35's `/actuator/health`; the class and method names in the part header for the JFR method-timing filter.
- Produces (ledger, final):
  - Build: `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .` **from the repo root**. Stages `build`, `base`, `profiling` and `runtime`; `runtime` is last, so it is the default target.
  - Layout: `/app/alert-dispatcher.jar`, `/app/lib/*.jar`, `/app/app.aot`, `/app/tools/` (V276-37 puts `ReplayDlq.java` there), `/app/entrypoint.sh`, JFR ring `/app/logs/alert-dispatcher.jfr` (recording name `dispatcher`).
  - `entrypoint.sh run|train|healthcheck` (`ENTRYPOINT ["/app/entrypoint.sh"]`, `CMD ["run"]`). `healthcheck` exits 0 iff `GET http://127.0.0.1:8080/actuator/health` returns a body containing `"status":"UP"`.
  - `smoke-test.sh <image>`: exits 1, printing one `FAIL:` line per miss, when idle RSS is above 280 MiB, no `-Xlog:aot` line shows the cache, an `[aot]` warning or error appears, a flag is missing from `jcmd VM.flags`, the JFR dump has no `jdk.MethodTiming` event, or the image's environment carries `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS` or `DISPATCHER_JFR_EXTRA`. It honours `SMOKE_IDLE_S` (default 60) and `MVN` (V276-36b).
  - Maven profile `profiling` (`app/pom.xml`) and Docker target `profiling`: the only places JEP 509's `jdk.CPUTimeSample` is switched on.

**Decisions this task pins (spec § Java side, Footprint, feature-map runtime rows; Handoff 10 and 13):**
- **One flag list.** `entrypoint.sh` holds `HEAP_FLAGS=(-XX:+UseSerialGC -Xmx72m -XX:MaxMetaspaceSize=96m -Xss512k -XX:ReservedCodeCacheSize=32m -XX:+UseCompactObjectHeaders)`. `train` and `run` both use it, because an AOT cache is used only when GC and object-header settings match the training run. `run` adds `-XX:AOTCache=/app/app.aot -Xlog:aot -XX:StartFlightRecording=<jfr>`. `train` adds `-XX:AOTCacheOutput=/app/app.aot -Dspring.context.exit=onRefresh` (JEP 514's one-step training; Spring exits once the context has refreshed, before any listener or Streams thread starts). **Changed by V276-36b** to meet the burst bar: `-Xmx72m`, and `run` also passes `NATIVE_FLAGS`: `-Djdk.nio.maxCachedBufferSize=65536 -XX:CICompilerCount=2 -XX:CompileCommand=MemLimit,*.*,8M~stop -XX:FlightRecorderOptions:memorysize=2m -XX:TrimNativeHeapInterval=5000`, with `MALLOC_ARENA_MAX=2`, and `-XX:+ExitOnOutOfMemoryError`, so compose restarts a container whose listener ran out of heap. The code blocks below show `HEAP_FLAGS` only.
- **JFR option:** `name=dispatcher,filename=/app/logs/alert-dispatcher.jfr,maxsize=16m,disk=true,dumponexit=true,method-timing=capital.bomeo.dispatcher.discord.DiscordClient::send;capital.bomeo.dispatcher.streams.PlanStateProcessor::process;capital.bomeo.dispatcher.streams.DeliveryStats::add`, then `,${DISPATCHER_JFR_EXTRA}` when that variable is set. Only the `profiling` stage sets it.
- **`JAVA_TOOL_OPTIONS` and `JDK_JAVA_OPTIONS` are unset by the entrypoint**, with one stderr line when either was set, so no flag reaches `jcmd`, `jfr` or the CLI by inheritance.
- **Training runs with throwaway values:** `ALERT_SIGNING_SECRET=aot-training DISCORD_TOKEN=aot-training KAFKA_BOOTSTRAP=127.0.0.1:9092`. A resolvable bootstrap address keeps the Kafka client configs valid, nothing listens there, and nothing is started before the exit.
- **The build stage packages only** (`-DskipTests -Dpmd.skip=true`). Tests and PMD gate the commit in CI's `mvn -B verify` (V276-40), before the image is built.

- [ ] **Step 1: Write the failing smoke test**

`services/alert-dispatcher/smoke-test.sh` (LF; `*.sh` is `eol=lf` already):

```bash
#!/usr/bin/env bash
# v276: alert-dispatcher image smoke test. Usage: bash services/alert-dispatcher/smoke-test.sh <image>
# Starts a throwaway single-node broker and the image on a private network, then checks the
# evidence the JVM itself emits: the AOT cache loaded (-Xlog:aot), the footprint flags in
# jcmd VM.flags, jdk.MethodTiming events in the JFR ring, and idle RSS within 280 MiB.
# Prints one FAIL line per miss and exits 1. SMOKE_IDLE_S (default 60) sets the idle wait.
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash would rewrite /proc/... and /app/... arguments
# No `grep -q` at the end of a pipe: under pipefail its early exit fails the writer (SIGPIPE).

image="${1:?usage: smoke-test.sh <image>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly RSS_LIMIT_KB=$((280 * 1024))
readonly KAFKA_IMAGE=apache/kafka:4.1.1
readonly FLAGS=(-XX:+UseSerialGC -XX:MaxHeapSize=75497472 -XX:MaxMetaspaceSize=100663296
  -XX:ThreadStackSize=512 -XX:ReservedCodeCacheSize=33554432 -XX:+UseCompactObjectHeaders)
run_id="ad-smoke-$$"
net="$run_id-net" broker="$run_id-kafka" app="$run_id-app"
fails=0

fail() { echo "FAIL: $*" >&2; fails=$((fails + 1)); }
die() { echo "FAIL: $*" >&2; docker logs --tail 50 "$app" >&2 2>&1 || true; exit 1; }
cleanup() {
  docker rm -f "$app" "$broker" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
}
trap cleanup EXIT

topic() {  # topic <name> <partitions> [--config k=v ...]
  docker exec "$broker" /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 \
    --create --if-not-exists --topic "$1" --partitions "$2" "${@:3}" >/dev/null
}

start_broker() {
  docker network create "$net" >/dev/null
  docker run -d --name "$broker" --network "$net" --network-alias kafka \
    -e KAFKA_NODE_ID=1 -e KAFKA_PROCESS_ROLES=broker,controller \
    -e KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093 \
    -e KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://kafka:9092 \
    -e KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER \
    -e KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT \
    -e KAFKA_CONTROLLER_QUORUM_VOTERS=1@localhost:9093 \
    -e KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1 \
    -e KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1 \
    -e KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1 \
    -e KAFKA_AUTO_CREATE_TOPICS_ENABLE=false "$KAFKA_IMAGE" >/dev/null
  for _ in $(seq 60); do
    if docker exec "$broker" /opt/kafka/bin/kafka-topics.sh --bootstrap-server kafka:9092 --list >/dev/null 2>&1; then
      topic alerts.v1 3 --config max.message.bytes=2097152
      topic delivery-results.v1 3
      topic alerts.v1.dlq 1 --config max.message.bytes=2097152
      topic plan-events.v1 3
      topic plan-state.v1 3 --config cleanup.policy=compact
      topic delivery-stats.v1 1
      return 0
    fi
    sleep 1
  done
  die "broker not ready after 60 s"
}

start_app() {
  docker run -d --name "$app" --network "$net" --memory 320m --memory-swap 320m \
    -e KAFKA_BOOTSTRAP=kafka:9092 -e ALERT_SIGNING_SECRET=smoke-secret \
    -e DISCORD_TOKEN=smoke-token -e DISPATCHER_DISCORD_BASEURL=http://127.0.0.1:9 \
    "$image" >/dev/null
  for _ in $(seq 120); do
    grep -q 'Started DispatcherApplication' <<<"$(docker logs "$app" 2>&1)" && return 0
    sleep 1
  done
  die "dispatcher did not start within 120 s"
}

check_image_env() {
  local env
  env="$(docker image inspect --format '{{json .Config.Env}}' "$image")"
  for var in JAVA_TOOL_OPTIONS JDK_JAVA_OPTIONS DISPATCHER_JFR_EXTRA; do
    [[ "$env" != *"\"$var="* ]] || fail "image environment sets $var"
  done
}

check_aot() {
  local logs
  logs="$(docker logs "$app" 2>&1)"
  grep -E '\[aot *\]' <<<"$logs" | grep -iE 'app\.aot|aot cache' >/dev/null \
    || fail "no -Xlog:aot line shows /app/app.aot in use"
  if grep -qE '\[(warning|error) *\]\[aot' <<<"$logs"; then
    fail "the JVM logged an [aot] warning or error"
  fi
  docker exec "$app" test -s /app/app.aot || fail "/app/app.aot missing or empty"
}

check_rss() {
  local rss
  rss="$(docker exec "$app" awk '/^VmRSS:/ {print $2}' /proc/1/status)"
  echo "smoke: idle RSS ${rss} kB (limit ${RSS_LIMIT_KB} kB)"
  ((rss <= RSS_LIMIT_KB)) || fail "idle RSS ${rss} kB exceeds ${RSS_LIMIT_KB} kB"
}

check_flags() {
  local flags cmdline
  flags="$(docker exec "$app" jcmd 1 VM.flags)"
  for flag in "${FLAGS[@]}"; do
    grep -qF -- "$flag" <<<"$flags" || fail "flag $flag missing from jcmd VM.flags"
  done
  cmdline="$(docker exec "$app" jcmd 1 VM.command_line)"
  grep -qF -- '-XX:AOTCache=/app/app.aot' <<<"$cmdline" || fail "-XX:AOTCache missing from the command line"
}

check_jfr() {
  local count
  docker exec "$app" jcmd 1 JFR.check | grep -E 'name=dispatcher.*maxsize=16(\.0)? ?MB' >/dev/null \
    || fail "JFR recording 'dispatcher' with maxsize 16 MB not running"
  docker exec "$app" jcmd 1 JFR.dump name=dispatcher filename=/tmp/smoke.jfr >/dev/null
  count="$(docker exec "$app" jfr summary /tmp/smoke.jfr | awk '$1 == "jdk.MethodTiming" {print $2}')"
  ((${count:-0} > 0)) || fail "no jdk.MethodTiming events in the JFR dump"
}

check_cli() {  # V276-37 ships the tool; until then the directory is all there is
  local out rc=0
  docker exec "$app" test -d /app/tools || { fail "/app/tools missing"; return; }
  docker exec "$app" test -f /app/tools/ReplayDlq.java || { echo "smoke: no ReplayDlq.java yet"; return; }
  out="$(docker exec -w /app "$app" java -Xmx48m -XX:-FlightRecorder --enable-preview --source 25 \
    -cp '/app/lib/*' tools/ReplayDlq.java 2>&1)" || rc=$?
  ((rc == 64)) && grep -qi usage <<<"$out" || fail "ReplayDlq without arguments: exit $rc, expected 64 and usage"
}

check_image_env
start_broker
start_app
check_aot
sleep "${SMOKE_IDLE_S:-60}"
check_rss
check_flags
check_jfr
check_cli

if ((fails > 0)); then
  exit 1
fi
echo "smoke: PASS ($image)"
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: exit 1 at `docker image inspect` (`No such image: swing-alert-dispatcher:local`), because no image exists yet.

- [ ] **Step 3: Write the entrypoint**

`services/alert-dispatcher/entrypoint.sh` (LF):

```bash
#!/usr/bin/env bash
# v276: alert-dispatcher entrypoint. The service's JVM flags live HERE and nowhere else, never
# in JAVA_TOOL_OPTIONS, which every JVM in the container (jcmd, jfr, the ReplayDlq CLI) would
# inherit. Modes: run (default), train (Docker build: writes the AOT cache), healthcheck.
set -euo pipefail

readonly JAR=/app/alert-dispatcher.jar
readonly AOT=/app/app.aot
readonly JFR_FILE=/app/logs/alert-dispatcher.jfr
readonly TIMED='capital.bomeo.dispatcher.discord.DiscordClient::send;capital.bomeo.dispatcher.streams.PlanStateProcessor::process;capital.bomeo.dispatcher.streams.DeliveryStats::add'
# Shared by train and run: the AOT cache is used only when these match the training run.
readonly HEAP_FLAGS=(-XX:+UseSerialGC -Xmx72m -XX:MaxMetaspaceSize=96m -Xss512k
  -XX:ReservedCodeCacheSize=32m -XX:+UseCompactObjectHeaders)

if [[ -n "${JAVA_TOOL_OPTIONS:-}${JDK_JAVA_OPTIONS:-}" ]]; then
  echo "entrypoint: ignoring JAVA_TOOL_OPTIONS/JDK_JAVA_OPTIONS; JVM flags live in entrypoint.sh" >&2
fi
unset JAVA_TOOL_OPTIONS JDK_JAVA_OPTIONS

jfr_option() {
  local opt="name=dispatcher,filename=${JFR_FILE},maxsize=16m,disk=true,dumponexit=true,method-timing=${TIMED}"
  if [[ -n "${DISPATCHER_JFR_EXTRA:-}" ]]; then
    opt+=",${DISPATCHER_JFR_EXTRA}"
  fi
  printf '%s' "$opt"
}

healthcheck() {
  local body
  exec 3<>/dev/tcp/127.0.0.1/8080
  printf 'GET /actuator/health HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n' >&3
  body="$(timeout 5 cat <&3)"
  [[ "$body" == *'"status":"UP"'* ]]
}

case "${1:-run}" in
  run)
    mkdir -p "$(dirname "$JFR_FILE")"
    exec java "${HEAP_FLAGS[@]}" -XX:AOTCache="$AOT" -Xlog:aot \
      -XX:StartFlightRecording="$(jfr_option)" -jar "$JAR"
    ;;
  train)
    exec java "${HEAP_FLAGS[@]}" -XX:AOTCacheOutput="$AOT" -Dspring.context.exit=onRefresh -jar "$JAR"
    ;;
  healthcheck)
    healthcheck
    ;;
  *)
    echo "usage: entrypoint.sh [run|train|healthcheck]" >&2
    exit 64
    ;;
esac
```

- [ ] **Step 4: Write the Dockerfile, its ignore file and the root `.dockerignore` line**

`services/alert-dispatcher/Dockerfile`:

```dockerfile
# syntax=docker/dockerfile:1
#
# v276: the alert-dispatcher image. Build from the REPO ROOT, so that contracts/ is in the context:
#   docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .
# BuildKit filters the context with Dockerfile.dockerignore beside this file, in place of the root
# .dockerignore (which excludes services/ from the bot image).
#
# JDK, not JRE: ReplayDlq.java runs through the source launcher (jdk.compiler), and the smoke test
# needs jcmd and jfr. The major version is pinned and the patch comes with the monthly rebuild. The
# AOT cache is trained below, inside this image, so it always matches its JDK.

FROM maven:3.9.16-eclipse-temurin-25 AS build
WORKDIR /w
COPY contracts/ contracts/
COPY services/alert-dispatcher/ services/alert-dispatcher/
WORKDIR /w/services/alert-dispatcher
# Tests and PMD gate the commit in CI's `mvn -B verify`; the image build only packages.
RUN --mount=type=cache,target=/root/.m2 mvn -B -q -pl app -am package -DskipTests -Dpmd.skip=true
# Extracted layered jar: /app/lib is a real directory of jars, the classpath the AOT cache is trained on.
RUN java -Djarmode=tools -jar app/target/alert-dispatcher.jar extract --layers --destination /extracted \
 && mkdir -p /extracted/dependencies /extracted/spring-boot-loader /extracted/snapshot-dependencies /extracted/application

FROM eclipse-temurin:25-jdk-noble AS base
WORKDIR /app
COPY --from=build /extracted/dependencies/ ./
COPY --from=build /extracted/spring-boot-loader/ ./
COPY --from=build /extracted/snapshot-dependencies/ ./
COPY --from=build /extracted/application/ ./
COPY services/alert-dispatcher/tools/ /app/tools/
COPY services/alert-dispatcher/entrypoint.sh /app/entrypoint.sh
# JEP 483/514/515: one training run writes app.aot (classes loaded and linked, method profiles).
RUN chmod 0755 /app/entrypoint.sh \
 && ALERT_SIGNING_SECRET=aot-training DISCORD_TOKEN=aot-training KAFKA_BOOTSTRAP=127.0.0.1:9092 \
    /app/entrypoint.sh train \
 && test -s /app/app.aot
EXPOSE 8080
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["run"]

# JEP 509 (experimental, Linux only): CPU-time sampling, for a dev machine. Build it with
# --target profiling. Never the production image, which is the last stage below.
FROM base AS profiling
ENV DISPATCHER_JFR_EXTRA="jdk.CPUTimeSample#enabled=true,jdk.CPUTimeSample#throttle=10ms"

FROM base AS runtime
```

`services/alert-dispatcher/Dockerfile.dockerignore`:

```
# v276: the build context filter for services/alert-dispatcher/Dockerfile, which is built with the
# REPO ROOT as context. Deny everything, then allow exactly the two trees the build copies, so .env,
# data/ and market_data/ never leave the machine.
**
!contracts/
!contracts/**
!services/alert-dispatcher/
!services/alert-dispatcher/**
services/alert-dispatcher/**/target/
services/alert-dispatcher/**/*.jfr
services/alert-dispatcher/**/app.aot
```

In the root `.dockerignore`, after the `market_data/` block, add:

```
# v276: the Java alert dispatcher builds its own image from
# services/alert-dispatcher/Dockerfile (context filtered by its own
# Dockerfile.dockerignore). The bot image never carries the Java tree.
# contracts/ stays: the bot validates its envelopes against those schemas.
services/
```

Create the empty `services/alert-dispatcher/tools/.gitkeep`.

- [ ] **Step 5: Add the `profiling` Maven profile**

In `services/alert-dispatcher/app/pom.xml`, add after `</build>`:

```xml
  <profiles>
    <!-- v276: JEP 509 CPU-time sampling is experimental (Linux only): a dev-machine profile,
         never the production image. Run: mvn -Pprofiling -pl app spring-boot:run -->
    <profile>
      <id>profiling</id>
      <build>
        <plugins>
          <plugin>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-maven-plugin</artifactId>
            <configuration>
              <jvmArguments>-XX:StartFlightRecording:filename=target/profile.jfr,jdk.CPUTimeSample#enabled=true,jdk.CPUTimeSample#throttle=10ms</jvmArguments>
            </configuration>
          </plugin>
        </plugins>
      </build>
    </profile>
  </profiles>
```

Run: `bash services/alert-dispatcher/mvn-docker.sh -q -pl app -Pprofiling help:active-profiles`
Expected: exit 0, and the output lists `profiling`.

- [ ] **Step 6: Build the image and run the smoke test**

Run: `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .`
Expected: exit 0. The training step logs Spring's start and exits, and `test -s /app/app.aot` passes. The `load build context` line transfers a few MB, not the repo.

Run: `bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: `smoke: idle RSS <n> kB (limit 286720 kB)`, `smoke: no ReplayDlq.java yet`, `smoke: PASS (swing-alert-dispatcher:local)`, exit 0.

If the AOT check fails, run the image with `docker run --rm --entrypoint java swing-alert-dispatcher:local -XX:AOTCache=/app/app.aot -Xlog:aot -version` and read the JVM's exact `[aot]` line. Then tighten the grep to that line's wording. Never loosen it to match nothing.

If `check_jfr` finds no `jdk.MethodTiming` event, run `jfr print --events jdk.MethodTiming` on the dump to see whether the JDK emits the event for timed methods that have not run yet. Do not drop the check: report it to the controller, because the spec names this event as the JFR evidence.

Run: `docker build -q -f - . <<'EOF'`, with this Dockerfile, to prove the bot context no longer carries the Java tree:

```dockerfile
FROM busybox:1.37
COPY . /ctx
RUN test ! -e /ctx/services && test -d /ctx/contracts
```

Expected: exit 0 (the root `.dockerignore` applies to a Dockerfile read from stdin).

Run: `docker build --target profiling -q -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:profiling . && docker image inspect --format '{{json .Config.Env}}' swing-alert-dispatcher:profiling`
Expected: the output contains `DISPATCHER_JFR_EXTRA=jdk.CPUTimeSample#enabled=true`. Smoke-testing the `profiling` image must fail with `FAIL: image environment sets DISPATCHER_JFR_EXTRA`. Run `SMOKE_IDLE_S=1 bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:profiling` once to see that, then `docker rmi swing-alert-dispatcher:profiling`.

- [ ] **Step 7: Commit**

```bash
git add --chmod=+x services/alert-dispatcher/entrypoint.sh services/alert-dispatcher/smoke-test.sh
git add services/alert-dispatcher/Dockerfile services/alert-dispatcher/Dockerfile.dockerignore services/alert-dispatcher/tools/.gitkeep services/alert-dispatcher/app/pom.xml .dockerignore
git commit -m "feat(v276): alert-dispatcher image with AOT cache, JFR ring and JVM-evidence smoke test"
```

### Task V276-36b: The burst under the caps: `MemoryBudgetIT` and the `image-it` profile

**Model:** sonnet — one Testcontainers test against the built image, with every number pinned; the profile wiring is mechanical.

Second half of ledger row V276-36 (split at the 20 KB cap). The spec bars the image at 280 MiB RSS idle **and** under the burst, with `-Xmx72m` and no `OutOfMemoryError`. The test runs the real image, with its real entrypoint flags, inside the compose memory cap (320m, no swap), and measures the process's own `VmRSS`.

**Files:**
- Create: `services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/MemoryBudgetIT.java`
- Modify (created by V276-24, part 7): `services/alert-dispatcher/app/pom.xml` (failsafe excludes `MemoryBudgetIT` by default; profile `image-it` runs only it)
- Modify: `services/alert-dispatcher/smoke-test.sh` (runs the burst after the idle checks)

**Interfaces:**
- Consumes: V276-36's image (`swing-alert-dispatcher:local`), `entrypoint.sh healthcheck`, `smoke-test.sh` (`here`, `fail`, `cleanup`, `fails`); V276-26 `EnvelopeVerifier.sign`, `SIG_HEADER`; V276-21's `contracts/fixtures/alert-event/alert-single.json`; V276-24's `contracts.dir` system property and the Testcontainers dependencies.
- Produces: `mvn -pl app -Pimage-it verify -Ddispatcher.image=<image>` runs `MemoryBudgetIT` alone (no surefire tests, no PMD). A plain `mvn verify` never runs it, because it needs a built image. `smoke-test.sh` runs it unless `SMOKE_SKIP_BURST=1`, through `$MVN` when that is set (CI: `MVN=mvn`) and `mvn-docker.sh` otherwise.

**Decisions this task pins:**
- **The burst:** 300 small envelopes and 30 near-2 MiB ones (a 1,400,000-byte PNG, about 1.87 MB of base64, under the 1.9 MiB oversize line), all published at once to `alerts.v1` with distinct `plan_id` keys. Every one must come back `delivered`. RSS is sampled every 500 ms from `/proc/1/status` (`java` is PID 1, because the entrypoint `exec`s it), and the maximum must be at most 280 MiB (286,720 kB).
- **Discord is a WireMock container** (`wiremock/wiremock:3.13.1`, alias `discord`), so the dispatcher reaches it by network alias. Stubs: `POST /channels/<digits>/messages` returns `{"id":"1300000000000000001"}`, and `GET /users/@me` returns `{"id":"1","username":"burst"}`, so V276-35's health is `UP`. Check that the WireMock tag exists on Docker Hub before pinning it, as V276-24 did for its pins, and use the newest 3.13.x when 3.13.1 is gone.
- **The broker** is Testcontainers' `apache/kafka:4.1.1` with `withListener("kafka:19092")` for in-network clients. The test creates the six topics with the Global Constraints partition counts, and `max.message.bytes=2097152` on `alerts.v1` and `alerts.v1.dlq`.
- **Caps as in compose:** memory 320 MiB with memory-swap equal to it (no swap), so an overshoot is an OOM kill, which the test also asserts against.
- **Missing image property is a failure, not a skip:** `@BeforeAll` fails with `set -Ddispatcher.image (smoke-test.sh passes it)`.

- [ ] **Step 1: Write the failing test**

`services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/MemoryBudgetIT.java`:

```java
package capital.bomeo.dispatcher;

import static com.github.tomakehurst.wiremock.client.WireMock.get;
import static com.github.tomakehurst.wiremock.client.WireMock.okJson;
import static com.github.tomakehurst.wiremock.client.WireMock.post;
import static com.github.tomakehurst.wiremock.client.WireMock.postRequestedFor;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathEqualTo;
import static com.github.tomakehurst.wiremock.client.WireMock.urlPathMatching;
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.fail;

import capital.bomeo.dispatcher.envelope.EnvelopeVerifier;
import com.github.tomakehurst.wiremock.client.WireMock;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.SplittableRandom;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLong;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerConfig;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerConfig;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.MethodOrderer.OrderAnnotation;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.testcontainers.containers.GenericContainer;
import org.testcontainers.containers.Network;
import org.testcontainers.containers.wait.strategy.Wait;
import org.testcontainers.kafka.KafkaContainer;
import org.testcontainers.utility.DockerImageName;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-36b: the built image under the spec's burst, inside its compose caps.
/// Runs only in the `image-it` profile (`smoke-test.sh`), because it needs the image built first.
@TestMethodOrder(OrderAnnotation.class)
class MemoryBudgetIT {

    static final long RSS_LIMIT_KB = 280L * 1024;
    static final long CAP_BYTES = 320L * 1024 * 1024;
    static final String SECRET = "burst-secret";
    static final int SMALL = 300;
    static final int LARGE = 30;
    static final int LARGE_PNG_BYTES = 1_400_000;
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Network NET = Network.newNetwork();
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:4.1.1")
            .withNetwork(NET).withListener("kafka:19092");
    static final GenericContainer<?> DISCORD = new GenericContainer<>("wiremock/wiremock:3.13.1")
            .withNetwork(NET).withNetworkAliases("discord").withExposedPorts(8080);
    static GenericContainer<?> app;
    static WireMock wiremock;

    @BeforeAll
    static void start() throws Exception {
        String image = System.getProperty("dispatcher.image", "");
        if (image.isBlank()) {
            fail("set -Ddispatcher.image (smoke-test.sh passes it)");
        }
        KAFKA.start();
        DISCORD.start();
        createTopics();
        wiremock = new WireMock(DISCORD.getHost(), DISCORD.getMappedPort(8080));
        wiremock.register(post(urlPathMatching("/channels/[0-9]+/messages"))
                .willReturn(okJson("{\"id\":\"1300000000000000001\"}")));
        wiremock.register(get(urlPathEqualTo("/users/@me"))
                .willReturn(okJson("{\"id\":\"1\",\"username\":\"burst\"}")));
        app = new GenericContainer<>(DockerImageName.parse(image))
                .withNetwork(NET)
                .withEnv(Map.of("KAFKA_BOOTSTRAP", "kafka:19092", "ALERT_SIGNING_SECRET", SECRET,
                        "DISCORD_TOKEN", "burst-token", "ALERT_SHADOW_DISCORD_TOKEN", "burst-shadow",
                        "DISPATCHER_DISCORD_BASEURL", "http://discord:8080"))
                .withCreateContainerCmdModifier(cmd -> cmd.getHostConfig()
                        .withMemory(CAP_BYTES).withMemorySwap(CAP_BYTES))
                .waitingFor(Wait.forLogMessage(".*Started DispatcherApplication.*", 1)
                        .withStartupTimeout(Duration.ofSeconds(120)));
        app.start();
    }

    @AfterAll
    static void stop() {
        if (app != null) {
            app.stop();
        }
        DISCORD.stop();
        KAFKA.stop();
        NET.close();
    }

    static void createTopics() throws Exception {
        Map<String, String> big = Map.of("max.message.bytes", "2097152");
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(
                    new NewTopic("alerts.v1", 3, (short) 1).configs(big),
                    new NewTopic("delivery-results.v1", 3, (short) 1),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1).configs(big),
                    new NewTopic("plan-events.v1", 3, (short) 1),
                    new NewTopic("plan-state.v1", 3, (short) 1).configs(Map.of("cleanup.policy", "compact")),
                    new NewTopic("delivery-stats.v1", 1, (short) 1))).all().get();
        }
    }

    static long rssKb() throws Exception {
        var out = app.execInContainer("awk", "/^VmRSS:/ {print $2}", "/proc/1/status");
        return Long.parseLong(out.getStdout().trim());
    }

    static byte[] envelope(int i, String pngBase64) throws Exception {
        Path fixture = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json");
        ObjectNode doc = (ObjectNode) JSON.readTree(Files.readAllBytes(fixture));
        Instant now = Instant.now().truncatedTo(ChronoUnit.MICROS);
        doc.put("event_id", "burst-" + i);
        doc.put("plan_id", "plan-burst-" + i);
        doc.put("handed_off_at", now.toString());
        doc.put("deadline", now.plusSeconds(180).toString());
        for (JsonNode post : doc.withArray("posts")) {
            ((ObjectNode) post).putNull("already_posted_message_id");
        }
        if (pngBase64 != null) {
            ObjectNode first = (ObjectNode) doc.withArray("posts").get(0);
            first.putObject("attachment").put("filename", "chart.png").put("png_base64", pngBase64);
        }
        return JSON.writeValueAsBytes(doc);
    }

    static int postsPerEvent() throws Exception {
        Path fixture = Path.of(System.getProperty("contracts.dir"), "fixtures", "alert-event", "alert-single.json");
        return JSON.readTree(Files.readAllBytes(fixture)).get("posts").size();
    }

    static void publishBurst() throws Exception {
        byte[] png = new byte[LARGE_PNG_BYTES];
        new SplittableRandom(7).nextBytes(png);
        String large = Base64.getEncoder().encodeToString(png);
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ProducerConfig.MAX_REQUEST_SIZE_CONFIG, 2_097_152, ProducerConfig.ACKS_CONFIG, "all");
        try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
            for (int i = 0; i < SMALL + LARGE; i++) {
                byte[] value = envelope(i, i < LARGE ? large : null);
                var record = new ProducerRecord<>("alerts.v1", "plan-burst-" + i, value);
                record.headers().add(EnvelopeVerifier.SIG_HEADER, EnvelopeVerifier.sign(value, SECRET).getBytes(UTF_8));
                producer.send(record);
            }
            producer.flush();
        }
    }

    static Set<String> deliveredWithin(Duration window) {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                ConsumerConfig.GROUP_ID_CONFIG, "burst-reader", ConsumerConfig.AUTO_OFFSET_RESET_CONFIG, "earliest",
                ConsumerConfig.ISOLATION_LEVEL_CONFIG, "read_committed");
        Set<String> delivered = new HashSet<>();
        List<String> other = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            consumer.subscribe(List.of("delivery-results.v1"));
            long until = System.nanoTime() + window.toNanos();
            while (delivered.size() < SMALL + LARGE && System.nanoTime() < until) {
                for (var r : consumer.poll(Duration.ofMillis(500))) {
                    JsonNode result = JSON.readTree(r.value());
                    if ("delivered".equals(result.get("kind").asString())) {
                        delivered.add(result.get("event_id").asString());
                    } else {
                        other.add(result.get("event_id").asString() + "=" + result.get("kind").asString());
                    }
                }
            }
        }
        assertThat(other).as("non-delivered results").isEmpty();
        return delivered;
    }

    @Test
    @Order(1)
    void idleRssIsWithinTheBudgetAndTheHealthcheckPasses() throws Exception {
        long until = System.nanoTime() + Duration.ofSeconds(60).toNanos();
        int exit = -1;
        while (exit != 0 && System.nanoTime() < until) {
            exit = app.execInContainer("/app/entrypoint.sh", "healthcheck").getExitCode();
            Thread.sleep(1000);
        }
        assertThat(exit).as("entrypoint.sh healthcheck").isZero();
        assertThat(rssKb()).isLessThanOrEqualTo(RSS_LIMIT_KB);
    }

    @Test
    @Order(2)
    void aBurstOfSmallAndNearTwoMibAlertsStaysWithinTheBudget() throws Exception {
        AtomicLong maxRss = new AtomicLong(rssKb());
        AtomicBoolean sampling = new AtomicBoolean(true);
        Thread sampler = Thread.ofVirtual().start(() -> {
            while (sampling.get()) {
                try {
                    maxRss.accumulateAndGet(rssKb(), Math::max);
                    Thread.sleep(500);
                } catch (InterruptedException _) {
                    return;
                } catch (Exception _) {
                    // the container is gone; the isRunning assertion below reports it
                }
            }
        });

        publishBurst();
        Set<String> delivered = deliveredWithin(Duration.ofSeconds(240));
        sampling.set(false);
        sampler.join();

        assertThat(delivered).hasSize(SMALL + LARGE);
        assertThat(maxRss.get()).as("max VmRSS kB during the burst").isLessThanOrEqualTo(RSS_LIMIT_KB);
        assertThat(app.isRunning()).isTrue();
        assertThat(app.getDockerClient().inspectContainerCmd(app.getContainerId()).exec()
                .getState().getOOMKilled()).isNotEqualTo(Boolean.TRUE);
        assertThat(app.getLogs()).doesNotContain("OutOfMemoryError");
        assertThat(wiremock.find(postRequestedFor(urlPathMatching("/channels/[0-9]+/messages"))))
                .hasSize((SMALL + LARGE) * postsPerEvent());
    }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -Dit.test=MemoryBudgetIT -Dtest=none -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL in `@BeforeAll` with `set -Ddispatcher.image (smoke-test.sh passes it)`: nothing passes the image yet, and nothing keeps the test out of a plain `verify`.

- [ ] **Step 3: Wire the profile and the default exclusion**

In `services/alert-dispatcher/app/pom.xml`:
- On the existing `maven-failsafe-plugin`, add `<excludes><exclude>**/MemoryBudgetIT.java</exclude></excludes>` to its `<configuration>`, so a plain `mvn verify` (CI, the monthly rebuild) never needs a built image.
- Add a second profile to the `<profiles>` block V276-36 created:

```xml
    <!-- v276: MemoryBudgetIT runs the BUILT image (smoke-test.sh passes -Ddispatcher.image). -->
    <profile>
      <id>image-it</id>
      <properties>
        <dispatcher.image>swing-alert-dispatcher:local</dispatcher.image>
        <pmd.skip>true</pmd.skip>
      </properties>
      <build>
        <plugins>
          <plugin>
            <groupId>org.apache.maven.plugins</groupId>
            <artifactId>maven-surefire-plugin</artifactId>
            <configuration>
              <skip>true</skip>
            </configuration>
          </plugin>
          <plugin>
            <groupId>org.apache.maven.plugins</groupId>
            <artifactId>maven-failsafe-plugin</artifactId>
            <configuration>
              <includes combine.self="override">
                <include>**/MemoryBudgetIT.java</include>
              </includes>
              <excludes combine.self="override"/>
              <systemPropertyVariables>
                <dispatcher.image>${dispatcher.image}</dispatcher.image>
              </systemPropertyVariables>
            </configuration>
          </plugin>
        </plugins>
      </build>
    </profile>
```

Failsafe's `systemPropertyVariables` merge with V276-24's `contracts.dir` entry, which the test also reads.

- [ ] **Step 4: Run the burst against the image**

Run: `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .` (if the source changed since V276-36's build)
Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app -Pimage-it -Ddispatcher.image=swing-alert-dispatcher:local`
Expected: `Tests run: 2, Failures: 0, Errors: 0` for `MemoryBudgetIT`, and no other test class runs.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl app`
Expected: `BUILD SUCCESS`, and the failsafe summary does not list `MemoryBudgetIT`.

If the burst RSS is above the bar, do not raise it. Report the measured maximum to the controller: the spec's capacity gate decides, and only the partner moves the bar.

- [ ] **Step 5: Run the burst from the smoke test**

In `services/alert-dispatcher/smoke-test.sh`, replace the block from `if ((fails > 0)); then` to the end with:

```bash
# V276-36b: the burst, from MemoryBudgetIT against this same image (its own broker and Discord stub).
cleanup
if [[ "${SMOKE_SKIP_BURST:-0}" == 1 ]]; then
  echo "smoke: burst skipped (SMOKE_SKIP_BURST=1)"
else
  if [[ -n "${MVN:-}" ]]; then
    read -ra mvn_cmd <<<"$MVN"
  else
    mvn_cmd=(bash "$here/mvn-docker.sh")
  fi
  (cd "$here" && "${mvn_cmd[@]}" -q verify -pl app -Pimage-it -Ddispatcher.image="$image") \
    || fail "MemoryBudgetIT failed: burst RSS, delivery or OOM (see the failsafe report)"
fi

if ((fails > 0)); then
  exit 1
fi
echo "smoke: PASS ($image)"
```

Run: `bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: the idle checks as in V276-36, then the failsafe run, then `smoke: PASS (swing-alert-dispatcher:local)`, exit 0.

Run: `SMOKE_SKIP_BURST=1 SMOKE_IDLE_S=5 bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: `smoke: burst skipped (SMOKE_SKIP_BURST=1)`, then PASS.

- [ ] **Step 6: Commit**

```bash
git add services/alert-dispatcher/app/src/test/java/capital/bomeo/dispatcher/MemoryBudgetIT.java services/alert-dispatcher/app/pom.xml services/alert-dispatcher/smoke-test.sh
git commit -m "test(v276): alert-dispatcher image holds 240 MB RSS under the burst inside its 288m cap"
```

### Task V276-37: `ReplayDlq` CLI and the `tools-test` module

**Model:** sonnet — a single-file tool with every subcommand, exit code and rewrite pinned; preview APIs are named exactly below.

First half of ledger row V276-37 (split at the 20 KB cap): the tool with `list` and `replay-shadow`, its module and the unit tests. V276-37b adds `show` and `export` (the structured scope) and `ReplayDlqShadowIT` against a real broker.

**Files:**
- Create: `services/alert-dispatcher/tools/ReplayDlq.java`
- Create: `services/alert-dispatcher/tools-test/pom.xml`
- Create: `services/alert-dispatcher/tools-test/src/test/java/ReplayDlqTest.java`
- Modify (created by V276-24, part 7): `services/alert-dispatcher/pom.xml` (add `<module>tools-test</module>`)

**Interfaces:**
- Consumes: V276-30b's DLQ record shape; V276-3's vectors; V276-21's signed and `alert-single` fixtures; V276-36's layout and `smoke-test.sh` `check_cli` (exit 64 and `usage` with no arguments).
- Produces (ledger, final):
  - `docker compose exec alert-dispatcher java -Xmx48m -XX:-FlightRecorder --enable-preview --source 25 -cp '/app/lib/*' tools/ReplayDlq.java list|show <offset>|export <offset>|replay-shadow <offset>` (working directory `/app`).
  - Exit codes: 0 done, 2 refused (`replay-shadow` preconditions), 3 no record at that offset, 64 usage.
  - Environment, never the command line: `KAFKA_BOOTSTRAP` (default `kafka:9092`), `ALERT_SIGNING_SECRET`, `ALERT_SIGNING_SECRET_PREVIOUS`, `ALERT_SHADOW_CHANNEL_ID`, `ALERT_HANDOFF_DEADLINE_S` (default `20`), `DISPATCHER_URL` (default `http://localhost:8080`). V276-39 must give the `alert-dispatcher` service `ALERT_SHADOW_CHANNEL_ID` and `ALERT_HANDOFF_DEADLINE_S` from `.env`.
  - Members the tests reach by reflection (V276-37b uses `ReplayDlqTest.cli`): `int run(List<String> args, Map<String, String> env, PrintStream out, PrintStream err)`; `String listLine(ConsumerRecord<String, byte[]> r)`; `List<String> listPages(List<ConsumerRecord<String, byte[]>> records, int pageSize)`; `byte[] shadowValue(byte[] value, String shadowChannel, Instant now, Duration deadlineIn)`; `String refusal(Map<String, String> env)` (null when `replay-shadow` may run); `byte[] topicKey(String secret)`; `String sign(byte[] value, String secret)`. V276-37b adds `verify`, `exportDoc` and the V276-3 vector test.

**Decisions this task pins (spec § Java side `tools/ReplayDlq.java`, feature map rows 485, 502, 505, 511, 512):**
- **A compact source file** (JEP 512): no class declaration, an instance `void main(String[] args)` that calls `System.exit(run(List.of(args), System.getenv(), System.out, System.err))`. It starts with `import module java.base;` and `import module java.net.http;` (JEP 511), then single-type imports of the Kafka client and `tools.jackson.databind` types. It uses no dispatcher class: those are off `-cp '/app/lib/*'` (part header). Every method stays below cyclomatic complexity 15.
- **Stable values** (JEP 502, preview): `final StableValue<Map<String, String>> env = StableValue.of()` (set once by `run`) and `final StableValue<KafkaConsumer<String, byte[]>> consumer = StableValue.of()`; V276-37b adds the HTTP client. The consumer is created with `consumer.orElseSet(...)` only by a subcommand that reads Kafka, and `run` closes it in a `finally` when `consumer.isSet()`. Consumer config: `bootstrap.servers` from the environment, no `group.id`, `enable.auto.commit=false`, `isolation.level=read_committed`, `fetch.max.bytes=4194304`, `max.partition.fetch.bytes=2621440`, String and byte-array deserialisers. It reads by `assign` + `seek` only, so it never joins a group and never commits.
- **`list`:** reads `alerts.v1.dlq` partition 0 from the beginning to its end offset, then prints `listPages(records, 20)`. `listPages` uses `Gatherers.windowFixed(pageSize)` (JEP 485): each page is a header `# offsets <first>..<last>` followed by one `listLine` per record. `listLine` is tab-separated: offset, `Instant.ofEpochMilli(timestamp)`, key, the value's `event_id` (or `-` when the value is not a JSON object carrying one), the simple class name from `x-exception-class` (or `-`), and `x-exception-message` with every whitespace run collapsed to one space and cut to 80 chars (or `-`).
- **`show` and `export` arrive in V276-37b.** Until then `run` answers them with the usage (exit 64), as it does any subcommand it does not know.
- **`replay-shadow <offset>`:** checks `refusal(env)` first, before any Kafka client exists, and returns 2 with `replay-shadow refused: <reason>` on stderr. The reasons, in order, are `ALERT_SHADOW_CHANNEL_ID is empty`, `ALERT_SHADOW_CHANNEL_ID is not a channel id` (not `^[0-9]{1,20}$`) and `ALERT_SIGNING_SECRET is empty`. It then fetches the record (exit 3 when absent) and builds `shadowValue(value, channel, Instant.now(), Duration.ofSeconds(<ALERT_HANDOFF_DEADLINE_S>))`, which sets `shadow: true`, every `posts[i].channel_id` to the channel, every `posts[i].already_posted_message_id` to null, `handed_off_at` to `now` and `deadline` to `now + deadlineIn`. Both timestamps are written in Python's `isoformat()` form, `uuuu-MM-dd'T'HH:mm:ss.SSSSSS+00:00`, and every other field is kept, including `event_id` and the nonces. A value that is not a JSON object with a `posts` array gives `IllegalArgumentException("not an envelope")`, which is exit 2 with `replay-shadow refused: not an envelope`. It produces the result to `alerts.v1` under the DLQ record's key, with one header `x-sig` = `sign(newValue, ALERT_SIGNING_SECRET)`. Producer: `acks=all`, `enable.idempotence=true`, `max.request.size=2097152`, `buffer.memory=4194304`, closed after the send's `get(10, SECONDS)`. It prints `replayed offset=<n> event_id=<id> as shadow to channel <c>`. **There is no live replay mode.**
- **Signing** matches `EnvelopeVerifier` byte for byte. `topicKey`: `KDF.getInstance("HKDF-SHA256").deriveData(HKDFParameterSpec.ofExtract().addIKM(secret UTF-8).thenExpand("alerts.v1" UTF-8, 32))`. `sign` is lower-case hex HMAC-SHA256 under that key.
- **The usage text**, on stderr with exit 64, is `usage: ReplayDlq.java list | show <offset> | export <offset> | replay-shadow <offset>`. It is printed for no arguments, an unknown subcommand, a missing offset or a non-numeric one.

- [ ] **Step 1: Write the module and the failing tests**

Add `<module>tools-test</module>` after `<module>app</module>` in `services/alert-dispatcher/pom.xml`.

`services/alert-dispatcher/tools-test/pom.xml`: parent `capital.bomeo:alert-dispatcher-parent:1.0.0`, artifact `alert-dispatcher-tools-test`, a `<description>` saying it compiles `tools/ReplayDlq.java` as a test source with preview features and is never packaged, and properties `maven.deploy.skip` and `maven.install.skip` set to `true`. Test-scope dependencies (versions from the Boot BOM): `org.apache.kafka:kafka-clients`, `tools.jackson.core:jackson-databind`, `org.junit.jupiter:junit-jupiter`, `org.assertj:assertj-core`, `org.testcontainers:testcontainers-kafka` and `org.testcontainers:testcontainers-junit-jupiter`. Plugins:
- `org.codehaus.mojo:build-helper-maven-plugin` (Boot-managed version), execution `add-test-source` in `generate-test-sources`, source `${project.basedir}/../tools`.
- `maven-compiler-plugin`: `<release>25</release>`, `<compilerArgs><arg>--enable-preview</arg></compilerArgs>`.
- `maven-surefire-plugin` and `maven-failsafe-plugin` (failsafe with the `integration-test` and `verify` goals): `<argLine>--enable-preview</argLine>`, and `<systemPropertyVariables>` with `contracts.dir` = `${project.basedir}/../../../contracts`, `tool.source` = `${project.basedir}/../tools/ReplayDlq.java` and `svc.dir` = `${project.basedir}/..`.
- `maven-jar-plugin`: `<skipIfEmpty>true</skipIfEmpty>`.

`services/alert-dispatcher/tools-test/src/test/java/ReplayDlqTest.java` (unnamed package, like the tool):

```java
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.junit.jupiter.api.Assertions.assertTimeoutPreemptively;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.time.Instant;
import java.util.Base64;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.LongStream;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.common.header.internals.RecordHeaders;
import org.apache.kafka.common.record.TimestampType;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/// v276 V276-37: the DLQ CLI's read-only modes, its rewrite and its refusals, without a broker.
class ReplayDlqTest {

    static final Path CONTRACTS = Path.of(System.getProperty("contracts.dir"));
    static final Path TOOL = Path.of(System.getProperty("tool.source"));
    static final Path SVC = Path.of(System.getProperty("svc.dir"));
    static final JsonMapper JSON = JsonMapper.builder().build();
    static final Instant NOW = Instant.parse("2026-12-17T10:00:00Z");
    static final String CLASS = "capital.bomeo.dispatcher.envelope.InvalidEnvelopeException";

    /// The tool is an implicitly declared class (JEP 512), which code cannot name, so the tests
    /// reach its members by reflection on a fresh instance per call.
    static Object call(String method, Object... args) throws Exception {
        Class<?> cls = Class.forName("ReplayDlq");
        Constructor<?> ctor = cls.getDeclaredConstructor();
        ctor.setAccessible(true);
        Object tool = ctor.newInstance();
        for (Method m : cls.getDeclaredMethods()) {
            if (m.getName().equals(method) && m.getParameterCount() == args.length) {
                m.setAccessible(true);
                try {
                    return m.invoke(tool, args);
                } catch (InvocationTargetException e) {
                    throw e.getCause() instanceof Exception x ? x : e;
                }
            }
        }
        throw new NoSuchMethodException(method);
    }

    record Run(int exit, String out, String err) {}

    static Run cli(Map<String, String> env, String... args) throws Exception {
        var out = new ByteArrayOutputStream();
        var err = new ByteArrayOutputStream();
        int exit = (int) call("run", List.of(args), env, new PrintStream(out, true, UTF_8), new PrintStream(err, true, UTF_8));
        return new Run(exit, out.toString(UTF_8), err.toString(UTF_8));
    }

    static JsonNode signedFixture() throws Exception {
        return JSON.readTree(Files.readAllBytes(CONTRACTS.resolve("fixtures/signed/alert-event.signed.json")));
    }

    static byte[] alertSingle() throws Exception {
        return Files.readAllBytes(CONTRACTS.resolve("fixtures/alert-event/alert-single.json"));
    }

    static ConsumerRecord<String, byte[]> dead(long offset, byte[] value, String exceptionClass, String message) {
        var headers = new RecordHeaders();
        headers.add("x-sig", "00".getBytes(UTF_8));
        if (exceptionClass != null) {
            headers.add("x-exception-class", exceptionClass.getBytes(UTF_8));
            headers.add("x-exception-message", message.getBytes(UTF_8));
        }
        return new ConsumerRecord<>("alerts.v1.dlq", 0, offset, Instant.parse("2026-12-16T15:00:05Z").toEpochMilli(),
                TimestampType.CREATE_TIME, -1, -1, "plan-key", value, headers, Optional.empty());
    }

    @Test
    void theKeyAndTheSignatureMatchTheSharedFixture() throws Exception {
        JsonNode f = signedFixture();
        String secret = f.get("secret").asString();
        byte[] value = Base64.getDecoder().decode(f.get("value_b64").asString());
        assertThat(HexFormat.of().formatHex((byte[]) call("topicKey", secret))).isEqualTo(f.get("key_hex").asString());
        assertThat(call("sign", value, secret)).isEqualTo(f.get("x-sig").asString());
    }

    @Test
    void aListLineCarriesOffsetTimeKeyEventAndException() throws Exception {
        String eventId = JSON.readTree(alertSingle()).get("event_id").asString();
        assertThat(call("listLine", dead(7, alertSingle(), CLASS, "x-sig does not verify")))
                .isEqualTo("7\t2026-12-16T15:00:05Z\tplan-key\t" + eventId + "\tInvalidEnvelopeException\tx-sig does not verify");
    }

    @Test
    void anUndecodableValueAndMissingHeadersListAsDashes() throws Exception {
        assertThat(call("listLine", dead(0, "{nope".getBytes(UTF_8), null, null)))
                .isEqualTo("0\t2026-12-16T15:00:05Z\tplan-key\t-\t-\t-");
    }

    @Test
    void aLongMessageIsCutTo80CharactersOnOneLine() throws Exception {
        String line = (String) call("listLine", dead(1, alertSingle(), CLASS, "line one\n\tline two " + "x".repeat(200)));
        String message = line.substring(line.lastIndexOf('\t') + 1);
        assertThat(message).hasSize(80).startsWith("line one line two x").doesNotContain("\n");
    }

    @Test
    @SuppressWarnings("unchecked")
    void listPagesGroupsTwentyRecordsPerPage() throws Exception {
        List<ConsumerRecord<String, byte[]>> records = LongStream.range(0, 45)
                .mapToObj(i -> dead(i, "{}".getBytes(UTF_8), null, null)).toList();
        List<String> lines = (List<String>) call("listPages", records, 20);
        assertThat(lines).hasSize(48);
        assertThat(lines.stream().filter(l -> l.startsWith("# ")))
                .containsExactly("# offsets 0..19", "# offsets 20..39", "# offsets 40..44");
    }

    @Test
    void theShadowValueRewritesChannelsTimesAndEchoesOnly() throws Exception {
        JsonNode before = JSON.readTree(alertSingle());
        JsonNode after = JSON.readTree((byte[]) call("shadowValue", alertSingle(), "555000111", NOW, Duration.ofSeconds(20)));
        assertThat(after.get("shadow").asBoolean()).isTrue();
        assertThat(after.get("handed_off_at").asString()).isEqualTo("2026-12-17T10:00:00.000000+00:00");
        assertThat(after.get("deadline").asString()).isEqualTo("2026-12-17T10:00:20.000000+00:00");
        assertThat(after.get("posts").size()).isEqualTo(before.get("posts").size());
        for (int i = 0; i < after.get("posts").size(); i++) {
            JsonNode post = after.get("posts").get(i);
            assertThat(post.get("channel_id").asString()).isEqualTo("555000111");
            assertThat(post.get("already_posted_message_id").isNull()).isTrue();
            assertThat(post.get("nonce")).isEqualTo(before.get("posts").get(i).get("nonce"));
            assertThat(post.get("embeds")).isEqualTo(before.get("posts").get(i).get("embeds"));
        }
        for (String field : List.of("event_id", "plan_id", "kind", "phase", "lease_token", "queued_at", "schema_version")) {
            assertThat(after.get(field)).as(field).isEqualTo(before.get(field));
        }
    }

    @Test
    void aValueThatIsNotAnEnvelopeIsRefused() {
        assertThatThrownBy(() -> call("shadowValue", "{nope".getBytes(UTF_8), "1", NOW, Duration.ofSeconds(20)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("not an envelope");
        assertThatThrownBy(() -> call("shadowValue", "[]".getBytes(UTF_8), "1", NOW, Duration.ofSeconds(20)))
                .isInstanceOf(IllegalArgumentException.class).hasMessage("not an envelope");
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', nullValues = "null", value = {
            "null      | s    | ALERT_SHADOW_CHANNEL_ID is empty",
            "'  '      | s    | ALERT_SHADOW_CHANNEL_ID is empty",
            "abc       | s    | ALERT_SHADOW_CHANNEL_ID is not a channel id",
            "555000111 | null | ALERT_SIGNING_SECRET is empty"})
    void replayShadowIsRefusedBeforeAnyBrokerIsContacted(String channel, String secret, String reason) {
        var env = new java.util.HashMap<String, String>(Map.of("KAFKA_BOOTSTRAP", "127.0.0.1:1"));
        if (channel != null) env.put("ALERT_SHADOW_CHANNEL_ID", channel);
        if (secret != null) env.put("ALERT_SIGNING_SECRET", secret);
        Run run = assertTimeoutPreemptively(Duration.ofSeconds(5), () -> cli(env, "replay-shadow", "0"));
        assertThat(run.exit()).isEqualTo(2);
        assertThat(run.err()).contains("replay-shadow refused: " + reason);
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {"''", "nope", "show", "show|x", "export", "replay-shadow"})
    void badArgumentsPrintTheUsageAndExit64(String first, String second) throws Exception {
        String[] args = first.isEmpty() ? new String[0] : second == null ? new String[] {first} : new String[] {first, second};
        Run run = cli(Map.of(), args);
        assertThat(run.exit()).isEqualTo(64);
        assertThat(run.err()).contains("usage: ReplayDlq.java list | show <offset> | export <offset> | replay-shadow <offset>");
    }

    @Test
    void theToolStaysOneCompactSourceFileOutsideTheProductionJar() throws Exception {
        String src = Files.readString(TOOL);
        assertThat(src).contains("import module java.base;", "import module java.net.http;",
                "StableValue.", "Gatherers.windowFixed(", "KDF.getInstance(\"HKDF-SHA256\")");
        assertThat(src).containsPattern("(?m)^void main\\(String\\[\\] args\\)");
        assertThat(src).doesNotContainPattern("(?m)^\\s*(public\\s+|final\\s+)*class\\s+ReplayDlq\\b");
        assertThat(src).doesNotContain("--secret");
        assertThat(Files.readString(SVC.resolve("app/pom.xml"))).doesNotContain("tools/ReplayDlq");
    }
}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl tools-test -Dtest=ReplayDlqTest`
Expected: FAIL. Every test errors with `ClassNotFoundException: ReplayDlq`, except the last, which fails with `NoSuchFileException` on `tools/ReplayDlq.java`.

- [ ] **Step 3: Write `tools/ReplayDlq.java`**

Write the compact source file with the members of Produces and the behaviour of the Decisions (`list`, `replay-shadow`, signing, usage). Each `///` comment says what a subcommand does. The file header comment gives the `docker compose exec` command line and says the tool is read-only except `replay-shadow`, which never posts to a live channel.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl tools-test -Dtest=ReplayDlqTest`
Expected: PASS, `Tests run: 18, Failures: 0, Errors: 0` (eight plain tests, four refusal cases and six usage cases).

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify`
Expected: `BUILD SUCCESS` for both modules; PMD checks `app` only.

- [ ] **Step 5: Prove it runs inside the image beside the service**

Run: `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local . && SMOKE_SKIP_BURST=1 SMOKE_IDLE_S=5 bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: no `smoke: no ReplayDlq.java yet` line (`check_cli` now runs the tool through the source launcher: exit 64, usage), then `smoke: PASS`.

- [ ] **Step 6: Commit**

```bash
git add services/alert-dispatcher/tools/ReplayDlq.java services/alert-dispatcher/tools-test/pom.xml services/alert-dispatcher/tools-test/src/test/java/ReplayDlqTest.java services/alert-dispatcher/pom.xml
git commit -m "feat(v276): ReplayDlq single-file CLI with preview-only features and its tools-test module"
```

### Task V276-37b: `ReplayDlq show` and `export` in one structured scope; `ReplayDlqShadowIT`

**Model:** sonnet — the scope's shape and every output key are pinned below, and a real broker settles the rest.

Second half of ledger row V276-37 (split at the 20 KB cap).

**Files:**
- Modify: `services/alert-dispatcher/tools/ReplayDlq.java` (`show`, `export`, `verify`, the HTTP client)
- Modify: `services/alert-dispatcher/tools-test/src/test/java/ReplayDlqTest.java` (four tests)
- Create: `services/alert-dispatcher/tools-test/src/test/java/ReplayDlqShadowIT.java`

**Interfaces:**
- Consumes: V276-37's `ReplayDlq` members, `ReplayDlqTest.call`, `cli`, `Run`, `dead`, `signedFixture`, `alertSingle`, `JSON`, `CONTRACTS`, `TOOL`, `CLASS`; V276-34's `GET /plans/{id}/state` (200 body, 404); V276-21's `contracts/fixtures/delivery-result/rejected.json`.
- Produces (ledger, final): `show <offset>` and `export <offset>` (exit 0, or 3 with `no record at offset <n>`); members `boolean verify(byte[] value, String signatureHex, String secret)` and `ObjectNode exportDoc(ConsumerRecord<String, byte[]> r, String signature, JsonNode result, String planState)`.

**Decisions this task pins (spec § Java side `tools/ReplayDlq.java`; feature map rows 502 and 505):**
- **`show` and `export`** first fetch the DLQ record at the offset (exit 3, with `no record at offset <n>` on stderr, when it is absent). Then they run three subtasks in one structured scope (JEP 505, preview), which fails together:

```java
try (var scope = StructuredTaskScope.open(StructuredTaskScope.Joiner.<Object>awaitAllSuccessfulOrThrow(),
        cf -> cf.withTimeout(Duration.ofSeconds(20)))) {
    var signature = scope.fork(() -> signatureStatus(record));
    var result = scope.fork(() -> resultFor(eventId(record.value())));
    var state = scope.fork(() -> planState(record));
    scope.join();
    // build the show text or exportDoc(record, signature.get(), result.get(), state.get())
}
```

  - `signatureStatus` returns one of `missing` (no `x-sig` header), `valid (current)`, `valid (previous)`, `invalid` or `unchecked (no secret)`. It checks the current secret first, then `ALERT_SIGNING_SECRET_PREVIOUS`.
  - `resultFor` returns the last `delivery-results.v1` record whose key equals the event id, as a `JsonNode`, reading all three partitions to their end offsets through the same stable consumer. It returns null when there is no such record or no event id. Only this subtask touches the consumer while the scope is open; the DLQ fetch before it ran on the main thread.
  - `planState` returns `n/a (status row)` when the value's `plan_id` is null or missing. Otherwise it sends `GET ${DISPATCHER_URL}/plans/<record key>/state` with a 5 s request timeout and returns the body on 200, `not found` on 404, and `unavailable (<status or exception simple name>)` otherwise. An I/O failure is an answer here, never a scope failure.
  - The HTTP client is a stable value (JEP 502): `final Supplier<HttpClient> http = StableValue.supplier(() -> HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build())`, so `list` and `replay-shadow` never build it.
- **`show`** prints one labelled line each: `offset`, `key`, `exception` (class and message), `event_id`, `signature`, `result` (`<kind>` plus `reason=`/`error=` when present, or `none`) and `plan state`. **`export`** prints `exportDoc(...)` as indented JSON, with keys `topic`, `partition`, `offset`, `timestamp` (ISO), `key`, `headers` (name to UTF-8 string; `x-sig` is included, because it is a signature and not a secret), `value` (the parsed JSON, or JSON null when the value does not parse), `value_b64` (present only when the value does not parse), `signature`, `result` and `plan_state`.
- **`verify`** uses `MessageDigest.isEqual` on the ASCII bytes, never lower-cases the header, and is false for a null or empty one.
- A `StructuredTaskScope.FailedException` or `TimeoutException` prints `show failed: <cause simple name>: <message>` and exits 1. That is the only exit 1.

- [ ] **Step 1: Write the failing tests**

Add inside `ReplayDlqTest` (new import `tools.jackson.databind.JsonNode` is already there):

```java
    @Test
    void thePythonVectorsHold() throws Exception {
        byte[] value = "{\"a\":1}".getBytes(UTF_8);
        assertThat(HexFormat.of().formatHex((byte[]) call("topicKey", "test-secret")))
                .isEqualTo("657e90cb2c59fe83af7e3ae351e0784f6099e832ac8c8487be5f92771390e6e0");
        assertThat(call("sign", value, "test-secret"))
                .isEqualTo("e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390");
        assertThat(call("sign", value, "old-secret"))
                .isEqualTo("b71a26f0e391d825f7c3c37fff5cdf87b9f6ca23ff23d8c82a38d413d66a1fb8");
    }

    @Test
    void verifyRejectsUpperCaseTamperedAndMissing() throws Exception {
        byte[] value = "{\"a\":1}".getBytes(UTF_8);
        String sig = "e0bcb81953c2c87c0a61baf31157adce895584319c43ace11f061e1842c3a390";
        assertThat(call("verify", value, sig, "test-secret")).isEqualTo(true);
        assertThat(call("verify", value, sig.toUpperCase(), "test-secret")).isEqualTo(false);
        assertThat(call("verify", "{\"a\":2}".getBytes(UTF_8), sig, "test-secret")).isEqualTo(false);
        assertThat(call("verify", value, null, "test-secret")).isEqualTo(false);
        assertThat(call("verify", value, "", "test-secret")).isEqualTo(false);
    }

    @Test
    void exportCarriesHeadersAndTheParsedValueOrItsBytes() throws Exception {
        JsonNode doc = (JsonNode) call("exportDoc", dead(3, alertSingle(), CLASS, "boom"), "invalid", null, "not found");
        assertThat(doc.get("offset").asLong()).isEqualTo(3);
        assertThat(doc.get("headers").get("x-exception-class").asString()).isEqualTo(CLASS);
        assertThat(doc.get("value").get("event_id").asString()).isEqualTo(JSON.readTree(alertSingle()).get("event_id").asString());
        assertThat(doc.has("value_b64")).isFalse();
        assertThat(doc.get("signature").asString()).isEqualTo("invalid");
        assertThat(doc.get("result").isNull()).isTrue();
        assertThat(doc.get("plan_state").asString()).isEqualTo("not found");

        JsonNode raw = (JsonNode) call("exportDoc", dead(4, "{nope".getBytes(UTF_8), null, null), "missing", null, "n/a (status row)");
        assertThat(raw.get("value").isNull()).isTrue();
        assertThat(raw.get("value_b64").asString()).isEqualTo(Base64.getEncoder().encodeToString("{nope".getBytes(UTF_8)));
    }

    @Test
    void showUsesOneStructuredScopeAndALazyHttpClient() throws Exception {
        String src = Files.readString(TOOL);
        assertThat(src).contains("StructuredTaskScope.open(", "awaitAllSuccessfulOrThrow()", "StableValue.supplier(");
    }
```

`services/alert-dispatcher/tools-test/src/test/java/ReplayDlqShadowIT.java`:

```java
import static java.nio.charset.StandardCharsets.UTF_8;
import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.Base64;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.apache.kafka.clients.admin.Admin;
import org.apache.kafka.clients.admin.NewTopic;
import org.apache.kafka.clients.consumer.ConsumerRecord;
import org.apache.kafka.clients.consumer.KafkaConsumer;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.apache.kafka.common.TopicPartition;
import org.apache.kafka.common.serialization.ByteArrayDeserializer;
import org.apache.kafka.common.serialization.ByteArraySerializer;
import org.apache.kafka.common.serialization.StringDeserializer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.MethodOrderer.OrderAnnotation;
import org.junit.jupiter.api.Order;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestMethodOrder;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.kafka.KafkaContainer;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;

/// v276 V276-37b: ReplayDlq against a real broker. The read-only modes join the DLQ record to its
/// result; replay-shadow republishes it, signed, to the shadow channel only, and refuses without one.
@Testcontainers
@TestMethodOrder(OrderAnnotation.class)
class ReplayDlqShadowIT {

    @Container
    static final KafkaContainer KAFKA = new KafkaContainer("apache/kafka:4.1.1");
    static final String SHADOW = "555000111";
    static JsonNode signed;
    static byte[] value;
    static String key;
    static String eventId;

    @BeforeAll
    static void seed() throws Exception {
        signed = ReplayDlqTest.signedFixture();
        value = Base64.getDecoder().decode(signed.get("value_b64").asString());
        JsonNode doc = ReplayDlqTest.JSON.readTree(value);
        eventId = doc.get("event_id").asString();
        key = doc.get("plan_id").isNull() ? doc.get("kind").asString() : doc.get("plan_id").asString();
        Map<String, String> big = Map.of("max.message.bytes", "2097152");
        try (Admin admin = Admin.create(Map.of("bootstrap.servers", KAFKA.getBootstrapServers()))) {
            admin.createTopics(List.of(new NewTopic("alerts.v1", 3, (short) 1).configs(big),
                    new NewTopic("alerts.v1.dlq", 1, (short) 1).configs(big),
                    new NewTopic("delivery-results.v1", 3, (short) 1))).all().get();
        }
        ObjectNode rejected = (ObjectNode) ReplayDlqTest.JSON.readTree(Files.readAllBytes(
                ReplayDlqTest.CONTRACTS.resolve("fixtures/delivery-result/rejected.json")));
        rejected.put("event_id", eventId);
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers());
        try (var producer = new KafkaProducer<>(config, new StringSerializer(), new ByteArraySerializer())) {
            var dead = new ProducerRecord<>("alerts.v1.dlq", key, value);
            dead.headers().add("x-sig", signed.get("x-sig").asString().getBytes(UTF_8));
            dead.headers().add("x-exception-class", "capital.bomeo.dispatcher.kafka.AlertListener$RejectedByDiscordException".getBytes(UTF_8));
            dead.headers().add("x-exception-message", "discord_400".getBytes(UTF_8));
            producer.send(dead).get();
            producer.send(new ProducerRecord<>("delivery-results.v1", eventId,
                    ReplayDlqTest.JSON.writeValueAsBytes(rejected))).get();
        }
    }

    static Map<String, String> env(String channel) {
        var env = new HashMap<String, String>(Map.of("KAFKA_BOOTSTRAP", KAFKA.getBootstrapServers(),
                "ALERT_SIGNING_SECRET", signed.get("secret").asString(), "DISPATCHER_URL", "http://127.0.0.1:1"));
        if (channel != null) {
            env.put("ALERT_SHADOW_CHANNEL_ID", channel);
        }
        return env;
    }

    static List<ConsumerRecord<String, byte[]>> alertsV1() {
        Map<String, Object> config = Map.of("bootstrap.servers", KAFKA.getBootstrapServers(),
                "isolation.level", "read_committed", "enable.auto.commit", "false");
        List<ConsumerRecord<String, byte[]>> found = new ArrayList<>();
        try (var consumer = new KafkaConsumer<>(config, new StringDeserializer(), new ByteArrayDeserializer())) {
            List<TopicPartition> parts = List.of(new TopicPartition("alerts.v1", 0),
                    new TopicPartition("alerts.v1", 1), new TopicPartition("alerts.v1", 2));
            consumer.assign(parts);
            consumer.seekToBeginning(parts);
            Map<TopicPartition, Long> end = consumer.endOffsets(parts);
            long until = System.nanoTime() + Duration.ofSeconds(10).toNanos();
            while (parts.stream().anyMatch(p -> consumer.position(p) < end.get(p)) && System.nanoTime() < until) {
                consumer.poll(Duration.ofMillis(200)).forEach(found::add);
            }
        }
        return found;
    }

    static String hmacHex(String keyHex, byte[] bytes) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(HexFormat.of().parseHex(keyHex), "HmacSHA256"));
        return HexFormat.of().formatHex(mac.doFinal(bytes));
    }

    @Test
    @Order(1)
    void listShowsTheDeadLetter() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "list");
        assertThat(run.exit()).isZero();
        assertThat(run.out()).contains("# offsets 0..0")
                .contains("0\t").contains("\t" + key + "\t" + eventId + "\t")
                .contains("AlertListener$RejectedByDiscordException\tdiscord_400");
    }

    @Test
    @Order(2)
    void exportJoinsTheResultAndReportsAnUnreachableDispatcher() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "export", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        JsonNode doc = ReplayDlqTest.JSON.readTree(run.out());
        assertThat(doc.get("offset").asLong()).isZero();
        assertThat(doc.get("value").get("event_id").asString()).isEqualTo(eventId);
        assertThat(doc.get("signature").asString()).isEqualTo("valid (current)");
        assertThat(doc.get("result").get("kind").asString()).isEqualTo("rejected");
        assertThat(doc.get("plan_state").asString()).matches("unavailable \\(.+\\)|n/a \\(status row\\)");
    }

    @Test
    @Order(3)
    void showPrintsTheLabelledLines() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(null), "show", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        assertThat(run.out()).contains("event_id", eventId, "signature", "valid (current)", "rejected", "plan state");
    }

    @Test
    @Order(4)
    void anUnknownOffsetExits3() throws Exception {
        assertThat(ReplayDlqTest.cli(env(null), "show", "99")).satisfies(run -> {
            assertThat(run.exit()).isEqualTo(3);
            assertThat(run.err()).contains("no record at offset 99");
        });
        assertThat(ReplayDlqTest.cli(env(SHADOW), "replay-shadow", "99").exit()).isEqualTo(3);
    }

    @Test
    @Order(5)
    void aRefusedReplayPublishesNothing() throws Exception {
        assertThat(ReplayDlqTest.cli(env(null), "replay-shadow", "0").exit()).isEqualTo(2);
        assertThat(alertsV1()).isEmpty();
    }

    @Test
    @Order(6)
    void replayShadowRepublishesSignedToTheShadowChannelOnly() throws Exception {
        ReplayDlqTest.Run run = ReplayDlqTest.cli(env(SHADOW), "replay-shadow", "0");
        assertThat(run.exit()).as(run.err()).isZero();
        assertThat(run.out()).contains("replayed offset=0 event_id=" + eventId + " as shadow to channel " + SHADOW);

        List<ConsumerRecord<String, byte[]>> records = alertsV1();
        assertThat(records).hasSize(1);
        ConsumerRecord<String, byte[]> replayed = records.getFirst();
        assertThat(replayed.key()).isEqualTo(key);
        assertThat(new String(replayed.headers().lastHeader("x-sig").value(), UTF_8))
                .isEqualTo(hmacHex(signed.get("key_hex").asString(), replayed.value()));

        JsonNode doc = ReplayDlqTest.JSON.readTree(replayed.value());
        assertThat(doc.get("shadow").asBoolean()).isTrue();
        assertThat(doc.get("event_id").asString()).isEqualTo(eventId);
        for (JsonNode post : doc.get("posts")) {
            assertThat(post.get("channel_id").asString()).isEqualTo(SHADOW);
            assertThat(post.get("already_posted_message_id").isNull()).isTrue();
        }
        OffsetDateTime handedOff = OffsetDateTime.parse(doc.get("handed_off_at").asString());
        OffsetDateTime deadline = OffsetDateTime.parse(doc.get("deadline").asString());
        assertThat(Duration.between(handedOff, deadline)).isEqualTo(Duration.ofSeconds(20));
        assertThat(Duration.between(handedOff.toInstant(), Instant.now()).abs()).isLessThan(Duration.ofSeconds(30));
    }
}
```

- [ ] **Step 2: Run them to verify they fail**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl tools-test -Dtest=ReplayDlqTest`
Expected: FAIL. `verifyRejectsUpperCaseTamperedAndMissing` and `exportCarriesHeadersAndTheParsedValueOrItsBytes` fail with `NoSuchMethodException`, and `showUsesOneStructuredScopeAndALazyHttpClient` fails on the missing `StructuredTaskScope.open(` text. `thePythonVectorsHold` passes already, because V276-37's `sign` is pinned by the shared fixture.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl tools-test -Dit.test=ReplayDlqShadowIT -Dtest=none -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL. `exportJoins…`, `showPrints…` and the `show` half of `anUnknownOffsetExits3` get exit 64 (the usage), while `list` and both `replay-shadow` tests already pass.

- [ ] **Step 3: Implement `show`, `export`, `verify` and the HTTP client in `tools/ReplayDlq.java`**

Follow the Decisions. `run` gains the two subcommands (an offset that does not parse is still the usage, exit 64). Keep each method below cyclomatic complexity 15: one helper per subtask, and one for each of the show text and the export document.

- [ ] **Step 4: Run them to verify they pass**

Run: `bash services/alert-dispatcher/mvn-docker.sh -q test -pl tools-test -Dtest=ReplayDlqTest`
Expected: PASS, `Tests run: 22, Failures: 0, Errors: 0`.

Run: `bash services/alert-dispatcher/mvn-docker.sh -q verify -pl tools-test -Dit.test=ReplayDlqShadowIT -Dtest=none -Dsurefire.failIfNoSpecifiedTests=false`
Expected: `Tests run: 6, Failures: 0, Errors: 0` for `ReplayDlqShadowIT`.

Run: `docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local . && SMOKE_SKIP_BURST=1 SMOKE_IDLE_S=5 bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local`
Expected: `smoke: PASS`: the image still compiles the grown tool through the source launcher.

- [ ] **Step 5: Commit**

```bash
git add services/alert-dispatcher/tools/ReplayDlq.java services/alert-dispatcher/tools-test/src/test/java/ReplayDlqTest.java services/alert-dispatcher/tools-test/src/test/java/ReplayDlqShadowIT.java
git commit -m "feat(v276): ReplayDlq show and export join the DLQ record, its result and the plan state in one scope"
```

