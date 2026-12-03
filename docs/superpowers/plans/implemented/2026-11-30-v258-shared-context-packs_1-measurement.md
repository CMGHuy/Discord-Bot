# v258 plan, part 1: measurement

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)
**Index:** [2026-11-30-v258-shared-context-packs_0-index.md](2026-11-30-v258-shared-context-packs_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

# Phase 1: Measure before changing anything

### Task V258-1: Reduce a transcript to a Run

**Model:** sonnet -- one new module with a fixed contract and many small edge cases

**Files:**

- Create: `scripts/dev/shared_lookups.py`
- Create: `tests/dev/test_shared_lookups.py` (suite `dev-setup`, already owns `tests/dev/`)

**Interfaces:**

- Consumes: `agent_cost.RunFile`, `iter_events`, `dedup`, `is_lookup`, `Event` (existing, unchanged).
- Produces: `Lookup`, `Outcomes`, `Run`, `UNATTRIBUTED`, `MIN_LINE`, `EXCLUDED_RE`, `plan_identity(prompt) -> tuple[str, str]`, `run_mode(agent, prompt) -> str`, `line_keys(text)`, `is_code_lookup(name, tool_input) -> bool`, `read_run(run) -> Run`; module names `WRITER`, `REVIEWER`, `IMPLEMENTER` and the private helper `_calls(events)` for later tasks.

Definitions to keep: `agent_cost.Event` drops a string prompt, so the dispatch
prompt comes from the raw first `user` line. Results join their call by
`tool_use_id`. A Bash call naming an excluded path is excluded whole, and the
saved-output file of such a call (`Full output saved to: ...`) is a document too.

- [ ] **Step 1: Write the failing test**

```python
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
```

- [ ] **Step 2: Run it and see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups.py`
Expected: FAIL at collection, `shared_lookups.py` does not exist.

- [ ] **Step 3: Write the module**

```python
"""Measure how much looked-up code agents on one plan fetch again (spec v258 section 6).

    python scripts/dev/shared_lookups.py --root <config root> [--root ...]
        [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--cache <dir>]

A root is a Claude config root (the folder that holds projects/). Each subagent
transcript is reduced to a Run: what it looked up, as short line hashes, never
as text. Transcript discovery, parsing and de-duplication come from agent_cost.

Fixed definitions: a code lookup is an agent_cost lookup that names no excluded
path (packs, briefs, handoffs, findings, specs, plans); lines shorter than
MIN_LINE characters are ignored; a plan is identified by a path in the dispatch
prompt, never by a bare vN.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Iterator, Mapping, NamedTuple, Sequence

# scripts/dev is sys.path[0] when run directly, but not when a test loads this
# file via spec_from_file_location (same reason as agent_cost.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_cost  # noqa: E402

UNATTRIBUTED = "unattributed"
MIN_LINE = 25
WRITER = "plan-writer"
REVIEWER = "task-reviewer"
IMPLEMENTER = "task-implementer"

EXCLUDED_RE = re.compile(
    r"\.superpowers[\\/]+(?:ctx|briefs|sdd)(?![\w-])|docs[\\/]+superpowers[\\/]+(?:specs|plans)(?![\w-])")
_DELIVERED_RE = re.compile(
    r"\.superpowers[\\/]+(?:ctx[\\/]+[^\\/\s]+[\\/]+part-|sdd[\\/]+[^\\/\s]+[\\/]+task-[\w-]+-handoff)")
_HANDOFF_RE = re.compile(r"\.superpowers[\\/]+sdd[\\/]+([^\\/\s]+)[\\/]+task-([A-Za-z0-9-]+)-handoff\.md")
_PLAN_RE = re.compile(r"docs[\\/]+superpowers[\\/]+plans[\\/]+(?:[\w.-]+[\\/]+)*(\d{4}-\d\d-\d\d-v\d+-[\w.-]+?)\.md")
_SPEC_RE = re.compile(r"docs[\\/]+superpowers[\\/]+specs[\\/]+(?:[\w.-]+[\\/]+)*(\d{4}-\d\d-\d\d-v\d+-[\w.-]+?)\.md")
_PART_RE = re.compile(r"_\d+[a-z]?(?:-.*)?$")
_MODE_RE = re.compile(r"\bmode=(index|part)\b")
_HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?(?:^[ \t]*\2[ \t]*$|\Z)", re.S | re.M)
_CAT_WRITE_RE = re.compile(r"\bcat\s*>>?[^\n;&|]*")
_NUMBER_RE = re.compile(r"^\s*\d+(?:\t|\u2192|[:-])")
_PATH_NUMBER_RE = re.compile(r"^(?:[A-Za-z]:)?[\w./\\~-]+\.\w+[:-]\d+[:-]")
_SAVED_RE = re.compile(r"Full output saved to: \S*?([\w-]+\.txt)")


class Lookup(NamedTuple):
    lines: tuple[tuple[str, int], ...]  # (line key, UTF-8 bytes) of lines of MIN_LINE+ characters
    size: int                           # UTF-8 bytes of the whole result


class Outcomes(NamedTuple):
    lint_failures: int = 0
    blocked: int = 0
    findings: int = 0                   # reviewer `VERDICT: FINDINGS`


class Run(NamedTuple):
    run_id: str                         # transcript file stem; the de-dup key across roots
    agent: str
    mode: str                           # "index", "part" or "-" (only plan-writer has a mode)
    plan: str                           # "2026-11-30-v258-shared-context-packs" or UNATTRIBUTED
    task: str                           # task id from a handoff path, else ""
    started: str                        # first timestamp, "" when none
    lookups: tuple[Lookup, ...]         # code lookups only
    doc_reads: int                      # lookups of excluded files
    delivered: frozenset[str]           # line keys received from packs and handoffs
    unparsed: int                       # events agent_cost could not parse
    outcomes: Outcomes


def plan_identity(prompt: str) -> tuple[str, str]:
    """(plan, task id or ""), from a handoff path, else a plan path, else a spec path."""
    handoff = _HANDOFF_RE.search(prompt)
    if handoff:
        return handoff.group(1), handoff.group(2)
    plan = _PLAN_RE.search(prompt)
    if plan:
        return _PART_RE.sub("", plan.group(1)), ""
    spec = _SPEC_RE.search(prompt)
    if spec:
        return spec.group(1).removesuffix("-design"), ""
    return UNATTRIBUTED, ""


def run_mode(agent: str, prompt: str) -> str:
    mode = _MODE_RE.search(prompt) if agent == WRITER else None
    return mode.group(1) if mode else "-"


def _bare_line(line: str) -> str:
    """The line without a Read, `grep -n` or `path:12:` prefix, whitespace trimmed."""
    without = _NUMBER_RE.sub("", line, count=1)
    if without == line:
        without = _PATH_NUMBER_RE.sub("", line, count=1)
    return without.strip()


def line_keys(text: str) -> tuple[tuple[str, int], ...]:
    """(short hash, UTF-8 bytes) of every line of MIN_LINE+ characters, repeats kept."""
    keys = []
    for line in text.splitlines():
        bare = _bare_line(line)
        if len(bare) >= MIN_LINE:
            data = bare.encode("utf-8", "surrogatepass")
            keys.append((hashlib.blake2b(data, digest_size=8).hexdigest(), len(data)))
    return tuple(keys)


def _is_read(name: str, tool_input: Mapping) -> bool:
    """An agent_cost lookup, ignoring heredoc bodies and `cat >` / `cat >>` writes."""
    command = tool_input.get("command")
    if name == "Bash" and isinstance(command, str):
        bare = _CAT_WRITE_RE.sub(" ", _HEREDOC_RE.sub(r"\3", command))
        return agent_cost.is_lookup(name, {"command": bare})
    return agent_cost.is_lookup(name, tool_input)


def _input_text(tool_input: Mapping) -> str:
    return "\n".join(value for value in tool_input.values() if isinstance(value, str))


def is_code_lookup(name: str, tool_input: Mapping) -> bool:
    """A lookup that names no excluded path; one that does is excluded whole."""
    return _is_read(name, tool_input) and not EXCLUDED_RE.search(_input_text(tool_input))


def _result_text(block: Mapping) -> str:
    content = block.get("content")
    if isinstance(content, str):
        return content
    items = content if isinstance(content, list) else []
    return "\n".join(str(i.get("text") or "") for i in items
                     if isinstance(i, Mapping) and i.get("type") == "text")


def _blocks(events: Sequence[agent_cost.Event], kind: str, block_type: str) -> Iterator[Mapping]:
    for event in events:
        for block in event.blocks if event.kind == kind else ():
            if isinstance(block, Mapping) and block.get("type") == block_type:
                yield block


def _calls(events: Sequence[agent_cost.Event]) -> list[tuple[str, Mapping, str]]:
    """(tool name, input, result text) of every call; a call without a result gets ""."""
    results = {b.get("tool_use_id"): _result_text(b) for b in _blocks(events, "user", "tool_result")}
    calls = []
    for block in _blocks(events, "assistant", "tool_use"):
        tool_input = block.get("input")
        tool_input = tool_input if isinstance(tool_input, Mapping) else {}
        calls.append((str(block.get("name", "")), tool_input, results.get(block.get("id"), "")))
    return calls


def _split_calls(calls: Sequence[tuple[str, Mapping, str]]) -> tuple[list[str], list[str], list[str]]:
    """Result texts of (code lookups, document lookups, packs and handoffs).

    A large result of a document lookup is saved to a file the agent reads
    next; that second read is a document lookup too.
    """
    code, docs, delivered = [], [], []
    saved: dict[str, bool] = {}  # saved file name -> it holds a pack or a handoff
    for name, tool_input, text in calls:
        if not _is_read(name, tool_input):
            continue
        named = _input_text(tool_input)
        followed = [is_pack for file, is_pack in saved.items() if file in named]
        if is_code_lookup(name, tool_input) and not followed:
            code.append(text)
            continue
        docs.append(text)
        is_pack = bool(_DELIVERED_RE.search(named)) or any(followed)
        if is_pack:
            delivered.append(text)
        saved.update({file: is_pack for file in _SAVED_RE.findall(text)})
    return code, docs, delivered


def _dispatch_prompt(lines: Sequence[str]) -> str:
    """The first user line's text; agent_cost.Event drops a string prompt."""
    for line in lines:
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("type") == "user":
            message = data.get("message")
            return _result_text(message) if isinstance(message, Mapping) else ""
    return ""


def read_run(run: agent_cost.RunFile) -> Run:
    """One subagent transcript, reduced."""
    with run.path.open(encoding="utf-8", errors="replace") as handle:
        lines = list(handle)
    events = agent_cost.dedup(agent_cost.iter_events(lines))
    prompt = _dispatch_prompt(lines)
    plan, task = plan_identity(prompt)
    code, docs, delivered = _split_calls(_calls(events))
    return Run(
        run_id=run.path.stem, agent=run.agent, mode=run_mode(run.agent, prompt), plan=plan, task=task,
        started=next((e.timestamp for e in events if e.timestamp), ""),
        lookups=tuple(Lookup(line_keys(text), len(text.encode("utf-8", "replace"))) for text in code),
        doc_reads=len(docs),
        delivered=frozenset(key for text in delivered for key, _ in line_keys(text)),
        unparsed=sum(event.kind == "unparsed" for event in events),
        outcomes=Outcomes(),
    )
```

- [ ] **Step 4: Run it and see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups.py`
Expected: PASS, 0 failed. Then `python scripts/dev/complexity_gate.py`: exit 0, no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/shared_lookups.py tests/dev/test_shared_lookups.py
git commit -m "feat(dev): shared_lookups reduces a transcript to a Run (V258-1)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-2: Repeated share and pack re-read

**Model:** opus -- the statistic the proof rests on

**Files:**

- Modify: `scripts/dev/shared_lookups.py`
- Create: `tests/dev/test_shared_lookups_repeats.py`

**Interfaces:**

- Consumes: `Run`, `Lookup`, `UNATTRIBUTED`, `line_keys` (V258-1).
- Produces: `Repeat(bytes, repeated, pack_reread)` and `repeats(runs) -> dict[str, Repeat]` keyed by run id.

Runs order by `(started, run_id)`. A line counts as repeated when an earlier run
on the same plan received it in a lookup, or when this run received it in a pack
or handoff (then it is also a pack re-read). A run's own lines never count
against it. What a run was delivered is not a lookup, so it makes nothing
repeated for a later run. A run without a plan gives `Repeat(0, 0, 0)`, which
keeps it out of both sides of every share.

- [ ] **Step 1: Write the failing test**

```python
"""shared_lookups: the repeated share and pack re-reads (V258-2)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

PLAN = "2026-11-30-v900-demo"
ONE = "first line of shared code"   # 25 characters
TWO = "second line of shared code"  # 26 characters


def key(line):
    return shared_lookups.line_keys(line)[0][0]


def run(run_id, *texts, plan=PLAN, started="2026-11-30T09", delivered=()):
    lookups = tuple(shared_lookups.Lookup(shared_lookups.line_keys(t), len(t)) for t in texts)
    return shared_lookups.Run(run_id, "task-implementer", "-", plan, "", started, lookups, 0,
                              frozenset(key(line) for line in delivered), 0, shared_lookups.Outcomes())


def test_a_line_an_earlier_run_received_is_repeated():
    found = shared_lookups.repeats([run("a", ONE), run("b", f"{ONE}\n{TWO}", started="2026-11-30T10")])
    assert found == {"a": (25, 0, 0), "b": (51, 25, 0)}


def test_order_is_start_time_not_list_order():
    found = shared_lookups.repeats([run("late", ONE, started="2026-11-30T10"), run("early", ONE)])
    assert found["early"].repeated == 0
    assert found["late"].repeated == 25


def test_equal_start_times_order_by_run_id():
    found = shared_lookups.repeats([run("b", ONE), run("a", ONE)])
    assert (found["a"].repeated, found["b"].repeated) == (0, 25)


def test_an_agent_repeating_itself_never_counts():
    assert shared_lookups.repeats([run("a", ONE, ONE, f"{ONE}\n{ONE}")])["a"] == (100, 0, 0)


def test_every_occurrence_of_an_earlier_line_counts():
    found = shared_lookups.repeats([run("a", ONE), run("b", ONE, ONE)])
    assert found["b"] == (50, 50, 0)


def test_other_plans_and_unattributed_runs_never_match():
    found = shared_lookups.repeats([
        run("a", ONE), run("b", ONE, plan="2026-11-30-v901-other"),
        run("c", ONE, plan=shared_lookups.UNATTRIBUTED), run("d", ONE, plan=shared_lookups.UNATTRIBUTED)])
    assert found["b"] == (25, 0, 0)
    assert found["c"] == found["d"] == (0, 0, 0)


def test_a_delivered_line_looked_up_again_is_a_pack_re_read():
    found = shared_lookups.repeats([run("a", f"{ONE}\n{TWO}", delivered=[ONE])])
    assert found["a"] == (51, 25, 25)


def test_a_line_both_delivered_and_seen_earlier_counts_once():
    found = shared_lookups.repeats([run("a", ONE), run("b", ONE, delivered=[ONE])])
    assert found["b"] == (25, 25, 25)


def test_delivery_alone_is_not_a_repeat_for_anyone():
    found = shared_lookups.repeats([run("a", delivered=[ONE]), run("b", ONE)])
    assert found == {"a": (0, 0, 0), "b": (25, 0, 0)}


def test_no_runs_and_short_lines():
    assert shared_lookups.repeats([]) == {}
    assert shared_lookups.repeats([run("a", "x = 1"), run("b", "x = 1")])["b"] == (0, 0, 0)
```

- [ ] **Step 2: Run it and see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_repeats.py`
Expected: FAIL, module has no attribute `repeats`.

- [ ] **Step 3: Append to `scripts/dev/shared_lookups.py`**

```python
class Repeat(NamedTuple):
    bytes: int         # looked-up code, over lines of MIN_LINE+ characters
    repeated: int      # of those, already returned to an earlier run, or delivered to this one
    pack_reread: int   # of those, delivered to this run in a pack or a handoff


def _repeat(run: Run, earlier: set[str]) -> Repeat:
    total = repeated = reread = 0
    for lookup in run.lookups:
        for key, size in lookup.lines:
            in_pack = key in run.delivered
            total += size
            reread += size * in_pack
            repeated += size * (in_pack or key in earlier)
    return Repeat(total, repeated, reread)


def repeats(runs: Sequence[Run]) -> dict[str, Repeat]:
    """run_id -> Repeat. A run without a plan has nothing to compare with: Repeat(0, 0, 0)."""
    seen: dict[str, set[str]] = {}
    found: dict[str, Repeat] = {}
    for run in sorted(runs, key=lambda r: (r.started, r.run_id)):
        if run.plan == UNATTRIBUTED:
            found[run.run_id] = Repeat(0, 0, 0)
            continue
        earlier = seen.setdefault(run.plan, set())
        found[run.run_id] = _repeat(run, earlier)
        earlier.update(key for lookup in run.lookups for key, _ in lookup.lines)
    return found
```

- [ ] **Step 4: Run it and see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_repeats.py`
Expected: PASS, 0 failed. Then `python scripts/dev/complexity_gate.py`: exit 0, no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/shared_lookups.py tests/dev/test_shared_lookups_repeats.py
git commit -m "feat(dev): shared_lookups counts repeated and re-read code (V258-2)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-3: Lint failures, BLOCKED and fix rounds

**Model:** opus -- proof measures C and D depend on what counts as a failure

**Files:**

- Modify: `scripts/dev/shared_lookups.py`
- Create: `tests/dev/test_shared_lookups_outcomes.py`

**Interfaces:**

- Consumes: `_calls`, `Outcomes`, `Run`, `REVIEWER`, `read_run` (V258-1); `agent_cost._report_text(turns, calls)` (existing: last `SubagentHandback` message, else last text).
- Produces: `count_outcomes(events, agent) -> Outcomes`, `fix_round_tasks(runs) -> dict[str, set[str]]`; `read_run` fills `Run.outcomes`.

A lint run is a Bash call whose command names `plan_lint`. A `PLAN LINT: FAIL`
whose only problem is `ledger: no ### Task yet` is expected while parts are
missing. Lint prints that as one problem line, so it is expected only when the
verdict says 1 problem and the line above says so; a failure whose problem lines
were cut off counts. Only the final report decides BLOCKED and FINDINGS.

- [ ] **Step 1: Write the failing test**

```python
"""shared_lookups: lint failures, BLOCKED returns and fix rounds (V258-3)."""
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

LINT = "python scripts/dev/plan_lint.py docs/superpowers/plans/x.md"
WAITING = "  ledger: no ### Task yet for V900-2\n"
REAL = "  x.md: Task V900-1 appears twice\n"


def fail(count):
    return f"PLAN LINT: FAIL  2 file(s), {count} problem(s)\n"


def assistant(msg_id, block):
    return json.dumps({"type": "assistant", "message": {
        "id": msg_id, "role": "assistant", "content": [block], "usage": {"output_tokens": 1}}})


def call(tool_id, name, **tool_input):
    return assistant(f"m-{tool_id}", {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input})


def result(tool_id, text):
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": text}]}})


def report(text):
    return call("end", "SubagentHandback", message=text)


def outcomes(*lines, agent="plan-writer"):
    cost = shared_lookups.agent_cost
    return shared_lookups.count_outcomes(cost.dedup(cost.iter_events(lines)), agent)


@pytest.mark.parametrize("output, failures", [
    ("PLAN LINT: PASS  2 file(s), 0 problem(s)\n", 0),
    (WAITING + fail(1), 0),
    (REAL + fail(1), 1),
    (WAITING + REAL + fail(2), 1),
    (REAL + WAITING + fail(2), 1),
    (fail(1), 1),                                    # cut by `tail -1`: unknown counts
    (REAL + fail(1) + WAITING + fail(1), 1),
    (REAL + fail(1) + REAL + fail(1), 2),
    ("  a file listing\n" + WAITING + fail(1), 0),
    ("print('PLAN LINT: FAIL  2 file(s), 1 problem(s)')\n", 0),
    ("", 0),
])
def test_lint_failures(output, failures):
    assert outcomes(call("a", "Bash", command=LINT), result("a", output)).lint_failures == failures


def test_a_verdict_in_any_other_call_is_not_a_lint_run():
    assert outcomes(call("a", "Bash", command="cat log.txt"), result("a", REAL + fail(1)),
                    call("b", "Read", file_path="plan_lint.log"),
                    result("b", REAL + fail(1))).lint_failures == 0


@pytest.mark.parametrize("text, agent, expected", [
    ("STATUS: DONE", "plan-writer", (0, 0)),
    ("STATUS: BLOCKED: which table?", "plan-writer", (1, 0)),
    ("**STATUS: BLOCKED: which table?**", "task-implementer", (1, 0)),
    ("VERDICT: BLOCKED: no diff", "task-reviewer", (1, 0)),
    ("STATUS: DONE\nNOTES: V900-1 was BLOCKED: earlier", "task-implementer", (0, 0)),
    ("VERDICT: FINDINGS\nD1 done", "task-reviewer", (0, 1)),
    ("VERDICT: FINDINGS (minor only)", "task-reviewer", (0, 1)),
    ("**VERDICT: FINDINGS**", "task-reviewer", (0, 1)),
    ("VERDICT: FINDINGS-FREE", "task-reviewer", (0, 0)),
    ("VERDICT: CLEAN", "task-reviewer", (0, 0)),
    ("VERDICT: FINDINGS", "expert-reviewer", (0, 0)),
])
def test_the_final_report_decides_blocked_and_findings(text, agent, expected):
    found = outcomes(report(text), agent=agent)
    assert (found.blocked, found.findings) == expected


def test_a_report_in_plain_text_counts_and_an_empty_run_is_zero():
    text = assistant("m1", {"type": "text", "text": "VERDICT: FINDINGS\n"})
    assert outcomes(text, agent="task-reviewer").findings == 1
    assert outcomes() == (0, 0, 0)


def test_read_run_fills_outcomes(tmp_path):
    path = tmp_path / "agent-x.jsonl"
    path.write_text("\n".join([call("a", "Bash", command=LINT), result("a", REAL + fail(1)),
                               report("STATUS: BLOCKED: why")]), encoding="utf-8")
    run = shared_lookups.read_run(shared_lookups.agent_cost.RunFile(path, "plan-writer"))
    assert run.outcomes == (1, 1, 0)


def run(task, findings, plan="p1"):
    return shared_lookups.Run("r", "task-reviewer", "-", plan, task, "", (), 0, frozenset(), 0,
                              shared_lookups.Outcomes(findings=findings))


def test_a_task_counts_once_however_many_rounds():
    runs = [run("V1-1", 1), run("V1-1", 1), run("V1-1", 0), run("V1-2", 0), run("", 1),
            run("V2-1", 1, plan="p2")]
    assert shared_lookups.fix_round_tasks(runs) == {"p1": {"V1-1"}, "p2": {"V2-1"}}
    assert shared_lookups.fix_round_tasks([]) == {}
```

- [ ] **Step 2: Run it and see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_outcomes.py`
Expected: FAIL, module has no attribute `count_outcomes`.

- [ ] **Step 3: Append to `scripts/dev/shared_lookups.py`**

```python
_LINT_RE = re.compile(r"^PLAN LINT: (PASS|FAIL)\s+\d+ file\(s\), (\d+) problem\(s\)\s*$")
_EXPECTED_PROBLEM = "ledger: no ### Task yet"
_BLOCKED_RE = re.compile(r"^\W*(?:STATUS|VERDICT):\W*BLOCKED\b", re.M)
_FINDINGS_RE = re.compile(r"^\W*VERDICT:\W*FINDINGS(?![\w-])", re.M)


def _lint_failures(text: str) -> int:
    """FAIL verdicts whose problems are more than the parts still to be written."""
    failures, problems = 0, []
    for line in text.splitlines():
        verdict = _LINT_RE.match(line)
        if verdict is None:
            problems += [line.strip()] if line.startswith("  ") else []
            continue
        expected = (verdict.group(2) == "1" and bool(problems)
                    and problems[-1].startswith(_EXPECTED_PROBLEM))
        failures += verdict.group(1) == "FAIL" and not expected
        problems = []
    return failures


def _ran_lint(name: str, tool_input: Mapping) -> bool:
    return name == "Bash" and "plan_lint" in str(tool_input.get("command", ""))


def count_outcomes(events: Sequence[agent_cost.Event], agent: str) -> Outcomes:
    """Lint failures the run saw, and what its final report says."""
    calls = _calls(events)
    turns = [event for event in events if event.kind == "assistant"]
    report = agent_cost._report_text(turns, [(name, tool_input) for name, tool_input, _ in calls])
    return Outcomes(
        lint_failures=sum(_lint_failures(text) for name, tool_input, text in calls
                          if _ran_lint(name, tool_input)),
        blocked=int(bool(_BLOCKED_RE.search(report))),
        findings=int(agent == REVIEWER and bool(_FINDINGS_RE.search(report))),
    )


def fix_round_tasks(runs: Sequence[Run]) -> dict[str, set[str]]:
    """plan -> ids of tasks with at least one `VERDICT: FINDINGS`."""
    tasks: dict[str, set[str]] = {}
    for run in runs:
        if run.task and run.outcomes.findings:
            tasks.setdefault(run.plan, set()).add(run.task)
    return tasks
```

- [ ] **Step 4: Fill `Run.outcomes`**

In `read_run`, replace the line `outcomes=Outcomes(),` with:

```python
        outcomes=count_outcomes(events, run.agent),
```

- [ ] **Step 5: Run it and see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_outcomes.py`
Expected: PASS, 0 failed. Then the same for `tests/dev/test_shared_lookups.py`, whose runs now carry outcomes. Then `python scripts/dev/complexity_gate.py`: exit 0, no new function at 15 or above.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/shared_lookups.py tests/dev/test_shared_lookups_outcomes.py
git commit -m "feat(dev): shared_lookups counts lint failures, BLOCKED and fix rounds (V258-3)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-4: Config roots and checkpointed loading

**Model:** sonnet -- file discovery and a cache with explicit invalidation

**Files:**

- Modify: `scripts/dev/shared_lookups.py`
- Create: `tests/dev/test_shared_lookups_cli.py`

**Interfaces:**

- Consumes: `read_run`, `Run`, `Lookup`, `Outcomes` (V258-1, V258-3); `agent_cost.find_runs`, `agent_cost._in_window` (existing).
- Produces: `project_roots(config_root, slug) -> list[Path]`, `load_runs(config_roots, slug, since, until, cache) -> list[Run]`, `CACHE_VERSION`. The table and command line are V258-4b.

Loading reads thousands of transcripts, so each reduced `Run` is one JSON file
written the moment it is read (temporary file, then rename). The key holds a
format version, path, agent, size and mtime. Entries hold line hashes, never
transcript text. A file last written before `since` is skipped unread: a run
cannot start after its last write.

- [ ] **Step 1: Write the failing test**

```python
"""shared_lookups: config roots and checkpointed loading (V258-4)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

SLUG = "E--repo"
PLAN = "2026-11-30-v900-demo"
CODE = "def build_row(snapshot, plan, horizon):"
DAY = "2026-11-20"


def transcript(config, run_id, folder=SLUG, agent="plan-writer", day=DAY, prompt=None, code=CODE):
    prompt = prompt or f"mode=part 1 docs/superpowers/plans/{PLAN}_0-index.md"
    stamp = f"{day}T09:00:00Z"
    events = [
        {"type": "user", "timestamp": stamp, "message": {"role": "user", "content": prompt}},
        {"type": "assistant", "timestamp": stamp, "message": {
            "id": "m1", "role": "assistant", "usage": {}, "content": [
                {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "x.py"}}]}},
        {"type": "user", "timestamp": stamp, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": code}]}},
    ]
    path = config / "projects" / folder / "session" / "subagents" / f"{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    path.with_suffix(".meta.json").write_text(json.dumps({"agentType": agent}), encoding="utf-8")
    return path


def load(*roots, since=None, until=None, cache=None):
    return shared_lookups.load_runs(list(roots), SLUG, since, until, cache)


@pytest.fixture
def reads(monkeypatch):
    seen, original = [], shared_lookups.read_run

    def spy(run):
        seen.append(run.path.stem)
        return original(run)
    monkeypatch.setattr(shared_lookups, "read_run", spy)
    return seen


def test_project_roots_are_the_checkout_and_its_worktrees(tmp_path):
    names = [SLUG, f"{SLUG}--claude-worktrees-b", f"{SLUG}--claude-worktrees-a", f"{SLUG}-fork", "other"]
    for name in names:
        (tmp_path / "projects" / name).mkdir(parents=True)
    assert [p.name for p in shared_lookups.project_roots(tmp_path, SLUG)] == [names[0], names[2], names[1]]
    assert shared_lookups.project_roots(tmp_path / "none", SLUG) == []


def test_two_roots_are_summed_and_a_shared_run_counts_once(tmp_path, reads):
    a, b = tmp_path / "bo", tmp_path / "meo"
    transcript(a, "agent-1")
    transcript(a, "agent-2", folder=f"{SLUG}--claude-worktrees-x")
    transcript(b, "agent-1")
    transcript(b, "agent-3")
    assert sorted(run.run_id for run in load(a, b)) == ["agent-1", "agent-2", "agent-3"]
    assert sorted(reads) == ["agent-1", "agent-2", "agent-3"]


def test_the_window_is_inclusive_on_the_first_timestamp(tmp_path):
    for day in ("2026-10-31", "2026-11-01", "2026-11-30", "2026-12-01"):
        transcript(tmp_path, f"agent-{day}", day=day)
    found = load(tmp_path, since=date(2026, 11, 1), until=date(2026, 11, 30))
    assert [run.started[:10] for run in found] == ["2026-11-01", "2026-11-30"]


def test_a_file_last_written_before_the_window_is_not_read(tmp_path, reads):
    path = transcript(tmp_path, "agent-old", day="2026-09-01")
    old = 1_788_220_800  # 2026-09-01 UTC
    os.utime(path, (old, old))
    assert load(tmp_path, since=date(2026, 11, 1)) == []
    assert reads == []


def test_a_restart_reads_only_what_is_not_cached(tmp_path, reads):
    cache = tmp_path / "cache"
    transcript(tmp_path, "agent-1")
    first = load(tmp_path, cache=cache)
    transcript(tmp_path, "agent-2")
    second = load(tmp_path, cache=cache)
    assert reads == ["agent-1", "agent-2"]
    assert second[0] == first[0]
    assert not list(cache.glob("*.tmp"))


def test_each_run_is_stored_before_the_next_is_read(tmp_path, monkeypatch):
    cache, original = tmp_path / "cache", shared_lookups.read_run
    transcript(tmp_path, "agent-1")
    transcript(tmp_path, "agent-2")

    def broken(run):
        if run.path.stem == "agent-2":
            raise RuntimeError("stopped")
        return original(run)
    monkeypatch.setattr(shared_lookups, "read_run", broken)
    with pytest.raises(RuntimeError):
        load(tmp_path, cache=cache)
    assert len(list(cache.glob("*.json"))) == 1


def test_the_cache_holds_no_transcript_text(tmp_path):
    transcript(tmp_path, "agent-1")
    load(tmp_path, cache=tmp_path / "cache")
    stored = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "cache").glob("*.json"))
    assert stored and CODE not in stored


@pytest.mark.parametrize("change", ["grown", "corrupt", "version"])
def test_a_stale_or_broken_entry_is_read_again(tmp_path, reads, monkeypatch, change):
    cache = tmp_path / "cache"
    path = transcript(tmp_path, "agent-1")
    load(tmp_path, cache=cache)
    if change == "grown":
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif change == "corrupt":
        next(cache.glob("*.json")).write_text("{", encoding="utf-8")
    else:
        monkeypatch.setattr(shared_lookups, "CACHE_VERSION", shared_lookups.CACHE_VERSION + 1)
    load(tmp_path, cache=cache)
    assert reads == ["agent-1", "agent-1"]


def test_progress_goes_to_stderr(tmp_path, capsys):
    transcript(tmp_path, "agent-1")
    load(tmp_path)
    out, err = capsys.readouterr()
    assert out == "" and "100% (1/1)" in err
```

- [ ] **Step 2: Run it and see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_cli.py`
Expected: FAIL, module has no attribute `project_roots`.

- [ ] **Step 3: Extend the imports of `scripts/dev/shared_lookups.py`**

Add these standard-library imports in order, and extend the two existing lines:

```python
import os
from datetime import date, datetime, timezone
from typing import Iterable, Iterator, Mapping, NamedTuple, Sequence
```

- [ ] **Step 4: Append to `scripts/dev/shared_lookups.py`**

```python
CACHE_VERSION = 1  # raise it whenever Run or any definition behind it changes


def project_roots(config_root: Path, slug: str) -> list[Path]:
    """projects/<slug> and projects/<slug>--claude-worktrees-*, those that exist."""
    projects = config_root / "projects"
    found = [projects / slug, *sorted(projects.glob(f"{slug}--claude-worktrees-*"))]
    return [path for path in found if path.is_dir()]


def _to_json(run: Run) -> str:
    return json.dumps(run._replace(delivered=sorted(run.delivered))._asdict())


def _from_json(text: str) -> Run:
    data = json.loads(text)
    lookups = tuple(Lookup(tuple((key, size) for key, size in lines), total)
                    for lines, total in data["lookups"])
    return Run(**{**data, "lookups": lookups, "delivered": frozenset(data["delivered"]),
                  "outcomes": Outcomes(*data["outcomes"])})


def _cache_file(cache: Path, run: agent_cost.RunFile, stat: os.stat_result) -> Path:
    parts = (CACHE_VERSION, run.path, run.agent, stat.st_size, stat.st_mtime_ns)
    name = hashlib.blake2b("|".join(map(str, parts)).encode("utf-8"), digest_size=16).hexdigest()
    return cache / f"{name}.json"


def _cached(target: Path) -> Run | None:
    try:
        return _from_json(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _read_cached(run: agent_cost.RunFile, stat: os.stat_result, cache: Path | None) -> Run:
    """read_run, stored on disk the moment it is done; a restart skips it."""
    if cache is None:
        return read_run(run)
    target = _cache_file(cache, run, stat)
    found = _cached(target)
    if found is None:
        found = read_run(run)
        cache.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".tmp")
        partial.write_text(_to_json(found), encoding="utf-8")
        partial.replace(target)
    return found


def _before(stat: os.stat_result, since: date | None) -> bool:
    """Last written before the window opens, so the run cannot have started inside it."""
    return since is not None and datetime.fromtimestamp(stat.st_mtime, timezone.utc).date() < since


def _candidates(config_roots: Iterable[Path], slug: str,
                since: date | None) -> list[tuple[agent_cost.RunFile, os.stat_result]]:
    files = [run for root in config_roots for project in project_roots(root, slug)
             for run in agent_cost.find_runs(project)]
    stated = [(run, run.path.stat()) for run in files]
    return [(run, stat) for run, stat in stated if not _before(stat, since)]


def load_runs(config_roots: Sequence[Path], slug: str, since: date | None, until: date | None,
              cache: Path | None) -> list[Run]:
    """Every run of the window, once per run id, with percent progress on stderr."""
    files = _candidates(config_roots, slug, since)
    found: dict[str, Run] = {}
    shown = -1
    for done, (file, stat) in enumerate(files, start=1):
        if file.path.stem not in found:
            run = _read_cached(file, stat, cache)
            if agent_cost._in_window(run.started, since, until):
                found[run.run_id] = run
        percent = done * 100 // len(files)
        if percent // 5 != shown:
            shown = percent // 5
            print(f"shared_lookups: {percent}% ({done}/{len(files)})", file=sys.stderr, flush=True)
    return list(found.values())
```

- [ ] **Step 5: Run it and see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_cli.py`
Expected: PASS, 0 failed. Then `python scripts/dev/complexity_gate.py`: exit 0, no new function at 15 or above.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/shared_lookups.py tests/dev/test_shared_lookups_cli.py
git commit -m "feat(dev): shared_lookups loads config roots with a checkpoint cache (V258-4)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-4b: The table, the proof measures and the command line

**Model:** sonnet -- aggregation and rendering on finished types

**Files:**

- Modify: `scripts/dev/shared_lookups.py`
- Create: `tests/dev/test_shared_lookups_report.py`

**Interfaces:**

- Consumes: `transcript` of `tests/dev/test_shared_lookups_cli.py` (V258-4); `Run`, `UNATTRIBUTED` and the agent names (V258-1); `Repeat`, `repeats` (V258-2); `fix_round_tasks` (V258-3); `project_roots`, `load_runs` (V258-4); `agent_cost.repo_slug`, `agent_cost._main_checkout` (existing).
- Produces: `Row`, `table(runs) -> list[Row]`, `main(argv=None) -> int`; CLI `--root` (repeats) `--since --until --cache --plan <base>` (repeats). Output: one summary line, measures A-D, the table. V258-5 records it.

Total rows carry the plan `(all)` and come first. Shares and the measures A-D
use attributed runs only. C and D are means per plan that has writer or
implementer runs. A `--root` is a Claude config root; one with no transcripts of
this repo is an error, so a mistyped root cannot shrink a baseline silently. With `--plan`, rows and
measures cover those plans only; repeats are computed over every run first.
An unknown base exits 2. The tests reuse V258-4's transcript builder.

- [ ] **Step 1: Write the failing test**

```python
"""shared_lookups: the table, the proof measures and the CLI (V258-4b)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

# the transcript builder of the loading tests, and the module they loaded
_SPEC = importlib.util.spec_from_file_location(
    "shared_lookups_cli_tests", Path(__file__).with_name("test_shared_lookups_cli.py"))
cli = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = cli
_SPEC.loader.exec_module(cli)
shared_lookups, transcript = cli.shared_lookups, cli.transcript
CODE, DAY, PLAN = cli.CODE, cli.DAY, cli.PLAN
OTHER = "2026-11-29-v899-other"


def run(run_id, agent="plan-writer", mode="part", plan=PLAN, task="", lines=(CODE,), outcomes=()):
    lookups = tuple(shared_lookups.Lookup(shared_lookups.line_keys(t), 500) for t in lines)
    return shared_lookups.Run(run_id, agent, mode, plan, task, "", lookups, 2, frozenset(), 1,
                              shared_lookups.Outcomes(*outcomes))


def test_table_totals_come_first_then_plans():
    rows = shared_lookups.table([
        run("a", outcomes=(2, 1)), run("b", lines=(CODE, CODE)),
        run("c", plan=shared_lookups.UNATTRIBUTED), run("d", mode="index")])
    assert [(r.plan, r.mode, r.runs) for r in rows] == [
        ("(all)", "index", 1), ("(all)", "part", 3),
        (PLAN, "index", 1), (PLAN, "part", 2), ("unattributed", "part", 1)]
    total, per_plan = rows[1], rows[3]
    assert (total.lookups_per_run, total.doc_reads_per_run) == (4 / 3, 2)
    assert (per_plan.kb_per_run, per_plan.lint_failures, per_plan.blocked, per_plan.unparsed) == (0.75, 2, 1, 2)
    # run a looked the line up first, run b twice after it; c has no plan to compare with
    assert total.repeated_share == per_plan.repeated_share == pytest.approx(2 / 3)


def test_fix_rounds_stand_on_the_reviewer_row_and_empty_is_empty():
    rows = shared_lookups.table([
        run("a", "task-reviewer", "-", task="V900-1", lines=(), outcomes=(0, 0, 1)),
        run("b", "task-reviewer", "-", task="V900-1", lines=(), outcomes=(0, 0, 1)),
        run("c", "task-implementer", "-", task="V900-1", lines=())])
    assert {r.agent: r.fix_rounds for r in rows if r.plan == PLAN} == {
        "task-reviewer": 1, "task-implementer": 0}
    assert all(r.repeated_share == 0 for r in rows)
    assert shared_lookups.table([]) == []


def test_measures_are_over_attributed_runs():
    runs = [
        run("a", outcomes=(3, 1)), run("b", lines=(CODE, CODE)),
        run("z", plan=shared_lookups.UNATTRIBUTED, outcomes=(9, 1)),
        run("r", "task-reviewer", "-", task="V900-1", outcomes=(0, 0, 1)),
        run("i", "task-implementer", "-", task="V900-1", outcomes=(0, 1))]
    lines = shared_lookups._measures(runs, shared_lookups.repeats(runs))
    assert lines[0].endswith("lookups per run: 1.5 (2 runs)")
    assert lines[1].endswith("66.7%")
    assert "3.00 lint failures, 1.00 BLOCKED (1 plans)" in lines[2]
    assert "1.00 tasks with a fix round, 1.00 implementer BLOCKED (1 plans)" in lines[3]


@pytest.fixture
def slug(monkeypatch):
    monkeypatch.setattr(shared_lookups.agent_cost, "_main_checkout", lambda: Path("repo"))
    return shared_lookups.agent_cost.repo_slug(Path("repo"))


def test_main_prints_the_table_and_the_unattributed_share(tmp_path, slug, capsysbinary):
    a, b = tmp_path / "a", tmp_path / "b"
    transcript(a, "agent-1", folder=slug)
    transcript(b, "agent-2", folder=slug, prompt="mode=part of v900")
    argv = ["--root", str(a), "--root", str(b), "--since", DAY, "--until", DAY]
    assert shared_lookups.main([*argv, "--cache", str(tmp_path / "cache")]) == 0
    out = capsysbinary.readouterr().out.decode("utf-8")
    assert "Runs: 2; unattributed: 1 (50.0%); unparsed events: 0" in out
    assert "| (all) | plan-writer | part | 2 | 1.0 |" in out


@pytest.mark.parametrize("argv, reason", [
    (["--root", "missing"], "no transcripts of this repo under"),
    (["--root", "a", "--since", "2030-01-01"], "no run in the given dates"),
])
def test_main_gives_one_reason_when_there_is_nothing(tmp_path, slug, capsys, monkeypatch, argv, reason):
    transcript(tmp_path / "a", "agent-1", folder=slug)
    monkeypatch.chdir(tmp_path)
    assert shared_lookups.main(argv) == 1
    assert reason in capsys.readouterr().err


def test_the_root_defaults_to_the_config_folder(tmp_path, slug, monkeypatch, capsysbinary):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    transcript(tmp_path, "agent-1", folder=slug)
    assert shared_lookups.main([]) == 0
    assert b"Runs: 1;" in capsysbinary.readouterr().out


@pytest.fixture
def report(tmp_path, slug, capsysbinary):
    for run_id, plan in (("agent-1", PLAN), ("agent-2", PLAN), ("agent-3", OTHER), ("agent-4", "v900")):
        transcript(tmp_path, run_id, folder=slug, prompt=f"mode=part docs/superpowers/plans/{plan}.md")

    def call(*plans):
        argv = ["--root", str(tmp_path)] + [arg for plan in plans for arg in ("--plan", plan)]
        code = shared_lookups.main(argv)
        out, err = capsysbinary.readouterr()
        return code, out.decode("utf-8"), err.decode("utf-8")
    return call


@pytest.mark.parametrize("plans, runs, counted, share", [
    ((), 4, 3, "33.3%"),
    ((PLAN,), 2, 2, "50.0%"),
    ((OTHER,), 1, 1, "0.0%"),
    ((PLAN, OTHER), 3, 3, "33.3%"),
])
def test_plan_filters_rows_and_measures(report, plans, runs, counted, share):
    code, out, _ = report(*plans)
    assert code == 0
    assert f"Runs: {runs}; unattributed: {runs - counted} " in out
    assert f"lookups per run: 1.0 ({counted} runs)" in out
    assert f"- B. Repeated share, writers: {share}" in out
    assert f"| (all) | plan-writer | part | {runs} |" in out
    shown = {line.split(" | ")[0][2:] for line in out.splitlines() if " | plan-writer | " in line}
    assert shown == {"(all)", *(plans or (PLAN, OTHER, "unattributed"))}
    every = report()[1].splitlines()
    assert all(line in every for line in out.splitlines() if line.startswith("| 2026-"))


@pytest.mark.parametrize("plans", [("v900",), (PLAN, "2026-01-01-v1-none")])
def test_an_unknown_plan_exits_2_with_one_reason(report, plans):
    code, out, err = report(*plans)
    assert (code, out) == (2, "")
    assert err.splitlines()[-1] == f"shared_lookups: no run of plan {plans[-1]} in the given dates"
```

- [ ] **Step 2: Run it and see it fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_report.py`
Expected: FAIL, module has no attribute `table`.

- [ ] **Step 3: Add `import argparse` as the first standard-library import, then append to `scripts/dev/shared_lookups.py`**

```python
TOTAL = "(all)"


class Row(NamedTuple):
    plan: str                           # TOTAL on a total row
    agent: str
    mode: str
    runs: int
    lookups_per_run: float
    doc_reads_per_run: float
    kb_per_run: float
    repeated_share: float               # of looked-up code of attributed runs
    pack_reread_share: float
    lint_failures: int
    blocked: int
    fix_rounds: int                     # tasks with a fix round; reviewer rows only
    unparsed: int


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def _row(plan: str, agent: str, mode: str, runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> Row:
    count, found = len(runs), [repeat[run.run_id] for run in runs]
    code = sum(r.bytes for r in found)
    fixed = fix_round_tasks(runs) if agent == REVIEWER else {}
    return Row(
        plan=plan, agent=agent, mode=mode, runs=count,
        lookups_per_run=sum(len(run.lookups) for run in runs) / count,
        doc_reads_per_run=sum(run.doc_reads for run in runs) / count,
        kb_per_run=sum(lookup.size for run in runs for lookup in run.lookups) / 1000 / count,
        repeated_share=_share(sum(r.repeated for r in found), code),
        pack_reread_share=_share(sum(r.pack_reread for r in found), code),
        lint_failures=sum(run.outcomes.lint_failures for run in runs),
        blocked=sum(run.outcomes.blocked for run in runs),
        fix_rounds=sum(len(tasks) for tasks in fixed.values()),
        unparsed=sum(run.unparsed for run in runs),
    )


def _rows(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[Row]:
    """Total rows per agent and mode first, then one row per plan, agent and mode."""
    groups: dict[tuple[str, str, str], list[Run]] = {}
    for run in runs:
        for plan in (TOTAL, run.plan):
            groups.setdefault((plan, run.agent, run.mode), []).append(run)
    ordered = sorted(groups, key=lambda key: (key[0] != TOTAL, key))
    return [_row(*key, groups[key], repeat) for key in ordered]


def table(runs: Sequence[Run]) -> list[Row]:
    return _rows(runs, repeats(runs))


def _blocked(runs: Sequence[Run]) -> int:
    return sum(run.outcomes.blocked for run in runs)


def _writer_measures(writers: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[str]:
    parts = [len(run.lookups) for run in writers if run.mode == "part"]
    code = [repeat[run.run_id] for run in writers]
    plans = len({run.plan for run in writers})
    lint = sum(run.outcomes.lint_failures for run in writers)
    share = _share(sum(r.repeated for r in code), sum(r.bytes for r in code))
    return [
        f"- A. `mode=part` lookups per run: {_share(sum(parts), len(parts)):.1f} ({len(parts)} runs)",
        f"- B. Repeated share, writers: {share:.1%}",
        f"- C. Per plan, writers: {_share(lint, plans):.2f} lint failures,"
        f" {_share(_blocked(writers), plans):.2f} BLOCKED ({plans} plans)",
    ]


def _measures(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> list[str]:
    """Proof measures A-D, over attributed runs; C and D are per plan that has such runs."""
    known = [run for run in runs if run.plan != UNATTRIBUTED]
    writers = [run for run in known if run.agent == WRITER]
    builders = [run for run in known if run.agent == IMPLEMENTER]
    plans = len({run.plan for run in builders})
    fixed = sum(len(tasks) for tasks in fix_round_tasks(known).values())
    return [
        *_writer_measures(writers, repeat),
        f"- D. Per plan: {_share(fixed, plans):.2f} tasks with a fix round,"
        f" {_share(_blocked(builders), plans):.2f} implementer BLOCKED ({plans} plans)",
    ]


def _cell(name: str, value: object) -> str:
    if name.endswith("_share"):
        return f"{value:.1%}"
    return f"{value:.1f}" if isinstance(value, float) else str(value)


def _render(runs: Sequence[Run], repeat: Mapping[str, Repeat]) -> str:
    lost = sum(run.plan == UNATTRIBUTED for run in runs)
    lines = [f"Runs: {len(runs)}; unattributed: {lost} ({lost / len(runs):.1%}); "
             f"unparsed events: {sum(run.unparsed for run in runs)}", "", *_measures(runs, repeat), "",
             "| " + " | ".join(Row._fields) + " |", "|" + "---|" * len(Row._fields)]
    for row in _rows(runs, repeat):
        lines.append("| " + " | ".join(_cell(n, v) for n, v in zip(Row._fields, row)) + " |")
    return "\n".join(lines) + "\n"


def _default_root() -> Path:
    config = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    return Path(config) if config else Path.home() / ".claude"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Looked-up code that agents on one plan fetch again.")
    parser.add_argument("--root", type=Path, action="append",
                        help="a Claude config root; repeat it to sum several")
    parser.add_argument("--since", type=date.fromisoformat)
    parser.add_argument("--until", type=date.fromisoformat)
    parser.add_argument("--cache", type=Path, default=None)
    parser.add_argument("--plan", action="append", default=[], metavar="BASE",
                        help="show only this plan; repeat it for several")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    roots = args.root or [_default_root()]
    slug = agent_cost.repo_slug(agent_cost._main_checkout())
    missing = [str(root) for root in roots if not project_roots(root, slug)]
    if missing:
        print(f"shared_lookups: no transcripts of this repo under {', '.join(missing)}", file=sys.stderr)
        return 1
    runs = load_runs(roots, slug, args.since, args.until, args.cache)
    if not runs:
        print("shared_lookups: no run in the given dates", file=sys.stderr)
        return 1
    unknown = sorted(set(args.plan) - {run.plan for run in runs})
    if unknown:
        print(f"shared_lookups: no run of plan {', '.join(unknown)} in the given dates", file=sys.stderr)
        return 2
    repeat = repeats(runs)  # over every run, before any filter
    shown = [run for run in runs if not args.plan or run.plan in args.plan]
    sys.stdout.buffer.write(_render(shown, repeat).encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run it and see it pass**

Run: `python scripts/dev/testrun.py file tests/dev/test_shared_lookups_report.py`
Expected: PASS, 0 failed. Then the other three `tests/dev/test_shared_lookups*.py` files, one run each. Then `python scripts/dev/complexity_gate.py`: exit 0, no new function at 15 or above.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/shared_lookups.py tests/dev/test_shared_lookups_report.py
git commit -m "feat(dev): shared_lookups table, proof measures and CLI (V258-4b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-5: Record the baseline in the spec's `## Results`

**Model:** sonnet -- one measured run transcribed exactly

**Files:**

- Modify: `docs/superpowers/specs/2026-11-30-v258-shared-context-packs-design.md`

**Interfaces:**

- Consumes: the command line of V258-4b.
- Produces: `## Results` with the roots, window, command and baseline that `## Proof readback` in the index repeats. Part 5 may start only after this task.

No agent, skill or document wording may have changed before this run:
`git diff --stat main...HEAD -- .claude docs/claude CLAUDE.md AGENTS.md .agents .codex`
in the worktree must print nothing. If it prints anything, stop: `BLOCKED:`.

- [ ] **Step 1: Check the window is complete**

Run: `python -c "from datetime import datetime, timezone as z; d = datetime.now(z.utc).date().isoformat(); raise SystemExit(0 if d >= '2026-12-01' else 'window still open: ' + d)"`
Expected: exit 0 and no output. The UTC date must be 2026-12-01 or later, because
runs are dated in UTC. Anything else: stop and return
`BLOCKED: V258-5 cannot run before 2026-12-01 UTC`.

- [ ] **Step 2: Run the measurement**

About one minute for roughly 2,000 transcripts; a restart reuses the cache. The
cache is in the main checkout, so removing the worktree does not lose it. The
output goes to a file outside git:

```bash
python scripts/dev/shared_lookups.py \
  --root E:/Claude/claude-config/config-bo \
  --root E:/Claude/claude-config/config-meo \
  --root E:/Claude/claude-config/config-personal \
  --root E:/Claude/claude-config/config-work \
  --since 2026-11-01 --until 2026-11-30 \
  --cache E:/Documents/Private/Projects/Discord-Bot/.superpowers/shared-lookups \
  > .superpowers/v258-baseline.md
```

Expected: exit 0; the first line is `Runs: <n>; unattributed: ...; unparsed
events: ...`. A dry run on 2026-11-30 gave 2,000 runs, 6.0% unattributed and 0
unparsed. Non-zero unparsed events, or under 1,500 runs: stop, `BLOCKED:`.

- [ ] **Step 3: Insert `## Results` directly before `## Panel review`**

The script below copies the figures, so none is retyped. It keeps the total
rows (per agent and per mode) and changes nothing else in the spec:

```bash
python - <<'PY'
from datetime import datetime, timezone
from pathlib import Path

spec = Path("docs/superpowers/specs/2026-11-30-v258-shared-context-packs-design.md")
out = Path(".superpowers/v258-baseline.md").read_text(encoding="utf-8").splitlines()
text = spec.read_text(encoding="utf-8")
assert "\n## Results\n" not in text and text.count("\n## Panel review\n") == 1
head = out[0]
measures = [line for line in out if line.startswith("- ")]
table = [line for line in out if line.startswith(("| plan |", "|---", "| (all) |"))]
assert len(measures) == 4 and len(table) > 2
command = [
    "python scripts/dev/shared_lookups.py " + " ".join(
        f"--root E:/Claude/claude-config/config-{n}" for n in ("bo", "meo", "personal", "work")),
    "  --since 2026-11-01 --until 2026-11-30",
    "  --cache E:/Documents/Private/Projects/Discord-Bot/.superpowers/shared-lookups",
]
now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
body = [
    "## Results", "", "### Baseline", "",
    f"Measured {now} with `scripts/dev/shared_lookups.py`, before any agent, skill or",
    "document wording changed. Window 2026-11-01 to 2026-11-30, inclusive, on each",
    "run's first timestamp. Summed config roots: `config-bo`, `config-meo`,",
    "`config-personal` and `config-work` under `E:/Claude/claude-config/`, each with",
    "its worktree project folders. The readback repeats it with its own dates and `--plan`:",
    "", "```", *command, "```", "", head, "", *measures, "",
    "The figures in the Why section used a looser method and are not this baseline. Lookups",
    "here are code lookups; reads of packs, handoffs, briefs, specs and plans are",
    "`doc_reads_per_run`. Unattributed runs have no plan path in their dispatch",
    "prompt and stay out of measures A-D and of every share. The measures are over",
    "attributed runs, so A differs slightly from the `(all)` row, which counts all.",
    "Runs still open at the measuring time are counted as far as they had got.",
    "", *table, "", "",
]
spec.write_text(text.replace("\n## Panel review\n", "\n" + "\n".join(body[:-1]) + "\n## Panel review\n"),
                encoding="utf-8", newline="")
PY
```

- [ ] **Step 4: Check the edit**

Run: `git diff --stat` and `git diff -- docs/superpowers/specs/ | grep -c "^-[^-]"`
Expected: one file changed, and `0` (nothing removed). If the second prints a
number, the checkout has CRLF: restore the file with
`git checkout -- docs/superpowers/specs/2026-11-30-v258-shared-context-packs-design.md`,
set `newline="\r\n"` in the script and run Step 3 again.

Read the new section (`grep -n "^## Results" -A 60 <spec>`) and confirm it has
the four measures, the `unattributed` share, and rows for `plan-writer` in modes
`index` and `part`, `task-implementer` and `task-reviewer`.

- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-11-30-v258-shared-context-packs-design.md
git commit -m "docs(v258): baseline of looked-up code recorded in Results (V258-5)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

