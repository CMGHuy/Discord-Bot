"""v262 V262-20: enrichment golden on recorded daily frames.

The frames under tests/fixtures/v262_recorded_scan/ were written by
scripts/dev/record_scan_fixture.py: AAPL, MSFT, NVDA and JPM copied from
production's market_data/daily_alpaca/, SPY, XOM, XLK and XLF fetched from
yfinance (manifest.json says which is which), never data/backtest_cache/. The
script also wrote golden_hashes.json with the market_context.attach of the day.
V262-21/22 change how the SPY context is computed; these hashes must not
move."""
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
    assert set(manifest["sources"]) == set(manifest["tickers"])
    assert all("backtest_cache" not in label for label in manifest["sources"].values())
    assert sorted(manifest["sources"]) == sorted(manifest["tickers"])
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


def _yf_reply(ticker, **_):
    """A single-ticker yfinance reply: (field, ticker) columns in yfinance's order."""
    columns = pd.MultiIndex.from_product([["Close", "High", "Low", "Open", "Volume"], [ticker]])
    return pd.DataFrame([[4.0, 5.0, 3.0, 3.5, 100]], columns=columns,
                        index=pd.DatetimeIndex(["2026-01-02"], name="Date"))


def test_fetch_yfinance_writes_the_shape_of_the_copied_frames(tmp_path):
    _script().fetch_yfinance(tmp_path, ["SPY"], "2026-01-01", "2026-01-02", download=_yf_reply)
    assert (tmp_path / "SPY.csv").read_bytes() == (
        b"Date,Open,High,Low,Close,Volume\n2026-01-02,3.5,5.0,3.0,4.0,100.0\n")


def test_fetch_yfinance_refuses_an_empty_reply(tmp_path):
    with pytest.raises(SystemExit):
        _script().fetch_yfinance(tmp_path, ["SPY"], "2026-01-01", "2026-01-02",
                                 download=lambda ticker, **_: pd.DataFrame())


def test_staged_span_covers_the_copied_frames(tmp_path):
    (tmp_path / "AAA.csv").write_bytes(b"Date,Close\n2026-01-02,1\n2026-01-05,2\n")
    (tmp_path / "BBB.csv").write_bytes(b"Date,Close\n2026-01-01,1\n2026-01-03,2\n")
    assert _script().staged_span(tmp_path, ["AAA", "BBB"]) == ("2026-01-01", "2026-01-05")


def test_copy_frames_accepts_the_vm_daily_suffix(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "AAA_daily.csv").write_bytes(b"Date,Close\n2026-01-01,1\n2026-01-02,2\n")
    digests = _script().copy_frames(src, out, ["AAA"], rows=1)
    assert (out / "AAA.csv").read_bytes() == b"Date,Close\n2026-01-02,2\n"
    assert list(digests) == ["AAA"]


def test_copy_frames_prefers_the_plain_name_over_the_suffix(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "AAA.csv").write_bytes(b"Date,Close\n2026-01-01,1\n")
    (src / "AAA_daily.csv").write_bytes(b"Date,Close\n2026-01-01,9\n")
    _script().copy_frames(src, out, ["AAA"], rows=5)
    assert (out / "AAA.csv").read_bytes() == b"Date,Close\n2026-01-01,1\n"


def test_yfinance_download_passes_auto_adjust_true(monkeypatch):
    import sys
    import types
    seen = {}

    def fake_download(ticker, **kwargs):
        seen.update(kwargs)
        return pd.DataFrame()

    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(download=fake_download))
    _script()._yf_download("SPY", start="2026-01-01", end="2026-01-02")
    assert seen["auto_adjust"] is True


def test_the_scan_helper_reproduces_the_golden_hashes():
    """V262-22: the scan's own enrichment helper (block once per scan) on the
    recorded frames gives the hashes recorded from the per-frame attach."""
    from swingbot.core.scanning import scan_run
    frames = load_frames()
    spy = frames[config.MARKET_REGIME_TICKER]
    assert scan_run._attach_market_context(frames, spy) == len(frames)
    assert hash_frames(frames) == golden()
