# v270 — Trend detection audit (general SPY regime and intraday SPY trend, staged, with pre-declared challengers)

**Version:** ui 1.60.0 · bot 2.22.1
**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** quant-researcher, quant-engineer, technical-analyst

## Why

The bot reads two market trends from SPY and acts on both:

- **General trend** — the v239 bear-regime engine
  (`swingbot/core/market/bear_regime.py`, episodes in `regime_episodes.py`,
  wired in `swingbot/core/scanning/regime_scan.py`). Daily SPY and ^VIX bars
  up to `s` (the last completed session) give BEAR / CORRECTION / NORMAL /
  UNKNOWN for session D; an episode is confirmed after 2 sessions. It is the
  "Trend:" strip in the admin shell and stamps `entry_context.regime_action`
  (`would_veto` / `caution`). Shadow on production.
- **Daily trend** — the v259 intraday reader
  (`swingbot/core/market/intraday_trend.py`, gate in
  `swingbot/core/scanning/intraday_gate.py`). SPY 15-minute bars: UP when
  close > session VWAP and EMA9 > EMA21, DOWN in mirror, else NEUTRAL; a flip
  is confirmed after 2 bars; EMAs run over the last 10 sessions. Shadow gate
  that would defer entries against the trend.

The partner wants a **general sanity audit**: does each detector actually
detect the trend? No single incident prompted it. Nothing has ever scored
either detector against what the market did:

- v244 (`docs/superpowers/results/2026-11-23-v244-regime-base-rates.md`) is a
  DESCRIPTION of v239's episodes 1993–2026, not a correctness check. Two of
  its rows are warning signs: SPY's mean +60-session return from a confirmed
  BEAR first day is **+4.61% (N 31, up 74.2%)**, higher than from a NORMAL
  first day (+3.53%, N 86) — consistent with a moving-average rule confirming
  bear markets near their lows; and the 2008 named row reads "no confirmed
  CORRECTION".
- v259's spec cites one anecdote (2026-11-27: "correction under stress"
  all day while SPY rallied +1.7%). Anecdote, not evidence.
- The intraday reader has no historical evaluation at all.
- The general trend has **no up-trend label**: a strong rally and a flat chop
  both read NORMAL, and the strip renders nothing on NORMAL.

## Goals

1. Score both current detectors against a hindsight truth: lag, misses,
   false alarms (and whipsaw for the intraday one).
2. Score three pre-declared challengers per detector on the same truth, same
   data, same metrics.
3. Carry only the challengers that beat the baseline through a forecast stage
   and then a trade stage, each stage gated on the previous one.
4. One results doc that states, per detector, whether it detects the trend
   correctly and which (if any) challenger earns a follow-on spec.

## Non-goals

- Changing either live detector, its constants, its mode, the banner or the
  gate. v239/v259 constants are frozen; a better rule is a **follow-on spec**
  through the normal screen, never an edit here.
- Per-stock trend (`swingbot/core/market/mtf.py:horizon_trend`, v33). Out of
  scope; may be a later audit.
- Breadth, sector or non-SPY market proxies.

## Anti-goals (a failure even if it runs)

- Tuning challengers after seeing results. Every rule, constant, truth
  threshold and gate below is fixed by this spec; a changed one is a new spec.
- Any hindsight label leaking into a detector. Truth labels use future bars
  **by design** and exist only in the scoring module; detectors receive bars
  `<= t` only (NO-LOOKAHEAD, `docs/claude/architecture.md`).
- Touching the 2026 holdout in stages 1–2 (`backtest-methodology.md` § Windows).

## Approaches considered

- **A. New shared audit harness (chosen by the partner).** One scoring module
  shared by both detectors, one script per detector, hindsight and forecast
  stages in-house, the trade stage as a label split of the bot's own
  backtest/replay trades (see Stage 3 for why not the idea screen). General
  trend first, intraday second.
- **B. Extend v244's `scripts/research/regime_base_rates.py`.** Reuses the
  general-trend code but reopens a closed DESCRIPTION result and mixes two
  verdicts in one ledger row; the intraday side would need a new script anyway.
- **C. Screens only.** Each challenger straight into Stage −2. Fastest profit
  verdict, but never answers "is the trend detected correctly", and spends a
  screen on every challenger instead of on survivors.

## Data and windows

| Detector | Bars | Window (stages 1–2) |
|---|---|---|
| General | SPY + ^VIX daily (the v239/v244 fetch, `fetch_regime_data`) | 1993-12-13 .. 2025-12-31 |
| Intraday | SPY 15-min RTH, Alpaca history store `data/market_data/15min/SPY.csv` (v162) | 2016-01-04 .. 2025-12-31 |

2026 is the holdout and is read by no stage of this spec, Stage 3 included.

## Stage 0 — baseline check (before any scoring)

Explain the v244 2008 row. `named_rows` counts a spell only if it starts in
the year or converts to BEAR in it, so a CORRECTION spell that started in
2007 and converted in 2007 would show "no confirmed CORRECTION" for 2008.
Print v239's confirmed episodes 2007-06..2009-06 and record in the results
doc whether 2008 is a reporting artifact or a detector miss. If it is a
detector bug (not a rule property), stop and report; the audit does not run
on a broken baseline.

## Part 1 — General trend

### Truth (hindsight, close-to-close on SPY adjusted close)

- **Drawdown episodes:** from each running peak, a fall of ≥ 20% to the
  subsequent trough is a **bear**; a fall of ≥ 10% and < 20% is a
  **correction**. The episode runs peak → trough; recovery is trough → the
  first close back above the prior peak.
- **Swing direction:** a 10% zigzag on closes (a swing reverses when price
  moves 10% against it from its extreme) labels every session UP or DOWN.

### Detectors (all fed bars `<= s` only; the label is for D)

| Id | Rule (fixed) |
|---|---|
| G0 | Current v239 `bear_regime.classify` + `regime_episodes` (2-session confirm) — baseline |
| G1 | Faster with an UP state: UP when C > SMA50 and SMA20 > SMA20[s−5]; DOWN when C < SMA50 and SMA20 < SMA20[s−5]; else NEUTRAL; 2-session confirm |
| G2 | Drawdown from 252-session high on closes: DOWN-bear at ≥ 20% below, DOWN-correction at ≥ 10%, UP when within 5% of the high, else NEUTRAL; 2-session confirm |
| G3 | VIX + slope: DOWN when VIX ≥ 25 and SMA50 < SMA50[s−5]; UP when VIX < 20 and SMA50 > SMA50[s−5]; else NEUTRAL; 2-session confirm |

For scoring, BEAR and CORRECTION of G0 count as "down", NORMAL as "not down"
(G0 has no UP; its up-side metrics are reported as n/a, which is itself a
finding).

### Metrics

- **Entry lag:** sessions from the truth peak to the first confirmed down
  label inside the episode; median and IQR, per bear and per correction.
- **Bottom risk:** share of the peak→trough decline already done when the
  down label confirmed (0% = called at the peak, 100% = at the trough).
- **Exit lag:** sessions from the truth trough to the first confirmed
  not-down (or UP) label.
- **Misses:** truth bears/corrections with no confirmed down label between
  peak and trough.
- **False alarms:** confirmed down episodes that overlap no truth drawdown of
  ≥ 10%.
- **Swing agreement:** share of sessions whose label matches the 10% zigzag
  direction (NEUTRAL counts as half).

### Stage 1 gate (fixed)

A challenger passes if its **median entry lag is below G0's** and its **false
alarms are ≤ 1.5 × G0's**. G0 is reported but does not pass or fail.

## Part 2 — Daily (intraday) trend

### Truth (hindsight)

- **Swings:** a 0.4% zigzag on 15-minute closes within each session (no swing
  spans the overnight gap); each bar takes its swing's direction.
- **Coarse check:** the session's direction, close vs open.

### Detectors (all fed bars `<= t` only)

| Id | Rule (fixed) |
|---|---|
| D0 | Current v259 `intraday_trend.classify` (VWAP + EMA9/21 over 10 sessions, 2-bar confirm) — baseline |
| D1 | D0 with EMA9/EMA21 restarted at each session open (no overnight carry); same warm-up as D0's `MIN_HISTORY_BARS` handling within the session, UNKNOWN until warm |
| D2 | VWAP band: UP when close > VWAP + 0.25 × (session high − low so far), DOWN in mirror, else NEUTRAL; 2-bar confirm |
| D3 | Opening range (first 2 bars, 09:30–10:00): UP after a close above the range high while close > VWAP, DOWN in mirror, else NEUTRAL; 2-bar confirm; UNKNOWN before 10:00 |

### Metrics

- **Agreement:** share of RTH bars where the confirmed state matches the
  swing direction (NEUTRAL counts as half; UNKNOWN excluded and its share
  reported).
- **Lag:** bars from a truth swing turn to the detector's confirmed flip.
- **Whipsaw:** confirmed flips per session ÷ truth swings per session.
- **First hour:** agreement on bars closing 09:45–10:30 only.
- **Session direction:** share of sessions where the state at 12:00 matches
  close-vs-open.

### Stage 1 gate (fixed)

A challenger passes if its **median lag is below D0's** and its **whipsaw is
≤ 1.5 × D0's**.

## Stage 2 — Forecast (only Stage-1 passers and the baseline)

- **General:** SPY forward return over 20 sessions from each labelled session
  (anchor at close s, same convention as v244). Passes if mean(UP or
  not-down) − mean(down) > 0 with a 95% block-bootstrap interval (block = 20
  sessions) excluding zero, **and** the spread is ≥ G0's spread.
- **Intraday:** SPY forward return over the next 4 bars (1 hour) from each
  confirmed bar. Passes on the same rule with block = 1 session, vs D0.

## Stage 3 — Trades (Stage-2 passers, compared against the baseline)

**Not the idea screen** (partner, 2026-12-10, after the builder check). The
Stage −2 avoid screen cannot measure a market-wide condition: its null draws
K bars from the same ticker and month, and a SPY label is identical for every
ticker on a date, so a month that reads down throughout empties the null
pool; and its 2011–2019 window with a 7-of-9-years rule is unreachable from
the 2016-start 15-minute store. Stage 3 is instead a **label split of the
bot's own trades**, descriptive, with a fixed pass rule:

- **General:** the existing TRAIN backtest trade set
  (`run_backtest_range.py --train`, exit model and window as
  `backtest-methodology.md` § Windows states on the day of the run; 2026
  excluded). Each long and each short trade is tagged with every surviving
  detector's confirmed label for its signal session (reading bars `<= s`).
- **Intraday:** the trades produced by v259 Plan B's replay
  (`docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md`),
  tagged with each surviving detector's confirmed state at the trade's fill
  bar. **Runs after v259 Plan B**; it reuses that replay's trade rows and
  never spends or re-runs Plan B's D0 shot. If Plan B has not produced its
  rows when Part 2 reaches Stage 3, Part 2 stops at Stage 2 and the results
  doc says so.

Per detector and direction: N, win rate and ExpR for trades taken while the
label reads **against** the trade (down for longs, up for shorts) and while it
does not. **Pass (fixed):** for longs, ExpR(against) < ExpR(not against) with
a 95% bootstrap interval on the difference (resampled by trade, seeded)
entirely below zero, N(against) ≥ 30, and the difference at least as
negative as the baseline G0/D0's on the same trades. Shorts are reported, not
gated. A pass licenses a follow-on spec that pre-registers the filter
properly; it changes nothing live. Ledger: one `DESCRIPTION` row per part for
stage 3.

## Deliverables

- `swingbot/core/research/trend_audit/` (or the builder's equivalent home
  for pure research code): truth labelling, detector adapters, metrics — pure
  functions, unit-tested, including a no-lookahead test that perturbs bars
  after `t` and asserts every detector's label at `t` is unchanged.
- `scripts/research/trend_audit_general.py` and
  `scripts/research/trend_audit_intraday.py`, each checkpointing finished
  units to disk (`working-conventions.md` § Long runs must checkpoint).
- `docs/superpowers/results/2026-12-10-v270-trend-audit.md`: stage 0
  finding, per-detector metric tables, stage gates, verdict per detector.
- Ledger rows: one `DESCRIPTION` row per part for stages 1–2 and one per part
  for stage 3; no screen rows, no ids spent.

## Scoring calls (author's, after the builder check — correct in review)

- **Baselines are never gated or screened.** G0 and D0 appear in every stage
  as the bar to beat; nothing in this spec issues a verdict on them beyond the
  descriptive tables.
- **Stage 1 general gate pools bears and corrections** into one median entry
  lag. **A missed episode counts with lag = its peak→trough length** (it never
  fired before the bottom), so a challenger cannot win by catching only easy
  episodes. Gate adds: **misses ≤ G0's**.
- **Truth peak is the running all-time high on closes**: a new episode needs a
  new high first; a rally that fails below the prior high stays inside the
  open episode (2000–02 and 2007–09 are one episode each).
- **A down label already confirmed when the truth peak prints** is a hit with
  entry lag 0, and that label's episode is not also counted as a false alarm.
- **Stage 2 spread for three-state detectors is UP vs DOWN** (NEUTRAL sessions
  dropped and their share reported); for G0 it is not-down vs down. "≥ G0's
  spread" compares point estimates. The intraday side uses the same rule
  against D0.

## Left to the builder

- Exact package location and module split, within the complexity limit.
- How UNKNOWN / stale days are excluded, as long as the count is reported.
- Bootstrap implementation, provided it is seeded and reproducible.
