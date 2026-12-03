# v253 — Motion, attention glow and loading states: smooth transitions, persistent cues for real-money events, never a blank table

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader
**Split:** second half in v256 (§4's in-page transitions: page-enter stagger, tab and segment slide, list insert and remove, count-change glow), 2026-11-27, partner; the plan needed 21 tasks against the 20-task cap.

`Edge: none (integrity)`: no trading rule changes. `Bump: ui minor`: every
page enters, switches tabs, loads and signals events differently. `Bump: bot
patch`: only if §2.4 finds a lifecycle event the client can't see yet. In that
case a read-only field is added to an existing payload, with no
trader-facing behaviour change.

Panel choice: `veteran-trader` replaces the Admin UI default
`financial-advisor` because the attention vocabulary decides which
real-money events (fills, stops, targets, gaps, expiries) pull the eye.
`senior-engineer` replaces `staff-engineer`: the work is component code, not
seams.

Second of four specs (v252 → **v253** → v254 → v255). **Depends on v252**:
keyframes and mixins are written in its SCSS partials, and its gates
compile SCSS before parsing. Mockups (animated):
`.superpowers/brainstorm/1313-1795703652/content/motion-glow-loading.html`.

## Why

The partner asked for "more smooth transitions, better loading state
indication, glowing to catch attention". v195 (Graphite) deliberately removed
the page entrance, the panel stagger, the hover lift, the primary-button glow
and the ambient drift. The partner chose **"purposeful richer"**: bring
transitions back, and add attention cues only for events that need action.
Nothing loops without a reason; hover and buttons never glow.

The partner asked to **remove the in-app Motion switch** (On/Reduced/Off,
v168) and run motion always. After the panel, the partner also approved
honouring the operating system's "reduce motion" setting in CSS only (D1).

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | **No in-app Motion switch.** Motion is on for everyone, **except** that a CSS-only `@media (prefers-reduced-motion: reduce)` block drops movement: slides, fade-up, count-up, view transition, shimmer sweep and halo expansion. Opacity and colour changes stay. (Partner, 2026-11-26, after the ux-designer panel.) | Keep the switch; ignore the OS setting |
| D2 | **Halo ×3 then rest** for a *new* alert. **Real-money events persist until the position is opened** (§2). | A 10s glow that fades (panel: a stop missed while away is a lost alert); breathing edge on everything; light sweep |
| D3 | Every attention cue carries a **text chip** besides its colour (`TP1`, `STOP`, `NEAR`, …), so no cue is colour-only. | Colour-only rings |
| D4 | Loading: **shaped skeleton plus top progress bar** for first loads; **refresh in place** for later loads, built by extending `sb-async`, not replacing it. | Today's pulse bars; a skeleton on every poll |
| D5 | Page enter via `withViewTransitions()`, **skipped for background refreshes**. | `@angular/animations` |
| D6 | **Stale depends on the session.** A price is stale only while the US market is open; when it's closed, rows show `MARKET CLOSED` once in the panel header and are not dimmed. | Stale at 2 × the poll interval regardless (panel: permanent weekend noise) |

## 1. Motion tokens and the reduced-motion block

`_tokens.scss` keeps `--dur-instant` 90ms, `--dur-ui` 120ms, `--dur-base`
160ms and `--dur-slow` 260ms, and adds:

- `--dur-enter: 450ms`: page and panel entrance.
- `--dur-glow: 1600ms`: one halo pulse.
- `--stagger: 60ms`, capped at 5 steps (300ms).

Animations move only transform, opacity, filter, clip-path and
background-position, with **two named exceptions**, each confined to
`_motion.scss`:

- glow rings animate `box-shadow`
- list removal collapses height via `grid-template-rows: 1fr → 0fr`

`@media (prefers-reduced-motion: reduce)` lives once in `_motion.scss`. It
sets the transform-based keyframes to `none`, makes the halo a static 2px
ring, and leaves fades and colour flashes as they are. The TypeScript side
reads it through `MotionService.animate` (§1.1).

### 1.1 Removing the Motion switch (the real footprint)

The switch is wired through about 154 references in 21 files (measured
2026-11-26; the plan re-derives the list at its first task). Among them:

- `shell.ts` (writes `dataset.motion`)
- `profile-menu.ts` (the control)
- `confirm-dialog.ts`, `layout.ts`, `flash.ts` (`mode() === 'off'`),
  `count-up.ts` (`motion.full()`) and `draw-in.ts`
- `index.html` (`data-motion=pending`)
- `tokens.css` / `motion.css`
- `motion-css.spec.ts`, `tokens.spec.ts` and `test-setup.ts`

Order of removal, each step green:

1. `MotionService` shrinks to one read-only signal, **`animate`**: true
   unless `matchMedia('(prefers-reduced-motion: reduce)')` matches (it
   re-reads on change). `mode()`, `full()` and the stored preference go.
   Every caller moves to `animate()`.
2. **Test default:** `test-setup.ts` provides `animate = false`, so specs
   still read final text synchronously after one `detectChanges`, as they
   do today under Off. A spec that tests motion itself overrides it to
   true.
3. The profile-menu control, the stored preference and `index.html`'s
   `data-motion` go. The `[data-motion=…]` rules in `_motion.scss` become the
   single `prefers-reduced-motion` block.
4. **Last:** `--motion-scale` is deleted once nothing reads it (`async.ts`
   and the duration tokens read it today); the duration tokens become plain
   values.

## 2. Attention cues

### 2.1 The vocabulary

| Event | Look | Lasts until |
|---|---|---|
| New alert | accent halo ×3 (`--dur-glow` each), then an accent dot labelled "new" | the alert is opened |
| Entry filled | steady accent ring + `FILLED` chip (stop and targets are now live) | the position is opened |
| Target hit (TP1, TP2) | steady mint ring + `TP1`/`TP2` chip (TP1 usually means moving the resting stop) | the position is opened |
| Stop hit | steady coral ring + `STOP` chip | the position is opened |
| Gapped through stop | steady coral ring + `GAP −1.4R` chip with the **realised R** (filled at the open, beyond the stop) | the position is opened |
| Plan expired or invalidated | steady amber ring + `EXPIRED` chip (cancel the resting order) | the plan is opened |
| Near stop: open position, fresh price, price within **≤ 0.25R** of the stop (inclusive) | steady 2px coral edge + `NEAR` chip, no pulse | the condition ends |
| Stale price: market open and price older than 2 × the poll interval | row dims to 0.55 opacity, dashed border, amber `STALE 3m` chip | the price is fresh or the market closes |
| Market closed | one `MARKET CLOSED` chip in the panel header; rows not dimmed | the market opens |

Hover, buttons and anything else never glow. The ring width is 2px
everywhere, so it is visible on a phone.

### 2.2 Rules

- **One injectable, `AttentionService`** (root), owns the seen-store, the
  queue and the event-to-kind mapping. Components use the `sbAttention`
  directive (`kind` input) and write no glow CSS.
- **Seen-store:** `localStorage`, one key, a set of
  `<kind>:<id>` entries (alert, trade or plan id), pruned to the last 500.
  An entry is written **when the item is opened** (row click, detail open),
  never on render. It syncs across tabs via the `storage` event. It is
  **per browser**: a phone and a desktop each track their own "seen", and
  the spec says so in the Guide. Every access is wrapped in try/catch;
  without storage, cues show until reload. The plan verifies that the ids
  used are unique across bot restarts.
- **Halo queue:** at most three halos animate at once, and only on rows
  **inside the viewport** (IntersectionObserver). An event whose row is off
  screen starts its halo when the row scrolls in. Meanwhile the panel header
  shows a count chip (`2 new ↓`) that scrolls to the first one when tapped.
  Priority when the queue is full: stop and gap > target > fill > expired >
  new.
- **Screen readers:** one `aria-live="polite"` region in the shell announces
  each event once ("NVDA stop hit, −1.0R"); stop and gap use
  `aria-live="assertive"`. Dots and chips carry text, never colour alone.
- **Near stop** reads the plan's stop and entry. With no stop, or a stale
  price, it never shows.
- The session state comes from the existing `MarketStatus` the client
  already receives; no new clock logic in the browser.

### 2.3 Gate

The v252 compile-then-parse gate (extended in `motion-css.spec.ts`) fails any
`box-shadow` or `grid-template-rows` animation outside `_motion.scss`, and
any `[sbAttention]` kind not in the vocabulary.

### 2.4 Event sources

The plan's first task maps each event in §2.1 to the client field it reads:
position status, lifecycle fields, exit reason and the fill price versus the
stop for gaps. An event with no client-visible source gets a read-only field
on the existing payload (the bot patch above), never a new endpoint.

## 3. Loading states (extending `sb-async`)

`sb-async` (`ui/async.ts`) already has a `shape` input (`table` | `panel` |
`figure` | `tiles`, default `table`), an `asyncInputs` helper that reports
`loading = false` whenever data is on screen, and a `staleAsOf` badge for
error-with-data. This spec **extends** it:

- **`shape` becomes required** (the `'table'` default is removed). It keeps
  its four values and gains a `size` input (`rows`/`cols` for table, `n` for
  tiles) so the skeleton matches the content's size. A source-scan
  assertion in `async-coverage.spec.ts` fails an `<sb-async` without
  `shape`. The call-site count comes from that spec (26 non-spec uses on
  2026-11-26).
- **First load:** a 3px indeterminate top bar (accent, soft glow) plus the
  shaped skeleton, which shimmers (background-position sweep, 1.4s). Under
  reduced motion it is a static tint with no sweep.
- **Refresh:** `asyncInputs` gains **`refreshing`** (loading while data is
  on screen), and `sb-async` a `refreshing` input. The data stays. The panel
  header shows a 12px spinner and an `as of 14:32:05` chip carrying the
  **price time** (the payload's `as_of` or quote time), never the fetch
  time. On phone the chip wraps under the panel title, never beside it.
  Rows whose values changed flash as today.
- **Error after data:** the existing `staleAsOf` badge becomes this chip in
  amber, and an inline bar below the header shows the error with a Retry
  button (44px tall on touch). It has `role="alert"`. The data stays
  dimmed. Error with no data: today's error state with Retry.
- **Route change:** the shell's route spinner becomes the same top bar on
  the shell's top edge. It has its own `view-transition-name`, so the
  view-transition snapshot doesn't freeze it (§4).
- **v249 overlap:** v249 adds an "as of" mark for remembered pages. The
  refresh chip **is** that mark's visual. Whichever lands second adapts to
  the other; the plan checks v249's state at its first task.

## 4. Transitions

| Transition | Behaviour |
|---|---|
| Route change | `withViewTransitions({ onViewTransitionCreated })` cross-fades routes. The hook calls `skipTransition()` for background refreshes (`RouteLoadingService.isBackgroundRefresh`) and for same-URL reloads (`onSameUrlNavigation: 'reload'` stays). |

The in-page transitions (new-route panels fading up in a capped stagger,
tab and segment slide, list insert and remove, the count-change glow) moved
to **v256** at the split. v253 still defines `--dur-enter` and `--stagger`
(§1) and `RouteLoadingService.entering`, which v256 consumes.

Every animation ends in its final state if its element is removed or
re-rendered mid-animation: no stuck `will-change`, no half-faded row.

## Tests

- `MotionService.animate`: follows `prefers-reduced-motion`, including a
  change while running; the test default is false; no `mode()` remains (a
  source-scan assertion).
- Reduced-motion block: the compiled CSS contains it, and it removes every
  transform keyframe while keeping the fades (style gate).
- `AttentionService` and `sbAttention`:
  - each kind sets its class and chip
  - the halo ends after three pulses
  - persistent kinds stay until opened; the seen entry is written on open,
    not on render
  - storage that throws, the 500 prune, and cross-tab sync
  - the queue cap of 3 with priority order
  - off-screen events wait and are counted in the header chip
  - the live-region text, and assertive for stop and gap
- Near stop: shown at exactly 0.25R, hidden just above it; hidden with a
  null stop and with a stale price.
- Stale versus closed: no STALE while the market is closed; the
  MARKET CLOSED chip appears; STALE at exactly 2 × the poll interval while
  open.
- Gap: the chip shows the realised R from the fill price.
- `sb-async`:
  - every shape and size renders the right skeleton
  - `refreshing` keeps the data and shows the chip with the price time
  - error-after-data keeps the data and shows Retry and `role="alert"`
  - `async-coverage.spec.ts` fails a missing `shape`
- View transitions: skipped for background refreshes and same-URL reloads;
  the top bar keeps animating during a transition.
- **Layout:** `frontend/scripts/layout-audit.mjs` at 390, 820, 1023, 1024
  and 1440. It runs once with animations frozen at their end state, and
  once **mid-transition** (the route cross-fade; v256 adds its own cases) to check for
  sideways overflow while moving. The v252 screenshot script runs at the
  same widths.

## Out of scope

- Dialog, drawer, sheet and toast motion: v254, which reuses `sbAttention`
  and these tokens.
- Chart draw-in and the live price pill: v255.
- Page-enter stagger, tab and segment slide, list insert and remove, count-change glow: v256 (split 2026-11-27).
- Earnings or OPEX entering an open position's holding window. The
  veteran-trader seat asked for it; it is a separate event source with a
  `fundamental-analyst` review, and a candidate for its own spec.

## What follows

v254 builds the overlays and typed toasts on `AttentionService`. v256 adds the in-page transitions on v253's tokens and reduced-motion block.

## Panel review

Run 2026-11-26 on the spec as committed (a73b75a6).

- ux-designer 1 (BLOCKING): always-on motion with no reduced-motion fallback -- applied after partner decision (D1, §1: CSS-only `prefers-reduced-motion`, no in-app switch)
- ux-designer 2: target/stop/near-stop cues colour-only, 1px edge -- applied (D3 chips, 2px rings)
- ux-designer 3: no text alternative or live announcement -- applied (§2.2 screen readers)
- ux-designer 4: halo cap may queue off-screen events -- applied (viewport-only halos, header count chip)
- ux-designer 5: refresh chip on phone headers -- applied (wraps under the title)
- ux-designer 6: Retry target and announcement -- applied (44px, `role="alert"`)
- ux-designer 7: height collapse and box-shadow break transform-only rule -- applied (two named exceptions in §1)
- ux-designer 8: tab slide may widen page on phone -- applied (`overflow: clip`, 12px on phone)
- ux-designer 9: frozen screenshots miss mid-animation overflow -- applied (mid-transition layout audit)
- senior-engineer 1 (BLOCKING): `shape` already exists with a default -- applied (§3: keep the values, make it required, add `size`, coverage-spec gate)
- senior-engineer 2 (BLOCKING): refresh has no input; error-with-data already maps to `staleAsOf` -- applied (`refreshing` in `asyncInputs`, the badge becomes the chip, Retry bar)
- senior-engineer 3 (BLOCKING): count-up exists (900ms, count-first) -- applied (§4 keeps it as is, adds only the change glow)
- senior-engineer 4 (BLOCKING): switch footprint ~154 refs/21 files, test default -- applied (§1.1 removal order, `animate=false` test default, `--motion-scale` last)
- senior-engineer 5: view transitions vs background refresh and the route bar -- applied (D5, §3 route change, §4 page enter)
- senior-engineer 6: seen-store owner, id uniqueness, write timing, cross-tab -- applied (§2.2)
- senior-engineer 7: box-shadow gate mechanism unnamed -- applied (§2.3)
- senior-engineer 8: "27 call sites" -- applied (count from `async-coverage.spec.ts`, 26)
- senior-engineer 9: missing tests (mid-animation removal, stagger cap, near-stop boundary) -- applied (Tests)
- veteran-trader 1 (BLOCKING): 10s fade on stop/target hits loses real-money alerts -- applied after partner decision (D2, persistent until opened)
- veteran-trader 2 (BLOCKING): stale without session awareness -- applied (D6, `MarketStatus`)
- veteran-trader 3: near-stop on a stale price -- applied (hidden when the price is stale)
- veteran-trader 4: gap through stop missing -- applied after partner decision (§2.1 GAP chip with realised R)
- veteran-trader 5: entry filled and plan expired missing -- applied after partner decision (§2.1)
- veteran-trader 6: earnings/OPEX in the holding window -- rejected for this spec: a separate event source needing a fundamental-analyst review; listed in Out of scope as a candidate spec
- veteran-trader 7: queue priority and per-browser seen -- applied (§2.2)
- veteran-trader 8: chip must show price time, not fetch time -- applied (§3 refresh)

## Results

### V253-1 start gate (2026-12-02, 624cf2f0)

- **v252:** merged (every marker of `scripts/dev/v253_start_gate.py` present).
- **v249:** unbuilt. Per Handoff 1, the v253 refresh/stale chip
  (per panel, price time) and v249's `sb-as-of-mark` (page heading, fetch
  time) are separate and both stay; V253-9 checks they do not overlap if
  v249 is built by then.
- **Motion-switch footprint:** 235 references in 31 files (tokens
  `MotionService`, `provideMotion`, `data-motion`, `--motion-scale`,
  `MotionMode`, `MotionState`; specs included):

  | File | Refs |
  |---|---|
  | `frontend/src/app/shell/profile-menu.ts` | 4 |
  | `frontend/src/app/shell/shell.spec.ts` | 6 |
  | `frontend/src/app/shell/shell.ts` | 7 |
  | `frontend/src/app/shell/tab-bar-editor.spec.ts` | 2 |
  | `frontend/src/app/ui/async.component.scss` | 1 |
  | `frontend/src/app/ui/async.spec.ts` | 1 |
  | `frontend/src/app/ui/button.spec.ts` | 1 |
  | `frontend/src/app/ui/confirm-dialog.ts` | 2 |
  | `frontend/src/app/ui/controls.spec.ts` | 3 |
  | `frontend/src/app/ui/flash.spec.ts` | 6 |
  | `frontend/src/app/ui/flash.ts` | 2 |
  | `frontend/src/app/ui/hint.spec.ts` | 3 |
  | `frontend/src/app/ui/layout.spec.ts` | 4 |
  | `frontend/src/app/ui/layout.ts` | 2 |
  | `frontend/src/app/ui/motion/count-up.spec.ts` | 4 |
  | `frontend/src/app/ui/motion/count-up.ts` | 2 |
  | `frontend/src/app/ui/motion/draw-in.spec.ts` | 4 |
  | `frontend/src/app/ui/motion/draw-in.ts` | 2 |
  | `frontend/src/app/ui/motion/motion.service.spec.ts` | 15 |
  | `frontend/src/app/ui/motion/motion.service.ts` | 20 |
  | `frontend/src/app/ui/motion-css.spec.ts` | 34 |
  | `frontend/src/app/ui/pnl-cell.spec.ts` | 2 |
  | `frontend/src/app/ui/scss-rules.spec.ts` | 1 |
  | `frontend/src/app/ui/spinner.spec.ts` | 1 |
  | `frontend/src/app/ui/tokens.spec.ts` | 13 |
  | `frontend/src/app/workspaces/dashboard/dashboard.spec.ts` | 2 |
  | `frontend/src/app/workspaces/dashboard/trade-drawer.spec.ts` | 2 |
  | `frontend/src/index.html` | 2 |
  | `frontend/src/styles/_motion.scss` | 69 |
  | `frontend/src/styles/_tokens.scss` | 14 |
  | `frontend/src/test-setup.ts` | 4 |

- **Event sources (§2.4):** every row confirmed against code; the client
  cannot tell why a row closed, so the bot patch adds `close_reason`
  (V253-2).

  | Event | Client source | Confirmed by |
  |---|---|---|
  | New alert | `status === 'PENDING'` | `TradeRow.status` |
  | Entry filled | `status === 'ACTIVE'` | `TradeRow.status` |
  | TP1 | `PARTIAL`, or `CLOSED` + `close_reason === 'win'` | `reason="tp1_partial"`, `reason == "win"` |
  | TP2 | `CLOSED` + `close_reason === 'tp1_runner_tp2'` | `_close_runner(..., "tp1_runner_tp2")` |
  | Stop hit | `CLOSED` + `close_reason` in `loss`/`scratch`/`tp1_runner_be`/`tp1_runner_trail`, not a gap | `_STOPPED_REASONS` |
  | Gap through stop | stop hit with `exit_price` beyond `stop_loss` by > 0.01; R from `risk_stop` | `risk_stop` on the row |
  | Expired / invalidated | `status === 'CANCELLED'` | `reason="expired"`, `reason="invalidated"` |
  | Near stop | open row + fresh price + stop ≤ 0.25R | `stop_loss`, `risk_stop`, `current_price` |
  | Stale | open row + market open + age ≥ `stale_price_s` | `MarketStatus` |

- **Id uniqueness:** plan rows key on `plan_id`, `str(uuid.uuid4())` in
  `swingbot/core/planning/builders.py`, unique across bot restarts; leg
  rows share it. Correction (V253-19b): a scaled-out plan expands to a CLOSED
  leg 0 plus the live remainder, so the cue rides the live leg (the last one,
  `leg_index >= leg_total - 1`), never `leg_index === 0` (Handoff 11).

### V253-19 — layout audit and release

- Frozen audit, 390/820/1023/1024/1440: graphite exit 0, navy exit 0; 0 unallowed, 0 allowed (none). The first graphite run found 35 unallowed on 8 pages; all were fixed in V253-19b (shared components first: the page-header market chip, the toolbar inline row and the control-bar scope row on the last baseline, panel-header title tap target, the confidence cell, the top bar gaps below 1440, the scorecard cells, the pipeline hit rect, the leg name on touch, the logs toolbar floor, the watchlist signal cell).
- Mid-transition audit (route cross-fade paused at 50%), graphite: exit 0; routes with no transition: 0; sideways findings: 0.
- Allow-list entries added: 0 (none).
- Screenshots `v253` against `after-p2`: compare exit 1 (expected: the skeleton, the stale chip, the route bar and the baseline fixes move pixels on every page); the review index was generated, regions were not read one by one.
- Guide: `07-trade-plan.md` § How a plan closes (marks until opened, per browser, reduce-motion); `guide_sources.py`: guide: no chapter sources touched.
- Release: ui 1.52.0 → 1.53.0, bot 2.20.3 → 2.20.4.
- Ruling (V253-19b, 3): seeding on a first run covers the whole page load; that is the pinned intended design.
- Ruling (V253-19b, 7): near stop is hidden on a stale price; that is the spec rule.

### Pre-close-out check and panel (2026-12-03)

- Branch merged `main` (f219428e). Local instance on a fresh production replica (MATCH, v239_001).
- Browser, 390/820/1440: rings, chips, halos, `N new` (390, 820) and the dock NEW dot render; row states and the pending id were shaped in the browser. The stale chip and Retry bar were seen at 820/1440 on the Trading performance panel; not triggered at 390.
- Found and fixed: the stale chip covered Retry (a1fff3c6); the floating refresh chip took header clicks (89a50b25); gallery demos missing (f0da90d2); native title on the market chip (5f209bb0); detail fixtures without `leg_total` (c16e65b6); one lint error (a1fff3c6).
- Frontend suite after the fixes: 12977 passed, 3 timeouts (5 s) in `trades.spec.ts`, which passed alone (95/95). Lint clean.
- Python (second pass): `tests/admin_perf`, `tests/admin_snapshots`, `tests/live_api` pass after declaring `/awaiting/plan_ids` as an added pointer (7c35afe2); `tests/admin`, `tests/charts`, `tests/dev` pass except 7 in `test_deploy_hold_job.py` run from PowerShell (Git Unix tools off PATH), whose file passes from Bash. Complexity gate passes.
- Layout audit on the final tree: graphite 390/820/1023/1024/1440, mid-transition at the same five, navy 390/820/1440: 0 unallowed. One earlier `vcenter` finding at 390 (`sb-runner-endings` "Giveback" header) did not repeat on a re-run; the cell measures centred. Navy 1023/1024 not re-run.
- Guide: `guide_sources.py` names `03-pipeline.md` (pipeline-diagram.ts, a transparent touch hit rect): no reader-visible change.

Panel (diff, ux-designer, senior-engineer, veteran-trader): no BLOCKING. Applied: ux 1 (89a50b25). Carried as follow-ups, not applied:

- A runner or break-even stop gapping through the working stop reads STOP, not GAP (needs the working stop on the row); a profitable runner stop-out shows the same STOP chip as a full loss.
- First-run seeding covers only the first page load; older unopened stop/TP/expired rows ring and are announced after a reload (ruling V253-19b 3; partner's call).
- `gap_target`, `stall_exit`, `tp1_runner_progress_stall` and `time_exit` closes carry no cue.
- Stop/gap/expired cues are not surfaced while the Dashboard is on the Open tab; an unseen event cue hides STALE.
- A card tap on a NEAR row does not mark the underlying event seen.
- Empty data plus a failed refresh shows no stale mark or Retry; some Dashboard, Risk and Watchlist panels bind neither `refreshing` nor `stale`; the Retry bar drops the error message; the chip time has no date.
- Loading: phone refresh chip shifts rows; the performance and table skeletons are shorter than their content.
- Accessibility: compact-row chip is outside the card's name; `N new` drops focus when it disappears; the live region may re-read earlier messages.
- Pre-existing, not v253: at 390 the Armed chip and search icon overlap in the top bar.

