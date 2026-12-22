"""v276 V276-45: the rollout step-1 event-stream check (spec § Rollout 1)."""
from __future__ import annotations

import importlib.util
import io
import json
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jsonschema
import pytest
from sqlalchemy.dialects import postgresql

from swingbot import config
from swingbot.commands.scanning import kafka_envelope
from swingbot.core.infra import plan_events

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("plan_events_check",
                                               ROOT / "scripts/reports/plan_events_check.py")
chk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chk)

Q = "2026-12-21T15:00:{:02d}+00:00"


def row(eid, kind="plan_transition", plan="p-1", *, published=True, n=0, **payload):
    out = {"event_id": eid, "kind": kind, "queued_at": Q.format(n),
           "payload": {"plan_id": plan, **payload}}
    if published:
        out["event_published_at"] = Q.format(n + 1)
    return out


def stub(eid, plan="p-2"):
    return row(eid, "alert", plan, published=False, ticker="AAPL", analysed_at=1.0,
               embed=None, simple_embed=None, chart_path=None)


def rec(eid, doc_id=None, type_="PlanEnded", header=True):
    return {"event_id": eid if header else None, "key": "p-1",
            "doc": {"event_id": doc_id or eid, "type": type_}}


def test_coverage_names_every_class_and_counts_duplicates_without_failing():
    rows = [row("E1"), stub("E2"), row("E3", published=False), row("E4"),
            row("E5", "trade_closed", None), row("E6")]
    records = [rec("E1"), rec("E1"), rec("E9"), rec("E6", doc_id="E6x")]
    out = chk.distinct_coverage(rows, records, skipped={"E5": "trade_without_plan"})
    assert out == {"rows": 6, "covered": 2, "duplicates": {"E1": 2},
                   "waiting_fill": ["E2"], "unpublished": ["E3"],
                   "skipped": {"E5": "trade_without_plan"}, "missing": ["E4"],
                   "unexpected": ["E9"], "header_mismatch": ["E6"], "bad_type": [],
                   "ok": False}


def test_coverage_is_ok_when_rows_are_covered_skipped_or_waiting():
    rows = [row("E1"), stub("E2"), row("E3", "trade_closed", None)]
    out = chk.distinct_coverage(rows, [rec("E1"), rec("E1")], skipped={"E3": "x"})
    assert out["ok"] is True and out["duplicates"] == {"E1": 2}
    assert chk.distinct_coverage([], [])["ok"] is True


def test_a_record_without_header_or_with_an_unknown_type_fails():
    rows = [row("E1"), row("E2")]
    records = [rec("E1", header=False), rec("E2", type_="PlanFilled"),
               {"event_id": "E3", "key": "k", "doc": None}]
    out = chk.distinct_coverage(rows, records)
    assert out["covered"] == 2 and out["header_mismatch"] == ["E1"]
    assert out["bad_type"] == ["E2", "E3"] and out["unexpected"] == ["E3"]
    assert out["ok"] is False


def _plan(pid, status="ACTIVE", **kw):
    base = {"plan_id": pid, "status": status, "ticker": "AAPL", "direction": "bullish",
            "entry": 187.5, "stop": 182.0, "last_event_id": "E7"}
    return {**base, **kw}


def _state(pid, status="OPEN", created=True, **kw):
    base = {"plan_id": pid, "ticker": "AAPL", "direction": "bullish", "entry": 187.5,
            "stop": 182.0, "status": status, "last_event_id": "E7",
            "created_at": "2026-12-21T15:00:00+00:00" if created else None}
    return {**base, **kw}


def test_state_mismatches_names_each_disagreement_in_order():
    states = {"ok": _state("ok"), "st": _state("st"), "le": _state("le", last_event_id="E6"),
              "fx": _state("fx", entry=187.6, ticker="MSFT"),
              "un": _state("un", "CANCELLED", created=False, ticker=None, entry=None),
              "odd": _state("odd")}

    def fetch(pid):
        if pid == "err":
            raise ConnectionError("down")
        return states.get(pid)

    plans = [_plan("ok"), {"plan_id": "gone", "status": None}, _plan("err"), _plan("none"),
             _plan("st", "CLOSED"), _plan("le"), _plan("fx"), _plan("un", "CANCELLED"),
             _plan("odd", "WEIRD")]
    assert chk.state_mismatches(plans, fetch) == [
        "gone: not in postgres", "err: state endpoint error ConnectionError",
        "none: no state", "st: status OPEN != postgres CLOSED",
        "le: last_event_id E6 != E7", "fx: ticker MSFT != AAPL", "fx: entry 187.6 != 187.5",
        "odd: unknown postgres status WEIRD"]


@pytest.mark.parametrize("status", ["PENDING", "ACTIVE", "PARTIAL"])
def test_open_postgres_statuses_mean_OPEN(status):
    assert chk.state_mismatches([_plan("p", status)], lambda pid: _state("p")) == []


def test_plan_facts_take_the_last_row_that_has_an_event():
    rows = [row("E1", "alert", "p-1", ticker="AAPL"), row("E2", n=2),
            row("E3", "market_shock", None, n=3), row("E4", "trade_closed", "p-1", n=4),
            row("E5", plan="p-2", n=5), row("E6", "trade_closed", None, n=6)]
    plans = {"p-1": SimpleNamespace(status="CLOSED", ticker="AAPL", direction="bullish",
                                    entry_price=None, trigger_price=187.5, stop_loss=182)}
    out = chk.plan_facts(rows, {"E1", "E2", "E5", "E6"}, plans.get)
    assert out == [{"plan_id": "p-1", "status": "CLOSED", "ticker": "AAPL",
                    "direction": "bullish", "entry": 187.5, "stop": 182.0,
                    "last_event_id": "E2"},
                   {"plan_id": "p-2", "status": None}]


def test_skip_reasons_replays_the_mapping_only_where_an_event_is_absent(monkeypatch):
    seen, loaded = [], []

    def to_plan_event(r, plan=None):
        seen.append((r["event_id"], plan))
        if r["event_id"] == "E1":
            raise ValueError("plan_missing")
        return {"event_id": r["event_id"]}

    monkeypatch.setattr(chk.plan_events, "to_plan_event", to_plan_event)
    rows = [row("E1", "alert", "p-9", ticker="X", embed={"t": 1}), row("E2"), row("E3"),
            row("E4", published=False), stub("E5")]
    out = chk.skip_reasons(rows, {"E3"}, lambda pid: loaded.append(pid))
    assert out == {"E1": "plan_missing"}
    assert seen == [("E1", None), ("E2", None)] and loaded == ["p-9"]


def test_the_status_kinds_and_types_come_from_plan_events():
    assert chk.plan_events is plan_events
    assert set(plan_events.STATUS_KINDS) == {"market_shock", "bear_regime", "intraday_trend"}


def test_a_record_with_no_id_at_all_is_reported_by_its_key():
    records = [{"event_id": None, "key": "p-1", "doc": None},
               {"event_id": None, "key": "p-2", "doc": {"type": "PlanEnded"}}]
    out = chk.distinct_coverage([], records)
    assert out["bad_type"] == ["key:p-1"] and out["header_mismatch"] == ["key:p-2"]
    assert out["unexpected"] == [] and out["duplicates"] == {} and out["ok"] is False


def test_a_created_state_with_a_null_price_is_a_mismatch_not_a_crash():
    got = chk.state_mismatches([_plan("p")], lambda pid: _state("p", stop=None))
    assert got == ["p: stop None != 182.0"]


@pytest.mark.parametrize("field", ["entry", "stop"])
@pytest.mark.parametrize("side", ["state", "postgres"])
def test_a_nan_price_on_either_side_is_a_mismatch(field, side):
    nan = {field: float("nan")}
    plan = _plan("p", **(nan if side == "postgres" else {}))
    state = _state("p", **(nan if side == "state" else {}))
    got = chk.state_mismatches([plan], lambda pid: state)
    assert got == [f"p: {field} {state[field]} != {plan[field]}"]


def test_a_schema_refusal_is_reported_as_schema(monkeypatch):
    def to_plan_event(r, plan=None):
        raise jsonschema.ValidationError("closed data object")

    monkeypatch.setattr(chk.plan_events, "to_plan_event", to_plan_event)
    assert chk.skip_reasons([row("E1")], set(), lambda pid: None) == {"E1": "schema"}


SINCE = datetime(2026, 12, 21, 14, 0, tzinfo=timezone.utc)


class Msg:
    def __init__(self, partition, offset, eid, doc, err=None):
        self._p, self._o, self._eid, self._doc, self._err = partition, offset, eid, doc, err

    def error(self):
        return self._err

    def partition(self):
        return self._p

    def offset(self):
        return self._o

    def key(self):
        return b"p-1"

    def value(self):
        return self._doc if isinstance(self._doc, bytes) else json.dumps(self._doc).encode()

    def headers(self):
        return [("event_id", self._eid.encode())]


class FakeConsumer:
    topic_error, partition_errors, partitions = None, {}, (0, 1)

    def __init__(self, conf, messages, offsets):
        self.conf, self.messages, self.offsets = conf, list(messages), offsets
        self.assigned, self.closed, self.subscribed = None, False, False

    def list_topics(self, topic, timeout):
        meta = SimpleNamespace(error=self.topic_error, partitions=dict.fromkeys(self.partitions))
        return SimpleNamespace(topics={topic: meta})

    def offsets_for_times(self, tps, timeout):
        self.asked = [(tp.partition, tp.offset) for tp in tps]
        return [SimpleNamespace(partition=tp.partition, offset=self.offsets[tp.partition],
                                error=self.partition_errors.get(tp.partition)) for tp in tps]

    def get_watermark_offsets(self, tp, timeout):
        return (0, 7)

    def assign(self, tps):
        self.assigned = [(tp.partition, tp.offset) for tp in tps]

    def subscribe(self, topics):
        self.subscribed = True

    def poll(self, timeout):
        return self.messages.pop(0) if self.messages else None

    def close(self):
        self.closed = True


def test_read_records_seeks_by_time_and_stops_at_the_high_watermark():
    made = []

    def factory(conf):
        made.append(FakeConsumer(conf, [Msg(0, 5, "E1", {"event_id": "E1"}), None,
                                        Msg(0, 6, "E2", b"{broken")], {0: 5, 1: -1}))
        return made[0]

    out = chk.read_records("kafka:9092", SINCE, factory=factory)
    consumer = made[0]
    assert out == [{"event_id": "E1", "key": "p-1", "doc": {"event_id": "E1"}},
                   {"event_id": "E2", "key": "p-1", "doc": None}]
    assert consumer.conf["enable.auto.commit"] is False
    assert consumer.conf["group.id"].startswith("plan-events-check-")
    assert consumer.conf["bootstrap.servers"] == "kafka:9092"
    since_ms = int(SINCE.timestamp() * 1000)
    assert consumer.asked == [(0, since_ms), (1, since_ms)]
    assert consumer.assigned == [(0, 5)] and not consumer.subscribed and consumer.closed


def test_read_records_raises_when_a_partition_never_catches_up():
    holder = []

    def factory(conf):
        holder.append(FakeConsumer(conf, [], {0: 0, 1: 0}))
        return holder[0]

    with pytest.raises(TimeoutError, match="plan-events read incomplete"):
        chk.read_records("kafka:9092", SINCE, factory=factory, deadline_s=0.0)
    assert holder[0].closed


def test_a_kafka_error_message_raises():
    def factory(conf):
        return FakeConsumer(conf, [Msg(0, 0, "E1", {}, err="broker down")], {0: 0, 1: -1})

    with pytest.raises(RuntimeError, match="kafka error broker down"):
        chk.read_records("kafka:9092", SINCE, factory=factory)


def test_rows_statement_reads_the_window_in_queue_order():
    sql = str(chk._rows_statement(SINCE, SINCE + timedelta(hours=7)).compile(
        dialect=postgresql.dialect()))
    assert "manual_close_notify.queued_at >=" in sql and "manual_close_notify.queued_at <" in sql
    assert "ORDER BY manual_close_notify.queued_at, manual_close_notify.event_id" in sql


def test_fetch_state_reads_json_and_maps_404_to_none(monkeypatch):
    seen = []

    def urlopen(url, timeout):
        seen.append((url, timeout))
        if "missing" in url:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return io.BytesIO(b'{"plan_id": "p/1", "status": "OPEN"}')

    monkeypatch.setattr(chk.urllib.request, "urlopen", urlopen)
    assert chk.fetch_state("http://alert-dispatcher:8080", "p/1")["status"] == "OPEN"
    assert chk.fetch_state("http://alert-dispatcher:8080", "missing") is None
    assert seen[0] == ("http://alert-dispatcher:8080/plans/p%2F1/state", 5)


def test_the_topic_is_the_envelope_constant():
    assert chk.TOPIC == kafka_envelope.TOPIC_PLAN_EVENTS == "plan-events.v1"


def test_main_wires_the_check_and_sets_the_exit_code(monkeypatch, tmp_path, capsys):
    until = SINCE + timedelta(hours=7)
    rows = [row("E1"), row("E2", plan="p-2", n=1)]
    late = {"event_id": "E9", "key": "p-1",
            "doc": {"event_id": "E9", "type": "PlanEnded",
                    "queued_at": (until + timedelta(minutes=1)).isoformat()}}
    records = [{"event_id": e, "key": "p-1",
                "doc": {"event_id": e, "type": "PlanEnded", "queued_at": Q.format(0)}}
               for e in ("E1", "E2")] + [late]
    calls = {}
    monkeypatch.setattr(chk, "load_rows", lambda s, u: calls.setdefault("rows", (s, u)) and rows)
    monkeypatch.setattr(chk, "read_records", lambda b, s: calls.setdefault("kafka", (b, s))
                        and records)
    plan = SimpleNamespace(status="CLOSED", ticker="AAPL", direction="bullish",
                           entry_price=187.5, trigger_price=None, stop_loss=182.0)
    monkeypatch.setattr(chk, "_load_plan", lambda pid: plan)
    states = {"p-1": {"status": "CLOSED", "last_event_id": "E1", "created_at": None},
              "p-2": {"status": "CLOSED", "last_event_id": "E2", "created_at": None}}
    monkeypatch.setattr(chk, "fetch_state", lambda base, pid: states.get(pid))
    out = tmp_path / "check.json"
    argv = ["--since", SINCE.isoformat(), "--until", until.isoformat(),
            "--bootstrap", "kafka:9092", "--json", str(out)]
    assert chk.main(argv) == 0
    assert calls == {"rows": (SINCE, until), "kafka": ("kafka:9092", SINCE)}
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["verdict"] == "PASS" and report["coverage"]["unexpected"] == []
    assert "verdict: PASS" in capsys.readouterr().out
    states["p-2"]["status"] = "OPEN"
    assert chk.main(argv) == 1
    assert "p-2: status OPEN != postgres CLOSED" in capsys.readouterr().out


def test_main_refuses_an_unset_cutoff(monkeypatch):
    monkeypatch.setattr(config, "plan_events_since", lambda: None)
    with pytest.raises(SystemExit) as exc:
        chk.main([])
    assert exc.value.code == 2


def test_what_cannot_be_decoded_or_dated_is_kept_not_crashed():
    for value in (b"[1]", None):
        msg = SimpleNamespace(headers=lambda: None, key=lambda: None, value=lambda v=value: v)
        assert chk._record(msg) == {"event_id": None, "key": "", "doc": None}
    records = [{"doc": None}, {"doc": {}}, {"doc": {"queued_at": "soon"}},
               {"doc": {"queued_at": "2026-12-22T00:00:00"}}]
    assert [r for r in records if chk._in_window(r, SINCE)] == records


@pytest.mark.parametrize("attr, value, message", [
    ("topic_error", "UNKNOWN_TOPIC_OR_PART", "kafka error UNKNOWN_TOPIC_OR_PART"),
    ("partition_errors", {1: "LEADER_NOT_AVAILABLE"}, "kafka error LEADER_NOT_AVAILABLE"),
    ("partitions", (), "topic plan-events.v1 has no partitions"),
])
def test_a_topic_that_cannot_be_read_whole_raises(attr, value, message):
    made = []

    def factory(conf):
        made.append(FakeConsumer(conf, [], {0: -1, 1: -1}))
        setattr(made[0], attr, value)
        return made[0]

    with pytest.raises(RuntimeError, match=message):
        chk.read_records("kafka:9092", SINCE, factory=factory)
    assert made[0].closed and made[0].assigned is None
