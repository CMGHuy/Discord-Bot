# v279 — Public entry page and one-click read-only demo — Part 2: the demo endpoint

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v279-public-entry-and-read-only-demo-design.md](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)
**Index:** [2026-12-21-v279-public-entry-and-read-only-demo_0-index.md](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the route `POST /api/v1/session/demo` with its refusal ladder, the mint and both exempt-set
entries (V279-5); the identity fields and End demo's ended set (V279-6); the `demo_session` security events and
their label in the security log (V279-7).

Waves (index § Parallelisation): S3 = V279-5, S4 = V279-6, S5 = V279-7. All three edit
`swingbot/admin/api_v1/session.py`, so they run in that order. Every test here reaches the shared Postgres
replica (the demo account is an `admin_users` row): run `/replicate-prod-db` once before the first test run of
this part, in the one shared `swing-db` container.

All three tasks edit files **as v272 leaves them** (index § Handoff). Step 0 of each task checks the v272 shapes
it needs; a missing one is `BLOCKED:`, never rebuilt.

# Phase 2 — The demo endpoint

### Task V279-5: `POST /api/v1/session/demo`: refusal ladder and mint

**Model:** opus — a new unauthenticated door that writes a session cookie; a wrong order or a missing
same-origin check is a login-CSRF hole.

(Split at write time for the 20 KB task cap: the mint limit — the ladder's fourth step, the `record` after a
mint — and the request-budget exemption are V279-5b, directly below.)

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (imports; new `CROSS_SITE_MESSAGE`, `SIGNED_IN_MESSAGE`,
  `DEMO_OFF_MESSAGE`, `_same_origin_json`, `_usable_demo_row`, `_refuse`, `_demo_refusal`,
  `_demo_session_fields`, route `session_demo`, after `session_delete`)
- Modify: `swingbot/admin/access.py:34` (`EXEMPT_PATHS`)
- Modify: `tests/admin/access_expectations.py` (`_PUBLIC`, module docstring)
- Create: `tests/admin/test_api_v1_demo.py` (suite `admin` by its `test_api*` name)

**Interfaces:**
- Consumes: `config.DEMO_ENABLED`, `config.DEMO_USERNAME` (V279-1); `config.ADMIN_USERNAME` (exists);
  `principals.demo_viewer_row(username) -> dict | None` (`id`, `username`, `credential_version`; V279-2);
  `auth.demo_rate_limited(retry_after)` (V279-3); `demo_session.DEMO_LENGTH`, `demo_session.demo_clock()`,
  `demo_session.new_demo_id()` (V279-4); `app.principal_from_session` answering a demo principal (V279-4b);
  fixtures `client`, `logged_in`, `viewer_client` (V272-36 shape); `_app.resolve_principal()`,
  `_app.forget_principal()`, `error(code, message, status)` (exist).
- Produces: route `POST /api/v1/session/demo` → 200 `_identity()` (a viewer identity; V279-6 adds the demo
  keys); refusals 403 `cross_site` → 409 `signed_in` → 404 `demo_off` (V279-5b adds 429 `rate_limited` last);
  `session._demo_refusal() -> Response | None` (on None the usable row is in `flask.g.demo_row`);
  `session._refuse(code: str, retry_after: int = 0)` (the one place a refusal body is built; V279-7 records the
  event there); `session._demo_session_fields(row: dict, now: datetime) -> dict`; `DEMO_OFF_MESSAGE =
  "The demo is not available right now."`, `CROSS_SITE_MESSAGE`, `SIGNED_IN_MESSAGE`; test helpers in
  `tests/admin/test_api_v1_demo.py` that V279-5b imports: `URL`, `NOW`, `_demo_on` (autouse), `_demo_row`,
  `_mint`, `_session`.

Context (spec § 2.2): the ladder is one short function over named checks, each under complexity 15. The row is
looked up once, inside the ladder, because the 404 for "no such row" or "disabled" comes **before** the 429
(spec order); the ladder hands it to the view in `g.demo_row`. The mint does not go through v272's
`_start_session`: that sets `session.permanent = True` (and bumps the admin epoch), while a demo cookie is a
browser-session cookie whose only expiry is `demo_expires_at`. v272's `_signed_in_fields` leaves viewer fields
unchanged, so the demo fields need none of it. The success body stays a viewer identity here; V279-6 adds
`demo` and `demo_expires_at`, so these tests check only the three keys that never change.

- [ ] **Step 0: Confirm the start gate**

Run: `git grep -n "def demo_viewer_row\|def demo_rate_limited\|def new_demo_id\|demo_principal_fields" swingbot/admin`
Expected: hits in `principals.py`, `api_v1/auth.py`, `demo_session.py` and `app.py` (V279-2, 3, 4, 4b).

Run: `git grep -n "def sign_in_admin\|def logged_in" tests/admin/conftest.py`
Expected: both fixtures (V272-36). Missing → `BLOCKED:`.

Run: `git grep -n "Sec-Fetch-Site" swingbot/admin`
Expected: no hit, or a v272 hook that does not refuse this path. Either way the view keeps its own check: the
spec's 403 code `cross_site` comes from the view.

Run `/replicate-prod-db` first unless a sibling task in this session already did.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin/test_api_v1_demo.py`:

```python
"""v279 V279-5: POST /api/v1/session/demo (spec 2.2). The refusal ladder
(403 cross_site -> 409 signed_in -> 404 demo_off; the 429 is in
test_api_v1_demo_limits.py) and the minted session's fields. The demo account
is an admin_users row in the shared test database: run /replicate-prod-db first."""
import importlib
import re
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from swingbot.admin import access, demo_session, principals
from swingbot.core.db.repositories.admin_users import admin_users_repo
from tests.admin.api_v1_contract import assert_error

URL = "/api/v1/session/demo"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
DEMO_KEYS = {"role", "user_id", "credential_version", "username", "demo", "demo_id", "demo_expires_at"}


def _api():
    return importlib.import_module("swingbot.admin.api_v1.session")   # the reloaded module


@pytest.fixture(autouse=True)
def _demo_on(monkeypatch):
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW)
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    monkeypatch.setattr(config, "DEMO_USERNAME", "demo")
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")


def _demo_row(*, disabled=False):
    repo = admin_users_repo()
    row = repo.create_user("demo", principals.hash_password("a-long-random-demo-password"))
    return repo.set_disabled(row["id"], True) if disabled else row


def _mint(client, **kwargs):
    return client.post(URL, json={}, **kwargs)


def _session(client):
    with client.session_transaction() as s:
        return {k: v for k, v in s.items() if k != "_permanent"}, s.permanent


# --- 1. same-origin JSON only ------------------------------------------------

def test_a_form_post_is_refused_as_cross_site(client):
    _demo_row()
    assert_error(client.post(URL, data={"go": "1"}), "cross_site", 403)
    assert _session(client)[0] == {}


def test_a_json_body_sent_as_text_plain_is_refused(client):
    _demo_row()
    assert_error(client.post(URL, data="{}", content_type="text/plain"), "cross_site", 403)


@pytest.mark.parametrize("site", ["cross-site", "same-site", "none"])
def test_sec_fetch_site_other_than_same_origin_is_refused(client, site):
    _demo_row()
    assert_error(_mint(client, headers={"Sec-Fetch-Site": site}), "cross_site", 403)


def test_same_origin_json_with_a_charset_mints(client):
    _demo_row()
    r = client.post(URL, data="{}", content_type="application/json; charset=utf-8",
                    headers={"Sec-Fetch-Site": "same-origin"})
    assert r.status_code == 200, r.get_json()


def test_the_cross_site_check_comes_before_the_signed_in_check(logged_in):
    _demo_row()
    assert_error(logged_in.post(URL, data={"go": "1"}), "cross_site", 403)


# --- 2. already signed in ------------------------------------------------------

def test_an_admin_session_gets_409_and_keeps_its_session(logged_in):
    _demo_row()
    assert_error(_mint(logged_in), "signed_in", 409)
    assert _session(logged_in)[0]["role"] == "admin"


def test_a_viewer_session_reaches_the_views_409_not_the_access_hooks_403(viewer_client):
    client, row = viewer_client
    _demo_row()
    assert URL in access.EXEMPT_PATHS
    assert_error(_mint(client), "signed_in", 409)
    data, _permanent = _session(client)
    assert data["user_id"] == row["id"] and "demo" not in data


# --- 3. off or unusable: one 404 body for every reason -----------------------------

def _off(monkeypatch):
    _demo_row()
    monkeypatch.setattr(config, "DEMO_ENABLED", False)


def _admin_name(monkeypatch):
    _demo_row()                                             # the row exists and is enabled...
    monkeypatch.setattr(config, "ADMIN_USERNAME", "Demo")   # ...but names the .env admin


def _missing(_monkeypatch):
    pass


def _disabled(_monkeypatch):
    _demo_row(disabled=True)


@pytest.mark.parametrize("reason", [_off, _admin_name, _missing, _disabled],
                         ids=["off", "admin_name", "missing", "disabled"])
def test_every_unusable_reason_is_the_same_404(client, monkeypatch, reason):
    reason(monkeypatch)
    r = _mint(client)
    assert_error(r, "demo_off", 404)
    assert r.get_json() == {"error": {"code": "demo_off", "message": _api().DEMO_OFF_MESSAGE}}
    assert _session(client)[0] == {}


def test_an_account_disabled_between_page_load_and_click_is_the_same_404(client):
    row = _demo_row()
    assert client.get("/api/v1/session").status_code == 200       # the page loaded
    admin_users_repo().set_disabled(row["id"], True)
    assert_error(_mint(client), "demo_off", 404)


def test_demo_enabled_is_read_at_call_time(client, monkeypatch):
    _demo_row()
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert_error(_mint(client), "demo_off", 404)
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    assert _mint(client).status_code == 200


# --- the minted session --------------------------------------------------------

def test_a_mint_writes_the_viewer_fields_plus_the_demo_keys(client):
    row = _demo_row()
    r = _mint(client)
    assert r.status_code == 200
    body = r.get_json()
    assert (body["authenticated"], body["username"], body["role"]) == (True, "demo", "viewer")
    data, permanent = _session(client)
    assert set(data) == DEMO_KEYS
    assert (data["role"], data["user_id"], data["username"], data["demo"]) == ("viewer", row["id"], "demo", True)
    assert re.fullmatch(r"[0-9a-f]{32}", data["demo_id"])
    assert data["demo_expires_at"] == (NOW + timedelta(hours=8)).isoformat()
    assert permanent is False
    cookie = "; ".join(r.headers.getlist("Set-Cookie"))
    assert "Expires=" not in cookie and "Max-Age" not in cookie     # a browser-session cookie


def test_credential_version_is_copied_from_the_row(client):
    row = _demo_row()
    admin_users_repo().reset_password(row["id"], principals.hash_password("another-long-demo-password"))
    assert _mint(client).status_code == 200
    assert _session(client)[0]["credential_version"] == \
        admin_users_repo().get_by_username("demo")["credential_version"] == 2


def test_a_mint_replaces_every_older_key_and_is_a_live_viewer(client):
    _demo_row()
    with client.session_transaction() as s:
        s["totp_pending"] = {"u": "admin", "exp": 1}
        s["stale"] = 1
    assert _mint(client).status_code == 200
    assert set(_session(client)[0]) == DEMO_KEYS
    me = client.get("/api/v1/session").get_json()
    assert (me["authenticated"], me["role"]) == (True, "viewer")


def test_a_mint_is_not_a_sign_in_of_the_account(client):
    _demo_row()
    assert _mint(client).status_code == 200
    assert admin_users_repo().get_by_username("demo")["last_login_at"] is None


def test_two_mints_never_share_a_demo_id(admin_app):
    _demo_row()
    ids = set()
    for _ in range(2):
        c = admin_app.test_client()
        assert _mint(c).status_code == 200
        ids.add(_session(c)[0]["demo_id"])
    assert len(ids) == 2


def test_session_fields_are_pure_and_in_utc(admin_app):
    row = {"id": 7, "username": "demo", "credential_version": 3}
    local = datetime(2026, 12, 21, 14, 0, tzinfo=timezone(timedelta(hours=2)))
    fields = _api()._demo_session_fields(row, local)
    assert fields["demo_expires_at"] == "2026-12-21T20:00:00+00:00"
    assert (fields["user_id"], fields["credential_version"], fields["role"]) == (7, 3, "viewer")
    assert fields["demo_id"] != _api()._demo_session_fields(row, local)["demo_id"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py`
Expected: FAIL — every mint answers `404`/`405` (no such route) and `DEMO_OFF_MESSAGE` is an `AttributeError`.

- [ ] **Step 3: Write the route in `swingbot/admin/api_v1/session.py`**

(a) Imports: add `from datetime import datetime, timezone` under `from __future__ import annotations`;
change the flask import to `from flask import g, jsonify, request, session`; beside
`from swingbot.admin import login_limiter` add `from swingbot.admin import demo_session` and
`from swingbot.admin import principals`; change the auth import to
`from .auth import demo_rate_limited, rate_limited, require_auth`. Keep every import v272 added.

(b) Directly after `session_delete`, add:

```python
# --- v279: POST /api/v1/session/demo (spec 2.2) -----------------------------

CROSS_SITE_MESSAGE = "Start the demo from this site's start page."
SIGNED_IN_MESSAGE = "Sign out before starting a demo."
DEMO_OFF_MESSAGE = "The demo is not available right now."
_REFUSALS = {"cross_site": (403, CROSS_SITE_MESSAGE), "signed_in": (409, SIGNED_IN_MESSAGE),
             "demo_off": (404, DEMO_OFF_MESSAGE)}


def _same_origin_json() -> bool:
    """A JSON POST the browser did not mark as anything but same-origin.

    A form or text/plain POST is a simple request no CORS preflight stops, and
    SameSite=Lax (app.py) lets a cross-site top-level form POST through without
    the partner's cookie: answered, it would replace that cookie with a demo one
    (login-CSRF). Sec-Fetch-Site, when the browser sends it, must say same-origin."""
    if request.mimetype != "application/json":
        return False
    site = request.headers.get("Sec-Fetch-Site")
    return site is None or site == "same-origin"


def _usable_demo_row() -> dict | None:
    """The demo account's row, or None while the demo is off or unusable.

    The .env admin is not an admin_users row, so a DEMO_USERNAME naming it is
    refused here explicitly (compared with config.ADMIN_USERNAME, the one
    source, case-insensitively as viewer names are)."""
    if not config.DEMO_ENABLED:
        return None
    name = str(config.DEMO_USERNAME or "").strip()
    if name.lower() == str(config.ADMIN_USERNAME or "").strip().lower():
        return None
    return principals.demo_viewer_row(name)


def _refuse(code: str, retry_after: int = 0):
    """The one place a demo refusal body is built."""
    if code == "rate_limited":
        return demo_rate_limited(retry_after)
    status, message = _REFUSALS[code]
    return error(code, message, status)


def _demo_refusal():
    """The refusal ladder in spec order, or None with the row in g.demo_row.

    404 is one body for every reason (off, admin name, missing, disabled), so
    the answer says nothing about the account."""
    if not _same_origin_json():
        return _refuse("cross_site")
    if _app.resolve_principal() is not None:
        return _refuse("signed_in")
    row = _usable_demo_row()
    if row is None:
        return _refuse("demo_off")
    g.demo_row = row
    return None


def _demo_session_fields(row: dict, now: datetime) -> dict:
    """The viewer fields a sign-in writes (credential_version copied from the
    row, so a password reset ends the demo) plus the three demo keys."""
    expires = (now + demo_session.DEMO_LENGTH).astimezone(timezone.utc)
    return {"role": "viewer", "user_id": row["id"],
            "credential_version": row["credential_version"], "username": row["username"],
            "demo": True, "demo_id": demo_session.new_demo_id(),
            "demo_expires_at": expires.isoformat()}


@api_v1.route("/session/demo", methods=["POST"])
def session_demo():
    """v279: one click, a read-only demo session for DEMO_USERNAME's viewer row.

    Not `_start_session`: a demo cookie is a browser-session cookie
    (permanent False) whose only expiry is demo_expires_at, eight hours out.
    The password limiter is never read or written here."""
    refusal = _demo_refusal()
    if refusal is not None:
        return refusal
    session.clear()
    session.update(_demo_session_fields(g.demo_row, demo_session.demo_clock()))
    session.permanent = False
    _app.forget_principal()
    return jsonify(_identity())
```

- [ ] **Step 4: The access hook's exempt set and the access table**

In `swingbot/admin/access.py:34`:

```python
#: The session door and (v279) its demo POST: a signed-in viewer reaches the
#: demo view's own 409 instead of this hook's 403.
EXEMPT_PATHS: frozenset[str] = frozenset({"/api/v1/session", "/api/v1/session/demo"})
```

In `tests/admin/access_expectations.py`, in `_PUBLIC`, after `(f"{V1}/session", "DELETE"),` add
`(f"{V1}/session/demo", "POST"),  # v279: its own ladder answers a signed-in caller`, and in the docstring
change `the /api/v1/session door` to `the /api/v1/session door (and, v279, its demo POST)`.

Do **not** add the route to `ROUTES` in `tests/admin/test_api_v1_session.py`: an anonymous demo POST is not a 401.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: PASS — the new rule has its `_PUBLIC` row and `access.py` agrees.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: PASS — the session door is unchanged.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py swingbot/admin/access.py tests/admin/access_expectations.py tests/admin/test_api_v1_demo.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 POST /api/v1/session/demo, refusal ladder and mint (V279-5)"
```

### Task V279-5b: The demo route's mint limit and its request-budget exemption

**Model:** opus — the only bound on how many demo sessions one address can open; counting the wrong event
(refusals, or the password limiter) either locks out recruiters or lifts a sign-in lockout.

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (`_demo_refusal` gains the fourth step; `session_demo` records the
  mint)
- Modify (created by v272 V272-6): `swingbot/admin/request_budget.py` (`EXEMPT_PATHS`)
- Create: `tests/admin/test_api_v1_demo_limits.py` (suite `admin` by its `test_api*` name)

**Interfaces:**
- Consumes: V279-5's `_demo_refusal`, `_refuse("rate_limited", wait)`, `session_demo`, and its test helpers
  `URL`, `_demo_on`, `_demo_row`, `_mint` from `tests/admin/test_api_v1_demo.py`;
  `login_limiter.DEMO_LIMITER` (`.check(key) -> int | None`, `.record(key)`), `login_limiter.DemoMintLimiter(
  max_mints=5, window_s=3600, clock=time.monotonic)`, `login_limiter.demo_rate_limited_message(seconds)`,
  `login_limiter.MAX_FAILURES`, `login_limiter.LIMITER` (V279-3 / exist); `request_budget.EXEMPT_PATHS`,
  `config.ADMIN_REQUEST_BUDGET_ENABLED`, `ADMIN_REQUEST_BUDGET`, `ADMIN_REQUEST_BUDGET_WINDOW_S` (V272-1, V272-6).
- Produces: the full ladder 403 → 409 → 404 → 429 `rate_limited` (+ `Retry-After`, demo wording); a successful
  mint calls `login_limiter.DEMO_LIMITER.record(client_key())` once; `"/api/v1/session/demo"` in
  `request_budget.EXEMPT_PATHS`.

Context (spec § 2.2 step 4): the limiter counts **successful** mints only, at most 5 per IP per rolling hour,
and is only *read* by the ladder; the view records after the session is written. The password limiter
(`LIMITER`) is never touched, so a mint can neither be blocked by nor clear a sign-in lockout. Both
`login_limiter` attributes are read through the module (`login_limiter.DEMO_LIMITER`), so a test can swap in a
limiter with a fake `clock=`. The route also leaves v272's per-IP request budget: it has its own limiter, and
`request_budget.EXEMPT_PATHS` is a different set from `access.EXEMPT_PATHS` (known-traps: two sets).

- [ ] **Step 0: Confirm the start gate**

Run: `git grep -n "def _demo_refusal\|def session_demo" swingbot/admin/api_v1/session.py`
Expected: both (V279-5).

Run: `git grep -n "^EXEMPT_PATHS" swingbot/admin/request_budget.py`
Expected: `EXEMPT_PATHS: frozenset[str] = frozenset({"/api/v1/session", "/api/v1/health"})` (V272-6). Missing →
`BLOCKED:`.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin/test_api_v1_demo_limits.py`:

```python
"""v279 V279-5b: the demo route's mint limit (spec 2.2 step 4) and its
exemption from v272's request budget. Five successful mints per address per
rolling hour; refusals never count; the password limiter is never read or
written. Shared test database (the demo row): run /replicate-prod-db first."""
from swingbot import config
from swingbot.admin import login_limiter, request_budget
from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_v1_demo import URL, _demo_on, _demo_row, _mint  # noqa: F401  (_demo_on is autouse)


def _fake_clock(monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER",
                        login_limiter.DemoMintLimiter(clock=lambda: clock["t"]))
    return clock


def test_the_fifth_mint_passes_and_the_sixth_is_429_until_the_hour_slides(admin_app, monkeypatch):
    _demo_row()
    clock = _fake_clock(monkeypatch)
    for _ in range(5):
        clock["t"] += 1
        assert _mint(admin_app.test_client()).status_code == 200
    sixth = _mint(admin_app.test_client())
    assert_error(sixth, "rate_limited", 429)
    wait = int(sixth.headers["Retry-After"])
    assert 1 <= wait <= 3600
    message = sixth.get_json()["error"]["message"]
    assert message == login_limiter.demo_rate_limited_message(wait)
    assert message.startswith("Too many demo sessions from this network. Try again in ")
    clock["t"] = 1001.0 + 3600                    # the first mint leaves the window
    assert _mint(admin_app.test_client()).status_code == 200


def test_one_mint_is_recorded_per_success(admin_app, monkeypatch):
    _demo_row()
    calls = []
    monkeypatch.setattr(login_limiter.DEMO_LIMITER, "record", calls.append)
    assert _mint(admin_app.test_client()).status_code == 200
    assert calls == ["127.0.0.1"]                 # the test client's address, via client_key()


def test_the_404_comes_before_the_429(admin_app, monkeypatch):
    _demo_row()
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER", login_limiter.DemoMintLimiter(max_mints=1))
    assert _mint(admin_app.test_client()).status_code == 200
    assert_error(_mint(admin_app.test_client()), "rate_limited", 429)
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert_error(_mint(admin_app.test_client()), "demo_off", 404)


def test_the_409_comes_before_the_429(admin_app, logged_in, monkeypatch):
    _demo_row()
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER", login_limiter.DemoMintLimiter(max_mints=1))
    assert _mint(admin_app.test_client()).status_code == 200
    assert_error(_mint(logged_in), "signed_in", 409)


def test_refusals_never_use_up_a_mint(admin_app, monkeypatch):
    for _ in range(4):
        assert_error(_mint(admin_app.test_client()), "demo_off", 404)   # no row yet
    for _ in range(4):
        assert admin_app.test_client().post(URL, data={"go": "1"}).status_code == 403
    _demo_row()
    for _ in range(5):
        assert _mint(admin_app.test_client()).status_code == 200
    assert_error(_mint(admin_app.test_client()), "rate_limited", 429)


def test_minting_neither_reads_nor_clears_a_sign_in_lockout(admin_app):
    _demo_row()
    locked = admin_app.test_client()
    for _ in range(login_limiter.MAX_FAILURES):
        locked.post("/api/v1/session", json={"username": "admin", "password": "wrong"})
    tracked = len(login_limiter.LIMITER)
    assert _mint(admin_app.test_client()).status_code == 200      # a lockout never blocks a mint
    assert len(login_limiter.LIMITER) == tracked
    retry = admin_app.test_client().post("/api/v1/session", json={"username": "admin", "password": "admin"})
    assert_error(retry, "rate_limited", 429)                       # ...and a mint never lifts it


def test_a_full_mint_limit_leaves_password_sign_in_alone(admin_app, monkeypatch):
    _demo_row()
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER", login_limiter.DemoMintLimiter(max_mints=1))
    assert _mint(admin_app.test_client()).status_code == 200
    ok = admin_app.test_client().post("/api/v1/session", json={"username": "admin", "password": "admin"})
    assert ok.status_code == 200, ok.get_json()


def test_the_route_is_exempt_from_the_request_budget(admin_app, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET", 2)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_WINDOW_S", 60)
    _demo_row()
    assert URL in request_budget.EXEMPT_PATHS
    for _ in range(5):                            # five mints from one address, budget 2
        assert _mint(admin_app.test_client()).status_code == 200
```

`test_a_full_mint_limit_leaves_password_sign_in_alone` signs the admin in with 2FA off, the test default
(V272-31's admin step answers the session identity then).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_limits.py`
Expected: FAIL — the sixth mint is a `200`, `record` is never called, and the budget test answers `429` with
"Too many requests." on the third mint.

- [ ] **Step 3: The fourth step and the record in `swingbot/admin/api_v1/session.py`**

In `_demo_refusal`, between the `demo_off` return and `g.demo_row = row`, insert:

```python
    wait = login_limiter.DEMO_LIMITER.check(login_limiter.client_key())
    if wait is not None:
        return _refuse("rate_limited", wait)
```

and extend its docstring with: "The mint limiter is asked last and only read here: `session_demo` records a
mint once the session is written, so a refusal never uses one up."

In `session_demo`, directly after `session.permanent = False`, insert:

```python
    login_limiter.DEMO_LIMITER.record(login_limiter.client_key())
```

`_demo_refusal` now has five returns and one branch per step (complexity 6); `session_demo` stays at 2.

- [ ] **Step 4: The request-budget exemption**

In `swingbot/admin/request_budget.py`, the `EXEMPT_PATHS` line becomes:

```python
#: v279: the demo POST has its own success-counting limiter (login_limiter.DEMO_LIMITER).
EXEMPT_PATHS: frozenset[str] = frozenset({"/api/v1/session", "/api/v1/session/demo", "/api/v1/health"})
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_limits.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py`
Expected: PASS — the ladder's first three steps are unchanged.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_request_budget.py`
Expected: PASS — `test_the_exempt_paths_are_never_counted` still holds.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py swingbot/admin/request_budget.py tests/admin/test_api_v1_demo_limits.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 demo mint limit and request-budget exemption (V279-5b)"
```

### Task V279-6: Identity fields and End demo's ended set

**Model:** sonnet — two small edits to existing views against fixed contracts, plus updating the exact
signed-out bodies other tests pin.

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (`_identity`, new `_demo_identity`; `session_delete`, new `_end_demo`)
- Modify: `tests/admin/test_api_v1_session.py` (`_SESSION_SHAPE` gains a `_SIGNED_OUT_SHAPE` sibling; the two
  exact signed-out bodies)
- Modify: `tests/admin/test_viewer_login.py` (the two exact signed-out bodies, `:217`, `:224`)
- Modify: every other test that pins the exact signed-out body (Step 0 lists them; v272 adds
  `SIGNED_OUT` in `tests/admin_security/test_totp_login.py`)
- Create: `tests/admin/test_api_v1_demo_identity.py` (suite `admin` by its `test_api*` name)

**Interfaces:**
- Consumes: the demo principal `{"role": "viewer", "username", "user_id", "demo": True, "demo_id",
  "demo_expires_at"}` (V279-4b); `demo_session.ENDED.add(demo_id)`, `demo_id in demo_session.ENDED`,
  `demo_session.demo_clock` (V279-4); V279-5's route and its test helpers `URL`, `NOW`, `_demo_on`,
  `_demo_row`, `_mint`, `_session` (`tests/admin/test_api_v1_demo.py`); v272's `_SHOWN_ROLE` in `_identity`
  (V272-35b) and `config` (already imported in `session.py`).
- Produces: anonymous body `{"authenticated": false, "username": null, "role": null, "demo_available": bool}`
  (`demo_available` = `config.DEMO_ENABLED` at call time, in the signed-out body only); a demo session's body
  `{"authenticated": true, "username", "role": "viewer", "demo": true, "demo_expires_at": "<ISO UTC>"}`; admin,
  viewer and token bodies unchanged (no `demo` keys, no `demo_available`); `DELETE /api/v1/session` adds the
  session's `demo_id` to `demo_session.ENDED` before clearing. V279-11 (SPA models) reads these keys.

Context (spec § 2.1, § 2.3): `demo_available` says only that the demo is switched on; whether the account
exists or is enabled stays hidden, as the route's single 404 hides it. End demo is the ordinary sign-out
(`DELETE /api/v1/session`, V279-20): putting the `demo_id` in the worker's ended set first means a copied
cookie stops at End demo, not only at expiry. Every existing test that compares the signed-out body exactly
gains `"demo_available": False`: the default is off, and these tests do not switch it on. A test needing it on
monkeypatches `config.DEMO_ENABLED`, which the view reads at call time.

- [ ] **Step 0: Confirm the start gate and list the exact signed-out bodies**

Run: `git grep -n "_SHOWN_ROLE" swingbot/admin/api_v1/session.py` and `git grep -n "def session_demo" swingbot/admin/api_v1/session.py`
Expected: both (V272-35b, V279-5). Missing → `BLOCKED:`.

Run: `git grep -n "\"authenticated\": False, \"username\": None" -- tests/` and
`git grep -n "\"authenticated\": False,$" -- tests/`
Expected today: `tests/admin/test_api_v1_session.py:76,127`, `tests/admin/test_viewer_login.py:217,224`, plus
v272's `SIGNED_OUT = {...}` in `tests/admin_security/test_totp_login.py` and its replacement test in
`test_api_v1_session.py`. Each hit that compares a whole body with `==` gains `"demo_available": False` in
Step 4; a hit that reads one key (`["authenticated"] is False`) stays.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin/test_api_v1_demo_identity.py`:

```python
"""v279 V279-6: the session door's demo fields (spec 2.1) and End demo's
ended set (spec 2.3). demo_available is in the signed-out body only; a demo
session's body adds demo and demo_expires_at; DELETE /api/v1/session puts the
demo_id in demo_session.ENDED before clearing, so a copied cookie stops at
End demo. Shared test database: run /replicate-prod-db first."""
from datetime import timedelta

from swingbot import config
from swingbot.admin import demo_session
from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_v1_demo import NOW, _demo_on, _demo_row, _mint, _session  # noqa: F401

SIGNED_OUT_ON = {"authenticated": False, "username": None, "role": None, "demo_available": True}
EXPIRES = (NOW + timedelta(hours=8)).isoformat()
DEMO_BODY = {"authenticated": True, "username": "demo", "role": "viewer",
             "demo": True, "demo_expires_at": EXPIRES}


def _copy_session(src, dst):
    with src.session_transaction() as s:
        data = dict(s)
    with dst.session_transaction() as s:
        s.update(data)


# --- demo_available ------------------------------------------------------------

def test_the_signed_out_body_says_the_demo_is_available(client):
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT_ON


def test_demo_available_follows_demo_enabled_at_call_time(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_ENABLED", False)          # after the fixture reloaded the app
    assert client.get("/api/v1/session").get_json()["demo_available"] is False
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    assert client.get("/api/v1/session").get_json()["demo_available"] is True


def test_demo_available_says_nothing_about_the_account(client):
    """On, with no demo row at all: still True; the route's one 404 hides the rest."""
    assert client.get("/api/v1/session").get_json()["demo_available"] is True


def test_an_admin_body_has_no_demo_fields(logged_in):
    assert logged_in.get("/api/v1/session").get_json() == {
        "authenticated": True, "username": "admin", "role": "admin"}


def test_a_viewer_body_has_no_demo_fields(viewer_client):
    client, _row = viewer_client
    assert client.get("/api/v1/session").get_json() == {
        "authenticated": True, "username": "viewer1", "role": "viewer"}


# --- a demo session's body ---------------------------------------------------------

def test_the_mint_and_the_boot_check_both_show_the_demo_fields(client):
    _demo_row()
    assert _mint(client).get_json() == DEMO_BODY
    assert client.get("/api/v1/session").get_json() == DEMO_BODY


def test_an_expired_demo_reads_as_signed_out(client, monkeypatch):
    _demo_row()
    assert _mint(client).status_code == 200
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW + timedelta(hours=8))
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT_ON


# --- End demo -------------------------------------------------------------------

def test_end_demo_puts_the_demo_id_in_the_ended_set(client):
    _demo_row()
    assert _mint(client).status_code == 200
    demo_id = _session(client)[0]["demo_id"]
    r = client.delete("/api/v1/session")
    assert r.status_code == 200 and r.get_json() == SIGNED_OUT_ON
    assert demo_id in demo_session.ENDED
    assert _session(client)[0] == {}


def test_a_copied_demo_cookie_stops_at_end_demo(admin_app):
    _demo_row()
    first, copy = admin_app.test_client(), admin_app.test_client()
    assert _mint(first).status_code == 200
    _copy_session(first, copy)
    assert copy.get("/api/v1/session").get_json() == DEMO_BODY      # the copy works...
    first.delete("/api/v1/session")
    assert copy.get("/api/v1/session").get_json() == SIGNED_OUT_ON  # ...until End demo
    assert_error(copy.get("/api/v1/dashboard"), "auth", 401)


def test_a_new_demo_after_end_demo_gets_a_new_id(client):
    _demo_row()
    assert _mint(client).status_code == 200
    old = _session(client)[0]["demo_id"]
    client.delete("/api/v1/session")
    assert _mint(client).get_json() == DEMO_BODY
    assert _session(client)[0]["demo_id"] != old


def test_signing_out_a_viewer_or_nobody_leaves_the_ended_set_empty(viewer_client, admin_app):
    client, _row = viewer_client
    assert client.delete("/api/v1/session").status_code == 200
    assert admin_app.test_client().delete("/api/v1/session").status_code == 200
    assert len(demo_session.ENDED) == 0
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_identity.py`
Expected: FAIL — no `demo_available` key, no `demo` keys in the demo body, and `demo_id` never reaches `ENDED`.

- [ ] **Step 3: `_identity` and `session_delete` in `swingbot/admin/api_v1/session.py`**

Replace `_identity` (keep v272's `_SHOWN_ROLE` mapping exactly as it stands) with:

```python
def _identity() -> dict:
    """The one body all /session methods return.

    Always the same shape, so the SPA's SessionStore has a single reducer
    for login, logout and the boot check rather than three. v207 adds `role`
    (`admin` | `viewer`, None when signed out); v272 C3 shows a token's role as
    the role the SPA knows (_SHOWN_ROLE). v279: the signed-out body says whether
    the demo is switched on (`demo_available`, DEMO_ENABLED read at call time;
    nothing about the account), and a demo session's body adds `demo` and
    `demo_expires_at`."""
    principal = _app.resolve_principal()
    if principal is None:
        return {"authenticated": False, "username": None, "role": None,
                "demo_available": bool(config.DEMO_ENABLED)}
    body = {"authenticated": True, "username": principal["username"],
            "role": _SHOWN_ROLE.get(principal["role"], principal["role"])}
    return {**body, **_demo_identity(principal)}


def _demo_identity(principal: dict) -> dict:
    """v279: the two keys a demo principal adds to the identity; {} otherwise."""
    if principal.get("demo") is not True:
        return {}
    return {"demo": True, "demo_expires_at": principal.get("demo_expires_at")}
```

Replace `session_delete` with:

```python
@api_v1.route("/session", methods=["DELETE"])
def session_delete():
    """Idempotent. The SPA calls this on a 401 to clear local state, and that
    path must not itself fail when there is no session to clear. v279: it is
    also End demo -- the demo_id goes into the ended set first, so a copied
    demo cookie stops now, not at expiry."""
    _end_demo()
    session.clear()
    _app.forget_principal()
    return jsonify(_identity())


def _end_demo() -> None:
    """v279: remember this session's demo_id as ended (no-op for any other)."""
    demo_id = session.get("demo_id")
    if isinstance(demo_id, str) and demo_id:
        demo_session.ENDED.add(demo_id)
```

If v272 changed `session_delete`'s body (for example an event or an epoch call), keep its lines and add only
`_end_demo()` as the first statement.

- [ ] **Step 4: The exact signed-out bodies in existing tests**

In `tests/admin/test_api_v1_session.py`, below `_SESSION_SHAPE`:

```python
#: v279: the signed-out body also says whether the demo can be started.
_SIGNED_OUT_SHAPE = {**_SESSION_SHAPE, "demo_available": bool}
```

In `test_session_get_reports_unauthenticated_without_a_cookie`, `assert_shape(r.get_json(), _SESSION_SHAPE)`
becomes `assert_shape(r.get_json(), _SIGNED_OUT_SHAPE)`, and both exact signed-out bodies (that test and
`test_logout_clears_the_session`) become:

```python
    assert r.get_json() == {"authenticated": False, "username": None, "role": None,
                            "demo_available": False}
```

In `tests/admin/test_viewer_login.py`, `test_a_password_reset_ends_the_viewer_session_on_its_next_request` and
`test_logout_clears_a_viewer_session` compare against:

```python
        "authenticated": False, "username": None, "role": None, "demo_available": False}
```

In `tests/admin_security/test_totp_login.py` (V272-31):

```python
SIGNED_OUT = {"authenticated": False, "username": None, "role": None, "demo_available": False}
```

Every other whole-body hit from Step 0 gains the same key.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_identity.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py`
Expected: PASS — V279-5 checks only the three identity keys that did not change.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py tests/admin/test_api_v1_session.py tests/admin/test_viewer_login.py tests/admin_security/test_totp_login.py tests/admin/test_api_v1_demo_identity.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 demo identity fields and End demo's ended set (V279-6)"
```

Add any other file Step 4 changed to the same `git add`.

### Task V279-6b: Anonymous identity carries versions

**Model:** sonnet — one key added to an existing view's anonymous branch, plus updating the exact signed-out
bodies V279-6 just pinned; no design left open.

(Added 2026-12-21 by the partner's decision, spec § 1.2 item 6 and § 2.2: the entry footer shows the app version
without a `GET /health`, which stays auth-guarded.)

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (`_identity`; new `_public_versions`)
- Modify: `tests/admin/api_v1_contract.py` (new helper `signed_out_versions`)
- Modify: `tests/admin/test_api_v1_session.py` (`_SIGNED_OUT_SHAPE`; the two exact signed-out bodies)
- Modify: `tests/admin/test_api_v1_demo_identity.py` (`SIGNED_OUT_ON`, V279-6)
- Modify: `tests/admin/test_viewer_login.py` (the two exact signed-out bodies V279-6 touched)
- Modify: every other test that pins the exact signed-out body (Step 0 lists them; v272's `SIGNED_OUT` in
  `tests/admin_security/test_totp_login.py` once V272-31 has created it)
- Create: `tests/admin/test_api_v1_session_versions.py` (suite `admin` by its `test_api*` name)

**Interfaces:**
- Consumes: V279-6's `_identity()` (anonymous branch with `demo_available`) and `_demo_identity`; the module's
  existing `from swingbot.admin import helpers as _helpers` (`session.py:24`); `helpers.get_versions() -> dict`
  (`swingbot/admin/helpers.py:364`, keys `ui`, `bot`, `last_updated`; `"0.0.0"` for `ui`/`bot` when
  `VERSION.json` is missing, unreadable or malformed); `helpers.VERSION_PATH` (`helpers.py:39`, read on every
  call); V279-5's test helpers `_demo_row`, `_mint` (`tests/admin/test_api_v1_demo.py`).
- Produces: anonymous body `{"authenticated": false, "username": null, "role": null, "demo_available": bool,
  "versions": {"ui": str, "bot": str}}` — `versions` carries **only** `ui` and `bot` (never `last_updated`, the
  image build time, which stays behind `/health`); every authenticated body (admin, viewer, token, demo)
  unchanged, with no `versions` key; `GET /api/v1/health` unchanged and still auth-guarded.
  `tests.admin.api_v1_contract.signed_out_versions() -> dict` (`{"ui", "bot"}` from `get_versions()` at call
  time) for every test that compares a whole signed-out body. V279-18b reads `Identity.versions`.

Context: the anonymous body is the one request the entry page makes (the boot `GET /session`), so it is where
the footer's version comes from. `ui` and `bot` are already public in effect (the SPA bundle's own release) and
say nothing about the account; `last_updated` is the image build time, an operational fact, so it stays out.
Every authenticated body keeps its exact shape so the shell, which reads versions from `/health`, has one source.
All `/session` methods share `_identity()`, so `DELETE /api/v1/session` and a refused login's signed-out answer
carry `versions` too, at no extra cost.

- [ ] **Step 0: Confirm the start gate and list the exact signed-out bodies**

Run: `git grep -n "def _demo_identity" swingbot/admin/api_v1/session.py`
Expected: one hit (V279-6). Missing → `BLOCKED:`.

Run: `git grep -n "\"demo_available\": \(True\|False\)" -- tests/`
Expected: `tests/admin/test_api_v1_session.py` (two bodies), `tests/admin/test_viewer_login.py` (two),
`tests/admin/test_api_v1_demo_identity.py` (`SIGNED_OUT_ON`), and `tests/admin_security/test_totp_login.py`
(`SIGNED_OUT`) once v272 is in. Each hit that compares a whole body with `==` gains
`"versions": signed_out_versions()` in Step 4; a hit that reads one key (`["demo_available"] is True`) stays.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin/test_api_v1_session_versions.py`:

```python
"""v279 V279-6b: the anonymous /session body carries the app version (spec
1.2 item 6, 2.2), so the entry page footer can show it without GET /health,
which stays auth-guarded. Only ui and bot travel; last_updated (the image
build time) stays behind /health. Every authenticated body is unchanged.
Shared test database: run /replicate-prod-db first."""
from swingbot.admin import helpers
from tests.admin.api_v1_contract import assert_shape, signed_out_versions
from tests.admin.test_api_v1_demo import _demo_on, _demo_row, _mint  # noqa: F401


def _versions(client) -> dict | None:
    return client.get("/api/v1/session").get_json().get("versions")


# --- the anonymous body -------------------------------------------------------

def test_the_signed_out_body_carries_ui_and_bot_only(client):
    body = client.get("/api/v1/session").get_json()
    assert_shape(body["versions"], {"ui": str, "bot": str}, where="versions")
    live = helpers.get_versions()
    assert body["versions"] == {"ui": live["ui"], "bot": live["bot"]}


def test_the_build_time_stays_behind_health(client):
    assert "last_updated" not in _versions(client)


def test_signed_out_versions_matches_the_body(client):
    assert _versions(client) == signed_out_versions()


def test_versions_fall_back_to_zero_when_version_json_is_missing(client, monkeypatch, tmp_path):
    monkeypatch.setattr(helpers, "VERSION_PATH", str(tmp_path / "VERSION.json"))
    assert _versions(client) == {"ui": "0.0.0", "bot": "0.0.0"}


def test_versions_fall_back_to_zero_when_version_json_is_malformed(client, monkeypatch, tmp_path):
    broken = tmp_path / "VERSION.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(helpers, "VERSION_PATH", str(broken))
    assert _versions(client) == {"ui": "0.0.0", "bot": "0.0.0"}


def test_versions_are_read_at_call_time(client, monkeypatch, tmp_path):
    bumped = tmp_path / "VERSION.json"
    bumped.write_text('{"ui": "9.8.7", "bot": "6.5.4"}', encoding="utf-8")
    monkeypatch.setattr(helpers, "VERSION_PATH", str(bumped))
    assert _versions(client) == {"ui": "9.8.7", "bot": "6.5.4"}


def test_sign_out_answers_with_versions(logged_in):
    body = logged_in.delete("/api/v1/session").get_json()
    assert body["authenticated"] is False
    assert body["versions"] == signed_out_versions()


# --- authenticated bodies carry none --------------------------------------------

def test_an_admin_body_has_no_versions(logged_in):
    assert "versions" not in logged_in.get("/api/v1/session").get_json()


def test_a_viewer_body_has_no_versions(viewer_client):
    client, _row = viewer_client
    assert "versions" not in client.get("/api/v1/session").get_json()


def test_a_demo_body_has_no_versions(client):
    _demo_row()
    assert "versions" not in _mint(client).get_json()
    assert "versions" not in client.get("/api/v1/session").get_json()


# --- /health is unchanged ----------------------------------------------------------

def test_health_still_needs_a_session(client):
    assert client.get("/api/v1/health").status_code == 401


def test_health_still_carries_the_build_time(client, auth):
    body = client.get("/api/v1/health", headers=auth).get_json()
    assert body["versions"] == helpers.get_versions()
```

`_demo_on` is V279-5's autouse fixture (`tests/admin/test_api_v1_demo.py`), which switches the demo on once
imported, as V279-6's file relies on; `logged_in`, `viewer_client`, `client` and `auth` are the existing
`tests/admin/conftest.py` fixtures.

Add to `tests/admin/api_v1_contract.py`, after `assert_collection`:

```python
def signed_out_versions() -> dict:
    """v279: the `versions` the anonymous /session body carries -- ui and bot
    from VERSION.json at call time, never last_updated. For tests that compare
    a whole signed-out body with ==."""
    from swingbot.admin import helpers

    live = helpers.get_versions()
    return {"ui": live["ui"], "bot": live["bot"]}
```

(The import is inside the function because the `admin_app` fixture reloads `swingbot.admin` modules; a
module-level import would hold the pre-reload object.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session_versions.py`
Expected: FAIL — `KeyError: 'versions'` / `None` for the anonymous body; the authenticated, demo and `/health`
tests already pass.

- [ ] **Step 3: `_identity` in `swingbot/admin/api_v1/session.py`**

Replace the anonymous branch of `_identity` (V279-6) and add the helper below `_demo_identity`. The whole
function after this task:

```python
def _identity() -> dict:
    """The one body all /session methods return.

    Always the same shape, so the SPA's SessionStore has a single reducer
    for login, logout and the boot check rather than three. v207 adds `role`
    (`admin` | `viewer`, None when signed out); v272 C3 shows a token's role as
    the role the SPA knows (_SHOWN_ROLE). v279: the signed-out body says whether
    the demo is switched on (`demo_available`, DEMO_ENABLED read at call time;
    nothing about the account) and carries the app version for the entry
    footer (`versions`, ui and bot only); a demo session's body adds `demo`
    and `demo_expires_at`."""
    principal = _app.resolve_principal()
    if principal is None:
        return {"authenticated": False, "username": None, "role": None,
                "demo_available": bool(config.DEMO_ENABLED),
                "versions": _public_versions()}
    body = {"authenticated": True, "username": principal["username"],
            "role": _SHOWN_ROLE.get(principal["role"], principal["role"])}
    return {**body, **_demo_identity(principal)}
```

```python
def _public_versions() -> dict:
    """v279: the two release lines an anonymous visitor may see. last_updated
    (the image build time) stays behind the auth-guarded /health."""
    live = _helpers.get_versions()
    return {"ui": live["ui"], "bot": live["bot"]}
```

`_helpers.get_versions()` never raises (it falls back to `"0.0.0"`), so the boot check cannot fail over a
version. Leave `health()` exactly as it is.

- [ ] **Step 4: The exact signed-out bodies in existing tests**

In `tests/admin/test_api_v1_session.py`, `_SIGNED_OUT_SHAPE` (V279-6) becomes:

```python
#: v279: the signed-out body also says whether the demo can be started, and
#: carries the app version for the entry footer.
_SIGNED_OUT_SHAPE = {**_SESSION_SHAPE, "demo_available": bool, "versions": dict}
```

Add `signed_out_versions` to the file's `from tests.admin.api_v1_contract import ...` line, and both exact
signed-out bodies (`test_session_get_reports_unauthenticated_without_a_cookie`, `test_logout_clears_the_session`)
become:

```python
    assert r.get_json() == {"authenticated": False, "username": None, "role": None,
                            "demo_available": False, "versions": signed_out_versions()}
```

In `tests/admin/test_viewer_login.py`, import `signed_out_versions` from `tests.admin.api_v1_contract` and the two
bodies V279-6 touched end:

```python
        "authenticated": False, "username": None, "role": None, "demo_available": False,
        "versions": signed_out_versions()}
```

In `tests/admin/test_api_v1_demo_identity.py` (V279-6), add `signed_out_versions` to its
`from tests.admin.api_v1_contract import assert_error` line and replace `SIGNED_OUT_ON` with a function, since the
versions are read at call time:

```python
def signed_out_on() -> dict:
    return {"authenticated": False, "username": None, "role": None, "demo_available": True,
            "versions": signed_out_versions()}
```

and every `== SIGNED_OUT_ON` in that file becomes `== signed_out_on()` (three tests:
`test_the_signed_out_body_says_the_demo_is_available`, `test_an_expired_demo_reads_as_signed_out`,
`test_end_demo_puts_the_demo_id_in_the_ended_set`, and the second assert of
`test_a_copied_demo_cookie_stops_at_end_demo`).

In `tests/admin_security/test_totp_login.py` (V272-31), when present:

```python
from tests.admin.api_v1_contract import signed_out_versions


def signed_out() -> dict:
    return {"authenticated": False, "username": None, "role": None, "demo_available": False,
            "versions": signed_out_versions()}
```

and every `SIGNED_OUT` use becomes `signed_out()`. Every other whole-body hit from Step 0 gains the same key.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session_versions.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_identity.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: PASS — the `/health` tests (`test_health_keeps_every_other_field_as_it_was`) untouched and green.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py` (when v272 created it)
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py`
Expected: PASS — V279-5 reads single keys of the signed-out body, not the whole body.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py tests/admin/api_v1_contract.py tests/admin/test_api_v1_session.py \
  tests/admin/test_api_v1_demo_identity.py tests/admin/test_viewer_login.py \
  tests/admin/test_api_v1_session_versions.py
git add tests/admin_security/test_totp_login.py 2>/dev/null || true
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 anonymous /session carries ui and bot versions (V279-6b)"
```

Add any other file Step 4 changed to the same commit.

### Task V279-7: Demo security events

**Model:** sonnet — one recorder call behind an existing first-refusal gate and one label, against fixed
v272 contracts.

**Files:**
- Modify (created by v272 V272-27): `swingbot/admin/security_log.py` (`EVENT_KINDS`)
- Modify: `swingbot/admin/api_v1/session.py` (import `security_log`; new `_demo_event`; one call in `_refuse`,
  one in `session_demo`)
- Modify (created by v272 V272-41): `frontend/src/app/workspaces/system/security-log-panel.ts` (`KIND_LABELS`)
- Modify (created by v272 V272-41): `frontend/src/app/workspaces/system/security-log-panel.spec.ts`
- Create: `tests/admin/test_api_v1_demo_events.py` (suite `admin` by its `test_api*` name)

**Interfaces:**
- Consumes: `security_log.record(kind, outcome, *, principal=None, detail=None) -> None` (never raises; IP from
  `login_limiter.client_key()`), `security_log.EVENT_KINDS`, `security_events_repo().recent(n=50)` →
  `[{"ts", "kind", "principal", "ip", "outcome", "detail"}]` newest first (V272-27); `KIND_LABELS`,
  `kindLabel`, `detailText` and the spec's `mount`/`event`/`q` helpers (V272-41);
  `login_limiter.DEMO_LIMITER.first_refusal(key) -> bool` (V279-3); V279-5's `_refuse` and `session_demo`,
  `g.demo_row`; test helpers `URL`, `_demo_on`, `_demo_row`, `_mint`, `_session` (`tests/admin/test_api_v1_demo.py`);
  fixture `sign_in_admin` (V272-36).
- Produces: `"demo_session"` appended to `security_log.EVENT_KINDS`; `session._demo_event(outcome: str, *,
  demo_id: str | None = None) -> None`; outcomes `ok`, `cross_site`, `signed_in`, `demo_off`, `rate_limited`;
  detail `{"demo_id": ...}` on `ok`, `{}` on a refusal; principal the demo account's name on `ok`, `None` on a
  refusal; `KIND_LABELS.demo_session = "Demo session"`. V279-26 documents watching it (spec § 3).

Context (spec § 2.2, Security events): every successful mint is written; a refusal is written only when
`DEMO_LIMITER.first_refusal(client_key())` says it is this address's first refusal in the mint window, whatever
its outcome (index § Handoff), so a flood cannot grow the append-only table without bound. The refusal call
sits in `_refuse`, the one place V279-5 builds a refusal body, so no refusal path can skip it; the `ok` call
sits in `session_demo` after the mint is recorded. A cookie value is never logged: the detail carries only
the `demo_id`, which `clean_detail` keeps (its name matches no secret pattern).

- [ ] **Step 0: Confirm the start gate**

Run: `git grep -n "^EVENT_KINDS\|def record" swingbot/admin/security_log.py` and
`git grep -n "KIND_LABELS" frontend/src/app/workspaces/system/security-log-panel.ts`
Expected: the tuple, `record`, and the labels object (V272-27, V272-41). Missing → `BLOCKED:`.

Run: `git grep -n "def _refuse\|def session_demo\|DEMO_LIMITER.record" swingbot/admin/api_v1/session.py`
Expected: all three (V279-5, V279-5b).

- [ ] **Step 1: Write the failing server tests**

Create `tests/admin/test_api_v1_demo_events.py`:

```python
"""v279 V279-7: demo_session security events (spec 2.2). Every mint is
written with its demo_id; a refusal only the first time per address per mint
window, whatever its outcome; never a cookie value. Rows land in the shared
test database: run /replicate-prod-db first."""
import json

import pytest

from swingbot import config
from swingbot.admin import login_limiter, security_log
from swingbot.core.db.repositories.security_events import security_events_repo
from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_v1_demo import URL, _demo_on, _demo_row, _mint, _session  # noqa: F401


def _events():
    return [e for e in security_events_repo().recent() if e["kind"] == "demo_session"]


def _outcomes():
    return sorted(e["outcome"] for e in _events())


def test_demo_session_is_a_known_event_kind():
    assert security_log.EVENT_KINDS.count("demo_session") == 1


def test_every_mint_writes_an_ok_event_with_its_demo_id(admin_app):
    _demo_row()
    ids = []
    for _ in range(2):
        c = admin_app.test_client()
        assert _mint(c).status_code == 200
        ids.append(_session(c)[0]["demo_id"])
    events = _events()
    assert [e["outcome"] for e in events] == ["ok", "ok"]
    assert sorted(e["detail"]["demo_id"] for e in events) == sorted(ids)
    assert {e["principal"] for e in events} == {"demo"}
    assert {e["ip"] for e in events} == {"127.0.0.1"}
    assert all(set(e["detail"]) == {"demo_id"} for e in events)


def _cross_site(admin_app, _sign_in, _monkeypatch):
    _demo_row()
    assert admin_app.test_client().post(URL, data={"go": "1"}).status_code == 403


def _signed_in(admin_app, sign_in, _monkeypatch):
    _demo_row()
    assert_error(_mint(sign_in(admin_app.test_client())), "signed_in", 409)


def _demo_off(admin_app, _sign_in, _monkeypatch):
    assert_error(_mint(admin_app.test_client()), "demo_off", 404)       # no row


def _rate_limited(admin_app, _sign_in, monkeypatch):
    _demo_row()
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER", login_limiter.DemoMintLimiter(max_mints=1))
    assert _mint(admin_app.test_client()).status_code == 200
    assert_error(_mint(admin_app.test_client()), "rate_limited", 429)


@pytest.mark.parametrize("refusal, outcome", [(_cross_site, "cross_site"), (_signed_in, "signed_in"),
                                              (_demo_off, "demo_off"), (_rate_limited, "rate_limited")],
                         ids=["cross_site", "signed_in", "demo_off", "rate_limited"])
def test_each_first_refusal_is_written_without_detail(admin_app, sign_in_admin, monkeypatch,
                                                      refusal, outcome):
    refusal(admin_app, sign_in_admin, monkeypatch)
    refused = [e for e in _events() if e["outcome"] != "ok"]
    assert [e["outcome"] for e in refused] == [outcome]
    assert refused[0]["detail"] == {} and refused[0]["principal"] is None
    assert refused[0]["ip"] == "127.0.0.1"


def test_only_the_first_refusal_per_address_per_window_is_written(admin_app):
    for _ in range(3):
        assert admin_app.test_client().post(URL, data={"go": "1"}).status_code == 403
    assert_error(_mint(admin_app.test_client()), "demo_off", 404)     # another outcome, same window
    assert _outcomes() == ["cross_site"]


def test_refusals_are_written_again_in_the_next_window(admin_app, monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(login_limiter, "DEMO_LIMITER",
                        login_limiter.DemoMintLimiter(clock=lambda: clock["t"]))
    for _ in range(2):
        admin_app.test_client().post(URL, data={"go": "1"})
    clock["t"] += login_limiter.DEMO_WINDOW_S + 1
    admin_app.test_client().post(URL, data={"go": "1"})
    assert _outcomes() == ["cross_site", "cross_site"]


def test_a_mint_after_a_refusal_is_still_written(admin_app):
    _demo_row()
    admin_app.test_client().post(URL, data={"go": "1"})
    assert _mint(admin_app.test_client()).status_code == 200
    assert _outcomes() == ["cross_site", "ok"]


def test_no_event_holds_a_cookie_value(admin_app):
    _demo_row()
    r = _mint(admin_app.test_client())
    values = [h.split(";", 1)[0].split("=", 1)[1] for h in r.headers.getlist("Set-Cookie")]
    stored = json.dumps(security_events_repo().recent())
    assert values and all(v and v not in stored for v in values)


def test_a_failed_event_write_never_fails_the_mint(admin_app, monkeypatch):
    class Broken:
        def append(self, *_a, **_k):
            raise RuntimeError("store down")
    monkeypatch.setattr(security_log, "security_events_repo", lambda: Broken())
    _demo_row()
    assert _mint(admin_app.test_client()).status_code == 200


def test_the_demo_off_switch_is_not_an_event_by_itself(client, monkeypatch):
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert client.get("/api/v1/session").status_code == 200
    assert _events() == []
```

- [ ] **Step 2: Run the server tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_events.py`
Expected: FAIL — `demo_session` is not in `EVENT_KINDS`, and no mint or refusal writes an event.

- [ ] **Step 3: The kind and the recorder**

In `swingbot/admin/security_log.py`, append `"demo_session",` as the **last** item of `EVENT_KINDS` (after
`"restart_outcome"` and after any kind another plan appended since), with the comment
`# v279: demo mints and their first refusal per address per window`.

In `swingbot/admin/api_v1/session.py`, add `from swingbot.admin import security_log` beside the other
`swingbot.admin` imports (skip it if V272-38 already imports it), then directly above `_refuse` add:

```python
def _demo_event(outcome: str, *, demo_id: str | None = None) -> None:
    """v279: one demo_session security event (spec 2.2).

    A mint (`ok`) is always written, with its demo_id and the account's name.
    A refusal is written only when it is this address's first in the mint
    window, whatever its outcome, so a flood cannot grow the append-only table.
    Never a cookie value: the detail is the demo_id or nothing."""
    if outcome != "ok" and not login_limiter.DEMO_LIMITER.first_refusal(login_limiter.client_key()):
        return
    principal = g.demo_row["username"] if outcome == "ok" else None
    detail = {"demo_id": demo_id} if demo_id else None
    security_log.record("demo_session", outcome, principal=principal, detail=detail)
```

In `_refuse`, make the event the first statement:

```python
def _refuse(code: str, retry_after: int = 0):
    """The one place a demo refusal body is built, and its event recorded."""
    _demo_event(code)
    if code == "rate_limited":
        return demo_rate_limited(retry_after)
    status, message = _REFUSALS[code]
    return error(code, message, status)
```

In `session_demo`, directly after `login_limiter.DEMO_LIMITER.record(login_limiter.client_key())`, add:

```python
    _demo_event("ok", demo_id=session["demo_id"])
```

- [ ] **Step 4: Run the server tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_events.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: PASS — `test_every_kind_can_be_recorded_and_read_back` now also covers `demo_session`.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_demo.py` and
`python scripts/dev/testrun.py file tests/admin/test_api_v1_demo_limits.py`
Expected: PASS — the ladder and the limit are unchanged.

- [ ] **Step 5: Write the failing frontend test**

In `frontend/src/app/workspaces/system/security-log-panel.spec.ts`, add `KIND_LABELS` to the import from
`./security-log-panel` and, inside `describe('System → Logs → Security log (v272)', ...)`, after
`'labels the kind, reads the outcome and marks a failure'`, add:

```ts
  it('labels a demo session event (v279)', async () => {
    const demoId = '0123456789abcdef0123456789abcdef';
    await mount([event({ kind: 'demo_session', principal: 'demo', outcome: 'ok', detail: { demo_id: demoId } })]);
    const row = q('tbody tr')!;
    expect(row.textContent).toContain('Demo session');
    expect(row.querySelector('.bad')).toBeFalsy();
    expect(KIND_LABELS['demo_session']).toBe('Demo session');
    expect(kindLabel('demo_session')).toBe('Demo session');
    expect(detailText({ demo_id: demoId })).toBe(`demo_id: ${demoId}`);
  });
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/security-log-panel.spec.ts`
Expected: FAIL — the row shows the raw kind `demo_session`.

- [ ] **Step 6: The label**

In `frontend/src/app/workspaces/system/security-log-panel.ts`, add as the last entry of `KIND_LABELS`, after
`restart_outcome: 'Restart result',`:

```ts
  demo_session: 'Demo session', // v279: a demo mint or its first refusal per address
```

Run: `node frontend/scripts/ng-test.mjs frontend --include src/app/workspaces/system/security-log-panel.spec.ts`
Expected: PASS.

Run: `cd frontend && npx ng lint`
Expected: no errors.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 7: Commit**

Two scoped commits:

```bash
git add swingbot/admin/security_log.py swingbot/admin/api_v1/session.py tests/admin/test_api_v1_demo_events.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 demo_session security events (V279-7)"
git add frontend/src/app/workspaces/system/security-log-panel.ts frontend/src/app/workspaces/system/security-log-panel.spec.ts
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(ui): v279 security log labels demo sessions (V279-7)"
```

