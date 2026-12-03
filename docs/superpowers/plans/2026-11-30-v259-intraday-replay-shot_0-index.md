# v259 Plan B — Intraday replay and the shot (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor · ui minor
**Edge:** expectancy
**Screen:** exempt (post-signal)
**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Brief:** `.superpowers/briefs/2026-11-30-v259-intraday-replay-shot.md`
**Scope:** Plan B of two from this spec (§ Build order): § 4.1–4.4 with the § 4.5 corrections (authoritative where they disagree with older text), the "Screen ruling" methodology note, Testing "Replay". Plan A ([index](2026-11-30-v259-intraday-trend-shadow_0-index.md)) ships the reader, the gate, shadow and the surfaces; this plan consumes only its `intraday_trend.py` and `intraday_gate.py` contracts and flips one of its pins.

## Goal

Plan A puts the intraday trend gate in production in `shadow`: every plan
is stamped with what the gate *would* have done, and nothing is held. Turning
it `on` for a direction needs evidence the live book cannot give: shadow
stamps are a few weeks of one market, and the 2026 holdout is being lived
through. The spec predicts that entries taken against SPY's 15-minute trend
have lower ExpR than the rest, so holding them back raises pooled ExpR with
win rate no lower. Today's replay cannot test that at all. `scan_replay`
scans once per completed daily bar at 22:00 UTC, after the close, so the
intraday trend it would read is always the session's last one. A rule that
acts during the session is unreachable by construction.

This plan builds an `hourly` cadence into `scan_replay` and then runs the
pre-registered shot on it. In the hourly cadence each session is scanned at
the close of every hourly bar before the session close: 10:30 to 15:30 ET on a
normal day, 10:30 to 12:30 on a half day. At each scan, every input sees only
what existed at that minute. The stock, SPY, the sector ETFs and the
reference panel each get a partial daily bar rebuilt from the point-in-time
15-minute store, appended to their completed bars before D. Regime,
breadth, RS, the opex tier and the plan clock are all computed from those
frames. Where live drops the forming bar (the short reference, the strategy
pass), the replay drops it the same way. The gate is the same
`qualify_short_item` call as live, now with an explicit `intraday=` context
built from the scan-time SPY read.

A plan issued at a scan fills on the 15-minute bars that follow it. The rest
of the session is walked at 15-minute resolution (stop before target). It
hands over to the existing daily walkers from D+1, carrying TP1 and the
runner floor across the switch. Hold caps and pending expiry count sessions,
and every row is booked net of frictions. A ticker stopped out at 11:00 can
qualify again at 13:30. Runs checkpoint each finished month together with the
lane state that spans it, and resume byte-identically.

The shot itself follows the methodology unchanged. A frozen pre-registration
(v212 form) and two `OPEN` ledger rows are committed before any TRAIN row is
read. The long arm and the short arm are separate; the short arm pools
base-lane bearish plans with the `short_universe` lane. The arms go through
Stage −1 reachability on the pilot, Stage 0 MDE and Stage 1 plateau on
fold-train (disclosed neighbours EMA 8/21, 9/26, `CONFIRM_BARS` 1 and 3, never
selectable), Stage 2 walk-forward on 2021–2023 and one Stage 3 validation run
on 2024–2025. The v72 gate applies with clause 6 on removed trades only,
delayed trades reported as paired re-pricing, a session-label permutation and
a non-gating week-cluster bootstrap.

It leaves alone the live scan, Plan A's gate and surfaces, the `daily`
cadence (pinned byte-identical), the exit walkers' existing branches,
`measure_arms` routing and Plan A's `excluded` search class.

Success is measured in two ways. Correctness: the truncation test (deleting
every 15-minute bar after a scan time changes nothing), resumed-versus-
uninterrupted parity, `daily` byte-identity and the hand-computed partial bars
all hold. Evidence: each arm ends with a recorded verdict in the ledger and the
results doc. A passing arm licenses the partner to set `INTRADAY_TREND_MODE=on`
with that direction true; a failing arm is closed for this mechanism (§ 4.4).

## Architecture

- **Pure scan-time helpers** `swingbot/core/scanning/scan_replay_intraday.py` (V259B-1, extended by V259B-8): scan times from the 09:30-anchored hourly grid cut strictly before `session_hours(D).close`, the session-trimmed 15-minute window, the partial daily bar and the as-of frames (bars dated < D plus the partial row, never D's completed row). It imports nothing from `scan_replay` (no cycle). V259B-8 adds the per-scan `IntradayContext` builder from config and the SPY 15-minute frame.
- **One walk across two resolutions** (V259B-2, V259B-3, V259B-4): `exit_sim.runner_from_tp1` is a branch-free public wrapper around `_WalkCtx` + `_runner_phase` + `_runner_result`. `swingbot/core/planning/intraday_walk.py` fills on 15-minute bars after the scan time and walks the rest of D at 15-minute resolution (stop and TP1 only, stop first). It hands over at D's daily row: `simulate_exit` for an entry still pending (its loop starts at D+1, expiry in sessions), `simulate_exit_from_fill(fill_index=D row, fill_bar_check=False)` for a filled trade with nothing hit on D, and `runner_from_tp1(tp1_index=D row)` when TP1 banked on D. ATR, pivots and structure therefore come from daily rows only; caps count sessions from the fill session (correction 12). `net_r` books R net through `frictions.net_r_legs`, with commission and short borrow.
- **Replay cadence** `swingbot/core/scanning/scan_replay.py` (V259B-5..V259B-7, V259B-8b, V259B-12): `ReplaySpec.cadence` / `intraday_bars`, new optional fields on `ReplayAlert` / `ReplayExclusion` / `_Day` (all `None` under `daily`), `_Lane.open_at` on exit timestamps, an hourly `_run_lane` loop, `_scan_inputs`, an hourly `_alert` through `intraday_walk`, an explicit `intraday=` on every replay `QualifyContext`, and `lane_state` / `restore_lane` for checkpoints.
- **Bespoke producer** `scripts/backtest/measure_intraday_trend.py` (V259B-11, V259B-11b, V259B-12, V259B-12b, V259B-16, V259B-16b, V259B-17, V259B-17b): refuses without a committed v259 pre-registration, self-enforces the stamp checks `--bespoke-instrument` turns off, sets the arm through config, loads the PIT store per ticker and year, checkpoints month units with lane state, runs stages −1..3, exports `validate_component` arms and writes ledger rows. Statistics live apart in `scripts/backtest/intraday_trend_stats.py` (V259B-13..V259B-15): the baseline-versus-gated join, removed/delayed/unchanged, paired re-pricing, v72 clauses with clause 6 on removed only, the session-label permutation, strata, the week bootstrap and the 2 × slippage line.
- **Evidence and docs** (V259B-18..V259B-24): methodology note, frozen pre-registration and `OPEN` rows, stage runs through `backtest-runner`, verdict rows with BH q-values, results doc beside Plan A's live readback.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-30-v259-intraday-replay-shot_1-partial-bars-and-walk.md` | V259B-1..V259B-4 (incl. V259B-3b) | scan times, partial bars, as-of frames; runner seam; the intraday walk; net R |
| 2 | `2026-11-30-v259-intraday-replay-shot_2-replay-cadence.md` | V259B-5..V259B-7 (incl. V259B-5b) | replay fields and the exit-time open rule; the scan time on every exclusion; hourly driver and scan-time inputs; hourly alerts |
| 3 | `2026-11-30-v259-intraday-replay-shot_3-replay-gate-and-pins.md` | V259B-8..V259B-10 (incl. V259B-8b, V259B-10b) | intraday context in replay and the flipped pin; truncation and per-lane pins; partial-bar reconciliation |
| 4 | `2026-11-30-v259-intraday-replay-shot_4-producer-core.md` | V259B-11..V259B-12b (incl. V259B-11b, V259B-12b) | producer refusals and own stamp check; arms, neighbours, loading; lane state and month unit files; the month-by-month build and resume parity |
| 4b | `2026-11-30-v259-intraday-replay-shot_4b-rows-and-pairing.md` | V259B-13 | rows and pairing, Stage −1 counts, re-pricing (split off so part 4 stays under 1500 lines) |
| 5 | `2026-11-30-v259-intraday-replay-shot_5-shot-statistics.md` | V259B-14..V259B-16b (incl. V259B-16b) | clauses and permutation; strata, bootstrap, slippage; the stage frame and Stage −1; Stages 0–3 |
| 5b | `2026-11-30-v259-intraday-replay-shot_5b-ledger-and-cli.md` | V259B-17, V259B-17b | arms export and ledger rows; the producer CLI (split off so part 5 stays under 1500 lines) |
| 6 | `2026-11-30-v259-intraday-replay-shot_6-preregistration-and-shot.md` | V259B-18..V259B-24 (incl. V259B-19b) | methodology note; run environment, production parity and fingerprint; pre-registration; Stage −1, 0–1, 2, 3 runs; results doc (last task) |

## Global Constraints

- **Plan A first.** Plan B is implemented only after Plan A is merged: V259B-1 imports `intraday_trend.session_hours`, V259B-8 imports `intraday_trend.classify` and `intraday_gate.IntradayContext`, and V259B-8b flips Plan A's pin. Plan A files that do not exist yet in the main tree are written in a task's file list as `- Modify (created by Plan A V259-11): \`path\`` (not `- Modify: \`path\``), so `plan_lint.py` does not flag them.
- **Frozen reader constants** (spec § 1, Plan A): `EMA_FAST` 9, `EMA_SLOW` 21, `CONFIRM_BARS` 2, `OPENING_BARS` 2, `STALE_MINUTES` 30, `HISTORY_SESSIONS` 10. Only the producer's `reader_constants` context manager changes them, only for the four disclosed neighbours, and always restores them.
- **NO-LOOKAHEAD** (`docs/claude/architecture.md`): an hourly scan at `scan_time` reads daily rows dated < D plus the partial bar built from 15-minute bars with `start + 15 min <= scan_time`, trimmed to `session_hours(D)`. D's completed daily row is never in an hourly as-of frame (correction 13). The scenario's current price is the last closed 15-minute close (`live_prices={}` reads the partial row's Close). Store frames are naive America/New_York, labelled at bar **start**.
- **Half days** (correction 1): scan times are hourly closes **strictly before** `session_hours(D).close`; never trim by `history_store.load(session="rth")` alone (it ignores early closes). Scans start at or after 2018-06-01 (`session.NYSE_FIRST_DATE` is 2018-01-01).
- **Per-lane fidelity** (correction 10): the replay passes the aware-UTC scan time as `now` into the same functions live uses (`scan_run._short_reference`, `short_reference.align_completed`, `strategy_pass.completed_frame`), so the forming bar is dropped exactly where live drops it. V259B-9 pins the choice per input.
- **`daily` cadence is byte-identical**: every new field defaults to `None` / `"daily"`, `daily` code paths are untouched, and the existing replay tests (`tests/backtesting/test_measure_short_universe.py`, `tests/scanning/test_v192_live_replay_parity.py`, `scripts/data/build_shock_replay_fixture.py`'s recorded fixture) stay green unchanged. With `INTRADAY_TREND_MODE=off` the hourly replay of a fixed fixture is identical twice.
- **Walk conventions** (§ 4.1, correction 2, 12), recorded in the pre-registration: a market plan fills at the Open of the first 15-minute bar after the scan time. Stop-entry and limit plans trigger on D's 15-minute bars after the scan time, then on daily bars from D+1. v180 next-open and v192 waiting plans keep their next-session-open rule. Pending invalidation is checked on D's session close (the last session 15-minute Close), then daily. D's 15-minute segment checks stop and TP1 only, stop first on the same bar; break-even, stall and acceptance rules start at D+1, as in v232's from-fill walk. The hold cap counts sessions from the fill session, through `exit_sim._hold_cap_bars`. `exit_sim.simulate_exit` (C 13), `_single_leg_exit_walk` (C 14) and `_pre_tp1_phase` (C 12) gain no branch.
- **Frictions** (correction 3): the shot books every row as R net of frictions through `swingbot/core/edge/frictions.py` (`net_r_legs`; entry and exits slipped against the trade, one round-trip commission; shorts pay `borrow_r`). The producer stamps `provenance["r_basis"] = "net"`. A 2 × slippage line is printed beside each result and never gates.
- **Pairing** (correction 4): under `hourly`, `ReplayAlert.arm_trade()` sets `entry_date` to the issue time `"YYYY-MM-DDTHH:MM"` (naive NY), so `arms.pairing.index_by_key` never sees a duplicate; `stats.iso_week_key` reads `[:10]`. Removed and delayed come from a join on `(ticker, strategy, horizon_key, direction, decision_date)`: removed = baseline only; delayed = issued in the gated run at a later scan, at any entry (spec § 4.5 item 4, clarified 2026-12-03).
- **Arms are separate runs.** One run per (arm, lane): baseline (`off`), `long` (`on`, `INTRADAY_TREND_LONG` true), `short` (`on`, `INTRADAY_TREND_SHORT` true). The long arm reads the base lane's bullish rows. The short arm pools the base lane's bearish rows and the `short_universe` extra lane (`replay_extra_short_scan`, partner 2026-12-02). A short result never changes the long decision.
- **Checkpoints** (`working-conventions.md` § Long runs must checkpoint): the unit is one (run, calendar month) of the whole universe. The replay's cross-ticker inputs (breadth over the base set, the extra lane's reference panel) rule out ticker units. Data is still loaded per ticker and year (correction 14). Each unit persists its rows **and** the lane state (`MemoryState.entries`, `open_until`) under `logs/`, written `.tmp` then replaced, keyed by a fingerprint that includes `provenance.code_hash()`. A restart prints `resuming: n/N units restored`, runs over a few minutes print a percent, and the directory is removed on completion.
- **Bespoke instrument** (correction 7): `validate_component.py --bespoke-instrument "hourly intraday cadence (v259)"`. The producer refuses on its own: window contact, engine hash, universe and horizon width (full PIT universe × all 10 horizons from stage 0 on; the pilot's 10 tickers at Stage −1), and a pre-registration file not tracked and clean in git (precedent `measure_confluence_limit.require_preregistration`). No `measure_arms` routing, no reachability reclassification.
- **Stage −1 refusal token** is `refused:zero-diff` (correction 6). **Windows** are `swingbot/core/backtesting/arms/windows.py` `STAGES` (correction 5): pilot 2018-06-01..2020-12-31 (10 tickers), fold-train 2018-06-01..2022-12-31, walk-forward 2021/2022/2023, validation 2024-01-01..2025-12-31.
- **Pre-registration and ledger** (correction 8): `docs/superpowers/results/<date>-v259-preregistration.md` (v212 form) committed before any TRAIN row, with the root `data/market_data_pit/`, the three `_integrity.json` `manifest_sha256` values, the universe rule, the volume and instrument conventions, the walk conventions and the constants. Ledger rows are append-only: `OPEN` rows `v259-long-open` / `v259-short-open` (`p: null`) at freeze, verdict rows `v259-long` / `v259-short` with BH q-values (`stats.ledger_qvalues`) at verdict time, instrument `"v2"` and `data_source` `"alpaca"` (v212 precedent), bespoke reason in the doc.
- **Closed pre-registrations never re-run**: Stage 3 is one budgeted run (the producer refuses when `stage3.json` exists); a failed arm is closed (§ 4.4); a different grid, window, threshold or name is not a new mechanism.
- **Replay stamps carry no `first_held_at`** (correction 9): the replay's `IntradayContext.prior_holds` is empty; re-issue lineage exists only through the `MemoryState` confirmation revoke.
- **Complexity < 15** for every function written or changed (`python scripts/dev/complexity_gate.py`). `scan_replay` functions are A/B today; grow them through helpers.
- **Suites:** new tests go in existing directories: `tests/scanning/` (suite `scanning`), `tests/planning/test_i*.py` (suite `planning`), `tests/backtest_scripts/` (suite `backtest-scripts`), `tests/hooks/` (as exists). No new `tests/` directory. A suite past `max_tests` is split by feature, never raised.
- **Verification per task:** `python scripts/dev/testrun.py file <test>`. No task runs the full suite; CI does. Plan B's code and tests touch no database. The shot's universe reads the watchlist from Postgres (`load_watchlist`), so V259B-19 runs `/replicate-prod-db` once before the freeze. Every producer call in part 6 then goes through the git-ignored `logs/v259-run.py`, which points `DATABASE_URL` at the replica.
- **Long runs** (V259B-20..V259B-23) go to the `backtest-runner` agent, one stage-and-arm unit per dispatch, from the plan's worktree; evidence JSON lands in `docs/superpowers/results/v259/`.
- **No version bump in any task:** `/close-out` resolves `Bump:`.
- Work in the plan's worktree; each task ends in its own scoped commit there. Nothing is committed on `main` by an implementer.

## Contracts

Final names and signatures. A part may add private helpers, never change these.

Consumed from Plan A (interface only; see Plan A index § Contracts and `_3b-qualify-gate.md`):

```python
# swingbot/core/market/intraday_trend.py
SessionHours(day: date, open: datetime, close: datetime)          # naive NY
def session_hours(day: date) -> SessionHours | None
def classify(bars_15m: pd.DataFrame, *, now_et: datetime, session: SessionHours | None) -> IntradayTrend
UP, DOWN, NEUTRAL, UNKNOWN, OFF_HOURS; EMA_FAST, EMA_SLOW, CONFIRM_BARS (module constants)
# swingbot/core/scanning/intraday_gate.py
IntradayContext(trend, mode, long_on, short_on, now: datetime[aware UTC], session_date: date | None, prior_holds=...)
# swingbot/core/scanning/qualify.py
QualifyContext.intraday: IntradayContext | None = None     # last field; Plan B appends no field after it
# a hold: qualify_short_item returns Rejected(item, "intraday_trend", reason)
```

`swingbot/core/scanning/scan_replay_intraday.py` (V259B-1 creates; V259B-8 adds `intraday_context_at`):

```python
BAR = timedelta(minutes=15)
SCAN_STEP = timedelta(hours=1)                 # hourly grid anchored at the 09:30 open
def scan_times(day: date, spy_15m: pd.DataFrame) -> list[datetime]
    # naive NY closes (open + k * SCAN_STEP, k >= 1) of the hourly bars holding at least one SPY
    # 15-min bar inside session_hours(day), each strictly before session_hours(day).close;
    # [] on a non-session day or with no SPY bars. Normal day 10:30..15:30 (6); half day 10:30..12:30 (3)
def session_bars(bars_15m: pd.DataFrame | None, day: date, scan_time: datetime) -> pd.DataFrame
    # D's bars with start >= session open and start + BAR <= min(scan_time, session close); empty frame if none
def partial_bar(bars_15m: pd.DataFrame | None, day: date, scan_time: datetime) -> pd.Series | None
    # name pd.Timestamp(day); Open first, High max, Low min, Close last, Volume sum of session_bars; None if empty
def asof_at(frames: Mapping[str, pd.DataFrame], bars_15m: Mapping[str, pd.DataFrame],
            day: date, scan_time: datetime) -> dict[str, pd.DataFrame]
    # per symbol of `frames`: rows dated < day, plus the partial_bar row when not None
def scan_utc(scan_time: datetime) -> datetime   # naive NY -> aware UTC
def intraday_context_at(spy_15m: pd.DataFrame, day: date, scan_time: datetime) -> IntradayContext | None
    # V259B-8. None when config.INTRADAY_TREND_MODE == "off"; else IntradayContext(
    #   trend=classify(spy_15m, now_et=scan_time, session=session_hours(day)), mode=config mode,
    #   long_on=config.INTRADAY_TREND_LONG, short_on=config.INTRADAY_TREND_SHORT,
    #   now=scan_utc(scan_time), session_date=day)          # prior_holds empty
```

`swingbot/core/planning/exit_sim.py` (V259B-2):

```python
def runner_from_tp1(df, entry_index: int, entry_price: float, plan: TradePlanV2, tp1_index: int,
                    *, max_holding_days: int | None = None) -> ExitResult
    # the scale-out walk's runner phase and result as if TP1 banked on row tp1_index (runner floor stop,
    # acceptance check on close[tp1_index], ATR/structure over df's rows); cap resolved as
    # simulate_exit_from_fill resolves it (HORIZONS max_holding_days, then _hold_cap_bars), end row
    # entry_index + cap. Branch-free; plan.tp1_fraction must be < 1.0 (ValueError otherwise)
```

`swingbot/core/planning/intraday_walk.py` (V259B-3 creates `WalkOutcome`, `walk_intraday`; V259B-4 adds `net_r`):

```python
@dataclass(frozen=True)
class WalkOutcome:
    result: ExitResult
    fill_at: datetime | None      # naive NY: start of the 15-min fill bar, or the fill session's open for a daily fill
    exit_at: datetime | None      # naive NY: close of the 15-min exit bar; session_hours(exit day).close for a daily exit;
                                  # for not_triggered/no_trade, the close of the session the plan died (expiry/invalidation)
    held_days: int                # calendar days fill -> exit, min 1 for a filled trade; 0 when never filled
def walk_intraday(plan, bars_15m: pd.DataFrame, daily: pd.DataFrame, *, day: date, scan_time: datetime,
                  scale_out: bool = True) -> WalkOutcome
    # bars_15m: the ticker's 15-min frame (only session bars of `day` starting at or after scan_time are read);
    # daily: the ticker's completed daily frame containing `day` (its row is the handoff row; walking reads rows after it)
def net_r(plan, outcome: WalkOutcome) -> float | None
    # None when no position; else frictions.net_r_legs over outcome.result.legs (slippage both sides,
    # one round-trip commission), minus frictions.borrow_r(entry, risk, outcome.held_days) for bearish plans
```

`swingbot/core/scanning/scan_replay.py` (V259B-5 fields and open rule; V259B-6 driver; V259B-7 hourly alert; V259B-8b context; V259B-12 lane state):

```python
CADENCES = ("daily", "hourly")
@dataclass(frozen=True) class ReplaySpec:                     # existing fields unchanged, then:
    cadence: str = "daily"                                    # ValueError in _run_lane when not in CADENCES
    intraday_bars: Mapping[str, pd.DataFrame] | None = None   # naive NY bar-start 15-min frames; required when hourly
@dataclass(frozen=True) class ReplayAlert:                    # existing fields unchanged, then:
    issued_at: str | None = None    # hourly: scan time "YYYY-MM-DDTHH:MM" naive NY; daily None
    exit_at: str | None = None      # hourly: WalkOutcome.exit_at "YYYY-MM-DDTHH:MM"; daily None
    r_net: float | None = None      # hourly: intraday_walk.net_r; daily None
    # arm_trade(): entry_date = issued_at or decision_date; r_multiple = r_net if r_net is not None else r_multiple
@dataclass(frozen=True) class ReplayExclusion: ... + at: str | None = None     # hourly scan time
@dataclass(frozen=True) class _Day: ... + scan_at: dt.datetime | None = None   # naive NY scan time (hourly)
                                         + intraday: object | None = None      # IntradayContext | None (V259B-8b fills it)
class _Lane:
    def open_at(self, at: str) -> frozenset     # hourly: tickers whose open_until value (exit "YYYY-MM-DDTHH:MM") > at
    def exclude(self, day, ticker, mode, stage, reason, at: str | None = None) -> None
def _scan_inputs(frames: dict, day: str, scan_time: dt.datetime, spy_ticker: str, spec: ReplaySpec) -> _Day
    # asof = scan_replay_intraday.asof_at(...); now = scan_utc(scan_time); regime, regimes, opex tier from the partial SPY
def replay_base_scan(frames, window, params, *, spec, lane: _Lane | None = None) -> _Lane
def replay_extra_short_scan(frames, window, params, *, spec, allowed_modes, lane: _Lane | None = None) -> _Lane
def lane_state(lane: _Lane) -> dict            # V259B-12: {"name", "confirmations": entries, "open_until"}; JSON-able
def restore_lane(state: dict) -> _Lane         # V259B-12: inverse; alerts/excluded empty
```

`scripts/backtest/measure_intraday_trend.py` (V259B-11 creates; V259B-11b, V259B-12, V259B-12b, V259B-16, V259B-16b, V259B-17, V259B-17b extend):

```python
PREREG_SUFFIX = "-v259-preregistration.md"
BESPOKE_REASON = "hourly intraday cadence (v259)"
RUN_ARMS = ("baseline", "long", "short"); LANES = ("base", "extra")
NEIGHBOURS = ({"EMA_FAST": 8, "EMA_SLOW": 21}, {"EMA_FAST": 9, "EMA_SLOW": 26},
              {"CONFIRM_BARS": 1}, {"CONFIRM_BARS": 3})
@dataclass(frozen=True)
class RunSpec:
    arm: str                         # RUN_ARMS
    lane: str                        # LANES
    window: tuple[str, str]
    reader: tuple[tuple[str, int], ...] = ()   # neighbour overrides; () = frozen constants
    tickers: tuple[str, ...] | None = None     # None = full PIT universe
    def tag(self) -> str
def require_preregistration(path) -> None                     # SystemExit "refused:no-preregistration" / "refused:uncommitted-preregistration"
def stamp_refusal(blob: dict, *, stage: str) -> str | None    # "refused:window-contact" | "refused:engine-hash" | "refused:narrow-universe" | "refused:narrow-horizons"
@contextmanager
def arm_config(arm: str)                                      # V259B-11b: sets INTRADAY_TREND_MODE/LONG/SHORT; restores
@contextmanager
def reader_constants(overrides: tuple[tuple[str, int], ...])  # V259B-11b: patches intraday_trend constants; restores
def load_frames(tickers, years: Sequence[int], *, until: str) -> tuple[dict, dict]   # V259B-11b: (daily, 15-min) via training_data PIT
def unit_names(window: tuple[str, str]) -> list[str]          # V259B-12: "YYYY-MM"
def checkpoint_fingerprint(run: RunSpec) -> str               # V259B-12
def save_unit(directory, fingerprint: str, name: str, rows: list[dict], lane: dict) -> None   # V259B-12
def load_units(directory, fingerprint: str, names: Sequence[str]) -> dict[str, dict]       # V259B-12: {"rows", "lane"}
def build(run: RunSpec, *, out_dir, replay=None) -> list[dict]   # V259B-12b: resumes, percent, removes the dir when done
def run_stage(stage: str, out_dir, *, preregistration, build=build, tickers=None,
              resamples=acceptance.BOOTSTRAP_RESAMPLES, loaders=None) -> dict
    # V259B-16 (frame, Stage -1), V259B-16b (Stages 0-3, DEFAULT_LOADERS); stage in ("-1","0","1","2","3");
    # tickers=N is a smoke run (scratch --out, never stage 3); writes <out>/stage<stage>.json {"stage", "arms", "provenance"}
LEDGER_INSTRUMENT = "v2"; LEDGER_DATA_SOURCE = "alpaca"       # V259B-17
LEDGER_IDS = {"long": ("v259-long-open", "v259-long"), "short": ("v259-short-open", "v259-short")}
def arms_blob(stage: str, arm: str, baseline_rows, gated_rows) -> dict   # V259B-17: stage "3" --arms, "2" walkforward folds
def export_arms(out_dir, arm: str, *, stage: str = "3") -> tuple[Path, Path]
    # V259B-17: <out>/arms-<arm>-stage<stage>.json and <out>/mechanism-<arm>-stage<stage>.json (--mechanism-json)
def open_rows(run_date: str, record: str) -> list[dict]       # V259B-17
def verdict_rows(out_dir, run_date: str, record: str) -> list[dict]      # V259B-17; q via row_qvalues
def row_qvalues(rows, ledger=stats.LEDGER_PATH) -> dict       # V259B-17: stats.ledger_qvalues over the ledger + rows
def main(argv=None) -> int                                    # V259B-17b: exactly one of --stage S | --ledger open|verdict
    # (--run-date --record [--append] [--ledger-file]) | --export-arms ARM [--export-stage 2|3]; --preregistration --out [--tickers] [--resamples]
```

`scripts/backtest/intraday_trend_stats.py` (V259B-13 creates; V259B-14, V259B-15 extend):

```python
def alert_row(alert: ReplayAlert, *, run_tag: str) -> dict     # JSON-able; keeps issued_at, exit_at, r_net; "r_basis": "net"
def join_key(row: Mapping) -> tuple          # (ticker, strategy, horizon_key, direction, decision_date)
def classify_pairs(baseline_rows, gated_rows) -> dict
    # {"removed": [b], "delayed": [(b, g)], "unchanged": [b], "added": [g]}; delayed = same join key, later
    # issued_at, any entry; a same-key pair with equal issued_at and entry is unchanged
def stage_minus1(baseline_rows, gated_rows) -> dict
    # {"removed", "delayed", "unchanged", "added", "status"}; status "refused:zero-diff" when removed, delayed and added are all 0
def repricing(delayed) -> dict               # {"n", "mean_delta_r", "deltas", "unpriced"}: gated r_net - baseline r_net per pair
def to_trades(rows) -> list[ArmTrade]
def arm_rows(rows, arm: str) -> list         # long: base-lane bullish; short: base-lane bearish + extra lane
def clauses(baseline_rows, gated_rows, *, stage: str, permutation_p: float | None,
            n_resamples: int = BOOTSTRAP_RESAMPLES, seed: int = 42) -> dict   # V259B-14: stage "2" | "3"; rows cut to one arm
def removed_mechanism(baseline_rows, gated_rows) -> ClauseResult   # V259B-14: v72 clause 6 on removed vs unchanged
def spy_states(spy_15m: pd.DataFrame, sessions: Sequence[str]) -> dict[str, dict[str, str]]  # V259B-14: session -> "HH:MM" -> state
def session_permutation(baseline_rows, states: Mapping[str, Mapping[str, str]], arm: str, *,
                        n_perm: int = 200, seed: int = 42) -> dict   # V259B-14: {"p", "observed", "null"}
def gap_flags(daily: Mapping[str, pd.DataFrame], rows) -> dict[tuple, bool]   # V259B-15: |open - prior close| > ticker's 20-day median gap
def beta_buckets(daily, *, spy: str, before: str) -> dict[str, str]           # V259B-15: low/mid/high beta over 252 sessions before `before`
def strata(baseline_rows, gated_rows, *, gap: Mapping[tuple, bool], sector_of: Mapping[str, str],
           beta_bucket: Mapping[str, str]) -> dict    # V259B-15, non-gating
def week_bootstrap(baseline_rows, gated_rows, *, n_resamples=..., seed=...) -> dict  # V259B-15: stats.week_cluster_bootstrap, non-gating
def slippage_line(rows) -> dict                        # V259B-15: ExpR at 2 x slippage, printed, never gates
```

Evidence layout (V259B-16 writes, V259B-20..V259B-24 read): `<out>/stage-1.json`, `stage0.json`, `stage1.json`, `stage2.json`, `stage3.json`, rows under `<out>/rows/<run tag>.jsonl`; `<out>` is `docs/superpowers/results/v259/` for the shot, checkpoints under `logs/v259-ckpt/<run tag>/`.

## Parallelisation

Disjoint files and no contract dependency make tasks parallel. Every edge
below is sequential, with its reason. All of Plan B waits for Plan A's merge.

- **V259B-1, V259B-2** have no Plan B dependency (different files: `scan_replay_intraday.py` vs `exit_sim.py`); they run in parallel.
- **V259B-2 → V259B-3:** `intraday_walk` calls `runner_from_tp1`. **V259B-3 → V259B-3b → V259B-4:** same file and test file; V259B-3b replaces V259B-3's `walk_intraday` body and `_daily_outcome`, and `net_r` reads `WalkOutcome`.
- **V259B-5** depends on nothing in Plan B (fields and `open_at` in `scan_replay.py`); it runs in parallel with part 1.
- **V259B-5 → V259B-5b:** same files (`scan_replay.py`, `tests/scanning/test_replay_hourly_fields.py`); V259B-5b threads V259B-5's `_scan_stamp`/`_open_tickers` through `_qualified`/`_post` and the exclusions.
- **V259B-6 after V259B-1 and V259B-5b:** `_scan_inputs` calls `asof_at`/`scan_utc`; same file as V259B-5b, and it calls `_post(lane, inputs, ...)`.
- **V259B-7 after V259B-4 and V259B-6:** the hourly `_alert` calls `walk_intraday`/`net_r`; same file as V259B-6.
- **V259B-8 after V259B-1** only (it extends `scan_replay_intraday.py` and creates its own test file); it runs in parallel with V259B-5..V259B-7.
- **V259B-8b after V259B-7 and V259B-8:** same file `scan_replay.py` as V259B-7, and it calls V259B-8's `intraday_context_at`; it also edits Plan A's `tests/scanning/test_intraday_qualify.py` (and, if V259B-5b left it, `tests/scanning/test_intraday_live_replay_parity.py`).
- **V259B-9 after V259B-8b:** the truncation and per-lane pins drive the finished hourly replay (gate on).
- **V259B-10 after V259B-1** only (it calls `partial_bar`); it shares no file with V259B-5..V259B-9 and runs in parallel with them. **V259B-10 → V259B-10b:** same script and test file; V259B-10b's recording step needs a US regular session.
- **V259B-11 after V259B-6** (it calls `replay_base_scan(..., spec=ReplaySpec(cadence="hourly"))`); it may run beside V259B-7..V259B-10 (disjoint files).
- **V259B-11 → V259B-11b:** same script and test file; V259B-11b's `_symbols` and neighbour check read V259B-11's `RunSpec` and `NEIGHBOUR_READERS`.
- **V259B-12 after V259B-8b and V259B-11b:** it adds `lane_state`/`restore_lane` to `scan_replay.py` (after V259B-8b's edits) and extends the producer file V259B-11b last touched.
- **V259B-12 → V259B-12b:** same script and test file; the build composes V259B-12's unit files with V259B-11b's loading, arm and neighbour context managers.
- **V259B-13 after V259B-7:** `alert_row` reads `ReplayAlert`'s new fields. New file; parallel with V259B-11..V259B-12b.
- **V259B-13 → V259B-14 → V259B-15:** same file `intraday_trend_stats.py` (test files are separate). V259B-14 also needs V259B-8 (`spy_states` calls `classify` through Plan A).
- **V259B-16 after V259B-12b and V259B-13:** the stage frame composes `build` and Stage −1's counts. **V259B-16 → V259B-16b** (after V259B-15 too): same script and test file; Stages 0–3 extend `STAGE_RUNNERS` and read every statistic. **V259B-16b → V259B-17 → V259B-17b:** same script; V259B-17 reads the stage files and `_arm_pair`, V259B-17b's CLI calls `run_stage` and V259B-17's functions, and both share `test_measure_intraday_trend_ledger.py`.
- **V259B-18** (docs) has no code dependency; it may run any time, but must be committed before V259B-19.
- **V259B-19 after V259B-17b and V259B-18:** the run wrapper drives V259B-17b's CLI, and the fingerprint is taken on the committed code. **V259B-19 → V259B-19b:** the pre-registration cites the fingerprint, the wrapper's text and SHA-256 and the production parity result; it cites the producer's commands, conventions and ledger ids too, and it is committed before any compute.
- **V259B-19b → V259B-20 → V259B-21 → V259B-22 → V259B-23 → V259B-24:** each stage gates the next (a refused or failed stage stops the funnel and jumps to V259B-24 for the record).

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V259B-1 | Scan times, session bars, partial bar, as-of frames | 1 | opus | C `swingbot/core/scanning/scan_replay_intraday.py`, C `tests/scanning/test_replay_intraday_bars.py` | `BAR`, `SCAN_STEP`, `scan_times`, `session_bars`, `partial_bar`, `asof_at`, `scan_utc` |
| V259B-2 | Exit seam: `runner_from_tp1` | 1 | opus | M `swingbot/core/planning/exit_sim.py`, C `tests/planning/test_exit_sim_runner_from_tp1.py` | `exit_sim.runner_from_tp1` |
| V259B-3 | One walk across two resolutions: `walk_intraday` | 1 | opus | C `swingbot/core/planning/intraday_walk.py`, C `tests/planning/test_intraday_walk.py` | `WalkOutcome`, `walk_intraday` |
| V259B-3b | Orders that do not fill the normal way, and the session an unfilled order died | 1 | opus | M `swingbot/core/planning/intraday_walk.py`, M `tests/planning/test_intraday_walk.py` | `walk_intraday` complete (next-open routing, D-close invalidation, risk cap, death-session `exit_at`) |
| V259B-4 | Net-of-friction R for a walk: `net_r` | 1 | sonnet | M `swingbot/core/planning/intraday_walk.py`, M `tests/planning/test_intraday_walk.py` | `net_r` |
| V259B-5 | Replay fields, `CADENCES`, exit-timestamp open rule, daily byte-identity pin | 2 | opus | M `swingbot/core/scanning/scan_replay.py`, C `tests/scanning/test_replay_hourly_fields.py`, C `tests/fixtures/scanning/v259_daily_replay_golden.json` | `ReplaySpec.cadence`, `ReplaySpec.intraday_bars`, `ReplayAlert.issued_at/exit_at/r_net`, `arm_trade()` key rule, `ReplayExclusion.at`, `_Day.scan_at/intraday`, `_Lane.open_at`, `_Lane.exclude(at=)`, `CADENCES`, `_stamp_of`, `_scan_stamp`, `_open_tickers` |
| V259B-5b | The scan time on every exclusion; `_post` on the cadence's open set | 2 | sonnet | M `swingbot/core/scanning/scan_replay.py`, M `tests/scanning/test_replay_hourly_fields.py` | `_qualified(items, context, lane, inputs: _Day)`, `_post(lane, inputs: _Day, qualified, frames)`, `at=` on every exclusion |
| V259B-6 | Hourly driver and scan-time inputs | 2 | opus | M `swingbot/core/scanning/scan_replay.py`, C `tests/scanning/test_replay_hourly_driver.py` | `_scan_inputs`, hourly `_run_lane`, `replay_*_scan(lane=)` |
| V259B-7 | Hourly alerts: intraday fill walk, exit time, net R, intraday open-ticker rule | 2 | opus | M `swingbot/core/scanning/scan_replay.py`, C `tests/scanning/test_replay_hourly_alerts.py` | hourly `ReplayAlert` rows |
| V259B-8 | The per-scan intraday context: `intraday_context_at` | 3 | opus | M `swingbot/core/scanning/scan_replay_intraday.py`, C `tests/scanning/test_replay_hourly_gate.py` | `intraday_context_at`; test helpers `_trend`, `_gate`, `_reads`, `_spy_tape` |
| V259B-8b | The gate in the replay: thread the context, flip Plan A's pin, add the positive pin | 3 | opus | M `swingbot/core/scanning/scan_replay.py`, M (Plan A) `tests/scanning/test_intraday_qualify.py`, M (Plan A, conditional) `tests/scanning/test_intraday_live_replay_parity.py`, C `tests/scanning/test_replay_hourly_gate_wiring.py` | `_Day.intraday` filled per hourly scan, replay `QualifyContext(intraday=)` |
| V259B-9 | Truncation test, determinism, per-lane as-of pins | 3 | opus | C `tests/scanning/test_replay_hourly_truncation.py` | none |
| V259B-10 | Partial-bar reconciliation: the comparison and the recorder | 3 | sonnet | C `scripts/reports/partial_bar_reconcile.py`, C `tests/scanning/test_partial_bar_reconcile.py` | `reconcile(...)`, `record(...)`, `load_fixture`, `floor_to_bar`, `BARS_FILE`, `ROW_FILE`, `SOURCE` |
| V259B-10b | Partial-bar reconciliation: the CLI and the recorded day | 3 | sonnet | M `scripts/reports/partial_bar_reconcile.py`, M `tests/scanning/test_partial_bar_reconcile.py`, C `tests/fixtures/v259/provider_partial_row.json`, C `tests/fixtures/v259/bars_15m.csv` | `report(...)`, `main`, report JSON, the recorded gap |
| V259B-11 | Producer: the pre-registration refusal and the producer's own stamp check | 4 | opus | C `scripts/backtest/measure_intraday_trend.py`, C `tests/backtest_scripts/test_measure_intraday_trend.py` | `RunSpec`, `require_preregistration`, `stamp_refusal`, constants, `PRODUCER_STAGE`, `EXTRA_MODES`, `NEIGHBOUR_READERS`, `RESULTS`, `CHECKPOINTS`, `data_until`, `stage_window`, `stage_stamp(*, stage, window, universe, universe_full, horizons, baseline_hash, gated_hash, preregistration) -> dict` |
| V259B-11b | Producer: arm config, reader neighbours, universe, PIT loading | 4 | opus | M `scripts/backtest/measure_intraday_trend.py`, M `tests/backtest_scripts/test_measure_intraday_trend.py` | `arm_config`, `reader_constants`, `load_frames`, `ARM_CONFIG`, `universe()`, `_symbols(run)`, `_select(until)` |
| V259B-12 | Carried lane state and the month unit files | 4 | sonnet | M `swingbot/core/scanning/scan_replay.py`, M `scripts/backtest/measure_intraday_trend.py`, C `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py` | `lane_state`, `restore_lane`, `unit_names`, `checkpoint_fingerprint`, `save_unit`, `load_units`, `HORIZONS` |
| V259B-12b | The month-by-month build, resume, and parity on the real replay | 4 | sonnet | M `scripts/backtest/measure_intraday_trend.py`, M `tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py` | `build`, `_replay_unit(run, window, daily, bars, lane) -> _Lane` |
| V259B-13 | Rows, pairing join, removed/delayed, Stage −1 counts, re-pricing | 4b | opus | C `scripts/backtest/intraday_trend_stats.py`, C `tests/backtest_scripts/test_intraday_trend_pairs.py` | `alert_row`, `join_key`, `classify_pairs`, `stage_minus1`, `repricing`, `to_trades`, `arm_rows`, `ZERO_DIFF`, `REACHABLE`, `ARMS` |
| V259B-14 | v72 clauses (clause 6 on removed) and the session-label permutation | 5 | opus | M `scripts/backtest/intraday_trend_stats.py`, C `tests/backtest_scripts/test_intraday_trend_clauses.py` | `clauses`, `removed_mechanism`, `spy_states`, `session_permutation`, `ACCEPTANCE_STAGES`, `AGAINST` |
| V259B-15 | Strata, week bootstrap, 2 × slippage line | 5 | sonnet | M `scripts/backtest/intraday_trend_stats.py`, C `tests/backtest_scripts/test_intraday_trend_strata.py` | `gap_flags`, `beta_buckets`, `strata`, `week_bootstrap`, `slippage_line` |
| V259B-16 | Stage runners −1..3, disclosed neighbours, one-shot guard, CLI (here: the stage frame and Stage −1) | 5 | opus | M `scripts/backtest/measure_intraday_trend.py`, C `tests/backtest_scripts/test_measure_intraday_trend_stages.py` | `run_stage`, `stage_path`, `STAGES`, `ADVANCES`, `PREVIOUS`, `CLOSED`, `STAGE_RUNNERS`, `_arm_pair`, evidence layout |
| V259B-16b | Stages 0–3: the MDE, the disclosed neighbours, the folds and the validation shot | 5 | opus | M `scripts/backtest/measure_intraday_trend.py`, M `tests/backtest_scripts/test_measure_intraday_trend_stages.py` | `STAGE_RUNNERS` 0–3, `DEFAULT_LOADERS`, `FOLD_YEARS`, `NEIGHBOUR_AXES`, Stage 3 arm record (`verdict`, `n`, `exp_r`, `p`) |
| V259B-17 | `validate_component` arms export and ledger rows | 5b | sonnet | M `scripts/backtest/measure_intraday_trend.py`, C `tests/backtest_scripts/test_measure_intraday_trend_ledger.py` | `arms_blob`, `export_arms`, `open_rows`, `verdict_rows`, `row_qvalues`, `LEDGER_*` |
| V259B-17b | The producer's CLI: one stage, one ledger step or one export per call | 5b | sonnet | M `scripts/backtest/measure_intraday_trend.py`, M `tests/backtest_scripts/test_measure_intraday_trend_ledger.py` | `main`, the CLI commands |
| V259B-18 | Methodology note: v259 exemption beside v192, closed neighbours named | 6 | sonnet | M `docs/claude/backtest-methodology.md`, M `AGENTS.md` | none |
| V259B-19 | The run environment, production parity of the frozen short modes, and the fingerprint | 6 | opus | C `logs/v259-run.py` (git-ignored, never committed), C `docs/superpowers/results/v259/fingerprint.json` | `python logs/v259-run.py run <producer args>` / `fingerprint <path>`; `fingerprint.json` (`pit_root`, `store`, `manifest_sha256`, `config_sha256`, `extra_modes`, `pilot`, `universe_train`, `universe_validation`) |
| V259B-19b | Frozen pre-registration doc and the two `OPEN` ledger rows | 6 | opus | C `docs/superpowers/results/<date>-v259-preregistration.md`, M `docs/superpowers/results/preregistration-ledger.jsonl` | the pre-registration path |
| V259B-20 | Stage −1 reachability run (pilot) | 6 | sonnet | C `docs/superpowers/results/v259/stage-1.json`, C `docs/superpowers/results/v259/rows/`, C `docs/superpowers/results/v259/rows/SHA256SUMS` | Stage −1 evidence |
| V259B-21 | Stage 0 MDE and Stage 1 plateau run (fold-train) | 6 | sonnet | C `docs/superpowers/results/v259/stage0.json`, C `docs/superpowers/results/v259/stage1.json` | Stage 0/1 evidence |
| V259B-22 | Stage 2 walk-forward run (2021–2023) | 6 | sonnet | C `docs/superpowers/results/v259/stage2.json`, C `docs/superpowers/results/v259/arms-<arm>-stage2.json`, C `docs/superpowers/results/v259/validate-<arm>-stage2.json` | Stage 2 evidence |
| V259B-23 | Stage 3 validation shot, `validate_component`, verdict rows | 6 | opus | C `docs/superpowers/results/v259/stage3.json`, C `docs/superpowers/results/v259/arms-<arm>-stage3.json`, C `docs/superpowers/results/v259/mechanism-<arm>-stage3.json`, C `docs/superpowers/results/v259/validate-<arm>.json`, C `docs/superpowers/results/v259/validate-<arm>.md`, M `docs/superpowers/results/preregistration-ledger.jsonl` | verdicts |
| V259B-24 | Results doc beside the live readback; plan's last task | 6 | opus | C `docs/superpowers/results/<date>-v259-intraday-trend-gate.md`, M `docs/claude/backtest-methodology.md` (closed rows) | none |

## Context refs

```text
V259B-1 | part: 1 | code: +swingbot/core/scanning/scan_replay_intraday.py, +tests/scanning/test_replay_intraday_bars.py, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_0-index.md, swingbot/core/market/session.py::session_close, swingbot/core/market/session.py::is_early_close, swingbot/core/marketdata/history_store.py::load, tests/history_store/conftest.py | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: -
V259B-2 | part: 1 | code: swingbot/core/planning/exit_sim.py::_runner_phase, swingbot/core/planning/exit_sim.py::_runner_result, swingbot/core/planning/exit_sim.py::_WalkCtx, swingbot/core/planning/exit_sim.py::_scale_out_exit_walk, swingbot/core/planning/exit_sim.py::simulate_exit_from_fill, swingbot/core/planning/exit_sim.py::_hold_cap_bars, swingbot/core/planning/exit_sim.py::+runner_from_tp1, +tests/planning/test_exit_sim_runner_from_tp1.py, tests/planning/test_exit_sim_from_fill.py | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: -
V259B-3 | part: 1 | code: +swingbot/core/planning/intraday_walk.py, +tests/planning/test_intraday_walk.py, swingbot/core/planning/exit_sim.py::simulate_exit, swingbot/core/planning/exit_sim.py::simulate_exit_from_fill, swingbot/core/planning/exit_sim.py::_hold_cap_bars, swingbot/core/planning/exit_sim.py::ExitResult, swingbot/core/planning/lifecycle.py::trigger_hit, swingbot/core/planning/lifecycle.py::fill_price, swingbot/core/planning/lifecycle.py::pending_expired, swingbot/core/planning/lifecycle.py::pending_invalidated, swingbot/core/planning/next_open_entry.py::uses_next_open_fill, swingbot/core/planning/gap_reclaim.py::waits_for_open, tests/planning/test_exit_sim_from_fill.py | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-1, V259B-2
V259B-3b | part: 1 | code: swingbot/core/planning/intraday_walk.py, tests/planning/test_intraday_walk.py, swingbot/core/planning/next_open_entry.py::uses_next_open_fill, swingbot/core/planning/gap_reclaim.py::waits_for_open, swingbot/core/planning/lifecycle.py::pending_invalidated, swingbot/core/planning/lifecycle.py::limit_cancelled, swingbot/core/planning/exit_sim.py::_compression_fill, swingbot/core/planning/exit_sim.py::_limit_entry_exit, swingbot/core/risk_limits.py::planned_loss_pct, swingbot/core/planning/stop_scope.py::plan_stop_ceiling | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-3
V259B-4 | part: 1 | code: swingbot/core/planning/intraday_walk.py, tests/planning/test_intraday_walk.py, swingbot/core/edge/frictions.py::net_r_legs, swingbot/core/edge/frictions.py::borrow_r, swingbot/core/edge/frictions.py::commission_r, swingbot/core/edge/frictions.py::apply_frictions, tests/edge/test_edge_frictions.py | spec: 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-3b
V259B-5 | part: 2 | code: swingbot/core/scanning/scan_replay.py::ReplaySpec, swingbot/core/scanning/scan_replay.py::ReplayAlert, swingbot/core/scanning/scan_replay.py::ReplayExclusion, swingbot/core/scanning/scan_replay.py::_Lane, swingbot/core/scanning/scan_replay.py::_Day, swingbot/core/scanning/scan_replay.py::+CADENCES, swingbot/core/backtesting/acceptance.py::ArmTrade, swingbot/core/backtesting/arms/pairing.py::index_by_key, scripts/data/build_shock_replay_fixture.py, tests/backtesting/test_measure_short_universe.py, tests/fixtures/scanning/v245_scan_one_golden.json, +tests/scanning/test_replay_hourly_fields.py, +tests/fixtures/scanning/v259_daily_replay_golden.json | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: -
V259B-5b | part: 2 | code: swingbot/core/scanning/scan_replay.py::_qualified, swingbot/core/scanning/scan_replay.py::_post, swingbot/core/scanning/scan_replay.py::_decision_frames, swingbot/core/scanning/scan_replay.py::_base_day, swingbot/core/scanning/scan_replay.py::_extra_reference, swingbot/core/scanning/scan_replay.py::_candidates, swingbot/core/scanning/scan_replay.py::_extra_day, swingbot/core/scanning/qualify.py::Rejected, tests/scanning/test_replay_hourly_fields.py | spec: 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-5
V259B-6 | part: 2 | code: swingbot/core/scanning/scan_replay.py::_run_lane, swingbot/core/scanning/scan_replay.py::_day_inputs, swingbot/core/scanning/scan_replay.py::+_scan_inputs, swingbot/core/scanning/scan_replay.py::_decision_frames, swingbot/core/scanning/scan_replay.py::_qualify_context, swingbot/core/scanning/scan_replay.py::_post, swingbot/core/scanning/scan_replay.py::replay_base_scan, swingbot/core/scanning/scan_replay.py::replay_extra_short_scan, swingbot/core/scanning/scan_replay.py::_regimes, swingbot/core/scanning/scan_run.py::get_regime, swingbot/core/market/opex.py::current_tier, swingbot/core/scanning/scan_replay_intraday.py, +tests/scanning/test_replay_hourly_driver.py, tests/backtesting/test_measure_short_universe.py, swingbot/core/scanning/analyze.py::_scan_one, swingbot/core/scanning/scan_run.py::_short_reference, swingbot/core/scanning/strategy_pass.py::completed_frame | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-1, V259B-5b
V259B-7 | part: 2 | code: swingbot/core/scanning/scan_replay.py::_alert, swingbot/core/scanning/scan_replay.py::_post, swingbot/core/scanning/scan_replay.py::_Lane, swingbot/core/planning/intraday_walk.py, +tests/scanning/test_replay_hourly_alerts.py, tests/backtesting/test_measure_short_universe.py, tests/planning/test_intraday_walk.py, tests/scanning/test_replay_hourly_driver.py | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-4, V259B-5b, V259B-6
V259B-8 | part: 3 | code: swingbot/core/scanning/scan_replay_intraday.py::+intraday_context_at, swingbot/core/scanning/scan_replay_intraday.py::+_trend_bars, swingbot/core/scanning/scan_replay_intraday.py::_starts, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_0-index.md, +tests/scanning/test_replay_hourly_gate.py | spec: Section 2 — The gate; 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-1
V259B-8b | part: 3 | code: swingbot/core/scanning/scan_replay.py::_qualify_context, swingbot/core/scanning/scan_replay.py::_qualified, swingbot/core/scanning/scan_replay.py::_scan_inputs, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_3b-qualify-gate.md, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_4-call-sites.md, tests/scanning/test_short_qualify.py::_items, tests/scanning/test_short_qualify.py::_context, tests/regime/test_regime_wiring.py::test_replay_contexts_never_carry_a_day, tests/scanning/test_shock_short_lane.py, tests/scanning/test_gate_rejection_hooks.py, +tests/scanning/test_replay_hourly_gate_wiring.py | spec: Section 2 — The gate; 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-7, V259B-8
V259B-9 | part: 3 | code: +tests/scanning/test_replay_hourly_truncation.py, tests/backtesting/test_measure_short_universe.py::test_decisions_do_not_change_when_the_future_is_removed, swingbot/core/scanning/scan_run.py::_short_reference, swingbot/core/scanning/short_reference.py::align_completed, swingbot/core/scanning/strategy_pass.py::completed_frame, swingbot/core/scanning/scan_replay.py::_extra_reference | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-8b
V259B-10 | part: 3 | code: +scripts/reports/partial_bar_reconcile.py, +tests/scanning/test_partial_bar_reconcile.py, swingbot/core/scanning/scan_replay_intraday.py::partial_bar, swingbot/core/scanning/scan_replay_intraday.py::session_bars, swingbot/core/marketdata/yf_safe.py::download, swingbot/core/market/session.py::now_et | spec: 4.1 Intraday replay mode | needs: V259B-1
V259B-10b | part: 3 | code: scripts/reports/partial_bar_reconcile.py, tests/scanning/test_partial_bar_reconcile.py, +tests/fixtures/v259/provider_partial_row.json, +tests/fixtures/v259/bars_15m.csv | spec: 4.1 Intraday replay mode | needs: V259B-10
V259B-11 | part: 4 | code: +scripts/backtest/measure_intraday_trend.py, +tests/backtest_scripts/test_measure_intraday_trend.py, scripts/backtest/measure_confluence_limit.py::require_preregistration, scripts/backtest/measure_confluence_limit.py::_committed, swingbot/core/backtesting/arms/provenance.py::check_stamp, swingbot/core/backtesting/arms/provenance.py::code_hash, swingbot/core/backtesting/arms/provenance.py::git_head, swingbot/core/backtesting/arms/windows.py, tests/backtest_scripts/test_measure_confluence_limit.py::test_committed_reads_git_for_real | spec: 4.2 Universe, data and instrument; 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-6
V259B-11b | part: 4 | code: scripts/backtest/measure_intraday_trend.py, tests/backtest_scripts/test_measure_intraday_trend.py, swingbot/core/backtesting/arms/knobs.py::apply_knobs, swingbot/core/marketdata/training_data.py::select, swingbot/core/marketdata/training_data.py::load_intraday, swingbot/core/marketdata/training_data.py::load_daily, swingbot/core/marketdata/history_store.py::load, scripts/backtest/measure_arms.py::population_symbols, scripts/backtest/measure_arms.py::cached_universe, scripts/backtest/measure_arms.py::_available, scripts/backtest/measure_arms.py::_in_training_data, scripts/backtest/run_backtest_range.py::_tickers_for_run, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_0-index.md | spec: 4.2 Universe, data and instrument; 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-11
V259B-12 | part: 4 | code: swingbot/core/scanning/scan_replay.py::+lane_state, swingbot/core/scanning/scan_replay.py::+restore_lane, swingbot/core/scanning/scan_replay.py::MemoryState, swingbot/core/scanning/scan_replay.py::_Lane, swingbot/core/infra/state.py::StateStore, scripts/backtest/measure_intraday_trend.py, scripts/backtest/measure_atr_band_stop.py::_checkpoint_fingerprint, scripts/backtest/measure_atr_band_stop.py::_save_checkpoint, scripts/backtest/measure_atr_band_stop.py::_load_checkpoints, +tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-8b, V259B-11b
V259B-12b | part: 4 | code: scripts/backtest/measure_intraday_trend.py, tests/backtest_scripts/test_measure_intraday_trend_checkpoint.py, scripts/backtest/measure_atr_band_stop.py::build, tests/backtest_scripts/test_measure_atr_band_stop.py, tests/backtesting/test_measure_short_universe.py, swingbot/core/scanning/scan_replay.py::replay_base_scan, swingbot/core/scanning/scan_replay.py::replay_extra_short_scan, swingbot/scan_params.py::ScanParams | spec: 4.1 Intraday replay mode; 4.5 Corrections against the Plan B code brief (2026-12-02); Testing | needs: V259B-12
V259B-13 | part: 4b | code: +scripts/backtest/intraday_trend_stats.py, +tests/backtest_scripts/test_intraday_trend_pairs.py, swingbot/core/backtesting/acceptance.py::ArmTrade, swingbot/core/backtesting/arms/pairing.py::changed_outcomes, swingbot/core/scanning/scan_replay.py::ReplayAlert, scripts/backtest/measure_confluence_limit.py::stage_minus1, swingbot/core/backtesting/arms/confluence_engine.py::SKIPPED, swingbot/core/backtesting/arms/pairing.py::index_by_key | spec: 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-7
V259B-14 | part: 5 | code: scripts/backtest/intraday_trend_stats.py, +tests/backtest_scripts/test_intraday_trend_clauses.py, swingbot/core/backtesting/acceptance.py::evaluate, swingbot/core/backtesting/acceptance.py::population_split, swingbot/core/backtesting/acceptance.py::_clause_mechanism, scripts/backtest/permutation_test.py::arm_pair_permutation, scripts/backtest/permutation_test.py::p_value, scripts/backtest/measure_confluence_limit.py::clauses | spec: 4.3 The funnel, stage by stage | needs: V259B-8, V259B-13
V259B-15 | part: 5 | code: scripts/backtest/intraday_trend_stats.py, +tests/backtest_scripts/test_intraday_trend_strata.py, swingbot/core/backtesting/instrument/stats.py::week_cluster_bootstrap, swingbot/core/backtesting/instrument/stats.py::iso_week_key, swingbot/core/edge/frictions.py::apply_frictions, scripts/backtest/measure_confluence_limit.py::load_sectors | spec: 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-13, V259B-14
V259B-16 | part: 5 | code: scripts/backtest/measure_intraday_trend.py, +tests/backtest_scripts/test_measure_intraday_trend_stages.py, scripts/backtest/measure_intraday_trend.py::+run_stage, scripts/backtest/measure_intraday_trend.py::+stage_path, scripts/backtest/measure_intraday_trend.py::+_arm_pair, swingbot/core/backtesting/arms/windows.py, scripts/backtest/measure_confluence_limit.py::run_stage, scripts/backtest/measure_confluence_limit.py::_previous | spec: 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-12b, V259B-13
V259B-16b | part: 5 | code: scripts/backtest/measure_intraday_trend.py, tests/backtest_scripts/test_measure_intraday_trend_stages.py, scripts/backtest/measure_intraday_trend.py::+DEFAULT_LOADERS, swingbot/core/backtesting/backtest_wf.py::plateau_report, swingbot/core/backtesting/backtest_wf.py::gate_win_rate, swingbot/core/backtesting/backtest_wf.py::win_rate_fold_row, swingbot/core/backtesting/acceptance.py::mde_paired, swingbot/core/backtesting/acceptance.py::project_target_n, scripts/backtest/measure_confluence_limit.py::stage0, scripts/backtest/measure_confluence_limit.py::stage2, scripts/backtest/measure_confluence_limit.py::load_sectors | spec: 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-16, V259B-15
V259B-17 | part: 5b | code: scripts/backtest/measure_intraday_trend.py, +tests/backtest_scripts/test_measure_intraday_trend_ledger.py, scripts/backtest/measure_intraday_trend.py::+export_arms, scripts/backtest/validate_component.py::load_arms, scripts/backtest/validate_component.py::load_folds, scripts/backtest/validate_component.py::load_clause, scripts/backtest/measure_confluence_limit.py::ledger_rows, scripts/reports/preregistration_ledger.py::row_from_args, swingbot/core/backtesting/instrument/stats.py::ledger_qvalues, swingbot/core/backtesting/instrument/stats.py::validate_ledger_row, swingbot/core/backtesting/instrument/stats.py::append_ledger_row, swingbot/core/backtesting/instrument/stats.py::LEDGER_FIELDS, swingbot/core/backtesting/instrument/stats.py::INSTRUMENTS | spec: 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-16b
V259B-17b | part: 5b | code: scripts/backtest/measure_intraday_trend.py, tests/backtest_scripts/test_measure_intraday_trend_ledger.py, scripts/backtest/measure_intraday_trend.py::+main, scripts/backtest/measure_confluence_limit.py::main, scripts/backtest/measure_confluence_limit.py::_cmd_ledger | spec: 4.3 The funnel, stage by stage | needs: V259B-17
V259B-18 | part: 6 | code: docs/claude/backtest-methodology.md, AGENTS.md, CLAUDE.md, tests/hooks/test_codex_mirror.py, tests/hooks/test_spec_screen_header.py | spec: Screen ruling (partner, 2026-11-30); 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: -
V259B-19 | part: 6 | code: scripts/backtest/measure_intraday_trend.py, scripts/dev/swing_db.py::local_url, scripts/dev/swing_db.py::main_checkout, swingbot/core/marketdata/history_store.py::store_root, swingbot/core/marketdata/pit_integrity.py::load_integrity, swingbot/core/scanning/short_candidates.py::admitted_short_modes, swingbot/core/marketdata/watchlist.py::load_watchlist | spec: 4.2 Universe, data and instrument; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-17b, V259B-18
V259B-19b | part: 6 | code: docs/superpowers/results/2026-11-11-v212-preregistration.md, docs/superpowers/results/preregistration-ledger.jsonl, scripts/dev/doc_section.py, scripts/reports/partial_bar_reconcile.py, scripts/backtest/measure_intraday_trend.py | spec: 4.1 Intraday replay mode; 4.2 Universe, data and instrument; 4.3 The funnel, stage by stage; 4.5 Corrections against the Plan B code brief (2026-12-02) | needs: V259B-19
V259B-20 | part: 6 | code: scripts/backtest/measure_intraday_trend.py | spec: 4.3 The funnel, stage by stage | needs: V259B-19b
V259B-21 | part: 6 | code: scripts/backtest/measure_intraday_trend.py | spec: 4.3 The funnel, stage by stage | needs: V259B-20
V259B-22 | part: 6 | code: scripts/backtest/measure_intraday_trend.py, scripts/backtest/validate_component.py::stage_walkforward | spec: 4.3 The funnel, stage by stage | needs: V259B-21
V259B-23 | part: 6 | code: scripts/backtest/measure_intraday_trend.py, scripts/backtest/validate_component.py::_instrument_gate, scripts/backtest/validate_component.py::_run_gate, scripts/backtest/validate_component.py::load_clause, scripts/reports/preregistration_ledger.py | spec: 4.3 The funnel, stage by stage; 4.4 Outcome | needs: V259B-17b, V259B-22
V259B-24 | part: 6 | code: docs/superpowers/results/2026-11-11-v212-confluence-limit-entry.md, docs/claude/backtest-methodology.md, docs/superpowers/plans/2026-11-30-v259-intraday-trend-shadow_0-index.md | spec: 4.3 The funnel, stage by stage; 4.4 Outcome; Risks | needs: V259B-23
```

## Spec coverage

| Spec section | Tasks |
|---|---|
| § 4.1 cadence, scan times, half days | V259B-1, V259B-5, V259B-6 |
| § 4.1 scan-time as-of inputs, partial bar, per-lane fidelity | V259B-1, V259B-6, V259B-9 |
| § 4.1 truncation test, determinism, daily byte-identity | V259B-5, V259B-9 |
| § 4.1 volume convention and reconciliation test | V259B-1 (session-only volume), V259B-10, V259B-10b, V259B-19b (recorded) |
| § 4.1 one walker, frictions once, hold cap | V259B-2, V259B-3, V259B-3b, V259B-4, V259B-7 |
| § 4.1 intraday open-ticker rule | V259B-5, V259B-5b, V259B-7 |
| § 4.1 instrument conventions | V259B-6 (confirmation counts hourly scans), V259B-19b (recorded) |
| § 4.1 carried-state checkpoints, resume parity, percent | V259B-12, V259B-12b |
| § 4.2 PIT root, manifest SHA-256s, universe × 10 horizons, bespoke instrument | V259B-11, V259B-11b, V259B-16 (stamp before any build), V259B-17, V259B-19 (fingerprint), V259B-19b |
| § 4.3 pre-registration before TRAIN, two arms, short arm pooled, 2 looks, BH q | V259B-13 (arm rows), V259B-16 (`ARM_LANES`), V259B-17, V259B-17b, V259B-19b, V259B-23 |
| § 4.3 Stage −1 (removed/delayed/unchanged, `refused:zero-diff`) | V259B-13, V259B-16, V259B-20 |
| § 4.3 Stage 0 MDE, Stage 1 disclosed neighbours, Stage 2 folds, Stage 3 one shot | V259B-11b (neighbours), V259B-16 (one-shot guard), V259B-16b, V259B-21, V259B-22, V259B-23 |
| § 4.3 clause 6 on removed, paired re-pricing, session permutation, week bootstrap, strata | V259B-13, V259B-14, V259B-15, V259B-16b (Stage 3 report), V259B-17 (`--mechanism-json`) |
| § 4.4 outcome, closed mechanism, live readback beside the result | V259B-23, V259B-24 |
| § 4.5 corrections 1–15 | 1: V259B-1; 2, 12: V259B-2, V259B-3, V259B-3b; 3: V259B-4, V259B-13; 4: V259B-5, V259B-13; 5, 6: V259B-16, V259B-16b; 7: V259B-11, V259B-16; 8: V259B-17, V259B-17b, V259B-19b; 9: V259B-8, V259B-8b; 10: V259B-6, V259B-9; 11: V259B-5, V259B-5b, V259B-7; 13: V259B-5, V259B-6; 14: V259B-11b, V259B-12, V259B-12b; 15: V259B-18 |
| Screen ruling: methodology note beside v192 | V259B-18 |
| Sections 1–3 (reader, gate, shadow, surfaces) | Plan A (not here) |
