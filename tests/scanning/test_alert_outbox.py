"""v263: the notify_queue `alert` kind -- its payload validator (V263-3) and the
two-phase stub/fill outbox with the PushEmbed round trip (V263-3b). No database."""
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot.core import presentation as ui
from swingbot.core.infra import lifecycle_events as le
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import alert_outbox as ob

NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _payload(**over):
    base = dict(plan_id="plan-abc", ticker="AAPL", occurred_at=NOW.isoformat(),
                analysed_at=1000.5, embed=None, simple_embed=None, chart_path=None)
    return {**base, **over}


def test_alert_is_appended_to_the_kinds():
    assert le.KINDS == ("trade_closed", "plan_transition", "market_shock", "bear_regime",
                        "intraday_trend", "alert")


def test_a_stub_and_a_filled_payload_are_valid():
    le.validate_payload("alert", _payload())
    le.validate_payload("alert", _payload(analysed_at=None, embed={"title": "x"},
                                          simple_embed={"title": "y"}, chart_path="/c/a.png"))
    le.validate_payload("alert", _payload(analysed_at=1000))


@pytest.mark.parametrize("over", [
    {"plan_id": ""}, {"plan_id": None}, {"ticker": ""}, {"ticker": 5},
    {"analysed_at": True}, {"analysed_at": "1000"}, {"analysed_at": float("nan")},
    {"analysed_at": float("inf")}, {"embed": "x"}, {"embed": []}, {"simple_embed": 3},
    {"chart_path": 7},
])
def test_a_malformed_alert_payload_is_rejected(over):
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", _payload(**over))


@pytest.mark.parametrize("stamp", ["2026-12-03T15:00:00", "not a time", None])
def test_an_alert_needs_an_aware_occurred_at(stamp):
    with pytest.raises(ValueError, match="invalid_transition_time"):
        le.validate_payload("alert", _payload(occurred_at=stamp))


def test_a_payload_missing_a_key_is_rejected():
    payload = _payload()
    del payload["plan_id"]
    with pytest.raises(ValueError, match="invalid_alert_payload"):
        le.validate_payload("alert", payload)


def test_a_whole_alert_event_validates_through_make_event():
    event = le.make_event(transition_id="plan-abc", kind="alert", target_channel_id="42",
                          occurred_at=NOW.isoformat(), payload=_payload())
    assert event["event_id"] == le._identity("plan-abc", "alert")
    assert event["blocked"] is False


def test_the_existing_kinds_still_validate_their_own_shapes():
    with pytest.raises(ValueError, match="incomplete_payload"):
        le.validate_payload("plan_transition", _payload())


PLAN = SimpleNamespace(plan_id="plan-abc", ticker="AAPL")


class Repo:
    def __init__(self, fill_result=True):
        self.enqueued, self.fills, self.fill_result = [], [], fill_result

    def enqueue(self, event):
        self.enqueued.append(event)

    def fill_payload(self, event_id, updates, *, now):
        self.fills.append((event_id, updates, now))
        return self.fill_result


def test_the_outbox_constants():
    assert ob.ALERT_KIND == "alert" and ob.ALERT_STUB_HOLD_S == 120


def test_the_stub_is_held_for_120_seconds_with_empty_render_fields():
    repo = Repo()
    event_id = ob.stub_alert(PLAN, analysed_at=1000.5, channel_id="42", repo=repo, now=NOW)
    [event] = repo.enqueued
    assert event_id == event["event_id"] == le._identity("plan-abc", "alert")
    assert (event["kind"], event["transition_id"], event["target_channel_id"]) == ("alert", "plan-abc", "42")
    assert event["queued_at"] == NOW.isoformat()
    assert event["next_attempt_at"] == (NOW + timedelta(seconds=120)).isoformat()
    assert event["payload"] == _payload()
    assert event["blocked"] is False


def test_an_integer_stamp_is_stored_as_a_float():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=1000, channel_id="42", repo=repo, now=NOW)
    stamp = repo.enqueued[0]["payload"]["analysed_at"]
    assert stamp == 1000.0 and isinstance(stamp, float)


def test_a_missing_channel_is_queued_blocked_not_dropped():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id=None, repo=repo, now=NOW)
    [event] = repo.enqueued
    assert event["blocked"] is True and event["last_error"] == "destination_unresolved"
    assert event["payload"]["analysed_at"] is None


def test_the_same_plan_always_maps_to_the_same_row():
    repo = Repo()
    first = ob.stub_alert(PLAN, analysed_at=1.0, channel_id="42", repo=repo, now=NOW)
    second = ob.stub_alert(PLAN, analysed_at=1.0, channel_id="42", repo=repo, now=NOW)
    assert first == second


def test_the_default_clock_is_aware_utc():
    repo = Repo()
    ob.stub_alert(PLAN, analysed_at=None, channel_id="42", repo=repo)
    assert datetime.fromisoformat(repo.enqueued[0]["queued_at"]).tzinfo is not None


def test_fill_stores_both_embeds_and_the_chart_and_returns_the_repo_answer():
    repo = Repo()
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    mirror = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4")
    assert ob.fill_alert("E1", (full, "/charts/a.png", PLAN, mirror), repo=repo, now=NOW) is True
    [(event_id, updates, now)] = repo.fills
    assert (event_id, now) == ("E1", NOW)
    assert updates == {"embed": ob.embed_to_doc(full), "simple_embed": ob.embed_to_doc(mirror),
                       "chart_path": "/charts/a.png"}


def test_a_three_tuple_and_an_empty_chart_path_fill_nones():
    repo = Repo(fill_result=False)
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    assert ob.fill_alert("E1", (full, "", PLAN), repo=repo, now=NOW) is False
    updates = repo.fills[0][1]
    assert updates["simple_embed"] is None and updates["chart_path"] is None


def test_a_filled_payload_passes_the_validator():
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
    le.validate_payload("alert", _payload(embed=ob.embed_to_doc(full), chart_path="/c/a.png"))


def test_a_push_embed_round_trips_with_its_extras():
    full = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4 ⭐")
    full.entry_price = 101.5
    full.add_field(name="Entry", value="101.50")
    doc = ob.embed_to_doc(full)
    json.dumps(doc)                                    # storable as JSON
    back = ob.embed_from_doc(doc)
    assert isinstance(back, ui.PushEmbed)
    assert back.to_dict() == full.to_dict()
    assert (back.push_text, back.kind, back.direction, back.entry_price) == (
        full.push_text, Kind.SETUP_ALERT, "bullish", 101.5)
    assert ui.push_kwargs(back)["content"] == ui.push_kwargs(full)["content"]


def test_a_plain_embed_round_trips_with_empty_extras():
    plain = discord.Embed(title="t", description="d")
    back = ob.embed_from_doc(ob.embed_to_doc(plain))
    assert back.to_dict() == plain.to_dict()
    assert (back.push_text, back.kind, back.direction, back.entry_price) == (None, None, None, None)


def test_none_and_an_unknown_kind_name_are_tolerated():
    assert ob.embed_to_doc(None) is None and ob.embed_from_doc(None) is None
    doc = ob.embed_to_doc(ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish"))
    doc["swingbot_push"]["kind"] = "RETIRED_KIND"
    assert ob.embed_from_doc(doc).kind is None


def test_embed_from_doc_does_not_mutate_its_input():
    doc = ob.embed_to_doc(ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish"))
    before = json.dumps(doc, sort_keys=True)
    ob.embed_from_doc(doc)
    assert json.dumps(doc, sort_keys=True) == before
