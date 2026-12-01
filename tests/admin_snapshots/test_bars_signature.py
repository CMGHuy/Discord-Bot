"""v250 V250-13: the daily-bars signature covers exactly the files cancel-precision reads (spec B6)."""
import datetime as dt
import os

import pytest

from swingbot.core.analytics import fingerprints as fp
from swingbot.core.db import engine
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.marketdata import daily_delta
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.analytics.test_cancel_rows import LONG, _cancelled, _filled
from tests.planning.test_plan_engine_model import _plan
from tests.store_seed import seed_store

T0 = dt.datetime(2026, 11, 2, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def files(tmp_path, monkeypatch):
    basis = {"AAPL": "yf", "MSFT": "yf"}
    monkeypatch.setattr(daily_delta, "basis_for", lambda t: basis.get(t, "yf"))
    monkeypatch.setattr(daily_delta, "cache_file", lambda t, b: str(tmp_path / f"{t}_{b}.csv"))
    monkeypatch.setattr(daily_delta, "meta_path", lambda t, b: str(tmp_path / f"{t}_{b}.meta.json"))
    for name in ("AAPL_yf.csv", "AAPL_yf.meta.json"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    return tmp_path, basis


def _bump(path, ns=1_000_000_000):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + ns))


def test_signature_is_stable_and_moves_with_each_file_and_the_basis(files):
    tmp, basis = files
    sig = fp.bars_signature(["AAPL"])
    assert sig == fp.bars_signature(["AAPL", "AAPL"]) and len(sig) == fp.FP_LEN
    _bump(tmp / "AAPL_yf.csv")
    after_csv = fp.bars_signature(["AAPL"])
    assert after_csv != sig
    _bump(tmp / "AAPL_yf.meta.json")
    after_meta = fp.bars_signature(["AAPL"])
    assert after_meta != after_csv
    st = os.stat(tmp / "AAPL_yf.csv")
    (tmp / "AAPL_yf.csv").write_text("xy", encoding="utf-8")          # size only: mtime_ns restored
    os.utime(tmp / "AAPL_yf.csv", ns=(st.st_atime_ns, st.st_mtime_ns))
    assert fp.bars_signature(["AAPL"]) != after_meta
    before_flip = fp.bars_signature(["AAPL"])
    basis["AAPL"] = "alpaca"                                           # an ALPACA_ENABLED flip
    assert fp.bars_signature(["AAPL"]) != before_flip


def test_missing_files_and_spot_metals_have_a_stable_identity(files):
    assert fp.bars_signature(["MSFT"]) == fp.bars_signature(["MSFT"])
    assert fp.bars_signature(["AAPL", "XAUUSD"]) == fp.bars_signature(["AAPL"])
    assert fp.bars_signature([]) == fp.bars_signature([])


def test_bars_tickers_are_the_plans_cancel_precision_can_replay():
    def plan(plan_id, ticker, build):
        p = build()
        p.plan_id, p.ticker = plan_id, ticker
        return plan_to_dict(p)
    seed_store("plans", [plan("pend", "PEND", lambda: _plan(**LONG)), plan("canc1", "CANC", _cancelled),
                         plan("fill", "FILL", _filled), plan("canc2", "CANC", _cancelled)])
    assert fp.bars_tickers() == ["CANC", "FILL"]
    with engine.get_engine().connect() as conn:
        assert fp.bars_tickers(conn=conn) == ["CANC", "FILL"]


def test_the_row_is_written_once_per_change_and_read_back_by_read_all(files, monkeypatch):
    tmp, _ = files
    monkeypatch.setattr(fp, "bars_tickers", lambda **_kw: ["AAPL"])
    assert fp.write_bars_signature(now=T0) is True
    assert fp.write_bars_signature(now=T0 + dt.timedelta(seconds=5)) is False
    row = admin_snapshot_repo().read(fp.BARS_ROW_KEY)
    assert row["inputs"]["signature"] == fp.bars_signature(["AAPL"]) == fp.read_all()["bars"]
    _bump(tmp / "AAPL_yf.csv")
    assert fp.write_bars_signature(now=T0 + dt.timedelta(seconds=10)) is True
    assert fp.read_all()["bars"] == fp.bars_signature(["AAPL"])


def test_the_default_now_and_repo_write_a_row(files, monkeypatch):
    monkeypatch.setattr(fp, "bars_tickers", lambda **_kw: ["AAPL"])
    assert fp.write_bars_signature() is True
    row = admin_snapshot_repo().read(fp.BARS_ROW_KEY)
    assert row is not None and row["inputs"]["signature"] == fp.bars_signature(["AAPL"])
    assert row["inputs"]["tickers"] == 1
