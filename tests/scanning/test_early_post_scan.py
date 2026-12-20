"""v263 V263-11: the early path wired into _sync_run_scan. DB-backed (a real
TradeLog through _scan_env): run /replicate-prod-db first. The outbox calls
are monkeypatched; the consumer thread is real."""
import importlib.util
import inspect
import logging
import threading
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.edge import throttle
from swingbot.core.scanning import alert_outbox, engine, runstate, scan_run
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
def early(monkeypatch, stub_batch_fetch, outbox, tmp_path):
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
    """A non-halting stub failure (a stub already exists for the plan): the
    plan stays stored, but this scan writes no stub and logs no trade for it
    (the stub fails before log_trade); any alert is left to the stub that
    already exists. The end pass never retries it (no re-merge, no second
    build), and the failure is logged at ERROR naming the plan."""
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


@pytest.mark.parametrize("stop, sector, posted, cap, expected", [
    (False, None, 0, 10, False),
    (True, None, 0, 10, True),                    # a stop request: the end pass stops at once
    (False, "Technology", 0, 10, True),           # sector-stamped: the end pass decides
    (False, None, 2, 2, True),                    # the per-scan cap is reached
    (False, None, 1, 2, False),
])
def test_early_skip_rules(monkeypatch, stop, sector, posted, cap, expected):
    monkeypatch.setattr(runstate, "is_stop_requested", lambda: stop)
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", cap)
    ap = SimpleNamespace(sink=SimpleNamespace(posted=[("embed", None, None, None)] * posted))
    assert scan_run._early_skip(SimpleNamespace(sector=sector), ap) is expected


def test_a_sector_stamped_item_is_built_only_by_the_end_pass(early, outbox, monkeypatch):
    stamped = scan_run._merge_ticker

    def merge(pt, ctx, tally):
        items = stamped(pt, ctx, tally)
        for item in items:
            item.sector = "Technology"
        return items

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    calls = _spy(monkeypatch)
    alerts, _, _ = _run(lambda: None)
    assert [c[1] for c in calls] == [False] and len(alerts) == 1 and outbox["stub"] == []


def test_early_posts_stop_at_the_per_scan_cap(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 0)
    calls = _spy(monkeypatch)
    alerts, _, _ = _run(lambda: None)
    assert [c[1] for c in calls] == [False] and len(alerts) == 1 and outbox["stub"] == []


def _count_merges(monkeypatch, *, fail_first=False):
    threads, inner = [], scan_run._merge_ticker

    def merge(pt, ctx, tally):
        threads.append(threading.current_thread().name)
        if fail_first and len(threads) == 1:
            raise RuntimeError("merge blew up")
        return inner(pt, ctx, tally)

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    return threads


def test_an_error_after_the_merge_sends_the_ticker_to_the_end_pass_once(
        early, outbox, monkeypatch, caplog):
    threads = _count_merges(monkeypatch)
    calls = _spy(monkeypatch, early_raise=RuntimeError("chart blew up"))
    alerts, _, _ = _run(lambda: None)
    assert threads == ["early-post"]                    # merged once, on the consumer
    assert [c[1] for c in calls] == [True, False]       # tried early, built by the end pass
    assert len(alerts) == 1 and outbox["stub"] == []
    assert "Early post failed for T0 (" in caplog.text


def test_a_kill_check_error_after_the_merge_sends_the_ticker_to_the_end_pass_once(
        early, outbox, monkeypatch, caplog):
    """V263-11 review: a non-halting raise from the consumer's kill check (a
    failed set_kill write) never reaches EarlyPoster's fallback, so the ticker
    is merged once and built once, by the end pass."""
    real = scan_run._watch_kill

    def watch(kill, tally, ap):
        if threading.current_thread().name == "early-post":
            raise RuntimeError("set_kill write failed")
        return real(kill, tally, ap)

    monkeypatch.setattr(scan_run, "_watch_kill", watch)
    threads = _count_merges(monkeypatch)
    calls = _spy(monkeypatch)
    progress = scan_run.ScanProgress()
    with caplog.at_level(logging.ERROR, logger=scan_run.log.name):
        alerts, _, _ = _run(lambda: None, progress)
    assert threads == ["early-post"]                    # merged once, never re-merged
    assert [c[1] for c in calls] == [False]             # built once, by the end pass
    assert len(alerts) == 1 and outbox["stub"] == [] and progress.qualifying_found == 1
    assert "Early post failed after the merge for T0; 1 item(s) go to the end pass" in caplog.text


def test_a_dedup_error_after_the_merge_sends_the_ticker_to_the_end_pass_once(
        early, outbox, monkeypatch, caplog):
    """V263-11b review: the per-ticker dedup runs after the merge stepped the
    tally, so its non-halting raise routes the ticker's items to the end pass
    rather than to EarlyPoster's fallback (a second merge)."""
    real = scan_run.dedup.dedup_scan_items

    def dedup(items):
        if threading.current_thread().name == "early-post":
            raise RuntimeError("dedup blew up")
        return real(items)

    monkeypatch.setattr(scan_run.dedup, "dedup_scan_items", dedup)
    threads = _count_merges(monkeypatch)
    calls, spy, combined = _spy(monkeypatch), scan_run._build_alert, []

    def record(item, ap, requote):          # an empty combined_from is a "" embed field
        combined.append(list(item.combined_from))
        return spy(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", record)
    progress = scan_run.ScanProgress()
    with caplog.at_level(logging.ERROR, logger=scan_run.log.name):
        alerts, _, _ = _run(lambda: None, progress)
    assert threads == ["early-post"]                    # merged once, never re-merged
    assert [c[1] for c in calls] == [False]             # built once, by the end pass
    assert len(alerts) == 1 and outbox["stub"] == [] and progress.qualifying_found == 1
    assert len(combined) == 1 and len(combined[0]) == 1
    assert set(combined[0][0]) == {"strategy", "horizon_key", "level"}
    assert "Early post failed after the merge for T0; 1 item(s) go to the end pass" in caplog.text


def test_a_kill_check_halt_on_the_consumer_halts_the_scan(early, outbox, monkeypatch):
    def watch(kill, tally, ap):
        if threading.current_thread().name == "early-post":
            raise StoreWriteHalt("kill switch could not be stored")

    monkeypatch.setattr(scan_run, "_watch_kill", watch)
    calls = _spy(monkeypatch)
    with pytest.raises(StoreWriteHalt):
        _run(lambda: None)
    assert calls == []


def test_a_merge_error_falls_back_and_is_merged_in_the_scan_thread(early, outbox, monkeypatch):
    stats = []
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", stats.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    threads = _count_merges(monkeypatch, fail_first=True)
    alerts, _, _ = _run(lambda: None)
    assert threads[0] == "early-post" and len(threads) == 2 and threads[1] != "early-post"
    assert len(alerts) == 1 and outbox["stub"] == []
    assert stats[0]["early_post"] == {"posted": 0, "held": 0, "end_pass": 0, "fallback": 1}


def test_scan_telemetry_counts_the_early_path_only_when_early(early, outbox, monkeypatch):
    stats = []
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", stats.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    _run(lambda: None)
    _run(None)                         # T0 is open now; the off run still logs one row
    assert stats[0]["early_post"] == {"posted": 1, "held": 0, "end_pass": 0, "fallback": 0}
    assert "rebuild" in stats[0] and "early_post" not in stats[1]


@pytest.mark.parametrize("wake", [lambda: None, None], ids=["early", "end_of_scan"])
def test_scan_telemetry_lists_a_stale_skipped_ticker_on_both_paths(early, outbox, monkeypatch, wake):
    """v271 stale_skipped on the early path: the consumer's results never come
    back to the scan thread, so the list cannot be read off map_tickers' slots."""
    stats = []
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", stats.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    real = scan_run._scan_ticker
    monkeypatch.setattr(scan_run, "_scan_ticker",
                        lambda t, df, kw, ctx: dict(real(t, df, kw, ctx), items=[], stale_frame=True))
    alerts, _, _ = _run(wake)
    assert alerts == [] and outbox["stub"] == []
    assert stats[0]["stale_skipped"] == ["T0"]


def test_a_drawdown_kill_engages_before_the_first_early_alert(early, outbox, monkeypatch):
    order = []
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: (25.0, 0.0))
    monkeypatch.setattr(throttle, "set_kill",
                        lambda on, reason="manual": order.append("kill") or {})
    real = scan_run._build_alert
    monkeypatch.setattr(scan_run, "_build_alert",
                        lambda item, ap, rq: order.append("build") or real(item, ap, rq))
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert order == ["kill", "build"] and progress.posted_before_kill == []


class _Watch:
    def __init__(self, engage_at, engaged=False):
        self.engage_at, self.engaged = engage_at, engaged

    def check(self, failed):
        if failed >= self.engage_at:
            self.engaged = True
            return "21% of universe failed data quality"
        return None


def _pass(posted, progress):
    return SimpleNamespace(posted=posted, progress=progress)


@pytest.mark.parametrize("watch, posted, expected", [
    (_Watch(3), {"AAPL": 72, "MSFT": 65}, ["AAPL", "MSFT"]),   # engages now, after two posts
    (_Watch(3, engaged=True), {"AAPL": 72}, []),             # engaged before them
    (_Watch(3), {}, []),                                     # nothing posted yet
    (_Watch(9), {"AAPL": 72}, []),                           # never engages
])
def test_watch_kill_lists_only_posts_made_before_this_engagement(watch, posted, expected):
    progress = scan_run.ScanProgress()
    scan_run._watch_kill(watch, SimpleNamespace(data_quality_failed=3), _pass(posted, progress))
    assert progress.posted_before_kill == expected


def test_watch_kill_without_progress_never_raises():
    scan_run._watch_kill(_Watch(0), SimpleNamespace(data_quality_failed=1),
                         _pass({"AAPL": 72}, None))


def test_an_early_scan_writes_no_shadow_file(early, outbox, monkeypatch, tmp_path):
    """V263-24: the shadow end-of-scan set is gone; an early scan still posts."""
    monkeypatch.setattr(config, "LOG_DIR", str(tmp_path / "logs"))
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 1
    assert not (tmp_path / "logs" / "early_post_shadow.jsonl").exists()


def test_the_shadow_dry_run_is_gone():
    assert importlib.util.find_spec("swingbot.core.scanning.early_shadow") is None
    source = inspect.getsource(scan_run)
    for name in ("early_shadow", "_write_shadow", "_shadow_row", "_shadow_open_at_start"):
        assert name not in source, name
