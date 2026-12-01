"""v250 V250-10: Dashboard ledger blocks."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from swingbot.core.analytics import dashboard_ledger as dl
from swingbot.core.analytics import metrics as m
from swingbot.core.analytics import page_bodies
from swingbot.core.marketdata import fx_convert
from swingbot.core.tracking.performance import expand_realized_legs

NOW = datetime(2026, 11, 4, 12, 0, tzinfo=timezone.utc)
TODAY, YESTERDAY = "2026-11-04T10:00:00+00:00", "2026-11-03T10:00:00+00:00"
LATE = "2026-11-04T23:30:00+00:00"                 # 5 November in Berlin
ALL = lambda _stamp: True  # noqa: E731


def _t(tid, day, *, status="win", closed_at=TODAY, exit_price=101.0, amount=10.0,
       ticker="AAPL", ledger="main", legs=()):
    return {"id": tid, "ticker": ticker, "direction": "bullish", "entry": 100.0,
            "stop_loss": 90.0, "exit_price": exit_price, "shares": 10, "status": status,
            "opened_at": f"2026-10-{day:02d}T10:00:00+00:00", "closed_at": closed_at,
            "realized_pnl_amount": amount, "ledger": ledger, "legs": list(legs), "plan_id": None}


def _book():
    runner = _t("B", 2, status="open", closed_at=None, exit_price=None, amount=None,
                legs=[{"fraction": 0.5, "exit_price": 110.0, "r": 1.0, "closed_at": TODAY}])
    return [_t("A", 1), runner, _t("C", 3, status="loss", exit_price=97.0, amount=-30.0),
            _t("D", 4, exit_price=102.0, amount=20.0, ticker="ASML.AS"),
            _t("E", 5, closed_at=YESTERDAY, exit_price=103.0), _t("W", 6, ledger="weak")]


@pytest.fixture(autouse=True)
def fake_fx(monkeypatch):
    def convert(rows):          # ASML.AS has no rate
        return [{**r, "fx_missing": r["ticker"] == "ASML.AS",
                 "realized_pnl_amount": None if r["ticker"] == "ASML.AS" else r["realized_pnl_amount"]}
                for r in rows]
    monkeypatch.setattr(page_bodies, "to_account_currency", convert)
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: NOW.date())


def _ids(legs):
    return [(leg["id"], leg["i"]) for leg in legs]


def test_blocks_hold_only_trades_that_are_no_longer_open():
    block = dl.ledger_blocks("all", all_raw=_book(), now=NOW)
    assert block["mode"] == "all"
    assert _ids(block["main"]) == [("A", 0), ("C", 0), ("D", 0), ("E", 0)]
    assert _ids(block["weak"]) == [("W", 0)]
    assert _ids(block["today_main"]) == [("A", 0), ("C", 0), ("D", 0)]


def test_today_and_active_keep_the_berlin_day_and_range_is_never_stored():
    book = _book() + [_t("L", 7, closed_at=LATE)]
    for mode in ("today", "active"):
        block = dl.ledger_blocks(mode, all_raw=book)              # now -> berlin_today()
        assert _ids(block["main"]) == [("A", 0), ("C", 0), ("D", 0)]
        assert "today_main" not in block
    with pytest.raises(ValueError):
        dl.ledger_blocks("range", all_raw=[])


@pytest.mark.parametrize("stamp", [
    None, "", 0,                                                      # empty
    "not a date", "2026-13-40", "2026-11-04T10:00:00+99:00",          # malformed
    "9999-12-31T23:59:59+00:00", "0001-01-01T00:00:00+14:00",         # leaves the calendar
    20261104, float("nan"), b"2026-11-04", NOW, ["2026-11-04"]])      # not a string
def test_an_unreadable_stamp_is_never_on_the_day(stamp):
    assert dl.is_on(stamp, NOW.date()) is False


def test_legs_reduce_to_exactly_todays_realized_and_chips():
    rows = [t for t in _book() if t["ledger"] == "main"]
    parts = [part for t in rows for part in expand_realized_legs(t)]
    legs = dl.leg_records(rows, ALL)
    assert dl.realized_from_legs(legs) == dl.realized_closed(parts)
    assert dl.realized_closed(parts)["fx_missing_count"] == 1
    rs = m.r_multiples(parts)
    assert dl.chips_from_legs(legs) == {
        "win_rate": m.win_rate(parts),
        "win_rate_n": sum(1 for t in parts if t.get("status") in ("win", "loss")),
        "expectancy_r": m.expectancy_r(parts), "expectancy_n": len(rs),
        "payoff_ratio": m.payoff_ratio_from_rs(rs)}


def test_a_stored_block_merges_with_live_legs_into_todays_order():
    book = _book()
    main = [t for t in book if t["ledger"] == "main"]
    stored = json.loads(json.dumps(dl.ledger_blocks("all", all_raw=book, now=NOW)["main"],
                                   allow_nan=False))
    live = dl.leg_records([t for t in main if t["status"] == "open"], ALL)
    merged = dl.merge_legs(stored, live, {t["id"]: n for n, t in enumerate(book)})
    assert merged == dl.leg_records(main, ALL)
    assert _ids(merged) == [("A", 0), ("B", 0), ("C", 0), ("D", 0), ("E", 0)]


def test_the_module_imports_no_admin_and_reads_no_clock():
    source = Path("swingbot/core/analytics/dashboard_ledger.py").read_text(encoding="utf-8")
    for banned in ("swingbot.admin", "swingbot.refresher", ".now(", "utcnow"):
        assert banned not in source
