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

from testaudit import inventory, protect  # noqa: E402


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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="test_audit.py", description="v268 test audit (read-only)")
    sub = parser.add_subparsers(dest="command", required=True)
    _add_inventory(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
