# v272 Security hardening — Part 8b: two-step admin login, regenerate/disable, reset and key rotation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md`](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C2; Part B — B5 row 7)

**Index:** [`2026-12-11-v272-security-hardening_0-index.md`](2026-12-11-v272-security-hardening_0-index.md) — Goal, Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there; every task below implicitly includes its Global Constraints.

Tasks: V272-31 (two-step admin login), V272-32 (regenerate or disable 2FA; `reset_admin_totp.py`, `rotate_totp_key.py`). Both build on part 8's contracts (V272-28 `totp`, V272-29 `login_limiter.attempt_totp`, V272-30 `two_factor` and `AdminTotpRepository`), taken from the index ledger.

Worktree: `.claude/worktrees/v272-security-hardening`. Every path below is relative to it.

# Phase 8b — Two-step sign-in and 2FA management

### Task V272-31: Two-step admin login — the password step

**Model:** opus — the admin sign-in path: a pending marker that must never read as a session, a fail-closed 503, and the seam V272-33's epoch hangs on.

(Split at write time for the 20 KB task cap: the second step, `POST /api/v1/session/totp`, its access row and the end-to-end test are V272-31b, directly below.)

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (`session_create`; new `totp_state`, `_start_session`, `_begin_totp`, `_admin_step`)
- Modify: `swingbot/admin/app.py` (new `issue_admin_session`; `login_session_fields` delegates its admin branch)
- Modify: `tests/admin/test_api_v1_session.py` (`test_an_admin_login_stores_the_role` rewritten, no new test: the `admin` suite is at its `max_tests` cap)
- Create: `tests/admin_security/test_totp_login.py` (suite `admin-security`)

**Interfaces:**
- Consumes: `two_factor.enrolled() -> bool`, `two_factor.key_available() -> bool` (V272-30); `app.credentials_match` on the hash and the `admin_app` hash pin (V272-24b); fixtures `client`, `viewer_client`, `admin_app` re-exported by `tests/admin_security/conftest.py` (V272-1).
- Produces: `app.issue_admin_session(username: str) -> dict` (pure in this task: `{"admin_authed": True, "pw_hash": _password_hash(), "role": "admin"}`); `session.PENDING_TTL_S = 300`; `session.TOTP_OFF = "off"`, `TOTP_ON = "on"`, `TOTP_UNAVAILABLE = "unavailable"`; `session.totp_state() -> str`; `session._PENDING_KEY = "totp_pending"`; `session._unavailable()` (the 503 body); `session._start_session(fields: dict)` — the one place every completed sign-in ends (**V272-33 bumps the admin epoch here**, not in `issue_admin_session`, which also runs at the password step through `login_session_fields`). `POST /api/v1/session` answers `{"step": "totp"}` (200) for the admin when 2FA is enrolled and 503 `unavailable` when enrolled but the key or the store is missing. Pending marker: `session["totp_pending"] = {"u": <username>, "exp": <int epoch seconds>}`, the session's only key.

**Decisions this task fixes (spec C2 and the index Handoff):**
- The marker lives in the signed Flask session for 300 s. `principal_from_session` sees no `admin_authed`, so a pending session is no principal: GET `/session` says signed out, every guarded route 401s.
- `totp_state()` fails closed: a store read that raises (other than "table not migrated yet", which means nothing can be enrolled) or a missing key with 2FA enrolled is `unavailable` → 503. Never password-only.
- Viewers never see the step: only `role == "admin"` fields take the TOTP branch.
- The admin suites need no pin: `admin_app` already reaches the test database (`seed_store("account", ...)`) and `admin_totp` is truncated after each test, so every existing admin login reads an empty table and stays one-step.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_totp_login.py`:

```python
"""V272-31/31b (spec C2): the two-step admin sign-in.

A good admin password with 2FA enrolled answers {"step": "totp"} and a
300-second pending marker in the signed session, never a session; POST
/api/v1/session/totp (V272-31b) completes it with a TOTP or a recovery code.
The two_factor store is faked (deterministic codes); V272-31b's last test
runs the real enrolment against the test database."""
import time

import psycopg
import pytest
from sqlalchemy.exc import ProgrammingError

from swingbot.admin import two_factor
from swingbot.admin.api_v1 import session as session_v1
from tests.admin.api_v1_contract import assert_error

LOGIN = {"username": "admin", "password": "admin"}
GOOD = "123456"
RECOVERY = "abcd-efgh-ijkl"
SIGNED_IN = {"authenticated": True, "username": "admin", "role": "admin"}
SIGNED_OUT = {"authenticated": False, "username": None, "role": None}


@pytest.fixture
def enrolled(monkeypatch):
    """2FA on, key present; GOOD is the only valid code, RECOVERY works once."""
    used: list[str] = []

    def recovery(code):
        if code == RECOVERY and code not in used:
            used.append(code)
            return True
        return False

    monkeypatch.setattr(two_factor, "enrolled", lambda: True)
    monkeypatch.setattr(two_factor, "key_available", lambda: True)
    monkeypatch.setattr(two_factor, "check_code", lambda code: code == GOOD)
    monkeypatch.setattr(two_factor, "check_recovery_code", recovery)
    return used


def _password(client):
    return client.post("/api/v1/session", json=LOGIN)


# --- step 1: the password ---------------------------------------------------

def test_the_password_alone_returns_the_totp_step_and_no_session(client, enrolled):
    r = _password(client)
    assert r.status_code == 200 and r.get_json() == {"step": "totp"}
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT
    assert_error(client.get("/api/v1/health"), "auth", 401)
    with client.session_transaction() as s:
        assert set(s.keys()) == {"totp_pending"}
        assert s["totp_pending"]["u"] == "admin"
        assert 0 < s["totp_pending"]["exp"] - time.time() <= session_v1.PENDING_TTL_S


def test_pending_ttl_is_five_minutes():
    assert session_v1.PENDING_TTL_S == 300


def test_a_new_password_step_replaces_an_older_admin_session(client, enrolled, monkeypatch):
    monkeypatch.setattr(two_factor, "enrolled", lambda: False)
    assert _password(client).get_json() == SIGNED_IN
    monkeypatch.setattr(two_factor, "enrolled", lambda: True)
    assert _password(client).get_json() == {"step": "totp"}
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_enrolled_without_a_key_is_503_never_password_only(client, enrolled, monkeypatch):
    monkeypatch.setattr(two_factor, "key_available", lambda: False)
    assert_error(_password(client), "unavailable", 503)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT
    with client.session_transaction() as s:
        assert "totp_pending" not in s


def test_a_failing_store_read_is_503(client, monkeypatch):
    def boom():
        raise RuntimeError("database down")
    monkeypatch.setattr(two_factor, "enrolled", boom)
    assert_error(_password(client), "unavailable", 503)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_an_unmigrated_table_means_nothing_is_enrolled(client, monkeypatch):
    def missing():
        raise ProgrammingError("SELECT", {}, psycopg.errors.UndefinedTable("admin_totp"))
    monkeypatch.setattr(two_factor, "enrolled", missing)
    assert _password(client).get_json() == SIGNED_IN


def test_another_sql_error_is_503(client, monkeypatch):
    def denied():
        raise ProgrammingError("SELECT", {}, psycopg.errors.InsufficientPrivilege("no"))
    monkeypatch.setattr(two_factor, "enrolled", denied)
    assert_error(_password(client), "unavailable", 503)


def test_a_viewer_is_never_asked_for_a_code(enrolled, viewer_client):
    client, _row = viewer_client
    assert client.get("/api/v1/session").get_json()["role"] == "viewer"


def test_a_wrong_password_never_reaches_the_totp_step(client, enrolled):
    assert_error(client.post("/api/v1/session", json={"username": "admin", "password": "x"}),
                 "auth", 401)
    with client.session_transaction() as s:
        assert "totp_pending" not in s


def test_issue_admin_session_is_the_admin_fields(admin_app):
    from swingbot.admin import app
    assert app.issue_admin_session("admin") == {
        "admin_authed": True, "pw_hash": app._password_hash(), "role": "admin"}
    assert app.login_session_fields("admin", "admin") == app.issue_admin_session("admin")
```

In `tests/admin/test_api_v1_session.py`, rewrite `test_an_admin_login_stores_the_role` (same name, no new test — the `admin` suite is at its cap):

```python
def test_an_admin_login_stores_the_role(client):
    """Without 2FA enrolled (the test database's admin_totp is empty) the
    admin still signs in in one step and no pending marker is left (V272-31)."""
    r = client.post("/api/v1/session", json=_LOGIN)
    assert r.get_json() == {"authenticated": True, "username": "admin", "role": "admin"}
    with client.session_transaction() as s:
        assert s["role"] == "admin" and s["admin_authed"] is True
        assert "totp_pending" not in s
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (these tests reach the shared `swing-db` replica through `admin_app`).

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Expected: FAIL — the password step still returns the identity, `session_v1.PENDING_TTL_S` and `app.issue_admin_session` are missing.

- [ ] **Step 3: `issue_admin_session` in `swingbot/admin/app.py`**

Add above `login_session_fields`:

```python
def issue_admin_session(username: str) -> dict:
    """The session fields a completed admin sign-in stores (v272 C2 seam).

    api_v1/session.py stores them after the TOTP step, or straight after the
    password when 2FA is off (login_session_fields returns them for that
    case). Pure: it runs at the password step too, so anything a completed
    sign-in must do once (V272-33's epoch bump) belongs in
    session._start_session, not here."""
    return {"admin_authed": True, "pw_hash": _password_hash(), "role": "admin"}
```

In `login_session_fields`, replace the admin branch's literal dict with `return issue_admin_session(username)`.

- [ ] **Step 4: The password step in `swingbot/admin/api_v1/session.py`**

Imports: add `import logging`, `import time`, `import psycopg`, `from sqlalchemy.exc import ProgrammingError`, and `from swingbot.admin import two_factor` beside the `login_limiter` import (module attribute access only — `two_factor.enrolled()` at call time, so tests can patch it). Update the module docstring's first paragraph: the admin's password step answers `{"step": "totp"}` when 2FA is enrolled (v272 C2) and `/session/totp` completes it.

```python
log = logging.getLogger(__name__)

#: v272 C2: the pending TOTP marker lives this long in the signed session.
PENDING_TTL_S = 300
_PENDING_KEY = "totp_pending"

TOTP_OFF, TOTP_ON, TOTP_UNAVAILABLE = "off", "on", "unavailable"


def _missing_table(exc: ProgrammingError) -> bool:
    return isinstance(getattr(exc, "orig", None), psycopg.errors.UndefinedTable)


def _enrolled_or_raise() -> bool:
    """two_factor.enrolled(); a not-yet-migrated admin_totp means nothing is
    enrolled (the deploy migrates before it starts the admin)."""
    try:
        return two_factor.enrolled()
    except ProgrammingError as exc:
        if _missing_table(exc):
            return False
        raise


def totp_state() -> str:
    """Whether an admin password sign-in needs the second step (spec C2).

    Fails closed: a store that cannot be read, or 2FA enrolled without
    ADMIN_TOTP_KEY, is TOTP_UNAVAILABLE -- a 503, never password-only."""
    try:
        if not _enrolled_or_raise():
            return TOTP_OFF
    except Exception:
        log.exception("admin_totp could not be read; admin sign-in refused")
        return TOTP_UNAVAILABLE
    return TOTP_ON if two_factor.key_available() else TOTP_UNAVAILABLE


def _unavailable():
    return error("unavailable", "Two-factor sign-in is unavailable: the server "
                 "cannot read its 2FA store or is missing ADMIN_TOTP_KEY.", 503)
```

Then, with these exact signatures:

- `_start_session(fields: dict)` — `session.clear()`, `session.update(fields)`, `session.permanent = True`, `_app.forget_principal()`, return `jsonify(_identity())`. The existing tail of `session_create` moves here with its comment; docstring: "Every completed sign-in ends here (V272-33 bumps the admin epoch here)."
- `_begin_totp(username: str)` — `session.clear()`, then `session[_PENDING_KEY] = {"u": username, "exp": int(time.time()) + PENDING_TTL_S}`, `_app.forget_principal()`, return `jsonify({"step": "totp"})`.
- `_admin_step(fields: dict, username: str)` — on `totp_state()`: `TOTP_OFF` → `_start_session(fields)`; `TOTP_UNAVAILABLE` → `_unavailable()` (session untouched, like a failed password); `TOTP_ON` → `_begin_totp(username)`.
- `session_create` — unchanged up to the 401; then `if outcome.result.get("role") == "admin": return _admin_step(outcome.result, username)`, else `return _start_session(outcome.result)`.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`, then `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Expected: PASS each.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `session_create` no higher than its baseline.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py swingbot/admin/app.py tests/admin/test_api_v1_session.py tests/admin_security/test_totp_login.py
git commit -m "feat(v272): admin password step answers a 5-minute pending TOTP marker when 2FA is enrolled (V272-31)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-31b: Two-step admin login — the code step

**Model:** opus — the route that turns a pending marker into an admin session: limiter wiring, replay, recovery codes, and error codes the SPA branches on (a 401 here would reset its form).

(Split from V272-31 for the 20 KB task cap.)

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (new `session_totp` route, `_pending_username`, `_verifier`, `_expired`)
- Modify: `swingbot/admin/access.py` (`EXEMPT_PATHS`)
- Modify: `tests/admin/access_expectations.py` (`_PUBLIC` row)
- Modify: `tests/admin_security/test_totp_login.py` (created by V272-31; append)

**Interfaces:**
- Consumes: V272-31's `session._start_session`, `_unavailable`, `totp_state`, `TOTP_OFF`, `TOTP_UNAVAILABLE`, `_PENDING_KEY`, `app.issue_admin_session(username)`, and its test module's `enrolled` fixture, `_password`, `GOOD`, `RECOVERY`, `SIGNED_IN`, `SIGNED_OUT`; `two_factor.ACCOUNT`, `two_factor.check_code(code: str) -> bool` (claims the step: a replay is False), `two_factor.check_recovery_code(code: str) -> bool` (single use), routes `POST /api/v1/system/security/totp/enrol` → `{"qr_svg", "secret_b32"}` and `POST /api/v1/system/security/totp/confirm` `{"code"}` (V272-30); `totp.code_at(secret: bytes, step: int) -> str`, `totp.STEP_S` (V272-28); `login_limiter.attempt_totp(account: str, verify: Callable[[], bool]) -> Attempt` (`ok`, `retry_after`) and the autouse `TOTP_LIMITER` reset in both conftests (V272-29); `auth.rate_limited(retry_after)` (429 + `Retry-After`).
- Produces: `POST /api/v1/session/totp`, body `{"code": "<6 digits>"}` or `{"recovery_code": "<code>"}` → 200 identity body (`{"authenticated": true, "username", "role": "admin"}`); errors 400 `totp_invalid` (wrong code, replay, used recovery code, neither or both fields, non-object body), 400 `totp_expired` (no marker, expired or malformed marker, 2FA disabled meanwhile), 429 `rate_limited` + `Retry-After`, 503 `unavailable`. `access.EXEMPT_PATHS` = `{"/api/v1/session", "/api/v1/session/totp"}`. V272-39 (SPA) branches on these codes; V272-38 adds the security-event calls to this route.

**Rules:**
- Refusal order: marker → `totp_state()` → body shape → limiter → code. A body with neither or both fields is refused before the limiter (not counted). Every real check goes through `attempt_totp`, which a good password never resets.
- Never 401: a 401 trips the SPA's `UnauthorizedService` → `SessionStore.expire()`.
- A wrong code keeps the marker (the admin types the next code); an expired or void marker is popped.

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_totp_login.py` (add `import base64`, `from swingbot.admin import access, totp` to its imports):

```python
# --- step 2: the code (V272-31b) ----------------------------------------------

def _code(client, **body):
    return client.post("/api/v1/session/totp", json=body)


def test_a_good_code_completes_the_sign_in(client, enrolled):
    _password(client)
    r = _code(client, code=GOOD)
    assert r.status_code == 200 and r.get_json() == SIGNED_IN
    assert client.get("/api/v1/health").status_code == 200
    with client.session_transaction() as s:
        assert "totp_pending" not in s and s["role"] == "admin"


def test_a_recovery_code_completes_the_sign_in_once(client, enrolled):
    _password(client)
    assert _code(client, recovery_code=RECOVERY).get_json() == SIGNED_IN
    client.delete("/api/v1/session")
    _password(client)
    assert_error(_code(client, recovery_code=RECOVERY), "totp_invalid", 400)


def test_a_wrong_code_is_400_and_keeps_the_marker(client, enrolled):
    _password(client)
    assert_error(_code(client, code="000000"), "totp_invalid", 400)
    with client.session_transaction() as s:
        assert "totp_pending" in s
    assert _code(client, code=GOOD).get_json() == SIGNED_IN


@pytest.mark.parametrize("body", [{}, {"code": ""}, {"code": "  "},
                                  {"code": GOOD, "recovery_code": RECOVERY}])
def test_neither_or_both_codes_is_400_and_not_counted(client, enrolled, body):
    _password(client)
    for _ in range(6):
        assert_error(_code(client, **body), "totp_invalid", 400)
    assert _code(client, code=GOOD).get_json() == SIGNED_IN


def test_a_non_object_body_is_totp_invalid(client, enrolled):
    _password(client)
    assert_error(client.post("/api/v1/session/totp", json=["123456"]), "totp_invalid", 400)


def test_no_marker_is_totp_expired(client, enrolled):
    assert_error(_code(client, code=GOOD), "totp_expired", 400)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_an_expired_marker_is_totp_expired_and_cleared(client, enrolled):
    _password(client)
    with client.session_transaction() as s:
        s["totp_pending"] = {"u": "admin", "exp": int(time.time()) - 1}
    assert_error(_code(client, code=GOOD), "totp_expired", 400)
    with client.session_transaction() as s:
        assert "totp_pending" not in s


@pytest.mark.parametrize("marker", ["admin", {"u": "admin"}, {"exp": 4102444800},
                                    {"u": "admin", "exp": "later"}, {"u": 7, "exp": 4102444800},
                                    {"u": "admin", "exp": True}])
def test_a_malformed_marker_is_totp_expired(client, enrolled, marker):
    with client.session_transaction() as s:
        s["totp_pending"] = marker
    assert_error(_code(client, code=GOOD), "totp_expired", 400)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_five_wrong_codes_lock_the_step_with_429(client, enrolled):
    _password(client)
    for _ in range(5):
        assert_error(_code(client, code="000000"), "totp_invalid", 400)
    r = _code(client, code=GOOD)
    assert_error(r, "rate_limited", 429)
    assert int(r.headers["Retry-After"]) > 0


def test_a_good_password_does_not_lift_the_lock(client, enrolled):
    _password(client)
    for _ in range(5):
        _code(client, code="000000")
    assert _password(client).get_json() == {"step": "totp"}
    assert_error(_code(client, code=GOOD), "rate_limited", 429)


def test_2fa_disabled_while_pending_voids_the_marker(client, enrolled, monkeypatch):
    _password(client)
    monkeypatch.setattr(two_factor, "enrolled", lambda: False)
    assert_error(_code(client, code=GOOD), "totp_expired", 400)
    assert _password(client).get_json() == SIGNED_IN


def test_a_key_that_does_not_decrypt_is_503_not_500(client, enrolled, monkeypatch):
    def wrong_key(code):
        raise totp.TotpKeyMissing("ADMIN_TOTP_KEY does not decrypt the stored secret")
    monkeypatch.setattr(two_factor, "check_code", wrong_key)
    _password(client)
    assert_error(_code(client, code=GOOD), "unavailable", 503)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_the_key_removed_while_pending_is_503(client, enrolled, monkeypatch):
    _password(client)
    monkeypatch.setattr(two_factor, "key_available", lambda: False)
    assert_error(_code(client, code=GOOD), "unavailable", 503)
    assert client.get("/api/v1/session").get_json() == SIGNED_OUT


def test_a_viewer_session_cannot_post_a_code_into_an_admin_session(enrolled, viewer_client):
    client, _row = viewer_client
    assert_error(_code(client, code=GOOD), "totp_expired", 400)
    assert client.get("/api/v1/session").get_json()["role"] == "viewer"


def test_the_second_step_is_outside_the_role_check():
    assert "/api/v1/session/totp" in access.EXEMPT_PATHS
    assert access.check_access({"role": "viewer"}, "POST", "/api/v1/session/totp")


# --- end to end on the real store (test database) --------------------------------

def test_real_enrolment_then_two_step_sign_in_and_replay(client, monkeypatch):
    from cryptography.fernet import Fernet

    from swingbot.admin import totp

    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ADMIN_TOTP_KEY", key)   # V272-30 reads os.environ at call time
    assert _password(client).get_json() == SIGNED_IN
    secret_b32 = client.post("/api/v1/system/security/totp/enrol").get_json()["secret_b32"]
    secret = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    step = int(time.time()) // totp.STEP_S
    assert client.post("/api/v1/system/security/totp/confirm",
                       json={"code": totp.code_at(secret, step)}).status_code == 200
    client.delete("/api/v1/session")

    assert _password(client).get_json() == {"step": "totp"}
    later = totp.code_at(secret, step + 1)   # the confirm claimed `step`; +1 is in the window
    assert _code(client, code=later).get_json() == SIGNED_IN
    client.delete("/api/v1/session")
    _password(client)
    assert_error(_code(client, code=later), "totp_invalid", 400)   # replay refused
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Expected: FAIL — `/api/v1/session/totp` answers 404/405, `access.EXEMPT_PATHS` lacks it.

- [ ] **Step 3: Exempt the second step**

In `swingbot/admin/access.py`:

```python
#: The sign-in door: every principal (and none) may read, open and close it.
#: v272 C2: the TOTP second step is part of the door -- it runs before any
#: principal exists and is never @require_auth.
EXEMPT_PATHS: frozenset[str] = frozenset({"/api/v1/session", "/api/v1/session/totp"})
```

In `tests/admin/access_expectations.py`, add `(f"{V1}/session/totp", "POST")` to `_PUBLIC` after the three `/session` rows (`test_access_contract.py` classifies an exempt path as public).

- [ ] **Step 4: The route in `swingbot/admin/api_v1/session.py`**

Add `from typing import Callable` and `from swingbot.admin import totp` to the imports (`totp.TotpKeyMissing`, V272-28: `check_code` raises it when the key is wrong, not only when it is missing). Helpers:

- `_expired()` — `session.pop(_PENDING_KEY, None)`; return `error("totp_expired", "The sign-in step expired. Enter your password again.", 400)`.
- `_pending_username() -> str | None` — the marker's `u` when the marker is a `dict` whose `u` is a `str` and whose `exp` is an `int` that is not a `bool` and `time.time() < exp`; otherwise None. Split the type checks into `_marker_fields(marker) -> tuple[str, int] | None` if the function nears complexity 8.
- `_verifier(payload) -> Callable[[], bool] | None` — a non-`dict` payload is `{}`; `code` and `recovery` are `str(payload.get(...) or "").strip()`; exactly one non-empty → `lambda: two_factor.check_code(code)` or `lambda: two_factor.check_recovery_code(recovery)`; none or both → None.

The route:

```python
@api_v1.route("/session/totp", methods=["POST"])
def session_totp():
    """The admin's second sign-in step (v272 C2). Deliberately NOT
    @require_auth and in access.EXEMPT_PATHS: no principal exists yet.
    Every refusal is a 400/429/503, never 401 -- a 401 makes the SPA expire
    its session store and reset the login form."""
    username = _pending_username()
    if username is None:
        return _expired()
    state = totp_state()
    if state == TOTP_OFF:
        return _expired()
    if state == TOTP_UNAVAILABLE:
        return _unavailable()
    verify = _verifier(request.get_json(silent=True))
    if verify is None:
        return error("totp_invalid", "Enter the 6-digit code or one recovery code.", 400)
    try:
        outcome = login_limiter.attempt_totp(two_factor.ACCOUNT, verify)
    except totp.TotpKeyMissing:   # a wrong or unusable key: V272-28's one exception
        return _unavailable()
    if outcome.retry_after is not None:
        return rate_limited(outcome.retry_after)
    if not outcome.ok:
        return error("totp_invalid", "That code is not valid.", 400)
    return _start_session(_app.issue_admin_session(username))
```

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Expected: PASS, `0 failed` (the end-to-end test needs the replica: `/replicate-prod-db` ran in V272-31).

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`, then `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: PASS each.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `session_totp` under 11.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/api_v1/session.py swingbot/admin/access.py tests/admin/access_expectations.py tests/admin_security/test_totp_login.py
git commit -m "feat(v272): POST /api/v1/session/totp completes the admin sign-in behind the TOTP limiter (V272-31b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-32: Regenerate recovery codes or disable 2FA, each behind a fresh code

**Model:** sonnet — two admin routes over V272-30's store with one shared gate (enrolled, key, fresh TOTP code through the TOTP limiter); the patterns all exist in V272-31b.

(Split at write time for the 20 KB task cap: `scripts/ops/reset_admin_totp.py` and `scripts/ops/rotate_totp_key.py` are V272-32b, directly below.)

**Files:**
- Modify: `swingbot/admin/two_factor.py` (created by V272-30; add `regenerate_recovery_codes`, `disable`)
- Modify: `swingbot/admin/api_v1/security.py` (created by V272-30b; add `_fresh_code_refusal` and two routes)
- Modify: `tests/admin/access_expectations.py` (two `_ADMIN_WRITES` rows)
- Create: `tests/admin_security/test_totp_manage.py` (suite `admin-security`)

**Interfaces:**
- Consumes: `two_factor.ACCOUNT`, `enrolled()`, `key_available()`, `check_code(code)` (claims the step), `check_recovery_code(code)`, `new_recovery_codes() -> tuple[list[str], list[str]]` (codes, scrypt hashes), `status() -> dict`, `admin_totp_repo()` with `.replace_recovery(hashes)` and `.disable()`, routes `POST /api/v1/system/security/totp/enrol` → `{"secret_b32", ...}` and `POST /api/v1/system/security/totp/confirm` `{"code"}` → `{"recovery_codes": [...]}` (all V272-30); `totp.code_at`, `totp.STEP_S` (V272-28); `login_limiter.attempt_totp` (V272-29); `auth.rate_limited`, `auth.require_auth`, `api_v1.error`; fixtures `client`, `logged_in`, `viewer_client` (V272-1).
- Produces: `two_factor.regenerate_recovery_codes() -> list[str]` (ten new codes, the old ones stop working); `two_factor.disable() -> None`; `POST /api/v1/system/security/recovery-codes` body `{"code"}` → 200 `{"recovery_codes": [...]}`; `DELETE /api/v1/system/security/totp` body `{"code"}` → 200 `two_factor.status()`. Shared refusals: 409 `not_enrolled`, 503 `unavailable`, 400 `totp_invalid` (missing, wrong or replayed code; a recovery code is not accepted here), 429 `rate_limited` + `Retry-After`. Admin session only: the `/api/v1/system` prefix makes a viewer 403 (V272-35's `TOKEN_NEVER` covers tokens). V272-38 adds the `recovery_regenerate` / `totp_disable` events to these routes; V272-40 (SPA) calls them.

**Rules (spec C2: "regenerate or disable needs a fresh code"):** the fresh code is a current TOTP code, checked by `check_code`, so the code that just signed the admin in is a replay and refused. It goes through `attempt_totp` (the same IP + account lock as the sign-in step) so a stolen session cannot brute-force it. Never 401 for a wrong code (the SPA would expire the session).

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_totp_manage.py`:

```python
"""V272-32 (spec C2): regenerate recovery codes or disable 2FA, each behind a
fresh TOTP code. V272-32b appends the reset script's tests."""
import base64
import time

import pytest

from swingbot.admin import totp, two_factor
from tests.admin.api_v1_contract import assert_error

GOOD = "123456"
REGEN = "/api/v1/system/security/recovery-codes"
TOTP = "/api/v1/system/security/totp"
NEW_CODES = [f"code-{i:02d}" for i in range(10)]


@pytest.fixture
def manage(logged_in, monkeypatch):
    """An admin session (signed in while 2FA was off), then 2FA faked on."""
    calls = {"regenerate": 0, "disable": 0}

    def regenerate():
        calls["regenerate"] += 1
        return list(NEW_CODES)

    def disable():
        calls["disable"] += 1

    monkeypatch.setattr(two_factor, "enrolled", lambda: True)
    monkeypatch.setattr(two_factor, "key_available", lambda: True)
    monkeypatch.setattr(two_factor, "check_code", lambda code: code == GOOD)
    monkeypatch.setattr(two_factor, "regenerate_recovery_codes", regenerate)
    monkeypatch.setattr(two_factor, "disable", disable)
    monkeypatch.setattr(two_factor, "status", lambda: {"enrolled": False})
    return logged_in, calls


def _regen(client, **body):
    return client.post(REGEN, json=body)


def _disable(client, **body):
    return client.delete(TOTP, json=body)


def test_a_fresh_code_regenerates_ten_codes(manage):
    client, calls = manage
    r = _regen(client, code=GOOD)
    assert r.status_code == 200 and r.get_json() == {"recovery_codes": NEW_CODES}
    assert calls["regenerate"] == 1


def test_a_fresh_code_disables_2fa(manage):
    client, calls = manage
    r = _disable(client, code=GOOD)
    assert r.status_code == 200 and r.get_json() == {"enrolled": False}
    assert calls["disable"] == 1


@pytest.mark.parametrize("send", [_regen, _disable])
def test_a_wrong_code_changes_nothing(manage, send):
    client, calls = manage
    assert_error(send(client, code="000000"), "totp_invalid", 400)
    assert calls == {"regenerate": 0, "disable": 0}


@pytest.mark.parametrize("body", [{}, {"code": ""}, {"recovery_code": "abcd-efgh-ijkl"}])
def test_a_missing_code_is_400_and_not_counted(manage, body):
    client, calls = manage
    for _ in range(6):
        assert_error(_regen(client, **body), "totp_invalid", 400)
    assert _regen(client, code=GOOD).status_code == 200


def test_a_non_object_body_is_totp_invalid(manage):
    client, _calls = manage
    assert_error(client.post(REGEN, json=["123456"]), "totp_invalid", 400)


def test_five_wrong_codes_lock_both_routes(manage):
    client, calls = manage
    for _ in range(5):
        _regen(client, code="000000")
    assert_error(_disable(client, code=GOOD), "rate_limited", 429)
    assert calls["disable"] == 0


@pytest.mark.parametrize("send", [_regen, _disable])
def test_not_enrolled_is_409(manage, monkeypatch, send):
    client, _calls = manage
    monkeypatch.setattr(two_factor, "enrolled", lambda: False)
    assert_error(send(client, code=GOOD), "not_enrolled", 409)


@pytest.mark.parametrize("send", [_regen, _disable])
def test_no_key_is_503(manage, monkeypatch, send):
    client, _calls = manage
    monkeypatch.setattr(two_factor, "key_available", lambda: False)
    assert_error(send(client, code=GOOD), "unavailable", 503)


def test_a_key_that_does_not_decrypt_is_503(manage, monkeypatch):
    client, calls = manage

    def wrong_key(code):
        raise totp.TotpKeyMissing("ADMIN_TOTP_KEY does not decrypt the stored secret")
    monkeypatch.setattr(two_factor, "check_code", wrong_key)
    assert_error(_disable(client, code=GOOD), "unavailable", 503)
    assert calls["disable"] == 0


@pytest.mark.parametrize("send", [_regen, _disable])
def test_a_viewer_is_403(viewer_client, send):
    client, _row = viewer_client
    assert_error(send(client, code=GOOD), "forbidden", 403)


@pytest.mark.parametrize("send", [_regen, _disable])
def test_anonymous_is_401(client, send):
    assert_error(send(client, code=GOOD), "auth", 401)


# --- the real store (test database) ------------------------------------------------

def _enrol_real(client, monkeypatch):
    """Enrol through V272-30's routes; returns (secret, confirmed step, codes)."""
    from cryptography.fernet import Fernet

    from swingbot.admin import totp

    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ADMIN_TOTP_KEY", key)   # V272-30 reads os.environ at call time
    secret_b32 = client.post("/api/v1/system/security/totp/enrol").get_json()["secret_b32"]
    secret = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    step = int(time.time()) // totp.STEP_S
    r = client.post("/api/v1/system/security/totp/confirm",
                    json={"code": totp.code_at(secret, step)})
    assert r.status_code == 200
    return secret, step, r.get_json()["recovery_codes"]


def test_regenerating_retires_the_old_codes(logged_in, monkeypatch):
    from swingbot.admin import totp

    secret, step, old = _enrol_real(logged_in, monkeypatch)
    r = _regen(logged_in, code=totp.code_at(secret, step + 1))
    new = r.get_json()["recovery_codes"]
    assert r.status_code == 200 and len(new) == 10 and not set(new) & set(old)
    assert two_factor.check_recovery_code(old[0]) is False
    assert two_factor.check_recovery_code(new[0]) is True


def test_the_confirm_code_is_not_fresh(logged_in, monkeypatch):
    from swingbot.admin import totp

    secret, step, _codes = _enrol_real(logged_in, monkeypatch)
    assert_error(_disable(logged_in, code=totp.code_at(secret, step)), "totp_invalid", 400)
    assert two_factor.enrolled() is True


def test_disabling_turns_2fa_off(logged_in, monkeypatch):
    from swingbot.admin import totp

    secret, step, _codes = _enrol_real(logged_in, monkeypatch)
    assert _disable(logged_in, code=totp.code_at(secret, step + 1)).status_code == 200
    assert two_factor.enrolled() is False
    assert two_factor.status()["enrolled"] is False
```

If V272-30b's confirm route names the code list differently than `recovery_codes`, read its key.

In `tests/admin/access_expectations.py`, add `("/system/security/recovery-codes", "POST")` and `("/system/security/totp", "DELETE")` to `_ADMIN_WRITES`.

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (the real-store tests and `logged_in` reach the shared `swing-db` replica).

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_manage.py`
Expected: FAIL — both routes 404/405 and `two_factor.regenerate_recovery_codes` / `disable` missing.

- [ ] **Step 3: `swingbot/admin/two_factor.py`**

```python
def regenerate_recovery_codes() -> list[str]:
    """Ten new recovery codes, shown once; the old ones stop working (spec C2).
    The caller has already checked a fresh TOTP code."""
    codes, hashes = new_recovery_codes()
    admin_totp_repo().replace_recovery(hashes)
    return codes


def disable() -> None:
    """Turn the admin's 2FA off (the caller checked a fresh code; the reset
    script is the other caller)."""
    admin_totp_repo().disable()
```

Reach the repository the same way V272-30's functions in this module do (if they call another accessor name, use it).

- [ ] **Step 4: The routes in `swingbot/admin/api_v1/security.py`**

Make sure the module imports `request`, `jsonify`, `from swingbot.admin import login_limiter, totp, two_factor`, `from . import api_v1, error` and `from .auth import rate_limited, require_auth` (add what V272-30 did not).

```python
def _fresh_code_refusal(payload):
    """None when `payload` carries a fresh TOTP code for an enrolled admin;
    otherwise the refusal response (spec C2: regenerate and disable need a
    fresh code). Never 401: the SPA would expire the admin's session."""
    if not two_factor.enrolled():
        return error("not_enrolled", "Two-factor sign-in is not on.", 409)
    if not two_factor.key_available():
        return error("unavailable", "Two-factor sign-in is unavailable: "
                     "ADMIN_TOTP_KEY is missing on the server.", 503)
    code = str((payload if isinstance(payload, dict) else {}).get("code") or "").strip()
    if not code:
        return error("totp_invalid", "Enter the current 6-digit code.", 400)
    try:
        outcome = login_limiter.attempt_totp(two_factor.ACCOUNT,
                                             lambda: two_factor.check_code(code))
    except totp.TotpKeyMissing:   # a key that does not decrypt the stored secret
        return error("unavailable", "Two-factor sign-in is unavailable: "
                     "ADMIN_TOTP_KEY does not decrypt the stored secret.", 503)
    if outcome.retry_after is not None:
        return rate_limited(outcome.retry_after)
    if not outcome.ok:
        return error("totp_invalid", "That code is not valid. Wait for the next one.", 400)
    return None


@api_v1.route("/system/security/recovery-codes", methods=["POST"])
@require_auth
def security_recovery_codes():
    refusal = _fresh_code_refusal(request.get_json(silent=True))
    if refusal is not None:
        return refusal
    return jsonify({"recovery_codes": two_factor.regenerate_recovery_codes()})


@api_v1.route("/system/security/totp", methods=["DELETE"])
@require_auth
def security_totp_disable():
    refusal = _fresh_code_refusal(request.get_json(silent=True))
    if refusal is not None:
        return refusal
    two_factor.disable()
    return jsonify(two_factor.status())
```

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_manage.py`
Expected: PASS, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: PASS (both new rules classified `admin`).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_fresh_code_refusal` about 8).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/two_factor.py swingbot/admin/api_v1/security.py tests/admin/access_expectations.py tests/admin_security/test_totp_manage.py
git commit -m "feat(v272): regenerate recovery codes or disable 2FA behind a fresh TOTP code (V272-32)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-32b: `reset_admin_totp.py` and `rotate_totp_key.py`

**Model:** sonnet — two small ops scripts in `set_admin_password.py`'s mould; the rotation's write order (`.env` first, compare-and-set in the database, `.env` restored on a miss) is the part to review.

(Split from V272-32 for the 20 KB task cap.)

**Files:**
- Create: `scripts/ops/reset_admin_totp.py`
- Create: `scripts/ops/rotate_totp_key.py`
- Create: `tests/admin_security/test_rotate_totp_key.py` (suite `admin-security`)
- Modify: `tests/admin_security/test_totp_manage.py` (created by V272-32; append the reset script's tests)

**Interfaces:**
- Consumes: `admin_totp_repo() -> AdminTotpRepository` (`account` attribute `"admin"`, `.get()` → row dict with `secret_enc` or None, `.disable() -> bool` deletes the row, base `Repository.patch(key, changes, *, where=...)` → row or None, `.table`; V272-30); `two_factor.enrolled()` (V272-30); `totp.encrypt_secret(secret: bytes, key: str) -> str`, `totp.decrypt_secret(token: str, key: str) -> bytes` (raises `totp.TotpKeyMissing` for an empty, malformed or wrong key), `totp.new_secret() -> bytes` (V272-28); `set_admin_password.rewrite_env_line(text, key, value) -> str` (V272-25, importable as `scripts.ops.set_admin_password`); `helpers._write_in_place(path: str, text: str)` (V272-14); `env_snapshot.snapshot_quietly(env_path: str) -> bool`; `config.ENV_PATH`; `schema.admin_totp`.
- Produces: `reset_admin_totp.main(argv=None, *, ask=input, repo=None) -> int` (`--yes` skips the typed confirmation; prints `ok`); `reset_admin_totp.CONFIRM = "RESET"`; `rotate_totp_key.reencrypt(token: str, old_key: str, new_key: str) -> str` (`ValueError` when `old_key` does not decrypt `token`); `rotate_totp_key.main(argv=None, *, new_key=None, repo=None) -> int` (`--env-path`; prints `ok`; never prints a key); `rotate_totp_key.KEY = "ADMIN_TOTP_KEY"`. V272-33 adds the epoch bump to `reset_admin_totp.main`; V272-42 runs `rotate_totp_key.py` on production (B5 row 7) and may use it to set the first key (no stored secret → the key is just written).

**Rotation rules (spec B5 row 7: "re-encrypts with old+new key … keep the old key until verified, `.env.bak`"):**
- The old key is read from the `.env` file being rewritten (`dotenv_values`), not `os.environ`, so what is replaced is what was read. The new key is `Fernet.generate_key()` unless the caller passes one; it is never printed or passed through argv.
- Order: re-encrypt in memory (a wrong old key stops here, nothing written) → snapshot, `.env.bak` = old text (the old key kept until verified), `.env` rewritten in place → compare-and-set the row (`secret_enc` still the value read). A guard miss or a database error restores `.env` from the old text (a miss returns 1, an error re-raises).
- A stored secret with an empty key in `.env` is refused (exit 1, nothing written): only `reset_admin_totp.py` gets out of that state.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_rotate_totp_key.py`:

```python
"""V272-32b (spec B5 row 7): scripts/ops/rotate_totp_key.py re-encrypts the
admin's TOTP secret under a new ADMIN_TOTP_KEY and writes that key to .env in
place, keeping the old one in .env.bak until the operator has verified."""
import pytest
from cryptography.fernet import Fernet
from dotenv import dotenv_values

from scripts.ops import rotate_totp_key as rtk
from swingbot.admin import totp
from swingbot.core.db.schema import admin_totp


class FakeRepo:
    table = admin_totp
    account = "admin"

    def __init__(self, secret_enc=None, *, swap=True, boom=False):
        self.row = {"secret_enc": secret_enc} if secret_enc else None
        self.swap, self.boom, self.patches = swap, boom, []

    def get(self, *, conn=None):
        return self.row

    def patch(self, key, changes, *, conn=None, where=None):
        self.patches.append((key, changes))
        if self.boom:
            raise RuntimeError("database down")
        if not self.swap:
            return None
        self.row = {**self.row, **changes}
        return self.row


@pytest.fixture(autouse=True)
def _no_snapshot(monkeypatch):
    """snapshot_quietly writes a backups/env version beside the real .env."""
    monkeypatch.setattr(rtk.env_snapshot, "snapshot_quietly", lambda path: True)


def _env(tmp_path, key):
    path = tmp_path / ".env"
    path.write_text(f"X=1\nADMIN_TOTP_KEY='{key}'\nY=2\n", encoding="utf-8")
    return path


def _key():
    return Fernet.generate_key().decode()


def test_reencrypt_moves_the_secret_to_the_new_key():
    secret, old, new = totp.new_secret(), _key(), _key()
    token = rtk.reencrypt(totp.encrypt_secret(secret, old), old, new)
    assert totp.decrypt_secret(token, new) == secret
    with pytest.raises(totp.TotpKeyMissing):
        totp.decrypt_secret(token, old)


def test_reencrypt_with_the_wrong_old_key_is_a_value_error():
    token = totp.encrypt_secret(totp.new_secret(), _key())
    with pytest.raises(ValueError):
        rtk.reencrypt(token, _key(), _key())


def test_main_rotates_the_key_and_keeps_the_old_one_in_bak(tmp_path, capsys):
    secret, old = totp.new_secret(), _key()
    path, repo = _env(tmp_path, old), FakeRepo(totp.encrypt_secret(secret, old))
    assert rtk.main(["--env-path", str(path)], repo=repo) == 0
    new = dotenv_values(path)["ADMIN_TOTP_KEY"]
    assert new != old and totp.decrypt_secret(repo.row["secret_enc"], new) == secret
    assert dotenv_values(str(path) + ".bak")["ADMIN_TOTP_KEY"] == old
    assert path.read_text(encoding="utf-8").startswith("X=1\n") and "Y=2" in path.read_text()
    out = capsys.readouterr()
    assert out.out == "ok\n" and old not in out.out + out.err and new not in out.out + out.err


def test_main_takes_a_given_new_key(tmp_path):
    old, new = _key(), _key()
    path = _env(tmp_path, old)
    repo = FakeRepo(totp.encrypt_secret(totp.new_secret(), old))
    assert rtk.main(["--env-path", str(path)], new_key=new, repo=repo) == 0
    assert dotenv_values(path)["ADMIN_TOTP_KEY"] == new


def test_nothing_enrolled_just_writes_a_key(tmp_path):
    path = tmp_path / ".env"
    path.write_text("X=1\n", encoding="utf-8")
    repo = FakeRepo()
    assert rtk.main(["--env-path", str(path)], repo=repo) == 0
    assert Fernet(dotenv_values(path)["ADMIN_TOTP_KEY"].encode())
    assert repo.patches == []


def test_a_stored_secret_with_an_empty_key_is_refused(tmp_path):
    path = _env(tmp_path, "")
    before = path.read_text(encoding="utf-8")
    assert rtk.main(["--env-path", str(path)], repo=FakeRepo("gAAAA-stored")) == 1
    assert path.read_text(encoding="utf-8") == before and not (tmp_path / ".env.bak").exists()


def test_a_wrong_old_key_writes_nothing(tmp_path):
    path = _env(tmp_path, _key())
    before = path.read_text(encoding="utf-8")
    repo = FakeRepo(totp.encrypt_secret(totp.new_secret(), _key()))
    assert rtk.main(["--env-path", str(path)], repo=repo) == 1
    assert path.read_text(encoding="utf-8") == before and repo.patches == []


def test_a_guard_miss_restores_env(tmp_path):
    old = _key()
    path = _env(tmp_path, old)
    before = path.read_text(encoding="utf-8")
    repo = FakeRepo(totp.encrypt_secret(totp.new_secret(), old), swap=False)
    assert rtk.main(["--env-path", str(path)], repo=repo) == 1
    assert path.read_text(encoding="utf-8") == before


def test_a_database_error_restores_env_and_raises(tmp_path):
    old = _key()
    path = _env(tmp_path, old)
    before = path.read_text(encoding="utf-8")
    repo = FakeRepo(totp.encrypt_secret(totp.new_secret(), old), boom=True)
    with pytest.raises(RuntimeError):
        rtk.main(["--env-path", str(path)], repo=repo)
    assert path.read_text(encoding="utf-8") == before


def test_a_missing_env_file_is_1(tmp_path):
    assert rtk.main(["--env-path", str(tmp_path / "nope.env")], repo=FakeRepo()) == 1


def test_rotation_on_the_real_store(tmp_path):
    from swingbot.core.db.repositories.admin_totp import admin_totp_repo

    secret, old = totp.new_secret(), _key()
    admin_totp_repo().start_enrolment(totp.encrypt_secret(secret, old))
    path = _env(tmp_path, old)
    assert rtk.main(["--env-path", str(path)]) == 0
    new = dotenv_values(path)["ADMIN_TOTP_KEY"]
    assert totp.decrypt_secret(admin_totp_repo().get()["secret_enc"], new) == secret
```

Append to `tests/admin_security/test_totp_manage.py`:

```python
# --- scripts/ops/reset_admin_totp.py (V272-32b) -------------------------------------

class _ResetRepo:
    def __init__(self):
        self.disabled = 0

    def disable(self, *, conn=None):
        self.disabled += 1
        return True


def test_reset_after_typing_reset(capsys):
    from scripts.ops import reset_admin_totp as rat

    repo = _ResetRepo()
    assert rat.main([], ask=lambda prompt: " RESET ", repo=repo) == 0
    assert repo.disabled == 1 and capsys.readouterr().out == "ok\n"


@pytest.mark.parametrize("typed", ["", "reset", "yes"])
def test_reset_without_the_word_changes_nothing(typed):
    from scripts.ops import reset_admin_totp as rat

    repo = _ResetRepo()
    assert rat.main([], ask=lambda prompt: typed, repo=repo) == 1
    assert repo.disabled == 0


def test_reset_yes_skips_the_prompt():
    from scripts.ops import reset_admin_totp as rat

    def never(prompt):
        raise AssertionError("asked")
    repo = _ResetRepo()
    assert rat.main(["--yes"], ask=never, repo=repo) == 0 and repo.disabled == 1


def test_reset_on_the_real_store(monkeypatch):
    from cryptography.fernet import Fernet

    from scripts.ops import reset_admin_totp as rat
    from swingbot.core.db.repositories.admin_totp import admin_totp_repo

    key = Fernet.generate_key().decode()
    monkeypatch.setenv("ADMIN_TOTP_KEY", key)
    admin_totp_repo().start_enrolment(totp.encrypt_secret(totp.new_secret(), key))
    admin_totp_repo().confirm([])
    assert two_factor.enrolled() is True
    assert rat.main(["--yes"]) == 0
    assert two_factor.enrolled() is False and admin_totp_repo().get() is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_rotate_totp_key.py`, then `python scripts/dev/testrun.py file tests/admin_security/test_totp_manage.py`
Expected: FAIL — `ModuleNotFoundError: scripts.ops.rotate_totp_key` / `reset_admin_totp`.

- [ ] **Step 3: Write `scripts/ops/reset_admin_totp.py`**

Module docstring (the operator's whole manual):

```python
"""Remove the admin's two-factor sign-in (spec C2: lost device and lost
recovery codes). Run like set_admin_password.py:

    docker compose run --rm -it --no-deps admin python scripts/ops/reset_admin_totp.py

It asks you to type RESET (or pass --yes), deletes the admin_totp row and
prints "ok". The next admin sign-in is password-only until 2FA is enrolled
again in System -> Security. Local: run it with the local .env loaded.
"""
```

Same `ROOT` / `sys.path` preamble as `set_admin_password.py`; `CONFIRM = "RESET"`; `_parse(argv)` with `--yes` (`store_true`). `main(argv=None, *, ask=input, repo=None) -> int`: unless `--yes`, `ask("Type RESET to remove the admin's two-factor sign-in: ").strip() != CONFIRM` → print `reset_admin_totp: not confirmed; nothing changed` to stderr and return 1; then `(repo or admin_totp_repo()).disable()`, print `ok`, return 0. `if __name__ == "__main__": raise SystemExit(main(sys.argv[1:]))`.

- [ ] **Step 4: Write `scripts/ops/rotate_totp_key.py`**

Docstring: what it does (the rules above), the command `docker compose run --rm -it --no-deps admin python scripts/ops/rotate_totp_key.py`, "verify an admin sign-in with a code, then delete `.env.bak`'s old key with the rest of the B5 row-7 checklist", "never prints a key". Same preamble as `set_admin_password.py`, then:

```python
from cryptography.fernet import Fernet  # noqa: E402
from dotenv import dotenv_values  # noqa: E402

from scripts.ops.set_admin_password import rewrite_env_line  # noqa: E402
from swingbot import config  # noqa: E402
from swingbot.admin import totp  # noqa: E402
from swingbot.admin.helpers import _write_in_place  # noqa: E402
from swingbot.core.db.repositories.admin_totp import admin_totp_repo  # noqa: E402
from swingbot.core.infra import env_snapshot  # noqa: E402

KEY = "ADMIN_TOTP_KEY"


def reencrypt(token: str, old_key: str, new_key: str) -> str:
    """`token` decrypted with `old_key`, encrypted with `new_key`."""
    try:
        secret = totp.decrypt_secret(token, old_key)
    except totp.TotpKeyMissing as exc:
        raise ValueError("the old ADMIN_TOTP_KEY does not decrypt the stored secret") from exc
    return totp.encrypt_secret(secret, new_key)


def _swap(repo, old_enc: str, new_enc: str) -> bool:
    """Compare-and-set: only while the row still holds the secret we read."""
    changed = repo.patch(repo.account, {"secret_enc": new_enc},
                         where=repo.table.c.secret_enc == old_enc)
    return changed is not None


def _write_key(path: Path, old_text: str, key: str) -> None:
    env_snapshot.snapshot_quietly(str(path))
    _write_in_place(str(path) + ".bak", old_text)
    _write_in_place(str(path), rewrite_env_line(old_text, KEY, key))


def _store_new(repo, path: Path, old_text: str, stored: str, new_enc: str) -> bool:
    """Swap the row; on a miss or an error put the old .env back."""
    try:
        swapped = _swap(repo, stored, new_enc)
    except Exception:
        _write_in_place(str(path), old_text)
        raise
    if not swapped:
        _write_in_place(str(path), old_text)
    return swapped
```

and `_fail(message) -> int` (prints `rotate_totp_key: <message>` to stderr, returns 1), `_parse(argv)` (`--env-path`, default `config.ENV_PATH`), and

`main(argv=None, *, new_key=None, repo=None) -> int`, in order: missing file → `_fail("<path> does not exist; nothing written")`; read the text with `open(path, encoding="utf-8", newline="")`; `old_key = dotenv_values(path).get(KEY) or ""`; `repo = repo or admin_totp_repo()`; `stored = (repo.get() or {}).get("secret_enc") or ""`; stored and no old key → `_fail("ADMIN_TOTP_KEY is empty but a secret is stored; run reset_admin_totp.py")`; `key = new_key or Fernet.generate_key().decode()`; `new_enc = reencrypt(stored, old_key, key) if stored else ""` (`ValueError` → `_fail(str(exc) + "; nothing written")`); `_write_key(...)`; stored and not `_store_new(...)` → `_fail("the stored secret changed meanwhile; .env restored, nothing rotated")`; print `ok`, return 0. Split further if `main` passes complexity 10.

- [ ] **Step 5: Run the tests**

Run `/replicate-prod-db` first if this session has not (the two real-store tests).

Run: `python scripts/dev/testrun.py file tests/admin_security/test_rotate_totp_key.py`, then `python scripts/dev/testrun.py file tests/admin_security/test_totp_manage.py`
Expected: PASS each, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/reset_admin_totp.py scripts/ops/rotate_totp_key.py tests/admin_security/test_rotate_totp_key.py tests/admin_security/test_totp_manage.py
git commit -m "feat(v272): reset_admin_totp.py and rotate_totp_key.py for lost devices and key rotation (V272-32b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

