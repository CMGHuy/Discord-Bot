# v262 — Async fetch path and quote freshness, part 4: shadow soak

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md) § Switch and shadow soak, § Testing, § Rollout
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part builds the comparator that decides when `MARKETDATA_ASYNC` may go from `shadow` to `on`: the frame and price rules (V262-12), the wiring that refetches the scan's symbols at tier 5 without blocking the scan (V262-13), and the soak report that applies the switch criteria with the power floor (V262-14). Everything here is deleted by V262-26 once `on` has run clean for 10 sessions.

**Shared decisions for this part** (they follow from the spec's rules and the code; check them once):

- **One time per served quote.** The scan's price path keeps one time per quote (`data.price_batch_quote_times`: `trade_at`, else `quote_at`; V262-8b / V262-10). Both sides of a scan pair are built the same way, so `QuotePoint.quote_at` holds that served time and `trade_at` stays `None` on scan pairs. `compare_quotes` still applies the spec's per-side rule (`quote_at`, else `trade_at`, both missing = uncomparable) for any caller holding both times, and the tests pin it.
- **Source class.** `alpaca` (and any `alpaca-*` feed label), `yfinance` (`yfinance`, `yfinance-fallback`, `yfinance-old-print`), `spot` (`spot`, `spot-scaled`). A sync label `cache` / `stale` / `none` has no class: at the same quote time it is checked on price only (the cache holds that very print); at a different time it is uncomparable.
- **The shadow side is Alpaca only.** It never reaches yfinance (never in-process on the md_loop, Global Constraints). A shadow symbol Alpaca could not price is uncomparable (`shadow_unpriced`), not a diff. Sync frames whose source is a yfinance tag are not compared.
- **Buckets.** A sync frame with no `attrs["source"]` (served off the cache or by the delta splice, `_crawl_delta` docstring) is a `cache` pair; one tagged `alpaca` is a `fetched` pair. The daily 15:00 ET cold sample fetches the whole Alpaca-eligible watchlist uncached on both paths, so its pairs are `fetched` and carry `cold: true`: that is how the 200 fetched-pair floor is reachable while the delta crawl serves almost everything from cache.
- **Log contents.** `logs/async_shadow.jsonl` holds one row per offending pair (`diff`, `containment`, `divergent`), one `tally` row per scan (the counts drained into that scan's `async_diffs`) and one `cold_sample` row per session. The report sums the `tally` rows; matching pairs are never logged one by one.

---

# Phase 4: Shadow soak

### Task V262-12: Shadow comparator, frame rule: completed-bar hash, live-bar containment, buckets

**Model:** opus — the frame rule decides whether production switches paths; a wrong in-progress-bar cutoff or overlap rule silently passes or blocks the soak.

**Files:**
- Create: `swingbot/core/scanning/async_shadow.py`
- Create: `tests/scanning/test_async_shadow.py` (suite `scanning`, existing directory)

**Interfaces:**
- Consumes: `base.NY` (`swingbot/core/marketdata/providers/base.py:11`); `config.LOG_DIR` (`swingbot/config.py:67`).
- Produces (index Contracts, V262-12): `SHADOW_LOG_PATH = os.path.join(config.LOG_DIR, "async_shadow.jsonl")`, `completed_bars(df, cutoff, interval) -> pd.DataFrame`, `frame_hash(df) -> str`, `compare_frames(ticker, sync_df, async_df, *, sync_at, async_at, interval, sync_source) -> list[dict]`; also `COLUMNS` (the five OHLCV names) and `ROUND_DP = 6`. V262-12b adds the price rule, the tally, the log writer and the cold-sample clock to the same module.

**Frame rows** (V262-12b tallies them, V262-13 records them, V262-14 reads the logged ones): `{"kind": "frame", "ticker", "bucket": "cache"|"fetched", "sync_source", "interval", "verdict": "pair"|"diff"|"containment"}`. A `diff` adds `first_diff_at`, `columns`, `bars_sync`, `bars_async`; a `containment` adds `bar`, `fields`. `compare_frames` returns the `pair` row first, then zero to two offending rows; `[]` when either frame is empty.

**Rules, from spec § Switch and shadow soak:**
- A bar is complete when its interval ended at or before the earlier of the two fetch times (`min(sync_at, async_at)`); a naive index is New York wall time and a daily bar ends at the next midnight ET. Only completed bars are hashed.
- The newest bar in progress on both sides is checked for containment, earlier fetch to later: the later high must be >= the earlier high, the later low <=, the later volume >=. Never equality.
- Both frames are cut to the later of their first bars, so extra history on one side (a cache that holds more than `period`) is not a diff. A completed bar missing on one side is a diff.
- Values are rounded to 6 decimals and the index is made naive New York before hashing, so CSV float noise and a tz-aware index do not count as diffs.
- `sync_source` `None` or `"cache"` (served off the cache or by the delta splice) is the `cache` bucket; any provider tag is `fetched`. The sync source is recorded on every row.

- [ ] **Step 1: Write the failing tests** — `tests/scanning/test_async_shadow.py`

```python
"""v262 V262-12 / V262-12b: the shadow comparator -- frame rule (completed-bar
hash, live-bar containment, buckets); price rule, tally and log (V262-12b)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from swingbot.core.scanning import async_shadow as sh

UTC = timezone.utc
SYNC_AT = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)        # Thu 13:00 ET
ASYNC_AT = SYNC_AT + timedelta(seconds=5)


def _bars(end="2026-12-03", n=25):
    idx = pd.bdate_range(end=end, periods=n)
    close = 124.0 - np.arange(n)[::-1]          # a date's values do not depend on n
    return pd.DataFrame({"Open": close - 0.5, "High": close + 1.0, "Low": close - 1.0,
                         "Close": close, "Volume": np.full(n, 1_000_000.0)}, index=idx)


def _cmp(a, b, source=None, sync_at=SYNC_AT, async_at=ASYNC_AT):
    return sh.compare_frames("AAPL", a, b, sync_at=sync_at, async_at=async_at,
                             interval="1d", sync_source=source)


def test_completed_bars_drop_the_bar_still_in_progress():
    df = _bars()
    done = sh.completed_bars(df, SYNC_AT, "1d")
    assert done.index[-1] == pd.Timestamp("2026-12-02") and len(done) == len(df) - 1


def test_hourly_bars_end_one_hour_after_their_start():
    idx = pd.date_range("2026-12-03 11:00", periods=3, freq="h", tz=sh.NY)
    df = pd.DataFrame({c: [1.0, 2.0, 3.0] for c in sh.COLUMNS}, index=idx)
    done = sh.completed_bars(df, SYNC_AT, "1h")     # 13:00 ET: 11:00 and 12:00 have ended
    assert list(done.index.hour) == [11, 12]


def test_equal_frames_are_one_pair_and_no_diff():
    assert _cmp(_bars(), _bars()) == [{"kind": "frame", "ticker": "AAPL", "bucket": "cache",
                                       "sync_source": "cache", "interval": "1d", "verdict": "pair"}]


def test_a_changed_completed_close_is_one_diff_naming_the_bar():
    other = _bars()
    other.loc[pd.Timestamp("2026-11-20"), "Close"] += 0.01
    rows = _cmp(_bars(), other, source="alpaca")
    assert [r["verdict"] for r in rows] == ["pair", "diff"]
    assert rows[1]["first_diff_at"].startswith("2026-11-20") and rows[1]["columns"] == ["Close"]
    assert rows[1]["bucket"] == "fetched" and rows[1]["sync_source"] == "alpaca"


def test_the_in_progress_bar_is_excluded_from_the_hash():
    later = _bars()
    later.loc[pd.Timestamp("2026-12-03"), ["Close", "High", "Volume"]] += [0.7, 0.9, 5_000.0]
    assert [r["verdict"] for r in _cmp(_bars(), later)] == ["pair"]


def test_a_live_bar_that_shrank_is_a_containment_violation():
    later = _bars()
    later.loc[pd.Timestamp("2026-12-03"), ["High", "Volume"]] -= [0.5, 10.0]
    rows = _cmp(_bars(), later)
    assert rows[-1]["verdict"] == "containment" and rows[-1]["fields"] == ["High", "Volume"]
    assert rows[-1]["bar"].startswith("2026-12-03")


def test_containment_reads_the_earlier_fetch_as_the_baseline():
    earlier = _bars()
    earlier.loc[pd.Timestamp("2026-12-03"), "Low"] -= 0.4        # the async side came first
    rows = sh.compare_frames("AAPL", _bars(), earlier, sync_at=ASYNC_AT, async_at=SYNC_AT,
                             interval="1d", sync_source=None)
    assert rows[-1]["verdict"] == "containment" and rows[-1]["fields"] == ["Low"]
    assert [r["verdict"] for r in _cmp(earlier, _bars())] == ["pair", "containment"]
    assert [r["verdict"] for r in _cmp(_bars(), earlier)] == ["pair"]


def test_extra_history_on_one_side_is_outside_the_overlap():
    assert [r["verdict"] for r in _cmp(_bars(n=40), _bars(n=25))] == ["pair"]


def test_a_missing_completed_bar_is_a_diff():
    gappy = _bars().drop(pd.Timestamp("2026-11-25"))
    assert [r["verdict"] for r in _cmp(_bars(), gappy)] == ["pair", "diff"]


def test_an_empty_side_is_no_pair():
    assert _cmp(_bars(), _bars().iloc[:0]) == [] and _cmp(None, _bars()) == []


def test_frame_hash_ignores_rounding_noise_and_index_timezone():
    df = _bars()
    aware = df.copy()
    aware.index = aware.index.tz_localize(sh.NY)
    assert sh.frame_hash(df) == sh.frame_hash(df + 1e-9) == sh.frame_hash(aware)
    assert sh.frame_hash(df) != sh.frame_hash(df.iloc[:-1])


def test_the_log_path_is_under_the_log_dir():
    assert sh.SHADOW_LOG_PATH.endswith("async_shadow.jsonl")
    assert sh.SHADOW_LOG_PATH.startswith(sh.config.LOG_DIR)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_async_shadow.py`
Expected: FAIL — `ImportError: cannot import name 'async_shadow' from 'swingbot.core.scanning'`.

- [ ] **Step 3: Implement** — create `swingbot/core/scanning/async_shadow.py`

```python
"""v262 shadow comparator (MARKETDATA_ASYNC=shadow): the scan's sync answers
against the async path's uncached network refetch of the same symbols.

Frame rule: only completed bars (interval ended at or before the earlier of
the two fetch times) are hashed; the bar still in progress is checked for
containment (the later fetch's high >= the earlier's, low <=, volume >=).
Price rule (V262-12b): the same quote time must match exactly in price and
source; a different time must share a source class and differ by at most
PRICE_TOLERANCE; a side without quote_at is read on trade_at, and both
missing is uncomparable, never a match.

Counts drain into the scan telemetry's async_diffs; offending pairs, tally
rows and cold-sample rows go to a rotating logs/async_shadow.jsonl.
Removed with the sync path by V262-26."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime

import pandas as pd

from swingbot import config
from swingbot.core.marketdata.providers.base import NY

SHADOW_LOG_PATH = os.path.join(config.LOG_DIR, "async_shadow.jsonl")
COLUMNS = ["Open", "High", "Low", "Close", "Volume"]
ROUND_DP = 6

_STEP = {"1d": pd.Timedelta(days=1), "1h": pd.Timedelta(hours=1)}
#: (column, sign): the later fetch's value minus the earlier's, times sign, must not be negative.
_GROWS = (("High", 1), ("Low", -1), ("Volume", 1))


def _naive_ny(index) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(index)
    return idx.tz_convert(NY).tz_localize(None) if idx.tz is not None else idx


def _normalised(df) -> pd.DataFrame:
    """OHLCV as float64 rounded to ROUND_DP, on a naive New York index, sorted."""
    if df is None or len(df) == 0:
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([]), dtype="float64")
    out = df.reindex(columns=COLUMNS).astype("float64").round(ROUND_DP)
    out.index = _naive_ny(df.index)
    return out.sort_index()


def completed_bars(df, cutoff: datetime, interval: str) -> pd.DataFrame:
    """The bars whose interval ended at or before `cutoff` (aware). A naive
    index is New York wall time; a daily bar ends at the next midnight ET."""
    out = _normalised(df)
    if out.empty:
        return out
    starts = out.index.tz_localize(NY, ambiguous="NaT", nonexistent="shift_forward")
    return out[(starts + _STEP[interval]) <= cutoff]


def frame_hash(df) -> str:
    """sha256 over the OHLCV rows and their dates (values rounded to ROUND_DP)."""
    rows = pd.util.hash_pandas_object(_normalised(df), index=True).to_numpy()
    return hashlib.sha256(rows.tobytes()).hexdigest()


def _overlap(a: pd.DataFrame, b: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Both frames from the later of their first bars: extra history on one side is not a diff."""
    if a.empty or b.empty:
        return a.iloc[:0], b.iloc[:0]
    start = max(a.index[0], b.index[0])
    return a[a.index >= start], b[b.index >= start]


def _same_value(x, y) -> bool:
    return bool((pd.isna(x) and pd.isna(y)) or x == y)


def _first_diff(a: pd.DataFrame, b: pd.DataFrame) -> dict:
    joined = a.join(b, how="outer", lsuffix="_sync", rsuffix="_async")
    found = {"first_diff_at": None, "columns": [], "bars_sync": len(a), "bars_async": len(b)}
    for at, row in joined.iterrows():
        cols = [c for c in COLUMNS if not _same_value(row[f"{c}_sync"], row[f"{c}_async"])]
        if cols:
            return {**found, "first_diff_at": at.isoformat(), "columns": cols}
    return found


def _shrank(before, after, sign: int) -> bool:
    if pd.isna(before) or pd.isna(after):
        return False
    return (after - before) * sign < 0


def _containment(a, b, cutoff, interval, async_later: bool) -> dict | None:
    """The newest bar in progress on both sides, checked earlier -> later."""
    live_a = a[~a.index.isin(completed_bars(a, cutoff, interval).index)]
    live_b = b[~b.index.isin(completed_bars(b, cutoff, interval).index)]
    common = live_a.index.intersection(live_b.index)
    if common.empty:
        return None
    bar = common[-1]
    earlier, later = (live_a.loc[bar], live_b.loc[bar]) if async_later else (live_b.loc[bar], live_a.loc[bar])
    fields = [col for col, sign in _GROWS if _shrank(earlier[col], later[col], sign)]
    return {"bar": bar.isoformat(), "fields": fields} if fields else None


def compare_frames(ticker, sync_df, async_df, *, sync_at, async_at, interval, sync_source) -> list[dict]:
    """[pair row, then a diff and/or containment row]; [] when either side is empty.
    sync_source None or "cache" (served off the cache or the delta splice) is
    the cache bucket, any provider tag the fetched bucket."""
    a, b = _overlap(_normalised(sync_df), _normalised(async_df))
    if a.empty or b.empty:
        return []
    base = {"kind": "frame", "ticker": ticker, "interval": interval,
            "bucket": "cache" if sync_source in (None, "cache") else "fetched",
            "sync_source": sync_source or "cache"}
    cutoff = min(sync_at, async_at)
    rows = [{**base, "verdict": "pair"}]
    done_a, done_b = completed_bars(a, cutoff, interval), completed_bars(b, cutoff, interval)
    if frame_hash(done_a) != frame_hash(done_b):
        rows.append({**base, "verdict": "diff", **_first_diff(done_a, done_b)})
    broken = _containment(a, b, cutoff, interval, async_at >= sync_at)
    if broken:
        rows.append({**base, "verdict": "containment", **broken})
    return rows
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_async_shadow.py` — Expected: PASS (12 passed).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `async_shadow.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/async_shadow.py tests/scanning/test_async_shadow.py
git commit -m "feat(scanning): v262 shadow comparator frame rule -- completed-bar hash, live-bar containment, buckets (V262-12)"
```

### Task V262-12b: Shadow comparator, price rule, tally (power counts) and rotating log, cold-sample clock

**Model:** opus — the price rule's `None`-time and source-class edges and the tally mapping feed the switch criteria directly; an uncomparable pair counted as a match would fake the power floor.

**Files:**
- Modify: `swingbot/core/scanning/async_shadow.py` (created by V262-12)
- Modify: `tests/scanning/test_async_shadow.py` (created by V262-12)

**Interfaces:**
- Consumes: V262-12's module (`COLUMNS`, `SHADOW_LOG_PATH`); `base.SOURCE_ALPACA`, `SOURCE_YF`, `SOURCE_FALLBACK`, `SOURCE_OLD_PRINT`, `SOURCE_SPOT`, `SOURCE_SPOT_SCALED` (`swingbot/core/marketdata/providers/base.py:12-20`); `session.now_et(now)` (`swingbot/core/market/session.py:30`), `session.is_nyse_regular_session(now)` (`:234`).
- Produces (index Contracts, V262-12): `PRICE_TOLERANCE = 0.005`, `@dataclass(frozen=True) QuotePoint(price, source, quote_at, trade_at)` with `.at()`, `compare_quotes(ticker, sync, shadow) -> dict | None`, `ShadowTally.record(diff_or_pair)` / `.snapshot_and_clear() -> dict`, `append_log(rows, path=None) -> None` (default path read at call time, so a monkeypatched `SHADOW_LOG_PATH` applies), `cold_sample_due(now, last_session) -> bool`. For V262-13 / V262-14 also: `SHADOW_BACKUPS = 3`, `TALLY_KEYS` (the nine keys, in `snapshot_and_clear` order), `LOGGED_VERDICTS = frozenset({"diff", "containment", "divergent"})`, `source_class(label) -> str | None`, `session_key(now) -> str` (the ET date, ISO), `close_writers()` (tests).

**Price rows:** `{"kind": "price", "ticker", "verdict": "same"|"diff"|"match"|"divergent"|"uncomparable", "reason", "sync": {"price", "source", "at"}, "shadow": {...}}`. Denied requests are recorded as `{"kind": "denied", "what": "quotes"|"bars"}` (V262-13).

**Rules** (spec § Switch and shadow soak; the part header's shared decisions):
- Shadow side unpriced → `uncomparable` / `shadow_unpriced`. A side's time is `quote_at`, else `trade_at`; either side without a time → `uncomparable` / `no_time`.
- Same time: the price must be equal (`diff` / `price`), and when the sync label has a class the labels must be equal (`diff` / `source`); a classless sync label (`cache`, `stale`, `none`) is checked on price only.
- Different time: classless sync label → `uncomparable` / `sync_unclassed`; classes differ → `divergent` / `source_class`; `|sync - shadow| > 0.005 x |shadow|` → `divergent` / `price`; else `match`.
- Tally: frame `pair` → `frame_pairs_<bucket>`; frame `diff` → `frame_diffs`; `containment` → `containment`; price `same` → `price_pairs_same`; price `diff` → `price_pairs_same` and `price_diffs` (a same-time pair that failed); `divergent`, `uncomparable`, `denied` → their key; `match` → nothing (the floor counts same-time pairs only). An unknown bucket is ignored.
- Cold sample: due once per NYSE regular session, from 15:00 ET to the close (an early-close day has none, so it is never a full soak session).

- [ ] **Step 1: Write the failing tests** — append to `tests/scanning/test_async_shadow.py`

Add `import json` and `import pytest` to its imports, and `from swingbot.core.scanning.async_shadow import QuotePoint` below the `async_shadow` import (V262-12 has no `QuotePoint` yet, so this import line fails until Step 3). Below `ASYNC_AT`, add `T = datetime(2026, 12, 3, 18, 0, 1, tzinfo=UTC)`. Append:

```python
def _q(price, source="alpaca", quote_at=T, trade_at=None):
    return QuotePoint(price, source, quote_at, trade_at)


LATER = T + timedelta(seconds=3)


@pytest.mark.parametrize("sync,shadow,verdict,reason", [
    (_q(100.0), _q(100.0), "same", None),
    (_q(100.0), _q(100.01), "diff", "price"),
    (_q(100.0, "yfinance"), _q(100.0), "diff", "source"),
    (_q(100.0, "cache"), _q(100.0), "same", None),                     # the cache holds that print
    (_q(100.0), _q(100.4, quote_at=LATER), "match", None),             # same class, 0.4 %
    (_q(100.0), _q(100.6, quote_at=LATER), "divergent", "price"),
    (_q(100.0, "yfinance-fallback"), _q(100.0, quote_at=LATER), "divergent", "source_class"),
    (_q(100.0, "stale"), _q(100.0, quote_at=LATER), "uncomparable", "sync_unclassed"),
    (_q(100.0, quote_at=None, trade_at=T), _q(100.0), "same", None),   # quote_at None: trade_at
    (_q(100.0, quote_at=None), _q(100.0), "uncomparable", "no_time"),  # never a match
    (_q(100.0), _q(None, None, None), "uncomparable", "shadow_unpriced"),
])
def test_price_rule(sync, shadow, verdict, reason):
    row = sh.compare_quotes("AAPL", sync, shadow)
    assert (row["kind"], row["ticker"], row["verdict"], row["reason"]) == ("price", "AAPL", verdict, reason)
    at = sync.quote_at or sync.trade_at
    assert row["sync"] == {"price": sync.price, "source": sync.source,
                           "at": at.isoformat() if at else None}


def test_an_unserved_sync_quote_is_no_pair():
    assert sh.compare_quotes("AAPL", _q(None), _q(100.0)) is None


def test_source_classes():
    labels = ("alpaca", "alpaca-iex", "yfinance-old-print", "spot-scaled", "cache", "none", None)
    assert [sh.source_class(s) for s in labels] == ["alpaca", "alpaca", "yfinance", "spot", None, None, None]


def test_tally_maps_rows_to_the_power_and_diff_counts():
    tally = sh.ShadowTally()
    for row in [{"kind": "frame", "verdict": "pair", "bucket": "cache"},
                {"kind": "frame", "verdict": "pair", "bucket": "fetched"},
                {"kind": "frame", "verdict": "diff", "bucket": "fetched"},
                {"kind": "frame", "verdict": "containment", "bucket": "cache"},
                {"kind": "price", "verdict": "same"}, {"kind": "price", "verdict": "diff"},
                {"kind": "price", "verdict": "match"}, {"kind": "price", "verdict": "divergent"},
                {"kind": "price", "verdict": "uncomparable"}, {"kind": "denied", "what": "bars"},
                {"kind": "frame", "verdict": "pair", "bucket": "elsewhere"}]:
        tally.record(row)
    assert tally.snapshot_and_clear() == {
        "frame_pairs_cache": 1, "frame_pairs_fetched": 1, "frame_diffs": 1, "containment": 1,
        "price_pairs_same": 2, "price_diffs": 1, "divergent": 1, "uncomparable": 1, "denied": 1}
    cleared = tally.snapshot_and_clear()
    assert set(cleared.values()) == {0} and list(cleared) == list(sh.TALLY_KEYS)


@pytest.fixture
def log_path(tmp_path, monkeypatch):
    path = str(tmp_path / "async_shadow.jsonl")
    monkeypatch.setattr(sh, "SHADOW_LOG_PATH", path)
    yield path
    sh.close_writers()


def test_append_log_writes_one_stamped_line_per_row(log_path):
    sh.append_log([{"kind": "price", "verdict": "divergent", "ticker": "AAPL"},
                   {"kind": "tally", "denied": 2}])
    sh.append_log([])
    sh.close_writers()
    lines = [json.loads(line) for line in open(log_path, encoding="utf-8")]
    assert [(r["kind"], r.get("ticker")) for r in lines] == [("price", "AAPL"), ("tally", None)]
    assert all(datetime.fromisoformat(r["at"]).tzinfo is not None for r in lines)


@pytest.mark.parametrize("now,last,due", [
    (datetime(2026, 12, 3, 19, 59, tzinfo=UTC), None, False),           # 14:59 ET
    (datetime(2026, 12, 3, 20, 0, tzinfo=UTC), None, True),             # 15:00 ET
    (datetime(2026, 12, 3, 20, 30, tzinfo=UTC), "2026-12-02", True),
    (datetime(2026, 12, 3, 20, 30, tzinfo=UTC), "2026-12-03", False),   # taken this session
    (datetime(2026, 12, 3, 21, 30, tzinfo=UTC), None, False),           # 16:30 ET, closed
    (datetime(2026, 12, 5, 20, 30, tzinfo=UTC), None, False),           # Saturday
])
def test_cold_sample_due_once_per_session_from_15_00_et(now, last, due):
    assert sh.cold_sample_due(now, last) is due
    assert sh.session_key(now) == sh.session.now_et(now).date().isoformat()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_async_shadow.py`
Expected: FAIL — `ImportError: cannot import name 'QuotePoint' from 'swingbot.core.scanning.async_shadow'` (collection error for the whole file).

- [ ] **Step 3: Implement** — `swingbot/core/scanning/async_shadow.py`

1. Replace the import block with:

```python
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from dataclasses import dataclass
from datetime import datetime, time as dtime, timezone
from logging.handlers import RotatingFileHandler

import pandas as pd

from swingbot import config
from swingbot.core.market import session
from swingbot.core.marketdata.providers.base import (
    NY, SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_OLD_PRINT, SOURCE_SPOT, SOURCE_SPOT_SCALED, SOURCE_YF)
```

2. Below `ROUND_DP = 6` add:

```python
SHADOW_MAX_BYTES = 20 * 1024 * 1024
SHADOW_BACKUPS = 3
PRICE_TOLERANCE = 0.005
COLD_SAMPLE_AT = dtime(15, 0)
TALLY_KEYS = ("frame_pairs_cache", "frame_pairs_fetched", "frame_diffs", "containment",
              "price_pairs_same", "price_diffs", "divergent", "uncomparable", "denied")
LOGGED_VERDICTS = frozenset({"diff", "containment", "divergent"})
```

and below `_GROWS` add:

```python
_CLASS = {SOURCE_ALPACA: "alpaca", SOURCE_YF: "yfinance", SOURCE_FALLBACK: "yfinance",
          SOURCE_OLD_PRINT: "yfinance", SOURCE_SPOT: "spot", SOURCE_SPOT_SCALED: "spot"}
_FRAME_KEYS = {"diff": ("frame_diffs",), "containment": ("containment",)}
_PRICE_KEYS = {"same": ("price_pairs_same",), "diff": ("price_pairs_same", "price_diffs"),
               "divergent": ("divergent",), "uncomparable": ("uncomparable",), "match": ()}

_WRITERS: dict[str, RotatingFileHandler] = {}
_WRITERS_LOCK = threading.Lock()
```

3. Append at the end of the module:

```python
@dataclass(frozen=True)
class QuotePoint:
    price: float | None
    source: str | None
    quote_at: datetime | None
    trade_at: datetime | None

    def at(self) -> datetime | None:
        """The time this side is compared on: quote_at, else trade_at."""
        return self.quote_at or self.trade_at


def source_class(label: str | None) -> str | None:
    """alpaca / yfinance / spot; None for cache, stale, none or no label."""
    if label and label.startswith("alpaca"):
        return "alpaca"
    return _CLASS.get(label)


def _same_time(sync: QuotePoint, shadow: QuotePoint) -> tuple[str, str | None]:
    if sync.price != shadow.price:
        return "diff", "price"
    if source_class(sync.source) is not None and sync.source != shadow.source:
        return "diff", "source"
    return "same", None


def _verdict(sync: QuotePoint, shadow: QuotePoint) -> tuple[str, str | None]:
    if shadow.price is None:
        return "uncomparable", "shadow_unpriced"
    if sync.at() is None or shadow.at() is None:
        return "uncomparable", "no_time"
    if sync.at() == shadow.at():
        return _same_time(sync, shadow)
    klass = source_class(sync.source)
    if klass is None:
        return "uncomparable", "sync_unclassed"
    if klass != source_class(shadow.source):
        return "divergent", "source_class"
    if abs(sync.price - shadow.price) > PRICE_TOLERANCE * abs(shadow.price):
        return "divergent", "price"
    return "match", None


def _side(point: QuotePoint) -> dict:
    at = point.at()
    return {"price": point.price, "source": point.source, "at": at.isoformat() if at else None}


def compare_quotes(ticker: str, sync: QuotePoint, shadow: QuotePoint) -> dict | None:
    """One price row, or None when the sync path served no price (nothing to compare)."""
    if sync.price is None:
        return None
    verdict, reason = _verdict(sync, shadow)
    return {"kind": "price", "ticker": ticker, "verdict": verdict, "reason": reason,
            "sync": _side(sync), "shadow": _side(shadow)}


def _keys(row: dict) -> tuple[str, ...]:
    kind, verdict = row.get("kind"), row.get("verdict")
    if kind == "denied":
        return ("denied",)
    if kind == "price":
        return _PRICE_KEYS.get(verdict, ())
    if kind == "frame" and verdict == "pair":
        return (f"frame_pairs_{row.get('bucket')}",)
    return _FRAME_KEYS.get(verdict, ()) if kind == "frame" else ()


class ShadowTally:
    """Thread-safe counts: recorded on the md_loop thread, drained by the scan."""

    def __init__(self):
        self._lock = threading.Lock()
        self._counts = dict.fromkeys(TALLY_KEYS, 0)

    def record(self, diff_or_pair: dict) -> None:
        with self._lock:
            for key in _keys(diff_or_pair):
                if key in self._counts:
                    self._counts[key] += 1

    def snapshot_and_clear(self) -> dict:
        with self._lock:
            counts, self._counts = self._counts, dict.fromkeys(TALLY_KEYS, 0)
        return counts


def _writer(path: str) -> RotatingFileHandler:
    with _WRITERS_LOCK:
        handler = _WRITERS.get(path)
        if handler is None:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            handler = RotatingFileHandler(path, maxBytes=SHADOW_MAX_BYTES, backupCount=SHADOW_BACKUPS,
                                          encoding="utf-8", delay=True)
            handler.setFormatter(logging.Formatter("%(message)s"))
            _WRITERS[path] = handler
        return handler


def append_log(rows: list[dict], path: str | None = None) -> None:
    """One JSON line per row, stamped `at` (UTC), rotated 20 MB x 3 (cache_shadow's pattern)."""
    if not rows:
        return
    handler = _writer(path or SHADOW_LOG_PATH)
    at = datetime.now(timezone.utc).isoformat()
    for row in rows:
        line = json.dumps({"at": at, **row}, default=str, sort_keys=True)
        handler.handle(logging.makeLogRecord({"msg": line, "levelno": logging.INFO, "levelname": "INFO"}))


def close_writers() -> None:
    with _WRITERS_LOCK:
        for handler in _WRITERS.values():
            handler.close()
        _WRITERS.clear()


def session_key(now: datetime) -> str:
    """The ET trading date `now` falls on, ISO."""
    return session.now_et(now).date().isoformat()


def cold_sample_due(now: datetime, last_session: str | None) -> bool:
    """True once per NYSE regular session, from COLD_SAMPLE_AT (15:00 ET) to the close."""
    if not session.is_nyse_regular_session(now):
        return False
    return session.now_et(now).time() >= COLD_SAMPLE_AT and session_key(now) != last_session
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_async_shadow.py` — Expected: PASS (33 passed, parametrised cases included).
- `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` — Expected: PASS (no `except` added).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `async_shadow.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/async_shadow.py tests/scanning/test_async_shadow.py
git commit -m "feat(scanning): v262 shadow comparator price rule, tally, rotating log, cold-sample clock (V262-12b)"
```

### Task V262-13: Shadow wiring: cache-bypassing refetch of quotes and frames at tier 5, `async_diffs` counts

**Model:** opus — md_loop futures, a thread-safe tally and budget-denial handling on the scan's data path; it must add no scan latency and never reach yfinance or the shared cache.

**Gate:** needs V262-11b merged (`fetch_async.py` with V262-9's `_client`/`shadow_on`, V262-11b's `SOURCE_ALPACA` and `ROWS_PER_PAGE` imports), V262-12b (the whole comparator) and V262-3 (`Asker.SCAN_SHADOW`).

**Files:**
- Modify: `swingbot/core/scanning/fetch_async.py` (imports; append the shadow section)
- Create: `tests/scanning/test_shadow_wiring.py` (suite `scanning`)

**Interfaces:**
- Consumes: `async_shadow.QuotePoint`, `compare_quotes`, `compare_frames`, `ShadowTally`, `append_log`, `session_key`, `LOGGED_VERDICTS`, `TALLY_KEYS` (V262-12 / V262-12b); `Asker.SCAN_SHADOW` (V262-3); `md_loop.submit(fn, label) -> concurrent.futures.Future` (V262-6); `fetch_async.shadow_on()`, `_client(asker)` (V262-9); `router.split_alpaca(tickers)` (V262-8); `AsyncAlpaca.latest_quote_answers(tickers, max_trade_age_s) -> (dict[str, QuoteDetail], frozenset)` and `.daily_bars(tickers, period) -> dict` (V262-4b / V262-5); `alpaca_async.BudgetDenied`, `alpaca_async.AlpacaMiss` (V262-4); `alpaca_provider.symbols_per_request(period)` (`alpaca_provider.py:71`).
- Produces (index Contracts, V262-13): `fetch_async.shadow_quotes(sync_points: dict[str, QuotePoint]) -> None`; `fetch_async.shadow_frames(sync_frames, sync_sources, period, sync_at, *, cold=False) -> None` (`cold` is keyword-only, for V262-13b's cold sample); the telemetry dict `fetch_async.shadow_telemetry() -> dict` (`{"async_diffs": counts}` in shadow mode, else `{}`). For V262-13b: `fetch_async._frame_sources(frames) -> dict`, `fetch_async.reset_shadow()` (tests; V262-13b extends it). V262-26 deletes all of these.

**Design notes:**
- **Non-blocking.** Every comparison is a coroutine handed to `md_loop.submit`; nothing waits for it. A done-callback logs a comparison that raised, so a bug is never dropped silently. Counts land in a module `ShadowTally` and drain into the *next* telemetry row's `async_diffs` (index Handoff); each drain also writes one `tally` row to the log, which V262-14 sums.
- **Uncached, Alpaca only, tier 5.** The shadow calls the `AsyncAlpaca` client itself (`_client(Asker.SCAN_SHADOW)`), never the layer or the router, so there is no shared-cache read and yfinance is never reached. A `BudgetDenied` is counted under `denied` and skipped, never retried; any other `AlpacaMiss` is logged at INFO and skipped uncounted.
- **Quote points.** The shadow side is built as the scan's price path stamps a quote (part header): the snapshot's print, its time (`trade_at`, else `quote_at`), label `alpaca`. Only Alpaca-eligible tickers the sync path priced are asked.
- **Frames.** Only Alpaca-eligible frames with no source tag (cache or delta splice) or the `alpaca` tag are compared; they are copied before submission, so the scan may keep working on its own. Batches follow `symbols_per_request(period)`, the router's own batching.
- No `except Exception` is added (the two handlers name `BudgetDenied` and `AlpacaMiss`), so the swallowed ratchet is unaffected.

- [ ] **Step 1: Write the failing tests** — `tests/scanning/test_shadow_wiring.py`

```python
"""v262 V262-13: shadow wiring -- uncached tier-5 refetch on md_loop, buckets,
denied requests, async_diffs with its tally row, the daily cold sample."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import async_mode
from swingbot.core.marketdata.providers import alpaca_async, router
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.scanning import async_shadow, fetch_async
from swingbot.core.scanning.async_shadow import QuotePoint

UTC = timezone.utc
SYNC_AT = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)          # Thu 13:00 ET
T = datetime(2026, 12, 3, 18, 0, 1, tzinfo=UTC)


def _bars(n=25, source=None):
    idx = pd.bdate_range(end="2026-12-03", periods=n)
    close = 124.0 - np.arange(n)[::-1]
    df = pd.DataFrame({"Open": close - 0.5, "High": close + 1.0, "Low": close - 1.0,
                       "Close": close, "Volume": np.full(n, 1_000_000.0)}, index=idx)
    if source:
        df.attrs["source"] = source
    return df


def _detail(ticker, price, at):
    return QuoteDetail(symbol=ticker, price=price, trade_at=at, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


class FakeShadowClient:
    def __init__(self):
        self.quotes, self.frames, self.raise_on, self.calls = {}, {}, {}, []

    async def latest_quote_answers(self, tickers, max_trade_age_s):
        self.calls.append(("quotes", list(tickers)))
        if "quotes" in self.raise_on:
            raise self.raise_on["quotes"]
        return {t: q for t, q in self.quotes.items() if t in tickers}, frozenset()

    async def daily_bars(self, tickers, period):
        self.calls.append(("bars", list(tickers), period))
        return {t: self.frames[t].copy() for t in tickers if t in self.frames}


def _set_mode(monkeypatch, value):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", value)
    async_mode.reset_warned()


@pytest.fixture
def log_rows(tmp_path, monkeypatch):
    path = str(tmp_path / "async_shadow.jsonl")
    monkeypatch.setattr(async_shadow, "SHADOW_LOG_PATH", path)
    fetch_async.reset_shadow()

    def read():
        async_shadow.close_writers()
        try:
            with open(path, encoding="utf-8") as fh:
                return [json.loads(line) for line in fh]
        except FileNotFoundError:
            return []
    yield read
    async_shadow.close_writers()
    fetch_async.reset_shadow()
    async_mode.reset_warned()


@pytest.fixture
def client(monkeypatch, inline_md_loop, log_rows):
    fake = FakeShadowClient()
    monkeypatch.setattr(alpaca_async, "from_config", lambda **kw: fake)
    monkeypatch.setattr(router, "split_alpaca",
                        lambda ts: ([t for t in ts if t != "SAP.DE"], [t for t in ts if t == "SAP.DE"]))
    _set_mode(monkeypatch, "shadow")
    return fake


def _drain():
    return fetch_async.shadow_telemetry()["async_diffs"]


def test_shadow_quotes_refetch_uncached_at_tier_5_and_tally(client, inline_md_loop):
    client.quotes = {"AAPL": _detail("AAPL", 100.0, T),
                     "MSFT": _detail("MSFT", 50.1, T + timedelta(seconds=2))}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None),
                               "MSFT": QuotePoint(50.0, "alpaca", T, None),
                               "SAP.DE": QuotePoint(9.0, "yfinance", T, None),
                               "NVDA": QuotePoint(None, None, None, None)})
    assert client.calls == [("quotes", ["AAPL", "MSFT"])]
    assert inline_md_loop.askers == [Asker.SCAN_SHADOW]
    counts = _drain()
    assert (counts["price_pairs_same"], counts["price_diffs"], counts["divergent"]) == (1, 0, 0)


def test_a_divergent_price_is_logged(client, log_rows):
    client.quotes = {"AAPL": _detail("AAPL", 101.0, T + timedelta(seconds=2))}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    assert _drain()["divergent"] == 1
    rows = [r for r in log_rows() if r["kind"] == "price"]
    assert [(r["ticker"], r["verdict"], r["reason"]) for r in rows] == [("AAPL", "divergent", "price")]


@pytest.mark.parametrize("exc,denied", [(alpaca_async.BudgetDenied("denied"), 1),
                                        (alpaca_async.AlpacaMiss("timeout"), 0)])
def test_a_denied_or_failed_request_is_skipped_never_retried(client, exc, denied):
    client.raise_on["quotes"] = exc
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    assert len(client.calls) == 1
    counts = _drain()
    assert (counts["denied"], counts["price_pairs_same"], counts["uncomparable"]) == (denied, 0, 0)


def test_shadow_frames_compare_alpaca_frames_in_their_buckets(client):
    client.frames = {"A": _bars(), "B": _bars(), "C": _bars()}
    sync = {"A": _bars(), "B": _bars(source="alpaca"), "C": _bars(source="yfinance"), "SAP.DE": _bars()}
    fetch_async.shadow_frames(sync, {t: df.attrs.get("source") for t, df in sync.items()}, "2y", SYNC_AT)
    assert client.calls == [("bars", ["A", "B"], "2y")]
    counts = _drain()
    assert (counts["frame_pairs_cache"], counts["frame_pairs_fetched"], counts["frame_diffs"]) == (1, 1, 0)


def test_a_completed_bar_diff_is_logged_with_bucket_and_source(client, log_rows):
    fresh = _bars()
    fresh.loc[pd.Timestamp("2026-11-20"), "Close"] += 0.02
    client.frames = {"B": fresh}
    fetch_async.shadow_frames({"B": _bars(source="alpaca")}, {"B": "alpaca"}, "2y", SYNC_AT)
    assert _drain()["frame_diffs"] == 1
    diff = next(r for r in log_rows() if r["kind"] == "frame")
    assert (diff["ticker"], diff["verdict"], diff["bucket"], diff["sync_source"]) == \
        ("B", "diff", "fetched", "alpaca")


def test_telemetry_drains_the_counts_and_logs_one_tally_row_per_scan(client, log_rows):
    client.quotes = {"AAPL": _detail("AAPL", 100.0, T)}
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    first, second = fetch_async.shadow_telemetry(), fetch_async.shadow_telemetry()
    assert first["async_diffs"]["price_pairs_same"] == 1 and set(second["async_diffs"].values()) == {0}
    assert list(first["async_diffs"]) == list(async_shadow.TALLY_KEYS)
    assert [r["price_pairs_same"] for r in log_rows() if r["kind"] == "tally"] == [1, 0]


@pytest.mark.parametrize("value", ["off", "on"])
def test_outside_shadow_nothing_is_fetched_counted_or_reported(client, monkeypatch, value):
    _set_mode(monkeypatch, value)
    fetch_async.shadow_quotes({"AAPL": QuotePoint(100.0, "alpaca", T, None)})
    fetch_async.shadow_frames({"A": _bars()}, {}, "2y", SYNC_AT)
    assert client.calls == [] and fetch_async.shadow_telemetry() == {}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_shadow_wiring.py`
Expected: FAIL — every test errors in the `log_rows` fixture with `AttributeError: module 'swingbot.core.scanning.fetch_async' has no attribute 'reset_shadow'`.

- [ ] **Step 3: Implement** — `swingbot/core/scanning/fetch_async.py`

1. Imports: add `datetime, timezone` to the module's `from datetime import ...` line (create `from datetime import datetime, timezone` if V262-11b left none); extend V262-11b's `from swingbot.core.marketdata.providers.alpaca_provider import ROWS_PER_PAGE` to `import ROWS_PER_PAGE, symbols_per_request`; add `from swingbot.core.scanning import async_shadow` below the marketdata imports. (`asyncio`, `log` and `SOURCE_ALPACA` are already there.)

2. Append at the end of the module:

```python
#: Counts since the last scan telemetry row; drained by shadow_telemetry().
_tally = async_shadow.ShadowTally()
#: Sync frame sources the Alpaca-only shadow is compared against: cache/delta, alpaca.
_COMPARABLE = (None, "cache", SOURCE_ALPACA)


def reset_shadow() -> None:
    """Tests: drop the counts."""
    _tally.snapshot_and_clear()


def _record(rows: list) -> None:
    for row in rows:
        _tally.record(row)
    async_shadow.append_log([r for r in rows if r.get("verdict") in async_shadow.LOGGED_VERDICTS])


def _logged(future) -> None:
    """A shadow comparison that raised is logged, never silently dropped."""
    if not future.cancelled() and future.exception() is not None:
        log.warning("async shadow: comparison failed: %r", future.exception())


def _submit(call, label: str) -> None:
    md_loop.submit(call, label).add_done_callback(_logged)


async def _guarded(make, what: str):
    """make()'s answer; None after a denied token (counted, never retried) or a
    failed request (logged, uncounted)."""
    try:
        return await make()
    except alpaca_async.BudgetDenied:
        _tally.record({"kind": "denied", "what": what})
    except alpaca_async.AlpacaMiss as exc:
        log.info("async shadow: %s refetch failed (%s) -- skipped", what, exc)
    return None


def _shadow_point(detail) -> async_shadow.QuotePoint:
    """The shadow side as the scan's price path stamps it: the print and its
    time (trade_at, else quote_at), labelled as the router labels Alpaca."""
    if detail is None or detail.price is None:
        return async_shadow.QuotePoint(None, None, None, None)
    return async_shadow.QuotePoint(float(detail.price), SOURCE_ALPACA,
                                   detail.trade_at or detail.quote_at, None)


def _quote_rows(wanted: list, sync_points: dict, details: dict) -> list:
    rows = (async_shadow.compare_quotes(t, sync_points[t], _shadow_point(details.get(t))) for t in wanted)
    return [row for row in rows if row is not None]


def shadow_quotes(sync_points: dict) -> None:
    """The scan's served quotes against an uncached Alpaca snapshot at
    Asker.SCAN_SHADOW, on md_loop; the scan never waits. No-op unless shadow."""
    if not shadow_on():
        return
    wanted, _ = router.split_alpaca(sorted(t for t, p in sync_points.items() if p.price is not None))
    if not wanted:
        return
    age = int(config.ALPACA_MAX_TRADE_AGE_SECONDS)

    async def call():
        client = _client(Asker.SCAN_SHADOW)
        if client is None:
            return
        got = await _guarded(lambda: client.latest_quote_answers(wanted, age), "quotes")
        if got is not None:
            _record(_quote_rows(wanted, sync_points, got[0] or {}))

    _submit(call, f"async shadow quotes x{len(wanted)}")


def _frame_sources(frames: dict) -> dict:
    return {t: df.attrs.get("source") for t, df in frames.items() if df is not None}


def _frame_jobs(sync_frames: dict, sync_sources: dict) -> list:
    wanted, _ = router.split_alpaca(sorted(t for t, df in sync_frames.items() if df is not None))
    return [t for t in wanted if sync_sources.get(t) in _COMPARABLE]


async def _shadow_bars(client, tickers: list, period: str) -> dict:
    n = symbols_per_request(period)
    batches = [tickers[i:i + n] for i in range(0, len(tickers), n)]
    parts = await asyncio.gather(*(_guarded(lambda b=b: client.daily_bars(b, period), "bars")
                                   for b in batches))
    fresh: dict = {}
    for part in parts:
        fresh.update(part or {})
    return fresh


def _frame_rows(frames: dict, sources: dict, fresh: dict, sync_at: datetime, cold: bool) -> list:
    async_at = datetime.now(timezone.utc)
    rows = []
    for ticker in sorted(set(fresh) & set(frames)):
        rows.extend(async_shadow.compare_frames(
            ticker, frames[ticker], fresh[ticker], sync_at=sync_at, async_at=async_at,
            interval="1d", sync_source=sources[ticker]))
    return [{**row, "cold": True} for row in rows] if cold else rows


def _cold_row(rows: list, tickers: int) -> dict:
    return {"kind": "cold_sample", "session": async_shadow.session_key(datetime.now(timezone.utc)),
            "tickers": tickers, "pairs": sum(r["verdict"] == "pair" for r in rows),
            "diffs": sum(r["verdict"] in async_shadow.LOGGED_VERDICTS for r in rows)}


def shadow_frames(sync_frames: dict, sync_sources: dict, period: str, sync_at: datetime,
                  *, cold: bool = False) -> None:
    """The scan's daily frames against an uncached async Alpaca refetch at
    Asker.SCAN_SHADOW, on md_loop; the scan never waits. Only Alpaca-eligible
    frames served off the cache or fetched from Alpaca are compared, and they
    are copied first. cold=True tags the rows and writes the cold_sample row.
    No-op unless shadow."""
    if not shadow_on():
        return
    jobs = _frame_jobs(sync_frames, sync_sources)
    if not jobs:
        return
    frames = {t: sync_frames[t].copy() for t in jobs}
    sources = {t: sync_sources.get(t) for t in jobs}

    async def call():
        client = _client(Asker.SCAN_SHADOW)
        if client is None:
            return
        rows = _frame_rows(frames, sources, await _shadow_bars(client, jobs, period), sync_at, cold)
        _record(rows)
        if cold:
            async_shadow.append_log([_cold_row(rows, len(jobs))])

    _submit(call, f"async shadow frames x{len(jobs)}{' (cold sample)' if cold else ''}")


def shadow_telemetry() -> dict:
    """{"async_diffs": counts since the last row} in shadow mode, also logged as
    a tally row (V262-14 sums them); {} in off and on."""
    if not shadow_on():
        return {}
    counts = _tally.snapshot_and_clear()
    async_shadow.append_log([{"kind": "tally", **counts}])
    return {"async_diffs": counts}
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_shadow_wiring.py` — Expected: PASS (9 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: PASS (V262-9 / V262-9b unchanged).
- `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` — Expected: PASS.
- `python scripts/dev/complexity_gate.py` — Expected: no function in `fetch_async.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/fetch_async.py tests/scanning/test_shadow_wiring.py
git commit -m "feat(scanning): v262 shadow refetch of quotes and frames at tier 5, async_diffs counts (V262-13)"
```

### Task V262-13b: Shadow wiring: daily cold sample, live-price hand-over, base-crawl and telemetry hooks in the scan

**Model:** opus — a daemon thread with a once-per-session claim, and edits inside `_fetch_live_prices` and `_sync_run_scan` (F, 94) that must add no branch and no latency.

**Gate:** needs V262-13 merged (the shadow section of `fetch_async.py`) and V262-10's `fetch.py` shape (`_live_chunk -> (prices, labels, times)`, `from . import fetch_async, runstate`).

**Files:**
- Modify: `swingbot/core/scanning/fetch_async.py` (import; cold-sample state; `reset_shadow`; append the cold sample and `shadow_crawl`)
- Modify: `swingbot/core/scanning/fetch.py` (import; `_shadow_points`; three lines in `_fetch_live_prices`)
- Modify: `swingbot/core/scanning/scan_run.py` (import; two lines around the base crawl; one telemetry entry)
- Modify: `tests/scanning/test_shadow_wiring.py` (created by V262-13)

**Interfaces:**
- Consumes: `fetch_async.shadow_frames(..., cold=True)`, `shadow_quotes`, `shadow_telemetry`, `_frame_sources`, `reset_shadow`, `shadow_on` (V262-9 / V262-13); `async_shadow.cold_sample_due(now, last_session)`, `session_key(now)`, `QuotePoint` (V262-12b); `fetch._run_bounded(fn, args, timeout_seconds, label)` (`fetch.py:185`), `fetch._timed_daily_batch(tickers, period) -> (frames, elapsed)` (`fetch.py:58`), `fetch._live_chunk` (V262-10); `config.DEFAULT_HISTORY_PERIOD`, `config.COLD_FETCH_TIMEOUT_SECONDS`.
- Produces: `fetch_async.shadow_crawl(tickers, frames, sync_at, *, now=None) -> None`; `fetch._shadow_points(result, labels, times) -> dict[str, QuotePoint]`; the scan telemetry key `async_diffs` (index Contracts, V262-13; shadow mode only). V262-26 deletes them with `async_shadow.py`.

**Design notes:**
- **Live prices.** `_fetch_live_prices` builds one `QuotePoint(price, label, served time, None)` per served ticker, only in shadow mode (`_shadow_points`), and hands the dict to `shadow_quotes` after the last chunk. `short_run` calls the same function, so the SHORT lane's quotes are compared too.
- **Frames.** `scan_run` stamps `crawl_at` before the base crawl (the earlier fetch time, so the completed-bar cutoff is conservative) and calls `shadow_crawl` after it. The hook sits in `scan_run`, not inside `_crawl_latest_data`, because `short_run` and `_crawl_bounded` also call that function per chunk.
- **Cold sample.** Once per session from 15:00 ET, `shadow_crawl` claims the session under a lock and starts a daemon thread, so the scan never waits. The thread runs the sync path's uncached batch (`_timed_daily_batch` → `get_daily_data_batch` → `router.daily_bars`, which reads no cache, in a spawned process via `_run_bounded`, as a cold crawl does). It then calls `shadow_frames(..., cold=True)`. Rows carry `cold: true` and a `cold_sample` row records `session`, `tickers`, `pairs`, `diffs`. The sync batch spends the sync router's normal budget (about one request per 19 symbols, once a day); only the async side is tier 5. A sample whose async side was denied logs `pairs: 0`, and V262-14 does not count it.
- `_sync_run_scan` gains three statements and one dict entry, no branch; `_fetch_live_prices` gains three statements, no branch.

- [ ] **Step 1: Write the failing tests** — `tests/scanning/test_shadow_wiring.py`

Add `import inspect` to the imports; `from swingbot.core.scanning import async_shadow, fetch_async` becomes `from swingbot.core.scanning import async_shadow, fetch, fetch_async, scan_run`; below `T = ...` add `TICKERS = ["A", "B", "SAP.DE"]`. Append:

```python
@pytest.mark.parametrize("value", ["off", "on"])
def test_shadow_crawl_outside_shadow_neither_compares_nor_samples(client, monkeypatch, value):
    _set_mode(monkeypatch, value)
    monkeypatch.setattr(fetch_async, "_spawn_cold", lambda fn, *args: pytest.fail("cold sample started"))
    fetch_async.shadow_crawl(TICKERS, {"A": _bars()}, SYNC_AT, now=datetime(2026, 12, 3, 20, 5, tzinfo=UTC))
    assert client.calls == []


@pytest.fixture
def cold(client, monkeypatch):
    spawned = []

    def fake_run_bounded(fn, args, timeout_seconds, label):
        spawned.append((fn, args))
        return {t: _bars(source="alpaca") for t in args[0]}, 0.4
    monkeypatch.setattr(fetch, "_run_bounded", fake_run_bounded)
    monkeypatch.setattr(fetch_async, "_spawn_cold", lambda fn, *args: fn(*args))
    client.frames = {"A": _bars(), "B": _bars()}
    return spawned


def test_the_cold_sample_runs_once_per_session_from_15_00_et(cold, client, log_rows):
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=datetime(2026, 12, 3, 19, 30, tzinfo=UTC))   # 14:30 ET
    assert cold == []
    late = datetime(2026, 12, 3, 20, 5, tzinfo=UTC)                                                 # 15:05 ET
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=late)
    fetch_async.shadow_crawl(TICKERS, {}, SYNC_AT, now=late + timedelta(minutes=5))
    assert cold == [(fetch._timed_daily_batch, (["A", "B"], config.DEFAULT_HISTORY_PERIOD))]
    assert _drain()["frame_pairs_fetched"] == 2
    row = next(r for r in log_rows() if r["kind"] == "cold_sample")
    assert (row["tickers"], row["pairs"], row["diffs"]) == (2, 2, 0)


@pytest.mark.parametrize("value,handed", [("shadow", True), ("off", False)])
def test_live_prices_hand_the_served_quotes_to_the_shadow(monkeypatch, value, handed):
    _set_mode(monkeypatch, value)
    seen = []
    monkeypatch.setattr(fetch, "_run_bounded", lambda fn, args, timeout_seconds, label: (
        {"AAPL": 100.0}, {"AAPL": "alpaca", "__counts__": [], "__quote_at__": {"AAPL": T.isoformat()}}))
    monkeypatch.setattr(fetch_async, "shadow_quotes", seen.append)
    assert fetch._fetch_live_prices(["AAPL"]) == {"AAPL": 100.0}
    assert seen == [{"AAPL": QuotePoint(100.0, "alpaca", T, None)} if handed else {}]
    async_mode.reset_warned()


def test_the_scan_wires_the_crawl_shadow_and_the_telemetry():
    source = inspect.getsource(scan_run._sync_run_scan)
    crawl = source.index("fresh_data = fetch._crawl_latest_data(tickers, progress)")
    assert source.index("crawl_at = datetime.now(timezone.utc)") < crawl
    assert source.index("fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)") > crawl
    assert "**fetch_async.shadow_telemetry()," in source
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_shadow_wiring.py`
Expected: FAIL — the new tests fail with `AttributeError: ... has no attribute '_spawn_cold'` / `'shadow_crawl'`, the live-price test sees no hand-over, and the scan source check finds no `crawl_at`; V262-13's nine tests pass.

- [ ] **Step 3: Implement the cold sample** — `swingbot/core/scanning/fetch_async.py`

1. Add `import threading` to the imports.
2. Below `_COMPARABLE = ...` add:

```python
_cold_lock = threading.Lock()
_cold_state: dict = {"session": None}
```

3. Replace V262-13's `reset_shadow` with:

```python
def reset_shadow() -> None:
    """Tests: drop the counts and forget the session's cold sample."""
    _tally.snapshot_and_clear()
    with _cold_lock:
        _cold_state["session"] = None
```

4. Append at the end of the module:

```python
def _spawn_cold(fn, *args) -> None:
    threading.Thread(target=fn, args=args, name="async-shadow-cold", daemon=True).start()


def _cold_sample(tickers: list, period: str) -> None:
    """The session's forced cold sample: the sync path's uncached batch (a
    spawned process, as a cold crawl runs it) against the async refetch.
    Every pair lands in the fetched bucket."""
    from swingbot.core.scanning import fetch
    sync_at = datetime.now(timezone.utc)
    got = fetch._run_bounded(fetch._timed_daily_batch, (list(tickers), period),
                             int(getattr(config, "COLD_FETCH_TIMEOUT_SECONDS", 180)),
                             label=f"async shadow: cold sample of {len(tickers)} ticker(s)")
    frames = (got or ({}, None))[0] or {}
    shadow_frames(frames, _frame_sources(frames), period, sync_at, cold=True)


def _claim_cold_sample(now: datetime) -> bool:
    with _cold_lock:
        if not async_shadow.cold_sample_due(now, _cold_state["session"]):
            return False
        _cold_state["session"] = async_shadow.session_key(now)
        return True


def shadow_crawl(tickers: list, frames: dict, sync_at: datetime, *, now: datetime | None = None) -> None:
    """After the base crawl: its frames to shadow_frames and, once per session
    from 15:00 ET, the forced cold sample on a daemon thread (the scan never
    waits). No-op unless shadow."""
    if not shadow_on():
        return
    period = config.DEFAULT_HISTORY_PERIOD
    shadow_frames(frames, _frame_sources(frames), period, sync_at)
    wanted, _ = router.split_alpaca(list(tickers))
    if wanted and _claim_cold_sample(now or datetime.now(timezone.utc)):
        _spawn_cold(_cold_sample, wanted, period)
```

- [ ] **Step 4: Hand the live prices over** — `swingbot/core/scanning/fetch.py`

1. `from . import fetch_async, runstate` (V262-10) becomes `from . import async_shadow, fetch_async, runstate`.

2. Below `_live_chunk` (V262-10) add:

```python
def _shadow_points(result: dict, labels: dict, times: dict) -> dict:
    """v262 shadow: one chunk's served quotes as comparator points (price, label,
    served time); {} unless MARKETDATA_ASYNC=shadow. Deleted by V262-26."""
    if not fetch_async.shadow_on():
        return {}
    return {t: async_shadow.QuotePoint(float(p), labels.get(t), times.get(t), None)
            for t, p in result.items()}
```

3. In `_fetch_live_prices`: add `points: dict = {}` directly after `prices: dict = {}`; inside the loop, directly after `result, sources, times = _live_chunk(chunk, timeout)`, add `points.update(_shadow_points(result, sources, times))`; directly before the closing `log.info("Live-price fetch complete ...")`, add `fetch_async.shadow_quotes(points)   # v262: no-op unless shadow`. Append to its docstring: "v262: in MARKETDATA_ASYNC=shadow the served quotes are handed to fetch_async.shadow_quotes after the last chunk (non-blocking)."

- [ ] **Step 5: Wire the base crawl and the telemetry** — `swingbot/core/scanning/scan_run.py`

1. Rewrap the `from . import (analyze, dedup, fetch, ...)` block with `fetch_async` after `fetch`:

```python
from . import (analyze, dedup, fetch, fetch_async, lane_overlap, progress_store, regime_scan,
               rejection_recorder, runstate, shock_scan, short_funnel, strategy_pass, telemetry)
```

2. In `_sync_run_scan`, replace `    fresh_data = fetch._crawl_latest_data(tickers, progress)` with:

```python
    crawl_at = datetime.now(timezone.utc)   # v262: the shadow's earlier fetch time
    fresh_data = fetch._crawl_latest_data(tickers, progress)
    fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)   # v262: no-op unless MARKETDATA_ASYNC=shadow
```

(`datetime` and `timezone` are already imported, `scan_run.py:10`.)

3. In the `scan_stats = {...}` literal, directly after `**_shadow_telemetry(analysis_ctx),` add:

```python
            **fetch_async.shadow_telemetry(),   # v262: async_diffs, shadow mode only
```

- [ ] **Step 6: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_shadow_wiring.py` — Expected: PASS (15 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py` — Expected: PASS (V262-10's chunks unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py` — Expected: PASS (V261-11 / V262-10 source checks still find their lines).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_telemetry_sources.py` — Expected: PASS (no `async_diffs` key outside shadow).
- `python scripts/dev/complexity_gate.py` — Expected: `_sync_run_scan` and `_fetch_live_prices` not above their baselines; no new function at or above 15.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/fetch_async.py swingbot/core/scanning/fetch.py swingbot/core/scanning/scan_run.py tests/scanning/test_shadow_wiring.py
git commit -m "feat(scanning): v262 shadow cold sample, live-price hand-over, crawl and telemetry hooks (V262-13b)"
```

