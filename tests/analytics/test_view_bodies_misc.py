"""v250 V250-9: variance-band, exit-quality and cancel-precision bodies in core."""
from __future__ import annotations

import pytest

from swingbot.core.analytics import view_bodies
from swingbot.core.analytics.scope import BookScope
from tests.analytics.test_view_bodies_dimension import _trade


@pytest.fixture
def no_trade_log(monkeypatch):
    from swingbot.core.tracking.performance import TradeLog
    monkeypatch.setattr(TradeLog, "get_trades", lambda *a, **k: pytest.fail("all_raw was given"))
    return monkeypatch


def test_variance_band_gets_the_closed_book_only(no_trade_log):
    seen = {}
    no_trade_log.setattr("swingbot.core.analytics.variance_band.variance_band",
                         lambda closed: seen.setdefault("ids", [t["id"] for t in closed]) and {"ok": 1})
    book = [_trade(1), {**_trade(2), "status": "open", "closed_at": None},
            {**_trade(3), "ledger": "weak", "status": "closed"}]
    assert view_bodies.variance_band_body(all_raw=book) == {"ok": 1}
    assert seen["ids"] == ["t0001", "t0003"]                  # every ledger, no open trade


def test_variance_band_reads_the_book_when_not_given(monkeypatch):
    from swingbot.core.tracking.performance import TradeLog
    calls = []
    monkeypatch.setattr(TradeLog, "get_trades",
                        lambda self, **k: calls.append(k) or [_trade(1)])
    monkeypatch.setattr("swingbot.core.analytics.variance_band.variance_band", lambda closed: closed)
    assert [t["id"] for t in view_bodies.variance_band_body()] == ["t0001"]
    assert calls == [{"status": None, "limit": None, "ledger": None}]


def _entries(*trade_ids):
    return [{"trade_id": tid, "mfe_r": 1.5, "mae_r": -0.4, "r_realized": 1.0} for tid in trade_ids]


def _coverage(entries):
    from swingbot.core.analytics import exit_quality as eq
    return eq.coverage(entries)


def test_exit_quality_joins_journal_entries_to_the_scoped_trades(no_trade_log):
    from swingbot.core.analytics.journal import JournalStore
    no_trade_log.setattr(JournalStore, "entries",
                         lambda self, cohort=None: _entries("t0001", "t0002", "other"))
    book = [_trade(1), _trade(2, status="loss", exit_price=95.0),
            {**_trade(3), "ledger": "weak"}, {**_trade(4), "status": "open", "closed_at": None}]
    body = view_bodies.exit_quality_body(all_raw=book)
    assert body["n"] == 2 and body["scope"]["ledger"] == "main"      # default scope: main ledger
    assert len(body["hold_points"]) <= 2
    assert body["coverage"] == _coverage(_entries("t0001", "t0002"))      # "other" dropped
    assert set(body) >= {"exit_reasons", "unmapped_reasons", "hold_by_outcome", "hold_points",
                         "efficiency", "mae", "scatter", "coverage", "excursion", "min_cell_n"}


def test_exit_quality_follows_the_scope_it_is_given(no_trade_log):
    from swingbot.core.analytics.journal import JournalStore
    no_trade_log.setattr(JournalStore, "entries", lambda self, cohort=None: [])
    book = [_trade(1), {**_trade(3), "ledger": "weak"}]
    assert view_bodies.exit_quality_body(BookScope(ledger="both"), all_raw=book)["n"] == 2
    assert view_bodies.exit_quality_body(BookScope(ledger="weak"), all_raw=book)["n"] == 1


def test_cancel_precision_forwards_what_it_is_given(monkeypatch):
    from swingbot.core.planning.plan_store import PlanStore
    monkeypatch.setattr(PlanStore, "records", lambda self: pytest.fail("plans were given"))
    seen = {}

    def payload(plans, loader, *, generated_at):
        seen.update(plans=plans, loader=loader, generated_at=generated_at)
        return {"generated_at": generated_at}

    monkeypatch.setattr("swingbot.core.analytics.cancel_precision.precision_payload", payload)
    loader = lambda ticker: None  # noqa: E731
    body = view_bodies.cancel_precision_body(generated_at="G", plans=[{"plan_id": "p"}], loader=loader)
    assert body == {"generated_at": "G"}
    assert seen == {"plans": [{"plan_id": "p"}], "loader": loader, "generated_at": "G"}


def test_cancel_precision_defaults_to_the_plan_store_and_the_core_loader(monkeypatch):
    from swingbot.core.planning.plan_store import PlanStore
    calls = []
    monkeypatch.setattr(PlanStore, "records", lambda self: calls.append(1) or [{"plan_id": "p"}])
    seen = {}
    monkeypatch.setattr("swingbot.core.analytics.cancel_precision.precision_payload",
                        lambda plans, loader, *, generated_at: seen.update(loader=loader) or {})
    view_bodies.cancel_precision_body(generated_at="G")
    assert calls == [1] and seen["loader"] is view_bodies.bar_loader


def test_bar_loader_skips_spot_metals_and_reads_daily_bars(monkeypatch):
    from swingbot.core.marketdata import daily_delta
    sentinel = object()
    monkeypatch.setattr(daily_delta, "read_daily",
                        lambda ticker: pytest.fail("spot metal read") if ticker == "XAUUSD" else sentinel)
    assert view_bodies.bar_loader("XAUUSD") is None
    assert view_bodies.bar_loader("AAPL") is sentinel
