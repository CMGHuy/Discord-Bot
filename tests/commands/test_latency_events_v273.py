"""v273: alert.simple_posted, the alert.posted stage fields and the clamped flag
(spec § Telemetry). No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events

PLAN = SimpleNamespace(plan_id="v273-p1", ticker="AAPL", horizon_key="2w", direction="bullish")
NULL_STAGES = {"render_queue_s": None, "render_s": None, "render_pickle_s": None,
               "embed_s": None, "simple_to_full_s": None}


@pytest.fixture(autouse=True)
def clean_registry(monkeypatch):
    monkeypatch.setattr(scan_events, "_analysed", OrderedDict())


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture
def at_1010(monkeypatch):
    monkeypatch.setattr(alerts, "time", SimpleNamespace(time=lambda: 1010.0))
    monkeypatch.setattr(scan_events, "seconds_since_scan_start", lambda now=None: 95.0)


# --- catalogue ---------------------------------------------------------------------

def test_the_simple_posted_row_is_catalogued():
    assert event_catalogue.CATALOGUE["alert.simple_posted"] == frozenset(
        {"ticker", "horizon", "direction", "simple_signal_to_post_s", "clamped"})


def test_alert_posted_requires_the_stage_fields_and_clamped():
    required = event_catalogue.CATALOGUE["alert.posted"]
    assert set(alerts.POSTED_STAGE_KEYS) | {"clamped"} <= required
    assert alerts.POSTED_STAGE_KEYS == ("render_queue_s", "render_s", "render_pickle_s",
                                        "embed_s", "simple_to_full_s")


# --- the signal clock ----------------------------------------------------------------

def test_the_clock_reads_the_passed_stamp(at_1010):
    assert alerts._signal_clock(PLAN, 1000.0) == (10.0, False)


def test_the_clock_falls_back_to_the_registry(at_1010):
    scan_events.note_analysed("v273-p1", 1004.25)
    assert alerts._signal_clock(PLAN, None) == (5.75, False)


def test_no_stamp_is_null_and_not_clamped(at_1010):
    assert alerts._signal_clock(PLAN, None) == (None, False)


def test_a_stepped_back_clock_clamps_to_zero_and_says_so(at_1010):
    assert alerts._signal_clock(PLAN, 1020.0) == (0.0, True)


def test_the_old_helper_still_returns_the_seconds_only(at_1010):
    assert alerts._signal_to_post_s(PLAN, 1020.0) == 0.0
    assert alerts._signal_to_post_s(PLAN, 1000.0) == 10.0


# --- alert.posted --------------------------------------------------------------------

def test_without_stages_every_stage_field_is_null(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w", "direction": "bullish",
                                         "signal_to_post_s": 10.0, "scan_start_to_post_s": 95.0,
                                         "clamped": False, **NULL_STAGES})]


def test_the_stages_fill_their_fields_and_missing_ones_stay_null(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0,
                              stages={"render_s": 4.5, "embed_s": 0.25, "simple_to_full_s": 18.0})
    fields = emitted[0][1]
    assert (fields["render_s"], fields["embed_s"], fields["simple_to_full_s"]) == (4.5, 0.25, 18.0)
    assert fields["render_queue_s"] is None and fields["render_pickle_s"] is None


def test_other_stage_keys_ride_along_as_extras(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0,
                              stages={"fallback": True, "level_mismatch": False})
    fields = emitted[0][1]
    assert fields["fallback"] is True and fields["level_mismatch"] is False


def test_an_extra_never_overrides_a_base_field(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0, stages={"ticker": "MSFT", "clamped": True})
    assert emitted[0][1]["ticker"] == "AAPL" and emitted[0][1]["clamped"] is False


def test_a_future_stamp_sets_clamped_on_alert_posted(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1020.0)
    assert emitted[0][1]["signal_to_post_s"] == 0.0 and emitted[0][1]["clamped"] is True


def test_a_plan_less_full_alert_emits_nothing(emitted, at_1010):
    alerts._emit_alert_posted(None, analysed_at=1000.0, stages={"render_s": 1.0})
    assert emitted == []


# --- alert.simple_posted -------------------------------------------------------------

def test_the_simple_post_emits_its_own_clock(emitted, at_1010):
    alerts._emit_simple_posted(PLAN, analysed_at=1003.5)
    assert emitted == [("alert.simple_posted", {"ticker": "AAPL", "horizon": "2w",
                                                "direction": "bullish",
                                                "simple_signal_to_post_s": 6.5,
                                                "clamped": False})]


def test_the_simple_post_uses_the_registry_and_clamps(emitted, at_1010):
    scan_events.note_analysed("v273-p1", 1012.0)
    alerts._emit_simple_posted(PLAN, analysed_at=None)
    assert emitted[0][1]["simple_signal_to_post_s"] == 0.0 and emitted[0][1]["clamped"] is True


def test_the_simple_post_with_no_stamp_is_null(emitted, at_1010):
    alerts._emit_simple_posted(PLAN, analysed_at=None)
    assert emitted[0][1]["simple_signal_to_post_s"] is None and emitted[0][1]["clamped"] is False


def test_a_plan_less_simple_post_emits_nothing(emitted, at_1010):
    alerts._emit_simple_posted(None, analysed_at=1000.0)
    assert emitted == []


# --- stages through _post_alert and _deliver_alert -----------------------------------

class _Channel:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(id=1)


class _View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id, self.message = plan_id, None


@pytest.fixture
def quiet_post(monkeypatch):
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed})
    monkeypatch.setattr(alerts, "log_posted", lambda *a, **k: None)


def test_post_alert_hands_the_stages_to_the_event(emitted, at_1010, quiet_post):
    asyncio.run(alerts._post_alert(_Channel(), "EMBED", None, PLAN, True, _View,
                                   analysed_at=1000.0, stages={"render_s": 2.0}))
    assert emitted[0][0] == "alert.posted" and emitted[0][1]["render_s"] == 2.0


def test_post_alert_without_stages_is_unchanged(emitted, at_1010, quiet_post):
    asyncio.run(alerts._post_alert(_Channel(), "EMBED", None, PLAN, False, _View,
                                   analysed_at=1000.0))
    assert {key: emitted[0][1][key] for key in NULL_STAGES} == NULL_STAGES


def test_post_alert_without_stages_calls_the_emitter_with_no_stages_keyword(
        monkeypatch, quiet_post):
    calls = []
    monkeypatch.setattr(alerts, "_emit_alert_posted",
                        lambda plan, analysed_at=None, acked_at=None: calls.append((plan, analysed_at)))
    asyncio.run(alerts._post_alert(_Channel(), "EMBED", None, PLAN, False, _View,
                                   analysed_at=1000.0))
    assert calls == [(PLAN, 1000.0)]


def test_deliver_alert_passes_the_stages_to_the_post(monkeypatch):
    seen = {}

    async def post(send_to, embed, chart_path, plan, mirrored, view_cls, **kwargs):
        seen.update(kwargs)
        return SimpleNamespace(id=5)

    async def no_mirror(simple_channel, simple_embed, plan):
        return False

    monkeypatch.setattr(alerts, "_post_alert", post)
    monkeypatch.setattr(alerts, "_mirror", no_mirror)
    monkeypatch.setattr(alerts, "_destination", lambda *a: "DEST")
    msg = asyncio.run(alerts._deliver_alert(
        "DEST", ("EMBED", None, PLAN, None), simple_channel=None, firehose_channel=None,
        firehose_id="", route_by_confidence=False, apply_cooldown=False,
        analysed_at=1000.0, mirror_landed=True, stages={"embed_s": 0.5}))
    assert msg.id == 5
    assert seen["stages"] == {"embed_s": 0.5} and seen["analysed_at"] == 1000.0
