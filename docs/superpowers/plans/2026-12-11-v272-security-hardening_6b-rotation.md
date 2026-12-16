# v272 — Security hardening, part 6b: ordered secret rotation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec B5: every secret ever pushed (V272-16b's rotation list) is rotated, one at
a time, each with a verify and a rollback, the dates kept in
`docs/security/rotation.md`. V272-23 builds the read-only checker that makes
each verify mechanical; V272-23b writes the checklist and runs rows 1–5, 8
and 9 on production. Rows 6 and 7 (the admin password hash and the TOTP key)
wait for Part C and are V272-42's.

Split from part 6 (`_6-rollout-rotation.md`) for the 1500-line cap; its
conventions apply here too: `WT=.claude/worktrees/v272-security-hardening`,
`S=<scratchpad>`, `ssh-hetzner.sh` expands `$...` locally (VM-side work goes in
a heredoc piped to `"bash -s"`), every production change waits for the
partner's go-ahead under `mirror-prod`, and no `.env` value is ever printed:
secrets are generated on the VM or typed by the partner into a hidden prompt
there.

# Phase B5 — Ordered rotation

### Task V272-23: The rotation checker and the rotation pointers

**Model:** sonnet — one stdlib script with a table of read-only checks, given in full with tests over a fake runner; plus comment lines.

**Files:**
- Create: `scripts/ops/rotation_check.py`
- Create: `tests/scripts/test_rotation_check.py`
- Modify: `.env.example` (comments only: rotation pointers above `DISCORD_TOKEN`, `ETORO_USER_KEY`, `ALPACA_API_KEY_ID`, the Cloudflare tunnel note and `DATABASE_URL`)
- Modify: `deploy/hetzner-setup.sh` (the closing heredoc's step 1)
- Modify: `.gitattributes` (one LF row: the script runs on the Linux host)

**Interfaces:**
- Consumes: container names (`swing-bot`, `swing-bot-admin`, `swing-bot-cloudflared`, `swing-db`), the admin's `data/admin_session_secret` (`helpers.SECRET_KEY_PATH`, a 64-char hex key created when missing), `bot_heartbeat.ts`, the per-process roles from V272-20, `swingbot.core.db.engine.get_engine()`, `config.ALPACA_API_KEY_ID` / `config.ALPACA_API_SECRET_KEY`.
- Produces: `rotation_check.ROWS = ("1", "2", "3", "4", "5", "8", "9")`; `rotation_check.CHECKS: dict[str, tuple[Check, ...]]` with `Check = Callable[[Run, datetime | None], tuple[bool, str]]` and `Run = Callable[[list[str]], tuple[int, str]]`; `rotation_check.verify(row: str, run: Run, *, since: datetime | None = None) -> tuple[bool, str]`; `rotation_check.parse_ts(text: str) -> datetime` (aware UTC; `ValueError` on junk); `rotation_check.run_command(argv) -> tuple[int, str]`; `rotation_check.main(argv=None, *, run=run_command) -> int` (`--row`, `--since`; prints `rotation_check row <n>: ok|FAILED (<detail>)`; 0 ok, 1 failed, 2 bad arguments). V272-23b runs it after each rotation; V272-42 may add rows 6–7.

Spec B5's "Verify" column, made mechanical where it can be: each row's checks read state only and print no secret (the Alpaca check prints the HTTP status the data API answered, nothing else). `--since` (the rotation's UTC time) makes "restarted after the rotation" part of the verdict. The partner-visible parts of a verify (sign in again, one ops post) stay manual in V272-23b.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_rotation_check.py`:

```python
"""V272-23: scripts/ops/rotation_check.py over a fake VM (no docker, no network)."""
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import rotation_check as rc  # noqa: E402

SINCE = datetime(2026, 12, 20, 9, 0, tzinfo=timezone.utc)
AFTER = "2026-12-20T09:05:01.123456789Z"
BEFORE = "2026-12-19T22:00:00.5Z"


def fake(overrides=()):
    """A healthy VM after a rotation at SINCE; `overrides` win (needle -> (rc, stdout))."""
    answers = list(overrides) + [
        ("swing-bot-admin", (0, f"healthy {AFTER}")),
        ("stat -c", (0, f"{int(SINCE.timestamp()) + 60} 64")),
        ("alembic current", (0, "v272_002 (head)")),
        ("exec -T bot python -c import sqlalchemy", (0, "swingbot_bot")),
        ("exec -T admin python -c import sqlalchemy", (0, "swingbot_admin")),
        ("exec -T refresher python -c import sqlalchemy", (0, "swingbot_bot")),
        ("from bot_heartbeat", (0, "42")),
        ("swing-bot-cloudflared", (0, f"running {AFTER}")),
        ("{{.State.StartedAt}} swing-bot", (0, f"running {AFTER}")),
        ("{{.Config.Image}} swing-bot", (0, "ghcr.io/owner/repo:sha-abc")),
        ("docker pull", (0, "")),
        ("curl", (0, "200")),
        ("import urllib", (0, "200")),
        ("ETORO_USER_KEY", (0, "1")),
        ("ETORO_API_KEY", (1, "0")),
    ]
    calls = []

    def run(argv):
        calls.append(argv)
        line = " ".join(argv)
        return next((answer for needle, answer in answers if needle in line), (1, ""))

    run.calls = calls
    return run


@pytest.mark.parametrize("row", rc.ROWS)
def test_every_row_passes_on_a_healthy_vm(row):
    ok, detail = rc.verify(row, fake(), since=SINCE)
    assert ok, detail


@pytest.mark.parametrize("row", ["6", "7", "10", "x"])
def test_rows_this_script_does_not_own_are_refused_without_a_command(row):
    run = fake()
    ok, detail = rc.verify(row, run)
    assert not ok and "V272-42" in detail and run.calls == []


def test_row_1_needs_a_new_secret_file_and_a_healthy_restarted_admin():
    old = int(SINCE.timestamp()) - 60
    assert not rc.verify("1", fake([("stat -c", (0, f"{old} 64"))]), since=SINCE)[0]
    assert not rc.verify("1", fake([("stat -c", (0, f"{old + 120} 8"))]), since=SINCE)[0]
    assert not rc.verify("1", fake([("stat -c", (1, ""))]), since=SINCE)[0]
    assert not rc.verify("1", fake([("swing-bot-admin", (0, f"unhealthy {AFTER}"))]), since=SINCE)[0]
    assert not rc.verify("1", fake([("swing-bot-admin", (0, f"healthy {BEFORE}"))]), since=SINCE)[0]


def test_row_2_names_a_process_on_the_wrong_role():
    ok, detail = rc.verify("2", fake([("exec -T admin python -c import sqlalchemy", (0, "swingbot"))]))
    assert not ok and "admin=swingbot" in detail


@pytest.mark.parametrize("override", [
    ("alembic current", (0, "v272_001")),
    ("from bot_heartbeat", (0, "601")),
    ("from bot_heartbeat", (0, "")),
    ("exec -T bot python -c import sqlalchemy", (1, "")),
])
def test_row_2_fails_on_any_broken_part(override):
    assert not rc.verify("2", fake([override]))[0]


def test_row_3_needs_the_bot_restarted_after_the_rotation():
    ok, detail = rc.verify("3", fake([("{{.State.StartedAt}} swing-bot", (0, f"running {BEFORE}"))]), since=SINCE)
    assert not ok and "not restarted" in detail
    assert rc.verify("3", fake([("{{.State.StartedAt}} swing-bot", (0, f"running {BEFORE}"))]))[0]


def test_row_4_fails_when_the_site_does_not_answer():
    ok, detail = rc.verify("4", fake([("curl", (0, "502"))]), since=SINCE)
    assert not ok and "HTTP 502" in detail


def test_row_5_reports_only_the_status_code():
    ok, detail = rc.verify("5", fake([("import urllib", (0, "401"))]))
    assert not ok and detail == "alpaca data API HTTP 401"


def test_row_8_fails_when_the_running_image_cannot_be_pulled():
    assert not rc.verify("8", fake([("docker pull", (1, ""))]))[0]
    assert not rc.verify("8", fake([("{{.Config.Image}} swing-bot", (1, ""))]))[0]


def test_row_9_reports_whether_the_etoro_keys_are_set_and_never_fails():
    ok, detail = rc.verify("9", fake())
    assert ok and "ETORO_USER_KEY set" in detail and "ETORO_API_KEY empty" in detail


def test_no_command_carries_a_key_value():
    run = fake()
    for row in rc.ROWS:
        rc.verify(row, run, since=SINCE)
    flat = " ".join(" ".join(argv) for argv in run.calls)
    assert "APCA-API-KEY-ID': config.ALPACA_API_KEY_ID" in flat      # read inside the container
    assert "DISCORD_TOKEN" not in flat and "PASSWORD" not in flat


@pytest.mark.parametrize("text, expected", [
    ("2026-12-20T09:05:01.123456789Z", datetime(2026, 12, 20, 9, 5, 1, tzinfo=timezone.utc)),
    ("2026-12-20T10:05:01+01:00", datetime(2026, 12, 20, 9, 5, 1, tzinfo=timezone.utc)),
    ("2026-12-20T09:05:01", datetime(2026, 12, 20, 9, 5, 1, tzinfo=timezone.utc)),
])
def test_parse_ts_reads_docker_and_iso_times_as_utc(text, expected):
    assert rc.parse_ts(text) == expected


@pytest.mark.parametrize("text", ["", "yesterday", "2026-12-20"])
def test_parse_ts_refuses_anything_else(text):
    with pytest.raises(ValueError):
        rc.parse_ts(text)


def test_main_prints_one_verdict_and_exits_by_it(capsys):
    assert rc.main(["--row", "4", "--since", "2026-12-20T09:00:00Z"], run=fake()) == 0
    assert capsys.readouterr().out.startswith("rotation_check row 4: ok (")
    assert rc.main(["--row", "4"], run=fake([("curl", (0, "502"))])) == 1
    assert "FAILED" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [["--row", "6"], ["--row", "2", "--since", "soon"], []])
def test_main_rejects_bad_arguments(argv):
    with pytest.raises(SystemExit) as exc:
        rc.main(argv, run=fake())
    assert exc.value.code == 2


def test_the_example_and_the_bootstrap_point_at_the_rotation_checklist():
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for row in (2, 3, 4, 5, 9):
        assert f"docs/security/rotation.md row {row}" in example, row
    setup = (ROOT / "deploy" / "hetzner-setup.sh").read_text(encoding="utf-8")
    assert "docs/security/rotation.md (one at a time" in setup
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py`
Expected: FAIL at collection — `ModuleNotFoundError: No module named 'rotation_check'`.

- [ ] **Step 3: Write `scripts/ops/rotation_check.py`**

```python
#!/usr/bin/env python3
"""Verify one B5 rotation row on the VM (v272 spec B5). Read-only; one verdict line.

Runs ON the VM from the checkout, stdlib only, so it also runs piped:

    bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 - --row 2 --since 2026-12-20T09:00:00Z" < scripts/ops/rotation_check.py

Rows 1-5, 8 and 9 of docs/security/rotation.md; rows 6 and 7 are Part C's
(V272-42). Every check reads state -- container status and start time, file
age, one HTTP status, a pull of the running image -- and none prints a secret.
--since (the rotation's UTC time) requires the affected container, or the
session-secret file, to be newer than the rotation.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Callable

Run = Callable[[list[str]], tuple[int, str]]
Check = Callable[[Run, "datetime | None"], tuple[bool, str]]

PSQL = ["docker", "exec", "swing-db", "psql", "-U", "swingbot", "-d", "swingbot", "-Atc"]
SECRET_FILE = "data/admin_session_secret"
SITE = "https://bomeo-capital.com/"
HEARTBEAT_MAX_S = 600
EXPECTED_ROLES = {"bot": "swingbot_bot", "admin": "swingbot_admin", "refresher": "swingbot_bot"}
CURRENT_USER = ("import sqlalchemy as sa\n"
                "from swingbot.core.db.engine import get_engine\n"
                "with get_engine().connect() as c: print(c.execute(sa.text('select current_user')).scalar())")
ALPACA = ("import urllib.error, urllib.request\n"
          "from swingbot import config\n"
          "req = urllib.request.Request('https://data.alpaca.markets/v2/stocks/SPY/bars/latest?feed=iex', "
          "headers={'APCA-API-KEY-ID': config.ALPACA_API_KEY_ID, 'APCA-API-SECRET-KEY': config.ALPACA_API_SECRET_KEY})\n"
          "try:\n"
          "    print(urllib.request.urlopen(req, timeout=20).status)\n"
          "except urllib.error.HTTPError as exc:\n"
          "    print(exc.code)")
_TS = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?")


def parse_ts(text: str) -> datetime:
    """Docker's RFC 3339 time (nanoseconds, Z) or an ISO time, as aware UTC."""
    match = _TS.fullmatch(text.strip())
    if not match:
        raise ValueError(f"not a timestamp: {text!r}")
    zone = match.group(2) or "Z"
    value = datetime.fromisoformat(match.group(1) + ("+00:00" if zone == "Z" else zone))
    return value.astimezone(timezone.utc)


def _after(started: str, since: datetime | None) -> bool:
    if since is None:
        return True
    try:
        return parse_ts(started) >= since
    except ValueError:
        return False


def _last_line(out: str) -> str:
    lines = out.strip().splitlines()
    return lines[-1].strip() if lines else ""


def admin_healthy(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(["docker", "inspect", "-f", "{{.State.Health.Status}} {{.State.StartedAt}}", "swing-bot-admin"])
    status, _, started = out.partition(" ")
    fresh = _after(started, since)
    detail = f"admin {status or 'missing'}" + ("" if fresh else " (not restarted since --since)")
    return rc == 0 and status == "healthy" and fresh, detail


def _container(name: str) -> Check:
    def check(run: Run, since: datetime | None) -> tuple[bool, str]:
        rc, out = run(["docker", "inspect", "-f", "{{.State.Status}} {{.State.StartedAt}}", name])
        status, _, started = out.partition(" ")
        fresh = _after(started, since)
        detail = f"{name} {status or 'missing'}" + ("" if fresh else " (not restarted since --since)")
        return rc == 0 and status == "running" and fresh, detail
    return check


def session_secret(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(["stat", "-c", "%Y %s", SECRET_FILE])
    try:
        mtime, size = (int(part) for part in out.split())
    except ValueError:
        return False, "session secret missing"
    fresh = since is None or mtime >= since.timestamp()
    detail = f"session secret {size} bytes" + ("" if fresh else ", older than --since")
    return rc == 0 and size >= 32 and fresh, detail


def alembic_head(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(["docker", "compose", "exec", "-T", "bot", "alembic", "current"])
    at_head = rc == 0 and "(head)" in out
    return at_head, "alembic at head" if at_head else "alembic not at head"


def roles(run: Run, since: datetime | None) -> tuple[bool, str]:
    seen = {}
    for service in EXPECTED_ROLES:
        rc, out = run(["docker", "compose", "exec", "-T", service, "python", "-c", CURRENT_USER])
        seen[service] = _last_line(out) if rc == 0 else "error"
    ok = all(seen[service] == role for service, role in EXPECTED_ROLES.items())
    return ok, " ".join(f"{service}={user}" for service, user in seen.items())


def heartbeat(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(PSQL + ["select extract(epoch from now() - ts)::int from bot_heartbeat"])
    try:
        age = int(out.strip())
    except ValueError:
        return False, "no heartbeat"
    return rc == 0 and age <= HEARTBEAT_MAX_S, f"heartbeat {age} s"


def site(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "20", SITE])
    code = out.strip() or "none"
    return rc == 0 and code in {"200", "302", "401"}, f"site HTTP {code}"


def alpaca(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, out = run(["docker", "compose", "exec", "-T", "bot", "python", "-c", ALPACA])
    code = _last_line(out) or "none"
    return rc == 0 and code == "200", f"alpaca data API HTTP {code}"


def ghcr_pull(run: Run, since: datetime | None) -> tuple[bool, str]:
    rc, image = run(["docker", "inspect", "-f", "{{.Config.Image}}", "swing-bot"])
    if rc != 0 or not image.strip():
        return False, "no running bot image"
    pulled, _ = run(["docker", "pull", "-q", image.strip()])
    return pulled == 0, f"pull {'ok' if pulled == 0 else 'FAILED'} {image.strip()}"


def etoro(run: Run, since: datetime | None) -> tuple[bool, str]:
    states = []
    for key in ("ETORO_USER_KEY", "ETORO_API_KEY"):
        _, out = run(["grep", "-cE", f"^{key}=['\"]?[^'\"[:space:]]", ".env"])
        states.append(f"{key} {'empty' if out.strip() in {'', '0'} else 'set'}")
    return True, ", ".join(states) + " (nothing calls eToro yet: no live verify)"


CHECKS: dict[str, tuple[Check, ...]] = {
    "1": (session_secret, admin_healthy),
    "2": (alembic_head, roles, heartbeat, admin_healthy),
    "3": (_container("swing-bot"), heartbeat),
    "4": (_container("swing-bot-cloudflared"), site),
    "5": (alpaca,),
    "8": (ghcr_pull,),
    "9": (etoro,),
}
ROWS = tuple(CHECKS)


def verify(row: str, run: Run, *, since: datetime | None = None) -> tuple[bool, str]:
    checks = CHECKS.get(str(row))
    if checks is None:
        return False, f"row {row} is not checked here (rows {', '.join(ROWS)}; 6 and 7 are V272-42's)"
    results = [check(run, since) for check in checks]
    return all(ok for ok, _ in results), "; ".join(detail for _, detail in results)


def run_command(argv: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__
    return proc.returncode, proc.stdout.strip()


def main(argv: list[str] | None = None, *, run: Run = run_command) -> int:
    parser = argparse.ArgumentParser(description="Verify one v272 B5 rotation row (read-only).")
    parser.add_argument("--row", required=True, choices=ROWS)
    parser.add_argument("--since", type=parse_ts, default=None, help="the rotation's UTC time, ISO 8601")
    args = parser.parse_args(argv)
    ok, detail = verify(args.row, run, since=args.since)
    print(f"rotation_check row {args.row}: {'ok' if ok else 'FAILED'} ({detail})")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

Add to `.gitattributes`, under the restart watcher's row: `scripts/ops/rotation_check.py text eol=lf` (it runs on the Linux host).

- [ ] **Step 4: The pointers**

`.env.example` (comment lines only; keys and values unchanged):
- Directly above `DISCORD_TOKEN=your-bot-token-here`: `# Rotation: docs/security/rotation.md row 3 (reset in the Developer Portal, write in place, restart the bot).`
- Directly above `ETORO_USER_KEY=`: `# Rotation: docs/security/rotation.md row 9.`
- Directly above `ALPACA_API_KEY_ID=`: `# Rotation: docs/security/rotation.md row 5 (regenerate at Alpaca; both keys change together).`
- Directly after the line ending `Full setup: docs/deploy/CLOUDFLARE_TUNNEL.md.`: `# Rotation of CLOUDFLARE_TUNNEL_TOKEN: docs/security/rotation.md row 4.`
- Directly above `DATABASE_URL=postgresql+psycopg://swingbot:change-me@db:5432/swingbot`: `# Rotation: docs/security/rotation.md row 2 -- ALTER ROLE first, then this URL and POSTGRES_PASSWORD, in place.`

`deploy/hetzner-setup.sh`, closing heredoc, step 1: after the line `     ADMIN_USERNAME, ADMIN_PASSWORD -- don't leave the admin defaults.)` add:

```text
     Every secret is new for this server. Rotate them later per
     docs/security/rotation.md (one at a time, .env edited in place, never sed -i).
```

- [ ] **Step 5: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py
python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
python scripts/dev/complexity_gate.py
bash -n deploy/hetzner-setup.sh && echo syntax-ok
```

Expected: PASS, the gate clean (every function under 6), `syntax-ok`.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/rotation_check.py tests/scripts/test_rotation_check.py .env.example deploy/hetzner-setup.sh .gitattributes
git commit -m "feat(v272): rotation_check.py verifies each B5 rotation row read-only (V272-23)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-23b: The rotation checklist, and rows 1–5, 8, 9 on production

**Model:** opus — seven live secret rotations, one at a time, each gated; a wrong order (a role password before its URL, a token before the restart) takes the bot or the site offline.

**Files:**
- Create: `docs/security/rotation.md`
- Modify: `tests/scripts/test_rotation_check.py` (created by V272-23; two checklist tests)
- Modify: `docs/security/rollout-log.md` (the `## V272-23` section)

**Interfaces:**
- Consumes: `rotation_check.py` (V272-23); `docs/security/2026-12-secret-scan.md` `## Rotation list` and `### Extra rotations` (V272-16b, plus any extra V272-22b found); `apply_db_roles.py` (V272-3b); the role URLs (V272-20); the GHCR login (V272-22b); `env_set.get_value`, `set_value`, `write_in_place`, `_snapshot_or_warn`.
- Produces: `docs/security/rotation.md` — header `| # | Secret | Rotated (UTC) | Verify | Result | Rollback used |`, rows 1–9 (6 and 7 read `V272-42` until V272-42 fills them), `### Extra rotations`, one `## Row <n>` procedure per row. (Split from V272-23 at write time, 20 KB cap.)

Spec B5: one at a time; `.env` in place, `.env.bak` first; each row's verify passes before the next starts. Order: 1, 2, 3, 4, 5, 8, 9, then the extras. Do rows 2, 3 and 5 outside US regular hours (they restart the bot).

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_rotation_check.py`:

```python
# --- the checklist (V272-23b) ----------------------------------------------------

import re  # noqa: E402

ROTATION = ROOT / "docs" / "security" / "rotation.md"
SCAN = ROOT / "docs" / "security" / "2026-12-secret-scan.md"
ROTATION_HEADER = "| # | Secret | Rotated (UTC) | Verify | Result | Rollback used |"
WHEN = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"


def _table(text, header):
    lines = text.splitlines()
    start = lines.index(header)
    rows = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows


def _section(text, heading):
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def test_rows_1_to_5_8_and_9_are_rotated_and_verified():
    rows = {row[0]: row for row in _table(ROTATION.read_text(encoding="utf-8"), ROTATION_HEADER)}
    assert sorted(rows, key=int) == [str(n) for n in range(1, 10)]
    for n in ("1", "2", "3", "4", "5", "8"):
        assert re.fullmatch(WHEN, rows[n][2]) and rows[n][4] == "ok", rows[n]
    assert re.fullmatch(WHEN + r"|n/a \(not set\)", rows["9"][2]), rows["9"]
    for n in ("6", "7"):
        assert re.fullmatch(WHEN + r"|V272-42", rows[n][2]), rows[n]


def test_every_extra_rotation_from_the_scan_is_carried_and_done():
    scan = _section(SCAN.read_text(encoding="utf-8"), "### Extra rotations")
    mine = _section(ROTATION.read_text(encoding="utf-8"), "### Extra rotations")
    for line in scan.strip().splitlines():
        if line.strip() in {"", "None."}:
            continue
        rule = line.strip().lstrip("-* ").split()[0].strip("`:,")
        assert rule in mine, rule
    assert "pending" not in mine
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py`
Expected: the two new tests FAIL (`FileNotFoundError` on `rotation.md`); V272-23's tests PASS.

- [ ] **Step 3: Write `docs/security/rotation.md`**

Copy the `### Extra rotations` lines from `2026-12-secret-scan.md` into the same section here, each ending `— pending`. The file:

````markdown
# Secret rotation (v272 B5)

Spec B5; the list comes from [2026-12-secret-scan.md](2026-12-secret-scan.md) § Rotation list. **Anything ever pushed is compromised:** every row is rotated, live or not, one at a time, and verified before the next starts. `.env` is edited in place (never `sed -i`; it is a single-file bind mount), `.env.bak` written first. No value is ever printed, pasted into chat or written here.

A value reaches `.env` one of two ways:
- **Generated on the VM** (rows 1, 2): a script run there creates and writes it; only a verdict comes back.
- **Issued by a provider** (rows 3, 4, 5, 9): the partner, in their own SSH session on the VM, runs the hidden prompt below and pastes the new value; nothing echoes.

```bash
cd /opt/swing-bot && python3 - KEY_NAME <<'PY'
"""Write one secret into .env in place from a hidden prompt (v272 B5)."""
import getpass
import os
import sys

sys.path.insert(0, "scripts/ops")
import env_set  # noqa: E402

key = sys.argv[1]
value = getpass.getpass(f"new {key} (hidden): ").strip()
if not value or "\n" in value or "\r" in value:
    sys.exit("empty or multi-line value: nothing written")
text = open(".env", encoding="utf-8", newline="").read()
with open(".env.bak", "w", encoding="utf-8", newline="") as handle:
    handle.write(text)
inode = os.stat(".env").st_ino
env_set.write_in_place(".env", env_set.set_value(text, key, value))
if os.stat(".env").st_ino != inode:
    sys.exit(".env changed inode: restart the containers")
env_set._snapshot_or_warn(".env", "after")
print(f"{key} written in place; the previous file is .env.bak")
PY
```

Verify each row from the dev machine with `T` = the UTC time taken just before the rotation (`date -u +%Y-%m-%dT%H:%M:%SZ`):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 - --row <n> --since $T" < scripts/ops/rotation_check.py
```

| # | Secret | Rotated (UTC) | Verify | Result | Rollback used |
|---|---|---|---|---|---|
| 1 | session secret | pending | `--row 1`; admin and a viewer must sign in again | pending | — |
| 2 | Postgres passwords: owner, `swingbot_bot`, `swingbot_admin` | pending | `--row 2`; a bot tick; an admin page | pending | — |
| 3 | `DISCORD_TOKEN` | pending | `--row 3`; one post in the ops channel | pending | — |
| 4 | `CLOUDFLARE_TUNNEL_TOKEN` | pending | `--row 4`; the site loads from outside | pending | — |
| 5 | Alpaca keys | pending | `--row 5` (data API answers 200) | pending | — |
| 6 | admin password → `ADMIN_PASSWORD_HASH` | V272-42 | login + TOTP | V272-42 | — |
| 7 | `ADMIN_TOTP_KEY` | V272-42 | `rotate_totp_key.py`; login + TOTP | V272-42 | — |
| 8 | GHCR pull token | pending | `--row 8` (pull of the running image) | pending | — |
| 9 | eToro keys, only if set | pending | `--row 9` (set or empty; nothing calls eToro yet) | pending | — |

### Extra rotations

<lines copied from the scan doc, each ending "— pending"; or "None.">

## Row 1 — session secret

Moves the key aside; the admin (uid 10001) creates a new one at start. Every session ends; 2FA (Part C) is unaffected, its key is separate.

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && mv data/admin_session_secret data/admin_session_secret.bak-v272 && docker compose restart admin && sleep 30"
```

After the verify passes and the partner and a viewer have signed in again: `rm data/admin_session_secret.bak-v272` (on the VM). Rollback: `mv data/admin_session_secret.bak-v272 data/admin_session_secret && docker compose restart admin`.

## Row 2 — Postgres passwords

Owner first (only migrations and `apply_db_roles.py` sign in as the owner over TCP; local-socket users are untouched), then the URLs, then `apply_db_roles.py` gives the roles their new passwords, then the three services restart. Running sessions survive a password change. Refuses if `log_statement` is not `none` (the `ALTER ROLE` would be logged).

```bash
cat > "$S/rot2.sh" <<'SH'
set -euo pipefail
cd /opt/swing-bot
[ "$(docker exec swing-db psql -U swingbot -d swingbot -Atc 'show log_statement')" = none ] || { echo "log_statement is not none: stop"; exit 1; }
python3 - <<'PY'
"""Row 2: new owner and role passwords. Prints key names only."""
import os
import secrets
import subprocess
import sys
from urllib.parse import urlsplit, urlunsplit

sys.path.insert(0, "scripts/ops")
import env_set  # noqa: E402

PSQL = ["docker", "exec", "-i", "swing-db", "psql", "-U", "swingbot", "-d", "swingbot", "-v", "ON_ERROR_STOP=1", "-q"]


def with_password(url, password):
    p = urlsplit(url)
    host = p.hostname + (f":{p.port}" if p.port else "")
    return urlunsplit((p.scheme, f"{p.username}:{password}@{host}", p.path, p.query, ""))


text = open(".env", encoding="utf-8", newline="").read()
owner, bot, admin = (secrets.token_urlsafe(32) for _ in range(3))
plan = {"DATABASE_URL": (owner, ""), "DATABASE_URL_BOT": (bot, "'"),
        "DATABASE_URL_REFRESHER": (bot, "'"), "DATABASE_URL_ADMIN": (admin, "'")}
new = text
for key, (password, quote) in plan.items():
    current = env_set.get_value(text, key)
    if not current:
        sys.exit(f"{key} is empty: nothing changed")
    new = env_set.set_value(new, key, f"{quote}{with_password(current, password)}{quote}")
new = env_set.set_value(new, "POSTGRES_PASSWORD", owner)
try:
    subprocess.run(PSQL, input=f"SET log_statement = 'none';\nALTER ROLE swingbot PASSWORD '{owner}';\n",
                   text=True, check=True, capture_output=True)
except subprocess.CalledProcessError as exc:
    sys.exit(f"ALTER ROLE failed (psql rc {exc.returncode}): nothing changed")
with open(".env.bak", "w", encoding="utf-8", newline="") as handle:
    handle.write(text)
inode = os.stat(".env").st_ino
env_set.write_in_place(".env", new)
if os.stat(".env").st_ino != inode:
    sys.exit(".env changed inode: restart the containers")
env_set._snapshot_or_warn(".env", "after")
print("owner password changed; DATABASE_URL, POSTGRES_PASSWORD and three role URLs written")
PY
docker compose run --rm --no-deps -T bot python scripts/ops/apply_db_roles.py
docker compose restart bot admin refresher
sleep 45
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/rot2.sh"
```

Rollback (the old values are in `.env.bak`):

```bash
cat > "$S/rot2_back.sh" <<'SH'
set -euo pipefail
cd /opt/swing-bot
python3 - <<'PY'
import subprocess
import sys
from urllib.parse import urlsplit

sys.path.insert(0, "scripts/ops")
import env_set  # noqa: E402

old = open(".env.bak", encoding="utf-8", newline="").read()
password = urlsplit(env_set.get_value(old, "DATABASE_URL")).password.replace("'", "''")
subprocess.run(["docker", "exec", "-i", "swing-db", "psql", "-U", "swingbot", "-d", "swingbot", "-v", "ON_ERROR_STOP=1", "-q"],
               input=f"SET log_statement = 'none';\nALTER ROLE swingbot PASSWORD '{password}';\n",
               text=True, check=True, capture_output=True)
env_set.write_in_place(".env", old)
print("owner password and .env restored from .env.bak")
PY
docker compose run --rm --no-deps -T bot python scripts/ops/apply_db_roles.py
docker compose restart bot admin refresher
SH
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/rot2_back.sh"
```

## Row 3 — `DISCORD_TOKEN`

Developer Portal → the application → Bot → **Reset Token**; the old token dies at once, so the bot is offline until the restart. Hidden prompt with `DISCORD_TOKEN`, then `docker compose restart bot`. No rollback.

## Row 4 — `CLOUDFLARE_TUNNEL_TOKEN`

Cloudflare Zero Trust → Networks → Tunnels → this tunnel → rotate (refresh) its token; copy the new one. Hidden prompt with `CLOUDFLARE_TUNNEL_TOKEN`, then `docker compose up -d --no-deps --force-recreate cloudflared` (compose reads the token when the container is created). Rollback: the old token works until it is rotated at Cloudflare.

## Row 5 — Alpaca keys

Alpaca dashboard → API keys → **Regenerate** (both change). Hidden prompt with `ALPACA_API_KEY_ID`, then again with `ALPACA_API_SECRET_KEY`, then `docker compose restart bot refresher`. Rollback: regenerate again.

## Row 8 — GHCR pull token

V272-22b logged the VM in with a new read-only token. Revoke every older token that could pull (GitHub → Settings → Developer settings → tokens: the one the VM used before V272-22b, and any other with `read:packages` the partner no longer needs). Rollback: log in again with the new token (V272-22b Step 5).

## Row 9 — eToro keys

Run the verify first. Both empty: the date column reads `n/a (not set)`. Set: the partner regenerates them at eToro and writes both with the hidden prompt; nothing reads them yet, so no restart.
````

- [ ] **Step 4: Run each row (production changes: one go-ahead per row, `mirror-prod`)**

For each row in order 1, 2, 3, 4, 5, 8, 9, then each extra rotation:

1. Ask the partner for the go-ahead for that row only; take `T=$(date -u +%Y-%m-%dT%H:%M:%SZ)`.
2. Run the row's `## Row <n>` procedure in `docs/security/rotation.md` exactly (rows 3, 4, 5, 9 and provider-issued extras: the partner types the value into the hidden prompt in their own SSH session; Claude never sees it).
3. Verify: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 - --row <n> --since $T" < scripts/ops/rotation_check.py` (rows 5, 8, 9 and the extras: without `--since`). Expected: `rotation_check row <n>: ok (...)`, then the row's manual check (sign in again; an ops-channel post; the site from outside; for an extra, the check its scan-doc line names).
4. In the table: `Rotated (UTC)` = `T` as `YYYY-MM-DD HH:MM`, `Result` = `ok`, `Rollback used` = `—` (or what was used). A `FAILED` verdict: run the row's rollback, record it, and stop the sequence until the controller has looked.
5. Wait for the verify before starting the next row. After row 2, the next day, re-run V272-20 Step 8's privilege watch once.

- [ ] **Step 5: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/scripts/test_rotation_check.py
python scripts/dev/testrun.py file tests/hooks/test_security_docs.py
```

Expected: PASS (all rows dated `ok`, row 9 dated or `n/a (not set)`, extras done; no token shape anywhere in `docs/security/`).

- [ ] **Step 6: Rollout log and commit (worktree)**

Replace "Not run yet." under `## V272-23 — ordered rotation, rows 1–5, 8, 9`:

```markdown
- **Rows:** 1 <UTC>, 2 <UTC>, 3 <UTC>, 4 <UTC>, 5 <UTC>, 8 <UTC>, 9 <UTC or n/a>; extras: <list or none>. Each verified by `rotation_check.py` (verdict lines below) before the next.
- **Verdicts:** <the seven `rotation_check row <n>: ok (...)` lines>
- **Manual checks:** sign-in again (admin, viewer); ops post; site from outside.
- **Rollback used:** none.
```

```bash
git -C "$WT" add docs/security/rotation.md docs/security/rollout-log.md tests/scripts/test_rotation_check.py
git -C "$WT" commit -m "docs(v272): rotation checklist; rows 1-5, 8 and 9 rotated on production (V272-23b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

