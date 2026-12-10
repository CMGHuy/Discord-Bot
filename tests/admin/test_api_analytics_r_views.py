"""v255 §3: GET /analytics/r-histogram and /analytics/daily-r through Flask."""
import pytest

from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_analytics import _closed_r
from tests.store_seed import seed_store

_LOGIN = {"username": "admin", "password": "admin"}
_HIST = "/api/v1/analytics/r-histogram"
_DAILY = "/api/v1/analytics/daily-r"
_HIST_KEYS = {"bins", "mean_r", "median_r", "mean_r_ex_top", "skipped_n", "as_of", "scope", "n"}
_DAILY_KEYS = {"days", "closing_days", "skipped_n", "as_of", "scope", "n"}


@pytest.fixture
def seed(admin_app, tmp_path):
    def _seed(trades=()):
        seed_store("trades", list(trades))
        seed_store("account", {"base_balance": 1000.0, "balance": 1150.0, "risk_pct": 1.0,
                               "max_position_pct": 20.0, "sizing_mode": "risk_pct",
                               "balance_history": []})
    return _seed


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


def _book():
    weak = _closed_r("d" * 16, closed_at="2026-04-02T18:00:00+00:00", r=-1.5)
    weak["ledger"] = "weak"
    return [
        _closed_r("a" * 16, closed_at="2026-04-01T16:00:00+00:00", r=3.0),
        _closed_r("b" * 16, closed_at="2026-04-02T16:00:00+00:00", r=-1.0),
        _closed_r("c" * 16, closed_at="2026-04-02T17:00:00+00:00", r=None),
        weak,
    ]


@pytest.mark.parametrize("url", [_HIST, _DAILY])
def test_both_routes_require_auth(client, url):
    assert client.get(url).status_code == 401


@pytest.mark.parametrize("url", [_HIST, _DAILY])
def test_an_unknown_parameter_is_rejected(logged_in, url):
    assert_error(logged_in.get(url + "?strat=RSI"), "invalid", 400)


def test_r_histogram_shape_default_ledger_and_skips(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_HIST).get_json()
    assert set(body) == _HIST_KEYS
    assert body["scope"]["ledger"] == "main"
    assert body["n"] == 2 and body["skipped_n"] == 1
    assert sum(b["n"] for b in body["bins"]) == 2 and len(body["bins"]) == 14
    assert body["mean_r"] == pytest.approx(1.0) and body["mean_r_ex_top"] == pytest.approx(-1.0)
    assert body["as_of"] == "2026-04-02"


def test_r_histogram_ledger_both_adds_the_weak_trade(seed, logged_in):
    """-1.5 sits in [-1.5, -1.0) (index 2): bins are lo-inclusive."""
    seed(trades=_book())
    body = logged_in.get(_HIST + "?ledger=both").get_json()
    assert body["n"] == 3
    assert body["bins"][2] == {"lo": -1.5, "hi": -1.0, "n": 1}
    assert body["scope"]["ledger"] == "both"


def test_an_empty_scope_is_200_with_no_bins(seed, logged_in):
    seed(trades=[])
    resp = logged_in.get(_HIST)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["bins"] == [] and body["n"] == 0 and body["mean_r"] is None


def test_daily_r_shape_sums_and_dates(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_DAILY).get_json()
    assert set(body) == _DAILY_KEYS
    assert [(d["date"], d["r"], d["n"]) for d in body["days"]] == [
        ("2026-04-01", 3.0, 1), ("2026-04-02", -1.0, 1)]
    assert body["closing_days"] == 2 and body["n"] == 2 and body["skipped_n"] == 1
    assert body["days"][0]["trades"][0]["trade_id"] == "a" * 16


def test_daily_r_honours_the_date_scope(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_DAILY + "?from=2026-04-02&to=2026-04-02").get_json()
    assert [d["date"] for d in body["days"]] == ["2026-04-02"]
    assert body["scope"]["from"] == "2026-04-02"


def test_daily_r_empty_scope(seed, logged_in):
    seed(trades=[])
    body = logged_in.get(_DAILY).get_json()
    assert body["days"] == [] and body["closing_days"] == 0 and body["as_of"] is None
