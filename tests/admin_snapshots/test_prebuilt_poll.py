"""v250 V250-14: the fingerprint poll on the refresher's inner tick (spec B2, B6, B7.5; Handoff 9)."""
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics import admin_snapshots
from swingbot.refresher import loop, snapshot_job

NOW = datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc)
SPECS = [pv.ViewSpec(key=k, route=k.split(":")[0], variant="", inputs=frozenset(i), build=dict,
                     cost_rank=r, scope=None)
         for k, i, r in (("dashboard.ledger:all", {"trades", "berlin_date"}, 10),
                         ("analytics.exit_quality", {"trades", "journal"}, 50),
                         ("analytics.cancel_precision", {"plans", "bars"}, 90))]
KEYS = [s.key for s in SPECS]


class FakeWorker:
    def __init__(self):
        self.submitted, self.busy, self.stale = [], set(), []

    def submit(self, keys):
        keys = list(keys)
        self.submitted.append(keys)
        return [k for k in keys if k not in self.busy]

    def drain_landed(self):
        return []

    def drain_stale(self):
        stale, self.stale = self.stale, []
        return stale


class FakeRepo:
    def __init__(self):
        self.stored: dict[str, str] = {}

    def fingerprints(self, keys):       # final fix F7a: never read_many, no doc is loaded
        return {k: self.stored.get(k) for k in keys}

    def prune(self, prefix, keep):
        pass


@pytest.fixture
def env(monkeypatch):
    e = SimpleNamespace(live={**{n: f"{n}-1" for n in fp.FINGERPRINTS}, "berlin_date": "2026-11-02"},
                        worker=FakeWorker(), repo=FakeRepo(), calls=[])
    for attr, value in (("ADMIN_REFRESHER", "on"), ("MARKETDATA_LAYER", "on"), ("ADMIN_PREBUILT_VIEWS", "on")):
        monkeypatch.setattr(config, attr, value)
    monkeypatch.setattr(pv, "views", lambda: list(SPECS))
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", True)

    def read_all(**_kw):
        e.calls.append("read")
        return dict(e.live)
    monkeypatch.setattr(fp, "read_all", read_all)
    monkeypatch.setattr(fp, "write_bars_signature", lambda *a, **kw: e.calls.append("bars") or False)
    monkeypatch.setattr(snapshot_job, "worker", lambda: e.worker)
    monkeypatch.setattr(snapshot_job, "admin_snapshot_repo", lambda: e.repo)
    monkeypatch.setattr(snapshot_job, "_prebuilt_seen", {})
    monkeypatch.setattr(snapshot_job, "_prebuilt_taken", {})
    monkeypatch.setattr(snapshot_job, "_prebuilt_retried", {})
    monkeypatch.setattr(snapshot_job, "_last_runs", {})
    e.land = lambda keys=KEYS: e.repo.stored.update(
        {k: v for k, v in snapshot_job._view_fingerprints(SPECS, e.live).items() if k in keys})
    return e


def tick(n=1):
    return [snapshot_job.poll_prebuilt(NOW) for _ in range(n)][-1]


def cadence_ctx():
    report = loop.CycleReport(session="regular", cadence_s=30.0)
    return loop.CycleContext(now=NOW, session="regular", symbols=None, queued_quotes=[],
                             queued_snapshots=[], scan_running=False, report=report)


def test_changed_views_keeps_live_order_and_counts_a_missing_row():
    assert snapshot_job.changed_views({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "x"}) == ["b", "c"]
    assert snapshot_job.changed_views({}, {"a": "1"}) == []


def test_the_first_reading_settles_then_every_stale_view_goes_cheapest_first(env):
    assert tick() == []
    assert tick() == KEYS
    env.land()
    assert tick(3) == [] and env.worker.submitted == [KEYS]


def test_a_requote_burst_reads_one_statement_per_tick_and_submits_nothing(env):
    env.land()
    tick(2)
    env.calls.clear()
    assert tick(10) == []
    assert env.calls == ["bars", "read"] * 10 and env.worker.submitted == []


def test_a_close_rebuilds_the_views_reading_trades_once_after_it_settles(env):
    env.land()
    tick(2)
    env.live["trades"] = "trades-2"
    assert tick() == []                                   # settling
    assert tick() == ["dashboard.ledger:all", "analytics.exit_quality"]
    env.land()
    assert tick(3) == [] and len(env.worker.submitted) == 1


def test_a_burst_of_closes_across_ticks_rebuilds_once(env):
    env.land()
    tick(2)
    for n in range(2, 6):
        env.live["trades"] = f"trades-{n}"
        assert tick() == []
    assert tick() == ["dashboard.ledger:all", "analytics.exit_quality"]
    assert len(env.worker.submitted) == 1


def test_a_busy_view_is_retried_on_the_next_tick(env):
    tick()
    env.worker.busy = {"analytics.exit_quality"}
    assert tick() == ["dashboard.ledger:all", "analytics.cancel_precision"]
    env.land(["dashboard.ledger:all", "analytics.cancel_precision"])
    env.worker.busy = set()
    assert tick() == ["analytics.exit_quality"]
    assert snapshot_job._last_runs["analytics.exit_quality"] == NOW


def test_views_that_never_land_are_taken_once_per_reading_despite_a_refusal(env):
    failing = ["dashboard.ledger:all", "analytics.exit_quality"]         # neither ever lands
    tick()
    env.worker.busy = {"analytics.exit_quality"}
    assert tick() == ["dashboard.ledger:all", "analytics.cancel_precision"]
    env.land(["analytics.cancel_precision"])
    env.worker.busy = set()
    assert tick() == ["analytics.exit_quality"]                          # only the refused one
    assert tick(10) == [] and env.worker.submitted == [KEYS, ["analytics.exit_quality"]]
    env.live["trades"] = "trades-2"                                      # a new reading takes them again
    assert tick() == []
    assert tick() == failing
    assert tick(10) == [] and len(env.worker.submitted) == 3


def test_a_moving_input_holds_back_only_the_views_that_read_it(env):
    """Final fix F2: the settle window is per view fingerprint, not the whole reading."""
    env.live["bars"] = "bars-1"
    assert tick() == []
    env.live["bars"] = "bars-2"                       # a scan rewriting bar files tick after tick
    assert tick() == ["dashboard.ledger:all", "analytics.exit_quality"]
    env.land(["dashboard.ledger:all", "analytics.exit_quality"])
    env.live["bars"] = "bars-3"
    assert tick() == []
    assert tick() == ["analytics.cancel_precision"]   # bars stopped moving: it settles too
    assert tick(3) == [] and len(env.worker.submitted) == 2


def test_a_build_discarded_as_stale_is_retried_on_a_later_poll(env):
    """Final fix F2: a StaleBuild (e.g. another thread's FX read failing) moved no reading."""
    tick(2)
    env.land(["dashboard.ledger:all", "analytics.cancel_precision"])
    env.worker.stale = ["analytics.exit_quality"]
    assert tick() == ["analytics.exit_quality"]
    assert tick(3) == [] and len(env.worker.submitted) == 2


def test_a_view_discarded_as_stale_every_time_is_retried_once_per_fingerprint(env):
    """Fix round 1: a deterministic FX read failure gives StaleBuild(("fx",)) on every build;
    one retry per fingerprint, never the V250-14 resubmit loop."""
    tick(2)
    env.land(["dashboard.ledger:all", "analytics.cancel_precision"])
    for _ in range(10):
        env.worker.stale = ["analytics.exit_quality"]                    # every build is discarded
        tick()
    exits = [keys for keys in env.worker.submitted if "analytics.exit_quality" in keys]
    assert len(exits) == 2                                               # first build + one retry
    env.live["journal"] = "journal-2"                                    # the fingerprint moves
    env.worker.stale = []
    assert tick() == [] and tick() == ["analytics.exit_quality"]
    for _ in range(10):
        env.worker.stale = ["analytics.exit_quality"]
        tick()
    exits = [keys for keys in env.worker.submitted if "analytics.exit_quality" in keys]
    assert len(exits) == 4


def test_a_build_that_errors_waits_for_the_cadence(env):
    """Final fix F2 keeps V250-14: an erroring build is never resubmitted for the same reading."""
    tick(2)
    env.land(["dashboard.ledger:all", "analytics.cancel_precision"])     # exit_quality errored
    assert tick(10) == [] and env.worker.submitted == [KEYS]


@pytest.mark.parametrize("attr", ["ADMIN_PREBUILT_VIEWS", "ADMIN_REFRESHER"])
def test_the_switch_or_the_refresher_off_polls_nothing(env, monkeypatch, attr):
    tick(2)
    assert set(snapshot_job._prebuilt_taken) == set(KEYS)
    monkeypatch.setattr(config, attr, "off")
    env.calls.clear()
    assert tick(2) == [] and env.calls == []
    assert snapshot_job._prebuilt_seen == {} and not snapshot_job._prebuilt_taken


def test_the_bars_row_is_written_only_while_cancel_precision_is_prebuilt(env, monkeypatch):
    tick()
    assert env.calls[:2] == ["bars", "read"]
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", False)
    env.calls.clear()
    tick()
    assert env.calls == ["read"]


def test_a_failed_bars_write_never_stops_the_poll(env, monkeypatch):
    def broken(*_a, **_kw):
        raise OSError("bar file unreadable")
    monkeypatch.setattr(fp, "write_bars_signature", broken)
    assert tick(2) == KEYS


def test_cadence_submits_registry_views_only_when_stale(env, monkeypatch):
    monkeypatch.setattr(admin_snapshots, "builders", lambda now=None: dict.fromkeys(["risk", *KEYS]))
    monkeypatch.setattr(snapshot_job, "_trades_fingerprint", lambda: None)
    env.land(["analytics.exit_quality"])
    snapshot_job.snapshot_step(cadence_ctx())
    assert env.worker.submitted == [["risk", "dashboard.ledger:all", "analytics.cancel_precision"]]
    assert snapshot_job._last_runs["analytics.exit_quality"] == NOW


def test_cadence_hands_stale_views_over_cheapest_first_after_the_other_keys(env):
    env.land(["analytics.exit_quality"])
    due = ["analytics.cancel_precision", "analytics.exit_quality", "risk",
           "dashboard.ledger:all", "calendar.pnl:2026-11"]
    assert snapshot_job._only_stale_views(due, NOW) == [
        "risk", "calendar.pnl:2026-11", "dashboard.ledger:all", "analytics.cancel_precision"]


def test_cadence_passes_due_keys_through_when_the_fingerprints_cannot_be_read(env, monkeypatch):
    def down(**_kw):
        raise RuntimeError("db down")
    monkeypatch.setattr(fp, "read_all", down)
    env.land()
    due = ["risk", *KEYS]
    assert snapshot_job._only_stale_views(due, NOW) == due
    assert snapshot_job._last_runs == {}


@pytest.mark.parametrize("switch, due", [("off", ["risk", *KEYS]), ("on", ["risk", "calendar.pnl:2026-11"])])
def test_cadence_reads_nothing_with_the_switch_off_or_no_view_due(env, monkeypatch, switch, due):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", switch)
    env.land()
    assert snapshot_job._only_stale_views(due, NOW) == due
    assert env.calls == [] and snapshot_job._last_runs == {}


def test_the_inner_tick_polls_every_tick_and_swallows_a_failure(monkeypatch):
    polls = []

    def poll(now=None):
        polls.append(now)
        if len(polls) == 1:
            raise RuntimeError("db down")
        return []
    monkeypatch.setattr(snapshot_job, "poll_prebuilt", poll)
    monkeypatch.setattr(loop, "_wait", lambda stop, s: None)
    monkeypatch.setattr(loop, "_reload_if_env_changed", lambda: None)
    monkeypatch.setattr(loop, "_cadence_now", lambda: 3600.0)
    pending = iter([False, True])
    monkeypatch.setattr(loop, "_queue_pending", lambda: next(pending))
    loop._sleep_until_due(threading.Event(), time.monotonic())
    assert len(polls) == 2
