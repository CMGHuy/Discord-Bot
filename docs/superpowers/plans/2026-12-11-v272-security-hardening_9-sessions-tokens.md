# v272 Security hardening — Part 9: session epoch, API tokens, Bearer principal and token scope

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [`docs/superpowers/specs/2026-12-11-v272-security-hardening-design.md`](../specs/2026-12-11-v272-security-hardening-design.md) (Part C — C3, C5; Decisions 8, 9)

**Index:** [`2026-12-11-v272-security-hardening_0-index.md`](2026-12-11-v272-security-hardening_0-index.md) — Goal, Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there; every task below implicitly includes its Global Constraints. **Commit steps here carry a single subject line, no trailer** (partner's rule; overrides the Global Constraints' `Co-Authored-By` line).

Tasks: V272-33 / V272-33b (the admin session epoch replaces `_password_hash()` pinning; split at write time for the 20 KB cap), V272-34 / V272-34b (the `api_tokens` store, minting and the System → Security token routes), V272-35 / V272-35b (Bearer resolution, the token scope rule, and its wiring into the principal, `/session` and the SSE re-check).

**What this part does not do.** HTTP Basic still works after it: V272-36 removes it from the four readers and turns the `auth` fixture into a Bearer header. No security event is written here (V272-38 adds them to minting, revoking and first use). The SPA's Security tab is V272-40.

Worktree: `.claude/worktrees/v272-security-hardening`. Every path below is relative to it.

# Phase 9 — Sessions and tokens

### Task V272-33: The session-epoch store, its 5-second cache, and the two scripts that bump it

**Model:** opus — the counter every admin request reads: an atomic upsert-increment, a thread-safe in-process cache whose staleness is the spec's bound, and two ops scripts whose exit code must say when sessions were not ended.

(Split at write time for the 20 KB task cap: switching the admin session from `_password_hash()` pinning to this epoch — `app.py`, `session._start_session`, the SSE snapshot and the rewritten tests — is V272-33b, directly below.)

**Files:**
- Create: `swingbot/core/db/repositories/admin_session_epoch.py`
- Create: `swingbot/admin/session_epoch.py`
- Modify: `scripts/ops/set_admin_password.py` (created by V272-25: `main` bumps the epoch)
- Modify: `scripts/ops/reset_admin_totp.py` (created by V272-32b: `main` bumps the epoch)
- Create: `tests/db/test_admin_session_epoch_repository.py` (suite `storage`)
- Create: `tests/admin_security/test_admin_session_epoch.py` (suite `admin-security`; V272-33b appends the request-level tests)
- Modify: `tests/scripts/test_set_admin_password.py` (created by V272-25: success and refusal tests pass a fake `bump`; two tests added)
- Modify: `tests/admin_security/test_totp_manage.py` (V272-32b's reset tests pass a fake `bump`; one test added)

`tests/db/test_unknown_field_round_trip.py` is **not** touched: V272-26's `NOT_REPOSITORY_BACKED` reason for `admin_session_epoch` already names this task's repository test, which carries the doc round trip. Leaving it keeps this task disjoint from V272-34, which moves `api_tokens` in that file.

**Interfaces:**
- Consumes: table `schema.admin_session_epoch` (`account` text PK, `epoch` bigint NOT NULL default 0, `doc`, `updated_at`; V272-26); `Repository` (`repositories/base.py`); `set_admin_password.main`/`write_hash` (V272-25); `reset_admin_totp.main(argv=None, *, ask=input, repo=None)`, `CONFIRM` (V272-32b); V272-32b's test helpers `_ResetRepo` in `test_totp_manage.py`.
- Produces:
  - `AdminSessionEpochRepository(account: str = "admin")` (`Repository` over `admin_session_epoch`, key `account`): `.get(key_value: str | None = None, *, conn=None) -> dict | None` (no argument = its own account), `.current(*, conn=None) -> int` (0 when no row), `.bump(*, conn=None) -> int` (atomic; returns the new epoch, 1 on an empty table); `admin_session_epoch_repo() -> AdminSessionEpochRepository` (singleton, account `"admin"`).
  - `session_epoch.TTL_S = 5.0`; `session_epoch.current_epoch() -> int` (cached `TTL_S` seconds per process); `session_epoch.bump_epoch() -> int` (bumps and caches the new value at once); `session_epoch.reset_cache() -> None`. Imports nothing from `swingbot.admin` (the scripts import it). V272-33b reads `current_epoch()` on every admin request and calls `bump_epoch()` in `session._start_session`.
  - `set_admin_password.main(argv=None, *, ask=getpass.getpass, bump=None) -> int` and `reset_admin_totp.main(argv=None, *, ask=input, repo=None, bump=None) -> int`: `bump` defaults to `session_epoch.bump_epoch`; after the write, a bump that raises prints one stderr line and returns **2** (the write stands); success still prints only `ok` and returns 0.

**Rules (spec C5):** a store error propagates from `current_epoch()` and is never cached: the admin request fails as a 500 instead of being logged out or let in. Only `bump_epoch()` clears this process's cache; another process's bump is seen within `TTL_S`.

- [ ] **Step 1: Write the failing repository tests**

Create `tests/db/test_admin_session_epoch_repository.py`:

```python
"""V272-33 (spec C5): AdminSessionEpochRepository -- one counter per admin
account, read on the admin's hot path and bumped by every admin sign-in,
set_admin_password.py and reset_admin_totp.py. Local database only (CI skips
DB tests): run /replicate-prod-db first."""
from swingbot.core.db.repositories import admin_session_epoch as ase

PROBE = {"nested": {"list": [1, {"deep": "x"}, None]}, "flag": True}


def test_an_empty_table_is_epoch_zero(db_conn):
    assert ase.AdminSessionEpochRepository().current(conn=db_conn) == 0


def test_bump_counts_up_from_one(db_conn):
    repo = ase.AdminSessionEpochRepository()
    assert [repo.bump(conn=db_conn) for _ in range(3)] == [1, 2, 3]
    assert repo.current(conn=db_conn) == 3


def test_accounts_count_separately(db_conn):
    admin, other = ase.AdminSessionEpochRepository(), ase.AdminSessionEpochRepository("other")
    admin.bump(conn=db_conn)
    other.bump(conn=db_conn)
    other.bump(conn=db_conn)
    assert (admin.current(conn=db_conn), other.current(conn=db_conn)) == (1, 2)


def test_an_unseen_field_round_trips_and_survives_a_bump(db_conn):
    repo = ase.AdminSessionEpochRepository()
    repo.upsert({"account": "admin", "_v272_probe": PROBE}, conn=db_conn)
    assert repo.current(conn=db_conn) == 0
    assert repo.bump(conn=db_conn) == 1
    row = repo.get(conn=db_conn)
    assert row["_v272_probe"] == PROBE and row["epoch"] == 1


def test_the_accessor_is_a_singleton_on_the_admin_account():
    assert ase.admin_session_epoch_repo() is ase.admin_session_epoch_repo()
    assert ase.admin_session_epoch_repo().account == "admin"
```

- [ ] **Step 2: Write the failing cache tests**

Create `tests/admin_security/test_admin_session_epoch.py`:

```python
"""V272-33 (spec C5): the admin session epoch. First half: session_epoch's
5-second in-process cache over a fake store. V272-33b appends the sessions
that pin it (sign-in bumps, other browsers signed out, idle expiry, SSE)."""
import inspect

import pytest

from swingbot.admin import session_epoch


class _Repo:
    def __init__(self):
        self.value, self.reads, self.fail = 4, 0, False

    def current(self, *, conn=None):
        self.reads += 1
        if self.fail:
            raise RuntimeError("db down")
        return self.value

    def bump(self, *, conn=None):
        self.value += 1
        return self.value


@pytest.fixture
def repo(monkeypatch):
    fake, clock = _Repo(), {"t": 1000.0}
    monkeypatch.setattr(session_epoch, "admin_session_epoch_repo", lambda: fake)
    monkeypatch.setattr(session_epoch, "_monotonic", lambda: clock["t"])
    session_epoch.reset_cache()
    fake.clock = clock
    yield fake
    session_epoch.reset_cache()


def test_the_ttl_is_five_seconds():
    assert session_epoch.TTL_S == 5.0


def test_reads_are_cached_for_the_ttl_only(repo):
    assert session_epoch.current_epoch() == 4
    repo.value = 9                                   # another process bumped
    repo.clock["t"] += session_epoch.TTL_S - 0.01
    assert session_epoch.current_epoch() == 4 and repo.reads == 1
    repo.clock["t"] += 0.02
    assert session_epoch.current_epoch() == 9 and repo.reads == 2


def test_a_bump_in_this_process_is_seen_at_once(repo):
    assert session_epoch.current_epoch() == 4
    assert session_epoch.bump_epoch() == 5
    assert session_epoch.current_epoch() == 5 and repo.reads == 1


def test_reset_cache_forces_the_next_read(repo):
    session_epoch.current_epoch()
    session_epoch.reset_cache()
    session_epoch.current_epoch()
    assert repo.reads == 2


def test_a_store_error_propagates_and_is_not_cached(repo):
    repo.fail = True
    with pytest.raises(RuntimeError):
        session_epoch.current_epoch()
    repo.fail = False
    assert session_epoch.current_epoch() == 4 and repo.reads == 2


def test_the_module_never_imports_the_admin_app():
    source = inspect.getsource(session_epoch)
    assert "import app" not in source and "from swingbot.admin" not in source
```

- [ ] **Step 3: Write the failing script tests**

In `tests/scripts/test_set_admin_password.py`, add after `_answers`:

```python
def _bumper(*, fail=False, env_path=None):
    """A fake epoch bump; records the .env text at the moment it runs."""
    seen = []

    def bump():
        seen.append(env_path.read_text(encoding="utf-8") if env_path else "")
        if fail:
            raise RuntimeError("db down")
        return 7
    bump.seen = seen
    return bump


def _never():
    raise AssertionError("the epoch must not be bumped")
```

Then pass a bump everywhere `main` runs past argument parsing: `test_main_writes_the_hash_keeps_a_bak_and_prints_only_ok` → `ask=_answers(PW, PW), bump=_bumper()`; `test_a_file_without_the_key_gets_it_appended` → `bump=_bumper()`; `test_a_mismatch_or_a_short_password_writes_nothing` and `test_a_missing_env_file_is_refused_not_created` → `bump=_never`. Append:

```python
def test_main_bumps_the_session_epoch_once_after_the_hash_is_written(env_path):
    bump = _bumper(env_path=env_path)
    assert sap.main(["--env-path", str(env_path)], ask=_answers(PW, PW), bump=bump) == 0
    assert len(bump.seen) == 1 and "ADMIN_PASSWORD_HASH='scrypt:" in bump.seen[0]


def test_a_failed_bump_keeps_the_hash_and_exits_2(env_path, capsys):
    assert sap.main(["--env-path", str(env_path)], ask=_answers(PW, PW),
                    bump=_bumper(fail=True)) == 2
    assert check_password_hash(dotenv_values(env_path)["ADMIN_PASSWORD_HASH"], PW)
    printed = capsys.readouterr()
    assert printed.out == "" and "could not be signed out" in printed.err
    assert PW not in printed.err
```

In `tests/admin_security/test_totp_manage.py`, pass `bump=` to V272-32b's reset tests: `test_reset_after_typing_reset` and `test_reset_yes_skips_the_prompt` → `bump=bumps.append` style counter (`bumps = []`, `bump=lambda: bumps.append(1) or 1`, then assert `bumps == [1]`); `test_reset_without_the_word_changes_nothing` → `bump=lambda: pytest.fail("bumped")`. In `test_reset_on_the_real_store`, read `before = admin_session_epoch_repo().current()` before `main` and assert `admin_session_epoch_repo().current() == before + 1` after (import `from swingbot.core.db.repositories.admin_session_epoch import admin_session_epoch_repo`). Append:

```python
def test_reset_with_a_failed_bump_still_disables_and_exits_2(capsys):
    from scripts.ops import reset_admin_totp as rat

    def boom():
        raise RuntimeError("db down")
    repo = _ResetRepo()
    assert rat.main(["--yes"], repo=repo, bump=boom) == 2
    assert repo.disabled == 1
    printed = capsys.readouterr()
    assert printed.out == "" and "could not be signed out" in printed.err
```

- [ ] **Step 4: Run them to verify they fail**

Run `/replicate-prod-db` first (the repository test and the real-store reset test reach the shared `swing-db`).

Run: `python scripts/dev/testrun.py file tests/db/test_admin_session_epoch_repository.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_session_epoch.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Expected: FAIL — `ModuleNotFoundError` for the repository and `session_epoch`; `main()` got an unexpected keyword argument `bump`.

- [ ] **Step 5: Write the repository**

Create `swingbot/core/db/repositories/admin_session_epoch.py` (module docstring: v272 C5, the counter pinned into admin sessions; written by the admin role only, per V272-26's grants). `get` and `admin_session_epoch_repo()` follow `AdminTotpRepository` / `admin_totp_repo()` (V272-30) exactly. `current` returns `0` for no row, else `int(row["epoch"])`. `bump` is one statement, so two concurrent bumps never return the same value:

```python
    def bump(self, *, conn: sa.Connection | None = None) -> int:
        t = self.table
        statement = (pg_insert(t).values(account=self.account, epoch=1, doc={})
                     .on_conflict_do_update(
                         index_elements=[t.c.account],
                         set_={"epoch": t.c.epoch + 1,
                               "updated_at": sa.func.clock_timestamp()})
                     .returning(t.c.epoch))
        with self._tx(conn) as connection:
            return int(connection.execute(statement).scalar_one())
```

- [ ] **Step 6: Write `swingbot/admin/session_epoch.py`**

Module docstring: v272 C5 — one mechanism ends admin sessions: an epoch pinned into the session at sign-in and compared on every request; bumped by every completed admin sign-in, `set_admin_password.py` and `reset_admin_totp.py`; cached `TTL_S` per process (gunicorn runs one worker, so one cache), a bump in this process clears it at once; imports only the repository (the ops scripts import this module).

```python
TTL_S = 5.0
_monotonic = time.monotonic          # tests replace it
_lock = threading.Lock()
_cached: tuple[float, int] | None = None   # (monotonic stamp, epoch)
```

- `current_epoch()`: under `_lock` read `_cached`; a hit younger than `TTL_S` (`_monotonic() - stamp < TTL_S`) returns its epoch; otherwise `value = admin_session_epoch_repo().current()` (outside the lock; an exception propagates and caches nothing), store `(_monotonic(), value)` under the lock, return it.
- `bump_epoch()`: `value = admin_session_epoch_repo().bump()`, store `(_monotonic(), value)`, return it.
- `reset_cache()`: set `_cached = None` under the lock.

Reference `_monotonic` and `admin_session_epoch_repo` as module globals at call time (the tests patch both).

- [ ] **Step 7: Bump in the two scripts**

In `scripts/ops/set_admin_password.py`: import `from swingbot.admin import session_epoch  # noqa: E402` with the other `swingbot` imports; add to the module docstring "Then bumps the admin session epoch, so every admin browser is signed out within 5 seconds (v272 C5); exit 2 means the hash is written but that bump failed." Add:

```python
def _sign_out_admin_sessions(bump, done: str) -> int:
    """Bump the session epoch after the write; the write stands either way."""
    try:
        (bump or session_epoch.bump_epoch)()
    except Exception as exc:
        print(f"{done}, but open admin sessions could not be signed out "
              f"({type(exc).__name__}); they end at the next admin sign-in",
              file=sys.stderr)
        return 2
    print("ok")
    return 0
```

and change `main`'s signature to `main(argv=None, *, ask=getpass.getpass, bump=None) -> int`, its tail to `write_hash(...)` then `return _sign_out_admin_sessions(bump, "set_admin_password: the hash is written")`.

In `scripts/ops/reset_admin_totp.py`: `main(argv=None, *, ask=input, repo=None, bump=None) -> int`; after `(repo or admin_totp_repo()).disable()`, `return _sign_out_admin_sessions(bump, "reset_admin_totp: two-factor sign-in is removed")`, importing the helper `from scripts.ops.set_admin_password import _sign_out_admin_sessions` (the same import path V272-32b's `rotate_totp_key.py` uses for `rewrite_env_line`). Docstring: add the same sign-out sentence.

- [ ] **Step 8: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_admin_session_epoch_repository.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_session_epoch.py`
Run: `python scripts/dev/testrun.py file tests/scripts/test_set_admin_password.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_manage.py`
Expected: PASS each, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Expected: PASS (the table stays excused with V272-26's reason).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 9: Commit**

```bash
git add swingbot/core/db/repositories/admin_session_epoch.py swingbot/admin/session_epoch.py scripts/ops/set_admin_password.py scripts/ops/reset_admin_totp.py tests/db/test_admin_session_epoch_repository.py tests/admin_security/test_admin_session_epoch.py tests/scripts/test_set_admin_password.py tests/admin_security/test_totp_manage.py
git commit -m "feat(v272): admin session epoch store with a 5 s cache; set-password and 2FA reset bump it (V272-33)"
```

### Task V272-33b: Admin sessions pin the epoch: 7-day sliding idle, 30-day cookie, other browsers signed out

**Model:** opus — replaces the check every admin request passes: a mistake here either signs the admin out on every request or keeps a stolen session alive after a password change.

(Split from V272-33 at write time for the 20 KB task cap.)

**Files:**
- Modify: `swingbot/admin/app.py` (`_password_hash` deleted; `_admin_session_valid`, `issue_admin_session`, `resolve_principal`, `principal_from_session` docstring; new `ADMIN_IDLE_S`, `SEEN_REFRESH_S`, `_now_s`, `_slide_seen`; `PERMANENT_SESSION_LIFETIME` at :84)
- Modify: `swingbot/admin/api_v1/session.py` (`_start_session`; new `_signed_in_fields`; module docstring)
- Modify: `swingbot/admin/events/stream.py` (`_PRINCIPAL_KEYS` at :72)
- Modify: `tests/admin/conftest.py` (`_clear_login_limiter` also resets the epoch cache)
- Modify: `tests/admin/test_viewer_login.py`, `tests/admin/test_event_stream.py`, `tests/admin/test_api_v1_session.py` (tests that pinned `pw_hash` rewritten in place, no new test function: the `admin` suite is at its cap)
- Modify: `tests/admin_security/test_totp_login.py` (V272-31's `test_issue_admin_session_is_the_admin_fields` rewritten)
- Modify: `tests/admin_security/test_admin_session_epoch.py` (created by V272-33; append)

**Interfaces:**
- Consumes: `session_epoch.current_epoch()`, `bump_epoch()`, `reset_cache()`, `TTL_S`, `_monotonic`; `admin_session_epoch_repo().current()` / `.bump()` (V272-33); `session._start_session(fields)` and `app.issue_admin_session(username)` (V272-31); `app.login_session_fields` (V272-24b/31).
- Produces: admin session keys `admin_authed` (True), `role` (`"admin"`), `epoch` (int), `seen` (int, Unix seconds) — no `pw_hash`; `app.ADMIN_IDLE_S = 7 * 86400`; `app.SEEN_REFRESH_S = 60`; `app._now_s() -> int` (tests patch it on the reloaded module); `app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)`; `app.issue_admin_session(username) -> {"admin_authed": True, "role": "admin"}` (pure; no epoch); `session._signed_in_fields(fields: dict) -> dict`; `stream._PRINCIPAL_KEYS = ("admin_authed", "epoch", "seen", "role", "user_id", "credential_version", "username")`. V272-35b adds the Bearer branch to `resolve_principal` beside the sliding stamp.

**Rules (spec C5):**
- Valid admin session: `admin_authed is True`, `epoch` and `seen` real ints (not bool), `_now_s() - seen <= ADMIN_IDLE_S`, `epoch == session_epoch.current_epoch()` — checked in that order, so a stale or idle cookie costs no store read. A session issued before this deploy (`pw_hash`, no `epoch`) is signed out once.
- Every completed admin sign-in (`_start_session`, both the one-step and the TOTP path) bumps the epoch: the admin's other browsers are signed out (partner default in the spec). A viewer sign-in bumps nothing.
- Sliding: when `resolve_principal` resolves an admin from the session, `seen` is restamped if older than `SEEN_REFRESH_S`. The cookie itself lasts 30 days (Flask refreshes a permanent cookie each request), which is the viewers' window; the admin's is the 7-day idle check.
- `app.ADMIN_PASSWORD` stays (default `""`): ~8 test files read it as the login password. Its comment changes to say so; nothing in `app.py` reads it any more.

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_admin_session_epoch.py`:

```python
# --- the sessions that pin it (V272-33b) -----------------------------------------
from datetime import timedelta

from tests.admin.api_v1_contract import assert_error

from swingbot.core.db.repositories.admin_session_epoch import admin_session_epoch_repo

LOGIN = {"username": "admin", "password": "admin"}
VIEWER = {"username": "viewer1", "password": "viewer-password-1"}
DAY = 86400


def _app_module():
    import swingbot.admin.app as app_module      # the reloaded module, by attribute
    return app_module


def test_an_admin_sign_in_bumps_and_pins_the_epoch(client):
    before = admin_session_epoch_repo().current()
    assert client.post("/api/v1/session", json=LOGIN).status_code == 200
    with client.session_transaction() as s:
        assert s["epoch"] == before + 1 == admin_session_epoch_repo().current()
        assert isinstance(s["seen"], int) and "pw_hash" not in s


def test_a_new_admin_sign_in_signs_the_other_browser_out(admin_app):
    first, second = admin_app.test_client(), admin_app.test_client()
    first.post("/api/v1/session", json=LOGIN)
    assert first.get("/api/v1/health").status_code == 200
    second.post("/api/v1/session", json=LOGIN)
    assert_error(first.get("/api/v1/health"), "auth", 401)
    assert second.get("/api/v1/health").status_code == 200


def test_a_viewer_sign_in_leaves_the_admin_signed_in(admin_app):
    from swingbot.admin import principals
    from swingbot.core.db.repositories.admin_users import admin_users_repo

    admin, viewer = admin_app.test_client(), admin_app.test_client()
    admin.post("/api/v1/session", json=LOGIN)
    before = admin_session_epoch_repo().current()
    admin_users_repo().create_user(VIEWER["username"], principals.hash_password(VIEWER["password"]))
    assert viewer.post("/api/v1/session", json=VIEWER).status_code == 200
    assert admin_session_epoch_repo().current() == before
    assert admin.get("/api/v1/health").status_code == 200


def test_a_bump_in_another_process_ends_the_session_within_the_ttl(logged_in, monkeypatch):
    clock = {"t": 50.0}
    monkeypatch.setattr(session_epoch, "_monotonic", lambda: clock["t"])
    session_epoch.reset_cache()
    assert logged_in.get("/api/v1/health").status_code == 200      # cache filled
    admin_session_epoch_repo().bump()                               # the script's process
    clock["t"] += session_epoch.TTL_S - 0.5
    assert logged_in.get("/api/v1/health").status_code == 200
    clock["t"] += 1.0
    assert_error(logged_in.get("/api/v1/health"), "auth", 401)


def test_a_bump_in_this_process_ends_the_session_at_once(logged_in):
    session_epoch.bump_epoch()
    assert_error(logged_in.get("/api/v1/health"), "auth", 401)


def test_an_idle_admin_session_ends_after_seven_days(logged_in, monkeypatch):
    app = _app_module()
    signed_in = app._now_s()
    monkeypatch.setattr(app, "_now_s", lambda: signed_in + app.ADMIN_IDLE_S + 1)
    assert_error(logged_in.get("/api/v1/health"), "auth", 401)


def test_activity_slides_the_idle_window(logged_in, monkeypatch):
    app = _app_module()
    now = {"t": app._now_s()}
    monkeypatch.setattr(app, "_now_s", lambda: now["t"])
    now["t"] += 6 * DAY
    assert logged_in.get("/api/v1/health").status_code == 200
    with logged_in.session_transaction() as s:
        assert s["seen"] == now["t"]
    now["t"] += 6 * DAY                                             # 12 days after sign-in
    assert logged_in.get("/api/v1/health").status_code == 200


def test_the_cookie_lasts_thirty_days_and_the_admin_idles_out_in_seven(admin_app):
    assert admin_app.config["PERMANENT_SESSION_LIFETIME"] == timedelta(days=30)
    assert _app_module().ADMIN_IDLE_S == 7 * DAY


@pytest.mark.parametrize("override", [
    {"epoch": True}, {"epoch": None}, {"epoch": "0"}, {"seen": None}, {"seen": 1.5},
    {"admin_authed": 1}, {"admin_authed": None}])
def test_a_malformed_admin_session_names_no_one(admin_app, override):
    app = _app_module()
    good = {"admin_authed": True, "role": "admin",
            "epoch": session_epoch.current_epoch(), "seen": app._now_s()}
    assert app.principal_from_session(good)["role"] == "admin"
    assert app.principal_from_session({**good, **override}) is None
```

In `tests/admin_security/test_totp_login.py`, replace `test_issue_admin_session_is_the_admin_fields` with:

```python
def test_issue_admin_session_is_the_admin_fields(admin_app):
    """Pure: no epoch and no bump -- session._start_session adds both (V272-33b)."""
    from swingbot.admin import app
    from swingbot.core.db.repositories.admin_session_epoch import admin_session_epoch_repo

    before = admin_session_epoch_repo().current()
    assert app.issue_admin_session("admin") == {"admin_authed": True, "role": "admin"}
    assert app.login_session_fields("admin", "admin") == app.issue_admin_session("admin")
    assert admin_session_epoch_repo().current() == before
```

In `tests/admin/test_viewer_login.py` (add `from swingbot.admin import session_epoch` to the imports):
- `test_the_env_admin_wins_before_the_table_is_consulted`: expected value `{"admin_authed": True, "role": "admin"}`.
- `test_a_viewer_session_never_resolves_as_admin`: `forged = {"role": "viewer", "user_id": row["id"], "credential_version": 1, "admin_authed": True, "epoch": session_epoch.current_epoch(), "seen": app._now_s()}`.
- `test_sessions_that_name_no_one_resolve_to_none`: keep the four rows and add `{"admin_authed": True, "role": "admin", "epoch": 0}` (no `seen`).
- `test_the_admin_principal_with_and_without_a_role_key`: `fields = {"admin_authed": True, "epoch": session_epoch.current_epoch(), "seen": app._now_s()}`.
- `test_a_viewer_logs_in_and_the_session_says_viewer`: last line `assert "admin_authed" not in s and "epoch" not in s and "seen" not in s`.

In `tests/admin/test_event_stream.py`, replace `test_an_admin_session_stream_ends_when_the_admin_password_changes` with:

```python
def test_an_admin_session_stream_ends_when_the_epoch_is_bumped(client, broker, monkeypatch):
    """set_admin_password.py, reset_admin_totp.py or a sign-in elsewhere bump the
    epoch (v272 C5); the revalidator reads the same cached epoch each ping."""
    from swingbot.admin import session_epoch

    monkeypatch.setattr(s, "PING_INTERVAL", 0.01)
    client.post("/api/v1/session", json={"username": "admin", "password": "admin"})
    response = client.get("/api/v1/events")
    iterator = iter(response.response)
    assert next(iterator).decode("utf-8").startswith("event: resync")
    session_epoch.bump_epoch()
    with pytest.raises(StopIteration):
        next(iterator)
    response.response.close()
```

In `tests/admin/test_api_v1_session.py`: the module docstring's `` `session["admin_authed"]` + `pw_hash` `` becomes `` `session["admin_authed"]` + the session epoch (v272) ``; replace `test_an_admin_session_issued_before_v207_has_no_role_and_is_still_admin` with:

```python
def test_an_admin_session_issued_before_v272_is_signed_out(client):
    """Sessions minted before v272 pin pw_hash, never an epoch: the deploy signs
    them out once (spec C5)."""
    with client.session_transaction() as s:
        s["admin_authed"] = True
        s["pw_hash"] = "an-hmac-of-the-old-password"
    assert client.get("/api/v1/session").get_json() == {
        "authenticated": False, "username": None, "role": None}
```

and in `test_a_session_stops_working_when_the_password_changes` replace the `admin_app_module.ADMIN_PASSWORD = "rotated"` / `try` / `finally` block with `session_epoch.bump_epoch()` (imported in the test: `from swingbot.admin import session_epoch`) followed by the same `assert_error(client.get("/api/v1/health"), "auth", 401)`; its docstring's mechanism sentence becomes "The mechanism is the session epoch: `set_admin_password.py` bumps it (V272-33) and `_session_authenticated` compares it on every request."

In `tests/admin/conftest.py`, `_clear_login_limiter`: import `session_epoch` beside `login_limiter` and call `session_epoch.reset_cache()` before and after the `yield` (beside V272-29's `TOTP_LIMITER` reset); docstring gains "and session_epoch's cache (V272-33b), which also outlives the reload". `tests/admin_security/conftest.py` already re-exports this fixture.

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first (every test here signs in against the shared `swing-db`).

Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_session_epoch.py`
Expected: FAIL — the session carries `pw_hash` and no `epoch`; `app._now_s` and `app.ADMIN_IDLE_S` are missing.

- [ ] **Step 3: The admin session in `swingbot/admin/app.py`**

Add `import time` and `from . import session_epoch` (beside `principals`). Delete `_password_hash()`; drop the `hashlib` import if nothing else uses it. Set line 84 to `app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)` with the comment "viewers' 30 days; the admin's 7-day sliding window is ADMIN_IDLE_S (v272 C5)". Near the auth block:

```python
#: v272 C5: an admin session ends after this long without a request.
ADMIN_IDLE_S = 7 * 86400
#: `seen` is restamped at most this often (each restamp re-signs the cookie).
SEEN_REFRESH_S = 60


def _now_s() -> int:
    return int(time.time())


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
```

`_admin_session_valid(data)` implements the Rules' first bullet in that order (docstring: why the epoch replaced the HMAC pin — one counter ends sessions for a password change, a 2FA reset and a sign-in elsewhere, and the cookie no longer carries anything derived from the password). `principal_from_session`'s docstring: "Admin: `admin_authed` + today's epoch + a `seen` stamp younger than ADMIN_IDLE_S". `issue_admin_session` returns `{"admin_authed": True, "role": "admin"}`; its docstring keeps "pure — the epoch is bumped in session._start_session". Add:

```python
def _slide_seen() -> None:
    """Restamp an admin session's `seen` (the 7-day window slides with use)."""
    now = _now_s()
    if now - int(session.get("seen") or 0) >= SEEN_REFRESH_S:
        session["seen"] = now
```

and in `resolve_principal`, after `cached = principal_from_session(session)`: `if cached is not None and cached["role"] == "admin": _slide_seen()`. The `ADMIN_PASSWORD` global's comment: "read by ~8 test files as the admin login password; nothing here reads it since v272".

- [ ] **Step 4: Stamp the sign-in in `swingbot/admin/api_v1/session.py`**

Import `from swingbot.admin import session_epoch` (module attribute access). Add:

```python
def _signed_in_fields(fields: dict) -> dict:
    """An admin sign-in gains a fresh epoch and `seen` (v272 C5): the bump signs
    the admin's other browsers out. A viewer's fields pass through unchanged."""
    if fields.get("role") != "admin":
        return fields
    return {**fields, "epoch": session_epoch.bump_epoch(), "seen": _app._now_s()}
```

`_start_session` stores `_signed_in_fields(fields)` instead of `fields`. In the module docstring, `` `admin_authed` + `pw_hash` `` becomes `` `admin_authed` + the session epoch (v272) ``.

In `swingbot/admin/events/stream.py`, set `_PRINCIPAL_KEYS` to the Interfaces tuple.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_session_epoch.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_totp_login.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_login.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Expected: PASS each, `0 failed`.

Run: `git grep -n "pw_hash\|_password_hash()" -- swingbot tests scripts`
Expected: only `tests/admin/test_viewer_route_matrix.py` (`LEAK_KEYS`, still a key no body may carry), `tests/admin/test_viewer_login.py` (the stale-session row), `tests/admin/test_api_v1_session.py` (the pre-v272 session) and `principals.verify_password`'s parameter name.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/app.py swingbot/admin/api_v1/session.py swingbot/admin/events/stream.py tests/admin/conftest.py tests/admin/test_viewer_login.py tests/admin/test_event_stream.py tests/admin/test_api_v1_session.py tests/admin_security/test_totp_login.py tests/admin_security/test_admin_session_epoch.py
git commit -m "feat(v272): admin sessions pin the session epoch -- 7-day sliding idle, 30-day cookie, a sign-in ends other browsers (V272-33b)"
```

### Task V272-34: The `api_tokens` store and token minting

**Model:** sonnet — a repository in the existing mould plus a small pure module; the token format, the hash and the "shown once" rule are fixed below.

(Split at write time for the 20 KB task cap: the System → Security token routes, their access rows and API tests are V272-34b, directly below.)

**Files:**
- Create: `swingbot/core/db/repositories/api_tokens.py`
- Create: `swingbot/admin/api_tokens.py`
- Create: `tests/db/test_api_tokens_repository.py` (suite `storage`)
- Modify: `tests/db/test_unknown_field_round_trip.py` (move `api_tokens` from `NOT_REPOSITORY_BACKED` to `CASES`)
- Create: `tests/admin_security/test_api_tokens.py` (suite `admin-security`; V272-34b appends the route tests)

**Interfaces:**
- Consumes: table `schema.api_tokens` (`id` bigserial PK; `name`, `prefix` (unique `api_tokens_prefix_uq`), `secret_hash`, `scope` (CHECK `read`/`admin`), `created_by` NOT NULL; `created_at` default now(); `expires_at` NOT NULL; `last_used_at`, `revoked_at` NULL; V272-26); `Repository` (`repositories/base.py`).
- Produces:
  - `ApiTokensRepository()` (`Repository` over `api_tokens`, key `id`): `.create(*, name: str, prefix: str, secret_hash: str, scope: str, created_by: str, expires_at: datetime, conn=None) -> dict`; `.by_prefix(prefix: str, *, conn=None) -> dict | None`; `.get(token_id: int, *, conn=None) -> dict | None` (the base method); `.list_all(*, conn=None, where=None, order_by=None, limit=None) -> list[dict]` (newest first unless `order_by` is given); `.revoke(token_id: int, at: datetime, *, conn=None) -> bool` (False when unknown or already revoked; the first `revoked_at` stands); `.touch(token_id: int, at: datetime, *, conn=None) -> None` (sets `last_used_at`; the once-a-minute throttle is V272-35's); `api_tokens_repo() -> ApiTokensRepository` (singleton).
  - `swingbot/admin/api_tokens.py` (imports nothing from `swingbot.admin`; `app.py`, `stream.py` and `api_v1/security.py` import it): `TOKEN_SCOPES = ("read", "admin")`, `DEFAULT_DAYS = 30`, `MAX_DAYS = 365`, `NAME_MAX = 80`; `hash_secret(secret: str) -> str` (sha256 hex of the UTF-8 secret part); `parse_token(raw: str) -> tuple[str, str] | None` (`(prefix, secret)`); `mint(name: str, scope: str, expires_days: int, created_by: str) -> tuple[str, dict]` (`(full token, public_token(row))`; `ValueError` with a user-facing message for a bad name, scope or expiry, nothing stored); `public_token(row: dict) -> dict`; messages `NAME_INVALID`, `SCOPE_INVALID`, `DAYS_INVALID`.
  - Token text: `sb_<8 lowercase hex>_<43 chars of secrets.token_urlsafe(32)>`; `prefix` = the first 11 characters (`sb_` + 8 hex), stored and shown; only `hash_secret(<the 43 characters>)` is stored.
  - `public_token(row)` → `{"id", "name", "prefix", "scope", "created_by", "created_at", "expires_at", "last_used_at", "revoked_at", "state"}`; times ISO-8601 with offset or null; `state` is `"revoked"` (revoked_at set), else `"expired"` (`expires_at <= now`), else `"active"`. Never `secret_hash`. V272-34b's routes and V272-40's `ApiToken` model use this shape.

**Rules (spec C3, Decision 8):** a 256-bit secret needs no slow hash, so sha256; the full token exists only in `mint`'s return value. `expires_days` is a real int (not bool) from 1 to `MAX_DAYS`; `name` is stripped, 1..`NAME_MAX` characters. A prefix collision (unique index) is retried with a fresh prefix, at most 3 tries.

- [ ] **Step 1: Write the failing repository tests**

Create `tests/db/test_api_tokens_repository.py`:

```python
"""V272-34 (spec C3): ApiTokensRepository -- Bearer tokens looked up by prefix,
revoked once, touched by use. Local database only (run /replicate-prod-db)."""
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

from swingbot.core.db.repositories import api_tokens as at

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def _row(repo, conn, prefix="sb_0000beef", scope="read"):
    return repo.create(name="ci smoke", prefix=prefix, secret_hash="h" * 64, scope=scope,
                       created_by="admin", expires_at=NOW + timedelta(days=30), conn=conn)


@pytest.fixture
def repo():
    return at.ApiTokensRepository()


def test_create_returns_the_full_row(repo, db_conn):
    row = _row(repo, db_conn)
    assert isinstance(row["id"], int) and row["prefix"] == "sb_0000beef"
    assert row["created_at"] is not None and row["expires_at"] == NOW + timedelta(days=30)
    assert row["last_used_at"] is None and row["revoked_at"] is None


def test_a_duplicate_prefix_and_an_unknown_scope_are_refused(repo, db_conn):
    _row(repo, db_conn)
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            _row(repo, db_conn)
    with pytest.raises(sa.exc.IntegrityError):
        with db_conn.begin_nested():
            _row(repo, db_conn, prefix="sb_0000cafe", scope="write")


def test_by_prefix_finds_one_row_or_none(repo, db_conn):
    row = _row(repo, db_conn)
    assert repo.by_prefix("sb_0000beef", conn=db_conn)["id"] == row["id"]
    assert repo.by_prefix("sb_ffffffff", conn=db_conn) is None


def test_list_all_is_newest_first_and_empty_is_a_list(repo, db_conn):
    assert repo.list_all(conn=db_conn) == []
    first, second = _row(repo, db_conn), _row(repo, db_conn, prefix="sb_0000cafe")
    assert [r["id"] for r in repo.list_all(conn=db_conn)] == [second["id"], first["id"]]


def test_revoke_once_and_the_first_time_stands(repo, db_conn):
    row = _row(repo, db_conn)
    assert repo.revoke(row["id"], NOW, conn=db_conn) is True
    assert repo.revoke(row["id"], NOW + timedelta(hours=1), conn=db_conn) is False
    assert repo.get(row["id"], conn=db_conn)["revoked_at"] == NOW
    assert repo.revoke(row["id"] + 999, NOW, conn=db_conn) is False


def test_touch_sets_last_used_at(repo, db_conn):
    row = _row(repo, db_conn)
    repo.touch(row["id"], NOW, conn=db_conn)
    assert repo.get(row["id"], conn=db_conn)["last_used_at"] == NOW


def test_the_accessor_is_a_singleton():
    assert at.api_tokens_repo() is at.api_tokens_repo()
```

In `tests/db/test_unknown_field_round_trip.py`: delete the `"api_tokens": ...` entry from `NOT_REPOSITORY_BACKED`, import `from swingbot.core.db.repositories.api_tokens import ApiTokensRepository`, and add to `CASES` after the `admin_users` row:

```python
    # v272: Bearer tokens (surrogate id, so the probe row is inserted).
    "api_tokens": (ApiTokensRepository, {"name": "probe", "prefix": "sb_0000beef",
                                         "secret_hash": "h", "scope": "read",
                                         "created_by": "admin", "expires_at": TS}),
```

- [ ] **Step 2: Write the failing minting tests**

Create `tests/admin_security/test_api_tokens.py`:

```python
"""V272-34 (spec C3): API tokens -- format, minting, the public shape. Reaches
the test database (run /replicate-prod-db first). V272-34b appends the
System -> Security token routes."""
import hashlib
import re
from datetime import datetime, timedelta, timezone

import pytest

from swingbot.admin import api_tokens
from swingbot.core.db.repositories.api_tokens import api_tokens_repo

TOKEN_RE = re.compile(r"^sb_[0-9a-f]{8}_[A-Za-z0-9_-]{43}$")
PUBLIC_KEYS = {"id", "name", "prefix", "scope", "created_by", "created_at", "expires_at",
               "last_used_at", "revoked_at", "state"}
SECRET = "A" * 43


@pytest.mark.parametrize("raw,parsed", [
    (f"sb_0123abcd_{SECRET}", ("sb_0123abcd", SECRET)),
    (f"sb_0123abcd_{'-_' * 21}x", ("sb_0123abcd", "-_" * 21 + "x")),
    (f"sb_0123ABCD_{SECRET}", None), (f"sb_0123abc_{SECRET}", None),
    (f"sb_0123abcd_{SECRET}A", None), (f"sb_0123abcd_{SECRET[:-1]}", None),
    (f"xx_0123abcd_{SECRET}", None), (f" sb_0123abcd_{SECRET}", None),
    (f"sb_0123abcd_{SECRET[:-1]}=", None), ("", None), (None, None)])
def test_parse_token(raw, parsed):
    assert api_tokens.parse_token(raw) == parsed


def test_mint_returns_the_token_once_and_stores_only_its_hash():
    token, public = api_tokens.mint("  ci smoke  ", "read", 30, "admin")
    assert TOKEN_RE.match(token)
    prefix, secret = api_tokens.parse_token(token)
    row = api_tokens_repo().by_prefix(prefix)
    assert row["secret_hash"] == hashlib.sha256(secret.encode()).hexdigest()
    assert secret not in str(row) and token not in str(public)
    assert set(public) == PUBLIC_KEYS and public["prefix"] == prefix == token[:11]
    assert (public["name"], public["scope"], public["created_by"], public["state"]) == (
        "ci smoke", "read", "admin", "active")
    expires = datetime.fromisoformat(public["expires_at"])
    assert abs(expires - (datetime.now(timezone.utc) + timedelta(days=30))) < timedelta(minutes=1)


@pytest.mark.parametrize("name,scope,days,message", [
    ("", "read", 30, "NAME_INVALID"), ("   ", "read", 30, "NAME_INVALID"),
    ("x" * 81, "read", 30, "NAME_INVALID"), ("n", "write", 30, "SCOPE_INVALID"),
    ("n", "read", 0, "DAYS_INVALID"), ("n", "read", 366, "DAYS_INVALID"),
    ("n", "read", True, "DAYS_INVALID"), ("n", "read", "30", "DAYS_INVALID")])
def test_mint_refuses_bad_input_and_stores_nothing(name, scope, days, message):
    with pytest.raises(ValueError, match=re.escape(getattr(api_tokens, message))):
        api_tokens.mint(name, scope, days, "admin")
    assert api_tokens_repo().list_all() == []


def test_mint_accepts_the_bounds():
    assert api_tokens.mint("x" * 80, "admin", 365, "admin")[1]["scope"] == "admin"
    assert api_tokens.mint("n", "read", 1, "admin")[1]["state"] == "active"


def test_a_prefix_collision_is_retried(monkeypatch):
    prefixes = iter(["sb_deadbeef", "sb_deadbeef", "sb_cafebabe"])
    monkeypatch.setattr(api_tokens, "_new_prefix", lambda: next(prefixes))
    assert api_tokens.mint("one", "read", 30, "admin")[0].startswith("sb_deadbeef_")
    assert api_tokens.mint("two", "read", 30, "admin")[0].startswith("sb_cafebabe_")


def test_public_token_states():
    now = datetime.now(timezone.utc)
    base = {"id": 1, "name": "n", "prefix": "sb_0123abcd", "scope": "read",
            "created_by": "admin", "created_at": now, "expires_at": now + timedelta(days=1),
            "last_used_at": None, "revoked_at": None, "secret_hash": "h"}
    assert api_tokens.public_token(base)["state"] == "active"
    assert "secret_hash" not in api_tokens.public_token(base)
    assert api_tokens.public_token({**base, "expires_at": now})["state"] == "expired"
    assert api_tokens.public_token({**base, "revoked_at": now})["state"] == "revoked"
    assert api_tokens.public_token(base)["last_used_at"] is None
```

- [ ] **Step 3: Run them to verify they fail**

Run `/replicate-prod-db` first.

Run: `python scripts/dev/testrun.py file tests/db/test_api_tokens_repository.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_api_tokens.py`
Expected: FAIL — `ModuleNotFoundError` for both modules.

- [ ] **Step 4: Write the repository**

Create `swingbot/core/db/repositories/api_tokens.py` (docstring: v272 C3, written by the admin role only per V272-26's grants; `secret_hash` is a sha256, never the token). `create` is `self.insert({...}, conn=conn)` with the six fields. `by_prefix` selects `t.c.prefix == prefix` (`one_or_none`, `self._record`). `list_all` passes `order_by if order_by is not None else self.table.c.id.desc()` to the base. `revoke`: `sa.update(t).where(t.c.id == token_id, t.c.revoked_at.is_(None)).values(revoked_at=at, updated_at=sa.func.clock_timestamp())`, return `rowcount == 1`. `touch`: same update on `t.c.id == token_id` setting `last_used_at=at`. `api_tokens_repo()` singleton as `admin_users_repo()`.

- [ ] **Step 5: Write `swingbot/admin/api_tokens.py`**

Module docstring: v272 C3 — scoped Bearer tokens for scripts and the read-only browser checks; the format; why sha256 (Decision 8); the token is returned once by `mint` and never stored or logged; imports nothing from `swingbot.admin`; V272-35 adds `resolve_bearer` and `token_still_valid`, V272-38 the security events.

```python
TOKEN_SCOPES = ("read", "admin")
DEFAULT_DAYS = 30
MAX_DAYS = 365
NAME_MAX = 80
_MINT_TRIES = 3
_TOKEN = re.compile(r"sb_[0-9a-f]{8}_[A-Za-z0-9_-]{43}")

NAME_INVALID = f"Give the token a name of 1 to {NAME_MAX} characters."
SCOPE_INVALID = "The scope must be read or admin."
DAYS_INVALID = f"The expiry must be a whole number of days from 1 to {MAX_DAYS}."
```

- `parse_token(raw)`: not a `str` or no `_TOKEN.fullmatch(raw)` → `None`; else `(raw[:11], raw[12:])`.
- `hash_secret(secret)`: `hashlib.sha256(secret.encode("utf-8")).hexdigest()`.
- `_new_prefix() -> str`: `"sb_" + secrets.token_hex(4)` (the test patches it).
- `_checked(name, scope, expires_days) -> tuple[str, str, int]`: raises `ValueError(<message>)` per the Rules, returns the stripped name.
- `mint(...)`: `_checked` first; then up to `_MINT_TRIES` times: `prefix = _new_prefix()`, `secret = secrets.token_urlsafe(32)`, `row = api_tokens_repo().create(...)` with `expires_at = datetime.now(timezone.utc) + timedelta(days=days)`; `sqlalchemy.exc.IntegrityError` → next try; success → `return f"{prefix}_{secret}", public_token(row)`. After the last try, `raise RuntimeError("could not mint a unique token prefix")`.
- `public_token(row)`: the Interfaces shape; `_iso(value)` = `value.isoformat()` or `None`; `state` compares against `datetime.now(timezone.utc)`.

- [ ] **Step 6: Run the tests**

Run: `python scripts/dev/testrun.py file tests/db/test_api_tokens_repository.py`
Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_api_tokens.py`
Expected: PASS each, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/db/repositories/api_tokens.py swingbot/admin/api_tokens.py tests/db/test_api_tokens_repository.py tests/db/test_unknown_field_round_trip.py tests/admin_security/test_api_tokens.py
git commit -m "feat(v272): api_tokens store and minting -- sb_ prefix, sha256 secret hash, shown once (V272-34)"
```

### Task V272-34b: Token routes under System → Security

**Model:** sonnet — three thin admin-only routes over V272-34's module, their access rows and API tests.

(Split from V272-34 at write time for the 20 KB task cap.)

**Files:**
- Modify: `swingbot/admin/api_v1/security.py` (created by V272-30b; three routes)
- Modify: `tests/admin/access_expectations.py` (new `_TOKENS` rows + one `SAMPLE_PATHS` entry)
- Modify: `tests/admin_security/test_api_tokens.py` (created by V272-34; append)

**Interfaces:**
- Consumes: `api_tokens.mint`, `public_token`, `DEFAULT_DAYS`, `NAME_INVALID` (V272-34); `api_tokens_repo().list_all()`, `.revoke(token_id, at)`, `.get(token_id)` (V272-34); `security.py`'s imports and handler style (V272-30b); `api_v1.error`, `.auth.require_auth`; `_app.resolve_principal()` (module attribute, as `session.py` reaches it). `/api/v1/system/tokens*` is admin-only through `access.ADMIN_ONLY_PREFIXES` (`/api/v1/system`); V272-35's `TOKEN_NEVER` later keeps every token off it, so only an admin **session** reaches these routes.
- Produces (V272-40's Security tab calls them; V272-38 adds a security event to mint and revoke):
  - `GET /api/v1/system/tokens` → 200 `{"tokens": [public_token, …]}` newest first; `[]` when none (a normal state).
  - `POST /api/v1/system/tokens` body `{"name": str, "scope": "read" | "admin", "expires_days"?: int}` (`expires_days` defaults to `DEFAULT_DAYS`) → **201** `{"token": "<full token, shown this once>", "item": public_token}`; 400 `invalid` with the module's message for a bad name, scope or expiry, or a body that is not a JSON object.
  - `DELETE /api/v1/system/tokens/<int:token_id>` → 200 `{"item": public_token}` (`state` `"revoked"`); revoking a revoked token answers the same 200 with the first `revoked_at`; 404 `not_found` for an unknown id.
  - `security.TOKEN_NOT_FOUND` (message string).

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_api_tokens.py`:

```python
# --- System -> Security token routes (V272-34b) -------------------------------------
from tests.admin.api_v1_contract import assert_error

TOKENS = "/api/v1/system/tokens"
ROUTES = [("GET", TOKENS), ("POST", TOKENS), ("DELETE", f"{TOKENS}/1")]


def _mint(client, **body):
    response = client.post(TOKENS, json={"name": "ci smoke", "scope": "read", **body})
    assert response.status_code == 201, response.get_json()
    return response.get_json()


def test_the_list_starts_empty(logged_in):
    response = logged_in.get(TOKENS)
    assert response.status_code == 200 and response.get_json() == {"tokens": []}


def test_minting_shows_the_token_once(logged_in):
    minted = _mint(logged_in)
    assert TOKEN_RE.match(minted["token"]) and set(minted["item"]) == PUBLIC_KEYS
    assert minted["item"]["created_by"] == "admin" and minted["item"]["state"] == "active"
    listed = logged_in.get(TOKENS)
    assert listed.get_json()["tokens"] == [minted["item"]]
    body = listed.get_data(as_text=True)
    assert minted["token"] not in body and minted["token"][12:] not in body
    assert "secret_hash" not in body


def test_the_expiry_defaults_to_thirty_days_and_takes_a_value(logged_in):
    default = datetime.fromisoformat(_mint(logged_in)["item"]["expires_at"])
    year = datetime.fromisoformat(_mint(logged_in, expires_days=365)["item"]["expires_at"])
    now = datetime.now(timezone.utc)
    assert abs(default - (now + timedelta(days=30))) < timedelta(minutes=1)
    assert abs(year - (now + timedelta(days=365))) < timedelta(minutes=1)


@pytest.mark.parametrize("body", [
    {"name": "", "scope": "read"}, {"name": "n", "scope": "write"},
    {"name": "n", "scope": "read", "expires_days": 400},
    {"name": "n", "scope": "read", "expires_days": "30"}, ["not", "an", "object"]])
def test_a_bad_mint_is_400_and_stores_nothing(logged_in, body):
    assert_error(logged_in.post(TOKENS, json=body), "invalid", 400)
    assert logged_in.get(TOKENS).get_json() == {"tokens": []}


def test_revoke_is_idempotent_and_keeps_the_first_time(logged_in):
    item = _mint(logged_in)["item"]
    first = logged_in.delete(f"{TOKENS}/{item['id']}")
    assert first.status_code == 200 and first.get_json()["item"]["state"] == "revoked"
    again = logged_in.delete(f"{TOKENS}/{item['id']}")
    assert again.status_code == 200
    assert again.get_json()["item"]["revoked_at"] == first.get_json()["item"]["revoked_at"]
    assert logged_in.get(TOKENS).get_json()["tokens"][0]["state"] == "revoked"


def test_revoking_an_unknown_token_is_404(logged_in):
    assert_error(logged_in.delete(f"{TOKENS}/987654"), "not_found", 404)


def test_answers_are_not_cached(logged_in):
    response = logged_in.post(TOKENS, json={"name": "n", "scope": "read"})
    assert "no-store" in response.headers["Cache-Control"]


@pytest.mark.parametrize("method,path", ROUTES)
def test_no_principal_is_401(client, method, path):
    assert_error(client.open(path, method=method, json={}), "auth", 401)


@pytest.mark.parametrize("method,path", ROUTES)
def test_a_viewer_is_403_and_nothing_is_minted(viewer_client, method, path):
    client, _row = viewer_client
    body = {"name": "n", "scope": "admin"} if method == "POST" else None
    assert_error(client.open(path, method=method, json=body), "forbidden", 403)
    assert api_tokens_repo().list_all() == []
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_api_tokens.py`
Expected: FAIL — the token routes answer 404 `not_found` (the 401/403 rows fail on it too).

- [ ] **Step 3: The routes in `swingbot/admin/api_v1/security.py`**

Add `from datetime import datetime, timezone`, `from swingbot.admin import api_tokens`, `from swingbot.admin import app as _app` (module, as `session.py` does) and `from swingbot.core.db.repositories.api_tokens import api_tokens_repo`. Docstring gains: "Tokens (V272-34b): list, mint (the full token is in this one response only) and revoke; an admin session only — tokens never reach /system/tokens (V272-35's TOKEN_NEVER)."

```python
TOKEN_NOT_FOUND = "No API token with that id."


def _mint_args() -> tuple:
    """(name, scope, expires_days) from the JSON body; ValueError when it is not an object."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValueError(api_tokens.NAME_INVALID)
    return (payload.get("name"), payload.get("scope"),
            payload.get("expires_days", api_tokens.DEFAULT_DAYS))
```

Three handlers, `@api_v1.route(...)` + `@require_auth` like the 2FA ones:
- `tokens_list()` (`GET /system/tokens`) → `jsonify({"tokens": [api_tokens.public_token(row) for row in api_tokens_repo().list_all()]})`.
- `tokens_mint()` (`POST /system/tokens`) → `name, scope, days = _mint_args()` and `token, item = api_tokens.mint(name if isinstance(name, str) else "", scope, days, _app.resolve_principal()["username"])` inside one `try`; `ValueError as exc` → `error("invalid", str(exc), 400)`; else `jsonify({"token": token, "item": item}), 201`.
- `tokens_revoke(token_id: int)` (`DELETE /system/tokens/<int:token_id>`) → `api_tokens_repo().revoke(token_id, datetime.now(timezone.utc))`; then `row = api_tokens_repo().get(token_id)`; `None` → `error("not_found", TOKEN_NOT_FOUND, 404)`; else `jsonify({"item": api_tokens.public_token(row)})`.

In `tests/admin/access_expectations.py`, after `_SECURITY`:

```python
#: v272 C3 (V272-34b): API tokens, admin session only (V272-35 keeps tokens off).
_TOKENS = [
    ("/system/tokens", "GET"), ("/system/tokens", "POST"),
    ("/system/tokens/<int:token_id>", "DELETE"),
]
```

add `**{(V1 + rule, method): "admin" for rule, method in _TOKENS},` to `EXPECTATIONS` after the `_SECURITY` line, and to `SAMPLE_PATHS`: `f"{V1}/system/tokens/<int:token_id>": f"{V1}/system/tokens/1",`.

- [ ] **Step 4: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_api_tokens.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: PASS each, `0 failed` (every served rule classified; the access module agrees with the three rows).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/security.py tests/admin/access_expectations.py tests/admin_security/test_api_tokens.py
git commit -m "feat(v272): System Security token routes -- list, mint shown once, revoke (V272-34b)"
```

### Task V272-35: Bearer resolution and the token scope rule

**Model:** opus — the allow-list that decides what a token may call, and the lookup that turns a header into a principal; a mistake fails open for every script holding a token.

(Split at write time for the 20 KB task cap: wiring this into `resolve_principal`, `/session`'s identity, the SSE re-check and the request-level tests is V272-35b, directly below.)

**Files:**
- Modify: `swingbot/admin/api_tokens.py` (created by V272-34: `resolve_bearer`, `token_still_valid`, `is_bearer`, `principal_for`, `TOUCH_EVERY_S`)
- Modify: `swingbot/admin/access.py` (`TOKEN_NEVER`, `TOKEN_ADMIN_ALLOW`, `TOKEN_ROLES`, `token_allowed`; `_ROLE_RULES` gains both token roles; `check_access` checks a token before `EXEMPT_PATHS`)
- Modify: `tests/admin/test_access.py` (two rows added to `test_an_unknown_role_is_denied_even_a_read`; no new test function)
- Create: `tests/admin_security/test_token_scope.py` (suite `admin-security`; V272-35b appends)

**Interfaces:**
- Consumes: `api_tokens.parse_token`, `hash_secret`, `mint` (V272-34); `api_tokens_repo().by_prefix`, `.get`, `.touch`, `.revoke` (V272-34); `access.ADMIN_ONLY_PREFIXES`, `READ_METHODS`, `EXEMPT_PATHS` (with `/api/v1/session/totp`, V272-31b), `_under`, `_viewer_may`; `tests/admin/access_expectations.EXPECTATIONS`, `SAMPLE_PATHS`.
- Produces:
  - `api_tokens.TOUCH_EVERY_S = 60`; `api_tokens.is_bearer(header: str | None) -> bool` (the scheme word is `Bearer`, any case, whatever follows); `api_tokens.principal_for(row: dict) -> dict` → `{"role": "token_read" | "token_admin", "username": "token:<prefix>", "user_id": None, "token_id": <int>}`; `api_tokens.resolve_bearer(header: str | None, now: datetime) -> dict | None` (that principal, or None for no header, another scheme, a malformed token, an unknown prefix, a wrong secret, a revoked or an expired token; a live token's `last_used_at` is written when it is null or at least `TOUCH_EVERY_S` old); `api_tokens.token_still_valid(token_id: int, now: datetime) -> bool` (row exists, not revoked, not expired).
  - `access.TOKEN_ROLES: Mapping[str, str] = {"token_read": "read", "token_admin": "admin"}`; `access.TOKEN_NEVER = ("/api/v1/session", "/api/v1/system/security", "/api/v1/system/tokens", "/api/v1/users")`; `access.TOKEN_ADMIN_ALLOW` = `("GET", p)` and `("HEAD", p)` for every `p` in `ADMIN_ONLY_PREFIXES` (nothing mutating); `access.SESSION_PATH = "/api/v1/session"`; `access.token_allowed(scope: str, method: str, path: str) -> bool`. V272-36's `test_token_route_classification.py` and V272-43's self-attack read these.

**The scope rule (`token_allowed`), in order — spec C3, Decision 8 and the index Handoff:**
1. `scope` not in `("read", "admin")` → False.
2. `GET`/`HEAD` on exactly `SESSION_PATH` → True: the identity read the SPA makes at boot, so a browser context carrying a Bearer header can load the live site read-only (V272-44's Playwright note).
3. `path` under any `TOKEN_NEVER` prefix (segment boundary, `_under`) → False, both scopes: no token signs in, completes a TOTP step, reads or changes 2FA, lists or mints tokens, or touches users.
4. `_viewer_may(method, path)` → True: both scopes read what a viewer reads.
5. `scope == "admin"` and `(method.upper(), prefix)` in `TOKEN_ADMIN_ALLOW` with `path` under `prefix` → True; else False. An allow-list, never a deny list: a route nobody listed is refused.

`check_access`: a principal whose role is in `TOKEN_ROLES` is decided by `token_allowed` **before** the `EXEMPT_PATHS` shortcut, so `POST /api/v1/session` and `/session/totp` are refused to a token; every other principal keeps today's order.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_security/test_token_scope.py`:

```python
"""V272-35 (spec C3, Decision 8): what a token may call, and the Bearer header
that names one. The DB tests reach the test database (run /replicate-prod-db)."""
from datetime import datetime, timedelta, timezone

import pytest
from tests.admin.access_expectations import EXPECTATIONS, SAMPLE_PATHS

from swingbot.admin import access, api_tokens
from swingbot.core.db.repositories.api_tokens import api_tokens_repo

V1 = "/api/v1"


def _path(rule):
    return SAMPLE_PATHS.get(rule, rule)


@pytest.mark.parametrize("scope,method,path,allowed", [
    ("read", "GET", f"{V1}/dashboard", True), ("read", "HEAD", f"{V1}/trades", True),
    ("read", "GET", f"{V1}/events", True), ("read", "GET", f"{V1}/system/scan", True),
    ("read", "GET", f"{V1}/system/settings", False), ("read", "GET", f"{V1}/jobs", False),
    ("read", "POST", f"{V1}/watchlist/tickers", False),
    ("admin", "GET", f"{V1}/system/settings", True), ("admin", "get", f"{V1}/jobs/j1", True),
    ("admin", "GET", f"{V1}/versions", True), ("admin", "GET", f"{V1}/dashboard", True),
    ("admin", "POST", f"{V1}/system/settings/preview", False),
    ("admin", "PUT", f"{V1}/system/settings", False), ("admin", "DELETE", f"{V1}/trades/t1", False),
    ("admin", "POST", f"{V1}/system/bot/restart", False),
    ("admin", "GET", f"{V1}/system/tokens", False), ("admin", "DELETE", f"{V1}/system/tokens/1", False),
    ("admin", "GET", f"{V1}/system/security", False), ("admin", "GET", f"{V1}/users", False),
    ("admin", "GET", f"{V1}/users/3", False), ("admin", "POST", f"{V1}/session", False),
    ("admin", "DELETE", f"{V1}/session", False), ("admin", "POST", f"{V1}/session/totp", False),
    ("read", "GET", f"{V1}/session", True), ("admin", "HEAD", f"{V1}/session", True),
    ("admin", "GET", f"{V1}/systematic", True), ("admin", "POST", f"{V1}/not-yet-written", False),
    ("write", "GET", f"{V1}/dashboard", False), ("", "GET", f"{V1}/dashboard", False),
])
def test_token_allowed(scope, method, path, allowed):
    assert access.token_allowed(scope, method, path) is allowed


def test_the_admin_allow_list_is_reads_on_the_admin_prefixes_only():
    assert {m for m, _p in access.TOKEN_ADMIN_ALLOW} == {"GET", "HEAD"}
    assert {p for _m, p in access.TOKEN_ADMIN_ALLOW} == set(access.ADMIN_ONLY_PREFIXES)


@pytest.mark.parametrize("scope", ["read", "admin"])
def test_no_token_may_call_any_classified_v1_write(scope):
    writes = [(rule, method) for rule, method in EXPECTATIONS
              if rule.startswith(V1) and method not in access.READ_METHODS]
    assert writes, "the expectations table lost its v1 writes"
    assert [w for w in writes if access.token_allowed(scope, w[1], _path(w[0]))] == []


def test_every_classified_v1_read_follows_the_rule():
    wrong = []
    for (rule, method), who in EXPECTATIONS.items():
        if not rule.startswith(V1) or method != "GET":
            continue
        path = _path(rule)
        never = any(access._under(path, p) for p in access.TOKEN_NEVER)
        read = who == "viewer" or path == access.SESSION_PATH
        admin = read or (who == "admin" and not never)
        got = (access.token_allowed("read", method, path), access.token_allowed("admin", method, path))
        if got != (read, admin):
            wrong.append((rule, got))
    assert wrong == []


@pytest.mark.parametrize("role,method,path,allowed", [
    ("token_read", "POST", f"{V1}/session", False), ("token_admin", "POST", f"{V1}/session/totp", False),
    ("token_read", "GET", f"{V1}/session", True), ("token_admin", "GET", f"{V1}/system/health", True),
    ("token_read", "GET", f"{V1}/system/health", False), ("viewer", "POST", f"{V1}/session", True),
])
def test_check_access_decides_a_token_before_the_session_door(role, method, path, allowed):
    principal = {"role": role, "username": "token:sb_0123abcd", "user_id": None, "token_id": 1}
    assert access.check_access(principal, method, path) is allowed


# --- resolve_bearer and token_still_valid ------------------------------------------

NOW = datetime.now(timezone.utc)


def _token(scope="read", days=30):
    token, item = api_tokens.mint("scope test", scope, days, "admin")
    return token, item


def test_a_live_token_resolves_to_its_principal():
    token, item = _token("admin")
    assert api_tokens.resolve_bearer(f"Bearer {token}", NOW) == {
        "role": "token_admin", "username": f"token:{item['prefix']}", "user_id": None,
        "token_id": item["id"]}
    assert api_tokens.resolve_bearer(f"bearer   {token}  ", NOW)["role"] == "token_admin"


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer ", "Basic YWRtaW46YWRtaW4=",
                                    "Bearer sb_0123abcd_" + "A" * 43, "Bearer not-a-token",
                                    "Token sb_0123abcd_" + "A" * 43])
def test_headers_that_name_no_live_token(header):
    _token()
    assert api_tokens.resolve_bearer(header, NOW) is None


def test_a_wrong_secret_a_revoked_and_an_expired_token_resolve_to_none():
    token, item = _token()
    forged = token[:12] + ("B" if token[12] != "B" else "C") + token[13:]
    assert api_tokens.resolve_bearer(f"Bearer {forged}", NOW) is None
    assert api_tokens.resolve_bearer(f"Bearer {token}", NOW + timedelta(days=31)) is None
    api_tokens_repo().revoke(item["id"], NOW)
    assert api_tokens.resolve_bearer(f"Bearer {token}", NOW) is None


def test_last_used_is_written_at_most_once_a_minute():
    token, item = _token()
    api_tokens.resolve_bearer(f"Bearer {token}", NOW)
    assert api_tokens_repo().get(item["id"])["last_used_at"] == NOW
    later = NOW + timedelta(seconds=api_tokens.TOUCH_EVERY_S - 1)
    api_tokens.resolve_bearer(f"Bearer {token}", later)
    assert api_tokens_repo().get(item["id"])["last_used_at"] == NOW
    later = NOW + timedelta(seconds=api_tokens.TOUCH_EVERY_S)
    api_tokens.resolve_bearer(f"Bearer {token}", later)
    assert api_tokens_repo().get(item["id"])["last_used_at"] == later


def test_a_failed_touch_still_resolves(monkeypatch):
    token, _item = _token()

    def boom(*_a, **_k):
        raise RuntimeError("db hiccup")
    monkeypatch.setattr(api_tokens_repo(), "touch", boom)
    assert api_tokens.resolve_bearer(f"Bearer {token}", NOW)["role"] == "token_read"


def test_token_still_valid():
    _token_text, item = _token()
    assert api_tokens.token_still_valid(item["id"], NOW) is True
    assert api_tokens.token_still_valid(item["id"], NOW + timedelta(days=31)) is False
    assert api_tokens.token_still_valid(item["id"] + 999, NOW) is False
    api_tokens_repo().revoke(item["id"], NOW)
    assert api_tokens.token_still_valid(item["id"], NOW) is False


@pytest.mark.parametrize("header,bearer", [
    ("Bearer x", True), ("bearer", True), ("BEARER  abc", True), ("Basic abc", False),
    ("", False), (None, False), ("Bearerx abc", False)])
def test_is_bearer(header, bearer):
    assert api_tokens.is_bearer(header) is bearer
```

In `tests/admin/test_access.py`, extend `test_an_unknown_role_is_denied_even_a_read`'s parametrize list with `{"role": "token"}` and `{"role": "token_write"}` (a token role this table does not know is still default-deny).

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_token_scope.py`
Expected: FAIL — `AttributeError: module 'swingbot.admin.access' has no attribute 'token_allowed'` (and `resolve_bearer`).

- [ ] **Step 3: The scope rule in `swingbot/admin/access.py`**

Module docstring gains: "v272 C3: token principals (`token_read`, `token_admin`) are decided by `token_allowed`, an allow-list; see its docstring." Add the Interfaces constants beside the existing tables (`TOKEN_ADMIN_ALLOW` written as a tuple comprehension over `ADMIN_ONLY_PREFIXES` and `("GET", "HEAD")`), then `token_allowed` implementing the five numbered steps above (its docstring lists them), `_ROLE_RULES` gaining `"token_read": lambda m, p: token_allowed("read", m, p)` and `"token_admin": lambda m, p: token_allowed("admin", m, p)`, and in `check_access`:

```python
    if principal is None:
        return True
    role = principal.get("role")
    if path in EXEMPT_PATHS and role not in TOKEN_ROLES:
        return True
    rule = _ROLE_RULES.get(role)
    return rule is not None and rule(method, path)
```

Its docstring adds "A token is decided by token_allowed even on the session door."

- [ ] **Step 4: Bearer resolution in `swingbot/admin/api_tokens.py`**

Add `import hmac`, `import logging`, `log = logging.getLogger(__name__)`, `TOUCH_EVERY_S = 60` and:

```python
def is_bearer(header: str | None) -> bool:
    parts = (header or "").split(None, 1)
    return bool(parts) and parts[0].lower() == "bearer"


def _bearer_value(header: str | None) -> str | None:
    parts = (header or "").split(None, 1)
    return parts[1].strip() if is_bearer(header) and len(parts) == 2 else None
```

- `_live(row, now)`: `row["revoked_at"] is None and row["expires_at"] > now`.
- `_secret_matches(row, secret)`: `hmac.compare_digest(row["secret_hash"], hash_secret(secret))`.
- `_touch_if_due(row, now)`: when `row["last_used_at"]` is None or `(now - row["last_used_at"]).total_seconds() >= TOUCH_EVERY_S`, call `api_tokens_repo().touch(row["id"], now)` inside `try`; any exception → `log.warning("api token %s: last_used_at not written (%s)", row["prefix"], type(exc).__name__)` and carry on (a bookkeeping write never refuses a valid token).
- `principal_for(row)`: the Interfaces dict.
- `resolve_bearer(header, now)`: `parsed = parse_token(_bearer_value(header))`; None → None; `row = api_tokens_repo().by_prefix(parsed[0])`; `row is None or not _secret_matches(row, parsed[1]) or not _live(row, now)` → None; else `_touch_if_due(row, now)` and `return principal_for(row)`.
- `token_still_valid(token_id, now)`: `row = api_tokens_repo().get(token_id)`; `row is not None and _live(row, now)`.

Module docstring: replace "V272-35 adds …" with one line on resolution: prefix lookup, constant-time hash compare, revoked/expired refused, `last_used_at` at most once a minute.

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_token_scope.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_access.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_access_contract.py`
Expected: PASS each, `0 failed` (admin and viewer decisions unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0; `token_allowed` and `check_access` under 10.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/access.py swingbot/admin/api_tokens.py tests/admin/test_access.py tests/admin_security/test_token_scope.py
git commit -m "feat(v272): token scope allow-list and Bearer resolution with a once-a-minute last-used write (V272-35)"
```

### Task V272-35b: A Bearer header is a principal — access hook, `/session` identity and the SSE re-check

**Model:** opus — wires a new kind of principal into the one resolver every auth path asks; the precedence of a Bearer header over a session cookie and the mid-stream revoke are the points to review.

(Split from V272-35 at write time for the 20 KB task cap.)

**Files:**
- Modify: `swingbot/admin/app.py` (`resolve_principal` asks the Bearer header first; new `_principal_for_request`)
- Modify: `swingbot/admin/api_v1/session.py` (`_identity` shows a token's role as `viewer` / `admin`)
- Modify: `swingbot/admin/events/stream.py` (`_revalidator` gains the token branch)
- Modify: `tests/admin_security/test_token_scope.py` (created by V272-35; append)

`swingbot/admin/api_v1/conditional.py` (in the ledger row) needs **no code change**: `_principal()` already returns `(role, username, user_id)` from `resolve_principal()`, which for a token is `("token_read" | "token_admin", "token:<prefix>", None)` — stable per token, so ETags never diverge per request. A test below pins it; V272-36 removes its Basic fallback.

**Interfaces:**
- Consumes: `api_tokens.is_bearer`, `resolve_bearer`, `token_still_valid`, `mint` (V272-34, V272-35); `access.check_access` with token roles (V272-35); `app._slide_seen`, `principal_from_session` (V272-33b); `stream._claim_viewer_slot` / `_release_slot` order in `events()` (V272-6b, unchanged); `api_tokens_repo().revoke` (V272-34).
- Produces: `app.resolve_principal()` returns the token principal (`{"role", "username": "token:<prefix>", "user_id": None, "token_id"}`) for a request carrying a live `Authorization: Bearer` token, and `None` for any other Bearer header **even when a valid session cookie is present**; `session._SHOWN_ROLE = {"token_read": "viewer", "token_admin": "admin"}` — `GET /api/v1/session` with a token answers `{"authenticated": true, "username": "token:<prefix>", "role": "viewer" | "admin"}` (what the SPA's `SessionStore` understands, so a Bearer browser context renders the read-only shell); a token-authenticated SSE stream ends at the first ping after its token is revoked or expires. V272-36's `auth` fixture and V272-37's scripts rely on all three.

**Rules (spec C3):**
- A request that says `Bearer` is judged by its token alone: the session cookie is not consulted, so a stolen or stale token never falls back to a browser session, and a script never acts as whoever last signed in on that machine.
- A token principal never gets `seen` restamped (no session is involved) and never claims a viewer stream slot (`_claim_viewer_slot` stays `role == "viewer"` only).
- The SSE re-check for a token reads `token_still_valid(token_id, now)` each ping; a session stream keeps `principal_from_session(snapshot)`; Basic (no principal) keeps `None` until V272-36.

- [ ] **Step 1: Write the failing tests**

Append to `tests/admin_security/test_token_scope.py`:

```python
# --- a Bearer header as a principal (V272-35b) ---------------------------------------
from tests.admin.api_v1_contract import assert_error

LOGIN = {"username": "admin", "password": "admin"}


def _bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_a_read_token_reads_and_is_refused_admin_paths(client):
    token, _item = _token("read")
    assert client.get(f"{V1}/health", headers=_bearer(token)).status_code == 200
    assert_error(client.get(f"{V1}/system/settings", headers=_bearer(token)), "forbidden", 403)


def test_an_admin_token_reads_admin_paths_and_writes_nothing(client, monkeypatch):
    from swingbot.core.marketdata import watchlist

    added = []
    monkeypatch.setattr(watchlist, "add_ticker", lambda ticker: added.append(ticker))
    token, item = _token("admin")
    assert client.get(f"{V1}/system/settings", headers=_bearer(token)).status_code == 200
    assert_error(client.post(f"{V1}/watchlist/tickers", json={"tickers": ["MSFT"]},
                             headers=_bearer(token)), "forbidden", 403)
    assert_error(client.get(f"{V1}/system/tokens", headers=_bearer(token)), "forbidden", 403)
    assert_error(client.delete(f"{V1}/system/tokens/{item['id']}", headers=_bearer(token)),
                 "forbidden", 403)
    assert added == [] and api_tokens_repo().get(item["id"])["revoked_at"] is None


@pytest.mark.parametrize("scope,shown", [("read", "viewer"), ("admin", "admin")])
def test_the_session_route_names_the_token(client, scope, shown):
    token, item = _token(scope)
    assert client.get(f"{V1}/session", headers=_bearer(token)).get_json() == {
        "authenticated": True, "username": f"token:{item['prefix']}", "role": shown}


def test_a_token_cannot_open_a_session(client):
    token, _item = _token("admin")
    assert_error(client.post(f"{V1}/session", json=LOGIN, headers=_bearer(token)),
                 "forbidden", 403)
    with client.session_transaction() as s:
        assert "admin_authed" not in s and "epoch" not in s


def test_a_bad_bearer_is_not_rescued_by_a_session_cookie(logged_in):
    assert logged_in.get(f"{V1}/health").status_code == 200
    bad = "sb_0123abcd_" + "A" * 43
    assert_error(logged_in.get(f"{V1}/health", headers=_bearer(bad)), "auth", 401)
    assert logged_in.get(f"{V1}/health").status_code == 200


def test_a_revoked_token_is_refused(client):
    token, item = _token("read")
    api_tokens_repo().revoke(item["id"], datetime.now(timezone.utc))
    assert_error(client.get(f"{V1}/health", headers=_bearer(token)), "auth", 401)


def test_a_token_principal_keys_conditional_tags_by_token(admin_app):
    from swingbot.admin.api_v1 import conditional

    token, item = _token("read")
    with admin_app.test_request_context(f"{V1}/trades", headers=_bearer(token)):
        assert conditional._principal() == ("token_read", f"token:{item['prefix']}", None)


@pytest.fixture
def broker(client, monkeypatch):
    """An inert-watcher broker installed as the singleton (as test_event_stream.py)."""
    from swingbot.admin.events import broker as b
    from swingbot.admin.events import stream as s

    class _Inert:
        def __init__(self, emit):
            pass

        def start(self):
            return self

        def stop(self):
            return None

    made = b.EventBroker(watcher_factory=_Inert, progress_reader=lambda: None)
    monkeypatch.setattr(b, "_BROKER", made)
    monkeypatch.setattr(s, "get_broker", lambda: made)
    monkeypatch.setattr(s, "PING_INTERVAL", 0.01)
    return made


def test_a_token_stream_ends_when_the_token_is_revoked(client, broker):
    token, item = _token("read")
    response = client.get(f"{V1}/events", headers=_bearer(token))
    assert response.status_code == 200
    iterator = iter(response.response)
    assert next(iterator).decode("utf-8").startswith("event: resync")
    assert next(iterator).decode("utf-8").startswith("event: ping")
    api_tokens_repo().revoke(item["id"], datetime.now(timezone.utc))
    with pytest.raises(StopIteration):
        next(iterator)
    response.response.close()
    assert_error(client.get(f"{V1}/events", headers=_bearer(token)), "auth", 401)


def test_a_token_stream_ends_when_the_token_expires(client, broker, monkeypatch):
    token, item = _token("read")
    response = client.get(f"{V1}/events", headers=_bearer(token))
    iterator = iter(response.response)
    assert next(iterator).decode("utf-8").startswith("event: resync")
    monkeypatch.setattr(api_tokens, "token_still_valid", lambda token_id, now: False)
    with pytest.raises(StopIteration):
        next(iterator)
    response.response.close()
```

- [ ] **Step 2: Run them to verify they fail**

Run `/replicate-prod-db` first.

Run: `python scripts/dev/testrun.py file tests/admin_security/test_token_scope.py`
Expected: FAIL — every Bearer request answers 401 `auth` (nothing resolves the header yet).

- [ ] **Step 3: The resolver in `swingbot/admin/app.py`**

Import `from . import api_tokens` beside `session_epoch`. Move the body that builds an uncached principal into:

```python
def _principal_for_request() -> dict | None:
    """A Bearer header is judged by its token alone (v272 C3); otherwise the
    session, whose admin `seen` stamp slides with use (V272-33b)."""
    header = request.headers.get("Authorization")
    if api_tokens.is_bearer(header):
        return api_tokens.resolve_bearer(header, datetime.now(timezone.utc))
    principal = principal_from_session(session)
    if principal is not None and principal["role"] == "admin":
        _slide_seen()
    return principal
```

and `resolve_principal` calls it where it called `principal_from_session(session)`. Its docstring gains: "v272: a Bearer header names a token principal (api_tokens.resolve_bearer); a bad one is None, never the session behind it."

- [ ] **Step 4: Identity and the stream**

In `swingbot/admin/api_v1/session.py`:

```python
#: v272 C3: a token principal reads as the role the SPA knows.
_SHOWN_ROLE = {"token_read": "viewer", "token_admin": "admin"}
```

and `_identity` returns `"role": _SHOWN_ROLE.get(principal["role"], principal["role"])`; its docstring mentions it.

In `swingbot/admin/events/stream.py`, import `from swingbot.admin import api_tokens` and rewrite `_revalidator`:

```python
def _revalidator(snapshot: dict) -> Callable[[], bool] | None:
    """The per-ping re-check: a token stream asks whether its token is still
    live (v272 C3), a session stream re-resolves its snapshot; None for Basic,
    which has no principal to revoke mid-stream (removed by V272-36)."""
    principal = _app.resolve_principal()
    if principal is None:
        return None
    token_id = principal.get("token_id")
    if token_id is not None:
        return lambda: api_tokens.token_still_valid(token_id, datetime.now(timezone.utc))
    return lambda: _app.principal_from_session(snapshot) is not None
```

The `events()` docstring's v207 sentence becomes "a session or token stream re-checks its principal each ping interval and ends when it is revoked; Basic connections are not re-checked." The token lambda looks `api_tokens.token_still_valid` up at call time (the expiry test patches it).

- [ ] **Step 5: Run the tests**

Run: `python scripts/dev/testrun.py file tests/admin_security/test_token_scope.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_session.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_admin_session_epoch.py`
Expected: PASS each, `0 failed` (Basic and session streams unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/app.py swingbot/admin/api_v1/session.py swingbot/admin/events/stream.py tests/admin_security/test_token_scope.py
git commit -m "feat(v272): Bearer tokens resolve as principals; session identity and SSE re-check know them (V272-35b)"
```

