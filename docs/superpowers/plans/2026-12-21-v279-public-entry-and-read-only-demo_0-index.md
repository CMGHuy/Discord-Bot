# v279 — Public entry page and one-click read-only demo (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor · bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-21-v279-public-entry-and-read-only-demo-design.md](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)
**Brief:** `.superpowers/briefs/2026-12-21-v279-public-entry-and-read-only-demo.md` (gathered against `db8201333`, before v272, v277 and v278 were implemented)

## Goal

The partner sends recruiters a link to bomeo-capital.com, and they open it alone before any walkthrough.
Today an anonymous visitor sees one thing at every URL except `/credit`: the bare sign-in form. Someone
without an account learns nothing about the product, and the only way to show it is to create a viewer
account per person in System → Users and send its password separately. v274 gave the site one public page
about the author; there is still none about the work.

Once this plan ships, an anonymous visitor at any URL but `/credit` lands on an entry page that says what
the product is and how it is built, shows one static sample plan card and an HTML/CSS architecture figure,
and offers two ways in: **Open the demo** and **Sign in**. One click on Open the demo mints a read-only
session for one dedicated viewer account named by `DEMO_USERNAME`, lands the visitor on the Dashboard (or
on the page a fact row or the original deep link named), and runs for eight hours, absolute. The app shows
a "Demo" badge, an End demo row with the time left, a ten-minute warning that stays until dismissed, and a
dismissible "Start here" panel with five stops. When the demo ends the visitor returns to the entry page
with "Start a new demo".

It works by extending v272's server seams instead of adding new defences: one endpoint
`POST /api/v1/session/demo` with a same-origin check, a refusal ladder and its own success-counting
per-IP limiter; a pure check inside `principal_from_session` that fails a demo session past its expiry, after
End demo, or when `DEMO_ENABLED` is off, so HTTP and SSE end it the same way; a `demo:<demo_id>` request
budget key; and a total-level stream counter that keeps 2 of the broker's 8 slots for the admin. The demo
visitor is an ordinary viewer in every access rule, so nothing a viewer cannot reach becomes reachable.

It leaves alone every alert, plan, trade, scan and sizing path, the database schema (the demo account is
an ordinary `admin_users` row), the viewer rules, and the four demo blockers spec 4 owns. Success is
measured by the spec §4 tests (server and frontend), the layout audit of the entry page and the demo
Dashboard at 390, 768, 1023, 1024, 1440 and 1920 in both themes, a green v272 self-attack pass with the
new demo row, and, after rollout, an anonymous `GET /api/v1/session` on production answering
`demo_available: true`.

## Architecture

- **Server, new module `swingbot/admin/demo_session.py`** (no Flask request context, not reloaded by the
  test fixture): `DEMO_LENGTH`, the `demo_clock` seam, `new_demo_id()`, the bounded ended-demo set `ENDED`,
  the pure `demo_ended(data)` check and `demo_principal_fields(data)`. `app.principal_from_session`'s
  viewer branch calls it; nothing else in `app.py` changes.
- **Server, existing modules:** `config.py` (two Fields), `principals.demo_viewer_row`,
  `login_limiter.DemoMintLimiter` + `DEMO_LIMITER`, `api_v1/auth.demo_rate_limited`, the route and its
  helpers in `api_v1/session.py`, `access.EXEMPT_PATHS`, v272's `request_budget` (`EXEMPT_PATHS`,
  `budget_key`, `STREAM_TOTALS`), v272's `security_log.EVENT_KINDS`, `events/stream.py`
  (`_PRINCIPAL_KEYS`, `_claim_stream_slots`).
- **Frontend:** `ApiClient.startDemo`, `Identity` gains three optional fields, `ApiError.retryAfterS`,
  `SessionStore` gains demo state and three transitions, `ToastService.show` gains a sticky option, a
  shared `sb-public-header`, the new `sb-entry` page (`workspaces/entry/`), a fourth branch in `App`'s
  gate, the badge/lock/End demo in the bar, `DemoExpiryNotice`, and the Dashboard's `sb-start-here`.
- **Ops:** the self-attack script gains a demo probe; `DEPLOY_HETZNER.md` gains the turn-on / stop /
  watch / rollback steps; the last task turns it on through `mirror-prod`.

## Global Constraints

- **Start gate (spec § Start gate):** v272 merged and deployed; v278 release 1 (V278-1..26) merged; v275
  merged (true on main). No task starts before its `Needs` row's v272/v277/v278 tasks are on `main`.
- **Write against the post-v272 shape.** Every task that touches session, auth, stream, budget, event or
  login code edits the files as v272 leaves them (`_start_session`, `_signed_in_fields`, session epoch,
  `_claim_viewer_slot`, Bearer `auth` fixture, `sign_in_admin`). The shapes this plan relies on are quoted
  in `## Handoff`. A v272 symbol that is not on `main` when the task starts is `BLOCKED:`, never rebuilt.
- Settings: `DEMO_ENABLED` (checkbox, default `false`) and `DEMO_USERNAME` (default `demo`), section
  "Admin UI", both `hot_reloadable=False` with help "Requires restarting the ADMIN container to take
  effect, not the bot." Read as `config.DEMO_ENABLED` / `config.DEMO_USERNAME` at call time.
- **The admin-name clash compares against `config.ADMIN_USERNAME`** (the `.env` single-source Field), not
  `app.ADMIN_USERNAME` (the module global read from `os.environ` at import).
- Demo length: **eight hours, absolute** (`demo_session.DEMO_LENGTH = timedelta(hours=8)`), UTC ISO-8601
  `demo_expires_at`, `session.permanent = False`.
- Demo session keys: `role="viewer"`, `user_id`, `credential_version` (copied from the row), `username`,
  `demo=True`, `demo_id` (32 lowercase hex = 128 random bits), `demo_expires_at`.
- Mint limit: **5 successful mints per IP per rolling hour**; the password limiter (`LIMITER`) is never
  read or written by the demo route. 429 message: "Too many demo sessions from this network. Try again in
  N minutes." (N = `Retry-After` rounded up to whole minutes, at least 1; "minute" when N is 1).
- Refusal order and codes (v1 error envelope `{"error": {"code", "message"}}`): 403 `cross_site` → 409
  `signed_in` → 404 `demo_off` (one body for every reason) → 429 `rate_limited`.
- Stream caps: broker 8; non-admin principals (every role but `admin`) together ≤ **6**; demo sessions
  together ≤ **3**; one demo session ≤ **1**. A refused stream is v272's 429 with `Retry-After: 30`.
- Security events: kind `demo_session`; outcomes `ok`, `cross_site`, `signed_in`, `demo_off`,
  `rate_limited`; written for every `ok` and for the first refusal per IP per mint window only; detail
  `{"demo_id": ...}` on `ok`, never a cookie value.
- Copy (verbatim from the spec): h1 "Swing-trade research desk"; stack line "Python · Angular ·
  PostgreSQL · Docker"; under the button "Read-only. No sign-up. Ends after eight hours."; facts "Every
  alert is a plan with entry, stop and target", "Every strategy is backtested before it alerts", "Risk is
  capped per trade and across the book"; footer "Paper trading only. Nothing here is financial advice.";
  demo off "Sign in from the top of the page."; states "The demo is not available right now.", "Couldn't
  start the demo.", "Your demo has ended.", button "Start a new demo"; notice "Your demo ends in 10
  minutes. You can start a new one from the start page."; Credit footer link "See the product"; badge
  "Demo"; lock name "Demo, read-only"; panel "Start here" / "Start here · 5 stops".
- The entry page makes **no request beyond the boot `GET /session`** and mounts none of the shell's live
  parts. The sample plan card's data is one constant in `entry.ts`; no P&L, R or win rate anywhere.
- Three widths for every UI change (`ui-design.md`): phone one column, 44px targets; Start here is a row of
  link buttons from 1024 and a closed 44px disclosure below 1024.
- Per-task verification is the narrow run (`python scripts/dev/testrun.py file <test>`, or
  `node frontend/scripts/ng-test.mjs frontend --include <spec>`); no task runs the full suite. DB-backed
  tests run `/replicate-prod-db` first (one shared `swing-db`, port 56789).
- New server tests live in `tests/admin/` named `test_api_v1_demo*.py` (suite "admin api") or
  `test_demo_*.py` (the sibling suite); no `tests/suites.toml` edit. `tests/test_config_v279_keys.py`
  joins the root config tests.
- Every function written or changed stays under cyclomatic complexity 15
  (`python scripts/dev/complexity_gate.py` exit 0).
- **Do not commit from a plan-writing session.** Implementation commits per task, scoped, author and
  committer `caominhgiahuy@gmail.com`.

## Parallelisation

Server (V279-1..10) and frontend (V279-11..22) touch disjoint files and meet only at the HTTP contract
fixed in the ledger, so the two tracks run in parallel. Inside each track:

| Wave | Tasks | Why this order |
|---|---|---|
| S1 | V279-1, V279-2, V279-3 | disjoint files (`config.py` + `.env.example`; `principals.py`; `login_limiter.py` + `auth.py` + `conftest.py`) |
| S2 | V279-4 | consumes `config.DEMO_ENABLED` (V279-1); edits `tests/admin/conftest.py` after V279-3 |
| S3 | V279-5 | consumes V279-1..4; first edit of `api_v1/session.py`, `access.py`, `request_budget.EXEMPT_PATHS`, `access_expectations.py` |
| S4 | V279-6 | `api_v1/session.py` after V279-5 (`_identity`, `session_delete`) |
| S5 | V279-7, V279-8 | 7 edits `session.py` (after 6) and `security_log.py`; 8 edits `request_budget.budget_key` and `stream._PRINCIPAL_KEYS`; disjoint |
| S6 | V279-9 | `stream.py` and `request_budget.py` after V279-8 |
| S7 | V279-10 | `tests/admin/conftest.py` (`demo_client`) after V279-4; consumes V279-5/6 |
| F1 | V279-11, V279-13, V279-14 | disjoint (`api/*`, `toast.service.ts`, `event-stream.spec.ts`) |
| F2 | V279-12, V279-15 | 12 consumes V279-11; 15 edits only `credit/` and the new header |
| F3 | V279-16 | consumes `SessionStore` (12) and `sb-public-header` (15) |
| F4 | V279-17 | `entry.ts` after V279-16 |
| F5 | V279-18, V279-19, V279-22 | 18 edits `app.ts`/`login.*`/`index.html`; 19 `read-only-badge.*`, `profile-menu.*`, `shell.html`; 22 the Dashboard; disjoint |
| F6 | V279-20 | `profile-menu.*` and `shell.html` after V279-19 |
| F7 | V279-21 | `shell.ts` after V279-20; consumes V279-13 |
| E1 | V279-23, V279-24 | layout audit per page (entry after 18; Dashboard after 22); one page per task; both edit `layout-audit.mjs`, so 23 before 24 |
| E2 | V279-25 | self-attack script; needs the whole server track |
| E3 | V279-26 | docs after every code task |
| E4 | V279-27 | production rollout, last |

Sequential-edge reasons by shared file: `tests/admin/conftest.py` (3 → 4 → 10), `swingbot/admin/api_v1/session.py`
(5 → 6 → 7), `request_budget.py` (5 → 8 → 9), `events/stream.py` (8 → 9), `entry.ts` (16 → 17),
`profile-menu.ts` / `shell.html` (19 → 20 → 21), `frontend/scripts/layout-audit.mjs` (23 → 24).

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-21-v279-public-entry-and-read-only-demo_1-server-core.md` | V279-1..V279-4b | settings, `demo_viewer_row`, mint limiter, the pure demo check |
| 2 | `2026-12-21-v279-public-entry-and-read-only-demo_2-endpoint.md` | V279-5..V279-7 (with V279-5b, V279-6b) | the demo route, identity fields and End demo, security events |
| 3 | `2026-12-21-v279-public-entry-and-read-only-demo_3-streams-matrix.md` | V279-8..V279-10 | budget key and SSE end, stream caps, the viewer matrix with a demo principal |
| 4 | `2026-12-21-v279-public-entry-and-read-only-demo_4-frontend-session.md` | V279-11..V279-14 | API client and models, `SessionStore`, sticky toast, the SSE 429 pin |
| 5 | `2026-12-21-v279-public-entry-and-read-only-demo_5-entry-page.md` | V279-15..V279-16b | shared public header, the entry page and its styles |
| 5b | `2026-12-21-v279-public-entry-and-read-only-demo_5b-entry-states.md` | V279-17..V279-18b | the entry page's states, the `App` gate and login |
| 6 | `2026-12-21-v279-public-entry-and-read-only-demo_6-demo-in-app.md` | V279-19..V279-21 | badge and lock, End demo and time left, ten-minute notice |
| 6b | `2026-12-21-v279-public-entry-and-read-only-demo_6b-start-here.md` | V279-22..V279-22b | Start here panel and its Dashboard mount |
| 7 | `2026-12-21-v279-public-entry-and-read-only-demo_7-audit-ops.md` | V279-23..V279-27 (with V279-25b) | layout audits, self-attack row, docs, production rollout |

## Handoff

Author's calls (plan-writer, index phase, 2026-12-21), from the controller's resolutions of the brief's gaps
and the writer's own reading. Part writers treat these as fixed; the controller checks them in review.

- **v272 is not merged.** Every task touching session/auth/stream/budget/events code targets the post-v272
  shape and names its v272 tasks in the ledger's Needs column (V272-6, 6b, 27, 31b, 33b, 36, 38; frontend
  V272-39, 39b, 41; self-attack V272-43b). `## Context refs` `needs:` lists only V279 ids (the lint knows no
  other plan's ids); v272-created files (`swingbot/admin/request_budget.py`, `swingbot/admin/security_log.py`,
  `frontend/src/app/workspaces/system/security-log-panel.ts`) are named in the ledger, and the refs point at
  the v272 plan part that creates them.
- **Both exempt sets:** `/api/v1/session/demo` joins `access.EXEMPT_PATHS` *and* v272's
  `request_budget.EXEMPT_PATHS` (V279-5b).
- **Total stream counter (V279-9):** a second `StreamSlots` instance, `request_budget.STREAM_TOTALS`, keyed
  `"non_admin"` and `"demo"`, beside v272's per-key `VIEWER_STREAMS`. A demo session's per-key slot is
  `VIEWER_STREAMS` under `budget_key` (`demo:<id>`) with limit 1. "Non-admin" means every principal whose
  `role` is not `"admin"`. `stream._claim_viewer_slot` / `_release_slot` are replaced by
  `_claim_stream_slots` / `_release_slots`, keeping v272's claim → subscribe → `call_on_close` order;
  `reset_all()` also resets `STREAM_TOTALS`.
- **§2.4 bar (V279-19):** no v277 task builds the phone lock or the menu's first line, so v279 builds them for
  **both** read-only kinds, per v277 §3.1: from 640 the badge (viewer "Read-only · name", demo "Demo");
  below 640 no badge, a lock on the profile button named "Read-only, signed in as <name>" (viewer) or "Demo,
  read-only" (demo), and the menu's first line "Read-only · <name>" or "Demo". This changes a viewer's phone
  bar from the compact "Read-only" text to the lock; the `compact` input is deleted.
- **End demo (V279-20)** is the profile menu's sign-out row relabelled "End demo" in a demo session (same
  `signedOut` output → `SessionStore.logout()`), with the time left in words under it.
- **Sticky toast (V279-13):** `ToastService.show(message, kind?, ms?, target?, options?: ToastOptions)` with
  `ToastOptions = { sticky?: boolean }`; `sticky: true` gives `ms: null` for any kind. No long-ms workaround.
- **Retry-After in the SPA (V279-11):** the error interceptor builds `ApiError` with a new optional
  `retryAfterS: number | null` (from the `Retry-After` header, whole seconds, else null); nothing else
  reads it yet.
- **Security events (V279-7):** "first refusal per IP per window" applies to every refusal outcome, through
  one `DemoMintLimiter.first_refusal(key)`; `demo_session` is appended to `EVENT_KINDS`, and v272's
  `KIND_LABELS` gains `demo_session → "Demo session"`.
- **Test resets:** `tests/admin/conftest.py` gains autouse resets of `login_limiter.DEMO_LIMITER` (V279-3)
  and `demo_session.ENDED` plus `demo_session.demo_clock` restore (V279-4). `demo_session` is **not** in
  `_RELOAD_MODULES`.
- **SSE 429 on the client (V279-14):** `EventSource` fails a non-200 response with `readyState` CLOSED, and
  `EventStream.onFailure` already degrades a CLOSED source to polling. The task pins that with a spec and adds
  no code unless the spec fails.
- **Self-attack (V279-25):** the demo row joins the **local** pass (`Local.demo`, in `LOCAL_ORDER` before
  `totp_bruteforce`): mint, repeat the viewer probes with the demo cookie, a cross-site mint attempt (403), a
  second mint from a signed-in session (409), End demo then the old cookie (401). The live pass stays
  read-only: its `anonymous` probe only asserts `demo_available` is a boolean.
- **Fact and Start here targets:** Trades `/trades`, Research `/insights/research`, Risk `/risk`,
  Analytics `/insights/analytics`, Guide `/guide`, Open positions `/dashboard` (fragment of the positions
  panel), a trade `/trades/<id>` (the first open position, else the latest closed trade, else `/trades`).

v272 shapes this plan relies on (quoted from the v272 plan; re-check with `git grep` when the task starts):

- `request_budget.budget_key(principal)`: `ip:<client_key>` when anonymous, else `f"{role}:{username}"`.
  `request_budget.EXEMPT_PATHS = frozenset({"/api/v1/session", "/api/v1/health"})`. `StreamSlots` with
  `acquire(key, limit) -> bool`, `release(key)`, `held(key)`, `reset()`, `__len__`; `VIEWER_STREAMS =
  StreamSlots()`; `reset_all()`; `STREAM_RETRY_S` (30). (`_2-headers-budget.md`, V272-6.)
- `stream._claim_viewer_slot(principal) -> str | None` raising `ApiError("rate_limited", ..., 429,
  {"Retry-After": str(request_budget.STREAM_RETRY_S)})`; `_release_slot(slot)`; in `events()`: claim →
  `broker.subscribe()` (release on its `ApiError`) → `response.call_on_close(lambda: _release_slot(slot))`.
  (V272-6b.)
- `stream._PRINCIPAL_KEYS = ("admin_authed", "epoch", "seen", "role", "user_id", "credential_version",
  "username")`; `principal_from_session` viewer branch unchanged by v272; `session._start_session(fields)`
  and `_signed_in_fields(fields)` (admins only gain epoch/seen). (V272-31, V272-33b.)
- `security_log.record(kind, outcome, *, principal=None, detail=None) -> None` (never raises; IP from
  `login_limiter.client_key()`); `EVENT_KINDS` tuple of twelve; `clean_detail` drops keys matching
  `pass|secret|(^|_)token$|code|hash|otp|cookie|authori[sz]ation|(^|_)key$` (`demo_id` survives). (V272-27.)
- Fixtures after V272-36: `auth` is a Bearer header for an admin-scope token (reads only); `logged_in` and
  `sign_in_admin(test_client)` give an admin session cookie; `viewer_client` returns `(client, row)` signed in
  as `viewer1`; admin setup calls go through `sign_in_admin(admin_app.test_client())`.
- Self-attack (V272-43/43b): `Probe`, `Result`, `sweep`, `run_steps`, `LOCAL_ORDER = ("routes",
  "token_scope", "basic", "too_large", "skipped_step", "replay", "stale_marker", "availability",
  "totp_bruteforce", "lockout")`, `class Local`, `LIVE_ORDER` with an `anonymous` step.

**Decided while the parts were written (2026-12-21):**

- **Partner:** the entry footer shows the version, carried in the anonymous `/session` body (`versions`; V279-6b,
  V279-18b); `GET /health` stays auth-guarded and the entry page still makes no other request. Spec updated in
  the same session.
- **Spec corrected from the code (V279-10):** disabling the demo account bumps `credential_version`
  (`swingbot/core/db/repositories/admin_users.py:110`), so issued demo cookies stay dead after re-enable;
  `DEMO_ENABLED` off then on revives unexpired cookies and is the pause. Rollback: password reset, then
  `DEMO_ENABLED=false`, then revert.
- **Author's calls for partner review:** API-token streams count toward the shared 6 non-admin slots (V279-9);
  the ten-minute notice shows only while at least 9 minutes remain (V279-21); Start here's "A trade" opens the
  first open row, else the latest closed, else `/trades` (V279-22); entry links are plain `href="/"` (V279-15+);
  refusal messages in V279-5; V279-27 asks the partner before switching the demo on in production.
- **Splits:** V279-4b, 5b, 6b, 12b, 16b, 18b, 22b, 25b; parts 5 and 6 overflowed into `_5b-entry-states.md`
  and `_6b-start-here.md`.

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify) | Creates for later tasks | Needs |
|---|---|---|---|---|---|---|
| V279-1 | Demo settings `DEMO_ENABLED`, `DEMO_USERNAME` | 1 | haiku | M `swingbot/config.py` (two Fields after `ADMIN_PREBUILT_VIEWS`), M `.env.example`, C `tests/test_config_v279_keys.py` | `config.DEMO_ENABLED: bool` (default False), `config.DEMO_USERNAME: str` (default `"demo"`) | — |
| V279-2 | Password-less demo row lookup | 1 | sonnet | M `swingbot/admin/principals.py`, C `tests/admin/test_demo_viewer_row.py` | `principals.demo_viewer_row(username: str) -> dict \| None` → `{"id": int, "username": str, "credential_version": int}` for an enabled row; None for missing, disabled or blank name; never `touch_last_login` | — |
| V279-3 | Success-counting demo mint limiter and its 429 | 1 | sonnet | M `swingbot/admin/login_limiter.py`, M `swingbot/admin/api_v1/auth.py`, M `tests/admin/conftest.py` (autouse `_clear_demo_limiter`), C `tests/admin/test_demo_mint_limiter.py` | `login_limiter.DEMO_MINTS_PER_WINDOW = 5`, `DEMO_WINDOW_S = 3600`; `class DemoMintLimiter(max_mints=5, window_s=3600, clock=time.monotonic)`: `.check(key) -> int \| None` (seconds until a slot frees, None when under), `.record(key) -> None` (one success), `.first_refusal(key) -> bool` (True once per key per window), `.reset()`, `__len__`; `DEMO_LIMITER = DemoMintLimiter()`; `demo_rate_limited_message(seconds: int) -> str`; `auth.demo_rate_limited(retry_after: int)` → 429 `rate_limited` + `Retry-After` | — |
| V279-4 | The pure demo check in `principal_from_session` | 1 | opus | C `swingbot/admin/demo_session.py`, M `tests/admin/conftest.py` (autouse `_reset_demo_session`), C `tests/admin/test_demo_session_check.py` | `demo_session.DEMO_LENGTH = timedelta(hours=8)`; `demo_session.demo_clock() -> datetime` (aware UTC; module attribute tests replace); `new_demo_id() -> str` (32 hex); `class EndedDemos`: `.add(demo_id: str) -> None`, `__contains__`, `.reset()`, `__len__` (entries older than `DEMO_LENGTH` pruned on every call); `ENDED = EndedDemos()`; `demo_ended(data: Mapping) -> bool` (True for a demo session that is expired at `<= now`, unparsable, in `ENDED`, or while `config.DEMO_ENABLED` is false; False for non-demo data; mutates nothing); `demo_principal_fields(data) -> dict` → `{"demo": True, "demo_id", "demo_expires_at"}` or `{}` | V279-1; V272-33b |
| V279-4b | The demo check wired into `principal_from_session` | 1 | opus | M `swingbot/admin/app.py` (`principal_from_session`, + `_viewer_from_session`), C `tests/admin/test_demo_session_principal.py` | a demo principal = viewer principal + `demo_principal_fields(data)`; an ended or malformed demo session yields no principal | V279-4; V272-33b |
| V279-5 | `POST /api/v1/session/demo`: refusal ladder and mint | 2 | opus | M `swingbot/admin/api_v1/session.py` (`_same_origin_json`, `_demo_refusal`, `_demo_session_fields`, `session_demo`), M `swingbot/admin/access.py` (`EXEMPT_PATHS`), M `tests/admin/access_expectations.py` (`_PUBLIC`), C `tests/admin/test_api_v1_demo.py` | route `POST /api/v1/session/demo` → 200 `_identity()`; 403 `cross_site`, 409 `signed_in`, 404 `demo_off`, 429 `rate_limited`; `session._demo_refusal() -> Response \| None` (demo row cached in `flask.g.demo_row`); `session._refuse(code, retry_after=0) -> Response`; `session._demo_session_fields(row: dict, now: datetime) -> dict`; `DEMO_OFF_MESSAGE`, `CROSS_SITE_MESSAGE`, `SIGNED_IN_MESSAGE` | V279-1..4b; V272-6, V272-31b, V272-33b, V272-36 |
| V279-5b | Demo mint 429 step and the budget exemption | 2 | sonnet | M `swingbot/admin/api_v1/session.py` (`_demo_refusal`, `session_demo`), M `swingbot/admin/request_budget.py` (`EXEMPT_PATHS`), C `tests/admin/test_api_v1_demo_limits.py` | 429 `rate_limited` after the 404 step via `DEMO_LIMITER.check`; `DEMO_LIMITER.record` after a mint; `request_budget.EXEMPT_PATHS` gains `/api/v1/session/demo` | V279-5; V272-6 |
| V279-6 | Identity fields and End demo's ended set | 2 | sonnet | M `swingbot/admin/api_v1/session.py` (`_identity`, `session_delete`), M `tests/admin/test_api_v1_session.py` (`_SESSION_SHAPE`), C `tests/admin/test_api_v1_demo_identity.py`, M `tests/admin/test_viewer_login.py`, M `tests/admin_security/test_totp_login.py` (`SIGNED_OUT`) | anonymous body `{"authenticated": false, "username": null, "role": null, "demo_available": bool}`; a demo session's body adds `"demo": true, "demo_expires_at": "<ISO UTC>"` (absent for non-demo); `DELETE /api/v1/session` adds the demo session's `demo_id` to `demo_session.ENDED` before clearing | V279-4b, V279-5; V272-33b |
| V279-6b | Anonymous identity carries versions | 2 | sonnet | M `swingbot/admin/api_v1/session.py` (`_identity`, new `_public_versions`), M `tests/admin/api_v1_contract.py` (`signed_out_versions`), M `tests/admin/test_api_v1_session.py` (`_SIGNED_OUT_SHAPE`, two exact bodies), M `tests/admin/test_api_v1_demo_identity.py` (`SIGNED_OUT_ON` -> `signed_out_on()`), M `tests/admin/test_viewer_login.py`, M `tests/admin_security/test_totp_login.py` (`SIGNED_OUT` -> `signed_out()`, when V272-31 has created it), C `tests/admin/test_api_v1_session_versions.py` | anonymous body adds `"versions": {"ui": str, "bot": str}` (no `last_updated`; `0.0.0` fallback via `helpers.get_versions()`); authenticated bodies carry no `versions`; `/health` unchanged and auth-guarded; `session._public_versions() -> dict`; `tests.admin.api_v1_contract.signed_out_versions() -> dict` | V279-6 |
| V279-7 | Demo security events | 2 | sonnet | M `swingbot/admin/security_log.py` (`EVENT_KINDS`), M `swingbot/admin/api_v1/session.py` (`_demo_event`, calls in `session_demo`), M `frontend/src/app/workspaces/system/security-log-panel.ts` (`KIND_LABELS`) + its `.spec.ts`, C `tests/admin/test_api_v1_demo_events.py` | `EVENT_KINDS` ends with `"demo_session"`; `session._demo_event(outcome: str, *, demo_id: str \| None = None) -> None` (ok always; a refusal only when `DEMO_LIMITER.first_refusal(client_key())`); `KIND_LABELS.demo_session = "Demo session"` | V279-3, V279-5b, V279-6; V272-27, V272-38, V272-41 |
| V279-8 | Demo budget key and the SSE end of a demo | 3 | sonnet | M `swingbot/admin/request_budget.py` (`budget_key`), M `swingbot/admin/events/stream.py` (`_PRINCIPAL_KEYS`), C `tests/admin/test_demo_stream_end.py`, C `tests/admin/test_demo_budget_key.py` | `budget_key(demo principal) -> f"demo:{demo_id}"`; `_PRINCIPAL_KEYS` = v272's seven + `"demo", "demo_id", "demo_expires_at"` | V279-4b, V279-5, V279-6; V272-6, V272-33b |
| V279-9 | Stream caps: admin reserve, demo total, one per demo | 3 | opus | M `swingbot/admin/request_budget.py` (`NON_ADMIN_STREAMS_MAX = 6`, `DEMO_STREAMS_MAX = 3`, `DEMO_SESSION_STREAMS_MAX = 1`, `STREAM_TOTALS = StreamSlots()`, `reset_all`), M `swingbot/admin/events/stream.py` (`_claim_stream_slots`, `_release_slots`, `events()`), C `tests/admin/test_demo_stream_caps.py`, M `tests/admin_security/test_viewer_stream_slots.py` (created by V272-6b; claim test rewritten) | `stream._claim_stream_slots(principal: dict \| None) -> list[tuple[StreamSlots, str]]` (raises v272's 429 + `Retry-After: 30`, rolls back partial claims); `stream._release_slots(claimed) -> None`; v272's `_claim_viewer_slot` / `_release_slot` deleted | V279-8; V272-6b |
| V279-10 | A demo principal through v272's viewer matrix; stops | 3 | sonnet | M `tests/admin/conftest.py` (`demo_client` fixture), C `tests/admin/test_demo_route_matrix.py`, C `tests/admin/test_demo_stops.py` | fixture `demo_client` → `(client, row)` signed in through `POST /session/demo` as `config.DEMO_USERNAME` (`DEMO_ENABLED` patched true) | V279-5, V279-6; V272-36 |
| V279-11 | API client, models and `Retry-After` on `ApiError` | 4 | sonnet | M `frontend/src/app/api/models.ts` (`Identity`), M `frontend/src/app/api/api-client.ts` (`startDemo`), M `frontend/src/app/api/api-error.ts`, M `frontend/src/app/api/interceptors.ts` (`errorInterceptor`), M `frontend/src/app/auth/write-calls.ts` (`startDemo: 'public'`), M specs `api-client.spec.ts`, `interceptors.spec.ts`, `write-calls.spec.ts` if it pins the list | `Identity { ...; demo_available?: boolean; demo?: boolean; demo_expires_at?: string \| null }`; `ApiClient.startDemo(): Observable<Identity>` (`POST /api/v1/session/demo`, body `{}`, JSON, `skipRouteRefresh`); `ApiError.retryAfterS: number \| null` (5th ctor param, default null) | V272-39, V272-40 |
| V279-12 | `SessionStore` demo state and transitions | 4 | sonnet | M `frontend/src/app/stores/session.store.ts`, M `frontend/src/app/stores/session.store.spec.ts` | state `demo: boolean`, `demoExpiresAt: string \| null`, `demoAvailable: boolean`, `ended: 'demo' \| null`, `signInSource: 'entry' \| null`; computed `isDemo`; `requestSignIn(): void` (signInRequested true, signInSource `'entry'`, keeps `redirectTo`); `showEntry(): void` (signInRequested false, error null, signInSource null, keeps `redirectTo`); `startDemo(target?: string \| null): Promise<DemoStartResult>`; `type DemoStartResult = { ok: true } \| { ok: false; reason: 'off' \| 'limited' \| 'failed'; retryAfterS: number \| null }`; `expire()` sets `ended: 'demo'` when the expiring session was a demo | V279-11; V272-39 |
| V279-12b | `SessionStore` sign-in and expiry transitions | 4 | sonnet | M `frontend/src/app/stores/session.store.ts` (`requestSignIn`, `showEntry`, `beginSignIn`, `showPublicCredit`, `expire`, `logout`), M `frontend/src/app/stores/session.store.spec.ts` | `expire()` sets `ended: 'demo'` for a demo session; `beginSignIn`/`showPublicCredit` reset `signInSource: null`; `logout` clears the demo fields | V279-12 |
| V279-13 | Sticky option on `ToastService.show` | 4 | haiku | M `frontend/src/app/shell/toast.service.ts`, M `frontend/src/app/shell/toast.service.spec.ts` | `export interface ToastOptions { sticky?: boolean }`; `show(message, kind = 'info', ms?, target?, options?: ToastOptions): number` (`sticky` → `ms: null`, no timer) | — |
| V279-14 | Pin: a refused event stream falls back to polling | 4 | haiku | M `frontend/src/app/api/event-stream.spec.ts` (code only if the pin fails: `frontend/src/app/api/event-stream.ts`) | — | — |
| V279-15 | Shared `sb-public-header`; Credit's Sign in secondary and "See the product" | 5 | sonnet | C `frontend/src/app/workspaces/entry/public-header.ts` (+ `.component.scss`, `.spec.ts`), M `frontend/src/app/workspaces/credit/public-credit.ts` (+ `.component.scss`, `.spec.ts`), new `<footer>` in `public-credit.ts` ("See the product"); `credit.ts` untouched | `PublicHeader` (`sb-public-header`): output `signIn`; wordmark `<p>` linking to `/`; Sign in `variant="secondary"`, `data-testid="public-sign-in"` | V277-2, V277-5 (tokens) |
| V279-16 | `sb-entry`: content, sample plan card, architecture figure, demo off | 5 | sonnet | C `frontend/src/app/workspaces/entry/entry.ts` (+ `entry.component.scss`, `entry.spec.ts`) | `Entry` (`sb-entry`); `ENTRY_SAMPLE_PLAN` (const, invented symbol/levels/reason, label "Sample"); `ARCHITECTURE_COMPONENTS: readonly { name: string; tech: string }[]`; `ENTRY_FACTS: readonly { text: string; target: string }[]` | V279-12b, V279-15; V277 tokens, V278-26 |
| V279-16b | Entry page stylesheet and the three-width check | 5 | sonnet | M `frontend/src/app/workspaces/entry/entry.component.scss`, M `frontend/src/app/workspaces/entry/entry.spec.ts` | style specs for phone, tablet and desktop; no new public names | V279-16 |
| V279-17 | Entry page demo controls and states | 5 | sonnet | M `frontend/src/app/workspaces/entry/entry.ts` (+ `.component.scss`, `entry.spec.ts`) | `entryMessage(result: DemoStartResult): string`; `limitMinutes(seconds: number): number` | V279-16b |
| V279-18 | `App` gate entry branch, login Back link, noindex | 5 | sonnet | M `frontend/src/app/app.ts`, M `frontend/src/app/app.spec.ts`, M `frontend/src/app/shell/login/login.ts`, `login.html`, `login.spec.ts`, M `frontend/src/index.html` | `App.entryView` computed; the login form's Back link `data-testid="login-back"` | V279-12b, V279-16; V272-39b |
| V279-18b | Entry footer shows the version | 5b | sonnet | M `frontend/src/app/api/models.ts` (`Identity.versions?`), M `frontend/src/app/stores/session.store.ts` (`SessionState.versions`, `initial`, `fromIdentity`, new `identityVersions`), M `frontend/src/app/stores/session.store.spec.ts`, M `frontend/src/app/workspaces/entry/entry.ts` (`entryVersionLine`, `versionLine`, footer), M `frontend/src/app/workspaces/entry/entry.component.scss` (`.entry-version`), M `frontend/src/app/workspaces/entry/entry.spec.ts` | `Identity.versions?: Pick<Versions, 'ui' \| 'bot'>`; state `versions: Pick<Versions, 'ui' \| 'bot'> \| null` (anonymous answer only); `entryVersionLine(v) -> string \| null` -> `'ui x.y.z · bot x.y.z'`; footer `<p class="entry-version" data-testid="entry-version">` shown only when not null | V279-6b, V279-16b, V279-18 |
| V279-19 | Demo badge from 640, the read-only lock below | 6 | sonnet | M `frontend/src/app/shell/read-only-badge.ts` (+ `.scss`, `.spec.ts`), M `frontend/src/app/shell/profile-menu.ts` (+ `.scss`, `.spec.ts`), M `frontend/src/app/shell/shell.html`, M `frontend/src/app/shell/shell.spec.ts`, M `frontend/src/app/shell/shell.component.scss` (dead phone brand rule + its specs deleted) | `export type ReadOnlyKind = 'viewer' \| 'demo'`; `ReadOnlyBadge.kind = input<ReadOnlyKind>('viewer')` (`compact` deleted); `ProfileMenu.readOnly = input<ReadOnlyKind \| null>(null)`, `ProfileMenu.readOnlyName = input<string>('')`, `ProfileMenu.lockOnTrigger = input(false)` | V279-12b; V277-5, V278-5 |
| V279-20 | End demo and the time left in the profile menu | 6 | sonnet | C `frontend/src/app/shell/demo-time.ts` (+ `.spec.ts`), M `frontend/src/app/shell/profile-menu.ts` (+ `.spec.ts`), M `frontend/src/app/shell/shell.html`, M `frontend/src/app/shell/shell.spec.ts` (one test) | `timeLeftWords(expiresAtIso: string, nowMs: number): string` ("about 1 hour left", "about 3 hours left", "about 25 minutes left", "less than a minute left"); `ProfileMenu.demoExpiresAt = input<string \| null>(null)` | V279-19 |
| V279-21 | Ten-minute notice: one sticky toast | 6 | sonnet | C `frontend/src/app/shell/demo-expiry-notice.ts` (+ `.spec.ts`), M `frontend/src/app/shell/shell.ts`, M `frontend/src/app/shell/shell.spec.ts` (one test) | `DemoExpiryNotice` (root service): `start(): void` effect over `SessionStore.demoExpiresAt`; `NOTICE_LEAD_MS = 600_000`; `DEMO_ENDING_MESSAGE` | V279-12b, V279-13, V279-20 |
| V279-22 | Dashboard "Start here" panel in demo sessions | 6b | sonnet | C `frontend/src/app/workspaces/dashboard/panels/start-here.ts` (+ `.component.scss`, `.spec.ts`) | `StartHere` (`sb-start-here`); `START_HERE_DISMISSED_KEY = 'sb.startHere.dismissed'` (sessionStorage); `startHereStops(firstOpenId: string \| null, latestClosedId: string \| null): readonly { label: string; link: string; fragment?: string }[]` | V279-12b; V278-11 |
| V279-22b | Mount Start here on the Dashboard | 6b | sonnet | M `frontend/src/app/workspaces/dashboard/dashboard.ts`, M `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` | `sb-start-here` as the only element of an `@if` in the `[page-scope]` row, demo sessions only | V279-22; V278-11 |
| V279-23 | Layout audit: the entry page | 7 | sonnet | M `frontend/scripts/layout-audit.mjs`, M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | audit states `entry:on`, `entry:off`, `entry:busy`, `entry:error`, `entry:ended` (anonymous, routes stubbed) | V279-18; V278-2 |
| V279-24 | Layout audit: the Dashboard in a demo session | 7 | sonnet | M `frontend/scripts/layout-audit.mjs`, M `frontend/scripts/layout-audit-lib.mjs`, M `frontend/scripts/layout-audit-lib.test.mjs` | audit states `dashboard:demo-open`, `dashboard:demo-closed`, `dashboard:demo-dismissed` | V279-22, V279-23 |
| V279-25 | Self-attack: the demo row | 7 | opus | M `scripts/ops/self_attack.py` (`Local.demo`, `LOCAL_ORDER`), M `tests/scripts/test_self_attack.py` | `LOCAL_ORDER` gains `"demo"` before `"totp_bruteforce"`; `Local.demo() -> list[Result]`; `status_result`, `mint_result`, `_error_code` | V279-5..V279-10; V272-43b |
| V279-25b | Self-attack: the live demo flag check | 7 | sonnet | M `scripts/ops/self_attack.py` (`demo_flag_result`, `Live.anonymous`), M `tests/scripts/test_self_attack.py` | `demo_flag_result(response) -> Result` (live pass checks only that `demo_available` is a boolean) | V279-25; V272-43b |
| V279-26 | Docs: demo operations, guide sources, traps | 7 | haiku | M `docs/deploy/DEPLOY_HETZNER.md` (§ Public demo), M `docs/guide/01-what-it-is.md` (`sources:` gains `frontend/src/app/workspaces/entry/entry.ts`), M `docs/claude/known-traps.md` + `AGENTS.md` (two exempt sets; demo rollback order) | — | V279-1..V279-25b |
| V279-27 | Production rollout through `mirror-prod`, spec Results | 7 | opus | M VM `.env` (in place), M `docs/superpowers/specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md` (`## Results`) | — | V279-26 |

## Context refs

```text
V279-1 | part: 1 | code: swingbot/config.py, .env.example, tests/test_config_v218_keys.py, +tests/test_config_v279_keys.py | spec: 2.1 Settings (`swingbot/config.py`, section "Admin UI"); 4. Testing and acceptance | needs: -
V279-2 | part: 1 | code: swingbot/admin/principals.py::viewer_principal, swingbot/admin/principals.py::+demo_viewer_row, tests/admin/test_viewer_login.py::_make_viewer, +tests/admin/test_demo_viewer_row.py | spec: 2.2 Endpoint `POST /api/v1/session/demo` | needs: -
V279-3 | part: 1 | code: swingbot/admin/login_limiter.py::LoginLimiter, swingbot/admin/login_limiter.py::client_key, swingbot/admin/login_limiter.py::rate_limited_message, swingbot/admin/login_limiter.py::+DemoMintLimiter, swingbot/admin/api_v1/auth.py::rate_limited, swingbot/admin/api_v1/auth.py::+demo_rate_limited, tests/admin/conftest.py::_clear_login_limiter, tests/admin/test_login_limiter.py, +tests/admin/test_demo_mint_limiter.py | spec: 2.2 Endpoint `POST /api/v1/session/demo`; 1.3 States | needs: -
V279-4 | part: 1 | code: +swingbot/admin/demo_session.py, swingbot/admin/principals.py::viewer_principal, tests/admin/conftest.py::admin_app, tests/admin/conftest.py::+_reset_demo_session, +tests/admin/test_demo_session_check.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_9-sessions-tokens.md | spec: 2.3 Every request in a demo session; 4. Testing and acceptance | needs: V279-1
V279-4b | part: 1 | code: swingbot/admin/app.py::principal_from_session, swingbot/admin/app.py::+_viewer_from_session, +tests/admin/test_demo_session_principal.py | spec: 2.3 Every request in a demo session; 4. Testing and acceptance | needs: V279-4
V279-5 | part: 2 | code: swingbot/admin/api_v1/session.py::session_create, swingbot/admin/api_v1/session.py::+session_demo, swingbot/admin/api_v1/session.py::+_demo_refusal, swingbot/admin/api_v1/session.py::+_demo_session_fields, swingbot/admin/app.py::login_session_fields, swingbot/admin/access.py::check_access, tests/admin/access_expectations.py, tests/admin/test_api_v1_session.py, +tests/admin/test_api_v1_demo.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_2-headers-budget.md, docs/superpowers/plans/2026-12-11-v272-security-hardening_8b-totp-login.md | spec: 2.2 Endpoint `POST /api/v1/session/demo`; Decisions; 4. Testing and acceptance | needs: V279-1, V279-2, V279-3, V279-4b
V279-5b | part: 2 | code: swingbot/admin/api_v1/session.py::+session_demo, swingbot/admin/api_v1/session.py::+_demo_refusal, +tests/admin/test_api_v1_demo_limits.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_2-headers-budget.md | spec: 2.2 Endpoint `POST /api/v1/session/demo`; 4. Testing and acceptance | needs: V279-5
V279-6 | part: 2 | code: swingbot/admin/api_v1/session.py::_identity, swingbot/admin/api_v1/session.py::session_delete, tests/admin/test_api_v1_session.py, +tests/admin/test_api_v1_demo_identity.py | spec: 2.1 Settings (`swingbot/config.py`, section "Admin UI"); 2.3 Every request in a demo session | needs: V279-4b, V279-5
V279-6b | part: 2 | code: swingbot/admin/api_v1/session.py::_identity, swingbot/admin/api_v1/session.py::+_public_versions, swingbot/admin/helpers.py::get_versions, tests/admin/api_v1_contract.py::+signed_out_versions, tests/admin/test_api_v1_session.py, tests/admin/test_viewer_login.py, +tests/admin/test_api_v1_session_versions.py | spec: 1.2 Content and structure; 2.2 Endpoint `POST /api/v1/session/demo`; 4. Testing and acceptance | needs: V279-6
V279-7 | part: 2 | code: swingbot/admin/api_v1/session.py::+_demo_event, +tests/admin/test_api_v1_demo_events.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_7b-tables-events.md, docs/superpowers/plans/2026-12-11-v272-security-hardening_11-frontend.md | spec: 2.2 Endpoint `POST /api/v1/session/demo`; 3. Operations | needs: V279-3, V279-5b, V279-6
V279-8 | part: 3 | code: swingbot/admin/events/stream.py::session_snapshot, swingbot/admin/events/stream.py::_revalidator, swingbot/admin/events/stream.py::events, tests/admin/test_event_stream.py, +tests/admin/test_demo_stream_end.py, +tests/admin/test_demo_budget_key.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_2-headers-budget.md | spec: 2.3 Every request in a demo session; 4. Testing and acceptance | needs: V279-4b, V279-5, V279-6
V279-9 | part: 3 | code: swingbot/admin/events/stream.py::events, tests/admin/test_event_stream.py, +tests/admin/test_demo_stream_caps.py, docs/superpowers/plans/2026-12-11-v272-security-hardening_2-headers-budget.md | spec: 2.3 Every request in a demo session; 4. Testing and acceptance | needs: V279-8
V279-10 | part: 3 | code: tests/admin/conftest.py::viewer_client, tests/admin/test_viewer_route_matrix.py, tests/admin/test_viewer_sessions.py, +tests/admin/test_demo_route_matrix.py, +tests/admin/test_demo_stops.py | spec: 2.3 Every request in a demo session; 4. Testing and acceptance | needs: V279-5, V279-6
V279-11 | part: 4 | code: frontend/src/app/api/models.ts, frontend/src/app/api/api-client.ts, frontend/src/app/api/api-error.ts, frontend/src/app/api/interceptors.ts, frontend/src/app/auth/write-calls.ts, frontend/src/app/auth/write-calls.spec.ts | spec: 2.1 Settings (`swingbot/config.py`, section "Admin UI"); 1.3 States | needs: -
V279-12 | part: 4 | code: frontend/src/app/stores/session.store.ts, frontend/src/app/stores/session.store.spec.ts | spec: 1.1 Where it lives, and the session transitions; 2.4 In the app (frontend) | needs: V279-11
V279-12b | part: 4 | code: frontend/src/app/stores/session.store.ts, frontend/src/app/stores/session.store.spec.ts | spec: 1.1 Where it lives, and the session transitions | needs: V279-12
V279-13 | part: 4 | code: frontend/src/app/shell/toast.service.ts | spec: 2.4 In the app (frontend) | needs: -
V279-14 | part: 4 | code: frontend/src/app/api/event-stream.ts, frontend/src/app/api/event-stream.spec.ts | spec: 2.3 Every request in a demo session | needs: -
V279-15 | part: 5 | code: frontend/src/app/workspaces/credit/public-credit.ts, frontend/src/app/workspaces/credit/public-credit.spec.ts, frontend/src/app/workspaces/credit/public-credit.component.scss, +frontend/src/app/workspaces/entry/public-header.ts | spec: 1.2 Content and structure | needs: -
V279-16 | part: 5 | code: +frontend/src/app/workspaces/entry/entry.ts, frontend/src/app/workspaces/credit/public-credit.ts, frontend/src/app/stores/session.store.ts | spec: 1.1 Where it lives, and the session transitions; 1.2 Content and structure; Decisions | needs: V279-12b, V279-15
V279-16b | part: 5 | code: frontend/src/app/workspaces/entry/entry.ts | spec: 1.2 Content and structure; 4. Testing and acceptance | needs: V279-16
V279-17 | part: 5b | code: frontend/src/app/workspaces/entry/entry.ts, frontend/src/app/stores/session.store.ts | spec: 1.2 Content and structure; 1.3 States | needs: V279-16b
V279-18 | part: 5b | code: frontend/src/app/app.ts, frontend/src/app/app.spec.ts, frontend/src/app/shell/login/login.ts, frontend/src/app/shell/login/login.html, frontend/src/app/shell/login/login.spec.ts, frontend/src/index.html, frontend/src/app/workspaces/credit/credit-path.ts | spec: 1.1 Where it lives, and the session transitions; Decisions; 4. Testing and acceptance | needs: V279-12b, V279-16
V279-18b | part: 5b | code: frontend/src/app/api/models.ts, frontend/src/app/stores/session.store.ts, frontend/src/app/stores/session.store.spec.ts, frontend/src/app/workspaces/entry/entry.ts::+entryVersionLine, frontend/src/app/workspaces/entry/entry.spec.ts, frontend/src/app/shell/shell.ts::versionText | spec: 1.2 Content and structure; 2.2 Endpoint `POST /api/v1/session/demo`; 4. Testing and acceptance | needs: V279-6b, V279-16b, V279-18
V279-19 | part: 6 | code: frontend/src/app/shell/read-only-badge.ts, frontend/src/app/shell/read-only-badge.spec.ts, frontend/src/app/shell/profile-menu.ts, frontend/src/app/shell/profile-menu.spec.ts, frontend/src/app/shell/shell.html, frontend/src/app/shell/shell.spec.ts | spec: 2.4 In the app (frontend) | needs: V279-12b
V279-20 | part: 6 | code: +frontend/src/app/shell/demo-time.ts, frontend/src/app/shell/profile-menu.ts, frontend/src/app/shell/shell.html | spec: 2.4 In the app (frontend) | needs: V279-19
V279-21 | part: 6 | code: +frontend/src/app/shell/demo-expiry-notice.ts, frontend/src/app/shell/shell.ts, frontend/src/app/shell/toast.service.ts | spec: 2.4 In the app (frontend); 1.3 States | needs: V279-12b, V279-13, V279-20
V279-22 | part: 6b | code: +frontend/src/app/workspaces/dashboard/panels/start-here.ts | spec: 2.4 In the app (frontend) | needs: V279-12b
V279-22b | part: 6b | code: frontend/src/app/workspaces/dashboard/dashboard.ts, frontend/src/app/workspaces/dashboard/dashboard.spec.ts | spec: 2.4 In the app (frontend) | needs: V279-22
V279-23 | part: 7 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit-lib.mjs, frontend/scripts/layout-audit-lib.test.mjs | spec: 4. Testing and acceptance; 1.3 States | needs: V279-18
V279-24 | part: 7 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit-lib.mjs | spec: 4. Testing and acceptance; 2.4 In the app (frontend) | needs: V279-22, V279-23
V279-25 | part: 7 | code: docs/superpowers/plans/2026-12-11-v272-security-hardening_12-rollout-attack.md | spec: 4. Testing and acceptance | needs: V279-5, V279-6, V279-7, V279-8, V279-9, V279-10
V279-25b | part: 7 | code: scripts/ops/self_attack.py, tests/scripts/test_self_attack.py | spec: 4. Testing and acceptance | needs: V279-25
V279-26 | part: 7 | code: docs/deploy/DEPLOY_HETZNER.md, docs/guide/01-what-it-is.md, docs/claude/known-traps.md | spec: 3. Operations; Risks; 4. Testing and acceptance | needs: V279-25b
V279-27 | part: 7 | code: - | spec: 3. Operations; 4. Testing and acceptance; Start gate | needs: V279-26
```
