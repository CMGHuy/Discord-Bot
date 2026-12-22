"""v276 V276-44: the capacity sampler (spec § Capacity gate) -- read-only, one
line a minute, resumable."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("capacity_sample",
                                               ROOT / "scripts/ops/capacity_sample.py")
cs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cs)

T = datetime(2026, 12, 21, 14, 41, 20, tzinfo=timezone.utc)
BUNDLE = """@@meminfo
MemAvailable:    1187340 kB
SwapTotal:       2097148 kB
SwapFree:        2045948 kB
@@vmstat
procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----
 r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st
 1  0  51200 210000  90000 900000    3    1    20    40  300  500 20  5 74  1  0
 2  0  51200 209000  90000 900100   10    0     0    12  310  520 55  6 39  0  0
 1  0  51200 208000  90000 900200   20    4     0     8  290  480 50  5 45  0  0
 1  0  51200 208500  90000 900300    0    0     0     4  280  470 48  4 48  0  0
 1  0  51200 208700  90000 900400   30    0     0     0  285  475 47  4 49  0  0
@@stats
swing-bot|99.53%|712.3MiB / 3.725GiB
swing-db|12.10%|1.2GiB / 3.725GiB
alert-dispatcher|0.40%|512KiB / 288MiB
@@state
/swing-bot|0|false
/swing-db|0|false
/alert-dispatcher|1|true
@@scans
{"at": "2026-12-21T14:40:00+00:00", "duration_s": 61.5, "tickers": 92}
{"type": "deploy", "at": "2026-12-21T14:40:30+00:00"}
not json
"""


def test_the_remote_command_only_reads():
    cmd = cs.remote_command()
    for marker in ("@@meminfo", "@@vmstat", "@@stats", "@@state", "@@scans"):
        assert f"echo {marker}" in cmd
    assert "/opt/swing-bot/data/scan_telemetry.jsonl" in cmd
    assert "vmstat 1 5" in cmd and "docker stats --no-stream" in cmd
    for verb in (">", "rm ", "kill", "restart", "up -d", "env_set", "tee ", "sed -i", "crontab"):
        assert verb not in cmd


def test_parse_bundle_reads_every_section():
    out = cs.parse_bundle(BUNDLE)
    assert out == {
        "mem_available_mb": 1159, "swap_used_mb": 50, "si": 15.0, "so": 1.0,
        "containers": {"swing-bot": {"cpu_pct": 99.53, "mem_mb": 712.3},
                       "swing-db": {"cpu_pct": 12.1, "mem_mb": 1228.8},
                       "alert-dispatcher": {"cpu_pct": 0.4, "mem_mb": 0.5}},
        "restarts": {"swing-bot": 0, "swing-db": 0, "alert-dispatcher": 1},
        "oom_killed": ["alert-dispatcher"],
        "scans": [{"at": "2026-12-21T14:40:00+00:00", "duration_s": 61.5}]}


@pytest.mark.parametrize("text,mib", [("712.3MiB", 712.3), ("1.5GiB", 1536.0),
                                      ("512KiB", 0.5), ("0B", 0.0), ("2097152B", 2.0)])
def test_docker_sizes_become_mib(text, mib):
    assert cs._mib(text) == pytest.approx(mib)


def test_a_missing_section_is_an_error_line():
    text = BUNDLE.replace("@@vmstat", "@@nothing")
    line = cs.sample("B", lambda cmd: text, T)
    assert line == {"at": "2026-12-21T14:41:00+00:00", "pass": "B",
                    "error": "ValueError: missing_section:vmstat"}


def test_an_empty_container_state_is_an_error_line():
    head, rest = BUNDLE.split("@@state\n")
    text = head + "@@state\n@@scans\n" + rest.split("@@scans\n")[1]
    assert cs.sample("B", lambda cmd: text, T)["error"] == "ValueError: empty_section:state"


def test_a_failed_ssh_call_never_raises():
    def run(cmd):
        raise subprocess.TimeoutExpired(cmd="ssh", timeout=45)
    line = cs.sample("A", run, T)
    assert line["error"].startswith("TimeoutExpired: ") and line["pass"] == "A"


def test_a_good_sample_carries_the_minute_and_the_pass():
    line = cs.sample("C", lambda cmd: BUNDLE, T)
    assert line["at"] == "2026-12-21T14:41:00+00:00" and line["pass"] == "C"
    assert line["mem_available_mb"] == 1159 and "error" not in line


def test_main_resumes_skips_a_sampled_minute_and_stops_at_until(tmp_path, monkeypatch):
    out = tmp_path / "pass-b.jsonl"
    out.write_text(json.dumps({"at": "2026-12-21T14:41:00+00:00", "pass": "B",
                               "error": "x"}) + "\n", encoding="utf-8")
    clock = iter([T, datetime(2026, 12, 21, 14, 42, 5, tzinfo=timezone.utc),
                  datetime(2026, 12, 21, 21, 0, tzinfo=timezone.utc)])
    slept, calls = [], []
    monkeypatch.setattr(cs, "_now", lambda: next(clock))
    monkeypatch.setattr(cs, "_sleep", slept.append)
    monkeypatch.setattr(cs, "_ssh_runner",
                        lambda ssh: lambda cmd: calls.append(ssh) or BUNDLE)
    assert cs.main(["--pass", "B", "--out", str(out), "--until", "21:00",
                    "--ssh", "scripts/ops/ssh-hetzner.sh"]) == 0
    lines = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert [x["at"] for x in lines] == ["2026-12-21T14:41:00+00:00",
                                        "2026-12-21T14:42:00+00:00"]
    assert calls == ["scripts/ops/ssh-hetzner.sh"]
    assert slept == [pytest.approx(40.0), pytest.approx(55.0)]
    assert cs.sampled_minutes(out) == {"2026-12-21T14:41:00+00:00",
                                       "2026-12-21T14:42:00+00:00"}


def test_once_takes_one_sample_and_exits(tmp_path, monkeypatch):
    out = tmp_path / "nested" / "pass-a.jsonl"
    monkeypatch.setattr(cs, "_now", lambda: T)
    monkeypatch.setattr(cs, "_sleep", lambda s: pytest.fail("slept"))
    monkeypatch.setattr(cs, "_ssh_runner", lambda ssh: lambda cmd: BUNDLE)
    assert cs.main(["--pass", "A", "--out", str(out), "--once"]) == 0
    assert len(out.read_text(encoding="utf-8").splitlines()) == 1


def _script(tmp_path, name, body):
    path = tmp_path / name
    path.write_text(body, encoding="utf-8", newline="\n")
    return path.as_posix()


def test_the_ssh_runner_sends_the_command_on_stdin_with_a_timeout(tmp_path, monkeypatch):
    """Python stands in for Git's bash and a script for the wrapper."""
    wrapper = _script(tmp_path, "wrapper.py",
                      "import sys\nprint(sys.argv[1:], sys.stdin.read())\n")
    monkeypatch.setattr(cs, "_git_bash", lambda: sys.executable)
    assert cs._ssh_runner(wrapper)("echo $(hostname)") == "['bash -s'] echo $(hostname)\n"
    assert cs.SSH_TIMEOUT_S == 45


def test_a_failing_wrapper_raises_with_its_exit_code(tmp_path, monkeypatch):
    wrapper = _script(tmp_path, "wrapper.py", "raise SystemExit(3)\n")
    monkeypatch.setattr(cs, "_git_bash", lambda: sys.executable)
    with pytest.raises(subprocess.CalledProcessError) as exc:
        cs._ssh_runner(wrapper)("true")
    assert exc.value.returncode == 3


_SLOW_PYTHON = ("import subprocess, sys\n"
                "subprocess.call([sys.executable, '-c', 'import time; time.sleep(20)'],\n"
                "                stdout=sys.stdout, stderr=sys.stderr)\n")


@pytest.mark.parametrize("shell,name,body", [
    (lambda: sys.executable, "slow.py", _SLOW_PYTHON),
    (cs._git_bash, "slow.sh", "sleep 20\necho late\n")], ids=["grandchild", "bash"])
def test_the_timeout_holds_while_a_grandchild_keeps_the_pipes(tmp_path, monkeypatch,
                                                              shell, name, body):
    wrapper = _script(tmp_path, name, body)
    monkeypatch.setattr(cs, "_git_bash", shell)
    monkeypatch.setattr(cs, "SSH_TIMEOUT_S", 2)
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        cs._ssh_runner(wrapper)("true")
    assert time.monotonic() - started < 12


def test_git_bash_is_found_beside_git_and_falls_back_to_bash(tmp_path, monkeypatch):
    for name in ("cmd/git.exe", "bin/bash.exe"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).touch()
    monkeypatch.setattr(cs.shutil, "which", lambda name: str(tmp_path / "cmd/git.exe"))
    assert Path(cs._git_bash()) == (tmp_path / "bin/bash.exe").resolve()
    monkeypatch.setattr(cs.shutil, "which", lambda name: None)
    assert cs._git_bash() == "bash"


def test_an_unknown_pass_is_a_usage_error(tmp_path):
    with pytest.raises(SystemExit) as exc:
        cs.main(["--pass", "E", "--out", str(tmp_path / "x.jsonl")])
    assert exc.value.code == 2
