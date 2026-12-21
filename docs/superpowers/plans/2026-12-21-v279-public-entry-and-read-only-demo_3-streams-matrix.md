# v279 — Public entry page and read-only demo, part 3: budget key, stream caps, the viewer matrix with a demo

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v279-public-entry-and-read-only-demo-design.md](../specs/2026-12-21-v279-public-entry-and-read-only-demo-design.md)
**Index:** [`2026-12-21-v279-public-entry-and-read-only-demo_0-index.md`](2026-12-21-v279-public-entry-and-read-only-demo_0-index.md) — Global Constraints, Parallelisation, the task ledger and `## Handoff` (the v272 shapes quoted there) apply to every task below.

Tasks V279-8..V279-10. Every task here targets the **post-v272** shape of `swingbot/admin/request_budget.py`,
`swingbot/admin/events/stream.py` and `tests/admin/conftest.py`; a v272 symbol named below that is not on the
branch when the task starts is `BLOCKED:`, never rebuilt. All tests here reach the shared Postgres replica
(they mint demo sessions or sign in viewers): run `/replicate-prod-db` once per session before the first run.

# Phase 3 — Streams, budgets and the demo principal everywhere

### Task V279-8: Demo budget key and the SSE end of a demo

**Model:** sonnet — two one-line contract changes in v272 modules, pinned by DB-backed tests that follow an existing pattern.

**Files:**
- Modify (created by v272 V272-6): `swingbot/admin/request_budget.py` (`budget_key`)
- Modify: `swingbot/admin/events/stream.py` (`_PRINCIPAL_KEYS`, as V272-33b leaves it)
- Create: `tests/admin/test_demo_budget_key.py`
- Create: `tests/admin/test_demo_stream_end.py`

**Interfaces:**
- Consumes: a demo principal from `app.principal_from_session` = viewer principal + `{"demo": True, "demo_id",
  "demo_expires_at"}` (V279-4b); `demo_session.demo_ended`, `demo_session.demo_clock`, `demo_session.DEMO_LENGTH`,
  `demo_session.ENDED` (V279-4); route `POST /api/v1/session/demo` (V279-5) and its test helpers `NOW`, `_demo_on`
  (autouse: clock pinned to `NOW`, `DEMO_ENABLED` true, `DEMO_USERNAME` "demo"), `_demo_row(*, disabled=False)`,
  `_mint(client, **kwargs)`, `_session(client) -> (dict, permanent)` from `tests/admin/test_api_v1_demo.py`;
  `DELETE /api/v1/session` adding the `demo_id` to `ENDED` (V279-6); v272's `request_budget.budget_key`,
  `request_budget.current_budget()`, autouse `_reset_request_budget` (V272-6) and
  `stream._PRINCIPAL_KEYS = ("admin_authed", "epoch", "seen", "role", "user_id", "credential_version", "username")`
  (V272-33b).
- Produces: `request_budget.budget_key(demo principal) -> f"demo:{demo_id}"` (every other principal unchanged);
  `stream._PRINCIPAL_KEYS` = v272's seven + `"demo", "demo_id", "demo_expires_at"`. V279-9 keys a demo session's
  per-session stream slot by this `budget_key`.

Context (spec § 2.3): the SSE generator outlives the request, so `events()` copies `_PRINCIPAL_KEYS` out of the
session (`session_snapshot`) and `_revalidator` re-runs `principal_from_session(snapshot)` at every ping. Without the
three demo keys in that copy, the snapshot reads as an ordinary viewer session: the stream would survive expiry,
End demo and `DEMO_ENABLED=false` (a password reset or a disable would still end it through `credential_version`).
The budget key is the v272 A5 seam: without the demo branch every demo visitor shares `viewer:<demo account>`, so
one busy visitor would 429 all the others.

- [ ] **Step 0: Confirm the v272 shapes**

Run: `git grep -n "def budget_key\|^_PRINCIPAL_KEYS\|def demo_ended\|def session_demo" -- swingbot/admin`
Expected: `budget_key` in `swingbot/admin/request_budget.py`, `_PRINCIPAL_KEYS` in `swingbot/admin/events/stream.py`
holding the seven v272 keys (`"epoch", "seen"`, no `"pw_hash"`), `demo_ended` in `swingbot/admin/demo_session.py`,
`session_demo` in `swingbot/admin/api_v1/session.py`. Any one missing is `BLOCKED:` (V272-6 / V272-33b / V279-4 /
V279-5 not on the branch). Run `/replicate-prod-db` unless a sibling task in this session already did.

- [ ] **Step 1: Write the failing budget-key test**

Create `tests/admin/test_demo_budget_key.py`:

```python
"""v279 V279-8 (spec 2.3, Budgets): a demo session's request budget is keyed by
its demo_id, so each demo visitor has its own budget instead of every visitor
sharing viewer:<demo account>. Every other principal keeps v272's key."""
import pytest

from swingbot import config
from swingbot.admin import request_budget as rb
from tests.admin.test_api_v1_demo import _demo_on, _demo_row, _mint, _session  # noqa: F401

READ = "/api/v1/system/preferences"  # allowlisted viewer GET with no fixture data
DEMO = {"role": "viewer", "username": "demo", "user_id": 7, "demo": True,
        "demo_id": "a" * 32, "demo_expires_at": "2026-12-21T20:00:00+00:00"}


def test_a_demo_principal_is_keyed_by_its_demo_id():
    assert rb.budget_key(DEMO) == "demo:" + "a" * 32


def test_two_demo_sessions_on_one_account_get_two_keys():
    assert rb.budget_key(DEMO) != rb.budget_key({**DEMO, "demo_id": "b" * 32})


def test_a_plain_viewer_and_the_admin_keep_role_and_username():
    assert rb.budget_key({"role": "viewer", "username": "demo", "user_id": 7}) == "viewer:demo"
    assert rb.budget_key({"role": "admin", "username": "admin", "user_id": None}) == "admin:admin"


def test_a_token_principal_is_unchanged():
    token = {"role": "token_read", "username": "token:abcd", "user_id": None, "token_id": 3}
    assert rb.budget_key(token) == "token_read:token:abcd"


@pytest.mark.parametrize("fields", [{"demo": False}, {"demo": "true"}, {"demo_id": ""},
                                    {"demo_id": None}])
def test_anything_short_of_a_demo_with_an_id_keeps_the_viewer_key(fields):
    assert rb.budget_key({**DEMO, **fields}) == "viewer:demo"


def test_an_anonymous_caller_is_still_keyed_by_ip(admin_app):
    with admin_app.test_request_context("/api/v1/session/demo"):
        assert rb.budget_key(None).startswith("ip:")


def test_one_demo_visitor_using_up_its_budget_leaves_another_alone(admin_app, monkeypatch):
    _demo_row()
    first, second = admin_app.test_client(), admin_app.test_client()
    assert _mint(first).status_code == 200 and _mint(second).status_code == 200
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_ENABLED", True)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET", 2)
    monkeypatch.setattr(config, "ADMIN_REQUEST_BUDGET_WINDOW_S", 60)
    assert [first.get(READ).status_code for _ in range(3)] == [200, 200, 429]
    assert second.get(READ).status_code == 200
    ids = {_session(first)[0]["demo_id"], _session(second)[0]["demo_id"]}
    assert len(ids) == 2
    assert len(rb.current_budget()) == 2  # demo:<first id> and demo:<second id>, no viewer:demo
```

- [ ] **Step 2: Write the failing stream test**

Create `tests/admin/test_demo_stream_end.py`:

```python
"""v279 V279-8 (spec 2.3, SSE): an open demo stream re-checks the demo keys at
every ping, so it ends at expiry, after End demo, when DEMO_ENABLED goes off,
after a password reset and when the account is disabled.

Nothing here reads a stream response to exhaustion (tests/admin/test_event_stream.py
docstring): frames are pulled one at a time with a 10 ms ping."""
from datetime import timedelta

import pytest

import swingbot.admin.app  # noqa: F401  (must precede the stream import; see test_event_stream)
from swingbot import config
from swingbot.admin import demo_session, principals
from swingbot.admin.events import broker as b
from swingbot.admin.events import stream as s
from swingbot.core.db.repositories.admin_users import admin_users_repo
from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_v1_demo import NOW, _demo_on, _demo_row, _mint, _session  # noqa: F401


class _InertWatcher:
    def start(self):
        return self

    def stop(self):
        return None


@pytest.fixture
def broker(monkeypatch):
    """An inert-watcher broker installed as the process singleton (no LISTEN)."""
    made = b.EventBroker(watcher_factory=lambda emit: _InertWatcher(), progress_reader=lambda: None)
    monkeypatch.setattr(b, "_BROKER", made)
    monkeypatch.setattr(s, "get_broker", lambda: made)
    return made


@pytest.fixture
def demo_stream(client, broker, monkeypatch):
    """A minted demo session whose stream is open past its resync and first ping."""
    monkeypatch.setattr(s, "PING_INTERVAL", 0.01)
    row = _demo_row()
    assert _mint(client).status_code == 200
    response = client.get("/api/v1/events")
    assert response.status_code == 200
    iterator = iter(response.response)
    assert next(iterator).decode("utf-8").startswith("event: resync")
    assert next(iterator).decode("utf-8").startswith("event: ping")
    yield client, row, iterator
    response.close()


def _pings(iterator) -> bool:
    return next(iterator).decode("utf-8").startswith("event: ping")


def _ends(iterator) -> None:
    with pytest.raises(StopIteration):
        next(iterator)


def test_the_principal_keys_are_v272s_seven_plus_the_demo_three():
    assert s._PRINCIPAL_KEYS == ("admin_authed", "epoch", "seen", "role", "user_id",
                                 "credential_version", "username",
                                 "demo", "demo_id", "demo_expires_at")


def test_the_snapshot_carries_the_three_demo_keys(admin_app):
    from flask import session

    fields = {"role": "viewer", "user_id": 4, "credential_version": 1, "username": "demo",
              "demo": True, "demo_id": "c" * 32,
              "demo_expires_at": "2026-12-21T20:00:00+00:00"}
    with admin_app.test_request_context("/api/v1/events"):
        session.update({**fields, "unrelated": "x"})
        snapshot = s.session_snapshot()
    assert snapshot == fields


def test_a_live_demo_stream_keeps_pinging(demo_stream):
    _client, _row, iterator = demo_stream
    assert _pings(iterator)


def test_it_is_live_one_second_before_expiry(demo_stream, monkeypatch):
    _client, _row, iterator = demo_stream
    monkeypatch.setattr(demo_session, "demo_clock",
                        lambda: NOW + demo_session.DEMO_LENGTH - timedelta(seconds=1))
    assert _pings(iterator)


def test_it_ends_at_expiry(demo_stream, monkeypatch):
    client, _row, iterator = demo_stream
    monkeypatch.setattr(demo_session, "demo_clock", lambda: NOW + demo_session.DEMO_LENGTH)
    _ends(iterator)
    assert_error(client.get("/api/v1/events"), "auth", 401)


def test_it_ends_after_end_demo(demo_stream):
    client, _row, iterator = demo_stream
    demo_id = _session(client)[0]["demo_id"]
    assert client.delete("/api/v1/session").status_code == 200
    assert demo_id in demo_session.ENDED
    _ends(iterator)


def test_it_ends_when_the_demo_is_switched_off(demo_stream, monkeypatch):
    _client, _row, iterator = demo_stream
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    _ends(iterator)


def test_it_ends_after_a_password_reset(demo_stream):
    _client, row, iterator = demo_stream
    admin_users_repo().reset_password(row["id"], principals.hash_password("a-new-demo-password-2"))
    _ends(iterator)


def test_it_ends_when_the_account_is_disabled(demo_stream):
    _client, row, iterator = demo_stream
    admin_users_repo().set_disabled(row["id"], True)
    _ends(iterator)
```

- [ ] **Step 3: Run both to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_budget_key.py`
Expected: FAIL — `test_a_demo_principal_is_keyed_by_its_demo_id` gets `viewer:demo`; the two-visitor test sees the
second visitor 429 (one shared key).

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stream_end.py`
Expected: FAIL — `_PRINCIPAL_KEYS` lacks the demo keys, the snapshot drops them, and the expiry, End demo and
switched-off tests get another ping instead of `StopIteration`. The password-reset and disable tests already pass
(they end through `credential_version`); they stay as regression pins.

- [ ] **Step 4: The demo branch in `budget_key`**

In `swingbot/admin/request_budget.py`, replace `budget_key` with:

```python
def budget_key(principal: Mapping | None) -> str:
    """`<role>:<username>` for a principal; `ip:<client key>` when anonymous.

    v279: a demo session is `demo:<demo_id>`, so each demo visitor has its own
    budget (and, V279-9, its own stream slot) instead of every visitor sharing
    `viewer:<demo account>`."""
    if not principal:
        return f"ip:{login_limiter.client_key()}"
    if principal.get("demo") is True and principal.get("demo_id"):
        return f"demo:{principal['demo_id']}"
    return f"{principal.get('role')}:{principal.get('username')}"
```

- [ ] **Step 5: The demo keys in the stream snapshot**

In `swingbot/admin/events/stream.py`, replace the `_PRINCIPAL_KEYS` assignment with:

```python
#: v279: a demo session's three keys ride along, so demo_session.demo_ended
#: re-checks expiry, End demo and DEMO_ENABLED at every ping (spec 2.3).
_PRINCIPAL_KEYS = ("admin_authed", "epoch", "seen", "role", "user_id", "credential_version",
                   "username", "demo", "demo_id", "demo_expires_at")
```

Append to the `events()` docstring's v207 paragraph: `v279: a demo session's stream also ends at expiry, after End
demo and while DEMO_ENABLED is off.`

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_budget_key.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stream_end.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_request_budget.py`
Expected: each `0 failed`, `0 xfailed` (no skips from a missing database: if the demo tests skip, `swing-db` is down).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/request_budget.py swingbot/admin/events/stream.py tests/admin/test_demo_budget_key.py tests/admin/test_demo_stream_end.py
git commit -m "feat(admin): demo sessions get their own budget key and their streams end with the demo (V279-8)"
```

### Task V279-9: Stream caps: admin reserve, demo total, one per demo

**Model:** opus — replaces v272's slot claim on the one SSE endpoint with a multi-counter claim whose partial-failure rollback, if wrong, leaks broker threads until the admin can no longer stream.

**Files:**
- Modify (created by v272 V272-6): `swingbot/admin/request_budget.py` (`NON_ADMIN_STREAMS_MAX`, `DEMO_STREAMS_MAX`, `DEMO_SESSION_STREAMS_MAX`, `STREAM_TOTALS`, `reset_all`)
- Modify: `swingbot/admin/events/stream.py` (`_stream_claims`, `_stream_refused`, `_claim_stream_slots`, `_release_slots`, `events()`; v272's `_claim_viewer_slot` / `_release_slot` deleted)
- Create: `tests/admin/test_demo_stream_caps.py`
- Modify (created by v272 V272-6b): `tests/admin_security/test_viewer_stream_slots.py` (its test of `_claim_viewer_slot`, rewritten for the replacement; not in the ledger row because nothing else consumes it)

**Interfaces:**
- Consumes: `request_budget.budget_key(demo principal) -> "demo:<demo_id>"` (V279-8); v272's
  `request_budget.StreamSlots` (`acquire(key, limit) -> bool`, `release(key)`, `held(key) -> int`, `reset()`,
  `__len__`), `request_budget.VIEWER_STREAMS`, `request_budget.STREAM_RETRY_S = 30`, `request_budget.reset_all()`,
  `config.ADMIN_VIEWER_SSE_MAX` (V272-6, V272-6b, V272-1); `api_v1.ApiError(code, message, status, headers)` with
  `.code`, `.status`, `.headers`; test fixtures `logged_in`, `sign_in_admin`, `viewer_client` (V272-36) and V279-5's
  `_demo_on`, `_demo_row`, `_mint` from `tests/admin/test_api_v1_demo.py`.
- Produces: `request_budget.NON_ADMIN_STREAMS_MAX = 6`, `DEMO_STREAMS_MAX = 3`, `DEMO_SESSION_STREAMS_MAX = 1`,
  `STREAM_TOTALS = StreamSlots()` (keys `"non_admin"`, `"demo"`), `reset_all()` also resetting `STREAM_TOTALS`;
  `stream._claim_stream_slots(principal: dict | None) -> list[tuple[StreamSlots, str]]` (raises
  `ApiError("rate_limited", ..., 429, {"Retry-After": "30"})` and rolls back what it took);
  `stream._release_slots(claimed) -> None`. V279-25's self-attack reads the 429.

Context (spec § 2.3, Streams; index Handoff, Total stream counter): the broker has 8 slots. v279 keeps 2 for the
admin whatever the visitors do: every principal whose `role` is not `"admin"` (viewers, demo sessions, and v272's
`token_read` / `token_admin` API tokens) shares **6**; inside those, demo sessions together hold **3**; each demo
session holds **1**, counted in `VIEWER_STREAMS` under its `budget_key` (`demo:<id>`), exactly where v272 counts a
viewer under `viewer:<name>` against `ADMIN_VIEWER_SSE_MAX`. A claim takes its counters in order and, when one
refuses, gives back the ones it already took, so a refused stream holds nothing. v272's order stays: claim → 
`broker.subscribe()` (release on its `ApiError`) → `response.call_on_close(release)`. The 429 keeps v272's body code
and `Retry-After: 30`; the SPA treats it as "poll instead" (V279-14 pins that).

- [ ] **Step 0: Confirm the v272 claim and every caller of it**

Run: `git grep -n "_claim_viewer_slot\|_release_slot\b\|class StreamSlots\|def reset_all" -- swingbot scripts tests`
Expected: `StreamSlots` and `reset_all` in `swingbot/admin/request_budget.py`; `_claim_viewer_slot` / `_release_slot`
in `swingbot/admin/events/stream.py` and `tests/admin_security/test_viewer_stream_slots.py` only. Missing v272 code
is `BLOCKED:`. Any other hit (a script, another test) is rewritten in Step 5 the same way, in this commit.

- [ ] **Step 1: Write the failing test**

Create `tests/admin/test_demo_stream_caps.py`:

```python
"""v279 V279-9 (spec 2.3, Streams): of the broker's 8 stream slots, non-admin
principals together hold at most 6 (the admin reserve), demo sessions together
at most 3, and one demo session 1. A refused stream is v272's 429 with
Retry-After: 30, and holds nothing."""
import pytest

import swingbot.admin.app  # noqa: F401  (must precede the stream import; see test_event_stream)
from swingbot import config
from swingbot.admin import request_budget as rb
from swingbot.admin.api_v1 import ApiError
from swingbot.admin.events import broker as b
from swingbot.admin.events import stream as s
from tests.admin.test_api_v1_demo import _demo_on, _demo_row, _mint  # noqa: F401

EVENTS = "/api/v1/events"
ADMIN = {"role": "admin", "username": "admin", "user_id": None}
VIEWER = {"role": "viewer", "username": "viewer1", "user_id": 4}


def _demo(n: int) -> dict:
    return {"role": "viewer", "username": "demo", "user_id": 7, "demo": True,
            "demo_id": f"{n:032x}", "demo_expires_at": "2026-12-21T20:00:00+00:00"}


def _token(n: int) -> dict:
    return {"role": "token_read", "username": f"token:{n:04x}", "user_id": None, "token_id": n}


def _refused(principal: dict) -> ApiError:
    with pytest.raises(ApiError) as info:
        s._claim_stream_slots(principal)
    assert (info.value.code, info.value.status) == ("rate_limited", 429)
    assert info.value.headers["Retry-After"] == str(rb.STREAM_RETRY_S) == "30"
    return info.value


def _empty() -> bool:
    return len(rb.STREAM_TOTALS) == 0 and len(rb.VIEWER_STREAMS) == 0


class _InertWatcher:
    def start(self):
        return self

    def stop(self):
        return None


@pytest.fixture
def broker(monkeypatch):
    made = b.EventBroker(watcher_factory=lambda emit: _InertWatcher(), progress_reader=lambda: None)
    monkeypatch.setattr(b, "_BROKER", made)
    monkeypatch.setattr(s, "get_broker", lambda: made)
    return made


# --- the claim, without HTTP ------------------------------------------------------

def test_the_caps_are_six_three_and_one():
    assert (rb.NON_ADMIN_STREAMS_MAX, rb.DEMO_STREAMS_MAX, rb.DEMO_SESSION_STREAMS_MAX) == (6, 3, 1)


def test_nobody_and_the_admin_claim_nothing():
    assert s._claim_stream_slots(None) == []
    assert s._claim_stream_slots(ADMIN) == []
    assert _empty()


def test_a_viewer_claims_the_non_admin_total_and_its_own_slot():
    claimed = s._claim_stream_slots(VIEWER)
    assert claimed == [(rb.STREAM_TOTALS, "non_admin"), (rb.VIEWER_STREAMS, "viewer:viewer1")]
    s._release_slots(claimed)
    assert _empty()


def test_a_demo_claims_non_admin_demo_and_its_session_slot():
    claimed = s._claim_stream_slots(_demo(1))
    assert claimed == [(rb.STREAM_TOTALS, "non_admin"), (rb.STREAM_TOTALS, "demo"),
                       (rb.VIEWER_STREAMS, "demo:" + f"{1:032x}")]
    s._release_slots(claimed)
    assert _empty()


def test_a_token_counts_toward_the_non_admin_total_only():
    claimed = s._claim_stream_slots(_token(1))
    assert claimed == [(rb.STREAM_TOTALS, "non_admin")]
    s._release_slots(claimed)


def test_one_demo_session_holds_one_stream_and_the_refusal_takes_nothing():
    first = s._claim_stream_slots(_demo(1))
    _refused(_demo(1))
    assert rb.STREAM_TOTALS.held("non_admin") == 1 and rb.STREAM_TOTALS.held("demo") == 1
    s._release_slots(first)
    s._release_slots(s._claim_stream_slots(_demo(1)))  # free again once released
    assert _empty()


def test_demo_sessions_together_hold_three_and_a_viewer_still_gets_in():
    held = [s._claim_stream_slots(_demo(n)) for n in (1, 2, 3)]
    _refused(_demo(4))
    assert rb.STREAM_TOTALS.held("non_admin") == 3
    assert rb.VIEWER_STREAMS.held("demo:" + f"{4:032x}") == 0
    held.append(s._claim_stream_slots(VIEWER))
    for claimed in held:
        s._release_slots(claimed)
    assert _empty()


def test_non_admin_streams_together_hold_six_and_the_admin_is_never_counted(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_VIEWER_SSE_MAX", 8)
    held = [s._claim_stream_slots(_demo(n)) for n in (1, 2, 3)]
    held += [s._claim_stream_slots(VIEWER) for _ in range(2)] + [s._claim_stream_slots(_token(1))]
    assert rb.STREAM_TOTALS.held("non_admin") == 6
    _refused(VIEWER)
    _refused(_token(2))
    assert rb.VIEWER_STREAMS.held("viewer:viewer1") == 2
    assert s._claim_stream_slots(ADMIN) == []  # the reserve: the admin claims nothing
    for claimed in held:
        s._release_slots(claimed)
    assert _empty()


def test_a_viewer_refused_at_its_own_cap_gives_the_total_back(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_VIEWER_SSE_MAX", 1)
    first = s._claim_stream_slots(VIEWER)
    error = _refused(VIEWER)
    assert "limit 1" in error.message
    assert rb.STREAM_TOTALS.held("non_admin") == 1
    s._release_slots(first)
    assert _empty()


def test_reset_all_forgets_the_totals():
    s._claim_stream_slots(_demo(1))
    rb.reset_all()
    assert _empty()


def test_releasing_nothing_is_a_no_op():
    s._release_slots([])
    assert _empty()


# --- the same caps over HTTP --------------------------------------------------------

def test_a_demo_session_gets_one_stream_and_a_second_is_429(client, broker):
    _demo_row()
    assert _mint(client).status_code == 200
    first = client.get(EVENTS)
    assert first.status_code == 200
    second = client.get(EVENTS)
    assert second.status_code == 429
    assert second.get_json()["error"]["code"] == "rate_limited"
    assert second.headers["Retry-After"] == "30"
    first.close()  # the tab hung up: the session's slot is free again
    third = client.get(EVENTS)
    assert third.status_code == 200
    third.close()
    assert _empty()


def test_three_demo_streams_then_the_fourth_waits_and_the_admin_streams(admin_app, broker,
                                                                       sign_in_admin):
    _demo_row()
    demos = [admin_app.test_client() for _ in range(4)]
    assert [_mint(c).status_code for c in demos] == [200] * 4  # within 5 mints per IP
    open_streams = [c.get(EVENTS) for c in demos[:3]]
    assert [r.status_code for r in open_streams] == [200] * 3
    refused = demos[3].get(EVENTS)
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "30"
    admin = sign_in_admin(admin_app.test_client()).get(EVENTS)
    assert admin.status_code == 200
    assert rb.STREAM_TOTALS.held("demo") == 3
    for response in [*open_streams, admin]:
        response.close()
    assert _empty()


def test_six_non_admin_streams_leave_the_admins_two(admin_app, viewer_client, broker,
                                                   sign_in_admin, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_VIEWER_SSE_MAX", 8)
    viewer, _row = viewer_client
    _demo_row()
    demos = [admin_app.test_client() for _ in range(3)]
    assert [_mint(c).status_code for c in demos] == [200] * 3
    streams = [c.get(EVENTS) for c in demos] + [viewer.get(EVENTS) for _ in range(3)]
    assert [r.status_code for r in streams] == [200] * 6
    assert rb.STREAM_TOTALS.held("non_admin") == 6
    assert viewer.get(EVENTS).status_code == 429
    admin_client = sign_in_admin(admin_app.test_client())
    admins = [admin_client.get(EVENTS) for _ in range(2)]
    assert [r.status_code for r in admins] == [200, 200]
    assert broker.connection_count == 8
    for response in [*streams, *admins]:
        response.close()
    assert _empty()
```

- [ ] **Step 2: Run it to verify it fails**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stream_caps.py`
Expected: FAIL — `request_budget` has no `NON_ADMIN_STREAMS_MAX` / `STREAM_TOTALS`, `stream` has no
`_claim_stream_slots`.

- [ ] **Step 3: The counters in `request_budget.py`**

In `swingbot/admin/request_budget.py`, below `VIEWER_STREAMS = StreamSlots()`, add:

```python
#: v279 (spec 2.3): of the broker's 8 stream slots, every principal whose role
#: is not "admin" shares 6, so 2 always stay free for the admin; demo sessions
#: together hold 3 of those 6, and one demo session holds 1 (counted in
#: VIEWER_STREAMS under its budget_key, demo:<demo_id>).
NON_ADMIN_STREAMS_MAX = 6
DEMO_STREAMS_MAX = 3
DEMO_SESSION_STREAMS_MAX = 1
#: Total counts, keyed "non_admin" and "demo".
STREAM_TOTALS = StreamSlots()
```

and replace `reset_all` with:

```python
def reset_all() -> None:
    """Forget every count (tests: the module survives the admin reload)."""
    BUDGET.reset()
    VIEWER_STREAMS.reset()
    STREAM_TOTALS.reset()
```

- [ ] **Step 4: One claim for every counter in `stream.py`**

In `swingbot/admin/events/stream.py`, delete v272's `_claim_viewer_slot` and `_release_slot` and put in their place:

```python
_TOTAL_REFUSED = "Too many live connections right now. Try again shortly."


def _stream_claims(principal: dict | None) -> list[tuple[request_budget.StreamSlots, str, int]]:
    """The counters a principal's stream must hold, widest first.

    v279 (spec 2.3): the admin claims nothing (the reserve is the 2 slots no
    one else may take); every other role shares NON_ADMIN_STREAMS_MAX; a demo
    session also takes one of DEMO_STREAMS_MAX and its own single slot; a
    viewer keeps v272's ADMIN_VIEWER_SSE_MAX per account."""
    if not principal or principal.get("role") == "admin":
        return []
    claims = [(request_budget.STREAM_TOTALS, "non_admin", request_budget.NON_ADMIN_STREAMS_MAX)]
    key = request_budget.budget_key(principal)
    if principal.get("demo") is True:
        claims.append((request_budget.STREAM_TOTALS, "demo", request_budget.DEMO_STREAMS_MAX))
        claims.append((request_budget.VIEWER_STREAMS, key, request_budget.DEMO_SESSION_STREAMS_MAX))
    elif principal.get("role") == "viewer":
        claims.append((request_budget.VIEWER_STREAMS, key, int(config.ADMIN_VIEWER_SSE_MAX)))
    return claims


def _stream_refused(slots: request_budget.StreamSlots, limit: int) -> ApiError:
    """v272's 429 body; the per-account counter keeps its v272 wording."""
    message = (f"Too many live connections for this account (limit {limit})."
               if slots is request_budget.VIEWER_STREAMS else _TOTAL_REFUSED)
    return ApiError("rate_limited", message, 429,
                    {"Retry-After": str(request_budget.STREAM_RETRY_S)})


def _claim_stream_slots(principal: dict | None) -> list[tuple[request_budget.StreamSlots, str]]:
    """Take every counter the stream needs, or none of them.

    Raised here, in the view body, the 429 is a JSON answer and never a
    stream that opens and then hangs up (the module docstring's rule). A
    counter that refuses gives back the ones already taken."""
    claimed: list[tuple[request_budget.StreamSlots, str]] = []
    for slots, key, limit in _stream_claims(principal):
        if not slots.acquire(key, limit):
            _release_slots(claimed)
            raise _stream_refused(slots, limit)
        claimed.append((slots, key))
    return claimed


def _release_slots(claimed: list[tuple[request_budget.StreamSlots, str]]) -> None:
    for slots, key in claimed:
        slots.release(key)
```

In `events()`, replace v272's

```python
    slot = _claim_viewer_slot(_app.resolve_principal())
    broker = get_broker()
    try:
        subscription = broker.subscribe()
    except ApiError:
        _release_slot(slot)  # the broker's own cap refused: give the slot back
        raise
```

with

```python
    claimed = _claim_stream_slots(_app.resolve_principal())
    broker = get_broker()
    try:
        subscription = broker.subscribe()
    except ApiError:
        _release_slots(claimed)  # the broker's own cap refused: give the slots back
        raise
```

and `response.call_on_close(lambda: _release_slot(slot))` with `response.call_on_close(lambda: _release_slots(claimed))`
(keep v272's comment above it, `slot` → `slots`). In the docstring, after v272's sentence about
`ADMIN_VIEWER_SSE_MAX`, append: `v279: non-admin streams together hold at most 6 of the broker's 8, demo sessions 3
of those, one demo session 1; a refused stream holds nothing.`

- [ ] **Step 5: Rewrite V272-6b's claim test**

In `tests/admin_security/test_viewer_stream_slots.py`, replace `test_claim_returns_none_for_everyone_but_a_viewer`
with:

```python
def test_only_a_viewer_claims_a_per_account_slot(admin_app, two_slots):
    """v279: _claim_stream_slots replaced _claim_viewer_slot. The admin and an
    anonymous caller claim nothing; a token claims only the non-admin total."""
    assert s._claim_stream_slots(None) == []
    assert s._claim_stream_slots({"role": "admin", "username": "admin", "user_id": None}) == []
    token = s._claim_stream_slots({"role": "token_read", "username": "token:abcd"})
    assert token == [(rb.STREAM_TOTALS, "non_admin")]
    assert len(rb.VIEWER_STREAMS) == 0
    s._release_slots(token)
    s._release_slots([])  # releasing nothing is a no-op
    assert len(rb.STREAM_TOTALS) == 0
```

In `test_a_full_broker_gives_the_viewer_slot_back`, after its last line add
`assert len(rb.STREAM_TOTALS) == 0  # v279: the non-admin total is given back too`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stream_caps.py`
Run: `python scripts/dev/testrun.py file tests/admin_security/test_viewer_stream_slots.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_event_stream.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stream_end.py`
Expected: each `0 failed`, `0 xfailed`. `test_event_stream.py` streams with the `auth` token (a `token_admin`
principal), which now counts toward the 6; no test there holds more than two streams at once, so none is refused.
If one is, it is a test holding streams it never closes: close them, never raise the cap.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_stream_claims` is the largest new function, well under 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/request_budget.py swingbot/admin/events/stream.py tests/admin/test_demo_stream_caps.py tests/admin_security/test_viewer_stream_slots.py
git commit -m "feat(admin): stream caps keep two slots for the admin and bound demo sessions (V279-9)"
```

### Task V279-10: A demo principal through v272's viewer matrix; stops

**Model:** sonnet — a fixture and two test files that reuse the viewer matrix and the viewer-stops pattern; no production code.

**Files:**
- Modify: `tests/admin/conftest.py` (`demo_client` fixture, directly after `viewer_client`)
- Create: `tests/admin/test_demo_route_matrix.py`
- Create: `tests/admin/test_demo_stops.py`

**Interfaces:**
- Consumes: route `POST /api/v1/session/demo` → 200 `_identity()` with `"demo": true` (V279-5, V279-6); 404
  `demo_off` and 409 `signed_in` refusals (V279-5); `demo_session.demo_ended` reading `config.DEMO_ENABLED` at call
  time (V279-4); `viewer_principal`'s `credential_version` / `disabled` check (v207); fixtures `sign_in_admin`,
  `auth` (Bearer, reads only) and the post-V272-36b `tests/admin/test_viewer_route_matrix.py` names `VIEWER_GETS`,
  `ADMIN_CASES`, `WRITE_METHODS`, `LEAK_KEYS`, `_url`, `_keys`, fixtures `_book`, `_offline`, `admin_get`;
  users routes `PATCH /api/v1/users/<id>` `{"disabled": bool}` → 200 and `POST /api/v1/users/<id>/password`
  `{"password"}` → 204 (admin session only).
- Produces: fixture `demo_client` → `(client, row)`: `client` holds a demo session minted through
  `POST /api/v1/session/demo` as `config.DEMO_USERNAME` (`"demo"`), with `DEMO_ENABLED` patched true and
  `config.ADMIN_USERNAME` patched `"admin"`; `row` is the demo account's `admin_users` row as created. The demo
  clock is the real one. V279-25's local self-attack mirrors this fixture's steps.

Context (spec § 2.3, § 4): a demo principal must be refused exactly what a viewer is refused and read exactly
what a viewer reads, so v272's matrix reruns with `demo_client` in place of `viewer_client`. The stops table runs
strongest first: a password reset bumps `credential_version` and ends every issued demo cookie; a disable ends
them; `DEMO_ENABLED=false` ends them through the pure check.

**One spec statement is wrong and is pinned as the code behaves.** Spec § 2.3's stop table says re-enabling the
account "revives unexpired cookies". It does not: `admin_users.set_disabled(user_id, True)`
(`swingbot/core/db/repositories/admin_users.py:106-111`) bumps `credential_version` precisely so that re-enabling
never revives a session issued before the disable, and v207's
`test_disable_then_enable_leaves_the_old_session_dead` pins that for viewers. `test_re_enabling_leaves_old_demo_cookies_dead`
pins the same for demo cookies; the operator note that disable is "only a pause" is therefore safer than the spec
says. What a pause *does* revive is the switch: `DEMO_ENABLED` off then on brings back every unexpired cookie,
because the check mutates nothing and the 401 path (`api_v1.auth.require_auth`) does not clear a session. That is
why the rollback's step (1) is a password reset, and it is pinned below.

- [ ] **Step 0: Confirm the names this task reuses**

Run: `git grep -n "def sign_in_admin\|def viewer_client\|^def _book\|^def _offline\|^def admin_get\|^VIEWER_GETS\|^ADMIN_CASES\|def session_demo" -- tests/admin swingbot/admin`
Expected: `sign_in_admin` and `viewer_client` in `tests/admin/conftest.py` (V272-36); the matrix names in
`tests/admin/test_viewer_route_matrix.py`; `session_demo` in `swingbot/admin/api_v1/session.py` (V279-5). A missing
one is `BLOCKED:`. Run `/replicate-prod-db` unless a sibling task in this session already did.

- [ ] **Step 1: The `demo_client` fixture**

In `tests/admin/conftest.py`, directly after the `viewer_client` fixture, add:

```python
DEMO_USERNAME = "demo"
#: Never used to sign in: the demo account is reached only through the demo POST.
DEMO_PASSWORD = "demo-account-password-never-typed"


@pytest.fixture
def demo_client(client, monkeypatch):
    """v279: `client` holding a demo session minted through POST
    /api/v1/session/demo for config.DEMO_USERNAME, with DEMO_ENABLED patched
    true (and config.ADMIN_USERNAME pinned to "admin", so a .env admin name can
    never collide with the demo account).

    Returns (client, row); `row` is the demo account's repository row as
    created (id, credential_version 1). The demo clock is the real one, so the
    session lives eight hours -- far past any test. Admin setup calls go
    through a second client (`sign_in_admin(admin_app.test_client())`)."""
    from swingbot import config
    from swingbot.admin import principals
    from swingbot.core.db.repositories.admin_users import admin_users_repo

    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    monkeypatch.setattr(config, "DEMO_USERNAME", DEMO_USERNAME)
    monkeypatch.setattr(config, "ADMIN_USERNAME", "admin")
    row = admin_users_repo().create_user(DEMO_USERNAME, principals.hash_password(DEMO_PASSWORD))
    response = client.post("/api/v1/session/demo", json={})
    assert response.status_code == 200, response.get_json()
    assert response.get_json()["demo"] is True
    return client, row
```

- [ ] **Step 2: Write the matrix test**

Create `tests/admin/test_demo_route_matrix.py`:

```python
"""v279 V279-10 (spec 4): v272's viewer route matrix rerun with a demo principal.

- Every viewer-classified GET answers the demo session 2xx with fixture data and
  the admin's status for the same URL.
- Every admin-classified rule x method answers it 403 forbidden, and a sweep of
  demo writes leaves the book untouched.
- /dashboard and /live: the demo's payload has the admin's keys and none naming
  users, credentials or the demo session itself.
- The demo is a viewer on the session door and cannot mint over itself.

The cases are the viewer matrix's own lists (tests/admin/test_viewer_route_matrix.py),
so a route classified there is covered here with no second table to keep."""
import pytest
from tests.admin.access_expectations import SAMPLE_PATHS
from tests.admin.api_v1_contract import assert_error
from tests.admin.test_viewer_route_matrix import (  # noqa: F401  (fixtures by name)
    ADMIN_CASES, LEAK_KEYS, VIEWER_GETS, WRITE_METHODS, _book, _keys, _offline, _url, admin_get)

from swingbot.admin import api_v1 as v1  # noqa: F401  (reload-safe import idiom)

#: A demo's own keys must not reach a read payload either.
DEMO_LEAK_KEYS = LEAK_KEYS | {"demo_id", "demo_expires_at"}


def test_the_matrix_is_the_viewer_matrix():
    assert len(VIEWER_GETS) >= 40 and len(ADMIN_CASES) >= 40


@pytest.mark.parametrize("rule", VIEWER_GETS)
def test_a_demo_reads_every_viewer_get_with_data(demo_client, admin_get, _book, _offline, rule):
    client, _row = demo_client
    url = _url(rule)
    theirs = admin_get(url)
    assert 200 <= theirs.status_code < 300, f"fixture gap for {url}: admin got {theirs.status_code}"
    mine = client.get(url)
    assert mine.status_code == theirs.status_code, (url, mine.get_data(as_text=True)[:200])


@pytest.mark.parametrize("rule,method", ADMIN_CASES)
def test_a_demo_is_refused_every_admin_rule(demo_client, rule, method):
    client, _row = demo_client
    body = {} if method in WRITE_METHODS else None
    assert_error(client.open(SAMPLE_PATHS.get(rule, rule), method=method, json=body),
                 "forbidden", 403)


def test_a_sweep_of_demo_writes_changes_nothing(demo_client, admin_get, _book, _offline):
    client, _row = demo_client
    for rule, method in ADMIN_CASES:
        if method != "GET":
            client.open(SAMPLE_PATHS.get(rule, rule), method=method,
                        json={} if method in WRITE_METHODS else None)
    assert admin_get("/api/v1/trades/t1").status_code == 200
    assert "AAPL" in str(admin_get("/api/v1/watchlist/tickers").get_json())


@pytest.mark.parametrize("path", ["/api/v1/dashboard", "/api/v1/live"])
def test_demo_payloads_carry_the_admins_keys_and_no_secrets(demo_client, admin_get,
                                                            _book, _offline, path):
    client, _row = demo_client
    mine, theirs = client.get(path), admin_get(path)
    assert mine.status_code == theirs.status_code == 200
    assert _keys(mine.get_json()) == _keys(theirs.get_json())
    assert not _keys(mine.get_json()) & DEMO_LEAK_KEYS


def test_the_demo_is_a_viewer_on_the_session_door(demo_client):
    client, _row = demo_client
    body = client.get("/api/v1/session").get_json()
    assert (body["authenticated"], body["role"], body["username"], body["demo"]) == (
        True, "viewer", "demo", True)


def test_a_demo_session_cannot_mint_over_itself(demo_client):
    client, _row = demo_client
    assert_error(client.post("/api/v1/session/demo", json={}), "signed_in", 409)
```

- [ ] **Step 3: Write the stops test**

Create `tests/admin/test_demo_stops.py`:

```python
"""v279 V279-10 (spec 2.3, Stops), strongest first: a password reset ends every
issued demo cookie; a disable ends them and stays ended after re-enabling;
DEMO_ENABLED=false ends them while it is off."""
import pytest
from tests.admin.api_v1_contract import assert_error

from swingbot import config
from swingbot.admin import api_v1 as v1  # noqa: F401  (reload-safe import idiom)

READ = "/api/v1/system/preferences"  # allowlisted viewer GET with no fixture data
MINT = "/api/v1/session/demo"


@pytest.fixture
def admin(admin_app, sign_in_admin):
    """A SECOND client signed in as the admin: the demo's client carries the
    demo cookie, and no API token may reach /users."""
    other = sign_in_admin(admin_app.test_client())

    def call(method, path, **kwargs):
        return other.open(f"/api/v1{path}", method=method, **kwargs)
    return call


@pytest.fixture
def second_demo(admin_app, demo_client):
    """A second visitor's demo session on the same account."""
    other = admin_app.test_client()
    assert other.post(MINT, json={}).status_code == 200
    return other


def _signed_in(client) -> bool:
    return client.get("/api/v1/session").get_json()["authenticated"]


def _assert_dead(client):
    assert_error(client.get(READ), "auth", 401)
    assert _signed_in(client) is False


def _copy_session(src, dst):
    with src.session_transaction() as s:
        data = dict(s)
    with dst.session_transaction() as s:
        s.update(data)


def _credential_version(client) -> int:
    with client.session_transaction() as s:
        return s["credential_version"]


def test_both_demo_sessions_work_before_anything_changes(demo_client, second_demo):
    client, _row = demo_client
    assert client.get(READ).status_code == 200
    assert second_demo.get(READ).status_code == 200


# --- 1. password reset ---------------------------------------------------------------

def test_a_password_reset_ends_every_live_demo_session(demo_client, second_demo, admin):
    client, row = demo_client
    r = admin("POST", f"/users/{row['id']}/password", json={"password": "a-new-demo-password-2"})
    assert r.status_code == 204
    _assert_dead(client)
    _assert_dead(second_demo)


def test_after_a_reset_a_new_demo_carries_the_new_credential_version(demo_client, admin, admin_app):
    _client, row = demo_client
    admin("POST", f"/users/{row['id']}/password", json={"password": "a-new-demo-password-2"})
    fresh = admin_app.test_client()
    assert fresh.post(MINT, json={}).status_code == 200
    assert _credential_version(fresh) == row["credential_version"] + 1
    assert fresh.get(READ).status_code == 200


# --- 2. disable ----------------------------------------------------------------------

def test_disabling_the_account_ends_every_demo_and_refuses_new_ones(demo_client, second_demo,
                                                                   admin, admin_app):
    client, row = demo_client
    assert admin("PATCH", f"/users/{row['id']}", json={"disabled": True}).status_code == 200
    _assert_dead(client)
    _assert_dead(second_demo)
    assert_error(admin_app.test_client().post(MINT, json={}), "demo_off", 404)


def test_re_enabling_leaves_old_demo_cookies_dead(demo_client, admin, admin_app):
    """Pinned as shipped, against spec 2.3's stop table ("re-enabling revives
    unexpired cookies"): admin_users.set_disabled(True) bumps credential_version,
    so a cookie issued before the disable never comes back -- not even a copy
    that made no request while the account was disabled."""
    client, row = demo_client
    copy = admin_app.test_client()
    _copy_session(client, copy)
    admin("PATCH", f"/users/{row['id']}", json={"disabled": True})
    admin("PATCH", f"/users/{row['id']}", json={"disabled": False})
    _assert_dead(client)
    _assert_dead(copy)
    fresh = admin_app.test_client()
    assert fresh.post(MINT, json={}).status_code == 200
    assert fresh.get(READ).status_code == 200


# --- 3. DEMO_ENABLED=false -------------------------------------------------------------

def test_switching_the_demo_off_ends_live_sessions_and_mints(demo_client, monkeypatch, admin_app):
    client, _row = demo_client
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    _assert_dead(client)
    assert_error(admin_app.test_client().post(MINT, json={}), "demo_off", 404)


def test_switching_it_back_on_revives_an_unexpired_cookie(demo_client, monkeypatch):
    """The pure check reads DEMO_ENABLED at each request and mutates nothing,
    and the 401 path does not clear a session, so an unexpired demo cookie works
    again once the switch is back on. This is why the rollback's first step is
    a password reset, not the switch (spec 4, Rollback)."""
    client, _row = demo_client
    monkeypatch.setattr(config, "DEMO_ENABLED", False)
    assert_error(client.get(READ), "auth", 401)
    monkeypatch.setattr(config, "DEMO_ENABLED", True)
    assert client.get(READ).status_code == 200
```

- [ ] **Step 4: Run them**

Run: `python scripts/dev/testrun.py file tests/admin/test_demo_route_matrix.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_demo_stops.py`
Expected: each `0 failed`, `0 xfailed`, no skips (a skip means `swing-db` is down). Both files exercise code
V279-4b..V279-6 already shipped, so they pass on the first run; if one fails, the failure is a defect in those
tasks (a demo reading an admin route, a read the demo is refused, a stop that does not stop): report it as
`BLOCKED:` with the failing case, never loosen the assertion. The one assertion that would fail on a spec-faithful
build is `test_re_enabling_leaves_old_demo_cookies_dead`, and only if someone removes `set_disabled`'s bump: keep it.

Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_route_matrix.py`
Run: `python scripts/dev/testrun.py file tests/admin/test_viewer_sessions.py`
Expected: `0 failed` (the conftest edit adds a fixture and two constants; nothing existing changes).

- [ ] **Step 5: Commit**

```bash
git add tests/admin/conftest.py tests/admin/test_demo_route_matrix.py tests/admin/test_demo_stops.py
git commit -m "test(admin): demo principal through the viewer matrix and the stops table (V279-10)"
```

