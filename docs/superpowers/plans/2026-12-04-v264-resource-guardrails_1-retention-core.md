# v264 — Resource guardrails, part 1: the retention core

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V264-1..V264-3: the table-driven retention contract (`Rule`, `Action`,
the isolating runner, the atomic status file and summary line), the file
rules (age rules for the chart cache, `exports/full_history/` and
`exports/mc_fan.png`, and the trade-chart rule with its injected
`is_referenced`), and the two repository reads plus the one prune the
housekeeping job (V264-8) wires up. Nothing here schedules or runs the job.

Facts checked at plan time, beyond the pack:
`swingbot/core/infra/jsonio.py::atomic_write_json` already writes through a
`mkstemp` temp file in the target's directory, fsyncs and `os.replace`s
(with a Windows retry), so `write_status` reuses it. A broad
`except Exception` in `swingbot/` that does not re-raise must call
`swallowed()` with a unique `ops.…` tag (`tests/infra/test_swallowed_ratchet.py`),
and an error log about a caught exception carries `exc_info=True`
(`tests/infra/test_log_tracebacks.py`). Every `MarketSharedRepository` method
takes a required `conn` and issues exactly one statement.
`exports/full_history/` and `exports/chart_cache/` are flat directories.

# Phase 1 — Retention core

### Task V264-1: Retention core: rule contract, isolating runner, atomic status file

**Model:** sonnet — a new self-contained module against a contract fixed in the ledger; no cross-package design left open.

**Files:**
- Create: `swingbot/core/infra/retention.py`
- Create: `tests/infra/test_retention.py` (suite `infra`, joins by directory; no `suites.toml` edit)

**Interfaces:**
- Consumes: `swingbot.core.infra.jsonio.atomic_write_json(path: str, obj) -> None` (exists: temp file in the same directory, fsync, `_replace_with_retry` → `os.replace`); `swingbot.core.infra.swallowed.swallowed(log, tag, exc, msg="", *args, level=logging.WARNING, exc_info=False)` (exists).
- Produces (final, consumed by V264-2 and V264-8):
  - `Action(rule: str, target: str, bytes: int = 0, detail: str = "")` — frozen dataclass.
  - `Rule(name: str, plan: Callable[[datetime, Path], list[Action]], apply: Callable[[Action], None])` — frozen dataclass.
  - `RuleResult(removed: int = 0, bytes: int = 0, error: str | None = None)` — mutable dataclass. `removed` counts the rule's actions (one per file; a DB rule that plans one action counts 1 and carries its row count in `Action.detail`).
  - `run_rules(rules: Sequence[Rule], now: datetime, root: Path, *, dry_run: bool = False) -> dict[str, RuleResult]` — table order preserved; duplicate names raise `ValueError`; a dry run calls `plan` but never `apply`, and reports what it would remove.
  - `outcome(results: Mapping[str, RuleResult]) -> str` — `"error"` if any rule has an error, else `"ok"`.
  - `status_record(started: datetime, finished: datetime, results) -> dict` — `{"started", "finished", "outcome", "rules": {name: {"removed", "bytes", "error"}}}`, datetimes as ISO strings.
  - `write_status(path: str | Path, record: dict) -> None` — atomic (temp file in the same directory, then `os.replace`).
  - `summary_line(results) -> str` — one log line, e.g. `housekeeping ok: chart_cache removed=2 bytes=10; growth_sims removed=0 bytes=0`.
  - `STATUS_FILE_NAME = "housekeeping_status.json"`.

Swallowed tag added: `ops.retention.rule` (unique; matches `TAG_RE` in `tests/infra/test_swallowed_ratchet.py`). The handler calls `swallowed()`, so the repo-wide untagged `BASELINE` does not move.

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_retention.py`:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_retention.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.core.infra.retention'`.

- [ ] **Step 3: Write the implementation**

Create `swingbot/core/infra/retention.py`:

```python
"""v264: the table-driven retention contract the daily housekeeping job runs.

A rule is a record ``Rule(name, plan, apply)``: ``plan(now, root)`` lists what
the rule would remove as ``Action`` records and never reads the clock (``now``
is always a parameter); ``apply(action)`` removes one action's target.
``run_rules`` loops over the table and isolates each rule's exceptions: a
failing rule logs ERROR, keeps the count of what it already removed, and the
other rules still run. The status file is written atomically (temp file in the
same directory, then ``os.replace``) so the host resource watch never reads a
torn record.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Mapping, Sequence

from swingbot.core.infra.jsonio import atomic_write_json
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

STATUS_FILE_NAME = "housekeeping_status.json"
_ERROR_MAX = 200


@dataclass(frozen=True)
class Action:
    """One thing a rule removes: a file path, or a database cutoff described in ``detail``."""

    rule: str
    target: str
    bytes: int = 0
    detail: str = ""


@dataclass(frozen=True)
class Rule:
    """A row of the retention table."""

    name: str
    plan: Callable[[datetime, Path], list[Action]]
    apply: Callable[[Action], None]


@dataclass
class RuleResult:
    """What one rule removed (or, in a dry run, would remove)."""

    removed: int = 0
    bytes: int = 0
    error: str | None = None


def _check_unique(rules: Sequence[Rule]) -> None:
    seen: set[str] = set()
    for rule in rules:
        if rule.name in seen:
            raise ValueError(f"duplicate retention rule name: {rule.name}")
        seen.add(rule.name)


def _run_one(rule: Rule, now: datetime, root: Path, dry_run: bool) -> RuleResult:
    result = RuleResult()
    try:
        for action in rule.plan(now, root):
            if not dry_run:
                rule.apply(action)
            result.removed += 1
            result.bytes += int(action.bytes)
    except Exception as exc:
        swallowed(log, "ops.retention.rule", exc, "housekeeping rule %s failed", rule.name,
                  level=logging.ERROR, exc_info=True)
        result.error = f"{type(exc).__name__}: {exc}"[:_ERROR_MAX]
    return result


def run_rules(rules: Sequence[Rule], now: datetime, root: Path, *,
              dry_run: bool = False) -> dict[str, RuleResult]:
    """Run every rule in table order; one rule's failure never stops the next."""
    _check_unique(rules)
    root = Path(root)
    return {rule.name: _run_one(rule, now, root, dry_run) for rule in rules}


def outcome(results: Mapping[str, RuleResult]) -> str:
    return "error" if any(r.error for r in results.values()) else "ok"


def status_record(started: datetime, finished: datetime,
                  results: Mapping[str, RuleResult]) -> dict:
    return {
        "started": started.isoformat(),
        "finished": finished.isoformat(),
        "outcome": outcome(results),
        "rules": {name: {"removed": r.removed, "bytes": r.bytes, "error": r.error}
                  for name, r in results.items()},
    }


def write_status(path: str | Path, record: dict) -> None:
    """Atomic: a reader sees the old record or the new one, never half of either."""
    atomic_write_json(str(path), record)


def _rule_text(name: str, result: RuleResult) -> str:
    text = f"{name} removed={result.removed} bytes={result.bytes}"
    return f"{text} error={result.error}" if result.error else text


def summary_line(results: Mapping[str, RuleResult]) -> str:
    parts = [_rule_text(name, r) for name, r in results.items()] or ["no rules"]
    return f"housekeeping {outcome(results)}: " + "; ".join(parts)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_retention.py`
Expected: every test in the file passes, `0 failed`.

Then the two repo-wide guards this module falls under:

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: pass (the new handler is tagged `ops.retention.rule`, unique).

Run: `python scripts/dev/testrun.py file tests/infra/test_log_tracebacks.py`
Expected: pass.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function is far below 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/retention.py tests/infra/test_retention.py
git commit -m "feat(v264): retention rule contract, isolating runner, atomic status file (V264-1)"
```

### Task V264-2: File retention rules: age rules and the trade-chart rule

**Model:** sonnet — filesystem rules on a fixed contract with exact boundaries from the spec; the only judgement (strict `<`, integer nanoseconds) is spelled out below.

**Files:**
- Modify: `swingbot/core/infra/retention.py` (created by V264-1; append below `summary_line`, extend the imports)
- Modify: `tests/infra/test_retention.py` (created by V264-1; add `import os` and append the tests below)

**Interfaces:**
- Consumes (V264-1): `Action`, `Rule`, `RuleResult`, `run_rules(rules, now, root, *, dry_run=False)`.
- Produces (final, consumed by V264-8):
  - `CHART_CACHE_MAX_AGE = timedelta(days=14)`, `EXPORT_MAX_AGE = timedelta(days=7)`, `TRADE_CHART_MAX_AGE = timedelta(days=365)`, `GROWTH_PATTERN = "mc_fan.png"`.
  - `expired_files(directory: Path, now: datetime, max_age: timedelta, *, pattern: str = "*", recursive: bool = False) -> list[Path]` — regular files only, sorted; a missing directory gives `[]`; a file is expired when `mtime < now − max_age` (strict: exactly `max_age` old is kept), compared in integer nanoseconds; a naive `now` is read as UTC.
  - `age_rule(name: str, rel_dir: str, max_age: timedelta, *, pattern: str = "*", recursive: bool = False) -> Rule` — `rel_dir` is relative to the `root` the runner passes (the project root, `Path(config.DATA_DIR).parent`, V264-8).
  - `trade_chart_rule(rel_dir: str, is_referenced: Callable[[Path], bool], max_age: timedelta = TRADE_CHART_MAX_AGE) -> Rule` — name `"trade_charts"`; a chart older than `max_age` is deleted only when `is_referenced(path)` is false; `is_referenced` is asked only about expired files.
  - `file_rules() -> list[Rule]` — exactly `chart_cache` (`exports/chart_cache`, 14 days), `full_history` (`exports/full_history`, 7 days), `growth_sims` (`exports`, pattern `mc_fan.png`, 7 days, never recursive). The trade-chart rule is not in it: V264-8 builds it with the DB-backed `is_referenced`.

Every action's `target` is the file path as a string and `bytes` its size at plan time; `apply` unlinks with `missing_ok=True`, so a file that vanished between plan and apply is not an error. Directories are never planned, so empty folders stay (nothing in the spec removes them). Each directory here is flat (`export_data.py:80-172` writes `exports/full_history/{ticker}_*.csv|png`; `charts/cache.py` writes `exports/chart_cache/{hash}.png` and transient `{hash}.{pid}.{ns}.png`), so no rule needs `recursive=True`; the parameter exists for the contract.

- [ ] **Step 1: Write the failing tests**

In `tests/infra/test_retention.py`, extend the imports at the top:

```python
import os
```

and add `from swingbot import config` below `import pytest`. Then append:

```python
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
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_retention.py`
Expected: the new tests fail with `AttributeError: module 'swingbot.core.infra.retention' has no attribute 'file_rules'` (or `expired_files` / `trade_chart_rule`); the V264-1 tests still pass.

- [ ] **Step 3: Write the implementation**

In `swingbot/core/infra/retention.py`, change the datetime import to:

```python
from datetime import datetime, timedelta, timezone
```

Below `STATUS_FILE_NAME` / `_ERROR_MAX`, add the constants:

```python
CHART_CACHE_MAX_AGE = timedelta(days=14)
EXPORT_MAX_AGE = timedelta(days=7)
TRADE_CHART_MAX_AGE = timedelta(days=365)
GROWTH_PATTERN = "mc_fan.png"   # portfolio_charts.render_mc_fan's fixed name in exports/
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
```

Append at the end of the module:

```python
# -- file rules ----------------------------------------------------------------


def _epoch_ns(moment: datetime) -> int:
    """Exact integer nanoseconds since the epoch; a naive moment is read as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return (moment - _EPOCH) // timedelta(microseconds=1) * 1000


def _file_mtime_ns(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns if path.is_file() else None
    except OSError:
        return None


def expired_files(directory: Path, now: datetime, max_age: timedelta, *,
                  pattern: str = "*", recursive: bool = False) -> list[Path]:
    """Regular files whose mtime is strictly older than ``now - max_age``."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    cutoff = _epoch_ns(now - max_age)
    candidates = directory.rglob(pattern) if recursive else directory.glob(pattern)
    expired = []
    for path in candidates:
        mtime = _file_mtime_ns(path)
        if mtime is not None and mtime < cutoff:
            expired.append(path)
    return sorted(expired)


def _file_action(rule_name: str, path: Path) -> Action:
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    return Action(rule_name, str(path), size)


def _remove_file(action: Action) -> None:
    Path(action.target).unlink(missing_ok=True)


def age_rule(name: str, rel_dir: str, max_age: timedelta, *,
             pattern: str = "*", recursive: bool = False) -> Rule:
    """Delete files under ``root/rel_dir`` older than ``max_age``."""

    def plan(now: datetime, root: Path) -> list[Action]:
        found = expired_files(Path(root) / rel_dir, now, max_age,
                              pattern=pattern, recursive=recursive)
        return [_file_action(name, path) for path in found]

    return Rule(name, plan, _remove_file)


def trade_chart_rule(rel_dir: str, is_referenced: Callable[[Path], bool],
                     max_age: timedelta = TRADE_CHART_MAX_AGE) -> Rule:
    """Delete a trade chart older than ``max_age`` only when nothing references it."""

    def plan(now: datetime, root: Path) -> list[Action]:
        found = expired_files(Path(root) / rel_dir, now, max_age)
        return [_file_action("trade_charts", path) for path in found
                if not is_referenced(path)]

    return Rule("trade_charts", plan, _remove_file)


def file_rules() -> list[Rule]:
    """The spec's file rows that need no injected dependency, in table order."""
    return [
        age_rule("chart_cache", "exports/chart_cache", CHART_CACHE_MAX_AGE),
        age_rule("full_history", "exports/full_history", EXPORT_MAX_AGE),
        age_rule("growth_sims", "exports", EXPORT_MAX_AGE, pattern=GROWTH_PATTERN),
    ]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_retention.py`
Expected: every test in the file passes, `0 failed`.

Check the reference guard is load-bearing: temporarily change `if not is_referenced(path)` to `if True` in `trade_chart_rule`, re-run `python -m pytest tests/infra/test_retention.py::test_trade_chart_rule_keeps_referenced_old_charts_and_young_charts -q`, expect FAIL (`AAPL_T1.png` deleted), then restore the line and re-run the file green.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/infra/retention.py tests/infra/test_retention.py
git commit -m "feat(v264): age rules and the referenced-aware trade-chart rule (V264-2)"
```

### Task V264-3: DB reads and prune for retention

**Model:** sonnet — three single-statement repository methods following the module's existing patterns, plus a DB-backed test file.

**Files:**
- Modify: `swingbot/core/db/repositories/market_shared.py` (`MarketSharedRepository`, after `count_rows`, in the `# -- hourly counts` section)
- Modify: `swingbot/core/db/repositories/trades.py` (`TradeRepository`, after `by_plan_id`)
- Create: `tests/db/test_retention_queries.py` (suite `storage`, joins by directory; no `suites.toml` edit)

**Interfaces:**
- Consumes: `MarketSharedRepository.add_counts(rows, *, conn)` and `count_rows(since, until, *, conn)` (exist, `market_shared.py:146-166`); `Repository._tx(conn)` and `TradeRepository.insert(record, *, conn)` (exist); the `market_fetch_counts` table (`hour timestamptz NOT NULL`, `schema.py:478-489`) and `trades` (`status`, `closed_at timestamptz NULL`, `schema.py:70-91`); fixture `db_conn` (`tests/db/conftest.py:134-143`, rolled back after each test, skips when no database is reachable).
- Produces (final, consumed by V264-8):
  - `MarketSharedRepository.count_older(self, before: datetime, *, conn) -> int` — rows with `hour < before`.
  - `MarketSharedRepository.prune_counts(self, before: datetime, *, conn) -> int` — deletes rows with `hour < before`, returns the rowcount. Strict `<`: a row exactly at `before` stays.
  - `TradeRepository.chart_trades(self, since: datetime, *, conn=None) -> list[dict]` — `[{"ticker", "trade_id"}]` for every trade whose status is open **or** whose `closed_at >= since` (inclusive), ordered by `trade_id`. A non-open trade with no `closed_at` is excluded.

No schema change, no migration: `prune_counts` only deletes rows (`schema-evolution.md` does not apply). Both `MarketSharedRepository` methods keep the module rule "a required `conn`, exactly one statement". V264-8 computes the cutoff (`now − 90 days`) from an injected `now` and owns that boundary test; this task tests the strict `<` at a given `before`.

- [ ] **Step 1: Sync the local replica**

These tests reach Postgres. Run `/replicate-prod-db` first (shared `swing-db` container, port 56789, `.env` credentials read by the test conftest, never printed). If a sibling task in this session already synced it, skip this step. CI skips these tests until v260's B6 sets `TEST_DATABASE_URL`; the local run is the gate.

- [ ] **Step 2: Write the failing tests**

Create `tests/db/test_retention_queries.py`:

```python
"""v264: the database reads and the one prune the housekeeping job runs."""
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.core.db.repositories.market_shared import MarketSharedRepository
from swingbot.core.db.repositories.trades import TradeRepository

T0 = datetime(2026, 12, 4, 21, 0, tzinfo=timezone.utc)
CUTOFF = T0 - timedelta(days=90)


@pytest.fixture
def counts():
    return MarketSharedRepository()


def _count(hour, n=1, provider="alpaca"):
    return (hour, provider, "quote", "scan", "fetched", n)


def _all_count_hours(repo, conn):
    rows = repo.count_rows(T0 - timedelta(days=400), T0 + timedelta(days=1), conn=conn)
    return sorted(row["hour"] for row in rows)


def test_count_older_counts_only_rows_strictly_before_the_cutoff(counts, db_conn):
    counts.add_counts([_count(CUTOFF - timedelta(days=1)),
                       _count(CUTOFF - timedelta(hours=1), provider="yahoo"),
                       _count(CUTOFF),
                       _count(CUTOFF + timedelta(days=1))], conn=db_conn)
    assert counts.count_older(CUTOFF, conn=db_conn) == 2


def test_prune_counts_deletes_rows_before_the_cutoff_and_keeps_the_edge(counts, db_conn):
    counts.add_counts([_count(CUTOFF - timedelta(days=1)),
                       _count(CUTOFF),
                       _count(CUTOFF + timedelta(days=1))], conn=db_conn)
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 1
    assert _all_count_hours(counts, db_conn) == [CUTOFF, CUTOFF + timedelta(days=1)]
    assert counts.count_older(CUTOFF, conn=db_conn) == 0


def test_prune_counts_on_nothing_old_removes_nothing(counts, db_conn):
    counts.add_counts([_count(T0)], conn=db_conn)
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 0
    assert counts.count_older(CUTOFF, conn=db_conn) == 0
    assert _all_count_hours(counts, db_conn) == [T0]


def test_prune_counts_on_an_empty_table_is_zero(counts, db_conn):
    assert counts.count_older(CUTOFF, conn=db_conn) == 0
    assert counts.prune_counts(CUTOFF, conn=db_conn) == 0


def _trade(trade_id, ticker="MSFT", **overrides):
    trade = {"trade_id": trade_id, "ticker": ticker, "strategy": "swing",
             "horizon": "swing", "direction": "long", "status": "open",
             "opened_at": "2025-01-02T15:00:00+00:00"}
    trade.update(overrides)
    return trade


def test_chart_trades_lists_open_trades_and_trades_closed_since(db_conn):
    repo = TradeRepository()
    since = T0 - timedelta(days=365)
    repo.insert(_trade("T-OPEN-OLD", "AAPL"), conn=db_conn)                     # opened long ago
    repo.insert(_trade("T-RECENT", status="win",
                       closed_at=(T0 - timedelta(days=10)).isoformat()), conn=db_conn)
    repo.insert(_trade("T-EDGE", "NVDA", status="loss",
                       closed_at=since.isoformat()), conn=db_conn)                # inclusive
    repo.insert(_trade("T-STALE", status="win",
                       closed_at=(since - timedelta(seconds=1)).isoformat()), conn=db_conn)
    repo.insert(_trade("T-NOCLOSE", status="closed"), conn=db_conn)              # no closed_at
    got = repo.chart_trades(since, conn=db_conn)
    assert got == [{"ticker": "NVDA", "trade_id": "T-EDGE"},
                   {"ticker": "AAPL", "trade_id": "T-OPEN-OLD"},
                   {"ticker": "MSFT", "trade_id": "T-RECENT"}]


def test_chart_trades_on_an_empty_table_is_empty(db_conn):
    assert TradeRepository().chart_trades(T0, conn=db_conn) == []
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_retention_queries.py`
Expected: FAIL with `AttributeError: 'MarketSharedRepository' object has no attribute 'count_older'` (and `prune_counts`, `chart_trades`). If every test reports SKIPPED, the database is not reachable: fix the `swing-db` container (Step 1) before going on; a skip is not a pass for this task.

- [ ] **Step 4: Write the implementation**

In `swingbot/core/db/repositories/market_shared.py`, add inside `MarketSharedRepository`, directly after `count_rows`:

```python
    def count_older(self, before: datetime, *, conn: sa.Connection) -> int:
        """How many counter rows have ``hour < before`` (housekeeping's dry-run figure)."""
        c = market_fetch_counts.c
        stmt = sa.select(sa.func.count()).select_from(market_fetch_counts).where(c.hour < before)
        return int(conn.execute(stmt).scalar_one())

    def prune_counts(self, before: datetime, *, conn: sa.Connection) -> int:
        """Delete counter rows with ``hour < before``; returns how many went (v264 retention)."""
        stmt = sa.delete(market_fetch_counts).where(market_fetch_counts.c.hour < before)
        return int(conn.execute(stmt).rowcount)
```

(`datetime` and `market_fetch_counts` are already imported at the top of the module.)

In `swingbot/core/db/repositories/trades.py`, add the import below `from __future__ import annotations`:

```python
from datetime import datetime
```

and add inside `TradeRepository`, directly after `by_plan_id`:

```python
    def chart_trades(self, since: datetime, *, conn=None) -> list[dict]:
        """``{ticker, trade_id}`` of every trade still open or closed at/after ``since``.

        v264 retention: a trade chart is named after its trade, so these pairs are
        the charts housekeeping must keep however old the file is."""
        c = trades.c
        statement = (sa.select(c.ticker, c.trade_id)
                     .where(sa.or_(c.status == OPEN_STATUS, c.closed_at >= since))
                     .order_by(c.trade_id))
        with self._tx(conn) as connection:
            return [dict(row._mapping) for row in connection.execute(statement).all()]
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_retention_queries.py`
Expected: every test passes, `0 failed`, none skipped.

Regression on the two repositories' own files:

Run: `python scripts/dev/testrun.py file tests/db/test_market_shared_repository.py`
Expected: `0 failed`.

Run: `python scripts/dev/testrun.py file tests/db/test_trades_repository.py`
Expected: `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/repositories/market_shared.py swingbot/core/db/repositories/trades.py tests/db/test_retention_queries.py
git commit -m "feat(v264): fetch-count prune and chart-trade read for retention (V264-3)"
```

