"""v276: the three wire contracts (spec § The envelope, § Domain events, § Kafka topology)."""
import copy
import pathlib

import jsonschema
import pytest

from swingbot.core.infra import alert_contracts as ac
from swingbot.core.infra import lifecycle_events

T = "2026-12-16T10:00:00+00:00"
NONCE = "0123456789abcdef012345678"


def _post(**over):
    post = {"role": "single", "channel_id": "123456789012345678", "content": None,
            "embeds": [{"title": "AAPL"}], "components": None, "flags": 0,
            "attachment": None, "nonce": NONCE, "already_posted_message_id": None}
    return {**post, **over}


def _envelope(**over):
    doc = {"schema_version": 1, "event_id": "e-1", "kind": "alert", "plan_id": "p-1",
           "lease_token": "tok", "deadline": "2026-12-16T10:00:20Z", "queued_at": T,
           "analysed_at": None, "handed_off_at": T, "shadow": False, "phase": "single",
           "posts": [_post(role="mirror"), _post(role="full")]}
    return {**doc, **over}


def _result(**over):
    doc = {"schema_version": 1, "event_id": "e-1", "plan_id": "p-1", "lease_token": "tok",
           "phase": "single", "shadow": False, "kind": "delivered",
           "posts": [{"role": "single", "channel_id": "1", "message_id": "2",
                      "acked_at": "2026-12-16T10:00:01.123Z", "digest": "a" * 64}],
           "handed_off_at": T, "completed_at": T, "error": None,
           "retry_after_s": None, "reason": None}
    return {**doc, **over}


DATA = {
    "PlanCreated": {"ticker": "AAPL", "direction": "LONG", "strategy": "RSI",
                    "entry": 101.5, "stop": 97.0, "targets": [108.0, 112.5],
                    "risk_r": 4.5, "horizon": "2-4w", "analysed_at": T},
    "PlanEnded": {"new_status": "CLOSED", "reason": "target"},
    "PlanCancelled": {"new_status": "CANCELLED", "reason": None},
    "TradeClosed": {"ticker": "AAPL", "direction": "LONG", "outcome": "win",
                    "entry": 101.5, "exit": 108.0, "realised_r": 1.44},
    "MarketStatusChanged": {"status_kind": "market_shock", "state": {"label": "SHOCK"}},
}


def _event(type_, **over):
    doc = {"schema_version": 1, "event_id": "e-9", "type": type_,
           "plan_id": None if type_ == "MarketStatusChanged" else "p-1",
           "queued_at": T, "data": copy.deepcopy(DATA[type_])}
    return {**doc, **over}


def _fails(name, doc):
    with pytest.raises(jsonschema.ValidationError):
        ac.validate(name, doc)


def test_registry_and_files():
    assert ac.SCHEMAS == ("alert-event.v1", "plan-event.v1", "delivery-result.v1")
    assert ac.CONTRACTS_DIR == pathlib.Path(__file__).resolve().parents[2] / "contracts"
    for name in ac.SCHEMAS:
        doc = ac.schema(name)
        jsonschema.Draft202012Validator.check_schema(doc)
        assert doc["title"] == name
        assert doc["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert ac.schema(name) is doc  # cached


def test_unknown_schema_name_is_refused():
    with pytest.raises(ValueError):
        ac.schema("alert-event.v2")


def test_envelope_kind_enum_is_the_queue_kinds():
    assert ac.schema("alert-event.v1")["properties"]["kind"]["enum"] == list(lifecycle_events.KINDS)


@pytest.mark.parametrize("doc", [
    _envelope(), _envelope(phase="simple", posts=[_post(role="mirror", flags=4096)]),
    _envelope(kind="market_shock", plan_id=None, analysed_at="2026-12-16T09:59:00Z"),
    _envelope(shadow=True, posts=[_post(attachment={"filename": "c.png", "png_base64": "iVBO"},
                                        components=[{"type": 1, "components": []}],
                                        content="hi", already_posted_message_id="99")]),
])
def test_valid_envelopes(doc):
    ac.validate("alert-event.v1", doc)


@pytest.mark.parametrize("doc", [
    _envelope(posts=[_post(channel_id=123456789012345678)]),          # snowflake as number
    _envelope(posts=[_post(already_posted_message_id=99)]),
    _envelope(posts=[]), _envelope(posts=[_post()] * 4),
    _envelope(posts=[_post(role="thread")]), _envelope(posts=[_post(flags=64)]),
    _envelope(posts=[_post(nonce="abc")]), _envelope(posts=[_post(nonce=NONCE.upper())]),
    _envelope(posts=[_post(attachment={"filename": "c.png"})]),
    _envelope(posts=[_post(extra=1)]),
    _envelope(kind="fill"), _envelope(phase="two_phase"), _envelope(schema_version=2),
    _envelope(handed_off_at="2026-12-16T10:00:00"),                    # naive
    _envelope(deadline="2026-12-16T11:00:00+01:00"),                   # not UTC
    _envelope(order={"side": "buy"}),
])
def test_invalid_envelopes(doc):
    _fails("alert-event.v1", doc)


def test_envelope_requires_every_field():
    for key in _envelope():
        doc = _envelope()
        del doc[key]
        _fails("alert-event.v1", doc)


@pytest.mark.parametrize("kind", ["delivered", "partial", "retryable", "expired", "rejected"])
def test_every_result_kind_is_valid(kind):
    posts = [] if kind in ("retryable", "expired", "rejected") else _result()["posts"]
    ac.validate("delivery-result.v1", _result(kind=kind, posts=posts, error="x",
                                              retry_after_s=1.5, reason="r"))


@pytest.mark.parametrize("doc", [
    _result(kind="failed"),
    _result(posts=[{**_result()["posts"][0], "message_id": 2}]),
    _result(posts=[{**_result()["posts"][0], "digest": "a" * 63}]),
    _result(posts=[{**_result()["posts"][0], "digest": "A" * 64}]),
    _result(retry_after_s=-1), _result(phase="two_phase"),
    _result(posts=[_result()["posts"][0]] * 4),
])
def test_invalid_results(doc):
    _fails("delivery-result.v1", doc)


@pytest.mark.parametrize("type_", sorted(DATA))
def test_every_plan_event_type_is_valid(type_):
    ac.validate("plan-event.v1", _event(type_))


@pytest.mark.parametrize("doc", [
    _event("PlanCreated", data={**DATA["PlanCreated"], "order_type": "limit"}),  # no orders
    _event("PlanCreated", plan_id=None),
    _event("PlanEnded", data={"new_status": "CANCELLED", "reason": None}),
    _event("PlanCancelled", data={"new_status": "CLOSED", "reason": None}),
    _event("TradeClosed", data={**DATA["TradeClosed"], "outcome": "breakeven"}),
    _event("MarketStatusChanged", plan_id="p-1"),
    _event("MarketStatusChanged", data={"status_kind": "alert", "state": {}}),
    {**_event("PlanEnded"), "type": "PlanFilled"}, _event("PlanCreated", extra=True),
])
def test_invalid_plan_events(doc):
    _fails("plan-event.v1", doc)


def test_readme_names_every_schema_and_the_reserved_consumer():
    text = (ac.CONTRACTS_DIR / "README.md").read_text(encoding="utf-8")
    for name in ac.SCHEMAS:
        assert f"{name}.schema.json" in text
    assert "etoro-demo-executor" in text and "never an order" in text
