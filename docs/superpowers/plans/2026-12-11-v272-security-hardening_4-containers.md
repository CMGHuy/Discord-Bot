# v272 — Security hardening, part 4: non-root read-only containers

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec A2. Part 3 took the Docker socket away; this part takes root away. The
image gains a `swingbot` user (uid/gid 10001) and ends on it; `bot`, `admin`
and `refresher` run with a read-only root filesystem, a 256 MB `/tmp`, no
capabilities, `no-new-privileges`, a pid cap and a memory ceiling. Only state
stays writable: `data/ logs/ exports/ market_data/` for all three, plus
`.env`, `.env.bak` and `backups/env` for the admin alone; bot and refresher
read `.env` through a `:ro` mount.

Two things break under that and are fixed here. The admin's settings save
wrote a temp file into `/app` and renamed it over `.env` — impossible on a
read-only root and on a single-file bind mount — so V272-14 rewrites `.env`
in place. And uid 10001 must own what it writes while the deploy user still
edits `.env` and reads the env snapshots through the group, so V272-14 moves
the snapshot modes to `0770`/`0660` and V272-14b gives `deploy.sh` one
idempotent `ensure_ownership` that `hetzner-setup.sh` and `rollback_to.sh`
call too (Handoff 2026-12-11: `.env` is `0660`, not the spec's `0640`).
V272-15 builds the local smoke that proves all of it in real containers
before any deploy, and V272-15b runs it, sizes the memory ceilings against
production's measured peaks (read-only) and opens `docs/security/rollout-log.md`.

Nothing here touches production; the rollout is V272-21 (part 6).

# Phase A2 — Non-root, read-only containers

### Task V272-13: Non-root image and hardened compose services

**Model:** opus — a wrong capability, mount or memory figure stops a production container or silently re-opens a write path; every value is fixed below, but the edits span the image, five services and two pinned test files.

**Files:**
- Modify: `Dockerfile` (runtime stage: user after the apt layer ~:81-83, `USER` before `CMD` ~:116-118)
- Modify: `docker-compose.yml` (header comment ~:27-33, new top-level `x-hardened`, services `db`, `bot`, `admin`, `refresher`, `cloudflared`)
- Modify: `tests/infra/test_compose_security.py` (created by V272-9b: spec A2's guards appended)
- Modify: `tests/db/test_compose.py` (`MEMORY` pins ~:103-108)

**Interfaces:**
- Consumes: V272-9b's `tests/infra/test_compose_security.py` (`ROOT`, `COMPOSE`, `_services()`, `re`, `pytest`, `yaml` already imported) and its compose state (no socket mount, no `BOT_CONTAINER_NAME`).
- Produces: `Dockerfile` last `USER 10001:10001` (uid/gid 10001 `swingbot`, no home, `nologin`); `x-hardened` anchor = `read_only: true`, `tmpfs: ["/tmp:size=256m"]`, `cap_drop: [ALL]`, `security_opt: ["no-new-privileges:true"]`, `pids_limit: 256`, merged into `bot`/`admin`/`refresher`; `mem_limit` bot `1536m`, admin `768m`, refresher `1g` (reservations unchanged: 700m / 750m / 400m); env `MPLCONFIGDIR=/tmp/mpl`, `HOME=/tmp` on all three; host mounts exactly `test_compose_security.HOST_MOUNTS`; db `cap_drop: [ALL]` + `cap_add: [CHOWN, SETUID, SETGID, FOWNER, DAC_OVERRIDE]` + `no-new-privileges`; cloudflared `no-new-privileges`. V272-14 (in-place `.env` write), V272-14b (host ownership) and V272-15 (smoke) depend on exactly this shape.

Spec A2: "`bot`, `admin`, `refresher`: `read_only: true`, `tmpfs: [/tmp:size=256m]`, `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`, `pids_limit: 256`, `mem_limit` (bot 1.5g, admin 768m, refresher keeps 1g …). `MPLCONFIGDIR=/tmp/mpl`, `HOME=/tmp`." and the guard test: "each app service has the five settings above; none has `privileged`, `network_mode: host`, `pid: host` or an unlisted host mount; the Dockerfile's last `USER` is numeric and non-zero." The memory figures are checked against production's measured peaks in V272-15b before any rollout; this task sets the ledger values.

**Order trap:** this task alone leaves the admin's settings save broken inside a real read-only container (it still writes a temp file into `/app`). V272-14 fixes that; nothing deploys before V272-21, so the gap never reaches production. Do not run the stack under the new compose file until V272-14 has landed.

- [ ] **Step 1: Write the failing guard tests**

Append to `tests/infra/test_compose_security.py` (keep V272-9b's tests above unchanged):

```python
# --- spec A2 (V272-13): non-root, read-only containers -------------------------

APP_SERVICES = ("bot", "admin", "refresher")
HARDENING = {
    "read_only": True,
    "tmpfs": ["/tmp:size=256m"],
    "cap_drop": ["ALL"],
    "security_opt": ["no-new-privileges:true"],
    "pids_limit": 256,
}
MEMORY_LIMITS = {"bot": "1536m", "admin": "768m", "refresher": "1g"}
_STATE = ["./data:/app/data", "./logs:/app/logs", "./exports:/app/exports",
          "./market_data:/app/market_data"]
HOST_MOUNTS = {
    "bot": _STATE + ["./.env:/app/.env:ro"],
    "refresher": _STATE + ["./.env:/app/.env:ro"],
    "admin": _STATE + ["./.env:/app/.env", "./.env.bak:/app/.env.bak",
                       "./backups/env:/app/backups/env"],
    "db": ["pgdata:/var/lib/postgresql", "./backups/pitr:/var/lib/pgbackrest"],
}
DB_CAPS = {"CHOWN", "SETUID", "SETGID", "FOWNER", "DAC_OVERRIDE"}
DOCKERFILE = ROOT / "Dockerfile"


@pytest.mark.parametrize("key", sorted(HARDENING))
@pytest.mark.parametrize("service", APP_SERVICES)
def test_each_app_service_is_hardened(service, key):
    assert _services()[service].get(key) == HARDENING[key]


@pytest.mark.parametrize("service", APP_SERVICES)
def test_app_services_keep_home_and_matplotlib_in_tmp(service):
    env = _services()[service]["environment"]
    assert env["HOME"] == "/tmp" and env["MPLCONFIGDIR"] == "/tmp/mpl"


@pytest.mark.parametrize("service", APP_SERVICES)
def test_app_services_carry_their_memory_ceiling(service):
    assert str(_services()[service]["mem_limit"]) == MEMORY_LIMITS[service]


def test_no_service_is_privileged_or_shares_a_host_namespace():
    for name, service in _services().items():
        assert not service.get("privileged"), name
        for key in ("network_mode", "pid", "ipc"):
            assert service.get(key) != "host", (name, key)
        # `user: "0"` is the documented per-service rollback, never the default
        assert "user" not in service, name


def _mounts(service):
    return sorted(v if isinstance(v, str) else f"{v.get('source')}:{v.get('target')}"
                  for v in service.get("volumes") or [])


def test_every_host_mount_is_on_the_list():
    for name, service in _services().items():
        assert _mounts(service) == sorted(HOST_MOUNTS.get(name, [])), name


def test_only_the_admin_may_write_the_env_file():
    services = _services()
    assert "./.env:/app/.env" in services["admin"]["volumes"]
    for name in ("bot", "refresher"):
        assert "./.env:/app/.env:ro" in services[name]["volumes"]
        assert "./.env:/app/.env" not in services[name]["volumes"]


def test_db_keeps_exactly_its_five_capabilities():
    db = _services()["db"]
    assert db["cap_drop"] == ["ALL"]
    assert len(db["cap_add"]) == 5 and set(db["cap_add"]) == DB_CAPS
    assert db["security_opt"] == ["no-new-privileges:true"]


def test_cloudflared_gains_no_privileges():
    assert _services()["cloudflared"]["security_opt"] == ["no-new-privileges:true"]


def _runtime_stage():
    lines = [line.strip() for line in DOCKERFILE.read_text(encoding="utf-8").splitlines()]
    last_from = max(i for i, line in enumerate(lines) if line.upper().startswith("FROM "))
    return lines[last_from:]


def test_the_image_ends_on_a_numeric_non_root_user():
    stage = _runtime_stage()
    users = [(i, line.split(None, 1)[1]) for i, line in enumerate(stage)
             if line.upper().startswith("USER ")]
    assert users, "the runtime stage sets no USER"
    index, user = users[-1]
    assert re.fullmatch(r"\d+:\d+", user), user
    assert all(int(part) != 0 for part in user.split(":")), user
    assert user == "10001:10001"
    runs = [i for i, line in enumerate(stage) if line.upper().startswith("RUN ")]
    assert max(runs) < index, "the final USER must follow every RUN"


def test_the_image_creates_that_user_without_a_home_or_a_shell():
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "--uid 10001" in text and "--gid 10001" in text
    assert "--no-create-home" in text and "/usr/sbin/nologin" in text
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_compose_security.py`
Expected: FAIL — no hardening keys, no `HOME`/`MPLCONFIGDIR`, bot `1400m`/admin `1100m`, bot/refresher mount `.env` rw and `.env.bak`, db has no `cap_drop`, cloudflared no `security_opt`, Dockerfile has no `USER`. V272-9b's five tests still PASS.

- [ ] **Step 3: The image user**

In `Dockerfile`, directly after the `apt-get … curl` `RUN` (~:81-83), add:

```dockerfile
# v272 (spec A2): the runtime user. uid/gid 10001, no home directory, no login
# shell. Created here, as root, but only switched to at the very end: every
# install below still runs as root, and nothing after the USER line may.
RUN groupadd --system --gid 10001 swingbot \
    && useradd --system --uid 10001 --gid 10001 --no-create-home \
       --home-dir /nonexistent --shell /usr/sbin/nologin swingbot
```

Directly above the final `CMD ["python", "bot.py"]`, add:

```dockerfile
# v272 (spec A2): never root at runtime. Numeric, so Kubernetes-style
# runAsNonRoot checks and `docker inspect` both see it without /etc/passwd.
# The code under /app stays root-owned and read-only; the containers write
# only their bind mounts (data/ logs/ exports/ market_data/, and for the admin
# .env, .env.bak, backups/env) and /tmp. HOME and MPLCONFIGDIR point into /tmp
# (docker-compose.yml) because there is no home directory.
USER 10001:10001
```

- [ ] **Step 4: The hardened services**

In `docker-compose.yml`:

1. Replace the header paragraph that begins `# After editing .env from the admin UI` (three or four lines, whatever V272-9b left) with:

```yaml
# Settings saved from the admin UI reach the bot and the refresher within 30
# seconds (hot reload). A restart-only field needs "Restart bot" on the admin's
# Scan tab, which files a request the host's restart watcher performs (v272).
#
# v272 (spec A2): bot, admin and refresher run as uid 10001 on a read-only root
# filesystem (x-hardened below). The host owns the writable mounts as
# 10001:<deploy gid> -- deploy/deploy.sh's ensure_ownership sets that on every
# deploy. Rollback per service: `user: "0"` and drop `read_only` (spec "Blast
# radius and rollback"); modes revert with .env.bak.
```

2. Directly above `services:`, add the anchor:

```yaml
x-hardened: &hardened
  # v272 (spec A2). Merged into bot, admin and refresher; a key set on the
  # service itself after `<<: *hardened` wins, which is how a rollback drops one.
  read_only: true
  tmpfs:
    - /tmp:size=256m
  cap_drop:
    - ALL
  security_opt:
    - no-new-privileges:true
  pids_limit: 256
```

3. `db`: after `mem_reservation: 200m`, add:

```yaml
    # v272 (spec A2): the entrypoint drops to the postgres user and fixes the
    # ownership of its data dir; these five capabilities are exactly what that
    # needs, nothing else.
    cap_drop:
      - ALL
    cap_add:
      - CHOWN
      - SETUID
      - SETGID
      - FOWNER
      - DAC_OVERRIDE
    security_opt:
      - no-new-privileges:true
```

4. `bot`: add `<<: *hardened` as the first key under `bot:`; change `mem_limit: 1400m` to `mem_limit: 1536m` and append to its comment `v272: 1.5g, checked against production's peak in V272-15b.`; under `environment:` add `HOME: /tmp` and `MPLCONFIGDIR: /tmp/mpl`; replace the two `.env`/`.env.bak` volume lines and their comment block (`# Two FILE mounts, not the directory …` through `- ./.env.bak:/app/.env.bak`) with:

```yaml
      # .env read-only: the bot only reads it (startup and the 30 s hot
      # reload). Only the admin writes it, in place (admin/helpers.py
      # _write_in_place), which keeps the inode a single-file bind mount
      # needs. deploy.sh touches .env.bak before `up`, because Docker creates
      # a DIRECTORY at a bind-mount source that does not exist yet.
      - ./.env:/app/.env:ro
```

5. `admin`: add `<<: *hardened` as the first key; `mem_limit: 1100m` → `mem_limit: 768m` (comment: `v272: 768m, checked against production's peak in V272-15b (MALLOC_ARENA_MAX=2 in the image since 2026-12-15).`); add `HOME: /tmp` and `MPLCONFIGDIR: /tmp/mpl` under `environment:`; its volume list stays `data logs exports market_data .env .env.bak backups/env` with `.env` and `.env.bak` read-write. Update its volumes comment to: `# The same four state mounts as the bot, plus the three only the admin writes: .env and .env.bak (in place) and backups/env (a version per save, v116).`

6. `refresher`: add `<<: *hardened` as the first key; keep `mem_limit: 1g`; add `HOME: /tmp` and `MPLCONFIGDIR: /tmp/mpl`; replace `- ./.env:/app/.env` and `- ./.env.bak:/app/.env.bak` with `- ./.env:/app/.env:ro` (its volumes must stay equal to the bot's: `tests/db/test_compose.py::test_refresher_mounts_exactly_the_bot_state`).

7. `cloudflared`: after `command: tunnel run`, add:

```yaml
    # v272 (spec A2): the image already runs as nonroot; this stops any
    # setuid binary from raising it.
    security_opt:
      - no-new-privileges:true
```

- [ ] **Step 5: Re-pin the v264 memory table**

In `tests/db/test_compose.py`, change `MEMORY` to:

```python
MEMORY = {
    "bot": ("1536m", "700m"),     # v272 spec A2: 1.5g, sized in V272-15b
    "admin": ("768m", "750m"),    # v272 spec A2: 768m, sized in V272-15b
    "db": ("768m", "200m"),
    "refresher": ("1g", "400m"),
}
```

and add one line to the comment above it: `# v272: bot and admin ceilings per spec A2; reservations unchanged.`

- [ ] **Step 6: Run the tests and render the file**

Run: `python scripts/dev/testrun.py file tests/infra/test_compose_security.py`
Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_drill_override.py`
Expected: PASS.

Then, where Docker is available, render the merged file (catches a bad `tmpfs` option or anchor merge; prints nothing on success):

```bash
SWING_BOT_IMAGE=swing-bot:latest POSTGRES_PASSWORD=x docker compose -f docker-compose.yml config --quiet
```

Expected: exit 0. (No Docker on the machine: say so in the report; V272-15b's smoke renders and runs it.)

- [ ] **Step 7: Commit**

```bash
git add Dockerfile docker-compose.yml tests/infra/test_compose_security.py tests/db/test_compose.py
git commit -m "feat(v272): non-root image, read-only hardened compose services (V272-13)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-14: In-place `.env` writer and group-readable env versions

**Model:** sonnet — two small stdlib rewrites with the exact code below; the subtlety (inode, umask, a non-owner `chmod`) is spelled out and pinned by tests.

**Files:**
- Modify: `swingbot/admin/helpers.py` (`_write_env_text` ~:100-123; drop `import tempfile` ~:14)
- Modify: `swingbot/core/infra/env_snapshot.py` (`_copy_private` ~:57-61, `take_snapshot` ~:64-77)
- Create: `tests/admin_security/test_env_write_in_place.py`
- Modify: `tests/infra/test_env_snapshot.py` (the POSIX-mode test ~:109-117 rewritten, two tests added)

**Interfaces:**
- Consumes: V272-13's compose shape (`.env`, `.env.bak` single-file mounts, read-write for the admin only; read-only root filesystem).
- Produces: `helpers._write_in_place(path: str, text: str) -> None` (opens `r+` when the file exists, else `w`; `seek(0)`, write, `truncate()`, `fsync`; `newline=""`; no temp file, no rename); `_write_env_text` writes `.env.bak` and `.env` through it; `env_snapshot.DIR_MODE = 0o770`, `env_snapshot.FILE_MODE = 0o660` (owner uid 10001 in production, the deploy user reads and writes through the group, never a world bit). V272-14b's `ensure_ownership` uses the same two modes.

Spec A2 trap (brief): "`helpers._write_env_text` calls `tempfile.mkstemp(dir="/app")` and `os.replace` onto `.env`, which is a single-file bind mount … Prove the real admin settings save inside a `read_only: true` container before rollout." On a read-only root, `/app` takes no temp file; `os.replace` onto a bind-mounted file fails `EBUSY` anyway. `scripts/ops/env_set.py::write_in_place` already writes in place on the host; the admin now does the same. The proof inside a real container is V272-15b's smoke.

`env_snapshot` today forces `backups/env` to `0700` and each version to `0600` on every save. With the directory owned by uid 10001 (V272-14b) that would lock the deploy user out of the versions `rollback_to.sh` restores and of `env_set.py`'s own snapshots; and a `chmod` by the deploy user on a 10001-owned directory raises `EPERM`, which would fail every host-side snapshot. Handoff 2026-12-11: `backups/env` becomes `10001:<deploy gid>` `0770`.

Not atomic, on purpose: a reader can catch the file between write and truncate. The bot's hot reload keys on `os.stat` and the truncate changes size and mtime again, so the next poll re-reads a whole file; `.env.bak` and the snapshot taken just before hold the previous text.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_env_write_in_place.py`:

```python
"""V272-14 (spec A2): the admin rewrites .env and .env.bak in place.

Both are single-file bind mounts on a read-only root filesystem: no temp file
can be created beside them and a rename onto a mount point fails."""
import os
import sys
import tempfile

import pytest

from swingbot.admin import helpers


@pytest.fixture
def env(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("A=1\nB=a-longer-old-value\n", encoding="utf-8")
    monkeypatch.setattr(helpers, "ENV_PATH", str(path))
    return path


def test_the_save_keeps_the_env_inode(env):
    inode = os.stat(env).st_ino
    helpers._write_env_text("A=2\n")
    assert os.stat(env).st_ino == inode
    assert env.read_text(encoding="utf-8") == "A=2\n"


def test_the_backup_keeps_its_inode_and_holds_the_previous_text(env):
    bak = env.with_name(".env.bak")
    bak.write_text("", encoding="utf-8")
    inode = os.stat(bak).st_ino
    helpers._write_env_text("A=2\n")
    assert os.stat(bak).st_ino == inode
    assert bak.read_text(encoding="utf-8") == "A=1\nB=a-longer-old-value\n"


def test_no_temp_file_is_ever_created(env, monkeypatch):
    def refuse(*_a, **_k):
        raise AssertionError("a temp file beside .env cannot exist on a read-only root")

    monkeypatch.setattr(tempfile, "mkstemp", refuse)
    monkeypatch.setattr(os, "replace", refuse)
    helpers._write_env_text("A=2\n")
    assert [p.name for p in env.parent.iterdir() if p.name.endswith(".tmp")] == []


def test_a_shorter_text_leaves_no_old_tail(env):
    helpers._write_env_text("A=9\n")
    assert env.read_bytes() == b"A=9\n"


def test_the_bytes_are_written_as_given(env):
    helpers._write_env_text("A=1\r\nSYMBOL=€\r\n")
    assert env.read_bytes() == "A=1\r\nSYMBOL=€\r\n".encode("utf-8")


def test_a_missing_env_is_created_without_a_backup(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    monkeypatch.setattr(helpers, "ENV_PATH", str(path))
    helpers._write_env_text("A=1\n")
    assert path.read_text(encoding="utf-8") == "A=1\n"
    assert not path.with_name(".env.bak").exists()


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0,
                    reason="POSIX directory modes; root ignores them")
def test_the_save_works_when_the_directory_itself_is_not_writable(env):
    # The container's view: /app is read-only, only the mounted files are not.
    (env.parent / "backups" / "env").mkdir(parents=True)
    env.with_name(".env.bak").write_text("", encoding="utf-8")
    os.chmod(env.parent, 0o555)
    try:
        helpers._write_env_text("A=3\n")
    finally:
        os.chmod(env.parent, 0o755)
    assert env.read_text(encoding="utf-8") == "A=3\n"
```

(`os.geteuid` does not exist on Windows; the `sys.platform == "win32"` test short-circuits before it is called.)

In `tests/infra/test_env_snapshot.py`, replace `test_snapshot_file_is_0600_and_directory_0700_even_if_precreated` with:

```python
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")
def test_snapshot_file_is_0660_and_directory_0770_even_if_precreated(tmp_path):
    """v272: uid 10001 owns backups/env, the deploy user reads it through the
    group (rollback_to.sh, env_set.py). Never a world bit."""
    directory = tmp_path / "backups" / "env"
    directory.mkdir(parents=True, mode=0o755)
    os.chmod(directory, 0o755)
    out = es.take_snapshot(str(_env(tmp_path)), now=T0)
    assert os.stat(out).st_mode & 0o777 == es.FILE_MODE == 0o660
    assert os.stat(directory).st_mode & 0o777 == es.DIR_MODE == 0o770


def test_a_directory_owned_by_another_user_still_takes_the_snapshot(tmp_path, monkeypatch):
    """The deploy user cannot chmod a 10001-owned directory: EPERM must not
    cost the version."""
    def refuse(*_a, **_k):
        raise PermissionError("not the owner")

    monkeypatch.setattr(es.os, "chmod", refuse)
    out = es.take_snapshot(str(_env(tmp_path)), now=T0)
    assert out and os.path.exists(out)


def test_an_unreadable_newest_version_never_blocks_a_new_one(tmp_path, monkeypatch):
    env = _env(tmp_path)
    first = es.take_snapshot(str(env), now=T0)
    real = es._digest

    def digest(path):
        if path == first:
            raise PermissionError("written by another user")
        return real(path)

    monkeypatch.setattr(es, "_digest", digest)
    second = es.take_snapshot(str(env), now=T0 + dt.timedelta(seconds=1))
    assert second and second != first
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_env_write_in_place.py`
Expected: FAIL — `test_no_temp_file_is_ever_created` (mkstemp called), `test_the_save_keeps_the_env_inode` (`os.replace` gives a new inode on POSIX; on Windows the replace also changes the file index), `test_the_bytes_are_written_as_given` (text-mode newline translation on Windows).
Run: `python scripts/dev/testrun.py file tests/infra/test_env_snapshot.py`
Expected: FAIL — no `FILE_MODE`/`DIR_MODE`, `chmod` refusal propagates, the unreadable newest raises.

- [ ] **Step 3: The in-place writer**

In `swingbot/admin/helpers.py`, delete `import tempfile` (its only user is the code replaced here; confirm with `git grep -n "tempfile" swingbot/admin/helpers.py` → nothing after the edit) and replace `_write_env_text` with:

```python
def _write_in_place(path: str, text: str) -> None:
    """Rewrite ``path`` keeping its inode (v272 spec A2).

    .env and .env.bak are single-file bind mounts on a read-only root
    filesystem: a temp file beside them cannot be created and a rename onto a
    mount point fails (EBUSY). So the bytes go into the existing file, as
    scripts/ops/env_set.py does on the host. Creates the file when it does not
    exist yet (a dev checkout, tests). ``newline=""`` writes the text exactly
    as given; utf-8 always (a host locale must not mangle a non-ASCII value).
    """
    mode = "r+" if os.path.exists(path) else "w"
    with open(path, mode, encoding="utf-8", newline="") as handle:
        handle.seek(0)
        handle.write(text)
        handle.truncate()
        handle.flush()
        os.fsync(handle.fileno())


def _write_env_text(text: str) -> None:
    # The previous text goes to .env.bak and a version to backups/env first,
    # so a crash between write and truncate is recoverable; the bot's hot
    # reload re-reads once the truncate changes size and mtime.
    env_snapshot.snapshot_quietly(ENV_PATH)
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH, "r", encoding="utf-8", newline="") as f:
            backup = f.read()
        _write_in_place(ENV_PATH + ".bak", backup)
    _write_in_place(ENV_PATH, text)
    # v116: a version per save, so rollback_to.sh can restore the .env that
    # was live at any second. Never fails the save.
    env_snapshot.snapshot_quietly(ENV_PATH)
    from swingbot.core.db import notify
    notify.publish("settings")
```

- [ ] **Step 4: Group-readable versions**

In `swingbot/core/infra/env_snapshot.py`, below `SUFFIX = ".env"`, add:

```python
#: v272 (spec A2): uid 10001 (the admin container) owns backups/env; the
#: deploy user writes versions (env_set.py) and reads them (rollback_to.sh)
#: through the group. Never a world bit.
DIR_MODE = 0o770
FILE_MODE = 0o660
```

Replace `_copy_private` and `take_snapshot` with:

```python
def _copy_private(source: str, target: str) -> None:
    """Copy created FILE_MODE from the first byte: the file holds credentials.
    fchmod after the open, because the umask (022) would strip the group bit."""
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, FILE_MODE)
    if hasattr(os, "fchmod"):
        os.fchmod(fd, FILE_MODE)
    with os.fdopen(fd, "wb") as out, open(source, "rb") as src:
        shutil.copyfileobj(src, out)


def _settle_dir_mode(directory: str) -> None:
    """DIR_MODE, when this process owns the directory. The deploy user cannot
    chmod a 10001-owned one; deploy.sh's ensure_ownership keeps that right."""
    try:
        os.chmod(directory, DIR_MODE)
    except PermissionError:
        pass


def _same_as_newest(directory: str, names: list[str], env_path: str) -> bool:
    """A newest version this user cannot read (written by the other side of
    the group) counts as different: one extra copy beats a missing one."""
    if not names:
        return False
    try:
        return _digest(os.path.join(directory, names[-1])) == _digest(env_path)
    except PermissionError:
        return False


def take_snapshot(env_path: str, *, now: dt.datetime | None = None) -> str | None:
    """Copy ``env_path`` if it differs from the newest copy; return the new path."""
    if not os.path.isfile(env_path):
        return None
    directory = snapshot_dir(env_path)
    os.makedirs(directory, mode=DIR_MODE, exist_ok=True)
    _settle_dir_mode(directory)  # a Docker-created or older directory may be looser
    if _same_as_newest(directory, snapshot_names(directory), env_path):
        return None
    stamp = (now or dt.datetime.now(dt.timezone.utc)).strftime(STAMP_FORMAT)
    target = os.path.join(directory, stamp + SUFFIX)
    _copy_private(env_path, target)
    return target
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_env_write_in_place.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_env_snapshot.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_settings_env_snapshot.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_env_set.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`
Expected: PASS. Then `python scripts/dev/complexity_gate.py` — every function above is under 5.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/helpers.py swingbot/core/infra/env_snapshot.py tests/admin_security/test_env_write_in_place.py tests/infra/test_env_snapshot.py
git commit -m "feat(v272): admin rewrites .env in place; env versions group-readable (V272-14)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-14b: Host ownership in `deploy.sh`, `hetzner-setup.sh` and `rollback_to.sh`

**Model:** sonnet — one shell function and three call sites, code given in full; the judgement (what is fatal, what only warns, why the recursive pass skips deploy-owned files) is written into the task.

**Files:**
- Modify: `deploy/deploy.sh` (function + `--ensure-ownership` branch after `cd` ~:24; `chmod 700 backups/env` ~:113 removed; call after `mkdir -p data logs exports market_data` ~:139)
- Modify: `deploy/hetzner-setup.sh` (`chown -R` ~:80 moved into the clone branch; ownership call after the `.env` copy ~:89-93)
- Modify: `scripts/ops/rollback_to.sh` (image-user warning after `docker pull` ~:70-71; ownership call after step 8 ~:81-84)
- Modify: `tests/scripts/test_deploy_records.py` (`test_it_prepares_backup_dirs_before_any_snapshot_or_compose_up` ~:58-69)
- Create: `tests/hooks/test_deploy_ownership.py`

**Interfaces:**
- Consumes: V272-13 (containers run as `10001:10001`; admin mounts `.env`, `.env.bak`, `backups/env` rw; all three mount `data logs exports market_data`); V272-14 (`env_snapshot.DIR_MODE = 0o770`, `FILE_MODE = 0o660`).
- Produces: `deploy.sh::ensure_ownership` (shell function; mount sources `data logs exports market_data backups/env` → `10001:<gid of the checkout>` mode `0770`, `.env` `.env.bak` → same owner mode `0660`; then anything under the directories owned by neither uid 10001 nor the checkout's owner → `10001:<gid>`; idempotent, no root needed when nothing is wrong or the change is the caller's own; root directly, else `sudo -n`); `deploy/deploy.sh --ensure-ownership` (runs only that, exits; non-zero with the root command to run when the mount sources cannot be fixed). V272-20/21 (part 6) run it once as root on the VM.

Spec A2: "Writable mounts only `data/ logs/ exports/ market_data/` (owner `10001:<deploy gid>`, dirs `0770`, files `0660`) and, for admin only, `.env`/`.env.bak`/`backups/env` … `deploy.sh` and `hetzner-setup.sh` set owner and mode idempotently." Handoff 2026-12-11: `.env` mode `0660`, `backups/env` `0770`.

**Why the recursive pass is narrow.** The modes are enforced on the mount sources themselves, which is what lets uid 10001 create, and the deploy user edit, files there. Inside the trees, host processes keep writing their own files as `deploy` (the restart watcher's log, cron logs, `env_set.py`'s versions); re-owning those to 10001 would lock their writers out, and re-moding container-written `0644` files would need `sudo` on every deploy. So the second pass only takes back what neither side owns: root-owned leftovers from `restic restore`, `rollback_to.sh` and Docker-created paths. A failure there only warns; a failure on the mount sources is fatal, because uid 10001 then cannot write at all.

**`hetzner-setup.sh` re-runs.** Its `chown -R deploy:deploy /opt/swing-bot` would hand every container-written file to `deploy` on each re-run. It moves inside the fresh-clone branch, where the tree is root-owned and holds no state yet.

- [ ] **Step 1: Write the failing tests**

Create `tests/hooks/test_deploy_ownership.py`:

```python
"""V272-14b (spec A2): the host gives the state mounts to uid 10001 and the
deploy group, idempotently, from deploy.sh, hetzner-setup.sh and rollback_to.sh."""
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy" / "deploy.sh"
SETUP = ROOT / "deploy" / "hetzner-setup.sh"
ROLLBACK = ROOT / "scripts" / "ops" / "rollback_to.sh"
POSIX = sys.platform != "win32" and shutil.which("bash") and hasattr(os, "geteuid")


def _src(path):
    return path.read_text(encoding="utf-8")


def _function(src):
    start = src.index("ensure_ownership() {")
    return src[start:src.index("\n}\n", start)]


def test_deploy_defines_the_function_before_anything_reads_env():
    src = _src(DEPLOY)
    assert src.index("ensure_ownership() {") < src.index('if [ "${1:-}" = "--ensure-ownership" ]')
    assert src.index('if [ "${1:-}" = "--ensure-ownership" ]') < src.index("if [ ! -f .env ]")


def test_the_function_fixes_owner_and_mode_through_sudo_and_hides_no_reason():
    body = _function(_src(DEPLOY))
    assert 'APP_UID="${APP_UID:-10001}"' in _src(DEPLOY)
    assert "0770" in body and "0660" in body
    assert "2>/dev/null" not in body
    assert "sudo -n" in _src(DEPLOY)


def test_deploy_applies_it_after_the_mount_sources_exist_and_before_up():
    src = _src(DEPLOY)
    assert "chmod 700 backups/env" not in src
    mkdirs = src.index("mkdir -p data logs exports market_data")
    call = src.index("_ownership_or_die", mkdirs)
    assert mkdirs < call < src.index("docker compose up -d --no-build --wait")
    assert call < src.index("env_set.py SWING_BOT_IMAGE")


def test_setup_chowns_the_tree_only_on_a_fresh_clone_then_applies_ownership():
    src = _src(SETUP)
    clone = src.index('git clone "$REPO_URL" "$APP_DIR"')
    chown = src.index('chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"')
    assert clone < chown < src.index("already exists and looks like a git checkout")
    copy = src.index('cp "$APP_DIR/.env.example" "$APP_DIR/.env"')
    assert copy < src.index('bash "$APP_DIR/deploy/deploy.sh" --ensure-ownership')


def test_rollback_re_owns_the_restored_state_before_the_start():
    src = _src(ROLLBACK)
    pulled = src.index('docker pull "$db_image"')
    warn = src.index("{{.Config.User}}")
    paused = src.index("scan_paused.flag")
    call = src.index("bash deploy/deploy.sh --ensure-ownership")
    start = src.index("docker compose up -d --no-build --wait $SERVICES")
    assert pulled < warn < paused < call < start


def _checkout(tmp_path):
    (tmp_path / "deploy").mkdir()
    shutil.copy(DEPLOY, tmp_path / "deploy" / "deploy.sh")
    (tmp_path / ".env").write_text("A=1\n", encoding="utf-8")
    os.chmod(tmp_path / ".env", 0o644)
    bindir = tmp_path / "fakebin"
    bindir.mkdir()
    sudo = bindir / "sudo"
    sudo.write_text(f'#!/bin/sh\ntouch "{tmp_path}/sudo-called"\nexit 1\n', encoding="utf-8")
    os.chmod(sudo, 0o755)
    return bindir


def _run(tmp_path, bindir, uid):
    env = dict(os.environ, APP_UID=str(uid), OWNER_GID=str(os.getgid()),
               PATH=f"{bindir}{os.pathsep}{os.environ['PATH']}")
    return subprocess.run(["bash", "deploy/deploy.sh", "--ensure-ownership"], cwd=tmp_path,
                          env=env, capture_output=True, text=True, timeout=60)


def _mode(path):
    return os.stat(path).st_mode & 0o777


@pytest.mark.skipif(not POSIX or os.geteuid() == 0, reason="POSIX owner and mode; non-root")
def test_it_sets_the_modes_and_a_second_run_needs_no_sudo(tmp_path):
    bindir = _checkout(tmp_path)
    first = _run(tmp_path, bindir, os.getuid())
    assert first.returncode == 0, first.stderr
    for name in ("data", "logs", "exports", "market_data", "backups/env"):
        assert _mode(tmp_path / name) == 0o770, name
    for name in (".env", ".env.bak"):
        assert _mode(tmp_path / name) == 0o660, name
    assert not (tmp_path / "sudo-called").exists()
    second = _run(tmp_path, bindir, os.getuid())
    assert second.returncode == 0, second.stderr
    assert not (tmp_path / "sudo-called").exists()


@pytest.mark.skipif(not POSIX or os.geteuid() == 0, reason="POSIX owner and mode; non-root")
def test_an_unfixable_mount_source_fails_loudly_with_the_root_command(tmp_path):
    bindir = _checkout(tmp_path)
    result = _run(tmp_path, bindir, 4242)  # a uid this user cannot chown to
    assert result.returncode != 0
    assert (tmp_path / "sudo-called").exists()
    assert "--ensure-ownership" in result.stderr
```

In `tests/scripts/test_deploy_records.py`, in `test_it_prepares_backup_dirs_before_any_snapshot_or_compose_up`, replace `assert "chmod 700 backups/env" in block` with:

```python
    # v272: backups/env is 10001:<deploy gid> 0770, set by ensure_ownership
    assert "chmod 700 backups/env" not in block
    assert "_ownership_or_die" in src[mk:up]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_deploy_ownership.py`
Expected: FAIL — no `ensure_ownership`, no branch, no calls (the two behaviour tests SKIP on Windows; CI runs them on Linux).
Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_records.py`
Expected: FAIL — `chmod 700 backups/env` still in the block.

- [ ] **Step 3: The function in `deploy.sh`**

Directly after `cd "$(dirname "$0")/.."` (~:24), insert:

```bash
# v272 (spec A2): bot, admin and refresher run as uid 10001 and write only
# their bind mounts; the deploy user edits .env in place (env_set.py) and
# reads the env versions through the group. So each mount source is
# 10001:<deploy gid> -- the checkout's group -- directories 0770, .env and
# .env.bak 0660 (0660, not 0640: the deploy user is group, not owner).
# Idempotent: when nothing is wrong it runs no chown and needs no sudo.
# Otherwise root fixes it directly (hetzner-setup.sh, rollback_to.sh) and
# anyone else through `sudo -n` (CI). Inside the trees only files owned by
# neither side are taken back (restic restores, root-run scripts): the deploy
# user's own logs and versions stay its own. APP_UID and OWNER_GID exist for
# tests/hooks/test_deploy_ownership.py; production never sets them.
APP_UID="${APP_UID:-10001}"
OWNED_DIRS="data logs exports market_data backups/env"
OWNED_FILES=".env .env.bak"

# Directly first (a no-op chown to oneself, or root); then root's own error, or
# `sudo -n` for anyone else -- whose failure message is the one that matters.
_as_root() {
  if "$@" 2>/dev/null; then return 0; fi
  if [ "$(id -u)" = 0 ]; then "$@"; else sudo -n "$@"; fi
}

_sources_wrong() {
  find $OWNED_DIRS $OWNED_FILES -maxdepth 0 \( ! -user "$APP_UID" -o ! -group "$1" \
    -o -type d ! -perm 0770 -o -type f ! -perm 0660 \) -print -quit
}

_foreign_owned() {
  find $OWNED_DIRS -mindepth 1 ! -user "$APP_UID" ! -user "$1" -print -quit
}

ensure_ownership() {
  local gid owner_uid
  gid="${OWNER_GID:-$(stat -c %g .)}"
  owner_uid="$(stat -c %u .)"
  mkdir -p $OWNED_DIRS
  [ -f .env.bak ] || touch .env.bak
  if [ -n "$(_sources_wrong "$gid")" ]; then
    _as_root chown "$APP_UID:$gid" $OWNED_DIRS $OWNED_FILES || return 1
    _as_root chmod 0770 $OWNED_DIRS || return 1
    _as_root chmod 0660 $OWNED_FILES || return 1
  fi
  if [ -n "$(_foreign_owned "$owner_uid")" ]; then
    _as_root find $OWNED_DIRS -mindepth 1 ! -user "$APP_UID" ! -user "$owner_uid" \
      -exec chown "$APP_UID:$gid" {} + \
      || echo "WARNING: some files under the state mounts belong to neither uid $APP_UID nor the deploy user; run deploy/deploy.sh --ensure-ownership as root" >&2
  fi
}

_ownership_or_die() {
  if ! ensure_ownership; then
    echo "Could not give the state mounts to uid $APP_UID (not root, no passwordless sudo)." >&2
    echo "The containers run as $APP_UID and could not write them. Run once as root:" >&2
    echo "  bash $(pwd)/deploy/deploy.sh --ensure-ownership" >&2
    exit 1
  fi
}

if [ "${1:-}" = "--ensure-ownership" ]; then
  _ownership_or_die
  echo "ownership ok"
  exit 0
fi
```

Then:
- Delete the line `chmod 700 backups/env` (~:113) and, in the comment above `mkdir -p backups/env backups/pitr`, change "env snapshots (deploy user)" to "env snapshots (uid 10001 and the deploy group, v272: see ensure_ownership)".
- Directly after `mkdir -p data logs exports market_data` (~:139), add:

```bash

# v272 (spec A2): every mount source exists now; give them to uid 10001.
_ownership_or_die
```

- In the comment above that `mkdir`, replace "Creating them here keeps ownership with the deploy user." with "Creating them here, then ensure_ownership, keeps them 10001:<deploy gid>."

- [ ] **Step 4: `hetzner-setup.sh`**

Replace the clone block and the `chown -R` line after it (~:75-80) with:

```bash
if [ ! -d "$APP_DIR/.git" ]; then
  git clone "$REPO_URL" "$APP_DIR"
  # Fresh clone only: on a re-run the state directories belong to uid 10001
  # (v272), and a recursive chown would hand them back to the deploy user.
  chown -R "$DEPLOY_USER:$DEPLOY_USER" "$APP_DIR"
else
  echo "    $APP_DIR already exists and looks like a git checkout -- leaving it as-is."
fi
```

After the `.env` block (`if [ ! -f "$APP_DIR/.env" ] … fi`, ~:89-93), add:

```bash

echo "==> Giving the container state mounts to uid 10001 (v272)"
bash "$APP_DIR/deploy/deploy.sh" --ensure-ownership
```

- [ ] **Step 5: `rollback_to.sh`**

After `docker pull "$db_image"` (~:71), add:

```bash
# v272: an image from before the non-root release runs as root, and root
# without capabilities cannot open the 10001-owned 0660 .env. Say what to do;
# never refuse a rollback.
if [ "$(docker image inspect -f '{{.Config.User}}' "$bot_image")" != "10001:10001" ]; then
  echo "WARNING: $bot_image predates the non-root image (v272). Before step 9, add per service"
  echo "  user: \"0\" and drop read_only in docker-compose.yml (spec 'Blast radius and rollback'),"
  echo "  and the Docker socket line if the image predates the restart watcher."
fi
```

After the step-8 `INSERT INTO runtime_flags …` command (~:84), before `# 9. Start and verify.`, add:

```bash

# v272: restic and this script ran as root; give the state back to uid 10001.
bash deploy/deploy.sh --ensure-ownership
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_deploy_ownership.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_deploy_records.py`
Run: `python scripts/dev/testrun.py file tests/rollback/test_rollback_to_shape.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_host_files.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_pitr_crons.py`
Run: `python scripts/dev/testrun.py file tests/db/test_compose.py`
Expected: PASS. Then `bash -n deploy/deploy.sh && bash -n deploy/hetzner-setup.sh && bash -n scripts/ops/rollback_to.sh` — exit 0, and `git diff --stat` shows no CRLF churn (`git diff --check`).

- [ ] **Step 7: Commit**

```bash
git add deploy/deploy.sh deploy/hetzner-setup.sh scripts/ops/rollback_to.sh tests/hooks/test_deploy_ownership.py tests/scripts/test_deploy_records.py
git commit -m "feat(v272): deploy.sh ensure_ownership for the uid-10001 mounts (V272-14b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-15: The read-only smoke's check catalogue

**Model:** sonnet — a pure stdlib module of dataclasses and command builders; the check list is fixed below.

**Files:**
- Create: `scripts/dev/readonly_smoke.py` (catalogue half; V272-15b appends the driver)
- Create: `tests/scripts/test_readonly_smoke.py`

**Interfaces:**
- Consumes: V272-13 (`USER 10001:10001`, `/tmp:size=256m`, bot/refresher `.env:ro`), V272-14 (`helpers._write_env_text` writes in place; `helpers.ENV_PATH`), `scripts/dev/profile_scan_phases.py` (`--tickers`, `--out`; in the image, `.dockerignore` does not exclude `scripts/`).
- Produces: `readonly_smoke.Check(name: str, service: str, argv: tuple[str, ...], expect_ok: bool = True, expect_out: tuple[str, ...] = ())` (frozen dataclass); `checks() -> list[Check]`; `MIGRATE: Check`; `PROJECT = "v272-ro-smoke"`, `IMAGE = "swing-bot:v272-smoke"`, `PORT = 18234`, `OVERRIDE = "smoke.override.yml"`, `STATE_DIRS`, `APP_SERVICES`, `RUNNING = ("admin", "refresher")`; `compose_base(work: Path) -> list[str]`; `command_for(check: Check, base: Sequence[str]) -> list[str]`; `passed(check: Check, returncode: int, stdout: str) -> bool`. V272-15b adds `main(argv) -> int` on top.

Spec A2 error handling: "A write to an unlisted path under `read_only`: fails loudly; A2's smoke run (three containers up, a scan tick, an admin save) catches it before deploy." Admin and refresher run for real (`up --wait`), so their probes are `docker compose exec`. The bot is probed with `docker compose run`: a bot that is up connects to Discord, and the only token on this machine is production's, so the smoke gives it none and drives the bot's write paths (migrations, a chart, one scan-phase tick) directly. Its Discord loop under the read-only root is proven in V272-21's production rollout.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_readonly_smoke.py`:

```python
"""V272-15 (spec A2): the local read-only smoke, without Docker."""
import importlib.util
import pathlib
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("readonly_smoke", ROOT / "scripts" / "dev" / "readonly_smoke.py")
rs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rs)


def _named(fragment):
    return [c for c in rs.checks() if fragment in c.name]


@pytest.mark.parametrize("service", rs.APP_SERVICES)
def test_every_app_service_gets_uid_rootfs_tmp_and_state_checks(service):
    names = [c.name for c in rs.checks() if c.service == service]
    assert f"{service}: runs as uid 10001" in names
    assert f"{service}: root filesystem refuses a write" in names
    assert f"{service}: /tmp is writable and at most 256 MB" in names
    for directory in rs.STATE_DIRS:
        assert f"{service}: {directory}/ is writable" in names


def test_only_the_root_filesystem_and_the_bot_side_env_must_refuse():
    refused = {c.name for c in rs.checks() if not c.expect_ok}
    assert {"bot: .env is read-only", "refresher: .env is read-only"} <= refused
    assert all("root filesystem refuses" in n or ".env is read-only" in n for n in refused)


def test_the_admin_save_the_chart_and_the_scan_tick_are_checked():
    (save,) = _named("settings save")
    assert save.service == "admin" and save.expect_out == ("saved",)
    assert "_write_env_text" in save.argv[-1] and "st_ino" in save.argv[-1]
    assert _named("backups/env")[0].service == "admin"
    assert _named("chart renders")[0].service == "bot"
    (tick,) = _named("scan-phase tick")
    assert "scripts/dev/profile_scan_phases.py" in tick.argv


def test_the_migration_runs_first_and_is_not_a_check():
    assert rs.MIGRATE.argv == ("alembic", "upgrade", "head") and rs.MIGRATE.service == "bot"
    assert rs.MIGRATE not in rs.checks()


@pytest.mark.parametrize("expect_ok,expect_out,rc,stdout,ok", [
    (True, (), 0, "", True),
    (True, (), 1, "", False),
    (False, (), 1, "", True),
    (False, (), 0, "", False),
    (True, ("10001",), 0, "10001\n", True),
    (True, ("10001",), 0, "0\n", False),
    (True, ("200", "302", "401"), 0, "warning\n401", True),
    (True, ("ok",), 0, "", False),
])
def test_passed(expect_ok, expect_out, rc, stdout, ok):
    check = rs.Check("x", "bot", ("true",), expect_ok=expect_ok, expect_out=expect_out)
    assert rs.passed(check, rc, stdout) is ok


def test_running_services_are_execed_and_the_bot_is_run(tmp_path):
    base = rs.compose_base(tmp_path)
    assert base[:4] == ["docker", "compose", "-p", "v272-ro-smoke"]
    assert base[-1] == str(tmp_path / rs.OVERRIDE)
    admin = rs.Check("a", "admin", ("id", "-u"))
    bot = rs.Check("b", "bot", ("id", "-u"))
    assert rs.command_for(admin, base) == [*base, "exec", "-T", "admin", "id", "-u"]
    assert rs.command_for(bot, base) == [*base, "run", "--rm", "--no-deps", "-T", "bot", "id", "-u"]
```

(`subprocess` is imported now because V272-15b's driver tests, appended to this file, use it.)

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Expected: FAIL — `scripts/dev/readonly_smoke.py` does not exist.

- [ ] **Step 3: The catalogue**

Create `scripts/dev/readonly_smoke.py`:

```python
"""V272-15 (spec A2): prove the hardened containers in real Docker before a deploy.

Builds the image (or takes --image with --no-build), starts a throwaway compose
project from this checkout's docker-compose.yml -- its own project name,
container names, admin port, state directory and fresh postgres, and a
generated .env with random secrets and no Discord token -- then runs the
checks below inside the read-only containers. One line per check; exit 1 if
any failed. Never reads this checkout's .env; never touches the shared swing-db.

    python scripts/dev/readonly_smoke.py [--image swing-bot:v272-smoke] [--no-build]
                                         [--workdir DIR] [--keep | --keep-dir] [--dry-run]

Admin and refresher run for real (up --wait). The bot is probed with
`compose run`: an up bot connects to Discord, and this machine has only
production's token. Needs Docker and network (the scan tick fetches AAPL).
"""
from __future__ import annotations

import dataclasses
import pathlib
from typing import Sequence

ROOT = pathlib.Path(__file__).resolve().parents[2]
PROJECT = "v272-ro-smoke"
IMAGE = "swing-bot:v272-smoke"
PORT = 18234
UID = "10001"
OVERRIDE = "smoke.override.yml"
STATE_DIRS = ("data", "logs", "exports", "market_data")
APP_SERVICES = ("bot", "admin", "refresher")
RUNNING = ("admin", "refresher")

ADMIN_SAVE_PY = (
    "import os\n"
    "from swingbot.admin import helpers\n"
    "path = helpers.ENV_PATH\n"
    "before = open(path, encoding='utf-8').read()\n"
    "inode = os.stat(path).st_ino\n"
    "helpers._write_env_text(before + 'SMOKE_SAVED=1\\n')\n"
    "assert os.stat(path).st_ino == inode, 'inode changed'\n"
    "assert open(path + '.bak', encoding='utf-8').read() == before, 'no backup'\n"
    "print('saved')\n"
)
CHART_PY = (
    "import matplotlib\n"
    "matplotlib.use('Agg')\n"
    "import matplotlib.pyplot as plt\n"
    "plt.plot([1, 2])\n"
    "plt.savefig('/app/exports/ro_probe.png')\n"
    "print('ok')\n"
)
TMP_PROBE = ("touch /tmp/probe && df -k /tmp | "
             "awk 'NR==2 {print ($2 <= 262144) ? \"ok\" : \"too-big\"}'")


@dataclasses.dataclass(frozen=True)
class Check:
    name: str
    service: str
    argv: tuple[str, ...]
    expect_ok: bool = True
    expect_out: tuple[str, ...] = ()


def _sh(script: str) -> tuple[str, ...]:
    return ("sh", "-c", script)


MIGRATE = Check("bot: migrations run on the read-only root", "bot", ("alembic", "upgrade", "head"))


def _service_checks(service: str) -> list[Check]:
    found = [
        Check(f"{service}: runs as uid 10001", service, ("id", "-u"), expect_out=(UID,)),
        Check(f"{service}: root filesystem refuses a write", service,
              _sh("touch /app/.ro_probe"), expect_ok=False),
        Check(f"{service}: /tmp is writable and at most 256 MB", service,
              _sh(TMP_PROBE), expect_out=("ok",)),
    ]
    for directory in STATE_DIRS:
        found.append(Check(f"{service}: {directory}/ is writable", service,
                           _sh(f"touch /app/{directory}/.ro_probe && rm /app/{directory}/.ro_probe")))
    return found


def checks() -> list[Check]:
    found: list[Check] = []
    for service in APP_SERVICES:
        found += _service_checks(service)
    return found + [
        Check("admin: gunicorn answers on its port", "admin",
              _sh(f"curl -s -o /dev/null -w '%{{http_code}}' http://localhost:{PORT}/"),
              expect_out=("200", "302", "401")),
        Check("admin: a settings save rewrites .env in place", "admin",
              ("python", "-c", ADMIN_SAVE_PY), expect_out=("saved",)),
        Check("admin: the save left a version in backups/env", "admin",
              _sh('test -n "$(ls /app/backups/env)" && echo ok'), expect_out=("ok",)),
        Check("bot: .env is read-only", "bot", _sh("echo '#' >> /app/.env"), expect_ok=False),
        Check("refresher: .env is read-only", "refresher", _sh("echo '#' >> /app/.env"), expect_ok=False),
        Check("bot: a chart renders into exports/", "bot", ("python", "-c", CHART_PY), expect_out=("ok",)),
        Check("bot: one scan-phase tick on the read-only root", "bot",
              ("python", "scripts/dev/profile_scan_phases.py", "--tickers", "AAPL",
               "--out", "/app/logs/ro_smoke_profile.json")),
    ]


def compose_base(work: pathlib.Path) -> list[str]:
    return ["docker", "compose", "-p", PROJECT, "-f", str(work / "docker-compose.yml"),
            "-f", str(work / OVERRIDE)]


def command_for(check: Check, base: Sequence[str]) -> list[str]:
    if check.service in RUNNING:
        return [*base, "exec", "-T", check.service, *check.argv]
    return [*base, "run", "--rm", "--no-deps", "-T", check.service, *check.argv]


def passed(check: Check, returncode: int, stdout: str) -> bool:
    if (returncode == 0) is not check.expect_ok:
        return False
    if not check.expect_out:
        return True
    lines = stdout.strip().splitlines()
    return bool(lines) and lines[-1].strip() in check.expect_out
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Expected: PASS. Then `python scripts/dev/complexity_gate.py` — every function is under 5.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/readonly_smoke.py tests/scripts/test_readonly_smoke.py
git commit -m "feat(v272): read-only smoke check catalogue (V272-15)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-15b: The smoke driver, the local run and memory sizing

**Model:** sonnet — the driver code is given; the run and the read-only production measurement follow fixed commands and a fixed decision rule, and any failure stops for the controller.

**Files:**
- Modify: `scripts/dev/readonly_smoke.py` (created by V272-15: imports widened, driver appended)
- Modify: `tests/scripts/test_readonly_smoke.py` (created by V272-15: driver and rollout-log tests appended)
- Create: `docs/security/rollout-log.md`

**Interfaces:**
- Consumes: V272-15's catalogue (`Check`, `checks()`, `MIGRATE`, `compose_base`, `command_for`, `passed`, the constants); V272-13's memory ceilings (bot `1536m`, admin `768m`, refresher `1g`).
- Produces: `readonly_smoke.smoke_env_text(image: str, db_password: str, admin_password: str) -> str`; `prepare(work: Path, image: str) -> None`; `setup_steps(base, image: str, build: bool) -> list[tuple[str, list[str]]]`; `main(argv: list[str] | None = None, *, run=subprocess.run) -> int` (`--image`, `--no-build`, `--workdir`, `--keep`, `--keep-dir`, `--dry-run`; 0 all passed, 1 otherwise); `docs/security/rollout-log.md` with one `## V272-<id>` section per rollout task (V272-15b, -20, -21, -22, -23, -42), which those tasks fill in. V272-21 (part 6) re-runs the smoke before the production switch.

**Isolation, enforced by `prepare` and pinned by tests:** its own compose project and container names (the real `db` is `container_name: swing-db`, the shared test database's name), its own fresh `postgres:18-alpine` and named volume (removed by `down -v`), admin port `18234`, a throwaway directory for every bind mount (modes `0777`/`0666`: the host user here is not uid 10001; V272-14b's tests prove the production ownership), and a generated `.env` with random secrets and an empty `DISCORD_TOKEN`. It never reads this checkout's `.env`.

Spec A2: "`mem_limit` (bot 1.5g, admin 768m, refresher keeps 1g; confirmed against read-only `docker stats` first, inside v264's soft limits)". The measurement is read-only on production (standing permission); the rule is v264's: a ceiling is at least 1.5x the container's measured peak.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_readonly_smoke.py`:

```python
# --- the driver (V272-15b) ------------------------------------------------------


def test_the_env_has_its_own_secrets_and_no_discord_token():
    lines = rs.smoke_env_text("img:1", "dbpw", "adminpw").splitlines()
    assert "SWING_BOT_IMAGE=img:1" in lines and "DISCORD_TOKEN=" in lines
    assert "POSTGRES_PASSWORD=dbpw" in lines
    assert "DATABASE_URL=postgresql+psycopg://swingbot:dbpw@db:5432/swingbot" in lines
    assert "ADMIN_PASSWORD=adminpw" in lines and "ADMIN_PORT=18234" in lines
    assert "COMPOSE_PROFILES=" in lines


def test_prepare_builds_a_project_that_shares_nothing(tmp_path, monkeypatch):
    real_open = open

    def guarded(path, *a, **k):
        assert pathlib.Path(path) != ROOT / ".env", "the smoke must never read the checkout's .env"
        return real_open(path, *a, **k)

    monkeypatch.setattr("builtins.open", guarded)
    rs.prepare(tmp_path, "img:1")
    override = (tmp_path / rs.OVERRIDE).read_text(encoding="utf-8")
    for service in ("db", "bot", "admin", "refresher"):
        assert f"container_name: v272-smoke-{service}" in override
    assert "image: postgres:18-alpine" in override and "swing-db" not in override
    assert (tmp_path / "docker-compose.yml").read_bytes() == (ROOT / "docker-compose.yml").read_bytes()
    for name in (*rs.STATE_DIRS, "backups/env", "backups/pitr"):
        assert (tmp_path / name).is_dir(), name
    assert (tmp_path / ".env.bak").exists()
    env = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "DISCORD_TOKEN=\n" in env and "POSTGRES_PASSWORD=" in env


def _fake(base, fail=()):
    answers = {}
    for check in [rs.MIGRATE, *rs.checks()]:
        rc = 0 if check.expect_ok else 1
        answers[tuple(rs.command_for(check, base))] = (rc, check.expect_out[0] if check.expect_out else "")
    calls = []

    def run(cmd, **_kw):
        calls.append(list(cmd))
        rc, out = answers.get(tuple(cmd), (0, ""))
        if any(word in cmd for word in fail):
            rc = 1
        return subprocess.CompletedProcess(cmd, rc, stdout=out, stderr="")

    return run, calls


def test_main_runs_setup_then_checks_then_tears_down(tmp_path, capsys):
    run, calls = _fake(rs.compose_base(tmp_path))
    assert rs.main(["--workdir", str(tmp_path), "--keep-dir"], run=run) == 0
    joined = [" ".join(c) for c in calls]
    assert joined[0].startswith("docker build -t swing-bot:v272-smoke")
    assert "up -d --wait db" in joined[1] and "alembic upgrade head" in joined[2]
    assert "up -d --no-deps --wait admin refresher" in joined[3]
    assert joined[-1].endswith("down -v --remove-orphans")
    assert ", 0 failed" in capsys.readouterr().out


def test_one_failed_check_fails_the_run(tmp_path, capsys):
    base = rs.compose_base(tmp_path)
    run, _ = _fake(base)
    failing = rs.command_for(_named("chart renders")[0], base)

    def run_one_bad(cmd, **kw):
        if list(cmd) == failing:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="")
        return run(cmd, **kw)

    assert rs.main(["--workdir", str(tmp_path), "--keep-dir"], run=run_one_bad) == 1
    assert "FAIL  bot: a chart renders into exports/" in capsys.readouterr().out


def test_a_failed_setup_step_skips_the_checks_but_still_tears_down(tmp_path):
    run, calls = _fake(rs.compose_base(tmp_path), fail=("db",))
    assert rs.main(["--workdir", str(tmp_path), "--keep-dir", "--no-build"], run=run) == 1
    assert len(calls) == 2  # the failed `up db`, then `down -v`
    assert calls[-1][-3:] == ["down", "-v", "--remove-orphans"]


def test_dry_run_runs_nothing(tmp_path, capsys):
    calls = []
    assert rs.main(["--workdir", str(tmp_path), "--dry-run"], run=lambda *a, **k: calls.append(a)) == 0
    assert calls == []
    assert "alembic upgrade head" in capsys.readouterr().out


def test_the_rollout_log_has_a_section_per_rollout_task():
    text = (ROOT / "docs" / "security" / "rollout-log.md").read_text(encoding="utf-8")
    for task in ("V272-15b", "V272-20", "V272-21", "V272-22", "V272-23", "V272-42"):
        assert f"\n## {task} " in text, task
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Expected: FAIL — `smoke_env_text`, `prepare`, `main` missing; no rollout log. V272-15's tests still PASS.

- [ ] **Step 3: The driver**

In `scripts/dev/readonly_smoke.py`, replace the import block (`import dataclasses` … `from typing import Sequence`) with:

```python
import argparse
import dataclasses
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import tempfile
from typing import Callable, Sequence
```

After `RUNNING = ("admin", "refresher")`, add:

```python
OVERRIDE_YAML = """\
services:
  db:
    image: postgres:18-alpine
    container_name: v272-smoke-db
  bot:
    container_name: v272-smoke-bot
  admin:
    container_name: v272-smoke-admin
  refresher:
    container_name: v272-smoke-refresher
"""
```

Append at the end of the file:

```python
def smoke_env_text(image: str, db_password: str, admin_password: str) -> str:
    return "\n".join([
        f"SWING_BOT_IMAGE={image}",
        f"POSTGRES_PASSWORD={db_password}",
        f"DATABASE_URL=postgresql+psycopg://swingbot:{db_password}@db:5432/swingbot",
        "DISCORD_TOKEN=",
        "ADMIN_USERNAME=smoke",
        f"ADMIN_PASSWORD={admin_password}",
        f"ADMIN_PORT={PORT}",
        "ADMIN_ENV=development",
        "COMPOSE_PROFILES=",
        "PG_ARCHIVE_MODE=off",
    ]) + "\n"


def prepare(work: pathlib.Path, image: str) -> None:
    """The throwaway project. Modes are 0777/0666 because the host user here is
    not uid 10001; V272-14b's tests prove the production ownership instead."""
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "docker-compose.yml", work / "docker-compose.yml")
    (work / OVERRIDE).write_text(OVERRIDE_YAML, encoding="utf-8")
    for name in (*STATE_DIRS, "backups/env", "backups/pitr"):
        (work / name).mkdir(parents=True, exist_ok=True)
        os.chmod(work / name, 0o777)
    text = smoke_env_text(image, secrets.token_hex(16), secrets.token_hex(16))
    (work / ".env").write_text(text, encoding="utf-8", newline="\n")
    (work / ".env.bak").write_text("", encoding="utf-8")
    for name in (".env", ".env.bak"):
        os.chmod(work / name, 0o666)


def setup_steps(base: Sequence[str], image: str, build: bool) -> list[tuple[str, list[str]]]:
    steps = [("build the image", ["docker", "build", "-t", image, str(ROOT)])] if build else []
    return steps + [
        ("start a fresh postgres", [*base, "up", "-d", "--wait", "db"]),
        (MIGRATE.name, command_for(MIGRATE, base)),
        ("start admin and refresher", [*base, "up", "-d", "--no-deps", "--wait", *RUNNING]),
    ]


Runner = Callable[..., subprocess.CompletedProcess]


def _execute(cmd: Sequence[str], run: Runner) -> tuple[int, str]:
    result = run(list(cmd), capture_output=True, text=True, check=False)
    return result.returncode, result.stdout or ""


def _last(stdout: str) -> str:
    lines = stdout.strip().splitlines()
    return lines[-1][:200] if lines else ""


def _run_setup(steps, run: Runner) -> list[tuple[str, bool, str]]:
    results = []
    for label, cmd in steps:
        rc, out = _execute(cmd, run)
        results.append((label, rc == 0, f"rc={rc} {_last(out)}"))
        if rc:
            break
    return results


def _run_checks(base: Sequence[str], run: Runner) -> list[tuple[str, bool, str]]:
    results = []
    for check in checks():
        rc, out = _execute(command_for(check, base), run)
        results.append((check.name, passed(check, rc, out), f"rc={rc} {_last(out)}"))
    return results


def _teardown(base: Sequence[str], work: pathlib.Path, args, run: Runner) -> None:
    if args.keep:
        print(f"readonly_smoke: kept project {PROJECT} and {work}")
        return
    _execute([*base, "down", "-v", "--remove-orphans"], run)
    if not args.keep_dir:
        shutil.rmtree(work, ignore_errors=True)


def _report(results: list[tuple[str, bool, str]]) -> int:
    for name, ok, detail in results:
        print(f"PASS  {name}" if ok else f"FAIL  {name}  ({detail})")
    failed = sum(1 for _, ok, _ in results if not ok)
    print(f"readonly_smoke: {len(results) - failed}/{len(results)} passed, {failed} failed")
    return 1 if failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", default=IMAGE)
    parser.add_argument("--no-build", action="store_true")
    parser.add_argument("--workdir")
    parser.add_argument("--keep", action="store_true", help="keep containers and directory")
    parser.add_argument("--keep-dir", action="store_true", help="tear down, keep the directory")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None, *, run: Runner = subprocess.run) -> int:
    args = _parser().parse_args(argv)
    work = pathlib.Path(args.workdir or tempfile.mkdtemp(prefix="v272-ro-smoke-"))
    base = compose_base(work)
    steps = setup_steps(base, args.image, build=not args.no_build)
    if args.dry_run:
        for line in [cmd for _, cmd in steps] + [command_for(c, base) for c in checks()]:
            print(" ".join(line))
        return 0
    prepare(work, args.image)
    try:
        results = _run_setup(steps, run)
        if all(ok for _, ok, _ in results):
            results += _run_checks(base, run)
    finally:
        _teardown(base, work, args, run)
    return _report(results)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: The rollout log**

Create `docs/security/rollout-log.md`:

```markdown
# v272 rollout log

Spec: [2026-12-11-v272-security-hardening-design.md](../superpowers/specs/2026-12-11-v272-security-hardening-design.md).
One section per rollout task, in plan order. Each records the date (UTC), the
partner's go-ahead for a destructive step, the commands run, the verdict lines
they printed, and the rollback used if any. Never a secret, a token or a
`.env` value.

## V272-15b — local read-only smoke and memory sizing

Not run yet.

## V272-20 — Part A rollout 1: roles, URLs, restart watcher

Not run yet.

## V272-21 — Part A rollout 2: non-root read-only, CSP enforce

Not run yet.

## V272-22 — repo private, SSH deploy key, private GHCR

Not run yet.

## V272-23 — ordered rotation, rows 1–5, 8, 9

Not run yet.

## V272-42 — Part C rollout and rotation rows 6–7

Not run yet.
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Expected: PASS. Then `python scripts/dev/complexity_gate.py` (every function under 6) and `python scripts/dev/readonly_smoke.py --dry-run` (prints the build, three setup commands and one command per check; runs nothing).

- [ ] **Step 6: Run the smoke for real**

Needs Docker on this machine and V272-13, -14, -14b merged into the worktree. Build and run:

```bash
python scripts/dev/readonly_smoke.py > logs/v272-ro-smoke.txt 2>&1; echo "exit=$?"; tail -3 logs/v272-ro-smoke.txt
```

Expected: `exit=0` and `readonly_smoke: N/N passed, 0 failed`. Paste the PASS/FAIL lines into the V272-15b section of `docs/security/rollout-log.md` under `### Smoke`, replacing "Not run yet." (they hold no secret: the `.env` was generated and is gone).

On any `FAIL`: stop. Do not widen a mount, drop `read_only` or add a capability to make it pass. Report the failing check, its `(rc=… last line)` detail and, for a write failure, the path (re-run with `--keep`, then `docker compose -p v272-ro-smoke logs <service>`; finish with `docker compose -p v272-ro-smoke down -v`) to the controller: an unlisted write path is a spec decision. No Docker on this machine: record "Smoke not run: no Docker on the dev machine; V272-21 runs it on the VM before the switch" and say so in the report.

- [ ] **Step 7: Size the memory ceilings against production (read-only)**

Read each container's peak and start time, and a live snapshot (read-only, standing permission; prints numbers only):

```bash
bash scripts/ops/ssh-hetzner.sh "bash -s" <<'SH'
for c in swing-bot swing-bot-admin swing-refresher; do
  peak=$(docker exec "$c" sh -c 'cat /sys/fs/cgroup/memory.peak 2>/dev/null || cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null || echo n/a')
  echo "$c peak_bytes=$peak started=$(docker inspect -f '{{.State.StartedAt}}' "$c")"
done
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}'
SH
```

Rule (v264's): `mem_limit >= 1.5 x peak`, i.e. bot peak <= 1024 MiB (1536m), admin peak <= 512 MiB (768m), refresher peak <= 682 MiB (1g). A peak only counts if the container has been up through at least one full US regular session (a scan day); if not, re-run the command after the next session. Fill the V272-15b section under `### Memory sizing`:

```markdown
| container | peak (MiB) | up since (UTC) | mem_limit | limit / peak | verdict |
|---|---|---|---|---|---|
| swing-bot | … | … | 1536m | … | ok / too low |
| swing-bot-admin | … | … | 768m | … | ok / too low |
| swing-refresher | … | … | 1g | … | ok / too low |
```

Any `too low` (or `n/a` on all three sources): stop and report the numbers to the controller; the partner decides the ceiling (V272-13's compose value and both pinned tests change together). Never edit the ceiling inside this task.

- [ ] **Step 8: Commit**

```bash
git add scripts/dev/readonly_smoke.py tests/scripts/test_readonly_smoke.py docs/security/rollout-log.md
git commit -m "feat(v272): read-only smoke driver, local run and memory sizing (V272-15b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

