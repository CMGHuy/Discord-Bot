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


@pytest.mark.parametrize("template", [
    "const a = `${xs.map(x => `\nconst ghost = 1;\n`)}`;\n",
    "const a = `${ { k: `}` }.k } ${'`'} /* ` */\n${`${b}\nconst ghost = 1;\n`}\n`;\n",
    "const a = `\\` ${/[`}]/.source}\nconst ghost = 1;\n`;\n",
    "const a = `${b\nconst ghost = 1;\n",  # never closed
])
def test_a_nested_template_hides_its_text(template):
    assert context_refs.resolve_web("x.ts", template, "ghost") is None
    assert context_refs.resolve_web("x.ts", template, "a").signature == Span(1, 1)


def test_code_after_a_nested_template_still_resolves():
    text = "const a = `${f(`x${y}`)} {`;\nconst real = 1;\n"
    assert context_refs.resolve_web("x.ts", text, "real").signature == Span(2, 2)


@pytest.mark.parametrize("statement", [
    "  return /`/.test(s);", "  return /'`/.test(s);", "  return s.some(c => /`/.test(c));",
    "  const f = c => /`/;", "  /`/.test(s);", "  return typeof /`/;", "  case /`/.source:",
    "  return /{/.test(s);",
])
def test_a_regex_after_an_arrow_keyword_or_line_start_is_masked(statement):
    text = f"function f(s) {{\n{statement}\n}}\nconst t = `\nconst ghost = 1;\n`;\nexport class C {{}}\n"
    assert context_refs.resolve_web("x.ts", text, "ghost") is None
    assert context_refs.resolve_web("x.ts", text, "t").signature == Span(4, 4)
    assert context_refs.outline("x.ts", text)[-1] == (Span(7, 7), "export class C {}")


def test_a_division_on_a_continuation_line_keeps_its_brackets():
    text = "const r = a\n  / (total / 2);\nexport class C {}\n"
    assert context_refs.outline("x.ts", text)[-1] == (Span(3, 3), "export class C {}")


@pytest.mark.parametrize("url", [
    "url(//cdn/x.png)", "url( //cdn/x.png )", "url(data:image/png;base64,AB//CD)",
    "url(//cdn/x.svg#icon)", "url(//cdn/#{$name}.png)", "url(//cdn/#{f($a)}.png)",
])
def test_an_unquoted_scss_url_is_not_a_comment(url):
    text = f".a {{ background: {url}; }}\n.b {{ x: y; }}\n"
    assert [span.start for span, _ in context_refs.outline("x.scss", text)] == [1, 2]
    assert context_refs.resolve_web("x.scss", text, ".b").signature == Span(2, 2)


@pytest.mark.parametrize("header", [
    "class A extends mix({\n  foo: 1,\n}) {",
    "class A extends mix(a > 1, {\n  foo: 1,\n}) {",
    "class A<T extends () => {\n  foo: 1,\n}> {",
    "class A extends B<{\n  foo: 1,\n}> implements I {",
])
def test_a_class_body_is_the_first_brace_outside_the_header_brackets(header):
    text = f"{header}\n  run() {{}}\n}}\n"
    assert context_refs.resolve_web("x.ts", text, "A.foo") is None
    assert context_refs.resolve_web("x.ts", text, "A.run").signature == Span(4, 4)


@pytest.mark.parametrize("symbol", ["hover", "before", "type", "text", "disabled"])
def test_scss_pseudo_classes_and_attributes_never_resolve(symbol):
    text = ".tile:hover { x: y; }\na::before { x: y; }\ninput[type=text] { x: y; }\n[disabled] { x: y; }\n"
    assert context_refs.resolve_web("x.scss", text, symbol) is None


def test_the_python_outline_is_reached_by_suffix():
    assert context_refs.outline("x.py", "def f():\n    pass\n") == [(Span(1, 2), "def f():")]
