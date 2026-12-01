# v250 — Part 5b: the fingerprint in the memo and flight keys (V250-17 preflight amendment)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B3, § B4, § A4/§ B6 (single-flight), `## Accepted limits` and its "Not accepted: fixed by V250-17b" note.
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 12, 16, 21, 25) bind the task here.

Task: V250-17b, split out of Part 5's V250-17 by its preflight (findings F1 and F2, `.superpowers/sdd/2026-11-25-v250-admin-server-cost-and-prebuilt-views/task-V250-17-handoff.md`; partner 2026-12-01: "Fix both"). V250-17 is built as written first; V250-17b runs right after it in the plan's worktree and before any Phase B deploy.

---

# Phase B — admin reads (amendment)

### Task V250-17b: The live view fingerprint in the cancel-precision memo key and the single-flight key

**Model:** sonnet — three small admin-module edits inside `swingbot/admin/api_v1`, behaviour fully given, deterministic sequential tests; no `swingbot/core` package touched.

**Files:**
- Modify: `swingbot/admin/api_v1/prebuilt_read.py` (`_live`, `FingerprintUnavailable`, `fingerprint_or_none`, `tag_fingerprint`; `live_view_fingerprint` reads through `_live`; V250-17's `etag_inputs` records its fingerprint; docstring)
- Modify: `swingbot/admin/api_v1/single_flight.py` (`request_key` appends `#fp=<fingerprint>`; one import; docstring)
- Modify: `swingbot/admin/api_v1/cancel_precision.py` (`_view_fingerprint`, `_memo_key`; one import; docstring)
- Modify: `tests/admin_perf/test_prebuilt_etag.py` (V250-17's module: imports widened, eight tests appended)
- Modify: `tests/admin/test_api_v1_cancel_precision.py` (`test_the_memo_key_carries_the_utc_hour_and_the_trades_generation` pins the switch off)

**Interfaces:**
- Consumes: V250-17 `prebuilt_read.etag_inputs(route_key, args) -> tuple` (`(route_key, build_version, live view fingerprint, normalised query, principal)` or `()`), `prebuilt_read.etagged`, the `etag_on` fixture and `_tag`, `URLS`, `HEAT` in `tests/admin_perf/test_prebuilt_etag.py`; V250-15 `prebuilt_read.live_view_fingerprint(spec)`, `_G_LIVE`, `_G_VIEWS`; V250-12 `prebuilt_views.view_for`, `views`; V250-11 `fingerprints.read_all`, `prebuilt_on`, `BARS_ROW_KEY`; V250-6b `single_flight.request_key`, `run`; existing `admin_snapshot_repo().put(key, doc, inputs, *, computed_at, stale_inputs)` (writes only when the row is absent or older), `cancel_precision._MEMO`, `_memo_key`, `view_bodies.cancel_precision_body`.
- Produces (final):
  - `prebuilt_read.fingerprint_or_none(spec: ViewSpec | None) -> str | None` — the live view fingerprint, or None for no view or an unreadable one; never raises.
  - `prebuilt_read.tag_fingerprint() -> str | None` — the fingerprint this request's ETag hashed, else None.
  - `prebuilt_read.FingerprintUnavailable(RuntimeError)` — raised by `live_view_fingerprint` once this request's one `read_all` has failed (never a second read).
  - `single_flight.request_key()` — `"<endpoint>?<normalised query>#<principal repr>"`, plus `"#fresh"` for `X-Swingbot-Fresh: 1` (unchanged), else plus `"#fp=<fingerprint>"` when `tag_fingerprint()` is set; otherwise exactly as before.
  - `cancel_precision._memo_key()` — `(plans version, UTC hour, trades generation)` with `ADMIN_PREBUILT_VIEWS=off` or no prebuilt cancel-precision view (exactly as before); `(…, fingerprint_or_none(spec))` with the switch on.

**Why (V250-17 preflight F1/F2; partner 2026-12-01: "Fix both", before any deploy).** V250-17 tags a body with the fingerprint read before the body is built, which is right only when the body is a function of exactly that fingerprint's inputs. Two places break it:

1. *The cancel-precision memo* (`cancel_precision._computed`) keys on plans version, UTC hour and trades generation, but the view also declares `bars` and `account` (`prebuilt_views.py:132`). After a refresher bar write the fingerprint moves, V250-17 answers 200 with the new tag, and the body is the memoised one from up to an hour before; the browser then revalidates that old body as 304 until another input moves. With the switch on, the view's live fingerprint joins the memo key, so a moved fingerprint always rebuilds.
2. *The single-flight follower.* The tag is computed per request above `@single_flight.flight`, and `request_key()` carried no fingerprint, so a request that read F2 could join a leader that began building under F1 and send F1's body tagged F2. The key of a fingerprint-tagged request now carries the fingerprint its tag hashed: an F2 request joins only an F2 flight. `#fresh` and every untagged key stay byte-identical.

Both fixes read nothing new: the memo key and the flight key reuse the one `read_all` memoised on `flask.g`. A failing read is remembered on `g` too, so a sick database costs one failed read per request, the request still answers (no tag, a miss, memo key element `None`, which degrades to today's key), and `ops.admin.prebuilt.fingerprint` logs it.

- [ ] **Step 1: Write the failing tests**

Run `/replicate-prod-db` first unless this session already synced. In `tests/admin_perf/test_prebuilt_etag.py` widen the imports V250-17 wrote: add `import uuid` above `from datetime ...`; make it `from datetime import datetime, timezone`; add `from flask import request` above `import pytest`; make the analytics import `from swingbot.core.analytics import admin_snapshots, fingerprints, view_bodies`. Append:

```python
# --- v250 V250-17b: the fingerprint in the memo and flight keys -------------------------------

CANCEL, STRATEGIES = "/api/v1/cancel-precision", "/api/v1/analytics/strategies"


def _flight_keys(monkeypatch) -> list[str]:
    """Every single-flight key, in request order; the real flight still runs."""
    keys: list[str] = []
    real = single_flight.run

    def run(key, compute):
        keys.append(key)
        return real(key, compute)
    monkeypatch.setattr(single_flight, "run", run)
    return keys


def _move_bars() -> None:
    """A refresher bar write: moves the bars fingerprint and nothing the memo key reads."""
    now = datetime.now(timezone.utc)
    assert admin_snapshot_repo().put(
        fingerprints.BARS_ROW_KEY, {"tickers": 1},
        {"computed_at": now.isoformat(), "signature": uuid.uuid4().hex, "tickers": 1},
        computed_at=now, stale_inputs=False)


def test_a_bars_write_rebuilds_the_cancel_precision_memo(etag_on, monkeypatch):
    """Hole 1 (preflight F2): the memo ignored bars and account, which the view declares."""
    builds: list[int] = []
    real = view_bodies.cancel_precision_body

    def counted(**kw):
        builds.append(1)
        return real(**kw)
    monkeypatch.setattr(view_bodies, "cancel_precision_body", counted)
    first = _tag(etag_on.get(CANCEL))
    _move_bars()
    assert _tag(etag_on.get(CANCEL, headers={"If-None-Match": first})) != first
    assert len(builds) == 2, "a memoised body was served under the newer fingerprint's tag"


def test_a_request_after_an_input_moved_never_joins_the_older_flight(etag_on, admin_app, monkeypatch):
    """Hole 2 (preflight F1): flights are joined by key, so the key must carry the tag's fingerprint."""
    keys = _flight_keys(monkeypatch)
    first = _tag(etag_on.get(HEAT))
    seed_store("trades", gb.trades() + [gb._trade(
        "v250-17b-close", "AAPL", status="win", entry=100.0, shares=1,
        closed_at="2026-11-04T10:00:00+00:00", exit_price=101.0, pnl=1.0)])
    assert _tag(etag_on.get(HEAT)) != first and len(keys) == 2
    assert keys[0] != keys[1], "a newer request would join the older leader's flight"
    spec = next(s for s in pv.views() if s.key == "analytics.heat_grid")
    with admin_app.test_request_context(HEAT):
        live = prebuilt_read.live_view_fingerprint(spec)
    assert keys[1].endswith(f"#fp={live}")


def test_the_flight_key_carries_the_fingerprint_the_tag_hashed(etag_on, admin_app):
    with admin_app.test_request_context(HEAT):
        assert prebuilt_read.tag_fingerprint() is None
        before = single_flight.request_key()
        inputs = prebuilt_read.etag_inputs("analytics.heat_grid", request.args)
        assert prebuilt_read.tag_fingerprint() == inputs[2]
        assert single_flight.request_key() == f"{before}#fp={inputs[2]}"


def test_the_memo_key_ends_with_the_live_view_fingerprint(etag_on, admin_app):
    spec = pv.view_for("analytics.cancel_precision")
    with admin_app.test_request_context(CANCEL):
        key = cancel_precision._memo_key()
        assert len(key) == 4 and key[3] == prebuilt_read.live_view_fingerprint(spec)


def test_with_the_switch_off_both_keys_are_todays(etag_on, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    keys = _flight_keys(monkeypatch)

    def boom(**_kw):
        raise AssertionError("fingerprints read with the switch off")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    assert etag_on.get(HEAT).status_code == 200 and etag_on.get(CANCEL).status_code == 200
    assert keys[0].startswith("api_v1.analytics_heat_grid?#") and keys[1].startswith("api_v1.cancel_precision?#")
    assert all("#fp=" not in k and not k.endswith("#fresh") for k in keys)
    assert [len(k) for k in cancel_precision._MEMO] == [3]


@pytest.mark.parametrize("url, headers", [(HEAT, {"X-Swingbot-Fresh": "1"}),
                                          ("/api/v1/analytics/performance?strategy=RSI", {}),
                                          (STRATEGIES, {})])
def test_a_request_without_a_fingerprint_tag_keeps_todays_flight_key(etag_on, monkeypatch, url, headers):
    keys = _flight_keys(monkeypatch)
    response = etag_on.get(url, headers=headers)
    assert response.status_code == 200 and "ETag" not in response.headers
    assert len(keys) == 1 and "#fp=" not in keys[0]
    assert keys[0].endswith("#fresh") == bool(headers)


def test_a_failing_fingerprint_read_fails_nothing_and_is_read_once(etag_on, monkeypatch):
    keys = _flight_keys(monkeypatch)
    reads: list[int] = []

    def boom(**_kw):
        reads.append(1)
        raise RuntimeError("db down")
    monkeypatch.setattr(fingerprints, "read_all", boom)
    for url in (CANCEL, HEAT):
        reads.clear()
        response = etag_on.get(url)
        assert response.status_code == 200 and "ETag" not in response.headers, url
        assert reads == [1], url
    assert all("#fp=" not in k for k in keys)
    assert [k[3] for k in cancel_precision._MEMO] == [None]


@pytest.mark.parametrize("url", [CANCEL, HEAT])
def test_the_keys_cost_no_fingerprint_read_beyond_the_tags(etag_on, monkeypatch, url):
    reads: list[int] = []
    real = fingerprints.read_all

    def read_all(**kw):
        reads.append(1)
        return real(**kw)
    monkeypatch.setattr(fingerprints, "read_all", read_all)
    _tag(etag_on.get(url))
    assert reads == [1]
```

In `tests/admin/test_api_v1_cancel_precision.py` replace `test_the_memo_key_carries_the_utc_hour_and_the_trades_generation` (it calls `_memo_key()` outside a request, where the switch-on key would be four long):

```python
def test_the_memo_key_carries_the_utc_hour_and_the_trades_generation(module, repo, monkeypatch):
    """With ADMIN_PREBUILT_VIEWS=off the key is today's three; v250 V250-17b adds the view
    fingerprint with the switch on (tests/admin_perf/test_prebuilt_etag.py)."""
    from swingbot import config
    from swingbot.core.infra import store_generation
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    version, hour, generation = module._memo_key()
    assert version == repo.version()
    assert len(hour) == 13 and hour[10] == "T"      # "YYYY-MM-DDTHH"
    assert generation == store_generation.generation("trades")
```

- [ ] **Step 2: Run them to see them fail**

Run: `python -m pytest tests/admin_perf/test_prebuilt_etag.py tests/admin/test_api_v1_cancel_precision.py -n 0 -q`
Expected: FAIL — the two hole tests with their messages (`a memoised body was served under the newer fingerprint's tag`, `a newer request would join the older leader's flight`); `test_the_flight_key_carries_the_fingerprint_the_tag_hashed` with `AttributeError: ... no attribute 'tag_fingerprint'`; `test_the_memo_key_ends_with_the_live_view_fingerprint` (length 3); `test_a_failing_fingerprint_read_fails_nothing_and_is_read_once` (`reads == [1, 1]`: the tag and `serve` each read). The switch-off, untagged-key and reads-once tests and every V250-17 test pass already. If either hole test passes here, stop and report: the hole is not where the preflight put it.

- [ ] **Step 3: One read per request, failures included, in `prebuilt_read.py`**

Add to the module docstring: "v250 V250-17b: ``read_all`` runs at most once per request, a failure included (``FingerprintUnavailable`` afterwards), and ``etag_inputs`` records the fingerprint its tag hashes, which ``single_flight.request_key`` and the cancel-precision memo key reuse." Below `_G_STATE` add `_G_FAILED = "_v250_live_failed"` and `_G_TAG_FP = "_v250_tag_fingerprint"`, then replace `live_view_fingerprint` with:

```python
class FingerprintUnavailable(RuntimeError):
    """This request's one fingerprint read already failed; it is not retried in the request."""


def _live() -> dict[str, str]:
    """This request's live fingerprints: one ``read_all`` per request, a failure remembered too."""
    live = g.get(_G_LIVE)
    if live is not None:
        return live
    if g.get(_G_FAILED):
        raise FingerprintUnavailable("the live fingerprints failed to read earlier in this request")
    try:
        live = fingerprints.read_all()
    except Exception:
        setattr(g, _G_FAILED, True)
        raise
    setattr(g, _G_LIVE, live)
    return live


def live_view_fingerprint(spec: ViewSpec) -> str:
    """The view's live fingerprint: the value ``build_view`` stamps. Read once per request."""
    memo = g.setdefault(_G_VIEWS, {})
    if spec.key not in memo:
        live = _live()
        memo[spec.key] = fingerprints.combine(
            spec.inputs, live, fingerprints.scope_token(spec.scope, berlin_date=live["berlin_date"]))
    return memo[spec.key]


def fingerprint_or_none(spec: ViewSpec | None) -> str | None:
    """``live_view_fingerprint(spec)``; None for no view or an unreadable fingerprint. Never raises."""
    if spec is None:
        return None
    try:
        return live_view_fingerprint(spec)
    except Exception as exc:
        swallowed(log, "ops.admin.prebuilt.fingerprint", exc)
        return None


def tag_fingerprint() -> str | None:
    """The fingerprint this request's ETag hashed (``etag_inputs``), else None."""
    return g.get(_G_TAG_FP)
```

Replace V250-17's `etag_inputs` body after its `spec is None` return:

```python
    fingerprint = live_view_fingerprint(spec)
    inputs = (route_key, build_identity.build_version(), fingerprint,
              conditional.normalised_query(args), conditional._principal())
    setattr(g, _G_TAG_FP, fingerprint)      # V250-17b: the flight key carries what the tag hashes
    return inputs
```

The slot is set only after the whole tuple is built, so a request whose tag failed keeps today's flight key. `_stored`'s `try` already turns `FingerprintUnavailable` into a miss, and `compute_etag`'s `try` into no tag.

- [ ] **Step 4: The fingerprint in the flight key (`single_flight.py`)**

Add `from . import prebuilt_read` after `from . import ApiError` (no cycle: `prebuilt_read` imports `conditional`, never `single_flight`). In the module docstring make the first sentence "Concurrent requests with one key (endpoint + normalised query + principal, plus the prebuilt view's fingerprint when the request carries a fingerprint ETag, v250 V250-17b) wait for the first request's build." Replace `request_key`:

```python
def request_key() -> str:
    """``<endpoint>?<normalised query>#<principal repr>``, plus ``#fresh`` when the request sends
    ``X-Swingbot-Fresh: 1`` (a forced-fresh request builds alone), else plus ``#fp=<fingerprint>``
    when this request's ETag hashed a prebuilt view's fingerprint (V250-17b: a request that read a
    newer fingerprint never joins an older leader's build and tags its body)."""
    key = f"{request.endpoint}?{normalised_query(request.args)}#{_principal()!r}"
    if request.headers.get(FRESH_HEADER) == "1":
        return key + "#fresh"
    fingerprint = prebuilt_read.tag_fingerprint()
    return key if fingerprint is None else f"{key}#fp={fingerprint}"
```

- [ ] **Step 5: The fingerprint in the cancel-precision memo key (`cancel_precision.py`)**

Change the import to `from swingbot.core.analytics import fingerprints, prebuilt_views, view_bodies`. In the module docstring replace "The memo recomputes at most hourly or on any plan write" with "The memo recomputes at most hourly, on any plan write, and (with `ADMIN_PREBUILT_VIEWS` on, v250 V250-17b) whenever the view's live fingerprint moves, so a body tagged with a fingerprint is built from its bars and account inputs". Add above `_memo_key` and replace its `return`:

```python
def _view_fingerprint() -> tuple:
    """V250-17b: ``()`` with the switch off or no prebuilt cancel-precision view (the key is then
    today's three); else ``(live view fingerprint,)``, ``(None,)`` when it cannot be read."""
    if not fingerprints.prebuilt_on():
        return ()
    spec = prebuilt_views.view_for("analytics.cancel_precision")
    return () if spec is None else (prebuilt_read.fingerprint_or_none(spec),)


def _memo_key() -> tuple:
    """(plans version, UTC hour, trades generation[, view fingerprint]). The generation moves on
    every plans NOTIFY, so a write committed under an older updated_at stamp, which leaves
    version() unchanged (v218 V218-1), still invalidates the memo."""
    from swingbot.core.db.repositories.plans import plans_repo
    from swingbot.core.infra import store_generation
    hour = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    return (plans_repo().version(), hour, store_generation.generation("trades")) + _view_fingerprint()
```

`_computed` is unchanged: it runs inside the leader's request, after the tag's read, so the fingerprint comes from the `g` memo.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python -m pytest tests/admin_perf/test_prebuilt_etag.py tests/admin_perf/test_single_flight.py tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_dashboard_prebuilt.py tests/admin_perf/test_conditional_routes.py tests/admin/test_api_v1_cancel_precision.py -n 0 -q`, then `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py`
Expected: all PASS; `test_request_key_is_endpoint_sorted_query_and_principal` and `test_a_forced_fresh_request_never_joins_a_normal_flight` unchanged. A reads test that counts two reads means a caller bypassed `_live` or the `g` memo: find it, never loosen the count. `python scripts/dev/complexity_gate.py` exits 0.

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/prebuilt_read.py swingbot/admin/api_v1/single_flight.py swingbot/admin/api_v1/cancel_precision.py tests/admin_perf/test_prebuilt_etag.py tests/admin/test_api_v1_cancel_precision.py
git commit -m "fix(v250): the live view fingerprint in the memo and flight keys (V250-17b)"
```

