# v272 — Security hardening: blast radius, audit and rotation, auth layer

**Version:** ui 1.60.0 · bot 2.22.1
**Bump:** ui minor · bot patch — ui: the admin signs in in two steps (password, then a TOTP code), and Settings gains an API-token screen and a security-event log; a viewer sees no difference. bot: the containers run non-root and read-only, the bot marks restart requests complete when it boots; no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted or traded changes; it buys a site that survives a hostile visitor holding a viewer account, nothing on `ExpR`
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer
**Status:** spec written 2026-12-11 on Opus (the Opus-authored rule is met); design approved in the brainstorm; plan not written. The plan carries three parts in order: A (blast radius), B (audit and rotation, production through `mirror-prod`), C (auth layer). This spec changes nothing on production; it only specifies.

## Why

The partner will show bomeo-capital.com (Flask admin + Angular SPA behind a Cloudflare tunnel on
the Hetzner VM) to a job interviewer who may try to break it. The interviewer gets a read-only
viewer account (v207). The site stays openly reachable: Cloudflare Access was offered and
**rejected by the partner**. So everything below must hold against an authenticated, hostile
viewer and an anonymous internet, with no edge gate in front.

What an attacker finds today (verified 2026-12-11, see Facts):

1. **One web bug is root on the VM.** The admin container mounts the Docker socket
   (`docker-compose.yml:224`), and `:ro` does not restrict Docker API calls made over a socket.
   Any code execution or SSRF-to-socket in the admin process can start a privileged container
   that mounts `/`. Every container runs as root (no `USER` in `Dockerfile:65-110`, no `user:`
   in compose) with a writable root filesystem and full default capabilities.
2. **The app connects to Postgres as the superuser.** `POSTGRES_USER: swingbot`
   (`docker-compose.yml:60`) is the image's bootstrap superuser, and `DATABASE_URL` uses it
   (`.env.example:953`). One SQL injection is `COPY ... TO PROGRAM`, a shell in the db container.
3. **No browser hardening.** No CSP, HSTS, frame, nosniff, referrer or permissions header anywhere
   (`git grep` over Python and `frontend/src/index.html` finds none); the session cookie sets only
   `SameSite=Lax` (`swingbot/admin/app.py:93`), lives 90 days (`app.py:84`), and there is no
   `MAX_CONTENT_LENGTH`.
4. **One password is the whole admin.** `ADMIN_PASSWORD` is plaintext in `.env`, defaulting to
   `admin` (`app.py:58-59`, `docker-compose.yml:201`); `config.py:2206` only warns about the
   default. No second factor. Basic auth is accepted on every route (`app.py:233-256`,
   `api_v1/auth.py:44-57`), so a leaked password works from any script forever.
5. **The repo is public**, history included: anything ever committed (a token, the VM IP, an
   `.env` fragment) is readable. The partner decided to make it private; that has knock-ons
   (GHCR pulls, the VM's own `git fetch`) that break deploys if missed.
6. **No audit trail.** Login failures, setting changes and restarts leave no record a reviewer
   can show, except the settings diff (`settings_audit`, `helpers.py:177-191`).

## Facts the design rests on (verified 2026-12-11)

- **Admin auth.** `credentials_match` compares username and password with
  `hmac.compare_digest` (`app.py:204-213`). The session pins `_password_hash()`, an HMAC of
  `ADMIN_USERNAME:ADMIN_PASSWORD` under the secret key (`app.py:126-145`), so a password change
  ends old admin sessions; `_admin_session_valid` re-checks it each request (`app.py:157-160`).
  `principal_from_session` resolves admin or viewer (`app.py:162-185`); `resolve_principal`
  caches on `flask.g`. Login is `POST /api/v1/session` (`api_v1/session.py:56`), which sets
  `session.permanent = True`.
- **Limiter.** `login_limiter.py`: 5 failures per 15 min (`:33-34`) keyed on `CF-Connecting-IP`
  (`client_key`, `:95-98`), in memory, shared by all three credential checks; correct only
  because the admin runs one gunicorn worker (v148).
- **Access.** `access.py:17-23` lists `ADMIN_ONLY_PREFIXES` (`/system`, `/users`, `/jobs`,
  `/analytics/tuning`, `/versions`); a viewer may only `GET`/`HEAD` outside them plus two
  allow-listed system reads (`:28-31`); an unknown role is denied (`:63-72`). **A request with
  no principal passes the hook** (`check_access` returns True for `None`) and `require_auth` then
  answers 401 or admits a Basic admin. The hook is a `before_request` on the `api_v1` blueprint
  (`api_v1/access_hook.py:20-25`).
- **Viewers already hash.** `principals.py:20-51` uses werkzeug `scrypt` with a per-method dummy
  hash for unknown usernames; only the `.env` admin is plaintext.
- **Secret key.** `_load_or_create_secret_key` persists `data/admin_session_secret`
  (`helpers.py:267-300`).
- **The Docker socket has two users, not one.** `_restart_bot_container` (`helpers.py:309-316`,
  behind `POST /api/v1/system/bot/restart`, `api_v1/system.py:492-511`) and
  `_hot_reload_bot_container`, which sends SIGHUP after a settings save (`helpers.py:319-326`,
  called at `system.py:270`). Without the socket the bot's `config_watcher` already polls `.env`
  mtime every 30 s (`swingbot/commands/scanning/loops.py:404-417`). `restart_available` tells the
  UI whether to offer the button (`system.py:114`).
- **Compose.** Admin binds `127.0.0.1:${ADMIN_PORT:-1234}` (`:229-230`); db publishes no port;
  cloudflared is pinned (`:318`) under profile `tunnel` (`:321`). `.env` and `.env.bak` are
  bind-mounted read-write into **all three** app services (bot `:160-161`, admin `:214-215`,
  refresher `:280-281`); admin also mounts `backups/env` (`:216`). Limits today: bot `cpus 1.0`
  (`:118`), admin `cpu_shares` (`:193`), refresher `cpus 0.5` + `mem_limit 1g` (`:265-266`). No
  `read_only`, `cap_drop`, `security_opt`, `pids_limit` anywhere.
- **Migrations** run as the app's own `DATABASE_URL` inside the bot image
  (`deploy/deploy.sh:202`, `:245`).
- **SPA.** `frontend/src/index.html:37-56` holds one inline theme-boot `<script>`; the SPA
  registers a service worker (`frontend/angular.json:50`).
- **VM and CI.** `deploy/hetzner-setup.sh:57` puts the deploy user in the `docker` group (root
  equivalent); `:88-89` opens OpenSSH only. `.github/workflows/deploy.yml:6-9` triggers on push
  to `main` and `workflow_dispatch` only, has no top-level `permissions:`, and SSHes with
  `HETZNER_HOST/USER/SSH_KEY` (`:646-650`). The VM itself runs `git fetch origin main`
  (`deploy/deploy.sh:61`, and the `hold` job, `deploy.yml:~660`). `deploy.sh:12-13` already
  documents a read-only GHCR login for private packages.
- **Tests and scripts on Basic.** The `auth` fixture is `tests/admin/conftest.py:142`
  (`admin:admin` Basic); about 25 test files use it; `scripts/dev/smoke_spa.py` and
  `scripts/ops/admin_endpoint_timing.py` send Basic too.

## Design

### Part A — Blast-radius reduction

**A1. No Docker socket in any container.**
- Delete the socket mount (`docker-compose.yml:218-224`) and the `docker` pin from
  `requirements.txt` (`:80-90`) once nothing imports it.
- `POST /api/v1/system/bot/restart` inserts a `bot_restart_requests` row (`id`, `requested_at`,
  `requested_by` principal name, `ip`, `status` in `requested|completed|expired`,
  `completed_at`) and returns 202. At most one `requested` row at a time (409 otherwise); a
  2-minute cooldown after the last row (429). Admin-only, already covered by the `/system`
  prefix. The UI shows "Restart requested at hh:mm", then "Completed" or "Expired".
- **The bot marks completion.** On boot the bot sets every `requested` row older than its own
  start to `completed`. A row still `requested` after 10 minutes reads as `expired` (computed on
  read, no job).
- **Host-side watcher** `scripts/ops/restart_watcher.py` under a systemd unit
  (`deploy/systemd/swing-restart-watcher.{service,timer}` or a `Restart=always` service polling
  every 15 s), **not in a container**. It reads the newest `requested` row through
  `docker exec swing-db psql -U restart_watcher` (a role with `SELECT` on that one table), checks
  it (exists, not older than 10 min, id above the last one handled, kept in
  `/var/lib/swing-restart-watcher/last_id`), then runs `docker compose restart bot` in
  `/opt/swing-bot` and logs to `logs/restart-watcher.log`. It accepts nothing but the row id: no
  field of the row reaches a shell.
- **Settings save no longer SIGHUPs.** `_hot_reload_bot_container` goes; the save message says
  "applied within 30 seconds" (the existing `config_watcher` poll). Non-hot-reloadable fields
  still say "restart required" and offer the restart request.
- `restart_available` becomes "watcher heartbeat seen in the last 2 minutes": the watcher
  stamps a `restart_watcher_seen_at` field in `bot_heartbeat.doc` through `docker exec` as the
  owner role — the one write it makes, kept out of the restricted role on purpose.
- **Guard test:** `tests/infra/test_compose_security.py` fails if `docker.sock` appears in any
  service, and fails if `swingbot/` imports `docker`.

**A2. Non-root, read-only containers.**
- `Dockerfile`: `RUN groupadd -g 10001 swingbot && useradd -u 10001 -g 10001 -M -s
  /usr/sbin/nologin swingbot`, `chown` of `/app/data` etc. is not needed (bind mounts), then
  `USER 10001:10001` before `CMD`. Host dirs `data/ logs/ exports/ market_data/ backups/env` and
  `.env`/`.env.bak` are `chown 10001:10001` by `deploy.sh` (idempotent) and by
  `hetzner-setup.sh` on a fresh box.
- `bot`, `admin`, `refresher` each get `read_only: true`, `tmpfs: [/tmp:size=256m]`,
  `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `pids_limit: 256`, and a
  `mem_limit` (bot 1.5g, admin 768m, refresher keeps 1g). Values are starting points the plan
  confirms against `docker stats` on the VM (read-only) before setting them; v264's soft limits
  are respected, not doubled.
- Writable mounts only: `data/ logs/ exports/ market_data/`. `.env` and `.env.bak` stay
  read-write **for admin only**; bot and refresher mount them `:ro` (they only read and stat).
  matplotlib/fontconfig caches go to `/tmp` via `MPLCONFIGDIR=/tmp/mpl` and `HOME=/tmp`.
- The db and cloudflared services get `no-new-privileges` and `cap_drop` where their images
  allow (postgres needs `CHOWN`, `SETUID`, `SETGID`, `FOWNER`, `DAC_OVERRIDE`; the plan keeps
  exactly those). cloudflared already runs as nonroot in its image.
- **Guard test** (same file): every app service has `read_only: true`, `cap_drop: ALL`,
  `no-new-privileges`, a `pids_limit` and a `mem_limit`; none has `privileged`, `network_mode:
  host`, `pid: host` or a host-path mount outside the allowed list; the Dockerfile's last `USER`
  is numeric and not 0. CI's `compose-lint` job (`deploy.yml:225`) already runs `docker compose
  config`; the test parses the YAML so it also runs locally.

**A3. Least-privilege Postgres roles.**
- `swingbot` (superuser) stays the owner and is used **only** by `alembic upgrade head` in
  `deploy.sh` (a `MIGRATE_DATABASE_URL` the script passes to that one `docker compose run`).
- New login roles, created by an idempotent `deploy/db/roles.sql` that `deploy.sh` applies as
  the owner after migrations (roles are cluster objects, outside Alembic; the grants on new
  tables ride in each Alembic revision, per `docs/claude/schema-evolution.md`):
  `swingbot_bot` (DML on the tables the bot writes, `SELECT` elsewhere), `swingbot_admin`
  (`SELECT` broadly; DML only on the tables the admin writes; on `security_events` `INSERT` and
  `SELECT` only, never `UPDATE`/`DELETE`; no access to tables it never reads), `restart_watcher`
  (`SELECT` on `bot_restart_requests`). None is superuser, none owns a table, none has `CREATE`
  on the schema. The refresher uses `swingbot_bot`.
- The table-by-role grant matrix is derived in the plan from the repositories each process
  imports (`swingbot/core/db/repositories/`), then proven by running each suite under its role.
- `.env` gains `BOT_DATABASE_URL` and `ADMIN_DATABASE_URL`; the services pick theirs through
  `environment:` in compose. Rollback is pointing both back at the owner URL.

**A4. One security-header hook and cookie flags.**
- One `@app.after_request` in a new `swingbot/admin/security_headers.py`, registered in
  `app.py` before the gzip hook:
  - `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'
    'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self';
    worker-src 'self'; manifest-src 'self'; frame-ancestors 'none'; base-uri 'self';
    form-action 'self'; object-src 'none'`. The inline theme-boot script moves to
    `frontend/src/theme-boot.js` (served as an asset, loaded with a plain `<script src>`), so
    `script-src` needs no hash. `style-src 'unsafe-inline'` stays because Angular injects
    component styles at runtime and the critical-CSS inliner writes an `onload` swap; the plan
    checks the **built** bundle (`static/app/index.html`) and drops `'unsafe-inline'` if
    `inlineCritical: false` plus Angular's `ngCspNonce` makes it unnecessary. Any third-party
    origin the built bundle actually loads is listed by name, never `*`.
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains` (no `preload` until the
    partner decides); `X-Frame-Options: DENY`; `X-Content-Type-Options: nosniff`;
    `Referrer-Policy: no-referrer`; `Permissions-Policy: camera=(), microphone=(),
    geolocation=(), payment=(), usb=()`; `Cross-Origin-Opener-Policy: same-origin`.
  - `Cache-Control: no-store` on `/api/` responses (SSE included); hashed SPA assets keep their
    long cache.
- Cookies: `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SECURE` from a new
  `ADMIN_COOKIE_SECURE` (default `true`; `false` only for plain-HTTP localhost, which the comment
  at `app.py:85-92` exists for). `MAX_CONTENT_LENGTH = 2 MB` (the largest body today is a
  settings import); 413 is answered as JSON for `/api/`.
- A Flask 404/405/500 never echoes a stack trace (already true in production mode; the header
  test asserts it for a forced 500).

### Part B — Audit and rotation (production, through `mirror-prod`)

Every step that touches the VM, GitHub settings or a secret runs under the `mirror-prod`
skill and is mirrored into the repo (`.env.example`, `docs/deploy/`, `deploy/`) in the same
task. Read-only checks use `bash scripts/ops/ssh-hetzner.sh`.

**B1. Secret scan of all history.** `gitleaks detect --log-opts="--all"` (fallback: `trufflehog git
file://.`) over every branch and tag, run locally on a fresh mirror
clone. Findings go into a table in `docs/security/2026-12-secret-scan.md`: rule, file, first
commit, still-live (yes/no), action. **Any secret that was ever pushed counts as compromised
and is rotated in B5**, whatever the repo's visibility now. No further history rewrite (the
2026-12-05 rewrite already changed every hash; a second one buys nothing once the secret is
dead).

**B2. Repo private, with knock-ons, in this order:**
1. VM read access first: a **read-only deploy key** (GitHub repo deploy key, no write) on the
   VM for `git fetch` (`deploy.sh:61`, `hold` job); test `git fetch` before flipping.
2. GHCR: package visibility private; a fine-grained PAT with `read:packages` only, logged in on
   the VM as `deploy.sh:12-13` documents; test `docker pull` of the current tag.
3. Flip the repo to private. Re-run one deploy end to end.
4. Turn on secret scanning, push protection and Dependabot alerts plus security updates.
5. Light docs pass: the VM IP in `CLAUDE.md`/`AGENTS.md`/`docs/deploy/` stays (private repo)
   but no doc quotes a token, a key path on the laptop or a password.

**B3. VM read-only audit,** recorded as a checklist in the same doc: `sshd -T` shows
`passwordauthentication no`, `permitrootlogin no` (or `prohibit-password` with a note),
`pubkeyauthentication yes`; `ufw status verbose`; `fail2ban-client status sshd` (install if
absent, as a `mirror-prod` change mirrored into `hetzner-setup.sh`); `unattended-upgrades`
enabled; `ss -tlnp` shows only `22` and `127.0.0.1:1234` (db none); `docker` group members.
The deploy user's docker-group membership stays (CI needs it) and is recorded as an accepted
risk, narrowed by B4's forced command.

**B4. CI hardening.** Top-level `permissions: contents: read` in every workflow, jobs widening
only what they need (`packages: write` where they already have it). The deploy SSH key in
`authorized_keys` gets `command="/opt/swing-bot/deploy/ci_entry.sh",no-port-forwarding,
no-agent-forwarding,no-X11-forwarding,no-pty`; `ci_entry.sh` dispatches on
`$SSH_ORIGINAL_COMMAND` to exactly two verbs, `hold-status` and `deploy <sha>`, and refuses
anything else. Third-party actions pinned to a commit SHA. Deploy stays push-to-`main` only;
no `pull_request_target` anywhere (a test greps the workflows). Fork PRs cannot reach secrets
because no workflow runs on `pull_request` with secrets.

**B5. Ordered rotation,** one secret at a time, each with verify and rollback, `.env` edited in
place (never `sed -i`: the bind-mounted inode trap), `.env.bak` kept before each edit:

| # | Secret | Verify | Rollback |
|---|---|---|---|
| 1 | session secret (`data/admin_session_secret`) | all sessions end; admin and viewer sign in again | restore the old file |
| 2 | Postgres passwords (owner and the A3 roles) | `alembic current`, bot tick, admin page | restore `.env.bak`, `ALTER ROLE` back |
| 3 | `DISCORD_TOKEN` | bot online, one ops-channel post | none once reset in the portal: have the new token in `.env` before pressing reset |
| 4 | `CLOUDFLARE_TUNNEL_TOKEN` | site loads through the tunnel | old token until the tunnel's token is rotated |
| 5 | Alpaca keys | one provider fetch succeeds | regenerate again |
| 6 | admin password → `ADMIN_PASSWORD_HASH` (lands with C1) | login, 2FA enrol | restore `.env.bak` |
| 7 | GHCR pull token | `docker pull` current tag | re-login with the new PAT |
| 8 | eToro keys, only if set | none called yet | n/a |

A rotation checklist with dates lives in `docs/security/rotation.md`; `hetzner-setup.sh` and
`.env.example` are updated to the new variable names in the same task.

### Part C — Auth layer

**C1. Admin password hash.** `ADMIN_PASSWORD_HASH` (werkzeug `scrypt`, the method viewers use,
`principals.py:24` — no new dependency; argon2id was the alternative and buys nothing here)
replaces `ADMIN_PASSWORD`. `credentials_match` checks the username in constant time, then
`check_password_hash`; an unknown username checks against `principals._dummy_hash()` so timing
stays flat. `_password_hash()` pins the stored hash instead of the plaintext, keeping "a
password change ends admin sessions". `scripts/ops/set_admin_password.py` reads the new password
with `getpass` twice and rewrites the one line of `.env` in place, printing nothing but "ok".
At startup in production (`SWINGBOT_ENV=production` or the tunnel profile set), a missing hash
or one matching `admin` refuses to start the admin with a clear log line; `ADMIN_PASSWORD`
alone is honoured for one release with a loud warning, then removed.

**C2. TOTP for the admin only.** Viewers stay password-only.
- `admin_totp` table: encrypted secret (Fernet keyed by HKDF of the session secret plus a
  separate `ADMIN_TOTP_KEY` in `.env`, so a DB dump alone does not reveal it), `enrolled_at`,
  `last_used_step`. `pyotp` and `cryptography` (already a transitive dependency; the plan
  checks) are the libraries.
- Enrolment from Settings → Security: shows the QR once (rendered server-side to an SVG data
  URI, no third-party QR service), confirmed by one valid code before it takes effect.
- Two-step login: `POST /api/v1/session` with a good admin password and enrolled TOTP returns
  `{"step": "totp"}` and a short-lived (5 min) signed pending marker, never a session;
  `POST /api/v1/session/totp` completes it. The code is rate-limited by the same limiter keyed
  on IP **and** on the account (5 per 15 min), accepts ±1 step, and rejects a step at or below
  `last_used_step` (replay).
- 10 recovery codes, shown once, stored as scrypt hashes, each single-use; using one is a
  `security_events` row. Regenerating codes or disabling 2FA needs a fresh TOTP code.
- Lost device and codes: `scripts/ops/reset_admin_totp.py` on the VM (shell access is the
  stronger factor).

**C3. Scoped API tokens.**
- `api_tokens`: `id`, `name`, `prefix` (`sb_` + 8 chars, shown in lists), `secret_hash`
  (sha256 of a 32-byte random secret; high entropy needs no slow hash), `scope`
  (`read|admin`), `created_by`, `created_at`, `expires_at` (default 30 days, max 365),
  `last_used_at`, `revoked_at`. The full token `sb_<prefix>_<secret>` is shown once.
- `Authorization: Bearer` is resolved inside `resolve_principal`, so the existing access hook
  applies default-deny to it: scope `read` maps to the viewer rule, scope `admin` to the admin
  rule **minus** a token deny list: token create/revoke, `/session` mutation, 2FA enrol,
  disable and recovery routes, user and password routes. A token can never mint tokens or
  change 2FA. `last_used_at` is written at most once a minute per token.
- **Basic auth is removed** from `/api/v1/*` and from `app.require_auth`. The `auth` fixture
  becomes a Bearer token minted directly in the test DB; `smoke_spa.py` and
  `admin_endpoint_timing.py` read `SWINGBOT_API_TOKEN` from `.env`.
- Settings → Security lists tokens (name, prefix, scope, created, expires, last used), creates
  (name, scope, expiry) and revokes. Admin session only.

**C4. Security event log.** Append-only `security_events` (`ts`, `kind`, `principal`, `ip`
from `CF-Connecting-IP`, `outcome`, `detail` JSONB): login ok/fail, rate-limited, 2FA ok/fail,
recovery-code use, token create/use (first use per hour)/revoke, admin setting changes (keys
only, values never), restart requests. Never a password, code, token or secret. Append-only is
enforced by A3's grants, not by code discipline. Settings → System shows the last 50. Retention
joins v264's retention table at 365 days, pruned by the owner role.

**C5. Sessions.** Admin `PERMANENT_SESSION_LIFETIME` 7 days, sliding (refreshed on use);
viewers keep 30 days. A new admin session invalidates older ones: an `admin_session_epoch`
counter in the DB is pinned into the session and bumped at each admin sign-in.

**C6. Frontend.** Login gains the TOTP step and a "use a recovery code" link; Settings gains a
Security tab (2FA, recovery codes, tokens) and a Security log panel in System. All of it
follows `docs/claude/ui-design.md`: designed and checked at mobile, tablet and desktop
together, numeric `inputmode` and `autocomplete="one-time-code"` on the code field, token and
event tables collapse to cards on mobile with the existing pager, empty states for "no tokens"
and "no events yet". Every new component, store and service gets unit tests.

### Final step — self-attack pass

`scripts/ops/self_attack.py` (Playwright plus `requests`; credentials and the viewer's password
loaded from `.env` inside the script, never printed) against the live site after A, B and C
deploy: lockout (6 bad logins → 429); header scan of `/`, `/app/`, one API route, one asset;
cookie flags; with the viewer session, every `ADMIN_ONLY_PREFIXES` route and every
state-changing route (enumerated from `app.url_map`, not hand-listed) expecting 403; `read` and
revoked and expired tokens on admin routes; a token on token-mint and 2FA routes; TOTP bypass
(skip step 2, reuse a code, stale pending marker, brute force); Basic auth refused; oversized
body 413. Each result goes into Results below as pass/fail with the request that proved it.

## Decisions

1. **No socket, host watcher.** A socket proxy (tecnativa) would still sit in a container on
   the same network; a DB row plus a host unit means the web tier can only *ask*. Cost: up to
   15 s before a restart starts. The watcher's DB role is a convenience limit, not a security
   boundary (the host already holds root via docker); its real guard is that it takes only an
   integer id.
2. **Bot marks completion** so the watcher stays read-only, as approved; failure surfaces as
   `expired`, and the watcher's log says why.
3. **SIGHUP dropped, not reproduced.** The 30 s mtime poll already exists; a second channel
   is a second thing to secure.
4. **scrypt over argon2id** — same library viewers use, no new dependency, same strength
   class for a single admin.
5. **CSP keeps `style-src 'unsafe-inline'` until the build proves otherwise**; script injection
   is the threat that matters and `script-src 'self'` closes it.
6. **TOTP admin-only.** The viewer can do nothing worth a second factor; making the demo
   account harder to use costs the partner the demo.
7. **Tokens hashed with sha256**, not scrypt: 256-bit random secrets cannot be brute-forced,
   and every API call would otherwise pay a slow hash.
8. **Basic removed outright**, not kept behind a flag: a flag is a way back for the one
   credential path with no second factor.
9. **Rotate anything ever pushed**; private-from-now hides nothing already cloned.

## Error handling

- Watcher cannot reach the db or compose fails: logs, leaves `last_id` unchanged, retries next
  poll; the row turns `expired` after 10 min and the UI says "restart did not run, see
  logs/restart-watcher.log".
- Read-only filesystem write by a forgotten path: the process fails loudly at the write; A2's
  smoke run (all three containers up, one scan tick, one admin save) catches it before deploy.
- Missing `ADMIN_TOTP_KEY` with 2FA enrolled: admin login answers 503 "2FA key missing", never
  falls back to password-only.
- Role missing a grant: `permission denied` surfaces as the store's normal error path; the
  per-role suite run in A3 is what finds these first.

## Testing

Unit tests for every new behaviour, including empty and edge cases; frontend specs for every
new component. Named files are the plan's to finalise.

- `tests/infra/test_compose_security.py` — A1/A2 guards above; Dockerfile `USER` non-root.
- `tests/admin/test_security_headers.py` — header contract on HTML, API, asset, 404, 413, 500;
  `no-store` on API only; cookie `Secure`/`HttpOnly`/`SameSite` with the env switch both ways.
- `tests/admin/test_bot_restart_requests.py` — create, 409 when pending, 429 in cooldown,
  viewer 403, token-`read` 403, `expired` after 10 min, bot boot marks `completed`, empty list.
- `tests/ops/test_restart_watcher.py` — runs compose only for a fresh valid id; ignores old,
  stale, repeated or non-integer input; never shells a row field.
- `tests/db/test_role_grants.py` — `swingbot_admin` cannot `DROP`, `ALTER`, `UPDATE` or
  `DELETE` on `security_events`; `restart_watcher` cannot read any other table.
- `tests/admin/test_admin_password_hash.py`, `test_totp_login.py`,
  `test_recovery_codes.py`, `test_api_tokens.py`, `test_security_events.py`,
  `test_admin_session_epoch.py` — every rule in C1–C5, each refusal path, and that no event
  `detail` ever contains a submitted secret.
- `tests/hooks/test_workflow_security.py` — top-level `permissions`, no
  `pull_request_target`, actions pinned by SHA.
- New `tests/` directories join exactly one suite in `tests/suites.toml` in the same commit.
- A task touching the DB runs `/replicate-prod-db` first, in the shared `swing-db` container.

## Blast radius and rollback

| Change | Could break | Rollback |
|---|---|---|
| A1 socket removal | restart button | re-add the mount line; watcher unit `systemctl disable` |
| A2 non-root/read-only | a write to an unlisted path; host dir ownership | drop `USER` via compose `user: "0"`, remove `read_only` per service |
| A3 roles | a missing grant fails a store write | point `*_DATABASE_URL` back at the owner URL |
| A4 CSP | a blocked asset blanks the SPA | ship `Content-Security-Policy-Report-Only` first for one deploy, then enforce |
| B2 private repo | VM `git fetch`, GHCR pull | deploy key and PAT are tested before the flip; flip back is one click |
| B4 forced command | CI deploy | restore the previous `authorized_keys` line from its backup |
| B5 rotation | one secret at a time | `.env.bak` per step, table above |
| C1–C5 | admin locked out | `reset_admin_totp.py`, `set_admin_password.py` on the VM |

Order: A4 ships report-only first; A2 and A3 deploy separately from each other so a failure
names its cause.

## Not in this spec

- **Cloudflare Access** in front of the site — rejected by the partner: the site stays open.
- Cloudflare WAF or rate-limit rules.
- A separate public showcase repo.
- SSO / OAuth login.
- TOTP for viewers; WebAuthn.
- Rewriting git history again.

## Contradictions found

Between the brainstorm's facts and the code, 2026-12-11:

1. The socket serves two features, not one: restart **and** the post-save SIGHUP hot reload
   (`helpers.py:319-326`, `system.py:270`). Handled by Decision 3.
2. `.env` is writable in all three services today, not only admin (`docker-compose.yml:160`,
   `:280`); A2 makes it `:ro` for bot and refresher.
3. The refresher already has `mem_limit: 1g` (`:266`); only bot and admin lack one.
4. Viewer passwords are already scrypt with a dummy hash (`principals.py:20-51`); only the
   `.env` admin is plaintext. C1 reuses that code rather than adding argon2.
5. The `auth` fixture is `tests/admin/conftest.py:142`, not `tests/conftest.py`; two scripts
   also send Basic.
6. Making the repo private breaks more than GHCR: the VM runs `git fetch origin main`
   (`deploy.sh:61`, the `hold` job). B2 step 1 adds a read-only deploy key first.
7. `deploy.yml` has no `pull_request` trigger at all (`:6-9`); jobs already guard on
   `github.ref`. B4 adds the missing top-level `permissions:`.
8. The app's DB user is the bootstrap superuser, which is worse than "can DROP": it can run
   programs. A3 covers it.
9. "Read-only DB role" for the watcher cannot advance a row's status; Decision 2 moves
   completion to the bot so the role stays read-only.
10. `index.html` carries an inline script (`:37-56`); a strict `script-src` needs it moved
    (A4).
11. The spec length rule is 500 lines (`document-conventions.md`), not 1500; this spec fits.

## Parallelisation

- **Part A, Group 1 (parallel):** A3 (roles SQL, grants, `deploy.sh` migrate URL) and A4
  (`security_headers.py`, `app.py` config, `index.html` theme script) — disjoint files, no
  shared contract.
- **Sequential in Part A:** A1 before A2 (both edit the admin service block of
  `docker-compose.yml` and `tests/infra/test_compose_security.py`; A2's guard asserts the
  socket is already gone). A1's restart-row table needs A3's `restart_watcher` grant, so A3's
  grant lands in A1's migration task after A3's roles exist.
- **Part B after Part A:** B5 rotates the A3 role passwords and B4 wraps `deploy.sh`, which A2
  and A3 change; rotating before they deploy would rotate twice.
- **Inside Part B, sequential throughout:** B1 decides what B5 must rotate; B2's deploy key
  and PAT must exist before the flip; B5 one secret at a time (each verify gates the next).
  B3 (read-only audit) may run in parallel with B1.
- **Part C after Part B, with one hand-back:** B5 row 6 (admin password) waits until C1 has
  deployed, because it sets the `ADMIN_PASSWORD_HASH` C1 introduces; every other B5 row runs
  in Part B. C1 before C2 (2FA extends the login C1 rewrites, same `app.py`/`session.py`), C2 before
  C5 (epoch pinned into the session C2's second step issues). C3 after C1 (removes Basic from
  the same `require_auth`). C4 can start with A3 done, in parallel with C1 (new table and
  repository, disjoint files), but its call sites land after the routes they log.
- **Frontend Group (parallel):** login TOTP step, Security tab, Security log panel — one
  component tree each — after the backend endpoints they call.
- **Self-attack last:** it tests the deployed whole.

## Results

To be filled by the self-attack pass: one row per probe (probe, request, expected, observed,
pass/fail), the secret-scan findings count, and the VM audit checklist outcome.

## Panel review

To be filled after `/panel staff-engineer,senior-engineer` runs on the committed spec.
