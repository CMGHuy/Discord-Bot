#!/usr/bin/env bash
# v276 spec Rollback: drain hand-offs, then stop the dispatcher stack. Sourced from the app
# directory by scripts/ops/rollback_to.sh and scripts/ops/rollback_code.sh:
#   dispatcher_drain <drain_alert_handoffs.py path>  0 drained, 3 still handed off / no bot,
#                                                    other non-zero: a step failed
#   dispatcher_pin_python                            re-pin the two keys after a restored .env
#   dispatcher_stop                                  stop alert-dispatcher and kafka
# An image older than v276 knows neither handed_off_at nor the nonces, so no row may still
# be handed off when it starts. kafkadata is kept, never removed. DISPATCHER_DRAIN=skip skips
# the wait: a dead bot cannot drain, and the partner then reads notify_queue themselves.
# A dispatcher never enabled (no swing-alert-dispatcher container and ALERT_DELIVERY not java)
# handed nothing off, so there is no wait and no bot is needed. shadow counts as that: the
# bot still posts and only publishes a copy.
set -euo pipefail

DISPATCHER_DRAIN_TIMEOUT_S="${DISPATCHER_DRAIN_TIMEOUT_S:-60}"

_dispatcher_set_if_present() {   # <key> <value>; a key .env lacks already has this default
  local current
  current="$(python3 scripts/ops/env_set.py --get "$1")" || return
  if [ -n "$current" ]; then
    python3 scripts/ops/env_set.py "$1" "$2" >/dev/null
  fi
}

dispatcher_pin_python() {
  _dispatcher_set_if_present ALERT_DELIVERY python || return
  _dispatcher_set_if_present PLAN_EVENTS_PUBLISH off
}

_dispatcher_never_enabled() {   # a check that fails is never "never enabled"
  local delivery containers
  delivery="$(python3 scripts/ops/env_set.py --get ALERT_DELIVERY)" || return 1
  [ "${delivery,,}" != java ] || return 1
  containers="$(docker ps -a --format '{{.Names}}')" || return 1
  ! printf '%s\n' "$containers" | grep -x swing-alert-dispatcher >/dev/null
}

dispatcher_drain() {
  local rc=0 never=0
  # Read before the pin below overwrites ALERT_DELIVERY.
  if [ "${DISPATCHER_DRAIN:-}" != skip ] && _dispatcher_never_enabled; then never=1; fi
  dispatcher_pin_python || return   # callers use ||, which turns set -e off in here
  if [ "$never" = 1 ]; then
    echo "dispatcher_drain: the dispatcher was never enabled; nothing to drain" >&2
    return 0
  fi
  if [ "${DISPATCHER_DRAIN:-}" = skip ]; then
    echo "dispatcher_drain: wait skipped (DISPATCHER_DRAIN=skip)" >&2
    return 0
  fi
  if [ -z "$(docker compose ps -q --status running bot 2>/dev/null)" ]; then
    echo "dispatcher_drain: the bot is not running, so no hand-off can drain. Read notify_queue" >&2
    echo "  for undelivered rows whose payload has handed_off_at, then re-run with DISPATCHER_DRAIN=skip." >&2
    return 3
  fi
  docker compose kill -s HUP bot >/dev/null || return
  docker compose exec -T bot python - --timeout "$DISPATCHER_DRAIN_TIMEOUT_S" < "$1" || rc=$?
  return "$rc"
}

dispatcher_stop() {
  # grep without -q: under pipefail an early exit would fail the writer (SIGPIPE).
  local services
  # An unreadable config is a failure, never "no dispatcher here".
  services="$(docker compose --profile dispatcher config --services)" || return
  if printf '%s\n' "$services" | grep -x alert-dispatcher >/dev/null; then
    docker compose --profile dispatcher stop alert-dispatcher kafka
  fi
}
