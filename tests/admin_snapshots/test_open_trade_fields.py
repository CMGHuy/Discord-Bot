"""v250 V250-11b: the open_trades fingerprint holds every open-trade field performance_body reads.

Perturb every other field of each open trade, and add each field a requote writes: the
body never moves. The pattern is test_prebuilt_switch's filled-plans perturbation test."""
import copy
import datetime as dt

import pytest

from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import page_bodies
from swingbot.core.analytics.scope import BookScope
from swingbot.core.planning import account
from swingbot.core.tracking.performance import TradeLog
from tests.admin_snapshots.golden_book import _closed_trades, _open_trades

#: TradeLog's name for a renamed trades column (performance._json_record).
API = {"trade_id": "id"}
#: What the scan, the trade monitor, the admin chart and the follow button write on an open
#: trade without opening, closing, filling or banking it (core/tracking/performance.py).
REQUOTE_FIELDS = {"near_close_alerted": True, "near_tp_since": "2026-10-28T20:00:00+00:00",
                  "near_tp_snapshots": [["2026-10-28T20:00:00+00:00", 101.0]], "taken_by": [1],
                  "trendline_fit": {"slope": 0.1}}
#: A banked leg without its own r: _leg_status falls back on entry and direction.
LEG = {"fraction": 0.5, "exit_price": 110.0, "closed_at": "2026-10-20T15:00:00+00:00"}
SCOPES = (BookScope(), BookScope(ledger="weak"),
          BookScope(start="2026-10-01", end="2026-11-02", ledger="both"))


def _book() -> list[dict]:
    opened = _open_trades()
    opened[0]["legs"] = [dict(LEG)]
    opened[1]["confidence_level"] = 5
    opened[2]["ledger"] = "weak"
    return opened + _closed_trades()


@pytest.fixture
def held(monkeypatch):
    holder: dict = {}
    monkeypatch.setattr(TradeLog, "_all", lambda self: copy.deepcopy(holder["rows"]))
    monkeypatch.setattr(page_bodies, "to_account_currency", lambda rows: [dict(r) for r in rows])
    monkeypatch.setattr(account, "load_account_config", lambda: {"base_balance": 10000.0})
    return holder


def _bodies(holder: dict, rows: list[dict]) -> list[dict]:
    holder["rows"] = rows
    return [page_bodies.performance_body(scope, all_raw=copy.deepcopy(rows)) for scope in SCOPES]


def _bump(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, list):
        return [*value, None]
    if isinstance(value, dict):
        return {**value, "~": 1}
    try:
        return (dt.datetime.fromisoformat(value) + dt.timedelta(days=1)).isoformat()
    except ValueError:
        return f"{value}~"


def test_requote_fields_stay_outside_the_projection():
    assert not set(REQUOTE_FIELDS) & set(fp.OPEN_TRADE_FIELDS)
    assert list(fp.OPEN_TRADE_FIELDS) == sorted(fp.OPEN_TRADE_FIELDS)
    assert fp.FINGERPRINTS.index("open_trades") == fp.FINGERPRINTS.index("trades") + 1


def test_performance_reads_no_open_trade_field_outside_the_projection(held):
    rows = _book()
    want = _bodies(held, rows)
    keep = {API.get(name, name) for name in fp.OPEN_TRADE_FIELDS}
    for i, trade in enumerate(rows):
        if trade["status"] != "open":
            continue
        for key in sorted(set(trade) - keep) + sorted(REQUOTE_FIELDS):
            changed = copy.deepcopy(rows)
            changed[i][key] = _bump(trade[key]) if key in trade else REQUOTE_FIELDS[key]
            try:
                got = _bodies(held, changed)
            except Exception as exc:            # a crash means the field is read
                raise AssertionError(f"performance_body reads open {key!r}: {exc!r}") from exc
            assert got == want, f"performance_body reads open {key!r}; add it to OPEN_TRADE_FIELDS"


@pytest.mark.parametrize("field, value", [
    ("legs", [dict(LEG), dict(LEG)]), ("confidence_level", 4), ("entry", 111.0),
    ("direction", "bearish"), ("ledger", "weak"), ("origin", "next_session"),
])
def test_each_projected_field_does_move_the_body(held, field, value):
    assert field in fp.OPEN_TRADE_FIELDS
    rows = _book()
    want = _bodies(held, rows)
    rows[0][field] = value
    assert _bodies(held, rows) != want
