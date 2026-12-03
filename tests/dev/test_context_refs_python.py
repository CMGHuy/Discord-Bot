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


@pytest.mark.parametrize(("text", "symbol", "signature"), [
    ("def f(a,\n      b): return a\n", "f", (1, 2)),
    ("def f(a='é',\n      b='ééééééé'): return a\n", "f", (1, 2)),
    ("class A:\n    def f(self,\n          b): return b\n", "A.f", (2, 3)),
    ("@dec\ndef f(a,\n      b): return a\n", "f", (1, 3)),
    ("class A(\n    Base): size = 1\n", "A", (1, 2)),
    ("def f(a,\n      b='é'\n      ):\n    return a\n", "f", (1, 3)),
    ("class A:\n    @dec\n    def f(self): pass\n", "A", (1, 1)),
    ("def f():\n    (yield)\n", "f", (1, 1)),
])
def test_a_signature_includes_the_line_its_body_shares_with_the_header(text, symbol, signature):
    assert context_refs.resolve_python(text, symbol).signature == Span(*signature)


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
