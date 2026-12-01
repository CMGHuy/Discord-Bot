# v258 part 4 — `task_handoff.py`

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)

Goal, constraints, contracts, parallelisation, commit tags and the ledger are in
the [index](2026-11-30-v258-shared-context-packs_0-index.md). This part changes
one file, `scripts/dev/task_handoff.py`, in id order. Every command runs from the
plan's worktree root.

# Phase 4 — handoff

### Task V258-17: Fence-aware slots, guard on Preflight alone
**Model:** sonnet — small parsing change whose failure overwrites filled work.

**Files:**
- Modify: `scripts/dev/task_handoff.py`
- Create: `tests/dev/test_task_handoff_slots.py`

**Interfaces:**
- Consumes: `plan_lint.update_fence(line, state) -> bool` (True for a line that opens, sits in or closes a fence; `state["fence"]` is None outside one), `_lines`, `_fenced`, `PREFLIGHT_SLOT`, `CODE_SLOT` (all exist).
- Produces: `section_bounds(lines: list[str], name: str) -> tuple[int, int] | None`, 0-based `[start, end)` with `start` the heading line; `slot_open(text: str, section: str, marker: str) -> bool`.

Today `_refuse_filled` looks for both markers anywhere in the file. A task that
quotes the Preflight marker (this plan's own tasks do) keeps that text in the
file after `/task-brief` filled the slot, so a regeneration would overwrite the
work. And once the Code slot is filled by the script (V258-19), "both markers
present" would refuse a handoff nobody has worked on. The rules are:

- A section starts at the first unfenced line that is exactly `## <name>` and ends at the next unfenced `## ` line or the end of the file.
- A slot is open only when the section's body, blank lines apart, is **exactly** the one marker line, unfenced.
- A missing section, or a fence that never closes, makes `slot_open` False: the guard then refuses rather than overwrites.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_task_handoff_slots.py`:

````python
"""task_handoff.py finds sections and slots fence-aware, inside their own section (v258)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "task_handoff", ROOT / "scripts" / "dev" / "task_handoff.py")
task_handoff = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(task_handoff)

FENCE = "`" * 3
PREFLIGHT = task_handoff.PREFLIGHT_SLOT
CODE = task_handoff.CODE_SLOT
QUOTE = f"{FENCE}text\n## Preflight\n\n{PREFLIGHT}\n\n## Code\n\n{CODE}\n{FENCE}"


def _handoff(task: str = "Do it.", preflight: str = PREFLIGHT, code: str = CODE) -> str:
    return (f"# Handoff: Task V300-1\n\n## Task\n\n### Task V300-1: t\n\n{task}\n\n"
            f"## Deliverables\n\n- D1 x\n\n## Environment\n\n- env\n\n"
            f"## Preflight\n\n{preflight}\n\n## Code\n\n{code}\n")


def _preflight_open(text: str) -> bool:
    return task_handoff.slot_open(text, "Preflight", PREFLIGHT)


def _code_open(text: str) -> bool:
    return task_handoff.slot_open(text, "Code", CODE)


def test_section_bounds_run_from_the_heading_to_the_next_heading():
    lines = ["# H", "", "## Task", "", "body", "", "## Code", "", "x"]
    assert task_handoff.section_bounds(lines, "Task") == (2, 6)
    assert task_handoff.section_bounds(lines, "Code") == (6, 9)


@pytest.mark.parametrize("lines", [
    [],
    ["# H", "", "text"],
    ["## Coded", "", "x"],
    ["### Code", "", "x"],
    [FENCE, "## Code", FENCE],
])
def test_section_bounds_is_none_without_the_section(lines):
    assert task_handoff.section_bounds(lines, "Code") is None


def test_section_bounds_skips_headings_inside_a_fence():
    lines = task_handoff._lines(_handoff(task=QUOTE))
    start, end = task_handoff.section_bounds(lines, "Task")
    assert lines[start] == "## Task" and lines[end] == "## Deliverables"
    start, _ = task_handoff.section_bounds(lines, "Code")
    assert start == len(lines) - 4


def test_section_bounds_is_none_when_a_fence_never_closes():
    lines = task_handoff._lines(_handoff(code=f"{FENCE}python\nx = 1"))
    assert task_handoff.section_bounds(lines, "Preflight") is None


def test_both_slots_are_open_in_a_fresh_handoff():
    assert _preflight_open(_handoff()) and _code_open(_handoff())


def test_crlf_and_blank_lines_do_not_close_a_slot():
    text = _handoff(preflight=f"\n{PREFLIGHT}\n\n").replace("\n", "\r\n")
    assert _preflight_open(text) and _code_open(text)


def test_each_slot_is_judged_alone():
    text = _handoff(code=f"### `a.py:1-1 (blob abc)`\n\n{FENCE}\nx\n{FENCE}")
    assert _preflight_open(text) and not _code_open(text)
    text = _handoff(preflight="3a CONFIRMED")
    assert _code_open(text) and not _preflight_open(text)


@pytest.mark.parametrize("text", [
    _handoff(task=QUOTE, preflight="3a CONFIRMED"),
    _handoff(task=f"Edit the line\n{PREFLIGHT}\nof the file.", preflight="3a CONFIRMED"),
    _handoff(preflight="3a CONFIRMED", code=QUOTE),
    _handoff(preflight=f"3a CONFIRMED\n\n{PREFLIGHT}"),
    _handoff(preflight=f"{FENCE}\n{PREFLIGHT}\n{FENCE}"),
    _handoff(preflight=f"Keeps {PREFLIGHT} in prose"),
    _handoff(preflight=""),
    _handoff(task=f"{FENCE}python\nnever closed"),
    "# Handoff: Task V300-1\n\n## Task\n\nno other section\n",
    "",
])
def test_a_filled_or_unreadable_preflight_is_not_open(text):
    assert not _preflight_open(text)


def test_a_quoted_slot_does_not_hide_an_open_one():
    assert _preflight_open(_handoff(task=QUOTE, code=QUOTE))


def _guard(tmp_path, text: str) -> Path:
    target = tmp_path / "task-V300-1-handoff.md"
    target.write_text(text, encoding="utf-8")
    return target


def test_guard_passes_when_there_is_no_handoff(tmp_path):
    task_handoff._refuse_filled(tmp_path / "absent.md")


@pytest.mark.parametrize("text", [
    _handoff(),
    _handoff(code="### `a.py:1-1 (blob abc)`"),
    _handoff(task=QUOTE),
])
def test_guard_lets_an_open_preflight_be_regenerated(tmp_path, text):
    task_handoff._refuse_filled(_guard(tmp_path, text))


@pytest.mark.parametrize("text", [
    _handoff(preflight="3a CONFIRMED"),
    _handoff(task=QUOTE, preflight="3a CONFIRMED"),
    _handoff(preflight="3a CONFIRMED", code=QUOTE),
    _handoff(task=f"{FENCE}python\nnever closed"),
    "not a handoff\n",
])
def test_guard_refuses_when_preflight_is_not_open(tmp_path, text):
    target = _guard(tmp_path, text)
    with pytest.raises(task_handoff.HandoffError, match="already filled"):
        task_handoff._refuse_filled(target)
    assert target.read_text(encoding="utf-8") == text
````

- [ ] **Step 2: Run them to make sure they fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py`
Expected: FAIL, `module 'task_handoff' has no attribute 'slot_open'` and `section_bounds`; the guard cases with a quoted marker or a filled Code fail on the old substring match.

- [ ] **Step 3: Implement**

In `scripts/dev/task_handoff.py`, replace `_fenced` with:

````python
def _scan_fences(lines: list[str]) -> tuple[list[bool], bool]:
    """(per line: opens, sits in or closes a fence; True when the last fence never closes)."""
    state = {"fence": None}
    fenced = [plan_lint.update_fence(line, state) for line in lines]
    return fenced, state["fence"] is not None


def _fenced(lines: list[str]) -> list[bool]:
    """Per line: True while it opens, sits in or closes a fenced block."""
    return _scan_fences(lines)[0]
````

Directly above `_refuse_filled`, add the two functions, and replace
`_refuse_filled` itself:

````python
def section_bounds(lines: list[str], name: str) -> tuple[int, int] | None:
    """0-based [start, end) of `## <name>`, heading included; None when absent or a fence never closes."""
    fenced, unclosed = _scan_fences(lines)
    if unclosed:
        return None
    heads = [i for i, line in enumerate(lines) if not fenced[i] and line.startswith("## ")]
    start = next((i for i in heads if lines[i].rstrip() == f"## {name}"), None)
    if start is None:
        return None
    return start, next((i for i in heads if i > start), len(lines))


def slot_open(text: str, section: str, marker: str) -> bool:
    """True when the section's own body is the marker line and nothing else."""
    lines = _lines(text)
    bounds = section_bounds(lines, section)
    if bounds is None:
        return False
    body = [line.strip() for line in lines[bounds[0] + 1:bounds[1]] if line.strip()]
    return body == [marker]


def _refuse_filled(target: Path) -> None:
    """Only an open Preflight may be overwritten; the Code slot is filled by script."""
    if not target.exists():
        return
    if not slot_open(target.read_text(encoding="utf-8"), "Preflight", PREFLIGHT_SLOT):
        raise HandoffError(f"{target} is already filled by /task-brief; delete it to regenerate")
````

A fenced marker needs no extra check: its fence lines are body lines too, so the
body is no longer the marker alone.

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_cli.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_locate.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_deliverables.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`; the gate exits 0.

- [ ] **Step 5: Commit**

Untagged: this fix stays if the execution half is reverted.

```bash
git add scripts/dev/task_handoff.py tests/dev/test_task_handoff_slots.py
git commit -m "fix(v258): fence-aware handoff slots, guard on Preflight alone"
```

### Task V258-18: `Code starts at line <n>` in Environment
**Model:** sonnet — one computed line, pinned against the rendered file.

**Files:**
- Modify: `scripts/dev/task_handoff.py`
- Modify: `tests/dev/test_task_handoff_slots.py`
- Modify: `tests/scripts/test_task_handoff_render.py`

**Interfaces:**
- Consumes: `section_bounds` and the helpers in `test_task_handoff_slots.py` (V258-17); `SECTIONS`, `_deliverable_line` (exist).
- Produces: the last line of the Environment section, `- Code starts at line <n>`, `n` being the 1-based line of the `## Code` heading in the file as rendered. Signature of `render_handoff` is unchanged here.

The number is computed by construction, never by searching the rendered text: a
task may quote a `## Code` line, and an unclosed fence in a task must not break
rendering. Every section before Code is already known, the added line is always
one line whatever its digits, and Code is last, so its own length plays no part.
The number is right for the file this script writes. `/task-brief` later replaces
the one-line Preflight slot with several lines, which moves Code down; keeping
the number right after that is the wording of V258-24, not this task.

- [ ] **Step 1: Write the failing tests**

Append to `tests/dev/test_task_handoff_slots.py`:

````python
LINE_PREFIX = "- Code starts at line "


def _render(task: str = "Do it.", environment: str = "- env\n", count: int = 1) -> list[str]:
    items = [task_handoff.Deliverable(f"D{n}", "x") for n in range(1, count + 1)]
    text = task_handoff.render_handoff(f"### Task V300-1: t\n\n{task}\n", items, environment)
    return text.split("\n")


def _named_line(lines: list[str]) -> int:
    return int(next(line for line in lines if line.startswith(LINE_PREFIX))[len(LINE_PREFIX):])


@pytest.mark.parametrize("kwargs", [
    {},
    {"task": QUOTE},
    {"task": "many\n" * 400},
    {"task": f"{FENCE}python\nnever closed"},
    {"environment": "- a\n- b\n- c\n"},
    {"environment": ""},
    {"count": 120},
])
def test_environment_names_the_line_of_the_code_heading(kwargs):
    lines = _render(**kwargs)
    number = _named_line(lines)
    assert lines[number - 1] == "## Code"
    assert lines[number:] == ["", CODE, ""]


def test_the_code_line_is_the_last_line_of_environment():
    lines = _render(environment="- a\n- b\n")
    start, end = task_handoff.section_bounds(lines, "Environment")
    body = [line for line in lines[start + 1:end] if line]
    assert body[:2] == ["- a", "- b"] and len(body) == 3
    assert body[2].startswith(LINE_PREFIX)


def test_a_task_quoting_the_code_line_does_not_move_it():
    lines = _render(task=f"Text:\n\n{LINE_PREFIX}3\n")
    start, end = task_handoff.section_bounds(lines, "Environment")
    number = _named_line(lines[start:end])
    assert lines[number - 1] == "## Code"
````

In `tests/scripts/test_task_handoff_render.py`, inside
`test_render_handoff_has_the_contract_layout`, replace the line
`    assert f"## Preflight\n\n{task_handoff.PREFLIGHT_SLOT}\n\n## Code" in text`
with the following (no new test: the `tooling` suite is nearly full):

````python
    assert f"- env line\n- Code starts at line {lines.index('## Code') + 1}\n\n## Preflight" in text
    assert f"## Preflight\n\n{task_handoff.PREFLIGHT_SLOT}\n\n## Code" in text
````

- [ ] **Step 2: Run them to make sure they fail**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_render.py
```

Expected: FAIL, `StopIteration` in `_named_line` and the render layout assertion.

- [ ] **Step 3: Implement**

In `scripts/dev/task_handoff.py`, add this constant below `CODE_SLOT`:

````python
CODE_LINE = "- Code starts at line {n}"
````

Replace `render_handoff` with the following (the three helpers go directly above it):

````python
def _block(name: str, body: str) -> str:
    return f"## {name}\n\n{body}"


def _with_code_line(environment: str, n: int) -> str:
    return "\n".join(filter(None, [environment.rstrip("\n"), CODE_LINE.format(n=n)]))


def _head(task_id: str, bodies: dict[str, str]) -> str:
    """Everything above `## Code`: the title and the other sections, in order."""
    blocks = [_block(name, bodies[name]) for name in SECTIONS if name != "Code"]
    return "\n\n".join([f"# Handoff: Task {task_id}", *blocks])


def render_handoff(task_text: str, deliverables: list[Deliverable], environment: str) -> str:
    """The handoff file: heading, then the SECTIONS in order; slots left for /task-brief."""
    heading = _TASK_HEADING_RE.match(task_text)
    if not heading:
        raise HandoffError("task text does not start with a `### Task <id>:` heading")
    bodies = {
        "Task": task_text.rstrip("\n"),
        "Deliverables": "\n".join(_deliverable_line(d) for d in deliverables),
        "Environment": _with_code_line(environment, 0),
        "Preflight": PREFLIGHT_SLOT,
    }
    # The head's line count, then a blank line, then the heading itself.
    code_line = _head(heading.group(1), bodies).count("\n") + 1 + 2
    bodies["Environment"] = _with_code_line(environment, code_line)
    return _head(heading.group(1), bodies) + "\n\n" + _block("Code", CODE_SLOT) + "\n"
````

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_render.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_cli.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`; the gate exits 0.

- [ ] **Step 5: Commit**

Untagged: the line is harmless alone and stays if the execution half is reverted.

```bash
git add scripts/dev/task_handoff.py tests/dev/test_task_handoff_slots.py tests/scripts/test_task_handoff_render.py
git commit -m "feat(v258): handoff Environment names the line Code starts at"
```

### Task V258-19: Code body from the `task` command
**Model:** sonnet — subprocess failure handling, every path pinned by a test.

**Files:**
- Modify: `scripts/dev/task_handoff.py`
- Create: `tests/dev/test_task_handoff_code.py`
- Modify: `tests/scripts/test_task_handoff_render.py`

**Interfaces:**
- Consumes: `python scripts/dev/context_pack.py task <index> <id> --root <worktree>` (V258-13b; `--root` is required): the excerpts on stdout as UTF-8 bytes, exit 0; exit 2 and exit 3 (nothing resolved) print `context_pack: <reason>` as one line on stderr. `_scan_fences`, `_head`, `_block`, `_with_code_line` (V258-17, V258-18).
- Produces: `CONTEXT_PACK: Path`, `CTX_TIMEOUT_S = 30`, `code_body(index: Path, task_id: str, worktree: Path) -> tuple[str, str]` (body or `CODE_SLOT`, `""` or reason), `render_handoff(task_text, deliverables, environment, code: str = CODE_SLOT) -> str`.

Rules:

- `context_pack` is never imported; a defect in it costs the Code excerpts and nothing else. `code_body` raises nothing for any child outcome.
- Non-zero exit, crash, missing script, timeout, and output that is empty, not UTF-8, or would break the handoff's structure (an unfenced `## ` line, a fence that never closes) all give `CODE_SLOT` and a one-line ASCII reason. ASCII because a Windows console may not print anything else, and the print happens after the file is written.
- The reason is that stderr line without its `context_pack: ` prefix. Any other stderr (a traceback) or none gives `context_pack exit <code>`, followed by the last stderr line when there is one.
- Output goes to temporary files, not pipes: on Windows `subprocess.run` waits on a pipe without a limit after a timeout when a grandchild (`git ls-files`) still holds it.

- [ ] **Step 1: Write the failing tests**

Create `tests/dev/test_task_handoff_code.py`:

````python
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
````

- [ ] **Step 2: Change the existing test**

In `tests/scripts/test_task_handoff_render.py`,
`test_render_handoff_has_the_contract_layout`, replace
`    assert text.endswith(f"## Code\n\n{task_handoff.CODE_SLOT}\n")` with:

````python
    assert text.endswith(f"## Code\n\n{task_handoff.CODE_SLOT}\n")
    filled = task_handoff.render_handoff(section, items, "- env line\n", "excerpt\n")
    assert filled == text.removesuffix(f"{task_handoff.CODE_SLOT}\n") + "excerpt\n"
````

- [ ] **Step 3: Run them to make sure they fail**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_code.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_render.py
```

Expected: FAIL, no attribute `CONTEXT_PACK` or `code_body`; `render_handoff` takes 3 positional arguments.

- [ ] **Step 4: Implement**

In `scripts/dev/task_handoff.py`:

Add `import tempfile` after `import sys`.

Below `CODE_LINE`, add:

````python
CONTEXT_PACK = Path(__file__).resolve().parent / "context_pack.py"  # run, never imported
CTX_TIMEOUT_S = 30
CTX_REASON_MAX = 200
CTX_REASON_PREFIX = "context_pack:"    # how it starts its one-line reason on stderr
````

Change `render_handoff`'s signature, docstring and last line; the rest stays:

````python
def render_handoff(task_text: str, deliverables: list[Deliverable], environment: str,
                   code: str = CODE_SLOT) -> str:
    """The handoff file: heading, then the SECTIONS in order; Preflight left for /task-brief."""
    heading = _TASK_HEADING_RE.match(task_text)
    if not heading:
        raise HandoffError("task text does not start with a `### Task <id>:` heading")
    bodies = {
        "Task": task_text.rstrip("\n"),
        "Deliverables": "\n".join(_deliverable_line(d) for d in deliverables),
        "Environment": _with_code_line(environment, 0),
        "Preflight": PREFLIGHT_SLOT,
    }
    # The head's line count, then a blank line, then the heading itself.
    code_line = _head(heading.group(1), bodies).count("\n") + 1 + 2
    bodies["Environment"] = _with_code_line(environment, code_line)
    return _head(heading.group(1), bodies) + "\n\n" + _block("Code", code.strip("\n")) + "\n"
````

Directly above `build_handoff`, add the child's functions:

````python
def _last_line(data: bytes) -> str:
    lines = [line.strip() for line in data.decode("utf-8", "replace").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _one_line(reason: str) -> str:
    """Printable on any console: one ASCII line, bounded."""
    flat = " ".join(reason.split())
    return flat.encode("ascii", "backslashreplace").decode("ascii")[:CTX_REASON_MAX]


def _exit_reason(returncode: int, line: str) -> str:
    """context_pack's own one-line reason; the exit code and whatever else it wrote otherwise."""
    reason = line.removeprefix(CTX_REASON_PREFIX).strip()
    if reason and line.startswith(CTX_REASON_PREFIX):
        return reason
    return f"context_pack exit {returncode}" + (f": {reason}" if reason else "")


def _run_context_pack(index: Path, task_id: str, worktree: Path) -> tuple[int, bytes, bytes]:
    """(exit code, stdout, stderr). Files, not pipes: a grandchild cannot outlast the timeout."""
    command = [sys.executable, str(CONTEXT_PACK), "task", str(index), task_id, "--root", str(worktree)]
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                              timeout=CTX_TIMEOUT_S, check=False)
        out.seek(0)
        err.seek(0)
        return done.returncode, out.read(), err.read()


def _breaks_sections(body: str) -> bool:
    """An unfenced `## ` line or an unclosed fence would end or swallow the Code section."""
    lines = _lines(body)
    fenced, unclosed = _scan_fences(lines)
    return unclosed or any(line.startswith("## ") and not inside for line, inside in zip(lines, fenced))


def _checked_body(returncode: int, out: bytes, err: bytes) -> tuple[str, str]:
    """(excerpts, "") when the output can be used, else ("", reason)."""
    if returncode != 0:
        return "", _exit_reason(returncode, _last_line(err))
    try:
        body = "\n".join(_lines(out.decode("utf-8"))).strip("\n")
    except UnicodeDecodeError:
        return "", "context_pack output is not UTF-8"
    if not body.strip():
        return "", "context_pack printed nothing"
    if _breaks_sections(body):
        return "", "context_pack output would break the handoff's sections"
    return body, ""


def code_body(index: Path, task_id: str, worktree: Path) -> tuple[str, str]:
    """(Code body, "") from context_pack.py, or (CODE_SLOT, one-line reason) on any failure."""
    if not CONTEXT_PACK.is_file():
        return CODE_SLOT, f"{CONTEXT_PACK.name} is missing"
    try:
        body, reason = _checked_body(*_run_context_pack(index, task_id, worktree))
    except subprocess.TimeoutExpired:
        body, reason = "", f"context_pack timed out after {CTX_TIMEOUT_S} s"
    except OSError as exc:
        body, reason = "", f"context_pack did not start: {exc}"
    return body or CODE_SLOT, _one_line(reason)
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_code.py
python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_cli.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_render.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`; the gate exits 0.

- [ ] **Step 6: Commit**

This commit carries the revert tag, so it holds nothing else. `main` does not call
`code_body` before V258-19b, so handoffs are unchanged so far.

```bash
git add scripts/dev/task_handoff.py tests/dev/test_task_handoff_code.py tests/scripts/test_task_handoff_render.py
git commit -m "feat(v258): handoff Code body from context_pack, not wired yet [ctx-execution]"
```

### Task V258-19b: Wire Code into the handoff, with the fallback line
**Model:** sonnet — wires one tested function into the CLI and its output contract.

**Files:**
- Modify: `scripts/dev/task_handoff.py`
- Modify: `tests/dev/test_task_handoff_code.py`
- Modify: `tests/scripts/test_task_handoff_cli.py`

**Interfaces:**
- Consumes: `code_body`, `render_handoff(..., code)` and the test helpers `fake`, `_write`, `_emit`, `EXCERPT`, `FENCE` (V258-19); `section_bounds`, `slot_open` (V258-17); the `task` command (V258-13b); `plan_lint.plan_files`, `plan_base`.
- Produces: `class Built(NamedTuple): path: Path; fallback: str`, `build_handoff(plan, task_id, worktree, attribution) -> Built`. Its only caller is `main`.

Rules:

- The child gets the plan's index (`plan_files(...)[0]`), whichever file of the plan was named, and the worktree as `--root`. It runs after the filled-Preflight guard.
- `main` prints `CTX-FALLBACK <plan base> <task id>: <reason>` only when there is a reason, before the path; the path stays the last line and the exit code stays 0.

- [ ] **Step 1: Write the failing tests**

In `tests/dev/test_task_handoff_code.py`, add `import subprocess` after
`import json`, then append:

````python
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
````

- [ ] **Step 2: Change the existing test**

In `tests/scripts/test_task_handoff_cli.py`,
`test_cli_writes_the_handoff_and_prints_its_path_last`: the demo index has no
`## Context refs`, so the real `context_pack.py` exits 2. Replace
`    assert Path(out.splitlines()[-1]) == _target(main)` with:

````python
    fallback, path = out.splitlines()
    prefix = f"CTX-FALLBACK {PLAN_BASE} V198-1: "
    assert fallback.startswith(prefix) and len(fallback) > len(prefix)
    assert Path(path) == _target(main)
````

and replace
`    assert task_handoff.PREFLIGHT_SLOT in text and task_handoff.CODE_SLOT in text`
with:

````python
    assert task_handoff.slot_open(text, "Preflight", task_handoff.PREFLIGHT_SLOT)
    assert task_handoff.slot_open(text, "Code", task_handoff.CODE_SLOT)
````

- [ ] **Step 3: Run them to make sure they fail**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_code.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_cli.py
```

Expected: FAIL; the new CLI tests find the slot marker under Code and no fallback line, and the existing one unpacks one line instead of two.

- [ ] **Step 4: Implement**

In `scripts/dev/task_handoff.py`:

In the module docstring, replace

````text
facts implementers used to probe for, and two slots /task-brief fills.
Prints the handoff's absolute path as its last line. Exit code 2, with a
````

with

````text
facts implementers used to probe for, a Preflight slot /task-brief fills, and
the Code excerpts context_pack.py cuts from the worktree. When it cannot, Code
keeps its slot and a `CTX-FALLBACK <plan> <id>: <reason>` line comes first.
Prints the handoff's absolute path as its last line. Exit code 2, with a
````

Directly above `build_handoff`, add:

````python
class Built(NamedTuple):
    path: Path
    fallback: str    # why Code kept its slot, or ""
````

Replace `build_handoff` and `main`:

````python
def build_handoff(plan: Path, task_id: str, worktree: Path, attribution: str) -> Built:
    """Locate, derive, render and write one task's handoff."""
    if not plan.is_file():
        raise HandoffError(f"plan file not found: {plan}")
    files = plan_lint.plan_files(plan.resolve())
    _, section = find_task(files, task_id)
    deliverables = derive_deliverables(section, task_id)
    paths = [path for _, path in files_paths(section)]
    branch = _git(worktree, "rev-parse", "--abbrev-ref", "HEAD")
    environment = environment_block(worktree.resolve(), branch, paths, attribution)
    target = handoff_path(main_checkout(worktree), plan, task_id)
    _refuse_filled(target)
    code, fallback = code_body(files[0], task_id, worktree.resolve())
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_handoff(section, deliverables, environment, code), encoding="utf-8")
    return Built(target, fallback)
````

````python
def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        built = build_handoff(args.plan, args.task_id, args.worktree, args.attribution)
    except HandoffError as exc:
        print(f"task_handoff: {exc}")
        return 2
    if built.fallback:
        print(f"CTX-FALLBACK {plan_base(args.plan)} {args.task_id}: {built.fallback}")
    print(built.path.resolve())
    return 0
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_task_handoff_code.py
python scripts/dev/testrun.py file tests/dev/test_task_handoff_slots.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_cli.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_render.py
python scripts/dev/testrun.py file tests/scripts/test_agent_cost_metrics.py
python scripts/dev/testrun.py file tests/hooks/test_handoff_wiring.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`; the gate exits 0.

- [ ] **Step 6: Commit**

This commit carries the revert tag too, so it holds nothing else. The execution
revert takes it before V258-19's.

```bash
git add scripts/dev/task_handoff.py tests/dev/test_task_handoff_code.py tests/scripts/test_task_handoff_cli.py
git commit -m "feat(v258): fill the handoff's Code, CTX-FALLBACK on failure [ctx-execution]"
```
