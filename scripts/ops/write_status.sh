#!/usr/bin/env bash
# One status file per backup job (v265): <status dir>/<job>.json holds
#   {"job": ..., "finished": ..., "outcome": ..., "detail": ...}
# on one line, written atomically (temp file in the same directory, then
# mv -f), so the freshness watch in heartbeat_watch.sh never reads a
# half-written file. Logs rotate weekly (v264); these files are the one
# source of "last success".
#
# Usage: write_status.sh <job> <outcome> [detail]
#   job      backup_db | pitr_backup | restic_hourly | pitr_verify | pitr_drill | pc_pull
#   outcome  ok | fail | skipped-memory (pitr_drill only)
# Status dir: $SWINGBOT_STATUS_DIR, default <repo root>/backups/status.
# Exit 0 when written; 1 on bad arguments or a failed write (nothing is
# written). Callers guard every call with `|| echo WARNING`, so a failed
# write never changes a job's own exit code. Pure bash on purpose: no
# interpreter decides whether a backup's verdict gets recorded.
set -euo pipefail

TMP=""
die() {
  if [ -n "$TMP" ]; then rm -f "$TMP"; fi
  echo "write_status: $1" >&2
  exit 1
}

if [ $# -lt 2 ] || [ $# -gt 3 ]; then
  die "usage: write_status.sh <job> <outcome> [detail]"
fi
JOB="$1"
OUTCOME="$2"
DETAIL="${3:-}"

case "$JOB" in
  backup_db|pitr_backup|restic_hourly|pitr_verify|pitr_drill|pc_pull) ;;
  *) die "unknown job: $JOB" ;;
esac
case "$OUTCOME" in
  ok|fail) ;;
  skipped-memory)
    if [ "$JOB" != pitr_drill ]; then die "skipped-memory is for pitr_drill only"; fi ;;
  *) die "unknown outcome: $OUTCOME" ;;
esac

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DIR="${SWINGBOT_STATUS_DIR:-$ROOT/backups/status}"

# One JSON line whatever the caller passed: control characters become
# spaces, the text is cut to 200 characters, then \ and " are escaped
# (cut first, so an escape is never split). The quoted-variable form is
# deliberate: bash 5.2's patsub_replacement drops a literal doubled
# backslash in the replacement; quoted expansions behave alike on 5.1/5.2.
bs='\'
q='"'
DETAIL="${DETAIL//[[:cntrl:]]/ }"
DETAIL="${DETAIL:0:200}"
DETAIL="${DETAIL//"$bs"/"$bs$bs"}"
DETAIL="${DETAIL//"$q"/"$bs$q"}"

FINISHED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
mkdir -p "$DIR" 2>/dev/null || die "cannot create $DIR"
TMP="$(mktemp "$DIR/.$JOB.json.XXXXXX" 2>/dev/null)" || die "cannot create a temp file in $DIR"
printf '{"job": "%s", "finished": "%s", "outcome": "%s", "detail": "%s"}\n' \
  "$JOB" "$FINISHED" "$OUTCOME" "$DETAIL" > "$TMP" || die "cannot write $TMP"
# mktemp creates 0600; the watch (host cron) and the pull's mark (ssh user)
# may run as different users.
chmod 644 "$TMP" || die "cannot chmod $TMP"
mv -f "$TMP" "$DIR/$JOB.json" || die "cannot rename into $DIR/$JOB.json"
TMP=""
