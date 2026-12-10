# v270 part 2: the nine detector adapters and the no-lookahead harness

**Spec:** [2026-12-10-v270-trend-detection-audit-design.md](../specs/2026-12-10-v270-trend-detection-audit-design.md)
**Index:** [2026-12-10-v270-trend-detection-audit_0-index.md](2026-12-10-v270-trend-detection-audit_0-index.md) -- Global Constraints, Review Focus, Parallelisation and the task ledger apply to every task here.

This part turns every detector the audit scores into one pure function over
the same frame the truth reads. On the general side that is the G0 adapter
(v239's `bear_regime.classify` windowed exactly as v244's study does it, plus
`regime_episodes`' 2-session confirmation) and the fixed rules G1–G4. On the
intraday side it is a vectorised D0 that reproduces v259's
`intraday_trend.classify` bar for bar (proved by a parity check that Stage 0
also runs on real 2018+ sessions), and the fixed rules D1–D3. The last task is
the perturbation harness: noise replaces every bar at and after a cut, and no
label at or before the cut may change, for all nine detectors.

Shared conventions for every task here:

- Imports: `from swingbot.core.backtesting.trend_audit import states` and the
  module under test; v239/v259 modules as `br` (`bear_regime`), `ep`
  (`regime_episodes`) and `it` (`intraday_trend`). Their constants are imported,
  never copied.
- **General label index.** A general series is indexed by the session D it
  labels (a `Timestamp` from the SPY frame's index); its value is computed from
  bars `<= s`, s = the session before D. The first session of the frame has no
  s and reads UNKNOWN.
- **Intraday state index.** An intraday series is indexed by bar start t (the
  `session_bars` index); its value is the state known at t's start, from bars
  that closed at or before t (never bar t itself).
- Every returned series has `dtype=object`, values in
  `states.UP/DOWN/NEUTRAL/UNKNOWN` (G0's raw series holds episode keys).
- No detector module imports `general_truth`, `zigzag`, `intraday_truth` or
  anything under `scripts/`; Task V270-9's test pins that.
- Intraday code never reads `bars["bar_no"]`: a bar's in-session position is
  recomputed with `groupby("session").cumcount()`, which is what
  `it.bar_table` does, so a missing bar shifts positions the same way on both
  sides.

# Phase 3: Detectors

### Task V270-6: General detectors: G0 adapter (v244 labelling) and G1–G4

**Model:** opus — the G0 adapter must reproduce v244's episode list exactly and every rule is a lag-sensitive no-lookahead computation

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/general_detectors.py`
- Create: `tests/trend_audit/test_general_detectors.py`

**Interfaces:**
- Consumes: `states.UP/DOWN/NEUTRAL/UNKNOWN`, `states.CONFIRM`,
  `states.confirm(raw, *, bars, start, unknown_resets) -> list[str]` (V270-1);
  `peaks.running_peak(closes: pd.Series, *, rearm=REARM, trigger=TRIGGER) -> pd.Series`
  (V270-3, causal); `br.classify`, `br.MIN_BARS` (220), `br.RegimeDay`;
  `ep.episode_key`, `ep.confirmed_episodes`, `ep.Episode`, `ep.CONFIRM_SESSIONS`,
  `ep.*_KEY`.
- Produces (final names; Part 4 and V270-9 call them):
  - `WINDOW_BARS = br.MIN_BARS + 40` (v244's window, 260)
  - `g0_keys(spy: pd.DataFrame, vix: pd.DataFrame | None, *, sessions: Sequence[pd.Timestamp] | None = None) -> pd.Series`
    — episode key per D (`ep.episode_key(day.state, day.stress)`); default
    D = `spy.index[br.MIN_BARS:]` (v244's labelled range); a D at position 0
    reads `ep.UNKNOWN_KEY`; a D not in `spy.index` raises `KeyError`.
  - `g0_state(key: str) -> str` (BEAR / CORRECTION / CORRECTION_STRESS → DOWN,
    NORMAL → NEUTRAL, UNKNOWN → UNKNOWN; any other key raises `KeyError`);
    `g0_states(keys: pd.Series) -> pd.Series`.
  - `g0_episodes(keys: pd.Series) -> list[ep.Episode]` (= `ep.confirmed_episodes`
    over `(D.date(), key)`).
  - `g1_raw(spy)`, `g2_raw(spy)`, `g3_raw(spy, vix)`, `g4_raw(spy)` →
    `pd.Series` indexed by `spy.index`, raw state for D from bars `<= s`.
  - `GENERAL_DETECTORS = ("G0", "G1", "G2", "G3", "G4")`,
    `GATED_GENERAL = ("G1", "G3", "G4")`,
    `HAS_UP = {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}`.
  - `raw_labels(detector, spy, vix, *, sessions=None) -> pd.Series` (G0: episode
    keys; G1–G4: raw states, selected to `sessions` when given).
  - `confirmed(detector: str, raw: pd.Series) -> pd.Series` — states, same index.
  - `general_states(detector, spy, vix, *, sessions=None) -> pd.Series` —
    confirmed states on `spy.index` (or `sessions`), UNKNOWN where the
    detector has no label (G0 before `br.MIN_BARS`).
  - Unknown detector id → `ValueError`.

**Fixed rules (spec § Part 1 Detectors; one module constant each):**

| Id | Raw state for D, from s = the session before D | Known from |
|---|---|---|
| G1 | UP: C[s] > SMA50[s] and SMA20[s] > SMA20[s−5]; DOWN: both `<`; else NEUTRAL | 50 bars ≤ s |
| G2 | ratio = C[s] / running_peak[s]; DOWN: ratio ≤ 1 − 0.10; UP: ratio ≥ 1 − 0.05; else NEUTRAL | the first bar |
| G3 | DOWN: VIX[s] ≥ 25 and SMA50[s] < SMA50[s−5]; UP: VIX[s] < 20 and SMA50[s] > SMA50[s−5]; else NEUTRAL | 55 bars ≤ s and a ^VIX bar dated exactly s |
| G4 | UP: C[s] > SMA200[s] and SMA50[s] > SMA200[s]; DOWN: both `<`; else NEUTRAL | 200 bars ≤ s |

Every input NaN → UNKNOWN (pandas `rolling(n)` keeps NaN until n finite bars).
G2 compares the ratio to `1 - G2_DOWN` (exactly `0.9`) rather than `ratio - 1`
to `-0.10`, so a fall of exactly 10% is DOWN in floating point. G1–G4 confirm
with `states.confirm(raw)` (2 sessions, start UNKNOWN, an UNKNOWN raw resets at
once). G0 confirms the **episode key** with `states.confirm(keys,
bars=ep.CONFIRM_SESSIONS, start=UNKNOWN, unknown_resets=False)`, which is
`regime_episodes`' rule seen causally: the confirmed key at D is the key of
`ep.current_episode(days <= D)`. It is not the episode's `start`, which is
the run's first day, one session before the confirmation existed.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_general_detectors.py`

```python
"""v270 V270-6: general detectors G0-G4 on synthetic SPY/VIX frames."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research import regime_base_rates as rbr
from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep
from tests.regime.test_regime_base_rates import CODES, SEQ, _frames

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN


def _spy(closes, start="1995-01-02"):
    c = np.asarray(closes, dtype="float64")
    idx = pd.bdate_range(start, periods=len(c), name="Date")
    return pd.DataFrame({"Open": c, "High": c + 1.0, "Low": c - 1.0, "Close": c,
                         "Volume": 1e6}, index=idx)


def _vix(values, index):
    v = np.broadcast_to(np.asarray(values, dtype="float64"), (len(index),)).copy()
    return pd.DataFrame({"Open": v, "High": v, "Low": v, "Close": v, "Volume": 0.0},
                        index=index)


def test_constants_are_the_spec():
    assert gd.WINDOW_BARS == br.MIN_BARS + 40 == rbr.WINDOW_BARS
    assert (gd.SLOPE_LAG, gd.G1_TREND, gd.G1_FAST) == (5, 50, 20)
    assert (gd.G2_DOWN, gd.G2_UP) == (0.10, 0.05)
    assert (gd.G3_SMA, gd.G3_VIX_DOWN, gd.G3_VIX_UP) == (50, 25.0, 20.0)
    assert (gd.G4_FAST, gd.G4_SLOW) == (50, 200)
    assert gd.GENERAL_DETECTORS == ("G0", "G1", "G2", "G3", "G4")
    assert gd.GATED_GENERAL == ("G1", "G3", "G4")
    assert gd.HAS_UP == {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}


@pytest.mark.parametrize("with_vix", [True, False])
def test_g0_reproduces_v244_labels_and_episodes(with_vix):
    spy, vix = _frames(320)
    vix = vix if with_vix else None
    days = rbr.label_series(spy, vix)
    keys = gd.g0_keys(spy, vix)
    assert [ts.date() for ts in keys.index] == [d.session_date for d in days]
    assert list(keys) == [ep.episode_key(d.state, d.stress) for d in days]
    assert gd.g0_episodes(keys) == rbr.episodes(days)


def test_g0_keys_for_chosen_sessions():
    spy, vix = _frames(300)
    full = gd.g0_keys(spy, vix)
    pick = [spy.index[0], spy.index[250], spy.index[299]]
    got = gd.g0_keys(spy, vix, sessions=pick)
    assert list(got.index) == pick
    assert got.iloc[0] == ep.UNKNOWN_KEY
    assert list(got.iloc[1:]) == [full[spy.index[250]], full[spy.index[299]]]
    with pytest.raises(KeyError):
        gd.g0_keys(spy, vix, sessions=[pd.Timestamp("1980-01-02")])


def test_g0_state_mapping():
    assert [gd.g0_state(k) for k in (ep.BEAR_KEY, ep.CORRECTION_KEY, ep.CORRECTION_STRESS_KEY,
                                     ep.NORMAL_KEY, ep.UNKNOWN_KEY)] == [D, D, D, N, X]
    with pytest.raises(KeyError):
        gd.g0_state("SIDEWAYS")


def test_g0_confirmed_state_is_the_current_episode_as_of_each_day():
    idx = pd.bdate_range("2008-01-02", periods=len(SEQ))
    keys = pd.Series([ep.episode_key(*CODES[c]) for c in SEQ], index=idx, dtype=object)
    got = gd.confirmed("G0", keys)
    days = [(ts.date(), k) for ts, k in keys.items()]
    for i, ts in enumerate(idx):
        current = ep.current_episode(days[: i + 1])
        assert got[ts] == (X if current is None else gd.g0_state(current.key)), ts
    assert list(got.iloc[:2]) == [X, N]


def test_g1_is_unknown_until_fifty_bars_then_reads_the_trend():
    rising, falling, flat = (gd.g1_raw(_spy(c)) for c in (
        np.linspace(100, 200, 80), np.linspace(200, 100, 80), np.full(80, 100.0)))
    assert set(rising.iloc[:50]) == {X}
    assert (rising.iloc[50], falling.iloc[50], flat.iloc[50]) == (U, D, N)
    assert rising.index.equals(_spy(np.ones(80)).index)


def test_a_label_never_reads_its_own_session():
    spy = _spy(np.linspace(100, 200, 80))
    crashed = spy.copy()
    crashed.iloc[60, crashed.columns.get_loc("Close")] = 1.0
    for raw in (gd.g1_raw, gd.g2_raw, gd.g4_raw):
        a, b = raw(spy), raw(crashed)
        assert a.iloc[:61].equals(b.iloc[:61])
    assert gd.g1_raw(crashed).iloc[61] == D
    assert gd.g2_raw(crashed).iloc[61] == D


def test_g2_drawdown_boundaries_are_inclusive():
    raw = gd.g2_raw(_spy([100.0, 95.0, 90.0, 92.0, 96.0]))
    assert list(raw) == [X, U, U, D, N]


def test_g3_needs_the_vix_bar_dated_s():
    spy = _spy(np.linspace(200, 100, 70))
    assert gd.g3_raw(spy, _vix(30.0, spy.index)).iloc[55] == D
    assert gd.g3_raw(spy, _vix(30.0, spy.index)).iloc[54] == X
    assert gd.g3_raw(spy, _vix(25.0, spy.index)).iloc[60] == D
    assert gd.g3_raw(spy, _vix(22.0, spy.index)).iloc[60] == N
    up = _spy(np.linspace(100, 200, 70))
    assert gd.g3_raw(up, _vix(19.9, up.index)).iloc[60] == U
    assert gd.g3_raw(up, _vix(20.0, up.index)).iloc[60] == N
    holey = _vix(30.0, spy.index).drop(spy.index[59])
    got = gd.g3_raw(spy, holey)
    assert (got.iloc[60], got.iloc[61]) == (X, D)
    assert set(gd.g3_raw(spy, None)) == {X}


def test_g4_is_the_two_hundred_day_rule():
    rising, falling = gd.g4_raw(_spy(np.linspace(100, 200, 230))), \
        gd.g4_raw(_spy(np.linspace(200, 100, 230)))
    assert set(rising.iloc[:200]) == {X}
    assert (rising.iloc[200], falling.iloc[200]) == (U, D)


def test_g1_to_g4_confirm_over_two_sessions_and_unknown_resets():
    idx = pd.bdate_range("2000-01-03", periods=6)
    raw = pd.Series([X, U, U, D, X, U], index=idx, dtype=object)
    for det in ("G1", "G2", "G3", "G4"):
        assert list(gd.confirmed(det, raw)) == [X, X, U, U, X, X]


def test_general_states_cover_the_frame_and_selected_sessions():
    spy, vix = _frames(300)
    for det in gd.GENERAL_DETECTORS:
        got = gd.general_states(det, spy, vix)
        assert got.index.equals(spy.index)
        assert set(got) <= {U, D, N, X}
    g0 = gd.general_states("G0", spy, vix)
    assert set(g0.iloc[: br.MIN_BARS]) == {X}
    assert U not in set(g0)
    pick = list(spy.index[250:260])
    assert list(gd.general_states("G4", spy, vix, sessions=pick).index) == pick


def test_unknown_detector_is_refused():
    spy, vix = _frames(260)
    with pytest.raises(ValueError):
        gd.raw_labels("G9", spy, vix)
    with pytest.raises(ValueError):
        gd.confirmed("D0", pd.Series([], dtype=object))
```

Check the hand values before trusting them: in `test_g2_drawdown_boundaries_are_inclusive`
the peak stays 100 throughout (no 20% re-arm), so the labels for D = 1..4 read
s = 0..3 with ratios 1.00, 0.95, 0.90, 0.92. In `test_a_label_never_reads_its_own_session`
a close of 1.0 at s = 60 puts C under SMA50 and drags SMA20[60] below SMA20[55] (G1
DOWN) and the ratio near 0.006 (G2 DOWN). If V270-3's `running_peak` returns
NaN at bar 0 rather than the first close, the G2 test's first two expected labels
are `X, X`. Fix the expectation, not the rule.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_detectors.py`
Expected: FAIL with `ImportError: cannot import name 'general_detectors'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/general_detectors.py`**

```python
"""v270 general (SPY daily) trend detectors G0-G4 (spec Part 1 § Detectors).

Each label for session D reads bars <= s, s = the session before D. G0 is
v239's bear_regime.classify windowed exactly as v244's study windows it
(scripts/research/regime_base_rates.py:_label_at) and confirmed with
regime_episodes' 2-session rule. G1-G4 are vectorised: indicators on the
whole frame, then shift(1) so the value at D is the value at s. Never imports
a truth module."""
from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import peaks, states
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep

WINDOW_BARS = br.MIN_BARS + 40
SLOPE_LAG = 5
G1_TREND, G1_FAST = 50, 20
G2_DOWN, G2_UP = 0.10, 0.05
G3_SMA, G3_VIX_DOWN, G3_VIX_UP = 50, 25.0, 20.0
G4_FAST, G4_SLOW = 50, 200
GENERAL_DETECTORS = ("G0", "G1", "G2", "G3", "G4")
GATED_GENERAL = ("G1", "G3", "G4")
HAS_UP = {"G0": False, "G1": True, "G2": True, "G3": True, "G4": True}
_G0_STATE = {ep.BEAR_KEY: states.DOWN, ep.CORRECTION_KEY: states.DOWN,
             ep.CORRECTION_STRESS_KEY: states.DOWN, ep.NORMAL_KEY: states.NEUTRAL,
             ep.UNKNOWN_KEY: states.UNKNOWN}
```

Then, in this order (each function well under complexity 15):

- `_g0_day(spy, vix, i) -> br.RegimeDay`: the body of `rbr._label_at`
  (`lo = max(0, i - WINDOW_BARS)`, `br.classify(spy.iloc[lo:i], None if vix is
  None else vix.loc[first:s], last_session=s.date(), session_date=spy.index[i].date(),
  spy_provider="yfinance", vix_provider="yfinance")`). It is restated here
  because `swingbot/` never imports `scripts/`. The parity test pins it to v244.
- `_positions(index, sessions) -> np.ndarray`: `index.get_indexer(pd.DatetimeIndex(sessions))`;
  any `-1` raises `KeyError(f"not a session of the frame: {missing}")`.
- `g0_keys`: positions = `np.arange(br.MIN_BARS, len(spy))` or `_positions`;
  key `ep.UNKNOWN_KEY` at position 0, else `ep.episode_key(day.state, day.stress)`;
  `pd.Series(keys, index=spy.index[pos], dtype=object, name="G0")`.
- `g0_state(key) -> _G0_STATE[key]`; `g0_states(keys) -> keys.map(g0_state).astype(object)`.
- `g0_episodes(keys) -> ep.confirmed_episodes([(ts.date(), k) for ts, k in keys.items()])`.
- `_at_s(series: pd.Series) -> pd.Series`: `series.astype("float64").shift(1)`.
- `_three_state(up, down, known) -> pd.Series`:

```python
def _three_state(up: pd.Series, down: pd.Series, known: pd.Series) -> pd.Series:
    out = np.select([~known.to_numpy(), up.to_numpy(), down.to_numpy()],
                    [states.UNKNOWN, states.UP, states.DOWN], default=states.NEUTRAL)
    return pd.Series(out, index=up.index, dtype=object)
```

- `_close(spy) -> pd.Series`: `pd.to_numeric(spy["Close"], errors="coerce")`.
- `g1_raw(spy)`: `c = _close(spy)`; `trend = c.rolling(G1_TREND).mean()`,
  `fast = c.rolling(G1_FAST).mean()`, `lag = fast.shift(SLOPE_LAG)`; take each
  through `_at_s`; `known` = all four `notna()`; `up = (c > trend) & (fast > lag)`,
  `down` mirrored; `_three_state(...)`.
- `g2_raw(spy)`: `c = _close(spy)`; `ratio = _at_s(c / peaks.running_peak(c))`;
  `up = ratio >= 1 - G2_UP`, `down = ratio <= 1 - G2_DOWN`, `known = ratio.notna()`.
- `_vix_at(spy, vix) -> pd.Series`: NaN series on `spy.index` when `vix is None`;
  else `vix["Close"]` as float, de-duplicated `keep="last"`, `.reindex(spy.index)`.
  This matches on the exact date and never forward-fills.
- `g3_raw(spy, vix)`: `sma = _close(spy).rolling(G3_SMA).mean()`,
  `lag = sma.shift(SLOPE_LAG)`, `v = _vix_at(spy, vix)`; all three via `_at_s`;
  `down = (v >= G3_VIX_DOWN) & (sma < lag)`, `up = (v < G3_VIX_UP) & (sma > lag)`.
- `g4_raw(spy)`: SMA50 and SMA200 of the close, `up = (c > slow) & (fast > slow)`,
  `down` mirrored, all via `_at_s`.
- The dispatch reads module globals at call time, so V270-9 can monkeypatch a
  leaky `g1_raw` in:

```python
_RAW: dict[str, Callable[[pd.DataFrame, pd.DataFrame | None], pd.Series]] = {
    "G1": lambda spy, vix: g1_raw(spy), "G2": lambda spy, vix: g2_raw(spy),
    "G3": lambda spy, vix: g3_raw(spy, vix), "G4": lambda spy, vix: g4_raw(spy)}


def _check(detector: str) -> None:
    if detector not in GENERAL_DETECTORS:
        raise ValueError(f"unknown general detector {detector!r}; one of {GENERAL_DETECTORS}")
```

- `raw_labels`: `_check`; G0 → `g0_keys(...)`; else `_RAW[detector](spy, vix).rename(detector)`,
  then `.loc[pd.DatetimeIndex(sessions)]` when `sessions` is given.
- `confirmed`: `_check`; G0 → `g0_states(pd.Series(states.confirm(list(raw),
  bars=ep.CONFIRM_SESSIONS, start=states.UNKNOWN, unknown_resets=False),
  index=raw.index, dtype=object))`; G1–G4 → `pd.Series(states.confirm(list(raw)),
  index=raw.index, dtype=object)`; both `.rename(detector)`.
- `general_states`: `confirmed(detector, raw_labels(...))`, then
  `.reindex(spy.index if sessions is None else pd.DatetimeIndex(sessions), fill_value=states.UNKNOWN)`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_general_detectors.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/general_detectors.py tests/trend_audit/test_general_detectors.py
git commit -m "feat(v270): general detectors G0 adapter and G1-G4"
```

### Task V270-7: Intraday D0: vectorised v259 adapter and its `classify` parity check

**Model:** opus — bar-for-bar parity with `intraday_trend.classify` across windows, gaps and early closes is easy to get subtly wrong

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/intraday_detectors.py`
- Create: `tests/trend_audit/test_intraday_d0.py`

**Interfaces:**
- Consumes: `states.confirm_by_session`, `states.state_before`, `states.*` (V270-1);
  `sessions.AuditSession` (`day`, `open`, `close`, `bars`, `half`),
  `sessions.bar_counts`, `sessions.audit_sessions`, `sessions.session_bars`
  (V270-2; `session_bars` output = OHLCV + `session` (a `date`) + `bar_no`,
  naive bar-start index, sorted); `it.bar_table`, `it.classify`,
  `it.session_hours`, `it.OHLCV`, `it.INTERVAL`, `it.HISTORY_SESSIONS` (10),
  `it.MIN_HISTORY_BARS` (63), `it.OPENING_BARS` (2), `it.STALE_MINUTES` (30).
- Produces (V270-8 and V270-9 build on them; Part 4 calls `d0_parity`):
  - `PARITY_FROM = date(2018, 1, 1)`, `PARITY_MARGIN = timedelta(days=40)`
  - `session_vwap(bars: pd.DataFrame) -> pd.Series` — cumulative typical-price
    VWAP per session, NaN while the session's volume is still 0.
  - `_states_from_raw(raw: pd.Series, bars: pd.DataFrame) -> pd.Series` —
    `states.state_before(states.confirm_by_session(raw, bars["session"]), bars["session"], first=states.NEUTRAL)`.
  - `_in_session_position(bars) -> pd.Series` — `bars.groupby("session", sort=False).cumcount()`.
  - `d0_states(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series` (name `"D0"`).
  - `d0_parity(bars_rth: pd.DataFrame, bars: pd.DataFrame, sessions: Sequence[AuditSession], sample: Sequence[AuditSession]) -> list[str]`.

**What `classify(now_et=t)` reads, and how D0 reproduces it without calling it per bar:**

1. *Window.* `usable_bars` keeps the last 10 sessions **present** among bars
   closed by t, and `bar_table` runs `ewm(adjust=False)` from that window's
   first bar. For any t after session k's first bar the window is sessions
   k−9..k. D0 therefore calls `it.bar_table` once per session k on the OHLCV
   bars of sessions k−9..k (present sessions, in order) and keeps session k's
   `raw` column. EMAs are causal, so raw at bar j is the same as `classify` sees
   at any later t. One EMA over the whole history is **not** equal: the start
   differs and a near-tie could flip.
2. *Confirmed state.* `_confirmed` replays `_changes` over today's closed raws,
   so the state at bar j is the state confirmed after bar j−1, starting NEUTRAL:
   `_states_from_raw(raw, bars)`.
3. *Stale (UNKNOWN).* With j = 0 (no bar of today has closed) it is stale when
   `t >= open + OPENING_BARS × INTERVAL`. With j > 0 it is stale when
   `t − (start of bar j−1 + INTERVAL) > STALE_MINUTES`. `open` is the
   `AuditSession.open` of the bar's session.
4. *Short history (UNKNOWN).* Closed bars in the window: for j = 0, the bars of
   the 10 sessions before k; for j > 0, the bars of the 9 sessions before k plus
   j. UNKNOWN when that count is `< it.MIN_HISTORY_BARS`.

`d0_states` never calls `session_hours`, so it is valid before 2018 (the audit
sessions carry the right close). `d0_parity` calls `classify`, which needs
`session_hours`, so it refuses any sample day before `PARITY_FROM`. Before each
sample day it slices `bars_rth` from `day − PARITY_MARGIN` to the session close.
Ten sessions fit in 40 calendar days unless the store has a hole that long; a
hole would show as a mismatch, which stops the audit and is the safe failure.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_intraday_d0.py`

The fixture lives here; V270-8 and V270-9 import it.

```python
"""v270 V270-7: D0 equals intraday_trend.classify at every bar."""
from __future__ import annotations

import dataclasses
import math
from datetime import date, datetime, time

import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import EARLY, TODAY, day_bars, history

X = states.UNKNOWN
GAP_DAY = date(2026, 11, 20)        # its first three bars (09:30-10:00) are missing
LAST_BASE = date(2026, 11, 24)


def wave(s, b):
    return 100.0 + 2.0 * math.sin((s * 26 + b) / 7.0)


def intraday_fixture():
    """(bars_rth, sessions, bars): 12 full sessions to 2026-11-24, TODAY with
    11:00-11:30 missing, and the EARLY half day (14 bars, 13:00 close)."""
    raw = pd.concat([history(12, LAST_BASE, wave),
                     day_bars(TODAY, [wave(12, b) for b in range(26)]),
                     day_bars(EARLY, [wave(13, b) for b in range(14)])])
    drop = [datetime.combine(TODAY, time(11, m)) for m in (0, 15, 30)]
    drop += [datetime.combine(GAP_DAY, time(9, 30)) + i * it.INTERVAL for i in range(3)]
    raw = raw.drop(pd.DatetimeIndex(drop))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return raw, sessions, tas.session_bars(raw, sessions)


def test_constants():
    assert idet.PARITY_FROM == date(2018, 1, 1)
    assert idet.PARITY_MARGIN.days == 40


def test_session_vwap_equals_bar_table_and_is_nan_without_volume():
    _, _, bars = intraday_fixture()
    want = it.bar_table(bars[list(it.OHLCV)])["vwap"]
    pd.testing.assert_series_equal(idet.session_vwap(bars), want, check_names=False)
    quiet = bars.copy()
    quiet.loc[quiet["session"] == TODAY, "Volume"] = 0.0
    assert idet.session_vwap(quiet)[quiet["session"] == TODAY].isna().all()


def test_d0_equals_classify_at_every_bar_of_every_session():
    raw, sessions, bars = intraday_fixture()
    assert len(sessions) == 14
    assert idet.d0_parity(raw, bars, sessions, sessions) == []


def test_d0_unknowns_are_classify_stale_and_short_history():
    _, sessions, bars = intraday_fixture()
    got = idet.d0_states(bars, sessions)
    assert got.index.equals(bars.index) and got.name == "D0"
    assert got[datetime.combine(TODAY, time(11, 45))] == X              # 45 min since the last close
    assert got[datetime.combine(TODAY, time(10, 45))] != X
    assert got[datetime.combine(GAP_DAY, time(10, 15))] == X            # no bar of today by 10:00
    third = bars.index[bars["session"] == sessions[2].day]
    assert got[third[10]] == X and got[third[11]] != X                  # 52 + 11 = 63 closed bars
    assert set(got[bars["session"] == sessions[0].day]) == {X}


def test_a_session_opens_neutral_and_the_half_day_ends_at_13_00():
    _, sessions, bars = intraday_fixture()
    got = idet.d0_states(bars, sessions)
    early = got[bars["session"] == EARLY]
    assert len(early) == 14 and early.index[-1] == datetime.combine(EARLY, time(12, 45))
    assert early.iloc[0] == states.NEUTRAL


def test_parity_reports_a_mismatch(monkeypatch):
    raw, sessions, bars = intraday_fixture()
    monkeypatch.setattr(idet, "_d0_raw", lambda b: pd.Series(states.UP, index=b.index, dtype=object))
    out = idet.d0_parity(raw, bars, sessions, sessions[-2:])
    assert out and out[0].startswith(f"{TODAY:%Y-%m-%d} ")
    assert "d0 UP != classify" in out[0]


def test_parity_refuses_a_day_before_2018():
    raw, sessions, bars = intraday_fixture()
    old = dataclasses.replace(sessions[0], day=date(2017, 6, 1))
    with pytest.raises(ValueError, match="2018"):
        idet.d0_parity(raw, bars, sessions, [old])


def test_no_bars_and_unknown_sessions():
    _, sessions, bars = intraday_fixture()
    empty = idet.d0_states(bars.iloc[:0], sessions)
    assert empty.empty and empty.dtype == object
    with pytest.raises(ValueError, match="session"):
        idet.d0_states(bars, [s for s in sessions if s.day != TODAY])
```

`test_parity_reports_a_mismatch` uses an all-UP raw. D0 then reads UP from
bar 2 of every known session, while `classify`'s raw keeps the two opening bars
NEUTRAL. So the first mismatch is at TODAY's 10:00 bar. (`sessions[-2:]` are
TODAY and EARLY; TODAY comes first.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_d0.py`
Expected: FAIL with `ImportError: cannot import name 'intraday_detectors'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/intraday_detectors.py`**

```python
"""v270 intraday (SPY 15-minute) trend detectors (spec Part 2 § Detectors).

Input `bars` is sessions.session_bars output: naive America/New_York bar-start
index, sorted, OHLCV + `session` (date). A state at bar t is the state known at
t's start (bars closed by t, never bar t). D0 reproduces v259's
intraday_trend.classify vectorised; d0_parity proves it on 2018+ sessions.
Never imports a truth module."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import states
from swingbot.core.backtesting.trend_audit.sessions import AuditSession
from swingbot.core.market import intraday_trend as it

PARITY_FROM = date(2018, 1, 1)
PARITY_MARGIN = timedelta(days=40)
_STALE = timedelta(minutes=it.STALE_MINUTES)


def session_vwap(bars: pd.DataFrame) -> pd.Series:
    key = bars["session"].to_numpy()
    typical = (bars["High"] + bars["Low"] + bars["Close"]) / 3.0
    cum_pv = (typical * bars["Volume"]).groupby(key).cumsum()
    cum_v = bars["Volume"].groupby(key).cumsum()
    return (cum_pv / cum_v.where(cum_v > 0)).astype("float64")


def _d0_raw(bars: pd.DataFrame) -> pd.Series:
    """v259 raw per bar, EMAs over the 10 present sessions ending at its own."""
    frames = {day: g[list(it.OHLCV)] for day, g in bars.groupby("session", sort=False)}
    days, parts = list(frames), []
    for k, day in enumerate(days):
        lo = max(0, k - it.HISTORY_SESSIONS + 1)
        table = it.bar_table(pd.concat([frames[d] for d in days[lo:k + 1]]))
        parts.append(table.loc[frames[day].index, "raw"])
    return pd.concat(parts).reindex(bars.index).astype(object)
```

Then:

- `_states_from_raw(raw, bars)` and `_in_session_position(bars)` as in Interfaces.
- `_short_history(bars) -> np.ndarray`: `counts = bars.groupby("session", sort=False).size()`;
  `ten = counts.rolling(it.HISTORY_SESSIONS, min_periods=1).sum().shift(1, fill_value=0)`,
  `nine = counts.rolling(it.HISTORY_SESSIONS - 1, min_periods=1).sum().shift(1, fill_value=0)`;
  `pos = _in_session_position(bars)`;
  `available = np.where(pos == 0, bars["session"].map(ten), bars["session"].map(nine) + pos)`;
  return `available < it.MIN_HISTORY_BARS`.
- `_opens(bars, sessions) -> pd.Series`: `bars["session"].map({s.day: s.open for s in sessions})`.
  Any NaN raises `ValueError(f"bars hold a session missing from sessions: {day}")`.
  Return `pd.to_datetime(...)`.
- `_stale(bars, sessions) -> np.ndarray`:

```python
def _stale(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> np.ndarray:
    starts = pd.Series(bars.index, index=bars.index)
    prev_close = starts.groupby(bars["session"].to_numpy()).shift(1) + it.INTERVAL
    first = prev_close.isna()
    late_open = starts >= _opens(bars, sessions) + it.OPENING_BARS * it.INTERVAL
    gap = (starts - prev_close) > _STALE
    return np.asarray((first & late_open) | (~first & gap))
```

- `d0_states(bars, sessions)`: empty `bars` → `pd.Series([], index=bars.index, dtype=object, name="D0")`;
  else `before = _states_from_raw(_d0_raw(bars), bars)`,
  `unknown = _stale(bars, sessions) | _short_history(bars)`,
  `pd.Series(np.where(unknown, states.UNKNOWN, before), index=bars.index, dtype=object, name="D0")`.
  `_d0_raw` is looked up as a module global so the mismatch test can replace it.
- `d0_parity`: refuse first, then compare:

```python
def d0_parity(bars_rth, bars, sessions, sample) -> list[str]:
    early = [s.day.isoformat() for s in sample if s.day < PARITY_FROM]
    if early:
        raise ValueError(f"classify needs session_hours, valid from 2018 only; sample holds {early}")
    got = d0_states(bars, sessions)
    return [line for s in sample for line in _parity_day(bars_rth, bars, got, s)]


def _parity_day(bars_rth, bars, got, s: AuditSession) -> list[str]:
    hours = it.session_hours(s.day)
    window = bars_rth.loc[pd.Timestamp(s.day - PARITY_MARGIN):pd.Timestamp(s.close)]
    out = []
    for t in bars.index[bars["session"] == s.day]:
        want = it.classify(window, now_et=t.to_pydatetime(), session=hours).state
        if got[t] != want:
            out.append(f"{t:%Y-%m-%d %H:%M}: d0 {got[t]} != classify {want}")
    return out
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_d0.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

If `test_d0_equals_classify_at_every_bar_of_every_session` fails, read the first
message. Do not loosen the comparison: the four rules above are `classify`'s
whole behaviour inside a session. A mismatch means the adapter misreads one of
them.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/intraday_detectors.py tests/trend_audit/test_intraday_d0.py
git commit -m "feat(v270): vectorised D0 adapter with classify parity check"
```

### Task V270-8: Intraday D1–D3

**Model:** opus — three fixed rules whose session-start and opening-window edges decide the lag metric and must stay causal

**Files:**
- Modify: `swingbot/core/backtesting/trend_audit/intraday_detectors.py` (created by V270-7)
- Create: `tests/trend_audit/test_intraday_d123.py`

**Interfaces:**
- Consumes: `session_vwap`, `_states_from_raw`, `_in_session_position`,
  `_opens`, `d0_states` (V270-7); `it._raw_states(table)` (v259 rule 6:
  needs columns `Close`, `vwap`, `ema_fast`, `ema_slow`, `bar_no`; the first
  `it.OPENING_BARS` positions read NEUTRAL); `it.EMA_FAST`, `it.EMA_SLOW`,
  `it.INTERVAL`; `intraday_fixture` and `GAP_DAY` from
  `tests/trend_audit/test_intraday_d0.py`.
- Produces (V270-9 and Part 4 call them):
  - `D2_BAND = 0.25`; `OPENING_BARS = 2` (the opening range, 09:30–10:00, and
    the D1/D3 UNKNOWN window; asserted equal to `it.OPENING_BARS`).
  - `d1_states`, `d2_states`, `d3_states(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series`
    (names `"D1"`, `"D2"`, `"D3"`, index = `bars.index`).
  - `INTRADAY_DETECTORS = ("D0", "D1", "D2", "D3")`, `GATED_INTRADAY = ("D1", "D2", "D3")`.
  - `intraday_states(detector: str, bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series`
    (unknown id → `ValueError`).

**Fixed rules (spec § Part 2 Detectors).** Every raw value at bar j reads bars
≤ j of its own session. Every state at bar t is `_states_from_raw` (the state
confirmed after bar t−1, 2-bar confirm, NEUTRAL at each session's start). None
of D1–D3 has a stale or short-history rule: a missing bar is simply absent,
and the next bar's state comes from the last bar that exists.

| Id | Raw at bar j | UNKNOWN |
|---|---|---|
| D1 | `it._raw_states` on a table whose `ema_fast` / `ema_slow` are `ewm(span=9 / 21, adjust=True).mean()` of the close **grouped by session** (restarted every open). `vwap` = `session_vwap`, `bar_no` = `_in_session_position`. Only the EMAs differ from D0 | bars starting before `open + OPENING_BARS × INTERVAL` (09:30, 09:45) |
| D2 | `rng` = session cummax(High) − cummin(Low) through j; UP: `close > vwap + D2_BAND × rng`; DOWN: `close < vwap − D2_BAND × rng`; NEUTRAL when `vwap` is NaN (no volume yet) or `rng == 0` | never |
| D3 | opening range = max(High) / min(Low) of the session's bars starting before `open + 30 min`. NaN when none exist, which reads NEUTRAL. UP: bar j starts at or after 10:00 and `close > range high` and `close > vwap`; DOWN in mirror; else NEUTRAL. The condition is read per bar, with no latch | bars starting before 10:00 |

D3's range takes a per-session `transform` over the opening bars only.
Every non-opening bar starts after all of them, so no bar reads a later bar.
The opening bars themselves are UNKNOWN in state and NEUTRAL in raw.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_intraday_d123.py`

```python
"""v270 V270-8: intraday detectors D1-D3 and the dispatch."""
from __future__ import annotations

from datetime import date, datetime, time

import numpy as np
import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import TODAY, day_bars
from tests.trend_audit.test_intraday_d0 import GAP_DAY, intraday_fixture

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
YESTERDAY = date(2026, 11, 24)


def build(*frames):
    raw = pd.concat(frames)
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return tas.session_bars(raw, sessions), sessions


def at(hh, mm, day=TODAY):
    return datetime.combine(day, time(hh, mm))


def test_constants_and_registry():
    assert idet.D2_BAND == 0.25
    assert idet.OPENING_BARS == 2 == it.OPENING_BARS
    assert idet.INTRADAY_DETECTORS == ("D0", "D1", "D2", "D3")
    assert idet.GATED_INTRADAY == ("D1", "D2", "D3")


def test_d1_confirms_a_steady_rise_at_10_30_and_is_unknown_before_10_00():
    bars, sessions = build(day_bars(TODAY, [100, 100, 100.5, 101, 101.5, 102]))
    got = idet.d1_states(bars, sessions)
    assert [got[at(9, 30)], got[at(9, 45)], got[at(10, 0)], got[at(10, 30)]] == [X, X, N, U]
    assert got.name == "D1"


def test_d1_carries_nothing_over_from_the_previous_session():
    today = day_bars(TODAY, [100, 100, 100.5, 101, 101.5, 102, 101.8, 101.5])
    falling = day_bars(YESTERDAY, list(np.linspace(130, 100, 26)))
    alone = idet.d1_states(*build(today))
    after = idet.d1_states(*build(falling, today))
    assert after[after.index.date == TODAY].equals(alone)
    d0 = idet.d0_states(*build(falling, today))
    assert set(d0) == {X}                      # D0 still lacks history; D1 never needs it


def test_d2_band_up_and_down():
    up_bars, up_s = build(day_bars(TODAY, [100, 100, 100, 104, 104, 104]))
    dn_bars, dn_s = build(day_bars(TODAY, [100, 100, 100, 96, 96, 96]))
    up, down = idet.d2_states(up_bars, up_s), idet.d2_states(dn_bars, dn_s)
    assert (up[at(10, 30)], up[at(10, 45)]) == (N, U)
    assert (down[at(10, 30)], down[at(10, 45)]) == (N, D)


def test_d2_is_neutral_without_volume_or_range():
    flat, flat_s = build(day_bars(TODAY, [100.0] * 8, spread=0.0))
    quiet, quiet_s = build(day_bars(TODAY, [100, 100, 100, 104, 104, 104], volume=0.0))
    assert set(idet.d2_states(flat, flat_s)) == {N}
    assert set(idet.d2_states(quiet, quiet_s)) == {N}


def test_d3_breaks_the_opening_range_only_above_vwap():
    bars, sessions = build(day_bars(TODAY, [100, 100, 101, 101.2, 101.4, 101.6]))
    got = idet.d3_states(bars, sessions)
    assert [got[at(9, 30)], got[at(9, 45)], got[at(10, 0)], got[at(10, 30)]] == [X, X, N, U]
    heavy, heavy_s = build(day_bars(TODAY, [100, 100, 103, 103, 100.8, 100.8, 100.8],
                                    volume=[1000, 1000, 5000, 5000, 1000, 1000, 1000]))
    got = idet.d3_states(heavy, heavy_s)
    assert (got[at(10, 30)], got[at(11, 0)]) == (U, N)     # 100.8 > range high 100.5, < VWAP


def test_d3_without_opening_bars_reads_neutral():
    bars, sessions = build(day_bars(TODAY, list(np.linspace(100, 104, 8)), start=time(10, 0)))
    assert set(idet.d3_states(bars, sessions)) == {N}


def test_d1_to_d3_survive_gaps_and_the_half_day():
    _, sessions, bars = intraday_fixture()
    opening = pd.Series(bars.index.time, index=bars.index) < time(10, 0)
    for det in idet.GATED_INTRADAY:
        got = idet.intraday_states(det, bars, sessions)
        assert got.index.equals(bars.index) and got.name == det
        assert set(got[~opening]) <= {U, D, N}
        assert got[at(11, 45)] != X and got[datetime.combine(GAP_DAY, time(10, 15))] != X


def test_dispatch_matches_the_functions_and_refuses_unknown_ids():
    _, sessions, bars = intraday_fixture()
    for det, fn in zip(idet.INTRADAY_DETECTORS,
                       (idet.d0_states, idet.d1_states, idet.d2_states, idet.d3_states)):
        assert idet.intraday_states(det, bars, sessions).equals(fn(bars, sessions))
    with pytest.raises(ValueError):
        idet.intraday_states("G1", bars, sessions)
```

Hand values: in the D2 up case at bar 3 (10:15) the range is 104.5 − 99.5 = 5 and
VWAP = (3 × 100 + 104) / 4 = 101 (typical = close because High and Low straddle
it), so the threshold is 102.25. At bar 4 the threshold is 101.6 + 1.25 = 102.85.
Both raws are UP, confirmed after bar 4, so the state at 10:45 is UP. In the D3
heavy case, VWAP after bar 4 is 1 330 800 / 13 000 ≈ 102.37, above 100.8. Bars 4
and 5 read NEUTRAL, which confirms NEUTRAL after 10:45: the state at 11:00 is N.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_d123.py`
Expected: FAIL with `AttributeError: module ... has no attribute 'D2_BAND'`.

- [ ] **Step 3: Add D1–D3 and the dispatch to `intraday_detectors.py`**

```python
D2_BAND = 0.25
OPENING_BARS = 2
INTRADAY_DETECTORS = ("D0", "D1", "D2", "D3")
GATED_INTRADAY = ("D1", "D2", "D3")


def _opening(bars: pd.DataFrame, sessions: Sequence[AuditSession]) -> pd.Series:
    """True for bars starting before open + OPENING_BARS bars (09:30, 09:45)."""
    starts = pd.Series(bars.index, index=bars.index)
    return starts < _opens(bars, sessions) + OPENING_BARS * it.INTERVAL


def _named(values, bars: pd.DataFrame, name: str) -> pd.Series:
    return pd.Series(np.asarray(values, dtype=object), index=bars.index, dtype=object, name=name)


def _select(up: pd.Series, down: pd.Series) -> pd.Series:
    return pd.Series(np.select([up.to_numpy(), down.to_numpy()], [states.UP, states.DOWN],
                               default=states.NEUTRAL), index=up.index, dtype=object)
```

- `_session_ema(close, key, span) -> pd.Series`:
  `close.groupby(key).transform(lambda c: c.ewm(span=span, adjust=True).mean())`.
- `d1_states(bars, sessions)`: empty → empty `"D1"` series; `key = bars["session"].to_numpy()`,
  `close = bars["Close"].astype("float64")`; build the table with
  `Close`, `vwap = session_vwap(bars)`, `ema_fast = _session_ema(close, key, it.EMA_FAST)`,
  `ema_slow = _session_ema(close, key, it.EMA_SLOW)`, `bar_no = _in_session_position(bars)`;
  `before = _states_from_raw(it._raw_states(table), bars)`;
  `_named(np.where(_opening(bars, sessions), states.UNKNOWN, before), bars, "D1")`.
  `it._raw_states` is private, and it is used on purpose: D1 must be D0's rule
  with only the EMAs changed. A copy could drift from v259.
- `d2_states(bars, sessions)`: `vwap = session_vwap(bars)`;
  `rng = bars["High"].groupby(key).cummax() - bars["Low"].groupby(key).cummin()`;
  `ok = vwap.notna() & (rng > 0)`; `up = ok & (close > vwap + D2_BAND * rng)`,
  `down = ok & (close < vwap - D2_BAND * rng)`;
  `_named(_states_from_raw(_select(up, down), bars), bars, "D2")`.
  `sessions` is unused but kept so all four share one signature.
- `d3_states(bars, sessions)`: `opening = _opening(bars, sessions)`;
  `high = bars["High"].where(opening).groupby(key).transform("max")`,
  `low = bars["Low"].where(opening).groupby(key).transform("min")`;
  `up = ~opening & (close > high) & (close > vwap)`, `down` mirrored with `low`;
  `before = _states_from_raw(_select(up, down), bars)`;
  `_named(np.where(opening, states.UNKNOWN, before), bars, "D3")`.
- Each of D1–D3 returns an empty named series for empty `bars`, as D0 does.
- Dispatch, looked up at call time so V270-9 can monkeypatch a leaky detector:

```python
_STATES = {"D0": lambda b, s: d0_states(b, s), "D1": lambda b, s: d1_states(b, s),
           "D2": lambda b, s: d2_states(b, s), "D3": lambda b, s: d3_states(b, s)}


def intraday_states(detector: str, bars: pd.DataFrame,
                    sessions: Sequence[AuditSession]) -> pd.Series:
    if detector not in _STATES:
        raise ValueError(f"unknown intraday detector {detector!r}; one of {INTRADAY_DETECTORS}")
    return _STATES[detector](bars, sessions)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_d123.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/testrun.py file tests/trend_audit/test_intraday_d0.py`
Expected: PASS (D0 unchanged).
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/intraday_detectors.py tests/trend_audit/test_intraday_d123.py
git commit -m "feat(v270): intraday detectors D1-D3 and dispatch"
```

### Task V270-9: No-lookahead perturbation harness for all nine detectors

**Model:** opus — the harness is the audit's lookahead guard; a harness that cannot fail would pass every leaky detector

**Files:**
- Create: `swingbot/core/backtesting/trend_audit/lookahead.py`
- Create: `tests/trend_audit/test_lookahead.py`

**Interfaces:**
- Consumes: `gd.GENERAL_DETECTORS`, `gd.WINDOW_BARS`, `gd.raw_labels`,
  `gd.confirmed`, `gd.g1_raw` (V270-6); `idet.INTRADAY_DETECTORS`,
  `idet.intraday_states`, `idet._STATES` (V270-7/8); `sessions.AuditSession`
  (V270-2); `it.HISTORY_SESSIONS`, `it.INTERVAL`.
- Produces (Part 4's `stage0` runs them on the real frames, V270-14 and V270-17):
  - `NOISE_SEED = 42`, `NOISE_SIGMA = 0.05`, `CONTEXT_SESSIONS = it.HISTORY_SESSIONS + 1`
  - `noise_after(frame: pd.DataFrame, cut: pd.Timestamp, *, inclusive: bool, seed: int = NOISE_SEED) -> pd.DataFrame`
  - `general_cuts(index: pd.DatetimeIndex, n: int = 12, *, seed: int = NOISE_SEED) -> list[pd.Timestamp]`
  - `intraday_cuts(sessions: Sequence[AuditSession], n: int = 12, *, seed: int = NOISE_SEED) -> list[pd.Timestamp]`
  - `general_failures(detector: str, spy: pd.DataFrame, vix: pd.DataFrame | None, cuts: Sequence[pd.Timestamp], *, lookback: int = 30, seed: int = NOISE_SEED) -> list[str]`
  - `intraday_failures(detector: str, bars: pd.DataFrame, sessions: Sequence[AuditSession], cuts: Sequence[pd.Timestamp], *, seed: int = NOISE_SEED) -> list[str]`
  - An empty list means the detector passed; each string names the detector,
    the cut, the label that changed and both values.

**Rules (spec § Stage 0 check 3):**

- *Noise.* `noise_after` replaces the price and volume columns of every row
  after `cut` (`inclusive=True`: at or after) and leaves every other row and
  every other column (`session`, `bar_no`) untouched. The base is the median
  `Close` of the untouched rows (100.0 when none). Close and Open =
  `base × exp(N(0, NOISE_SIGMA))`; High = max(Open, Close) × (1 + |N(0, 0.01)|),
  Low = min(Open, Close) × (1 − |N(0, 0.01)|); Volume = integers in
  [0, 2 000 000), zeros included, so zero-volume VWAP paths run too. The
  generator is `np.random.default_rng(seed)`; VIX uses `seed + 1`.
- *General.* Both harnesses noise **inclusively**: a label for D reads bars
  `<= s`, so even D = cut must not move. For each cut,
  the window is the `lookback` sessions ending at the cut. On the original
  and the noised frames it compares `gd.raw_labels(..., sessions=window)` and
  `gd.confirmed` over that window. G0 then runs `classify` on 30 sessions, not
  the whole history.
- *Intraday.* For each cut it keeps the sessions from `CONTEXT_SESSIONS` before
  the cut's session to the one after it. That is enough history for D0's
  window, and both sides read the same slice. It noises that slice inclusively
  and compares `idet.intraday_states` at every bar starting at or before the cut.
- *Cuts.* `general_cuts` draws `n` distinct positions from
  `[gd.WINDOW_BARS, len(index))`, sorted, and raises `ValueError` when fewer exist.
  `intraday_cuts` draws `n` distinct sessions from
  `sessions[it.HISTORY_SESSIONS:]`, sorted, and raises `ValueError` when fewer
  exist. Even-numbered picks cut at the session open. Odd-numbered picks cut
  mid-session at `open + k × INTERVAL`, `k` drawn from `[1, bars)` (the open when
  `bars < 2`). Half the cuts therefore fall mid-session.

- [ ] **Step 1: Write the failing tests** in `tests/trend_audit/test_lookahead.py`

```python
"""v270 V270-9: noise after a cut never moves a label at or before it."""
from __future__ import annotations

import ast
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import lookahead as la
from swingbot.core.backtesting.trend_audit import sessions as tas
from swingbot.core.backtesting.trend_audit import states
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import history
from tests.regime.test_regime_base_rates import _frames
from tests.trend_audit.test_intraday_d0 import intraday_fixture

U, D = states.UP, states.DOWN
PKG = Path(gd.__file__).parent


def test_constants():
    assert (la.NOISE_SEED, la.NOISE_SIGMA) == (42, 0.05)
    assert la.CONTEXT_SESSIONS == it.HISTORY_SESSIONS + 1


def test_noise_keeps_the_past_and_other_columns_and_is_seeded():
    _, _, bars = intraday_fixture()
    cut = bars.index[100]
    after = la.noise_after(bars, cut, inclusive=False)
    pd.testing.assert_frame_equal(after.iloc[:101], bars.iloc[:101])
    assert (after["Close"].iloc[101:] != bars["Close"].iloc[101:]).all()
    assert after[["session", "bar_no"]].equals(bars[["session", "bar_no"]])
    assert (after["High"] >= after[["Open", "Close"]].max(axis=1)).all()
    assert (after["Low"] <= after[["Open", "Close"]].min(axis=1)).all()
    inclusive = la.noise_after(bars, cut, inclusive=True)
    assert inclusive["Close"].iloc[100] != bars["Close"].iloc[100]
    assert inclusive.equals(la.noise_after(bars, cut, inclusive=True))
    assert not inclusive.equals(la.noise_after(bars, cut, inclusive=True, seed=7))
    assert la.noise_after(bars, bars.index[-1], inclusive=False).equals(bars)


def test_general_cuts():
    spy, _ = _frames(320)
    cuts = la.general_cuts(spy.index, n=6)
    assert cuts == sorted(set(cuts)) and len(cuts) == 6
    assert all(spy.index.get_loc(c) >= gd.WINDOW_BARS for c in cuts)
    assert cuts == la.general_cuts(spy.index, n=6)
    with pytest.raises(ValueError):
        la.general_cuts(spy.index[:265], n=6)


def test_intraday_cuts_are_half_mid_session():
    _, sessions, _ = intraday_fixture()
    cuts = la.intraday_cuts(sessions, n=4)
    opens = {s.day: s.open for s in sessions[it.HISTORY_SESSIONS:]}
    assert cuts == sorted(cuts) and len({c.date() for c in cuts}) == 4
    assert sum(c == pd.Timestamp(opens[c.date()]) for c in cuts) == 2
    assert sum(c > pd.Timestamp(opens[c.date()]) for c in cuts) == 2
    with pytest.raises(ValueError):
        la.intraday_cuts(sessions, n=5)


@pytest.mark.parametrize("detector", gd.GENERAL_DETECTORS)
def test_no_general_detector_reads_past_the_cut(detector):
    spy, vix = _frames(320)
    assert la.general_failures(detector, spy, vix, la.general_cuts(spy.index, n=4)) == []


@pytest.mark.parametrize("detector", idet.INTRADAY_DETECTORS)
def test_no_intraday_detector_reads_past_the_cut(detector):
    _, sessions, bars = intraday_fixture()
    cuts = la.intraday_cuts(sessions, n=4)
    assert la.intraday_failures(detector, bars, sessions, cuts) == []


def test_a_general_detector_reading_the_next_close_is_caught(monkeypatch):
    spy, vix = _frames(320)
    spy = spy.assign(Close=np.linspace(100, 200, 320))
    monkeypatch.setattr(gd, "g1_raw", lambda frame: pd.Series(
        np.where(frame["Close"].shift(-1) > frame["Close"], U, D), index=frame.index, dtype=object))
    out = la.general_failures("G1", spy, vix, la.general_cuts(spy.index, n=4))
    assert out and out[0].startswith("G1 cut ")


def test_an_intraday_detector_reading_its_own_bar_is_caught(monkeypatch):
    raw = history(14, date(2026, 11, 24), lambda s, b: 100.0 + 0.5 * (s * 26 + b))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    bars = tas.session_bars(raw, sessions)
    monkeypatch.setitem(idet._STATES, "D2", lambda b, s: pd.Series(
        np.where(b["Close"] >= b["Close"].cummax(), U, D), index=b.index, dtype=object))
    out = la.intraday_failures("D2", bars, sessions, la.intraday_cuts(sessions, n=4))
    assert out and out[0].startswith("D2 cut ")


@pytest.mark.parametrize("module", ["general_detectors.py", "intraday_detectors.py"])
def test_detectors_import_no_truth_and_no_script(module):
    tree = ast.parse((PKG / module).read_text(encoding="utf-8"))
    names = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    names += [f"{n.module}.{a.name}" for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) for a in n.names]
    banned = ("general_truth", "zigzag", "intraday_truth", "scripts")
    assert not [n for n in names if any(b in n for b in banned)]
```

The two "caught" tests prove the harness can fail. Without them it could pass
every detector. On a rising series, the next close or the bar's own close sits
well above the noise base (the median of earlier closes, ±15% at three sigma),
so the leaky label flips at the cut for every seed draw. The general one uses
the regime fixture's dates and a straight 100 → 200 close.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_lookahead.py`
Expected: FAIL with `ImportError: cannot import name 'lookahead'`.

- [ ] **Step 3: Implement `swingbot/core/backtesting/trend_audit/lookahead.py`**

```python
"""v270 no-lookahead perturbation (spec Stage 0 check 3): every bar at and
after a cut becomes noise; no label at or before the cut may change. A test in
the deliverables and a precondition of every stage run."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit.sessions import AuditSession
from swingbot.core.market import intraday_trend as it

NOISE_SEED = 42
NOISE_SIGMA = 0.05
CONTEXT_SESSIONS = it.HISTORY_SESSIONS + 1
_WICK = 0.01
_MAX_VOLUME = 2_000_000


def _noise_values(base: float, n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    close = base * np.exp(rng.normal(0.0, NOISE_SIGMA, n))
    open_ = base * np.exp(rng.normal(0.0, NOISE_SIGMA, n))
    wick = np.abs(rng.normal(0.0, _WICK, (2, n)))
    return {"Open": open_, "Close": close,
            "High": np.maximum(open_, close) * (1.0 + wick[0]),
            "Low": np.minimum(open_, close) * (1.0 - wick[1]),
            "Volume": rng.integers(0, _MAX_VOLUME, n).astype("float64")}


def noise_after(frame, cut, *, inclusive, seed=NOISE_SEED) -> pd.DataFrame:
    hit = np.asarray(frame.index >= cut if inclusive else frame.index > cut)
    out = frame.copy()
    if not hit.any():
        return out
    kept = pd.to_numeric(frame["Close"], errors="coerce")[~hit].dropna()
    base = float(kept.median()) if len(kept) else 100.0
    for col, values in _noise_values(base, int(hit.sum()), np.random.default_rng(seed)).items():
        if col in out.columns:
            out[col] = out[col].astype("float64")
            out.loc[hit, col] = values
    return out
```

Then:

- `general_cuts(index, n, *, seed)`: `candidates = np.arange(gd.WINDOW_BARS, len(index))`;
  `ValueError` when `len(candidates) < n`;
  `picks = np.sort(np.random.default_rng(seed).choice(candidates, n, replace=False))`;
  `[index[p] for p in picks]`.
- `intraday_cuts(sessions, n, *, seed)`: `pool = list(sessions[it.HISTORY_SESSIONS:])`;
  `ValueError` when `len(pool) < n`; `rng = np.random.default_rng(seed)`;
  `chosen = [pool[i] for i in sorted(rng.choice(len(pool), n, replace=False))]`;
  `_cut_in(s, i, rng)` = `pd.Timestamp(s.open)` for even `i` or `s.bars < 2`,
  else `pd.Timestamp(s.open + int(rng.integers(1, s.bars)) * it.INTERVAL)`;
  return the cuts sorted.
- `_changes(a: pd.Series, b: pd.Series, head: str, kind: str, fmt: str) -> list[str]`:
  one line per index where `a != b`:
  `f"{head}: {kind} at {ts:{fmt}} changed {a[ts]} -> {b[ts]}"`.
- `general_failures`:

```python
def general_failures(detector, spy, vix, cuts, *, lookback=30, seed=NOISE_SEED) -> list[str]:
    out: list[str] = []
    for cut in cuts:
        c = spy.index.get_loc(cut)
        window = spy.index[max(1, c - lookback + 1):c + 1]
        noisy_spy = noise_after(spy, cut, inclusive=True, seed=seed)
        noisy_vix = None if vix is None else noise_after(vix, cut, inclusive=True, seed=seed + 1)
        before = gd.raw_labels(detector, spy, vix, sessions=window)
        after = gd.raw_labels(detector, noisy_spy, noisy_vix, sessions=window)
        head = f"{detector} cut {cut:%Y-%m-%d}"
        out += _changes(before, after, head, "raw label", "%Y-%m-%d")
        out += _changes(gd.confirmed(detector, before), gd.confirmed(detector, after),
                        head, "state", "%Y-%m-%d")
    return out
```

- `_context(bars, sessions, cut) -> tuple[pd.DataFrame, list[AuditSession]]`:
  `days = list(dict.fromkeys(bars["session"]))`; `k = days.index(cut.date())`
  (`ValueError` naming the cut when the day is absent);
  `keep = days[max(0, k - CONTEXT_SESSIONS):k + 2]`;
  return `bars[bars["session"].isin(keep)]` and the `AuditSession`s of `keep`.
- `intraday_failures`: for each cut, `part, sess = _context(...)`;
  `a = idet.intraday_states(detector, part, sess)`;
  `b = idet.intraday_states(detector, noise_after(part, cut, inclusive=True, seed=seed), sess)`;
  `upto = a.index <= cut`; extend with
  `_changes(a[upto], b[upto], f"{detector} cut {cut:%Y-%m-%d %H:%M}", "state", "%Y-%m-%d %H:%M")`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/trend_audit/test_lookahead.py`
Expected: PASS, 0 failed.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new function at 15 or above.

A real detector that fails here has a lookahead bug. Fix the detector, never
the harness or the cut list.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/backtesting/trend_audit/lookahead.py tests/trend_audit/test_lookahead.py
git commit -m "feat(v270): no-lookahead perturbation harness for all nine detectors"
```

