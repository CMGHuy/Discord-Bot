# v272 — Security hardening, part 3b: the host restart watcher and the SPA's restart outcome

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec A1, the two halves part 3 left open. Part 3 turned a bot restart into a
row: the admin inserts a `requested` row in `bot_restart_requests`, and the
bot resolves it when it boots. Nothing yet performs the restart, and the SPA
still speaks of a Docker socket. V272-11 adds the performer: a small stdlib
script on the host, run by systemd as the deploy user, that reads the newest
`requested` row through `docker exec swing-db psql -U restart_watcher`,
accepts only an integer id above the last one it handled and younger than
10 minutes, runs `docker compose restart bot`, and stamps its own singleton
row. V272-12 moves the SPA onto the new routes: the request is acknowledged
at once, its status is polled while it waits, and the Bot process panel shows
the outcome the bot recorded (`completed`, `superseded_by_restart`) or the
one time decided (`expired`), never a guessed "restarted".

Nothing here touches production: V272-20 installs the unit on the VM under
`mirror-prod`. All work happens in the plan worktree
`.claude/worktrees/v272-security-hardening`.

# Phase A1 — The restart's performer and its outcome

### Task V272-11: Host restart watcher and its systemd unit

**Model:** sonnet — a stdlib poll loop and two host files on a fixed contract; the safety rules (integer id only, no shell, stamp right after compose returns) are spelled out below.

**Files:**
- Create: `scripts/ops/restart_watcher.py`
- Create: `tests/scripts/test_restart_watcher.py`
- Modify: `.gitattributes` (one `text eol=lf` row: the watcher runs under the Linux host's python3)

(Split at write time for the 20 KB task cap: the systemd unit and its installer are V272-11b, directly below.)

**Interfaces:**
- Consumes: tables `bot_restart_requests` (`id` bigserial, `requested_at`, `status`) and `restart_watcher_state` (`id` smallint = 1, `seen_at` NOT NULL, `last_handled_id`, `handled_at`, `doc`, `updated_at`) from V272-8; `restart_watcher`'s grants `SELECT` on `bot_restart_requests` and `SELECT, INSERT, UPDATE` on `restart_watcher_state` (`grants.WATCHER_GRANTS`, V272-8); its `LOGIN PASSWORD NULL` over the db container's local socket (V272-3b). Container name `swing-db` (`docker-compose.yml:57`), database `swingbot` (`:67`). The fixture `working_bash` (`tests/scripts/conftest.py:27`).
- Produces: `restart_watcher.POLL_S = 15`, `MAX_AGE_S = 600`, `PSQL: list[str]`, `RESTART = ["docker", "compose", "restart", "bot"]`, `SEEN_SQL`, `STATE_SQL`, `NEWEST_SQL`, `handled_sql(row_id: int) -> str`; `parse_newest(output: str) -> tuple[int, datetime] | None` (raises `ValueError` on anything but `<digits>|<digits>`); `parse_state(output: str) -> int | None` (same); `decide(newest, last_handled_id: int | None, now: datetime) -> int | None`; `run_once(run: Callable[[list[str]], str], now: datetime, log, *, handled_floor: int | None = None) -> int | None` (the id it restarted for, else None); `make_runner(base: Path) -> Callable[[list[str]], str]`; `make_logger(base: Path) -> logging.Logger`; `main(argv: list[str] | None = None) -> int` (`--once`, `--base`). V272-11b wraps it in a systemd unit; V272-20 installs that on the VM.

The rules (spec A1, Error handling, Decisions 1–2):

| Step | What the watcher does | On failure |
|---|---|---|
| 1 | upsert `seen_at = now()` (liveness; `restart_available` reads it) | log, skip the cycle |
| 2 | read `last_handled_id`, then the newest `requested` row as `id|epoch` | log, skip the cycle |
| 3 | act only if the id is above `max(last_handled_id, handled_floor)` and the row is at most `MAX_AGE_S` old | nothing to do |
| 4 | `docker compose restart bot` in `/opt/swing-bot` | log; `last_handled_id` unchanged; the row reads `expired` after 10 min |
| 5 | **at once**, upsert `last_handled_id = id`, `handled_at = now()` | log loudly; `handled_floor` in memory still stops a second restart |

Step 5 is timed by V272-10 (index Handoff, part 3): the new bot resolves its rows after a 30 s grace, so the stamp must land within seconds of compose returning, before anything else. The only value from a row that reaches any command is the id, after `int()` of a `\d+` match, formatted with `:d` into the SQL; every command is an argv list, never a shell string. The watcher never writes `bot_restart_requests` or `bot_heartbeat` (Decision 2), and `restart_watcher_state` is not in `TABLE_CHANNELS`, so its 15 s stamp raises no SSE event.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_restart_watcher.py`:

```python
"""scripts/ops/restart_watcher.py (v272 A1): the host-side performer of a bot
restart request. Runs under the host's python3 (stdlib only), as the deploy
user, from a systemd unit."""
import ast
import logging
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest

REPO = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "ops" / "restart_watcher.py"
sys.path.insert(0, str(SCRIPT.parent))
import restart_watcher as rw  # noqa: E402

NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
EPOCH_NOW = int(NOW.timestamp())


class FakeRun:
    """Answers each psql call by its SQL; records every argv in order."""

    def __init__(self, newest="", state="", fail=()):
        self.calls, self.newest, self.state, self.fail = [], newest, state, set(fail)

    def __call__(self, argv):
        assert isinstance(argv, list) and all(isinstance(a, str) for a in argv)
        self.calls.append(argv)
        kind = self._kind(argv)
        if kind in self.fail:
            raise subprocess.CalledProcessError(1, argv, stderr="boom\n")
        return {"newest": self.newest, "state": self.state}.get(kind, "")

    @staticmethod
    def _kind(argv):
        if argv == rw.RESTART:
            return "restart"
        assert argv[:-1] == rw.PSQL, argv
        sql = argv[-1]
        if sql == rw.SEEN_SQL:
            return "seen"
        if sql == rw.STATE_SQL:
            return "state"
        if sql == rw.NEWEST_SQL:
            return "newest"
        assert "last_handled_id" in sql
        return "handled"

    def kinds(self):
        return [self._kind(argv) for argv in self.calls]


@pytest.fixture
def log():
    logger = logging.getLogger("test_restart_watcher")
    logger.handlers.clear()
    return logger


# --- pure parts ----------------------------------------------------------------

def test_constants_are_the_spec_values():
    assert rw.POLL_S == 15 and rw.MAX_AGE_S == 600
    assert rw.RESTART == ["docker", "compose", "restart", "bot"]
    assert rw.PSQL[:7] == ["docker", "exec", "swing-db", "psql", "-U", "restart_watcher", "-d"]
    assert "swingbot" in rw.PSQL and "ON_ERROR_STOP=1" in rw.PSQL


def test_parse_newest_reads_id_and_epoch():
    assert rw.parse_newest(f"42|{EPOCH_NOW}\n") == (42, NOW)
    assert rw.parse_newest("") is None
    assert rw.parse_newest("\n") is None


@pytest.mark.parametrize("junk", ["42; DROP TABLE x|1", "abc|1", "42|", "-1|5", "4 2|1",
                                  "42|1\n43|2", "42|1.5"])
def test_parse_newest_refuses_anything_but_two_integers(junk):
    with pytest.raises(ValueError):
        rw.parse_newest(junk)


def test_parse_state():
    assert rw.parse_state("") is None
    assert rw.parse_state("7\n") == 7
    with pytest.raises(ValueError):
        rw.parse_state("7; x")


@pytest.mark.parametrize("newest,last,expected", [
    (None, None, None),
    ((42, NOW), None, 42),                                  # first request ever
    ((42, NOW), 41, 42),
    ((42, NOW), 42, None),                                  # already handled
    ((42, NOW), 50, None),
    ((42, NOW - timedelta(seconds=600)), None, 42),         # exactly 10 min: still on time
    ((42, NOW - timedelta(seconds=601)), None, None),       # older: it reads expired
])
def test_decide(newest, last, expected):
    assert rw.decide(newest, last, NOW) == expected


def test_handled_sql_takes_only_an_int():
    assert "last_handled_id = 42" in rw.handled_sql(42)
    with pytest.raises((TypeError, ValueError)):
        rw.handled_sql("42; DROP TABLE x")


# --- one cycle -----------------------------------------------------------------

def test_no_request_stamps_liveness_and_restarts_nothing(log):
    run = FakeRun()
    assert rw.run_once(run, NOW, log) is None
    assert run.kinds() == ["seen", "state", "newest"]


def test_a_fresh_request_restarts_then_stamps_at_once(log):
    run = FakeRun(newest=f"42|{EPOCH_NOW - 20}", state="41")
    assert rw.run_once(run, NOW, log) == 42
    # V272-10 resolves after a 30 s grace: the stamp is the very next call.
    assert run.kinds() == ["seen", "state", "newest", "restart", "handled"]
    assert run.calls[-1][-1] == rw.handled_sql(42)


def test_a_failed_compose_leaves_last_handled_id_alone(log):
    run = FakeRun(newest=f"42|{EPOCH_NOW}", fail={"restart"})
    assert rw.run_once(run, NOW, log) is None
    assert "handled" not in run.kinds()


def test_an_unreachable_database_restarts_nothing(log):
    run = FakeRun(newest=f"42|{EPOCH_NOW}", fail={"seen"})
    assert rw.run_once(run, NOW, log) is None
    assert run.kinds() == ["seen"]


def test_unreadable_output_restarts_nothing(log):
    run = FakeRun(newest="42|x")
    assert rw.run_once(run, NOW, log) is None
    assert "restart" not in run.kinds()


def test_a_failed_stamp_still_reports_the_restart(log):
    run = FakeRun(newest=f"42|{EPOCH_NOW}", fail={"handled"})
    assert rw.run_once(run, NOW, log) == 42


def test_the_floor_in_memory_stops_a_second_restart(log):
    # The stamp failed last cycle, so the table still says 41.
    run = FakeRun(newest=f"42|{EPOCH_NOW}", state="41")
    assert rw.run_once(run, NOW, log, handled_floor=42) is None
    assert "restart" not in run.kinds()


def test_every_command_is_a_fixed_argv(log):
    run = FakeRun(newest=f"42|{EPOCH_NOW}")
    rw.run_once(run, NOW, log)
    fixed = {rw.SEEN_SQL, rw.STATE_SQL, rw.NEWEST_SQL, rw.handled_sql(42)}
    for argv in run.calls:
        assert argv == rw.RESTART or (argv[:-1] == rw.PSQL and argv[-1] in fixed)


def test_main_once_runs_a_single_cycle(tmp_path, monkeypatch):
    run = FakeRun()
    monkeypatch.setattr(rw, "make_runner", lambda base: run)
    monkeypatch.setattr(rw.time, "sleep", lambda s: pytest.fail("--once must not sleep"))
    (tmp_path / "logs").mkdir()
    assert rw.main(["--once", "--base", str(tmp_path)]) == 0
    assert run.kinds() == ["seen", "state", "newest"]
    assert "restart watcher started" in (tmp_path / "logs" / "restart-watcher.log").read_text()


# --- the source -----------------------------------------------------------------

def test_stdlib_only_and_no_shell():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "shell=True" not in text and "os.system" not in text and "os.popen" not in text
    tree = ast.parse(text)
    modules = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    modules |= {n.module.split(".")[0] for n in ast.walk(tree)
                if isinstance(n, ast.ImportFrom) and n.module}
    assert modules <= set(sys.stdlib_module_names) | {"__future__"}


def test_the_script_is_lf():
    assert b"\r" not in SCRIPT.read_bytes()


```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_restart_watcher.py`
Expected: FAIL at collection with `ModuleNotFoundError: No module named 'restart_watcher'`.

- [ ] **Step 3: Write `scripts/ops/restart_watcher.py`**

```python
#!/usr/bin/env python3
"""v272 A1: the host restart watcher.

The admin container can only *ask* for a bot restart: a `requested` row in
bot_restart_requests. This script, run by systemd on the host as the deploy
user (deploy/systemd/swing-restart-watcher.service), is the one thing that
acts on it. Every POLL_S seconds it:

1. stamps restart_watcher_state.seen_at (restart_available reads it);
2. reads last_handled_id and the newest `requested` row as `id|epoch`;
3. accepts only an integer id above the last one it handled, no older than
   MAX_AGE_S, and runs `docker compose restart bot` in the checkout;
4. stamps last_handled_id at once: the new bot resolves its rows after a 30 s
   grace (swingbot/core/infra/restart_requests.py) and reads this stamp.

It reaches the database as the `restart_watcher` role over the db
container's local socket and may write only its own singleton row. No value
from a row reaches a command except the id, as an int; no command is a
shell string. Stdlib only: it runs under the host's python3. Logs to
logs/restart-watcher.log (rotated here) and to stderr (journald).

    python3 scripts/ops/restart_watcher.py --once      # one cycle, for checks
"""
from __future__ import annotations

import argparse
import logging
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

POLL_S = 15
MAX_AGE_S = 600              # a request this old already reads `expired`
RUN_TIMEOUT_S = 180
LOG_NAME = "restart-watcher.log"

PSQL = ["docker", "exec", "swing-db", "psql", "-U", "restart_watcher", "-d", "swingbot",
        "-X", "-q", "-t", "-A", "-F", "|", "-v", "ON_ERROR_STOP=1", "-c"]
RESTART = ["docker", "compose", "restart", "bot"]

SEEN_SQL = ("INSERT INTO restart_watcher_state (id, seen_at) VALUES (1, now()) "
            "ON CONFLICT (id) DO UPDATE SET seen_at = now(), updated_at = now()")
STATE_SQL = "SELECT coalesce(last_handled_id::text, '') FROM restart_watcher_state WHERE id = 1"
NEWEST_SQL = ("SELECT id, floor(extract(epoch FROM requested_at))::bigint "
              "FROM bot_restart_requests WHERE status = 'requested' ORDER BY id DESC LIMIT 1")
_HANDLED_SQL = ("INSERT INTO restart_watcher_state (id, seen_at, last_handled_id, handled_at) "
                "VALUES (1, now(), {row_id:d}, now()) ON CONFLICT (id) DO UPDATE SET "
                "seen_at = now(), last_handled_id = {row_id:d}, handled_at = now(), "
                "updated_at = now()")

_NEWEST = re.compile(r"(\d{1,18})\|(\d{1,12})")
_STATE = re.compile(r"\d{1,18}")

Run = Callable[[list[str]], str]


def handled_sql(row_id: int) -> str:
    """`:d` refuses anything that is not an int: no text from a row gets here."""
    return _HANDLED_SQL.format(row_id=row_id)


def parse_newest(output: str) -> tuple[int, datetime] | None:
    text = output.strip()
    if not text:
        return None
    match = _NEWEST.fullmatch(text)
    if match is None:
        raise ValueError("unexpected psql output for the newest request")
    return int(match[1]), datetime.fromtimestamp(int(match[2]), tz=timezone.utc)


def parse_state(output: str) -> int | None:
    text = output.strip()
    if not text:
        return None
    if _STATE.fullmatch(text) is None:
        raise ValueError("unexpected psql output for last_handled_id")
    return int(text)


def decide(newest: tuple[int, datetime] | None, last_handled_id: int | None,
           now: datetime) -> int | None:
    """The id to restart for, or None."""
    if newest is None:
        return None
    row_id, requested_at = newest
    if last_handled_id is not None and row_id <= last_handled_id:
        return None
    if (now - requested_at).total_seconds() > MAX_AGE_S:
        return None
    return row_id


def _higher(a: int | None, b: int | None) -> int | None:
    known = [x for x in (a, b) if x is not None]
    return max(known) if known else None


def _why(exc: Exception) -> str:
    """One short line. psql and docker errors carry no secret (no password is used)."""
    if isinstance(exc, subprocess.CalledProcessError):
        tail = (exc.stderr or "").strip().splitlines()[-1:] or [""]
        return f"exit {exc.returncode}: {tail[0][:200]}"
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _psql(sql: str) -> list[str]:
    return [*PSQL, sql]


def _read(run: Run, log) -> tuple[int | None, tuple[int, datetime] | None] | None:
    try:
        run(_psql(SEEN_SQL))
        last = parse_state(run(_psql(STATE_SQL)))
        return last, parse_newest(run(_psql(NEWEST_SQL)))
    except Exception as exc:                      # noqa: BLE001 - log, retry next cycle
        log.warning("database not read: %s", _why(exc))
        return None


def run_once(run: Run, now: datetime, log, *, handled_floor: int | None = None) -> int | None:
    """One cycle. Returns the id it restarted the bot for, else None."""
    seen = _read(run, log)
    if seen is None:
        return None
    last, newest = seen
    row_id = decide(newest, _higher(last, handled_floor), now)
    if row_id is None:
        return None
    log.info("restart request %d accepted: docker compose restart bot", row_id)
    try:
        run(RESTART)
    except Exception as exc:                      # noqa: BLE001
        log.error("restart request %d: docker compose restart bot failed: %s", row_id, _why(exc))
        return None
    try:
        run(_psql(handled_sql(row_id)))           # at once: the bot reads it after 30 s
    except Exception as exc:                      # noqa: BLE001
        log.error("restart request %d: bot restarted, last_handled_id NOT stamped: %s",
                  row_id, _why(exc))
    else:
        log.info("restart request %d handled", row_id)
    return row_id


def make_runner(base: Path) -> Run:
    def run(argv: list[str]) -> str:
        done = subprocess.run(argv, cwd=base, capture_output=True, text=True,
                              timeout=RUN_TIMEOUT_S, check=True)
        return done.stdout
    return run


def make_logger(base: Path) -> logging.Logger:
    log = logging.getLogger("restart_watcher")
    for handler in list(log.handlers):
        log.removeHandler(handler)
        handler.close()
    file_handler = RotatingFileHandler(base / "logs" / LOG_NAME, maxBytes=1_000_000,
                                       backupCount=3, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(file_handler)
    log.addHandler(logging.StreamHandler(sys.stderr))
    log.setLevel(logging.INFO)
    log.propagate = False
    return log


def _args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="v272 host restart watcher")
    parser.add_argument("--once", action="store_true", help="run one cycle and exit")
    parser.add_argument("--base", default="/opt/swing-bot", help="the checkout")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _args(argv)
    base = Path(args.base)
    log = make_logger(base)
    run = make_runner(base)
    handled: int | None = None
    log.info("restart watcher started (poll %ds, max age %ds)", POLL_S, MAX_AGE_S)
    try:
        while True:
            done = run_once(run, datetime.now(timezone.utc), log, handled_floor=handled)
            handled = _higher(handled, done)
            if args.once:
                return 0
            time.sleep(POLL_S)
    finally:
        for handler in log.handlers:
            handler.close()


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Keep the script LF in git**

Append to `.gitattributes`, after the `resource_watch.py` row:

```text
# v272: the restart watcher runs under the Linux host's python3.
scripts/ops/restart_watcher.py text eol=lf
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_restart_watcher.py`
Run: `python scripts/dev/complexity_gate.py`
Expected: PASS; no function at complexity 15 or more.

No database test here: the SQL runs against the real `restart_watcher` grants in V272-20's `--once` check on the VM. To try it locally against the shared `swing-db` (after `/replicate-prod-db` and V272-3b's `apply_db_roles.py`), run `python scripts/ops/restart_watcher.py --once --base .` from the worktree with no `requested` row present: the log line must read `restart watcher started` and no `database not read`.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/restart_watcher.py tests/scripts/test_restart_watcher.py .gitattributes
git update-index --chmod=+x scripts/ops/restart_watcher.py
git commit -m "feat(v272): host restart watcher (V272-11)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-11b: The watcher's systemd unit and its installer

**Model:** haiku — two host files and their tests given in full; nothing to decide.

(Split from V272-11 at write time for the 20 KB task cap.)

**Files:**
- Create: `deploy/systemd/swing-restart-watcher.service`
- Create: `scripts/ops/install_restart_watcher.sh`
- Modify: `tests/scripts/test_restart_watcher.py` (created by V272-11: imports, two path constants, three tests)
- Modify: `.gitattributes` (one `text eol=lf` row for `deploy/systemd/*.service`)

**Interfaces:**
- Consumes: `scripts/ops/restart_watcher.py` and its `--base` flag (V272-11); the fixture `working_bash` (`tests/scripts/conftest.py:27`, returns a bash path or None); the deploy user `deploy` in the `docker` group (`deploy/hetzner-setup.sh:31`, `:59`); host `python3` (`hetzner-setup.sh:42`).
- Produces: unit `swing-restart-watcher.service` (`User=deploy`, `WorkingDirectory=/opt/swing-bot`, `ExecStart=/usr/bin/python3 /opt/swing-bot/scripts/ops/restart_watcher.py --base /opt/swing-bot`, `Restart=always`); `install_restart_watcher.sh` (root; idempotent; env overrides `BASE`, `UNIT_DIR`, `SYSTEMCTL`, `DEPLOY_USER`, `SKIP_USER_CHECK`), which V272-20 runs on the VM under `mirror-prod`.

The unit carries no `Environment=` and reads no `.env`: psql signs in as `restart_watcher` over the db container's local socket (trust, no password), and `docker compose` reads `.env` itself through the deploy user's group bit (`0660`, index Handoff). It follows `install_heartbeat_watch_cron.sh`'s shape: run on the VM as root through `ssh-hetzner.sh`, safe to re-run.

- [ ] **Step 1: Write the failing tests**

In `tests/scripts/test_restart_watcher.py` (V272-11), add `import configparser` and `import os` to the imports, and under `SCRIPT = ...`:

```python
UNIT = REPO / "deploy" / "systemd" / "swing-restart-watcher.service"
INSTALL = REPO / "scripts" / "ops" / "install_restart_watcher.sh"
```

Append at the end of the file:

```python
# --- the host files (V272-11b) ------------------------------------------------------

@pytest.mark.parametrize("path", [UNIT, INSTALL])
def test_host_files_are_lf(path):
    assert b"\r" not in path.read_bytes()


def test_the_unit_runs_the_watcher_as_the_deploy_user():
    unit = configparser.ConfigParser(interpolation=None, strict=False)
    unit.optionxform = str
    unit.read_string(UNIT.read_text(encoding="utf-8"))
    svc = unit["Service"]
    assert svc["User"] == "deploy"
    assert svc["WorkingDirectory"] == "/opt/swing-bot"
    assert svc["ExecStart"] == ("/usr/bin/python3 /opt/swing-bot/scripts/ops/restart_watcher.py "
                                "--base /opt/swing-bot")
    assert svc["Restart"] == "always" and svc["NoNewPrivileges"] == "yes"
    assert "Environment" not in svc and "EnvironmentFile" not in svc   # no secret reaches it
    assert unit["Install"]["WantedBy"] == "multi-user.target"
    assert "docker.service" in unit["Unit"]["After"]


def test_installer_is_idempotent(tmp_path, working_bash):
    bash = working_bash(INSTALL, tmp_path)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    base = tmp_path / "swing"
    (base / "deploy" / "systemd").mkdir(parents=True)
    (base / "scripts" / "ops").mkdir(parents=True)
    (base / "deploy" / "systemd" / UNIT.name).write_bytes(UNIT.read_bytes())
    (base / "scripts" / "ops" / SCRIPT.name).write_bytes(SCRIPT.read_bytes())
    calls = tmp_path / "systemctl.txt"
    stub = tmp_path / "systemctl"
    stub.write_bytes(f'#!/usr/bin/env bash\necho "systemctl $*" >> "{calls.as_posix()}"\n'.encode())
    stub.chmod(0o755)
    env = {**os.environ, "BASE": base.as_posix(), "UNIT_DIR": (tmp_path / "units").as_posix(),
           "SYSTEMCTL": stub.as_posix(), "SKIP_USER_CHECK": "1"}
    for _ in range(2):
        subprocess.run([bash, INSTALL.as_posix()], env=env, check=True, capture_output=True)
    installed = (tmp_path / "units" / UNIT.name).read_text()
    assert f"WorkingDirectory={base.as_posix()}" in installed and "/opt/swing-bot" not in installed
    assert (base / "logs").is_dir()
    lines = calls.read_text().splitlines()
    assert lines.count("systemctl daemon-reload") == 2
    assert lines.count(f"systemctl enable --now {UNIT.name}") == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_restart_watcher.py`
Expected: FAIL: `FileNotFoundError` for `swing-restart-watcher.service` and `install_restart_watcher.sh`.

- [ ] **Step 3: Write the unit and the installer**

Create `deploy/systemd/swing-restart-watcher.service`:

```ini
# v272 A1: the host restart watcher (scripts/ops/restart_watcher.py).
# Not in a container: the admin container has no Docker socket and can only
# insert a bot_restart_requests row; this unit acts on it within POLL_S (15 s).
# Runs as the deploy user (docker group, group-read on .env for compose).
# Installed by scripts/ops/install_restart_watcher.sh. No environment, no
# secret: psql signs in as restart_watcher over swing-db's local socket.
# Undo: systemctl disable --now swing-restart-watcher; rm this unit from
# /etc/systemd/system; systemctl daemon-reload.
[Unit]
Description=swing-bot restart watcher (v272): restarts the bot when the admin asks
After=docker.service network-online.target
Wants=docker.service

[Service]
Type=simple
User=deploy
WorkingDirectory=/opt/swing-bot
ExecStart=/usr/bin/python3 /opt/swing-bot/scripts/ops/restart_watcher.py --base /opt/swing-bot
Restart=always
RestartSec=15
NoNewPrivileges=yes
PrivateTmp=yes
# full, not strict: docker and compose read ~/.docker and the checkout, and
# the watcher writes logs/; /usr, /boot and /etc stay read-only.
ProtectSystem=full

[Install]
WantedBy=multi-user.target
```

Create `scripts/ops/install_restart_watcher.sh`:

```bash
#!/usr/bin/env bash
# Installs (idempotently) the v272 restart watcher unit on the Hetzner VM and
# (re)starts it, so a re-run after a pull picks up a changed script.
#
# Permanent. Owner: the partner (ops). Run ON the VM as root, under the
# mirror-prod skill (V272-20 does it), from a dev machine:
#   bash scripts/ops/ssh-hetzner.sh "sudo bash -s" < scripts/ops/install_restart_watcher.sh
#
# BASE, UNIT_DIR, SYSTEMCTL, DEPLOY_USER and SKIP_USER_CHECK exist for tests.
set -euo pipefail

BASE="${BASE:-/opt/swing-bot}"
UNIT_DIR="${UNIT_DIR:-/etc/systemd/system}"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"
DEPLOY_USER="${DEPLOY_USER:-deploy}"
UNIT=swing-restart-watcher.service
SRC="$BASE/deploy/systemd/$UNIT"

case "$DEPLOY_USER" in
  ''|*[!a-z0-9_-]*) echo "bad DEPLOY_USER" >&2; exit 1 ;;
esac
[ -f "$SRC" ] || { echo "missing $SRC -- pull the checkout first" >&2; exit 1; }
[ -f "$BASE/scripts/ops/restart_watcher.py" ] || { echo "missing restart_watcher.py" >&2; exit 1; }
if [ "${SKIP_USER_CHECK:-0}" != 1 ]; then
  id -nG "$DEPLOY_USER" | tr ' ' '\n' | grep -qx docker \
    || { echo "$DEPLOY_USER is not in the docker group" >&2; exit 1; }
fi

mkdir -p "$BASE/logs" "$UNIT_DIR"
sed -e "s#/opt/swing-bot#$BASE#g" -e "s#^User=.*#User=$DEPLOY_USER#" "$SRC" > "$UNIT_DIR/$UNIT.new"
chmod 0644 "$UNIT_DIR/$UNIT.new"
mv "$UNIT_DIR/$UNIT.new" "$UNIT_DIR/$UNIT"

"$SYSTEMCTL" daemon-reload
"$SYSTEMCTL" enable --now "$UNIT"
"$SYSTEMCTL" restart "$UNIT"
echo "installed $UNIT: $("$SYSTEMCTL" is-active "$UNIT" || true)"
```

Append to `.gitattributes`, under V272-11's row:

```text
# v272: systemd reads a trailing \r as part of a value (User=deploy\r).
deploy/systemd/*.service text eol=lf
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_restart_watcher.py`
Expected: PASS (the installer test skips only where no bash sees host paths). Then by hand: `bash -n scripts/ops/install_restart_watcher.sh` prints nothing.

- [ ] **Step 5: Commit**

```bash
git add deploy/systemd/swing-restart-watcher.service scripts/ops/install_restart_watcher.sh tests/scripts/test_restart_watcher.py .gitattributes
git update-index --chmod=+x scripts/ops/install_restart_watcher.sh
git commit -m "feat(v272): restart watcher systemd unit and installer (V272-11b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-12: Frontend restart request and its outcome

**Model:** sonnet — a store rewrite on a fixed API contract plus its spec; the polling stop rule and the outcome table are given.

(Split at write time for the 20 KB task cap: the Bot process panel's copy, its load-on-open and the Settings save message are V272-12b, directly below. This task keeps every consumer compiling: it switches `scan-tab.ts`'s two outcome bindings and `system.spec.ts`'s restart flush to the new shapes.)

**Files:**
- Modify: `frontend/src/app/api/models.ts` (`Settings` ~:1978, `SettingsPreview`/`SettingsSaveResult` ~:1996-2008, `BotRestartResult` ~:2032-2035)
- Modify: `frontend/src/app/api/api-client.ts` (import ~:29, `restartBot` ~:661-666)
- Modify: `frontend/src/app/stores/system.store.ts` (imports ~:1-25, `SystemSlice` restart fields ~:157-163, initial state ~:372-374, `restartAvailable` ~:425, `withMethods` ~:510 and the restart block ~:900-922)
- Modify: `frontend/src/app/stores/system.store.spec.ts` (imports ~:15, save tests ~:570-610, restart test ~:740-759)
- Modify: `frontend/src/app/workspaces/system/scan-tab.ts` (outcome lines ~:146-150 only)
- Modify: `frontend/src/app/workspaces/system/system.spec.ts` (restart flush ~:230-232)

**Interfaces:**
- Consumes: `POST /api/v1/system/bot/restart` → 202 `{"request": public_row}`, 409 `conflict`, 429 `rate_limited` + `Retry-After`; `GET /api/v1/system/bot/restart` → `{"request": public_row | null, "restart_available": bool, "watcher_seen_at": iso | null}`; settings save `hot_reload` = `{"ok": true, "message": "Saved -- applied within 30 seconds."}` (all V272-9). `ApiError.message` (`api/api-error.ts`).
- Produces: `RestartRequest { id: number; status: 'requested' | 'completed' | 'superseded_by_restart' | 'expired'; requested_at: string; resolved_at: string | null; requested_by: string }`, `RestartStatus { request: RestartRequest | null; restart_available: boolean; watcher_seen_at: string | null }` (`models.ts`); `ApiClient.restartBot(): Observable<{ request: RestartRequest }>`, `ApiClient.restartStatus(): Observable<RestartStatus>`; in `system.store.ts`: `RESTART_POLL_MS = 5000`, `RestartOutcome { text: string; tone: 'message' | 'error' }`, `restartOutcomeOf(request: RestartRequest | null): RestartOutcome | null`; store members `restartStatus`, `restartError`, `restartRequest`, `restarting` (now computed: POST in flight or request `requested`), `restartOutcome`, `restartAvailable` (watcher status once read, else the settings document), `loadRestartStatus()`, `restartBot()`, `stopRestartPoll()`. Deleted: `BotRestartResult`, `restartMessage`, `restartUnavailable`. V272-12b consumes `loadRestartStatus`, `restartRequest`, `restartOutcome`, `restartError`.

The outcome table (spec A1: "The UI shows that outcome, never a guessed completed"; Error handling: "the UI points at logs/restart-watcher.log"):

| `status` | tone | text |
|---|---|---|
| `requested` | message | Restart requested — the host restarts the bot within about 15 seconds. |
| `completed` | message | Restart completed — the bot came back up on this request. |
| `superseded_by_restart` | message | The bot restarted before the watcher acted (a deploy or a crash), so this request was not needed. |
| `expired` | error | The request expired — the host restart watcher did not act within 10 minutes. Check logs/restart-watcher.log on the host. |

**Polling.** No SSE event carries these rows (the tables are outside `TABLE_CHANNELS`), so the store re-reads `GET /system/bot/restart` every `RESTART_POLL_MS` while the latest request is `requested`, and stops on any other status, on a failed read, and when the store is destroyed. A `requested` row reads `expired` after 10 minutes server-side, so the poll ends by itself; at 12 calls a minute it sits far inside the request budget (V272-6/7).

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/stores/system.store.spec.ts`:

1. Imports: `import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';` and extend the store import to `import { EVENT_RANGES, RESTART_POLL_MS, SYSTEM_TABS, SystemStore, eventRangeFrom, restartOutcomeOf, systemTabFrom } from './system.store';`.
2. In the save test that flushes `hot_reload: { ok: true, message: 'signalled' }`, flush `hot_reload: { ok: true, message: 'Saved -- applied within 30 seconds.' }` instead, and add `expect(store.saved()?.hot_reload.message).toContain('30 seconds');` after its `ok` assertion.
3. Delete `it('reports a failed hot reload without calling the save a failure', ...)` whole: no SIGHUP is sent any more (Decision 3), so the save has no signal outcome to report.
4. Replace `it('tells "cannot restart here" apart from "the restart failed"', ...)` with:

```ts
  /* -- bot restart (v272 A1: a request row, performed by the host watcher) -- */

  describe('bot restart', () => {
    const RESTART_URL = '/api/v1/system/bot/restart';
    const REQUEST = {
      id: 7,
      status: 'requested' as const,
      requested_at: '2026-12-16T12:00:00+00:00',
      resolved_at: null,
      requested_by: 'admin',
    };

    afterEach(() => vi.useRealTimers());

    it('records the request, polls while it waits, and stops once the bot resolves it', () => {
      vi.useFakeTimers();
      boot();

      store.restartBot();
      backend
        .expectOne({ url: RESTART_URL, method: 'POST' })
        .flush({ request: REQUEST }, { status: 202, statusText: 'Accepted' });
      expect(store.restarting()).toBe(true);
      expect(store.restartOutcome()?.text).toContain('Restart requested');

      vi.advanceTimersByTime(RESTART_POLL_MS);
      backend.expectOne({ url: RESTART_URL, method: 'GET' }).flush({
        request: { ...REQUEST, status: 'completed', resolved_at: '2026-12-16T12:00:20+00:00' },
        restart_available: true,
        watcher_seen_at: '2026-12-16T12:00:30+00:00',
      });
      expect(store.restarting()).toBe(false);
      expect(store.restartOutcome()).toEqual({
        tone: 'message',
        text: expect.stringContaining('Restart completed'),
      });

      vi.advanceTimersByTime(RESTART_POLL_MS * 3);
      backend.expectNone(RESTART_URL);
    });

    it("shows a refused request in the server's words and does not poll", () => {
      vi.useFakeTimers();
      boot();

      store.restartBot();
      backend.expectOne({ url: RESTART_URL, method: 'POST' }).flush(
        {
          error: {
            code: 'rate_limited',
            message: 'A restart was requested less than 2 minutes ago. Try again in 90 seconds.',
          },
        },
        { status: 429, statusText: 'Too Many Requests', headers: { 'Retry-After': '90' } },
      );

      expect(store.restartError()).toContain('Try again in 90 seconds');
      expect(store.restarting()).toBe(false);
      vi.advanceTimersByTime(RESTART_POLL_MS * 2);
      backend.expectNone(RESTART_URL);
    });

    it('reads an expired request as an error that points at the watcher log', () => {
      boot();
      store.loadRestartStatus();
      backend.expectOne(RESTART_URL).flush({
        request: { ...REQUEST, status: 'expired' },
        restart_available: false,
        watcher_seen_at: null,
      });

      expect(store.restartOutcome()?.tone).toBe('error');
      expect(store.restartOutcome()?.text).toContain('logs/restart-watcher.log');
      expect(store.restarting()).toBe(false);
    });

    it('treats an empty request table as the normal state', () => {
      boot();
      store.loadRestartStatus();
      backend.expectOne(RESTART_URL).flush({
        request: null,
        restart_available: true,
        watcher_seen_at: '2026-12-16T12:00:00+00:00',
      });

      expect(store.restartRequest()).toBeNull();
      expect(store.restartOutcome()).toBeNull();
      expect(store.restartError()).toBeNull();
    });

    it('takes restart_available from the watcher once read, from the settings document before', () => {
      boot({ restart_available: false });
      expect(store.restartAvailable()).toBe(false);

      store.loadRestartStatus();
      backend.expectOne(RESTART_URL).flush({
        request: null,
        restart_available: true,
        watcher_seen_at: '2026-12-16T12:00:00+00:00',
      });
      expect(store.restartAvailable()).toBe(true);
    });

    it('names every outcome, and none without a request', () => {
      expect(restartOutcomeOf(null)).toBeNull();
      for (const status of ['requested', 'completed', 'superseded_by_restart', 'expired'] as const) {
        expect(restartOutcomeOf({ ...REQUEST, status })!.text.length).toBeGreaterThan(0);
      }
      expect(restartOutcomeOf({ ...REQUEST, status: 'superseded_by_restart' })!.text)
        .toContain('a deploy or a crash');
      expect(restartOutcomeOf({ ...REQUEST, status: 'completed' })!.tone).toBe('message');
    });
  });
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --include src/app/stores/system.store.spec.ts`
Expected: FAIL to compile: `RESTART_POLL_MS` and `restartOutcomeOf` are not exported, `loadRestartStatus` does not exist.

- [ ] **Step 3: Models and client**

In `frontend/src/app/api/models.ts`:

1. `Settings.restart_available` gets a comment: `/** v272: the host restart watcher stamped its row within 2 minutes. */`.
2. `SettingsPreview.restart_required`'s comment reads: `/** LABELS, not keys, of changed fields the bot applies only on a restart (its 30 s .env poll cannot). Empty is the normal case. */`.
3. `SettingsSaveResult.hot_reload`'s comment reads: `/** v272 A1: no SIGHUP any more; always ok, and the message names the bot's 30 s .env poll ("Saved -- applied within 30 seconds."). Kept as an object so an older server's reply still parses. */`.
4. Replace `BotRestartResult` with:

```ts
/** v272 A1: one bot restart request. The admin only asks; a host watcher
 *  restarts the bot within about 15 s and the bot records the outcome when it
 *  boots: `completed` (this request restarted it) or `superseded_by_restart`
 *  (a deploy or a crash came first). `expired` is a request nobody acted on
 *  within 10 minutes, computed on read. */
export interface RestartRequest {
  id: number;
  status: 'requested' | 'completed' | 'superseded_by_restart' | 'expired';
  requested_at: string;
  resolved_at: string | null;
  requested_by: string;
}

/** GET /system/bot/restart. `request` is null on an empty table, the normal
 *  state on a fresh deployment. */
export interface RestartStatus {
  request: RestartRequest | null;
  restart_available: boolean;
  watcher_seen_at: string | null;
}
```

In `frontend/src/app/api/api-client.ts`, drop `BotRestartResult` from the models import and add `RestartRequest` and `RestartStatus` in their alphabetical places; replace `restartBot()` and its comment with:

```ts
  /** v272 A1: records a restart request (202); the host watcher restarts the
   *  bot within about 15 s. 409 `conflict` while one waits; 429
   *  `rate_limited` inside the 2-minute cooldown, the message saying when. */
  restartBot(): Observable<{ request: RestartRequest }> {
    return this.http.post<{ request: RestartRequest }>(`${this.base}/system/bot/restart`, {});
  }

  /** v272 A1: the latest request's outcome and whether the watcher is alive. */
  restartStatus(): Observable<RestartStatus> {
    return this.http.get<RestartStatus>(`${this.base}/system/bot/restart`);
  }
```

`auth/write-calls.ts` keeps `restartBot: 'admin-route'`; `restartStatus` is a GET and needs no row.

- [ ] **Step 4: The store**

In `frontend/src/app/stores/system.store.ts`:

1. Add `withHooks` to the `@ngrx/signals` import and `RestartRequest`, `RestartStatus` to the models import.
2. After the `SYSTEM_TABS`/`SystemTab` exports, add:

```ts
/** v272 A1: how often the store re-reads a restart that is still `requested`.
 *  No SSE event carries restart rows. */
export const RESTART_POLL_MS = 5000;

export interface RestartOutcome {
  text: string;
  tone: 'message' | 'error';
}

const RESTART_OUTCOMES: Record<RestartRequest['status'], RestartOutcome> = {
  requested: {
    tone: 'message',
    text: 'Restart requested — the host restarts the bot within about 15 seconds.',
  },
  completed: {
    tone: 'message',
    text: 'Restart completed — the bot came back up on this request.',
  },
  superseded_by_restart: {
    tone: 'message',
    text: 'The bot restarted before the watcher acted (a deploy or a crash), so this request was not needed.',
  },
  expired: {
    tone: 'error',
    text: 'The request expired — the host restart watcher did not act within 10 minutes. Check logs/restart-watcher.log on the host.',
  },
};

/** What the bot recorded, or what time decided (`expired`); never a guess
 *  that a restart worked. Null when there is no request at all. */
export function restartOutcomeOf(request: RestartRequest | null): RestartOutcome | null {
  return request ? (RESTART_OUTCOMES[request.status] ?? null) : null;
}
```

3. In `SystemSlice`, replace the `/* bot restart */` block (`restarting`, `restartMessage`, `restartUnavailable`) with:

```ts
  /* bot restart (v272 A1: a request row the host watcher performs) */
  /** The POST is in flight. `restarting` (computed) also covers a waiting request. */
  restartPosting: boolean;
  /** The last GET /system/bot/restart, or the POST's request merged into it. */
  restartStatus: RestartStatus | null;
  /** A refused request (409 / 429) or a failed read, in the server's words. */
  restartError: string | null;
```

and in the initial state replace the three restart lines with `restartPosting: false, restartStatus: null, restartError: null,`.

4. In the first `withComputed`, add `restartStatus` to its destructured arguments and change `restartAvailable` to:

```ts
    /** The watcher's own status once read (the Scan tab reads it on open),
     *  the settings document's copy before that. */
    restartAvailable: computed(
      () => restartStatus()?.restart_available ?? settings()?.restart_available ?? false,
    ),
```

5. Directly before `withMethods(`, add:

```ts
  withComputed(({ restartStatus, restartPosting }) => {
    const restartRequest = computed(() => restartStatus()?.request ?? null);
    return {
      restartRequest,
      restarting: computed(() => restartPosting() || restartRequest()?.status === 'requested'),
      restartOutcome: computed(() => restartOutcomeOf(restartRequest())),
    };
  }),
```

6. Inside `withMethods((store, api = inject(ApiClient)) => {`, just before its `return {`, add:

```ts
    /** v272 A1: re-read a `requested` restart until the bot resolves it or it
     *  reads `expired` (10 minutes at most); stop on anything else. */
    let restartTimer: ReturnType<typeof setTimeout> | null = null;
    const stopRestartPoll = (): void => {
      if (restartTimer !== null) clearTimeout(restartTimer);
      restartTimer = null;
    };
    const loadRestartStatus = (): void => {
      api.restartStatus().subscribe({
        next: (restartStatus) => {
          patchState(store, { restartStatus, restartError: null });
          pollRestart();
        },
        error: (error: ApiError) => patchState(store, { restartError: error.message }),
      });
    };
    const pollRestart = (): void => {
      stopRestartPoll();
      if (store.restartRequest()?.status !== 'requested') return;
      restartTimer = setTimeout(() => {
        restartTimer = null;
        loadRestartStatus();
      }, RESTART_POLL_MS);
    };
```

add `loadRestartStatus,` and `stopRestartPoll,` to the returned object after `loadEvents,`, and replace the whole `/* -- bot restart --- */` `restartBot()` method with:

```ts
      /* -- bot restart (v272 A1) ------------------------------------------- */

      restartBot(): void {
        patchState(store, { restartPosting: true, restartError: null });
        api.restartBot().subscribe({
          next: ({ request }) => {
            const known = store.restartStatus();
            patchState(store, {
              restartPosting: false,
              restartStatus: {
                request,
                restart_available: known?.restart_available ?? true,
                watcher_seen_at: known?.watcher_seen_at ?? null,
              },
            });
            pollRestart();
          },
          // 409 (one already waits) and 429 (the cooldown, saying when) are
          // the server's own words; shown verbatim, never retried.
          error: (error: ApiError) =>
            patchState(store, { restartPosting: false, restartError: error.message }),
        });
      },
```

7. After the last `withMethods(...)`, before the closing `);` of `signalStore(`, add:

```ts
  withHooks({
    onDestroy(store) {
      store.stopRestartPoll();
    },
  }),
```

- [ ] **Step 5: Keep the two consumers compiling**

In `frontend/src/app/workspaces/system/scan-tab.ts`, replace the `@if (store.restartMessage(); as message) { ... }` block with:

```html
      @if (store.restartOutcome(); as outcome) {
        <p [class]="outcome.tone" role="status">{{ outcome.text }}</p>
      }
      @if (store.restartError(); as message) {
        <p class="error" role="alert">{{ message }}</p>
      }
```

In `frontend/src/app/workspaces/system/system.spec.ts`, in `puts Restart bot in the header on Scan ...`, replace the last three lines (the flush, `settle`, and the `Restarting the bot.` assertion) with:

```ts
    backend.expectOne({ url: '/api/v1/system/bot/restart', method: 'POST' }).flush(
      {
        request: {
          id: 7,
          status: 'requested',
          requested_at: '2026-12-16T12:00:00+00:00',
          resolved_at: null,
          requested_by: 'admin',
        },
      },
      { status: 202, statusText: 'Accepted' },
    );
    await settle(fixture);
    expect(el.textContent).toContain('Restart requested');
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/stores/system.store.spec.ts`
Run: `cd frontend && npx ng test --include src/app/workspaces/system/system.spec.ts`
Run: `cd frontend && npx ng test --include src/app/auth/write-calls.spec.ts`
Run: `cd frontend && npx ng test --include src/app/workspaces/system/scan-tab.spec.ts`
Expected: PASS. Then `git grep -n "BotRestartResult\|restartMessage\|restartUnavailable" frontend/src` prints nothing.

- [ ] **Step 7: Commit**

```bash
git add frontend/src/app/api/models.ts frontend/src/app/api/api-client.ts frontend/src/app/stores/system.store.ts frontend/src/app/stores/system.store.spec.ts frontend/src/app/workspaces/system/scan-tab.ts frontend/src/app/workspaces/system/system.spec.ts
git commit -m "feat(v272): SPA restart is a request with a polled outcome (V272-12)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-12b: Bot process panel and Settings save copy without the socket

**Model:** sonnet — two templates' copy and one load-on-open on the store V272-12 built; the three-width check is by hand.

(Split from V272-12 at write time for the 20 KB task cap.)

**Files:**
- Modify: `frontend/src/app/workspaces/system/scan-tab.ts` (docstring ~:25-37, Bot process panel ~:128-144, class body ~:155-164)
- Modify: `frontend/src/app/workspaces/system/scan-tab.spec.ts`
- Modify: `frontend/src/app/workspaces/system/settings-tab.ts` (save note ~:296-309, the `SETTINGS_RESTART_HINT` export ~:30-31)
- Modify: `frontend/src/app/workspaces/system/settings-tab.component.scss` (`.hot-reload` ~:289-291 deleted)
- Modify: `frontend/src/app/workspaces/system/settings-tab.spec.ts`

**Interfaces:**
- Consumes: `store.loadRestartStatus()`, `store.restartRequest()`, `store.restartOutcome()`, `store.restartError()`, `store.restartAvailable()` (V272-12); `RestartRequest` (`models.ts`, V272-12); `dateTime` (`ui/format`); the save reply's `restart_required` (labels) and `hot_reload` (V272-9).
- Produces: `scan-tab.ts` exports `restartRequestMeta(request: RestartRequest | null): string | null`; `settings-tab.ts` exports `SETTINGS_SAVED_APPLY = 'The bot and refresher apply it within 30 seconds.'`.

What changes on screen (spec A1: "Settings save no longer SIGHUPs; its message says applied within 30 seconds; restart-only fields still offer the restart request"):

| Where | Before | After |
|---|---|---|
| Bot process, watcher alive | "restarts the bot container" | asks the host; "within about 15 seconds" |
| Bot process, watcher silent | "no Docker socket mounted" | watcher has not checked in for 2 minutes; manual command; `logs/restart-watcher.log` |
| Bot process, any request | nothing | `Last request #7 by admin, <time>; resolved <time>.` (no IP: it stays in the table) |
| Settings, after a save | "The bot was not signalled — ..." on a failed SIGHUP | `SETTINGS_SAVED_APPLY`; restart-only labels name Restart bot on the Scan tab |

The Settings tab's header action is Discard (`system.ts::TAB_ACTION`), so the save note points at the Scan tab rather than at a header button that is not there. All copy is paragraphs and inline spans that wrap; nothing gains a fixed width.

- [ ] **Step 1: Write the failing tests**

In `frontend/src/app/workspaces/system/scan-tab.spec.ts`, change the import to `import { SCAN_CONTROLS, restartRequestMeta } from './scan-tab';`, replace `expect(src).toContain('Restarting is unavailable in this deployment');` with `expect(src).toContain('Restarting is unavailable right now');`, and append:

```ts
describe('Bot process panel (v272 A1: a host watcher, no Docker socket)', () => {
  const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/scan-tab.ts'), 'utf8');

  it('describes the host watcher and its log, never a Docker socket', () => {
    expect(src).not.toContain('Docker socket');
    expect(src).toContain('within about 15 seconds');
    expect(src).toContain('logs/restart-watcher.log');
  });

  it('reads the restart status when the tab opens', () => {
    expect(src).toMatch(/constructor\(\)\s*\{\s*this\.store\.loadRestartStatus\(\);/);
  });

  it('shows the outcome as a status and a refusal as an alert', () => {
    expect(src).toContain('<p [class]="outcome.tone" role="status">');
    expect(src).toMatch(/@if \(store\.restartError\(\); as message\)\s*\{\s*<p class="error" role="alert">/);
  });

  it('names the last request by id and requester, and its resolution once there is one', () => {
    expect(restartRequestMeta(null)).toBeNull();
    const request = {
      id: 7,
      status: 'requested' as const,
      requested_at: '2026-12-16T12:00:00+00:00',
      resolved_at: null,
      requested_by: 'admin',
    };
    const waiting = restartRequestMeta(request)!;
    expect(waiting).toMatch(/^Last request #7 by admin, .+\.$/);
    expect(waiting).not.toContain('resolved');
    const done = restartRequestMeta({
      ...request,
      status: 'completed',
      resolved_at: '2026-12-16T12:00:20+00:00',
    })!;
    expect(done).toContain('; resolved ');
  });
});
```

In `frontend/src/app/workspaces/system/settings-tab.spec.ts`, change the import to `import { SettingsTab, SETTINGS_RESTART_HINT, SETTINGS_SAVED_APPLY } from './settings-tab';` and append:

```ts
describe('SettingsTab after a save (v272 A1: no SIGHUP)', () => {
  const ROW = { key: 'RISK_PCT', label: 'Risk per trade', old: 'x', new: 'y', sensitive: false };

  async function saved(restartRequired: string[]) {
    const { fixture, backend } = seed();
    fixture.detectChanges();
    const sections = [{ name: 'Risk', icon: 'settings', description: '', fields: [field('RISK_PCT')] }];
    backend.expectOne('/api/v1/system/settings').flush(payload({ sections }));
    await fixture.whenStable();
    const store = TestBed.inject(SystemStore);
    store.edit(store.fields()[0], 'y');
    store.previewChanges();
    backend
      .expectOne('/api/v1/system/settings/preview')
      .flush({ diff: [ROW], restart_required: restartRequired });
    store.save();
    backend.expectOne({ url: '/api/v1/system/settings', method: 'PUT' }).flush({
      diff: [ROW],
      restart_required: restartRequired,
      hot_reload: { ok: true, message: 'Saved -- applied within 30 seconds.' },
    });
    backend.expectOne({ url: '/api/v1/system/settings', method: 'GET' }).flush(payload({ sections }));
    await fixture.whenStable();
    fixture.detectChanges();
    return (fixture.nativeElement as HTMLElement).querySelector('.saved')!;
  }

  it('names the 30-second poll and no signal', async () => {
    const note = await saved([]);
    expect(note.textContent).toContain('Saved 1 change.');
    expect(note.textContent).toContain(SETTINGS_SAVED_APPLY);
    expect(note.textContent).not.toContain('signalled');
    expect(note.querySelector('.restart-note')).toBeNull();
  });

  it('still offers the restart for restart-only fields', async () => {
    const note = await saved(['Risk per trade']);
    expect(note.querySelector('.restart-note')!.textContent).toContain(
      'Risk per trade take effect only after a bot restart',
    );
    expect(note.textContent).toContain('Restart bot on the Scan tab');
  });

  it('drops the failed-signal branch and its style', () => {
    const src = readFileSync(join(process.cwd(), 'src/app/workspaces/system/settings-tab.ts'), 'utf8');
    expect(src).not.toContain('hot_reload.ok');
    expect(src).not.toContain('was not signalled');
    expect(componentCss('app/workspaces/system/settings-tab.ts')).not.toContain('.hot-reload');
  });
});
```

`field()` and `payload()` are the spec's existing helpers (function declarations, hoisted).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/scan-tab.spec.ts`
Run: `cd frontend && npx ng test --include src/app/workspaces/system/settings-tab.spec.ts`
Expected: FAIL to compile: `restartRequestMeta` and `SETTINGS_SAVED_APPLY` are not exported.

- [ ] **Step 3: The Scan tab**

In `frontend/src/app/workspaces/system/scan-tab.ts`:

1. Add `import { RestartRequest } from '../../api/models';` beside the other imports.
2. In the class docstring, replace the `**Restart degrades honestly.** ...` paragraph with:

```ts
 * **Restart is a request (v272 A1).** No container holds the Docker socket:
 * Restart bot writes a row, a host watcher restarts the bot within about
 * 15 s, and the bot records the outcome when it boots. `restart_available`
 * is the watcher's liveness; without it a request would only sit there until
 * it expires, so the panel says so and gives the manual command. The outcome
 * shown is the one recorded (or `expired`), never a guessed success.
```

3. Above the `@Component`, add:

```ts
/** "Last request #7 by admin, <time>; resolved <time>." -- who asked and
 *  when; the client IP stays in the table (audit only). */
export function restartRequestMeta(request: RestartRequest | null): string | null {
  if (!request) return null;
  const asked = `Last request #${request.id} by ${request.requested_by}, ${dateTime(request.requested_at)}`;
  return request.resolved_at ? `${asked}; resolved ${dateTime(request.resolved_at)}.` : `${asked}.`;
}
```

4. Replace the Bot process panel's `@if (store.restartAvailable()) { ... } @else { ... }` with:

```html
      @if (store.restartAvailable()) {
        <p class="explain">
          Restart bot, in the page header, asks the host to restart the bot
          container; it happens within about 15 seconds. Open positions are
          unaffected — they live in the database, not in the process.
        </p>
      } @else {
        <!-- Not a failure: the host restart watcher has not checked in, so a
             request would wait unanswered until it expires. -->
        <p class="explain">
          Restarting is unavailable right now — the host restart watcher has
          not checked in for over 2 minutes. Restart on the host with
          <code>docker compose restart bot</code> and check
          <code>logs/restart-watcher.log</code>.
        </p>
      }

      @if (requestMeta(); as meta) {
        <p class="meta">{{ meta }}</p>
      }
```

leaving V272-12's outcome and error blocks below it.

5. In the class, add after `lastSeen`:

```ts
  protected readonly requestMeta = computed(() => restartRequestMeta(this.store.restartRequest()));

  constructor() {
    // No SSE event carries restart rows: read once on open; the store polls
    // while a request waits (RESTART_POLL_MS).
    this.store.loadRestartStatus();
  }
```

- [ ] **Step 4: The Settings save note**

In `frontend/src/app/workspaces/system/settings-tab.ts`, add under `SETTINGS_RESTART_HINT`:

```ts
/** v272 A1: a save sends no signal; bot and refresher re-read .env every 30 s. */
export const SETTINGS_SAVED_APPLY = 'The bot and refresher apply it within 30 seconds.';
```

replace the `@if (store.saved(); as saved) { ... }` block with:

```html
    @if (store.saved(); as saved) {
      <p class="saved" role="status">
        Saved {{ saved.diff.length }} change{{ saved.diff.length === 1 ? '' : 's' }}.
        {{ savedApply }}
        @if (saved.restart_required.length) {
          <!-- v272 A1: restart-only fields still offer the restart; the
               button lives in the Scan tab's header (this tab's is Discard). -->
          <span class="restart-note">
            {{ saved.restart_required.join(', ') }} take effect only after a bot
            restart — use Restart bot on the Scan tab.
          </span>
        }
      </p>
    }
```

and add `protected readonly savedApply = SETTINGS_SAVED_APPLY;` beside `restartHint`. In `settings-tab.component.scss`, delete the `.hot-reload { color: var(--warn); }` rule; `.restart-note` stays.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd frontend && npx ng test --include src/app/workspaces/system/scan-tab.spec.ts`
Run: `cd frontend && npx ng test --include src/app/workspaces/system/settings-tab.spec.ts`
Run: `cd frontend && npx ng test --include src/app/workspaces/system/system.spec.ts`
Expected: PASS.

Then check the two screens at three widths: start the dev server, sign in through a Playwright script that loads `.env`'s `ADMIN_USERNAME`/`ADMIN_PASSWORD` inside (never printed), enter at `/app/dashboard`, then open System → Scan and System → Settings at 390, 820 and 1280 px. The Bot process paragraphs, the meta line and the save note wrap with no horizontal scroll; `logs/restart-watcher.log` breaks onto its own line on the phone rather than overflowing.

- [ ] **Step 6: Commit**

```bash
git add frontend/src/app/workspaces/system/scan-tab.ts frontend/src/app/workspaces/system/scan-tab.spec.ts frontend/src/app/workspaces/system/settings-tab.ts frontend/src/app/workspaces/system/settings-tab.component.scss frontend/src/app/workspaces/system/settings-tab.spec.ts
git commit -m "feat(v272): Bot process and Settings copy for the host restart watcher (V272-12b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

