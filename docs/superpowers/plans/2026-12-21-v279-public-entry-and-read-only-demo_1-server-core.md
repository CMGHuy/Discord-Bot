# v279 — Public entry page and one-click read-only demo — Part 1: server core

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v279-public-entry-and-read-only-demo-design.md](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)
**Index:** [2026-12-21-v279-public-entry-and-read-only-demo_0-index.md](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the two settings (V279-1), the password-less demo row lookup (V279-2), the success-counting
demo mint limiter and its 429 (V279-3), and the pure demo check inside `principal_from_session` (V279-4). No
route is added here; the endpoint that uses all four is V279-5 (part 2).

Waves (index § Parallelisation): S1 = V279-1, V279-2, V279-3 (disjoint files); S2 = V279-4 (consumes
`config.DEMO_ENABLED` from V279-1 and edits `tests/admin/conftest.py` after V279-3).

# Phase 1 — Server core

### Task V279-1: Demo settings `DEMO_ENABLED`, `DEMO_USERNAME`

**Model:** haiku — two config Fields, two `.env.example` lines and a copy-the-pattern key test.

**Files:**
- Modify: `swingbot/config.py` (Admin UI block: two `Field`s directly after `ADMIN_PREBUILT_VIEWS`, ~line 1396)
- Modify: `.env.example` (two lines directly after `ADMIN_PREBUILT_VIEWS=on`, ~line 654)
- Create: `tests/test_config_v279_keys.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `config.DEMO_ENABLED: bool` (default `False`, from checkbox `"false"`), `config.DEMO_USERNAME: str`
  (default `"demo"`). Both `hot_reloadable=False`; every reader reads them as `config.DEMO_ENABLED` /
  `config.DEMO_USERNAME` **at call time** (never `from swingbot.config import DEMO_ENABLED`). V279-4 reads
  `DEMO_ENABLED`; V279-5 reads both.

Context (from the spec § 2.1): the endpoint mints only while `DEMO_ENABLED` is true; `DEMO_USERNAME` names the
ordinary `admin_users` viewer row a demo session belongs to. No secret is involved — the demo account's password
is never used, so neither field is `sensitive`. The `hot_reloadable=False` flag is only the Settings page's
"restart the ADMIN container" label: `config.reload()` still reassigns the module globals, which is what lets
V279-5's call-time test work. The help text starts with the exact sentence `ADMIN_USERNAME` uses
(`config.py:1364-1366`).

- [ ] **Step 1: Write the failing test**

Create `tests/test_config_v279_keys.py`:

```python
"""v279 V279-1: the demo settings DEMO_ENABLED and DEMO_USERNAME (spec 2.1).

Both are Admin UI fields that need an ADMIN container restart, like
ADMIN_USERNAME. Neither is a secret: the demo account's password is never
used by the demo route."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract
from tests._contracts.config_key_position_contract import ConfigKeyPositionContract

RESTART = "Requires restarting the ADMIN container to take effect, not the bot."
NEIGHBOUR = {"DEMO_ENABLED": "ADMIN_PREBUILT_VIEWS", "DEMO_USERNAME": "DEMO_ENABLED"}
ENV_LINE = {"DEMO_ENABLED": "DEMO_ENABLED=false", "DEMO_USERNAME": "DEMO_USERNAME=demo"}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


def test_demo_enabled_is_an_admin_ui_checkbox_off_by_default():
    field = _field("DEMO_ENABLED")
    assert (field.key, field.section, field.type, field.default) == (
        "DEMO_ENABLED", "Admin UI", "checkbox", "false")
    assert config._cast(field, field.default) is False


def test_demo_username_is_an_admin_ui_text_field_defaulting_to_demo():
    field = _field("DEMO_USERNAME")
    assert (field.key, field.section, field.type, field.default) == (
        "DEMO_USERNAME", "Admin UI", "text", "demo")
    assert config._cast(field, field.default) == "demo"


@pytest.mark.parametrize("attr", ["DEMO_ENABLED", "DEMO_USERNAME"])
def test_both_need_an_admin_restart_and_are_not_secrets(attr):
    field = _field(attr)
    assert field.hot_reloadable is False
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert field.help.startswith(RESTART)


@pytest.mark.parametrize("raw, value", [("true", True), ("TRUE", True), ("false", False),
                                        ("", False), ("yes", False)])
def test_demo_enabled_is_true_only_for_true_in_any_case(raw, value):
    assert config._cast(_field("DEMO_ENABLED"), raw) is value


def test_the_module_globals_exist_with_their_cast_types():
    # A plain attribute read, the way every v279 reader reads them at call time.
    assert isinstance(config.DEMO_ENABLED, bool)
    assert isinstance(config.DEMO_USERNAME, str)


class TestConfigKeyPositionContract(ConfigKeyPositionContract):
    @pytest.fixture(params=registry_params(NEIGHBOUR))
    def position(self, request):
        return (request.param, NEIGHBOUR[request.param])


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(ENV_LINE))
    def env_line(self, request):
        return ENV_LINE[request.param]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/test_config_v279_keys.py`
Expected: FAIL — `StopIteration` from `_field("DEMO_ENABLED")` (no such Field), the position contract's
`ValueError: 'DEMO_ENABLED' is not in list`, and the env-example contract's missing `\nDEMO_ENABLED=false\n`.

- [ ] **Step 3: Add the two Fields**

In `swingbot/config.py`, directly after the `ADMIN_PREBUILT_VIEWS` Field (the one whose help ends
`"'off' = every request computes, as before v250. Read at call time: no restart."),`) and before the
`# --- Discord Alerts (Cockpit v3 / Plan B) ---` comment, insert:

```python
    Field("DEMO_ENABLED", "DEMO_ENABLED", "Admin UI", "Read-only demo",
          type="checkbox", default="false", hot_reloadable=False,
          help="Requires restarting the ADMIN container to take effect, not the bot. v279. When on, "
               "the public start page offers 'Open the demo': one click signs a visitor in as the "
               "DEMO_USERNAME viewer for eight hours, read-only, with no password. Off by default."),
    Field("DEMO_USERNAME", "DEMO_USERNAME", "Admin UI", "Demo account username",
          default="demo", hot_reloadable=False,
          help="Requires restarting the ADMIN container to take effect, not the bot. v279. The viewer "
               "account (System -> Users) every demo session belongs to. Its password is never used; "
               "set it to a long random value. Resetting it ends every live demo session. Must not "
               "be ADMIN_USERNAME."),
```

- [ ] **Step 4: Add the two `.env.example` lines**

In `.env.example`, directly after the line `ADMIN_PREBUILT_VIEWS=on` (in `# --- Admin UI ---`) and before the
blank line that precedes `# Optional: exposing this admin UI at a real domain ...`, insert:

```text
# v279: 'true' lets the public start page open a one-click, read-only demo session (eight hours) as the
# DEMO_USERNAME viewer. That account's password is never used: set it to a long random value in System -> Users.
# Both need an ADMIN container restart.
DEMO_ENABLED=false
DEMO_USERNAME=demo
```

(The file must still contain `\nDEMO_ENABLED=false\n` and `\nDEMO_USERNAME=demo\n` exactly, which the
env-example contract checks; `tests/infra/test_env_example_sync.py` also requires every Field key to appear.)

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/test_config_v279_keys.py`
Expected: PASS (all tests, `0 failed`).

Run: `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py`
Expected: PASS — the sync test sees both keys in `.env.example` and nothing extra.

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_system_settings.py`
Expected: PASS — its "served keys equal `config.FIELDS`" test picks the two new Fields up on its own.

- [ ] **Step 6: Commit**

```bash
git add swingbot/config.py .env.example tests/test_config_v279_keys.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(config): v279 DEMO_ENABLED and DEMO_USERNAME admin settings (V279-1)"
```

### Task V279-2: Password-less demo row lookup

**Model:** sonnet — a new repository-backed lookup with DB-backed tests and an "is never called" pin.

**Files:**
- Modify: `swingbot/admin/principals.py` (new function after `viewer_principal`, end of file; module docstring)
- Create: `tests/admin/test_demo_viewer_row.py` (sibling suite of "admin api", by its `test_demo_*` name; no
  `tests/suites.toml` edit)

**Interfaces:**
- Consumes: `admin_users.admin_users_repo().get_by_username(username)` (exists,
  `swingbot/core/db/repositories/admin_users.py:85`: case-insensitive, `None` when the table is missing),
  row keys `id`, `username`, `role`, `disabled`, `credential_version` (`ROW_FIELDS`, `:26`).
- Produces: `principals.demo_viewer_row(username: str) -> dict | None` →
  `{"id": int, "username": str, "credential_version": int}` for an enabled viewer row; `None` for a missing,
  disabled, non-viewer row, a blank or non-string name, or a missing table. It never hashes, never checks a
  password and never calls `touch_last_login`. V279-5's `_demo_refusal` and `_demo_session_fields` use it.

Context (spec § 2.2): the demo route never sees a password, so it cannot reuse `authenticate_viewer`
(`principals.py:63-72`, which verifies a hash and then touches `last_login_at`). A mint is not a sign-in of the
account: leaving `last_login_at` alone keeps System → Users honest about the partner's own logins of that row.
The returned dict deliberately carries no `password_hash`. `username` is the stored spelling (the lookup is
case-insensitive), which is what the session's `username` field later shows.

**Before starting:** this task's tests reach the shared Postgres replica. Run `/replicate-prod-db` first unless a
sibling task in this session already did.

- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_demo_viewer_row.py`:

```python
"""v279 V279-2: principals.demo_viewer_row, the password-less lookup the demo
route uses (spec 2.2). It names an enabled viewer row or nothing, and never
counts as a sign-in of that account."""
import pytest

from swingbot.admin import principals
from swingbot.core.db.repositories import admin_users
from swingbot.core.db.repositories.admin_users import admin_users_repo

DEMO = "demo"


def _make(name=DEMO, *, disabled=False):
    repo = admin_users_repo()
    row = repo.create_user(name, principals.hash_password("a-long-random-demo-password"))
    return repo.set_disabled(row["id"], True) if disabled else row


def test_an_enabled_viewer_row_gives_id_name_and_credential_version(admin_app):
    row = _make()
    assert principals.demo_viewer_row(DEMO) == {
        "id": row["id"], "username": DEMO, "credential_version": row["credential_version"]}


def test_the_result_never_carries_the_password_hash(admin_app):
    _make()
    assert "password_hash" not in principals.demo_viewer_row(DEMO)


def test_the_lookup_is_case_insensitive_and_returns_the_stored_spelling(admin_app):
    row = _make("Demo")
    assert principals.demo_viewer_row("DEMO") == {
        "id": row["id"], "username": "Demo", "credential_version": row["credential_version"]}


def test_a_missing_row_is_none(admin_app):
    assert principals.demo_viewer_row(DEMO) is None


def test_a_disabled_row_is_none(admin_app):
    _make(disabled=True)
    assert principals.demo_viewer_row(DEMO) is None


def test_re_enabling_returns_the_bumped_credential_version(admin_app):
    row = _make(disabled=True)
    admin_users_repo().set_disabled(row["id"], False)
    # set_disabled(True) bumped the version; the lookup reports today's value.
    assert principals.demo_viewer_row(DEMO)["credential_version"] == row["credential_version"]
    assert row["credential_version"] == 2


def test_a_password_reset_is_reflected_in_the_credential_version(admin_app):
    row = _make()
    admin_users_repo().reset_password(row["id"], principals.hash_password("another-long-password"))
    assert principals.demo_viewer_row(DEMO)["credential_version"] == row["credential_version"] + 1


@pytest.mark.parametrize("name", ["", "   ", None, 7])
def test_a_blank_or_non_string_name_is_none_without_a_lookup(admin_app, monkeypatch, name):
    def boom(*_a, **_kw):
        raise AssertionError("a blank name must not reach the database")
    monkeypatch.setattr(type(admin_users_repo()), "get_by_username", boom)
    assert principals.demo_viewer_row(name) is None


def test_a_non_viewer_row_is_none(admin_app, monkeypatch):
    row = _make()
    monkeypatch.setattr(type(admin_users_repo()), "get_by_username",
                        lambda self, name, **_kw: {**row, "role": "operator"})
    assert principals.demo_viewer_row(DEMO) is None


def test_it_never_touches_last_login(admin_app, monkeypatch):
    _make()

    def boom(*_a, **_kw):
        raise AssertionError("a demo lookup is not a sign-in")
    monkeypatch.setattr(type(admin_users_repo()), "touch_last_login", boom)
    assert principals.demo_viewer_row(DEMO) is not None


def test_last_login_at_stays_empty_after_lookups(admin_app):
    row = _make()
    for _ in range(3):
        principals.demo_viewer_row(DEMO)
    assert admin_users_repo().get_by_id(row["id"])["last_login_at"] is None


def test_it_never_hashes_or_checks_a_password(admin_app, monkeypatch):
    _make()

    def boom(*_a, **_kw):
        raise AssertionError("the demo route has no password to check")
    monkeypatch.setattr(principals, "verify_password", boom)
    monkeypatch.setattr(principals, "hash_password", boom)
    assert principals.demo_viewer_row(DEMO) is not None


def test_a_missing_table_is_none(admin_app, admin_users_table_missing):
    assert principals.demo_viewer_row(DEMO) is None
    assert admin_users._warned_missing is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_viewer_row.py`
Expected: FAIL — `AttributeError: module 'swingbot.admin.principals' has no attribute 'demo_viewer_row'`.

- [ ] **Step 3: Write the implementation**

In `swingbot/admin/principals.py`, append after `viewer_principal`:

```python
def demo_viewer_row(username: str) -> dict | None:
    """v279: the enabled viewer row a demo session belongs to, or None.

    Password-less (spec 2.2): the demo route never sees a password, so nothing
    is hashed or checked, and `touch_last_login` is not called -- a demo mint
    is not a sign-in of the account. Missing, disabled and non-viewer rows, a
    blank name and a missing table are all None, so the route answers one 404
    for each. The result carries no password hash."""
    if not isinstance(username, str) or not username.strip():
        return None
    row = admin_users.admin_users_repo().get_by_username(username)
    if row is None or row["disabled"] or row.get("role", "viewer") != "viewer":
        return None
    return {"id": row["id"], "username": row["username"],
            "credential_version": row["credential_version"]}
```

Then extend the module docstring's lookup sentence so it stays true. Replace:

```text
answers the two lookups the admin needs: "do these credentials name a live
viewer" (login) and "is this session's viewer still valid" (every request).
```

with:

```text
answers the lookups the admin needs: "do these credentials name a live
viewer" (login), "is this session's viewer still valid" (every request) and,
from v279, "which enabled viewer row does the demo account name" (the demo
route; no password, no last-login touch).
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_viewer_row.py`
Expected: PASS (`0 failed`). If every test is reported skipped, the test database is not reachable: start the
shared `swing-db` (port 56789) via `/replicate-prod-db` and re-run — a skip is not a pass here.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Expected: PASS — `authenticate_viewer` and `viewer_principal` are untouched.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/principals.py tests/admin/test_demo_viewer_row.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 password-less demo viewer row lookup (V279-2)"
```

### Task V279-3: Success-counting demo mint limiter and its 429

**Model:** sonnet — a thread-safe sliding-window class beside an existing one, a behaviour-preserving
helper extraction and a test-isolation fixture.

**Files:**
- Modify: `swingbot/admin/login_limiter.py` (shared prune helper, constants, `DemoMintLimiter`, `DEMO_LIMITER`,
  message helpers; module docstring)
- Modify: `swingbot/admin/api_v1/auth.py` (`demo_rate_limited` beside `rate_limited`, `:37-41`)
- Modify: `tests/admin/conftest.py` (autouse `_clear_demo_limiter` directly after `_clear_login_limiter`,
  `:155-164`)
- Create: `tests/admin/test_demo_mint_limiter.py`

**Interfaces:**
- Consumes: nothing new (`login_limiter.client_key()` stays the key source; the endpoint passes it in V279-5).
- Produces:
  - `login_limiter.DEMO_MINTS_PER_WINDOW = 5`, `login_limiter.DEMO_WINDOW_S = 3600`.
  - `class DemoMintLimiter(max_mints: int = 5, window_s: float = 3600, clock: Callable[[], float] = time.monotonic)`:
    `.check(key) -> int | None` (whole seconds until a mint slot frees, at least 1; `None` while under the
    limit), `.record(key) -> None` (one **successful** mint), `.first_refusal(key) -> bool` (True the first time a
    key is refused inside a window, False after, True again once that window has passed), `.reset() -> None`,
    `__len__` (distinct keys tracked by either record).
  - `login_limiter.DEMO_LIMITER = DemoMintLimiter()` — one per worker, like `LIMITER`.
  - `login_limiter.demo_rate_limited_message(seconds: int) -> str` →
    `"Too many demo sessions from this network. Try again in N minutes."` (N rounded up, at least 1;
    `"minute"` when N is 1).
  - `api_v1.auth.demo_rate_limited(retry_after: int)` → `(Response, 429)` with body
    `{"error": {"code": "rate_limited", "message": demo_rate_limited_message(retry_after)}}` and header
    `Retry-After: str(retry_after)`.
  V279-5 calls `check`/`record`/`demo_rate_limited`; V279-7 calls `first_refusal`.

Context (spec § 2.2 step 4, § 1.3): the demo limiter counts **successes**, at most 5 per IP per rolling hour. It
shares nothing with the password limiter but `client_key()`: `LIMITER` is never read or written by the demo
path, so minting can neither clear nor extend a sign-in lockout. It lives in memory in the admin's one worker
and resets on an admin restart (accepted by the spec). `first_refusal` is the bound on security-event rows
(Handoff: "first refusal per IP per window" covers every refusal outcome through this one method). The
existing `rate_limited_message` says "failed sign-ins", so the demo needs its own wording; both share one
minutes helper so the rounding cannot drift. `login_limiter` is **not** in `_RELOAD_MODULES`, so the new
module-level instance needs its own autouse reset, exactly as `LIMITER` has.

- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_demo_mint_limiter.py`:

```python
"""v279 V279-3: the demo mint limiter (spec 2.2 step 4) and its 429 (spec 1.3).

It counts successful mints, five per address per rolling hour, and shares no
state with the password limiter: minting can never clear a sign-in lockout."""
import threading

import pytest

from swingbot.admin import login_limiter
from swingbot.admin.login_limiter import DemoMintLimiter


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _limiter(**kwargs):
    clock = _Clock()
    return DemoMintLimiter(clock=clock, **kwargs), clock


def test_the_defaults_are_five_mints_per_hour():
    assert login_limiter.DEMO_MINTS_PER_WINDOW == 5
    assert login_limiter.DEMO_WINDOW_S == 3600
    assert isinstance(login_limiter.DEMO_LIMITER, DemoMintLimiter)


def test_four_mints_leave_room_for_a_fifth():
    limiter, _ = _limiter()
    for _ in range(4):
        limiter.record("ip")
    assert limiter.check("ip") is None


def test_the_fifth_mint_is_allowed_and_the_sixth_is_refused():
    limiter, clock = _limiter()
    for _ in range(5):
        assert limiter.check("ip") is None      # checked before each mint, as the route does
        limiter.record("ip")
    assert limiter.check("ip") == 3600          # all five at t=1000: the oldest frees at t=4600


def test_the_window_slides_off_the_oldest_mint():
    limiter, clock = _limiter()
    for _ in range(5):
        limiter.record("ip")
        clock.now += 60.0                       # mints at 1000, 1060, ..., 1240; now 1300
    assert limiter.check("ip") == 3300          # oldest (1000) leaves at 4600
    clock.now = 4599.5
    assert limiter.check("ip") == 1             # whole seconds, at least 1
    clock.now = 4600.0
    assert limiter.check("ip") is None          # a mint exactly one window old has left it


def test_keys_are_counted_separately():
    limiter, _ = _limiter()
    for _ in range(5):
        limiter.record("a")
    assert limiter.check("a") is not None
    assert limiter.check("b") is None


def test_only_record_counts_check_never_does():
    limiter, _ = _limiter()
    for _ in range(50):
        assert limiter.check("ip") is None
    assert len(limiter) == 0


def test_first_refusal_is_true_once_per_key_per_window():
    limiter, clock = _limiter()
    assert limiter.first_refusal("ip") is True
    assert limiter.first_refusal("ip") is False
    assert limiter.first_refusal("other") is True
    clock.now += 3599.0
    assert limiter.first_refusal("ip") is False
    clock.now += 1.0                            # one full window after the first refusal
    assert limiter.first_refusal("ip") is True


def test_first_refusal_does_not_count_as_a_mint():
    limiter, _ = _limiter()
    for _ in range(10):
        limiter.first_refusal("ip")
    assert limiter.check("ip") is None


def test_memory_is_bounded_by_the_keys_seen_inside_the_window():
    limiter, clock = _limiter()
    for n in range(100):
        limiter.record(f"ip{n}")
        limiter.first_refusal(f"ip{n}")
    assert len(limiter) == 100
    clock.now += 3600.0
    limiter.check("anything")                   # every call prunes
    assert len(limiter) == 0


def test_reset_forgets_mints_and_refusals():
    limiter, _ = _limiter()
    for _ in range(5):
        limiter.record("ip")
    limiter.first_refusal("ip")
    limiter.reset()
    assert limiter.check("ip") is None and len(limiter) == 0
    assert limiter.first_refusal("ip") is True


def test_concurrent_mints_are_all_counted():
    limiter, _ = _limiter(max_mints=40)
    threads = [threading.Thread(target=lambda: [limiter.record("ip") for _ in range(10)])
               for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert limiter.check("ip") is not None      # exactly 40 recorded: at the limit


def test_the_password_limiter_is_left_untouched():
    login_limiter.LIMITER.fail("ip")
    for _ in range(5):
        login_limiter.DEMO_LIMITER.record("ip")
    login_limiter.DEMO_LIMITER.first_refusal("ip")
    login_limiter.DEMO_LIMITER.reset()
    assert len(login_limiter.LIMITER) == 1      # the one failure is still there
    for _ in range(4):
        login_limiter.LIMITER.fail("ip")
    assert login_limiter.LIMITER.check("ip") is not None
    assert login_limiter.DEMO_LIMITER.check("ip") is None


def test_the_shared_instance_starts_every_test_empty():
    assert len(login_limiter.DEMO_LIMITER) == 0


@pytest.mark.parametrize("seconds, text", [
    (1, "1 minute"), (60, "1 minute"), (61, "2 minutes"), (3600, "60 minutes"),
])
def test_the_demo_message_rounds_up_to_whole_minutes(seconds, text):
    assert login_limiter.demo_rate_limited_message(seconds) == (
        f"Too many demo sessions from this network. Try again in {text}.")


@pytest.mark.parametrize("seconds, text", [
    (1, "1 minute"), (61, "2 minutes"), (900, "15 minutes"),
])
def test_the_sign_in_message_is_unchanged(seconds, text):
    assert login_limiter.rate_limited_message(seconds) == (
        f"Too many failed sign-ins. Try again in {text}.")


def test_demo_rate_limited_is_the_v1_429_with_retry_after(admin_app):
    from swingbot.admin.api_v1 import auth as v1_auth

    with admin_app.test_request_context("/api/v1/session/demo", method="POST"):
        body, status = v1_auth.demo_rate_limited(61)
        assert status == 429
        assert body.headers["Retry-After"] == "61"
        assert body.get_json() == {"error": {
            "code": "rate_limited",
            "message": "Too many demo sessions from this network. Try again in 2 minutes."}}


def test_the_sign_in_429_keeps_its_own_wording(admin_app):
    from swingbot.admin.api_v1 import auth as v1_auth

    with admin_app.test_request_context("/api/v1/session", method="POST"):
        body, status = v1_auth.rate_limited(900)
        assert status == 429 and body.headers["Retry-After"] == "900"
        assert body.get_json()["error"]["message"] == (
            "Too many failed sign-ins. Try again in 15 minutes.")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_mint_limiter.py`
Expected: FAIL — `ImportError: cannot import name 'DemoMintLimiter' from 'swingbot.admin.login_limiter'`.

- [ ] **Step 3: Implement the limiter**

In `swingbot/admin/login_limiter.py`:

(a) Below `WINDOW_S = 900.0`, add the demo constants:

```python
# v279: successful demo mints per address per rolling hour (spec 2.2 step 4).
DEMO_MINTS_PER_WINDOW = 5
DEMO_WINDOW_S = 3600
```

(b) Above `class LoginLimiter`, add the shared prune helper:

```python
def _drop_older_than(stamps_by_key: dict[str, deque[float]], cutoff: float) -> None:
    """Pop every timestamp at or before `cutoff` and drop the keys left empty."""
    for key in list(stamps_by_key):
        stamps = stamps_by_key[key]
        while stamps and stamps[0] <= cutoff:
            stamps.popleft()
        if not stamps:
            del stamps_by_key[key]
```

and make `LoginLimiter._prune` use it (same behaviour, `test_login_limiter.py` pins it):

```python
    def _prune(self, now: float) -> None:
        _drop_older_than(self._failures, now - self._window)
```

(c) Directly after `LIMITER = LoginLimiter()`, add:

```python
class DemoMintLimiter:
    """v279: successful demo mints per key over a sliding window, behind one lock.

    The mirror of LoginLimiter for the demo route (spec 2.2 step 4): it counts
    successes, not failures, so five demo sessions per address per hour are
    allowed and the sixth waits. It shares no state with LIMITER -- minting can
    neither clear nor extend a sign-in lockout. `first_refusal` answers "is this
    the first refusal for this key in the current window", which bounds the
    security-event rows a flood can write (spec 2.2, Security events). Every
    call prunes, so memory is bounded by the addresses seen in the last window."""

    def __init__(self, max_mints: int = DEMO_MINTS_PER_WINDOW, window_s: float = DEMO_WINDOW_S,
                 clock: Callable[[], float] = time.monotonic):
        self._max = max_mints
        self._window = window_s
        self._clock = clock
        self._lock = threading.Lock()
        self._mints: dict[str, deque[float]] = {}
        self._refused: dict[str, float] = {}

    def __len__(self) -> int:
        """Distinct keys tracked by either record (for the memory-bound test)."""
        with self._lock:
            return len(self._mints.keys() | self._refused.keys())

    def _prune(self, now: float) -> float:
        cutoff = now - self._window
        _drop_older_than(self._mints, cutoff)
        for key in [k for k, at in self._refused.items() if at <= cutoff]:
            del self._refused[key]
        return now

    def check(self, key: str) -> int | None:
        """Whole seconds until `key` may mint again, or None while under the limit."""
        with self._lock:
            now = self._prune(self._clock())
            stamps = self._mints.get(key)
            if stamps is None or len(stamps) < self._max:
                return None
            # A slot frees when the max-th most recent mint leaves the window.
            return max(1, math.ceil(stamps[-self._max] + self._window - now))

    def record(self, key: str) -> None:
        """Count one successful mint for `key`."""
        with self._lock:
            now = self._prune(self._clock())
            self._mints.setdefault(key, deque()).append(now)

    def first_refusal(self, key: str) -> bool:
        """True the first time `key` is refused inside a window, then False until
        that window has passed."""
        with self._lock:
            now = self._prune(self._clock())
            if key in self._refused:
                return False
            self._refused[key] = now
            return True

    def reset(self) -> None:
        with self._lock:
            self._mints.clear()
            self._refused.clear()


DEMO_LIMITER = DemoMintLimiter()
```

(d) Replace `rate_limited_message` (`:101-105`) with one minutes helper and the two messages:

```python
def _in_minutes(seconds: int) -> str:
    """`seconds` as whole minutes rounded up, at least 1: "1 minute", "15 minutes"."""
    minutes = max(1, math.ceil(seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return f"{minutes} {unit}"


def rate_limited_message(seconds: int) -> str:
    """The 429 text all three paths send, in whole minutes rounded up (min 1)."""
    return f"Too many failed sign-ins. Try again in {_in_minutes(seconds)}."


def demo_rate_limited_message(seconds: int) -> str:
    """v279: the demo route's 429 text (spec 1.3), rounded like the sign-in one."""
    return f"Too many demo sessions from this network. Try again in {_in_minutes(seconds)}."
```

(e) Append to the module docstring, after its last paragraph:

```text
v279 adds DEMO_LIMITER, a DemoMintLimiter: five *successful* demo mints per
address per rolling hour for POST /api/v1/session/demo. It shares only
client_key() with LIMITER; the demo route never reads or writes LIMITER.
```

- [ ] **Step 4: Add the v1 429 for the demo route**

In `swingbot/admin/api_v1/auth.py`, replace `rate_limited` (`:37-41`) with a shared body and two entry points:

```python
def _too_many(message: str, retry_after: int):
    body, status = error("rate_limited", message, 429)
    body.headers["Retry-After"] = str(retry_after)
    return body, status


def rate_limited(retry_after: int):
    """The v1 429 (v148): the one error body, plus a Retry-After header."""
    return _too_many(login_limiter.rate_limited_message(retry_after), retry_after)


def demo_rate_limited(retry_after: int):
    """v279: the demo route's 429 -- same code and header, the demo wording (spec 1.3)."""
    return _too_many(login_limiter.demo_rate_limited_message(retry_after), retry_after)
```

- [ ] **Step 5: Reset the shared instance around every admin test**

In `tests/admin/conftest.py`, directly after the `_clear_login_limiter` fixture, add:

```python
@pytest.fixture(autouse=True)
def _clear_demo_limiter():
    """v279: login_limiter is not reloaded, so DEMO_LIMITER would carry one
    test's demo mints and first refusals into the next. Cleared before and
    after every admin test, like LIMITER."""
    from swingbot.admin import login_limiter

    login_limiter.DEMO_LIMITER.reset()
    yield
    login_limiter.DEMO_LIMITER.reset()
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_mint_limiter.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/admin/test_login_limiter.py`
Expected: PASS — the prune and message refactors keep every v148 behaviour.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/login_limiter.py swingbot/admin/api_v1/auth.py tests/admin/conftest.py tests/admin/test_demo_mint_limiter.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 success-counting demo mint limiter and its 429 (V279-3)"
```

### Task V279-4: The pure demo check (`demo_session`)

**Model:** opus — the one auth decision every HTTP request and every SSE revalidation runs through; a
fail-open mistake here turns a copied demo cookie into an unexpiring viewer session.

**Files:**
- Create: `swingbot/admin/demo_session.py`
- Modify: `tests/admin/conftest.py` (autouse `_reset_demo_session` directly after V279-3's `_clear_demo_limiter`)
- Create: `tests/admin/test_demo_session_check.py`

**Interfaces:**
- Consumes: `config.DEMO_ENABLED` (V279-1).
- Produces (module `swingbot.admin.demo_session`, never imported by name — always `demo_session.<attr>`):
  - `DEMO_LENGTH = timedelta(hours=8)`.
  - `demo_clock() -> datetime` — aware UTC now; a module attribute tests replace with `monkeypatch.setattr`.
  - `new_demo_id() -> str` — 32 lowercase hex (128 random bits).
  - `class EndedDemos`: `.add(demo_id: str) -> None`, `__contains__(demo_id) -> bool`, `.reset() -> None`,
    `__len__`; entries older than `DEMO_LENGTH` (by `demo_clock()`) pruned on every call.
  - `ENDED = EndedDemos()` — one per worker.
  - `demo_ended(data: Mapping) -> bool` — True for a demo session that has expired (`demo_expires_at <= now`),
    whose expiry or id is missing or unparsable, whose `demo_id` is in `ENDED`, or while `config.DEMO_ENABLED` is
    false; False for non-demo data. Mutates nothing.
  - `demo_principal_fields(data: Mapping) -> dict` — `{"demo": True, "demo_id": ..., "demo_expires_at": ...}` for
    demo data, `{}` otherwise.
  - A **demo principal** is the viewer principal plus those three keys:
    `{"role": "viewer", "username", "user_id", "demo": True, "demo_id", "demo_expires_at"}`.
  V279-4b wires `demo_ended`/`demo_principal_fields` into `principal_from_session`. V279-5 mints with `new_demo_id`, `demo_clock`, `DEMO_LENGTH`; V279-6 calls `ENDED.add` at End demo and reads the
  principal's `demo` keys for `_identity`; V279-8 adds the three session keys to `stream._PRINCIPAL_KEYS` and
  keys budgets by `demo_id`.

Context (spec § 2.3): `principal_from_session` needs no request context and also serves the SSE stream's
snapshot, so the demo check is **pure** — it reads the mapping, the clock seam, the ended set and the config
flag, and writes nothing. The one place a session is cleared stays the 401 path, for HTTP and SSE alike. A
session is treated as a demo session when it carries **any** of `demo`, `demo_id`, `demo_expires_at`: a session
with half the keys is malformed and fails closed rather than being read as an ordinary, unexpiring viewer. The
check runs **before** the database lookup, so an ended demo costs no query. `PERMANENT_SESSION_LIFETIME` does not
bound a demo cookie (`session.permanent = False`, V279-5); `demo_expires_at` is the only expiry, which is why an
unparsable or naive timestamp is "ended". The other stops (password reset, disable) need nothing here: they bump
or fail `viewer_principal`'s `credential_version`/`disabled` check exactly as for any viewer.

This task builds and tests the module on its own (no database); V279-4b wires it into `app.py`.

`demo_session` is **not** added to `_RELOAD_MODULES` (Handoff, Test resets): the reloaded `app.py` re-binds the
same module, and the conftest fixture resets `ENDED` and restores `demo_clock` around every test.


- [ ] **Step 0: Confirm the start gate**

Run: `git grep -n "epoch" swingbot/admin/events/stream.py swingbot/admin/api_v1/session.py`
Expected: v272's `_PRINCIPAL_KEYS` with `"epoch"` and `_start_session` are on `main` (V272-31, V272-33b). If they
are not, stop and report `BLOCKED: V272-33b not on main` — never rebuild a v272 symbol. This task's tests are pure (no database).


- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_demo_session_check.py`:

```python
"""v279 V279-4: the pure demo check (spec 2.3).

demo_session.demo_ended refuses a demo session at expiry, after End demo,
when malformed, and while DEMO_ENABLED is off, without touching the session.
V279-4b wires it into principal_from_session."""
import re
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest

from swingbot import config
from swingbot.admin import demo_session

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
DEMO_ID = "0123456789abcdef0123456789abcdef"


@pytest.fixture(autouse=True)
def _frozen(monkeypatch):
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW)
    monkeypatch.setattr(config, "DEMO_ENABLED", True)


def _data(*, user_id=1, credential_version=1, demo_id=DEMO_ID,
          expires=NOW + timedelta(hours=8), **extra):
    data = {"role": "viewer", "user_id": user_id, "credential_version": credential_version,
            "username": "demo", "demo": True, "demo_id": demo_id,
            "demo_expires_at": expires.isoformat() if isinstance(expires, datetime) else expires}
    data.update(extra)
    return data


# --- demo_session.demo_ended (pure) -------------------------------------------

def test_a_live_demo_is_not_ended():
    assert demo_session.demo_ended(_data()) is False


def test_it_ends_exactly_at_its_expiry():
    assert demo_session.demo_ended(_data(expires=NOW)) is True


def test_it_is_live_one_second_before_its_expiry():
    assert demo_session.demo_ended(_data(expires=NOW + timedelta(seconds=1))) is False


def test_a_past_expiry_has_ended():
    assert demo_session.demo_ended(_data(expires=NOW - timedelta(hours=1))) is True


def test_an_offset_other_than_utc_is_compared_as_the_same_instant():
    berlin = timezone(timedelta(hours=1))
    assert demo_session.demo_ended(_data(expires=NOW.astimezone(berlin))) is True
    assert demo_session.demo_ended(
        _data(expires=(NOW + timedelta(minutes=1)).astimezone(berlin))) is False


@pytest.mark.parametrize("expires", ["tomorrow", "", None, 1766318400, "2026-12-21T20:00:00"])
def test_a_missing_unparsable_or_naive_expiry_has_ended(expires):
    assert demo_session.demo_ended(_data(expires=expires)) is True


@pytest.mark.parametrize("demo_id", [None, "", "0123456789abcdef", DEMO_ID.upper(), DEMO_ID + "0", 7])
def test_a_missing_or_malformed_demo_id_has_ended(demo_id):
    assert demo_session.demo_ended(_data(demo_id=demo_id)) is True


def test_an_ended_demo_id_has_ended():
    demo_session.ENDED.add(DEMO_ID)
    assert demo_session.demo_ended(_data()) is True
    assert demo_session.demo_ended(_data(demo_id="f" * 32)) is False


def test_turning_the_demo_off_ends_every_demo_session(monkeypatch):
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert demo_session.demo_ended(_data()) is True


def test_the_flag_is_read_at_call_time(monkeypatch):
    data = _data()
    assert demo_session.demo_ended(data) is False
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert demo_session.demo_ended(data) is True


@pytest.mark.parametrize("partial", [{"demo": True}, {"demo_id": DEMO_ID},
                                     {"demo_expires_at": (NOW + timedelta(hours=1)).isoformat()}])
def test_half_a_demo_session_fails_closed(partial):
    data = {"role": "viewer", "user_id": 1, "credential_version": 1, "username": "demo", **partial}
    assert demo_session.demo_ended(data) is True


@pytest.mark.parametrize("enabled", [True, False])
def test_an_ordinary_viewer_session_is_never_a_demo(monkeypatch, enabled):
    monkeypatch.setattr(config, "DEMO_ENABLED", enabled)
    data = {"role": "viewer", "user_id": 1, "credential_version": 1, "username": "viewer1"}
    assert demo_session.demo_ended(data) is False
    assert demo_session.demo_principal_fields(data) == {}


@pytest.mark.parametrize("data", [_data(), _data(expires=NOW), _data(demo_id="bad")])
def test_the_check_mutates_nothing(data):
    before = dict(data)
    demo_session.demo_ended(MappingProxyType(data))          # a read-only mapping cannot be written
    demo_session.demo_principal_fields(MappingProxyType(data))
    assert data == before


def test_demo_principal_fields_copies_the_three_keys():
    data = _data()
    assert demo_session.demo_principal_fields(data) == {
        "demo": True, "demo_id": DEMO_ID, "demo_expires_at": data["demo_expires_at"]}


# --- demo_session helpers -----------------------------------------------------

def test_the_demo_lasts_eight_hours():
    assert demo_session.DEMO_LENGTH == timedelta(hours=8)


def test_the_real_clock_is_aware_utc(monkeypatch):
    monkeypatch.undo()                                       # the unfrozen module function
    now = demo_session.demo_clock()
    assert now.tzinfo is not None and now.utcoffset() == timedelta(0)


def test_a_demo_id_is_128_random_bits_in_lowercase_hex():
    ids = {demo_session.new_demo_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(re.fullmatch(r"[0-9a-f]{32}", demo_id) for demo_id in ids)


def test_the_ended_set_forgets_an_id_after_eight_hours(monkeypatch):
    ended = demo_session.EndedDemos()
    ended.add(DEMO_ID)
    assert DEMO_ID in ended and len(ended) == 1
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW + timedelta(hours=8) - timedelta(seconds=1))
    assert DEMO_ID in ended
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW + timedelta(hours=8))
    assert DEMO_ID not in ended and len(ended) == 0


def test_the_ended_set_resets():
    ended = demo_session.EndedDemos()
    ended.add(DEMO_ID)
    ended.reset()
    assert DEMO_ID not in ended and len(ended) == 0


def test_the_shared_ended_set_starts_every_test_empty():
    assert len(demo_session.ENDED) == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_session_check.py`
Expected: FAIL — `ImportError: cannot import name 'demo_session' from 'swingbot.admin'`.

- [ ] **Step 3: Write `swingbot/admin/demo_session.py`**

```python
"""v279: the demo session's pure check (spec 2.3).

A demo session is an ordinary viewer session (role "viewer", the demo
account's user_id and credential_version) plus three keys the demo route
writes: `demo` (True), `demo_id` (128 random bits, lowercase hex) and
`demo_expires_at` (UTC ISO-8601, eight hours after the mint).
principal_from_session (app.py) asks `demo_ended` first: a demo session is
refused once it has expired, once End demo put its id in ENDED, or while
DEMO_ENABLED is false. The check reads and never writes -- it needs no request
context, serves the SSE snapshot too, and leaves clearing the cookie to the one
401 path.

A session carrying any of the three keys is a demo session: one with only some
of them is malformed and fails closed, never read as an unexpiring viewer.
PERMANENT_SESSION_LIFETIME does not bound a demo cookie (the route sets
session.permanent = False), so demo_expires_at is its only expiry, and an
unparsable or naive timestamp counts as ended.

ENDED is in memory in the admin's one worker (deploy/gunicorn.conf.py). An
admin restart empties it, so a copied cookie could live out the rest of its
eight hours; the spec accepts that (Risks). Entries older than DEMO_LENGTH are
dropped on every call: such a session has expired anyway, so the set is
bounded by the mint limit.

Not in tests/admin/conftest.py's _RELOAD_MODULES; its autouse
_reset_demo_session clears ENDED and restores demo_clock around every test.
"""
from __future__ import annotations

import re
import secrets
import threading
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone

from swingbot import config

DEMO_LENGTH = timedelta(hours=8)
_DEMO_KEYS = ("demo", "demo_id", "demo_expires_at")
_DEMO_ID_RE = re.compile(r"[0-9a-f]{32}")


def demo_clock() -> datetime:
    """Aware UTC now. A module attribute so tests can freeze it; every reader
    looks it up at call time (`demo_clock()`, never a bound alias)."""
    return datetime.now(timezone.utc)


def new_demo_id() -> str:
    """128 random bits as 32 lowercase hex characters."""
    return secrets.token_hex(16)


class EndedDemos:
    """demo_ids ended by End demo, each kept for DEMO_LENGTH, behind one lock."""

    def __init__(self):
        self._lock = threading.Lock()
        self._ended: dict[str, datetime] = {}

    def _prune(self) -> datetime:
        now = demo_clock()
        cutoff = now - DEMO_LENGTH
        for demo_id in [d for d, at in self._ended.items() if at <= cutoff]:
            del self._ended[demo_id]
        return now

    def add(self, demo_id: str) -> None:
        with self._lock:
            self._ended[demo_id] = self._prune()

    def __contains__(self, demo_id) -> bool:
        with self._lock:
            self._prune()
            return demo_id in self._ended

    def __len__(self) -> int:
        with self._lock:
            self._prune()
            return len(self._ended)

    def reset(self) -> None:
        with self._lock:
            self._ended.clear()


ENDED = EndedDemos()


def _is_demo(data: Mapping) -> bool:
    return any(key in data for key in _DEMO_KEYS)


def _expires_at(data: Mapping) -> datetime | None:
    """The aware expiry, or None when it is missing, unparsable or naive."""
    raw = data.get("demo_expires_at")
    if not isinstance(raw, str):
        return None
    try:
        when = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return when if when.tzinfo is not None else None


def _valid_demo_id(demo_id) -> bool:
    return isinstance(demo_id, str) and _DEMO_ID_RE.fullmatch(demo_id) is not None


def demo_ended(data: Mapping) -> bool:
    """True when `data` is a demo session that must no longer be honoured.

    False for a session that is not a demo. Mutates nothing."""
    if not _is_demo(data):
        return False
    if not config.DEMO_ENABLED or data.get("demo") is not True:
        return True
    demo_id = data.get("demo_id")
    if not _valid_demo_id(demo_id) or demo_id in ENDED:
        return True
    expires = _expires_at(data)
    return expires is None or expires <= demo_clock()


def demo_principal_fields(data: Mapping) -> dict:
    """The keys a demo session adds to its viewer principal; {} for any other."""
    if not _is_demo(data):
        return {}
    return {"demo": True, "demo_id": data.get("demo_id"),
            "demo_expires_at": data.get("demo_expires_at")}
```


- [ ] **Step 4: Reset the shared state around every admin test**

In `tests/admin/conftest.py`, directly after `_clear_demo_limiter` (V279-3), add:

```python
@pytest.fixture(autouse=True)
def _reset_demo_session():
    """v279: demo_session is not in _RELOAD_MODULES, so its ENDED set would
    carry one test's ended demos into the next. Cleared before and after every
    admin test; demo_clock is put back in case a test assigned it directly
    instead of through monkeypatch."""
    from swingbot.admin import demo_session

    clock = demo_session.demo_clock
    demo_session.ENDED.reset()
    yield
    demo_session.demo_clock = clock
    demo_session.ENDED.reset()
```


- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_session_check.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`demo_ended` is about 7).

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/demo_session.py tests/admin/conftest.py tests/admin/test_demo_session_check.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 pure demo-session check module (V279-4)"
```

### Task V279-4b: `principal_from_session` runs the demo check

**Model:** opus — the one auth decision every HTTP request and every SSE revalidation runs through; a
fail-open mistake here turns a copied demo cookie into an unexpiring viewer session.

**Files:**
- Modify: `swingbot/admin/app.py` (`from . import demo_session` beside `from . import principals`, `:53`;
  `principal_from_session` viewer branch, `:172-188`, delegating to a new `_viewer_from_session`)
- Create: `tests/admin/test_demo_session_principal.py` (sibling suite by its `test_demo_*` name)

**Interfaces:**
- Consumes: `demo_session.demo_ended`, `demo_session.demo_principal_fields`, `demo_session.demo_clock`,
  `demo_session.ENDED` (V279-4); `config.DEMO_ENABLED` (V279-1); `principals.viewer_principal(user_id,
  credential_version)` (exists, `principals.py:82-89`; unchanged by v272).
- Produces: `app.principal_from_session(data)` returns the **demo principal**
  `{"role": "viewer", "username", "user_id", "demo": True, "demo_id", "demo_expires_at"}` for a live demo session,
  `None` for an ended one; ordinary viewer and admin principals unchanged. Private `app._viewer_from_session(data)`.
  V279-6's `_identity` and V279-8's budget key read the principal's demo keys.

Context (spec § 2.3): the check runs **before** the row lookup, so an ended demo costs no query; a live demo then
passes the same `credential_version`/`disabled` row check as any viewer, which is how a password reset or a
disable ends every demo session. Nothing is mutated; the 401 path stays the one place a session is cleared.

- [ ] **Step 0: Confirm the start gate**

Run: `git grep -n "def principal_from_session" swingbot/admin/app.py` and read that function. Confirm its viewer
branch still reads `return principals.viewer_principal(data.get("user_id"), data.get("credential_version"))`;
only that branch changes below, whatever v272 did to the admin branch. V279-4 must be on the branch
(`git grep -n "def demo_ended" swingbot/admin/demo_session.py`).

This task's tests reach the shared Postgres replica: run `/replicate-prod-db` first unless a sibling task in this
session already did.

- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_demo_session_principal.py`:

```python
"""v279 V279-4b: principal_from_session refuses a demo session at expiry,
after End demo and while DEMO_ENABLED is off, without touching the session or
the database. A live demo principal is the viewer principal plus demo,
demo_id and demo_expires_at (spec 2.3)."""
from datetime import datetime, timedelta, timezone
from types import MappingProxyType

import pytest

from swingbot import config
from swingbot.admin import demo_session, principals
from swingbot.core.db.repositories.admin_users import admin_users_repo

NOW = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
DEMO_ID = "0123456789abcdef0123456789abcdef"


def _app():
    import swingbot.admin.app as app_module    # the reloaded module, by attribute
    return app_module


@pytest.fixture(autouse=True)
def _frozen(monkeypatch):
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW)
    monkeypatch.setattr(config, "DEMO_ENABLED", True)


def _data(*, user_id=1, credential_version=1, demo_id=DEMO_ID, expires=NOW + timedelta(hours=8)):
    return {"role": "viewer", "user_id": user_id, "credential_version": credential_version,
            "username": "demo", "demo": True, "demo_id": demo_id,
            "demo_expires_at": expires.isoformat()}


def _demo_row():
    return admin_users_repo().create_user("demo", principals.hash_password("a-long-random-demo-password"))


def _row_data(row, **kwargs):
    return _data(user_id=row["id"], credential_version=row["credential_version"], **kwargs)



def test_a_live_demo_session_is_the_viewer_principal_plus_demo_keys(admin_app):
    row = _demo_row()
    data = _row_data(row)
    assert _app().principal_from_session(data) == {
        "role": "viewer", "username": "demo", "user_id": row["id"],
        "demo": True, "demo_id": DEMO_ID, "demo_expires_at": data["demo_expires_at"]}


def test_principal_is_none_at_expiry_and_live_one_second_before(admin_app):
    row = _demo_row()
    assert _app().principal_from_session(_row_data(row, expires=NOW)) is None
    assert _app().principal_from_session(_row_data(row, expires=NOW + timedelta(seconds=1))) is not None


def test_principal_is_none_for_an_ended_demo_id(admin_app):
    row = _demo_row()
    demo_session.ENDED.add(DEMO_ID)
    assert _app().principal_from_session(_row_data(row)) is None


def test_principal_is_none_while_the_demo_is_off(admin_app, monkeypatch):
    row = _demo_row()
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert _app().principal_from_session(_row_data(row)) is None


def test_an_ended_demo_never_reaches_the_database(admin_app, monkeypatch):
    def boom(*_a, **_kw):
        raise AssertionError("an ended demo must be refused before the row lookup")
    monkeypatch.setattr(principals, "viewer_principal", boom)
    assert _app().principal_from_session(_data(expires=NOW)) is None


def test_a_password_reset_ends_a_live_demo_session(admin_app):
    row = _demo_row()
    data = _row_data(row)
    admin_users_repo().reset_password(row["id"], principals.hash_password("another-long-password"))
    assert _app().principal_from_session(data) is None


def test_disabling_the_account_ends_a_live_demo_session(admin_app):
    row = _demo_row()
    data = _row_data(row)
    admin_users_repo().set_disabled(row["id"], True)
    assert _app().principal_from_session(data) is None


def test_principal_from_session_mutates_nothing(admin_app):
    row = _demo_row()
    for data in (_row_data(row), _row_data(row, expires=NOW)):
        before = dict(data)
        _app().principal_from_session(MappingProxyType(data))
        assert data == before


def test_an_ordinary_viewer_principal_is_unchanged(admin_app, monkeypatch):
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    row = admin_users_repo().create_user("viewer1", principals.hash_password("viewer-password-1"))
    data = {"role": "viewer", "user_id": row["id"], "credential_version": 1, "username": "viewer1"}
    assert _app().principal_from_session(data) == {
        "role": "viewer", "username": "viewer1", "user_id": row["id"]}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_session_principal.py`
Expected: FAIL — the live-demo test sees a principal without the `demo` keys, and the expiry, ended-id and
demo-off tests get a viewer principal instead of `None`.

- [ ] **Step 3: Route the viewer branch through the check**

In `swingbot/admin/app.py`, add the import beside the other sibling modules (after `from . import principals`,
`:53`):

```python
from . import demo_session
```

Replace the viewer branch of `principal_from_session`:

```python
    if role == "viewer":
        return principals.viewer_principal(data.get("user_id"),
                                           data.get("credential_version"))
    return None
```

with:

```python
    if role == "viewer":
        return _viewer_from_session(data)
    return None
```

and add, directly below `principal_from_session`:

```python
def _viewer_from_session(data: Mapping) -> dict | None:
    """v279: a viewer session's principal; a demo session is checked first.

    `demo_session.demo_ended` is pure (expiry, End demo, DEMO_ENABLED) and runs
    before the row lookup, so an ended demo costs no query. A live demo then
    passes the same row check as any viewer -- password reset and disable end
    it -- and its principal gains demo, demo_id and demo_expires_at."""
    if demo_session.demo_ended(data):
        return None
    principal = principals.viewer_principal(data.get("user_id"),
                                            data.get("credential_version"))
    if principal is None:
        return None
    return {**principal, **demo_session.demo_principal_fields(data)}
```

Extend `principal_from_session`'s docstring: after the sentence ending `"...so disable, reset and delete end the
session on its next request."`, insert:

```text
    v279: a demo session (a viewer session with demo, demo_id and
    demo_expires_at) is also refused at expiry, after End demo and while
    DEMO_ENABLED is off (demo_session.demo_ended), without any mutation.
```


- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_session_principal.py`
Expected: PASS (`0 failed`). Every test reported skipped means the test database is not reachable — fix that
(`/replicate-prod-db`, shared `swing-db` on 56789) and re-run; a skip is not a pass.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Expected: PASS — ordinary viewer sessions resolve exactly as before.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_sessions.py`
Expected: PASS — disable, reset and delete still end viewer sessions.

Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Expected: PASS — the SSE revalidation still calls `principal_from_session` on its snapshot.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_viewer_from_session` is 3; `principal_from_session` keeps its score, its viewer branch is
still one `return`).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/app.py tests/admin/test_demo_session_principal.py
git -c user.email=caominhgiahuy@gmail.com commit -m "feat(admin): v279 principal_from_session runs the demo check (V279-4b)"
```
