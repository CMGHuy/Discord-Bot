"""v276 V276-44b: the capacity gate (spec § Capacity gate) -- pass A against
pass B, C or D."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("capacity_gate",
                                               ROOT / "scripts/reports/capacity_gate.py")
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

START = datetime(2026, 12, 21, 14, 30, tzinfo=timezone.utc)


def _pass(name="B", n=390, *, mem=900, swap=20, si=2.0, scan_s=60.0, restarts=None,
          oom_at=None, every=15):
    lines = []
    for minute in range(n):
        at = START + timedelta(minutes=minute)
        scans = [{"at": (at - timedelta(minutes=k * every)).isoformat(), "duration_s": scan_s}
                 for k in range(3) if minute >= k * every and minute % every == 0]
        lines.append({"at": at.isoformat(), "pass": name, "mem_available_mb": mem,
                      "swap_used_mb": swap, "si": si, "so": 0.0, "containers": {},
                      "restarts": {"swing-bot": (restarts or {}).get(minute, 0)},
                      "oom_killed": ["swing-bot"] if minute == oom_at else [],
                      "scans": scans})
    return lines


def _write(path, lines):
    path.write_text("".join(json.dumps(x) + "\n" for x in lines) + "\n", encoding="utf-8")


def _check(result, name):
    return next(c for c in result["checks"] if c["name"] == name)


def test_summary_dedups_scans_and_skips_error_lines():
    lines = _pass(n=31) + [{"at": "x", "pass": "B", "error": "TimeoutExpired: t"}]
    lines[3]["mem_available_mb"] = 410
    lines[4]["swap_used_mb"] = 75
    out = gate.summary(lines)
    assert out["samples"] == 31 and out["errors"] == 1
    assert out["scans"] == 3 and out["scan_p95_s"] == 60.0
    assert out["mem_available_min_mb"] == 410 and out["swap_used_max_mb"] == 75
    assert out["restarted"] == [] and out["oom_killed"] == []
    assert gate.summary([])["mem_available_min_mb"] is None


def test_pass_when_every_bar_holds():
    result = gate.verdict(_pass("A"), _pass("B", mem=300, swap=200, si=49.9, scan_s=66.0))
    assert result["verdict"] == "PASS" and result["reasons"] == []
    assert [c["name"] for c in result["checks"]] == [
        "mem_available_min_mb", "swap_used_max_mb", "si_mean", "scan_p95_s",
        "restarted", "oom_killed"]
    assert _check(result, "scan_p95_s") == {"name": "scan_p95_s", "value": 66.0,
                                            "bar": 66.0, "ok": True}


@pytest.mark.parametrize("kw,reason", [
    ({"mem": 299}, "min MemAvailable 299 MB < 300"),
    ({"swap": 201}, "swap used max 201 MB > 200"),
    ({"si": 50.0}, "si mean 50.0 >= 50"),
    ({"scan_s": 66.1}, "scan p95 66.1 s > 66.0 s (pass A 60.0 s x 1.10)"),
    ({"restarts": {200: 1}}, "restarted: swing-bot"),
    ({"oom_at": 100}, "oom killed: swing-bot"),
])
def test_each_bar_fails_with_its_reason(kw, reason):
    result = gate.verdict(_pass("A"), _pass("B", **kw))
    assert result["verdict"] == "FAIL"
    assert result["reasons"] == [reason]


def test_a_short_pass_is_incomplete_even_when_the_bars_fail():
    result = gate.verdict(_pass("A", n=200), _pass("B", mem=100, every=60))
    assert result["verdict"] == "INCOMPLETE"
    assert result["reasons"][:2] == ["baseline: 200 samples < 360", "candidate: 7 scans < 10"]


@pytest.mark.parametrize("candidate", [
    [],
    [{"at": "x", "pass": "B", "error": "e"}],
    _pass("B", every=1000)[1:],
], ids=["empty", "errors-only", "no-scans"])
def test_a_pass_with_nothing_to_measure_is_incomplete_not_a_crash(candidate):
    for result in (gate.verdict(_pass("A"), candidate), gate.verdict(candidate, _pass("B"))):
        assert result["verdict"] == "INCOMPLETE"
        assert _check(result, "scan_p95_s")["ok"] is False
        assert not any("None" in reason for reason in result["reasons"])


def test_main_prints_both_passes_and_sets_the_exit_code(tmp_path, capsys):
    base, good, bad = (tmp_path / f"{n}.jsonl" for n in ("a", "b", "c"))
    for path, lines in ((base, _pass("A")), (good, _pass("B")), (bad, _pass("B", mem=250))):
        _write(path, lines)
    assert gate.main(["--baseline", str(base), "--candidate", str(good)]) == 0
    out = capsys.readouterr().out
    assert "verdict: PASS" in out and "mem_available_min_mb" in out and "Next:" not in out
    report = tmp_path / "gate.json"
    assert gate.main(["--baseline", str(base), "--candidate", str(bad),
                      "--json", str(report)]) == 1
    out = capsys.readouterr().out
    assert "min MemAvailable 250 MB < 300" in out
    assert "Next: roll this rollout step back (spec § Rollback)" in out
    assert "resize" not in out.lower() and "upgrade" not in out.lower()
    assert json.loads(report.read_text(encoding="utf-8"))["verdict"] == "FAIL"


def test_main_reports_a_short_pass_as_incomplete(tmp_path, capsys):
    base, short = tmp_path / "a.jsonl", tmp_path / "short.jsonl"
    _write(base, _pass("A"))
    _write(short, _pass("B", n=1))
    assert gate.main(["--baseline", str(base), "--candidate", str(short)]) == 3
    out = capsys.readouterr().out
    assert "Next: repeat the short pass" in out and "roll this" not in out


def test_load_skips_blank_and_malformed_lines(tmp_path):
    path = tmp_path / "p.jsonl"
    path.write_text('\n{"at": "a", "pass": "A", "error": "e"}\n{broken\n', encoding="utf-8")
    assert gate.load(path) == [{"at": "a", "pass": "A", "error": "e"}]


def test_a_pass_exactly_at_both_floors_is_judged():
    at_floor = _pass("B", n=360, every=40)  # scans at minute 0, 40..320, each tailing 3
    result = gate.verdict(_pass("A"), at_floor)
    assert result["candidate"]["samples"] == 360
    assert result["candidate"]["scans"] == 9
    at_floor[1]["scans"] = [{"at": "tenth", "duration_s": 60.0}]
    result = gate.verdict(_pass("A"), at_floor)
    assert result["candidate"]["scans"] == 10
    assert result["verdict"] == "PASS"


@pytest.mark.parametrize("n,scans,reason", [
    (359, 10, "candidate: 359 samples < 360"),
    (360, 9, "candidate: 9 scans < 10"),
])
def test_one_short_of_a_floor_exits_incomplete(tmp_path, capsys, n, scans, reason):
    lines = _pass("B", n=n, every=1000)
    for line in lines:
        line["scans"] = []
    lines[0]["scans"] = [{"at": str(k), "duration_s": 60.0} for k in range(scans)]
    base, short = tmp_path / "a.jsonl", tmp_path / "short.jsonl"
    _write(base, _pass("A"))
    _write(short, lines)
    assert gate.main(["--baseline", str(base), "--candidate", str(short)]) == 3
    assert reason in capsys.readouterr().out


def test_a_constant_nonzero_restart_count_is_not_a_restart():
    lines = _pass("B")
    for line in lines:
        line["restarts"] = {"swing-bot": 4}
    result = gate.verdict(_pass("A"), lines)
    assert result["candidate"]["restarted"] == []
    assert result["verdict"] == "PASS"
