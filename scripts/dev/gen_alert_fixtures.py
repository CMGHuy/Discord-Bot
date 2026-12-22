"""v276 V276-21: write the cross-language fixtures under contracts/fixtures/.

    python scripts/dev/gen_alert_fixtures.py
    python scripts/dev/gen_alert_fixtures.py --check

Rendered from the real renderers (prepare_event over the characterisation rows of
tests/commands/delivery_capture.py) under a frozen clock with a fixed 1x1 PNG;
validated against contracts/*.schema.json before writing. Regenerate only when a
renderer, the envelope builder or a schema changes, and commit the result: pytest
(tests/scripts/test_gen_alert_fixtures.py) and JUnit both read these bytes.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import discord
import pytest

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "contracts" / "fixtures"

FROZEN = datetime(2026, 12, 16, 15, 0, tzinfo=timezone.utc)
HANDED_OFF = FROZEN + timedelta(seconds=5)
DEADLINE = HANDED_OFF + timedelta(seconds=20)          # ALERT_HANDOFF_DEADLINE_S default
ANALYSED_AT = (FROZEN - timedelta(seconds=30)).timestamp()
LEASE_TOKEN = "fixture-lease-token"
SIGNING_SECRET = "fixture-secret"
PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")

ENVELOPE_CASES = ("trade_closed", "plan_transition", "market_shock", "bear_regime",
                  "intraday_trend", "two_phase", "simple", "full_after_simple")
ENVELOPE_NAMES = ("alert-full", "alert-simple", "alert-single", "bear_regime-single",
                  "intraday_trend-single", "market_shock-single", "plan_transition-single",
                  "trade_closed-single")
# kind -> (landed posts, fields that differ from the base result)
RESULT_KINDS = {
    "delivered": (2, {}),
    "partial": (1, {"error": "discord_503"}),
    "retryable": (0, {"error": "discord_429", "retry_after_s": 2.5}),
    "expired": (0, {"reason": "deadline_passed"}),
    "rejected": (0, {"error": "discord_400", "reason": "discord_4xx"}),
}
FIXTURE_PLAN = SimpleNamespace(
    plan_id="p-AAPL", ticker="AAPL", direction="bullish", strategy="RSI", horizon_key="2w",
    entry_price=187.5, trigger_price=187.2, stop_loss=182.0, tp1=196.0, tp2=204.0)


def dump(doc) -> bytes:
    """One fixture file's bytes: sorted, indented, LF on every host."""
    return (json.dumps(doc, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _on_path() -> None:
    """`swingbot` and `tests` are imported only after this."""
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))


@contextmanager
def _frozen_clock():
    """A MonkeyPatch with discord's clock pinned; every patch is undone on exit."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(discord.utils, "utcnow", lambda: FROZEN)
        yield mp


def _bot(cap, case: str):
    """(trace, bot, simple), built as `delivery_capture.run_case` builds them."""
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    main_channel = cap.CaptureChannel("main", cap.MAIN_ID, trace, ids)
    simple = cap.CaptureChannel("simple", 9, trace, ids)
    notices = {cid: cap.CaptureChannel("lifecycle", cid, trace, ids)
               for cid in (cap.NOTICE_ID, cap.STATUS_ID)}
    return trace, cap.CaptureBot({cap.MAIN_ID: main_channel, **notices}, trace), simple


def _fixture_row(cap, case: str, png_path: str | None = None) -> dict:
    """The golden's row; an alert gets a frozen `analysed_at` and the fixed chart."""
    row = cap._row(case)
    if row["kind"] == "alert":
        row["payload"]["analysed_at"] = ANALYSED_AT
        if png_path and row["payload"].get("chart_path"):
            row["payload"]["chart_path"] = png_path
    return row


def _envelope(cap, mp, case: str, png_path: str) -> tuple[str, dict]:
    from swingbot.commands.scanning import kafka_envelope, lifecycle_delivery

    trace, bot, simple = _bot(cap, case)
    cap._patch(mp, case, trace, bot, simple)
    row = _fixture_row(cap, case, png_path)
    prepared = asyncio.run(lifecycle_delivery.prepare_event(bot, row, gates=False))
    if isinstance(prepared, str):
        raise RuntimeError(f"not_prepared:{case}:{prepared}")
    envelope = kafka_envelope.build_envelope(
        row, prepared.phase, prepared.posts, lease_token=LEASE_TOKEN,
        deadline=DEADLINE, handed_off_at=HANDED_OFF)
    return f"{row['kind']}-{prepared.phase}", envelope


def alert_events() -> dict[str, dict]:
    """One envelope per case, keyed `<kind>-<phase>`."""
    _on_path()
    from tests.commands import delivery_capture as cap

    with _frozen_clock() as mp, tempfile.TemporaryDirectory() as folder:
        png = Path(folder) / "AAPL_2w.png"
        png.write_bytes(PNG_1X1)
        envelopes = dict(_envelope(cap, mp, case, str(png)) for case in ENVELOPE_CASES)
    if sorted(envelopes) != list(ENVELOPE_NAMES):
        raise RuntimeError(f"fixture_set_changed:{','.join(sorted(envelopes))}")
    return envelopes


def plan_event_docs() -> dict[str, dict]:
    """One plan-event.v1 document per event type, keyed by type."""
    _on_path()
    from swingbot.core.infra import plan_events
    from tests.commands import delivery_capture as cap
    from tests.scanning.test_lifecycle_notifications import event as notice_event

    with _frozen_clock():
        ended = notice_event("plan_transition", "CLOSED")
        rows = [_fixture_row(cap, "two_phase"), ended]
        rows += [_fixture_row(cap, case)
                 for case in ("plan_transition", "trade_closed", "market_shock")]
        docs = [plan_events.to_plan_event(row, FIXTURE_PLAN) for row in rows]
    keyed = {doc["type"]: doc for doc in docs}
    if set(keyed) != set(plan_events.EVENT_TYPES):
        raise RuntimeError(f"fixture_set_changed:{','.join(sorted(keyed))}")
    return keyed


def _landed(post: dict, index: int) -> dict:
    from swingbot.commands.scanning import kafka_envelope

    return {"role": post["role"], "channel_id": post["channel_id"],
            "message_id": str(1300000000000000001 + index),
            "acked_at": (HANDED_OFF + timedelta(seconds=index + 1)).isoformat(),
            "digest": kafka_envelope.post_digest(post)}


def delivery_results(envelope: dict) -> dict[str, dict]:
    """The five outcomes of one envelope."""
    from swingbot.core.infra import alert_contracts

    base = {key: envelope[key] for key in ("event_id", "plan_id", "lease_token", "phase")}
    base.update(schema_version=1, shadow=False, handed_off_at=HANDED_OFF.isoformat(),
                completed_at=(HANDED_OFF + timedelta(seconds=3)).isoformat(),
                error=None, retry_after_s=None, reason=None)
    results = {}
    for kind, (landed, extra) in RESULT_KINDS.items():
        posts = [_landed(post, i) for i, post in enumerate(envelope["posts"][:landed])]
        results[kind] = {**base, **extra, "kind": kind, "posts": posts}
        alert_contracts.validate("delivery-result.v1", results[kind])
    return results


def signed(envelope: dict) -> dict:
    """The wire bytes of one envelope with the signature the consumer must accept."""
    from swingbot.commands.scanning import kafka_envelope
    from swingbot.core.infra import envelope_signing

    value = kafka_envelope.encode(envelope)
    return {"secret": SIGNING_SECRET,
            "value_b64": base64.b64encode(value).decode("ascii"),
            "x-sig": envelope_signing.sign(value, SIGNING_SECRET),
            "key_hex": envelope_signing.topic_key(SIGNING_SECRET).hex()}


def digests(envelopes: dict[str, dict]) -> list[dict]:
    """Every post of every envelope, in file-name order, with its parity digest."""
    from swingbot.commands.scanning import kafka_envelope

    return [{"post": post, "digest": kafka_envelope.post_digest(post)}
            for name in sorted(envelopes) for post in envelopes[name]["posts"]]


def render() -> dict[str, bytes]:
    """Every fixture: relative POSIX path -> file bytes."""
    envelopes = alert_events()
    single = envelopes["alert-single"]
    docs = {f"alert-event/{name}.json": doc for name, doc in envelopes.items()}
    docs.update({f"plan-event/{name}.json": doc for name, doc in plan_event_docs().items()})
    docs.update({f"delivery-result/{kind}.json": doc
                 for kind, doc in delivery_results(single).items()})
    docs["signed/alert-event.signed.json"] = signed(single)
    docs["digest/posts.json"] = digests(envelopes)
    return {path: dump(doc) for path, doc in docs.items()}


def _stale(files: dict[str, bytes], root: Path) -> list[str]:
    """`*.json` files under `root` that `render()` does not produce."""
    found = (path.relative_to(root).as_posix() for path in root.rglob("*.json"))
    return [path for path in found if path not in files]


def drift(files: dict[str, bytes], root: Path = FIXTURES) -> list[str]:
    changed = [path for path, data in files.items()
               if not (root / path).is_file() or (root / path).read_bytes() != data]
    return sorted(changed + _stale(files, root))


def write(files: dict[str, bytes], root: Path = FIXTURES) -> None:
    for path, data in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(data)
    for path in _stale(files, root):
        (root / path).unlink()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write or check contracts/fixtures/.")
    parser.add_argument("--check", action="store_true", help="exit 1 on drift, write nothing")
    parser.add_argument("--out", type=Path, default=FIXTURES)
    args = parser.parse_args(argv)
    files = render()
    if not args.check:
        write(files, root=args.out)
        print(f"wrote {len(files)} files to {args.out}")
        return 0
    stale = drift(files, root=args.out)
    for path in stale:
        print(f"drift: {path}")
    if not stale:
        print(f"fixtures up to date ({len(files)} files)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
