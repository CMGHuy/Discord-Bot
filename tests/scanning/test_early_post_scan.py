"""v263 V263-11: the early path wired into _sync_run_scan. DB-backed (a real
TradeLog through _scan_env): run /replicate-prod-db first. The outbox calls
are monkeypatched; the consumer thread is real."""
import logging
import threading

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.scanning import alert_outbox, engine, scan_run
from tests.scanning.test_scan_rebuild_wiring import _Store, _scan_env

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")


@pytest.fixture
def outbox(monkeypatch):
    rows = {"stub": [], "fill": [], "threads": []}

    def stub(plan, *, analysed_at, channel_id, repo=None, now=None):
        rows["stub"].append((plan.plan_id, analysed_at, channel_id))
        rows["threads"].append(threading.current_thread().name)
        return "ev-" + plan.plan_id

    def fill(event_id, alert, *, repo=None, now=None):
        rows["fill"].append(event_id)
        return True

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    monkeypatch.setattr(alert_outbox, "fill_alert", fill)
    return rows


@pytest.fixture
def early(monkeypatch, stub_batch_fetch, outbox):
    """One alerting T0 item per scan, the switch on, a wide heat cap."""
    _log, seen = _scan_env(monkeypatch, rebuild_on=True)
    real_merge = scan_run._merge_ticker
    monkeypatch.setattr(scan_run, "_merge_ticker", lambda pt, ctx, tally: [
        i for i in real_merge(pt, ctx, tally) if i.all_requirements_met][:1])
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 25.0)
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 100.0)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "42")
    return seen


def _run(wake, progress=None):
    return engine._sync_run_scan("4w", require_confirmation=False, progress=progress,
                                 min_confluence=0, early_post_wake=wake)


def _spy(monkeypatch, *, early_result=None, early_raise=None):
    """Record (thread, sink set, reserve cap) per _build_alert call. On the early
    order it returns `early_result` or raises `early_raise`; else the real body."""
    calls, real = [], scan_run._build_alert

    def spy(item, ap, requote):
        calls.append((threading.current_thread().name, ap.sink is not None, ap.reserve_cap_pct))
        if ap.sink is not None and early_raise is not None:
            raise early_raise
        if ap.sink is not None and early_result is not None:
            return early_result
        return real(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", spy)
    return calls


def test_progress_starts_with_no_early_state():
    p = scan_run.ScanProgress()
    assert (p.early_alerts, p.posted_before_kill, p.held) == ([], [], 0)


def test_without_a_wake_the_scan_is_the_end_of_scan_path(early, outbox):
    alerts, _, _ = _run(None)
    assert len(alerts) == 1 and outbox["stub"] == []


def test_a_wake_with_the_switch_off_is_the_end_of_scan_path(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")
    alerts, _, _ = _run(lambda: None)
    assert len(alerts) == 1 and outbox["stub"] == []


def test_on_posts_through_the_outbox_from_the_consumer_thread(early, outbox):
    wakes, progress = [], scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: wakes.append(1), progress)
    assert alerts == []                                   # early alerts never ride the return
    assert len(progress.early_alerts) == len(outbox["stub"]) == len(outbox["fill"]) == 1
    assert wakes == [1] and outbox["threads"] == ["early-post"]
    plan_id, analysed_at, channel = outbox["stub"][0]
    assert channel == "42" and isinstance(analysed_at, float)
    assert [p.plan_id for p in _Store.plans] == [plan_id]
    assert progress.held == 0 and progress.posted_before_kill == []
    assert progress.alerts_done == 1


def test_the_switch_is_read_once_right_after_the_reload(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")

    def reload():
        monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
        return {}

    monkeypatch.setattr(scan_run, "_reload_config_before_scan", reload)
    calls, real = [], scan_run._build_alert

    def flip(item, ap, requote):
        monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")   # a SIGHUP mid-scan
        calls.append(ap.sink is not None)
        return real(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", flip)
    _run(lambda: None)
    assert calls == [True] and len(outbox["stub"]) == 1


def test_a_held_plan_goes_to_the_end_pass_at_the_full_cap(early, outbox, monkeypatch):
    calls = _spy(monkeypatch, early_result="held")
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert calls[0] == ("early-post", True, pytest.approx(75.0))       # 100 x (1 - 25 %)
    assert calls[1][1:] == (False, None) and calls[1][0] != "early-post"
    assert progress.held == 1 and len(alerts) == 1 and outbox["stub"] == []
    assert early["quotes"] == [["T0"]]        # still fresh at the end pass: no second quote


def test_a_consumer_halt_is_raised_after_the_analysis(early, outbox, monkeypatch):
    calls = _spy(monkeypatch, early_raise=StoreWriteHalt("plan p-1 could not be stored"))
    with pytest.raises(StoreWriteHalt):
        _run(lambda: None)
    assert [c for c in calls if not c[1]] == []                         # no end pass ran


def test_a_fill_halt_carries_no_alert_the_outbox_already_holds(early, outbox, monkeypatch):
    """V263-10 review: the halt's alerts and sink.posted never overlap, so a
    caller posting halt.alerts never posts an early alert a second time."""
    from sqlalchemy.exc import OperationalError

    def fill(event_id, alert, *, repo=None, now=None):
        raise OperationalError("UPDATE", {}, Exception("db gone"))

    monkeypatch.setattr(alert_outbox, "fill_alert", fill)
    progress = scan_run.ScanProgress()
    with pytest.raises(StoreWriteHalt) as info:
        _run(lambda: None, progress)
    assert info.value.alerts == [] and len(progress.early_alerts) == 1


def test_an_early_raise_before_the_plan_write_falls_to_the_end_pass(early, outbox, monkeypatch):
    calls = _spy(monkeypatch, early_raise=RuntimeError("chart blew up"))
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert [c[1] for c in calls] == [True, False]       # tried early, built once at the end
    assert len(alerts) == 1 and len(_Store.plans) == 1
    assert progress.qualifying_found == 1                # merged once, never re-merged


def test_a_stubbed_plan_is_never_rebuilt_by_the_end_pass(early, outbox, monkeypatch, caplog):
    """A non-halting stub failure (a stub already exists for the plan) leaves
    the stored plan to the outbox: no re-merge, no end-pass build, a loud log."""
    def stub(plan, *, analysed_at, channel_id, repo=None, now=None):
        raise ValueError("conflicting_event")

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    calls = _spy(monkeypatch)
    progress = scan_run.ScanProgress()
    with caplog.at_level(logging.ERROR, logger=scan_run.log.name):
        alerts, _, _ = _run(lambda: None, progress)
    assert [c[1] for c in calls] == [True] and alerts == []
    assert len(_Store.plans) == 1 and progress.qualifying_found == 1
    assert any(_Store.plans[0].plan_id in r.getMessage() for r in caplog.records
               if r.levelno >= logging.ERROR)
