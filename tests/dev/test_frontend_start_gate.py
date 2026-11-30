"""scripts/dev/frontend_start_gate.py: spec v252 §1.7, the diff-based start gate."""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import frontend_start_gate as gate  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "frontend" / "src").mkdir(parents=True)
    _git(tmp_path, "init", "-q", "-b", "main", str(repo))
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "config", "user.name", "t")
    (repo / "frontend" / "src" / "a.ts").write_text("a\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "base")
    return repo


def _commit_in(repo: Path, wt: Path, rel: str, *add_args: str) -> None:
    _git(repo, "worktree", "add", "-q", *add_args, str(wt))
    (wt / rel).write_text("x\n", encoding="utf-8")
    _git(wt, "add", ".")
    _git(wt, "commit", "-q", "-m", "change")


def test_parse_porcelain_reads_branch_and_detached_entries():
    text = "worktree /r\nHEAD aaa\nbranch refs/heads/main\n\nworktree /w\nHEAD bbb\ndetached\n"
    assert gate.parse_porcelain(text) == [("/r", "aaa"), ("/w", "bbb")]


def test_a_clean_repo_is_open(tmp_path):
    assert gate.open_frontend_worktrees(repo=_repo(tmp_path)) == []


def test_a_worktree_with_a_frontend_change_blocks(tmp_path):
    repo = _repo(tmp_path)
    wt = tmp_path / "wt"
    _commit_in(repo, wt, "frontend/src/b.ts", "-b", "feature")
    [blocked] = gate.open_frontend_worktrees(repo=repo)
    assert Path(blocked.path).resolve() == wt.resolve()
    assert blocked.files == 1


def test_a_detached_backend_only_worktree_stays_open(tmp_path):
    repo = _repo(tmp_path)
    _commit_in(repo, tmp_path / "wt", "bot.py", "--detach")
    assert gate.open_frontend_worktrees(repo=repo) == []


def test_main_exit_codes_and_allow(monkeypatch, capsys):
    blocked = [gate.WorktreeDiff("/w/x", "abcdef123456", 5)]
    monkeypatch.setattr(gate, "open_frontend_worktrees", lambda main="main", repo=gate.ROOT: blocked)
    assert gate.main([]) == 1
    assert "/w/x" in capsys.readouterr().out
    assert gate.main(["--allow", "/w/x"]) == 0
