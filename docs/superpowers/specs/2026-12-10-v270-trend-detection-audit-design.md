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
| General | SPY + ^VIX daily (the v239/v244 fetch, `fetch_regime_data`) | 1993-12-13 .. 2023-12-31 |
| Intraday | SPY 15-min RTH, Alpaca history store `data/market_data/15min/SPY.csv` (v162) | 2016-01-04 .. 2023-12-31 |

**Every stage ends at 2023-12-31** (panel, quant-researcher). The stages pick
which challenger earns a follow-on spec, and 2024–2025 is VALIDATION, "tainted
for any selection decision" (`backtest-methodology.md` § Windows). Leaving it
unread keeps a follow-on's VALIDATION shot unspent. 2026 is the holdout. No
stage of this spec reads a bar dated after 2023-12-31, Stage 3 included.

**One series per side** (panel, quant-engineer). Truth and every detector read
the same frame. On the general side that is the v239/v244 fetch exactly as
`bear_regime.classify` receives it (its adjustment, not a second "adjusted
close"). On the intraday side it is the 15-minute store, read through the same
loader and `intraday_trend.usable_bars` call that v259's replay uses (naive
America/New_York bar-start index, RTH 09:30–16:00, 13:00 early closes, DST
handled by that loader). The local store was checked while writing this spec:
it holds about 250–253 sessions per year for 2016–2025, and the raw file
includes extended-hours bars. The loader is therefore mandatory, never a raw
`read_csv`.

**Date convention, stated once.** A general label for session D reads bars
`<= s` (the last completed session before D) and is actionable at D's open.
Lags count sessions between the truth date and D. Stage 2 forward returns
anchor at close `s` (v244's convention). An intraday state "at bar t" reads
only bars that closed at or before t's start, so it never includes bar t itself.

## Stage 0 — baseline check (before any scoring)

Explain the v244 2008 row. `named_rows` counts a spell only if it starts in
the year or converts to BEAR in it, so a CORRECTION spell that started in
2007 and converted in 2007 would show "no confirmed CORRECTION" for 2008.
Print v239's confirmed episodes 2007-06..2009-06 and record in the results
doc whether 2008 is a reporting artifact or a detector miss. If it is a
detector bug (not a rule property), stop and report; the audit does not run
on a broken baseline.

Stage 0 also runs the checks below, and each must pass before any detector is
scored (panel, quant-engineer):

1. **Coverage.** Per year: sessions present, sessions expected from the NYSE
   calendar, and the missing sessions listed. On the 15-minute side, short
   sessions (fewer bars than `check_history_store.py` expects) are listed too.
   The counts go in the results doc. A year missing more than 2 sessions stops
   the audit.
2. **G0 parity.** The G0 adapter reproduces v244's confirmed episode list for
   1993-12-13..2023-12-31 exactly: same keys, starts, ends and session counts.
   The D0 adapter equals `intraday_trend.classify` at every bar of a
   20-session sample. A mismatch stops the audit.
3. **No-lookahead perturbation.** For every detector (G0–G4, D0–D3), at many
   cut points including mid-session cuts on the intraday side, every bar after
   the cut is replaced with noise. No label at or before the cut may change.
   This is a test in the deliverables *and* a precondition of every run. It
   covers the rolling session high/low (D2), the opening range (D3) and every
   lagged average (`SMA[s−k]`).

## Part 1 — General trend

### Truth (hindsight, close-to-close on SPY adjusted close)

- **Drawdown episodes:** from each running peak, a fall of ≥ 20% to the
  subsequent trough is a **bear**; a fall of ≥ 10% and < 20% is a
  **correction**. The episode runs peak → trough. **The peak re-arms** after a
  rally of ≥ 20% from the episode's trough: the highest close after that rally
  becomes the new running peak, even when it sits below the old all-time high
  (panel, quant-researcher and technical-analyst). An all-time-high anchor
  would merge 2000–02 and 2007–09 into single episodes and hide real
  drawdowns from lower peaks. An all-time-high-anchored table is still
  reported, as a sensitivity check only: it is descriptive and gates nothing.
- **Swing direction:** a 10% zigzag on closes (a swing reverses when price
  moves 10% against it from its extreme) labels every session UP or DOWN.
  Agreement is also reported split by swing length (under 20, 20–60, and over
  60 sessions). A short-horizon rule is expected to do badly on long swings.

### Detectors (all fed bars `<= s` only; the label is for D)

| Id | Rule (fixed) |
|---|---|
| G0 | Current v239 `bear_regime.classify` + `regime_episodes` (2-session confirm) — baseline |
| G1 | Faster with an UP state: UP when C > SMA50 and SMA20 > SMA20[s−5]; DOWN when C < SMA50 and SMA20 < SMA20[s−5]; else NEUTRAL; 2-session confirm |
| G2 | **Reference, not a challenger** (partner, 2026-12-10, after the panel). Drawdown from the running peak as the truth defines it, computed without hindsight: DOWN at ≥ 10% below, UP within 5% of the peak, else NEUTRAL; 2-session confirm. Because it restates the truth (technical-analyst), it shows how good a lagging drawdown rule can be. It appears in every table and never passes a gate |
| G3 | VIX + slope: DOWN when VIX ≥ 25 and SMA50 < SMA50[s−5]; UP when VIX < 20 and SMA50 > SMA50[s−5]; else NEUTRAL; 2-session confirm |
| G4 | Classic 200-day rule (partner, 2026-12-10, after the panel): UP when C > SMA200 and SMA50 > SMA200; DOWN when C < SMA200 and SMA50 < SMA200; else NEUTRAL; 2-session confirm. This is how most traders and the press define bull and bear markets |

The competing challengers are G1, G3 and G4. Until a detector has the bars it
needs (SMA200 plus a 20-session lag, a full running-peak history, or a ^VIX
bar dated exactly `s`), it returns UNKNOWN. UNKNOWN is never compared as a
number, and UNKNOWN sessions are counted per detector. Severity comes from the
truth, not the detector: per-bear and per-correction lags group truth episodes
by their own class, so a three-state detector's DOWN is scored against both.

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

A challenger passes if **all** of these hold:

- its pooled median entry lag (bears and corrections together, with each
  missed episode counted at its full peak-to-trough length) is **at least 5
  sessions below G0's**;
- its false alarms are **≤ 1.5 × G0's**;
- its misses are **≤ G0's**.

The episode count N sits beside every median. G0 and G2 are reported but never
passed or failed.

## Part 2 — Daily (intraday) trend

### Truth (hindsight)

- **Swings:** a 0.4% zigzag on 15-minute closes, seeded at the prior
  session's close so that an opening gap is the first leg (a gap-and-go day
  is an UP day). No swing runs past the close. Each bar takes its swing's
  direction, and a session's final open leg takes the direction of its move
  from the last confirmed extreme. Every metric is also reported in three
  groups by the session's realised volatility (its high-low range divided by
  the prior close), because a fixed 0.4% is noise on a quiet day and coarse on
  a wild one (technical-analyst). The groups are descriptive; the gates use
  the pooled figures.
- **Coarse check:** the session's direction from the prior close to the close.

### Detectors (all fed bars `<= t` only)

| Id | Rule (fixed) |
|---|---|
| D0 | Current v259 `intraday_trend.classify` (VWAP + EMA9/21 over 10 sessions, 2-bar confirm) — baseline |
| D1 | D0 with EMA9/EMA21 restarted at each session open, so nothing carries over from the previous day. Each EMA is an expanding exponential mean from the session's first bar (pandas `ewm(adjust=True)`), defined from bar 1. UNKNOWN for the first 2 bars only, then 2-bar confirm |
| D2 | VWAP band: UP when close > VWAP + 0.25 × (session high − low so far), DOWN in mirror, else NEUTRAL; 2-bar confirm. NEUTRAL while the session range or VWAP volume is still 0, so it never divides by zero |
| D3 | Opening range (first 2 bars, 09:30–10:00): UP after a close above the range high while close > VWAP, DOWN in mirror, else NEUTRAL; 2-bar confirm; UNKNOWN before 10:00 |

### Metrics

- **Agreement:** share of RTH bars where the confirmed state matches the
  swing direction (NEUTRAL counts as half; UNKNOWN excluded and its share
  reported).
- **Lag:** bars from a truth swing turn to the detector's confirmed flip.
- **Whipsaw:** confirmed flips per session ÷ truth swings per session.
- **First hour:** agreement on bars closing 09:45–10:30 only, with each
  detector's UNKNOWN share in that window reported beside it (D3 is UNKNOWN
  until 10:00).
- **Session direction:** share of sessions where the state at 12:00 matches
  close-vs-open.

### Stage 1 gate (fixed)

A challenger passes if its **median lag is at least 1 bar below D0's** and
its **whipsaw is ≤ 1.5 × D0's**. The number of turns N sits beside each
median.

## Stage 2 — Forecast (only Stage-1 passers and the baseline)

- **General:** SPY forward return over 20 sessions from each labelled session
  (anchor at close s, same convention as v244). The spread is mean(UP) −
  mean(DOWN) for a three-state detector and mean(not-down) − mean(down) for
  G0. A challenger passes if all three hold:
  - the spread is > 0, with a 95% block-bootstrap interval (block = 20
    sessions) that excludes zero;
  - the spread is ≥ G0's on the **same sessions** (both computed only where
    both detectors have a label);
  - the challenger is NEUTRAL or UNKNOWN on **at most 50%** of sessions
    (panel, quant-researcher: a detector that abstains often would otherwise
    win by selection).
- **Intraday:** SPY forward return over the next 4 bars (1 hour) from each
  confirmed bar; bars whose window runs past the close are dropped. A
  challenger passes on the same rule, with block = 1 session, against D0.

## Stage 3 — Trades (Stage-2 passers, compared against the baseline)

**Not the idea screen** (partner, 2026-12-10, after the builder check). The
Stage −2 avoid screen cannot measure a market-wide condition: its null draws
K bars from the same ticker and month, and a SPY label is identical for every
ticker on a date, so a month that reads down throughout empties the null
pool; and its 2011–2019 window with a 7-of-9-years rule is unreachable from
the 2016-start 15-minute store. Stage 3 is instead a **label split of the
bot's own trades**, descriptive, with a fixed pass rule:

- **General:** the TRAIN backtest trade set from one pinned command,
  `python scripts/backtest/run_backtest_range.py --train --exit-model v2
  --scale-out --json <path> --trades-jsonl <path>` (TRAIN 2020-01-01..2023-12-31, default
  instrument). The results doc records the command, its git SHA and the
  JSON's sha256. Each long and each short trade is tagged with every surviving
  detector's confirmed label for its signal session (reading bars `<= s`).
- **Intraday:** the trades produced by v259 Plan B's replay
  (`docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md`),
  tagged with each surviving detector's confirmed state at the trade's fill
  bar. That state reads only bars that closed before the fill bar opened.
  Only rows filled on or before 2023-12-31 are used. **Runs after v259 Plan B**; it reuses that replay's trade rows and
  never spends or re-runs Plan B's D0 shot. If Plan B has not produced its
  rows when Part 2 reaches Stage 3, Part 2 stops at Stage 2 and the results
  doc says so.

Per detector and direction: N, win rate and ExpR for trades taken while the
label reads **against** the trade (down for longs, up for shorts) and while it
does not. **Pass (fixed):** for longs, ExpR(against) < ExpR(not against) with
a 95% interval on the difference from `week_cluster_bootstrap`
(`swingbot/core/backtesting/instrument/stats.py`, its seed convention)
entirely below zero, N(against) ≥ 30, and the difference at least as
negative as the baseline G0/D0's on the same trades. Resampling by week, not
by trade, matters here because a SPY label is identical for every trade on a
date (quant-researcher). Each bucket also reports its trade count, total R and
the share of trades the label would remove. Shorts are reported, not gated.

**Multiple comparisons.** The results doc counts every gated comparison in
the v270 family (stages 2 and 3, all detectors, both parts) and reports a
q-value for each through `ledger_qvalues` (`instrument/stats.py`). A Stage 3
pass also needs q ≤ 0.10.

**Not REGIME_ALLOW re-run.** The closed v17 P2a `REGIME_ALLOW` row
(`backtest-methodology.md` § Closed pre-registrations: 0 of 44 cells on TRAIN)
tested per-strategy allow-lists under the old regime labels as a shippable
gate. Stage 3 here ships nothing. It describes whether new market-wide
detectors split the pooled book. A follow-on spec must argue its own
mechanism against that closed row before it is written.

**What a pass licenses.** A pass licenses nothing live. It earns the
right to brainstorm a follow-on spec. The idea screen cannot measure a
market-wide condition (above), so that follow-on needs either a screen variant
that can, or an exemption the partner grants in writing, as v259's was
(`exempt (post-signal)`). v270 grants neither. Ledger: one `DESCRIPTION`
row per part for stage 3.

## Deliverables

- `swingbot/core/research/trend_audit/` (or the builder's equivalent home
  for pure research code): truth labelling, detector adapters, metrics — pure
  functions, unit-tested, including a no-lookahead test that perturbs bars
  after `t` and asserts every detector's label at `t` is unchanged (Stage 0
  check 3), and the G0/D0 parity tests (Stage 0 check 2).
- `scripts/research/trend_audit_general.py` and
  `scripts/research/trend_audit_intraday.py`, each saving every finished unit
  to disk (one detector × year on the general side, one detector × month on
  the intraday side) and skipping saved units on restart, with percent
  progress output (`working-conventions.md` § Long runs must checkpoint).
  Input caches are not refetched between stages.
- `docs/superpowers/results/2026-12-10-v270-trend-audit.md`: stage 0
  findings, per-detector metric tables, stage gates, a verdict per detector,
  and a reproduction block (git SHA, exact commands, the last bar date and
  sha256 of each input file, bootstrap seeds).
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

## Corrections from the code brief (2026-12-10, author's calls)

- **Expected sessions come from SPY's daily bars, not the NYSE calendar.**
  `swingbot/core/market/session.py` `NYSE_HOLIDAYS`/`session_hours` cover 2018
  onward only. For Stage 0 coverage and for every intraday session boundary,
  the session list is the dates of SPY's daily bars (v244's convention). A
  half-day is a session whose RTH 15-minute count matches
  `check_history_store.RTH_15MIN_HALF` (14). `session_hours` is never called for
  a date before 2018.
- **Stage 3 reads trade rows from `--trades-jsonl`.** `--json` holds
  per-strategy summaries only. The label keys on each trade's signal date.
  The week clusters keep `week_cluster_bootstrap`'s own grouping (entry date).
- **q-values are computed in memory.** `DESCRIPTION` ledger rows carry `p:
  null`, so the audit passes its own `{"id","p"}` list to the q-value routine
  and never writes a p into the ledger.
- **Intraday Stage 3 is blocked today.** v259 Plan B's replay
  (`scan_replay_intraday.py`) is planned but not implemented. Part 2 stops at
  Stage 2 until it ships, per the spec's own stop rule.

## Panel review

Run 2026-12-10 on b5ce1cb7a (quant-researcher, quant-engineer, technical-analyst).

- quant-researcher [BLOCKING]: selection windows ran to 2025 and read VALIDATION -- applied: every stage ends 2023-12-31.
- quant-researcher: ATH-anchored truth hides false alarms and misses -- applied: peak re-arms after a 20% rally; ATH table kept as descriptive sensitivity (also technical-analyst).
- quant-researcher: Stage 1 lag gate has no margin or N -- applied: ≥ 5 sessions / ≥ 1 bar margin, N beside every median, misses ≤ G0.
- quant-researcher: per-trade bootstrap too narrow for a date-wide label -- applied: `week_cluster_bootstrap`.
- quant-researcher: multiple comparisons uncounted -- applied: family count, `ledger_qvalues`, q ≤ 0.10 for a Stage 3 pass.
- quant-researcher: near the closed `REGIME_ALLOW` row -- applied: difference stated; a follow-on must argue it.
- quant-researcher: no total R or removed share beside ExpR -- applied.
- quant-researcher: spread compared on different samples, abstention wins -- applied: same-session comparison, NEUTRAL/UNKNOWN ≤ 50%.
- quant-researcher: which gate a follow-on goes through is unstated -- applied: screen variant or a written partner exemption; v270 grants neither.
- quant-researcher: intraday Stage 3 window unstated -- applied: rows filled ≤ 2023-12-31 only.
- quant-researcher: no-lookahead belongs to quant-engineer -- applied (deferred to that seat; see below).
- quant-engineer [BLOCKING]: no adapter contract for bars <= t -- applied: Stage 0 check 3, a precondition covering every detector, mid-session cuts included.
- quant-engineer [BLOCKING]: 15-minute coverage unverified -- applied: Stage 0 coverage check; the local store was checked while writing (about 250–253 sessions per year 2016–2025). The router-agreement check is rejected: the audit reads the Alpaca store only, never yfinance intraday.
- quant-engineer [BLOCKING]: adjustment and timezone not pinned -- applied: one series per side, v259's loader mandatory.
- quant-engineer [BLOCKING]: reproducibility under-recorded, Stage 3 command not fixed -- applied: pinned command and reproduction block.
- quant-engineer: severity undefined for G1/G3 -- applied: severity comes from the truth episode.
- quant-engineer: warm-up, NaN and division by zero -- applied: UNKNOWN until warm and counted; D2 is NEUTRAL on a zero range.
- quant-engineer: D vs s date conventions -- applied: stated once under Data and windows.
- quant-engineer: the label at the fill bar could include that bar -- applied: it reads bars closed before the fill bar opened.
- quant-engineer: checkpoint unit unnamed -- applied.
- quant-engineer: G0 parity with v244 -- applied: Stage 0 check 2.
- technical-analyst [BLOCKING]: G2 is anchored on a different peak than the truth -- applied: G2 now uses the truth's running peak.
- technical-analyst [BLOCKING]: G2 is circular with the truth -- applied (partner): G2 becomes a non-competing reference.
- technical-analyst: 10% zigzag penalises short-horizon rules -- applied: agreement split by swing length.
- technical-analyst: classic SMA200 / golden-cross challenger missing -- applied (partner): G4.
- technical-analyst: VIX rule is a calm proxy; HH/HL structure challenger missing -- rejected: the partner kept G3 and chose not to add a structure challenger (more comparisons); recorded as a candidate for a later audit.
- technical-analyst: fixed 0.4% zigzag is regime-dependent -- applied: results split into thirds by realised volatility, descriptive only.
- technical-analyst: opening gap is reset at 09:30 -- applied: zigzag seeded at the prior close; coarse check from the prior close.
- technical-analyst: D3 flattered in the first hour -- applied: UNKNOWN share reported. A prior-day high/low challenger is rejected for the same comparison-count reason as HH/HL.
- technical-analyst: D1 warm-up removes most of the session -- applied: expanding EWM defined from bar 1.
- technical-analyst: re-arm variant for truth -- applied as the primary truth (see the quant-researcher row).
