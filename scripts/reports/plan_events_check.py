"""v276: the step-1 event-stream check of the alert dispatcher (spec § Rollout 1).

    python scripts/reports/plan_events_check.py

The judgement only: every `notify_queue` row of a session has one distinct
`event_id` in `plan-events.v1` (or a named reason not to), and the state
endpoint agrees with Postgres for every plan that changed. Pure and read-only;
the Kafka read, the row query, the HTTP fetch and `main` come with V276-45b.

A record is {"event_id": header or None, "key": str, "doc": dict or None}; a row
is a `notify_queue` doc.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from swingbot.core.infra import plan_events  # noqa: E402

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
