"""v250 V250-21: `trades.lifecycle_marks` equals each `build_rows` row's status, closed_at and
today flag, in order, on every row shape the join produces (spec § B7.16)."""
from __future__ import annotations

import importlib

import pytest

from tests.admin.test_api_v1_trades import _OLD_ISO, _plan, _today_iso, _trade
from tests.store_seed import seed_store

KEYS = ("status", "closed_at", "today")


def _pid(n: int) -> str:
    return f"{n:08d}-1111-4111-8111-111111111111"


def _tid(n: int) -> str:
    return f"t{n:015d}"


def _leg(closed_at: str | None = None, exit_price: float = 110.0) -> dict:
    leg = {"fraction": 0.5, "exit_price": exit_price, "r": 1.5, "reason": "tp1"}
    if closed_at:
        leg["closed_at"] = closed_at
    return leg


def _book() -> tuple[list[dict], list[dict]]:
    """Every shape the join produces: unfilled and filled plans, today's and older terminals,
    a cancel with no history, scale-outs with and without leg stamps, a closed plan whose trade
    is gone, legacy trades of each status, an orphan, and two trades naming one plan."""
    today, old = _today_iso(), _OLD_ISO
    plans: list[dict] = []
    trades: list[dict] = []

    def plan(n, status, *, history=(), legs=(), trade_status=None, trade_closed=None):
        p = _plan(_pid(n), status=status)
        p["status_history"] = [{"status": s, "at": at} for s, at in history]
        p["legs_realized"] = list(legs)
        plans.append(p)
        if trade_status:
            t = _trade(_tid(n), plan_id=p["plan_id"], status=trade_status)
            t["closed_at"] = trade_closed
            trades.append(t)

    plan(1, "PENDING")
    plan(2, "ACTIVE", trade_status="open")
    plan(3, "CLOSED", history=[("CLOSED", today)], trade_status="win", trade_closed=today)
    plan(4, "CLOSED", history=[("CLOSED", old)], trade_status="loss", trade_closed=old)
    plan(5, "CANCELLED", history=[("CANCELLED", today)])
    plan(6, "CANCELLED", history=[("CANCELLED", old)])
    plan(7, "CANCELLED")
    plan(8, "PARTIAL", history=[("PARTIAL", today)], legs=[_leg(today)], trade_status="open")
    plan(9, "CLOSED", history=[("PARTIAL", old), ("CLOSED", today)], legs=[_leg(), _leg(None, 104.0)],
         trade_status="win", trade_closed=today)
    plan(10, "CLOSED", history=[("CLOSED", today)])
    plan(11, "PARTIAL", legs=[_leg()])
    legacy = [_trade(_tid(20), status="win"), _trade(_tid(21), status="open"),
              _trade(_tid(22), status="loss"), _trade(_tid(23), status="closed")]
    legacy[0]["closed_at"] = today
    orphan = _trade(_tid(24), plan_id=_pid(99), status="win")
    orphan["closed_at"] = today
    second = _trade(_tid(25), plan_id=_pid(4), status="win")
    second["closed_at"] = today
    return plans, trades + legacy + [orphan, second]


@pytest.fixture
def crafted(admin_app):
    plans, trades = _book()
    seed_store("plans", plans)
    seed_store("trades", trades)


def _rows_and_marks() -> tuple[list[dict], list[dict]]:
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    from swingbot.core.tracking.performance import TradeLog
    book = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    rows = [{k: r[k] for k in KEYS} for r in trades_api.build_rows(book)]
    return rows, trades_api.lifecycle_marks(book)


def test_marks_equal_the_rows_on_every_row_shape(crafted):
    rows, marks = _rows_and_marks()
    assert marks == rows
    assert len(rows) == 19     # 7 plain plans, 2+2+1+2 scale-out/gone-trade rows, 4 legacy, 1 orphan
    assert {m["status"] for m in marks} == {"PENDING", "ACTIVE", "PARTIAL", "CLOSED", "CANCELLED"}
    terminal = [m for m in marks if m["status"] in ("CLOSED", "CANCELLED")]
    assert any(m["today"] for m in terminal) and any(not m["today"] for m in terminal)


def test_marks_equal_the_rows_on_the_golden_book(golden_seed, frozen_clock):
    rows, marks = _rows_and_marks()
    assert rows and marks == rows


def test_an_empty_book_has_no_marks(admin_app):
    seed_store("plans", [])
    seed_store("trades", [])
    assert _rows_and_marks() == ([], [])


def test_marks_never_build_rows_read_the_journal_or_score_plans(crafted, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("lifecycle_marks built a row")
    rows, marks = _rows_and_marks()
    for name in ("_row_from_plan", "_row_from_leg", "_row_from_trade", "_noted_ids",
                 "_attach_follow_scores"):
        monkeypatch.setattr(f"swingbot.admin.api_v1.trades.{name}", boom)
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    from swingbot.core.tracking.performance import TradeLog
    assert trades_api.lifecycle_marks(TradeLog().get_trades(status=None, limit=None,
                                                            sort_by="opened_at")) == marks
