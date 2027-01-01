#!/usr/bin/env bash
# Roll the whole bot back to one UTC second in the last 30 days (v116 Phase 0).
#
#   scripts/ops/rollback_to.sh "2026-10-14 13:05:00" [--dry-run]
#
# Restores Postgres to the second (pgBackRest PITR), market_data/ (restic),
# .env (backups/env) and the bot + db images (backups/deploys.jsonl), then
# starts with scanning PAUSED -- unpause from the admin UI. Not rolled back, by
# design: Discord messages already posted, logs, telemetry, caches, and (v276)
# the dispatcher stack, which stays stopped with kafkadata kept.
# Exit: 2 unrestorable target, 3 hand-offs not drained (nothing restored, .env
# now on python), other non-zero: a step failed.
# A run that failed after the writers stopped leaves the bot down, so it cannot drain
# again: the drain had passed, re-run with DISPATCHER_DRAIN=skip.
# Runs ON the VM as root. Spec: 2026-09-30-v116 section rollback_to.sh.
set -euo pipefail
cd /opt/swing-bot
# v276: the alert-dispatcher drain and stop (spec Rollback). This script changes no code,
# so the library comes from the tree it runs in.
. scripts/ops/lib_dispatcher.sh

TARGET="${1:?usage: rollback_to.sh '<UTC timestamp>' [--dry-run]}"
DRY_RUN=0
[ "${2:-}" = "--dry-run" ] && DRY_RUN=1
LOG=logs/rollback.log
mkdir -p backups
WORK="$(mktemp -d /opt/swing-bot/backups/rollback.XXXXXX)"   # same filesystem: mv is atomic
STOPPED=0
on_exit() {
  local rc=$?
  rm -rf "$WORK"
  if [ "$rc" != 0 ] && [ "$STOPPED" = 1 ]; then
    echo "The drain had already passed and the bot is stopped: re-run with DISPATCHER_DRAIN=skip." >&2
  fi
}
trap on_exit EXIT

RESTIC_PASSWORD="$(python3 scripts/ops/env_set.py --get RESTIC_PASSWORD)"
export RESTIC_PASSWORD
export RESTIC_REPOSITORY=/opt/swing-bot/backups/restic

# 1 + 3. Refuse an unrestorable target; resolve the artifacts current at it.
docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --output=json info \
  </dev/null > "$WORK/pgbackrest.json"
restic snapshots --host swing-bot --tag market_data --json > "$WORK/restic.json"
PLAN="$(python3 scripts/ops/pitr_resolve.py --target "$TARGET" \
  --deploys backups/deploys.jsonl --env-dir backups/env \
  --restic-json "$WORK/restic.json" --pgbackrest-json "$WORK/pgbackrest.json")" \
  || { echo "$PLAN"; exit 2; }
eval "$PLAN"
echo "Target $TARGET resolves to:"
echo "  code       git $git_sha"
echo "  bot image  $bot_image"
echo "  db image   $db_image"
echo "  .env       $env_file"
echo "  market     restic $restic_id ($restic_time)"
if ! docker manifest inspect "$bot_image" >/dev/null || ! docker manifest inspect "$db_image" >/dev/null; then
  echo "REFUSE: an image recorded for the target is no longer on GHCR"
  exit 2
fi
if [ "$DRY_RUN" = 1 ]; then
  echo "Dry run: nothing changed."
  exit 0
fi

echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET started (git $git_sha)" >> "$LOG"

# v276, drain first: python delivery and no domain events, SIGHUP, then wait up to 60 s
# (plus a 35 s settle window) until no undelivered row is handed off to the dispatcher. An
# image older than v276 knows neither handed_off_at nor the nonces, so a row still handed
# off stops here for the partner.
if ! dispatcher_drain scripts/ops/drain_alert_handoffs.py; then
  echo "STOP: alert hand-offs did not drain (report above). ALERT_DELIVERY is python now;" >&2
  echo "  re-run once they clear, or read notify_queue and re-run with DISPATCHER_DRAIN=skip." >&2
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET stopped: hand-offs not drained" >> "$LOG"
  exit 3
fi

# 2. Checkpoint of now, so the rollback itself can be undone. PITR opens a new
# timeline; a later restore can still target any second on the old one.
docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --type=diff backup </dev/null
scripts/ops/restic_hourly.sh
python3 -m swingbot.core.infra.env_snapshot snapshot .env

# 4. Stop the writers. v276: the dispatcher stack first (alert-dispatcher, kafka); the
# drain above left nothing handed off, and kafkadata is kept for a later re-enable.
dispatcher_stop || {
  echo "STOP: the dispatcher stack did not stop; nothing restored. Fix it and re-run." >&2
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET stopped: dispatcher stack did not stop" >> "$LOG"
  exit 1
}
STOPPED=1
docker compose stop bot admin refresher

# 5. market_data, swapped in atomically.
restic restore "$restic_id" --target "$WORK/md" --include /opt/swing-bot/market_data
mv market_data "backups/market_data.pre-rollback-$(date -u +%Y%m%dT%H%M%SZ)"
mv "$WORK/md/opt/swing-bot/market_data" market_data

# 6. Config and code: the .env of the target, in place; the images of the target.
cat "$env_file" > .env
# v276: a target .env written in java mode must not start relaying.
dispatcher_pin_python || {
  echo "STOP: could not set ALERT_DELIVERY=python in the restored .env. The services are stopped," >&2
  echo "  market_data and .env are restored, Postgres and the images are not. Fix it and re-run." >&2
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET stopped: restored .env not pinned to python" >> "$LOG"
  exit 1
}
python3 scripts/ops/env_set.py SWING_BOT_IMAGE "$bot_image"
python3 scripts/ops/env_set.py SWING_BOT_DB_IMAGE "$db_image"
docker pull "$bot_image"
docker pull "$db_image"

# 7. Postgres to the second.
docker compose stop db
docker compose run --rm --no-deps -u postgres --entrypoint pgbackrest db \
  --stanza=swingbot --delta --type=time "--target=$target_pg" --target-action=promote restore
docker compose up -d --no-build --wait db

# 8. Pause scanning BEFORE the bot starts: otherwise it re-posts alerts for
# setups it had already alerted on after the target second.
touch data/scan_paused.flag
docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -c \
  "INSERT INTO runtime_flags (name, set_at) VALUES ('scan_paused', now())
   ON CONFLICT (name) DO UPDATE SET set_at = EXCLUDED.set_at" </dev/null

# 9. Start and verify.
# v201: an image older than the refresher has no swingbot.refresher module.
SERVICES="bot admin"
if docker run --rm --entrypoint python "$bot_image" -c "import swingbot.refresher" </dev/null >/dev/null 2>&1; then
  SERVICES="bot admin refresher"
fi
docker compose up -d --no-build --wait $SERVICES
echo "--- alembic (current must equal heads) ---"
docker compose exec -T bot alembic current </dev/null
docker compose exec -T bot alembic heads </dev/null
docker compose ps
echo "Restored: Postgres to $TARGET, market_data to $restic_time, .env $env_file, images of git $git_sha."
echo "Scanning is PAUSED. Unpause from the admin UI once the book looks right."
cat <<'V184_REMINDER'
REMINDER (v184): if the restored image predates v184, clear the stale monitor key: docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -c "UPDATE bot_heartbeat SET doc = doc - 'monitor' WHERE key = 'bot'"
V184_REMINDER
echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) rollback to $TARGET finished" >> "$LOG"
