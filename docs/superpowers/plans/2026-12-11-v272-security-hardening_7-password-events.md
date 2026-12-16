# v272 — Security hardening, part 7: admin password hash and the set-password script

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-11-v272-security-hardening-design.md](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C1; Testing)
**Index:** [2026-12-11-v272-security-hardening_0-index.md](2026-12-11-v272-security-hardening_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks: V272-24 (admin password module), V272-24b (its wiring: delegation, both entry paths, the suite fixture), V272-25 (set-password script), V272-25b (`ADMIN_PASSWORD` leaves schema, compose, CI and the read-only smoke). The C tables and the security-event store are part 7b (`2026-12-11-v272-security-hardening_7b-tables-events.md`, V272-26..V272-27b).

Order: V272-24 → 24b → 25 → 25b, sequential. Any of them may pair with a part 7b task (disjoint files).

**One rule binds V272-24b and V272-25b together:** no push between them. After V272-24b the admin refuses to start on a plaintext-only `.env` in production mode, and the CI smoke container still passes `ADMIN_PASSWORD` until V272-25b rewrites it. Nothing in this part deploys; V272-42 rolls Part C out (it must set `ADMIN_PASSWORD_HASH` on the VM **before** the image carrying V272-24b starts).

# Phase 7 — Admin password and the auth tables

### Task V272-24: Admin password hash and refuse-to-start

**Model:** opus — the credential check every admin sign-in will run and the start-up rule that can lock the admin out; constant-time and one-hash-check properties are the point.

(Split at write time for the 20 KB task cap: this task builds and tests the module alone, nothing calls it yet; V272-24b, directly below, wires it into `app.py`, both entry paths and the admin suite's fixture.)

**Files:**
- Create: `swingbot/admin/admin_password.py`
- Create: `tests/admin_security/test_admin_password_hash.py`

**Interfaces:**
- Consumes: Fields `ADMIN_PASSWORD_HASH` (internal, sensitive, default `""`) and `ADMIN_ENV` (internal select, default `production`) from V272-1 — read here through `os.environ`, see below; `principals._dummy_hash()` (`swingbot/admin/principals.py:39`); `tests/admin_security/conftest.py` (V272-1).
- Produces: `admin_password.verify_admin_credentials(username: str, password: str) -> bool`; `admin_password.startup_problem(env: str, password_hash: str, plaintext: str) -> str | None`; `admin_password.enforce_startup() -> None` (one `CRITICAL` line `admin refuses to start: <problem>` + `SystemExit(1)`; on the development fallback one `WARNING` `DEPRECATION`); `admin_password.current_env() -> str` (`"development"` or `"production"`); `admin_password.well_formed(pw_hash: str) -> bool`; `admin_password._check(pw_hash, password) -> bool` (the one hash-check seam tests spy on); constants `DEFAULT_PASSWORD = "admin"`, `MISSING`, `MALFORMED`, `DEFAULT_ACCEPTED`, `DEV_EMPTY`, `DEPRECATION`.

**Why os.environ, not `config.ADMIN_PASSWORD_HASH`:** `config.reload()` runs `load_dotenv(override=True)`, so `os.environ` tracks `.env` in production exactly as config does. In tests it is the only source that survives: Settings tests write a tmp `.env` and the next request reloads config, which would reset a monkeypatched config attribute to the Field default `""` — but leaves an `os.environ` key the tmp file lacks alone. `app.ADMIN_USERNAME`/`ADMIN_PASSWORD` already read `os.environ` for the same reason.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_admin_password_hash.py`:

```python
"""V272-24 (spec C1): the admin password hash and the start-up rule.

admin_password reads os.environ at call time, so each test sets the keys it
needs with monkeypatch.setenv. Hashes here are one-iteration PBKDF2 (cheap);
production writes scrypt (scripts/ops/set_admin_password.py). Settings never
showing or writing ADMIN_PASSWORD_HASH is V272-1's test_internal_fields.py.
V272-24b appends the wiring tests (entry paths, app delegation, sign-in)."""
import ast
import logging
import pathlib

import pytest
from werkzeug.security import generate_password_hash

from swingbot.admin import admin_password as ap

ROOT = pathlib.Path(__file__).resolve().parents[2]
FAST = "pbkdf2:sha256:1"


def _hash(password):
    return generate_password_hash(password, method=FAST)


ADMIN_HASH = _hash("admin")
GOOD = _hash("a-long-admin-password")


@pytest.fixture
def env(monkeypatch):
    def _set(*, user="boss", pw_hash="", mode="production", plaintext=None):
        monkeypatch.setenv("ADMIN_USERNAME", user)
        monkeypatch.setenv("ADMIN_PASSWORD_HASH", pw_hash)
        monkeypatch.setenv("ADMIN_ENV", mode)
        if plaintext is None:
            monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
        else:
            monkeypatch.setenv("ADMIN_PASSWORD", plaintext)
    return _set


@pytest.fixture
def checks(monkeypatch):
    """Every hash check verify_admin_credentials runs, as (hash, password)."""
    seen, real = [], ap._check

    def spy(pw_hash, password):
        seen.append((pw_hash, password))
        return real(pw_hash, password)
    monkeypatch.setattr(ap, "_check", spy)
    return seen


# --- verify_admin_credentials -------------------------------------------------

def test_the_right_pair_matches_against_the_hash(env, checks):
    env(pw_hash=GOOD)
    assert ap.verify_admin_credentials("boss", "a-long-admin-password") is True
    assert checks == [(GOOD, "a-long-admin-password")]


@pytest.mark.parametrize("username,password", [
    ("boss", "wrong-password-1"), ("boss", ""), ("Boss", "a-long-admin-password")])
def test_a_wrong_password_or_username_fails(env, username, password):
    env(pw_hash=GOOD)
    assert ap.verify_admin_credentials(username, password) is False


def test_an_unknown_username_pays_for_one_dummy_check(env, checks):
    from swingbot.admin import principals
    env(pw_hash=GOOD)
    assert ap.verify_admin_credentials("nobody", "a-long-admin-password") is False
    assert checks == [(principals._dummy_hash(), "a-long-admin-password")]


def test_production_never_reads_the_plaintext(env, checks):
    env(plaintext="admin")                    # production, no hash
    assert ap.verify_admin_credentials("boss", "admin") is False
    assert len(checks) == 1                   # one dummy check all the same


def test_production_with_a_hash_ignores_the_plaintext(env):
    env(pw_hash=GOOD, plaintext="plain-other")
    assert ap.verify_admin_credentials("boss", "plain-other") is False


def test_development_falls_back_to_the_plaintext_only_without_a_hash(env):
    env(mode="development", plaintext="local-pass")
    assert ap.verify_admin_credentials("boss", "local-pass") is True
    assert ap.verify_admin_credentials("boss", "other") is False
    assert ap.verify_admin_credentials("someone", "local-pass") is False
    env(mode="development", pw_hash=_hash("hashed-pass-123"), plaintext="local-pass")
    assert ap.verify_admin_credentials("boss", "local-pass") is False
    assert ap.verify_admin_credentials("boss", "hashed-pass-123") is True


def test_development_with_an_empty_plaintext_lets_no_one_in(env):
    env(mode="development", plaintext="")
    assert ap.verify_admin_credentials("boss", "") is False


@pytest.mark.parametrize("bad", ["not-a-hash", "md5$salt$abc"])
def test_a_malformed_hash_is_a_refusal_not_an_exception(env, bad):
    env(pw_hash=bad)          # werkzeug 3 raises ValueError on "md5"; _check turns it into False
    assert ap.verify_admin_credentials("boss", bad) is False


@pytest.mark.parametrize("raw,expected", [
    ("development", "development"), (" Development ", "development"),
    ("production", "production"), ("dev", "production"), ("", "production")])
def test_anything_but_development_is_production(monkeypatch, raw, expected):
    monkeypatch.setenv("ADMIN_ENV", raw)
    assert ap.current_env() == expected


# --- startup_problem / enforce_startup ----------------------------------------

@pytest.mark.parametrize("mode,pw_hash,plaintext,problem", [
    ("production", "", "", ap.MISSING),
    ("production", "", "admin", ap.MISSING),
    ("production", "garbage", "", ap.MALFORMED),
    ("production", ADMIN_HASH, "", ap.DEFAULT_ACCEPTED),
    ("production", GOOD, "admin", None),
    ("development", "", "", ap.DEV_EMPTY),
    ("development", "", "admin", None),
    ("development", ADMIN_HASH, "", None),
    ("development", "garbage", "", ap.MALFORMED),
])
def test_startup_problem(mode, pw_hash, plaintext, problem):
    assert ap.startup_problem(mode, pw_hash, plaintext) == problem


def _own(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == ap.__name__]


def test_a_refused_start_is_one_critical_line_and_exit_1(env, caplog):
    env(pw_hash=ADMIN_HASH, plaintext="plain-secret")
    with caplog.at_level(logging.DEBUG, logger=ap.__name__), pytest.raises(SystemExit) as stop:
        ap.enforce_startup()
    assert stop.value.code == 1
    assert _own(caplog) == [(logging.CRITICAL, f"admin refuses to start: {ap.DEFAULT_ACCEPTED}")]
    assert ADMIN_HASH not in caplog.text and "plain-secret" not in caplog.text


def test_a_missing_hash_in_production_refuses(env, caplog):
    env(plaintext="admin")
    with caplog.at_level(logging.DEBUG, logger=ap.__name__), pytest.raises(SystemExit):
        ap.enforce_startup()
    assert _own(caplog) == [(logging.CRITICAL, f"admin refuses to start: {ap.MISSING}")]


def test_a_sound_hash_starts_silently(env, caplog):
    env(pw_hash=GOOD)
    with caplog.at_level(logging.DEBUG, logger=ap.__name__):
        ap.enforce_startup()
    assert _own(caplog) == []


def test_the_development_fallback_starts_with_a_deprecation_warning(env, caplog):
    env(mode="development", plaintext="local-pass")
    with caplog.at_level(logging.DEBUG, logger=ap.__name__):
        ap.enforce_startup()
    assert _own(caplog) == [(logging.WARNING, ap.DEPRECATION)]


def test_the_module_imports_nothing_from_swingbot_admin_at_import_time():
    """admin_ui.py imports it before gunicorn exec; principals stays lazy."""
    tree = ast.parse((ROOT / "swingbot" / "admin" / "admin_password.py").read_text(encoding="utf-8"))
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    assert not [ast.unparse(n) for n in top if "swingbot" in ast.unparse(n)]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Expected: FAIL at import — no module `swingbot.admin.admin_password`. (No database needed by this file yet.)

- [ ] **Step 3: Write `swingbot/admin/admin_password.py`**

```python
"""v272 C1: the `.env` admin's password, as a hash, and the start-up rule.

ADMIN_PASSWORD_HASH (werkzeug scrypt, written only by
scripts/ops/set_admin_password.py) replaces the plaintext ADMIN_PASSWORD. The
plaintext is read only when the hash is empty AND ADMIN_ENV is `development`
(a local instance), with a deprecation warning at every start; that fallback
is deleted next release.

Every value is read from os.environ at call time: config.reload() runs
load_dotenv(override=True), so os.environ tracks .env in production, and the
admin test suite pins these keys with monkeypatch.setenv, which a reload of a
tmp .env lacking them leaves alone. Nothing from swingbot is imported at
import time (principals only lazily, for the dummy hash), so admin_ui.py runs
the start-up check before gunicorn replaces the process. Nothing here logs or
returns a password or a hash.
"""
from __future__ import annotations

import hmac
import logging
import os

from werkzeug.security import check_password_hash

log = logging.getLogger(__name__)

DEFAULT_PASSWORD = "admin"
HASH_METHODS = ("scrypt", "pbkdf2")
MISSING = "ADMIN_PASSWORD_HASH is empty; set it with scripts/ops/set_admin_password.py"
MALFORMED = ("ADMIN_PASSWORD_HASH is not a werkzeug password hash; "
             "set it with scripts/ops/set_admin_password.py")
DEFAULT_ACCEPTED = ("ADMIN_PASSWORD_HASH accepts the default password 'admin'; "
                    "set a new one with scripts/ops/set_admin_password.py")
DEV_EMPTY = "ADMIN_ENV=development needs ADMIN_PASSWORD_HASH or ADMIN_PASSWORD in .env"
DEPRECATION = ("ADMIN_PASSWORD (plaintext) is deprecated and read only because "
               "ADMIN_ENV=development and ADMIN_PASSWORD_HASH is empty; run "
               "scripts/ops/set_admin_password.py -- the fallback goes next release")


def current_env() -> str:
    """`development` only when .env says exactly that; anything else is
    production (the Field's own fallback: a typo never relaxes security)."""
    value = os.environ.get("ADMIN_ENV", "").strip().lower()
    return "development" if value == "development" else "production"


def _inputs() -> tuple[str, str, str, str]:
    env = os.environ
    return (env.get("ADMIN_USERNAME", "admin"), env.get("ADMIN_PASSWORD_HASH", "").strip(),
            current_env(), env.get("ADMIN_PASSWORD", ""))


def _check(pw_hash: str, password: str) -> bool:
    """check_password_hash, False (never an exception) for a malformed hash."""
    try:
        return check_password_hash(pw_hash, password)
    except ValueError:
        return False


def _dummy_hash() -> str:
    from swingbot.admin import principals   # lazy: see the module docstring
    return principals._dummy_hash()


def well_formed(pw_hash: str) -> bool:
    """`<method>[:params]$<salt>$<hash>` with a method werkzeug still checks."""
    method = pw_hash.split("$", 1)[0].split(":", 1)[0]
    return pw_hash.count("$") == 2 and method in HASH_METHODS


def verify_admin_credentials(username: str, password: str) -> bool:
    """Constant-time username compare, then exactly one password check.

    A wrong username, or production with no hash, still runs one hash check
    against principals' dummy hash, so the response time does not say which
    field was wrong. The plaintext fallback runs only in development with no
    hash, compared in constant time."""
    expected_user, pw_hash, env, plaintext = _inputs()
    user_ok = hmac.compare_digest(username.encode("utf-8"), expected_user.encode("utf-8"))
    if env == "development" and not pw_hash:
        pass_ok = hmac.compare_digest(password.encode("utf-8"), plaintext.encode("utf-8"))
        return user_ok and pass_ok and bool(plaintext)
    use_real = user_ok and bool(pw_hash)
    matched = _check(pw_hash if use_real else _dummy_hash(), password)
    return use_real and matched


def startup_problem(env: str, password_hash: str, plaintext: str) -> str | None:
    """Why the admin must not start, or None. Production: a missing, malformed
    or default ('admin') hash. Development: a hash must at least be well
    formed; with none, the plaintext must exist. Costs one hash check."""
    if env == "development" and not password_hash:
        return None if plaintext else DEV_EMPTY
    if not password_hash:
        return MISSING
    if not well_formed(password_hash):
        return MALFORMED
    if env != "development" and _check(password_hash, DEFAULT_PASSWORD):
        return DEFAULT_ACCEPTED
    return None


def enforce_startup() -> None:
    """Refuse to start with one log line and exit 1; warn on the fallback.

    admin_ui.py calls it before gunicorn replaces the process (logging is not
    configured there yet: the line reaches stderr through logging's last-resort
    handler, so `docker compose logs admin` shows it), admin_wsgi.py again in
    the worker once logging is set up."""
    _user, pw_hash, env, plaintext = _inputs()
    problem = startup_problem(env, pw_hash, plaintext)
    if problem:
        log.critical("admin refuses to start: %s", problem)
        raise SystemExit(1)
    if not pw_hash:
        log.warning(DEPRECATION)
```

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (every function here under 6).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/admin_password.py tests/admin_security/test_admin_password_hash.py
git commit -m "feat(v272): admin password hash check and start-up rule (V272-24)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-24b: Admin sign-in on the hash, both entry paths refuse to start

**Model:** opus — the admin suite's shared fixture (every admin-family suite imports it), the credential path of every sign-in, and a start-up gate that must run before `os.execv` hands the process to gunicorn.

**Files:**
- Modify: `swingbot/admin/app.py` (import block ~:52; `ADMIN_PASSWORD` global :59; `credentials_match` :204-214; module docstring :13-24)
- Modify: `admin_wsgi.py` (between `admin_ui.setup_logging()` and `deploy_marker.record_boot("admin")`; docstring list)
- Modify: `admin_ui.py` (the `if __name__ == "__main__":` block, before `_maybe_exec_gunicorn()`)
- Modify: `tests/admin/conftest.py` (module docstring; imports; `admin_app` after `monkeypatch.setenv("ADMIN_PASSWORD", "admin")` ~:81)
- Modify: `tests/admin/test_viewer_login.py` (one test after `test_a_missing_table_refuses_viewers_and_keeps_the_admin`)
- Also modify: `tests/admin_security/test_admin_password_hash.py` (created by V272-24: wiring tests appended)

**Interfaces:**
- Consumes: V272-24's `admin_password.verify_admin_credentials`, `enforce_startup`.
- Produces: `app.credentials_match(username, password)` delegates to `admin_password.verify_admin_credentials` (signature unchanged; api_v1 keeps calling `_app.credentials_match`); `app.ADMIN_PASSWORD` default becomes `""` (still the `_password_hash()` pin input until V272-33); `admin_app` pins `ADMIN_ENV=production` and an `ADMIN_PASSWORD_HASH` of `"admin"` (one-iteration PBKDF2) in `os.environ` for every admin-family suite; `admin_wsgi.py` and `admin_ui.py` call `admin_password.enforce_startup()`.

`_password_hash()` session pinning is **not** changed here (V272-33 replaces it with the epoch): pinning on the hash would end the session of every V272-1 test that writes a fake `ADMIN_PASSWORD_HASH` into its tmp `.env` and then makes a request.

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_admin_password_hash.py`:

```python
# --- V272-24b: both entry paths run the check ---------------------------------

def _sources(nodes):
    return [ast.unparse(node) for node in nodes]


def _at(sources, needle):
    return next(i for i, s in enumerate(sources) if needle in s)


def test_the_gunicorn_worker_checks_before_the_boot_record_and_the_app():
    tree = ast.parse((ROOT / "admin_wsgi.py").read_text(encoding="utf-8"))
    sources = _sources(tree.body)
    order = [_at(sources, n) for n in (
        "admin_ui.setup_logging()", "admin_password.enforce_startup()",
        "deploy_marker.record_boot('admin')", "from swingbot.admin.app import app")]
    assert order == sorted(order) and len(set(order)) == 4


def test_admin_ui_checks_before_gunicorn_replaces_the_process():
    tree = ast.parse((ROOT / "admin_ui.py").read_text(encoding="utf-8"))
    main = next(n for n in tree.body
                if isinstance(n, ast.If) and "__name__" in ast.unparse(n.test))
    sources = _sources(main.body)
    assert _at(sources, "admin_password.enforce_startup()") < _at(sources, "_maybe_exec_gunicorn()")


# --- V272-24b: the app delegates; the suite's admin signs in through the hash -

def test_app_credentials_match_delegates(admin_app, monkeypatch):
    import swingbot.admin.app as app_module
    seen = []
    monkeypatch.setattr(ap, "verify_admin_credentials", lambda u, p: seen.append((u, p)) or True)
    assert app_module.credentials_match("u", "p") is True and seen == [("u", "p")]


def test_the_suite_pins_a_hash_in_production_mode(admin_app):
    import os
    assert os.environ["ADMIN_ENV"] == "production"
    assert ap.startup_problem("production", os.environ["ADMIN_PASSWORD_HASH"], "") \
        == ap.DEFAULT_ACCEPTED      # "admin", deliberately: the fixtures sign in as admin/admin


def test_the_suite_admin_signs_in_through_the_pinned_hash(client):
    ok = client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
    assert ok.status_code == 200 and ok.get_json()["role"] == "admin"


def test_a_plaintext_admin_password_no_longer_signs_in(client, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "plaintext-only")
    r = client.post("/api/v1/session", json={"username": "admin", "password": "plaintext-only"})
    assert r.status_code == 401
```

In `tests/admin/test_viewer_login.py`, directly after `test_a_missing_table_refuses_viewers_and_keeps_the_admin`:

```python
def test_the_env_admin_is_checked_against_the_hash_not_the_plaintext(admin_app, monkeypatch):
    """v272 C1: the conftest pins ADMIN_PASSWORD_HASH (of "admin") in production
    mode; a different plaintext ADMIN_PASSWORD opens nothing."""
    monkeypatch.setenv("ADMIN_PASSWORD", "plaintext-only")
    app = _app()
    assert app.login_session_fields("admin", "plaintext-only") is None
    assert app.login_session_fields("admin", "admin")["role"] == "admin"
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (a refused admin sign-in falls through to `admin_users`).
Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Expected: FAIL — the two entry-path tests (`StopIteration`: no `enforce_startup` call), `test_app_credentials_match_delegates` (the old body never calls the spy), `test_the_suite_pins_a_hash_in_production_mode` (`KeyError` or a missing hash), `test_a_plaintext_admin_password_no_longer_signs_in` (200). V272-24's tests still PASS.

- [ ] **Step 3: Delegate from `app.py`**

In `swingbot/admin/app.py`:

1. In the import block, after `from . import login_limiter`, add `from . import admin_password`.
2. Replace `ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")` (:59) with:

```python
# v272 C1: no longer a credential -- admin_password.py checks
# ADMIN_PASSWORD_HASH (the plaintext only in development). Kept, default "",
# because _password_hash() still pins sessions to it until V272-33's epoch.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
```

3. Replace `credentials_match` (:204-214) with:

```python
def credentials_match(username: str, password: str) -> bool:
    """The `.env` admin's username/password check (v148, spec O2; v272 C1).

    admin_password.verify_admin_credentials compares the username in constant
    time and runs exactly one hash check against ADMIN_PASSWORD_HASH (the
    dummy hash for a wrong username). It reads os.environ at call time; api_v1
    reaches this function as `_app.credentials_match`."""
    return admin_password.verify_admin_credentials(username, password)
```

4. In the module docstring, replace `it's protected by a single ADMIN_USERNAME/ADMIN_PASSWORD
from the environment` with `it's protected by ADMIN_USERNAME and ADMIN_PASSWORD_HASH from the
environment (v272 C1, admin_password.py)`, and `Two ways in, both checked against the same ADMIN_USERNAME/ADMIN_PASSWORD:` with `Two ways in, both checked by credentials_match:`. The rest stays (V272-36 rewrites the Basic paragraph). If `hmac` is now unused in `app.py`, leave it: `_password_hash` and `_admin_session_valid` still use it.

- [ ] **Step 4: Run the check on both entry paths**

`admin_wsgi.py`: between `admin_ui.setup_logging()` and `deploy_marker.record_boot("admin")` insert:

```python
# v272 C1: never serve without a sound ADMIN_PASSWORD_HASH. gunicorn imports
# this module in its worker; admin_ui.py already checked once before exec.
from swingbot.admin import admin_password  # noqa: E402
admin_password.enforce_startup()
```

and in its docstring's numbered list insert `2. the v272 start-up rule (admin_password.enforce_startup): no sound ADMIN_PASSWORD_HASH, no admin,` and renumber the rest (3–5).

`admin_ui.py`: the `__main__` block becomes:

```python
if __name__ == "__main__":
    # v272 C1: first of all, before gunicorn replaces this process: a missing,
    # malformed or default ADMIN_PASSWORD_HASH stops the container with one
    # line on stderr and nothing serves. `config` (imported above) has loaded
    # .env into os.environ already.
    from swingbot.admin import admin_password
    admin_password.enforce_startup()
    # v148: before logging and record_boot, so neither runs twice -- under
    # gunicorn, admin_wsgi.py does both in the worker.
    _maybe_exec_gunicorn()
    # Logging first, so anything logged while importing the app lands in admin.log.
    setup_logging()
    from swingbot.admin.app import main
    from swingbot.core.infra.deploy_marker import record_boot
    record_boot("admin")
    main()
```

`docker compose run --rm admin python scripts/ops/<x>.py` replaces the command, so a refusing admin never blocks the set-password script (V272-25).

- [ ] **Step 5: Pin the hash in the admin suite's fixture**

In `tests/admin/conftest.py`, add `from werkzeug.security import generate_password_hash` after `import pytest`, and in `admin_app` directly after `monkeypatch.setenv("ADMIN_PASSWORD", "admin")`:

```python
    # v272 C1: the admin signs in against ADMIN_PASSWORD_HASH in production
    # mode, as on the VM. One-iteration PBKDF2 of "admin" keeps it cheap (see
    # _fast_password_hash). os.environ, not config attributes: a test's tmp
    # .env reload never touches a key the file lacks.
    monkeypatch.setenv("ADMIN_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH",
                       generate_password_hash("admin", method="pbkdf2:sha256:1"))
```

In the module docstring, replace `a Basic
Auth header matching the module's ADMIN_USERNAME/ADMIN_PASSWORD env-var
defaults, both "admin")` with `a Basic
Auth header for admin/admin, which admin_app pins as ADMIN_USERNAME and an
ADMIN_PASSWORD_HASH of "admin", v272 C1)`. `tests/admin_perf`, `tests/admin_market`, `tests/admin_snapshots`, `tests/live_api` and `tests/admin_security` import `admin_app` from here, so they inherit the pin; the login bodies that send `app.ADMIN_PASSWORD` still send `"admin"` (the setenv above it).

- [ ] **Step 6: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py` (its rotation test still sets `app.ADMIN_PASSWORD`, which still drives `_password_hash`)
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Run: `python scripts/dev/testrun.py suite admin-security`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (`credentials_match` drops to 1).

Do **not** edit the checkout's `.env`. A local `python admin_ui.py` now needs `ADMIN_ENV=development` (or a hash) in it; say so in the task report for the partner instead.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/app.py admin_wsgi.py admin_ui.py tests/admin/conftest.py tests/admin/test_viewer_login.py tests/admin_security/test_admin_password_hash.py
git commit -m "feat(v272): admin signs in on ADMIN_PASSWORD_HASH; both entry paths refuse to start (V272-24b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-25: Set-password script

**Model:** sonnet — one small ops script: getpass twice, a line rewrite that keeps every other byte, an in-place write through V272-14's writer.

(Split at write time for the 20 KB task cap: removing `ADMIN_PASSWORD` from the schema, `.env.example`, compose, CI and the read-only smoke is V272-25b, directly below.)

**Files:**
- Create: `scripts/ops/set_admin_password.py`
- Create: `tests/scripts/test_set_admin_password.py` (suite `tooling-e-z`)

**Interfaces:**
- Consumes: `helpers._write_in_place(path: str, text: str)` (V272-14); `env_snapshot.snapshot_quietly(env_path: str) -> bool`; `principals.validate_password(password) -> str | None` (12 characters minimum); `config.ENV_PATH`.
- Produces: `set_admin_password.rewrite_env_line(text: str, key: str, value: str) -> str` (every active `key=` line, `export` form included, becomes `key='value'`, or one line is appended; every other byte kept; `ValueError` for a value containing `'`, `\n` or `\r`); `set_admin_password.write_hash(path: Path, pw_hash: str) -> None` (snapshot, `.env.bak`, then `.env` in place); `set_admin_password.main(argv=None, *, ask=getpass.getpass) -> int` (`--env-path`; prints `ok` and returns 0; returns 1 with nothing written on a mismatch, a short password or a missing file); `KEY = "ADMIN_PASSWORD_HASH"`, `HASH_METHOD = "scrypt"`. V272-33 adds the epoch bump to `main`.

Single quotes matter twice: compose reads the project `.env` for `env_file:` and interpolation and takes a single-quoted value literally, and python-dotenv expands only `${...}` — a scrypt hash (`scrypt:32768:8:1$<salt>$<hex>`) has `$` but never `{`.

- [ ] **Step 1: Write the failing tests**

Create `tests/scripts/test_set_admin_password.py`:

```python
"""V272-25 (spec C1): scripts/ops/set_admin_password.py. V272-25b appends the
checks that the plaintext ADMIN_PASSWORD left compose and the CI smoke."""
import importlib.util
import io
import pathlib

import pytest
import yaml
from dotenv import dotenv_values
from werkzeug.security import check_password_hash, generate_password_hash

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "set_admin_password", ROOT / "scripts" / "ops" / "set_admin_password.py")
sap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sap)

PW = "a-new-admin-password"


# --- rewrite_env_line -----------------------------------------------------------

def test_replaces_the_line_in_place_and_keeps_every_other_byte():
    text = "# Admin\r\nADMIN_USERNAME=boss\r\nADMIN_PASSWORD_HASH=\r\nADMIN_PORT=1234\r\n"
    assert sap.rewrite_env_line(text, "ADMIN_PASSWORD_HASH", "scrypt:1$s$h") == (
        "# Admin\r\nADMIN_USERNAME=boss\r\nADMIN_PASSWORD_HASH='scrypt:1$s$h'\r\nADMIN_PORT=1234\r\n")


def test_export_and_duplicate_lines_are_rewritten_and_comments_are_not():
    text = "# ADMIN_PASSWORD_HASH=old\nexport ADMIN_PASSWORD_HASH=a\nX=1\n  ADMIN_PASSWORD_HASH = b\n"
    assert sap.rewrite_env_line(text, "ADMIN_PASSWORD_HASH", "v") == (
        "# ADMIN_PASSWORD_HASH=old\nADMIN_PASSWORD_HASH='v'\nX=1\nADMIN_PASSWORD_HASH='v'\n")


def test_a_similar_key_is_left_alone_and_the_line_is_appended():
    text = "ADMIN_PASSWORD_HASH_OLD=x\r\nLAST=1"            # no final newline
    assert sap.rewrite_env_line(text, "ADMIN_PASSWORD_HASH", "v") == (
        "ADMIN_PASSWORD_HASH_OLD=x\r\nLAST=1\r\nADMIN_PASSWORD_HASH='v'\r\n")


def test_an_empty_file_gets_one_line():
    assert sap.rewrite_env_line("", "K", "v") == "K='v'\n"


@pytest.mark.parametrize("bad", ["it's", "a\nb", "a\rb"])
def test_a_value_that_cannot_be_single_quoted_is_refused(bad):
    with pytest.raises(ValueError):
        sap.rewrite_env_line("K=1\n", "K", bad)


def test_dotenv_reads_a_real_scrypt_hash_back_unchanged():
    pw_hash = generate_password_hash(PW, method="scrypt")
    line = sap.rewrite_env_line("", "ADMIN_PASSWORD_HASH", pw_hash)
    assert dotenv_values(stream=io.StringIO(line))["ADMIN_PASSWORD_HASH"] == pw_hash


# --- main -------------------------------------------------------------------------

@pytest.fixture
def env_path(tmp_path):
    path = tmp_path / ".env"
    path.write_bytes(b"ADMIN_USERNAME=boss\r\nADMIN_PASSWORD_HASH=\r\nADMIN_PORT=1234\r\n")
    return path


def _answers(*values):
    it = iter(values)
    return lambda _prompt: next(it)


def test_main_writes_the_hash_keeps_a_bak_and_prints_only_ok(env_path, capsys):
    before = env_path.read_bytes()
    assert sap.main(["--env-path", str(env_path)], ask=_answers(PW, PW)) == 0
    printed = capsys.readouterr()
    assert printed.out == "ok\n" and PW not in printed.err
    raw = env_path.read_bytes()
    assert raw.startswith(b"ADMIN_USERNAME=boss\r\n") and raw.endswith(b"ADMIN_PORT=1234\r\n")
    stored = dotenv_values(env_path)["ADMIN_PASSWORD_HASH"]
    assert stored.startswith("scrypt:") and check_password_hash(stored, PW)
    assert stored not in printed.out + printed.err
    assert (env_path.parent / ".env.bak").read_bytes() == before


def test_a_file_without_the_key_gets_it_appended(tmp_path):
    path = tmp_path / ".env"
    path.write_text("ADMIN_USERNAME=boss\n", encoding="utf-8")
    assert sap.main(["--env-path", str(path)], ask=_answers(PW, PW)) == 0
    assert check_password_hash(dotenv_values(path)["ADMIN_PASSWORD_HASH"], PW)


@pytest.mark.parametrize("answers", [(PW, PW + "x"), ("tiny-pass", "tiny-pass")])
def test_a_mismatch_or_a_short_password_writes_nothing(env_path, capsys, answers):
    before = env_path.read_bytes()
    assert sap.main(["--env-path", str(env_path)], ask=_answers(*answers)) == 1
    assert env_path.read_bytes() == before
    assert not (env_path.parent / ".env.bak").exists()
    printed = capsys.readouterr()
    assert answers[0] not in printed.out + printed.err and printed.out == ""


def test_a_missing_env_file_is_refused_not_created(tmp_path):
    assert sap.main(["--env-path", str(tmp_path / ".env")], ask=_answers(PW, PW)) == 1
    assert not (tmp_path / ".env").exists()


def test_the_password_never_comes_from_argv():
    with pytest.raises(SystemExit):
        sap.main(["--password", PW])
```

(`yaml` is imported now for the tests V272-25b appends.)

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Expected: FAIL at import — no `scripts/ops/set_admin_password.py`.

- [ ] **Step 3: Write `scripts/ops/set_admin_password.py`**

```python
"""Set the admin password: ADMIN_PASSWORD_HASH in .env, in place (v272 C1).

The only write path for the hash; Settings can neither show nor write it.
Asks twice with getpass (never argv, never echoed), hashes with werkzeug
scrypt, copies the previous text to .env.bak and a version to backups/env,
then rewrites the ADMIN_PASSWORD_HASH line in place (.env is a single-file
bind mount on a read-only root: no temp file, no rename) and prints "ok".
Never prints the password or the hash.

    docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py

works while the admin refuses to start (the check lives in admin_ui.py, which
`run` replaces). The running admin picks the hash up on its next request
(config's .env reload refreshes os.environ). Local: add --env-path PATH.
"""
from __future__ import annotations

import argparse
import getpass
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from werkzeug.security import generate_password_hash  # noqa: E402

from swingbot import config  # noqa: E402
from swingbot.admin import principals  # noqa: E402
from swingbot.admin.helpers import _write_in_place  # noqa: E402
from swingbot.core.infra import env_snapshot  # noqa: E402

KEY = "ADMIN_PASSWORD_HASH"
HASH_METHOD = "scrypt"
_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _is_line_for(line: str, key: str) -> bool:
    match = _ASSIGNMENT.match(line)
    return bool(match) and match.group(1) == key


def _replaced(line: str, new_line: str) -> str:
    return new_line + line[len(line.rstrip("\r\n")):]


def _appended(text: str, new_line: str) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    if text and not text.endswith(("\n", "\r")):
        text += newline
    return f"{text}{new_line}{newline}"


def rewrite_env_line(text: str, key: str, value: str) -> str:
    """`text` with every active `key=` line (dotenv reads the last, so all of
    them) replaced by `key='value'`, or that line appended. Every other byte,
    comments and line endings included, is kept."""
    if any(ch in value for ch in "'\n\r"):
        raise ValueError(f"{key}: the value cannot be single-quoted safely")
    new_line = f"{key}='{value}'"
    lines = text.splitlines(keepends=True)
    if not any(_is_line_for(line, key) for line in lines):
        return _appended(text, new_line)
    return "".join(_replaced(line, new_line) if _is_line_for(line, key) else line
                   for line in lines)


def write_hash(path: Path, pw_hash: str) -> None:
    with open(path, encoding="utf-8", newline="") as handle:
        old = handle.read()
    new = rewrite_env_line(old, KEY, pw_hash)
    env_snapshot.snapshot_quietly(str(path))
    _write_in_place(str(path) + ".bak", old)
    _write_in_place(str(path), new)


def _ask(ask) -> str | None:
    first = ask("New admin password: ")
    if first != ask("Again: "):
        print("set_admin_password: the two entries differ; nothing written", file=sys.stderr)
        return None
    problem = principals.validate_password(first)
    if problem:
        print(f"set_admin_password: {problem} Nothing written.", file=sys.stderr)
        return None
    return first


def _parse(argv):
    parser = argparse.ArgumentParser(description="Set ADMIN_PASSWORD_HASH in .env, in place.")
    parser.add_argument("--env-path", default=None, help="default: config.ENV_PATH")
    return parser.parse_args(argv)


def main(argv=None, *, ask=getpass.getpass) -> int:
    args = _parse(argv)
    path = Path(args.env_path or config.ENV_PATH)
    if not path.is_file():
        print(f"set_admin_password: {path} does not exist; nothing written", file=sys.stderr)
        return 1
    password = _ask(ask)
    if password is None:
        return 1
    write_hash(path, generate_password_hash(password, method=HASH_METHOD))
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Expected: PASS, `0 failed`. Then `python scripts/dev/complexity_gate.py` (every function under 5).

- [ ] **Step 5: Commit**

```bash
git add scripts/ops/set_admin_password.py tests/scripts/test_set_admin_password.py
git commit -m "feat(v272): scripts/ops/set_admin_password.py writes ADMIN_PASSWORD_HASH in place (V272-25)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task V272-25b: `ADMIN_PASSWORD` leaves the schema, compose, CI and the read-only smoke

**Model:** sonnet — mechanical removals across config, `.env.example`, compose and two workflow steps, plus one generated hash; each pinned by a test.

**Files:**
- Modify: `swingbot/config.py` (module docstring :26-29; the `ADMIN_PASSWORD` Field ~:1338-1340; the default-credentials warning at the end of `log_startup_config` ~:2393-2403)
- Modify: `.env.example` (`# --- Admin UI ---` block ~:628-631; CRLF on this machine — keep the file's line endings)
- Modify: `docker-compose.yml` (quick-start comment :15-16; admin `environment:` ~:212-215)
- Modify: `.github/workflows/deploy.yml` (steps `admin_ui.py — entrypoint imports cleanly inside the image` and `Start admin container`; one new step between them)
- Also modify: `tests/scripts/test_set_admin_password.py` (created by V272-25: three repository-shape tests appended)
- Also modify: `scripts/dev/readonly_smoke.py` (created by V272-15/15b: `smoke_env_text`; index Handoff 2026-12-16, part 4)
- Also modify: `tests/scripts/test_readonly_smoke.py` (created by V272-15: one assertion changed, one test appended)
- Also modify: `tests/admin_security/test_admin_password_hash.py` (created by V272-24: three schema tests appended)

The ledger also listed `tests/admin/test_event_stream.py` and `tests/dev/test_admin_data_layer_timing.py`: neither needs a change. The stream test rotates `app.ADMIN_PASSWORD`, which still drives `_password_hash()` until V272-33 rewrites that test; the timing script reads `.env`'s `ADMIN_PASSWORD` itself (`admin_browser_probe.load_credentials`), not the schema, and moves to tokens in V272-37.

**Interfaces:**
- Consumes: V272-24's start-up rule; V272-25's script (named in comments); `readonly_smoke.smoke_env_text(image, db_password, admin_password)` (V272-15b).
- Produces: `ADMIN_PASSWORD` no longer in `config.FIELDS` (an imported `ADMIN_PASSWORD=` line is an unknown key); no default-credentials warning in `log_startup_config`; compose's admin `environment:` without `ADMIN_PASSWORD`; deploy.yml step `Hash the smoke admin password inside the image` exporting `CI_ADMIN_PASSWORD_HASH` through `$GITHUB_ENV`, and `Start admin container` running `-e ADMIN_ENV=production -e ADMIN_PASSWORD_HASH="$CI_ADMIN_PASSWORD_HASH"`; `smoke_env_text` (signature unchanged) writes `ADMIN_ENV=production` and a single-quoted scrypt `ADMIN_PASSWORD_HASH`, no `ADMIN_PASSWORD`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/scripts/test_set_admin_password.py`:

```python
# --- V272-25b: the plaintext is gone from compose and the CI smoke -----------------

def test_compose_no_longer_hands_the_admin_a_plaintext_password():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    environment = compose["services"]["admin"]["environment"]
    assert "ADMIN_PASSWORD" not in environment and "ADMIN_USERNAME" in environment


def test_no_workflow_passes_a_plaintext_admin_password():
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        assert "ADMIN_PASSWORD=" not in path.read_text(encoding="utf-8"), path.name


def test_the_ci_admin_smoke_starts_on_a_hash_made_inside_the_image():
    doc = yaml.safe_load((ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8"))
    steps = [s for job in doc["jobs"].values() for s in job.get("steps", [])]
    names = [s.get("name", "") for s in steps]
    made = names.index("Hash the smoke admin password inside the image")
    start = names.index("Start admin container")
    assert made < start
    assert "generate_password_hash" in steps[made]["run"] and "GITHUB_ENV" in steps[made]["run"]
    run = steps[start]["run"]
    assert '-e ADMIN_PASSWORD_HASH="$CI_ADMIN_PASSWORD_HASH"' in run
    assert "-e ADMIN_ENV=production" in run
```

Append to `tests/admin_security/test_admin_password_hash.py`:

```python
# --- V272-25b: the plaintext leaves the schema --------------------------------------

def test_admin_password_is_no_longer_a_setting():
    from swingbot import config
    keys = {f.key for f in config.FIELDS}
    assert "ADMIN_PASSWORD" not in keys and "ADMIN_PASSWORD_HASH" in keys


def test_startup_config_no_longer_warns_about_default_credentials(monkeypatch, caplog):
    from swingbot import config
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    with caplog.at_level(logging.WARNING):
        config.log_startup_config()
    assert "DEFAULT credentials" not in caplog.text


def test_settings_import_treats_the_plaintext_as_unknown(logged_in, tmp_path):
    (tmp_path / ".env").write_text("LOG_LEVEL=INFO\n", encoding="utf-8")
    body = logged_in.post("/api/v1/system/settings/import",
                          json={"text": "ADMIN_PASSWORD=x\nLOG_LEVEL=DEBUG\n"}).get_json()
    assert body["unknown_keys"] == ["ADMIN_PASSWORD"]
    assert "ADMIN_PASSWORD=" not in (tmp_path / ".env").read_text(encoding="utf-8")
```

(`logged_in` comes from `tests/admin/conftest.py` through V272-1's `tests/admin_security/conftest.py`; `admin_app` points `config.ENV_PATH` at `tmp_path / ".env"`, the same `tmp_path`.)

In `tests/scripts/test_readonly_smoke.py`, in `test_the_env_has_its_own_secrets_and_no_discord_token`, replace `assert "ADMIN_PASSWORD=adminpw" in lines and "ADMIN_PORT=18234" in lines` with `assert "ADMIN_PORT=18234" in lines`, and append:

```python
def test_the_env_boots_the_admin_on_a_hash_like_production():
    """V272-25b: production mode, a real scrypt hash, no plaintext."""
    import io

    from dotenv import dotenv_values
    from werkzeug.security import check_password_hash

    lines = rs.smoke_env_text("img:1", "dbpw", "smoke-admin-pw-1").splitlines()
    assert "ADMIN_ENV=production" in lines
    assert not [line for line in lines if line.startswith("ADMIN_PASSWORD=")]
    (line,) = [line for line in lines if line.startswith("ADMIN_PASSWORD_HASH=")]
    assert line.startswith("ADMIN_PASSWORD_HASH='scrypt:") and line.endswith("'")
    value = dotenv_values(stream=io.StringIO(line + "\n"))["ADMIN_PASSWORD_HASH"]
    assert check_password_hash(value, "smoke-admin-pw-1")
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Expected: FAIL — the three V272-25b tests (compose still has `ADMIN_PASSWORD`; `deploy.yml` passes `ADMIN_PASSWORD=ci-secret`; no hash step).
Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Expected: FAIL — `test_the_env_boots_the_admin_on_a_hash_like_production`.
Run `/replicate-prod-db` (the import test signs in), then `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Expected: FAIL — the three V272-25b tests.

- [ ] **Step 3: `ADMIN_PASSWORD` leaves config, `.env.example` and compose**

`swingbot/config.py`:
1. Delete the `Field("ADMIN_PASSWORD", "ADMIN_PASSWORD", "Admin UI", "Admin password", …)` entry (three lines, ~:1338-1340).
2. Delete the whole block at the end of `log_startup_config` that starts `# The admin web UI has no other authentication layer` and ends with the `log.warning("SECURITY: the admin UI is using the DEFAULT credentials …")` call. The admin's own start-up rule (V272-24) replaces it.
3. In the module docstring, replace `  - ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_PORT: these configure the` with `  - ADMIN_USERNAME / ADMIN_PORT (and the internal ADMIN_PASSWORD_HASH): these configure the`.

`.env.example`, in `# --- Admin UI ---`, replace the three lines `# Protects the admin web UI with HTTP Basic Auth. CHANGE THESE.`, `ADMIN_USERNAME=admin`, `ADMIN_PASSWORD=admin` with:

```bash
# The admin's username. Its password lives only as ADMIN_PASSWORD_HASH (below),
# set by scripts/ops/set_admin_password.py; production refuses to start without it.
# Local development only (ADMIN_ENV=development, deprecated): a plaintext
# ADMIN_PASSWORD line is read while ADMIN_PASSWORD_HASH is empty.
ADMIN_USERNAME=admin
```

Keep the file's CRLF endings (`git diff` must show only these lines).

`docker-compose.yml`: in the admin service's `environment:` delete `ADMIN_PASSWORD: ${ADMIN_PASSWORD:-admin}` and replace the two comment lines above `ADMIN_USERNAME:` with:

```yaml
      # v272 C1: the password is ADMIN_PASSWORD_HASH in .env (env_file), set by
      # scripts/ops/set_admin_password.py; the admin refuses to start without it.
```

In the quick-start comment replace step 2 (`#   2. Set ADMIN_USERNAME / ADMIN_PASSWORD below (or export them in your` / `#      shell) -- do NOT leave the defaults in place.`) with:

```yaml
#   2. Set ADMIN_USERNAME in .env, then the admin password with
#      docker compose run --rm -it --no-deps admin python scripts/ops/set_admin_password.py
```

- [ ] **Step 4: The CI smoke runs on a hash**

In `.github/workflows/deploy.yml`:
1. Step `admin_ui.py — entrypoint imports cleanly inside the image`: delete `-e ADMIN_PASSWORD=ci-secret \` (the import check needs no credential).
2. Directly before the step `Start admin container`, insert:

```yaml
      # v272 C1: the admin refuses to start without ADMIN_PASSWORD_HASH, and
      # the plaintext fallback is development-only. Hash the smoke password
      # inside the built image, as scripts/ops/set_admin_password.py does.
      - name: Hash the smoke admin password inside the image
        run: |
          HASH=$(docker run --rm swing-bot:ci python -c "from werkzeug.security import generate_password_hash as g; print(g('ci-secret', method='scrypt'))")
          echo "CI_ADMIN_PASSWORD_HASH=$HASH" >> "$GITHUB_ENV"
```

3. Step `Start admin container`: replace `-e ADMIN_PASSWORD=ci-secret \` with the two lines `-e ADMIN_ENV=production \` and `-e ADMIN_PASSWORD_HASH="$CI_ADMIN_PASSWORD_HASH" \`. The Basic `ci:ci-secret` checks further down keep working (`credentials_match` verifies against the hash) until V272-36 moves them to a token.

`ci-secret` is a CI-only throwaway, never a real credential; it stays the smoke's password. `docker run -e` hands the value to the process as is, so the hash's `$` signs need no quoting beyond the shell's double quotes.

- [ ] **Step 5: The read-only smoke boots the admin like production**

In `scripts/dev/readonly_smoke.py`, add `from werkzeug.security import generate_password_hash` after the standard-library imports and replace `smoke_env_text` with:

```python
def smoke_env_text(image: str, db_password: str, admin_password: str) -> str:
    """The throwaway project's .env. ADMIN_ENV=production with a real scrypt
    ADMIN_PASSWORD_HASH (v272 C1), single-quoted so compose and python-dotenv
    both read the `$`s literally: the admin starts exactly as on the VM."""
    admin_hash = generate_password_hash(admin_password, method="scrypt")
    return "\n".join([
        f"SWING_BOT_IMAGE={image}",
        f"POSTGRES_PASSWORD={db_password}",
        f"DATABASE_URL=postgresql+psycopg://swingbot:{db_password}@db:5432/swingbot",
        "DISCORD_TOKEN=",
        "ADMIN_USERNAME=smoke",
        f"ADMIN_PASSWORD_HASH='{admin_hash}'",
        f"ADMIN_PORT={PORT}",
        "ADMIN_ENV=production",
        "COMPOSE_PROFILES=",
        "PG_ARCHIVE_MODE=off",
    ]) + "\n"
```

- [ ] **Step 6: Run the tests**

Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_readonly_smoke.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_password_hash.py`
Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_internal_fields.py`
Expected: PASS, `0 failed`. Then `git grep -nw ADMIN_PASSWORD -- swingbot docker-compose.yml .github` must show only `app.py`'s global and comments, `admin_password.py`, and the comments in `api_v1/auth.py`; `python scripts/dev/complexity_gate.py` (`log_startup_config` only got simpler).

`deploy/hetzner-setup.sh` (:110, :129) still tells a fresh install to set `ADMIN_PASSWORD`: out of this task's files, left for the Part C rollout/docs tasks (V272-42 runs `set_admin_password.py` on the VM; V272-44 owns the docs) — name it in the task report. `scripts/dev/readonly_smoke.py --dry-run` still prints its plan (no Docker needed).

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example docker-compose.yml .github/workflows/deploy.yml tests/scripts/test_set_admin_password.py scripts/dev/readonly_smoke.py tests/scripts/test_readonly_smoke.py tests/admin_security/test_admin_password_hash.py
git commit -m "feat(v272): plaintext ADMIN_PASSWORD leaves schema, compose, CI smoke and read-only smoke (V272-25b)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

