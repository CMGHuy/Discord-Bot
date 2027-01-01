# v283 — Analytics: seven tabs, better charts, and a Tickers tab

**Version:** ui 1.66.1 · bot 2.26.4
**Bump:** ui minor · bot none — ui: Analytics goes from ten tabs to seven, gains a Tickers tab and redraws most charts; read-only admin API additions; no alert, plan or trade changes.
**Edge:** none (integrity) — shows the closed book more clearly; nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, quant-researcher, financial-advisor
**Status:** design approved by the partner 2027-01-01 from the mockup; written on Opus.

**Mockup:** [v283-mockups/1-analytics-tabs.html](v283-mockups/1-analytics-tabs.html), with a width switch for
phone, tablet and desktop. **Every figure in it is invented** (this repository is public). It is the
reference for layout and chart form. Where it and this text differ, this text wins.

## Why

The partner asked for Analytics to be consolidated, with more statistics, clearer and more meaningful
charts, and a view of the best-performing tickers so far. Asked what the page is for, they chose two
purposes together: **deciding what to change** and **seeing how the bot is doing**.

What stands in the way today:

- Ten tabs, several answering the same question (Attribution and Edge; Execution, Partials, Cancels and
  23h vs RTH).
- Ticker performance is the last entry of a "Group by" menu at the bottom of Attribution, and
  `view_bodies._rates` blanks the average and win rate of any group under `MIN_CELL_N` = 20 trades. On
  2027-01-01 that left 56 of 89 tickers without them.
- Chart forms that hide the answer: exit efficiency puts nearly every trade in one bar because one outlier
  stretches the bins; hold time draws every trade as a dot; exit reasons show how often, not how much R;
  the strategy × horizon grid is mostly empty at ten horizons; calibration draws a win rate per score as a
  histogram.
- `exit_quality_body` cuts `hold_points` at 2,000 trades. The main book held 1,894 on 2027-01-01, so the
  hold chart is about to drop trades without saying so.

## Decisions

| Question | Decision | By |
|---|---|---|
| Purpose | Results first, diagnosis second, on one page | partner |
| Ranking of tickers | Total R, with average R, win rate and trade count beside it; sortable | partner |
| Structure | Group tabs by the question they answer (approach A below) | partner |
| Look | The second mockup pass: one large lead chart per tab, quieter panels below | partner |
| The two data faults (§ Out of scope) | Fixed separately, not here | partner |
| Overview leads with a large figure | Yes; this replaces v278's "no hero on Analytics" (V278-21) for this tab only | partner, through the mockup |
| Horizon bands | Four: 2–4 weeks, 2–3 months, 4–6 months, 7–9 months | Claude |
| Small samples | Shown and marked, on Tickers only. Every other view keeps the 20-trade floor | Claude |
| Rolling window | 100 closed trades on this page, up from 50, because 50 is mostly noise | Claude |

## Approaches considered

- **A. Group tabs by question (chosen).** Each tab has one job and overlapping charts merge. Most work, and
  it changes the tab row v278 sets.
- **B. Keep ten tabs and add Tickers.** Quickest and lowest risk, but eleven tabs and nothing consolidated.
- **C. One long page with a jump menu.** Everything in one place, but slow to scan on a phone and it loads
  every block at once.

## Start gate

**Implementation and the plan both wait for v278 release 1 to merge** (V278-19 to V278-22 rewrite the same
files). v283 builds on its page frame, `sb-tab-bar` More menu, filter bar and 12-column grid, and on
v277's tokens, type and motion. It changes none of them. The plan re-reads those files as merged.

## 1. Tabs, views and old links

| Tab (`?tab=`) | Question | Views (`?view=`) | Holds what was in |
|---|---|---|---|
| Overview (`overview`) | How is it doing? | none | Overview |
| Tickers (`tickers`) | Which names pay? | none | new |
| Edge (`edge`) | Which setups pay? | `pays` (default) What pays, `still` Still working? | Attribution, Edge |
| Execution (`execution`) | Do exits keep the gain? | `exits` (default) Exits, `runner` Runner, `cancelled` Cancelled, `rth` 23h vs regular | Execution, Partials, Cancels, 23h vs RTH |
| Benchmark (`benchmark`) | Is it better than an index? | none | Benchmark, unchanged |
| More: Pipeline, Tuning | | none | unchanged; Tuning stays admin-only |

- The views are an `sb-segmented` control at the top of the tab, in the URL as `?view=`. The default view
  writes no parameter. An unknown view falls back to the default.
- **Old links keep working**, each with a test: `?tab=attribution` → Edge, What pays; `?tab=partials` →
  Execution, Runner; `?tab=cancels` (and the `/cancels` and `/trades/cancels` redirects) → Execution,
  Cancelled; `?tab=rth-cf` → Execution, 23h vs regular. `LEGACY_TABS` keeps its current entries.
- Opening a tab or view loads only what it shows, as now.
- Filters keep their state across tabs and views. Cancelled and 23h vs regular ignore the filters, as today,
  so the filter bar is hidden on those two views.

## 2. Overview

In order. Desktop grid spans in brackets; below 1024 everything is one column.

1. **Lead (12).** Left, 264px: the total result as the page's one large figure, one sentence, then Average per
   trade, Win rate, Profit factor, Max drawdown and Closed trades. Right: the **timeline**.
   - The timeline draws the running total, a light `--neg` wash between it and its highest point so far, and
     each month's result as a column beneath, all on **one shared time axis**. It marks the lowest point and
     labels the last value. This replaces the separate Equity, Drawdown and By month charts.
   - The sentence is chosen by rule, never free text: where the total stands, and the change since the last
     month that closed negative. With under two closed months it states only the total.
   - The fullscreen chart, `sb-pnl-basis` line, as-of line and "Compare with indexes" link stay.
2. **Tickers (6)** and **Strategies (6)**: the five that cost most and the five that earned most, back to
   back on one scale, each linking to its tab. With fewer than ten groups, no group appears on both sides.
3. **Is it getting better? (6)**: average R over the last 100 closed trades, green wash above zero, red below.
4. **How trades end (6)**: the existing R distribution, same bins, markers and captions, in thinner columns.
5. **Daily R** heatmap with its day panel, the **variance band**, then **All figures** (v278), unchanged. All
   figures also takes the Outcome panel's remaining figures. The Outcome bar goes: it counts a different book
   from everything around it and ignores the filters, which its own hint has to explain.

**Units.** The R / % / money switch drives the large figure and the running total. Month columns, tickers and
strategies follow it for R and money. There is no defined percent per ticker or strategy, so at % those stay
in R and their sub-line says so.

## 3. Tickers

1. A rule-built sentence: how many tickers are ahead, and what the best and worst five added and cost.
2. **Skyline (12)**: one column per ticker, best to worst by total R. Columns under 20 trades are faded, and
   the sub-line says so. The first and last are named; hover, tap or focus names any other.
3. **Best tickers (6)** and **Worst tickers (6)**: eight rows each with ticker, a small running-total line,
   total R, average R and trades. The ticker opens its existing detail page.
4. **Skill or luck? (12)**: average R against number of trades. The band shows where about 95% of tickers
   would fall **if every ticker were equally good** (§6). Tickers outside it are coloured and named. The
   sub-line gives three facts: how many would fall outside by chance, how many do, and that one ticker's
   record alone is no reason to drop or favour it.
5. **All tickers**: a standard `sb-data-table` with the normal pager, sortable by every column: ticker, total R,
   average R, win rate, trades, long R, short R, last close, evidence. Evidence reads "Very few trades" (under
   5), "Few trades" (5 to 19) or "20 or more". Phone rows use the declared `compact` slots: ticker, total R and
   trades on line 1.

No colour or wording on this tab may read as advice to buy, drop or favour a ticker.

## 4. Edge

**What pays**

1. **Where the money comes from (12)**: the twelve most traded strategies by four horizon bands. Each cell
   holds average R, coloured from `--neg` to `--pos` around zero; a cell under 20 trades is empty. Total R per
   strategy runs down the right as a bar and figure, and an "All strategies" row closes the grid. It replaces
   Contribution, Strategy × horizon, By horizon and the sample-size dot plot.
2. **Does a higher score mean a better trade? (6)**: average R by quality-score band of ten, with its likely
   range. It replaces Calibration deciles. The score is 0 to 100 and **not a predicted win rate**, so no
   "perfect" diagonal is drawn. It follows the filters, unlike today's all-time panel.
3. **Do more methods agreeing on the target help? (6)**: average R by `confluence`, which counts a trade's
   `target_sources`. The title says target, because these methods placed the target, not the entry.
4. **Day closed (6)** and **Long and short (6)**: the same form.
5. One line under these four explains the mark: the dot is the average, the bar its likely range, and a bar
   that crosses zero could be luck.
6. **Full breakdown (12)**: today's table with its Group by menu and measure switch, all thirteen groupings,
   `MIN_CELL_N` floor and the followed-versus-paper caption.

**Still working?**

1. Average R and win rate over the last 100 closed trades (6 + 6), average R first (v278's partner decision).
2. The six most traded strategies as running totals on one shared scale (12).
3. **Live loss watch** and **Win-rate drift**, unchanged, with their notes.

## 5. Execution

**Exits**

1. **How the result adds up (12)**: a waterfall of total R by how trades closed, gains first, ending at the net
   result. Labels in plain words: Second target, Protected stop, First target, Ran out of time, Stop loss,
   Closed near zero, Signal reversed, Not recorded. A reason worth less than 3% of the largest joins "Other
   gains" or "Other losses", but **Not recorded is always its own step**, with its trade count stated below.
   The steps must sum to the net result shown. Vertical from 1024, horizontal below.
2. **How long trades were held (12)**: winners above and losers below one axis, as a share of each side, in
   steps that double from 4 minutes. Each side's median is marked. It is computed over every scoped trade, so
   the 2,000 cap goes.
3. **How much of the move winners kept (6)**: ten fixed bins from 0 to 100%. Values outside are counted in the
   end bins and the caption says how many. Same trusted entries and exclusion caption as today.
4. **How far losers were ahead first (6)**: losing trades by the best profit they showed, with the count that
   was at least 1R ahead. Trusted entries only.
5. Execution verdict figures, **Overrides vs engine**, and Journal, unchanged.

**Runner**: a sentence comparing holding on with closing everything at the first target; a **flow** from filled,
to first target reached or not, to final ending, each ending carrying its R against closing everything; then
today's Partials figures and remaining panels (runner endings with their ranges, TP2 ladder, split what-if,
giveback, hold times, breakdown). Trades with no final ending are counted in the sub-line, never dropped. The
flow replaces the funnel and "Does the runner pay?".

**Cancelled** and **23h vs regular** move in as they are. The 23h verdict stays pending until its registered
100 trades, and nothing here words it as a conclusion.

## 6. Statistics

The server computes every figure; the browser only draws. All results are deterministic for the same book.

- **Likely range of an average** (§4): the 95% percentile interval of mean R from the repo's week-clustered
  bootstrap (`core/backtesting/instrument/stats.py`), because trades in the same week move together. Under 20
  trades, or under 8 distinct weeks, the range is not drawn and the hint says why. The mockup used a simpler
  estimate; do not copy it.
- **Luck band** (§3): for each trade count, the 2.5 and 97.5 percentiles of the mean of that many R results
  drawn at random from the same filtered book, with a fixed seed. It keeps the book's skew, which a normal
  curve would not. It assumes trades are independent, so the real band is somewhat wider; the hint says so.
- These describe past results. They are not acceptance tests, feed no gate and never word a group as
  "proven". Anything they suggest goes through the normal screen and pre-registration.
- A trade with no computable R counts in the trade total and adds nothing to R, as `_dimension_row` does now.
- Win rate keeps the app's definition: wins ÷ (wins + losses).

## 7. API and data

Read-only additions under `/api/v1/analytics/`, taking the existing scope parameters and behaviour
(`BookScope`, ETag, `single_flight`, `read_scope`, prebuilt views). Names are the plan's to settle.

- **Tickers**: one row per ticker with trades, wins, losses, total R, total P&L, average R, win rate, long R,
  short R, last close and the running total by closing day; plus the luck band by trade count. Average and win
  rate are **not** blanked under 20 trades here, and each row carries its evidence level. `by-dimension` keeps
  its floor, so no other reader changes.
- **Edge**: the strategy × band grid with its totals, and the four likely-range groups.
- **Exit quality**: adds the hold-time, move-kept and losers-ahead bins. `hold_points` and the old efficiency
  bins go once nothing reads them.
- **Performance**: adds R and P&L per month, and the 100-trade rolling series. Check other readers of the
  50-trade series (`snapshots.py` builds its own) before changing it.
- Each new view loads the closed trades once. The default view of each is prebuilt by the refresher like its
  neighbours and stays within v281's production memory budget.
- No schema change and no migration.

## 8. Look and behaviour

- **One lead chart per tab, drawn on the page ground without a box.** Supporting panels keep the v277 panel.
- v277 tokens only. `--pos` and `--neg` mean gain and loss here, always with a sign or position as well, so
  colour is never the only cue. Neutral series use ink. Amber stays interactive.
- Reuse `ui/` charts where the form exists (`sb-time-series`, `sb-waterfall`, `sb-histogram`, `sb-heat-grid`,
  `sb-sparkline`, `sb-scatter`). Add shared components in `ui/` for the timeline, back-to-back bars,
  skyline, likely-range plot, mirrored histogram and flow, each with a gallery entry.
- Every chart has a unit in words, round ticks drawn at the box's own width, a tooltip on hover, tap and
  keyboard focus, and a table or labelled equivalent for screen readers. Text is never under 12.5px and touch
  targets are at least 44px. Dense charts (skyline, scatter) select the nearest mark, not an exact hit.
- Labels never overlap or leave the chart; when two collide, the less important one is dropped and stays in
  the tooltip. Long strategy names wrap or shorten with the full name in the tooltip.
- Nothing scrolls the page sideways at 390, 768 or 1440. Motion is v277's single 700ms chart draw.
- Each panel keeps its own loading, error with retry, and empty state. An empty filter result never renders as
  zeros, and a filter change keeps the old chart visible until the new one arrives.
- Both themes, Trading desk and Dark blue.

## 9. Testing and acceptance

- Backend: unit tests for every new figure with empty, one-trade, all-loss, missing-R and over-2,000-trade
  books; the waterfall steps sum to the net; both resampling results are pinned by seed; `by-dimension` is
  byte-identical to before.
- Frontend: specs for each new component and tab, including every old link in §1, the viewer without Tuning,
  and each empty, loading and error state. Tests of removed panels are deleted or rewritten, never skipped.
- `ROUTES` in `layout-audit-lib.mjs`, the command palette entries and the audit's equity selectors follow the
  new tabs and views. The layout audit exits 0 at 390, 640, 768, 1023, 1024 and 1440 in both themes.
- The guide chapters whose `sources:` this touches are updated (`scripts/dev/guide_sources.py`).
- **Done means:** the partner can name the best and worst tickers, and how much evidence stands behind each,
  from the Tickers tab without opening a menu; and no information from the ten old tabs is lost except the
  panels this spec names as replaced or removed.

## Out of scope

- **Missing exit reasons.** On 2027-01-01, 610 of 1,894 closes fell into `other`, so "Not recorded" will be a
  large step. Separate fix.
- **The 23h vs RTH "Not filled" group.** It held 138 of 153 pairs, 127 of which the same payload counts as
  filled live, so the label looks wrong. Not traced yet. Separate fix.
- Sector breakdown: no sector is stored on a trade.
- Any change to scoring, strategies, the watchlist, sizing or exits because of what these charts show.
- Discord reports and the Dashboard.

## Risks

| Risk | Answer |
|---|---|
| A ticker ranking invites chasing past winners | Trade counts, evidence level, the luck band and the plain caveat sit beside it |
| v278 lands differently from its plan | The start gate: this plan is written against merged code |
| Edge and Execution become long scrolls | Views split them, and each leads with one chart |
| New computation slows the page or the VM | One trade load per request, prebuilt defaults, no per-trade payloads |

## Left to the plan

Component and endpoint names, the split between extending and adding components, task order and releases.
A sensible first release is the tab structure with Tickers; Edge, Execution and Overview can follow.
