"""Realized P&L reads the trades table."""
import pytest

from swingbot.core.db.codec import normalise
from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import read_memo
from swingbot.core.planning.account import _sum_realized_pnl
from swingbot.core.tracking.performance import settle_legs

LEGS = [{"fraction": 0.5, "exit_price": 103.33, "r": 0.67, "reason": "tp1"},
        {"fraction": 0.5, "exit_price": 98.01, "r": -0.4, "reason": "manual"}]


def _closed(trade_id, pnl):
    return dict(trade_id=trade_id, ticker="AAPL", strategy="RSI", horizon="2w",
                direction="bullish", status="win",
                opened_at="2026-01-02T15:00:00+00:00",
                closed_at="2026-01-09T15:00:00+00:00",
                realized_pnl_amount=pnl)


def test_realized_pnl_sums_rows_at_the_db_stage():
    TradeRepository().upsert(_closed("T1", 100.0))
    TradeRepository().upsert(_closed("T2", -40.0))
    assert _sum_realized_pnl() == pytest.approx(60.0)


def test_an_open_trade_is_not_counted():
    TradeRepository().upsert(_closed("T1", 100.0))
    TradeRepository().upsert(dict(
        trade_id="T2", ticker="AAPL", strategy="RSI", horizon="2w",
        direction="bullish", status="open", opened_at="2026-01-02T15:00:00+00:00"))
    assert _sum_realized_pnl() == pytest.approx(100.0)


def test_a_missing_realized_amount_is_rederived_from_legs():
    TradeRepository().upsert(dict(
        trade_id="T1", ticker="AAPL", strategy="RSI", horizon="2w",
        direction="bullish", status="win",
        opened_at="2026-01-02T15:00:00+00:00",
        closed_at="2026-01-09T15:00:00+00:00",
        entry=100.0, stop_loss=95.0, shares=10.0,
        legs=[{"fraction": 1.0, "exit_price": 110.0, "r": 2.0}]))
    assert _sum_realized_pnl() != 0.0


# ---- v281: the narrow read ----------------------------------------------------

def _seed(trade_id, **over):
    TradeRepository().upsert({**_closed(trade_id, None), "entry": 100.0, "stop_loss": 95.0,
                              "shares": 7, **over})


def _book():
    """Amounts, rederived legs, open trades, and values the loop has to skip."""
    _seed("AMOUNT", realized_pnl_amount=100.10)
    _seed("AMOUNT-AND-LEGS", realized_pnl_amount=-40.33, legs=LEGS)
    _seed("LEGS-WIN", legs=LEGS)
    _seed("LEGS-LOSS", status="loss", direction="bearish", legs=LEGS)
    _seed("LEGS-CLOSED", status="closed", legs=LEGS)
    _seed("LEGS-NO-SHARES", shares=None, legs=LEGS)
    _seed("EMPTY-LEGS", legs=[])
    _seed("MANUAL", status="closed")
    _seed("OPEN", status="open", closed_at=None)
    _seed("OPEN-SCALED", status="open", closed_at=None, legs=LEGS[:1])
    _seed("TEXT", realized_pnl_amount="12.5")
    _seed("NOT-A-NUMBER", realized_pnl_amount="n/a")
    _seed("ODD", realized_pnl_amount=[1.0])


def _old_sum():
    """The replaced read: every row, whole, filtered in Python."""
    total = 0.0
    for trade in normalise(TradeRepository().list_all()):
        pnl = trade.get("realized_pnl_amount")
        if pnl is None and trade.get("legs") and trade.get("status") in ("win", "loss", "closed"):
            pnl = settle_legs(trade)
        try:
            total += float(pnl) if pnl is not None else 0.0
        except (TypeError, ValueError):
            pass
    return round(total, 2)


@pytest.fixture
def reads(monkeypatch):
    """Each full-table read, and the id of each single row read."""
    seen = {"all": 0, "get": []}
    real_all, real_get = TradeRepository.list_all, TradeRepository.get

    def list_all(self, **kwargs):
        seen["all"] += 1
        return real_all(self, **kwargs)

    def get(self, key_value, **kwargs):
        seen["get"].append(key_value)
        return real_get(self, key_value, **kwargs)
    monkeypatch.setattr(TradeRepository, "list_all", list_all)
    monkeypatch.setattr(TradeRepository, "get", get)
    return seen


def test_narrow_sum_equals_the_full_read_sum():
    _book()
    # 100.10 - 40.33 + 12.5, and the legs: +4.69 long, -4.69 short, +4.69 long.
    assert _sum_realized_pnl() == _old_sum() == 76.96
    with read_memo.scope():
        assert _sum_realized_pnl() == 76.96


def test_an_empty_table_sums_to_zero():
    assert _sum_realized_pnl() == 0.0 == _old_sum()


def test_only_a_settled_trade_without_an_amount_is_read_whole(reads):
    _book()
    _sum_realized_pnl()
    assert reads["all"] == 0
    assert sorted(reads["get"]) == ["LEGS-CLOSED", "LEGS-LOSS", "LEGS-NO-SHARES", "LEGS-WIN"]


def test_a_read_scope_loads_the_whole_rows_once_and_no_single_row(reads):
    _book()
    with read_memo.scope():
        assert _sum_realized_pnl() == _sum_realized_pnl()
        assert len(read_memo.peek(read_memo.TRADE_ROWS)) == 13
    assert reads == {"all": 1, "get": []}


def test_a_trade_settled_between_the_two_reads_counts_once(monkeypatch):
    """The narrow row still owes its legs; by the full read the amount is stored."""
    _seed("T1", legs=LEGS)
    real_get = TradeRepository.get

    def settle_first(self, key_value, **kwargs):
        monkeypatch.setattr(TradeRepository, "get", real_get)
        _seed("T1", legs=LEGS, realized_pnl_amount=50.0)
        return real_get(self, key_value, **kwargs)
    monkeypatch.setattr(TradeRepository, "get", settle_first)
    assert _sum_realized_pnl() == 50.0


def test_a_trade_deleted_between_the_two_reads_counts_nothing(monkeypatch):
    _seed("T1", legs=LEGS)
    _seed("T2", realized_pnl_amount=5.0)
    monkeypatch.setattr(TradeRepository, "get", lambda self, key_value, **kwargs: None)
    assert _sum_realized_pnl() == 5.0


def test_a_callers_transaction_sees_its_own_uncommitted_rows(db_conn):
    """account_reset sums before and after its deletes on one connection: the leg
    fallback must run there too, or it would not find the row."""
    TradeRepository().insert({**_closed("T1", None), "entry": 100.0, "shares": 7, "legs": LEGS}, conn=db_conn)
    TradeRepository().insert(_closed("T2", 5.0), conn=db_conn)
    with read_memo.scope():
        assert _sum_realized_pnl(conn=db_conn) == 9.69
        assert read_memo.peek(read_memo.TRADE_ROWS) is None
    assert _sum_realized_pnl() == 0.0


def test_a_failed_read_raises_and_is_never_a_zero_sum(monkeypatch):
    def down(self, **kwargs):
        raise RuntimeError("db down")
    monkeypatch.setattr(TradeRepository, "realized_rows", down)
    with pytest.raises(RuntimeError, match="db down"):
        _sum_realized_pnl()
