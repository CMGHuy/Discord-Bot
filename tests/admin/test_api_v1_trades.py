"""NG5 — GET /api/v1/trades, the unified collection.

Spec v11 Decision 2 **and its NG1 amendment**. The amendment is the part
that matters here: the two stores OVERLAP. When a plan fills, it stays in
plans.json as ACTIVE while log_trade() writes a linked row into
trades.json. Concatenating the two row sets would list one real position
twice, and `test_a_filled_plan_appears_exactly_once` is the regression
test for precisely that.

The union is therefore a join:

    all plans (authoritative for the five statuses)
      each enriched by its trades.json row, matched on plan_id
    + trades where plan_id is None  (legacy v1, in no other store)

Legacy trades carry open/win/loss/closed rather than the plan vocabulary,
so they are mapped -- open -> ACTIVE, win|loss|closed -> CLOSED -- and get
no PENDING/PARTIAL/CANCELLED, because they have no such states to report.
"""
import json

import pytest

from tests.admin.api_v1_contract import (
    NULLABLE_NUMBER,
    NULLABLE_STR,
    assert_collection,
    assert_error,
)
from tests.store_seed import seed_store

# The full row contract: spec 3's seven default columns plus the eleven
# fields row expansion reveals. Declared once; every response is checked
# against it, so an endpoint that grows or drops a field fails here.
TRADE_ROW = {
    "id": str,
    "origin": str,               # "plan" | "legacy" -- which store it came from
    "status": str,
    # NG54. The RAW trade status, untranslated -- win/loss/open/closed, or
    # None for a plan with no trade behind it. `status` normalises win and
    # loss to CLOSED, so this is the only field that can tell them apart, and
    # the Trades workspace's Win/Loss chips filter on it.
    "outcome": NULLABLE_STR,
    "ticker": str,
    "direction": str,
    "strategy": NULLABLE_STR,
    "horizon": NULLABLE_STR,
    "badge": NULLABLE_STR,
    # v86 -- the cohort verdict, same treatment as badge but never null: an
    # absent/pre-v86 record defaults server-side to COHORT_UNKNOWN, and
    # cohort_stats defaults to {} rather than being omitted.
    "cohort_label": str,
    "cohort_stats": dict,
    "tier": NULLABLE_STR,
    "confidence_level": NULLABLE_NUMBER,
    "confidence_score": NULLABLE_NUMBER,
    "quality_score": NULLABLE_NUMBER,
    "entry": NULLABLE_NUMBER,
    "stop_loss": NULLABLE_NUMBER,
    # v166 -- the plan's ORIGINAL risk stop. On PARTIAL, `stop_loss` is the
    # working (trailing) stop; the trade page needs both to say "move your
    # resting stop to X (was Y)" and to size risk per share from the
    # original stop.
    "risk_stop": NULLABLE_NUMBER,
    "target": NULLABLE_NUMBER,
    "target1": NULLABLE_NUMBER,
    "target2": NULLABLE_NUMBER,
    # v73 -- projection provenance and derived display values, carried on
    # every origin so the SPA never needs a second row shape.
    "target_is_banked_tp1": bool,
    "stop_kind": str,
    "bar_kind": str,
    "runner_best": NULLABLE_NUMBER,
    "distance_to_trigger_r": NULLABLE_NUMBER,
    "bars_to_expiry": NULLABLE_NUMBER,
    "floor_r": NULLABLE_NUMBER,
    "price_r": NULLABLE_NUMBER,
    "headroom_r": NULLABLE_NUMBER,
    # v177 -- the Plan cell's runner fields, on every origin (null where they
    # do not apply). The two percentages used to appear only on priced
    # trailing rows; they are now written by the row builder itself.
    "tp1": NULLABLE_NUMBER,
    "best_pnl_pct": NULLABLE_NUMBER,
    "stop_pnl_pct": NULLABLE_NUMBER,
    "runner_exit_price": NULLABLE_NUMBER,
    "runner_exit_reason": NULLABLE_STR,
    # v58 -- the TP1 leg's own stats, once a PARTIAL plan has banked one.
    # None until then; a legacy trade never scale-outs so always None.
    "banked_fraction": NULLABLE_NUMBER,
    "banked_exit_price": NULLABLE_NUMBER,
    "banked_r": NULLABLE_NUMBER,
    # v189 B3 -- the realized legs' contribution to the trade's R
    # (sum of fraction x r); `banked_r` stays the TP1 leg's own R.
    "banked_contribution_r": NULLABLE_NUMBER,
    # v79 -- which row this is out of how many, when a scaled-out position
    # has been split into one row per leg. 0/1 for every row that isn't.
    "leg_index": int,
    "leg_total": int,
    # v194 B3 -- what closed this leg; None on a row that is not a leg.
    "leg_exit_reason": NULLABLE_STR,
    # v253 -- why a CLOSED/CANCELLED plan row ended: the last status_history
    # transition's stored reason (loss, tp1_runner_tp2, expired, ...). None on
    # every other status and on legacy rows. Read by the SPA's attention cues.
    "close_reason": NULLABLE_STR,
    # v255 -- {tp1, trade_r, stop} on a CLOSED plan row, for the chart's fill
    # markers; None on every other row.
    "closed_fills": (dict, type(None)),
    "risk_reward": NULLABLE_NUMBER,
    "shares": NULLABLE_NUMBER,
    # The share count still exposed to price movement -- `shares` is the
    # ORIGINAL size at open and stays that after a TP1 partial closes part
    # of the position; this is what a live P&L dollar figure must scale by
    # instead. Equal to `shares` until a leg has realized. See `_open_shares`.
    "open_shares": NULLABLE_NUMBER,
    # v189 B1 -- the ORIGINAL position size. `shares` is the remaining count
    # on an open PARTIAL row (v79), so a banked-leg dollar figure scales by this.
    "entry_shares": NULLABLE_NUMBER,
    "position_value": NULLABLE_NUMBER,
    "current_price": NULLABLE_NUMBER,
    # 2026-09-18 -- True when `current_price` did not come from a live
    # intraday tick this request (yfinance's fast_info fallback, or the
    # last-known-good cache served past its TTL): the MRNA incident, a
    # dashboard reading of "Near stop-loss" built from yesterday's close
    # because the primary fetch had failed. False (never null) so a cell
    # never has to ask whether the flag exists before reading it.
    "current_price_stale": bool,
    "price_age_s": NULLABLE_NUMBER,
    "price_as_of": NULLABLE_STR,
    "exit_price": NULLABLE_NUMBER,
    "realized_pnl_amount": NULLABLE_NUMBER,
    "fx_missing": bool,  # v194 B7 -- no rate for the exit date; the amount is then null
    "pnl_pct": NULLABLE_NUMBER,
    "r_multiple": NULLABLE_NUMBER,
    "held_hours": NULLABLE_NUMBER,
    "opened_at": NULLABLE_STR,
    "closed_at": NULLABLE_STR,
    "has_note": bool,
    # Whether this row's CURRENT status was entered today (Europe/Berlin
    # calendar day) -- the Dashboard lifecycle strip's date scope, applied
    # uniformly across all five statuses rather than hardcoded to
    # CLOSED/CANCELLED. See `_row_from_plan`'s `today` field.
    "today": bool,
    # SR53 — the plan's own numbers, so a row that has not filled is not
    # mostly nulls. `created_at` is the only time an unfilled plan has;
    # `trigger_price` is its only actionable price; `follow_score` is the
    # plans board's ranking column, which was not on the wire at all.
    # All three on both origins: a legacy row emits nulls rather than omitting
    # the keys, so there is one row shape rather than two.
    "created_at": NULLABLE_STR,
    "trigger_price": NULLABLE_NUMBER,
    "follow_score": NULLABLE_NUMBER,
    # SR7 -- the status bar. All five on every row, terminal ones included: a
    # cell that must check whether a field exists has a second render path,
    # and the second one only runs on data nobody tests with.
    "progress_pct": NULLABLE_NUMBER,
    "entry_pct": NULLABLE_NUMBER,
    "progress_band": NULLABLE_STR,
    "blink_seconds": NULLABLE_NUMBER,
    "status_label": str,
}


# --- fixtures ------------------------------------------------------------

def _plan(plan_id, *, ticker="AAPL", status="PENDING", strategy="RSI Divergence"):
    """A minimal plans.json record. Only the fields the endpoint reads."""
    return {
        "plan_id": plan_id, "ticker": ticker, "created_at": "2026-08-01T10:00:00+00:00",
        "source": "strategy", "strategy": strategy, "horizon_key": "1m",
        "direction": "bullish", "entry_type": "stop_entry", "trigger_price": 100.0,
        "entry_price": 101.0, "expiry_bars": 5, "stop_loss": 95.0, "tp1": 110.0,
        "tp1_fraction": 0.5, "tp2": 120.0, "breakeven_trigger_fraction": 0.5,
        "trail_atr_mult": 1.5, "quality_score": 72, "quality_breakdown": [],
        "tier": "A", "badge": "VALIDATED", "badge_stats": {}, "status": status,
        "status_history": [], "legs_realized": [],
    }


def _trade(trade_id, *, plan_id=None, ticker="AAPL", status="open"):
    """A minimal trades.json record."""
    return {
        "id": trade_id, "plan_id": plan_id, "ticker": ticker,
        "strategy": "RSI Divergence", "horizon_key": "1m", "direction": "bullish",
        "confidence_level": 4, "confidence_label": "High", "confidence_score": 81.0,
        "entry": 101.0, "stop_loss": 95.0, "take_profit": 110.0, "target2": None,
        "risk_reward_ratio": 1.8, "tier": "A", "badge": "VALIDATED",
        "quality_score": 72, "source": "strategy", "legs": [],
        "opened_at": "2026-08-01T10:00:00+00:00", "status": status,
        "closed_at": "2026-08-04T15:00:00+00:00" if status != "open" else None,
        "exit_price": 108.0 if status != "open" else None,
        "realized_pnl_amount": 70.0 if status != "open" else None,
        "shares": 10, "position_value": 1010.0,
        "target_sources": [], "stop_sources": [], "target2_sources": [],
        "confirmed_by": [], "explanation": None, "confidence_breakdown": None,
    }


@pytest.fixture
def seed(admin_app, tmp_path):
    """Write plans.json / trades.json directly. The stores read them fresh on
    construction, so no reload is needed after this."""
    def _seed(plans=(), trades=()):
        seed_store("plans", list(plans))
        seed_store("trades", list(trades))
    return _seed


@pytest.fixture
def logged_in(client):
    from swingbot.admin import app as admin_app

    response = client.post("/api/v1/session", json={
        "username": admin_app.ADMIN_USERNAME,
        "password": admin_app.ADMIN_PASSWORD,
    })
    assert response.status_code == 200
    return client


# --- auth ----------------------------------------------------------------

def test_requires_auth(client):
    assert_error(client.get("/api/v1/trades"), "auth", 401)


# --- the join ------------------------------------------------------------

def test_empty_stores_give_an_empty_collection(seed, logged_in):
    seed()
    body = logged_in.get("/api/v1/trades").get_json()
    assert_collection(body, TRADE_ROW, envelope={"prices_as_of": (str, type(None)), "market_meta": dict})
    meta = body.pop("market_meta")
    assert meta["missing_count"] == 0 and meta["incomplete"] is False
    assert body == {"items": [], "total": 0, "page": 1, "per_page": 25, "prices_as_of": None}


def test_a_pending_plan_appears_with_its_plan_status(seed, logged_in):
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111")])
    body = logged_in.get("/api/v1/trades").get_json()
    assert_collection(body, TRADE_ROW, envelope={"prices_as_of": (str, type(None)), "market_meta": dict})
    assert body["total"] == 1
    row = body["items"][0]
    assert row["id"] == "11111111-1111-4111-8111-111111111111"
    assert row["status"] == "PENDING"
    assert row["origin"] == "plan"


def test_a_filled_plan_appears_exactly_once(seed, logged_in):
    """THE regression NG1 found.

    A filled plan lives in BOTH stores -- plans.json as ACTIVE, trades.json
    as an open row linked by plan_id. Concatenating the two row sets would
    show this single position twice.
    """
    pid = "22222222-2222-4222-8222-222222222222"
    seed(plans=[_plan(pid, status="ACTIVE")],
         trades=[_trade("aaaaaaaaaaaaaaaa", plan_id=pid)])

    body = logged_in.get("/api/v1/trades").get_json()
    assert body["total"] == 1, "the plan and its linked trade are ONE position"
    assert body["items"][0]["id"] == pid, "the plan id is the identity, not the trade id"


def test_status_filter_returns_the_closed_leg_and_the_open_remainder_separately(
    seed, logged_in, monkeypatch,
):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "55555555-5555-4555-8555-555555555555"
    plan = _plan(pid, status="PARTIAL")
    plan["legs_realized"] = [{"fraction": 0.5, "exit_price": 110.0, "r": 1.0,
                              "reason": "tp1", "closed_at": "2026-08-02T10:00:00+00:00"}]
    seed(plans=[plan], trades=[_trade("gggggggggggggggg", plan_id=pid)])

    closed = logged_in.get("/api/v1/trades?status=CLOSED").get_json()
    partial = logged_in.get("/api/v1/trades?status=PARTIAL").get_json()
    assert closed["total"] == 1 and closed["items"][0]["id"] == pid
    assert partial["total"] == 1 and partial["items"][0]["id"] == pid
    assert closed["items"][0]["shares"] == 5.0


def _two_leg_plan(pid, *, second_leg):
    plan = _plan(pid, status="CLOSED")
    plan["legs_realized"] = [
        {"fraction": 0.5, "exit_price": 110.0, "r": 1.0, "reason": "tp1",
         "closed_at": "2026-08-02T10:00:00+00:00"},
        {"fraction": 0.5, "exit_price": 101.0, "r": 0.0,
         "closed_at": "2026-08-04T15:00:00+00:00", **second_leg},
    ]
    return plan


def _leg_rows(client, pid):
    items = client.get("/api/v1/trades").get_json()["items"]
    return sorted((r for r in items if r["id"] == pid), key=lambda r: r["leg_index"])


def test_each_leg_row_carries_its_own_recorded_exit_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "66666666-6666-4666-8666-666666666666"
    seed(plans=[_two_leg_plan(pid, second_leg={"reason": "runner_be"})],
         trades=[_trade("hhhhhhhhhhhhhhhh", plan_id=pid, status="win")])

    legs = _leg_rows(logged_in, pid)
    assert [(r["leg_index"], r["leg_total"]) for r in legs] == [(0, 2), (1, 2)]
    assert [r["leg_exit_reason"] for r in legs] == ["tp1", "runner_be"]


def test_a_give_back_stop_leg_reads_giveback(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "77777777-7777-4777-8777-777777777777"
    seed(plans=[_two_leg_plan(pid, second_leg={"reason": "runner_trail", "stop_source": "giveback"})],
         trades=[_trade("iiiiiiiiiiiiiiii", plan_id=pid, status="win")])

    assert [r["leg_exit_reason"] for r in _leg_rows(logged_in, pid)] == ["tp1", "giveback"]


def test_a_leg_with_no_recorded_reason_reads_none(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "88888888-8888-4888-8888-888888888888"
    seed(plans=[_two_leg_plan(pid, second_leg={})],
         trades=[_trade("jjjjjjjjjjjjjjjj", plan_id=pid, status="win")])

    assert [r["leg_exit_reason"] for r in _leg_rows(logged_in, pid)] == ["tp1", None]


def test_rows_that_are_not_legs_carry_no_leg_exit_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    partial = "99999999-9999-4999-8999-999999999999"
    plan = _plan(partial, status="PARTIAL")
    plan["legs_realized"] = [{"fraction": 0.5, "exit_price": 110.0, "r": 1.0,
                              "reason": "tp1", "closed_at": "2026-08-02T10:00:00+00:00"}]
    seed(plans=[plan, _plan("12121212-1212-4121-8121-121212121212", status="PENDING")],
         trades=[_trade("kkkkkkkkkkkkkkkk", plan_id=partial),
                 _trade("llllllllllllllll", status="win")])

    rows = logged_in.get("/api/v1/trades").get_json()["items"]
    remainder = next(r for r in rows if r["id"] == partial and r["status"] == "PARTIAL")
    assert remainder["leg_exit_reason"] is None          # the still-open runner
    pending = next(r for r in rows if r["status"] == "PENDING")
    assert pending["leg_exit_reason"] is None            # a plan that never scaled out
    legacy = next(r for r in rows if r["id"] == "llllllllllllllll")
    assert legacy["leg_exit_reason"] is None             # a legacy trade


def test_a_filled_plan_is_enriched_by_its_trade_row(seed, logged_in):
    """The join has to actually carry the trade's data across, or the plan
    row would report no sizing and no realised P&L."""
    pid = "33333333-3333-4333-8333-333333333333"
    seed(plans=[_plan(pid, status="CLOSED")],
         trades=[_trade("bbbbbbbbbbbbbbbb", plan_id=pid, status="win")])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["shares"] == 10
    assert row["exit_price"] == 108.0
    assert row["realized_pnl_amount"] == 70.0
    assert row["closed_at"] == "2026-08-04T15:00:00+00:00"


def test_a_legacy_trade_appears_on_its_own(seed, logged_in):
    """plan_id is None means it exists in no other store."""
    seed(trades=[_trade("cccccccccccccccc", plan_id=None)])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["id"] == "cccccccccccccccc"
    assert row["origin"] == "legacy"


def test_an_orphaned_linked_trade_is_not_dropped(seed, logged_in):
    """A trade whose plan_id names a plan that no longer exists must still
    appear. Silently dropping it would lose real trading history, which is
    a worse failure than showing it unjoined."""
    seed(plans=[], trades=[_trade("dddddddddddddddd", plan_id="gone")])
    body = logged_in.get("/api/v1/trades").get_json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == "dddddddddddddddd"


# --- legacy status mapping -----------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("open", "ACTIVE"), ("win", "CLOSED"), ("loss", "CLOSED"), ("closed", "CLOSED"),
])
def test_legacy_statuses_map_onto_the_plan_vocabulary(seed, logged_in, raw, expected):
    seed(trades=[_trade("eeeeeeeeeeeeeeee", plan_id=None, status=raw)])
    assert logged_in.get("/api/v1/trades").get_json()["items"][0]["status"] == expected


# --- filtering, sorting, paging ------------------------------------------

def test_status_filter(seed, logged_in):
    seed(plans=[
        _plan("11111111-1111-4111-8111-111111111111", status="PENDING"),
        _plan("22222222-2222-4222-8222-222222222222", status="CANCELLED"),
    ])
    body = logged_in.get("/api/v1/trades?status=PENDING").get_json()
    assert body["total"] == 1
    assert body["items"][0]["status"] == "PENDING"


# --- NG54: the status vocabulary the UI actually sends -------------------
#
# Every one of these failed before NG54, which is how five of the six status
# chips came to return an empty list that read as "no trades in that state".
# The gate's browser walk found it; nothing in either suite could have.

def _lifecycle(seed):
    """One plan per status, plus the two legacy shapes."""
    seed(
        plans=[
            _plan("11111111-1111-4111-8111-111111111111", status="PENDING"),
            _plan("22222222-2222-4222-8222-222222222222", status="ACTIVE"),
            _plan("33333333-3333-4333-8333-333333333333", status="PARTIAL"),
            _plan("44444444-4444-4444-8444-444444444444", status="CANCELLED"),
        ],
        trades=[
            _trade("t-open", ticker="SPY", status="open"),
            _trade("t-win", ticker="AMD", status="win"),
            _trade("t-loss", ticker="COIN", status="loss"),
        ],
    )


@pytest.mark.parametrize("value", ["CANCELLED", "cancelled", "Cancelled"])
def test_status_matches_whatever_case_it_arrives_in(seed, logged_in, value):
    """The chips send lowercase; the rows hold uppercase. An exact compare
    made every lowercase chip match nothing."""
    _lifecycle(seed)
    body = logged_in.get(f"/api/v1/trades?status={value}").get_json()
    assert body["total"] == 1
    assert body["items"][0]["status"] == "CANCELLED"


def test_status_open_means_active_or_partial(seed, logged_in):
    """`open` is an alias, not a status. A partially-realised position is
    still open, and the user should not have to know that to see it."""
    _lifecycle(seed)
    body = logged_in.get("/api/v1/trades?status=open").get_json()

    # Two plans (ACTIVE, PARTIAL) plus the legacy open trade, which maps to
    # ACTIVE. Not the win or the loss.
    assert body["total"] == 3
    assert {r["status"] for r in body["items"]} == {"ACTIVE", "PARTIAL"}


def test_outcome_separates_a_win_from_a_loss(seed, logged_in):
    """`status` normalises both to CLOSED, so this is the only field that
    can tell them apart — and the Jinja UI filtered on exactly it."""
    _lifecycle(seed)

    won = logged_in.get("/api/v1/trades?outcome=win").get_json()
    lost = logged_in.get("/api/v1/trades?outcome=loss").get_json()

    assert [r["ticker"] for r in won["items"]] == ["AMD"]
    assert [r["ticker"] for r in lost["items"]] == ["COIN"]
    # Both are CLOSED by status, which is why status could not do this.
    assert won["items"][0]["status"] == lost["items"][0]["status"] == "CLOSED"


def test_a_plan_with_no_trade_has_no_outcome(seed, logged_in):
    """None, not "open". A PENDING plan has not had an outcome yet; saying it
    is open would make it match a filter for live positions."""
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111", status="PENDING")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["outcome"] is None


# --- open_shares -----------------------------------------------------------
# A live P&L dollar figure has to scale by what is STILL held, not what was
# originally bought -- a plan that closed half its size at TP1 has half the
# shares left to move.

def test_open_shares_is_the_full_size_before_any_leg_realizes(seed, logged_in):
    plan = _plan("11111111-1111-4111-8111-111111111111", status="ACTIVE")
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade["shares"] = 10
    seed(plans=[plan], trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["shares"] == 10
    assert row["open_shares"] == 10


def test_open_shares_is_reduced_by_a_realized_tp1_leg(seed, logged_in, monkeypatch):
    """The reported bug: a PARTIAL position's live % is unaffected (it is
    priced off one share), but its live DOLLAR figure must reflect that only
    the remaining fraction is still exposed to further price movement."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan["legs_realized"] = [
        {"fraction": 0.5, "exit_price": 110.0, "r": 1.8, "reason": "tp1"},
    ]
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade["shares"] = 10
    seed(plans=[plan], trades=[trade])

    # Stub out price fetch to prevent network calls
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)

    # v79: this plan now expands to two rows -- the realized TP1 leg and the
    # still-open runner remainder. This assertion is about the runner.
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    row = next(r for r in items if r["status"] == "PARTIAL")
    assert row["open_shares"] == 5.0    # half realized -- half remains
    # v79: shares now shows the remaining size for partially-realized positions
    assert row["shares"] == row["open_shares"] == 5.0


def test_open_shares_is_null_for_a_plan_with_no_fill_yet(seed, logged_in):
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111", status="PENDING")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["shares"] is None
    assert row["open_shares"] is None


def test_open_shares_matches_shares_for_a_legacy_open_trade(seed, logged_in):
    """Legacy v1 trades have no PARTIAL status and never scale out."""
    trade = _trade("aaaaaaaaaaaaaaaa", status="open")
    trade["shares"] = 7
    seed(trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["open_shares"] == 7


def test_open_shares_is_null_for_a_closed_row(seed, logged_in):
    """Not applicable once a position has closed -- the real, realized
    dollar figure is `realized_pnl_amount`, not a live one."""
    trade = _trade("aaaaaaaaaaaaaaaa", status="win")
    seed(trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["open_shares"] is None


def test_a_partial_row_shows_the_remaining_share_count(seed, logged_in, monkeypatch):
    """The Shares column must show what's still exposed to price movement,
    not the original size at open -- v79."""
    pid = "44444444-4444-4444-8444-444444444444"
    plan = _plan(pid, status="PARTIAL")
    plan["legs_realized"] = [{"fraction": 0.5, "exit_price": 110.0,
                              "r": 1.0, "reason": "tp1", "closed_at": "2026-08-02T10:00:00+00:00"}]
    seed(plans=[plan], trades=[_trade("ffffffffffffffff", plan_id=pid)])

    # No live price fetch needed for this assertion; disable it so the test
    # doesn't hit the network -- follow this file's existing pattern for
    # stubbing get_current_price if one exists elsewhere in this file or in
    # tests/admin/conftest.py, otherwise monkeypatch
    # `swingbot.admin.api_v1.trades._attach_current_prices` to a no-op.
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)

    # v79: this plan expands to a realized TP1-leg row plus the open runner
    # remainder -- this assertion is about the runner.
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    row = next(r for r in items if r["status"] == "PARTIAL")
    assert row["shares"] == row["open_shares"] == 5.0


def test_double_pass_pnl_calculation_preserves_correct_realized_amount(seed, logged_in, priced):
    """Regression: _attach_unrealized_pnl runs twice on the same row objects
    when sorting by pnl_pct/r_multiple. The shares override must not corrupt
    the original value before the second pass (v79)."""
    # Reuse the fixture shape from test_partial_trade_blends_realized_and_unrealized_dollars
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"entry_price": 100.0, "direction": "bullish", "stop_loss": 90.0,
                "tp1": 110.0, "tp2": 130.0, "working_stop": 100.0,
                "legs_realized": [{"fraction": 0.5, "exit_price": 110.0,
                                    "r": 1.0, "reason": "tp1"}]})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade.update({"entry": 100.0, "direction": "bullish", "shares": 10})
    seed(plans=[plan], trades=[trade])
    priced(120.0)

    # Trigger the double-pass branch: sort by pnl_pct (or r_multiple) runs
    # _attach_unrealized_pnl on the full set, then again on the page slice.
    # The second pass must price the same remaining 5 shares as the first,
    # not whatever the display override left in `shares`.
    # v79: this plan expands to a realized TP1-leg row plus the open runner
    # remainder -- the figure under test is the runner's.
    items = logged_in.get("/api/v1/trades?sort=pnl_pct").get_json()["items"]
    row = next(r for r in items if r["status"] == "PARTIAL")

    # Only the runner's own 5 sh * (120-100); the TP1 leg is its own row.
    assert row["realized_pnl_amount"] == 100.0
    # Verify the display value is correct: shares now shows the remaining count
    assert row["shares"] == 5.0
    assert row["open_shares"] == 5.0


def test_an_unknown_outcome_is_an_empty_set_not_an_error(seed, logged_in):
    """Unsatisfiable is not malformed. 400 is reserved for the latter."""
    _lifecycle(seed)
    resp = logged_in.get("/api/v1/trades?outcome=banana")
    assert resp.status_code == 200
    assert resp.get_json()["total"] == 0


def test_ticker_filter(seed, logged_in):
    seed(plans=[
        _plan("11111111-1111-4111-8111-111111111111", ticker="AAPL"),
        _plan("22222222-2222-4222-8222-222222222222", ticker="MSFT"),
    ])
    body = logged_in.get("/api/v1/trades?ticker=MSFT").get_json()
    assert body["total"] == 1
    assert body["items"][0]["ticker"] == "MSFT"


def test_ticker_filter_is_case_insensitive_substring_matching(seed, logged_in):
    seed(plans=[
        _plan("11111111-1111-4111-8111-111111111111", ticker="AAPL"),
        _plan("22222222-2222-4222-8222-222222222222", ticker="MSFT"),
    ])
    body = logged_in.get("/api/v1/trades?ticker=apl").get_json()
    assert [row["ticker"] for row in body["items"]] == ["AAPL"]


def test_tier_filter_is_returned_and_applied(seed, logged_in):
    seed(trades=[
        {**_trade("11111111-1111-4111-8111-111111111111"), "tier": "A"},
        {**_trade("22222222-2222-4222-8222-222222222222"), "tier": "B"},
    ])
    body = logged_in.get("/api/v1/trades?tier=a").get_json()
    assert body["total"] == 1
    assert body["items"][0]["tier"] == "A"


def test_total_is_the_prefilter_count_not_the_page_length(seed, logged_in):
    """`total` is post-filter, pre-slice. Returning len(items) here would
    silently collapse a multi-page result to one page."""
    seed(plans=[_plan(f"{i:08d}-1111-4111-8111-111111111111") for i in range(30)])
    body = logged_in.get("/api/v1/trades?per_page=10").get_json()
    assert body["total"] == 30
    assert len(body["items"]) == 10
    assert body["per_page"] == 10


def test_second_page_returns_different_rows(seed, logged_in):
    seed(plans=[_plan(f"{i:08d}-1111-4111-8111-111111111111") for i in range(30)])
    first = logged_in.get("/api/v1/trades?per_page=10&page=1").get_json()["items"]
    second = logged_in.get("/api/v1/trades?per_page=10&page=2").get_json()["items"]
    assert {r["id"] for r in first}.isdisjoint({r["id"] for r in second})


def test_unknown_filter_is_rejected(seed, logged_in):
    seed()
    assert_error(logged_in.get("/api/v1/trades?tikcer=AAPL"), "invalid", 400)


# --- SR52: the filters that had no control --------------------------------
#
# The parity audit found five list filters the Jinja UI had and the SPA did
# not. Three -- strategy, horizon, tier -- were already accepted here and
# merely had nothing sending them. Two were accepted by neither side.
# v32 Task 11: tier itself is since retired (see FILTERS in
# admin/api_v1/trades.py) -- confidence already covered the same role.
#
# `tag` is the one deliberately left out: journal tags are not on a trade row
# at all, so filtering by one needs the journal endpoint SR55 adds. Recorded
# here so its absence reads as a decision rather than an oversight.


def test_strategy_filter(seed, logged_in):
    """Already in FILTERS before SR52; pinned now that a control sends it."""
    seed(plans=[
        _plan("11111111-1111-4111-8111-111111111111", strategy="RSI Divergence"),
        _plan("22222222-2222-4222-8222-222222222222", strategy="VWAP"),
    ])
    body = logged_in.get("/api/v1/trades?strategy=VWAP").get_json()
    assert body["total"] == 1
    assert body["items"][0]["strategy"] == "VWAP"


def test_horizon_filter(seed, logged_in):
    seed(plans=[
        {**_plan("11111111-1111-4111-8111-111111111111"), "horizon_key": "2w"},
        {**_plan("22222222-2222-4222-8222-222222222222"), "horizon_key": "6m"},
    ])
    body = logged_in.get("/api/v1/trades?horizon=6m").get_json()
    assert body["total"] == 1
    assert body["items"][0]["horizon"] == "6m"


def test_confidence_filter_replaces_the_retired_tier_filter(seed, logged_in):
    """confidence_level lives on the trade record (not the plan -- unlike
    the retired tier field), so this filters legacy trade rows directly.

    Distinct from `test_confidence_filter` below (which pre-dates v32 and
    covers the same endpoint from a plans-seeded angle) so neither name
    shadows the other and both cases stay collected.
    """
    seed(trades=[
        {**_trade("11111111-1111-4111-8111-111111111111"), "confidence_level": 5},
        {**_trade("22222222-2222-4222-8222-222222222222"), "confidence_level": 1},
    ])
    body = logged_in.get("/api/v1/trades?confidence=1").get_json()
    assert body["total"] == 1
    assert body["items"][0]["confidence_level"] == 1


def test_badge_filter(seed, logged_in):
    """New in SR52 -- the plans board had it and this endpoint did not."""
    seed(plans=[
        {**_plan("11111111-1111-4111-8111-111111111111"), "badge": "VALIDATED"},
        {**_plan("22222222-2222-4222-8222-222222222222"), "badge": "WEAK"},
    ])
    body = logged_in.get("/api/v1/trades?badge=WEAK").get_json()
    assert body["total"] == 1
    assert body["items"][0]["badge"] == "WEAK"


@pytest.mark.parametrize("value", ["weak", "WEAK", "Weak"])
def test_badge_filter_is_case_insensitive(seed, logged_in, value):
    """NG54's shape, pre-empted. A `?badge=weak` that quietly matched nothing
    would read as "no weak-badged trades", which is a perfectly ordinary thing
    for this UI to say -- and is how the status chips stayed broken for a
    phase."""
    seed(plans=[{**_plan("22222222-2222-4222-8222-222222222222"), "badge": "WEAK"}])
    assert logged_in.get(f"/api/v1/trades?badge={value}").get_json()["total"] == 1


def test_confidence_filter(seed, logged_in):
    """`confidence` in the URL, `confidence_level` on the row.

    The parameter is named for what the chip row calls it; the row field keeps
    its own name. The alias is what makes both true at once.
    """
    seed(trades=[
        {**_trade("aaaaaaaaaaaaaaaa"), "confidence_level": 5},
        {**_trade("bbbbbbbbbbbbbbbb"), "confidence_level": 2},
    ])
    body = logged_in.get("/api/v1/trades?confidence=5").get_json()
    assert body["total"] == 1
    assert body["items"][0]["confidence_level"] == 5


def test_an_unsatisfiable_new_filter_is_empty_not_an_error(seed, logged_in):
    """Same convention as `outcome`: unsatisfiable is not malformed."""
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111")])
    resp = logged_in.get("/api/v1/trades?badge=NOSUCHBADGE")
    assert resp.status_code == 200
    assert resp.get_json()["total"] == 0


def test_tag_is_not_a_trade_filter(seed, logged_in):
    """Deliberately rejected rather than silently ignored.

    A journal tag is not a field on a trade row, and `FILTERS` exists so that a
    parameter this endpoint cannot honour is a 400 rather than a filter that
    appears to work and returns everything.
    """
    seed()
    assert_error(logged_in.get("/api/v1/trades?tag=revenge"), "invalid", 400)


def test_a_pending_plan_carries_its_creation_time_and_trigger(seed, logged_in):
    """SR53. The row a PENDING plan produces used to be mostly nulls.

    `opened_at`, `held_hours` and `entry` all describe an execution that has
    not happened. What the plan HAS is when it was created and the price it is
    waiting for, and the plans board showed both.
    """
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111", status="PENDING")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]

    assert row["created_at"] == "2026-08-01T10:00:00+00:00"
    assert row["trigger_price"] == 100.0


def test_a_plan_row_is_ranked(seed, logged_in):
    """follow_score is a composite over the plan population, so it is attached
    for the whole set in one pass rather than scored per row."""
    seed(plans=[_plan("11111111-1111-4111-8111-111111111111")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]

    assert row["follow_score"] is not None
    assert 0 <= row["follow_score"] <= 100


def test_a_legacy_row_has_no_plan_numbers_but_still_has_the_keys(seed, logged_in):
    """One row shape for both origins. A client that had to check whether a key
    exists would have a second render path, and the second one only runs on
    data nobody tests with."""
    seed(trades=[_trade("aaaaaaaaaaaaaaaa")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]

    assert row["origin"] == "legacy"
    assert row["trigger_price"] is None
    assert row["follow_score"] is None
    # A legacy trade has no creation apart from its open, which is what it gets.
    assert row["created_at"] == row["opened_at"]


def test_sorting_by_follow_score_sinks_the_unranked(seed, logged_in):
    """Valueless rows last in BOTH directions.

    A descending sort that floated every unranked legacy row to the top would
    make "best-ranked first" show a screenful of rows with no ranking.
    """
    seed(
        plans=[_plan("11111111-1111-4111-8111-111111111111")],
        trades=[_trade("aaaaaaaaaaaaaaaa")],
    )
    items = logged_in.get("/api/v1/trades?sort=-follow_score").get_json()["items"]

    assert items[0]["follow_score"] is not None
    assert items[-1]["follow_score"] is None


def test_new_filters_narrow_the_total_not_just_the_page(seed, logged_in):
    """`total` stays post-filter, pre-slice for the new filters too."""
    seed(trades=(
        [{**_trade(f"{i:08d}-1111-4111-8111-111111111111"), "confidence_level": 5} for i in range(12)]
        + [{**_trade(f"{i:08d}-2222-4222-8222-222222222222"), "confidence_level": 1} for i in range(8)]
    ))
    body = logged_in.get("/api/v1/trades?confidence=1&per_page=5").get_json()
    assert body["total"] == 8
    assert len(body["items"]) == 5


def test_unsortable_field_is_rejected(seed, logged_in):
    seed()
    assert_error(logged_in.get("/api/v1/trades?sort=nonsense"), "invalid", 400)


def test_sort_by_opened_at_descending_is_the_default(seed, logged_in):
    seed(trades=[
        dict(_trade("aaaaaaaaaaaaaaaa", plan_id=None), opened_at="2026-08-01T10:00:00+00:00"),
        dict(_trade("bbbbbbbbbbbbbbbb", plan_id=None), opened_at="2026-08-05T10:00:00+00:00"),
    ])
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    assert [r["id"] for r in items] == ["bbbbbbbbbbbbbbbb", "aaaaaaaaaaaaaaaa"]


def test_sort_ascending(seed, logged_in):
    seed(trades=[
        dict(_trade("aaaaaaaaaaaaaaaa", plan_id=None), opened_at="2026-08-01T10:00:00+00:00"),
        dict(_trade("bbbbbbbbbbbbbbbb", plan_id=None), opened_at="2026-08-05T10:00:00+00:00"),
    ])
    items = logged_in.get("/api/v1/trades?sort=opened_at").get_json()["items"]
    assert [r["id"] for r in items] == ["aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb"]


# --- derived values ------------------------------------------------------

def test_closed_row_carries_derived_pnl_and_r(seed, logged_in):
    """Reuses dashboard.closed_pnl / closed_r rather than recomputing --
    the admin already has one definition of these and a second would drift."""
    seed(trades=[_trade("ffffffffffffffff", plan_id=None, status="win")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    # entry 101, exit 108, bullish -> +6.93%; risk |101-95| = 6 -> +1.17R
    assert row["pnl_pct"] == pytest.approx(6.93, abs=0.01)
    assert row["r_multiple"] == pytest.approx(1.17, abs=0.01)
    assert row["held_hours"] == pytest.approx(77.0, abs=0.1)


def test_numbers_are_numbers_not_preformatted_strings(seed, logged_in):
    """Spec v11: formatting is sub-project 3's decision, and a server that
    ships "+6.93%" has taken it away."""
    seed(trades=[_trade("ffffffffffffffff", plan_id=None, status="win")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert isinstance(row["pnl_pct"], float)
    assert isinstance(row["entry"], float)


# --- has_note (NG18) -----------------------------------------------------
# The route audit found this missing. Spec v11's mapping table replaces
# `GET /journal` and `GET /api/journal` with `GET /api/v1/trades?has_note=1`,
# and `has_note` was emitted on every row but absent from FILTERS -- so the
# documented replacement 400'd as an unknown parameter, and the Notes
# workspace (spec v14, "was Journal") had no way to list its own rows.

def _with_note(trade_id, tmp_path):
    seed_store("journal", [{"trade_id": trade_id, "note": "watched the open",
                                  "created_at": "2026-01-01T00:00:00+00:00"}])


def test_has_note_filters_to_noted_trades(seed, logged_in, tmp_path):
    seed(trades=[_trade("aaaaaaaaaaaaaaaa"), _trade("bbbbbbbbbbbbbbbb")])
    _with_note("aaaaaaaaaaaaaaaa", tmp_path)

    items = logged_in.get("/api/v1/trades?has_note=1").get_json()["items"]
    assert [r["id"] for r in items] == ["aaaaaaaaaaaaaaaa"]


def test_has_note_false_returns_the_others(seed, logged_in, tmp_path):
    seed(trades=[_trade("aaaaaaaaaaaaaaaa"), _trade("bbbbbbbbbbbbbbbb")])
    _with_note("aaaaaaaaaaaaaaaa", tmp_path)

    items = logged_in.get("/api/v1/trades?has_note=0").get_json()["items"]
    assert [r["id"] for r in items] == ["bbbbbbbbbbbbbbbb"]


def test_has_note_is_compared_as_a_bool_not_a_string(seed, logged_in, tmp_path):
    """The generic filter stringifies both sides, so `?has_note=1` would test
    "1" == "True" and match nothing -- a filter that silently returns an empty
    list rather than erroring."""
    seed(trades=[_trade("aaaaaaaaaaaaaaaa")])
    _with_note("aaaaaaaaaaaaaaaa", tmp_path)

    for truthy in ("1", "true", "True", "yes"):
        assert logged_in.get(f"/api/v1/trades?has_note={truthy}").get_json()["total"] == 1


def test_has_note_total_is_the_post_filter_count(seed, logged_in, tmp_path):
    seed(trades=[_trade("aaaaaaaaaaaaaaaa"), _trade("bbbbbbbbbbbbbbbb")])
    _with_note("aaaaaaaaaaaaaaaa", tmp_path)
    assert logged_in.get("/api/v1/trades?has_note=1").get_json()["total"] == 1


# --- today (Dashboard lifecycle-strip parity) -----------------------------
# Before this, clicking any of the strip's five statuses always landed here
# with only a `status` filter -- no date scope at all, regardless of the
# page's own Today+open/Today/All days toggle. Those first two modes were
# then merged into one "Today", defined as: a row has not closed yet AT ALL,
# OR it closed today -- so PENDING/ACTIVE/PARTIAL stay in Today no matter how
# old they are (matching the strip's own all-time counts for those three,
# SR53), and only CLOSED/CANCELLED are actually date-restricted, by whichever
# day they actually CLOSED (not opened -- a multi-day swing that opened last
# week and closed today belongs in today's Closed table).

def _today_iso():
    """Today in Europe/Berlin, which is what `is_today_berlin` compares to."""
    from datetime import datetime, timedelta
    from datetime import timezone as tz

    from swingbot.admin.dashboard import is_today_berlin
    now = datetime.now(tz.utc)
    for delta in (0, 1, -1):
        candidate = (now + timedelta(hours=delta)).isoformat()
        if is_today_berlin(candidate):
            return candidate
    return now.isoformat()


_OLD_ISO = "2026-08-01T10:00:00+00:00"


@pytest.mark.parametrize("status", ["PENDING", "ACTIVE", "PARTIAL"])
def test_today_includes_a_still_open_plan_no_matter_how_old(seed, logged_in, status):
    """Not yet closed at all -- included regardless of `created_at`. This is
    the "if trades are not yet closed, also show in Today view" half."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status=status)
    plan["created_at"] = _OLD_ISO
    seed(plans=[plan])

    items = logged_in.get(f"/api/v1/trades?status={status}&today=1").get_json()["items"]
    assert [r["id"] for r in items] == [plan["plan_id"]]


def test_today_filters_a_closed_plan_by_when_it_closed(seed, logged_in):
    """CLOSED (and CANCELLED) are the only statuses this actually narrows --
    to whichever day the position actually closed, NOT whichever day it was
    opened. `fresh` opened long ago and closed today, proving a multi-day
    swing still lands in today's Closed table."""
    old_plan = _plan("11111111-1111-4111-8111-111111111111", status="CLOSED")
    old_trade = _trade("aaaaaaaaaaaaaaaa", plan_id=old_plan["plan_id"], status="win")
    old_trade["opened_at"] = _OLD_ISO
    old_trade["closed_at"] = _OLD_ISO
    fresh_plan = _plan("22222222-2222-4222-8222-222222222222", status="CLOSED")
    fresh_trade = _trade("bbbbbbbbbbbbbbbb", plan_id=fresh_plan["plan_id"], status="win")
    fresh_trade["opened_at"] = _OLD_ISO
    fresh_trade["closed_at"] = _today_iso()
    seed(plans=[old_plan, fresh_plan], trades=[old_trade, fresh_trade])

    items = logged_in.get("/api/v1/trades?status=CLOSED&today=1").get_json()["items"]
    assert [r["id"] for r in items] == [fresh_plan["plan_id"]]


def test_today_filters_a_cancelled_plan_by_its_status_history(seed, logged_in):
    """A CANCELLED plan never fills, so it has no trade and no `closed_at` at
    all -- the only record of when it was cancelled is its own
    `status_history`, appended by `record_transition` at cancel time."""
    old_plan = _plan("11111111-1111-4111-8111-111111111111", status="CANCELLED")
    old_plan["status_history"] = [{"status": "CANCELLED", "reason": "expired", "at": _OLD_ISO}]
    fresh_plan = _plan("22222222-2222-4222-8222-222222222222", status="CANCELLED")
    fresh_plan["status_history"] = [
        {"status": "CANCELLED", "reason": "expired", "at": _today_iso()}
    ]
    seed(plans=[old_plan, fresh_plan])

    items = logged_in.get("/api/v1/trades?status=CANCELLED&today=1").get_json()["items"]
    assert [r["id"] for r in items] == [fresh_plan["plan_id"]]


def test_cancelled_plan_row_reports_its_lifetime_and_confidence(seed, logged_in):
    """An unfilled plan has no trade, so closed_at / held_hours come from the
    plan's own created_at -> cancel transition, and confidence from the plan."""
    plan = _plan("33333333-3333-4333-8333-333333333333", status="CANCELLED")
    plan["created_at"] = "2026-09-01T10:00:00+00:00"
    plan["status_history"] = [
        {"status": "CANCELLED", "reason": "expired", "at": "2026-09-03T10:00:00+00:00"}
    ]
    plan["confidence_level"] = 3
    seed(plans=[plan])

    row = logged_in.get("/api/v1/trades?status=CANCELLED").get_json()["items"][0]
    assert row["opened_at"] is None
    assert row["closed_at"] == "2026-09-03T10:00:00+00:00"
    assert row["held_hours"] == 48.0
    assert row["confidence_level"] == 3


def test_today_includes_a_still_open_legacy_trade_no_matter_how_old(seed, logged_in):
    trade = _trade("aaaaaaaaaaaaaaaa", status="open")
    trade["opened_at"] = _OLD_ISO
    seed(trades=[trade])

    items = logged_in.get("/api/v1/trades?status=ACTIVE&today=1").get_json()["items"]
    assert [r["id"] for r in items] == ["aaaaaaaaaaaaaaaa"]


def test_today_filters_a_closed_legacy_trade_by_when_it_closed(seed, logged_in):
    """`fresh` opened long ago and closed today -- proving this keys off
    `closed_at`, not `opened_at`."""
    old = _trade("aaaaaaaaaaaaaaaa", status="win")
    old["opened_at"] = _OLD_ISO
    old["closed_at"] = _OLD_ISO
    fresh = _trade("bbbbbbbbbbbbbbbb", status="win")
    fresh["opened_at"] = _OLD_ISO
    fresh["closed_at"] = _today_iso()
    seed(trades=[old, fresh])

    items = logged_in.get("/api/v1/trades?status=CLOSED&today=1").get_json()["items"]
    assert [r["id"] for r in items] == ["bbbbbbbbbbbbbbbb"]


def test_today_false_returns_the_others(seed, logged_in):
    old_plan = _plan("11111111-1111-4111-8111-111111111111", status="CLOSED")
    old_trade = _trade("aaaaaaaaaaaaaaaa", plan_id=old_plan["plan_id"], status="win")
    old_trade["closed_at"] = _OLD_ISO
    fresh_plan = _plan("22222222-2222-4222-8222-222222222222", status="CLOSED")
    fresh_trade = _trade("bbbbbbbbbbbbbbbb", plan_id=fresh_plan["plan_id"], status="win")
    fresh_trade["closed_at"] = _today_iso()
    seed(plans=[old_plan, fresh_plan], trades=[old_trade, fresh_trade])

    items = logged_in.get("/api/v1/trades?status=CLOSED&today=0").get_json()["items"]
    assert [r["id"] for r in items] == [old_plan["plan_id"]]


# --- SR7: the status-bar fields ------------------------------------------
# Spec v18 Decision 5. Five fields on every row, so SR11's StatusCell can draw
# a position bar without doing arithmetic of its own -- and so the arithmetic
# happens once, next to the bot's own near-close alerts, rather than twice.

def _open_pair(ticker="MSFT", direction="bullish", entry=100.0, sl=90.0, tp=120.0):
    """An ACTIVE plan and its linked open trade -- the shape a live position
    actually has in this store, not a synthetic single row."""
    plan = _plan("22222222-2222-4222-8222-222222222222", ticker=ticker, status="ACTIVE")
    plan.update({"direction": direction, "entry_price": entry,
                 "stop_loss": sl, "tp1": tp})
    trade = _trade("t-open", plan_id=plan["plan_id"], ticker=ticker, status="open")
    trade.update({"direction": direction, "entry": entry,
                  "stop_loss": sl, "take_profit": tp})
    return plan, trade


@pytest.fixture
def priced(monkeypatch):
    """Pin the live price. The real one is a network call, and the whole
    point of these fields is what they do WITH a price."""
    def _at(value, *, stale=False):
        import swingbot.core.marketdata.data as data
        monkeypatch.setattr(data, "prefetch_prices", lambda tickers: None)
        detail = None if value is None else data.PriceQuote(value, stale)
        monkeypatch.setattr(data, "get_current_price_detail", lambda t: detail)
    return _at


def test_open_trade_row_carries_the_status_bar_fields(seed, logged_in, priced):
    plan, trade = _open_pair()
    seed(plans=[plan], trades=[trade])
    priced(110.0)                      # between entry and target

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert 0.0 <= row["progress_pct"] <= 100.0
    assert 0.0 <= row["entry_pct"] <= 100.0
    assert row["progress_band"] in {"toward_stop", "neutral", "toward_target"}
    assert 0.6 <= row["blink_seconds"] <= 2.2
    assert isinstance(row["status_label"], str) and row["status_label"]


def test_status_fields_are_null_without_a_live_price(seed, logged_in, priced):
    plan, trade = _open_pair()
    seed(plans=[plan], trades=[trade])
    priced(None)                       # the network is down; the list must still render

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert row["progress_pct"] is None
    assert row["progress_band"] is None
    assert row["blink_seconds"] is None
    # The label always exists -- it is what the degraded cell shows.
    assert row["status_label"]


def test_current_price_stale_flag_is_false_for_a_live_tick(seed, logged_in, priced):
    plan, trade = _open_pair()
    seed(plans=[plan], trades=[trade])
    priced(110.0)

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert row["current_price"] == 110.0
    assert row["current_price_stale"] is False


def test_current_price_stale_flag_is_true_for_a_fallback_price(seed, logged_in, priced):
    """The MRNA incident (2026-09-18): a fast_info fallback echoed
    yesterday's close during premarket while the live trading engine
    (which always calls with allow_stale=False and never sees this branch)
    correctly kept the position open. The dashboard must say the price is
    not a live tick instead of rendering it with full confidence."""
    plan, trade = _open_pair(entry=162.18, sl=158.93, tp=170.31)
    seed(plans=[plan], trades=[trade])
    priced(158.07, stale=True)                # below the stop, but a fallback quote

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert row["current_price"] == 158.07
    assert row["current_price_stale"] is True


def test_current_price_stale_flag_is_false_without_a_live_price(seed, logged_in, priced):
    plan, trade = _open_pair()
    seed(plans=[plan], trades=[trade])
    priced(None)

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert row["current_price"] is None
    assert row["current_price_stale"] is False


def test_a_short_reaching_its_target_reads_100_not_0(seed, logged_in, priced):
    """Direction handling is the one thing a naive implementation gets wrong:
    for a short the target is BELOW entry, so a falling price is progress."""
    plan, trade = _open_pair(direction="bearish", entry=100.0, sl=110.0, tp=80.0)
    seed(plans=[plan], trades=[trade])
    priced(81.0)                       # all but at the target

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]

    assert row["progress_pct"] > 95.0
    assert row["progress_band"] == "toward_target"


def test_a_terminal_row_has_no_position_only_a_label(seed, logged_in):
    """A cancelled plan never opened; there is no position to place on a bar.
    The label still has to say something, because the cell still renders."""
    seed(plans=[_plan("44444444-4444-4444-8444-444444444444", status="CANCELLED")])

    row = logged_in.get("/api/v1/trades?status=CANCELLED").get_json()["items"][0]

    assert row["progress_pct"] is None
    assert row["entry_pct"] is None
    assert row["blink_seconds"] is None
    assert row["status_label"] == "CANCELLED"


# --- SR16: sorting by status means sorting by progress --------------------

def test_status_sort_orders_by_progress_not_alphabetically(seed, logged_in, priced):
    """Alphabetical status is meaningless to a trader; how close a position is
    to its target is what the column draws."""
    near, near_t = _open_pair(ticker="NEAR")
    far, far_t = _open_pair(ticker="FAR")
    far["plan_id"] = far_t["plan_id"] = "33333333-3333-4333-8333-333333333333"
    seed(plans=[near, far], trades=[near_t, far_t])
    priced(118.0)                      # same price; both progress equally

    body = logged_in.get("/api/v1/trades?sort=status").get_json()
    assert body["total"] == 2
    # Both priced, so both carry progress -- the point is that neither is
    # dropped and the sort does not 400.
    assert all(r["progress_pct"] is not None for r in body["items"])


@pytest.mark.parametrize("direction", ["status", "-status"])
def test_rows_without_progress_sort_last_in_both_directions(seed, logged_in, priced,
                                                            direction):
    """`reverse=True` on a plain key flips the is-None flag too, floating every
    priceless row to the TOP on descending -- a user asking for "closest to
    target" would get a screen of rows with no price."""
    live, live_t = _open_pair(ticker="LIVE")
    seed(plans=[live, _plan("44444444-4444-4444-8444-444444444444",
                            ticker="DEAD", status="CANCELLED")],
         trades=[live_t])
    priced(110.0)

    items = logged_in.get(f"/api/v1/trades?sort={direction}").get_json()["items"]

    assert items[-1]["progress_pct"] is None, "a row with no progress must sort last"
    assert items[0]["progress_pct"] is not None


# --- reported bug: a PARTIAL row showed the ORIGINAL TP1/stop, not the
# runner's real numbers, and no live P&L at all while still open ----------

def test_partial_plan_shows_the_runner_target_and_stop(seed, logged_in):
    """TP1 already banked -- the position this row now represents is the
    runner, so "the plan" has to mean working_stop/TP2, not the original
    entry stop/TP1 that already happened."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"stop_loss": 95.0, "tp1": 110.0, "tp2": 130.0, "working_stop": 101.0,
                "legs_realized": [{"fraction": 0.5, "exit_price": 110.0,
                                   "r": 1.8, "reason": "tp1"}]})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    seed(plans=[plan], trades=[trade])

    # v79: this plan expands to a realized TP1-leg row plus the open runner
    # remainder -- these assertions are about the runner.
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    row = next(r for r in items if r["status"] == "PARTIAL")
    assert row["target"] == 130.0      # tp2, not tp1
    assert row["stop_loss"] == 101.0   # working_stop, not the original stop
    assert row["target2"] == 130.0
    assert row["banked_fraction"] == 0.5
    assert row["banked_exit_price"] == 110.0
    assert row["banked_r"] == 1.8


def test_partial_plan_with_no_legs_realized_has_null_banked_fields(seed, logged_in):
    """A PARTIAL plan predating legs_realized (or a race where the field
    hasn't been written yet) shows nothing rather than a wrong leg."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"stop_loss": 95.0, "tp1": 110.0, "tp2": 130.0, "working_stop": 101.0,
                "legs_realized": []})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    seed(plans=[plan], trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["banked_fraction"] is None
    assert row["banked_exit_price"] is None
    assert row["banked_r"] is None


def test_partial_plan_falls_back_when_the_runner_fields_are_unset(seed, logged_in):
    """v73: TP1 is banked; without TP2 the runner has no current target."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"stop_loss": 95.0, "tp1": 110.0, "tp2": None, "working_stop": None})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    seed(plans=[plan], trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["target"] is None
    assert row["target_is_banked_tp1"] is True
    assert row["stop_loss"] == pytest.approx(107.0)


def _trailing_short(best=52.0):
    """RKLB-shaped runner: a short, TP1 banked, no TP2, stop trailing down."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"direction": "bearish", "entry_price": 60.67, "stop_loss": 61.85,
                 "tp1": 58.33, "tp2": None, "working_stop": 59.0,
                 "runner_high_close": best,
                 "legs_realized": [{"fraction": 0.5, "exit_price": 54.0,
                                    "r": 5.6, "reason": "tp1"}]})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade.update({"direction": "bearish", "entry": 60.67})
    return plan, trade


def _runner_row(client):
    """The open runner row -- the plan also expands into a realized TP1 leg row."""
    items = client.get("/api/v1/trades").get_json()["items"]
    return next(r for r in items if r["status"] == "PARTIAL")


def test_trailing_runner_bar_spans_the_stop_to_the_best_price(seed, logged_in, priced):
    """No TP2, so the bar's 100% end is the best price since TP1: 0% = at the
    trailing stop (about to be stopped out), 100% = at the best price."""
    plan, trade = _trailing_short(best=52.0)
    seed(plans=[plan], trades=[trade])
    priced(55.5)                       # stop 59.0 .. best 52.0 -> halfway

    row = _runner_row(logged_in)

    assert row["bar_kind"] == "trailing"
    assert row["progress_pct"] == pytest.approx(50.0)
    assert row["progress_band"] == "neutral"
    assert row["runner_best"] == 52.0
    # P&L vs the 60.67 short fill at the bar's two ends.
    assert row["stop_pnl_pct"] == pytest.approx(2.75, abs=0.01)
    assert row["best_pnl_pct"] == pytest.approx(14.29, abs=0.01)
    assert 0.6 <= row["blink_seconds"] <= 2.2


def test_trailing_runner_at_a_new_low_is_full_and_near_stop_is_empty(seed, logged_in, priced):
    plan, trade = _trailing_short(best=52.0)
    seed(plans=[plan], trades=[trade])
    priced(51.0)                       # past the recorded best: clamps to 100
    assert _runner_row(logged_in)["progress_pct"] == 100.0
    priced(58.9)                       # a hair under the stop
    row = _runner_row(logged_in)
    assert row["progress_pct"] < 5.0
    assert row["progress_band"] == "toward_stop"


def test_trailing_runner_without_a_best_price_keeps_the_plain_chip(seed, logged_in, priced):
    plan, trade = _trailing_short(best=None)
    seed(plans=[plan], trades=[trade])
    priced(55.5)

    row = _runner_row(logged_in)
    assert row["progress_pct"] is None
    assert row["status_label"] == "PARTIAL"


def test_trailing_runner_keeps_its_percentages_when_the_price_feed_is_down(seed, logged_in, priced):
    """v177: the Plan cell's line 2 must survive a dead feed -- the bar falls
    back to its chip, the two percentages do not."""
    plan, trade = _trailing_short(best=52.0)
    seed(plans=[plan], trades=[trade])
    priced(None)

    row = _runner_row(logged_in)
    assert row["progress_pct"] is None
    assert row["tp1"] == 58.33
    assert row["stop_pnl_pct"] == pytest.approx(2.75, abs=0.01)
    assert row["best_pnl_pct"] == pytest.approx(14.29, abs=0.01)


def test_trailing_runner_without_a_best_price_measures_from_the_tp1_fill(seed, logged_in, priced):
    plan, trade = _trailing_short(best=None)
    seed(plans=[plan], trades=[trade])
    priced(55.5)

    row = _runner_row(logged_in)
    assert row["progress_pct"] is None                 # the bar still needs a best price
    assert row["best_pnl_pct"] == pytest.approx(10.99, abs=0.01)   # the 54.0 TP1 fill
    assert row["stop_pnl_pct"] == pytest.approx(2.75, abs=0.01)


def test_active_plan_is_unaffected_by_the_partial_fields(seed, logged_in):
    """Only PARTIAL gets the runner substitution -- an ACTIVE plan hasn't hit
    TP1 yet, so its stop/target really are the original entry stop/TP1."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="ACTIVE")
    plan.update({"stop_loss": 95.0, "tp1": 110.0, "tp2": 130.0, "working_stop": 101.0})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    seed(plans=[plan], trades=[trade])

    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["target"] == 110.0
    assert row["stop_loss"] == 101.0
    assert row["banked_fraction"] is None


# --- reported bug: no live P&L at all while a position is still open -----

def test_active_trade_gets_live_unrealized_pnl(seed, logged_in, priced):
    plan, trade = _open_pair(entry=100.0, sl=90.0, tp=120.0)
    seed(plans=[plan], trades=[trade])
    priced(110.0)

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]
    assert row["pnl_pct"] == 10.0                    # (110-100)/100 * 100
    assert row["r_multiple"] == 1.0                   # (110-100)/(100-90)
    assert row["realized_pnl_amount"] is not None


def test_partial_runner_row_prices_only_the_remaining_shares(seed, logged_in, priced):
    """A PARTIAL plan is two rows since v79: the banked TP1 leg as its own
    CLOSED row, and this runner row for what is still open. The runner's $
    figure must cover only the shares still held -- blending the TP1 leg's
    banked dollars in too counted that profit twice, once on each row. The
    % stays a simple live-price comparison, like the leg row's own %."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"entry_price": 100.0, "direction": "bullish", "stop_loss": 90.0,
                "tp1": 110.0, "tp2": 130.0, "working_stop": 100.0,
                "legs_realized": [{"fraction": 0.5, "exit_price": 110.0,
                                    "r": 1.0, "reason": "tp1"}]})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade.update({"entry": 100.0, "direction": "bullish", "shares": 10})
    seed(plans=[plan], trades=[trade])
    priced(120.0)                      # runner still short of tp2

    items = logged_in.get("/api/v1/trades").get_json()["items"]
    runner = next(r for r in items if r["status"] == "PARTIAL")
    leg = next(r for r in items if r["status"] == "CLOSED")
    # % stays simple/live-price-only: (120-100)/100 * 100
    assert runner["pnl_pct"] == 20.0
    # $ is the 5 remaining shares only -- NOT 10 sh * (120-100), and NOT
    # plus the TP1 leg's 5 sh * (110-100), which the leg row already shows.
    assert runner["realized_pnl_amount"] == 5 * (120.0 - 100.0)
    assert leg["realized_pnl_amount"] == 5 * (110.0 - 100.0)


def test_unrealized_pnl_uses_the_original_stop_not_the_working_stop(seed, logged_in, priced):
    """r_multiple measures progress against what was originally risked --
    using the tightened working_stop instead would inflate every PARTIAL
    row's R the moment the stop moved to break-even."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan.update({"entry_price": 100.0, "direction": "bullish", "stop_loss": 90.0,
                "tp1": 110.0, "tp2": 130.0, "working_stop": 100.0})
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    trade.update({"entry": 100.0, "direction": "bullish", "stop_loss": 90.0})
    seed(plans=[plan], trades=[trade])
    priced(120.0)

    row = logged_in.get("/api/v1/trades?status=open").get_json()["items"][0]
    assert row["r_multiple"] == 2.0    # (120-100) / (100-90), not / (100-100)


def test_a_closed_row_keeps_its_terminal_pnl_not_a_live_one(seed, logged_in, priced):
    """A CLOSED/CANCELLED row must not be overwritten by the live-price path
    -- it already has the real, terminal number from dash.closed_pnl."""
    trade = _trade("aaaaaaaaaaaaaaaa", status="win")
    seed(trades=[trade])
    priced(999.0)                      # must never be consulted for this row

    row = logged_in.get("/api/v1/trades?status=CLOSED").get_json()["items"][0]
    assert row["pnl_pct"] == round((108.0 - 101.0) / 101.0 * 100, 2)


def test_no_internal_bookkeeping_fields_leak_onto_the_wire(seed, logged_in, priced):
    """No transient bookkeeping key (`_display_shares`) reaches the wire,
    and `risk_stop` -- transient as `_risk_stop` until v166 -- is now a
    declared field: the contract check below fails loudly on any
    undeclared or missing key."""
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan["legs_realized"] = [{"fraction": 0.5, "exit_price": 110.0, "r": 1.0,
                              "reason": "tp1"}]
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    seed(plans=[plan], trades=[trade])
    priced(115.0)

    body = logged_in.get("/api/v1/trades").get_json()
    assert_collection(body, TRADE_ROW, envelope={"prices_as_of": (str, type(None)), "market_meta": dict})


# --- v166: risk_stop, the plan's original stop -----------------------------

def _partial_pair(working_stop=104.0):
    plan = _plan("11111111-1111-4111-8111-111111111111", status="PARTIAL")
    plan["working_stop"] = working_stop
    plan["legs_realized"] = [{"fraction": 0.5, "exit_price": 110.0, "r": 1.5,
                              "reason": "tp1"}]
    trade = _trade("aaaaaaaaaaaaaaaa", plan_id=plan["plan_id"], status="open")
    return plan, trade


def test_partial_rows_publish_the_original_stop_as_risk_stop(seed, logged_in, priced):
    """On PARTIAL the row's `stop_loss` is the working stop; `risk_stop`
    is the plan's original stop (95.0), on the runner row and every leg row."""
    plan, trade = _partial_pair()
    seed(plans=[plan], trades=[trade])
    priced(115.0)

    items = logged_in.get("/api/v1/trades").get_json()["items"]
    assert items, "the PARTIAL plan produced no rows"
    assert {row["risk_stop"] for row in items} == {95.0}
    runner = next(r for r in items if r["status"] == "PARTIAL")
    assert runner["stop_loss"] != 95.0


def test_partial_r_multiple_is_still_measured_against_the_original_stop(
        seed, logged_in, priced):
    """Live R on a PARTIAL is the blended trade R; its open part is still measured against the original stop."""
    plan, trade = _partial_pair()
    seed(plans=[plan], trades=[trade])
    priced(115.0)

    items = logged_in.get("/api/v1/trades").get_json()["items"]
    runner = next(r for r in items if r["status"] == "PARTIAL")
    # v189 B3: the trade's blended R. Banked 0.5 x 1.5 = 0.75, plus the open
    # half's live move against the ORIGINAL risk: 0.5 x (115 - 101) / (101 - 95).
    assert runner["r_multiple"] == pytest.approx(0.75 + 0.5 * (115.0 - 101.0) / 6.0, abs=0.01)


def test_trade_detail_row_carries_risk_stop(seed, logged_in, priced):
    plan, trade = _partial_pair()
    seed(plans=[plan], trades=[trade])
    priced(115.0)

    body = logged_in.get(f"/api/v1/trades/{plan['plan_id']}").get_json()
    assert body["risk_stop"] == 95.0
    assert body["stop_loss"] != 95.0


def test_legacy_row_risk_stop_is_its_own_stop(seed, logged_in):
    seed(trades=[_trade("cccccccccccccccc", plan_id=None)])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["risk_stop"] == row["stop_loss"] == 95.0


def test_pending_plan_row_carries_its_planned_stop(seed, logged_in):
    seed(plans=[_plan("22222222-2222-4222-8222-222222222222", status="PENDING")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["risk_stop"] == 95.0


# --- range filters: opened_from / opened_to --------------------------------


def test_opened_from_is_inclusive(seed, logged_in):
    t1 = _trade("aaaaaaaaaaaaaaaa", plan_id=None, ticker="AAPL", status="open")
    t2 = _trade("bbbbbbbbbbbbbbbb", plan_id=None, ticker="MSFT", status="open")
    t1["opened_at"] = "2026-04-01T14:00:00Z"
    t2["opened_at"] = "2026-03-31T14:00:00Z"
    seed(trades=[t1, t2])
    body = logged_in.get("/api/v1/trades?opened_from=2026-04-01").get_json()
    assert [r["ticker"] for r in body["items"]] == ["AAPL"]


def test_opened_to_is_inclusive(seed, logged_in):
    t1 = _trade("aaaaaaaaaaaaaaaa", plan_id=None, ticker="AAPL", status="open")
    t2 = _trade("bbbbbbbbbbbbbbbb", plan_id=None, ticker="MSFT", status="open")
    t1["opened_at"] = "2026-04-28T23:30:00Z"
    t2["opened_at"] = "2026-04-29T00:30:00Z"
    seed(trades=[t1, t2])
    body = logged_in.get("/api/v1/trades?opened_to=2026-04-28").get_json()
    assert [r["ticker"] for r in body["items"]] == ["AAPL"]


def test_range_narrows_the_total_not_just_the_page(seed, logged_in):
    trades = []
    for i in range(1, 21):
        t = _trade(f"t{i:016d}", plan_id=None, ticker=f"T{i}", status="open")
        t["opened_at"] = f"2026-04-{i:02d}T14:00:00Z"
        trades.append(t)
    seed(trades=trades)
    body = logged_in.get("/api/v1/trades?opened_from=2026-04-05&opened_to=2026-04-09").get_json()
    assert body["total"] == 5


def test_an_inverted_range_matches_nothing_rather_than_erroring(seed, logged_in):
    t = _trade("aaaaaaaaaaaaaaaa", plan_id=None, ticker="AAPL", status="open")
    t["opened_at"] = "2026-04-10T14:00:00Z"
    seed(trades=[t])
    resp = logged_in.get("/api/v1/trades?opened_from=2026-04-20&opened_to=2026-04-10")
    assert resp.status_code == 200
    assert resp.get_json()["total"] == 0


def test_a_malformed_date_is_a_bad_request(seed, logged_in):
    t = _trade("aaaaaaaaaaaaaaaa", plan_id=None, ticker="AAPL", status="open")
    seed(trades=[t])
    assert logged_in.get("/api/v1/trades?opened_from=last-tuesday").status_code == 400


def test_an_open_ended_range_works_from_either_side(seed, logged_in):
    t1 = _trade("aaaaaaaaaaaaaaaa", plan_id=None, ticker="AAPL", status="open")
    t2 = _trade("bbbbbbbbbbbbbbbb", plan_id=None, ticker="MSFT", status="open")
    t1["opened_at"] = "2026-04-01T14:00:00Z"
    t2["opened_at"] = "2026-05-01T14:00:00Z"
    seed(trades=[t1, t2])
    assert logged_in.get("/api/v1/trades?opened_from=2026-04-15").get_json()["total"] == 1
    assert logged_in.get("/api/v1/trades?opened_to=2026-04-15").get_json()["total"] == 1


# --- v181: closed_from / closed_to (the Closed tab under a range scope) -----
# The Dashboard's range presets and its hand-dragged Range send a `[from, to)`
# window instead of `today`. The rule is `today`'s with the window in place of
# the Berlin day: a row that has not closed yet stays in however old it is,
# and a CLOSED/CANCELLED row counts only when its terminal time is in the
# window -- the same `closed_in_window` `/dashboard?mode=range` counts with,
# so the KPI cards and the table under them cannot disagree.

CLOSED_FROM = "2026-01-05T05:00:00+00:00"   # 00:00 New York, Mon 5 Jan
CLOSED_TO = "2026-01-06T05:00:00+00:00"     # 00:00 New York, Tue 6 Jan
_INSIDE = "2026-01-05T15:00:00+00:00"
_AFTER = "2026-01-07T15:00:00+00:00"


def _windowed(client, *, start=CLOSED_FROM, end=CLOSED_TO, **extra):
    # query_string, never an f-string URL: "+00:00" in a URL decodes to a
    # space and the bound turns naive (a 400).
    return client.get("/api/v1/trades",
                      query_string={"closed_from": start, "closed_to": end, **extra})


def _closed_plan(plan_id, trade_id, closed_at, *, status="win"):
    plan = _plan(plan_id, status="CLOSED")
    trade = _trade(trade_id, plan_id=plan_id, status=status)
    trade["closed_at"] = closed_at
    return plan, trade


def test_closed_window_counts_a_close_at_from_and_drops_one_at_to(seed, logged_in):
    at_from = _closed_plan("11111111-1111-4111-8111-111111111111", "a" * 16, CLOSED_FROM)
    inside = _closed_plan("22222222-2222-4222-8222-222222222222", "b" * 16, _INSIDE)
    at_to = _closed_plan("33333333-3333-4333-8333-333333333333", "c" * 16, CLOSED_TO)
    seed(plans=[at_from[0], inside[0], at_to[0]], trades=[at_from[1], inside[1], at_to[1]])

    items = _windowed(logged_in, status="CLOSED").get_json()["items"]
    assert sorted(r["id"] for r in items) == [at_from[0]["plan_id"], inside[0]["plan_id"]]


@pytest.mark.parametrize("status", ["PENDING", "ACTIVE", "PARTIAL"])
def test_closed_window_keeps_a_still_open_plan_no_matter_how_old(seed, logged_in, status):
    plan = _plan("11111111-1111-4111-8111-111111111111", status=status)
    plan["created_at"] = _OLD_ISO
    seed(plans=[plan])

    items = _windowed(logged_in, status=status).get_json()["items"]
    assert [r["id"] for r in items] == [plan["plan_id"]]


def test_closed_window_scopes_a_cancelled_plan_by_its_status_history(seed, logged_in):
    inside = _plan("11111111-1111-4111-8111-111111111111", status="CANCELLED")
    inside["status_history"] = [{"status": "CANCELLED", "reason": "expired", "at": _INSIDE}]
    after = _plan("22222222-2222-4222-8222-222222222222", status="CANCELLED")
    after["status_history"] = [{"status": "CANCELLED", "reason": "expired", "at": _AFTER}]
    seed(plans=[inside, after])

    items = _windowed(logged_in, status="CANCELLED").get_json()["items"]
    assert [r["id"] for r in items] == [inside["plan_id"]]


def test_closed_window_scopes_a_legacy_trade_by_when_it_closed(seed, logged_in):
    inside = _trade("aaaaaaaaaaaaaaaa", status="win")
    inside["opened_at"] = _OLD_ISO
    inside["closed_at"] = _INSIDE
    after = _trade("bbbbbbbbbbbbbbbb", status="loss")
    after["closed_at"] = _AFTER
    seed(trades=[inside, after])

    items = _windowed(logged_in, status="CLOSED").get_json()["items"]
    assert [r["id"] for r in items] == ["aaaaaaaaaaaaaaaa"]


def test_closed_window_compares_instants_not_wall_clocks(seed, logged_in):
    """00:30 New York on 5 Jan is 05:30Z -- inside, whatever offset it is written in."""
    plan, trade = _closed_plan("11111111-1111-4111-8111-111111111111", "a" * 16,
                               "2026-01-05T00:30:00-05:00")
    seed(plans=[plan], trades=[trade])
    assert _windowed(logged_in, status="CLOSED").get_json()["total"] == 1


@pytest.mark.parametrize("query, named", [
    ({"closed_from": CLOSED_FROM}, "closed_to"),
    ({"closed_to": CLOSED_TO}, "closed_from"),
    ({"closed_from": "2026-01-05T05:00:00", "closed_to": CLOSED_TO}, "closed_from"),
    ({"closed_from": "last-tuesday", "closed_to": CLOSED_TO}, "closed_from"),
    ({"closed_from": CLOSED_TO, "closed_to": CLOSED_FROM}, "closed_from"),
])
def test_a_bad_closed_window_is_a_400_naming_the_parameter(seed, logged_in, query, named):
    seed()
    resp = logged_in.get("/api/v1/trades", query_string=query)
    assert_error(resp, "invalid", 400)
    assert named in resp.get_json()["error"]["message"]


def test_no_closed_window_leaves_the_list_unfiltered(seed, logged_in):
    old = _closed_plan("11111111-1111-4111-8111-111111111111", "a" * 16, _OLD_ISO)
    seed(plans=[old[0]], trades=[old[1]])
    assert logged_in.get("/api/v1/trades?status=CLOSED").get_json()["total"] == 1


def test_the_closed_tab_agrees_with_the_dashboard_over_one_window(seed, logged_in):
    """Spec § 6 / Testing: the Closed tab filter agrees with the KPIs. The
    dashboard's lifecycle strip and realised count, and this endpoint's
    CLOSED/CANCELLED totals, all over the same `[from, to)` window."""
    closes = [
        _closed_plan("11111111-1111-4111-8111-111111111111", "a" * 16, CLOSED_FROM),
        _closed_plan("22222222-2222-4222-8222-222222222222", "b" * 16, _INSIDE, status="loss"),
        _closed_plan("33333333-3333-4333-8333-333333333333", "c" * 16, CLOSED_TO),
        _closed_plan("44444444-4444-4444-8444-444444444444", "d" * 16, _OLD_ISO),
    ]
    cancelled = _plan("55555555-5555-4555-8555-555555555555", status="CANCELLED")
    cancelled["status_history"] = [{"status": "CANCELLED", "reason": "expired", "at": _INSIDE}]
    still_open = _plan("66666666-6666-4666-8666-666666666666", status="PENDING")
    seed(plans=[p for p, _ in closes] + [cancelled, still_open],
         trades=[t for _, t in closes])

    dashboard = logged_in.get("/api/v1/dashboard", query_string={
        "mode": "range", "from": CLOSED_FROM, "to": CLOSED_TO}).get_json()
    closed_total = _windowed(logged_in, status="CLOSED").get_json()["total"]
    cancelled_total = _windowed(logged_in, status="CANCELLED").get_json()["total"]

    assert closed_total == 2
    assert dashboard["lifecycle"]["CLOSED"] == closed_total
    assert dashboard["lifecycle"]["CANCELLED"] == cancelled_total == 1
    assert dashboard["realized"]["n"] == closed_total


def test_in_closed_scope_keeps_open_rows_and_windows_terminal_ones():
    from datetime import datetime, timezone

    from swingbot.admin.api_v1.closed_window import ClosedWindow
    from swingbot.admin.api_v1.trades import _in_closed_scope

    window = ClosedWindow(datetime(2026, 1, 5, 5, tzinfo=timezone.utc),
                          datetime(2026, 1, 6, 5, tzinfo=timezone.utc))
    assert _in_closed_scope("ACTIVE", None, window)
    assert _in_closed_scope("PENDING", _OLD_ISO, window)
    assert _in_closed_scope("CLOSED", _INSIDE, window)
    assert not _in_closed_scope("CLOSED", _AFTER, window)
    assert not _in_closed_scope("CANCELLED", None, window)


# ------------------------------------------------- v217 _noted_ids is memoised

def _count_journal_reads(monkeypatch):
    from swingbot.core.analytics.journal import JournalStore
    calls = []

    def fake(self, *args, **kwargs):
        calls.append(1)
        return [{"trade_id": "t1", "note": "x"}, {"trade_id": "t2", "note": ""}]

    monkeypatch.setattr(JournalStore, "entries", fake)
    return calls


def test_noted_ids_reads_the_journal_once_inside_a_read_scope(monkeypatch):
    from swingbot.admin.api_v1.trades import _noted_ids
    from swingbot.core.infra import read_memo
    calls = _count_journal_reads(monkeypatch)
    with read_memo.scope():
        assert _noted_ids() == {"t1"}
        assert _noted_ids() == {"t1"}
    assert len(calls) == 1


def test_noted_ids_reads_the_journal_every_time_outside_a_scope(monkeypatch):
    from swingbot.admin.api_v1.trades import _noted_ids
    calls = _count_journal_reads(monkeypatch)
    assert _noted_ids() == {"t1"}
    assert _noted_ids() == {"t1"}
    assert len(calls) == 2


# --- v253 V253-2: close_reason ---------------------------------------------

from swingbot.admin.api_v1.trades import _close_reason  # noqa: E402


def _hist(*reasons_by_status):
    return [{"status": s, "reason": r, "at": "2026-08-04T15:00:00+00:00"}
            for s, r in reasons_by_status]


@pytest.mark.parametrize("status, history, expected", [
    ("CLOSED", _hist(("ACTIVE", "trigger"), ("CLOSED", "loss")), "loss"),
    ("CLOSED", _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial"),
                     ("CLOSED", "tp1_runner_tp2")), "tp1_runner_tp2"),
    ("CLOSED", _hist(("CLOSED", "manual")), "manual"),
    ("CANCELLED", _hist(("CANCELLED", "expired")), "expired"),
    ("CANCELLED", _hist(("CANCELLED", "gap_through_stop")), "gap_through_stop"),
    ("CLOSED", [], None),                                   # no history at all
    ("CLOSED", None, None),                                 # history key null
    ("CLOSED", [{"status": "CLOSED", "at": "x"}], None),    # entry without a reason
    ("PENDING", [], None),
    ("ACTIVE", _hist(("ACTIVE", "trigger")), None),
    ("PARTIAL", _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial")), None),
])
def test_close_reason_is_the_last_reason_on_a_terminal_plan_only(status, history, expected):
    assert _close_reason({"status": status, "status_history": history}) == expected


def test_close_reason_of_a_plan_without_a_history_key_is_none():
    assert _close_reason({"status": "CLOSED"}) is None


def test_a_stopped_plan_row_carries_its_close_reason(seed, logged_in):
    pid = "44444444-4444-4444-8444-444444444444"
    plan = _plan(pid, status="CLOSED")
    plan["status_history"] = _hist(("ACTIVE", "trigger"), ("CLOSED", "loss"))
    seed(plans=[plan], trades=[_trade("cccccccccccccccc", plan_id=pid, status="loss")])
    body = logged_in.get("/api/v1/trades").get_json()
    assert_collection(body, TRADE_ROW, envelope={"prices_as_of": (str, type(None)), "market_meta": dict})
    assert body["items"][0]["close_reason"] == "loss"


def test_an_expired_plan_row_carries_expired(seed, logged_in):
    plan = _plan("55555555-5555-4555-8555-555555555555", status="CANCELLED")
    plan["status_history"] = _hist(("CANCELLED", "expired"))
    seed(plans=[plan])
    row = logged_in.get("/api/v1/trades?status=CANCELLED").get_json()["items"][0]
    assert row["close_reason"] == "expired"


def test_open_and_pending_rows_have_no_close_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    active = "66666666-6666-4666-8666-666666666666"
    seed(plans=[_plan("77777777-7777-4777-8777-777777777777"), _plan(active, status="ACTIVE")],
         trades=[_trade("dddddddddddddddd", plan_id=active)])
    items = logged_in.get("/api/v1/trades").get_json()["items"]
    assert sorted(r["status"] for r in items) == ["ACTIVE", "PENDING"]
    assert [r["close_reason"] for r in items] == [None, None]


def test_a_legacy_row_has_no_close_reason(seed, logged_in):
    seed(trades=[_trade("eeeeeeeeeeeeeeee", status="loss")])
    row = logged_in.get("/api/v1/trades").get_json()["items"][0]
    assert row["origin"] == "legacy" and row["close_reason"] is None


def test_every_leg_row_of_a_split_plan_carries_the_plans_close_reason(seed, logged_in, monkeypatch):
    monkeypatch.setattr("swingbot.admin.api_v1.trades._attach_current_prices", lambda rows: None)
    pid = "88888888-8888-4888-8888-888888888888"
    plan = _two_leg_plan(pid, second_leg={"reason": "tp1_runner_be"})
    plan["status_history"] = _hist(("ACTIVE", "trigger"), ("PARTIAL", "tp1_partial"),
                                   ("CLOSED", "tp1_runner_be"))
    seed(plans=[plan], trades=[_trade("ffffffffffffffff", plan_id=pid, status="win")])
    legs = _leg_rows(logged_in, pid)
    assert [(r["leg_index"], r["leg_total"]) for r in legs] == [(0, 2), (1, 2)]
    assert {r["close_reason"] for r in legs} == {"tp1_runner_be"}
