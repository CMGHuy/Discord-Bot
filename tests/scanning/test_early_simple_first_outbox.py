"""v273: the simple-first outbox fills (alert_outbox.fill_simple / fill_full) and the
EarlySink methods that call them. No DB: repositories are fakes, outbox calls are
monkeypatched for the sink tests."""
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core import presentation as ui
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.infra import lifecycle_events as le
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import alert_outbox as ob
from swingbot.core.scanning import early_post
from swingbot.core.scanning.early_post import EarlySink

NOW = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
PLAN = SimpleNamespace(plan_id="plan-abc", ticker="AAPL")


def _db_error():
    return sa_exc.OperationalError("UPDATE", {}, Exception("db down"))


def _embeds():
    return (ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4"),
            ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4"))


class MergingRepo:
    """Keeps one payload and merges the way NotifyQueueRepository does (V273-2)."""

    def __init__(self):
        self.payload, self.calls = None, []

    def enqueue(self, event):
        self.payload = dict(event["payload"])

    def fill_payload(self, event_id, updates, *, now):
        self.calls.append(("fill_payload", event_id, updates, now))
        self.payload = {**self.payload, **updates}
        le.validate_payload("alert", self.payload)
        return True

    def fill_full_payload(self, event_id, updates, *, now):
        self.calls.append(("fill_full_payload", event_id, updates, now))
        if self.payload.get("full_pending") is not True:
            return False
        self.payload = {**self.payload, **updates, "full_pending": False,
                        "full_ready_at": now.isoformat()}
        le.validate_payload("alert", self.payload)
        return True


# --- alert_outbox ------------------------------------------------------------------

def test_the_new_payload_keys():
    assert ob.FULL_PENDING == "full_pending" and ob.STAGES == "stages"


def test_fill_simple_stores_the_simple_embed_and_marks_the_full_part_pending():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    _full, mirror = _embeds()
    assert ob.fill_simple("E1", mirror, repo=repo, now=NOW) is True
    [(method, event_id, updates, at)] = repo.calls
    assert (method, event_id, at) == ("fill_payload", "E1", NOW)
    assert updates == {"simple_embed": ob.embed_to_doc(mirror), "full_pending": True}


def test_fill_full_stores_the_embed_chart_and_stages_only():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    stages = {"render_s": 4.25, "embed_s": 0.5}
    assert ob.fill_full("E1", (full, "/charts/a.png", PLAN, mirror), stages=stages,
                        repo=repo, now=NOW + timedelta(seconds=9)) is True
    method, event_id, updates, _at = repo.calls[-1]
    assert (method, event_id) == ("fill_full_payload", "E1")
    assert updates == {"embed": ob.embed_to_doc(full), "chart_path": "/charts/a.png",
                       "stages": {"render_s": 4.25, "embed_s": 0.5}}


def test_fill_full_without_stages_or_chart_writes_nones_and_no_stages_key():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    ob.fill_full("E1", (full, "", PLAN), repo=repo, now=NOW)
    updates = repo.calls[-1][2]
    assert updates["chart_path"] is None and "stages" not in updates


def test_stub_simple_full_keeps_the_analysed_stamp_and_the_simple_embed():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_simple("E1", mirror, repo=repo, now=NOW)
    assert repo.payload["analysed_at"] == 1000.5 and repo.payload["full_pending"] is True
    assert repo.payload["embed"] is None
    later = NOW + timedelta(seconds=20)
    other_mirror = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv5")
    ob.fill_full("E1", (full, "/c/a.png", PLAN, other_mirror), repo=repo, now=later)
    assert repo.payload["analysed_at"] == 1000.5
    assert repo.payload["simple_embed"] == ob.embed_to_doc(mirror)        # never rewritten
    assert repo.payload["embed"] == ob.embed_to_doc(full)
    assert repo.payload["full_pending"] is False
    assert repo.payload["full_ready_at"] == later.isoformat()


def test_fill_full_returns_the_repository_refusal():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, _mirror = _embeds()
    assert ob.fill_full("E1", (full, None, PLAN), repo=repo, now=NOW) is False


def test_fill_alert_is_unchanged_for_the_switch_off_path():
    repo = MergingRepo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo, now=NOW)
    full, mirror = _embeds()
    ob.fill_alert("E1", (full, "/c/a.png", PLAN, mirror), repo=repo, now=NOW)
    assert "full_pending" not in repo.payload


# --- EarlySink ---------------------------------------------------------------------

SIMPLE = "simple-embed"
FULL_ALERT = ("full-embed", "chart.png", PLAN, SIMPLE)


@pytest.fixture
def outbox(monkeypatch):
    calls = {"simple": [], "full": [], "result": True, "exc": None}

    def fill_simple(event_id, simple_embed, *, repo=None, now=None):
        if calls["exc"]:
            raise calls["exc"]
        calls["simple"].append((event_id, simple_embed))
        return calls["result"]

    def fill_full(event_id, alert, *, stages=None, repo=None, now=None):
        if calls["exc"]:
            raise calls["exc"]
        calls["full"].append((event_id, alert, stages))
        return calls["result"]

    monkeypatch.setattr(ob, "fill_simple", fill_simple)
    monkeypatch.setattr(ob, "fill_full", fill_full)
    return calls


def test_the_simple_fill_records_a_chartless_entry_and_wakes(outbox):
    wakes = []
    sink = EarlySink("42", wake=lambda: wakes.append(1))
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    assert outbox["simple"] == [("ev-1", SIMPLE)]
    assert sink.posted == [(None, None, PLAN, SIMPLE)] and wakes == [1]


def test_the_full_fill_replaces_its_own_slot_and_passes_the_stages(outbox):
    other = SimpleNamespace(plan_id="plan-xyz", ticker="MSFT")
    sink = EarlySink("42", wake=None)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    sink.fill_simple("ev-2", "simple-2", other)
    sink.fill_full("ev-1", FULL_ALERT, {"render_s": 3.0})
    assert sink.posted == [FULL_ALERT, (None, None, other, "simple-2")]
    assert outbox["full"] == [("ev-1", FULL_ALERT, {"render_s": 3.0})]


def test_a_full_fill_for_an_unseen_event_is_appended(outbox):
    sink = EarlySink("42", wake=None)
    sink.fill_full("ev-9", FULL_ALERT)
    assert sink.posted == [FULL_ALERT] and outbox["full"] == [("ev-9", FULL_ALERT, None)]


def test_a_simple_fill_on_a_claimed_row_only_logs(outbox, caplog):
    outbox["result"] = False
    sink = EarlySink("42", wake=None)
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill_simple("ev-1", SIMPLE, PLAN)
    assert sink.posted == [(None, None, PLAN, SIMPLE)]
    assert "already claimed or delivered" in caplog.text


def test_a_full_fill_on_a_row_no_longer_pending_only_logs(outbox, caplog):
    sink = EarlySink("42", wake=None)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    outbox["result"] = False
    with caplog.at_level(logging.WARNING, logger=early_post.log.name):
        sink.fill_full("ev-1", FULL_ALERT)
    assert sink.posted == [FULL_ALERT] and "no longer waits for its full part" in caplog.text


@pytest.mark.parametrize("method,args", [("fill_simple", ("ev-1", SIMPLE, PLAN)),
                                         ("fill_full", ("ev-1", FULL_ALERT))])
def test_a_storage_error_halts_without_carrying_an_alert(outbox, method, args):
    outbox["exc"] = _db_error()
    sink = EarlySink("42", wake=None)
    with pytest.raises(StoreWriteHalt) as info:
        getattr(sink, method)(*args)
    assert info.value.alerts == [] and "ev-1" in str(info.value)
    assert len(sink.posted) == 1                   # counted once, as `fill` does


@pytest.mark.parametrize("method,args", [("fill_simple", ("ev-1", SIMPLE, PLAN)),
                                         ("fill_full", ("ev-1", FULL_ALERT))])
def test_a_non_halting_error_propagates_unchanged(outbox, method, args):
    outbox["exc"] = ValueError("bad embed")
    with pytest.raises(ValueError, match="bad embed"):
        getattr(EarlySink("42", wake=None), method)(*args)


def test_a_failing_wake_is_swallowed_for_both_fills(outbox):
    def wake():
        raise RuntimeError("loop closed")
    sink = EarlySink("42", wake=wake)
    sink.fill_simple("ev-1", SIMPLE, PLAN)
    sink.fill_full("ev-1", FULL_ALERT)
    assert sink.posted == [FULL_ALERT]
