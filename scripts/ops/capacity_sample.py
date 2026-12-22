"""v276: one read-only production VM sample a minute, for the rollout capacity gate.

Usage:
    python scripts/ops/capacity_sample.py --pass A|B|C|D
        --out logs/v276-capacity-<pass>-<date>.jsonl [--until 21:00]
        [--ssh scripts/ops/ssh-hetzner.sh] [--once]

Read-only: nothing is installed, written or scheduled on the VM. Resumable: the
output file is the checkpoint, so a restart appends to it and never takes a
minute twice. ``--until`` is a UTC ``HH:MM``.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import signal
import subprocess
import time
from contextlib import contextmanager
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

PASSES = ("A", "B", "C", "D")
SECTIONS = ("meminfo", "vmstat", "stats", "state", "scans")
TELEMETRY = "/opt/swing-bot/data/scan_telemetry.jsonl"
SSH_TIMEOUT_S = 45
DEFAULT_SSH = "scripts/ops/ssh-hetzner.sh"

_REMOTE = (
    "echo @@meminfo", "grep -E '^(MemAvailable|SwapTotal|SwapFree):' /proc/meminfo",
    "echo @@vmstat", "vmstat 1 5",
    "echo @@stats", "docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}'",
    "echo @@state",
    "docker inspect --format '{{.Name}}|{{.RestartCount}}|{{.State.OOMKilled}}' $(docker ps -aq)",
    "echo @@scans", f"tail -n 5 {TELEMETRY}",
)

_SIZE = re.compile(r"^\s*([\d.]+)\s*(B|KiB|MiB|GiB)\s*$")
_TO_MIB = {"B": 1 / 1048576, "KiB": 1 / 1024, "MiB": 1, "GiB": 1024}


def remote_command() -> str:
    return "; ".join(_REMOTE)


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        if line.startswith("@@"):
            current = sections.setdefault(line[2:].strip(), [])
        elif current is not None and line.strip():
            current.append(line)
    for name in SECTIONS:
        if name not in sections:
            raise ValueError(f"missing_section:{name}")
    return sections


def _meminfo(lines: list[str]) -> dict:
    kb = {line.split(":")[0]: int(line.split()[1]) for line in lines}
    return {"mem_available_mb": kb["MemAvailable"] // 1024,
            "swap_used_mb": (kb["SwapTotal"] - kb["SwapFree"]) // 1024}


def _vmstat(lines: list[str]) -> dict:
    """Means of si/so, without the first data row (the since-boot average)."""
    rows = [line.split() for line in lines]
    head = next((i for i, row in enumerate(rows) if "si" in row), None)
    data = [] if head is None else rows[head + 2:]
    if not data:
        raise ValueError("empty_section:vmstat")
    columns = {name: rows[head].index(name) for name in ("si", "so")}
    return {name: sum(float(row[i]) for row in data) / len(data)
            for name, i in columns.items()}


def _mib(text: str) -> float:
    match = _SIZE.match(text)
    if not match:
        raise ValueError(f"bad_size:{text.strip()}")
    return float(match.group(1)) * _TO_MIB[match.group(2)]


def _stats(lines: list[str]) -> dict:
    out = {}
    for line in lines:
        name, cpu, mem = line.split("|")
        out[name] = {"cpu_pct": float(cpu.rstrip("%")),
                     "mem_mb": round(_mib(mem.split("/")[0]), 1)}
    return out


def _state(lines: list[str]) -> tuple[dict, list]:
    rows = [parts for parts in (line.split("|") for line in lines) if len(parts) == 3]
    if not rows:
        raise ValueError("empty_section:state")
    restarts = {name.lstrip("/"): int(count) for name, count, _ in rows}
    oom = [name.lstrip("/") for name, _, killed in rows if killed.strip() == "true"]
    return restarts, oom


def _scan_row(line: str) -> dict | None:
    """A scan row, or None for a deploy marker, another record kind or junk."""
    try:
        row = json.loads(line)
        if isinstance(row.get("duration_s"), (int, float)):
            return {"at": row.get("at"), "duration_s": row["duration_s"]}
    except (ValueError, AttributeError):
        pass
    return None


def _scans(lines: list[str]) -> list[dict]:
    return [row for row in map(_scan_row, lines) if row]


def parse_bundle(text: str) -> dict:
    sections = split_sections(text)
    mem = _meminfo(sections["meminfo"])
    swapping = _vmstat(sections["vmstat"])
    containers = _stats(sections["stats"])
    restarts, oom = _state(sections["state"])
    return {**mem, **swapping, "containers": containers, "restarts": restarts,
            "oom_killed": oom, "scans": _scans(sections["scans"])}


def sample(pass_name: str, run, now: datetime) -> dict:
    """One output line. Never raises: a dropped connection costs one minute."""
    line = {"at": now.replace(second=0, microsecond=0).isoformat(), "pass": pass_name}
    try:
        return {**line, **parse_bundle(run(remote_command()))}
    except Exception as exc:
        return {**line, "error": f"{type(exc).__name__}: {exc}"}


def _line_minute(line: str) -> str | None:
    try:
        return json.loads(line)["at"]
    except (ValueError, KeyError, TypeError):
        return None


def sampled_minutes(path) -> set[str]:
    path = Path(path)
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    return {minute for minute in map(_line_minute, lines) if minute}


def _git_bash() -> str:
    """Git's bash on Windows (System32's is WSL, where the wrapper cannot run), else bash."""
    git = shutil.which("git")
    for parent in Path(git).resolve().parents if git else ():
        if (parent / "bin" / "bash.exe").exists():
            return str(parent / "bin" / "bash.exe")
    return "bash"


def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    return kernel32


@contextmanager
def _killable_tree(proc: subprocess.Popen):
    """Yield a function that kills ``proc`` and everything it started.

    Windows uses a job object, not ``taskkill /T``: Git bash's children name a
    parent PID that has already exited, so a walk by parent never reaches them.
    """
    if os.name != "nt":
        yield lambda: os.killpg(proc.pid, signal.SIGKILL)
        return
    kernel32 = _kernel32()
    job = kernel32.CreateJobObjectW(None, None)
    kernel32.AssignProcessToJobObject(job, int(proc._handle))

    def kill() -> None:
        kernel32.TerminateJobObject(job, 1)
        proc.kill()  # in case the assignment failed
    try:
        yield kill
    finally:
        kernel32.CloseHandle(job)


def _run_bounded(args: list[str], stdin: str) -> str:
    """``subprocess.run`` kills only the direct child on timeout, then waits on the rest."""
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, start_new_session=True) as proc:
        with _killable_tree(proc) as kill:
            try:
                out, err = proc.communicate(stdin, timeout=SSH_TIMEOUT_S)
            except BaseException:
                kill()
                proc.communicate(timeout=SSH_TIMEOUT_S)
                raise
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, args, out, err)
    return out


def _ssh_runner(ssh: str):
    """The command goes over stdin: the wrapper would expand its $(...) on this machine."""
    return lambda cmd: _run_bounded([_git_bash(), ssh, "bash -s"], cmd)


def _now() -> datetime:
    return datetime.now(timezone.utc)


_sleep = time.sleep


def _hhmm(text: str):
    return datetime.strptime(text, "%H:%M").time()


def _parse_args(argv):
    parser = argparse.ArgumentParser(description="Read-only VM capacity sampler.")
    parser.add_argument("--pass", dest="pass_name", choices=PASSES, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--until", type=_hhmm, help="stop at this UTC HH:MM")
    parser.add_argument("--ssh", default=DEFAULT_SSH)
    parser.add_argument("--once", action="store_true")
    return parser.parse_args(argv)


def _append(path: Path, line: dict) -> None:
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")
        handle.flush()


def main(argv=None) -> int:
    args = _parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    run = _ssh_runner(args.ssh)
    done = sampled_minutes(args.out)
    until = None
    while True:
        now = _now()
        if args.until and until is None:
            until = datetime.combine(now.date(), args.until, tzinfo=timezone.utc)
        if until and now >= until:
            return 0
        minute = now.replace(second=0, microsecond=0).isoformat()
        if minute not in done:
            _append(args.out, sample(args.pass_name, run, now))
            done.add(minute)
        if args.once:
            return 0
        _sleep(60 - now.second - now.microsecond / 1e6)


if __name__ == "__main__":
    raise SystemExit(main())
