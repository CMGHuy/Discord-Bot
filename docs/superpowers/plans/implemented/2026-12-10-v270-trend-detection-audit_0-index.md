# v270 — Trend detection audit (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** none
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Brief:** `.superpowers/briefs/2026-12-10-v270-trend-detection-audit.md`

## Goal

**Why.** The bot reads two market trends from SPY and acts on both in shadow:
the v239 bear-regime engine (the "Trend:" strip, `entry_context.regime_action`)
and the v259 intraday reader (the shadow gate that would defer entries against
the day's trend). Nobody has ever scored either one against what the market
actually did. v244 only described v239's episodes, and two of its rows are
warning signs: SPY did better after a confirmed BEAR first day than after a
NORMAL one, and 2008 reads "no confirmed CORRECTION". The intraday reader has
no historical evaluation at all, and the general engine has no up-trend label.

**What changes.** No live code changes. v239/v259 constants, modes, the banner
and the gate are frozen. What ships is a pure, unit-tested audit package
(`swingbot/core/backtesting/trend_audit/`), two checkpointed research scripts
(`scripts/research/trend_audit_general.py`, `..._intraday.py`), one results doc
(`docs/superpowers/results/2026-12-10-v270-trend-audit.md`) and `DESCRIPTION`
rows in the pre-registration ledger. The results doc states, per detector,
whether it detects the trend correctly and which challenger, if any, earns a
follow-on spec.

**How.** A hindsight truth is computed once per side: drawdown episodes
(≥ 20% bear, 10–20% correction, peak re-armed after a 20% rally) plus a 10%
zigzag on SPY daily closes, and a 0.4% zigzag seeded at the prior close on SPY
15-minute bars. The baselines (G0 = v239, D0 = v259) and pre-declared
challengers (G1, G3, G4 and the reference G2; D1, D2, D3) see only bars up to
`s` / before bar `t`. A noise-after-the-cut test proves it. Every detector is
scored on the same truth, then passes or fails three fixed, gated stages: lag
and false alarms (Stage 1), forward-return spread with a block bootstrap
(Stage 2), and a label split of the bot's own TRAIN trades with a week-cluster
bootstrap and BH q-values across the whole v270 family (Stage 3). Every stage
ends at 2023-12-31.

**What it leaves alone.** Per-stock trend (`mtf.horizon_trend`), breadth and
non-SPY proxies, VALIDATION 2024–2025 and the 2026 holdout. The idea screen is
not used either: Stage 3 is descriptive. A pass earns only the right to
brainstorm a follow-on spec. Intraday Stage 3 waits for v259 Plan B's replay
rows; until they exist, Part 2 stops at Stage 2 and says so.

**How we know it worked.** The unit tests pass, among them the no-lookahead
perturbation test for all nine detectors and the G0/D0 parity tests. Stage 0
passes on real data: coverage, G0 equals v244's episode list exactly, D0
equals `intraday_trend.classify` on 20 sessions, and perturbation is clean.
The results doc carries every metric table with N beside each median, a
verdict per detector and a reproduction block (git SHA, commands, input
sha256s and last bar dates, seeds). The ledger rows pass `validate_ledger_row`.

## Architecture

- **`swingbot/core/backtesting/trend_audit/`** (package; `ta/` below). It is a
  subpackage of `backtesting/`, like `instrument/` and `screen/`, so
  `swingbot/core` stays at eleven packages and `CLAUDE.md`/`AGENTS.md` need no
  edit. Hindsight labels belong in the measurement layer: `market/` holds the
  live detectors and the no-lookahead skill's territory.
  - `__init__.py`: window constants and seeds.
  - `states.py`: state vocabulary and the 2-bar/2-session confirmation.
  - `sessions.py`: SPY-daily session list, audit session hours, coverage,
    half-day check.
  - `peaks.py` and `general_truth.py`: the causal running peak (re-arm or ATH)
    and the drawdown episodes.
  - `zigzag.py`: legs and labels; general 10% swings with length groups.
  - `intraday_truth.py`: the seeded 0.4% session zigzag, turns, the
    per-session table (volatility tercile, coarse and open-to-close
    direction).
  - `general_detectors.py`: G0 adapter (v244 labelling) and G1–G4.
  - `intraday_detectors.py`: D0 vectorised adapter with a `classify` parity
    check, and D1–D3.
  - `lookahead.py`: noise after a cut, per-detector failure lists.
  - `general_metrics.py` and `intraday_metrics.py`: Stage 1 metrics and gates.
  - `forecast.py`: Stage 2 forward returns, block bootstrap, gate.
  - `trade_split.py` and `family.py`: Stage 3 split and gate; in-memory
    q-values.
- **Scripts** (`scripts/research/`) wire the package to data. Each has
  subcommands `stage0`, `stage1`, `stage2` and `stage3`; the general script
  also has `family`. Each refuses a stage whose predecessor's JSON is missing
  or not ok, and checkpoints through `JsonlCheckpoint`: one unit per detector ×
  year (general) or detector × month (intraday). Each writes `stageN.json` and
  `stageN.md` (markdown tables) into its work dir
  (`data/research/v270/general/`, `data/research/v270/intraday/`, gitignored).
  The run tasks paste those tables into the results doc.
- **Inputs.** General: `data/backtest_cache_regime/{SPY,^VIX}.csv`
  (`scripts/data/fetch_regime_data.py`, hash-pinned by its `manifest.json`
  through `regime_base_rates.check_hashes`), cut `.loc[:"2023-12-31"]`.
  Intraday: `history_store.load("SPY", "15min", "rth")` cut to bars starting
  ≤ 2023-12-31 15:45, sessions from SPY's daily bars. Both CSVs' sha256 are
  recorded on the first run and refused on change.
- **Tech stack:** Python 3.11, pandas, numpy, pytest; no new dependency.

## Global Constraints

- **Frozen live code.** Nothing under `swingbot/core/market/`,
  `swingbot/core/scanning/`, the admin UI or `.env` changes. v239/v259
  constants are imported, never copied or edited.
- **Window.** Every stage reads no bar dated after **2023-12-31**
  (`ta.END = date(2023, 12, 31)`). General labels run from
  **1993-12-13** (`ta.GENERAL_START`), intraday from **2016-01-04**
  (`ta.INTRADAY_START`). Forward returns whose window passes END are dropped,
  never read.
- **No lookahead.** A general label for session D reads bars `<= s` (the
  session before D). An intraday state at bar `t` reads only bars whose start
  is before `t`, never bar `t` itself. Truth modules
  (`general_truth.py`, `zigzag.py`, `intraday_truth.py`) are imported by no
  detector module. `peaks.running_peak` is causal and is shared by G2 and the
  truth.
- **One series per side.** Truth and detectors read the same frame. General:
  the regime cache as `bear_regime.classify` receives it. Intraday:
  `history_store.load("SPY","15min","rth")` then `ta.sessions.session_bars`,
  never a raw `read_csv`.
- **Sessions.** The session list is SPY's daily bars (spec, Corrections).
  A half day is a session with exactly `HALF_BARS = 14` RTH 15-minute bars,
  closing 13:00. `swingbot.core.market.session` helpers are called only for
  dates ≥ 2018-01-01. The D0 adapter never calls `session_hours`.
- **Fixed rules.** Every constant in the spec (10%/20% depths, 20% re-arm, 10%
  and 0.4% zigzags, SMA lengths, VIX 25/20, band 0.25, 2-bar/2-session
  confirm, 5-session and 1-bar lag margins, 1.5× ratios, 50% abstention,
  N ≥ 30, q ≤ 0.10, horizons 20 sessions / 4 bars, blocks 20 sessions /
  1 session) is a module constant pinned by a test. A changed value is a new
  spec.
- **Baselines are never gated.** G0 and D0 are the bar to beat. G2 is a
  reference that appears in every table and never passes. Gated challengers
  are `("G1", "G3", "G4")` and `("D1", "D2", "D3")`.
- **Seeds.** Bootstraps use `RESAMPLES = 10_000` and `SEED = 42`
  (`stats.WEEK_BOOTSTRAP_SEED`). Noise uses `NOISE_SEED = 42`. All of them are
  recorded in the reproduction block.
- **p and q.** One-sided bootstrap p = `(1 + #{draws on the null side}) /
  (draws + 1)`. q-values come from `stats.ledger_qvalues` over an in-memory
  `{"id","p"}` list and are never written into the ledger: `DESCRIPTION` rows
  carry `p: null`.
- **Long runs checkpoint** per unit through
  `scripts.reports.reconcile.checkpoint.JsonlCheckpoint`, skip finished units
  on restart, and print `(<n>/<N>, <pct>%)`. Every run task dispatches to
  `backtest-runner`.
- **Files** are written with `encoding="utf-8", newline="\n"`.
- **Tests** live in `tests/trend_audit/`, which joins the `backtesting-l-z`
  suite in `tests/suites.toml` (V270-1). No task runs the full suite; each task
  verifies with `python scripts/dev/testrun.py file <test>`. No test touches
  the database.
- **Complexity** < 15 for every new function (`scripts/dev/complexity_gate.py`).
- **Commits:** implementers commit per task in the plan's worktree
  (`.claude/worktrees/v270-trend-detection-audit`) as `caominhgiahuy@gmail.com`,
  with single-line messages.

## Review Focus

1. **Missing bars inside a session** (a 15-minute bar absent mid-day, or a
   session whose first bars are missing). D0 must read UNKNOWN (stale) exactly
   as `classify` would, and D1–D3 must neither crash nor shift states across
   the gap. Owned by V270-7 and V270-8.
2. **A pre-2018 half day mis-counted** because the store kept bars after
   13:00. The 2018+ half-day cross-check must stop Stage 0 rather than score
   on a wrong close. Owned by V270-2 and V270-17.
3. **A drawdown still open at 2023-12-31, or one that peaked before
   1993-12-13.** It is listed and never scored as a miss or a hit. Owned by
   V270-3 and V270-10.
4. **A bootstrap draw with no UP or no DOWN rows** (or no against-trades). It
   is dropped, never zero-filled, and the kept count is reported. Owned by
   V270-12 and V270-13.
5. **Trade rows with `r_multiple` null or a signal date after END.** They are
   dropped and counted, never tagged UNKNOWN and kept. Owned by V270-13.

## Parallelisation

At most 2 implementers at once (session rule). Pairs need disjoint files and
no contract dependency. Each sequential edge below names its reason.

- **V270-1 first:** every module imports `ta` constants and `ta.states`, and
  it adds `tests/trend_audit/` to the suite.
- **Truth and sessions (Part 1):** V270-2, V270-3 and V270-4 each need only
  V270-1. Parallel pairs: {V270-2, V270-3}, then {V270-4, V270-6}. V270-5
  needs V270-4 (`zigzag.Leg`, `zigzag_legs`) and V270-2 (`session_bars`
  columns).
- **Detectors (Part 2):** V270-6 needs V270-1 and V270-3 (`running_peak` for
  G2). V270-7 needs V270-2 (`AuditSession`, `session_bars`). V270-8 needs
  V270-7: same file `intraday_detectors.py`, and it reuses `session_vwap` and
  `_states_from_raw`. V270-9 needs V270-6 and V270-8 (`GENERAL_DETECTORS`,
  `INTRADAY_DETECTORS`). Pair: {V270-6, V270-7}.
- **Metrics (Part 3):** V270-10 needs V270-3 and V270-4. V270-11 needs V270-5.
  V270-12 needs V270-1 only (pure arrays). V270-13 needs V270-1 only. Pairs:
  {V270-10, V270-11}, {V270-12, V270-13}. Each may run beside any Part 2 task.
- **Scripts (Part 4):** V270-14 needs V270-2, V270-6 and V270-9. V270-15 needs
  V270-14 (same file) and V270-10. V270-16 needs V270-15 (same file), V270-12
  and V270-13b. V270-17 needs V270-5, V270-8, V270-9, V270-11 and V270-14
  (`GS.require_ok`). V270-18 needs V270-17 (same file), V270-12 and V270-13b.
  Pair: {V270-15..V270-16 chain, V270-17..V270-18 chain} once V270-14 is in.
  `scripts/research/README.md` is edited by V270-14, then V270-17: the second
  rebases.
- **Runs (Part 5)** run on the merged branch, in order. V270-19 →
  V270-20 → V270-21 (general; each stage refuses until the previous stage's
  JSON is ok). V270-22 needs V270-18 and V270-19 (the results doc exists) and
  may run beside V270-20/V270-21 (different work dir and data; both edit the
  results doc, so the second to commit rebases), **except that no commit may
  land while V270-21's TRAIN backtest is running**: its `--trades-jsonl`
  resume check keys on `git_head`, so V270-22 holds its commit until that
  backtest finishes (part 5 writer, 2026-12-10). V270-23 needs V270-22.
  V270-24 needs V270-21 and V270-23 (the q-value family spans both parts).
- **Cross-plan:** V270-23 depends on v259 Plan B
  (`docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md`).
  While Plan B is unimplemented, V270-23 records the stop and the plan closes
  without intraday Stage 3.

## Task ledger

Paths: `ta/` = `swingbot/core/backtesting/trend_audit/`, `T/` = `tests/trend_audit/`,
`GS` = `scripts/research/trend_audit_general.py`, `IS` = `scripts/research/trend_audit_intraday.py`,
`RD` = `docs/superpowers/results/2026-12-10-v270-trend-audit.md`.
States everywhere: `UP`, `DOWN`, `NEUTRAL`, `UNKNOWN` (strings, from `ta.states`).
A general state series is a `pd.Series` of state strings indexed by the
session `D` (`pd.Timestamp`). An intraday state series is indexed by the bar
start `t` (naive New York `pd.Timestamp`).

| Task | Title | Part | Model | Files (C create / M modify) | Symbols produced for later tasks |
|---|---|---|---|---|---|
| V270-1 | Package skeleton, constants, state vocabulary and confirmation; test dir joins a suite | 1 | sonnet | C `ta/__init__.py`, C `ta/states.py`, C `T/__init__.py`, C `T/test_states.py`, M `tests/suites.toml` | `ta.END = date(2023,12,31)`, `ta.GENERAL_START = date(1993,12,13)`, `ta.INTRADAY_START = date(2016,1,4)`, `ta.SEED = 42`, `ta.RESAMPLES = 10_000`; `states.UP/DOWN/NEUTRAL/UNKNOWN`; `states.CONFIRM = 2`; `states.confirm(raw: Sequence[str], *, bars: int = CONFIRM, start: str = UNKNOWN, unknown_resets: bool = True) -> list[str]` (element i = confirmed state after raw[i]); `states.confirm_by_session(raw: pd.Series, session: pd.Series, *, bars: int = CONFIRM) -> pd.Series` (restarts NEUTRAL each session, v259 rule 7); `states.state_before(after: pd.Series, session: pd.Series, *, first: str = NEUTRAL) -> pd.Series` (state at bar t = after[t−1] in-session; session's first bar = `first`) |
| V270-2 | Sessions from SPY daily bars, audit session hours, coverage and the 2018+ half-day check | 1 | opus | C `ta/sessions.py`, C `T/test_sessions.py` | `sessions.FULL_BARS = 26`, `HALF_BARS = 14`; `@dataclass(frozen=True) AuditSession(day: date, open: datetime, close: datetime, bars: int, half: bool)` with `hours() -> intraday_trend.SessionHours`; `spy_sessions(spy_daily: pd.DataFrame, start: date, end: date) -> list[date]`; `bar_counts(bars_rth: pd.DataFrame) -> dict[date, int]`; `audit_sessions(days: Sequence[date], counts: Mapping[date, int]) -> list[AuditSession]` (days with 0 bars omitted); `session_bars(bars_rth: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.DataFrame` (OHLCV + `session` (date) + `bar_no` (int), bars with `open <= t` and `t + 15min <= close`); `@dataclass(frozen=True) CoverageYear(year: int, expected: int, present: int, missing: tuple[date, ...], short: tuple[tuple[date, int], ...])` with `to_dict()`; `coverage(expected_days: Sequence[date], counts: Mapping[date, int], *, expected_bars: tuple[int, ...] = (1,)) -> list[CoverageYear]`; `coverage_stops(rows: Sequence[CoverageYear], *, max_missing: int = 2) -> list[str]`; `half_day_mismatches(sessions: Sequence[AuditSession]) -> list[str]` |
| V270-3 | Causal running peak (re-arm / ATH) and drawdown truth episodes | 1 | opus | C `ta/peaks.py`, C `ta/general_truth.py`, C `T/test_general_truth.py` | `peaks.TRIGGER = 0.10`, `peaks.REARM = 0.20`; `peaks.running_peak(closes: pd.Series, *, rearm: float \| None = REARM, trigger: float = TRIGGER) -> pd.Series`; `general_truth.BEAR_DEPTH = 0.20`, `CORRECTION_DEPTH = 0.10`; `@dataclass(frozen=True) TruthEpisode(kind: str, peak: date, trough: date, end: date \| None, peak_close: float, trough_close: float, depth: float, sessions: int)` (`kind` `"bear"`/`"correction"`; `end` None = still open; `sessions` = trough position − peak position) with `to_dict()`; `drawdown_episodes(closes: pd.Series, *, anchor: str = "rearm") -> list[TruthEpisode]` (`anchor` `"rearm"`/`"ath"`); `scored_episodes(episodes, start: date, end: date) -> list[TruthEpisode]` (complete, peak ≥ start, trough ≤ end) |
| V270-4 | Zigzag legs and labels; general 10% swings with length groups | 1 | sonnet | C `ta/zigzag.py`, C `T/test_zigzag.py` | `@dataclass(frozen=True) zigzag.Leg(start: int, end: int, direction: str)` (bars in `(start, end]`); `zigzag_legs(values: Sequence[float], pct: float) -> list[Leg]`; `leg_labels(legs: Sequence[Leg], n: int) -> list[str]` (position 0 takes the first leg's direction); `GENERAL_PCT = 0.10`; `LENGTH_GROUPS = ("<20", "20-60", ">60")`; `general_swings(closes: pd.Series, pct: float = GENERAL_PCT) -> pd.DataFrame` (index = closes.index; columns `truth`, `swing_len`, `length_group`) |
| V270-5 | Intraday truth: seeded 0.4% session zigzag, turns, per-session table | 1 | opus | C `ta/intraday_truth.py`, C `T/test_intraday_truth.py` | `ZIGZAG_PCT = 0.004`; `VOL_GROUPS = ("low", "mid", "high")`; `session_legs(closes: Sequence[float], prior_close: float, pct: float = ZIGZAG_PCT) -> list[Leg]` (position 0 = the seed); `truth_frame(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame` (index bar start; columns `truth`, `leg_id`, `leg_len`, `turn` (bool), `session`, `bar_no`); `session_table(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame` (index session date; `range_pct`, `vol_group`, `coarse`, `open_to_close`, `legs`); `prior_closes(bars: pd.DataFrame) -> dict[date, float]` (last close of the previous session in `bars`) |
| V270-6 | General detectors: G0 adapter (v244 labelling) and G1–G4 | 2 | opus | C `ta/general_detectors.py`, C `T/test_general_detectors.py` | `WINDOW_BARS = bear_regime.MIN_BARS + 40`; `g0_keys(spy: pd.DataFrame, vix: pd.DataFrame \| None, *, sessions: Sequence[pd.Timestamp] \| None = None) -> pd.Series` (episode key per D); `g0_state(key: str) -> str`; `g0_states(keys: pd.Series) -> pd.Series`; `g0_episodes(keys: pd.Series) -> list[regime_episodes.Episode]`; `g1_raw(spy) -> pd.Series`, `g2_raw(spy) -> pd.Series`, `g3_raw(spy, vix) -> pd.Series`, `g4_raw(spy) -> pd.Series` (raw state per D from bars ≤ s); `GENERAL_DETECTORS = ("G0", "G1", "G2", "G3", "G4")`; `GATED_GENERAL = ("G1", "G3", "G4")`; `HAS_UP = {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}`; `raw_labels(detector: str, spy, vix, *, sessions=None) -> pd.Series` (G0: episode keys); `confirmed(detector: str, raw: pd.Series) -> pd.Series`; `general_states(detector: str, spy, vix, *, sessions=None) -> pd.Series` |
| V270-7 | Intraday D0: vectorised v259 adapter and its `classify` parity check | 2 | opus | C `ta/intraday_detectors.py`, C `T/test_intraday_d0.py` | `session_vwap(bars: pd.DataFrame) -> pd.Series`; `_states_from_raw(raw: pd.Series, bars: pd.DataFrame) -> pd.Series` (per-session confirm + `state_before`); `d0_states(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series`; `d0_parity(bars_rth: pd.DataFrame, bars: pd.DataFrame, sessions: Sequence[AuditSession], sample: Sequence[AuditSession]) -> list[str]` (ValueError on a sample day before 2018-01-01) |
| V270-8 | Intraday D1–D3 | 2 | opus | M `ta/intraday_detectors.py`, C `T/test_intraday_d123.py` | `D2_BAND = 0.25`; `OPENING_BARS = 2`; `d1_states`, `d2_states`, `d3_states(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series`; `INTRADAY_DETECTORS = ("D0", "D1", "D2", "D3")`; `GATED_INTRADAY = ("D1", "D2", "D3")`; `intraday_states(detector: str, bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series` |
| V270-9 | No-lookahead perturbation harness for all nine detectors | 2 | opus | C `ta/lookahead.py`, C `T/test_lookahead.py` | `NOISE_SEED = 42`; `noise_after(frame: pd.DataFrame, cut: pd.Timestamp, *, inclusive: bool, seed: int = NOISE_SEED) -> pd.DataFrame`; `general_cuts(index: pd.DatetimeIndex, n: int = 12, *, seed: int = NOISE_SEED) -> list[pd.Timestamp]`; `intraday_cuts(sessions: Sequence[AuditSession], n: int = 12, *, seed: int = NOISE_SEED) -> list[pd.Timestamp]` (half of them mid-session); `general_failures(detector: str, spy, vix, cuts, *, lookback: int = 30, seed: int = NOISE_SEED) -> list[str]`; `intraday_failures(detector: str, bars: pd.DataFrame, sessions, cuts, *, seed: int = NOISE_SEED) -> list[str]` |
| V270-10 | General Stage 1 metrics and gate | 3 | opus | C `ta/general_metrics.py`, C `T/test_general_metrics.py` | `LAG_MARGIN = 5`; `FA_RATIO = 1.5`; `@dataclass(frozen=True) EpisodeHit(episode: TruthEpisode, hit: bool, entry_lag: int, bottom_risk: float \| None, exit_lag: int \| None)`; `score_episodes(states: pd.Series, episodes: Sequence[TruthEpisode], closes: pd.Series, *, has_up: bool) -> list[EpisodeHit]`; `false_alarms(states: pd.Series, episodes: Sequence[TruthEpisode]) -> list[tuple[date, date]]`; `swing_agreement(states: pd.Series, swings: pd.DataFrame) -> dict[str, dict]` (keys `"all"` + `LENGTH_GROUPS`; values `{"share", "n", "unknown"}`); `@dataclass GeneralScore(...)` with `to_dict()` and `from_dict()`; `score_general(detector: str, states, episodes, closes, swings, *, has_up: bool, all_episodes: Sequence[TruthEpisode]) -> GeneralScore`; `stage1_general_gate(challenger: GeneralScore, baseline: GeneralScore) -> tuple[bool, list[str]]` |
| V270-11 | Intraday Stage 1 metrics and gate | 3 | opus | C `ta/intraday_metrics.py`, C `T/test_intraday_metrics.py` | `LAG_MARGIN_BARS = 1`; `WHIPSAW_RATIO = 1.5`; `agreement(states: pd.Series, truth: pd.DataFrame, *, mask: pd.Series \| None = None) -> dict`; `@dataclass(frozen=True) TurnLag(at: pd.Timestamp, direction: str, lag: int, hit: bool)`; `turn_lags(states, truth) -> list[TurnLag]`; `whipsaw(states, truth) -> float \| None`; `first_hour(states, truth) -> dict`; `session_direction(states, table: pd.DataFrame, *, column: str = "open_to_close") -> dict`; `@dataclass IntradayScore(...)` with `to_dict()`/`from_dict()`; `score_intraday(detector: str, states, truth, table) -> IntradayScore`; `stage1_intraday_gate(challenger: IntradayScore, baseline: IntradayScore) -> tuple[bool, list[str]]` |
| V270-12 | Stage 2 forecast: forward returns, block bootstrap, spread gate | 3 | opus | C `ta/forecast.py`, C `T/test_forecast.py` | `GENERAL_HORIZON = 20`; `INTRADAY_HORIZON = 4`; `BLOCK_GENERAL = 20`; `MAX_ABSTAIN = 0.50`; `general_forward(closes: pd.Series, horizon: int = GENERAL_HORIZON) -> pd.Series`; `intraday_forward(bars: pd.DataFrame, horizon: int = INTRADAY_HORIZON) -> pd.Series`; `general_blocks(index: pd.DatetimeIndex, size: int = BLOCK_GENERAL) -> pd.Series`; `intraday_blocks(bars: pd.DataFrame) -> pd.Series`; `spread(states, fwd, *, up: str, down: str) -> float \| None`; `block_bootstrap(states, fwd, blocks, *, up, down, n_resamples=RESAMPLES, seed=SEED) -> np.ndarray`; `one_sided_p(draws: np.ndarray, *, null_at_or_above: bool) -> float \| None`; `@dataclass ForecastResult(...)` with `to_dict()`; `forecast(detector, states, baseline_states, fwd, blocks, *, has_up: bool, baseline_has_up: bool = False) -> ForecastResult`; `stage2_gate(result: ForecastResult) -> tuple[bool, list[str]]` |
| V270-13 | Stage 3 trade loading, tagging and in-memory q-values | 3b | opus | C `ta/trade_split.py`, C `ta/family.py`, C `T/test_trade_split.py` | `MIN_AGAINST = 30`; `Q_MAX = 0.10`; `@dataclass(frozen=True) TaggedTrade(entry_date: str, signal_date: str, direction: str, r_multiple: float, label: str)`; `load_trade_rows(path: Path, *, end: date = END, time_field: str = "signal_date", r_field: str = "r_multiple") -> tuple[list[dict], dict[str, int]]` (rows kept, drop counts); `tag(rows, states: pd.Series, *, time_field: str = "signal_date", r_field: str = "r_multiple") -> list[TaggedTrade]`; `against(trade: TaggedTrade) -> bool`; `@dataclass SplitResult(...)` with `to_dict()`; `split(detector: str, trades: Sequence[TaggedTrade], direction: str) -> SplitResult` (bootstrap for `"bullish"` only); `stage3_gate(result: SplitResult, baseline: SplitResult, q: float \| None) -> tuple[bool, list[str]]`; `family.comparison_id(part: str, stage: int, detector: str) -> str` (`"v270-<part>-s<stage>-<detector>"`); `family.qvalues(comparisons: Sequence[Mapping]) -> dict[str, float]` |
| V270-13b | Stage 3 split, week-cluster bootstrap and gate | 3b | opus | M `ta/trade_split.py`, C `T/test_trade_split_gate.py` | `week_draws(...)` (wraps `stats.week_cluster_bootstrap_sums`, pinned to `week_cluster_bootstrap` at the same seed); `@dataclass SplitResult(...)` with `to_dict()` carrying `"p"`; `split(detector, trades, direction) -> SplitResult`; `stage3_gate(result, baseline, q) -> tuple[bool, list[str]]`; `family.qvalues` returns `dict[str, float \| None]` |
| V270-14 | General script: inputs, hash pin, Stage 0 (2008 episodes, coverage, G0 parity, perturbation) | 4 | opus | C `GS`, C `T/test_trend_audit_general.py`, M `scripts/research/README.md`, M `.gitignore` (adds `data/research/`) | `GS.WORK_DIR = ROOT / "data/research/v270/general"`; `GS.load_inputs(cache_dir: Path) -> tuple[pd.DataFrame, pd.DataFrame]` (cut at END); `GS.stage0(spy, vix, work_dir: Path) -> dict` (writes `stage0.json`, `stage0.md`; `{"ok": bool, "problems": [...], ...}`); `GS.require_ok(work_dir: Path, stage: int) -> dict` (raises `SystemExit(2)` with the reason); `GS.write_outputs(work_dir: Path, stage: int, payload: dict, markdown: str) -> None`; `GS.build_parser()`, `GS.main(argv=None) -> int` (subcommand `stage0`) |
| V270-15 | General script Stage 1: raw labels checkpointed per detector × year, truth, scores, gate, ATH sensitivity | 4 | opus | M `GS`, M `T/test_trend_audit_general.py` | `GS.raw_labels_checkpointed(spy, vix, work_dir: Path) -> dict[str, pd.Series]` (checkpoint key `"<det>:<year>"`); `GS.stage1(spy, vix, work_dir: Path) -> dict` (writes `stage1.json` with `"scores"`, `"ath_scores"`, `"passers"`, `"gate"`, `stage1.md`); subcommand `stage1` |
| V270-16 | General script Stages 2–3 and the family q-value command | 4 | opus | M `GS`, M `T/test_trend_audit_general.py` | `GS.stage2(spy, vix, work_dir: Path) -> dict` (`stage2.json` with `"results"`, `"passers"`, `"comparisons": [{"id","p"}]`); `GS.stage3(spy, vix, work_dir: Path, trades: Path) -> dict` (`stage3.json`, same keys plus `"trades_sha256"`); `GS.family(general_dir: Path, intraday_dir: Path, out_dir: Path) -> dict` (`family.json`, `family.md`; final Stage 3 verdicts with q); subcommands `stage2`, `stage3 --trades PATH`, `family --intraday-dir DIR` |
| V270-17 | Intraday script: inputs, hash pin, Stage 0, states checkpointed per detector × month, Stage 1 | 4 | opus | C `IS`, C `T/test_trend_audit_intraday.py`, M `scripts/research/README.md` | `IS.WORK_DIR = ROOT / "data/research/v270/intraday"`; `IS.PARITY_START = date(2019, 11, 18)`, `IS.PARITY_SESSIONS = 20`; `IS.load_inputs(store: str \| None = None, cache_dir: Path = frd.CACHE_DIR) -> tuple[pd.DataFrame, pd.DataFrame, list[AuditSession]]` (rth frame cut at END, session_bars, sessions); `IS.stage0(bars_rth, bars, sessions, work_dir) -> dict`; `IS.states_checkpointed(bars, sessions, work_dir) -> dict[str, pd.Series]` (key `"<det>:<YYYY-MM>"`); `IS.stage1(bars, sessions, work_dir) -> dict`; `IS.build_parser()`, `IS.main(argv=None) -> int`; uses `GS.require_ok` and `GS.write_outputs` |
| V270-18 | Intraday script Stage 2 and conditional Stage 3 (explicit stop without Plan B rows) | 4 | opus | M `IS`, M `T/test_trend_audit_intraday.py` | `IS.stage2(bars, sessions, work_dir) -> dict` (`stage2.json`, same shape as the general one); `IS.FILL_FIELD = "issued_at"`, `IS.R_FIELD = "r_net"`; `IS.stage3(bars, sessions, work_dir, trades: Path \| None) -> dict` (`{"status": "blocked", ...}` and exit code 3 when `trades` is None or missing); subcommands `stage2`, `stage3 [--trades PATH]` |
| V270-19 | Run general Stage 0 on real data; create the results doc | 5 | sonnet | C `RD` | `RD` sections: `## Stage 0`, `## Part 1 — General trend`, `## Part 2 — Daily (intraday) trend`, `## Multiple comparisons`, `## Verdicts`, `## Reproduction` |
| V270-20 | Run general Stages 1–2; record tables and gates | 5 | sonnet | M `RD` | - |
| V270-21 | Pinned TRAIN backtest with trade rows; general Stage 3 | 5 | sonnet | M `RD` | the trades JSONL path and sha256 in `RD` § Reproduction |
| V270-22 | Run intraday Stages 0–2; record | 5 | sonnet | M `RD` | - |
| V270-23 | Intraday Stage 3, conditional on v259 Plan B (explicit stop) | 5 | sonnet | M `RD` | - |
| V270-24 | Family q-values, verdicts, reproduction block, ledger rows | 5 | sonnet | M `RD`, M `docs/superpowers/results/preregistration-ledger.jsonl` | ledger ids `v270-general-stages-1-2`, `v270-general-stage-3`, `v270-intraday-stages-1-2` (+ `v270-intraday-stage-3` only once intraday Stage 3 ran) |

## Context refs

```text
V270-1 | part: 1 | code: +swingbot/core/backtesting/trend_audit/__init__.py, +swingbot/core/backtesting/trend_audit/states.py, +tests/trend_audit/__init__.py, +tests/trend_audit/test_states.py, tests/suites.toml, swingbot/core/market/intraday_trend.py::_changes | spec: Data and windows; Part 1 — General trend; Detectors (all fed bars `<= t` only) | needs: -
V270-2 | part: 1 | code: +swingbot/core/backtesting/trend_audit/sessions.py, +tests/trend_audit/test_sessions.py, swingbot/core/market/intraday_trend.py::SessionHours, swingbot/core/market/session.py::is_early_close, scripts/data/check_history_store.py::session_counts, swingbot/core/marketdata/history_store.py::load | spec: Data and windows; Stage 0 — baseline check (before any scoring); Corrections from the code brief (2026-12-10, author's calls) | needs: V270-1
V270-3 | part: 1 | code: +swingbot/core/backtesting/trend_audit/peaks.py, +swingbot/core/backtesting/trend_audit/general_truth.py, +tests/trend_audit/test_general_truth.py | spec: Truth (hindsight, close-to-close on SPY adjusted close); Scoring calls (author's, after the builder check — correct in review); Panel review | needs: V270-1
V270-4 | part: 1 | code: +swingbot/core/backtesting/trend_audit/zigzag.py, +tests/trend_audit/test_zigzag.py | spec: Truth (hindsight, close-to-close on SPY adjusted close); Truth (hindsight) | needs: V270-1
V270-5 | part: 1 | code: +swingbot/core/backtesting/trend_audit/intraday_truth.py, +tests/trend_audit/test_intraday_truth.py | spec: Truth (hindsight); Metrics | needs: V270-2, V270-4
V270-6 | part: 2 | code: +swingbot/core/backtesting/trend_audit/general_detectors.py, +tests/trend_audit/test_general_detectors.py, swingbot/core/market/bear_regime.py::classify, swingbot/core/market/regime_episodes.py::confirmed_episodes, swingbot/core/market/regime_episodes.py::episode_key, scripts/research/regime_base_rates.py::_label_at, tests/regime/test_regime_base_rates.py | spec: Part 1 — General trend; Data and windows | needs: V270-1, V270-3
V270-7 | part: 2 | code: +swingbot/core/backtesting/trend_audit/intraday_detectors.py, +tests/trend_audit/test_intraday_d0.py, swingbot/core/market/intraday_trend.py::bar_table, swingbot/core/market/intraday_trend.py::classify, swingbot/core/market/intraday_trend.py::usable_bars, tests/market/test_intraday_trend_classify.py | spec: Detectors (all fed bars `<= t` only); Stage 0 — baseline check (before any scoring) | needs: V270-1, V270-2
V270-8 | part: 2 | code: swingbot/core/backtesting/trend_audit/intraday_detectors.py, +tests/trend_audit/test_intraday_d123.py | spec: Detectors (all fed bars `<= t` only) | needs: V270-7
V270-9 | part: 2 | code: +swingbot/core/backtesting/trend_audit/lookahead.py, +tests/trend_audit/test_lookahead.py, tests/market/test_fib_continuation.py | spec: Stage 0 — baseline check (before any scoring); Anti-goals (a failure even if it runs) | needs: V270-6, V270-8
V270-10 | part: 3 | code: +swingbot/core/backtesting/trend_audit/general_metrics.py, +tests/trend_audit/test_general_metrics.py | spec: Metrics; Stage 1 gate (fixed); Scoring calls (author's, after the builder check — correct in review) | needs: V270-3, V270-4
V270-11 | part: 3 | code: +swingbot/core/backtesting/trend_audit/intraday_metrics.py, +tests/trend_audit/test_intraday_metrics.py | spec: Metrics; Stage 1 gate (fixed) | needs: V270-5
V270-12 | part: 3 | code: +swingbot/core/backtesting/trend_audit/forecast.py, +tests/trend_audit/test_forecast.py, scripts/research/regime_base_rates.py::forward_returns | spec: Stage 2 — Forecast (only Stage-1 passers and the baseline); Scoring calls (author's, after the builder check — correct in review) | needs: V270-1
V270-13 | part: 3b | code: +swingbot/core/backtesting/trend_audit/trade_split.py, +swingbot/core/backtesting/trend_audit/family.py, +tests/trend_audit/test_trade_split.py, swingbot/core/backtesting/instrument/stats.py::week_cluster_bootstrap, swingbot/core/backtesting/instrument/stats.py::ledger_qvalues, scripts/backtest/run_backtest_range.py::write_trades_jsonl | spec: Stage 3 — Trades (Stage-2 passers, compared against the baseline); Corrections from the code brief (2026-12-10, author's calls) | needs: V270-1
V270-13b | part: 3b | code: swingbot/core/backtesting/trend_audit/trade_split.py, +tests/trend_audit/test_trade_split_gate.py, swingbot/core/backtesting/instrument/stats.py::week_cluster_bootstrap | spec: Stage 3 — Trades (Stage-2 passers, compared against the baseline) | needs: V270-13
V270-14 | part: 4 | code: +scripts/research/trend_audit_general.py, +tests/trend_audit/test_trend_audit_general.py, scripts/research/README.md, scripts/research/regime_base_rates.py::check_hashes, scripts/research/regime_base_rates.py::labelled, scripts/data/fetch_regime_data.py, scripts/reports/reconcile/checkpoint.py::JsonlCheckpoint, tests/regime/test_regime_base_rates.py | spec: Stage 0 — baseline check (before any scoring); Deliverables | needs: V270-2, V270-6, V270-9
V270-15 | part: 4 | code: scripts/research/trend_audit_general.py, tests/trend_audit/test_trend_audit_general.py | spec: Part 1 — General trend; Metrics; Stage 1 gate (fixed); Deliverables | needs: V270-14, V270-10, V270-3, V270-4
V270-16 | part: 4 | code: scripts/research/trend_audit_general.py, tests/trend_audit/test_trend_audit_general.py | spec: Stage 2 — Forecast (only Stage-1 passers and the baseline); Stage 3 — Trades (Stage-2 passers, compared against the baseline) | needs: V270-15, V270-12, V270-13
V270-17 | part: 4 | code: +scripts/research/trend_audit_intraday.py, +tests/trend_audit/test_trend_audit_intraday.py, scripts/research/README.md, swingbot/core/marketdata/history_store.py::load | spec: Part 2 — Daily (intraday) trend; Stage 0 — baseline check (before any scoring); Data and windows | needs: V270-5, V270-8, V270-9, V270-11, V270-14
V270-18 | part: 4 | code: scripts/research/trend_audit_intraday.py, tests/trend_audit/test_trend_audit_intraday.py | spec: Stage 2 — Forecast (only Stage-1 passers and the baseline); Stage 3 — Trades (Stage-2 passers, compared against the baseline) | needs: V270-17, V270-12, V270-13
V270-19 | part: 5 | code: +docs/superpowers/results/2026-12-10-v270-trend-audit.md, docs/superpowers/results/2026-11-23-v244-regime-base-rates.md | spec: Stage 0 — baseline check (before any scoring); Deliverables | needs: V270-14
V270-20 | part: 5 | code: docs/superpowers/results/2026-12-10-v270-trend-audit.md | spec: Part 1 — General trend; Stage 2 — Forecast (only Stage-1 passers and the baseline) | needs: V270-16, V270-19
V270-21 | part: 5 | code: docs/superpowers/results/2026-12-10-v270-trend-audit.md, scripts/backtest/run_backtest_range.py | spec: Stage 3 — Trades (Stage-2 passers, compared against the baseline) | needs: V270-20
V270-22 | part: 5 | code: docs/superpowers/results/2026-12-10-v270-trend-audit.md | spec: Part 2 — Daily (intraday) trend; Stage 2 — Forecast (only Stage-1 passers and the baseline) | needs: V270-18, V270-19
V270-23 | part: 5 | code: docs/superpowers/results/2026-12-10-v270-trend-audit.md, docs/superpowers/plans/2026-11-30-v259-intraday-replay-shot_0-index.md | spec: Stage 3 — Trades (Stage-2 passers, compared against the baseline); Corrections from the code brief (2026-12-10, author's calls) | needs: V270-22
V270-24 | part: 5 | code: docs/superpowers/results/2026-12-10-v270-trend-audit.md, docs/superpowers/results/preregistration-ledger.jsonl, swingbot/core/backtesting/instrument/stats.py::append_ledger_row | spec: Stage 3 — Trades (Stage-2 passers, compared against the baseline); Deliverables | needs: V270-21, V270-23
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-10-v270-trend-detection-audit_1-truth.md` | V270-1..V270-5 | package skeleton, sessions and coverage, both hindsight truths |
| 2 | `2026-12-10-v270-trend-detection-audit_2-detectors.md` | V270-6..V270-9 | G0–G4, D0–D3, no-lookahead perturbation |
| 3 | `2026-12-10-v270-trend-detection-audit_3-scoring.md` | V270-10..V270-12 | Stage 1 metrics and gates, Stage 2 forecast |
| 3b | `2026-12-10-v270-trend-detection-audit_3b-trades.md` | V270-13..V270-13b | Stage 3 trade split, bootstrap, gate and q-values |
| 4 | `2026-12-10-v270-trend-detection-audit_4-scripts.md` | V270-14..V270-18 | the two checkpointed research scripts |
| 5 | `2026-12-10-v270-trend-detection-audit_5-runs.md` | V270-19..V270-24 | real-data runs through `backtest-runner`, results doc, ledger rows |

## Handoff

Partner decisions (2026-12-10), binding on every part:

- **Three stages, staged and gated.** Stage 2 runs only Stage-1 passers plus
  the baseline. Stage 3 runs only Stage-2 passers plus the baseline. A stage
  with no passers ends that part's chain, and the results doc says so.
- **G2 is reference-only** (it restates the truth) and is never passed. **G4
  (classic 200-day rule) was added** after the panel. Gated general
  challengers: G1, G3, G4.
- **Stage 3 is a label split of the bot's own trades**, not the idea screen.
  It is descriptive with a fixed pass rule, and a pass licenses only a
  follow-on brainstorm.
- **Every stage ends at 2023-12-31**, Stage 3 included. VALIDATION and the
  holdout are never read.
- **Intraday Stage 3 is blocked until v259 Plan B ships** its replay rows.
  V270-23 is conditional: without Plan B's rows it records the stop and
  writes no `v270-intraday-stage-3` ledger row. The plan closes out with
  Part 2 at Stage 2.

Writer's calls (from the spec's "Left to the builder" and gaps the spec leaves
open, flagged for review):

- Package home `swingbot/core/backtesting/trend_audit/` instead of a new
  `swingbot/core/research/`. A twelfth top-level package would need
  `CLAUDE.md`, `AGENTS.md` and `architecture.md` edits.
- `tests/trend_audit/` joins `backtesting-l-z`. `market-signals` holds 1042 of
  1200 tests, so adding about 150 would push it to the cap.
- Truth peak: the panel's re-arm rule is primary. The older "Scoring calls"
  bullet about an all-time-high peak becomes the descriptive ATH table.
- Exit lag: G0 counts to its first confirmed NEUTRAL (NORMAL). Three-state
  detectors count to their first confirmed UP. The intraday lag counts a
  missed turn at its full leg length, mirroring the general rule. A truth
  episode still open at 2023-12-31 is listed and not scored. Swing agreement
  scores G0's NORMAL as NEUTRAL (half credit).
- Win = `r_multiple > 0`. Bottom risk is measured at close `s`.
- Stage 0 adds a 2018+ cross-check of the "14 bars = half day" rule against
  `session.is_early_close`, so the spec's own correction is verified before any
  pre-2018 session close is trusted.
- If general Stage 2 has no passer, V270-21 skips the backtest and the
  `v270-general-stage-3` ledger row records `n: 0`, "not run: no Stage-2
  passer".
