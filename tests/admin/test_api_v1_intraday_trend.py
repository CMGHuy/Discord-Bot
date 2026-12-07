"""v259 V259-17: GET /api/v1/market/intraday -- derived state, today's flips, today's holds."""
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.admin.api_v1 import iso
from swingbot.core.db.repositories import intraday_trend as intraday_repo
from tests.admin.api_v1_contract import NULLABLE_NUMBER, NULLABLE_STR, assert_error, assert_shape

D = date(2026, 12, 1)                                          # a Tuesday, EST (UTC-5)
NOW = datetime(2026, 12, 1, 19, 40, tzinfo=timezone.utc)       # 14:40 ET, in session
EMPTY_OFF = {"mode": "off", "session": None, "state": None, "flips": [], "holds": []}
SESSION = {"date": "2026-12-01", "open": "2026-12-01T14:30:00+00:00",
           "close": "2026-12-01T21:00:00+00:00", "early_close": False}


def _utc(hour, minute=0, day=D):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=timezone.utc)


def _flip(hour, minute, from_state, to_state, vwap=650.25):
    at = _utc(hour, minute)
    return {"session_date": D, "flipped_at": at, "from_state": from_state, "to_state": to_state,
            "spy_close": 651.0, "vwap": vwap, "ema_fast": 651.5, "ema_slow": 650.75,
            "computed_at": at, "doc": {}}


FLIPS = [_flip(15, 30, "NEUTRAL", "UP"), _flip(16, 15, "UP", "DOWN", vwap=None),
         _flip(19, 30, "DOWN", "UP")]


def _hold(hour, minute, ticker="AAPL", reason="intraday_trend_down", entry=142.10, stop=139.5,
          **over):
    at = _utc(hour, minute)
    row = {"session_date": D, "held_at": at, "ticker": ticker, "direction": "bullish",
           "strategy": "Confluence", "horizon": "4w", "reason": reason, "mode": "on",
           "sector": "Technology", "entry": entry, "stop": stop, "computed_at": at,
           "doc": {"_probe": "x"}}
    row.update(over)
    return row


class _Repo:
    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.calls = list(rows), fail, []

    def _read(self, day):
        self.calls.append(day)
        if self.fail:
            raise RuntimeError("db down")
        return list(self.rows)

    def flips_on(self, day, *, conn=None):
        return self._read(day)

    def holds_on(self, day, *, conn=None):
        return self._read(day)


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "shadow")


@pytest.fixture(autouse=True)
def _app_loaded(admin_app):
    """app.py's body runs first, so register() imports the endpoint module whole."""
    yield


def _api():
    # endpoint modules load after app.py's body (circular-import note in api_v1/__init__.py)
    from swingbot.admin.api_v1 import intraday_trend
    return intraday_trend


def _payload(flips=(), holds=(), now=NOW):
    return _api().intraday_payload(now=now, flips_repo=_Repo(flips), holds_repo=_Repo(holds))


@pytest.mark.parametrize("mode", ["off", "bogus", ""])
def test_off_or_an_unknown_mode_sends_the_empty_shape_and_reads_nothing(monkeypatch, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    flips, holds = _Repo(FLIPS), _Repo([_hold(16, 20)])
    assert _api().intraday_payload(now=NOW, flips_repo=flips, holds_repo=holds) == EMPTY_OFF
    assert flips.calls == [] and holds.calls == []


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_mode_is_reported(monkeypatch, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", mode)
    assert _payload()["mode"] == mode


def test_an_empty_session_is_neutral_with_no_flips_and_no_holds(shadow):
    assert _payload() == {"mode": "shadow", "session": SESSION,
                          "state": {"state": "NEUTRAL", "since": None}, "flips": [], "holds": []}


def test_today_is_the_new_york_date_of_now(shadow):
    flips, holds = _Repo(), _Repo()
    late = datetime(2026, 12, 2, 3, 0, tzinfo=timezone.utc)        # 22:00 ET on 12-01
    _api().intraday_payload(now=late, flips_repo=flips, holds_repo=holds)
    assert flips.calls == [D] and holds.calls == [D]


def test_the_state_is_the_last_flip_and_flips_are_wired_in_order(shadow):
    body = _payload(FLIPS)
    assert body["state"] == {"state": "UP", "since": "2026-12-01T19:30:00+00:00"}
    assert [(f["from_state"], f["to_state"]) for f in body["flips"]] == [
        ("NEUTRAL", "UP"), ("UP", "DOWN"), ("DOWN", "UP")]
    assert body["flips"][1] == {"flipped_at": iso(_utc(16, 15)), "from_state": "UP",
                                "to_state": "DOWN", "spy_close": 651.0, "vwap": None,
                                "ema_fast": 651.5, "ema_slow": 650.75}


@pytest.mark.parametrize("now", [datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),   # 09:00 ET
                                 datetime(2026, 12, 1, 21, 0, tzinfo=timezone.utc),   # 16:00 ET close
                                 datetime(2026, 12, 1, 23, 0, tzinfo=timezone.utc)])  # 18:00 ET
def test_outside_the_session_the_state_is_off_hours_even_with_flips(shadow, now):
    body = _payload(FLIPS, now=now)
    assert body["state"] == {"state": "OFF_HOURS", "since": None}
    assert body["session"] == SESSION and len(body["flips"]) == 3


def test_an_early_close_ends_at_13_00_et(shadow):
    now = datetime(2026, 11, 27, 18, 30, tzinfo=timezone.utc)      # day after Thanksgiving, 13:30 ET
    body = _payload(now=now)
    assert body["session"] == {"date": "2026-11-27", "open": "2026-11-27T14:30:00+00:00",
                               "close": "2026-11-27T18:00:00+00:00", "early_close": True}
    assert body["state"] == {"state": "OFF_HOURS", "since": None}


def test_a_non_session_day_has_no_session_and_is_off_hours(shadow):
    saturday = datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc)
    body = _payload(now=saturday)
    assert (body["session"], body["state"]) == (None, {"state": "OFF_HOURS", "since": None})


def test_holds_are_grouped_per_setup_with_the_first_release_after_the_first_hold(shadow):
    rows = [_hold(16, 20), _hold(16, 20, ticker="MSFT", direction="bearish",
                                 reason="intraday_trend_up", mode="shadow", sector=None,
                                 entry=410.0, stop=418.0),
            _hold(16, 35, entry=142.5, stop=139.9), _hold(19, 0, entry=142.8, stop=140.0),
            _hold(19, 35, reason="released", entry=143.2, stop=140.1),
            _hold(19, 50, reason="released", entry=144.0, stop=141.0)]
    holds = _payload(holds=rows)["holds"]
    assert [h["ticker"] for h in holds] == ["AAPL", "MSFT"]
    assert holds[0] == {"ticker": "AAPL", "direction": "bullish", "strategy": "Confluence",
                        "horizon": "4w", "sector": "Technology", "mode": "on",
                        "reason": "intraday_trend_down", "first_held_at": iso(_utc(16, 20)),
                        "last_held_at": iso(_utc(19, 0)), "first_entry": 142.1,
                        "first_stop": 139.5, "released_at": iso(_utc(19, 35)),
                        "released_entry": 143.2}
    assert holds[1]["sector"] is None and holds[1]["mode"] == "shadow"
    assert (holds[1]["released_at"], holds[1]["released_entry"]) == (None, None)
    assert holds[1]["first_held_at"] == holds[1]["last_held_at"] == iso(_utc(16, 20))


def test_strategy_and_horizon_split_groups(shadow):
    rows = [_hold(16, 20), _hold(16, 20, strategy="RSI"), _hold(16, 20, horizon="2w")]
    holds = _payload(holds=rows)["holds"]
    assert [(h["strategy"], h["horizon"]) for h in holds] == [
        ("Confluence", "4w"), ("RSI", "4w"), ("Confluence", "2w")]


def test_a_release_before_the_first_hold_or_without_a_hold_is_not_used(shadow):
    rows = [_hold(15, 0, reason="released", entry=1.0), _hold(16, 0),
            _hold(17, 0, ticker="NVDA", reason="released")]
    holds = _payload(holds=rows)["holds"]
    assert [h["ticker"] for h in holds] == ["AAPL"]
    assert holds[0]["released_at"] is None


def test_the_last_rows_mode_wins_and_a_later_sector_fills_a_missing_one(shadow):
    rows = [_hold(16, 0, mode="shadow", sector=None), _hold(17, 0, mode="on")]
    hold = _payload(holds=rows)["holds"][0]
    assert (hold["mode"], hold["sector"]) == ("on", "Technology")


def test_no_doc_reaches_the_wire(shadow):
    body = _payload(FLIPS, [_hold(16, 20)])
    assert all("doc" not in row for row in (*body["flips"], *body["holds"]))


@pytest.mark.parametrize("broken", ["flips", "holds"])
def test_an_unreadable_store_sends_the_empty_shape_with_the_mode(shadow, broken):
    flips = _Repo(FLIPS, fail=broken == "flips")
    holds = _Repo([_hold(16, 20)], fail=broken == "holds")
    body = _api().intraday_payload(now=NOW, flips_repo=flips, holds_repo=holds)
    assert body == {"mode": "shadow", "session": None, "state": None, "flips": [], "holds": []}


URL = "/api/v1/market/intraday"
FLIP_WIRE = {"flipped_at": str, "from_state": str, "to_state": str, "spy_close": (int, float),
             "vwap": NULLABLE_NUMBER, "ema_fast": (int, float), "ema_slow": (int, float)}
HOLD_WIRE = {"ticker": str, "direction": str, "strategy": str, "horizon": str,
             "sector": NULLABLE_STR, "mode": str, "reason": str, "first_held_at": str,
             "last_held_at": str, "first_entry": (int, float), "first_stop": (int, float),
             "released_at": NULLABLE_STR, "released_entry": NULLABLE_NUMBER}


def test_the_endpoint_requires_auth(client):
    assert_error(client.get(URL), "auth", 401)


def test_the_endpoint_shape(client, auth, shadow, monkeypatch):
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: _Repo(FLIPS))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo",
                        lambda: _Repo([_hold(16, 20), _hold(19, 35, reason="released")]))
    monkeypatch.setattr(_api(), "_utc_now", lambda: NOW)
    response = client.get(URL, headers=auth)
    assert response.status_code == 200
    body = response.get_json()
    assert_shape(body, {"mode": str, "session": dict, "state": dict, "flips": list, "holds": list})
    assert_shape(body["session"], {"date": str, "open": str, "close": str, "early_close": bool},
                 where="session")
    assert_shape(body["state"], {"state": str, "since": NULLABLE_STR}, where="state")
    assert len(body["flips"]) == 3 and len(body["holds"]) == 1
    for flip in body["flips"]:
        assert_shape(flip, FLIP_WIRE, where="flip")
    for hold in body["holds"]:
        assert_shape(hold, HOLD_WIRE, where="hold")
    assert body["holds"][0]["released_at"] == iso(_utc(19, 35))


def test_the_endpoint_under_off_reads_nothing(client, auth, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "off")
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: pytest.fail("off read flips"))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo", lambda: pytest.fail("off read holds"))
    assert client.get(URL, headers=auth).get_json() == EMPTY_OFF


def test_a_store_failure_over_http_is_the_empty_shape(client, auth, shadow, monkeypatch):
    monkeypatch.setattr(intraday_repo, "intraday_flips_repo", lambda: _Repo(fail=True))
    monkeypatch.setattr(intraday_repo, "intraday_holds_repo", lambda: _Repo())
    response = client.get(URL, headers=auth)
    assert response.status_code == 200
    assert response.get_json() == {"mode": "shadow", "session": None, "state": None,
                                   "flips": [], "holds": []}
