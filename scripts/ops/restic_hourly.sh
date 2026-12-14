#!/usr/bin/env bash
# Hourly restic snapshot of market_data/ (v116 Phase 0), then forget
# snapshots older than 30 days. The repo is local (backups/restic): this
# protects against a bad refresh or a bad rollback, not against losing the VM
# (spec § Honest limits). Installed by install_pitr_crons.sh.
# v265: every run ends by writing backups/status/restic_hourly.json (the
# backup freshness watch reads it); a failed status write is only a warning.
set -euo pipefail
cd "$(dirname "$0")/../.."
FAIL_LINE=""
FAIL_DETAIL=""
trap 'FAIL_LINE=$LINENO; echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) restic_hourly FAILED (line $LINENO) ===" >&2' ERR
on_exit() {
  rc=$?
  if [ "$rc" = 0 ]; then
    bash scripts/ops/write_status.sh restic_hourly ok "snapshot+forget" \
      || echo "restic_hourly: WARNING status write failed" >&2
  else
    bash scripts/ops/write_status.sh restic_hourly fail "${FAIL_DETAIL:-line ${FAIL_LINE:-unknown}}" \
      || echo "restic_hourly: WARNING status write failed" >&2
  fi
  exit "$rc"
}
trap on_exit EXIT

RESTIC_PASSWORD="$(python3 scripts/ops/env_set.py --get RESTIC_PASSWORD)"
if [ -z "$RESTIC_PASSWORD" ]; then
  FAIL_DETAIL="RESTIC_PASSWORD not set"
  echo "restic_hourly: RESTIC_PASSWORD is not set in .env" >&2
  exit 1
fi
export RESTIC_PASSWORD
export RESTIC_REPOSITORY="$PWD/backups/restic"

echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) restic backup market_data ==="
restic backup --host swing-bot --tag market_data "$PWD/market_data"
# v120: restic keeps a snapshot if ANY keep policy matches, so snapshots tagged stable outlive the 30d window
restic forget --host swing-bot --tag market_data --keep-within 30d --keep-tag stable --prune
