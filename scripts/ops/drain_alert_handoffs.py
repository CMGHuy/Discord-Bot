"""Wait until no undelivered notify_queue row is handed off to the alert dispatcher (v276).

Runs INSIDE the bot container, piped on stdin, so it works whatever image is running:

    docker compose exec -T bot python - --timeout 60 < scripts/ops/drain_alert_handoffs.py

Exit 0: drained, or the image predates v276 (no handoff_status: nothing can be handed off).
Exit 3: rows still handed off at the bound; they are printed and the caller stops for the
partner. Called by scripts/ops/lib_dispatcher.sh (rollback_to.sh, rollback_code.sh).
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

DRAINED = 0
TIMED_OUT = 3


def _repo():
    """The queue repository, or None on an image without the v276 hand-off keys."""
    try:
        from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
    except ImportError:
        return None
    repo = NotifyQueueRepository()
    return repo if hasattr(repo, "handoff_status") else None


def still_handed_off(repo) -> list[dict]:
    """Undelivered rows that were handed off (delivered rows keep the key; they never count)."""
    from swingbot.core.db.schema import manual_close_notify as queue
    rows = repo.list_all(where=queue.c.delivered_at.is_(None))
    return [row for row in rows if (row.get("payload") or {}).get("handed_off_at")]


def _report(repo, status: dict, out) -> None:
    print(f"drain: TIMED OUT with {status['handed_off']} row(s) still handed off "
          f"(in_flight={status['in_flight']} held={status['held']} "
          f"oldest_due_s={status['oldest_due_s']})", file=out)
    for row in still_handed_off(repo):
        payload = row.get("payload") or {}
        print(f"  {row.get('event_id')} kind={row.get('kind')} "
              f"handed_off_at={payload.get('handed_off_at')} "
              f"held_until={payload.get('held_until')} "
              f"lease_until={row.get('lease_until')}", file=out)


def drain(repo, *, timeout_s: float, interval_s: float, clock=time.monotonic,
          sleep=time.sleep, out=sys.stdout) -> int:
    """Poll until no undelivered row is handed off, or the bound passes."""
    deadline = clock() + timeout_s
    while True:
        status = repo.handoff_status(now=datetime.now(timezone.utc))
        if status["handed_off"] == 0:
            print("drain: no undelivered row is handed off", file=out)
            return DRAINED
        if clock() >= deadline:
            _report(repo, status, out)
            return TIMED_OUT
        print(f"drain: waiting on {status['handed_off']} handed-off row(s)", file=out, flush=True)
        sleep(interval_s)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args(argv)
    repo = _repo()
    if repo is None:
        print("drain: this image has no v276 hand-off keys; nothing to drain")
        return DRAINED
    return drain(repo, timeout_s=args.timeout, interval_s=args.interval)


if __name__ == "__main__":
    sys.exit(main())
