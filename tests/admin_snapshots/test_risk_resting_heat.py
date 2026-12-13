"""v267 spec § 3: the risk view shows the heat the issuer enforces, resting plans included."""
from types import SimpleNamespace

import pytest

import swingbot.admin.app  # noqa: F401  (app first: api_v1 modules import under it)
from swingbot.core.analytics import risk_payload
from swingbot.core.edge import ext_brake, issue_gate, throttle
from swingbot.core.planning import plan_store
from tests.admin_market.conftest import (  # noqa: F401
    _clear_login_limiter, admin_app, auth, client, market, on_client, session_is)
from tests.admin_snapshots.test_risk_route import doc, inputs
from tests.admin_snapshots.test_snapshot_door import snapshot_row, snapshot_store  # noqa: F401

PLANS = [SimpleNamespace(plan_id="r1", ticker="R1", status="PENDING"),
         SimpleNamespace(plan_id="p1", ticker="AAPL", status="PENDING"),
         SimpleNamespace(plan_id="a1", ticker="MSFT", status="ACTIVE")]
BOOK = [{"id": 1, "ticker": "AAPL", "plan_id": "p1", "risk_pct": 0.5, "status": "open"}]


def test_resting_and_issue_heat_are_the_issuers_count(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: (PLANS, 1.0))
    fields = risk_payload._issue_heat({"open_trades": BOOK, "open_heat": 0.5})
    expected = sum(r["risk_pct"] for r in issue_gate.resting_rows(BOOK, PLANS, 1.0))
    assert fields == {"resting_heat": 1.0, "issue_heat": 1.5} and fields["resting_heat"] == expected


def test_an_unreadable_book_or_store_reads_as_null(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: pytest.fail("read the plans"))
    assert risk_payload._issue_heat({"open_trades": None, "open_heat": None}) == {
        "resting_heat": None, "issue_heat": None}
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: None)
    assert risk_payload._issue_heat({"open_trades": BOOK, "open_heat": 0.5}) == {
        "resting_heat": None, "issue_heat": None}


def test_no_open_heat_keeps_resting_heat_and_nulls_issue_heat(monkeypatch):
    monkeypatch.setattr(risk_payload, "_resting_inputs", lambda: (PLANS, 1.0))
    assert risk_payload._issue_heat({"open_trades": [], "open_heat": None}) == {
        "resting_heat": 2.0, "issue_heat": None}


def test_resting_inputs_swallow_a_store_failure(monkeypatch):
    def boom(self):
        raise RuntimeError("db down")
    monkeypatch.setattr(plan_store.PlanStore, "open_plans", boom)
    assert risk_payload._resting_inputs() is None


def test_empty_body_carries_the_heat_keys_as_null():
    body = risk_payload.empty_body()
    assert body["resting_heat"] is None and body["issue_heat"] is None


def test_an_old_snapshot_without_the_keys_serves_nulls_and_a_live_brake(on_client, market, snapshot_store,
                                                                        monkeypatch):
    old = {key: value for key, value in doc().items() if key not in ("resting_heat", "issue_heat")}
    snapshot_store.rows["risk"] = snapshot_row("risk", old, age_s=60, stale=False, inputs=inputs())
    monkeypatch.setattr(throttle, "kill_state", lambda: {"on": False, "reason": None, "at": None})
    monkeypatch.setattr(ext_brake, "brake_state",
                        lambda: {"on": True, "reason": "4 consecutive outside-regular stop-outs",
                                 "at": "2026-12-08T07:14:00+00:00", "streak": 4})
    body = on_client.get("/api/v1/risk").get_json()
    assert body["resting_heat"] is None and body["issue_heat"] is None
    assert body["ext_brake"]["on"] is True and body["ext_brake"]["streak"] == 4
