"""Write the task-implementer handoff file for one plan task (v199 spec, section 1).

    python scripts/dev/task_handoff.py <plan file> <task id> --worktree <path> --attribution "<line>"

The handoff carries the task text verbatim, numbered deliverables D1..Dn
derived from the task's **Files:** clause and `- [ ]` steps, the environment
facts implementers used to probe for, a Preflight slot /task-brief fills, and
the Code excerpts context_pack.py cuts from the worktree. When it cannot, Code
keeps its slot and a `CTX-FALLBACK <plan> <id>: <reason>` line comes first.
Prints the handoff's absolute path as its last line. Exit code 2, with a
one-line reason, when the task is missing, duplicated, or yields no
deliverables.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

# scripts/dev is sys.path[0] when run directly, but not when a test loads this
# file via spec_from_file_location (same reason as testrun.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import plan_lint  # noqa: E402
import testrun  # noqa: E402

SECTIONS = ("Task", "Deliverables", "Environment", "Preflight", "Code")
PREFLIGHT_SLOT = "<!-- task-brief: fill Preflight -->"
CODE_SLOT = "<!-- task-brief: fill Code -->"
CODE_LINE = "- Code starts at line {n}"
CONTEXT_PACK = Path(__file__).resolve().parent / "context_pack.py"  # run, never imported
CTX_TIMEOUT_S = 30
CTX_REASON_MAX = 200
CTX_REASON_PREFIX = "context_pack:"    # how it starts its one-line reason on stderr
REPORT_PREFIX = "DELIVERABLES:"
IMPLEMENTER_STATES = ("done", "deviated")
REVIEWER_STATES = ("done", "missing", "different")
NO_HANDOFF_LINE = f"{REPORT_PREFIX} n/a (no handoff)"
SECTION_ENDS = ("### Task ", "# ", "## ")


class HandoffError(Exception):
    """A plan or task no handoff can be built from; main() exits 2 with it."""


def _lines(text: str) -> list[str]:
    return text.replace("\r\n", "\n").split("\n")


def _scan_fences(lines: list[str]) -> tuple[list[bool], bool]:
    """(per line: opens, sits in or closes a fence; True when the last fence never closes)."""
    state = {"fence": None}
    fenced = [plan_lint.update_fence(line, state) for line in lines]
    return fenced, state["fence"] is not None


def _fenced(lines: list[str]) -> list[bool]:
    """Per line: True while it opens, sits in or closes a fenced block."""
    return _scan_fences(lines)[0]


def _starts(lines: list[str], fenced: list[bool], task_id: str) -> list[int]:
    heading = re.compile(rf"^### Task {re.escape(task_id)}:")
    return [i for i, line in enumerate(lines) if not fenced[i] and heading.match(line)]


def task_section(text: str, task_id: str) -> str | None:
    """The `### Task <id>:` section of one plan file, or None; first match wins."""
    lines = _lines(text)
    fenced = _fenced(lines)
    starts = _starts(lines, fenced, task_id)
    if not starts:
        return None
    start = starts[0]
    end = next((i for i in range(start + 1, len(lines))
                if not fenced[i] and lines[i].startswith(SECTION_ENDS)), len(lines))
    return "\n".join(lines[start:end]).rstrip("\n") + "\n"


def _hits(path: Path, task_id: str) -> int:
    lines = _lines(path.read_text(encoding="utf-8"))
    return len(_starts(lines, _fenced(lines), task_id))


def find_task(files: list[Path], task_id: str) -> tuple[Path, str]:
    """The one file holding `### Task <id>:` and its section; HandoffError otherwise."""
    holders = [path for path in files for _ in range(_hits(path, task_id))]
    if not holders:
        names = ", ".join(path.name for path in files)
        raise HandoffError(f"task {task_id} not found in: {names}")
    if len(holders) > 1:
        names = ", ".join(path.name for path in holders)
        raise HandoffError(f"task {task_id} appears {len(holders)} times, in: {names}")
    path = holders[0]
    return path, task_section(path.read_text(encoding="utf-8"), task_id)


def plan_base(plan: Path) -> str:
    """The plan's file stem without a split-plan `_<n>-<slug>` suffix."""
    return plan_lint.PART_SUFFIX_RE.sub("", plan.name).removesuffix(".md")


FILES_LABEL = "**Files:**"
FILES_VERBS = ("modify", "create", "update", "test", "delete")
STEP_MARK = "- [ ]"
NEGATIVE_WORDS = ("remain", "unchanged")
PYTHON_FENCES = ("python", "py")
_BACKTICK_RE = re.compile(r"`[^`]*`")
_CLAUSE_BREAK_RE = re.compile(r"`[^`]*`|;|\.(?=\s|$)")
_VERB_OR_SPAN_RE = re.compile(r"`([^`]+)`|\b(" + "|".join(FILES_VERBS) + r")\b", re.IGNORECASE)
_LINE_RANGE_RE = re.compile(r":\d+(?:-\d+)?$")
_PATH_CHARS_RE = re.compile(r"[\w.\-/\\]+")
_TEST_DEF_RE = re.compile(r"^\s*(?:async\s+)?def (test_\w+)\s*\(")


class Deliverable(NamedTuple):
    id: str    # "D3", or "D3.2" for the second test of step D3
    text: str


def _files_text(lines: list[str], fenced: list[bool]) -> str:
    """The first **Files:** paragraph outside a fence as one string; bullets start clauses."""
    for i, line in enumerate(lines):
        if fenced[i] or not line.startswith(FILES_LABEL):
            continue
        parts = [line[len(FILES_LABEL):]]
        for j in range(i + 1, len(lines)):
            nxt = lines[j]
            if fenced[j] or not nxt.strip() or nxt.startswith("**"):
                break
            parts.append(("; " if nxt.lstrip().startswith("- ") else " ") + nxt.strip())
        return "".join(parts)
    return ""


def _clauses(text: str) -> list[str]:
    """Split at `;` and sentence ends, never inside a backticked span."""
    clauses, start = [], 0
    for m in _CLAUSE_BREAK_RE.finditer(text):
        if m.group(0).startswith("`"):
            continue
        clauses.append(text[start:m.start()])
        start = m.end()
    clauses.append(text[start:])
    return [c.strip() for c in clauses if c.strip()]


def _is_negative(clause: str) -> bool:
    """`Existing ...` or `... remain/unchanged ...` names files the task must not change."""
    prose = _BACKTICK_RE.sub("", clause).lstrip("- ").strip().lower()
    return prose.startswith("existing") or any(word in prose for word in NEGATIVE_WORDS)


def _as_path(span: str) -> str | None:
    path = _LINE_RANGE_RE.sub("", span.strip())
    if _PATH_CHARS_RE.fullmatch(path) and ("/" in path or "." in path):
        return path
    return None


def _clause_paths(clause: str) -> list[tuple[str, str]]:
    if _is_negative(clause):
        return []
    verb, found = None, []
    for m in _VERB_OR_SPAN_RE.finditer(clause):
        if m.group(2):
            verb = m.group(2)
        elif verb and _as_path(m.group(1)):
            found.append((verb, _as_path(m.group(1))))
    return found


def files_paths(section: str) -> list[tuple[str, str]]:
    """(verb as written, path) for every path the task's **Files:** clause names."""
    lines = _lines(section)
    text = _files_text(lines, _fenced(lines))
    return [pair for clause in _clauses(text) for pair in _clause_paths(clause)]


def _is_python(info: str) -> bool:
    words = info.split()
    return bool(words) and words[0].lower() in PYTHON_FENCES


def _steps(lines: list[str]) -> list[tuple[str, list[str]]]:
    """(step text, [test names]) for every `- [ ]` line outside a fence."""
    state, info, steps = {"fence": None}, "", []
    for line in lines:
        opening = plan_lint.FENCE_RE.match(line) if state["fence"] is None else None
        in_fence = plan_lint.update_fence(line, state)
        if opening:
            info = opening.group(2)
        elif not in_fence and line.lstrip().startswith(STEP_MARK):
            steps.append((line.lstrip()[len(STEP_MARK):].strip(), []))
        elif in_fence and steps and _is_python(info):
            match = _TEST_DEF_RE.match(line)
            if match:
                steps[-1][1].append(match.group(1))
    return steps


def derive_deliverables(section: str, task_id: str) -> list[Deliverable]:
    """D1..Dn: Files paths first, then steps, each step's tests as Dn.k sub-items."""
    items = [Deliverable(f"D{n}", f"{verb} `{path}`")
             for n, (verb, path) in enumerate(files_paths(section), 1)]
    number = len(items)
    for text, tests in _steps(_lines(section)):
        number += 1
        items.append(Deliverable(f"D{number}", text))
        items += [Deliverable(f"D{number}.{k}", name) for k, name in enumerate(tests, 1)]
    if not items:
        raise HandoffError(f"no deliverables derivable for {task_id}")
    return items


DB_PREFIXES = (
    "alembic",
    "swingbot/core/db/",
    "swingbot/core/infra/expectancy_attribution_store.py",
    "swingbot/core/infra/gate_counterfactual_store.py",
    "swingbot/core/marketdata/data_store.py",
    "swingbot/core/marketdata/history_store.py",
    "swingbot/core/planning/plan_store.py",
    "swingbot/core/scanning/progress_store.py",
    "tests/db/",
)
FRONTEND_PREFIXES = ("frontend/",)
TEST_DB_URL = testrun.TEST_DB_URL_DEFAULT
TEST_DB_CONTAINER = "swing-db"
TEST_DB_SERVICE = "db"
NG_TEST_WRAPPER = "frontend/scripts/ng-test.mjs"
MAX_IMAGE_READS = 4
_TASK_HEADING_RE = re.compile(r"^### Task ([A-Za-z0-9-]+):")


def _normal(path: str) -> str:
    return path.replace("\\", "/").removeprefix("./")


def needs_db(paths) -> bool:
    return any(_normal(p).startswith(DB_PREFIXES) for p in paths)


def needs_frontend(paths) -> bool:
    return any(_normal(p).startswith(FRONTEND_PREFIXES) for p in paths)


def _base_lines(wt: str, branch: str, attribution: str) -> list[str]:
    return [
        f"- Worktree: `{wt}` on branch `{branch}`. Use absolute paths and `git -C {wt}`; never `cd`.",
        f"- Tests: `python {wt}/scripts/dev/testrun.py file {wt}/<test file>`; never the full suite, never `fast`.",
        "- Complexity: `python -m radon cc -s -n C <changed .py files>` prints nothing; "
        f"`git -C {wt} add` new files, then `python {wt}/scripts/dev/complexity_gate.py` exits 0.",
        f"- Every commit message ends with: `{attribution}`",
        "- These facts are settled; do not probe them again.",
    ]


def _db_lines() -> list[str]:
    return [
        f"- Database: tests use the one shared local server (compose service `{TEST_DB_SERVICE}`, "
        f"container `{TEST_DB_CONTAINER}`, 127.0.0.1:56789). The fixtures log in with `.env`'s credentials "
        "themselves (`scripts/dev/swing_db.py`); you may read `.env`'s database values, never print, log or quote them. "
        "They create their own databases on it; never create a container or a database by hand.",
        "- If that server is unreachable, return `BLOCKED:`; the controller owns the containers and `/replicate-prod-db`.",
    ]


def _frontend_lines(wt: str) -> list[str]:
    return [
        f"- Frontend tests: `node {wt}/{NG_TEST_WRAPPER} {wt}/frontend --include <spec path under frontend/>` "
        "(no `cd`, no `npx`). A 60 s start timeout under load is cured by one re-run.",
        f"- UI checks: run `node {wt}/frontend/scripts/layout-audit.mjs --base http://localhost:1234` first and "
        "work from its findings. Screenshots are clipped to a named element: "
        f"`node {wt}/frontend/scripts/browse.mjs shots --path <route> --clip <css selector>`. "
        f"At most {MAX_IMAGE_READS} image reads per task; needing more is `BLOCKED:` with the reason.",
    ]


def environment_block(worktree: Path, branch: str, paths: list[str], attribution: str) -> str:
    """The handoff's Environment body: base facts, plus DB/frontend lines by path prefix."""
    wt = worktree.as_posix()
    lines = _base_lines(wt, branch, attribution)
    if needs_db(paths):
        lines += _db_lines()
    if needs_frontend(paths):
        lines += _frontend_lines(wt)
    return "\n".join(lines) + "\n"


def _deliverable_line(item: Deliverable) -> str:
    indent = "  " if "." in item.id else ""
    return f"{indent}- {item.id} {item.text}"


def _block(name: str, body: str) -> str:
    return f"## {name}\n\n{body}"


def _with_code_line(environment: str, n: int) -> str:
    return "\n".join(filter(None, [environment.rstrip("\n"), CODE_LINE.format(n=n)]))


def _head(task_id: str, bodies: dict[str, str]) -> str:
    """Everything above `## Code`: the title and the other sections, in order."""
    blocks = [_block(name, bodies[name]) for name in SECTIONS if name != "Code"]
    return "\n\n".join([f"# Handoff: Task {task_id}", *blocks])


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


def handoff_path(main_root: Path, plan: Path, task_id: str) -> Path:
    """Where a task's handoff lives: the main checkout's gitignored .superpowers/sdd/."""
    return main_root / ".superpowers" / "sdd" / plan_base(plan) / f"task-{task_id}-handoff.md"


def _git(start: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(start), *args], capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise HandoffError(f"not a git checkout: {start}")
    return done.stdout.strip()


def main_checkout(start: Path) -> Path:
    """The main checkout's root, from any of its worktrees (via --git-common-dir)."""
    common = Path(_git(start, "rev-parse", "--git-common-dir"))
    if not common.is_absolute():
        common = start / common
    return common.resolve().parent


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


class Built(NamedTuple):
    path: Path
    fallback: str    # why Code kept its slot, or ""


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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="task_handoff.py", description="Write one task's handoff file.")
    parser.add_argument("plan", type=Path, help="any file of the plan (index or part)")
    parser.add_argument("task_id", help="exact task id, e.g. V199-5")
    parser.add_argument("--worktree", type=Path, required=True, help="the implementer's worktree")
    parser.add_argument("--attribution", required=True, help="commit attribution line")
    return parser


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


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
