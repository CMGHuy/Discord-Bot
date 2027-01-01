"""Reply-parity cases for swingbot/commands/trades.py (v153 SP10, SP11).

`trade_log` is replaced by an in-memory _FakeLog; chart rendering returns a
tiny PNG on disk (discord.File opens it); the currency lookup is fixed; the
embed clock is frozen because apply_chrome stamps utcnow().
"""
import datetime as dt
import os
import tempfile

import discord

from swingbot.commands import trades as trades_mod
from swingbot.core.tracking import account_reset
from swingbot.core.tracking.plan_links import DeleteResult, EndedPlan
from tests.commands.reply_harness import ParityCase

_NOW = dt.datetime(2026, 10, 9, 14, 30, tzinfo=dt.timezone.utc)

OPEN_TRADE = {
    "id": "T0001", "ticker": "AAPL", "strategy": "S/R Confluence",
    "target_sources": ["Fibonacci 61.8%"], "stop_sources": [], "horizon_key": "4w",
    "direction": "bullish", "confidence_level": 4, "entry": 180.0, "stop_loss": 172.0,
    "take_profit": 196.0, "target2": 204.0, "risk_reward_ratio": 2.0, "status": "open",
    "opened_at": "2026-10-09T08:45:00+00:00", "shares": 5, "plan_id": "p-aapl-0001",
}
WIN_TRADE = {
    "id": "T0002", "ticker": "MSFT", "strategy": "S/R Confluence",
    "target_sources": [], "stop_sources": [], "horizon_key": "2w",
    "direction": "bearish", "confidence_level": 3, "entry": 430.0, "stop_loss": 440.0,
    "take_profit": 410.0, "status": "win", "opened_at": "2026-10-06T09:00:00+00:00",
    "closed_at": "2026-10-09T13:10:00+00:00", "exit_price": 412.0,
    "realized_pnl_amount": 90.0, "shares": 5, "close_reason": "TP1 hit",
}
LOSS_TRADE = {
    **WIN_TRADE, "id": "T0003", "ticker": "NVDA", "status": "loss", "direction": "bullish",
    "entry": 120.0, "stop_loss": 114.0, "take_profit": 132.0, "exit_price": 114.0,
    "realized_pnl_amount": -30.0, "close_reason": "stop hit",
}
ALL_TRADES = [OPEN_TRADE, WIN_TRADE, LOSS_TRADE]


class _FakeLog:
    """The slice of TradeLog that trades.py calls."""

    def __init__(self, trades):
        self.trades = list(trades)

    def get_trades(self, status="all", limit=None, sort_by=None, ledger=None):
        rows = [t for t in self.trades if status == "all" or t["status"] == status]
        return rows[:limit] if limit else rows

    def clear_open(self):
        return DeleteResult(sum(1 for t in self.trades if t["status"] == "open"))

    def get_trade_by_id(self, trade_id):
        return next((t for t in self.trades if t["id"] == trade_id), None)

    def delete_trade(self, trade_id):
        return DeleteResult(int(self.get_trade_by_id(trade_id) is not None))

    def get_stats(self, level=None, ledger=None):
        rows = [t for t in self.trades if level is None or t["confidence_level"] == level]
        wins = sum(1 for t in rows if t["status"] == "win")
        losses = sum(1 for t in rows if t["status"] == "loss")
        closed = wins + losses
        return {"total": len(rows), "open": sum(1 for t in rows if t["status"] == "open"),
                "closed": closed, "wins": wins, "losses": losses,
                "win_rate": wins / closed * 100 if closed else None}

    def open_count(self):
        return self.get_stats()["open"]

    def get_stats_by_confidence(self):
        return {lvl: self.get_stats(lvl) for lvl in range(1, 6)}

    def weak_summary(self):
        return {"wins": 1, "losses": 2, "n": 3, "total_pnl": -12.5}


_ENDED = (EndedPlan("p-aapl-0001", "AAPL", "PARTIAL", "CLOSED"),
          EndedPlan("p-msft-0002", "MSFT", "PENDING", "CANCELLED"))


class _EndingLog(_FakeLog):
    """A log whose deletes end linked plans (v189 A7): the reply names them."""

    def clear_open(self):
        return DeleteResult(2, _ENDED)

    def delete_trade(self, trade_id):
        return DeleteResult(1, _ENDED[:1])


def _freeze_clock(monkeypatch):
    monkeypatch.setattr(discord.utils, "utcnow", lambda: _NOW)


def _png(name: str) -> str:
    path = os.path.join(tempfile.mkdtemp(prefix="v153-trades-"), name)
    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n")
    return path


def _chart_for_open(trade):
    return _png(f"{trade['id']}_chart.png") if trade["status"] == "open" else None


def _stub(trades=ALL_TRADES, chart=_chart_for_open):
    def stub(monkeypatch):
        monkeypatch.setattr(trades_mod, "trade_log", _FakeLog(trades))
        monkeypatch.setattr(trades_mod.scan_engine, "regenerate_chart_for_trade", chart)
        monkeypatch.setattr(trades_mod, "get_currency_symbol", lambda ticker, default: "$")
        _freeze_clock(monkeypatch)
    return stub


_RESET = account_reset.ResetResult(
    removed_trades=2, removed_plans=1,
    archive_path="/app/data/archives/account-reset-20261009T143000Z.json",
    throttle_multiplier=1.0, throttle_paused=False, kill_on=False,
    base_balance=10_000.0, reset_at="2026-10-09T14:30:00+00:00")


def _reset_stub(outcome=_RESET):
    """The trades stub plus a canned account reset (a ResetResult, or an
    exception to raise)."""
    base = _stub()

    def stub(monkeypatch):
        base(monkeypatch)

        def fake(*, force=False, now=None):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(trades_mod.account_reset, "reset_closed_history", fake)
    return stub


def _ending_stub(monkeypatch):
    _stub()(monkeypatch)
    monkeypatch.setattr(trades_mod, "trade_log", _EndingLog(ALL_TRADES))


CASES = [
    ParityCase("trades_all", trades_mod.handle_trades, stub=_stub()),
    ParityCase("trades_open_two_per_page", trades_mod.handle_trades, args=("open", 2), stub=_stub()),
    ParityCase("trades_empty", trades_mod.handle_trades, args=("win",), stub=_stub([OPEN_TRADE])),
    ParityCase("trades_bad_status", trades_mod.handle_trades, args=("pending",),
               stub=_stub(), expect="error"),
    ParityCase("trades_clear", trades_mod.handle_trades_clear, stub=_stub()),
    ParityCase("trades_clear_history", trades_mod.handle_trades_clear_history, stub=_reset_stub()),
    ParityCase("trades_clear_history_force", trades_mod.handle_trades_clear_history,
               kwargs={"force": True}, stub=_reset_stub()),
    ParityCase("trades_clear_history_refused", trades_mod.handle_trades_clear_history,
               stub=_reset_stub(account_reset.ResetRefused(account_reset.REFUSED_TEXT)),
               expect="error"),
    ParityCase("trades_clear_history_archive_failed", trades_mod.handle_trades_clear_history,
               stub=_reset_stub(account_reset.ArchiveFailed(
                   "Reset aborted: the archive account-reset-x.json could not be written "
                   "(disk full). Nothing was deleted.")),
               expect="error"),
    ParityCase("trade_show_with_chart", trades_mod.handle_trade_show, args=("T0001",), stub=_stub()),
    ParityCase("trade_show_closed_no_chart", trades_mod.handle_trade_show, args=("T0002",), stub=_stub()),
    ParityCase("trade_show_missing", trades_mod.handle_trade_show, args=("NOPE",),
               stub=_stub(), expect="error"),
    ParityCase("trade_delete", trades_mod.handle_trade_delete, args=("T0003",), stub=_stub()),
    ParityCase("trade_delete_missing", trades_mod.handle_trade_delete, args=("NOPE",),
               stub=_stub(), expect="error"),
    ParityCase("trades_clear_ends_plans", trades_mod.handle_trades_clear, stub=_ending_stub),
    ParityCase("trade_delete_ends_plan", trades_mod.handle_trade_delete, args=("T0001",),
               stub=_ending_stub),
    ParityCase("tradecharts_all", trades_mod.handle_tradecharts, args=("all", 3),
               stub=_stub(), expect="multi_send"),
    ParityCase("tradecharts_empty", trades_mod.handle_tradecharts, args=("loss",),
               stub=_stub([OPEN_TRADE])),
    ParityCase("tradecharts_bad_status", trades_mod.handle_tradecharts, args=("pending",),
               stub=_stub(), expect="error"),
]

# ── SP11: performance, pnl, summary ─────────────────────────────────────

import types  # noqa: E402

MANUAL_TRADE = {**WIN_TRADE, "id": "T0004", "ticker": "AMD", "status": "closed",
                "exit_price": None, "realized_pnl_amount": None, "close_reason": "manual"}
_METRICS = {
    "n_trades": 12, "sharpe": 0.41, "sortino": 0.66, "max_drawdown_pct": 6.2, "calmar": 1.1,
    "profit_factor": 1.35, "avg_win_pct": 3.1, "avg_loss_pct": -2.2,
    "best_trade_pct": 8.4, "worst_trade_pct": -4.0,
}


class _FixedDatetime(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return dt.datetime(2026, 10, 9, 18, 0, tzinfo=dt.timezone.utc).astimezone(tz)


def _with_metrics(monkeypatch):
    monkeypatch.setattr(trades_mod, "compute_risk_metrics", lambda closed: dict(_METRICS))


def _pnl_row(trade, price=None):
    if price is None:
        return {"trade": trade, "pnl": None}
    pct = (price - trade["entry"]) / trade["entry"] * 100
    return {"trade": trade, "pnl": types.SimpleNamespace(
        current_price=price, pct_change=pct, distance_to_sl_pct=4.4, distance_to_tp_pct=6.1)}


def _stub_pnl(rows):
    def stub(monkeypatch):
        monkeypatch.setattr(trades_mod.scan_engine, "get_all_unrealized_pnl", lambda: list(rows))
    return stub


def _stub_summary(trades, acct):
    def stub(monkeypatch):
        _stub(trades)(monkeypatch)
        monkeypatch.setattr(trades_mod, "datetime", _FixedDatetime)
        monkeypatch.setattr(trades_mod.account_module, "get_daily_summary", lambda: dict(acct))
    return stub


_PNL_ROWS = [_pnl_row(OPEN_TRADE, 184.5), _pnl_row({**OPEN_TRADE, "id": "T0009", "ticker": "AMD"})]
_MANY_PNL_ROWS = [_pnl_row({**OPEN_TRADE, "id": f"T{i:04d}"}, 181.0 + i / 10) for i in range(60)]

CASES += [
    ParityCase("performance_overall", trades_mod.handle_performance, stub=_stub()),
    ParityCase("performance_level", trades_mod.handle_performance, args=(3,), stub=_stub()),
    ParityCase("performance_with_risk_metrics", trades_mod.handle_performance,
               stub=lambda mp: (_stub()(mp), _with_metrics(mp))),
    ParityCase("performance_bad_level", trades_mod.handle_performance, args=(9,),
               stub=_stub(), expect="error"),
    ParityCase("pnl", trades_mod.handle_pnl, stub=_stub_pnl(_PNL_ROWS), expect="multi_send"),
    ParityCase("pnl_none_open", trades_mod.handle_pnl, stub=_stub_pnl([]), expect="multi_send"),
    ParityCase("pnl_chunked", trades_mod.handle_pnl, stub=_stub_pnl(_MANY_PNL_ROWS), expect="multi_send"),
    ParityCase("summary_busy_day", trades_mod.handle_summary,
               stub=_stub_summary([*ALL_TRADES, MANUAL_TRADE], {"balance": 10_120.0, "pct_change_today": 0.6})),
    ParityCase("summary_quiet_day", trades_mod.handle_summary,
               stub=_stub_summary([], {"balance": None, "pct_change_today": None})),
]
