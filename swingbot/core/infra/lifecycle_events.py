"""Immutable lifecycle rendering snapshots; no database or network access."""
import math
from copy import deepcopy
from datetime import date, datetime
from uuid import NAMESPACE_URL, uuid5

from swingbot.core.market.shock import LABELS, SHOCK

#: v210/v239/v259/v263: the v197 queue's event kinds; market_shock, bear_regime and
#: intraday_trend are status notices, not lifecycle events, and alert is the
#: durable alert outbox with its own payload shape.
KINDS = ("trade_closed", "plan_transition", "market_shock", "bear_regime", "intraday_trend",
         "alert")
REGIME_NOTICE_KINDS = ("transition", "pullback")
#: Restated from core/market/intraday_trend (confirmed states only) and
#: core/scanning/intraday_gate so this module imports neither.
INTRADAY_STATES = ("UP", "DOWN", "NEUTRAL")
INTRADAY_MODES = ("shadow", "on")


def _identity(transition_id, kind):
    return str(uuid5(NAMESPACE_URL, f"swingbot:lifecycle:{transition_id}:{kind}"))


def _aware(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("invalid_transition_time") from None
    if parsed.tzinfo is None:
        raise ValueError("invalid_transition_time")


def _validate_trade(payload):
    trade = payload.get("trade")
    if not isinstance(trade, dict):
        raise ValueError("missing_trade_snapshot")
    pairs = (("id", "trade_id"), ("ticker", "ticker"), ("direction", "direction"),
             ("status", "new_status"))
    if any(not trade.get(a) or trade[a] != payload.get(b) for a, b in pairs):
        raise ValueError("inconsistent_trade_snapshot")
    if trade["status"] not in ("win", "loss", "closed") or "entry" not in trade:
        raise ValueError("invalid_trade_snapshot")


def _validate_payload(kind, payload):
    if not isinstance(payload, dict):
        raise ValueError("invalid_payload")
    validator = _STATUS_VALIDATORS.get(kind)
    if validator is not None:
        validator(payload)
        return
    required = ("ticker", "direction", "prior_status", "new_status", "reason", "occurred_at")
    if any(not isinstance(payload.get(key), str) or not payload[key] for key in required):
        raise ValueError("incomplete_payload")
    if payload["direction"] not in ("bullish", "bearish"):
        raise ValueError("invalid_direction")
    _aware(payload["occurred_at"])
    if kind == "trade_closed":
        _validate_trade(payload)
        return
    _validate_plan_transition(payload)


def _validate_plan_transition(payload):
    if not payload.get("plan_id") or payload["new_status"] not in ("CLOSED", "CANCELLED"):
        raise ValueError("invalid_plan_transition")
    if payload["new_status"] == "CANCELLED" and "trade" in payload:
        raise ValueError("cancelled_plan_has_fill")


def _validate_shock_payload(payload):
    """v210: a market-state transition notice (shock_notices.notice_payload)."""
    label, prior = payload.get("label"), payload.get("prior_label")
    if label not in LABELS or prior not in LABELS:
        raise ValueError("invalid_shock_label")
    if label == prior:
        raise ValueError("shock_notice_without_transition")
    _aware(payload.get("occurred_at"))
    if not isinstance(payload.get("reading"), dict):
        raise ValueError("invalid_shock_reading")
    unavailable = payload.get("open_longs_unavailable", False)
    if not isinstance(payload.get("open_longs"), list) or not isinstance(unavailable, bool):
        raise ValueError("invalid_open_longs")
    entry = payload.get("entry_into_shock")
    if not isinstance(entry, bool) or entry != (label == SHOCK):
        raise ValueError("invalid_entry_flag")


def _count_or_none(value) -> bool:
    return value is None or (isinstance(value, int) and not isinstance(value, bool)
                             and value >= 0)


def _iso_day(value) -> None:
    try:
        date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("invalid_session_date") from None


def _validate_regime_lists(payload):
    if not (_count_or_none(payload.get("open_longs"))
            and _count_or_none(payload.get("gap_sessions"))):
        raise ValueError("invalid_regime_counts")
    unfilled = payload.get("unfilled")
    if unfilled is not None and not (isinstance(unfilled, list)
                                     and all(isinstance(row, dict) for row in unfilled)):
        raise ValueError("invalid_unfilled")
    if not isinstance(payload.get("pullback", False), bool):
        raise ValueError("invalid_pullback_flag")


def _validate_regime_payload(payload):
    """v239: a bear-regime notice (regime_notices.notice_payload)."""
    kind, new, old = payload.get("kind"), payload.get("new_label"), payload.get("old_label")
    if kind not in REGIME_NOTICE_KINDS:
        raise ValueError("invalid_regime_notice_kind")
    if not (isinstance(new, str) and new) or not (old is None or isinstance(old, str)):
        raise ValueError("invalid_regime_label")
    if kind == "transition" and old == new:
        raise ValueError("regime_notice_without_transition")
    _aware(payload.get("occurred_at"))
    _iso_day(payload.get("session_date"))
    _validate_regime_lists(payload)


def _validate_intraday_flip(payload):
    states = (payload.get("from_state"), payload.get("to_state"))
    if any(state not in INTRADAY_STATES for state in states):
        raise ValueError("invalid_intraday_state")
    if states[0] == states[1]:
        raise ValueError("intraday_notice_without_flip")
    if payload.get("mode") not in INTRADAY_MODES:
        raise ValueError("invalid_intraday_mode")


def _validate_intraday_payload(payload):
    """v259: an intraday trend flip notice (intraday_notices.payload)."""
    _validate_intraday_flip(payload)
    count = payload.get("count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("invalid_intraday_count")
    if not isinstance(payload.get("choppy"), bool):
        raise ValueError("invalid_choppy_flag")
    spy = payload.get("spy_close")
    if isinstance(spy, bool) or not isinstance(spy, (int, float)) or not math.isfinite(spy):
        raise ValueError("invalid_spy_close")
    _aware(payload.get("occurred_at"))
    _aware(payload.get("flipped_at"))
    _iso_day(payload.get("session_date"))


def _non_empty_str(value) -> bool:
    return isinstance(value, str) and bool(value)


def _finite_or_none(value) -> bool:
    if value is None:
        return True
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _dict_or_none(value) -> bool:
    return value is None or isinstance(value, dict)


def _str_or_none(value) -> bool:
    return value is None or isinstance(value, str)


_ALERT_FIELDS = (("plan_id", _non_empty_str), ("ticker", _non_empty_str),
                 ("analysed_at", _finite_or_none), ("embed", _dict_or_none),
                 ("simple_embed", _dict_or_none), ("chart_path", _str_or_none))


def _validate_alert_payload(payload):
    """v263: an outbox alert (a stub carries the three render fields as None)."""
    _aware(payload.get("occurred_at"))
    if any(key not in payload or not valid(payload[key]) for key, valid in _ALERT_FIELDS):
        raise ValueError("invalid_alert_payload")


#: Kinds with their own payload shape (none of the lifecycle fields): the status
#: notices carry no ticker, the v263 alert does.
_STATUS_VALIDATORS = {"market_shock": _validate_shock_payload,
                      "bear_regime": _validate_regime_payload,
                      "intraday_trend": _validate_intraday_payload,
                      "alert": _validate_alert_payload}


def validate_payload(kind: str, payload: dict) -> None:
    """Public check of one payload against its kind (v263: NotifyQueueRepository.fill_payload)."""
    _validate_payload(kind, payload)


def validate_event(event: dict) -> None:
    kind = event.get("kind")
    if kind not in KINDS or not event.get("transition_id"):
        raise ValueError("invalid_event_kind_or_identity")
    if event.get("event_id") != _identity(event["transition_id"], kind):
        raise ValueError("invalid_event_identity")
    _aware(event.get("queued_at"))
    _validate_payload(kind, event.get("payload"))


def make_event(*, transition_id, kind, target_channel_id, occurred_at, payload) -> dict:
    channel = str(target_channel_id) if target_channel_id is not None else None
    if channel is not None and (not channel.isdecimal() or int(channel) <= 0):
        channel = None
    result = dict(event_id=_identity(transition_id, kind), transition_id=transition_id,
                  kind=kind, target_channel_id=channel, queued_at=occurred_at,
                  payload=deepcopy(payload), attempt_count=0, next_attempt_at=occurred_at,
                  lease_token=None, lease_owner=None, lease_until=None,
                  last_error=None if channel else "destination_unresolved", blocked=not bool(channel),
                  delivered_message_id=None, delivered_at=None, retarget_history=[])
    validate_event(result)
    return result
