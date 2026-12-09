"""v260 B3: the held-price watch reads and marks the shared store off the
event loop, and a pool-wait timeout reads as a busy store (tick skipped)."""
import asyncio
import contextlib
import datetime as dt
import threading
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from swingbot.commands.scanning import notices, ops_watch

NOW = dt.datetime(2026, 12, 3, 15, 0, tzinfo=dt.timezone.utc)


def _on_loop() -> bool:
    return threading.current_thread() is threading.main_thread()


@pytest.fixture
def held(monkeypatch):
    seen: dict[str, list[bool]] = {}

    def rec(name, value):
        def fn(*args, **kwargs):
            seen.setdefault(name, []).append(_on_loop())
            return value
        return fn

    async def post(embed):
        return True
    monkeypatch.setattr(ops_watch.admin_refresh, "refresher_on", lambda: True)
    monkeypatch.setattr(ops_watch, "in_pre_open_window", lambda now: False)
    monkeypatch.setattr(ops_watch.session, "session_state", lambda now: ops_watch._REGULAR)
    monkeypatch.setattr(ops_watch, "_held_tickers", rec("tickers", ["AAPL"]))
    monkeypatch.setattr(ops_watch, "_read_held_view", rec("view", SimpleNamespace()))
    monkeypatch.setattr(ops_watch, "_judge",
                        lambda *a: {"alert": [SimpleNamespace(symbol="AAPL")], "recover": []})
    monkeypatch.setattr(ops_watch, "_mark_held", rec("mark", None))
    monkeypatch.setattr(ops_watch, "held_price_lines", lambda items: ["AAPL"])
    monkeypatch.setattr(notices, "held_price_embed", lambda lines, recovery: object())
    monkeypatch.setattr(ops_watch, "_post", post)
    return seen


def test_held_price_tick_reads_and_marks_off_the_loop(held):
    assert asyncio.run(ops_watch.held_price_tick(NOW)) == {"alert": ["AAPL"], "recover": []}
    assert held == {"tickers": [False], "view": [False], "mark": [False]}


def test_a_busy_store_skips_the_tick_and_marks_nothing(held, monkeypatch):
    monkeypatch.setattr(ops_watch, "_read_held_view", lambda *a: None)
    assert asyncio.run(ops_watch.held_price_tick(NOW)) == {"alert": [], "recover": []}
    assert "mark" not in held


def test_a_pool_wait_timeout_reads_as_a_busy_store(monkeypatch):
    from swingbot.admin import market_values

    @contextlib.contextmanager
    def pool_exhausted():
        raise sa.exc.TimeoutError("QueuePool limit of size 2 overflow 3 reached")
        yield  # pragma: no cover

    monkeypatch.setattr(market_values, "read_quotes", lambda symbols, enqueue, now: {})
    monkeypatch.setattr(market_values, "last_close_fields", lambda blind: {})
    monkeypatch.setattr(ops_watch, "side_connection", pool_exhausted)
    assert ops_watch._read_held_view(["AAPL"], NOW) is None
