#!/usr/bin/env bash
# Nightly Postgres backup: one timestamped dump into data/backups/db/,
# pruning anything older than 90 days.
#
# 90 days, by age and not by count (v116): day-level restores beyond the 30-day
# point-in-time window, and a day with three manual dumps must not evict older
# nightly ones.
#
# The dump streams over stdout from the db container to the host, so no
# container mount is needed. Restore: scripts/ops/restore_db.sh.
#
# --source cron|pull (v265, default cron). Only the cron run writes
# backups/status/backup_db.json: pull_backups.sh and stable_snapshot.sh pass --source pull,
# so a daily 09:00 PC pull can never hide a dead 03:00 cron. The 03:00
# crontab line runs this with no arguments. A failed status write is a
# warning and never changes the exit code.
set -euo pipefail

usage() {
  echo "usage: backup_db.sh [--source cron|pull]" >&2
  exit 2
}

SOURCE=cron
while [ $# -gt 0 ]; do
  case "$1" in
    --source)
      if [ $# -lt 2 ]; then usage; fi
      SOURCE="$2"
      shift 2 ;;
    *) usage ;;
  esac
done
case "$SOURCE" in
  cron|pull) ;;
  *) usage ;;
esac

cd "$(dirname "$0")/../.."

JOB_STARTED="$(date +%s)"

BACKUP_DIR="data/backups/db"
STAMP="$(date -u +%Y-%m-%d_%H-%M-%S)"
OUT="${BACKUP_DIR}/swingbot_${STAMP}.sql.gz"
TMP="${OUT}.partial"
OK_DETAIL=""
FAIL_DETAIL=""

# One exit trap (a second would replace it): drop the partial dump, emit one
# backup.job event (v261), then the cron status (v265). Neither fails the backup.
on_exit() {
  local rc=$?
  local outcome=ok
  rm -f "$TMP"
  [ "$rc" -eq 0 ] || outcome=error
  python3 scripts/ops/emit_event.py backup.job --container host job=backup_db \
    "duration_s=$(( $(date +%s) - JOB_STARTED ))" "outcome=$outcome" >/dev/null 2>&1 || true
  if [ "$SOURCE" = cron ]; then
    if [ "$rc" = 0 ]; then
      bash scripts/ops/write_status.sh backup_db ok "$OK_DETAIL" \
        || echo "backup_db: WARNING status write failed" >&2
    else
      bash scripts/ops/write_status.sh backup_db fail "${FAIL_DETAIL:-exit $rc}" \
        || echo "backup_db: WARNING status write failed" >&2
    fi
  fi
  exit "$rc"
}
trap on_exit EXIT

mkdir -p "$BACKUP_DIR"

# --clean --if-exists so the dump can be replayed into a database that still
# has objects; -Fp (plain) so it is greppable and restorable with psql alone.
docker compose exec -T db \
  pg_dump -U swingbot -d swingbot --clean --if-exists -Fp \
  | gzip -9 > "$TMP"

# An empty file is the failure mode that would otherwise pass silently, and
# pruning after an empty dump is how the last good backup gets deleted.
if [ ! -s "$TMP" ]; then
  FAIL_DETAIL="dump empty"
  echo "backup_db: dump is empty, refusing to prune: $OUT" >&2
  exit 1
fi

mv "$TMP" "$OUT"
SIZE="$(du -h "$OUT" | cut -f1)"
echo "backup_db: wrote $OUT ($SIZE)"
OK_DETAIL="$(basename "$OUT") $SIZE"

find "$BACKUP_DIR" -name 'swingbot_*.sql.gz' -type f -mtime +90 -print -delete
