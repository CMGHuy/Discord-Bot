#!/usr/bin/env bash
# v276: creates the alert-dispatcher topics (spec Kafka topology). Run once by the compose
# service kafka-init after the broker is healthy; idempotent, so every `up` may run it.
# auto.create.topics.enable=false on the broker: nothing else creates these. Streams' own
# changelog and repartition topics are created by the Streams app through the admin API.
set -euo pipefail

BOOTSTRAP="${KAFKA_BOOTSTRAP:-kafka:9092}"
KAFKA_BIN="${KAFKA_BIN:-/opt/kafka/bin}"
WAIT_TRIES="${KAFKA_INIT_WAIT_TRIES:-30}"
WAIT_S="${KAFKA_INIT_WAIT_S:-2}"

# name|partitions|configs. 7 d = 604800000 ms, 30 d = 2592000000 ms. Replication factor 1:
# the durable copy of every event is notify_queue (spec Kafka broker).
# The DLQ's limit is 2.25 MiB, above alerts.v1's 2 MiB: a dead letter is the original record
# plus its failure headers, and a maximum-size record must still fit.
TOPICS=(
  "alerts.v1|3|retention.ms=604800000,max.message.bytes=2097152"
  "delivery-results.v1|3|retention.ms=604800000"
  "alerts.v1.dlq|1|retention.ms=2592000000,max.message.bytes=2359296"
  "plan-events.v1|3|retention.ms=2592000000"
  "plan-state.v1|3|cleanup.policy=compact"
  "delivery-stats.v1|1|retention.ms=604800000"
)

topics() { "$KAFKA_BIN/kafka-topics.sh" --bootstrap-server "$BOOTSTRAP" "$@"; }
configs() { "$KAFKA_BIN/kafka-configs.sh" --bootstrap-server "$BOOTSTRAP" "$@"; }

wait_for_broker() {
  local try
  for ((try = 1; try <= WAIT_TRIES; try++)); do
    if topics --list >/dev/null 2>&1; then return 0; fi
    sleep "$WAIT_S"
  done
  echo "kafka-init: broker $BOOTSTRAP never answered after $WAIT_TRIES tries" >&2
  return 1
}

create_topic() {   # <name> <partitions> <configs>
  local name="$1" partitions="$2" cfg="$3" flags=() pairs kv
  IFS=, read -ra pairs <<< "$cfg"
  for kv in "${pairs[@]}"; do flags+=(--config "$kv"); done
  topics --create --if-not-exists --topic "$name" --partitions "$partitions" \
    --replication-factor 1 "${flags[@]}"
  configs --alter --entity-type topics --entity-name "$name" --add-config "$cfg"
  echo "kafka-init: $name partitions=$partitions $cfg"
}

wait_for_broker || exit 1
for row in "${TOPICS[@]}"; do
  IFS='|' read -r name partitions cfg <<< "$row"
  create_topic "$name" "$partitions" "$cfg"
done
echo "kafka-init: ${#TOPICS[@]} topics ready on $BOOTSTRAP"
