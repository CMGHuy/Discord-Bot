# v262 — Async fetch path and quote freshness, part 6: enrichment, headroom, release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md) § Enrichment: profile first, § Refresh budget and rate-limit headroom, § Rollout, § Switch and shadow soak, § Error handling, § Results
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part closes the plan. V262-20 records real frames from the live cache and
pins today's enrichment output as golden hashes, before anything changes.
V262-21 adds `market_context.context_block` so the SPY series are computed once,
and proves `attach(ctx=...)` equals today's `attach` bit for bit. V262-22 makes
the three `attach` callers pass the block. V262-23 builds the headroom table and
sets the provider budget defaults from it. V262-24 writes the docs and the
`shadow` runbook. V262-25 is the production step: soak readback, the switch to
`on` through `mirror-prod`, goals 1-2, the refresher check and the watchlist
steps (part 6b). V262-26 deletes every shadow artifact and V262-26b the scan's sync Alpaca
branches, once `on` has run 10 clean weekday sessions.

Two things this part adds that the ledger did not name (reported to the
controller): V262-20 splits the `scanning` test suite by feature, because v262
pushes it past `max_tests = 1200` (1160 test functions on 2026-12-03 before
v262's ~80 new ones); and V262-26 was split into V262-26 (the shadow artifacts and the `shadow` mode) and
V262-26b (the sync branches, with a test-suite routing fixture) to stay under 20 KB per task.

---

# Phase 6: Enrichment, headroom, release

### Task V262-20: Recorded-scan fixture and golden enrichment hashes

**Model:** sonnet — a recording script, a committed fixture and a characterization test; the one judgment call (which frames) is fixed below.

**Gate:** none inside v262 (independent starter). Run it **before** V262-21 is merged: the golden hashes must come from today's `market_context.attach`.

**Files:**
- Create: `scripts/dev/record_scan_fixture.py`
- Create: `tests/fixtures/v262_recorded_scan/` (`<TICKER>.csv` per frame, `manifest.json`, `golden_hashes.json`)
- Create: `tests/scanning/test_enrichment_golden.py`
- Modify: `tests/suites.toml` (split `scanning` by feature; new suite `scanning-short-shock`)

**Interfaces:**
- Consumes: `market_context.attach(df, *, spy_df, cot_df=None)` (`swingbot/core/market/market_context.py:88`); `data_store.load_normalized_file(path, label="")` (`swingbot/core/marketdata/data_store.py:378`, the same normalisation `fetch._load_cached_daily` applies through `load_normalized`); `config.MARKET_REGIME_TICKER` (`"SPY"`).
- Produces (in the test module, consumed by V262-22 and by the script): `FIXTURE_DIR: Path`; `load_frames(fixture_dir: Path = FIXTURE_DIR) -> dict[str, pd.DataFrame]`; `enrich_frames(frames: dict, spy_df: pd.DataFrame) -> dict` (today's scan loop, `scan_run.py:791-802`: `attach` on every non-empty frame); `hash_frames(frames: dict) -> dict[str, str]`; `golden() -> dict[str, str]`. Script: `refuse_backtest_cache(source: Path) -> None`, `copy_frames(source: Path, out: Path, tickers: list[str], rows: int) -> dict[str, str]`, `main(argv=None) -> int`.

**Design notes:**
- **Which cache.** Production runs `DAILY_DELTA_FETCH=true` (findings, part 3b), so the live crawl reads `market_data/daily_alpaca/<TICKER>.csv`. The fixture copies those files from the VM (read-only access, standing permission). Never `data/backtest_cache/` (`known-traps.md` § Two OHLCV caches): the script refuses any source path containing `backtest_cache`.
- **Frames.** `SPY, AAPL, MSFT, NVDA, JPM, XOM, XLK, XLF`: the regime ticker, five watchlist names across sectors, and two sector ETFs (the frames `_fetch_frames` adds). Each file keeps its header and its last 600 data lines, bytes otherwise untouched (600 > 252 + 63 bars, enough for every `ctx_*` series to be non-NaN at the end). About 40 KB per file.
- **Clock.** Nothing on this path reads the clock (`attach` and `load_normalized_file` are pure over the CSV), so no freeze is needed; the manifest records `recorded_at` only for provenance.
- **Hash.** sha256 over the column names with dtypes, the index dtype and `pd.util.hash_pandas_object(df, index=True)`. A NaN, a dtype change or a moved bar changes it. The manifest stores the pandas version; a different installed pandas fails the test with that message (the hash is version-bound, the repo pins pandas).
- **Suite split.** `tests/scanning/` holds 1160 test functions (limit 1200) and v262 adds about 80 more there. The SHORT lane and market-shock tests (`test_shock_*`, `test_short_*`, 211 functions today) become their own suite. Globs are exhaustive over `test_*.py`, so new files land in a leg without a manifest edit. `test_shadow_wiring.py` (V262-13) also matches `test_sh*`; the description says so, and V262-26 deletes it.

- [ ] **Step 1: Split the scanning suite** — `tests/suites.toml`

Replace the `[suites.scanning]` block with:

```toml
[suites.scanning]
description = "the scan engine and everything it posts (all of tests/scanning/ but test_sh*)"
paths = ["tests/scanning/test_[a-r]*.py", "tests/scanning/test_s[!h]*.py", "tests/scanning/test_[t-z]*.py"]

[suites.scanning-short-shock]
description = "the SHORT lane and the market-shock pass (tests/scanning/test_sh*)"
paths = ["tests/scanning/test_sh*.py"]
```

Directly above `[suites.scanning]` add one comment line: `# tests/scanning/ is split by feature: test_sh* (SHORT lane, market shock; v262's test_shadow_wiring until V262-26) vs the rest; the globs are exhaustive over test_*.py.`

Run: `python scripts/dev/testrun.py file tests/dev/test_suites.py`
Expected: PASS (every file in exactly one suite; both legs under 1200).

- [ ] **Step 2: Write the failing test** — create `tests/scanning/test_enrichment_golden.py`

```python
"""v262 V262-20: enrichment golden on frames recorded from the live cache.

The frames under tests/fixtures/v262_recorded_scan/ were copied from
production's market_data/daily_alpaca/ (never data/backtest_cache/) by
scripts/dev/record_scan_fixture.py, which also wrote golden_hashes.json with
the market_context.attach of the day. V262-21/22 change how the SPY context is
computed; these hashes must not move."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import market_context
from swingbot.core.marketdata import data_store

REPO = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO / "tests" / "fixtures" / "v262_recorded_scan"


def _manifest(fixture_dir: Path = FIXTURE_DIR) -> dict:
    return json.loads((fixture_dir / "manifest.json").read_text(encoding="utf-8"))


def load_frames(fixture_dir: Path = FIXTURE_DIR) -> dict:
    """The recorded frames, normalised exactly as the scan's cache read does."""
    return {t: data_store.load_normalized_file(str(fixture_dir / f"{t}.csv"), label=t)
            for t in _manifest(fixture_dir)["tickers"]}


def enrich_frames(frames: dict, spy_df: pd.DataFrame) -> dict:
    """Today's scan loop (scan_run.py, the market-context block): attach on
    every non-empty frame, the rest passed through."""
    out = dict(frames)
    for ticker, df in frames.items():
        if df is None or getattr(df, "empty", True):
            continue
        out[ticker] = market_context.attach(df, spy_df=spy_df)
    return out


def _digest(df: pd.DataFrame) -> str:
    h = hashlib.sha256()
    h.update("|".join(f"{c}:{df[c].dtype}" for c in df.columns).encode())
    h.update(str(df.index.dtype).encode())
    h.update(pd.util.hash_pandas_object(df, index=True).values.tobytes())
    return h.hexdigest()


def hash_frames(frames: dict) -> dict:
    return {t: _digest(df) for t, df in sorted(frames.items()) if df is not None}


def golden() -> dict:
    return json.loads((FIXTURE_DIR / "golden_hashes.json").read_text(encoding="utf-8"))


def _script():
    path = REPO / "scripts" / "dev" / "record_scan_fixture.py"
    spec = importlib.util.spec_from_file_location("record_scan_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_fixture_files_match_the_manifest():
    manifest = _manifest()
    assert config.MARKET_REGIME_TICKER in manifest["tickers"]
    assert "backtest_cache" not in manifest["source"]
    for ticker in manifest["tickers"]:
        data = (FIXTURE_DIR / f"{ticker}.csv").read_bytes()
        assert hashlib.sha256(data).hexdigest() == manifest["sha256"][ticker], ticker


def test_every_recorded_frame_loads_with_enough_bars():
    frames = load_frames()
    assert all(df is not None and len(df) >= 400 for df in frames.values())


def test_enrichment_output_equals_the_golden_hashes():
    assert _manifest()["pandas"] == pd.__version__, "golden hashes are bound to the pinned pandas"
    frames = load_frames()
    enriched = enrich_frames(frames, frames[config.MARKET_REGIME_TICKER])
    assert hash_frames(enriched) == golden()


def test_the_context_block_is_really_there_at_the_last_bar():
    frames = load_frames()
    enriched = enrich_frames(frames, frames[config.MARKET_REGIME_TICKER])
    last = enriched["AAPL"].iloc[-1]
    assert last["ctx_regime"] == last["ctx_regime"]          # not NaN
    assert 0.0 <= last["ctx_rv_pct"] <= 1.0


def test_hash_sees_a_one_bar_change():
    frames = load_frames()
    spy = frames[config.MARKET_REGIME_TICKER]
    base = hash_frames(enrich_frames({"AAPL": frames["AAPL"]}, spy))
    moved = frames["AAPL"].copy()
    moved.iloc[-1, moved.columns.get_loc("Close")] += 0.01
    assert hash_frames(enrich_frames({"AAPL": moved}, spy)) != base


def test_the_script_refuses_the_backtest_cache(tmp_path):
    with pytest.raises(SystemExit):
        _script().refuse_backtest_cache(tmp_path / "data" / "backtest_cache")


def test_copy_frames_keeps_the_header_and_the_last_rows(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "AAA.csv").write_bytes(b"Date,Close\n2026-01-01,1\n2026-01-02,2\n2026-01-03,3\n")
    digests = _script().copy_frames(src, out, ["AAA"], rows=2)
    data = (out / "AAA.csv").read_bytes()
    assert data == b"Date,Close\n2026-01-02,2\n2026-01-03,3\n"
    assert digests == {"AAA": hashlib.sha256(data).hexdigest()}
```

- [ ] **Step 3: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/scanning/test_enrichment_golden.py`
Expected: FAIL — `FileNotFoundError` for `tests/fixtures/v262_recorded_scan/manifest.json` and for `scripts/dev/record_scan_fixture.py`.

- [ ] **Step 4: Write the recording script** — create `scripts/dev/record_scan_fixture.py`

```python
"""v262 V262-20: record the enrichment golden from live cache frames.

    python scripts/dev/record_scan_fixture.py --source <dir of TICKER.csv> \
        [--tickers SPY,AAPL,...] [--rows 600] [--out tests/fixtures/v262_recorded_scan]

`--source` is a copy of production's market_data/daily_alpaca/ (the live
crawl's cache with DAILY_DELTA_FETCH=true). data/backtest_cache/ is refused:
the backtest cache is a different adjustment basis and never the scan's input
(docs/claude/known-traps.md, Two OHLCV caches). Each file keeps its header and
its last --rows data lines. golden_hashes.json is computed with the
market_context.attach of the checkout this runs in -- record before V262-21.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "tests" / "fixtures" / "v262_recorded_scan"
DEFAULT_TICKERS = ("SPY", "AAPL", "MSFT", "NVDA", "JPM", "XOM", "XLK", "XLF")
DEFAULT_ROWS = 600


def refuse_backtest_cache(source: Path) -> None:
    if "backtest_cache" in Path(source).resolve().as_posix():
        raise SystemExit(f"refused: {source} is the backtest cache; record from the live "
                         "market_data/ cache (known-traps.md, Two OHLCV caches)")


def copy_frames(source: Path, out: Path, tickers: list[str], rows: int) -> dict[str, str]:
    """Header plus the last `rows` lines of each <TICKER>.csv; sha256 per written file."""
    out.mkdir(parents=True, exist_ok=True)
    digests: dict[str, str] = {}
    for ticker in tickers:
        src = Path(source) / f"{ticker}.csv"
        if not src.is_file():
            raise SystemExit(f"missing {src}")
        lines = src.read_bytes().splitlines(keepends=True)
        data = b"".join(lines[:1] + lines[1:][-rows:])
        (out / f"{ticker}.csv").write_bytes(data)
        digests[ticker] = hashlib.sha256(data).hexdigest()
    return digests


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--tickers", default=",".join(DEFAULT_TICKERS))
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    refuse_backtest_cache(args.source)
    tickers = [t.strip().upper() for t in args.tickers.split(",") if t.strip()]
    digests = copy_frames(args.source, args.out, tickers, args.rows)

    import pandas as pd
    sys.path.insert(0, str(REPO))
    from tests.scanning.test_enrichment_golden import enrich_frames, hash_frames, load_frames
    _write_json(args.out / "manifest.json", {
        "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": args.source.as_posix(), "tickers": tickers, "rows": args.rows,
        "sha256": digests, "pandas": pd.__version__,
        "note": "copied from the live market_data/ cache, never data/backtest_cache/"})
    frames = load_frames(args.out)
    _write_json(args.out / "golden_hashes.json", hash_frames(enrich_frames(frames, frames[tickers[0]])))
    print(f"recorded {len(tickers)} frame(s) into {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

`tickers[0]` is the regime ticker: keep `SPY` first in `--tickers`.

- [ ] **Step 5: Copy the frames from production (read-only) and record**

```bash
mkdir -p "$SCRATCH/v262_frames"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot/market_data && tar czf - daily_alpaca/SPY.csv daily_alpaca/AAPL.csv daily_alpaca/MSFT.csv daily_alpaca/NVDA.csv daily_alpaca/JPM.csv daily_alpaca/XOM.csv daily_alpaca/XLK.csv daily_alpaca/XLF.csv" > "$SCRATCH/v262_frames/frames.tgz"
tar xzf "$SCRATCH/v262_frames/frames.tgz" -C "$SCRATCH/v262_frames"
python scripts/dev/record_scan_fixture.py --source "$SCRATCH/v262_frames/daily_alpaca"
```

(`$SCRATCH` is the session scratchpad directory.) If a file is missing on the VM (`tar: ... Cannot stat`), list `market_data/daily_alpaca/` read-only and replace that ticker with another watchlist name of the same kind; never fall back to `data/backtest_cache/`.

- [ ] **Step 6: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_enrichment_golden.py` — Expected: PASS (7 passed).
- `python scripts/dev/testrun.py file tests/dev/test_suites.py` — Expected: PASS.
- `git status --short tests/fixtures/v262_recorded_scan` — Expected: 8 CSV files plus `manifest.json` and `golden_hashes.json`, none ignored.

- [ ] **Step 7: Commit**

```bash
git add scripts/dev/record_scan_fixture.py tests/fixtures/v262_recorded_scan tests/scanning/test_enrichment_golden.py tests/suites.toml
git commit -m "test(scanning): v262 recorded-scan fixture and golden enrichment hashes; split the scanning suite (V262-20)"
```

### Task V262-21: `context_block` and `attach(ctx=)` bit for bit

**Model:** opus — touches the market-context alignment that guards against lookahead; the change must be provably output-identical, including NaN placement and dtypes.

**Gate:** needs V262-20 merged (the golden hashes are recorded from the old `attach`). Check: `git grep -n "golden_hashes" -- tests/scanning/test_enrichment_golden.py` returns a hit.

**Files:**
- Modify: `swingbot/core/market/market_context.py` (`attach` at :88-112; new `ContextBlock`, `context_block`, `block_for`)
- Modify: `tests/market/test_market_context.py` (append tests; suite `market-signals`)

**Interfaces:**
- Consumes: `regime_series(spy_df)` (`swingbot/core/edge/regime2.py:52`), `_rv_percentile`, `_spy_down`, `_spy_ret63` (`market_context.py:60-85`); test helpers `make_ohlcv`, `make_trend_df` (`tests/conftest.py`), `_spy(n)` (top of the test module).
- Produces (index Contracts, V262-21): `@dataclass(frozen=True) ContextBlock(series: tuple[tuple[str, pd.Series], ...])`; `context_block(spy_df: pd.DataFrame) -> ContextBlock`; `block_for(spy_df: pd.DataFrame) -> ContextBlock` (one-entry memo keyed by `(id(spy_df), len(spy_df), spy_df.index[-1])`, holding a strong reference to the memoised frame so its `id` cannot be reused while memoised; guarded by a lock); `attach(df, *, spy_df, cot_df=None, ctx: ContextBlock | None = None) -> pd.DataFrame`.

**Design notes:**
- **One code path.** `attach(ctx=None)` builds the block with `context_block(spy_df)` and then runs the same loop as `attach(ctx=block)`: `out[col] = series.reindex(out.index, method="ffill")` per column, then the reserved NaN column. The two paths can only differ if the block's series differ, which is what the tests pin.
- **Same errors.** `attach` still raises `ValueError` for a `spy_df` without `Close` (also with `ctx` given) and `NotImplementedError` for `cot_df`, in that order.
- **NO-LOOKAHEAD.** Alignment stays ffill only; `test_attach_is_truncation_invariant` and `test_new_spy_columns_are_truncation_invariant` are untouched and must pass. `block_for` is only a cache of `context_block` for the same frame object.
- **Memo key.** `(id(spy_df), len(spy_df), last index)` plus an identity check on the held frame. A caller that mutates SPY's values in place without changing length or last bar would get a stale block; no caller does (every scan-side frame operation copies), and the docstring says so.
- **Thread safety.** Scan analysis and the SHORT lane may run `attach` from several threads; the memo read and write sit under one `threading.Lock`. The block's series are never mutated (`reindex` returns new objects), so sharing them is safe.

- [ ] **Step 1: Write the failing tests** — append to `tests/market/test_market_context.py`

```python
def _pre_spy_frame():
    return make_ohlcv(np.full(260, 50.0), start="2018-01-01")


def _holes_frame():
    return _spy(300).iloc[::3].copy()


@pytest.mark.parametrize("make_df", [lambda: make_trend_df(300, 0.10), _holes_frame, _pre_spy_frame],
                         ids=["plain", "index-holes", "starts-before-spy"])
def test_attach_ctx_equals_per_frame(make_df):
    spy, df = _spy(300), make_df()
    per_frame = mc.attach(df, spy_df=spy)
    with_block = mc.attach(df, spy_df=spy, ctx=mc.context_block(spy))
    pd.testing.assert_frame_equal(with_block, per_frame, check_exact=True)
    assert list(with_block.dtypes) == list(per_frame.dtypes)
    assert with_block.isna().equals(per_frame.isna())


def test_the_block_carries_the_four_spy_series_in_attach_order():
    block = mc.context_block(_spy())
    assert [name for name, _ in block.series] == ["ctx_regime", "ctx_rv_pct", "ctx_spy_down", "ctx_spy_ret63"]
    assert block.series[0][1].equals(regime_series(_spy()))


def test_attach_with_a_block_computes_no_spy_series(monkeypatch):
    spy, df = _spy(), make_trend_df(300, 0.10)
    block = mc.context_block(spy)
    monkeypatch.setattr(mc, "regime_series", lambda s: pytest.fail("recomputed regime_series"))
    monkeypatch.setattr(mc, "_rv_percentile", lambda s: pytest.fail("recomputed rv percentile"))
    out = mc.attach(df, spy_df=spy, ctx=block)
    assert mc.has_context(out)


def test_block_for_memoises_the_same_frame_object(monkeypatch):
    spy, calls = _spy(), []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda s: calls.append(1) or real(s))
    first, second = mc.block_for(spy), mc.block_for(spy)
    assert first is second and len(calls) == 1


def test_block_for_recomputes_for_a_copy_or_a_grown_frame(monkeypatch):
    spy, calls = _spy(), []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda s: calls.append(len(s)) or real(s))
    mc.block_for(spy)
    mc.block_for(spy.copy())
    mc.block_for(spy.iloc[:-1])
    assert calls == [400, 400, 399]


def test_attach_ctx_is_truncation_invariant():
    spy, df, i = _spy(400), make_trend_df(400, 0.10), 350
    full = mc.attach(df, spy_df=spy, ctx=mc.block_for(spy)).iloc[i]
    cut_spy = spy.iloc[:i + 1]
    truncated = mc.attach(df.iloc[:i + 1], spy_df=cut_spy, ctx=mc.block_for(cut_spy)).iloc[i]
    for col in ("ctx_regime", "ctx_spy_down"):
        assert full[col] == truncated[col] or (full[col] != full[col] and truncated[col] != truncated[col])
    assert full["ctx_rv_pct"] == pytest.approx(truncated["ctx_rv_pct"], nan_ok=True)
    assert full["ctx_spy_ret63"] == pytest.approx(truncated["ctx_spy_ret63"], nan_ok=True)


def test_attach_with_a_block_still_rejects_a_spy_frame_without_close():
    spy = _spy()
    block = mc.context_block(spy)
    with pytest.raises(ValueError):
        mc.attach(make_trend_df(300, 0.10), spy_df=spy.drop(columns=["Close"]), ctx=block)


def test_context_block_rejects_a_spy_frame_without_close():
    with pytest.raises(ValueError):
        mc.context_block(_spy().drop(columns=["Close"]))
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/market/test_market_context.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.market.market_context' has no attribute 'context_block'` (and `TypeError: attach() got an unexpected keyword argument 'ctx'`); the existing tests pass.

- [ ] **Step 3: Implement** — `swingbot/core/market/market_context.py`

1. Imports: below `from __future__ import annotations` add `import threading` and `from dataclasses import dataclass`.

2. Replace `attach` (lines 88-112) with:

```python
@dataclass(frozen=True)
class ContextBlock:
    """v262: the four SPY-derived series of the ctx_* block, computed once per
    SPY frame and reindexed onto each ticker by attach(ctx=...). Order is the
    column order attach writes."""
    series: tuple[tuple[str, pd.Series], ...]


def _check_spy(spy_df: pd.DataFrame) -> None:
    if "Close" not in spy_df.columns:
        raise ValueError("spy_df must carry a 'Close' column to derive context from")


def context_block(spy_df: pd.DataFrame) -> ContextBlock:
    """The SPY series attach() needs, computed once (v262; was once per frame)."""
    _check_spy(spy_df)
    return ContextBlock(series=(("ctx_regime", regime_series(spy_df)),
                                ("ctx_rv_pct", _rv_percentile(spy_df)),
                                ("ctx_spy_down", _spy_down(spy_df)),
                                ("ctx_spy_ret63", _spy_ret63(spy_df))))


_memo_lock = threading.Lock()
_memo: dict = {"key": None, "spy": None, "block": None}


def block_for(spy_df: pd.DataFrame) -> ContextBlock:
    """context_block(spy_df), memoised for the last SPY frame object seen.

    Keyed by (id, length, last bar) and an identity check on the held frame;
    the strong reference keeps that id from being reused while memoised. A
    caller that edited SPY's values in place without changing its length or
    last bar would get a stale block -- frames are copied, never edited, on
    every scan path."""
    key = (id(spy_df), len(spy_df), spy_df.index[-1] if len(spy_df) else None)
    with _memo_lock:
        if _memo["key"] == key and _memo["spy"] is spy_df:
            return _memo["block"]
        block = context_block(spy_df)
        _memo.update(key=key, spy=spy_df, block=block)
        return block


def attach(df: pd.DataFrame, *, spy_df: pd.DataFrame,
           cot_df: pd.DataFrame | None = None, ctx: ContextBlock | None = None) -> pd.DataFrame:
    """Return a copy of `df` carrying the context block.

    Alignment is **ffill only** -- never bfill, never interpolate. SPY is the
    calendar; a ticker's index has holes (halts, late listings) and may start
    before SPY's history. Bars with no prior SPY observation stay NaN, and NaN
    blocks downstream, matching entry_filters' `.fillna(False)` convention.

    v262: `ctx` is context_block(spy_df) (or block_for(spy_df)) computed once
    per scan; without it the block is computed here, as before. Both paths
    run the same loop, so the output is identical bit for bit.
    """
    _check_spy(spy_df)
    if cot_df is not None:      # P2b; the parameter exists so the seam is stable
        raise NotImplementedError("ctx_cot_z is reserved for P2b (see spec section 6)")

    block = ctx if ctx is not None else context_block(spy_df)
    out = df.copy()
    for col, series in block.series:
        out[col] = series.reindex(out.index, method="ffill")

    for col in _RESERVED:
        out[col] = np.nan

    return out
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/market/test_market_context.py` — Expected: PASS (every existing test, `test_attach_is_truncation_invariant` included, plus 10 new cases).
- `python scripts/dev/testrun.py file tests/scanning/test_enrichment_golden.py` — Expected: PASS (golden hashes unchanged: the `ctx=None` path now runs through `context_block`).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `market_context.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/market/market_context.py tests/market/test_market_context.py
git commit -m "feat(market): v262 context_block once per SPY frame, attach(ctx=) bit for bit (V262-21)"
```

### Task V262-22: The three `attach` callers pass the block

**Model:** opus — edits `_sync_run_scan` (F, 94, legacy) and two other scan paths; the output must stay byte-identical and the legacy function must not get more complex.

**Gate:** needs V262-21 merged (`market_context.block_for`; check `git grep -n "def block_for" -- swingbot/core/market/market_context.py`), and V262-11 and V262-13b merged (they edit `scan_run.py` first; check `git grep -n "shadow_crawl" -- swingbot/core/scanning/scan_run.py`). No hit means stop and report.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` (the market-context block in `_sync_run_scan`, `scan_run.py:791-802` today; new helper `_attach_market_context`)
- Modify: `swingbot/core/scanning/short_run.py` (`_stamp_context`, `short_run.py:53-64`)
- Modify: `swingbot/core/scanning/strategy_pass.py` (`strategy_signals`, `strategy_pass.py:56`)
- Modify: `tests/scanning/test_enrichment_golden.py` (append the scan-helper golden test)
- Create: `tests/scanning/test_context_block_callers.py` (suite `scanning`)

**Interfaces:**
- Consumes: `market_context.block_for(spy_df) -> ContextBlock`, `attach(df, *, spy_df, cot_df=None, ctx=None)`, `context_block(spy_df)` (V262-21); `load_frames`, `hash_frames`, `golden` (V262-20, `tests/scanning/test_enrichment_golden.py`); `swallowed(log, tag, exc, msg, *args, level=..., exc_info=...)`.
- Produces: `scan_run._attach_market_context(fresh_data: dict, spy_df: pd.DataFrame) -> int` (stamps in place, returns the count stamped). No later task consumes it.

**Design notes:**
- **Where the block is computed.** Each caller calls `market_context.block_for(spy_df)` inside its existing per-frame `try`, right where it called `attach`. The memo computes the block on the first frame and returns it for the rest, so a SPY frame without `Close` still fails per frame with today's swallowed error, and nothing new can raise outside the existing handlers.
- **`_sync_run_scan`.** The loop moves out into `_attach_market_context` with the same swallowed tag `scan.run_scan.market_context` (still one handler with that tag, so the ratchet's uniqueness holds). `_sync_run_scan` keeps `if spy_df is not None:`, the helper call and the `log.info` line, so its complexity falls.
- **Other callers.** `short_run._stamp_context` is also used by `outlook_run.py:290` and `scan_replay.py:292,344`; the change is output-identical, so those paths are covered by the same equality test. `strategy_pass.strategy_signals` attaches only for a frame without context (`has_context` guard unchanged).
- The recorded-scan golden (V262-20) is run through the new scan helper, which proves the scan path end to end on real frames.

- [ ] **Step 1: Write the failing tests** — create `tests/scanning/test_context_block_callers.py`

```python
"""v262 V262-22: the three market_context.attach callers pass the block
computed once per scan; output identical to the per-frame attach."""
from __future__ import annotations

import inspect
import logging

import pandas as pd
import pytest

from swingbot.core.market import market_context as mc
from swingbot.core.scanning import scan_run, short_run, strategy_pass
from tests.conftest import make_trend_df


def _spy():
    return make_trend_df(400, 0.15)


@pytest.fixture
def counted(monkeypatch):
    """Lengths of the SPY frames context_block was computed for."""
    calls = []
    real = mc.context_block
    monkeypatch.setattr(mc, "context_block", lambda spy: calls.append(len(spy)) or real(spy))
    return calls


def test_scan_helper_computes_the_block_once_and_matches_per_frame(counted):
    spy = _spy()
    frames = {"SPY": spy, "A": make_trend_df(300, 0.10), "B": make_trend_df(350, -0.05),
              "EMPTY": pd.DataFrame(), "NONE": None}
    expected = {t: mc.attach(df, spy_df=spy) for t, df in frames.items()
                if df is not None and not df.empty}
    counted.clear()
    assert scan_run._attach_market_context(frames, spy) == 3
    assert counted == [400]
    for ticker, df in expected.items():
        pd.testing.assert_frame_equal(frames[ticker], df, check_exact=True)
    assert frames["EMPTY"].empty and frames["NONE"] is None


def test_scan_helper_keeps_the_raw_frame_when_attach_fails(monkeypatch, caplog):
    raw = make_trend_df(300, 0.10)
    frames = {"A": raw}

    def boom(df, **kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(mc, "attach", boom)
    with caplog.at_level(logging.ERROR):
        assert scan_run._attach_market_context(frames, _spy()) == 0
    assert frames["A"] is raw
    assert "market_context.attach failed for A" in caplog.text


def test_the_scan_calls_the_helper_and_attaches_nowhere_else():
    src = inspect.getsource(scan_run._sync_run_scan)
    assert "_attach_market_context(fresh_data, spy_df)" in src
    assert "market_context.attach(" not in src


def test_short_lane_stamp_passes_the_block(counted):
    spy = _spy()
    frames = {"A": make_trend_df(300, 0.10), "B": make_trend_df(300, 0.20)}
    expected = {t: mc.attach(df, spy_df=spy) for t, df in frames.items()}
    counted.clear()
    out = short_run._stamp_context(frames, spy)
    assert counted == [400]
    for ticker, df in expected.items():
        pd.testing.assert_frame_equal(out[ticker], df, check_exact=True)


def test_short_lane_stamp_keeps_the_raw_frame_on_failure():
    spy = _spy().drop(columns=["Close"])
    raw = make_trend_df(300, 0.10)
    assert short_run._stamp_context({"A": raw}, spy)["A"] is raw


def test_strategy_signals_attach_with_the_block(monkeypatch):
    spy, df, seen = _spy(), make_trend_df(300, 0.10), []
    real = mc.attach
    monkeypatch.setattr(mc, "attach", lambda d, **kw: seen.append(kw.get("ctx")) or real(d, **kw))
    monkeypatch.setattr(strategy_pass, "ENTRY_FUNCS", {})
    assert strategy_pass.strategy_signals(df, "2w", spy_df=spy) == []
    assert len(seen) == 1 and seen[0] is mc.block_for(spy)


def test_strategy_signals_leave_a_stamped_frame_alone(monkeypatch):
    spy = _spy()
    stamped = mc.attach(make_trend_df(300, 0.10), spy_df=spy)
    monkeypatch.setattr(mc, "attach", lambda *a, **kw: pytest.fail("re-attached a stamped frame"))
    monkeypatch.setattr(strategy_pass, "ENTRY_FUNCS", {})
    assert strategy_pass.strategy_signals(stamped, "2w", spy_df=spy) == []
```

Append to `tests/scanning/test_enrichment_golden.py`:

```python
def test_the_scan_helper_reproduces_the_golden_hashes():
    """V262-22: the scan's own enrichment helper (block once per scan) on the
    recorded frames gives the hashes recorded from the per-frame attach."""
    from swingbot.core.scanning import scan_run
    frames = load_frames()
    spy = frames[config.MARKET_REGIME_TICKER]
    assert scan_run._attach_market_context(frames, spy) == len(frames)
    assert hash_frames(frames) == golden()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_context_block_callers.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.scanning.scan_run' has no attribute '_attach_market_context'`; the short-lane test fails with `counted == [400, 400]`; the strategy test fails with `seen == [None]`; the two "leave alone / keep raw" tests pass.

- [ ] **Step 3: Implement the scan helper** — `swingbot/core/scanning/scan_run.py`

Add above `_sync_run_scan`:

```python
def _attach_market_context(fresh_data: dict, spy_df) -> int:
    """P0: stamp every non-empty crawled frame with the ctx_* block, in place.

    v262: the SPY series come from market_context.block_for, computed on the
    first frame and reused for the rest (was once per frame); the output is
    identical bit for bit. A frame whose attach fails keeps its raw frame and
    is logged loudly -- with REGIME_GATES_ENABLED on, entries_for() then
    raises MissingContextError for it, the intended fail-closed path.
    Returns the number of frames stamped."""
    stamped = 0
    for ticker, df in list(fresh_data.items()):
        if df is None or getattr(df, "empty", True):
            continue
        try:
            fresh_data[ticker] = market_context.attach(
                df, spy_df=spy_df, ctx=market_context.block_for(spy_df))
            stamped += 1
        except Exception as exc:
            swallowed(log, "scan.run_scan.market_context", exc,
                      "market_context.attach failed for %s", ticker,
                      level=logging.ERROR, exc_info=True)
    return stamped
```

In `_sync_run_scan`, replace the body of `if spy_df is not None:` in the market-context block (the `stamped = 0` loop through the `log.info("Market context attached ...")` line) with:

```python
    if spy_df is not None:
        stamped = _attach_market_context(fresh_data, spy_df)
        log.info("Market context attached to %d/%d frames", stamped, len(fresh_data))
```

Keep the comment block above it and the `elif getattr(config, "REGIME_GATES_ENABLED", False):` branch exactly as they are.

- [ ] **Step 4: Pass the block in the other two callers**

`swingbot/core/scanning/short_run.py`, in `_stamp_context`, the `try` body becomes:

```python
            stamped[ticker] = market_context.attach(df, spy_df=spy_df,
                                                    ctx=market_context.block_for(spy_df))
```

and its docstring gains: "v262: the SPY series are computed once (market_context.block_for)."

`swingbot/core/scanning/strategy_pass.py`, in `strategy_signals`, the `frame = ...` line becomes:

```python
    frame = (df_completed if market_context.has_context(df_completed)
             else market_context.attach(df_completed, spy_df=spy_df, ctx=market_context.block_for(spy_df)))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_context_block_callers.py` — Expected: PASS (7 passed).
- `python scripts/dev/testrun.py file tests/scanning/test_enrichment_golden.py` — Expected: PASS (8 passed; hashes unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_signals.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_scan_swallowed_tags.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` — Expected: PASS (the tag still has exactly one handler).
- `python scripts/dev/complexity_gate.py` — Expected: `_sync_run_scan` at or below its baseline; `_attach_market_context` under 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py swingbot/core/scanning/strategy_pass.py tests/scanning/test_context_block_callers.py tests/scanning/test_enrichment_golden.py
git commit -m "perf(scanning): v262 attach callers pass the once-per-scan context block (V262-22)"
```

### Task V262-23: Headroom table and provider budget defaults

**Model:** sonnet — a report script over the v261 event files plus a recorded config default; the budget rule is fixed below.

**Gate:** needs V262-2 merged (it edits `swingbot/config.py` first), V262-11b merged (the scan's fetches all emit `provider.call` with their kind), and V262-14 merged (`tests/reports/__init__.py` and the `tooling` suite entry; check `git grep -n "tests/reports/" -- tests/suites.toml`). Cross-plan: needs v261's event files on production (V261-8 `provider.call`, V261-11 `scan.finished`); with no `provider.call` line in the last 5 days, stop and report rather than invent numbers.

**Files:**
- Create: `scripts/reports/alpaca_headroom.py`
- Create: `tests/reports/test_alpaca_headroom.py` (suite `tooling`, directory registered by V262-14)
- Modify: `swingbot/config.py` (`ALPACA_BUDGET_PER_MINUTE`, `YF_BUDGET_PER_MINUTE` Fields, `config.py:928-934`)
- Modify: `.env.example` (`.env.example:508-510`)
- Modify: `docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md` (`## Results`: the headroom table)

**Interfaces:**
- Consumes: v261 event lines `{"ts", "event", "container", "pid", "scan_id", ...}` in `config.EVENTS_DIR/events-YYYY-MM-DD.jsonl`; `provider.call` fields `provider`, `kind`, `symbols`, `latency_ms`, `outcome`, `http_status`; `scan.finished` fields `duration_s`, `tickers`, `phases_s`, `alerts`, `errors` (V261-2/8/11 contracts); `config.FIELDS` (`Field.key`, `.default`, `.help`).
- Produces (index ledger): `headroom(calls_per_scan: dict[str, float], scans_per_min: float, tickers: int, limit: int) -> dict` with keys `tickers`, `scans_per_min`, `limit`, `by_kind`, `per_min`, `use_pct`, `within_goal`. Also `GOAL_PCT = 50.0`, `ALPACA_LIMIT = 200`, `ALPACA_CEILING = 180`, `YF_CEILING = 60`, `load_events(events_dir, days) -> list[dict]`, `scan_windows(rows) -> list[tuple[float, float, int]]`, `per_ticker_rates(rows, provider) -> dict[str, float]`, `peak_per_minute(rows, provider) -> int`, `recommend_budget(per_min, *, current, ceiling) -> int`, `report(rows, *, tickers, scans_per_min) -> dict`, `render(rep) -> str`, `main(argv=None) -> int`. V262-25 reruns it after the switch.

**Design notes:**
- **`calls_per_scan` is per watchlist ticker.** The spec's table is "calls per scan by kind × scans per minute × 150 tickers", so `headroom` takes each kind's calls per scan **per ticker** and multiplies by `tickers` and `scans_per_min`. Linear scaling is an upper bound (a batched request covers up to 100 symbols).
- **Attribution by time, not `scan_id`.** A bot-container `provider.call` counts for a scan when its `ts` falls in that scan's window `[ts - duration_s, ts]` of its `scan.finished` line. `scan_id` is not relied on: md_loop copies the caller's context into each coroutine (V262-6), but calls from the refresher and admin containers and shadow calls on other threads carry no scan's `scan_id`, and the time window treats every container the same.
- **Worst minute.** `--scans-per-min` defaults to 1.0: the fetch phases of one scan finish inside a minute, so a whole scan's calls are the worst minute even though scans run every 5 min. The report also gives the measured account-wide peak in any 60 s window (every container).
- **Budget rule.** `recommend_budget = min(ceiling, max(current, ceil10(2 × worst)))`, where worst is the larger of the scaled scan minute and the measured peak. Twice the worst minute, because tiers 4 and 5 keep 25 % and 50 % of the bucket and the scan and the stop monitor must fit in what is left. It never goes below today's default (a smaller bucket cannot lower usage, it only adds denials). Alpaca's ceiling is 180 (90 % of the 200/min plan). yfinance publishes no limit, so its ceiling is today's per-IP cap of 60: the table shows its use and the default stays 60.
- **Goal 2** (≤ 50 % of 200/min) is `within_goal` on the Alpaca row. V262-25 reruns this after the switch and records it.

- [ ] **Step 1: Write the failing tests** — create `tests/reports/test_alpaca_headroom.py`

```python
"""v262 V262-23: provider headroom from the v261 event files."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from swingbot import config

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("alpaca_headroom", ROOT / "scripts/reports/alpaca_headroom.py")
hr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hr)


def _call(ts, provider="alpaca", kind="bars", container="bot"):
    return {"ts": ts, "event": "provider.call", "container": container, "provider": provider,
            "kind": kind, "symbols": 50, "latency_ms": 200.0, "outcome": "ok", "http_status": 200}


def _scan(ts, duration_s=60.0, tickers=100):
    return {"ts": ts, "event": "scan.finished", "container": "bot", "duration_s": duration_s,
            "tickers": tickers, "phases_s": {}, "alerts": 0, "errors": 0}


def _field(key):
    return next(f for f in config.FIELDS if f.key == key)


def test_headroom_scales_per_ticker_rates_to_the_target_list():
    out = hr.headroom({"bars": 0.02, "quotes": 0.01}, 1.0, 150, 200)
    assert out["by_kind"] == {"bars": 3.0, "quotes": 1.5}
    assert out["per_min"] == 4.5 and out["use_pct"] == 2.2 and out["within_goal"] is True
    assert (out["tickers"], out["scans_per_min"], out["limit"]) == (150, 1.0, 200)


def test_headroom_flags_use_above_half_the_limit():
    out = hr.headroom({"bars": 1.0}, 1.0, 150, 200)
    assert out["use_pct"] == 75.0 and out["within_goal"] is False


def test_rates_count_bot_calls_inside_scan_windows_only():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100),
            _call("2026-12-08T15:00:10+00:00"), _call("2026-12-08T15:00:50+00:00", kind="quotes"),
            _call("2026-12-08T15:00:20+00:00", container="refresher"),
            _call("2026-12-08T15:03:00+00:00"),
            _call("2026-12-08T15:00:30+00:00", provider="yfinance")]
    assert hr.per_ticker_rates(rows, "alpaca") == {"bars": 0.01, "quotes": 0.01}
    assert hr.per_ticker_rates(rows, "yfinance") == {"bars": 0.01}


def test_rates_average_over_every_scan_and_its_list_size():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100), _scan("2026-12-08T15:06:00+00:00", 60.0, 50),
            _call("2026-12-08T15:00:30+00:00"), _call("2026-12-08T15:05:30+00:00"),
            _call("2026-12-08T15:05:40+00:00")]
    assert hr.per_ticker_rates(rows, "alpaca") == {"bars": 0.02}


def test_no_scans_means_no_rates():
    assert hr.per_ticker_rates([_call("2026-12-08T15:00:30+00:00")], "alpaca") == {}


def test_peak_is_the_busiest_sixty_seconds_across_containers():
    rows = [_call(f"2026-12-08T15:00:{s:02d}+00:00") for s in (0, 10, 20)]
    rows += [_call("2026-12-08T15:00:59+00:00", container="admin"), _call("2026-12-08T15:01:05+00:00")]
    assert hr.peak_per_minute(rows, "alpaca") == 4


@pytest.mark.parametrize("worst,current,ceiling,expected", [
    (10.0, 150, 180, 150), (80.0, 150, 180, 160), (120.0, 150, 180, 180), (5.0, 60, 60, 60), (40.0, 60, 60, 60)])
def test_budget_is_twice_the_worst_minute_between_today_and_the_ceiling(worst, current, ceiling, expected):
    assert hr.recommend_budget(worst, current=current, ceiling=ceiling) == expected


def test_load_events_reads_the_last_days_and_skips_bad_lines(tmp_path):
    for day, lines in (("2026-12-07", [_call("2026-12-07T15:00:00+00:00")]),
                       ("2026-12-08", [_scan("2026-12-08T15:01:00+00:00"), {"event": "error"}])):
        path = tmp_path / f"events-{day}.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in lines) + "\nnot json\n", encoding="utf-8")
    rows = hr.load_events(tmp_path, days=1)
    assert [r["event"] for r in rows] == ["scan.finished"]


def test_report_and_render_name_both_providers_and_the_defaults():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100), _call("2026-12-08T15:00:30+00:00")]
    rep = hr.report(rows, tickers=150, scans_per_min=1.0)
    assert rep["scans"] == 1 and rep["alpaca"]["budget"] >= 150 and rep["yfinance"]["budget"] == 60
    text = hr.render(rep)
    assert "| alpaca | bars |" in text and "ALPACA_BUDGET_PER_MINUTE=" in text and "YF_BUDGET_PER_MINUTE=60" in text


def test_main_prints_json(tmp_path, capsys):
    (tmp_path / "events-2026-12-08.jsonl").write_text(
        json.dumps(_scan("2026-12-08T15:01:00+00:00")) + "\n", encoding="utf-8")
    assert hr.main(["--events", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["scans"] == 1


def test_main_refuses_an_empty_event_dir(tmp_path):
    assert hr.main(["--events", str(tmp_path)]) == 2


def test_config_defaults_follow_the_headroom_rule():
    alpaca, yf = _field("ALPACA_BUDGET_PER_MINUTE"), _field("YF_BUDGET_PER_MINUTE")
    assert 150 <= int(alpaca.default) <= hr.ALPACA_CEILING and int(alpaca.default) % 10 == 0
    assert int(yf.default) == hr.YF_CEILING
    assert "v262 headroom" in alpaca.help and "v262 headroom" in yf.help
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/reports/test_alpaca_headroom.py`
Expected: FAIL — `FileNotFoundError` for `scripts/reports/alpaca_headroom.py` (collection error).

- [ ] **Step 3: Write the script** — create `scripts/reports/alpaca_headroom.py`

```python
"""v262 V262-23: Alpaca and yfinance headroom from the v261 event files.

    python scripts/reports/alpaca_headroom.py [--events DIR] [--days 5] [--tickers 150]
                                              [--scans-per-min 1.0] [--json]

Per provider and kind: calls per scan per watchlist ticker (bot-container
provider.call lines inside a scan's window, from its scan.finished line),
scaled linearly to --tickers (an upper bound) and --scans-per-min (default 1:
a scan's fetches finish inside a minute, so one scan is the worst minute).
Also the measured account-wide peak in any 60 s window, and the budget
defaults the spec's rule gives. Exit 2 when the files hold no scan.
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot import config  # noqa: E402

GOAL_PCT = 50.0          # spec Goal 2: peak Alpaca use <= 50 % of the plan
ALPACA_LIMIT = 200       # free plan, requests per minute
ALPACA_CEILING = 180     # 90 % of the plan: the shared bucket never claims the whole window
YF_CEILING = 60          # no published yfinance limit: today's per-IP cap, never raised here
_KEYS = {"alpaca": "ALPACA_BUDGET_PER_MINUTE", "yfinance": "YF_BUDGET_PER_MINUTE"}


def headroom(calls_per_scan: dict, scans_per_min: float, tickers: int, limit: int) -> dict:
    """calls_per_scan: kind -> calls per scan per watchlist ticker."""
    by_kind = {k: round(v * tickers * scans_per_min, 1) for k, v in sorted(calls_per_scan.items())}
    per_min = round(sum(by_kind.values()), 1)
    use_pct = round(100.0 * per_min / limit, 1)
    return {"tickers": tickers, "scans_per_min": scans_per_min, "limit": limit, "by_kind": by_kind,
            "per_min": per_min, "use_pct": use_pct, "within_goal": use_pct <= GOAL_PCT}


def recommend_budget(per_min: float, *, current: int, ceiling: int) -> int:
    """Twice the worst minute, rounded up to 10, never below today, never above the ceiling."""
    return min(ceiling, max(current, int(math.ceil(2 * per_min / 10.0)) * 10))


def _ts(row: dict) -> float | None:
    try:
        return datetime.fromisoformat(row["ts"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def _parse(line: str) -> dict | None:
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return row if isinstance(row, dict) and row.get("event") in ("provider.call", "scan.finished") else None


def load_events(events_dir, days: int) -> list[dict]:
    rows: list[dict] = []
    for path in sorted(Path(events_dir).glob("events-*.jsonl"))[-days:]:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            row = _parse(line)
            if row is not None:
                rows.append(row)
    return rows


def _ticker_count(value) -> int:
    return len(value) if isinstance(value, (list, tuple)) else int(value or 0)


def scan_windows(rows: list[dict]) -> list[tuple[float, float, int]]:
    """(start, end, tickers) per scan.finished line, sorted by start."""
    out = []
    for row in rows:
        end, n = _ts(row), _ticker_count(row.get("tickers"))
        if row.get("event") == "scan.finished" and end is not None and n > 0:
            out.append((end - float(row.get("duration_s") or 0.0), end, n))
    return sorted(out)


def _in_a_window(t: float, starts: list, windows: list) -> bool:
    i = bisect.bisect_right(starts, t) - 1
    return i >= 0 and t <= windows[i][1]


def per_ticker_rates(rows: list[dict], provider: str) -> dict:
    windows = scan_windows(rows)
    total = sum(n for _, _, n in windows)
    if not total:
        return {}
    starts, counts = [w[0] for w in windows], Counter()
    for row in rows:
        if row.get("event") != "provider.call" or row.get("provider") != provider or row.get("container") != "bot":
            continue
        t = _ts(row)
        if t is not None and _in_a_window(t, starts, windows):
            counts[row.get("kind") or "?"] += 1
    return {k: round(n / total, 4) for k, n in sorted(counts.items())}


def peak_per_minute(rows: list[dict], provider: str) -> int:
    times = sorted(t for t in (_ts(r) for r in rows
                               if r.get("event") == "provider.call" and r.get("provider") == provider)
                   if t is not None)
    best, lo = 0, 0
    for hi, t in enumerate(times):
        while t - times[lo] >= 60.0:
            lo += 1
        best = max(best, hi - lo + 1)
    return best


def _default(key: str) -> int:
    return int(float(next(f for f in config.FIELDS if f.key == key).default))


def report(rows: list[dict], *, tickers: int, scans_per_min: float) -> dict:
    rep: dict = {"scans": len(scan_windows(rows))}
    for provider, limit, ceiling in (("alpaca", ALPACA_LIMIT, ALPACA_CEILING), ("yfinance", YF_CEILING, YF_CEILING)):
        row = headroom(per_ticker_rates(rows, provider), scans_per_min, tickers, limit)
        row["peak_per_min"] = peak_per_minute(rows, provider)
        row["budget"] = recommend_budget(max(row["per_min"], row["peak_per_min"]),
                                         current=_default(_KEYS[provider]), ceiling=ceiling)
        rep[provider] = row
    return rep


def render(rep: dict) -> str:
    alpaca = rep["alpaca"]
    lines = [f"Headroom at {alpaca['tickers']} tickers, {alpaca['scans_per_min']} scan(s)/min "
             f"(from {rep['scans']} scans)", "",
             "| Provider | Kind | Calls/min | Limit | Use |", "|---|---|---|---|---|"]
    for provider in ("alpaca", "yfinance"):
        row = rep[provider]
        lines += [f"| {provider} | {kind} | {n} | | |" for kind, n in row["by_kind"].items()]
        lines.append(f"| {provider} | total | {row['per_min']} | {row['limit']} | {row['use_pct']} % |")
    lines += ["", f"Measured peak in any 60 s: alpaca {alpaca['peak_per_min']}, "
                  f"yfinance {rep['yfinance']['peak_per_min']}. Goal 2 (<= {GOAL_PCT:.0f} %): "
                  f"{'met' if alpaca['within_goal'] else 'NOT met'}.",
              f"Defaults: ALPACA_BUDGET_PER_MINUTE={alpaca['budget']}, "
              f"YF_BUDGET_PER_MINUTE={rep['yfinance']['budget']}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--events", default=getattr(config, "EVENTS_DIR", "logs/events"))
    parser.add_argument("--days", type=int, default=5)
    parser.add_argument("--tickers", type=int, default=150)
    parser.add_argument("--scans-per-min", type=float, default=1.0)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    rows = load_events(args.events, args.days)
    rep = report(rows, tickers=args.tickers, scans_per_min=args.scans_per_min)
    if not rep["scans"]:
        print(f"no scan.finished lines in {args.events} (last {args.days} file(s))", file=sys.stderr)
        return 2
    print(json.dumps(rep, indent=2, sort_keys=True) if args.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

`test_config_defaults_follow_the_headroom_rule` still fails here (no `v262 headroom` in the help yet); the other tests pass.

- [ ] **Step 4: Measure on production (read-only) and record the table**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/alpaca_headroom.py --days 5" > "$SCRATCH/v262_headroom.md"
```

The script is in the image only after V262-23 is deployed; before that, pipe it in: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot sh -c 'cat > /tmp/alpaca_headroom.py && python /tmp/alpaca_headroom.py --days 5'" < scripts/reports/alpaca_headroom.py > "$SCRATCH/v262_headroom.md"` (writes only the container's `/tmp`). Exit 2 (no scans) means v261's events are not on production yet: stop and report.

Paste the output under the spec's `## Results`, below the `_Filled after ..._` line: a level-3 heading `Rate-limit headroom (V262-23, <date>, sync path at 92 tickers)`, a blank line, then the rendered table and the two lines below it.

- [ ] **Step 5: Set the defaults from the table** — `swingbot/config.py` and `.env.example`

Set `ALPACA_BUDGET_PER_MINUTE`'s `default` to the table's `ALPACA_BUDGET_PER_MINUTE=` value (150 if unchanged) and append to its `help`: `" v262 headroom table (spec Results): twice the worst minute at 150 tickers, never above 180."`. Append to `YF_BUDGET_PER_MINUTE`'s `help`: `" v262 headroom table: yfinance publishes no limit, so 60 stays the cap."` (its default stays `"60"`). In `.env.example`, set `ALPACA_BUDGET_PER_MINUTE=` to the same value and change the comment line above it to `# One budget per provider, shared by every process (calls/min; v262 headroom table)`.

- [ ] **Step 6: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/reports/test_alpaca_headroom.py` — Expected: PASS (16 passed).
- `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py` — Expected: PASS.
- `python scripts/dev/complexity_gate.py` — Expected: no function in `alpaca_headroom.py` at or above 15.

- [ ] **Step 7: Commit**

```bash
git add scripts/reports/alpaca_headroom.py tests/reports/test_alpaca_headroom.py swingbot/config.py .env.example docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md
git commit -m "feat(reports): v262 rate-limit headroom table and provider budget defaults (V262-23)"
```

### Task V262-24: Docs and runbook: architecture, known traps, deploy with `shadow`, Codex mirror

**Model:** haiku — documentation only, with the exact text given; no code and no judgment calls.

**Gate:** needs V262-22, V262-23, V262-19 and V262-14 merged (every code task of the plan is in, so the docs describe what ships). Check: `git grep -n "def block_for" -- swingbot/core/market/market_context.py` and `git ls-files scripts/reports/alpaca_headroom.py scripts/reports/async_shadow_report.py` both hit.

**Files:**
- Modify: `docs/claude/architecture.md` (§ Shared market-data layer (v171): one new paragraph)
- Modify: `docs/claude/known-traps.md` (new section after § Shared market-data layer: one door, two daily caches (v171))
- Modify: `AGENTS.md` (the `known-traps.md` bullet under "Read the `docs/claude/` file")
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (new section after § v245 analysis cache rollout)

**Interfaces:**
- Consumes: the names the plan ships — `md_loop`, `alpaca_async.AsyncAlpaca`, `fetch_async`, `async_shadow`, `scripts/reports/async_shadow_report.py`, `scripts/reports/alpaca_headroom.py`, `freshness.label_line`, `market_context.block_for`, `MARKETDATA_ASYNC`, `MARKETDATA_ASYNC_CONCURRENCY`, `QUOTE_STALE_SESSION_S`, `QUOTE_STALE_EXTENDED_S`, `Asker.SCAN_SHADOW`.
- Produces: the runbook V262-25 follows (§ v262 async market-data rollout in `DEPLOY_HETZNER.md`).

- [ ] **Step 1: Architecture** — `docs/claude/architecture.md`

Directly after the paragraph that starts `Every Alpaca and yfinance request in \`swingbot/\`` (end of § Shared market-data layer (v171)), add a blank line and:

```markdown
**Async scan fetches (v262).** With `MARKETDATA_ASYNC=on` the scan's network fetches (live prices, cold and delta daily bars, sector frames) run on `core/marketdata/md_loop.py`: one daemon thread per process with an asyncio loop, never the Discord loop. `md_loop.run(fn, deadline_s, label)` blocks with a hard deadline (None on timeout), `submit` does not block; a 1 s heartbeat feeds a 10 s stuck-loop watchdog that restarts the loop, and two restarts in one scan switch the rest of that scan to the sync path (`md_loop.sync_fallback()`). On the loop, `providers/alpaca_async.py` (`AsyncAlpaca`, HTTP/2 httpx, at most `MARKETDATA_ASYNC_CONCURRENCY` requests in flight) takes one shared budget token per request through `md_loop.take`, which runs `budget.take` on a 2-thread executor, never on the loop thread. The router keeps its one routing logic: the scan passes `ask=`/`ask_bars=` hooks (`core/scanning/fetch_async.py`) instead of the sync Alpaca call, and yfinance stays in a spawned process (`fetch._run_bounded`). `marketdata` never imports `scanning`. `shadow` (soak only) serves the scan from the sync path and refetches on the loop at `Asker.SCAN_SHADOW` (tier 5), compared by `core/scanning/async_shadow.py`; `scripts/reports/async_shadow_report.py` gives the switch verdict. The stop monitor and the live-price loop stay on `_run_bounded` until v263. At alert time `core/planning/freshness.py` decides staleness (60 s regular, 5 min extended, futures on their own clock) for `Requote`'s one refetch per ticker and renders the label Discord and the trades API show. `market_context.block_for(spy_df)` computes the SPY context once per scan for every `attach` caller.
```

- [ ] **Step 2: Known traps** — `docs/claude/known-traps.md`

Directly before the line `## Market-on-open and the gap-reclaim veto (v192): two knobs, both off`, add a level-2 heading `Async market-data path (v262)`, a blank line, and these bullets:

```markdown
- **The md_loop is never the Discord loop, and nothing blocking runs on it.** `budget.take` (a Postgres round trip) goes through `md_loop.take` on its executor; a timeout there counts as a denial. yfinance is not thread-safe and never runs on the loop or in the scan thread with async on: it goes through `fetch._run_bounded`.
- **`shadow` and `on` need `MARKETDATA_LAYER=on`.** Otherwise `async_mode.effective_mode()` logs an ERROR and answers `off`, because the shared budget is only enforced with the layer on.
- **Context variables cross onto the loop thread only through `md_loop.submit`/`run`.** They copy the caller's context (`contextvars.copy_context()`) into the task, so `router.current_asker()` and the v261 `scan_id` hold inside the coroutine. Anything scheduled on the loop another way (a bare `loop.create_task`, an executor thread) sees defaults: still name the asker explicitly (`gate_for(provider, asker)`, `fetch_async.ask_quotes(..., asker=)`).
- **Shadow requests bypass the cache and spend tier 5.** A denied shadow request is skipped and counted (`denied`), never retried. The comparator hashes completed bars only; the in-progress bar is checked for containment, never equality. Goal 2 is measured with shadow requests excluded.
- **Quote age is the print's time, never the cache-write time.** A quote with no timestamp has unknown age and counts as stale. Refetch and label are live-only; replay and backtest carry no `quote_at`.
- **The label is rendered once, server-side** (`freshness.label_line`); the site shows the API's `quote.label`. Never format ET/Berlin times in TypeScript.
- **`attach(ctx=...)` must stay bit for bit.** `tests/scanning/test_enrichment_golden.py` hashes the enrichment of frames recorded from production's `market_data/daily_alpaca/` (never `data/backtest_cache/`); re-record only with `scripts/dev/record_scan_fixture.py`, and never to make a changed output pass.
- **Tests that reach the async path use `inline_md_loop`** (`tests/scanning/conftest.py`): a real md_loop thread would leak across tests.
- **Rollback.** During the soak and the first `on` release: `MARKETDATA_ASYNC=off` and a SIGHUP. Once V262-26b deletes the sync branches, only the previous image rolls back (`docs/deploy/DEPLOY_HETZNER.md` § Rolling back).
```

- [ ] **Step 3: Codex mirror** — `AGENTS.md`

Replace the bullet

```markdown
- `known-traps.md`: data caching (every provider call goes through `core/marketdata/shared/`), scan output, embeds, the 2% stop
  cap/clamp, the liquidity floor, production `.env` (never `sed -i`).
```

with

```markdown
- `known-traps.md`: data caching (every provider call goes through `core/marketdata/shared/`), the v262 async
  market-data path (`md_loop` is never the Discord loop, `MARKETDATA_ASYNC`, quote age is print time), scan output,
  embeds, the 2% stop cap/clamp, the liquidity floor, production `.env` (never `sed -i`).
```

- [ ] **Step 4: Runbook** — `docs/deploy/DEPLOY_HETZNER.md`

Directly before the line `## Not scheduled yet: the option-chain archive`, add a level-3 heading `v262 async market-data rollout`, a blank line, and:

````markdown
| Flag | Production value | Set |
|---|---|---|
| `MARKETDATA_ASYNC` | `off` | deploy default; `shadow` and then `on` are set by V262-25 |

The release adds the image dependency `httpx[http2]` (one image for bot, admin
and refresher). `shadow` and `on` work only with `MARKETDATA_LAYER=on`
(production has it since 2026-10-29); otherwise the bot logs an ERROR and runs `off`.

1. **Shadow.** After the release is live: `python3 scripts/ops/env_set.py MARKETDATA_ASYNC shadow`
   plus `docker compose kill -s HUP bot` (hot-reloadable; never `sed -i`, see
   `known-traps.md`). The scan still serves from the sync path; the async path
   refetches the same symbols at tier 5 and logs differences to
   `logs/async_shadow.jsonl`, with per-scan counts in `async_diffs`
   (`data/scan_telemetry.jsonl`). A forced cold sample runs once per session at 15:00 ET.
2. **Soak verdict** after 5 full weekday sessions (read-only):
   `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/async_shadow_report.py --since <first full session>"`.
   Exit 0 `SWITCH`, 1 `EXTEND` (clean but under 200 fetched frame pairs or 200
   same-`quote_at` price pairs, or under 5 full sessions: keep soaking), 2 `FAIL`
   (any diff: fix, redeploy, restart the count with `--since`).
3. **On.** On `SWITCH`, through `mirror-prod`: `python3 scripts/ops/env_set.py MARKETDATA_ASYNC on`
   plus `docker compose kill -s HUP bot`, then record the timestamp in the table above.
4. **Measure** goals 1-2 at 92 tickers: `phases_s` p50 of crawl + live_prices +
   enrichment from `data/scan_telemetry.jsonl`, and
   `docker compose exec -T bot python scripts/reports/alpaca_headroom.py --days 5`
   (Goal 2: Alpaca peak at most 50 % of 200/min, `budget.failed_open` = 0 in the
   event files). Then the partner grows the watchlist toward 150 in steps
   (spec § Rollout 3 lists what each step records and when it aborts).

Rollback during the soak and the first `on` weeks:
`python3 scripts/ops/env_set.py MARKETDATA_ASYNC off` plus `docker compose kill -s HUP bot`
(same scan on the sync path). After the release that deletes the sync branches
(V262-26 and V262-26b, at least 10 clean weekday sessions on `on`), only the previous image
rolls back ([Rolling back](#rolling-back)).
````

- [ ] **Step 5: Verify**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/hooks/test_codex_mirror.py` — Expected: PASS.
- `git grep -n "Async market-data path (v262)" -- docs/claude/known-traps.md` — Expected: one hit.
- `git grep -n "v262 async market-data rollout" -- docs/deploy/DEPLOY_HETZNER.md` — Expected: one hit.

- [ ] **Step 6: Commit**

```bash
git add docs/claude/architecture.md docs/claude/known-traps.md AGENTS.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "docs(v262): async market-data path in architecture and known traps, shadow runbook, Codex mirror (V262-24)"
```

