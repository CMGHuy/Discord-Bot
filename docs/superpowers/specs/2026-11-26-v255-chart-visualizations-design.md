# v255 — Chart visualizations: read a trade in R, see drawdown, the R distribution and daily R at a glance

**Version:** ui 1.51.0 · bot 2.20.2
**Bump:** ui minor, bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** ux-designer, technical-analyst, financial-advisor

`Edge: none (integrity)`: the charts show the book; they change no rule.
`Bump: ui minor`: the trade chart and the Analytics overview look and read
differently. `Bump: bot patch`: two read-only analytics endpoints (§3), with
no trader-facing behaviour change.

Panel choice: the Admin UI default swaps `staff-engineer` for
`technical-analyst`, who checks the trade-chart overlays (markers, MFE/MAE
boxes, R axis) against how a chart reader expects them.
`financial-advisor` checks how expectancy, drawdown and daily R are framed
(sample size shown, no misleading scale). It replaces the
`quant-researcher` named during the brainstorm, because nothing here makes a
statistical claim; it displays one.

Last of four specs (v252 → v253 → v254 → **v255**). **Depends on v252**
(SCSS) and **v253** (draw-in tokens, value flash). v254's `sb-detail`
embeds the compact trade chart from §1.6. Mockups:
`.superpowers/brainstorm/1313-1795703652/content/charts.html`.

## Why

The partner asked for "better visualizations on chart layout". What exists:

- `ui/chart/trade-chart.ts` (lightweight-charts 5.2): candles, volume, plan
  lines with risk/reward bands (SR36), MACD/RSI panes (SR37), Keltner and
  volume profile (SR38), strategy overlay (SR39), primitives for boxes,
  lines, markers and legends. Used by `trades/why/plan-chart.ts`,
  `watchlist/ticker-detail.ts`, `gallery` and the analytics overview.
- `ui/chart/time-series.ts` and `dashboard/panels/equity-candles.ts`.
- About 15 hand-drawn SVG charts (sparklines, small bars).
- Data already served: `/analytics/equity-curve` points carry `cum_r` and
  `drawdown_r`; journal rows carry `r_realized`, `mfe_r` and `mae_r` (v228
  intraday excursion, implemented).

The partner took all four proposals: trade-chart upgrades, equity with
drawdown, R distribution plus daily heatmap, and a common toolbar with
draw-in and a live price pill.

## Decisions

| # | Decision | Rejected |
|---|---|---|
| D1 | The trade chart speaks **R**: an R scale beside the price tags and an R-progress ruler. Price stays the primary axis. | Replacing the price axis with R (breaks reading levels off the chart) |
| D2 | MFE/MAE are drawn from the stored `mfe_r` / `mae_r`. A trade with null excursion draws no box, never a zero-height one (SR36 null rule). | Recomputing excursion client-side from candles |
| D3 | R distribution and daily R are **computed server-side** by two new endpoints over the same scope filters as `/analytics/equity-curve`. | Paging the whole journal into the browser |
| D4 | Every chart showing an aggregate shows its **N and scope** beside the number (ExpR marker, drawdown, daily R). | Bare numbers |

## 1. Trade chart

1. **R scale:** each plan price tag (entry, stop, TP1, TP2) gets an R
   label beside it on the right (`0R`, `−1R`, `+2R`, …), computed from entry
   and stop. No stop → no R labels anywhere (R is undefined).
2. **Fill markers with text:** entry (`BUY 142.10` / `SELL …`), partials
   (`TP1 ½ off`), exit (`EXIT +1.4R`, or `STOP −1R`), via the existing
   `createSeriesMarkers` and marker primitive. Labels collide-avoid
   vertically; on a phone, only the arrow is drawn and the text shows in
   the crosshair card.
3. **MFE/MAE boxes:** a dashed mint box from entry up to the MFE price
   (longs; mirrored for shorts) and a coral box down to the MAE price, both
   spanning entry to exit (or to now for open trades), labelled `MFE +1.4R`
   / `MAE −0.3R`. Toggle in the toolbar, on by default for closed trades.
4. **Crosshair card:** replaces the plain legend on hover. It shows the date,
   hold day (`day 8 of hold`), OHLC, **R from entry** at the close and
   distance to the next target in %. Desktop: follows the crosshair, flips
   side at the edge. Touch: pinned to the top-left of the price pane.
5. **R-progress ruler:** a 14px bar under the chart from stop (−1R) to the
   last target, with a dot at the current (or exit) R and tick labels at the
   plan levels. Open trades only, plus closed trades in the detail view.
6. **Compact mode** (`[compact]="true"`): price pane only, no indicator
   panes, no toolbar, ruler kept. Used by v254's `sb-detail` drawer and
   sheet.

## 2. Analytics overview

1. **Equity + underwater:** the equity curve in cumulative R with a second
   pane below showing `drawdown_r` as a coral area from 0 down. The header
   reads `max DD −4.1R · recovered in 6 trades · N=782`. The latest point
   gets v253's halo when it changes. Hover sync across both panes
   (`time-scale-sync.ts`).
2. **R distribution:** a histogram of closed trades' `r_realized` in 0.5R
   bins from −2R to +4R, outer bins open-ended (`≤ −2R`, `≥ +4R`). Losing
   bins are coral, winning mint. A vertical marker at the mean is labelled
   `ExpR +0.21R · N=782`. It uses the scope bar's filters (strategy,
   direction, horizon, ledger, dates).
3. **Daily R heatmap:** a calendar grid (weeks × Mon–Fri) of realised R per
   close day. Colour is diverging mint/coral, its intensity capped at the
   95th percentile of |R| so one outlier day doesn't wash out the rest; days
   with no closes are the base surface. Tapping a day filters the trades
   list to that day. Phone: the last 13 weeks, swipe for earlier.

The histogram and heatmap are built with lightweight-charts where it fits
(the histogram as a `HistogramSeries` on an index axis) and as SVG
otherwise (the heatmap). The plan reads the `dataviz` skill before the first
chart line and applies its colour validator to the diverging scale.

## 3. Endpoints (bot patch)

Both are read-only, take the same scope query as `/analytics/equity-curve`,
and return `{scope, n, as_of, …}` like the other `Scoped` payloads:

- `GET /analytics/r-histogram` → `bins: [{lo, hi, n}]`, `mean_r`, `n`.
- `GET /analytics/daily-r` → `days: [{date, r, n}]` over the scope's range.

Built on the journal store's closed rows; no new table. If v250's
prebuilt-views work has landed, they read from its cache like their
siblings.

## 4. Common toolbar, draw-in, live pill

- **Toolbar** (`sb-chart-toolbar`), the same on every full-size chart:
  range pills (1D/1W/1M where the chart has them), overlay toggles (Plan,
  MFE/MAE, RSI, MACD, Keltner, VP; remembered per chart via the existing
  `chart-prefs.ts`) and fullscreen ⤢ (a bottom sheet at 100% on phone).
  Wraps to two rows below 640px; touch targets of 44px.
- **Draw-in:** lines and areas draw in once on first load (v168's
  `sb-draw-in`, `--dur-draw`); never on refresh.
- **Live price pill:** the last-price tag on live charts becomes a pill
  (`LIVE 151.02 ▲`) that flashes mint or coral on each tick (v253 value
  flash), and turns amber `STALE` per v253's stale rule.

## Tests

- R labels: correct R for long and short; none when the stop is null.
- Markers: entry, partial and exit text; phone shows arrows only.
- MFE/MAE: long and short orientation; null excursion draws nothing;
  open trades span to now.
- Crosshair card: hold-day count, R from entry, edge flip; pinned on touch.
- Ruler: dot position at −1R, 0R and last target; clamped beyond the ends.
- Endpoints: bins sum to `n`; open-ended bins; the mean matches the
  journal's mean `r_realized` for the same scope; empty scope returns
  `n=0`, `bins=[]` (an empty answer, not an error); day sums match;
  scope filters honoured.
- Heatmap: colour cap at P95; no-close days use the base surface; tap
  filters.
- Toolbar: prefs persist; wraps at 639px; fullscreen sheet on phone.
- The v252 screenshot script at three widths for the chart pages.

## Out of scope

- New indicators or strategy overlays.
- Changing how MFE/MAE are measured (v228 owns that).

## What follows

Nothing queued. The 2026-11-26 UI polish program ends here.
