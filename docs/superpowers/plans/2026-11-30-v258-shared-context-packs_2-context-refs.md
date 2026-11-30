# v258 part 2 — `context_refs.py` and the refs lint

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)

Goal, constraints, contracts, parallelisation, commit tags and the ledger are in
the [index](2026-11-30-v258-shared-context-packs_0-index.md). This part builds the
leaf module task by task, in one file, then the lint that calls it. Every command
runs from the plan's worktree root.

# Phase 2 — context refs

### Task V258-6: Refs grammar
**Model:** sonnet — a small parser with a frozen grammar and exact tests.

**Files:**
- Create: `scripts/dev/context_refs.py`
- Create: `tests/dev/test_context_refs_grammar.py`

**Interfaces:**
- Consumes: nothing. This module imports nothing local, ever.
- Produces: `RefsError`, `CodeItem(path, symbol, new_file, new_symbol)`, `RefRow(task_id, part, code, spec, needs)`, `Marks(files, symbols)`, `parse_code_item(raw)`, `parse_refs(text) -> (rows, problems)`, `row_for(rows, task_id)`, `plan_marks(rows)`, `is_marked(item, marks)`. V258-10 reuses the private `_fenced(lines) -> list[bool]`.

Rules: fields split on ` | `, all present, `-` = empty; only `<id>b` falls back to
`<id>`; a marked file covers every symbol in it and a marked class covers its
members; `+` is plan-wide. The fence rule repeats `plan_lint.update_fence` on
purpose, because the leaf cannot import it.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_refs_grammar.py`

````python
"""context_refs.py parses the index's `## Context refs` block (V258-6)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

CodeItem = context_refs.CodeItem
ROW = ("V259-3 | part: 2b | code: pkg/x.py::build_row, +tests/test_x.py "
       "| spec: Data flow; Tests | needs: V259-1, V259-2b")


def _index(*rows: str, info: str = "text") -> str:
    body = "\n".join(rows)
    return f"# Plan\n\n## Context refs\n\n```{info}\n{body}\n```\n\n## Handoff\n\nnone\n"


def _row(task_id: str, code: str = "-"):
    rows, problems = context_refs.parse_refs(_index(f"{task_id} | part: 1 | code: {code} | spec: - | needs: -"))
    assert problems == []
    return rows[0]


def test_a_full_row_is_parsed():
    rows, problems = context_refs.parse_refs(_index(ROW))
    assert problems == []
    assert rows == [context_refs.RefRow(
        "V259-3", "2b",
        (CodeItem("pkg/x.py", "build_row", False, False), CodeItem("tests/test_x.py", None, True, False)),
        ("Data flow", "Tests"), ("V259-1", "V259-2b"))]


def test_every_field_empty_and_part_zero_and_blank_lines():
    rows, problems = context_refs.parse_refs(_index("", "V259-1 | part: 0 | code: - | spec: - | needs: -", "  "))
    assert problems == []
    assert rows == [context_refs.RefRow("V259-1", "0", (), (), ())]


@pytest.mark.parametrize(("raw", "item"), [
    ("a/b.py", CodeItem("a/b.py", None, False, False)),
    ("a/b.py::f", CodeItem("a/b.py", "f", False, False)),
    ("a/b.py::C.m", CodeItem("a/b.py", "C.m", False, False)),
    ("+a/b.py", CodeItem("a/b.py", None, True, False)),
    ("+a/b.py::C", CodeItem("a/b.py", "C", True, False)),
    ("a/b.py::+C.m", CodeItem("a/b.py", "C.m", False, True)),
    ("a\\b.py::f", CodeItem("a/b.py", "f", False, False)),
    ("s.scss::.card", CodeItem("s.scss", ".card", False, False)),
    ("s.scss::%box", CodeItem("s.scss", "%box", False, False)),
    ("s.scss::$gap-2", CodeItem("s.scss", "$gap-2", False, False)),
    ("s.scss::@mixin panel", CodeItem("s.scss", "@mixin panel", False, False)),
])
def test_code_item_forms(raw, item):
    assert context_refs.parse_code_item(raw) == item


@pytest.mark.parametrize("raw", ["", "+", "::f", "a.py::", "a.py::+", "a.py::f(x)", "a.py::a..b",
                                 "a.py::1x", "+a.py::+f", "++a.py", "`a.py`"])
def test_malformed_code_items_raise(raw):
    with pytest.raises(context_refs.RefsError):
        context_refs.parse_code_item(raw)


@pytest.mark.parametrize(("row", "needle"), [
    ("V259-1 | part: 1 | code: - | spec: -", "expected an id and 4 fields"),
    ("V259-1 | part: 1 | code: - | needs: - | spec: -", "expected `spec: <value>`"),
    ("V259-1 | part: 1 | code: | spec: - | needs: -", "expected `code: <value>`"),
    ("V259-1 | part: two | code: - | spec: - | needs: -", "part `two`"),
    ("V259-1 | part: 1 | code: a.py,, b.py | spec: - | needs: -", "an empty entry"),
    ("V259-1 | part: 1 | code: a.py::f( | spec: - | needs: -", "malformed symbol"),
    ("V259-1 | part: 1 | code: - | spec: - | needs: later", "needs `later`"),
    ("lower-1 | part: 1 | code: - | spec: - | needs: -", "does not start with a task id"),
])
def test_a_malformed_row_is_one_problem_and_the_rest_still_parse(row, needle):
    rows, problems = context_refs.parse_refs(_index(row, ROW))
    assert [r.task_id for r in rows] == ["V259-3"]
    assert len(problems) == 1 and needle in problems[0]


def test_a_duplicate_row_is_a_problem_and_the_first_wins():
    second = ROW.replace("part: 2b", "part: 3")
    rows, problems = context_refs.parse_refs(_index(ROW, second))
    assert [r.part for r in rows] == ["2b"]
    assert problems == ["context refs: duplicate row for V259-3"]


@pytest.mark.parametrize(("text", "needle"), [
    ("# Plan\n", "no `## Context refs` section"),
    ("# Plan\n\n```md\n## Context refs\n```\n", "no `## Context refs` section"),
    ("## Context refs\n\nnothing\n", "found 0"),
    (_index(ROW, info="python"), "found 0"),
    ("## Context refs\n\n```text\n" + ROW + "\n", "unclosed"),
    (_index(ROW).replace("## Handoff", "```text\n```\n\n## Handoff"), "found 2"),
])
def test_block_defects_give_no_rows_and_one_problem(text, needle):
    rows, problems = context_refs.parse_refs(text)
    assert rows == [] and len(problems) == 1 and needle in problems[0]


def test_crlf_index_parses():
    rows, problems = context_refs.parse_refs(_index(ROW).replace("\n", "\r\n"))
    assert problems == [] and rows[0].needs == ("V259-1", "V259-2b")


def test_row_for_falls_back_from_b_only():
    rows = [_row("V259-1"), _row("V259-2"), _row("V259-2b")]
    assert context_refs.row_for(rows, "V259-1b") is rows[0]
    assert context_refs.row_for(rows, "V259-2b") is rows[2]
    assert context_refs.row_for(rows, "V259-1c") is None
    assert context_refs.row_for(rows, "V259-9b") is None


def test_marks_are_plan_wide():
    rows = [_row("V259-1", "+new.py::C, old.py::+added"), _row("V259-2", "new.py::C.m, old.py::added")]
    marks = context_refs.plan_marks(rows)
    assert marks.files == {"new.py"} and marks.symbols == {("old.py", "added")}
    assert all(context_refs.is_marked(item, marks) for item in rows[1].code)


@pytest.mark.parametrize(("raw", "marked"), [
    ("new.py", True), ("new.py::anything", True), ("old.py::added", True), ("old.py::added.method", True),
    ("old.py", False), ("old.py::other", False), ("old.py::addedX", False), ("else.py::added", False),
])
def test_is_marked(raw, marked):
    marks = context_refs.Marks(frozenset({"new.py"}), frozenset({("old.py", "added")}))
    assert context_refs.is_marked(context_refs.parse_code_item(raw), marks) is marked
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py`
Expected: FAIL, `scripts/dev/context_refs.py` does not exist.

- [ ] **Step 3: Write** `scripts/dev/context_refs.py`

````python
"""Context refs: grammar, safe paths, symbol resolution, Markdown sections (v258).

A leaf: it imports nothing local, so a defect elsewhere cannot break it, and
plan_lint imports it only inside its refs check. Grammar and rules:
docs/claude/document-conventions.md, Context refs.
"""
from __future__ import annotations

import re
from typing import Iterable, NamedTuple, Sequence

REFS_HEADING = "## Context refs"
FIELDS = ("part", "code", "spec", "needs")
EMPTY = "-"
_NAME = r"[A-Za-z_$][\w$-]*"
ID_RE = re.compile(r"[A-Z][A-Za-z0-9-]*\d[a-z]?")
PART_RE = re.compile(r"\d+[a-z]?")
SYMBOL_RE = re.compile(rf"(?:@mixin |[.%$])?{_NAME}(?:\.{_NAME})*")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


class RefsError(Exception):
    """A ref that is malformed, unsafe or cannot be read."""


class CodeItem(NamedTuple):
    path: str
    symbol: str | None
    new_file: bool    # `+path` or `+path::Symbol`
    new_symbol: bool  # `path::+Symbol`


class RefRow(NamedTuple):
    task_id: str
    part: str
    code: tuple[CodeItem, ...]
    spec: tuple[str, ...]
    needs: tuple[str, ...]


class Marks(NamedTuple):
    files: frozenset[str]
    symbols: frozenset[tuple[str, str]]


def _clean_path(raw: str) -> str:
    path = raw.strip().replace("\\", "/")
    if not path or "`" in path or path.startswith("+"):
        raise RefsError(f"malformed path `{raw}`")
    return path


def parse_code_item(raw: str) -> CodeItem:
    """`path`, `path::Symbol`, `+path`, `+path::Symbol` or `path::+Symbol`."""
    text = raw.strip()
    new_file = text.startswith("+")
    path, separator, symbol = text.removeprefix("+").partition("::")
    new_symbol = symbol.startswith("+")
    symbol = symbol.removeprefix("+")
    if new_file and new_symbol:
        raise RefsError(f"`{text}`: mark the file or the symbol, not both")
    if separator and not SYMBOL_RE.fullmatch(symbol):
        raise RefsError(f"malformed symbol in `{text}`")
    return CodeItem(_clean_path(path), symbol if separator else None, new_file, new_symbol)


def _fence_step(line: str, open_mark: str | None) -> tuple[bool, str | None]:
    """(line opens, sits in or closes a fence; the fence mark open after it)."""
    match = FENCE_RE.match(line)
    if not match:
        return open_mark is not None, open_mark
    mark, rest = match.group(1), match.group(2).strip()
    if open_mark is None:
        return True, mark
    closes = mark[0] == open_mark[0] and len(mark) >= len(open_mark) and not rest
    return True, None if closes else open_mark


def _fenced(lines: Iterable[str]) -> list[bool]:
    flags, mark = [], None
    for line in lines:
        flag, mark = _fence_step(line, mark)
        flags.append(flag)
    return flags


def _refs_section(text: str) -> list[str] | None:
    lines = text.splitlines()
    plain = [i for i, flag in enumerate(_fenced(lines)) if not flag]
    start = next((i for i in plain if lines[i].rstrip() == REFS_HEADING), None)
    if start is None:
        return None
    end = next((i for i in plain if i > start and lines[i].startswith(("# ", "## "))), len(lines))
    return lines[start + 1:end]


def _text_blocks(lines: list[str]) -> tuple[list[list[str]], bool]:
    """Bodies of the section's ```text blocks; True when a fence is left open."""
    blocks: list[list[str]] = []
    mark, wanted = None, False
    for line in lines:
        before = mark
        _, mark = _fence_step(line, mark)
        if before is None and mark is not None:
            wanted = FENCE_RE.match(line).group(2).strip() == "text"
            if wanted:
                blocks.append([])
        elif mark is not None and wanted:
            blocks[-1].append(line)
    return blocks, mark is not None


def _pieces(value: str, separator: str) -> list[str]:
    if value == EMPTY:
        return []
    pieces = [piece.strip() for piece in value.split(separator)]
    if not all(pieces):
        raise RefsError("an empty entry (write `-` for an empty field)")
    return pieces


def _values(fields: list[str]) -> list[str]:
    if len(fields) != len(FIELDS):
        raise RefsError(f"expected an id and {len(FIELDS)} fields")
    values = []
    for name, field in zip(FIELDS, fields):
        label, colon, value = field.partition(":")
        if label.strip() != name or not colon or not value.strip():
            raise RefsError(f"expected `{name}: <value>`, found `{field.strip()}`")
        values.append(value.strip())
    return values


def _parse_row(line: str) -> RefRow:
    task_id, *fields = line.strip().split(" | ")
    if not ID_RE.fullmatch(task_id.strip()):
        raise RefsError("does not start with a task id")
    part, code, spec, needs = _values(fields)
    if not PART_RE.fullmatch(part):
        raise RefsError(f"part `{part}` is not a part suffix")
    ids = _pieces(needs, ",")
    bad = [need for need in ids if not ID_RE.fullmatch(need)]
    if bad:
        raise RefsError(f"needs `{bad[0]}` is not a task id")
    items = tuple(parse_code_item(piece) for piece in _pieces(code, ","))
    return RefRow(task_id.strip(), part, items, tuple(_pieces(spec, ";")), tuple(ids))


def _parse_rows(lines: list[str]) -> tuple[list[RefRow], list[str]]:
    rows: dict[str, RefRow] = {}
    problems: list[str] = []
    for line in filter(str.strip, lines):
        try:
            row = _parse_row(line)
        except RefsError as exc:
            problems.append(f"context refs: {exc}: {line.strip()[:60]}")
            continue
        if row.task_id in rows:
            problems.append(f"context refs: duplicate row for {row.task_id}")
        rows.setdefault(row.task_id, row)
    return list(rows.values()), problems


def parse_refs(text: str) -> tuple[list[RefRow], list[str]]:
    """Every well-formed row of `## Context refs`, and one problem per defect."""
    section = _refs_section(text)
    if section is None:
        return [], [f"context refs: no `{REFS_HEADING}` section"]
    blocks, unclosed = _text_blocks(section)
    if unclosed or len(blocks) != 1:
        found = "an unclosed fence" if unclosed else f"{len(blocks)}"
        return [], [f"context refs: expected one ```text block, found {found}"]
    return _parse_rows(blocks[0])


def row_for(rows: Sequence[RefRow], task_id: str) -> RefRow | None:
    """The task's row; a split `<id>b` without its own row uses `<id>`'s."""
    by_id = {row.task_id: row for row in rows}
    if task_id in by_id:
        return by_id[task_id]
    return by_id.get(task_id[:-1]) if task_id.endswith("b") else None


def plan_marks(rows: Sequence[RefRow]) -> Marks:
    """Everything any row marks with `+`; marks are plan-wide."""
    items = [item for row in rows for item in row.code]
    return Marks(
        frozenset(item.path for item in items if item.new_file),
        frozenset((item.path, item.symbol) for item in items if item.new_symbol and item.symbol))


def is_marked(item: CodeItem, marks: Marks) -> bool:
    """True when the plan creates the item: its file, its symbol or an enclosing symbol."""
    if item.path in marks.files:
        return True
    parts = (item.symbol or "").split(".")
    names = (".".join(parts[:count]) for count in range(1, len(parts) + 1))
    return any((item.path, name) in marks.symbols for name in names)
````

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/context_refs.py tests/dev/test_context_refs_grammar.py
git commit -m "feat(v258): context refs grammar (V258-6)"
```

### Task V258-7: Safe paths
**Model:** sonnet — path safety with a fixed rule list and a test per rule.

**Files:**
- Modify: `scripts/dev/context_refs.py`
- Create: `tests/dev/test_context_refs_paths.py`

**Interfaces:**
- Consumes: `RefsError`, `parse_code_item` (V258-6).
- Produces: `normalise_path(raw) -> str`, `listed_files(root) -> frozenset[str]`, `safe_path(root, rel, listed) -> Path`, `decode(data) -> str`. V258-10 reuses the private `_denied(rel) -> bool`.

Rules: backslashes become `/` before any check; containment is checked after
symlinks are resolved; a link inside the root must not reach a denied or unlisted
file either. Denials are by name, because `.env.example` and `data/universe/*`
are tracked. On Windows without symlink rights five tests skip; CI runs them.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_refs_paths.py`

````python
"""context_refs.py reads only files of the checkout that git lists and no rule denies (V258-7)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

RefsError = context_refs.RefsError
UNSAFE = ["/etc/passwd", "C:/x.py", "C:\\x.py", "c:x.py", "\\\\host\\share\\x.py", "//host/x.py",
          "../x.py", "a/../../x.py", "a\\..\\..\\x.py", "..", "a/..", "a.py:stream"]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo, ".gitignore", "ignored.py\n/.env\n")
    for rel in ("pkg/tracked.py", ".env.example", "pkg/.env.local", "data/universe/all.csv", "logs/kept.txt",
                "scripts/ops/ssh-hetzner.sh", "pkg/data/fine.py", "pkg/non-äscii.py"):
        _write(repo, rel)
    _git(repo, "add", "-f", ".")
    for rel in ("pkg/untracked.py", "ignored.py", ".env"):
        _write(repo, rel)
    return repo


def _safe(root: Path, rel: str) -> Path:
    return context_refs.safe_path(root, rel, context_refs.listed_files(root))


@pytest.mark.parametrize(("raw", "path"), [
    ("a/b.py", "a/b.py"), ("a\\b.py", "a/b.py"), ("./a//b.py", "a/b.py"), (" a/b.py ", "a/b.py"),
    (".claude/x.md", ".claude/x.md"), ("a/..b.py", "a/..b.py"),
])
def test_normalise_path(raw, path):
    assert context_refs.normalise_path(raw) == path


@pytest.mark.parametrize("raw", UNSAFE)
def test_normalise_path_refuses_what_could_leave_the_root(raw):
    with pytest.raises(RefsError, match="not relative to the checkout"):
        context_refs.normalise_path(raw)


@pytest.mark.parametrize("raw", ["", " ", ".", "./"])
def test_normalise_path_refuses_an_empty_path(raw):
    with pytest.raises(RefsError, match="malformed path"):
        context_refs.normalise_path(raw)


@pytest.mark.parametrize("raw", UNSAFE)
def test_the_grammar_refuses_unsafe_paths(raw):
    with pytest.raises(RefsError):
        context_refs.parse_code_item(raw)
    with pytest.raises(RefsError):
        context_refs.parse_code_item("+" + raw + "::f")


def test_code_items_carry_the_normalised_path():
    assert context_refs.parse_code_item(".\\pkg\\\\x.py::f").path == "pkg/x.py"


def test_listed_files_are_tracked_or_untracked_but_never_ignored(root):
    listed = context_refs.listed_files(root)
    assert {"pkg/tracked.py", "pkg/untracked.py", "pkg/non-äscii.py", ".env.example"} <= listed
    assert "ignored.py" not in listed and "" not in listed


def test_listed_files_outside_git_is_an_error(tmp_path):
    with pytest.raises(RefsError, match="not a git checkout"):
        context_refs.listed_files(tmp_path)


@pytest.mark.parametrize("rel", ["pkg/tracked.py", "pkg/untracked.py", "pkg\\tracked.py",
                                 "pkg/data/fine.py", "pkg/non-äscii.py"])
def test_safe_path_allows_listed_files(root, rel):
    target = _safe(root, rel)
    assert target.is_file() and target.is_relative_to(root.resolve())


@pytest.mark.parametrize("rel", [".env", ".env.example", ".ENV", "pkg/.env.local", "data/universe/all.csv",
                                 "DATA/universe/all.csv", "logs/kept.txt", "scripts/ops/ssh-hetzner.sh",
                                 "scripts\\ops\\ssh-hetzner.sh"])
def test_safe_path_denies_by_name_even_when_tracked(root, rel):
    with pytest.raises(RefsError, match="is denied"):
        _safe(root, rel)


@pytest.mark.parametrize("rel", ["ignored.py", "nope.py", "pkg", ".git/config"])
def test_safe_path_refuses_what_git_does_not_list(root, rel):
    with pytest.raises(RefsError, match="is not in the checkout"):
        _safe(root, rel)


@pytest.mark.parametrize("rel", UNSAFE)
def test_safe_path_refuses_unsafe_spellings(root, rel):
    with pytest.raises(RefsError):
        _safe(root, rel)


def test_a_listed_file_deleted_from_disk_is_missing(root):
    (root / "pkg" / "tracked.py").unlink()
    with pytest.raises(RefsError, match="is missing on disk"):
        _safe(root, "pkg/tracked.py")


def _link(link: Path, target: Path, directory: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("the OS refuses to create a symlink")


def test_a_symlink_out_of_the_root_is_refused(root, tmp_path):
    outside = tmp_path / "secret.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    _link(root / "pkg" / "link.py", outside)
    with pytest.raises(RefsError, match="resolves outside"):
        _safe(root, "pkg/link.py")


def test_a_path_through_a_linked_folder_out_of_the_root_is_refused(root, tmp_path):
    outside = tmp_path / "elsewhere"
    _write(outside, "x.py")
    _link(root / "pkg" / "linked", outside, directory=True)
    listed = context_refs.listed_files(root) | {"pkg/linked/x.py"}
    with pytest.raises(RefsError, match="resolves outside"):
        context_refs.safe_path(root, "pkg/linked/x.py", listed)


@pytest.mark.parametrize("target", [".env", "ignored.py", "data/universe/all.csv"])
def test_a_symlink_inside_the_root_cannot_reach_a_denied_or_ignored_file(root, target):
    _link(root / "pkg" / "link.py", root / target)
    with pytest.raises(RefsError, match="which no pack may read"):
        _safe(root, "pkg/link.py")


def test_decode():
    assert context_refs.decode("é\r\n".encode("utf-8")) == "é\r\n"
    assert context_refs.decode(b"\xef\xbb\xbfx") == "x"
    assert context_refs.decode(b"") == ""
    with pytest.raises(RefsError, match="not UTF-8"):
        context_refs.decode(b"ab\xff")
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_refs_paths.py`
Expected: FAIL, the new functions do not exist.

- [ ] **Step 3: Edit the top of** `scripts/dev/context_refs.py`

Replace

````python
import re
from typing import Iterable, NamedTuple, Sequence
````

with

````python
import re
import subprocess
from pathlib import Path
from typing import Iterable, NamedTuple, Sequence
````

Replace

````python
    return CodeItem(_clean_path(path), symbol if separator else None, new_file, new_symbol)
````

with

````python
    return CodeItem(normalise_path(path), symbol if separator else None, new_file, new_symbol)
````

Remove `_clean_path` (the whole function); `normalise_path` replaces it.

- [ ] **Step 4: Append to the end of the same file**, after two blank lines

````python
DENIED_FOLDERS = ("data", "logs")
DENIED_FILES = ("scripts/ops/ssh-hetzner.sh",)


def normalise_path(raw: str) -> str:
    """A repo-relative path with `/` separators; RefsError when it could leave the root."""
    path = raw.strip().replace("\\", "/")
    parts = [part for part in path.split("/") if part not in ("", ".")]
    if path.startswith("/") or ":" in path or ".." in parts:
        raise RefsError(f"path `{raw}` is not relative to the checkout")
    if not parts or "`" in path or path.startswith("+"):
        raise RefsError(f"malformed path `{raw}`")
    return "/".join(parts)


def listed_files(root: Path) -> frozenset[str]:
    """Files git tracks, plus untracked files it does not ignore."""
    done = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True, check=False)
    if done.returncode != 0:
        raise RefsError(f"not a git checkout: {root}")
    return frozenset(done.stdout.decode("utf-8", "replace").split("\0")) - {""}


def _denied(rel: str) -> bool:
    """Excluded by name: some of these files are tracked, so git alone does not exclude them."""
    parts = rel.casefold().split("/")
    return (parts[-1].startswith(".env") or (len(parts) > 1 and parts[0] in DENIED_FOLDERS)
            or "/".join(parts) in DENIED_FILES)


def safe_path(root: Path, rel: str, listed: frozenset[str]) -> Path:
    """The resolved file of a ref; RefsError when it is not one a pack may read."""
    name = normalise_path(rel)
    if _denied(name):
        raise RefsError(f"`{name}` is denied")
    if name not in listed:
        raise RefsError(f"`{name}` is not in the checkout")
    base = root.resolve()
    target = (base / name).resolve()
    if not target.is_relative_to(base):
        raise RefsError(f"`{name}` resolves outside the checkout")
    inner = target.relative_to(base).as_posix()
    if inner.casefold() != name.casefold() and (_denied(inner) or inner not in listed):
        raise RefsError(f"`{name}` links to `{inner}`, which no pack may read")
    if not target.is_file():
        raise RefsError(f"`{name}` is missing on disk")
    return target


def decode(data: bytes) -> str:
    """UTF-8 text without a leading BOM; RefsError for anything else."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise RefsError(f"not UTF-8 text (byte {exc.start})") from exc
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_refs_paths.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_refs.py tests/dev/test_context_refs_paths.py
git commit -m "feat(v258): safe paths for context refs (V258-7)"
```

### Task V258-8: Python symbols and outline
**Model:** sonnet — ast resolution with pinned spans and duplicate rules.

**Files:**
- Modify: `scripts/dev/context_refs.py`
- Create: `tests/dev/test_context_refs_python.py`

**Interfaces:**
- Consumes: `RefsError` (V258-6).
- Produces: `Span(start, end)` (1-based, inclusive), `Match(span, signature, others)`, `resolve_python(text, symbol) -> Match | None`, `outline_python(text) -> list[tuple[Span, str]]`. Both functions raise `RefsError` when the text does not parse.

Rules: decorators belong to the span; line numbers are those of `splitlines()`; a
dotted path must match whole; a bare name takes module level first, then the first
in source order, and the other hits are `others`. Module and class constants
resolve too; a function's locals do not.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_refs_python.py`

````python
"""context_refs.py resolves Python symbols with ast, decorators included (V258-8)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

Span = context_refs.Span
SOURCE = '''\
"""Módulo."""
LIMIT = 3
RATE: float = 0.5


class First:
    """Doc."""
    size = 1

    def run(self):
        return 1

    @property
    def value(self):
        return self._v

    @value.setter
    def value(self, v):
        self._v = v


@register(
    "x",
)
class Second:
    def run(
        self,
        n: int,
    ) -> int:
        def helper():
            return n
        return helper()


@cache
async def fetch(url):
    local = 1
    return local


if LIMIT:
    def run():
        return 2
'''


@pytest.mark.parametrize(("symbol", "span", "signature"), [
    ("LIMIT", (2, 2), (2, 2)),
    ("RATE", (3, 3), (3, 3)),
    ("First", (6, 19), (6, 6)),
    ("First.run", (10, 11), (10, 10)),
    ("First.size", (8, 8), (8, 8)),
    ("Second", (22, 32), (22, 25)),
    ("Second.run", (26, 32), (26, 29)),
    ("Second.run.helper", (30, 31), (30, 30)),
    ("helper", (30, 31), (30, 30)),
    ("fetch", (35, 38), (35, 36)),
])
def test_symbol_spans(symbol, span, signature):
    match = context_refs.resolve_python(SOURCE, symbol)
    assert match == context_refs.Match(Span(*span), Span(*signature), ())


def test_a_property_setter_shares_its_dotted_path_and_is_listed():
    match = context_refs.resolve_python(SOURCE, "First.value")
    assert match.span == Span(13, 15) and match.others == (Span(17, 19),)


def test_a_bare_name_prefers_module_level_even_inside_an_if():
    match = context_refs.resolve_python(SOURCE, "run")
    assert match.span == Span(42, 43)
    assert match.others == (Span(10, 11), Span(26, 32))


def test_a_bare_method_name_takes_the_first_match_and_lists_the_rest():
    text = "class A:\n    def go(self): pass\n\nclass B:\n    def go(self): pass\n"
    match = context_refs.resolve_python(text, "go")
    assert match.span == Span(2, 2) and match.others == (Span(5, 5),)


@pytest.mark.parametrize("symbol", ["missing", "First.missing", "Third.run", "local", "fetch.local", "register"])
def test_an_absent_symbol_is_none(symbol):
    assert context_refs.resolve_python(SOURCE, symbol) is None


@pytest.mark.parametrize("text", ["def broken(:\n", "x = 1\0\n"])
def test_unparsable_source_is_a_refs_error(text):
    with pytest.raises(context_refs.RefsError, match="not parsable as Python"):
        context_refs.resolve_python(text, "x")
    with pytest.raises(context_refs.RefsError):
        context_refs.outline_python(text)


@pytest.mark.parametrize("text", [
    "def one_line(): return 1\n",
    "try:\n    import x\nexcept ImportError:\n    def one_line(): return 1\n",
    "match 1:\n    case 1:\n        def one_line(): return 1\n",
])
def test_a_definition_in_any_compound_statement_is_found(text):
    match = context_refs.resolve_python(text, "one_line")
    line = text.count("\n")
    assert match == context_refs.Match(Span(line, line), Span(line, line), ())


@pytest.mark.parametrize("newline", ["\r\n", "\r"])
def test_line_numbers_do_not_depend_on_the_newline(newline):
    match = context_refs.resolve_python(SOURCE.replace("\n", newline), "fetch")
    assert match.span == Span(35, 38)


def test_a_form_feed_counts_as_the_line_splitlines_makes_of_it():
    text = "a = 1\n\x0c\ndef f():\n    pass\n"
    match = context_refs.resolve_python(text, "f")
    assert text.splitlines()[match.span.start - 1] == "def f():"


def test_the_outline_lists_constants_classes_functions_and_methods():
    outline = context_refs.outline_python(SOURCE)
    assert [line for _, line in outline] == [
        "LIMIT = 3", "RATE: float = 0.5", "class First:", "    def run(self):", "    def value(self):",
        "    def value(self, v):", "class Second:", "    def run(", "async def fetch(url):", "    def run():"]
    assert outline[2][0] == Span(6, 19) and outline[6][0] == Span(22, 32)


def test_the_outline_of_an_empty_file_is_empty():
    assert context_refs.outline_python("") == []
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_refs_python.py`
Expected: FAIL, the new functions do not exist.

- [ ] **Step 3: Edit the top of** `scripts/dev/context_refs.py`

Replace

````python
import re
import subprocess
````

with

````python
import ast
import re
import subprocess
````

Replace

````python
from typing import Iterable, NamedTuple, Sequence
````

with

````python
from typing import Iterable, Iterator, NamedTuple, Sequence
````

- [ ] **Step 4: Append to the end of the same file**, after two blank lines

````python
class Span(NamedTuple):
    start: int  # 1-based, inclusive
    end: int


class Match(NamedTuple):
    span: Span
    signature: Span
    others: tuple[Span, ...]


class _PyDef(NamedTuple):
    name: str       # dotted path from the module
    node: ast.stmt
    top: bool       # at module level
    in_function: bool


_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_DEFINITIONS = (*_FUNCTIONS, ast.ClassDef)


def _parse_python(text: str) -> ast.Module:
    """ast of the text with `splitlines()` line numbers, the ones excerpts use."""
    try:
        return ast.parse("\n".join(text.splitlines()))
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise RefsError(f"not parsable as Python: {exc}") from exc


def _assigned(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, ast.AnnAssign):
        targets = [node.target]
    else:
        return []
    return [target.id for target in targets if isinstance(target, ast.Name)]


def _definitions(node: ast.AST, prefix: str = "", in_function: bool = False) -> Iterator[_PyDef]:
    """Functions, classes and module- or class-level names, in source order."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _DEFINITIONS):
            name = f"{prefix}{child.name}"
            yield _PyDef(name, child, not prefix, in_function)
            yield from _definitions(child, f"{name}.", in_function or isinstance(child, _FUNCTIONS))
        elif isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)):
            for name in [] if in_function else _assigned(child):
                yield _PyDef(f"{prefix}{name}", child, not prefix, in_function)
            yield from _definitions(child, prefix, in_function)


def _node_start(node: ast.stmt) -> int:
    return min([node.lineno, *(d.lineno for d in getattr(node, "decorator_list", []))])


def _node_span(node: ast.stmt) -> Span:
    return Span(_node_start(node), node.end_lineno)


def _signature(node: ast.stmt) -> Span:
    """Decorators to the last line before the body; an assignment's first line."""
    start = _node_start(node)
    if not isinstance(node, _DEFINITIONS):
        return Span(start, start)
    return Span(start, max(node.lineno, _node_start(node.body[0]) - 1))


def resolve_python(text: str, symbol: str) -> Match | None:
    """A dotted path must match whole; a bare name takes module level first, then source order."""
    found = list(_definitions(_parse_python(text)))
    if "." in symbol:
        hits = [d for d in found if d.name == symbol]
    else:
        named = [d for d in found if d.name.rpartition(".")[2] == symbol]
        hits = sorted(named, key=lambda d: not d.top)
    if not hits:
        return None
    first, *rest = (d.node for d in hits)
    return Match(_node_span(first), _signature(first), tuple(_node_span(node) for node in rest))


def outline_python(text: str) -> list[tuple[Span, str]]:
    """Functions, classes, methods and module constants, each with its first signature line."""
    lines = text.splitlines()
    shown = [d for d in _definitions(_parse_python(text))
             if not d.in_function and (d.top or isinstance(d.node, _DEFINITIONS))]
    return [(_node_span(d.node), lines[d.node.lineno - 1].rstrip()) for d in shown]
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_refs_python.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_paths.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_refs.py tests/dev/test_context_refs_python.py
git commit -m "feat(v258): Python symbol resolution for context refs (V258-8)"
```

