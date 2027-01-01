# v282 — Scan and issue a trade in under 30 seconds — Part 3: the analysis cache's size

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the analysis cache holds 320 entries and 115 tickers need more, so today every scan misses every
entry. V282-6 measures what an entry costs, V282-7 sizes the cache from the number of scanned symbols and stops it
from thrashing when full, V282-8 lets both lanes report their size, and V282-9 proves that neither this nor part 2's
digest changes a decision.

Order: V282-6 → V282-7 → V282-8 (also after V282-5b) → V282-9.

**Database.** V282-8's and V282-9's tests reach the test database in the shared `swing-db` container: run
`/replicate-prod-db` once per session first, and never two database test files at the same time in one worktree. A
*skipped* test there proves nothing. Never print a database URL.

# Phase A — Release A: the analysis cache's size

### Task V282-6: Bytes per cache entry

**Model:** sonnet — one measuring script, but its number becomes the memory ceiling.

**Files:**
- Create: `scripts/perf/structure_cache_footprint.py`
- Create: `tests/scripts/test_structure_cache_footprint.py`
- Modify: `docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md` (new last section `## Results`)

**Interfaces:**
- Consumes: `structure.ticker_prefixes(cache, ticker, df)`, `structure.StructureCache(max_entries)`,
  `daily_delta.read_daily(ticker)` (the file the scan reads), `data_store.clear_normalized_frame_cache()`; all existing.
- Produces: `ceiling_entries`, the number V282-7 writes into `MAX_ENTRIES_CEILING`.

Why not `rss_mb`, as `frame_cache_footprint.py` does: an entry is about 75 KB of small Python objects, which resident
memory shows too coarsely, and not at all on Windows. `tracemalloc` counts exactly what the entries hold.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_structure_cache_footprint.py`:

```python
"""v282 V282-6: what one analysis-cache entry holds, and how many fit 150 MB."""
import pytest

from scripts.perf import structure_cache_footprint as scf
from swingbot.core.marketdata import data_store
from swingbot.core.scanning import structure
from tests.scanning.test_mtf_gate import _structured_df

ENTRY = 100_000


@pytest.mark.parametrize("per_entry,expected", [
    (74_590, 2100),            # 2108 fit: rounded down to a multiple of 30
    (238_312, 660),            # the largest entry with which 200 tickers still fit
    (238_313, 630),
    (10 ** 9, 0),
])
def test_ceiling_is_the_largest_multiple_of_30_in_the_budget(per_entry, expected):
    assert scf.ceiling_entries(per_entry) == expected


def test_an_empty_measurement_has_no_ceiling():
    with pytest.raises(ValueError, match="bytes_per_entry"):
        scf.ceiling_entries(0)


@pytest.mark.parametrize("tickers,per_ticker,expected", [(200, 3.0, 660), (115, 3.0, 380), (200, 2.5, 550)])
def test_entries_include_the_ten_percent(tickers, per_ticker, expected):
    assert scf.entries_for(tickers, per_ticker) == expected


def _fake_build(cache, ticker, frame):
    for unit in "abc":
        cache.put((ticker, unit, (1,)), bytearray(ENTRY))


def _hooks(frames, build=_fake_build):
    return {"load": frames.get, "cache_factory": lambda: structure.StructureCache(1000),
            "build": build, "clear_frames": lambda: None}


def test_measure_divides_what_the_cache_holds_by_its_entries():
    got = scf.measure(["A", "GONE", "B"], **_hooks({"A": "frame", "B": "frame"}))
    assert (got["tickers"], got["frames_loaded"], got["entries"]) == (3, 2, 6)
    assert set(got["sizes"]) == {"A", "B"}
    values = scf.report(got)
    assert values["bytes_per_entry"] == pytest.approx(ENTRY, rel=0.02)
    assert values["entries_per_ticker"] == 3.0
    assert values["mb_for_200_tickers"] == pytest.approx(660 * ENTRY / 2 ** 20, rel=0.02)


def test_garbage_from_the_build_is_not_counted():
    def wasteful(cache, ticker, frame):
        cycle = [bytearray(5 * ENTRY)]
        cycle.append(cycle)                     # only the garbage collector frees it
        _fake_build(cache, ticker, frame)
    got = scf.report(scf.measure(["A", "B"], **_hooks({"A": 1, "B": 1}, wasteful)))
    assert got["bytes_per_entry"] == pytest.approx(ENTRY, rel=0.02)


def test_the_live_hooks_build_every_unit_from_the_scans_own_file(monkeypatch):
    from swingbot.core.marketdata import daily_delta
    monkeypatch.setattr(daily_delta, "read_daily", lambda ticker: _structured_df())
    got = scf.measure(["AAA", "BBB"], **scf._live_hooks())
    assert got["entries"] == 2 * len(structure.PREFIX_UNITS) and got["held"] > 0
    assert data_store.normalized_frame_cache_stats()["entries"] == 0


def test_main_prints_the_values_and_honours_the_frame_limit(monkeypatch, capsys):
    monkeypatch.setattr(scf, "_live_hooks", lambda: _hooks({"A": 1, "B": 1, "C": 1}))
    assert scf.main(["--tickers", "a,b, c", "--frames", "2"]) == 0
    out = capsys.readouterr().out
    assert "frames_loaded=2\nentries=6\nentries_per_ticker=3.0\n" in out
    assert "ceiling_entries=" in out and "heaviest=" in out


def test_main_exits_2_when_no_frame_was_found(monkeypatch, capsys):
    monkeypatch.setattr(scf, "_live_hooks", lambda: _hooks({}))
    assert scf.main(["--tickers", "GONE"]) == 2
    assert "missing=GONE" in capsys.readouterr().out
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/scripts/test_structure_cache_footprint.py
```

Expected: `ImportError: cannot import name 'structure_cache_footprint'`.

- [ ] **Step 3: Write the script**

Create `scripts/perf/structure_cache_footprint.py`:

```python
#!/usr/bin/env python3
"""v282 V282-6: bytes per analysis-cache entry, and the entry ceiling that fits 150 MB.

Reads each ticker's daily frame from the cache file the scan uses, builds its cache
entries exactly as the scan does (structure.ticker_prefixes) and divides the memory
Python still holds afterwards (tracemalloc) by the entries. Unlike rss_mb this works
on any platform and leaves the frames themselves out.

    python scripts/perf/structure_cache_footprint.py [--frames N] [--tickers A,B]

Frames come from ./market_data, so last night's production copy is measured with no
load on the server by running it from backups/:
    cd backups && python ../scripts/perf/structure_cache_footprint.py --tickers AAPL,GC=F

Tickers default to the watchlist (Postgres). Prints key=value lines, the tickers without a
file and the heaviest ones; exits 2 when no entry was built.
"""
from __future__ import annotations

import argparse
import gc
import math
import os
import sys
import tracemalloc
from typing import Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

BUDGET_MB = 150.0
MB = 2 ** 20
TICKERS_TO_FIT = 200
SPARE = 1.1             # the 10 % derived_capacity adds (structure.py)
ROUND_TO = 30
KEYS = ("tickers", "frames_loaded", "entries", "entries_per_ticker", "bytes_per_entry",
        "mb_for_200_tickers", "ceiling_entries")


def entries_for(tickers: int, per_ticker: float) -> int:
    """Entries a watchlist of `tickers` symbols is given: its own plus 10 %."""
    return math.ceil(round(tickers * per_ticker * SPARE, 6))


def ceiling_entries(bytes_per_entry: float, budget_mb: float = BUDGET_MB) -> int:
    """The largest multiple of 30 whose entries stay under the budget."""
    if bytes_per_entry <= 0:
        raise ValueError(f"need bytes_per_entry > 0, got {bytes_per_entry}")
    return int(budget_mb * MB / bytes_per_entry) // ROUND_TO * ROUND_TO


def _held_bytes(clear_frames: Callable[[], None]) -> int:
    clear_frames()
    gc.collect()
    return tracemalloc.get_traced_memory()[0]


def measure(tickers, *, load: Callable, cache_factory: Callable, build: Callable,
            clear_frames: Callable[[], None]) -> dict:
    """Build every ticker's entries into one cache; report what they hold."""
    frames = [(ticker, load(ticker)) for ticker in tickers]
    frames = [(ticker, frame) for ticker, frame in frames if frame is not None]
    if frames:
        build(cache_factory(), *frames[0])     # lazy imports and memos are not entries
    cache, sizes = cache_factory(), {}
    tracemalloc.start()
    try:
        before = first = _held_bytes(clear_frames)
        for ticker, frame in frames:
            build(cache, ticker, frame)
            after = _held_bytes(clear_frames)
            sizes[ticker], before = after - before, after
    finally:
        tracemalloc.stop()
    entries = int(cache.stats()["cache_entries"])
    return {"tickers": len(tickers), "frames_loaded": len(frames), "entries": entries,
            "held": before - first, "sizes": sizes}


def report(measured: dict) -> dict:
    """The printed values; the ones that need an entry are None without one."""
    entries, loaded = measured["entries"], measured["frames_loaded"]
    out = {**dict.fromkeys(KEYS), **{k: measured[k] for k in ("tickers", "frames_loaded", "entries")}}
    if not entries or measured["held"] <= 0:
        return out
    per_entry, per_ticker = measured["held"] / entries, entries / loaded
    out["bytes_per_entry"] = round(per_entry)
    out["entries_per_ticker"] = round(per_ticker, 2)
    out["mb_for_200_tickers"] = round(entries_for(TICKERS_TO_FIT, per_ticker) * per_entry / MB, 1)
    out["ceiling_entries"] = ceiling_entries(per_entry)
    return out


def _live_hooks() -> dict:
    from swingbot.core.marketdata import daily_delta, data_store
    from swingbot.core.scanning import structure
    return {"load": daily_delta.read_daily, "cache_factory": lambda: structure.StructureCache(10 ** 6),
            "build": structure.ticker_prefixes, "clear_frames": data_store.clear_normalized_frame_cache}


def _tickers(spec: str | None) -> list[str]:
    if spec:
        return [t.strip().upper() for t in spec.split(",") if t.strip()]
    from swingbot.core.marketdata.watchlist import load_watchlist
    return list(load_watchlist())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--frames", type=int, default=None, help="measure at most N tickers")
    parser.add_argument("--tickers", default=None, help="comma list; default: the watchlist")
    args = parser.parse_args(argv)
    tickers = _tickers(args.tickers)[: args.frames or None]
    measured = measure(tickers, **_live_hooks())
    values = report(measured)
    for key in KEYS:
        print(f"{key}={values[key]}")
    print("missing=" + ",".join(t for t in tickers if t not in measured["sizes"]))
    heaviest = sorted(measured["sizes"].items(), key=lambda kv: -kv[1])[:5]
    print("heaviest=" + ",".join(f"{ticker}:{size}" for ticker, size in heaviest))
    return 0 if values["ceiling_entries"] else 2


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_structure_cache_footprint.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate prints `VERDICT: PASS`.

- [ ] **Step 5: Measure production's frames, on this machine**

The nightly `/backup-pull` leaves production's `market_data/` in the main checkout's `backups/`. Measure that copy, not
the server: the script would compete with the scan for its core during v281's measurement. The ticker list comes from
the local replica (`/replicate-prod-db` if it is older than a day).

```bash
SCRIPT="$(pwd)/scripts/perf/structure_cache_footprint.py"
MAIN="$(cd "$(git rev-parse --git-common-dir)/.." && pwd)"
ls -lt "$MAIN/backups/market_data/daily_alpaca" | sed -n 2p      # its date: last night's pull
TICKERS="$(python - <<'PY'
import sqlalchemy as sa
from scripts.dev import swing_db
with sa.create_engine(swing_db.local_url("swingbot_prod_replica")).connect() as conn:
    print(",".join(row[0] for row in conn.execute(sa.text("SELECT ticker FROM watchlist ORDER BY 1"))))
PY
)"
(cd "$MAIN/backups" && python "$SCRIPT" --tickers "$TICKERS")
```

Expected, as measured on 2027-01-01 while this plan was written (a later copy moves the figures by a few percent):

```text
tickers=115
frames_loaded=113
entries=339
entries_per_ticker=3.0
bytes_per_entry=74702
mb_for_200_tickers=47.0
ceiling_entries=2100
missing=XAGUSD,XAUUSD
heaviest=COHR:665850,MSTR:654776,ONDS:647250,QBTS:618555,SMCI:539889
```

`missing` must list only the spot metals, which have no daily file. Any other name means the copy is incomplete: pull
it again before trusting the average.

**Stop rule:** `ceiling_entries` under 660 means 200 tickers do not fit 150 MB. Then do not start V282-7. Report the
printed block to the controller, who asks the partner.

- [ ] **Step 6: Record the numbers in the spec**

The spec has no Results section yet. Add it at the very end of the file, so later tasks append below it:

```markdown
## Results

### Bytes per analysis-cache entry (V282-6)

`scripts/perf/structure_cache_footprint.py` over production's own daily files (nightly copy of <date>) and its
115-ticker watchlist, 113 with a file:

| Measure | Value |
|---|---|
| Entries per ticker | 3.0 |
| Bytes per entry, average | <bytes_per_entry> |
| 200 tickers plus 10 % (660 entries) | <mb_for_200_tickers> MB |
| Largest multiple of 30 under 150 MB (the ceiling) | <ceiling_entries> |
| Heaviest ticker | <first of heaviest>, in KB |

Almost every file covers two years. A ticker whose file holds its full history needs about 1.5 MB instead of 0.2 MB,
so a watchlist of mostly such tickers would pass 150 MB before the ceiling. `rss_mb` in the scan telemetry shows it.
```

Fill each `<...>` from Step 5's output.

- [ ] **Step 7: Commit**

```bash
git add scripts/perf/structure_cache_footprint.py tests/scripts/test_structure_cache_footprint.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): measure what an analysis cache entry holds"
git add docs/superpowers/specs/2027-01-01-v282-scan-and-issue-under-30s-design.md
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "docs(v282): analysis cache footprint results"
```

### Task V282-7: Capacity, ceiling and admission

**Model:** opus — a shared cache behind every analysis; a wrong key match or a wrong size costs decisions or memory.

**Files:**
- Create: `tests/analysis_cache/test_cache_capacity.py`
- Modify: `swingbot/core/scanning/structure.py:1-9` (docstring), `:26`, `:42-73`, `:97-100`, `:140-158`
- Unedited and green: `tests/analysis_cache/test_structure_cache.py`

**Interfaces:**
- Consumes: V282-6's `ceiling_entries`.
- Produces, for V282-8:
  - `MAX_ENTRIES_CEILING: int`, `ENTRIES_PER_TICKER = 3`, `LANES = ("base", "short")`
  - `derived_capacity(base: int, short: int, setting: int) -> int`
  - `set_lane_tickers(lane: str, count: int) -> None`; `ValueError` on an unknown lane
  - `current_capacity() -> int`
  - `StructureCache(max_entries, ceiling=MAX_ENTRIES_CEILING)` with `.lane_tickers: dict[str, int]`
  - `cache_for_mode(mode)` and `apply_config_change(changed)` keep their signatures

Decisions the code carries:

- **One version per ticker and unit, at every size.** Today a new session's entry is added and the old one stays until
  the LRU drops it. With a full cache that would either evict other tickers each morning or, at the ceiling, block them
  with dead entries. So the cache is keyed by (ticker, unit) and compares the whole key on a read. Eviction below the
  ceiling is still least-recently-used.
- **The lane sizes live on the cache object,** not in module globals: a test that swaps in a fresh cache gets fresh
  lane sizes, and the existing tests stay unedited.
- **The reload clears before it resizes,** so a reload never counts evictions.
- The warning at the ceiling is a plain `log.warning`: nothing failed, so there is nothing for `swallowed()` to count.

- [ ] **Step 1: Write the failing tests**

Create `tests/analysis_cache/test_cache_capacity.py`:

```python
"""v282: the analysis cache is sized from both lanes, and a full one keeps what it holds."""
import logging

import pytest

from swingbot import config
from swingbot.core.scanning import structure
from swingbot.core.scanning.structure import StructureCache, derived_capacity

CEILING = structure.MAX_ENTRIES_CEILING
UNITS = tuple(unit.name for unit in structure.PREFIX_UNITS)


@pytest.fixture
def live(monkeypatch):
    """A fresh live cache (its lane sizes at zero) under the shipped setting."""
    cache = StructureCache(320)
    monkeypatch.setattr(structure, "STRUCTURE_CACHE", cache)
    monkeypatch.setattr(config, "STRUCTURE_CACHE_MAX", 320)
    return cache


def _scan(cache, tickers, version=1):
    """One lane's pass: look each unit up, store it on a miss. Returns the hits."""
    hits = 0
    for ticker in tickers:
        for unit in UNITS:
            key = (ticker, unit, (version,))
            if cache.get(key) is None:
                cache.put(key, ("value", ticker, version))
            else:
                hits += 1
    return hits


def _names(n, prefix="T"):
    return [f"{prefix}{i}" for i in range(n)]


# --- the size -----------------------------------------------------------------------

@pytest.mark.parametrize("base,short,setting,expected", [
    (0, 0, 320, 320),                  # nothing scanned yet: the setting
    (96, 0, 320, 320),                 # 316.8, rounded up to 317: still the setting
    (115, 0, 320, 380),                # 379.5
    (115, 50, 320, 545),               # 544.5
    (200, 0, 320, 660),                # exactly 660, no float dust
    (200, 50, 1000, 1000),             # a larger setting wins
    (700, 0, 320, CEILING),            # the ceiling bounds the derived size ...
    (1, 0, 20_000, CEILING),           # ... and the setting
    (200, 50, 0, 0),                   # 0 = no cache, whatever is scanned
])
def test_derived_capacity(base, short, setting, expected):
    assert derived_capacity(base, short, setting) == expected


def test_the_constants_fit_the_units_and_the_spec():
    assert structure.ENTRIES_PER_TICKER == len(UNITS) == 3
    assert CEILING % 30 == 0 and CEILING >= 660        # 200 tickers fit, in whole tickers


def test_an_unknown_lane_is_an_error(live):
    with pytest.raises(ValueError, match="outlook"):
        structure.set_lane_tickers("outlook", 3)


def test_every_path_applies_the_same_size(live, monkeypatch):
    structure.set_lane_tickers("base", 115)
    structure.set_lane_tickers("short", 50)
    assert structure.current_capacity() == 545
    assert structure.cache_for_mode("on").max_entries == 545
    monkeypatch.setattr(config, "MIN_RISK_REWARD_RATIO", 2.0)
    structure.apply_config_change({"MIN_RISK_REWARD_RATIO": (1.5, 2.0)})
    assert live.max_entries == 545
    structure.apply_config_change({"STRUCTURE_CACHE_MAX": (300, 320)})
    assert live.max_entries == 545                      # not back to 320
    structure.set_lane_tickers("base", 40)              # a shorter list gives memory back
    assert structure.cache_for_mode("on").max_entries == 320


def test_zero_still_means_no_cache(live, monkeypatch):
    monkeypatch.setattr(config, "STRUCTURE_CACHE_MAX", 0)
    structure.set_lane_tickers("base", 115)
    cache = structure.cache_for_mode("on")
    assert _scan(cache, _names(5)) == _scan(cache, _names(5)) == 0
    assert cache.stats()["cache_entries"] == 0


# --- one version per ticker and unit ----------------------------------------------------

def test_a_new_session_replaces_a_tickers_entries(live):
    names = _names(100)                                 # 300 entries; two sessions need 600
    _scan(live, names)
    _scan(live, names, version=2)
    assert live.stats()["cache_entries"] == 300 and live.stats()["cache_evictions"] == 0
    assert live.get(("T0", UNITS[0], (1,))) is None     # the old version is gone ...
    assert live.get(("T0", UNITS[0], (2,))) == ("value", "T0", 2)


def test_below_the_ceiling_it_is_still_an_lru():
    cache = StructureCache(3, ceiling=6)
    _scan(cache, ["A", "B"])
    assert cache.stats()["cache_evictions"] == 3
    assert _scan(cache, ["B"]) == 3


# --- at the ceiling -----------------------------------------------------------------------

def test_at_the_ceiling_the_admitted_tickers_keep_hitting(caplog):
    cache = StructureCache(10 ** 6, ceiling=30)         # the ceiling caps the size: 10 tickers
    names = _names(12)
    with caplog.at_level(logging.WARNING, logger=structure.__name__):
        _scan(cache, names)
        assert [_scan(cache, names) for _ in range(3)] == [30, 30, 30]
        _scan(cache, names, version=2)                  # the next session
        assert _scan(cache, names, version=2) == 30
    assert cache.max_entries == 30
    assert cache.stats()["cache_entries"] == 30 and cache.stats()["cache_evictions"] == 0
    (record,) = caplog.records                          # one warning, not one per refusal
    assert "ceiling of 30 entries, covering 10 ticker(s)" in record.getMessage()


def test_growing_to_the_ceiling_keeps_what_is_held():
    cache = StructureCache(15, ceiling=30)
    _scan(cache, _names(5))
    cache.resize(100)
    assert cache.max_entries == 30
    assert _scan(cache, _names(10)) == 15 and _scan(cache, _names(12)) == 30


def test_a_cleared_full_cache_admits_again():
    cache = StructureCache(30, ceiling=30)
    _scan(cache, _names(10, "OLD"))
    assert _scan(cache, ["NEW"]) == _scan(cache, ["NEW"]) == 0
    cache.clear()                                       # any settings change or a restart
    _scan(cache, ["NEW"])
    assert _scan(cache, ["NEW"]) == 3
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/analysis_cache/test_cache_capacity.py
```

Expected: `ImportError: cannot import name 'derived_capacity'`.

- [ ] **Step 3: The sizes**

In `swingbot/core/scanning/structure.py`, end the module docstring with:

```python
v282: the cache is sized from the symbols both lanes scan (``current_capacity``),
never below ``STRUCTURE_CACHE_MAX`` and never above ``MAX_ENTRIES_CEILING``.
```

Below `DEFAULT_MAX_ENTRIES = 320` add the constants. `2100` is the number measured while planning: write the
`ceiling_entries` from the spec's Results (V282-6) instead if it differs.

```python
ENTRIES_PER_TICKER = 3        # len(PREFIX_UNITS), pinned by test_cache_capacity.py
#: v282: what fits 150 MB at the measured bytes per entry (scripts/perf/
#: structure_cache_footprint.py; numbers in the v282 spec's Results).
MAX_ENTRIES_CEILING = 2100
LANES = ("base", "short")
```

Above `class StructureCache` add:

```python
def derived_capacity(base: int, short: int, setting: int) -> int:
    """v282: entries to keep for `base` watchlist tickers and `short` SHORT-lane symbols:
    three each plus 10 %, at least `setting`, at most the ceiling. 0 stays "no cache"."""
    if setting <= 0:
        return 0
    wanted = ENTRIES_PER_TICKER * (base + short)
    return min(max(setting, (wanted * 11 + 9) // 10), MAX_ENTRIES_CEILING)


def _slot(key):
    """What a key is a version of: (ticker, unit) for a cache key, else the key itself."""
    return key[:2] if isinstance(key, tuple) and len(key) > 2 else key
```

The 10 % is integer arithmetic on purpose: `math.ceil(870 * 1.1)` is 958, not 957.

- [ ] **Step 4: The cache**

Replace `StructureCache` from its docstring down to and including `put` with:

```python
class StructureCache:
    """Bounded, lock-guarded LRU. ``None`` is never stored: a ``None`` get is a miss.

    v282: it holds one version per (ticker, unit), so a new session's entry replaces the
    old one instead of pushing another ticker out. At ``ceiling`` it stops admitting new
    tickers rather than evicting: a scan over an overflowing LRU misses every time."""

    def __init__(self, max_entries: int = DEFAULT_MAX_ENTRIES, ceiling: int = MAX_ENTRIES_CEILING):
        self._lock = threading.Lock()
        self._entries: OrderedDict = OrderedDict()      # slot -> (key, value)
        self._ceiling = ceiling
        self._max = self._bounded(max_entries)
        self._full_warned = False
        self._generation = store_generation.generation("settings")
        self._hits = self._misses = self._evictions = 0
        self.prefix_build_s = 0.0
        self.lane_tickers = dict.fromkeys(LANES, 0)     # symbols per lane, as last scanned

    @property
    def max_entries(self) -> int:
        return self._max

    def _bounded(self, max_entries: int) -> int:
        return min(max(int(max_entries), 0), self._ceiling)

    def get(self, key):
        with self._lock:
            held_key, value = self._entries.get(_slot(key), (_MISSING, None))
            if held_key is _MISSING or held_key != key:
                self._misses += 1
                return None
            self._entries.move_to_end(_slot(key))
            self._hits += 1
            return value

    def put(self, key, value) -> None:
        if value is None:
            return
        with self._lock:
            slot = _slot(key)
            refused = slot not in self._entries and self._at_ceiling_locked()
            if not refused:
                self._entries[slot] = (key, value)
                self._entries.move_to_end(slot)
                self._evict_locked()
        if refused:
            self._warn_full()

    def _at_ceiling_locked(self) -> bool:
        return self._max >= self._ceiling and len(self._entries) >= self._max

    def _warn_full(self) -> None:
        """Once per process: how many tickers the full cache covers."""
        with self._lock:
            if self._full_warned:
                return
            self._full_warned = True
            covered = len({slot[0] for slot in self._entries if isinstance(slot, tuple)})
        log.warning("analysis cache: full at its ceiling of %d entries, covering %d ticker(s); "
                    "the others are computed uncached every scan", self._ceiling, covered)
```

In `resize` replace `self._max = max(int(max_entries), 0)` with:

```python
            self._max = self._bounded(max_entries)
```

`get_or_build`, `clear`, `sync_config`, `stats`, `reset_counters` and `_evict_locked` stay as they are: they work on
the entries' order and count, which have not changed.

- [ ] **Step 5: One size for every caller**

Above `cache_for_mode` add the two functions, then replace `cache_for_mode` and `apply_config_change`:

```python
def set_lane_tickers(lane: str, count: int) -> None:
    """v282: how many symbols `lane` ("base" or "short") scans; the next
    ``cache_for_mode`` sizes the cache for both lanes together."""
    if lane not in LANES:
        raise ValueError(f"unknown lane {lane!r}, expected one of {LANES}")
    STRUCTURE_CACHE.lane_tickers[lane] = max(int(count), 0)


def current_capacity() -> int:
    """The one size every caller applies; ``STRUCTURE_CACHE_MAX`` alone never is."""
    lanes = STRUCTURE_CACHE.lane_tickers
    return derived_capacity(lanes["base"], lanes["short"],
                            int(getattr(config, "STRUCTURE_CACHE_MAX", DEFAULT_MAX_ENTRIES)))


def cache_for_mode(mode: str) -> StructureCache | None:
    """The live cache for ``on``, synced to the current config and lane sizes; ``None``
    otherwise. Called once per scan, never per ticker."""
    if mode != "on":
        return None
    STRUCTURE_CACHE.sync_config(store_generation.generation("settings"), current_capacity())
    return STRUCTURE_CACHE


def apply_config_change(changed: dict) -> None:
    """Reload hook: any changed setting clears the whole cache (no hand-kept
    field list) and applies ``current_capacity()``, so a reload keeps the derived size."""
    if not changed:
        return
    STRUCTURE_CACHE.clear()
    STRUCTURE_CACHE.resize(current_capacity())
    log.info("analysis cache cleared: %d setting(s) changed", len(changed))
```

- [ ] **Step 6: Run the tests; they must pass**

```bash
for t in test_cache_capacity test_structure_cache test_analysis_cache_wiring test_analysis_cache_property \
         test_analysis_cache_telemetry; do
  python scripts/dev/testrun.py file tests/analysis_cache/$t.py || break
done
python scripts/dev/testrun.py file tests/market/test_prefix_units.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, every file but the new one unedited; `test_analysis_cache_wiring.py` compares against
`v245_scan_one_golden.json`, which is never refreshed. The gate prints `VERDICT: PASS`. (One telemetry test is skipped
on Windows; it needs `/proc`.)

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/structure.py tests/analysis_cache/test_cache_capacity.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): analysis cache sized from the watchlist, with a memory ceiling"
```

### Task V282-8: Both lanes report their size

**Model:** sonnet — three call sites and a help text, proved by running both lanes over one cache.

**Files:**
- Create: `tests/analysis_cache/test_cache_lanes.py`
- Modify: `swingbot/core/scanning/scan_run.py:396-397` (`_size_frame_cache`)
- Modify: `swingbot/core/scanning/short_run.py:40` (import), `:508-543` (`_sync_run_short_scan`)
- Modify: `swingbot/config.py:1575-1579` (label and help text)

**Interfaces:**
- Consumes (V282-7): `structure.set_lane_tickers(lane, count)`, `StructureCache.lane_tickers`, `cache_for_mode`.
- Produces: nothing by name. V282-13 (part 4) edits both functions afterwards and keeps `_size_frame_cache(tickers)`
  above its admission step, so the cache is sized for warming tickers too.

V282-5b has edited both scan files: find the anchors by the quoted text, not by line. The base lane reports before its
crawl and reads the cache after it. The SHORT lane must report before `_scan_context`, which reads the cache. A lane
that does not run keeps its last count, so the base scan that follows a SHORT run does not shrink the cache.

- [ ] **Step 1: Write the failing tests**

Create `tests/analysis_cache/test_cache_lanes.py`:

```python
"""v282: both lanes report their size, so neither pushes the other out of the analysis cache."""
import dataclasses

import pytest

from swingbot import config
from swingbot.core.scanning import analyze, scan_run, short_run, structure
from swingbot.core.scanning.structure import StructureCache
from tests.scanning.test_short_lane_scan import CANDIDATE, both_directions, frame, lane  # noqa: F401

SHORT = [f"S{i}" for i in range(50)]                    # SHORT_UNIVERSE_MAX_SYMBOLS
UNITS = len(structure.PREFIX_UNITS)


@pytest.fixture
def cache(monkeypatch):
    fresh = StructureCache(320)
    monkeypatch.setattr(structure, "STRUCTURE_CACHE", fresh)
    monkeypatch.setattr(config, "STRUCTURE_CACHE_MAX", 320)
    monkeypatch.setattr(config, "ANALYSIS_CACHE", "on")
    return fresh


@pytest.fixture
def short_lane(lane, monkeypatch):                      # noqa: F811
    """The real `_sync_run_short_scan` over 50 candidates; an analysis is its prefix lookups."""
    candidates = [dataclasses.replace(CANDIDATE, ticker=name) for name in SHORT]
    monkeypatch.setattr(scan_run, "build_extra_candidates", lambda *a, **k: list(candidates))

    def analyse(candidate, df, ctx, horizons):
        structure.ticker_prefixes(ctx.structure, candidate.ticker, frame(n=60))
        return []
    monkeypatch.setattr(analyze, "scan_extra_candidate", analyse)
    return lambda: short_run._sync_run_short_scan(False)


def _base_lane(names, bars=60):
    """A base scan's cache calls, in its order; returns the counters telemetry would carry."""
    scan_run._size_frame_cache(names)
    _mode, cache = scan_run._start_analysis_cache()
    df = frame(n=bars)
    for name in names:
        structure.ticker_prefixes(cache, name, df)
    return cache.stats()


@pytest.mark.parametrize("n,capacity", [(115, 545), (200, 825)])
def test_base_short_base_hits_every_entry(cache, short_lane, n, capacity):
    names = [f"T{i}" for i in range(n)]
    assert _base_lane(names)["cache_misses"] == n * UNITS
    short_lane()
    assert cache.lane_tickers == {"base": n, "short": 50}
    assert cache.max_entries == capacity
    assert cache.stats()["cache_entries"] == (n + 50) * UNITS
    assert _base_lane(names) == {"cache_hits": n * UNITS, "cache_misses": 0,
                                 "cache_evictions": 0, "cache_entries": (n + 50) * UNITS}
    cache.reset_counters()
    short_lane()
    assert cache.stats()["cache_hits"] == 50 * UNITS and cache.stats()["cache_evictions"] == 0


def test_a_reload_between_two_scans_keeps_the_size(cache, short_lane):
    names = [f"T{i}" for i in range(115)]
    _base_lane(names)
    short_lane()
    structure.apply_config_change({"MIN_RISK_REWARD_RATIO": (1.5, 2.0)})
    assert cache.max_entries == 545 and cache.stats()["cache_entries"] == 0
    _base_lane(names)
    assert _base_lane(names)["cache_hits"] == 115 * UNITS


def test_the_next_session_evicts_nothing(cache):
    names = [f"T{i}" for i in range(115)]
    _base_lane(names)
    stats = _base_lane(names, bars=61)                  # one more bar: every prefix moved
    assert (stats["cache_hits"], stats["cache_misses"], stats["cache_evictions"]) == (0, 345, 0)
    assert stats["cache_entries"] == 345


def test_with_the_cache_off_the_lanes_only_note_their_size(cache, short_lane, monkeypatch):
    monkeypatch.setattr(config, "ANALYSIS_CACHE", "off")
    scan_run._size_frame_cache(["A", "B"])
    short_lane()
    assert scan_run._start_analysis_cache() == ("off", None)
    assert cache.stats()["cache_entries"] == 0 and cache.lane_tickers == {"base": 2, "short": 50}
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/analysis_cache/test_cache_lanes.py
```

Expected: 0 skipped, and `test_base_short_base_hits_every_entry` fails on
`assert {'base': 0, 'short': 0} == {'base': 115, 'short': 50}`.

- [ ] **Step 3: The base lane**

In `swingbot/core/scanning/scan_run.py`:

```python
def _size_frame_cache(tickers: list) -> None:
    """v264: size the parsed-frame cache to this scan's symbols (3 per ticker, floor 256).
    v282: and tell the analysis cache how many symbols the base lane has."""
    analysis_structure.set_lane_tickers("base", len(tickers))
```

The rest of the function stays. `analysis_structure` is the module's existing name for `structure`.

- [ ] **Step 4: The SHORT lane**

In `swingbot/core/scanning/short_run.py` add `structure` to the package import:

```python
from . import (analyze, dedup, fetch, intraday_gate, intraday_scan, lane_overlap, qualify,
               regime_scan, rejection_recorder, runstate, scan_run, shock_scan, short_funnel,
               structure, telemetry)
```

In `_sync_run_short_scan`, replace the `symbols = ...` line and the `_monitor_stranded` call below it. The lines
between them do not change:

```python
    candidate_tickers = {c.ticker for c in candidates}
    structure.set_lane_tickers("short", len(candidate_tickers))   # v282: before _scan_context reads the cache
    symbols = sorted(candidate_tickers | set(_open_extra_tickers(base_tickers)))
    live_prices = fetch._fetch_live_prices(symbols, None) if symbols else {}
    ctx = _scan_context(reference, params, live_prices, regime)
    _monitor_stranded(base_tickers, candidate_tickers, extra_frames, live_prices, ctx, funnel)
```

- [ ] **Step 5: The setting's help text**

In `swingbot/config.py` (the key, type, default and bounds stay):

```python
    Field("STRUCTURE_CACHE_MAX", "STRUCTURE_CACHE_MAX", "Universe & Scanning",
          "Analysis cache entries (minimum)",
          type="number", default="320", min=0, max=20000, step=10,
          help="v245. Fewest entries the analysis cache keeps. Since v282 it grows by itself to three "
               "per scanned ticker plus 10 %, up to a fixed memory ceiling that also caps this value, "
               "so a longer watchlist needs no change here. 0 = no cache (same alerts, slower scans)."),
```

`docs/claude/known-traps.md` and `.env.example` still describe the old size; V282-15 updates them.

- [ ] **Step 6: Run the tests; they must pass**

```bash
for t in tests/analysis_cache/test_cache_lanes.py tests/analysis_cache/test_structure_cache.py \
         tests/analysis_cache/test_analysis_cache_wiring.py tests/marketdata/test_frame_cache_capacity.py \
         tests/scanning/test_short_lane_scan.py tests/scanning/test_short_funnel.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped, no existing test edited; the gate prints `VERDICT: PASS`.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py tests/analysis_cache/test_cache_lanes.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): both lanes report their size to the analysis cache"
git add swingbot/config.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "docs(v282): STRUCTURE_CACHE_MAX is a minimum now"
```

### Task V282-9: Same decisions on the live path

**Model:** opus — the pinned proof that this release changes no trade; a comparison that cannot fail would be worthless.

**Files:**
- Create: `tests/scanning/test_same_decisions_live_path.py`
- No production code.

**Interfaces:**
- Consumes: `trade_digest.install()`, `uninstall()`, `stats()` (V282-4), `TradeLog.level_stats` (V282-5),
  `StructureCache(max_entries)` (V282-7), both lanes' sizing (V282-8). Existing helpers: `_scan_env`, `_Store`
  (`test_scan_rebuild_wiring.py`), `_wave_frame` (`v245_golden_cases.py`), `seed_trade`, `seed_store`.
- Produces: the proof V282-17 names before release A is pushed.

How the test stays honest:

- It compares **everything** the scan decided, minus a named list of ids and wall-clock stamps. A new volatile field
  turns the test red and is added to `VOLATILE` only after looking at it.
- `_assert_a_real_decision` demands three logged trades, non-zero shares, a Kelly size inside its clamp, and a level
  that came from a cached trendline.
- `decide` checks that the digest answered (`refreshes > 0`, no fallback) exactly when it was installed, and the last
  run must hit every cache entry.

- [ ] **Step 1: Write the test**

Create `tests/scanning/test_same_decisions_live_path.py`:

```python
"""v282: the trade digest and the sized analysis cache change no decision of the live scan.

The replay fixtures never read the trade log, so they cannot show this. Here the real
`_sync_run_scan` and the real SHORT lane run over the same frames and the same trade table,
with the digest and the cache off and on, and everything they decide must be equal: items,
scores, plans, logged trades with their shares and shadow sizing, and the track record each
alert shows. Needs the test database."""
import dataclasses
import datetime as dt

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.db import engine as engine_module
from swingbot.core.db.schema import METADATA
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.marketdata import data, universe
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.scanning import (dedup, engine, fetch, requote as requote_mod, scan_run, short_run,
                                    structure)
from swingbot.core.scanning.short_candidates import ShortCandidate
from swingbot.core.scanning.structure import StructureCache
from swingbot.core.tracking import trade_digest
from tests.scanning.test_scan_rebuild_wiring import _scan_env, _Store
from tests.scanning.v245_golden_cases import _wave_frame
from tests.store_seed import seed_store
from tests.tracking.test_trade_log_narrow_reads import seed_trade

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")


def _frame(seed):
    """Waves with a volume spike at each turn: confirmed pivots, so trendlines carry levels."""
    return _wave_frame(420, seed=seed, drift=0.0004, end="2024-03-14")


FRAMES = {f"T{seed}": _frame(seed) for seed in (3, 8, 12)}
SPY = _frame(5)
AFTER_CLOSE = dt.datetime.combine(SPY.index[-1].date(), dt.time(22), dt.timezone.utc)
#: Different on every run by nature: random ids and wall-clock stamps.
VOLATILE = {"id", "trade_id", "plan_id", "opened_at", "issued_at", "built_at", "quote_at",
            "quote_age_s", "quote", "fit_at"}
#: The labels the scans below log their trades under: a trade's Kelly size reads its own label.
STRATEGIES = ("Volume Profile HVN", "Trendline (3x touch)", "Fib 23.6%", "FVG (bullish)")


def _seed_history():
    """Settled trades whose win rate moves a level's score and whose R values give a Kelly size.

    Per strategy 30 trades (the Kelly minimum): 11 of 30 won at 2R, so quarter Kelly is 1.25 %,
    inside its clamp. Level 4 wins 80 %, level 5 none. Every R is exact in binary (2.0, -1.0),
    so the digest's row order cannot move a sum by a rounding step."""
    for s, strategy in enumerate(STRATEGIES):
        for n in range(30):
            level, won = (4, n < 8) if n < 10 else (3, n < 13) if n < 20 else (5, False)
            seed_trade(f"H{s}-{n}", ticker="OLD", strategy=strategy, confidence_level=level,
                       status="win" if won else "loss", exit_price=110.0 if won else 95.0,
                       closed_at="2024-02-01T15:00:00+00:00")
    seed_trade("WEAK", ticker="OLD", strategy="Fib 23.6%", ledger="weak", exit_price=110.0)
    seed_trade("SCALED", ticker="OLD", strategy="Fib 23.6%", status="closed", confidence_level=5,
               legs=[{"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "reason": "tp1"},
                     {"fraction": 0.5, "exit_price": 95.0, "r": -1.0, "reason": "manual"}])


def _reset_tables():
    names = ", ".join(table.name for table in METADATA.sorted_tables)
    with engine_module.get_engine().begin() as conn:
        conn.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    seed_store("account", {
        "balance": 10000.0, "risk_pct": 1.0, "max_position_pct": 20.0, "sizing_mode": "risk_pct",
        "balance_history": [{"ts": "2026-08-01T00:00:00+00:00", "balance": 10000.0}]})
    _Store.plans = []


def _stable(value):
    if dataclasses.is_dataclass(value):
        value = dataclasses.asdict(value)
    if isinstance(value, dict):
        return {key: _stable(item) for key, item in value.items() if key not in VOLATILE}
    if isinstance(value, (list, tuple)):
        return [_stable(item) for item in value]
    return value


def _quotes(tickers):
    now = dt.datetime.now(dt.timezone.utc)
    return {t: QuoteDetail(t, float(FRAMES[t]["Close"].iloc[-1]), now - dt.timedelta(seconds=1),
                           None, None, None, "alpaca-iex") for t in tickers}


class _Lab:
    """Runs one lane from a fresh table and returns everything it decided."""

    def __init__(self, monkeypatch, log, run):
        self.monkeypatch, self.log, self.run = monkeypatch, log, run
        self.items, self.records, self.history = [], [], _seed_history

    def decide(self, *, digest=False, cache=None):
        _reset_tables()
        self.history()
        self.items.clear()
        self.records.clear()
        self.monkeypatch.setattr(config, "ANALYSIS_CACHE", "off" if cache is None else "on")
        if cache is not None:
            self.monkeypatch.setattr(structure, "STRUCTURE_CACHE", cache)
            cache.reset_counters()
        if digest:
            trade_digest.install()
        try:
            alerts, _closed, _near = self.run()
            stats = trade_digest.stats()
        finally:
            trade_digest.uninstall()
        assert (stats["refreshes"] > 0) is digest and stats["fallbacks"] == 0
        logged = [t for t in self.log.get_trades(status=None, limit=None) if t["ticker"] != "OLD"]
        return _stable({
            "alerts": len(alerts), "items": list(self.items), "records": list(self.records),
            "plans": list(_Store.plans), "trades": sorted(logged, key=lambda t: t["ticker"])})


@pytest.fixture
def env(monkeypatch, stub_batch_fetch, tmp_path):
    """`_scan_env`'s hermetic scan over three tickers, with what it decides recorded."""
    log, _seen = _scan_env(monkeypatch, rebuild_on=True)
    lab = _Lab(monkeypatch, log, None)
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 100.0)
    monkeypatch.setattr(config, "CORRELATED_HEAT_CAP_PCT", 100.0, raising=False)
    monkeypatch.setattr(config, "STRUCTURE_CACHE_MAX", 320)
    monkeypatch.setattr(requote_mod, "_default_quote_fn", _quotes)
    for ticker in FRAMES:                                       # no company-name lookup at Yahoo
        monkeypatch.setitem(data._company_name_cache, ticker, ticker)
    real_dedup = dedup.dedup_scan_items

    def spy(items):
        lab.items.extend({"ticker": i.result.ticker, "trend": i.result.trend, "level": i.conf.level,
                          "score": i.conf.score, "breakdown": i.conf.breakdown,
                          "stop": i.plan.stop_loss, "target": i.plan.take_profit, "levels": i.level_map}
                         for i in items)
        return real_dedup(items)
    monkeypatch.setattr(dedup, "dedup_scan_items", spy)
    for module in (scan_run, short_run):
        monkeypatch.setattr(module, "build_embed",
                            lambda item, why, perf, *a, **k: lab.records.append(perf) or "embed")
    swallowed_mod.reset()
    yield lab
    swallowed_mod.reset()


@pytest.fixture
def base_lane(env, monkeypatch):
    """direction -> the base scan, keeping only that direction's scenarios."""
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: list(FRAMES))
    monkeypatch.setattr(fetch, "get_daily_data",
                        lambda ticker, period=None: FRAMES[ticker].copy() if ticker in FRAMES else None)
    real_merge = scan_run._merge_ticker

    def lane(direction):
        monkeypatch.setattr(scan_run, "_merge_ticker", lambda per_ticker, ctx, tally: [
            i for i in real_merge(per_ticker, ctx, tally) if i.result.trend == direction])
        env.run = lambda: engine._sync_run_scan("4w", require_confirmation=False, progress=None,
                                                min_confluence=0)
        return env
    return lane


def _assert_a_real_decision(got, direction):
    """The comparison is worth something: trades were sized and scored from the history."""
    assert got["alerts"] >= len(got["plans"]) == len(got["trades"]) == len(FRAMES)
    assert {t["direction"] for t in got["trades"]} == {direction}
    assert {t["strategy"] for t in got["trades"]} <= set(STRATEGIES)
    assert "Trendline (3x touch)" in str(got["items"])          # a level the cache computed
    assert all(t["shares"] > 0 and t["shadow_sizing"]["kelly"] > 1 for t in got["trades"])
    assert all(r["closed"] >= 10 and r["win_rate"] is not None for r in got["records"])


def _assert_same_decisions(lab, direction):
    today = lab.decide()
    _assert_a_real_decision(today, direction)
    assert lab.decide(digest=True) == today
    cache = StructureCache(320)
    assert lab.decide(cache=cache) == today                     # cold: every entry is built
    assert lab.decide(digest=True, cache=cache) == today        # warm: every entry is reused
    stats = cache.stats()
    assert (stats["cache_hits"], stats["cache_misses"]) == (3 * len(FRAMES), 0)


@pytest.mark.parametrize("direction", ["bullish", "bearish"])
def test_the_base_scan_decides_the_same(base_lane, direction):
    _assert_same_decisions(base_lane(direction), direction)


def test_the_history_moves_the_score(base_lane):
    """Without this the equality above could hold for a digest nobody reads."""
    lab = base_lane("bullish")
    with_history = lab.decide(digest=True)
    lab.history = lambda: None
    without = lab.decide(digest=True)
    assert [i["level"] for i in with_history["items"]] != [i["level"] for i in without["items"]]
    assert all(t["shadow_sizing"] is None for t in without["trades"])


@pytest.fixture
def short_lane(env, monkeypatch):
    """The SHORT lane over the same three symbols; only its network and universe edges are fixed."""
    for name in ("SHORT_UNIVERSE_ENABLED", "SHORT_UNIVERSE_BROAD_ENABLED"):
        monkeypatch.setattr(config, name, True)
    monkeypatch.setattr(config, "RS_GATE", False)
    monkeypatch.setattr(config, "MIN_TARGET_CONFLUENCE_COUNT", 0)
    monkeypatch.setattr(scan_run, "_short_now", lambda: AFTER_CLOSE)
    monkeypatch.setattr(scan_run, "_scan_tickers", lambda: [config.MARKET_REGIME_TICKER])
    monkeypatch.setattr(universe, "short_snapshot", lambda day, live: universe.ShortSnapshot(
        tuple(FRAMES), "2024-09-01", {}))
    monkeypatch.setattr(scan_run, "build_extra_candidates", lambda *a, **k: [
        ShortCandidate(t, "broad", "short_universe", str(AFTER_CLOSE.date()), "2024-09-01", "ref")
        for t in FRAMES])
    monkeypatch.setattr(fetch, "_crawl_bounded",
                        lambda symbols, **k: ({t: FRAMES[t].copy() for t in symbols}, None))
    monkeypatch.setattr(fetch, "_crawl_latest_data",
                        lambda symbols, progress=None: {s: SPY.copy() for s in symbols})
    monkeypatch.setattr(fetch, "_fetch_live_prices", lambda symbols, progress=None: {})
    monkeypatch.setattr(fetch, "_fetch_frames", lambda symbols: {})
    monkeypatch.setattr(short_run, "trade_log", env.log)
    monkeypatch.setattr(short_run, "_render_chart", lambda *a: (None, None))
    monkeypatch.setattr(short_run, "build_simple_alert", lambda item: "simple")
    monkeypatch.setattr(short_run, "notify_secondary", lambda *a, **k: None)
    monkeypatch.setattr(short_run.lane_overlap, "append_overlap_field", lambda *a: None)
    env.run = lambda: short_run._sync_run_short_scan(False)
    return env


def test_the_short_lane_decides_the_same(short_lane):
    _assert_same_decisions(short_lane, "bearish")
```

- [ ] **Step 2: Run it; it must pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_same_decisions_live_path.py
```

Expected: 4 passed, 0 skipped, in about 35 s. There is no red step: the code under test exists. A failure here is a
**finding about V282-4..V282-8**: report the differing key, never loosen the comparison.

- [ ] **Step 3: Prove that it can fail**

Apply each change, run the file, and undo it with `git checkout -- <file>`. Both must turn it red:

1. `swingbot/core/tracking/trade_digest.py`, last line of `read`: lose one winning trade.

   ```python
       return [dict(record) for record in records
               if (keep is None or keep(record)) and record["id"] != "H1-0"]
   ```

   Expected: both base-lane cases and the SHORT case fail, on `records` and `trades`.

2. `swingbot/core/scanning/structure.py`, `StructureCache.get`, instead of `return value`: a hit that lost its lines.

   ```python
               import dataclasses
               if hasattr(value, "pairs"):
                   return dataclasses.replace(value, pairs=tuple((None,) * len(row) for row in value.pairs))
               return value
   ```

   Expected: both base-lane cases and the SHORT case fail, on `items` and `trades`.

`git status --short` must then list only the new test file.

- [ ] **Step 4: Run the two other proofs of unchanged analysis**

```bash
python scripts/dev/testrun.py file tests/scanning/test_v245_scan_one_golden.py
python scripts/dev/testrun.py file tests/analysis_cache/test_analysis_cache_property.py
```

Expected: 0 failed, with `tests/fixtures/scanning/v245_scan_one_golden.json` unchanged in `git status`.

- [ ] **Step 5: Commit**

```bash
git add tests/scanning/test_same_decisions_live_path.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "test(v282): digest and cache change no live decision, long and short"
```
