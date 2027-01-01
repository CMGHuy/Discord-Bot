# Deploying to Hetzner

**Server:** `167.233.26.185` (Docker already installed)

A push-to-deploy pipeline: push to `main` on GitHub, GitHub Actions SSHs
into your Hetzner server and runs `deploy/deploy.sh`, which pulls the
latest code and restarts the Docker services (`bot`, `admin` and, since v201, `refresher`). No
manual server work after the one-time setup below.

## How it works, in short

```
git push origin main
        │
        ▼
GitHub Actions (.github/workflows/deploy.yml)
  1. backend-test  -- one job per suite in tests/suites.toml (+ the lint gate)
  2. frontend      -- ng test + a real production build of the SPA
  2c. compose-lint -- docker-compose.yml still parses, default profile AND
                      the `tunnel` profile (catches a broken cloudflared
                      service before it ever reaches the server)
  3. container-healthcheck
        pulls the candidate image docker-build pushed (ci-<12>, as soon as it
        exists, in parallel with the tests) and runs the auth/route/SPA smoke tests
     publish-image
        waits on 1, 2 and 3, then retags that exact digest in GHCR as
        ghcr.io/<owner>/<repo>:sha-<12> and :latest (no rebuild, no reload)
  4. cleanup   -- starts immediately alongside 1-3 (needs nothing they
                  build) and prunes old sha-* images already on the
                  Hetzner box, so disk is freed BEFORE deploy asks it
                  to pull a new one
  5. deploy    -- waits on publish-image, cleanup AND compose-lint,
                  then SSHes in as `deploy` and runs deploy.sh with
                  SWING_BOT_IMAGE pinned to the sha- tag just published
        │
        ▼
deploy/deploy.sh (on the server)
  git fetch + reset --hard origin/main   # compose file, scripts, .env only
  docker pull $SWING_BOT_IMAGE
  docker compose pull cloudflared        # best-effort, keeps the tunnel patched
  docker compose up -d --no-build --wait
  verify: SPA loads, and both containers run the pulled image digest
```

**The server does not build.** The image is built once in CI, proven there,
and pulled here — so the artifact that was tested is the artifact that runs.
The git checkout on the server still exists, but only for the things that
live *outside* the image: `docker-compose.yml`, `deploy/`, and `.env`.

**Only state is mounted from the host** — `data/`, `logs/`, `exports/`,
`market_data/` and `.env`. The application code and the SPA bundle come from
the image and nothing on the host may shadow them. Both containers mount the
same `data/` (and the same `db` service), which is how the admin UI reads the
very trades the bot is writing.

The bot needs **no inbound networking at all** to run — Discord bots
connect *outbound* to Discord's Gateway, so the whole pipeline above
never needs to open a port for the bot itself. See "Networking" in
[DOCKER.md](DOCKER.md) for the full explanation, including how to reach
the admin UI safely without exposing it to the internet.

## 1. Server info

Your server is already provisioned at **`167.233.26.185`** with Docker installed.
Skip straight to step 2.

<details>
<summary>Creating a new Hetzner server (reference for next time)</summary>

1. [Hetzner Cloud Console](https://console.hetzner.cloud) → **New Project** → **Add Server**.
2. **Image**: Ubuntu 24.04 (or 22.04 — the bootstrap script supports both).
3. **Type**: CX22 (2 vCPU / 4 GB RAM) is fine; CX32 gives more headroom for chart rendering.
4. **SSH key**: add your public key at creation time.
5. Note the IP address, then run the bootstrap script in step 2.

</details>

## 2. Bootstrap the server (one time)

SSH in as root and run the bootstrap script, pointing it at your repo:

```bash
ssh root@167.233.26.185

curl -fsSL https://raw.githubusercontent.com/<you>/<repo>/main/deploy/hetzner-setup.sh -o hetzner-setup.sh
chmod +x hetzner-setup.sh
./hetzner-setup.sh https://github.com/<you>/<repo>.git
```

(If your repo is **private**, either use a URL with a
[personal access token](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
embedded — `https://<token>@github.com/<you>/<repo>.git` — or add a
[deploy key](https://docs.github.com/en/authentication/connecting-to-github-with-ssh/managing-deploy-keys#deploy-keys)
to the repo and use the SSH clone URL instead. Either way, everything
after cloning works identically.)

This script (see [deploy/hetzner-setup.sh](deploy/hetzner-setup.sh) for
the full commented source) does five things:

1. Installs Docker Engine + the Compose plugin.
2. Creates a dedicated, non-root **`deploy`** user in the `docker` group, with its own SSH keypair.
3. Clones your repo to `/opt/swing-bot`.
4. Copies `.env.example` to `.env` (you still need to fill in real values — see next step).
5. Enables `ufw` and allows only SSH inbound — the bot needs nothing else.

At the end it prints a private key. **Copy the whole block** (including
the `BEGIN`/`END` lines) — you'll paste it into a GitHub secret in step 4.

## 3. Configure `.env` and start it once manually

```bash
sudo -u deploy nano /opt/swing-bot/.env
```

Fill in at minimum: `DISCORD_TOKEN`, `DISCORD_CHANNEL_ID`,
`CLOSED_TRADES_CHANNEL_ID`, and set `ADMIN_USERNAME`/`ADMIN_PASSWORD` to
something real (not the defaults). See `.env.example` for the full list
with explanations, or edit later from the admin UI's Settings page
(once it's running).

Also add the published image, so the deploy script knows what to pull
(step 4 covers where the path comes from):

```bash
echo 'SWING_BOT_IMAGE=ghcr.io/<owner>/<repo>:latest' | sudo -u deploy tee -a /opt/swing-bot/.env
```

Then log in to GHCR once (step 4 explains the token) and start it through
the deploy script, which pulls the published image rather than building:

```bash
cd /opt/swing-bot
sudo -u deploy ./deploy/deploy.sh
sudo -u deploy docker compose logs -f bot
```

Confirm the bot logs in and `!ping` responds in Discord, then Ctrl-C out
of the log tail (the bot keeps running in the background).

This needs a published image to exist, so let CI run at least once first.
To bring it up before that — or to debug without the registry — build
locally on the server instead:

```bash
sudo -u deploy docker compose up -d --build
```

## 4. Wire up GitHub Actions

In your GitHub repo: **Settings → Secrets and variables → Actions → New
repository secret**. Add:

| Secret | Value |
|---|---|
| `HETZNER_HOST` | `167.233.26.185` |
| `HETZNER_USER` | `deploy` (or whatever you passed as the second argument to the bootstrap script) |
| `HETZNER_SSH_KEY` | The **private** key the bootstrap script printed — paste the entire block |
| `HETZNER_SSH_PORT` | Optional, only needed if you changed SSH off port 22 |

**No registry secret is needed for pushing.** GHCR authenticates with the
`GITHUB_TOKEN` that Actions mints per run; the workflow just declares
`permissions: packages: write`. Nothing to create, nothing to rotate.

**The server does need one credential to pull**, because the package is
private. Create a classic PAT with only `read:packages`, then, once:

```bash
ssh deploy@167.233.26.185
echo <the-PAT> | docker login ghcr.io -u <your-github-username> --password-stdin
```

It persists in `~/.docker/config.json`, so every later deploy runs
unattended. Also record the image in the server's `.env`, so a manual
`deploy.sh` knows what to pull:

```bash
echo 'SWING_BOT_IMAGE=ghcr.io/<owner>/<repo>:latest' >> /opt/swing-bot/.env
```

The exact path is printed as `Publishing as …` by every CI run — GHCR
lowercases it, so `Discord-Bot` becomes `discord-bot`. A CI deploy overrides
this with the immutable `sha-` tag it just published and does not depend on
the value; it is the fallback for a by-hand deploy.

(If you'd rather make the package public, skip the PAT entirely — `docker
pull` on a public GHCR package needs no login.)

Then push to `main` (or **Actions → Deploy to Hetzner → Run workflow**) and
watch it deploy.

### What CI must *not* have

The application's `.env` — Discord token, admin password, FMP key — stays on
the server and nowhere else. The pipeline never needs it: the test jobs run
against literal stubs (`DISCORD_TOKEN=ci-stub`), and the containers read the
real file from disk at runtime, where the admin UI's settings page also
rewrites it.

Resist base64-ing `.env` into a GitHub Secret. It puts production
credentials in reach of every workflow and every fork's logs, and it
immediately desynchronises from what the admin UI writes on the server, so
the next settings change is silently reverted by the following deploy. If a
single value is genuinely needed at *build* time, add that one value as its
own secret and pass it as a build arg.

## Rolling back

**Code-only rollback (v220):** `/rollback` (`scripts/ops/rollback_code.sh`) puts checkout and image back to an earlier `main` commit and keeps all trading data. While it holds, `backups/deploy_hold.json` makes `deploy/deploy.sh` print "Nothing deployed" and exit 0, and CI skips its deploy; `/rollback --release` ends the hold. If a failed release leaves no hold and an unknown checkout, rerun `--release` or deploy `main` by hand. Detail: `docs/deploy/DB_RESTORE.md` § Code-only rollback (v220).

Every build is published under an immutable `sha-<12>` tag, so a rollback is
a pull of an older tag — no rebuild, no revert commit, seconds not minutes. **From v197 this is only safe when the older image knows the database's current Alembic revision**; otherwise `deploy.sh` aborts before `up` with bot, admin and refresher stopped (recover with `unset SWING_BOT_IMAGE; docker compose up -d --no-build --wait bot admin refresher`, or use `scripts/ops/rollback_to.sh`):

```bash
ssh deploy@167.233.26.185
cd /opt/swing-bot
SWING_BOT_IMAGE=ghcr.io/<owner>/<repo>:sha-<good-sha> ./deploy/deploy.sh
```

Find the tag under **your profile → Packages → <repo> → versions**, or in
the "Publishing as …" line of the run that shipped it.

**Rolling back past v275: dump the Credit page, then downgrade from the new image.**
An image older than v275 does not know `v275_001` (the `credit_profile` and
`credit_cv` tables), so the image-only path above aborts before `up`. The
code-only `/rollback` needs none of this: the revision is `create_table` only,
scans safe and declares no `ROLLBACK_SAFE`, so `/rollback` crosses it and
leaves both tables in place for older code to ignore. A manual `alembic
downgrade` drops the partner's profile and uploaded CV, which exist nowhere
else, so dump them first. From the image that is still running, dump both
tables to a file on the VM, read the revision's parent, then downgrade:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db pg_dump -U swingbot -d swingbot -Fc -t credit_profile -t credit_cv > backups/credit-<date>.dump"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -n '^down_revision' swingbot/core/db/migrations/versions/v275_001_credit.py"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade <that down_revision>"

Check `alembic history` first: a revision stacked on `v275_001` later is rolled
back too. Then deploy the older tag as above. After rolling forward again (the
next v275-or-later deploy re-creates both tables empty), put the profile and CV
back:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db pg_restore -U swingbot -d swingbot --data-only < backups/credit-<date>.dump"

The restore needs empty tables: if the profile was saved or a CV uploaded after
the roll forward, the single `id = 1` row makes it fail; keep the newer row or
delete it first. Nothing else reads these tables, so no other step applies, and
`scripts/ops/rollback_to.sh` needs none (PITR restores the database at the
target's own revision). A target older than v267 must also follow "Rolling back
past v267" below after this one.

**Rolling back past v255: downgrade first, from the new image.** The newest
revision is `v255_001` (it was `v259_001`). An image older than v255 does not
know it, so the image-only path above aborts before `up`. Before switching, run
from the image that is still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade v259_001"

The downgrade moves the revision only: `journal_entries.doc` keeps `mfe_price`
and `mae_price`, which older code ignores and preserves. An entry an older
image re-journals keeps its old prices beside the new R values until v255 code
rewrites it. Check `alembic history` first: a revision stacked on `v255_001`
later is rolled back too. Rolling forward re-runs the backfill, which only fills
missing keys.

**Rolling back past v267: downgrade first, from the new image.** Before
switching to an image older than v267, run from the image still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade v266_001"

This drops `plan_rth_cf` (the RTH counterfactual rows are lost; the one-shot
comparison cannot be rebuilt for plans already closed). **Dump it first** so the
arm survives: `docker compose exec -T db pg_dump -U swingbot -d swingbot -t plan_rth_cf > backups/plan_rth_cf-<date>.sql`
(a code-only rollback that keeps the database needs neither the dump nor the
downgrade; the table is then simply unread). Then delete the brake
row, which an older image never reads but its JSON export may pick up:
`DELETE FROM killswitch WHERE key = 'ext_brake'`.

**Older images strip the v267 plan fields.** An image older than v267 does not
know `ext_eligible`, `activated_at`, `fill_session`, `exit_session`,
`net_r_total`, `fill_print` or `exit_print`: it drops them from any plan it
re-saves (`plan_from_dict` keeps known fields only, the store writes the whole
plan). After rolling forward again those plans read as regular-hours-only and
fall out of the frozen N = 100 comparison population, with no log line. Note the
rollback window (start and end, UTC) in the spec's `## Results`, and treat every
plan open or closed inside it as excluded from the comparison. Do not add a
v267 row to `INCOMPATIBLE_BOUNDARIES`: that would block every rollback past v267,
which this paragraph exists to allow. `scripts/ops/rollback_to.sh` needs no
other extra step.

**Rolling back past v266: downgrade `v266_001` first, from the new image.**
The image-only path aborts before `up` when the older image does not know
`v266_001` (the two RTH-guard counter columns on `refresher_heartbeat`). Read
its parent with
`grep -n "^down_revision" swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py`,
then run, from the image that is still running:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade <that down_revision>"

This drops both counters (the totals are lost; nothing else reads them).
Check `alembic history` first for revisions stacked on `v266_001`. Before
any code rollback, try the two switches above: `SESSION_MODEL=rth` restores
the clock and `RTH_BAR_SOURCE` governs the bars, both without a deploy.
`scripts/ops/rollback_to.sh` needs no extra step (PITR restores the database
at the target's own revision).

**Rolling back past v209: downgrade first, from the new image.** The image-only
path above aborts before `up` when the older image does not know `v209_001`.
Before switching to an image older than v209, run the downgrade from the image
that is still running, then deploy the older tag:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic downgrade v204_001"

This drops `market_shock_state` and `market_shock_readings` (the shadow log is
lost). Plans keep `entry_context.shock_state`; older readers ignore the key.
Check `alembic history` first: a revision stacked on `v209_001` later is rolled
back too. `scripts/ops/rollback_to.sh` needs no extra step, because PITR
restores the database at the target's own revision.

**Rolling back past v184: clear the stop-monitor key.** From v184 the trade
monitor writes a `monitor` key into the `bot_heartbeat` row, and
`scripts/ops/heartbeat_watch.sh`, which the checkout keeps across a rollback,
alerts on it. A pre-v184 image never rewrites that key, so it ages and the
watch reads `monitor_stale` for good. After rolling back to an image older than
v184, remove the key once. An absent key reads `not_deployed`, which is logged
and never posted:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -v ON_ERROR_STOP=1 -c \"UPDATE bot_heartbeat SET doc = doc - 'monitor' WHERE key = 'bot'\""
```

Rolling forward again needs nothing: the first tick of a v184-or-later bot
writes the key back.

**Rolling back past v201: no refresher on the old image.** A pre-v201 image has no
`swingbot.refresher` module, yet `main`'s compose starts the `refresher` service on
whatever `SWING_BOT_IMAGE` says. `deploy.sh` probes the image and, when the module
is missing, starts and verifies only `bot admin` and prints a `rolling back past
v201` notice (`rollback_to.sh` does the same). The admin then runs on a pre-v201
image too, so pages fetch at request time as before. Rolling forward again needs
nothing: the next deploy of a v201 image starts the refresher.

**The admin's server is chosen inside the image (v148).** Compose runs the
admin as `python admin_ui.py`, and it must keep doing so. A v148+ image execs
gunicorn from there (`deploy/gunicorn.conf.py`, one gthread worker); an older
image runs Flask's `app.run`. Rolling back to a pre-v148 tag therefore needs no
compose edit. Never point the admin's compose `command:` at gunicorn: a
pre-v148 image has neither gunicorn nor `admin_wsgi.py`, and the admin would
crash-loop. Which one is running: `docker compose exec admin ps -o pid,args`.

**Switching the v218 admin snapshot off without a rollback.** From v218 the
admin keeps a per-process snapshot of the trade, plan and journal-note
records between requests. It sends `ETag`/304 on the allow-listed `/trades`
closed view, and every `/api` response's `Server-Timing` ends with
`snap;desc=hit|miss|off`. One switch turns both features off and restores the
v205 Layer 1 reads exactly: `ADMIN_STORE_SNAPSHOT=off`. The admin gets no
SIGHUP. It re-reads `.env` on its next request when the file's mtime has
changed (`config.auto_reload_if_changed()`), so no restart is needed. Set it
**in place**, never with `sed -i`: `.env` is a single-file bind mount, and a
rename leaves the containers reading the old inode
(`docs/claude/known-traps.md` § Editing production `.env` with `sed -i`):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ADMIN_STORE_SNAPSHOT off"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin grep ADMIN_STORE_SNAPSHOT /app/.env"
```

The Settings page (section "Admin UI") writes the same key in place too.
Check it took: any `/api/v1/health` response's `Server-Timing` now ends
`snap;desc=off`, and `/api/v1/trades?status=CLOSED` carries no `ETag`.
Switch back with the same command and `on`. Like any VM change, record it
per the `mirror-prod` skill. A rollback to an image with a *different*
`VERSION.json` needs none of this: the build identity in every tag is a hash
of that file, so a browser never gets a 304 for a body that image did not
produce. The admin container does **not** carry `SWING_BOT_IMAGE` (checked
2026-11-11, v206 § Plan 3 build tag on the VM), so two images with the *same*
`VERSION.json` (a hotfix redeployed without a bump, or a rollback to one)
share every ETag. After such a deploy or rollback, set `ADMIN_STORE_SNAPSHOT`
to `off` and back to `on` (the settings generation moves, so every tag
changes), or bump `VERSION.json`.

That leaves `main` ahead of production, which is deliberate — it's a
stop-the-bleeding move. Follow it with the real fix:

```bash
git revert <bad-commit-sha>
git push origin main
```

...which runs the full pipeline and publishes a new tag as normal.

Note the retention policy (`.github/workflows/registry-retention.yml`)
prunes builds older than 45 days every Sunday, keeping the 10 most recent plus
`latest` and every `stable-*` tag. Rolling back further than that means
rebuilding from the tag instead. (It never actually ran before 2026-11-16: it
targeted the owner as an organization and failed every week; a manual dispatch
is a dry run by default.)

Separately, the `cleanup` job in `.github/workflows/deploy.yml` runs
`docker image prune -af` on the Hetzner box itself **before** every deploy
pulls — it starts as soon as the workflow does, alongside `test`/`frontend`/
`container-healthcheck`, and `deploy` waits for it to finish before pulling.
That order is deliberate: it stops old locally-cached `sha-*` images (each
deploy pulls a new one and never removes the last) from filling the disk
right when the next pull needs the space, rather than tidying up after the
fact. This only touches the server's local image cache, not GHCR — a
rollback still works exactly as above, since `docker pull` fetches whatever
tag you ask for regardless of what's cached locally.

**From v276, the rollback scripts drain alert hand-offs first.** Before any
image or code rollback, `rollback_to.sh` and `rollback_code.sh` switch delivery
back to `python`, stop publishing plan events, and wait (up to 60 s, plus a 35 s
settle window) until no row is handed off to the dispatcher. An image older than
v276 knows neither the hand-off keys nor the nonces. Detail: [v276 alert dispatcher rollout](#v276-alert-dispatcher-rollout).

### Undoing the v264 host guardrails

`scripts/ops/rollback_to.sh` puts back the image and the database only. The
v264 steps that live outside the image are undone by hand, each on its own:

| Change | Blast radius | Rollback |
|---|---|---|
| housekeeping deletes | `exports/`, rotated telemetry, `market_fetch_counts` rows | regenerable outputs; telemetry archives are kept 6 months, deploy markers permanently (`data/telemetry/deploys.jsonl.gz`); the dry run is recorded first |
| telemetry rotation | admin release windows, soak reports | readers use `telemetry_rows`; the previous image reads only the live file (older months then missing from its views, no data lost) |
| memory limits | an OOM kill restarts one container | remove the `mem_limit`/`mem_reservation` lines from `docker-compose.yml`, `docker compose up -d` |
| logrotate / journald | host logs | the commands below |
| `/deploy` prune step | build cache only | revert the step in `deploy/deploy.sh` |
| legacy archive | loose legacy files | `tar -xzf backups/legacy/legacy-data-2026-12.tar.gz` from `/opt/swing-bot` |
| resource watch | ops posts only | delete `scripts/ops/resource_watch.py` from the checkout (the step goes silent) or revert it; `rm logs/resource_watch.state` re-arms it |

```bash
bash scripts/ops/ssh-hetzner.sh "rm /etc/logrotate.d/swing-bot"
bash scripts/ops/ssh-hetzner.sh "rm /etc/systemd/journald.conf.d/swing-bot.conf && systemctl restart systemd-journald"
```

### After every deploy or rollback: check the slash-command sync

`on_ready` syncs Discord's global slash-command set once per process start
(`swingbot/commands/scanning/loops.py`). A rejected sync is only a WARNING and
is never retried in-process, so look for it after each deploy and rollback:

```bash
bash scripts/ops/ssh-hetzner.sh "grep -i 'slash' /opt/swing-bot/logs/*.log | tail -5"
```

If it failed, the remedy depends on the image now running:

- **A v153-or-later image:** `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/resync_slash_commands.py"`
  (idempotent; HTTP-only login, leaves the running bot's session alone).
- **A rollback to a pre-v153 image:** that image has no resync script, so
  `docker compose restart bot` — `on_ready` re-syncs on every start. Clients
  may list the removed commands for up to an hour while Discord propagates.

## The refresher service (v201)

`refresher` is the admin's market refresher, a third container off the same
image (`python -m swingbot.refresher`). It runs as a process of its own so a
slow batch can neither hold the admin's gunicorn threads nor share a yfinance
download lock with the scan and the stop monitor. It fetches quotes,
quote-currency codes and FX pairs, stores them and NOTIFYs `market`; the admin
pages only read what it stored.

- A normal deploy starts it: `up -d --no-build --wait` creates it with the pulled
  image and the digest loop verifies it. No manual step, and `.env` needs no edit
  (`ADMIN_REFRESHER` defaults to `on`).
- Its first cycles after a migration-bearing deploy may log a missing-table error
  until the `alembic upgrade head` step runs; it retries on the next cadence and
  recovers by itself.
- Logs: `docker compose logs -f refresher`.
- The refresher runs quotes, FX pairs, the v205 FX snap, then the v208
  `benchmarks` step. It writes SPY, QQQ, ^IXIC and ^DJI daily bars to
  `benchmark_bars` for the Analytics Benchmark tab. During regular trading,
  it writes today's row every 5 minutes (`final = false`). After the close,
  it rewrites adjusted history since the first equity sample (`final = true`).
  The `benchmark_refresh` guard allows one completed refresh per session day,
  and a refresher that was down catches up in one cycle. The step skips while
  a scan runs, falls back to the `BENCHMARK_PROXY_SYMBOLS` ETFs when Yahoo is
  blank, and logs `benchmarks step failed` (swallowed) until `v208_001` is
  applied. With the refresher off, benchmark writes stop and the tab says
  "Benchmarks not updating".
- Health: the admin's `/system` page `refresher` line (`ok` / `stalled` / `off`).
- Kill switch: `python3 scripts/ops/env_set.py ADMIN_REFRESHER off`, then
  `docker compose restart admin refresher`. The admin pages go back to
  request-time fetching as before v201, and (from v204) Risk, Analytics,
  Calendar and the dashboard sparkline go back to request-time compute: their
  pre-v204 cost was 30 s+ page loads under load
  (`docs/superpowers/results/2026-10-29-v204-page-timing.md`, Before).
  `MARKETDATA_LAYER=off` does the same. The refresher process stays up, holds its
  lock and keeps beating, but fetches nothing and drains no queue; it picks a
  flip back to `on` up from `.env` within one poll tick, with no restart needed.
- `scripts/ops/rollback_to.sh` stops it with the other writers and starts it only
  when the target image has `swingbot.refresher`.

### v204: admin snapshots (`admin_snapshots`)

The refresher also builds the Risk, Analytics, Calendar and dashboard-sparkline
payloads in a snapshot worker thread and stores one row per key in
`admin_snapshots` (revision `v204_001`); those pages read the stored row and
never compute on the request.

- No manual step on deploy; the worker fills every key within a few cycles.
- Cadence and staleness (`.env`, hot-reloaded): `ADMIN_SNAPSHOT_REGULAR_S`,
  `ADMIN_SNAPSHOT_EXTENDED_S`, `ADMIN_SNAPSHOT_CLOSED_S` (rebuild interval per
  session), `ADMIN_SNAPSHOT_BUDGET_S` (a build past it is abandoned, its thread
  left to finish and its late write rejected unless newer),
  `ADMIN_STALE_SNAPSHOT_REGULAR_S`, `ADMIN_STALE_SNAPSHOT_EXTENDED_S`.
- It reads daily bars read-only from the `./market_data` mount; with that
  mount missing, Risk shows clusters/correlation unavailable rather than
  fetching.
- Check: `docker compose exec -T bot python -c "..."` over
  `select key, computed_at, stale_inputs from admin_snapshots`.

Rollback: an image-only rollback to a pre-v204 image is **not** safe once
`v204_001` is applied: that image does not know the revision, so `deploy.sh`
aborts before `up` with bot, admin and refresher stopped (§ Rolling back).
In this order: (1) with the writers stopped, run the downgrade from the
**v204** image: `docker compose run --rm --no-deps bot alembic downgrade v207_001`
(the revision `v204_001` revises). It drops only `admin_snapshots` (rebuilt
on roll-forward) and keeps `admin_users`; check `alembic history` first for
revisions stacked on top. (2) Then redeploy the previous image (§ Rolling back).
Rolling back past v207 as well is the v207 step below, run after this one.

### v205: daily FX rates (`fx_daily_rates`)

The admin converts money at one FX rate per currency pair per Berlin day,
stored in `fx_daily_rates` (revision `v205_001`). The refresher writes the
day's row from 08:00 Berlin by itself. Past days are filled once, by a
backfill, after the deploy that brings the revision:

1. Deploy as usual. `deploy.sh` runs `alembic upgrade head` after
   `up --wait`; until it has, the admin shows converted amounts as
   `fx_missing` and the refresher logs `fx snap failed` once per cycle. Both
   recover by themselves.
2. Check the revision:
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot alembic current"`
   prints `v205_001 (head)` or a later head.
3. Dry run:
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python scripts/ops/backfill_fx_daily_rates.py --dry-run"`.
   It prints `<PAIR> planned=<n>` per pair and the total, and writes nothing.
4. Backfill: the same command without `--dry-run`. It prints `written=<n>`.
   A re-run is safe (insert-if-absent) and prints `written=0`.

After changing `CURRENCY_SYMBOL` (the account currency), re-run steps 3-4:
the new account's pairs have no rows yet, so until the backfill runs, past
amounts show `fx_missing` while the refresher is on.

`snap` writes only the current Berlin day. A weekday it skips (no later bar yet:
a Yahoo gap, a holiday or a failed fetch) stays empty until the backfill runs;
a later snap never fills it.

The snap writes a day's row only once the bar behind it is final (its London
day ended). Expect the row later than 08:00 when the pair file was last
written before London midnight; it arrives on the cycle after the next refresh.

Rollback: an image-only rollback is **not** safe once `v207_001` is applied:
the previous image does not know that revision, so `deploy.sh` aborts before
`up` with bot, admin and refresher stopped (§ Rolling back). In this order:
(1) with the writers stopped, run the downgrade from the **v207** image:
`docker compose run --rm --no-deps bot alembic downgrade v197_001`
(the revision `v207_001` revises). This **drops `admin_users` and every
viewer account**, and also rolls back every later revision stacked on top of
`v207_001`, so check `alembic history` first. (2) Then redeploy the previous
image (§ Rolling back). Viewer accounts therefore do not survive a rollback;
re-create them on the Users tab after rolling forward. The other route is
`scripts/ops/rollback_to.sh` (point-in-time restore), which also discards
everything written since.

### v259: intraday trend gate (`intraday_trend_flips`, `intraday_trend_holds`)

Revision `v259_001` (down revision `v239_001`) creates two write-once tables.
`intraday_trend_flips` holds one row per confirmed change of SPY's intraday
trend, keyed `(session_date, flipped_at)`; `intraday_trend_holds` holds one
row per hold (mode `on`), would-hold (mode `shadow`) or release, keyed
`(session_date, ticker, direction, strategy, horizon, held_at)`. Both are
written only with `INSERT ... ON CONFLICT DO NOTHING`, never updated, never
backfilled, and raise no SSE events. Under `INTRADAY_TREND_MODE=off` nothing
is fetched and neither table is written.

Each scan pass reads Yahoo SPY 15-minute bars (one `yf_safe.download`, not
the 4-hour intraday cache), classifies the session, writes new flips and
enqueues at most three `intraday_trend` notices per session (a fourth flip
posts one "Choppy session" line, later flips nothing) in the v197 notify
queue (`manual_close_notify`), delivered to `DISCORD_CHANNEL_TRADES_SIMPLE_ID`
only. A blank simple-channel id leaves the event blocked
(`destination_unresolved`); there is no fallback channel.

| Flag | Production value | Set |
|---|---|---|
| `INTRADAY_TREND_MODE` | `shadow` (stamp, record, show, notify; **no plan held**) | explicitly in `.env` after the v259 deploy |
| `INTRADAY_TREND_LONG` | `false` | default; only Plan B's passed shot may change it |
| `INTRADAY_TREND_SHORT` | `false` | default; only Plan B's passed shot may change it |

After the deploy, through `mirror-prod`:
`python3 scripts/ops/env_set.py INTRADAY_TREND_MODE shadow` plus
`docker compose kill -s HUP bot`, then mirror and commit.

Shadow stamps count as evidence only while the Yahoo-vs-store agreement is at
least 95%: `python scripts/reports/intraday_vendor_agreement.py --json logs/intraday_vendor_agreement.json`.

**Read-back:**

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, flipped_at, from_state, to_state, spy_close FROM intraday_trend_flips ORDER BY flipped_at DESC LIMIT 10\""
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, held_at, ticker, direction, strategy, reason, mode FROM intraday_trend_holds ORDER BY held_at DESC LIMIT 20\""

**Rollback, in this order:**
1. Behaviour: `python3 scripts/ops/env_set.py INTRADAY_TREND_MODE off`, then `docker compose restart bot admin`. That means no fetch, no stamp, no row, no notice, no banner segment.
2. Schema: § Rolling back (`alembic downgrade v239_001` from the new image).
3. Queue: the previous image does not know the `intraday_trend` kind. After an image rollback check `SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc::text LIKE '%intraday_trend%'` and, if it is not `0`, ask before deleting those rows.

The tables stay after a behaviour rollback; dropping them is never needed to roll back.

### v239: bear-regime engine (`market_regime_days`)

Revision `v239_001` creates `market_regime_days`: one write-once row per NYSE
session, keyed by the session the label is **for** (`session_date` = D;
`last_bar_date` = the last completed SPY bar it read). The first scan pass of
a session that finds no row for D (any pass: scheduled scan, `!check`, admin
scan, SHORT lane) fetches SPY and ^VIX daily through `get_daily_data` (2y;
^VIX is yfinance only, SPY Alpaca first), labels D and runs
`INSERT … ON CONFLICT DO NOTHING`; every later pass reads the row. A label
from a stale SPY bar is not stored, so the next pass retries. A row is never
updated and nothing is backfilled. A confirmed state change (two sessions)
or a pullback day enqueues one `bear_regime` event in the v197 notify queue
(`manual_close_notify`), delivered as a plain status embed to
`DISCORD_CHANNEL_OPS_ID` (falls back to the trades channel), at most one per
session. The table raises no SSE events.

| Flag | Production value | Set |
|---|---|---|
| `BEAR_REGIME_MODE` | `shadow` (label, record, stamp, show; **no trade changes**) | explicitly in `.env` right after the v239 deploy |

Set on production 2026-11-26 (deploy `26e1090e`, bot 2.20.1) with
`python3 scripts/ops/env_set.py BEAR_REGIME_MODE shadow` plus
`docker compose kill -s HUP bot`; the value equals the code default.

**Read-back:**

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, last_bar_date, state, stress, pullback_trigger, spy_provider, vix_provider, computed_at FROM market_regime_days ORDER BY session_date DESC LIMIT 10\""

**Rollback, in this order:**
1. Behaviour: `python3 scripts/ops/env_set.py BEAR_REGIME_MODE off`, then `docker compose restart bot admin`. That means no fetch, no row, no `bear_regime` / `regime_action` key, no Trend line, no notice and no banner.
2. Schema: § Rolling back (`alembic downgrade <down_revision of v239_001>` from the new image; it was `v228_001` when planned).
3. Queue: the previous image does not know the `bear_regime` kind. After an image rollback check `SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc::text LIKE '%bear_regime%'` and, if it is not `0`, ask before deleting those rows.

The table stays after a behaviour rollback; dropping it is never needed to roll back.

### v209: market shock tables (`market_shock_state`, `market_shock_readings`)

The bot's scheduled `session_scan` takes one shock reading per pass while the
NYSE regular session is open (no holidays, stops at a half-day close) and steps
a NORMAL / SHOCK / RECOVERY state. That is about 390 / `SCAN_INTERVAL_MINUTES`
rows per full session in `market_shock_readings` and one row (`id = 1`) in
`market_shock_state`. `!check`, the recap, the admin-UI scan and the SHORT lane
read the stored label and never write. Neither table raises SSE events.
Every new plan carries `entry_context.shock_state`.

| Flag | Production value | Set |
|---|---|---|
| `MARKET_SHOCK_MODE` | `shadow` (measure, record, stamp; **no trade changes**) | explicitly in `.env` right after the v209 deploy (V209-13) |

**Retention.** `daily_recap` deletes readings older than
`SHOCK_READINGS_KEEP_DAYS` (180) in every mode. It skips the days the recap
does not run, and the delete is idempotent.

**Read-back:**

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT session_date, count(*), min(as_of), max(as_of), sum((state_after = 'SHOCK')::int) AS shock FROM market_shock_readings GROUP BY 1 ORDER BY 1 DESC LIMIT 5\""
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT label, since, session_date, last_reading_id, updated_at FROM market_shock_state\""

**Rollback, in this order:**
1. Behaviour: `python3 scripts/ops/env_set.py MARKET_SHOCK_MODE off`, then `docker compose restart bot`. That means no readings, no state writes and no `shock_state` key, as in bot 2.17.3.
2. Schema: § Rolling back (`alembic downgrade v204_001` from the new image; `v204_001` is the revision `v209_001` revises).
3. `scripts/ops/rollback_to.sh` (`--dry-run` first), only for damaged data.

The tables stay until a later spec retires the detector.

**v210: market-shock notice and tape badge.** No revision, no new setting:
a stepped pass that changes the market state enqueues one `market_shock`
event in the v197 notify queue (`manual_close_notify`), delivered as a plain
status embed to `DISCORD_CHANNEL_OPS_ID` (falls back to the trades channel);
`GET /api/v1/market/tape` carries a `shock` object and the shell tape shows
a NORMAL / SHOCK / RECOVERY badge at 640 px and wider; below 640 px the
phone header shows a SHOCK / RECOVERY pill instead. `MARKET_SHOCK_MODE=off`
silences both (no reading, no notice, `shock: null`). Rollback is image-only
(§ Rolling back): the previous image does not know the third queue kind, so
after a rollback check
`SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc::text LIKE '%market_shock%'`
and, if it is not `0`, ask before deleting those rows.

### v208: benchmark bars and open_notional

Revision `v208_001` adds `equity_samples.open_notional` / `open_notional_approx`
and the tables `benchmark_bars` (one row per index per NYSE session) and
`benchmark_refresh` (per-symbol "last full refresh" date) for the Analytics
Benchmark tab.

- **Bars fill by themselves.** The refresher's `benchmarks` step writes SPY,
  QQQ, ^IXIC and ^DJI after the first cycle past `alembic upgrade head`: a full
  adjusted-history rewrite since the first equity sample once per session
  day, and today's row every 5 minutes in session. Until the revision is
  applied it logs `benchmarks step failed` once per cycle and recovers. With
  `ADMIN_REFRESHER=off` the tab says "Benchmarks not updating -- refresher is
  off"; nothing else is needed.
- **Live samples carry `open_notional` from the deploy on** (the recorder
  writes it, `open_notional_approx = FALSE`).
- **History is filled once** by the backfill, in this order:
  1. dry run on the local replica (`/replicate-prod-db`, `alembic upgrade head`,
     `python scripts/data/backfill_equity_samples.py --open-notional`);
  2. dry run on production:
     `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/data/backfill_equity_samples.py --open-notional"`;
  3. PITR check: the newest `VERDICT ... PASS` in `logs/pitr_verify.log` is at most
     31 days old, and `scripts/ops/rollback_to.sh '<now UTC>' --dry-run` resolves;
  4. apply: the same command with `--apply`. It prints `open_notional: filled <n> rows ...`,
     touches only `open_notional`/`open_notional_approx`, and marks every row
     it fills `open_notional_approx = TRUE` (priced from daily closes). A re-run
     prints `would fill 0 rows`. Spot metals (XAUUSD/XAGUSD) are priced off the
     GC=F/SI=F bars.
- **Rollback of the backfill only** (recorder rows keep their values):

      docker compose exec -T db psql -U swingbot -d swingbot -c "UPDATE equity_samples SET open_notional = NULL, open_notional_approx = NULL WHERE open_notional_approx IS TRUE"

- **Rollback of v208:** (1) redeploy the previous image (see Rolling back); the
  old code never reads the new columns or tables. (2) Only to remove them,
  `docker compose exec -T bot alembic downgrade <the revision v208_001 revises>`
  (check `alembic history` first: it also rolls back every later revision).
  A bad backfill that the SQL above cannot undo: `scripts/ops/rollback_to.sh`
  to the second before the apply.

Run record: 2026-11-16 -- replica dry run skipped (production dry run gated
directly; first dry run before the spot-metal fix 767 of 1558 unpriced, after it
136); production dry run 1422 (131 backfill, 1291 live, 136 unpriced = 9.6%,
over the plan's 5% gate, accepted by the partner); PITR verdict 2026-11-01 PASS;
applied 1422 rows at about 2026-11-16 10:50 UTC (T0 10:48:23); equity-column
fingerprint unchanged (1706 rows, md5 6d8dab22...); re-run `would fill 0 rows`;
bars 2026-07-06 to 2026-11-13, 0 proxy rows; API `ok`, 6 series, approx share
62.8%; recorder check ok (2026-11-16 17:40 UTC: 35 new live samples, all with open_notional and approx FALSE).

## Accessing the admin UI

The admin UI runs on port `1234` (or `$ADMIN_PORT`), published on
`127.0.0.1` only. **UFW does not protect it:** Docker-published ports bypass
UFW, so until 2026-10-23 a bare `1234:1234` mapping served the login page over
plain HTTP to the whole internet. The loopback binding in `docker-compose.yml`
(pinned by `tests/db/test_compose.py`) is what keeps it closed. Production
traffic arrives through the Cloudflare Tunnel (`http://admin:1234` on the
compose network); by hand, reach it via SSH tunnel:

```bash
# On your local machine:
ssh -L 1234:localhost:1234 deploy@167.233.26.185 -N
# Then open http://localhost:1234 in your browser
```

To keep it open in the background: add `-f` to the ssh command.

Do not expose the port publicly — `ufw allow 1234/tcp` would not even be
the switch (see above). If a public hostname is needed without the tunnel, put
nginx in front with TLS — see `deploy/nginx.conf.example`.

A third option needing no open port at all: [CLOUDFLARE_TUNNEL.md](CLOUDFLARE_TUNNEL.md)
gives the admin UI a real public hostname via a Cloudflare Tunnel
(`docker-compose.yml`'s `cloudflared` service, off by default behind the
`tunnel` Compose profile).

## PostgreSQL (the only store)

The `db` service (`postgres:18-alpine`, built with pgBackRest) keeps its data in
the `pgdata` volume. The port is deliberately unpublished; reach it with
`docker compose exec db psql -U swingbot -d swingbot`.

Every trading and operational store is a Postgres table; there is no JSON copy,
no per-store stage and no import step. Only `analytics_snapshot.json`,
`scan_snapshots.json`, `scan_telemetry.jsonl` and `.env` remain files.

- **Schema.** `deploy/deploy.sh` runs `docker compose exec -T bot alembic upgrade
  head` after `up --wait` (the bot never migrates at startup); run it by hand only
  for an out-of-band fix. A shape change is an Alembic revision
  (`docs/claude/schema-evolution.md`).
- **Write failures.** A database write failure at issuance pauses scanning
  (`StoreWriteHalt`); fix the database, then unpause from the admin UI.
- **Editing `.env`.** `python3 scripts/ops/env_set.py KEY value` edits it in
  place and snapshots it; `sed -i` leaves the containers reading the old inode
  (`docs/claude/known-traps.md`, "Editing production `.env` with `sed -i`").

### Lifecycle notification queue (v197)

`deploy.sh` stops bot and admin, migrates with the new image, then starts them. Legacy queue rows, if any, stay blocked for the audited retarget. Never roll back by image alone: see `LIFECYCLE_NOTIFICATIONS.md` (Rollout prerequisites, Rollback).

### Point-in-time rollback

`scripts/ops/rollback_to.sh "<UTC timestamp>"` (run on the VM as root) restores
the whole bot to one second within the last 30 days: Postgres (pgBackRest
PITR), `market_data/` (restic), `.env` (`backups/env`) and the bot and db images
(`backups/deploys.jsonl`). It starts with scanning **paused**; unpause from the
admin UI. Not rolled back, by design: Discord messages already posted, logs,
telemetry, caches. Always rehearse first:

```bash
bash scripts/ops/ssh-hetzner.sh "scripts/ops/rollback_to.sh '2026-10-14 13:05:00' --dry-run"
```

`--dry-run` prints the artifacts the target resolves to and refuses an
unrestorable target. Run it again without `--dry-run` to roll back.

A point-in-time rollback restores the images of that moment under the compose
file already on the VM. Before v148 the admin image runs `app.run`, from v148
on it runs gunicorn; both start from compose's `python admin_ui.py`, so no
compose edit is needed either way (see "Rolling back").

The script ends with a `REMINDER (v184)` line. If the restored image predates
v184 while the `monitor` key survived the restore, clear the key with the
command in "Rolling back". When the key is absent, that command changes
nothing, so it is safe to run whenever in doubt.

**Backups.** Installed by `scripts/ops/install_pitr_crons.sh` (idempotent):

| Cron (VM time) | Script | What |
|---|---|---|
| `30 2 * * *` | `pitr_backup.sh` | pgBackRest full on Sundays, differential otherwise; prunes `.env` versions past 30 days |
| `7 * * * *` | `restic_hourly.sh` | hourly restic snapshot of `market_data/`, forgets past 30 days (snapshots tagged `stable` are kept) |
| `0 4 1 * *` | `pitr_verify.sh` | monthly proof both repositories are readable (`pgbackrest verify`, `restic check`) |
| `30 4 2 * *` | `pitr_drill.sh` | monthly restore drill under the restic lock: restores one second into a throwaway Postgres and checks it (see "The drill" below); skips when the VM is short of memory |
| `0 3 * * *` | `backup_db.sh` | nightly `pg_dump` into `data/backups/db/`, kept 90 days (second, day-level method) |

**Status files (v265).** Each backup job writes one line of JSON at the end of every run, atomically (temp file and `mv`), to `backups/status/<job>.json`: `{"job": ..., "finished": "<YYYY-MM-DDTHH:MM:SSZ>", "outcome": "ok|fail|skipped-memory", "detail": ...}`. Jobs: `backup_db` (the 03:00 cron run only; the PC pull's and `stable_snapshot.sh`'s runs pass `--source pull` and write nothing), `pitr_backup`, `restic_hourly`, `pitr_verify`, `pitr_drill`, `pc_pull` (written when a PC pull is verified). These files, never the logs (which rotate weekly), are what the backup freshness step below reads. A failed status write is a warning in the job's log and never changes its exit code.

**Liveness (v148).** Installed by `scripts/ops/install_heartbeat_watch_cron.sh` (idempotent). It is permanent and owned by the partner (ops):

| Cron (VM time) | Script | What |
|---|---|---|
| `*/5 * * * *` | `heartbeat_watch.sh` | reads the bot's last heartbeat (`bot_heartbeat.doc->>'timestamp'`, written only by the bot). When it is stale past max(15 min, 3 × `SCAN_INTERVAL_MINUTES`), or cannot be read, the script posts once to `OPS_ALERT_WEBHOOK_URL`, and once more on recovery. One verdict line per run goes to `logs/heartbeat_watch.log` (last 2000 lines kept), and the state goes to `logs/heartbeat_watch.state`. From v264 the same run ends with the resource step (below) |

`bash scripts/ops/heartbeat_watch.sh --test` forces one post, to check the webhook. `--dry-run --age <s>` prints the verdict for a given age without touching Postgres, the webhook or the state. With no webhook set, it logs and exits 0 and posts the incident once a URL is set. It dies with the VM: a monitor outside the VM would need its own spec.

**Backup freshness (v265).** The same five-minute `heartbeat_watch.sh` run has a backup step. At most once an hour (`last_eval` in its own state file `logs/backup_watch.state`, never `logs/heartbeat_watch.state`) it runs `scripts/ops/backup_watch.py` over the status files above and judges each item: Do not delete `logs/backup_watch.state`: an item that has never run (`unknown`) ages from the `first_seen` stored there, so deleting it restarts that item's 35-day clock.

| Item (status file) | Flagged when the last `ok` is older than |
|---|---|
| PC pull (`pc_pull.json`) | 7 days (168 h) |
| pg_dump, 03:00 cron (`backup_db.json`) | 26 h |
| pgBackRest (`pitr_backup.json`) | 26 h |
| restic (`restic_hourly.json`) | 3 h |
| monthly verify (`pitr_verify.json`) | 35 days |
| restore drill (`pitr_drill.json`) | 35 days |

An outcome `fail` is flagged at once. A `skipped-memory` drill, or a status file that is missing or unreadable (`unknown`), is judged from the last `ok` the watch saw (or the first time it saw the item) and flagged past the threshold. While an item is flagged it posts **one** notice per UTC day to `OPS_ALERT_WEBHOOK_URL` (`Backup STALE: ...` or `Backup FAILED: ...`; a PC pull notice adds the reason from `LAST_PC_PULL_FAILED` when that file is newer than `pc_pull.json`), and **one** `Backup RECOVERED: ...` line when it heals. A notice whose post failed (webhook set) is retried at the next hourly evaluation, not every 5 minutes: the run commits the state but holds that item back. With no `OPS_ALERT_WEBHOOK_URL` the log says `delivered=no-webhook` and the state is committed, so nothing repeats. Each evaluated run logs one line per item to `logs/heartbeat_watch.log`:

```text
2026-12-07T10:00:03Z backup restic_hourly verdict=ok age_h=0 action=none
2026-12-07T10:00:03Z backup pc_pull verdict=stale age_h=170 action=post delivered=yes
```

It never runs under `--dry-run` or `--test`, and it can never change the heartbeat verdict, either state file or the exit code. When `scripts/ops/emit_event.py` exists (v261), each notice and each recovery also emits a `backup.job` event on weekdays; nothing reads events for health. Rollback: revert `heartbeat_watch.sh`; status files are inert when nothing reads them.

**Resource watch (v264).** Each live `heartbeat_watch.sh` run ends with `resource_check`, every day, weekends included: `docker stats` for every container's memory against its limit (the `mem_limit` lines in `docker-compose.yml`), `df` for the disk holding `/opt/swing-bot`, and the age of `logs/housekeeping_status.json`. The decision is made by `scripts/ops/resource_watch.py`, stdlib only and run with host `python3`. Above 80 %, or with a status file older than 36 h, it posts one "Resource WARNING" per rise to `OPS_ALERT_WEBHOOK_URL`. When v261's `scripts/ops/emit_event.py` is present, it also writes one `error` event (`logger=host.resource`; the event writer drops weekend days, the webhook post does not). The notice resets below 70 % without posting: one `resource change target=... from=high to=ok` line goes to `logs/heartbeat_watch.log`. Before the first housekeeping run the status is `missing`, which is logged once and never posted. Per-target state is kept in `logs/resource_watch.state` (JSON) and advances only after a delivered post. Delete that file to re-arm every target. Dry runs and `--test` skip the step. The cadence is the existing `*/5`, not every minute: the hysteresis and the 36 h staleness need nothing finer.

**Admin memory and malloc arenas (2026-12-15).** The first recurring warning was the admin container at 86-96 % of its 1100m limit. It was not a leak: its live Python heap is ~230 MB under the production request mix, and the rest of its ~1 GB RSS was freed memory that glibc keeps in per-thread malloc arenas (default 8 per vCPU = 16, one per gunicorn thread; 13 arena heaps held ~500 MB). The image now sets `ENV MALLOC_ARENA_MAX=2` (Dockerfile runtime stage), so every container gets it. To check a container: `docker exec <name> env | grep MALLOC` and its worker's `RssAnon` in `/proc/<pid>/status`; a fresh admin worker should level off well under 750 MB (its `mem_reservation`). If it climbs again with the cap in place, look for live growth (an unbounded cache) before raising `mem_limit`.

**Host files (v264).** `deploy/host/logrotate-swing-bot` rotates `logs/restic.log`, `pitr_backup.log`, `pitr_verify.log`, `backup.log`, `*_cron.log` and `heartbeat_watch.log` weekly, keeping 8 compressed copies (`copytruncate`). `deploy/host/journald-swing-bot.conf` caps the journal at `SystemMaxUse=200M`. `deploy/hetzner-setup.sh` installs both on a new VM. On the running VM, install them after the deploy that ships them, through `mirror-prod`:

    bash scripts/ops/ssh-hetzner.sh "install -m 0644 /opt/swing-bot/deploy/host/logrotate-swing-bot /etc/logrotate.d/swing-bot && install -d -m 0755 /etc/systemd/journald.conf.d && install -m 0644 /opt/swing-bot/deploy/host/journald-swing-bot.conf /etc/systemd/journald.conf.d/swing-bot.conf && systemctl restart systemd-journald"
    bash scripts/ops/ssh-hetzner.sh "logrotate -d /etc/logrotate.d/swing-bot 2>&1 | tail -n 20; journalctl --disk-usage"

`logrotate -d` is a dry run: it must list the six patterns and print no `error:` line. Each deploy also runs `docker builder prune --keep-storage 1GB -f` after `docker image prune -f` (`deploy/deploy.sh`); a failure there only warns.

`backups/` layout: `pitr/` (pgBackRest repository, outside `pgdata`), `restic/`
(market-data repository), `env/` (one `.env` version per save) and
`deploys.jsonl` (one line per deploy: git sha, bot and db images).

**The drill (v116; monthly since v265).** `scripts/ops/pitr_drill.sh` writes a mark before and after a
target second, restores that second into the throwaway
`deploy/db/docker-compose.drill.yml` project (its `db` capped at `mem_limit: 512m`) and checks: the
marks, two content hashes (a trade record and the whole `signal_state` table), row counts of `trades`,
`plans` and `signal_state` pinned to the target second (`opened_at`, `created_at`, `updated_at <=
target`, so rows committed later in that second never cause a false FAIL), and `restic-spot`: one
`market_data` file restored from the latest restic snapshot and compared by sha256 with a live file
unchanged since that snapshot, or, when every file changed, with the snapshot's own recorded blob hash.
Cron runs it on the 2nd at 04:30 under the restic lock (Backups table). It runs unattended beside the live bot: its scratch Postgres is capped at 512 MB and the `MemAvailable` floor is the only guard, so a run inside an overnight 23/5 scan window is expected, not a fault. A run skipped by the lock or by memory writes no status file (memory writes `skipped-memory`), and the watch reports `STALE` daily from day 35: the response is the hand run below, not waiting for the next 2nd. It first reads `MemAvailable`
from `/proc/meminfo` and skips below 900 MB. A `trap` tears the scratch project down on every exit,
including a failure or a signal. Every run prints exactly one VERDICT (a `status write failed` or `ops notice` warning may follow it in
`logs/pitr_drill.log`, so read it with `grep ^VERDICT`):

```text
VERDICT 2027-01-02 target=2027-01-02 04:31:07+00 PASS
VERDICT 2027-01-02 target=2027-01-02 04:31:07+00 FAIL step=checks
VERDICT 2027-01-02 target=none SKIP memory avail_mb=742
```

`step=` names where it stopped: `memory`, `image`, `marks`, `target`, `archive`, `restore`,
`startup`, `checks` (one or more checks differed: `before-mark`, `after-mark`, `trade-hash`,
`state-hash`, `counts`, `restic-spot`), `counts`, `restic-spot`, `prune`, `teardown` (the scratch
project would not go down), `signal`. Exit codes: PASS 0, SKIP 0, FAIL 1. Each run writes
`backups/status/pitr_drill.json` (`ok`, `fail` or `skipped-memory`) and posts one notice to
`OPS_ALERT_WEBHOOK_URL`: `PITR drill PASSED`, `PITR drill FAILED at step ...` with the failed checks
(plus the `docker compose -p swingbot-drill down -v` command when teardown failed), or
`PITR drill SKIPPED`. Run it by hand under the same lock (a production action that writes the status
file and posts a notice: follow `mirror-prod`; the drill skips its own `tee` when its stdout is the
log):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && flock -n logs/restic.lock scripts/ops/pitr_drill.sh >> logs/pitr_drill.log 2>&1; grep '^VERDICT' logs/pitr_drill.log | tail -n 1"
```

When the lock is held, `flock -n` runs nothing and the tail shows the previous VERDICT: check its
date. Repeat the drill within 7 days before a revision that drops or renames a doc field on
production. Rollback of the cron: run `install_pitr_crons.sh` from the previous commit.

**`pg_dump` restore.** `scripts/ops/restore_db.sh <dump.sql.gz> <target-db>`
replays one into a throwaway database (no default target; `swingbot` needs
`--i-mean-it`); the record of that drill is `DB_RESTORE.md`.

**Off-VM copy and stable snapshots (v120).** Every backup above sits on this VM's own disk. `/backup-pull` (`scripts/ops/pull_backups.sh`, run from the dev machine's main tree) brings a verified rebuild-from-zero set (a fresh `pg_dump`, `.env`, `deploys.jsonl`, an incremental mirror of `market_data/`) into the gitignored `backups/` there; since v265 the Windows scheduled task `SwingBot backup pull` runs it daily (see "Scheduled pull (v265)" below), and `/backup-pull` still runs it by hand. `/stable-snapshot <note>` pins a known-good point for good: `backups/stable/<name>/` on the VM (dump, `.env`, deploy record, manifest), a restic snapshot tagged `stable`, and an annotated `stable-*` git tag; `scripts/ops/restore_stable.sh <name> --dry-run` shows what restoring it would do (a real run needs `--i-mean-it`). Both run as root through `ssh-hetzner.sh`; git on the VM runs as `deploy`. Drills and numbers: `DB_RESTORE.md`, section "Off-VM copy and stable snapshots (v120)".

**Scheduled pull (v265).** `scripts/ops/install_pull_task.ps1`, run once by the partner from the main checkout (`powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1`; `-WhatIf` prints the task XML and registers nothing), registers the Windows task `SwingBot backup pull`: daily at 09:00 local, a missed run starts as soon as the PC is on (`StartWhenAvailable`), only with a network, and only while the partner is logged on (`ssh-hetzner.sh` needs `wsl ssh`, which needs the logon session). It runs `scripts/ops/pull_backups.sh` through Git Bash and appends to `backups/pull_task.log` in the main checkout. This is the one recorded exception to "scheduled work runs on the VM" (`docs/claude/working-conventions.md`): a pull to the PC can only run on the PC. Every started pull tells the VM how it went: a verified pull writes `/opt/swing-bot/backups/LAST_PC_PULL` (`<iso> <bytes> <manifest sha256>`) and `backups/status/pc_pull.json`; a failed one writes `/opt/swing-bot/backups/LAST_PC_PULL_FAILED` (`<iso> <step>:rc=<n>`, step `stage`, `stream`, `verify`, `extract`, `finish` or `legacy`), which a later good pull leaves in place (the watch compares its stamp with `pc_pull.json`). A marker that cannot be written prints `pull_backups: WARNING could not record ...` and never changes the pull's exit code. The pull's own `backup_db.sh` run passes `--source pull` and writes no status, so the 09:00 pull never hides a dead 03:00 cron. v264's legacy archive (`backups/legacy/*.tar.gz` on the VM) is pulled once into the PC's `backups/legacy/<name>` with a `<name>.sha256` sidecar, outside the `--keep 10` rotation; the pull logs `legacy: none on VM`, `legacy: <name> already held` or `legacy: stored <name>`, and a legacy problem is a warning, never a failed pull. Two clocks watch the PC copy: the SessionStart `BACKUP` line warns when the last good pull is more than 7 whole days old (from day 8), the VM watch past 168 h, so the VM notice can come up to a day earlier. Only one pull runs at a time (`backups/.pull.lock` on the PC, taken over after three hours); a second start, scheduled or by hand, exits 2 `another pull is running`. A task stopped by its two-hour limit gets no exit trap: the next pull marks any `pulls/<stamp>` newer than the last good one `.FAILED`, and the VM's `backups/outbox/<stamp>` (a `.env` copy and a dump) is swept by the next stage after 120 minutes; a rerun in the same minute as a killed pull replaces that stamp's outbox folder. Rollback: `powershell -ExecutionPolicy Bypass -File scripts/ops/install_pull_task.ps1 -Uninstall`.

**Undoing an account reset (v189).** Clearing history (`!trades clear history`, `/trades-clear-history`, the admin "Clear history" action) is a full reset: it writes every closed trade, finished plan (with its stars, followers and notification claims) and balance-history point to `data/archives/account-reset-<UTC>.json` on the data volume, deletes them in one transaction, and reseeds the balance history with one point at the base balance, so the drawdown peak and the throttle restart there. It is refused while the kill switch is tripped unless forced (`force=true`, `!trades clear history force`), and it never releases the switch. To undo one, dry-run first: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python scripts/ops/restore_account_reset.py data/archives/<file>.json"`, check the counts, then rerun with `--apply`. The restore re-inserts the archived rows in one transaction, removes that reset's reseed point and adds the restored realized P&L to every balance point written since; it refuses when a later reset has run since (restore the newest archive first). Archives are git-ignored and are not in the nightly `pg_dump`: copy one off the VM by hand if it must outlive the VM.

## Useful one-liners on the server

```bash
ssh deploy@167.233.26.185

# View live bot logs
cd /opt/swing-bot && docker compose logs -f bot

# Restart just the bot (after .env change)
cd /opt/swing-bot && docker compose restart bot

# Run a manual on-demand deploy (same as CI does)
/opt/swing-bot/deploy/deploy.sh

# Check container status
cd /opt/swing-bot && docker compose ps

# Re-run the admin UI smoke test by hand (deploy.sh already runs this after
# every deploy -- see DOCKER.md's "Verifying a deploy actually works").
# --from-config reads credentials from the container's own config instead of
# the shell, which is what avoids a real bug: a password with a `$`,
# backtick or `!` gets mangled if sourced from .env on the command line instead.
cd /opt/swing-bot && docker compose exec -T admin python scripts/dev/smoke_spa.py --from-config
```

## Updating settings without a code deploy

You don't need to push code or redeploy just to change a setting —
that's exactly what the admin UI's Settings page and `!account`/
`!watchlist` commands are for (see [DOCKER.md](DOCKER.md)); most
settings hot-reload the bot in place via `SIGHUP`, no restart needed.
The CI pipeline above is for *code* changes.

### v171 market-data layer rollout

| Flag | Production value | Set |
|---|---|---|
| `MARKETDATA_LAYER` | `on` | 2026-10-29 (V171-38 day A; was `count` from 2026-10-20) |
| `DAILY_DELTA_FETCH` | `true` | 2026-10-30 18:19 UTC (V171-38 day B; read-back passed 2026-10-31: 75 CSV + 75 meta in `daily_alpaca`, no metals, 0 scan errors) |
| `PLAN_REBUILD_ENABLED` | `true` | 2026-10-31 (V171-38 day C; read-back passed 2026-11-03: 11 plans stamped, max quote age 3.44 s, 0 misses) |
| `TAPE_SHARED_ENABLED` | `true` | 2026-11-03 ~12:30 UTC (V171-38 day D, pre-open; four indices read back with prices; session read-back and 3-width screenshots pending) |

Success week: **skipped by the partner at close-out (2026-11-04); V171-39 never ran.** The report cron (21:15 UTC) and tape sampler (13:20 UTC) installed for 2026-11-04..11-10 stay on the VM, nobody reads them, and each removes itself after 2026-11-10 (`logs/v171_success_cron.log`, `logs/v171_tape_samples.jsonl`). Results: `docs/superpowers/results/2026-10-16-v171-success-week.md`.

Rollback order: (1) a flag off with `python3 scripts/ops/env_set.py <FLAG> off` (or `false`) plus `docker compose restart bot admin refresher`;
(2) the previous image per [Rolling back](#rolling-back);
(3) `scripts/ops/rollback_to.sh` with `--dry-run` first, only for damaged data.
The `v171_001` tables stay on every rollback.

### v245 analysis cache rollout

| Flag | Production value | Set |
|---|---|---|
| `ANALYSIS_CACHE` | `on` | 2026-11-25T16:15:54Z (V245-15; Phase B deployed 2026-11-25T15:15:52Z with `off`); on since 2026-12-04T09:14:24Z (V245-16); shadow mode removed 2026-12-08 (V245-17, bot 2.21.1); no `logs/analysis_cache_shadow.jsonl*` existed to delete |

The modes are now `off` and `on` only. V245-17 removed `shadow`, so a stale
`ANALYSIS_CACHE=shadow` (an old `.env` restored) runs as `off` and logs
`invalid ANALYSIS_CACHE`. The code default is `off`: an `.env` that loses the
key scans uncached. The soak below is history; its report reads rows that
nothing writes any more.

Soak (history): 5 trading days of `shadow` with zero diffs (`cache_diffs` in
`data/scan_telemetry.jsonl`, one JSON line per diff in
`logs/analysis_cache_shadow.jsonl`). The switch landed mid-session, so
2026-11-25 is a partial day; 2026-11-26 is Thanksgiving (closed) and 2026-11-27
a half session. The report counts a day only with compared tickers and only
after its 16:00 New York close. Read-only verdict:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --since 2026-11-25T16:15:54Z --first-full-day 2026-11-27" < scripts/perf/analysis_cache_soak_report.py`.
Pinned to the shadow switch, not `--since-deploy`: later deploys (v251's
volume-profile rewrite among them) land inside the soak and must not restart
it. The soak is no parity evidence for v251, because the shadow runs the new
function on both sides; v251's parity rests on its oracle test and the v245
golden.
Soak result: PASS on 2026-12-04 (counted 2026-11-27 and 2026-11-30 to
2026-12-03, 0 diffs).

Rollback (spec § Rollout step 6): before any watchlist growth,
`python3 scripts/ops/env_set.py ANALYSIS_CACHE off` plus
`docker compose kill -s HUP bot` is a full rollback (same alerts, slower
scans). After growth, switch `off` **and** have the partner shrink the
watchlist to the last size whose scan p90 was under 300 s without the cache
(`off` has not been timed since bot 2.20.6, so measure it; the older figure
was ~3.2 s per ticker). The bot keeps the removed tickers' open trades
monitored. Watchlist growth itself is not part of v245: it waits for
sub-project B (fetch path) and goes in steps, each held a full trading day
with scan p90 < 300 s.

## Event logging (v261)

Every container writes one JSON line per operational event to
`/opt/swing-bot/logs/events/events-YYYY-MM-DD.jsonl` (New York date; a bind
mount, so it survives restarts). It records scans, provider calls, refresher
jobs, alerts, exits, rate limits and backup results; the admin **System →
Events** tab and `scripts/ops/events_report.py [days]` read it. Nothing in it
reaches the database.

- **Kill switch:** `EVENTS_ENABLED` (default `true`). Set it `false` with
  `scripts/ops/env_set.py` and let the bot reload; emitting stops, readers keep
  working. Writes never raise, so a full disk cannot stop a scan.
- **Retention:** only the `bot` container prunes (10 days, once per New York
  date change). While the bot is down the directory is not pruned.
- **Volume:** roughly a few MB per weekday, dominated by `refresher.job` lines
  (every step each cycle) and provider calls. Check `du -sh logs/events` after the
  first weekday.
- **Refresher log:** the refresher now also writes `logs/refresher.log`
  (5 MB x 3), shown as the third source on the Logs tab.
- **Host cron:** `backup_db.sh` and `pitr_backup.sh` call
  `scripts/ops/emit_event.py` on the host's `python3`, which must be 3.10 or
  newer with tzdata. Failures are swallowed (`|| true`), so a missing
  `backup.job` line while the backup itself ran means the host python is the cause.
- **Rollback:** an older image ignores the extra compose variable and writes no
  events; `logs/events/` stays behind and is inert.

### v262 async market-data rollout

| Flag | Production value | Set |
|---|---|---|
| `MARKETDATA_ASYNC` | `on` | 2026-12-21T11:04:24Z (V262-25 phase C; shadow from 2026-12-10T20:32:25Z); deploy default `off` |
| `MARKET_DATA_REFRESH_BUDGET_SECONDS` | `180` | 2026-12-29T18:05:43Z (V262-25 phase D, was 120); deploy default `120` |

The release adds the image dependency `httpx[http2]` (one image for bot, admin
and refresher). `shadow` and `on` work only with `MARKETDATA_LAYER=on`
(production has it since 2026-10-29); otherwise the bot logs an ERROR and runs `off`.

1. **Shadow.** After the release is live: `python3 scripts/ops/env_set.py MARKETDATA_ASYNC shadow`
   plus `docker compose kill -s HUP bot` (hot-reloadable; never `sed -i`, see
   `known-traps.md`). The scan still serves from the sync path; the async path
   refetches the same symbols at tier 5 and logs differences to
   `logs/async_shadow.jsonl`, with per-scan counts in `async_diffs`
   (`data/scan_telemetry.jsonl`). A forced cold sample runs once per session at 15:00 ET.
2. **Soak verdict** after 5 full weekday sessions (read-only):
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/async_shadow_report.py --since <first full session>"`.
   Exit 0 `SWITCH`, 1 `EXTEND` (clean but under 200 fetched frame pairs or 200
   same-`quote_at` price pairs, or under 5 full sessions: keep soaking), 2 `FAIL`
   (any diff: fix, redeploy, restart the count with `--since`).
   Cache-bucket frame diffs (`fr.cdif`) are the cache's age against the vendor, not a failure.
   The price rule was narrowed on 2026-12-12 (spec amendment): count from `--since 2026-12-14`.
3. **On.** On `SWITCH`, through `mirror-prod`: `python3 scripts/ops/env_set.py MARKETDATA_ASYNC on`
   plus `docker compose kill -s HUP bot`, then record the timestamp in the table above.
   With the v263 release this also hands the 60 s stop monitor's quotes to `md_loop`
   (V263-20; spot metals keep the spawned worker), whatever `ALERT_EARLY_POST` and
   `STREAM_MONITOR` say. The shadow soak never measured that path: for the first
   sessions on `on`, watch the trade monitor's quote failures and tick time, and use
   the rollback below if they rise.
4. **Measure** goals 1-2 at 92 tickers: `phases_s` p50 of crawl + live_prices +
   enrichment from `data/scan_telemetry.jsonl`, and
   `docker compose exec -T bot python scripts/reports/alpaca_headroom.py --days 5`
   (Goal 2: Alpaca peak at most 50 % of 200/min, `budget.failed_open` = 0 in the
   event files). Then the partner grows the watchlist toward 150 in steps
   (spec § Rollout 3 lists what each step records and when it aborts).

Rollback during the soak and the first `on` weeks:
`python3 scripts/ops/env_set.py MARKETDATA_ASYNC off` plus `docker compose kill -s HUP bot`
(same scan on the sync path). After the release that deletes the sync branches
(V262-26 and V262-26b, at least 10 clean weekday sessions on `on`), only the previous image
rolls back ([Rolling back](#rolling-back)).

### v263 early alerts and stream monitor rollout

| Flag | Production value | Set |
|---|---|---|
| `ALERT_EARLY_POST` | `on` | 2026-12-12 15:00 UTC (V263-22; session 2026-12-14, verdict PASS by partner decision 2026-12-15) |
| `HEAT_EARLY_RESERVE_PCT` | `25` | default, never set in `.env` |
| `STREAM_MONITOR` | `on` | 2026-12-15 19:27 UTC (V263-23; session 2026-12-16; first `stream.up` 19:27:38 UTC, 8 symbols) |

One switch per weekday session, in order: `ALERT_EARLY_POST` (V263-22),
then `STREAM_MONITOR` (V263-23). Set and unset each through `mirror-prod`:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_EARLY_POST on && docker compose kill -s HUP bot"`.
Then update the row above and commit. Both switches are hot-reloadable. A scan
already running keeps the value it read at its start.

Session read-back (read-only):
- Latency: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --date <YYYY-MM-DD> --json"`
  gives `latency.signal_to_post_s` and `latency.touch_to_detect_s`.
- Alert clocks for one NY session (v273: read from the events file, never the shadow file):
  `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <YYYY-MM-DD> --previous <previous weekday>"`.
  The shadow end-of-scan set (`logs/early_post_shadow.jsonl`) is removed one
  release after the `ALERT_EARLY_POST` verdict (V263-24); the report stays.
- Early posting: the `ALERT_EARLY_POST` verdict and its numbers are in the
  v263 spec's `## Results`. The shadow end-of-scan set, its JSONL file and its
  report were removed by V263-24. Production file deleted 2026-12-15 (296 lines).

Rollback: `python3 scripts/ops/env_set.py <FLAG> off` plus
`docker compose kill -s HUP bot`. An `off` early-post scan is byte-identical
to the pre-v263 scan. An image rollback goes no further back than the v263
release: older images block the queue's `alert` rows as `malformed_payload`
(LIFECYCLE_NOTIFICATIONS.md § Rollback). Never set `STREAM_MONITOR=on` on a
dev instance in the hope that it connects. `PROCESS_ROLE` keeps it off there,
and Alpaca allows one stream socket per account.

### v273 simple-first alerts and chart render process rollout

| Flag | Default | Production value | Set |
|---|---|---|---|
| `ALERT_SIMPLE_FIRST` | `off` | `off` | 2026-12-23 17:30 UTC, V273-17 FAIL (on from 2026-12-21 15:19 UTC) |
| `CHART_RENDER_PROCESS` | `off` | `off` | with the v273 release (V273-16) |
| `ALERT_FULL_HOLD_S` | `120` | default, never set in `.env` | — |
| `CHART_RENDER_TIMEOUT_S` | `20` | default, never set in `.env` | — |

All four are `.env` keys (admin section "Scanning & Session"), hot-reloaded on SIGHUP.
`ALERT_SIMPLE_FIRST` is read once per scan, so a scan already running keeps
the order it started with. `CHART_RENDER_PROCESS` is read per render call.
`ALERT_SIMPLE_FIRST=on` needs `ALERT_EARLY_POST=on`; without it the bot
logs one warning per config load and posts as before. `ALERT_FULL_HOLD_S`
below `2 × CHART_RENDER_TIMEOUT_S + 30` is raised to `max(120, floor)` with
one warning naming the floor.

What each switch does:
- `ALERT_SIMPLE_FIRST=on`: once the plan is stored and the paper trade is
  logged, the simple alert posts to the simple-alerts channel (cooldown
  recorded there). The full alert with its chart follows silently from the
  same stored plan when the `alert-finisher` thread fills it. A full part
  not filled within `ALERT_FULL_HOLD_S` posts the plan's fallback embed
  without a chart (`fallback` on `alert.posted`).
- `CHART_RENDER_PROCESS=on`: alert charts render in one spawned worker
  process (bot container only) instead of the scan's threads. A render past
  `CHART_RENDER_TIMEOUT_S` (counted from the job's start) is killed, the pool
  is recreated, and that chart renders in-thread. After 3 failures in one
  scan the rest of that scan renders in-thread. A SIGHUP that turns the
  switch off shuts the worker down. The worker's RSS is on every
  `scan.finished` event (`render_worker_rss_mb`), beside `scan_workers`.

One switch per full NYSE weekday session, in order: `ALERT_SIMPLE_FIRST`
(V273-17), then `CHART_RENDER_PROCESS` (V273-18). Set and unset each through
`mirror-prod`, then update the row above and commit:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py ALERT_SIMPLE_FIRST on && docker compose kill -s HUP bot"`.
Read each session after 02:00 Berlin (20:00 New York), when the day's
events file is complete. The pass rules are pre-registered in the v273 spec
(§ Rollout). A session with fewer than 5 alerts is not judged, and the next
weekday is the session.

Session read-back (read-only):
- Config: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c \"import swingbot.config as c; print(c.ALERT_EARLY_POST, c.ALERT_SIMPLE_FIRST, c.CHART_RENDER_PROCESS, c.ALERT_FULL_HOLD_S, c.CHART_RENDER_TIMEOUT_S, c.SCAN_WORKERS)\""`.
- Clocks and rules: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/early_post_report.py --date <YYYY-MM-DD> --previous <previous weekday>"`.
- Rows still waiting for their full part:
  `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT count(*) FROM manual_close_notify WHERE delivered_at IS NULL AND doc->>'kind' = 'alert' AND doc->'payload'->>'full_pending' = 'true'\""`.

Rollback, in this order:
1. Both switches `off` first (`env_set.py` + `docker compose kill -s HUP bot`).
   New rows then go through the v263 two-phase path.
2. Wait until the pending-full count above is 0. That takes at most
   `ALERT_FULL_HOLD_S` after the last early scan.
3. Only then roll the code back with `scripts/ops/rollback_code.sh`
   (code-only, v220; `/rollback`) to a v263-or-newer image. Older images block
   `alert` rows (LIFECYCLE_NOTIFICATIONS.md § Rollback). A v263-era image that
   meets a leftover `full_pending` row posts its stored simple embed and the
   plan's fallback full embed without a chart: degraded, not lost. Step 2
   exists to avoid that.

### v266 session clock and RTH-only daily bars

From Sunday 2026-12-06 21:00 New York, US equities trade 23/5: day session
04:00-20:00, a pause 20:00-21:00, and an overnight session 21:00-04:00 whose
prints carry the next trading day's date. Two hot-reloaded switches
(section "Data Sources", both read per call):

| Flag | Values | Default | Production value | Set |
|---|---|---|---|---|
| `SESSION_MODEL` | `23x5` \| `rth` | `23x5` | `23x5` | 2026-12-13 09:53 UTC (V266-21) |
| `RTH_BAR_SOURCE` | `provider` \| `rebuild` | `provider` | `provider` | 2026-12-13 09:53 UTC (V266-21) |

A bad value falls back to the default, never to `off`.

**Phase knobs** (seconds, hot-reloaded). The refresher, the admin market
status and the admin price/snapshot staleness are keyed on the session phase
(`overnight`, `premarket`, `regular`, `afterhours`, `pause`, `closed`). The
regular and closed keys stay as they were; the 14 new keys:

| Key | Default | Meaning |
|---|---|---|
| `ADMIN_REFRESH_PREMARKET_S`, `ADMIN_REFRESH_AFTERHOURS_S`, `ADMIN_REFRESH_OVERNIGHT_S` | 300 | refresher quote cycle |
| `ADMIN_REFRESH_PAUSE_S` | 1800 | refresher quote cycle in the 20:00-21:00 pause |
| `ADMIN_STALE_PRICE_PREMARKET_S`, `ADMIN_STALE_PRICE_AFTERHOURS_S`, `ADMIN_STALE_PRICE_OVERNIGHT_S` | 900 | a price older than this is labelled stale and re-queued |
| `ADMIN_SNAPSHOT_PREMARKET_S`, `ADMIN_SNAPSHOT_AFTERHOURS_S`, `ADMIN_SNAPSHOT_OVERNIGHT_S` | 900 | snapshot rebuild interval |
| `ADMIN_SNAPSHOT_PAUSE_S` | 3600 | snapshot rebuild interval in the pause |
| `ADMIN_STALE_SNAPSHOT_PREMARKET_S`, `ADMIN_STALE_SNAPSHOT_AFTERHOURS_S`, `ADMIN_STALE_SNAPSHOT_OVERNIGHT_S` | 1800 | a snapshot older than this is labelled stale |

The defaults equal the old `*_EXTENDED_S` values (the pause takes the
`*_CLOSED_S` cadence and, like `closed`, has no staleness), so nothing
changes outside the new night window. The four `*_EXTENDED_S` keys now serve
only a caller passing the three-state `extended`. Under `SESSION_MODEL=rth`
the phase is never `overnight` or `pause`, so those keys go unused.

**Kill switch 1, the clock: `SESSION_MODEL=rth`.** Use it if the exchanges
slip the launch or the night cadence misbehaves. 20:00-04:00 reads `closed`
again: the refresher cadence, the admin `phase` and staleness, and the
Alpaca price verdict go back to today's three-state behaviour. It never
touches bars.

**Kill switch 2, the bars: `RTH_BAR_SOURCE=rebuild`.** Use it if the RTH
guard holds bars after launch (V266-22 decides). The Alpaca provider then
builds daily bars from 30-minute bins: Open, High, Low from the regular
session, Volume over 04:00-20:00, Close = the provider's daily close when it
lies inside that range, else the 16:00 bin's Open (logged at INFO as
`rth rebuild <ticker>: close_approx on <N> day(s), last <date>`). They are
written under basis `alpaca-rth` to `market_data/daily_alpaca_rth/`, a cache
of their own. What `rebuild` costs:

- **30-minute bins on every daily request.** Each daily fetch, the short
  delta window included, reads 48 rows per symbol per day instead of one, so
  far fewer symbols fit one request (`alpaca_provider.rows_per_symbol`).
- **A cold cache.** The switch logs `full refetch (basis-switch)` once per
  symbol and refetches `DEFAULT_HISTORY_PERIOD` (10 years: about
  80,000-115,000 rows, 8-12 pages per symbol). A symbol whose batch misses
  is served from yfinance for that call and retried, so the `alpaca-rth`
  cache may take a few scan cycles to fill.
- **The Alpaca rate-limit tier is unchecked.** v266 never measured the
  requests per minute a full `rebuild` refetch makes against the account's
  tier. After the switch, watch the bot log for Alpaca errors and the
  Fallback column on System → Providers.

Switching back to `provider` finds the `alpaca-all` files in
`market_data/daily_alpaca/` untouched (no second refetch). The
`daily_alpaca_rth/` folder can stay; never copy files between the two.

**Flipping either switch** (from the laptop, through the wrapper; mirror the
VM `.env` change into the repo per `mirror-prod`):

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py SESSION_MODEL rth && docker compose kill -s HUP bot"
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py RTH_BAR_SOURCE rebuild && docker compose kill -s HUP bot"

Per container: the **bot** (scan, stop monitor, daily-bar writes) applies a
change only on that SIGHUP; check `SIGHUP reload complete -- 1 setting(s) changed`
in its log. The **admin** re-reads `.env` when its mtime changes, on its next
request. The **refresher** compares the `.env` signature on every inner tick.
Neither needs a restart. `env_set.py` edits the bind-mounted `.env` in place;
never `sed -i` it (known-traps).

**The RTH guard** screens each new `alpaca-all` daily bar against 30-minute
bins before it is written. Its log lines (bot log):
`rth_guard mismatch <ticker> <date> <Fields>` (WARNING: a field moved by
prints outside 04:00-20:00 and Yahoo's bar does not agree; that bar and every
later bar of the write are held and retried next cycle),
`rth_guard confirmed <ticker> <date> <Fields>` (INFO: would have been held, but
Yahoo's bar agrees, so it is kept), `rth_guard unexplained <ticker> <date> <Fields>`
(INFO: logged and counted, never held; the SIP basis makes a few of these
normal, see known-traps), and
`rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written`.
From two missing sessions on, the ops channel gets one "daily history has
missing days" notice per ticker, and one when it is complete again.
Both totals are cumulative columns on the `refresher_heartbeat` row
(`rth_guard_mismatches`, `rth_guard_unexplained`) and show on System →
Providers as "Daily-bar guard". Read-only check:
`bash scripts/ops/ssh-hetzner.sh "grep -h 'rth_guard' /opt/swing-bot/logs/*.log | tail -20"`.

### v267 23h plan lifecycle rollout

Deploy after v266 has run at least one trading day with its bar measurement
recorded (spec § Rollout). All four settings hot-reload
(`python3 scripts/ops/env_set.py <KEY> <value>` plus `docker compose kill -s HUP bot`);
none is in `.env` until changed, so the defaults apply.

| Setting | Default | Effect |
|---|---|---|
| `EXT_ENTRIES` | `on` | new plans rest their entry limit and targets outside regular hours; `off` keeps entries and targets in regular hours, stops still rest 23h. Reaches only plans issued afterwards. |
| `EXT_PRINT_BAND_R` | `0.10` | how far outside the NBBO, in R, a print may sit and still count |
| `EXT_QUOTE_MAX_AGE_S` | `60` | oldest quote that lets a print count without a second confirming poll |
| `EXT_LOSS_STREAK` | `4` | consecutive outside-regular stop-outs that set the extended-hours brake |

Before the first overnight session after the deploy, if the spec's
`## Results` has no provider-check table yet, run it (read-only, during an
`overnight` phase):
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - AAPL SPY NVDA" < scripts/ops/overnight_feed_check.py`.

The brake: the Risk page's "Resting orders" panel shows it and clears it
(`POST /api/v1/risk/ext-brake`). Read-only check:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T db psql -U swingbot -d swingbot -c \"SELECT key, engaged, engaged_at, doc->>'reason' AS reason, doc->>'streak' AS streak FROM killswitch\""`.
The counterfactual table fills after each close
(`SELECT count(*) FROM plan_rth_cf`); the verdict is
`scripts/reports/rth_cf_verdict.py` (spec § 6), whose `--append` runs once,
at N = 100. The ledger file is baked into the image: run `--append` in a
checkout of this repo pointed at the production database, never inside the
container (its filesystem is reset by a restart, which would reset the
duplicate-id guard that keeps the comparison one-shot), then commit the new
ledger row and the spec's `## Results` figures. Until a new image ships, the
Insights tab "23h vs RTH" recomputes and shows the decisive verdict on every
request once N reaches 100.

Rollback order: (1) `EXT_ENTRIES off` plus SIGHUP (resting plans keep their
stamp; stops still rest 23h); (2) `SESSION_MODEL=rth` (v266) for the old
regular-hours model of fills and exits. It does **not** switch off the heat
rejection at issue: `issue_gate.issue_rejection` ignores the session model on
every issue path, so if resting plans starve issuance, only the previous image
(3) removes it; (3) the previous image per
[Rolling back](#rolling-back), downgrading past v267 first.

### v276 alert dispatcher rollout

Discord delivery of `notify_queue` rows can move from the bot to the Java
service `alert-dispatcher`, through Kafka (spec
`docs/superpowers/specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md`).
Three compose services in profile `dispatcher` carry it: `kafka` (KRaft, one
node, volume `kafkadata`), `kafka-init` (creates the six topics, then exits)
and `alert-dispatcher`. The release deploys with the profile **off**, so
`deploy.sh` pulls `ALERT_DISPATCHER_IMAGE` but starts nothing new until step 1.
`deploy.sh` exits 1 if the profile names `dispatcher` without the secret or the
image, and also when the dispatcher fails to start, after it has pinned the app.
CI's bot deploy waits for the `alert-dispatcher` job but does not require it. When
that job fails or is skipped, `ALERT_DISPATCHER_IMAGE` arrives empty and
`deploy.sh` keeps the pin in `.env`: with the profile on, the previous dispatcher
image keeps running beside the new bot (fix the job and deploy again); with no pin
yet, a profile-on deploy exits 1 before anything is stopped.

| Setting | Values | Default | Production value | Set |
|---|---|---|---|---|
| `COMPOSE_PROFILES` | add `dispatcher` | `tunnel` | — | — (step 1) |
| `ALERT_SIGNING_SECRET` | 64 hex chars | empty | set, never printed | — (step 1) |
| `PLAN_EVENTS_PUBLISH` / `PLAN_EVENTS_SINCE` | `off`/`on`; ISO-8601 with offset | `off`; empty | — | — (step 1) |
| `ALERT_SHADOW_CHANNEL_ID` / `ALERT_SHADOW_DISCORD_TOKEN` | test channel; test bot token | empty | — | — (step 2) |
| `ALERT_DELIVERY` | `python`/`shadow`/`java` | `python` | — | — (steps 2, 3) |
| `ALERT_HANDOFF_DEADLINE_S` / `ALERT_HELD_MAX_S` | 5-120 / 60-3600 | `20` / `300` | default | never set in `.env` |

The bot hot-reloads its keys through `docker compose kill -s HUP bot`. The
dispatcher reads `ALERT_SIGNING_SECRET`, `ALERT_SIGNING_SECRET_PREVIOUS` and
`ALERT_SHADOW_DISCORD_TOKEN` only when its container starts: after changing one,
run `docker compose up -d alert-dispatcher`. `COMPOSE_PROFILES` takes effect only
on a `docker compose` command (SIGHUP does nothing for it). `shadow`/`java` with no
`ALERT_SIGNING_SECRET` are refused (logged ERROR, treated as `python`), and so
is `PLAN_EVENTS_PUBLISH=on` without a valid `PLAN_EVENTS_SINCE`. Every change
goes through `mirror-prod`; after each step, fill its row above and commit.
The bare `env_set.py` and `docker compose` commands below run in a shell on the
VM, in `/opt/swing-bot`. Never put them inside the `ssh-hetzner.sh` wrapper's
double quotes: a `$(...)` there expands on this machine, so the secret would be
generated locally and passed on the command line.

**Step 0 — capacity pass A, admin memory, swap** (read-only, then one host change):
1. Pass A, from this machine, over a full NY session (14:30-21:00 UTC):
   `python scripts/ops/capacity_sample.py --pass A --out logs/v276-capacity-A-<date>.jsonl --until 21:00`
   (started at 14:25 UTC; a restart resumes into the same file). In US summer
   time (EDT) the session is 13:30-20:00 UTC: start at 13:25, `--until 20:00`.
2. Admin memory fix live? `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin printenv MALLOC_ARENA_MAX"` must print `2`. If it does not, that fix ships as its own change first.
3. Swap file, through `mirror-prod`:
   `bash scripts/ops/ssh-hetzner.sh "fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile && echo '/swapfile none swap sw 0 0' >> /etc/fstab && echo 'vm.swappiness=10' > /etc/sysctl.d/99-swappiness.conf && sysctl -p /etc/sysctl.d/99-swappiness.conf"`.
   Check with `swapon --show` and `cat /proc/sys/vm/swappiness` (`10`). Record the date here.

**Step 1a — Postgres is the last thing the kernel kills** (before the dispatcher
is turned on; partner, 2027-01-01). Add `oom_score_adj: -500` to the `db` service
in `docker-compose.yml`, with a test in `tests/db/test_compose.py`, commit, and
push to `main` outside 14:00-21:00 UTC on a trading day. Know before pushing:
- The deploy **recreates `swing-db`** once: every store is unavailable while
  Postgres restarts, and the bot may still be running at that moment.
- From then on `/rollback` **refuses every release whose `db` block lacks the
  line**, all pre-v276 releases included
  (`scripts/ops/rollback_checks.py` check 5).

After the deploy, `docker inspect --format '{{.HostConfig.OomScoreAdj}}' swing-db`
must print `-500`.

**Step 1 — services on, `python` delivery, events published:**
`python3 scripts/ops/env_set.py ALERT_SIGNING_SECRET "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"`
(the value is generated and written without being shown), then
`python3 scripts/ops/env_set.py COMPOSE_PROFILES tunnel,dispatcher`,
`docker compose up -d kafka kafka-init alert-dispatcher`, then
`PLAN_EVENTS_SINCE=<now, UTC ISO>` and `PLAN_EVENTS_PUBLISH=on` plus
`docker compose kill -s HUP bot`. Set the secret in the same change as the
profile: without it the dispatcher's health is DOWN. Over one full session run
pass B (`--pass B`), then judge it against pass A:
`python scripts/reports/capacity_gate.py --baseline logs/v276-capacity-A-<date>.jsonl --candidate logs/v276-capacity-B-<date>.jsonl`
(exit 0 PASS, 1 FAIL, 3 INCOMPLETE: re-run the pass). After the session, the
event stream:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/plan_events_check.py --json /app/logs/v276-events-check-<date>.json"`.
A FAIL from either rolls step 1 back (below) and goes to the partner with both
passes' numbers.

**Step 2 — `shadow`, at least five NY sessions including an open burst of ≥ 5 alerts in 5 minutes:**
set `ALERT_SHADOW_CHANNEL_ID` and `ALERT_SHADOW_DISCORD_TOKEN` (a separate, free
test application), `docker compose up -d alert-dispatcher`, then
`ALERT_DELIVERY=shadow` plus SIGHUP. Pass C on the first shadow session. Verdict:
`bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/alert_dispatcher_parity.py --since <switch time, UTC ISO> --json /app/logs/v276-parity.json"`.
`FAIL: ... (extend the shadow run)` means more sessions, not a miss. The parity
report must run within 7 days of `--since`. `--since` may be moved forward to
any time within the last 7 days (less 5 minutes), as long as the window from it
holds five sessions and one burst.

**Step 3 — `java`**, switched outside 09:00-10:30 ET on a trading day. Pass D
on the first session. Ten NY sessions with zero abandoned rows caused by the
relay or the dispatcher, zero delayed-banner posts, and the step-2 latency bars
on the live log (`events_report.py`'s `latency.signal_to_post_s`). The ops
channel pings at once for a held hand-off, warns for a row due and undelivered
for more than 3 minutes, and warns when the dispatcher's 5-minute hop p95 is
over 5 s, it saw a `rejected` result, or its stats endpoint is unreachable (each
rule at most once per 15 minutes).

**Signing secret rotation, in this order:** (1) set
`ALERT_SIGNING_SECRET_PREVIOUS` to the old secret and `ALERT_SIGNING_SECRET` to
the new one, then `docker compose up -d alert-dispatcher` (it now accepts both);
(2) `docker compose kill -s HUP bot` (the bot signs with the new one); (3) after
one deploy, clear `ALERT_SIGNING_SECRET_PREVIOUS` and run
`docker compose up -d alert-dispatcher`.
Doing (2) before (1) rejects every alert into direct posting: safe, but noisy.

**Rollback.** Mode only: `ALERT_DELIVERY=python` plus SIGHUP. Rows already
handed off are not posted before their lease ends (deadline + 15 s), and then
post with the same nonces, so Discord returns the existing message instead of a
second one.

**Undoing step 1** (same image, data kept) is done by hand, never with
`rollback_to.sh` (it restores the database) or `rollback_code.sh` (it switches
code). On the VM, in `/opt/swing-bot`, with the bot running:

    python3 scripts/ops/env_set.py ALERT_DELIVERY python
    python3 scripts/ops/env_set.py PLAN_EVENTS_PUBLISH off
    docker compose kill -s HUP bot
    docker compose exec -T bot python - --timeout 60 < scripts/ops/drain_alert_handoffs.py
    docker compose --profile dispatcher stop alert-dispatcher kafka
    python3 scripts/ops/env_set.py COMPOSE_PROFILES tunnel

The drain waits up to 60 s, plus a 35 s settle window. If it exits non-zero
(3: the rows still out are printed), stop there and do not stop the dispatcher.

**Image or data rollback:** `scripts/ops/rollback_to.sh` and
`scripts/ops/rollback_code.sh` drain first (`ALERT_DELIVERY=python`,
`PLAN_EVENTS_PUBLISH=off`, SIGHUP, then
`scripts/ops/drain_alert_handoffs.py` waits up to 60 s, plus a 35 s settle
window, for no undelivered handed-off row; exit 3 prints the rows still out and stops for the partner).
The wait is skipped when the dispatcher was never enabled. `DISPATCHER_DRAIN=skip`
skips it too, and only after the partner has read `notify_queue` (DB_RESTORE.md
§ Alert dispatcher drain (v276)).
They then stop `alert-dispatcher` and `kafka` with `bot admin refresher`.
`kafkadata` is kept. Then remove `dispatcher` from `COMPOSE_PROFILES`. Removing
the service for good is the manual sequence above, then the compose blocks deleted in a
commit.

## Not scheduled yet: the option-chain archive

`scripts/data/record_option_snapshots.py` is built and tested but **nothing runs
it** — not compose, not cron, not the bot loop — so `market_data/options/` is
still empty.

It is meant to run once daily near the US close, writing
`market_data/options/YYYY/MM/DD/SYMBOL.parquet` for a capped symbol set. It is
idempotent (re-running a date overwrites), a failed symbol is logged and
skipped, and nothing under `swingbot/` imports it — so it cannot affect the
live path. Roughly 0.5 GB/year at ~10 symbols.

The point of it is that yfinance keeps no option history: **every day it does
not run is a day that can never be recovered.** It gates nothing and improves
nothing today, which is exactly why it is easy to leave unscheduled
indefinitely. Design rationale in
`docs/superpowers/specs/implemented/2026-08-08-v17-market-context-and-level-lifecycle-design.md`
§8.

## Extending this to a staging server

Since the pipeline is just "SSH in, run a script", a second environment
is another server + another bootstrap run + a second set of
`HETZNER_*_STAGING` secrets and a second job (or a separate workflow
file) that deploys a different branch to it. Not set up by default here
to keep a single-server setup simple, but the pieces are all reusable.

## Troubleshooting

- **`sanity-check` fails in CI**: the error is a real Python import
  problem — the server was never touched. Fix it locally, confirm
  `pip install -r requirements.txt` then the same `python -c "..."`
  import block from `.github/workflows/deploy.yml` works, and push again.
- **`deploy` job fails to connect**: double check `HETZNER_HOST` (just
  the IP, no `ssh://` prefix), that the `deploy` user's *public* key is
  in `/home/deploy/.ssh/authorized_keys` on the server (the bootstrap
  script does this automatically), and that you pasted the matching
  *private* key completely into `HETZNER_SSH_KEY`.
- **Deploy succeeds but the bot doesn't come up**: SSH in and check
  `docker compose logs bot` — almost always a `.env` problem (missing
  token, bad channel ID) rather than a deploy problem, since the image
  itself was already started and smoke-tested in CI before it shipped.
- **`docker pull` fails with `denied` / `unauthorized`**: the server's
  GHCR login has expired or was never done. Re-run the `docker login
  ghcr.io` from step 4 with a `read:packages` PAT. Note a PAT belonging to
  someone without access to the package fails the same way.
- **The UI is stale but the API is current**: this was the anonymous-volume
  bug, and it cannot recur — nothing on the host mounts over the image's
  code any more, and `deploy.sh` fails the deploy if either container is
  not running the digest it just pulled. If you see it, check that nobody
  has re-added a `.:/app` mount to `docker-compose.yml`.

**`.env` ownership.** `deploy.sh` runs as the `deploy` user and rewrites `/opt/swing-bot/.env` in
place (it pins both image tags). If an edit as `root` leaves the file `root:root`, the deploy's
pin step fails with `PermissionError` after the containers are already up. Keep it
`deploy:deploy` (`chown deploy:deploy /opt/swing-bot/.env`). `env_set.py` keeps the owner, because
it rewrites in place.

**Remote commands through `ssh-hetzner.sh`.** The wrapper runs `wsl ssh "<cmd>"`, so `$(...)` and
`$VAR` inside the quoted command expand on the dev machine, not the VM. Pipe a script on stdin
(`... "bash -s" < script.sh`) whenever the command needs the VM's own values.

**Running the Reports workspace's reports (v146, v147).** The live trade book is on this VM, so
both report scripts run here, inside the bot container, and write `/opt/swing-bot/data/reports/`.
`data/` is bind-mounted into both containers, so the admin shows a new result without a rebuild
or a restart:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/<script>.py"
```

`<script>` is the v146 or v147 report script; each one's own spec names its arguments. The TRAIN
half of each report is a backtest produced on the dev machine. Upload its JSONL inputs first, over
ssh stdin (never `scp`, never another key path):

```bash
bash scripts/ops/ssh-hetzner.sh "mkdir -p /opt/swing-bot/data/reports/inputs"
bash scripts/ops/ssh-hetzner.sh "cat > /opt/swing-bot/data/reports/inputs/<file>" < <local file>
```

Each run overwrites its one result file; there is no history beyond the latest. A report that has
never run shows as "Not yet run" on the page, which is a state, not a fault. These runs are manual:
nothing schedules them.
