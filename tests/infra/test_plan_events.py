"""v276: one notify_queue row -> one plan-event.v1 domain fact (spec § Domain
events). The kind -> type table is pinned here and, for Java, in V276-25."""
from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot.core.infra import alert_contracts, plan_events
from swingbot.core.infra.lifecycle_events import KINDS, make_event
from tests.infra.test_lifecycle_events_bear_regime import event as bear_regime_event
from tests.infra.test_lifecycle_events_intraday_trend import event as intraday_event
from tests.scanning.test_lifecycle_notifications import event as notice_event
from tests.scanning.test_shock_notice_render import queued as shock_event

AT = "2026-12-16T15:00:00+00:00"
ANALYSED = datetime(2026, 12, 16, 14, 59, 30, tzinfo=timezone.utc)


def _plan(**over):
    base = dict(plan_id="P-1", ticker="AAPL", direction="bullish", strategy="RSI",
                horizon_key="2w", entry_price=100.0, trigger_price=99.5, stop_loss=95.5,
                tp1=106.0, tp2=112.0)
    return SimpleNamespace(**(base | over))


def _alert(*, embed=True, simple=False, analysed_at=ANALYSED.timestamp()):
    payload = dict(plan_id="P-1", ticker="AAPL", occurred_at=AT, analysed_at=analysed_at,
                   embed={"title": "full"} if embed else None,
                   simple_embed={"title": "simple"} if simple else None, chart_path=None)
    return make_event(transition_id="P-1", kind="alert", target_channel_id="42",
                      occurred_at=AT, payload=payload)


ROWS = {
    "alert": lambda: _alert(),
    "plan_transition": lambda: notice_event("plan_transition", "CLOSED"),
    "trade_closed": lambda: notice_event("trade_closed", "closed"),
    "market_shock": shock_event,
    "bear_regime": bear_regime_event,
    "intraday_trend": intraday_event,
}
TYPES = {"alert": "PlanCreated", "plan_transition": "PlanEnded", "trade_closed": "TradeClosed",
         "market_shock": "MarketStatusChanged", "bear_regime": "MarketStatusChanged",
         "intraday_trend": "MarketStatusChanged"}


def _map(kind):
    row = ROWS[kind]()
    return row, plan_events.to_plan_event(row, _plan() if kind == "alert" else None)


def test_event_types_are_the_schema_enum_in_order():
    enum = alert_contracts.schema("plan-event.v1")["properties"]["type"]["enum"]
    assert plan_events.EVENT_TYPES == tuple(enum)
    assert plan_events.STATUS_KINDS == ("market_shock", "bear_regime", "intraday_trend")


def test_every_queue_kind_is_mapped():
    assert set(ROWS) == set(KINDS)


@pytest.mark.parametrize("kind", sorted(TYPES))
def test_each_kind_maps_to_its_pinned_type_and_validates(kind):
    row, doc = _map(kind)
    assert doc["type"] == TYPES[kind]
    assert (doc["schema_version"], doc["event_id"]) == (1, row["event_id"])
    alert_contracts.validate("plan-event.v1", doc)


def test_a_cancelled_transition_is_plan_cancelled():
    doc = plan_events.to_plan_event(notice_event("plan_transition", "CANCELLED"))
    assert (doc["type"], doc["plan_id"]) == ("PlanCancelled", "P1")
    assert doc["data"] == {"new_status": "CANCELLED", "reason": "manual"}


def test_plan_created_carries_the_plan_store_facts_only():
    _row, doc = _map("alert")
    assert doc["plan_id"] == "P-1"
    assert doc["data"] == {"ticker": "AAPL", "direction": "bullish", "strategy": "RSI",
                           "entry": 100.0, "stop": 95.5, "targets": [106.0, 112.0],
                           "risk_r": 4.5, "horizon": "2w",
                           "analysed_at": "2026-12-16T14:59:30+00:00"}


def test_a_stop_entry_uses_the_trigger_and_a_missing_tp2_is_left_out():
    doc = plan_events.to_plan_event(_alert(analysed_at=None),
                                    _plan(entry_price=None, tp2=None, horizon_key=""))
    data = doc["data"]
    assert (data["entry"], data["targets"], data["risk_r"]) == (99.5, [106.0], 4.0)
    assert (data["horizon"], data["analysed_at"]) == (None, None)


def test_an_unfilled_stub_is_incomplete_and_maps_to_none():
    stub = _alert(embed=False)
    assert not plan_events.is_complete(stub)
    assert plan_events.to_plan_event(stub, _plan()) is None


def test_the_simple_embed_alone_completes_an_alert():
    assert plan_events.is_complete(_alert(embed=False, simple=True))


def test_a_delivered_alert_whose_stub_was_never_filled_is_complete():
    row = {**_alert(embed=False), "delivered_at": AT}
    assert plan_events.is_complete(row)
    doc = plan_events.to_plan_event(row, _plan())
    assert (doc["type"], doc["data"]["entry"]) == ("PlanCreated", 100.0)


@pytest.mark.parametrize("kind", ["plan_transition", "trade_closed", "market_shock",
                                  "bear_regime", "intraday_trend"])
def test_every_other_kind_is_complete_at_enqueue(kind):
    assert plan_events.is_complete(ROWS[kind]())


def test_trade_closed_reads_the_trade_snapshot():
    row, doc = _map("trade_closed")
    assert doc["plan_id"] == "P1"
    assert doc["data"] == {"ticker": "NVDA", "direction": "bullish", "outcome": "closed",
                           "entry": 100.0, "exit": 110.0, "realised_r": 2.0}


def test_a_status_notice_is_keyed_by_nothing_and_carries_its_payload():
    row, doc = _map("bear_regime")
    assert doc["plan_id"] is None
    assert doc["data"] == {"status_kind": "bear_regime", "state": row["payload"]}
    assert doc["data"]["state"] is not row["payload"]


def test_a_status_state_is_json_safe():
    _row, doc = _map("market_shock")
    assert doc["data"]["state"]["reading"]["as_of"] == "2026-11-05T14:45:00+00:00"
    assert doc["data"]["state"]["reading"]["session_date"] == "2026-11-05"


def test_queued_at_is_utc_iso():
    row = deepcopy(ROWS["plan_transition"]())
    row["queued_at"] = "2026-12-16T16:00:00+01:00"
    assert plan_events.to_plan_event(row)["queued_at"] == "2026-12-16T15:00:00+00:00"


def test_mapping_never_mutates_the_row():
    row = ROWS["market_shock"]()
    before = deepcopy(row)
    plan_events.to_plan_event(row)
    assert row == before


@pytest.mark.parametrize("row, plan, code", [
    (lambda: _alert(), None, "plan_missing"),
    (lambda: {**notice_event("trade_closed", "closed"),
              "payload": {**notice_event("trade_closed", "closed")["payload"], "plan_id": None}},
     None, "trade_without_plan"),
    (lambda: {**ROWS["plan_transition"](), "kind": "fill"}, None, "unmapped_kind"),
    (lambda: _alert(), _plan(stop_loss=float("nan")), "non_finite_price"),
])
def test_rows_that_cannot_become_a_fact_raise(row, plan, code):
    with pytest.raises(ValueError, match=code):
        plan_events.to_plan_event(row(), plan)


def test_a_naive_queued_at_is_refused():
    row = ROWS["plan_transition"]()
    row["queued_at"] = "2026-12-16T15:00:00"
    with pytest.raises(ValueError, match="naive_timestamp"):
        plan_events.to_plan_event(row)


def test_a_bool_is_not_an_epoch_timestamp():
    row = _alert()
    row["payload"]["analysed_at"] = True  # make_event refuses it at enqueue
    with pytest.raises(ValueError, match="invalid_timestamp"):
        plan_events.to_plan_event(row, _plan())


def test_raw_datetimes_and_dates_in_a_status_payload_become_iso_strings():
    row = ROWS["market_shock"]()
    row["payload"]["raw"] = {"at": ANALYSED, "day": ANALYSED.date()}
    state = plan_events.to_plan_event(row)["data"]["state"]
    assert state["raw"] == {"at": "2026-12-16T14:59:30+00:00", "day": "2026-12-16"}


def test_an_empty_reason_is_none():
    row = notice_event("plan_transition", "CANCELLED")
    row["payload"]["reason"] = ""
    assert plan_events.to_plan_event(row)["data"]["reason"] is None


def test_a_trade_without_an_exit_price_has_no_exit():
    row = ROWS["trade_closed"]()
    row["payload"]["trade"].pop("exit_price", None)
    assert plan_events.to_plan_event(row)["data"]["exit"] is None
