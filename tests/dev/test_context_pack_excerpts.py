"""context_pack.extract: what a refs row becomes, and what may never reach a pack."""
from __future__ import annotations

import hashlib
import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("context_pack", ROOT / "scripts" / "dev" / "context_pack.py")
context_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_pack)
refs = context_pack.context_refs

MODULE = '''import os


@decorated
def build(a):
    """Doc."""
    return a


class Box:
    def build(self):
        return 1
'''
DENIED = [".env", ".env.example", "data/universe/u.py", "logs/l.py", "scripts/ops/ssh-hetzner.sh"]


@pytest.fixture
def root(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _write(tmp_path, "pkg/mod.py", MODULE)
    _write(tmp_path, ".gitignore", "ignored.py\n")
    return tmp_path


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _row(*items: str):
    return refs.RefRow("V900-1", "1", tuple(refs.parse_code_item(i) for i in items), (), ())


def _extract(root: Path, *items: str, others: tuple = ()):
    row = _row(*items)
    marks = refs.plan_marks([row, _row(*others)])
    return context_pack.extract(row, marks, root, refs.listed_files(root))


def test_blob_sha_is_gits_blob_id():
    assert context_pack.blob_sha(b"") == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
    data = "é\r\n".encode("utf-8")
    assert context_pack.blob_sha(data) == hashlib.sha1(b"blob 4\0" + data).hexdigest()


def test_symbol_excerpt_has_decorator_span_hash_and_duplicates(root):
    found = _extract(root, "pkg/mod.py::build")
    assert found.unresolved == []
    (excerpt,) = found.excerpts
    sha = context_pack.blob_sha((root / "pkg/mod.py").read_bytes())[:12]
    assert excerpt.span == (4, 7)
    assert context_pack.pointer(excerpt) == "pkg/mod.py:4-7"
    text = context_pack.render_excerpt(excerpt)
    assert text.startswith(f"### pkg/mod.py:4-7 (blob {sha})\n\n```python\n@decorated\ndef build(a):")
    assert excerpt.pointers == ("pkg/mod.py:11-12",)
    assert text.endswith("Same name also at: pkg/mod.py:11-12")


def test_dotted_path_names_the_method(root):
    (excerpt,) = _extract(root, "pkg/mod.py::Box.build").excerpts
    assert excerpt.span == (11, 12)
    assert "Same name" not in context_pack.render_excerpt(excerpt)


def test_an_uncommitted_edit_changes_hash_and_span(root):
    (before,) = _extract(root, "pkg/mod.py::build").excerpts
    _write(root, "pkg/mod.py", "# new first line\n" + MODULE)
    (after,) = _extract(root, "pkg/mod.py::build").excerpts
    assert after.blob != before.blob
    assert after.span == (5, 8)


def test_crlf_numbers_agree_and_the_body_has_no_carriage_return(root):
    _write(root, "pkg/crlf.py", MODULE.replace("\n", "\r\n"))
    (excerpt,) = _extract(root, "pkg/crlf.py::build").excerpts
    assert excerpt.span == (4, 7)
    assert "\r" not in excerpt.body


def test_non_ascii_text_survives(root):
    _write(root, "pkg/uni.py", 'def price():\n    return "5 € — é"\n')
    (excerpt,) = _extract(root, "pkg/uni.py::price").excerpts
    assert '"5 € — é"' in excerpt.body


def test_bare_path_is_an_outline_never_the_body(root):
    (excerpt,) = _extract(root, "pkg/mod.py").excerpts
    assert excerpt.span == (1, 12)
    assert "10-12  class Box:" in excerpt.body
    assert "return a" not in excerpt.body


def test_bare_path_without_an_outline_is_unresolved(root):
    _write(root, "notes.txt", "hello\n")
    assert _extract(root, "notes.txt") == ([], ["notes.txt -- no outline for this file"])


@pytest.mark.parametrize("lines,whole", [(80, True), (81, False)])
def test_a_symbol_over_80_lines_is_signature_plus_pointer(root, lines, whole):
    body = "".join(f"    x{n} = {n}\n" for n in range(lines - 1))
    _write(root, "pkg/long.py", "def long(a):\n" + body)
    (excerpt,) = _extract(root, "pkg/long.py::long").excerpts
    assert excerpt.span == (1, lines)
    assert "def long(a):" in excerpt.body
    assert ("x40 = 40" in excerpt.body) is whole
    assert (f"Signature only; the rest is pkg/long.py:1-{lines}" in excerpt.body) is not whole


def test_the_fence_is_longer_than_any_run_inside(root):
    _write(root, "pkg/md.py", 'def doc():\n    return "````"\n')
    (excerpt,) = _extract(root, "pkg/md.py::doc").excerpts
    lines = excerpt.body.splitlines()
    assert (lines[0], lines[-1]) == ("`````python", "`````")


def test_the_same_item_twice_is_one_excerpt(root):
    assert len(_extract(root, "pkg/mod.py::Box.build", "pkg/mod.py::Box.build").excerpts) == 1


def test_an_empty_row_resolves_to_nothing(root):
    assert _extract(root) == ([], [])


@pytest.mark.parametrize("item", ["+pkg/new.py", "+pkg/new.py::make", "pkg/mod.py::+make", "+pkg/mod.py::make"])
def test_an_own_plus_item_that_does_not_exist_is_silent(root, item):
    assert _extract(root, item) == ([], [])


@pytest.mark.parametrize("item", ["+pkg/mod.py::build", "pkg/mod.py::+build"])
def test_a_plus_item_that_exists_is_extracted(root, item):
    (excerpt,) = _extract(root, item).excerpts
    assert excerpt.span == (4, 7)


@pytest.mark.parametrize("item,mark", [("pkg/new.py::make", "+pkg/new.py"),
                                       ("pkg/mod.py::make", "pkg/mod.py::+make")])
def test_an_item_another_row_creates_is_unresolved_until_it_is_merged(root, item, mark):
    found = _extract(root, item, others=(mark,))
    assert found == ([], [f"{item} -- created by this plan, not in this checkout"])


def test_missing_file_and_missing_symbol_are_unresolved(root):
    found = _extract(root, "pkg/gone.py::x", "pkg/mod.py::nothing")
    assert found == ([], ["pkg/gone.py::x -- no such file", "pkg/mod.py::nothing -- no declaration found"])


def test_a_syntax_error_or_bad_bytes_is_unresolved_and_the_rest_goes_on(root):
    _write(root, "pkg/bad.py", "def broken(:\n")
    (root / "pkg/latin.py").write_bytes(b"x = '\xff\xfe'\n")
    found = _extract(root, "pkg/bad.py::broken", "pkg/latin.py::x", "pkg/mod.py::Box.build")
    assert len(found.excerpts) == 1
    assert [line.split(" -- ")[0] for line in found.unresolved] == ["pkg/bad.py::broken", "pkg/latin.py::x"]


@pytest.mark.parametrize("rel", ["ignored.py", *DENIED])
def test_denied_and_ignored_files_never_become_an_excerpt(root, rel):
    _write(root, rel, "def secret():\n    return 'TOP'\n")
    found = _extract(root, rel)
    assert found.excerpts == []
    assert len(found.unresolved) == 1 and "TOP" not in found.unresolved[0]


@pytest.mark.parametrize("path", ["../outside.py", "a/../../outside.py", "..\\outside.py", "/etc/passwd",
                                  "C:/x.py", "\\\\host\\x.py"])
def test_a_path_out_of_the_root_is_unresolved(root, path):
    (root.parent / "outside.py").write_text("def out(): pass\n", encoding="utf-8")
    row = refs.RefRow("V900-1", "1", (refs.CodeItem(path, "out", False, False),), (), ())
    found = context_pack.extract(row, refs.plan_marks([row]), root, refs.listed_files(root))
    assert found.excerpts == [] and len(found.unresolved) == 1


def test_a_symlink_out_of_the_root_is_unresolved(root, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "o.py"
    outside.write_text("def out(): pass\n", encoding="utf-8")
    try:
        (root / "link.py").symlink_to(outside)
    except OSError:
        pytest.skip("this OS refuses to create a symlink")
    found = _extract(root, "link.py::out")
    assert found.excerpts == [] and len(found.unresolved) == 1
