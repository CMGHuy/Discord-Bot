# v278 — Trading desk: page layouts

**Version:** ui 1.63.0 · bot 2.25.0
**Bump:** ui minor · bot none — ui: every page is recomposed on the v277 design system (one page frame, fewer header rows, a figure budget, the detail pages around their chart); no API, alert, plan or trade changes.
**Edge:** none (integrity) — nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, senior-engineer, veteran-trader
**Status:** written 2026-12-21 on Opus; panel findings applied the same day. Claude's defaults were reviewed and kept by the partner the same day.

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
| Page frame | One frame for every page: toolbar row, optional figure row, primary, secondary (default, confirmed by the partner 2026-12-21) |
| Figures above the fold | At most six figures in a page's figure row on desktop, four on a phone; the rest move to the section that owns them (default, confirmed by the partner 2026-12-21) |
| Detail pages | Trade and plan detail share one layout built around the chart and the stop-to-target bar (default, confirmed by the partner 2026-12-21) |
| Destructive actions | Off the page's toolbar into an overflow menu on the panel they act on; confirm and hold-to-confirm stay (v277 §2.1) (default, confirmed by the partner 2026-12-21) |
| Secondary columns | Two from 1024 (the width the Live column gave back), not from 1440 (default, confirmed by the partner 2026-12-21) |
| Analytics tabs | Five visible, the rest under "More" (default, confirmed by the partner 2026-12-21) |
| Viewers | A control a viewer cannot use is not rendered for them, never shown disabled (default, confirmed by the partner 2026-12-21) |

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

- **Slots.** `sb-page` (`ui/page.ts`) gains `[page-toolbar]` (toolbar left) and keeps `[page-actions]`, now drawn at
  the toolbar's right. `[page-scope]` is the Filters row, `[page-kpis]` the Figures row, `[page-primary]` and
  `[page-secondary]` unchanged. **The old slot names stay**, so the about 15 workspace templates move content between
  slots only where this spec moves it, with no rename. The `secondaryFromTablet` input (`page.ts:41`) is deleted with
  its CSS, since two secondary columns from 1024 is now every page's rule. `page.ts`'s doc comment, which names the
  header as the only home for destructive controls, is rewritten to §1.1's rule with `page.spec.ts` in the same task.
  Its header row (h1, description) is already gone in v277 release 3; nothing replaces it.
  `sb-section-head` level 2 (panel heads) is unchanged.
- **Section tabs** (`shell/section-tabs.ts`, Insights and System) render in the toolbar's left side
  instead of above the page; a page with its own view switch (Watchlist/Earnings, trade detail tabs)
  puts it there too. A page never draws two tab rows.
- **One visible button.** The toolbar shows at most one button (the page's most frequent action); every
  other page action is a row in the `⋯` menu, which is not drawn when empty. Destructive actions are
  never the visible one, **with one exception: the killswitch on Risk** (§3), because halting the book must stay
  one tap plus its existing confirm. Engaging and releasing keep their current confirms; this spec adds no friction.
- **The `⋯` trigger** is a 44px target on touch with an accessible name naming its owner ("More actions for Open
  positions", "More page actions"); its menu follows the WAI-ARIA menu button pattern (arrows, Home, End, Escape,
  focus returned). Bulk close and clear are menu rows only: never on a swipe, long-press or hover path.
- **Budget, measured** (the selector is `[page-primary]`'s first rendered child; the layout audit gains a
  `--measure primary-top` check in release 1, read after v277 release 3's real bar and tape heights; the numbers
  below are re-derived from those heights in the plan's first task if they differ by more than 8px): at 1440×900 the top of the primary block is at most **176px** from the viewport
  top on every page without a figure row and at most **248px** with one; the Dashboard, which also carries
  the tape, at most **280px** (324px in a v279 demo session, whose Start here row is 44px). At 390×844 the primary block starts within the first 60% of the viewport on
  every page. The layout audit measures both (§4).

### 1.2 The figure row

- At most **six** figures at 1024 and wider, in one row; **four** below 640, as a 2×2 grid; tablet shows
  six in two rows of three. Each figure declares `phone: true|false`; `sb-stat-strip` hides the others below 640
  by a CSS class, not a second template, so a page lists its figures once. A page with more candidate figures keeps the six a trader acts on and moves the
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
  (was 1440, `ui/split-host.ts:27,67`) at 480px wide; below 1280 the detail is a drawer, a bottom sheet below 640.
  The pane floor (720px of list beside it) stays, so at 1280 the list has 800px: a table whose default columns need
  more falls back to the drawer by the existing floor rule. The split-host specs pin 1279, 1280 and the floor.

### 1.5 Phones

- **Toolbar on a phone is two rows when it needs them**, never a sideways page scroll. Row 1: back link
  (icon, 44px) when the page has one, the visible button as an icon button with its name as accessible name,
  and `⋯`. Row 2: the tabs or view switch, which scroll sideways inside their own row with a fade at the cut edge.
  The as-of mark moves to the first line of the `⋯` menu (and the bar's status carries freshness, v277 §3.2).
  The audit pins 390px for the longest toolbar (trade detail).
- Order is always toolbar, filters, figures, primary, secondary. A page never reorders blocks for the phone
  except where this spec says so.

### 1.6 Viewers

A page action, menu row or form a viewer cannot use is not rendered for them (the `sbIfAdmin` structural
directive, `auth/if-admin.directive.ts:11`). A missing `role` (an older server, `api/models.ts:126`) is treated
as viewer, as today. The server stays the guard (`auth/write-calls.ts`, v272); hiding is presentation only.
This includes the Dashboard and Trades bulk close and clear, market refresh, Watchlist "Add tickers"
and tag editing, and the killswitch control. Read-only views of the same state stay.

## 2. Release 1: the recruiter path

### 2.1 Dashboard

```
┌ bar ────────────────────────────────────────────────────────────────────────────────────────────┐
│ tape                                                                                             │
├ toolbar: [Today|Week|Month|All]                                                    as of 14:32 ⋯ │
├ figures ─────────────────────────────────────────────────────────────────────────────────────────┤
│ Portfolio 104,382.15  +612.40 +0.59%  ▁▂▃▅▆ │ Open P&L │ Book heat 1.4% of cap │ Realised │ ExpR │ Win rate │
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
  Expectancy (R), Win rate. Open risk is labelled as **book heat** against the heat cap
  (`PORTFOLIO_HEAT_CAP_PCT`), worded so it is never read as the 2% per-trade dollar-risk cap. **Moved:**
  Payoff ratio leaves the Dashboard (Analytics Overview already shows it as "Payoff", `tabs/overview.ts:233`);
  **Avg confidence**, an open-positions measure, becomes a figure in the Open positions panel head beside its
  count; Realised today is always shown: as the figure when the scope is Today (the default, unchanged) and as
  a "today" comparison line under Realised in every other scope; Open trades becomes the panel's count.
- **Primary:** Open positions, spanning 8 columns at 1440 and wider and 12 below. The panel head shows
  "N open · M resting" (resting = PENDING plans awaiting a fill, linking to Trades › Pending), Avg confidence,
  the attention count and `⋯`; the market chip goes (the bar's status carries the market phase). Rows keep v277
  §2.4: printed entry, stop and target from 1024 and in the phone card, the stop-to-target bar, price age.
- **Secondary column (4 of 12 at 1440 and wider):** a "Today" panel whose view switch is Activity /
  Flips / Held back (the latter two only while intraday is shown, as today), then Market movers. From
  1024 to 1439 these two sit under the positions as a pair of 6 + 6.
- **Phone:** four figures (Portfolio with change, Open P&L, Open risk, Realised); the v240 "mobile summary"
  list is deleted, since the figure row now does its job. Then positions as cards, Today, Movers.

### 2.2 Trades

```
├ toolbar: [All | Open | Pending | Closed]                                           as of 14:32 ⋯ │
├ filters: Ticker [____]  Opened [range]  Strategy [▾]  More filters (2)   ⤓  ▦                   │
│           × Win   × Short                                                                        │
├ summary: 214 trades · Analytics for this filter ›                                                   │
├ table ─────────────────────────────────────────────────────────────┬ detail pane (≥1280) ───────┤
```

- **Toolbar view switch:** All / Open / Pending / Closed, the trade's state (the `status` parameter, which
  already carries only these). **Win, Loss, Long and Short become filters** ("Outcome" and "Side" in the filter
  bar), since they combine with a state rather than replace it. They already have their own parameters,
  `outcome=win|loss` and `direction=bullish|bearish` (`trades.ts:766-774`), which stay exactly as they are; one test
  per parameter value pins that an old link opens with the filter applied and visible as a chip.
  `onLaneChip`'s three-parameter write is split so choosing a state never clears an outcome or side.
- **Filter bar (v277 §2.3):** primary Ticker, Opened range (v277 date range with presets on), Strategy;
  More filters holds Outcome, Side, Origin, Horizon, Confidence, Tier, Badge, Note. Export CSV and the column
  picker are icon buttons at the row's end; density moves to the profile menu, where v277 already puts it.
- **Summary line:** the filtered count from the collection's `total` (`api/models.ts:25-30`), for example
  "214 trades". **No net R or win rate:** the list is server-paged and the response carries no such totals, and a
  figure from one page beside a whole-set count would mislead. Analytics owns those figures; the line links to
  Analytics with the same Strategy, Horizon and Direction scope where the two share a parameter.
- **Toolbar right:** as-of mark; `⋯` holds Market refresh, then Clear open and Clear history (admin,
  confirm and hold-to-confirm), whose result and refusal messages render as a toast and, for a refusal
  with "Reset anyway…", as the existing inline notice under the toolbar.
- **Phone:** the four states scroll sideways; the filter bar is the v277 sheet; the summary line wraps
  under the filters.

### 2.3 Trade and plan detail: one instrument layout

```
├ toolbar: ‹ Trades   [Why | Journal]                                                 as of 14:32 ⋯ │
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
- **Ladder row:** v277's stop-to-target bar at full width with printed Stop, Target, Entry and Live R, plus
  **Held and "time exit in Nd"** (from `outcome-tiles.ts:106`) on an open trade and **Expires** (from
  `plan-detail.ts`'s `expiresOn`/`barsToExpiry`) on a pending plan, so no deadline is lost when the tile strip goes.
  Live R carries v277's price-age cue (`stalePrice`): an old or prev-close price marks the figure, never only the
  bar. After TP1 the row says "Stop moved" and shows the remaining size (v277 §2.4, Position card figures). On a
  closed trade the strip's figures (R, P&L, exit reason, held) take the row instead and the ladder draws the path's
  end state. The bar is not interactive. **Phone:** the bar is full width and the printed values wrap onto two lines
  under it (Stop, Entry, Target; Live R, deadline); no value is ever ellipsised.
- **Chart (8 of 12 from 1024, 12 below):** always visible, no longer a tab. Height `clamp(320px, 52vh, 640px)`;
  300px on a phone. Its metric chips move into the chart toolbar.
- **Facts column (4 of 12 from 1024):** the Plan, Position and Outcome cards of today's Overview tab,
  stacked; a card with nothing to say (no position on a pending plan) is not drawn. 640–1023: under the chart,
  three columns. **Phone order:** identity, ladder, **Plan card** (TP1/TP2, size), chart (300px), then the tab bar,
  which sticks under the bar while its content scrolls; Position and Outcome cards follow the chart as one-line
  disclosures, open by default only on a closed trade (Outcome).
- **Tabs, under the chart:** Why (why panel, scores, level sources, breakdown, gates, context) and Journal (note).
  No new tab: trade detail has no history content today. Why becomes the default tab and, like Overview now
  (`trade-detail.ts:806`), is omitted from the URL. `?tab=overview` and `?tab=chart` land on Why with the chart in
  view; `LEGACY_TABS` (`trade-detail.ts:64-66`) keeps `notes→journal`, `strategy→why`, and `plan` and `live`
  map to the default. One test per old and legacy id.
- **Toolbar right:** as-of mark; the one visible button is **the first non-destructive action of the current
  button set, in its existing order** (one rule, tested per status); every other action goes in `⋯`, Delete last.
- **Plan detail** uses the same layout: identity, ladder drawn from its planned levels (no live marker on
  a pending plan unless a price exists), chart, facts column = Levels (with the short-order notes),
  "If it gets there" (PENDING only), Sizing, and the expiry line it shows today. Tabs = Why and Path (the outcome
  path it already draws). The 220px auto-fit grid is deleted.
- `trades/why-areas.ts` container-query areas stay for the Why tab's own grid.

### 2.4 Analytics

- **Toolbar view switch:** Overview, Edge, Attribution, Execution, Benchmark visible; **More** opens a menu
  with Pipeline, Partials, Cancels, 23h vs RTH and Tuning (admin, hidden from viewers as today). The More
  button itself is the sixth slot: when one of its tabs is selected the button reads that tab's name with the
  selected underline, so the row never grows or shifts. Menu keyboard per the WAI-ARIA menu button pattern.
  A deep link to a More tab (`?tab=cancels`, and `/trades/cancels`'s redirect) opens with the button labelled. Tab ids and `?tab=` URLs do not change, so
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
| Risk | as-of clocks; the killswitch is the one visible button (admin; §1.1's exception) | **Killswitch** (On / Off / Unknown, shown to every role, rendered outside the page's async wrapper so it survives a data error, as the panel is today, `risk.ts:264-268`), Open risk vs heat cap, Cap headroom, Top sector, Max cluster | Portfolio heat (6) beside Resting orders (6) | Exposure by position (wide); Sector heat beside Correlated clusters; Correlation matrix (wide); Risk metrics. The Killswitch panel's state becomes the first figure; its controls are the toolbar button. On every other page an engaged or unknown killswitch is v277 §3.2's rank-1 status and banner, for every role and width |
| System | Scan / Providers / Events / Settings / Logs / Users (and v272's Security if present) as section tabs; Restart is the one visible button; Clear log and Discard in `⋯`; the unsaved marker stays beside them | none | the active tab | per tab, frame grid |
| Versions | component chips as the view switch | none | lane strip (wide) | release timeline at prose width |
| Research | none | none | Strategy registry (wide) | Pre-registration ledger (wide); its detail opens in the §1.4 pane from 1280, a drawer below |
| Reports | Expectancy attribution / Gate counterfactual | none | Verdict of record at prose width, then the latest-reading pair | Factors, splits (pairs) |
| Calendar (phone) | as above | 4: Net, Trades, Win rate, Best day | agenda list (unchanged) | weekday panels stacked |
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
- URL compatibility: `outcome=win|loss` and `direction=bullish|bearish` on Trades, `?tab=overview|chart` and every
  `LEGACY_TABS` id on trade detail, and every Analytics `?tab=` id resolve as §2.2–§2.4 say, one test each.
- Existing pagers (Trades, Watchlist, Research ledger, Versions timeline) carry over unchanged. Every moved panel
  keeps its loading, empty and error states; the Watchlist add popover reuses the add form's.

**Specs rewritten (known start; the plan's first task of each release greps for the rest and lists them):**

| Release | Spec files | What they pin today |
|---|---|---|
| 1 | `ui/page.spec.ts`, `ui/split-host.spec.ts`, `ui/stat-strip.spec.ts` | header-only destructive slot, 1440 split, strip columns |
| 1 | `dashboard/dashboard.spec.ts` (:351, :419), `dashboard/panels/trading-performance.spec.ts` (:318, :632-679), `panel-help.spec.ts` (:78) | nine KPI cards, mobile summary, Avg confidence |
| 1 | `trades/trades.spec.ts`, `trades/trade-detail.spec.ts`, `trades/trade-detail.memory.spec.ts`, `trades/outcome-tiles.spec.ts` | chips, `onLaneChip`, Overview/Chart tabs, tile strip |
| 1 | `plans/plan-detail.spec.ts`, `analytics/analytics.spec.ts`, `watchlist/watchlist.spec.ts`, `workspace-consistency.spec.ts` | 220px grid, ten-tab row, add panel, shared page shape |
| 2 | `calendar/calendar.spec.ts`, `risk/risk.spec.ts`, `system/*.spec.ts`, `versions/*.spec.ts`, `research`, `reports`, `guide` specs | figure counts, killswitch panel, tab rows |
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

## Panel review (2026-12-21)

ux-designer:
- B1 phone toolbar overflow -- applied (§1.5 two-row phone toolbar, as-of into `⋯`, audit at 390).
- B2 ladder values on a phone -- applied (§2.3 wrap, never ellipsised, bar not interactive).
- B3 tab content pushed below chart and facts on a phone -- applied (§2.3 phone order, sticky tab bar, disclosures).
- A4 directive name `sbIfAdmin`; viewer killswitch view -- applied (§1.6; Risk killswitch figure for all roles).
- A5 per-status visible button -- applied (one rule: first non-destructive action).
- A6 History tab would be new content -- applied (dropped; trade detail tabs Why and Journal).
- A7 Overview specs split into facts-column specs -- applied (specs-rewritten table).
- A8 More menu shifts the tab row, keyboard -- applied (More is the sixth slot and takes the tab's name).
- A9 `⋯` target, name, page.ts doc -- applied (§1.1).
- A10 drawer at 1023/1024 -- applied (audit set unchanged; split floor stated in §1.4).
- A11 mixed whole-set and page figures -- applied (summary is count only).
- A12 phone rows, pagers, states for Release 2 -- applied (Calendar phone row, pagers and states line in §4).

senior-engineer:
- B1 Win/Loss/Long/Short use `outcome` and `direction`, not `status` -- applied (§2.2, §4).
- B2 Avg confidence does not exist on Analytics -- applied (moves to the Open positions head; Payoff named as shown).
- B3 specs to rewrite not enumerated -- applied (table in §4).
- A4 slot mapping, `secondaryFromTablet` -- applied (§1.1).
- A5 trades list is server-paged -- applied (count only, decided in the spec).
- A6 `LEGACY_TABS` and default tab -- applied (§2.3).
- A7 Tuning visibility and More deep links -- applied (§2.4).
- A8 `write-calls.ts` and null role -- applied (§1.6).
- A9 budget measurement method; dead `secondaryFromTablet` -- applied (§1.1).
- A10 phone figure mechanism -- applied (§1.2 `phone` flag, CSS class).

veteran-trader:
- B1 killswitch state visible to everyone -- applied in part: v277 §3.2 already makes an engaged or unknown
  killswitch the rank-1 status and a banner on every route; this spec keeps a Killswitch figure on Risk for every
  role, outside the async wrapper.
- B2 plan expiry and time exit not on the page -- applied (ladder row carries Expires and "time exit in Nd"; plan
  facts keep the expiry line). Both exist today; the finding caught that dropping the tile strip would lose them.
- A3 killswitch vs "destructive never visible" -- applied (explicit exception, confirms unchanged).
- A4 resting orders on the Dashboard; printed levels -- applied ("N open · M resting" in the panel head; printed
  levels are v277 §2.4's and restated).
- A5 Realised today -- applied (always visible; Today stays the default).
- A6 per-quote age on the ladder and rows -- applied (Live R takes v277's `stalePrice` cue).
- A7 partial fills on the ladder -- applied (remaining size after TP1 on the ladder; partials stay in the Position card).
- A8 Plan card above the chart on a phone -- applied (§2.3 phone order).
- A9 bulk close off touch gesture paths -- applied (§1.1).
- A10 page-only net R -- applied (removed).
- A11 heat cap vs 2% per-trade cap -- applied (Open risk labelled as book heat against the heat cap).
