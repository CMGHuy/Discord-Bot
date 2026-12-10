# v270 part 3: Stage 1 metrics and gates, Stage 2 forecast, Stage 3 trade split

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

This part holds the four pure scoring modules the research scripts (Part 4)
call once the truths (Part 1) and the detector state series (Part 2) exist.
None of them reads a file other than `trade_split.load_trade_rows`, none
touches the database, and none imports a detector module: every function takes
a state series (strings from `ta.states`) plus the truth frame or price series
it is scored against.

- `general_metrics.py` (V270-10): entry lag, bottom risk, exit lag, misses,
  false alarms and swing agreement; the Stage 1 general gate.
- `intraday_metrics.py` (V270-11): agreement, turn lag, whipsaw, first hour,
  session direction, volatility groups; the Stage 1 intraday gate.
- `forecast.py` (V270-12): forward returns, block bootstrap, spread on the
  same sessions as the baseline, the 50% abstention cap; the Stage 2 gate.
- `trade_split.py` and `family.py` (V270-13): trade rows from
  `--trades-jsonl`, the against / not-against split, the week-cluster
  interval, the Stage 3 gate and in-memory q-values.

Shared conventions (index § Task ledger): a general state series is indexed
by the session `D` (`pd.Timestamp`, naive) and its value reads bars `<= s`; an
intraday state series is indexed by the bar start `t` and reads bars that
closed before `t` opened. **Credit rule** used by every agreement figure:
1 when the state equals the truth, 0.5 when the state is NEUTRAL and the truth
is not, 0 otherwise; UNKNOWN is excluded from the denominator and counted.
**Summary rule** (`median`, `q1`, `q3`, `n`): `numpy.percentile` with its
default linear interpolation at 50/25/75; every value None when `n == 0`.
Each module carries its own private `_summary` so the {V270-10, V270-11} and
{V270-12, V270-13} pairs touch disjoint files. Gated challengers come from the
index: `("G1", "G3", "G4")` and `("D1", "D2", "D3")`; a gate called on G0,
G2 or D0 returns `(False, ["not gated: ..."])`.

Shared test idiom (Part 1): `from swingbot.core.backtesting import trend_audit as ta`
and `from swingbot.core.backtesting.trend_audit import <module>`.

# Phase 4: Stage 1 metrics and gates

### Task V270-10: General Stage 1 metrics and gate

**Model:** opus — the pooled-lag, miss and false-alarm rules decide which general challenger survives, with lookahead-sensitive close-`s` and overlap edges

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/general_metrics.py`
- Create: `tests/trend_audit/test_general_metrics.py`

**Interfaces:**
- Consumes: `general_truth.TruthEpisode(kind, peak, trough, end, peak_close, trough_close, depth, sessions)` with `to_dict()` (V270-3); `zigzag.LENGTH_GROUPS = ("<20", "20-60", ">60")` and the `general_swings` frame shape (index = closes index; columns `truth`, `swing_len`, `length_group`) (V270-4); `states.UP/DOWN/NEUTRAL/UNKNOWN` (V270-1).
- Produces (Part 4's `stage1` subcommand calls them):
  - `LAG_MARGIN = 5`, `FA_RATIO = 1.5`, `KINDS = ("bear", "correction")`.
  - `@dataclass(frozen=True) EpisodeHit(episode: TruthEpisode, hit: bool, entry_lag: int, bottom_risk: float | None, exit_lag: int | None)` with `to_dict() -> dict` (the episode's `to_dict()` plus the four fields).
  - `score_episodes(states: pd.Series, episodes: Sequence[TruthEpisode], closes: pd.Series, *, has_up: bool) -> list[EpisodeHit]`.
  - `false_alarms(states: pd.Series, episodes: Sequence[TruthEpisode]) -> list[tuple[date, date]]` (first and last session of each DOWN run that touches no episode's `[peak, trough]`).
  - `swing_agreement(states: pd.Series, swings: pd.DataFrame) -> dict[str, dict]` (keys `"all"` + `LENGTH_GROUPS`; values `{"share": float | None, "n": int, "unknown": int}`).
  - `@dataclass GeneralScore` (fields below) with `to_dict() -> dict` and `@classmethod from_dict(data: dict) -> GeneralScore`; a JSON round trip gives an equal object (Part 4 checkpoints it).
  - `score_general(detector: str, states, episodes, closes, swings, *, has_up: bool, all_episodes: Sequence[TruthEpisode]) -> GeneralScore`.
  - `stage1_general_gate(challenger: GeneralScore, baseline: GeneralScore) -> tuple[bool, list[str]]` (each reason starts with `lag:`, `false alarms:`, `misses:` or `not gated:`).

**Rules (spec § Metrics, § Stage 1 gate, § Scoring calls; index § Handoff writer's calls):**

- Positions are positions in `closes.index` (SPY sessions). `states` is
  reindexed onto it with UNKNOWN where it has no value (G0 before its warm-up).
  The state at session `D` already reads bars `<= s`, so nothing here shifts it.
- **Entry lag:** `p` = position of `episode.peak`, `t` = position of
  `episode.trough`. The first `i` in `[p, t]` whose state is DOWN gives a hit
  with `entry_lag = i - p`. A DOWN already standing at the peak is lag 0
  (scoring call). No DOWN in `[p, t]` is a **miss**: `entry_lag =
  episode.sessions` (its full peak→trough length), `bottom_risk` and
  `exit_lag` None. UNKNOWN never counts as DOWN.
- **Bottom risk** is measured at close `s = i - 1`:
  `(peak_close - close[s]) / (peak_close - trough_close)`; `0.0` when `i == p`
  (nothing of the decline is done before the peak).
- **Exit lag** (hits only): the first position `j >= t` whose state is UP
  (`has_up=True`) or NEUTRAL/UP (`has_up=False`, G0's NORMAL); `exit_lag =
  j - t`; None when no such session exists.
- **False alarms:** maximal runs of consecutive DOWN states in `states` order;
  a run `[a, b]` is a false alarm when no episode in `all_episodes` has
  `a <= trough and peak <= b`. `all_episodes` includes the still-open ones,
  so a call inside a live drawdown is never a false alarm. A run that starts
  after a trough (a late call in the recovery) is one.
- **Swing agreement:** the index's credit rule against `swings["truth"]`,
  pooled (`"all"`) and per `length_group`. G0's NEUTRAL (NORMAL) gets half
  credit, like every NEUTRAL.
- **Summaries** use the shared summary rule. `pooled_lag` takes every
  episode, bears and corrections together, misses at full length.
  `lag_by_kind` uses the same values split by kind. `bottom_risk_by_kind`
  and `exit_lag_by_kind` cover hits only, and each exit summary also carries
  `"never"` (hits with no exit).
- **Gate:** only G1, G3 and G4 are gated. The challenger passes when
  (a) both medians exist and `median <= G0's median - LAG_MARGIN`,
  (b) `len(false_alarms) <= FA_RATIO * len(G0's)` (G0 at 0 allows 0), and
  (c) `misses <= G0's misses`. A different `n_episodes` from the baseline
  raises `ValueError`: the gate never compares two episode sets.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_general_metrics.py`

```python
import json

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_metrics as gm
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.general_truth import TruthEpisode

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
CLOSES = [90, 92, 94, 96, 98, 100, 97, 94, 91, 88, 85, 82, 79, 76, 73, 70,
          74, 78, 82, 86, 90, 94, 98, 99, 100, 101, 101, 101, 101, 101]
IDX = pd.bdate_range("2020-01-01", periods=len(CLOSES))
CLOSE = pd.Series(CLOSES, index=IDX, dtype="float64")
DAY = list(IDX.date)
BEAR = TruthEpisode("bear", DAY[5], DAY[15], DAY[25], 100.0, 70.0, 0.30, 10)
COR = TruthEpisode("correction", DAY[24], DAY[28], DAY[29], 100.0, 89.0, 0.11, 4)


def series(default=N, *spans):
    values = [default] * len(IDX)
    for lo, hi, label in spans:
        values[lo:hi + 1] = [label] * (hi + 1 - lo)
    return pd.Series(values, index=IDX, dtype=object)


def one(states_, *, has_up=False, episode=BEAR):
    [hit] = gm.score_episodes(states_, [episode], CLOSE, has_up=has_up)
    return hit


def test_constants_are_the_spec():
    assert gm.LAG_MARGIN == 5
    assert gm.FA_RATIO == 1.5
    assert gm.KINDS == ("bear", "correction")


def test_a_hit_measures_entry_lag_bottom_risk_at_close_s_and_exit_lag():
    hit = one(series(N, (9, 18, D)))
    assert (hit.hit, hit.entry_lag, hit.exit_lag) == (True, 4, 4)
    assert hit.bottom_risk == pytest.approx((100 - 91) / 30)   # close s = position 8


def test_a_three_state_detector_exits_on_its_first_up():
    s = series(N, (9, 18, D), (22, 29, U))
    assert one(s, has_up=True).exit_lag == 7
    assert one(s, has_up=False).exit_lag == 4


def test_no_exit_reads_none():
    assert one(series(N, (9, 29, D))).exit_lag is None


def test_a_down_label_standing_at_the_peak_is_lag_zero_and_not_a_false_alarm():
    s = series(N, (3, 12, D))
    hit = one(s)
    assert (hit.hit, hit.entry_lag, hit.bottom_risk) == (True, 0, 0.0)
    assert gm.false_alarms(s, [BEAR]) == []


def test_a_miss_counts_the_full_peak_to_trough_length():
    hit = one(series(N, (16, 18, D)))
    assert (hit.hit, hit.entry_lag, hit.bottom_risk, hit.exit_lag) == (False, 10, None, None)


def test_unknown_is_never_a_down_call():
    assert one(series(X)).hit is False


def test_states_on_a_shorter_index_read_unknown_outside_it():
    s = series(N, (9, 18, D))
    assert one(s.iloc[8:]).entry_lag == 4
    assert one(s.iloc[10:]).entry_lag == 5


def test_false_alarms_are_down_runs_that_touch_no_drawdown():
    s = series(N, (1, 2, D), (7, 8, D), (16, 18, D), (26, 28, D), (29, 29, X))
    assert gm.false_alarms(s, [BEAR]) == [(DAY[1], DAY[2]), (DAY[16], DAY[18]), (DAY[26], DAY[28])]


def test_a_run_inside_a_still_open_episode_is_not_a_false_alarm():
    open_ = TruthEpisode("correction", DAY[25], DAY[28], None, 101.0, 90.0, 0.11, 3)
    s = series(N, (1, 2, D), (26, 28, D))
    assert gm.false_alarms(s, [BEAR, open_]) == [(DAY[1], DAY[2])]


def test_a_run_reaching_the_last_session_is_closed_there():
    assert gm.false_alarms(series(N, (27, 29, D)), []) == [(DAY[27], DAY[29])]


def test_swing_agreement_credits_neutral_half_and_excludes_unknown():
    idx = IDX[:4]
    swings = pd.DataFrame({"truth": [U, U, D, D], "swing_len": [3, 3, 70, 70],
                           "length_group": ["<20", "<20", ">60", ">60"]}, index=idx)
    labels = pd.Series([U, N, D, X], index=idx, dtype=object)
    out = gm.swing_agreement(labels, swings)
    assert set(out) == {"all", "<20", "20-60", ">60"}
    assert out["all"] == {"share": pytest.approx(2.5 / 3), "n": 3, "unknown": 1}
    assert out["<20"] == {"share": 0.75, "n": 2, "unknown": 0}
    assert out["20-60"] == {"share": None, "n": 0, "unknown": 0}
    assert out[">60"] == {"share": 1.0, "n": 1, "unknown": 1}


def _swings():
    truth = [U] * 5 + [D] * 10 + [U] * 15
    return pd.DataFrame({"truth": truth, "swing_len": [5] * 30, "length_group": ["<20"] * 30},
                        index=IDX)


def test_score_general_pools_misses_at_full_length_and_round_trips_through_json():
    s = series(N, (9, 18, D))
    score = gm.score_general("G1", s, [BEAR, COR], CLOSE, _swings(), has_up=True,
                             all_episodes=[BEAR, COR])
    assert score.n_episodes == 2 and score.misses == 1
    assert score.pooled_lag == {"median": 4.0, "q1": 4.0, "q3": 4.0, "n": 2}
    assert score.misses_by_kind == {"bear": 0, "correction": 1}
    assert score.lag_by_kind["correction"]["median"] == 4.0
    assert score.bottom_risk_by_kind["correction"] == {"median": None, "q1": None, "q3": None, "n": 0}
    assert score.exit_lag_by_kind["bear"]["never"] == 1      # has_up and no UP after the trough
    assert score.false_alarms == []
    assert score.swing["all"]["n"] == 30
    assert score.unknown_sessions == 0
    assert [e["hit"] for e in score.episodes] == [True, False]
    assert gm.GeneralScore.from_dict(json.loads(json.dumps(score.to_dict()))) == score


def _score(det, lag, fa, misses, n=8):
    return gm.GeneralScore(detector=det, has_up=True, n_episodes=n,
                           pooled_lag={"median": lag, "q1": None, "q3": None, "n": n},
                           misses=misses, false_alarms=[["2020-01-01", "2020-01-02"]] * fa)


G0 = _score("G0", 40.0, 4, 2)


@pytest.mark.parametrize("lag, fa, misses, failed", [
    (35.0, 6, 2, []),                                  # every bound met exactly
    (35.5, 6, 2, ["lag"]),
    (35.0, 7, 2, ["false alarms"]),
    (35.0, 6, 3, ["misses"]),
    (None, 6, 2, ["lag"]),
    (36.0, 7, 3, ["lag", "false alarms", "misses"]),
])
def test_stage1_general_gate(lag, fa, misses, failed):
    ok, reasons = gm.stage1_general_gate(_score("G1", lag, fa, misses), G0)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


def test_a_baseline_without_false_alarms_allows_none():
    base = _score("G0", 40.0, 0, 2)
    assert gm.stage1_general_gate(_score("G3", 30.0, 0, 2), base) == (True, [])
    assert gm.stage1_general_gate(_score("G3", 30.0, 1, 2), base)[0] is False


@pytest.mark.parametrize("det", ["G0", "G2"])
def test_the_baseline_and_the_reference_are_never_gated(det):
    ok, reasons = gm.stage1_general_gate(_score(det, 1.0, 0, 0), G0)
    assert ok is False and reasons[0].startswith("not gated:")


def test_different_episode_sets_refuse():
    with pytest.raises(ValueError):
        gm.stage1_general_gate(_score("G4", 30.0, 0, 0, n=7), G0)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_metrics.py`
Expected: FAIL with `ImportError: cannot import name 'general_metrics'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/general_metrics.py`**

```python
"""v270 Stage 1, general side: episode lags, false alarms, swing agreement, gate.

Pure functions over a confirmed state series (index = session D, value reads
bars <= s) and the hindsight truth. Imports the truth types; no detector."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Callable, Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit.general_truth import TruthEpisode
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UNKNOWN, UP
from swingbot.core.backtesting.trend_audit.zigzag import LENGTH_GROUPS

LAG_MARGIN = 5
FA_RATIO = 1.5
KINDS = ("bear", "correction")
_GATED = ("G1", "G3", "G4")


@dataclass(frozen=True)
class EpisodeHit:
    episode: TruthEpisode
    hit: bool
    entry_lag: int
    bottom_risk: float | None
    exit_lag: int | None

    def to_dict(self) -> dict:
        return {**self.episode.to_dict(), "hit": self.hit, "entry_lag": self.entry_lag,
                "bottom_risk": self.bottom_risk, "exit_lag": self.exit_lag}


def _summary(values) -> dict:
    vals = [float(v) for v in values]
    if not vals:
        return {"median": None, "q1": None, "q3": None, "n": 0}
    q1, med, q3 = np.percentile(vals, [25, 50, 75])
    return {"median": float(med), "q1": float(q1), "q3": float(q3), "n": len(vals)}


def _aligned(states: pd.Series, index) -> np.ndarray:
    return states.reindex(index, fill_value=UNKNOWN).to_numpy(dtype=object)


def _first(labels: np.ndarray, start: int, stop: int, wanted: tuple) -> int | None:
    for i in range(start, stop):
        if labels[i] in wanted:
            return i
    return None


def _one(labels, values, index, ep: TruthEpisode, has_up: bool) -> EpisodeHit:
    p = index.get_loc(pd.Timestamp(ep.peak))
    t = index.get_loc(pd.Timestamp(ep.trough))
    i = _first(labels, p, t + 1, (DOWN,))
    if i is None:
        return EpisodeHit(ep, False, ep.sessions, None, None)
    risk = 0.0 if i == p else (ep.peak_close - values[i - 1]) / (ep.peak_close - ep.trough_close)
    j = _first(labels, t, len(labels), (UP,) if has_up else (NEUTRAL, UP))
    return EpisodeHit(ep, True, i - p, float(risk), None if j is None else j - t)


def score_episodes(states: pd.Series, episodes: Sequence[TruthEpisode], closes: pd.Series,
                   *, has_up: bool) -> list[EpisodeHit]:
    index = pd.DatetimeIndex(closes.index)
    labels = _aligned(states, index)
    values = closes.to_numpy(dtype="float64")
    return [_one(labels, values, index, ep, has_up) for ep in episodes]


def _down_runs(states: pd.Series) -> list[tuple[date, date]]:
    days = list(pd.DatetimeIndex(states.index).date)
    runs, start = [], None
    for k, label in enumerate(states.to_numpy(dtype=object)):
        if label == DOWN and start is None:
            start = k
        elif label != DOWN and start is not None:
            runs.append((days[start], days[k - 1]))
            start = None
    if start is not None:
        runs.append((days[start], days[-1]))
    return runs


def false_alarms(states: pd.Series, episodes: Sequence[TruthEpisode]) -> list[tuple[date, date]]:
    spans = [(e.peak, e.trough) for e in episodes]
    return [(a, b) for a, b in _down_runs(states)
            if not any(a <= trough and peak <= b for peak, trough in spans)]


def _credit(label: str, truth: str) -> float:
    if label == truth:
        return 1.0
    return 0.5 if label == NEUTRAL else 0.0


def _agreement(labels: np.ndarray, truths: np.ndarray) -> dict:
    known = [(lab, tru) for lab, tru in zip(labels, truths) if lab != UNKNOWN]
    n = len(known)
    share = sum(_credit(lab, tru) for lab, tru in known) / n if n else None
    return {"share": share, "n": n, "unknown": len(labels) - n}


def swing_agreement(states: pd.Series, swings: pd.DataFrame) -> dict[str, dict]:
    labels = _aligned(states, swings.index)
    truths = swings["truth"].to_numpy(dtype=object)
    groups = swings["length_group"].to_numpy(dtype=object)
    out = {"all": _agreement(labels, truths)}
    for group in LENGTH_GROUPS:
        mask = groups == group
        out[group] = _agreement(labels[mask], truths[mask])
    return out


@dataclass
class GeneralScore:
    detector: str
    has_up: bool
    n_episodes: int
    pooled_lag: dict
    misses: int
    false_alarms: list                     # [[first iso, last iso], ...]
    lag_by_kind: dict = field(default_factory=dict)
    bottom_risk_by_kind: dict = field(default_factory=dict)
    exit_lag_by_kind: dict = field(default_factory=dict)
    misses_by_kind: dict = field(default_factory=dict)
    swing: dict = field(default_factory=dict)
    unknown_sessions: int = 0
    episodes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "GeneralScore":
        return cls(**data)


def _by_kind(hits: Sequence[EpisodeHit], value: Callable[[EpisodeHit], float | None]) -> dict:
    return {kind: _summary(value(h) for h in hits
                           if h.episode.kind == kind and value(h) is not None) for kind in KINDS}


def _exits(found: Sequence[EpisodeHit]) -> dict:
    out = _by_kind(found, lambda h: h.exit_lag)
    for kind in KINDS:
        out[kind]["never"] = sum(1 for h in found if h.episode.kind == kind and h.exit_lag is None)
    return out


def score_general(detector: str, states: pd.Series, episodes: Sequence[TruthEpisode],
                  closes: pd.Series, swings: pd.DataFrame, *, has_up: bool,
                  all_episodes: Sequence[TruthEpisode]) -> GeneralScore:
    hits = score_episodes(states, episodes, closes, has_up=has_up)
    found = [h for h in hits if h.hit]
    return GeneralScore(
        detector=detector, has_up=has_up, n_episodes=len(hits),
        pooled_lag=_summary(h.entry_lag for h in hits),
        misses=len(hits) - len(found),
        false_alarms=[[a.isoformat(), b.isoformat()] for a, b in false_alarms(states, all_episodes)],
        lag_by_kind=_by_kind(hits, lambda h: h.entry_lag),
        bottom_risk_by_kind=_by_kind(found, lambda h: h.bottom_risk),
        exit_lag_by_kind=_exits(found),
        misses_by_kind={k: sum(1 for h in hits if not h.hit and h.episode.kind == k) for k in KINDS},
        swing=swing_agreement(states, swings),
        unknown_sessions=int((states == UNKNOWN).sum()),
        episodes=[h.to_dict() for h in hits])


def stage1_general_gate(challenger: GeneralScore, baseline: GeneralScore) -> tuple[bool, list[str]]:
    if challenger.detector not in _GATED:
        return False, [f"not gated: {challenger.detector} is a baseline or reference"]
    if challenger.n_episodes != baseline.n_episodes:
        raise ValueError(f"{challenger.detector} scored {challenger.n_episodes} episodes, "
                         f"{baseline.detector} {baseline.n_episodes}")
    reasons = []
    lag, base = challenger.pooled_lag["median"], baseline.pooled_lag["median"]
    if lag is None or base is None or lag > base - LAG_MARGIN:
        reasons.append(f"lag: median {lag} is not {LAG_MARGIN} sessions below "
                       f"{baseline.detector}'s {base}")
    fa, base_fa = len(challenger.false_alarms), len(baseline.false_alarms)
    if fa > FA_RATIO * base_fa:
        reasons.append(f"false alarms: {fa} > {FA_RATIO} x {base_fa}")
    if challenger.misses > baseline.misses:
        reasons.append(f"misses: {challenger.misses} > {baseline.misses}")
    return not reasons, reasons
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_metrics.py`
Expected: PASS, 0 failed.

Then: `python scripts/dev/complexity_gate.py` reports no function in
`general_metrics.py` at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/general_metrics.py tests/trend_audit/test_general_metrics.py
git commit -m "feat(v270): general Stage 1 metrics and gate"
```

### Task V270-11: Intraday Stage 1 metrics and gate

**Model:** opus — turn-lag and whipsaw definitions decide the intraday gate, and missing bars or empty volatility groups must neither crash nor shift a figure

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/intraday_metrics.py`
- Create: `tests/trend_audit/test_intraday_metrics.py`

**Interfaces:**
- Consumes: the `intraday_truth.truth_frame` shape (index = bar start; columns `truth`, `leg_id` (unique across the frame, increasing in time), `leg_len`, `turn` (bool), `session` (date), `bar_no`) and the `session_table` shape (index = session date; `range_pct`, `vol_group`, `coarse`, `open_to_close`, `legs`), plus `intraday_truth.VOL_GROUPS = ("low", "mid", "high")` (V270-5); `states.UP/DOWN/NEUTRAL/UNKNOWN` (V270-1).
- Produces (Part 4's intraday `stage1` subcommand calls them):
  - `LAG_MARGIN_BARS = 1`, `WHIPSAW_RATIO = 1.5`,
    `FIRST_HOUR_STARTS = (time(9, 30), time(10, 15))` (bar starts of the bars closing 09:45–10:30), `NOON = time(12, 0)`.
  - `agreement(states: pd.Series, truth: pd.DataFrame, *, mask: pd.Series | None = None) -> dict` (`{"share", "n", "unknown", "unknown_share"}`).
  - `@dataclass(frozen=True) TurnLag(at: pd.Timestamp, direction: str, lag: int, hit: bool)`; `turn_lags(states, truth) -> list[TurnLag]`.
  - `flips(states, truth) -> int`; `whipsaw(states, truth) -> float | None`.
  - `first_hour(states, truth) -> dict` (the `agreement` dict over the first-hour bars).
  - `session_direction(states, table: pd.DataFrame, *, column: str = "open_to_close") -> dict` (`{"share", "n", "unknown", "missing"}`).
  - `@dataclass IntradayScore` (fields below) with `to_dict()` / `@classmethod from_dict()`; a JSON round trip gives an equal object.
  - `score_intraday(detector: str, states, truth, table) -> IntradayScore`.
  - `stage1_intraday_gate(challenger: IntradayScore, baseline: IntradayScore) -> tuple[bool, list[str]]` (reasons start with `lag:`, `whipsaw:` or `not gated:`).

**Rules (spec § Part 2 Metrics, § Stage 1 gate; index § Handoff):**

- `states` is reindexed onto `truth.index` with UNKNOWN where it has no
  value. The state at bar `t` already reads only bars closed before `t`.
- **Agreement:** the shared credit rule over RTH bars (optionally only where
  `mask` is True, a bool Series on `truth.index`, missing = False).
  `unknown_share = unknown / (n + unknown)`, None with no bars.
- **Turn lag:** for every bar with `turn` True (direction = its `truth`),
  the leg is that bar plus the following bars with the same `leg_id`. The
  first bar `j` of the leg whose state equals the direction is a hit with
  `lag = j - i` (0 when the detector already reads it). No such bar is a
  miss with `lag` = the number of bars in the leg (Handoff: the full leg
  length). The lag is counted in bar positions, so a missing bar shortens
  the leg and never shifts a state.
- **Flips:** consecutive bars of the same session whose states differ, both
  known (not UNKNOWN). A session boundary is never a flip. **Whipsaw** =
  flips ÷ distinct `leg_id`s in `truth` (pooled sums, which is per-session
  flips ÷ per-session swings). None when there are no legs.
- **First hour:** `agreement` on bars whose start time lies in
  `FIRST_HOUR_STARTS` inclusive (09:30, 09:45, 10:00, 10:15). Its
  `unknown_share` is the figure reported beside D3.
- **Session direction:** the state of the bar starting at `NOON` (it reads the
  bars closed by 12:00) against `table[column]`, credit rule, UNKNOWN
  excluded. A session in `table` with no noon bar is counted in `missing`.
  `score_intraday` reports it for `open_to_close` (spec) and `coarse` (prior
  close → close, the spec's coarse check).
- **Volatility groups** (descriptive): `by_vol[group]` holds `agreement`,
  `lag` and `whipsaw` on the truth rows of the sessions whose `vol_group` is
  that group. An empty group gives `n == 0` and None figures.
- **Gate:** only D1, D2 and D3 are gated. The challenger passes when
  (a) both medians exist and `median <= D0's median - LAG_MARGIN_BARS`, and
  (b) both whipsaws exist and `whipsaw <= WHIPSAW_RATIO * D0's`. A different
  turn count `n` raises `ValueError`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_intraday_metrics.py`

```python
import json
from datetime import date, time

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_metrics as im
from swingbot.core.backtesting.trend_audit import states

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
A, B, C = date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)


def _idx(day):
    return pd.date_range(f"{day.isoformat()} 09:30", periods=12, freq="15min")


IDX = _idx(A).append(_idx(B))
TRUTH = pd.DataFrame({
    # Session A: UP leg (bars 0-3), DOWN turn at bar 4 (bars 4-8), UP turn at bar 9 (9-11).
    # Session B: one UP leg.
    "truth": [U] * 4 + [D] * 5 + [U] * 3 + [U] * 12,
    "leg_id": [0] * 4 + [1] * 5 + [2] * 3 + [3] * 12,
    "leg_len": [5] * 4 + [5] * 5 + [3] * 3 + [13] * 12,
    "turn": [False] * 4 + [True] + [False] * 4 + [True] + [False] * 14,
    "session": [A] * 12 + [B] * 12,
    "bar_no": list(range(12)) * 2,
}, index=IDX)
TABLE = pd.DataFrame({"range_pct": [0.01, 0.02], "vol_group": ["low", "high"],
                      "coarse": [U, U], "open_to_close": [D, U], "legs": [3, 1]},
                     index=pd.Index([A, B], dtype=object))


def st(*session_a, session_b=(U,) * 12):
    return pd.Series([*session_a, *session_b], index=IDX, dtype=object)


STATES = st(N, N, N, N, N, N, D, D, D, D, D, D)


def test_constants_are_the_spec():
    assert im.LAG_MARGIN_BARS == 1
    assert im.WHIPSAW_RATIO == 1.5
    assert im.FIRST_HOUR_STARTS == (time(9, 30), time(10, 15))
    assert im.NOON == time(12, 0)


def test_agreement_credits_neutral_half():
    assert im.agreement(STATES, TRUTH) == {"share": 0.75, "n": 24, "unknown": 0,
                                           "unknown_share": 0.0}


def test_agreement_excludes_unknown_and_reports_its_share():
    out = im.agreement(st(X, X, N, N, N, N, D, D, D, D, D, D), TRUTH)
    assert out == {"share": pytest.approx(17 / 22), "n": 22, "unknown": 2,
                   "unknown_share": pytest.approx(2 / 24)}


def test_agreement_under_a_mask_and_on_states_missing_bars():
    mask = pd.Series(TRUTH["session"] == B, index=IDX)
    assert im.agreement(STATES, TRUTH, mask=mask)["share"] == 1.0
    out = im.agreement(STATES.iloc[12:], TRUTH)
    assert (out["n"], out["unknown"]) == (12, 12)


def test_turn_lags_hit_and_a_miss_at_full_leg_length():
    assert im.turn_lags(STATES, TRUTH) == [im.TurnLag(IDX[4], D, 2, True),
                                           im.TurnLag(IDX[9], U, 3, False)]


def test_a_detector_already_reading_the_turn_direction_has_lag_zero():
    lags = im.turn_lags(st(N, N, N, N, D, D, D, D, D, U, U, U), TRUTH)
    assert [(t.lag, t.hit) for t in lags] == [(0, True), (0, True)]


def test_a_missing_bar_inside_a_leg_shortens_it_and_shifts_nothing():
    keep = [i for i in range(24) if i != 5]
    lags = im.turn_lags(STATES.iloc[keep], TRUTH.iloc[keep])
    assert [(t.lag, t.hit) for t in lags] == [(1, True), (3, False)]


def test_flips_stay_inside_a_session_and_skip_unknown():
    assert im.flips(STATES, TRUTH) == 1                        # N -> D in A; A->B is no flip
    assert im.flips(st(X, N, N, N, N, N, D, D, D, D, D, D), TRUTH) == 1
    assert im.whipsaw(STATES, TRUTH) == pytest.approx(1 / 4)    # four legs


def test_whipsaw_without_legs_is_none():
    assert im.whipsaw(STATES.iloc[:0], TRUTH.iloc[:0]) is None


def test_first_hour_scores_bars_closing_0945_to_1030_and_reports_unknown():
    assert im.first_hour(STATES, TRUTH)["share"] == 0.75                 # (4 x 0.5 + 4) / 8
    out = im.first_hour(st(X, X, N, N, N, N, D, D, D, D, D, D, session_b=(X, X) + (U,) * 10), TRUTH)
    assert (out["n"], out["unknown"], out["unknown_share"]) == (4, 4, 0.5)


def test_session_direction_reads_the_noon_bar():
    assert im.session_direction(STATES, TABLE) == {"share": 1.0, "n": 2, "unknown": 0, "missing": 0}
    assert im.session_direction(STATES, TABLE, column="coarse")["share"] == 0.5


def test_a_session_without_a_noon_bar_is_missing():
    table = pd.concat([TABLE, pd.DataFrame({"range_pct": [0.03], "vol_group": ["mid"],
                                            "coarse": [D], "open_to_close": [D], "legs": [2]},
                                           index=pd.Index([C], dtype=object))])
    out = im.session_direction(STATES.drop(IDX[22]), table)
    assert out == {"share": 1.0, "n": 1, "unknown": 0, "missing": 2}


def test_score_intraday_splits_by_volatility_and_round_trips_through_json():
    score = im.score_intraday("D1", STATES, TRUTH, TABLE)
    assert score.turn_lag == {"median": 2.5, "q1": 2.25, "q3": 2.75, "n": 2, "misses": 1}
    assert (score.flips, score.legs, score.whipsaw) == (1, 4, 0.25)
    assert score.coarse_direction["share"] == 0.5
    assert score.by_vol["low"]["lag"]["n"] == 2
    assert score.by_vol["high"]["whipsaw"] == 0.0
    assert score.by_vol["mid"]["agreement"]["n"] == 0
    assert score.by_vol["mid"]["whipsaw"] is None
    assert score.unknown_bars == 0
    assert im.IntradayScore.from_dict(json.loads(json.dumps(score.to_dict()))) == score


def _score(det, lag, whip, n=40):
    return im.IntradayScore(detector=det, whipsaw=whip,
                            turn_lag={"median": lag, "q1": None, "q3": None, "n": n, "misses": 0})


D0 = _score("D0", 3.0, 0.5)


@pytest.mark.parametrize("lag, whip, failed", [
    (2.0, 0.75, []),                              # both bounds met exactly
    (2.5, 0.75, ["lag"]),
    (2.0, 0.76, ["whipsaw"]),
    (None, 0.75, ["lag"]),
    (2.0, None, ["whipsaw"]),
    (3.0, 1.0, ["lag", "whipsaw"]),
])
def test_stage1_intraday_gate(lag, whip, failed):
    ok, reasons = im.stage1_intraday_gate(_score("D2", lag, whip), D0)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


def test_d0_is_never_gated_and_turn_counts_must_match():
    ok, reasons = im.stage1_intraday_gate(_score("D0", 1.0, 0.1), D0)
    assert ok is False and reasons[0].startswith("not gated:")
    with pytest.raises(ValueError):
        im.stage1_intraday_gate(_score("D3", 1.0, 0.1, n=39), D0)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_metrics.py`
Expected: FAIL with `ImportError: cannot import name 'intraday_metrics'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/intraday_metrics.py`**

```python
"""v270 Stage 1, intraday side: agreement, turn lag, whipsaw, first hour,
session direction, volatility groups and the gate. Pure functions over a
confirmed state series (index = bar start t, value reads bars closed before t)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import time

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit.intraday_truth import VOL_GROUPS
from swingbot.core.backtesting.trend_audit.states import NEUTRAL, UNKNOWN

LAG_MARGIN_BARS = 1
WHIPSAW_RATIO = 1.5
FIRST_HOUR_STARTS = (time(9, 30), time(10, 15))
NOON = time(12, 0)
_GATED = ("D1", "D2", "D3")


def _summary(values) -> dict:
    vals = [float(v) for v in values]
    if not vals:
        return {"median": None, "q1": None, "q3": None, "n": 0}
    q1, med, q3 = np.percentile(vals, [25, 50, 75])
    return {"median": float(med), "q1": float(q1), "q3": float(q3), "n": len(vals)}


def _labels(states: pd.Series, index) -> np.ndarray:
    return states.reindex(index, fill_value=UNKNOWN).to_numpy(dtype=object)


def _credits(labels: np.ndarray, truths: np.ndarray) -> np.ndarray:
    return np.where(labels == truths, 1.0, np.where(labels == NEUTRAL, 0.5, 0.0))


def _scored(labels: np.ndarray, truths: np.ndarray) -> dict:
    known = labels != UNKNOWN
    n, total = int(known.sum()), len(labels)
    credit = _credits(labels[known], truths[known])
    return {"share": float(credit.mean()) if n else None, "n": n, "unknown": total - n,
            "unknown_share": (total - n) / total if total else None}


def agreement(states: pd.Series, truth: pd.DataFrame, *, mask: pd.Series | None = None) -> dict:
    labels = _labels(states, truth.index)
    truths = truth["truth"].to_numpy(dtype=object)
    if mask is not None:
        keep = mask.reindex(truth.index, fill_value=False).to_numpy(dtype=bool)
        labels, truths = labels[keep], truths[keep]
    return _scored(labels, truths)


@dataclass(frozen=True)
class TurnLag:
    at: pd.Timestamp
    direction: str
    lag: int
    hit: bool


def _lag(labels: np.ndarray, i: int, stop: int, at: pd.Timestamp, direction: str) -> TurnLag:
    for j in range(i, stop):
        if labels[j] == direction:
            return TurnLag(at, direction, j - i, True)
    return TurnLag(at, direction, stop - i, False)


def turn_lags(states: pd.Series, truth: pd.DataFrame) -> list[TurnLag]:
    labels = _labels(states, truth.index)
    legs = truth["leg_id"].to_numpy()
    directions = truth["truth"].to_numpy(dtype=object)
    out = []
    for i in map(int, np.flatnonzero(truth["turn"].to_numpy(dtype=bool))):
        stop = i + 1
        while stop < len(legs) and legs[stop] == legs[i]:
            stop += 1
        out.append(_lag(labels, i, stop, truth.index[i], directions[i]))
    return out


def flips(states: pd.Series, truth: pd.DataFrame) -> int:
    labels = _labels(states, truth.index)
    sessions = truth["session"].to_numpy(dtype=object)
    before, after = labels[:-1], labels[1:]
    changed = (sessions[:-1] == sessions[1:]) & (before != after)
    known = (before != UNKNOWN) & (after != UNKNOWN)
    return int((changed & known).sum())


def whipsaw(states: pd.Series, truth: pd.DataFrame) -> float | None:
    legs = int(truth["leg_id"].nunique())
    return flips(states, truth) / legs if legs else None


def first_hour(states: pd.Series, truth: pd.DataFrame) -> dict:
    lo, hi = FIRST_HOUR_STARTS
    mask = pd.Series([lo <= t <= hi for t in pd.DatetimeIndex(truth.index).time], index=truth.index)
    return agreement(states, truth, mask=mask)


def session_direction(states: pd.Series, table: pd.DataFrame, *, column: str = "open_to_close") -> dict:
    index = pd.DatetimeIndex(states.index)
    noon = states[index.time == NOON]
    by_day = pd.Series(noon.to_numpy(dtype=object), index=pd.Index(index[index.time == NOON].date, dtype=object))
    present = by_day.reindex(table.index).dropna()
    out = _scored(present.to_numpy(dtype=object), table.loc[present.index, column].to_numpy(dtype=object))
    return {"share": out["share"], "n": out["n"], "unknown": out["unknown"],
            "missing": len(table) - len(present)}


@dataclass
class IntradayScore:
    detector: str
    turn_lag: dict                        # summary + "misses"
    whipsaw: float | None
    agreement: dict = field(default_factory=dict)
    flips: int = 0
    legs: int = 0
    first_hour: dict = field(default_factory=dict)
    session_direction: dict = field(default_factory=dict)
    coarse_direction: dict = field(default_factory=dict)
    by_vol: dict = field(default_factory=dict)
    unknown_bars: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "IntradayScore":
        return cls(**data)


def _lag_summary(lags: list[TurnLag]) -> dict:
    return {**_summary(t.lag for t in lags), "misses": sum(1 for t in lags if not t.hit)}


def _by_vol(states: pd.Series, truth: pd.DataFrame, table: pd.DataFrame) -> dict:
    out = {}
    for group in VOL_GROUPS:
        days = list(table.index[table["vol_group"] == group])
        part = truth[truth["session"].isin(days)]
        out[group] = {"agreement": agreement(states, part),
                      "lag": _lag_summary(turn_lags(states, part)),
                      "whipsaw": whipsaw(states, part)}
    return out


def score_intraday(detector: str, states: pd.Series, truth: pd.DataFrame,
                   table: pd.DataFrame) -> IntradayScore:
    return IntradayScore(
        detector=detector, turn_lag=_lag_summary(turn_lags(states, truth)),
        whipsaw=whipsaw(states, truth), agreement=agreement(states, truth),
        flips=flips(states, truth), legs=int(truth["leg_id"].nunique()),
        first_hour=first_hour(states, truth),
        session_direction=session_direction(states, table),
        coarse_direction=session_direction(states, table, column="coarse"),
        by_vol=_by_vol(states, truth, table),
        unknown_bars=int((_labels(states, truth.index) == UNKNOWN).sum()))


def stage1_intraday_gate(challenger: IntradayScore, baseline: IntradayScore) -> tuple[bool, list[str]]:
    if challenger.detector not in _GATED:
        return False, [f"not gated: {challenger.detector} is the baseline"]
    if challenger.turn_lag["n"] != baseline.turn_lag["n"]:
        raise ValueError(f"{challenger.detector} scored {challenger.turn_lag['n']} turns, "
                         f"{baseline.detector} {baseline.turn_lag['n']}")
    reasons = []
    lag, base = challenger.turn_lag["median"], baseline.turn_lag["median"]
    if lag is None or base is None or lag > base - LAG_MARGIN_BARS:
        reasons.append(f"lag: median {lag} is not {LAG_MARGIN_BARS} bar below {baseline.detector}'s {base}")
    whip, base_whip = challenger.whipsaw, baseline.whipsaw
    if whip is None or base_whip is None or whip > WHIPSAW_RATIO * base_whip:
        reasons.append(f"whipsaw: {whip} > {WHIPSAW_RATIO} x {base_whip}")
    return not reasons, reasons
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_metrics.py`
Expected: PASS, 0 failed.

Then: `python scripts/dev/complexity_gate.py` reports no function in
`intraday_metrics.py` at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/intraday_metrics.py tests/trend_audit/test_intraday_metrics.py
git commit -m "feat(v270): intraday Stage 1 metrics and gate"
```

# Phase 5: Stage 2 and Stage 3 scoring

### Task V270-12: Stage 2 forecast: forward returns, block bootstrap, spread gate

**Model:** opus — anchor-at-`s` forward returns, gap-safe intraday windows and a seeded block bootstrap that drops one-sided draws are easy to get subtly wrong

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/forecast.py`
- Create: `tests/trend_audit/test_forecast.py`

**Interfaces:**
- Consumes: `ta.RESAMPLES = 10_000`, `ta.SEED = 42`, `states.UP/DOWN/NEUTRAL/UNKNOWN` (V270-1). It reads the `sessions.session_bars` frame shape (OHLCV + `session`, naive New York bar-start index) but imports nothing from V270-2.
- Produces (Part 4's `stage2` subcommands call them):
  - `GENERAL_HORIZON = 20`, `INTRADAY_HORIZON = 4`, `BLOCK_GENERAL = 20`, `MAX_ABSTAIN = 0.50`, `CI = (2.5, 97.5)`.
  - `general_forward(closes: pd.Series, horizon: int = GENERAL_HORIZON) -> pd.Series` (percent, index = `closes.index`, NaN where undefined).
  - `intraday_forward(bars: pd.DataFrame, horizon: int = INTRADAY_HORIZON) -> pd.Series` (percent, index = `bars.index`).
  - `general_blocks(index: pd.DatetimeIndex, size: int = BLOCK_GENERAL) -> pd.Series`; `intraday_blocks(bars: pd.DataFrame) -> pd.Series`.
  - `spread(states, fwd, *, up: str, down: str) -> float | None`.
  - `block_bootstrap(states, fwd, blocks, *, up, down, n_resamples=RESAMPLES, seed=SEED) -> np.ndarray` (kept draws only).
  - `one_sided_p(draws: np.ndarray, *, null_at_or_above: bool) -> float | None`.
  - `@dataclass ForecastResult` (fields in the code below) with `to_dict()`.
  - `forecast(detector, states, baseline_states, fwd, blocks, *, has_up: bool, baseline_has_up: bool = False) -> ForecastResult`.
  - `stage2_gate(result: ForecastResult) -> tuple[bool, list[str]]` (reasons start with `spread:`, `interval:`, `baseline:`, `abstain:` or `not gated:`).

**Rules (spec § Stage 2, § Scoring calls; index § Global Constraints):**

- **General forward return** for session `D` at position `p`: anchor at close
  `s = p - 1` (v244 `forward_returns(..., lag=1)`), so
  `100 * (close[s + h] / close[s] - 1)`. NaN at `p = 0` and wherever
  `s + h` runs past the series. The scripts cut `closes` at END, so a window
  past 2023-12-31 is NaN and dropped, never read.
- **Intraday forward return** for bar `t` at position `i`: the state at `t`
  reads bars closed before `t`, so the anchor is bar `i - 1`'s close and the
  end is bar `i + h - 1`'s close (4 bar returns, one hour). The value is
  defined only when both bars are in `t`'s session **and** the end bar starts
  exactly `h × 15 min` after the anchor bar, so a missing bar or the session
  close leaves NaN. A session's first bar is always NaN.
- **Blocks:** general = position in the given index `// size` (20 sessions);
  intraday = the bar's session (1 session).
- **Labels compared** (scoring call): a three-state detector is `up=UP`,
  `down=DOWN`. G0 (`has_up=False`) is `up=NEUTRAL` (not-down), `down=DOWN`.
  Rows with another state, or a non-finite forward return, are dropped.
  `abstain_share` = dropped-state rows ÷ rows with a finite forward return:
  NEUTRAL + UNKNOWN for a three-state detector, UNKNOWN for G0.
- **Spread** = mean(up) − mean(down); None when either side is empty.
- **Block bootstrap:** rows grouped by block; per resample draw as many
  blocks as there are, with replacement, from
  `np.random.default_rng(seed).integers`, in chunks of `_CHUNK = 1_000` rows
  per call (memory). A draw with no up or no down row is **dropped, never
  zero-filled**. The kept count is `ForecastResult.draws` (Review Focus 4).
- **p (one-sided):** `(1 + #null) / (len(draws) + 1)`. Stage 2 uses
  `null_at_or_above=False` (null = draws ≤ 0). None when no draw was kept.
- **Same sessions** (scoring call): `n_same` rows where the challenger is in
  its `(up, down)`, the baseline is in its own pair, and the forward return is
  finite. `spread_same` and `baseline_spread_same` are both computed there.
- **Gate:** only G1, G3, G4, D1, D2 and D3 are gated. Pass when
  `spread > 0`, `ci_low > 0` (the 95% interval excludes zero),
  `spread_same >= baseline_spread_same` (point estimates), and
  `abstain_share <= MAX_ABSTAIN`. A None in any compared figure fails that
  rule.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_forecast.py`

```python
import dataclasses
import inspect
from datetime import date

import numpy as np
import pandas as pd
import pytest

from scripts.research import regime_base_rates as rbr
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import forecast as fc
from swingbot.core.backtesting.trend_audit import states

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def test_constants_and_seeds_are_the_spec():
    assert (fc.GENERAL_HORIZON, fc.INTRADAY_HORIZON, fc.BLOCK_GENERAL) == (20, 4, 20)
    assert fc.MAX_ABSTAIN == 0.50 and fc.CI == (2.5, 97.5)
    params = inspect.signature(fc.block_bootstrap).parameters
    assert params["seed"].default == ta.SEED == 42
    assert params["n_resamples"].default == ta.RESAMPLES == 10_000


def test_general_forward_anchors_at_close_s_and_drops_windows_past_the_end():
    idx = pd.bdate_range("2023-11-01", periods=30)
    closes = pd.Series([100.0 + i for i in range(30)], index=idx)
    fwd = fc.general_forward(closes)
    assert np.isnan(fwd.iloc[0]) and fwd.iloc[1] == pytest.approx(20.0)   # 120 / 100
    assert fwd.notna().sum() == 10 and fwd.iloc[11:].isna().all()
    expected = rbr.forward_returns(pd.DataFrame({"Close": closes}), list(idx.date),
                                   horizons=(20,), lag=1)[20]
    assert list(fwd.dropna()) == pytest.approx(expected)


def _session(day: date, closes):
    idx = pd.date_range(f"{day.isoformat()} 09:30", periods=len(closes), freq="15min")
    return pd.DataFrame({"Close": [float(c) for c in closes],
                         "session": pd.Series([day] * len(closes), index=idx, dtype=object)},
                        index=idx)


BARS = pd.concat([_session(date(2020, 1, 2), range(100, 110)),
                  _session(date(2020, 1, 3), range(200, 210))])


def test_intraday_forward_stays_inside_the_session_and_drops_the_close():
    fwd = fc.intraday_forward(BARS)
    assert fwd.iloc[1] == pytest.approx(100 * (104 / 100 - 1))
    finite = fwd.notna().to_numpy()
    assert list(finite[:10]) == [False] + [True] * 6 + [False] * 3
    assert list(finite[10:]) == [False] + [True] * 6 + [False] * 3


def test_intraday_forward_skips_a_window_across_a_missing_bar():
    fwd = fc.intraday_forward(BARS.iloc[:10].drop(BARS.index[3]))
    assert list(fwd.dropna().index) == [BARS.index[5], BARS.index[6]]
    assert fwd[BARS.index[5]] == pytest.approx(100 * (108 / 104 - 1))


def test_blocks():
    idx = pd.bdate_range("2020-01-01", periods=45)
    assert list(fc.general_blocks(idx)) == [0] * 20 + [1] * 20 + [2] * 5
    assert list(fc.intraday_blocks(BARS)) == list(BARS["session"])


def test_spread_drops_other_states_and_non_finite_returns():
    idx = pd.bdate_range("2020-01-01", periods=7)
    labels = pd.Series([U, U, D, D, N, X, D], index=idx, dtype=object)
    fwd = pd.Series([2.0, 4.0, -1.0, 1.0, 100.0, 100.0, np.nan], index=idx)
    assert fc.spread(labels, fwd, up=U, down=D) == 3.0
    assert fc.spread(labels, fwd, up=N, down=D) == 100.0
    assert fc.spread(labels.replace(D, N), fwd, up=U, down=D) is None


def _blocked(n_blocks, rows):
    """rows: per block a list of (state, fwd)."""
    idx = pd.bdate_range("2020-01-01", periods=n_blocks * len(rows[0]))
    flat = [r for block in rows for r in block]
    labels = pd.Series([s for s, _ in flat], index=idx, dtype=object)
    fwd = pd.Series([f for _, f in flat], index=idx, dtype="float64")
    return labels, fwd, fc.general_blocks(idx, size=len(rows[0]))


def test_a_constant_spread_survives_every_draw():
    labels, fwd, blocks = _blocked(10, [[(U, 2.0), (D, 1.0)]] * 10)
    draws = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert len(draws) == 200 and np.all(draws == 1.0)


def test_draws_without_a_down_row_are_dropped_and_the_seed_reproduces():
    rows = [[(D, -1.0), (D, -2.0)]] + [[(U, float(k)), (U, k + 0.5)] for k in range(9)]
    labels, fwd, blocks = _blocked(10, rows)
    draws = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert 0 < len(draws) < 200
    again = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200)
    assert np.array_equal(draws, again)
    other = fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=200, seed=7)
    assert not np.array_equal(draws, other)


def test_no_usable_rows_give_no_draws():
    labels, fwd, blocks = _blocked(2, [[(N, 1.0)]] * 2)
    assert len(fc.block_bootstrap(labels, fwd, blocks, up=U, down=D, n_resamples=50)) == 0


def test_one_sided_p_counts_the_null_side_plus_one():
    draws = np.array([0.5, 1.0, -0.2, 0.0])
    assert fc.one_sided_p(draws, null_at_or_above=False) == pytest.approx(3 / 5)
    assert fc.one_sided_p(draws, null_at_or_above=True) == pytest.approx(4 / 5)
    assert fc.one_sided_p(np.array([]), null_at_or_above=False) is None


IDX40 = pd.bdate_range("2020-01-01", periods=40)
CHALLENGER = pd.Series([U if i % 2 == 0 else D for i in range(40)], index=IDX40, dtype=object)
FWD40 = pd.Series([1.0 if i % 2 == 0 else -1.0 for i in range(40)], index=IDX40)
G0 = pd.Series([D if i in (1, 3) else X if i >= 38 else N for i in range(40)], index=IDX40,
               dtype=object)
BLOCKS40 = fc.general_blocks(IDX40, size=4)


def _result(labels=CHALLENGER, detector="G1"):
    return fc.forecast(detector, labels, G0, FWD40, BLOCKS40, has_up=True)


def test_forecast_compares_on_the_same_sessions_as_the_baseline():
    r = _result()
    assert (r.up, r.down, r.n, r.n_up, r.n_down) == (U, D, 40, 20, 20)
    assert r.abstain_share == 0.0 and r.spread == 2.0
    assert (r.ci_low, r.ci_high, r.draws) == (2.0, 2.0, 10_000)
    assert r.p == pytest.approx(1 / 10_001)
    assert r.n_same == 38 and r.spread_same == 2.0
    assert r.baseline_spread_same == pytest.approx(1 + 2 / 36)
    assert set(r.to_dict()) >= {"detector", "spread", "ci_low", "p", "abstain_share"}


def test_the_baseline_compares_not_down_with_down():
    r = fc.forecast("G0", G0, G0, FWD40, BLOCKS40, has_up=False)
    assert (r.up, r.down) == (N, D)
    assert r.abstain_share == pytest.approx(2 / 40)


def test_a_detector_that_abstains_often_reports_it():
    labels = CHALLENGER.copy()
    labels.iloc[:25] = N
    assert _result(labels).abstain_share == pytest.approx(25 / 40)


PASS = _result()


@pytest.mark.parametrize("change, failed", [
    ({}, []),
    ({"spread": 0.0}, ["spread"]),
    ({"ci_low": 0.0}, ["interval"]),
    ({"spread_same": 1.0}, ["baseline"]),
    ({"spread_same": 1 + 2 / 36}, []),
    ({"abstain_share": 0.50}, []),
    ({"abstain_share": 0.51}, ["abstain"]),
    ({"spread": None, "ci_low": None, "spread_same": None}, ["spread", "interval", "baseline"]),
])
def test_stage2_gate(change, failed):
    ok, reasons = fc.stage2_gate(dataclasses.replace(PASS, **change))
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


@pytest.mark.parametrize("det", ["G0", "G2", "D0"])
def test_baselines_and_the_reference_are_never_gated(det):
    ok, reasons = fc.stage2_gate(dataclasses.replace(PASS, detector=det))
    assert ok is False and reasons[0].startswith("not gated:")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_forecast.py`
Expected: FAIL with `ImportError: cannot import name 'forecast'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/forecast.py`**

```python
"""v270 Stage 2: forward returns, block bootstrap, spread against the baseline
on the same sessions, abstention cap, gate. Pure; reads no file."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import timedelta

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import RESAMPLES, SEED
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UNKNOWN, UP

GENERAL_HORIZON = 20
INTRADAY_HORIZON = 4
BLOCK_GENERAL = 20
MAX_ABSTAIN = 0.50
CI = (2.5, 97.5)
_CHUNK = 1_000
_BAR = timedelta(minutes=15)
_GATED = ("G1", "G3", "G4", "D1", "D2", "D3")


def general_forward(closes: pd.Series, horizon: int = GENERAL_HORIZON) -> pd.Series:
    values = closes.to_numpy(dtype="float64")
    out = np.full(len(values), np.nan)
    s = np.arange(len(values)) - 1
    ok = (s >= 0) & (s + horizon < len(values))
    out[ok] = 100.0 * (values[s[ok] + horizon] / values[s[ok]] - 1.0)
    return pd.Series(out, index=closes.index, name="fwd")


def intraday_forward(bars: pd.DataFrame, horizon: int = INTRADAY_HORIZON) -> pd.Series:
    close = bars["Close"].to_numpy(dtype="float64")
    starts = pd.DatetimeIndex(bars.index)
    session = bars["session"].to_numpy(dtype=object)
    out = np.full(len(close), np.nan)
    i = np.arange(1, max(len(close) - horizon + 1, 1))
    a, b = i - 1, i + horizon - 1
    ok = (session[a] == session[b]) & np.asarray(starts[b] - starts[a] == horizon * _BAR)
    out[i[ok]] = 100.0 * (close[b[ok]] / close[a[ok]] - 1.0)
    return pd.Series(out, index=bars.index, name="fwd")


def general_blocks(index: pd.DatetimeIndex, size: int = BLOCK_GENERAL) -> pd.Series:
    return pd.Series(np.arange(len(index)) // size, index=index, name="block")


def intraday_blocks(bars: pd.DataFrame) -> pd.Series:
    return pd.Series(bars["session"].to_numpy(dtype=object), index=bars.index, name="block")


def _rows(states: pd.Series, fwd: pd.Series, up: str, down: str,
          blocks: pd.Series | None = None) -> pd.DataFrame:
    data = pd.DataFrame({"state": states.reindex(fwd.index, fill_value=UNKNOWN), "fwd": fwd})
    if blocks is not None:
        data["block"] = blocks.reindex(fwd.index)
    return data[np.isfinite(data["fwd"]) & data["state"].isin([up, down])]


def spread(states: pd.Series, fwd: pd.Series, *, up: str, down: str) -> float | None:
    data = _rows(states, fwd, up, down)
    ups, downs = data.loc[data["state"] == up, "fwd"], data.loc[data["state"] == down, "fwd"]
    if ups.empty or downs.empty:
        return None
    return float(ups.mean() - downs.mean())


def _block_sums(data: pd.DataFrame, up: str) -> np.ndarray:
    """One row per block: (sum up, count up, sum down, count down)."""
    is_up = (data["state"] == up).to_numpy()
    f = data["fwd"].to_numpy(dtype="float64")
    cols = pd.DataFrame({"su": np.where(is_up, f, 0.0), "cu": is_up.astype(float),
                         "sd": np.where(is_up, 0.0, f), "cd": (~is_up).astype(float)},
                        index=data["block"].to_numpy())
    return cols.groupby(level=0, sort=True).sum().to_numpy()


def _chunk_spreads(rng: np.random.Generator, sums: np.ndarray, rows: int) -> np.ndarray:
    n = len(sums)
    picks = rng.integers(0, n, size=(rows, n))
    flat = (np.arange(rows)[:, None] * n + picks).ravel()
    totals = np.bincount(flat, minlength=rows * n).reshape(rows, n) @ sums
    kept = totals[(totals[:, 1] > 0) & (totals[:, 3] > 0)]
    return kept[:, 0] / kept[:, 1] - kept[:, 2] / kept[:, 3]


def block_bootstrap(states: pd.Series, fwd: pd.Series, blocks: pd.Series, *, up: str, down: str,
                    n_resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray:
    sums = _block_sums(_rows(states, fwd, up, down, blocks), up)
    if len(sums) == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    parts = [_chunk_spreads(rng, sums, min(_CHUNK, n_resamples - start))
             for start in range(0, n_resamples, _CHUNK)]
    return np.concatenate(parts)


def one_sided_p(draws: np.ndarray, *, null_at_or_above: bool) -> float | None:
    if len(draws) == 0:
        return None
    null = draws >= 0 if null_at_or_above else draws <= 0
    return (1 + int(np.sum(null))) / (len(draws) + 1)


@dataclass
class ForecastResult:
    detector: str
    has_up: bool
    up: str
    down: str
    n: int                         # rows with a finite forward return
    n_up: int
    n_down: int
    abstain_share: float | None
    mean_up: float | None
    mean_down: float | None
    spread: float | None
    ci_low: float | None
    ci_high: float | None
    draws: int                     # kept bootstrap draws
    p: float | None
    n_same: int
    spread_same: float | None
    baseline_spread_same: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def _pair(has_up: bool) -> tuple[str, str]:
    return (UP, DOWN) if has_up else (NEUTRAL, DOWN)


def _mean(fwd: pd.Series, labels: pd.Series, state: str) -> float | None:
    picked = fwd[labels == state]
    return float(picked.mean()) if len(picked) else None


def _same(labels: pd.Series, base: pd.Series, pair: tuple, base_pair: tuple) -> pd.Index:
    return labels.index[labels.isin(pair).to_numpy() & base.isin(base_pair).to_numpy()]


def _interval(draws: np.ndarray) -> tuple[float | None, float | None]:
    if len(draws) == 0:
        return None, None
    lo, hi = np.percentile(draws, CI)
    return float(lo), float(hi)


def forecast(detector: str, states: pd.Series, baseline_states: pd.Series, fwd: pd.Series,
             blocks: pd.Series, *, has_up: bool, baseline_has_up: bool = False) -> ForecastResult:
    up, down = _pair(has_up)
    finite = fwd[np.isfinite(fwd)]
    labels = states.reindex(finite.index, fill_value=UNKNOWN)
    base = baseline_states.reindex(finite.index, fill_value=UNKNOWN)
    n_up, n_down = int((labels == up).sum()), int((labels == down).sum())
    draws = block_bootstrap(states, fwd, blocks, up=up, down=down)
    ci_low, ci_high = _interval(draws)
    same = finite.loc[_same(labels, base, (up, down), _pair(baseline_has_up))]
    b_up, b_down = _pair(baseline_has_up)
    return ForecastResult(
        detector=detector, has_up=has_up, up=up, down=down, n=len(finite),
        n_up=n_up, n_down=n_down,
        abstain_share=(len(finite) - n_up - n_down) / len(finite) if len(finite) else None,
        mean_up=_mean(finite, labels, up), mean_down=_mean(finite, labels, down),
        spread=spread(states, fwd, up=up, down=down), ci_low=ci_low, ci_high=ci_high,
        draws=len(draws), p=one_sided_p(draws, null_at_or_above=False), n_same=len(same),
        spread_same=spread(states, same, up=up, down=down),
        baseline_spread_same=spread(baseline_states, same, up=b_up, down=b_down))


def _short(value, bound) -> bool:
    return value is None or bound is None or value < bound


def stage2_gate(result: ForecastResult) -> tuple[bool, list[str]]:
    if result.detector not in _GATED:
        return False, [f"not gated: {result.detector} is a baseline or reference"]
    reasons = []
    if result.spread is None or result.spread <= 0:
        reasons.append(f"spread: {result.spread} is not above 0")
    if result.ci_low is None or result.ci_low <= 0:
        reasons.append(f"interval: lower bound {result.ci_low} does not exclude 0")
    if _short(result.spread_same, result.baseline_spread_same):
        reasons.append(f"baseline: {result.spread_same} < baseline {result.baseline_spread_same} "
                       f"on {result.n_same} shared rows")
    if result.abstain_share is None or result.abstain_share > MAX_ABSTAIN:
        reasons.append(f"abstain: {result.abstain_share} > {MAX_ABSTAIN}")
    return not reasons, reasons
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_forecast.py`
Expected: PASS, 0 failed.

Then: `python scripts/dev/complexity_gate.py` reports no function in
`forecast.py` at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/forecast.py tests/trend_audit/test_forecast.py
git commit -m "feat(v270): Stage 2 forecast spread, block bootstrap and gate"
```

