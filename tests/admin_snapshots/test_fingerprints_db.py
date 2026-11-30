"""v250 V250-11: each fingerprint moves with exactly the inputs it covers (spec B1/B6, B7.1, B7.8)."""
import datetime as dt

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics.journal import JournalStore
from swingbot.core.analytics.scope import BookScope
from swingbot.core.db import engine
from swingbot.core.marketdata import fx_convert
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin_snapshots.golden_book import _closed, _open_trades
from tests.analytics.test_cancel_rows import LONG, _cancelled, _filled
from tests.planning.test_plan_engine_model import _plan
from tests.store_seed import seed_store

OPENED = dt.datetime(2026, 9, 1, 15, 0, tzinfo=dt.timezone.utc)


def _with_id(plan, plan_id):
    plan.plan_id = plan_id
    return plan_to_dict(plan)


@pytest.fixture
def book(monkeypatch):
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: dt.date(2026, 11, 2))
    seed_store("trades", _open_trades() + [_closed("C1", "AAPL", OPENED, True, "main")])
    seed_store("plans", [_with_id(_plan(**LONG), "pend"), _with_id(_cancelled(), "canc"),
                         _with_id(_filled(), "fill")])


def _sql(statement, **params):
    with engine.get_engine().begin() as conn:
        conn.execute(sa.text(statement), params)


def _moved(mutate) -> set[str]:
    before = fp.read_all()
    mutate()
    after = fp.read_all()
    return {name for name in fp.FINGERPRINTS if before[name] != after[name]}


def test_read_all_is_one_statement_and_names_every_fingerprint(book):
    seen = []

    def listener(conn, cursor, statement, *rest):
        seen.append(statement)
    sa.event.listen(engine.get_engine(), "before_cursor_execute", listener)
    try:
        live = fp.read_all()
    finally:
        sa.event.remove(engine.get_engine(), "before_cursor_execute", listener)
    assert len(seen) == 1
    assert tuple(live) == fp.FINGERPRINTS
    assert live["bars"] == "none" and live["berlin_date"] == "2026-11-02"


@pytest.mark.parametrize("statement, moved", [
    ("UPDATE trades SET doc = doc || '{\"near_tp\": 1}'::jsonb WHERE status = 'open'", set()),
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", set()),
    ("UPDATE trades SET doc = doc || '{\"exit_reason\": \"x\"}'::jsonb WHERE status <> 'open'", {"trades"}),
    ("UPDATE plans SET doc = doc || '{\"trigger_price\": 1}'::jsonb WHERE plan_id = 'pend'", set()),
    ("UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id = 'fill'", set()),
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 90}'::jsonb WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'canc'", {"plans"}),
    ("UPDATE quote_currencies SET checked_at = now()", set()),
])
def test_requotes_move_nothing_and_closed_inputs_move_their_fingerprint(book, statement, moved):
    assert _moved(lambda: _sql(statement)) == moved


def test_journal_account_config_fx_bars_and_date_each_move_only_themselves(book, monkeypatch):
    assert _moved(lambda: JournalStore().add({"trade_id": "C1", "strategy": "RSI", "outcome": "win",
                                              "closed_at": "2026-09-03T15:00:00+00:00"})) == {"journal"}
    assert _moved(lambda: monkeypatch.setattr(config, "ACCOUNT_BALANCE", 12345.0)) == {"account"}
    assert _moved(lambda: _sql(
        "INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
        "VALUES ('EUR', 'USD', '2026-11-02', 1.1, '2026-10-30', now(), 'test')")) == {"fx"}
    assert _moved(lambda: _sql(
        "INSERT INTO admin_snapshots (key, computed_at, inputs, doc) "
        "VALUES (:k, now(), '{\"signature\": \"abc\"}'::jsonb, '{}'::jsonb)", k=fp.BARS_ROW_KEY)) == {"bars"}
    assert fp.read_all()["bars"] == "abc"
    assert _moved(lambda: monkeypatch.setattr(fx_convert, "berlin_today",
                                              lambda: dt.date(2026, 11, 3))) == {"berlin_date"}


def test_combine_reads_only_the_declared_inputs_and_the_scope(book):
    live = fp.read_all()
    key = fp.combine({"trades"}, live)
    assert len(key) == fp.FP_LEN and key == fp.combine(["trades"], {**live, "journal": "other"})
    assert key != fp.combine({"trades"}, {**live, "trades": "other"})
    assert key != fp.combine({"trades"}, live, "scope")
    with pytest.raises(ValueError):
        fp.combine({"quotes"}, live)


def test_combine_changes_with_the_code_token(book, monkeypatch):
    live = fp.read_all()
    before = fp.combine({"trades"}, live)
    monkeypatch.setattr(fp, "code_token", lambda: "another-build")
    assert fp.combine({"trades"}, live) != before


def test_scope_token_carries_the_berlin_date_only_for_a_dated_window():
    assert fp.scope_token(None, berlin_date="2026-11-02") == ""
    assert fp.scope_token(BookScope(), berlin_date="a") == fp.scope_token(BookScope(), berlin_date="b")
    dated = BookScope(start="2026-10-04", end="2026-11-02", ledger="weak")
    assert fp.scope_token(dated, berlin_date="2026-11-02") != fp.scope_token(dated, berlin_date="2026-11-03")
    assert fp.scope_token(dated, berlin_date="d") != fp.scope_token(BookScope(ledger="weak"), berlin_date="d")


def test_equity_samples_fp_moves_on_an_update_of_its_sources_only(book):
    def insert(source, at):
        _sql("INSERT INTO equity_samples (at, realized_balance, unrealized_pnl, equity, open_n, skipped_n, "
             "source, kind) VALUES (:at, 1000, 0, 1000, 0, 0, :s, 'sample')", at=at, s=source)
    insert("live", "2026-11-02T15:00:00+00:00")
    before = fp.equity_samples_fp(("live",))
    insert("backfill", "2026-10-01T15:00:00+00:00")
    assert fp.equity_samples_fp(("live",)) == before
    _sql("UPDATE equity_samples SET open_notional = 5 WHERE source = 'live'")     # same count
    assert fp.equity_samples_fp(("live",)) != before


def test_code_token_follows_a_body_module_edit(tmp_path, monkeypatch):
    (tmp_path / "swingbot/core/analytics").mkdir(parents=True)
    body = tmp_path / "swingbot/core/analytics/view_bodies.py"
    body.write_text("A = 1\n", encoding="utf-8")
    monkeypatch.setattr(config, "_PROJECT_ROOT", str(tmp_path))
    fp.code_token.cache_clear()
    first = fp.code_token()
    body.write_text("A = 2\n", encoding="utf-8")
    fp.code_token.cache_clear()
    assert fp.code_token() != first
    fp.code_token.cache_clear()
