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
