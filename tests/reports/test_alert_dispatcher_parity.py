"""v276 V276-43: the step-2 shadow parity verdict (spec § Rollout 2)."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy.dialects import postgresql

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "alert_dispatcher_parity", ROOT / "scripts/reports/alert_dispatcher_parity.py")
rpt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rpt)

OPEN = datetime(2026, 12, 14, 14, 31, tzinfo=timezone.utc)      # Mon 09:31 ET (EST)


def _sent(eid, *, at=OPEN, phase="single", kind="plan_transition", roles=("single",),
          relay_ms=300):
    return {"type": "shadow_sent", "event_id": eid, "kind": kind, "phase": phase,
            "claimed_at": (at - timedelta(milliseconds=relay_ms + 900)).isoformat(),
            "relay_started_at": (at - timedelta(milliseconds=relay_ms)).isoformat(),
            "published_at": at.isoformat(),
            "broker_acked_at": at.isoformat(),
            "posts": [{"role": r, "digest": r[0] * 64} for r in roles]}


def _result(sent, *, kind="delivered", hop_ms=800, digest=None, roles=None):
    at = datetime.fromisoformat(sent["published_at"])
    posts = [{"role": r, "channel_id": "4242", "message_id": str(900 + i),
              "acked_at": (at + timedelta(milliseconds=hop_ms)).isoformat(),
              "digest": digest or r[0] * 64}
             for i, r in enumerate(roles or [p["role"] for p in sent["posts"]])]
    return {"type": "shadow_result", "schema_version": 1, "event_id": sent["event_id"],
            "plan_id": None, "lease_token": "tok", "phase": sent["phase"], "shadow": True,
            "kind": kind, "posts": posts if kind in ("delivered", "partial") else [],
            "handed_off_at": sent["published_at"],
            "completed_at": (at + timedelta(seconds=1)).isoformat(),
            "error": None, "retry_after_s": None, "reason": None}


def _pair(eid, **kw):
    hop = kw.pop("hop_ms", 800)
    sent = _sent(eid, **kw)
    return [sent, _result(sent, hop_ms=hop)]


def _clean_week():
    """Five sessions; day one opens with a burst of five two-post alerts."""
    lines = []
    for i in range(5):
        lines += _pair(f"A{i}", at=OPEN + timedelta(seconds=30 * i), kind="alert",
                       roles=("mirror", "full"))
    for day in range(5):
        lines += _pair(f"T{day}", at=OPEN + timedelta(days=day, hours=1))
    return lines


def _ids(lines):
    return {line["event_id"] for line in lines if line["type"] == "shadow_sent"}


def _report(lines, ids=None):
    return {"parity": rpt.parity(lines, _ids(lines) if ids is None else ids),
            "latency": rpt.latency(lines)}


def test_load_shadow_skips_blank_malformed_and_untyped_lines(tmp_path):
    path = tmp_path / "shadow.jsonl"
    good = _sent("E1")
    path.write_text("\n".join(["", json.dumps(good), "{not json", json.dumps({"x": 1}),
                               json.dumps(_result(good))]) + "\n", encoding="utf-8")
    assert [line["type"] for line in rpt.load_shadow(path)] == ["shadow_sent", "shadow_result"]
    assert rpt.load_shadow(tmp_path / "absent.jsonl") == []


def test_parity_matches_on_roles_and_digests_never_on_channels():
    lines = _clean_week()
    out = rpt.parity(lines, _ids(lines))
    assert out == {"delivered_rows": 10, "matched_rows": 10, "mismatches": [], "dlq": 0}


def test_parity_names_each_failure_and_counts_the_dlq():
    lines = []
    for eid in ("R0", "R1", "R2", "R3", "R4"):
        lines.append(_sent(eid, roles=("mirror", "full"), kind="alert"))
    s = {line["event_id"]: line for line in lines}
    lines += [_result(s["R1"], kind="retryable"), _result(s["R2"], roles=["mirror"]),
              _result(s["R3"], roles=["full", "mirror"]), _result(s["R4"], digest="0" * 64),
              _result(_sent("X9"), kind="rejected")]
    out = rpt.parity(lines, {"R0", "R1", "R2", "R3", "R4", "R5"})
    assert out["matched_rows"] == 0 and out["dlq"] == 1
    assert [(m["event_id"], m["reason"]) for m in out["mismatches"]] == [
        ("R0", "no_result"), ("R1", "result_retryable"), ("R2", "post_count"),
        ("R3", "roles"), ("R4", "digest"), ("R5", "no_shadow_copy")]


def test_parity_pairs_by_phase_and_prefers_the_delivered_result():
    simple = _sent("P1", phase="simple", kind="alert", roles=("mirror",))
    full = _sent("P1", phase="full", kind="alert", roles=("full",), at=OPEN + timedelta(minutes=2))
    lines = [simple, full, _result(simple, kind="expired"), _result(simple), _result(full)]
    assert rpt.parity(lines, {"P1"})["matched_rows"] == 1
    assert rpt.parity(lines[:4], {"P1"})["mismatches"] == [
        {"event_id": "P1", "phase": "full", "reason": "no_result"}]


def test_latency_groups_by_role_with_nearest_rank_percentiles():
    lines = []
    for ms in range(1, 101):
        lines += _pair(f"L{ms}", at=OPEN + timedelta(minutes=10 * ms), hop_ms=ms)
    hop = rpt.latency(lines)["hop_ms"]
    assert hop["single"] == {"n": 100, "p95": 95.0, "p99": 99.0} == hop["overall"]
    assert hop["mirror"] == {"n": 0, "p95": None, "p99": None}


def test_busiest_window_and_relay_cost():
    lines = (_pair("B1", hop_ms=100) + _pair("B2", hop_ms=200, relay_ms=1500)
             + _pair("B3", hop_ms=9000) + _pair("B4", at=OPEN + timedelta(minutes=10), hop_ms=50))
    out = rpt.latency(lines)
    assert out["busiest_5min"] == {"start": OPEN.isoformat(), "n": 3, "p99": 9000.0}
    assert out["relay_ms"] == {"n": 4, "p95": 1500.0}


def test_sessions_and_the_open_burst():
    out = rpt.latency(_clean_week())
    assert out["sessions"] == ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17",
                               "2026-12-18"]
    assert out["burst"] == {"start": OPEN.isoformat(), "alerts": 5}
    late = rpt.latency(_pair("Z", at=OPEN + timedelta(hours=2), kind="alert"))
    assert late["burst"] == {"start": None, "alerts": 0}


def test_verdict_passes_a_clean_week():
    assert rpt.verdict(_report(_clean_week())) == "PASS"


def test_verdict_lists_every_miss():
    lines = _pair("S1", hop_ms=6000, relay_ms=1200) + [_result(_sent("X"), kind="rejected")]
    text = rpt.verdict(_report(lines, {"S1", "S2"}))
    assert text.startswith("FAIL: ")
    for reason in ("1 parity mismatch", "dlq 1", "overall hop p95 6000 ms > 2000",
                   "overall hop p99 6000 ms > 5000", "single hop p95 6000 ms > 2000",
                   "relay p95 1200 ms > 1000", "sessions 1 < 5 (extend the shadow run)",
                   "no open burst of >= 5 alerts in 5 min (extend the shadow run)"):
        assert reason in text
    assert rpt.verdict(_report([], set())).startswith("FAIL: no delivered rows")


def test_delivered_statement_counts_only_posted_rows_in_the_window():
    sql = str(rpt._delivered_statement(OPEN, OPEN + timedelta(days=5)).compile(
        dialect=postgresql.dialect()))
    assert "manual_close_notify.delivered_at >=" in sql
    assert "manual_close_notify.delivered_at <" in sql
    assert "delivered_message_id" in sql and "~" in sql


UNTIL = OPEN + timedelta(days=5)


def _row(payload=None, *, delivered_at=OPEN, message_id="900"):
    return {"delivered_at": delivered_at, "message_id": message_id, "payload": payload or {}}


def _patch_db(monkeypatch, ids, rows=None, now=UNTIL):
    monkeypatch.setattr(rpt, "delivered_ids", lambda since, until: set(ids))
    monkeypatch.setattr(rpt, "recorded_rows",
                        lambda wanted: {k: v for k, v in (rows or {}).items() if k in wanted})
    monkeypatch.setattr(rpt, "_now", lambda: now)


def _run(tmp_path, lines, *extra_text):
    log, out = tmp_path / "shadow.jsonl", tmp_path / "r.json"
    log.write_text("".join(json.dumps(x) + "\n" for x in lines) + "".join(extra_text),
                   encoding="utf-8")
    code = rpt.main(["--log", str(log), "--since", OPEN.isoformat(),
                     "--until", UNTIL.isoformat(), "--json", str(out)])
    return code, json.loads(out.read_text(encoding="utf-8"))


@pytest.mark.parametrize("payload, missing", [
    ({"simple_done_at": 1.0, "mirror_posted": True}, ["simple"]),
    ({"simple_done_at": 1.0}, []),                      # no simple channel: nothing to copy
])
def test_parity_requires_a_copy_of_every_phase_the_row_records(payload, missing):
    lines = _pair("P", phase="full", kind="alert", roles=("full",))
    out = rpt.parity(lines, {"P"}, rows={"P": _row(payload)})
    assert out["mismatches"] == [
        {"event_id": "P", "phase": phase, "reason": "no_shadow_copy"} for phase in missing]


def test_parity_requires_the_single_copy_of_a_one_post_row():
    lines = _pair("P", phase="simple", kind="alert", roles=("mirror",))
    assert rpt.parity(lines, {"P"}, rows={"P": _row()})["mismatches"] == [
        {"event_id": "P", "phase": "single", "reason": "no_shadow_copy"}]


@pytest.mark.parametrize("roles, reasons", [
    (("mirror", "full"), []),
    (("full",), ["mirror_missing"]),        # the mirror landed on an earlier, uncopied attempt
])
def test_parity_requires_the_mirror_a_one_phase_row_records(roles, reasons):
    lines = _pair("P", kind="alert", roles=roles)
    out = rpt.parity(lines, {"P"}, rows={"P": _row({"mirror_posted": True})})
    assert [(m["phase"], m["reason"]) for m in out["mismatches"]] == [
        ("single", reason) for reason in reasons]
    assert out["matched_rows"] == (0 if reasons else 1)


def test_parity_flags_a_copy_without_a_delivered_row_unless_explained():
    lines = _pair("GONE") + _pair("WAIT")
    out = rpt.parity(lines, set(), explained={"WAIT"})
    assert out["mismatches"] == [
        {"event_id": "GONE", "phase": "single", "reason": "no_delivered_row"}]
    bad = _sent("WAIT")
    out = rpt.parity([bad, _result(bad, digest="0" * 64)], set(), explained={"WAIT"})
    assert [m["reason"] for m in out["mismatches"]] == ["digest"]


@pytest.mark.parametrize("row, explained", [
    (None, False),
    (_row(delivered_at=None, message_id=None), True),
    (_row(message_id="held"), True),
    (_row(message_id="stale"), True),
    (_row(delivered_at=UNTIL), True),                                  # after the window
    (_row(delivered_at=OPEN - timedelta(seconds=rpt.EDGE_S)), True),   # copy lands after since
    (_row(delivered_at=OPEN - timedelta(seconds=rpt.EDGE_S + 1)), False),
])
def test_explained_copies(row, explained):
    assert rpt._is_explained(row, OPEN, UNTIL) is explained


def test_main_pairs_a_copy_published_outside_the_window_with_its_row(
        tmp_path, monkeypatch):
    early = _pair("E", phase="simple", kind="alert", roles=("mirror",),
                  at=OPEN - timedelta(minutes=30))
    full = _pair("E", phase="full", kind="alert", roles=("full",), at=OPEN + timedelta(hours=1))
    rows = {"E": _row({"simple_done_at": 1.0, "mirror_posted": True})}
    _patch_db(monkeypatch, {"E"}, rows)
    _, report = _run(tmp_path, early + full)
    assert report["parity"]["mismatches"] == []
    assert report["latency"]["relay_ms"]["n"] == 1      # timing stays windowed


def test_main_counts_only_the_windows_unpaired_rejections(tmp_path, monkeypatch):
    inside = _result(_sent("X"), kind="rejected")
    outside = _result(_sent("Y", at=OPEN - timedelta(days=1)), kind="rejected")
    _patch_db(monkeypatch, _ids(_clean_week()))
    code, report = _run(tmp_path, _clean_week() + [inside, outside])
    assert code == 1 and report["parity"]["dlq"] == 1
    assert report["verdict"] == "FAIL: dlq 1"


def test_main_fails_on_an_unreadable_line(tmp_path, monkeypatch):
    _patch_db(monkeypatch, _ids(_clean_week()))
    code, report = _run(tmp_path, _clean_week(), "{truncated\n")
    assert code == 1
    assert report["verdict"] == "FAIL: 1 unreadable shadow line(s)"


@pytest.mark.parametrize("age, code", [
    (rpt.RETENTION - timedelta(seconds=rpt.EDGE_S), 0),
    (rpt.RETENTION, 1),
])
def test_main_fails_a_window_older_than_the_row_retention(tmp_path, monkeypatch, age, code):
    _patch_db(monkeypatch, _ids(_clean_week()), now=OPEN + age)
    got, report = _run(tmp_path, _clean_week())
    assert got == code
    assert ("retention" in report["verdict"]) is bool(code)


def test_verdict_applies_the_busiest_window_bar():
    text = rpt.verdict(_report(_pair("B", hop_ms=9000)))
    assert "busiest 5 min hop p99 9000 ms > 8000" in text


def test_verdict_names_empty_samples():
    text = rpt.verdict(_report([], {"S"}))
    assert "no hop samples" in text and "no relay samples" in text


def test_rows_statement_reads_the_named_rows():
    sql = str(rpt._rows_statement({"A"}).compile(dialect=postgresql.dialect()))
    assert "manual_close_notify.event_id IN" in sql
    assert "manual_close_notify.doc" in sql and "manual_close_notify.delivered_at" in sql


def test_recorded_rows_reads_the_ack_and_payload_from_the_row(monkeypatch):
    stored = SimpleNamespace(event_id="A", delivered_at=OPEN,
                             doc={"delivered_message_id": "900", "payload": {"plan_id": "p"}})
    engine = MagicMock()
    engine.connect.return_value.__enter__.return_value.execute.return_value = [stored]
    monkeypatch.setattr(rpt, "get_engine", lambda: engine)
    assert rpt.recorded_rows({"A"}) == {"A": _row({"plan_id": "p"})}


def test_main_filters_the_window_and_sets_the_exit_code(tmp_path, monkeypatch, capsys):
    log = tmp_path / "shadow.jsonl"
    early = _pair("OLD", at=OPEN - timedelta(days=1))
    log.write_text("".join(json.dumps(x) + "\n" for x in early + _clean_week()),
                   encoding="utf-8")
    seen = []
    _patch_db(monkeypatch, set(), {"OLD": _row(delivered_at=OPEN - timedelta(days=1))})
    monkeypatch.setattr(rpt, "delivered_ids",
                        lambda since, until: seen.append((since, until)) or _ids(_clean_week()))
    out = tmp_path / "r.json"
    argv = ["--log", str(log), "--since", OPEN.isoformat(),
            "--until", (OPEN + timedelta(days=5)).isoformat(), "--json", str(out)]
    assert rpt.main(argv) == 0
    assert seen == [(OPEN, OPEN + timedelta(days=5))]
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["verdict"] == "PASS" and report["parity"]["delivered_rows"] == 10
    assert capsys.readouterr().out.rstrip().endswith("PASS")
    monkeypatch.setattr(rpt, "delivered_ids", lambda since, until: {"MISSING"})
    assert rpt.main(argv) == 1


def test_main_refuses_a_naive_since(tmp_path):
    with pytest.raises(SystemExit) as exc:
        rpt.main(["--log", str(tmp_path / "x"), "--since", "2026-12-14T14:31:00"])
    assert exc.value.code == 2
