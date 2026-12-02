"""Context refs: grammar, safe paths, symbol resolution, Markdown sections (v258).

A leaf: it imports nothing local, so a defect elsewhere cannot break it, and
plan_lint imports it only inside its refs check. Grammar and rules:
docs/claude/document-conventions.md, Context refs.
"""
from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Iterator, NamedTuple, Sequence

REFS_HEADING = "## Context refs"
FIELDS = ("part", "code", "spec", "needs")
EMPTY = "-"
_NAME = r"[A-Za-z_$][\w$-]*"
ID_RE = re.compile(r"[A-Z][A-Za-z0-9-]*\d[a-z]?")
PART_RE = re.compile(r"\d+[a-z]?")
SYMBOL_RE = re.compile(rf"(?:@mixin |[.%$])?{_NAME}(?:\.{_NAME})*")
FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
# The index header's spec link, shared by the lint and the packs so both read one line alike.
SPEC_LINK_RE = re.compile(r"^\*\*Spec:\*\*[^\n]*?\]\(([^)#\s]+)", re.M)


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
    return CodeItem(normalise_path(path), symbol if separator else None, new_file, new_symbol)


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


def _through_link(base: Path, name: str) -> bool:
    """True when the file or any folder on the way to it is a symlink."""
    parts = name.split("/")
    return any(base.joinpath(*parts[:count]).is_symlink() for count in range(1, len(parts) + 1))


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
    # A difference of case alone is the disk's own spelling, unless a link made it.
    redirected = inner != name and (inner.casefold() != name.casefold() or _through_link(base, name))
    if redirected and (_denied(inner) or inner not in listed):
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


def _header_end(body: ast.stmt, lines: list[str]) -> int:
    """The body's first line if header text precedes the body on it, else the line before."""
    line = _node_start(body)
    before = lines[line - 1].encode()[:body.col_offset]  # col_offset counts UTF-8 bytes
    return line if before.strip() else line - 1


def _signature(node: ast.stmt, lines: list[str]) -> Span:
    """Decorators to the last line of the header; an assignment's first line."""
    start = _node_start(node)
    if not isinstance(node, _DEFINITIONS):
        return Span(start, start)
    return Span(start, max(node.lineno, _header_end(node.body[0], lines)))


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
    signature = _signature(first, text.splitlines())
    return Match(_node_span(first), signature, tuple(_node_span(node) for node in rest))


def outline_python(text: str) -> list[tuple[Span, str]]:
    """Functions, classes, methods and module constants, each with its first signature line."""
    lines = text.splitlines()
    shown = [d for d in _definitions(_parse_python(text))
             if not d.in_function and (d.top or isinstance(d.node, _DEFINITIONS))]
    return [(_node_span(d.node), lines[d.node.lineno - 1].rstrip()) for d in shown]


WEB_BEFORE, WEB_AFTER = 5, 40
TS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
SCSS_SUFFIXES = (".scss", ".css")
_IDENT = r"[A-Za-z_$][\w$]*"
_FILLER = '"'  # stands for the characters of a masked string; no pattern below matches it
# A `/` opens a regex literal after one of these, or at a line start with no space after it.
_REGEX_AFTER = r"(?<=[(,=:\[!&|?{};])|(?<==>)" + "".join(
    rf"|(?<=(?<![\w$.]){word})" for word in
    "return typeof case throw delete void yield await else do in of instanceof".split())
_REGEX_BODY = r"(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/"
_TS_SKIP = (
    r"(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r"|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'"
    rf"|(?:{_REGEX_AFTER})[ \t]*/(?![/*]){_REGEX_BODY}"
    rf"|(?<![^\n])[ \t]*/(?![/* \t]){_REGEX_BODY}")
_TS_TOKEN_RE = re.compile(_TS_SKIP + r"|`")
_TEMPLATE_CODE_RE = re.compile(_TS_SKIP + r"|[`{}]")  # inside ${...}
_TEMPLATE_TEXT_RE = re.compile(r"\\[\s\S]|`|\$\{")
_SCSS_TOKEN_RE = re.compile(
    r"(?P<comment>(?<!:)(?<!url\()//[^\n]*|/\*[\s\S]*?\*/)"
    r"|(?<=url\()(?:[^\"'()\n#]|#\{[^{}()\n]*\}|#(?!\{))+(?=\))"  # an unquoted url
    r"|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|#\{[^}\n]*\}")
_TS_DECL_RE = re.compile(
    r"^\s*(?:(?:export|default|declare|abstract|async)\s+)*"
    r"(?:(?:function\b\s*\*?|class|interface|const\s+enum|enum|const|let)\s*(?<![\w$])"
    rf"(?P<name>{_IDENT})|type\s+(?P<alias>{_IDENT})(?=\s*[<=]))")
_TS_MEMBER_RE = re.compile(
    r"^\s*(?:@[\w$.]+(?:\([^)]*\))?\s*)*"
    r"(?:(?:public|private|protected|static|readonly|override|abstract|async|declare|get|set|accessor)\s+)*"
    rf"\*?#?(?P<name>{_IDENT})(?=\s*[?!]?\s*(?:[:=;(<]|$))")
_TS_CONTINUES = (*"=,(?:&|+-*/<![", "=>")
_OPEN, _CLOSE = "{([", "})]"
_HEADER_RE = re.compile(r"=>|[(<)>{]")  # `=>` is matched so that its `>` closes nothing


class _Decl(NamedTuple):
    name: str
    owner: str  # the class of a member, else ""
    line: int   # 1-based
    top: bool


def _template_end(text: str, pos: int) -> int:
    """The index after the template opened just before pos; len(text) when it never closes."""
    stack = ["`"]  # "`" for template text, "{" for a brace of code inside ${...}
    while stack:
        token = (_TEMPLATE_TEXT_RE if stack[-1] == "`" else _TEMPLATE_CODE_RE).search(text, pos)
        if not token:
            return len(text)
        pos = token.end()
        if token[0] == "}" or (token[0] == "`" and stack[-1] == "`"):
            stack.pop()
        elif token[0] in ("`", "{", "${"):
            stack.append(token[0][-1])
    return pos


def _mask(text: str, token_re: re.Pattern) -> list[str]:
    """Lines with comments blanked and strings filled, same line and column positions."""
    text = "\n".join(text.splitlines())
    parts, done = [], 0
    while match := token_re.search(text, done):
        end = _template_end(text, match.end()) if match[0] == "`" else match.end()
        filler = " " if match.group("comment") is not None else _FILLER
        parts += [text[done:match.start()], re.sub(r"[^\n]", filler, text[match.start():end])]
        done = end
    return "".join([*parts, text[done:]]).split("\n")


def _enclosing(lines: list[str]) -> list[tuple[int, int] | None]:
    """Per line: the (line, column) of the innermost bracket open at its start."""
    stack: list[tuple[int, int]] = []
    starts = []
    for number, line in enumerate(lines):
        starts.append(stack[-1] if stack else None)
        for column, char in enumerate(line):
            if char in _OPEN:
                stack.append((number, column))
            elif char in _CLOSE and stack:
                stack.pop()
    return starts


def _nest(stack: list[str], token: str) -> None:
    """Track `(` and `<`; a `>` inside parentheses is a comparison and closes nothing."""
    if token in ("(", "<"):
        stack.append(token)
    elif token == ">" and stack[-1:] == ["<"]:
        stack.pop()
    elif token == ")" and "(" in stack:
        del stack[len(stack) - 1 - stack[::-1].index("("):]


def _body_brace(lines: list[str], number: int, column: int) -> tuple[int, int] | None:
    """The first `{` after a class name that is outside every `(...)` and `<...>`."""
    stack: list[str] = []
    for index in range(number, len(lines)):
        for token in _HEADER_RE.finditer(lines[index], column if index == number else 0):
            if token[0] == "{" and not stack:
                return index, token.start()
            _nest(stack, token[0])
    return None


def _starts_statement(lines: list[str], number: int) -> bool:
    """False when the text before the line leaves an expression unfinished."""
    before = next((line.rstrip() for line in reversed(lines[:number]) if line.strip()), "")
    return not before.endswith(_TS_CONTINUES)


def _ts_match(lines: list[str], number: int, owner: str) -> re.Match | None:
    """A declaration on the line; inside a class body, a member that starts its statement."""
    if not owner:
        return _TS_DECL_RE.match(lines[number])
    match = _TS_MEMBER_RE.match(lines[number])
    return match if match and _starts_statement(lines, number) else None


def _ts_decls(text: str) -> list[_Decl]:
    lines = _mask(text, _TS_TOKEN_RE)
    enclosing = _enclosing(lines)
    bodies: dict[tuple[int, int] | None, str] = {}
    decls = []
    for number in range(len(lines)):
        owner = bodies.get(enclosing[number], "")
        match = _ts_match(lines, number, owner)
        if not match:
            continue
        name = match["name"] if owner else match["name"] or match["alias"]
        decls.append(_Decl(name, owner, number + 1, enclosing[number] is None))
        if not owner and re.search(r"\bclass\s", match[0]):
            bodies[_body_brace(lines, number, match.end()) or (-1, -1)] = name
    return decls


def _window(line: int, total: int) -> Span:
    return Span(max(1, line - WEB_BEFORE), min(total, line + WEB_AFTER))


def _ts_hits(text: str, symbol: str) -> list[int]:
    owner, _, name = symbol.rpartition(".")
    hits = [d for d in _ts_decls(text) if d.name == name and (not owner or d.owner == owner)]
    return [d.line for d in sorted(hits, key=lambda d: not d.top)]


def _scss_pattern(symbol: str) -> re.Pattern:
    if symbol.startswith("@mixin "):
        return re.compile(rf"@mixin\s+{re.escape(symbol[7:])}(?![\w-])")
    before = "" if symbol[0] in ".%$" else r"(?<![\w.#%$&:=\[-])"
    after = r"\s*:" if symbol[0] == "$" else ""
    return re.compile(rf"{before}{re.escape(symbol)}(?![\w-]){after}")


def _is_selector(text: str, start: int, end: int) -> bool:
    """The text around [start, end) opens a rule, not an at-rule, include or value."""
    head = re.split(r"[{};]", text[:start])[-1].lstrip()
    stop = re.search(r"[{};]", text[end:])
    return not head.startswith("@") and stop is not None and stop[0] == "{"


def _scss_hits(text: str, symbol: str) -> list[int]:
    masked = "\n".join(_mask(text, _SCSS_TOKEN_RE))
    hits = []
    for match in _scss_pattern(symbol).finditer(masked):
        if symbol[0] in "@$":  # a definition starts its statement; a parameter or use does not
            found = re.split(r"[{};]", masked[:match.start()])[-1].strip() == ""
        else:
            found = _is_selector(masked, *match.span())
        if found:
            hits.append(masked.count("\n", 0, match.start()) + 1)
    return list(dict.fromkeys(hits))


def resolve_web(path: str, text: str, symbol: str) -> Match | None:
    """A TS/JS or SCSS declaration, 5 lines before and 40 after; never a call site."""
    hits = (_ts_hits if path.endswith(TS_SUFFIXES) else _scss_hits)(text, symbol)
    if not hits:
        return None
    total = len(text.splitlines())
    first, *rest = hits
    return Match(_window(first, total), Span(first, first), tuple(_window(line, total) for line in rest))


def resolve(path: str, text: str, symbol: str) -> Match | None:
    """The symbol's declaration by file suffix; None when absent or the suffix has no resolver."""
    if path.endswith(".py"):
        return resolve_python(text, symbol)
    if path.endswith(TS_SUFFIXES + SCSS_SUFFIXES):
        return resolve_web(path, text, symbol)
    return None


def _outline_ts(text: str) -> list[tuple[Span, str]]:
    lines = text.splitlines()
    return [(Span(d.line, d.line), lines[d.line - 1].rstrip())
            for d in _ts_decls(text) if d.top or d.owner]


def _outline_scss(text: str) -> list[tuple[Span, str]]:
    """Top-level variables, mixins and rules."""
    lines, masked = text.splitlines(), _mask(text, _SCSS_TOKEN_RE)
    shown = re.compile(r"^\s*(?:\$[\w-]+\s*:|@mixin\s|[^@}\s][^;]*\{)")
    return [(Span(i + 1, i + 1), lines[i].rstrip())
            for i, start in enumerate(_enclosing(masked)) if start is None and shown.match(masked[i])]


_OUTLINES = {".py": outline_python, **dict.fromkeys(TS_SUFFIXES, _outline_ts),
             **dict.fromkeys(SCSS_SUFFIXES, _outline_scss)}


def outline(path: str, text: str) -> list[tuple[Span, str]]:
    """The file's declarations with their first line; [] for a suffix that has none."""
    builder = _OUTLINES.get(PurePosixPath(path).suffix)
    return builder(text) if builder else []


_HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*$")


def md_headings(text: str) -> list[tuple[int, str, int]]:
    """(level, text, 1-based line) of every ATX heading outside a fence."""
    lines = text.splitlines()
    found = []
    for number, (line, fenced) in enumerate(zip(lines, _fenced(lines)), 1):
        match = None if fenced else _HEADING_RE.match(line)
        if match:
            found.append((len(match[1]), match[2].strip(), number))
    return found


def _section_at(text: str, headings: list[tuple[int, str, int]], index: int) -> str:
    level, _, start = headings[index]
    lines = text.splitlines()
    end = next((line - 1 for deep, _, line in headings[index + 1:] if deep <= level), len(lines))
    return "\n".join(lines[start - 1:end]).rstrip() + "\n"


def _first_section(text: str, wanted: Callable[[int, str], object]) -> str | None:
    headings = md_headings(text)
    index = next((i for i, (level, name, _) in enumerate(headings) if wanted(level, name)), None)
    return None if index is None else _section_at(text, headings, index)


def md_section(text: str, heading: str) -> str | None:
    """The first section with this heading text: heading line to the next same-or-higher one."""
    return _first_section(text, lambda _, name: name == heading.strip())


def brief_section(text: str, name: str) -> str | None:
    """A brief's `## <n>. <name>` section; None when it has none."""
    pattern = re.compile(rf"\d+\. {re.escape(name)}")
    return _first_section(text, lambda level, found: level == 2 and pattern.fullmatch(found))


def check_grammar(text: str, ledger_ids: Sequence[str]) -> list[str]:
    """Every defect of the refs block that needs no file system (the lint's always-on half)."""
    rows, problems = parse_refs(text)
    if not rows and problems:
        return problems
    known = set(ledger_ids)
    problems += [f"context refs: no row for {task}" for task in ledger_ids if row_for(rows, task) is None]
    problems += [f"context refs: row {row.task_id} is not in the ledger"
                 for row in rows if row.task_id not in known]
    problems += [f"context refs: {row.task_id} needs unknown task {need}"
                 for row in rows for need in row.needs if need not in known]
    return problems


def _symbol_problem(item: CodeItem, root: Path, listed: frozenset[str]) -> str:
    try:
        text = decode(safe_path(root, item.path, listed).read_bytes())
        found = resolve_python(text, item.symbol)
    except (RefsError, OSError) as exc:
        return f"{item.path}::{item.symbol}: {exc}"
    return "" if found else f"{item.path}::{item.symbol}: no such symbol"


def _item_problem(item: CodeItem, marks: Marks, root: Path, listed: frozenset[str]) -> str:
    if item.path in marks.files:
        return ""
    if item.path not in listed or not (root / item.path).exists():
        return f"{item.path}: no such file in the checkout"
    unchecked = item.symbol is None or is_marked(item, marks) or _denied(item.path)
    if unchecked or not item.path.endswith(".py"):
        return ""
    return _symbol_problem(item, root, listed)


def check_resolution(rows: Sequence[RefRow], root: Path, spec_text: str) -> list[str]:
    """Paths, Python symbols and spec headings that do not exist (`--resolve-refs`)."""
    try:
        listed = listed_files(root)
    except RefsError as exc:
        return [f"context refs: {exc}"]
    marks = plan_marks(rows)
    headings = {name for _, name, _ in md_headings(spec_text)}
    problems = []
    for row in rows:
        found = [_item_problem(item, marks, root, listed) for item in row.code]
        found += [f"spec has no heading `{name}`" for name in row.spec if name not in headings]
        problems += [f"context refs: {row.task_id}: {problem}" for problem in found if problem]
    return problems


_OUTLINES[".md"] = lambda text: [(Span(line, line), f"{'#' * level} {name}")
                                 for level, name, line in md_headings(text)]
