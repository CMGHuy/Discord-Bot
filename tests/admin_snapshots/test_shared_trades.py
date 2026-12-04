"""v250 V250-22: prebuilt builds share one load of the trades table while no committed write
moved it (spec § B7.16). The refresher's alone; keyed on every trades row's id and row version,
read after the build's `before` fingerprints and before any load."""
from __future__ import annotations

import contextlib
import subprocess
import sys
from pathlib import Path

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db import engine
from swingbot.core.db.codec import normalise
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.repositories.trades import trades_repo
from swingbot.core.infra import read_memo
from swingbot.core.tracking import performance
from tests.admin_snapshots.golden_book import (  # noqa: F401
    _clear_login_limiter, admin_app, client, golden_book)


@pytest.fixture
def book(golden_book, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    pv.share_trades_across_builds(False)
    pv.forget_shared_trades()
    yield golden_book
    pv.share_trades_across_builds(False)
    pv.forget_shared_trades()


@pytest.fixture
def shared(book):
    pv.share_trades_across_builds()
    return book


@pytest.fixture
def trade_loads(monkeypatch):
    """One entry per list_all of the trades table."""
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        if self.table.name == "trades":
            calls.append("trades")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(Repository, "list_all", counting)
    return calls


def _spec(key: str):
    return next(s for s in pv.views() if s.key == key)


def _build(key: str):
    with contextlib.suppress(pv.StaleBuild):
        return pv.build_view(_spec(key))


def _doc(res) -> dict:
    return {k: v for k, v in res.doc.items() if k != "generated_at"}


def _a_trade_id() -> str:
    with engine.get_engine().connect() as conn:
        return conn.execute(sa.text("SELECT trade_id FROM trades ORDER BY id LIMIT 1")).scalar_one()


def test_the_module_default_leaves_sharing_off():
    """A fresh interpreter: in this process the fixtures have already reset the switch."""
    probe = ("import swingbot.core.analytics.prebuilt_views as pv; "
             "raise SystemExit(0 if pv.sharing_trades() is False else 1)")
    root = Path(__file__).resolve().parents[2]
    assert subprocess.run([sys.executable, "-c", probe], cwd=root, timeout=120).returncode == 0


def test_sharing_is_off_until_the_refresher_turns_it_on(book, trade_loads):
    assert pv.sharing_trades() is False
    _build("analytics.heat_grid")
    first = len(trade_loads)
    _build("analytics.heat_grid")
    assert first >= 1 and len(trade_loads) == 2 * first
    assert pv.shared_trades() == {}


def test_a_build_reuses_the_trades_the_last_build_loaded(shared, trade_loads):
    _build("analytics.performance:main")             # TradeLog and the account balance
    loaded = len(trade_loads)
    assert loaded >= 1
    for key in ("analytics.equity_curve:main", "analytics.heat_grid", "analytics.performance:weak"):
        _build(key)
    assert len(trade_loads) == loaded
    assert set(pv.shared_trades()) <= set(pv.SHARED_KEYS) and read_memo.TRADES in pv.shared_trades()


def test_any_committed_trades_write_reloads(shared, trade_loads):
    tid = _a_trade_id()
    _build("analytics.heat_grid")
    loaded = len(trade_loads)
    trades_repo().patch(tid, {"near_close_alerted": True})    # a requote-only field
    _build("analytics.heat_grid")
    assert len(trade_loads) > loaded


def test_a_write_between_the_token_and_the_load_is_never_reused(shared, trade_loads, monkeypatch):
    tid, real = _a_trade_id(), performance._load_trade_records
    wrote: list[bool] = []

    def write_then_load():
        if not wrote:
            wrote.append(True)
            trades_repo().patch(tid, {"near_close_alerted": True})
        return real()
    monkeypatch.setattr(performance, "_load_trade_records", write_then_load)
    _build("analytics.heat_grid")                     # filed under the token read before the write
    loaded = len(trade_loads)
    _build("analytics.heat_grid")                     # the live token moved: reload
    assert wrote and len(trade_loads) > loaded


def test_every_view_built_from_shared_trades_equals_a_fresh_build(book, trade_loads):
    specs = [s for s in pv.views() if "trades" in s.inputs]
    fresh = {s.key: pv.build_view(s) for s in specs}
    pv.share_trades_across_builds()
    for spec in specs:
        pv.build_view(spec)                           # fills the shared copy
    loaded = len(trade_loads)
    for spec in specs:
        res = pv.build_view(spec)                     # seeded
        assert _doc(res) == _doc(fresh[spec.key]), spec.key
        assert res.inputs["fingerprint"] == fresh[spec.key].inputs["fingerprint"], spec.key
    assert len(trade_loads) == loaded


def test_no_build_writes_into_the_shared_trades(shared):
    for spec in pv.views():
        if "trades" in spec.inputs:
            pv.build_view(spec)
    filed = pv.shared_trades()
    by_id = sorted(performance._load_trade_records(), key=lambda t: t["id"])
    assert sorted(filed[read_memo.TRADES], key=lambda t: t["id"]) == by_id
    if read_memo.TRADE_ROWS in filed:
        assert sorted(filed[read_memo.TRADE_ROWS], key=lambda t: t["trade_id"]) == sorted(
            normalise(trades_repo().list_all()), key=lambda t: t["trade_id"])


def test_a_load_the_table_moved_under_is_never_filed(shared, monkeypatch):
    """A row inserted after the token read and deleted again would bring the token back."""
    tid, real = _a_trade_id(), performance._load_trade_records

    def write_then_load():
        trades_repo().patch(tid, {"near_close_alerted": True})
        return real()
    monkeypatch.setattr(performance, "_load_trade_records", write_then_load)
    _build("analytics.heat_grid")
    assert pv.shared_trades() == {}


def test_a_moved_token_drops_the_old_copy_before_the_reload(shared, monkeypatch):
    """Never two parsed copies of the table held at once."""
    _build("analytics.heat_grid")
    assert pv.shared_trades()
    trades_repo().patch(_a_trade_id(), {"near_close_alerted": True})
    real, held_at_load = performance._load_trade_records, []

    def spy():
        held_at_load.append(pv.shared_trades())
        return real()
    monkeypatch.setattr(performance, "_load_trade_records", spy)
    _build("analytics.heat_grid")
    assert held_at_load and held_at_load[0] == {}


def test_an_unreadable_token_shares_nothing(shared, trade_loads, monkeypatch):
    def down(**_kw):
        raise RuntimeError("db down")
    monkeypatch.setattr(fp, "trades_table_token", down)
    _build("analytics.heat_grid")
    first = len(trade_loads)
    _build("analytics.heat_grid")
    assert len(trade_loads) == 2 * first and pv.shared_trades() == {}


def test_the_token_moves_with_every_committed_trades_write(book):
    tid = _a_trade_id()
    t0 = fp.trades_table_token()
    assert fp.trades_table_token() == t0              # stable without a write
    trades_repo().patch(tid, {"near_close_alerted": True})
    t1 = fp.trades_table_token()
    assert t1 != t0
    trades_repo().delete(tid)
    t2 = fp.trades_table_token()
    assert t2 != t1 and int(t2.split(":")[0]) == int(t1.split(":")[0]) - 1


def test_the_refresher_turns_sharing_on_before_its_worker_starts(monkeypatch):
    from swingbot.refresher import __main__ as entry
    events: list[str] = []

    class Worker:
        def start(self):
            events.append("start")

        def stop(self, timeout=5.0):
            events.append("stop")
    monkeypatch.setattr(entry.snapshot_job, "worker", Worker)
    monkeypatch.setattr(entry.loop, "run_forever", lambda stop: events.append("run"))
    monkeypatch.setattr(entry.prebuilt_views, "share_trades_across_builds",
                        lambda on=True: events.append(f"share={on}"))
    assert entry.main() == 0
    assert events == ["share=True", "start", "run", "stop"]
