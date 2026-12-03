# v259 Plan B — Part 5: the shot's statistics, the stage runners and the ledger rows

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md) (§ 4.3, § 4.4, with the § 4.5 corrections winning)
**Index:** [2026-11-30-v259-intraday-replay-shot_0-index.md](2026-11-30-v259-intraday-replay-shot_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and the task ledger live there; every task below implicitly includes its Global Constraints.

Part 4b left `scripts/backtest/intraday_trend_stats.py` with rows, the
baseline-versus-gated join and the Stage −1 counts. This part finishes the
statistics and drives the funnel:

- **V259B-14** adds the v72 clauses with clause 6 read on the **removed**
  trades only, and the clause 5 null that shuffles SPY intraday-state labels
  across sessions.
- **V259B-15** adds the non-gating reports: gap-day and sector/beta strata,
  the week-cluster bootstrap and the 2 × slippage line.
- **V259B-16** and **V259B-16b** add the stage runners −1..3 to the producer:
  stamp check, stage order, the one-shot guard, the MDE, the disclosed
  neighbours, the folds and the shot. The task was split so neither half
  passes 20 KB.
- **V259B-17** and **V259B-17b** live in part 5b (`_5b-ledger-and-cli.md`): the
  `validate_component` arms export, the ledger rows (`OPEN` at freeze, verdicts
  with BH q-values at verdict time) and the producer CLI.

Every arm is judged on its own: a short result never changes the long one
(spec § 4.3).

# Phase 5 — The statistics

### Task V259B-14: v72 clauses (clause 6 on removed) and the session-label permutation

**Model:** opus — clause 6 and the clause 5 null decide the verdict; reading delayed trades as removed, or shuffling labels across trades instead of sessions, silently turns a PASS into a FAIL or the reverse.

**Files:**
- Modify: `scripts/backtest/intraday_trend_stats.py` (imports, `ACCEPTANCE_STAGES`, `AGAINST`, `PERMUTATION_STATISTIC`, `_mechanism`, `removed_mechanism`, `clauses`, `spy_states`, `_held`, `_kept_statistic`, `session_permutation`)
- Create: `tests/backtest_scripts/test_intraday_trend_clauses.py`

**Interfaces:**
- Consumes (V259B-13): `classify_pairs`, `to_trades`, `arm_rows`, `_issued`, `_KINDS`, `SKIPPED`. (V259B-1, V259B-8): `scan_replay_intraday.scan_times(day, spy_15m)`, `scan_replay_intraday._trend_bars(spy_15m, day, scan_time)` (the SPY bars closed by the scan time). (Plan A, interface only): `intraday_trend.classify(bars, *, now_et, session) -> IntradayTrend` (`.state`), `intraday_trend.session_hours(day)`, `UP`, `DOWN`. Existing: `acceptance.evaluate`, `acceptance._clause_mechanism(split)`, `acceptance.render_json`, `acceptance.BOOTSTRAP_RESAMPLES`, `acceptance.delta_standardised_win_rate`, `arms.selection.with_clause(result, clause)`, `permutation_test.p_value(real, permuted)`.
- Produces (index § Contracts, final): `clauses(baseline_rows, gated_rows, *, stage, permutation_p, n_resamples=BOOTSTRAP_RESAMPLES, seed=42) -> dict`, `spy_states(spy_15m, sessions) -> {session: {"HH:MM": state}}`, `session_permutation(baseline_rows, states, arm, *, n_perm=200, seed=42) -> {"p", "observed", "null", "n_perm", "seed", "held", "n"}`. Public helper V259B-17 uses: `removed_mechanism(baseline_rows, gated_rows) -> ClauseResult`. Constants: `ACCEPTANCE_STAGES` (`{"2": "walkforward", "3": "validation"}`), `AGAINST` (`{"long": DOWN, "short": UP}`).

The rules (spec § 4.3 "Acceptance gate (v72) as written", § 4.5 item 4):
- **Rows in, one arm at a time.** `clauses` and `session_permutation` take rows already cut to one arm by `arm_rows`; the caller cuts.
- **Clauses 1–5** are `acceptance.evaluate` over `to_trades(baseline)` and `to_trades(gated)`, as written: the ticker-cluster bootstrap, the pre-registered constants, clause 5 SKIPPED at stage `"2"` and required at `"3"`.
- **Clause 6** replaces evaluate's own. Evaluate pairs on `ArmTrade.key`, which carries the issue time, so a delayed trade shows up as removed plus added: evaluate calls that "not a subset" and skips. Here clause 6 is v72's `_clause_mechanism` over **removed** = the filled baseline-only trades of `classify_pairs`, against **retained** = its filled unchanged trades. Delayed pairs are in neither group; V259B-13's `repricing` prices them. With no filled removed trade there is no removed population, so the clause is SKIPPED, as v72 skips a non-subset.
- **The SPY state table:** for each session `D`, at each hourly scan time `t` of `scan_times(D, spy)`, the state `classify` confirms from the SPY bars closed by `t`, keyed `"HH:MM"`. A non-session day has an empty table.
- **The session-label null (clause 5):** the gate holds every candidate in a direction at once, so treatment is assigned per session.
  - Observed: drop the arm's filled baseline trades whose session table reads `AGAINST[arm]` at their issue `"HH:MM"`. The statistic is clause 1's (mix-standardised ΔWR, as `arm_pair_permutation`) of kept versus all.
  - Null: shuffle the **whole session tables across sessions** with `np.random.default_rng(seed)` and recompute, `n_perm` times.
  - `p = permutation_test.p_value(observed, null)`, the share of null ≥ observed. An issue time missing from its table is never held.

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_intraday_trend_clauses.py`:

```python
"""V259B-14: the v72 clauses with clause 6 on the removed trades only, the SPY state
table per session, and the session-label permutation (clause 5's null)."""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import intraday_trend_stats as its        # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
from swingbot.core.market import intraday_trend

DAYS = [d.date().isoformat() for d in pd.bdate_range("2021-03-01", periods=10)]
STATES = {day: {"10:30": "DOWN" if i < 5 else "UP"} for i, day in enumerate(DAYS)}


def _row(day, hhmm="10:30", r=1.0, *, ticker="T00", direction="bullish", entry=100.0,
         outcome=None):
    filled = outcome is None
    return {"lane": "base", "ticker": ticker, "direction": direction, "source": "confluence",
            "mode": None, "decision_date": day, "horizon_key": "4w", "strategy": "confluence",
            "entry": entry, "stop": entry - 1.0, "target": entry + 2.0, "planned_rr": 2.0,
            "outcome": outcome or ("win" if r > 0 else "loss"), "r_multiple": r if filled else 0.0,
            "exit_date": day, "issued_at": f"{day}T{hhmm}", "exit_at": f"{day}T15:45",
            "r_net": r if filled else None, "run": "t", "r_basis": "net"}


def _book(n=40):
    """n trades over 8 tickers and the 10 days, alternating win (+1.5R) and loss (-1R)."""
    return [_row(DAYS[i % 10], ticker=f"T{i % 8:02d}", r=1.5 if i % 2 == 0 else -1.0,
                 entry=100.0 + i) for i in range(n)]


def _clause(out, name):
    return next(c for c in out["clauses"] if c["name"] == name)


def _delayed(row, hhmm="13:30"):
    return {**row, "issued_at": f"{row['decision_date']}T{hhmm}"}


# --- clauses -------------------------------------------------------------------------------

def test_clause_6_passes_when_the_removed_trades_are_the_losers():
    base = _book()
    out = its.clauses(base, [r for r in base if r["r_net"] > 0], stage="2", permutation_p=None,
                      n_resamples=200)
    mech = _clause(out, "mechanism")
    assert (mech["verdict"], mech["value"], mech["threshold"]) == ("PASS", 0.0, 100.0)
    assert (out["removed"], out["delayed"], out["unchanged"], out["added"]) == (20, 0, 20, 0)
    assert out["producer_stage"] == "2" and out["stage"] == "walkforward"
    assert out["acceptance_version"] == 2


def test_a_delayed_winner_never_reaches_clause_6():
    base = _book()
    winners = [r for r in base if r["r_net"] > 0]
    gated = [_delayed(winners[0])] + winners[1:]
    out = its.clauses(base, gated, stage="2", permutation_p=None, n_resamples=200)
    assert (out["removed"], out["delayed"], out["unchanged"]) == (20, 1, 19)
    assert _clause(out, "mechanism")["value"] == 0.0        # 1/21 = 4.76 if it were removed


def test_no_filled_removed_trade_skips_clause_6():
    base = _book()
    assert _clause(its.clauses(base, [_delayed(base[0])] + base[1:], stage="2",
                               permutation_p=None, n_resamples=200),
                   "mechanism")["verdict"] == "SKIPPED"
    unfilled = [_row(DAYS[0], ticker="U1", outcome="not_triggered"),
                _row(DAYS[1], ticker="U2", outcome="no_trade")]
    out = its.clauses(base + unfilled, base, stage="2", permutation_p=None, n_resamples=200)
    assert out["removed"] == 2 and _clause(out, "mechanism")["verdict"] == "SKIPPED"


def test_removed_mechanism_is_the_clause_clauses_reports():
    base = _book()
    gated = [r for r in base if r["r_net"] > 0]
    clause = its.removed_mechanism(base, gated)
    assert clause.name == "mechanism" and clause.verdict == "PASS"
    assert _clause(its.clauses(base, gated, stage="2", permutation_p=None, n_resamples=200),
                   "mechanism")["detail"] == clause.detail


def test_clause_5_is_skipped_at_stage_2_and_required_at_stage_3():
    base = _book()
    gated = [r for r in base if r["r_net"] > 0]
    kw = dict(n_resamples=200)
    assert _clause(its.clauses(base, gated, stage="2", permutation_p=None, **kw),
                   "permutation")["verdict"] == "SKIPPED"
    missing = its.clauses(base, gated, stage="3", permutation_p=None, **kw)
    assert _clause(missing, "permutation")["verdict"] == "FAIL" and missing["verdict"] == "FAIL"
    assert missing["stage"] == "validation"
    assert _clause(its.clauses(base, gated, stage="3", permutation_p=0.01, **kw),
                   "permutation")["verdict"] == "PASS"
    with pytest.raises(ValueError, match="stage"):
        its.clauses(base, gated, stage="1", permutation_p=None, **kw)


# --- SPY states per session --------------------------------------------------------------

def _tape(days):
    """SPY 15-minute bars, store-shaped (04:00-19:45, bar-start labels)."""
    frames = []
    for day in days:
        starts = pd.date_range(f"{day} 04:00", f"{day} 19:45", freq="15min")
        close = 400.0 + 0.01 * np.arange(len(starts))
        frames.append(pd.DataFrame({"Open": close, "High": close + 0.1, "Low": close - 0.1,
                                    "Close": close, "Volume": 1e5}, index=starts))
    return pd.concat(frames)


def test_spy_states_map_each_scan_of_a_session_to_its_confirmed_state(monkeypatch):
    calls = []

    def classify(bars, *, now_et, session):
        calls.append((bars.index.max(), now_et, session))
        return SimpleNamespace(state=intraday_trend.DOWN if now_et.hour < 12 else intraday_trend.UP)

    monkeypatch.setattr(intraday_trend, "classify", classify)
    states = its.spy_states(_tape(["2021-03-04", "2021-11-26"]),
                            ["2021-03-04", "2021-11-26", "2021-03-06"])
    assert states["2021-03-04"] == {"10:30": "DOWN", "11:30": "DOWN", "12:30": "UP",
                                    "13:30": "UP", "14:30": "UP", "15:30": "UP"}
    assert states["2021-11-26"] == {"10:30": "DOWN", "11:30": "DOWN", "12:30": "UP"}  # 13:00 close
    assert states["2021-03-06"] == {}                                                 # a Saturday
    assert all(last < pd.Timestamp(now) for last, now, _ in calls)   # only bars closed by the scan
    assert len(calls) == 9


# --- the session-label permutation ------------------------------------------------------

def _sessions_book(direction="bullish", against_first_five=True):
    """Three trades at 10:30 on each day: losers where the table reads against them."""
    rows = []
    for i, day in enumerate(DAYS):
        loser = (i < 5) == against_first_five
        rows += [_row(day, "10:30", -1.0 if loser else 1.5, ticker=f"T{j}", direction=direction)
                 for j in range(3)]
    return rows


def test_the_observed_hold_drops_the_long_trades_taken_against_a_down_tape():
    out = its.session_permutation(_sessions_book(), STATES, "long", n_perm=200, seed=42)
    assert out["observed"] == pytest.approx(50.0)          # WR 50% -> 100%
    assert (out["held"], out["n"], out["n_perm"], out["seed"]) == (15, 30, 200, 42)
    assert out["p"] < 0.05 and len(out["null"]) == 200
    assert its.session_permutation(_sessions_book(), STATES, "long", n_perm=200, seed=42) == out


def test_the_short_arm_is_held_against_an_up_tape():
    rows = _sessions_book(direction="bearish", against_first_five=False)
    out = its.session_permutation(rows, STATES, "short", n_perm=50, seed=1)
    assert out["observed"] == pytest.approx(50.0) and out["held"] == 15


def test_an_issue_time_missing_from_its_table_is_never_held():
    rows = [{**r, "issued_at": r["issued_at"].replace("10:30", "11:30")} for r in _sessions_book()]
    out = its.session_permutation(rows, STATES, "long", n_perm=20, seed=3)
    assert (out["held"], out["observed"], out["p"]) == (0, 0.0, 1.0)


def test_an_arm_without_filled_trades_has_no_p():
    out = its.session_permutation(_sessions_book(direction="bearish"), STATES, "long", n_perm=20)
    assert (out["p"], out["observed"], out["null"], out["n"]) == (None, None, [], 0)
    with pytest.raises(ValueError, match="arm"):
        its.session_permutation([], STATES, "both")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_clauses.py`
Expected: FAIL with `AttributeError: module 'intraday_trend_stats' has no attribute 'clauses'` (and `spy_states`, `session_permutation`, `removed_mechanism`).

- [ ] **Step 3: Write the clauses and the permutation**

In `scripts/backtest/intraday_trend_stats.py`, add `import datetime as dt` to the standard-library imports, `import numpy as np` after them, and below the existing swingbot imports:

```python
from permutation_test import p_value  # noqa: E402  (scripts/backtest is on sys.path)
from swingbot.core.backtesting import acceptance  # noqa: E402
from swingbot.core.backtesting.arms.selection import with_clause  # noqa: E402
from swingbot.core.market import intraday_trend  # noqa: E402
from swingbot.core.scanning import scan_replay_intraday  # noqa: E402
```

After `_ARM_FILTERS`, add:

```python
#: The acceptance stage each producer stage reads the v72 gate at (clause 5 at "3" only).
ACCEPTANCE_STAGES = {"2": "walkforward", "3": "validation"}
#: The SPY state the gate holds each arm against (spec § 2): longs on DOWN, shorts on UP.
AGAINST = {"long": intraday_trend.DOWN, "short": intraday_trend.UP}
#: Clause 1's statistic, which the clause 5 null permutes (arm_pair_permutation's choice).
PERMUTATION_STATISTIC = acceptance.delta_standardised_win_rate
```

Append at the end of the module:

```python
# --- the v72 clauses (V259B-14) ----------------------------------------------------------

def _mechanism(pairs: dict):
    """v72 clause 6 over the removed (baseline-only) filled trades against the unchanged
    ones. Delayed pairs are in neither group (spec § 4.3); no filled removed trade means
    no removed population, which v72 reports as SKIPPED."""
    removed, retained = to_trades(pairs["removed"]), to_trades(pairs["unchanged"])
    split = {"is_subset": bool(removed), "removed": removed,
             "unchanged": [(trade, trade) for trade in retained]}
    return acceptance._clause_mechanism(split)


def removed_mechanism(baseline_rows, gated_rows):
    """Clause 6 for one arm's rows, as a ClauseResult (validate_component --mechanism-json)."""
    return _mechanism(classify_pairs(baseline_rows, gated_rows))


def clauses(baseline_rows, gated_rows, *, stage: str, permutation_p: float | None,
            n_resamples: int = acceptance.BOOTSTRAP_RESAMPLES, seed: int = 42) -> dict:
    """The v72 gate over one arm's rows: clauses 1-5 as written, clause 6 on removed only."""
    if stage not in ACCEPTANCE_STAGES:
        raise ValueError(f"no gate at stage {stage!r}; expected one of {sorted(ACCEPTANCE_STAGES)}")
    pairs = classify_pairs(baseline_rows, gated_rows)
    result = acceptance.evaluate(to_trades(baseline_rows), to_trades(gated_rows),
                                 stage=ACCEPTANCE_STAGES[stage], permutation_p=permutation_p,
                                 n_resamples=n_resamples, seed=seed)
    result = with_clause(result, _mechanism(pairs))
    return {**acceptance.render_json(result), "producer_stage": stage,
            **{kind: len(pairs[kind]) for kind in _KINDS}}


# --- clause 5: SPY intraday-state labels shuffled across sessions (V259B-14) --------------

def spy_states(spy_15m, sessions) -> dict[str, dict[str, str]]:
    """session -> {"HH:MM" of each hourly scan -> the state SPY's confirmed 15-minute trend
    read from the bars closed by that scan}. A non-session day maps to {}."""
    out = {}
    for session in sessions:
        day = dt.date.fromisoformat(session)
        hours = intraday_trend.session_hours(day)
        out[session] = {
            f"{t:%H:%M}": intraday_trend.classify(scan_replay_intraday._trend_bars(spy_15m, day, t),
                                                  now_et=t, session=hours).state
            for t in scan_replay_intraday.scan_times(day, spy_15m)}
    return out


def _held(row, table, against) -> bool:
    return table.get(_issued(row)[11:16]) == against


def _kept_statistic(pool, tables, against):
    """Clause 1's statistic of the trades a hold under `tables` keeps, against all of them."""
    kept = [trade for row, trade in pool
            if not _held(row, tables.get(row["decision_date"], {}), against)]
    return PERMUTATION_STATISTIC([trade for _, trade in pool], kept)


def session_permutation(baseline_rows, states, arm: str, *, n_perm: int = 200,
                        seed: int = 42) -> dict:
    """Clause 5's null: whole session tables shuffled across sessions, the hold re-applied to
    the arm's filled baseline trades. p is the share of null values >= the observed one."""
    rows = [row for row in arm_rows(baseline_rows, arm) if row["outcome"] not in SKIPPED]
    pool, against = list(zip(rows, to_trades(rows))), AGAINST[arm]
    out = {"p": None, "observed": None, "null": [], "n_perm": n_perm, "seed": seed,
           "held": sum(_held(r, states.get(r["decision_date"], {}), against) for r in rows),
           "n": len(pool)}
    if not pool:
        return out
    sessions, rng = sorted(states), np.random.default_rng(seed)
    for _ in range(n_perm):
        order = rng.permutation(len(sessions))
        shuffled = {session: states[sessions[j]] for session, j in zip(sessions, order)}
        value = _kept_statistic(pool, shuffled, against)
        if value is not None:
            out["null"].append(float(value))
    out["observed"] = _kept_statistic(pool, states, against)
    if out["observed"] is not None and out["null"]:
        out["p"] = p_value(out["observed"], out["null"])
    return out
```

Append to the module docstring:

```text
Clause 6 reads the removed trades only; clause 5's null shuffles SPY's
intraday-state tables across sessions, since the gate treats a whole session
at once (spec § 4.3).
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_clauses.py`
Expected: all pass, `0 failed`.

Then: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_pairs.py`
Expected: `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/intraday_trend_stats.py`
Expected: the gate passes (`session_permutation` 6, `spy_states` 3); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/intraday_trend_stats.py tests/backtest_scripts/test_intraday_trend_clauses.py
git commit -m "feat(v259): v72 clauses with clause 6 on removed trades and the session-label permutation (V259B-14)"
```

### Task V259B-15: Strata, week bootstrap, 2 × slippage line

**Model:** sonnet — four bounded report functions over rows the earlier tasks define; none gates, and each has hand-computed expectations.

**Files:**
- Modify: `scripts/backtest/intraday_trend_stats.py` (imports, `GAP_LOOKBACK`, `BETA_SESSIONS`, `BETA_MIN_RETURNS`, `BETA_EDGES`, `WEEK_STATISTICS`, `_gap_flag`, `gap_flags`, `_beta`, `_bucket`, `beta_buckets`, `_side`, `_grouped`, `_compare`, `strata`, `_interval`, `week_bootstrap`, `_extra_slippage_r`, `slippage_line`)
- Create: `tests/backtest_scripts/test_intraday_trend_strata.py`

**Interfaces:**
- Consumes (V259B-13): `classify_pairs`, `to_trades`, `SKIPPED`. (V259B-14): the `acceptance` import. Existing: `acceptance.expectancy_r`, `acceptance.win_rate`, `acceptance.delta_standardised_win_rate`, `acceptance.delta_expectancy_r`, `instrument.stats.week_cluster_bootstrap(baseline, component, statistic, *, n_resamples, seed) -> np.ndarray`, `stats.WEEK_BOOTSTRAP_RESAMPLES`, `stats.WEEK_BOOTSTRAP_SEED`, `frictions.NET_R_SIDES`, `config.SLIPPAGE_BPS` (default 5.0).
- Produces (index § Contracts, final): `gap_flags(daily, rows) -> {(ticker, decision_date): bool}`, `strata(baseline_rows, gated_rows, *, gap, sector_of, beta_bucket) -> dict`, `week_bootstrap(baseline_rows, gated_rows, *, n_resamples=WEEK_BOOTSTRAP_RESAMPLES, seed=WEEK_BOOTSTRAP_SEED) -> dict`, `slippage_line(rows) -> dict`. Public helper V259B-16b uses: `beta_buckets(daily, *, spy, before) -> {ticker: "low" | "mid" | "high"}`.

The rules (spec § 4.3 "Reported strata (non-gating)", "Session clustering"; § 4.5 item 3). Nothing here gates; every output is printed beside the verdict.
- **Gap day:** `|Open(D) − Close(D−1)|` above the median of the same gap over the ticker's **20 sessions before D**. D's own gap is not in its median. A ticker without a frame, without a row for D or with fewer than 20 prior gaps has no flag (absent, reported as `"unknown"`).
- **Beta bucket:** beta of the ticker's daily close returns on SPY's, over at most the 252 sessions **before** `before` (the window start, so no outcome is read). It takes the shared dates and needs at least 60 shared returns. Buckets: `low` below 0.8, `high` above 1.2, else `mid`. SPY itself is not bucketed.
- **Strata:**
  - `gap_days`: baseline versus gated arm per gap label (`gap` / `other` / `unknown`).
  - `sector` and `beta`: **held** versus **retained**. Held = removed rows plus the baseline row of each delayed pair, every trade the gate held at its first scan. Retained = unchanged rows.
  - Each cell is `{"n", "exp_r", "win_rate"}` over the filled trades. A ticker missing from `sector_of` / `beta_bucket` is `"unknown"`.
- **Week bootstrap:** `week_cluster_bootstrap` over the arms' trades (ISO week of the issue date) for clause 1's statistic (`win_rate_pp`, mix-standardised ΔWR) and clause 2's (`expectancy_r`, ΔExpR). Each is reported as `{"point", "lo", "hi", "draws"}`, the 2.5 and 97.5 percentiles. With no point or fewer than 2 draws, `lo` and `hi` are None.
- **2 × slippage:** rows carry `r_net` at one slippage per side and `r_multiple` gross. One more slippage per side costs `bps/10⁴ × (entry + exit) / risk` in R. Here `risk = |entry − stop|` and `exit = entry ± r_multiple × risk` is the weighted gross exit, which is exact for `net_r_legs`' linear legs. Output `{"n", "slippage_bps", "exp_r_net", "exp_r_2x_slippage", "gates": False}` over filled rows with an `r_net`.

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_intraday_trend_strata.py`:

```python
"""V259B-15: gap-day flags, beta buckets, the non-gating strata, the week-cluster
bootstrap and the 2 x slippage line."""
import numpy as np
import pandas as pd
import pytest

import intraday_trend_stats as its        # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
from swingbot import config
from swingbot.core.backtesting import acceptance

D = "2021-03-04"


def _row(day=D, r=1.0, *, ticker="AAA", hhmm="10:30", direction="bullish", entry=100.0,
         stop=99.0, gross=None, outcome=None):
    return {"lane": "base", "ticker": ticker, "direction": direction, "source": "confluence",
            "mode": None, "decision_date": day, "horizon_key": "4w", "strategy": "confluence",
            "entry": entry, "stop": stop, "target": entry + 2.0, "planned_rr": 2.0,
            "outcome": outcome or ("win" if r > 0 else "loss"),
            "r_multiple": r if gross is None else gross, "exit_date": day,
            "issued_at": f"{day}T{hhmm}", "exit_at": f"{day}T15:45",
            "r_net": None if outcome else r, "run": "t", "r_basis": "net"}


def _gapped(gaps, start="2021-02-01"):
    """A daily frame whose Open(t) - Close(t-1) is gaps[t]."""
    idx = pd.bdate_range(start, periods=len(gaps))
    close = 100.0 + np.arange(len(gaps), dtype=float)
    open_ = np.r_[close[0], close[:-1]] + np.asarray(gaps, dtype=float)
    frame = pd.DataFrame({"Open": open_, "High": open_ + 1, "Low": open_ - 1, "Close": close,
                          "Volume": 1e6}, index=idx)
    return frame, [d.date().isoformat() for d in idx]


def _closes(returns, start="2020-01-01"):
    idx = pd.bdate_range(start, periods=len(returns) + 1)
    close = 100.0 * np.cumprod(np.r_[1.0, 1.0 + np.asarray(returns)])
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close,
                         "Volume": 1.0}, index=idx)


# --- gap days ----------------------------------------------------------------------------

def test_a_gap_day_is_above_the_median_of_the_20_sessions_before_it():
    gaps = [0.1] * 25
    gaps[22], gaps[23] = 1.0, 0.05
    frame, days = _gapped(gaps)
    rows = [_row(days[22]), _row(days[23]), _row(days[5]), _row("2021-01-04"),
            _row(days[22], ticker="ZZZ")]
    assert its.gap_flags({"AAA": frame}, rows) == {("AAA", days[22]): True,
                                                   ("AAA", days[23]): False}


# --- beta buckets ------------------------------------------------------------------------

def test_beta_buckets_read_only_the_year_before_the_window():
    rng = np.random.default_rng(7)
    spy = rng.normal(0.0, 0.01, 400)
    daily = {"SPY": _closes(spy), "HI": _closes(2.0 * spy), "LO": _closes(0.5 * spy),
             "MID": _closes(spy + rng.normal(0.0, 0.001, 400)), "NEW": _closes(spy[:30])}
    before = daily["SPY"].index[301].date().isoformat()
    buckets = its.beta_buckets(daily, spy="SPY", before=before)
    assert buckets == {"HI": "high", "LO": "low", "MID": "mid"}     # NEW: < 60 returns
    future = {**daily, "HI": _closes(np.r_[2.0 * spy[:300], -spy[300:]])}
    assert its.beta_buckets(future, spy="SPY", before=before) == buckets
    assert its.beta_buckets({"HI": daily["HI"]}, spy="SPY", before=before) == {}


# --- strata ------------------------------------------------------------------------------

def test_strata_split_the_arms_by_gap_and_held_against_retained_by_sector_and_beta():
    a, b, c = _row(r=-1.0, ticker="A"), _row(r=1.5, ticker="B"), _row(r=1.5, ticker="C")
    gated = [b, {**c, "issued_at": f"{D}T13:30"}]                 # A removed, C delayed
    out = its.strata([a, b, c], gated, gap={("A", D): True, ("B", D): False},
                     sector_of={"A": "Tech", "B": "Energy", "C": "Tech"},
                     beta_bucket={"A": "high", "B": "low"})
    assert out["gap_days"]["gap"] == {"baseline": {"n": 1, "exp_r": -1.0, "win_rate": 0.0},
                                      "gated": {"n": 0, "exp_r": None, "win_rate": None}}
    assert out["gap_days"]["other"]["gated"] == {"n": 1, "exp_r": 1.5, "win_rate": 100.0}
    assert out["gap_days"]["unknown"]["baseline"]["n"] == 1
    assert out["sector"]["Tech"] == {"held": {"n": 2, "exp_r": 0.25, "win_rate": 50.0},
                                     "retained": {"n": 0, "exp_r": None, "win_rate": None}}
    assert out["sector"]["Energy"]["retained"]["n"] == 1
    assert sorted(out["beta"]) == ["high", "low", "unknown"]
    assert out["beta"]["unknown"]["held"]["n"] == 1                # C has no beta bucket


# --- week bootstrap ----------------------------------------------------------------------

def test_the_week_bootstrap_brackets_clause_1_and_clause_2_points():
    days = [d.date().isoformat() for d in pd.bdate_range("2021-03-01", periods=60)]   # 12 weeks
    base = [_row(days[i % 60], 1.5 if i % 2 == 0 else -1.0, ticker=f"T{i % 6}", entry=100.0 + i)
            for i in range(120)]
    gated = [r for r in base if r["r_net"] > 0 or r["ticker"] == "T1"]
    out = its.week_bootstrap(base, gated, n_resamples=300, seed=5)
    b, g = its.to_trades(base), its.to_trades(gated)
    assert out["win_rate_pp"]["point"] == pytest.approx(acceptance.delta_standardised_win_rate(b, g))
    assert out["expectancy_r"]["point"] == pytest.approx(acceptance.delta_expectancy_r(b, g))
    for cell in out.values():
        assert cell["lo"] <= cell["point"] <= cell["hi"] and cell["draws"] == 300
    assert its.week_bootstrap([], [], n_resamples=10)["expectancy_r"] == {
        "point": None, "lo": None, "hi": None, "draws": 0}


# --- 2 x slippage ------------------------------------------------------------------------

def test_the_2x_slippage_line_charges_one_more_slippage_per_side(monkeypatch):
    monkeypatch.setattr(config, "SLIPPAGE_BPS", 5.0)
    rows = [_row(r=1.9, gross=2.0),                                       # exit 102: -0.101R
            _row(r=0.95, gross=1.0, direction="bearish", entry=50.0, stop=51.0, ticker="S"),
            _row(ticker="U", outcome="not_triggered")]                    # exit 49: -0.0495R
    out = its.slippage_line(rows)
    assert (out["n"], out["slippage_bps"], out["gates"]) == (2, 5.0, False)
    assert out["exp_r_net"] == pytest.approx(1.425)
    assert out["exp_r_2x_slippage"] == pytest.approx((1.799 + 0.9005) / 2)
    assert its.slippage_line([]) == {"n": 0, "slippage_bps": 5.0, "exp_r_net": None,
                                     "exp_r_2x_slippage": None, "gates": False}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_strata.py`
Expected: FAIL with `AttributeError: module 'intraday_trend_stats' has no attribute 'gap_flags'` (and the other four).

- [ ] **Step 3: Write the reports**

In `scripts/backtest/intraday_trend_stats.py`, add `import pandas as pd` beside `import numpy as np`, and to the swingbot imports:

```python
from swingbot import config  # noqa: E402
from swingbot.core.backtesting.instrument import stats  # noqa: E402
from swingbot.core.edge import frictions  # noqa: E402
```

After `PERMUTATION_STATISTIC`, add:

```python
#: Non-gating report constants, frozen in the pre-registration (spec § 4.3).
GAP_LOOKBACK = 20
BETA_SESSIONS = 252
BETA_MIN_RETURNS = 60
BETA_EDGES = (0.8, 1.2)
WEEK_STATISTICS = {"win_rate_pp": acceptance.delta_standardised_win_rate,
                   "expectancy_r": acceptance.delta_expectancy_r}
```

Append at the end of the module:

```python
# --- non-gating reports (V259B-15) -------------------------------------------------------

def _gap_flag(frame, day: str) -> bool | None:
    if frame is None:
        return None
    gaps = (frame["Open"] - frame["Close"].shift(1)).abs()
    stamp = pd.Timestamp(day)
    if stamp not in gaps.index:
        return None
    i = gaps.index.get_loc(stamp)
    prior = gaps.iloc[max(0, i - GAP_LOOKBACK):i].dropna()
    if len(prior) < GAP_LOOKBACK:
        return None
    return bool(gaps.iloc[i] > prior.median())


def gap_flags(daily, rows) -> dict[tuple, bool]:
    """(ticker, decision_date) -> D's open gap is above the ticker's median gap of the 20
    sessions before D. Absent when the frame, D or 20 prior gaps are missing."""
    out = {}
    for ticker, day in sorted({(row["ticker"], row["decision_date"]) for row in rows}):
        flag = _gap_flag(daily.get(ticker), day)
        if flag is not None:
            out[(ticker, day)] = flag
    return out


def _beta(frame, spy_returns, cut) -> float | None:
    closes = frame["Close"][frame.index < cut].iloc[-(BETA_SESSIONS + 1):]
    both = pd.concat([closes.pct_change(), spy_returns], axis=1, join="inner").dropna()
    if len(both) < BETA_MIN_RETURNS or not both.iloc[:, 1].var():
        return None
    return float(both.iloc[:, 0].cov(both.iloc[:, 1]) / both.iloc[:, 1].var())


def _bucket(beta: float) -> str:
    low, high = BETA_EDGES
    return "low" if beta < low else ("high" if beta > high else "mid")


def beta_buckets(daily, *, spy: str, before: str) -> dict[str, str]:
    """ticker -> low/mid/high beta on SPY over the sessions before `before` (no outcome read)."""
    if spy not in daily:
        return {}
    cut = pd.Timestamp(before)
    bench = daily[spy]["Close"][daily[spy].index < cut].iloc[-(BETA_SESSIONS + 1):]
    spy_returns = bench.pct_change().dropna()
    out = {}
    for ticker in sorted(set(daily) - {spy}):
        beta = _beta(daily[ticker], spy_returns, cut)
        if beta is not None:
            out[ticker] = _bucket(beta)
    return out


def _side(rows) -> dict:
    trades = to_trades(rows)
    return {"n": len(trades), "exp_r": acceptance.expectancy_r(trades),
            "win_rate": acceptance.win_rate(trades)}


def _grouped(rows, label) -> dict:
    groups = defaultdict(list)
    for row in rows:
        groups[label(row)].append(row)
    return groups


def _compare(left, right, label, names) -> dict:
    lhs, rhs = _grouped(left, label), _grouped(right, label)
    return {key: {names[0]: _side(lhs.get(key, [])), names[1]: _side(rhs.get(key, []))}
            for key in sorted(set(lhs) | set(rhs))}


def strata(baseline_rows, gated_rows, *, gap, sector_of, beta_bucket) -> dict:
    """Non-gating: the arms by gap day, and held versus retained trades by sector and beta."""
    pairs = classify_pairs(baseline_rows, gated_rows)
    held = pairs["removed"] + [base for base, _ in pairs["delayed"]]

    def gap_label(row):
        flag = gap.get((row["ticker"], row["decision_date"]))
        return "unknown" if flag is None else ("gap" if flag else "other")

    def sector(row):
        return sector_of.get(row["ticker"], "unknown")

    def beta(row):
        return beta_bucket.get(row["ticker"], "unknown")

    return {"gap_days": _compare(baseline_rows, gated_rows, gap_label, ("baseline", "gated")),
            "sector": _compare(held, pairs["unchanged"], sector, ("held", "retained")),
            "beta": _compare(held, pairs["unchanged"], beta, ("held", "retained"))}


def _interval(point, draws) -> dict:
    if point is None or draws.size < 2:
        return {"point": point, "lo": None, "hi": None, "draws": int(draws.size)}
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return {"point": float(point), "lo": float(lo), "hi": float(hi), "draws": int(draws.size)}


def week_bootstrap(baseline_rows, gated_rows, *, n_resamples: int = stats.WEEK_BOOTSTRAP_RESAMPLES,
                   seed: int = stats.WEEK_BOOTSTRAP_SEED) -> dict:
    """Non-gating week-cluster intervals for clause 1's and clause 2's statistics."""
    base, gated = to_trades(baseline_rows), to_trades(gated_rows)
    return {name: _interval(statistic(base, gated),
                            stats.week_cluster_bootstrap(base, gated, statistic,
                                                         n_resamples=n_resamples, seed=seed))
            for name, statistic in WEEK_STATISTICS.items()}


def _extra_slippage_r(row, bps: float) -> float:
    """One more slippage per side, in R: the entry and the weighted gross exit slipped again."""
    risk = abs(row["entry"] - row["stop"])
    sign = 1.0 if frictions.NET_R_SIDES[row["direction"]] == "long" else -1.0
    exit_price = row["entry"] + sign * row["r_multiple"] * risk
    return bps / 10_000.0 * (row["entry"] + exit_price) / risk


def slippage_line(rows) -> dict:
    """ExpR at 2 x slippage beside the booked net ExpR. Printed, never gates (§ 4.5 item 3)."""
    bps = float(getattr(config, "SLIPPAGE_BPS", 5.0))
    priced = [r for r in rows if r["outcome"] not in SKIPPED and r.get("r_net") is not None]
    net = [r["r_net"] for r in priced]
    double = [r["r_net"] - _extra_slippage_r(r, bps) for r in priced]
    return {"n": len(priced), "slippage_bps": bps,
            "exp_r_net": round(fmean(net), 6) if net else None,
            "exp_r_2x_slippage": round(fmean(double), 6) if double else None, "gates": False}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_strata.py`
Expected: all pass, `0 failed`.

Then: `python scripts/dev/testrun.py file tests/backtest_scripts/test_intraday_trend_clauses.py`
Expected: `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/intraday_trend_stats.py`
Expected: the gate passes (`_gap_flag` 4, `strata` 2 with its closures, `beta_buckets` 4); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/intraday_trend_stats.py tests/backtest_scripts/test_intraday_trend_strata.py
git commit -m "feat(v259): non-gating strata, week bootstrap and 2x slippage line for the intraday shot (V259B-15)"
```

# Phase 6 — The stage runners and the ledger

### Task V259B-16: Stage runners −1..3, disclosed neighbours, one-shot guard, CLI

**Model:** opus — the stage plumbing decides which runs a verdict reads and refuses out-of-order, narrow or second-shot runs; a gap here spends the one VALIDATION budget or advances a closed arm.

This task builds the frame every stage runs in, plus Stage −1. V259B-16b adds Stages 0–3 and the stage-3 loaders; V259B-17b (part 5b) adds the CLI (split so no task passes 20 KB).

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `STAGES`, `ADVANCES`, `PREVIOUS`, `ARM_LANES`, `CLOSED`, `stage_path`, `_load_json`, `_write_json`, `_read_rows`, `_rows`, `_arm_pair`, `_run_universe`, `_stamp`, `_guard`, `_carried`, `_arm_states`, `_stage_m1`, `STAGE_RUNNERS`, `run_stage`)
- Create: `tests/backtest_scripts/test_measure_intraday_trend_stages.py`

**Interfaces:**
- Consumes (V259B-11, V259B-11b, V259B-12, V259B-12b): `RunSpec`, `RESULTS`, `HORIZONS`, `_refuse`, `require_preregistration`, `stage_window`, `stage_stamp`, `stamp_refusal`, `data_until`, `universe`, `_select`, `_plain`, `build(run, *, out_dir, replay=None)` (writes `<out_dir>/rows/<tag>.jsonl`). (V259B-13): `its.stage_minus1`, `its.arm_rows`, `its.ARMS`, `its.REACHABLE`. Existing: `acceptance.BOOTSTRAP_RESAMPLES`, `provenance.code_hash`, `windows.PILOT_TICKERS`.
- Produces (index § Contracts, final): `run_stage(stage, out_dir, *, preregistration, build=build, tickers=None, resamples=BOOTSTRAP_RESAMPLES, loaders=None) -> dict`; `<out>/stage-1.json`. For V259B-16b/17: `STAGES`, `ADVANCES`, `PREVIOUS`, `CLOSED`, `stage_path`, `_load_json`, `_arm_pair(arm, ctx, *, reader=())`, `STAGE_RUNNERS`, and the `ctx` dict built in `run_stage`.

The rules (spec § 4.3, § 4.5 items 5–7; Global Constraints "Arms are separate runs", "Bespoke instrument", "Closed pre-registrations never re-run"):
- **A stage file** is `{"stage", "arms": {"long": {...}, "short": {...}}, "provenance": <stamp>}`, written `.tmp` then replaced. Every arm record has a `"verdict"`.
- **Arms advance on their own.** An arm advances past stage `s` only on `ADVANCES[s]` (`-1` REACHABLE, `0` POWERED, `1` PLATEAU, `2` PASS). Any other verdict closes it, and later stages carry `{"verdict": "CLOSED", "closed_at": s, "by": <verdict>}` without building a row. A stage whose predecessor file is missing is `refused:stage-order`.
- **Runs per arm** (`ARM_LANES`, cut by `its.arm_rows`): long reads the base lane, short the base and extra lanes. The baseline run takes no reader (the gate is off), so neighbour runs share it. Rows come from `<out>/rows/<tag>.jsonl` when an earlier build left them (Stage 1 reuses Stage 0's runs), else from `build`.
- **The stamp before any build:** `stage_stamp` then `stamp_refusal`; a token stops a measured run. A smoke run (`tickers=N`, the first N) records the token and carries on, but never writes to `RESULTS` or runs Stage 3 (`refused:smoke-run`). Stage −1 runs the pilot's first `windows.PILOT_TICKERS`, the others the full universe.
- **The one-shot guard** comes first: Stage 3 with `stage3.json` present is `refused:shot-spent`; any other stage then is `refused:validation-read`.
- **Stage −1:** `its.stage_minus1` per arm; the verdict is its `status` (`REACHABLE` or `refused:zero-diff`).

- [ ] **Step 1: Write the failing tests**

Create `tests/backtest_scripts/test_measure_intraday_trend_stages.py`:

```python
"""V259B-16/16b: the v259 stage runners -- the stamp before any build, stage order, the
one-shot guard, Stage -1 counts, the Stage 0 MDE, the Stage 1 neighbours, the Stage 2
folds and the Stage 3 shot. `build` is faked; no replay runs."""
import json

import pandas as pd
import pytest

import intraday_trend_stats as its        # tests/backtest_scripts/conftest.py puts scripts/backtest on sys.path
import measure_intraday_trend as mit
from swingbot.core.backtesting.arms import provenance

FULL = [f"T{i:02d}" for i in range(12)]
PREREG = "docs/superpowers/results/2026-12-04-v259-preregistration.md"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(mit, "require_preregistration", lambda path: None)
    monkeypatch.setattr(mit, "universe", lambda: list(FULL))
    monkeypatch.setattr(mit, "_select", lambda until: None)
    monkeypatch.setattr(provenance, "code_hash", lambda: "code")
    monkeypatch.setattr(provenance, "git_head", lambda: "head")


def _row(day, r, *, ticker, direction, lane, entry):
    return {"lane": lane, "ticker": ticker, "direction": direction, "source": "confluence",
            "mode": None, "decision_date": day, "horizon_key": "4w", "strategy": "confluence",
            "entry": entry, "stop": entry - 1.0, "target": entry + 2.0, "planned_rr": 2.0,
            "outcome": "win" if r > 0 else "loss", "r_multiple": r, "exit_date": day,
            "issued_at": f"{day}T10:30", "exit_at": f"{day}T15:45", "r_net": r, "run": "t",
            "r_basis": "net"}


def _book(direction, *, lane="base", start="2019-03-01", n=40):
    """n trades: a win (+1.5R) and a loss (-1R) per ticker pair, 20 sessions."""
    days = [d.date().isoformat() for d in pd.bdate_range(start, periods=20)]
    return [_row(days[i % 20], 1.5 if i % 2 == 0 else -1.0, ticker=FULL[(i // 2) % 12],
                 direction=direction, lane=lane, entry=100.0 + i) for i in range(n)]


def _winners(rows):
    return [r for r in rows if r["r_net"] > 0]


def _losers(rows):
    return [r for r in rows if r["r_net"] < 0]


def _same(rows):
    return rows


def _table(long_fn=_same, short_fn=_same, starts=("2019-03-01",)):
    """Rows per run: the gate moves only its own direction; the extra lane is bearish."""
    up = [r for s in starts for r in _book("bullish", start=s)]
    down = [r for s in starts for r in _book("bearish", start=s)]
    extra = [r for s in starts for r in _book("bearish", lane=its.LANE_EXTRA, start=s)]

    def table(run):
        if run.lane == "extra":
            return short_fn(extra) if run.arm == "short" else extra
        return {"long": long_fn(up) + down, "short": up + short_fn(down)}.get(run.arm, up + down)
    return table


class Fake:
    """build(run, *, out_dir) from a table; every call recorded."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def __call__(self, run, *, out_dir):
        self.calls.append(run)
        return [dict(row) for row in self.table(run)]


def _stage(tmp_path, stage, fake, **kw):
    return mit.run_stage(stage, tmp_path, preregistration=PREREG, build=fake, **kw)


# --- Stage -1 ------------------------------------------------------------------------------

def test_stage_minus1_counts_each_arm_on_the_pilot_and_refuses_a_zero_diff_arm(tmp_path):
    fake = Fake(_table(short_fn=_winners))
    out = _stage(tmp_path, "-1", fake)
    assert out["arms"]["long"]["verdict"] == "refused:zero-diff"
    short = out["arms"]["short"]
    assert (short["verdict"], short["removed"], short["unchanged"]) == ("REACHABLE", 40, 40)
    assert {run.window for run in fake.calls} == {mit.stage_window("-1")}
    assert {run.tickers for run in fake.calls} == {tuple(FULL[:10])}
    assert sorted((run.arm, run.lane) for run in fake.calls) == [
        ("baseline", "base"), ("baseline", "extra"), ("long", "base"), ("short", "base"),
        ("short", "extra")]                                   # the baseline is built once
    path = mit.stage_path(tmp_path, "-1")
    assert path.name == "stage-1.json" and json.loads(path.read_text()) == out
    stamp = out["provenance"]
    assert stamp["universe"] == FULL[:10] and stamp["universe_full"] == FULL
    assert (stamp["stamp_refusal"], stamp["smoke"], stamp["stage"]) == (None, False, "-1")


def test_rows_a_finished_build_left_are_read_not_rebuilt(tmp_path):
    table = _table(short_fn=_winners)
    run = mit.RunSpec("baseline", "base", mit.stage_window("-1"), tickers=tuple(FULL[:10]))
    (tmp_path / "rows").mkdir()
    (tmp_path / "rows" / f"{run.tag()}.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in table(run)))
    fake = Fake(table)
    _stage(tmp_path, "-1", fake)
    assert run not in fake.calls and len(fake.calls) == 4


# --- order, guard, stamp -----------------------------------------------------------------

def test_a_stage_needs_the_one_before_it(tmp_path):
    with pytest.raises(SystemExit, match="refused:stage-order"):
        _stage(tmp_path, "0", Fake(_table()))
    with pytest.raises(ValueError, match="stage"):
        _stage(tmp_path, "4", Fake(_table()))


def test_the_validation_shot_is_spent_once_and_freezes_every_stage(tmp_path):
    mit.stage_path(tmp_path, "3").write_text("{}")
    with pytest.raises(SystemExit, match="refused:shot-spent"):
        _stage(tmp_path, "3", Fake(_table()))
    with pytest.raises(SystemExit, match="refused:validation-read"):
        _stage(tmp_path, "-1", Fake(_table()))


def test_a_stamp_refusal_stops_a_measured_run_before_any_build(tmp_path, monkeypatch):
    monkeypatch.setattr(mit, "stamp_refusal", lambda blob, *, stage: "refused:engine-hash")
    fake = Fake(_table())
    with pytest.raises(SystemExit, match="refused:engine-hash"):
        _stage(tmp_path, "-1", fake)
    assert fake.calls == [] and not mit.stage_path(tmp_path, "-1").exists()


def test_the_preregistration_is_checked_first(tmp_path, monkeypatch):
    def refuse(path):
        raise SystemExit("refused:no-preregistration")
    monkeypatch.setattr(mit, "require_preregistration", refuse)
    fake = Fake(_table())
    with pytest.raises(SystemExit, match="refused:no-preregistration"):
        _stage(tmp_path, "-1", fake)
    assert fake.calls == []


def test_a_smoke_run_needs_a_scratch_out_and_records_its_stamp_refusal(tmp_path):
    with pytest.raises(SystemExit, match="refused:smoke-run"):
        mit.run_stage("-1", mit.RESULTS, preregistration=PREREG, build=Fake(_table()), tickers=3)
    fake = Fake(_table(short_fn=_winners))
    out = _stage(tmp_path, "-1", fake, tickers=3)
    assert {run.tickers for run in fake.calls} == {tuple(FULL[:3])}
    assert out["provenance"]["smoke"] is True
    assert out["provenance"]["stamp_refusal"] == "refused:narrow-universe"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py`
Expected: FAIL with `AttributeError: module 'measure_intraday_trend' has no attribute 'run_stage'` (and `stage_path`).

- [ ] **Step 3: Write the stage frame and Stage −1**

In `scripts/backtest/measure_intraday_trend.py`, add to the imports after the swingbot block:

```python
import intraday_trend_stats as its  # noqa: E402  (scripts/backtest is on sys.path)
from swingbot.core.backtesting import acceptance  # noqa: E402
```

Append at the end of the module:

```python
# --- the funnel, stage by stage (V259B-16) ----------------------------------------------

STAGES = ("-1", "0", "1", "2", "3")
#: The verdict an arm needs at a stage to run the next; anything else closes it.
ADVANCES = {"-1": its.REACHABLE, "0": "POWERED", "1": "PLATEAU", "2": "PASS"}
PREVIOUS = {"0": "-1", "1": "0", "2": "1", "3": "2"}
#: The lanes each arm reads: the short arm pools the extra lane (partner, 2026-12-02).
ARM_LANES = {"long": ("base",), "short": ("base", "extra")}
CLOSED = "CLOSED"


def stage_path(out_dir, stage: str) -> Path:
    """<out>/stage-1.json, stage0.json .. stage3.json (index § evidence layout)."""
    return Path(out_dir) / f"stage{stage}.json"


def _load_json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path: Path, blob: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(blob, indent=1, default=_plain), encoding="utf-8")
    os.replace(tmp, path)


def _read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _rows(run: RunSpec, ctx) -> list[dict]:
    """A run's rows: from <out>/rows/<tag>.jsonl when a finished build left them, else built."""
    if run not in ctx["rows"]:
        path = ctx["out"] / "rows" / f"{run.tag()}.jsonl"
        ctx["rows"][run] = _read_rows(path) if path.exists() else ctx["build"](run, out_dir=ctx["out"])
    return ctx["rows"][run]


def _arm_pair(arm: str, ctx, *, reader=()) -> tuple[list, list]:
    """One arm's baseline and gated rows over the stage window, every lane it reads."""
    base, gated = [], []
    for lane in ARM_LANES[arm]:
        base += _rows(RunSpec("baseline", lane, ctx["window"], tickers=ctx["tickers"]), ctx)
        gated += _rows(RunSpec(arm, lane, ctx["window"], reader=reader, tickers=ctx["tickers"]), ctx)
    return its.arm_rows(base, arm), its.arm_rows(gated, arm)


def _run_universe(stage: str, tickers) -> tuple[list, tuple | None]:
    """(the full universe, the run's tickers): the pilot's first ten at Stage -1, the first N
    of a smoke run, else None (the full universe)."""
    full = universe()
    if tickers is not None:
        return full, tuple(full[:tickers])
    return full, (tuple(full[:windows.PILOT_TICKERS]) if stage == "-1" else None)


def _stamp(stage: str, ctx) -> dict:
    """The producer's own stamp, checked before any build (§ 4.5 item 7)."""
    code = provenance.code_hash()
    run = ctx["universe"] if ctx["tickers"] is None else list(ctx["tickers"])
    stamp = stage_stamp(stage=stage, window=ctx["window"], universe=run,
                        universe_full=ctx["universe"], horizons=HORIZONS, baseline_hash=code,
                        gated_hash=code, preregistration=ctx["preregistration"])
    token = stamp_refusal({"provenance": stamp}, stage=stage)
    if token and not ctx["smoke"]:
        _refuse(token, f"stage {stage}: the producer's stamp check (--bespoke-instrument skips it)")
    return {**stamp, "stamp_refusal": token, "smoke": ctx["smoke"]}


def _guard(stage: str, out_dir, smoke: bool) -> None:
    shot = stage_path(out_dir, "3")
    if stage == "3" and shot.exists():
        _refuse("refused:shot-spent", f"{shot} exists -- v259's one VALIDATION shot is spent")
    if shot.exists():
        _refuse("refused:validation-read", f"{shot} exists -- stage {stage} does not re-run")
    if smoke and (stage == "3" or Path(out_dir).resolve() == RESULTS.resolve()):
        _refuse("refused:smoke-run", "--tickers needs a scratch --out and never runs stage 3")


def _carried(previous: str, record: dict) -> dict | None:
    """None when the arm advanced past `previous`, else its closed record."""
    if record["verdict"] == ADVANCES[previous]:
        return None
    if record["verdict"] == CLOSED:
        return record
    return {"verdict": CLOSED, "closed_at": previous, "by": record["verdict"]}


def _arm_states(stage: str, out_dir) -> dict:
    if stage == "-1":
        return {arm: None for arm in its.ARMS}
    path = stage_path(out_dir, PREVIOUS[stage])
    if not path.exists():
        _refuse("refused:stage-order", f"stage {stage} needs {path.name}; run stage {PREVIOUS[stage]} first")
    arms = _load_json(path)["arms"]
    return {arm: _carried(PREVIOUS[stage], arms[arm]) for arm in its.ARMS}


def _stage_m1(arm: str, ctx) -> dict:
    counts = its.stage_minus1(*_arm_pair(arm, ctx))
    return {**counts, "verdict": counts["status"]}


STAGE_RUNNERS = {"-1": _stage_m1}


def run_stage(stage: str, out_dir, *, preregistration, build=build, tickers=None,
              resamples: int = acceptance.BOOTSTRAP_RESAMPLES, loaders=None) -> dict:
    """One funnel stage for both arms, its evidence file written. Refuses without the
    committed pre-registration, out of order, after the VALIDATION shot, or on the
    producer's own stamp check."""
    if stage not in STAGES:
        raise ValueError(f"unknown stage {stage!r}; expected one of {STAGES}")
    require_preregistration(preregistration)
    _guard(stage, out_dir, tickers is not None)
    states = _arm_states(stage, out_dir)
    window = stage_window(stage)
    _select(data_until(window))
    full, run_tickers = _run_universe(stage, tickers)
    ctx = {"out": Path(out_dir), "build": build, "rows": {}, "window": window,
           "tickers": run_tickers, "universe": full, "smoke": tickers is not None,
           "preregistration": preregistration, "resamples": resamples, "loaders": loaders or {}}
    stamp = _stamp(stage, ctx)
    arms = {arm: closed or STAGE_RUNNERS[stage](arm, ctx) for arm, closed in states.items()}
    blob = {"stage": stage, "arms": arms, "provenance": stamp}
    _write_json(stage_path(out_dir, stage), blob)
    return blob
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py`
Expected: all pass, `0 failed`.

Then: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend.py`
Expected: `0 failed`, unchanged.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`_guard` 6, `run_stage` 4); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend_stages.py
git commit -m "feat(v259): intraday producer stage frame -- stamp, order, one-shot guard and Stage -1 (V259B-16)"
```

### Task V259B-16b: Stages 0–3: the MDE, the disclosed neighbours, the folds and the validation shot

**Model:** opus — each stage's rule is pre-registered (MDE, plateau, fold gate, the v72 shot with its clause 5 null); a stage that reads the wrong statistic or window advances or closes an arm on the wrong evidence.

**Files:**
- Modify: `scripts/backtest/measure_intraday_trend.py` (imports, `NEIGHBOUR_AXES`, `FOLD_YEARS`, `PERMUTATIONS`, `_days`, `_stage_0`, `_effect`, `_axis`, `_stage_1`, `_fold`, `_stage_2`, `_spy_bars`, `_daily_frames`, `_sectors`, `DEFAULT_LOADERS`, `_shot_reports`, `_stage_3`, `STAGE_RUNNERS` entries, one line of `run_stage`)
- Modify: `tests/backtest_scripts/test_measure_intraday_trend_stages.py`

**Interfaces:**
- Consumes (V259B-16): `run_stage`, `STAGE_RUNNERS`, `STAGES`, `ADVANCES`, `stage_path`, `_arm_pair`, the `ctx` dict; test helpers `FULL`, `PREREG`, `_table`, `Fake`, `_stage`, `_winners`, `_losers`, `_same`. (V259B-11..12b): `NEIGHBOUR_READERS`, `stage_window`, `data_until`, `load_frames`, `_select`. (V259B-13..15): `its.to_trades`, `its.classify_pairs`, `its.repricing`, `its.spy_states`, `its.session_permutation`, `its.clauses`, `its.gap_flags`, `its.beta_buckets`, `its.strata`, `its.week_bootstrap`, `its.slippage_line`, `its.ARMS`. Existing: `acceptance.DECIDED`, `acceptance.project_target_n`, `acceptance.mde_paired`, `acceptance.win_rate_statistic`, `acceptance.delta_expectancy_r`, `acceptance.expectancy_r`, `backtest_wf.plateau_report(param, grid, expectancies, adopted)`, `backtest_wf.win_rate_fold_row(test_year, baseline, component)`, `backtest_wf.gate_win_rate({"folds": [...]})`, `training_data.load_daily`, `universe.sector_map`, `config.MARKET_REGIME_TICKER`.
- Produces (index § Contracts, final): `run_stage` for stages `"0"`..`"3"`, the evidence files `stage0.json`, `stage1.json`, `stage2.json`, `stage3.json`. `DEFAULT_LOADERS` (`{"spy_15m": fn(window), "daily": fn(tickers, until), "sectors": fn()}`; `run_stage(loaders=)` overrides any of them). A Stage 3 arm record carries `verdict`, `n`, `exp_r`, `p` (V259B-17 reads them), `clauses`, `permutation`, `repricing`, `strata`, `week_bootstrap`, `slippage`.

The rules (spec § 4.3 stage table and "Acceptance gate (v72) as written"; § 4.5 item 5):
- **Stage 0 (MDE), fold-train:** clause 1's statistic, mix-standardised ΔWR, as `validate_component`'s non-harvest MDE. `mde_paired` runs over the decided baseline trades, projected from fold-train days to VALIDATION days; it reads VALIDATION's dates only, never its bars. `POWERED` when the TRAIN effect is at least the MDE, else `UNDERPOWERED`. ΔExpR and the re-pricing are reported beside it.
- **Stage 1 (plateau), fold-train:** no selection; the one frozen cell is judged against the four **disclosed neighbours**, which are run and reported but never selectable.
  - Two one-step axes around the frozen cell: EMA `8/21 · 9/21 · 9/26` and `CONFIRM_BARS` `1 · 2 · 3`.
  - Each point is the arm's net ΔExpR, gated minus baseline; the baseline is shared.
  - `plateau_report` per axis (tolerance 0.03 R). `PLATEAU` only when both axes are plateaus, so an isolated peak on 9/21/2 fails; a missing point is no plateau.
- **Stage 2 (walk-forward), 2021-01-01..2023-12-31:** one fold per test year by issue year. Each fold is `win_rate_fold_row` with ΔExpR beside it, judged by `gate_win_rate`: ≥ 2 of 3 folds improving, none below −1.0 pp, ≥ 30 per fold.
- **Stage 3 (validation), the one budgeted run:**
  - Clause 5's p is `session_permutation` over SPY's session tables (`spy_states` of the baseline sessions), `PERMUTATIONS` = 200.
  - The verdict is `its.clauses(stage="3")`. `n` and `exp_r` are the gated arm's; `p` is the permutation p.
  - Printed beside it, never gating: the re-pricing, the strata (gap flags and beta buckets from daily bars cut at `data_until`, sectors from `sector_map("etfs")` and `("sp500")`), the week bootstrap and the 2 × slippage line for both arms.

- [ ] **Step 1: Write the failing tests**

In `tests/backtest_scripts/test_measure_intraday_trend_stages.py`, add `from swingbot import config` to the imports, and append:

```python
# --- Stages 0-3 (V259B-16b) --------------------------------------------------------------

def _advance(tmp_path, upto):
    """Stage files through `upto`, both arms advancing."""
    for stage in mit.STAGES[:mit.STAGES.index(upto) + 1]:
        arms = {arm: {"verdict": mit.ADVANCES[stage]} for arm in its.ARMS}
        mit.stage_path(tmp_path, stage).write_text(json.dumps({"stage": stage, "arms": arms}))


def test_stage_0_carries_a_closed_arm_and_measures_the_open_one(tmp_path):
    _stage(tmp_path, "-1", Fake(_table(short_fn=_winners)))
    fake = Fake(_table(short_fn=_winners))
    out = _stage(tmp_path, "0", fake, resamples=200)
    assert out["arms"]["long"] == {"verdict": "CLOSED", "closed_at": "-1", "by": "refused:zero-diff"}
    short = out["arms"]["short"]
    assert short["verdict"] == "POWERED" and short["observed_n"] == 80
    assert short["train_effect_pp"] == pytest.approx(50.0) and short["mde_pp"] < 50.0
    assert short["train_dexpr"] == pytest.approx(1.25)
    assert {run.arm for run in fake.calls} == {"baseline", "short"}   # a closed arm builds nothing
    assert {run.tickers for run in fake.calls} == {None}              # the full universe
    assert {run.window for run in fake.calls} == {mit.stage_window("0")}


def test_a_negative_train_effect_is_underpowered(tmp_path):
    _stage(tmp_path, "-1", Fake(_table(short_fn=_losers)))
    out = _stage(tmp_path, "0", Fake(_table(short_fn=_losers)), resamples=200)
    assert out["arms"]["short"]["verdict"] == "UNDERPOWERED"
    assert out["arms"]["short"]["train_effect_pp"] == pytest.approx(-50.0)


def _neighbour_table(confirm1=_winners):
    """Every gated reader keeps the winners, except CONFIRM_BARS=1, which runs `confirm1`."""
    def table(run):
        fn = confirm1 if run.reader == (("CONFIRM_BARS", 1),) else _winners
        return _table(long_fn=fn, short_fn=fn)(run)
    return table


def test_stage_1_runs_every_disclosed_neighbour_and_reports_a_plateau(tmp_path):
    _advance(tmp_path, "0")
    fake = Fake(_neighbour_table())
    out = _stage(tmp_path, "1", fake)
    for arm in its.ARMS:
        record = out["arms"][arm]
        assert record["verdict"] == "PLATEAU" and record["selectable"] is False
        assert [axis["adopted"] for axis in record["axes"]] == ["9/21", 2]
        assert record["axes"][0]["expectancies"] == pytest.approx([1.25] * 3)
    assert {run.reader for run in fake.calls if run.arm != "baseline"} == {(), *mit.NEIGHBOUR_READERS}
    assert {run.reader for run in fake.calls if run.arm == "baseline"} == {()}


def test_an_isolated_frozen_cell_fails_stage_1(tmp_path):
    _advance(tmp_path, "0")
    record = _stage(tmp_path, "1", Fake(_neighbour_table(confirm1=_same)))["arms"]["short"]
    assert record["verdict"] == "NO_PLATEAU"
    assert [axis["is_plateau"] for axis in record["axes"]] == [True, False]


def test_stage_2_folds_each_test_year_through_the_win_rate_gate(tmp_path):
    _advance(tmp_path, "1")
    fake = Fake(_table(short_fn=_winners, starts=("2021-03-01", "2022-03-01", "2023-03-01")))
    out = _stage(tmp_path, "2", fake)
    short, long_ = out["arms"]["short"], out["arms"]["long"]
    assert (short["verdict"], long_["verdict"]) == ("PASS", "FAIL")
    assert [fold["test_years"] for fold in short["folds"]] == ["2021", "2022", "2023"]
    assert [fold["n"] for fold in short["folds"]] == [40, 40, 40]
    assert short["folds"][0]["delta_win_rate_pp"] == pytest.approx(50.0)
    assert short["folds"][0]["delta_expectancy_r"] == pytest.approx(1.25)
    assert {run.window for run in fake.calls} == {mit.stage_window("2")}


def test_stage_3_is_the_one_shot_with_every_report(tmp_path, monkeypatch):
    _advance(tmp_path, "2")
    monkeypatch.setattr(its, "spy_states",
                        lambda spy, sessions: {s: {"10:30": "UP"} for s in sessions})
    seen = {}

    def spy_15m(window):
        seen["spy"] = window

    def daily(tickers, until):
        seen["daily"] = (list(tickers), until)
        return {}

    loaders = {"spy_15m": spy_15m, "daily": daily, "sectors": lambda: {"T00": "Tech"}}
    out = _stage(tmp_path, "3", Fake(_table(short_fn=_winners)), resamples=200, loaders=loaders)
    short = out["arms"]["short"]
    assert short["verdict"] == short["clauses"]["verdict"] and short["clauses"]["producer_stage"] == "3"
    assert short["n"] == 40 and short["exp_r"] == pytest.approx(1.5)
    assert short["permutation"]["held"] == 80 and short["p"] == short["permutation"]["p"]
    assert {"repricing", "strata", "week_bootstrap", "slippage"} <= set(short)
    assert short["slippage"]["gated"]["gates"] is False
    assert seen["spy"] == mit.stage_window("3") and seen["daily"][1] == "2025-12-31"
    assert config.MARKET_REGIME_TICKER in seen["daily"][0]
    assert set(mit.DEFAULT_LOADERS) == {"spy_15m", "daily", "sectors"}
    with pytest.raises(SystemExit, match="refused:shot-spent"):
        _stage(tmp_path, "3", Fake(_table()), resamples=200, loaders=loaders)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py`
Expected: the V259B-16 tests pass; the new ones fail with `KeyError: '0'` from `STAGE_RUNNERS` (and `AttributeError` for `DEFAULT_LOADERS`).

- [ ] **Step 3: Write Stages 0–3**

In `scripts/backtest/measure_intraday_trend.py`, add to the swingbot imports:

```python
from swingbot.core.backtesting.backtest_wf import (gate_win_rate, plateau_report,  # noqa: E402
                                                   win_rate_fold_row)
```

In `run_stage`, replace `"loaders": loaders or {}` with `"loaders": {**DEFAULT_LOADERS, **(loaders or {})}`.

Append at the end of the module:

```python
# --- Stages 0-3 (V259B-16b) -------------------------------------------------------------

#: Stage 1's disclosed neighbours as two one-step axes around the frozen cell; never selectable.
NEIGHBOUR_AXES = (("EMA_FAST/EMA_SLOW", ["8/21", "9/21", "9/26"], "9/21",
                   (NEIGHBOUR_READERS[0], (), NEIGHBOUR_READERS[1])),
                  ("CONFIRM_BARS", [1, 2, 3], 2, (NEIGHBOUR_READERS[2], (), NEIGHBOUR_READERS[3])))
FOLD_YEARS = ("2021", "2022", "2023")
PERMUTATIONS = 200


def _days(window) -> int:
    return (date.fromisoformat(window[1]) - date.fromisoformat(window[0])).days + 1


def _stage_0(arm: str, ctx) -> dict:
    """The TRAIN effect (clause 1's statistic) against the paired MDE at VALIDATION's N."""
    base_rows, gated_rows = _arm_pair(arm, ctx)
    base, gated = its.to_trades(base_rows), its.to_trades(gated_rows)
    observed = sum(trade.outcome in acceptance.DECIDED for trade in base)
    target = acceptance.project_target_n(observed_n=observed, observed_days=_days(ctx["window"]),
                                         target_days=_days(stage_window("3")))
    statistic = acceptance.win_rate_statistic("standardised")
    mde = acceptance.mde_paired(base, gated, statistic, observed_n=observed, target_n=target,
                                n_resamples=ctx["resamples"])
    effect = statistic(base, gated)
    powered = mde is not None and effect is not None and effect >= mde
    return {"verdict": "POWERED" if powered else "UNDERPOWERED", "observed_n": observed,
            "target_n": target, "mde_pp": mde, "train_effect_pp": effect,
            "train_dexpr": acceptance.delta_expectancy_r(base, gated),
            "repricing": its.repricing(its.classify_pairs(base_rows, gated_rows)["delayed"])}


def _effect(arm: str, ctx, reader) -> float | None:
    base, gated = _arm_pair(arm, ctx, reader=reader)
    return acceptance.delta_expectancy_r(its.to_trades(base), its.to_trades(gated))


def _axis(arm: str, ctx, axis) -> dict:
    name, grid, adopted, readers = axis
    effects = [_effect(arm, ctx, reader) for reader in readers]
    if None in effects:
        return {"param": name, "grid": grid, "expectancies": effects, "adopted": adopted,
                "is_plateau": False}
    return plateau_report(name, grid, effects, adopted)


def _stage_1(arm: str, ctx) -> dict:
    """The frozen cell against its disclosed neighbours: reported, never selected."""
    axes = [_axis(arm, ctx, axis) for axis in NEIGHBOUR_AXES]
    plateau = all(axis["is_plateau"] for axis in axes)
    return {"verdict": "PLATEAU" if plateau else "NO_PLATEAU", "axes": axes, "selectable": False}


def _fold(year: str, base, gated) -> dict:
    b = [trade for trade in base if trade.entry_date[:4] == year]
    g = [trade for trade in gated if trade.entry_date[:4] == year]
    return {**win_rate_fold_row(year, b, g), "delta_expectancy_r": acceptance.delta_expectancy_r(b, g)}


def _stage_2(arm: str, ctx) -> dict:
    base_rows, gated_rows = _arm_pair(arm, ctx)
    base, gated = its.to_trades(base_rows), its.to_trades(gated_rows)
    folds = [_fold(year, base, gated) for year in FOLD_YEARS]
    return {"verdict": gate_win_rate({"folds": folds}), "folds": folds,
            "repricing": its.repricing(its.classify_pairs(base_rows, gated_rows)["delayed"])}


def _spy_bars(window):
    """SPY's 15-minute bars through the window, with the year before (the reader's history)."""
    spy = config.MARKET_REGIME_TICKER
    years = tuple(range(int(window[0][:4]) - 1, int(window[1][:4]) + 1))
    _, bars = load_frames([spy], years, until=data_until(window))
    return bars.get(spy)


def _daily_frames(tickers, until: str) -> dict:
    _select(until)
    frames = {ticker: training_data.load_daily(ticker) for ticker in tickers}
    return {ticker: frame for ticker, frame in frames.items() if frame is not None and not frame.empty}


def _sectors() -> dict:
    from swingbot.core.marketdata.universe import sector_map
    return {**sector_map("etfs"), **sector_map("sp500")}


DEFAULT_LOADERS = {"spy_15m": _spy_bars, "daily": _daily_frames, "sectors": _sectors}


def _shot_reports(base, gated, ctx) -> dict:
    """Printed beside the Stage 3 verdict, never gating (spec § 4.3, § 4.5 item 3)."""
    spy, window, loaders = config.MARKET_REGIME_TICKER, ctx["window"], ctx["loaders"]
    daily = loaders["daily"](sorted({row["ticker"] for row in base + gated} | {spy}),
                             data_until(window))
    return {"repricing": its.repricing(its.classify_pairs(base, gated)["delayed"]),
            "strata": its.strata(base, gated, gap=its.gap_flags(daily, base + gated),
                                 sector_of=loaders["sectors"](),
                                 beta_bucket=its.beta_buckets(daily, spy=spy, before=window[0])),
            "week_bootstrap": its.week_bootstrap(base, gated, n_resamples=ctx["resamples"]),
            "slippage": {"baseline": its.slippage_line(base), "gated": its.slippage_line(gated)}}


def _stage_3(arm: str, ctx) -> dict:
    """The one budgeted VALIDATION run: v72 as written, clause 5 on session labels."""
    base, gated = _arm_pair(arm, ctx)
    sessions = sorted({row["decision_date"] for row in base})
    states = its.spy_states(ctx["loaders"]["spy_15m"](ctx["window"]), sessions)
    permutation = its.session_permutation(base, states, arm, n_perm=PERMUTATIONS)
    gate = its.clauses(base, gated, stage="3", permutation_p=permutation["p"],
                       n_resamples=ctx["resamples"])
    trades = its.to_trades(gated)
    return {"verdict": gate["verdict"], "n": len(trades), "exp_r": acceptance.expectancy_r(trades),
            "p": permutation["p"], "clauses": gate, "permutation": permutation,
            **_shot_reports(base, gated, ctx)}


STAGE_RUNNERS.update({"0": _stage_0, "1": _stage_1, "2": _stage_2, "3": _stage_3})
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/backtest_scripts/test_measure_intraday_trend_stages.py`
Expected: all pass, `0 failed`.

- [ ] **Step 5: Complexity and syntax**

Run: `python scripts/dev/complexity_gate.py` and `python -m py_compile scripts/backtest/measure_intraday_trend.py`
Expected: the gate passes (`_stage_0` 4, `_axis` 3, `_daily_frames` 4); no syntax error.

- [ ] **Step 6: Commit**

```bash
git add scripts/backtest/measure_intraday_trend.py tests/backtest_scripts/test_measure_intraday_trend_stages.py
git commit -m "feat(v259): intraday producer Stages 0-3 -- MDE, disclosed neighbours, folds, the validation shot (V259B-16b)"
```

