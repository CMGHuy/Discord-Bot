"""shared_lookups: one transcript reduced to a Run (V258-1)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

BASE = "2026-11-30-v900-demo"
TS = "2026-11-30T09:00:00.000Z"
CODE = "def build_row(snapshot, plan, horizon):"
PACK = f".superpowers/ctx/{BASE}/part-1.md"
HANDOFF = f"E:\\repo\\.superpowers\\sdd\\{BASE}\\task-V900-3-handoff.md"


def user(content):
    return json.dumps({"type": "user", "timestamp": TS, "message": {"role": "user", "content": content}})


def call(tool_id, name, **tool_input):
    return json.dumps({"type": "assistant", "timestamp": TS, "message": {
        "id": f"msg-{tool_id}", "role": "assistant", "usage": {"output_tokens": 1},
        "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}]}})


def result(tool_id, content):
    return user([{"type": "tool_result", "tool_use_id": tool_id, "content": content}])


def read(tmp_path, *lines, agent="task-implementer"):
    path = tmp_path / "agent-abc.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return shared_lookups.read_run(shared_lookups.agent_cost.RunFile(path, agent))


@pytest.mark.parametrize("prompt, expected", [
    (f"Handoff: {HANDOFF}. Plan docs/superpowers/plans/2026-01-01-v1-other.md", (BASE, "V900-3")),
    (f"Index: docs/superpowers/plans/{BASE}_0-index.md", (BASE, "")),
    (f"Index: E:\\repo\\docs\\superpowers\\plans\\{BASE}_2b-some_thing.md", (BASE, "")),
    (f"docs/superpowers/plans/implemented/{BASE}.md", (BASE, "")),
    (f"Spec: docs/superpowers/specs/{BASE}-design.md", (BASE, "")),
    (f"docs/superpowers/specs/2026-01-01-v1-x-design.md docs/superpowers/plans/{BASE}.md", (BASE, "")),
    ("Implement task V900-3 of plan v900", ("unattributed", "")),
    ("docs/superpowers/specs/ (the v900 spec)", ("unattributed", "")),
    ("", ("unattributed", "")),
])
def test_plan_identity_comes_from_a_path(prompt, expected):
    assert shared_lookups.plan_identity(prompt) == expected


@pytest.mark.parametrize("agent, prompt, mode", [
    ("plan-writer", "mode=part 2b", "part"),
    ("plan-writer", "Spec: x\nmode=index", "index"),
    ("plan-writer", "write the plan", "-"),
    ("task-reviewer", "mode=part 1", "-"),
])
def test_only_a_plan_writer_has_a_mode(agent, prompt, mode):
    assert shared_lookups.run_mode(agent, prompt) == mode


@pytest.mark.parametrize("line", [
    CODE, f"   12\t{CODE}", f"12\u2192{CODE}", f"12:{CODE}", f"12-{CODE}",
    f"swingbot/core/x.py:12:{CODE}", f"E:/repo/x.py-12-    {CODE}", f"    {CODE}\r",
])
def test_line_prefixes_do_not_change_the_key(line):
    assert shared_lookups.line_keys(line) == shared_lookups.line_keys(CODE)


def test_short_lines_are_ignored_and_bytes_are_utf8():
    assert shared_lookups.line_keys("x" * 24 + "\n\n" + " " * 60) == ()
    assert [size for _, size in shared_lookups.line_keys("\u00e9" * 25)] == [50]
    assert len(shared_lookups.line_keys(f"{CODE}\n{CODE}")) == 2


@pytest.mark.parametrize("name, tool_input, expected", [
    ("Read", {"file_path": "swingbot/core/x.py"}, True),
    ("Grep", {"pattern": "x", "path": "docs/superpowers/specs"}, False),
    ("Read", {"file_path": PACK}, False),
    ("Read", {"file_path": HANDOFF}, False),
    ("Read", {"file_path": f".superpowers/briefs/{BASE}.md"}, False),
    ("Read", {"file_path": f".superpowers/ctx/{BASE}/findings/part-1.md"}, False),
    ("Read", {"file_path": "E:\\r\\docs\\superpowers\\plans\\x.md"}, False),
    ("Bash", {"command": f"cat swingbot/x.py; cat {PACK}"}, False),
    ("Bash", {"command": "sed -n 1,5p x.py"}, True),
    ("Bash", {"command": "git status"}, False),
    ("Bash", {"command": "cat >> x.md <<'EOF'\ngrep -n foo\nEOF\n"}, False),
    ("Bash", {"command": "cat <<'EOF' > x.md\nsed -n 1p\nEOF"}, False),
    ("Bash", {"command": "cat > x.py <<'EOF'\nhead\nEOF\ngrep -n foo y.py"}, True),
    ("Bash", {"command": "cat > x.py <<'EOF'\ngrep, never closed"}, False),
    ("Bash", {}, False),
    ("Edit", {"file_path": "swingbot/core/x.py"}, False),
])
def test_is_code_lookup(name, tool_input, expected):
    assert shared_lookups.is_code_lookup(name, tool_input) is expected


def test_read_run_joins_results_to_calls(tmp_path):
    run = read(tmp_path, user(f"mode=part 1\nIndex: docs/superpowers/plans/{BASE}_0-index.md"),
               call("a", "Read", file_path="x.py"), call("b", "Bash", command="sed -n 1,9p y.py"),
               result("b", [{"type": "text", "text": CODE}]), result("a", "short"),
               call("c", "Grep", pattern="lost"), agent="plan-writer")
    assert (run.run_id, run.agent, run.mode, run.plan, run.task) == ("agent-abc", "plan-writer", "part", BASE, "")
    assert run.started == TS
    assert [lookup.size for lookup in run.lookups] == [5, len(CODE), 0]
    assert run.lookups[1].lines == shared_lookups.line_keys(CODE)
    assert (run.doc_reads, run.unparsed, run.delivered) == (0, 0, frozenset())


def test_documents_are_counted_apart_and_packs_are_delivered(tmp_path):
    other = "a line only the specification document carries"
    run = read(tmp_path, user([{"type": "text", "text": f"Handoff: {HANDOFF}"}]),
               call("a", "Read", file_path=HANDOFF), result("a", f"   1\t{CODE}"),
               call("b", "Read", file_path="docs/superpowers/specs/x.md"), result("b", other))
    assert (run.plan, run.task, run.doc_reads, run.lookups) == (BASE, "V900-3", 2, ())
    assert run.delivered == {key for key, _ in shared_lookups.line_keys(CODE)}


@pytest.mark.parametrize("source, delivered", [(PACK, True), (f".superpowers/briefs/{BASE}.md", False)])
def test_the_saved_output_of_a_document_stays_a_document(tmp_path, source, delivered):
    saved = "Output too large. Full output saved to: E:\\c\\tool-results\\bab12cd.txt\n"
    run = read(tmp_path, user("go"), call("a", "Bash", command=f"cat {source}"), result("a", saved),
               call("b", "Read", file_path="E:/c/tool-results/bab12cd.txt"), result("b", CODE))
    assert (run.doc_reads, run.lookups) == (2, ())
    assert bool({k for k, _ in shared_lookups.line_keys(CODE)} & run.delivered) is delivered


@pytest.mark.parametrize("lines", [[], ["not json"], [json.dumps({"type": "user", "message": None})]])
def test_a_broken_transcript_is_an_empty_run(tmp_path, lines):
    run = read(tmp_path, *lines)
    assert (run.plan, run.lookups, run.doc_reads, run.started) == ("unattributed", (), 0, "")
    assert run.unparsed == len(lines)
