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
# A listener whose thread meets an OutOfMemoryError stops for good while the process lives on and looks
# healthy, so the JVM exits instead and compose restarts the container (ExitOnOutOfMemoryError, in run).
# What keeps native memory inside the 280 MiB bar under the burst (MemoryBudgetIT), as measured there:
# - NIO otherwise keeps a direct buffer as big as the largest message for every thread: 19 MiB.
# - The JIT's arenas reached 49 MiB. One C1 and one C2 thread, at most 8 MiB a method; a method
#   that needs more stays at its lower tier.
# - JFR buffers events in 2 MiB instead of 10 on their way to the ring on disk.
# - glibc keeps freed memory per thread arena: two arenas (MALLOC_ARENA_MAX), trimmed every 5 s.
readonly NATIVE_FLAGS=(-Djdk.nio.maxCachedBufferSize=65536 -XX:CICompilerCount=2
  '-XX:CompileCommand=MemLimit,*.*,8M~stop' -XX:FlightRecorderOptions:memorysize=2m
  -XX:TrimNativeHeapInterval=5000)

if [[ -n "${JAVA_TOOL_OPTIONS:-}${JDK_JAVA_OPTIONS:-}" ]]; then
  echo "entrypoint: ignoring JAVA_TOOL_OPTIONS/JDK_JAVA_OPTIONS; JVM flags live in entrypoint.sh" >&2
fi
unset JAVA_TOOL_OPTIONS JDK_JAVA_OPTIONS

jfr_option() {
  local opt="name=dispatcher,filename=${JFR_FILE},maxsize=16m,disk=true,dumponexit=true,method-timing=${TIMED}"
  if [[ -n "${DISPATCHER_JFR_EXTRA:-}" ]]; then
    opt+=",${DISPATCHER_JFR_EXTRA}"
  fi
  # The recording lands on the host's log mount, and by default holds every environment variable in clear:
  # the Discord tokens and the signing secrets. Last, so that DISPATCHER_JFR_EXTRA cannot undo it.
  opt+=",jdk.InitialEnvironmentVariable#enabled=false"
  printf '%s' "$opt"
}

healthcheck() {
  local body
  exec 3<>/dev/tcp/127.0.0.1/8080
  printf 'GET /actuator/health HTTP/1.0\r\nHost: localhost\r\nConnection: close\r\n\r\n' >&3
  body="$(timeout 5 cat <&3)"
  # The status line too: with show-details, a DOWN body still carries UP components.
  [[ "$body" == "HTTP/1."?" 200"* && "$body" == *'"status":"UP"'* ]]
}

case "${1:-run}" in
  run)
    mkdir -p "$(dirname "$JFR_FILE")"
    MALLOC_ARENA_MAX=2 exec java "${HEAP_FLAGS[@]}" "${NATIVE_FLAGS[@]}" -XX:+ExitOnOutOfMemoryError \
      -XX:AOTCache="$AOT" -Xlog:aot \
      -XX:StartFlightRecording="$(jfr_option)" -jar "$JAR"
    ;;
  train)
    # run's StartFlightRecording adds the jdk.jfr module; a cache trained without it is rejected.
    exec java "${HEAP_FLAGS[@]}" --add-modules=jdk.jfr -XX:AOTCacheOutput="$AOT" \
      -Dspring.context.exit=onRefresh -jar "$JAR"
    ;;
  healthcheck)
    healthcheck
    ;;
  *)
    echo "usage: entrypoint.sh [run|train|healthcheck]" >&2
    exit 64
    ;;
esac
