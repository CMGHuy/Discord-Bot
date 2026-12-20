# v272 — Security hardening: blast radius, audit and rotation, auth layer (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor · bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Brief:** `.superpowers/briefs/2026-12-11-v272-security-hardening.md` (line numbers at `a2144980a`; its § 5 lists the spec's stale citations: `config.py` `ADMIN_PASSWORD` is now `:1197-1199`, the default-creds warning `:2233-2238`, `load_dotenv(override=True)` `:2127/:2129`)

## Goal

**Why.** The partner will hand a job interviewer a read-only viewer account on
bomeo-capital.com and expects them to try to break it. The site stays openly
reachable (Cloudflare Access was rejected). Today one web bug is root on the VM
(the admin container mounts the Docker socket, every container runs as root with
a writable root filesystem), the app talks to Postgres as the bootstrap
superuser (one SQL injection is `COPY ... TO PROGRAM`), no response carries a
browser-hardening header, the whole admin is one plaintext password in `.env`
that also works as HTTP Basic from any script, the repo and its history are
public, there is no audit trail, and a single viewer looping heavy GETs or
opening SSE streams can starve the partner's own session (the v206 failure
mode).

**What changes.** Part A shrinks the blast radius: no container holds the
Docker socket (a restart becomes a database request that a host-side systemd
watcher acts on), the three app containers run as uid 10001 with a read-only
root filesystem, no capabilities and memory/pid limits, each process connects
to Postgres as its own least-privilege role, every admin response carries CSP,
HSTS, frame, nosniff, referrer and permissions headers, and a per-principal
request budget answers 429 before one viewer can starve the worker. Part B
audits and rotates on production through `mirror-prod`: a full-history secret
scan, a read-only VM audit, CI locked to a forced SSH command with three verbs,
the repo made private without breaking the VM's fetch or GHCR pulls, and every
secret ever pushed rotated one at a time with a verify and rollback step. Part C
replaces the auth layer: the admin password becomes a scrypt hash that only a
CLI script can write, the admin signs in with password then TOTP, scoped API
tokens replace HTTP Basic everywhere, a database epoch replaces password-hash
pinning so a new admin sign-in ends other admin sessions, and an append-only
security-event log records every sign-in, code, token and restart. A viewer sees
no difference; the admin sees a two-step login and a Security tab.

**How.** Every web-facing change goes through pure seams the tests pin
(`verify_totp`, `resolve_bearer`, `token_allowed`, `issue_admin_session`,
`resolve_restart_rows`), so the already-branchy auth functions gain no
complexity. New `.env` keys are `config.FIELDS` entries flagged `internal=True`,
which keeps them out of the Settings document, the export and the import, and
makes a Settings save carry their stored value through untouched. Database roles
are created by an idempotent script that runs as the owner before every
`alembic upgrade`, from one grant matrix in code that a test checks against
every table. Every production step runs under `mirror-prod` with the partner
confirming each destructive step.

**What it leaves alone.** Nothing scanned, alerted, planned or traded changes;
no `ExpR` claim. No Cloudflare Access, WAF or rate rules, no SSO, no TOTP for
viewers, no WebAuthn, no further history rewrite. gunicorn stays one worker, so
a distributed flood stays an accepted risk.

**How we know it worked.** Every new behaviour has unit tests with empty and
edge cases; the DB-touching ones run locally against the shared `swing-db`
replica because CI skips them. The guard tests fail if the socket, a root user
or a missing hardening setting comes back, if a workflow loses its pinning, or
if a mutating route is classified for neither viewers nor tokens. The final
`scripts/ops/self_attack.py` pass (local instance for anything mutating or
brute-force, read-only probes on the live site) fills the spec's `## Results`
with one row per probe, the secret-scan findings count and the VM audit outcome.

## Architecture

- **Internal Fields** (V272-1): `config.Field` gains `internal: bool = False`.
  `swingbot/admin/helpers.py` derives `SETTINGS_FIELDS_BY_SECTION` /
  `SETTINGS_FIELDS_BY_KEY` without internal Fields; the Settings document,
  `_effective_form`, the diff, the export and the import use those. The `.env`
  writers (`_build_env_text`, `import_env_text`) still emit every Field, but an
  internal Field always takes the value already on disk and is written
  single-quoted (`_env_line`), so a scrypt hash's `$` survives compose's
  `env_file` interpolation and python-dotenv.
- **Per-process database URL** (V272-2): `config.DATABASE_URL` is resolved after
  every `_apply_env` / `reload` from `DATABASE_URL_BOT` / `_ADMIN` /
  `_REFRESHER` by `PROCESS_ROLE`, falling back to the plain value (kept as
  `config.PLAIN_DATABASE_URL`). Alembic builds its own engine from
  `MIGRATE_DATABASE_URL` (fallback plain). The test hook
  `cfg.attributes["connection"]` stays.
- **Roles and grants** (V272-3, V272-8, V272-26): `deploy/db/roles.sql` creates
  `swingbot_bot`, `swingbot_admin`, `restart_watcher` (no `CREATEDB`,
  `CREATEROLE`, ownership or `CREATE` on the schema) and the owner's default
  privileges; `swingbot/core/db/grants.py` holds the grant matrix
  (`WRITERS`, `APPEND_ONLY`, `WATCHER_GRANTS`) and renders the per-table SQL;
  `scripts/ops/apply_db_roles.py` runs both as the owner and sets role
  passwords parsed from the role URLs. Each new-table revision grants through
  `grants.grant_if_role(...)` so a fresh database is right before the next
  deploy re-applies the matrix.
- **Restart without the socket** (V272-8..V272-12): `bot_restart_requests` and
  `restart_watcher_state` tables; the admin inserts a row (202/409/429);
  `scripts/ops/restart_watcher.py` on the host (systemd, 15 s) reads the newest
  `requested` id through `docker exec swing-db psql -U restart_watcher`, runs
  `docker compose restart bot` and stamps its own table; the bot resolves rows
  at boot (`swingbot/core/infra/restart_requests.py`); `expired` is computed on
  read. Settings save no longer SIGHUPs (the 30 s `config_watcher` applies it).
- **Containers** (V272-13..V272-15): `USER 10001:10001`; `read_only`, `tmpfs
  /tmp`, `cap_drop: [ALL]`, `no-new-privileges`, `pids_limit`, `mem_limit` per
  app service; `.env` writable for admin only and written **in place**
  (`helpers._write_in_place`), never `mkstemp` + `os.replace` (rootfs is
  read-only and `.env` is a single-file bind mount).
- **Browser hardening and budget** (V272-4..V272-7):
  `swingbot/admin/security_headers.py` (after_request, registered before
  `_gzip_response`), `ADMIN_CSP_MODE` (`report-only` first deploy, `enforce`
  after the live check in V272-21); `swingbot/admin/request_budget.py`
  (`api_v1.before_request` after `enforce_access`, per-principal sliding
  window, viewer SSE slots).
- **Auth layer** (V272-24..V272-38): `swingbot/admin/admin_password.py`
  (hash check + refuse-to-start, called from **both** `admin_wsgi.py` and
  `admin_ui.py`'s non-gunicorn path); `swingbot/admin/totp.py` (stdlib RFC
  6238, Fernet via `cryptography`, QR via `segno`); `swingbot/admin/
  two_factor.py`; `swingbot/admin/session_epoch.py`; `swingbot/admin/
  api_tokens.py`; `swingbot/admin/security_log.py`; routes in new
  `swingbot/admin/api_v1/security.py` (2FA, tokens, events) and
  `swingbot/admin/api_v1/session.py` (`/session/totp`).
- **Frontend** (V272-5, V272-12, V272-39..V272-41): `theme-boot.js` out of
  `index.html`; restart-request status; login TOTP step; System → Security tab
  (2FA, recovery codes, tokens); security-log panel on System → Logs.
- **Tech stack:** Python 3.11, Flask 3.1, SQLAlchemy/Alembic, Postgres 18,
  werkzeug scrypt, new exact pins `segno` and `cryptography`, Angular + Vitest,
  Playwright, bash, systemd, GitHub Actions.

## Global Constraints

- **Production:** every VM, GitHub-setting or secret change runs under the
  `mirror-prod` skill, through `bash scripts/ops/ssh-hetzner.sh` (never raw
  `ssh`/`scp`), and is mirrored into the repo in the same task. Read-only checks
  need no asking. **Each destructive production step waits for the partner's
  explicit go-ahead at execution time** (tasks V272-17, -19, -20, -21, -22,
  -23, -42 and the live half of -43 say so in their steps). Never print, echo,
  log or quote a secret or a `.env` value; scripts load `.env` inside and print
  only verdicts.
- **`.env` on the VM:** edited in place, never `sed -i`; `.env.bak` written
  first. Owner `10001:<deploy gid>`, mode **`0660`** (see Handoff: `0640` would
  stop the deploy user's in-place edits and `scripts/ops/env_set.py`).
- **Internal Fields** never reach Settings, export or import (V272-1 contract);
  every new Field has an `.env.example` row (`tests/infra/test_env_example_sync.py`);
  secret Fields are `type="password", sensitive=True`.
- **New tables** follow `docs/claude/schema-evolution.md`: `*standard_columns()`
  (`doc` JSONB + `updated_at`), `register(...)` with promoted columns and
  `PROMOTION_REASONS` (<= 100 chars), a revision with `ROLLBACK_SAFE`,
  `down_revision` = `python -m alembic heads` at implementation time; none in
  `core/db/events.py::TABLE_CHANNELS`. `security_events.detail` is the `doc`
  column. Empty tables are normal states (UI and tests treat them so).
- **Grants:** none of the app roles owns a table or has `CREATE`;
  `security_events` is `INSERT`+`SELECT` only for `swingbot_admin` and
  `swingbot_bot`; `restart_watcher` has `SELECT` on `bot_restart_requests` and
  `SELECT, INSERT, UPDATE` on `restart_watcher_state` only.
- **DB tests are skipped in CI.** Every task touching a store, a revision or a
  grant runs `/replicate-prod-db` first and runs its DB tests locally against
  the shared `swing-db` (port 56789, `.env` credentials, never printed).
- **New admin security tests live in `tests/admin_security/`** (new suite
  `admin-security`, created by V272-1; its `conftest.py` re-exports
  `tests/admin`'s fixtures as `tests/admin_perf/conftest.py` does), because
  `admin` / `admin-core` sit at the `max_tests` cap. Rewrites of existing
  files stay where they are. DB repository tests go in `tests/db/` (storage).
- **Access:** every new route gets a row in `tests/admin/access_expectations.py`
  in the same task; `/api/v1/session/totp` joins `access.EXEMPT_PATHS` and is
  not `@require_auth`. Module-level state that survives the conftest reload
  (TOTP limiter, request budget, stream slots, epoch cache) gets an autouse
  reset in `tests/admin_security/conftest.py` **and** `tests/admin/conftest.py`.
- **api_v1 code reaches `app` as a module attribute** (`from swingbot.admin
  import app as _app`), never `from swingbot.admin.app import X` at import time
  (conftest reloads `app`, not `api_v1`).
- **Complexity < 15** for every new or changed function
  (`python scripts/dev/complexity_gate.py`); `system.py::_validate` (D 21) and
  `helpers.import_env_text` (C 14) gain no branch; auth branches go through the
  named seams.
- **Frontend:** mobile, tablet and desktop together (`docs/claude/ui-design.md`);
  `inputmode="numeric"`, `autocomplete="one-time-code"`; tables collapse to
  cards with the existing pager; empty states for no tokens / no events. A TOTP
  wrong-code or expired-marker answer is **400**, never 401 (a 401 trips
  `UnauthorizedService` → `SessionStore.expire()`). Run
  `grep -P "\x08"` over changed `.ts` before committing regex edits.
- **Verification:** each task runs `python scripts/dev/testrun.py file <test>`
  on its own and touched test files (frontend: `cd frontend && npx ng test
  --include <spec>`). No task runs the full suite; CI does.
- **Commits:** scoped single-line commits per task in the plan's worktree
  (`.claude/worktrees/v272-security-hardening`), author and committer
  `caominhgiahuy@gmail.com`, subject line only (no body, no trailer). Production-mirror commits land on `main` only
  through the worktree's merge.

## Review Focus

1. **A Settings save or import after C1** must keep `ADMIN_PASSWORD_HASH` and
   `ADMIN_TOTP_KEY` byte-identical on disk, quotes included (V272-1, V272-25).
2. **Refuse-to-start on the gunicorn path** (`admin_wsgi.py`), not only
   `admin_ui.main()`; `set_admin_password.py` still runs while the admin
   refuses (V272-24, V272-25).
3. **Writes under `read_only: true`**: the admin settings save, `.env.bak`,
   `backups/env` snapshots, matplotlib cache, any `/app` write (V272-14,
   V272-15).
4. **Replay and brute force:** a step `<= last_used_step` refused atomically;
   a good password never clears the TOTP limiter; only a good code clears both
   keys (V272-29..V272-31).
5. **Token scope:** a token can never reach `/session`, 2FA, tokens, users or
   passwords; the `url_map` classification test fails on any unclassified
   mutating route (V272-35, V272-36).

## Parallelisation

At most 2 implementers at once (session rule). Pairs need disjoint files and no
contract dependency.

- **V272-1 first, alone:** every later task reads its Fields, its `internal`
  flag or `tests/admin_security/`; it edits `config.py`, `.env.example`,
  `helpers.py`, `system.py`, `suites.toml`.
- **{V272-2, V272-4}:** V272-2 edits `config.py` (resolver) and the DB
  engines; V272-4 edits `app.py` and a new module. Disjoint.
- **{V272-3, V272-6}:** V272-3 needs V272-2 (`migration_url`); V272-6 needs
  V272-1 (budget Fields). Disjoint (DB/deploy vs admin module).
- **{V272-5, V272-7}:** V272-5 needs V272-4 (CSP string); V272-7 needs V272-6.
  V272-5 edits frontend + a check script; V272-7 a measure script, Field
  defaults and `.env.example` — disjoint.
- **V272-8** needs V272-3 (`grant_if_role`, matrix). Sequential after V272-3.
- **{V272-9, V272-11}:** both need V272-8; V272-9 edits admin/compose/
  requirements, V272-11 a new script + unit. Disjoint.
- **{V272-10, V272-12}:** V272-10 needs V272-9 (`restart_requests.py`);
  V272-12 needs V272-9 (API shape). Backend vs frontend, disjoint.
- **V272-13 → V272-14 → V272-15** sequential: same compose blocks and guard
  test (A2 after A1, spec); V272-15 smokes the result.
- **Part 5 split (2026-12-16):** V272-16 → 16b → 17 (same doc and test file); V272-17 → 19 (same `hetzner-setup.sh`); {V272-18, V272-19} → 19b (same `deploy.yml` and tests). {V272-16, V272-18} still pair.
- **{V272-16, V272-18}:** B1 scan vs workflow pinning, disjoint. **V272-17**
  after V272-16 (same doc `docs/security/2026-12-secret-scan.md`, spec: the
  audit checklist lives in it). **V272-19** after V272-18 (same `deploy.yml`
  and test files).
- **V272-20 → V272-21 → V272-22 → V272-23** sequential: one production at a
  time; A2 deploys separately from A3 so a failure names its cause; B5 rotates
  A3's role passwords and the GHCR token from B2.
- **V272-24 → 24b → 25 → 25b** and **V272-26 → 26b → 27 → 27b** are sequential chains (2026-12-16 split); each step of one may pair with a step of the other (disjoint files). V272-26 needs V272-3.
- **{V272-28, V272-29}:** TOTP core vs TOTP limiter, disjoint.
- **V272-30 → V272-30b → V272-31 → V272-31b → V272-32 → V272-32b** sequential: same `api_v1/security.py`,
  `two_factor.py` and session login path.
- **V272-33 → V272-33b** after V272-32b (33 edits `reset_admin_totp.py`; 33b the
  session login path). **{V272-33, V272-34}** may pair: disjoint files (34 is a new
  repository and `api_tokens.py`; it moves its own `test_unknown_field_round_trip.py`
  row, 33 does not touch that file). **V272-34 → V272-34b** (routes in `api_v1/security.py`).
- **{V272-33b, V272-34b} → V272-35 → V272-35b** sequential.
- **V272-35b → V272-36 → V272-36b → {V272-37, V272-37b}** sequential; 37 and 37b may pair (Python vs `.mjs`). No push between 36b and 37 (`app.py` principal, the four
  Basic readers, then their callers).
- **{V272-38 → V272-38b, V272-39}:** V272-38 needs V272-27b, -31b, -32b, -35b; 38b needs 38 and -9; V272-39 needs
  V272-31b. Backend vs frontend, disjoint.
- **V272-39 → V272-39b → V272-40 → V272-40b → V272-41** sequential (shared
  `write-calls.ts`, `api-client.ts`, `models.ts`); V272-40 needs V272-30b, -32,
  -34b; V272-41 needs V272-38b.
- **V272-42 → V272-42b → V272-43 → V272-43b → V272-44** last: rollout, self-attack against the
  deployed whole, docs.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-11-v272-security-hardening_1-config-roles.md` | V272-1, V272-1b, V272-2 | Internal Fields and every v272 key, Settings/export/import filtering, per-process DB URL |
| 1b | `2026-12-11-v272-security-hardening_1b-roles.md` | V272-3, V272-3b, V272-3c | Roles and grant matrix, owner-run apply script, test-DB roles and role-run proof |
| 2 | `2026-12-11-v272-security-hardening_2-headers-budget.md` | V272-4, V272-5, V272-5b, V272-6, V272-6b | Security headers and cookie, theme-boot out of index.html and critical-CSS inlining off, built-bundle CSP check, request budget, viewer stream cap |
| 2b | `2026-12-11-v272-security-hardening_2b-polling.md` | V272-7, V272-7b | SPA polling measurement and the measured budget default |
| 3 | `2026-12-11-v272-security-hardening_3-restart.md` | V272-8, V272-8b, V272-9, V272-9b, V272-10 | Restart tables and repository, restart API without the socket, boot-time resolution |
| 3b | `2026-12-11-v272-security-hardening_3b-restart-host.md` | V272-11, V272-11b, V272-12, V272-12b | Host restart watcher, its systemd unit and installer, SPA restart request with polled outcome, Bot process and Settings copy |
| 4 | `2026-12-11-v272-security-hardening_4-containers.md` | V272-13, V272-14, V272-14b, V272-15, V272-15b | Non-root read-only containers, in-place `.env` writer, host ownership, local smoke and memory sizing |
| 5 | `2026-12-11-v272-security-hardening_5-audit-ci.md` | V272-16, V272-16b, V272-17, V272-18 | Secret-scan tool and findings doc, VM audit with fail2ban and unattended-upgrades, read-only workflow permissions and SHA-pinned actions |
| 5b | `2026-12-11-v272-security-hardening_5b-forced-command.md` | V272-19, V272-19b | CI forced command `ci_entry.sh` and its installer, SSH jobs send one verb each, forced command live |
| 6 | `2026-12-11-v272-security-hardening_6-rollout-rotation.md` | V272-20, V272-21, V272-21b, V272-22, V272-22b | Part A on production in two cuts, CSP enforce, SSH clone with pinned host key, cut C with the forced CI key, private GHCR and repo |
| 6b | `2026-12-11-v272-security-hardening_6b-rotation.md` | V272-23, V272-23b | Rotation checker, rotation checklist, rows 1–5, 8, 9 on production |
| 7 | `2026-12-11-v272-security-hardening_7-password-events.md` | V272-24, V272-24b, V272-25, V272-25b | Admin password module and its wiring (delegation, both entry paths, suite fixture), set-password script, plaintext ADMIN_PASSWORD out of schema/compose/CI/read-only smoke |
| 7b | `2026-12-11-v272-security-hardening_7b-tables-events.md` | V272-26, V272-26b, V272-27, V272-27b | C tables and revision v272_002 with live-DB proofs, security-event store and recorder, owner-run retention prune |
| 8 | `2026-12-11-v272-security-hardening_8-totp.md` | V272-28..V272-30b | TOTP core and deps, TOTP limiter, enrolment and recovery codes, enrolment routes |
| 8b | `2026-12-11-v272-security-hardening_8b-totp-login.md` | V272-31..V272-32b | Two-step login, regenerate/disable, reset and key-rotation scripts |
| 9 | `2026-12-11-v272-security-hardening_9-sessions-tokens.md` | V272-33..V272-35b | Session epoch, token store and routes, Bearer resolution and scope |
| 10 | `2026-12-11-v272-security-hardening_10-basic-removal.md` | V272-36..V272-38b | Basic removed from four readers, scripts on tokens, security-event call sites |
| 11 | `2026-12-11-v272-security-hardening_11-frontend.md` | V272-39..V272-41 (incl. 39b, 40b) | Login TOTP step, Security tab, security-log panel |
| 12 | `2026-12-11-v272-security-hardening_12-rollout-attack.md` | V272-42..V272-44 (incl. 42b, 43b) | Part C rollout and rotation rows 6–7, self-attack pass, docs and mirrors |

## Handoff

- 2026-12-11, plan writer (index; author's calls, check in review):
  - **Internal-Field mechanism** (brief MISSING): `Field.internal`. Internal:
    the four DB URLs, `ADMIN_ENV`, `ADMIN_COOKIE_SECURE`, `ADMIN_PASSWORD_HASH`,
    `ADMIN_TOTP_KEY`, `SWINGBOT_API_TOKEN`. `ADMIN_ENV` and
    `ADMIN_COOKIE_SECURE` are internal too so a stolen admin session cannot
    turn on the plaintext fallback or drop `Secure` from the UI. Budget and CSP
    Fields stay visible (operational switches, spec rollback rows).
  - **`.env` mode `0660`, not the spec's `0640`**: the operator edits `.env`
    in place as the deploy user (B5, `scripts/ops/env_set.py`) and that user is
    group, not owner; `0640` would block it. Still no world bit. Controller to
    confirm with the partner.
  - **`backups/env`** becomes `10001:<deploy gid>` `0770` (was `chmod 700`,
    deploy-owned), since the uid-10001 admin writes its snapshots there.
  - **C4 retention without v264**: v264's retention table is only a plan (no
    `swingbot/core/infra/retention.py` on `main`). V272-27 ships
    `SecurityEventsRepository.prune(before)` and
    `scripts/ops/prune_security_events.py` run as the owner by `deploy.sh` after
    migrations (365 days). When v264 V264-3 lands, its table gains a rule that
    calls the same method; that wiring is not in this plan.
  - **Bot writes `security_events`** (restart outcome at boot), so
    `swingbot_bot` also gets append-only `INSERT`+`SELECT` there.
  - **Token principals** carry roles `token_read` / `token_admin` (unknown to
    nothing: `access._ROLE_RULES` gains both). `_identity()` reports them as
    `viewer` / `admin` so a Playwright context with a Bearer header can browse
    the live SPA read-only (this replaces CLAUDE.md's "log in with `.env`
    `ADMIN_PASSWORD`" for the live site; V272-44 updates CLAUDE.md, AGENTS.md
    and `skills-tools.md`).
  - **`TOKEN_ADMIN_ALLOW`** is GET/HEAD on the admin-only prefixes, nothing
    mutating; `TOKEN_NEVER` (`/api/v1/session`, `/api/v1/system/security`,
    `/api/v1/system/tokens`, `/api/v1/users`) is checked first for both scopes.
  - **`resolve_restart_rows` takes the rows** as its first argument (pure
    seam: `(rows, boot_at, last_handled_id)`); the spec's two-argument form
    named only the inputs it reasons about.
  - **CI smoke containers** (`deploy.yml:423/:438`) get a scrypt hash generated
    inside the built image, not `ADMIN_PASSWORD=ci-secret`, so they survive the
    fallback's removal next release.
  - **Pending TOTP marker** lives in the signed Flask session
    (`session["totp_pending"] = {"u": username, "exp": int}`), 300 s.
- 2026-12-16, partner decision: **v275 (Credit page) ships before v272** and took spec v274 B6's
  reorder branch. When v272 is implemented it takes over the following from v275
  (`2026-12-15-v275-credit-page_0-index.md` § "What v272 must take over"):
  - **Body limit (V272-4):** delete v275's copy in the same task — the
    `app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024` line in `swingbot/admin/app.py`,
    `BODY_LIMIT_MESSAGE` and `register()`'s `errorhandler(413)` in
    `swingbot/admin/api_v1/__init__.py`, and `tests/admin/test_body_limit.py` — keeping the JSON
    `too_large` shape and the `.env` import tests v275 added to
    `tests/admin/test_api_v1_system_settings.py` green.
  - **CV header exception (V272-4):** `security_headers.apply` must not overwrite
    `GET /api/v1/credit/cv`'s headers (`CV_HEADERS` in `swingbot/admin/api_v1/credit.py`:
    CSP `frame-ancestors 'self'`, `X-Frame-Options: SAMEORIGIN`, `Cache-Control: private,
    no-cache`, `nosniff`) — either skip that path or move the exception into `apply` (CSP under the
    mode's header name) and delete `CV_HEADERS`; `tests/admin/test_credit_cv_headers.py` stays green.
  - **Audit (V272-27):** add `credit_profile_saved` and `credit_cv_uploaded` to
    `security_log.EVENT_KINDS` and record them from `credit_save` / `credit_cv_upload` in
    `swingbot/admin/api_v1/credit.py` (principal, `detail={"bytes": n}`, never the content), with tests
    in `tests/admin/test_api_v1_credit.py`.
  - **Grants (V272-3):** `grants.WRITERS["credit_profile"]` and `["credit_cv"]` =
    `frozenset({"swingbot_admin"})` (revision `v275_001_credit.py` grants nothing; the matrix test
    requires every `schema.METADATA` table).
  - **Request budget (V272-6):** the anonymous per-IP budget covers the two public reads
    `GET /api/v1/credit` and `GET /api/v1/credit/cv` (`access.PUBLIC_READS`); add a 429 +
    `Retry-After` test for an anonymous read. Alembic: v272's first revision's `down_revision`
    is whatever head v275 left (`v275_001` if nothing else landed).
- 2026-12-16, part 1 writer (resumed after the 12-11 cut-off; controller to check in review):
  - Split for the 1500-line cap: V272-1 -> V272-1b, V272-3 -> V272-3b, V272-3c; new part file `_1b-roles.md`.
  - The `DATABASE_URL` Field's attr becomes `PLAIN_DATABASE_URL`, so a reload never flips or logs the resolved URL unmasked.
  - `migrations/env.py` reuses `get_engine()` only when the owner URL equals `config.DATABASE_URL`; otherwise its own NullPool engine.
  - Starting `WRITERS` matrix is mostly "both roles" (admin-only: admin_users, settings_audit, ui_preferences, admin_jobs; bot-only: alert_posts, gate_rejections, signal_state, market_data_state); V272-3c widens only on evidence from the role-run proof.
  - `restart_watcher` gets `LOGIN PASSWORD NULL` (local-socket trust); V272-20 must verify pg_hba on the VM.
  - python-dotenv expands `${...}` even in single quotes, so V272-1b's byte-identical guarantee excludes values containing `${` (no v272 secret does).
  - **Unowned gap:** the spec applies roles.sql to the shared swing-db replica too, which means `/replicate-prod-db` runs `apply_db_roles.py` after a restore; no task owns that skill change yet -- V272-44 (docs and mirrors) or close-out Step 5b must.
  - Alembic head is now `v267_001`, not the brief's `v255_001`; later parts chain new revisions from the then-current head.

- 2026-12-16, part 2 writer (controller to check in review):
  - Split: V272-5 -> 5b, V272-6 -> 6b, V272-7 -> 7b; V272-7/7b moved to new part `_2b-polling.md` (part 2 at 1494 lines).
  - **Found:** the production build's critical-CSS inlining emits `<link media="print" onload=...>`, which enforced `script-src 'self'` blocks, blanking styles; V272-5 turns `optimization.styles.inlineCritical` off and V272-5b's check guards it.
  - Extra files beyond ledger rows: V272-5 modifies `swingbot/admin/spa.py` (`spa.UNHASHED`, so the unhashed `theme-boot.js` is not cached a year) + `AS test_theme_boot_cache.py`; V272-6 edits `AS conftest.py`; V272-7b edits V272-1's `test_internal_fields.py` (its `== 600` pin); V272-4 adds `security_headers.cookie_config()`.
  - Budget runs before the role check in `enforce_access`; exempt `/api/v1/session`, `/api/v1/health`; key `<role>:<username>` or `ip:<client_key>`; 429 `rate_limited` + `Retry-After`; admin-suite conftest pins the budget off, budget tests turn it on.
  - plan_lint reads only the first path of a multi-path `- Create:` line, so later parts word edits to part 1's created files as "Also modify ... (created by V272-1)".
- 2026-12-16, part 3 writer (controller to check in review):
  - Split: V272-8 -> 8b (repository), V272-9 -> 9b (socket/SDK removal + compose guard, haiku).
  - **V272-11 must stamp `last_handled_id` right after `docker compose restart bot` returns**: V272-10 resolves rows in a daemon thread after a 30 s grace (`RESOLVE_GRACE_S`), and the new bot may already be up when compose returns.
  - A boot marks an unhandled `requested` row 10 min or older `expired` (not `superseded_by_restart`); `submit()` writes `expired` on stale rows before inserting, else the one-`requested` partial unique index refuses the next request.
  - V272-8 also edits `tests/db/test_unknown_field_round_trip.py` (reason row per new table). V272-11's real dependency is V272-8b; V272-13 also needs V272-9b (extends `test_compose_security.py`).

- 2026-12-16, part 3b writer (controller accepted):
  - Split: V272-11 -> 11b (systemd unit + installer, haiku), V272-12 -> 12b (Bot process panel + Settings copy).
  - `run_once(..., *, handled_floor=None)` -- accepted: an in-memory floor stops a restart loop every 15 s if the `last_handled_id` stamp fails after a successful restart.
  - `.gitattributes` gets LF rows for the host-run script and `.service` file (systemd reads a trailing `\r` as part of a value).
  - Settings save note becomes `SETTINGS_SAVED_APPLY` ("The bot and refresher apply it within 30 seconds."); restart-only fields point at Restart bot on the Scan tab. Obsolete tests deleted: store "reports a failed hot reload", Docker-socket 503.
  - Unit runs `User=deploy`; V272-20 must confirm on the VM that `deploy` is in the docker group and pg_hba trusts the local socket.

- 2026-12-16, part 4 writer (controller to check in review):
  - Split: V272-14 -> 14b (host ownership in deploy/setup/rollback scripts), V272-15 -> 15b (smoke driver, local run, memory sizing, rollout log).
  - `env_snapshot.py` moves to dir 0770 / file 0660 (it forced 0700/0600, locking the deploy user out); an EPERM `chmod` no longer fails a snapshot. `test_deploy_records.py` pinned `chmod 700 backups/env`, updated.
  - `hetzner-setup.sh`'s `chown -R deploy:deploy /opt/swing-bot` runs only on a fresh clone. `rollback_to.sh` warns (not refuses) when the target image's user is not 10001.
  - **Ownership narrower than the spec's "files 0660" inside the trees:** modes enforced on mount sources only; inside, only files owned by neither 10001 nor the deploy user are re-owned (more would lock out host writers or need sudo every deploy). Mount-source failure is fatal, inside-tree only warns.
  - Admin memory reservation kept 750m under the new 768m ceiling; V272-15b checks each ceiling ≥ 1.5x production's measured peak and stops for the partner if one is too low (admin's post-arena-fix peak unknown; 2026-12-16 pre-market sample: admin 726 MiB).
  - Smoke runs its own compose project (port 18234, fresh postgres, generated `.env`); bot probed with `compose run`, never started (only Discord token here is production's).
  - **V272-24/25 must update `readonly_smoke.smoke_env_text`**: it uses `ADMIN_ENV=development` + plaintext `ADMIN_PASSWORD`, which part 7 removes.

- 2026-12-16, part 5 writer (controller accepted):
  - Split: V272-16 -> 16b (run the scan, write the findings doc), V272-19 -> 19b (workflow rewrite + live forced command); V272-19/19b moved to new part `_5b-forced-command.md` (part 5 would have been 1729 lines).
  - Sequential edges now: V272-16 -> 16b -> 17 (same doc and test file); V272-17 -> 19 (same `hetzner-setup.sh`); {V272-18, V272-19} -> 19b (same `deploy.yml` and tests). V272-22 needs V272-19b; V272-23 also needs V272-16b.
  - **Ordering trap:** V272-19b Step 7 (install `ci_entry.sh`, force the CI key) runs right before the first push of a `main` containing V272-19b; either half alone makes every CI run fail closed at `hold`.
  - Secret scan "Live?" uses fingerprints (sha256[:8]); the raw report is deleted; the VM `.env` is hashed on the VM through `ssh-hetzner.sh` and only `KEY fp` lines return, never into the doc or chat. Controller accepted: covered by the read-only production permission and the `.env` read rule (values never exposed).
  - Action SHA pins resolved with `git ls-remote` on 2026-12-16 (lightweight tags, each pinned to its current exact release); V272-18 Step 3 re-checks and stops if a tag moved.
  - `hetzner-setup.sh` gains `--harden-only` and a marked ci-entry block; V272-22 and V272-23 must keep both. `force_ci_key` matches by key blob and never touches the human key; `ci_entry.sh` defaults `APP_DIR=/opt/swing-bot` (the `HETZNER_APP_DIR` secret no longer reaches the VM).
  - V272-17 Step 7 and V272-19b Step 7 wait for the partner's go-ahead under `mirror-prod`.

- 2026-12-16, part 6 writer (controller accepted):
  - Split: V272-21 -> 21b (CSP enforce), V272-22 -> 22b (cut C, deploy key, private GHCR/repo), V272-23 -> 23b (rotation checklist + rows on production); 23/23b in new part `_6b-rotation.md`. V272-42 needs V272-23b.
  - **Three cuts to production**, each merged `--no-ff` from the main checkout under `worktree-lifecycle` and pushed after the partner's go-ahead: cut A through V272-12b (V272-20), cut B through V272-15b (V272-21), cut C at HEAD after V272-22 (V272-22b). This resolves part 4's "nothing deploys before V272-21" against V272-19b's "at the merge push": **V272-19b Steps 6–8 run inside V272-22b**, just before cut C's push; each cut step checks for a stray V272-19b commit.
  - `--ensure-ownership` runs as root in V272-21 Step 3 (not V272-20): cut A's admin still runs as root with the old snapshot code, so a Settings save would reset `backups/env` to 0700. V272-20 no longer needs V272-14b.
  - V272-21b sets the `ADMIN_CSP_MODE` default **and** typo fallback to `enforce`. V272-22b checks the Actions-minutes quota before the repo goes private and treats secret scanning as "unavailable on this plan" (no paid features).
  - Secrets never pass through argv or chat: role/owner passwords generated by VM-side Python; provider tokens via a `getpass` prompt the partner answers in their own SSH session; GHCR token piped from a partner-written file, then deleted. V272-20 and V272-23b stop if Postgres `log_statement` is not `none`.
  - The CSP check is a scratchpad Playwright script over `admin_browser_probe.ROUTES` at 1440 and 390 px (CSP violations, console messages, blank `<sb-root>`).

- 2026-12-16, part 7 writer (controller accepted):
  - Split: V272-24 -> 24b (wiring), V272-25 -> 25b (removals), V272-26 -> 26b (live-DB proofs), V272-27 -> 27b (prune + deploy.sh); 26..27b in new part `_7b-tables-events.md` (part 7 would have been 2080 lines). Dropped from V272-25's ledger: `tests/admin/test_event_stream.py`, `tests/dev/test_admin_data_layer_timing.py` (no change needed).
  - `admin_password` reads `ADMIN_USERNAME`/`ADMIN_PASSWORD_HASH`/`ADMIN_ENV`/`ADMIN_PASSWORD` from os.environ at call time (a tmp `.env` reload resets config attrs but not absent env keys), so the admin suite pins the hash with setenv. `_password_hash()` pinning stays on `app.ADMIN_PASSWORD` (default "") until V272-33; ~8 test files still send it as the login password.
  - `enforce_startup()` runs in `admin_ui.py` before `os.execv` and again in `admin_wsgi.py`. **No push between V272-24b and V272-25b** (the CI smoke would refuse to start).
  - Bot role keeps SELECT on `admin_totp` and `api_tokens` (matrix floor: both app roles read every table; values are a Fernet token and hashes).
  - **V272-42** must set `ADMIN_PASSWORD_HASH` on the VM before cut C's image starts, and should own `deploy/hetzner-setup.sh` :110/:129 (still says set ADMIN_PASSWORD); else V272-44.
  - **Partner action:** the local `.env` needs `ADMIN_ENV=development` (or a hash) before `python admin_ui.py` starts; no task edits it.
  - V272-30/33/34 should move their table's `NOT_REPOSITORY_BACKED` reason (added by V272-26) into a `CASES` row if their repository round-trips `doc`.
  - **V272-38:** `security_log.clean_detail` drops keys matching pass|secret|(^|_)token$|code|hash|otp|cookie|authori[sz]ation|(^|_)key$ -- call sites use `token_id`, `prefix`, `keys`. The bot may call `security_log.record` (imports only login_limiter and flask from admin).

- 2026-12-16, part 8 writer (controller accepted):
  - Split: V272-30 -> 30b (routes, access rows, API tests). `GET /system/security` returns `{"totp": {enrolled, pending, enrolled_at, recovery_codes_left, key_available}}`; V272-40's `SecurityStatus` mirrors it, tokens stay on `/system/tokens`.
  - Pins `segno==1.6.6`, `cryptography==51.0.1` (re-checked on the day V272-28 runs). `totp.TotpKeyMissing` (empty, malformed or wrong key) propagates: 503, never password-only.
  - `confirm_enrolment` claims the confirming code's step (no replay at sign-in). Recovery codes: 10 chars, no i/l/o/0/1, `xxxxx-xxxxx`, normalised before compare, hashed with `principals.hash_password`, used slot -> JSON null.
  - `admin_totp` moved from `NOT_REPOSITORY_BACKED` to a `CASES` row. Accepted risk: the account key on the TOTP limiter lets a password holder lock the admin's code step; recovery is `reset_admin_totp.py`.
- 2026-12-16, part 8b writer (controller accepted):
  - Split: V272-31 -> 31b (code step route), V272-32 -> 32b (ops scripts).
  - **V272-33 bumps the epoch in `session._start_session`**, never in `issue_admin_session` (which also runs at the password step).
  - No 2FA pin in the admin suites: `admin_totp` is empty per test, so existing logins stay one step. Regenerate/disable refuse a non-enrolled admin with 409 `not_enrolled`.
  - `rotate_totp_key.py` order: snapshot, `.env.bak`, `.env` in place, compare-and-set on the row, `.env` restored on a miss; with no stored secret it only writes a new key (V272-42 uses it for the first key).
- 2026-12-16, part 9 writer (controller accepted):
  - Split: V272-33 -> 33b (session switch), V272-34 -> 34b (routes), V272-35 -> 35b (app/session/stream wiring).
  - `token_allowed` allows GET/HEAD on exactly `/api/v1/session` before `TOKEN_NEVER`, so a Bearer Playwright context can pass the SPA boot check. `TOKEN_ADMIN_ALLOW` is reads only: **no token reaches any v1 write**, so V272-36's write call sites use `logged_in`, not the token `auth` fixture.
  - Controller decision: `/api/v1/system/security-events` joins `TOKEN_NEVER` (V272-38).
  - A Bearer header is judged by its token alone, never the cookie behind it. Token principals take no viewer stream slot (unchanged from V272-6b; open question).
  - `app.ADMIN_PASSWORD` stays (about 8 test files use it as the login password).
- 2026-12-16, part 10 writer (controller accepted):
  - Split: V272-36 -> 36b (Basic removal; 36 leaves Basic working so each commit stays green), V272-37 -> 37b (`.mjs` scripts), V272-38 -> 38b (settings/restart events, route, `TOKEN_NEVER` row).
  - `auth` mints one admin-scope token; writes move to `logged_in` or new `sign_in_admin(client)`. **No push between V272-36b and V272-37** (`deploy.yml:561` SPA smoke uses Basic until 37).
  - `smoke_spa --from-config` with no `SWINGBOT_API_TOKEN` SKIPs health: **V272-42 mints the token, then re-runs the smoke.**
  - `ADMIN_TOTP_SEED_DEV` is a script-only key (not a Field, no `.env.example` row), honoured only with `ADMIN_ENV=development`. V272-44 docs name the scripts' credentials (token, local password, dev seed). `scripts/dev/admin_data_layer_timing.py` keeps `load_credentials` (local password).
- 2026-12-16, part 11 writer (controller accepted):
  - Split: V272-39 -> 39b (login form), V272-40 -> 40b (the tab). Order: 39 → 39b → 40 → 40b → 41 (all share `write-calls.ts` or `api-client.ts`/`models.ts`).
  - Security state lives in a tab-provided `SecurityStore` (new file), so the QR, recovery codes and a new token die with the tab. The tab is under System (last, admin only), not Settings → Security as spec C6 words it.
  - `totp_expired` returns to the password step with fields kept; a 503 at the password step shows the server's text (status 0 still "Could not reach the admin").
  - Three-width checks in 39b/40b need 2FA enrolled on a local admin; 40b turns it off again afterwards.
  - Fixed by controller: part 10's V272-38 `_step_kind` read body key `recovery`; corrected to `recovery_code` (V272-31b's contract).
- 2026-12-16, part 12 writer (controller accepted):
  - Split: V272-42 -> 42b (2FA, TOTP key row 7, tokens), V272-43 -> 43b (live pass, Results). "Cut D" = worktree HEAD after V272-41.
  - The cut-C admin has no `set_admin_password.py`, so V272-42 sets the hash with a hidden-prompt snippet the partner runs inside the running cut-C admin; the plaintext line goes only after the cut-D sign-in works (rollback to cut C then needs it written back).
  - **Partner prep for the local self-attack:** local `.env` needs `ADMIN_ENV=development`, `ADMIN_COOKIE_SECURE=false`, a real `ADMIN_PASSWORD` and an `ADMIN_TOTP_KEY` (`rotate_totp_key.py --env-path .env`). Brute-force/lockout steps run last (15-min lock). Any FAIL stops the task; the fix is its own task.
  - Live pass uses the `laptop-scripts` read token for viewer GETs and a temporary `SELF_ATTACK_ADMIN_TOKEN` the partner mints and revokes.
  - **Open:** `vm-smoke` expires after 365 days (date in `rotation.md` § API tokens) and the deploy smoke then fails 401; nothing reminds anyone.
  - V272-44 aligns `replicate-prod-db` (apply_db_roles after every restore; dump is `--no-privileges`), `prod-incident` (token login), `deploy`/`staff-engineer` (30 s poll replaces SIGHUP), rewrites CLAUDE.md :25-26 in place (stays 199 lines). Expect a merge overlap on `.agents/skills/prod-incident` (uncommitted edits from another session in the main tree).
- 2026-12-16, controller: every commit step is a single subject line, no trailer (partner's rule); the `Co-Authored-By` trailers parts 1–8b carried were removed and Global Constraints corrected.

## Task ledger

Paths: `CFG` = `swingbot/config.py`, `HLP` = `swingbot/admin/helpers.py`, `SYS` = `swingbot/admin/api_v1/system.py`,
`APP` = `swingbot/admin/app.py`, `SES` = `swingbot/admin/api_v1/session.py`, `SEC` = `swingbot/admin/api_v1/security.py`,
`ACC` = `swingbot/admin/access.py`, `AX` = `tests/admin/access_expectations.py`, `AS` = `tests/admin_security/`,
`DC` = `docker-compose.yml`, `DSH` = `deploy/deploy.sh`, `HS` = `deploy/hetzner-setup.sh`, `DY` = `.github/workflows/deploy.yml`,
`SCH` = `swingbot/core/db/schema.py`, `REPO` = `swingbot/core/db/repositories/`, `MIG` = `swingbot/core/db/migrations/versions/`,
`FE` = `frontend/src/app/`, `SECDOC` = `docs/security/`.

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V272-1 | Internal Fields and every v272 config key | 1 | sonnet | M `CFG`, M `.env.example`, M `tests/suites.toml`, C `AS __init__.py`, C `AS conftest.py`, C `AS test_internal_fields.py` | `Field.internal: bool = False`; `HLP.SETTINGS_FIELDS_BY_SECTION: list[tuple[str, list[Field]]]`, `HLP.SETTINGS_FIELDS_BY_KEY: dict[str, Field]`, `HLP._env_line(f: Field, value: str) -> str` (internal → `KEY='value'`); Fields (attr = key): internal+sensitive password `DATABASE_URL_BOT`, `DATABASE_URL_ADMIN`, `DATABASE_URL_REFRESHER`, `MIGRATE_DATABASE_URL`, `ADMIN_PASSWORD_HASH`, `ADMIN_TOTP_KEY`, `SWINGBOT_API_TOKEN` (default ""); internal select `ADMIN_ENV` (`production`/`development`, default `production`); internal checkbox `ADMIN_COOKIE_SECURE` (default `true`); visible: select `ADMIN_CSP_MODE` (`report-only`/`enforce`, default `report-only`), checkbox `ADMIN_REQUEST_BUDGET_ENABLED` (`true`), number `ADMIN_REQUEST_BUDGET` (600), number `ADMIN_REQUEST_BUDGET_WINDOW_S` (60), number `ADMIN_VIEWER_SSE_MAX` (2); suite `admin-security` = `tests/admin_security/` |
| V272-1b | Settings, export and import never touch an internal Field | 1 | sonnet | M `HLP`, M `SYS`, C `AS test_internal_fields_settings.py` | Settings/export/import iterate filtered maps that exclude `Field.internal` (split from V272-1 at write time, 1500-line cap) |
| V272-2 | Per-process database URL and the migration URL | 1 | opus | M `CFG`, M `swingbot/core/db/migrations/env.py`, C `tests/infra/test_role_database_url.py` | `config.ROLE_DATABASE_URL_KEYS: dict[str, str]` (`bot`/`admin`/`refresher` → key); `config.role_database_url(role: str, values: Mapping[str, str]) -> str` (pure; empty role URL → `values["DATABASE_URL"]`); `config.PLAIN_DATABASE_URL: str`; `config.DATABASE_URL` = resolved value after `_apply_env()` and `reload()`; `migrations/env.py::migration_url() -> str` (`MIGRATE_DATABASE_URL` or `PLAIN_DATABASE_URL`) |
| V272-3 | Roles and the grant matrix | 1b | opus | C `deploy/db/roles.sql`, C `swingbot/core/db/grants.py`, C `scripts/ops/apply_db_roles.py`, M `DSH` (both migration sites), M `tests/db/conftest.py`, C `tests/db/test_role_grants.py`, C `tests/db/test_grant_matrix.py` | `grants.APP_ROLES = ("swingbot_bot", "swingbot_admin")`; `grants.WATCHER_ROLE = "restart_watcher"`; `grants.WRITERS: dict[str, frozenset[str]]` (table → roles with SELECT/INSERT/UPDATE/DELETE; every `schema.METADATA` table present, empty set = read-only); `grants.APPEND_ONLY: dict[str, frozenset[str]]`; `grants.WATCHER_GRANTS: dict[str, str]`; `grants.grants_sql(tables: Iterable[str]) -> str`; `grants.grant_if_role(role: str, table: str, privileges: str) -> str` (a `DO $$ ... $$` block, no-op without the role); `apply_db_roles.apply(conn, urls: Mapping[str, str]) -> list[str]` (roles.sql + grants + passwords; returns role names touched); `apply_db_roles.main() -> int`; env `SWINGBOT_TEST_DB_ROLE` → tests/db engine issues `SET ROLE` on connect |
| V272-3b | Owner-run apply script, before both migrations | 1b | opus | C `scripts/ops/apply_db_roles.py`, M `DSH` (both migration sites), C `tests/db/test_apply_db_roles.py` | `apply_db_roles.apply`, `apply_db_roles.main` (contracts as in V272-3's row) |
| V272-3c | Roles in the test database and the role-run proof | 1b | opus | M `tests/db/conftest.py`, C `tests/db/test_role_grants.py`, M `swingbot/core/db/grants.py` (on evidence only) | env `SWINGBOT_TEST_DB_ROLE` → tests/db engine issues `SET ROLE` on connect |
| V272-4 | Security headers, cookie flags and body size | 2 | sonnet | C `swingbot/admin/security_headers.py`, M `APP`, C `AS test_security_headers.py` | `security_headers.CSP: str`; `security_headers.STATIC_HEADERS: dict[str, str]`; `security_headers.apply(response) -> Response` (CSP header name by `config.ADMIN_CSP_MODE`; `Cache-Control: no-store` on `/api/` only); `security_headers.register(app) -> None` (before `_gzip_response`); `app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024`; 413 → JSON `{"error": {"code": "too_large", ...}}`; `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SECURE = config.ADMIN_COOKIE_SECURE` |
| V272-5 | Theme boot out of index.html; built-bundle CSP check | 2 | sonnet | C `frontend/src/theme-boot.js`, M `frontend/src/index.html`, M `frontend/angular.json`, M `FE ui/primitives.spec.ts`, C `scripts/dev/csp_bundle_check.py`, C `tests/scripts/test_csp_bundle_check.py` | `csp_bundle_check.inline_findings(dist: Path) -> list[str]` (inline `<script>`, inline event handlers, external origins); `csp_bundle_check.main(argv) -> int` |
| V272-5b | Built-bundle CSP check | 2 | sonnet | C `scripts/dev/csp_bundle_check.py`, C `tests/scripts/test_csp_bundle_check.py` | `csp_bundle_check` exits non-zero on any inline script/handler or inlined-critical-CSS `onload` in the built index.html (split from V272-5) |
| V272-6 | Request budget and viewer SSE slots | 2 | sonnet | C `swingbot/admin/request_budget.py`, M `swingbot/admin/api_v1/access_hook.py`, M `swingbot/admin/events/stream.py`, M `tests/admin/conftest.py`, C `AS test_request_budget.py` | `request_budget.RequestBudget(limit: int, window_s: float, clock=time.monotonic)` with `take(key: str) -> int \| None` (retry-after s), `reset()`; `request_budget.BUDGET`; `request_budget.budget_key(principal: Mapping \| None) -> str`; `request_budget.EXEMPT_PATHS: frozenset[str]`; `request_budget.enforce_budget() -> Response \| None`; `request_budget.StreamSlots(clock-free)` with `acquire(key: str, limit: int) -> bool`, `release(key: str)`, `reset()`; `request_budget.VIEWER_STREAMS`; `request_budget.reset_all() -> None` (autouse) |
| V272-6b | Viewer stream cap on /api/v1/events | 2 | sonnet | M `swingbot/admin/events/stream.py`, M `swingbot/admin/events/broker.py`, C `AS` stream-cap tests | viewer SSE slot claimed per stream, released via `Response.call_on_close` or at once on broker 503; refused stream = 429 `Retry-After: 30` (split from V272-6) |
| V272-7 | The SPA polling measurement tool | 2b | sonnet | C `scripts/dev/measure_spa_polling.py`, C `tests/scripts/test_measure_spa_polling.py`, C `SECDOC request-budget.md`, M `CFG` (budget defaults), M `.env.example` | `measure_spa_polling.per_minute(events: list[dict]) -> dict[str, int]`; `measure_spa_polling.recommend(per_screen: Mapping[str, int], factor: int = 3) -> int`; final defaults for `ADMIN_REQUEST_BUDGET` / `_WINDOW_S` |
| V272-7b | Measure the SPA and ship the budget default | 2b | sonnet | C `docs/security/request-budget.md`, M `CFG`, M `.env.example`, M `AS test_internal_fields.py` | measured `ADMIN_REQUEST_BUDGET` default = max(120, ceil(3 x busiest peak/60 s / 50) x 50), kept equal in doc, Field and `.env.example` by a test (split from V272-7) |
| V272-8 | Restart tables, revision and grant rows | 3 | opus | M `SCH`, C `MIG v272_001_restart_requests.py`, M `swingbot/core/db/grants.py`, M `tests/db/test_unknown_field_round_trip.py`, C `tests/db/test_v272_restart_schema.py` | tables `bot_restart_requests` (`id` bigserial, `requested_at`, `requested_by`, `ip`, `status` CHECK in `requested`/`completed`/`superseded_by_restart`/`expired`, `resolved_at`; partial unique index `bot_restart_requests_one_requested_uq` WHERE `status = 'requested'`) and `restart_watcher_state` (`id` smallint PK CHECK = 1, `seen_at`, `last_handled_id`, `handled_at`); revision `v272_001` with literal `GRANTS`; `grants.WRITERS` rows (`bot_restart_requests` both roles, `restart_watcher_state` frozenset()); `grants.WATCHER_GRANTS = {"bot_restart_requests": "SELECT", "restart_watcher_state": "SELECT, INSERT, UPDATE"}` |
| V272-8b | Restart request repository | 3 | sonnet | C `REPO restart_requests.py`, C `tests/db/test_restart_requests_repository.py` | `RESTART_STATUSES`, `REQUESTED`, `RestartAlreadyRequested`; `RestartRequestsRepository.create(requested_by: str, ip: str, *, conn=None) -> dict`, `.latest(*, conn=None) -> dict \| None`, `.requested(*, conn=None) -> list[dict]`, `.set_status(row_id: int, status: str, resolved_at: datetime, *, conn=None) -> None` (only a `requested` row changes), `.watcher_state(*, conn=None) -> dict \| None`; `restart_requests_repo()` (split from V272-8) |
| V272-9 | Restart request API and Settings save without SIGHUP | 3 | sonnet | C `swingbot/core/infra/restart_requests.py`, M `SYS`, M `AX`, M `tests/admin/test_api_v1_system_scan.py`, M `tests/admin/test_api_v1_system_settings.py`, C `AS test_bot_restart_requests.py` | `restart_requests.COOLDOWN_S = 120`, `EXPIRE_S = 600`, `WATCHER_FRESH_S = 120`, `EXPIRED`; `RestartRefused(code, message, retry_after)`; `effective_status(row, now) -> str`; `watcher_alive(state, now) -> bool`; `public_row(row, now) -> dict` (`id`, `status`, `requested_at`, `resolved_at`, `requested_by`); `submit(requested_by: str, ip: str, now: datetime) -> dict`; `status_document(now) -> dict`; `POST /api/v1/system/bot/restart` → 202 `{"request": public_row}`, 409 `conflict`, 429 `rate_limited` + Retry-After; `GET /api/v1/system/bot/restart` → `{"request", "restart_available", "watcher_seen_at"}`; `system.SAVED_REPLY` = `{"ok": true, "message": "Saved -- applied within 30 seconds."}` |
| V272-9b | Docker socket, SDK and pin removed; compose guard | 3 | haiku | M `HLP`, M `APP`, M `requirements.txt`, M `DC`, C `tests/infra/test_compose_security.py` | deleted `helpers.docker_sdk`, `BOT_CONTAINER_NAME` and the three container helpers; `test_compose_security.py` (`ROOT`, `COMPOSE`, `_services()`; no `docker.sock`, no `import docker` under `swingbot/`, no pin), which V272-13 extends (split from V272-9) |
| V272-10 | Bot resolves restart rows at boot | 3 | opus | M `swingbot/core/infra/restart_requests.py`, M `bot.py`, C `tests/infra/test_restart_resolution.py` | `restart_requests.resolve_restart_rows(rows: Sequence[Mapping], boot_at: datetime, last_handled_id: int \| None) -> list[tuple[int, str]]`; `restart_requests.resolve_at_boot(boot_at: datetime) -> list[tuple[int, str]]` (never raises; logs); `COMPLETED`, `SUPERSEDED`, `RESOLVE_GRACE_S = 30.0`, `resolve_at_boot(boot_at, *, grace_s=0.0, sleep=time.sleep)`, `start_boot_resolution(boot_at, *, grace_s=RESOLVE_GRACE_S) -> threading.Thread` (daemon) |
| V272-11 | Host restart watcher and its systemd unit | 3b | sonnet | C `scripts/ops/restart_watcher.py`, C `tests/scripts/test_restart_watcher.py`, M `.gitattributes` | `restart_watcher.POLL_S = 15`, `MAX_AGE_S = 600`, `PSQL`, `RESTART`, `SEEN_SQL`/`STATE_SQL`/`NEWEST_SQL`, `handled_sql(row_id: int) -> str`; `parse_newest(output: str) -> tuple[int, datetime] \| None`; `parse_state(output: str) -> int \| None`; `decide(newest, last_handled_id: int \| None, now: datetime) -> int \| None`; `run_once(run, now, log, *, handled_floor: int \| None = None) -> int \| None`; `make_runner(base)`, `make_logger(base)`; `main(argv=None) -> int` (`--once`, `--base`) |
| V272-11b | The watcher's systemd unit and its installer | 3b | haiku | C `deploy/systemd/swing-restart-watcher.service`, C `scripts/ops/install_restart_watcher.sh`, M `tests/scripts/test_restart_watcher.py`, M `.gitattributes` | unit `swing-restart-watcher.service` (`User=deploy`, `WorkingDirectory=/opt/swing-bot`, `Restart=always`); `install_restart_watcher.sh` (root, idempotent; env `BASE`, `UNIT_DIR`, `SYSTEMCTL`, `DEPLOY_USER`, `SKIP_USER_CHECK`), run by V272-20 (split from V272-11) |
| V272-12 | Frontend restart request and its outcome | 3b | sonnet | M `FE api/models.ts`, M `FE api/api-client.ts`, M `FE stores/system.store.ts`, M `FE stores/system.store.spec.ts`, M `FE workspaces/system/scan-tab.ts`, M `FE workspaces/system/system.spec.ts` | `RestartRequest { id; status: 'requested' \| 'completed' \| 'superseded_by_restart' \| 'expired'; requested_at; resolved_at: string \| null; requested_by }`; `RestartStatus { request: RestartRequest \| null; restart_available: boolean; watcher_seen_at: string \| null }`; `ApiClient.restartBot(): Observable<{request: RestartRequest}>`, `ApiClient.restartStatus(): Observable<RestartStatus>`; store `RESTART_POLL_MS = 5000`, `RestartOutcome`, `restartOutcomeOf(request) -> RestartOutcome \| null`, members `restartRequest`, `restarting` (computed), `restartOutcome`, `restartError`, `loadRestartStatus()`, `stopRestartPoll()` |
| V272-12b | Bot process panel and Settings save copy without the socket | 3b | sonnet | M `FE workspaces/system/scan-tab.ts`, M `FE workspaces/system/scan-tab.spec.ts`, M `FE workspaces/system/settings-tab.ts`, M `FE workspaces/system/settings-tab.component.scss`, M `FE workspaces/system/settings-tab.spec.ts` | `scan-tab.restartRequestMeta(request: RestartRequest \| null) -> string \| null`; `settings-tab.SETTINGS_SAVED_APPLY` (split from V272-12) |
| V272-13 | Non-root image and hardened compose services | 4 | opus | M `Dockerfile`, M `DC`, M `tests/infra/test_compose_security.py`, M `tests/db/test_compose.py` | `Dockerfile` last `USER 10001:10001`; each of `bot`/`admin`/`refresher`: `read_only: true`, `tmpfs: ["/tmp:size=256m"]`, `cap_drop: [ALL]`, `security_opt: ["no-new-privileges:true"]`, `pids_limit: 256`, `mem_limit` (bot `1536m`, admin `768m`, refresher `1g`), env `MPLCONFIGDIR=/tmp/mpl`, `HOME=/tmp`; admin alone mounts `.env`/`.env.bak`/`backups/env` rw, bot/refresher `.env:ro`; db `CHOWN SETUID SETGID FOWNER DAC_OVERRIDE` + `no-new-privileges` |
| V272-14 | In-place `.env` writer and snapshot modes | 4 | sonnet | M `HLP`, M `swingbot/core/infra/env_snapshot.py`, C `AS test_env_write_in_place.py`, M `tests/infra/test_env_snapshot.py` | `helpers._write_in_place(path: str, text: str) -> None` (open `r+`/`w`, truncate, fsync; no temp file); `env_snapshot.DIR_MODE = 0o770`, `env_snapshot.FILE_MODE = 0o660` |
| V272-14b | Host ownership in `deploy.sh`, `hetzner-setup.sh` and `rollback_to.sh` | 4 | sonnet | M `DSH`, M `HS`, M `scripts/ops/rollback_to.sh`, M `tests/scripts/test_deploy_records.py`, C `tests/hooks/test_deploy_ownership.py` | `deploy.sh::ensure_ownership` (mount sources `data logs exports market_data backups/env` → `10001:<checkout gid>` `0770`, `.env`/`.env.bak` `0660`; inside the trees only files owned by neither 10001 nor the checkout owner are re-owned; direct, then root or `sudo -n`); `deploy.sh --ensure-ownership` (runs only that; non-zero with the root command on failure); `_ownership_or_die` (split from V272-14) |
| V272-15 | Local read-only smoke: the checks | 4 | sonnet | C `scripts/dev/readonly_smoke.py`, C `tests/scripts/test_readonly_smoke.py` | `readonly_smoke.Check`, `checks() -> list[Check]`, `MIGRATE`, `compose_base`, `command_for`, `passed`; constants `PROJECT`/`IMAGE`/`PORT`/`OVERRIDE`/`STATE_DIRS`/`APP_SERVICES`/`RUNNING` |
| V272-15b | The smoke driver, the local run and memory sizing | 4 | sonnet | M `scripts/dev/readonly_smoke.py`, M `tests/scripts/test_readonly_smoke.py`, C `SECDOC rollout-log.md` | `readonly_smoke.smoke_env_text(image, db_password, admin_password) -> str`, `prepare(work, image) -> None`, `setup_steps(base, image, build) -> list[tuple[str, list[str]]]`, `main(argv=None, *, run=subprocess.run) -> int` (`--image --no-build --workdir --keep --keep-dir --dry-run`); `docs/security/rollout-log.md` with `## V272-15b/-20/-21/-22/-23/-42` sections (split from V272-15) |
| V272-16 | The secret-scan tool | 5 | sonnet | C `scripts/ops/secret_scan.sh`, C `tests/hooks/test_security_docs.py` | `secret_scan.sh` modes `--work DIR [--repo URL]`, `--summarize REPORT`, `--fingerprints ENVFILE`, `--table FINDINGS --live-fps FPFILE` (exit 2 on a bad mode); test helpers `bash` fixture, `_run(bash, script, *args, **env)` |
| V272-16b | Run the scan and write the findings doc | 5 | sonnet | C `SECDOC 2026-12-secret-scan.md`, M `tests/hooks/test_security_docs.py` | `## Findings` (`\| Rule \| File \| First commit \| Live? \| Action \|`), `## Rotation list` (`\| Secret \| Found in history \| B5 row \|`, rows 1–9), `### Extra rotations`, all consumed by V272-23; test helper `_table(text, header)` (split from V272-16) |
| V272-17 | VM read-only audit, fail2ban and unattended-upgrades | 5 | sonnet | M `SECDOC 2026-12-secret-scan.md` (§ VM audit), M `HS`, M `tests/hooks/test_security_docs.py` | `hetzner-setup.sh --harden-only` (root; env `HARDEN_ETC_DIR`); `harden_host` (jail `swing-bot-sshd.local`, `20auto-upgrades`, `52swing-bot-unattended`), called after `ufw --force enable` |
| V272-18 | Workflow permissions and SHA-pinned actions | 5 | sonnet | M `DY`, M `.github/workflows/pin-stable-image.yml`, M `.github/workflows/registry-retention.yml`, C `tests/hooks/test_workflow_security.py`, M `tests/dev/test_deploy_hold_job.py` | top-level `permissions: contents: read` in every workflow; every `uses:` `@<40-hex>  # v<exact>`; guard helpers `_load`, `_jobs`, `_triggers`, `_ssh_steps` |
| V272-19 | The CI forced command and its installer | 5b | opus | C `deploy/ci_entry.sh`, C `tests/hooks/test_ci_entry.py`, M `HS` | `ci_entry.sh` verbs `hold-status`, `deploy <image> <db-image>`, `cleanup` (else exit 1); `IMAGE_RE='^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$'`; HS block `# >>> ci-entry functions` … `# <<< ci-entry functions` with `CI_ENTRY_PATH` (default `/usr/local/lib/swing-bot/ci_entry.sh`), `CI_KEY_OPTIONS`, `install_ci_entry SRC`, `force_ci_key AUTHORIZED_KEYS PUBKEY_LINE` |
| V272-19b | SSH jobs send one verb each; forced command live | 5b | opus | M `DY` (three SSH jobs), M `scripts/ops/hold_notice.sh` (comment), M `tests/dev/test_deploy_hold_job.py`, M `tests/dev/test_ci_db_image.py`, M `tests/hooks/test_workflow_security.py` | SSH `script:` = `hold-status` / `cleanup` / `deploy ${{ needs.docker-build.outputs.image }}:${{ needs.docker-build.outputs.tag }} ${{ needs.db-image.outputs.image }}`, with no `envs`/`script_stop`/step `env`; production: `/usr/local/lib/swing-bot/ci_entry.sh`, forced CI key, backup `authorized_keys.bak-v272`; **Steps 6–8 run inside V272-22b, just before cut C** (split from V272-19) |
| V272-20 | Part A rollout 1: roles, URLs, restart watcher (production) | 6 | opus | M `SECDOC rollout-log.md` | production on cut A (through V272-12b): roles applied, role URLs in `.env`, watcher unit enabled, socket gone, CSP report-only |
| V272-21 | Part A rollout 2: non-root, read-only containers (production) | 6 | opus | M `SECDOC rollout-log.md` | production on cut B (through V272-15b): uid 10001, read-only root, mounts `10001:<deploy gid>` 0770/0660 |
| V272-21b | CSP from report-only to enforce (production, then the default) | 6 | opus | M `CFG` (`ADMIN_CSP_MODE` default and typo fallback `enforce`), M `.env.example`, M `AS test_internal_fields.py`, M `SECDOC rollout-log.md` | production CSP enforced; default `enforce` (split from V272-21) |
| V272-22 | SSH clone with a pinned GitHub host key; private-repo docs | 6 | sonnet | M `HS`, M `tests/hooks/test_security_docs.py`, M `docs/deploy/DEPLOY_HETZNER.md`, M `DSH` (login comment) | HS block `# >>> github-deploy functions` … `# <<< github-deploy functions`: `GITHUB_ED25519_FP`, `GITHUB_KEY_NAME=github_deploy`, `check_repo_url URL`, `pin_github_host KNOWN_HOSTS`, `github_ssh_config CONFIG`; bootstrap clones as the deploy user over SSH |
| V272-22b | Cut C, deploy key, private GHCR, repo private (production) | 6 | opus | M `SECDOC rollout-log.md` | main = branch through V272-22; forced CI key live (V272-19b Steps 6–8); VM remote `git@github.com:...` with a read-only deploy key; GHCR private, read-only token login as deploy and root; repo private; Dependabot on (split from V272-22) |
| V272-23 | The rotation checker and the rotation pointers | 6b | sonnet | C `scripts/ops/rotation_check.py`, C `tests/scripts/test_rotation_check.py`, M `.env.example` (comments), M `HS` (next steps), M `.gitattributes` | `rotation_check.ROWS = ("1","2","3","4","5","8","9")`, `CHECKS`, `verify(row: str, run, *, since: datetime \| None = None) -> tuple[bool, str]`, `parse_ts(text) -> datetime`, `run_command(argv) -> tuple[int, str]`, `main(argv=None, *, run=run_command) -> int` |
| V272-23b | The rotation checklist, and rows 1–5, 8, 9 on production | 6b | opus | C `SECDOC rotation.md`, M `tests/scripts/test_rotation_check.py`, M `SECDOC rollout-log.md` | `rotation.md` header `\| # \| Secret \| Rotated (UTC) \| Verify \| Result \| Rollback used \|`, rows 1–9 (6–7 read `V272-42`), `### Extra rotations`, `## Row <n>` procedures (split from V272-23) |
| V272-24 | Admin password hash and refuse-to-start | 7 | opus | C `swingbot/admin/admin_password.py`, C `AS test_admin_password_hash.py` | `admin_password.verify_admin_credentials(username: str, password: str) -> bool`; `startup_problem(env: str, password_hash: str, plaintext: str) -> str \| None`; `enforce_startup() -> None` (one CRITICAL `admin refuses to start: <problem>` + `SystemExit(1)`; WARNING `DEPRECATION` on the dev fallback); `current_env() -> str`; `well_formed(pw_hash: str) -> bool`; constants `DEFAULT_PASSWORD`, `MISSING`, `MALFORMED`, `DEFAULT_ACCEPTED`, `DEV_EMPTY`, `DEPRECATION`; all inputs read from os.environ at call time |
| V272-24b | Admin sign-in on the hash, both entry paths refuse to start | 7 | opus | M `APP`, M `admin_wsgi.py`, M `admin_ui.py`, M `tests/admin/conftest.py`, M `tests/admin/test_viewer_login.py`, M `AS test_admin_password_hash.py` | `app.credentials_match` delegates to `verify_admin_credentials`; `app.ADMIN_PASSWORD` default `""` (still the `_password_hash` input until V272-33); `admin_app` setenvs `ADMIN_ENV=production` and `ADMIN_PASSWORD_HASH` = pbkdf2:sha256:1 hash of "admin"; `enforce_startup()` in admin_wsgi.py (after setup_logging, before record_boot) and in admin_ui.py `__main__` (before `_maybe_exec_gunicorn`) |
| V272-25 | Set-password script | 7 | sonnet | C `scripts/ops/set_admin_password.py`, C `tests/scripts/test_set_admin_password.py` | `set_admin_password.rewrite_env_line(text: str, key: str, value: str) -> str`; `write_hash(path: Path, pw_hash: str) -> None`; `main(argv=None, *, ask=getpass.getpass) -> int` (`--env-path`; prints `ok`); `KEY = "ADMIN_PASSWORD_HASH"`, `HASH_METHOD = "scrypt"` |
| V272-25b | `ADMIN_PASSWORD` leaves schema, compose, CI and the read-only smoke | 7 | sonnet | M `CFG`, M `.env.example`, M `DC`, M `DY` (two smoke steps + new step), M `scripts/dev/readonly_smoke.py`, M `tests/scripts/test_readonly_smoke.py`, M `tests/scripts/test_set_admin_password.py`, M `AS test_admin_password_hash.py` | `ADMIN_PASSWORD` not in `config.FIELDS`; default-credentials warning gone; deploy.yml step `Hash the smoke admin password inside the image` → `$CI_ADMIN_PASSWORD_HASH`, admin smoke runs `ADMIN_ENV=production`; `readonly_smoke.smoke_env_text` writes `ADMIN_ENV=production` + single-quoted scrypt hash |
| V272-26 | C tables: TOTP, tokens, security events, session epoch | 7b | opus | M `SCH`, C `MIG v272_002_auth_layer.py`, M `swingbot/core/db/grants.py`, M `tests/db/test_unknown_field_round_trip.py`, C `tests/db/test_v272_auth_schema.py` | `admin_totp` (`account` text PK promoted, `secret_enc`, `enrolled_at`, `last_used_step` bigint, `recovery_hashes` JSONB default `[]`); `api_tokens` (`id` bigserial, name/prefix/secret_hash/scope/created_by NOT NULL, created_at default now(), expires_at NOT NULL, last_used_at, revoked_at; `api_tokens_scope_ck`, unique `api_tokens_prefix_uq`); `security_events` (`id`, `ts` default now(), `kind`, `principal`, `ip`, `outcome`, detail = `doc`; `security_events_ts_idx`); `admin_session_epoch` (`account` PK, `epoch` bigint default 0); revision `v272_002` (down `v272_001`) with literal `GRANTS`; WRITERS admin-only for the three, `security_events` frozenset(); `APPEND_ONLY["security_events"] = _BOTH` |
| V272-26b | The auth tables' columns, grants and constraints on a live database | 7b | sonnet | M `tests/db/test_v272_auth_schema.py` | — (proofs: append-only for both app roles, admin-only writes, prefix/scope constraints, downgrade to v272_001) (split from V272-26) |
| V272-27 | Security-event store and recorder | 7b | sonnet | C `REPO security_events.py`, C `swingbot/admin/security_log.py`, C `tests/db/test_security_events_repository.py`, C `AS test_security_events.py` | `SecurityEventsRepository.append(kind, outcome, *, principal, ip, detail=None, conn=None) -> None`; `.recent(n=50, *, conn=None) -> list[dict]` (`{ts iso, kind, principal, ip, outcome, detail}`, newest first); `.prune(before, *, conn=None) -> int`; `security_events_repo()`; `security_events.RETENTION_DAYS = 365` (re-exported by security_log); `security_log.EVENT_KINDS` (login, totp, recovery_code, totp_enrol, totp_disable, recovery_regenerate, token_create, token_use, token_revoke, settings_change, restart_request, restart_outcome); `security_log.record(kind, outcome, *, principal=None, detail=None) -> None`; `security_log.clean_detail(detail) -> dict`; `OUTCOME_MAX=40`, `TEXT_MAX=200`, `LIST_MAX=50` |
| V272-27b | Owner-run retention prune and its `deploy.sh` call | 7b | sonnet | C `scripts/ops/prune_security_events.py`, M `DSH`, M `tests/db/test_security_events_repository.py` | `prune_security_events.main(argv=None, *, engine_factory=_owner_engine, now=None) -> int` (`--days`, prints `pruned <n>`, owner URL via `config.migration_database_url()`); deploy.sh guarded call after the second migration, `\|\| echo WARNING` (split from V272-27) |
| V272-28 | TOTP core, Fernet, QR and the two pins | 8 | sonnet | C `swingbot/admin/totp.py`, M `requirements.txt`, C `AS test_totp.py` | `totp.STEP_S = 30`; `totp.code_at(secret: bytes, step: int, digits: int = 6) -> str`; `totp.verify_totp(secret: bytes, code: str, last_step: int \| None, now: float \| None = None) -> int \| None` (±1 step, refuses `<= last_step`); `totp.new_secret() -> bytes`; `totp.b32(secret: bytes) -> str`; `totp.provisioning_uri(secret: bytes, account: str, issuer: str = "bomeo-capital") -> str`; `totp.qr_svg_data_uri(uri: str) -> str`; `totp.encrypt_secret(secret: bytes, key: str) -> str`; `totp.decrypt_secret(token: str, key: str) -> bytes`; `totp.TotpKeyMissing(Exception)` |
| V272-29 | Separate TOTP limiter on IP and account | 8 | sonnet | M `swingbot/admin/login_limiter.py`, M `tests/admin/conftest.py`, C `AS test_totp_limiter.py` | `login_limiter.TOTP_LIMITER = LoginLimiter()`; `login_limiter.totp_keys(account: str) -> tuple[str, str]` (`ip:<key>`, `acct:<account>`); `login_limiter.attempt_totp(account: str, verify: Callable[[], bool]) -> Attempt` |
| V272-30 | TOTP store, enrolment and recovery codes | 8 | sonnet | C `REPO admin_totp.py`, C `swingbot/admin/two_factor.py`, C `tests/db/test_admin_totp_repository.py`, M `tests/db/test_unknown_field_round_trip.py`, C `AS test_recovery_codes.py` | `AdminTotpRepository.get(key_value=None, *, conn=None) -> dict \| None`, `.start_enrolment(secret_enc: str, *, conn=None)`, `.confirm(recovery_hashes: list[str], *, conn=None)`, `.claim_step(step: int, *, conn=None) -> bool` (atomic `last_used_step < step`), `.use_recovery(index: int, *, conn=None) -> bool`, `.replace_recovery(hashes: list[str], *, conn=None)`, `.disable(*, conn=None)` (start_enrolment/confirm/replace_recovery/disable return `bool`); `admin_totp_repo()`; `two_factor.ACCOUNT = "admin"`; `enrolled() -> bool`; `key_available() -> bool`; `begin_enrolment() -> dict` (`qr_svg`, `secret_b32`); `confirm_enrolment(code: str) -> list[str] \| None`; `check_code(code: str) -> bool`; `check_recovery_code(code: str) -> bool`; `new_recovery_codes() -> tuple[list[str], list[str]]`; `status() -> dict`; `pending() -> bool`; `AlreadyEnrolled(Exception)`; `RECOVERY_COUNT = 10`; `RECOVERY_ALPHABET`; `totp.TotpKeyMissing` propagates (503) |
| V272-30b | TOTP enrolment routes and access rows | 8 | sonnet | C `SEC`, M `swingbot/admin/api_v1/__init__.py`, M `AX`, C `AS test_totp_enrolment.py` | routes `GET /api/v1/system/security` → `{"totp": {enrolled, pending, enrolled_at, recovery_codes_left, key_available}}`, `POST /api/v1/system/security/totp/enrol`, `POST /api/v1/system/security/totp/confirm`; `security.KEY_MISSING`, `ALREADY_ENROLLED`, `NOTHING_PENDING`, `WRONG_CODE`; confirm wrong code 400 `totp_invalid`, 409 `conflict`, 503 `unavailable` |
| V272-31 | Two-step admin login — the password step | 8b | opus | M `SES`, M `APP`, M `tests/admin/test_api_v1_session.py`, C `AS test_totp_login.py` | `app.issue_admin_session(username: str) -> dict`; `session.totp_state()` (fails closed), `session._start_session` (every finished sign-in; V272-33 bumps the epoch here, not in `issue_admin_session`); `session.PENDING_TTL_S = 300`; `POST /api/v1/session` → `{"step": "totp"}` when enrolled; 503 `unavailable` (enrolled, no key) |
| V272-31b | Two-step admin login — the code step | 8b | opus | M `SES`, M `ACC` (`EXEMPT_PATHS`), M `AX`, M `AS test_totp_login.py` | `POST /api/v1/session/totp` body `{"code"}` or `{"recovery_code"}` → identity; errors 400 `totp_invalid` / `totp_expired`, 429 `rate_limited`, 503 `unavailable` |
| V272-32 | Regenerate recovery codes or disable 2FA behind a fresh code | 8b | sonnet | M `SEC`, M `swingbot/admin/two_factor.py`, M `AX`, C `AS test_totp_manage.py` | `POST /api/v1/system/security/recovery-codes` `{"code"}` → `{"recovery_codes": [...]}`; `DELETE /api/v1/system/security/totp` `{"code"}`; `two_factor.regenerate_recovery_codes()`, `two_factor.disable()`; 409 `not_enrolled`; `TotpKeyMissing` → 503 `unavailable` |
| V272-32b | `reset_admin_totp.py` and `rotate_totp_key.py` | 8b | sonnet | C `scripts/ops/reset_admin_totp.py`, C `scripts/ops/rotate_totp_key.py`, C `AS test_rotate_totp_key.py`, M `AS test_totp_manage.py` | `rotate_totp_key.reencrypt(token: str, old_key: str, new_key: str) -> str`; `rotate_totp_key.main(argv=None, *, new_key=None, repo=None)` (no stored secret: writes a new key only); `reset_admin_totp.main(argv=None, *, ask=input, repo=None) -> int` |
| V272-33 | Session epoch store, cache and script bumps | 9 | opus | C `REPO admin_session_epoch.py`, C `swingbot/admin/session_epoch.py`, M `scripts/ops/set_admin_password.py`, M `scripts/ops/reset_admin_totp.py`, M `tests/scripts/test_set_admin_password.py`, M `AS test_totp_manage.py`, C `AS test_admin_session_epoch.py`, C `tests/db/test_admin_session_epoch_repository.py` | `AdminSessionEpochRepository.current(*, conn=None) -> int`, `.bump(*, conn=None) -> int`; `session_epoch.TTL_S = 5.0`; `current_epoch() -> int`; `bump_epoch() -> int`; `reset_cache() -> None`; `set_admin_password.main(argv=None, *, ask=getpass.getpass, bump=None)`, `reset_admin_totp.main(argv=None, *, ask=input, repo=None, bump=None)` (bump failure: write stands, exit 2) |
| V272-33b | Session epoch replaces password-hash pinning | 9 | opus | M `APP`, M `SES`, M `swingbot/admin/events/stream.py`, M `tests/admin/conftest.py`, M `tests/admin/test_viewer_login.py`, M `tests/admin/test_event_stream.py`, M `tests/admin/test_api_v1_session.py`, M `AS test_totp_login.py` | `app.ADMIN_IDLE_S = 7 * 86400`; `PERMANENT_SESSION_LIFETIME = 30 days`; admin session keys `admin_authed`, `role`, `epoch`, `seen`; `_password_hash` deleted; `stream._PRINCIPAL_KEYS` = `("admin_authed", "epoch", "seen", "role", "user_id", "credential_version", "username")`; `app.SEEN_REFRESH_S = 60`; `issue_admin_session` → `{"admin_authed": True, "role": "admin"}`; `session._signed_in_fields` bumps the epoch for an admin |
| V272-34 | Token store and minting | 9 | sonnet | C `REPO api_tokens.py`, C `swingbot/admin/api_tokens.py`, C `tests/db/test_api_tokens_repository.py`, C `AS test_api_tokens.py`, M `tests/db/test_unknown_field_round_trip.py` | `ApiTokensRepository.create(...)-> dict`, `.by_prefix(prefix: str, *, conn=None) -> dict \| None`, `.get(token_id: int, *, conn=None) -> dict \| None`, `.list_all(*, conn=None) -> list[dict]`, `.revoke(token_id: int, at: datetime, *, conn=None) -> bool`, `.touch(token_id: int, at: datetime, *, conn=None) -> None`; `api_tokens_repo()`; `api_tokens.TOKEN_SCOPES = ("read", "admin")`, `DEFAULT_DAYS = 30`, `MAX_DAYS = 365`; `mint(name: str, scope: str, expires_days: int, created_by: str) -> tuple[str, dict]` (token `sb_<8 hex>_<urlsafe 43>`); `parse_token(raw: str) -> tuple[str, str] \| None`; `public_token(row) -> dict`; `hash_secret`, `NAME_MAX = 80`; `public_token` keys `id, name, prefix, scope, created_by, created_at, expires_at, last_used_at, revoked_at, state` |
| V272-34b | Token Settings routes | 9 | sonnet | M `SEC`, M `AX`, M `AS test_api_tokens.py` | `GET /api/v1/system/tokens` → `{"tokens": [...]}`; `POST` → 201 `{"token", "item"}` or 400 `invalid`; `DELETE /api/v1/system/tokens/<int:token_id>` → `{"item"}`, idempotent, 404 `not_found` |
| V272-35 | Bearer resolution and token scope | 9 | opus | M `swingbot/admin/api_tokens.py`, M `ACC`, M `tests/admin/test_access.py`, C `AS test_token_scope.py` | `api_tokens.resolve_bearer(header: str \| None, now: datetime) -> dict \| None` (principal `{"role": "token_read" \| "token_admin", "username": "token:<prefix>", "user_id": None, "token_id": int}`); `api_tokens.token_still_valid(token_id: int, now: datetime) -> bool`; `api_tokens.TOUCH_EVERY_S = 60`; `access.TOKEN_NEVER: tuple[str, ...]`; `access.TOKEN_ADMIN_ALLOW: tuple[tuple[str, str], ...]`; `access.token_allowed(scope: str, method: str, path: str) -> bool`; `access.TOKEN_ROLES`, `access.SESSION_PATH` (GET/HEAD on exactly `/api/v1/session` allowed before TOKEN_NEVER); `check_access` decides a token before `EXEMPT_PATHS`; no token reaches any v1 write |
| V272-35b | Bearer principal in app, session identity and SSE re-check | 9 | opus | M `APP` (`_principal_for_request`), M `SES` (`_SHOWN_ROLE`), M `swingbot/admin/events/stream.py`, M `AS test_token_scope.py` | a Bearer header is judged by its token alone; `_identity` shows token roles as viewer/admin; `_revalidator` token branch; `conditional._principal` unchanged (pinned by test) |
| V272-36 | `auth` fixture becomes an admin-scope API token; writes move to sessions; every route classified for tokens | 10 | opus | M `tests/admin/conftest.py` (`auth` → Bearer, new `sign_in_admin`), M the write-call-site tests listed in its task, C `AS test_token_route_classification.py` | fixture `auth` returns `{"Authorization": "Bearer <minted admin-scope token>"}` (name kept; needs the DB); `sign_in_admin(client)`; Basic still accepted after this task |
| V272-36b | HTTP Basic removed from all four readers | 10 | opus | M `APP` (`require_auth`), M `swingbot/admin/api_v1/auth.py`, M `swingbot/admin/api_v1/conditional.py`, M `swingbot/admin/events/stream.py`, M `swingbot/admin/login_limiter.py`, M the Basic tests listed in its task, C `AS test_basic_refused.py` | `login_limiter.attempt` (Basic) deleted, `Attempt` kept; **no push between V272-36b and V272-37** (CI SPA smoke still uses Basic) |
| V272-37 | Python scripts sign in with an API token | 10 | sonnet | C `scripts/ops/api_auth.py`, C `tests/scripts/test_api_auth.py`, M `scripts/dev/smoke_spa.py`, M `scripts/dev/time_admin_routes.py`, M `scripts/dev/ui_screenshot_diff.py`, M `scripts/dev/guide_layout_check.py`, M `scripts/ops/admin_browser_probe.py`, M `scripts/ops/admin_endpoint_timing.py`, M their tests | `api_auth.bearer_headers(env: Mapping[str, str]) -> dict[str, str]` (`SWINGBOT_API_TOKEN`); `api_auth.dev_totp(env: Mapping[str, str]) -> str \| None` (`ADMIN_TOTP_SEED_DEV`, only with `ADMIN_ENV=development`); a token always wins, password sign-in only against a local base; `smoke_spa --from-config` with no token SKIPs health |
| V272-37b | Browser scripts sign in with an API token | 10 | sonnet | C `frontend/scripts/auth-lib.mjs`, C `frontend/scripts/auth-lib.test.mjs`, M the seven `frontend/scripts/*.mjs` | `auth-lib.mjs` `authHeaders(env)`, `signInLocal(page, env)` |
| V272-38 | Security events at sign-in, 2FA and token call sites | 10 | sonnet | M `SES`, M `SEC`, M `swingbot/admin/api_tokens.py`, M `AS test_security_events.py` | `api_tokens.use_event_due(last_used_at, now) -> bool` (first touch per clock hour); `security_log` imported lazily in `api_tokens`; mint/revoke events in `tokens_mint`/`tokens_revoke` |
| V272-38b | Settings and restart events, and the security-events route | 10 | sonnet | M `SYS`, M `swingbot/core/infra/restart_requests.py`, M `ACC` (`TOKEN_NEVER`), M `AX`, M `AS test_security_events.py` | `GET /api/v1/system/security-events` → `{"events": [{"ts", "kind", "principal", "ip", "outcome", "detail"}]}` (last 50); not token-readable |
| V272-39 | Two-step sign-in in the session store and API client | 11 | sonnet | M `FE stores/session.store.ts`, M `FE stores/session.store.spec.ts`, M `FE api/api-client.ts`, M `FE api/models.ts`, M `FE auth/write-calls.ts`, M `FE auth/write-calls.spec.ts` | `SessionState.step: 'password' \| 'totp'`; `SessionStore.submitCode(code: string, recovery: boolean)`, `cancelTotp()`; `ApiClient.loginTotp(body: {code?: string; recovery_code?: string})`; `totp_expired` → back to the password step |
| V272-39b | Login form code step and "use a recovery code" | 11 | sonnet | M `FE ui/form-controls.ts` (`TextInput.inputmode`), M `FE shell/login/login.ts`, M `FE shell/login/login.html`, M `FE shell/login/login.component.scss`, C `FE shell/login/login-totp.spec.ts` | `CODE_PATTERN`; `TextInput.inputmode` input |
| V272-40 | Security client methods and tab-scoped `SecurityStore` | 11 | sonnet | M `FE api/api-client.ts`, M `FE api/models.ts`, M `FE auth/write-calls.ts`, C `FE stores/security.store.ts`, C `FE stores/security.store.spec.ts` | `SecurityStatus`, `ApiToken`, `MintedToken` models; one-time secrets live only in the tab-provided store |
| V272-40b | System → Security tab (2FA, recovery codes, tokens) | 11 | sonnet | C `FE workspaces/system/security-tab.ts`, C `FE workspaces/system/security-tab.component.scss`, C `FE workspaces/system/security-tab.spec.ts`, M `FE workspaces/system/system.ts`, M `FE stores/system.store.ts`, M `FE stores/system.store.spec.ts`, M `FE workspaces/system/system.spec.ts`, M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | `SystemTab` gains `'security'` (admin only, last tab); layout-audit route count 37 → 38 |
| V272-41 | Security-log panel on System → Logs | 11 | sonnet | C `FE workspaces/system/security-log-panel.ts`, C `FE workspaces/system/security-log-panel.component.scss`, C `FE workspaces/system/security-log-panel.spec.ts`, M `FE workspaces/system/logs-tab.ts`, M `FE workspaces/system/logs-tab.spec.ts`, M `FE workspaces/system/logs-tab.component.scss`, M `FE api/api-client.ts`, M `FE api/models.ts` | `SecurityEvent` model; `ApiClient.securityEvents()` |
| V272-42 | Part C rollout: cut D on production, admin password hash (row 6) | 12 | opus | M `SECDOC rollout-log.md`, M `.env.example`, M `deploy/hetzner-setup.sh` | production: hash set inside the cut-C admin before cut D's merge (hidden-prompt snippet), new password (row 6), plaintext `ADMIN_PASSWORD` line removed after the cut-D sign-in is verified |
| V272-42b | 2FA, TOTP key rotation (row 7) and API tokens on production | 12 | opus | M `SECDOC rotation.md` (row 7, `## API tokens`), M `SECDOC rollout-log.md`, M `tests/scripts/test_rotation_check.py` | production: 2FA enrolled, first `ADMIN_TOTP_KEY` set then rotated; read tokens `vm-smoke` (365 d, VM `.env`) and `laptop-scripts` (90 d, main checkout `.env`); deploy smoke checks health again |
| V272-43 | Self-attack tool and the local mutating pass | 12 | opus | C `scripts/ops/self_attack.py`, C `tests/scripts/test_self_attack.py` | `self_attack.Probe(name, target, request, expected)`; `self_attack.mutating_routes(url_map) -> list[tuple[str, str]]`; `self_attack.main(argv) -> int`; `Result`, `get_routes`, `wrong_codes`, `next_code`, `sweep`, `run_steps`, `redact`, `results_markdown`, `LOCAL_ORDER`, `Local` |
| V272-43b | Live read-only self-attack and the spec's Results | 12 | opus | M `scripts/ops/self_attack.py`, M `tests/scripts/test_self_attack.py`, M `docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md` (`## Results`) | `Live(base, env, session_factory, *, url_map=None, remote=None, cookie_reader=None)`, `LIVE_ORDER`, `header_findings`, `counts_sql`, `parse_rows`, `count_drift`, `unexpected_events`; `main` takes exactly one of `--local` / `--live` |
| V272-44 | Docs, known traps and the Codex mirror | 12 | haiku | M `docs/claude/known-traps.md`, M `docs/claude/skills-tools.md`, M `CLAUDE.md`, M `AGENTS.md`, M `docs/deploy/DEPLOY_HETZNER.md`, M `.claude/skills/{replicate-prod-db,prod-incident,deploy,staff-engineer}`, M `.agents/skills` (sync_codex), M `tests/hooks/test_security_docs.py` | - |

## Context refs

```text
V272-1 | part: 1 | code: swingbot/config.py::Field, swingbot/config.py::_apply_env, swingbot/admin/helpers.py::_build_env_text, swingbot/admin/helpers.py::build_settings_export_text, swingbot/admin/helpers.py::import_env_text, swingbot/admin/api_v1/system.py::_fields_by_key, swingbot/admin/api_v1/system.py::_settings_document, swingbot/admin/api_v1/system.py::_effective_form, swingbot/admin/api_v1/system.py::_diff_for, .env.example, tests/suites.toml, tests/admin_perf/conftest.py, tests/infra/test_env_example_sync.py, +tests/admin_security/conftest.py, +tests/admin_security/test_internal_fields.py | spec: Part A — Blast-radius reduction; Part C — Auth layer; Testing | needs: -
V272-1b | part: 1 | code: swingbot/admin/helpers.py::_build_env_text, swingbot/admin/helpers.py::build_settings_export_text, swingbot/admin/helpers.py::import_env_text, swingbot/admin/api_v1/system.py::_fields_by_key, swingbot/admin/api_v1/system.py::_settings_document, swingbot/admin/api_v1/system.py::_effective_form | spec: Part C — Auth layer; Testing | needs: V272-1
V272-2 | part: 1 | code: swingbot/config.py::_process_role, swingbot/config.py::_apply_env, swingbot/config.py::reload, swingbot/core/db/engine.py::get_engine, swingbot/core/db/side_engine.py::_url, swingbot/core/db/notify.py::listen, swingbot/core/db/migrations/env.py::run_migrations_online, swingbot/core/db/migrations/env.py::run_migrations_offline, +tests/infra/test_role_database_url.py | spec: Part A — Blast-radius reduction; Contradictions found | needs: V272-1
V272-3 | part: 1b | code: +deploy/db/roles.sql, +swingbot/core/db/grants.py, +scripts/ops/apply_db_roles.py, deploy/deploy.sh, tests/db/conftest.py::db_engine, tests/db/conftest.py::_create_database, tests/db/conftest.py::_worker_database, swingbot/core/db/schema.py::register, +tests/db/test_role_grants.py, +tests/db/test_grant_matrix.py | spec: Part A — Blast-radius reduction; Testing; Blast radius and rollback | needs: V272-2
V272-3b | part: 1b | code: +scripts/ops/apply_db_roles.py, deploy/deploy.sh, +tests/db/test_apply_db_roles.py | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-3
V272-3c | part: 1b | code: tests/db/conftest.py::db_engine, tests/db/conftest.py::_create_database, tests/db/conftest.py::_worker_database, +tests/db/test_role_grants.py, swingbot/core/db/grants.py | spec: Part A — Blast-radius reduction; Testing | needs: V272-3b
V272-4 | part: 2 | code: +swingbot/admin/security_headers.py, swingbot/admin/app.py::_gzip_response, swingbot/admin/app.py, +tests/admin_security/test_security_headers.py | spec: Part A — Blast-radius reduction; Decisions; Testing | needs: V272-1
V272-5 | part: 2 | code: +frontend/src/theme-boot.js, frontend/src/index.html, frontend/angular.json, frontend/src/app/ui/primitives.spec.ts, +scripts/dev/csp_bundle_check.py, +tests/scripts/test_csp_bundle_check.py | spec: Part A — Blast-radius reduction; Decisions | needs: V272-4
V272-5b | part: 2 | code: +scripts/dev/csp_bundle_check.py, +tests/scripts/test_csp_bundle_check.py, frontend/angular.json | spec: Part A — Blast-radius reduction; Decisions | needs: V272-5
V272-6 | part: 2 | code: +swingbot/admin/request_budget.py, swingbot/admin/login_limiter.py::LoginLimiter, swingbot/admin/login_limiter.py::client_key, swingbot/admin/api_v1/access_hook.py::enforce_access, swingbot/admin/events/stream.py::events, swingbot/admin/events/broker.py, tests/admin/conftest.py::_clear_login_limiter, +tests/admin_security/test_request_budget.py | spec: Part A — Blast-radius reduction; Error handling; Testing | needs: V272-1
V272-6b | part: 2 | code: swingbot/admin/events/stream.py::events, swingbot/admin/events/broker.py | spec: Part A — Blast-radius reduction; Error handling | needs: V272-6
V272-7 | part: 2b | code: +scripts/dev/measure_spa_polling.py, +tests/scripts/test_measure_spa_polling.py, +docs/security/request-budget.md, frontend/scripts/browse-lib.mjs, swingbot/config.py | spec: Part A — Blast-radius reduction | needs: V272-6
V272-7b | part: 2b | code: swingbot/config.py, .env.example, +docs/security/request-budget.md | spec: Part A — Blast-radius reduction | needs: V272-7
V272-8 | part: 3 | code: swingbot/core/db/schema.py::register, swingbot/core/db/schema.py::standard_columns, swingbot/core/db/events.py, swingbot/core/db/grants.py, swingbot/core/db/migrations/versions/v267_001_plan_rth_cf.py, +swingbot/core/db/migrations/versions/v272_001_restart_requests.py, tests/db/test_v267_plan_rth_cf_schema.py, tests/db/test_unknown_field_round_trip.py, +tests/db/test_v272_restart_schema.py | spec: Part A — Blast-radius reduction; Decisions; Testing | needs: V272-3
V272-8b | part: 3 | code: swingbot/core/db/repositories/admin_users.py, swingbot/core/db/repositories/base.py, +swingbot/core/db/repositories/restart_requests.py, +tests/db/test_restart_requests_repository.py | spec: Part A — Blast-radius reduction | needs: V272-8
V272-9 | part: 3 | code: swingbot/admin/api_v1/system.py::restart_bot, swingbot/admin/api_v1/system.py::save_settings, swingbot/admin/api_v1/system.py::_settings_document, swingbot/admin/login_limiter.py::client_key, swingbot/admin/app.py::resolve_principal, tests/admin/access_expectations.py, tests/admin/test_api_v1_system_scan.py, tests/admin/test_api_v1_system_settings.py, +swingbot/core/infra/restart_requests.py, +tests/admin_security/test_bot_restart_requests.py | spec: Part A — Blast-radius reduction; Error handling; Decisions | needs: V272-8b
V272-9b | part: 3 | code: swingbot/admin/helpers.py::_restart_bot_container, swingbot/admin/helpers.py::_hot_reload_bot_container, swingbot/admin/helpers.py::_get_bot_container, swingbot/admin/app.py, requirements.txt, docker-compose.yml, tests/db/test_compose.py, +tests/infra/test_compose_security.py | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-9
V272-10 | part: 3 | code: swingbot/core/infra/restart_requests.py, bot.py, swingbot/core/infra/deploy_marker.py::record_boot, +tests/infra/test_restart_resolution.py | spec: Part A — Blast-radius reduction; Decisions | needs: V272-9
V272-11 | part: 3b | code: +scripts/ops/restart_watcher.py, +tests/scripts/test_restart_watcher.py, .gitattributes, tests/scripts/conftest.py::working_bash, docker-compose.yml | spec: Part A — Blast-radius reduction; Error handling; Decisions | needs: V272-8b
V272-11b | part: 3b | code: +deploy/systemd/swing-restart-watcher.service, +scripts/ops/install_restart_watcher.sh, scripts/ops/install_heartbeat_watch_cron.sh, tests/scripts/test_restart_watcher.py, .gitattributes, deploy/hetzner-setup.sh | spec: Part A — Blast-radius reduction | needs: V272-11
V272-12 | part: 3b | code: frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/stores/system.store.ts, frontend/src/app/stores/system.store.spec.ts, frontend/src/app/workspaces/system/scan-tab.ts, frontend/src/app/workspaces/system/system.spec.ts, frontend/src/app/auth/write-calls.ts | spec: Part A — Blast-radius reduction; Error handling | needs: V272-9
V272-12b | part: 3b | code: frontend/src/app/workspaces/system/scan-tab.ts, frontend/src/app/workspaces/system/scan-tab.spec.ts, frontend/src/app/workspaces/system/settings-tab.ts, frontend/src/app/workspaces/system/settings-tab.component.scss, frontend/src/app/workspaces/system/settings-tab.spec.ts, frontend/src/app/workspaces/system/system.ts | spec: Part A — Blast-radius reduction | needs: V272-12
V272-13 | part: 4 | code: Dockerfile, docker-compose.yml, tests/infra/test_compose_security.py, tests/db/test_compose.py | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-9, V272-9b
V272-14 | part: 4 | code: swingbot/admin/helpers.py::_write_env_text, swingbot/core/infra/env_snapshot.py::take_snapshot, swingbot/core/infra/env_snapshot.py::_copy_private, scripts/ops/env_set.py::write_in_place, tests/infra/test_env_snapshot.py, tests/admin/test_settings_env_snapshot.py, +tests/admin_security/test_env_write_in_place.py | spec: Part A — Blast-radius reduction; Error handling | needs: V272-13
V272-14b | part: 4 | code: deploy/deploy.sh, deploy/hetzner-setup.sh, scripts/ops/rollback_to.sh, tests/scripts/test_deploy_records.py, tests/rollback/test_rollback_to_shape.py, +tests/hooks/test_deploy_ownership.py | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-13, V272-14
V272-15 | part: 4 | code: +scripts/dev/readonly_smoke.py, +tests/scripts/test_readonly_smoke.py, scripts/dev/profile_scan_phases.py, docker-compose.yml | spec: Part A — Blast-radius reduction; Error handling | needs: V272-14
V272-15b | part: 4 | code: scripts/dev/readonly_smoke.py, tests/scripts/test_readonly_smoke.py, +docs/security/rollout-log.md, docker-compose.yml | spec: Part A — Blast-radius reduction; Error handling | needs: V272-15, V272-14b
V272-16 | part: 5 | code: +scripts/ops/secret_scan.sh, +tests/hooks/test_security_docs.py, tests/scripts/conftest.py::_working_bash | spec: Part B — Audit and rotation (production, through `mirror-prod`); Testing | needs: -
V272-16b | part: 5 | code: +docs/security/2026-12-secret-scan.md, tests/hooks/test_security_docs.py::+test_the_findings_table_is_complete, scripts/ops/secret_scan.sh | spec: Part B — Audit and rotation (production, through `mirror-prod`) | needs: V272-16
V272-17 | part: 5 | code: docs/security/2026-12-secret-scan.md, deploy/hetzner-setup.sh, tests/hooks/test_security_docs.py::+test_harden_only_installs_and_configures_without_a_repo_url | spec: Part B — Audit and rotation (production, through `mirror-prod`) | needs: V272-16b
V272-18 | part: 5 | code: .github/workflows/deploy.yml, .github/workflows/pin-stable-image.yml, .github/workflows/registry-retention.yml, tests/dev/test_deploy_hold_job.py::test_the_hold_job_runs_first_and_publishes_held, +tests/hooks/test_workflow_security.py | spec: Part B — Audit and rotation (production, through `mirror-prod`); Testing | needs: -
V272-19 | part: 5b | code: +deploy/ci_entry.sh, +tests/hooks/test_ci_entry.py, deploy/hetzner-setup.sh, tests/scripts/conftest.py::_working_bash | spec: Part B — Audit and rotation (production, through `mirror-prod`); Blast radius and rollback | needs: V272-17
V272-19b | part: 5b | code: .github/workflows/deploy.yml, scripts/ops/hold_notice.sh, tests/dev/test_deploy_hold_job.py, tests/dev/test_ci_db_image.py::test_the_deploy_waits_for_and_passes_the_db_image, tests/hooks/test_workflow_security.py::+test_every_ssh_step_sends_one_verb_line_and_nothing_else | spec: Part B — Audit and rotation (production, through `mirror-prod`); Blast radius and rollback | needs: V272-18, V272-19
V272-20 | part: 6 | code: docs/security/rollout-log.md, scripts/ops/apply_db_roles.py::main, scripts/ops/install_restart_watcher.sh, scripts/ops/env_set.py::set_value, scripts/ops/env_set.py::write_in_place, deploy/deploy.sh | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-3b, V272-10, V272-11, V272-11b, V272-12b, V272-15b
V272-21 | part: 6 | code: docs/security/rollout-log.md, deploy/deploy.sh, scripts/dev/readonly_smoke.py::main, swingbot/admin/helpers.py::_write_in_place, swingbot/core/infra/env_snapshot.py::snapshot_quietly | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-20, V272-14b, V272-15b
V272-21b | part: 6 | code: swingbot/config.py::FIELDS, swingbot/config.py::_MODE_FALLBACK, .env.example, tests/admin_security/test_internal_fields.py::+test_csp_mode_falls_back_to_enforce_on_a_typo, tests/admin_security/test_internal_fields.py::+test_csp_is_enforced_by_default_and_in_the_example, scripts/ops/admin_browser_probe.py::ROUTES, docs/security/rollout-log.md | spec: Part A — Blast-radius reduction; Blast radius and rollback | needs: V272-5, V272-7b, V272-21
V272-22 | part: 6 | code: deploy/hetzner-setup.sh, deploy/deploy.sh, docs/deploy/DEPLOY_HETZNER.md, tests/hooks/test_security_docs.py::+test_only_an_ssh_github_url_is_accepted, tests/hooks/test_security_docs.py::+test_the_github_host_key_is_pinned_once_when_the_fingerprint_matches, tests/hooks/test_security_docs.py::+test_a_github_host_key_with_another_fingerprint_is_refused, tests/hooks/test_security_docs.py::+test_the_ssh_config_sends_the_deploy_key_to_github_only_and_once, tests/hooks/test_security_docs.py::+test_the_bootstrap_checks_the_url_then_clones_as_the_deploy_user, tests/hooks/test_security_docs.py::+test_no_deploy_doc_puts_a_token_in_a_clone_url | spec: Part B — Audit and rotation (production, through `mirror-prod`) | needs: V272-14b, V272-17, V272-19
V272-22b | part: 6 | code: docs/security/rollout-log.md, deploy/hetzner-setup.sh, scripts/ops/rollback_to.sh, scripts/ops/pitr_resolve.py | spec: Part B — Audit and rotation (production, through `mirror-prod`); Blast radius and rollback | needs: V272-19b, V272-21b, V272-22
V272-23 | part: 6b | code: +scripts/ops/rotation_check.py, +tests/scripts/test_rotation_check.py, .env.example, deploy/hetzner-setup.sh, .gitattributes, swingbot/admin/helpers.py::_load_or_create_secret_key | spec: Part B — Audit and rotation (production, through `mirror-prod`); Blast radius and rollback | needs: V272-22
V272-23b | part: 6b | code: +docs/security/rotation.md, tests/scripts/test_rotation_check.py::+test_rows_1_to_5_8_and_9_are_rotated_and_verified, tests/scripts/test_rotation_check.py::+test_every_extra_rotation_from_the_scan_is_carried_and_done, docs/security/2026-12-secret-scan.md, docs/security/rollout-log.md, scripts/ops/env_set.py, scripts/ops/apply_db_roles.py::main | spec: Part B — Audit and rotation (production, through `mirror-prod`); Blast radius and rollback | needs: V272-16b, V272-20, V272-22b, V272-23
V272-24 | part: 7 | code: +swingbot/admin/admin_password.py, swingbot/admin/principals.py::_dummy_hash, +tests/admin_security/test_admin_password_hash.py | spec: Part C — Auth layer; Testing | needs: V272-1
V272-24b | part: 7 | code: swingbot/admin/app.py::credentials_match, swingbot/admin/app.py::login_session_fields, admin_wsgi.py, admin_ui.py, tests/admin/conftest.py::admin_app, tests/admin/test_viewer_login.py::+test_the_env_admin_is_checked_against_the_hash_not_the_plaintext, tests/admin_security/test_admin_password_hash.py | spec: Part C — Auth layer; Testing | needs: V272-24
V272-25 | part: 7 | code: +scripts/ops/set_admin_password.py, +tests/scripts/test_set_admin_password.py, swingbot/admin/helpers.py::_write_in_place, swingbot/core/infra/env_snapshot.py::snapshot_quietly, swingbot/admin/principals.py::validate_password | spec: Part C — Auth layer | needs: V272-14, V272-24b
V272-25b | part: 7 | code: swingbot/config.py::log_startup_config, .env.example, docker-compose.yml, .github/workflows/deploy.yml, scripts/dev/readonly_smoke.py::smoke_env_text, tests/scripts/test_readonly_smoke.py, tests/scripts/test_set_admin_password.py, tests/admin_security/test_admin_password_hash.py | spec: Part C — Auth layer | needs: V272-15b, V272-25
V272-26 | part: 7b | code: swingbot/core/db/schema.py::register, swingbot/core/db/grants.py, swingbot/core/db/migrations/versions/v272_001_restart_requests.py, +swingbot/core/db/migrations/versions/v272_002_auth_layer.py, tests/db/test_unknown_field_round_trip.py, +tests/db/test_v272_auth_schema.py | spec: Part C — Auth layer; Testing | needs: V272-3, V272-8
V272-26b | part: 7b | code: tests/db/test_v272_auth_schema.py, tests/db/conftest.py::db_conn | spec: Testing | needs: V272-26, V272-3c
V272-27 | part: 7b | code: +swingbot/core/db/repositories/security_events.py, +swingbot/admin/security_log.py, swingbot/core/db/repositories/settings_audit.py, swingbot/admin/login_limiter.py::client_key, +tests/db/test_security_events_repository.py, +tests/admin_security/test_security_events.py | spec: Part C — Auth layer; Testing | needs: V272-26b
V272-27b | part: 7b | code: +scripts/ops/prune_security_events.py, deploy/deploy.sh, tests/db/test_security_events_repository.py | spec: Part C — Auth layer | needs: V272-27, V272-3b
V272-28 | part: 8 | code: +swingbot/admin/totp.py, requirements.txt, Dockerfile, +tests/admin_security/test_totp.py | spec: Part C — Auth layer; Decisions | needs: V272-1
V272-29 | part: 8 | code: swingbot/admin/login_limiter.py::LoginLimiter, swingbot/admin/login_limiter.py::attempt_login, swingbot/admin/login_limiter.py::Attempt, tests/admin/test_login_limiter.py, +tests/admin_security/test_totp_limiter.py | spec: Part C — Auth layer | needs: -
V272-30 | part: 8 | code: +swingbot/core/db/repositories/admin_totp.py, +swingbot/admin/two_factor.py, swingbot/admin/principals.py::hash_password, +tests/db/test_admin_totp_repository.py, tests/db/test_unknown_field_round_trip.py, +tests/admin_security/test_recovery_codes.py | spec: Part C — Auth layer; Testing | needs: V272-26b, V272-28
V272-30b | part: 8 | code: +swingbot/admin/api_v1/security.py, swingbot/admin/api_v1/__init__.py, swingbot/admin/api_v1/users.py, tests/admin/access_expectations.py, +tests/admin_security/test_totp_enrolment.py | spec: Part C — Auth layer; Testing | needs: V272-30
V272-31 | part: 8b | code: swingbot/admin/api_v1/session.py::session_create, swingbot/admin/api_v1/session.py::_identity, swingbot/admin/app.py::login_session_fields, tests/admin/test_api_v1_session.py, +tests/admin_security/test_totp_login.py | spec: Part C — Auth layer; Testing | needs: V272-24b, V272-29, V272-30, V272-30b
V272-31b | part: 8b | code: swingbot/admin/api_v1/session.py, swingbot/admin/access.py, tests/admin/access_expectations.py, tests/admin_security/test_totp_login.py | spec: Part C — Auth layer; Testing | needs: V272-31
V272-32 | part: 8b | code: swingbot/admin/api_v1/security.py, swingbot/admin/two_factor.py, tests/admin/access_expectations.py, +tests/admin_security/test_totp_manage.py | spec: Part C — Auth layer | needs: V272-30b, V272-31b
V272-32b | part: 8b | code: +scripts/ops/reset_admin_totp.py, +scripts/ops/rotate_totp_key.py, +tests/admin_security/test_rotate_totp_key.py, tests/admin_security/test_totp_manage.py, scripts/ops/set_admin_password.py, swingbot/core/db/schema.py | spec: Part C — Auth layer; Part B — Audit and rotation (production, through `mirror-prod`) | needs: V272-32
V272-33 | part: 9 | code: +swingbot/core/db/repositories/admin_session_epoch.py, +swingbot/admin/session_epoch.py, scripts/ops/set_admin_password.py, scripts/ops/reset_admin_totp.py, tests/scripts/test_set_admin_password.py, tests/admin_security/test_totp_manage.py, +tests/admin_security/test_admin_session_epoch.py, +tests/db/test_admin_session_epoch_repository.py | spec: Part C — Auth layer; Testing | needs: V272-26b, V272-31b, V272-32b, V272-25b
V272-33b | part: 9 | code: swingbot/admin/app.py::_password_hash, swingbot/admin/app.py::_admin_session_valid, swingbot/admin/app.py::principal_from_session, swingbot/admin/api_v1/session.py, swingbot/admin/events/stream.py::_revalidator, swingbot/admin/events/stream.py::session_snapshot, tests/admin/conftest.py, tests/admin/test_event_stream.py, tests/admin/test_viewer_login.py, tests/admin/test_api_v1_session.py, tests/admin_security/test_totp_login.py | spec: Part C — Auth layer; Testing | needs: V272-33
V272-34 | part: 9 | code: +swingbot/core/db/repositories/api_tokens.py, +swingbot/admin/api_tokens.py, tests/db/test_unknown_field_round_trip.py, +tests/db/test_api_tokens_repository.py, +tests/admin_security/test_api_tokens.py | spec: Part C — Auth layer; Testing | needs: V272-26b
V272-34b | part: 9 | code: swingbot/admin/api_v1/security.py, tests/admin/access_expectations.py, tests/admin_security/test_api_tokens.py | spec: Part C — Auth layer; Testing | needs: V272-34, V272-30b
V272-35 | part: 9 | code: swingbot/admin/api_tokens.py, swingbot/admin/access.py::check_access, swingbot/admin/access.py, tests/admin/test_access.py, +tests/admin_security/test_token_scope.py | spec: Part C — Auth layer; Decisions | needs: V272-33b, V272-34b
V272-35b | part: 9 | code: swingbot/admin/app.py::resolve_principal, swingbot/admin/api_v1/conditional.py::_principal, swingbot/admin/events/stream.py::_revalidator, swingbot/admin/api_v1/session.py::_identity, tests/admin_security/test_token_scope.py | spec: Part C — Auth layer; Decisions | needs: V272-35
V272-36 | part: 10 | code: tests/admin/conftest.py::auth, tests/admin/test_api_ext_brake.py, tests/admin/test_api_v1_preferences.py, tests/admin/test_preferences_db.py, tests/admin/test_scan_flags_stage.py, tests/admin/test_tuning_proposals_db.py, tests/admin/test_api_v1_users.py, tests/admin/test_viewer_sessions.py, tests/admin/test_admin_freshness.py, tests/admin/test_access.py, +tests/admin_security/test_token_route_classification.py | spec: Part C — Auth layer; Testing | needs: V272-35b, V272-25b
V272-36b | part: 10 | code: swingbot/admin/app.py::require_auth, swingbot/admin/api_v1/auth.py::require_auth, swingbot/admin/api_v1/conditional.py::_principal, swingbot/admin/events/stream.py::events, swingbot/admin/login_limiter.py::attempt, tests/admin/test_api_v1_session.py, tests/admin/test_event_stream.py, tests/admin/test_login_limiter.py, tests/admin/test_viewer_login.py, tests/admin/test_viewer_route_matrix.py, tests/admin/test_viewer_sessions.py, tests/admin/test_admin_freshness.py, tests/admin_perf/test_conditional.py, tests/_contracts/v1_auth_door_contract.py, +tests/admin_security/test_basic_refused.py | spec: Part C — Auth layer; Testing | needs: V272-36
V272-37 | part: 10 | code: +scripts/ops/api_auth.py, scripts/dev/smoke_spa.py, scripts/dev/time_admin_routes.py, scripts/dev/ui_screenshot_diff.py, scripts/dev/guide_layout_check.py, scripts/ops/admin_browser_probe.py, scripts/ops/admin_endpoint_timing.py, tests/scripts/test_admin_endpoint_timing.py, tests/scripts/test_admin_browser_probe.py, tests/scripts/test_guide_layout_check.py, +tests/scripts/test_api_auth.py | spec: Part C — Auth layer | needs: V272-36b
V272-37b | part: 10 | code: +frontend/scripts/auth-lib.mjs, +frontend/scripts/auth-lib.test.mjs, frontend/scripts/browse-lib.mjs, frontend/scripts/admin-page-timing.mjs, frontend/scripts/browse.mjs, frontend/scripts/layout-audit.mjs, frontend/scripts/shell-nav-check.mjs, frontend/scripts/v246-bar-alignment-check.mjs, frontend/scripts/v248-price-rows-check.mjs, frontend/scripts/v249-as-of-mark-check.mjs | spec: Part C — Auth layer | needs: V272-36b
V272-38 | part: 10 | code: swingbot/admin/security_log.py, swingbot/admin/api_v1/session.py::session_create, swingbot/admin/api_v1/security.py, swingbot/admin/api_tokens.py, tests/admin_security/test_security_events.py | spec: Part C — Auth layer; Testing | needs: V272-27b, V272-31b, V272-32b, V272-35b
V272-38b | part: 10 | code: swingbot/admin/api_v1/system.py::save_settings, swingbot/admin/api_v1/system.py::restart_bot, swingbot/core/infra/restart_requests.py, swingbot/admin/access.py, tests/admin/access_expectations.py, tests/admin_security/test_security_events.py | spec: Part C — Auth layer; Testing | needs: V272-38, V272-9
V272-39 | part: 11 | code: frontend/src/app/stores/session.store.ts, frontend/src/app/stores/session.store.spec.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/models.ts, frontend/src/app/api/unauthorized.service.ts, frontend/src/app/auth/write-calls.ts, frontend/src/app/auth/write-calls.spec.ts | spec: Part C — Auth layer; Testing | needs: V272-31b
V272-39b | part: 11 | code: frontend/src/app/ui/form-controls.ts, frontend/src/app/shell/login/login.ts, frontend/src/app/shell/login/login.html, +frontend/src/app/shell/login/login-totp.spec.ts | spec: Part C — Auth layer; Testing | needs: V272-39
V272-40 | part: 11 | code: frontend/src/app/api/api-client.ts, frontend/src/app/api/models.ts, frontend/src/app/auth/write-calls.ts, frontend/src/app/workspaces/system/users-tab.ts, +frontend/src/app/stores/security.store.ts, +frontend/src/app/stores/security.store.spec.ts | spec: Part C — Auth layer; Testing | needs: V272-30b, V272-32, V272-34b, V272-39
V272-40b | part: 11 | code: +frontend/src/app/workspaces/system/security-tab.ts, +frontend/src/app/workspaces/system/security-tab.spec.ts, frontend/src/app/workspaces/system/system.ts, frontend/src/app/stores/system.store.ts, frontend/src/app/stores/system.store.spec.ts, frontend/scripts/layout-audit-lib.mjs | spec: Part C — Auth layer; Testing | needs: V272-40, V272-39b
V272-41 | part: 11 | code: +frontend/src/app/workspaces/system/security-log-panel.ts, +frontend/src/app/workspaces/system/security-log-panel.spec.ts, frontend/src/app/workspaces/system/logs-tab.ts, frontend/src/app/workspaces/system/logs-tab.spec.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/models.ts | spec: Part C — Auth layer; Testing | needs: V272-38b, V272-40
V272-42 | part: 12 | code: docs/security/rollout-log.md, scripts/ops/set_admin_password.py, .env.example, deploy/hetzner-setup.sh | spec: Part B — Audit and rotation (production, through `mirror-prod`); Part C — Auth layer; Blast radius and rollback | needs: V272-23b, V272-37, V272-37b, V272-38b, V272-39b, V272-40b, V272-41
V272-42b | part: 12 | code: docs/security/rotation.md, docs/security/rollout-log.md, scripts/ops/rotate_totp_key.py, tests/scripts/test_rotation_check.py | spec: Part B — Audit and rotation (production, through `mirror-prod`); Part C — Auth layer | needs: V272-42
V272-43 | part: 12 | code: +scripts/ops/self_attack.py, +tests/scripts/test_self_attack.py, swingbot/admin/access.py | spec: Final step — self-attack pass; Decisions | needs: V272-42b
V272-43b | part: 12 | code: scripts/ops/self_attack.py, tests/scripts/test_self_attack.py, docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md | spec: Final step — self-attack pass; Results | needs: V272-43
V272-44 | part: 12 | code: docs/claude/known-traps.md, docs/claude/skills-tools.md, CLAUDE.md, AGENTS.md, docs/deploy/DEPLOY_HETZNER.md, tests/hooks/test_codex_mirror.py | spec: Part C — Auth layer; Not in this spec | needs: V272-43b
```
