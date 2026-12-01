# v258 part 2b — `context_refs.py` and the refs lint

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)

Goal, constraints, contracts, parallelisation, commit tags and the ledger are in
the [index](2026-11-30-v258-shared-context-packs_0-index.md). This part builds the
leaf module task by task, in one file, then the lint that calls it. Every command
runs from the plan's worktree root.

# Phase 2 — context refs

### Task V258-9: TS, JS and SCSS declarations
**Model:** sonnet — line patterns over masked text, every case pinned by a test.

**Files:**
- Modify: `scripts/dev/context_refs.py`
- Create: `tests/dev/test_context_refs_web.py`

**Interfaces:**
- Consumes: `Span`, `Match`, `resolve_python`, `outline_python` (V258-8).
- Produces: `resolve_web(path, text, symbol) -> Match | None`, `resolve(path, text, symbol) -> Match | None`, `outline(path, text) -> list[tuple[Span, str]]`, all by suffix; V258-10 adds Markdown to the private `_OUTLINES`. A web `span` is 5 lines before and 40 after the declaration; its `signature` is the declaration line. `resolve` and `outline` raise `RefsError` on unparsable Python.

Rules: a symbol resolves only on a declaration, a class member, a selector, a
`@mixin` or a `$var` definition. Comments, strings, templates and regex literals
are masked first, at unchanged positions. Anything else is None: never a guessed
import, call site or value.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_refs_web.py`

````python
"""context_refs.py resolves TS, JS and SCSS symbols only on a declaration (V258-9)."""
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
TS = r'''import { Panel, type Row, load } from './panel';
import {
  type Shape,
  Grid,
} from './grid';

// const ghost = 1;
/* class Ghost {
   function ghost() {} */
const tpl = `
const ghost = 2;
class Ghost {
`;
const quote = /['"`{]/;

export type Pair = [number, number];
export interface Box { width: number; }
export const enum Mode { On, Off }
export enum Level { Low }
let counter = 0;
export default async function* stream() {
  const inner = load();
}
export abstract class Card<T> extends Base {
  @Input({ required: true }) title!: string;
  @Input()
  size = 3;
  readonly total = computed(() =>
    load(1),
  );
  ratio =
    load(2);
  #hidden = 1;
  private run(): void {
    load(3);
    this.stop();
  }
  get label() { return 'x'; }
  stop = () => {
    const inner = 2;
  };
  constructor(private api: Api) { super(); }
}
class Other { }
class Third {
  run() {}
}
load(4);
const { picked } = options;
'''


def _line(text: str, needle: str) -> int:
    return next(i for i, line in enumerate(text.splitlines(), 1) if needle in line)


@pytest.mark.parametrize(("symbol", "needle"), [
    ("Pair", "type Pair"), ("Box", "interface Box"), ("Mode", "enum Mode"), ("Level", "enum Level"),
    ("counter", "let counter"), ("stream", "function* stream"), ("quote", "const quote"), ("tpl", "const tpl"),
    ("Card", "class Card"), ("Other", "class Other"), ("Card.title", "title!"), ("Card.size", "size = 3"),
    ("Card.total", "readonly total"), ("Card.ratio", "ratio ="), ("Card.hidden", "#hidden"),
    ("Card.run", "private run"), ("Card.label", "get label"), ("Card.stop", "stop = ()"),
    ("Card.constructor", "constructor("), ("Third.run", "  run() {}"), ("title", "title!"),
])
def test_a_declaration_resolves(symbol, needle):
    match = context_refs.resolve_web("x.ts", TS, symbol)
    line, total = _line(TS, needle), len(TS.splitlines())
    assert match.signature == Span(line, line)
    assert match.span == Span(max(1, line - 5), min(total, line + 40))


@pytest.mark.parametrize("symbol", ["Panel", "Row", "Shape", "Grid", "load", "ghost", "Ghost", "picked",
                                    "Card.load", "Card.api", "Third.stop", "computed", "super", "Card.inner"])
def test_imports_calls_comments_and_templates_never_resolve(symbol):
    assert context_refs.resolve_web("x.ts", TS, symbol) is None


def test_a_bare_name_lists_the_other_declarations():
    match = context_refs.resolve_web("x.ts", TS, "run")
    assert match.signature.start == _line(TS, "private run")
    third = _line(TS, "  run() {}")
    assert match.others == (Span(third - 5, len(TS.splitlines())),)


def test_a_bare_name_prefers_the_top_level():
    text = "function f() {\n  const x = 1;\n}\nconst x = 2;\n"
    match = context_refs.resolve_web("x.mjs", text, "x")
    assert match.signature == Span(4, 4) and len(match.others) == 1


SCSS = '''$gap: 4px;
// .ghost {
@mixin panel($w: 1px) { width: $w; }
%box { color: red; }
.card,
.tile:hover {
  padding: $gap;
  @include panel(2px);
  @extend %box;
  transition: opacity 1s,
    transform 1s;
  &.active { color: blue; }
  .icon { background: url(https://x/y.png); }
}
.row-#{$gap} { margin: 0; }
@media (min-width: 1px) { .card { color: red; } }
table tr { margin: 0; }
@include panel { .late { color: red; } }
'''


@pytest.mark.parametrize(("symbol", "needle"), [
    ("$gap", "$gap: 4px"), ("@mixin panel", "@mixin panel"), ("%box", "%box {"), (".card", ".card,"),
    (".tile", ".tile:hover"), (".active", "&.active"), (".icon", ".icon {"), ("table", "table tr"),
    ("tr", "table tr"), (".late", ".late"),
])
def test_a_scss_definition_resolves(symbol, needle):
    match = context_refs.resolve_web("x.scss", SCSS, symbol)
    assert match.signature.start == _line(SCSS, needle)


@pytest.mark.parametrize("symbol", [".ghost", ".gone", "opacity", "transform", "panel", "color", "$w",
                                    "@mixin gone", "%gone", ".car", "min-width"])
def test_scss_uses_and_values_never_resolve(symbol):
    assert context_refs.resolve_web("x.scss", SCSS, symbol) is None


def test_a_repeated_selector_is_listed():
    assert len(context_refs.resolve_web("x.scss", SCSS, ".card").others) == 1


@pytest.mark.parametrize(("path", "text", "symbol", "line"), [
    ("a.py", "def f():\n    pass\n", "f", 1),
    ("a.ts", "\nexport class C {}\n", "C", 2),
    ("a.scss", ".c { x: y; }\n", ".c", 1),
])
def test_resolve_picks_the_resolver_by_suffix(path, text, symbol, line):
    assert context_refs.resolve(path, text, symbol).signature.start == line


@pytest.mark.parametrize("path", ["a.txt", "a.html", "a.json", "Dockerfile"])
def test_a_suffix_without_a_resolver_gives_none_and_an_empty_outline(path):
    assert context_refs.resolve(path, "class C {}\n", "C") is None
    assert context_refs.outline(path, "class C {}\n") == []


def test_crlf_and_non_ascii_keep_line_numbers():
    text = "const é = 'ü';\r\n\r\nexport class C {}\r\n"
    assert context_refs.resolve_web("x.ts", text, "C").signature == Span(3, 3)


def test_the_ts_outline_lists_top_level_and_members():
    text = "export class C {\n  run() {\n    const no = 1;\n  }\n}\nconst yes = 1;\nyes.go();\n"
    assert context_refs.outline("x.ts", text) == [
        (Span(1, 1), "export class C {"), (Span(2, 2), "  run() {"), (Span(6, 6), "const yes = 1;")]


def test_the_scss_outline_lists_top_level_definitions():
    lines = [line for _, line in context_refs.outline("x.scss", SCSS)]
    assert lines == ["$gap: 4px;", "@mixin panel($w: 1px) { width: $w; }", "%box { color: red; }",
                     ".tile:hover {", ".row-#{$gap} { margin: 0; }", "table tr { margin: 0; }"]


def test_the_python_outline_is_reached_by_suffix():
    assert context_refs.outline("x.py", "def f():\n    pass\n") == [(Span(1, 2), "def f():")]
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_refs_web.py`
Expected: FAIL, the new functions do not exist.

- [ ] **Step 3: Edit the top of** `scripts/dev/context_refs.py`

Replace

````python
from pathlib import Path
````

with

````python
from pathlib import Path, PurePosixPath
````

- [ ] **Step 4: Append to the end of the same file**, after two blank lines

````python
WEB_BEFORE, WEB_AFTER = 5, 40
TS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
SCSS_SUFFIXES = (".scss", ".css")
_IDENT = r"[A-Za-z_$][\w$]*"
_FILLER = '"'  # stands for the characters of a masked string; no pattern below matches it
_TS_TOKEN_RE = re.compile(
    r"(?P<comment>//[^\n]*|/\*[\s\S]*?\*/)"
    r"|\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\[\s\S])*`"
    r"|(?<=[(,=:\[!&|?{};])[ \t]*/(?![/*])(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/")
_SCSS_TOKEN_RE = re.compile(
    r"(?P<comment>(?<!:)//[^\n]*|/\*[\s\S]*?\*/)"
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


class _Decl(NamedTuple):
    name: str
    owner: str  # the class of a member, else ""
    line: int   # 1-based
    top: bool


def _mask(text: str, token_re: re.Pattern) -> list[str]:
    """Lines with comments blanked and strings filled, same line and column positions."""
    def blank(match: re.Match) -> str:
        filler = " " if match.group("comment") is not None else _FILLER
        return re.sub(r"[^\n]", filler, match.group(0))
    return token_re.sub(blank, "\n".join(text.splitlines())).split("\n")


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


def _body_brace(lines: list[str], number: int, column: int) -> tuple[int, int] | None:
    for index in range(number, len(lines)):
        found = lines[index].find("{", column if index == number else 0)
        if found >= 0:
            return index, found
    return None


def _starts_statement(lines: list[str], number: int) -> bool:
    """False when the text before the line leaves an expression unfinished."""
    before = next((line.rstrip() for line in reversed(lines[:number]) if line.strip()), "")
    return not before.endswith(_TS_CONTINUES)


def _ts_decls(text: str) -> list[_Decl]:
    lines = _mask(text, _TS_TOKEN_RE)
    enclosing = _enclosing(lines)
    bodies: dict[tuple[int, int] | None, str] = {}
    decls = []
    for number, line in enumerate(lines):
        owner = bodies.get(enclosing[number], "")
        match = (_TS_MEMBER_RE if owner else _TS_DECL_RE).match(line)
        if not match or (owner and not _starts_statement(lines, number)):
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
    before = "" if symbol[0] in ".%$" else r"(?<![\w.#%$&-])"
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
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_refs_web.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_paths.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_python.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_refs.py tests/dev/test_context_refs_web.py
git commit -m "feat(v258): TS, JS and SCSS declarations for context refs (V258-9)"
```

### Task V258-10: Markdown sections, grammar and resolution checks
**Model:** sonnet — composes finished helpers; every failure has a test.

**Files:**
- Modify: `scripts/dev/context_refs.py`
- Create: `tests/dev/test_context_refs_checks.py`

**Interfaces:**
- Consumes: `parse_refs`, `row_for`, `plan_marks`, `is_marked`, `_fenced` (V258-6); `listed_files`, `safe_path`, `decode`, `_denied` (V258-7); `resolve_python`, `Span` (V258-8); `_OUTLINES` (V258-9).
- Produces: `md_headings(text) -> list[(level, text, 1-based line)]`, `md_section(text, heading) -> str | None` and `brief_section(text, name) -> str | None` (body with its heading, LF, one final newline), `check_grammar(text, ledger_ids) -> list[str]`, `check_resolution(rows, root, spec_text) -> list[str]`. `outline` gains `.md` (its headings).

Rules: every problem starts with `context refs: `. A missing or unusable block is
one problem, not one per task. `check_resolution` tests a denied file for listing
only and never reads it. A `path::+Symbol` item still needs its file to exist.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_refs_checks.py`

````python
"""context_refs.py finds Markdown sections and checks refs against ledger and checkout (V258-10)."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

MD = """\
# Title

## 1. First ##

intro

### Deep C#

deep

~~~~md
## Quoted
```
## Still quoted
~~~~

## Second

body

# End

tail
"""


def test_md_headings_skip_fences_and_closing_marks():
    assert context_refs.md_headings(MD) == [
        (1, "Title", 1), (2, "1. First", 3), (3, "Deep C#", 7), (2, "Second", 17), (1, "End", 21)]


def test_md_headings_of_text_without_any():
    assert context_refs.md_headings("") == []
    assert context_refs.md_headings("#tag\n####### seven\n    # code\n") == []


def test_md_section_runs_to_the_next_same_or_higher_heading():
    section = context_refs.md_section(MD, "1. First")
    assert section.startswith("## 1. First ##\n\nintro\n") and section.endswith("## Still quoted\n~~~~\n")
    assert context_refs.md_section(MD, "Deep C#").startswith("### Deep C#\n\ndeep\n")
    assert context_refs.md_section(MD, " Second ") == "## Second\n\nbody\n"
    assert context_refs.md_section(MD, "End") == "# End\n\ntail\n"


@pytest.mark.parametrize("heading", ["Quoted", "first", "First", "", "## Second"])
def test_md_section_missing_is_none(heading):
    assert context_refs.md_section(MD, heading) is None


def test_md_section_takes_the_first_of_two_and_reads_crlf():
    text = "## A\r\n\r\none\r\n\r\n## A\r\n\r\ntwo\r\n"
    assert context_refs.md_section(text, "A") == "## A\n\none\n"


BRIEF = "# Brief\n\n## 4. Test patterns\n\nrun it\n\n### sub\n\nmore\n\n## 6. Traps\n\nnone\n"


def test_brief_section():
    assert context_refs.brief_section(BRIEF, "Test patterns") == "## 4. Test patterns\n\nrun it\n\n### sub\n\nmore\n"
    assert context_refs.brief_section(BRIEF, "Traps") == "## 6. Traps\n\nnone\n"


@pytest.mark.parametrize("text", ["", "## Traps\n", "### 6. Traps\n", "## 6. Trapsy\n", "4. **Traps**\n",
                                  "```\n## 6. Traps\n```\n"])
def test_brief_section_missing_is_none(text):
    assert context_refs.brief_section(text, "Traps") is None


def test_the_markdown_outline_is_its_headings():
    assert context_refs.outline("a.md", BRIEF)[1] == (context_refs.Span(3, 3), "## 4. Test patterns")


def _index(*rows: str) -> str:
    return "## Context refs\n\n```text\n" + "\n".join(rows) + "\n```\n"


def _ref(task_id: str, code: str = "-", spec: str = "-", needs: str = "-") -> str:
    return f"{task_id} | part: 1 | code: {code} | spec: {spec} | needs: {needs}"


def test_grammar_passes_with_a_row_per_ledger_id():
    text = _index(_ref("V259-1"), _ref("V259-2", needs="V259-1"))
    assert context_refs.check_grammar(text, ["V259-1", "V259-2", "V259-2b"]) == []


@pytest.mark.parametrize(("rows", "ledger", "problem"), [
    ([_ref("V259-1")], ["V259-1", "V259-2"], "context refs: no row for V259-2"),
    ([_ref("V259-1")], ["V259-1", "V259-1c"], "context refs: no row for V259-1c"),
    ([_ref("V259-1"), _ref("V259-9")], ["V259-1"], "context refs: row V259-9 is not in the ledger"),
    ([_ref("V259-1", needs="V259-8")], ["V259-1"], "context refs: V259-1 needs unknown task V259-8"),
    ([_ref("V259-1"), _ref("V259-1")], ["V259-1"], "context refs: duplicate row for V259-1"),
])
def test_each_grammar_failure_is_one_problem(rows, ledger, problem):
    assert context_refs.check_grammar(_index(*rows), ledger) == [problem]


def test_a_missing_section_is_one_problem_not_one_per_task():
    assert context_refs.check_grammar("# Plan\n", ["V259-1", "V259-2"]) == [
        "context refs: no `## Context refs` section"]


def test_a_malformed_row_is_reported_with_the_rest():
    problems = context_refs.check_grammar(_index(_ref("V259-1"), "V259-2 | nonsense"), ["V259-1", "V259-2"])
    assert len(problems) == 2 and problems[1] == "context refs: no row for V259-2"


@pytest.fixture
def root(tmp_path):
    files = {"pkg/x.py": "def f():\n    pass\n", "pkg/bad.py": "def (:\n", "pkg/latin.py": None,
             "web/x.ts": "const a = 1;\n", "data/d.py": "x = 1\n", "gone.py": "x = 1\n"}
    for rel, text in files.items():
        target = tmp_path / rel
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(b"x = '\xff'\n" if text is None else text.encode("utf-8"))
    for args in (("init", "-q"), ("add", "-f", ".")):
        subprocess.run(["git", "-C", str(tmp_path), *args], capture_output=True, check=True)
    (tmp_path / "gone.py").unlink()
    return tmp_path


def _resolve(root: Path, *rows: str) -> list[str]:
    parsed, problems = context_refs.parse_refs(_index(*rows))
    assert problems == []
    return context_refs.check_resolution(parsed, root, "# Spec\n\n## Data flow\n\n## Tests\n")


@pytest.mark.parametrize("code", [
    "-", "pkg/x.py", "pkg/x.py::f", "+new.py", "+new.py::C", "pkg/x.py::+g", "web/x.ts", "web/x.ts::anything",
    "data/d.py", "data/d.py::nope", "+new.py::C, new.py::D", "pkg/x.py::+C, pkg/x.py::C.m", "pkg/bad.py",
])
def test_resolvable_items_pass(root, code):
    assert _resolve(root, _ref("V259-1", code)) == []


@pytest.mark.parametrize(("code", "needle"), [
    ("nope.py", "nope.py: no such file"),
    ("nope.py::+f", "nope.py: no such file"),
    ("gone.py", "gone.py: no such file"),
    ("pkg", "pkg: no such file"),
    ("pkg/x.py::g", "pkg/x.py::g: no such symbol"),
    ("pkg/x.py::f.inner", "pkg/x.py::f.inner: no such symbol"),
    ("pkg/bad.py::f", "not parsable as Python"),
    ("pkg/latin.py::x", "not UTF-8"),
])
def test_each_unresolved_item_is_one_problem(root, code, needle):
    problems = _resolve(root, _ref("V259-1", code))
    assert len(problems) == 1 and problems[0].startswith("context refs: V259-1: ") and needle in problems[0]


def test_a_mark_in_one_row_covers_another_row(root):
    assert _resolve(root, _ref("V259-1", "+new.py"), _ref("V259-2", "new.py::f")) == []


def test_spec_headings(root):
    assert _resolve(root, _ref("V259-1", spec="Data flow; Tests; Spec")) == []
    assert _resolve(root, _ref("V259-1", spec="Data flow; Nope")) == [
        "context refs: V259-1: spec has no heading `Nope`"]


def test_a_root_outside_git_is_one_problem(tmp_path):
    assert "not a git checkout" in context_refs.check_resolution([], tmp_path, "")[0]
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_refs_checks.py`
Expected: FAIL, the new functions do not exist.

- [ ] **Step 3: Edit the top of** `scripts/dev/context_refs.py`

Replace

````python
from typing import Iterable, Iterator, NamedTuple, Sequence
````

with

````python
from typing import Callable, Iterable, Iterator, NamedTuple, Sequence
````

- [ ] **Step 4: Append to the end of the same file**, after two blank lines

````python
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
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_refs_checks.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_grammar.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_paths.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_python.py
python scripts/dev/testrun.py file tests/dev/test_context_refs_web.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_refs.py tests/dev/test_context_refs_checks.py
git commit -m "feat(v258): Markdown sections and refs checks (V258-10)"
```

### Task V258-11: The refs lint and `--resolve-refs`
**Model:** sonnet — a gated check in an existing script, behaviour pinned.

**Files:**
- Modify: `scripts/dev/plan_lint.py`
- Create: `tests/dev/test_plan_lint_refs.py`
- Modify: `tests/dev/test_plan_lint.py`

**Interfaces:**
- Consumes: `context_refs.parse_refs`, `check_grammar`, `check_resolution` (V258-6, V258-10).
- Produces: `REFS_ABOVE = 258`, `refs_problems(index, head, resolve) -> list[str]`, `lint(any_file, resolve_refs=False)`, and the command `python scripts/dev/plan_lint.py [--resolve-refs] <any file of the plan>`.

Two facts about today's files. The usage line the script prints is docstring line
index 3, which is currently **blank**; the docstring edit puts the command there.
And `tests/dev/test_plan_lint.py` lints plans numbered v900 without refs, which
the new gate would fail, so its file names move to v258 (task ids stay V900).

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_plan_lint_refs.py`

````python
"""plan_lint checks `## Context refs` for plans numbered above 258 (V258-11)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "plan_lint.py"
USAGE = "python scripts/dev/plan_lint.py [--resolve-refs] docs/superpowers/plans/<any file of the plan>"

HEAD = ("# Demo\n\n**Bump:** none\n**Edge:** none (integrity)\n**Spec:** [spec](../specs/demo-design.md)\n\n"
        "## Parallelisation\n\nSerial.\n\n## Task ledger\n\n| Id | Title |\n|---|---|\n| V900-1 | a |\n| V900-2 | b |\n\n")
TASKS = "".join(f"### Task V900-{n}: t\n\n**Model:** sonnet — mechanical\n\n" for n in (1, 2))
GOOD = ("V900-1 | part: 0 | code: pkg/x.py::f, +pkg/new.py | spec: Data flow | needs: -",
        "V900-2 | part: 0 | code: pkg/new.py::g | spec: - | needs: V900-1")


def _refs(*rows: str) -> str:
    return "## Context refs\n\n```text\n" + "\n".join(rows) + "\n```\n\n"


@pytest.fixture
def repo(tmp_path):
    """A checkout with one Python file, one spec and an empty plans folder."""
    for rel, text in {"pkg/x.py": "def f():\n    pass\n",
                      "docs/superpowers/specs/demo-design.md": "# Spec\n\n## Data flow\n"}.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (tmp_path / "docs/superpowers/plans").mkdir()
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], capture_output=True, check=True)
    return tmp_path


def _plan(repo: Path, text: str, number: str = "259") -> Path:
    plan = repo / "docs/superpowers/plans" / f"2026-12-01-v{number}-demo.md"
    plan.write_text(text, encoding="utf-8")
    return plan


def _run(*args: object, script: Path = SCRIPT) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-X", "utf8", str(script), *map(str, args)],
                          capture_output=True, encoding="utf-8", cwd=ROOT, timeout=60)
    return done.returncode, done.stdout


@pytest.mark.parametrize("flags", [(), ("--resolve-refs",)])
def test_a_good_block_passes_with_and_without_resolution(repo, flags):
    code, out = _run(*flags, _plan(repo, HEAD + _refs(*GOOD) + TASKS))
    assert code == 0, out
    assert "PLAN LINT: PASS  1 file(s), 0 problem(s)" in out


@pytest.mark.parametrize("number", ["145", "196", "257", "258"])
def test_plan_258_and_older_need_no_refs(repo, number):
    code, out = _run("--resolve-refs", _plan(repo, HEAD + TASKS, number))
    assert code == 0, out


def test_a_plan_above_258_needs_the_section(repo):
    code, out = _run(_plan(repo, HEAD + TASKS))
    assert code == 1
    assert "context refs: no `## Context refs` section" in out and "1 problem(s)" in out


@pytest.mark.parametrize(("rows", "problem"), [
    (GOOD[:1], "context refs: no row for V900-2"),
    ((*GOOD, "V900-3 | part: 0 | code: - | spec: - | needs: -"), "context refs: row V900-3 is not in the ledger"),
    ((GOOD[0], GOOD[1].replace("V900-1", "V900-7")), "context refs: V900-2 needs unknown task V900-7"),
    ((*GOOD, GOOD[0]), "context refs: duplicate row for V900-1"),
    ((*GOOD, "V900-1 | junk"), "context refs: expected an id and 4 fields: V900-1 | junk"),
])
def test_grammar_is_always_checked(repo, rows, problem):
    code, out = _run(_plan(repo, HEAD + _refs(*rows) + TASKS))
    assert code == 1
    assert f"  {problem}" in out and "1 problem(s)" in out


def test_a_split_b_task_needs_no_row(repo):
    head = HEAD.replace("| V900-2 | b |\n", "| V900-1b | a2 |\n| V900-2 | b |\n")
    tasks = TASKS + "### Task V900-1b: t\n\n**Model:** sonnet — mechanical\n"
    code, out = _run(_plan(repo, head + _refs(*GOOD) + tasks))
    assert code == 0, out


@pytest.mark.parametrize(("old", "new", "needle"), [
    ("pkg/x.py::f", "pkg/gone.py", "V900-1: pkg/gone.py: no such file in the checkout"),
    ("pkg/x.py::f", "pkg/x.py::h", "V900-1: pkg/x.py::h: no such symbol"),
    ("spec: Data flow", "spec: Data flows", "V900-1: spec has no heading `Data flows`"),
])
def test_resolution_is_checked_only_when_asked(repo, old, new, needle):
    plan = _plan(repo, HEAD + _refs(*(row.replace(old, new) for row in GOOD)) + TASKS)
    assert _run(plan)[0] == 0
    code, out = _run("--resolve-refs", plan)
    assert code == 1
    assert needle in out and "1 problem(s)" in out


def test_the_flag_may_stand_after_the_file(repo):
    plan = _plan(repo, HEAD + _refs(GOOD[0].replace("pkg/x.py::f", "pkg/gone.py"), GOOD[1]) + TASKS)
    assert _run(plan, "--resolve-refs")[0] == 1


def test_resolution_reads_the_index_and_spec_of_a_split_plan(repo):
    plans = repo / "docs/superpowers/plans"
    (plans / "2026-12-01-v259-demo_0-index.md").write_text(HEAD + _refs(*GOOD), encoding="utf-8")
    part = plans / "2026-12-01-v259-demo_1-a.md"
    part.write_text(TASKS, encoding="utf-8")
    code, out = _run("--resolve-refs", part)
    assert code == 0, out


def test_an_unreadable_spec_is_one_problem_and_paths_are_still_checked(repo):
    rows = (GOOD[0].replace("pkg/x.py::f", "pkg/gone.py"), GOOD[1])
    text = (HEAD + _refs(*rows) + TASKS).replace("demo-design.md", "nope.md")
    code, out = _run("--resolve-refs", _plan(repo, text))
    assert code == 1
    assert "context refs: the spec named in **Spec:** cannot be read" in out
    assert "pkg/gone.py: no such file" in out and "2 problem(s)" in out


def test_resolution_outside_a_checkout_is_a_problem_not_a_crash(tmp_path):
    plan = tmp_path / "2026-12-01-v259-demo.md"
    plan.write_text(HEAD + _refs(*GOOD) + TASKS, encoding="utf-8")
    code, out = _run("--resolve-refs", plan)
    assert code == 1
    assert "context refs: not a git checkout" in out


@pytest.mark.parametrize("module", [None, "raise RuntimeError('boom')\n", "def broken(:\n"])
def test_a_failed_import_leaves_every_other_check_running(repo, tmp_path, module):
    alone = tmp_path / "alone"
    alone.mkdir()
    script = alone / "plan_lint.py"
    shutil.copy(SCRIPT, script)
    if module is not None:
        (alone / "context_refs.py").write_text(module, encoding="utf-8")
    text = (HEAD + _refs(*GOOD) + TASKS).replace("**Edge:** none (integrity)", "**Edge:** vibes")
    code, out = _run(_plan(repo, text), script=script)
    assert code == 1
    assert "context refs: not checked, cannot import context_refs" in out
    assert "Edge 'vibes'" in out and "2 problem(s)" in out


@pytest.mark.parametrize("args", [(), ("--resolve-refs",), ("nope.md",), ("a.md", "b.md")])
def test_usage_names_the_flag(args):
    code, out = _run(*args)
    assert code == 2 and out.strip() == USAGE
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_plan_lint_refs.py`
Expected: FAIL, `--resolve-refs` is taken for a file and no refs problem is printed.

- [ ] **Step 3: Edit** `scripts/dev/plan_lint.py`. Each old text occurs once. The second edit keeps the last line of the docstring's check list and adds the new check after it.

Replace

````python
"""Lint an implementation plan in one call -- replaces the ad-hoc validation
scripts plan writers used to improvise (see docs/claude/skills-tools.md,
Plan writing).

    python scripts/dev/plan_lint.py docs/superpowers/plans/<any file of the plan>
````

with

````python
"""Lint an implementation plan in one call -- replaces the ad-hoc validation scripts
plan writers used to improvise (see docs/claude/skills-tools.md, Plan writing).

    python scripts/dev/plan_lint.py [--resolve-refs] docs/superpowers/plans/<any file of the plan>
````

Insert directly after the docstring line that starts `  * no leftover heredoc delimiter`

````text
  * plans above v258: the `## Context refs` grammar; with --resolve-refs also that
    its paths, Python symbols and spec headings exist (once, when the index returns)
````

Replace

````python
import re
import subprocess
import sys
from pathlib import Path
````

with

````python
import importlib
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
````

Replace

````python
CAPS_FROM = 196          # the task-size cap applies to plans above this; no cap on task count
````

with

````python
CAPS_FROM = 196          # the task-size cap applies to plans above this; no cap on task count
REFS_ABOVE = 258         # the Context refs checks apply to plans above this
RESOLVE_FLAG = "--resolve-refs"
SPEC_LINK_RE = re.compile(r"^\*\*Spec:\*\*[^\n]*?\]\(([^)#\s]+)", re.M)
````

Replace

````python
def lint(any_file: Path) -> list[str]:
````

with

````python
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
    link = SPEC_LINK_RE.search(head)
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
    problems = refs.check_grammar(head, ledger_ids(head))
    return problems + (_resolution_problems(refs, index, head) if resolve else [])


def lint(any_file: Path, resolve_refs: bool = False) -> list[str]:
````

Replace

````python
    problems += check_ledger(ledger_ids(head), ctx["tasks"])
    return problems
````

with

````python
    problems += check_ledger(ledger_ids(head), ctx["tasks"])
    problems += refs_problems(files[0], head, resolve_refs)
    return problems
````

Replace

````python
    if len(argv) != 2 or not Path(argv[1]).is_file():
        print(__doc__.strip().splitlines()[3].strip())
        return 2
    problems = lint(Path(argv[1]))
    for p in problems:
        print(f"  {p}")
    files = plan_files(Path(argv[1]))
````

with

````python
    args = [arg for arg in argv[1:] if arg != RESOLVE_FLAG]
    if len(args) != 1 or not Path(args[0]).is_file():
        print(__doc__.strip().splitlines()[3].strip())
        return 2
    plan = Path(args[0])
    problems = lint(plan, resolve_refs=RESOLVE_FLAG in argv[1:])
    for p in problems:
        print(f"  {p}")
    files = plan_files(plan)
````

- [ ] **Step 4: Move the existing lint tests to v258 names**

```bash
sed -i 's/-v900-demo/-v258-demo/g' tests/dev/test_plan_lint.py
git diff --stat tests/dev/test_plan_lint.py
```

Expected: 20 occurrences replaced; nothing else in the file changes.

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_plan_lint_refs.py
python scripts/dev/testrun.py file tests/dev/test_plan_lint.py
python scripts/dev/testrun.py file tests/scripts/test_task_handoff_locate.py
python scripts/dev/complexity_gate.py
```

Expected: each passes, `0 failed`.

- [ ] **Step 6: Commit**

This commit carries the revert tag, so it holds nothing else.

```bash
git add scripts/dev/plan_lint.py tests/dev/test_plan_lint_refs.py tests/dev/test_plan_lint.py
git commit -m "feat(v258): lint Context refs above v258 [ctx-refs]"
```

