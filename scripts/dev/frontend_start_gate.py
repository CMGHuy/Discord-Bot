"""Spec v252 §1.7 start gate: no worktree may carry frontend/src/ changes
the move would collide with. Every `git worktree list` entry counts,
detached Codex heads included.

    python scripts/dev/frontend_start_gate.py [--allow PATH]...

--allow names a worktree the partner has ruled on (index Handoff 10).
Exit 0 open, 1 blocked.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]


class WorktreeDiff(NamedTuple):
    path: str
    head: str
    files: int


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout


def parse_porcelain(text: str) -> list[tuple[str, str]]:
    entries, path = [], None
    for line in text.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("HEAD ") and path is not None:
            entries.append((path, line[len("HEAD "):]))
            path = None
    return entries


def open_frontend_worktrees(main: str = "main", *, repo: Path = ROOT) -> list[WorktreeDiff]:
    blocked = []
    for path, head in parse_porcelain(_git(repo, "worktree", "list", "--porcelain")):
        names = _git(repo, "diff", "--name-only", f"{main}...{head}", "--", "frontend/src/").split()
        if names:
            blocked.append(WorktreeDiff(path, head, len(names)))
    return blocked


def _key(path: str) -> str:
    return Path(path).as_posix().rstrip("/").lower()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--allow", action="append", default=[], help="worktree path the partner has ruled on")
    args = parser.parse_args(argv)
    allowed = {_key(p) for p in args.allow}
    blocked = [d for d in open_frontend_worktrees() if _key(d.path) not in allowed]
    for diff in blocked:
        print(f"BLOCKED {diff.path} {diff.head[:8]} {diff.files} frontend/src file(s) differ from main")
    print("start gate: open" if not blocked else f"start gate: {len(blocked)} worktree(s) block the move")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
