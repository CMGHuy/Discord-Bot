#!/usr/bin/env bash
# Nightly pgBackRest backup (v116 Phase 0): full on Sundays, differential on
# other days. pgBackRest applies repo1-retention-full=30 (time-based) itself,
# keeping 30 days of point-in-time history. Then .env versions older than 30
# days are pruned (the newest of them is kept: it was live when the window
# opened). Installed by install_pitr_crons.sh; logs to logs/pitr_backup.log.
# Emits a backup.job event at exit (v261).
set -euo pipefail
cd "$(dirname "$0")/../.."
trap 'echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) pitr_backup FAILED (line $LINENO) ===" >&2' ERR

# v261: one backup.job event at exit (ok or error). Never fails the backup;
# bash keeps the script's own exit status after this trap.
JOB_STARTED="$(date +%s)"
emit_job_event() {
  local rc=$?
  local outcome=ok
  [ "$rc" -eq 0 ] || outcome=error
  python3 scripts/ops/emit_event.py backup.job --container host job=pitr_backup \
    "duration_s=$(( $(date +%s) - JOB_STARTED ))" "outcome=$outcome" >/dev/null 2>&1 || true
}
trap emit_job_event EXIT

# Weekday is UTC-based (cron fires on VM local time); off-by-a-day is benign.
TYPE=diff
if [ "$(date -u +%u)" = "7" ]; then
  TYPE=full
fi
echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) pgbackrest ${TYPE} ==="
docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --type="$TYPE" backup </dev/null
python3 -m swingbot.core.infra.env_snapshot prune backups/env 30
echo "=== done ==="
