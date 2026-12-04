# v264 — Resource guardrails, part 5: frame cache, measurements, rollout

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V264-16..V264-19. V264-16 and V264-17 are independent of each other
and of every earlier part. V264-18 needs V264-12, V264-16 and V264-17 (it
may change the db limit and the multiplier before the release). V264-19 is
the release itself and needs every task, plus v261's V261-1 merged **and
deployed** (hard gate, step 1).

# Phase 5 — Frame cache and rollout

### Task V264-16: Frame cache sized to the watchlist

**Model:** opus — a shared, lock-guarded cache on the scan's hot path; resize semantics (LRU order, deep copies) must stay exact.

**Files:**
- Modify: `swingbot/core/marketdata/data_store.py:250-307` (the normalised-frame cache block)
- Modify: `swingbot/core/scanning/scan_run.py` (new helper `_size_frame_cache` after `_scan_tickers`, which ends at `:325`; one call in `_sync_run_scan` right after `tickers = _scan_tickers()` at `:664`)
- Create: `tests/marketdata/test_frame_cache_capacity.py` (suite `market-data`, joins by directory)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `FRAME_CACHE_FLOOR = 256`; `FRAME_CACHE_PER_TICKER = 3`; `frame_cache_capacity(n_tickers: int) -> int` (`max(256, 3 × n_tickers)`, a negative count treated as 0); `set_normalized_frame_cache_capacity(capacity: int) -> int` (sets the cap, evicts least-recently-used entries above it, returns the number evicted; growing evicts nothing; below 1 clamps to 1); `normalized_frame_cache_stats()` gains the key `"capacity"`. V264-18 may lower `FRAME_CACHE_PER_TICKER` if production measurements say 3 does not fit.

Facts the implementer needs:

- Today the cap is the constant `_NORMALIZED_FRAME_CACHE_MAX = 256` (`data_store.py:256`), read only inside `_remember_normalized_frame` (`:306`). The name stays (the module global becomes the live cap); `git grep -n _NORMALIZED_FRAME_CACHE_MAX` shows only `data_store.py`.
- Every read and write of `_normalized_frame_cache` holds `_normalized_frame_cache_lock`; the resize does too. Eviction is `popitem(last=False)`: the oldest entry is the least recently used, because a hit does `move_to_end`.
- `_cached_normalized_frame` and `load_normalized` return `frame.copy(deep=True)`; the resize touches neither path, so returned frames stay deep copies.
- `normalized_frame_cache_stats()` feeds scan telemetry (`scan_run.py:1480`, key `"normalized_frame_cache"`); adding `"capacity"` is additive. No test compares the whole dict (`git grep -n "normalized_frame_cache_stats() ==" tests` is empty).
- The scan is the only caller that resizes. The admin process keeps the 256 floor it starts with (it never calls `run_scan`).
- `_sync_run_scan` is a legacy function above complexity 15; the new call is one plain statement and adds no branch. `_size_frame_cache` holds the one `if`.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_frame_cache_capacity.py`:

```python
"""v264: the parsed-frame cache is sized to the scanned watchlist.

frame_cache_capacity(n) = max(256, 3 * n); a resize below the current
size evicts the least-recently-used frames, a resize above it only raises
the cap; returned frames stay deep copies.
"""
import pytest

from swingbot.core.marketdata import data_store
from swingbot.core.scanning import fetch, scan_run
from tests.helpers import make_ohlcv


@pytest.fixture
def cache_dir(tmp_path):
    data_store.clear_normalized_frame_cache()
    yield str(tmp_path / "market_data")
    data_store.set_normalized_frame_cache_capacity(data_store.FRAME_CACHE_FLOOR)
    data_store.clear_normalized_frame_cache()


def _store(cache_dir, tickers):
    for i, ticker in enumerate(tickers):
        data_store.save_to_disk(make_ohlcv([100.0 + i, 101.0 + i, 102.0 + i]), ticker, "daily",
                                base_dir=cache_dir)


def _load(cache_dir, ticker):
    return data_store.load_normalized(ticker, "daily", base_dir=cache_dir)


@pytest.mark.parametrize("n_tickers,expected", [(0, 256), (85, 256), (86, 258), (150, 450), (-4, 256)])
def test_capacity_is_three_per_ticker_with_a_floor_of_256(n_tickers, expected):
    assert data_store.frame_cache_capacity(n_tickers) == expected


def test_constants_match_the_spec():
    assert (data_store.FRAME_CACHE_FLOOR, data_store.FRAME_CACHE_PER_TICKER) == (256, 3)


def test_stats_report_the_capacity(cache_dir):
    assert data_store.normalized_frame_cache_stats()["capacity"] == 256
    data_store.set_normalized_frame_cache_capacity(450)
    assert data_store.normalized_frame_cache_stats()["capacity"] == 450


def test_shrinking_evicts_the_least_recently_used_frames(cache_dir):
    tickers = ["AAA", "BBB", "CCC", "DDD", "EEE"]
    _store(cache_dir, tickers)
    data_store.set_normalized_frame_cache_capacity(10)
    for ticker in tickers:
        _load(cache_dir, ticker)                    # five misses, AAA oldest
    _load(cache_dir, "AAA")                         # a hit: AAA becomes the newest
    assert data_store.normalized_frame_cache_stats()["entries"] == 5

    evicted = data_store.set_normalized_frame_cache_capacity(3)

    assert evicted == 2                             # BBB and CCC, the two oldest
    stats = data_store.normalized_frame_cache_stats()
    assert (stats["entries"], stats["capacity"]) == (3, 3)
    hits, misses = stats["hits"], stats["misses"]
    for ticker in ("DDD", "EEE", "AAA"):
        _load(cache_dir, ticker)
    assert data_store.normalized_frame_cache_stats()["hits"] == hits + 3
    _load(cache_dir, "BBB")
    assert data_store.normalized_frame_cache_stats()["misses"] == misses + 1


def test_growing_only_raises_the_cap(cache_dir):
    _store(cache_dir, ["AAA", "BBB", "CCC"])
    data_store.set_normalized_frame_cache_capacity(3)
    for ticker in ("AAA", "BBB", "CCC"):
        _load(cache_dir, ticker)

    assert data_store.set_normalized_frame_cache_capacity(300) == 0

    stats = data_store.normalized_frame_cache_stats()
    assert (stats["entries"], stats["capacity"]) == (3, 300)


def test_the_cap_holds_on_later_inserts(cache_dir):
    tickers = ["AAA", "BBB", "CCC", "DDD"]
    _store(cache_dir, tickers)
    data_store.set_normalized_frame_cache_capacity(2)
    for ticker in tickers:
        _load(cache_dir, ticker)
    assert data_store.normalized_frame_cache_stats()["entries"] == 2


def test_a_capacity_below_one_is_clamped_to_one(cache_dir):
    _store(cache_dir, ["AAA", "BBB"])
    data_store.set_normalized_frame_cache_capacity(5)
    _load(cache_dir, "AAA")
    _load(cache_dir, "BBB")
    assert data_store.set_normalized_frame_cache_capacity(0) == 1
    assert data_store.normalized_frame_cache_stats()["capacity"] == 1


def test_frames_stay_deep_copies_after_a_resize(cache_dir):
    _store(cache_dir, ["AAA"])
    first = _load(cache_dir, "AAA")
    data_store.set_normalized_frame_cache_capacity(450)
    first["Close"] = 0.0
    again = _load(cache_dir, "AAA")
    assert again["Close"].iloc[-1] == 102.0
    again["Close"] = -1.0
    assert _load(cache_dir, "AAA")["Close"].iloc[-1] == 102.0


def test_size_frame_cache_sets_three_per_scanned_ticker(cache_dir):
    scan_run._size_frame_cache([f"T{i}" for i in range(150)])
    assert data_store.normalized_frame_cache_stats()["capacity"] == 450
    scan_run._size_frame_cache(["ONE"])
    assert data_store.normalized_frame_cache_stats()["capacity"] == 256


class _Halt(BaseException):
    """Stops _sync_run_scan at the crawl, right after the scan-start resize."""


def test_scan_start_resizes_the_cache_before_the_crawl(cache_dir, monkeypatch):
    seen = {}
    tickers = [f"T{i}" for i in range(120)]
    monkeypatch.setattr(scan_run, "_reload_config_before_scan", lambda: {})
    monkeypatch.setattr(scan_run, "_scan_tickers", lambda: list(tickers))
    monkeypatch.setattr(scan_run.opex, "current_tier", lambda: None)

    def crawl(names, progress=None):
        seen["capacity"] = data_store.normalized_frame_cache_stats()["capacity"]
        raise _Halt

    monkeypatch.setattr(fetch, "_crawl_latest_data", crawl)
    with pytest.raises(_Halt):
        scan_run._sync_run_scan("all", True, None, None)
    assert seen["capacity"] == 360
```

The last test uses the same stubs as `tests/scanning/test_shock_step_gate.py`'s `worker` fixture (`_reload_config_before_scan`, `_scan_tickers`, `opex.current_tier`, `fetch._crawl_latest_data`); `_Halt` is a `BaseException` so no `except Exception` on the way swallows it.

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_frame_cache_capacity.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.marketdata.data_store' has no attribute 'frame_cache_capacity'` (likewise `FRAME_CACHE_FLOOR`, `set_normalized_frame_cache_capacity`, `scan_run._size_frame_cache`).

- [ ] **Step 3: Implement the capacity in `data_store.py`**

Replace the single line at `data_store.py:256` (the four globals below it stay):

```python
_NORMALIZED_FRAME_CACHE_MAX = 256
```

with:

```python
# v264: the cap follows the scanned watchlist -- three frames per ticker,
# never below the old fixed 256. run_scan sets it at scan start through
# set_normalized_frame_cache_capacity(frame_cache_capacity(n)).
FRAME_CACHE_FLOOR = 256
FRAME_CACHE_PER_TICKER = 3
_NORMALIZED_FRAME_CACHE_MAX = FRAME_CACHE_FLOOR
```

Replace `normalized_frame_cache_stats` (`:280-285`) with the version that reports the cap, and add the three new functions directly below it:

```python
def normalized_frame_cache_stats() -> dict[str, int]:
    """A cheap snapshot for scan telemetry and operational diagnostics."""
    with _normalized_frame_cache_lock:
        return {"entries": len(_normalized_frame_cache),
                "hits": _normalized_frame_cache_hits,
                "misses": _normalized_frame_cache_misses,
                "capacity": _NORMALIZED_FRAME_CACHE_MAX}


def frame_cache_capacity(n_tickers: int) -> int:
    """v264: how many parsed frames to keep for a scan of `n_tickers` symbols."""
    return max(FRAME_CACHE_FLOOR, FRAME_CACHE_PER_TICKER * max(0, int(n_tickers)))


def set_normalized_frame_cache_capacity(capacity: int) -> int:
    """v264: set the cap; evict least-recently-used frames above it.

    Growing only raises the cap (nothing is evicted). Returns the number of
    frames evicted. A capacity below 1 is clamped to 1.
    """
    global _NORMALIZED_FRAME_CACHE_MAX
    with _normalized_frame_cache_lock:
        _NORMALIZED_FRAME_CACHE_MAX = max(1, int(capacity))
        return _evict_over_capacity()


def _evict_over_capacity() -> int:
    """Drop the oldest frames until the cache fits its cap. Caller holds the lock."""
    evicted = 0
    while len(_normalized_frame_cache) > _NORMALIZED_FRAME_CACHE_MAX:
        _normalized_frame_cache.popitem(last=False)
        evicted += 1
    return evicted
```

Replace `_remember_normalized_frame` (`:300-307`) so its eviction goes through the shared helper:

```python
def _remember_normalized_frame(path: str, signature: tuple[int, int, int], frame: pd.DataFrame) -> None:
    key = (os.path.abspath(path), signature)
    with _normalized_frame_cache_lock:
        _normalized_frame_cache[key] = frame.copy(deep=True)
        _normalized_frame_cache.move_to_end(key)
        _evict_over_capacity()
```

Leave the comment block at `:250-255` and `clear_normalized_frame_cache` as they are (clearing keeps the current cap).

- [ ] **Step 4: Wire the scan start in `scan_run.py`**

Add the helper directly after `_scan_tickers`:

```python
def _size_frame_cache(tickers: list) -> None:
    """v264: size the parsed-frame cache to this scan's symbols (3 per ticker, floor 256)."""
    capacity = data_store.frame_cache_capacity(len(tickers))
    evicted = data_store.set_normalized_frame_cache_capacity(capacity)
    if evicted:
        log.info("Frame cache capacity %d: evicted %d least-recently-used frame(s)", capacity, evicted)
```

In `_sync_run_scan`, directly below

```python
    tickers = _scan_tickers()
```

add:

```python
    _size_frame_cache(tickers)
```

`data_store` is already imported (`scan_run.py:36`) and `log` is the module logger (`:65`); no import changes.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_frame_cache_capacity.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_frame_equivalence.py`
Expected: PASS, `0 failed` (the existing defensive-copy and invalidation test).

Run: `python scripts/dev/testrun.py file tests/scanning/test_shock_step_gate.py`
Expected: PASS, `0 failed` (it drives `_sync_run_scan` through the new call with a one-ticker watchlist).

- [ ] **Step 6: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; no line names `data_store.py` or `scan_run.py` as a new or worsened offender.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/data_store.py swingbot/core/scanning/scan_run.py tests/marketdata/test_frame_cache_capacity.py
git commit -m "feat(marketdata): size the parsed-frame cache to the scanned watchlist, 3 per ticker, floor 256 (V264-16)"
```

### Task V264-17: Frame-cache footprint script

**Model:** sonnet — a small stdlib-plus-pandas measuring script with one pure fit function; the formula is given.

**Files:**
- Create: `scripts/perf/frame_cache_footprint.py`
- Create: `tests/scripts/test_frame_cache_footprint.py` (suite `tooling`, joins by directory)

**Interfaces:**
- Consumes: existing `data_store.load_normalized(ticker, interval)`, `data_store.normalized_frame_cache_stats()["entries"]`, `data_store.clear_normalized_frame_cache()` (`swingbot/core/marketdata/data_store.py:271-376`), `structure.rss_mb()` (`swingbot/core/scanning/structure.py:226`), `watchlist.load_watchlist()` (`swingbot/core/marketdata/watchlist.py:4`). Nothing from V264-16 (the script works on the pre-v264 image too).
- Produces: `fits(multiplier: int, mb_per_frame: float, *, n_tickers: int, peak_mb: float, ceiling_mb: float, headroom: float, floor: int) -> bool`; `max_multiplier(mb_per_frame: float, *, n_tickers: int = 150, peak_mb: float = 964.0, ceiling_mb: float = 1400.0, headroom: float = 1.25, floor: int = 256) -> int`; `measure(tickers, *, interval="daily", rss, load, stats, clear) -> dict` (keys `tickers`, `frames_loaded`, `frames_held`, `rss_before_mb`, `rss_after_mb`, `mb_per_frame`, `deep_mb_per_frame`); CLI `python scripts/perf/frame_cache_footprint.py [--frames N] [--tickers A,B] [--n-tickers 150] [--peak-mb 964]` printing `key=value` lines ending with `max_multiplier=<int>`. V264-18 runs it on production.

Facts the implementer needs:

- **Fit formula (index `## Handoff`, the spec's sentence made exact):** a multiplier `m` fits when `(peak_mb + max(0, m × n_tickers − floor) × mb_per_frame) × headroom ≤ ceiling_mb`. Frames up to the floor are already held today (they are inside the 964 MB peak), so only frames above it cost memory. `max_multiplier` returns the largest integer `m` in `1..50` that fits, never below `floor // n_tickers` (the floor's equivalent: the cache never shrinks below 256). With the defaults the budget is `1400 / 1.25 − 964 = 156 MB` for `3 × 150 − 256 = 194` extra frames, so 3 fits while `mb_per_frame ≤ 0.804`.
- **Measurement (spec):** "`rss_mb` delta over a warm scan divided by frames held". The script runs in its own process, so its RSS growth while loading is the cache's growth: clear the cache, `gc.collect()`, read `rss_mb()`, load every ticker's daily frame through `load_normalized` (discarding each returned copy), `gc.collect()`, read `rss_mb()` again, divide by `normalized_frame_cache_stats()["entries"]`. Freed copies may leave allocator pages behind, which can only overstate the figure (the safe direction). The pandas deep size per loaded frame is printed beside it as a cross-check.
- Keep `--frames` at or below 256: on the pre-v264 image the cache holds at most 256, and `frames_held` (not `frames_loaded`) is the divisor either way.
- Production runs it piped into the bot container (`python -`, as `analysis_phase_report.py`'s docstring does), so `__file__` may be undefined: the path setup falls back to the working directory (`/app` in the image). swingbot imports happen inside `_live_hooks()` / `_tickers()`, so the pure functions import without a database.
- `rss_mb()` returns `None` off Linux; the CLI then prints what it has and exits 2.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_frame_cache_footprint.py`:

```python
"""v264 V264-17: bytes per cached frame and the largest multiplier that fits."""
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from scripts.perf import frame_cache_footprint as fcf  # noqa: E402


def test_three_fits_at_half_a_megabyte_per_frame():
    # 194 extra frames * 0.5 = 97 MB; (964 + 97) * 1.25 = 1326.25 <= 1400; 4 needs 172 MB.
    assert fcf.max_multiplier(0.5) == 3


def test_small_frames_allow_a_larger_multiplier():
    # m=12: (1800 - 256) * 0.1 = 154.4 -> 1398.0; m=13: 169.4 -> 1416.75
    assert fcf.max_multiplier(0.1) == 12


def test_the_boundary_itself_fits():
    # (960 + (4*104 - 256) * 0.25) * 1.25 == 1250.0 exactly
    assert fcf.fits(4, 0.25, n_tickers=104, peak_mb=960.0, ceiling_mb=1250.0, headroom=1.25, floor=256)
    assert fcf.max_multiplier(0.25, n_tickers=104, peak_mb=960.0, ceiling_mb=1250.0) == 4


@pytest.mark.parametrize("mb,expected", [(0.804, True), (0.81, False)])
def test_three_times_150_around_the_threshold(mb, expected):
    assert fcf.fits(3, mb, n_tickers=150, peak_mb=964.0, ceiling_mb=1400.0, headroom=1.25,
                    floor=256) is expected


def test_nothing_fits_falls_back_to_the_floor_equivalent():
    assert fcf.max_multiplier(0.5, peak_mb=1200.0) == 1            # 256 // 150
    assert fcf.max_multiplier(0.5, n_tickers=300, peak_mb=1200.0) == 0


def test_a_huge_frame_still_keeps_the_floor_equivalent():
    assert fcf.max_multiplier(50.0, n_tickers=100) == 2             # 256 // 100, 2*100 < 256


@pytest.mark.parametrize("kwargs", [{"mb_per_frame": 0.0}, {"mb_per_frame": -1.0},
                                    {"mb_per_frame": 0.5, "n_tickers": 0}])
def test_invalid_inputs_raise(kwargs):
    with pytest.raises(ValueError):
        fcf.max_multiplier(**kwargs)


def _frame():
    return pd.DataFrame({c: [1.0] * 1000 for c in ("Open", "High", "Low", "Close", "Volume")})


def _hooks(rss_values, held, frames):
    calls = {"clear": 0, "loaded": []}
    readings = iter(rss_values)

    def load(ticker, interval):
        calls["loaded"].append((ticker, interval))
        return frames.get(ticker)

    def clear():
        calls["clear"] += 1

    hooks = {"rss": lambda: next(readings), "load": load,
             "stats": lambda: {"entries": held}, "clear": clear}
    return hooks, calls


def test_measure_divides_rss_growth_by_frames_held():
    frames = {"AAA": _frame(), "BBB": _frame(), "CCC": _frame()}
    hooks, calls = _hooks([500.0, 530.0], 3, frames)

    result = fcf.measure(["AAA", "BBB", "CCC", "NONE"], **hooks)

    deep = _frame().memory_usage(deep=True).sum() / 2 ** 20
    assert calls["clear"] == 1
    assert [t for t, _ in calls["loaded"]] == ["AAA", "BBB", "CCC", "NONE"]
    assert {i for _, i in calls["loaded"]} == {"daily"}
    assert result["tickers"] == 4
    assert result["frames_loaded"] == 3
    assert result["frames_held"] == 3
    assert (result["rss_before_mb"], result["rss_after_mb"]) == (500.0, 530.0)
    assert result["mb_per_frame"] == 10.0
    assert result["deep_mb_per_frame"] == pytest.approx(deep, abs=1e-4)


def test_measure_without_rss_or_frames_reports_none():
    hooks, _ = _hooks([None, None], 0, {})
    result = fcf.measure(["AAA"], **hooks)
    assert result["mb_per_frame"] is None
    assert result["deep_mb_per_frame"] is None


def test_cli_prints_key_values_and_the_multiplier(monkeypatch, capsys):
    frames = {"AAA": _frame(), "BBB": _frame()}
    hooks, calls = _hooks([400.0, 401.0], 2, frames)
    monkeypatch.setattr(fcf, "_live_hooks", lambda: hooks)

    rc = fcf.main(["--tickers", "AAA,BBB,CCC", "--frames", "2"])

    lines = capsys.readouterr().out.splitlines()
    assert rc == 0
    assert [t for t, _ in calls["loaded"]] == ["AAA", "BBB"]
    assert "mb_per_frame=0.5" in lines
    assert lines[-1] == "max_multiplier=3"


def test_cli_exits_2_when_rss_is_unavailable(monkeypatch, capsys):
    hooks, _ = _hooks([None, None], 1, {"AAA": _frame()})
    monkeypatch.setattr(fcf, "_live_hooks", lambda: hooks)

    rc = fcf.main(["--tickers", "AAA"])

    out = capsys.readouterr().out
    assert rc == 2
    assert "max_multiplier=unknown" in out
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_frame_cache_footprint.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.perf.frame_cache_footprint'`.

- [ ] **Step 3: Write the script**

Create `scripts/perf/frame_cache_footprint.py`:

```python
#!/usr/bin/env python3
"""v264 V264-17: bytes per cached frame, and the largest frame-cache multiplier that fits.

Loads up to --frames tickers' daily frames through data_store.load_normalized
in this fresh process, then divides this process's rss_mb growth by the
frames the cache holds (spec § Frame cache sized to the watchlist). The
pandas deep size per frame is printed beside it as a cross-check. Then
max_multiplier: the largest integer m with
(peak + max(0, m * n_tickers - floor) * mb_per_frame) * headroom <= ceiling.

    python scripts/perf/frame_cache_footprint.py [--frames N] [--tickers A,B]
        [--n-tickers 150] [--peak-mb 964]

On production, read-only, piped to the bot container (the running image may
predate this file):
    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --frames 150" < scripts/perf/frame_cache_footprint.py

Tickers default to the watchlist (Postgres). Keep --frames <= 256. Prints
key=value lines; exits 2 when rss_mb is unavailable (not Linux) or no frame
was held.
"""
from __future__ import annotations

import argparse
import gc
import os
import sys
from typing import Callable

if "__file__" in globals():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
else:  # piped through `python -`: the image's working directory is /app
    sys.path.insert(0, os.getcwd())

N_TICKERS = 150
PEAK_MB = 964.0
CEILING_MB = 1400.0
HEADROOM = 1.25
FLOOR = 256
MAX_SEARCH = 50
KEYS = ("tickers", "frames_loaded", "frames_held", "rss_before_mb", "rss_after_mb",
        "mb_per_frame", "deep_mb_per_frame")


def fits(multiplier: int, mb_per_frame: float, *, n_tickers: int, peak_mb: float,
         ceiling_mb: float, headroom: float, floor: int) -> bool:
    """True when `multiplier` frames per ticker stay under the ceiling with headroom."""
    extra_frames = max(0, multiplier * n_tickers - floor)
    return (peak_mb + extra_frames * mb_per_frame) * headroom <= ceiling_mb


def max_multiplier(mb_per_frame: float, *, n_tickers: int = N_TICKERS, peak_mb: float = PEAK_MB,
                   ceiling_mb: float = CEILING_MB, headroom: float = HEADROOM,
                   floor: int = FLOOR) -> int:
    """The largest frames-per-ticker multiplier that fits, never below the floor's equivalent."""
    if n_tickers <= 0 or mb_per_frame <= 0:
        raise ValueError(f"need n_tickers > 0 and mb_per_frame > 0, got {n_tickers}, {mb_per_frame}")
    best = 0
    for multiplier in range(1, MAX_SEARCH + 1):
        if not fits(multiplier, mb_per_frame, n_tickers=n_tickers, peak_mb=peak_mb,
                    ceiling_mb=ceiling_mb, headroom=headroom, floor=floor):
            break
        best = multiplier
    return max(floor // n_tickers, best)


def _per_frame(before: float | None, after: float | None, held: int) -> float | None:
    if before is None or after is None or held <= 0:
        return None
    return round((after - before) / held, 4)


def measure(tickers, *, interval: str = "daily", rss: Callable[[], float | None],
            load: Callable, stats: Callable[[], dict], clear: Callable[[], None]) -> dict:
    """Load every ticker's frame once into a cleared cache; report the memory it took."""
    clear()
    gc.collect()
    before = rss()
    loaded, deep_bytes = 0, 0
    for ticker in tickers:
        frame = load(ticker, interval)
        if frame is not None:
            loaded += 1
            deep_bytes += int(frame.memory_usage(deep=True).sum())
        del frame
    gc.collect()
    after = rss()
    held = int(stats()["entries"])
    return {"tickers": len(tickers), "frames_loaded": loaded, "frames_held": held,
            "rss_before_mb": before, "rss_after_mb": after,
            "mb_per_frame": _per_frame(before, after, held),
            "deep_mb_per_frame": round(deep_bytes / loaded / 2 ** 20, 4) if loaded else None}


def _live_hooks() -> dict:
    from swingbot.core.marketdata import data_store
    from swingbot.core.scanning.structure import rss_mb
    return {"rss": rss_mb, "load": data_store.load_normalized,
            "stats": data_store.normalized_frame_cache_stats,
            "clear": data_store.clear_normalized_frame_cache}


def _tickers(spec: str | None) -> list[str]:
    if spec:
        return [t.strip().upper() for t in spec.split(",") if t.strip()]
    from swingbot.core.marketdata.watchlist import load_watchlist
    return list(load_watchlist())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=None, help="load at most N tickers (<= 256)")
    parser.add_argument("--tickers", default=None, help="comma list; default: the watchlist")
    parser.add_argument("--interval", default="daily")
    parser.add_argument("--n-tickers", type=int, default=N_TICKERS, help="watchlist size to fit")
    parser.add_argument("--peak-mb", type=float, default=PEAK_MB, help="today's bot peak rss")
    args = parser.parse_args(argv)
    tickers = _tickers(args.tickers)
    if args.frames:
        tickers = tickers[: args.frames]
    result = measure(tickers, interval=args.interval, **_live_hooks())
    for key in KEYS:
        print(f"{key}={result[key]}")
    mb = result["mb_per_frame"]
    if mb is None or mb <= 0:
        print("max_multiplier=unknown (no rss reading or no frame held)")
        return 2
    print(f"max_multiplier={max_multiplier(mb, n_tickers=args.n_tickers, peak_mb=args.peak_mb)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

`tests/scripts/` already imports `scripts.perf.*` this way (`tests/scripts/test_profile_analysis.py`), so `scripts/perf/__init__.py` exists; check with `git ls-files scripts/perf/__init__.py` and add an empty one only if it is missing.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_frame_cache_footprint.py`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Local smoke (read-only; Windows has no `/proc`)**

Run: `python scripts/perf/frame_cache_footprint.py --tickers AAPL,MSFT --frames 2`
Expected on this Windows box: `rss_before_mb=None` and `max_multiplier=unknown (...)`, exit 2 — the measurement belongs to production (V264-18). On Linux/WSL with a populated `market_data/daily/`: a numeric `mb_per_frame` and a `max_multiplier=` line.

- [ ] **Step 6: Complexity gate**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function is far below 15).

- [ ] **Step 7: Commit**

```bash
git add scripts/perf/frame_cache_footprint.py tests/scripts/test_frame_cache_footprint.py
git commit -m "feat(perf): frame-cache footprint script, bytes per frame and the multiplier that fits (V264-17)"
```

### Task V264-18: Pre-ship production measurements (db backup peak, bytes per frame)

**Model:** sonnet — scripted read-only production sampling and two threshold decisions with the arithmetic given; the one write (a manual backup) is gated on the partner.

**Files:**
- Modify (only if the db limit must rise): `docker-compose.yml` (`db.mem_limit`) and the `"db"` row of `MEMORY` in `tests/db/test_compose.py` (V264-12 pins the pair there; a raised limit without it leaves that test red)
- Modify (only if the multiplier must fall): `swingbot/core/marketdata/data_store.py` (`FRAME_CACHE_PER_TICKER`) and the expectations in `tests/marketdata/test_frame_cache_capacity.py` (V264-16 pins `3`)
- Modify: `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md` (`## Results`, a new `### Pre-ship measurements (V264-18)` subsection)

**Interfaces:**
- Consumes: V264-12's compose values (`db` `768m` / `200m`) and `MEMORY` dict in `tests/db/test_compose.py`; V264-16's `FRAME_CACHE_PER_TICKER`, `frame_cache_capacity`; V264-17's CLI `scripts/perf/frame_cache_footprint.py` (`--frames`, `--n-tickers`, `--peak-mb`; last line `max_multiplier=<int>`).
- Produces: the measured numbers in the spec's `## Results`; possibly a raised `db.mem_limit` and a lowered `FRAME_CACHE_PER_TICKER`. V264-19 ships whatever this task leaves.

Facts the implementer needs:

- **Production access.** Every command goes through `bash scripts/ops/ssh-hetzner.sh "<cmd>"` from the main checkout root (the script is uncommitted; a worktree may not have it — run from `E:/Documents/Private/Projects/Discord-Bot`). The wrapper expands `$(...)` and `$1` *locally* inside the quoted command string, so every command below that needs a `$` is sent on stdin through a quoted heredoc (`"bash -s" <<'EOF'`), never inline.
- Read-only inspection (`docker stats`, logs, `date`, the footprint script, which only reads files in its own process) needs no asking (standing permission, CLAUDE.md). The **manual `pgbackrest backup` writes to the backup repo**: run the `mirror-prod` skill and ask the partner with `AskUserQuestion` before Step 5; if they decline, record "manual backup: not run (partner)" and size from the nightly peak alone.
- The nightly backup is `scripts/ops/pitr_backup.sh`, cron `30 2 * * *` in **VM-local time** (`install_pitr_crons.sh:26`; the script's comment: "cron fires on VM local time"): `diff` on weekdays, `full` on Sunday (UTC weekday), as `docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --type=$TYPE backup`. `archive-push` runs inside the db container all day (`docker-compose.yml:54`), and `rollback_to.sh:54` takes a `diff` backup in the same cgroup.
- **Spec rule (db):** the limit is at least 1.5 × the measured peak; 768 MB stays unless `1.5 × peak > 768`. Only raise, never lower.
- **Spec rule (frames):** keep `3` when `max_multiplier ≥ 3`; otherwise set `FRAME_CACHE_PER_TICKER` to the printed `max_multiplier`, and the spec records it.
- The container names are `swing-db` and `swing-bot` (`docker-compose.yml:57, 122`).

- [ ] **Step 1: Read-only inventory**

Run from the main checkout root:

```bash
bash scripts/ops/ssh-hetzner.sh "date; timedatectl 2>/dev/null | grep 'Time zone'; docker stats --no-stream --format '{{.Name}} {{.MemUsage}} {{.MemPerc}}'"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c 'from swingbot.core.marketdata.watchlist import load_watchlist; print(len(load_watchlist()))'"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --since 2026-11-01" < scripts/perf/analysis_phase_report.py
```

Expected: the VM's local time and zone (the nightly `02:30` is in that zone); one memory line per container; the watchlist size (about 92 today); a JSON object whose `rss_mb_max` is the bot's peak resident memory over the window (the spec's "964 MB" came from here). Note all three; the `rss_mb_max` and watchlist size are the "before at 92" pair the spec asks for. If `rss_mb_max` is above 964, use it as `--peak-mb` in Step 7.

- [ ] **Step 2: Arm a sampler for the next nightly backup**

The sampler writes one line every ~2 s (`docker stats --no-stream` itself takes about a second) to `/tmp` on the host, from 10 minutes before the cron until 50 minutes after, then stops by itself. Nothing under `/opt/swing-bot` is written.

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s -- 02:20 60 /tmp/v264-db-nightly.log" <<'EOF'
set -eu
cat > /tmp/v264_db_sampler.sh <<'SAMPLER'
#!/usr/bin/env bash
# args: wait_seconds minutes outfile
sleep "$1"
end=$(( $(date +%s) + $2 * 60 ))
while [ "$(date +%s)" -lt "$end" ]; do
  printf '%s|%s\n' "$(date -u +%FT%TZ)" "$(docker stats --no-stream --format '{{.MemUsage}}' swing-db)" >> "$3"
  sleep 2
done
SAMPLER
start="$1"; minutes="$2"; out="$3"
now=$(date +%s)
if [ "$start" = now ]; then
  target=$now
else
  target=$(date -d "today $start" +%s)
  if [ "$target" -le "$now" ]; then target=$(date -d "tomorrow $start" +%s); fi
fi
: > "$out"
setsid nohup bash /tmp/v264_db_sampler.sh $((target - now)) "$minutes" "$out" >/dev/null 2>&1 < /dev/null &
echo "armed: $(date -d "@$target") for ${minutes} min -> $out"
EOF
```

Expected: `armed: <tomorrow 02:20 local> for 60 min -> /tmp/v264-db-nightly.log`. Record which backup type that night runs (`full` if the UTC date of the run is a Sunday, else `diff`). Continue with Step 6 (frames) while waiting; Steps 3-5 resume after the nightly run.

- [ ] **Step 3: Read the nightly peak (after the run)**

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s -- /tmp/v264-db-nightly.log" <<'EOF'
awk -F'|' '
  { split($2, a, " / "); v = a[1]; n = v + 0
    if (v ~ /GiB/) n *= 1024; else if (v ~ /KiB/) n /= 1024; else if (v !~ /MiB/) n /= 1048576
    if (n > m) { m = n; t = $1 } }
  END { printf "samples=%d peak_mib=%.1f at=%s\n", NR, m, t }' "$1"
tail -n 5 /opt/swing-bot/logs/pitr_backup.log
EOF
```

Expected: `samples=` near 1000+, a `peak_mib=` value and its UTC time inside the backup window, and `pitr_backup.log` ending in `=== done ===` for that night. If the log shows `FAILED`, the peak is not representative: re-arm Step 2 for the next night and say so in the Results.

- [ ] **Step 4: Ask before the manual backup**

Run the `mirror-prod` skill. Ask with `AskUserQuestion`: "V264-18 needs one manual pgBackRest backup on production while `docker stats` samples the db container (spec § Soft memory limits). It adds one backup set to the repo (retention handles it). Run it now?" Options, recommended first: "Run a `<full|diff>` backup now" (the type the nightly sample did *not* cover; `full` when the nightly was `diff`), "Skip; size from the nightly peak alone".

- [ ] **Step 5: Manual backup under the sampler (only if approved)**

Arm the sampler for 30 minutes from now, then run the backup in the type chosen in Step 4 (`full` shown):

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s -- now 30 /tmp/v264-db-manual.log" <<'EOF'
set -eu
start="$1"; minutes="$2"; out="$3"
: > "$out"
setsid nohup bash /tmp/v264_db_sampler.sh 0 "$minutes" "$out" >/dev/null 2>&1 < /dev/null &
echo "armed now for ${minutes} min -> $out"
EOF
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T -u postgres db pgbackrest --stanza=swingbot --type=full backup </dev/null && echo backup-ok"
```

Expected: `armed now ...`, then `backup-ok`. Then read the peak with Step 3's command, passing `/tmp/v264-db-manual.log` instead (the `tail` line is irrelevant here). Afterwards clean the host: `bash scripts/ops/ssh-hetzner.sh "rm -f /tmp/v264_db_sampler.sh /tmp/v264-db-nightly.log /tmp/v264-db-manual.log"` (after both peaks are noted).

- [ ] **Step 6: Bytes per frame on production**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --frames 150 --n-tickers 150" < scripts/perf/frame_cache_footprint.py
```

Pass `--peak-mb <rss_mb_max>` as well when Step 1's `rss_mb_max` exceeded 964. Expected: `tickers=`, `frames_loaded=`, `frames_held=` (equal to the watchlist size when it is at most 150), `rss_before_mb=`, `rss_after_mb=`, `mb_per_frame=`, `deep_mb_per_frame=`, and a last line `max_multiplier=<int>`. `mb_per_frame` should be of the same order as `deep_mb_per_frame` (RSS includes allocator overhead, so it is the larger); if it is negative or more than 5 × the deep figure, run the command a second time and use the second reading.

- [ ] **Step 7: Apply the two decisions**

**db.** Let `peak` = the larger of the two Step 3/5 peaks (MiB). If `1.5 × peak ≤ 768`, change nothing. Otherwise set the limit to `1.5 × peak` rounded **up** to the next multiple of 64 (`limit_m`):

`docker-compose.yml`, service `db`:

```yaml
    mem_limit: <limit_m>m
    mem_reservation: 200m
```

`tests/db/test_compose.py`, in `MEMORY`:

```python
    "db": ("<limit_m>m", "200m"),
```

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS, `0 failed`.

**Frames.** If `max_multiplier ≥ 3`, change nothing. Otherwise (`m` = the printed value, at least 1 because `256 // 150 = 1`) set in `swingbot/core/marketdata/data_store.py`:

```python
FRAME_CACHE_PER_TICKER = <m>
```

and update `tests/marketdata/test_frame_cache_capacity.py` to the new arithmetic `max(256, m × n)`:

```python
@pytest.mark.parametrize("n_tickers,expected", [
    (0, 256), (85, max(256, M * 85)), (86, max(256, M * 86)), (150, max(256, M * 150)), (-4, 256)])
def test_capacity_follows_the_measured_multiplier_with_a_floor_of_256(n_tickers, expected):
    assert data_store.frame_cache_capacity(n_tickers) == expected


def test_constants_match_the_measured_multiplier():
    # V264-18: 3 did not fit production's ceiling; see the spec's ## Results.
    assert (data_store.FRAME_CACHE_FLOOR, data_store.FRAME_CACHE_PER_TICKER) == (256, M)
```

with a module constant `M = <m>` under the imports, replacing `test_capacity_is_three_per_ticker_with_a_floor_of_256` and `test_constants_match_the_spec`; in `test_size_frame_cache_sets_three_per_scanned_ticker` expect `max(256, M * 150)` instead of `450`, and in `test_scan_start_resizes_the_cache_before_the_crawl` expect `max(256, M * 120)` instead of `360`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_frame_cache_capacity.py`
Expected: PASS, `0 failed`.

- [ ] **Step 8: Record the measurements in the spec**

In `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md`, under `## Results`, keep the line `_Filled after the first housekeeping run._` (V264-19 replaces it) and add below it, with the real values:

```markdown
### Pre-ship measurements (V264-18)

- **db memory during backups** (`docker stats` every ~2 s, swing-db): nightly
  `pitr_backup.sh` (<diff|full>, <date> 02:30 <zone>) peak <X> MiB at <UTC time>;
  manual `pgbackrest --type=<full|diff> backup` peak <Y> MiB (or: not run, partner).
  1.5 × <max(X, Y)> = <Z> MiB -> `db.mem_limit` <stays 768m | raised to <limit_m>m>.
- **Frame cache:** <frames_held> frames held, rss <before> -> <after> MB,
  <mb_per_frame> MB per frame (pandas deep size <deep> MB). Fit at 150 tickers
  with 25 % headroom over a <peak> MB peak under 1400 MB: max multiplier
  <max_multiplier> -> `FRAME_CACHE_PER_TICKER` <stays 3 | lowered to <m>>.
- **Bot rss before the change, at <N> tickers:** `rss_mb_max` <value> MB over
  <window> (scan telemetry). The after-deploy reading is in V264-19's entry;
  the next watchlist step adds a third.
```

- [ ] **Step 9: Commit**

Commit the code change (if any) separately from the spec note:

```bash
git add docker-compose.yml tests/db/test_compose.py           # only if the db limit rose
git commit -m "fix(compose): db mem_limit at 1.5x the measured backup peak (V264-18)"
git add swingbot/core/marketdata/data_store.py tests/marketdata/test_frame_cache_capacity.py   # only if lowered
git commit -m "fix(marketdata): frame cache multiplier lowered to what fits production (V264-18)"
git add docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md
git commit -m "docs(v264): pre-ship production measurements, db backup peak and bytes per frame (V264-18)"
```

### Task V264-19: Release and rollout: host installs, legacy archive, first nightly run

**Model:** sonnet — a scripted rollout with fixed commands and explicit stop conditions; every judgement call goes to the partner.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md` (`## Results`: replace `_Filled after the first housekeeping run._`)
- Modify (only if a step differed from what is written there): `docs/deploy/DEPLOY_HETZNER.md` (the "Host files (v264)" paragraph and the "Undoing the v264 host guardrails" section V264-15 added)

**Interfaces:**
- Consumes: every earlier task. On the VM: `scripts/ops/archive_legacy_data.py --dry-run | --apply` (V264-11), `scripts/ops/housekeeping.py --dry-run` run in the `refresher` container (V264-9), `logs/housekeeping_status.json` with `started`, `finished`, `outcome`, `rules` (V264-1, V264-8b), the host install commands in `DEPLOY_HETZNER.md` (V264-15), `logs/resource_watch.state` (V264-14), `normalized_frame_cache.capacity` in scan telemetry (V264-16), `scripts/perf/analysis_phase_report.py --since-deploy` (`rss_mb_max`). From v261: `config.PROCESS_ROLE` and the compose `SWINGBOT_CONTAINER: refresher` line (V261-1).
- Produces: the spec's `## Results`; nothing in code.

Facts the implementer needs:

- **Hard gate (index `## Handoff`).** Housekeeping runs only where `getattr(config, "PROCESS_ROLE", "local") == "refresher"`. Before v261's V261-1 is on main **and deployed**, that is `"local"` in production and the nightly job silently never runs. Step 1 checks it; if it fails, stop and report `BLOCKED: V261-1 not deployed` — do not merge or deploy this plan's branch ahead of it.
- **Deploying is the partner's call.** The `deploy` skill is invoked explicitly as `/deploy`, never model-triggered: ask with `AskUserQuestion` and let the partner run it. `deploy/deploy.sh` resets the VM checkout to `origin/main` (`deploy.sh:61-62`), so after the deploy the host has `deploy/host/*`, `scripts/ops/resource_watch.py`, `scripts/ops/archive_legacy_data.py` and the new `heartbeat_watch.sh`.
- **Production access** goes through `bash scripts/ops/ssh-hetzner.sh "<cmd>"` from the main checkout root, as root on the VM. The wrapper expands `$(...)` and `$1` locally inside the quoted string, so anything with a `$` goes on stdin through a quoted heredoc. Read-only commands need no asking. Every write (host file installs, the legacy `--apply`) runs under the `mirror-prod` skill; none of them changes a file that lives in the repo, so there is nothing to mirror back beyond this task's spec note.
- **Spec deviations to record (index `## Handoff`):** the resource step runs on the existing `*/5` heartbeat cron, not each minute; its state lives in its own `logs/resource_watch.state`, not in the heartbeat's state file.
- **Logrotate check (Handoff, part 4 writer):** after installing, `logrotate -d` must list the six patterns and print no `error:` line.
- Housekeeping runs daily at **21:30 UTC** inside the refresher's inner tick; its status file is `/opt/swing-bot/logs/housekeeping_status.json`.

- [ ] **Step 1: Hard gate — V261-1 merged and deployed**

```bash
git -C E:/Documents/Private/Projects/Discord-Bot fetch origin
git -C E:/Documents/Private/Projects/Discord-Bot grep -n "^PROCESS_ROLE" origin/main -- swingbot/config.py
git -C E:/Documents/Private/Projects/Discord-Bot grep -n "SWINGBOT_CONTAINER: refresher" origin/main -- docker-compose.yml
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T refresher python -c 'from swingbot import config; print(getattr(config, \"PROCESS_ROLE\", \"local\"))'"
```

Expected: one `PROCESS_ROLE` line, one `SWINGBOT_CONTAINER: refresher` line, and the VM printing `refresher`. Any other result: stop here, report `BLOCKED: V261-1 not merged/deployed` to the controller, change nothing.

- [ ] **Step 2: Before sizes (read-only, before the deploy)**

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
cd /opt/swing-bot
echo "== disk"; df -h /opt/swing-bot | tail -n 1
echo "== dirs"; du -sh exports logs data backups 2>/dev/null
echo "== telemetry"; ls -l data/scan_telemetry.jsonl; wc -l < data/scan_telemetry.jsonl
echo "== legacy"; ls -1d data/trades.json* data/journal.json* data/account.json* data/_backup_202608* 2>/dev/null | wc -l
echo "== journald"; journalctl --disk-usage
echo "== docker"; docker system df
echo "== fetch counts"; docker compose exec -T db psql -U swingbot -d swingbot -Atc "select count(*), min(hour) from market_fetch_counts"
EOF
```

Expected: one block per heading. Keep the output (paste it into the Results in Step 10). If the `psql` user or database name differs, read them from `docker compose exec -T db env | grep POSTGRES_` — never print `.env`.

- [ ] **Step 3: Merge, push, deploy**

Merge the worktree branch into `main` per the `worktree-lifecycle` skill (check for concurrent sessions first), push, and watch the CI run until green (CLAUDE.md § Pipeline watch; fix failing tests and re-run them alone). Then ask with `AskUserQuestion`: "v264 is merged and CI is green. Deploy it now with /deploy?" Options, recommended first: "Yes, I'll run /deploy now", "Not yet". Continue only after the partner reports the deploy done.

- [ ] **Step 4: Verify the deploy**

```bash
bash scripts/ops/ssh-hetzner.sh "docker inspect -f '{{.Name}} mem={{.HostConfig.Memory}} res={{.HostConfig.MemoryReservation}}' swing-bot swing-bot-admin swing-db swing-refresher"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && git log -1 --oneline && ls deploy/host scripts/ops/resource_watch.py scripts/ops/archive_legacy_data.py scripts/ops/housekeeping.py"
```

Expected: `mem=` of 1468006400 (1400m) for swing-bot, 1153433600 (1100m) for swing-bot-admin, 805306368 (768m, or V264-18's raised value) for swing-db, 1073741824 (1g) for swing-refresher, with reservations 734003200 / 786432000 / 209715200 / 419430400; the checkout at the merge commit; every listed file present.

- [ ] **Step 5: Install the host files (mirror-prod)**

Run the `mirror-prod` skill, then exactly the commands in `DEPLOY_HETZNER.md` § "Host files (v264)":

```bash
bash scripts/ops/ssh-hetzner.sh "install -m 0644 /opt/swing-bot/deploy/host/logrotate-swing-bot /etc/logrotate.d/swing-bot && install -d -m 0755 /etc/systemd/journald.conf.d && install -m 0644 /opt/swing-bot/deploy/host/journald-swing-bot.conf /etc/systemd/journald.conf.d/swing-bot.conf && systemctl restart systemd-journald"
bash scripts/ops/ssh-hetzner.sh "logrotate -d /etc/logrotate.d/swing-bot 2>&1 | tail -n 40; echo ==; logrotate -d /etc/logrotate.d/swing-bot 2>&1 | grep -c '^error:' || true; journalctl --disk-usage"
```

Expected: no output from the install; the dry run names `restic.log`, `pitr_backup.log`, `pitr_verify.log`, `backup.log`, `*_cron.log`, `heartbeat_watch.log`; the `error:` count after `==` is `0`; journald usage printed. A non-zero `error:` count: undo with the two commands in "Undoing the v264 host guardrails", fix `deploy/host/logrotate-swing-bot` in a separate commit with its `tests/scripts/test_host_files.py` expectation, and redeploy before continuing.

- [ ] **Step 6: The resource watch is live**

Wait for the next `*/5` heartbeat run (up to 5 minutes; use the Monitor tool with an until-loop, not a foreground `sleep`), then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && cat logs/resource_watch.state; echo; tail -n 5 logs/heartbeat_watch.log"
```

Expected: a JSON state with one key per container and the disk, all `ok` (memory under 80 %) and `housekeeping` `missing` (no run yet); no "Resource WARNING" post. A target already above 80 % posts once: record it in the Results and tell the partner, do not raise a limit here.

- [ ] **Step 7: Legacy archive (mirror-prod)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/archive_legacy_data.py --dry-run"
```

Expected: the list of legacy files and folders with sizes (about 34 `trades/journal/account.json*` copies plus four `_backup_202608*` folders, per the part 3 finding) and the archive path `backups/legacy/legacy-data-2026-12.tar.gz`; exit 0. Ask with `AskUserQuestion`: "The dry run lists <N> legacy paths (<size>). Archive them to backups/legacy/legacy-data-2026-12.tar.gz and delete the originals?" Options, recommended first: "Apply", "Not yet". On "Apply":

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/archive_legacy_data.py --apply && ls -l backups/legacy/ && python3 scripts/ops/archive_legacy_data.py --dry-run"
```

Expected: the apply reports the archive verified and the originals removed, exit 0; the archive is listed; the second dry run lists nothing (the rerun is a no-op). A non-zero exit means verification failed and nothing was deleted: stop, record the message, ask the partner.

- [ ] **Step 8: Housekeeping dry run**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T refresher python scripts/ops/housekeeping.py --dry-run"
```

Expected: one block per rule (`telemetry`, `chart_cache`, `full_history`, `growth_sims`, `trade_charts`, `market_fetch_counts`) with the paths or row counts it would remove, exit 0; no `ERROR` line. Keep the output for the Results. An `ERROR` line (exit 1): diagnose with `superpowers:systematic-debugging` before the 21:30 UTC run; a code fix is a new commit with its test, merged and deployed the same way.

- [ ] **Step 9: The first nightly run (after 21:30 UTC)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && cat logs/housekeeping_status.json; echo; grep -h 'housekeeping' logs/refresher*.log 2>/dev/null | tail -n 5"
```

Expected: `started` after 21:30 UTC today, `finished` set, `"outcome": "ok"`, each rule with `removed`, `bytes` and `"error": null`; one summary line in the refresher log. `"outcome": "error"`: run the `prod-incident` skill with the failing rule's `error` text before anything else. Five minutes later, `logs/resource_watch.state` shows `housekeeping` `ok`.

- [ ] **Step 10: After sizes and the frame cache readback**

Re-run Step 2's block (after sizes). Then the bot's memory and the cache size since the deploy:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - --since-deploy" < scripts/perf/analysis_phase_report.py
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'EOF'
cd /opt/swing-bot
python3 - <<'PY'
import json
rows = [json.loads(line) for line in open("data/scan_telemetry.jsonl", encoding="utf-8") if line.strip()]
scans = [r for r in rows if "normalized_frame_cache" in r]
last = scans[-1] if scans else {}
print("at", last.get("at"), "tickers", last.get("tickers"), "cache", last.get("normalized_frame_cache"), "rss_mb", last.get("rss_mb"))
PY
EOF
```

Expected: `rss_mb_max` over the scans since the deploy, and the last scan's `normalized_frame_cache` carrying `capacity` = `max(256, FRAME_CACHE_PER_TICKER × tickers)` (256 at 92 tickers with the multiplier 3).

- [ ] **Step 11: Write the Results**

In `docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md`, replace the line `_Filled after the first housekeeping run._` (keep V264-18's `### Pre-ship measurements (V264-18)` subsection below it) with the real values:

```markdown
### Rollout (V264-19, <date>)

Deployed <merge sha> (bot <version>) on <date>; V261-1 was live (`PROCESS_ROLE=refresher`).

| Measure | Before | After first nightly run |
|---|---|---|
| disk used (`/opt/swing-bot` volume) | <..> | <..> |
| `exports/` | <..> | <..> |
| `logs/` | <..> | <..> |
| `data/scan_telemetry.jsonl` | <size, lines> | <size, lines> (+ <k> monthly archives) |
| `data/` legacy files | <N> paths | archived to `backups/legacy/legacy-data-2026-12.tar.gz` (<size>) |
| journald | <..> | <..> |
| build cache (`docker system df`) | <..> | <..> |
| `market_fetch_counts` rows | <count, oldest> | <count, oldest> |

- First housekeeping run: <started> -> <finished>, `outcome=<ok>`; per rule
  removed/bytes: <telemetry ..., chart_cache ..., full_history ..., growth_sims ...,
  trade_charts ..., market_fetch_counts ...>. Dry-run plan recorded before it: <summary>.
- Host files installed; `logrotate -d` printed 0 `error:` lines; journald capped at 200M.
- Memory limits live (`docker inspect`): bot 1400m/700m, admin 1100m/750m,
  db <768m>/200m, refresher 1g/400m. Resource watch armed, all targets `ok`.
- Frame cache after the change, at <N> tickers: capacity <C>, bot `rss_mb_max`
  <value> MB since the deploy (before: V264-18's figure). Open: the same reading
  at the next watchlist step.
- **Deviation:** the host resource step runs on the existing `*/5` heartbeat
  cron, not each minute (the hysteresis and the 36 h staleness need nothing
  finer; `install_heartbeat_watch_cron.sh` and its tests pin `*/5`). Its
  per-target state lives in `logs/resource_watch.state`, beside the
  heartbeat's own state file, not inside it.
```

If any step ran differently from `DEPLOY_HETZNER.md` (a different install command, an extra flag, an extra check), correct the "Host files (v264)" paragraph or the "Undoing the v264 host guardrails" section in the same commit; otherwise leave it alone.

- [ ] **Step 12: Commit**

```bash
git add docs/superpowers/specs/2026-12-02-v264-resource-guardrails-design.md
git add docs/deploy/DEPLOY_HETZNER.md      # only if Step 11 corrected it
git commit -m "docs(v264): rollout results, first housekeeping run and before/after sizes (V264-19)"
```

Then run `/close-out` for v264 (standing permission once every task is merged; `bot patch` per the spec's `Bump:`), including its skill-alignment step for anything a skill cites here (`heartbeat_watch.sh`, `DEPLOY_HETZNER.md`, the frame cache).

