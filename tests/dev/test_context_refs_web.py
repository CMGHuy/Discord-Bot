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
