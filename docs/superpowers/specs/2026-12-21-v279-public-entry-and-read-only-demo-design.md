# v279 — Public entry page and one-click read-only demo

**Version:** ui 1.63.0 · bot 2.25.0
**Bump:** ui minor · bot patch — ui: an anonymous visitor lands on an entry page instead of the bare sign-in form, and can open a read-only demo with one click. bot (admin server): one demo-session endpoint, two settings and per-session budgets for demo visitors; no alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** staff-engineer, ux-designer, senior-engineer
**Status:** written 2026-12-21 on Opus. The partner asked for the spec to be written without stopping, so the decisions below marked **(default)** are Claude's, taken from v272, v274 and v277, and are open for the partner's review before the plan is written.

## Why

This is spec 3 of the four-spec Trading desk program (v277 § Program). The partner sends recruiters a link
to bomeo-capital.com, and they open it alone before any live walkthrough (v277 § Decisions). Today that
link shows one thing to an anonymous visitor: the sign-in form (`frontend/src/app/app.ts:54-61`
renders `<sb-login />` on every URL but `/credit`). A recruiter without an account learns nothing about
the product, and an account has to be made per person in System → Users (v207) and its password sent
separately. v274 added the one public page, Credit, about the author; there is still none about the work.

## Start gate

- **After v272 is merged and deployed.** v279 opens the app's read-only surface to anyone who clicks, so it
  relies on v272's server-side guarantees: viewers `GET`/`HEAD` only and `ADMIN_ONLY_PREFIXES`
  (already in `swingbot/admin/access.py`), the request budget (v272 A5), security headers (A4),
  session rules (C5) and the security-event log (C3). v279 adds no defence that v272 should own.
- **After v278 release 1.** The demo's first impression is the recruiter path v278 recomposes; the entry
  page uses v277's tokens and type.
- **v275 (Credit) is merged** (`frontend/src/app/workspaces/credit/`, `App`'s public branch at
  `app.ts:58`); v279 extends that branch rather than adding a second one.

## Decisions

| Question | Decision |
|---|---|
| What an anonymous visitor sees at `/` | An entry page: what the product is, how it is built, and two ways in: **Open the demo** and **Sign in** **(default)** |
| Who the demo visitor is | A session for one dedicated viewer account, named by a setting, created by the partner in System → Users like any viewer **(default)** |
| Demo data | The real (paper) book, read-only, exactly as any viewer sees it; no separate dataset **(default)** |
| Demo length | Two hours, absolute, not sliding; then the visitor returns to the entry page **(default)** |
| Off switch | `DEMO_ENABLED` (default **false**); disabling the demo viewer in System → Users ends every demo session at its next request **(default)** |
| Live figures on the entry page | None: the entry page makes no authenticated or data call, so it costs nothing and shows nothing stale **(default)** |
| Guided tour | A dismissible "Start here" strip in the demo naming five stops; no overlay tour **(default)** |

## 1. The entry page (frontend)

### 1.1 Where it lives

`App`'s anonymous branch (`app.ts:54-61`) becomes:

| Session | Path | Renders |
|---|---|---|
| authenticated | any | `<sb-shell />` (unchanged) |
| resolving | any | nothing (unchanged) |
| anonymous | `/credit`, Sign in not pressed | `<sb-public-credit />` (unchanged, v274 B1) |
| anonymous | any other path, Sign in not pressed | **`<sb-entry />`** (new) |
| anonymous | Sign in pressed | `<sb-login />` (unchanged form) |

- `<sb-entry />` (`frontend/src/app/workspaces/entry/entry.ts`) is a bare public layout like
  `public-credit.ts`: it mounts none of the shell's live parts, so no poll or event stream runs for an
  anonymous visitor (the v274 B1 rule, extended).
- **Deep links keep working.** An anonymous visitor opening `/trades/1234` sees the entry page; the path is
  recorded as the SR58 redirect, so **Sign in** or **Open the demo** both land on `/trades/1234` once the
  session exists. With no recorded path, both land on the Dashboard.
- The sign-in form gains a "Back" link to the entry page beside v274's "About the author".
- A session that expires (or a demo that ends, §2.4) returns an anonymous visitor to the entry page, not to
  the form. The form is one click away.

### 1.2 Content

Top to bottom, in one column capped at 72ch for text, with the illustration full width up to 1200px:

1. **Header row:** wordmark (v277), then **Sign in** (secondary) on the right. On Credit's public view
   the same header is used, so the two public pages look like one site.
2. **Lead:** a title naming the product ("Swing-trade research desk") and two sentences: what it does (scans
   a watchlist for confirmed support and resistance setups and turns them into trade plans, alerts and
   paper trades) and what it is not (no real orders; paper trading only, per `CLAUDE.md`). Then
   **Open the demo** (primary, the page's one primary button, v277 §2.1) and, under it, "Read-only. No
   sign-up. Ends after two hours."
3. **How it is built:** a static architecture figure (inline SVG, v277 tokens, worded labels): scanner and
   Discord bot, Postgres, admin API and this web app, the refresher, running in Docker on one VM behind
   a Cloudflare tunnel. Each box carries its language or framework. The figure reflects `main` at
   implementation time; components that are specified but not deployed (for example v276's Java
   dispatcher) are not drawn until they run in production.
4. **Three facts** as short labelled lines, each linking into the demo: "Every alert is a plan with entry,
   stop and target" (→ Trades), "Every strategy is backtested before it alerts" (→ Insights / Research),
   "Risk is capped per trade and across the book" (→ Risk). No figures: the entry page never prints
   performance numbers that could go stale or be quoted out of context.
5. **Footer:** About the author (→ `/credit`), the app version (the version the rail shows today), and
   "Paper trading only. Nothing here is financial advice."

- **Widths (ui-design.md):** phone, one column with full-width buttons (44px targets); tablet, the figure
  scales down and stays legible (labels at least 12.5px, v277 §1.3, or the figure switches to a stacked
  list below 640); desktop as above. The layout audit covers the page at its widths (§5).
- **States:** the demo button shows a busy state while the session is created; on refusal it shows the
  server's message inline under the button (§2.3), never a toast; the button stays usable for a retry
  after a 429's `Retry-After`.
- **Search engines:** `index.html` keeps `noindex` if it has it today; v279 adds no indexing.

## 2. The demo session (server)

### 2.1 Settings (`swingbot/config.py`)

| Field | Default | Meaning |
|---|---|---|
| `DEMO_ENABLED` | `false` | The endpoint answers only when true; the entry page hides the demo button when the health or session payload says it is off |
| `DEMO_USERNAME` | `demo` | The viewer account a demo session belongs to |

Both hot-reload with `.env` like every other field. No secret is involved: the demo account's password is
never used and the partner sets it to a long random value when creating the account.

### 2.2 Endpoint

`POST /api/v1/session/demo` in `swingbot/admin/api_v1/session.py`, beside `session_create`:

- **Refused, 404 `{"error": "demo_off"}`**, when `DEMO_ENABLED` is false, the account does not exist, is
  not a viewer, or is disabled. The same body for all four, so the endpoint does not reveal which.
- **Rate-limited per IP** through the existing `login_limiter` keying (`client_key`, `CF-Connecting-IP`):
  at most 5 demo sessions per IP per hour; beyond that a 429 with `Retry-After`.
- On success: `session.clear()`, then the viewer fields `viewer_principal` already pins (user id,
  credential version), plus `demo: true`, `demo_id` (a random 128-bit id) and `demo_expires_at`
  (now + 2 h, UTC). `session.permanent = False`, so closing the browser also ends it. Returns `_identity()`
  with `demo: true` and `demo_expires_at`.
- A request carrying an admin or viewer session is refused with 409 (sign out first), so a demo click can
  never replace the partner's session.
- Emits a v272 security event `demo_session` with the IP, outcome and `demo_id`; never a cookie value.

### 2.3 Every request in a demo session

- **Expiry:** the principal resolver (`app.resolve_principal`, v272's session check) treats a session with
  `demo_expires_at` in the past as anonymous and clears it; the SPA's existing 401 handling then shows the
  entry page (§1.1). The SSE revalidator applies the same check at each ping.
- **Kill:** disabling the account (System → Users) or turning `DEMO_ENABLED` off ends every demo session at its
  next request: the first through `viewer_principal`'s `disabled` check (`principals.py:82-89`), the
  second by a check beside the expiry one.
- **Budgets (v272 A5):** a demo session's budget key is `demo:<demo_id>`, not the shared viewer principal,
  so one visitor cannot spend another's budget and a scripted visitor that mints sessions is bounded by
  §2.2's per-IP limit. **Event streams:** each demo session may hold 1 stream, and all demo sessions
  together at most **3** of the broker's 8, so the partner's own streams always have room. A demo
  visitor over the cap gets the SPA's existing polling fallback, not an error.
- Everything else is the viewer rule unchanged: no write, no `ADMIN_ONLY_PREFIXES` route.

### 2.4 In the app (frontend)

- `SessionStore` reads `demo` and `demo_expires_at` from the session payload.
- **The bar** shows v277's read-only badge reading **"Demo"** in place of "Read-only" (a lock and "Demo"
  in the profile menu's first line on phones). The profile menu gains **End demo** (calls the existing
  `DELETE /session`, lands on the entry page) and shows the time left in words ("about 1 hour left").
  Ten minutes before expiry one polite announcement and a toast say the demo ends soon; nothing counts
  down on screen.
- **Start here strip:** on the Dashboard of a demo session, one line under the toolbar (v278 §1.1):
  "New here? Start with Open positions, then a trade, Analytics, Risk and the Guide." Each name is a link.
  Dismissing it hides it for the rest of the session (session storage). It never shows to the partner or a
  named viewer.
- Nothing a viewer sees is hidden from a demo visitor, and nothing more is shown. Internal text that
  should not reach readers is spec 4's.

## 3. Operations

- **Turning it on:** the partner creates the viewer `demo` in System → Users with a long random password,
  then sets `DEMO_ENABLED=true` on the VM through `mirror-prod` (the `.env` bind-mount rule applies: edit in
  place, then verify the bot and admin read it). The plan's rollout task writes these steps.
- **Turning it off:** `DEMO_ENABLED=false`, or disable the account for an immediate stop without a reload.
- **Watching it:** System → Security log (v272) filters `demo_session`; the plan adds no dashboard.

## 4. Error handling

| Case | Visitor sees |
|---|---|
| Demo off or account missing | The demo button is not shown (payload says off); a stale page that still calls gets "The demo is not available right now." |
| Per-IP limit | "Too many demo sessions from this network. Try again in N minutes." (from `Retry-After`) |
| Already signed in (409) | Cannot happen from the entry page; the SPA reloads the session and shows the shell |
| Server or network error | "Couldn't start the demo." with the button ready to retry |
| Demo expires mid-page | The next request's 401 returns the visitor to the entry page with the line "Your demo has ended." |

## 5. Testing and acceptance

- **Server (pytest, `tests/admin/`):** each 404 reason gives the same body; the per-IP limit; 409 with an
  existing session; session fields and `permanent = False`; expiry clears the session on the next request
  and on an SSE ping; disabling the account and `DEMO_ENABLED=false` both end a live demo session; the
  budget key is per `demo_id`; the demo stream cap of 3 total and 1 per session; a demo session is refused on
  every `ADMIN_ONLY_PREFIXES` route and every non-GET (reusing v272's matrix tests with a demo principal
  added); the security event is written without secrets.
- **Frontend (unit):** `App` branch table §1.1 row by row; deep-link redirect after demo and after sign in;
  entry page has no HTTP call except the health or session read; demo button hidden when off; the four
  error lines; badge, End demo and the Start here strip appear only in demo sessions.
- **Layout audit** at 390, 768, 1023, 1024, 1440 and 1920 for the entry page in both themes, plus the
  Dashboard in a demo session with the strip shown.
- **v272 self-attack pass** gains a demo row: mint a demo session, then repeat its viewer probes; the
  live pass stays read-only.

**Rollback:** set `DEMO_ENABLED=false` (instant); reverting the merge restores the sign-in form as the
anonymous view. No schema change: the demo account is an ordinary `admin_users` row.

## Out of scope

A separate demo dataset or anonymised book; sign-up or self-service accounts; live figures, screenshots or
a video on the entry page; analytics on visitors beyond the security log; a demo on a different host.
The four demo blockers (spec 4).

## Risks

| Risk | Answer |
|---|---|
| The open demo is a standing invitation to probe the read-only surface | That surface already faces a hostile viewer by design (v272 § Why); the demo adds no write path, and the off switch is instant |
| A crawler or script mints sessions and loads the API | Per-IP mint limit, per-session budgets, a stream cap that protects the partner's own streams; a distributed flood stays v272's accepted risk |
| Visitors read the real book's losses without context | Paper-trading and no-advice lines on the entry page; the Start here strip points to Analytics and the Guide, which explain the figures. The partner decides at review whether this is acceptable |
| The architecture figure goes stale | It is drawn from components running in production, and Guide chapters that cite architecture name the figure as a `sources:` entry so `guide_sources.py` flags it |
