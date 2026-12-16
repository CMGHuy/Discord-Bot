# v272 Security hardening — Part 10: Basic removed, scripts on tokens, security events at every call site

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md`](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C3, C4; Testing; Decisions 8, 9)

**Index:** [`2026-12-11-v272-security-hardening_0-index.md`](2026-12-11-v272-security-hardening_0-index.md) — Goal, Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there; every task below implicitly includes its Global Constraints. **Commit steps carry a single subject line, no trailer** (partner's rule, overrides the Global Constraints' `Co-Authored-By` line).

Tasks: V272-36 (HTTP Basic out of all four readers; the `auth` fixture becomes a Bearer token), V272-37 / V272-37b (the Python and the browser scripts sign in with an API token), V272-38 (a security event at every call site, and the route that lists them). They build on part 9's contracts (V272-33 session epoch, V272-34 token store, V272-35 Bearer principal and scope), taken from the index ledger.

Worktree: `.claude/worktrees/v272-security-hardening`. Every path below is relative to it.

**What changes for the test suites.** After V272-36 the fixture `auth` is an *admin-scope API token*. Every token is refused on every mutating route (`access.TOKEN_ADMIN_ALLOW` is GET/HEAD only, and the viewer rule mutates nothing), so a test that **writes** signs in with a session: the existing `logged_in` fixture, or the new `sign_in_admin(client)` fixture for a client the test built itself. A test that only reads keeps `headers=auth`. Minting needs the `api_tokens` table, so every test that takes `auth` needs the database: run `/replicate-prod-db` first.

**No push between V272-36 and V272-37:** the CI SPA smoke (`deploy.yml` "SPA smoke test") still signs in over Basic until V272-37 moves `smoke_spa.py --user/--password` onto `POST /api/v1/session`.

# Phase 10 — Basic removed, scripts on tokens, security events

### Task V272-36: The `auth` fixture becomes an API token; writes move to sessions; every route classified for tokens

**Model:** opus — a fixture ~20 test files lean on changes credential class, the write call sites must be found exhaustively, and the classification test is the CI guard that keeps tokens away from every write.

(Split at write time for the 20 KB cap: removing Basic from the four readers, the `login_limiter.attempt` deletion and the Basic tests are V272-36b, directly below. This order keeps every commit green: after this task no test sends Basic, so V272-36b can delete it.)

**Files:**
- Create: `tests/admin_security/test_token_route_classification.py`
- Modify: `tests/admin/conftest.py` (module docstring; `auth` :141-144; new fixture `sign_in_admin` after it; `viewer_client` docstring :202-209; drop `import base64` if nothing else uses it)
- Modify: `tests/admin/test_api_ext_brake.py`, `tests/admin/test_api_v1_preferences.py`, `tests/admin/test_preferences_db.py`, `tests/admin/test_scan_flags_stage.py`, `tests/admin/test_tuning_proposals_db.py`, `tests/admin/test_api_v1_users.py`, `tests/admin/test_viewer_sessions.py`, `tests/admin/test_admin_freshness.py`, `tests/admin/test_access.py` (writes and token-never reads move to a session; one Basic header becomes `auth`)

**Interfaces:**
- Consumes: `api_tokens.mint(name: str, scope: str, expires_days: int, created_by: str) -> tuple[str, dict]`, `api_tokens.DEFAULT_DAYS` (V272-34); Bearer resolution in `app.resolve_principal`, `access.TOKEN_NEVER: tuple[str, ...]`, `access.TOKEN_ADMIN_ALLOW: tuple[tuple[str, str], ...]`, `access.token_allowed(scope: str, method: str, path: str) -> bool` (V272-35); `access.check_access(principal, method, path)`, `access.EXEMPT_PATHS` (existing).
- Produces: fixture `auth` → `{"Authorization": "Bearer <token>"}` for one **admin-scope** token minted in the test database (name kept, so the ~80 read call sites stay; needs the DB); fixture `sign_in_admin` → a callable `(client) -> client` that signs `client` in as the `.env` admin over `POST /api/v1/session` and asserts 200. V272-36b and V272-38 rely on both.

- [ ] **Step 1: Write the failing classification test**

Create `tests/admin_security/test_token_route_classification.py`:

```python
"""V272-36 (spec C3, Testing): every rule on app.url_map is classified for API
tokens. The read scope is the viewer rule; the admin scope adds
access.TOKEN_ADMIN_ALLOW, which holds reads only, so no token writes anywhere.
DB-free on purpose: it runs in CI on every commit (DB tests are skipped there)."""
import re

import pytest

from swingbot.admin import access
from swingbot.admin import app as admin_module

READS = frozenset({"GET", "HEAD", "OPTIONS"})
#: (method, rule) pairs an admin-scope token may write to. Empty by decision
#: (index Handoff: TOKEN_ADMIN_ALLOW is GET/HEAD only). A row needs a spec
#: decision first; the read scope never writes.
TOKEN_WRITES_DECIDED: frozenset[tuple[str, str]] = frozenset()


def _sample(rule: str) -> str:
    """A concrete path for a rule: <int:...> -> 1, any other converter -> x."""
    return re.sub(r"<[^>]+>", "x", re.sub(r"<int:[^>]+>", "1", rule))


def _routes() -> list[tuple[str, str, str]]:
    found = set()
    for rule in admin_module.app.url_map.iter_rules():
        for method in (rule.methods or set()) - {"OPTIONS"}:
            found.add((method, rule.rule, rule.endpoint))
    return sorted(found)


def _never(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in access.TOKEN_NEVER)


ROUTES = _routes()
WRITES = [r for r in ROUTES if r[0] not in READS]
NEVER = [r for r in ROUTES if _never(_sample(r[1])) and _sample(r[1]) not in access.EXEMPT_PATHS]
V1_OTHER = [r for r in ROUTES if r[1].startswith("/api/v1/") and not _never(_sample(r[1]))]


def test_the_walk_found_the_app():
    assert len(WRITES) >= 30
    assert any(rule == "/api/v1/dashboard" for _m, rule, _e in ROUTES)
    assert {"/api/v1/users", "/api/v1/system/tokens"} <= {_sample(r[1]) for r in NEVER}


@pytest.mark.parametrize("method,rule,endpoint", WRITES)
def test_every_write_sits_behind_the_api_v1_access_hook(method, rule, endpoint):
    """access_hook.enforce_access is an api_v1 before_request: a write outside
    the blueprint would meet require_auth only, and a token would pass it."""
    assert rule.startswith("/api/v1/") and endpoint.startswith("api_v1."), (method, rule)


@pytest.mark.parametrize("method,rule,endpoint", WRITES)
def test_no_token_writes_unless_the_route_is_decided(method, rule, endpoint):
    path = _sample(rule)
    allowed = {scope for scope in ("read", "admin") if access.token_allowed(scope, method, path)}
    expected = {"admin"} if (method, rule) in TOKEN_WRITES_DECIDED else set()
    assert allowed == expected, f"{method} {rule}: refuse it, or decide it in TOKEN_WRITES_DECIDED"


def test_the_admin_allow_list_holds_reads_only():
    assert access.TOKEN_ADMIN_ALLOW
    assert {method for method, _prefix in access.TOKEN_ADMIN_ALLOW} <= {"GET", "HEAD"}


@pytest.mark.parametrize("method,rule,endpoint", NEVER)
def test_token_never_paths_refuse_both_scopes(method, rule, endpoint):
    path = _sample(rule)
    assert not access.token_allowed("read", method, path)
    assert not access.token_allowed("admin", method, path)


@pytest.mark.parametrize("method,rule,endpoint", V1_OTHER)
def test_the_read_scope_is_exactly_the_viewer_rule(method, rule, endpoint):
    path = _sample(rule)
    assert access.token_allowed("read", method, path) == access.check_access(
        {"role": "viewer"}, method, path)
```

- [ ] **Step 2: Run it**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_token_route_classification.py`
Expected: PASS once V272-35 is in (it pins V272-35's contract against the live url_map; a failure here is a V272-35 defect or a route this task must report, never a reason to widen `TOKEN_WRITES_DECIDED`).

- [ ] **Step 3: The fixtures in `tests/admin/conftest.py`**

Replace `auth`:

```python
@pytest.fixture
def auth(admin_app):
    """v272 C3: one admin-scope API token minted in the test database, as a
    Bearer header (Basic is gone). Reads only: no token may write
    (access.TOKEN_ADMIN_ALLOW is GET/HEAD), so a test that writes signs in with
    `logged_in` or `sign_in_admin`. Needs the DB: run /replicate-prod-db."""
    from swingbot.admin import api_tokens

    token, _row = api_tokens.mint("pytest", "admin", api_tokens.DEFAULT_DAYS, "admin")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def sign_in_admin():
    """Sign a test client in as the .env admin (session cookie) and return it.
    For a client the test built itself; `logged_in` is the same for `client`."""
    def _sign_in(test_client):
        response = test_client.post("/api/v1/session",
                                    json={"username": "admin", "password": "admin"})
        assert response.status_code == 200, response.get_json()
        return test_client
    return _sign_in
```

Module docstring: replace "and `auth` (a Basic Auth header matching the module's ADMIN_USERNAME/ADMIN_PASSWORD env-var defaults, both "admin")" with "and `auth` (a Bearer header for an admin-scope API token minted per test: reads only; writes use `logged_in` / `sign_in_admin`)". `viewer_client` docstring: replace the sentence "An admin Basic header (`auth`) still works on the same client for setup calls." with "Admin setup calls go through a second client (`sign_in_admin(admin_app.test_client())`)." Drop `import base64` when nothing else in the file uses it.

- [ ] **Step 4: Move every write, and every token-never read, off `auth`**

In each file below, the named tests take `logged_in` (or `sign_in_admin`) instead of `client, auth`, and their calls drop `headers=auth` — reads inside those tests included, since the session covers them:

| File | Change |
|---|---|
| `tests/admin/test_api_ext_brake.py` | `test_post_false_clears_a_tripped_brake`, `test_anything_but_on_false_is_refused_and_changes_nothing`, `test_a_write_failure_is_503` → `logged_in` |
| `tests/admin/test_api_v1_preferences.py` | every test that PUTs (`test_saved_preferences_are_returned`, `test_a_put_replaces_rather_than_merges`, `test_it_does_not_touch_env`, `test_a_non_object_blob_is_rejected`, `test_an_oversized_blob_is_rejected`, `test_a_rejected_write_leaves_the_previous_value`, `test_minimum_sample_round_trips_and_rejects_non_positive_values`, `test_watchlist_tags_round_trip_through_preferences`, `test_watchlist_tags_do_not_reach_the_watchlist`) → `logged_in` (keep `admin_app` where taken); `test_requires_auth` unchanged |
| `tests/admin/test_preferences_db.py` | `client_at(admin_app, sign_in_admin, tmp_path, monkeypatch, db_committed)` yields `sign_in_admin(admin_app.test_client())` (after `reset_engine()`); `_put(client, prefs)` and `_get(client)` lose the `auth` argument; both tests drop `auth` |
| `tests/admin/test_scan_flags_stage.py` | `client_at` takes `sign_in_admin` and yields `sign_in_admin(admin_app.test_client())`; both tests drop `auth` and `headers=auth` |
| `tests/admin/test_tuning_proposals_db.py` | `test_create_and_delete_endpoints_use_the_database(admin_app, sign_in_admin, db_stage)`: `client = sign_in_admin(admin_app.test_client())`, three calls drop `headers=auth` |
| `tests/admin/test_api_v1_users.py` | fixture `api(logged_in)` opens `logged_in.open(f"/api/v1{path}", method=method, **kwargs)`; docstring: "The .env admin's session: no API token may reach /users (access.TOKEN_NEVER)." |
| `tests/admin/test_viewer_sessions.py` | fixture `admin(admin_app, sign_in_admin)`: `other = sign_in_admin(admin_app.test_client())`, `other.open(f"/api/v1{path}", method=method, **kwargs)`; docstring: "A SECOND client signed in as the admin: the viewer's client carries the viewer cookie, and no API token may reach /users." |
| `tests/admin/test_admin_freshness.py` | fixture `client(admin_app, auth)`: `c.environ_base["HTTP_AUTHORIZATION"] = auth["Authorization"]` replaces the two Basic lines (the file only reads); drop `import base64` if unused |
| `tests/admin/test_access.py` | rename `test_basic_admin_reaches_admin_paths` → `test_an_admin_token_reads_admin_paths` (body unchanged: an admin-scope token GETs `/api/v1/system/settings`) |

`tests/admin/test_jobs.py::test_tuning_propose_404_for_bad_row_index` keeps `headers=auth`: `/tuning/propose` is no route any more and answers 404 to anyone.

Then prove nothing else writes with a token. Each command must print nothing but the `test_jobs.py` line:

```bash
git grep -nE "\.(post|put|patch|delete)\(.*headers=auth" -- tests
git grep -nE "method=.*headers=auth|headers=auth.*method=" -- tests
git grep -nE "(/users|/session|/system/security|/system/tokens).*headers=auth" -- tests
```

A hit in `tests/admin_security/` (a part 9 test, say) moves to `logged_in` the same way.

- [ ] **Step 5: Run the touched files and every file that takes `auth`**

Run `/replicate-prod-db` first (minting writes `api_tokens`; the shared `swing-db`).

```bash
for f in tests/admin_security/test_token_route_classification.py \
  tests/admin/test_access.py tests/admin/test_api_ext_brake.py tests/admin/test_api_v1_feed_posts.py \
  tests/admin/test_api_v1_intraday_trend.py tests/admin/test_api_v1_market_regime.py \
  tests/admin/test_api_v1_preferences.py tests/admin/test_api_v1_session.py tests/admin/test_api_v1_users.py \
  tests/admin/test_event_stream.py tests/admin/test_jobs.py tests/admin/test_preferences_db.py \
  tests/admin/test_scan_flags_stage.py tests/admin/test_trade_history_paging.py \
  tests/admin/test_tuning_proposals_db.py tests/admin/test_viewer_route_matrix.py \
  tests/admin/test_viewer_sessions.py tests/admin/test_admin_freshness.py \
  tests/admin_market/test_dashboard_market.py tests/admin_market/test_trades_market.py \
  tests/admin_perf/test_server_timing.py tests/admin_perf/test_conditional.py; do
  python scripts/dev/testrun.py file "$f" || echo "FAILED: $f"
done
```

Expected: no `FAILED:` line, each run `0 failed` and `0 xfailed`. A read that now answers 403 is a route V272-35 refuses tokens: switch that test to `logged_in`, never widen the token rules. The stream tests in `test_event_stream.py` now carry a token principal, which V272-35's revalidator re-checks each ping; that is expected.

- [ ] **Step 6: Commit**

```bash
git add tests/admin/conftest.py tests/admin/test_api_ext_brake.py tests/admin/test_api_v1_preferences.py tests/admin/test_preferences_db.py tests/admin/test_scan_flags_stage.py tests/admin/test_tuning_proposals_db.py tests/admin/test_api_v1_users.py tests/admin/test_viewer_sessions.py tests/admin/test_admin_freshness.py tests/admin/test_access.py tests/admin_security/test_token_route_classification.py
git commit -m "test(v272): auth fixture is an admin-scope API token, writes sign in, every route classified for tokens (V272-36)"
```

### Task V272-36b: HTTP Basic removed from all four readers

**Model:** opus — deleting an auth path from four places at once; the stream revalidator and the ETag principal must keep working for sessions and tokens while a Basic header becomes nothing at all.

**Files:**
- Create: `tests/admin_security/test_basic_refused.py`
- Modify: `swingbot/admin/app.py` (`require_auth` :233-266; module docstring :18-24; the cookie comments :80-82 and :88-90; the `login_limiter` import :52 when unused)
- Modify: `swingbot/admin/api_v1/auth.py` (`require_auth` :44-67; module docstring)
- Modify: `swingbot/admin/api_v1/conditional.py` (`_principal` :68-75)
- Modify: `swingbot/admin/events/stream.py` (`_revalidator` :83-88; `events` docstring :145)
- Modify: `swingbot/admin/login_limiter.py` (delete `attempt` :148-152; module docstring; `rate_limited_message` docstring)
- Modify (docstrings and comments only): `swingbot/admin/api_v1/__init__.py` :21, `swingbot/admin/access.py` (`check_access`), `swingbot/admin/api_v1/session.py` (the `session_create` limiter comment)
- Modify: `tests/admin/test_login_limiter.py`, `tests/admin/test_viewer_login.py`, `tests/admin/test_viewer_route_matrix.py`, `tests/admin/test_event_stream.py`, `tests/admin/test_api_v1_session.py`, `tests/admin_perf/test_conditional.py`

**Interfaces:**
- Consumes: fixtures `auth`, `sign_in_admin` (V272-36); `app.resolve_principal()` resolving sessions and Bearer tokens, `api_tokens.token_still_valid(token_id, now)`, the token branch V272-35 added to `stream._revalidator` and any token mapping it added to `conditional._principal` (V272-35); `login_limiter.Attempt` (kept: V272-29's `attempt_totp` returns it).
- Produces: `login_limiter.attempt` deleted; `stream._revalidator(snapshot: dict) -> Callable[[], bool]` (never None); `conditional._principal()` returns `(None, None, None)` without a principal. `tests/_contracts/v1_auth_door_contract.py` is unchanged: an anonymous call is still the `auth` 401.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_basic_refused.py`:

```python
"""V272-36b (spec C3, Decision 9): HTTP Basic is gone from all four readers --
app.require_auth, api_v1/auth.require_auth, conditional._principal and the
event stream. A Basic header is no credential: never a principal, never a
login-limiter attempt, never a 429. `client` reaches the test DB
(run /replicate-prod-db first)."""
import base64
import re
from pathlib import Path

import pytest
from flask import Flask
from tests.admin.api_v1_contract import assert_error

from swingbot.admin import login_limiter, principals
from swingbot.admin.api_v1 import conditional as cond

ADMIN = Path(__file__).resolve().parents[2] / "swingbot" / "admin"
READERS = ("app.py", "api_v1/auth.py", "api_v1/conditional.py", "events/stream.py")
BASIC_USE = re.compile(r"authorization\.(username|password)|auth\.(username|password)"
                       r"|login_limiter\.attempt\(|WWW-Authenticate\"\s*:")


def _basic(username: str, password: str) -> dict:
    token = base64.b64encode(f"{username}:{password}".encode()).decode("ascii")
    return {"Authorization": f"Basic {token}"}


@pytest.mark.parametrize("path", ["/api/v1/health", "/api/v1/dashboard",
                                  "/api/v1/system/settings", "/api/v1/events"])
def test_the_right_admin_password_over_basic_is_a_401(client, path):
    r = client.get(path, headers=_basic("admin", "admin"))
    assert_error(r, "auth", 401)
    assert "WWW-Authenticate" not in r.headers


def test_basic_never_counts_toward_the_login_limiter(client):
    for _ in range(10):
        assert_error(client.get("/api/v1/health", headers=_basic("admin", "wrong")), "auth", 401)
    assert len(login_limiter.LIMITER) == 0
    assert client.post("/api/v1/session",
                       json={"username": "admin", "password": "admin"}).status_code == 200


def test_viewer_credentials_over_basic_are_401_without_a_table_lookup(client, monkeypatch):
    looked_up = []
    monkeypatch.setattr(principals, "authenticate_viewer", lambda *a: looked_up.append(a))
    r = client.get("/api/v1/health", headers=_basic("viewer1", "viewer-password-1"))
    assert_error(r, "auth", 401)
    assert looked_up == []


def test_app_require_auth_hands_a_basic_caller_to_the_spa(admin_app):
    from swingbot.admin import app as app_mod

    view = app_mod.require_auth(lambda: "ok")
    with admin_app.test_request_context("/", headers=_basic("admin", "admin")):
        r = admin_app.make_response(view())
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard")
    assert "WWW-Authenticate" not in r.headers


def test_the_etag_principal_ignores_a_basic_header(monkeypatch):
    from swingbot.admin import app as app_mod

    monkeypatch.setattr(app_mod, "resolve_principal", lambda: None)
    with Flask(__name__).test_request_context("/", headers=_basic("bot", "pw")):
        assert cond._principal() == (None, None, None)


def test_a_token_and_a_session_still_read(client, auth):
    assert client.get("/api/v1/health", headers=auth).status_code == 200
    client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
    assert client.get("/api/v1/health").status_code == 200


@pytest.mark.parametrize("name", READERS)
def test_no_reader_parses_basic_credentials(name):
    assert not BASIC_USE.search((ADMIN / name).read_text(encoding="utf-8")), name


def test_the_basic_gate_is_deleted_and_the_attempt_shape_stays():
    assert not hasattr(login_limiter, "attempt")
    assert login_limiter.Attempt(True).ok is True   # attempt_totp (V272-29) returns it
```

- [ ] **Step 2: Run it to verify it fails**

Run `/replicate-prod-db` first. Run: `python scripts/dev/testrun.py file tests/admin_security/test_basic_refused.py`
Expected: FAIL — the Basic admin gets 200 on the four routes, the limiter counts ten failures, `require_auth` answers 401 with `WWW-Authenticate`, `_principal()` answers `("admin", "bot", None)`, the source scan finds `auth.username` in three readers, `login_limiter.attempt` exists. `test_a_token_and_a_session_still_read` and the viewer test PASS already.

- [ ] **Step 3: The four readers**

1. `app.require_auth` keeps only the principal check and the SPA hand-off; the whole `auth = request.authorization` block goes, the Release B comment stays:

```python
def require_auth(view):
    """A principal (session cookie, or an API token resolved in
    resolve_principal) or the SPA's front door. v272 Decision 9: HTTP Basic is
    not read -- it was the one way in with no second factor."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if _session_authenticated():
            return view(*args, **kwargs)
        # Release B: ... (the existing comment, unchanged)
        return redirect(url_for("spa_dashboard"))
    return wrapped
```

   Drop `from . import login_limiter` when nothing else in `app.py` uses it, and `Response` from the flask import likewise. Module docstring (:18-24, the paragraph V272-24b left as "Two ways in, both checked by credentials_match:"): the second way becomes "Anything that sends `Authorization: Bearer <API token>` (scripts, this project's own test suite) is resolved by `api_tokens.resolve_bearer` inside `resolve_principal`; HTTP Basic is not read (v272)." Cookie comment :80-82 ends "API tokens (resolve_principal) work independently of this cookie."; delete the two sentences at :88-90 about Basic Auth's cached-credentials path.

2. `api_v1/auth.require_auth`:

```python
    @wraps(view)
    def wrapped(*args, **kwargs):
        from swingbot.admin import app as _app
        if _app._session_authenticated():
            return view(*args, **kwargs)
        # No WWW-Authenticate header: it would make a browser throw up its
        # native Basic Auth dialog over the SPA, which is not the login UI.
        return error("auth", "Authentication required.", 401)
```

   Drop `request` from its imports. Module docstring: the predicate is "a valid session cookie or an API token, both resolved by `app.resolve_principal`"; replace the v148 paragraph with "v272 Decision 9: HTTP Basic is not read. `rate_limited` stays: the sign-in routes answer 429 through it."

3. `conditional._principal`: keep the mapping of a resolved principal exactly as V272-35 left it (session or token); replace only the `request.authorization` fallback with `return (None, None, None)`, and the docstring with "(role, username, user_id) of the resolved principal; (None, None, None) without one -- a guarded route never gets that far." Drop `request` from the flask import when unused.

4. `stream._revalidator`: delete the `resolve_principal() is None -> None` branch, which existed only for Basic; `require_auth` guarantees a principal. With V272-35's token branch the function reads:

```python
def _revalidator(snapshot: dict) -> Callable[[], bool]:
    """The per-ping re-check for this stream's principal: a session's fields
    (v207) or its API token's id (v272). require_auth guarantees one."""
    who = _app.resolve_principal() or {}
    token_id = who.get("token_id")
    if token_id is not None:
        return lambda: api_tokens.token_still_valid(token_id, datetime.now(timezone.utc))
    return lambda: _app.principal_from_session(snapshot) is not None
```

   If V272-35 wrote its token branch differently, keep its body and change only the `None` branch and the return type. In `events`' docstring replace "Basic connections are not re-checked." with "Every stream re-checks its principal each ping: a session (v207) or an API token (v272)."

5. `login_limiter`: delete `attempt` (keep `Attempt`). Module docstring first paragraph: "Five failed sign-ins from one client address inside a sliding 15-minute window lock that address out of the SPA login (POST /api/v1/session). v272: HTTP Basic, once the other two paths, is gone; the TOTP step has its own TOTP_LIMITER." `rate_limited_message` docstring: "The 429 text the sign-in routes send, ...".

6. Comments: `api_v1/__init__.py:21` "exactly one Basic/session auth path" → "exactly one auth path (session cookie or API token)"; `access.check_access` docstring drops "(or lets a Basic admin through)"; in `session.py` drop "Basic keeps the bool one." from the `session_create` limiter comment.

Then `git grep -n "Basic" -- swingbot/admin` must show only lines that say Basic is gone or the `WWW-Authenticate` comment.

- [ ] **Step 4: The Basic tests**

| File | Change |
|---|---|
| `tests/admin/test_login_limiter.py` | Docstring: "v148 O2: the login limiter on the SPA login (v272: Basic, the other two paths, is gone -- tests/admin_security/test_basic_refused.py)." Delete `_basic`, `import base64`, `test_v1_basic_auth_locks_after_five_failures`, `test_app_require_auth_basic_path_answers_a_plain_text_429`, `test_the_three_paths_share_one_count`, and `test_credentials_match_always_compares_both_fields` if still present (`credentials_match` delegates since V272-24b; `AS test_admin_password_hash.py` owns its properties). Section `# --- the three paths` → `# --- the SPA login`. In `test_requests_without_credentials_never_count` the last line becomes `assert client.post("/api/v1/session", json=_RIGHT).status_code == 200`. |
| `tests/admin/test_viewer_login.py` | Delete `_basic`, `import base64`, the `# --- Basic stays admin-only` section with `test_viewer_credentials_over_basic_are_401_without_a_table_lookup` (moved to `test_basic_refused.py`), and `test_attempt_keeps_its_bool_shape`. |
| `tests/admin/test_viewer_route_matrix.py` | Delete `_basic`, `import base64`, `test_viewer_credentials_over_basic_are_401`, `test_a_viewer_session_with_an_admin_basic_header_is_still_the_viewer`. Docstring bullet becomes "- HTTP Basic is refused outright (tests/admin_security/test_basic_refused.py)." `admin_get` docstring: "The admin's reads with an admin-scope token on a SECOND client, so the viewer's cookie never mixes in." |
| `tests/admin/test_event_stream.py` | Delete `test_a_basic_admin_stream_is_not_rechecked` (a token stream's re-check is V272-35's `test_token_scope.py`). |
| `tests/admin/test_api_v1_session.py` | `test_health_ok_with_session_cookie` docstring: "The SPA authenticates with the session cookie; scripts use an API token (v272: Basic is gone)." |
| `tests/admin_perf/test_conditional.py` | Rename `test_the_real_principal_maps_a_session_and_a_basic_auth_caller` → `test_the_real_principal_maps_the_resolved_caller_and_ignores_basic`; the viewer mapping stays; with `resolve_principal` → `None`, both the Basic-header context and the bare one assert `(None, None, None)`. |

- [ ] **Step 5: Run the tests**

```bash
for f in tests/admin_security/test_basic_refused.py tests/admin_security/test_token_scope.py \
  tests/admin_security/test_token_route_classification.py tests/admin/test_login_limiter.py \
  tests/admin/test_viewer_login.py tests/admin/test_viewer_route_matrix.py tests/admin/test_event_stream.py \
  tests/admin/test_api_v1_session.py tests/admin/test_access.py tests/admin/test_access_contract.py \
  tests/admin_perf/test_conditional.py tests/admin_security/test_totp_login.py; do
  python scripts/dev/testrun.py file "$f" || echo "FAILED: $f"
done
python scripts/dev/complexity_gate.py
```

Expected: no `FAILED:` line, `0 failed` and `0 xfailed` each; the gate passes (`require_auth` in both modules and `_principal` only got simpler).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/app.py swingbot/admin/api_v1/auth.py swingbot/admin/api_v1/conditional.py swingbot/admin/events/stream.py swingbot/admin/login_limiter.py swingbot/admin/api_v1/__init__.py swingbot/admin/access.py swingbot/admin/api_v1/session.py tests/admin_security/test_basic_refused.py tests/admin/test_login_limiter.py tests/admin/test_viewer_login.py tests/admin/test_viewer_route_matrix.py tests/admin/test_event_stream.py tests/admin/test_api_v1_session.py tests/admin_perf/test_conditional.py
git commit -m "feat(v272): HTTP Basic removed from all four readers; a Basic header is no credential (V272-36b)"
```

### Task V272-37: Python scripts sign in with an API token

**Model:** sonnet — one small stdlib helper and six scripts moved onto it, each with a credential-hygiene test; the shapes are fixed below.

(Split at write time for the 20 KB cap: the browser `.mjs` scripts and `auth-lib.mjs` are V272-37b, directly below.)

**Files:**
- Create: `scripts/ops/api_auth.py`, `tests/scripts/test_api_auth.py` (suite `tooling-a-d`)
- Modify: `scripts/dev/smoke_spa.py` (`Smoke.__init__` :80-90, `get` :93-116, `health` :129-143, `run` :227, `main` :249-291, docstring usage :5-6)
- Modify: `scripts/dev/time_admin_routes.py` (`_client` :162-180)
- Modify: `scripts/ops/admin_browser_probe.py` (`load_credentials` :282-292, `_login` :411-418, `run_browser` :437-461, `main` :464-475)
- Modify: `scripts/dev/ui_screenshot_diff.py` (`_sign_in` :137-142; docstring :7), `scripts/dev/guide_layout_check.py` (import :27, `run_browser` :187-203, `main` :214-218; docstring :12-13)
- Modify: `scripts/ops/admin_endpoint_timing.py` (`_auth_headers` :222-224, `main` :227-234, docstring :12-13)
- Modify: `tests/scripts/test_admin_endpoint_timing.py`, `tests/scripts/test_admin_browser_probe.py`, `tests/scripts/test_guide_layout_check.py`

**Interfaces:**
- Consumes: a server where `Authorization: Bearer` resolves (V272-35), Basic is gone (V272-36b) and `POST /api/v1/session` may answer `{"step": "totp"}` with `POST /api/v1/session/totp {"code"}` completing it (V272-31/31b); `config.SWINGBOT_API_TOKEN` (V272-1).
- Produces (`scripts/ops/api_auth.py`, stdlib only): `TOKEN_KEY = "SWINGBOT_API_TOKEN"`, `SEED_KEY = "ADMIN_TOTP_SEED_DEV"`; `bearer_headers(env: Mapping[str, str]) -> dict[str, str]`; `totp_code(secret: bytes, step: int, digits: int = 6) -> str`; `dev_totp(env: Mapping[str, str], now: float | None = None) -> str | None`; `is_local(url: str) -> bool`; `sign_in(post: Callable[[str, dict], tuple[int, dict | None]], env: Mapping[str, str]) -> bool`. `admin_browser_probe.load_env(env_path: Path) -> dict[str, str]`, `admin_browser_probe.script_env(env_path: Path, base: str) -> dict[str, str]`, `_login(context, base: str, env: Mapping[str, str]) -> int`. V272-37b mirrors `api_auth` in JavaScript; V272-42 mints the production token into `SWINGBOT_API_TOKEN`.

Rules the code follows: a token wins whenever `SWINGBOT_API_TOKEN` is set (it works against production and a local replica alike). Without one, a script may sign in with `ADMIN_USERNAME`/`ADMIN_PASSWORD` **only against a local base** (`is_local`), and `dev_totp` answers a TOTP step only when the same `.env` says `ADMIN_ENV=development`, so a seed in a production `.env` is never used. `ADMIN_TOTP_SEED_DEV` is a script-only key (the base32 secret a local enrolment showed), not a config Field: it never reaches `.env.example`. One sign-in attempt per run (the limiter counts failures). No value is ever printed.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_api_auth.py`:

```python
"""V272-37 (spec C3): scripts authenticate with SWINGBOT_API_TOKEN; a local
instance may take the password plus a dev TOTP. Pure: no server, no DB."""
import base64
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts" / "ops"), str(ROOT / "scripts" / "dev")]

import api_auth  # noqa: E402
import smoke_spa  # noqa: E402

RFC_SECRET = b"12345678901234567890"
SEED = base64.b32encode(RFC_SECRET).decode("ascii")
DEV = {"ADMIN_USERNAME": "admin", "ADMIN_PASSWORD": "pw-1", "ADMIN_ENV": "development",
       "ADMIN_TOTP_SEED_DEV": SEED}


def test_bearer_headers_carry_the_token_stripped():
    assert api_auth.bearer_headers({"SWINGBOT_API_TOKEN": " sb_0123abcd_x\r"}) == {
        "Authorization": "Bearer sb_0123abcd_x"}


@pytest.mark.parametrize("env", [{}, {"SWINGBOT_API_TOKEN": ""}, {"SWINGBOT_API_TOKEN": "  "}])
def test_no_token_means_no_header(env):
    assert api_auth.bearer_headers(env) == {}


def test_totp_code_matches_rfc_6238_and_the_server():
    from swingbot.admin import totp

    assert api_auth.totp_code(RFC_SECRET, 59 // 30, digits=8) == "94287082"
    assert api_auth.totp_code(RFC_SECRET, 1) == "287082"
    assert api_auth.totp_code(RFC_SECRET, 37037036) == totp.code_at(RFC_SECRET, 37037036)


def test_dev_totp_only_for_a_development_env_with_a_seed():
    assert api_auth.dev_totp(DEV, now=59) == "287082"
    assert api_auth.dev_totp({**DEV, "ADMIN_TOTP_SEED_DEV": SEED.lower()[:16] + " " + SEED.lower()[16:]},
                             now=59) == "287082"
    assert api_auth.dev_totp({**DEV, "ADMIN_ENV": "production"}, now=59) is None
    assert api_auth.dev_totp({k: v for k, v in DEV.items() if k != "ADMIN_ENV"}, now=59) is None
    assert api_auth.dev_totp({**DEV, "ADMIN_TOTP_SEED_DEV": ""}, now=59) is None
    assert api_auth.dev_totp({**DEV, "ADMIN_TOTP_SEED_DEV": "not!base32"}, now=59) is None


@pytest.mark.parametrize("url,local", [
    ("http://localhost:1234", True), ("http://127.0.0.1:4200/app", True), ("http://[::1]:1234", True),
    ("https://bomeo-capital.com", False), ("http://localhost.evil.example", False)])
def test_is_local(url, local):
    assert api_auth.is_local(url) is local


class _Post:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, path, body):
        self.calls.append((path, body))
        return self.answers.pop(0)


def test_sign_in_without_credentials_makes_no_call():
    post = _Post()
    assert api_auth.sign_in(post, {"ADMIN_USERNAME": "admin"}) is False and post.calls == []


def test_sign_in_one_step():
    post = _Post((200, {"authenticated": True, "username": "admin", "role": "admin"}))
    assert api_auth.sign_in(post, DEV) is True
    assert post.calls == [("/api/v1/session", {"username": "admin", "password": "pw-1"})]


def test_a_refused_password_is_one_attempt_only():
    post = _Post((401, {"error": {"code": "auth"}}))
    assert api_auth.sign_in(post, DEV) is False and len(post.calls) == 1


def test_the_totp_step_uses_the_dev_code(monkeypatch):
    monkeypatch.setattr(api_auth.time, "time", lambda: 59.0)
    post = _Post((200, {"step": "totp"}), (200, {"authenticated": True}))
    assert api_auth.sign_in(post, DEV) is True
    assert post.calls[1] == ("/api/v1/session/totp", {"code": "287082"})


@pytest.mark.parametrize("env,answers,calls", [
    ({**DEV, "ADMIN_ENV": "production"}, [(200, {"step": "totp"})], 1),
    (DEV, [(200, {"step": "totp"}), (400, {"error": {"code": "totp_invalid"}})], 2)])
def test_a_totp_step_without_a_dev_code_or_with_a_wrong_one_fails(env, answers, calls):
    post = _Post(*answers)
    assert api_auth.sign_in(post, env) is False and len(post.calls) == calls


# --- smoke_spa's credential choice -------------------------------------------------

@pytest.fixture
def made(monkeypatch):
    seen = {}

    class Recorder:
        def __init__(self, base, headers, timeout, login=None):
            seen.update(base=base, headers=headers, login=login)

        def run(self):
            return 0
    monkeypatch.setattr(smoke_spa, "Smoke", Recorder)
    monkeypatch.delenv("SWINGBOT_API_TOKEN", raising=False)
    return seen


def test_smoke_user_and_password_sign_in_through_the_session(made):
    assert smoke_spa.main(["--url", "http://127.0.0.1:1234", "--user", "ci", "--password", "ci-secret"]) == 0
    assert made["headers"] == {} and made["login"] == {"ADMIN_USERNAME": "ci", "ADMIN_PASSWORD": "ci-secret"}


def test_smoke_takes_the_token_from_the_environment(made, monkeypatch):
    monkeypatch.setenv("SWINGBOT_API_TOKEN", "sb_0123abcd_tok")
    assert smoke_spa.main([]) == 0
    assert made["headers"] == {"Authorization": "Bearer sb_0123abcd_tok"} and made["login"] is None


def test_smoke_without_any_credential_skips_health_loudly(capsys):
    smoke = smoke_spa.Smoke("http://127.0.0.1:1", {}, 0.1)
    smoke.get = lambda *a, **k: pytest.fail("health must not be fetched without a credential")
    smoke.health()
    assert "SKIP" in capsys.readouterr().out and smoke.failures == [] and smoke.checks == 0
```

In the three existing test files:

- `tests/scripts/test_admin_endpoint_timing.py`: `test_time_endpoints_makes_get_requests_only_and_measures_each_run` passes `{"Authorization": "Bearer sb_x"}`. `test_main_never_prints_the_password_and_fails_on_a_non_200` → `test_main_never_prints_the_token_and_fails_on_a_non_200`: `setenv("SWINGBOT_API_TOKEN", "sb_0123abcd_s3cret-v272")`, asserts the token is in neither `out` nor `err`, `client.calls[0][1]["Authorization"] == "Bearer sb_0123abcd_s3cret-v272"`, still 8 calls and exit 1. `test_main_without_credentials_exits_2_without_a_request`: `delenv("SWINGBOT_API_TOKEN")`, asserts `"SWINGBOT_API_TOKEN"` in stderr. Drop the `base64` import if unused.
- `tests/scripts/test_admin_browser_probe.py`: add `SENTINEL_TOKEN = "sb_5e471e11_sentinel-token-c0de"`; `_env(tmp_path, token=True)` also writes `SWINGBOT_API_TOKEN={SENTINEL_TOKEN}` when `token`; runners take `(args, env)`. `test_credentials_reach_the_runner_but_never_the_output` asserts `seen[0]["SWINGBOT_API_TOKEN"] == SENTINEL_TOKEN` and that no output holds the token, user or password. `test_missing_credentials_fail_before_the_browser_starts` uses `_env(tmp_path, token=False)` (production default base): exit 2, stderr names `SWINGBOT_API_TOKEN`. New `test_a_local_base_may_sign_in_with_the_password`: `_env(tmp_path, token=False)` with `--base http://localhost:1234` reaches the runner. `_ExplodingContext` gains a no-op `set_extra_http_headers(self, headers)` and a `request.get` raising the same `RuntimeError`; the request-error test also asserts `SENTINEL_TOKEN` is never printed. New `test_a_token_login_sets_the_header_and_checks_the_session`: a fake context whose `request.get` answers 200 `{"authenticated": true}` → `probe._login(ctx, "https://x", {"SWINGBOT_API_TOKEN": "sb_t"}) == 200` and the headers set were `{"Authorization": "Bearer sb_t"}`; answering `{"authenticated": false}` raises `LoginFailed` whose text holds no token. `test_load_credentials_accepts_export_prefix_quotes_and_hash` stays (`load_credentials` stays for `scripts/dev/admin_data_layer_timing.py`).
- `tests/scripts/test_guide_layout_check.py`: `_env` also writes `SWINGBOT_API_TOKEN=sb_0123abcd_guide-token`; runners take `(args, env)`; the main test asserts `seen[0]["SWINGBOT_API_TOKEN"] == "sb_0123abcd_guide-token"` and that the token never reaches stdout, stderr or the report; the missing-credentials test passes `--base https://bomeo-capital.com` (a `.env` with only `OTHER=1` against a non-local base).

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_api_auth.py`
Expected: FAIL at import — no module `api_auth`. The three edited files fail on the new names and the Bearer assertions.

- [ ] **Step 3: Write `scripts/ops/api_auth.py`**

Module docstring: the rules paragraph above, verbatim in substance. Stdlib only (`base64`, `binascii`, `hashlib`, `hmac`, `struct`, `time`, `urllib.parse`). `totp_code` is RFC 4226 dynamic truncation over HMAC-SHA1 of the 8-byte big-endian step, zero-padded to `digits`. `dev_totp`: `None` unless `env.get("ADMIN_ENV") == "development"` and the seed is non-empty; the seed is upper-cased, spaces removed, `=`-padded to a multiple of 8 and `base64.b32decode`d (`binascii.Error` → `None`); step `int((time.time() if now is None else now) // 30)`. `is_local`: `urllib.parse.urlsplit(url).hostname in {"localhost", "127.0.0.1", "::1"}`. `sign_in`: no `ADMIN_USERNAME` or `ADMIN_PASSWORD` → `False` with no call; one `POST /api/v1/session`; a non-200 → `False`; a body without `"step": "totp"` → `bool(body.get("authenticated"))`; otherwise `dev_totp(env)` (`None` → `False`), then one `POST /api/v1/session/totp {"code": code}` → `status == 200 and body.get("authenticated") is True`.

- [ ] **Step 4: The six scripts**

1. `smoke_spa.py` (stdlib only still; `sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ops"))` then `import api_auth`): `Smoke(base, headers: Mapping[str, str], timeout, login: Mapping[str, str] | None = None)`. One `http.cookiejar.CookieJar` per `Smoke`; `get` adds `self.headers` and opens through `HTTPCookieProcessor(self._jar)` (plus `_NoRedirect` when `follow=False`). New `sign_in()` (called first in `run`): when `login` is set, `self.check(api_auth.sign_in(self._post, self.login), "POST /api/v1/session (sign in)")`, where `_post(path, body) -> tuple[int, dict | None]` sends JSON through the same cookie opener and never raises. `health()`: with neither headers nor login, print `  SKIP  GET /api/v1/health -- no SWINGBOT_API_TOKEN and no --user/--password` and return (no check counted, no failure); the 401 detail becomes "credentials rejected. Check SWINGBOT_API_TOKEN (or --user/--password), including a trailing \r from a CRLF .env." `main`: `--token` ("API token; default SWINGBOT_API_TOKEN from the environment"), `--user`/`--password` ("sign in through POST /api/v1/session: CI's smoke admin, no 2FA"); headers = `api_auth.bearer_headers({"SWINGBOT_API_TOKEN": args.token or os.environ.get("SWINGBOT_API_TOKEN", "")})`; `--from-config` reads `getattr(config, "SWINGBOT_API_TOKEN", "")` instead (and no longer `ADMIN_PASSWORD`); `login = {"ADMIN_USERNAME": user, "ADMIN_PASSWORD": password}` only when both are given. It builds `Smoke(args.url, headers, args.timeout, login=login)`. Usage lines: `--url http://localhost:1234 --user ci --password ci-secret` and `SWINGBOT_API_TOKEN=... python scripts/dev/smoke_spa.py --url https://bomeo-capital.com`. `deploy.yml` and `deploy.sh` keep their command lines.
2. `time_admin_routes._client`: after `client = app.test_client()`, `headers = api_auth.bearer_headers(os.environ)`; with a token set `client.environ_base["HTTP_AUTHORIZATION"]` and require `client.get("/api/v1/session").get_json().get("authenticated") is True`; without one `api_auth.sign_in(lambda path, body: _post(client, path, body), os.environ)`, with `_post(client, path, body) -> tuple[int, dict | None]` over `client.post(path, json=body)`. Either failing → `_login_failed()`. Import `api_auth` through the same `scripts/ops` path insert. Docstring: the token must exist in the replica (`/replicate-prod-db` copies `api_tokens`).
3. `admin_browser_probe.py`: `load_env(env_path)` is the parser `load_credentials` held (`load_credentials` now calls it, unchanged otherwise). `script_env(env_path, base)`: the loaded env when `bearer_headers(env)` is non-empty, or when `is_local(base)` and both `ADMIN_USERNAME` and `ADMIN_PASSWORD` are set; otherwise `LoginFailed("SWINGBOT_API_TOKEN missing from .env")`. `_login(context, base, env)`: with a token, `context.set_extra_http_headers(headers)`, then `context.request.get(f"{base}/api/v1/session")` must be 200 with `authenticated` true, else `LoginFailed(f"token refused (HTTP {status})")`; without one, `api_auth.sign_in` with a `post` over `context.request.post(f"{base}{path}", data=body)`, `False` → `LoginFailed("sign-in refused")`; any exception → `LoginFailed(f"request error: {type(exc).__name__}")`. Returns 200. `run_browser(args, env)`; `main` builds `env = script_env(env_path or default_env_path(), args.base)`.
4. `ui_screenshot_diff._sign_in(ctx, base)`: `_login(ctx, base, script_env(default_env_path(), base))`; docstring: "Only --record-har signs in: SWINGBOT_API_TOKEN from .env (or a local instance's password), never printed."
5. `guide_layout_check.py`: import `script_env` instead of `load_credentials`; `run_browser(args, env)` calls `_login(context, base, env)`; `main` uses `script_env(env_path or default_env_path(), args.base)`; docstring names `SWINGBOT_API_TOKEN`.
6. `admin_endpoint_timing.py` stays self-contained (it is piped to `python -` inside the container, so `api_auth` is not importable): `_auth_headers(token: str) -> dict` returns `{"Authorization": f"Bearer {token}"}`; `main` reads `os.environ.get("SWINGBOT_API_TOKEN", "").strip()`, empty → `SWINGBOT_API_TOKEN is not set in this environment` on stderr, exit 2. Drop `base64`. Docstring: "authenticated with the container's own SWINGBOT_API_TOKEN, never printed".

- [ ] **Step 5: Run the tests**

```bash
for f in tests/scripts/test_api_auth.py tests/scripts/test_admin_endpoint_timing.py \
  tests/scripts/test_admin_browser_probe.py tests/scripts/test_guide_layout_check.py \
  tests/admin_snapshots/test_time_admin_routes.py tests/admin/test_smoke_spa.py \
  tests/scripts/test_deploy_records.py tests/dev/test_ui_screenshot_diff.py; do
  python scripts/dev/testrun.py file "$f" || echo "FAILED: $f"
done
python scripts/dev/complexity_gate.py
```

Expected: no `FAILED:` line, `0 failed` and `0 xfailed` each; the gate passes (`sign_in` and `_login` stay under 8). Then the CI smoke path by hand on a local instance (`ADMIN_ENV=development` in the local `.env`, admin started from it): `python scripts/dev/smoke_spa.py --url http://127.0.0.1:1234 --user <ADMIN_USERNAME> --password <from .env, typed into the shell, never echoed>` prints `PASS`. Skip it if no local admin runs and say so in the report.

- [ ] **Step 6: Commit**

```bash
git add scripts/ops/api_auth.py scripts/dev/smoke_spa.py scripts/dev/time_admin_routes.py scripts/ops/admin_browser_probe.py scripts/dev/ui_screenshot_diff.py scripts/dev/guide_layout_check.py scripts/ops/admin_endpoint_timing.py tests/scripts/test_api_auth.py tests/scripts/test_admin_endpoint_timing.py tests/scripts/test_admin_browser_probe.py tests/scripts/test_guide_layout_check.py
git commit -m "feat(v272): Python scripts sign in with SWINGBOT_API_TOKEN, a local password plus dev TOTP as the fallback (V272-37)"
```

### Task V272-37b: Browser scripts sign in with an API token (`auth-lib.mjs`)

**Model:** sonnet — one shared ES module mirroring `api_auth.py`, and seven scripts whose inline sign-in is replaced by it; the shapes are fixed below.

**Files:**
- Create: `frontend/scripts/auth-lib.mjs`, `frontend/scripts/auth-lib.test.mjs`
- Modify: `frontend/scripts/browse.mjs` (`envCredentials`/`signInFromEnv`/`ensureLogin` :52-90, header :8), `frontend/scripts/layout-audit.mjs` (`signInFromEnv` :935-953, header :64-67), `frontend/scripts/admin-page-timing.mjs` (credentials :84-86, the abort rule :89-94, `login` :129-136, header :5-6), `frontend/scripts/shell-nav-check.mjs` (:34-44, header :8), `frontend/scripts/v246-bar-alignment-check.mjs` (:31-41, header :8), `frontend/scripts/v248-price-rows-check.mjs` (:34-44, header :9), `frontend/scripts/v249-as-of-mark-check.mjs` (`signIn` :31-41, header :7)
- Unchanged: `frontend/scripts/browse-lib.mjs` (argument parsing only; it holds no credential code).

**Interfaces:**
- Consumes: the server contract V272-37 relies on (Bearer resolves; `POST /api/v1/session` may answer `{"step": "totp"}`; `POST /api/v1/session/totp {"code"}`); the rules in V272-37 (token first; password only against a local base; dev TOTP only with `ADMIN_ENV=development`).
- Produces (`frontend/scripts/auth-lib.mjs`): `TOKEN_KEY = 'SWINGBOT_API_TOKEN'`; `authHeaders(env) -> { Authorization: 'Bearer …' } | {}`; `isLocalBase(url) -> boolean`; `totpCode(secret: Buffer, step: number, digits = 6) -> string`; `devTotp(env, nowMs = Date.now()) -> string | null`; `signInLocal(page, env) -> Promise<boolean>`; `authorise(context, page, base, env) -> Promise<'token' | 'session' | null>`.

- [ ] **Step 1: Write the failing tests**

Create `frontend/scripts/auth-lib.test.mjs`:

```js
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { authHeaders, authorise, devTotp, isLocalBase, signInLocal, totpCode } from './auth-lib.mjs';

const RFC = Buffer.from('12345678901234567890');
const SEED = 'GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ'; // base32 of RFC
const DEV = { ADMIN_USERNAME: 'admin', ADMIN_PASSWORD: 'pw-1', ADMIN_ENV: 'development', ADMIN_TOTP_SEED_DEV: SEED };

function fakePage(url, ...answers) {
  const calls = [];
  return {
    calls,
    url: () => url,
    goto: async () => {},
    evaluate: async (_fn, arg) => { calls.push(arg); return answers.shift(); },
  };
}

test('authHeaders carries the trimmed token, or nothing', () => {
  assert.deepEqual(authHeaders({ SWINGBOT_API_TOKEN: ' sb_0123abcd_x\r' }), { Authorization: 'Bearer sb_0123abcd_x' });
  assert.deepEqual(authHeaders({}), {});
  assert.deepEqual(authHeaders({ SWINGBOT_API_TOKEN: '  ' }), {});
});

test('isLocalBase', () => {
  assert.equal(isLocalBase('http://localhost:1234'), true);
  assert.equal(isLocalBase('http://127.0.0.1:4200/app'), true);
  assert.equal(isLocalBase('http://[::1]:1234'), true);
  assert.equal(isLocalBase('https://bomeo-capital.com'), false);
  assert.equal(isLocalBase('http://localhost.evil.example'), false);
});

test('totpCode matches RFC 6238', () => {
  assert.equal(totpCode(RFC, 1, 8), '94287082');
  assert.equal(totpCode(RFC, 1), '287082');
});

test('devTotp only for a development env with a seed', () => {
  assert.equal(devTotp(DEV, 59_000), '287082');
  assert.equal(devTotp({ ...DEV, ADMIN_TOTP_SEED_DEV: SEED.toLowerCase() }, 59_000), '287082');
  assert.equal(devTotp({ ...DEV, ADMIN_ENV: 'production' }, 59_000), null);
  assert.equal(devTotp({ ...DEV, ADMIN_TOTP_SEED_DEV: '' }, 59_000), null);
  assert.equal(devTotp({ ...DEV, ADMIN_TOTP_SEED_DEV: 'not!base32' }, 59_000), null);
});

test('signInLocal never posts to a non-local origin', async () => {
  const page = fakePage('https://bomeo-capital.com/dashboard');
  assert.equal(await signInLocal(page, DEV), false);
  assert.deepEqual(page.calls, []);
});

test('signInLocal: one step, and a refused password is one attempt', async () => {
  const ok = fakePage('http://localhost:1234/', { status: 200, body: { authenticated: true } });
  assert.equal(await signInLocal(ok, DEV), true);
  assert.deepEqual(ok.calls[0].body, { username: 'admin', password: 'pw-1' });
  const refused = fakePage('http://localhost:1234/', { status: 401, body: null });
  assert.equal(await signInLocal(refused, DEV), false);
  assert.equal(refused.calls.length, 1);
});

test('signInLocal answers the TOTP step with the dev code, and only then', async () => {
  const page = fakePage('http://127.0.0.1:1234/', { status: 200, body: { step: 'totp' } },
    { status: 200, body: { authenticated: true } });
  assert.equal(await signInLocal(page, DEV), true);
  assert.equal(page.calls[1].url, 'http://127.0.0.1:1234/api/v1/session/totp');
  assert.match(page.calls[1].body.code, /^\d{6}$/);
  const noSeed = fakePage('http://127.0.0.1:1234/', { status: 200, body: { step: 'totp' } });
  assert.equal(await signInLocal(noSeed, { ...DEV, ADMIN_TOTP_SEED_DEV: '' }), false);
  assert.equal(noSeed.calls.length, 1);
});

test('authorise prefers the token and refuses production without one', async () => {
  const headers = [];
  const context = { setExtraHTTPHeaders: async (h) => headers.push(h) };
  assert.equal(await authorise(context, fakePage('about:blank'), 'https://bomeo-capital.com',
    { SWINGBOT_API_TOKEN: 'sb_t' }), 'token');
  assert.deepEqual(headers, [{ Authorization: 'Bearer sb_t' }]);
  assert.equal(await authorise(context, fakePage('https://bomeo-capital.com/'), 'https://bomeo-capital.com', DEV), null);
  const local = fakePage('http://localhost:1234/', { status: 200, body: { authenticated: true } });
  assert.equal(await authorise(context, local, 'http://localhost:1234', DEV), 'session');
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `node --test frontend/scripts/auth-lib.test.mjs`
Expected: FAIL — `Cannot find module './auth-lib.mjs'`.

- [ ] **Step 3: Write `frontend/scripts/auth-lib.mjs`**

Header comment: the V272-37 rules (token first; password only to a local base; dev TOTP only with `ADMIN_ENV=development`; one attempt per run; values never printed). `node:crypto` `createHmac('sha1', secret)` over the 8-byte big-endian step for `totpCode` (RFC 4226 truncation, zero-padded). A small RFC 4648 base32 decoder (upper-case, spaces and `=` dropped; any other character → `null`) feeds `devTotp`, which uses step `Math.floor(nowMs / 30000)`. `isLocalBase`: `new URL(url).hostname` in `localhost`, `127.0.0.1`, `[::1]` (WHATWG keeps the brackets); a bad URL is `false`. `signInLocal(page, env)`: origin from `new URL(page.url()).origin`, non-local → `false` before any call; missing `ADMIN_USERNAME`/`ADMIN_PASSWORD` → `false`; each POST is one `page.evaluate(async ({ url, body }) => { … fetch(url, { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) … return { status: res.status, body: <json or null> }; }, { url, body })`, wrapped in `.catch(() => null)`; a non-200 → `false`; `body.step === 'totp'` → `devTotp(env)` (`null` → `false`) and one POST to `/api/v1/session/totp` with `{ code }`; success means status 200 and `body.authenticated === true`. `authorise(context, page, base, env)`: a token → `await context.setExtraHTTPHeaders(authHeaders(env))`, return `'token'`; else non-local `base` → `null`; else `await page.goto(base, { waitUntil: 'domcontentloaded' })` when `page.url()` is not under `base`, then `signInLocal` → `'session'` or `null`.

- [ ] **Step 4: The seven scripts**

Each script loads `.env` as today (`process.loadEnvFile(ENV_FILE)` in a `try`) and replaces its inline `ADMIN_USERNAME`/`ADMIN_PASSWORD` POST with `authorise(context, page, base, process.env)` from `./auth-lib.mjs`:

- `browse.mjs`: `ensureLogin(page, base)` → after `page.goto(base)` and the existing `signedIn` check, `await authorise(page.context(), page, base, process.env)` then `signedIn` again; the manual 5-minute wait stays as the last resort. Delete `envCredentials` and `signInFromEnv`.
- `layout-audit.mjs`, `shell-nav-check.mjs`, `v246-bar-alignment-check.mjs`, `v248-price-rows-check.mjs`, `v249-as-of-mark-check.mjs`: the sign-in helper becomes `authorise(...)`; `null` throws the script's existing "cannot run" error, worded: `cannot sign in at ${base}: set SWINGBOT_API_TOKEN in .env (or run a local admin with ADMIN_ENV=development)`. Every later `browser.newContext({...})` that reuses the signed-in storage state also passes `extraHTTPHeaders: authHeaders(process.env)` (an empty object without a token).
- `admin-page-timing.mjs`: `login(page, base)` → `authorise(page.context(), page, base, process.env)`; the abort rule also lets `POST /api/v1/session/totp` through (both door paths, local sign-in only); exit 2 on `null` as today; new contexts carry `extraHTTPHeaders: authHeaders(process.env)`.
- Every header comment that says "ADMIN_USERNAME / ADMIN_PASSWORD from the repo's .env" now says "SWINGBOT_API_TOKEN from the repo's .env (a local instance may use ADMIN_USERNAME / ADMIN_PASSWORD plus ADMIN_TOTP_SEED_DEV); never printed".

Then `git grep -n "ADMIN_PASSWORD" -- frontend/scripts` must show only `auth-lib.mjs`, its test and header comments.

- [ ] **Step 5: Run the tests**

```bash
node --test frontend/scripts/auth-lib.test.mjs
for t in browse-lib layout-audit-lib shell-nav-check-lib v246-bar-alignment-check-lib v248-price-rows-check-lib v249-as-of-mark-check-lib admin-page-timing; do
  node --test "frontend/scripts/$t.test.mjs" || echo "FAILED: $t"
done
for s in browse layout-audit admin-page-timing shell-nav-check v246-bar-alignment-check v248-price-rows-check v249-as-of-mark-check; do
  node --check "frontend/scripts/$s.mjs" || echo "FAILED: $s"
done
```

Expected: every `node --test` run `fail 0`, no `FAILED:` line. If a local admin runs, `node frontend/scripts/shell-nav-check.mjs --base http://localhost:1234` signs in (token or local password); otherwise say so in the report.

- [ ] **Step 6: Commit**

```bash
git add frontend/scripts/auth-lib.mjs frontend/scripts/auth-lib.test.mjs frontend/scripts/browse.mjs frontend/scripts/layout-audit.mjs frontend/scripts/admin-page-timing.mjs frontend/scripts/shell-nav-check.mjs frontend/scripts/v246-bar-alignment-check.mjs frontend/scripts/v248-price-rows-check.mjs frontend/scripts/v249-as-of-mark-check.mjs
git commit -m "feat(v272): browser scripts sign in with SWINGBOT_API_TOKEN through auth-lib.mjs (V272-37b)"
```

### Task V272-38: Security events at sign-in, 2FA and token call sites

**Model:** sonnet — `security_log.record` calls at fixed points with fixed outcome strings; the review point is that no detail ever names a secret (the filter drops `code`, `token`, `key`, `hash`… names, so call sites use `token_id`, `prefix`, `keys`).

(Split at write time for the 20 KB cap: settings, restart request and outcome, the events route and its `TOKEN_NEVER` row are V272-38b, directly below.)

**Files:**
- Modify: `swingbot/admin/api_v1/session.py` (`session_create`, `_admin_step`, `_expired`, `session_totp` — V272-31/31b)
- Also modify (created by V272-30b): `swingbot/admin/api_v1/security.py` (`totp_enrol`, `totp_confirm` — V272-30b; `security_recovery_codes`, `security_totp_disable` — V272-32; `tokens_mint`, `tokens_revoke` — V272-34b)
- Also modify (created by V272-34): `swingbot/admin/api_tokens.py` (`_touch_if_due` — V272-35; new `use_event_due`; module docstring)
- Also modify (created by V272-27): `tests/admin_security/test_security_events.py` (V272-27's file: imports, then the call-site tests appended)

**Interfaces:**
- Consumes: `security_log.record(kind, outcome, *, principal=None, detail=None) -> None` (never raises; IP from `login_limiter.client_key()` in a request), `security_log.EVENT_KINDS`, `security_events_repo().recent(n)` (V272-27); `session.totp_state`, `TOTP_OFF`/`TOTP_ON`/`TOTP_UNAVAILABLE`, `_pending_username`, `_verifier`, `_start_session`, `_unavailable` (V272-31/31b); `security._fresh_code_refusal` (V272-32); `security.tokens_mint`/`tokens_revoke`, `api_tokens.mint -> (token, item)` (V272-34b); `api_tokens._touch_if_due(row, now)` (V272-35); fixtures `auth`, `logged_in`, `viewer_client`, `client` (V272-36).
- Produces: outcomes, pinned by the tests below and read by V272-41's panel — `login`: `ok` (detail `{"role"}`), `totp_required`, `unavailable`, `fail`, `rate_limited`; `totp` and `recovery_code`: `ok`, `fail`, `invalid`, `rate_limited`, `unavailable`, `expired` (`totp` only); `totp_enrol`: `started`, `ok`, `fail`, `conflict`, `unavailable`; `recovery_regenerate` and `totp_disable`: `ok` or the refusal's error code; `token_create`: `ok` (detail `{"token_id", "prefix", "scope", "name"}`), `invalid`; `token_revoke`: `ok`, `not_found` (detail `{"token_id"}`); `token_use`: `ok` (principal `token:<prefix>`, detail `{"token_id", "scope"}`), once per clock hour per token. `api_tokens.use_event_due(last_used_at: datetime | None, now: datetime) -> bool`.

- [ ] **Step 1: Write the failing tests**

In `tests/admin_security/test_security_events.py`, extend the imports with `from datetime import datetime, timedelta, timezone` and `from swingbot.admin import api_tokens, two_factor`, update the module docstring's last sentence to "V272-38/38b pin the call sites.", then append:

```python
# --- V272-38: sign-in, 2FA and token call sites -------------------------------------

LOGIN = {"username": "admin", "password": "admin"}


def _events(kind=None):
    return [e for e in security_events_repo().recent() if kind is None or e["kind"] == kind]


def _outcomes(kind):
    """Sorted: rows written in one request can share a timestamp."""
    return sorted(e["outcome"] for e in _events(kind))


def _stored():
    return json.dumps(_events())


def _two_fa(monkeypatch):
    """2FA on with a fake store: 123456 is the one good code, abcd-efgh-ijkl the
    recovery code. A function, not a fixture: tests that sign in first call it after."""
    monkeypatch.setattr(two_factor, "enrolled", lambda: True)
    monkeypatch.setattr(two_factor, "key_available", lambda: True)
    monkeypatch.setattr(two_factor, "check_code", lambda code: code == "123456")
    monkeypatch.setattr(two_factor, "check_recovery_code", lambda code: code == "abcd-efgh-ijkl")


def test_password_sign_ins_record_ok_fail_and_rate_limited(client):
    assert client.post("/api/v1/session", json=LOGIN).status_code == 200
    for _ in range(5):
        client.post("/api/v1/session", json={**LOGIN, "password": "wrong-pw-77"})
    assert client.post("/api/v1/session", json=LOGIN).status_code == 429
    assert _outcomes("login") == ["fail"] * 5 + ["ok", "rate_limited"]
    (ok,) = [e for e in _events("login") if e["outcome"] == "ok"]
    assert (ok["principal"], ok["detail"], ok["ip"]) == ("admin", {"role": "admin"}, "127.0.0.1")
    assert "wrong-pw-77" not in _stored()


def test_a_viewer_sign_in_records_its_role(viewer_client):
    (event,) = _events("login")
    assert (event["outcome"], event["principal"], event["detail"]) == ("ok", "viewer1", {"role": "viewer"})


def test_the_two_step_sign_in_records_each_step(client, monkeypatch):
    _two_fa(monkeypatch)
    assert client.post("/api/v1/session", json=LOGIN).get_json() == {"step": "totp"}
    assert client.post("/api/v1/session/totp", json={"code": "000000"}).status_code == 400
    assert client.post("/api/v1/session/totp", json={}).status_code == 400
    assert client.post("/api/v1/session/totp", json={"code": "123456"}).status_code == 200
    assert _outcomes("login") == ["totp_required"]
    assert _outcomes("totp") == ["fail", "invalid", "ok"]
    assert {e["principal"] for e in _events("totp")} == {"admin"}
    assert "000000" not in _stored() and "123456" not in _stored()


def test_a_recovery_code_sign_in_is_its_own_kind(client, monkeypatch):
    _two_fa(monkeypatch)
    client.post("/api/v1/session", json=LOGIN)
    assert client.post("/api/v1/session/totp", json={"recovery_code": "abcd-efgh-ijkl"}).status_code == 200
    assert _outcomes("recovery_code") == ["ok"] and _outcomes("totp") == []
    assert "abcd-efgh-ijkl" not in _stored()


def test_a_second_step_without_a_pending_marker_records_expired(client):
    assert client.post("/api/v1/session/totp", json={"code": "123456"}).status_code == 400
    (event,) = _events("totp")
    assert (event["outcome"], event["principal"]) == ("expired", None)


def test_unavailable_2fa_is_recorded_at_the_password_step(client, monkeypatch):
    _two_fa(monkeypatch)
    monkeypatch.setattr(two_factor, "key_available", lambda: False)
    assert client.post("/api/v1/session", json=LOGIN).status_code == 503
    assert _outcomes("login") == ["unavailable"]


def test_enrolment_records_start_and_confirm_without_the_secret(logged_in, monkeypatch):
    monkeypatch.setattr(two_factor, "begin_enrolment", lambda: {
        "qr_svg": "data:image/svg+xml,x", "secret_b32": "JBSWY3DPEHPK3PXP"})
    monkeypatch.setattr(two_factor, "pending", lambda: True)
    monkeypatch.setattr(two_factor, "confirm_enrolment",
                        lambda code: ["aaaaa-bbbbb"] * 10 if code == "123456" else None)
    base = "/api/v1/system/security/totp"
    assert logged_in.post(f"{base}/enrol").status_code == 200
    assert logged_in.post(f"{base}/confirm", json={"code": "999999"}).status_code == 400
    assert logged_in.post(f"{base}/confirm", json={"code": "123456"}).status_code == 200
    assert _outcomes("totp_enrol") == ["fail", "ok", "started"]
    assert {e["principal"] for e in _events("totp_enrol")} == {"admin"}
    for secret in ("JBSWY3DPEHPK3PXP", "aaaaa-bbbbb", "999999", "123456"):
        assert secret not in _stored()


def test_regenerate_and_disable_record_their_outcome(logged_in, monkeypatch):
    _two_fa(monkeypatch)
    monkeypatch.setattr(two_factor, "regenerate_recovery_codes", lambda: ["ccccc-ddddd"] * 10)
    monkeypatch.setattr(two_factor, "disable", lambda: None)
    monkeypatch.setattr(two_factor, "status", lambda: {"enrolled": False})
    assert logged_in.post("/api/v1/system/security/recovery-codes",
                          json={"code": "123456"}).status_code == 200
    assert logged_in.delete("/api/v1/system/security/totp", json={"code": "000000"}).status_code == 400
    assert logged_in.delete("/api/v1/system/security/totp", json={"code": "123456"}).status_code == 200
    assert _outcomes("recovery_regenerate") == ["ok"]
    assert _outcomes("totp_disable") == ["ok", "totp_invalid"]
    assert "ccccc-ddddd" not in _stored()


def test_minting_and_revoking_record_the_id_never_the_token(logged_in):
    minted = logged_in.post("/api/v1/system/tokens",
                            json={"name": "ci smoke", "scope": "read", "expires_days": 7})
    assert minted.status_code == 201
    token, item = minted.get_json()["token"], minted.get_json()["item"]
    assert logged_in.post("/api/v1/system/tokens", json={"name": "", "scope": "read"}).status_code == 400
    assert logged_in.delete(f"/api/v1/system/tokens/{item['id']}").status_code == 200
    assert logged_in.delete("/api/v1/system/tokens/999999").status_code == 404
    assert _outcomes("token_create") == ["invalid", "ok"]
    assert _outcomes("token_revoke") == ["not_found", "ok"]
    (created,) = [e for e in _events("token_create") if e["outcome"] == "ok"]
    assert created["detail"] == {"token_id": item["id"], "prefix": item["prefix"],
                                 "scope": "read", "name": "ci smoke"}
    assert token not in _stored() and token.split("_")[-1] not in _stored()


def test_token_use_is_recorded_once_per_clock_hour(client, auth):
    for _ in range(3):
        assert client.get("/api/v1/health", headers=auth).status_code == 200
    (used,) = _events("token_use")
    assert used["principal"].startswith("token:sb_") and used["detail"]["scope"] == "admin"
    from swingbot.core.db.repositories.api_tokens import api_tokens_repo
    api_tokens_repo().touch(used["detail"]["token_id"], datetime.now(timezone.utc) - timedelta(hours=2))
    client.get("/api/v1/health", headers=auth)
    assert len(_events("token_use")) == 2


@pytest.mark.parametrize("last_used,now,due", [
    (None, datetime(2026, 12, 16, 10, 5, tzinfo=timezone.utc), True),
    (datetime(2026, 12, 16, 9, 59, 50, tzinfo=timezone.utc),
     datetime(2026, 12, 16, 10, 0, 51, tzinfo=timezone.utc), True),
    (datetime(2026, 12, 16, 10, 0, 1, tzinfo=timezone.utc),
     datetime(2026, 12, 16, 10, 59, 59, tzinfo=timezone.utc), False)])
def test_use_event_due_is_the_first_touch_in_a_clock_hour(last_used, now, due):
    assert api_tokens.use_event_due(last_used, now) is due
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first. Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: V272-27's tests PASS; the new ones FAIL — no event is written at any call site, and `api_tokens.use_event_due` does not exist.

- [ ] **Step 3: Sign-in events in `swingbot/admin/api_v1/session.py`**

Import `from swingbot.admin import security_log` beside `login_limiter`. Add:

```python
#: v272 C4: the login event a finished password step records, by 2FA state.
_ADMIN_STEP_OUTCOME = {TOTP_OFF: "ok", TOTP_ON: "totp_required", TOTP_UNAVAILABLE: "unavailable"}


def _login_event(outcome: str, username: str, role: str | None = None) -> None:
    security_log.record("login", outcome, principal=username or None,
                        detail={"role": role} if role else None)


def _step_kind(payload) -> str:
    """`recovery_code` when the second step carries only a recovery code, else `totp`."""
    body = payload if isinstance(payload, dict) else {}
    recovery = str(body.get("recovery_code") or "").strip()
    return "recovery_code" if recovery and not str(body.get("code") or "").strip() else "totp"


def _step_event(kind: str, outcome: str, username: str | None) -> None:
    security_log.record(kind, outcome, principal=username)
```

- `session_create`: `_login_event("rate_limited", username)` before `return rate_limited(...)`; `_login_event("fail", username)` before the 401; `_login_event("ok", username, "viewer")` before the viewer's `return _start_session(outcome.result)`.
- `_admin_step(fields, username)`: right after `state = totp_state()`, `_login_event(_ADMIN_STEP_OUTCOME[state], username, "admin")` — table-driven, no new branch.
- `_expired()`: `_step_event("totp", "expired", None)` first.
- `session_totp`: read `payload = request.get_json(silent=True)` once (pass it to `_verifier`), `kind = _step_kind(payload)` after the `TOTP_OFF` check, then one `_step_event(kind, <outcome>, username)` before each later return: `unavailable` (state, and the `TotpKeyMissing` except), `invalid` (no verifier), `rate_limited`, `fail`, and `ok` before `_start_session(...)`. No other change; complexity stays under 10.

- [ ] **Step 4: 2FA and token events in `swingbot/admin/api_v1/security.py`**

Import `from swingbot.admin import security_log`. Add:

```python
def _who() -> str | None:
    return (_app.resolve_principal() or {}).get("username")


def _event(kind: str, outcome: str, **detail) -> None:
    """One security event for the signed-in admin; `detail` holds ids and names
    only (security_log.clean_detail drops anything secret-named anyway)."""
    security_log.record(kind, outcome, principal=_who(), detail=detail or None)


def _refusal_code(refusal) -> str:
    """The v1 error code inside an `error(...)` / `rate_limited(...)` tuple."""
    body = refusal[0].get_json(silent=True) or {}
    return str((body.get("error") or {}).get("code") or "refused")
```

Then, one `_event` before each return (never with a code, QR, secret or recovery code in `detail`):
- `totp_enrol`: `("totp_enrol", "unavailable")` on `TotpKeyMissing`, `"conflict"` on `AlreadyEnrolled`, `"started"` on success.
- `totp_confirm`: `"conflict"` (nothing pending), `"unavailable"` (`TotpKeyMissing`), `"fail"` (`None`), `"ok"` (codes returned).
- `security_recovery_codes` / `security_totp_disable`: `_event("recovery_regenerate" | "totp_disable", _refusal_code(refusal))` before returning a refusal, `"ok"` on success.
- `tokens_mint`: `_event("token_create", "invalid")` in the `ValueError` branch; on success `_event("token_create", "ok", token_id=item["id"], prefix=item["prefix"], scope=item["scope"], name=item["name"])`.
- `tokens_revoke`: `_event("token_revoke", "not_found", token_id=token_id)` before the 404, `"ok"` with `token_id=token_id` before the 200.

Module docstring: "V272-38 records a security event at every 2FA and token action (ids and names, never a secret)."

- [ ] **Step 5: First use per hour in `swingbot/admin/api_tokens.py`**

```python
def use_event_due(last_used_at: datetime | None, now: datetime) -> bool:
    """True for the first touch in a clock hour (spec C4: token first-use-per-hour).
    Asked only when _touch_if_due writes, which is at most once a minute."""
    return last_used_at is None or last_used_at < now.replace(minute=0, second=0, microsecond=0)
```

In `_touch_if_due(row, now)`, inside its `try` and right after `api_tokens_repo().touch(row["id"], now)`:

```python
        if use_event_due(row["last_used_at"], now):
            from swingbot.admin import security_log   # lazy: keeps this module's imports admin-free
            security_log.record("token_use", "ok", principal=f"token:{row['prefix']}",
                                detail={"token_id": row["id"], "scope": row["scope"]})
```

Module docstring: "imports nothing from swingbot.admin at module level (security_log is imported lazily for the first-use event, V272-38)".

- [ ] **Step 6: Run the tests**

```bash
for f in tests/admin_security/test_security_events.py tests/admin_security/test_totp_login.py \
  tests/admin_security/test_totp_enrolment.py tests/admin_security/test_api_tokens.py \
  tests/admin_security/test_token_scope.py tests/admin/test_api_v1_session.py \
  tests/admin/test_login_limiter.py tests/admin/test_viewer_login.py; do
  python scripts/dev/testrun.py file "$f" || echo "FAILED: $f"
done
python scripts/dev/complexity_gate.py
```

Expected: no `FAILED:` line, `0 failed` and `0 xfailed` each; the gate passes (`session_totp` and `session_create` gain calls, not branches). Also run the file holding V272-32's regenerate/disable tests (`git grep -ln "recovery-codes" -- tests/admin_security`).

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/session.py swingbot/admin/api_v1/security.py swingbot/admin/api_tokens.py tests/admin_security/test_security_events.py
git commit -m "feat(v272): security events at sign-in, 2FA, token mint, revoke and hourly first use (V272-38)"
```

### Task V272-38b: Settings and restart events, and the security-events route

**Model:** sonnet — two call sites in `system.py`, one in the bot's boot resolution, and one read-only admin route with its access rows; the shapes are fixed below.

**Files:**
- Modify: `swingbot/admin/api_v1/system.py` (`save_settings`, `import_settings`, `restart_bot` — V272-9; a new `_actor()`)
- Also modify (created by V272-9): `swingbot/core/infra/restart_requests.py` (`resolve_at_boot` — V272-10; a new `_record_outcome`)
- Also modify (created by V272-30b): `swingbot/admin/api_v1/security.py` (route `security_events_list`)
- Modify: `swingbot/admin/access.py` (`TOKEN_NEVER` gains `/api/v1/system/security-events`: controller decision, the security log is not token-readable)
- Modify: `tests/admin/access_expectations.py` (`_SECURITY` gains the GET row)
- Also modify (created by V272-27): `tests/admin_security/test_security_events.py` (more tests appended)

**Interfaces:**
- Consumes: `security_log.record`, `security_events_repo().recent(n)` (V272-27); `restart_requests.submit`, `RestartRefused(.code, .retry_after)`, `resolve_at_boot`, `restart_requests_repo` (V272-9, V272-10); `security._event`, `_who` and the test helpers `_events`, `_outcomes`, `_stored` (V272-38); `access.TOKEN_NEVER` (V272-35); fixtures `logged_in`, `client`, `auth`, `viewer_client`.
- Produces: `GET /api/v1/system/security-events` → 200 `{"events": [{"ts", "kind", "principal", "ip", "outcome", "detail"}]}`, newest first, at most `security.EVENTS_SHOWN = 50`; an empty log is `{"events": []}`; 503 `unavailable` when the store cannot be read; 401 anonymous, 403 viewer, 403 any token. Events: `settings_change` `ok` with detail `{"source": "save", "keys": [<changed keys>]}` or `{"source": "import", "applied": <int>}`; `restart_request` `ok` (detail `{"request_id"}`), `conflict`, `rate_limited` (detail `{"retry_after"}`); `restart_outcome` `completed` | `superseded_by_restart` | `expired` with principal `bot`, detail `{"request_id"}`, no IP. V272-41's panel reads this route.

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_security_events.py`:

```python
# --- V272-38b: settings, restart, the route ------------------------------------------

EVENTS_URL = "/api/v1/system/security-events"


def test_a_settings_save_records_key_names_only(logged_in):
    r = logged_in.put("/api/v1/system/settings", json={"settings": {
        "LOG_LEVEL": "DEBUG", "DISCORD_TOKEN": "new-token-value-9"}})
    assert r.status_code == 200
    (event,) = _events("settings_change")
    assert event["principal"] == "admin" and event["detail"]["source"] == "save"
    assert sorted(event["detail"]["keys"]) == ["DISCORD_TOKEN", "LOG_LEVEL"]
    assert "new-token-value-9" not in _stored()


def test_a_settings_import_records_the_applied_count(logged_in):
    r = logged_in.post("/api/v1/system/settings/import",
                       json={"text": "LOG_LEVEL=DEBUG\nNOT_A_FIELD=1\n"})
    assert r.status_code == 200
    (event,) = _events("settings_change")
    assert event["detail"] == {"source": "import", "applied": r.get_json()["applied"]}


def test_a_restart_request_and_its_refusal_are_recorded(logged_in):
    first = logged_in.post("/api/v1/system/bot/restart")
    assert first.status_code == 202
    assert logged_in.post("/api/v1/system/bot/restart").status_code == 409
    assert _outcomes("restart_request") == ["conflict", "ok"]
    (ok,) = [e for e in _events("restart_request") if e["outcome"] == "ok"]
    assert ok["detail"] == {"request_id": first.get_json()["request"]["id"]}


def test_each_boot_outcome_is_recorded_by_the_bot(monkeypatch):
    from swingbot.core.infra import restart_requests as rr

    boot = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
    rows = [{"id": i, "status": "requested", "requested_at": boot - timedelta(seconds=20)}
            for i in (4, 5)]

    class Repo:
        def requested(self):
            return rows

        def watcher_state(self):
            return {"last_handled_id": 4}

        def set_status(self, *_a):
            pass
    monkeypatch.setattr(rr, "restart_requests_repo", lambda: Repo())
    assert rr.resolve_at_boot(boot) == [(4, "completed"), (5, "superseded_by_restart")]
    assert _outcomes("restart_outcome") == ["completed", "superseded_by_restart"]
    assert {(e["principal"], e["ip"]) for e in _events("restart_outcome")} == {("bot", None)}
    assert sorted(e["detail"]["request_id"] for e in _events("restart_outcome")) == [4, 5]


def test_the_route_lists_the_last_50_newest_first(logged_in):
    for i in range(55):
        security_log.record("token_use", "ok", principal=f"p{i}")
    events = logged_in.get(EVENTS_URL).get_json()["events"]
    assert len(events) == 50
    assert set(events[0]) == {"ts", "kind", "principal", "ip", "outcome", "detail"}
    assert [e["ts"] for e in events] == sorted((e["ts"] for e in events), reverse=True)


def test_an_empty_log_is_an_empty_list_and_a_broken_store_is_503(logged_in, monkeypatch):
    from swingbot.admin.api_v1 import security as security_v1

    class Empty:
        def recent(self, n=50):
            return []
    monkeypatch.setattr(security_v1, "security_events_repo", lambda: Empty())
    assert logged_in.get(EVENTS_URL).get_json() == {"events": []}

    class Broken:
        def recent(self, n=50):
            raise RuntimeError("db down")
    monkeypatch.setattr(security_v1, "security_events_repo", lambda: Broken())
    r = logged_in.get(EVENTS_URL)
    assert r.status_code == 503 and r.get_json()["error"]["code"] == "unavailable"


def test_only_an_admin_session_reads_the_log(client, auth, viewer_client):
    from tests.admin.api_v1_contract import assert_error

    fresh = client.application.test_client()
    assert_error(fresh.get(EVENTS_URL), "auth", 401)
    assert_error(fresh.get(EVENTS_URL, headers=auth), "forbidden", 403)
    viewer, _row = viewer_client
    assert_error(viewer.get(EVENTS_URL), "forbidden", 403)
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first. Run: `python scripts/dev/testrun.py file tests/admin_security/test_security_events.py`
Expected: the V272-27 and V272-38 tests PASS; the new ones FAIL — no settings or restart events, and the route answers 404 `not_found`.

- [ ] **Step 3: Settings and restart events in `swingbot/admin/api_v1/system.py`**

```python
def _actor() -> str:
    """The signed-in principal's name, for audit rows (the admin session in practice)."""
    from swingbot.admin import app as _app
    return (_app.resolve_principal() or {}).get("username") or "admin"
```

- `save_settings`: right after `append_settings_audit(diff)`, `security_log.record("settings_change", "ok", principal=_actor(), detail={"source": "save", "keys": [row["key"] for row in diff]})` (key names only; `diff` already masks values, and no value is passed).
- `import_settings`: after `applied, unknown = import_env_text(text)`, `security_log.record("settings_change", "ok", principal=_actor(), detail={"source": "import", "applied": applied})`.
- `restart_bot`: `requested_by = _actor()` (replacing its inline lookup); in the `RestartRefused` branch, `security_log.record("restart_request", refused.code, principal=requested_by, detail={"retry_after": refused.retry_after} if refused.retry_after else None)` before `return _refused(refused)`; on success, `security_log.record("restart_request", "ok", principal=requested_by, detail={"request_id": row["id"]})` before the 202.

Import `security_log` lazily inside each function (`from swingbot.admin import security_log`), as `system.py` imports its other admin helpers. `_validate` and `import_env_text` gain nothing.

- [ ] **Step 4: Restart outcomes in `swingbot/core/infra/restart_requests.py`**

```python
def _record_outcome(row_id: int, status: str) -> None:
    """One restart_outcome security event per resolved row (spec C4). The bot
    has no request context, so the IP is None. Imported lazily: the bot loads
    the admin package (flask + login_limiter only) only when a row resolves."""
    from swingbot.admin import security_log
    security_log.record("restart_outcome", status, principal="bot", detail={"request_id": row_id})
```

In `resolve_at_boot`'s loop, call `_record_outcome(row_id, status)` right after `repo.set_status(...)` and the log line. `record` never raises; the loop's `try` covers the import.

- [ ] **Step 5: The route, its access rows and `TOKEN_NEVER`**

In `swingbot/admin/api_v1/security.py`, import `logging` (`log = logging.getLogger(__name__)`) and `from swingbot.core.db.repositories.security_events import security_events_repo` at module level (the test patches the module attribute), then:

```python
#: v272 C4: Settings -> System shows the last 50 security events.
EVENTS_SHOWN = 50
EVENTS_UNREADABLE = "The security log cannot be read right now."


@api_v1.route("/system/security-events", methods=["GET"])
@require_auth
def security_events_list():
    """Newest first, at most EVENTS_SHOWN. Admin session only: /api/v1/system
    is admin-only for viewers, and TOKEN_NEVER keeps every token off it."""
    try:
        events = security_events_repo().recent(EVENTS_SHOWN)
    except Exception:
        log.exception("security_events could not be read")
        return error("unavailable", EVENTS_UNREADABLE, 503)
    return jsonify({"events": events})
```

In `swingbot/admin/access.py`, append `"/api/v1/system/security-events"` to `TOKEN_NEVER` with the comment `# v272 C4 (V272-38b): the security log is not token-readable (controller decision)`. `test_token_route_classification.py` picks the new row up on its own.

In `tests/admin/access_expectations.py`, add `("/system/security-events", "GET")` to `_SECURITY`.

- [ ] **Step 6: Run the tests**

```bash
for f in tests/admin_security/test_security_events.py tests/admin/test_access_contract.py \
  tests/admin_security/test_token_route_classification.py tests/admin_security/test_token_scope.py \
  tests/admin_security/test_bot_restart_requests.py tests/infra/test_restart_resolution.py \
  tests/admin/test_api_v1_system_settings.py tests/admin/test_api_v1_system_scan.py; do
  python scripts/dev/testrun.py file "$f" || echo "FAILED: $f"
done
python scripts/dev/complexity_gate.py
```

Expected: no `FAILED:` line, `0 failed` and `0 xfailed` each; the gate passes (`save_settings`, `import_settings`, `restart_bot` and `resolve_at_boot` gain calls, not branches; `_validate` is untouched). `tests/infra/test_restart_resolution.py` still passes: its fake repository resolves rows, and the event write goes to the test database or, without one, logs a warning and never raises.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/system.py swingbot/core/infra/restart_requests.py swingbot/admin/api_v1/security.py swingbot/admin/access.py tests/admin/access_expectations.py tests/admin_security/test_security_events.py
git commit -m "feat(v272): settings, restart request and boot outcome events; GET /system/security-events, admin session only (V272-38b)"
```
