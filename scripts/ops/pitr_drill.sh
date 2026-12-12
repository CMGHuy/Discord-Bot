#!/usr/bin/env bash
# PITR drill (v116 Phase 0): prove a restore lands on an exact second.
#
# Writes one mark before and one after a target second into a throwaway
# `pitr_drill` schema in production (outside schema.py; nothing reads it),
# restores that second into the scratch project deploy/db/docker-compose.drill.yml,
# and checks: the "before" mark is there, the "after" mark is not, and a known
# trade record and the whole signal_state table hash to what production held at
# the target. Appends to logs/pitr_drill.log; one VERDICT line per run.
# Runs ON the VM as root; re-runnable (V116-33 repeats it within 7 days of Phase 4).
#
# v265: runs monthly from cron (install_pitr_crons.sh, under the restic lock).
# drill_main is the left side of `| tee`, a subshell, so its EXIT trap lives
# inside it: on every path `cleanup` tears the scratch project down, prints
# the one VERDICT line (FAIL names the step), writes
# backups/status/pitr_drill.json and posts the verdict to OPS_ALERT_WEBHOOK_URL.
# Under 900 MB MemAvailable it skips before touching production (SKIP,
# status skipped-memory, rc 0). PASS 0, SKIP 0, FAIL 1; a failed status
# write or notice is a warning and never changes that.
# Test seams: DRILL_ROOT (default /opt/swing-bot), DRILL_MEMINFO (/proc/meminfo).
set -euo pipefail
DRILL_ROOT="${DRILL_ROOT:-/opt/swing-bot}"
DRILL_MEMINFO="${DRILL_MEMINFO:-/proc/meminfo}"
MIN_MEM_MB=900
cd "$DRILL_ROOT"
LOG=logs/pitr_drill.log
DRILL="docker compose -p swingbot-drill -f deploy/db/docker-compose.drill.yml"
TRADE_SQL="SELECT coalesce(md5(doc::text || status), 'none') FROM trades ORDER BY trade_id LIMIT 1"
STATE_SQL="SELECT md5(coalesce(string_agg(key || doc::text, ',' ORDER BY key), '')) FROM signal_state"
STEP=start
TARGET=none
VERDICT_DONE=0
FAILED_CHECKS=""
SKIP_MB=""
AVAIL_MB=0

psql_prod() { docker compose exec -T db psql -U swingbot -d swingbot -tA -v ON_ERROR_STOP=1 -c "$1" </dev/null; }
psql_drill() { $DRILL exec -T db psql -U swingbot -d swingbot -tA -v ON_ERROR_STOP=1 -c "$1" </dev/null; }

env_value() {   # KEY -> its value in .env, or nothing (grepped, never sourced)
  { grep "^$1=" .env 2>/dev/null || true; } | tail -n 1 | cut -d= -f2- | tr -d '\r'
}

notify() {      # text -> one ops webhook post, best-effort; never prints the URL
  local url
  url="$(env_value OPS_ALERT_WEBHOOK_URL)"
  if [ -z "$url" ]; then
    echo "pitr_drill: no ops notice (OPS_ALERT_WEBHOOK_URL unset)" >&2
    return 0
  fi
  curl -fsS -m 15 -o /dev/null -H 'Content-Type: application/json' \
    -d "{\"content\":\"$1\"}" "$url" >/dev/null 2>&1 \
    || echo "pitr_drill: WARNING ops notice not delivered" >&2
  return 0
}

mem_ok() {      # -> 0 when MemAvailable >= MIN_MEM_MB; sets AVAIL_MB (unreadable counts as 0)
  local kb
  kb="$(awk '/^MemAvailable:/ {print $2}' "$DRILL_MEMINFO" 2>/dev/null | head -n 1)" || kb=""
  case "$kb" in ''|*[!0-9]*) kb=0 ;; esac
  AVAIL_MB=$((kb / 1024))
  [ "$AVAIL_MB" -ge "$MIN_MEM_MB" ]
}

fail_at() {     # step -> end the run as FAIL step=<step> (cleanup prints and records it)
  STEP="$1"
  exit 1
}

check() {       # name command... -> records name in FAILED_CHECKS when the command fails
  local name="$1"
  shift
  "$@" || FAILED_CHECKS="${FAILED_CHECKS:+$FAILED_CHECKS }$name"
}

drill_main() {
  exec 2>&1
  exec 3>&1      # the run's real stdout, for cleanup: a trap can fire inside a `>/dev/null` call
  trap cleanup EXIT
  trap 'fail_at signal' INT TERM HUP
  echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) PITR drill ==="
  STEP=memory
  if ! mem_ok; then
    SKIP_MB="$AVAIL_MB"
    echo "pitr_drill: MemAvailable is $AVAIL_MB MB, the drill needs $MIN_MEM_MB MB; skipping"
    exit 0
  fi
  STEP=image
  SWING_BOT_DB_IMAGE="$(python3 scripts/ops/env_set.py --get SWING_BOT_DB_IMAGE)"
  [ -n "$SWING_BOT_DB_IMAGE" ] || fail_at image
  export SWING_BOT_DB_IMAGE
  echo "db image $SWING_BOT_DB_IMAGE, MemAvailable $AVAIL_MB MB"
  STEP=marks
  psql_prod "CREATE SCHEMA IF NOT EXISTS pitr_drill"
  psql_prod "CREATE TABLE IF NOT EXISTS pitr_drill.marks (id bigserial PRIMARY KEY, note text NOT NULL, at timestamptz NOT NULL DEFAULT clock_timestamp())"
  RUN="drill-$(date -u +%Y%m%dT%H%M%SZ)"
  psql_prod "INSERT INTO pitr_drill.marks (note) VALUES ('${RUN}-before')"
  sleep 2
  STEP=target
  TARGET="$(psql_prod "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI:SS') || '+00'")"
  # The scratch compose file requires DRILL_TARGET whenever it is parsed (run, up, exec, down).
  export DRILL_TARGET="$TARGET"
  TRADE_AT="$(psql_prod "$TRADE_SQL")"
  STATE_AT="$(psql_prod "$STATE_SQL")"
  sleep 2
  STEP=archive
  psql_prod "INSERT INTO pitr_drill.marks (note) VALUES ('${RUN}-after')"
  psql_prod "SELECT pg_switch_wal()" >/dev/null
  for _ in $(seq 1 60); do
    [ "$(psql_prod "SELECT last_archived_time > now() - interval '2 minutes' FROM pg_stat_archiver")" = "t" ] && break
    sleep 5
  done
  echo "target=$TARGET trade_md5=$TRADE_AT state_md5=$STATE_AT"
  STEP=restore
  $DRILL --profile restore down -v --remove-orphans >/dev/null 2>&1 || true
  $DRILL --profile restore run --rm --entrypoint sh restore \
    -c 'mkdir -p /var/lib/postgresql/18/docker && chmod 700 /var/lib/postgresql/18/docker'
  $DRILL --profile restore run --rm restore
  STEP=startup
  $DRILL up -d --wait db
  for _ in $(seq 1 60); do
    [ "$(psql_drill "SELECT NOT pg_is_in_recovery()")" = "t" ] && break
    sleep 5
  done
  STEP=checks
  BEFORE="$(psql_drill "SELECT count(*) FROM pitr_drill.marks WHERE note = '${RUN}-before'")"
  AFTER="$(psql_drill "SELECT count(*) FROM pitr_drill.marks WHERE note = '${RUN}-after'")"
  TRADE_R="$(psql_drill "$TRADE_SQL")"
  STATE_R="$(psql_drill "$STATE_SQL")"
  echo "restored: before_mark=$BEFORE after_mark=$AFTER trade_md5=$TRADE_R state_md5=$STATE_R"
  check before-mark [ "$BEFORE" = "1" ]
  check after-mark [ "$AFTER" = "0" ]
  check trade-hash [ "$TRADE_R" = "$TRADE_AT" ]
  check state-hash [ "$STATE_R" = "$STATE_AT" ]
  STEP=prune
  psql_prod "DELETE FROM pitr_drill.marks WHERE at < now() - interval '30 days'" >/dev/null
  [ -z "$FAILED_CHECKS" ] || fail_at checks
}

# Defined after drill_main on purpose: the first `$DRILL --profile restore down`
# in this file must follow `export DRILL_TARGET` (pinned by a test).
teardown() {    # -> 0 when the scratch project is down; the compose file needs both vars to parse
  export DRILL_TARGET="${DRILL_TARGET:-none}" SWING_BOT_DB_IMAGE="${SWING_BOT_DB_IMAGE:-none}"
  $DRILL --profile restore down -v --remove-orphans >/dev/null 2>&1
}

verdict_line() {  # words... -> the run's one VERDICT line (a second call prints nothing)
  [ "$VERDICT_DONE" = 0 ] || return 0
  VERDICT_DONE=1
  echo "VERDICT $(date -u +%F) target=$TARGET $*"
}

finish() {      # outcome detail notice -> status file and ops notice, both best-effort
  bash scripts/ops/write_status.sh pitr_drill "$1" "$2" \
    || echo "pitr_drill: WARNING status write failed" >&2
  notify "$3"
}

cleanup() {
  rc=$?
  set +e
  exec 1>&3 2>&1 # back to the run's stdout, whatever redirection the trap fired in
  trap '' PIPE   # a dead tee must not kill the verdict, status write or notice
  trap - INT TERM HUP
  torn=yes
  teardown || torn=no
  if [ -n "$SKIP_MB" ]; then
    verdict_line SKIP memory "avail_mb=$SKIP_MB"
    finish skipped-memory "SKIP memory avail_mb=$SKIP_MB" \
      "[swingbot ops] PITR drill SKIPPED: only $SKIP_MB MB available (needs $MIN_MEM_MB MB). The backup watch flags it after 35 days without a pass."
    exit 0
  fi
  if [ "$rc" = 0 ] && [ "$torn" = no ]; then
    rc=1
    STEP=teardown
  fi
  if [ "$rc" = 0 ]; then
    verdict_line PASS
    finish ok "PASS target=$TARGET" "[swingbot ops] PITR drill PASSED: target $TARGET, all checks matched."
  else
    rc=1
    checks="${FAILED_CHECKS// /,}"
    verdict_line FAIL "step=$STEP"
    note="[swingbot ops] PITR drill FAILED at step $STEP${checks:+ (failed checks: $checks)}, target $TARGET. Log: logs/pitr_drill.log."
    [ "$torn" = yes ] || note="$note Scratch teardown FAILED: run docker compose -p swingbot-drill down -v on the VM."
    finish fail "FAIL step=$STEP${checks:+ checks=$checks}" "$note"
  fi
  exit "$rc"
}

# Cron appends stdout to the log itself (install_pitr_crons.sh); tee only when it does not.
# tee ignores INT/TERM/HUP so a terminal Ctrl-C still logs the VERDICT cleanup prints.
if [ /dev/stdout -ef "$LOG" ]; then
  drill_main
else
  drill_main | (trap '' INT TERM HUP; exec tee -a "$LOG")
fi
