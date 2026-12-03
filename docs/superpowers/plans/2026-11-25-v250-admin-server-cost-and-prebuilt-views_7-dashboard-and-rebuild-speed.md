# v250 Part 7 — Dashboard lifecycle cost and the rebuild pass (V250-20..V250-23)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B7.16 is this part's design.
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation` and Handoff 32 apply to every task here.

Why this part exists: V250-19's first complete run on production (2026-12-03) missed two goals. Goal 3: the stored-hit `/dashboard` took 1682 ms median against 200 ms. Goal 4: a full rebuild pass took 122 s and close-to-rebuilt 124 s against 120 s (12 full bursts ranged 105–135 s). The partner kept v250 open to fix both here (Handoff 32). Every response body and stored document stays byte-identical; the fingerprint and `StaleBuild` rules of Handoffs 22–31 are untouched.

Implementation runs in a **fresh worktree from `main`** (the old v250 worktree holds another session's uncommitted edits: never touch it). Never stage the untracked v262/v263 plan files another session left on `main`.

# Phase C — Dashboard stored hit under 200 ms

### Task V250-20: Lifecycle counts read their inputs once and never rank or serialise plans

**Model:** sonnet — a behaviour-preserving extraction across two admin modules, pinned by the existing goldens plus four new route tests.

**Files:**
- Modify: `swingbot/admin/queries.py` (new `plan_counts`; `_plan_rows` calls it)
- Modify: `swingbot/admin/api_v1/dashboard.py` (`_lifecycle_counts`, new `_lifecycle_basis`, `live_overlay`)
- Create: `tests/admin_perf/test_dashboard_lifecycle.py`

**Interfaces:**
- Consumes: `queries._plan_rows` (`swingbot/admin/queries.py:62`), `api_v1.trades.build_rows(trades: list[dict] | None = None) -> list[dict]` (`trades.py:827`), `dashboard._closed_row_in_scope(row, mode, window)` (`dashboard.py:113`), `PlanStore().all()`.
- Produces: `queries.plan_counts(plans: list) -> dict` (status → count in `_ALL_PLAN_STATUSES` key order; PENDING/ACTIVE/PARTIAL all-time, CLOSED/CANCELLED only when the last `status_history` stamp is today in Berlin — exactly `_plan_rows()["counts"]`); `dashboard._lifecycle_basis(all_trades: list[dict]) -> tuple[dict, list[dict]] | None` (`(plan_counts, rows)`; `None` when either read raises); `dashboard._lifecycle_counts(mode: str, basis: tuple[dict, list[dict]] | None, window: ClosedWindow | None = None) -> dict` (was `(mode, all_trades, window=None)`). V250-21 replaces `build_rows` inside `_lifecycle_basis` and edits this task's test module.

Why (verified against the code and `logs/v250-acceptance/profile_dash.txt`): `_lifecycle_counts` (`dashboard.py:125-165`) calls `_plan_rows()` and keeps only `["counts"]`, but `_plan_rows` first ranks every plan (`rank_plans`) and turns each into a dict (`plan_to_dict`, a `dataclasses.asdict`) with a `follow_score` — 1287 plans, 78 % of a warm stored-hit `mode=today` request (4.29 s of 5.41 s profiled). With `mode=all` or `range` (`dashboard_ledger.TODAY_BLOCK_MODES`) `live_overlay` calls `_lifecycle_counts` a second time for the `today` block, so the ranking, `PlanStore().all()` and `build_rows` all run twice. The counts read only `p.status` and `p.status_history`. After this task the counts loop runs over `PlanStore().all()` once per request and `build_rows` runs once per request; rows and counts are computed exactly as before, so every body is byte-identical (goldens `dashboard`, `dashboard_today`; `test_today_block.py`).

Before starting: run `/replicate-prod-db` (the tests reach Postgres), in the fresh worktree from `main`.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_perf/test_dashboard_lifecycle.py`:

```python
"""v250 V250-20/V250-21: the Dashboard's lifecycle strips read their inputs once per request and
never rank or serialise plans (spec § B7.16). Bodies stay byte-identical: the goldens in
test_golden_endpoints.py and test_today_block.py pin them."""
from __future__ import annotations

import importlib

import pytest

PATHS = ("/api/v1/dashboard", "/api/v1/dashboard?mode=today", "/api/v1/dashboard?mode=all")


def _boom(*_args, **_kwargs):
    raise AssertionError("the Dashboard ranked or serialised the plans")


def test_plan_counts_equal_the_plans_board_counts(golden_seed, frozen_clock):
    queries = importlib.import_module("swingbot.admin.queries")
    from swingbot.core.planning.plan_store import PlanStore
    counts = queries.plan_counts(PlanStore().all())
    assert counts == queries._plan_rows()["counts"]
    assert list(counts) == list(queries._ALL_PLAN_STATUSES)


@pytest.mark.parametrize("path", PATHS)
def test_the_lifecycle_counts_never_rank_or_serialise_plans(golden_seed, frozen_clock, logged_in,
                                                            monkeypatch, path):
    before = logged_in.get(path).get_json()
    monkeypatch.setattr("swingbot.admin.queries._ranked_plan_rows", _boom)
    monkeypatch.setattr("swingbot.admin.queries.plan_to_dict", _boom)
    after = logged_in.get(path).get_json()
    assert after["lifecycle"] != {}
    assert after == before


def test_mode_all_reads_the_lifecycle_inputs_once(golden_seed, frozen_clock, logged_in, monkeypatch):
    queries = importlib.import_module("swingbot.admin.queries")
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    real_counts, real_rows = queries.plan_counts, trades_api.build_rows
    seen: list[str] = []
    monkeypatch.setattr(queries, "plan_counts", lambda plans: seen.append("counts") or real_counts(plans))
    monkeypatch.setattr(trades_api, "build_rows",
                        lambda trades=None: seen.append("rows") or real_rows(trades))
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert sorted(seen) == ["counts", "rows"]
    assert body["lifecycle"] != {} and body["today"]["lifecycle"] != {}


def test_a_failing_lifecycle_read_blanks_both_strips_and_nothing_else(golden_seed, frozen_clock,
                                                                      logged_in, monkeypatch):
    whole = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    monkeypatch.setattr("swingbot.admin.api_v1.trades.build_rows", _boom)
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert body["lifecycle"] == {} and body["today"]["lifecycle"] == {}
    rest = ("lifecycle", "today")
    assert {k: v for k, v in body.items() if k not in rest} == {k: v for k, v in whole.items() if k not in rest}
    assert body["today"]["realized"] == whole["today"]["realized"]
```

The `api_v1` modules are never reloaded by `admin_app` (`_RELOAD_MODULES` leaves them out), and the string targets resolve after the fixtures ran, so every patch reaches the module the request uses.

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_lifecycle.py`
Expected: FAIL — `test_plan_counts_equal_the_plans_board_counts` and `test_mode_all_reads_the_lifecycle_inputs_once` with `AttributeError: ... has no attribute 'plan_counts'`; the three `never_rank_or_serialise` cases on `assert after["lifecycle"] != {}` (today's `_lifecycle_counts` swallows the `AssertionError` and blanks the strip). `test_a_failing_lifecycle_read_blanks_both_strips_and_nothing_else` already passes: it pins today's failure behaviour.

- [ ] **Step 3: Extract `plan_counts` in `swingbot/admin/queries.py`**

Replace `_plan_rows` (lines 62-82) with these two functions:

```python
def plan_counts(plans: list) -> dict:
    """The lifecycle strip's per-status plan counts over ``plans``: PENDING/ACTIVE/PARTIAL
    all-time, CLOSED/CANCELLED only when their last ``status_history`` stamp is today in Berlin.
    ``_plan_rows`` and the Dashboard (v250 V250-20) share it, so the Dashboard counts without
    ranking or serialising a single plan."""
    counts = {s: 0 for s in _ALL_PLAN_STATUSES}
    for p in plans:
        if p.status in (PlanStatus.CLOSED, PlanStatus.CANCELLED):
            last_at = p.status_history[-1]["at"] if p.status_history else None
            if not _is_today_berlin(last_at):
                continue  # only today's closes/cancels count toward the strip
        counts[p.status] = counts.get(p.status, 0) + 1
    return counts


def _plan_rows(status: str | None = None, level: int | None = None,
               badge: str | None = None, ticker: str | None = None) -> dict:
    """Shared by the Plans board page (this task) and /api/plans (api.py
    imports this function instead of keeping its own copy). Counts are
    always computed from the UNFILTERED set (Task C15 refines this
    further to scope CLOSED/CANCELLED counts to "today")."""
    all_plans = PlanStore().all()
    counts = plan_counts(all_plans)

    rows = _ranked_plan_rows(all_plans)
    if status:
        rows = [r for r in rows if r["status"] == status]
    if level:
        rows = [r for r in rows if r["confidence_level"] == level]
    if badge:
        rows = [r for r in rows if r["badge"] == badge]
    if ticker:
        needle = ticker.strip().upper()
        rows = [r for r in rows if needle in r["ticker"].upper()]
    return {"plans": rows, "counts": counts}
```

- [ ] **Step 4: Read the basis once in `swingbot/admin/api_v1/dashboard.py`**

Replace `_lifecycle_counts` (lines 125-165) with:

```python
def _lifecycle_basis(all_trades: list[dict]) -> tuple[dict, list[dict]] | None:
    """The plan counts and the Closed table's rows both lifecycle strips count, read once per
    request (v250 V250-20: ``mode=all``/``range`` count a second, ``today`` strip from the same
    reads). None when either read fails: this is the landing page, and one blank strip is better
    than a 500 for the other nine figures."""
    try:
        from swingbot.admin.queries import plan_counts
        from swingbot.core.planning.plan_store import PlanStore
        from .trades import build_rows

        return plan_counts(PlanStore().all()), build_rows(all_trades)
    except Exception as exc:
        swallowed(log, "admin.lifecycle_basis", exc, level=logging.DEBUG)
        return None


def _lifecycle_counts(mode: str, basis: tuple[dict, list[dict]] | None,
                      window: ClosedWindow | None = None) -> dict:
    """The five plan-lifecycle counts the Jinja dashboard's strip showed.

    SR53. PENDING/ACTIVE/PARTIAL are all-time -- `queries.plan_counts` counts
    them that way, so those three are projected from it unchanged.

    CLOSED/CANCELLED are NOT projected from the plan counts: those count
    PLANS only, by `status_history`'s own timestamp, which is two different
    things from what the Dashboard's own Closed table (and the Trades
    collection behind it, `trades.build_rows`) shows -- a plan-only count
    misses legacy trades that never had a plan at all, and a `status_history`
    timestamp is a different clock than the trade's own `closed_at`
    (`trades._terminal_at`). So CLOSED/CANCELLED are counted from the Closed
    table's rows instead -- the exact same rows and the exact same `today`
    flag the Closed table's own query uses. `mode` selects between them the
    same way `today` is bound in trade-group.ts: 'all' counts every close
    ever, anything else counts only today's.
    v181: with a window, CLOSED/CANCELLED rows count when their terminal
    time falls inside it, using the same rule as the Closed table.

    ``basis`` is `_lifecycle_basis`'s reading; None (a failed read) gives an
    empty dict, never a raise.
    """
    if basis is None:
        return {}
    try:
        status_counts, rows = basis
        counts = dict(status_counts)
        for status in ("CLOSED", "CANCELLED"):
            counts[status] = sum(
                1 for r in rows
                if r["status"] == status and _closed_row_in_scope(r, mode, window))
        return counts
    except Exception:
        return {}
```

In `live_overlay` (line ~369), read the basis once, just before the `overlay = {` literal, and pass it to both calls (only the three marked lines change):

```python
    keep = _keep(mode, window)
    basis = _lifecycle_basis(all_raw)                                   # new
    overlay = {
        "account_balance": account_cfg.get("balance"), **open_figures, **_risk_figures(all_raw),
        "equity_30d": _equity_30d(),
        "position_premium": dash.build_sizing_note(account_cfg),
        "lifecycle": _lifecycle_counts(mode, basis, window),            # was (mode, all_raw, window)
        "default_expiry_bars": DEFAULT_EXPIRY_BARS,
        "scope": _scope_echo(mode, window),
        "_open_missing": open_missing,
        "_order": {t.get("id"): n for n, t in enumerate(all_raw)},
        "_legs": {"main": dl.leg_records(main_open, keep),
                  "weak": dl.leg_records([t for t in still_open if is_weak(t)], keep)},
    }
    if mode in _TODAY_BLOCK_MODES:
        overlay["_legs"]["today_main"] = dl.leg_records(main_open, dl.mode_keep("today", dl.berlin_date()))
        overlay["_today_lifecycle"] = _lifecycle_counts("today", basis)  # was ("today", all_raw)
    return overlay
```

At the top of `dashboard.py` add `import logging` beside the other stdlib imports, `from swingbot.core.infra.swallowed import swallowed` beside the `swingbot` imports, and `log = logging.getLogger(__name__)` after the imports (the module has no logger yet). The new handler is tagged: `tests/infra/test_swallowed_ratchet.py` counts untagged `except Exception` handlers repo-wide against a fixed `BASELINE`, and `_lifecycle_counts` keeps the one untagged handler it had, so the count is unchanged. `DEBUG` keeps the landing page's log as quiet as before (the old handler logged nothing).

Check: `git grep -n "_lifecycle_counts(" -- swingbot tests` shows the definition and these two call sites only.

- [ ] **Step 5: Run the new tests, the goldens and the existing Dashboard tests**

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_lifecycle.py
python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py
python scripts/dev/testrun.py file tests/admin_perf/test_today_block.py
python scripts/dev/testrun.py file tests/admin_perf/test_budgets.py
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_compose.py
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_prebuilt.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_dashboard.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
git grep -ln "_plan_rows\|api/v1/plans" -- tests/admin
python scripts/dev/complexity_gate.py
```
Expected: every file `0 failed`, `0 xfailed` (also each file the `git grep` names: the Plans board's tests, which pin `_plan_rows`); the goldens `dashboard` and `dashboard_today` byte-identical (a failing golden means the code is fixed, never the golden); `complexity_gate.py` exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/admin/queries.py swingbot/admin/api_v1/dashboard.py tests/admin_perf/test_dashboard_lifecycle.py
git commit -m "perf(admin): Dashboard lifecycle counts read plans once and never rank or serialise them (V250-20)"
```

### Task V250-21: Lifecycle counts read row marks, not the Closed table's rows

**Model:** sonnet — a shared join extracted from `build_rows` plus a three-field projection of it, pinned to the full rows by a parity test on every row shape.

**Files:**
- Modify: `swingbot/admin/api_v1/trades.py` (new `_join`, `_plan_mark`, `_leg_mark`, `_plan_marks`, `_trade_mark`, `lifecycle_marks`; `build_rows` uses `_join`)
- Modify: `swingbot/admin/api_v1/dashboard.py` (`_lifecycle_basis` and `_lifecycle_counts`' docstring only)
- Create: `tests/admin_perf/test_lifecycle_marks.py`
- Modify: `tests/admin_perf/test_dashboard_lifecycle.py` (V250-20's module: two tests retargeted, one added)

**Interfaces:**
- Consumes: V250-20's `dashboard._lifecycle_basis(all_trades) -> tuple[dict, list[dict]] | None` and `_lifecycle_counts(mode, basis, window=None)`; `trades.py` helpers `_terminal_at(plan, trade)` (`:249`), `_in_today_scope(status, closed_at)` (`:209`), `_leg_closed_at(plan, trade, leg, leg_index)` (`:522`), constants `_LEGACY_STATUS` (`:66`), `_UNFILLED_TERMINAL` (`:75`); the row builders it mirrors, `_row_from_plan` (`:281`, `status` `:304`, `closed_at` `:289-296`/`:370`, `today` `:375`), `_row_from_leg` (`:566`, `:585`, `:611`, `:618`), `_expand_plan_row` (`:632`), `_row_from_trade` (`:654`, `:663`, `:725-729`).
- Produces: `trades.lifecycle_marks(trades: list[dict]) -> list[dict]` — one `{"status", "closed_at", "today"}` dict per `build_rows(trades)` row, same order, same values; reads `PlanStore().records()` only (no journal, no follow scores, no `plan_view`). `trades._join(plans: list[dict], trades: list[dict]) -> tuple[list[tuple[dict, dict | None]], list[dict]]` (each plan with the last trade naming it, then the trades no plan claimed). `_lifecycle_basis` returns `(plan_counts, lifecycle_marks(all_trades))`.

Why (spec § B7.16, `logs/v250-acceptance/profile_dash.txt`): after V250-20 the largest remaining cost of a stored-hit Dashboard is `build_rows` (0.70 s of 5.41 s profiled on `mode=today`, about 250 ms unprofiled): it builds the full Trades-page row for every plan and leg — `plan_view`, sizing, runner cells — reads the journal for `has_note` and scores every plan for `follow_score`, yet the lifecycle strip reads three fields of each row: `status`, `closed_at` and `today` (`_closed_row_in_scope`). `lifecycle_marks` computes exactly those three, through the same join and the same helpers, so the counts cannot drift from the Closed table: the join is shared code, the per-row fields come from the same `_terminal_at`/`_leg_closed_at`/`_in_today_scope` calls, and `test_lifecycle_marks.py` pins marks to rows on every shape. One behaviour edge, accepted (Handoff 32): a plan record so malformed that building its full row raises used to blank the whole strip; its marks still count.

Before starting: run `/replicate-prod-db` (the tests reach Postgres), in the same worktree as V250-20, after V250-20's commit.

- [ ] **Step 1: Write the failing parity tests**

Create `tests/admin_perf/test_lifecycle_marks.py`:

```python
"""v250 V250-21: `trades.lifecycle_marks` equals each `build_rows` row's status, closed_at and
today flag, in order, on every row shape the join produces (spec § B7.16)."""
from __future__ import annotations

import importlib

import pytest

from tests.admin.test_api_v1_trades import _OLD_ISO, _plan, _today_iso, _trade
from tests.store_seed import seed_store

KEYS = ("status", "closed_at", "today")


def _pid(n: int) -> str:
    return f"{n:08d}-1111-4111-8111-111111111111"


def _tid(n: int) -> str:
    return f"t{n:015d}"


def _leg(closed_at: str | None = None, exit_price: float = 110.0) -> dict:
    leg = {"fraction": 0.5, "exit_price": exit_price, "r": 1.5, "reason": "tp1"}
    if closed_at:
        leg["closed_at"] = closed_at
    return leg


def _book() -> tuple[list[dict], list[dict]]:
    """Every shape the join produces: unfilled and filled plans, today's and older terminals,
    a cancel with no history, scale-outs with and without leg stamps, a closed plan whose trade
    is gone, legacy trades of each status, an orphan, and two trades naming one plan."""
    today, old = _today_iso(), _OLD_ISO
    plans: list[dict] = []
    trades: list[dict] = []

    def plan(n, status, *, history=(), legs=(), trade_status=None, trade_closed=None):
        p = _plan(_pid(n), status=status)
        p["status_history"] = [{"status": s, "at": at} for s, at in history]
        p["legs_realized"] = list(legs)
        plans.append(p)
        if trade_status:
            t = _trade(_tid(n), plan_id=p["plan_id"], status=trade_status)
            t["closed_at"] = trade_closed
            trades.append(t)

    plan(1, "PENDING")
    plan(2, "ACTIVE", trade_status="open")
    plan(3, "CLOSED", history=[("CLOSED", today)], trade_status="win", trade_closed=today)
    plan(4, "CLOSED", history=[("CLOSED", old)], trade_status="loss", trade_closed=old)
    plan(5, "CANCELLED", history=[("CANCELLED", today)])
    plan(6, "CANCELLED", history=[("CANCELLED", old)])
    plan(7, "CANCELLED")
    plan(8, "PARTIAL", history=[("PARTIAL", today)], legs=[_leg(today)], trade_status="open")
    plan(9, "CLOSED", history=[("PARTIAL", old), ("CLOSED", today)], legs=[_leg(), _leg(None, 104.0)],
         trade_status="win", trade_closed=today)
    plan(10, "CLOSED", history=[("CLOSED", today)])
    plan(11, "PARTIAL", legs=[_leg()])
    legacy = [_trade(_tid(20), status="win"), _trade(_tid(21), status="open"),
              _trade(_tid(22), status="loss"), _trade(_tid(23), status="closed")]
    legacy[0]["closed_at"] = today
    orphan = _trade(_tid(24), plan_id=_pid(99), status="win")
    orphan["closed_at"] = today
    second = _trade(_tid(25), plan_id=_pid(4), status="win")
    second["closed_at"] = today
    return plans, trades + legacy + [orphan, second]


@pytest.fixture
def crafted(admin_app):
    plans, trades = _book()
    seed_store("plans", plans)
    seed_store("trades", trades)


def _rows_and_marks() -> tuple[list[dict], list[dict]]:
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    from swingbot.core.tracking.performance import TradeLog
    book = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    rows = [{k: r[k] for k in KEYS} for r in trades_api.build_rows(book)]
    return rows, trades_api.lifecycle_marks(book)


def test_marks_equal_the_rows_on_every_row_shape(crafted):
    rows, marks = _rows_and_marks()
    assert marks == rows
    assert len(rows) == 19     # 7 plain plans, 2+2+1+2 scale-out/gone-trade rows, 4 legacy, 1 orphan
    assert {m["status"] for m in marks} == {"PENDING", "ACTIVE", "PARTIAL", "CLOSED", "CANCELLED"}
    terminal = [m for m in marks if m["status"] in ("CLOSED", "CANCELLED")]
    assert any(m["today"] for m in terminal) and any(not m["today"] for m in terminal)


def test_marks_equal_the_rows_on_the_golden_book(golden_seed, frozen_clock):
    rows, marks = _rows_and_marks()
    assert rows and marks == rows


def test_an_empty_book_has_no_marks(admin_app):
    seed_store("plans", [])
    seed_store("trades", [])
    assert _rows_and_marks() == ([], [])


def test_marks_never_build_rows_read_the_journal_or_score_plans(crafted, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("lifecycle_marks built a row")
    rows, marks = _rows_and_marks()
    for name in ("_row_from_plan", "_row_from_leg", "_row_from_trade", "_noted_ids",
                 "_attach_follow_scores"):
        monkeypatch.setattr(f"swingbot.admin.api_v1.trades.{name}", boom)
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    from swingbot.core.tracking.performance import TradeLog
    assert trades_api.lifecycle_marks(TradeLog().get_trades(status=None, limit=None,
                                                            sort_by="opened_at")) == marks
```

If `build_rows` raises on one of `_book()`'s shapes on unchanged code, that shape is not one production can hold: remove it from `_book()`, adjust the `19`, and name it in the commit message.

- [ ] **Step 2: Retarget V250-20's tests at the marks**

In `tests/admin_perf/test_dashboard_lifecycle.py`, replace `test_mode_all_reads_the_lifecycle_inputs_once` and `test_a_failing_lifecycle_read_blanks_both_strips_and_nothing_else`, and add `test_the_dashboard_never_builds_the_closed_table_rows`:

```python
def test_mode_all_reads_the_lifecycle_inputs_once(golden_seed, frozen_clock, logged_in, monkeypatch):
    queries = importlib.import_module("swingbot.admin.queries")
    trades_api = importlib.import_module("swingbot.admin.api_v1.trades")
    real_counts, real_marks = queries.plan_counts, trades_api.lifecycle_marks
    seen: list[str] = []
    monkeypatch.setattr(queries, "plan_counts", lambda plans: seen.append("counts") or real_counts(plans))
    monkeypatch.setattr(trades_api, "lifecycle_marks",
                        lambda trades: seen.append("marks") or real_marks(trades))
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert sorted(seen) == ["counts", "marks"]
    assert body["lifecycle"] != {} and body["today"]["lifecycle"] != {}


def test_a_failing_lifecycle_read_blanks_both_strips_and_nothing_else(golden_seed, frozen_clock,
                                                                      logged_in, monkeypatch):
    whole = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    monkeypatch.setattr("swingbot.admin.api_v1.trades.lifecycle_marks", _boom)
    body = logged_in.get("/api/v1/dashboard?mode=all").get_json()
    assert body["lifecycle"] == {} and body["today"]["lifecycle"] == {}
    rest = ("lifecycle", "today")
    assert {k: v for k, v in body.items() if k not in rest} == {k: v for k, v in whole.items() if k not in rest}
    assert body["today"]["realized"] == whole["today"]["realized"]


@pytest.mark.parametrize("path", PATHS)
def test_the_dashboard_never_builds_the_closed_table_rows(golden_seed, frozen_clock, logged_in,
                                                          monkeypatch, path):
    before = logged_in.get(path).get_json()
    monkeypatch.setattr("swingbot.admin.api_v1.trades.build_rows", _boom)
    after = logged_in.get(path).get_json()
    assert after["lifecycle"] != {}
    assert after == before
```

- [ ] **Step 3: Run them to verify they fail**

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_lifecycle_marks.py
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_lifecycle.py
```
Expected: FAIL — every `test_lifecycle_marks.py` case with `AttributeError: ... has no attribute 'lifecycle_marks'`; in `test_dashboard_lifecycle.py` the two retargeted tests (no `lifecycle_marks`) and the three `never_builds_the_closed_table_rows` cases (`after["lifecycle"] == {}`: the strip still builds rows).

- [ ] **Step 4: Share the join and add the marks in `swingbot/admin/api_v1/trades.py`**

Insert above `build_rows` (line ~827):

```python
def _join(plans: list[dict], trades: list[dict]) -> tuple[list[tuple[dict, dict | None]], list[dict]]:
    """build_rows' join: each plan with its trade (the last trade naming it), then the trades no
    plan claimed -- legacy v1, or an orphan whose plan is gone. Shared with `lifecycle_marks`
    (v250 V250-21), so the Dashboard's counts and the Closed table walk the same rows."""
    by_plan_id: dict[str, dict] = {}
    for t in trades:
        pid = t.get("plan_id")
        if pid:
            by_plan_id[pid] = t
    # Structural: a trade cannot be emitted twice because it is only
    # reached when its plan_id matched nothing above.
    claimed = {p.get("plan_id") for p in plans}
    unclaimed = [t for t in trades if not t.get("plan_id") or t.get("plan_id") not in claimed]
    return [(p, by_plan_id.get(p.get("plan_id"))) for p in plans], unclaimed


def _plan_mark(plan: dict, trade: dict | None) -> dict:
    """`_row_from_plan`'s status, closed_at and today, without building the row."""
    status = plan.get("status")
    closed_at = (trade or {}).get("closed_at")
    if not trade and status in _UNFILLED_TERMINAL:
        closed_at = _terminal_at(plan, None)
    return {"status": status, "closed_at": closed_at,
            "today": _in_today_scope(status, _terminal_at(plan, trade))}


def _leg_mark(plan: dict, trade: dict, leg: dict, leg_index: int) -> dict:
    """`_row_from_leg`'s status, closed_at and today."""
    closed_at = _leg_closed_at(plan, trade, leg, leg_index)
    return {"status": "CLOSED", "closed_at": closed_at, "today": _in_today_scope("CLOSED", closed_at)}


def _plan_marks(plan: dict, trade: dict | None) -> list[dict]:
    """`_expand_plan_row`'s rows as marks: one per realized leg, plus the remainder while the plan
    is not CLOSED; a plan that never scaled out is its one row."""
    legs = plan.get("legs_realized") or []
    if not legs:
        return [_plan_mark(plan, trade)]
    t = trade or {}
    marks = [_leg_mark(plan, t, leg, i) for i, leg in enumerate(legs)]
    if plan.get("status") != "CLOSED":
        marks.append(_plan_mark(plan, trade))
    return marks


def _trade_mark(t: dict) -> dict:
    """`_row_from_trade`'s status, closed_at and today."""
    status = _LEGACY_STATUS.get(t.get("status"), "CLOSED")
    return {"status": status, "closed_at": t.get("closed_at"),
            "today": _in_today_scope(status, t.get("closed_at"))}


def lifecycle_marks(trades: list[dict]) -> list[dict]:
    """Each ``build_rows(trades)`` row's ``status``, ``closed_at`` and ``today``, in its order,
    without building the rows (v250 V250-21): the Dashboard's lifecycle strips read only these.
    Same join and same helpers as the rows; tests/admin_perf/test_lifecycle_marks.py pins the
    two equal on every row shape. Reads the plans only: no journal, no follow scores."""
    pairs, unclaimed = _join(PlanStore().records(), trades)
    marks = [mark for plan, trade in pairs for mark in _plan_marks(plan, trade)]
    return marks + [_trade_mark(t) for t in unclaimed]
```

Replace `build_rows`' body (keep its docstring) so it walks `_join`:

```python
    plans = PlanStore().records()
    if trades is None:
        trades = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    noted = _noted_ids()

    pairs, unclaimed = _join(plans, trades)
    rows = []
    for plan, trade in pairs:
        rows.extend(_expand_plan_row(plan, trade, noted))
    _attach_follow_scores(rows, plans)
    rows += [_row_from_trade(t, noted) for t in unclaimed]
    return rows
```

The store reads keep their order (plans, trades when not given, the journal), so `build_rows` and `/api/v1/trades` are unchanged.

- [ ] **Step 5: The Dashboard counts from the marks (`swingbot/admin/api_v1/dashboard.py`)**

In `_lifecycle_basis`, swap the import and the call:

```python
    try:
        from swingbot.admin.queries import plan_counts
        from swingbot.core.planning.plan_store import PlanStore
        from .trades import lifecycle_marks

        return plan_counts(PlanStore().all()), lifecycle_marks(all_trades)
    except Exception as exc:
        swallowed(log, "admin.lifecycle_basis", exc, level=logging.DEBUG)
        return None
```

In `_lifecycle_counts`' docstring, replace "So CLOSED/CANCELLED are counted from the Closed table's rows instead -- the exact same rows and the exact same `today` flag the Closed table's own query uses." with "So CLOSED/CANCELLED are counted from the Closed table's rows instead -- `trades.lifecycle_marks`, each row's status, closed_at and `today` flag through the same join and helpers as `build_rows` (v250 V250-21; test_lifecycle_marks.py pins them equal)." The function body does not change: `_closed_row_in_scope` reads `status`, `closed_at` and `today`, which every mark carries.

- [ ] **Step 6: Run the tests, the goldens and the Trades and Dashboard suites' files**

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_lifecycle_marks.py
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_lifecycle.py
python scripts/dev/testrun.py file tests/admin_perf/test_golden_endpoints.py
python scripts/dev/testrun.py file tests/admin_perf/test_today_block.py
python scripts/dev/testrun.py file tests/admin_perf/test_budgets.py
python scripts/dev/testrun.py file tests/admin_perf/test_memo_isolation.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_dashboard.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_trades.py
python scripts/dev/complexity_gate.py
```
Expected: every file `0 failed`, `0 xfailed`; the `dashboard`, `dashboard_today`, `trades` and `trades_open` goldens byte-identical; the Dashboard's list_all count may drop (no journal read), which `test_budgets.py` allows (`<=`); `complexity_gate.py` exit 0 (`build_rows` gets simpler; if it had a baseline entry, run `python scripts/dev/complexity_gate.py --update` and stage `scripts/dev/complexity_baseline.json`).

- [ ] **Step 7: Commit**

```bash
git add swingbot/admin/api_v1/trades.py swingbot/admin/api_v1/dashboard.py \
  tests/admin_perf/test_lifecycle_marks.py tests/admin_perf/test_dashboard_lifecycle.py
git commit -m "perf(admin): Dashboard lifecycle counts read row marks through build_rows' join, not whole rows (V250-21)"
```

# Phase D — A full rebuild pass well under 120 s

### Task V250-22: Prebuilt builds share one load of the trades table while no write moved it

**Model:** opus — a cross-build cache inside the exact-fingerprint build path; the exactness argument (token read after `before`, before any load, over every trades row's row version) is the whole task.

**Files:**
- Modify: `swingbot/core/infra/read_memo.py` (new `seed`)
- Modify: `swingbot/core/analytics/fingerprints.py` (new `trades_table_token`)
- Modify: `swingbot/core/analytics/prebuilt_views.py` (shared trades; `build_view` seeds and files them; module docstring)
- Modify: `swingbot/refresher/__main__.py` (turns sharing on)
- Create: `tests/admin_snapshots/test_shared_trades.py`
- Modify: `tests/infra/test_read_memo.py` (two `seed` tests appended)
- Modify: `tests/admin_snapshots/test_snapshot_schedule.py`, `tests/refresher/test_loop.py` (their `entry.main()` tests stub the switch: one line each)

**Interfaces:**
- Consumes: `prebuilt_views.build_view(spec, *, read=fingerprints.read_all)` (`prebuilt_views.py:177-200`), `read_memo.TRADES`/`TRADE_ROWS`/`peek` (`read_memo.py:36-37`, `:97`), `fingerprints._execute(statement, params, conn)` (`fingerprints.py:132`), the trades loaders `performance._load_trade_records` (`performance.py:721`) and `account._trade_rows` (`account.py:87-95`).
- Produces: `read_memo.seed(key: str, value: object) -> None` (inside a scope, makes `value` the memoised value of an unloaded `key`; outside a scope, or for a loaded key, nothing); `fingerprints.trades_table_token(*, conn=None) -> str` (`"<count>:<md5>"` over every trades row's `id:xmin`, ordered by `id`, open rows included); `prebuilt_views.SHARED_KEYS = (read_memo.TRADES, read_memo.TRADE_ROWS)`, `share_trades_across_builds(on: bool = True) -> None`, `sharing_trades() -> bool`, `forget_shared_trades() -> None`, `shared_trades() -> dict[str, object]` (test seam). Off by default; only `swingbot/refresher/__main__.main` turns it on. The admin never calls `build_view` and never shares.

Why (spec § B7.16; verified against `logs/v250-acceptance/profile_builds.txt` and a local unprofiled pass on the replica): each of the 23 `build_view` calls opens its own read scope, so every build parses the whole trades table — `TradeLog` (`_load_trade_records`, 22 builds) and, for the 12 performance and equity-curve views, a second time for the account balance (`account._trade_rows`, `TRADE_ROWS`). That is 34 parses of ~1600 rows of JSONB per pass: 137 s of the 209 s profiled on production, and locally 23 s of a 33 s pass (`list_all` 14.8 s over 37 calls, `_load_trade_records` 13.6 s over 22). Sharing the two parses inside one build would remove only the 12 `TRADE_ROWS` loads (an estimated 95–100 s pass, not comfortably under 120 s); sharing them across builds while the table is unchanged leaves about one parse of each per pass: an estimated 40–50 s pass on production.

Exactness (spec § B7.16; Handoffs 22–31 untouched): `build_view` reads `before`, then `trades_table_token()`, then builds. The token hashes every trades row's `id` and Postgres row version, so any committed insert, update or delete moves it — requotes of open trades included. A value is filed under the token read *before* its load: the rows it holds are as new as that token or newer, and any write newer than the token has moved the live token, so a later build seeds a value only when no write landed since the token was read, that is, when the table is exactly what the value was loaded from. Seeding happens after `before`, so a seeded build is built from the table as it stood between `before` and `after`, as an unseeded build is; `after == before` and `StaleBuild` work unchanged. Only the two whole-table keys are shared (no plans, journal or FX: the plans load twice a pass, the FX memo is ~6 % and stays reset per build as V250-12b requires).

Before starting: run `/replicate-prod-db` (the tests reach Postgres), in the fresh worktree from `main`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/infra/test_read_memo.py`:

```python
def test_seed_fills_an_unloaded_key_inside_a_scope_only():
    read_memo.seed("v250_seed", [{"a": 1}])          # outside a scope: nothing happens
    with read_memo.scope():
        assert read_memo.peek("v250_seed") is None
        value = [{"a": 1}]
        read_memo.seed("v250_seed", value)
        assert read_memo.peek("v250_seed") is value
        assert read_memo.records("v250_seed", lambda: pytest.fail("seeded key loaded")) == [{"a": 1}]
    with read_memo.scope():
        assert read_memo.peek("v250_seed") is None   # a seed never outlives its scope


def test_seed_never_replaces_a_loaded_key():
    with read_memo.scope():
        loaded = read_memo.records("v250_seed", lambda: [{"a": 1}])
        stored = read_memo.peek("v250_seed")
        read_memo.seed("v250_seed", [{"a": 2}])
        assert read_memo.peek("v250_seed") is stored and loaded == [{"a": 1}]
```

Create `tests/admin_snapshots/test_shared_trades.py`:

```python
"""v250 V250-22: prebuilt builds share one load of the trades table while no committed write
moved it (spec § B7.16). The refresher's alone; keyed on every trades row's id and row version,
read after the build's `before` fingerprints and before any load."""
from __future__ import annotations

import contextlib

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.db import engine
from swingbot.core.db.codec import normalise
from swingbot.core.db.repositories.base import Repository
from swingbot.core.db.repositories.trades import trades_repo
from swingbot.core.infra import read_memo
from swingbot.core.tracking import performance
from tests.admin_snapshots.golden_book import (  # noqa: F401
    _clear_login_limiter, admin_app, client, golden_book)


@pytest.fixture
def book(golden_book, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    pv.share_trades_across_builds(False)
    pv.forget_shared_trades()
    yield golden_book
    pv.share_trades_across_builds(False)
    pv.forget_shared_trades()


@pytest.fixture
def shared(book):
    pv.share_trades_across_builds()
    return book


@pytest.fixture
def trade_loads(monkeypatch):
    """One entry per list_all of the trades table."""
    calls: list[str] = []
    real = Repository.list_all

    def counting(self, *args, **kwargs):
        if self.table.name == "trades":
            calls.append("trades")
        return real(self, *args, **kwargs)
    monkeypatch.setattr(Repository, "list_all", counting)
    return calls


def _spec(key: str):
    return next(s for s in pv.views() if s.key == key)


def _build(key: str):
    with contextlib.suppress(pv.StaleBuild):
        return pv.build_view(_spec(key))


def _doc(res) -> dict:
    return {k: v for k, v in res.doc.items() if k != "generated_at"}


def _a_trade_id() -> str:
    with engine.get_engine().connect() as conn:
        return conn.execute(sa.text("SELECT trade_id FROM trades ORDER BY id LIMIT 1")).scalar_one()


def test_sharing_is_off_until_the_refresher_turns_it_on(book, trade_loads):
    assert pv.sharing_trades() is False
    _build("analytics.heat_grid")
    first = len(trade_loads)
    _build("analytics.heat_grid")
    assert first >= 1 and len(trade_loads) == 2 * first
    assert pv.shared_trades() == {}


def test_a_build_reuses_the_trades_the_last_build_loaded(shared, trade_loads):
    _build("analytics.performance:main")             # TradeLog and the account balance
    loaded = len(trade_loads)
    assert loaded >= 1
    for key in ("analytics.equity_curve:main", "analytics.heat_grid", "analytics.performance:weak"):
        _build(key)
    assert len(trade_loads) == loaded
    assert set(pv.shared_trades()) <= set(pv.SHARED_KEYS) and read_memo.TRADES in pv.shared_trades()


def test_any_committed_trades_write_reloads(shared, trade_loads):
    tid = _a_trade_id()
    _build("analytics.heat_grid")
    loaded = len(trade_loads)
    trades_repo().patch(tid, {"near_close_alerted": True})    # a requote-only field
    _build("analytics.heat_grid")
    assert len(trade_loads) > loaded


def test_a_write_between_the_token_and_the_load_is_never_reused(shared, trade_loads, monkeypatch):
    tid, real = _a_trade_id(), performance._load_trade_records
    wrote: list[bool] = []

    def write_then_load():
        if not wrote:
            wrote.append(True)
            trades_repo().patch(tid, {"near_close_alerted": True})
        return real()
    monkeypatch.setattr(performance, "_load_trade_records", write_then_load)
    _build("analytics.heat_grid")                     # filed under the token read before the write
    loaded = len(trade_loads)
    _build("analytics.heat_grid")                     # the live token moved: reload
    assert wrote and len(trade_loads) > loaded


def test_every_view_built_from_shared_trades_equals_a_fresh_build(book, trade_loads):
    specs = [s for s in pv.views() if "trades" in s.inputs]
    fresh = {s.key: pv.build_view(s) for s in specs}
    pv.share_trades_across_builds()
    for spec in specs:
        pv.build_view(spec)                           # fills the shared copy
    loaded = len(trade_loads)
    for spec in specs:
        res = pv.build_view(spec)                     # seeded
        assert _doc(res) == _doc(fresh[spec.key]), spec.key
        assert res.inputs["fingerprint"] == fresh[spec.key].inputs["fingerprint"], spec.key
    assert len(trade_loads) == loaded


def test_no_build_writes_into_the_shared_trades(shared):
    for spec in pv.views():
        if "trades" in spec.inputs:
            pv.build_view(spec)
    filed = pv.shared_trades()
    by_id = sorted(performance._load_trade_records(), key=lambda t: t["id"])
    assert sorted(filed[read_memo.TRADES], key=lambda t: t["id"]) == by_id
    if read_memo.TRADE_ROWS in filed:
        assert sorted(filed[read_memo.TRADE_ROWS], key=lambda t: t["trade_id"]) == sorted(
            normalise(trades_repo().list_all()), key=lambda t: t["trade_id"])


def test_an_unreadable_token_shares_nothing(shared, trade_loads, monkeypatch):
    def down(**_kw):
        raise RuntimeError("db down")
    monkeypatch.setattr(fp, "trades_table_token", down)
    _build("analytics.heat_grid")
    first = len(trade_loads)
    _build("analytics.heat_grid")
    assert len(trade_loads) == 2 * first and pv.shared_trades() == {}


def test_the_token_moves_with_every_committed_trades_write(book):
    tid = _a_trade_id()
    t0 = fp.trades_table_token()
    assert fp.trades_table_token() == t0              # stable without a write
    trades_repo().patch(tid, {"near_close_alerted": True})
    t1 = fp.trades_table_token()
    assert t1 != t0
    trades_repo().delete(tid)
    t2 = fp.trades_table_token()
    assert t2 != t1 and int(t2.split(":")[0]) == int(t1.split(":")[0]) - 1


def test_the_refresher_turns_sharing_on_before_its_worker_starts(monkeypatch):
    from swingbot.refresher import __main__ as entry
    events: list[str] = []

    class Worker:
        def start(self):
            events.append("start")

        def stop(self, timeout=5.0):
            events.append("stop")
    monkeypatch.setattr(entry.snapshot_job, "worker", Worker)
    monkeypatch.setattr(entry.loop, "run_forever", lambda stop: events.append("run"))
    monkeypatch.setattr(entry.prebuilt_views, "share_trades_across_builds",
                        lambda on=True: events.append(f"share={on}"))
    assert entry.main() == 0
    assert events == ["share=True", "start", "run", "stop"]
```

- [ ] **Step 2: Run them to verify they fail**

```bash
python scripts/dev/testrun.py file tests/infra/test_read_memo.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_shared_trades.py
```
Expected: FAIL — the two `seed` tests with `AttributeError: ... 'seed'`; every `test_shared_trades.py` case with `AttributeError` on `share_trades_across_builds`, `trades_table_token` or `entry.prebuilt_views`.

- [ ] **Step 3: `read_memo.seed` (`swingbot/core/infra/read_memo.py`)**

Append after `mapping` (line ~94):

```python
def seed(key: str, value: object) -> None:
    """Inside a scope, make ``value`` the memoised value of ``key`` unless one is loaded; outside
    a scope, nothing. Callers still get shallow copies, so the seeder keeps the same no-writes
    contract as a load (v250 V250-22: a prebuilt build reuses the previous build's trades)."""
    memo = _MEMO.get()
    if memo is not None and key not in memo:
        memo[key] = value
```

- [ ] **Step 4: `fingerprints.trades_table_token` (`swingbot/core/analytics/fingerprints.py`)**

Add after `_EQUITY_SAMPLES` (line ~117):

```python
_TRADES_TABLE = sa.text("""
SELECT count(*), md5(coalesce(string_agg(t.id::text || ':' || t.xmin::text, '|' ORDER BY t.id), ''))
  FROM trades t
""")
```

and after `equity_samples_fp` (end of file):

```python
def trades_table_token(*, conn=None) -> str:
    """Every trades row's id and row version, open rows included (v250 V250-22): any committed
    insert, update or delete moves it, a requote too. Wider than ``read_all()["trades"]``, which
    covers what views read: this vouches for a whole loaded copy of the table, which
    `prebuilt_views` shares between builds."""
    count, digest = _execute(_TRADES_TABLE, {}, conn)
    return f"{count}:{digest}"
```

- [ ] **Step 5: Share the trades across builds (`swingbot/core/analytics/prebuilt_views.py`)**

Add `import logging` and `import threading` to the stdlib imports, `from swingbot.core.infra.swallowed import swallowed` to the `swingbot` imports, and `log = logging.getLogger(__name__)` after `CANCEL_PRECISION_PREBUILT`. Then add above `_forget_fx_memos`:

```python
#: v250 V250-22 (spec § B7.16): the trades table as earlier builds loaded it -- TradeLog's
#: records and the account balance's normalised rows -- filed under the
#: `fingerprints.trades_table_token()` read before the load. A build reuses them only while the
#: live token equals it, i.e. while the table is exactly what they were loaded from. Off unless
#: the refresher turns it on (`swingbot/refresher/__main__.py`); the admin never builds views.
SHARED_KEYS = (read_memo.TRADES, read_memo.TRADE_ROWS)
_shared_lock = threading.Lock()
_shared_on = False
_shared_token: str | None = None
_shared_values: dict[str, object] = {}


def share_trades_across_builds(on: bool = True) -> None:
    """Turn sharing on (the refresher's entry point) or off (tests)."""
    global _shared_on
    _shared_on = on


def sharing_trades() -> bool:
    return _shared_on


def forget_shared_trades() -> None:
    """Drop the shared copy (tests)."""
    global _shared_token
    with _shared_lock:
        _shared_token = None
        _shared_values.clear()


def shared_trades() -> dict[str, object]:
    """Test seam: the filed values by memo key (never loads)."""
    with _shared_lock:
        return dict(_shared_values)


def _seed_shared() -> str | None:
    """The live trades token, read after ``before`` and before any load, with this scope's memo
    seeded from earlier builds when they were filed under the same token. None (nothing seeded,
    nothing filed) while sharing is off or the token cannot be read."""
    if not _shared_on:
        return None
    try:
        token = fingerprints.trades_table_token()
    except Exception as exc:
        swallowed(log, "prebuilt.seed_shared", exc, level=logging.DEBUG)
        return None
    with _shared_lock:
        if token == _shared_token:
            for key, value in _shared_values.items():
                read_memo.seed(key, value)
    return token


def _file_shared(token: str | None) -> None:
    """File what this scope holds for ``SHARED_KEYS`` under ``token``: loaded after it was read,
    so never older than the table it names."""
    global _shared_token
    if token is None:
        return
    held = {key: value for key in SHARED_KEYS if (value := read_memo.peek(key)) is not None}
    with _shared_lock:
        if token != _shared_token:
            _shared_token = token
            _shared_values.clear()
        _shared_values.update(held)
```

In `build_view`, seed after `before` and file before the scope closes (two new lines; nothing else changes):

```python
    with read_memo.scope():
        before = read()
        token = _seed_shared()
        doc = spec.build()
        raw = page_bodies._all_trades(TradeLog()) if "trades" in spec.inputs else []
        after = read()
        _file_shared(token)
```

Extend the module docstring's last paragraph with: "With sharing on (the refresher), a build reuses the trades table the previous builds loaded while `fingerprints.trades_table_token()` is unchanged (V250-22, spec § B7.16)."

- [ ] **Step 6: The refresher turns it on (`swingbot/refresher/__main__.py`)**

```python
from swingbot import config
from swingbot.core.analytics import prebuilt_views
from swingbot.refresher import loop, snapshot_job
```

and in `main()`, before `job = snapshot_job.worker()`:

```python
    prebuilt_views.share_trades_across_builds()  # v250 V250-22: one trades parse per unchanged pass
```

The two existing tests that call `entry.main()` must not leave sharing on for later tests in the same worker. Add as the first line of `test_main_starts_the_worker_before_the_loop_and_stops_it_after` (`tests/admin_snapshots/test_snapshot_schedule.py:163`) and of the test calling `entry.main()` in `tests/refresher/test_loop.py` (line ~146):

```python
    monkeypatch.setattr(entry.prebuilt_views, "share_trades_across_builds", lambda on=True: None)
```

(`git grep -n "entry.main()\|__main__.main()" -- tests` must list no other caller.)

- [ ] **Step 7: Run the tests and their neighbours**

```bash
python scripts/dev/testrun.py file tests/infra/test_read_memo.py
python scripts/dev/testrun.py file tests/infra/test_read_memo_stores.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_shared_trades.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprint_coverage.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_schedule.py
python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_poll.py
python scripts/dev/testrun.py file tests/refresher/test_loop.py
python scripts/dev/complexity_gate.py
```
Expected: every file `0 failed`, `0 xfailed`; `complexity_gate.py` exit 0. `test_every_view_built_from_shared_trades_equals_a_fresh_build` is the byte-identity proof for every trades view; if it fails, the body writes into a shared record or reads something the token does not cover — fix the code, never the comparison.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/infra/read_memo.py tests/infra/test_read_memo.py
git commit -m "feat(infra): read_memo.seed fills an unloaded key inside a scope (V250-22)"
git add swingbot/core/analytics/fingerprints.py swingbot/core/analytics/prebuilt_views.py \
  swingbot/refresher/__main__.py tests/admin_snapshots/test_shared_trades.py \
  tests/admin_snapshots/test_snapshot_schedule.py tests/refresher/test_loop.py
git commit -m "perf(refresher): prebuilt builds share one trades load while its row-version token holds (V250-22)"
```

# Phase E — Acceptance re-run

### Task V250-23: Re-run V250-19's acceptance on production after V250-20..V250-22

**Model:** sonnet — scripted read-only production measurement with existing scripts and a results write-up; no product code.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md` (a new `### Re-run after V250-20..V250-22` subsection at the end of `## Results (Phase B)`; nothing else)
- Modify: `docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md` (`## Handoff`: one closing item appended; nothing else)
- Local only, never committed (`logs/` is git-ignored): `logs/v250-acceptance/` in the **main checkout** (the first path `git worktree list` prints) — V250-19's scripts `fp_time.py`, `closes.py`, `passes.py`, `verdicts.py` and this task's `spread.py`, and their outputs.

**Interfaces:**
- Consumes: V250-19's Steps 1–8 and scripts (Part 6, `### Task V250-19`; the scripts already exist in `logs/v250-acceptance/`); `scripts/ops/admin_endpoint_timing.py --set all --runs 3`; the refresher's `prebuilt view=<key> ms=<n> fingerprint=<fp> outcome=<...>` log line; commit subjects `(V250-20)`, `(V250-21)`, `(V250-22)`.
- Produces: spec lines under `### Re-run after V250-20..V250-22`: `deployed: <sha>`, `full pass: <s>`, `full bursts: <n>, build s <min>-<max>`, `close-to-rebuilt: <s>`, `fingerprint read: <ms>`, `dashboard: <ms>`, the Goal 3 and Goal 4 verdicts; one closing Handoff item.

Why: the partner kept v250 open until the Dashboard and the rebuild pass meet their goals (Handoff 32). This task measures V250-20..V250-22 on production exactly as V250-19 measured Phase B, so the two runs compare. **V250-19's first complete run (2026-12-03: full pass 122 s, close-to-rebuilt 124 s, fingerprint read 63 ms, `dashboard` 1682 ms) is recorded in the spec as `## Results (Phase B)` by the controller separately**; this task only appends the re-run beneath it, and returns `BLOCKED: the spec has no "## Results (Phase B)" section yet` if that heading is absent. It starts only after the controller has merged V250-20..V250-22 to `main`, pushed, watched CI to green and deployed, and after at least one close on production since that deploy. Production access is read-only, through `scripts/ops/ssh-hetzner.sh` only; never print `.env` values. Expected outcome, which this task measures rather than assumes: a full pass of about 40–50 s and a `dashboard` stored hit of about 150–250 ms.

Run every command from the main checkout root (the scripts and logs are git-ignored and exist there only); the spec and index edits and the commits are made there too only if the controller says so, otherwise in the worktree it names.

- [ ] **Step 0: Keep the first run's files**

```bash
mkdir -p logs/v250-acceptance/run-2026-12-03
cp logs/v250-acceptance/*.txt logs/v250-acceptance/*.log logs/v250-acceptance/*.csv logs/v250-acceptance/*.md logs/v250-acceptance/run-2026-12-03/ 2>/dev/null
ls logs/v250-acceptance/run-2026-12-03
```
Expected: `passes.md`, `timing.md`, `verdicts.md`, `fp_time.txt`, `views.txt`, `closes.csv`, `refresher-prebuilt.log`, `started_at.txt` (and the profiles) copied; later steps overwrite the originals.

- [ ] **Step 1: Confirm the fixes are what production runs (V250-19 Step 1)**

```bash
git fetch origin
for id in V250-20 V250-21 V250-22; do echo "$id $(git log origin/main --format=%h --grep="($id)" -1)"; done
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps --format '{{.Service}} {{.Image}}'"
```
Expected: a sha for each id, and `admin` and `refresher` on the same `sha-<12 hex>` tag. Then, for each of the three shas:

```bash
git merge-base --is-ancestor <sha> <the 12 hex of the admin tag> && echo "<id> deployed"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T refresher python -c \"from swingbot.core.analytics import fingerprints as f, prebuilt_views as p; print('views on' if f.prebuilt_on() else 'views off', 'shared' if hasattr(p, 'sharing_trades') else 'no sharing')\""
```
Expected: three `deployed` lines and `views on shared`. Anything else: return `BLOCKED: production <admin tag> lacks <id>` or `BLOCKED: ADMIN_PREBUILT_VIEWS is off on production`; never deploy or edit `.env` from this task. (`sharing_trades()` itself is `False` in a fresh `exec` process: only the refresher's own `main` turns it on.)

- [ ] **Step 2: Fingerprint read, registry, refresher lines and closes (V250-19 Steps 1b and 2)**

Run V250-19 Step 1b and Step 2 unchanged (the scripts `fp_time.py` and `closes.py` exist):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < logs/v250-acceptance/fp_time.py > logs/v250-acceptance/fp_time.txt
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -c \"from swingbot.core.analytics import prebuilt_views as p; print('\n'.join(s.key for s in p.views()))\"" > logs/v250-acceptance/views.txt
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker inspect -f '{{.State.StartedAt}}' \$(docker compose ps -q refresher)" > logs/v250-acceptance/started_at.txt
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs -t --no-log-prefix refresher 2>&1 | grep 'prebuilt view='" > logs/v250-acceptance/refresher-prebuilt.log
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - '$(cat logs/v250-acceptance/started_at.txt)'" \
  < logs/v250-acceptance/closes.py > logs/v250-acceptance/closes.csv
cat logs/v250-acceptance/fp_time.txt; wc -l logs/v250-acceptance/views.txt logs/v250-acceptance/refresher-prebuilt.log logs/v250-acceptance/closes.csv
```
Expected: three `read_all ms=` lines; 23 keys in `views.txt` (the registry is unchanged by this part); refresher lines; at least one close. Zero closes: return `BLOCKED: no closed-book write since the V250-22 deploy; re-dispatch V250-23 after the next close` (nothing is written to the spec).

- [ ] **Step 3: Full pass, bursts and close-to-rebuilt (V250-19 Step 3)**

Replace `logs/v250-acceptance/spread.py` (V250-19's ad-hoc copy assumed 23 views) with:

```python
"""v250 V250-23: every full rebuild burst since the refresher started, by build seconds (local)."""
import sys

sys.path.insert(0, "logs/v250-acceptance")
import passes as p  # noqa: E402

rows = p.builds()
keys = {k.strip() for k in (p.DIR / "views.txt").read_text(encoding="utf-8").splitlines() if k.strip()}
started = p.ts((p.DIR / "started_at.txt").read_text(encoding="utf-8"))
groups = p.bursts([r for r in rows if r["start"] >= started])
full = [g for g in groups if {r["key"] for r in g} >= keys]
spans = sorted(round((g[-1]["end"] - g[0]["start"]).total_seconds()) for g in full)
print(f"full bursts: {len(full)}, span s {spans[0]}-{spans[-1]}" if full else "full bursts: 0")
for r in sorted(groups[0], key=lambda r: -r["ms"])[:8] if groups else ():
    print(r["key"], r["ms"], r["outcome"])
```

```bash
python logs/v250-acceptance/passes.py > logs/v250-acceptance/passes.md && cat logs/v250-acceptance/passes.md
python logs/v250-acceptance/spread.py | tee logs/v250-acceptance/spread.md
```
Expected: `full pass: <s>`, `close-to-rebuilt: <s> (met|missed ...)`, the outcomes line, and `full bursts: <n>, span s <min>-<max>`. Verdicts: Goal 4 `met` when close-to-rebuilt ≤ 120 s; this part's aim is met when the full pass and the slowest full burst are ≤ 90 s. Above 90 s but ≤ 120 s: record it as `goal met, aim missed` with the eight slowest builds `spread.py` prints. The drop rule of V250-19 Step 3 does not apply (Handoff 32: all 23 views stay); a pass over 120 s is recorded with those eight builds and returned as `BLOCKED: full pass <s> s still exceeds 120 s`.

- [ ] **Step 4: Stored-view server time, off-hours (V250-19 Step 4)**

Off-hours only (US market closed: after 22:30 Berlin or a weekend; compute Berlin time from `date -u`, Git Bash has no timezone data). Check no rebuild is running (`... --since 3m refresher 2>&1 | grep -c 'prebuilt view='` prints `0`), then, with the Bash tool's `timeout: 600000`:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --set all --runs 3" \
  < scripts/ops/admin_endpoint_timing.py > logs/v250-acceptance/timing.md
python logs/v250-acceptance/verdicts.py > logs/v250-acceptance/verdicts.md && cat logs/v250-acceptance/verdicts.md
```
Expected: every status 200 and the verdict table; `dashboard` served `hit`. Its Goal 3 verdict is `met` under 200 ms. A miss is recorded with its number and, when `dashboard` is above 300 ms, a fresh profile: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < logs/v250-acceptance/profile_dash.py > logs/v250-acceptance/profile_dash.txt` (read-only), whose top five `swingbot` lines go under the verdict. Compare `dashboard_today` too (not a Goal 3 row, `-`).

V250-19 Step 5 (v249's client page loads) is not repeated: Goal 3's page-load half is v249's to re-baseline.

- [ ] **Step 5: Record the re-run in the spec**

Append at the end of `## Results (Phase B)` (after the controller's first-run text; before any later `##` heading):

```markdown
### Re-run after V250-20..V250-22 (V250-23, <YYYY-MM-DD HH:MM> Berlin, production)

deployed: <12-hex sha of the admin image>
full pass: <s from passes.md, with its build time and view count>
full bursts: <n>, span s <min>-<max> (first run: 12 bursts, 105-135 s)
close-to-rebuilt: <s from passes.md, with the trade id and verdict> (first run: 124 s, missed)
fingerprint read: <median ms of fp_time.txt, of 3> (first run: 63 ms)
dashboard: <median ms> stored hit (first run: 1682 ms); dashboard_today: <median ms> (first run: 1441 ms)

| Endpoint | median ms | view | Goal 3 (< 200 ms stored) |
<the rows of verdicts.md>

Goal 3 (server half): <met | missed: list>. Goal 4: <met | missed>; this part's ≤ 90 s aim: <met | missed>. Refresher outcomes: <the outcomes line of passes.md>.
```

- [ ] **Step 6: Close the index's Handoff**

Append one item at the end of the index's `## Handoff`, numbered with the next free number (33 unless another item landed after Handoff 32):

```markdown
33. **V250-20..V250-22 accepted on production (V250-23, <YYYY-MM-DD>).** Full pass <s> (first run 122 s), close-to-rebuilt <s> (124 s), `dashboard` stored hit <ms> (1682 ms); Goal 3 server half <met|missed>, Goal 4 <met|missed>. Next: `/close-out` (bot patch; copy the spec's Phase B release-note sentence into the bump note), then v249's plan re-baselines from these numbers.
```

Run: `python scripts/dev/plan_lint.py docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md`
Expected: `PASS`.

- [ ] **Step 7: Commit (scoped; never stage the untracked v262/v263 plan files)**

```bash
git add docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md
git commit -m "docs(v250): Phase B re-run on production after the Dashboard and rebuild fixes (V250-23)"
git add docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md
git commit -m "docs(v250): index handoff -- V250-20..V250-22 accepted, close-out next"
```

Then, only if Step 3 returned a pass over 120 s, return the `BLOCKED:` line it names.
