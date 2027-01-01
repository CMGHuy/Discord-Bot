#!/usr/bin/env bash
# v276: alert-dispatcher image smoke test. Usage: bash services/alert-dispatcher/smoke-test.sh <image>
# Starts a throwaway single-node broker and the image on a private network, then checks the
# evidence the JVM itself emits: the AOT cache loaded (-Xlog:aot), the footprint flags in
# jcmd VM.flags, jdk.MethodTiming events and no secret in the JFR ring, idle RSS within 280 MiB, and tools/ReplayDlq.java
# answering with its usage from a container of its own. Then MemoryBudgetIT runs
# the burst against the same image. Prints one FAIL line per miss and exits 1. SMOKE_IDLE_S
# (default 60) sets the idle wait, SMOKE_SKIP_BURST=1 skips the burst, MVN overrides mvn-docker.sh.
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash would rewrite /proc/... and /app/... arguments
# No `grep -q` at the end of a pipe: under pipefail its early exit fails the writer (SIGPIPE).

image="${1:?usage: smoke-test.sh <image>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# The spec's memory bar, idle and under the burst (MemoryBudgetIT pins the same number).
readonly RSS_LIMIT_KB=$((280 * 1024))
readonly KAFKA_IMAGE=apache/kafka:4.1.1
readonly FLAGS=(-XX:+UseSerialGC -XX:MaxHeapSize=75497472 -XX:MaxMetaspaceSize=100663296
  -XX:ThreadStackSize=512 -XX:ReservedCodeCacheSize=33554432 -XX:+UseCompactObjectHeaders
  -XX:CICompilerCount=2 -XX:TrimNativeHeapInterval=5000 -XX:+ExitOnOutOfMemoryError)
# On the command line only: jcmd VM.flags does not show these.
readonly ARGS=(-XX:AOTCache=/app/app.aot -Djdk.nio.maxCachedBufferSize=65536
  '-XX:CompileCommand=MemLimit,*.*,8M~stop' -XX:FlightRecorderOptions:memorysize=2m)
# Fakes, which check_jfr looks for in the recording.
readonly FAKE_SECRET=smoke-signing-secret-7f3a FAKE_TOKEN=smoke-discord-token-9c1e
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
      topic alerts.v1.dlq 1 --config max.message.bytes=2359296   # as scripts/ops/kafka_init_topics.sh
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
    -e KAFKA_BOOTSTRAP=kafka:9092 -e ALERT_SIGNING_SECRET="$FAKE_SECRET" \
    -e DISCORD_TOKEN="$FAKE_TOKEN" -e DISPATCHER_DISCORD_BASEURL=http://127.0.0.1:9 \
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
  for arg in "${ARGS[@]}"; do
    grep -qF -- "$arg" <<<"$cmdline" || fail "$arg missing from the command line"
  done
  docker exec "$app" grep -qz '^MALLOC_ARENA_MAX=2$' /proc/1/environ || fail "MALLOC_ARENA_MAX=2 not set for the JVM"
}

# The ring is on the host's log mount, and JFR's default settings record the whole environment in clear.
# Names the leaked variable, never its value.
check_jfr_secrets() {  # check_jfr_secrets <jfr summary>
  local name count
  for name in FAKE_SECRET FAKE_TOKEN; do
    if docker exec "$app" grep -qaF -- "${!name}" /tmp/smoke.jfr; then
      fail "the JFR dump holds $name"
    fi
  done
  count="$(awk '$1 == "jdk.InitialEnvironmentVariable" {print $2}' <<<"$1")"
  [[ "$count" == 0 ]] || fail "the JFR dump holds ${count:-unknown} environment variables"
}

check_jfr() {
  local summary count
  docker exec "$app" jcmd 1 JFR.check | grep -E 'name=dispatcher.*maxsize=16(\.0)? ?MB' >/dev/null \
    || fail "JFR recording 'dispatcher' with maxsize 16 MB not running"
  docker exec "$app" jcmd 1 JFR.dump name=dispatcher filename=/tmp/smoke.jfr >/dev/null
  summary="$(docker exec "$app" jfr summary /tmp/smoke.jfr)"
  count="$(awk '$1 == "jdk.MethodTiming" {print $2}' <<<"$summary")"
  ((${count:-0} > 0)) || fail "no jdk.MethodTiming events in the JFR dump"
  check_jfr_secrets "$summary"
}

# The tool runs in its own short-lived container: the service's 320m cap has no room for a second
# JVM, so `docker exec` beside it is OOM-killed. Without arguments it needs no broker.
check_cli() {
  local out rc=0
  out="$(docker run --rm --network none --memory 320m --memory-swap 320m --entrypoint java "$image" \
    -Xmx48m -XX:-FlightRecorder --enable-preview --source 25 -cp '/app/lib/*' tools/ReplayDlq.java 2>&1)" || rc=$?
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
