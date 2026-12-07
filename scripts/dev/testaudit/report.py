"""Analysis and report (v268 spec section 1 ``report``, section 4 Phase 2 order).

analyse_suite buckets one suite's tests, then applies exclusions: protected
and [keep] tests leave each candidate's nodeids (a protected test may still be
a survivor) and a candidate below its floor is dropped. DUP/SUBSUMED need the
suite's .test-audit/<suite>.coverage. The report ranks suites by removable
tests; Phase 2 dispatches groups in that order. Read-only: nothing is edited.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import replace
from pathlib import Path

from testaudit import REPO, collect, footprint
from testaudit.buckets import (BUCKET_ORDER, MERGE_BUCKETS, Candidate, find_contract, find_dup,
                               find_param, find_subsumed, removable_count)
from testaudit.protect import KeepList, exclusion_reason, load_keep
from testaudit.retired import find_dead, find_witness, witness_stamps
from testaudit.shapes import records_for_suite


def _analysis_path() -> Path:
    return collect.AUDIT_DIR / "analysis.json"


def _without(cand: Candidate, excluded: set[str]) -> Candidate | None:
    kept = tuple(n for n in cand.nodeids if n not in excluded)
    if len(kept) < (2 if cand.bucket in MERGE_BUCKETS else 1):
        return None
    if kept == cand.nodeids:
        return cand
    return replace(cand, nodeids=kept, removable=removable_count(cand.bucket, len(kept)))


def analyse_suite(suite: str, keep: KeepList, repo: Path = REPO) -> list[Candidate]:
    records = records_for_suite(suite, repo)
    excluded = {r.nodeid for r in records if exclusion_reason(r.nodeid, r.markers, keep)}
    cands = find_dead(records, suite, repo) + find_witness(records, suite, witness_stamps(repo))
    cands += find_param(records, suite) + find_contract(records, suite)
    cov = collect.suite_file(suite, ".coverage")
    if cov.is_file():
        fps = footprint.load_footprints(cov, repo)
        cands += find_dup(records, fps, suite) + find_subsumed(records, fps, suite)
    return [c for c in (_without(c, excluded) for c in cands) if c is not None]


def load_analysis(path: Path | None = None) -> dict[str, list[Candidate]]:
    data = json.loads((path or _analysis_path()).read_text(encoding="utf-8"))
    return {name: [Candidate.from_dict(d) for d in items] for name, items in data["suites"].items()}


def analyse(suites: list[str]) -> dict[str, list[Candidate]]:
    """Analyse these suites and merge them into analysis.json (other suites kept)."""
    keep = load_keep()
    fresh = {name: analyse_suite(name, keep) for name in suites}
    path = _analysis_path()
    merged = {**(load_analysis(path) if path.is_file() else {}), **fresh}
    payload = {"generated": dt.datetime.now().isoformat(timespec="seconds"),
               "suites": {name: [c.to_dict() for c in cands] for name, cands in merged.items()}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1) + "\n", encoding="utf-8")
    return fresh


def suite_order(analysis: dict[str, list[Candidate]]) -> list[tuple[str, int]]:
    totals = [(name, sum(c.removable for c in cands)) for name, cands in analysis.items()]
    return sorted(totals, key=lambda item: (-item[1], item[0]))


def _cell(text: str) -> str:
    return str(text).replace("|", "\\|")


def _order_table(analysis) -> list[str]:
    rows = ["| # | suite | removable | " + " | ".join(BUCKET_ORDER) + " |",
            "|" + "---|" * (len(BUCKET_ORDER) + 3)]
    for i, (name, total) in enumerate(suite_order(analysis), 1):
        counts = dict.fromkeys(BUCKET_ORDER, 0)
        for cand in analysis[name]:
            counts[cand.bucket] += cand.removable
        rows.append(f"| {i} | {name} | {total} | " + " | ".join(str(counts[b]) for b in BUCKET_ORDER) + " |")
    return rows


def _bucket_section(bucket: str, cands: list[Candidate]) -> list[str]:
    rows = [f"### {bucket} ({sum(c.removable for c in cands)} removable)", ""]
    if not cands:
        return rows + ["_no candidates_", ""]
    rows += ["| # | tests | survivor | removable | detail |", "|---|---|---|---|---|"]
    for i, c in enumerate(cands, 1):
        tests = "<br>".join(_cell(n) for n in c.nodeids)
        rows.append(f"| {i} | {tests} | {_cell(c.survivor or '-')} | {c.removable} | {_cell(c.detail)} |")
    return rows + [""]


def render_report(analysis: dict[str, list[Candidate]], missing_coverage=()) -> str:
    rows = ["# v268 test audit report", "",
            "Read-only. Removable = tests a batch removes if every candidate is acted on (a PARAM or "
            "CONTRACT merge of n tests removes n-1). Protected and [keep] tests are excluded. Act in "
            "gated batches (index Global Constraints); never auto-apply.", ""]
    missing = sorted(missing_coverage)
    if missing:
        rows += [f"DUP/SUBSUMED not computed (no coverage data): {', '.join(missing)}", ""]
    rows += ["## Suite order (Phase 2 dispatch order)", "", *_order_table(analysis), ""]
    for name, total in suite_order(analysis):
        rows += [f"## {name} — {total} removable", ""]
        for bucket in BUCKET_ORDER:
            rows += _bucket_section(bucket, [c for c in analysis[name] if c.bucket == bucket])
    return "\n".join(rows)


def write_report(analysis: dict[str, list[Candidate]]) -> Path:
    missing = [name for name in analysis if not collect.suite_file(name, ".coverage").is_file()]
    path = collect.AUDIT_DIR / "report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(analysis, missing), encoding="utf-8")
    return path
