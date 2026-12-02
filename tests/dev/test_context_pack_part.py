"""context_pack.part_sections: what a part pack holds, in the spec's order."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("context_pack", ROOT / "scripts" / "dev" / "context_pack.py")
context_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_pack)

BASE = "2026-12-01-v900-demo"
ROWS = [
    "V900-1 | part: 1 | code: pkg/a.py::one | spec: Data flow | needs: -",
    "V900-2 | part: 2b | code: pkg/a.py::one, pkg/gone.py | spec: Tests; Data flow | needs: V900-1",
    "V900-3 | part: 2b | code: pkg/a.py::one, pkg/a.py::two, +pkg/new.py | spec: Data flow | needs: V900-2, V900-1",
]
SPEC = """# Demo

## Data flow

Bytes in.

### Detail

Deeper.

## Tests

Many.
"""
BRIEF = """# Brief

## 4. Test patterns

Fixture `root`.

## 5. Symbols

None.

## 6. Traps

CRLF.
"""
LEDGER_HEAD = "| Id | Title |\n|---|---|\n"


def _index(rows=ROWS, ids=("V900-1", "V900-2", "V900-3", "V900-3b")) -> str:
    ledger = "".join(f"| {i} | does {i} |\n" for i in ids)
    refs_block = "```text\n" + "\n".join(rows) + "\n```\n"
    return ("# v900 Demo\n\n**Spec:** [spec](../specs/demo-design.md)\n\n"
            "## Global Constraints\n\n- Python only.\n\n```bash\n## not a heading\n```\n\n- Second.\n\n"
            f"## Task ledger\n\n{LEDGER_HEAD}{ledger}\nTask notes.\n\n## Context refs\n\n{refs_block}\n")


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@pytest.fixture
def root(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _write(tmp_path, ".gitignore", ".superpowers/\n")
    _write(tmp_path, "pkg/a.py", "def one():\n    return 1\n\n\ndef two():\n    return 2\n")
    _write(tmp_path, "docs/superpowers/specs/demo-design.md", SPEC)
    _write(tmp_path, f".superpowers/briefs/{BASE}.md", BRIEF)
    _write(tmp_path, f"docs/superpowers/plans/{BASE}_0-index.md", _index())
    return tmp_path


def _part(root: Path, suffix: str):
    plan = context_pack.load_plan(root / f"docs/superpowers/plans/{BASE}_0-index.md", root)
    sections, found = context_pack.part_sections(plan, suffix, root)
    return sections, found, {s.name: s for s in sections}


def test_sections_come_in_the_spec_order(root):
    sections, _, _ = _part(root, "2b")
    assert [s.name for s in sections] == [
        "Global Constraints", "Ledger rows of part 2b", "Ledger rows they need",
        "Spec: Tests", "Spec: Data flow", "Brief: Test patterns", "Brief: Traps"]


def test_constraints_are_whole_and_never_shrink(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Global Constraints"] == (
        "Global Constraints", "- Python only.\n\n```bash\n## not a heading\n```\n\n- Second.", "")


def test_ledger_rows_include_a_split_task_without_its_own_row(root):
    _, _, by_name = _part(root, "2b")
    section = by_name["Ledger rows of part 2b"]
    assert section.body == LEDGER_HEAD + "\n".join(
        f"| {i} | does {i} |" for i in ("V900-2", "V900-3", "V900-3b"))
    assert section.pointer == ""


def test_needed_rows_exclude_this_parts_own_tasks(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Ledger rows they need"].body == LEDGER_HEAD + "| V900-1 | does V900-1 |"


def test_a_part_that_needs_nothing_has_no_needs_section(root):
    _, _, by_name = _part(root, "1")
    assert "Ledger rows they need" not in by_name


def test_spec_sections_carry_subsections_once_and_a_pointer(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Spec: Data flow"] == (
        "Spec: Data flow", "Bytes in.\n\n### Detail\n\nDeeper.", "read `Data flow` in the spec")


def test_only_the_two_brief_sections_are_taken(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Brief: Test patterns"].body == "Fixture `root`."
    assert by_name["Brief: Traps"].body == "CRLF."


def test_code_is_deduplicated_over_tasks_and_unresolved_is_listed(root):
    _, found, _ = _part(root, "2b")
    assert [context_pack.pointer(e) for e in found.excerpts] == ["pkg/a.py:1-2", "pkg/a.py:5-6"]
    assert found.unresolved == ["pkg/gone.py -- no such file"]


def test_a_missing_brief_heading_is_unresolved_and_the_other_stays(root):
    _write(root, f".superpowers/briefs/{BASE}.md", BRIEF.replace("## 4. Test patterns", "## Patterns"))
    _, found, by_name = _part(root, "1")
    assert "Brief: Traps" in by_name and "Brief: Test patterns" not in by_name
    assert found.unresolved == ["brief section `Test patterns` -- missing"]


def test_without_a_brief_both_sections_are_unresolved(root):
    (root / f".superpowers/briefs/{BASE}.md").unlink()
    _, found, _ = _part(root, "1")
    assert found.unresolved == ["brief section `Test patterns` -- missing", "brief section `Traps` -- missing"]


def _rewrite(root: Path, text: str) -> None:
    _write(root, f"docs/superpowers/plans/{BASE}_0-index.md", text)


def test_missing_spec_heading_constraints_and_needs_are_unresolved(root):
    row = "V900-1 | part: 1 | code: pkg/a.py::one | spec: Nope | needs: V900-8"
    text = _index(rows=[row], ids=("V900-1",)).replace("## Global Constraints", "## Rules")
    _rewrite(root, text)
    _, found, _ = _part(root, "1")
    assert found.unresolved == ["Global Constraints -- section missing in the index",
                                "needs V900-8 -- no ledger row", "spec heading `Nope` -- not in the spec"]


def test_an_empty_row_still_has_its_constraints_and_ledger(root):
    _rewrite(root, _index(rows=["V900-1 | part: 0 | code: - | spec: - | needs: -"], ids=("V900-1",)))
    sections, found, _ = _part(root, "0")
    assert [s.name for s in sections] == [
        "Global Constraints", "Ledger rows of part 0", "Brief: Test patterns", "Brief: Traps"]
    assert found == ([], [])


@pytest.mark.parametrize("suffix", ["2", "9", "../x", ""])
def test_an_unknown_part_is_a_pack_error(root, suffix):
    with pytest.raises(context_pack.PackError, match="no task of part"):
        _part(root, suffix)
