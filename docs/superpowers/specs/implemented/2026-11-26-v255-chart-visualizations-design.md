# v255 — Chart visualizations: read a trade in R, see drawdown, the R distribution and daily R at a glance

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, technical-analyst, financial-advisor

`Edge: none (integrity)`: the charts show the book; they change no rule.
`Bump: ui minor`: the trade chart and the Analytics overview look and read
differently. `Bump: bot patch`: two read-only analytics endpoints and two
price fields on the journal row (§3); no trader-facing behaviour change.

Panel choice: the Admin UI default swaps `staff-engineer` for
`technical-analyst`, who checks the trade-chart overlays against how a chart
reader expects them and against the stored excursion data.
`financial-advisor` checks how expectancy, drawdown and daily R are framed.

Last of four specs (v252 → v253 → v254 → **v255**). **Depends on v252**
(SCSS, layout audit), **v253** (reduced-motion block, value flash, stale
rule) and **v254** (the detail embeds §1.6's compact chart). Mockups:
`.superpowers/brainstorm/1313-1795703652/content/charts.html`.

## Why

The partner asked for "better visualizations on chart layout". What exists:

- `ui/chart/trade-chart.ts` (lightweight-charts 5.2) with candles, volume,
  plan lines with risk/reward bands (SR36), MACD/RSI panes (SR37), Keltner
  and volume profile (SR38), the strategy overlay (SR39), and primitives for
  boxes, lines, markers and legends. Used by `trades/why/plan-chart.ts`,
  `watchlist/ticker-detail.ts`, the gallery and the analytics overview.
- `ui/chart/time-series.ts`, `dashboard/panels/equity-candles.ts`, and
  about 15 hand-drawn SVG charts.
- Data served today:
  - `/analytics/equity-curve` points carry `cum_r`, `drawdown_r` and
    `cum_pnl`
  - trade rows carry `stop_loss` (the **working** stop, which trails once a
    plan is PARTIAL), `risk_stop` (the **original** stop the position was
    sized against), `banked_r` for the TP1 leg, and `r_realized`
  - journal rows carry `mfe_r` and `mae_r` (v228), closed trades only

The partner took all four proposals: trade-chart upgrades, equity with
drawdown, R distribution plus daily heatmap, and a common toolbar with
draw-in and a live price pill.

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | The trade chart speaks **R measured from the original risk stop** (`risk_stop`, falling back to `stop_loss` only when `risk_stop` is absent). Price stays the primary axis. | R from the working stop (a break-even stop would read 0R; R would disagree with `r_realized`) |
| D2 | MFE/MAE boxes are drawn from **prices the server serves** (`mfe_price`, `mae_price`), computed with the same stop `mfe_mae.py` used, so a box can never be mis-scaled in the browser. Closed trades only. | Inverting `mfe_r` client-side; recomputing excursion from candles |
| D3 | R distribution and daily R are **computed server-side** over the same scope as `/analytics/equity-curve`. | Paging the journal into the browser |
| D4 | Every aggregate shows **N, the ledger and its basis** ("realised, before tax; fees …") beside the number, plus a **small-N rule** (§2.4). | Bare numbers |
| D5 | On a phone, plan **price tags win**. R labels, box labels and marker text move into the info strip and the ruler. | Shrinking everything onto a 390px pane |

## 1. Trade chart

1. **R labels:** each plan price tag gets its R beside it (`0R`, `−1R`,
   `+2R`), measured from the original stop (D1). A trailed or break-even
   working stop is drawn as **its own line** with its true R (`BE 0R`,
   `TS +0.5R`), not relabelled −1R. No stop at all → no R labels anywhere.
2. **Fill markers with text:**
   - entry: `BUY 142.10` / `SELL …`
   - TP1 partial: labelled with **the leg's own R** (`TP1 ½ +2.0R`, from
     `banked_r`)
   - final exit: labelled with the runner leg's R plus the blended trade
     R, e.g. `EXIT +1.1R · trade +1.6R`, or `STOP −1R` / `GAP −1.4R`
   Labels avoid each other vertically.
3. **MFE/MAE boxes (closed trades only):**
   - a dashed mint box from entry to `mfe_price` and a coral box to
     `mae_price`, spanning entry to exit, labelled `MFE +1.4R` / `MAE −0.3R`
   - a zero value draws no box, and a null value draws nothing (never a
     zero-height box)
   - a gap-through-stop MAE box extends beyond the stop line and is not
     clipped
   - when `excursion_source` is daily bars, the label reads `MFE ≈ +1.4R
     (daily est.)`, because daily bars can include range before the fill or
     after the exit
   - **open trades draw no box**: nothing is stored for them, and D2 rules
     out recomputing
   - toolbar toggle, on by default for closed trades
4. **Crosshair info:**
   - **Desktop (fine pointer):** a card follows the crosshair and flips side
     at the edge. It shows the date, the hold day (`day 8 of hold`), OHLC,
     **R from entry** at the close, and distance to the next target in %.
   - **Touch:** the card is **not** drawn over the plot. The same fields
     fill a fixed **info strip above the price pane** (one or two lines,
     wrapping). Long-press on the plot shows the crosshair; dragging moves
     it; releasing leaves it until a tap elsewhere. A plain vertical swipe
     still scrolls the page.
5. **R-progress ruler:** a 14px bar under the chart from −1R (original stop)
   to the last target. A dot marks the current R (open trades) or the exit R
   (closed trades in the detail view), with tick labels at the plan levels.
   Beyond either end, the dot clamps to the edge with an overflow marker and
   its value (`◄ −1.4R`, `+4.2R ►`).
6. **Compact mode** (`[compact]="true"`): price pane, info strip and ruler
   only, with no indicator panes and no toolbar. It is used by v254's
   detail drawer and sheet.
7. **Phone (≤639):** the price tags stay on the axis. R labels, marker text
   and box labels are hidden on the plot and shown in the info strip
   (`E 142.10 0R · SL 137.80 −1R · TP1 150.40 +2R`) and on the ruler. Markers
   keep their arrows.

## 2. Analytics overview

### 2.1 Equity + underwater

- The equity curve in cumulative R, with a second pane below showing
  `drawdown_r` as a coral area down from 0. Hover is synced across both
  panes (`time-scale-sync.ts`).
- Header: `max DD −4.1R ($1,230 · 4.9%) · longest losing streak 6 · N=782
  · main ledger`. The dollar and percent figures come from `cum_pnl` and the
  same equity basis the dashboard uses. The plan states the conversion,
  which follows the 2% dollar-risk cap's sizing.
- When the latest point changes, it gets v253's halo, except under reduced
  motion.

### 2.2 R distribution

- A histogram of closed trades' `r_realized` in 0.5R bins from −2R to +4R.
  The outer bins are open-ended **and labelled with their counts**.
- Bars are coral for losses and mint for wins, and every bar's label carries
  its sign, so colour isn't the only cue.
- Markers for the **mean and the median**, labelled for example: `mean
  +0.21R · median −0.10R · N=782 · main ledger · realised, before tax;
  fees: modelled`. The plan's first task confirms whether `r_realized` is
  net of modelled fees (v243) and fixes the wording to match.
- A second mean, **excluding the single best trade**, is shown as `+0.17R
  without the top trade`. This exposes a tail-carried average.

### 2.3 Daily R heatmap

- **Framed as review, not a scoreboard.** No streak language, no large
  per-day totals. A day's value and its trade count `n` appear on
  hover/focus or in the tapped day's panel. The caption reads: "Realised R
  by close day. Open trades are not included; a close day is not the day
  the trade was taken."
- **Colour:** diverging mint/coral. Intensity is capped at the 95th
  percentile of |R|, **but only when there are ≥ 20 closing days**; below
  that, a fixed ±3R scale is used. A legend states the cap ("colour capped
  at ±2.4R"). Days with no closes use the base surface.
- **Desktop and tablet:** weeks run as columns, Mon–Fri as rows, with
  cells at least 28px. When the range doesn't fit, the grid scrolls
  sideways **inside its own container** (never the page), starting at
  the latest week.
- **Phone:** the grid turns: **weeks run down as rows** (Mon–Fri across,
  five cells of ≥ 44px on a 390px screen). The latest week is on top, and
  the grid scrolls vertically with the page. There is no sideways paging.
- Each day is a **button** (keyboard reachable, its `aria-label` e.g.
  "Fri 21 Nov, +2.4R, 3 trades"). Activating it opens a small day panel with
  that day's trades and a "Show these trades" link that filters the trades
  list.

### 2.4 Small-N, ledger and states (all three charts)

- **Ledger:** each chart reads the scope bar's ledger. **The default is the
  main ledger only**, and the ledger is named beside every aggregate. When
  the weak ledger is included, the header adds `includes weak-ledger
  trades (unvalidated)`.
- **Small N:** below 30 closed trades in scope, the mean/median markers and
  the "recovered in" text are greyed out. The header says "N=12, too few
  trades to judge". The bars and points still draw. This follows the
  variance-band panel's convention (`analytics/tabs/variance-band-panel.ts`).
- **Empty** (n=0): "No closed trades in this scope. Widen the dates or
  ledger." **Loading and error:** v253's shaped skeleton (`figure`) and
  error state with Retry.
- **Accessibility:** each chart has an accessible name and a one-line text
  summary (e.g. "Equity curve, N=782, max drawdown −4.1R"). The histogram
  and heatmap each get a visually hidden data table as their text
  alternative.

## 3. Endpoints and fields (bot patch)

Both endpoints are read-only, take the same scope query as
`/analytics/equity-curve`, and return `{scope, n, as_of, …}` like the other
`Scoped` payloads. Closed trades only, built on the journal store's closed
rows; no new table:

- `GET /analytics/r-histogram` → `bins: [{lo, hi, n}]`, `mean_r`,
  `median_r`, `mean_r_ex_top`, `n`.
- `GET /analytics/daily-r` → `days: [{date, r, n}]`, `as_of`, and
  `closing_days` (which drives the cap rule in §2.3).

Journal rows gain `mfe_price` and `mae_price`, computed in
`swingbot/core/analytics/mfe_mae.py` from the same entry, stop and R it
already uses. A row with null R gives null prices. **Backfill (partner ruling 2026-11-29):** a one-off data migration fills `mfe_price`/`mae_price` on every stored journal row from its stored excursion R and original stop, so pre-v255 closed trades get the box too; `excursion_upgrade` rewrites both fields with the rest.

If v250's prebuilt-views work has landed, the endpoints read from its cache
like their siblings.

## 4. Common toolbar, draw-in, live pill

- **Toolbar** (`sb-chart-toolbar`): the same on every full-size chart.
  - Range pills (where the chart has ranges), overlay toggles (Plan,
    MFE/MAE, RSI, MACD, Keltner, VP; remembered per chart via
    `chart-prefs.ts`) and fullscreen ⤢.
  - **Below 640px:** range pills and fullscreen stay visible; the overlay
    toggles collapse into one `Layers` button that opens a menu. The bar is
    therefore always a single row. Touch targets are 44px.
- **Fullscreen:** on ≥640px, an overlay covering the viewport. On a phone,
  a full-height sheet **stacked above** any open v254 detail sheet. Back or
  ✕ closes only the fullscreen and returns to the detail; the detail keeps
  its scroll and selection.
- **Draw-in:** lines and areas draw in once on first load (v168's
  `sb-draw-in`); never on refresh, and **skipped under
  `prefers-reduced-motion`**.
- **Live price pill:** the last-price tag on live charts becomes a pill
  with text and arrow, `151.02 ▲` / `151.02 ▼`. It flashes mint or coral on
  each tick (v253's value flash; colour only, so it stays under reduced motion -- partner ruling 2026-11-29). It shows
  amber `STALE 3m` per v253's session-aware stale rule, and `CLOSED` when
  the market is closed.

## Tests

- **R basis:** labels from `risk_stop`, falling back to `stop_loss`; a
  break-even working stop is drawn as its own `BE 0R` line; long and short;
  no labels when there is no stop.
- **Markers:** the TP1 label uses `banked_r`; the exit shows leg plus
  blended R; gap exits.
- **MFE/MAE:**
  - drawn from `mfe_price`/`mae_price`, long and short
  - zero or null draws nothing
  - a gap MAE box extends past the stop
  - "daily est." label for daily-sourced rows
  - no box for open trades
- **Crosshair:** desktop card fields and edge flip; touch info strip,
  long-press, and a vertical swipe still scrolls.
- **Ruler:** dot at −1R, 0R and the last target; clamped overflow markers
  beyond both ends.
- **Phone:** R labels and marker text are not on the plot, and they are in
  the strip.
- **Endpoints:**
  - bins sum to `n`; outer bins are open-ended
  - `mean_r` and `median_r` match the journal for the same scope
  - `mean_r_ex_top` drops exactly one trade
  - an empty scope returns `n=0`, `bins=[]` (an empty answer, not an
    error)
  - day sums match; `closing_days` is correct; scope filters honoured
  - the default ledger is main
- **Journal fields:** `mfe_price`/`mae_price` round-trip through the same
  stop as `mfe_r`/`mae_r`; null R gives null prices.
- **Heatmap:**
  - the P95 cap applies only at ≥ 20 closing days; otherwise ±3R fixed
  - the legend text matches the cap
  - phone layout is week rows with ≥ 44px cells
  - day buttons have aria-labels and open the day panel
- **Small N:** markers greyed and caption shown below 30; empty-state copy
  at n=0; text alternatives present.
- **Toolbar:** prefs persist; the `Layers` menu below 640px; fullscreen
  stacking and back behaviour over a detail sheet.
- **Reduced motion:** no draw-in; the pill's colour flash stays (colour, not motion -- partner ruling 2026-11-29).
- **Layout audit** (`frontend/scripts/layout-audit.mjs`) at 390, 768, 1023,
  1024, 1440 and 1920 for the trade chart, compact chart, analytics
  overview and fullscreen. It checks for no sideways page scroll and ≥ 44px
  touch targets. The v252 screenshot script runs at the same widths.

## Out of scope

- New indicators or strategy overlays.
- Changing how MFE/MAE are measured (v228 owns that). **Recorded for
  follow-up:** `mfe_mae.py` (`_inputs`) sizes excursion R by `stop_loss`,
  which is the trailing working stop once a plan is PARTIAL. Stored
  `mfe_r`/`mae_r` on scaled-out trades may therefore be measured against a
  narrower risk than `risk_stop`, and a break-even stop gives null. v255
  stays consistent with the stored values (D2), but whether excursion should
  be re-based on `risk_stop` is a measurement question for its own spec.

## What follows

A possible follow-up spec: re-base stored excursion on `risk_stop` (see Out
of scope). Nothing else is queued; the 2026-11-26 UI polish program ends
here.

## Panel review

Run 2026-11-26 on the spec as committed (d2ed1d22).

- ux-designer 1 (BLOCKING): heatmap phone layout would scroll sideways -- applied (§2.3 week rows on phone, in-container scroll elsewhere, cell sizes)
- ux-designer 2 (BLOCKING): touch crosshair card hides plan values; gesture unspecified -- applied (§1.4 info strip above the pane, long-press)
- ux-designer 3 (BLOCKING): R/box labels collide with price tags on phone -- applied (D5, §1.7)
- ux-designer 4: no chart accessibility -- applied (§2.4 names, summaries, hidden tables, day buttons)
- ux-designer 5: colour-only win/loss and no legend -- applied (signed labels, legend with the cap)
- ux-designer 6: heatmap cells and toolbar wrap on small phones -- applied (44px week rows, `Layers` menu)
- ux-designer 7: reduced motion and pill colour-only -- applied (§4)
- ux-designer 8: empty, loading, error and small-N copy -- applied (§2.4)
- ux-designer 9: fullscreen sheet inside a detail sheet -- applied (§4 stacking and back)
- ux-designer 10: layout audit not required -- applied (Tests)
- technical-analyst 1 (BLOCKING): MFE/MAE price inversion uses an ambiguous stop -- applied (D2 server-served prices from the same stop; pre-existing `stop_loss` basis recorded in Out of scope)
- technical-analyst 2 (BLOCKING): R basis not pinned to the original stop -- applied (D1, §1.1 trailed stop as its own line)
- technical-analyst 3: exit label blends legs -- applied (§1.2 leg R plus blended)
- technical-analyst 4: daily-sourced excursion is an estimate -- applied ("daily est." label)
- technical-analyst 5: open trades have no stored excursion -- applied (no box for open trades)
- technical-analyst 6: zero values and gap boxes -- applied (§1.3)
- technical-analyst 7: ruler overflow -- applied (§1.5 clamp with marker)
- financial-advisor 1 (BLOCKING): ExpR shown with no cost or tax basis -- applied (§2.2 basis label; plan confirms the fee treatment)
- financial-advisor 2 (BLOCKING): ledger mixing reads as validated edge -- applied (§2.4 main-only default, ledger named, weak flagged)
- financial-advisor 3: drawdown only in R -- applied (§2.1 dollars, percent and losing streak)
- financial-advisor 4: no small-N rule; mean only -- applied (§2.4 N<30 rule, median beside mean)
- financial-advisor 5: open bins hide a tail-carried mean -- applied (bin counts, mean without the top trade)
- financial-advisor 6: heatmap invites recency bias -- applied (§2.3 review framing, no streaks)
- financial-advisor 7: P95 cap on small N overstates days -- applied (cap only at ≥ 20 closing days, legend)
- financial-advisor 8: daily R hides open-trade drawdown -- applied (caption and `as_of`)

## Partner rulings during planning (2026-11-29)

From the plan brief's code check:

- **Backfill existing rows:** yes, once (§3).
- **Value flash under reduced motion:** keep v253's colour-only flash app-wide; this spec's "no flash" wording is corrected (§4, Tests).
- **Fee basis (resolves §2.2's open question):** `r_realized` is `metrics.r_multiple`, which carries no fee handling in this tree, so the basis label reads gross of fees, not net (no v243 fee model exists yet).
- **Plan cut (2026-11-30):** §4's draw-in ships with plan v257 (V257-0); plan v255 holds 20 tasks without it.

## Results

### V255-1 — dependency markers and fee basis (2026-12-07)

- v252 `componentCss` (ui/testing/component-css.ts): present.
- v253 `REDUCED_MOTION_QUERY` (ui/motion/motion.service.ts) and the reduced-motion block in `_motion.scss`: present.
- v254 `finePointer` (ui/breakpoints.ts), `viewportStub` (ui/testing/viewport-stub.ts), V254-16 trade drawer as split content: present.
- Fee basis: `git grep -n -i "fee" swingbot/core/analytics/metrics.py` → no hit. `r_realized` = `metrics.r_multiple`, no fee handling; the overview basis label stays `realised, before tax; gross of fees`.

### V255-15 — trade-chart layout audit and release (2026-12-09)

- Audit with `--open detail,dialog,fullscreen` at 390/768/1023/1024/1440/1920: graphite 0 unallowed, navy 0 unallowed; allow-list entries added: `/insights/analytics?tab=partials` partials runner-endings header cell (code v255 did not touch, intermittent), `/calendar/:date` breadcrumb clip at navy 768 (long date, code v255 did not touch; allowed with the partner's approval).
- Fullscreen (trade, plan, ticker): covers the viewport, Layers menu inside it at 390. Defects fixed: the R ruler's end dot label overhung the fullscreen sheet by 1px at 390 navy (`dialog-sideways-scroll`); dot labels within 10% of an end now anchor inwards, and an end dot sits inside the track (two `fix(ui)` commits, V255-15c). A navy 1440 watchlist "fullscreen not-opened" seen once did not recur.
- Live pill at the entry price, `STALE 3m` and `CLOSED`: only the 390 graphite `*-pill-stale.png` was read. At 390 the pill sits over the plot and covers the entry line's title (the strip repeats it: "E 98.33"). The ruler shows `0R` twice when the dot is at 0 (tick label and dot label): cosmetic, not fixed here.
- Screenshots: label `v255`, 232 shots, replay and record both exit 0. Canvas draw-in: not audited here (plan v257, V257-0).
- Guide: no chapter sources touched by v255 (`guide: no reader-visible change`). Skills: none affected.
- Release: ui 1.59.0, bot 2.22.1 (re-resolved at merge: v261 released ui 1.58.0 and bot 2.22.0 first). Rollback: `v255_001` → `v259_001`.

### V257-5 — Analytics overview layout audit and release (2026-12-10)

- Audit with `--open detail,dialog,fullscreen` at 390/768/1023/1024/1440/1920: graphite 0 unallowed, navy 0 unallowed (existing allow-list matched 2 at graphite 768 and 1 at navy 768); allow-list entries added: none. One transient `/plans/:plan` `fullscreen back-moved-the-page` finding at navy 1023 did not reproduce on the re-run (graphite 1023 was clean); no v257 code involved.
- Equity fullscreen: both charts, no Layers menu, Back closes only it. Landscape phone 844x390: 0 px sideways (fullscreen and day sheet), pair scrolls in the sheet: yes.
- Daily-R heatmap: cells 44px up to 1023 and 28px above, weeks as rows at 390, own scroller from the latest week elsewhere. Day panel: Escape and Close return the focus; its link asks the list for one UTC day; Back returns to the overview.
- By eye: mean/median on one bar both readable (labels sit side by side over the 0 to +0.5R bar), bin labels at 390 do not squeeze the bars, halo: spec only. Day sheet at 390: long strategy name wraps, link and sentence readable. Heatmap at 1440: latest week at the right edge, legend under the grid. Defects fixed: none.
- `OPEN_SETTLE_MS` 800 against the 600 ms canvas reveal. Screenshots: label `v257`, 2160 shots, record and replay both exit 0.
- Guide: `guide: no chapter sources touched` (`guide: no reader-visible change`). Skills: none affected (`skill_citations.py` clean).
- Release: ui 1.60.0 (bot 2.22.1 unchanged). No migration: an image-only rollback is enough.
