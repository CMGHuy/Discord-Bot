# v272 — Security hardening: blast radius, audit and rotation, auth layer

**Version:** ui 1.60.0 · bot 2.22.1
**Bump:** ui minor · bot patch — ui: the admin signs in in two steps (password, then a TOTP code), and Settings gains an API-token screen and a security-event log; a viewer sees no difference. bot: the containers run non-root and read-only, the bot resolves restart requests when it boots; no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted or traded changes; it buys a site that survives a hostile visitor holding a viewer account, nothing on `ExpR`
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer
**Status:** spec written 2026-12-11 on Opus (the Opus-authored rule is met); design approved in the brainstorm; panel applied 2026-12-11; plan not written. The plan carries three parts in order: A (blast radius), B (audit and rotation, production through `mirror-prod`), C (auth layer). This spec changes nothing on production; it only specifies.

## Why

The partner will show bomeo-capital.com (Flask admin + Angular SPA behind a Cloudflare tunnel on the
Hetzner VM) to a job interviewer who may try to break it. The interviewer gets a read-only viewer
account (v207). The site stays openly reachable: Cloudflare Access was offered and **rejected by the
partner**. Everything below must hold against an authenticated, hostile viewer and an anonymous
internet, with no edge gate in front. What an attacker finds today (verified 2026-12-11):

1. **One web bug is root on the VM.** The admin mounts the Docker socket (`docker-compose.yml:224`);
   `:ro` does not restrict API calls over a socket. Every container runs as root (no `USER` in
   `Dockerfile:65-110`, no `user:` in compose) with a writable root filesystem and default caps.
2. **The app connects to Postgres as the bootstrap superuser** (`POSTGRES_USER: swingbot`,
   `docker-compose.yml:60`; `.env.example:953`): one SQL injection is `COPY ... TO PROGRAM`.
3. **No browser hardening.** No CSP, HSTS, frame, nosniff, referrer or permissions header anywhere;
   the cookie sets only `SameSite=Lax` (`swingbot/admin/app.py:93`), lives 90 days (`app.py:84`);
   no `MAX_CONTENT_LENGTH`.
4. **One password is the whole admin.** `ADMIN_PASSWORD` is plaintext in `.env`, default `admin`
   (`app.py:58-59`, `docker-compose.yml:201`), a Settings field saved in plaintext
   (`swingbot/config.py:1173-1175`), only warned about (`config.py:2206`). No second factor. Basic
   auth works on every route, so a leaked password works from any script forever.
5. **The repo is public**, history included. The partner decided to make it private; that breaks
   GHCR pulls and the VM's own `git fetch` if done naively.
6. **No audit trail** beyond the settings diff (`settings_audit`, `helpers.py:177-191`).
7. **Availability.** One gunicorn worker with 16 threads (`deploy/gunicorn.conf.py:20-24`); only login
   is rate-limited, so a viewer looping heavy GETs or opening SSE streams can starve the partner's
   session (the v206 failure mode).

## Facts the design rests on (verified 2026-12-11)

- **Admin auth.** `credentials_match` is constant time (`app.py:204-213`); the session pins
  `_password_hash()`, an HMAC of `user:password` under the secret key (`app.py:126-145`), re-checked
  each request (`:157-160`); `resolve_principal` caches on `flask.g`. `POST /api/v1/session`
  (`api_v1/session.py:56-77`) calls `login_limiter.attempt_login` with one key and sets
  `session.permanent`.
- **Limiter.** 5 failures / 15 min (`login_limiter.py:33-34`), keyed on `CF-Connecting-IP`
  (`client_key`, `:95-98`), in memory, one worker; a success calls `succeed(key)` (`:127-145`).
- **Access.** `ADMIN_ONLY_PREFIXES` (`access.py:17-23`); viewers `GET`/`HEAD` only outside them plus
  two allow-listed reads; unknown role denied; **a request with no principal passes the hook**
  (`:63-72`) and `require_auth` then answers 401 or admits Basic. The hook is a `before_request` on
  `api_v1` (`api_v1/access_hook.py:20-25`).
- **Basic is read in four places:** `app.require_auth` (`app.py:233-256`), `api_v1/auth.py:44-57`,
  `api_v1/conditional.py:66-73` (`_principal`), and the SSE stream (`events/stream.py:83-90`,
  `:145`), which re-checks session streams each ping but never Basic ones.
- **Viewers already hash** with werkzeug `scrypt` and a dummy hash (`principals.py:20-51`).
- **Secret key** persisted at `data/admin_session_secret` (`helpers.py:267-300`).
- **The socket has two users:** `_restart_bot_container` (`helpers.py:309-316`, behind
  `POST /system/bot/restart`, `api_v1/system.py:492-511`) and the post-save SIGHUP
  `_hot_reload_bot_container` (`helpers.py:319-326`, `system.py:270`); `restart_available` is
  `docker_sdk is not None` (`system.py:114`); `docker==7.1.0` at `requirements.txt:90`. Without the
  socket, `config_watcher` polls `.env` mtime every 30 s (`commands/scanning/loops.py:404-417`).
- **Heartbeat writes are not free:** `merge` always refreshes `ts` (`repositories/heartbeat.py:22-27`)
  and every `bot_heartbeat` write raises the undebounced `bot` SSE event (`core/db/events.py:21`,
  `commands/scanning/monitor_liveness.py:36-38`).
- **Config overrides compose.** `load_dotenv(..., override=True)` (`config.py:2100`) means a compose
  `environment:` value is overwritten by the bind-mounted `.env`. Engines read `config.DATABASE_URL`
  (`core/db/engine.py:91`, `side_engine.py:115`, `notify.py:113`); Alembic too
  (`core/db/migrations/env.py:20`). `config.PROCESS_ROLE` names the container (`config.py:78`).
- **Compose.** Admin binds `127.0.0.1:1234` (`:229-230`); db unpublished; cloudflared pinned
  (`:318`, profile `:321`). `.env`/`.env.bak` are read-write in all three app services (`:160-161`,
  `:214-215`, `:280-281`). Only the refresher has `mem_limit` (`:266`). No `read_only`, `cap_drop`,
  `security_opt`, `pids_limit`.
- **Deploy.** `deploy.sh:195-213` stops the services and runs `alembic upgrade head` via
  `compose run bot`; `deploy.sh:245` runs it again via `compose exec bot`. `deploy.sh:61-62`
  `git fetch` + hard reset to `origin/main`; the VM checkout was cloned over HTTPS
  (`hetzner-setup.sh:28,74`). `scripts/ops/rollback_to.sh` redeploys an older image tag.
- **SPA.** One inline theme-boot `<script>` (`frontend/src/index.html:37-56`); a service worker
  (`frontend/angular.json:50`); unit tests run on Vitest via `ng test` (`frontend/package.json:9,42`).
- **VM and CI.** Deploy user in the `docker` group (`hetzner-setup.sh:57`); ufw OpenSSH only
  (`:88-89`). `deploy.yml:6-9` triggers on push to `main` and `workflow_dispatch`; no top-level
  `permissions:`; three SSH jobs (`hold`, `cleanup` at `:714-730` with `docker system df` and an image
  prune, `deploy`), each sending a multi-line script with exported env through `appleboy/ssh-action`.
- **Dependencies.** No `cryptography`, `pyotp` or QR library in `requirements.txt`.
- **Basic and `.env` password users in tests/scripts.** Fixture `auth` at `tests/admin/conftest.py:142`
  (~25 files). Basic in `test_api_v1_session.py`, `test_event_stream.py`, `test_login_limiter.py`,
  `test_viewer_*.py`, `test_admin_freshness.py`, `admin_perf/test_conditional.py`,
  `tests/scripts/test_admin_endpoint_timing.py`. `ADMIN_PASSWORD` read by `scripts/dev/smoke_spa.py`,
  `time_admin_routes.py`, `ui_screenshot_diff.py`, `guide_layout_check.py`,
  `scripts/ops/admin_browser_probe.py`, `admin_endpoint_timing.py`.

## Design

### Part A — Blast-radius reduction

**A1. No Docker socket in any container.**
- Delete the socket mount (`docker-compose.yml:218-224`), both helpers (`helpers.py:304-326`) and the
  `docker` pin once nothing imports it.
- `POST /api/v1/system/bot/restart` inserts a `bot_restart_requests` row (`id`, `requested_at`,
  `requested_by`, `ip`, `status`, `resolved_at`) and returns 202. `status` is `requested`,
  `completed`, `superseded_by_restart` or `expired`. At most one `requested` row (409); a 2-minute
  cooldown (429). Admin-only through the `/system` prefix.
- **Host watcher** `scripts/ops/restart_watcher.py`, a systemd service (`deploy/systemd/
  swing-restart-watcher.service`, poll 15 s), **not in a container**, as the deploy user. Through
  `docker exec swing-db psql -U restart_watcher` it reads the newest `requested` row; it accepts only
  an integer id above its last handled id, not older than 10 min; runs `docker compose restart bot`
  in `/opt/swing-bot`; logs to `logs/restart-watcher.log`. No row field reaches a shell.
- **Its own state table**, `restart_watcher_state` (singleton: `seen_at`, `last_handled_id`,
  `handled_at`): the watcher's role has `SELECT` on `bot_restart_requests` and `INSERT`/`UPDATE` on
  this table only. It is **not** in `core/db/events.py`'s NOTIFY map, so its 15 s stamp pushes no
  SSE event and never touches `bot_heartbeat`.
- **The bot resolves rows at boot:** a `requested` row whose id is `<= last_handled_id` becomes
  `completed`; any other `requested` row older than the boot (crash, deploy) becomes
  `superseded_by_restart`; a row still `requested` after 10 min reads `expired` (computed on read).
  The UI and C4's log show that outcome, never a guessed "completed".
- `restart_available` = `restart_watcher_state.seen_at` within 2 minutes.
- **Settings save no longer SIGHUPs**; its message says "applied within 30 seconds"; restart-only
  fields still offer the restart request.
- **Guard test** fails if `docker.sock` appears in compose or `swingbot/` imports `docker`.

**A2. Non-root, read-only containers.**
- `Dockerfile`: create `swingbot` uid/gid 10001 (no home, nologin) and end with `USER 10001:10001`.
- `bot`, `admin`, `refresher`: `read_only: true`, `tmpfs: [/tmp:size=256m]`, `cap_drop: [ALL]`,
  `security_opt: [no-new-privileges:true]`, `pids_limit: 256`, `mem_limit` (bot 1.5g, admin 768m,
  refresher keeps 1g; confirmed against read-only `docker stats` first, inside v264's soft limits).
  `MPLCONFIGDIR=/tmp/mpl`, `HOME=/tmp`.
- Writable mounts only `data/ logs/ exports/ market_data/` (owner `10001:<deploy gid>`, dirs `0770`,
  files `0660`) and, **for admin only**, `.env`/`.env.bak`/`backups/env`. Bot and refresher mount
  `.env` `:ro`. **`.env` and `.env.bak` are `10001:<deploy gid>` mode `0640`**: the admin writes as
  owner; host-side compose (`deploy.sh`, the watcher, `ssh-hetzner.sh`, `rollback_to.sh`, all as the
  deploy user) reads through the group, which `docker-compose.yml:62`'s `${POSTGRES_PASSWORD:?}`
  needs. `deploy.sh` and `hetzner-setup.sh` set owner and mode idempotently.
- db and cloudflared get `no-new-privileges`; db keeps exactly `CHOWN SETUID SETGID FOWNER
  DAC_OVERRIDE`; cloudflared already runs nonroot.
- **Guard test:** each app service has the five settings above; none has `privileged`,
  `network_mode: host`, `pid: host` or an unlisted host mount; the Dockerfile's last `USER` is numeric
  and non-zero.

**A3. Least-privilege Postgres roles.**
- New `config.py` Fields `DATABASE_URL_BOT`, `DATABASE_URL_ADMIN`, `DATABASE_URL_REFRESHER`,
  `MIGRATE_DATABASE_URL`; `config.DATABASE_URL` resolves per `PROCESS_ROLE`, falling back to the
  plain `DATABASE_URL`. Not compose `environment:` (overridden by `.env`, `config.py:2100`).
  `migrations/env.py` reads `MIGRATE_DATABASE_URL` explicitly. All are excluded from Settings.
- Roles: `swingbot` (owner, superuser) **only** for migrations; `swingbot_bot` (bot and refresher:
  DML on what they write, `SELECT` elsewhere); `swingbot_admin` (`SELECT` on what it reads, DML on
  what it writes, `INSERT`+`SELECT` only on `security_events`); `restart_watcher` (A1). None owns a
  table or has `CREATE`. The grant matrix is derived from the repositories each process imports and
  proven by running each suite under its role.
- **Order:** idempotent `deploy/db/roles.sql` runs as the owner **before** `alembic upgrade` at both
  call sites (`deploy.sh:202`, `:245`), and in the test-DB setup and the shared `swing-db` replica.
  Revisions grant on new tables guarded by role existence; `ALTER DEFAULT PRIVILEGES` covers the
  rest. Both migration call sites run under `MIGRATE_DATABASE_URL`.

**A4. Security headers, cookies, body size.** One `@app.after_request` in
`swingbot/admin/security_headers.py`, registered before the gzip hook:
- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline';
  img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; worker-src 'self';
  manifest-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src
  'none'`. The theme-boot script moves to `frontend/src/theme-boot.js`. `style-src 'unsafe-inline'`
  stays unless the **built** bundle proves `inlineCritical: false` + `ngCspNonce` remove the need.
  Third-party origins the build really loads are named, never `*`.
- `Strict-Transport-Security: max-age=31536000; includeSubDomains`; `X-Frame-Options: DENY`;
  `X-Content-Type-Options: nosniff`; `Referrer-Policy: no-referrer`; `Permissions-Policy: camera=(),
  microphone=(), geolocation=(), payment=(), usb=()`; `Cross-Origin-Opener-Policy: same-origin`;
  `Cache-Control: no-store` on `/api/`.
- `SESSION_COOKIE_HTTPONLY`; `SESSION_COOKIE_SECURE` from a Field `ADMIN_COOKIE_SECURE` (default
  true; false for plain-HTTP localhost, `app.py:85-92`); `MAX_CONTENT_LENGTH` 2 MB, 413 as JSON.

**A5. Request budget (availability).** `swingbot/admin/request_budget.py`, the limiter module's
pattern: a per-principal (anonymous: per IP) sliding budget on `/api/v1`, 429 + `Retry-After`; viewers
capped at 2 concurrent SSE streams of the broker's 8. Values come from a plan task that measures the
SPA's real polling per screen and sets the budget at a multiple of it. **Accepted risk:** a
distributed flood is out of scope (no WAF, see Not in this spec); one worker stays one worker.

### Part B — Audit and rotation (production, through `mirror-prod`)

Every VM, GitHub-setting or secret change runs under `mirror-prod` and is mirrored into the repo in
the same task; read-only checks use `bash scripts/ops/ssh-hetzner.sh`.

**B1. Secret scan.** `gitleaks detect --log-opts="--all"` (fallback `trufflehog git file://.`) over
every branch and tag of a fresh mirror clone. Findings table in `docs/security/2026-12-secret-scan.md`
(rule, file, first commit, live?, action). **Anything ever pushed is compromised and rotated in B5.**
No further history rewrite.

**B2. Repo private, in order:**
1. A **read-only deploy key** on the VM; `git remote set-url origin git@github.com:<owner>/<repo>.git`
   in `/opt/swing-bot`; `github.com` in `known_hosts` for every user that fetches (the CI
   `HETZNER_USER` in the `hold` job, the `ssh-hetzner.sh` user running `deploy.sh`). Test `git fetch`.
2. GHCR private; a fine-grained PAT with `read:packages` only, logged in as `deploy.sh:12-13`
   documents. Test `docker pull` of `SWING_BOT_IMAGE`, `SWING_BOT_DB_IMAGE` and an older tag
   `rollback_to.sh` would pull.
3. Flip the repo private; run one deploy end to end.
4. Secret scanning, push protection, Dependabot alerts and security updates on.
5. Docs pass: no doc quotes a token, password or laptop key path; `hetzner-setup.sh` clones over SSH.

**B3. VM read-only audit** (checklist in the same doc): `sshd -T` (`passwordauthentication no`,
`permitrootlogin no`/`prohibit-password`, pubkey on); `ufw status verbose`; fail2ban for sshd (install
if absent, mirrored into `hetzner-setup.sh`); `unattended-upgrades`; `ss -tlnp` shows only 22 and
`127.0.0.1:1234`; `docker` group members. The deploy user's docker membership stays, an accepted risk
narrowed by B4.

**B4. CI hardening.** Top-level `permissions: contents: read` in every workflow; jobs widen only what
they already use. The CI key's `authorized_keys` line gets `command="/usr/local/lib/swing-bot/
ci_entry.sh",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty`. `ci_entry.sh`
dispatches on `$SSH_ORIGINAL_COMMAND` to exactly three verbs: `hold-status`, `deploy <image> <db-image>`
(each matched against `^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$`), `cleanup`; anything else exits 1.
The three `appleboy/ssh-action` scripts in `deploy.yml` are rewritten **in the same task** to send
one verb line each, since the action sends the whole script as `SSH_ORIGINAL_COMMAND`. The installed
copy lives outside the checkout, so `deploy.sh:61-62`'s hard reset cannot swap it; the repo copy
(`deploy/ci_entry.sh`) is the source, installed by a `mirror-prod` step. If a bad entry locks CI out,
recovery is the human key through `ssh-hetzner.sh`, which has no forced command. Actions pinned by
SHA; no `pull_request_target`; no workflow runs on `pull_request` with secrets.

**B5. Ordered rotation,** one at a time, `.env` edited in place (never `sed -i`), `.env.bak` first;
checklist with dates in `docs/security/rotation.md`; `.env.example` and `hetzner-setup.sh` follow.

| # | Secret | Verify | Rollback |
|---|---|---|---|
| 1 | session secret | every session ends, admin and viewer sign in again; **2FA unaffected** (C2 key is separate) | restore the old file |
| 2 | Postgres passwords (owner, A3 roles) | `alembic current`, a bot tick, an admin page | `.env.bak`, `ALTER ROLE` back |
| 3 | `DISCORD_TOKEN` | Reset Token in the portal, paste in place, restart bot, one ops post | none: the old token dies at reset; the bot is offline between reset and restart |
| 4 | `CLOUDFLARE_TUNNEL_TOKEN` | site loads through the tunnel | old token until rotated at Cloudflare |
| 5 | Alpaca keys | one provider fetch | regenerate again |
| 6 | admin password → `ADMIN_PASSWORD_HASH` (after C1 deploys) | login + TOTP | `.env.bak` |
| 7 | `ADMIN_TOTP_KEY` (after C2) | `scripts/ops/rotate_totp_key.py` re-encrypts with old+new key; admin login + TOTP | keep the old key until verified, `.env.bak` |
| 8 | GHCR pull token | `docker pull` current tag | re-login |
| 9 | eToro keys, only if set | none called yet | n/a |

### Part C — Auth layer

**C1. Admin password hash.** `ADMIN_PASSWORD_HASH` (werkzeug `scrypt` as `principals.py:24`; no new
dependency) replaces `ADMIN_PASSWORD`. Username compared in constant time, then
`check_password_hash`; an unknown username checks `principals._dummy_hash()`. **`ADMIN_PASSWORD` leaves
the Settings schema** (`config.py:1173`), and `ADMIN_PASSWORD_HASH`, `ADMIN_TOTP_KEY` never join it:
Settings, import and export can neither show nor write them (a test asserts it); the `2206` warning
is replaced by C1's startup rule. The only write path is `scripts/ops/set_admin_password.py`
(`getpass` twice, in-place one-line rewrite, prints "ok"), run as
`docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py`, which works
even while the admin refuses to start (the check is in `admin_ui.py` startup, not the image).
**Production signal:** a new Field `ADMIN_ENV` (`production` default, `development` for local). In
production a missing hash, or one that verifies `admin`, refuses to start the admin with one log
line; the plaintext fallback is read **only** when `ADMIN_PASSWORD_HASH` is empty and `ADMIN_ENV` is
`development`, logging a deprecation warning each start, and is deleted next release. Cost: one
scrypt at start.

**C2. TOTP for the admin only.** Viewers stay password-only.
- `admin_totp` table: secret encrypted with Fernet keyed **only** by `ADMIN_TOTP_KEY` (a Field,
  excluded from Settings), independent of the session secret, so B5 row 1 never touches 2FA;
  `enrolled_at`, `last_used_step`. Missing key with 2FA enrolled: admin login 503, never password-only.
- **Libraries:** TOTP is stdlib `hmac`/`hashlib` (RFC 6238, ~15 lines, tested against the RFC
  vectors); QR is `segno` pinned exactly, rendered server-side to an SVG data URI; encryption pins
  `cryptography` exactly (manylinux wheel, no build deps; the Dockerfile `uv pip install` and CI's
  requirements install pick both up, and a test imports both).
- Enrolment in Settings → Security: QR shown once, confirmed by one valid code.
- Two-step login: a good admin password with TOTP enrolled returns `{"step": "totp"}` and a 5-minute
  signed pending marker, never a session; `POST /api/v1/session/totp` completes it. **A separate TOTP
  limiter**: new `login_limiter.attempt_totp`, a second `LoginLimiter` keyed on IP **and** on the
  account (5 / 15 min, lock on either); a good password never resets it, only a good code clears
  both keys. ±1 step; a step `<= last_used_step` is a replay and refused.
- 10 recovery codes, shown once, scrypt-hashed, single-use; regenerate or disable needs a fresh code.
  Lost device and codes: `scripts/ops/reset_admin_totp.py`, run like `set_admin_password.py`.

**C3. Scoped API tokens.**
- `api_tokens`: `id`, `name`, `prefix` (`sb_` + 8), `secret_hash` (sha256 of 32 random bytes),
  `scope` (`read|admin`), `created_by`, `created_at`, `expires_at` (default 30 d, max 365),
  `last_used_at` (written at most once a minute), `revoked_at`. Full token shown once.
- `Authorization: Bearer` is resolved in `resolve_principal`, so the access hook's default-deny
  applies. `read` → the viewer rule. `admin` → an **allow-list** `TOKEN_ADMIN_ALLOW` in `access.py`
  of (method, prefix) pairs; anything unlisted is denied, so tokens can never mint tokens, touch
  `/session`, 2FA, users or passwords.
- **Basic removed from all four readers** (`app.py:233-256`, `api_v1/auth.py:44-57`,
  `conditional.py:66-73`, `events/stream.py:83-90`). The SSE `_revalidator` gains a token branch:
  each ping re-checks the token id (not revoked, not expired) and closes the stream when it fails.
- Settings → Security lists, creates and revokes tokens (admin session only).
- **Migration:** fixture `auth` keeps its name and returns a Bearer header minted in the test DB, so
  the ~25 call sites stay; Basic and limiter-via-Basic tests (Facts list) are rewritten or deleted and
  replaced by one Basic-refused regression test. Minting needs `api_tokens`, so those tests need the
  DB (`/replicate-prod-db`) and the admin suite's DB-free share shrinks. The six `ADMIN_PASSWORD`
  scripts read `SWINGBOT_API_TOKEN` (browser scripts sign in with username, password and a TOTP from
  `ADMIN_TOTP_SEED_DEV` on a local instance only).

**C4. Security event log.** Append-only `security_events` (`ts`, `kind`, `principal`, `ip` from
`CF-Connecting-IP`, `outcome`, `detail` JSONB): login ok/fail/rate-limited, TOTP ok/fail,
recovery use, token create/first-use-per-hour/revoke, setting changes (keys only), restart requests
and their outcome. Never a secret. Append-only by A3's grants under `swingbot_admin`'s own URL.
Settings → System shows the last 50; retention joins v264's table at 365 days, pruned by the owner.

**C5. Sessions.** Admin 7 days sliding, viewers 30 days. One mechanism replaces `_password_hash()`
pinning: an `admin_session_epoch` in the DB, pinned into the session, bumped by every admin sign-in,
`set_admin_password.py` and `reset_admin_totp.py`. Read on the hot path through an in-process cache
(5 s TTL, cleared on a bump in the same process), so staleness is bounded at 5 s; the SSE revalidator
uses the same check. **Partner decision, default intended:** a new admin sign-in logs the admin's
other browsers out.

**C6. Frontend.** Login TOTP step and "use a recovery code" link; Settings → Security (2FA, codes,
tokens); System → Security log panel. Per `docs/claude/ui-design.md`: mobile, tablet and desktop
together, `inputmode="numeric"`, `autocomplete="one-time-code"`, tables collapse to cards with the
existing pager, empty states for no tokens / no events.

**Complexity.** Every function stays under 15 (`docs/claude/code-complexity.md`,
`scripts/dev/complexity_gate.py`); `session_create` is already branchy, so C1–C5 go through pure seams:
`verify_totp(secret, code, last_step)`, `resolve_bearer(header)`, `token_allowed(scope, method, path)`,
`issue_admin_session(...)`, `resolve_restart_rows(boot_at, last_handled_id)`.

### Final step — self-attack pass

`scripts/ops/self_attack.py` (Playwright + `requests`; credentials from `.env` inside the script,
never printed). **Local instance** (built from `.env` values, never `admin`/`admin`): every
state-changing route from `app.url_map` with a viewer session and a `read` token (expect 403), the
lockout and TOTP brute force, replay, skipped step 2, stale pending marker, Basic refused, 413, token
mint and 2FA routes with an `admin` token, and an availability probe (viewer loop and SSE stacking
until 429 while an admin request still answers). **Live site, read-only probes only:** header scan of
`/`, `/app/`, one API route, one asset; cookie flags; viewer GETs on every `ADMIN_ONLY_PREFIXES` route
(403); token-scope reads; then a cleanup check that `security_events` holds only the expected rows and
no store's row count moved. Results below, one row per probe.

## Decisions

1. **No socket, host watcher.** A socket proxy still sits on the container network; a row plus a host
   unit means the web tier can only ask. Cost: up to 15 s. The watcher's role limits mistakes, not the
   host (docker is root); its real guard is accepting only an integer id.
2. **The bot resolves rows; the watcher writes only its own table** — never `bot_heartbeat` (false
   liveness, SSE noise) and never a request's status.
3. **SIGHUP dropped:** the 30 s poll exists; a second channel is a second thing to secure.
4. **scrypt for the admin password** (viewers' library); argon2id buys nothing for one account.
5. **CSP keeps `style-src 'unsafe-inline'` until the build proves otherwise**; `script-src 'self'`
   closes the injection that matters.
6. **TOTP admin-only**; the viewer can do nothing worth a factor and must stay easy for the demo.
7. **TOTP key independent of the session secret** so either rotates alone.
8. **Tokens: sha256 hash, allow-list scope** — 256-bit secrets need no slow hash; a deny list fails open.
9. **Basic removed outright**, not flagged: it is the one path with no second factor.
10. **Rotate anything ever pushed**; private-from-now hides nothing already cloned.
11. **Mutating and brute-force probes never hit production**; the live pass is read-only.

## Error handling

- Watcher cannot reach db or compose fails: logs, `last_handled_id` unchanged, retries; the row
  ends `expired`; the UI points at `logs/restart-watcher.log`.
- A write to an unlisted path under `read_only`: fails loudly; A2's smoke run (three containers up,
  a scan tick, an admin save) catches it before deploy.
- A missing grant: the store's normal error path; the per-role suite runs find it first.
- Request budget exhausted: 429 with `Retry-After`; the SPA shows its existing retry state.

## Testing

Unit tests for every new behaviour, with empty and edge cases. New directories join one suite in
`tests/suites.toml` in the same commit. **DB tests are skipped in CI** (no `TEST_DATABASE_URL`), so
every DB-touching file runs locally against the shared `swing-db` replica after `/replicate-prod-db`.

- `tests/infra/test_compose_security.py` (infra suite): A1/A2 guards, Dockerfile `USER`.
- `tests/scripts/test_restart_watcher.py` (tooling): fresh valid id only; old, stale, repeated or
  non-integer input ignored; no row field shelled.
- `tests/admin/test_bot_restart_requests.py` (DB): create, 409, 429, viewer 403, `read` token 403,
  boot → `completed` vs `superseded_by_restart`, `expired`, empty list.
- `tests/db/test_role_grants.py` (DB): admin cannot DROP/ALTER or UPDATE/DELETE `security_events`;
  watcher reads nothing else; roles.sql idempotent; grants survive a fresh DB.
- `tests/admin/test_security_headers.py`: header contract on HTML, API, asset, 404, 413, 500;
  `no-store` on API only; cookie flags with `ADMIN_COOKIE_SECURE` both ways.
- `tests/admin/test_request_budget.py`: under budget passes, over budget 429 + `Retry-After`, SSE cap.
- `tests/admin/test_admin_password_hash.py`: hash ok/bad, dummy for unknown user, startup refuse
  (missing, `admin`) and allow paths per `ADMIN_ENV`, fallback only in development, Settings cannot
  read or write the three fields.
- `tests/admin/test_totp.py`: RFC 6238 vectors, ±1 step, replay; `test_totp_limiter.py`: IP and
  account lock, good password does not reset, good code does; `test_totp_login.py`: pending marker,
  expiry, 503 without key; `test_recovery_codes.py`; `test_rotate_totp_key.py`.
- `tests/admin/test_api_tokens.py`: scope, expiry, revoke, last-used throttle, SSE close on revoke;
  `test_token_route_classification.py`: walks `app.url_map` and fails when a mutating route is in
  neither the viewer rule nor `TOKEN_ADMIN_ALLOW`'s decided set (runs on every commit);
  `test_basic_refused.py` for all four readers.
- `tests/admin/test_security_events.py`: every kind written, no `detail` holds a submitted secret;
  `test_admin_session_epoch.py`: bump ends old sessions within the TTL, SSE too.
- `tests/hooks/test_workflow_security.py` (dev-setup): top-level `permissions`, no
  `pull_request_target`, SHA-pinned actions, SSH scripts are single verbs; `ci_entry.sh` verb table.
- **Frontend (Vitest, `cd frontend && npx ng test`):** `login-totp.spec.ts` (wrong code, 429 lockout
  message, expired pending marker returns to step 1, recovery-code path); `security-tab.spec.ts`
  (enrol QR once, codes shown once, empty tokens list, one-time token reveal, revoke confirm, mobile
  card view); `security-log-panel.spec.ts` (empty, 50 rows, mobile cards).
- Complexity: `complexity_gate.py` passes for every changed function.

## Blast radius and rollback

| Change | Could break | Rollback |
|---|---|---|
| A1 socket removal | restart button | `scripts/ops/rollback_to.sh <previous tag>` (restores helpers and the `docker` pin) **plus** the compose socket line, and `group_add: [<docker gid>]` if A2 has landed (uid 10001 cannot open the root:docker socket); `systemctl disable` the watcher |
| A2 non-root/read-only | an unlisted write; host ownership | per service: `user: "0"`, drop `read_only`; modes revert with `.env.bak` |
| A3 roles | a missing grant | set the role URLs empty (fallback to `DATABASE_URL`) |
| A4 CSP | a blocked asset blanks the SPA | one deploy as `Content-Security-Policy-Report-Only`, then enforce |
| A5 budget | SPA hits 429 | raise the Field values; budget off switch |
| B2 private repo | VM fetch, GHCR pull | tested before the flip; flipping back is one click |
| B4 forced command | CI deploy | human key via `ssh-hetzner.sh`, restore the `authorized_keys` backup |
| B5 rotation | one secret at a time | per row above |
| C1–C5 | admin locked out | `set_admin_password.py`, `reset_admin_totp.py` via `compose run` |

A2 and A3 deploy separately so a failure names its cause.

## Not in this spec

Cloudflare Access (rejected by the partner: the site stays open); Cloudflare WAF or rate rules; a
separate public showcase repo; SSO / OAuth; TOTP for viewers; WebAuthn; another history rewrite.

## Contradictions found

1. The socket serves restart **and** the post-save SIGHUP (Decision 3).
2. `.env` is writable in all three services, not admin only (A2).
3. The refresher already has `mem_limit: 1g`.
4. Viewers already use scrypt (C1 reuses it); `ADMIN_PASSWORD` is also a Settings field (C1 removes it).
5. The `auth` fixture is `tests/admin/conftest.py:142`; Basic has four readers, not two (C3).
6. Going private also breaks the VM's HTTPS `git fetch` (B2 step 1).
7. `deploy.yml` has no `pull_request` trigger; it lacks top-level `permissions:` (B4).
8. The app's DB user is a superuser, worse than "can DROP" (A3).
9. A read-only watcher cannot advance a row; the bot resolves rows, the watcher writes its own table.
10. `index.html` has an inline script (A4). 11. No crypto/TOTP/QR libraries exist yet (C2).
12. Compose `environment:` cannot carry role URLs: `.env` overrides it (A3).

## Parallelisation

- **Part A Group 1 (parallel):** A3, A4, A5 — disjoint files, no shared contract.
- **Sequential in A:** A1 after A3 (its table grants need the `restart_watcher` role); A2 after A1
  (both edit compose's admin block and the guard test, which asserts the socket is gone).
- **B after A:** B4 wraps `deploy.sh` and B5 rotates A3's role passwords; both change after A lands.
- **Inside B, a chain:** B1 decides what B5 rotates; B2 step 1–2 before the flip; B5 row by row.
  B3 may run beside B1.
- **C after B,** except B5 rows 6–7, which wait for C1 and C2 (they set C's variables). C1 → C2 →
  C5 (same `session.py` login path; the epoch rides C2's second step); C3 after C1 (same
  `require_auth`). C4's table and repository may run beside C1; its call sites land after the routes
  they log.
- **Frontend (parallel):** login step, Security tab, log panel — one tree each — after their endpoints.
- **Self-attack last:** it tests the deployed whole.

## Results

To be filled by the self-attack pass: one row per probe (probe, target local/live, request, expected,
observed, pass/fail), the secret-scan findings count, and the VM audit outcome.

## Panel review

- staff-engineer S1 (BLOCKING): A1 rollback was false; now `rollback_to.sh` + socket line + `group_add` -- applied
- staff-engineer S2 (BLOCKING): TOTP key derived from session secret; now `ADMIN_TOTP_KEY` only, own rotation row 7 -- applied
- staff-engineer S3: role URLs as compose env are overridden by `.env`; now config Fields per `PROCESS_ROLE` -- applied
- staff-engineer S4: roles must exist before migrations; both call sites named -- applied
- staff-engineer S5: three CI verbs, workflow scripts rewritten, install outside the checkout, recovery path -- applied
- staff-engineer S6: `.env` owner/group/mode and how the ops scripts run -- applied
- staff-engineer S7: watcher stamp moved to its own table, no NOTIFY -- applied
- staff-engineer S8: SSH remote, known_hosts, db image and rollback tags tested -- applied
- staff-engineer S9: Discord rotation order corrected -- applied
- staff-engineer S10: accepted-risk text plus A5 request budget and availability probe -- applied
- staff-engineer S11: mutating and brute-force probes local only; live pass read-only + cleanup check -- applied
- staff-engineer S12: `superseded_by_restart` vs `completed` from the watcher's handled id -- applied
- senior-engineer E1 (BLOCKING): four Basic readers named; Bearer SSE re-check and close -- applied
- senior-engineer E2 (BLOCKING): `ADMIN_PASSWORD` out of Settings; fallback rule precise -- applied
- senior-engineer E3 (BLOCKING): separate `attempt_totp` limiter, IP and account -- applied
- senior-engineer E4 (BLOCKING): stdlib TOTP, `segno` and `cryptography` pinned exactly -- applied
- senior-engineer E5 (BLOCKING): pure seams named, complexity doc and gate cited -- applied
- senior-engineer E6: fixture name kept, Basic tests and six scripts listed, DB cost stated -- applied
- senior-engineer E7: admin-token allow-list and `url_map` classification test -- applied
- senior-engineer E8: real test directories and suites; DB tests run locally -- applied
- senior-engineer E9: Vitest specs and cases named -- applied
- senior-engineer E10: `ADMIN_ENV` Field as the production signal; tests both paths -- applied
- senior-engineer E11: epoch replaces `_password_hash()` pinning, 5 s cache, partner decision flagged -- applied
- senior-engineer E12: length -- applied partially: under the 500-line cap by tightening Facts, Contradictions and Parallelisation; still above the ~20 KB aim because every finding added content and a spec is never split or compressed
