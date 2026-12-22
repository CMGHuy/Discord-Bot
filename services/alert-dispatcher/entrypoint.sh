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
readonly HEAP_FLAGS=(-XX:+UseSerialGC -Xmx96m -XX:MaxMetaspaceSize=96m -Xss512k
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
  # The status line too: with show-details, a DOWN body still carries UP components.
  [[ "$body" == "HTTP/1."?" 200"* && "$body" == *'"status":"UP"'* ]]
}

case "${1:-run}" in
  run)
    mkdir -p "$(dirname "$JFR_FILE")"
    exec java "${HEAP_FLAGS[@]}" -XX:AOTCache="$AOT" -Xlog:aot \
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
