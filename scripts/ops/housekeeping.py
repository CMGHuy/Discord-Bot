#!/usr/bin/env python3
"""v264: print what tonight's housekeeping would delete, deleting nothing.

    docker compose exec -T refresher python scripts/ops/housekeeping.py --dry-run

Dry run only. The deletes run inside the refresher at 21:30 UTC under its
single-instance lock (swingbot/refresher/loop.py); an apply from here would
bypass that lock, so there is no --apply. Exit 0 when every rule planned,
1 when a rule failed to plan (printed as ERROR), 2 on bad arguments.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: Piped through stdin there is no __file__; the container's working directory is the repo root.
ROOT = Path(__file__).resolve().parents[2] if "__file__" in globals() else Path.cwd()
sys.path.insert(0, str(ROOT))

from swingbot.refresher import housekeeping  # noqa: E402


def _rule_lines(name: str, actions: list) -> list[str]:
    total = sum(action.bytes for action in actions)
    lines = [f"{name}: {len(actions)} action(s), {total} bytes"]
    for action in actions:
        lines.append(f"  {action.target}" + (f"  ({action.detail})" if action.detail else ""))
    return lines


def format_plan(result: dict) -> list[str]:
    lines: list[str] = []
    for name, actions in result["plan"].items():
        lines += _rule_lines(name, actions)
    lines += [f"{name}: ERROR {error}" for name, error in result.get("errors", {}).items()]
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Print the housekeeping plan; deletes nothing.")
    parser.add_argument("--dry-run", action="store_true", required=True,
                        help="required: list what the nightly run would remove")
    parser.parse_args(argv)
    result = housekeeping.run_housekeeping(dry_run=True)
    print("\n".join(format_plan(result)))
    return 1 if result.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
