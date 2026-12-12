"""v264: the retention table's contract -- rules, the isolating runner, the status file."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from swingbot import config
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


def _file(root, rel, days, size=4):
    """A file under `root` whose mtime is exactly `days` before NOW (whole seconds)."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    ns = int((NOW - timedelta(days=days)).timestamp()) * 10**9
    os.utime(path, ns=(ns, ns))
    return path


def _by_name(rules):
    return {rule.name: rule for rule in rules}


def test_chart_cache_keeps_13_and_exactly_14_days_and_deletes_15(tmp_path):
    young = _file(tmp_path, "exports/chart_cache/a.png", 13)
    edge = _file(tmp_path, "exports/chart_cache/b.png", 14)
    old = _file(tmp_path, "exports/chart_cache/c.png", 15, size=11)
    results = retention.run_rules([_by_name(retention.file_rules())["chart_cache"]],
                                  NOW, tmp_path)
    assert young.exists() and edge.exists()
    assert not old.exists()
    assert results["chart_cache"] == RuleResult(removed=1, bytes=11)


@pytest.mark.parametrize("name, rel", [
    ("full_history", "exports/full_history/AAPL_historical.csv"),
    ("growth_sims", "exports/mc_fan.png"),
])
@pytest.mark.parametrize("days, kept", [(6, True), (7, True), (8, False)])
def test_export_rules_keep_6_and_exactly_7_days_and_delete_8(tmp_path, name, rel, days, kept):
    path = _file(tmp_path, rel, days)
    retention.run_rules([_by_name(retention.file_rules())[name]], NOW, tmp_path)
    assert path.exists() is kept


def test_growth_rule_only_matches_mc_fan_at_the_top_of_exports(tmp_path):
    fan = _file(tmp_path, "exports/mc_fan.png", 30)
    csv = _file(tmp_path, "exports/AAPL_historical.csv", 30)
    nested = _file(tmp_path, "exports/full_history/mc_fan.png", 3)
    trade = _file(tmp_path, "exports/trade_charts/mc_fan.png", 30)
    retention.run_rules([_by_name(retention.file_rules())["growth_sims"]], NOW, tmp_path)
    assert not fan.exists()
    assert csv.exists() and nested.exists() and trade.exists()


def test_file_rules_are_exactly_the_three_spec_rows():
    rules = retention.file_rules()
    assert [rule.name for rule in rules] == ["chart_cache", "full_history", "growth_sims"]
    assert retention.CHART_CACHE_MAX_AGE == timedelta(days=14)
    assert retention.EXPORT_MAX_AGE == timedelta(days=7)
    assert retention.TRADE_CHART_MAX_AGE == timedelta(days=365)
    assert retention.GROWTH_PATTERN == "mc_fan.png"


def test_rule_directories_match_the_config_layout():
    """The rules address exports relative to the project root V264-8 passes."""
    root = Path(config.DATA_DIR).parent
    assert Path(config.EXPORT_DIR) == root / "exports"
    assert Path(config.TRADE_CHART_DIR) == root / "exports" / "trade_charts"


def test_file_rules_never_touch_data_backups_or_trade_charts(tmp_path):
    untouched = [_file(tmp_path, rel, 400) for rel in (
        "data/scan_telemetry.jsonl", "market_data/AAPL.csv", "backups/x.tar.gz",
        "exports/trade_charts/AAPL_T1.png", "logs/bot.log")]
    retention.run_rules(retention.file_rules(), NOW, tmp_path)
    assert all(path.exists() for path in untouched)


def test_trade_chart_rule_keeps_referenced_old_charts_and_young_charts(tmp_path):
    referenced = _file(tmp_path, "exports/trade_charts/AAPL_T1.png", 400)
    orphan = _file(tmp_path, "exports/trade_charts/MSFT_T2.png", 400, size=9)
    young = _file(tmp_path, "exports/trade_charts/NVDA_T3.png", 300)
    edge = _file(tmp_path, "exports/trade_charts/AMD_T4.png", 365)
    asked = []

    def is_referenced(path):
        asked.append(path.name)
        return path.name == "AAPL_T1.png"

    rule = retention.trade_chart_rule("exports/trade_charts", is_referenced)
    results = retention.run_rules([rule], NOW, tmp_path)
    assert rule.name == "trade_charts"
    assert referenced.exists() and young.exists() and edge.exists()
    assert not orphan.exists()
    assert results["trade_charts"] == RuleResult(removed=1, bytes=9)
    assert sorted(asked) == ["AAPL_T1.png", "MSFT_T2.png"]


def test_dry_run_deletes_no_file(tmp_path):
    files = [_file(tmp_path, "exports/chart_cache/a.png", 20, size=3),
             _file(tmp_path, "exports/full_history/AAPL_historical.csv", 20, size=5),
             _file(tmp_path, "exports/mc_fan.png", 20, size=7),
             _file(tmp_path, "exports/trade_charts/MSFT_T2.png", 400, size=2)]
    rules = [*retention.file_rules(),
             retention.trade_chart_rule("exports/trade_charts", lambda path: False)]
    results = retention.run_rules(rules, NOW, tmp_path, dry_run=True)
    assert all(path.exists() for path in files)
    assert {name: (r.removed, r.bytes) for name, r in results.items()} == {
        "chart_cache": (1, 3), "full_history": (1, 5), "growth_sims": (1, 7),
        "trade_charts": (1, 2)}


def test_missing_directories_plan_nothing(tmp_path):
    results = retention.run_rules(retention.file_rules(), NOW, tmp_path)
    assert all(r == RuleResult() for r in results.values())


def test_expired_files_skips_directories_and_sorts(tmp_path):
    _file(tmp_path, "d/b.png", 20)
    _file(tmp_path, "d/a.png", 20)
    old_dir = tmp_path / "d" / "sub"
    old_dir.mkdir()
    ns = int((NOW - timedelta(days=20)).timestamp()) * 10**9
    os.utime(old_dir, ns=(ns, ns))
    got = retention.expired_files(tmp_path / "d", NOW, timedelta(days=14))
    assert [p.name for p in got] == ["a.png", "b.png"]


def test_expired_files_recursive_reaches_subdirectories(tmp_path):
    deep = _file(tmp_path, "d/sub/x.png", 20)
    assert retention.expired_files(tmp_path / "d", NOW, timedelta(days=14)) == []
    assert retention.expired_files(tmp_path / "d", NOW, timedelta(days=14),
                                   recursive=True) == [deep]


def test_expired_files_reads_a_naive_now_as_utc(tmp_path):
    path = _file(tmp_path, "d/a.png", 15)
    naive = NOW.replace(tzinfo=None)
    assert retention.expired_files(tmp_path / "d", naive, timedelta(days=14)) == [path]


def test_a_file_that_vanished_before_apply_is_not_an_error(tmp_path):
    path = _file(tmp_path, "exports/chart_cache/a.png", 20)
    rule = _by_name(retention.file_rules())["chart_cache"]
    actions = rule.plan(NOW, tmp_path)
    path.unlink()
    for action in actions:
        rule.apply(action)
    assert [a.target for a in actions] == [str(path)]
