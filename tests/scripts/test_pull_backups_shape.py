"""pull_backups.sh's step order and safety rules (v120 section 2). It needs the
VM, so this pins what an edit could silently break."""
import base64
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

from tests.scripts.conftest import _working_bash

SCRIPT = pathlib.Path(__file__).resolve().parents[2] / "scripts" / "ops" / "pull_backups.sh"


@pytest.fixture(scope="module")
def src():
    return SCRIPT.read_text(encoding="utf-8")


def test_house_rules(src):
    assert src.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in src
    assert "sed -i" not in src
    assert b"\r" not in SCRIPT.read_bytes()


def test_only_the_wrapper_reaches_the_vm(src):
    assert 'SSH_HETZNER="${SSH_HETZNER:-' in src
    assert 'bash "$SSH_HETZNER"' in src
    assert not re.search(r"(^|[\s;|&(])(ssh|scp)\s", src, re.M)
    assert "bash -s" in src


def test_remote_args_are_plain_not_inline_substitutions(src):
    assert "bash -s -- " in src
    for line in src.splitlines():
        if "bash -s" in line and "SSH_HETZNER" in line:
            assert "$(" not in line, line


def test_outbox_cleanup_runs_from_a_trap(src):
    assert re.search(r"trap\s+\S+\s+EXIT", src)
    body = src[src.index("cleanup_outbox() {"):]
    body = body[:body.index("\n}")]
    assert "clean" in body
    assert re.search(r'rm -rf "?backups/outbox/', src)


def test_verify_precedes_extraction_and_the_good_pull_write(src):
    verify = src.index('backup_manifest.py verify "$pull_dir"')
    assert verify < src.index('xf "$pull_dir/market_data.tar"')
    assert verify < src.index('> "$B/LAST_GOOD_PULL"')


def _func(src, name):
    body = src[src.index(name + "() {"):]
    return body[:body.index(chr(10) + "}")]


def test_verify_fail_branch_marks_failed_without_touching_the_good_pull(src):
    branch = src[src.index('if ! python scripts/ops/backup_manifest.py verify "$pull_dir"'):]
    branch = branch[:branch.index("exit 1")]
    assert "mark_pull_failed" in branch
    assert "market_data.tar" not in branch
    assert "LAST_GOOD_PULL" not in branch


def test_mark_pull_failed_writes_last_pull_before_the_rename(src):
    body = _func(src, "mark_pull_failed")
    assert body.index("> \"$B/LAST_PULL\"") < body.index("mv ")
    assert "FAIL pulls/$STAMP.FAILED" in body
    assert "LAST_GOOD_PULL" not in body


def test_exit_trap_marks_an_unfinished_pull_failed(src):
    body = _func(src, "cleanup_outbox")
    assert body.index("remote clean") < body.index("mark_pull_failed")
    assert "PULL_OK" in body
    assert "-d" in body
    assert "LAST_GOOD_PULL" not in body
    assert 'exit "$rc"' in body


def test_tar_exit_one_is_tolerated_and_others_are_not(src):
    assert "|| tar_rc=$?" in src
    assert re.search(r'\[ "\$tar_rc" -le 1 \]', src)
    assert "tolerated" in src


def test_empty_argument_guards_on_destructive_remote_modes(src):
    for mode in ("stream)", "clean)", "stream-stable)"):
        block = src[src.index("  " + mode):]
        block = block[:block.index(";;")]
        assert '[ -n "$ARG" ] || exit 2' in block, mode


def test_stage_calls_do_not_read_the_script_from_stdin(src):
    assert "./scripts/ops/backup_db.sh)\"" not in src
    assert "./scripts/ops/backup_db.sh --source pull </dev/null" in src
    assert "docker compose exec -T db psql" in src
    assert re.search(r"SHOW server_version'[^\n]*</dev/null", src)


def test_partial_hint_names_the_manual_cleanup(src):
    assert src.count("delete the .partial by hand") >= 2


@pytest.mark.parametrize(("first", "then"), [
    pytest.param('> "$B/LAST_GOOD_PULL"', 'backup_manifest.py prune "$B" --keep 10',
                 id="prune_comes_after_the_good_pull_write"),
    pytest.param('> "$B/LAST_GOOD_PULL"', "PULL_OK=1", id="pull_ok_is_set_only_after_the_good_pull_write"),
])
def test_order(src, first, then):
    """Merged (v268) from test_prune_comes_after_the_good_pull_write and
    test_pull_ok_is_set_only_after_the_good_pull_write."""
    assert src.index(first) < src.index(then)


def test_no_rm_touches_the_mirror_or_stable_folders(src):
    rm_lines = [ln for ln in src.splitlines() if re.search(r"\brm\b", ln) and not ln.lstrip().startswith("#")]
    assert rm_lines
    for ln in rm_lines:
        assert "backups/market_data" not in ln, ln
        assert "backups/stable" not in ln, ln


def test_market_data_tar_is_kept_for_later_verify(src):
    assert not re.search(r"\brm\b[^\n]*market_data\.tar", src)


def test_stable_mode_refuses_existing_and_writes_no_last_files(src):
    stable = src[src.index("pull_stable() {"):]
    stable = stable[:stable.index("\n}")]
    assert "refusing" in stable
    assert "LAST_" not in stable
    assert "mv " in stable and ".partial" in stable
    assert stable.index("backup_manifest.py verify") < stable.index("mv ")


def test_row_counts_come_from_the_dump(src):
    assert "count-dump" in src
    assert "--row-counts" in src
    assert "SHOW server_version" in src


def _bash():
    import shutil
    return shutil.which("bash")


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_stream_is_recorded_as_a_failed_pull(tmp_path):
    """Fake VM wrapper: stage succeeds, stream sends half a tar then fails."""
    import subprocess
    root = tmp_path / "repo"
    (root / "scripts" / "ops").mkdir(parents=True)
    for n in ("pull_backups.sh", "backup_manifest.py"):
        (root / "scripts" / "ops" / n).write_bytes((SCRIPT.parent / n).read_bytes())
    shim = tmp_path / "shim.sh"
    shim_lines = [
        "cat >/dev/null",
        'case "$1" in',
        # $1 is "bash -s -- stream <STAMP> <SINCE>": the 5th word is the stamp.
        '  *"stream "*) set -- $1; d="$(mktemp -d)"; mkdir "$d/$5"; echo hi > "$d/$5/f"; '
        'tar czf - -C "$d" "$5" | base64 -w0; exit 1 ;;',
        "  *) exit 0 ;;",
        "esac",
    ]
    shim.write_text(chr(10).join(shim_lines) + chr(10), encoding="utf-8", newline=chr(10))
    env = {**__import__("os").environ, "SSH_HETZNER": shim.as_posix()}
    r = subprocess.run([_bash(), (root / "scripts/ops/pull_backups.sh").as_posix()],
                       cwd=root, env=env, capture_output=True, text=True)
    assert r.returncode != 0, r.stdout + r.stderr
    last = (root / "backups" / "LAST_PULL").read_text(encoding="utf-8")
    assert " FAIL pulls/" in last and last.strip().endswith(".FAILED")
    assert not (root / "backups" / "LAST_GOOD_PULL").exists()
    names = [p.name for p in (root / "backups" / "pulls").iterdir()]
    assert all(n.endswith(".FAILED") for n in names), names


# ---- v120 final-review fixes -------------------------------------------------

def _remote(src):
    return src[src.index("<<'REMOTE_EOF'"):src.index(chr(10) + "REMOTE_EOF" + chr(10))]


GIT_CMD = re.compile(r"(?<![\w./-])git\s+(rev-parse|checkout|status|log|diff|fetch|reset|describe|pull|clone)\b")


def bare_git_lines(text):
    """Lines that run git without the `runuser -u deploy -- ` prefix (comments excluded)."""
    bad = []
    for ln in text.splitlines():
        if ln.lstrip().startswith("#"):
            continue
        for m in GIT_CMD.finditer(ln):
            if not ln[:m.start()].endswith("runuser -u deploy -- "):
                bad.append(ln)
    return bad


def test_vm_side_git_runs_as_the_deploy_user(src):
    remote = _remote(src)
    assert "runuser -u deploy -- git rev-parse HEAD" in remote
    assert bare_git_lines(remote) == []
    sha = remote.index("runuser -u deploy -- git rev-parse HEAD")
    assert remote[sha:sha + 400].count('[ -n "$') >= 1
    assert sha < remote.index("backup_manifest.py build")
    assert "--git-sha " in remote


def test_empty_git_sha_fails_before_the_manifest_is_built(src):
    remote = _remote(src)
    guard = remote.index('[ -n "$GIT_SHA" ]')
    assert guard < remote.index("backup_manifest.py build")
    assert "--git-sha \"$GIT_SHA\"" in remote


def test_backups_dir_resolves_the_main_worktree(src):
    assert 'MAIN_ROOT="$(dirname "$(git rev-parse --path-format=absolute --git-common-dir' in src
    assert 'B="${SWINGBOT_BACKUPS_DIR:-$MAIN_ROOT/backups}"' in src
    assert "B=backups" not in src
    # every local path under backups goes through $B
    local = chr(10).join(ln for ln in src[src.index("iso_now() {"):].splitlines()
                         if not ln.lstrip().startswith("#"))
    assert not re.search(r"(^|[\s>\"'])backups/(pulls|LAST_|market_data|stable)", local, re.M)


def test_trap_acts_only_on_a_started_unfinished_pull(src):
    body = _func(src, "cleanup_outbox")
    assert 'PULL_STARTED' in body
    assert re.search(r'"\$PULL_STARTED" = 1', body)
    assert src.index("PULL_STARTED=0") < src.index("cleanup_outbox() {")
    pull = _func(src, "pull_normal")
    assert pull.index("PULL_STARTED=1") < pull.index("remote stage")
    assert "PULL_STARTED=1" not in _func(src, "pull_stable")


def test_normal_pull_refuses_an_existing_stamp_before_staging(src):
    pull = _func(src, "pull_normal")
    refuse = pull.index('[ -e "$pull_dir" ] || [ -e "$pull_dir.FAILED" ]')
    assert refuse < pull.index("PULL_STARTED=1") < pull.index("remote stage")
    assert refuse < pull.index("OUTBOX_DIRTY=1")
    assert "exit 2" in pull[refuse:pull.index("PULL_STARTED=1")]


def test_mark_pull_failed_prints_the_fail_line_and_skips_a_second_copy(src):
    body = _func(src, "mark_pull_failed")
    assert "pull_backups: FAIL" in body and '.FAILED" >&2' in body
    assert '[ -e "$d.FAILED" ]' in body
    assert body.index('[ -e "$d.FAILED" ]') < body.index("cp -r")
    trap = _func(src, "cleanup_outbox")
    assert 'mark_pull_failed "' in trap


def test_find_selects_by_ctime_and_stage_sweeps_stale_outbox(src):
    remote = _remote(src)
    assert "-newerct" in remote and "-newermt" not in remote
    sweep = 'find backups/outbox -mindepth 1 -maxdepth 1 -mmin +120 -exec rm -rf {} +'
    assert sweep in remote
    assert remote.index(sweep) < remote.index("mkdir -p backups/outbox")
    assert "[ -d backups/outbox ]" in remote[remote.index(sweep) - 80:remote.index(sweep)]


def test_market_report_uses_the_manifest_helper(src):
    assert "backup_manifest.py report-market" in src
    assert "absent locally" in src or "report-market" in src


def test_stable_final_move_has_a_copy_fallback_that_verifies_and_never_removes(src):
    stable = _func(src, "pull_stable")
    tail = stable[stable.index('if ! mv "$dest.partial" "$dest"'):]
    assert 'cp -r "$dest.partial/." "$dest/"' in tail
    assert tail.index("cp -r") < tail.index('backup_manifest.py verify "$dest"')
    assert not re.search(r"\brm\b", stable)
    assert "delete the .partial by hand" in tail


def _run_script(tmp_path, args, stamp, shim_body):
    import os
    import subprocess
    root = tmp_path / "repo"
    (root / "scripts" / "ops").mkdir(parents=True, exist_ok=True)
    for n in ("pull_backups.sh", "backup_manifest.py"):
        (root / "scripts" / "ops" / n).write_bytes((SCRIPT.parent / n).read_bytes())
    shim = tmp_path / "shim.sh"
    shim.write_text(chr(10).join(shim_body) + chr(10), encoding="utf-8", newline=chr(10))
    env = {**os.environ, "SSH_HETZNER": shim.as_posix(), "PULL_STAMP": stamp,
           "SWINGBOT_BACKUPS_DIR": (root / "backups").as_posix()}
    return root, subprocess.run([_bash(), (root / "scripts/ops/pull_backups.sh").as_posix(), *args],
                                cwd=root, env=env, capture_output=True, text=True)


def _good_folder(tmp_path, stamp):
    good = tmp_path / "repo" / "backups" / "pulls" / stamp
    good.mkdir(parents=True)
    (good / "keep.txt").write_text("good", encoding="utf-8")
    (good.parent.parent / "LAST_GOOD_PULL").write_text("T pulls/" + stamp + " 1", encoding="utf-8")
    return good


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_stable_run_never_touches_a_good_pull_of_the_same_minute(tmp_path):
    stamp = "2026-10-01T18-04Z"
    good = _good_folder(tmp_path, stamp)
    _, r = _run_script(tmp_path, ["--stable", "stable-2026-10-01"], stamp, ["cat >/dev/null", "exit 1"])
    assert r.returncode != 0
    assert (good / "keep.txt").read_text(encoding="utf-8") == "good"
    assert not good.with_name(stamp + ".FAILED").exists()
    assert not (good.parent.parent / "LAST_PULL").exists()
    assert (good.parent.parent / "LAST_GOOD_PULL").read_text(encoding="utf-8").startswith("T pulls/")


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_same_minute_normal_rerun_is_refused_untouched(tmp_path):
    stamp = "2026-10-01T18-04Z"
    good = _good_folder(tmp_path, stamp)
    called = tmp_path / "shim-called"
    _, r = _run_script(tmp_path, [], stamp,
                       ["cat >/dev/null", "echo x > " + called.as_posix(), "exit 1"])
    assert r.returncode == 2, r.stdout + r.stderr
    assert "already exists" in r.stderr
    assert not called.exists()
    assert (good / "keep.txt").read_text(encoding="utf-8") == "good"
    assert not good.with_name(stamp + ".FAILED").exists()
    assert not (good.parent.parent / "LAST_PULL").exists()


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_normal_pull_prints_the_fail_line(tmp_path):
    stamp = "2026-10-01T18-05Z"
    # the shim lets stage pass and sends a short tar from stream, then fails
    body = ["cat >/dev/null", 'case "$1" in',
            '  *"stream "*) set -- $1; d="$(mktemp -d)"; mkdir "$d/$5"; echo hi > "$d/$5/f"; '
            'tar czf - -C "$d" "$5" | base64 -w0; exit 1 ;;',
            "  *) exit 0 ;;", "esac"]
    root, r = _run_script(tmp_path, [], stamp, body)
    assert r.returncode != 0
    assert "pull_backups: FAIL" in r.stderr and "pulls/" + stamp + ".FAILED" in r.stderr
    assert (root / "backups" / "pulls" / (stamp + ".FAILED")).is_dir()


def _complete_pull_shim():
    return [
        "cat >/dev/null",
        'case "$1" in',
        # $1 is "bash -s -- stream <STAMP> <SINCE>": the 5th word is the stamp.
        '  *"stream "*) set -- $1; d="$(mktemp -d)"; o="$d/$5"; mkdir -p "$o" "$d/md/daily"; '
        'echo hello > "$d/md/daily/A.csv"; '
        'gzip -c "$d/md/daily/A.csv" > "$o/db.sql.gz"; echo T=x > "$o/env"; echo "{}" > "$o/deploys.jsonl"; '
        'tar -C "$d/md" -cf "$o/market_data.tar" daily; '
        'printf "6\tdaily/A.csv\n" > "$d/mf.tsv"; '
        '"$PY" "$ROOT/scripts/ops/backup_manifest.py" build "$o" --vm-epoch 1790000000 '
        '--market-files "$d/mf.tsv" >/dev/null; '
        'tar czf - -C "$d" "$5" | base64 -w0; exit 0 ;;',
        "  *) exit 0 ;;",
        "esac",
    ]


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_a_complete_pull_with_an_absolute_drive_path_passes(tmp_path):
    """The absolute SWINGBOT_BACKUPS_DIR (E:/... on Windows) must survive every tar call."""
    import os
    import subprocess
    import sys
    stamp = "2026-10-01T18-06Z"
    root = tmp_path / "repo"
    (root / "scripts" / "ops").mkdir(parents=True)
    for n in ("pull_backups.sh", "backup_manifest.py"):
        (root / "scripts" / "ops" / n).write_bytes((SCRIPT.parent / n).read_bytes())
    shim = tmp_path / "shim.sh"
    shim.write_text(chr(10).join(_complete_pull_shim()) + chr(10), encoding="utf-8", newline=chr(10))
    backups = tmp_path / "off vm" / "backups"
    env = {**os.environ, "SSH_HETZNER": shim.as_posix(), "PULL_STAMP": stamp, "PY": sys.executable.replace(chr(92), "/"),
           "ROOT": root.as_posix(), "SWINGBOT_BACKUPS_DIR": backups.as_posix()}
    r = subprocess.run([_bash(), (root / "scripts/ops/pull_backups.sh").as_posix()],
                       cwd=root, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert (backups / "LAST_GOOD_PULL").read_text(encoding="utf-8").split()[1] == "pulls/" + stamp
    assert (backups / "market_data" / "daily" / "A.csv").read_text(encoding="utf-8").strip() == "hello"
    assert (backups / "pulls" / stamp / "market_data.tar").is_file()
    assert not list((backups / "pulls").glob("*.FAILED"))


def test_every_local_tar_archive_read_forces_local(src):
    for ln in src.splitlines():
        if ln.lstrip().startswith("#") or "tar " not in ln:
            continue
        if re.search(r"tar [^|]*-?[tx]f ", ln) and "xzf -" not in ln:
            assert "--force-local" in ln, ln
    assert "--force-local" in src


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_stage_failure_writes_fail_nothing_pulled(tmp_path):
    stamp = "2026-10-01T18-07Z"
    good = tmp_path / "repo" / "backups"
    good.mkdir(parents=True)
    (good / "LAST_GOOD_PULL").write_text("T pulls/old 1", encoding="utf-8")
    root, r = _run_script(tmp_path, [], stamp, ["cat >/dev/null", "exit 1"])
    assert r.returncode != 0
    assert "pull_backups: FAIL status" in r.stderr and "(nothing pulled)" in r.stderr
    last = (root / "backups" / "LAST_PULL").read_text(encoding="utf-8")
    assert " FAIL nothing-pulled" in last
    assert (root / "backups" / "LAST_GOOD_PULL").read_text(encoding="utf-8") == "T pulls/old 1"


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_refused_and_stable_runs_never_write_nothing_pulled(tmp_path):
    stamp = "2026-10-01T18-08Z"
    _good_folder(tmp_path, stamp)
    root, r = _run_script(tmp_path, [], stamp, ["cat >/dev/null", "exit 1"])
    assert r.returncode == 2
    assert not (root / "backups" / "LAST_PULL").exists()
    root, r = _run_script(tmp_path, ["--stable", "stable-2026-10-01"], stamp, ["cat >/dev/null", "exit 1"])
    assert not (root / "backups" / "LAST_PULL").exists()


# ---- v265: the pull tells the VM ---------------------------------------------

ISO = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"

def _log_line():
    return "printf '%s\\n' \"$1\" >> \"$CALLS\""

def _marking_shim(mark_rc=0, stream_ok=True):
    """The complete-pull shim plus: every command line is appended to $CALLS
    and `mark` exits mark_rc. stream_ok=False: stream sends a short tar, fails."""
    head = ["cat >/dev/null", _log_line(), 'case "$1" in', f'  *"mark "*) exit {mark_rc} ;;']
    if stream_ok:
        return head + _complete_pull_shim()[2:]
    return head + ['  *"stream "*) set -- $1; d="$(mktemp -d)"; mkdir "$d/$5"; echo hi > "$d/$5/f"; '
                   'tar czf - -C "$d" "$5" | base64 -w0; exit 1 ;;', "  *) exit 0 ;;", "esac"]

def _run_pull(base, stamp, shim_body, args=(), bash_env=None, env=None):
    """Run the real script from a copied repo under base; returns
    (backups dir, completed process, logged wrapper command lines)."""
    root = base / "repo"
    (root / "scripts" / "ops").mkdir(parents=True, exist_ok=True)
    for n in ("pull_backups.sh", "backup_manifest.py"):
        (root / "scripts" / "ops" / n).write_bytes((SCRIPT.parent / n).read_bytes())
    shim = base / "shim.sh"
    shim.write_text(chr(10).join(shim_body) + chr(10), encoding="utf-8", newline=chr(10))
    calls = base / "calls.log"
    backups = root / "backups"
    extra = env or {}
    env = {**os.environ, "SSH_HETZNER": shim.as_posix(), "PULL_STAMP": stamp,
           "PY": sys.executable.replace(chr(92), "/"), "ROOT": root.as_posix(),
           "CALLS": calls.as_posix(), "SWINGBOT_BACKUPS_DIR": backups.as_posix(), **extra}
    if bash_env:    # sourced by the script's bash first; a function there beats PATH
        env["BASH_ENV"] = bash_env
    r = subprocess.run([_bash(), (root / "scripts/ops/pull_backups.sh").as_posix(), *args],
                       cwd=root, env=env, capture_output=True, text=True, timeout=120)
    lines = calls.read_text(encoding="utf-8").splitlines() if calls.exists() else []
    return backups, r, lines

def _marks(lines):
    return [ln.split("bash -s -- ", 1)[1] for ln in lines if "bash -s -- mark " in ln]

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_good_pull_marks_the_vm_and_exits_zero(tmp_path):
    stamp = "2026-12-06T09-00Z"
    backups, r, lines = _run_pull(tmp_path, stamp, _marking_shim())
    assert r.returncode == 0, r.stdout + r.stderr
    marks = _marks(lines)
    assert len(marks) == 1, lines
    mode, verdict, size, sha = marks[0].split()
    assert (mode, verdict) == ("mark", "ok")
    manifest = backups / "pulls" / stamp / "manifest.json"
    assert sha == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert int(size) > 0 and f"bytes={size} " in r.stdout
    assert "WARNING" not in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_marker_write_never_changes_the_exit_code(tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    _, r, _ = _run_pull(good, "2026-12-06T09-01Z", _marking_shim(mark_rc=1))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert "pull_backups: WARNING could not record the pull on the VM" in r.stderr
    _, r, lines = _run_pull(bad, "2026-12-06T09-02Z", _marking_shim(mark_rc=1, stream_ok=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stream:rc=1"]
    assert "pull_backups: WARNING could not record the failure on the VM" in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_failed_pull_marks_the_vm_with_its_step(tmp_path):
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-03Z", _marking_shim(stream_ok=False))
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stream:rc=1"]
    assert "WARNING" not in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_stage_failure_marks_the_vm_with_the_stage_step(tmp_path):
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-04Z", ["cat >/dev/null", _log_line(), "exit 1"])
    assert r.returncode == 1, r.stdout + r.stderr
    assert _marks(lines) == ["mark fail stage:rc=1"]
    assert "(nothing pulled)" in r.stderr

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_refused_and_stable_runs_never_mark_the_vm(tmp_path):
    stamp = "2026-12-06T09-05Z"
    _good_folder(tmp_path, stamp)
    body = ["cat >/dev/null", _log_line(), "exit 1"]
    _, r, lines = _run_pull(tmp_path, stamp, body)
    assert r.returncode == 2 and lines == []
    _, r, lines = _run_pull(tmp_path, stamp, body, ["--stable", "stable-2026-12-01"])
    assert r.returncode != 0 and _marks(lines) == []

def test_marker_writes_are_guarded_and_run_before_the_exit(src):
    trap = _func(src, "cleanup_outbox")
    assert trap.index('mark_vm "$rc"') < trap.index('exit "$rc"')
    body = _func(src, "mark_vm")
    assert '[ "$PULL_STARTED" = 1 ] || return 0' in body
    calls = [ln for ln in body.splitlines() if "remote mark" in ln]
    assert len(calls) == 2
    assert all('|| echo "pull_backups: WARNING' in ln for ln in calls), calls
    pull = _func(src, "pull_normal")
    assert pull.index("PULL_FAIL_REASON=stage") < pull.index("remote stage")
    assert pull.index("PULL_FAIL_REASON=verify") < pull.index("backup_manifest.py verify")
    assert pull.index("backup_manifest.py verify") < pull.index("PULL_MANIFEST_SHA=")

def _remote_body(src, vm):
    body = _remote(src).split(chr(10), 1)[1]
    assert body.count("cd /opt/swing-bot") == 1
    return body.replace("cd /opt/swing-bot", 'cd "' + vm.as_posix() + '"')

@pytest.fixture
def vm(tmp_path):
    root = tmp_path / "vm"
    (root / "scripts" / "ops").mkdir(parents=True)
    (root / "backups").mkdir()
    helper = SCRIPT.parent / "write_status.sh"
    (root / "scripts" / "ops" / "write_status.sh").write_bytes(helper.read_bytes())
    return root

def _vm_run(src, vm, *args):
    """Run the REMOTE heredoc as the VM would, rooted at vm. Bytes in, so no
    CRLF translation reaches bash on Windows."""
    bash = _working_bash(vm)
    if bash is None:
        pytest.skip("no bash that can see host paths")
    env = {**os.environ}
    env.pop("SWINGBOT_STATUS_DIR", None)
    r = subprocess.run([bash, "-s", "--", *args], input=_remote_body(src, vm).encode("utf-8"),
                       env=env, capture_output=True, timeout=60)
    return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")

def test_vm_mark_ok_writes_the_marker_and_the_pc_pull_status(src, vm):
    sha = "ab" * 32
    rc, _, err = _vm_run(src, vm, "mark", "ok", "4096", sha)
    assert rc == 0, err
    marker = (vm / "backups" / "LAST_PC_PULL").read_text(encoding="utf-8")
    assert re.fullmatch(ISO + " 4096 " + sha + "\n", marker), marker
    status = json.loads((vm / "backups" / "status" / "pc_pull.json").read_text(encoding="utf-8"))
    assert (status["job"], status["outcome"], status["detail"]) == ("pc_pull", "ok", "4096 " + sha)
    assert not (vm / "backups" / "LAST_PC_PULL_FAILED").exists()
    assert not list((vm / "backups").glob(".LAST_PC_PULL*"))

def test_vm_mark_fail_writes_only_the_failed_marker(src, vm):
    rc, _, err = _vm_run(src, vm, "mark", "fail", "stream:rc=1")
    assert rc == 0, err
    marker = (vm / "backups" / "LAST_PC_PULL_FAILED").read_text(encoding="utf-8")
    assert re.fullmatch(ISO + " stream:rc=1\n", marker), marker
    assert not (vm / "backups" / "LAST_PC_PULL").exists()
    assert not (vm / "backups" / "status").exists()

@pytest.mark.parametrize("args", [("mark",), ("mark", "maybe"), ("mark", "ok", "12x", "ab" * 32),
                                  ("mark", "ok", "1", "xyz"), ("mark", "fail"), ("mark", "fail", "a;b")])
def test_vm_mark_rejects_bad_arguments_and_writes_nothing(src, vm, args):
    rc, _, _ = _vm_run(src, vm, *args)
    assert rc == 2
    assert list((vm / "backups").iterdir()) == []

# ---- v265: the legacy archive, once ------------------------------------------

LEGACY = "legacy-data-2026-12.tar.gz"
LEGACY_BYTES = b"legacy archive bytes\n"

def _sha(data):
    return hashlib.sha256(data).hexdigest()

def _legacy_shim(sum_line, payload=LEGACY_BYTES):
    """Complete pull + logging; legacy-sum prints sum_line (nothing when empty),
    legacy-stream sends payload as base64."""
    data = base64.b64encode(payload).decode("ascii")
    listing = f'echo "{sum_line}"; ' if sum_line else ""
    head = ["cat >/dev/null", _log_line(), 'case "$1" in',
            f'  *"legacy-sum"*) {listing}exit 0 ;;',
            f'  *"legacy-stream "*) printf "%s" "{data}"; exit 0 ;;']
    return head + _complete_pull_shim()[2:]

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_archive_is_pulled_once_outside_the_rotation(tmp_path):
    sha = _sha(LEGACY_BYTES)
    backups, r, lines = _run_pull(tmp_path, "2026-12-06T09-10Z", _legacy_shim(f"{sha} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (backups / "legacy" / LEGACY).read_bytes() == LEGACY_BYTES
    assert (backups / "legacy" / (LEGACY + ".sha256")).read_text(encoding="utf-8") == sha + "\n"
    assert f"pull_backups: legacy: stored {LEGACY}" in r.stdout
    assert sum("legacy-stream " in ln for ln in lines) == 1
    assert not list((backups / "pulls").glob("*legacy*"))
    assert _marks(lines)[0].startswith("mark ok ")

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_archive_is_skipped_when_its_hash_is_held(tmp_path):
    sha = _sha(LEGACY_BYTES)
    legacy = tmp_path / "repo" / "backups" / "legacy"
    legacy.mkdir(parents=True)
    (legacy / LEGACY).write_bytes(LEGACY_BYTES)
    (legacy / (LEGACY + ".sha256")).write_text(sha + "\n", encoding="utf-8", newline="\n")
    _, r, lines = _run_pull(tmp_path, "2026-12-06T09-11Z", _legacy_shim(f"{sha} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"pull_backups: legacy: {LEGACY} already held" in r.stdout
    assert not any("legacy-stream " in ln for ln in lines)
    assert (legacy / LEGACY).read_bytes() == LEGACY_BYTES

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_legacy_hash_mismatch_keeps_the_partial_and_the_pass(tmp_path):
    backups, r, lines = _run_pull(tmp_path, "2026-12-06T09-12Z", _legacy_shim(f"{'0' * 64} {LEGACY}"))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert "pull_backups: WARNING legacy:" in r.stderr and "hash mismatch" in r.stderr
    assert not (backups / "legacy" / LEGACY).exists()
    assert (backups / "legacy" / (LEGACY + ".partial")).read_bytes() == LEGACY_BYTES
    assert _marks(lines)[0].startswith("mark ok ")

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_a_failing_hash_tool_on_the_legacy_archive_is_a_warning_not_a_failed_pull(tmp_path):
    # sha256sum fails only for the legacy bytes; the manifest hash still goes through the real tool
    shim = tmp_path / "env.sh"
    shim.write_text(
        'sha256sum() { local t; t="$(mktemp)"; cat > "$t"; '
        'if grep -q "legacy archive bytes" "$t"; then rm -f "$t"; return 1; fi; '
        'command sha256sum < "$t"; local rc=$?; rm -f "$t"; return $rc; }\n',
        encoding="utf-8", newline="\n")
    sha = _sha(LEGACY_BYTES)
    backups, r, lines = _run_pull(tmp_path, "2026-12-06T09-14Z", _legacy_shim(f"{sha} {LEGACY}"),
                                  bash_env=shim.as_posix())
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: PASS" in r.stdout
    assert "pull_backups: WARNING legacy:" in r.stderr and "hash mismatch" in r.stderr
    assert not (backups / "legacy" / LEGACY).exists()
    assert _marks(lines)[0].startswith("mark ok ") and not any("LAST_PC_PULL_FAILED" in ln for ln in lines)

@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_no_legacy_archive_on_the_vm_is_a_quiet_no_op(tmp_path):
    backups, r, _ = _run_pull(tmp_path, "2026-12-06T09-13Z", _legacy_shim(""))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "pull_backups: legacy: none on VM" in r.stdout
    assert not (backups / "legacy").exists()
    assert "WARNING" not in r.stderr

def test_legacy_pull_follows_a_passed_normal_pull_and_never_fails_it(src):
    tail = src[src.index('if [ "${1:-}" = "--stable" ]'):]
    assert tail.index("pull_normal") < tail.index("pull_legacy")
    assert "pull_legacy" not in _func(src, "pull_stable")
    body = _func(src, "pull_legacy")
    assert '"$B/legacy' in body and "pulls/" not in body
    assert "exit" not in body
    assert not re.search(r"\brm\b", body)
    assert body.index("already held") < body.index("remote legacy-stream")
    assert body.index("remote legacy-stream") < body.index('mv -f "$dest.partial" "$dest"')

def test_vm_legacy_sum_lists_each_archive_or_nothing(src, vm):
    assert _vm_run(src, vm, "legacy-sum")[:2] == (0, "")
    (vm / "backups" / "legacy").mkdir()
    assert _vm_run(src, vm, "legacy-sum")[:2] == (0, "")
    (vm / "backups" / "legacy" / LEGACY).write_bytes(LEGACY_BYTES)
    (vm / "backups" / "legacy" / "notes.txt").write_text("x", encoding="utf-8")
    rc, out, err = _vm_run(src, vm, "legacy-sum")
    assert rc == 0, err
    assert out == f"{_sha(LEGACY_BYTES)} {LEGACY}\n"

def test_vm_legacy_stream_sends_the_archive_and_refuses_bad_names(src, vm):
    (vm / "backups" / "legacy").mkdir()
    (vm / "backups" / "legacy" / LEGACY).write_bytes(LEGACY_BYTES)
    rc, out, err = _vm_run(src, vm, "legacy-stream", LEGACY)
    assert rc == 0, err
    assert base64.b64decode(out) == LEGACY_BYTES
    assert _vm_run(src, vm, "legacy-stream")[0] == 2
    for bad in ("../env.tar.gz", "notes.txt", "missing.tar.gz"):
        assert _vm_run(src, vm, "legacy-stream", bad)[0] == 2, bad


# ---- v265 panel follow-up: stage idempotent, one pull at a time, unfinished pulls ----

def test_stage_clears_a_leftover_outbox_folder_of_the_same_stamp(src):
    assert re.search(r'rm -rf "\$OUT"\n\s+mkdir "\$OUT"', src)


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_a_second_pull_is_refused_while_the_lock_is_held(tmp_path):
    backups = tmp_path / "repo" / "backups"
    (backups / ".pull.lock").mkdir(parents=True)
    backups, r, lines = _run_pull(tmp_path, "2026-12-15T10-40Z", ["cat >/dev/null", "exit 1"])
    assert r.returncode == 2, r.stdout + r.stderr
    assert "another pull is running" in r.stderr
    assert (backups / ".pull.lock").is_dir()          # not ours: left alone
    assert not (backups / "LAST_PULL").exists()
    assert _marks(lines) == []


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_the_scheduled_task_refusal_exits_zero_and_changes_nothing(tmp_path):
    backups = tmp_path / "repo" / "backups"
    (backups / ".pull.lock").mkdir(parents=True)
    env = {"PULL_REFUSE_RC": "0"}
    backups, r, lines = _run_pull(tmp_path, "2026-12-15T10-42Z", ["cat >/dev/null", "exit 1"], env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "another pull is running" in r.stderr and "pid " in r.stderr
    assert (backups / ".pull.lock").is_dir()
    assert _marks(lines) == []


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_a_run_logs_start_and_finish_with_its_pid(tmp_path):
    backups, r, _ = _run_pull(tmp_path, "2026-12-15T10-43Z", ["cat >/dev/null", "exit 1"])
    start = re.search(r"pull_backups: start pid=(\d+) stamp=2026-12-15T10-43Z", r.stdout)
    assert start, r.stdout + r.stderr
    assert f"pull_backups: finish pid={start.group(1)} rc=" in r.stdout


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_the_lock_is_released_after_a_pull_and_a_stale_one_is_taken_over(tmp_path):
    backups = tmp_path / "repo" / "backups"
    lock = backups / ".pull.lock"
    lock.mkdir(parents=True)
    old = 1_700_000_000
    os.utime(lock, (old, old))                        # years old: a killed run's leftover
    backups, r, _ = _run_pull(tmp_path, "2026-12-15T10-41Z", ["cat >/dev/null", "exit 1"])
    assert "another pull is running" not in r.stderr
    assert not lock.exists()                          # released by the exit trap


@pytest.mark.skipif(_bash() is None, reason="needs bash")
def test_an_unfinished_pull_newer_than_the_last_good_one_is_marked_failed(tmp_path):
    backups = tmp_path / "repo" / "backups"
    for name in ("2026-12-14T09-00Z", "2026-12-15T09-00Z"):
        (backups / "pulls" / name).mkdir(parents=True)
    (backups / "LAST_GOOD_PULL").write_text("T pulls/2026-12-14T09-00Z 1", encoding="utf-8")
    backups, r, _ = _run_pull(tmp_path, "2026-12-15T10-42Z", ["cat >/dev/null", "exit 1"])
    assert (backups / "pulls" / "2026-12-14T09-00Z").is_dir()           # the good one stays
    assert (backups / "pulls" / "2026-12-15T09-00Z.FAILED").is_dir()    # killed run's folder
    assert not (backups / "pulls" / "2026-12-15T09-00Z").exists()
