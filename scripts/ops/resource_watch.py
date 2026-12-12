#!/usr/bin/env python3
"""v264: the host resource watch behind heartbeat_watch.sh's resource step.

Runs on the VM host under the system python3 (stdlib only, no swingbot
import): a process inside one container cannot see the other containers'
cgroups, and the bot cannot warn about its own OOM kill (spec "80 % warning,
from the host"). One target per container (memory against its limit, from
`docker stats`), one for the disk holding the checkout, one for the age of
logs/housekeeping_status.json.

  python3 resource_watch.py check --state FILE --status FILE [--disk-pct N] [--now ISO]
      docker stats lines (`name|MemPerc`) on stdin. Writes the next state to
      FILE.pending, prints one notice per line (rising edges only) and one
      `change ...` line per silent transition (a reset, `missing`) on stderr.
  python3 resource_watch.py commit --state FILE
      FILE.pending -> FILE. The shell runs it only after a delivered post or a
      run with nothing to post, so a failed post is raised again next run.

Owner: the partner (ops), with heartbeat_watch.sh and logs/resource_watch.state.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

HIGH_PCT = 80.0
RESET_PCT = 70.0
STALE_HOURS = 36.0
DISK_TARGET = "disk"
STATUS_TARGET = "housekeeping"
_RAISED = ("high", "stale")


def next_state(prev: str, pct: float) -> tuple[str, bool]:
    """Hysteresis for one target: notify on the rise above 80 %, reset below 70 %."""
    if prev == "high":
        return ("ok", False) if pct < RESET_PCT else ("high", False)
    if pct > HIGH_PCT:
        return "high", True
    return "ok", False


def stale_state(prev: str, age_h: float | None) -> tuple[str, bool]:
    """The housekeeping status file: `missing` before the first run (never posts),
    `stale` past 36 h (posts once), else `ok`."""
    if age_h is None:
        return "missing", False
    if age_h > STALE_HOURS:
        return "stale", prev != "stale"
    return "ok", False


def _percent(text: str) -> float | None:
    try:
        return float(text.strip().rstrip("%"))
    except ValueError:
        return None


def parse_docker_stats(text: str) -> dict[str, float]:
    """`name|83.12%` lines -> {name: 83.12}; `--` (a stopped container) and junk skipped."""
    readings: dict[str, float] = {}
    for line in text.splitlines():
        name, sep, pct = line.strip().partition("|")
        value = _percent(pct)
        if sep and name.strip() and value is not None:
            readings[name.strip()] = value
    return readings


def status_age_hours(path: str, now: datetime) -> float | None:
    """Hours since `path` was last written, or None when it does not exist."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    return max(0.0, (now.timestamp() - mtime) / 3600.0)


def _level_notice(target: str, pct: float) -> str:
    return (f"{target} {pct:.1f}% of limit "
            f"(notice above {HIGH_PCT:.0f}%, resets below {RESET_PCT:.0f}%)")


def _stale_notice(age_h: float) -> str:
    return (f"housekeeping status {age_h:.1f} h old (stale after {STALE_HOURS:.0f} h); "
            f"check the refresher's housekeeping run")


def evaluate(state: dict, readings: dict[str, float],
             status_age_h: float | None) -> tuple[dict, list[str]]:
    """The next per-target state and this run's notices. A target absent from
    `readings` (a container not running right now) keeps its state."""
    new = dict(state)
    notices: list[str] = []
    for target in sorted(readings):
        new[target], notify = next_state(state.get(target, "ok"), readings[target])
        if notify:
            notices.append(_level_notice(target, readings[target]))
    new[STATUS_TARGET], notify = stale_state(state.get(STATUS_TARGET, "ok"), status_age_h)
    if notify:
        notices.append(_stale_notice(status_age_h))
    return new, notices


def changes(old: dict, new: dict) -> list[str]:
    """One line per silent transition: a reset to ok, or the status going missing."""
    return [f"change target={t} from={old.get(t, 'ok')} to={new[t]}"
            for t in sorted(new)
            if new[t] != old.get(t, "ok") and new[t] not in _RAISED]


def load_state(path: str) -> dict:
    """The committed state, or {} when absent or unreadable (a fresh start)."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}


def write_json_atomic(path: str, obj: dict) -> None:
    """Temp file in the same directory, fsync, then os.replace: never torn."""
    parent = os.path.dirname(path) or "."
    os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".resource_watch.", suffix=".tmp", dir=parent)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, sort_keys=True)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _parse_now(text: str | None) -> datetime:
    if not text:
        return datetime.now(timezone.utc)
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def cmd_check(args, stdin, out, err) -> int:
    readings = parse_docker_stats(stdin.read())
    if args.disk_pct is not None:
        readings[DISK_TARGET] = args.disk_pct
    old = load_state(args.state)
    age_h = status_age_hours(args.status, _parse_now(args.now))
    new, notices = evaluate(old, readings, age_h)
    write_json_atomic(f"{args.state}.pending", new)
    for line in changes(old, new):
        print(line, file=err)
    for notice in notices:
        print(notice, file=out)
    return 0


def cmd_commit(args, stdin, out, err) -> int:
    pending = f"{args.state}.pending"
    if os.path.exists(pending):
        os.replace(pending, args.state)
    return 0


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="resource_watch.py")
    sub = ap.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("--state", required=True)
    check.add_argument("--status", required=True)
    check.add_argument("--disk-pct", type=float, default=None)
    check.add_argument("--now", default=None)
    check.set_defaults(func=cmd_check)
    commit = sub.add_parser("commit")
    commit.add_argument("--state", required=True)
    commit.set_defaults(func=cmd_commit)
    return ap


def main(argv: list[str] | None = None, *, stdin=None, out=None, err=None) -> int:
    args = _parser().parse_args(argv)
    return args.func(args, stdin or sys.stdin, out or sys.stdout, err or sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
