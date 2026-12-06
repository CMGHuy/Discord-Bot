# v265 — Backup resilience, part 3: the pure freshness decision and the `heartbeat_watch.sh` backup step

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v265-backup-resilience-design.md](../specs/2026-12-02-v265-backup-resilience-design.md)
**Index:** [2026-12-06-v265-backup-resilience_0-index.md](2026-12-06-v265-backup-resilience_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Parallelisation`, the task ledger and `## Handoff` live there and bind every task below.

Tasks V265-7..V265-8. Order: V265-7 (needs no other task: it reads status files by contract only) then V265-8 (the shell step consumes V265-7's CLI and line protocol).

Python listings below separate top-level definitions with one blank line to keep this file compact; write them to disk with PEP 8's two.

Decisions this part fixes (beyond the index contracts and the "Decisions" lists of parts 1 and 2, which bind here too):

- `last_ok` in the watch state is the `finished` stamp of the last `ok` status the watch saw (not the wall-clock time it saw it), so a drill that passed 30 days ago and then skips for memory goes stale 5 days later, as the spec's "reported like a failure after 35 days" requires.
- The state's `bad` flag means "a notice is outstanding". It is set when a stale/fail notice is proposed, cleared only by an `ok` verdict (which proposes the one recovery line). An `unknown` or `skipped-memory` verdict inside its threshold leaves `bad` as it was: a vanished file never counts as a recovery.
- `LAST_PC_PULL_FAILED` (`<iso> <step>:rc=<n>`, never removed by a later good pull, per part 2) counts only when its stamp is strictly newer than `pc_pull.json`'s `finished`; a missing or unreadable `pc_pull.json` makes any marker count.
- Verdicts printed on `ITEM` lines: `ok`, `stale`, `fail`, `unknown`, `skipped-memory`; only `stale` and `fail` are bad. A `skipped-memory` or `unknown` item past its threshold prints `stale`, and its notice says why (low memory / no readable status file).
- Notice texts (all plain ASCII, no `"` or `\`, cut to 400 characters): `[swingbot ops] Backup STALE: <label> last succeeded <age> ago (threshold <age>).`, `[swingbot ops] Backup FAILED: <label> last run failed <age> ago (<detail>).`, `[swingbot ops] Backup STALE: <label> skipped for low memory|has no readable status file; no success seen for <age> (threshold <age>).`, `[swingbot ops] Backup RECOVERED: <label> is fresh again (last success <age> ago).`; a PC pull notice appends ` Last failed pull: <reason>.`. Ages print as `<n>h` under 48 h, else `<d>d <h>h`.
- `EVENT` lines go with `POST` lines only (one per notice, one per recovery), so events never outnumber notices. The weekday filter lives in the shell (`date -u +%u` ≤ 5, with the test seam `BACKUP_WATCH_NOW`), the helper prints `EVENT` lines on any day.
- The shell step runs on the cron run only (never under `--dry-run` or `--test`), after the monitor check, as `backup_check || record "<iso> backup verdict=error action=none"`; it can never change the heartbeat line, either existing state file or the exit code. Its log lines go to the same `logs/heartbeat_watch.log` through `record`, one per item on evaluated runs only (none on `SKIP not-due` runs): `<iso> backup <job> verdict=<v> age_h=<n> action=none` or `... action=post delivered=yes|failed|no-webhook`.
- The shell commits `<state>.next` over `logs/backup_watch.state` only when every `POST` of the run was delivered; otherwise it deletes `.next` and the next five-minute run re-evaluates and retries. A partly failed run may therefore repeat a notice that did land; accepted (it needs a webhook outage).
- The helper path is `"$(dirname "$0")/backup_watch.py"` (cron runs the script by its absolute path); `emit_event.py` is looked up under `$ROOT/scripts/ops/` and run with `"$BACKUP_WATCH_PY"`, so a test root can carry a fake one.

---

# Phase 3 — Freshness watch

### Task V265-7: Pure backup freshness decision `backup_watch.py`

**Model:** sonnet — one new stdlib-only module with a pure decision function and its unit tests; every threshold, verdict and line shape is pinned by the index and this part's decisions.

**Files:**
- Create: `scripts/ops/backup_watch.py`
- Create: `tests/scripts/test_backup_watch.py`

**Interfaces:**
- Consumes: status files `<status dir>/<job>.json` = `{"job", "finished": "YYYY-MM-DDTHH:MM:SSZ", "outcome": "ok"|"fail"|"skipped-memory", "detail"}` (V265-1 format; written by V265-2/3/4/9, by contract only: none needs to exist for this task).
- Produces: `Item(job: str, label: str, max_age: timedelta)` frozen dataclass; `ITEMS: tuple[Item, ...]`; `Status(job: str, finished: datetime | None, outcome: str, detail: str)`; `read_status(path: Path) -> Status`; `load_state(path: Path) -> dict`; `decide(statuses: dict[str, Status], state: dict, now: datetime, pc_reason: str = "") -> Decision`; `Decision(lines: list[str], state: dict, due: bool)`; helpers `parse_iso(text) -> datetime | None`, `iso(when) -> str`, `clean(text, limit=200) -> str`. V265-7b adds `pc_failure_reason` and the CLI to this same file; V265-8 consumes the CLI.

Background for the implementer: the VM's backup jobs each leave one status file (part 1); the host's five-minute `heartbeat_watch.sh` will ask this helper, once an hour, whether any backup is stale or failed and what to post (V265-8 does the posting). Everything that decides lives here as pure functions over small JSON files, so it is unit-tested without cron, Discord or a VM. The helper never posts and imports the stdlib only, because it runs under the host's `python3`, outside the bot image (keep it Python 3.8-compatible: `from __future__ import annotations`, no `match`, no `str.removeprefix`). Thresholds are "age strictly greater than", from the spec's table. The `last_ok`/`bad` semantics and the exact notice texts are in this part's "Decisions" list above. `decide` evaluates at most once an hour (`last_eval`), and when it does it returns the whole proposed next state; the caller decides whether to keep it.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_backup_watch.py`:

```python
"""scripts/ops/backup_watch.py (v265): the pure backup freshness decision that
heartbeat_watch.sh's backup step runs once an hour."""
import json
import pathlib
import sys
from datetime import datetime, timedelta, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HELPER = REPO / "scripts" / "ops" / "backup_watch.py"
sys.path.insert(0, str(HELPER.parent))
import backup_watch as bw  # noqa: E402

NOW = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)   # a Monday
HOUR, DAY = timedelta(hours=1), timedelta(days=1)
THRESHOLDS = {"pc_pull": 7 * DAY, "backup_db": 26 * HOUR, "pitr_backup": 26 * HOUR,
              "restic_hourly": 3 * HOUR, "pitr_verify": 35 * DAY, "pitr_drill": 35 * DAY}


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _fresh(at=NOW, **override):
    """Every job ok 30 minutes before `at`, with per-job Status overrides."""
    out = {job: bw.Status(job, at - timedelta(minutes=30), "ok", "") for job in THRESHOLDS}
    out.update(override)
    return out


def _empty():
    return {"last_eval": None, "items": {}}


def _posts(decision):
    return [line[5:] for line in decision.lines if line.startswith("POST ")]


def _item(decision, job):
    return next(line for line in decision.lines if line.startswith(f"ITEM {job} "))


def _write(folder, job, finished, outcome="ok", detail=""):
    folder.mkdir(parents=True, exist_ok=True)
    body = {"job": job, "finished": _iso(finished), "outcome": outcome, "detail": detail}
    (folder / f"{job}.json").write_text(json.dumps(body) + "\n", encoding="utf-8")


def test_the_item_table_is_the_spec_table():
    assert {i.job: i.max_age for i in bw.ITEMS} == THRESHOLDS
    assert bw.ITEMS[0].job == "pc_pull"
    for item in bw.ITEMS:
        assert item.label.isascii() and '"' not in item.label and "\\" not in item.label


def test_a_status_file_is_parsed_and_its_detail_cleaned(tmp_path):
    _write(tmp_path, "pitr_verify", NOW - DAY, "fail", 'verdict FAIL:restic "x"\\')
    s = bw.read_status(tmp_path / "pitr_verify.json")
    assert (s.job, s.finished, s.outcome) == ("pitr_verify", NOW - DAY, "fail")
    assert s.detail == "verdict FAIL:restic -x--"


@pytest.mark.parametrize("body", [
    None, "{not json", "[]",
    '{"job": "other", "finished": "2026-12-07T11:00:00Z", "outcome": "ok", "detail": ""}',
    '{"job": "restic_hourly", "finished": "yesterday", "outcome": "ok", "detail": ""}',
    '{"job": "restic_hourly", "finished": "2026-12-07T11:00:00Z", "outcome": "maybe", "detail": ""}',
])
def test_a_missing_or_unreadable_status_is_unknown(tmp_path, body):
    path = tmp_path / "restic_hourly.json"
    if body is not None:
        path.write_text(body, encoding="utf-8")
    s = bw.read_status(path)
    assert (s.job, s.finished, s.outcome) == ("restic_hourly", None, "unknown")


@pytest.mark.parametrize("job", sorted(THRESHOLDS))
def test_thresholds_are_strictly_greater_than(job):
    at = bw.decide(_fresh(**{job: bw.Status(job, NOW - THRESHOLDS[job], "ok", "")}), _empty(), NOW)
    assert _item(at, job).startswith(f"ITEM {job} ok ") and _posts(at) == []
    past = THRESHOLDS[job] + timedelta(seconds=1)
    over = bw.decide(_fresh(**{job: bw.Status(job, NOW - past, "ok", "")}), _empty(), NOW)
    assert _item(over, job).startswith(f"ITEM {job} stale ")
    assert len(_posts(over)) == 1 and "Backup STALE:" in _posts(over)[0]
    assert f"EVENT {job} stale" in over.lines


def test_a_failed_run_is_bad_at_once_and_names_its_detail():
    d = bw.decide(_fresh(pitr_verify=bw.Status("pitr_verify", NOW - HOUR, "fail",
                                               "verdict FAIL:restic")), _empty(), NOW)
    assert _item(d, "pitr_verify") == "ITEM pitr_verify fail age_h=1"
    assert _posts(d) == ["[swingbot ops] Backup FAILED: monthly verify last run failed 1h ago "
                         "(verdict FAIL:restic)."]
    assert "EVENT pitr_verify fail" in d.lines


def test_one_notice_per_utc_day_while_bad():
    stale = _fresh(restic_hourly=bw.Status("restic_hourly", NOW - 5 * HOUR, "ok", ""))
    first = bw.decide(stale, _empty(), NOW)
    assert _posts(first) == ["[swingbot ops] Backup STALE: restic last succeeded 5h ago (threshold 3h)."]
    later = bw.decide(stale, first.state, NOW + 2 * HOUR)
    assert later.due and _posts(later) == [] and "ITEM restic_hourly stale age_h=7" in later.lines
    tomorrow = bw.decide(stale, later.state, NOW + DAY)
    assert sum("restic" in p for p in _posts(tomorrow)) == 1
    assert tomorrow.state["items"]["restic_hourly"]["notified_day"] == "2026-12-08"


def test_one_all_clear_when_it_heals():
    stale = _fresh(restic_hourly=bw.Status("restic_hourly", NOW - 5 * HOUR, "ok", ""))
    bad = bw.decide(stale, _empty(), NOW)
    assert bad.state["items"]["restic_hourly"]["bad"] is True
    healed = bw.decide(_fresh(restic_hourly=bw.Status("restic_hourly", NOW + timedelta(minutes=30), "ok", "")),
                       bad.state, NOW + HOUR)
    assert _posts(healed) == ["[swingbot ops] Backup RECOVERED: restic is fresh again (last success 0h ago)."]
    assert "EVENT restic_hourly ok" in healed.lines
    assert healed.state["items"]["restic_hourly"] == {
        "bad": False, "notified_day": None, "last_ok": _iso(NOW + timedelta(minutes=30)),
        "first_seen": _iso(NOW)}
    assert _posts(bw.decide(_fresh(at=NOW + 2 * HOUR), healed.state, NOW + 2 * HOUR)) == []


def test_within_the_hour_nothing_is_evaluated():
    first = bw.decide(_fresh(), _empty(), NOW)
    assert first.due and first.state["last_eval"] == "2026-12-07T12:00:00Z"
    soon = bw.decide(_fresh(), first.state, NOW + timedelta(minutes=59))
    assert soon.lines == ["SKIP not-due"] and soon.due is False and soon.state is first.state
    assert bw.decide(_fresh(), first.state, NOW + HOUR).due


def test_unknown_waits_its_threshold_from_first_sight_then_goes_stale():
    missing = _fresh(restic_hourly=bw.Status("restic_hourly", None, "unknown", ""))
    first = bw.decide(missing, _empty(), NOW)
    assert _item(first, "restic_hourly") == "ITEM restic_hourly unknown age_h=0" and _posts(first) == []
    assert first.state["items"]["restic_hourly"]["first_seen"] == "2026-12-07T12:00:00Z"
    late = bw.decide(missing, first.state, NOW + 3 * HOUR + timedelta(seconds=1))
    assert _posts(late) == ["[swingbot ops] Backup STALE: restic has no readable status file; "
                            "no success seen for 3h (threshold 3h)."]


def test_a_memory_skip_ages_from_the_last_ok_the_watch_saw():
    passed = _fresh(pitr_drill=bw.Status("pitr_drill", NOW - 30 * DAY, "ok", "verdict PASS"))
    seen = bw.decide(passed, _empty(), NOW)
    assert seen.state["items"]["pitr_drill"]["last_ok"] == _iso(NOW - 30 * DAY)
    skipped = bw.Status("pitr_drill", NOW + DAY, "skipped-memory", "avail_mb=600")
    quiet = bw.decide(_fresh(at=NOW + 4 * DAY, pitr_drill=skipped), seen.state, NOW + 4 * DAY)
    assert _item(quiet, "pitr_drill").startswith("ITEM pitr_drill skipped-memory ") and _posts(quiet) == []
    loud = bw.decide(_fresh(at=NOW + 6 * DAY, pitr_drill=skipped), quiet.state, NOW + 6 * DAY)
    assert _posts(loud) == ["[swingbot ops] Backup STALE: restore drill skipped for low memory; "
                            "no success seen for 36d 0h (threshold 35d 0h)."]


def test_a_vanished_file_is_not_a_recovery():
    failed = bw.decide(_fresh(backup_db=bw.Status("backup_db", NOW - HOUR, "fail", "dump empty")),
                       _empty(), NOW)
    gone = bw.decide(_fresh(backup_db=bw.Status("backup_db", None, "unknown", "")), failed.state, NOW + HOUR)
    assert _posts(gone) == [] and gone.state["items"]["backup_db"]["bad"] is True


def test_state_survives_a_restart_without_renotifying(tmp_path):
    old = bw.Status("pc_pull", NOW - 8 * DAY, "ok", "1 " + "a" * 64)
    first = bw.decide(_fresh(pc_pull=old), _empty(), NOW)
    assert len(_posts(first)) == 1
    state_file = tmp_path / "backup_watch.state"
    state_file.write_text(json.dumps(first.state), encoding="utf-8")
    again = bw.decide(_fresh(at=NOW + 3 * HOUR, pc_pull=old), bw.load_state(state_file), NOW + 3 * HOUR)
    assert again.due and _posts(again) == []


def test_a_garbled_state_file_starts_over(tmp_path):
    state_file = tmp_path / "backup_watch.state"
    state_file.write_text("ok\n", encoding="utf-8")
    assert bw.load_state(state_file) == _empty()
    state_file.write_text('{"last_eval": null, "items": {"pc_pull": 3}}', encoding="utf-8")
    assert bw.load_state(state_file) == _empty()
    assert bw.load_state(tmp_path / "absent.state") == _empty()


def test_a_stale_pc_pull_notice_carries_the_failure_reason():
    stale = _fresh(pc_pull=bw.Status("pc_pull", NOW - 8 * DAY, "ok", ""))
    d = bw.decide(stale, _empty(), NOW, pc_reason="stream:rc=255")
    assert _posts(d) == ["[swingbot ops] Backup STALE: PC pull last succeeded 8d 0h ago "
                         "(threshold 7d 0h). Last failed pull: stream:rc=255."]
    other = bw.decide(_fresh(restic_hourly=bw.Status("restic_hourly", NOW - 4 * HOUR, "ok", "")),
                      _empty(), NOW, pc_reason="stream:rc=255")
    assert "Last failed pull" not in _posts(other)[0]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py`
Expected: collection error, `ModuleNotFoundError: No module named 'backup_watch'`.

- [ ] **Step 3: Write the module**

Create `scripts/ops/backup_watch.py` (LF line endings):

```python
#!/usr/bin/env python3
"""v265 backup freshness watch: the pure decision behind heartbeat_watch.sh's backup step.

Reads only backups/status/<job>.json (written by scripts/ops/write_status.sh),
the VM marker backups/LAST_PC_PULL_FAILED and its own state file
logs/backup_watch.state, and prints one line per decision for the shell:

  SKIP not-due                     evaluated less than an hour ago; nothing else follows
  ITEM <job> <verdict> age_h=<n>   one per item; verdict ok|stale|fail|unknown|skipped-memory
  POST <text>                      one webhook notice (plain ASCII, no quote or backslash)
  EVENT <job> <stale|fail|ok>      one best-effort backup.job event (the shell filters weekdays)

The proposed next state goes to <state>.next; the shell renames it over the
state only when every POST was delivered, so an undelivered notice is retried.
Stdlib only: it runs under the VM host's python3, outside the bot image.

Owner: the partner (ops). Lives as long as the backups it watches (v265).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ISO = "%Y-%m-%dT%H:%M:%SZ"
OUTCOMES = ("ok", "fail", "skipped-memory")
BAD = ("stale", "fail")
EVAL_EVERY = timedelta(hours=1)
HEAD = "[swingbot ops] Backup"


@dataclass(frozen=True)
class Item:
    job: str
    label: str
    max_age: timedelta


ITEMS: tuple[Item, ...] = (
    Item("pc_pull", "PC pull", timedelta(days=7)),
    Item("backup_db", "pg_dump (03:00 cron)", timedelta(hours=26)),
    Item("pitr_backup", "pgBackRest", timedelta(hours=26)),
    Item("restic_hourly", "restic", timedelta(hours=3)),
    Item("pitr_verify", "monthly verify", timedelta(days=35)),
    Item("pitr_drill", "restore drill", timedelta(days=35)),
)


@dataclass(frozen=True)
class Status:
    job: str
    finished: datetime | None
    outcome: str   # ok | fail | skipped-memory | unknown
    detail: str


@dataclass
class Decision:
    lines: list[str]
    state: dict
    due: bool


def parse_iso(text) -> datetime | None:
    try:
        return datetime.strptime(str(text), ISO).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def iso(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime(ISO)


def clean(text, limit: int = 200) -> str:
    """Printable ASCII without quote or backslash: post() puts the text inside JSON."""
    return "".join(c if " " <= c <= "~" and c not in '"\\' else "-" for c in str(text))[:limit]


def read_status(path: Path) -> Status:
    """One status file; missing, unreadable or malformed is outcome `unknown`."""
    unknown = Status(path.stem, None, "unknown", "")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return unknown
    if not isinstance(data, dict) or data.get("job") != path.stem:
        return unknown
    finished = parse_iso(data.get("finished"))
    if finished is None or data.get("outcome") not in OUTCOMES:
        return unknown
    return Status(path.stem, finished, data["outcome"], clean(data.get("detail", "")))


def empty_state() -> dict:
    return {"last_eval": None, "items": {}}


def load_state(path: Path) -> dict:
    """The watch state, or a fresh one when it is missing or not the expected shape."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_state()
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return empty_state()
    if not all(isinstance(v, dict) for v in data["items"].values()):
        return empty_state()
    return {"last_eval": data.get("last_eval"), "items": dict(data["items"])}


def fmt_age(age: timedelta) -> str:
    hours = int(age.total_seconds() // 3600)
    return f"{hours}h" if hours < 48 else f"{hours // 24}d {hours % 24}h"


def judge(item: Item, status: Status, entry: dict, now: datetime) -> tuple[str, timedelta]:
    """(verdict, age). ok/fail age from the run itself; skipped/unknown from the last ok seen."""
    if status.outcome in ("ok", "fail"):
        age = max(now - status.finished, timedelta(0))
        if status.outcome == "fail":
            return "fail", age
        return ("stale" if age > item.max_age else "ok"), age
    since = parse_iso(entry.get("last_ok")) or parse_iso(entry.get("first_seen")) or now
    age = max(now - since, timedelta(0))
    return ("stale" if age > item.max_age else status.outcome), age


def notice(item: Item, status: Status, verdict: str, age: timedelta, pc_reason: str) -> str:
    limit = fmt_age(item.max_age)
    if verdict == "fail":
        text = f"{HEAD} FAILED: {item.label} last run failed {fmt_age(age)} ago ({status.detail or 'no detail'})."
    elif status.outcome == "ok":
        text = f"{HEAD} STALE: {item.label} last succeeded {fmt_age(age)} ago (threshold {limit})."
    else:
        why = "skipped for low memory" if status.outcome == "skipped-memory" else "has no readable status file"
        text = f"{HEAD} STALE: {item.label} {why}; no success seen for {fmt_age(age)} (threshold {limit})."
    if item.job == "pc_pull" and pc_reason:
        text += f" Last failed pull: {pc_reason}."
    return clean(text, 400)


def recovery(item: Item, age: timedelta) -> str:
    return clean(f"{HEAD} RECOVERED: {item.label} is fresh again (last success {fmt_age(age)} ago).", 400)


def _step(item: Item, status: Status, entry: dict, now: datetime, pc_reason: str) -> tuple[list[str], dict]:
    """One item: its ITEM line, its POST/EVENT lines when due, and its next state entry."""
    entry = {"bad": bool(entry.get("bad")), "notified_day": entry.get("notified_day"),
             "last_ok": entry.get("last_ok"), "first_seen": entry.get("first_seen") or iso(now)}
    if status.outcome == "ok":
        entry["last_ok"] = iso(status.finished)
    verdict, age = judge(item, status, entry, now)
    lines = [f"ITEM {item.job} {verdict} age_h={int(age.total_seconds() // 3600)}"]
    today = now.date().isoformat()
    if verdict in BAD and entry["notified_day"] != today:
        lines += [f"POST {notice(item, status, verdict, age, pc_reason)}", f"EVENT {item.job} {verdict}"]
        entry.update(bad=True, notified_day=today)
    elif verdict == "ok" and entry["bad"]:
        lines += [f"POST {recovery(item, age)}", f"EVENT {item.job} ok"]
        entry.update(bad=False, notified_day=None)
    return lines, entry


def _due(state: dict, now: datetime) -> bool:
    last = parse_iso(state.get("last_eval"))
    return last is None or last > now or now - last >= EVAL_EVERY


def decide(statuses: dict[str, Status], state: dict, now: datetime, pc_reason: str = "") -> Decision:
    """Hourly verdicts for every item; one notice per item per UTC day, one recovery line."""
    if not _due(state, now):
        return Decision(["SKIP not-due"], state, False)
    lines: list[str] = []
    items = dict(state.get("items") or {})
    for item in ITEMS:
        status = statuses.get(item.job) or Status(item.job, None, "unknown", "")
        item_lines, items[item.job] = _step(item, status, items.get(item.job) or {}, now, pc_reason)
        lines += item_lines
    return Decision(lines, {"last_eval": iso(now), "items": items}, True)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py`
Expected: all pass, `0 failed`.

Then check complexity and the stdlib-only rule:

```bash
python -m radon cc -s -n C scripts/ops/backup_watch.py
git grep -n "^import\|^from" scripts/ops/backup_watch.py
```
Expected: radon prints nothing (every function below grade C, so under 15); the imports are `__future__`, `json`, `dataclasses`, `datetime`, `pathlib` only.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/backup_watch.py tests/scripts/test_backup_watch.py
git commit -m "feat(v265): pure backup freshness decision (backup_watch.py)"
```

### Task V265-7b: `backup_watch.py` PC failure reason and CLI

**Model:** sonnet — two small additions to the module V265-7 created (a marker reader and an argparse CLI that writes `<state>.next` atomically) with subprocess tests; contracts pinned by the ledger row of V265-7.

**Files:**
- Modify: `scripts/ops/backup_watch.py` (created by V265-7)
- Modify: `tests/scripts/test_backup_watch.py` (created by V265-7)

**Interfaces:**
- Consumes: from V265-7, in the same file: `ITEMS`, `Status`, `read_status`, `load_state`, `decide`, `Decision`, `parse_iso`, `clean`. VM marker `backups/LAST_PC_PULL_FAILED` = `<iso> <step>:rc=<n>` (V265-4 REMOTE `mark fail`; written through a temp file and `mv`; never removed by a later good pull).
- Produces (consumed by V265-8): `pc_failure_reason(backups_dir: Path, ok_finished: datetime | None) -> str`; `write_next(state_path: Path, state: dict) -> Path`; `main(argv: list[str] | None = None) -> int`; CLI `python3 scripts/ops/backup_watch.py --status-dir DIR --backups-dir DIR --state FILE [--now YYYY-MM-DDTHH:MM:SSZ]` → stdout `SKIP not-due` alone, or `ITEM <job> <verdict> age_h=<n>` per item in `ITEMS` order, each followed by its `POST <text>` and `EVENT <job> <stale|fail|ok>` when it has one; writes `<state>.next` (one JSON line, LF, via `<state>.next.tmp` + `os.replace`) only on an evaluated run and never touches `<state>` itself; exit 0, or 2 on bad arguments (argparse) or an unparseable `--now`.

Background for the implementer: V265-7 built the pure decision; this task gives it a command line the shell can call (V265-8) and the one extra input the PC pull notice needs. The PC reports a failed pull by writing `LAST_PC_PULL_FAILED` on the VM, and part 2 decided a later good pull never removes that file, so the reason is shown only when the marker's stamp is strictly newer than `pc_pull.json`'s `finished` (or when there is no readable `pc_pull.json` at all). The CLI must not write the real state file: the shell commits `<state>.next` only after every notice was delivered, which is how an undelivered notice gets retried. `--now` exists for tests; production runs without it.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_backup_watch.py` (and add `import subprocess` to its imports, after `import pathlib`):

```python
def test_the_pc_failure_reason_counts_only_when_newer_than_the_last_good_pull(tmp_path):
    (tmp_path / "LAST_PC_PULL_FAILED").write_text("2026-12-05T09:00:07Z verify:rc=1\n", encoding="utf-8")
    assert bw.pc_failure_reason(tmp_path, NOW - 3 * DAY) == "verify:rc=1"
    assert bw.pc_failure_reason(tmp_path, None) == "verify:rc=1"
    assert bw.pc_failure_reason(tmp_path, NOW - DAY) == ""
    assert bw.pc_failure_reason(tmp_path, datetime(2026, 12, 5, 9, 0, 7, tzinfo=timezone.utc)) == ""
    assert bw.pc_failure_reason(tmp_path / "nowhere", None) == ""


@pytest.mark.parametrize("text", ["garbage\n", "2026-12-05T09:00:07Z\n", "", "yesterday stream:rc=1\n"])
def test_a_malformed_failure_marker_gives_no_reason(tmp_path, text):
    (tmp_path / "LAST_PC_PULL_FAILED").write_text(text, encoding="utf-8")
    assert bw.pc_failure_reason(tmp_path, None) == ""


def test_the_failure_reason_is_cleaned_and_cut(tmp_path):
    (tmp_path / "LAST_PC_PULL_FAILED").write_text('2026-12-05T09:00:07Z a"b\\' + "x" * 300 + "\n",
                                                  encoding="utf-8")
    reason = bw.pc_failure_reason(tmp_path, None)
    assert reason.startswith("a-b-x") and len(reason) == 120


def _cli(tmp_path, *extra):
    args = ["--status-dir", str(tmp_path / "status"), "--backups-dir", str(tmp_path),
            "--state", str(tmp_path / "backup_watch.state"), *extra]
    return subprocess.run([sys.executable, str(HELPER), *args], capture_output=True, text=True,
                          timeout=60)


def test_the_cli_prints_the_line_protocol_and_proposes_the_state(tmp_path):
    for job in THRESHOLDS:
        _write(tmp_path / "status", job, NOW - timedelta(minutes=10))
    _write(tmp_path / "status", "restic_hourly", NOW - 4 * HOUR)
    r = _cli(tmp_path, "--now", _iso(NOW))
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert [l.split()[1] for l in lines if l.startswith("ITEM ")] == [i.job for i in bw.ITEMS]
    assert "ITEM restic_hourly stale age_h=4" in lines
    at = lines.index("ITEM restic_hourly stale age_h=4")
    assert lines[at + 1].startswith("POST [swingbot ops] Backup STALE: restic ")
    assert lines[at + 2] == "EVENT restic_hourly stale"
    assert sum(l.startswith("POST ") for l in lines) == 1
    nxt = tmp_path / "backup_watch.state.next"
    raw = nxt.read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw and raw.count(b"\n") == 1
    assert json.loads(raw)["last_eval"] == _iso(NOW)
    assert not (tmp_path / "backup_watch.state").exists()
    assert not (tmp_path / "backup_watch.state.next.tmp").exists()


def test_the_cli_skips_within_the_hour_and_proposes_nothing(tmp_path):
    _cli(tmp_path, "--now", _iso(NOW))
    nxt = tmp_path / "backup_watch.state.next"
    nxt.replace(tmp_path / "backup_watch.state")
    soon = _cli(tmp_path, "--now", _iso(NOW + timedelta(minutes=5)))
    assert soon.returncode == 0 and soon.stdout.splitlines() == ["SKIP not-due"]
    assert not nxt.exists()


def test_the_cli_names_the_pc_failure_when_it_is_newer(tmp_path):
    _write(tmp_path / "status", "pc_pull", NOW - 9 * DAY)
    (tmp_path / "LAST_PC_PULL_FAILED").write_text("2026-12-06T09:00:03Z stage:rc=255\n",
                                                  encoding="utf-8")
    r = _cli(tmp_path, "--now", _iso(NOW))
    post = next(l for l in r.stdout.splitlines() if "PC pull" in l)
    assert post.endswith("Last failed pull: stage:rc=255.")


def test_the_cli_refuses_bad_arguments(tmp_path):
    assert _cli(tmp_path, "--now", "noon").returncode == 2
    assert _cli(tmp_path, "--bogus").returncode == 2
    assert not (tmp_path / "backup_watch.state.next").exists()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py`
Expected: the new tests FAIL (`AttributeError: module 'backup_watch' has no attribute 'pc_failure_reason'`; the CLI tests find no output and exit 0 without a `.next`), V265-7's tests still pass.

- [ ] **Step 3: Add the reader and the CLI**

In `scripts/ops/backup_watch.py`, extend the docstring's usage with one line after the line-protocol block:

```python
  python3 scripts/ops/backup_watch.py --status-dir DIR --backups-dir DIR --state FILE [--now ISO]
```

Replace the import block with:

```python
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
```

Insert after `read_status`:

```python
def pc_failure_reason(backups_dir: Path, ok_finished: datetime | None) -> str:
    """The LAST_PC_PULL_FAILED reason when that marker is newer than the last
    verified pull, else ''. A good pull never removes the marker (v265 part 2)."""
    try:
        text = (backups_dir / "LAST_PC_PULL_FAILED").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""
    stamp, _, reason = text.partition(" ")
    failed = parse_iso(stamp)
    if failed is None or not reason.strip():
        return ""
    if ok_finished is not None and failed <= ok_finished:
        return ""
    return clean(reason.strip(), 120)
```

Append at the end of the file:

```python
def write_next(state_path: Path, state: dict) -> Path:
    """The proposed state as <state>.next (temp file + rename); <state> itself is the shell's."""
    nxt = state_path.with_name(state_path.name + ".next")
    tmp = nxt.with_name(nxt.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(state, sort_keys=True) + "\n")
    os.replace(tmp, nxt)
    return nxt


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="v265 backup freshness decision (heartbeat_watch.sh)")
    p.add_argument("--status-dir", required=True, type=Path)
    p.add_argument("--backups-dir", required=True, type=Path)
    p.add_argument("--state", required=True, type=Path)
    p.add_argument("--now", default=None, help="YYYY-MM-DDTHH:MM:SSZ (tests); default the clock")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # LF line ends on every OS: the shell step parses this output with $(...), which keeps a CR.
    sys.stdout.reconfigure(newline="
")
    args = _args(argv)
    now = parse_iso(args.now) if args.now else datetime.now(timezone.utc).replace(microsecond=0)
    if now is None:
        print(f"backup_watch: bad --now {args.now!r}", file=sys.stderr)
        return 2
    statuses = {item.job: read_status(args.status_dir / f"{item.job}.json") for item in ITEMS}
    reason = pc_failure_reason(args.backups_dir, statuses["pc_pull"].finished)
    decision = decide(statuses, load_state(args.state), now, reason)
    print("\n".join(decision.lines))
    if decision.due:
        write_next(args.state, decision.state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py`
Expected: all pass, `0 failed`.

```bash
python -m radon cc -s -n C scripts/ops/backup_watch.py
python -m py_compile scripts/ops/backup_watch.py
```
Expected: radon prints nothing; py_compile is silent.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/backup_watch.py tests/scripts/test_backup_watch.py
git commit -m "feat(v265): backup_watch.py CLI and PC pull failure reason"
```

### Task V265-8: `heartbeat_watch.sh` backup step

**Model:** sonnet — a bounded addition to one existing cron script (one step, four small functions) driven by the helper's line protocol, plus behavioural tests through the existing bash-stub harness.

**Files:**
- Modify: `scripts/ops/heartbeat_watch.sh` (header comment before line 26, constants after line 52, new functions after `monitor_check` at line 257, main flow lines 271-276)
- Create: `tests/scripts/test_heartbeat_watch_backup.py`
- Modify: `tests/scripts/test_heartbeat_watch_monitor.py` (`test_a_live_run_logs_the_heartbeat_line_first_then_the_monitor_line`, lines 196-208: a live run now also prints backup lines)

**Interfaces:**
- Consumes: V265-7/7b CLI `"$BACKUP_WATCH_PY" scripts/ops/backup_watch.py --status-dir DIR --backups-dir DIR --state FILE [--now ISO]` → `SKIP not-due` | `ITEM <job> <verdict> age_h=<n>` / `POST <text>` / `EVENT <job> <outcome>` lines, `<state>.next` on evaluated runs. Existing in `heartbeat_watch.sh`: `ROOT`, `DRY_RUN`, `env_value`, `now_iso`, `record`, `post` (returns 0 only when delivered). Test helpers in `tests/scripts/test_heartbeat_watch.py`: `SCRIPT`, `URL`, `_STUBS`, `_env`, `_working_bash`. Optional `$ROOT/scripts/ops/emit_event.py` (v261 V261-14, unmerged: guarded by its existence).
- Produces: function `backup_check` (plus helpers `backup_weekday`, `backup_event`, `backup_post`); vars `BACKUP_STATE_FILE="$ROOT/logs/backup_watch.state"`, `BACKUP_WATCH_PY="${BACKUP_WATCH_PY:-python3}"`, `BACKUP_WATCH_HELPER="$(dirname "$0")/backup_watch.py"`, test seam `BACKUP_WATCH_NOW`; log lines `<iso> backup <job> verdict=<v> age_h=<n> action=none` and `<iso> backup <job> verdict=<v> age_h=<n> action=post delivered=yes|failed|no-webhook`; error line `<iso> backup verdict=error action=none`. V265-13 documents these.

Background for the implementer: `heartbeat_watch.sh` runs every five minutes from root's crontab (`*/5 * * * * /usr/bin/env bash /opt/swing-bot/scripts/ops/heartbeat_watch.sh`, installed by `install_heartbeat_watch_cron.sh`, which this task does not touch). It already runs two checks; this task adds a third, the backup freshness step, after them. All decisions come from `backup_watch.py` (V265-7/7b): the shell only posts each `POST` line through the existing `post()`, logs one line per item, emits the guarded weekday events, and renames `logs/backup_watch.state.next` over `logs/backup_watch.state` only when every post of the run was delivered (so an undelivered notice is retried five minutes later). On runs where the helper says `SKIP not-due` (55 of every 60 minutes) the step logs nothing. The step runs only on the cron run (never under `--dry-run` or `--test`) and is called as `backup_check || record "<iso> backup verdict=error action=none"`: a missing `python3`, a crashing helper or anything else inside it can never change the heartbeat line, either existing state file or the script's `exit 0`. Note that a function called on the left of `||` runs with `set -e` suspended, so every failure inside `backup_check` must be handled explicitly (`|| return 1`). Keep every existing test in `test_heartbeat_watch.py` and `test_heartbeat_watch_monitor.py` green; only the one monitor test that counts a live run's stdout lines changes (it now filters out the backup lines).

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_heartbeat_watch_backup.py`:

```python
"""v265: the backup freshness step in heartbeat_watch.sh (spec: Backup freshness watch).

Same harness as test_heartbeat_watch.py: bash with `docker` and `curl` as
exported functions (a stub file is not executable on Windows). The step's
helper, scripts/ops/backup_watch.py, runs for real under this interpreter
(BACKUP_WATCH_PY); BACKUP_WATCH_NOW pins its clock and the weekday. The
heartbeat answers 30 s (ok, silent) and the monitor key is absent (silent), so
every post seen here is the backup step's. Skipped where no bash can see both
the repo and the tmp dir.
"""
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

from tests.scripts.test_heartbeat_watch import SCRIPT, URL, _STUBS, _env, _working_bash

_TEXT = SCRIPT.read_text(encoding="utf-8")
_ISO = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
MONDAY = datetime(2026, 12, 7, 12, 0, 0, tzinfo=timezone.utc)
SATURDAY = datetime(2026, 12, 12, 12, 0, 0, tzinfo=timezone.utc)
JOBS = ("pc_pull", "backup_db", "pitr_backup", "restic_hourly", "pitr_verify", "pitr_drill")
PY = pathlib.Path(sys.executable).as_posix()
FAKE_EMIT = ('import pathlib, sys\n'
             'log = pathlib.Path(__file__).with_name("events.log")\n'
             'with log.open("a", encoding="utf-8") as fh:\n'
             '    fh.write(" ".join(sys.argv[1:]) + "\\n")\n')


def _iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _body(name):
    return _TEXT.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0]


# --- shape (always runs) -----------------------------------------------------

def test_the_backup_step_has_its_own_state_file_and_interpreter():
    assert 'BACKUP_STATE_FILE="$ROOT/logs/backup_watch.state"' in _TEXT
    assert 'BACKUP_WATCH_PY="${BACKUP_WATCH_PY:-python3}"' in _TEXT
    assert 'BACKUP_WATCH_HELPER="$(dirname "$0")/backup_watch.py"' in _TEXT
    assert 'STATE_FILE="$ROOT/logs/heartbeat_watch.state"' in _TEXT


def test_the_backup_step_runs_last_on_the_cron_run_and_never_exits():
    call = 'backup_check || record "$(now_iso) backup verdict=error action=none"'
    assert call in _TEXT
    assert _TEXT.index("monitor_check ||") < _TEXT.index(call)
    assert _TEXT.rstrip().endswith("exit 0")
    for name in ("backup_check", "backup_post", "backup_event", "backup_weekday"):
        assert "exit" not in _body(name), name


def test_the_state_is_committed_only_when_every_post_landed():
    body = _body("backup_check")
    assert 'rm -f "$BACKUP_STATE_FILE.next"' in body
    assert 'mv -f "$BACKUP_STATE_FILE.next" "$BACKUP_STATE_FILE"' in body
    assert "|| all=0" in body


def test_events_are_guarded_by_the_file_and_the_weekday():
    body = _body("backup_event")
    assert '[ -f "$emit" ] || return 0' in body and '-le 5 ]' in body
    assert "backup.job --container host" in body and ">/dev/null 2>&1 || true" in body
    assert "+%u" in _body("backup_weekday")


def test_the_header_names_the_backup_state_and_its_owner():
    head = _TEXT.split("set -euo pipefail", 1)[0]
    assert "logs/backup_watch.state" in head and "backup_watch.py" in head


# --- behaviour (needs bash) --------------------------------------------------

@pytest.fixture
def bash(tmp_path):
    found = _working_bash(SCRIPT, tmp_path)
    if found is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    return found


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "logs").mkdir(parents=True)
    (tmp_path / "stub").mkdir()
    _env(r, SCAN_INTERVAL_MINUTES="5", OPS_ALERT_WEBHOOK_URL=URL)
    return r


def _scene(root, now, **finished):
    """Every job ok 20 minutes before `now`; keyword overrides set a job's finished time."""
    folder = root / "backups" / "status"
    folder.mkdir(parents=True, exist_ok=True)
    for job in JOBS:
        when = finished.get(job, now - timedelta(minutes=20))
        body = {"job": job, "finished": _iso(when), "outcome": "ok", "detail": ""}
        (folder / f"{job}.json").write_text(json.dumps(body) + "\n", encoding="utf-8", newline="\n")


def _run(bash, root, now, *args, curl_rc=0, py=PY):
    stub = root.parent / "stub"
    (stub / "age").write_text("30", encoding="utf-8")
    (stub / "curl_rc").write_text(str(curl_rc), encoding="utf-8")
    env = {**os.environ, "HEARTBEAT_WATCH_ROOT": root.as_posix(), "STUB": stub.as_posix(),
           "BACKUP_WATCH_PY": py, "BACKUP_WATCH_NOW": _iso(now)}
    cmd = _STUBS + "bash " + " ".join(shlex.quote(a) for a in (SCRIPT.as_posix(), *args))
    return subprocess.run([bash, "-c", cmd], env=env, capture_output=True, text=True, timeout=120)


def _posts(root):
    log = root.parent / "stub" / "curl.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _backup_log(root):
    lines = (root / "logs" / "heartbeat_watch.log").read_text(encoding="utf-8").splitlines()
    return [l for l in lines if " backup " in l]


def _state(root):
    path = root / "logs" / "backup_watch.state"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_all_fresh_logs_one_ok_line_per_item_and_commits_the_state(bash, root):
    _scene(root, MONDAY)
    r = _run(bash, root, MONDAY)
    assert r.returncode == 0, r.stderr
    lines = _backup_log(root)
    assert [l.split()[2] for l in lines] == list(JOBS)
    for line in lines:
        assert re.fullmatch(rf"{_ISO} backup [a-z_]+ verdict=ok age_h=0 action=none", line), line
    assert _posts(root) == []
    assert _state(root)["last_eval"] == _iso(MONDAY)
    assert not (root / "logs" / "backup_watch.state.next").exists()
    assert (root / "logs" / "heartbeat_watch.state").read_text(encoding="utf-8").strip() == "ok"


def test_a_stale_item_posts_once_a_day_then_one_recovery(bash, root):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY)
    assert len(_posts(root)) == 1 and "Backup STALE: restic last succeeded 5h ago" in _posts(root)[0]
    assert any(re.fullmatch(rf"{_ISO} backup restic_hourly verdict=stale age_h=5 action=post "
                            r"delivered=yes", l) for l in _backup_log(root))
    _run(bash, root, MONDAY + timedelta(minutes=10))             # not due: silent, nothing logged
    assert len(_backup_log(root)) == 6 and len(_posts(root)) == 1
    later = MONDAY + timedelta(hours=2)
    _scene(root, later, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, later)                                      # due, still stale, same day
    assert len(_backup_log(root)) == 12 and len(_posts(root)) == 1
    tuesday = MONDAY + timedelta(days=1)
    _scene(root, tuesday, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, tuesday)
    assert len(_posts(root)) == 2 and "Backup STALE: restic" in _posts(root)[1]
    healed = tuesday + timedelta(hours=2)
    _scene(root, healed)
    _run(bash, root, healed)
    assert len(_posts(root)) == 3 and "Backup RECOVERED: restic is fresh again" in _posts(root)[2]


def test_the_post_is_a_json_body_to_the_ops_webhook(bash, root):
    _scene(root, MONDAY)
    body = {"job": "pitr_verify", "finished": _iso(MONDAY - timedelta(hours=1)), "outcome": "fail",
            "detail": "verdict FAIL:restic"}
    (root / "backups" / "status" / "pitr_verify.json").write_text(json.dumps(body) + "\n",
                                                                 encoding="utf-8")
    _run(bash, root, MONDAY)
    post = _posts(root)[0]
    assert ('{"content":"[swingbot ops] Backup FAILED: monthly verify last run failed 1h ago '
            '(verdict FAIL:restic)."}') in post
    assert post.rstrip().endswith(URL)


def test_a_failed_post_keeps_the_state_and_is_retried(bash, root):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY, curl_rc=22)
    assert any("verdict=stale age_h=5 action=post delivered=failed" in l for l in _backup_log(root))
    assert _state(root) is None and not (root / "logs" / "backup_watch.state.next").exists()
    _run(bash, root, MONDAY + timedelta(minutes=5))
    assert len(_posts(root)) == 2                                 # the retry, delivered
    assert _state(root)["items"]["restic_hourly"]["notified_day"] == "2026-12-07"


def test_no_webhook_logs_it_and_keeps_the_state(bash, root):
    _env(root, SCAN_INTERVAL_MINUTES="5")
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    r = _run(bash, root, MONDAY)
    assert r.returncode == 0, r.stderr
    assert any("action=post delivered=no-webhook" in l for l in _backup_log(root))
    assert _posts(root) == [] and _state(root) is None


@pytest.mark.parametrize("now, expected", [
    (MONDAY, ["backup.job --container host job=restic_hourly duration_s=0 outcome=stale"]),
    (SATURDAY, None),
])
def test_events_go_out_on_weekdays_only(bash, root, now, expected):
    (root / "scripts" / "ops").mkdir(parents=True)
    (root / "scripts" / "ops" / "emit_event.py").write_text(FAKE_EMIT, encoding="utf-8")
    _scene(root, now, restic_hourly=now - timedelta(hours=5))
    assert _run(bash, root, now).returncode == 0
    events = root / "scripts" / "ops" / "events.log"
    got = events.read_text(encoding="utf-8").splitlines() if events.exists() else None
    assert got == expected


@pytest.mark.parametrize("py", ["false", "/nowhere/python3"])
def test_a_broken_helper_is_one_error_line_and_exit_zero(bash, root, py):
    _scene(root, MONDAY)
    r = _run(bash, root, MONDAY, py=py)
    assert r.returncode == 0, r.stderr
    assert any(re.fullmatch(rf"{_ISO} backup verdict=error action=none", l) for l in _backup_log(root))
    assert _state(root) is None
    assert (root / "logs" / "heartbeat_watch.state").read_text(encoding="utf-8").strip() == "ok"


def test_a_leftover_proposal_is_never_committed(bash, root):
    _scene(root, MONDAY)
    _run(bash, root, MONDAY)
    before = _state(root)
    (root / "logs" / "backup_watch.state.next").write_text('{"last_eval": null, "items": {}}\n',
                                                          encoding="utf-8")
    _run(bash, root, MONDAY + timedelta(minutes=10))             # not due
    assert _state(root) == before
    assert not (root / "logs" / "backup_watch.state.next").exists()


@pytest.mark.parametrize("args", [("--dry-run", "--age", "30"), ("--test",)])
def test_dry_runs_and_test_posts_never_run_the_backup_step(bash, root, args):
    _scene(root, MONDAY, restic_hourly=MONDAY - timedelta(hours=5))
    _run(bash, root, MONDAY, *args)
    assert _backup_log(root) == [] and _state(root) is None
    assert not any("Backup" in p for p in _posts(root))
```

In `tests/scripts/test_heartbeat_watch_monitor.py`, `test_a_live_run_logs_the_heartbeat_line_first_then_the_monitor_line` (line 196), replace its two line reads so the backup step's lines (now printed and logged on every live run) are left out:

```python
    lines = [l for l in r.stdout.splitlines() if " backup " not in l]
```

and

```python
    log = [l for l in (root / "logs" / "heartbeat_watch.log").read_text(encoding="utf-8").splitlines()
           if " backup " not in l]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_backup.py`
Expected: the shape tests FAIL (`BACKUP_STATE_FILE` not in the script, `IndexError` from `_body("backup_check")`); the behaviour tests FAIL (no backup lines in the log, no `backup_watch.state`); where no bash can see the tmp dir they skip.

- [ ] **Step 3: Add the backup step**

In `scripts/ops/heartbeat_watch.sh`, insert before the line `# Owner: the partner (ops), for both checks and both state files. Permanent:` (line 26):

```bash
# v265: a third check runs last, on the cron run only: the backup freshness
# step. Once an hour (its own JSON state, logs/backup_watch.state) the stdlib
# helper scripts/ops/backup_watch.py reads backups/status/<job>.json and
# backups/LAST_PC_PULL_FAILED and decides; this script posts its notices (one
# per stale or failed backup per UTC day, one recovery line), logs one
# "<iso> backup <job> verdict=..." line per item, emits best-effort weekday
# backup.job events, and keeps the helper's proposed state only when every post
# was delivered. It cannot change the other lines, their state files or the
# exit code. Owner: the partner (ops), with logs/backup_watch.state; it lives
# as long as the backups it watches.
#
```

Insert after `STOPS_UNCHECKED_S=600` (line 52):

```bash

BACKUP_STATE_FILE="$ROOT/logs/backup_watch.state"
BACKUP_WATCH_PY="${BACKUP_WATCH_PY:-python3}"
BACKUP_WATCH_HELPER="$(dirname "$0")/backup_watch.py"
BACKUP_WATCH_NOW="${BACKUP_WATCH_NOW:-}"   # tests only: pins the helper's clock and the weekday
```

Insert after the closing `}` of `monitor_check` (line 257):

```bash

backup_weekday() {  # 1..7 (Monday 1) of BACKUP_WATCH_NOW, else of the clock
  if [ -n "$BACKUP_WATCH_NOW" ]; then date -u -d "$BACKUP_WATCH_NOW" +%u; else date -u +%u; fi
}

backup_event() {    # "<job> <outcome>" weekday -> one best-effort v261 backup.job event, weekdays only
  local job outcome emit="$ROOT/scripts/ops/emit_event.py"
  read -r job outcome <<< "$1"
  [ -f "$emit" ] || return 0
  [ "$2" -le 5 ] 2>/dev/null || return 0
  "$BACKUP_WATCH_PY" "$emit" backup.job --container host "job=$job" duration_s=0 \
    "outcome=$outcome" >/dev/null 2>&1 || true
}

backup_post() {     # message -> prints yes | failed | no-webhook; 0 only when delivered
  if [ -z "$(env_value OPS_ALERT_WEBHOOK_URL)" ]; then echo no-webhook; return 1; fi
  if post "$1" >/dev/null; then echo yes; return 0; fi
  echo failed
  return 1
}

backup_check() {    # the v265 backup freshness step: hourly verdicts from backup_watch.py
  local out line pending="" delivered="" weekday all=1
  rm -f "$BACKUP_STATE_FILE.next"
  command -v "$BACKUP_WATCH_PY" >/dev/null 2>&1 || return 1
  set -- --status-dir "$ROOT/backups/status" --backups-dir "$ROOT/backups" --state "$BACKUP_STATE_FILE"
  [ -z "$BACKUP_WATCH_NOW" ] || set -- "$@" --now "$BACKUP_WATCH_NOW"
  out="$("$BACKUP_WATCH_PY" "$BACKUP_WATCH_HELPER" "$@")" || return 1
  weekday="$(backup_weekday)"
  while IFS= read -r line; do
    case "$line" in
      "ITEM "*)
        [ -z "$pending" ] || record "$pending action=none"
        set -- $line
        pending="$(now_iso) backup $2 verdict=$3 $4"
        ;;
      "POST "*)
        delivered="$(backup_post "${line#POST }")" || all=0
        record "$pending action=post delivered=$delivered"
        pending=""
        ;;
      "EVENT "*) backup_event "${line#EVENT }" "$weekday" ;;
    esac
  done <<< "$out"
  [ -z "$pending" ] || record "$pending action=none"
  if [ "$all" = 1 ] && [ -f "$BACKUP_STATE_FILE.next" ]; then
    mv -f "$BACKUP_STATE_FILE.next" "$BACKUP_STATE_FILE"
  else
    rm -f "$BACKUP_STATE_FILE.next"   # a notice did not land: re-evaluated and retried next run
  fi
}
```

Replace the main flow's last lines (271-276) with:

```bash
HB_VERDICT=""
if [ "$DRY_RUN" = 0 ] || [ "$AGE_GIVEN" = 1 ]; then heartbeat_check; fi
if [ "$DRY_RUN" = 0 ] || [ "$MON_GIVEN" = 1 ]; then
  monitor_check || record "$(now_iso) monitor verdict=error action=none"
fi
if [ "$DRY_RUN" = 0 ]; then
  backup_check || record "$(now_iso) backup verdict=error action=none"
fi
exit 0
```

(`--test` already exits before this point, so it never reaches the step.) Save with LF endings; no `sed -i`.

- [ ] **Step 4: Run the tests to verify they pass**

Run each, in turn:

```bash
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_backup.py
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch.py
python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_monitor.py
python scripts/dev/testrun.py file tests/scripts/test_backup_watch.py
```
Expected: all four `0 failed`. The two existing files' live runs now also run the step with the default `python3`; where that interpreter is missing (some Windows Git Bash setups) the step logs one `backup verdict=error` line and nothing else, which no existing assertion reads.

Then a syntax pass: `bash -n scripts/ops/heartbeat_watch.sh` (Git Bash). Expected: silent.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/heartbeat_watch.sh tests/scripts/test_heartbeat_watch_backup.py tests/scripts/test_heartbeat_watch_monitor.py
git commit -m "feat(v265): heartbeat_watch.sh backup freshness step"
```

