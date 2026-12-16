# v272 — Security hardening, part 5b: the CI forced command

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, Handoff and the task ledger live there and bind every task below.

Spec B4, second half (split from part 5 for the 1500-line cap; part 5 holds
V272-18's read-only permissions and SHA pins). The CI deploy key gets a forced
command: `deploy/ci_entry.sh`, installed outside the checkout at
`/usr/local/lib/swing-bot/ci_entry.sh`, which accepts exactly three verbs
(`hold-status`, `deploy <image> <db-image>`, `cleanup`) and nothing else, so a
stolen CI key can no longer open a shell on production. V272-19 writes the
entry and the `hetzner-setup.sh` functions that install it and force the key;
V272-19b rewrites `deploy.yml`'s three SSH steps to send one verb each and,
with the partner's go-ahead under `mirror-prod`, puts the forced command live
right before the push that carries the new workflow.

# Phase B4 — CI forced command

### Task V272-19: The CI forced command and its installer

**Model:** opus — a security boundary in bash (parsing hostile input without evaluating it) plus an `authorized_keys` rewrite that must never leave the CI key unrestricted or break the human key.

**Files:**
- Create: `deploy/ci_entry.sh`
- Create: `tests/hooks/test_ci_entry.py`
- Modify: `deploy/hetzner-setup.sh` (ci-entry block after V272-17's `harden_host`; the CI key's `authorized_keys` lines ~:66-69; `install_ci_entry` after the clone's `chmod +x` ~:81; the closing message's `HETZNER_SSH_KEY` line)

**Interfaces:**
- Consumes: `hetzner-setup.sh::harden_host` / `HARDEN_ONLY` (V272-17; the new block sits after `harden_host`'s closing brace and before `if [ "$HARDEN_ONLY" = 1 ]`). `tests/scripts/conftest.py::_working_bash`.
- Produces: `deploy/ci_entry.sh` reading `$SSH_ORIGINAL_COMMAND`: `hold-status` → stdout `NOT_HELD` or `HELD <message>`; `deploy <image> <db-image>` → hold re-check, then `SWING_BOT_IMAGE=<image> SWING_BOT_DB_IMAGE=<db-image> bash $APP_DIR/deploy/deploy.sh`, its exit code; `cleanup` → `docker system df`, `docker image prune -af`, `docker system df`; anything else → exit 1, nothing on stdout. `IMAGE_RE='^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$'`; `APP_DIR` default `/opt/swing-bot`. `hetzner-setup.sh` block between `# >>> ci-entry functions` and `# <<< ci-entry functions`: `CI_ENTRY_PATH` (default `/usr/local/lib/swing-bot/ci_entry.sh`), `CI_KEY_OPTIONS`, `install_ci_entry SRC`, `force_ci_key AUTHORIZED_KEYS PUBKEY_LINE` — V272-19b pipes this block to the VM. (Split at write time, 20 KB cap: V272-19b rewrites `deploy.yml`'s three SSH jobs to send the verbs and puts the forced command live.)

Spec B4: "The CI key's `authorized_keys` line gets `command="/usr/local/lib/swing-bot/ci_entry.sh",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty`. `ci_entry.sh` dispatches on `$SSH_ORIGINAL_COMMAND` to exactly three verbs: `hold-status`, `deploy <image> <db-image>` (each matched against `^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$`), `cleanup`; anything else exits 1. … The installed copy lives outside the checkout, so `deploy.sh:61-62`'s hard reset cannot swap it; the repo copy (`deploy/ci_entry.sh`) is the source … If a bad entry locks CI out, recovery is the human key through `ssh-hetzner.sh`, which has no forced command."

The verbs carry today's three `deploy.yml` scripts unchanged in behaviour: `hold-status` is the v220 hold script (`hold_notice.sh` fetched from `origin/main`), `deploy` keeps the v220 hold re-check before `deploy.sh`, `cleanup` keeps `script_stop`'s stop-at-first-failure.

- [ ] **Step 1: Write the failing tests**

Create `tests/hooks/test_ci_entry.py`:

```python
"""v272 spec B4: deploy/ci_entry.sh, the CI key's forced command, and the
hetzner-setup.sh block that installs it and forces the key. Exactly three verbs;
anything else exits 1; the command is split on blanks, never evaluated."""
import os
import pathlib
import re
import subprocess

import pytest

from tests.scripts.conftest import _working_bash

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENTRY = ROOT / "deploy" / "ci_entry.sh"
SETUP = ROOT / "deploy" / "hetzner-setup.sh"
IMAGE = "ghcr.io/cmghuy/discord-bot:sha-0123456789ab"
DB_IMAGE = "ghcr.io/cmghuy/discord-bot-db:pgcfg-1a2b3c"
STUBS = (
    'docker() { echo "docker $*" >> "$STUB/calls.log"; return "${DOCKER_RC:-0}"; }; '
    'git() { echo "git $*" >> "$STUB/calls.log"; return 1; }; '
    "export -f docker git; "
)
CI_PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIC1ci1keyblob swing-bot-ci"
HUMAN_PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIH2humankeyblob partner@laptop"
FORCED = ('command="{path}",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty')


@pytest.fixture
def bash(tmp_path):
    found = _working_bash(ENTRY, tmp_path)
    if found is None:
        pytest.skip("no bash that can see both the repo and the tmp dir")
    return found


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "app"
    (root / "backups").mkdir(parents=True)
    (root / "deploy").mkdir()
    (tmp_path / "stub").mkdir()
    (root / "deploy" / "deploy.sh").write_text(
        'echo "deploy.sh image=$SWING_BOT_IMAGE db=$SWING_BOT_DB_IMAGE" >> "$STUB/calls.log"\n'
        'exit "${DEPLOY_RC:-0}"\n', encoding="utf-8", newline="\n")
    return root


def _entry(bash, app, command, **extra):
    env = {**os.environ, "APP_DIR": app.as_posix(), "STUB": (app.parent / "stub").as_posix(),
           "ENTRY": ENTRY.as_posix(), **extra}
    env.pop("SSH_ORIGINAL_COMMAND", None)
    if command is not None:
        env["SSH_ORIGINAL_COMMAND"] = command
    proc = subprocess.run([bash, "-c", STUBS + 'bash "$ENTRY"'], env=env,
                          capture_output=True, text=True, timeout=60)
    log = app.parent / "stub" / "calls.log"
    return proc, (log.read_text(encoding="utf-8").splitlines() if log.exists() else [])


def test_deploy_runs_deploy_sh_with_both_images(bash, app):
    proc, calls = _entry(bash, app, f"deploy {IMAGE} {DB_IMAGE}")
    assert proc.returncode == 0, proc.stderr
    assert calls == [f"deploy.sh image={IMAGE} db={DB_IMAGE}"]


def test_deploy_returns_deploy_sh_exit_code(bash, app):
    proc, _ = _entry(bash, app, f"deploy {IMAGE} {DB_IMAGE}", DEPLOY_RC="3")
    assert proc.returncode == 3


def test_deploy_rechecks_the_hold_and_deploys_nothing(bash, app):
    (app / "backups" / "deploy_hold.json").write_text("{}", encoding="utf-8")
    proc, calls = _entry(bash, app, f"deploy {IMAGE} {DB_IMAGE}")
    assert proc.returncode == 0 and calls == []
    assert "deploy held by rollback" in proc.stdout


def test_cleanup_prunes_between_two_disk_reports(bash, app):
    proc, calls = _entry(bash, app, "cleanup")
    assert proc.returncode == 0
    assert calls == ["docker system df", "docker image prune -af", "docker system df"]


def test_cleanup_stops_at_the_first_failure(bash, app):
    proc, calls = _entry(bash, app, "cleanup", DOCKER_RC="1")
    assert proc.returncode == 1 and calls == ["docker system df"]


def test_hold_status_without_a_hold_touches_nothing(bash, app):
    proc, calls = _entry(bash, app, "hold-status")
    assert proc.returncode == 0 and proc.stdout.strip() == "NOT_HELD" and calls == []


def test_hold_status_with_a_hold_and_no_notice_still_holds(bash, app):
    (app / "backups" / "deploy_hold.json").write_text("{}", encoding="utf-8")
    proc, calls = _entry(bash, app, "hold-status")
    assert proc.stdout.strip() == "HELD deploy held (backups/deploy_hold.json is present)"
    assert calls == [f"git -C {app.as_posix()} fetch -q origin main"]


@pytest.mark.parametrize("command", ["hold-status\n", "  hold-status\r\n", "\thold-status "])
def test_outer_blanks_and_carriage_returns_are_ignored(bash, app, command):
    assert _entry(bash, app, command)[0].stdout.strip() == "NOT_HELD"


@pytest.mark.parametrize("command", [
    None, "", "   ", "bash", "sh -c id", "HOLD-STATUS", "hold-status extra", "cleanup now",
    "hold-status; rm -rf /", "hold-status\ncleanup", "export APP_DIR=/tmp\nhold-status",
    "deploy", f"deploy {IMAGE}", f"deploy {IMAGE} {DB_IMAGE} extra",
    f"deploy {IMAGE};id {DB_IMAGE}", f"deploy ghcr.io/o/r:t$(id) {DB_IMAGE}",
    f"deploy {IMAGE} `id`", f"deploy docker.io/library/alpine:3 {DB_IMAGE}",
    f"deploy ghcr.io/../etc:x {DB_IMAGE}", f"deploy ghcr.io/O/R:t {DB_IMAGE}",
    f"deploy {IMAGE}@sha256:abc {DB_IMAGE}", f"deploy ghcr.io/o/r {DB_IMAGE}",
    f"deploy {IMAGE} ghcr.io/o/r-db:a/b",
])
def test_anything_else_exits_1_and_runs_nothing(bash, app, command):
    proc, calls = _entry(bash, app, command)
    assert proc.returncode == 1, command
    assert proc.stdout == "" and calls == []
    assert "uid=" not in proc.stdout + proc.stderr
    assert proc.stderr.startswith("ci_entry: ")


def test_the_verb_table_is_exactly_three_verbs():
    text = ENTRY.read_text(encoding="utf-8")
    labels = re.findall(r"^\s+([a-z*-]+)\)", text, flags=re.M)
    assert sorted(labels) == ["*", "cleanup", "deploy", "hold-status"]
    assert "IMAGE_RE='^ghcr\\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$'" in text
    assert re.search(r"\beval\b", text) is None          # the comment says "evaluated"


# --- the hetzner-setup.sh block ------------------------------------------------

def _block(tmp_path):
    text = SETUP.read_text(encoding="utf-8")
    start = text.index("# >>> ci-entry functions")
    end = text.index("# <<< ci-entry functions")
    path = tmp_path / "ci_entry_block.sh"
    path.write_text(text[start:end], encoding="utf-8", newline="\n")
    return path


def _run_block(bash, tmp_path, call, **extra):
    env = {**os.environ, "BLOCK": _block(tmp_path).as_posix(),
           "CI_ENTRY_PATH": (tmp_path / "lib" / "ci_entry.sh").as_posix(), **extra}
    return subprocess.run([bash, "-c", f'source "$BLOCK"; {call}'], env=env,
                          capture_output=True, text=True, timeout=60)


def _force(bash, tmp_path, keys_text, newline="\n"):
    keys = tmp_path / "authorized_keys"
    keys.write_text(keys_text, encoding="utf-8", newline=newline)
    proc = _run_block(bash, tmp_path, 'force_ci_key "$KEYS" "$PUB"', KEYS=keys.as_posix(), PUB=CI_PUB)
    assert proc.returncode == 0, proc.stderr
    return keys.read_text(encoding="utf-8").splitlines()


def _forced(tmp_path):
    return FORCED.format(path=(tmp_path / "lib" / "ci_entry.sh").as_posix())


def test_force_ci_key_rewrites_the_bare_ci_line_and_leaves_the_human_key(bash, tmp_path):
    lines = _force(bash, tmp_path, f"{HUMAN_PUB}\n{CI_PUB}\n")
    assert lines == [HUMAN_PUB, f"{_forced(tmp_path)} {CI_PUB}"]


def test_force_ci_key_is_idempotent(bash, tmp_path):
    once = _force(bash, tmp_path, f"{HUMAN_PUB}\n{CI_PUB}\n")
    assert _force(bash, tmp_path, "\n".join(once) + "\n") == once


def test_force_ci_key_adds_a_missing_ci_line(bash, tmp_path):
    assert _force(bash, tmp_path, f"{HUMAN_PUB}\n") == [HUMAN_PUB, f"{_forced(tmp_path)} {CI_PUB}"]


def test_force_ci_key_joins_existing_options_with_a_comma(bash, tmp_path):
    lines = _force(bash, tmp_path, f'from="203.0.113.0/24" {CI_PUB}\n')
    assert lines == [f'{_forced(tmp_path)},from="203.0.113.0/24" {CI_PUB}']


def test_force_ci_key_handles_crlf_and_trailing_blanks(bash, tmp_path):
    lines = _force(bash, tmp_path, f"{HUMAN_PUB}\r\n{CI_PUB}  \r\n")
    assert lines[0] == HUMAN_PUB
    assert lines[1].startswith(_forced(tmp_path) + " ssh-ed25519 ")
    assert len(lines) == 2


def test_install_ci_entry_copies_the_repo_file(bash, tmp_path):
    proc = _run_block(bash, tmp_path, f'install_ci_entry "{ENTRY.as_posix()}"')
    assert proc.returncode == 0, proc.stderr
    installed = tmp_path / "lib" / "ci_entry.sh"
    assert installed.read_bytes() == ENTRY.read_bytes()
    if os.name != "nt":
        assert installed.stat().st_mode & 0o777 == 0o755


def test_the_bootstrap_forces_the_ci_key_and_installs_the_entry_after_the_clone():
    lines = [line.strip() for line in SETUP.read_text(encoding="utf-8").splitlines()]
    force = lines.index('force_ci_key "$DEPLOY_HOME/.ssh/authorized_keys" "$(cat "$DEPLOY_HOME/.ssh/id_ed25519.pub")"')
    install = lines.index('install_ci_entry "$APP_DIR/deploy/ci_entry.sh"')
    assert install > lines.index('git clone "$REPO_URL" "$APP_DIR"')
    assert force > lines.index('touch "$DEPLOY_HOME/.ssh/authorized_keys"')
    assert not any(line.startswith('cat "$DEPLOY_HOME/.ssh/id_ed25519.pub" >>') for line in lines)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_ci_entry.py`
Expected: FAIL — the entry tests exit 127 (`deploy/ci_entry.sh: No such file or directory`); the block tests raise `ValueError: substring not found`.

- [ ] **Step 3: Write `deploy/ci_entry.sh`**

```bash
#!/usr/bin/env bash
# v272 spec B4: the CI deploy key's forced command. Its authorized_keys line is
#   command="/usr/local/lib/swing-bot/ci_entry.sh",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty ssh-ed25519 AAAA... swing-bot-ci
# so whatever the CI client asks for arrives here as $SSH_ORIGINAL_COMMAND and
# nothing else runs. Exactly three verbs, one line, split on blanks, never
# evaluated:
#   hold-status                  NOT_HELD, or HELD <message> (deploy.yml `hold`)
#   deploy <image> <db-image>    re-check the hold, then deploy/deploy.sh
#   cleanup                      docker image prune -af between two `docker system df`
# Anything else exits 1. Both images must match IMAGE_RE.
#
# Source of truth: deploy/ci_entry.sh in the repo. The live copy sits outside
# the checkout (deploy.sh's hard reset cannot swap it), root-owned, installed
# by hetzner-setup.sh (install_ci_entry). A bad copy that locks CI out is fixed
# with the human key through scripts/ops/ssh-hetzner.sh, which has no forced
# command. APP_DIR is the server's own: sshd passes no client variables here.
set -uo pipefail
APP_DIR="${APP_DIR:-/opt/swing-bot}"
IMAGE_RE='^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$'
HOLD_FILE="$APP_DIR/backups/deploy_hold.json"

refuse() { echo "ci_entry: $1" >&2; exit 1; }

# v220's hold check, moved here from deploy.yml's `hold` script. hold_notice.sh
# comes from origin/main because the checkout may be an older rollback target.
hold_status() {
  local msg notice
  if [ ! -f "$HOLD_FILE" ]; then echo "NOT_HELD"; return 0; fi
  msg="deploy held (backups/deploy_hold.json is present)"
  notice="$(mktemp)"
  if git -C "$APP_DIR" fetch -q origin main \
      && git -C "$APP_DIR" show origin/main:scripts/ops/hold_notice.sh > "$notice"; then
    msg="$(bash "$notice" "$APP_DIR" | tail -n 1)"
  fi
  rm -f "$notice"
  echo "HELD $msg"
}

# A rollback may land between the `hold` job and this one: re-check it here.
deploy() {
  [[ "$1" =~ $IMAGE_RE ]] || refuse "bad image"
  [[ "$2" =~ $IMAGE_RE ]] || refuse "bad db image"
  if [ -f "$HOLD_FILE" ]; then
    echo "deploy held by rollback (backups/deploy_hold.json); nothing deployed"
    return 0
  fi
  SWING_BOT_IMAGE="$1" SWING_BOT_DB_IMAGE="$2" bash "$APP_DIR/deploy/deploy.sh"
}

# Stops at the first failure, as the old step's script_stop did.
cleanup() {
  echo "Disk usage before prune:"
  docker system df || return
  docker image prune -af || return
  echo "Disk usage after prune:"
  docker system df
}

# The command with carriage returns and outer blanks stripped; one line only.
command_line() {
  local cmd="${SSH_ORIGINAL_COMMAND:-}"
  cmd="${cmd//$'\r'/}"
  cmd="${cmd#"${cmd%%[![:space:]]*}"}"
  cmd="${cmd%"${cmd##*[![:space:]]}"}"
  case "$cmd" in *$'\n'*) refuse "one command line only" ;; esac
  printf '%s' "$cmd"
}

main() {
  local cmd verb a b extra
  cmd="$(command_line)" || exit 1
  read -r verb a b extra <<< "$cmd"
  case "${verb:-}" in
    hold-status) [ -z "$a" ] || refuse "hold-status takes no arguments"; hold_status ;;
    deploy) { [ -n "$b" ] && [ -z "$extra" ]; } || refuse "usage: deploy <image> <db-image>"; deploy "$a" "$b" ;;
    cleanup) [ -z "$a" ] || refuse "cleanup takes no arguments"; cleanup ;;
    *) refuse "unknown command" ;;
  esac
}

main
```

- [ ] **Step 4: The `hetzner-setup.sh` block and its calls**

After V272-17's `harden_host() { … }` closing brace (before `if [ "$HARDEN_ONLY" = 1 ]`), insert:

```bash

# >>> ci-entry functions (v272 spec B4; tests/hooks/test_ci_entry.py sources this block)
CI_ENTRY_PATH="${CI_ENTRY_PATH:-/usr/local/lib/swing-bot/ci_entry.sh}"
CI_KEY_OPTIONS="command=\"$CI_ENTRY_PATH\",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty"

# The forced command lives outside the checkout, so deploy.sh's hard reset
# cannot swap it; root owns it, the deploy user only runs it.
install_ci_entry() {
  install -d -m 0755 "$(dirname "$CI_ENTRY_PATH")"
  install -m 0755 "$1" "$CI_ENTRY_PATH"
}

# Put the forced command on the CI public key's authorized_keys line, matched
# by key blob: a bare line gains it, a line with other options gains it joined
# by a comma, a line already carrying command= is left alone, a missing line is
# added. Every other key (the human one) is untouched. Written in place, so the
# file keeps its owner and mode.
force_ci_key() {
  local keys="$1" pub="$2" tmp
  tmp="$(mktemp)"
  awk -v pub="$pub" -v opts="$CI_KEY_OPTIONS" '
    BEGIN { split(pub, p, " "); blob = p[2] }
    { sub(/\r$/, ""); sub(/[ \t]+$/, ""); hit = 0
      for (i = 1; i <= NF; i++) if ($i == blob) hit = 1 }
    hit && index($0, "command=") != 1 {
      sep = ($1 ~ /^(ssh-|ecdsa-|sk-)/) ? " " : ","
      print opts sep $0; found = 1; next }
    hit { found = 1 }
    { print }
    END { if (!found) print opts " " pub }' "$keys" > "$tmp"
  cat "$tmp" > "$keys"
  rm -f "$tmp"
}
# <<< ci-entry functions
```

Replace the CI key's authorized_keys lines (today):

```bash
touch "$DEPLOY_HOME/.ssh/authorized_keys"
if ! grep -qxF "$(cat "$DEPLOY_HOME/.ssh/id_ed25519.pub")" "$DEPLOY_HOME/.ssh/authorized_keys" 2>/dev/null; then
  cat "$DEPLOY_HOME/.ssh/id_ed25519.pub" >> "$DEPLOY_HOME/.ssh/authorized_keys"
fi
```

with:

```bash
touch "$DEPLOY_HOME/.ssh/authorized_keys"
# v272 (spec B4): the CI key may only run ci_entry.sh's three verbs.
force_ci_key "$DEPLOY_HOME/.ssh/authorized_keys" "$(cat "$DEPLOY_HOME/.ssh/id_ed25519.pub")"
```

After the clone block's `chmod +x "$APP_DIR"/deploy/*.sh 2>/dev/null || true`, add:

```bash
install_ci_entry "$APP_DIR/deploy/ci_entry.sh"
```

In the closing message, after the `HETZNER_SSH_KEY  = the PRIVATE key printed below …` lines, add:

```bash
                           This key can only run deploy/ci_entry.sh's
                           three verbs (v272); log in with your own key.
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_ci_entry.py`
Run: `python scripts/dev/testrun.py file tests/hooks/test_security_docs.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_host_files.py`
Expected: PASS (all). Then `bash -n deploy/ci_entry.sh && bash -n deploy/hetzner-setup.sh` — exit 0; `git ls-files --eol deploy/ci_entry.sh` shows `i/lf` (`*.sh text eol=lf`).

- [ ] **Step 6: Commit**

```bash
git add deploy/ci_entry.sh tests/hooks/test_ci_entry.py deploy/hetzner-setup.sh
git commit -m "feat(v272): ci_entry.sh forced command with three verbs, installed and keyed by hetzner-setup (V272-19)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-19b: The three SSH jobs send one verb each; the forced command goes live

**Model:** opus — rewrites the deploy path's SSH steps and runs a gated `authorized_keys` change on production whose failure mode is CI locked out.

**Files:**
- Modify: `.github/workflows/deploy.yml` (`hold` job comment ~:633-641 and step ~:648-674; `cleanup` step ~:724-738; `deploy` step ~:776-820)
- Modify: `scripts/ops/hold_notice.sh` (header comment ~:7-9 only)
- Modify: `tests/dev/test_deploy_hold_job.py`
- Modify: `tests/dev/test_ci_db_image.py` (`test_the_deploy_waits_for_and_passes_the_db_image` ~:28-36)
- Modify: `tests/hooks/test_workflow_security.py` (created by V272-18)

**Interfaces:**
- Consumes: `deploy/ci_entry.sh` and the `hetzner-setup.sh` ci-entry block (`force_ci_key`, `CI_ENTRY_PATH`) from V272-19; `test_workflow_security.py::_ssh_steps`, `_jobs`, `WORKFLOWS` from V272-18; the SHA pins from V272-18.
- Produces: `deploy.yml` SSH steps whose `with.script` is exactly `hold-status`, `cleanup` and `deploy ${{ needs.docker-build.outputs.image }}:${{ needs.docker-build.outputs.tag }} ${{ needs.db-image.outputs.image }}`, with no `envs`, `script_stop` or step `env`. On production: `/usr/local/lib/swing-bot/ci_entry.sh` (root, 0755) and the CI key's forced `authorized_keys` line, backup `authorized_keys.bak-v272`. V272-22 (repo private) needs this done. (Split from V272-19 at write time, 20 KB cap.)

Spec B4: "The three `appleboy/ssh-action` scripts in `deploy.yml` are rewritten **in the same task** to send one verb line each, since the action sends the whole script as `SSH_ORIGINAL_COMMAND`." The action also prepends an `export NAME=…` line per `envs` entry and stop-on-error lines for `script_stop`, so both go: the image names travel inside the verb line (validated by `IMAGE_RE` on the VM) and `APP_DIR` is `ci_entry.sh`'s own default `/opt/swing-bot`. The `HETZNER_APP_DIR` secret stops reaching the VM; leave it in GitHub (harmless).

**Ordering trap.** Once the CI key is forced, the *old* `deploy.yml` (multi-line scripts) fails closed at `hold` (`ci_entry: one command line only` → no verdict → nothing deployed). Once the *new* `deploy.yml` is on `main`, an *unforced* key fails closed too (`hold-status: command not found`). So Step 7 runs immediately before the first push of a `main` that contains this task, and the controller pushes right after it. Neither half can deploy a wrong image; the gap only blocks deploys.

- [ ] **Step 1: Write the failing tests**

Append to `tests/hooks/test_workflow_security.py`:

```python
# --- V272-19b: each SSH step sends one ci_entry.sh verb ------------------------

ENTRY = WORKFLOWS.parents[1] / "deploy" / "ci_entry.sh"
VERBS = {"hold": "hold-status", "cleanup": "cleanup", "deploy": "deploy"}
DEPLOY_LINE = ("deploy ${{ needs.docker-build.outputs.image }}:${{ needs.docker-build.outputs.tag }} "
               "${{ needs.db-image.outputs.image }}")


def test_every_ssh_step_sends_one_verb_line_and_nothing_else():
    for job, step in _ssh_steps():
        with_ = step["with"]
        assert not {"envs", "script_stop", "script_path", "request_pty"} & set(with_), job
        assert "env" not in step, job
        assert "\n" not in with_["script"].strip(), job
        assert with_["script"].split()[0] == VERBS[job], job
    assert dict(_ssh_steps())["deploy"]["with"]["script"] == DEPLOY_LINE


def test_every_verb_the_workflow_sends_is_in_ci_entry():
    labels = set(re.findall(r"^\s+([a-z-]+)\)", ENTRY.read_text(encoding="utf-8"), flags=re.M))
    assert set(VERBS.values()) <= labels
```

In `tests/dev/test_ci_db_image.py::test_the_deploy_waits_for_and_passes_the_db_image`, replace the two `SWING_BOT_DB_IMAGE` assertions:

```python
    assert "SWING_BOT_DB_IMAGE" in step["with"]["envs"]
    assert step["env"]["SWING_BOT_DB_IMAGE"] == "${{ needs.db-image.outputs.image }}"
```

with:

```python
    # v272: the forced command takes the images inside the verb line, no envs.
    assert "envs" not in step["with"] and "env" not in step
    assert step["with"]["script"].split()[2] == "${{ needs.db-image.outputs.image }}"
```

In `tests/dev/test_deploy_hold_job.py`:

1. After `NOTICE = …` add `ENTRY = ROOT / "deploy" / "ci_entry.sh"`, and update the module docstring's last sentence to: "the hold verb of deploy/ci_entry.sh (v272) and hold_notice.sh run here under bash with stubbed git, python3 and curl."
2. In `test_the_hold_job_runs_first_and_publishes_held`, replace

```python
    assert read["with"]["capture_stdout"] is True and read["with"]["envs"] == "APP_DIR"
    assert "script_stop" not in read["with"]
```

with

```python
    assert read["with"]["capture_stdout"] is True and read["with"]["script"] == "hold-status"
    assert "envs" not in read["with"] and "script_stop" not in read["with"] and "env" not in read
```

3. Replace `test_the_deploy_script_rechecks_the_hold_before_deploy_sh` with:

```python
def test_the_deploy_verb_rechecks_the_hold_before_deploy_sh(bash, app):
    """A rollback landing between the hold job and the deploy step must still win (v220)."""
    command = (_jobs()["deploy"]["steps"][0]["with"]["script"]
               .replace("${{ needs.docker-build.outputs.image }}", "ghcr.io/o/r")
               .replace("${{ needs.docker-build.outputs.tag }}", "sha-aaaaaaaaaaaa")
               .replace("${{ needs.db-image.outputs.image }}", "ghcr.io/o/r-db:pgcfg-1"))
    (app / "deploy").mkdir()
    (app / "deploy" / "deploy.sh").write_text("echo DEPLOYED\n", encoding="utf-8", newline="\n")
    _hold(app)
    proc = _run(bash, app, 'bash "$ENTRY"', SSH_ORIGINAL_COMMAND=command)
    assert proc.returncode == 0 and "nothing deployed" in proc.stdout and "DEPLOYED" not in proc.stdout
    (app / "backups" / "deploy_hold.json").unlink()
    proc = _run(bash, app, 'bash "$ENTRY"', SSH_ORIGINAL_COMMAND=command)
    assert proc.returncode == 0 and proc.stdout.strip() == "DEPLOYED"
```

4. In `_run`, add `"ENTRY": ENTRY.as_posix(),` to the `full` dict (before `**env`), and in the `bash` fixture use `_working_bash(NOTICE, ENTRY, tmp_path)`.
5. Replace `_ssh_script()` and its three callers:

```python
def _hold_status(bash, app):
    """deploy.yml's hold step, as the VM's forced command runs it."""
    script = _jobs()["hold"]["steps"][0]["with"]["script"]
    return _run(bash, app, 'bash "$ENTRY"', SSH_ORIGINAL_COMMAND=script)


def test_the_hold_verb_says_not_held_without_a_hold_file(bash, app):
    proc = _hold_status(bash, app)
    assert proc.returncode == 0 and proc.stdout.strip() == "NOT_HELD"
    assert _posts(app) == []


def test_the_hold_verb_says_held_with_the_message_and_posts_once(bash, app):
    _hold(app)
    proc = _hold_status(bash, app)
    assert proc.returncode == 0
    assert proc.stdout.strip().splitlines()[-1] == f"HELD {MESSAGE}"
    assert len(_posts(app)) == 1 and URL not in proc.stdout + proc.stderr


def test_the_hold_verb_still_holds_when_the_notice_cannot_be_fetched(bash, app):
    _hold(app)
    (app.parent / "stub" / "git_rc").write_text("1", encoding="utf-8")
    proc = _hold_status(bash, app)
    assert proc.stdout.strip().splitlines()[-1].startswith("HELD deploy held")
```

(The decide-step and `hold_notice.sh` tests stay as they are.)

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/hooks/test_workflow_security.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_deploy_hold_job.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Expected: FAIL — the new single-verb test (`envs` present), the hold-job shape test, the three hold-verb tests (`ci_entry: one command line only`, rc 1), the deploy-verb test and the db-image test.

- [ ] **Step 3: Rewrite the three SSH steps in `deploy.yml`**

`hold` job: in its leading comment, replace "so the check lives here, in the pushed commit's workflow." with "so the check is not the checkout's: v272 moved it into deploy/ci_entry.sh's `hold-status` verb, installed outside the checkout on the VM." Then the step's `with` and `env` become (keep the pinned `uses:` line from V272-18):

```yaml
        with:
          host: ${{ secrets.HETZNER_HOST }}
          username: ${{ secrets.HETZNER_USER }}
          key: ${{ secrets.HETZNER_SSH_KEY }}
          port: ${{ secrets.HETZNER_SSH_PORT || 22 }}
          capture_stdout: true
          # v272 (spec B4): the CI key's forced command (deploy/ci_entry.sh on the
          # VM) runs exactly one verb line; no envs/script_stop, which the action
          # would prepend as extra lines.
          script: hold-status
```

(The step's `env: APP_DIR: …` block is deleted.)

`cleanup` job's step `with` becomes:

```yaml
        with:
          host: ${{ secrets.HETZNER_HOST }}
          username: ${{ secrets.HETZNER_USER }}
          key: ${{ secrets.HETZNER_SSH_KEY }}
          port: ${{ secrets.HETZNER_SSH_PORT || 22 }}
          # v272: ci_entry.sh's `cleanup` verb -- docker system df, docker image
          # prune -af, docker system df, stopping at the first failure.
          script: cleanup
```

`deploy` job's step `with` becomes, and its whole `env:` block (with the `SWING_BOT_IMAGE` / `SWING_BOT_DB_IMAGE` / `APP_DIR` comments) is deleted:

```yaml
        with:
          host: ${{ secrets.HETZNER_HOST }}
          username: ${{ secrets.HETZNER_USER }}
          key: ${{ secrets.HETZNER_SSH_KEY }}
          port: ${{ secrets.HETZNER_SSH_PORT || 22 }}
          # v272 (spec B4): one verb line for the forced command. ci_entry.sh
          # matches both images against ^ghcr\.io/[a-z0-9/_-]+:[A-Za-z0-9._-]+$,
          # re-checks the v220 deploy hold, then runs deploy/deploy.sh with them
          # as SWING_BOT_IMAGE / SWING_BOT_DB_IMAGE. The bot image is the
          # immutable SHA tag this run tested, never :latest; the db image is the
          # PITR image (v116) deploy.sh pins in .env. APP_DIR is ci_entry.sh's
          # default /opt/swing-bot (hyphenated, as hetzner-setup.sh creates it);
          # the HETZNER_APP_DIR secret no longer reaches the VM.
          script: deploy ${{ needs.docker-build.outputs.image }}:${{ needs.docker-build.outputs.tag }} ${{ needs.db-image.outputs.image }}
```

In `scripts/ops/hold_notice.sh`, replace the header's "Run by the CI `hold` job on the VM (fetched from origin/main, because the" with "Run by deploy/ci_entry.sh's `hold-status` verb on the VM, i.e. the CI `hold` job (v272; fetched from origin/main, because the" — comment only, so `git diff` shows that one line.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/hooks/test_workflow_security.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_deploy_hold_job.py`
Run: `python scripts/dev/testrun.py file tests/dev/test_ci_db_image.py`
Run: `python scripts/dev/testrun.py file tests/hooks/test_ci_entry.py`
Expected: PASS (all four). Then `python -c "import yaml,sys; yaml.safe_load(open('.github/workflows/deploy.yml', encoding='utf-8')); print('yaml ok')"`.

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/deploy.yml scripts/ops/hold_notice.sh tests/dev/test_deploy_hold_job.py tests/dev/test_ci_db_image.py tests/hooks/test_workflow_security.py
git commit -m "ci(v272): SSH jobs send one ci_entry.sh verb each (V272-19b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 6: Identify the keys (read-only, standing permission)**

```bash
bash scripts/ops/ssh-hetzner.sh "whoami; sudo -n ssh-keygen -lf /home/deploy/.ssh/authorized_keys; sudo -n ssh-keygen -lf /home/deploy/.ssh/id_ed25519.pub"
```

Fingerprints and comments are public. Locally, fingerprint the public half of the key `scripts/ops/ssh-hetzner.sh` logs in with (it names a WSL key: `wsl ssh-keygen -lf <that key>.pub`). **Stop and ask the partner** if the bootstrap CI key (`id_ed25519.pub`, comment `swing-bot-ci`) is not in `authorized_keys`, or if its fingerprint equals the human key's (forcing it would lock the human out and remove the recovery path), or if the partner cannot confirm that GitHub's `HETZNER_SSH_KEY` is that key.

- [ ] **Step 7: Install and force (production change, `mirror-prod`, at the merge push)**

**Wait for the partner's explicit go-ahead**, run the `mirror-prod` skill, and do this immediately before the controller pushes the merge that carries this task (see the ordering trap above). The repo side is already mirrored: `deploy/ci_entry.sh` and `hetzner-setup.sh`'s ci-entry block are what gets installed.

```bash
S="<scratchpad>"
bash scripts/ops/ssh-hetzner.sh "sudo -n install -D -m 0755 /dev/stdin /usr/local/lib/swing-bot/ci_entry.sh" < deploy/ci_entry.sh
bash scripts/ops/ssh-hetzner.sh "sudo -n sha256sum /usr/local/lib/swing-bot/ci_entry.sh"
sha256sum deploy/ci_entry.sh
cat > "$S/ci_smoke.sh" <<'SMOKE'
E=/usr/local/lib/swing-bot/ci_entry.sh
SSH_ORIGINAL_COMMAND=hold-status "$E"; echo "hold-status rc=$?"
SSH_ORIGINAL_COMMAND='id' "$E"; echo "id rc=$?"
SSH_ORIGINAL_COMMAND='deploy ghcr.io/x:y $(id)' "$E"; echo "bad deploy rc=$?"
SMOKE
bash scripts/ops/ssh-hetzner.sh "bash -s" < "$S/ci_smoke.sh"
```

Expected: the two hashes match; `NOT_HELD` (or `HELD …` while a rollback hold exists) with `hold-status rc=0`, then `id rc=1` and `bad deploy rc=1`, each after a `ci_entry: …` line. Then force the CI key, keeping a backup:

```bash
{ sed -n '/^# >>> ci-entry functions/,/^# <<< ci-entry functions/p' deploy/hetzner-setup.sh
  cat <<'FORCE'
K=/home/deploy/.ssh/authorized_keys
cp -p "$K" "$K.bak-v272"
force_ci_key "$K" "$(cat /home/deploy/.ssh/id_ed25519.pub)"
ssh-keygen -lf "$K" > /dev/null && echo "authorized_keys parses"
grep -c '^command="/usr/local/lib/swing-bot/ci_entry.sh"' "$K"
FORCE
} | bash scripts/ops/ssh-hetzner.sh "sudo -n bash -s"
bash scripts/ops/ssh-hetzner.sh "echo human-key-ok"
```

Expected: `authorized_keys parses`, `1`, `human-key-ok`. If `sudo -n` is refused, the partner runs the same commands as root on the VM. If anything is off: `bash scripts/ops/ssh-hetzner.sh "sudo -n cp -p /home/deploy/.ssh/authorized_keys.bak-v272 /home/deploy/.ssh/authorized_keys"`.

- [ ] **Step 8: Verify through CI after the push**

After the controller pushes, watch the run (`gh run watch`): `hold` logs `NOT_HELD` and `held=false`, `cleanup` shows the two `docker system df` tables, `deploy` ends with deploy.sh's healthy-services output. Then the human path still works: `bash scripts/ops/ssh-hetzner.sh "docker ps --format '{{.Names}} {{.Status}}'"`. Rollback (spec "Blast radius and rollback", B4 row): restore `authorized_keys.bak-v272` as above **and** revert this task's `deploy.yml` commit together; one without the other leaves CI failing closed. Record the date, the CI run URL and the backup path in the merge's commit message body.

