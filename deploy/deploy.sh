#!/usr/bin/env bash
# Pulls the published image and (re)starts both services. Idempotent --
# safe to run repeatedly.
#
# THIS SERVER DOES NOT BUILD. CI builds the image, tests it, pushes it to
# GHCR, and this script pulls the exact tag that passed. The git checkout
# here is still updated, but only for the things that live outside the
# image: docker-compose.yml, this script, and .env. The application code
# and the SPA bundle come from the image and nothing on the host may
# shadow them -- see the volumes: comment in docker-compose.yml.
#
# Pulling a private GHCR package needs a one-off login on the server:
#   echo <read-only-PAT> | docker login ghcr.io -u <github-user> --password-stdin
# The credential persists in ~/.docker/config.json, so this runs unattended
# afterwards. SWING_BOT_IMAGE in .env supplies the default image to pull.
#
# Used two ways:
#   - Automatically, by .github/workflows/deploy.yml, over SSH, on every
#     push to main.
#   - Manually, for an on-demand deploy or to re-apply after editing
#     .env by hand instead of through the admin UI:
#       ssh deploy@<server> '/opt/swing-bot/deploy/deploy.sh'
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  echo "No .env found in $(pwd) -- copy .env.example to .env and fill it in before deploying." >&2
  exit 1
fi

# This script updates ITSELF, and then has to hand over to the new version.
#
# `git reset --hard` below rewrites this very file while bash is executing it,
# and bash reads a script lazily, by byte offset. So after the reset it
# continues at whatever offset it had reached -- now pointing into different
# content. Best case it skips the steps that were added (observed: the
# 2026-08-13 Release A deploy silently did not run the verification step this
# file had just gained). Worst case the offset lands mid-line and it executes
# a fragment.
#
# So the update is a separate phase that re-execs. Phase 1 updates the code
# and hands off; phase 2 -- a fresh bash reading the NEW file from the top --
# does the actual work. The flag is what stops it looping.
# v220: while a code-only rollback (scripts/ops/rollback_code.sh) holds
# deploys, nothing deploys -- not even by hand. Checked before the fetch and
# reset below, which would move the checkout off the rollback target. CI
# reads the same file in its own `hold` job; this covers a manual run.
if [ -f backups/deploy_hold.json ]; then
  python3 - backups/deploy_hold.json 2>/dev/null <<'PY' || echo "deploy held by rollback (backups/deploy_hold.json unreadable)"
import json, sys
h = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"deploy held by rollback to {h['sha']} ({h['reason']}, since {h['at']})")
PY
  echo "Nothing deployed. Release the hold with /rollback --release (scripts/ops/rollback_code.sh --release)."
  exit 0
fi


if [ "${1:-}" != "--updated" ]; then
  echo "==> Fetching latest code (main)"
  git fetch origin main
  git reset --hard origin/main
  echo "==> Re-running the updated deploy script"
  exec bash "$0" --updated
fi

# The image is built by CI and pulled here -- this server does not build.
#
# A CI deploy exports SWING_BOT_IMAGE with an immutable sha- tag. A human
# running this by hand gets the fallback from .env, which normally ends in
# :latest.
#
# Read out of .env WITHOUT sourcing it. `.` or `source` would run the file
# through the shell, so a password containing `$`, a backtick or `!` gets
# expanded on the way through -- the exact bug that made a correct password
# 401 on a real deploy, which is why the verification below uses
# --from-config rather than shell-parsing .env. One key, no evaluation, and
# tolerant of the trailing CR a .env written on Windows leaves behind.
env_value() {
  sed -n "s/^[[:space:]]*$1[[:space:]]*=//p" .env | tail -1 | tr -d '\r' \
    | sed -e 's/^["'\'']//' -e 's/["'\'']$//' -e 's/[[:space:]]*$//'
}

IMAGE="${SWING_BOT_IMAGE:-$(env_value SWING_BOT_IMAGE)}"
if [ -z "$IMAGE" ]; then
  echo "No image to deploy." >&2
  echo "Add the published image to $(pwd)/.env, e.g." >&2
  echo "  SWING_BOT_IMAGE=ghcr.io/<owner>/<repo>:latest" >&2
  echo "(the exact path is in the 'Publishing as ...' line of any CI run)," >&2
  echo "or export SWING_BOT_IMAGE to deploy one specific tag." >&2
  exit 1
fi
export SWING_BOT_IMAGE="$IMAGE"

# v116: the PITR Postgres image (Dockerfile.db). CI passes it; a manual deploy
# falls back to the pin deploy.sh last wrote into .env.
DB_IMAGE="${SWING_BOT_DB_IMAGE:-$(env_value SWING_BOT_DB_IMAGE)}"
if [ -z "$DB_IMAGE" ]; then
  echo "No db image to deploy. CI passes SWING_BOT_DB_IMAGE; for a manual" >&2
  echo "deploy, take the last one recorded in backups/deploys.jsonl." >&2
  exit 1
fi
export SWING_BOT_DB_IMAGE="$DB_IMAGE"

# v276: the alert dispatcher (services/alert-dispatcher). CI passes its image; a manual
# deploy falls back to the pin in .env. Its services sit behind the compose profile
# `dispatcher` and start only where COMPOSE_PROFILES names it (rollout step 1, mirror-prod),
# read here with the precedence compose uses: the environment first, then .env.
# Checked before anything is stopped: without ALERT_SIGNING_SECRET the dispatcher reports
# DOWN, and the health wait would fail only after bot, admin and refresher had restarted.
DISPATCHER_IMAGE="${ALERT_DISPATCHER_IMAGE:-$(env_value ALERT_DISPATCHER_IMAGE)}"
PROFILES="${COMPOSE_PROFILES:-$(env_value COMPOSE_PROFILES)}"
DISPATCHER_ON=0
case ",${PROFILES// /}," in
  *,dispatcher,*) DISPATCHER_ON=1 ;;
esac
if [ "$DISPATCHER_ON" = 1 ]; then
  if [ -z "$DISPATCHER_IMAGE" ]; then
    echo "No alert-dispatcher image, and COMPOSE_PROFILES includes dispatcher. CI passes" >&2
    echo "ALERT_DISPATCHER_IMAGE; for a manual deploy, take the last ad- tag CI resolved." >&2
    exit 1
  fi
  if [ -z "$(env_value ALERT_SIGNING_SECRET)" ]; then
    echo "COMPOSE_PROFILES includes dispatcher but ALERT_SIGNING_SECRET is empty: the" >&2
    echo "dispatcher would report DOWN and fail the health wait. Set the secret in the" >&2
    echo "same change that enables the profile, then deploy again. Nothing was stopped." >&2
    exit 1
  fi
fi
if [ -n "$DISPATCHER_IMAGE" ]; then
  export ALERT_DISPATCHER_IMAGE="$DISPATCHER_IMAGE"
fi

# v116: host directories that are bind-mount sources or snapshot targets. They
# must exist BEFORE env_set.py snapshots and before `docker compose up`:
# Docker would otherwise create them root-owned, and then env snapshots (deploy
# user) and pgbackrest archive-push (postgres uid 70 in the db image) fail.
# Idempotent. backups/pitr needs uid 70: chown directly, then via passwordless
# sudo. If both fail, archiving cannot work -- fatal when PG_ARCHIVE_MODE is
# on (the exported var wins over .env, like compose), a loud warning otherwise.
mkdir -p backups/env backups/pitr
# Only its owner may chmod it; after the v272 ownership step that is the
# container user, and the deploy user writes through the group.
if [ -O backups/env ]; then chmod 700 backups/env; fi
if [ "$(stat -c %u backups/pitr)" != "70" ]; then
  if ! chown 70:70 backups/pitr && ! sudo -n chown 70:70 backups/pitr; then
    if [ "${PG_ARCHIVE_MODE:-$(env_value PG_ARCHIVE_MODE)}" = "on" ]; then
      echo "backups/pitr is not owned by uid 70 and could not be chowned;" >&2
      echo "PG_ARCHIVE_MODE=on, so WAL archiving would fail. Run once as root:" >&2
      echo "  chown 70:70 $(pwd)/backups/pitr" >&2
      exit 1
    fi
    echo "WARNING: could not chown backups/pitr to 70:70 -- WAL archiving" >&2
    echo "(PG_ARCHIVE_MODE is not on yet) will fail once it is enabled." >&2
  fi
fi

# Docker creates a DIRECTORY at any bind-mount source that does not exist,
# which for a file mount produces a container that fails in a confusing way
# (.env becomes an unreadable directory). Both files are mounted; make sure
# both exist first. .env.bak is written by the admin UI's settings page and
# is empty until the first save.
[ -f .env.bak ] || touch .env.bak

# The state directories are bind-mounted, so they must exist on the host.
# The container creates data/ and logs/ itself (config.py:69) but only
# INSIDE the container -- which, under a bind mount, is the host path, so a
# missing one would be created root-owned by Docker anyway. Creating them
# here keeps ownership with the deploy user.
mkdir -p data logs exports market_data

# `mkdir -p data` above is silent whether it found the state directory or
# just invented an empty one, and an empty one starts the bot with no trade
# history at all -- a loss that looks exactly like a quiet, successful deploy
# until someone opens the dashboard.
#
# It should never fire. The mount this script replaced was `.:/app`, so the
# container's DATA_DIR (/app/data, config.py:63) resolved to this same
# ./data on the host; the new explicit mount points at the identical path,
# which is what makes the switch a no-op for existing state. A miss here
# therefore means the assumption is wrong, not that a file moved -- so say
# so rather than carrying on.
#
# The check is "data/ is empty", not "a named file is missing": the book is
# Postgres-only since v116 and scripts/ops/archive_legacy_data.py (v264)
# deletes the old data/trades.json, so a per-file check would warn on every
# deploy after the archive. A deployed data/ always holds something
# (admin_session_secret, scan_telemetry.jsonl, deploy markers, ...).
#
# Non-fatal: a genuinely new install has an empty data/ yet, and refusing to
# deploy one would be worse than the warning.
if [ -z "$(ls -A data 2>/dev/null)" ]; then
  echo "" >&2
  echo "WARNING: $(pwd)/data/ is empty." >&2
  echo "If this is NOT a first deploy, stop and check where the state lives" >&2
  echo "before trusting what the dashboard shows -- the containers will come" >&2
  echo "up healthy and empty either way. Expected: $(pwd)/data holding" >&2
  echo "admin_session_secret, scan_telemetry.jsonl and the deploy markers." >&2
  echo "" >&2
fi

echo "==> Pulling $IMAGE"
docker pull "$IMAGE"

echo "==> Pulling $DB_IMAGE"
docker pull "$DB_IMAGE"

# v276: strict only where the dispatcher runs. With the profile off the pull just pre-warms
# the image for rollout step 1, and a registry hiccup must not block the bot's deploy.
if [ -n "$DISPATCHER_IMAGE" ]; then
  echo "==> Pulling $DISPATCHER_IMAGE"
  if [ "$DISPATCHER_ON" = 1 ]; then
    docker pull "$DISPATCHER_IMAGE"
    docker compose pull kafka
  else
    docker pull "$DISPATCHER_IMAGE" || echo "WARNING: could not pull $DISPATCHER_IMAGE (dispatcher profile off) -- continuing" >&2
  fi
fi

# cloudflared is a stock, third-party image (cloudflare/cloudflared), not one
# this pipeline builds or verifies -- it never runs the app image, so it's
# deliberately absent from the digest check below. Its tag in
# docker-compose.yml is a pinned release, not `:latest` (same reasoning as
# SWING_BOT_IMAGE), so this pull normally just confirms that exact version is
# already local -- it only fetches something new right after the compose
# file's pin is bumped. Naming it explicitly pulls it regardless of whether
# the `tunnel` profile is currently active (Compose resolves an
# explicitly-named service even when its profile is off), so it's pre-warmed
# for whoever enables the profile later. Best-effort: a Docker Hub hiccup
# here must not block deploying the actual bot/admin update.
echo "==> Pulling cloudflared (Cloudflare Tunnel image)"
docker compose pull cloudflared || echo "WARNING: could not pull cloudflared -- continuing deploy anyway" >&2

# v197: the lifecycle queue migration must run while NO consumer or writer is
# up. The previous image's watcher drains the queue with DELETE ... RETURNING,
# and the new one polls the new schema, so a migration applied after `up` races
# both. Stop bot and admin first, migrate with the new image, then start. Legacy
# queue rows (normally none: the old watcher drained them every 30 s) stay
# blocked for the audited retarget (docs/deploy/LIFECYCLE_NOTIFICATIONS.md).
echo "==> Ensuring the database is up for the schema migration"
docker compose up -d --no-build --wait db
echo "==> Stopping writers for the schema migration"
docker compose stop bot admin refresher
echo "==> Applying database migrations before start (alembic upgrade head)"
# A rollback by image alone (SWING_BOT_IMAGE=<older sha>) runs an image that does
# not know the database's revision: alembic fails "Can't locate revision". That
# rollback is unsupported from v197 (the old image would start the DELETE-drain
# consumer against the v197 queue), so fail with the recovery steps instead of
# a bare traceback. bot/admin/refresher are stopped at this point.
MIGRATE_LOG="$(mktemp)"
if ! docker compose run --rm --no-deps -T bot alembic upgrade head >"$MIGRATE_LOG" 2>&1; then
  cat "$MIGRATE_LOG" >&2
  if grep -q "Can't locate revision" "$MIGRATE_LOG"; then
    echo "ERROR: the database is ahead of image $IMAGE -- an image-only rollback is unsupported." >&2
    echo "  bot, admin and refresher are STOPPED. To restore service on the current pin:" >&2
    echo "    unset SWING_BOT_IMAGE; docker compose up -d --no-build --wait bot admin refresher" >&2
    echo "  To roll back for real: scripts/ops/rollback_to.sh (docs/deploy/DB_RESTORE.md)." >&2
  fi
  rm -f "$MIGRATE_LOG"
  exit 1
fi
cat "$MIGRATE_LOG"
rm -f "$MIGRATE_LOG"

echo "==> Starting services"
# --no-build is the assertion, not an optimisation: if anything ever makes
# this server build its own image again, the artifact that was tested in CI
# is not the artifact running, and the whole registry round-trip was
# pointless. Fail instead.
#
# --wait blocks until every container with a healthcheck reports healthy (or
# exits non-zero if one fails to become healthy within its start_period +
# retries window), so the SSH step in CI fails loudly instead of returning
# while a container is still crash-looping.
# v201: an image older than the refresher (a rollback via SWING_BOT_IMAGE) has no
# swingbot.refresher module: starting the refresher service on it would exit and
# fail --wait, and the verify loop below would fail too. Same guard as
# scripts/ops/rollback_to.sh.
SERVICES="bot admin"
if docker run --rm --entrypoint python "$IMAGE" -c "import swingbot.refresher" </dev/null >/dev/null 2>&1; then
  SERVICES="bot admin refresher"
else
  echo "NOTICE: rolling back past v201 -- image $IMAGE has no swingbot.refresher; not starting or verifying the refresher service." >&2
fi
docker compose up -d --no-build --wait $SERVICES

# v276: the dispatcher stack, only where the profile is on. kafka-init is a one-shot that
# alert-dispatcher depends on (service_completed_successfully): compose starts it, and it
# stays out of the --wait list, which would read its exit as a failure.
# A failure here is only noted: bot, admin and refresher have already switched, so their
# pins, the deploys.jsonl record and their verification must still run. The script exits 1
# at the end.
DISPATCHER_UP_FAILED=0
DISPATCHER_PIN_FAILED=0
if [ "$DISPATCHER_ON" = 1 ]; then
  echo "==> Starting the alert dispatcher (profile dispatcher)"
  docker compose up -d --no-build --wait kafka alert-dispatcher || DISPATCHER_UP_FAILED=1
fi

# Schema migrations are NOT run by the bot at startup, so a deploy that ships a
# new Alembic revision must apply it here. Skipping this left production on
# v144_001 while the image shipped v152_001: alert_posts / plan_followers were
# missing and ~140 UndefinedTable errors fired from 2026-10-13 until the manual
# `alembic upgrade head` of 2026-10-15. Idempotent (no-op at head); set -e makes
# a failed migration fail the deploy loudly instead of passing silently.
echo "==> Applying database migrations (alembic upgrade head)"
docker compose exec -T bot alembic upgrade head

# v116: .env is the record of what runs, so it is pinned only now that the
# containers have switched -- a failed pull or `up` under set -e leaves the
# previous pin in place. Pinned in place (env_set.py never renames the
# bind-mounted file) and snapshotted, so rollback_to.sh and any later manual
# `docker compose up` see these exact tags, never a stale pin left behind by
# an earlier rollback. Compose got the images from the exported variables.
echo "==> Pinning the deployed images in .env"
python3 scripts/ops/env_set.py SWING_BOT_IMAGE "$IMAGE"
python3 scripts/ops/env_set.py SWING_BOT_DB_IMAGE "$DB_IMAGE"
if [ -n "$DISPATCHER_IMAGE" ]; then
  python3 scripts/ops/env_set.py ALERT_DISPATCHER_IMAGE "$DISPATCHER_IMAGE" || DISPATCHER_PIN_FAILED=1
fi

# v116: the rollback index. Written the moment the containers switched, before
# verification: a deploy whose verification then fails is still the one
# running, so rollback_to.sh must see it. An append failure only warns, so it
# cannot abort the verification and prune that follow.
echo "==> Recording this deploy in backups/deploys.jsonl"
mkdir -p backups
printf '{"ts":"%s","git_sha":"%s","bot_image":"%s","db_image":"%s"}\n' \
  "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(git rev-parse HEAD)" "$IMAGE" "$DB_IMAGE" \
  >> backups/deploys.jsonl || echo "WARNING: could not append deploys.jsonl" >&2

echo "==> Pruning old, now-unused images (keeps disk usage in check on small instances)"
docker image prune -f
# v264: the build cache too, down to 1 GB. The containers have already
# switched, so a failure here (a Docker too old for --keep-storage) only warns.
docker builder prune --keep-storage 1GB -f || echo "WARNING: docker builder prune failed" >&2

echo "==> Health status after deploy"
docker compose ps

# --wait above proves the containers are UP. It does not prove the admin UI
# serves a working page: the compose healthcheck accepts 200/401/302 on `/`,
# and an unauthenticated request gives 302 whether the SPA is fine or is a
# black screen with every asset 404ing. That exact failure is what NG54's
# acceptance walk found, and neither test suite could see it -- static/app/
# is gitignored and built only inside the image, so the artifact that deploys
# has never been exercised until this moment.
#
# So: fetch the real index.html and follow every asset URL it declares, from
# inside the admin container, against its own loopback. No new secrets, and it
# behaves identically for a manual deploy.
echo "==> Verifying the admin UI actually serves a working SPA"
# --from-config supplies the port, the credentials and the expected UI by
# reading the app's own config in the app's own container, so it cannot
# disagree with the server about any of them.
#
# The rejected alternative was sourcing .env here and passing the values in.
# `.` runs the file through the shell, so a password containing `$`, a
# backtick or `!` is expanded on the way through, and a .env written on
# Windows leaves a trailing CR on every value. Both give a 401 for a password
# that is perfectly correct in the file, and both did exactly that on a real
# deploy before this used --from-config.
if docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config; then
  echo "==> Admin UI verified."
else
  echo "" >&2
  echo "DEPLOY VERIFICATION FAILED -- the containers are up but the admin UI" >&2
  echo "is not serving a usable page. Investigate:" >&2
  echo "  docker compose logs --tail=100 admin" >&2
  exit 1
fi

# The smoke test proves the admin serves a WORKING page. It cannot prove the
# page came from the image we just pulled -- a months-old SPA loads perfectly
# and passes every assertion in it. That is precisely how the stale-bundle
# bug survived deploy after deploy with every check green.
#
# So assert the containers are running the image this deploy pulled, by
# digest. Comparing digests rather than tags is the point: `:latest` can be
# repointed under a running container, and a container keeps whatever it
# started from.
#
# bot/admin only -- cloudflared runs a different, third-party image
# (cloudflare/cloudflared) that this pipeline never builds or publishes, so
# it can never match $WANT and has nothing to verify here.
echo "==> Verifying the containers run the image this deploy pulled"
WANT=$(docker image inspect --format '{{.Id}}' "$IMAGE")
MISMATCH=""
for svc in $SERVICES; do
  GOT=$(docker inspect --format '{{.Image}}' "$(docker compose ps -q "$svc")")
  if [ "$GOT" != "$WANT" ]; then
    echo "  FAIL $svc is running $GOT" >&2
    MISMATCH="$MISMATCH $svc"
  else
    echo "  OK   $svc -> ${GOT:0:19}"
  fi
done

# v276: the dispatcher runs its own image, so it is checked against its own WANT. kafka is
# a stock image pinned in docker-compose.yml, like cloudflared, and has nothing to verify.
# Skipped when its start already failed (reported below).
if [ "$DISPATCHER_ON" = 1 ] && [ "$DISPATCHER_UP_FAILED" = 0 ]; then
  DISPATCHER_WANT=$(docker image inspect --format '{{.Id}}' "$DISPATCHER_IMAGE") || DISPATCHER_WANT="unknown"
  GOT=$(docker inspect --format '{{.Image}}' "$(docker compose ps -q alert-dispatcher)") || GOT="none"
  if [ "$GOT" != "$DISPATCHER_WANT" ]; then
    echo "  FAIL alert-dispatcher is running $GOT (wanted $DISPATCHER_WANT, $DISPATCHER_IMAGE)" >&2
    MISMATCH="$MISMATCH alert-dispatcher"
  else
    echo "  OK   alert-dispatcher -> ${GOT:0:19}"
  fi
fi

if [ -z "$MISMATCH" ]; then
  echo "==> All services () run the pulled image."
else
  echo "" >&2
  echo "DEPLOY VERIFICATION FAILED --$MISMATCH did not adopt the pulled image." >&2
  echo "  wanted: $WANT ($IMAGE)" >&2
  echo "" >&2
  echo "Usually a container Compose decided not to recreate. Force it:" >&2
  echo "  docker compose up -d --no-build --force-recreate --wait" >&2
  exit 1
fi

if [ "$DISPATCHER_UP_FAILED" = 1 ]; then
  echo "DEPLOY FAILED -- the alert dispatcher did not start healthy. The other services are" >&2
  echo "deployed, pinned and recorded. Investigate:" >&2
  echo "  docker compose logs --tail=100 kafka kafka-init alert-dispatcher" >&2
  exit 1
fi
if [ "$DISPATCHER_PIN_FAILED" = 1 ]; then
  echo "DEPLOY FAILED -- could not pin ALERT_DISPATCHER_IMAGE=$DISPATCHER_IMAGE in .env." >&2
  exit 1
fi

echo "==> Done. Tail logs with: docker compose logs -f bot"
