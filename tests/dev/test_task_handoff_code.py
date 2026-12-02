"""task_handoff.py fills Code from context_pack's `task` command or falls back (v258)."""
from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "task_handoff.py"
_SPEC = importlib.util.spec_from_file_location("task_handoff", SCRIPT)
task_handoff = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(task_handoff)

FENCE = "`" * 3
EXCERPT = f"### `pkg/mod.py:1-2 (blob 0123456789ab)`\n\n{FENCE}python\ndef build():\n    return 1\n{FENCE}\n"
def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Install a stand-in context_pack.py with this source."""
    def install(source: str) -> Path:
        path = _write(tmp_path / "fake_pack.py", "import sys\n" + source)
        monkeypatch.setattr(task_handoff, "CONTEXT_PACK", path)
        return path
    return install


def _emit(data: bytes) -> str:
    return f"sys.stdout.buffer.write({data!r})\n"


def _body(tmp_path) -> tuple[str, str]:
    return task_handoff.code_body(tmp_path / "x_0-index.md", "V300-1", tmp_path)


def test_the_script_and_timeout_are_the_contract_ones():
    assert task_handoff.CONTEXT_PACK == ROOT / "scripts" / "dev" / "context_pack.py"
    assert task_handoff.CTX_TIMEOUT_S == 30


def test_context_modules_are_never_imported():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    names |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not names & {"context_pack", "context_refs"}


def test_the_child_gets_the_index_the_id_and_the_worktree(fake, tmp_path):
    fake("import json\nprint(json.dumps(sys.argv[1:]))\n")
    body, reason = _body(tmp_path)
    assert reason == ""
    assert json.loads(body) == ["task", str(tmp_path / "x_0-index.md"), "V300-1", "--root", str(tmp_path)]


@pytest.mark.parametrize("data", [
    EXCERPT.encode("utf-8"),
    EXCERPT.replace("\n", "\r\n").encode("utf-8"),
])
def test_excerpts_become_the_body_with_lf_lines(fake, tmp_path, data):
    fake(_emit(data))
    assert _body(tmp_path) == (EXCERPT.strip("\n"), "")


def test_non_ascii_excerpts_survive(fake, tmp_path):
    fake(_emit("- pkg/mod.py — naïve →\n".encode("utf-8")))
    assert _body(tmp_path) == ("- pkg/mod.py — naïve →", "")


def test_a_fenced_heading_in_an_excerpt_is_fine(fake, tmp_path):
    fake(_emit(f"{FENCE}text\n## Code\n{FENCE}\n".encode()))
    assert _body(tmp_path)[1] == ""


@pytest.mark.parametrize(("source", "reason"), [
    ("print('context_pack: no refs', file=sys.stderr); sys.exit(2)\n", "no refs"),
    ("print('context_pack: nothing resolved', file=sys.stderr); sys.exit(3)\n", "nothing resolved"),
    ("print('a', file=sys.stderr)\nprint('context_pack: b', file=sys.stderr)\nsys.exit(2)\n", "b"),
    ("print('usage', file=sys.stderr); sys.exit(2)\n", "context_pack exit 2: usage"),
    ("print('context_pack:', file=sys.stderr); sys.exit(2)\n", "context_pack exit 2"),
    ("print('on stdout'); sys.exit(2)\n", "context_pack exit 2"),
    ("sys.exit(3)\n", "context_pack exit 3"),
    ("raise RuntimeError('boom')\n", "context_pack exit 1: RuntimeError: boom"),
    ("import os\nos._exit(7)\n", "context_pack exit 7"),
    ("", "context_pack printed nothing"),
    ("print('  ')\n", "context_pack printed nothing"),
    (_emit(b"\xff\xfe\xff"), "context_pack output is not UTF-8"),
    (_emit(b"text\n## Code\n"), "context_pack output would break the handoff's sections"),
    (_emit(f"{FENCE}python\nx = 1\n".encode()), "context_pack output would break the handoff's sections"),
])
def test_every_failure_keeps_the_marker_and_names_the_reason(fake, tmp_path, source, reason):
    fake(source)
    assert _body(tmp_path) == (task_handoff.CODE_SLOT, reason)


def test_partial_output_before_a_failure_is_dropped(fake, tmp_path):
    fake(_emit(EXCERPT.encode("utf-8")) + "sys.exit(3)\n")
    assert _body(tmp_path)[0] == task_handoff.CODE_SLOT


def test_a_timeout_keeps_the_marker(fake, tmp_path, monkeypatch):
    fake("import time\ntime.sleep(60)\n")
    monkeypatch.setattr(task_handoff, "CTX_TIMEOUT_S", 1)
    assert _body(tmp_path) == (task_handoff.CODE_SLOT, "context_pack timed out after 1 s")


def test_a_missing_script_keeps_the_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(task_handoff, "CONTEXT_PACK", tmp_path / "absent.py")
    assert _body(tmp_path) == (task_handoff.CODE_SLOT, "absent.py is missing")


def test_a_child_that_cannot_start_keeps_the_marker(fake, tmp_path, monkeypatch):
    fake("")
    monkeypatch.setattr(task_handoff.sys, "executable", str(tmp_path / "no-python"))
    body, reason = _body(tmp_path)
    assert body == task_handoff.CODE_SLOT and reason.startswith("context_pack did not start: ")


def test_the_reason_is_one_short_ascii_line(fake, tmp_path):
    message = "é→ " + "x" * 5000
    fake(f"sys.stderr.buffer.write({message.encode('utf-8')!r})\nsys.exit(2)\n")
    reason = _body(tmp_path)[1]
    assert reason.isascii() and "\n" not in reason and len(reason) <= 200


BASE = "2026-12-01-v300-demo"
INDEX = f"""\
# v300 Demo

**Bump:** none
**Edge:** none (integrity)
**Spec:** [spec](../specs/{BASE}-design.md)

## Global Constraints

- None.

## Context refs

{FENCE}text
V300-1 | part: 1 | code: pkg/mod.py::build | spec: - | needs: -
{FENCE}

## @LEDGER@

| Id | Title |
|---|---|
| V300-1 | one |
""".replace("@LEDGER@", "Task ledger")
PART = ("# Part\n\n### Task V300-1: t\n**Model:** sonnet\n\n"
        "**Files:** Modify `pkg/mod.py`.\n\n- [ ] Change it.\n")


def _git(*args) -> None:
    subprocess.run(["git", *map(str, args)], capture_output=True, text=True, check=True)


@pytest.fixture
def checkout(tmp_path):
    """(main checkout, linked worktree, plan part file) of a committed demo plan."""
    main = tmp_path / "main"
    plans = main / "docs" / "superpowers" / "plans"
    _write(main / "pkg" / "mod.py", "def build():\n    return 1\n")
    _write(main / "docs" / "superpowers" / "specs" / f"{BASE}-design.md", "# Spec\n\n## Why\n\nx\n")
    _write(plans / f"{BASE}_0-index.md", INDEX)
    part = _write(plans / f"{BASE}_1-one.md", PART)
    _git("-C", main, "init", "-q")
    _git("-C", main, "add", "-A")
    _git("-C", main, "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "-m", "init")
    _git("-C", main, "worktree", "add", "-q", "-b", "feat", tmp_path / "wt")
    return main, tmp_path / "wt", part


def _main(part: Path, wt: Path, capsys) -> tuple[int, list[str]]:
    code = task_handoff.main([str(part), "V300-1", "--worktree", str(wt), "--attribution", "A"])
    return code, capsys.readouterr().out.splitlines()


def _target(main: Path) -> Path:
    return main.resolve() / ".superpowers" / "sdd" / BASE / "task-V300-1-handoff.md"


def test_cli_fills_code_and_prints_only_the_path(checkout, fake, capsys):
    main, wt, part = checkout
    fake(_emit(EXCERPT.encode("utf-8")))
    code, out = _main(part, wt, capsys)
    assert code == 0 and out == [str(_target(main))]
    text = _target(main).read_text(encoding="utf-8")
    assert text.endswith(f"## Code\n\n{EXCERPT}")
    assert task_handoff.slot_open(text, "Preflight", task_handoff.PREFLIGHT_SLOT)
    assert task_handoff.CODE_SLOT not in text


def test_cli_passes_the_index_even_when_given_a_part(checkout, fake, capsys):
    main, wt, part = checkout
    fake("print('- ' + sys.argv[2].replace(chr(92), '/'))\n")
    _main(part, wt, capsys)
    assert f"plans/{BASE}_0-index.md" in _target(main).read_text(encoding="utf-8")


def test_cli_prints_the_fallback_before_the_path(checkout, fake, capsys):
    main, wt, part = checkout
    fake("print('context_pack: no row', file=sys.stderr)\nsys.exit(2)\n")
    code, out = _main(part, wt, capsys)
    assert code == 0
    assert out == [f"CTX-FALLBACK {BASE} V300-1: no row", str(_target(main))]
    text = _target(main).read_text(encoding="utf-8")
    assert task_handoff.slot_open(text, "Code", task_handoff.CODE_SLOT)


def test_cli_regenerates_a_handoff_whose_code_the_script_filled(checkout, fake, capsys):
    main, wt, part = checkout
    fake(_emit(EXCERPT.encode("utf-8")))
    assert _main(part, wt, capsys)[0] == 0
    fake(_emit(b"- newer\n"))
    assert _main(part, wt, capsys)[0] == 0
    assert _target(main).read_text(encoding="utf-8").endswith("## Code\n\n- newer\n")


def test_a_filled_preflight_is_refused_before_the_child_runs(checkout, fake, tmp_path, capsys):
    main, wt, part = checkout
    ran = tmp_path / "ran.txt"
    fake(f"open({str(ran)!r}, 'w').close()\n")
    _write(_target(main), "# Handoff: Task V300-1\n\n## Preflight\n\nfilled\n")
    assert _main(part, wt, capsys)[0] == 2
    assert not ran.exists()


def test_the_real_context_pack_fills_code_from_the_worktree(checkout, capsys):
    main, wt, part = checkout
    (wt / "pkg" / "mod.py").write_text("X = 1\n\n\ndef build():\n    return 'worktree'\n", encoding="utf-8")
    code, out = _main(part, wt, capsys)
    assert code == 0 and out == [str(_target(main))]
    text = _target(main).read_text(encoding="utf-8")
    assert "pkg/mod.py:4-5 (blob " in text and "return 'worktree'" in text
    start, _ = task_handoff.section_bounds(text.split("\n"), "Code")
    assert f"- Code starts at line {start + 1}\n" in text
