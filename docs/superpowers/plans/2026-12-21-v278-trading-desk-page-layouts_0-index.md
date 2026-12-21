# v278 — Trading desk, page layouts: one page frame, a figure budget, detail pages around the chart (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** ui minor · bot none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-21-v278-trading-desk-page-layouts-design.md](../specs/2026-12-21-v278-trading-desk-page-layouts-design.md) (both releases: §1 frame and §2 recruiter path in release 1, §3 other views in release 2)
**Brief:** `.superpowers/briefs/2026-12-21-v278-trading-desk-page-layouts.md` (gathered against `d61841fd3`; its symbol verdicts EXISTS / FROM-V277-R1 / FROM-V277-R2/R3 / NEW-IN-V278 drive the start gates below)

## Goal

v277 changes how every element of bomeo-capital.com looks and gives the page back the room the top
bars and the docked Live column took, but it deliberately leaves page composition alone. After v277 every
page still stacks the way it did under v240: a header row, scope rows, a KPI strip that grew with every
feature, then panels in one column until 1440. A recruiter opening the Dashboard meets nine figures and
three "Close all" items they cannot use; Trades opens on eight status chips that mix state, outcome and
side; the trade detail hides its chart behind the third of four tabs; plan detail has a different shape
from trade detail for the same object one step earlier; Analytics has ten tabs in a row.

Once this plan ships, every routed page uses one frame under v277's bar: a 40px toolbar (tabs or view
switch on the left; as-of mark, at most one visible button and a `⋯` menu on the right), an optional
filter row (v277's filter bar), an optional figure row of at most six figures (four on a phone), then the
primary block and the secondary panels, two columns from 1024. Destructive actions move off the toolbar
into the `⋯` menu of the panel they act on, keeping their confirms; the Risk killswitch is the one
exception. Trade and plan detail share one instrument layout: identity row, the stop-to-target ladder
with every deadline, the chart always visible beside a facts column, and the Why / Journal (or Path) tabs
under it. Controls a viewer cannot use are not rendered for a viewer.

It works mostly by giving `sb-page` its toolbar row, a 12-column grid and a `wide` marker, adding three
shared pieces (`sb-overflow-menu`, the figure-row mode of `sb-stat-strip`, `sb-instrument-layout`) and
moving content between the slots that already exist; the old slot names stay, so each page task moves
only what the spec moves. The layout audit gains a `--measure primary-top` check that turns the spec's
"primary block starts within 176/248/280px" budget into a failing gate per route.

It leaves alone every token, control, table rule and motion rule (v277 owns them and wins any
conflict), the four demo blockers (spec 4), the public entry page and demo (v279), every API field and
endpoint, and personalised layouts. No figure is deleted from the app: each one that leaves a figure row
is named with its new home.

Success is measured by the narrow unit runs of each task (slot assignment, figure counts per width class,
viewer coverage, one test per old URL), a layout audit that exits 0 at 390, 768, 1023, 1024, 1280, 1440
and 1920 in both themes with the primary-top budget measured on every route, and before/after
screenshots of Dashboard, Trades, trade detail and Analytics (release 1) and Calendar and Risk
(release 2) that the partner sees before each deploy.

## Architecture

- **Start gate.** v278 runs after V277-17 **and** after v277 releases 2 and 3 merge (spec § Program
  position and start gate). Releases 2 and 3 of v277 had no plan when this plan was written (partner,
  2026-12-21: plan now). Every piece v278 consumes from them is listed in **v277 assumptions** below;
  each task that consumes one opens with a start-gate step that greps for it and stops `BLOCKED:` when it
  is missing. No v278 task builds a v277 piece.
- **Frame first, pages after.** Phase 1 (V278-1..7) builds the shared frame: the gate and baseline,
  the audit's budget check, `sb-overflow-menu`, the `sb-page` toolbar and grid, section tabs moved into
  the page, the figure-row mode of `sb-stat-strip`, and the 1280 split pane. Every page gets the toolbar
  row from that moment (the frame is shared code), so release-2 pages are never in the old frame.
- **Release 1 pages** (V278-8..26): Dashboard, Trades, the instrument layout and its ladder, trade
  detail, plan detail, Analytics, Watchlist and symbol detail, then docs and the release check.
- **Release 2 pages** (V278-27..34): Calendar, Calendar day, Risk, System, Versions, Research, Reports,
  Guide, Credit and the UI gallery, then docs and the release check. Each release merges on its own.
- **Slots, not renames.** `[page-toolbar]` is new; `[page-actions]` now draws at the toolbar's right,
  `[page-scope]` is the Filters row, `[page-kpis]` the Figures row, `[page-primary]` and
  `[page-secondary]` unchanged. A secondary child with the plain attribute `wide` spans 12 columns.
- **Viewers.** `*sbIfAdmin` hides, never disables; `sb-overflow-menu` drops `adminOnly` rows for a
  viewer (and for a missing role) and draws nothing when no row is left.

## Global Constraints

- **Frontend only.** No API field, endpoint, schema, stored preference, token, control rule, table rule or motion rule changes. Where v278 seems to change one of those, v277 wins and the task records the conflict in its report.
- **Frame (spec §1.1):** rows top to bottom: Toolbar (40px desktop), Filters (40px), Figures (72px), Primary, Secondary. An empty toolbar is not drawn; every slot is `:empty`-hidden. Order is always toolbar, filters, figures, primary, secondary; no page reorders for the phone except where the spec says so (trade/plan detail phone order, §2.3).
- **One visible button** on the toolbar, the page's most frequent action; every other page action is a `⋯` row; destructive actions are never the visible one, except the Risk killswitch. Bulk close and clear are menu rows only, never on swipe, long-press or hover paths. Confirms and hold-to-confirm (`requireHold`) stay exactly as they are.
- **`⋯` trigger:** 44px target on touch; accessible name "More actions for <owner>" (panel) or "More page actions" (page); WAI-ARIA menu button pattern (ArrowUp/ArrowDown, Home, End, Escape, focus returned to the trigger); not drawn when it has no row.
- **Figures (§1.2):** at most 6 at 1024 and wider in one row; tablet 640–1023 two rows of three; below 640 at most 4 as a 2×2 grid, chosen by a per-figure `phone` flag and a CSS class (a page lists its figures once). First figure may be the hero (`--text-hero`, 38 after V277-10); others metric size (22). A figure that links is a link on the whole tile with a 44px touch target.
- **Grid (§1.3):** from 1024 a 12-column grid, gutter `--section-gap` (12 after V277-13); primary spans 12 unless the page says otherwise; secondary two columns of 6, `wide` spans 12; from 1920 the grid grows, prose blocks do not; 640–1023 one column except figure rows and named pairs; below 640 one column. Prose blocks cap at 72ch.
- **Split pane (§1.4):** side pane from **1280** (was 1440), 480px wide; below 1280 a drawer, a bottom sheet below 640; the list floor `LIST_MIN_PX = 720` stays.
- **Phones (§1.5):** toolbar is two rows when needed, never a sideways page scroll: row 1 back link (44px icon), the visible button as an icon button with its name as accessible name, `⋯`; row 2 tabs or view switch scrolling inside their row with a fade at the cut edge. The as-of mark moves to the first line of the page `⋯` menu.
- **Budget (§1.1):** at 1440×900 the top of `[page-primary]`'s first rendered child is ≤ 176px without a figure row, ≤ 248px with one, ≤ 280px on the Dashboard (tape); at 390×844 within the first 60% of the viewport. Re-derived in V278-2 from v277's measured bar and tape heights when they differ from the assumed 48px / 32px by more than 8px.
- **Viewers (§1.6):** a control a viewer cannot use is not rendered (`*sbIfAdmin` or `@if (session.isAdmin())`); a missing `role` is a viewer; the server stays the guard. Read-only views of the same state stay (the Risk killswitch figure renders for every role).
- **URLs:** query parameters stay the source of truth (`queryParamsHandling: 'merge'`, `replaceUrl`). No `?tab=` id, `status`, `outcome` or `direction` value changes meaning; every old URL named in spec §4 gets one test.
- **States:** every moved panel keeps its loading, empty and error states and its `emptyReason` (empty tables are measured answers); pagers carry over unchanged; a file using `sb-async` never contains the literal class `skeleton` (`async-coverage.spec.ts` G1).
- **Tests:** a spec that pins an old position is rewritten to the new rule or deleted with its feature, never skipped or xfailed. Narrow run: `node frontend/scripts/ng-test.mjs "$(git rev-parse --show-toplevel)/frontend" --include <spec path relative to frontend/>` (never `cd frontend`); audit tool tests `node --test frontend/scripts/layout-audit-lib.test.mjs`; Python `python scripts/dev/testrun.py file <test>`. jsdom matches no `@media`: geometry is asserted as compiled style text through `ui/testing/component-css.ts`. No task runs the full suite (CI does).
- **Three device classes:** every task that changes a page checks it at 390, 768 and 1440 (and 1023/1024/1280 where the task names them) with `node frontend/scripts/layout-audit.mjs --only <route>` before its commit.
- **Docs:** a change to `docs/claude/ui-design.md` ships the `AGENTS.md` mirror in the same commit; a diff touching a guide chapter's `sources:` updates that chapter (`python scripts/dev/guide_sources.py <base>..HEAD`) or records `guide: no reader-visible change`.
- **Commits:** scoped commits, one subject line, no trailer; the controller commits the plan, the implementer commits each task on the plan's worktree branch.
- **Rollback:** reverting a release's merge restores the previous composition; nothing else to undo.

## Review Focus

- **An old link or bookmark** (`/trades?outcome=win`, `/trades?direction=bearish&status=open`, `/trades/7?tab=chart`, `/trades/7?tab=notes`, `/analytics?tab=cancels`, `/trades/cancels`) opens on the matching view with the filter visible as a chip or the More button labelled — tests in V278-12, V278-16, V278-19.
- **A viewer, or an identity with `role: null`,** sees no Close all, Clear, Market refresh, Add tickers, add-tag, Restart or killswitch control and no empty `⋯` trigger, yet still sees the killswitch state — tests in V278-3, V278-10, V278-12, V278-23, V278-30, V278-31.
- **A stale or prev-close price** marks the Live R figure itself on the ladder, and a pending plan with no price draws no live marker — tests in V278-15.
- **Choosing a state on Trades keeps an active Outcome or Side filter** (the old `onLaneChip` cleared all three) — test in V278-12.
- **Keyboard on the `⋯` and Analytics More menus:** Escape closes and returns focus to the trigger; arrows wrap; the More button keeps its width when it carries a tab's name — tests in V278-3, V278-19.

## Parallelisation

Waves (tasks in a wave share no file and no unmet contract). The partner's standing rule runs one implementer at a time, so the waves are an order, not a fan-out.

| Wave | Tasks | Notes |
|---|---|---|
| 1 | V278-1 | start gate and `v278-before` screenshots on untouched `main`, before any change |
| 2 | V278-2, V278-3, V278-6, V278-7 | audit tooling / `sb-overflow-menu` / figure-row strip / split host: disjoint files |
| 3 | V278-4 | needs V278-3 (`sb-overflow-menu` for the page `⋯` and its as-of line) |
| 4 | V278-5, V278-8, V278-9, V278-14 | V278-5 edits `page.ts` after V278-4; V278-8 needs V278-6; V278-9 and V278-14 are new files |
| 5 | V278-10, V278-12, V278-15, V278-19 | positions head / Trades state switch / ladder / Analytics More: disjoint files |
| 6 | V278-11, V278-13, V278-16, V278-20 | each edits the file its wave-5 neighbour edited (`dashboard.ts`, `trades.ts`, `trade-detail.ts`, `analytics.ts`) |
| 7 | V278-17, V278-21, V278-23 | V278-17 after V278-16 (`trade-detail.ts`) and V278-14/15; V278-21 needs V278-6; V278-23 needs V278-3 |
| 8 | V278-18, V278-22, V278-24 | V278-18 needs V278-14/15 and reads V278-17's facts-foot rule; V278-22 after V278-21 (`analytics` tab SCSS shared); V278-24 needs V278-14 |
| 9 | V278-25 | docs: needs every release-1 page task |
| 10 | V278-26 | release-1 check: needs every release-1 task |
| 11 | V278-27 | release-2 gate and inventory, after release 1 merges |
| 12 | V278-28, V278-30, V278-31, V278-32, V278-33 | disjoint workspaces |
| 13 | V278-29 | `calendar-day.ts` reads the month page's moved figures (Average day) from V278-28 |
| 14 | V278-34 | release-2 docs and check |

Sequential-edge reasons: `ui/page.ts` and `page.spec.ts` (V278-4 → 5), `shell/shell.html` (5 only), `ui/stat-strip.ts` (6 → consumers 8, 21, 28, 29, 30), `dashboard.ts` / `dashboard.spec.ts` (10 → 11), `trades.ts` / `trades.spec.ts` (12 → 13), `trade-detail.ts` / `trade-detail.spec.ts` (16 → 17), `ui/instrument-layout.ts` (14 → 17, 18, 24), `trades/ladder-facts.ts` (15 → 17, 18), `analytics.ts` / `analytics.spec.ts` (19 → 20), `overview.ts` (21 only), `calendar` figures (28 → 29), `ui/split-host.ts` (7 → 28, 32 consume `SPLIT_FROM_PX`), `layout-audit-lib.mjs` (2 → 26, 34), `ui-design.md` / `AGENTS.md` (25 → 34).

## v277 assumptions

The pieces below come from v277 releases 2 and 3, which were neither planned nor built when this plan
was written. A task that consumes one names it as "from v277 §x" and its first step runs the gate
command; a non-empty result where emptiness is expected (or the reverse) stops the task `BLOCKED:` with
the command's output. **Re-check this table once v277 release 3 merges**, before V278-1 runs: a renamed
piece is a one-line edit here and in the consuming task's gate step, never a silent substitution.

| ID | v277 piece (spec section) | Gate command (expected result) | Consumed by |
|---|---|---|---|
| A1 | `sb-page` draws no `<h1>` and no description; page titles go to `RouteTitleService` only (§3.1) | `git grep -n "<h1" frontend/src/app/ui/page.ts` (empty) | V278-4, V278-5 |
| A2 | The bar's `<h1>` is the route heading; `focusWorkspaceHeading` and `sb-as-of-mark` focus it (§3.1) | `git grep -n "workspace h1" frontend/src/app/shell/route-focus.ts` (empty) | V278-4 |
| A3 | Live strip, docked Live column, edge tab and fold strip deleted (§3.2) | `git grep -n "live-column" frontend/src/app/shell/shell.html` (empty) | V278-2, V278-7 |
| A4 | Killswitch engaged/unknown is the rank-1 status and a banner for every role and width (§3.2) | `git grep -n "Killswitch unknown" frontend/src/app/shell` (non-empty) | V278-30 |
| A5 | Bar 48px from 1024 (56 below); `sb-tape` on the Dashboard only, under the bar, from 640 (§3.1) | measured by V278-2's `--measure chrome` at 1440×900 | V278-2, V278-26 |
| A6 | `sb-filter-bar` is one row of the caller's primary filters, then "More filters (n)" (popover ≥1024, sheet below) and a removable active-chip line (§2.3) | `git grep -n "More filters" frontend/src/app/ui/filter-bar.ts` (non-empty) | V278-13, V278-20, V278-23, V278-28 |
| A7 | `sb-date-range` takes a presets input (Today, This week, This month, All), off by default (§2.2) | `git grep -n "presets" frontend/src/app/ui/date-range.ts` (non-empty) | V278-13 |
| A8 | `sb-filter-chips` and the `chip` / `segment` button variants are deleted; `sb-segmented` is the one segmented control (§2.1, §2.3) | `git grep -n "sb-filter-chips" frontend/src/app` (empty) | V278-12, V278-23 |
| A9 | `sb-price-ladder` exists, drawn from `position-progress.ts`: stop left, target right, "Stop moved" after TP1, "Past stop/target", trailing runner, hollow prev-close marker (§2.4) | `git grep -n "selector: 'sb-price-ladder'" frontend/src/app/ui` (non-empty) | V278-15 |
| A10 | `stalePrice` is exported from `ui/attention/attention.ts` (§2.4) | `git grep -n "export function stalePrice" frontend/src/app/ui/attention/attention.ts` (non-empty) | V278-15 |
| A11 | Tables are one line per row from 640, print stop and target from 1024 and in the phone card, and show price age (§2.4) | `git grep -n "sb-price-ladder" frontend/src/app/workspaces/dashboard` (non-empty) | V278-10, V278-11 |
| A12 | One chart toolbar (`sb-chart-toolbar`) at every chart call site, including `plan-chart.ts` and `ticker-detail.ts` (§3.3) | `git grep -ln "sb-chart-toolbar" frontend/src/app/workspaces/trades/why/plan-chart.ts frontend/src/app/workspaces/watchlist/ticker-detail.ts` (both files) | V278-17, V278-18, V278-24 |
| A13 | Equity range with fewer than 12 candles draws as a line (§3.3) | `git grep -n "12" frontend/src/app/workspaces/dashboard/panels/equity-candles.model.ts` names the line rule (read it) | V278-8 |
| A14 | Page and tab slides removed (`sbTabSlide` gone) (§2.6) | `git grep -n "sbTabSlide" frontend/src/app/ui` (empty) | V278-16, V278-19, V278-23 |
| A15 | A popover primitive exists for More filters and the date range (§2.2, §2.3), stays inside the viewport and above drawers, closes on route change | `git grep -ln "popover" frontend/src/app/ui/*.ts` (names the primitive; read its selector) | V278-23 |
| A16 | Row density lives in the profile menu at every width (§3.2 profile menu; already true today: `DENSITY_OPTIONS` in `shell/profile-menu.ts`) | `git grep -n "DENSITY_OPTIONS" frontend/src/app/shell/profile-menu.ts` (non-empty) | V278-13 |
| A17 | Audit and screenshot tooling take `--theme desk\|navy` (V277-7, release 1) | `git grep -n "'desk'" frontend/scripts/layout-audit-lib.mjs` (non-empty) | V278-1, V278-2, V278-26, V278-34 |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-21-v278-trading-desk-page-layouts_1-gate-frame.md` | V278-1..V278-4 | start gate and baseline, audit budget check, `sb-overflow-menu`, `sb-page` toolbar and grid |
| 2 | `2026-12-21-v278-trading-desk-page-layouts_2-shared.md` | V278-5..V278-7 | section tabs in the page toolbar, figure-row strip, split pane from 1280 |
| 3 | `2026-12-21-v278-trading-desk-page-layouts_3-dashboard.md` | V278-8..V278-11 | Dashboard figures and presets, Today panel, positions head and menu, page composition |
| 4 | `2026-12-21-v278-trading-desk-page-layouts_4-trades.md` | V278-12..V278-14 | Trades state switch and menu, filter bar and summary, the instrument layout |
| 5 | `2026-12-21-v278-trading-desk-page-layouts_5-detail.md` | V278-15..V278-18 | ladder facts and row, trade detail tabs and actions, trade detail layout, plan detail |
| 6 | `2026-12-21-v278-trading-desk-page-layouts_6-analytics.md` | V278-19..V278-22 | Analytics More menu, filters, Overview composition, other tabs |
| 7 | `2026-12-21-v278-trading-desk-page-layouts_7-watchlist-release1.md` | V278-23..V278-26 | Watchlist, symbol detail, release-1 docs, release-1 check |
| 8 | `2026-12-21-v278-trading-desk-page-layouts_8-calendar-risk.md` | V278-27..V278-30 | release-2 gate, Calendar, Calendar day, Risk |
| 9 | `2026-12-21-v278-trading-desk-page-layouts_9-other-views.md` | V278-31..V278-34 | System, Versions and Research, Reports/Guide/Credit/Gallery, release-2 docs and check |

## Handoff

- 2026-12-21, partner: plan v278 now, before v277 releases 2 and 3 are planned or built. Dependencies are marked in the brief as EXISTS / FROM-V277-R1 / FROM-V277-R2/R3 / NEW-IN-V278; every FROM-V277-R2/R3 piece is a row of **v277 assumptions** with a gate command, consumed only behind a start-gate step; v278 never plans v277's pieces. v278's tasks run after V277-17 and after v277 R3 merges. Re-check the assumptions table when v277 R3 merges.
- 2026-12-21, plan writer (index; author's calls, **check in review**):
  1. **Dashboard presets -- partner decided 2026-12-21: the spec's four plus Range.** The toolbar shows Today · Week · Month · All plus the Range chip (segmented from 640, the native select below); 3M, 6M, YTD and 1Y go, reachable through Range. Default stays Today (the old 1D). The code's `SCOPE_PRESETS` (v181: 1D · 5D · 1M · 3M · 6M · YTD · 1Y · All) shrinks to the four; a stored or URL preset no longer offered reads as the nearest kept one or All, never an error. Supersedes the index writer's call to keep the eight.
  2. **Trades "All".** Today "All" is the chips component's built-in leading chip; v277 R2 deletes that component (A8). The view switch is an `sb-segmented` with four explicit options, All first; All writes `status: null` and touches nothing else.
  3. **Outcome strip foot line.** `PAPER_FILLS_LINE` and `COST_CAPTION` lose their home with the tile strip. `PAPER_FILLS_LINE` becomes the last line of the facts column (`p.facts-foot`, both trade and plan detail); `COST_CAPTION` sits under the P&L figure of the closed ladder row and the Outcome card, where it already applies.
  4. **Trades row count.** The spec's summary says "214 trades" from `Collection.total`; that total counts rows, not plans (`ROW_COUNT_NOTE`, v194 B3). The summary line keeps the caveat reachable as the hint beside the count, and replaces the `p.count` under the table so the count appears once.
  5. **Plan detail tabs.** Plan detail has no tabs today; the spec's Why / Path tabs are new: `?tab=path`, Why the default and omitted from the URL, an unknown id lands on Why.
  6. **Symbol detail facts.** No API field carries "open plans" or "last alert". The facts column counts PENDING rows among the symbol's trades already loaded (`open plans`) and shows the newest `created_at` among them as "Last plan" (an alert always creates a plan). No new field.
  7. **Section tabs bridge.** Section tabs are shell-rendered today (`shell.html:190`). `sb-page` renders `sb-section-tabs` itself, first in the toolbar's left side, from `navEntryFor(router.url)`; the shell stops rendering it. A page with its own view switch inside a sectioned entry shows both in the one toolbar row (section tabs first); on a phone both move to row 2 as one scrolling strip.
  8. **Phone as-of.** `sb-overflow-menu` with `asOf` set prints the as-of mark as its first line below 640 and is drawn on a phone even with no action row; the page-level menu sets it, panel menus never do.
  9. **Book heat cap source.** The Dashboard's Open risk card reads `store.heatEnforcedPct()` against `store.riskCapPct()`, whose comment calls it the "dollar-risk cap". V278-8 confirms from `stores/dashboard.store.ts` and the API model that `riskCapPct` is the portfolio heat cap (`PORTFOLIO_HEAT_CAP_PCT`); if it is the per-trade cap, the task stops `BLOCKED:` (no API field may be added).
  10. **Equity chart in the hero.** The figure row's hero is `sb-portfolio-value` in a new `compact` mode: figure and day change, then `sb-equity-candles` in its `compact` mode (72px tall, timeframe switch kept, hidden below 640). Pan and zoom still drive the Range chip.
  11. **Analytics Overview figures.** The figure row is the first six `kpiTiles()` in their existing (v195 §5.2) order; the rest go to the "All figures" table panel at the end of the tab.
  12. **Budget re-derivation.** V278-2 measures the bar and tape at 1440×900; if either differs from 48px / 32px by more than 8px, every budget moves by the difference (bar for all three, tape for the Dashboard), recorded in `PRIMARY_TOP_BUDGET` with a comment and in the task report.
  13. **Chart metric chips.** The brief found no metric chip on the chart today (the excursion `sb-metric-chips` live in the Journal tab and stay there). V278-17 greps for chips rendered beside `sb-plan-chart`; if there are none, nothing moves and the report says so.
  14. **Watchlist popover** reuses v277 R2's popover (A15); v278 adds no popover primitive.
  15. **v272 security screens** take the frame in V278-31 only if `git grep -n "security" frontend/src/app/workspaces/system` finds them; otherwise nothing to do.

- 2026-12-21, controller (parts 1 and 2 accepted):
  - **One phone strip, one fade.** Below 640, V278-4's `.toolbar-left` is row 2, unwrapped, scrolls sideways and carries the only edge fade (`black`/`transparent` keywords, `--space-24`). V278-5 was edited to add no scroll, `fadeEdges` or mask of its own; `sb-section-tabs` `:host` is `flex: 0 0 auto`, so tabs and a page's view switch scroll together.
  - **V278-2 adds `--only <route path>`** to the audit (every later `--only` uses it), `PRUNE_WIDTHS = [390, 768, 1440]`, and the budget from measured chrome, judged at 1440 and on phones as 60% of 844.
  - **V278-1 adds five detail routes** to the screenshot plan (`trades/<id>`, `plans/<id>`, `calendar/<date>`, `watchlist/<symbol>`, `credit`), not only the two the ledger named.
  - **V278-4 also edits the dashboard, risk, system and gallery specs** (selector `sb-page header.bar .actions` only).
  - OPEN, check in review: the `sb-overflow-menu` trigger hides when it has no row (on a phone it shows only with `asOf` and a served mark); an empty toolbar can show for ~40px while a page is served from memory; **the phone back link (§1.5, row 1) has no slot in V278-4: V278-16/18 decide where it goes.**
  - OPEN (V278-7): `SPLIT_PANE_PX` names the 480px the existing 60/40 rule already gives at a 1200px host; at a 1280 viewport the host may be under 1200, so the drawer may still win there. V278-7 step 8 reports which routes split at 1280.
- 2026-12-21, controller (part 4 accepted; check in review): Trades keeps its Compact/Full column toggle at the row's end (a saved per-table column set, not row density); Export CSV and the column picker keep text buttons (no icons exist); "Clear all" no longer resets `status` and the filter count leaves it out (the state is the view switch now); V278-12b keeps the market chip, attention count and price read-outs in `[page-actions]` beside the `⋯`, moves "Reset anyway…" to the top of `[page-scope]`, and shows clear results as toasts; V278-13's gate records v277 R2's `sb-filter-bar` API, its tests keep R2's selectors in five constants.
- 2026-12-21, controller (part 3 accepted; check in review): presets keep their codes `1D`/`5D`/`1M`/`All` under the labels Today/Week/Month/All, so Week is the last 5 weekdays and Month the last calendar month; retired codes map `3M`→Month, `6M`/`YTD`/`1Y`→All, any other unknown value → Today (the preset is not saved or in the URL today; only the prefs reader sees this). Re-clicking the selected preset may no longer move the chart back (the chart's Latest button does). Handoff 9 settled: `risk_cap_pct` is `PORTFOLIO_HEAT_CAP_PCT`, the heat cap. The Today panel draws no `sb-panel` of its own; each view keeps its heading and states. V278-11 also edits `dashboard-figures.ts` to drop `PERF_BASIS.payoffRatio`.
- 2026-12-21, controller (part 6 accepted; check in review): Overview's "All figures" lists all six existing tiles with money value and N (where phone readers find Profit factor and Sharpe); phone figures are ExpR, Win rate, Total R, Max drawdown, no hero. Analytics tabs go one column from 640 to 1023 (the spec names no tablet pairs). More is a native `popover="manual"` placed with `hint.ts::clampPopover`, so the phone strip's mask cannot clip it. Tuning keeps Units as a primary filter. No tab changes its panel order; Edge still opens on Rolling win rate, not Rolling ExpR -- partner to decide whether v195's "ExpR leads" swaps them.

## Task ledger

Paths: `UI` = `frontend/src/app/ui`, `SH` = `frontend/src/app/shell`, `WS` = `frontend/src/app/workspaces`, `ST` = `frontend/src/app/stores`, `LA` = `frontend/scripts/layout-audit-lib.mjs`, `LAT` = `frontend/scripts/layout-audit-lib.test.mjs`, `SSD` = `scripts/dev/ui_screenshot_diff.py`, `GS` = `frontend/src/styles.scss`.

| ID | Title | Part | Model | Files (C = create, M = modify, D = delete) | Creates (consumed later) |
|---|---|---|---|---|---|
| V278-1 | Start gate, spec inventory and `v278-before` screenshots | 1 | sonnet | M `scripts/dev/ui_screenshot_plan.json` (adds the missing `plans/:plan` and `calendar/:date` routes, so before and after cover every route), M `tests/dev/test_ui_screenshot_diff.py` if it pins the route list; output `logs/v252-shots/v278-before/` (git-ignored); inventory in the task report and `.superpowers/sdd/progress.md` | screenshot label `v278-before` (themes `desk`, `navy`); the list of specs pinning old positions for release 1 (consumed by V278-4..24) |
| V278-2 | Audit: widths, `--measure primary-top` and `chrome`, the budget | 1 | sonnet | M `LA`, M `frontend/scripts/layout-audit.mjs`, M `LAT` | `FULL_WIDTHS = [390, 768, 1023, 1024, 1280, 1440, 1920]`; `MEASURES = ['primary-top', 'chrome']`; `PRIMARY_TOP_SELECTOR = 'sb-page > .primary > :first-child'`; `PRIMARY_TOP_BUDGET = { plain: 176, figures: 248, dashboard: 280 }` (re-derived); `PHONE_PRIMARY_TOP_FRACTION = 0.6`; `deriveBudget({ bar, tape }) -> { plain, figures, dashboard }`; `primaryTopProblem({ route, width, height, top, hasFigures }) -> string \| null`; CLI `--measure primary-top,chrome` |
| V278-3 | `sb-overflow-menu`: the `⋯` menu button | 1 | sonnet | C `UI/overflow-menu.ts`, C `UI/overflow-menu.component.scss`, C `UI/overflow-menu.spec.ts` | `export interface OverflowItem { id: string; label: string; destructive?: boolean; adminOnly?: boolean; disabled?: boolean }`; `export function visibleItems(items: readonly OverflowItem[], isAdmin: boolean): OverflowItem[]` (admin filter, destructive last, order kept otherwise); `OverflowMenu` (`sb-overflow-menu`): `owner = input<string \| null>(null)`, `items = input.required<readonly OverflowItem[]>()`, `asOf = input(false)`, `picked = output<string>()` |
| V278-4 | `sb-page` frame: toolbar row, `[page-toolbar]`, 12-column grid, `wide`, aside layout | 1 | sonnet | M `UI/page.ts` (doc comment, template, `secondaryFromTablet` D, `layout` input), M `UI/page.component.scss`, M `UI/page.spec.ts`, M `GS` (`.sb-grid-12`, `.sb-span-*`, `.sb-prose`), M `WS/dashboard/dashboard.ts` (drop `[secondaryFromTablet]` only) | page children classes `['toolbar', 'scope', 'kpis', 'primary', 'secondary']`; `.toolbar > .toolbar-left` (`[page-toolbar]`) and `.toolbar > .toolbar-right` (`sb-as-of-mark`, then `.actions` = `[page-actions]`); `export type PageLayout = 'stack' \| 'aside'`; `Page.layout = input<PageLayout>('stack')` (aside: from 1440 primary spans 8, secondary is one 4-column stack beside it); secondary child attribute `wide`; global classes `.sb-grid-12`, `.sb-span-4`, `.sb-span-6`, `.sb-span-8`, `.sb-span-12` (from 1024), `.sb-prose` (max-width 72ch) |
| V278-5 | Section tabs render in the page toolbar | 2 | sonnet | M `UI/page.ts`, M `UI/page.spec.ts`, M `SH/shell.html`, M `SH/section-tabs.ts` (doc, phone fade), M `SH/section-tabs.spec.ts`, M `SH/shell.spec.ts` | `sb-page` renders `sb-section-tabs` first in `.toolbar-left` from `navEntryFor(url)`; the shell renders none |
| V278-6 | Figure-row mode of `sb-stat-strip`; `phone` and `hero` figure flags | 2 | sonnet | M `UI/stat-strip.ts`, M `UI/stat-strip.component.scss`, M `UI/stat-strip.spec.ts`, M `UI/stat-tile.ts`, M `UI/metric-card.ts` (+ their SCSS and specs), C `UI/testing/figure-row.ts` | `StatStrip.figures = input(false)` (host class `figure-row`); `export const FIGURE_ROW_MAX = 6`, `FIGURE_ROW_PHONE_MAX = 4`; `StatTile.phone = input(true)`, `MetricCard.phone = input(true)` (host class `no-phone` when false); `StatTile.hero = input(false)`, `MetricCard.hero = input(false)`; `figure-row.ts`: `export function figureCounts(root: ParentNode): { desktop: number; phone: number }` |
| V278-7 | Split pane from 1280 at 480px | 2 | sonnet | M `UI/split-host.ts`, M `UI/split-host.spec.ts`, M `UI/breakpoints.ts` | `export const SPLIT_FROM_PX = 1280`; `export const SPLIT_PANE_PX = 480`; `splitMode(viewportWidth: number, hostWidth: number, listPct: number): SplitMode`; `ViewportService.widthPx: Signal<number>`; `liveFoldGain`, `FOLDED_LIVE_PX`, `LIVE_COLUMN_SELECTOR` deleted if v277 R3 left them |
| V278-8 | Dashboard scope presets: Today · Week · Month · All + Range (partner decision) | 3 | sonnet | C `WS/dashboard/panels/scope-presets.ts` (+ `.spec.ts`), M `UI/equity-chart-prefs.ts` (+ spec), M `WS/dashboard/panels/equity-range.model.ts` (+ spec), M `ST/dashboard.store.spec.ts`, M `WS/dashboard/dashboard.spec.ts`, M `WS/dashboard/panels/trading-performance.ts` (+ spec) | `sb-scope-presets` (`selection = input.required<ScopeSelection>()`, `presetChange = output<ScopePreset>()`); `SCOPE_PRESETS` = `1D`/`5D`/`1M`/`All` labelled Today/Week/Month/All; retired `3M`→`1M`, `6M`/`YTD`/`1Y`→`All` |
| V278-8b | Dashboard figure row: hero, Book heat, Realised, Expectancy, Win rate | 3 | sonnet | C `WS/dashboard/panels/dashboard-figures.ts` (+ `.component.scss`, `.spec.ts`), M `WS/dashboard/panels/portfolio-value.ts`, M `WS/dashboard/panels/equity-candles.ts` (+ SCSS, specs), M `WS/dashboard/panels/trading-performance.ts` (re-exports only) | `sb-dashboard-figures`; `export const BOOK_HEAT_LABEL = 'Book heat'`; `bookHeatLine`; `todayLine`; `TODAY_UNAVAILABLE`; `PortfolioValue.compact = input(false)`; `EquityCandles.compact = input(false)` |
| V278-9 | Dashboard "Today" panel with its view switch | 3 | sonnet | C `WS/dashboard/panels/today-panel.ts` (+ `.component.scss`, `.spec.ts`) | `export type TodayView = 'activity' \| 'flips' \| 'held'`; `sb-today-panel` (`intraday = input(false)`; content slots `[today-activity]`, `[today-flips]`, `[today-held]`; resets to `activity` when `intraday` turns false) |
| V278-10 | Open positions head: counts, Avg confidence, close-all in its `⋯` | 3 | sonnet | M `WS/dashboard/dashboard.ts`, M `WS/dashboard/dashboard.component.scss`, M `WS/dashboard/dashboard.spec.ts`, C `WS/dashboard/positions-head.ts` (+ `.spec.ts`) | `export function positionsCountText(open: number, resting: number): string` ("N open · M resting"); `export const CLOSE_ALL_ITEMS: readonly OverflowItem[]` (ids `close-open`, `close-partial`, `close-open-partial`, `adminOnly`, `destructive`); hand-rolled close-all menu and its document listeners deleted |
| V278-11 | Dashboard composition: toolbar, figures, 8+4, Today, phone | 3 | sonnet | M `WS/dashboard/dashboard.ts`, M `WS/dashboard/dashboard.component.scss`, M `WS/dashboard/dashboard.spec.ts`, D `WS/dashboard/panels/trading-performance.ts` (+ `.component.scss`, `.spec.ts`), M `WS/dashboard/panels/panel-help.ts` + `panel-help.spec.ts` | — |
| V278-12 | Trades state switch and Outcome/Side filters split | 4 | sonnet | M `WS/trades/trades.ts`, M `WS/trades/trades.component.scss`, M `WS/trades/trades.spec.ts` | `export const TRADE_STATES: readonly SegmentOption[]` (All `''`, Open `open`, Pending `PENDING`, Closed `CLOSED`); `onState(value: string \| null)`, `onOutcome(value: string \| null)`, `onSide(value: string \| null)` (each writes only its own parameter); `laneChips`, `laneSelected`, `onLaneChip` deleted |
| V278-12b | Trades page `⋯`, clear results as toasts, kill-switch refusal moved under the toolbar | 4 | sonnet | M `WS/trades/trades.ts`, M `WS/trades/trades.component.scss`, M `WS/trades/trades.spec.ts` | `export const TRADES_PAGE_MENU: readonly OverflowItem[]` (`refresh`, `clear-open`, `clear-history`); `onPageMenu` |
| V278-13 | Trades filter bar and summary line | 4 | sonnet | M `WS/trades/trades.ts` (`TRADES_CONTROLS`, template), M `WS/trades/trades.spec.ts`, C `WS/trades/analytics-link.ts` (+ `.spec.ts`) | `export function analyticsLinkFor(params: { strategy?: string \| null; horizon?: string \| null; direction?: string \| null }): { path: '/analytics'; queryParams: Record<string, string> }`; `export function summaryText(total: number): string` |
| V278-14 | `sb-instrument-layout`: identity, ladder, chart 8 + facts 4, tabs | 4 | sonnet | C `UI/instrument-layout.ts`, C `UI/instrument-layout.component.scss`, C `UI/instrument-layout.spec.ts` | `sb-instrument-layout` slots `[instrument-identity]`, `[instrument-ladder]`, `[instrument-lead]`, `[instrument-chart]`, `[instrument-facts]`, `[instrument-tabs]`; CSS var `--instrument-chart-h` (`clamp(320px, 52vh, 640px)`, 300px below 640); `InstrumentLayout.phone: Signal<boolean>` |
| V278-15 | Ladder facts and the ladder row | 5 | sonnet | C `WS/trades/ladder-facts.ts` (+ `.spec.ts`), C `WS/trades/instrument-ladder.ts` (+ `.component.scss`, `.spec.ts`) | `export interface LadderFacts` (fields in its task); `export function ladderFacts(ctx: StripContext, price: number \| null, stale: boolean): LadderFacts`; `sb-instrument-ladder` (`facts = input.required<LadderFacts>()`) |
| V278-16 | Trade detail tabs (Why default, Journal), old ids, toolbar actions | 5 | sonnet | M `WS/trades/trade-detail.ts`, M `WS/trades/trade-detail.spec.ts`, M `WS/trades/trade-detail.memory.spec.ts`, M `WS/trades/trade-actions.ts` (+ spec) | `LEGACY_TABS` = `{ plan: null, live: null, notes: 'journal', strategy: 'why', overview: null, chart: null }`; `export function visibleAction(status: string): TradeAction \| null` (first non-destructive of `availableActions(status)`); `export function menuActions(status: string): OverflowItem[]` (rest, Delete last) |
| V278-17 | Trade detail on the instrument layout | 5 | sonnet | M `WS/trades/trade-detail.ts`, M `WS/trades/trade-detail.component.scss`, M `WS/trades/trade-detail.spec.ts`, M `WS/trades/outcome-tiles.ts` (+ spec), D `WS/trades/outcome-strip.ts` (if no other reader) | `p.facts-foot` rule (`PAPER_FILLS_LINE`) reused by V278-18 |
| V278-18 | Plan detail on the instrument layout, Why/Path tabs | 5 | sonnet | M `WS/plans/plan-detail.ts`, M `WS/plans/plan-detail.component.scss`, M `WS/plans/plan-detail.spec.ts`, M `WS/plans/plan-detail.memory.spec.ts` | `PLAN_TABS` (`why`, `path`) |
| V278-19 | `sb-tab-bar` More slot: a menu button as the last tab | 6 | sonnet | M `UI/layout.ts` (`TabBar.more`), M `UI/layout.tab-bar.component.scss`, M `UI/layout.spec.ts` | `TabBar.more = input<readonly Tab[]>([])`; `export const MORE_TAB_LABEL = 'More'`; DOM: `button.tab.more[role=tab][aria-haspopup=menu]` (`.shown` label, `.sizer` spans), `div.more-menu[role=menu][popover=manual]`, `button.more-item[role=menuitemradio][data-id][aria-checked]`; every tab carries `data-id` |
| V278-19b | Analytics view switch in the page toolbar: five tabs and More | 6 | sonnet | M `WS/analytics/analytics.ts`, M `WS/analytics/analytics.component.scss`, M `WS/analytics/analytics.spec.ts` | `ANALYTICS_PRIMARY_TABS = ['overview','edge','attribution','execution','benchmark']`; `primaryAnalyticsTabs(): readonly Tab[]`; `moreAnalyticsTabs(isAdmin: boolean): readonly Tab[]`; `ANALYTICS_TAB_LIST` reordered to the spec order |
| V278-20 | Analytics filters on the filter bar | 6 | sonnet | M `WS/analytics/scope-bar.ts` (+ `.component.scss`, `scope-bar.spec.ts`), M `WS/analytics/analytics.ts` | — |
| V278-21 | Analytics Overview: figures, All figures, grid | 6 | sonnet | M `WS/analytics/tabs/overview.ts`, M `WS/analytics/tabs/overview.component.scss`, M `WS/analytics/tabs/overview.spec.ts` | — |
| V278-22 | Other Analytics tabs: first panel and grid | 6 | sonnet | M the tab files under `WS/analytics/tabs/` named in its Context refs row (+ their SCSS and specs) | — |
| V278-23 | Watchlist: view switch, Add tickers popover, filters, `⋯` | 7 | sonnet | M `WS/watchlist/watchlist.ts`, M `WS/watchlist/watchlist.component.scss`, M `WS/watchlist/watchlist.spec.ts`, C `WS/watchlist/add-tickers-form.ts` (+ `.spec.ts`) | `sb-add-tickers-form` (the existing form, its loading and error states) |
| V278-24 | Symbol detail on the instrument layout | 7 | sonnet | M `WS/watchlist/ticker-detail.ts` (+ `.component.scss`, `.spec.ts`) | — |
| V278-25 | Release-1 docs: ui-design frame, budget, one-button rule; AGENTS.md; guide chapters | 7 | haiku | M `docs/claude/ui-design.md`, M `AGENTS.md`, M guide chapters named by `guide_sources.py`, M `WS/workspace-consistency.spec.ts` | — |
| V278-26 | Release-1 check: audit with budget, after screenshots, partner review | 7 | sonnet | M `frontend/scripts/layout-audit.allow.json` only if a reasoned entry is needed; results in the task report | — |
| V278-27 | Release-2 gate, inventory and `v278-r2-before` screenshots | 8 | sonnet | none in the repo; report | release-2 inventory of specs pinning old positions |
| V278-28 | Calendar month: toolbar, figures, grid with day pane, weekday pair | 8 | sonnet | M `WS/calendar/calendar.ts` (+ `.component.scss`, `calendar.spec.ts`) | — |
| V278-29 | Calendar day: stepper, figures, pairs | 8 | sonnet | M `WS/calendar/day/calendar-day.ts` (+ `.component.scss`, `calendar-day.spec.ts`) | — |
| V278-30 | Risk: killswitch figure and button, heat and orders pair | 8 | sonnet | M `WS/risk/risk.ts` (+ `.component.scss`, `risk.spec.ts`) | — |
| V278-31 | System: section tabs, Restart, `⋯` | 9 | sonnet | M `WS/system/system.ts` (+ `.component.scss`, `system.spec.ts`) | — |
| V278-32 | Versions and Research | 9 | sonnet | M `WS/versions/versions.ts` (+ spec), M `WS/research/research.ts` (+ spec) | — |
| V278-33 | Reports, Guide, Credit and UI gallery | 9 | sonnet | M `WS/reports/reports.ts`, M `WS/guide/guide.ts`, M `WS/credit/credit.ts`, M `WS/gallery/gallery.ts` (+ their specs) | — |
| V278-34 | Release-2 docs and check | 9 | sonnet | M guide chapters named by `guide_sources.py`, M `docs/claude/ui-design.md` and `AGENTS.md` only if a rule changed; results in the task report | — |

## Context refs

```text
V278-1 | part: 1 | code: scripts/dev/ui_screenshot_diff.py, scripts/dev/ui_screenshot_plan.json, tests/dev/test_ui_screenshot_diff.py, frontend/src/app/ui/page.spec.ts, frontend/src/app/workspaces/workspace-consistency.spec.ts | spec: Program position and start gate; 4. Testing and acceptance | needs: -
V278-2 | part: 1 | code: frontend/scripts/layout-audit-lib.mjs, frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit-lib.test.mjs | spec: 1.1 Anatomy; 4. Testing and acceptance | needs: V278-1
V278-3 | part: 1 | code: +frontend/src/app/ui/overflow-menu.ts, +frontend/src/app/ui/overflow-menu.component.scss, +frontend/src/app/ui/overflow-menu.spec.ts, frontend/src/app/auth/if-admin.directive.ts, frontend/src/app/stores/session.store.ts, frontend/src/app/shell/profile-menu.ts, frontend/src/app/ui/as-of-mark.ts, frontend/src/app/ui/breakpoints.ts | spec: 1.1 Anatomy; 1.5 Phones; 1.6 Viewers | needs: -
V278-4 | part: 1 | code: frontend/src/app/ui/page.ts, frontend/src/app/ui/page.component.scss, frontend/src/app/ui/page.spec.ts, frontend/src/styles.scss, frontend/src/app/ui/testing/component-css.ts, frontend/src/app/workspaces/dashboard/dashboard.ts, frontend/src/app/ui/as-of-mark.ts | spec: 1.1 Anatomy; 1.3 Widths and grid; 1.5 Phones | needs: V278-3
V278-5 | part: 2 | code: frontend/src/app/ui/page.ts, frontend/src/app/ui/page.spec.ts, frontend/src/app/shell/shell.html, frontend/src/app/shell/section-tabs.ts, frontend/src/app/shell/section-tabs.spec.ts, frontend/src/app/shell/nav.ts::navEntryFor, frontend/src/app/shell/shell.spec.ts | spec: 1.1 Anatomy; 1.5 Phones | needs: V278-4
V278-6 | part: 2 | code: frontend/src/app/ui/stat-strip.ts, frontend/src/app/ui/stat-strip.component.scss, frontend/src/app/ui/stat-strip.spec.ts, frontend/src/app/ui/stat-tile.ts, frontend/src/app/ui/metric-card.ts, +frontend/src/app/ui/testing/figure-row.ts, frontend/src/styles.scss | spec: 1.2 The figure row | needs: -
V278-7 | part: 2 | code: frontend/src/app/ui/split-host.ts::splitMode, frontend/src/app/ui/split-host.ts::liveFoldGain, frontend/src/app/ui/split-host.ts, frontend/src/app/ui/split-host.spec.ts, frontend/src/app/ui/breakpoints.ts::ViewportService | spec: 1.4 Detail and split panes | needs: -
V278-8 | part: 3 | code: +frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts, +frontend/src/app/workspaces/dashboard/panels/scope-presets.ts, frontend/src/app/workspaces/dashboard/panels/trading-performance.ts, frontend/src/app/workspaces/dashboard/panels/portfolio-value.ts, frontend/src/app/workspaces/dashboard/panels/equity-candles.ts, frontend/src/app/workspaces/dashboard/panels/equity-range.model.ts, frontend/src/app/workspaces/dashboard/dashboard.ts::openRiskText, frontend/src/app/workspaces/dashboard/dashboard.ts::riskCapText, frontend/src/app/stores/dashboard.store.ts | spec: 1.2 The figure row; 2.1 Dashboard | needs: V278-6
V278-8b | part: 3 | code: +frontend/src/app/workspaces/dashboard/panels/dashboard-figures.ts, frontend/src/app/workspaces/dashboard/panels/portfolio-value.ts, frontend/src/app/workspaces/dashboard/panels/equity-candles.ts, frontend/src/app/workspaces/dashboard/panels/trading-performance.ts | spec: 1.2 The figure row; 2.1 Dashboard | needs: V278-6, V278-8
V278-9 | part: 3 | code: +frontend/src/app/workspaces/dashboard/panels/today-panel.ts, frontend/src/app/workspaces/dashboard/panels/recent-activity.ts, frontend/src/app/workspaces/dashboard/panels/intraday-flips.ts, frontend/src/app/workspaces/dashboard/panels/held-back.ts, frontend/src/app/ui/segmented.ts | spec: 2.1 Dashboard | needs: -
V278-10 | part: 3 | code: frontend/src/app/workspaces/dashboard/dashboard.ts::requestCloseAll, frontend/src/app/workspaces/dashboard/dashboard.ts::toggleCloseAllMenu, frontend/src/app/workspaces/dashboard/dashboard.ts::lifecycleCounts, frontend/src/app/workspaces/dashboard/dashboard.ts::positionsScope, frontend/src/app/workspaces/dashboard/dashboard.spec.ts, +frontend/src/app/workspaces/dashboard/positions-head.ts | spec: 1.1 Anatomy; 1.6 Viewers; 2.1 Dashboard | needs: V278-3
V278-11 | part: 3 | code: frontend/src/app/workspaces/dashboard/dashboard.ts, frontend/src/app/workspaces/dashboard/dashboard.spec.ts, frontend/src/app/workspaces/dashboard/panels/trading-performance.spec.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.ts, frontend/src/app/workspaces/dashboard/panels/panel-help.spec.ts | spec: 2.1 Dashboard; 1.5 Phones; 4. Testing and acceptance | needs: V278-4, V278-8, V278-8b, V278-9, V278-10
V278-12 | part: 4 | code: frontend/src/app/workspaces/trades/trades.ts::onLaneChip, frontend/src/app/workspaces/trades/trades.ts::laneChips, frontend/src/app/workspaces/trades/trades.ts::laneSelected, frontend/src/app/workspaces/trades/trades.spec.ts, frontend/src/app/ui/segmented.ts | spec: 2.2 Trades; 1.1 Anatomy; 1.6 Viewers | needs: V278-3, V278-4
V278-12b | part: 4 | code: frontend/src/app/workspaces/trades/trades.ts, frontend/src/app/workspaces/trades/trades.spec.ts | spec: 2.2 Trades; 1.6 Viewers | needs: V278-3, V278-12
V278-13 | part: 4 | code: frontend/src/app/workspaces/trades/trades.ts::TRADES_CONTROLS, frontend/src/app/workspaces/trades/trades.ts::countText, frontend/src/app/workspaces/trades/trades.ts::clearFilters, frontend/src/app/workspaces/trades/trades.spec.ts, +frontend/src/app/workspaces/trades/analytics-link.ts, frontend/src/app/workspaces/analytics/scope-url.ts, frontend/src/app/api/models.ts | spec: 2.2 Trades | needs: V278-12b
V278-14 | part: 4 | code: +frontend/src/app/ui/instrument-layout.ts, +frontend/src/app/ui/instrument-layout.component.scss, +frontend/src/app/ui/instrument-layout.spec.ts, frontend/src/app/ui/breakpoints.ts | spec: 2.3 Trade and plan detail: one instrument layout; 1.3 Widths and grid | needs: V278-4
V278-15 | part: 5 | code: frontend/src/app/workspaces/trades/outcome-tiles.ts::StripContext, frontend/src/app/workspaces/trades/outcome-tiles.ts::outcomeTiles, frontend/src/app/ui/position-progress.ts, +frontend/src/app/workspaces/trades/ladder-facts.ts, +frontend/src/app/workspaces/trades/instrument-ladder.ts, frontend/src/app/workspaces/plans/plan-detail.ts::timingLines | spec: 2.3 Trade and plan detail: one instrument layout | needs: -
V278-16 | part: 5 | code: frontend/src/app/workspaces/trades/trade-detail.ts::LEGACY_TABS, frontend/src/app/workspaces/trades/trade-detail.ts::activeTab, frontend/src/app/workspaces/trades/trade-detail.ts::goToTab, frontend/src/app/workspaces/trades/trade-actions.ts, frontend/src/app/workspaces/trades/trade-detail.spec.ts, frontend/src/app/workspaces/trades/trade-detail.memory.spec.ts | spec: 2.3 Trade and plan detail: one instrument layout; 4. Testing and acceptance | needs: V278-3, V278-4
V278-17 | part: 5 | code: frontend/src/app/workspaces/trades/trade-detail.ts, frontend/src/app/workspaces/trades/trade-detail.spec.ts, frontend/src/app/workspaces/trades/outcome-strip.ts, frontend/src/app/workspaces/trades/outcome-tiles.spec.ts, frontend/src/app/workspaces/trades/why/plan-chart.ts, frontend/src/app/workspaces/trades/plan-card.ts, frontend/src/app/workspaces/trades/position-card.ts, frontend/src/app/workspaces/trades/outcome-card.ts, frontend/src/app/ui/chart/chart-toolbar.ts | spec: 2.3 Trade and plan detail: one instrument layout; 1.5 Phones | needs: V278-14, V278-15, V278-16
V278-18 | part: 5 | code: frontend/src/app/workspaces/plans/plan-detail.ts, frontend/src/app/workspaces/plans/plan-detail.spec.ts, frontend/src/app/workspaces/plans/plan-detail.memory.spec.ts, frontend/src/app/workspaces/plans/plan-detail.ts::shortOrderNotes, frontend/src/app/workspaces/trades/why/outcome-path.ts | spec: 2.3 Trade and plan detail: one instrument layout | needs: V278-14, V278-15, V278-17
V278-19 | part: 6 | code: frontend/src/app/ui/layout.ts::TabBar, frontend/src/app/ui/layout.spec.ts, frontend/src/app/workspaces/analytics/analytics.ts::ANALYTICS_TAB_LIST, frontend/src/app/workspaces/analytics/analytics.ts::visibleAnalyticsTabs, frontend/src/app/workspaces/analytics/analytics.spec.ts, frontend/src/app/stores/analytics.store.ts::LEGACY_TABS | spec: 2.4 Analytics | needs: V278-4
V278-19b | part: 6 | code: frontend/src/app/workspaces/analytics/analytics.ts, frontend/src/app/workspaces/analytics/analytics.spec.ts, frontend/src/app/stores/analytics.store.ts::LEGACY_TABS | spec: 2.4 Analytics | needs: V278-4, V278-19
V278-20 | part: 6 | code: frontend/src/app/workspaces/analytics/scope-bar.ts, frontend/src/app/workspaces/analytics/scope-bar.spec.ts, frontend/src/app/workspaces/analytics/analytics.ts | spec: 2.4 Analytics | needs: V278-19b
V278-21 | part: 6 | code: frontend/src/app/workspaces/analytics/tabs/overview.ts::kpiTiles, frontend/src/app/workspaces/analytics/tabs/overview.ts, frontend/src/app/workspaces/analytics/tabs/overview.spec.ts | spec: 2.4 Analytics; 1.2 The figure row | needs: V278-4, V278-6
V278-22 | part: 6 | code: frontend/src/app/workspaces/analytics/tabs/edge.ts, frontend/src/app/workspaces/analytics/tabs/attribution.ts, frontend/src/app/workspaces/analytics/tabs/execution.ts, frontend/src/app/workspaces/analytics/tabs/benchmark.ts, frontend/src/app/workspaces/analytics/tabs/pipeline.ts, frontend/src/app/workspaces/analytics/tabs/partials.ts, frontend/src/app/workspaces/analytics/tabs/cancels.ts, frontend/src/app/workspaces/analytics/tabs/rth-cf.ts, frontend/src/app/workspaces/analytics/tabs/tuning.ts | spec: 2.4 Analytics; 1.3 Widths and grid | needs: V278-4, V278-21
V278-23 | part: 7 | code: frontend/src/app/workspaces/watchlist/watchlist.ts, frontend/src/app/workspaces/watchlist/watchlist.spec.ts, +frontend/src/app/workspaces/watchlist/add-tickers-form.ts, frontend/src/app/workspaces/watchlist/earnings-calendar.ts | spec: 2.5 Watchlist and symbol detail; 1.6 Viewers | needs: V278-3, V278-4
V278-24 | part: 7 | code: frontend/src/app/workspaces/watchlist/ticker-detail.ts, frontend/src/app/workspaces/watchlist/ticker-detail.spec.ts, frontend/src/app/workspaces/watchlist/ticker-detail.ts::openCount, frontend/src/app/workspaces/watchlist/ticker-detail.ts::closedCount | spec: 2.5 Watchlist and symbol detail | needs: V278-14
V278-25 | part: 7 | code: docs/claude/ui-design.md, AGENTS.md, scripts/dev/guide_sources.py, frontend/src/app/workspaces/workspace-consistency.spec.ts | spec: 4. Testing and acceptance; 1.1 Anatomy | needs: V278-11, V278-13, V278-17, V278-18, V278-22, V278-23, V278-24
V278-26 | part: 7 | code: frontend/scripts/layout-audit.mjs, frontend/scripts/layout-audit-lib.mjs, scripts/dev/ui_screenshot_diff.py | spec: 4. Testing and acceptance; Risks | needs: V278-1, V278-2, V278-25
V278-27 | part: 8 | code: scripts/dev/ui_screenshot_diff.py, scripts/dev/ui_screenshot_plan.json | spec: 3. Release 2: the other views; 4. Testing and acceptance | needs: V278-26
V278-28 | part: 8 | code: frontend/src/app/workspaces/calendar/calendar.ts, frontend/src/app/workspaces/calendar/calendar.spec.ts | spec: 3. Release 2: the other views; 1.2 The figure row; 1.4 Detail and split panes | needs: V278-6, V278-7, V278-27
V278-29 | part: 8 | code: frontend/src/app/workspaces/calendar/day/calendar-day.ts, frontend/src/app/workspaces/calendar/day/calendar-day.spec.ts | spec: 3. Release 2: the other views | needs: V278-28
V278-30 | part: 8 | code: frontend/src/app/workspaces/risk/risk.ts::ask, frontend/src/app/workspaces/risk/risk.ts::killswitchDetail, frontend/src/app/workspaces/risk/risk.ts, frontend/src/app/workspaces/risk/risk.spec.ts, frontend/src/app/stores/risk.store.ts | spec: 3. Release 2: the other views; 1.1 Anatomy; 1.6 Viewers | needs: V278-3, V278-6, V278-27
V278-31 | part: 9 | code: frontend/src/app/workspaces/system/system.ts, frontend/src/app/workspaces/system/system.spec.ts, frontend/src/app/workspaces/system/system.memory.spec.ts | spec: 3. Release 2: the other views; 1.6 Viewers | needs: V278-3, V278-5, V278-27
V278-32 | part: 9 | code: frontend/src/app/workspaces/versions/versions.ts, frontend/src/app/workspaces/versions/versions.spec.ts, frontend/src/app/workspaces/research/research.ts, frontend/src/app/workspaces/research/research.spec.ts | spec: 3. Release 2: the other views; 1.4 Detail and split panes | needs: V278-7, V278-27
V278-33 | part: 9 | code: frontend/src/app/workspaces/reports/reports.ts, frontend/src/app/workspaces/reports/reports.spec.ts, frontend/src/app/workspaces/guide/guide.ts, frontend/src/app/workspaces/guide/guide.spec.ts, frontend/src/app/workspaces/credit/credit.ts, frontend/src/app/workspaces/credit/credit.spec.ts, frontend/src/app/workspaces/gallery/gallery.ts | spec: 3. Release 2: the other views; 1.3 Widths and grid | needs: V278-4, V278-27
V278-34 | part: 9 | code: docs/claude/ui-design.md, AGENTS.md, scripts/dev/guide_sources.py, frontend/scripts/layout-audit.mjs, scripts/dev/ui_screenshot_diff.py | spec: 4. Testing and acceptance | needs: V278-28, V278-29, V278-30, V278-31, V278-32, V278-33
```
