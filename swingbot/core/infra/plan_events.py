"""v276: the domain fact one notify_queue row stands for, as a plan-event.v1
document (spec § Domain events). Facts only, never an order instruction: the
schema closes every data object. Pure: no database, no network; the publisher
(commands/scanning/plan_event_publisher.py) loads the plan and publishes."""
import json
import math
from datetime import date, datetime, timezone

from swingbot.core.infra import alert_contracts

EVENT_TYPES = ("PlanCreated", "PlanEnded", "PlanCancelled", "TradeClosed", "MarketStatusChanged")
STATUS_KINDS = ("market_shock", "bear_regime", "intraday_trend")
SCHEMA = "plan-event.v1"


def is_complete(row: dict) -> bool:
    """An alert row is complete once its first fill has landed or it is delivered
    (its facts come from the plan store, and a delivered stub is never filled);
    others at enqueue."""
    if row["kind"] != "alert" or row.get("delivered_at"):
        return True
    payload = row["payload"]
    return bool(payload.get("simple_embed") or payload.get("embed"))


def to_plan_event(row: dict, plan=None) -> dict | None:
    """A validated plan-event.v1 document, or None while the row is incomplete."""
    if not is_complete(row):
        return None
    builder = _BUILDERS.get(row["kind"])
    if builder is None:
        raise ValueError("unmapped_kind")
    type_, plan_id, data = builder(row, plan)
    doc = {"schema_version": 1, "event_id": row["event_id"], "type": type_,
           "plan_id": plan_id, "queued_at": _utc_iso(row["queued_at"]), "data": data}
    alert_contracts.validate(SCHEMA, doc)
    return doc


def _plan_created(row: dict, plan) -> tuple:
    if plan is None:
        raise ValueError("plan_missing")
    payload = row["payload"]
    entry = _price(plan.entry_price if plan.entry_price is not None else plan.trigger_price)
    stop = _price(plan.stop_loss)
    targets = [_price(value) for value in (plan.tp1, plan.tp2) if value is not None]
    data = {"ticker": plan.ticker, "direction": plan.direction, "strategy": plan.strategy,
            "entry": entry, "stop": stop, "targets": targets, "risk_r": abs(entry - stop),
            "horizon": plan.horizon_key or None,
            "analysed_at": _utc_iso(payload.get("analysed_at"))}
    return "PlanCreated", payload["plan_id"], data


def _plan_transition(row: dict, _plan) -> tuple:
    payload = row["payload"]
    status = payload["new_status"]
    type_ = "PlanEnded" if status == "CLOSED" else "PlanCancelled"
    return type_, payload["plan_id"], {"new_status": status,
                                       "reason": payload.get("reason") or None}


def _trade_closed(row: dict, _plan) -> tuple:
    # Lazy: the analytics package __init__ imports modules that import performance.
    from swingbot.core.tracking.performance import closed_r_multiple

    payload = row["payload"]
    if not payload.get("plan_id"):
        raise ValueError("trade_without_plan")
    trade = payload["trade"]
    exit_price = trade.get("exit_price")
    data = {"ticker": payload["ticker"], "direction": payload["direction"],
            "outcome": trade["status"], "entry": _price(trade["entry"]),
            "exit": None if exit_price is None else _price(exit_price),
            "realised_r": closed_r_multiple(trade)}
    return "TradeClosed", payload["plan_id"], data


def _status(row: dict, _plan) -> tuple:
    state = json.loads(json.dumps(row["payload"], default=_iso_default))
    return "MarketStatusChanged", None, {"status_kind": row["kind"], "state": state}


_BUILDERS = {"alert": _plan_created, "plan_transition": _plan_transition,
             "trade_closed": _trade_closed, **{kind: _status for kind in STATUS_KINDS}}


def _iso_default(value) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


def _price(value) -> float:
    price = float(value)
    if not math.isfinite(price):
        raise ValueError("non_finite_price")
    return price


def _utc_iso(value) -> str | None:
    """Aware datetime, offset ISO string or epoch seconds, as UTC ISO; None stays None."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("invalid_timestamp")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    moment = datetime.fromisoformat(value) if isinstance(value, str) else value
    if moment.utcoffset() is None:
        raise ValueError("naive_timestamp")
    return moment.astimezone(timezone.utc).isoformat()
