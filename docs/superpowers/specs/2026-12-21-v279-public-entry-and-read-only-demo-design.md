# v279 — Public entry page and one-click read-only demo

**Version:** ui 1.63.0 · bot 2.25.0
**Bump:** ui minor · bot patch — ui: an anonymous visitor lands on an entry page instead of the bare sign-in form, and can open a read-only demo with one click. bot (admin server): one demo-session endpoint, two settings, per-session budgets and a stream reserve; no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** staff-engineer, ux-designer, senior-engineer
**Status:** written 2026-12-21 on Opus; panel findings applied the same day (§ Panel review). Claude's defaults were reviewed by the partner the same day: all kept except the demo length (eight hours) and the entry page's preview (one static sample plan card).

## Why

This is spec 3 of the four-spec Trading desk program (v277 § Program). The partner sends recruiters a link
to bomeo-capital.com, and they open it alone before any live walkthrough (v277 § Decisions). Today that
link shows an anonymous visitor one thing: the sign-in form (`frontend/src/app/app.ts:54-61` renders
`<sb-login />` on every URL but `/credit`). A recruiter without an account learns nothing about the
product. An account has to be made per person in System → Users (v207), and its password sent separately.
v274 added the one public page, Credit, about the author; there is still none about the work.

## Start gate

- **After v272 is merged and deployed.** v279 opens the app's read-only surface to anyone who clicks, so it
  relies on v272's server-side guarantees: viewer `GET`/`HEAD` only and `ADMIN_ONLY_PREFIXES`
  (`swingbot/admin/access.py`), the request budget and stream cap (v272 A5, `budget_key`, `VIEWER_STREAMS`),
  security headers (A4), the session check and SSE revalidation (C5, `stream._PRINCIPAL_KEYS`) and the
  security-event log (C3). v279 extends those seams (§2.3) and adds no defence v272 should own.
- **After v278 release 1.** The demo's first impression is the recruiter path that v278 recomposes. The entry
  page uses v277's tokens and type.
- **v275 (Credit) is merged** (`frontend/src/app/workspaces/credit/`, `App`'s public branch at `app.ts:58`).
  v279 adds a sibling branch in the same pattern.

## Decisions

| Question | Decision |
|---|---|
| What an anonymous visitor sees at any URL but `/credit` | An entry page: what the product is, how it is built, and two ways in, **Open the demo** and **Sign in** (default, confirmed by the partner 2026-12-21) |
| Who the demo visitor is | A session for one dedicated viewer account named by a setting. The partner creates it in System → Users like any viewer (default, confirmed by the partner 2026-12-21) |
| Demo data | The real (paper) book, read-only, exactly as any viewer sees it. No separate dataset (default, confirmed by the partner 2026-12-21) |
| Demo length | **Eight hours**, absolute, not sliding, so a recruiter can leave the tab open through a working day. Then the visitor returns to the entry page, with one click to start again (partner, 2026-12-21) |
| Stopping it | **Reset the demo account's password**: instant and permanent for every issued demo cookie. `DEMO_ENABLED=false` plus an admin restart stops new ones (default, confirmed by the partner 2026-12-21) |
| Live figures on the entry page | None. The entry page makes no data call, costs nothing and shows nothing stale (default, confirmed by the partner 2026-12-21) |
| Preview on the entry page | **One static sample plan card** drawn with the app's own components and invented labels; no performance figures, no screenshots (partner, 2026-12-21) |
| Guided tour | A dismissible "Start here" list in the demo naming five stops. No overlay tour (default, confirmed by the partner 2026-12-21) |
| Indexing | `index.html` gains `<meta name="robots" content="noindex">`. The site is reached by a sent link, not search (default, confirmed by the partner 2026-12-21) |

## 1. The entry page (frontend)

### 1.1 Where it lives, and the session transitions

`App` (`app.ts:49-63`) gains a third public branch in the pattern of `publicCredit` and `isCreditPath`: an
`entryView` computed over the injected path. The final `<sb-login />` keeps its meaning: it renders only once
Sign in was pressed.

| Session | Path | `signInRequested` | Renders |
|---|---|---|---|
| authenticated | any | — | `<sb-shell />` (unchanged) |
| resolving | any | — | nothing (unchanged) |
| anonymous | `/credit` | false | `<sb-public-credit />` (unchanged, v274 B1) |
| anonymous | any other, including unknown paths such as `/foo` | false | **`<sb-entry />`** (new) |
| anonymous | any | true | `<sb-login />` (unchanged form) |

`SessionStore` (`frontend/src/app/stores/session.store.ts`) transitions, each with its own spec:

| Method | Called by | Effect |
|---|---|---|
| `boot()` (unchanged) | app start | Captures the deep link (`/trades/1234`) as `redirectTo`, as today |
| `requestSignIn()` (new) | entry page **Sign in** | `signInRequested: true`; **keeps** `redirectTo` (unlike `beginSignIn`, which overwrites it, `:194`) |
| `showEntry()` (new) | the form's **Back** link | `signInRequested: false`, `error: null`; keeps `redirectTo` |
| `beginSignIn(target)`, `showPublicCredit()` (unchanged) | Credit's Sign in, the form's "About the author" | as v275 |
| `startDemo()` (new) | every demo control (§1.2) | `POST /session/demo`, then `fromIdentity` (`:163`). The existing SR58 effect lands on `redirectTo` or the Dashboard |
| `expire()` (unchanged; verified) | a 401 | Already resets `signInRequested` when the session was authenticated (`:240-252`), so an ended demo lands on the entry page. It gains one field: `ended: 'demo'` when the expiring session was a demo |
| `logout()` (unchanged) | **End demo** | `DELETE /session`, then reload: the entry page |

- `<sb-entry />` (`frontend/src/app/workspaces/entry/entry.ts`) is a bare public layout like
  `public-credit.ts`. It mounts none of the shell's live parts, so no poll or event stream runs for an
  anonymous visitor (the v274 B1 rule, extended). Its only request is the boot `GET /session`, which already runs.
- The form gains a **Back** link beside v274's "About the author". When the visitor came from the entry page on a
  coarse pointer, the form skips its username autofocus (`login.ts:56-58`), so the phone keyboard does not cover it.

### 1.2 Content and structure

One `<header>`, one `<main>` with the page's single `<h1>`, one `<footer>`. As on `public-credit.ts:26`, the
wordmark is a paragraph and a link to `/`, not a heading. Text is capped at 72ch; the figure is full width up to
1200px.

1. **Header (shared with Credit's public view as `sb-public-header`):** wordmark linking to `/`, then **Sign in** as
   a `secondary` button on both pages. Credit's Sign in therefore changes from `primary` (`public-credit.ts:27`)
   to `secondary`, so neither public page has two primaries. Credit gains no demo button; its footer gains a
   text link "See the product" back to the entry page.
2. **Lead:** the `<h1>` names the product ("Swing-trade research desk"). Two sentences say what it does (scans a
   watchlist for confirmed support and resistance setups and turns them into trade plans, alerts and paper trades)
   and what it is not (it places no real orders). One line names the stack: "Python · Angular · PostgreSQL ·
   Docker". Then **Open the demo** (the page's one `primary`, v277 §2.1) and, under it, "Read-only. No sign-up.
   Ends after eight hours."
3. **A sample plan:** one static, non-interactive card built from the app's plan components (v277 tokens),
   labelled "Sample", with an invented symbol, entry, stop, targets, the stop-to-target bar and a one-line reason.
   Its levels are illustrative and it carries no P&L, R or win rate. Its props live in one constant in `entry.ts`,
   and a spec pins that none of it is read from the API. Below 640 it is full width above the figure.
4. **How it is built:** an architecture figure in **HTML and CSS, not SVG**. It is a `<figure>` with a `<figcaption>`
   holding an ordered list of components: scanner and Discord bot, PostgreSQL, admin API and this web app, the
   refresher, in Docker on one VM behind a Cloudflare tunnel. Each component carries its language or framework.
   From 640 the list lays out as boxes with connectors on a CSS grid; below 640 the same DOM stacks as a list.
   A screen reader reads one list at every width. Colours are v277 tokens, so `contrast.spec.ts` covers both
   themes. The figure shows the components running in production at implementation time; specified but
   undeployed ones (for example v276's Java dispatcher) are added when they run.
5. **Three facts**, each a **button styled as a text row** with an arrow, which starts the demo and then opens its
   page: "Every alert is a plan with entry, stop and target" (Trades), "Every strategy is backtested before it
   alerts" (Insights › Research), "Risk is capped per trade and across the book" (Risk). They share the main
   button's busy, disabled and error states. The error line always renders under the main button (§1.3), and
   focus moves to it. No figures: the page never prints performance numbers that could go stale or be quoted out
   of context.
6. **Footer:** About the author (`/credit`), the app version as `ui x.y.z · bot x.y.z` (read from the anonymous
   `/session` body's `versions`, §2.2; omitted when absent), and "Paper trading only.
   Nothing here is financial advice."

**Widths (ui-design.md):** phone, one column, full-width buttons with 44px targets, the fact rows 44px tall;
tablet and desktop as above. **Demo off** (`demo_available: false`, §2.1): the lead drops the demo button and its
"Read-only" line, the fact rows become plain text, and the lead ends with "Sign in from the top of the page." The
header's Sign in stays the one way in. The layout audit covers both states.

### 1.3 States

| State | Shown |
|---|---|
| Starting | The pressed control shows a busy state; all demo controls are disabled |
| Demo off but the page was stale | "The demo is not available right now." |
| Per-IP limit | "Too many demo sessions from this network. Try again in N minutes." N is `Retry-After` rounded up to whole minutes; demo controls stay disabled until then |
| Server or network error | "Couldn't start the demo." Controls re-enabled for a retry |
| Arrived after a demo ended (`ended: 'demo'`) | A line above the lead, "Your demo has ended.", and **Open the demo** reads **Start a new demo** |

Every message renders in one `role="status"` region under the main button (`role="alert"` for errors), and focus
moves to it. A new demo after an ended one is an ordinary mint against §2.2's per-IP limit; there is no in-app
extension.

## 2. The demo session (server)

### 2.1 Settings (`swingbot/config.py`, section "Admin UI")

| Field | Default | `hot_reloadable` | Meaning |
|---|---|---|---|
| `DEMO_ENABLED` | `false` | **false**: "Requires restarting the ADMIN container", like `ADMIN_USERNAME` (`config.py:1335-1343`) | The endpoint mints only when true |
| `DEMO_USERNAME` | `demo` | false, same text | The viewer account a demo session belongs to |

Both go into `.env.example` and the field-coverage tests. The endpoint reads `config.DEMO_ENABLED` at call
time, as `credentials_match` reads its fields (`app.py:217-219`); a test pins that after a module reload. No
secret is involved: the demo account's password is never used, and the partner sets it to a long random value.

`_identity()` (`api_v1/session.py:31-41`) gains, **in the anonymous body only**, `demo_available`, which equals
`DEMO_ENABLED`, and `versions: {"ui", "bot"}` from `helpers.get_versions()` (partner, 2026-12-21: the entry
footer shows the version without a `GET /health`, which stays auth-guarded). It says nothing about the account's
state, which the endpoint's single 404 also hides. The
authenticated body gains `demo: true` and `demo_expires_at` for a demo session.

### 2.2 Endpoint `POST /api/v1/session/demo`

The view stays a short sequence of named helpers, each under complexity 15:

- **`_demo_refusal() -> Response | None`**, checked in this order:
  1. **Same-origin only.** `Content-Type: application/json` is required, and `Sec-Fetch-Site`, when present, must
     be `same-origin`. A form or cross-site POST gets 403 `{"error": "cross_site"}`. This closes login-CSRF: with
     `SameSite=Lax` (`app.py:93`), a cross-site top-level form POST would otherwise arrive without the partner's
     cookie and replace it with a demo one.
  2. **Already signed in:** an admin or viewer session gets 409 (sign out first).
  3. **Off or unusable:** 404 `{"error": "demo_off"}`, one body for every reason: `DEMO_ENABLED` is false;
     `DEMO_USERNAME` equals `ADMIN_USERNAME` (the admin is not an `admin_users` row, `app.py:232`, so this is
     refused explicitly); no such row; the row is disabled.
  4. **Mint limit:** a new `DemoMintLimiter` in `login_limiter.py`, sharing only `client_key()` (`:95`), counts
     **successful** mints: at most 5 per IP per rolling hour, with a `clock=` seam like `LoginLimiter`
     (`:43-44`). It is in memory in the one worker (`deploy/gunicorn.conf.py:20`) and resets on an admin restart,
     which is accepted. The password limiter is never touched, so minting cannot clear a sign-in lockout. Over
     the limit: 429 with `Retry-After` through a sibling of `rate_limited()` (`api_v1/auth.py:39`) with the demo
     wording of §1.3, since the existing message says "failed sign-ins".
- **`principals.demo_viewer_row(username) -> dict | None`** (new, in `principals.py`, with its own tests): a
  password-less lookup returning `id` and `credential_version` for an enabled viewer row, `None` otherwise. It
  does not call `touch_last_login`.
- **`_demo_session_fields(row, now) -> dict`**: the viewer fields login writes, with `credential_version` copied
  from the row as `app.py:237` does, plus `demo: true`, `demo_id` (128 random bits, hex) and
  `demo_expires_at = now + 8 h` (UTC, ISO). The view then calls `session.clear()`, `session.update(...)` and sets
  `session.permanent = False`, so closing the browser also ends it. It returns `_identity()`.
- **Security events (v272 C3):** `demo_session` with IP, outcome and `demo_id` is written for every successful mint
  and for **the first refusal per IP per limiter window**, never for each refusal, so a flood cannot grow the
  append-only table without bound. A cookie value is never logged.
- **Access and budget:** `/api/v1/session/demo` joins `EXEMPT_PATHS` (`access.py:34`), so a signed-in viewer
  reaches the view's 409 instead of the access hook's 403. It is exempt from v272's per-IP request budget, because
  it has its own limiter. It joins `_PUBLIC` in `tests/admin/access_expectations.py` in the same commit. New tests
  live in `tests/admin/` and join that directory's existing suite in `tests/suites.toml`.

### 2.3 Every request in a demo session

- **One pure check.** `principal_from_session` (`app.py:172-200`), which needs no request context and also serves
  the SSE snapshot, returns `None` for a demo session when any of these holds: `demo_expires_at <= now` (through a
  `demo_clock` seam); `demo_id` is in the **ended-demo set**; `DEMO_ENABLED` is false. It mutates nothing. The
  session is cleared in one place, the 401 path, for HTTP and SSE alike.
- **SSE.** `demo`, `demo_id` and `demo_expires_at` join v272's `stream._PRINCIPAL_KEYS` (V272-33b), so an open
  stream ends at expiry and on every stop below at its next revalidation ping.
- **End demo** adds the session's `demo_id` to an in-memory ended-demo set in the worker before clearing the cookie.
  Entries older than eight hours are dropped, so the set is bounded by the mint limit. A copied cookie therefore
  stops working at End demo, not only at expiry. An admin restart empties the set, so a copied cookie could live
  out its remaining eight hours. That is accepted and stated in § Risks.
- **Stops**, strongest first:

  | Action | Effect | Undo |
  |---|---|---|
  | Reset the demo account's password (System → Users) | Bumps `credential_version` (`principals.py:87`): every issued demo cookie fails at its next request, and new mints carry the new version | None needed |
  | Disable the account | Every demo cookie fails, and stays dead: disabling also bumps `credential_version` (`swingbot/core/db/repositories/admin_users.py:110`) | Re-enable; issued cookies stay dead, new mints work (corrected 2026-12-21, plan V279-10) |
  | `DEMO_ENABLED=false` + admin restart | No new mints, and existing demo sessions fail the pure check | Set true and restart; **unexpired demo cookies work again** (the 401 path never clears the session), so this is the pause |

- **Budgets (v272 A5 seam).** `budget_key` (v272 plan part 2, `<role>:<username>`) gains one branch: a demo session's
  key is `demo:<demo_id>`. Otherwise all demo visitors would share `viewer:demo`.
- **Streams.** The broker has 8 slots (`deploy/gunicorn.conf.py:22-24`, 16 threads). v279 adds an **admin reserve**:
  non-admin streams together may hold at most 6, so 2 are always free for the admin, whatever the viewer count.
  Within those 6, all demo sessions together hold at most 3, and each demo session holds 1. This is a total-level
  counter beside `VIEWER_STREAMS.acquire(key, ADMIN_VIEWER_SSE_MAX)` (V272-6b). A refused stream keeps v272's 429 with
  `Retry-After: 30`, and the SPA's event stream treats that 429 as "poll instead" (the plan verifies the current
  client behaviour, and adds that handling with a spec if it is missing).
- Everything else is the viewer rule unchanged: no write, no `ADMIN_ONLY_PREFIXES` route.

### 2.4 In the app (frontend)

- `SessionStore` reads `demo` and `demo_expires_at` from the payload.
- **The bar** (v277 §3.1): from 640 the read-only badge reads **"Demo"**. Below 640, as v277 does for viewers, it is
  a lock on the profile button, named "Demo, read-only", with "Demo" as the menu's first line. The profile menu
  gains **End demo** and the time left in words ("about 1 hour left").
- **Ten minutes before expiry**, one polite announcement and a toast that stays until dismissed: "Your demo ends in
  10 minutes. You can start a new one from the start page." Nothing counts down on screen.
- **Start here:** on a demo session's Dashboard, a panel under v278's toolbar titled "Start here" with five links:
  Open positions, a trade (the first open one, else the latest closed), Analytics, Risk, Guide.
  - From 1024 the links are one row of link buttons.
  - Below 1024 the panel is one 44px disclosure row ("Start here · 5 stops"), closed by default; opened, the stops
    are stacked 44px rows.
  - Dismissing hides it for the session (session storage). It never shows to the partner or a named viewer.
  - It counts against v278 §1.1's Dashboard budget, which allows 44px for it in demo sessions only.
- Nothing a viewer sees is hidden from a demo visitor, and nothing more is shown. Internal text that should not
  reach readers is spec 4's.

## 3. Operations

- **Turning it on:** the partner creates the viewer named by `DEMO_USERNAME` in System → Users with a long random
  password. Then, through `mirror-prod`, `DEMO_ENABLED=true` is set on the VM (the `.env` bind-mount rule: edit
  in place) and the admin container restarts. Verify that an anonymous `GET /api/v1/session` shows
  `demo_available: true`. The plan's rollout task writes these steps.
- **Stopping it:** the table in §2.3. In a hurry: reset the demo password.
- **Watching it:** System → Security log (v272) filtered on `demo_session`. The plan adds no dashboard.

## 4. Testing and acceptance

- **Server (pytest, `tests/admin/`):**
  - cross-site and form posts refused (403);
  - 409 for an admin and for a viewer (proving the `EXEMPT_PATHS` entry);
  - 404 with one body for each reachable reason, including `DEMO_USERNAME == ADMIN_USERNAME`, and for an account
    disabled between page load and click;
  - the mint limiter counts successes and leaves the password limiter's state untouched, with its boundary at the
    fifth and sixth mint through `clock=`, and the demo 429 wording;
  - session fields, `credential_version` copied from the row, and `permanent = False`;
  - `principal_from_session` returning `None` at `expires_at == now` and live at `now - 1s`, for an ended `demo_id`
    and for `DEMO_ENABLED` false, with no mutation;
  - an open SSE stream ending at each of those and after a password reset;
  - a password reset ending every live demo session; disable and re-enable leaving issued cookies dead, and `DEMO_ENABLED`
    off then on reviving unexpired cookies (both pinned as documented behaviour);
  - `budget_key` returning `demo:<demo_id>`; stream caps of 1 per session, 3 for demo, 6 non-admin, with an admin
    stream still accepted at the cap;
  - v272's viewer matrix tests rerun with a demo principal;
  - security events written on success and on the first refusal per window only, never with a cookie;
  - `demo_available` and `versions` present only in the anonymous body;
  - `DEMO_ENABLED` read at call time after a module reload.
- **Frontend (unit):** the `App` branch table §1.1 row by row, including `/foo` and `/credit` with
  `signInRequested`; each `SessionStore` transition in §1.1; a deep link surviving Sign in → Back → Open the
  demo; an ended demo landing on the entry page with "Start a new demo"; the entry page making no request
  beyond boot; demo-off layout; §1.3's states and focus; the shared public header on both pages; the badge, End
  demo and Start here appearing only in demo sessions.
- **Layout audit** at 390, 768, 1023, 1024, 1440 and 1920 in both themes for the entry page (demo on, demo off,
  busy, error, ended) and the Dashboard in a demo session (Start here open, closed, dismissed).
- **v272 self-attack pass** gains a demo row: mint a session, then repeat its viewer probes, plus a cross-site mint
  attempt. The live pass stays read-only.

**Rollback, in this order:** (1) reset the demo account's password, which invalidates every issued demo cookie,
because after a revert the old `principal_from_session` would accept them as ordinary viewers with no expiry;
(2) set `DEMO_ENABLED=false`; (3) revert the merge and restart the admin. No schema change: the demo account is
an ordinary `admin_users` row and may stay disabled.

## Out of scope

A separate demo dataset or anonymised book; sign-up or self-service accounts; live figures, screenshots or video
on the entry page beyond the sample plan card (see Decisions); visitor analytics beyond the security log; a demo on a different host; the
four demo blockers (spec 4).

## Risks

| Risk | Answer |
|---|---|
| The open demo is a standing invitation to probe the read-only surface | That surface already faces a hostile viewer by design (v272 § Why). The demo adds no write path; a password reset stops it instantly |
| A crawler or script mints sessions and loads the API | Same-origin JSON only, 5 mints per IP per hour, per-session budgets, and a stream cap with an admin reserve. A distributed flood stays v272's accepted risk |
| A copied demo cookie outlives End demo after an admin restart | At most its remaining eight hours, read-only; a password reset ends it |
| Visitors read the real book's losses without context | Paper-trading and no-advice lines on the entry page, and Start here points to Analytics and the Guide, which explain the figures. Whether a stranger should see the live book is the partner's call at review; the `financial-advisor` seat can be added to the plan's pre-close-out panel if the partner wants it |
| The architecture figure goes stale | It lists components running in production, and Guide chapters that describe the architecture cite it in `sources:`, so `guide_sources.py` flags it |

## Panel review (2026-12-21)

staff-engineer:
- B1 rollback revives demo cookies as non-expiring viewers -- applied (rollback order; password reset first).
- A2 login-CSRF through a cross-site form POST -- applied (JSON plus `Sec-Fetch-Site` same-origin check).
- A3 reusing the login limiter clears lockouts -- applied (separate success-counting `DemoMintLimiter`).
- A4 SSE keys and where the checks live -- applied (`_PRINCIPAL_KEYS`, pure check in `principal_from_session`).
- A5 `budget_key` and the stream counter seams; the 429 on streams -- applied (§2.3).
- A6 the "partner always has room" arithmetic -- applied (admin reserve of 2 of 8).
- A7 health requires auth; `demo_available` -- applied (anonymous `_identity()` field, flag only).
- A8 `EXEMPT_PATHS` and the access table -- applied (§2.2).
- A9 security-event flood -- applied (success plus the first refusal per window).
- A10 disable is reversible -- applied (stops table; password reset is the kill).
- A11 noindex conditional -- applied (added, as a default).
- A12 financial-advisor seat -- applied as a partner decision in § Risks; the seat is offered for the pre-close-out panel.

ux-designer:
- B1 phone form of the badge and Start here -- applied (§2.4 disclosure, 44px rows, budget allowance).
- B2 shared header and two primaries -- applied (`sb-public-header`, Sign in secondary on both pages, Credit's
  link back).
- B3 deep link and store transitions -- applied (§1.1 transition table). One premise did not hold: `expire()` already
  resets `signInRequested` for an authenticated session (`session.store.ts:240-252`), so an ended demo already lands
  on the entry page; the table pins it.
- A4 figure on phones and for screen readers -- applied (HTML and CSS list, one DOM).
- A5 fact links mint a session -- applied (buttons sharing the main button's states).
- A6 first impression on a phone -- applied in part: stack line added; a static preview is left as the partner's call.
- A7 ended message, rounding, focus -- applied (§1.3).
- A8 hard end mid-reading -- applied (sticky toast; "Start a new demo"; no in-app extension).
- A9 demo-off layout and audit states -- applied (§1.2, §4).
- A10 autofocus opening the phone keyboard -- applied (§1.1).
- A11 landmarks, one `h1`, wordmark -- applied (§1.2).

senior-engineer:
- B1 admin fields are not hot-reloadable -- applied (`hot_reloadable=False`, restart in §3; instant stop is the
  password reset).
- B2 unreachable "not a viewer" branch; admin-name clash -- applied (§2.2 step 3).
- B3 no password-less lookup; complexity -- applied (`principals.demo_viewer_row`, named helpers).
- A4 clearing inside the resolver -- applied (pure check; clear on the 401 path).
- A5 clock seam and boundaries -- applied (`demo_clock`, `clock=`; boundary tests).
- A6 `rate_limited()` wording -- applied (sibling helper).
- A7 End demo leaves a valid cookie -- applied (ended-demo set, bounded; restart caveat in § Risks).
- A8 `App` branch pattern and a store method -- applied (§1.1).
- A9 access table and suite membership -- applied (§2.2).
- A10 edge cases -- applied (§4).
