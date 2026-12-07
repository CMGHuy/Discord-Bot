# v249 — Admin client data layer: keep page data 60 s, stop repeat fetches

**Version:** ui 1.49.0 · bot 2.19.10
**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, staff-engineer, senior-engineer

`Edge: none (integrity)`: no entry, exit, stop, sizing or alert rule changes.
The work makes bomeo-capital.com load less and show the same facts faster.
`Bump: ui minor`: a page revisited within 60 s appears at once with an
"as of" mark, which is a visible change in how the app behaves. `Bump: bot
patch`: `/analytics/by-dimension` gains a multi-dimension form; no
trader-facing behaviour.

Panel choice: the Admin UI default swaps `financial-advisor` for
`senior-engineer` because nothing here changes a figure or how it is framed;
the risk is in store and refresh code, which is that seat's lens. The
ux-designer seat covers the "as of" mark and loading states on all three
device classes.

## Why

Brainstorm with the partner, 2026-11-25. Three pains, in their words: the
same data sits on many pages, pages feel slow, and the phone is painful. On
the phone they check open trades, plans to act on, and "am I making money".

The brainstorm split the answer into three projects:

1. **This spec** — the client data layer: fetch less, reuse what was fetched.
2. Server cache — remembered bodies keyed on ledger changes, ETag/304 beyond
   `/trades`. Own spec, own brainstorm. **Built before this spec** (partner,
   2026-11-25, after the baseline below showed first loads are server-bound:
   only project 2 shortens them).
3. Dashboard/Trades content — Dashboard is "right now" (all five position
   tabs kept, recent slices, no filters), Trades is the filtered history.
   Own spec, own brainstorm.

The v240 restyle (spec committed, no plan) lands after all three; it owns the
look, the icon rail, the phone tab bar and drawers. This spec changes no
layout.

### What the survey found (read-only, 2026-11-25)

- Every workspace store is **route-scoped** and every resolver runs with
  `runGuardsAndResolvers: 'always'`, so leaving a page discards its data and
  returning refetches all of it. Only Research and Guide fetch once
  (`ensureLoaded`).
- `RouteRefreshService` (`frontend/src/app/routing/route-refresh.service.ts`)
  already refreshes only the routes whose `refreshOn` accepts the event, and
  does so by re-navigating to the same URL, which re-runs the whole resolver.
- **Analytics:** `/analytics/performance` is fetched by four tab resolvers
  (overview, attribution, execution, edge — `stores/analytics.store.ts`
  `resolveOverview`/`resolveAttribution`/`resolveExecution`/`resolveEdge`),
  again on each tab switch. Attribution fires **seven** requests: four
  `/analytics/by-dimension` calls (the chosen breakdown, `horizon`,
  `direction`, `dow`), heat-grid, strategies and performance.
- **Risk** reads the whole `/dashboard` body only to take `account_balance`
  (`stores/risk.store.ts` `readBalance`). `/dashboard` is the heaviest read:
  it loads every trade and recomputes all stats per call
  (`swingbot/admin/api_v1/dashboard.py`).
- **Dashboard** has a second `/dashboard?scope=today` call
  (`stores/dashboard.store.ts` `loadToday`) that fires when the wider
  answer carries no `today` block.
- **Degraded stream:** when SSE fails three times in a minute the client
  polls every 5 s and raises **every** event (`api/event-stream.ts`
  `startPolling` → `bumpAll`, `POLL_INTERVAL_MS = 5_000`), so the current
  page reloads in full every 5 s for as long as the stream is down.

### Baseline (production, after v250)

2026-12-05 about 11:30-12:00 UTC, a **Saturday** (partner, 2026-12-05: measure now with `--allow-any-hour` instead of waiting for the weekday window), production at `a71af1a63511` (v250 code), script `scripts/dev/admin_data_layer_timing.py`, 3 runs. With the market closed the 60 s idle counts are likely below a weekday's, so the after-run is compared only against another weekend run. "—" is not measured.

| Step | Time to content ms | Idle ms | Req | API bytes |
|---|---|---|---|---|
| cold-dashboard | 2531 / 2047 | 9187 / 12313 | 24 / 24 | 33598 / 33264 |
| trades | 1296 / 2203 | 7766 / 875 | 5 / 1 | 29115 / 32464 |
| back-to-dashboard | 188 / 219 | 3468 / 1125 | 3 / 3 | 12305 / 12091 |
| risk | 1891 / 2360 | 1719 / 2219 | 2 / 2 | 4305 / 4319 |
| analytics-overview | 1359 / 1359 | 1109 / 1125 | 3 / 3 | 9749 / 9784 |
| analytics-attribution | 984 / 937 | 1172 / 1375 | 7 / 7 | 13544 / 13554 |
| analytics-execution | 2484 / 2438 | 5984 / 2156 | 6 / 4 | 17883 / 15475 |
| analytics-edge | 312 / 469 | 1813 / 843 | 5 / 3 | 11471 / 10368 |
| analytics-pipeline | 407 / 391 | 516 / 360 | 2 / 1 | 1871 / 843 |
| analytics-tuning | 78 / 94 | 141 / 141 | 3 / 3 | 1414 / 1374 |
| analytics-partials | 453 / 906 | 344 / 391 | 1 / 1 | 3136 / 3164 |
| analytics-cancels | 297 / 359 | 234 / 234 | 1 / 1 | 11223 / 11233 |
| analytics-benchmark | 891 / 922 | 484 / 593 | 1 / 1 | 3674 / 3700 |
| analytics-return-overview | 203 / 203 | 734 / 860 | 3 / 3 | 9709 / 9742 |
| dashboard-idle-60s | — / — | 60000 / 60000 | 11 / 9 | 25015 / 23690 |

- Against the history table: Back to Dashboard time to content fell from 868 / 781 to 188 / 219 ms.
- Dashboard → Trades phone idle rose from 598 to 7766 ms (5 requests against 1); desktop stayed under 2x.
- Analytics Attribution idle fell from 17406 / 6854 to 1172 / 1375 ms.
- Analytics Cancels time to content fell from 17143 / 17331 to 297 / 359 ms, and its idle from 24341 / 17273 to 234 / 234 ms.
- Analytics Overview on return fell from 19760 / 17071 ms idle to 734 / 860 ms (`analytics-return-overview`).

### Baseline (production, before v250 — history)

Playwright, 2026-11-25 18:12–18:42 UTC, fresh browser context per run,
median of 3 runs, phone / desktop. "Req" counts `/api/v1/` requests the step
started (SSE excluded); "Idle" is when the last of them finished.

| Step | Time to content ms | Idle ms | Req |
|---|---|---|---|
| Cold Dashboard | 3419 / 2399 | 7620 / 7476 | 21 / 21 |
| Dashboard → Trades | 923 / 1379 | 598 / 615 | 1 / 1 |
| Back to Dashboard | 868 / 781 | 2448 / 2539 | 3 / 3 |
| Risk | 2115 / 2423 | 2068 / 2386 | 2 / 2 (`/risk` + `/dashboard`) |
| Analytics Overview (return) | — | 19760 / 17071 | 3 |
| Analytics Attribution | — | 17406 / 6854 | 7 / 8 |
| Analytics Cancels | 17143 / 17331 | 24341 / 17273 | 5 |

- `/analytics/performance` is fetched 5–6 times per pass over the nine tabs;
  clicking the already-active Overview tab refetches its three reads.
- 60 s idle on Dashboard: 19 / 14 requests, mostly `/dashboard` (5–6 a
  minute) and `/live`; the same refreshes fire on Risk and Analytics.
- Server time dominates; bodies are 1–32 KB. Median total per request:
  `/analytics/performance` 20.8 s, `variance-band` 17.2 s,
  `cancel-precision` 17.1 s, `override-fidelity` 13.9 s, `equity-curve`
  12.3 s, `/analytics/by-dimension` 7.0 s, `/equity/candles` 6.7 s,
  `/dashboard?mode=today` 5.8 s (p90 14.6 s), `/risk` 2.3 s.

**What this means for this spec.** Every repeat read removed here saves
seconds of server time, not bytes, and the 60 s page memory turns a 17–20 s
Analytics return into an instant one. It does not make any first load
faster: that is project 2's job, and the numbers above are its baseline too.

## Goals

1. A page revisited **within 60 s** of its last successful load shows its
   data at once, with an "as of HH:MM · updating" mark, and refreshes in the
   background. Older than 60 s: today's loading state (partner's choice).
2. A page whose data an event invalidated while the partner was elsewhere is
   **never** shown from memory — it loads fresh, whatever its age.
3. Analytics fetches `/analytics/performance` once per scope and serves it to
   every tab under the same 60 s rule; Attribution's four breakdown reads
   become one request.
4. Risk takes its balance from the `/risk` body it already fetches, not
   `/dashboard`.
5. The `/dashboard?scope=today` client fallback is deleted; the server
   already sends the `today` block where it is needed.
6. A degraded stream polls only what the current page listens to, every 15 s,
   backing off to 60 s after two minutes; page memory is off while degraded.
7. The same Playwright script measures before and after on production;
   the after numbers go into this spec's close-out commit.

## Non-goals

- No server-side caching, ETag or snapshot change (project 2).
- No layout, tab, navigation or content change on any page (project 3, v240).
- No change to what any figure means or how it is computed.
- No persistence across browser reloads (no localStorage/IndexedDB cache of
  API bodies): a full page load or the Refresh button always fetches fresh,
  as `freshInterceptor` already arranges.
- `/risk` readers (Risk page, System Providers) stay as they are; `/risk`
  already has a 15 s single-flight TTL on the server.

## Anti-goals

- **Showing a figure as current when it is not.** Every page served from
  memory carries its "as of" time until the background refresh lands. A
  failed background refresh keeps the mark and says it failed, as the
  existing per-panel error states do; it never silently drops the mark.
- **Showing stale prices as live.** The live-values overlay
  (`live-values.store.ts`) keeps patching prices on a page served from
  memory exactly as it does on a fresh one.
- **A cache that outlives a write.** Any mutation the partner makes
  (`requestMutationRefresh`) clears every remembered page, not just the
  current one.
- **Growing memory without bound.** The cache holds a bounded number of
  entries (a small fixed cap, least-recently-used out) and drops anything
  older than 60 s on read.

## Design

### 1. Page memory (the 60 s rule)

A root-provided cache keyed by **resolved route URL** (path + query string)
holds, per entry, the resolver's result, its fetch time, and a `stale` flag.

- On navigation, the resolver asks the cache first. An entry that is not
  `stale` and is younger than 60 s is handed to the route at once; the
  resolver then refetches in the background and swaps the result in when it
  lands. Otherwise the resolver runs as today.
- `RouteRefreshService` marks **every cached entry** whose route's
  `refreshOn` accepts a raised event as `stale`, not only the current route.
  The current route still refreshes as today.
- A mutation refresh empties the cache.
- The "as of HH:MM · updating" mark appears only on a page served from
  memory, from the moment it renders until its background refresh lands
  (then it disappears) or fails (then it reads "as of HH:MM · refresh
  failed"). One shared component, placed where each workspace already shows
  its header meta; on phone it wraps under the title, never truncates the
  title.

The cache keeps **resolver outputs (the API bodies as received)**, never
store state: the live-values overlay patches the store after the body lands,
so a page from memory gets the same overlay pass as a fresh one and no
patched price is ever remembered (panel, senior-engineer 9). A page served
from memory renders identically to a fresh one with the same data (golden
test per workspace, one of them with an overlay applied).

### 2. Analytics: one performance read, one breakdown read

- `/analytics/performance` for a given scope is held at store level and
  reused by every tab under the 60 s rule and the stale flag, instead of
  being refetched in four resolvers.
- `/analytics/by-dimension` accepts several dimensions in one call
  (e.g. `dims=strategy,horizon,direction,dow`) and returns one block per
  dimension, each identical to today's single-dimension body. The single
  `dim` form stays working for any other caller. Attribution makes one
  breakdown request instead of four.
- A dimension that fails comes back as its own error block
  (`{"error": ...}` in place of its body) while the others succeed, so each
  bar list keeps its own error state as today. An unknown dimension name is
  a 400 for the whole request, as an unknown `dim` is today.

### 3. Risk balance from the read it already makes

`/risk` already returns `account.balance` (`risk.py` `_account_balance`),
and the Risk page already fetches `/risk`. `readBalance` and its
`/dashboard` call are deleted; the balance comes from the `/risk` body.
No new endpoint. (Author's call after the builder check: `/risk`'s value
falls back to `base_balance` and ignores a non-positive balance, where
`/dashboard` passes the raw config value. Taking every Risk-page figure from
one body is the more consistent of the two; a test pins that the KPI shows
`/risk`'s balance.)

### 4. Dashboard `today` fallback

The server already sends a `today` block for `all` and `range`
(`_TODAY_BLOCK_MODES`); `loadToday` only fires against an older backend. The
client fallback is deleted with its tests. A server test pins the `today`
block for `all` and `range`. The `active`/`today` responses and their frozen
goldens under `tests/admin_perf/golden/` stay byte-identical (author's call
after the builder check).

### 5. Degraded-stream polling

While degraded, the poller raises only the events the current route's
`refreshOn` accepts, every 15 s for the first 2 minutes of the outage, then
every 60 s until the stream recovers (author's call after the builder check:
a time-based back-off needs no change signal from the server, where an
"unchanged data" back-off would). Hidden tabs still skip; the 30 s SSE
recovery attempt stays.

**Page memory is off while degraded.** Events are no longer raised for other
routes, so their entries could not be marked `stale`; entering the degraded
state empties the cache and no page is served from memory until the stream
is live again. This keeps Goal 2 true during an outage.

### 6. Measurement

A Playwright script (kept under `scripts/dev/`, credentials from `.env`
loaded inside it and never printed) measures, at phone (390×844) and desktop
(1440×900), median of three runs: cold Dashboard, Dashboard→Trades→Dashboard,
Risk, and each Analytics tab in turn plus the return to Overview — request
count, API bytes, time-to-content — and 60 s idle on Dashboard. Its before
numbers are above; the after numbers are recorded at close-out.

### 7. Rules added by the panel review

**Cache wiring and lifecycle**
- Each entry stores the `ResolverRouteData` of the route that produced it, so
  stale-marking calls that route's `refreshOn` without re-matching the URL.
  A test raises an event through `RouteRefreshService` against a non-current
  cached entry and asserts the next visit misses.
- Every write to the cache carries a generation number; a mutation clear,
  logout, a 401, or a stream reconnect bumps it, and a background response
  from an older generation is dropped. Overlapping refreshes of one key keep
  the newest response. Test: a mutation clear during an in-flight background
  refresh does not repopulate the cache.
- The cache is emptied on **every** SSE reconnect (not only on entering
  degraded), on logout and on any 401: events raised while the stream was
  down, or lost to an admin restart resetting the broker's sequence
  (`deploy/gunicorn.conf.py`), could otherwise leave an invalidated entry
  looking fresh.
- `/analytics/performance` shares this same cache and stale path; its key is
  the request URL including the scope query parameters. There is no second
  cache.

**Server side**
- The multi-dimension `by-dimension` form loads and scopes the closed trades
  **once** and groups them per dimension; it must not loop over the
  single-dimension handler, which would hold one of the admin worker's
  request threads for ~4× as long. It answers HTTP 200 when at least one
  dimension succeeded, each failing dimension as `{"error": ...}`; all
  failing is a 500 like today's single form. Backend tests: all-succeed
  equals four single calls block for block; one-fails; all-fail.
- Risk balance: when `/risk` returns `account.balance` null, the KPI renders
  the existing "— · 3.00%" fallback; zero/negative never reach it (`/risk`
  drops them). Both cases tested.
- Design 4 extends the existing pin in `tests/admin/test_api_v1_dashboard.py`
  to assert the `today` body for `all`/`range`, rather than adding a new test.

**Poller state**
- The outage start is recorded when the stream degrades; recovery clears it,
  and a second outage starts a fresh 2-minute 15 s window. A route change
  does not reset the clock. Fake-timer tests cover recovery reset and a
  second outage.
- While degraded the existing connection indicator must say live updates are
  paused; if it does not today, it gains that line (ux-designer 6).

**The "as of" mark**
- `aria-live="polite"`; the failed state carries text and an icon, not
  colour alone.
- Its line height is reserved (or it overlays the header meta) so the page
  does not reflow when it appears or clears on phone.
- "refresh failed" sits next to a Retry control (44 px touch target) that
  runs the page refresh.
- Time is formatted with the admin's existing timestamp helper, in the same
  zone as other admin times; an entry is at most 60 s old, so no date is
  ever needed.
- A background swap preserves pager page, filters, expanded rows and scroll
  position; one test per paged workspace.

**Loading and checks**
- Cold Analytics loads stay slow until project 2: the plan checks every
  Analytics tab shows per-panel skeletons, not a blank page, while loading.
- UI check: the mark at 390, 768 and 1440 widths with the longest workspace
  title, plus `node frontend/scripts/layout-audit.mjs` (`ui-design.md`).
- Every new or changed function stays under complexity 15
  (`code-complexity.md`); new frontend specs and backend tests join an
  existing suite in `tests/suites.toml` (`testing-cost.md` § Test suites).

**Ops and ownership**
- The measurement script is read-only and runs off-hours (after the US close
  and outside the 22:40 UTC jobs), since cold Analytics passes compete for
  the admin worker's request threads.
- Because project 2 ships first, the "before" baseline is **re-measured
  after project 2 deploys** and recorded here before this plan starts; the
  numbers above then become history. Project 2's spec states how its
  ETag/304 and ledger-keyed bodies sit under this cache, including the
  `dims=` form's key. A background refresh here sends the browser's normal
  conditional request, so a 304 refresh costs the server almost nothing.
- Owner: the admin SPA. Removal condition: if, after project 2, return visits
  measure within 300 ms of a memory hit without the cache, the 60 s layer is
  removed in a follow-up rather than kept for its staleness logic.
- Rollback: SPA and API ship in one image; `scripts/ops/rollback_to.sh`
  reverts both together. Deleting `loadToday` is safe only because the
  frontend never runs against an older backend.

## Testing

- Frontend: cache hit under 60 s, miss at 60 s, `stale` forces a miss,
  mutation empties the cache, LRU cap, "as of" mark lifecycle (shown,
  cleared on success, "refresh failed" on error), a page from memory renders
  identically to a fresh one (golden per workspace), live-values still patch
  a page from memory.
- Analytics: one performance request across all four tabs inside 60 s; one
  breakdown request on Attribution.
- Degraded poller: only current-route events raised; 15 s for two minutes,
  then 60 s; hidden tab skips; entering degraded empties page memory and
  nothing is served from memory until live again.
- Risk: the KPI balance is `/risk`'s `account.balance`; no `/dashboard`
  request from the Risk page.
- Backend: multi-dimension `by-dimension` equals the four single calls
  block for block; one failing dimension yields its error block while the
  others return; an unknown name is a 400; `/dashboard` carries `today` for
  `all` and `range`, and the `active`/`today` goldens are unchanged.
- UI checked at phone, tablet and desktop widths (`ui-design.md`).

## What follows

Project 2 (server cache) and project 3 (Dashboard/Trades content) each get
their own brainstorm and spec; then v240's plan.

## Panel review

Spec review, 2026-11-25, on 5946d12e. No BLOCKING findings. All ADVISORY
findings applied in Design § 7 unless noted.

- ux-designer 1: mark has no a11y contract -- applied
- ux-designer 2: mark reflows the phone page -- applied
- ux-designer 3: "refresh failed" names no next step -- applied (Retry, 44 px)
- ux-designer 4: background swap may reset pager/filter/scroll -- applied
- ux-designer 5: "as of" time format/zone unstated -- applied
- ux-designer 6: degraded mode invisible -- applied
- ux-designer 7: cold Analytics loading state must be per-panel skeletons -- applied
- ux-designer 8: UI check names no tooling -- applied
- staff-engineer 1: baseline/goal text assumes v249 ships first; layering with project 2 -- applied (re-baseline after project 2; layering owed by project 2's spec)
- staff-engineer 2: brief SSE drops and admin restarts leave stale entries -- applied (clear on every reconnect)
- staff-engineer 3: multi-dim form must load trades once -- applied
- staff-engineer 4: measurement load on the single admin worker -- applied (off-hours, read-only)
- staff-engineer 5: no clear on logout/401, no owner or removal condition -- applied
- staff-engineer 6: no rollback sentence -- applied
- senior-engineer 1: URL key to refreshOn mapping unstated -- applied
- senior-engineer 2: late responses can overwrite newer/cleared state -- applied (generation number)
- senior-engineer 3: performance "store level" vs route-scoped stores; key undefined -- applied
- senior-engineer 4: partial-failure status and all-fail case -- applied
- senior-engineer 5: null balance render untested -- applied
- senior-engineer 6: reuse existing `_TODAY_BLOCK_MODES` test -- applied
- senior-engineer 7: poller state machine unspecified -- applied
- senior-engineer 8: complexity and suites not mentioned -- applied
- senior-engineer 9: caching store state could remember overlay prices -- applied (cache API bodies only)

## Panel review (pre-close-out, 2026-12-07)

Range `eab1d34ab..05d5435c4`. ux-designer, staff-engineer and senior-engineer: no BLOCKING findings. ADVISORY, none applied in this work:

- ux-designer 1: the mark's reserved line costs vertical space on pages never served from memory -- rejected: the reserved line is what keeps the heading from reflowing (Goal 2); the 390 px layout audit has 0 findings
- ux-designer 2: a failed refresh over a remembered page announces politely, where the retry bar was `role="alert"` -- open, follow-up
- ux-designer 3: focus is lost after the mark's Retry removes the button -- open, follow-up
- ux-designer 4: `--warn` contrast at `--text-micro` in both themes not shown -- open, follow-up
- staff-engineer 1+2: the `?dims=` form carries no ETag or tag, so it never answers 304 and bypasses the v250 `#fp=` single-flight and `read_direct` guards -- open, follow-up (a `dims=` key is owed by project 2)
- staff-engineer 3: the 300 ms removal condition has no owner -- judged at the after-run below
- staff-engineer 4: rollback is the whole-image `rollback_to.sh`; no runtime switch for page memory -- accepted: the layer is memory-only and `dims=` is additive
- staff-engineer 5 / senior-engineer 1: a failed `dims=` block returns `f"{type(exc).__name__}: {exc}"` (analytics.py:293; `reports.py:47` does the same) -- open, follow-up (test line 462 pins the text)
- senior-engineer 2-7: `_dimension_body` pass-through, `_scoped_once` box, `take_view_state` coupling, duplicate `loadBreakdowns`/`resolveAttribution`, `activate` mixing three jobs, `Async` edge coverage -- accepted as style or fragility notes, no defect found

## Results (2026-12-07)

Shipped as ui 1.56.0 / bot 2.20.7 (merge `05d5435c4`, CI green on `ce576c752`, deployed). Per-task reviews clean; final whole-branch review 0 blocking.

- A second visit inside 60 s paints from page memory with an "as of HH:MM" mark; the Attribution tab makes one `dims=` request; a degraded stream polls at 15 s backing off to 60 s.
- Three-width check 27/27 and `layout-audit.mjs` 0 unallowed at 390/768/1440, on a local instance over a prod replica whose sync ended MISMATCH on five volatile ops tables (partner accepted the copy for this check).
- Found and fixed at the end: a doubled indicator (the mark beside `sb-async`'s own chip, spinner and Retry); `sb-async` now stays quiet while the mark is shown (`baf2a421c`). The KPI tile "Updating" spinners are left as they were.
- Known limits: after a refresh outside recording (retry, snapshot follow, a preset round trip) a revisit inside 60 s can briefly replay the older body under its mark; the Guide chapter read and the Plan-detail chart read sit outside page memory; the `/risk` `base_balance` fallback applies only on the snapshot path (with the refresher off a non-positive live balance gives null).
- **After-run not yet done (Goal 7).** The production after-numbers, weekend against the weekend baseline above, and the verdict on the 300 ms removal condition (§ 7) are owed. Run `V249-1`'s script off-hours against production, then record them here.

