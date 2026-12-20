"""Lint an implementation plan in one call -- replaces the ad-hoc validation scripts
plan writers used to improvise (see docs/claude/skills-tools.md, Plan writing).

    python scripts/dev/plan_lint.py [--resolve-refs] docs/superpowers/plans/<any file of the plan>

Checks the whole plan (a split plan's index and every part):
  * header: **Bump:**, **Edge:** (one of the four classes), **Spec:**
  * ## Parallelisation present
  * no file over 1500 lines
  * task ids unique; every ledger id has a ### Task and vice versa
  * plans above v145: **Model:** <tier> is the first line under every task
  * plans above v196: no task over 20 KB (UTF-8 bytes from its ### Task line to
    the next task, a `# `/`## ` heading outside a code fence, or end of its file)
  * every `Modify:` path exists (tracked or on disk) or is created by an earlier task
  * no leftover heredoc delimiter, no TBD / "similar to Task" placeholders
  * plans above v258: the `## Context refs` grammar; with --resolve-refs also that
    its paths, Python symbols and spec headings exist (once, when the index returns)

Prints one line per problem and a verdict; exit code 1 when anything failed.
"""
from __future__ import annotations

import importlib
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Callable

MAX_LINES = 1500
MAX_TASK_BYTES = 20_000  # decimal KB; about the p90 of v186-v194 (v196 spec)
CAPS_FROM = 196          # the task-size cap applies to plans above this; no cap on task count
REFS_ABOVE = 258         # the Context refs checks apply to plans above this
RESOLVE_FLAG = "--resolve-refs"
EDGES = ("expectancy", "harvest", "volume", "none (integrity)")
MODEL_TIERS = ("haiku", "sonnet", "opus")
TASK_RE = re.compile(r"^### Task ([A-Za-z0-9-]+)")
LEDGER_ROW_RE = re.compile(r"^\|\s*`?([A-Z][A-Za-z0-9-]*\d[a-z]?)`?\s*\|")
PATH_RE = re.compile(r"^- (Create|Modify):\s*`([^`:]+)")
PLACEHOLDER_RE = re.compile(r"\bTBD\b|[Ss]imilar to Task|^PLAN_TASK_EOF$")
PART_SUFFIX_RE = re.compile(r"_\d+[a-z]?(-[^.]*)?\.md$")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def plan_files(any_file: Path) -> list[Path]:
    """Every file of the plan `any_file` belongs to, index first."""
    base = PART_SUFFIX_RE.sub("", any_file.name).removesuffix(".md")
    siblings = [p for p in any_file.parent.glob("*.md")
                if PART_SUFFIX_RE.sub("", p.name).removesuffix(".md") == base]
    return sorted(siblings, key=_part_order)


def _part_order(path: Path) -> tuple[int, str, str]:
    """Index first, then parts by number (`_10` after `_7`), `b` after its part."""
    m = re.search(r"_(\d+)([a-z]?)(?:-[^.]*)?\.md$", path.name)
    return (int(m.group(1)), m.group(2), path.name) if m else (-1, "", path.name)


def plan_number(files: list[Path]) -> int:
    m = re.search(r"-v(\d+)-", files[0].name)
    return int(m.group(1)) if m else 0


def tracked_paths() -> set[str]:
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True,
                         check=False).stdout
    return set(out.splitlines())


def check_header(text: str) -> list[str]:
    problems = [f"header: missing **{field}:**"
                for field in ("Bump", "Edge", "Spec")
                if f"**{field}:**" not in text]
    edge = re.search(r"^\*\*Edge:\*\*\s*(.+)$", text, re.M)
    if edge and not edge.group(1).strip().startswith(EDGES):
        problems.append(f"header: Edge '{edge.group(1).strip()}' is not one of {EDGES}")
    if "## Parallelisation" not in text:
        problems.append("missing ## Parallelisation")
    return problems


def ledger_ids(text: str) -> list[str]:
    ids, section = [], ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section == "Task ledger":
            m = LEDGER_ROW_RE.match(line)
            if m:
                ids.append(m.group(1))
    return ids


def first_content_line(lines: list[str], start: int) -> str:
    for line in lines[start:]:
        if line.strip():
            return line.strip()
    return ""


def check_model_line(name: str, lines: list[str], i: int, task: str) -> list[str]:
    line = first_content_line(lines, i + 1)
    m = re.match(r"\*\*Model:\*\*\s*(\w+)", line)
    if not m or m.group(1) not in MODEL_TIERS:
        return [f"{name}: Task {task} -- first line is not **Model:** <haiku|sonnet|opus>"]
    return []


def check_paths(name: str, line: str, created: set[str], tracked: set[str]) -> list[str]:
    m = PATH_RE.match(line)
    if not m:
        return []
    kind, path = m.group(1), m.group(2).strip()
    if kind == "Create":
        created.add(path)
        return []
    if path not in tracked and path not in created and not Path(path).exists():
        return [f"{name}: Modify `{path}` is neither tracked nor created by an earlier task"]
    return []


def new_task_state(on: bool) -> dict:
    """Per-file state for the task byte budget; `on` is False below CAPS_FROM."""
    return {"on": on, "task": None, "bytes": 0, "fence": None}


def update_fence(line: str, state: dict) -> bool:
    """Track ``` / ~~~ code fences; True while `line` opens, sits in or closes one."""
    m = FENCE_RE.match(line)
    if not m:
        return state["fence"] is not None
    mark, rest = m.group(1), m.group(2).strip()
    if state["fence"] is None:
        state["fence"] = mark
    elif mark[0] == state["fence"][0] and len(mark) >= len(state["fence"]) and not rest:
        state["fence"] = None
    return True


def close_task(name: str, state: dict) -> list[str]:
    """Close the open task span; report it when it is over MAX_TASK_BYTES."""
    task, size = state["task"], state["bytes"]
    state["task"], state["bytes"], state["fence"] = None, 0, None
    if task and size > MAX_TASK_BYTES:
        return [f"{name}: Task {task} is {size / 1000:.1f} KB "
                f"(cap {MAX_TASK_BYTES // 1000} KB) -- split into two tasks, never compress"]
    return []


def track_task_bytes(name: str, line: str, state: dict) -> list[str]:
    """Add one line to the open task; a task, `# ` or `## ` heading closes it first."""
    if not state["on"]:
        return []
    in_fence = update_fence(line, state)
    m = TASK_RE.match(line)
    problems = []
    if m or (not in_fence and line.startswith(("# ", "## "))):
        problems = close_task(name, state)
    if m:
        state["task"] = m.group(1)
    if state["task"]:
        state["bytes"] += len(line.encode("utf-8")) + 1
    return problems


def scan_file(path: Path, ctx: dict) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    problems = []
    sizes = new_task_state(ctx["caps"])
    if len(lines) > MAX_LINES:
        problems.append(f"{path.name}: {len(lines)} lines (cap {MAX_LINES}) -- split, never compress")
    for i, line in enumerate(lines):
        problems += track_task_bytes(path.name, line, sizes)
        m = TASK_RE.match(line)
        if m:
            problems += record_task(path.name, m.group(1), ctx)
            if ctx["needs_model"]:
                problems += check_model_line(path.name, lines, i, m.group(1))
        problems += check_paths(path.name, line, ctx["created"], ctx["tracked"])
        if PLACEHOLDER_RE.search(line):
            problems.append(f"{path.name}:{i + 1}: placeholder or leftover delimiter: {line.strip()[:60]}")
    return problems + close_task(path.name, sizes)


def record_task(name: str, task: str, ctx: dict) -> list[str]:
    if task in ctx["tasks"]:
        return [f"{name}: Task {task} appears twice"]
    ctx["tasks"].append(task)
    return []


def check_ledger(ledger: list[str], tasks: list[str]) -> list[str]:
    if not ledger:
        return []
    missing = [t for t in ledger if t not in tasks]
    extra = [t for t in tasks if t not in ledger]
    problems = [f"ledger: no ### Task yet for {', '.join(missing)}"] if missing else []
    if extra:
        problems.append(f"ledger: tasks not in the ledger: {', '.join(extra)}")
    return problems


def _context_refs() -> ModuleType:
    """Imported here, not at the top: a broken leaf must not stop the other checks."""
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    return importlib.import_module("context_refs")


def _checkout(index: Path) -> Path:
    """The root of the checkout holding the index, or its folder when git knows none."""
    folder = index.resolve().parent
    done = subprocess.run(["git", "-C", str(folder), "rev-parse", "--show-toplevel"],
                          capture_output=True, text=True, encoding="utf-8", check=False)
    return Path(done.stdout.strip()) if done.returncode == 0 else folder


def _resolution_problems(refs: ModuleType, index: Path, head: str) -> list[str]:
    rows, _ = refs.parse_refs(head)
    link = refs.SPEC_LINK_RE.search(head)
    problems = []
    try:
        spec_text = (index.resolve().parent / link[1]).read_text(encoding="utf-8") if link else None
    except (OSError, UnicodeDecodeError):
        spec_text = None
    if spec_text is None:
        problems = ["context refs: the spec named in **Spec:** cannot be read"]
        rows = [row._replace(spec=()) for row in rows]
    return problems + refs.check_resolution(rows, _checkout(index), spec_text or "")


def refs_problems(index: Path, head: str, resolve: bool) -> list[str]:
    """Context refs problems: grammar always, existence only with `resolve`."""
    if plan_number([index]) <= REFS_ABOVE:
        return []
    try:
        refs = _context_refs()
    except Exception as exc:  # any defect in the leaf, a syntax error included
        return [f"context refs: not checked, cannot import context_refs: {exc}"]
    problems = _guarded(lambda: refs.check_grammar(head, ledger_ids(head)))
    if resolve:
        problems += _guarded(lambda: _resolution_problems(refs, index, head))
    return problems


def _guarded(check: Callable[[], list[str]]) -> list[str]:
    """`check`'s problems; a defect that raises in it is one problem, not a crash."""
    try:
        return check()
    except Exception as exc:
        return [f"context refs: check failed: {type(exc).__name__}: {exc}"]


def lint(any_file: Path, resolve_refs: bool = False) -> list[str]:
    files = plan_files(any_file)
    head = files[0].read_text(encoding="utf-8")
    ctx = {"tasks": [], "created": set(), "tracked": tracked_paths(),
           "needs_model": plan_number(files) > 145,
           "caps": plan_number(files) > CAPS_FROM}
    problems = check_header(head)
    for path in files:
        problems += scan_file(path, ctx)
    problems += check_ledger(ledger_ids(head), ctx["tasks"])
    problems += refs_problems(files[0], head, resolve_refs)
    return problems


def main(argv: list[str]) -> int:
    args = [arg for arg in argv[1:] if arg != RESOLVE_FLAG]
    if len(args) != 1 or not Path(args[0]).is_file():
        print(__doc__.strip().splitlines()[3].strip())
        return 2
    plan = Path(args[0])
    problems = lint(plan, resolve_refs=RESOLVE_FLAG in argv[1:])
    for p in problems:
        print(f"  {p}")
    files = plan_files(plan)
    verdict = "FAIL" if problems else "PASS"
    print(f"PLAN LINT: {verdict}  {len(files)} file(s), {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
