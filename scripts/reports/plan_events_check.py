"""v276: the step-1 event-stream check of the alert dispatcher (spec § Rollout 1).

    python scripts/reports/plan_events_check.py [--since ISO] [--until ISO] [--json PATH]

Every `notify_queue` row of a session has one distinct
`event_id` in `plan-events.v1` (or a named reason not to), and the state
endpoint agrees with Postgres for every plan that changed. Read-only: the Kafka
read assigns partitions under a throwaway group and commits nothing. Run it in
the bot container after the session. Exit 0 = pass, 1 = fail, 2 = usage.

A record is {"event_id": header or None, "key": str, "doc": dict or None}; a row
is a `notify_queue` doc.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import sqlalchemy as sa

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot import config  # noqa: E402
from swingbot.core.db.codec import normalise  # noqa: E402
from swingbot.core.db.engine import get_engine  # noqa: E402
from swingbot.core.db.schema import manual_close_notify  # noqa: E402
from swingbot.core.infra import plan_events  # noqa: E402

TOPIC = "plan-events.v1"
DISPATCHER_URL = "http://alert-dispatcher:8080"
UNTIL_LAG_S = 120  # rows the 5 s publisher may not have reached yet

OPEN_STATUSES = frozenset({"PENDING", "ACTIVE", "PARTIAL"})
TERMINAL = frozenset({"CLOSED", "CANCELLED"})
PRICE_TOL = 1e-6

_ROW_CLASSES = ("covered", "skipped", "waiting_fill", "unpublished", "missing")
_FAILING = ("unpublished", "missing", "unexpected", "header_mismatch", "bad_type")


def _record_id(record: dict) -> str | None:
    return record.get("event_id") or (record.get("doc") or {}).get("event_id")


def _label(record: dict) -> str:
    """The record's id, or its key when it carries none, so faults always sort."""
    return _record_id(record) or f"key:{record.get('key')}"


def _classify(row: dict, ids, skipped: dict) -> str:
    if row["event_id"] in ids:
        return "covered"
    if row["event_id"] in skipped:
        return "skipped"
    if not plan_events.is_complete(row):
        return "waiting_fill"
    if not row.get("event_published_at"):
        return "unpublished"
    return "missing"


def _record_faults(records: list) -> tuple[list, list]:
    header_mismatch, bad_type = set(), set()
    for record in records:
        doc = record.get("doc")
        if isinstance(doc, dict):
            header = record.get("event_id")
            if not header or header != doc.get("event_id"):
                header_mismatch.add(_label(record))
        if doc is None or doc.get("type") not in plan_events.EVENT_TYPES:
            bad_type.add(_label(record))
    return sorted(header_mismatch), sorted(bad_type)


def _rows_by_class(rows: list, ids, skipped: dict) -> dict:
    classes = {name: [] for name in _ROW_CLASSES}
    for row in rows:
        classes[_classify(row, ids, skipped)].append(row["event_id"])
    return {name: sorted(members) for name, members in classes.items()}


def distinct_coverage(rows, records, *, skipped=None) -> dict:
    """Put every row in one class and name the record-side faults."""
    skipped = skipped or {}
    ids = Counter(rid for rid in map(_record_id, records) if rid)
    classes = _rows_by_class(rows, ids, skipped)
    header_mismatch, bad_type = _record_faults(records)
    out = {"rows": len(rows), "covered": len(classes["covered"]),
           "duplicates": {rid: n for rid, n in sorted(ids.items()) if n > 1},
           "waiting_fill": classes["waiting_fill"],
           "unpublished": classes["unpublished"],
           "skipped": {eid: skipped[eid] for eid in classes["skipped"]},
           "missing": classes["missing"],
           "unexpected": sorted(set(ids) - {row["event_id"] for row in rows}),
           "header_mismatch": header_mismatch, "bad_type": bad_type}
    out["ok"] = not any(out[name] for name in _FAILING)
    return out


def _changed_plan_ids(rows: list) -> list:
    """Plan ids of the rows that move a plan, in first-seen queue order."""
    ids = (row["payload"].get("plan_id") for row in rows
           if row["kind"] not in plan_events.STATUS_KINDS)
    return list(dict.fromkeys(pid for pid in ids if pid))


def _plan_fact(pid: str, plan, last_event_id) -> dict:
    if plan is None:
        return {"plan_id": pid, "status": None}
    entry = plan.entry_price if plan.entry_price is not None else plan.trigger_price
    return {"plan_id": pid, "status": plan.status, "ticker": plan.ticker,
            "direction": plan.direction, "entry": float(entry), "stop": float(plan.stop_loss),
            "last_event_id": last_event_id}


def plan_facts(rows, record_ids, load_plan) -> list[dict]:
    """What Postgres says about each plan that changed, with the event it should be at."""
    last = {row["payload"].get("plan_id"): row["event_id"] for row in rows
            if row["event_id"] in record_ids
            and row["kind"] not in plan_events.STATUS_KINDS}
    return [_plan_fact(pid, load_plan(pid), last.get(pid)) for pid in _changed_plan_ids(rows)]


def _status_message(pid: str, plan: dict, state: dict) -> str | None:
    status = plan["status"]
    if status in OPEN_STATUSES:
        want = "OPEN"
    elif status in TERMINAL:
        want = status
    else:
        return f"{pid}: unknown postgres status {status}"
    got = state.get("status")
    return None if got == want else f"{pid}: status {got} != postgres {want}"


def _differs(got, want, numeric: bool) -> bool:
    if numeric and got is not None:
        return not abs(got - want) <= PRICE_TOL  # NaN never agrees
    return got != want


def _field_messages(pid: str, plan: dict, state: dict) -> list[str]:
    """Entry facts, only comparable once the state saw the PlanCreated."""
    if state.get("created_at") is None:
        return []
    fields = (("ticker", False), ("direction", False), ("entry", True), ("stop", True))
    return [f"{pid}: {name} {state.get(name)} != {plan[name]}" for name, numeric in fields
            if _differs(state.get(name), plan[name], numeric)]


def _plan_messages(plan: dict, fetch_state) -> list[str]:
    pid = plan["plan_id"]
    if plan["status"] is None:
        return [f"{pid}: not in postgres"]
    try:
        state = fetch_state(pid)
    except Exception as exc:  # any fetch failure is a finding of the report
        return [f"{pid}: state endpoint error {type(exc).__name__}"]
    if state is None:
        return [f"{pid}: no state"]
    status = _status_message(pid, plan, state)
    messages = [status] if status else []
    want, got = plan.get("last_event_id"), state.get("last_event_id")
    if want is not None and got != want:
        messages.append(f"{pid}: last_event_id {got} != {want}")
    return messages + _field_messages(pid, plan, state)


def state_mismatches(plans, fetch_state) -> list[str]:
    """One message per disagreement between Postgres and the state endpoint."""
    return [message for plan in plans for message in _plan_messages(plan, fetch_state)]


def _refusal(row: dict, load_plan) -> str | None:
    """Why the publisher would put no event on the topic for this row, if it would."""
    import jsonschema

    plan = load_plan(row["payload"].get("plan_id")) if row["kind"] == "alert" else None
    try:
        plan_events.to_plan_event(row, plan)
    except ValueError as exc:
        return str(exc)
    except jsonschema.ValidationError:
        return "schema"
    return None


def skip_reasons(rows, record_ids, load_plan) -> dict[str, str]:
    """The rows marked published without an event, by the mapping's own refusal."""
    out = {}
    for row in rows:
        if (row["event_id"] in record_ids or not row.get("event_published_at")
                or not plan_events.is_complete(row)):
            continue
        reason = _refusal(row, load_plan)
        if reason:
            out[row["event_id"]] = reason
    return out


def _default_consumer(conf: dict):
    from confluent_kafka import Consumer
    return Consumer(conf)


def _record(msg) -> dict:
    headers = {name: value.decode() for name, value in (msg.headers() or []) if value is not None}
    try:
        doc = json.loads(msg.value())
    except (ValueError, TypeError):  # bad JSON, or a tombstone
        doc = None
    return {"event_id": headers.get("event_id"), "key": (msg.key() or b"").decode(),
            "doc": doc if isinstance(doc, dict) else None}


def _raise_on_error(item) -> None:
    if item.error:
        raise RuntimeError(f"kafka error {item.error}")


def _seek(consumer, since: datetime, timeout_s: float) -> list:
    """Assign every partition of TOPIC that holds something at or after `since`."""
    from confluent_kafka import TopicPartition

    since_ms = int(since.timestamp() * 1000)
    topic = consumer.list_topics(TOPIC, timeout=timeout_s).topics[TOPIC]
    _raise_on_error(topic)
    if not topic.partitions:
        raise RuntimeError(f"topic {TOPIC} has no partitions")
    asked = [TopicPartition(TOPIC, number, since_ms) for number in sorted(topic.partitions)]
    answered = consumer.offsets_for_times(asked, timeout=timeout_s)
    for tp in answered:
        _raise_on_error(tp)  # an errored partition also answers offset < 0
    found = [tp for tp in answered if tp.offset >= 0]
    consumer.assign(found)
    return found


def _drain(consumer, ends: dict, deadline_s: float) -> list[dict]:
    """Read until each partition in `ends` {partition: (start, high)} reaches its high watermark."""
    pending = {number for number, (start, high) in ends.items() if start < high}
    deadline = time.monotonic() + deadline_s
    records = []
    while pending:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"plan-events read incomplete: partitions {sorted(pending)}")
        msg = consumer.poll(1.0)
        if msg is None:
            continue
        if msg.error():
            raise RuntimeError(f"kafka error {msg.error()}")
        high = ends[msg.partition()][1]
        if msg.offset() < high:
            records.append(_record(msg))
        if msg.offset() >= high - 1:
            pending.discard(msg.partition())
    return records


def read_records(bootstrap: str, since: datetime, *, factory=None,
                 timeout_s: float = 10.0, deadline_s: float = 60.0) -> list[dict]:
    """Every record of TOPIC from `since` up to the high watermarks, committing nothing."""
    consumer = (factory or _default_consumer)({
        "bootstrap.servers": bootstrap,
        "group.id": f"plan-events-check-{uuid4().hex[:12]}",
        "enable.auto.commit": False,
        "auto.offset.reset": "earliest"})
    try:
        ends = {tp.partition: (tp.offset, consumer.get_watermark_offsets(tp, timeout=timeout_s)[1])
                for tp in _seek(consumer, since, timeout_s)}
        return _drain(consumer, ends, deadline_s)
    finally:
        consumer.close()


def _rows_statement(since: datetime, until: datetime):
    table = manual_close_notify.c
    return (sa.select(table.doc)
            .where(table.queued_at >= since, table.queued_at < until)
            .order_by(table.queued_at, table.event_id))


def load_rows(since: datetime, until: datetime) -> list[dict]:
    with get_engine().connect() as conn:
        return [normalise(row.doc) for row in conn.execute(_rows_statement(since, until))]


def _load_plan(plan_id: str):
    from swingbot.commands.scanning import alert_delivery
    return alert_delivery._load_plan(plan_id)


def fetch_state(base_url: str, plan_id: str) -> dict | None:
    url = f"{base_url}/plans/{urllib.parse.quote(plan_id, safe='')}/state"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _in_window(record: dict, until: datetime) -> bool:
    """False only for a record dated at or after `until`; an undatable one stays."""
    try:
        return datetime.fromisoformat(record["doc"]["queued_at"]) < until
    except (KeyError, TypeError, ValueError):
        return True


def _aware(text: str) -> datetime:
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise argparse.ArgumentTypeError(f"timestamp has no timezone: {text}")
    return value


def _parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", type=_aware, help="default: PLAN_EVENTS_SINCE")
    parser.add_argument("--until", type=_aware, help=f"default: now - {UNTIL_LAG_S} s")
    parser.add_argument("--bootstrap", default=config.KAFKA_BOOTSTRAP)
    parser.add_argument("--dispatcher-url", default=DISPATCHER_URL)
    parser.add_argument("--json", help="also write the report to this file")
    args = parser.parse_args(argv)
    args.since = args.since or config.plan_events_since()
    if args.since is None:
        parser.error("PLAN_EVENTS_SINCE is unset; pass --since")
    args.until = args.until or datetime.now(timezone.utc) - timedelta(seconds=UNTIL_LAG_S)
    return args


def _check(args) -> dict:
    rows = load_rows(args.since, args.until)
    records = [r for r in read_records(args.bootstrap, args.since) if _in_window(r, args.until)]
    record_ids = {rid for rid in map(_record_id, records) if rid}
    skipped = skip_reasons(rows, record_ids, _load_plan)
    coverage = distinct_coverage(rows, records, skipped=skipped)
    mismatches = state_mismatches(plan_facts(rows, record_ids, _load_plan),
                                  lambda pid: fetch_state(args.dispatcher_url, pid))
    return {"window": {"since": args.since.isoformat(), "until": args.until.isoformat()},
            "coverage": coverage, "state_mismatches": mismatches,
            "verdict": "PASS" if coverage["ok"] and not mismatches else "FAIL"}


def _print_report(report: dict) -> None:
    coverage = report["coverage"]
    print(f"window: {report['window']['since']} .. {report['window']['until']}")
    print(f"rows: {coverage['rows']}, covered: {coverage['covered']}")
    for name, members in coverage.items():
        if name not in ("rows", "covered", "ok") and members:
            print(f"{name} ({len(members)}): {members}")
    for message in report["state_mismatches"]:
        print(message)
    print(f"verdict: {report['verdict']}")


def main(argv=None) -> int:
    args = _parse_args(argv)
    report = _check(args)
    _print_report(report)
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2), encoding="utf-8")
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
