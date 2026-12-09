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
from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict, record_transition
from tests.admin_snapshots.golden_book import _closed, _open_trades
from tests.analytics.test_cancel_rows import AT, LONG, _cancelled, _filled
from tests.planning.test_plan_engine_model import _plan
from tests.store_seed import seed_store

OPENED = dt.datetime(2026, 9, 1, 15, 0, tzinfo=dt.timezone.utc)


def _with_id(plan, plan_id):
    plan.plan_id = plan_id
    return plan_to_dict(plan)


OPEN_1 = "o000000000000001"          # golden_book._open_trades ids: f"o{i:015d}", i from 1


def _partial():
    plan = _filled()
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1", at=AT)
    return plan


def _closed_plan():
    plan = _filled()
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at=AT)
    return plan


@pytest.fixture
def book(monkeypatch):
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: dt.date(2026, 11, 2))
    monkeypatch.setattr(config, "CURRENCY_SYMBOL", "€")
    seed_store("trades", _open_trades() + [_closed("C1", "AAPL", OPENED, True, "main")])
    seed_store("plans", [_with_id(_plan(**LONG), "pend"), _with_id(_cancelled(), "canc"),
                         _with_id(_filled(), "fill"), _with_id(_partial(), "part"),
                         _with_id(_closed_plan(), "clos")])
    seed_store("account", {"balance": 10000.0, "base_balance": 10000.0,
                           "balance_history": [{"ts": "2026-11-01T00:00:00+00:00", "balance": 10000.0}]})
    JournalStore().add({"trade_id": "C1", "strategy": "RSI", "outcome": "win",
                        "closed_at": "2026-09-03T15:00:00+00:00"})
    _sql("INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
         "VALUES ('EUR', 'USD', '2026-11-01', 1.1, '2026-10-30', now(), 'test')")
    _sql("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) "
         "VALUES ('SAP.DE', 'EUR', 'known', now())")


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


REQUOTE = ('{"near_tp_since": "2026-11-02T15:00:00+00:00", "near_tp_snapshots": '
           '[["2026-11-02T15:00:00+00:00", 101.0]], "near_close_alerted": true, '
           '"trendline_fit": {"slope": 0.1}, "taken_by": [1]}')
LEGS = '[{"fraction": 0.5, "exit_price": 110.0, "r": 2.0}]'


@pytest.mark.parametrize("statement, moved", [
    # trades: the closed book by row id and row version (V250-18b): any committed write moves it
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", {"trades"}),
    ("UPDATE trades SET doc = doc || '{\"exit_reason\": \"x\"}'::jsonb WHERE status <> 'open'", {"trades"}),
    # open trades: requotes move nothing; legs, fills, confidence, closes and deletes move it
    ("UPDATE trades SET doc = doc || '{\"near_tp\": 1}'::jsonb WHERE status = 'open'", set()),
    (f"UPDATE trades SET doc = doc || '{REQUOTE}'::jsonb WHERE status = 'open'", set()),
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status = 'open'", set()),
    ("UPDATE trades SET doc = doc || '{\"direction\": \"bearish\"}'::jsonb WHERE status = 'open'", set()),
    (f"UPDATE trades SET doc = jsonb_set(doc, '{{legs}}', '{LEGS}'::jsonb) WHERE trade_id = '{OPEN_1}'",
     {"open_trades"}),
    (f"UPDATE trades SET doc = doc || '{{\"confidence_level\": 5}}'::jsonb WHERE trade_id = '{OPEN_1}'",
     {"open_trades"}),
    (f"UPDATE trades SET entry = 101 WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    (f"UPDATE trades SET direction = 'bearish' WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    (f"UPDATE trades SET status = 'win', closed_at = now() WHERE trade_id = '{OPEN_1}'",
     {"trades", "open_trades"}),
    (f"DELETE FROM trades WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    # plans: terminal row versions, filled fields of ACTIVE/PARTIAL, a column beats a stale doc copy
    ("UPDATE plans SET doc = doc || '{\"trigger_price\": 1}'::jsonb WHERE plan_id = 'pend'", set()),
    ("UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id IN ('fill', 'part')", set()),
    ("UPDATE plans SET doc = doc || '{\"ticker\": \"STALE\"}'::jsonb WHERE plan_id = 'fill'", set()),
    ("UPDATE plans SET ticker = 'ZZZZ' WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 90}'::jsonb WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'canc'", {"plans"}),
    # fx: every column the rate and code lookups read, never the re-check stamps
    ("UPDATE fx_daily_rates SET bar_date = bar_date - 1", {"fx"}),
    ("UPDATE fx_daily_rates SET snapped_at = now() - interval '1 day'", set()),
    ("UPDATE quote_currencies SET code = 'GBp' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("UPDATE quote_currencies SET outcome = 'unknown' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("UPDATE quote_currencies SET checked_at = now() - interval '1 day', retry_after = now()", set()),
    # --- merged (v268) from test_every_input_table_moves_only_its_own_fingerprint ---
    # a deletion moves its fingerprint even when nothing else changed
    ("DELETE FROM trades WHERE trade_id = 'C1'", {"trades"}),
    ("DELETE FROM plans WHERE plan_id = 'canc'", {"plans"}),
    ("DELETE FROM plans WHERE plan_id = 'part'", {"plans"}),
    ("DELETE FROM plans WHERE plan_id = 'pend'", set()),
    # PARTIAL and CLOSED plans: filled fields and terminal row versions; updated_at moves terminal rows only
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 91}'::jsonb WHERE plan_id = 'part'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"tp1\": 125}'::jsonb WHERE plan_id = 'part'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'clos'", {"plans"}),
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('canc', 'clos')", {"plans"}),
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('fill', 'part')", set()),
    # journal: row versions, so an updated_at-only write moves it too (V250-18b)
    ("UPDATE journal_entries SET updated_at = now() - interval '1 day'", {"journal"}),
    ("UPDATE journal_entries SET doc = doc || '{\"note\": \"edited\"}'::jsonb", {"journal"}),
    ("UPDATE journal_entries SET outcome = 'loss'", {"journal"}),
    ("DELETE FROM journal_entries", {"journal"}),
    # account: the config row and every balance-history point
    ("UPDATE account SET doc = doc || '{\"base_balance\": 5}'::jsonb", {"account"}),
    ("UPDATE account SET updated_at = now() - interval '1 day'", set()),
    ("UPDATE account_balance_history SET balance = 9000", {"account"}),
    ("UPDATE account_balance_history SET updated_at = now() - interval '1 day'", set()),
    ("INSERT INTO account_balance_history (ts, balance) VALUES ('2026-11-02T00:00:00+00:00', 10100)",
     {"account"}),
    ("DELETE FROM account_balance_history", {"account"}),
    # fx: rate, pair and day of a stored rate; a quote row's code, outcome and deletion
    ("UPDATE fx_daily_rates SET rate = 1.2", {"fx"}),
    ("UPDATE fx_daily_rates SET day = day - 1", {"fx"}),
    ("UPDATE fx_daily_rates SET base = 'GBP'", {"fx"}),
    ("UPDATE fx_daily_rates SET account = 'CHF'", {"fx"}),
    ("UPDATE fx_daily_rates SET updated_at = now() - interval '1 day'", set()),
    ("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) VALUES ('7203.T', 'JPY', 'known', now())",
     {"fx"}),
    ("UPDATE quote_currencies SET code = NULL, outcome = 'unknown' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("DELETE FROM quote_currencies", {"fx"}),
])
def test_a_write_moves_only_its_own_fingerprint(book, statement, moved):
    """Merged (v268) from test_requotes_move_nothing_and_closed_inputs_move_their_fingerprint
    and test_every_input_table_moves_only_its_own_fingerprint."""
    assert _moved(lambda: _sql(statement)) == moved


def test_journal_account_config_fx_bars_and_date_each_move_only_themselves(book, monkeypatch):
    assert _moved(lambda: JournalStore().add({"trade_id": "C2", "strategy": "RSI", "outcome": "win",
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


def test_an_opened_trade_moves_only_open_trades(book):
    assert _moved(lambda: seed_store("trades", [{**_open_trades()[0], "id": "o-new"}])) == {"open_trades"}


def test_a_null_open_trade_column_never_hides_the_doc_copy(book):
    """merge_doc order: a null column leaves the doc value in the projection."""
    def doc_entry(value, extra=""):
        _sql(f"UPDATE trades SET {extra}doc = doc || '{{\"entry\": {value}}}'::jsonb "
             f"WHERE trade_id = '{OPEN_1}'")
    doc_entry(100, extra="entry = NULL, ")
    assert _moved(lambda: doc_entry(101)) == {"open_trades"}


def test_the_account_currency_moves_account_and_fx_and_a_same_code_symbol_only_account(book, monkeypatch):
    assert _moved(lambda: monkeypatch.setattr(config, "CURRENCY_SYMBOL", "EUR")) == {"account"}
    assert _moved(lambda: monkeypatch.setattr(config, "CURRENCY_SYMBOL", "$")) == {"account", "fx"}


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


def test_read_all_on_a_callers_connection_equals_a_fresh_read(book):
    with engine.get_engine().connect() as conn:
        on_conn = fp.read_all(conn=conn)
    assert on_conn == fp.read_all()
    _sql("UPDATE account_balance_history SET balance = 9000")
    with engine.get_engine().connect() as conn:
        assert fp.read_all(conn=conn)["account"] != on_conn["account"]


# V250-18b: trades, terminal plans and journal hash each row's id and Postgres row version (xmin).
# xmin moves only when a write commits, so each write below is its own committed transaction
# (_sql, seed_store and JournalStore().add each commit) and _moved reads on fresh connections.
ROW_SETS = {          # fingerprint -> (table, key column, one row inside the set)
    "trades": ("trades", "trade_id", "C1"),
    "plans": ("plans", "plan_id", "canc"),
    "journal": ("journal_entries", "trade_id", "C1"),
}
INSERTS = {
    "trades": lambda: seed_store("trades", [_closed("C2", "MSFT", OPENED, False, "main")]),
    "plans": lambda: seed_store("plans", [_with_id(_cancelled(), "canc2")]),
    "journal": lambda: JournalStore().add({"trade_id": "C2", "strategy": "RSI", "outcome": "loss",
                                           "closed_at": "2026-09-04T15:00:00+00:00"}),
}


@pytest.mark.parametrize("name", sorted(ROW_SETS))
def test_a_row_version_set_moves_on_every_committed_write_to_its_rows(book, name):
    table, key, value = ROW_SETS[name]
    where = f"WHERE {key} = '{value}'"
    assert _moved(INSERTS[name]) == {name}
    assert _moved(lambda: _sql(f"UPDATE {table} SET doc = doc || '{{\"note\": \"edited\"}}'::jsonb {where}")) == {name}
    assert _moved(lambda: _sql(f"UPDATE {table} SET doc = doc {where}")) == {name}             # identical content
    assert _moved(lambda: _sql(f"UPDATE {table} SET updated_at = now() {where}")) == {name}    # updated_at only
    assert _moved(lambda: _sql(f"DELETE FROM {table} {where}")) == {name}


def test_an_edit_reverted_inside_one_transaction_still_moves_the_closed_book(book):
    """Row versions err towards a rebuild: the committed version is new even though its content is not."""
    def edit_and_revert():
        with engine.get_engine().begin() as conn:
            conn.execute(sa.text("UPDATE trades SET doc = doc || '{\"v250_probe\": 1}'::jsonb WHERE trade_id = 'C1'"))
            conn.execute(sa.text("UPDATE trades SET doc = doc - 'v250_probe' WHERE trade_id = 'C1'"))
    assert _moved(edit_and_revert) == {"trades"}


def test_a_rolled_back_write_moves_nothing(book):
    def rolled_back():
        with engine.get_engine().connect() as conn:
            conn.execute(sa.text("UPDATE trades SET doc = doc || '{\"v250_probe\": 1}'::jsonb WHERE status <> 'open'"))
            conn.execute(sa.text("UPDATE journal_entries SET outcome = 'loss'"))
            conn.rollback()
    assert _moved(rolled_back) == set()


@pytest.mark.parametrize("statement", [
    "UPDATE trades SET doc = doc, updated_at = now() WHERE status = 'open'",
    f"UPDATE trades SET doc = doc || '{REQUOTE}'::jsonb WHERE status = 'open'",
    "UPDATE plans SET doc = doc, updated_at = now() WHERE plan_id IN ('pend', 'fill', 'part')",
    "UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id IN ('pend', 'fill', 'part')",
])
def test_rewriting_every_row_outside_the_row_version_sets_moves_nothing(book, statement):
    """Open trades, PENDING plans and the filled-plan projection are content hashes: a requote moves none."""
    assert _moved(lambda: _sql(statement)) == set()


def test_a_store_requote_of_an_open_trade_rewrites_no_closed_row(book):
    """The real writer path: one open trade's upsert leaves every closed row's version alone."""
    requoted = {**_open_trades()[0], "near_tp_since": "2026-11-02T15:00:00+00:00"}
    assert _moved(lambda: seed_store("trades", [requoted])) == set()
