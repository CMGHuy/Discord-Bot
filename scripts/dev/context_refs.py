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
