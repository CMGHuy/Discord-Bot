#!/usr/bin/env python3
"""Write one v261 event line from the host.

Usage: python3 scripts/ops/emit_event.py NAME --container C [--events-dir DIR]
       [--env-file FILE] key=value ...

Called by the backup cron scripts under the VM's host python3 (no repo venv):
stdlib only, and it imports nothing but swingbot.core.infra.events. Exits 0
whenever the arguments parse -- a weekend day, the EVENTS_ENABLED off switch
and a swallowed write failure included -- so an event can never fail a backup.
"""
import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from swingbot.core.infra import events  # noqa: E402

KEY_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_SWITCH_RE = re.compile(r"^\s*EVENTS_ENABLED\s*=\s*(.*?)\s*$")


def parse_value(text: str) -> object:
    """A JSON-parsable value keeps its type; anything else is the raw string."""
    try:
        return json.loads(text)
    except ValueError:
        return text


def parse_fields(pairs: list[str]) -> dict:
    fields: dict = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep or not KEY_RE.match(key):
            raise ValueError(f"expected key=value, got {pair!r}")
        fields[key] = parse_value(raw)
    return fields


def events_enabled(env_file: str) -> bool:
    """The last EVENTS_ENABLED line of the .env wins; missing file or key means on."""
    try:
        with open(env_file, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return True
    value = None
    for line in lines:
        match = _SWITCH_RE.match(line)
        if match:
            value = match.group(1)
    if value is None:
        return True
    return value.strip("'\"").lower() == "true"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write one event line to the events log.")
    parser.add_argument("name")
    parser.add_argument("--container", required=True,
                        help="bot, admin, refresher, or host for cron scripts on the VM")
    parser.add_argument("--events-dir", default=str(REPO / "logs" / "events"))
    parser.add_argument("--env-file", default=str(REPO / ".env"))
    parser.add_argument("fields", nargs="*", metavar="key=value")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_intermixed_args(argv)
    try:
        fields = parse_fields(args.fields)
    except ValueError as exc:
        parser.error(str(exc))
    if not events_enabled(args.env_file):
        return 0
    events.record(args.name, fields, container=args.container, events_dir=args.events_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
