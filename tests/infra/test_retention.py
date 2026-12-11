"""v264: the retention table's contract -- rules, the isolating runner, the status file."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from swingbot.core.infra import jsonio
from swingbot.core.infra import retention
from swingbot.core.infra.retention import Action, Rule, RuleResult

NOW = datetime(2026, 12, 4, 21, 30, tzinfo=timezone.utc)


def _recording_rule(name, targets, applied, *, sizes=None):
    sizes = sizes or {}

    def plan(now, root):
        return [Action(name, t, sizes.get(t, 0)) for t in targets]

    return Rule(name, plan, lambda action: applied.append(action.target))


def _raising_rule(name):
    def plan(now, root):
        raise RuntimeError("disk on fire")

    return Rule(name, plan, lambda action: None)


def test_runner_applies_every_planned_action_and_counts_bytes(tmp_path):
    applied = []
    rules = [_recording_rule("a", ["x", "y"], applied, sizes={"x": 10, "y": 5}),
             _recording_rule("b", [], applied)]
    results = retention.run_rules(rules, NOW, tmp_path)
    assert applied == ["x", "y"]
    assert list(results) == ["a", "b"]
    assert results["a"] == RuleResult(removed=2, bytes=15, error=None)
    assert results["b"] == RuleResult()


def test_plan_receives_now_and_root_and_never_reads_the_clock(tmp_path):
    seen = []

    def plan(now, root):
        seen.append((now, root))
        return []

    retention.run_rules([Rule("probe", plan, lambda a: None)], NOW, tmp_path)
    assert seen == [(NOW, tmp_path)]


def test_dry_run_plans_but_applies_nothing(tmp_path):
    applied = []
    results = retention.run_rules([_recording_rule("a", ["x"], applied, sizes={"x": 7})],
                                  NOW, tmp_path, dry_run=True)
    assert applied == []
    assert results["a"] == RuleResult(removed=1, bytes=7)


def test_a_failing_rule_leaves_the_other_rules_run(tmp_path):
    applied = []
    rules = [_raising_rule("broken"), _recording_rule("fine", ["x"], applied)]
    results = retention.run_rules(rules, NOW, tmp_path)
    assert applied == ["x"]
    assert results["broken"].error == "RuntimeError: disk on fire"
    assert results["broken"].removed == 0
    assert results["fine"] == RuleResult(removed=1)
    assert retention.outcome(results) == "error"


def test_a_failing_apply_keeps_the_count_of_what_was_already_removed(tmp_path):
    def apply(action):
        if action.target == "y":
            raise PermissionError("locked")

    def plan(now, root):
        return [Action("half", "x", 3), Action("half", "y", 4), Action("half", "z", 5)]

    results = retention.run_rules([Rule("half", plan, apply)], NOW, tmp_path)
    assert results["half"] == RuleResult(removed=1, bytes=3, error="PermissionError: locked")


def test_a_failing_rule_logs_at_error_with_its_name(tmp_path, caplog):
    with caplog.at_level(logging.ERROR, logger="swingbot.core.infra.retention"):
        retention.run_rules([_raising_rule("broken")], NOW, tmp_path)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "broken" in errors[0].getMessage()
    assert errors[0].exc_info is not None


def test_long_errors_are_truncated(tmp_path):
    def plan(now, root):
        raise ValueError("x" * 500)

    results = retention.run_rules([Rule("long", plan, lambda a: None)], NOW, tmp_path)
    assert len(results["long"].error) == 200


def test_duplicate_rule_names_are_rejected(tmp_path):
    rule = _recording_rule("same", [], [])
    with pytest.raises(ValueError, match="same"):
        retention.run_rules([rule, rule], NOW, tmp_path)


def test_outcome_is_ok_for_no_rules_and_for_clean_rules():
    assert retention.outcome({}) == "ok"
    assert retention.outcome({"a": RuleResult(removed=3)}) == "ok"


def test_status_record_has_the_spec_shape():
    results = {"a": RuleResult(removed=2, bytes=9), "b": RuleResult(error="OSError: nope")}
    record = retention.status_record(NOW, NOW + timedelta(seconds=3), results)
    assert record == {
        "started": "2026-12-04T21:30:00+00:00",
        "finished": "2026-12-04T21:30:03+00:00",
        "outcome": "error",
        "rules": {"a": {"removed": 2, "bytes": 9, "error": None},
                  "b": {"removed": 0, "bytes": 0, "error": "OSError: nope"}},
    }


def test_status_file_records_a_failing_rule(tmp_path):
    results = retention.run_rules([_raising_rule("broken"), _recording_rule("ok", [], [])],
                                  NOW, tmp_path)
    path = tmp_path / "logs" / retention.STATUS_FILE_NAME
    retention.write_status(path, retention.status_record(NOW, NOW, results))
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["outcome"] == "error"
    assert stored["rules"]["broken"]["error"] == "RuntimeError: disk on fire"
    assert stored["rules"]["ok"] == {"removed": 0, "bytes": 0, "error": None}


def test_status_file_is_written_through_a_temp_file_in_the_same_directory(tmp_path, monkeypatch):
    path = tmp_path / "logs" / retention.STATUS_FILE_NAME
    retention.write_status(path, {"outcome": "ok"})
    seen = []

    def failing_replace(tmp, target):
        seen.append((Path(tmp).parent, Path(target)))
        raise OSError("disk full")

    monkeypatch.setattr(jsonio, "_replace_with_retry", failing_replace)
    with pytest.raises(OSError):
        retention.write_status(path, {"outcome": "error"})
    assert json.loads(path.read_text(encoding="utf-8")) == {"outcome": "ok"}
    assert seen == [(path.parent, path)]


def test_summary_line_names_every_rule_and_the_outcome():
    results = {"chart_cache": RuleResult(removed=2, bytes=10),
               "telemetry": RuleResult(error="OSError: nope")}
    line = retention.summary_line(results)
    assert line == ("housekeeping error: chart_cache removed=2 bytes=10; "
                    "telemetry removed=0 bytes=0 error=OSError: nope")
    assert retention.summary_line({}) == "housekeeping ok: no rules"


def test_status_file_name_is_fixed():
    assert retention.STATUS_FILE_NAME == "housekeeping_status.json"
