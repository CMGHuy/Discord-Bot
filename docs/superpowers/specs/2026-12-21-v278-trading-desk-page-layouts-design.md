# v278 — Trading desk: page layouts

**Version:** ui 1.63.0 · bot 2.25.0
**Bump:** ui minor · bot none — ui: every page is recomposed on the v277 design system (one page frame, fewer header rows, a figure budget, the detail pages around their chart); no API, alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader
**Status:** written 2026-12-21 on Opus. The partner asked for the spec to be written without stopping, so the decisions below marked **(default)** are Claude's, taken from v277's decisions and the recruiter goal, and are open for the partner's review before the plan is written.

## Why

This is spec 2 of the four-spec Trading desk program (v277 § Program). v277 changes how every element looks
and gives the page back the room the bars and the Live column took: one 48px bar holds the page's `<h1>`,
the trend strip and the docked Live column are deleted (v277 §3.2), and static subtitles go (§3.1). It
deliberately leaves **page composition** alone (v277 § Out of scope). After v277 every page still stacks
the same way it did under v240: header row, scope rows, a KPI strip that grows with every feature, then
panels in one column until 1440.

What a recruiter, and the partner, meet on the pages they open first (inventory of 2026-12-21, read from
the templates under `frontend/src/app/workspaces/`):

- **Dashboard** shows nine figures in its KPI strip (Expectancy, Win rate, Payoff ratio, Realised today,
  Realised in period, Open P&L, Open risk, Open trades, Avg confidence) under a portfolio row, so the
  figure that matters is one of ten. The page's only actions are the three "Close all" items, the
  loudest thing a viewer cannot use.
- **Trades** puts eight status chips (All, Open, Closed, Pending, Win, Loss, Long, Short) on the page's
  first row. They mix the trade's state with its outcome and side, and ten more filters follow.
- **Trade detail** hides the chart behind the third of four tabs (Overview, Why, Chart, Journal). The
  Overview cards repeat what the outcome strip above them already says.
- **Plan detail** is a different page shape from trade detail for the same object one step earlier:
  an auto-fit grid of 220px panels, then the why panel, the chart and the path stacked below.
- **Analytics** has ten tabs in one row, and six scope controls on a second row.
- **Watchlist** keeps the "Add tickers" form as a panel under the table, where a viewer, who cannot
  use it, sees it on every visit.
- **Risk** draws the killswitch twice: the page action and a panel.

## Program position and start gate

- Spec 1 is v277 (design system, three releases). **v278 starts after v277 release 3 merges**: it needs
  the bar's `<h1>`, `RouteTitleService` titles, the dock's removal and the v277 filter bar, tables,
  ladder and chart toolbar. It changes no token, control, table rule or motion rule; where it seems to,
  v277 wins and the plan records the conflict.
- Spec 3 is v279 (public entry page and read-only demo). Spec 4 (demo blockers: slow page switches, the
  SNDK chart step, the Analytics Outcome count, internal text) has no number yet and can run alongside.
  **v278 fixes none of the four blockers**, even where it moves the panel that shows one.
- v272 (security) adds Settings → Security and System → Security log. If it lands first, those screens
  take the frame of §1 in release 2; if it lands later, its frontend tasks use whatever frame is on `main`.

## Decisions

| Question | Decision |
|---|---|
| Scope | Every view, built in two releases: the recruiter path first (partner, 2026-12-21) |
| Page frame | One frame for every page: toolbar row, optional figure row, primary, secondary **(default)** |
| Figures above the fold | At most six figures in a page's figure row on desktop, four on a phone; the rest move to the section that owns them **(default)** |
| Detail pages | Trade and plan detail share one layout built around the chart and the stop-to-target bar **(default)** |
| Destructive actions | Off the page's toolbar into an overflow menu on the panel they act on; confirm and hold-to-confirm stay (v277 §2.1) **(default)** |
| Secondary columns | Two from 1024 (the width the Live column gave back), not from 1440 **(default)** |
| Analytics tabs | Five visible, the rest under "More" **(default)** |
| Viewers | A control a viewer cannot use is not rendered for them, never shown disabled **(default)** |

## 1. The page frame (release 1)

### 1.1 Anatomy

Every routed page is, top to bottom, under v277's bar (and the Dashboard tape):

| Row | Height (desktop) | Contents | Present when |
|---|---|---|---|
| Toolbar | 40 | Left: section tabs or the page's view switch. Right: as-of mark, at most **one** visible button, then a `⋯` overflow menu | always (an empty toolbar is not drawn) |
| Filters | 40 | v277 §2.3 filter bar, one row plus its active-chip line | the page filters a list |
| Figures | 72 | The page's figure row (§1.2) | the page has one |
| Primary | content | The one block the page exists for | always |
| Secondary | content | Supporting panels, two columns from 1024 | the page has them |

- `sb-page` keeps its slots and gains `[page-toolbar]` (left) and moves `[page-actions]` into the toolbar's
  right side. Its header row (h1, description) is already gone in v277 release 3; nothing replaces it.
  `sb-section-head` level 2 (panel heads) is unchanged.
- **Section tabs** (`shell/section-tabs.ts`, Insights and System) render in the toolbar's left side
  instead of above the page; a page with its own view switch (Watchlist/Earnings, trade detail tabs)
  puts it there too. A page never draws two tab rows.
- **One visible button.** The toolbar shows at most one button (the page's most frequent action); every
  other page action is a row in the `⋯` menu, which is not drawn when empty. Destructive actions are
  never the visible one.
- **Budget, measured:** at 1440×900 the top of the primary block is at most **176px** from the viewport
  top on every page without a figure row and at most **248px** with one; the Dashboard, which also carries
  the tape, at most **280px**. At 390×844 the primary block starts within the first 60% of the viewport on
  every page. The layout audit measures both (§4).

### 1.2 The figure row

- At most **six** figures at 1024 and wider, in one row; **four** below 640, as a 2×2 grid; tablet shows
  six in two rows of three. A page with more candidate figures keeps the six a trader acts on and moves the
  rest to the section that owns them (named per page below). No figure is deleted from the app.
- The first figure may be a **hero** (v277 hero size, 38) with its change beside it; the others are metric
  size (22). Each figure has a label above it and, where it has one, a unit or comparison below it
  (for example "of 2.0% cap").
- A figure that links somewhere is a link on the whole tile, with a 44px target on touch.

### 1.3 Widths and grid

- From 1024: a 12-column grid, gutter = `--section-gap` (12). Primary spans 12 unless a page says
  otherwise. Secondary is two columns of 6, a panel marked `wide` spans 12.
- From 1920: the page keeps the 12 columns and grows; prose blocks (below) do not.
- 640–1023: one column, except figure rows (two rows of three) and the secondary pairs a page names.
- Below 640: one column; tables follow v277 §2.4's phone form.
- **Prose width.** Any block that is mainly sentences (Guide article, Reports verdicts, Research ledger
  detail, Credit bio, empty states) is capped at 72ch.

### 1.4 Detail and split panes

- `sb-split-host` keeps its contract. With the Live column gone, the side pane opens from **1280**
  (was 1440) at 480px wide; below 1280 the detail is a drawer, a bottom sheet below 640. The pane
  floor (720px of list beside it) stays.

### 1.5 Phones

- Toolbar: the tabs scroll sideways with a fade at the cut edge; the visible button becomes an icon
  button with its name as accessible name; `⋯` stays.
- Order is always toolbar, filters, figures, primary, secondary. A page never reorders blocks for the phone
  except where this spec says so.

### 1.6 Viewers

A page action, menu row or form a viewer cannot use is not rendered for them (`*ifAdmin`, `auth/if-admin.directive.ts`).
This includes the Dashboard and Trades bulk close and clear, market refresh, Watchlist "Add tickers"
and tag editing, and the killswitch control. Read-only views of the same state stay.

## 2. Release 1: the recruiter path

### 2.1 Dashboard

```
┌ bar ────────────────────────────────────────────────────────────────────────────────────────────┐
│ tape                                                                                             │
├ toolbar: [Today|Week|Month|All]                                                    as of 14:32 ⋯ │
├ figures ─────────────────────────────────────────────────────────────────────────────────────────┤
│ Portfolio 104,382.15  +612.40 +0.59%  ▁▂▃▅▆ │ Open P&L │ Open risk 1.4% of 2.0% │ Realised │ ExpR │ Win rate │
├ primary (8) ─────────────────────────────────────────────────┬ secondary column (4) ─────────────┤
│ Open positions                                      ⋯        │ Today: activity, flips, held back │
│ symbol  side  stop ━━━●━━━━ target   live R   P&L            │                                   │
│ ...                                                          │ Market movers                     │
└──────────────────────────────────────────────────────────────┴───────────────────────────────────┘
```

- **Toolbar:** the date-scope preset (moved from inside the performance panel) as a segmented control;
  a select below 640. The bulk "Close all open / partial" menu moves to the Open positions panel's `⋯`
  (admin only).
- **Figures (6):** Portfolio value as hero, with day change and the equity candles or line (v277 §3.3) to
  its right; then Open P&L, Open risk (with "of <cap>" and a link to Risk), Realised in the chosen scope,
  Expectancy (R), Win rate. **Moved:** Payoff ratio and Avg confidence to Analytics Overview (both exist
  there already: the plan verifies and adds only what is missing); Realised today becomes the comparison
  line under Realised when the scope is not Today; Open trades becomes the Open positions panel's count.
- **Primary:** Open positions, spanning 8 columns at 1440 and wider and 12 below. The panel's actions are
  its count, the attention count and `⋯`; the market chip goes (the bar's status carries the market phase).
- **Secondary column (4 of 12 at 1440 and wider):** a "Today" panel whose view switch is Activity /
  Flips / Held back (the latter two only while intraday is shown, as today), then Market movers. From
  1024 to 1439 these two sit under the positions as a pair of 6 + 6.
- **Phone:** four figures (Portfolio with change, Open P&L, Open risk, Win rate); the v240 "mobile summary"
  list is deleted, since the figure row now does its job. Then positions as cards, Today, Movers.

### 2.2 Trades

```
├ toolbar: [All | Open | Pending | Closed]                                           as of 14:32 ⋯ │
├ filters: Ticker [____]  Opened [range]  Strategy [▾]  More filters (2)   ⤓  ▦                   │
│           × Win   × Short                                                                        │
├ summary: 214 trades · 61 open · net +18.4R · win rate 53%                                        │
├ table ─────────────────────────────────────────────────────────────┬ detail pane (≥1280) ───────┤
```

- **Toolbar view switch:** All / Open / Pending / Closed, the trade's state. **Win, Loss, Long and Short
  become filters** ("Outcome" and "Side" in the filter bar), since they combine with a state rather than
  replace it. Their URL parameters stay readable: an old link with the outcome or side value in the status
  parameter maps to the new filters (a redirect test pins each of the four).
- **Filter bar (v277 §2.3):** primary Ticker, Opened range (v277 date range with presets on), Strategy;
  More filters holds Outcome, Side, Origin, Horizon, Confidence, Tier, Badge, Note. Export CSV and the column
  picker are icon buttons at the row's end; density moves to the profile menu, where v277 already puts it.
- **Summary line:** count of trades in the current filter, open count, net R and win rate of the closed ones,
  **computed only from rows the client already holds.** If the list is server-paged, the plan checks
  whether the response carries totals; when it does not, the line shows the count only and says
  "of the loaded page". No new API field (v277 § Out of scope holds here too).
- **Toolbar right:** as-of mark; `⋯` holds Market refresh, then Clear open and Clear history (admin,
  confirm and hold-to-confirm), whose result and refusal messages render as a toast and, for a refusal
  with "Reset anyway…", as the existing inline notice under the toolbar.
- **Phone:** the four states scroll sideways; the filter bar is the v277 sheet; the summary line wraps
  under the filters.

### 2.3 Trade and plan detail: one instrument layout

```
├ toolbar: ‹ Trades   [Why | Journal | History]                                       as of 14:32 ⋯ │
├ identity: NVDA  Long · Swing · Break & Retest · OPEN · regime Correction · quality A            │
│ ladder:   stop 118.20 ━━━━━━━━━━━●━━━━━━━━━━━━━━ target 131.00    entry 121.40   live +0.8R      │
├ chart (8) ───────────────────────────────────────────────────┬ facts (4) ────────────────────────┤
│ toolbar: 1D 1W 1M · layers · ⤢                               │ Plan: entry, stop, TP1/TP2, size  │
│ candles, entry/stop/target lines (v277 §3.3)                 │ Position: filled, held, partials  │
│                                                              │ Outcome: R, P&L, exit reason      │
├ tab content (12): Why / Journal / History ────────────────────────────────────────────────────────┤
```

- **Identity row:** symbol (title size), then direction, horizon, strategy, status tag and the chips that
  exist today, on one line that wraps. The bar's `<h1>` already carries "NVDA · Trade #1234"; this row is
  not a heading.
- **Ladder row:** v277's stop-to-target bar at full width with printed Stop, Target, Entry and Live R.
  It replaces the outcome tile strip on an open trade; on a closed trade the strip's figures (R, P&L,
  exit reason, held) take the row instead and the ladder draws the path's end state.
- **Chart (8 of 12 from 1024, 12 below):** always visible, no longer a tab. Height `clamp(320px, 52vh, 640px)`;
  300px on a phone. Its metric chips move into the chart toolbar.
- **Facts column (4 of 12 from 1024):** the Plan, Position and Outcome cards of today's Overview tab,
  stacked; a card with nothing to say (no position on a pending plan) is not drawn. Below 1024 they sit
  under the chart as three columns from 640 and one column on phones.
- **Tabs, under the chart:** Why (why panel, scores, level sources, breakdown, gates, context), Journal
  (note), History (status transitions and outcome path where the page has them). Overview and Chart tabs
  are gone; their URLs (`?tab=overview`, `?tab=chart`) land on Why with the chart in view.
- **Toolbar right:** as-of mark; the one visible button is the status action an admin uses most for that
  status (the plan names it per status from the current button set); the rest, Delete last, go in `⋯`.
- **Plan detail** uses the same layout: identity, ladder drawn from its planned levels (no live marker on
  a pending plan unless a price exists), chart, facts column = Levels (with the short-order notes),
  "If it gets there" (PENDING only), Sizing. Tabs = Why and Path. The 220px auto-fit grid is deleted.
- `trades/why-areas.ts` container-query areas stay for the Why tab's own grid.

### 2.4 Analytics

- **Toolbar view switch:** Overview, Edge, Attribution, Execution, Benchmark visible; **More** opens a menu
  with Pipeline, Partials, Cancels, 23h vs RTH and Tuning (admin). A tab chosen from More shows as the
  sixth, selected tab until another is chosen. Tab ids and `?tab=` URLs do not change, so
  `/trades/cancels` still lands on Cancels.
- **Filters:** primary Range, Strategy, Horizon, Direction; More filters holds Ledger and the R/% unit.
- **Overview:** figures (6) from the existing stat strip, the rest move to an "All figures" table panel at
  the end of the tab. Then Equity (8) beside Outcome (4); R distribution (6) beside By month (6); Daily R
  heatmap (wide); variance band (wide). Phone: one column in that order.
- Other tabs keep their panel stacks and take the frame and grid of §1. Each tab's first panel is the one
  its name promises (for example Edge opens on the edge lines, not a table).

### 2.5 Watchlist and symbol detail

- **Watchlist toolbar:** Watchlist / Earnings; the one visible button is **Add tickers** (admin), which
  opens the existing search-and-add form in a popover from 1024 and a sheet below. The secondary "Add
  tickers" panel is deleted.
- **Filters:** Symbol search and tag chips; add-tag moves into `⋯` (admin). Freshness is the as-of mark.
- **Table:** full width; v277's one line per row; the 30-day sparkline column stays from 1024.
- **Symbol detail (`/watchlist/:symbol`):** identity row (symbol, company, price with age, 1D/1W/1M,
  next earnings, signals) then the chart (8) beside a facts column (4) with the symbol's open and closed
  trade counts, its open plans and its last alert; then "Trades on <symbol>" (wide). Same instrument
  layout as §2.3, without the ladder.

## 3. Release 2: the other views

| View | Toolbar | Figures | Primary | Secondary |
|---|---|---|---|---|
| Calendar | ‹ › month, Show (segmented); Strategy and Horizon as filters | 6: Net, Trades, Win rate, Winning days, Best day, Worst day. Average day and Longest hold move to the day detail and the weekday panels | Month grid; day detail in the §1.4 pane from 1280 | By weekday (all) beside By weekday (month) |
| Calendar day | ‹ › day stepper | 6: Total R, Total P&L, Win rate, Winners, Losers, Worst drawdown; Average trade moves into "How this day compares" | Trades (N) with sort | How this day compares beside Month so far; What drove it (wide) |
| Risk | as-of clocks; the killswitch is the one visible button (admin) | Open risk vs cap, Cap headroom, Top sector, Max cluster | Portfolio heat (6) beside Resting orders (6) | Exposure by position (wide); Sector heat beside Correlated clusters; Correlation matrix (wide); Risk metrics. The Killswitch panel is deleted: its state is the button's and the bar status's |
| System | Scan / Providers / Events / Settings / Logs / Users (and v272's Security if present) as section tabs; Restart is the one visible button; Clear log and Discard in `⋯`; the unsaved marker stays beside them | none | the active tab | per tab, frame grid |
| Versions | component chips as the view switch | none | lane strip (wide) | release timeline at prose width |
| Research | none | none | Strategy registry (wide) | Pre-registration ledger (wide); its detail opens in the §1.4 pane from 1280, a drawer below |
| Reports | Expectancy attribution / Gate counterfactual | none | Verdict of record at prose width, then the latest-reading pair | Factors, splits (pairs) |
| Guide | search field in the toolbar (from 640; an icon below) | none | contents rail (3) + article (9, capped at 72ch); the v274 widths for the rail stay | none |
| Credit | none | none | v274 B2 layout unchanged; the frame only | none |
| UI gallery | the frame only | none | unchanged | unchanged |

## 4. Testing and acceptance

Each release merges on its own, and only when:

- Unit specs for every page it recomposes assert its slot assignment: which component renders in
  toolbar, filters, figures, primary and secondary, the figure count per width class, and that no viewer
  sees an admin-only control (§1.6). **Every spec that pins an old position** (the Trades status chips, the
  Dashboard mobile summary, the trade detail Overview and Chart tabs, the plan detail grid, the Watchlist add
  panel, the Risk killswitch panel) is rewritten or deleted with its feature, never skipped.
- URL compatibility: `?status=win|loss|long|short` on Trades, `?tab=overview|chart` on trade detail and every
  Analytics `?tab=` id resolve as §2.2–§2.4 say, one test each.
- The layout audit exits 0 at 390, 768, 1023, 1024, 1280, 1440 and 1920 in both themes with
  `--open detail,dialog,fullscreen`, and **measures §1.1's budget** (primary block top) per route; a
  route over budget fails the audit.
- `ui_screenshot_diff.py` captures every route before and after; the partner sees Dashboard, Trades,
  trade detail and Analytics (release 1) and Calendar and Risk (release 2) before deploy.
- Guide chapters that describe a page's layout are updated in the release that changes it
  (`scripts/dev/guide_sources.py` names them); `docs/claude/ui-design.md` gains §1's frame, budget and
  one-visible-button rule in release 1.

**Rollback:** frontend code only; reverting a release's merge restores the previous composition. No schema,
preference or API change.

## Out of scope

The four demo blockers (spec 4); the public entry page and the demo (v279); new figures, API fields or
endpoints; any token, control or motion rule (v277); a light theme; personalised layouts (drag, hide or
reorder panels).

## Risks

| Risk | Answer |
|---|---|
| A figure the partner reads daily moves off the Dashboard | Every moved figure is named with its new home (§2.1); the partner reviews the release-1 screenshots before deploy |
| Win/Loss/Long/Short users lose a one-click view | They are filter chips in the primary row's More filters and keep their URLs; the active chip shows on the chip line |
| The chart-first detail page is slow on a phone | Chart height is capped at 300px there and the chart already lazy-loads; slow page switches are spec 4's |
| Hiding admin controls from viewers breaks a v272 assumption | v272 enforces on the server; hiding is presentation only, and the server tests stay authoritative |
| Release 1 lands with release-2 pages in the old frame | The frame is shared code: every page takes §1's anatomy in release 1; release 2 changes only composition inside it |
