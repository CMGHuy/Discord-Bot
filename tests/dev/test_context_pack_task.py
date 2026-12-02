"""context_pack: loading a plan, then the `task` command with its 12 KB budget."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "context_pack.py"
_SPEC = importlib.util.spec_from_file_location("context_pack", SCRIPT)
context_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_pack)
PackError = context_pack.PackError

BASE = "2026-12-01-v900-demo"
PLANS = "docs/superpowers/plans"
SPEC_REL = f"docs/superpowers/specs/{BASE}-design.md"
ROWS = [
    "V900-1 | part: 1 | code: pkg/a.py::one, pkg/gone.py::x | spec: Data flow | needs: -",
    "V900-2 | part: 1 | code: +pkg/new.py | spec: - | needs: V900-1",
    "V900-3 | part: 2b | code: pkg/a.py::small, pkg/a.py::one, pkg/a.py::two | spec: - | needs: -",
    "V900-4 | part: 2b | code: pkg/new.py::make, pkg/a.py::one | spec: - | needs: V900-2",
]


def _index(rows=ROWS, spec=f"../specs/{BASE}-design.md") -> str:
    ids = [row.split(" ")[0] for row in rows]
    return "\n".join([
        "# v900 Demo", "", "**Bump:** none", f"**Spec:** [spec]({spec})", "",
        "## Task ledger", "", "| Id | Title |", "|---|---|", *(f"| {i} | does {i} |" for i in ids), "",
        "## Context refs", "", "```text", *rows, "```", "", "## Handoff", "", "None.", ""])


def _function(name: str, size: int) -> str:
    """A function of at most 80 lines and roughly `size` bytes."""
    pad = "x" * (size // 60)
    return f"def {name}():\n" + "".join(f"    # {n} {pad}\n" for n in range(60)) + "    return 1\n\n\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "main"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _write(root, "pkg/a.py", _function("one", 1000) + _function("small", 600) + _function("two", 3000))
    _write(root, SPEC_REL, "# Demo\n\n## Data flow\n\nBytes — in.\n")
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index())
    _write(root, f"{PLANS}/{BASE}_1-first.md", "# part 1\n")
    _write(root, ".gitignore", ".superpowers/\n")
    return root


def _index_path(root: Path) -> Path:
    return root / PLANS / f"{BASE}_0-index.md"


def _load(root: Path):
    return context_pack.load_plan(_index_path(root), root)


def test_load_plan_reads_rows_ledger_spec_and_brief(root):
    _write(root, f".superpowers/briefs/{BASE}.md", "## 6. Traps\n\nMind it.\n")
    plan = _load(root)
    assert plan.base == BASE
    assert [row.task_id for row in plan.rows] == ["V900-1", "V900-2", "V900-3", "V900-4"]
    assert list(plan.ledger) == ["V900-1", "V900-2", "V900-3", "V900-4"]
    assert plan.ledger["V900-2"] == "| V900-2 | does V900-2 |"
    assert "Bytes — in." in plan.spec_text
    assert "Mind it." in plan.brief_text


def test_a_part_file_finds_its_index(root):
    plan = context_pack.load_plan(root / PLANS / f"{BASE}_1-first.md", root)
    assert plan.index.name == f"{BASE}_0-index.md"


def test_a_missing_or_undecodable_brief_is_none(root):
    assert _load(root).brief_text is None
    brief = _write(root, f".superpowers/briefs/{BASE}.md", "x")
    brief.write_bytes(b"\xff\xfe\xff")
    assert _load(root).brief_text is None


def test_main_checkout_from_a_linked_worktree(root):
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    wt = root.parent / "wt"
    subprocess.run([*git, "worktree", "add", "-q", "-b", "feat", str(wt)], check=True)
    assert context_pack.main_checkout(wt) == root.resolve()
    assert context_pack.main_checkout(root / "pkg") == root.resolve()


def test_main_checkout_outside_git_is_a_pack_error(tmp_path):
    with pytest.raises(PackError, match="not a git checkout"):
        context_pack.main_checkout(tmp_path / "nowhere")


@pytest.mark.parametrize("index,reason", [
    (_index(rows=[]).replace("## Context refs", "## Other"), "(?i)context refs"),
    (_index(rows=["V900-1 | code: pkg/a.py"]), "."),
    (_index(spec="../specs/gone.md"), "spec"),
    (_index(spec="../../../../outside.md"), "outside the checkout"),
    (_index(spec="../../../.env"), "spec cannot be read"),
    (_index(spec="../../../.superpowers/notes.md"), "spec cannot be read"),
    (_index().replace("**Spec:**", "Spec"), r"no \*\*Spec:\*\* link"),
])
def test_an_unusable_index_is_a_pack_error(root, index, reason):
    _write(root, ".env", "SECRET=1\n")
    _write(root, ".superpowers/notes.md", "x\n")
    _write(root.parent, "outside.md", "x\n")
    _write(root, f"{PLANS}/{BASE}_0-index.md", index)
    with pytest.raises(PackError, match=reason):
        _load(root)


def test_a_missing_index_is_a_pack_error(root):
    with pytest.raises(PackError, match="index not found"):
        context_pack.load_plan(root / "gone.md", root)
