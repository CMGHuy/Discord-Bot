"""Pure checks for the monthly PITR drill (v265, scripts/ops/pitr_drill.sh).

Pinned row counts: production's and the restore's counts of trades, plans
and signal_state up to the target second must agree. Restic spot check: pick
a live market_data file that predates the latest snapshot, or else find a
file the snapshot holds as one blob (restic chunks are at least 512 KiB, and
a blob id is the sha256 of its plaintext), so the restored bytes can be
compared with a hash the drill trusts.

Runs under the VM host's python3: stdlib only, Python 3.8-compatible.
CLI (stdout lines end in LF on every platform; the shell reads them):
  counts --prod S --restored S   OK / exit 0; mismatches / exit 1; unparsable / exit 2
  pick --snapshot-epoch E        stdin "<mtime_epoch> <path>" lines -> path, exit 1 when none
  blob --name N                  stdin restic tree JSON -> the file's single blob id
  subtree --name N               stdin restic tree JSON -> the directory's subtree id
  snapshot                       stdin `restic snapshots --json` -> "<id> <tree> <epoch>"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime

COUNT_TABLES = ("trades", "plans", "signal_state")
_FRACTION = re.compile(r"\.(\d+)")

def parse_counts(text: str) -> dict[str, int]:
    """'trades=3 plans=5 signal_state=7' -> {'trades': 3, ...}; ValueError otherwise."""
    counts: dict[str, int] = {}
    for token in text.split():
        name, sep, value = token.partition("=")
        if not sep or name not in COUNT_TABLES or not value.isdigit() or name in counts:
            raise ValueError(f"bad count token {token!r}")
        counts[name] = int(value)
    if len(counts) != len(COUNT_TABLES):
        raise ValueError(f"expected {' '.join(COUNT_TABLES)}, got {text.strip()!r}")
    return counts

def count_mismatches(prod: dict[str, int], restored: dict[str, int]) -> list[str]:
    """One '<table> prod=<n> restored=<n>' per table whose counts differ."""
    return [f"{t} prod={prod.get(t)} restored={restored.get(t)}"
            for t in COUNT_TABLES if prod.get(t) != restored.get(t)]

def _mtime_and_path(line: str) -> tuple[float, str] | None:
    stamp, sep, path = line.rstrip("\r\n").partition(" ")
    if not sep or not path:
        return None
    try:
        return float(stamp), path
    except ValueError:
        return None

def pick_spot_file(lines: list[str], snapshot_epoch: float, margin_s: int = 60) -> str | None:
    """The most recently modified file whose mtime is at least margin_s before
    the snapshot (ties: the larger path), or None when every file changed since."""
    cutoff = snapshot_epoch - margin_s
    best = None
    for line in lines:
        item = _mtime_and_path(line)
        if item is not None and item[0] <= cutoff and (best is None or item > best):
            best = item
    return best[1] if best else None

def _node(tree: dict, name: str, kind: str) -> dict | None:
    nodes = tree.get("nodes") if isinstance(tree, dict) else None
    for node in nodes or []:
        if isinstance(node, dict) and node.get("name") == name and node.get("type") == kind:
            return node
    return None

def single_blob_id(tree: dict, name: str) -> str | None:
    """The content blob id of file `name` when restic stored it as exactly one blob."""
    node = _node(tree, name, "file")
    content = node.get("content") if node else None
    if isinstance(content, list) and len(content) == 1 and isinstance(content[0], str):
        return content[0]
    return None

def subtree_id(tree: dict, name: str) -> str | None:
    """The tree id of directory `name`, for walking a snapshot one level at a time."""
    node = _node(tree, name, "dir")
    sub = node.get("subtree") if node else None
    return sub if isinstance(sub, str) and sub else None

def snapshot_epoch(stamp: str) -> float:
    """restic's RFC 3339 time (up to nine fraction digits, Z or offset) -> epoch seconds."""
    text = stamp.strip().replace("Z", "+00:00")
    text = _FRACTION.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), text, count=1)
    return datetime.fromisoformat(text).timestamp()

def latest_snapshot(snapshots: list) -> tuple[str, str, float] | None:
    """(id, tree, epoch) of the newest well-formed snapshot entry, or None."""
    best = None
    for snap in snapshots if isinstance(snapshots, list) else []:
        try:
            item = (snapshot_epoch(snap["time"]), str(snap["id"]), str(snap["tree"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if best is None or item[0] > best[0]:
            best = item
    return (best[1], best[2], best[0]) if best else None

def _emit(value: str | None) -> int:
    if value is None:
        return 1
    print(value)
    return 0

def _stdin_json():
    try:
        return json.loads(sys.stdin.read())
    except ValueError:
        return None

def _cmd_counts(args) -> int:
    try:
        prod, restored = parse_counts(args.prod), parse_counts(args.restored)
    except ValueError as exc:
        print(f"unparsable counts: {exc}")
        return 2
    bad = count_mismatches(prod, restored)
    print("; ".join(bad) if bad else "OK")
    return 1 if bad else 0

def _cmd_pick(args) -> int:
    return _emit(pick_spot_file(sys.stdin.read().splitlines(), args.snapshot_epoch))

def _cmd_blob(args) -> int:
    return _emit(single_blob_id(_stdin_json() or {}, args.name))

def _cmd_subtree(args) -> int:
    return _emit(subtree_id(_stdin_json() or {}, args.name))

def _cmd_snapshot(args) -> int:
    found = latest_snapshot(_stdin_json())
    return _emit(None if found is None else f"{found[0]} {found[1]} {found[2]:.3f}")

def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="pure checks for pitr_drill.sh")
    sub = parser.add_subparsers(dest="cmd", required=True)
    counts = sub.add_parser("counts")
    counts.add_argument("--prod", required=True)
    counts.add_argument("--restored", required=True)
    sub.add_parser("pick").add_argument("--snapshot-epoch", type=float, required=True)
    sub.add_parser("blob").add_argument("--name", required=True)
    sub.add_parser("subtree").add_argument("--name", required=True)
    sub.add_parser("snapshot")
    return parser

COMMANDS = {"counts": _cmd_counts, "pick": _cmd_pick, "blob": _cmd_blob,
            "subtree": _cmd_subtree, "snapshot": _cmd_snapshot}

def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(newline="\n")
    args = _parser().parse_args(argv)
    return COMMANDS[args.cmd](args)

if __name__ == "__main__":
    sys.exit(main())
