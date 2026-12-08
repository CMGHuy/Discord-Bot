#!/usr/bin/env python
"""v268 test audit CLI -- read-only: it never edits a test.

Subcommands arrive task by task: inventory (V268-3); collect, skips (V268-6);
analyse, report (V268-9); gate, coverage-diff (V268-11); mutate (V268-12).
Each is registered by an ``_add_<name>(sub)`` helper called from build_parser().
Spec: docs/superpowers/specs/2026-12-07-v268-test-consolidation-design.md
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testaudit import collect, footprint, gate_run, inventory, mutate, protect, report  # noqa: E402

import suites  # noqa: E402  (scripts/dev, on sys.path above)


def _check_inventory(records, keep) -> int:
    try:
        saved = inventory.load_inventory()
    except FileNotFoundError:
        print(f"no inventory at {inventory.INVENTORY_FILE}; run `inventory --write` first")
        return 1
    gone = inventory.missing(saved, records, keep)
    for nodeid in gone:
        print(f"MISSING {nodeid}")
    print(f"inventory check: {len(saved) - len(gone)}/{len(saved)} protected tests present")
    return 1 if gone else 0


def _cmd_inventory(args: argparse.Namespace) -> int:
    records = inventory.all_records()
    keep = protect.load_keep()
    payload = inventory.inventory_payload(records, keep)
    print(f"protected tests: {len(payload['tests'])}, invariant marker: {payload['marker_count']}")
    if args.check and _check_inventory(records, keep):
        return 1
    if args.write:
        print(f"wrote {inventory.write_inventory(payload)}")
    return 0


def _add_inventory(sub) -> None:
    p = sub.add_parser("inventory", help="list protected tests (path allowlist, marker, [protected])")
    p.add_argument("--write", action="store_true", help="write the committed inventory JSON")
    p.add_argument("--check", action="store_true",
                   help="exit 1 when an inventoried test is gone (renames followed); runs before --write")
    p.set_defaults(func=_cmd_inventory)


def _unknown_suites(names: list[str]) -> list[str]:
    """Names not in tests/suites.toml; printed, so callers just return 2."""
    unknown = sorted(set(names) - set(suites.names()))
    if unknown:
        print(f"unknown suite(s): {', '.join(unknown)}; known: {', '.join(suites.names())}")
    return unknown


def _cmd_collect(args: argparse.Namespace) -> int:
    names = suites.names() if args.all else args.suites
    if not names:
        print("collect: name one or more suites, or pass --all")
        return 2
    if _unknown_suites(names):
        return 2
    print(f"versions: {collect.write_versions()}")
    failed = 0
    for name in names:
        r = collect.collect_suite(name, force=args.force)
        print(f"{name}: rc={r.rc} passed={r.passed} skipped={r.skipped} failed={r.failed} {r.seconds}s")
        failed += r.rc != 0
    return 1 if failed else 0


def _add_collect(sub) -> None:
    p = sub.add_parser("collect", help="per-test coverage of one or more suites (checkpointed)")
    p.add_argument("suites", nargs="*", help="suite names from tests/suites.toml")
    p.add_argument("--all", action="store_true", help="every suite, in manifest order")
    p.add_argument("--force", action="store_true", help="re-run a suite that has a .done.json")
    p.set_defaults(func=_cmd_collect)


def _cmd_skips(args: argparse.Namespace) -> int:
    if _unknown_suites(args.suites):
        return 2
    for name in args.suites:
        counts = collect.record_skips(name)
        print(f"{name}: skipped local={counts['local']} ci={counts['ci']}")
    return 0


def _add_skips(sub) -> None:
    p = sub.add_parser("skips", help="skipped counts locally and in the CI-equivalent env")
    p.add_argument("suites", nargs="+", help="suite names from tests/suites.toml")
    p.set_defaults(func=_cmd_skips)


def _cmd_analyse(args: argparse.Namespace) -> int:
    names = args.suites or suites.names()
    if _unknown_suites(names):
        return 2
    for name, removable in report.suite_order(report.analyse(names)):
        print(f"{name}: {removable} removable")
    print(f"wrote {collect.AUDIT_DIR / 'analysis.json'}")
    return 0


def _add_analyse(sub) -> None:
    p = sub.add_parser("analyse", help="bucket candidates per suite into .test-audit/analysis.json")
    p.add_argument("suites", nargs="*", help="suite names (default: every suite)")
    p.set_defaults(func=_cmd_analyse)


def _cmd_report(args: argparse.Namespace) -> int:
    try:
        analysis = report.load_analysis()
    except FileNotFoundError:
        print("no .test-audit/analysis.json; run `analyse` first")
        return 1
    print(f"wrote {report.write_report(analysis)}")
    for i, (name, removable) in enumerate(report.suite_order(analysis)[:args.top], 1):
        print(f"{i}. {name}: {removable} removable")
    return 0


def _add_report(sub) -> None:
    p = sub.add_parser("report", help="write the ranked .test-audit/report.md from analysis.json")
    p.add_argument("--top", type=int, default=10, help="suites to print (default 10)")
    p.set_defaults(func=_cmd_report)


def _cmd_gate(args: argparse.Namespace) -> int:
    if _unknown_suites([args.suite]):
        return 2
    if not args.before.is_file():
        print(f"no such coverage file: {args.before}")
        return 2
    if args.exempt is not None and not args.exempt.is_file():
        print(f"no such exempt file: {args.exempt}")
        return 2
    result = gate_run.run_gate(args.suite, args.before, exempt=gate_run.read_exempt(args.exempt),
                               promote=args.promote)
    for line in result.messages:
        print(line)
    print("GATE PASS" if result.ok else "GATE FAIL")
    return 0 if result.ok else 1


def _add_gate(sub) -> None:
    p = sub.add_parser("gate", help="safety gate for one batch: lost lines/arcs and skip counts")
    p.add_argument("suite", help="suite name from tests/suites.toml")
    p.add_argument("--before", type=Path, required=True, help="pre-batch .test-audit/<suite>.coverage")
    p.add_argument("--exempt", type=Path, help="dead-code lines (path or path:line per line); witness batches")
    p.add_argument("--promote", action="store_true", help="on a pass, make the after-run the working state")
    p.set_defaults(func=_cmd_gate)


def _cmd_coverage_diff(args: argparse.Namespace) -> int:
    try:
        drops = gate_run.coverage_diff(args.before_dir, args.after_dir)
    except FileNotFoundError as exc:
        print(exc)
        return 2
    for path, (n_lines, n_arcs) in drops.items():
        print(f"DROP {path}: {n_lines} line(s), {n_arcs} arc(s)")
    print(f"modules with a drop: {len(drops)}")
    return 1 if drops else 0


def _add_coverage_diff(sub) -> None:
    p = sub.add_parser("coverage-diff", help="per-module line+branch drop between two collections")
    p.add_argument("--before-dir", type=Path, required=True, help="e.g. .test-audit/baseline")
    p.add_argument("--after-dir", type=Path, required=True, help="e.g. .test-audit")
    p.set_defaults(func=_cmd_coverage_diff)


_MUTATE_EXIT = {"pass": 0, "fail": 1}


def _cmd_mutate(args: argparse.Namespace) -> int:
    if _unknown_suites([args.suite]):
        return 2
    cov = collect.suite_file(args.suite, ".coverage")
    if not cov.is_file():
        print(f"no {cov}: run `python scripts/dev/test_audit.py collect {args.suite}` first")
        return 2
    deleted = footprint.context_nodeid(args.deleted) or args.deleted
    fp = footprint.load_footprints(cov).get(deleted, footprint.EMPTY)
    result = mutate.mutate_pair(deleted, args.survivor, fp)
    for m in result.mutants:
        print(f"mutant {m.path}:{m.line} {m.operator}")
    print(f"{result.verdict.upper()}: counting={result.counting} killed={result.killed}")
    return _MUTATE_EXIT.get(result.verdict, 2)


def _add_mutate(sub) -> None:
    p = sub.add_parser("mutate", help="mutation spot-check of a DUP/SUBSUMED deletion against its survivor")
    p.add_argument("deleted", help="node id of the test to delete")
    p.add_argument("survivor", help="node id of the test that stays")
    p.add_argument("--suite", required=True, help="suite whose .test-audit/<suite>.coverage holds the footprint")
    p.set_defaults(func=_cmd_mutate)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="test_audit.py", description="v268 test audit (read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_inventory(sub)
    _add_collect(sub)
    _add_skips(sub)
    _add_analyse(sub)
    _add_report(sub)
    _add_gate(sub)
    _add_coverage_diff(sub)
    _add_mutate(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
