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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Mapping, Sequence

from swingbot.core.infra.jsonio import atomic_write_json
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

STATUS_FILE_NAME = "housekeeping_status.json"
_ERROR_MAX = 200
CHART_CACHE_MAX_AGE = timedelta(days=14)
EXPORT_MAX_AGE = timedelta(days=7)
TRADE_CHART_MAX_AGE = timedelta(days=365)
GROWTH_PATTERN = "mc_fan.png"   # portfolio_charts.render_mc_fan's fixed name in exports/
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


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
