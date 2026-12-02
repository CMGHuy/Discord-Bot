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
