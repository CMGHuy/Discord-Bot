"""v263: the precise alert clock (frame analysed -> Discord ack), the scan-start
field, the analysed-at registry, and `source` on exit.detected.

No pytest-asyncio in this repo -- coroutines are driven with asyncio.run()."""
import asyncio
import threading
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts, loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.scanning import scan_events

PLAN = SimpleNamespace(plan_id="v263-p1", ticker="AAPL", horizon_key="2w", direction="bullish")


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


# --- catalogue ---------------------------------------------------------------

def test_the_new_rows_are_catalogued():
    cat = event_catalogue.CATALOGUE
    assert cat["alert.suppressed"] == frozenset({"ticker", "by_ticker", "score", "by_score"})
    assert cat["stream.down"] == frozenset({"reason", "symbols"})
    assert cat["stream.up"] == frozenset({"down_s", "symbols"})
    assert {"signal_to_post_s", "scan_start_to_post_s"} <= cat["alert.posted"]
    assert "source" in cat["exit.detected"]
    assert event_catalogue.EXIT_SOURCES == ("poll", "stream")


def test_a_suppression_with_scores_has_no_problem():
    fields = {"ticker": "MSFT", "by_ticker": "AAPL", "score": 61.0, "by_score": 74.5}
    assert event_catalogue.problem("alert.suppressed", fields) is None


# --- analysed-at registry ----------------------------------------------------

def test_a_noted_stamp_reads_back_and_an_unknown_id_is_none():
    scan_events.note_analysed("p1", 1000.5)
    assert scan_events.analysed_at("p1") == 1000.5
    assert scan_events.analysed_at("p1") == 1000.5          # the read does not consume it
    assert scan_events.analysed_at("nope") is None
    assert scan_events.analysed_at("") is None
    assert scan_events.analysed_at(None) is None


def test_an_empty_id_or_missing_stamp_is_ignored():
    scan_events.note_analysed("", 1.0)
    scan_events.note_analysed("p2", None)
    assert len(scan_events._analysed) == 0


def test_the_registry_keeps_the_newest_500():
    for n in range(501):
        scan_events.note_analysed(f"p{n}", float(n))
    assert len(scan_events._analysed) == scan_events._ANALYSED_MAX == 500
    assert scan_events.analysed_at("p0") is None
    assert scan_events.analysed_at("p1") == 1.0 and scan_events.analysed_at("p500") == 500.0


def test_renoting_refreshes_the_entry_so_it_is_not_the_next_evicted():
    for n in range(500):
        scan_events.note_analysed(f"p{n}", float(n))
    scan_events.note_analysed("p0", 7.0)
    scan_events.note_analysed("p-new", 9.0)
    assert scan_events.analysed_at("p0") == 7.0
    assert scan_events.analysed_at("p1") is None


def test_concurrent_writers_never_exceed_the_bound():
    def write(base):
        for n in range(300):
            scan_events.note_analysed(f"{base}-{n}", float(n))

    threads = [threading.Thread(target=write, args=(f"t{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(scan_events._analysed) == 500


# --- alert.posted --------------------------------------------------------------

def test_the_explicit_stamp_gives_signal_to_post(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert emitted == [("alert.posted", {"ticker": "AAPL", "horizon": "2w", "direction": "bullish",
                                         "signal_to_post_s": 10.0, "scan_start_to_post_s": 95.0,
                                         "clamped": False, "render_queue_s": None,
                                         "render_s": None, "render_pickle_s": None,
                                         "embed_s": None, "simple_to_full_s": None})]


def test_without_an_argument_the_registry_stamp_is_used(emitted, at_1010):
    scan_events.note_analysed("v263-p1", 1004.25)
    alerts._emit_alert_posted(PLAN)
    assert emitted[0][1]["signal_to_post_s"] == 5.75


def test_the_argument_wins_over_the_registry(emitted, at_1010):
    scan_events.note_analysed("v263-p1", 900.0)
    alerts._emit_alert_posted(PLAN, analysed_at=1008.0)
    assert emitted[0][1]["signal_to_post_s"] == 2.0


def test_no_stamp_anywhere_is_null_not_the_scan_start_value(emitted, at_1010):
    alerts._emit_alert_posted(PLAN)
    assert emitted[0][1]["signal_to_post_s"] is None
    assert emitted[0][1]["scan_start_to_post_s"] == 95.0


def test_a_stamp_in_the_future_clamps_to_zero(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1020.0)
    assert emitted[0][1]["signal_to_post_s"] == 0.0


def test_the_value_is_rounded_to_milliseconds(emitted, at_1010):
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0 - 1 / 3)
    assert emitted[0][1]["signal_to_post_s"] == 10.333


def test_a_plan_less_alert_still_emits_nothing(emitted, at_1010):
    alerts._emit_alert_posted(None, analysed_at=1000.0)
    assert emitted == []


# --- exit.detected source --------------------------------------------------------

def test_the_default_source_is_poll_with_a_null_touch(emitted):
    loops._emit_exits("AAPL", [{"status": "loss"}])
    assert emitted == [("exit.detected", {"ticker": "AAPL", "kind": "stop",
                                          "touch_to_detect_s": None, "source": "poll"})]


def test_a_stream_exit_carries_its_touch_latency(emitted):
    loops._emit_exits("NVDA", [{"status": "win"}], source="stream", touch_to_detect_s=1.25)
    assert emitted == [("exit.detected", {"ticker": "NVDA", "kind": "target",
                                          "touch_to_detect_s": 1.25, "source": "stream"})]


def test_an_unknown_source_raises_before_any_emit(emitted):
    with pytest.raises(ValueError, match="unknown exit source"):
        loops._emit_exits("AAPL", [{"status": "loss"}], source="websocket")
    assert emitted == []


def test_the_position_monitor_still_reports_poll(emitted, monkeypatch):
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda ticker, live: [{"id": "t1", "status": "loss"}])
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout", lambda ticker, live: [])
    asyncio.run(loops._check_open_ticker("AAPL", 100.0))
    assert [f["source"] for _, f in emitted] == ["poll"]
