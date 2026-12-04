# v264 — Resource guardrails, part 4: host (compose limits, resource watch, host files)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v264-resource-guardrails-design.md](../specs/2026-12-02-v264-resource-guardrails-design.md)
**Index:** [2026-12-04-v264-resource-guardrails_0-index.md](2026-12-04-v264-resource-guardrails_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V264-12..V264-15. V264-12 and V264-13 are independent; V264-14 needs
V264-13's CLI; V264-15 needs V264-14 (its docs describe the resource step).

# Phase 4 — Host

### Task V264-12: Soft memory limits in compose

**Model:** haiku — four pairs of YAML lines and one test helper, no judgement calls.

**Files:**
- Modify: `docker-compose.yml` (services `db`, `bot`, `admin`, `refresher`)
- Test: `tests/db/test_compose.py` (append)

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `_size_bytes(text: str) -> int` (test-module helper in `tests/db/test_compose.py`); the compose values V264-18 may raise (db only) and V264-19 deploys.

Values, verbatim from the index's Global Constraints: bot `mem_limit: 1400m` /
`mem_reservation: 700m`; admin `1100m` / `750m`; db `768m` / `200m`; refresher
`1g` (the existing string, `test_refresher_is_capped_and_never_built_or_published`
asserts it) / `400m`. The limits sum past the box's RAM on purpose (spec "Soft
memory limits"): they are per-container ceilings, so the test checks each
service on its own and never the sum. `db-test` and `cloudflared` get neither key.

Cross-plan note: v261's V261-1 adds `environment:` lines to the same services.
If it landed first, rebase; neither task changes the other's lines.

- [ ] **Step 1: Write the failing tests**

Append to `tests/db/test_compose.py`:

```python
_UNITS = {"b": 1, "k": 1024, "m": 1024 ** 2, "g": 1024 ** 3}

# v264 (spec "Soft memory limits"): ceilings, not reservations. db is 768m, not
# 512m: pgbackrest archive-push and the backups run inside its cgroup, and an
# OOM kill there halts every store write. V264-18 may raise it after measuring.
MEMORY = {
    "bot": ("1400m", "700m"),
    "admin": ("1100m", "750m"),
    "db": ("768m", "200m"),
    "refresher": ("1g", "400m"),
}


def _size_bytes(text: str) -> int:
    """Compose's byte notation ('1g', '1400m', '512k', '1024') as bytes."""
    value = str(text).strip().lower()
    if value[-1:] in _UNITS:
        return int(float(value[:-1]) * _UNITS[value[-1]])
    return int(value)


@pytest.mark.parametrize("text,expected", [
    ("1g", 1024 ** 3), ("1400m", 1400 * 1024 ** 2), ("512k", 512 * 1024),
    ("1024", 1024), ("700M", 700 * 1024 ** 2),
])
def test_size_bytes_reads_compose_notation(text, expected):
    assert _size_bytes(text) == expected


@pytest.mark.parametrize("service", sorted(MEMORY))
def test_every_long_running_service_has_its_memory_pair(compose, service):
    limit, reservation = MEMORY[service]
    spec = compose["services"][service]
    assert (str(spec["mem_limit"]), str(spec["mem_reservation"])) == (limit, reservation)


def test_every_memory_limit_covers_its_reservation(compose):
    # Per service only: the limits sum past physical RAM by design.
    pairs = {
        name: (service["mem_limit"], service["mem_reservation"])
        for name, service in compose["services"].items()
        if "mem_limit" in service or "mem_reservation" in service
    }
    assert set(pairs) == set(MEMORY), pairs
    for name, (limit, reservation) in pairs.items():
        assert _size_bytes(limit) >= _size_bytes(reservation), name


@pytest.mark.parametrize("service", ["db-test", "cloudflared"])
def test_helper_services_carry_no_memory_keys(compose, service):
    spec = compose["services"][service]
    assert "mem_limit" not in spec and "mem_reservation" not in spec
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: FAIL — `KeyError: 'mem_limit'` for bot/admin/db, `KeyError: 'mem_reservation'`
for refresher, and `test_every_memory_limit_covers_its_reservation` fails on
`set(pairs) == set(MEMORY)` (only `refresher` today). The `_size_bytes` cases pass.

- [ ] **Step 3: Add the limits to `docker-compose.yml`**

In the `db` service, directly after `restart: unless-stopped` (the line after
`container_name: swing-db`), insert:

```yaml
    # v264: a ceiling, not a reservation (the limits of all services sum past
    # the box's RAM on purpose). 768m, not 512m: pgbackrest archive-push and the
    # nightly/manual backups run inside this cgroup, and an OOM kill here halts
    # every store write. Measured against a backup's peak in V264-18 (>= 1.5x).
    mem_limit: 768m
    mem_reservation: 200m
```

In the `bot` service, directly after `cpus: "1.0"`, insert:

```yaml
    # v264: one runaway scan must not take the box. Peak RSS measured ~964 MB
    # (spec "Soft memory limits"); the reservation is what the kernel tries to
    # keep for it under pressure.
    mem_limit: 1400m
    mem_reservation: 700m
```

In the `admin` service, directly after `cpu_shares: 2048`, insert:

```yaml
    # v264: ceiling and soft floor; see the bot's comment.
    mem_limit: 1100m
    mem_reservation: 750m
```

In the `refresher` service, directly after the existing `mem_limit: 1g`, insert
(leave `mem_limit: 1g` exactly as it is):

```yaml
    mem_reservation: 400m
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS, `0 failed`. Then confirm Compose itself accepts the file (skip
this line if Docker is not installed on the dev box; CI and V264-19 exercise it):

Run: `POSTGRES_PASSWORD=x docker compose config --quiet && echo compose-ok`
Expected: `compose-ok`

- [ ] **Step 5: Commit**

```bash
git add docker-compose.yml tests/db/test_compose.py
git commit -m "feat(compose): soft memory limits per service, limit >= reservation (V264-12)"
```

### Task V264-13: Resource watch helper: `next_state`, per-target state, stale status

**Model:** sonnet — a small stdlib module with a hysteresis contract and a two-phase state file; ordinary logic, fully specified.

**Files:**
- Create: `scripts/ops/resource_watch.py`
- Test: `tests/scripts/test_resource_watch.py` (suite `tooling`, joins by directory; no `suites.toml` edit)

**Interfaces:**
- Consumes: nothing from earlier tasks. Pattern only: `swingbot/core/infra/pitr_watch.py` (`DISK_ALARM_PCT = 80.0`, a notice per rising edge). Do not import it: the helper runs under the host's `python3` with no `swingbot` on the path.
- Produces (V264-14 calls the CLI; nothing imports the module):
  - `HIGH_PCT = 80.0`, `RESET_PCT = 70.0`, `STALE_HOURS = 36.0`
  - `next_state(prev: str, pct: float) -> tuple[str, bool]`: states `"ok"`/`"high"`; notify only on the rise strictly above 80; back to `"ok"` only strictly below 70.
  - `stale_state(prev: str, age_h: float | None) -> tuple[str, bool]`: states `"ok"`/`"stale"`, plus `"missing"` for `age_h is None` (Handoff: "records `housekeeping=missing` and does not post"); notify once on entering `"stale"` (age strictly above 36 h).
  - `parse_docker_stats(text: str) -> dict[str, float]`: `name|MemPerc` lines (`docker stats --no-stream --format '{{.Name}}|{{.MemPerc}}'`), unparsable lines skipped.
  - `status_age_hours(path: str, now: datetime) -> float | None`: by file mtime; `None` when absent.
  - `evaluate(state: dict, readings: dict[str, float], status_age_h: float | None) -> tuple[dict, list[str]]`
  - `changes(old: dict, new: dict) -> list[str]`: `change target=<t> from=<a> to=<b>` for every silent transition (a reset, or `missing`).
  - CLI `python3 scripts/ops/resource_watch.py check --state FILE --status FILE [--disk-pct N] [--now ISO]`: docker stats on stdin; writes `FILE.pending` atomically; prints one notice per line on stdout and one `change ...` line per silent transition on stderr; exit 0. `--disk-pct` is optional (a `df` that printed nothing must not stop the memory check).
  - CLI `python3 scripts/ops/resource_watch.py commit --state FILE`: `os.replace(FILE.pending, FILE)` when the pending file exists; exit 0.

Why two phases: `heartbeat_watch.sh` advances a check's state only once the
post was delivered (`heartbeat_check`: "State untouched: retried on the next
run"). `check` computes the next state into `FILE.pending`; the shell runs
`commit` only after a delivered post, or when there was nothing to post. A
failed post leaves `FILE` as it was, so the next run raises the same notice
again; a restored `FILE` never re-notifies (spec "Testing": "a restored state
file does not re-notify").

Notice texts start `<target> <pct>% of limit` (the Handoff's event `message`
shape) and never contain `"` or `\`: the shell puts them inside a JSON string.

The helper must run under Python 3.10 (Ubuntu 22.04's `python3`):
`from __future__ import annotations`, and `--now` accepts a trailing `Z` by
rewriting it to `+00:00` before `datetime.fromisoformat`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_resource_watch.py`:

```python
"""v264: the host resource watch helper (scripts/ops/resource_watch.py).

Pure functions and the two-phase CLI, without Docker or Discord. The module is
loaded from its file: scripts/ops is not a package and runs under host python3.
"""
import ast
import importlib.util
import io
import json
import os
import pathlib
from datetime import datetime, timedelta, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "resource_watch.py"

_spec = importlib.util.spec_from_file_location("resource_watch", SCRIPT)
rw = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rw)

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)


def _run(*argv, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = rw.main(list(argv), stdin=io.StringIO(stdin), out=out, err=err)
    return code, out.getvalue().splitlines(), err.getvalue().splitlines()


# --- next_state ----------------------------------------------------------------

def test_thresholds_are_the_spec_values():
    assert (rw.HIGH_PCT, rw.RESET_PCT, rw.STALE_HOURS) == (80.0, 70.0, 36.0)


def test_79_81_71_69_gives_one_notice_and_one_reset():
    state, seen = "ok", []
    for pct in (79, 81, 71, 69, 79):
        state, notify = rw.next_state(state, pct)
        seen.append((state, notify))
    assert seen == [("ok", False), ("high", True), ("high", False), ("ok", False), ("ok", False)]


def test_a_second_rise_after_a_reset_notifies_again():
    state, _ = rw.next_state("ok", 81)
    state, _ = rw.next_state(state, 69)
    assert rw.next_state(state, 81) == ("high", True)


@pytest.mark.parametrize("prev,pct,expected", [
    ("ok", 80.0, ("ok", False)),        # strictly above 80 notifies
    ("high", 70.0, ("high", False)),    # strictly below 70 resets
    ("high", 95.0, ("high", False)),    # already high: no second notice
    ("garbage", 81.0, ("high", True)),  # an unknown state reads as ok
])
def test_boundaries(prev, pct, expected):
    assert rw.next_state(prev, pct) == expected


# --- stale_state -----------------------------------------------------------------

def test_a_stale_status_warns_once_then_recovers_silently():
    state, notify = rw.stale_state("ok", 37.0)
    assert (state, notify) == ("stale", True)
    assert rw.stale_state(state, 40.0) == ("stale", False)
    assert rw.stale_state(state, 2.0) == ("ok", False)


def test_exactly_36_hours_is_not_stale():
    assert rw.stale_state("ok", 36.0) == ("ok", False)


def test_a_missing_status_is_recorded_and_never_posts():
    assert rw.stale_state("ok", None) == ("missing", False)


# --- parsing ---------------------------------------------------------------------

def test_parse_docker_stats_keeps_name_and_percent_lines_only():
    text = "swing-bot|83.12%\r\nswing-db|--\n\nnot a row\nswing-bot-admin| 40.5% \n|12%\n"
    assert rw.parse_docker_stats(text) == {"swing-bot": 83.12, "swing-bot-admin": 40.5}


def test_status_age_hours_reads_the_mtime(tmp_path):
    status = tmp_path / "housekeeping_status.json"
    status.write_text("{}", encoding="utf-8")
    stamp = (NOW - timedelta(hours=40)).timestamp()
    os.utime(status, (stamp, stamp))
    assert rw.status_age_hours(str(status), NOW) == pytest.approx(40.0)
    assert rw.status_age_hours(str(tmp_path / "absent.json"), NOW) is None


# --- evaluate ----------------------------------------------------------------------

def test_targets_are_independent():
    state = {"swing-bot": "high", "swing-db": "ok"}
    new, notices = rw.evaluate(state, {"swing-bot": 85.0, "swing-db": 82.0}, 1.0)
    assert new["swing-bot"] == "high" and new["swing-db"] == "high"
    assert len(notices) == 1 and notices[0].startswith("swing-db 82.0% of limit")


def test_a_container_absent_from_this_run_keeps_its_state():
    new, notices = rw.evaluate({"swing-refresher": "high"}, {}, 1.0)
    assert new["swing-refresher"] == "high" and notices == []


def test_disk_and_status_notices():
    new, notices = rw.evaluate({}, {"disk": 91.0}, 50.0)
    assert new == {"disk": "high", "housekeeping": "stale"}
    assert notices[0].startswith("disk 91.0% of limit")
    assert notices[1].startswith("housekeeping status 50.0 h old")


def test_notices_are_safe_inside_a_json_string():
    _, notices = rw.evaluate({}, {"swing-bot": 99.9, "disk": 99.0}, 99.0)
    assert notices and all('"' not in n and "\\" not in n for n in notices)


def test_changes_names_resets_and_missing_but_not_rises():
    old = {"swing-bot": "high", "swing-db": "ok", "housekeeping": "ok"}
    new = {"swing-bot": "ok", "swing-db": "high", "housekeeping": "missing"}
    assert rw.changes(old, new) == [
        "change target=housekeeping from=ok to=missing",
        "change target=swing-bot from=high to=ok",
    ]


# --- CLI -----------------------------------------------------------------------------

@pytest.fixture
def files(tmp_path):
    status = tmp_path / "housekeeping_status.json"
    status.write_text("{}", encoding="utf-8")
    stamp = (NOW - timedelta(hours=1)).timestamp()
    os.utime(status, (stamp, stamp))
    return tmp_path / "resource_watch.state", status


def _check(state, status, stdin, *extra):
    return _run("check", "--state", str(state), "--status", str(status),
                "--now", "2026-12-05T12:00:00Z", *extra, stdin=stdin)


def test_check_writes_pending_only_and_prints_one_notice_per_line(files):
    state, status = files
    code, out, err = _check(state, status, "swing-bot|85%\nswing-db|81%\n", "--disk-pct", "50")
    assert code == 0 and err == []
    assert [line.split(" ")[0] for line in out] == ["swing-bot", "swing-db"]
    assert not state.exists()
    pending = json.loads(pathlib.Path(f"{state}.pending").read_text(encoding="utf-8"))
    assert pending == {"disk": "ok", "housekeeping": "ok", "swing-bot": "high", "swing-db": "high"}


def test_commit_promotes_pending_and_a_restored_state_does_not_renotify(files):
    state, status = files
    _check(state, status, "swing-bot|85%\n")
    assert _run("commit", "--state", str(state))[0] == 0
    assert json.loads(state.read_text(encoding="utf-8"))["swing-bot"] == "high"
    assert not pathlib.Path(f"{state}.pending").exists()
    code, out, _ = _check(state, status, "swing-bot|86%\n")
    assert code == 0 and out == []


def test_an_uncommitted_check_raises_the_same_notice_again(files):
    state, status = files
    assert len(_check(state, status, "swing-bot|85%\n")[1]) == 1
    assert len(_check(state, status, "swing-bot|85%\n")[1]) == 1


def test_commit_without_pending_is_a_no_op(files):
    state, _ = files
    assert _run("commit", "--state", str(state)) == (0, [], [])
    assert not state.exists()


def test_a_reset_is_silent_on_stdout_and_named_on_stderr(files):
    state, status = files
    state.write_text(json.dumps({"swing-bot": "high", "housekeeping": "ok"}), encoding="utf-8")
    code, out, err = _check(state, status, "swing-bot|60%\n")
    assert code == 0 and out == []
    assert err == ["change target=swing-bot from=high to=ok"]


def test_a_stale_status_file_warns_through_the_cli(files):
    state, status = files
    stamp = (NOW - timedelta(hours=37)).timestamp()
    os.utime(status, (stamp, stamp))
    _, out, _ = _check(state, status, "")
    assert len(out) == 1 and out[0].startswith("housekeeping status 37.0 h old")


def test_a_corrupt_state_file_reads_as_empty(files):
    state, status = files
    state.write_text("{not json", encoding="utf-8")
    code, out, _ = _check(state, status, "swing-bot|85%\n")
    assert code == 0 and len(out) == 1


def test_the_helper_is_stdlib_only_and_lf():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = {alias.name.split(".")[0] for node in ast.walk(tree)
             if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module.split(".")[0] for node in ast.walk(tree)
              if isinstance(node, ast.ImportFrom) and node.module}
    assert names <= {"__future__", "argparse", "json", "os", "sys", "tempfile", "datetime"}, names
    assert b"\r" not in SCRIPT.read_bytes()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_resource_watch.py`
Expected: FAIL at collection with `FileNotFoundError` for `scripts/ops/resource_watch.py`.

- [ ] **Step 3: Write the helper**

Create `scripts/ops/resource_watch.py` (LF line endings):

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_resource_watch.py`
Expected: PASS, `0 failed`.

Then the complexity gate (every function < 15):

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, no line naming `scripts/ops/resource_watch.py`.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/resource_watch.py tests/scripts/test_resource_watch.py
git commit -m "feat(ops): host resource watch helper, per-target hysteresis, two-phase state (V264-13)"
```

### Task V264-14: `heartbeat_watch.sh` resource step

**Model:** sonnet — a shell step that follows the script's existing check pattern, plus a bash-harness test file copied from its neighbours.

**Files:**
- Modify: `scripts/ops/heartbeat_watch.sh` (header comment, constants, four functions, one call before `exit 0`)
- Test: `tests/scripts/test_heartbeat_watch_resource.py` (create; suite `tooling`)
- Unchanged and still green: `tests/scripts/test_heartbeat_watch.py`, `tests/scripts/test_heartbeat_watch_monitor.py`, `scripts/ops/install_heartbeat_watch_cron.sh` (stays `*/5 * * * *`)

**Interfaces:**
- Consumes (V264-13): CLI `python3 scripts/ops/resource_watch.py check --state FILE --status FILE [--disk-pct N]` (docker stats on stdin; notices on stdout, one per line; `change ...` lines on stderr; writes `FILE.pending`) and `python3 scripts/ops/resource_watch.py commit --state FILE`.
- Consumes (v261 V261-14, soft): `python3 scripts/ops/emit_event.py NAME --container C key=value ...`, run from the checkout root; called only when the file exists.
- Produces: `RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"`; shell function `resource_check`. V264-15 documents both.

Decisions, from the index's `## Handoff` (do not re-decide):
- Cadence is every cron run (`*/5`), not each minute; weekends included; no
  session gate. Dry runs (`--dry-run ...`) and `--test` skip the step.
- Own state file `logs/resource_watch.state` (JSON per target), never the
  heartbeat's bare-word `STATE_FILE`.
- Only rises post; resets and `housekeeping=missing` write one log line and
  never post. All of a run's notices go out as **one** post.
- The state advances (`commit`) only after a delivered post or a run with
  nothing to post: no webhook or a failed post leaves it, so the notice is
  raised again next run (the heartbeat's "state untouched" rule).
- After a delivered post, one v261 `error` event per notice:
  `emit_event.py error --container host logger=host.resource exc_type=ResourceThreshold "message=<notice>"`,
  only when `scripts/ops/emit_event.py` exists, output discarded, `|| true`.
  The writer itself drops weekend days.
- The step is silent when `$ROOT/scripts/ops/resource_watch.py` is absent. The
  existing tests run the script in a tmp `ROOT` with no `scripts/` dir, so
  their output, posts and line counts do not change.
- Windows `python3` (the dev box) prints `\r\n`: the step strips `\r` from
  the helper's stdout and stderr, as `env_value` already does for `.env`.

Shape rules that existing tests pin and this task must keep: `set -euo
pipefail`; `.env` read through `env_value` only; no `sed -i`; LF only; the
`heartbeat_check` body is untouched (three `return 0`); the file still ends
with `exit 0`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_heartbeat_watch_resource.py`:

```python
"""v264: the resource step in heartbeat_watch.sh (spec "80 % warning, from the host").

Same harness as test_heartbeat_watch.py: bash with `docker`, `df`, `python3`
and `curl` as exported functions (a stub file is not executable on Windows).
The tmp ROOT carries a copy of scripts/ops/resource_watch.py, which is what
switches the step on. Skipped where no bash can see the repo, the tmp dir and
this Python.
"""
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import time

import pytest

from tests.scripts.test_heartbeat_watch import SCRIPT, URL, _env, _working_bash

HELPER = SCRIPT.parent / "resource_watch.py"
PYEXE = pathlib.Path(sys.executable)
_TEXT = SCRIPT.read_text(encoding="utf-8")

# `docker` answers `docker stats` from $STUB/stats, the monitor query with
# `absent` (silent) and the heartbeat query with a healthy 30 s; `df` prints
# $STUB/df; `python3` is this interpreter; `curl` records its arguments.
_STUBS = (
    'docker() { case "$*" in '
    '*stats*) cat "$STUB/stats" 2>/dev/null || true ;; '
    '*monitor*) echo absent ;; '
    '*) echo 30 ;; esac; }; '
    'df() { cat "$STUB/df"; }; '
    'python3() { "$PYEXE" "$@"; }; '
    'curl() { printf "%s\\n" "$*" >> "$STUB/curl.log"; '
    'return "$(cat "$STUB/curl_rc" 2>/dev/null || echo 0)"; }; '
    "export -f docker df python3 curl; "
)


# --- shape (always runs) -----------------------------------------------------

def test_state_file_and_helper_are_script_constants():
    assert 'RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"' in _TEXT
    assert 'RESOURCE_HELPER="$ROOT/scripts/ops/resource_watch.py"' in _TEXT
    assert 'HOUSEKEEPING_STATUS="$ROOT/logs/housekeeping_status.json"' in _TEXT


def test_the_step_reads_every_container_and_has_no_session_gate():
    assert "docker stats --no-stream --format '{{.Name}}|{{.MemPerc}}'" in _TEXT
    assert "df -P \"$ROOT\"" in _TEXT
    assert "in_session" not in _TEXT and "market_open" not in _TEXT.split("\nresource_check() {", 1)[1]


def test_the_step_runs_last_on_live_runs_only_and_the_script_still_exits_0():
    tail = _TEXT.rsplit("monitor_check || record", 1)[1]
    assert 'if [ "$DRY_RUN" = 0 ]; then\n  resource_check ||' in tail
    assert _TEXT.rstrip().endswith("exit 0")
    assert "sed -i" not in _TEXT and b"\r" not in SCRIPT.read_bytes()


# --- behaviour (needs bash) --------------------------------------------------

@pytest.fixture
def bash(tmp_path):
    found = _working_bash(SCRIPT, tmp_path, PYEXE)
    if found is None:
        pytest.skip("no bash that can see the repo, the tmp dir and this python")
    return found


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "logs").mkdir(parents=True)
    (r / "scripts" / "ops").mkdir(parents=True)
    shutil.copy(HELPER, r / "scripts" / "ops" / "resource_watch.py")
    (r / "logs" / "housekeeping_status.json").write_text("{}", encoding="utf-8")
    (tmp_path / "stub").mkdir()
    _env(r, SCAN_INTERVAL_MINUTES="5", OPS_ALERT_WEBHOOK_URL=URL)
    return r


def _run(bash, root, *args, stats="", disk=40, curl_rc=0):
    stub = root.parent / "stub"
    (stub / "stats").write_text(stats, encoding="utf-8", newline="\n")
    (stub / "df").write_text("Filesystem 1024-blocks Used Available Capacity Mounted on\n"
                             f"/dev/sda1 100 {disk} {100 - disk} {disk}% /\n",
                             encoding="utf-8", newline="\n")
    (stub / "curl_rc").write_text(str(curl_rc), encoding="utf-8")
    env = {**os.environ, "HEARTBEAT_WATCH_ROOT": root.as_posix(), "STUB": stub.as_posix(),
           "PYEXE": PYEXE.as_posix()}
    cmd = _STUBS + "bash " + " ".join(shlex.quote(a) for a in (SCRIPT.as_posix(), *args))
    return subprocess.run([bash, "-c", cmd], env=env, capture_output=True, text=True, timeout=120)


def _posts(root):
    log = root.parent / "stub" / "curl.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _resource_lines(root):
    log = (root / "logs" / "heartbeat_watch.log").read_text(encoding="utf-8")
    return [line for line in log.splitlines() if " resource " in line]


def _state(root):
    path = root / "logs" / "resource_watch.state"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def test_a_quiet_run_posts_nothing_logs_nothing_and_commits(bash, root):
    r = _run(bash, root, stats="swing-bot|50.00%\nswing-db|20.1%\n")
    assert r.returncode == 0, r.stderr
    assert _posts(root) == [] and _resource_lines(root) == []
    assert _state(root) == {"disk": "ok", "housekeeping": "ok", "swing-bot": "ok", "swing-db": "ok"}


def test_one_notice_per_rise_a_silent_reset_and_a_second_rise(bash, root):
    _run(bash, root, stats="swing-bot|85%\n")
    posts = _posts(root)
    assert len(posts) == 1 and "Resource WARNING" in posts[0]
    assert "swing-bot 85.0% of limit" in posts[0]
    assert _state(root)["swing-bot"] == "high"
    assert re.search(r" resource notices=1 action=alert delivered=yes$", _resource_lines(root)[-1])

    _run(bash, root, stats="swing-bot|86%\n")
    assert len(_posts(root)) == 1

    _run(bash, root, stats="swing-bot|69%\n")
    assert len(_posts(root)) == 1
    assert _resource_lines(root)[-1].endswith(" resource change target=swing-bot from=high to=ok")

    _run(bash, root, stats="swing-bot|81%\n")
    assert len(_posts(root)) == 2


def test_all_of_a_runs_notices_go_out_as_one_post(bash, root):
    _run(bash, root, stats="swing-bot|85%\nswing-bot-admin|90%\n", disk=91)
    posts = _posts(root)
    assert len(posts) == 1
    assert all(t in posts[0] for t in ("swing-bot 85.0%", "swing-bot-admin 90.0%", "disk 91.0%"))


def test_a_stale_housekeeping_status_posts_once(bash, root):
    status = root / "logs" / "housekeeping_status.json"
    stamp = time.time() - 40 * 3600
    os.utime(status, (stamp, stamp))
    _run(bash, root)
    _run(bash, root)
    posts = _posts(root)
    assert len(posts) == 1 and "housekeeping status 40." in posts[0]


def test_a_missing_status_is_logged_once_and_never_posted(bash, root):
    (root / "logs" / "housekeeping_status.json").unlink()
    _run(bash, root)
    _run(bash, root)
    assert _posts(root) == []
    assert [l.split(" ", 1)[1] for l in _resource_lines(root)] == [
        "resource change target=housekeeping from=ok to=missing"]


def test_a_failed_post_leaves_the_state_and_retries(bash, root):
    _run(bash, root, stats="swing-bot|85%\n", curl_rc=22)
    assert _resource_lines(root)[-1].endswith("delivered=failed")
    assert _state(root) is None
    _run(bash, root, stats="swing-bot|85%\n")
    assert len(_posts(root)) == 2 and _state(root)["swing-bot"] == "high"


def test_no_webhook_logs_and_leaves_the_state(bash, root):
    _env(root, SCAN_INTERVAL_MINUTES="5")
    r = _run(bash, root, stats="swing-bot|85%\n")
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root)[-1].endswith("delivered=no-webhook")
    assert _state(root) is None


def test_a_delivered_notice_emits_one_v261_error_event(bash, root):
    (root / "scripts" / "ops" / "emit_event.py").write_text(
        "import pathlib, sys\n"
        "out = pathlib.Path(__file__).resolve().parents[2] / 'logs' / 'events.args'\n"
        "with open(out, 'a', encoding='utf-8') as fh:\n"
        "    fh.write('|'.join(sys.argv[1:]) + '\\n')\n", encoding="utf-8")
    _run(bash, root, stats="swing-bot|85%\n")
    _run(bash, root, stats="swing-bot|86%\n")
    lines = (root / "logs" / "events.args").read_text(encoding="utf-8").splitlines()
    assert lines == ["error|--container|host|logger=host.resource|exc_type=ResourceThreshold|"
                     "message=swing-bot 85.0% of limit (notice above 80%, resets below 70%)"]


def test_dry_runs_skip_the_step(bash, root):
    r = _run(bash, root, "--dry-run", "--age", "30", stats="swing-bot|99%\n", disk=99)
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root) == [] and _state(root) is None


def test_a_broken_helper_logs_one_error_line_and_never_touches_the_heartbeat(bash, root):
    (root / "scripts" / "ops" / "resource_watch.py").write_text("import sys\nsys.exit(3)\n",
                                                               encoding="utf-8")
    r = _run(bash, root, stats="swing-bot|85%\n")
    assert r.returncode == 0, r.stderr
    assert "verdict=ok age_s=30" in r.stdout.splitlines()[0]
    assert _resource_lines(root)[-1].endswith(" resource verdict=error action=none")
    assert _posts(root) == []


def test_without_the_helper_the_step_is_silent(bash, root):
    (root / "scripts" / "ops" / "resource_watch.py").unlink()
    r = _run(bash, root, stats="swing-bot|99%\n", disk=99)
    assert r.returncode == 0 and _posts(root) == []
    assert _resource_lines(root) == [] and _state(root) is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_resource.py`
Expected: FAIL. The three shape tests fail on the missing constants and
`resource_check`. With a usable bash, the behaviour tests fail on posts that
never happen and on a missing state file. `test_dry_runs_skip_the_step` and
`test_without_the_helper_the_step_is_silent` pass already. Without such a bash
they skip, and the shape tests still fail.

- [ ] **Step 3: Add the resource step to `scripts/ops/heartbeat_watch.sh`**

3a. Header comment: insert this paragraph directly before the line
`# Owner: the partner (ops), for both checks and both state files. Permanent:`,
and change that line's "both checks and both state files" to "all three
checks and their state files":

```bash
# v264: a third step, on live runs only (never --dry-run or --test), every run,
# weekends included: memory per container against its limit (docker stats),
# the disk holding $ROOT (df), and the age of logs/housekeeping_status.json,
# decided by scripts/ops/resource_watch.py (stdlib, host python3). Above 80 %
# (or a status older than 36 h) it posts once per rise; the notice resets below
# 70 %, silently (one "<iso> resource change ..." line). Per-target state lives
# in logs/resource_watch.state and advances only after a delivered post. Silent
# when the helper is absent. Nothing in it can change the other two checks'
# lines, state or the exit code.
#
```

3b. Constants: directly after the `MONITOR_SQL=...` line, add:

```bash

RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"
RESOURCE_HELPER="$ROOT/scripts/ops/resource_watch.py"
HOUSEKEEPING_STATUS="$ROOT/logs/housekeeping_status.json"
```

3c. Functions: directly after the closing `}` of `monitor_check()` (before
`mkdir -p "$ROOT/logs"`), add:

```bash

disk_pct() {        # used % of the filesystem holding $ROOT, digits only, or nothing
  local pct
  pct="$({ df -P "$ROOT" 2>/dev/null || true; } | awk 'NR == 2 { sub(/%/, "", $5); print $5 }')"
  case "$pct" in ''|*[!0-9]*) pct="" ;; esac
  echo "$pct"
}

read_mem() {        # name|MemPerc per running container, or nothing
  { docker stats --no-stream --format '{{.Name}}|{{.MemPerc}}' </dev/null 2>/dev/null || true; }
}

resource_emit() {   # notice -> one v261 `error` event when the host CLI exists (the writer drops weekend days)
  [ -f "$ROOT/scripts/ops/emit_event.py" ] || return 0
  (cd "$ROOT" && python3 scripts/ops/emit_event.py error --container host logger=host.resource \
    exc_type=ResourceThreshold "message=$1" </dev/null >/dev/null 2>&1) || true
}

resource_deliver() { # notices (one per line) -> one post; the state advances only when delivered
  local count joined line notice
  count="$(printf '%s\n' "$1" | grep -c .)"
  joined="${1//$'\n'/; }"
  line="$(now_iso) resource notices=$count action=alert"
  if [ -z "$(env_value OPS_ALERT_WEBHOOK_URL)" ]; then
    record "$line delivered=no-webhook"   # state untouched: posts once a URL is set
    return 0
  fi
  if ! post "[swingbot ops] Resource WARNING on ${HOSTNAME:-the VM}: $joined"; then
    record "$line delivered=failed"       # state untouched: retried on the next run
    return 0
  fi
  python3 "$RESOURCE_HELPER" commit --state "$RESOURCE_STATE_FILE"
  record "$line delivered=yes"
  while IFS= read -r notice; do resource_emit "$notice"; done <<< "$1"
}

resource_check() {  # v264: memory per container, disk, housekeeping status age; own lines, own state
  local disk errfile notices change
  [ -f "$RESOURCE_HELPER" ] || return 0
  disk="$(disk_pct)"
  errfile="$RESOURCE_STATE_FILE.err"
  set --
  [ -z "$disk" ] || set -- --disk-pct "$disk"
  if ! notices="$(read_mem | python3 "$RESOURCE_HELPER" check --state "$RESOURCE_STATE_FILE" \
      --status "$HOUSEKEEPING_STATUS" "$@" 2> "$errfile" | tr -d '\r')"; then
    record "$(now_iso) resource verdict=error action=none"
    return 0
  fi
  while IFS= read -r change; do
    change="${change%$'\r'}"
    [ -z "$change" ] || record "$(now_iso) resource $change"
  done < "$errfile"
  if [ -z "$notices" ]; then
    python3 "$RESOURCE_HELPER" commit --state "$RESOURCE_STATE_FILE"
    return 0
  fi
  resource_deliver "$notices"
}
```

3d. The call: replace the last three lines of the script

```bash
  monitor_check || record "$(now_iso) monitor verdict=error action=none"
fi
exit 0
```

with

```bash
  monitor_check || record "$(now_iso) monitor verdict=error action=none"
fi
if [ "$DRY_RUN" = 0 ]; then
  resource_check || record "$(now_iso) resource verdict=error action=none"
fi
exit 0
```

`pipefail` makes the `read_mem | python3 ... | tr` substitution fail when the
helper fails, which is the error branch; `read_mem` itself never fails.

- [ ] **Step 4: Run the new and the neighbouring tests**

Run: `python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_resource.py`
Expected: PASS, `0 failed` (behaviour tests skip only where no bash sees this Python).

Run: `python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_heartbeat_watch_monitor.py`
Expected: PASS, `0 failed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/heartbeat_watch.sh tests/scripts/test_heartbeat_watch_resource.py
git commit -m "feat(ops): heartbeat_watch resource step, 80 % notice per container, disk and housekeeping age (V264-14)"
```


### Task V264-15: Host files, setup script, `/deploy` builder prune, deploy docs

**Model:** sonnet — config files, two shell edits and docs; the shape test pins each one, and none of them is hard to get right.

**Files:**
- Create: `deploy/host/logrotate-swing-bot`
- Create: `deploy/host/journald-swing-bot.conf`
- Modify: `deploy/hetzner-setup.sh` (one install block after the clone)
- Modify: `deploy/deploy.sh:267-268` (one guarded line after `docker image prune -f`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (Liveness row, two new paragraphs, one new subsection under "Rolling back")
- Test: `tests/scripts/test_host_files.py` (create; suite `tooling`)

**Interfaces:**
- Consumes (V264-14): `RESOURCE_STATE_FILE="$ROOT/logs/resource_watch.state"`, shell function `resource_check`, the `resource ...` log lines and the "Resource WARNING" post. The docs describe them.
- Consumes (V264-11, by name only): `backups/legacy/legacy-data-2026-12.tar.gz`, for the rollback row.
- Produces: the two host files V264-19 installs on the VM through `mirror-prod`; nothing imported.

Values, verbatim from the index's Global Constraints: logrotate covers
`logs/restic.log`, `pitr_backup.log`, `pitr_verify.log`, `backup.log`,
`*_cron.log`, `heartbeat_watch.log`: `weekly`, `rotate 8`, `compress`,
`copytruncate`. journald `SystemMaxUse=200M` as a drop-in under
`/etc/systemd/journald.conf.d/`. `/deploy` gains `docker builder prune
--keep-storage 1GB -f`; the existing `docker image prune -f` stays (Handoff).

Extra directives, each one there so the spec's rules work: `missingok` (not
every log exists on every VM, and a missing file must not fail the whole
config), `notifempty`, and `su root root`. logrotate refuses a log whose
parent directory is group-writable by a non-root group unless `su` is set,
and `/opt/swing-bot/logs` is written by the containers and by `deploy`.
`copytruncate` because `heartbeat_watch.sh` and the cron redirections keep
appending to the same path, with no daemon to signal.

The builder prune runs after the containers have switched, under `set -euo
pipefail`, so a failure there (an old Docker without `--keep-storage`) must
only warn, the same as the `deploys.jsonl` append above it.

The host steps are written into `DEPLOY_HETZNER.md` next to the rollback
section, because `scripts/ops/rollback_to.sh` (`:59-92`) restores only the
image and the database (spec "Rollout"). The install itself is V264-19's job.
This task installs nothing on the VM.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_host_files.py`:

```python
"""v264: host files kept in the repo, installed by hetzner-setup.sh and
documented in DEPLOY_HETZNER.md (spec "Host files, installed and documented")."""
import configparser
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
HOST = REPO / "deploy" / "host"
LOGROTATE = HOST / "logrotate-swing-bot"
JOURNALD = HOST / "journald-swing-bot.conf"
SETUP = REPO / "deploy" / "hetzner-setup.sh"
DEPLOY = REPO / "deploy" / "deploy.sh"
DOC = REPO / "docs" / "deploy" / "DEPLOY_HETZNER.md"
LOGS = ("restic.log", "pitr_backup.log", "pitr_verify.log", "backup.log",
        "*_cron.log", "heartbeat_watch.log")


def _code_lines(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]


def _paths_and_directives():
    lines = _code_lines(LOGROTATE)
    brace = lines.index("{")
    assert lines[-1] == "}"
    return lines[:brace], lines[brace + 1:-1]


@pytest.mark.parametrize("path", [LOGROTATE, JOURNALD])
def test_host_files_are_lf(path):
    assert b"\r" not in path.read_bytes()


def test_logrotate_names_exactly_the_spec_logs():
    paths, _ = _paths_and_directives()
    assert paths == [f"/opt/swing-bot/logs/{name}" for name in LOGS]


def test_logrotate_policy_is_weekly_keep_8_compressed_copytruncate():
    _, directives = _paths_and_directives()
    assert {"weekly", "rotate 8", "compress", "copytruncate"} <= set(directives)
    assert {"missingok", "notifempty", "su root root"} <= set(directives)
    # copytruncate keeps every writer's open path valid: no create, no signal.
    assert not any(d.startswith(("create", "postrotate", "daily", "monthly")) for d in directives)


def test_journald_drop_in_caps_the_journal_at_200m():
    parser = configparser.ConfigParser()
    parser.optionxform = str
    parser.read_string(JOURNALD.read_text(encoding="utf-8"))
    assert parser.sections() == ["Journal"]
    assert dict(parser["Journal"]) == {"SystemMaxUse": "200M"}


def test_setup_installs_both_files_after_the_clone():
    text = SETUP.read_text(encoding="utf-8")
    lines = [
        'install -m 0644 "$APP_DIR/deploy/host/logrotate-swing-bot" /etc/logrotate.d/swing-bot',
        "install -d -m 0755 /etc/systemd/journald.conf.d",
        'install -m 0644 "$APP_DIR/deploy/host/journald-swing-bot.conf" '
        "/etc/systemd/journald.conf.d/swing-bot.conf",
        "systemctl restart systemd-journald",
    ]
    for line in lines:
        assert line in text, line
    assert text.index('git clone "$REPO_URL" "$APP_DIR"') < text.index(lines[0])


def test_deploy_prunes_the_build_cache_beside_the_image_prune():
    text = DEPLOY.read_text(encoding="utf-8")
    image = text.index("\ndocker image prune -f\n")
    builder = next(l for l in text.splitlines() if l.startswith("docker builder prune"))
    assert builder.startswith("docker builder prune --keep-storage 1GB -f ||")
    assert "WARNING" in builder and builder.rstrip().endswith(">&2")
    assert text.index(builder) > image


def test_the_doc_records_install_resource_watch_and_undo():
    text = DOC.read_text(encoding="utf-8")
    for needle in ("/etc/logrotate.d/swing-bot", "/etc/systemd/journald.conf.d/swing-bot.conf",
                   "logrotate -d /etc/logrotate.d/swing-bot", "docker builder prune --keep-storage 1GB -f",
                   "logs/resource_watch.state", "scripts/ops/resource_watch.py",
                   "legacy-data-2026-12.tar.gz", "**Resource watch (v264).**", "**Host files (v264).**"):
        assert needle in text, needle


def test_the_undo_steps_sit_in_the_rolling_back_section():
    text = DOC.read_text(encoding="utf-8")
    start = text.index("\n## Rolling back\n")
    undo = text.index("\n### Undoing the v264 host guardrails\n")
    end = text.index("\n### After every deploy or rollback: check the slash-command sync\n")
    assert start < undo < end
    section = text[undo:end]
    assert "rm /etc/logrotate.d/swing-bot" in section
    assert "rm /etc/systemd/journald.conf.d/swing-bot.conf" in section
    assert "rollback_to.sh" in section
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_host_files.py`
Expected: FAIL. `FileNotFoundError` for both host files, the missing install
lines in `hetzner-setup.sh`, `StopIteration` for the builder line, and the
missing doc needles.

- [ ] **Step 3: Create the two host files (LF line endings)**

`deploy/host/logrotate-swing-bot`:

```text
# v264: host log rotation for the swing-bot checkout (spec "Host files,
# installed and documented"). Installed as /etc/logrotate.d/swing-bot by
# deploy/hetzner-setup.sh, or by hand (docs/deploy/DEPLOY_HETZNER.md,
# "Host files (v264)"). Undo: rm /etc/logrotate.d/swing-bot.
#
# copytruncate: the cron redirections and heartbeat_watch.sh keep appending to
# these paths and there is no daemon to signal. su root root: logrotate skips a
# log whose directory is group-writable by a non-root group unless su is set,
# and logs/ is written by the containers and by the deploy user.
/opt/swing-bot/logs/restic.log
/opt/swing-bot/logs/pitr_backup.log
/opt/swing-bot/logs/pitr_verify.log
/opt/swing-bot/logs/backup.log
/opt/swing-bot/logs/*_cron.log
/opt/swing-bot/logs/heartbeat_watch.log
{
    su root root
    weekly
    rotate 8
    compress
    copytruncate
    missingok
    notifempty
}
```

`deploy/host/journald-swing-bot.conf`:

```text
# v264: cap the systemd journal at 200 MB (spec "Host files, installed and
# documented"). Installed as /etc/systemd/journald.conf.d/swing-bot.conf, then
# `systemctl restart systemd-journald`. Undo: remove the file, restart again.
[Journal]
SystemMaxUse=200M
```

- [ ] **Step 4: Install them from `deploy/hetzner-setup.sh`**

Directly after the line `chmod +x "$APP_DIR"/deploy/*.sh 2>/dev/null || true`
(the end of the clone step), insert:

```bash

echo "==> Installing host log rotation and the journald cap (v264)"
install -m 0644 "$APP_DIR/deploy/host/logrotate-swing-bot" /etc/logrotate.d/swing-bot
install -d -m 0755 /etc/systemd/journald.conf.d
install -m 0644 "$APP_DIR/deploy/host/journald-swing-bot.conf" /etc/systemd/journald.conf.d/swing-bot.conf
systemctl restart systemd-journald
```

Also add one line to the "What this does:" list in the header comment, after
item 5:

```bash
#   6. Installs deploy/host/: logrotate for logs/ (weekly, keep 8) and a
#      200 MB journald cap (v264)
```

- [ ] **Step 5: Add the builder prune to `deploy/deploy.sh`**

Replace

```bash
echo "==> Pruning old, now-unused images (keeps disk usage in check on small instances)"
docker image prune -f
```

with

```bash
echo "==> Pruning old, now-unused images (keeps disk usage in check on small instances)"
docker image prune -f
# v264: the build cache too, down to 1 GB. The containers have already
# switched, so a failure here (a Docker too old for --keep-storage) only warns.
docker builder prune --keep-storage 1GB -f || echo "WARNING: docker builder prune failed" >&2
```

- [ ] **Step 6: Document it in `docs/deploy/DEPLOY_HETZNER.md`**

6a. In the "Liveness (v148)" table, the `heartbeat_watch.sh` row ends with
``and the state goes to `logs/heartbeat_watch.state` |``. Change that ending to:

```markdown
and the state goes to `logs/heartbeat_watch.state`. From v264 the same run ends with the resource step (below) |
```

6b. Directly after the paragraph that starts ``bash scripts/ops/heartbeat_watch.sh --test` forces one post``
(and before the paragraph starting `` `backups/` layout:``), insert:

```markdown
**Resource watch (v264).** Each live `heartbeat_watch.sh` run ends with `resource_check`, every day, weekends included: `docker stats` for every container's memory against its limit (the `mem_limit` lines in `docker-compose.yml`), `df` for the disk holding `/opt/swing-bot`, and the age of `logs/housekeeping_status.json`. The decision is made by `scripts/ops/resource_watch.py`, stdlib only and run with host `python3`. Above 80 %, or with a status file older than 36 h, it posts one "Resource WARNING" per rise to `OPS_ALERT_WEBHOOK_URL`. When v261's `scripts/ops/emit_event.py` is present, it also writes one `error` event (`logger=host.resource`). The notice resets below 70 % without posting: one `resource change target=... from=high to=ok` line goes to `logs/heartbeat_watch.log`. Before the first housekeeping run the status is `missing`, which is logged once and never posted. Per-target state is kept in `logs/resource_watch.state` (JSON) and advances only after a delivered post. Delete that file to re-arm every target. Dry runs and `--test` skip the step. The cadence is the existing `*/5`, not every minute: the hysteresis and the 36 h staleness need nothing finer.

**Host files (v264).** `deploy/host/logrotate-swing-bot` rotates `logs/restic.log`, `pitr_backup.log`, `pitr_verify.log`, `backup.log`, `*_cron.log` and `heartbeat_watch.log` weekly, keeping 8 compressed copies (`copytruncate`). `deploy/host/journald-swing-bot.conf` caps the journal at `SystemMaxUse=200M`. `deploy/hetzner-setup.sh` installs both on a new VM. On the running VM, install them after the deploy that ships them, through `mirror-prod`:

    bash scripts/ops/ssh-hetzner.sh "install -m 0644 /opt/swing-bot/deploy/host/logrotate-swing-bot /etc/logrotate.d/swing-bot && install -d -m 0755 /etc/systemd/journald.conf.d && install -m 0644 /opt/swing-bot/deploy/host/journald-swing-bot.conf /etc/systemd/journald.conf.d/swing-bot.conf && systemctl restart systemd-journald"
    bash scripts/ops/ssh-hetzner.sh "logrotate -d /etc/logrotate.d/swing-bot 2>&1 | tail -n 20; journalctl --disk-usage"

`logrotate -d` is a dry run: it must list the six patterns and print no `error:` line. Each deploy also runs `docker builder prune --keep-storage 1GB -f` after `docker image prune -f` (`deploy/deploy.sh`); a failure there only warns.
```

6c. Directly before the heading `### After every deploy or rollback: check the slash-command sync`, insert:

````markdown
### Undoing the v264 host guardrails

`scripts/ops/rollback_to.sh` puts back the image and the database only. The
v264 steps that live outside the image are undone by hand, each on its own:

| Change | Blast radius | Rollback |
|---|---|---|
| housekeeping deletes | `exports/`, rotated telemetry, `market_fetch_counts` rows | regenerable outputs; telemetry archives are kept 6 months; the dry run is recorded first |
| telemetry rotation | admin release windows, soak reports | readers use `telemetry_rows`; the previous image reads only the live file (older months then missing from its views, no data lost) |
| memory limits | an OOM kill restarts one container | remove the `mem_limit`/`mem_reservation` lines from `docker-compose.yml`, `docker compose up -d` |
| logrotate / journald | host logs | the commands below |
| `/deploy` prune step | build cache only | revert the step in `deploy/deploy.sh` |
| legacy archive | loose legacy files | `tar -xzf backups/legacy/legacy-data-2026-12.tar.gz` from `/opt/swing-bot` |
| resource watch | ops posts only | delete `scripts/ops/resource_watch.py` from the checkout (the step goes silent) or revert it; `rm logs/resource_watch.state` re-arms it |

```bash
bash scripts/ops/ssh-hetzner.sh "rm /etc/logrotate.d/swing-bot"
bash scripts/ops/ssh-hetzner.sh "rm /etc/systemd/journald.conf.d/swing-bot.conf && systemctl restart systemd-journald"
```

````

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_host_files.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Expected: PASS, `0 failed` (it pins the `apt-get install` line of `hetzner-setup.sh`, which this task leaves alone).

Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS, `0 failed` (it reads `deploy/deploy.sh`).

Syntax check of both shell scripts (skip on a box without bash; CI has it):

Run: `bash -n deploy/deploy.sh && bash -n deploy/hetzner-setup.sh && echo syntax-ok`
Expected: `syntax-ok`

- [ ] **Step 8: Commit**

One commit: the doc test fails without the doc edit, so splitting it off would leave a red commit.

```bash
git add deploy/host/logrotate-swing-bot deploy/host/journald-swing-bot.conf deploy/hetzner-setup.sh deploy/deploy.sh docs/deploy/DEPLOY_HETZNER.md tests/scripts/test_host_files.py
git commit -m "feat(deploy): host logrotate and journald cap, builder prune after deploy, v264 undo steps (V264-15)"
```
