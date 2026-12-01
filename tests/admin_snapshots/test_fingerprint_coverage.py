"""v250 V250-12: every prebuilt builder reads only what its ViewSpec declares (spec B6 coverage)."""
import contextlib
import re

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics.journal import JournalStore
from swingbot.core.db import engine
from swingbot.core.infra import read_memo
from swingbot.core.marketdata import daily_delta, fx, fx_convert
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin_snapshots.golden_book import (  # noqa: F401
    _clear_login_limiter, admin_app, client, golden_book)
from tests.analytics.test_cancel_rows import _cancelled, _filled
from tests.store_seed import seed_store

TABLE_INPUTS = {"trades": "trades", "plans": "plans", "journal_entries": "journal", "account": "account",
                "account_balance_history": "account", "fx_daily_rates": "fx", "quote_currencies": "fx"}
SEAMS = ((fx, "fx_rate", "fx"), (fx, "quote_currency_code", "fx"), (fx, "stored_codes", "fx"),
         (daily_delta, "read_daily", "bars"), (fx_convert, "berlin_today", "berlin_date"))
_TABLE = re.compile(r"\b(?:FROM|JOIN)\s+([a-z_]+)", re.IGNORECASE)


@contextlib.contextmanager
def recording(monkeypatch):
    seen: set[str] = set()

    def on_sql(conn, cursor, statement, *rest):
        seen.update(TABLE_INPUTS.get(t, f"table:{t}") for t in _TABLE.findall(statement))

    def wrap(real, name):
        def recorded(*args, **kwargs):
            seen.add(name)
            return real(*args, **kwargs)
        return recorded
    eng = engine.get_engine()
    sa.event.listen(eng, "before_cursor_execute", on_sql)
    try:
        with monkeypatch.context() as m:
            for module, attr, name in SEAMS:
                m.setattr(module, attr, wrap(getattr(module, attr), name))
            with read_memo.scope():
                yield seen
    finally:
        sa.event.remove(eng, "before_cursor_execute", on_sql)


@pytest.fixture
def book(golden_book, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    seed_store("plans", [plan_to_dict(_cancelled()), plan_to_dict(_filled())])
    return golden_book


KEYS = [s.key for s in pv.views()] if config.ADMIN_PREBUILT_VIEWS == "on" else []


@pytest.mark.parametrize("key", KEYS)
def test_every_prebuilt_view_declares_what_its_builder_reads(key, book, monkeypatch):
    spec = next(s for s in pv.views() if s.key == key)
    with recording(monkeypatch) as seen:
        spec.build()
    assert seen <= spec.inputs, f"{key} reads {sorted(seen - spec.inputs)} it does not declare"


def test_the_recorder_catches_an_undeclared_read(book, monkeypatch):
    with recording(monkeypatch) as seen:
        JournalStore().entries()
    assert "journal" in seen


def test_build_view_records_the_closed_tickers_the_admin_reports(book):
    from swingbot.admin.api_v1 import analytics
    spec = next(s for s in pv.views() if s.key == "analytics.performance:main")
    res = pv.build_view(spec)
    assert res.inputs["tickers"] == analytics._closed_tickers()
    assert res.inputs["ledger"] == "main" and res.inputs["trade_ids"]
