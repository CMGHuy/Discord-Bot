# v270 part 3b: Stage 3 trade split and the q-value family

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

Part 3 continues here: V270-13 did not fit under the 1500-line cap of
`_3-scoring.md`, and a task is never split across files. The conventions in
that file's header apply (the credit and summary rules, gated challengers,
the test idiom).

V270-13 loads the bot's own trade rows (dropping and counting the unusable
ones), tags each with a detector's label, and builds the q-value family:
every gated comparison of stages 2 and 3 gets an id and a q-value computed in
memory; nothing here writes the ledger. V270-13b splits the tagged trades
into those taken against the label and the rest, with a week-cluster
interval (a SPY label is the same for every trade on a date), and applies the
fixed Stage 3 pass rule. V270-13 passed the 20 KB task cap and was split
there, never compressed.


### Task V270-13: Stage 3 trade rows, tags and the in-memory q-value family

**Model:** opus — null-row drops, the no-lookahead label lookup and the no-ledger-write rule decide what Stage 3 and the q-value family measure

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/trade_split.py`
- Create: `swingbot/core/backtesting/trend_audit/family.py`
- Create: `tests/trend_audit/test_trade_split.py`

**Interfaces:**
- Consumes: `ta.END` (V270-1), `states.UP/DOWN/UNKNOWN` (V270-1); existing `swingbot.core.backtesting.instrument.stats` (`ledger_qvalues`, `LEDGER_PATH`); the `--trades-jsonl` row shape of `scripts/backtest/run_backtest_range.py::write_trades_jsonl` (`ticker`, `strategy`, `horizon_key` + `BacktestTrade` fields: `entry_date`, `signal_date`, `direction` `"bullish"`/`"bearish"`, `r_multiple` possibly null).
- Produces (V270-13b and Part 4's `stage3` and `family` subcommands use them):
  - `trade_split.MIN_AGAINST = 30`, `Q_MAX = 0.10`, `CI = (2.5, 97.5)`, `LONG = "bullish"`, `SHORT = "bearish"`, `DROP_KEYS = ("no_r", "no_time", "after_end")`, `_AGAINST = {LONG: DOWN, SHORT: UP}`.
  - `@dataclass(frozen=True) TaggedTrade(entry_date: str, signal_date: str, direction: str, r_multiple: float, label: str)`.
  - `load_trade_rows(path: Path, *, end: date = END, time_field: str = "signal_date", r_field: str = "r_multiple") -> tuple[list[dict], dict[str, int]]` (rows kept, drop counts keyed by `DROP_KEYS`).
  - `tag(rows, states: pd.Series, *, time_field: str = "signal_date", r_field: str = "r_multiple") -> list[TaggedTrade]`.
  - `against(trade: TaggedTrade) -> bool`.
  - `family.PARTS = ("general", "intraday")`, `family.STAGES = (2, 3)`; `family.comparison_id(part: str, stage: int, detector: str) -> str` (`"v270-<part>-s<stage>-<detector>"`); `family.qvalues(comparisons: Sequence[Mapping]) -> dict[str, float | None]` (None where a comparison's p is None).

**Rules (spec § Stage 3, § Corrections; index § Review Focus 5):**

- **Rows** come from `--trades-jsonl`, one JSON object per line, blank
  lines skipped. A row is dropped and counted, never tagged UNKNOWN and
  kept: `no_r` when `r_field` is missing, null, non-numeric or non-finite
  (checked first); `no_time` when `time_field` is missing or unparseable by
  `pd.Timestamp`; `after_end` when that timestamp's date is after `end`.
  The general side keys on `signal_date`. The intraday side passes its fill
  bar field as `time_field` once v259 Plan B fixes the name.
- **Tag:** the label is `states` at `pd.Timestamp(row[time_field])`.
  General states are indexed by session `D` and read bars `<= s`. Intraday
  states are indexed by bar start and read bars closed before it. A plain
  lookup therefore never reads the signal or fill bar. A time not in
  `states.index` reads UNKNOWN. `entry_date` = the row's `entry_date`, or
  else its `time_field`, cut to `YYYY-MM-DD`. It is the week-cluster key
  (`week_cluster_bootstrap` groups by entry date). A direction other than
  `"bullish"`/`"bearish"` raises `ValueError`, so a different vocabulary in
  Plan B's rows stops the run.
- **Against:** a long while the label reads DOWN, a short while it reads UP.
  Every other label, UNKNOWN included, is "not against" (V270-13b reports
  the UNKNOWN count).
- **Family:** ids exist only for the gated stages 2 and 3. `qvalues` passes
  `[{"id", "p"}]` to `stats.ledger_qvalues` in memory. A duplicate id raises
  `ValueError`. It never opens `LEDGER_PATH`: `DESCRIPTION` rows carry
  `p: null`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_trade_split.py`

```python
import json

import pandas as pd
import pytest

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import family, states
from swingbot.core.backtesting.trend_audit import trade_split as ts

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
LONG, SHORT = ts.LONG, ts.SHORT


def test_constants_are_the_spec():
    assert (ts.MIN_AGAINST, ts.Q_MAX, ts.CI) == (30, 0.10, (2.5, 97.5))
    assert (LONG, SHORT) == ("bullish", "bearish")
    assert ts.DROP_KEYS == ("no_r", "no_time", "after_end")


def _row(signal, r, direction=LONG, entry=None, **extra):
    return {"ticker": "AAA", "strategy": "S", "horizon_key": "swing", "entry_date": entry or signal,
            "signal_date": signal, "direction": direction, "r_multiple": r, **extra}


def _write(tmp_path, rows):
    path = tmp_path / "trades.jsonl"
    text = "\n".join(json.dumps(r) for r in rows) + "\n\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_load_drops_and_counts_null_r_missing_time_and_rows_after_end(tmp_path):
    path = _write(tmp_path, [_row("2023-12-29", 1.0), _row("2023-12-31", -1.0),
                             _row("2023-12-28", None), _row("2023-12-28", float("nan")),
                             _row(None, 1.0), _row("2024-01-02", 2.0), _row("2024-01-03", None)])
    kept, drops = ts.load_trade_rows(path)
    assert [r["signal_date"] for r in kept] == ["2023-12-29", "2023-12-31"]
    assert drops == {"no_r": 3, "no_time": 1, "after_end": 1}


def test_load_reads_an_intraday_fill_bar_field(tmp_path):
    rows = [_row("2023-12-29", 1.0, fill_bar="2023-12-29 10:15:00"),
            _row("2024-01-02", 1.0, fill_bar="2024-01-02 09:45:00"),
            _row("2023-12-29", 1.0, fill_bar="not a time")]
    kept, drops = ts.load_trade_rows(_write(tmp_path, rows), time_field="fill_bar")
    assert len(kept) == 1 and drops == {"no_r": 0, "no_time": 1, "after_end": 1}


IDX = pd.bdate_range("2021-03-01", periods=5)
GENERAL = pd.Series([N, D, D, U, N], index=IDX, dtype=object)


def test_tag_reads_the_label_of_the_signal_session():
    trades = ts.tag([_row("2021-03-02", -1.0, entry="2021-03-03"),
                     _row("2021-03-06", 1.0, SHORT)], GENERAL)
    assert trades[0] == ts.TaggedTrade("2021-03-03", "2021-03-02", LONG, -1.0, D)
    assert trades[1].label == X                              # a Saturday is not a session


def test_tag_reads_an_intraday_state_at_the_fill_bar():
    bars = pd.date_range("2021-03-02 09:30", periods=4, freq="15min")
    intraday = pd.Series([N, N, U, U], index=bars, dtype=object)
    row = {"fill_bar": "2021-03-02 10:00:00", "direction": SHORT, "r_multiple": 0.5}
    [trade] = ts.tag([row], intraday, time_field="fill_bar")
    assert (trade.label, trade.entry_date, trade.r_multiple) == (U, "2021-03-02", 0.5)


def test_tag_refuses_an_unknown_direction():
    with pytest.raises(ValueError):
        ts.tag([_row("2021-03-02", 1.0, "long")], GENERAL)


def T(day, r, label, direction=LONG):
    return ts.TaggedTrade(day, day, direction, r, label)


@pytest.mark.parametrize("trade, expected", [
    (T("2021-01-04", 1.0, D), True), (T("2021-01-04", 1.0, U), False),
    (T("2021-01-04", 1.0, U, SHORT), True), (T("2021-01-04", 1.0, D, SHORT), False),
    (T("2021-01-04", 1.0, X), False), (T("2021-01-04", 1.0, N, SHORT), False),
])
def test_against(trade, expected):
    assert ts.against(trade) is expected


def test_comparison_ids():
    assert family.comparison_id("general", 2, "G1") == "v270-general-s2-G1"
    assert family.comparison_id("intraday", 3, "D2") == "v270-intraday-s3-D2"
    for bad in (("weekly", 2, "G1"), ("general", 1, "G1")):
        with pytest.raises(ValueError):
            family.comparison_id(*bad)


def test_qvalues_are_benjamini_hochberg_in_memory_and_never_touch_the_ledger(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(stats, "LEDGER_PATH", ledger)
    comps = [{"id": "a", "p": 0.01}, {"id": "b", "p": 0.04}, {"id": "c", "p": None},
             {"id": "d", "p": 0.03, "stage": 2}]
    q = family.qvalues(comps)
    assert q == {"a": pytest.approx(0.03), "b": pytest.approx(0.04), "c": None,
                 "d": pytest.approx(0.04)}
    assert not ledger.exists()
    with pytest.raises(ValueError):
        family.qvalues([{"id": "a", "p": 0.1}, {"id": "a", "p": 0.2}])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trade_split.py`
Expected: FAIL with `ImportError: cannot import name 'family'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/family.py`**

```python
"""v270 multiple-comparison family: comparison ids and in-memory BH q-values.

DESCRIPTION ledger rows carry p: null, so q-values are computed here from the
audit's own {"id", "p"} list and are never written into the ledger."""
from __future__ import annotations

from typing import Mapping, Sequence

from swingbot.core.backtesting.instrument.stats import ledger_qvalues

PARTS = ("general", "intraday")
STAGES = (2, 3)


def comparison_id(part: str, stage: int, detector: str) -> str:
    if part not in PARTS or stage not in STAGES:
        raise ValueError(f"no gated comparison for part {part!r}, stage {stage!r}")
    return f"v270-{part}-s{stage}-{detector}"


def qvalues(comparisons: Sequence[Mapping]) -> dict[str, float | None]:
    rows = [{"id": c["id"], "p": c["p"]} for c in comparisons]
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate comparison id in the v270 family")
    return ledger_qvalues(rows)
```

- [ ] **Step 4: Implement the first half of `swingbot/core/backtesting/trend_audit/trade_split.py`** (V270-13b appends the split and the gate)

```python
"""v270 Stage 3: label split of the bot's own trades, week-cluster interval, gate.
Descriptive with a fixed pass rule; licenses nothing live."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from swingbot.core.backtesting.trend_audit import END
from swingbot.core.backtesting.trend_audit.states import DOWN, UNKNOWN, UP

MIN_AGAINST = 30
Q_MAX = 0.10
CI = (2.5, 97.5)
LONG, SHORT = "bullish", "bearish"
DROP_KEYS = ("no_r", "no_time", "after_end")
_AGAINST = {LONG: DOWN, SHORT: UP}


@dataclass(frozen=True)
class TaggedTrade:
    entry_date: str
    signal_date: str
    direction: str
    r_multiple: float
    label: str


def _r(value) -> float | None:
    try:
        r = float(value)
    except (TypeError, ValueError):
        return None
    return r if math.isfinite(r) else None


def _time(value) -> pd.Timestamp | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(stamp) else stamp


def _drop_reason(row: dict, end: date, time_field: str, r_field: str) -> str | None:
    if _r(row.get(r_field)) is None:
        return "no_r"
    stamp = _time(row.get(time_field))
    if stamp is None:
        return "no_time"
    return "after_end" if stamp.date() > end else None


def load_trade_rows(path: Path, *, end: date = END, time_field: str = "signal_date",
                    r_field: str = "r_multiple") -> tuple[list[dict], dict[str, int]]:
    kept, drops = [], dict.fromkeys(DROP_KEYS, 0)
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            reason = _drop_reason(row, end, time_field, r_field)
            if reason:
                drops[reason] += 1
            else:
                kept.append(row)
    return kept, drops


def _label(states: pd.Series, when: pd.Timestamp) -> str:
    value = states.get(when, UNKNOWN)
    return value if isinstance(value, str) else UNKNOWN


def tag(rows, states: pd.Series, *, time_field: str = "signal_date",
        r_field: str = "r_multiple") -> list[TaggedTrade]:
    out = []
    for row in rows:
        if row["direction"] not in _AGAINST:
            raise ValueError(f"unknown trade direction {row['direction']!r}")
        when = pd.Timestamp(row[time_field])
        out.append(TaggedTrade(entry_date=str(row.get("entry_date") or row[time_field])[:10],
                               signal_date=str(row[time_field]), direction=row["direction"],
                               r_multiple=float(row[r_field]), label=_label(states, when)))
    return out


def against(trade: TaggedTrade) -> bool:
    return _AGAINST.get(trade.direction) == trade.label
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trade_split.py`
Expected: PASS, 0 failed.

Then: `python scripts/dev/complexity_gate.py` reports no function in
`trade_split.py` or `family.py` at 15 or above.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/trade_split.py swingbot/core/backtesting/trend_audit/family.py tests/trend_audit/test_trade_split.py
git commit -m "feat(v270): Stage 3 trade rows, labels and in-memory q-value family"
```

### Task V270-13b: Stage 3 split, week-cluster interval and gate

**Model:** opus — the fixed pass rule rests on week clustering, dropped one-arm draws and a same-trades baseline comparison

**Files:**
- Modify: `swingbot/core/backtesting/trend_audit/trade_split.py` (append below `against`; V270-13)
- Create: `tests/trend_audit/test_trade_split_gate.py`

**Interfaces:**
- Consumes: `trade_split.TaggedTrade`, `against`, `MIN_AGAINST`, `Q_MAX`, `CI`, `LONG`, `SHORT`, `_AGAINST` (V270-13); `ta.RESAMPLES`, `ta.SEED`, `states.UNKNOWN` (V270-1); existing `stats.week_sums`, `stats.week_cluster_bootstrap_sums` and, in the parity test, `stats.week_cluster_bootstrap`.
- Produces (Part 4's `stage3` subcommands call them):
  - `week_draws(not_against: Sequence[TaggedTrade], against_: Sequence[TaggedTrade], *, n_resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray` (kept draws of ExpR(against) − ExpR(not against)).
  - `@dataclass SplitResult` (fields in the code below) with `to_dict()`.
  - `split(detector: str, trades: Sequence[TaggedTrade], direction: str) -> SplitResult` (bootstrap for `"bullish"` only).
  - `stage3_gate(result: SplitResult, baseline: SplitResult, q: float | None) -> tuple[bool, list[str]]` (reasons start with `n:`, `diff:`, `interval:`, `baseline:`, `q:`, `shorts:` or `not gated:`).

**Rules (spec § Stage 3; index § Review Focus 4, § Handoff):**

- **Split:** per detector and direction. Every trade of the direction falls
  in "against" (`against(t)`) or "not against", UNKNOWN included, so every
  detector splits the same trade set; `n_unknown` is reported.
- **Buckets:** `n`, `wins` (`r_multiple > 0`, Handoff), `win_rate`, `exp_r`
  (mean R), `total_r`. With `n == 0`, `win_rate` and `exp_r` are None and
  `wins`/`total_r` read 0. `removed_share` = against ÷ all trades of the
  direction. `diff` = ExpR(against) − ExpR(not against).
- **Interval (longs only):** weeks are resampled through
  `stats.week_cluster_bootstrap_sums` over per-week sums
  `(R·a, a, R·(1−a), 1−a)` (`a` = 1 for an against trade). That is
  `week_cluster_bootstrap`'s own pick matrix, seed and week set (the union of
  both arms, keyed by entry date), vectorised. A parity test pins it to the
  original function. A draw with no against or no not-against trade is
  dropped (0/0 is NaN), never zero-filled; `draws` is the kept count.
  `p` = `(1 + #{draws >= 0}) / (draws + 1)`, None when none is kept. The CI
  is the 2.5/97.5 percentiles of the kept draws.
- **Gate (longs, fixed):** only G1, G3, G4, D1, D2 and D3 are gated. A short
  returns `(False, ["shorts: reported, not gated"])`. Pass when
  `against["n"] >= MIN_AGAINST`, `diff < 0`, `ci_high < 0`,
  `diff <= baseline.diff` (at least as negative as G0/D0 on the same trades),
  and `q <= Q_MAX`. A None in a compared figure fails that rule. A different
  `n_total` or direction from the baseline raises `ValueError`.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_trade_split_gate.py`

```python
import dataclasses

import numpy as np
import pytest

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit import trade_split as ts

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
LONG, SHORT = ts.LONG, ts.SHORT


def T(day, r, label, direction=LONG):
    return ts.TaggedTrade(day, day, direction, r, label)


LONGS = [T("2021-01-04", -1.0, D), T("2021-01-11", -1.0, D), T("2021-01-18", 1.0, D),
         T("2021-01-25", -1.0, D), T("2021-01-05", 1.0, N), T("2021-01-12", 2.0, U),
         T("2021-01-19", -1.0, N), T("2021-01-26", 1.0, N), T("2021-02-01", 0.5, N),
         T("2021-02-08", 1.0, X)]
SHORTS = [T("2021-01-04", 1.0, U, SHORT), T("2021-01-11", -1.0, N, SHORT)]


def test_split_buckets_longs_and_counts_unknown_as_not_against():
    r = ts.split("G1", LONGS + SHORTS, LONG)
    assert r.against == {"n": 4, "wins": 1, "win_rate": 0.25, "exp_r": -0.5, "total_r": -2.0}
    assert r.not_against == {"n": 6, "wins": 5, "win_rate": pytest.approx(5 / 6),
                             "exp_r": 0.75, "total_r": 4.5}
    assert (r.n_total, r.n_unknown, r.removed_share) == (10, 1, 0.4)
    assert r.diff == pytest.approx(-1.25)
    assert 9_900 < r.draws <= 10_000 and r.ci_low <= r.ci_high and 0 < r.p <= 1
    assert set(r.to_dict()) >= {"against", "not_against", "diff", "ci_high", "p"}


def test_shorts_are_split_but_not_bootstrapped():
    r = ts.split("G1", LONGS + SHORTS, SHORT)
    assert (r.against["n"], r.not_against["n"], r.diff) == (1, 1, 2.0)
    assert (r.draws, r.ci_low, r.ci_high, r.p) == (0, None, None, None)


def test_an_empty_direction_reads_none():
    r = ts.split("G1", SHORTS, LONG)
    assert (r.n_total, r.removed_share, r.diff, r.draws, r.p) == (0, None, None, 0, None)
    assert r.against == {"n": 0, "wins": 0, "win_rate": None, "exp_r": None, "total_r": 0.0}


def test_split_refuses_an_unknown_direction():
    with pytest.raises(ValueError):
        ts.split("G1", LONGS, "long")


def _mean_diff(base, comp):
    if not base or not comp:
        return None
    return np.mean([t.r_multiple for t in comp]) - np.mean([t.r_multiple for t in base])


def test_week_draws_match_week_cluster_bootstrap():
    hit = [t for t in LONGS if ts.against(t)]
    rest = [t for t in LONGS if not ts.against(t)]
    ours = ts.week_draws(rest, hit, n_resamples=300)
    ref = stats.week_cluster_bootstrap(rest, hit, _mean_diff, n_resamples=300, seed=42)
    np.testing.assert_allclose(ours, ref)


def test_draws_missing_an_arm_are_dropped():
    hit = [T("2021-01-04", -1.0, D)]
    rest = [T(f"2021-{m:02d}-15", 1.0, N) for m in range(1, 10)]
    draws = ts.week_draws(rest, hit, n_resamples=200)
    assert 0 < len(draws) < 200
    assert len(ts.week_draws([], [], n_resamples=50)) == 0


def _res(det="G1", n_against=30, diff=-0.3, ci_high=-0.05, direction=LONG, n_total=100):
    bucket = {"n": n_against, "wins": 0, "win_rate": None, "exp_r": None, "total_r": 0.0}
    return ts.SplitResult(detector=det, direction=direction, n_total=n_total, n_unknown=0,
                          against=bucket, not_against=bucket, removed_share=0.3, diff=diff,
                          ci_low=None, ci_high=ci_high, draws=100, p=0.01)


BASE = _res("G0", 40, -0.2, -0.01)


@pytest.mark.parametrize("change, q, failed", [
    ({}, 0.10, []),
    ({"n_against": 29}, 0.10, ["n"]),
    ({"diff": 0.0}, 0.10, ["diff", "baseline"]),
    ({"ci_high": 0.0}, 0.10, ["interval"]),
    ({"diff": -0.1}, 0.10, ["baseline"]),
    ({"diff": -0.2}, 0.10, []),
    ({}, 0.11, ["q"]),
    ({}, None, ["q"]),
    ({"diff": None, "ci_high": None}, 0.05, ["diff", "interval", "baseline"]),
])
def test_stage3_gate(change, q, failed):
    ok, reasons = ts.stage3_gate(_res(**change), BASE, q)
    assert ok is (failed == [])
    assert [r.split(":")[0] for r in reasons] == failed


def test_shorts_and_baselines_are_never_gated_and_trade_sets_must_match():
    assert ts.stage3_gate(_res(direction=SHORT), dataclasses.replace(BASE, direction=SHORT),
                          0.01) == (False, ["shorts: reported, not gated"])
    for det in ("G0", "G2", "D0"):
        assert ts.stage3_gate(_res(det), BASE, 0.01)[1][0].startswith("not gated:")
    with pytest.raises(ValueError):
        ts.stage3_gate(_res(n_total=99), BASE, 0.01)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trade_split_gate.py`
Expected: FAIL with `AttributeError: module ... has no attribute 'split'`.

- [ ] **Step 3: Extend `swingbot/core/backtesting/trend_audit/trade_split.py`**

Widen its imports to:

```python
from dataclasses import asdict, dataclass
from typing import Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import END, RESAMPLES, SEED
```

then add `_GATED = ("G1", "G3", "G4", "D1", "D2", "D3")` beside `_AGAINST`
and append:

```python
@dataclass(frozen=True)
class _Arm:
    entry_date: str
    r: float
    a: float                         # 1.0 against, 0.0 not against


def _diff(totals: np.ndarray) -> np.ndarray:
    return totals[:, 0] / totals[:, 1] - totals[:, 2] / totals[:, 3]


def week_draws(not_against: Sequence[TaggedTrade], against_: Sequence[TaggedTrade], *,
               n_resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray:
    arms = ([_Arm(t.entry_date, t.r_multiple, 0.0) for t in not_against]
            + [_Arm(t.entry_date, t.r_multiple, 1.0) for t in against_])
    sums = stats.week_sums(arms, lambda x: (x.r * x.a, x.a, x.r * (1 - x.a), 1 - x.a))
    return stats.week_cluster_bootstrap_sums(sums, _diff, n_resamples=n_resamples, seed=seed)


def _bucket(trades: Sequence[TaggedTrade]) -> dict:
    rs = [t.r_multiple for t in trades]
    wins, n = sum(1 for r in rs if r > 0), len(rs)
    return {"n": n, "wins": wins, "win_rate": wins / n if n else None,
            "exp_r": float(np.mean(rs)) if n else None, "total_r": float(sum(rs))}


def _p(draws: np.ndarray) -> float | None:
    return (1 + int(np.sum(draws >= 0))) / (len(draws) + 1) if len(draws) else None


def _interval(draws: np.ndarray) -> tuple[float | None, float | None]:
    if len(draws) == 0:
        return None, None
    lo, hi = np.percentile(draws, CI)
    return float(lo), float(hi)


@dataclass
class SplitResult:
    detector: str
    direction: str
    n_total: int
    n_unknown: int
    against: dict
    not_against: dict
    removed_share: float | None
    diff: float | None               # ExpR(against) - ExpR(not against)
    ci_low: float | None
    ci_high: float | None
    draws: int
    p: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def split(detector: str, trades: Sequence[TaggedTrade], direction: str) -> SplitResult:
    if direction not in _AGAINST:
        raise ValueError(f"unknown trade direction {direction!r}")
    mine = [t for t in trades if t.direction == direction]
    hit = [t for t in mine if against(t)]
    rest = [t for t in mine if not against(t)]
    a, b = _bucket(hit), _bucket(rest)
    diff = None if a["exp_r"] is None or b["exp_r"] is None else a["exp_r"] - b["exp_r"]
    draws = week_draws(rest, hit) if direction == LONG else np.array([])
    lo, hi = _interval(draws)
    return SplitResult(detector=detector, direction=direction, n_total=len(mine),
                       n_unknown=sum(1 for t in mine if t.label == UNKNOWN), against=a,
                       not_against=b, removed_share=len(hit) / len(mine) if mine else None,
                       diff=diff, ci_low=lo, ci_high=hi, draws=len(draws), p=_p(draws))


def _refused(result: SplitResult, baseline: SplitResult) -> list[str] | None:
    if result.detector not in _GATED:
        return [f"not gated: {result.detector} is a baseline or reference"]
    if result.direction != LONG:
        return ["shorts: reported, not gated"]
    if (result.n_total, result.direction) != (baseline.n_total, baseline.direction):
        raise ValueError(f"{result.detector} and {baseline.detector} split different trade sets")
    return None


def stage3_gate(result: SplitResult, baseline: SplitResult, q: float | None) -> tuple[bool, list[str]]:
    refused = _refused(result, baseline)
    if refused:
        return False, refused
    reasons = []
    if result.against["n"] < MIN_AGAINST:
        reasons.append(f"n: {result.against['n']} against-trades < {MIN_AGAINST}")
    if result.diff is None or result.diff >= 0:
        reasons.append(f"diff: {result.diff} is not below 0")
    if result.ci_high is None or result.ci_high >= 0:
        reasons.append(f"interval: upper bound {result.ci_high} is not below 0")
    if result.diff is None or baseline.diff is None or result.diff > baseline.diff:
        reasons.append(f"baseline: {result.diff} is less negative than "
                       f"{baseline.detector}'s {baseline.diff}")
    if q is None or q > Q_MAX:
        reasons.append(f"q: {q} > {Q_MAX}")
    return not reasons, reasons
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_trade_split_gate.py`
Expected: PASS, 0 failed. Then `python scripts/dev/testrun.py file tests/trend_audit/test_trade_split.py`
still passes, and `python scripts/dev/complexity_gate.py` reports no function
in `trade_split.py` at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/trade_split.py tests/trend_audit/test_trade_split_gate.py
git commit -m "feat(v270): Stage 3 split, week-cluster interval and gate"
```
