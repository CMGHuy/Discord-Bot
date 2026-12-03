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


@pytest.mark.parametrize("line", [
    "**Spec:** see [the design]({rel})",
    "**Spec:** [spec]({rel}#data-flow)",
    '**Spec:** [spec]({rel} "title")',
])
def test_the_spec_link_is_read_as_the_lint_reads_it(root, line):
    rel = f"../specs/{BASE}-design.md"
    text = _index().replace(f"**Spec:** [spec]({rel})", line.format(rel=rel))
    _write(root, f"{PLANS}/{BASE}_0-index.md", text)
    assert "Bytes — in." in _load(root).spec_text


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


def _cli(root: Path, *args: str) -> tuple[int, str, str]:
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=root, capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8", "replace")


def _task(root: Path, task_id: str) -> tuple[int, str, str]:
    return _cli(root, "task", str(_index_path(root)), task_id, "--root", str(root))


def test_task_text_has_excerpts_then_unresolved_and_no_h2(root):
    text = context_pack.task_text(_load(root), "V900-1", root)
    assert text.startswith("### pkg/a.py:1-62 (blob ")
    assert text.endswith("### Unresolved\n\n- pkg/gone.py::x -- no such file\n")
    assert not [line for line in text.splitlines() if line.startswith("## ")]
    assert "### Over budget" not in text


def test_a_split_task_uses_its_parents_row(root):
    plan = _load(root)
    assert context_pack.task_text(plan, "V900-1b", root) == context_pack.task_text(plan, "V900-1", root)


@pytest.mark.parametrize("task_id", ["V900-9", "V900-1c"])
def test_an_unknown_task_is_a_pack_error(root, task_id):
    with pytest.raises(PackError, match=f"no Context refs row for {task_id}"):
        context_pack.task_text(_load(root), task_id, root)


def test_a_file_a_needed_task_has_not_merged_is_unresolved(root):
    text = context_pack.task_text(_load(root), "V900-4", root)
    assert "- pkg/new.py::make -- created by this plan, not in this checkout" in text


def test_nothing_resolved_is_empty_text(root):
    assert context_pack.task_text(_load(root), "V900-2", root) == ""


def test_the_largest_excerpt_becomes_a_pointer_first(root, monkeypatch):
    plan = _load(root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 10**6)
    whole = context_pack.task_text(plan, "V900-3", root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", len(whole.encode("utf-8")) - 1)
    text = context_pack.task_text(plan, "V900-3", root)
    assert "def two" not in text and "def one" in text and "def small" in text
    notes = text.partition("### Over budget\n\n")[2].splitlines()
    assert len(notes) == 1
    assert notes[0].startswith("- pkg/a.py:129-190 (blob ") and notes[0].endswith("-- read it there")


def test_a_budget_met_exactly_shrinks_nothing(root, monkeypatch):
    plan = _load(root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 10**6)
    whole = context_pack.task_text(plan, "V900-3", root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", len(whole.encode("utf-8")))
    assert context_pack.task_text(plan, "V900-3", root) == whole


def test_still_over_after_every_reduction_says_so_and_keeps_the_pointers(root, monkeypatch):
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 50)
    text = context_pack.task_text(_load(root), "V900-3", root)
    assert "def " not in text
    assert text.count("-- read it there") == 3
    assert "of a 50 byte budget after every reduction" in text


def test_the_default_task_budget_holds(root):
    rows = ["V900-1 | part: 1 | code: pkg/b.py::f0, pkg/b.py::f1, pkg/b.py::f2, pkg/b.py::f3 | spec: - | needs: -"]
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index(rows=rows))
    _write(root, "pkg/b.py", "".join(_function(f"f{n}", 5000) for n in range(4)))
    text = context_pack.task_text(_load(root), "V900-1", root)
    assert 4000 < len(text.encode("utf-8")) <= context_pack.TASK_BUDGET == 12_000


def test_cli_prints_utf8_excerpts_and_exits_0(root):
    _write(root, "pkg/a.py", 'def one():\n    return "é €"\n')
    code, out, err = _task(root, "V900-1")
    assert (code, err) == (0, "")
    assert '"é €"' in out and "\r" not in out


def test_cli_cuts_from_the_given_root_not_from_the_indexs_checkout(root, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    _write(other, "pkg/a.py", "def one():\n    return 'other root'\n")
    code, out, _ = _cli(root, "task", str(_index_path(root)), "V900-1", "--root", str(other))
    assert code == 0 and "other root" in out


def test_cli_never_reads_the_brief(root):
    (root / ".superpowers" / "briefs" / f"{BASE}.md").mkdir(parents=True)
    assert _task(root, "V900-1")[0] == 0


def test_cli_exits_2_with_one_line(root):
    for args in (["V900-9", "--root", str(root)], ["V900-1", "--root", str(root.parent / "nowhere")]):
        code, out, err = _cli(root, "task", str(_index_path(root)), *args)
        assert (code, out) == (2, "")
        assert err.startswith("context_pack: ") and len(err.splitlines()) == 1


def test_cli_exits_2_on_malformed_refs(root):
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index(rows=["V900-1 | nonsense"]))
    code, out, err = _task(root, "V900-1")
    assert (code, out) == (2, "") and len(err.splitlines()) == 1


def test_cli_exits_3_when_nothing_resolves(root):
    code, out, err = _task(root, "V900-2")
    assert (code, out) == (3, "")
    assert err.strip() == "context_pack: nothing resolved to an excerpt for V900-2"


def test_cli_without_a_command_exits_2(root):
    assert _cli(root)[0] == 2
