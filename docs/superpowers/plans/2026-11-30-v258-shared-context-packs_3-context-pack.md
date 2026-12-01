# v258 plan, part 3: context packs

**Spec:** [2026-11-30-v258-shared-context-packs-design.md](../specs/2026-11-30-v258-shared-context-packs-design.md)
**Index:** [2026-11-30-v258-shared-context-packs_0-index.md](2026-11-30-v258-shared-context-packs_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

# Phase 3: Build the packs

### Task V258-12: Excerpts, blob hash and long symbols

**Model:** sonnet -- one new module on finished contracts, with many small edge cases

**Files:**

- Create: `scripts/dev/context_pack.py`
- Create: `tests/dev/test_context_pack_excerpts.py` (suite `dev-setup`, already owns `tests/dev/`)

**Interfaces:**

- Consumes, from `scripts/dev/context_refs.py`: `RefsError`, `CodeItem(path, symbol, new_file, new_symbol)`, `RefRow(task_id, part, code, spec, needs)`, `Marks`, `Span(start, end)`, `Match(span, signature, others)`, `plan_marks`, `is_marked`, `parse_code_item`, `normalise_path`, `listed_files`, `safe_path`, `decode`, `resolve`, `outline`.
- Produces: `PART_BUDGET`, `TASK_BUDGET`, `MAX_SYMBOL_LINES`, `PackError`, `Excerpt`, `Resolution`, `blob_sha(data) -> str`, `extract(row, marks, root, listed) -> Resolution`, `render_excerpt(excerpt) -> str`, `pointer(excerpt) -> str`.

Rules: an excerpt always comes from the bytes on disk now. A row's own `+` item
that is not there yet is skipped silently; an item another row marks is
Unresolved. Every other failure of one item is a line in `unresolved` and never
stops the rest. `is_file()` before `safe_path` only decides "not there";
nothing is opened without `safe_path`.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_pack_excerpts.py`

````python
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
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_pack_excerpts.py`
Expected: a collection error, `context_pack.py` does not exist.

- [ ] **Step 3: Write** `scripts/dev/context_pack.py`

````python
"""Build the context packs of a plan whose index has `## Context refs` (v258 spec, section 2).

Excerpts are cut fresh from the checkout given by --root, never from an older
pack. Standard library only, no model calls. `context_refs` decides which paths
may be read; nothing here opens a referenced file without `safe_path`.
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import NamedTuple

# scripts/dev is sys.path[0] when run directly, but not when a test loads this
# file via spec_from_file_location (same reason as task_handoff.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import context_refs  # noqa: E402
from context_refs import CodeItem, Marks, Match, RefRow, RefsError, Span  # noqa: E402

PART_BUDGET = 40_000  # UTF-8 bytes of a part pack
TASK_BUDGET = 12_000  # UTF-8 bytes of one task's excerpts
MAX_SYMBOL_LINES = 80
NOT_CREATED = "created by this plan, not in this checkout"


class PackError(Exception):
    """A plan, part or task no pack can be built for; main() exits 2 with it."""


class Excerpt(NamedTuple):
    path: str
    span: Span
    blob: str                  # first 12 hex characters of the file's blob SHA-1
    body: str                  # fenced text
    pointers: tuple[str, ...]  # "path:start-end", duplicates of a bare name


class Resolution(NamedTuple):
    excerpts: list[Excerpt]
    unresolved: list[str]      # "path::Symbol -- reason"


class _Source(NamedTuple):
    path: str
    text: str
    blob: str


def blob_sha(data: bytes) -> str:
    """Git's blob id of the bytes on disk: no filters, no subprocess."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _fence(text: str, info: str) -> str:
    """`text` in a fence longer than any backtick run inside it."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    mark = "`" * max(3, longest + 1)
    return f"{mark}{info}\n{text}\n{mark}"


def _cut(text: str, span: Span) -> str:
    return "\n".join(text.splitlines()[span.start - 1:span.end])


def _info(path: str) -> str:
    return "python" if path.endswith((".py", ".pyi")) else Path(path).suffix.lstrip(".")


def _at(path: str, span: Span) -> str:
    return f"{path}:{span.start}-{span.end}"


def pointer(excerpt: Excerpt) -> str:
    return _at(excerpt.path, excerpt.span)


def render_excerpt(excerpt: Excerpt) -> str:
    lines = [f"### {pointer(excerpt)} (blob {excerpt.blob})", "", excerpt.body]
    if excerpt.pointers:
        lines += ["", "Same name also at: " + ", ".join(excerpt.pointers)]
    return "\n".join(lines)


def _label(item: CodeItem) -> str:
    return f"{item.path}::{item.symbol}" if item.symbol else item.path


def _absent(item: CodeItem, marks: Marks, reason: str) -> str | None:
    """Why `item` is not there; None when its own row says the plan creates it."""
    if item.new_file or item.new_symbol:
        return None
    return NOT_CREATED if context_refs.is_marked(item, marks) else reason


def _read_source(root: Path, rel: str, listed: frozenset[str]) -> _Source:
    path = context_refs.safe_path(root, rel, listed)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise RefsError(f"cannot be read: {exc.strerror or exc}") from exc
    return _Source(rel, context_refs.decode(data), blob_sha(data)[:12])


def _outline_excerpt(source: _Source) -> Excerpt | None:
    """A bare path yields its outline, never its body."""
    rows = context_refs.outline(source.path, source.text)
    if not rows:
        return None
    listing = "\n".join(f"{span.start}-{span.end}  {line}" for span, line in rows)
    whole = Span(1, len(source.text.splitlines()))
    return Excerpt(source.path, whole, source.blob, _fence(listing, "text"), ())


def _symbol_excerpt(source: _Source, match: Match) -> Excerpt:
    span, info = match.span, _info(source.path)
    body = _fence(_cut(source.text, span), info)
    if span.end - span.start + 1 > MAX_SYMBOL_LINES:
        last = min(match.signature.end, match.signature.start + MAX_SYMBOL_LINES - 1)
        signature = _cut(source.text, Span(match.signature.start, last))
        body = _fence(signature, info) + f"\nSignature only; the rest is {_at(source.path, span)}"
    others = tuple(_at(source.path, other) for other in match.others)
    return Excerpt(source.path, span, source.blob, body, others)


def _extract_item(item: CodeItem, marks: Marks, root: Path,
                  listed: frozenset[str]) -> tuple[Excerpt | None, str | None]:
    """(excerpt, None), (None, reason), or (None, None) for a silent skip."""
    rel = context_refs.normalise_path(item.path)
    if not (root / rel).is_file():
        return None, _absent(item, marks, "no such file")
    source = _read_source(root, rel, listed)
    if not item.symbol:
        excerpt = _outline_excerpt(source)
        return excerpt, None if excerpt else "no outline for this file"
    match = context_refs.resolve(rel, source.text, item.symbol)
    if match is None:
        return None, _absent(item, marks, "no declaration found")
    return _symbol_excerpt(source, match), None


def extract(row: RefRow, marks: Marks, root: Path, listed: frozenset[str]) -> Resolution:
    """One refs row's excerpts, cut from `root`, and what could not be resolved."""
    found = Resolution([], [])
    for item in row.code:
        try:
            excerpt, reason = _extract_item(item, marks, root, listed)
        except RefsError as exc:
            excerpt, reason = None, str(exc)
        if excerpt is not None and excerpt not in found.excerpts:
            found.excerpts.append(excerpt)
        line = f"{_label(item)} -- {reason}"
        if reason and line not in found.unresolved:
            found.unresolved.append(line)
    return found
````

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_pack_excerpts.py
git add scripts/dev/context_pack.py tests/dev/test_context_pack_excerpts.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed (the symlink test may skip on Windows); the gate exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/context_pack.py tests/dev/test_context_pack_excerpts.py
git commit -m "feat(v258): context_pack cuts hashed excerpts from refs rows (V258-12)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-13: Plan loading

**Model:** sonnet -- parsing on finished contracts, with a path-safety edge

**Files:**

- Modify: `scripts/dev/context_pack.py`
- Create: `tests/dev/test_context_pack_task.py`

**Interfaces:**

- Consumes: V258-12's module; `context_refs.parse_refs(text) -> (rows, problems)`, `md_section(text, heading)` (heading line first), `safe_path`, `listed_files`, `decode`; `plan_lint.plan_files`, `LEDGER_ROW_RE`, `PART_SUFFIX_RE` (existing).
- Produces: `Plan(base, index, index_text, rows, ledger, spec_text, brief_text)`, `main_checkout(start) -> Path`, `load_plan(index, main_root) -> Plan`, and the private `_load_index(index) -> Plan` (no brief) for the `task` command.

The spec link is followed only to a file git lists in the index's own checkout,
through `safe_path`, so a link can pull no ignored, denied or outside file into
a pack. The brief has one fixed path, `.superpowers/briefs/<base>.md` under the
main checkout; a missing or unreadable one gives `brief_text=None`.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_pack_task.py`

````python
"""context_pack: loading a plan, then the `task` command with its 12 KB budget."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "context_pack.py"
_SPEC = importlib.util.spec_from_file_location("context_pack", SCRIPT)
context_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_pack)
PackError = context_pack.PackError

BASE = "2026-12-01-v900-demo"
PLANS = "docs/superpowers/plans"
SPEC_REL = f"docs/superpowers/specs/{BASE}-design.md"
ROWS = [
    "V900-1 | part: 1 | code: pkg/a.py::one, pkg/gone.py::x | spec: Data flow | needs: -",
    "V900-2 | part: 1 | code: +pkg/new.py | spec: - | needs: V900-1",
    "V900-3 | part: 2b | code: pkg/a.py::small, pkg/a.py::one, pkg/a.py::two | spec: - | needs: -",
    "V900-4 | part: 2b | code: pkg/new.py::make, pkg/a.py::one | spec: - | needs: V900-2",
]


def _index(rows=ROWS, spec=f"../specs/{BASE}-design.md") -> str:
    ids = [row.split(" ")[0] for row in rows]
    return "\n".join([
        "# v900 Demo", "", "**Bump:** none", f"**Spec:** [spec]({spec})", "",
        "## Task ledger", "", "| Id | Title |", "|---|---|", *(f"| {i} | does {i} |" for i in ids), "",
        "## Context refs", "", "```text", *rows, "```", "", "## Handoff", "", "None.", ""])


def _function(name: str, size: int) -> str:
    """A function of at most 80 lines and roughly `size` bytes."""
    pad = "x" * (size // 60)
    return f"def {name}():\n" + "".join(f"    # {n} {pad}\n" for n in range(60)) + "    return 1\n\n\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "main"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    _write(root, "pkg/a.py", _function("one", 1000) + _function("small", 600) + _function("two", 3000))
    _write(root, SPEC_REL, "# Demo\n\n## Data flow\n\nBytes — in.\n")
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index())
    _write(root, f"{PLANS}/{BASE}_1-first.md", "# part 1\n")
    _write(root, ".gitignore", ".superpowers/\n")
    return root


def _index_path(root: Path) -> Path:
    return root / PLANS / f"{BASE}_0-index.md"


def _load(root: Path):
    return context_pack.load_plan(_index_path(root), root)


def test_load_plan_reads_rows_ledger_spec_and_brief(root):
    _write(root, f".superpowers/briefs/{BASE}.md", "## 6. Traps\n\nMind it.\n")
    plan = _load(root)
    assert plan.base == BASE
    assert [row.task_id for row in plan.rows] == ["V900-1", "V900-2", "V900-3", "V900-4"]
    assert list(plan.ledger) == ["V900-1", "V900-2", "V900-3", "V900-4"]
    assert plan.ledger["V900-2"] == "| V900-2 | does V900-2 |"
    assert "Bytes — in." in plan.spec_text
    assert "Mind it." in plan.brief_text


def test_a_part_file_finds_its_index(root):
    plan = context_pack.load_plan(root / PLANS / f"{BASE}_1-first.md", root)
    assert plan.index.name == f"{BASE}_0-index.md"


def test_a_missing_or_undecodable_brief_is_none(root):
    assert _load(root).brief_text is None
    brief = _write(root, f".superpowers/briefs/{BASE}.md", "x")
    brief.write_bytes(b"\xff\xfe\xff")
    assert _load(root).brief_text is None


def test_main_checkout_from_a_linked_worktree(root):
    git = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    wt = root.parent / "wt"
    subprocess.run([*git, "worktree", "add", "-q", "-b", "feat", str(wt)], check=True)
    assert context_pack.main_checkout(wt) == root.resolve()
    assert context_pack.main_checkout(root / "pkg") == root.resolve()


def test_main_checkout_outside_git_is_a_pack_error(tmp_path):
    with pytest.raises(PackError, match="not a git checkout"):
        context_pack.main_checkout(tmp_path / "nowhere")


@pytest.mark.parametrize("index,reason", [
    (_index(rows=[]).replace("## Context refs", "## Other"), "(?i)context refs"),
    (_index(rows=["V900-1 | code: pkg/a.py"]), "."),
    (_index(spec="../specs/gone.md"), "spec"),
    (_index(spec="../../../../outside.md"), "outside the checkout"),
    (_index(spec="../../../.env"), "spec cannot be read"),
    (_index(spec="../../../.superpowers/notes.md"), "spec cannot be read"),
    (_index().replace("**Spec:**", "Spec"), r"no \*\*Spec:\*\* link"),
])
def test_an_unusable_index_is_a_pack_error(root, index, reason):
    _write(root, ".env", "SECRET=1\n")
    _write(root, ".superpowers/notes.md", "x\n")
    _write(root.parent, "outside.md", "x\n")
    _write(root, f"{PLANS}/{BASE}_0-index.md", index)
    with pytest.raises(PackError, match=reason):
        _load(root)


def test_a_missing_index_is_a_pack_error(root):
    with pytest.raises(PackError, match="index not found"):
        context_pack.load_plan(root / "gone.md", root)
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_pack_task.py`
Expected: failures, `context_pack` has no attribute `load_plan` or `main_checkout`.

- [ ] **Step 3: Replace the import block of** `scripts/dev/context_pack.py`

Replace everything from `import hashlib` through `import context_refs  # noqa: E402`
(the `from context_refs import ...` line stays; V258-13b uses `argparse`, `Callable` and `Sequence`) with

````python
import argparse
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple, Sequence

# scripts/dev is sys.path[0] when run directly, but not when a test loads this
# file via spec_from_file_location (same reason as task_handoff.py).
sys.path.insert(0, str(Path(__file__).resolve().parent))
import context_refs  # noqa: E402
import plan_lint  # noqa: E402
````

- [ ] **Step 4: Append to the end of the same file**, after two blank lines

````python
class Plan(NamedTuple):
    base: str
    index: Path
    index_text: str
    rows: tuple[RefRow, ...]
    ledger: dict[str, str]  # task id -> its ledger row line, in ledger order
    spec_text: str
    brief_text: str | None


SPEC_LINK_RE = re.compile(r"^\*\*Spec:\*\*\s*\[[^\]]*\]\(([^)#]+)", re.M)


def _git(start: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(start), *args], capture_output=True, check=False)
    if done.returncode != 0:
        raise PackError(f"not a git checkout: {start}")
    return done.stdout.decode("utf-8").strip()


def main_checkout(start: Path) -> Path:
    """The main checkout's root, from any of its worktrees (via --git-common-dir)."""
    return (start / _git(start, "rev-parse", "--git-common-dir")).resolve().parent


def _read_text(path: Path, what: str) -> str:
    try:
        return context_refs.decode(path.read_bytes())
    except (OSError, RefsError) as exc:
        raise PackError(f"cannot read the {what} {path}: {exc}") from exc


def _spec_text(index: Path, index_text: str) -> str:
    """The spec behind the header's link: a listed file of the index's checkout, nothing else."""
    link = SPEC_LINK_RE.search(index_text)
    if link is None:
        raise PackError("the index has no **Spec:** link")
    top = Path(_git(index.parent, "rev-parse", "--show-toplevel")).resolve()
    target = Path(os.path.normpath(index.parent / link[1].strip()))
    if not target.is_relative_to(top):
        raise PackError(f"the spec is outside the checkout: {link[1]}")
    try:
        path = context_refs.safe_path(top, target.relative_to(top).as_posix(), context_refs.listed_files(top))
    except RefsError as exc:
        raise PackError(f"the spec cannot be read: {exc}") from exc
    return _read_text(path, "spec")


def _ledger(index_text: str) -> dict[str, str]:
    section = context_refs.md_section(index_text, "Task ledger") or ""
    rows = [(plan_lint.LEDGER_ROW_RE.match(line), line) for line in section.splitlines()]
    return {match[1]: line for match, line in rows if match}


def _load_index(index: Path) -> Plan:
    """The plan without its brief, which the `task` command never reads."""
    if not index.is_file():
        raise PackError(f"index not found: {index}")
    first = plan_lint.plan_files(index.resolve())[0]
    text = _read_text(first, "index")
    rows, problems = context_refs.parse_refs(text)
    if problems:
        raise PackError(problems[0])
    base = plan_lint.PART_SUFFIX_RE.sub("", first.name).removesuffix(".md")
    return Plan(base, first, text, tuple(rows), _ledger(text), _spec_text(first, text), None)


def _brief_text(main_root: Path, base: str) -> str | None:
    """A missing or unreadable brief costs its two sections, never the pack."""
    path = main_root / ".superpowers" / "briefs" / f"{base}.md"
    try:
        return _read_text(path, "brief")
    except PackError:
        return None


def load_plan(index: Path, main_root: Path) -> Plan:
    plan = _load_index(index)
    return plan._replace(brief_text=_brief_text(main_root, plan.base))
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_pack_task.py
python scripts/dev/testrun.py file tests/dev/test_context_pack_excerpts.py
git add scripts/dev/context_pack.py tests/dev/test_context_pack_task.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate exits 0.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_pack.py tests/dev/test_context_pack_task.py
git commit -m "feat(v258): context_pack loads a plan, its refs, ledger, spec and brief (V258-13)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-13b: The `task` command with its budget

**Model:** sonnet -- a budget loop and a small CLI on finished contracts

**Files:**

- Modify: `scripts/dev/context_pack.py`
- Modify: `tests/dev/test_context_pack_task.py` (created by V258-13)

**Interfaces:**

- Consumes: `_load_index`, `extract`, `render_excerpt`, `pointer`, `Resolution`, `TASK_BUDGET`; `context_refs.row_for(rows, task_id)`, `plan_marks`.
- Produces: `task_text(plan, task_id, root) -> str`, `main(argv=None) -> int` with the `task` command (V258-19 runs it as a subprocess: excerpts on stdout as UTF-8, a one-line `context_pack: <reason>` on **stderr** for exits 2 and 3). Private helpers for V258-16: `_size`, `_fit`, `_listed`, `_code_parts`, `_pointer_notes`, `_largest_first`, and the `# --- command line ---` block.

Text is excerpts, then `### Unresolved`, then `### Over budget`; never a `## `
heading, because it lands inside the handoff's `## Code`. A line under Over
budget is the pointer that replaces the excerpt.

- [ ] **Step 1: Append the failing tests** to `tests/dev/test_context_pack_task.py`, after two blank lines

````python
def _cli(root: Path, *args: str) -> tuple[int, str, str]:
    done = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=root, capture_output=True, timeout=60)
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8", "replace")


def _task(root: Path, task_id: str) -> tuple[int, str, str]:
    return _cli(root, "task", str(_index_path(root)), task_id, "--root", str(root))


def test_task_text_has_excerpts_then_unresolved_and_no_h2(root):
    text = context_pack.task_text(_load(root), "V900-1", root)
    assert text.startswith("### pkg/a.py:1-62 (blob ")
    assert text.endswith("### Unresolved\n\n- pkg/gone.py::x -- no such file\n")
    assert not [line for line in text.splitlines() if line.startswith("## ")]
    assert "### Over budget" not in text


def test_a_split_task_uses_its_parents_row(root):
    plan = _load(root)
    assert context_pack.task_text(plan, "V900-1b", root) == context_pack.task_text(plan, "V900-1", root)


@pytest.mark.parametrize("task_id", ["V900-9", "V900-1c"])
def test_an_unknown_task_is_a_pack_error(root, task_id):
    with pytest.raises(PackError, match=f"no Context refs row for {task_id}"):
        context_pack.task_text(_load(root), task_id, root)


def test_a_file_a_needed_task_has_not_merged_is_unresolved(root):
    text = context_pack.task_text(_load(root), "V900-4", root)
    assert "- pkg/new.py::make -- created by this plan, not in this checkout" in text


def test_nothing_resolved_is_empty_text(root):
    assert context_pack.task_text(_load(root), "V900-2", root) == ""


def test_the_largest_excerpt_becomes_a_pointer_first(root, monkeypatch):
    plan = _load(root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 10**6)
    whole = context_pack.task_text(plan, "V900-3", root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", len(whole.encode("utf-8")) - 1)
    text = context_pack.task_text(plan, "V900-3", root)
    assert "def two" not in text and "def one" in text and "def small" in text
    notes = text.partition("### Over budget\n\n")[2].splitlines()
    assert len(notes) == 1
    assert notes[0].startswith("- pkg/a.py:129-190 (blob ") and notes[0].endswith("-- read it there")


def test_a_budget_met_exactly_shrinks_nothing(root, monkeypatch):
    plan = _load(root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 10**6)
    whole = context_pack.task_text(plan, "V900-3", root)
    monkeypatch.setattr(context_pack, "TASK_BUDGET", len(whole.encode("utf-8")))
    assert context_pack.task_text(plan, "V900-3", root) == whole


def test_still_over_after_every_reduction_says_so_and_keeps_the_pointers(root, monkeypatch):
    monkeypatch.setattr(context_pack, "TASK_BUDGET", 50)
    text = context_pack.task_text(_load(root), "V900-3", root)
    assert "def " not in text
    assert text.count("-- read it there") == 3
    assert "of a 50 byte budget after every reduction" in text


def test_the_default_task_budget_holds(root):
    rows = ["V900-1 | part: 1 | code: pkg/b.py::f0, pkg/b.py::f1, pkg/b.py::f2, pkg/b.py::f3 | spec: - | needs: -"]
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index(rows=rows))
    _write(root, "pkg/b.py", "".join(_function(f"f{n}", 5000) for n in range(4)))
    text = context_pack.task_text(_load(root), "V900-1", root)
    assert 4000 < len(text.encode("utf-8")) <= context_pack.TASK_BUDGET == 12_000


def test_cli_prints_utf8_excerpts_and_exits_0(root):
    _write(root, "pkg/a.py", 'def one():\n    return "é €"\n')
    code, out, err = _task(root, "V900-1")
    assert (code, err) == (0, "")
    assert '"é €"' in out and "\r" not in out


def test_cli_cuts_from_the_given_root_not_from_the_indexs_checkout(root, tmp_path):
    other = tmp_path / "other"
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    _write(other, "pkg/a.py", "def one():\n    return 'other root'\n")
    code, out, _ = _cli(root, "task", str(_index_path(root)), "V900-1", "--root", str(other))
    assert code == 0 and "other root" in out


def test_cli_never_reads_the_brief(root):
    (root / ".superpowers" / "briefs" / f"{BASE}.md").mkdir(parents=True)
    assert _task(root, "V900-1")[0] == 0


def test_cli_exits_2_with_one_line(root):
    for args in (["V900-9", "--root", str(root)], ["V900-1", "--root", str(root.parent / "nowhere")]):
        code, out, err = _cli(root, "task", str(_index_path(root)), *args)
        assert (code, out) == (2, "")
        assert err.startswith("context_pack: ") and len(err.splitlines()) == 1


def test_cli_exits_2_on_malformed_refs(root):
    _write(root, f"{PLANS}/{BASE}_0-index.md", _index(rows=["V900-1 | nonsense"]))
    code, out, err = _task(root, "V900-1")
    assert (code, out) == (2, "") and len(err.splitlines()) == 1


def test_cli_exits_3_when_nothing_resolves(root):
    code, out, err = _task(root, "V900-2")
    assert (code, out) == (3, "")
    assert err.strip() == "context_pack: nothing resolved to an excerpt for V900-2"


def test_cli_without_a_command_exits_2(root):
    assert _cli(root)[0] == 2
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_pack_task.py`
Expected: failures, `context_pack` has no attribute `task_text`; V258-13's tests still pass.

- [ ] **Step 3: Append to the end of** `scripts/dev/context_pack.py`, after two blank lines

````python
def _size(text: str) -> int:
    return len(text.encode("utf-8"))


def _fit(compose: Callable[[list[int], list[str]], str], order: Sequence[int], budget: int) -> str:
    """Shrink units in `order` until compose(shrunk units, extra notes) fits `budget`."""
    shrunk: list[int] = []
    text = compose(shrunk, [])
    for unit in order:
        if _size(text) <= budget:
            return text
        shrunk.append(unit)
        text = compose(shrunk, [])
    if _size(text) <= budget:
        return text
    return compose(shrunk, [f"still {_size(text)} bytes of a {budget} byte budget after every reduction"])


def _listed(heading: str, lines: Sequence[str]) -> list[str]:
    return [heading + "\n\n" + "\n".join(f"- {line}" for line in lines)] if lines else []


def _code_parts(resolution: Resolution, gone: Sequence[int]) -> list[str]:
    return [render_excerpt(e) for i, e in enumerate(resolution.excerpts) if i not in gone]


def _pointer_notes(resolution: Resolution, gone: Sequence[int]) -> list[str]:
    return [f"{pointer(resolution.excerpts[i])} (blob {resolution.excerpts[i].blob}) -- read it there"
            for i in gone]


def _largest_first(resolution: Resolution) -> list[int]:
    sizes = [_size(render_excerpt(e)) for e in resolution.excerpts]
    return sorted(range(len(sizes)), key=lambda i: (-sizes[i], i))


def task_text(plan: Plan, task_id: str, root: Path) -> str:
    """One task's excerpts within TASK_BUDGET, for its handoff's Code; "" when nothing resolved."""
    row = context_refs.row_for(plan.rows, task_id)
    if row is None:
        raise PackError(f"no Context refs row for {task_id}")
    found = extract(row, context_refs.plan_marks(plan.rows), root, context_refs.listed_files(root))
    if not found.excerpts:
        return ""

    def compose(gone: list[int], extra: list[str]) -> str:
        parts = _code_parts(found, gone) + _listed("### Unresolved", found.unresolved)
        parts += _listed("### Over budget", _pointer_notes(found, gone) + extra)
        return "\n\n".join(parts) + "\n"

    return _fit(compose, _largest_first(found), TASK_BUDGET)
````

- [ ] **Step 4: Append the command line to the same file**, after two blank lines

````python
# --- command line ---


def _run_task(args: argparse.Namespace) -> int:
    text = task_text(_load_index(args.index), args.task_id, args.root)
    if not text:
        print(f"context_pack: nothing resolved to an excerpt for {args.task_id}", file=sys.stderr)
        return 3
    sys.stdout.buffer.write(text.encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="context_pack.py", description="Build a plan's context packs.")
    commands = parser.add_subparsers(dest="command", required=True)
    task = commands.add_parser("task", help="print one task's code excerpts")
    task.add_argument("index", type=Path)
    task.add_argument("task_id")
    task.add_argument("--root", type=Path, required=True, help="the worktree the excerpts are cut from")
    task.set_defaults(run=_run_task)
    return parser


def _one_line(exc: Exception) -> str:
    return " ".join(str(exc).split())


def main(argv: list[str] | None = None) -> int:
    """Exit 0 written, 2 with a one-line reason on stderr, 3 when nothing resolved to an excerpt."""
    args = _parser().parse_args(argv)
    try:
        return args.run(args)
    except (PackError, RefsError, OSError) as exc:
        print(f"context_pack: {_one_line(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
````

- [ ] **Step 5: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_pack_task.py
python scripts/dev/testrun.py file tests/dev/test_context_pack_excerpts.py
git add scripts/dev/context_pack.py tests/dev/test_context_pack_task.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate exits 0.

- [ ] **Step 6: Commit**

```bash
git add scripts/dev/context_pack.py tests/dev/test_context_pack_task.py
git commit -m "feat(v258): context_pack task command within 12 KB (V258-13b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V258-14: The part pack's sections in order

**Model:** sonnet -- assembling finished helpers, several absent-section cases

**Files:**

- Modify: `scripts/dev/context_pack.py`
- Create: `tests/dev/test_context_pack_part.py`

**Interfaces:**

- Consumes: `Plan`, `PackError`, `Resolution`, `extract` (V258-12, V258-13); `context_refs.md_section`, `brief_section(text, name)`, `row_for`, `plan_marks`, `listed_files`.
- Produces: `Section(name, body, pointer)`, `part_sections(plan, suffix, root) -> tuple[list[Section], Resolution]`; `SPEC_PREFIX = "Spec: "`, `BRIEF_PREFIX = "Brief: "` (V258-16 selects sections by them).

`part_sections` returns, in order: Global Constraints; this part's ledger rows;
the rows they need; the named spec sections; the brief's Test patterns and
Traps. Findings (V258-15) follow them, and Code, Unresolved and Over budget are
composed from the `Resolution` (V258-16). A section that cannot be found is
left out with a line under `unresolved`. `pointer` is empty for what never shrinks.

- [ ] **Step 1: Write the failing tests** in `tests/dev/test_context_pack_part.py`

````python
"""context_pack.part_sections: what a part pack holds, in the spec's order."""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("context_pack", ROOT / "scripts" / "dev" / "context_pack.py")
context_pack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_pack)

BASE = "2026-12-01-v900-demo"
ROWS = [
    "V900-1 | part: 1 | code: pkg/a.py::one | spec: Data flow | needs: -",
    "V900-2 | part: 2b | code: pkg/a.py::one, pkg/gone.py | spec: Tests; Data flow | needs: V900-1",
    "V900-3 | part: 2b | code: pkg/a.py::one, pkg/a.py::two, +pkg/new.py | spec: Data flow | needs: V900-2, V900-1",
]
SPEC = """# Demo

## Data flow

Bytes in.

### Detail

Deeper.

## Tests

Many.
"""
BRIEF = """# Brief

## 4. Test patterns

Fixture `root`.

## 5. Symbols

None.

## 6. Traps

CRLF.
"""
LEDGER_HEAD = "| Id | Title |\n|---|---|\n"


def _index(rows=ROWS, ids=("V900-1", "V900-2", "V900-3", "V900-3b")) -> str:
    ledger = "".join(f"| {i} | does {i} |\n" for i in ids)
    refs_block = "```text\n" + "\n".join(rows) + "\n```\n"
    return ("# v900 Demo\n\n**Spec:** [spec](../specs/demo-design.md)\n\n"
            "## Global Constraints\n\n- Python only.\n\n```bash\n## not a heading\n```\n\n- Second.\n\n"
            f"## Task ledger\n\n{LEDGER_HEAD}{ledger}\nTask notes.\n\n## Context refs\n\n{refs_block}\n")


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@pytest.fixture
def root(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    _write(tmp_path, ".gitignore", ".superpowers/\n")
    _write(tmp_path, "pkg/a.py", "def one():\n    return 1\n\n\ndef two():\n    return 2\n")
    _write(tmp_path, "docs/superpowers/specs/demo-design.md", SPEC)
    _write(tmp_path, f".superpowers/briefs/{BASE}.md", BRIEF)
    _write(tmp_path, f"docs/superpowers/plans/{BASE}_0-index.md", _index())
    return tmp_path


def _part(root: Path, suffix: str):
    plan = context_pack.load_plan(root / f"docs/superpowers/plans/{BASE}_0-index.md", root)
    sections, found = context_pack.part_sections(plan, suffix, root)
    return sections, found, {s.name: s for s in sections}


def test_sections_come_in_the_spec_order(root):
    sections, _, _ = _part(root, "2b")
    assert [s.name for s in sections] == [
        "Global Constraints", "Ledger rows of part 2b", "Ledger rows they need",
        "Spec: Tests", "Spec: Data flow", "Brief: Test patterns", "Brief: Traps"]


def test_constraints_are_whole_and_never_shrink(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Global Constraints"] == (
        "Global Constraints", "- Python only.\n\n```bash\n## not a heading\n```\n\n- Second.", "")


def test_ledger_rows_include_a_split_task_without_its_own_row(root):
    _, _, by_name = _part(root, "2b")
    section = by_name["Ledger rows of part 2b"]
    assert section.body == LEDGER_HEAD + "\n".join(
        f"| {i} | does {i} |" for i in ("V900-2", "V900-3", "V900-3b"))
    assert section.pointer == ""


def test_needed_rows_exclude_this_parts_own_tasks(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Ledger rows they need"].body == LEDGER_HEAD + "| V900-1 | does V900-1 |"


def test_a_part_that_needs_nothing_has_no_needs_section(root):
    _, _, by_name = _part(root, "1")
    assert "Ledger rows they need" not in by_name


def test_spec_sections_carry_subsections_once_and_a_pointer(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Spec: Data flow"] == (
        "Spec: Data flow", "Bytes in.\n\n### Detail\n\nDeeper.", "read `Data flow` in the spec")


def test_only_the_two_brief_sections_are_taken(root):
    _, _, by_name = _part(root, "2b")
    assert by_name["Brief: Test patterns"].body == "Fixture `root`."
    assert by_name["Brief: Traps"].body == "CRLF."


def test_code_is_deduplicated_over_tasks_and_unresolved_is_listed(root):
    _, found, _ = _part(root, "2b")
    assert [context_pack.pointer(e) for e in found.excerpts] == ["pkg/a.py:1-2", "pkg/a.py:5-6"]
    assert found.unresolved == ["pkg/gone.py -- no such file"]


def test_a_missing_brief_heading_is_unresolved_and_the_other_stays(root):
    _write(root, f".superpowers/briefs/{BASE}.md", BRIEF.replace("## 4. Test patterns", "## Patterns"))
    _, found, by_name = _part(root, "1")
    assert "Brief: Traps" in by_name and "Brief: Test patterns" not in by_name
    assert found.unresolved == ["brief section `Test patterns` -- missing"]


def test_without_a_brief_both_sections_are_unresolved(root):
    (root / f".superpowers/briefs/{BASE}.md").unlink()
    _, found, _ = _part(root, "1")
    assert found.unresolved == ["brief section `Test patterns` -- missing", "brief section `Traps` -- missing"]


def _rewrite(root: Path, text: str) -> None:
    _write(root, f"docs/superpowers/plans/{BASE}_0-index.md", text)


def test_missing_spec_heading_constraints_and_needs_are_unresolved(root):
    row = "V900-1 | part: 1 | code: pkg/a.py::one | spec: Nope | needs: V900-8"
    text = _index(rows=[row], ids=("V900-1",)).replace("## Global Constraints", "## Rules")
    _rewrite(root, text)
    _, found, _ = _part(root, "1")
    assert found.unresolved == ["Global Constraints -- section missing in the index",
                                "needs V900-8 -- no ledger row", "spec heading `Nope` -- not in the spec"]


def test_an_empty_row_still_has_its_constraints_and_ledger(root):
    _rewrite(root, _index(rows=["V900-1 | part: 0 | code: - | spec: - | needs: -"], ids=("V900-1",)))
    sections, found, _ = _part(root, "0")
    assert [s.name for s in sections] == [
        "Global Constraints", "Ledger rows of part 0", "Brief: Test patterns", "Brief: Traps"]
    assert found == ([], [])


@pytest.mark.parametrize("suffix", ["2", "9", "../x", ""])
def test_an_unknown_part_is_a_pack_error(root, suffix):
    with pytest.raises(context_pack.PackError, match="no task of part"):
        _part(root, suffix)
````

- [ ] **Step 2: Run them and see them fail**

Run: `python scripts/dev/testrun.py file tests/dev/test_context_pack_part.py`
Expected: failures, `context_pack` has no attribute `part_sections`.

- [ ] **Step 3: Insert into** `scripts/dev/context_pack.py`, directly above the `# --- command line ---` line, two blank lines on either side

````python
class Section(NamedTuple):
    name: str
    body: str
    pointer: str  # replaces the body when the budget shrinks it; "" never shrinks


SPEC_PREFIX = "Spec: "
BRIEF_PREFIX = "Brief: "
BRIEF_SECTIONS = ("Test patterns", "Traps")


def _part_ids(plan: Plan, suffix: str) -> list[str]:
    """Ledger ids of one part; a `<id>b` without its own refs row belongs to `<id>`'s part."""
    rows = {task: context_refs.row_for(plan.rows, task) for task in plan.ledger}
    ids = [task for task, row in rows.items() if row is not None and row.part == suffix]
    if not ids:
        raise PackError(f"no task of part {suffix} in the ledger and Context refs")
    return ids


def _part_rows(plan: Plan, ids: Sequence[str]) -> list[RefRow]:
    return list(dict.fromkeys(context_refs.row_for(plan.rows, task) for task in ids))


def _inner(section: str) -> str:
    """A Markdown section without its heading line."""
    return section.partition("\n")[2].strip("\n")


def _ledger_table(plan: Plan, ids: Sequence[str]) -> str:
    section = context_refs.md_section(plan.index_text, "Task ledger") or ""
    head = [line for line in section.splitlines() if line.startswith("|")][:2]
    return "\n".join(head + [plan.ledger[task] for task in ids])


def _constraints(plan: Plan, missing: list[str]) -> list[Section]:
    text = context_refs.md_section(plan.index_text, "Global Constraints")
    if text is None:
        missing.append("Global Constraints -- section missing in the index")
        return []
    return [Section("Global Constraints", _inner(text), "")]


def _needed(plan: Plan, ids: Sequence[str], rows: Sequence[RefRow], missing: list[str]) -> list[Section]:
    wanted = dict.fromkeys(need for row in rows for need in row.needs if need not in ids)
    missing += [f"needs {need} -- no ledger row" for need in wanted if need not in plan.ledger]
    known = [task for task in plan.ledger if task in wanted]
    return [Section("Ledger rows they need", _ledger_table(plan, known), "")] if known else []


def _spec_sections(plan: Plan, rows: Sequence[RefRow], missing: list[str]) -> list[Section]:
    found = []
    for heading in dict.fromkeys(name for row in rows for name in row.spec):
        text = context_refs.md_section(plan.spec_text, heading)
        if text is None:
            missing.append(f"spec heading `{heading}` -- not in the spec")
        else:
            found.append(Section(SPEC_PREFIX + heading, _inner(text), f"read `{heading}` in the spec"))
    return found


def _brief_sections(plan: Plan, missing: list[str]) -> list[Section]:
    found = []
    for name in BRIEF_SECTIONS:
        text = context_refs.brief_section(plan.brief_text or "", name)
        if text is None:
            missing.append(f"brief section `{name}` -- missing")
        else:
            found.append(Section(BRIEF_PREFIX + name, _inner(text), f"read `{name}` in the brief"))
    return found


def _extract_all(plan: Plan, rows: Sequence[RefRow], root: Path) -> Resolution:
    marks, listed = context_refs.plan_marks(plan.rows), context_refs.listed_files(root)
    parts = [extract(row, marks, root, listed) for row in rows]
    return Resolution(list(dict.fromkeys(e for part in parts for e in part.excerpts)),
                      list(dict.fromkeys(line for part in parts for line in part.unresolved)))


def part_sections(plan: Plan, suffix: str, root: Path) -> tuple[list[Section], Resolution]:
    """A part pack's sections before Findings, and its code excerpts with everything unresolved."""
    ids = _part_ids(plan, suffix)
    rows = _part_rows(plan, ids)
    missing: list[str] = []
    sections = _constraints(plan, missing)
    sections.append(Section(f"Ledger rows of part {suffix}", _ledger_table(plan, ids), ""))
    sections += _needed(plan, ids, rows, missing)
    sections += _spec_sections(plan, rows, missing)
    sections += _brief_sections(plan, missing)
    found = _extract_all(plan, rows, root)
    return sections, Resolution(found.excerpts, missing + found.unresolved)
````

- [ ] **Step 4: Run the tests and the complexity gate**

```bash
python scripts/dev/testrun.py file tests/dev/test_context_pack_part.py
python scripts/dev/testrun.py file tests/dev/test_context_pack_task.py
git add scripts/dev/context_pack.py tests/dev/test_context_pack_part.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed; the gate exits 0.

- [ ] **Step 5: Commit**

```bash
git add scripts/dev/context_pack.py tests/dev/test_context_pack_part.py
git commit -m "feat(v258): the sections of a part pack in order (V258-14)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
