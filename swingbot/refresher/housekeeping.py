"""v264: the refresher's daily housekeeping -- the retention table wired to
this deployment's paths and database, its status file and its summary line.

``default_rules`` is the spec's table in order: the telemetry rotation, the
three file-age rules, the trade-chart rule and the ``market_fetch_counts``
prune. ``run_housekeeping`` runs it through ``retention.run_rules`` (one rule's
failure never stops the next), writes ``logs/housekeeping_status.json``
atomically -- the host resource watch reads it on any day, since v261 writes
no events at weekends -- logs one summary line and emits v261's
``refresher.job`` where that writer exists. Nothing here touches another
Postgres table, ``backups/``, ``market_data/`` or a ``data/`` cache.
"""
from __future__ import annotations

import json
import logging
import os
import time
from contextlib import AbstractContextManager
from datetime import datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from typing import Callable, Sequence

from swingbot import config
from swingbot.core.db import engine
from swingbot.core.db.repositories.market_shared import market_shared_repo
from swingbot.core.db.repositories.trades import trades_repo
from swingbot.core.infra import retention, telemetry_archive
from swingbot.core.infra.retention import Action, Rule
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

FETCH_COUNTS_MAX_AGE = timedelta(days=90)
TRADE_CHART_REL = "exports/trade_charts"
#: Trade-named chart files: scan_run/short_run ``{ticker}_{trade_id}.png``,
#: lifecycle_embeds ``{ticker}_{trade_id}_view.png``.
_CHART_SUFFIXES = (".png", "_view.png")
_ERROR_MAX = 200

Connect = Callable[[], AbstractContextManager]


def _utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def status_path() -> str:
    return os.path.join(config.LOG_DIR, retention.STATUS_FILE_NAME)


def project_root() -> Path:
    """The ``root`` every rule's relative directory hangs off (``data/``'s parent)."""
    return Path(config.DATA_DIR).parent


def telemetry_rule(*, settle_s: float = 5.0) -> Rule:
    """The monthly rotation as one action; ``detail`` carries ``rotation_plan``'s lines.

    The plan's ``now`` is kept per data directory for ``apply`` (the runner
    always plans before it applies), so ``apply`` never reads the clock."""
    planned: dict[str, datetime] = {}

    def plan(now: datetime, root: Path) -> list[Action]:
        data_dir = str(Path(root) / "data")
        lines = telemetry_archive.rotation_plan(data_dir, now)
        if not lines:
            return []
        planned[data_dir] = now
        return [Action("telemetry", data_dir, 0, "; ".join(lines))]

    def apply(action: Action) -> None:
        report = telemetry_archive.rotate(action.target, planned.pop(action.target),
                                          settle_s=settle_s)
        log.info("telemetry rotation: archived %s (%d row(s)), kept %d live, pruned %d, %d bytes",
                 ",".join(report.archived_months) or "none", report.rows_archived,
                 report.rows_kept, len(report.pruned), report.bytes)

    return Rule("telemetry", plan, apply)


def fetch_counts_rule(connect: Connect) -> Rule:
    """``market_fetch_counts`` rows older than 90 days; the action's target is the cutoff."""

    def plan(now: datetime, root: Path) -> list[Action]:
        cutoff = _utc(now) - FETCH_COUNTS_MAX_AGE
        with connect() as conn:
            older = market_shared_repo().count_older(cutoff, conn=conn)
        if not older:
            return []
        return [Action("market_fetch_counts", cutoff.isoformat(), 0,
                       f"{older} row(s) with hour < {cutoff.isoformat()}")]

    def apply(action: Action) -> None:
        with connect() as conn:
            gone = market_shared_repo().prune_counts(datetime.fromisoformat(action.target), conn=conn)
        log.info("market_fetch_counts: pruned %d row(s) before %s", gone, action.target)

    return Rule("market_fetch_counts", plan, apply)


def referenced_chart_names(now: datetime, *, conn) -> set[str]:
    """File names of the charts of every trade open or closed within 365 days."""
    since = _utc(now) - retention.TRADE_CHART_MAX_AGE
    names: set[str] = set()
    for row in trades_repo().chart_trades(since, conn=conn):
        stem = f"{row['ticker']}_{row['trade_id']}"
        names.update(stem + suffix for suffix in _CHART_SUFFIXES)
    return names


def _reference_check(now: datetime, connect: Connect) -> Callable[[Path], bool]:
    """``is_referenced`` for the trade-chart rule: one query, on the first expired chart only."""
    cache: dict[str, set[str]] = {}

    def is_referenced(path: Path) -> bool:
        if "names" not in cache:
            with connect() as conn:
                cache["names"] = referenced_chart_names(now, conn=conn)
        return Path(path).name in cache["names"]

    return is_referenced


def default_rules(now: datetime, *, connect: Connect | None = None) -> list[Rule]:
    """The spec's retention table, in order. ``connect`` defaults to one owned transaction."""
    connect = connect or engine.transaction
    return [telemetry_rule(), *retention.file_rules(),
            retention.trade_chart_rule(TRADE_CHART_REL, _reference_check(now, connect)),
            fetch_counts_rule(connect)]


def _plan_one(rule: Rule, now: datetime, root: Path) -> tuple[list[Action], str | None]:
    try:
        return list(rule.plan(now, root)), None
    except Exception as exc:
        swallowed(log, "ops.refresher.housekeeping_plan", exc, "housekeeping dry run: rule %s failed",
                  rule.name, level=logging.ERROR, exc_info=True)
        return [], f"{type(exc).__name__}: {exc}"[:_ERROR_MAX]


def plan_rules(rules: Sequence[Rule], now: datetime, root: Path) -> dict:
    """What a run would do, rule by rule, without applying anything."""
    plan: dict[str, list[Action]] = {}
    errors: dict[str, str] = {}
    for rule in rules:
        plan[rule.name], error = _plan_one(rule, now, root)
        if error:
            errors[rule.name] = error
    return {"plan": plan, "errors": errors}


def _emit_job_event(record: dict, duration_s: float) -> None:
    """v261's ``refresher.job`` (its writer drops weekend days); silent when the
    writer cannot be imported."""
    try:
        from swingbot.core.infra import events
    except ImportError:
        return
    items = sum(rule["removed"] for rule in record["rules"].values())
    try:
        events.emit("refresher.job", job="housekeeping", duration_s=round(duration_s, 3),
                    outcome=record["outcome"], items=items)
    except Exception as exc:
        swallowed(log, "ops.refresher.housekeeping_event", exc, level=logging.WARNING)


def run_housekeeping(now: datetime | None = None, *, dry_run: bool = False,
                     rules: Sequence[Rule] | None = None) -> dict:
    """Run the table once. Returns the status record; a dry run returns the plan
    (``{"plan": ..., "errors": ...}``) and writes nothing."""
    now = _utc(now or datetime.now(timezone.utc))
    table = list(rules) if rules is not None else default_rules(now)
    if dry_run:
        return plan_rules(table, now, project_root())
    started = time.monotonic()
    results = retention.run_rules(table, now, project_root())
    duration_s = time.monotonic() - started
    record = retention.status_record(now, now + timedelta(seconds=duration_s), results)
    retention.write_status(status_path(), record)
    level = logging.INFO if record["outcome"] == "ok" else logging.WARNING
    log.log(level, "%s", retention.summary_line(results))
    _emit_job_event(record, duration_s)
    return record


def read_status(path: str | None = None) -> dict | None:
    """The last run's status record, or None when there is none or it does not parse."""
    try:
        with open(path or status_path(), encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


# --- schedule (V264-9) -------------------------------------------------------

HOUSEKEEPING_AT = dt_time(21, 30)   # UTC, after the US close, every day including weekends
_last_attempt: datetime | None = None


def _slot(now: datetime) -> datetime:
    return datetime.combine(now.date(), HOUSEKEEPING_AT, tzinfo=timezone.utc)


def is_due(now: datetime, last_started: datetime | None) -> bool:
    """True once per UTC day: at or after 21:30 and nothing started since today's 21:30."""
    now = _utc(now)
    slot = _slot(now)
    if now < slot:
        return False
    return last_started is None or _utc(last_started) < slot


def _status_started() -> datetime | None:
    record = read_status()
    try:
        return _utc(datetime.fromisoformat(record["started"]))
    except (TypeError, KeyError, ValueError):
        return None


def _last_started() -> datetime | None:
    known = [moment for moment in (_status_started(), _last_attempt) if moment is not None]
    return max(known) if known else None


def maybe_run(now: datetime | None = None) -> bool:
    """Run housekeeping when due -- only in the refresher container, whose loop
    calls this inside ``lock.single_instance()``. True when a run was attempted.
    Never raises: a failed run is logged and retried the next day."""
    global _last_attempt
    if getattr(config, "PROCESS_ROLE", "local") != "refresher":
        return False
    now = _utc(now or datetime.now(timezone.utc))
    try:
        if not is_due(now, _last_started()):
            return False
        _last_attempt = now
        run_housekeeping(now)
    except Exception as exc:
        swallowed(log, "ops.refresher.housekeeping", exc, "housekeeping run failed",
                  level=logging.ERROR, exc_info=True)
    return _last_attempt == now
