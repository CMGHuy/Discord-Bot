# v264 — Resource guardrails, part 3: housekeeping wiring and the legacy files

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and Handoff live there and bind every task below.

Tasks V264-8..V264-11. V264-8 wires the retention table (part 1) and the
telemetry rotation (part 2, V264-4b) to this deployment's paths and database
in `swingbot/refresher/housekeeping.py`; V264-9 schedules it in the
refresher's lock loop and adds the dry-run CLI; V264-10 proves no code path
opens the legacy JSON files; V264-11 archives them once.

Decisions shared by this part:

- **`RuleResult.removed` counts actions** (part 1 Handoff). The DB rule plans
  one action whose `detail` carries the row count; the telemetry rule plans one
  action for the whole rotation, its `detail` the joined `rotation_plan` lines.
- **Actions are self-describing where they can be.** The DB action's `target`
  is the cutoff in ISO form, so `apply` re-parses it and never reads the clock.
  The telemetry action keeps the plan's `now` in the rule's closure (keyed by
  data directory): the runner always calls `plan` before `apply` (V264-1's
  `_run_one`), and `rotate` needs `now` only to know the current month.
- **Trade-chart references** (Handoff): the names `{ticker}_{trade_id}.png` and
  `{ticker}_{trade_id}_view.png` of every trade open or closed within 365 days,
  queried lazily the first time an expired chart is checked, so a night with no
  old chart never opens a connection. Verified at plan time: the other writers
  in `config.TRADE_CHART_DIR` are `{ticker}_snapshot.png`, `{ticker}_decision.png`,
  `{ticker}_strategy*` and `{ticker}_{plan_id}_panel.png` (`commands/views.py:135`);
  all four are re-rendered on every request, so deleting one older than a year
  costs nothing.
- **Legacy set** (spec "Legacy files, once"): `data/{trades,journal,account}.json`,
  every `data/{trades,journal,account}.json.*` copy (`.bak-*`, `.predeploy-*`,
  `.recover-*`), and the `data/_backup_202608*` folders. Copies of other stores
  (`plans.json.*`, `state.json.bak-*`, `watchlist.json.bak-*`, ...) are out of
  scope and stay.

# Phase 3 — Housekeeping in the refresher

### Task V264-8: Housekeeping wiring: paths, the telemetry and DB rules, the table

**Model:** opus — wires three earlier contracts (runner, rotation, repositories) into one table with closure state and lazy DB reads; a wrong cutoff or a missed reference deletes data.

**Files:**
- Create: `swingbot/refresher/housekeeping.py`
- Create: `tests/refresher/test_housekeeping.py` (suite `refresher`)

**Interfaces:**
- Consumes: from `swingbot/core/infra/retention.py` (V264-1, V264-2): `Action(rule, target, bytes=0, detail="")`, `Rule(name, plan, apply)`, `run_rules(rules, now, root, *, dry_run=False) -> dict[str, RuleResult]`, `status_record(started, finished, results) -> dict`, `write_status(path, record)`, `summary_line(results) -> str`, `STATUS_FILE_NAME`, `file_rules()`, `trade_chart_rule(rel_dir, is_referenced, max_age=TRADE_CHART_MAX_AGE)`, `TRADE_CHART_MAX_AGE`. From `swingbot/core/infra/telemetry_archive.py` (V264-4, V264-4b): `rotation_plan(data_dir, now, *, keep=KEEP_MONTHS) -> list[str]`, `rotate(data_dir, now, *, keep=KEEP_MONTHS, settle_s=5.0, sleep=time.sleep) -> RotationReport` (fields `archived_months`, `rows_archived`, `rows_kept`, `pruned`, `bytes`; raises on a corrupt archive), `archive_path(data_dir, month)`, `LIVE_NAME`. From V264-3: `MarketSharedRepository.count_older(before, *, conn) -> int`, `.prune_counts(before, *, conn) -> int`, `TradeRepository.chart_trades(since, *, conn=None) -> list[dict]` (keys `ticker`, `trade_id`). Existing: `market_shared_repo()` (`market_shared.py:172`), `trades_repo()` (`trades.py:82`), `engine.transaction(conn=None, *, lock_timeout_ms=None)` (`engine.py:124`, a context manager), `config.DATA_DIR` / `config.LOG_DIR` (`config.py:64,67`), `swallowed(log, tag, exc, msg="", *args, level=..., exc_info=False)` (`swallowed.py:62`).
- Produces (this task): `FETCH_COUNTS_MAX_AGE = timedelta(days=90)`; `TRADE_CHART_REL = "exports/trade_charts"`; `status_path() -> str`; `project_root() -> Path`; `telemetry_rule(*, settle_s: float = 5.0) -> Rule` (name `"telemetry"`); `fetch_counts_rule(connect) -> Rule` (name `"market_fetch_counts"`); `referenced_chart_names(now, *, conn) -> set[str]`; `default_rules(now, *, connect=None) -> list[Rule]`; private `_utc(moment) -> datetime`, reused by V264-8b and V264-9. V264-8b adds `plan_rules`, `run_housekeeping` and `read_status` (split at 20 KB); V264-9 adds the schedule.

- [ ] **Step 1: Verify the chart-name contract still holds**

Run: `git grep -n "TRADE_CHART_DIR" -- swingbot bot.py admin_ui.py`
Expected: the writers listed at the top of this part (scan_run, short_run, lifecycle_embeds, info `_strategy`, views `_panel`). Then `git grep -n "chart_filename = f\|filename = f" -- swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py swingbot/core/scanning/lifecycle_embeds.py` must show `{ticker}_{trade_id or 'snapshot'}.png` and `{trade['ticker']}_{trade['id']}_view.png`. Confirm `trade["id"]` is the `trade_id` column: `git grep -n "trade_id" swingbot/core/db/repositories/trades.py swingbot/core/db/schema.py`. A new writer with a trade-named shape not covered by `_CHART_SUFFIXES` goes into that tuple (and into the test); a writer you cannot classify is a `BLOCKED:` report, not a guess.

- [ ] **Step 2: Write the failing tests**

Create `tests/refresher/test_housekeeping.py`:

```python
"""v264: the housekeeping table wired to this deployment (paths, DB rules, status)."""
import json
import os
import types
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from swingbot import config
from swingbot.core.infra import retention, telemetry_archive
from swingbot.refresher import housekeeping

UTC = timezone.utc
NOW = datetime(2026, 12, 4, 21, 30, tzinfo=UTC)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(config, "LOG_DIR", str(tmp_path / "logs"))
    (tmp_path / "data").mkdir()
    return tmp_path


@contextmanager
def fake_connect():
    yield "conn"


class FakeCounts:
    def __init__(self, older=0):
        self.older, self.calls = older, []

    def count_older(self, before, *, conn):
        self.calls.append(("count", before, conn))
        return self.older

    def prune_counts(self, before, *, conn):
        self.calls.append(("prune", before, conn))
        return self.older


class FakeTrades:
    def __init__(self, rows=()):
        self.rows, self.since = list(rows), []

    def chart_trades(self, since, *, conn=None):
        self.since.append(since)
        return self.rows


@pytest.fixture
def repos(monkeypatch):
    counts, trades = FakeCounts(), FakeTrades()
    monkeypatch.setattr(housekeeping, "market_shared_repo", lambda: counts)
    monkeypatch.setattr(housekeeping, "trades_repo", lambda: trades)
    return types.SimpleNamespace(counts=counts, trades=trades)


def _old(path: Path, days: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 8)
    stamp = (NOW - timedelta(days=days)).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def test_paths_follow_config(tree):
    assert housekeeping.project_root() == tree
    assert Path(config.DATA_DIR) == housekeeping.project_root() / "data"
    assert housekeeping.status_path() == os.path.join(str(tree / "logs"), "housekeeping_status.json")


def test_default_rules_are_the_spec_table_in_order(tree, repos):
    names = [r.name for r in housekeeping.default_rules(NOW, connect=fake_connect)]
    assert names == ["telemetry", "chart_cache", "full_history", "growth_sims",
                     "trade_charts", "market_fetch_counts"]


def test_telemetry_rule_plans_nothing_for_a_current_live_file(tree):
    live = tree / "data" / telemetry_archive.LIVE_NAME
    live.write_text(json.dumps({"at": "2026-12-01T10:00:00+00:00"}) + "\n", encoding="utf-8")
    assert housekeeping.telemetry_rule().plan(NOW, tree) == []


def test_telemetry_rule_rotates_closed_months_with_the_planned_now(tree):
    data = tree / "data"
    rows = [{"at": "2026-10-15T12:00:00+00:00", "duration_s": 1.0},
            {"at": "2026-12-02T12:00:00+00:00", "duration_s": 2.0}]
    (data / telemetry_archive.LIVE_NAME).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    results = retention.run_rules([housekeeping.telemetry_rule(settle_s=0)], NOW, tree)
    assert results["telemetry"].removed == 1 and results["telemetry"].error is None
    assert os.path.exists(telemetry_archive.archive_path(str(data), "2026-10"))
    live = (data / telemetry_archive.LIVE_NAME).read_text(encoding="utf-8")
    assert "2026-12-02" in live and "2026-10-15" not in live


def test_fetch_counts_cutoff_is_exactly_90_days_before_now(repos):
    repos.counts.older = 3
    rule = housekeeping.fetch_counts_rule(fake_connect)
    [action] = rule.plan(NOW, Path("."))
    cutoff = NOW - timedelta(days=90)
    assert action.target == cutoff.isoformat() and "3 row(s)" in action.detail
    rule.apply(action)
    assert repos.counts.calls == [("count", cutoff, "conn"), ("prune", cutoff, "conn")]


def test_fetch_counts_plans_nothing_without_old_rows(repos):
    assert housekeeping.fetch_counts_rule(fake_connect).plan(NOW, Path(".")) == []


def test_referenced_names_cover_the_scan_and_view_charts(repos):
    repos.trades.rows = [{"ticker": "AAPL", "trade_id": "T1"}]
    names = housekeeping.referenced_chart_names(NOW, conn="conn")
    assert names == {"AAPL_T1.png", "AAPL_T1_view.png"}
    assert repos.trades.since == [NOW - timedelta(days=365)]


def _chart_rule(now):
    return [r for r in housekeeping.default_rules(now, connect=fake_connect) if r.name == "trade_charts"]


def test_table_keeps_referenced_old_charts_and_deletes_the_rest(tree, repos):
    charts = tree / "exports" / "trade_charts"
    kept = [_old(charts / "AAPL_T1.png", 400), _old(charts / "AAPL_T1_view.png", 400),
            _old(charts / "MSFT_T2.png", 30)]
    gone = _old(charts / "MSFT_T9.png", 400)
    repos.trades.rows = [{"ticker": "AAPL", "trade_id": "T1"}]
    results = retention.run_rules(_chart_rule(NOW), NOW, tree)
    assert all(p.exists() for p in kept) and not gone.exists()
    assert results["trade_charts"].removed == 1


def test_no_expired_chart_never_queries_the_trades(tree, repos):
    _old(tree / "exports" / "trade_charts" / "AAPL_T1.png", 10)
    retention.run_rules(_chart_rule(NOW), NOW, tree)
    assert repos.trades.since == []
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Expected: collection error, `ModuleNotFoundError: No module named 'swingbot.refresher.housekeeping'`.

- [ ] **Step 4: Write the implementation**

Create `swingbot/refresher/housekeeping.py`:

```python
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

import logging
import os
from contextlib import AbstractContextManager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from swingbot import config
from swingbot.core.db import engine
from swingbot.core.db.repositories.market_shared import market_shared_repo
from swingbot.core.db.repositories.trades import trades_repo
from swingbot.core.infra import retention, telemetry_archive
from swingbot.core.infra.retention import Action, Rule

log = logging.getLogger(__name__)

FETCH_COUNTS_MAX_AGE = timedelta(days=90)
TRADE_CHART_REL = "exports/trade_charts"
#: Trade-named chart files: scan_run/short_run ``{ticker}_{trade_id}.png``,
#: lifecycle_embeds ``{ticker}_{trade_id}_view.png``.
_CHART_SUFFIXES = (".png", "_view.png")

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
```

(The module docstring already describes `run_housekeeping`; V264-8b adds it.)

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Expected: every test passes, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/refresher/housekeeping.py tests/refresher/test_housekeeping.py
git commit -m "feat(v264): housekeeping table: paths, telemetry and market_fetch_counts rules, chart references (V264-8)"
```

### Task V264-8b: Housekeeping run: status file, summary line, dry-run plan, `refresher.job`

**Model:** sonnet — completes V264-8's module with a runner wrapper over fixed contracts; the code below is complete.

**Files:**
- Modify: `swingbot/refresher/housekeeping.py` (created by V264-8)
- Modify: `tests/refresher/test_housekeeping.py` (created by V264-8)

**Interfaces:**
- Consumes: V264-8's `default_rules`, `project_root`, `status_path`, `_utc`, `log`, and its test fixtures `tree`, `repos`, `fake_connect`, `_old`, `NOW`; from `retention` (V264-1): `run_rules`, `status_record`, `write_status`, `summary_line`, `Action`, `Rule`; `swallowed` (`swallowed.py:62`); v261's `events.emit(name, **fields)` with catalogue row `refresher.job` -> `job`, `duration_s`, `outcome`, `items` (imported lazily; absent before v261).
- Produces: `plan_rules(rules: Sequence[Rule], now: datetime, root: Path) -> dict` (`{"plan": {name: [Action]}, "errors": {name: str}}`); `run_housekeeping(now: datetime | None = None, *, dry_run: bool = False, rules: Sequence[Rule] | None = None) -> dict` (the status record; a dry run returns the plan dict and writes nothing); `read_status(path: str | None = None) -> dict | None`. Consumed by V264-9 (`maybe_run`, the CLI) and the host resource watch (V264-13 reads the file).

- [ ] **Step 1: Write the failing tests**

Append to `tests/refresher/test_housekeeping.py`, and add `import logging` and `import sys` to its imports:

```python
def _rule(name, actions=(), boom=None):
    def plan(now, root):
        if boom:
            raise boom
        return [retention.Action(name, t, 3) for t in actions]
    return retention.Rule(name, plan, lambda action: None)


def test_the_table_never_touches_data_backups_or_market_data(tree, repos):
    keep = [_old(tree / "data" / "watchlist.json", 400), _old(tree / "backups" / "x.tar.gz", 400),
            _old(tree / "market_data" / "AAPL.csv", 400), _old(tree / "logs" / "bot.log", 400)]
    housekeeping.run_housekeeping(NOW, rules=housekeeping.default_rules(NOW, connect=fake_connect))
    assert all(p.exists() for p in keep)


def test_run_writes_the_status_file_and_one_summary_line(tree, caplog):
    caplog.set_level(logging.INFO, logger="swingbot.refresher.housekeeping")
    record = housekeeping.run_housekeeping(
        NOW, rules=[_rule("ok_rule", ["a", "b"]), _rule("bad_rule", boom=OSError("disk"))])
    on_disk = json.loads(Path(housekeeping.status_path()).read_text(encoding="utf-8"))
    assert on_disk == record and record["outcome"] == "error"
    assert record["rules"]["ok_rule"] == {"removed": 2, "bytes": 6, "error": None}
    assert "OSError" in record["rules"]["bad_rule"]["error"]
    assert record["started"] == NOW.isoformat() and record["finished"] >= record["started"]
    summaries = [r.getMessage() for r in caplog.records
                 if r.name == "swingbot.refresher.housekeeping" and r.getMessage().startswith("housekeeping ")]
    assert len(summaries) == 1 and "ok_rule removed=2" in summaries[0]


def test_dry_run_writes_nothing_and_returns_the_plan(tree):
    result = housekeeping.run_housekeeping(
        NOW, dry_run=True, rules=[_rule("ok_rule", ["a"]), _rule("bad_rule", boom=ValueError("x"))])
    assert not os.path.exists(housekeeping.status_path())
    assert [a.target for a in result["plan"]["ok_rule"]] == ["a"]
    assert result["plan"]["bad_rule"] == [] and "ValueError" in result["errors"]["bad_rule"]


def _fake_events(monkeypatch):
    from swingbot.core import infra
    seen = []
    fake = types.SimpleNamespace(emit=lambda name, **fields: seen.append((name, fields)))
    monkeypatch.setitem(sys.modules, "swingbot.core.infra.events", fake)
    monkeypatch.setattr(infra, "events", fake, raising=False)
    return seen


def test_a_run_emits_one_refresher_job_event(tree, monkeypatch):
    seen = _fake_events(monkeypatch)
    housekeeping.run_housekeeping(NOW, rules=[_rule("ok_rule", ["a", "b"])])
    [(name, fields)] = seen
    assert name == "refresher.job" and fields["job"] == "housekeeping"
    assert fields["outcome"] == "ok" and fields["items"] == 2 and fields["duration_s"] >= 0


def test_no_event_writer_is_silent(tree, monkeypatch):
    from swingbot.core import infra
    monkeypatch.delattr(infra, "events", raising=False)
    monkeypatch.setitem(sys.modules, "swingbot.core.infra.events", None)
    record = housekeeping.run_housekeeping(NOW, rules=[_rule("ok_rule")])
    assert record["outcome"] == "ok"


def test_read_status_missing_corrupt_and_valid(tree):
    assert housekeeping.read_status() is None
    path = Path(housekeeping.status_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert housekeeping.read_status() is None
    path.write_text(json.dumps({"outcome": "ok"}), encoding="utf-8")
    assert housekeeping.read_status() == {"outcome": "ok"}
    assert housekeeping.read_status(str(path)) == {"outcome": "ok"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Expected: the new tests FAIL with `AttributeError: module 'swingbot.refresher.housekeeping' has no attribute 'run_housekeeping'` (and `read_status`); V264-8's tests still pass.

- [ ] **Step 3: Write the implementation**

In `swingbot/refresher/housekeeping.py` add `import json` and `import time` to the stdlib imports, change `from typing import Callable` to `from typing import Callable, Sequence`, add `from swingbot.core.infra.swallowed import swallowed` below the `retention` imports, add `_ERROR_MAX = 200` below `_CHART_SUFFIXES`, and append:

```python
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
    """v261's ``refresher.job`` (its writer drops weekend days); silent before v261 lands."""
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
```

`finished` is `now` plus the measured run time, so an injected `now` gives a
consistent pair and production (`now=None`) gives wall-clock times.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Expected: every test passes, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: pass (two new tags, `ops.refresher.housekeeping_plan` and `ops.refresher.housekeeping_event`, both unique and valid).

Run: `python scripts/dev/testrun.py file tests/infra/test_log_tracebacks.py`
Expected: pass.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/refresher/housekeeping.py tests/refresher/test_housekeeping.py
git commit -m "feat(v264): housekeeping run: status file, summary line, dry-run plan, refresher.job (V264-8b)"
```

### Task V264-9: Daily schedule in the refresher, role guard, dry-run CLI

**Model:** sonnet — a small time-slot function, one call in the lock loop and a thin CLI, all specified below.

**Files:**
- Modify: `swingbot/refresher/housekeeping.py`
- Modify: `swingbot/refresher/loop.py` (`_inner_tick`, the `swingbot.refresher` import line)
- Modify: `tests/refresher/test_housekeeping.py`
- Modify: `tests/refresher/test_loop.py`
- Create: `scripts/ops/housekeeping.py`
- Create: `tests/scripts/test_housekeeping_cli.py` (suite `tooling`)

**Interfaces:**
- Consumes: `run_housekeeping`, `read_status`, `_utc`, `log` (V264-8, V264-8b); `swallowed` (already imported by V264-8b); `loop._inner_tick` (`loop.py:182-187`), which runs only inside `_serve`, i.e. only while `lock.single_instance()` yielded `True` (`loop.py:201-219`); `config.PROCESS_ROLE` from v261's V261-1, read as `getattr(config, "PROCESS_ROLE", "local")`.
- Produces: `HOUSEKEEPING_AT = time(21, 30)` (a `datetime.time`, UTC); `is_due(now: datetime, last_started: datetime | None) -> bool`; `maybe_run(now: datetime | None = None) -> bool` (True when it attempted a run); module state `_last_attempt: datetime | None`; swallowed tag `ops.refresher.housekeeping`; CLI `python scripts/ops/housekeeping.py --dry-run` with `format_plan(result: dict) -> list[str]` and `main(argv=None) -> int`.

Scheduling rules (spec "Retention table"; Handoff "runs synchronously in the inner tick"):

- Due once per UTC day, at or after 21:30, every day including weekends: `now >= today 21:30` and the last start is before today's 21:30.
- "Last start" is the later of the status file's `started` (survives a container restart) and the in-memory `_last_attempt` (so a run that crashed before writing its status file is not retried every 5 s; it is retried the next day).
- Only in the refresher role; elsewhere `maybe_run` returns `False` without reading anything.

- [ ] **Step 1: Write the failing tests**

Append to `tests/refresher/test_housekeeping.py`:

```python
@pytest.fixture
def refresher_role(tree, monkeypatch):
    monkeypatch.setattr(config, "PROCESS_ROLE", "refresher", raising=False)
    monkeypatch.setattr(housekeeping, "_last_attempt", None)
    runs = []
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda now=None, **kw: runs.append(now))
    return runs


@pytest.mark.parametrize("now, last, due", [
    (datetime(2026, 12, 4, 21, 29, tzinfo=UTC), None, False),                       # before the slot
    (datetime(2026, 12, 4, 21, 30, tzinfo=UTC), None, True),                        # at the slot
    (datetime(2026, 12, 4, 23, 0, tzinfo=UTC), datetime(2026, 12, 4, 21, 30, tzinfo=UTC), False),
    (datetime(2026, 12, 4, 21, 31, tzinfo=UTC), datetime(2026, 12, 3, 21, 30, tzinfo=UTC), True),
    (datetime(2026, 12, 5, 3, 0, tzinfo=UTC), datetime(2026, 12, 4, 21, 30, tzinfo=UTC), False),
    (datetime(2026, 12, 5, 21, 30, tzinfo=UTC), datetime(2026, 12, 4, 21, 30, tzinfo=UTC), True),  # Saturday
    (datetime(2026, 12, 6, 21, 45, tzinfo=UTC), datetime(2026, 12, 5, 21, 30, tzinfo=UTC), True),  # Sunday
    (datetime(2026, 12, 4, 22, 29, tzinfo=timezone(timedelta(hours=1))), None, False),  # 21:29 UTC
    (datetime(2026, 12, 4, 22, 30, tzinfo=timezone(timedelta(hours=1))), None, True),   # 21:30 UTC
])
def test_is_due_once_per_utc_day_after_the_slot(now, last, due):
    assert housekeeping.is_due(now, last) is due


def test_the_slot_is_2130_utc():
    assert (housekeeping.HOUSEKEEPING_AT.hour, housekeeping.HOUSEKEEPING_AT.minute) == (21, 30)


def test_maybe_run_skips_outside_refresher_role(tree, monkeypatch):
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot", raising=False)
    monkeypatch.setattr(housekeeping, "_last_attempt", None)
    monkeypatch.setattr(housekeeping, "read_status", lambda path=None: pytest.fail("read in bot role"))
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: pytest.fail("ran in bot role"))
    assert housekeeping.maybe_run(NOW) is False


def test_maybe_run_skips_without_a_role_setting(tree, monkeypatch):
    monkeypatch.delattr(config, "PROCESS_ROLE", raising=False)
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: pytest.fail("ran locally"))
    assert housekeeping.maybe_run(NOW) is False


def test_maybe_run_runs_once_per_day_in_the_refresher(refresher_role):
    assert housekeeping.maybe_run(NOW) is True
    assert housekeeping.maybe_run(NOW + timedelta(minutes=5)) is False
    assert refresher_role == [NOW]
    assert housekeeping.maybe_run(NOW + timedelta(days=1)) is True


def test_a_restart_after_tonights_run_does_not_run_again(refresher_role):
    path = Path(housekeeping.status_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"started": NOW.isoformat()}), encoding="utf-8")
    assert housekeeping.maybe_run(NOW + timedelta(hours=1)) is False
    assert refresher_role == []


def test_a_failing_run_is_swallowed_and_not_retried_the_same_day(tree, monkeypatch, caplog):
    monkeypatch.setattr(config, "PROCESS_ROLE", "refresher", raising=False)
    monkeypatch.setattr(housekeeping, "_last_attempt", None)
    calls = []

    def boom(now=None, **kw):
        calls.append(now)
        raise RuntimeError("db down")
    monkeypatch.setattr(housekeeping, "run_housekeeping", boom)
    assert housekeeping.maybe_run(NOW) is True
    assert housekeeping.maybe_run(NOW + timedelta(minutes=1)) is False
    assert calls == [NOW]
    assert any("housekeeping run failed" in r.getMessage() for r in caplog.records)
```

Append to `tests/refresher/test_loop.py`:

```python
def test_inner_tick_offers_housekeeping_after_the_prebuilt_poll(monkeypatch):
    calls = []
    monkeypatch.setattr(loop.snapshot_job, "poll_prebuilt", lambda: calls.append("poll"))
    monkeypatch.setattr(loop.housekeeping, "maybe_run", lambda: calls.append("housekeeping"))
    loop._inner_tick()
    assert calls == ["poll", "housekeeping"]


def test_a_failed_prebuilt_poll_still_offers_housekeeping(monkeypatch):
    calls = []

    def bad_poll():
        raise RuntimeError("poll")
    monkeypatch.setattr(loop.snapshot_job, "poll_prebuilt", bad_poll)
    monkeypatch.setattr(loop.housekeeping, "maybe_run", lambda: calls.append("housekeeping"))
    loop._inner_tick()
    assert calls == ["housekeeping"]


def test_without_the_lock_housekeeping_is_never_offered(monkeypatch):
    offered = []

    @contextmanager
    def refused():
        yield False
    monkeypatch.setattr(loop.lock, "single_instance", refused)
    monkeypatch.setattr(loop.housekeeping, "maybe_run", lambda: offered.append(1))
    monkeypatch.setattr(loop, "_wait", lambda stop, seconds: stop.set())
    loop.run_forever(threading.Event())
    assert offered == []
```

Create `tests/scripts/test_housekeeping_cli.py`:

```python
"""scripts/ops/housekeeping.py: dry run only, prints the plan, never applies."""
import importlib.util
from pathlib import Path

import pytest

from swingbot.core.infra.retention import Action
from swingbot.refresher import housekeeping

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("housekeeping_cli", ROOT / "scripts" / "ops" / "housekeeping.py")
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)

PLAN = {"plan": {"chart_cache": [Action("chart_cache", "/x/exports/chart_cache/a.png", 10),
                                 Action("chart_cache", "/x/exports/chart_cache/b.png", 5)],
                 "market_fetch_counts": [Action("market_fetch_counts", "2026-09-05T21:30:00+00:00", 0,
                                                "12 row(s) with hour < 2026-09-05T21:30:00+00:00")],
                 "trade_charts": []},
        "errors": {}}


def test_format_plan_lists_every_rule_with_counts_and_bytes():
    lines = cli.format_plan(PLAN)
    assert lines[0] == "chart_cache: 2 action(s), 15 bytes"
    assert "  /x/exports/chart_cache/a.png" in lines
    assert any("12 row(s)" in line for line in lines)
    assert "trade_charts: 0 action(s), 0 bytes" in lines


def test_dry_run_prints_the_plan_and_exits_0(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(housekeeping, "run_housekeeping",
                        lambda now=None, *, dry_run=False, rules=None: seen.append(dry_run) or PLAN)
    assert cli.main(["--dry-run"]) == 0
    assert seen == [True]
    assert "chart_cache: 2 action(s), 15 bytes" in capsys.readouterr().out


def test_a_failing_rule_exits_1_and_is_printed(monkeypatch, capsys):
    failing = {"plan": {"telemetry": []}, "errors": {"telemetry": "ValueError: bad archive"}}
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: failing)
    assert cli.main(["--dry-run"]) == 1
    assert "telemetry: ERROR ValueError: bad archive" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--apply"]])
def test_there_is_no_apply_path(argv, monkeypatch):
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: pytest.fail("ran"))
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Expected: the new tests FAIL with `AttributeError: ... has no attribute 'is_due'` (and `HOUSEKEEPING_AT`, `maybe_run`, `_last_attempt`).

Run: `python scripts/dev/testrun.py file tests/refresher/test_loop.py`
Expected: the three new tests FAIL with `AttributeError: module 'swingbot.refresher.loop' has no attribute 'housekeeping'`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_housekeeping_cli.py`
Expected: collection error, `FileNotFoundError` for `scripts/ops/housekeeping.py`.

- [ ] **Step 3: Write the implementation**

In `swingbot/refresher/housekeeping.py` change `from datetime import datetime, timedelta, timezone` to `from datetime import datetime, time as dt_time, timedelta, timezone`, then append:

```python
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
```

In `swingbot/refresher/loop.py` change the import line

```python
from swingbot.refresher import benchmarks, lock, quotes, snapshot_job
```

to

```python
from swingbot.refresher import benchmarks, housekeeping, lock, quotes, snapshot_job
```

and replace `_inner_tick` (`loop.py:182-187`) with:

```python
def _inner_tick() -> None:
    """v250: the prebuilt-view fingerprint poll, every QUEUE_POLL_S tick (spec B6, B7.5);
    v264: then the daily housekeeping, when due. Both run only under the lock (``_serve``)."""
    try:
        snapshot_job.poll_prebuilt()
    except Exception as exc:  # noqa: BLE001 - a failed poll retries on the next tick
        swallowed(log, "ops.refresher.prebuilt_poll", exc, level=logging.WARNING)
    housekeeping.maybe_run()
```

(`maybe_run` swallows its own failures; a run blocks the tick for its duration, which includes the 5 s telemetry settle -- harmless at 21:30 UTC, after the close.) If v261's V261-13 has already changed `loop.py`, keep its lines and add only the import name and the last line of `_inner_tick`.

Create `scripts/ops/housekeeping.py`:

```python
#!/usr/bin/env python3
"""v264: print what tonight's housekeeping would delete, deleting nothing.

    docker compose exec -T refresher python scripts/ops/housekeeping.py --dry-run

Dry run only. The deletes run inside the refresher at 21:30 UTC under its
single-instance lock (swingbot/refresher/loop.py); an apply from here would
bypass that lock, so there is no --apply. Exit 0 when every rule planned,
1 when a rule failed to plan (printed as ERROR), 2 on bad arguments.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Piped through stdin there is no __file__; the container's working directory is the repo root.
ROOT = Path(__file__).resolve().parents[2] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(ROOT))

from swingbot.refresher import housekeeping  # noqa: E402


def _rule_lines(name: str, actions: list) -> list[str]:
    total = sum(action.bytes for action in actions)
    lines = [f"{name}: {len(actions)} action(s), {total} bytes"]
    for action in actions:
        lines.append(f"  {action.target}" + (f"  ({action.detail})" if action.detail else ""))
    return lines


def format_plan(result: dict) -> list[str]:
    lines: list[str] = []
    for name, actions in result["plan"].items():
        lines += _rule_lines(name, actions)
    lines += [f"{name}: ERROR {error}" for name, error in result.get("errors", {}).items()]
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Print the housekeeping plan; deletes nothing.")
    parser.add_argument("--dry-run", action="store_true", required=True,
                        help="required: list what the nightly run would remove")
    parser.parse_args(argv)
    result = housekeeping.run_housekeeping(dry_run=True)
    print("\n".join(format_plan(result)))
    return 1 if result.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/refresher/test_housekeeping.py`
Run: `python scripts/dev/testrun.py file tests/refresher/test_loop.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_housekeeping_cli.py`
Expected: all three `0 failed`.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: pass (`ops.refresher.housekeeping` is new and unique).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/refresher/housekeeping.py swingbot/refresher/loop.py tests/refresher/test_housekeeping.py tests/refresher/test_loop.py scripts/ops/housekeeping.py tests/scripts/test_housekeeping_cli.py
git commit -m "feat(v264): daily 21:30 UTC housekeeping in the refresher lock loop, dry-run CLI (V264-9)"
```

# Phase 4 — The legacy JSON files, once

### Task V264-10: No code path opens the legacy JSON files

**Model:** sonnet — one AST-scanning test module with its own sample cases; the rule and the allowlist are fixed by the spec.

**Files:**
- Create: `tests/infra/test_no_legacy_json_readers.py` (suite `infra`)

**Interfaces:**
- Consumes: nothing from other tasks. Scans `swingbot/**/*.py`, `scripts/**/*.py` and `admin_ui.py` as they are on disk.
- Produces: test-module constants `LEGACY_NAMES = ("trades.json", "journal.json", "account.json")` and `ALLOWLIST` (the four importers); helper `legacy_reads(path: Path) -> list[tuple[int, str]]`. Nothing imports them; V264-11 only needs this test green before the archiver runs.

The rule. A file "opens" a legacy name when a string literal **that is a path
ending in that name** appears in code: the whole literal is `trades.json`, or it
ends with `/trades.json` or `\trades.json` (an f-string's literal parts count,
so `f"{d}/trades.json"` is caught; `Path(d) / "journal.json"` and
`os.path.join(d, "account.json")` are caught through their literal). This is
stricter than "an `open(` call" -- a constant assigned to a name and opened
later is still caught -- and it ignores, by construction:

- comments (not in the AST);
- docstrings and any other bare string statement (`ast.Expr` of a `str`
  constant), e.g. `config.py:58` (a comment), `snapshots.py:141`,
  `admin/api_v1/trades.py:7`;
- prose that merely mentions a name inside a longer sentence, e.g. the help
  texts at `config.py:571,605` ("Seed value the first time data/account.json is
  created. ...") and `admin/app.py:73` -- they do not end with the name.

A plan-time run of this rule over the tree found exactly six literals, all in
the allowlisted importers (`import_trades.py:23`, `import_journal.py:15`,
`import_account.py:21`, `parity_report.py:248-251`).

- [ ] **Step 1: Write the test**

Create `tests/infra/test_no_legacy_json_readers.py`:

```python
"""v264: no code path opens the legacy JSON files (trades/journal/account.json).

Every store has been Postgres-only since v116; the loose files are archived
once by scripts/ops/archive_legacy_data.py. Before they go, this proves nothing
reads them except the importers that do so by design (they keep working
against the tarball if it is ever unpacked). Comments, docstrings and prose
that only mentions a name are ignored; see legacy_reads.
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LEGACY_NAMES = ("trades.json", "journal.json", "account.json")
SCAN_DIRS = ("swingbot", "scripts")
SCAN_FILES = ("admin_ui.py",)
#: Importers that read the legacy files by design (spec "Legacy files, once").
ALLOWLIST = (
    "scripts/db/import_trades.py",
    "scripts/db/import_journal.py",
    "scripts/db/import_account.py",
    "scripts/db/parity_report.py",
)


def _names_a_legacy_file(text: str) -> bool:
    tail = text.replace("\\", "/").rsplit("/", 1)[-1]
    return tail in LEGACY_NAMES


def _bare_string_ids(tree: ast.AST) -> set[int]:
    """ids of string constants that are whole statements: docstrings and no-op strings."""
    return {id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)}


def legacy_reads(path: Path) -> list[tuple[int, str]]:
    """(line, literal) of every code string literal that is a path to a legacy file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    skip = _bare_string_ids(tree)
    return sorted((node.lineno, node.value) for node in ast.walk(tree)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and id(node) not in skip and _names_a_legacy_file(node.value))


def _scanned_files() -> list[Path]:
    files = [p for d in SCAN_DIRS for p in sorted((REPO / d).rglob("*.py"))]
    return files + [REPO / name for name in SCAN_FILES]


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _sample(tmp_path: Path, source: str) -> Path:
    path = tmp_path / "sample.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


@pytest.mark.parametrize("source", [
    'open("data/trades.json")\n',
    'import os\np = os.path.join(DATA_DIR, "journal.json")\n',
    'from pathlib import Path\np = Path(DATA_DIR) / "account.json"\n',
    'p = f"{DATA_DIR}/trades.json"\n',
    'NAME = "journal.json"\n',
    'p = "C:\\\\data\\\\account.json"\n',
])
def test_a_path_literal_is_found(tmp_path, source):
    assert len(legacy_reads(_sample(tmp_path, source))) == 1


@pytest.mark.parametrize("source", [
    '"""Reads data/trades.json once."""\n',
    'def f():\n    """journal.json"""\n    return 1\n',
    'class C:\n    """account.json"""\n',
    '# open("data/trades.json")\nx = 1\n',
    'help_text = "Seed value the first time data/account.json is created."\n',
    'x = "trades.json.bak"\n',
    'x = "mytrades.json"\n',
    'x = "plans.json"\n',
])
def test_docstrings_comments_and_prose_are_ignored(tmp_path, source):
    assert legacy_reads(_sample(tmp_path, source)) == []


def test_every_scanned_path_and_allowlisted_importer_exists():
    for path in _scanned_files():
        assert path.is_file(), path
    for rel in ALLOWLIST:
        assert (REPO / rel).is_file(), rel


def test_the_allowlisted_importers_are_what_the_rule_finds():
    """Keeps the allowlist honest: an importer that stops reading the file leaves it."""
    for rel in ALLOWLIST:
        assert legacy_reads(REPO / rel), f"{rel} no longer reads a legacy file; drop it from ALLOWLIST"


def test_no_code_path_opens_a_legacy_json_file():
    found = {_rel(path): reads for path in _scanned_files()
             if _rel(path) not in ALLOWLIST and (reads := legacy_reads(path))}
    assert found == {}, (
        "code reads a legacy JSON file the archiver is about to remove; read the store's "
        f"repository instead, or (an importer only) add it to ALLOWLIST: {found}")
```

- [ ] **Step 2: Run the test**

Run: `python scripts/dev/testrun.py file tests/infra/test_no_legacy_json_readers.py`
Expected: every test passes, `0 failed` (the tree already has no reader outside the allowlist).

- [ ] **Step 3: Prove the scan is load-bearing**

Temporarily add the line `_LEGACY_PROBE = "trades.json"` to the bottom of `swingbot/config.py` and re-run
`python -m pytest tests/infra/test_no_legacy_json_readers.py::test_no_code_path_opens_a_legacy_json_file -q`.
Expected: FAIL naming `swingbot/config.py`. Remove the line, re-run the file green, and confirm `git diff --stat swingbot/config.py` is empty.

If Step 2 instead fails on real code (a reader was added since this plan was written), that reader is moved onto its store's repository in this task -- the archiver (V264-11) must not run while anything reads the files. If the fix is not a one-line swap, stop and report `BLOCKED:` with the file and line.

- [ ] **Step 4: Commit**

```bash
git add tests/infra/test_no_legacy_json_readers.py
git commit -m "test(v264): no code path opens the legacy trades/journal/account JSON files (V264-10)"
```

### Task V264-11: One-shot legacy archiver

**Model:** sonnet — a stdlib CLI that deletes files only after a verified archive; the code and the failure cases are specified below.

**Files:**
- Create: `scripts/ops/archive_legacy_data.py`
- Create: `tests/scripts/test_archive_legacy_data.py` (suite `tooling`)

**Interfaces:**
- Consumes: nothing from other tasks; runs after V264-10 is green (spec order).
- Produces: `ARCHIVE_REL = "backups/legacy/legacy-data-2026-12.tar.gz"`; `LEGACY_NAMES = ("trades.json", "journal.json", "account.json")`; `BACKUP_DIR_GLOB = "_backup_202608*"`; `legacy_paths(root: Path) -> list[Path]`; `expected_sizes(root: Path, paths: Sequence[Path]) -> dict[str, int]` (archive name -> size of every file); `verify(archive: Path, expected: Mapping[str, int]) -> list[str]` (problems; empty means good); `main(argv=None) -> int`; CLI `python3 scripts/ops/archive_legacy_data.py --dry-run | --apply [--root DIR]`. V264-19 runs it on the VM host via `mirror-prod`.

What it archives (decision at the top of this part, from the production
listing of `/opt/swing-bot/data` on 2026-12-04): the three live legacy files,
every `trades.json.*` / `journal.json.*` / `account.json.*` copy (34 on
production: `.bak-*`, `.predeploy-*`, `.recover-*`), and the four
`data/_backup_202608*` folders (`_backup_20260803_oom`,
`_backup_20260804_184303_prereconcile`, `_backup_20260804_184526_postdamage`,
`_backup_20260804_190554_predeploy_ff`), whole. Archive member names are
paths relative to `--root` (`data/trades.json`, `data/_backup_20260803_oom/...`).

Flow of `--apply`: refuse (exit 1) if the archive already exists -- never
overwrite it; write the tarball to `<archive>.tmp`; `verify` it opens and lists
every expected file at its size; on any problem delete the temp archive, delete
**nothing** else and exit 1; otherwise `os.replace` it into place, then delete
the loose files and folders. A rerun finds nothing and exits 0. Stdlib only
(it runs under the host's `python3`, where `/opt/swing-bot/data` is root-owned:
run it with `sudo`).

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_archive_legacy_data.py`:

```python
"""scripts/ops/archive_legacy_data.py: dry run lists; apply archives, verifies, deletes."""
import ast
import importlib.util
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ops" / "archive_legacy_data.py"
_spec = importlib.util.spec_from_file_location("archive_legacy_data", SCRIPT)
arch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(arch)


@pytest.fixture
def root(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    for name, size in [("trades.json", 300), ("journal.json", 200), ("account.json", 100),
                       ("trades.json.bak-20260805-153319", 50),
                       ("account.json.predeploy-20260806-080147", 40),
                       ("journal.json.recover-20260805-183128", 30)]:
        (data / name).write_bytes(b"j" * size)
    backup = data / "_backup_20260803_oom" / "nested"
    backup.mkdir(parents=True)
    (backup / "trades.json").write_bytes(b"b" * 20)
    (data / "_backup_20260804_184303_prereconcile").mkdir()
    (data / "_backup_20260804_184303_prereconcile" / "state.json").write_bytes(b"s" * 10)
    # out of scope: must survive every run
    for name in ("watchlist.json", "plans.json.bak-20260805-153319", "state.json.bak-20260806-150045"):
        (data / name).write_bytes(b"k")
    (data / "_backup_20260901_other").mkdir()
    return tmp_path


def _survivors(root):
    data = root / "data"
    return sorted(p.name for p in data.iterdir())


def test_legacy_paths_are_the_three_names_their_copies_and_the_august_folders(root):
    names = [p.relative_to(root).as_posix() for p in arch.legacy_paths(root)]
    assert names == sorted([
        "data/_backup_20260803_oom", "data/_backup_20260804_184303_prereconcile",
        "data/account.json", "data/account.json.predeploy-20260806-080147",
        "data/journal.json", "data/journal.json.recover-20260805-183128",
        "data/trades.json", "data/trades.json.bak-20260805-153319"])


def test_expected_sizes_list_every_file_inside_the_folders(root):
    sizes = arch.expected_sizes(root, arch.legacy_paths(root))
    assert sizes["data/_backup_20260803_oom/nested/trades.json"] == 20
    assert sizes["data/trades.json"] == 300 and len(sizes) == 8


def test_dry_run_lists_and_touches_nothing(root, capsys):
    before = _survivors(root)
    assert arch.main(["--dry-run", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "data/trades.json" in out and "8 path(s), 8 file(s), 750 bytes" in out
    assert _survivors(root) == before and not (root / arch.ARCHIVE_REL).exists()


def test_apply_archives_verifies_and_deletes(root):
    expected = arch.expected_sizes(root, arch.legacy_paths(root))
    assert arch.main(["--apply", "--root", str(root)]) == 0
    archive = root / arch.ARCHIVE_REL
    with tarfile.open(archive, "r:gz") as tar:
        members = {m.name: m.size for m in tar.getmembers() if m.isfile()}
    assert members == expected
    assert _survivors(root) == ["_backup_20260901_other", "plans.json.bak-20260805-153319",
                                "state.json.bak-20260806-150045", "watchlist.json"]
    assert not archive.with_name(archive.name + ".tmp").exists()


def test_rerun_after_apply_is_a_no_op(root, capsys):
    assert arch.main(["--apply", "--root", str(root)]) == 0
    archive = root / arch.ARCHIVE_REL
    stamp = archive.stat().st_mtime_ns
    assert arch.main(["--apply", "--root", str(root)]) == 0
    assert "nothing to archive" in capsys.readouterr().out
    assert archive.stat().st_mtime_ns == stamp


def test_a_truncated_archive_deletes_nothing_and_exits_non_zero(root, monkeypatch):
    real_write = arch._write_archive

    def truncating(root_dir, paths, target):
        real_write(root_dir, paths, target)
        data = target.read_bytes()
        target.write_bytes(data[: len(data) // 2])
    monkeypatch.setattr(arch, "_write_archive", truncating)
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert _survivors(root) == before
    archive = root / arch.ARCHIVE_REL
    assert not archive.exists() and not archive.with_name(archive.name + ".tmp").exists()


def test_verify_reports_missing_and_mismatched_files(tmp_path):
    src = tmp_path / "a.json"
    src.write_bytes(b"x" * 5)
    archive = tmp_path / "t.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(src, arcname="data/a.json")
    assert arch.verify(archive, {"data/a.json": 5}) == []
    problems = arch.verify(archive, {"data/a.json": 6, "data/b.json": 1})
    assert any("size mismatch: data/a.json" in p for p in problems)
    assert any("missing from archive: data/b.json" in p for p in problems)


def test_verify_reports_an_archive_that_does_not_open(tmp_path):
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a gzip stream")
    assert arch.verify(bad, {"data/a.json": 1})[0].startswith("archive does not open")


def test_an_existing_archive_is_never_overwritten(root):
    archive = root / arch.ARCHIVE_REL
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"older archive")
    before = _survivors(root)
    assert arch.main(["--apply", "--root", str(root)]) == 1
    assert archive.read_bytes() == b"older archive" and _survivors(root) == before


@pytest.mark.parametrize("argv", [[], ["--dry-run", "--apply"]])
def test_exactly_one_mode_is_required(argv):
    with pytest.raises(SystemExit) as exc:
        arch.main(argv)
    assert exc.value.code == 2


def test_the_script_is_stdlib_only():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    modules = {alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import)
               for alias in node.names}
    modules |= {node.module.split(".")[0] for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module}
    assert "swingbot" not in modules
    assert modules <= {"__future__", "argparse", "os", "shutil", "sys", "tarfile", "zlib",
                       "pathlib", "typing"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_archive_legacy_data.py`
Expected: collection error, `FileNotFoundError` for `scripts/ops/archive_legacy_data.py`.

- [ ] **Step 3: Write the implementation**

Create `scripts/ops/archive_legacy_data.py`:

```python
#!/usr/bin/env python3
"""v264: archive the legacy JSON files once, verify the archive, then delete the loose copies.

    sudo python3 scripts/ops/archive_legacy_data.py --dry-run
    sudo python3 scripts/ops/archive_legacy_data.py --apply

Archives data/{trades,journal,account}.json, every copy of them
(data/<name>.json.*: .bak-, .predeploy-, .recover-) and the data/_backup_202608*
folders into backups/legacy/legacy-data-2026-12.tar.gz. Every store has been
Postgres-only since v116; tests/infra/test_no_legacy_json_readers.py proves no
code reads these files. The archive is verified (it opens and lists every file
at its size) before anything is deleted; a failed verification deletes nothing
and exits 1, and an existing archive is never overwritten. A rerun after
--apply finds nothing and exits 0. Stdlib only: runs under the host's python3.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tarfile
import zlib
from pathlib import Path
from typing import Mapping, Sequence

ARCHIVE_REL = "backups/legacy/legacy-data-2026-12.tar.gz"
LEGACY_NAMES = ("trades.json", "journal.json", "account.json")
BACKUP_DIR_GLOB = "_backup_202608*"
DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def legacy_paths(root: Path) -> list[Path]:
    """The loose legacy files and folders under root/data, sorted; empty when none are left."""
    data = Path(root) / "data"
    if not data.is_dir():
        return []
    found: set[Path] = set()
    for name in LEGACY_NAMES:
        found.update(p for p in data.glob(name) if p.is_file())
        found.update(p for p in data.glob(f"{name}.*") if p.is_file())
    found.update(p for p in data.glob(BACKUP_DIR_GLOB) if p.is_dir())
    return sorted(found)


def _files_under(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for p in path.rglob("*") if p.is_file())


def expected_sizes(root: Path, paths: Sequence[Path]) -> dict[str, int]:
    """Archive member name (relative to root, POSIX) -> size, for every file to archive."""
    return {p.relative_to(root).as_posix(): p.stat().st_size
            for path in paths for p in _files_under(path)}


def verify(archive: Path, expected: Mapping[str, int]) -> list[str]:
    """Problems found; an empty list means every expected file is in the archive at its size."""
    try:
        with tarfile.open(archive, "r:gz") as tar:
            members = {m.name: m.size for m in tar.getmembers() if m.isfile()}
    except (OSError, EOFError, tarfile.TarError, zlib.error) as exc:
        return [f"archive does not open: {type(exc).__name__}: {exc}"]
    problems = []
    for name, size in sorted(expected.items()):
        if name not in members:
            problems.append(f"missing from archive: {name}")
        elif members[name] != size:
            problems.append(f"size mismatch: {name} archive={members[name]} disk={size}")
    return problems


def _write_archive(root: Path, paths: Sequence[Path], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(target, "w:gz") as tar:
        for path in paths:
            tar.add(path, arcname=path.relative_to(root).as_posix())


def _delete(paths: Sequence[Path]) -> None:
    for path in paths:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()


def _dry_run(root: Path, paths: Sequence[Path]) -> int:
    sizes = expected_sizes(root, paths)
    for path in paths:
        print(f"would archive {path.relative_to(root).as_posix()}{'/' if path.is_dir() else ''}")
    print(f"{len(paths)} path(s), {len(sizes)} file(s), {sum(sizes.values())} bytes -> {ARCHIVE_REL}")
    return 0


def _apply(root: Path, paths: Sequence[Path]) -> int:
    archive = root / ARCHIVE_REL
    if archive.exists():
        print(f"refusing: {ARCHIVE_REL} already exists; move it aside first", file=sys.stderr)
        return 1
    expected = expected_sizes(root, paths)
    tmp = archive.with_name(archive.name + ".tmp")
    _write_archive(root, paths, tmp)
    problems = verify(tmp, expected)
    if problems:
        tmp.unlink(missing_ok=True)
        print("verification failed, nothing deleted:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    os.replace(tmp, archive)
    _delete(paths)
    print(f"archived {len(expected)} file(s), {sum(expected.values())} bytes to {ARCHIVE_REL}; "
          f"deleted {len(paths)} path(s)")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Archive the legacy JSON files once, then delete them.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="list what would be archived")
    mode.add_argument("--apply", action="store_true", help="archive, verify, then delete")
    parser.add_argument("--root", default=str(DEFAULT_ROOT), help="project root (default: this checkout)")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    paths = legacy_paths(root)
    if not paths:
        print("nothing to archive")
        return 0
    return _dry_run(root, paths) if args.dry_run else _apply(root, paths)


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_archive_legacy_data.py`
Expected: every test passes, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (no function above 6).

Local smoke, read-only: `python scripts/ops/archive_legacy_data.py --dry-run` lists this checkout's `data/account.json` and `data/journal.json` (and whatever else exists locally); do **not** run `--apply` on the dev machine -- production runs it in V264-19.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/archive_legacy_data.py tests/scripts/test_archive_legacy_data.py
git commit -m "feat(v264): one-shot legacy JSON archiver with verify-before-delete (V264-11)"
```
