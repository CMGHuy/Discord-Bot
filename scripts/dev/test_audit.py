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

from testaudit import collect, inventory, protect, report  # noqa: E402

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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="test_audit.py", description="v268 test audit (read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_inventory(sub)
    _add_collect(sub)
    _add_skips(sub)
    _add_analyse(sub)
    _add_report(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
