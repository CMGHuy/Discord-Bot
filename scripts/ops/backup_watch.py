#!/usr/bin/env python3
"""v265 backup freshness watch: the pure decision behind heartbeat_watch.sh's backup step.

Reads only backups/status/<job>.json (written by scripts/ops/write_status.sh),
the VM marker backups/LAST_PC_PULL_FAILED and its own state file
logs/backup_watch.state, and prints one line per decision for the shell:

  SKIP not-due                     evaluated less than an hour ago; nothing else follows
  ITEM <job> <verdict> age_h=<n>   one per item; verdict ok|stale|fail|unknown|skipped-memory
  POST <text>                      one webhook notice (plain ASCII, no quote or backslash)
  EVENT <job> <stale|fail|ok>      one best-effort backup.job event (the shell filters weekdays)

  python3 scripts/ops/backup_watch.py --status-dir DIR --backups-dir DIR --state FILE [--now ISO]
  python3 scripts/ops/backup_watch.py ... --hold job[,job]   (after the posts, before the commit)

The proposed next state goes to <state>.next; the shell renames it over the
state once the posts are done. --hold puts the prior entry of each job whose
POST failed back into <state>.next, so only those items are retried (at the
next hourly evaluation); the rest of the proposal, last_eval included, stands.
Stdlib only: it runs under the VM host's python3, outside the bot image.

Owner: the partner (ops). Lives as long as the backups it watches (v265).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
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


def write_next(state_path: Path, state: dict) -> Path:
    """The proposed state as <state>.next (temp file + rename); <state> itself is the shell's."""
    nxt = state_path.with_name(state_path.name + ".next")
    tmp = nxt.with_name(nxt.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(state, sort_keys=True) + "\n")
    os.replace(tmp, nxt)
    return nxt


def hold_back(state_path: Path, jobs: list[str]) -> None:
    """Restore the prior state entry of each job in <state>.next (drop it when there was none)."""
    nxt = state_path.with_name(state_path.name + ".next")
    proposed = load_state(nxt)
    if not nxt.exists():
        return
    prior = load_state(state_path)["items"]
    for job in jobs:
        if job in prior:
            proposed["items"][job] = prior[job]
        else:
            proposed["items"].pop(job, None)
    write_next(state_path, proposed)


def _args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="v265 backup freshness decision (heartbeat_watch.sh)")
    p.add_argument("--status-dir", required=True, type=Path)
    p.add_argument("--backups-dir", required=True, type=Path)
    p.add_argument("--state", required=True, type=Path)
    p.add_argument("--hold", default=None, help="comma-separated jobs whose POST failed")
    p.add_argument("--now", default=None, help="YYYY-MM-DDTHH:MM:SSZ (tests); default the clock")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # LF line ends on every OS: the shell step parses this output with $(...), which keeps a CR.
    sys.stdout.reconfigure(newline="\n")
    args = _args(argv)
    if args.hold is not None:
        hold_back(args.state, [j for j in args.hold.split(",") if j])
        return 0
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
