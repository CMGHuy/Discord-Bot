"""Safety-gate comparison (v268 spec section 3 step 1; section 1, gate). Pure: no I/O.

A batch passes when every line and arc its vanished tests covered before is
still covered, by the suite's re-run or by another suite's stored coverage,
and no environment's skipped count rose. Exemptions drop the lines of code
that is itself dead (RETIRED-WITNESS batches only, spec section 2). The
runner that produces the inputs is gate_run.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from testaudit.footprint import EMPTY, Footprint, by_module

_SHOWN_LINES = 12


@dataclass
class GateResult:
    ok: bool
    lost: Footprint
    messages: list[str] = field(default_factory=list)


def vanished(before_tests: Iterable[str], after_tests: Iterable[str]) -> set[str]:
    """Deleted or merged tests: in the before list, gone from the after list."""
    return set(before_tests) - set(after_tests)


def lost(before: dict[str, Footprint], gone: set[str], still: Footprint) -> Footprint:
    """What the gone tests covered that nothing still covers."""
    covered = EMPTY
    for nodeid in sorted(gone):
        covered = covered.union(before.get(nodeid, EMPTY))
    return Footprint(covered.lines - still.lines, covered.arcs - still.arcs)


def parse_exempt(text: str) -> list[str]:
    """`path` or `path:line` per line; `#` starts a comment."""
    entries = []
    for raw in text.splitlines():
        entry = raw.split("#", 1)[0].strip()
        if entry:
            entries.append(entry.replace("\\", "/"))
    return entries


def _split(entry: str) -> tuple[str, int | None]:
    path, sep, tail = entry.rpartition(":")
    if sep and tail.isdigit():
        return path, int(tail)
    return entry, None


def _arc_kept(arc: tuple[str, int, int], files: set[str], lines: set[tuple[str, int]]) -> bool:
    """A negative endpoint is coverage.py's code-object marker, not a line: only positive ones match."""
    path, start, end = arc
    if path in files:
        return False
    return not any(n > 0 and (path, n) in lines for n in (start, end))


def apply_exemptions(lost: Footprint, exempt: Iterable[str]) -> Footprint:
    files: set[str] = set()
    lines: set[tuple[str, int]] = set()
    for entry in exempt:
        path, line = _split(entry)
        if line is None:
            files.add(path)
        else:
            lines.add((path, line))
    kept_lines = frozenset(item for item in lost.lines if item[0] not in files and item not in lines)
    kept_arcs = frozenset(arc for arc in lost.arcs if _arc_kept(arc, files, lines))
    return Footprint(kept_lines, kept_arcs)


def skip_rise(before: dict[str, int], after: dict[str, int]) -> list[str]:
    problems = []
    for env in sorted(set(before) | set(after)):
        if env not in before or env not in after:
            side = "before" if env not in before else "after"
            problems.append(f"skip count for the {env} env missing {side} the batch")
        elif after[env] > before[env]:
            problems.append(f"skipped tests rose in the {env} env: {before[env]} -> {after[env]}")
    return problems


def lost_messages(fp: Footprint, label: str = "LOST") -> list[str]:
    messages = []
    for path, part in by_module(fp).items():
        nums = sorted({n for _, n in part.lines})
        text = f"{label} {path}: {len(part.lines)} line(s), {len(part.arcs)} arc(s)"
        if nums:
            more = " ..." if len(nums) > _SHOWN_LINES else ""
            text += "; lines " + ", ".join(str(n) for n in nums[:_SHOWN_LINES]) + more
        messages.append(text)
    return messages


def evaluate(before: dict[str, Footprint], before_tests: Iterable[str], after_tests: Iterable[str],
             still: Footprint, skips_before: dict[str, int], skips_after: dict[str, int],
             exempt: Iterable[str] = ()) -> GateResult:
    exempt = list(exempt)
    gone = vanished(before_tests, after_tests)
    missing = apply_exemptions(lost(before, gone, still), exempt)
    shrunk = _survivor_loss(before, gone, still, exempt, missing)
    problems = (lost_messages(missing) + lost_messages(shrunk, "LOST (survivors)")
                + skip_rise(skips_before, skips_after))
    summary = f"vanished tests: {len(gone)}; lost lines: {len(missing.lines)}, arcs: {len(missing.arcs)}"
    unmeasured = len(gone - set(before))
    if unmeasured:
        summary += f"; vanished without a footprint: {unmeasured}"
    return GateResult(not problems, missing, [summary, *problems])


def _survivor_loss(before: dict[str, Footprint], gone: set[str], still: Footprint,
                   exempt: list[str], already: Footprint) -> Footprint:
    """What surviving tests covered before that nothing covers now (a test kept under its name
    but cut down), minus exemptions and minus what a vanished test's loss already reports."""
    survivors = set(before) - gone
    shrunk = apply_exemptions(lost(before, survivors, still), exempt)
    return Footprint(shrunk.lines - already.lines, shrunk.arcs - already.arcs)


def coverage_drop(before: Footprint, after: Footprint) -> dict[str, tuple[int, int]]:
    """Per module, how many lines and arcs `before` covered that `after` does not."""
    drops = {}
    for path, part in by_module(before).items():
        n_lines, n_arcs = len(part.lines - after.lines), len(part.arcs - after.arcs)
        if n_lines or n_arcs:
            drops[path] = (n_lines, n_arcs)
    return drops
