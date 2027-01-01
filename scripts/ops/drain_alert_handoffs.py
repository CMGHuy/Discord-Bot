"""Wait until no undelivered notify_queue row is handed off to the alert dispatcher (v276).

Runs INSIDE the bot container, piped on stdin, so it works whatever image is running:

    docker compose exec -T bot python - --timeout 60 < scripts/ops/drain_alert_handoffs.py

Drained means no undelivered row is handed off or marked direct_once, continuously for
SETTLE_S: a tick that read java mode before the SIGHUP can still publish for a while.
--timeout is how long rows may take to clear; the settle window comes on top of it.

Exit 0: drained, or the image predates v276 (no notify_queue module or no handoff_status).
Exit 3: not drained at the bound; the blocking rows are printed and the caller stops for the
partner. Any other non-zero: the check itself failed. Called by scripts/ops/lib_dispatcher.sh
(rollback_to.sh, rollback_code.sh).

Not seen here: a published row whose hand_off was refused as stale, or whose direct_once
mark also failed to write. It carries no trace, so an older image may post it a second time.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone

DRAINED = 0
TIMED_OUT = 3
SETTLE_S = 35.0   # longer than lifecycle_delivery's 30 s relay timeout
QUEUE_MODULE = "swingbot.core.db.repositories.notify_queue"


def _repo():
    """The queue repository, or None on an image without the v276 hand-off keys."""
    try:
        from swingbot.core.db.repositories.notify_queue import NotifyQueueRepository
    except ModuleNotFoundError as exc:
        if exc.name != QUEUE_MODULE:
            raise   # a broken import is not an old image
        return None
    repo = NotifyQueueRepository()
    return repo if hasattr(repo, "handoff_status") else None


def still_handed_off(repo) -> list[dict]:
    """Undelivered rows that were handed off (delivered rows keep the key; they never count),
    or marked direct_once: published, but the hand_off write failed."""
    from swingbot.core.db.schema import manual_close_notify as queue
    rows = repo.list_all(where=queue.c.delivered_at.is_(None))
    return [row for row in rows if _blocks(row.get("payload") or {})]


def _blocks(payload: dict) -> bool:
    return bool(payload.get("handed_off_at") or payload.get("direct_once"))


def _pending(repo) -> tuple[int, dict]:
    """(rows holding the drain, handoff_status)."""
    status = repo.handoff_status(now=datetime.now(timezone.utc))
    unrecorded = [row for row in still_handed_off(repo)
                  if not row["payload"].get("handed_off_at")]
    return status["handed_off"] + len(unrecorded), status


def _report(repo, pending: int, status: dict, out) -> None:
    print(f"drain: TIMED OUT with {pending} row(s) still handed off "
          f"(in_flight={status['in_flight']} held={status['held']} "
          f"oldest_due_s={status['oldest_due_s']})", file=out)
    for row in still_handed_off(repo):
        payload = row.get("payload") or {}
        print(f"  {row.get('event_id')} kind={row.get('kind')} "
              f"handed_off_at={payload.get('handed_off_at')} "
              f"held_until={payload.get('held_until')} "
              f"direct_once={payload.get('direct_once', False)} "
              f"lease_until={row.get('lease_until')}", file=out)


def drain(repo, *, timeout_s: float, interval_s: float, clock=time.monotonic,
          sleep=time.sleep, out=sys.stdout, settle_s: float = SETTLE_S) -> int:
    """Poll until nothing holds the drain for settle_s in a row, or the bound passes."""
    deadline = clock() + timeout_s + settle_s
    quiet_since = None
    while True:
        pending, status = _pending(repo)
        now = clock()
        quiet_since = None if pending else (now if quiet_since is None else quiet_since)
        if quiet_since is not None and now - quiet_since >= settle_s:
            print(f"drain: no undelivered row is handed off ({settle_s:g} s settled)", file=out)
            return DRAINED
        if now >= deadline:
            _report(repo, pending, status, out)
            return TIMED_OUT
        print(f"drain: waiting on {pending} handed-off row(s)", file=out, flush=True)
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
