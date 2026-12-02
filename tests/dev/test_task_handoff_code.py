"""task_handoff.py fills Code from context_pack's `task` command or falls back (v258)."""
from __future__ import annotations

import ast
import importlib.util
import json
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
