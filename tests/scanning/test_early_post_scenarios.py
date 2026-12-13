"""v263 V263-14: Part A scenarios end to end through _sync_run_scan with the real
early-post consumer thread (spec § Testing). DB-backed (real TradeLog and kill
switch): run /replicate-prod-db first. Heat and cluster are counting fakes:
every open trade is 1 % heat and every candidate adds 1 %."""
import dataclasses
import inspect
import threading
import time
from pathlib import Path

import pytest
import sqlalchemy as sa

import swingbot.config as config
from swingbot.core.db import engine as db_engine
from swingbot.core.db.schema import METADATA
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.edge import throttle
from swingbot.core.market.reversal import ReversalDecision
from swingbot.core.scanning import alert_outbox, engine, fetch, requote as requote_mod, scan_run
from tests.scanning.test_early_post_scan import _run, early, outbox  # noqa: F401 (fixtures)
from tests.scanning.test_engine_v2_plans import _structured_df
from tests.scanning.test_scan_rebuild_wiring import _Store

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")
REPO = Path(__file__).resolve().parents[2]


def _book(monkeypatch, scores: dict, *, workers=1, clustered=False):
    """Tickers in `scores` order, one alerting item each at that score."""
    df = _structured_df()
    monkeypatch.setattr(scan_run, "load_watchlist", lambda: list(scores))
    monkeypatch.setattr(fetch, "get_daily_data",
                        lambda t, period=None: df.copy() if t in scores else None)
    monkeypatch.setattr(config, "SCAN_WORKERS", workers)
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 10)
    seen = {"embeds": [], "heat": [], "active": 0, "max_active": 0}
    lock, inner = threading.Lock(), scan_run._merge_ticker

    def merge(pt, ctx, tally):
        items = inner(pt, ctx, tally)
        for item in items:
            item.conf = dataclasses.replace(item.conf, score=scores[item.result.ticker])
        return items

    def heat(open_trades, balance, candidate_risk_pct, cap_pct=None):
        with lock:
            seen["active"] += 1
            seen["max_active"] = max(seen["max_active"], seen["active"])
        time.sleep(0.02)                                   # widen any race window
        cap = cap_pct if cap_pct is not None else config.PORTFOLIO_HEAT_CAP_PCT
        used = float(len(open_trades))
        seen["heat"].append((threading.current_thread().name, used, cap))
        with lock:
            seen["active"] -= 1
        return {"allowed": used + 1.0 <= cap + 1e-9, "open_heat": used,
                "remaining": max(0.0, cap - used), "cap": cap}

    def exposure(open_trades, ticker, fresh_data, balance):
        return {"cluster": [t["ticker"] for t in open_trades if t["ticker"] != ticker]}

    def cluster(exp, risk_pct):
        return {"allowed": not (clustered and exp["cluster"]), "cluster": exp["cluster"],
                "correlated_heat": float(len(exp["cluster"]))}

    def embed(item, *a, **k):
        seen["embeds"].append({
            "ticker": item.result.ticker, "thread": threading.current_thread().name,
            "plan": (item.plan.entry, item.plan.stop_loss, item.plan.take_profit),
            **{flag: getattr(item, f"{flag}_blocked", None) is not None
               for flag in ("heat", "cluster", "kill_switch")}})
        return "embed"

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    monkeypatch.setattr(scan_run.heat_mod, "heat_check", heat)
    monkeypatch.setattr(scan_run.corr_mod, "cluster_exposure", exposure)
    monkeypatch.setattr(scan_run.corr_mod, "cluster_check", cluster)
    monkeypatch.setattr(scan_run, "build_embed", embed)
    return seen


def _reset():
    """tests/conftest.py's after-test truncate, mid-test."""
    names = ", ".join(t.name for t in METADATA.sorted_tables)
    with db_engine.get_engine().begin() as conn:
        conn.execute(sa.text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    _Store.plans = []


def _tickers(alerts):
    return [a[2].ticker for a in alerts]


def _built(seen, *, early_thread):
    return [e for e in seen["embeds"] if (e["thread"] == "early-post") is early_thread]


def test_off_and_on_post_the_same_alerts_with_the_same_fields(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 60, "T1": 80, "T2": 70}, workers=4)

    def snapshot():
        plans = sorted((p.ticker, p.horizon_key, p.direction, p.entry_type, p.trigger_price,
                        p.stop_loss, p.tp1, p.tp2, p.quality_score) for p in _Store.plans)
        trades = sorted((t["ticker"], t["direction"], t["entry"], t["stop_loss"], t["take_profit"])
                        for t in scan_run.trade_log.get_trades(status=None, limit=None))
        built = sorted((e["ticker"], e["plan"], e["heat"], e["cluster"], e["kill_switch"])
                       for e in seen["embeds"])
        return plans, trades, built

    off_alerts, _, _ = _run(None)
    off, off_quotes = snapshot(), [sorted(q) for q in early["quotes"]]
    _reset()
    seen["embeds"].clear()
    early["quotes"].clear()
    progress = scan_run.ScanProgress()
    on_alerts, _, _ = _run(lambda: None, progress)
    assert len(off[0]) == 3 and snapshot() == off
    assert on_alerts == [] and len(progress.early_alerts) == len(off_alerts) == 3
    assert sorted((a[0], a[1], a[3]) for a in progress.early_alerts) == sorted(
        (a[0], a[1], a[3]) for a in off_alerts)
    assert off_quotes == [["T0", "T1", "T2"]]                       # one batch re-quote
    assert sorted(early["quotes"]) == [["T0"], ["T1"], ["T2"]]      # one per ticker, early
    assert {e["thread"] for e in seen["embeds"]} == {"early-post"}


@pytest.mark.parametrize("cap, reserve, flagged", [
    (4.0, 25.0, {"T4": False}),              # 3 = 4 x 0.75; v267: T3 breaches the cap, rejected
    (5.0, 40.0, {"T4": False, "T3": False}), # v267: the own row is counted once, so neither flags
])
def test_a_binding_cap_holds_early_posts_at_the_reserve_and_allocates_best_first(
        early, outbox, monkeypatch, cap, reserve, flagged):
    # The held pair arrives worst first (T3=80, then T4=90): only the end pass's
    # best-first sort puts T4 ahead.
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 50, "T3": 80, "T4": 90})
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", cap)
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", reserve)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert _tickers(progress.early_alerts) == ["T0", "T1", "T2"] and progress.held == 2
    # five early labels at the reserve cap; the three posted plans then pass
    # the v267 issue gate at the full cap
    assert sorted(h[2] for h in seen["heat"] if h[0] == "early-post") == [3.0] * 5 + [cap] * 3
    assert _tickers(alerts) == list(flagged)                                 # best first
    assert {e["ticker"]: e["heat"] for e in _built(seen, early_thread=False)} == flagged
    assert not any(e["heat"] for e in _built(seen, early_thread=True))


def test_two_tickers_together_never_both_pass_the_reserve(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 70, "T1": 80}, workers=2)
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 2.0)
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 50.0)   # reserve cap 1.0: room for one
    barrier, real = threading.Barrier(2, timeout=5), scan_run._scan_ticker

    def together(*args, **kwargs):
        out = real(*args, **kwargs)
        barrier.wait()                         # both workers finish in the same instant
        return out

    monkeypatch.setattr(scan_run, "_scan_ticker", together)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert len([h for h in seen["heat"] if h[0] == "early-post" and h[2] == 1.0]) == 2
    assert seen["max_active"] == 1
    assert len(progress.early_alerts) == 1 and progress.held == 1 and len(alerts) == 1
    # v267: 1 open + 1 candidate fits the full cap of 2; its own row is not
    # counted twice, so the held plan posts unflagged
    assert [e["heat"] for e in _built(seen, early_thread=False)] == [False]


@pytest.mark.parametrize("early_scan", [True, False], ids=["on", "off"])
def test_a_cluster_sibling_after_an_early_post_is_suppressed_never_withdrawn(
        early, outbox, monkeypatch, early_scan):
    emitted = []
    monkeypatch.setattr(scan_run.events, "emit", lambda name, **f: emitted.append((name, f)))
    seen = _book(monkeypatch, {"T0": 60, "T1": 80}, clustered=True)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run((lambda: None) if early_scan else None, progress)
    suppressed = [f for name, f in emitted if name == "alert.suppressed"]
    check = _assert_suppressed_on if early_scan else _assert_sibling_rejected_off
    check(seen, progress, alerts, suppressed)


def _assert_suppressed_on(seen, progress, alerts, suppressed):
    assert _tickers(progress.early_alerts) == ["T0"] and alerts == []
    assert suppressed == [{"ticker": "T1", "by_ticker": "T0", "score": 80, "by_score": 60}]
    assert [p.ticker for p in _Store.plans] == ["T0"]
    assert [t["ticker"] for t in scan_run.trade_log.get_trades(status="open", limit=None)] == ["T0"]
    assert [e["ticker"] for e in seen["embeds"]] == ["T0"]


def _assert_sibling_rejected_off(seen, progress, alerts, suppressed):
    """v267: the later sibling breaches correlated heat at issue -- rejected,
    neither stored nor posted (before v267 it posted, flagged)."""
    assert suppressed == [] and _tickers(alerts) == ["T1"]
    assert [p.ticker for p in _Store.plans] == ["T1"]
    assert {e["ticker"]: e["cluster"] for e in seen["embeds"]} == {"T1": False}


@pytest.mark.parametrize("inputs", [(25.0, 0.0), (0.0, 99.0)], ids=["drawdown", "spy_move"])
def test_a_pre_analysis_kill_labels_every_early_alert(early, outbox, monkeypatch, inputs):
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: inputs)
    seen = _book(monkeypatch, {"T0": 60, "T1": 70})
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 2
    assert [e["kill_switch"] for e in seen["embeds"]] == [True, True]
    assert progress.posted_before_kill == []


def test_a_running_data_failure_labels_only_the_later_alerts(early, outbox, monkeypatch):
    monkeypatch.setattr(throttle, "KILL_DATA_FAIL_FRAC", 0.2)
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 80, "T3": 90})
    calls, scored = [], scan_run._merge_ticker

    def merge(pt, ctx, tally):
        calls.append(1)
        if len(calls) == 2:                    # T1's frame fails: 1 of 4 = 25 % > 20 %
            tally.data_quality_failed += 1
            return []
        return scored(pt, ctx, tally)

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert {e["ticker"]: e["kill_switch"] for e in seen["embeds"]} == {
        "T0": False, "T2": True, "T3": True}
    assert progress.posted_before_kill == ["T0"]


def test_an_outbox_halt_on_the_consumer_halts_the_scan(early, outbox, monkeypatch):
    seen = _book(monkeypatch, {"T0": 60, "T1": 70, "T2": 80})
    recorded = alert_outbox.stub_alert                   # the outbox fixture's recorder

    def stub(plan, **kwargs):
        if plan.ticker == "T1":
            raise StoreWriteHalt("outbox down")
        return recorded(plan, **kwargs)

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    progress = scan_run.ScanProgress()
    with pytest.raises(StoreWriteHalt):
        _run(lambda: None, progress)
    assert _tickers(progress.early_alerts) == ["T0"]
    assert [t["ticker"] for t in scan_run.trade_log.get_trades(status=None, limit=None)] == ["T0"]
    assert "T2" not in {p.ticker for p in _Store.plans}
    assert _built(seen, early_thread=False) == []                    # no end pass ran


def test_a_reversal_candidate_is_requoted_and_settled_in_the_end_pass(early, outbox, monkeypatch):
    """An automatic scan (require_confirmation=True) whose bullish T0 item meets an
    open bearish T0 trade: the consumer leaves it to the end pass, so the
    re-quote and the settlement run on the scan thread, not on early-post."""
    monkeypatch.setattr(config, "SIGNAL_CONFIRMATION_SCANS", 1)   # the item confirms now
    monkeypatch.setattr(scan_run, "evaluate_reversal",
                        lambda *a, **k: ReversalDecision(True, "test"))
    close = float(_structured_df()["Close"].iloc[-1])
    monkeypatch.setattr(scan_run.fetch, "get_current_price", lambda t, allow_stale=False: close)
    # Levels far from the close, so the scan's own exit check leaves the trade open.
    old_id = scan_run.trade_log.log_trade("T0", "seed", "4w", "bearish", 3, "Medium", entry=close,
                                          stop_loss=close * 1.5, take_profit=close * 0.5)
    threads = {"settle": [], "quote": []}
    settle, quote = scan_run._settle_reversal, requote_mod._default_quote_fn

    def settle_spy(*args):
        threads["settle"].append(threading.current_thread().name)
        return settle(*args)

    def quote_spy(tickers):
        threads["quote"].append(threading.current_thread().name)
        return quote(tickers)

    monkeypatch.setattr(scan_run, "_settle_reversal", settle_spy)
    monkeypatch.setattr(requote_mod, "_default_quote_fn", quote_spy)
    progress = scan_run.ScanProgress()
    engine._sync_run_scan("4w", require_confirmation=True, progress=progress,
                          min_confluence=0, early_post_wake=lambda: None)
    scan_thread = threading.current_thread().name
    assert threads == {"settle": [scan_thread], "quote": [scan_thread]}
    assert early["quotes"] == [["T0"]] and progress.early_alerts == []
    trades = {t["id"]: t for t in scan_run.trade_log.get_trades(status=None, limit=None)}
    assert trades[old_id]["status"] != "open" and trades[old_id].get("close_reason") == "reversed"
    assert [t["direction"] for t in trades.values() if t["status"] == "open"] == ["bullish"]


def test_manual_recap_short_and_strategy_paths_never_name_the_early_path():
    for rel in ("swingbot/commands/scanning/commands.py", "swingbot/commands/scanning/recap.py",
                "swingbot/core/scanning/short_run.py"):
        assert "early_post" not in (REPO / rel).read_text(encoding="utf-8"), rel
    assert "early_post" not in inspect.getsource(scan_run._maybe_run_strategy_pass)


def test_strategy_pass_alerts_ride_the_return_path_on_an_early_scan(early, outbox, monkeypatch):
    strat, threads, real = ("strategy-embed", None, None, None), [], scan_run._maybe_run_strategy_pass

    def spy(**kwargs):
        threads.append(threading.current_thread().name)
        out = real(**kwargs)
        kwargs["alerts"].append(strat)
        return out

    monkeypatch.setattr(scan_run, "_maybe_run_strategy_pass", spy)
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert alerts == [strat] and threads and threads[0] != "early-post"
    assert len(outbox["stub"]) == len(progress.early_alerts) == 1           # T0 only
