"""v281: the narrow trade queries return exactly the rows a full read would keep."""
import pytest

from swingbot.core.db.repositories.trades import TradeRepository

LEG = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0}
ABSENT = object()


@pytest.fixture
def repo():
    return TradeRepository()


def _trade(trade_id, **over):
    trade = {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon": "2w",
             "direction": "bullish", "status": "win", "opened_at": "2026-01-02T15:00:00+00:00",
             "confidence_level": 3, "realized_pnl_amount": 10.0}
    trade.update(over)
    return {key: value for key, value in trade.items() if value is not ABSENT}


def _ids(rows):
    return [row["trade_id"] for row in rows]


def test_rows_for_ticker_is_exact_covers_every_status_and_is_newest_first(repo, db_conn):
    repo.insert(_trade("OLD", status="open"), conn=db_conn)
    repo.insert(_trade("B", status="closed", opened_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_trade("A", status="loss", opened_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_trade("OTHER", ticker="MSFT"), conn=db_conn)
    assert _ids(repo.rows_for_ticker("AAPL", conn=db_conn)) == ["A", "B", "OLD"]
    assert repo.rows_for_ticker("AAPL", conn=db_conn)[0] == repo.get("A", conn=db_conn)
    assert repo.rows_for_ticker("aapl", conn=db_conn) == []


def test_open_rows_are_oldest_first_and_a_tie_falls_to_trade_id(repo, db_conn):
    repo.insert(_trade("LATE", status="open", opened_at="2026-01-04T15:00:00+00:00"), conn=db_conn)
    repo.insert(_trade("B", status="open"), conn=db_conn)
    repo.insert(_trade("A", status="open"), conn=db_conn)
    repo.insert(_trade("DONE"), conn=db_conn)
    assert _ids(repo.open_rows(conn=db_conn)) == ["A", "B", "LATE"]
    assert _ids(repo.open_rows("AAPL", conn=db_conn)) == ["A", "B", "LATE"]


def test_settled_rows_filters_on_status_and_on_the_document_level(repo, db_conn):
    for status in ("open", "win", "loss", "closed"):
        repo.insert(_trade(f"L3-{status}", status=status), conn=db_conn)
    repo.insert(_trade("L4", confidence_level=4), conn=db_conn)
    repo.insert(_trade("FLOAT", confidence_level=3.0), conn=db_conn)     # Python: 3.0 == 3
    repo.insert(_trade("TEXT", confidence_level="3"), conn=db_conn)      # Python: "3" != 3
    repo.insert(_trade("NULL", confidence_level=None), conn=db_conn)
    repo.insert(_trade("NONE", confidence_level=ABSENT), conn=db_conn)
    assert sorted(_ids(repo.settled_rows(3, conn=db_conn))) == ["FLOAT", "L3-closed", "L3-loss", "L3-win"]
    assert _ids(repo.settled_rows(4, conn=db_conn)) == ["L4"]
    assert repo.settled_rows(1, conn=db_conn) == []


def test_realized_rows_carries_every_trade_with_four_fields(repo, db_conn):
    repo.insert(_trade("AMOUNT", realized_pnl_amount=-12.34), conn=db_conn)
    repo.insert(_trade("OPEN", status="open", realized_pnl_amount=ABSENT, legs=[LEG]), conn=db_conn)
    repo.insert(_trade("TEXT", realized_pnl_amount="7.5"), conn=db_conn)
    rows = {row["trade_id"]: row for row in repo.realized_rows(conn=db_conn)}
    assert rows == {
        "AMOUNT": {"trade_id": "AMOUNT", "status": "win", "realized_pnl_amount": -12.34, "has_legs": False},
        "OPEN": {"trade_id": "OPEN", "status": "open", "realized_pnl_amount": None, "has_legs": True},
        "TEXT": {"trade_id": "TEXT", "status": "win", "realized_pnl_amount": "7.5", "has_legs": False},
    }


@pytest.mark.parametrize("legs, flagged", [
    (ABSENT, False), (None, False), ([], False), ([LEG], True), ("", True), ({}, True),
], ids=["absent", "null", "empty", "leg", "text", "object"])
def test_has_legs_drops_only_the_forms_a_trade_is_stored_with(repo, db_conn, legs, flagged):
    """An odd form is flagged: the caller then judges the full row."""
    repo.insert(_trade("T1", realized_pnl_amount=None, legs=legs), conn=db_conn)
    [row] = repo.realized_rows(conn=db_conn)
    assert row["has_legs"] is flagged and row["realized_pnl_amount"] is None


def test_the_narrow_queries_answer_an_empty_table_with_an_empty_list(repo, db_conn):
    assert repo.rows_for_ticker("AAPL", conn=db_conn) == []
    assert repo.settled_rows(3, conn=db_conn) == repo.realized_rows(conn=db_conn) == []
