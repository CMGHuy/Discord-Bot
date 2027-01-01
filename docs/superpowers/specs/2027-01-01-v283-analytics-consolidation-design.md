# v283 — Analytics: seven tabs, better charts, and a Tickers tab

**Version:** ui 1.66.1 · bot 2.26.4
**Bump:** ui minor · bot none — ui: Analytics goes from ten tabs to seven, gains a Tickers tab and redraws most charts; read-only admin API additions; no alert, plan or trade changes.
**Edge:** none (integrity) — shows the closed book more clearly; nothing scanned, alerted, sized or traded changes
**Screen:** exempt (integrity)
**Panel:** ux-designer, quant-researcher, financial-advisor
**Status:** design approved by the partner 2027-01-01 from the mockup; written on Opus; builder check and panel findings applied the same day.

**Mockup:** [v283-mockups/1-analytics-tabs.html](v283-mockups/1-analytics-tabs.html), with a width switch for
phone, tablet and desktop. **Every figure in it is invented** (this repository is public). It is the
reference for layout and chart form. Where it and this text differ, this text wins: the review changed wording,
caveats, counts and phone forms after the mockup was approved, and the mockup was not redrawn.

## Why

The partner asked for Analytics to be consolidated, with more statistics, clearer and more meaningful
charts, and a view of the best-performing tickers so far. Asked what the page is for, they chose two
purposes together: **deciding what to change** and **seeing how the bot is doing**.

What stands in the way today:

- Ten tabs, several answering the same question (Attribution and Edge; Execution, Partials, Cancels and
  23h vs RTH).
- Ticker performance is the last entry of a "Group by" menu at the bottom of Attribution, and
  `view_bodies._rates` blanks the average and win rate of any group under `MIN_CELL_N` = 20 trades. On
  2027-01-01 that left 56 of 89 tickers without them (production, main ledger, all time, no filters;
  `by-dimension?dim=ticker`).
- Chart forms that hide the answer: exit efficiency puts nearly every trade in one bar because one outlier
  stretches the bins; hold time draws every trade as a dot; exit reasons show how often, not how much R;
  the strategy × horizon grid is mostly empty at ten horizons; calibration draws a win rate per score as a
  histogram.
- `exit_quality_body` cuts `hold_points` at 2,000 trades. The same scope held 1,894 closed trades, so the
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
| Small samples | Ticker and strategy rankings show them with their trade count and a mark; cells, averages and ranges elsewhere keep the 20-trade floor | Claude |
| Unit switch | Drives Overview only, as in practice today; hidden on every other tab, which reads in R | Claude |
| Exits with no clear cause | One step named "Reason unclear", with its make-up stated | Claude |
| Rolling window | 100 closed trades on this page, up from 50, for a steadier line; still noisy, so it carries a caveat | Claude |

## Approaches considered

- **A. Group tabs by question (chosen).** Each tab has one job and overlapping charts merge. Most work, and
  it changes the tab row v278 sets.
- **B. Keep ten tabs and add Tickers.** Quickest and lowest risk, but eleven tabs and nothing consolidated.
- **C. One long page with a jump menu.** Everything in one place, but slow to scan on a phone and it loads
  every block at once.

## Start gate

**Implementation waits for v278 release 1 to merge** (V278-19 to V278-22 rewrite the same files). The plan is
written before that (partner, 2027-01-01) against v278's planned interfaces: it lists each one it relies on with a
check command, and its first task re-checks them on merged code before anything is built. v283 builds on its page frame, `sb-tab-bar` More menu, filter bar and 12-column grid, and on
v277's tokens, type and motion. It changes none of them.

## 1. Tabs, views and old links

| Tab (`?tab=`) | Question | Views (`?view=`) | Holds what was in |
|---|---|---|---|
| Overview (`overview`) | How has it done so far? | none | Overview |
| Tickers (`tickers`) | Which names have paid so far? | none | new |
| Edge (`edge`) | Which setups have paid so far? | `pays` (default) What pays, `still` Still working? | Attribution, Edge |
| Execution (`execution`) | Did exits keep the gain? | `exits` (default) Exits, `runner` Runner, `cancelled` Cancelled, `rth` 23h vs regular | Execution, Partials, Cancels, 23h vs RTH |
| Benchmark (`benchmark`) | Did it beat an index? | none | Benchmark, unchanged |
| More: Pipeline, Tuning | | none | unchanged; Tuning stays admin-only |

- Order on the page: tab row, view switch, filter bar, content. The switch sits above the filters so it never
  moves when they hide. It is an `sb-segmented` control, not a second tab row, in the URL as `?view=`.
  Below 640 its four Execution options wrap two by two with full labels.
- The default view writes no parameter. An unknown view falls back to the default.
- **Old links keep working**, each with a test: `?tab=attribution` → Edge, What pays; `?tab=partials` →
  Execution, Runner; `?tab=cancels` (and the `/cancels` and `/trades/cancels` redirects) → Execution,
  Cancelled; `?tab=rth-cf` → Execution, 23h vs regular. `LEGACY_TABS` keeps its current entries.
- Opening a tab or view loads only what it shows, as now.
- Filters keep their state across tabs and views. Cancelled and 23h vs regular ignore the filters, as today,
  so the filter bar is hidden on those two views.

## 2. Overview

In order. Desktop grid spans in brackets; below 1024 everything is one column.

1. **Lead (12).** Left, 264px: the total result as the page's one large figure, **the caveat line directly under
   it** (§6), one sentence, then Average per trade, Win rate, Profit factor, Max drawdown, Longest losing streak
   and Closed trades. Max drawdown shows money beside R. Right: the **timeline**.
   - The timeline draws the running total, a light `--neg` wash between it and its highest point so far, and
     each month's result as a column beneath, all on **one shared time axis**. It marks the lowest point and
     labels the last value. This replaces the separate Equity, Drawdown and By month charts.
   - The sentence is built by rule, never free text: where the total stands, its distance below its highest
     point, and the result of the **last three closed calendar months whatever their sign**, with their trade
     count. The window is fixed so it cannot pick a flattering start. With fewer months it states only the total
     and the distance.
   - On a phone the sentence, Average per trade, Win rate, Max drawdown and Closed trades stay above the
     timeline; the other two move to All figures.
   - The fullscreen chart, `sb-pnl-basis` line, as-of line and "Compare with indexes" link stay.
2. **Tickers (6)** and **Strategies (6)**: the five that cost most and the five that earned most, back to
   back on one scale, each row with its trade count and "Few trades" under 20, each panel linking to its tab.
   With fewer than ten groups, no group appears on both sides. Strategy names carry their badge tier (§6). On a
   phone "Earned most" stacks above "Cost most" on the same scale, and names wrap to two lines.
3. **Is it getting better? (6)**: average R over the last 100 closed trades, green wash above zero, red below.
   The line starts at the 100th trade; before that the panel says how many more are needed. Its sub-line says
   that swings of this size also happen by chance.
4. **How trades ended (6)**: the existing R distribution, same bins, markers and captions, in thinner columns.
5. **Daily R** heatmap with its day panel, the **variance band**, then **All figures** (v278), unchanged. All
   figures also takes the Outcome panel's remaining figures. The Outcome bar goes: it counts a different book
   from everything around it and ignores the filters, which its own hint has to explain.

**Units.** The R / % / money switch drives the large figure, the running total and the month columns. At % the
months show today's compounded monthly return (`metrics.calendar_returns`). Average per trade and Max drawdown
keep today's tile rules. Tickers and strategies have no defined percent: they follow the switch for R and
money, and at % stay in R and say so. Each part of the timeline names its own unit.

## 3. Tickers

1. A rule-built sentence: how many tickers are ahead, and what the best and worst five added and cost, in the
   past tense, with the caveat line (§6) under it.
2. **Skyline (12)**: one column per ticker, best to worst by total R. Columns under 20 trades are faded, and
   the sub-line says so. The first and last are named; hover, tap or focus names any other. On a phone the
   columns thin to fit the width and never scroll.
3. **Best tickers (6)** and **Worst tickers (6)**: eight rows each with ticker, a small running-total line,
   total R, average R and trades, with "Few trades" under 20. The ticker opens its existing detail page. With
   fewer than 16 tickers, no ticker appears on both boards.
4. **Skill or luck? (12)**: average R against the number of trades with a computable R. The band shows the
   range of results luck alone would give if every ticker were equally good (§6). Tickers outside it are
   coloured and named. The sub-line says how many fall outside, **at least** how many would by chance, that the
   true chance count is higher because trades in the same week move together, and that one ticker's record
   alone is no reason to drop or favour it.
5. **All tickers**: a standard `sb-data-table` with the normal pager, sortable by every column: ticker, total R,
   average R, win rate, trades, long R, short R, last close, evidence. Evidence reads "Very few trades" (under
   5), "Few trades" (5 to 19) or "20 or more". Phone rows use the declared `compact` slots: ticker, total R and
   trades on line 1.

The tab is in R only. No colour or wording here, or in Overview's rankings, may read as advice to buy, drop or
favour a ticker.

## 4. Edge

**What pays**

1. **Where the result came from (12)**: the twelve most traded strategies by four horizon bands. Each cell
   holds average R with its trade count, coloured from `--neg` to `--pos` around zero. Under 20 trades it is
   uncoloured and shows only the count, as today's grid does; no trades is a dash. Total R per strategy runs
   down the right as a bar and figure and **includes its withheld cells**. Two rows close the grid: "All other
   strategies" and "All strategies", the whole filtered book. Trades with a horizon outside the bands (`1w`) or
   none are in the totals and counted in the sub-line, so the counts reconcile. It replaces Contribution,
   Strategy × horizon, By horizon and the sample-size dot plot. On a phone the band headers shorten, and total R
   moves under the strategy name.
2. **Did a higher score mean a better trade? (6)**: average R by quality-score band of ten, with its likely
   range. It replaces Calibration deciles. The score is 0 to 100 and **not a predicted win rate**, so no
   "perfect" diagonal is drawn. It follows the filters, unlike today's all-time panel.
3. **Did more methods agreeing on the target help? (6)**: average R by `confluence`, which counts a trade's
   `target_sources`. The title says target, because these methods placed the target, not the entry.
4. **Day closed (6)** and **Long and short (6)**: the same form.
5. One note under these four explains the mark: the dot is the average and the bar its likely range; a bar
   crossing zero shows no clear gain or loss; overlapping bars show no clear difference between groups. It
   states how many ranges are shown and that about one in twenty misses by chance alone.
6. **Full breakdown (12)**: today's table with its Group by menu and measure switch, all thirteen groupings,
   `MIN_CELL_N` floor and the followed-versus-paper caption.

**Still working?**

1. Average R over the last 100 closed trades, then win rate over the last 100 trades that won or lost (6 + 6),
   average R first (v278's partner decision). Each title states its own window; both start at the 100th such trade, as in §2.
2. The six most traded strategies as running totals on one shared scale (12), with their tiers.
3. **Live loss watch** and **Win-rate drift**, unchanged, with their notes.

## 5. Execution

**Exits**

1. **How the result adds up (12)**: a waterfall of total R by how trades closed, gains first, ending at the net
   result. Labels in plain words: Second target, Trailing stop, Protected stop, First target, Ran out of time,
   Stop loss, Closed near zero, Signal reversed, Reason unclear. A reason worth less than 3% of the largest
   joins "Other gains" or "Other losses", but **Reason unclear is always its own step**. It is the `other`
   bucket, which mixes closes with no reason saved and closes whose saved reason the code does not map, so the
   line below it splits the count into those two and never calls them all unrecorded. The steps must sum to the
   net result shown. Vertical from 1024, horizontal below.
2. **How long trades were held (12)**: winners above and losers below one axis, as a share of each side, in
   steps that double from 4 minutes. Each side's median is marked. It is computed over every scoped trade, so
   the 2,000 cap goes.
3. **How much of the move winners kept (6)**: ten fixed bins from 0 to 100%. Values outside are counted in the
   end bins and the caption says how many. Same trusted entries and exclusion caption as today.
4. **How far losers were ahead first (6)**: losing trades by the best profit they showed. Trusted entries only,
   with the count and the exclusion caption. The sub-line gives both sides: of **all** trusted trades that
   reached 1R, how many went on to win and how many to lose. Losers alone would suggest an earlier exit without
   showing the winners it would cut.
5. Execution verdict figures, **Overrides vs engine**, and Journal, unchanged.

**Runner**

- A sentence comparing holding on with closing everything at the first target. It names its population and N
  ("Over N trades whose remainder has closed"), says the alternative is simulated, and gives the likely range of
  the average difference. A range that crosses zero reads "no clear difference".
- A **flow** from filled, to first target reached or not, to final ending, each ending carrying its R against
  closing everything. Trades still open before the first target are their own branch, never "did not reach it".
  Trades with no mapped final ending are counted in the sub-line, never dropped. The sub-line says an ending is
  known only afterwards, so a single branch is no basis for a rule. On a phone the flow runs top to bottom, and
  thin endings keep a minimum label height so their text never collides.
- Then today's Partials figures and remaining panels (runner endings with their ranges, TP2 ladder, split
  what-if, giveback, hold times, breakdown). The flow replaces the funnel and "Does the runner pay?".
- This view filters dates by **fill** day, Exits by close day. Both keep that, and the view says so.

**Cancelled** and **23h vs regular** move in as they are. The 23h verdict stays pending until its registered
100 trades, and nothing here words it as a conclusion.

## 6. Statistics and wording

The server computes every figure; the browser only draws. Inputs to any resampling are put in a canonical order
first, as `calibration._canonical` does, so results are the same for the same book.

- **Caveat.** `PERFORMANCE_CAVEAT` ("Paper trades (simulated fills), gross of commissions and slippage,
  pre-tax.") is **visible text** under the lead of Overview, Tickers, both Edge views, Exits and Runner, and is
  in the hint of every new panel that shows a result.
- **Likely range of an average** (§4, Runner): the 95% percentile interval of the mean from the repo's
  week-clustered bootstrap (`core/backtesting/instrument/stats.py`), because trades in the same week move
  together. Weeks are **entry** weeks by `calibration.berlin_entry_date`. Trades with no entry date or no
  computable R are left out and counted in the hint. At least 20 usable trades are needed. From 20 distinct weeks
  (`variance_band.MIN_WEEKS`) the range is drawn normally; from 8 to 19 it is drawn lighter and called rough,
  since a book this young would otherwise show almost none; under 8 it is not drawn and the hint says why. The
  variance band clusters by close week, so its range can differ slightly. The mockup used a simpler estimate; do
  not copy it.
- **Luck band** (§3): for each trade count, the 2.5 and 97.5 percentiles of the mean of that many R results
  drawn at random from the same filtered book, with a fixed seed. It keeps the book's skew. It treats trades as
  independent, so the real band is wider and the wording says "at least".
- **Chance count** (§3): the sum over tickers of the simulated share strictly outside the band at that ticker's
  own count, not 5% of tickers. "Outside" means strictly outside for both counts.
- **Badge tier.** Every strategy named in a ranking, grid or running total shows its registry tier where it has
  one, so a weak or unvalidated strategy never reads as validated.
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
  targets are at least 44px. The skyline, scatter, timeline and mirrored histogram select the nearest mark, not
  an exact hit, and are one tab stop each, moved through with the arrow keys. Grid cells, board rows and
  back-to-back rows are at least 44px high on phone and tablet.
- Labels never overlap or leave the chart; when two collide, the less important one is dropped and stays in
  the tooltip. Long strategy names wrap or shorten with the full name in the tooltip.
- Nothing scrolls the page sideways at 390, 768 or 1440. Motion is v277's single 700ms chart draw.
- Each panel keeps its own loading, error with retry, and empty state. An empty filter result never renders as
  zeros and says to widen the filters; a one-sided result (no losers, no winners) says so in the empty half; and a filter change keeps the old chart visible until the new one arrives.
- Both themes, Trading desk and Dark blue.

## 9. Testing and acceptance

- Backend: unit tests for every new figure with empty, one-trade, all-loss, missing-R and over-2,000-trade
  books; the waterfall steps sum to the net; grid counts sum to the scoped total; both resampling results are pinned by seed; `by-dimension` is
  byte-identical to before.
- Frontend: specs for each new component and tab, including every old link in §1, the viewer without Tuning,
  the visible caveat on every view §6 names, and each empty, loading and error state. Tests of removed panels are deleted or rewritten, never skipped.
- `ROUTES` in `layout-audit-lib.mjs`, the command palette entries and the audit's equity selectors follow the
  new tabs and views. The layout audit exits 0 at 390, 640, 768, 1023, 1024 and 1440 in both themes.
- The guide chapters whose `sources:` this touches are updated (`scripts/dev/guide_sources.py`).
- **Done means:** the partner can name the best and worst tickers, and how much evidence stands behind each,
  from the Tickers tab without opening a menu; and no information from the ten old tabs is lost except the
  panels this spec names as replaced or removed.

## Out of scope

- **Unclear exit reasons.** On 2027-01-01, 610 of 1,894 closes (scope as in Why; `exit-quality`) fell into
  `other`: 271 with no reason saved, and 339 with one the code does not map (296 `auto (price monitor)`, 33
  manual, 7 `tp1_runner_trail`, 3 `auto (near-tp timeout)`). "Reason unclear" will be a large step until the
  separate fix, and shrinks by itself after it. v283 does not change `exit_reason_bucket`.
- **The 23h vs RTH "Not filled" group.** On 2027-01-01 it held 138 of 153 pairs (`rth-cf`, unscoped), 127 of which the same payload counts as
  filled live, so the label looks wrong. Not traced yet. Separate fix.
- Sector breakdown: no sector is stored on a trade.
- Any change to scoring, strategies, the watchlist, sizing or exits because of what these charts show.
- Discord reports and the Dashboard.

## Risks

| Risk | Answer |
|---|---|
| A ticker ranking invites chasing past winners | Trade counts, evidence level, the luck band, the caveat and the no-advice line sit beside it |
| v278 lands differently from its plan | The plan's v278 assumptions table, re-checked by its first task before anything is built |
| Edge and Execution become long scrolls | Views split them, and each leads with one chart |
| New computation slows the page or the VM | One trade load per request, prebuilt defaults, no per-trade payloads |

## Left to the plan

Component and endpoint names, the split between extending and adding components, task order and releases.
A sensible first release is the tab structure with Tickers; Edge, Execution and Overview can follow.

## Panel review

2027-01-01, one seat at a time, plus a builder check. "Applied" points to the section that changed.

**BLOCKING**

- financial-advisor: no paper, cost or tax caveat required on the new lead figures and panels -- applied (§6, §9)
- financial-advisor: Tickers caveat missing from the text -- applied (§3, §6)

**ADVISORY**

- ux-designer: four-option switch does not fit at 390px -- applied (§1)
- ux-designer: order of switch and filter bar -- applied (§1)
- ux-designer: target sizes and keyboard stops on dense charts -- applied (§8)
- ux-designer: blank grid cells hide their count -- applied (§4)
- ux-designer, financial-advisor: small samples and trade counts in Overview's rankings and the boards -- applied (§2, §3)
- ux-designer: phone form of the back-to-back bars -- applied (§2)
- ux-designer: phone forms of grid, flow and skyline -- applied (§3, §4, §5)
- ux-designer: unit switch unclear at % and outside Overview -- applied (§2, §3, Decisions)
- ux-designer: which lead figures a phone shows -- applied (§2)
- ux-designer: overlap on the boards and one-sided empty states -- applied (§3, §8)
- quant-researcher: luck band ignores clustering -- applied as "at least" wording, not week blocks: blocks are undefined for a ticker with a handful of trades (§3, §6)
- quant-researcher: chance count undefined -- applied (§6)
- quant-researcher: many ranges at once, and zero is the wrong test between groups -- applied (§4)
- quant-researcher: 8-week floor has no basis -- applied: 20 weeks normal, 8 to 19 marked rough (§6)
- quant-researcher: bootstrap week, exclusions and order -- applied (§6)
- quant-researcher: rolling series start early and use two windows -- applied (§2, §4)
- quant-researcher: bands miss `1w` and unknown horizons -- applied (§4)
- quant-researcher: grid counts and ambiguous totals -- applied (§4)
- quant-researcher: losers-ahead view hides the winners it would cut -- applied (§5)
- quant-researcher, financial-advisor: Runner sentence lacks population, N and range -- applied (§5)
- quant-researcher, financial-advisor: lead sentence picks a flattering start -- applied (§2)
- quant-researcher: counts without scope or source -- applied (Why, Out of scope)
- financial-advisor: drawdown in money, and losing streak in the lead -- applied (§2)
- financial-advisor: wording suggests lasting earning power -- applied, except "Skill or luck?" keeps its title: it is a question from the approved mockup and its sub-line answers it (§1, §3, §4)
- financial-advisor: badge tier beside strategies -- applied (§6)

**Builder check**

- `other` is not "not recorded" -- applied (§5, Out of scope)
- unit switch -- applied, as above
- fill-day versus close-day filtering, and open trades in the Runner flow -- applied (§5)
