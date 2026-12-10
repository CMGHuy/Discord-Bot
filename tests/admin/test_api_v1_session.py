"""NG4 — /api/v1/session and /api/v1/health.

Spec v11 Decision 5: the SPA reuses the EXISTING signed session cookie.
No JWT, no token endpoint, no refresh flow. These endpoints are a JSON
front door onto the same `session["admin_authed"]` + `pw_hash` mechanism
`/login` and `/logout` already drive, so a session created through either
door works on the other.

`GET /api/v1/session` is the one with no Jinja equivalent: it answers "is
my cookie still good" at SPA boot, before the shell renders. Without it the
app flashes a dashboard and then bounces to login (spec v13 Decision 7).
"""
import pytest

from tests._contracts.v1_auth_door_contract import V1AuthDoorContract
from tests.admin.api_v1_contract import assert_error, assert_shape

from swingbot.admin import api_v1 as v1  # noqa: F401  (reload-safe import idiom)

_LOGIN = {"username": "admin", "password": "admin"}
_SESSION_SHAPE = {"authenticated": bool, "username": (str, type(None)),
                  "role": (str, type(None))}

# --- every anonymous v1 call is refused (v268 CONTRACT) ------------------
# Exactly the routes the merged members called; not a registry of the API.
ROUTES = (
    ("GET", "/api/v1/analytics/by-dimension?dims=strategy"),
    ("GET", "/api/v1/analytics/by-dimension?dim=strategy"),
    ("GET", "/api/v1/analytics/cohort?origin=next_session"),
    ("GET", "/api/v1/analytics/equity-curve"),
    ("GET", "/api/v1/analytics/performance?from=2024-01-01"),
    ("GET", "/api/v1/analytics/benchmark"),
    ("GET", "/api/v1/analytics/override-fidelity"),
    ("GET", "/api/v1/analytics/partials"),
    ("GET", "/api/v1/analytics/variance-band"),
    ("GET", "/api/v1/calendar/pnl?month=2026-08"),
    ("GET", "/api/v1/calendar/pnl/day?date=2026-08-03"),
    ("GET", "/api/v1/calendar/pnl/day/sparklines?date=2026-08-03"),
    ("GET", "/api/v1/dashboard"),
    ("GET", "/api/v1/equity/candles"),
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/jobs"),
    ("GET", "/api/v1/jobs/job1/result"),
    ("GET", "/api/v1/market/intraday"),
    ("GET", "/api/v1/market/regime"),
    ("GET", "/api/v1/risk"),
    ("GET", "/api/v1/risk/killswitch"),
    ("GET", "/api/v1/system/events/summary"),
    ("GET", "/api/v1/system/health"),
    ("GET", "/api/v1/system/logs"),
    ("GET", "/api/v1/system/scan"),
    ("GET", "/api/v1/system/settings"),
    ("GET", "/api/v1/trades"),
    ("GET", "/api/v1/trades/export.csv"),
    ("GET", "/api/v1/trades/dddddddddddddddd"),
    ("PUT", "/api/v1/trades/dddddddddddddddd/note"),
    ("GET", "/api/v1/users"),
    ("POST", "/api/v1/users"),
    ("GET", "/api/v1/versions"),
    ("GET", "/api/v1/watchlist/tickers"),
)


class TestV1AuthDoorContract(V1AuthDoorContract):
    @pytest.fixture(params=ROUTES, ids=[f"{m} {p}" for m, p in ROUTES])
    def route(self, request):
        return request.param


# --- GET /api/v1/session -------------------------------------------------

def test_session_get_reports_unauthenticated_without_a_cookie(client):
    r = client.get("/api/v1/session")
    assert r.status_code == 200
    assert_shape(r.get_json(), _SESSION_SHAPE)
    assert r.get_json() == {"authenticated": False, "username": None, "role": None}


def test_session_get_is_not_auth_guarded(client):
    """It must answer 200-with-false rather than 401. It is the question
    'am I logged in', so refusing to answer it unless logged in is circular
    and would make the SPA's boot check impossible."""
    assert client.get("/api/v1/session").status_code == 200


def test_session_get_reports_authenticated_after_login(client):
    client.post("/api/v1/session", json=_LOGIN)
    body = client.get("/api/v1/session").get_json()
    assert body == {"authenticated": True, "username": "admin", "role": "admin"}


# --- POST /api/v1/session ------------------------------------------------

def test_login_sets_the_session_and_returns_identity(client):
    r = client.post("/api/v1/session", json=_LOGIN)
    assert r.status_code == 200
    assert_shape(r.get_json(), _SESSION_SHAPE)
    assert r.get_json() == {"authenticated": True, "username": "admin", "role": "admin"}


def test_login_with_bad_password_is_401_json(client):
    r = client.post("/api/v1/session", json={"username": "admin", "password": "wrong"})
    assert_error(r, "auth", 401)


def test_login_failure_does_not_authenticate(client):
    client.post("/api/v1/session", json={"username": "admin", "password": "wrong"})
    assert client.get("/api/v1/session").get_json()["authenticated"] is False


@pytest.mark.parametrize("path", [
    pytest.param("/api/v1/session", id="login_accepts_a_missing_body_without_crashing"),
    pytest.param("/api/v1/system/bot/restart", id="restart_requires_auth"),
])
def test_an_unauthenticated_post_is_a_401(client, path):
    """Merged (v268) from test_login_accepts_a_missing_body_without_crashing and,
    from test_api_v1_system_scan.py, test_restart_requires_auth."""
    assert_error(client.post(path), "auth", 401)


# --- DELETE /api/v1/session ----------------------------------------------

def test_logout_clears_the_session(client):
    client.post("/api/v1/session", json=_LOGIN)
    r = client.delete("/api/v1/session")
    assert r.status_code == 200
    assert r.get_json() == {"authenticated": False, "username": None, "role": None}
    assert client.get("/api/v1/session").get_json()["authenticated"] is False


def test_logout_when_not_logged_in_is_not_an_error(client):
    """Idempotent: the SPA calls it on a 401 to clear local state, and that
    path must not itself fail."""
    assert client.delete("/api/v1/session").status_code == 200


def test_an_admin_session_issued_before_v207_has_no_role_and_is_still_admin(client):
    """Sessions minted before the deploy carry admin_authed + pw_hash only."""
    import swingbot.admin.app as app_module

    with client.session_transaction() as s:
        s["admin_authed"] = True
        s["pw_hash"] = app_module._password_hash()
    assert client.get("/api/v1/session").get_json() == {
        "authenticated": True, "username": "admin", "role": "admin"}


def test_an_admin_login_stores_the_role(client):
    client.post("/api/v1/session", json=_LOGIN)
    with client.session_transaction() as s:
        assert s["role"] == "admin" and s["admin_authed"] is True


# --- GET /api/v1/health --------------------------------------------------

def test_health_ok_with_basic_auth(client, auth):
    r = client.get("/api/v1/health", headers=auth)
    assert r.status_code == 200
    # SR58 added `market_active`: "are these prices live" is a global fact,
    # so it rides the shell's own endpoint rather than the dashboard's.
    # `currency` rides along for the same reason: the account's symbol applies
    # to every money figure the SPA renders, so no one workspace owns it.
    assert_shape(
        r.get_json(),
        {"ok": bool, "versions": dict, "market_active": bool, "currency": str, "sse_streams": int},
    )
    assert r.get_json()["ok"] is True
    # get_versions() returns ui/bot/last_updated -- NOT VERSION.json verbatim
    # (which also has ui_updated/bot_updated). last_updated is VERSION.json's
    # own mtime and is None when the file is missing or unreadable.
    assert_shape(
        r.get_json()["versions"],
        {"ui": str, "bot": str, "last_updated": (str, type(None))},
        where="versions",
    )


class _InertWatcher:
    def start(self):
        return self

    def stop(self):
        return None


@pytest.fixture
def broker(admin_app, monkeypatch):
    """A broker with an inert watcher, installed as the process singleton.

    Depends on `admin_app` so it is installed after the fixture's module
    reloads; `/health` imports the broker module at call time.
    """
    from swingbot.admin.events import broker as b
    made = b.EventBroker(watcher_factory=lambda emit: _InertWatcher())
    monkeypatch.setattr(b, "_BROKER", made)
    return made


def test_health_reports_the_open_event_stream_count(client, auth, broker):
    """v206: every probe result records the SSE thread budget (each stream holds a gunicorn thread)."""
    assert client.get("/api/v1/health", headers=auth).get_json()["sse_streams"] == 0
    with broker.subscribe(), broker.subscribe():
        body = client.get("/api/v1/health", headers=auth).get_json()
        assert body["sse_streams"] == broker.connection_count == 2
    assert client.get("/api/v1/health", headers=auth).get_json()["sse_streams"] == 0


def test_health_keeps_every_other_field_as_it_was(client, auth, broker):
    from swingbot import config
    from swingbot.admin import helpers

    body = client.get("/api/v1/health", headers=auth).get_json()
    body.pop("sse_streams")
    assert set(body) == {"ok", "versions", "market_active", "currency"}
    assert body["ok"] is True
    assert body["versions"] == helpers.get_versions()
    assert body["currency"] == config.CURRENCY_SYMBOL


def test_v1_401_does_not_send_a_basic_auth_challenge(client):
    """A WWW-Authenticate header would pop the browser's native Basic Auth
    dialog over the SPA, which is not the login UI."""
    assert "WWW-Authenticate" not in client.get("/api/v1/health").headers


def test_health_ok_with_session_cookie(client):
    """Basic Auth stays supported (spec v11 Decision 5) but the SPA uses the
    cookie, so both paths are pinned."""
    client.post("/api/v1/session", json=_LOGIN)
    assert client.get("/api/v1/health").status_code == 200


# --- NG19: behaviour carried over from test_login.py ----------------------

def test_a_session_stops_working_when_the_password_changes(client, admin_app):
    """Rotating ADMIN_PASSWORD must invalidate sessions already issued.

    Carried over from test_login.py's Jinja version during NG19's triage.
    The mechanism is `session["pw_hash"]`, checked by `_session_authenticated`
    -- which v1 shares rather than reimplements -- but "v1 inherits it" is an
    assumption about a security property, and rotating the password is the
    one thing an operator does *because* they believe it locks people out.
    A regression in the shared predicate would otherwise surface only in a
    test of the UI being deleted.
    """
    import swingbot.admin.app as admin_app_module

    client.post("/api/v1/session", json=_LOGIN)
    assert client.get("/api/v1/health").status_code == 200

    admin_app_module.ADMIN_PASSWORD = "rotated"
    try:
        assert_error(client.get("/api/v1/health"), "auth", 401)
    finally:
        admin_app_module.ADMIN_PASSWORD = "admin"
