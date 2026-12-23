# v281 — Production headroom — Part 1: plan reads

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: the monitor and the strategy pass stop reading the whole `plans` table. V281-1 adds three ordered, filtered
queries. V281-2 puts them behind `PlanStore`, and an admin read scope keeps its one memoised load. V281-3 moves
the monitor's notice read and pins the load budget of one tick. V281-4 moves the strategy dedup.

Order: V281-1, then V281-2, then V281-3 and V281-4 (disjoint files, but both need the database: one at a time, or
in two worktrees). A diff block shows the exact change; line numbers are of `4ccd0e1ca`, so find the place by its
text when they have moved.

# Phase 1 — Plan and trade reads

### Task V281-1: Ordered and filtered plan queries

**Model:** sonnet — three small queries on an existing pattern; the JSONB emptiness test needs care.

**Files:**
- Modify: `swingbot/core/db/repositories/base.py:59-70`
- Modify: `swingbot/core/db/repositories/plans.py:1-41`
- Test: `tests/db/test_plans_repository.py` (append)

**Interfaces:**
- Consumes: `PlanRepository.OPEN_STATUSES` (existing, from `plan_store._OPEN_STATUSES`).
- Produces, all ordered by `created_at` ascending, then `plan_id` ascending:
  - `PlanRepository.open_ordered(*, conn=None) -> list[dict]`
  - `PlanRepository.owing_notices(*, conn=None) -> list[dict]`
  - `PlanRepository.for_ticker(ticker: str, *, conn=None) -> list[dict]`
  - `Repository.list_all(order_by=...)` accepts one expression, as today, or a tuple of them (V281-5 uses it).

**Rules:**
- `open_plans()` and `by_ticker()` stay as they are: newest first, and `by_ticker` folds case. Other callers use them.
- `owing_notices` may only leave out the empty forms: key absent, JSON `null`, `{}`, `[]`, `""`. Anything else is
  returned, even `false` or `0`. `PlanStore.owed_notices` (V281-2) decides.
- No index and no migration. V281-10 measures this query.

- [ ] **Step 1: Write the failing tests**

Append to `tests/db/test_plans_repository.py` (`repo`, `_plan` and `PlanStatus` are already there):

```python
def _ids(rows):
    return [row["plan_id"] for row in rows]


def test_list_all_orders_by_one_expression_or_by_several(repo, db_conn):
    from swingbot.core.db.schema import plans
    for plan_id, ticker in (("P1", "MSFT"), ("P2", "AAPL"), ("P3", "MSFT")):
        repo.insert(_plan(plan_id, ticker=ticker), conn=db_conn)
    assert _ids(repo.list_all(conn=db_conn, order_by=plans.c.plan_id.desc())) == ["P3", "P2", "P1"]
    assert _ids(repo.list_all(conn=db_conn, order_by=(plans.c.ticker.asc(), plans.c.plan_id.desc()))) == [
        "P2", "P3", "P1"]


def test_open_ordered_is_oldest_first_then_plan_id(repo, db_conn):
    """Same-day plans share a date-only created_at, so the id breaks the tie."""
    repo.insert(_plan("B", status=PlanStatus.PARTIAL, created_at="2026-01-02"), conn=db_conn)
    repo.insert(_plan("C", status=PlanStatus.PENDING, created_at="2026-01-01"), conn=db_conn)
    repo.insert(_plan("A", status=PlanStatus.ACTIVE, created_at="2026-01-02"), conn=db_conn)
    repo.insert(_plan("X", status=PlanStatus.CLOSED, created_at="2025-12-31"), conn=db_conn)
    repo.insert(_plan("Y", status=PlanStatus.CANCELLED, created_at="2025-12-31"), conn=db_conn)
    assert _ids(repo.open_ordered(conn=db_conn)) == ["C", "A", "B"]


def test_owing_notices_drops_only_the_empty_forms(repo, db_conn):
    fields = ("pending_notice", "pending_time_notices")
    repo.insert(_plan("ABSENT"), conn=db_conn)
    for field in fields:
        for index, empty in enumerate((None, {}, [], "")):
            repo.insert(_plan(f"EMPTY-{field}-{index}", **{field: empty}), conn=db_conn)
    repo.insert(_plan("BOTH-EMPTY", pending_notice=None, pending_time_notices=[]), conn=db_conn)
    notice = {"transition": "closed", "detail": {"reason": "loss"}}
    repo.insert(_plan("N1", status=PlanStatus.CLOSED, pending_notice=notice), conn=db_conn)
    repo.insert(_plan("N2", status=PlanStatus.CANCELLED, pending_notice=None,
                      pending_time_notices=[{"id": "n"}]), conn=db_conn)
    # Python calls these falsy, SQL does not judge them: a doubtful row is read.
    repo.insert(_plan("N3", pending_notice=False), conn=db_conn)
    repo.insert(_plan("N4", pending_time_notices=0), conn=db_conn)
    assert _ids(repo.owing_notices(conn=db_conn)) == ["N1", "N2", "N3", "N4"]


def test_for_ticker_is_exact_covers_every_status_and_is_oldest_first(repo, db_conn):
    repo.insert(_plan("P2", status=PlanStatus.CLOSED), conn=db_conn)
    repo.insert(_plan("P1", status=PlanStatus.ACTIVE), conn=db_conn)
    repo.insert(_plan("P0", created_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_plan("OTHER", ticker="MSFT"), conn=db_conn)
    assert _ids(repo.for_ticker("AAPL", conn=db_conn)) == ["P1", "P2", "P0"]
    assert repo.for_ticker("aapl", conn=db_conn) == []


def test_the_narrow_queries_answer_an_empty_table_with_an_empty_list(repo, db_conn):
    assert repo.open_ordered(conn=db_conn) == repo.owing_notices(conn=db_conn) == []
    assert repo.for_ticker("AAPL", conn=db_conn) == []
```

- [ ] **Step 2: Run them to see them fail**

Needs the local `swing-db` container. If no task of this session has done it yet, run `/replicate-prod-db` once
first. Do not run another database test in this checkout at the same time.

Run: `python scripts/dev/testrun.py file tests/db/test_plans_repository.py`
Expected: the five new tests fail: `AttributeError: 'PlanRepository' object has no attribute 'open_ordered'` (and
`owing_notices`, `for_ticker`), and an SQLAlchemy `ArgumentError` for the tuple `order_by`. The old tests pass.
A result of "skipped" means the container is not reachable; that is not a pass.

- [ ] **Step 3: Let `list_all` take several sort keys**

```diff
--- a/swingbot/core/db/repositories/base.py
+++ b/swingbot/core/db/repositories/base.py
@@ -62,7 +62,8 @@ class Repository:
         if where is not None:
             statement = statement.where(where)
         if order_by is not None:
-            statement = statement.order_by(order_by)
+            keys = order_by if isinstance(order_by, tuple) else (order_by,)
+            statement = statement.order_by(*keys)
         if limit is not None:
             statement = statement.limit(limit)
         with self._tx(conn) as connection:
```

- [ ] **Step 4: Add the three queries**

```diff
--- a/swingbot/core/db/repositories/plans.py
+++ b/swingbot/core/db/repositories/plans.py
@@ -6,6 +6,20 @@ import sqlalchemy as sa
 from swingbot.core.db.repositories.base import Repository
 from swingbot.core.db.schema import plans
 
+#: v281: the one fixed plan order. Same-day builder plans share a date-only
+#: created_at, so the id decides between them.
+_OLDEST_FIRST = (plans.c.created_at.asc(), plans.c.plan_id.asc())
+
+#: The JSON spellings of "nothing owed". A missing key is SQL NULL, and
+#: `NULL NOT IN (...)` is not true, so it drops out as well.
+_EMPTY_JSON = tuple(sa.literal_column(f"'{text}'::jsonb")
+                    for text in ("null", "{}", "[]", '""'))
+
+
+def _not_empty(key: str) -> sa.ColumnElement[bool]:
+    """SQL: the document's `key` is present and holds none of the empty forms."""
+    return plans.c.doc[key].not_in(_EMPTY_JSON)
+
 
 class PlanRepository(Repository):
     def __init__(self):
@@ -36,6 +50,25 @@ class PlanRepository(Repository):
                              where=sa.func.upper(plans.c.ticker) == (ticker or "").upper(),
                              order_by=plans.c.created_at.desc())
 
+    def open_ordered(self, *, conn=None) -> list[dict]:
+        """v281: every open plan, oldest first; a tied created_at falls to plan_id."""
+        return self.list_all(conn=conn, where=plans.c.status.in_(self.OPEN_STATUSES),
+                             order_by=_OLDEST_FIRST)
+
+    def owing_notices(self, *, conn=None) -> list[dict]:
+        """v281: plans of any status whose notice fields are not in an empty form.
+        A superset on purpose: PlanStore.owed_notices makes the decision. No index
+        serves it, so Postgres still reads each doc."""
+        return self.list_all(conn=conn, order_by=_OLDEST_FIRST,
+                             where=sa.or_(_not_empty("pending_notice"),
+                                          _not_empty("pending_time_notices")))
+
+    def for_ticker(self, ticker: str, *, conn=None) -> list[dict]:
+        """v281: one ticker's plans, any status, matched exactly (`by_ticker`
+        folds case), oldest first."""
+        return self.list_all(conn=conn, where=plans.c.ticker == ticker,
+                             order_by=_OLDEST_FIRST)
+
     def for_session(self, valid_session: str, *, conn=None) -> list[dict]:
         """v144: every plan whose valid_session is this ISO date, oldest first."""
         return self.list_all(conn=conn, where=plans.c.valid_session == valid_session,
```

- [ ] **Step 5: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/db/test_plans_repository.py`
Expected: `0 failed`, no skips.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/repositories/base.py swingbot/core/db/repositories/plans.py tests/db/test_plans_repository.py
git commit -m "feat(v281): ordered and filtered plan queries"
```

The author and committer must be `caominhgiahuy@gmail.com`. End the message with the attribution line from your
session's system reminder.

### Task V281-2: `PlanStore` reads only the rows it needs

**Model:** opus — this read decides which stops are checked, in the bot and inside the admin's read memo.

**Files:**
- Modify: `swingbot/core/planning/plan_store.py:57-66,89-106,142-144`
- Modify: `swingbot/core/infra/rollback_smoke.py:33-68`
- Create: `tests/planning/test_plan_store_narrow_reads.py`
- Test: `tests/infra/test_read_memo_stores.py`, `tests/planning/test_plan_store_records.py`,
  `tests/db/test_rollback_smoke.py`

**Interfaces:**
- Consumes (V281-1): `PlanRepository.open_ordered()`, `.owing_notices()`, `.for_ticker(ticker)`, each
  `-> list[dict]`; existing `Repository.get(key, *, conn=None)`; existing `read_memo.active()`.
- Produces:
  - `PlanStore.open_plans() -> list[TradePlanV2]` (same name, new order)
  - `PlanStore.owed_notices() -> list[TradePlanV2]` (V281-3)
  - `PlanStore.for_ticker(ticker: str) -> list[TradePlanV2]` (V281-4)
  - `ReadOnlyPlanStore.owed_notices()` and `.for_ticker(ticker)`
  - test double `_Repo.get(key, **kwargs)` in `tests/infra/test_read_memo_stores.py`, which finds a row by `plan_id`
    or `trade_id` and records `(key, kwargs)` in `.gets` (V281-8 uses it)

**Rules:**
- Inside an admin read scope (`read_memo.active()`) nothing changes: every read filters the memoised `_all()`, in
  the memo's order. Never put a partial set under `read_memo.PLANS`.
- A call with a `conn` never uses the memo.
- A failed read raises. Do not catch it: "no open plans" would silently stop the stop-loss checks.
- `all()`, `records()` and `for_session()` stay as they are.

- [ ] **Step 1: Write the failing store tests**

Create `tests/planning/test_plan_store_narrow_reads.py`:

```python
"""v281: PlanStore fetches only the rows a question needs, and answers as before.

Each `_old_*` helper is the read it replaced: the whole table, filtered in Python.
Every replaced read also has its own assertion that the table is not loaded whole."""
import pytest

from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.infra import read_memo
from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan as _valid_plan

OPEN = (PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL)
CLOSE_NOTICE = {"transition": "closed", "at": "2026-07-12T15:00:00+00:00", "detail": {"reason": "loss"}}
TIME_NOTICE = {"id": "n1", "transition": "time_exit_due", "detail": {}}
ABSENT = object()
EMPTY_FORMS = [ABSENT, None, {}, [], ""]

READS = {
    "get_record": lambda store: store.get_record("ACTIVE"),
    "get": lambda store: store.get("ACTIVE"),
    "open_plans": lambda store: store.open_plans(),
    "owed_notices": lambda store: store.owed_notices(),
    "for_ticker": lambda store: store.for_ticker("AAPL"),
}


def _seed(plan_id, *, created_at="2026-07-11", **fields):
    """One plans row; a field given as ABSENT is left out of the document."""
    record = plan_to_dict(_valid_plan(plan_id=plan_id, created_at=created_at))
    record.update(fields)
    PlanRepository().upsert({k: v for k, v in record.items() if v is not ABSENT})


def _book():
    """Every status, two tickers, and notices owed on open and on terminal plans."""
    for status in (*OPEN, PlanStatus.CLOSED, PlanStatus.CANCELLED):
        _seed(status, status=status)
    _seed("MSFT-1", ticker="MSFT", status=PlanStatus.ACTIVE)
    _seed("OWED-OPEN", status=PlanStatus.ACTIVE, pending_time_notices=[TIME_NOTICE])
    _seed("OWED-CLOSED", status=PlanStatus.CLOSED, pending_notice=CLOSE_NOTICE)
    _seed("OWED-CANCELLED", status=PlanStatus.CANCELLED, pending_notice=CLOSE_NOTICE,
          pending_time_notices=[TIME_NOTICE])


def _by_id(plans):
    return {plan.plan_id: plan_to_dict(plan) for plan in plans}


def _old_open():
    return [plan for plan in PlanStore().all() if plan.status in OPEN]


def _old_owed():
    return [plan for plan in PlanStore().all() if plan.pending_notice or plan.pending_time_notices]


@pytest.fixture
def full_reads(monkeypatch):
    """The kwargs of every plans `list_all` that carries no filter."""
    seen, real = [], PlanRepository.list_all

    def spy(self, **kwargs):
        if kwargs.get("where") is None:
            seen.append(kwargs)
        return real(self, **kwargs)
    monkeypatch.setattr(PlanRepository, "list_all", spy)
    return seen


def test_every_narrow_read_equals_the_old_full_read():
    _book()
    store = PlanStore()
    whole = {record["plan_id"]: record for record in store.records()}
    assert {plan_id: store.get_record(plan_id) for plan_id in whole} == whole
    assert _by_id(store.open_plans()) == _by_id(_old_open())
    assert set(_by_id(store.open_plans())) == {*OPEN, "MSFT-1", "OWED-OPEN"}
    assert _by_id(store.owed_notices()) == _by_id(_old_owed())
    assert set(_by_id(store.owed_notices())) == {"OWED-OPEN", "OWED-CLOSED", "OWED-CANCELLED"}
    assert set(_by_id(store.for_ticker("MSFT"))) == {"MSFT-1"}
    assert set(_by_id(store.for_ticker("AAPL"))) == set(whole) - {"MSFT-1"}


def test_an_empty_table_and_an_unknown_id_are_empty_answers():
    store = PlanStore()
    assert (store.open_plans(), store.owed_notices(), store.for_ticker("AAPL")) == ([], [], [])
    assert store.get("ghost") is None and store.get_record("ghost") is None


def test_for_ticker_matches_exactly():
    _seed("P1", ticker="AAPL")
    assert PlanStore().for_ticker("aapl") == []


@pytest.mark.parametrize("empty", EMPTY_FORMS, ids=["absent", "null", "object", "list", "string"])
@pytest.mark.parametrize("field", ["pending_notice", "pending_time_notices"])
def test_no_empty_form_of_a_notice_field_owes_anything(field, empty):
    _seed("P1", status=PlanStatus.ACTIVE, **{field: empty})
    assert PlanStore().owed_notices() == [] == _old_owed()


def test_a_falsy_value_sql_does_not_exclude_is_read_and_then_dropped():
    _seed("ODD", status=PlanStatus.ACTIVE, pending_notice=False)
    assert [row["plan_id"] for row in PlanRepository().owing_notices()] == ["ODD"]
    assert PlanStore().owed_notices() == [] == _old_owed()


def test_open_and_owed_plans_come_oldest_first_then_by_id():
    owed = {"status": PlanStatus.ACTIVE, "pending_notice": CLOSE_NOTICE}
    _seed("B", created_at="2026-07-11", **owed)
    _seed("C", created_at="2026-07-10", **owed)
    _seed("A", created_at="2026-07-11", **owed)
    store = PlanStore()
    assert [plan.plan_id for plan in store.open_plans()] == ["C", "A", "B"]
    assert [plan.plan_id for plan in store.owed_notices()] == ["C", "A", "B"]
    assert [plan.plan_id for plan in store.for_ticker("AAPL")] == ["C", "A", "B"]


@pytest.mark.parametrize("name", sorted(READS))
def test_no_read_loads_the_whole_table(name, full_reads):
    _book()
    assert READS[name](PlanStore())
    assert full_reads == []


def test_inside_a_read_scope_all_reads_share_one_load_and_one_picture(full_reads):
    _book()
    outside = {name: read(PlanStore()) for name, read in READS.items()}
    with read_memo.scope():
        assert PlanStore().get("ACTIVE").plan_id == "ACTIVE"
        _seed("LATER", status=PlanStatus.ACTIVE, pending_notice=CLOSE_NOTICE)
        assert PlanStore().get_record("LATER") is None        # the request's picture is fixed
        for name in ("open_plans", "owed_notices", "for_ticker"):
            assert _by_id(READS[name](PlanStore())) == _by_id(outside[name])
        assert len(full_reads) == 1
        assert "LATER" not in read_memo.peek(read_memo.PLANS)
        assert len(read_memo.peek(read_memo.PLANS)) == 9      # never a partial set


def test_a_connection_read_ignores_the_memo():
    from swingbot.core.db.engine import transaction
    _seed("P1", status=PlanStatus.ACTIVE)
    with read_memo.scope():
        PlanStore().records()
        _seed("P2", status=PlanStatus.ACTIVE)
        with transaction() as conn:
            assert PlanStore().get("P2", conn=conn).plan_id == "P2"
        assert PlanStore().get("P2") is None


def test_a_locking_read_without_a_connection_is_still_refused():
    with pytest.raises(ValueError, match="locking_read_requires_connection"):
        PlanStore().get_record("P1", for_update=True)


@pytest.mark.parametrize("name", sorted(READS))
def test_a_failed_read_raises(name, monkeypatch):
    def boom():
        raise OSError("no database")
    monkeypatch.setattr("swingbot.core.db.repositories.plans.plans_repo", boom)
    with pytest.raises(OSError):
        READS[name](PlanStore())
```

- [ ] **Step 2: Update the two repository doubles**

`get_record` outside a scope now calls `plans_repo().get`, so both doubles need it. `FakePlansRepo` is shared by three
admin test files. In `tests/planning/test_plan_store_records.py`:

```diff
--- a/tests/planning/test_plan_store_records.py
+++ b/tests/planning/test_plan_store_records.py
@@ -13,6 +13,10 @@ class FakePlansRepo:
     def list_all(self, **_kw):
         return [dict(r) for r in self.records.values()]
 
+    def get(self, plan_id, **_kw):
+        record = self.records.get(plan_id)
+        return None if record is None else dict(record)
+
     def version(self, **_kw):
         return (len(self.records), max((r.get("_v", 0) for r in self.records.values()), default=0))
 
```

In `tests/infra/test_read_memo_stores.py`:

```diff
--- a/tests/infra/test_read_memo_stores.py
+++ b/tests/infra/test_read_memo_stores.py
@@ -35,10 +35,16 @@ REALIZED = 40.0          # 50.0 + (-10.0); T3 is open
 
 
 class _Repo:
-    """A repository double: fresh nested rows per call, each call's kwargs recorded."""
+    """A repository double: fresh nested rows per call. `calls` holds each list_all's
+    kwargs, `gets` each single-row read's (key, kwargs)."""
 
     def __init__(self, rows):
-        self.rows, self.calls = rows, []
+        self.rows, self.calls, self.gets = rows, [], []
+
+    def get(self, key, **kwargs):
+        self.gets.append((key, kwargs))
+        return next((copy.deepcopy(row) for row in self.rows
+                     if key in (row.get("plan_id"), row.get("trade_id"))), None)
 
     def list_all(self, **kwargs):
         self.calls.append(kwargs)
@@ -65,9 +71,10 @@ def test_outside_a_scope_every_read_is_a_fresh_query(trades, plans):
     assert account._sum_realized_pnl() == REALIZED
     assert account._sum_realized_pnl() == REALIZED
     PlanStore().records()
-    PlanStore().get_record("P1")
+    assert PlanStore().get_record("P1")["created_at"] == "2026-01-02T08:00:00+00:00"
     assert trades.calls == [{}, {}, {}, {}]           # list_all() with no arguments, as today
-    assert plans.calls == [{}, {}]
+    assert plans.calls == [{}]
+    assert plans.gets == [("P1", {"conn": None})]     # v281: one row, not the table
 
 
 def test_inside_a_scope_each_key_loads_once(trades, plans):
@@ -82,7 +89,7 @@ def test_inside_a_scope_each_key_loads_once(trades, plans):
         PlanStore().records()
         PlanStore().get_record("P1")
         assert PlanStore().get_record("missing") is None
-        assert len(plans.calls) == 1
+        assert len(plans.calls) == 1 and plans.gets == []
 
 
 def test_scoped_reads_equal_direct_reads(trades, plans):
```

- [ ] **Step 3: Write the failing rollback-smoke tests**

In `tests/db/test_rollback_smoke.py`, directly after `test_read_only_store_absorbs_every_write`:

```diff
--- a/tests/db/test_rollback_smoke.py
+++ b/tests/db/test_rollback_smoke.py
@@ -104,6 +104,26 @@ def test_read_only_store_absorbs_every_write(db_engine):
     assert [p.plan_id for p in store.open_plans()] == ["A1"]
 
 
+def _public_methods(cls) -> set[str]:
+    return {name for name, value in vars(cls).items() if callable(value) and not name.startswith("_")}
+
+
+def test_read_surface_matches_plan_store():
+    """A PlanStore method the manager calls but this store lacks fails the smoke
+    run during a rollback, so a new public method joins both classes."""
+    assert _public_methods(rs.ReadOnlyPlanStore) == _public_methods(PlanStore)
+
+
+def test_read_only_store_forwards_the_narrow_reads(db_engine):
+    owed = {"transition": "closed", "at": "2026-07-12T15:00:00+00:00", "detail": {}}
+    PlanStore().add(_active("A1"))
+    PlanStore().add(_plan(plan_id="C1", ticker="MSFT", status=PlanStatus.CLOSED, pending_notice=owed))
+    store = rs.ReadOnlyPlanStore()
+    assert [p.plan_id for p in store.owed_notices()] == ["C1"]
+    assert [p.plan_id for p in store.for_ticker("AAPL")] == ["A1"]
+    assert store.attempted == []
+
+
 def test_unknown_direction_is_reported_and_not_stepped():
     record = plan_to_dict(_active("A1"))
     record["direction"] = "sideways"
```

- [ ] **Step 4: Run them to see them fail**

Needs the local `swing-db` container. If no task of this session has done it yet, run `/replicate-prod-db` once
first. Do not run another database test in this checkout at the same time.

```bash
python scripts/dev/testrun.py file tests/planning/test_plan_store_narrow_reads.py
python scripts/dev/testrun.py file tests/infra/test_read_memo_stores.py
python scripts/dev/testrun.py file tests/db/test_rollback_smoke.py
```

Expected: `AttributeError: 'PlanStore' object has no attribute 'owed_notices'` (and `for_ticker`);
`test_no_read_loads_the_whole_table[get]`, `[get_record]` and `[open_plans]` fail because the unfiltered load is
recorded; `test_outside_a_scope_every_read_is_a_fresh_query` fails on `plans.calls`;
`test_read_only_store_forwards_the_narrow_reads` fails. `test_read_surface_matches_plan_store` still passes: it
guards Step 6.

- [ ] **Step 5: Implement the narrow reads**

```diff
--- a/swingbot/core/planning/plan_store.py
+++ b/swingbot/core/planning/plan_store.py
@@ -61,6 +61,15 @@ def _normalised(record: dict) -> dict:
     return record
 
 
+def _is_open(record: dict) -> bool:
+    return record.get("status") in _OPEN_STATUSES
+
+
+def _owes_notice(record: dict) -> bool:
+    """The truthiness PlanManager's resend path applies to the two notice fields."""
+    return bool(record.get("pending_notice") or record.get("pending_time_notices"))
+
+
 def _load_plan_records() -> dict[str, dict]:
     """plan_id -> record, read fresh from the plans table (PlanStore._all's loader)."""
     from swingbot.core.db.repositories.plans import plans_repo
@@ -91,11 +100,13 @@ class PlanStore:
 
         v197: with `conn` the row is read on the caller's connection (fresh,
         inside its transaction); `for_update` also row-locks it and needs a
-        connection. Without either, the standalone read is unchanged."""
-        if conn is None and not for_update:
-            return self._all().get(plan_id)
+        connection. v281: the standalone read is one indexed row, or the memo's
+        copy inside an admin read scope."""
         if conn is None:
-            raise ValueError("locking_read_requires_connection")
+            if for_update:
+                raise ValueError("locking_read_requires_connection")
+            if read_memo.active():
+                return self._all().get(plan_id)
         from swingbot.core.db.repositories.plans import plans_repo
         repo = plans_repo()
         record = (repo.get_for_update(plan_id, conn=conn) if for_update
@@ -139,9 +150,30 @@ class PlanStore:
             self._persist(plan_to_dict(plan), conn=tx)
         return True
 
+    def _select(self, query, keep) -> list[TradePlanV2]:
+        """v281: the plans `keep` accepts. `query(repo)` fetches a superset of them
+        with a narrow SQL read; inside an admin read scope the memoised table is
+        filtered instead, so a request still loads the table once. A failed read
+        raises: an empty answer would stop the stop-loss checks."""
+        if read_memo.active():
+            records = self._all().values()
+        else:
+            from swingbot.core.db.repositories.plans import plans_repo
+            records = [_normalised(record) for record in query(plans_repo())]
+        return [plan_from_dict(record) for record in records if keep(record)]
+
     def open_plans(self) -> list[TradePlanV2]:
-        return [plan_from_dict(d) for d in self._all().values()
-                if d.get("status") in _OPEN_STATUSES]
+        """PENDING, ACTIVE and PARTIAL plans, oldest first (then plan_id)."""
+        return self._select(lambda repo: repo.open_ordered(), _is_open)
+
+    def owed_notices(self) -> list[TradePlanV2]:
+        """Plans of any status that still owe the feed a notice, oldest first."""
+        return self._select(lambda repo: repo.owing_notices(), _owes_notice)
+
+    def for_ticker(self, ticker: str) -> list[TradePlanV2]:
+        """One ticker's plans, any status, exact match, oldest first."""
+        return self._select(lambda repo: repo.for_ticker(ticker),
+                            lambda record: record.get("ticker") == ticker)
 
     def all(self) -> list[TradePlanV2]:
         return [plan_from_dict(d) for d in self._all().values()]
```

`keep` runs on the fetched rows too: SQL narrows, Python decides.

- [ ] **Step 6: Give the read-only store the same reads**

```diff
--- a/swingbot/core/infra/rollback_smoke.py
+++ b/swingbot/core/infra/rollback_smoke.py
@@ -50,6 +50,12 @@ class ReadOnlyPlanStore:
     def open_plans(self):
         return self._inner.open_plans()
 
+    def owed_notices(self):
+        return self._inner.owed_notices()
+
+    def for_ticker(self, ticker):
+        return self._inner.for_ticker(ticker)
+
     def all(self):
         return self._inner.all()
 
```

- [ ] **Step 7: Run the tests to see them pass**

Run the three commands of Step 4, then the neighbours that use the store or a changed double:

```bash
python scripts/dev/testrun.py file tests/planning/test_plan_store_records.py
python scripts/dev/testrun.py file tests/planning/test_plan_store_db_reads.py
python scripts/dev/testrun.py file tests/planning/test_plan_store_guard.py
python scripts/dev/testrun.py file tests/db/test_plan_store_race.py
python scripts/dev/testrun.py file tests/admin/test_admin_plans_db_stage.py
python scripts/dev/testrun.py file tests/admin/test_api_v1_cancel_precision.py
python scripts/dev/testrun.py file tests/admin/test_watchlist_rows.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, and the gate prints `VERDICT: PASS`.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/planning/plan_store.py tests/planning/test_plan_store_narrow_reads.py tests/planning/test_plan_store_records.py tests/infra/test_read_memo_stores.py swingbot/core/infra/rollback_smoke.py tests/db/test_rollback_smoke.py
git commit -m "perf(v281): PlanStore reads only the rows a question needs"
```

The author and committer must be `caominhgiahuy@gmail.com`. End the message with the attribution line from your
session's system reminder.

### Task V281-3: The monitor's notice read, load budget and freshness

**Model:** sonnet — a one-line change in the monitor, with the tests that prove no exit decision moved.

**Files:**
- Modify: `swingbot/core/planning/plan_manager.py:787-799`
- Create: `tests/planning/test_poll_load_budget.py`
- Test: `tests/planning/test_poll_demand.py:16-32`

**Interfaces:**
- Consumes (V281-2): `PlanStore.owed_notices()`, `PlanStore.open_plans()`, `PlanStore.get(plan_id)` (one row).
- Produces: `PlanManager.resend_notices(now=None)` over `store.owed_notices()`. Nothing later consumes it.

**Rules:**
- `PlanManager.poll` is not edited: it is at complexity 17 and may gain no branch. It keeps re-reading each plan just
  before its step, because the admin closes plans from another process.
- `_resend_time_notices` and `_resend_pending` keep their own truthiness checks.
- A failed plan read stops the tick with its exception, as today.

- [ ] **Step 1: Write the load-budget, parity and freshness tests**

Create `tests/planning/test_poll_load_budget.py`:

```python
"""v281: one monitor tick reads the plans it needs, and decides what it decided before."""
import datetime as dt
from collections import Counter, defaultdict

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.db.engine import transaction
from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.db.schema import plans as plans_table
from swingbot.core.market.session import US_MARKET_TZ
from swingbot.core.planning.plan_engine import PlanStatus, plan_from_dict, record_transition
from swingbot.core.planning.plan_manager import PlanManager
from swingbot.core.planning.plan_store import PlanStore
from tests.planning.test_plan_engine_model import _plan

NOON = dt.datetime(2026, 8, 27, 12, 0, tzinfo=US_MARKET_TZ)
LONG = dict(direction="bullish", stop_loss=95.0, tp1=110.0)
SHORT = dict(direction="bearish", stop_loss=105.0, tp1=90.0)
#: ticker -> (side, price on tick 1, price on tick 2). Nine open plans, one per ticker:
#: break-even then stop, target then hold, stop at once, nothing at all, waiting entry.
BOOK = {
    "LBE": (LONG, 105.0, 99.0), "LTP": (LONG, 110.5, 110.5), "LSL": (LONG, 94.5, 94.5),
    "LNO": (LONG, 101.0, 101.0),
    "SBE": (SHORT, 95.0, 101.0), "STP": (SHORT, 89.5, 89.5), "SSL": (SHORT, 105.5, 105.5),
    "SNO": (SHORT, 99.0, 99.0),
    "LWAIT": (LONG, 98.0, 98.0),
}
DETAIL_KEYS = ("reason", "exit_price", "r", "fraction", "stop", "new_stop")


@pytest.fixture(autouse=True)
def _every_hour_is_a_poll_hour(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", False)
    monkeypatch.setattr(config, "SESSION_MODEL", "rth")


class _FullReadStore(PlanStore):
    """PlanStore with its reads as they were before v281: the whole table each time."""

    def get_record(self, plan_id, *, conn=None, for_update=False):
        if conn is None and not for_update:
            return self._all().get(plan_id)
        return super().get_record(plan_id, conn=conn, for_update=for_update)

    def open_plans(self):
        return [plan_from_dict(record) for record in self._all().values()
                if record["status"] in (PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL)]

    def owed_notices(self):
        return self.all()


def _active(ticker, side, **fields):
    plan = _plan(plan_id=ticker, ticker=ticker, entry_type="market", trigger_price=100.0,
                 entry_price=100.0, **side, **fields)
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at="t0")
    return plan


def _seed_book():
    """The nine open plans of BOOK plus three terminal ones, one of which owes its close."""
    store = PlanStore()
    for ticker, (side, *_prices) in BOOK.items():
        if ticker == "LWAIT":
            store.add(_plan(plan_id=ticker, ticker=ticker, entry_type="stop_entry", **side))
        else:
            store.add(_active(ticker, side))
    queued = dt.datetime.now(dt.timezone.utc).isoformat()
    store.add(_plan(plan_id="DONE", status=PlanStatus.CLOSED))
    store.add(_plan(plan_id="GONE", status=PlanStatus.CANCELLED))
    store.add(_plan(plan_id="OWES", status=PlanStatus.CLOSED, pending_notice={
        "transition": "closed", "at": queued, "detail": {"reason": "loss", "exit_price": 94.0}}))


def _no_serial(ticker):
    raise AssertionError("the serial price_fn must not run beside a batch fn")


def _manager(store, tick):
    return PlanManager(store, _no_serial, price_batch_fn=lambda tickers: {
        ticker: BOOK[ticker][1 + tick["n"]] for ticker in tickers})


def _events_per_plan(store):
    """plan_id -> its events, in order, over two ticks of BOOK."""
    with transaction() as conn:
        conn.execute(sa.delete(plans_table))
    _seed_book()
    tick = {"n": 0}
    manager, seen = _manager(store, tick), defaultdict(list)
    for tick["n"] in (0, 1):
        for event in manager.poll(now=NOON + dt.timedelta(minutes=tick["n"])):
            seen[event.plan_id].append(
                (event.transition, {key: event.detail.get(key) for key in DETAIL_KEYS}))
    assert manager.last_poll_check_errors == []
    return dict(seen), {plan.plan_id: (plan.status, plan.working_stop) for plan in PlanStore().all()}


def test_a_tick_with_nine_open_plans_never_loads_the_whole_table(monkeypatch):
    _seed_book()
    reads, real_list, real_get = Counter(), PlanRepository.list_all, PlanRepository.get

    def list_all(self, **kwargs):
        reads["full" if kwargs.get("where") is None else "narrow"] += 1
        return real_list(self, **kwargs)

    def get(self, key, **kwargs):
        reads["row"] += 1
        return real_get(self, key, **kwargs)
    monkeypatch.setattr(PlanRepository, "list_all", list_all)
    monkeypatch.setattr(PlanRepository, "get", get)
    _manager(PlanStore(), {"n": 0}).poll(now=NOON)
    assert reads["full"] == 0
    assert reads["narrow"] == 2          # owed notices, open plans
    assert reads["row"] >= 9             # each open plan is re-read just before its step


def test_resend_notices_alone_never_loads_the_whole_table(monkeypatch):
    _seed_book()
    monkeypatch.setattr(PlanStore, "_all", lambda self: pytest.fail("loaded every plan"))
    events = PlanManager(PlanStore(), _no_serial).resend_notices()
    assert [(event.plan_id, event.transition) for event in events] == [("OWES", "closed")]


def test_long_and_short_events_per_plan_equal_the_old_reads():
    old_events, old_book = _events_per_plan(_FullReadStore())
    new_events, new_book = _events_per_plan(PlanStore())
    assert new_events == old_events and new_book == old_book
    first = {plan_id: events[0][0] for plan_id, events in new_events.items()}
    assert first == {"LBE": "be_moved", "LTP": "tp1_partial", "LSL": "closed",
                     "SBE": "be_moved", "STP": "tp1_partial", "SSL": "closed", "OWES": "closed"}


def test_a_plan_closed_on_another_connection_is_neither_stepped_nor_resurrected(monkeypatch):
    store = PlanStore()
    store.add(_active("LBE", LONG))
    store.add(_active("SBE", SHORT))
    stepped, real_step = [], PlanManager._step

    def step(self, plan, *args, **kwargs):
        stepped.append(plan.plan_id)
        return real_step(self, plan, *args, **kwargs)
    monkeypatch.setattr(PlanManager, "_step", step)

    def prices(tickers):                 # runs after open_plans(), before the first step
        with transaction() as admin:     # the admin process: its own connection, committed
            admin_store = PlanStore()
            plan = admin_store.get("LBE", conn=admin, for_update=True)
            record_transition(plan, PlanStatus.CLOSED, reason="manual", at="t1")
            assert admin_store.update(plan, conn=admin)
        return {"LBE": 105.0, "SBE": 95.0}

    events = PlanManager(store, _no_serial, price_batch_fn=prices).poll(now=NOON)
    assert stepped == ["SBE"] and {event.plan_id for event in events} == {"SBE"}
    closed = PlanStore().get("LBE")
    assert closed.status == PlanStatus.CLOSED and closed.working_stop is None
    assert [entry["reason"] for entry in closed.status_history][-1] == "manual"


@pytest.mark.parametrize("query", ["owing_notices", "open_ordered", "get"])
def test_a_failed_plan_read_stops_the_tick_instead_of_reading_as_no_plans(query, monkeypatch):
    _seed_book()

    def boom(self, *args, **kwargs):
        raise OSError("no database")
    monkeypatch.setattr(PlanRepository, query, boom)
    with pytest.raises(OSError):
        _manager(PlanStore(), {"n": 0}).poll(now=NOON)
```

- [ ] **Step 2: Run them to see the right ones fail**

Needs the local `swing-db` container. If no task of this session has done it yet, run `/replicate-prod-db` once
first. Do not run another database test in this checkout at the same time.

Run: `python scripts/dev/testrun.py file tests/planning/test_poll_load_budget.py`
Expected: exactly three fail, each because `resend_notices` still loads the whole table:
- `test_a_tick_with_nine_open_plans_never_loads_the_whole_table` (`reads["full"]` is 1)
- `test_resend_notices_alone_never_loads_the_whole_table` (`loaded every plan`)
- `test_a_failed_plan_read_stops_the_tick_instead_of_reading_as_no_plans[owing_notices]` (`DID NOT RAISE`)

The parity and freshness tests already pass. They must still pass after Step 3.

- [ ] **Step 3: Read only the owed notices**

```diff
--- a/swingbot/core/planning/plan_manager.py
+++ b/swingbot/core/planning/plan_manager.py
@@ -791,7 +791,7 @@ class PlanManager(ExtFeedMixin):
         _resend_time_notices). ``now`` is test injection; production reads the clock."""
         cutoff = datetime.now(timezone.utc) - timedelta(days=NOTICE_RESEND_DAYS)
         events: list[PlanEvent] = []
-        for plan in self.store.all():
+        for plan in self.store.owed_notices():
             events.extend(self._resend_time_notices(plan, now))
             event = self._resend_pending(plan, cutoff)
             if event is not None:
```

- [ ] **Step 4: Update the one fake store that `poll` reaches**

In `tests/planning/test_poll_demand.py`:

```diff
--- a/tests/planning/test_poll_demand.py
+++ b/tests/planning/test_poll_demand.py
@@ -22,7 +22,7 @@ class _Store:
         self._plans = [SimpleNamespace(ticker=t, plan_id=f"p{i}", status=pm.PlanStatus.ACTIVE)
                        for i, t in enumerate(tickers)]
 
-    def all(self):
+    def owed_notices(self):
         return []
 
     def open_plans(self):
```

- [ ] **Step 5: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/planning/test_poll_load_budget.py
python scripts/dev/testrun.py file tests/planning/test_poll_demand.py
```

Then the suites that own the monitor's decisions, unedited:

```bash
python scripts/dev/testrun.py file tests/planning/test_plan_manager_active.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_concurrent_close.py
python scripts/dev/testrun.py file tests/planning/test_plan_manager_feed_ack.py
python scripts/dev/testrun.py file tests/planning/test_compression_time_exit.py
python scripts/dev/testrun.py file tests/scanning/test_compression_instructions.py
python scripts/dev/testrun.py file tests/tracking/test_delete_ends_linked_plans.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, `VERDICT: PASS`. If one of the unedited files fails, stop and report it: it means a
decision changed. Do not edit that test.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/plan_manager.py tests/planning/test_poll_load_budget.py tests/planning/test_poll_demand.py
git commit -m "perf(v281): the monitor reads only plans that owe a notice"
```

The author and committer must be `caominhgiahuy@gmail.com`. End the message with the attribution line from your
session's system reminder.

### Task V281-4: Strategy dedup asks for one ticker

**Model:** sonnet — a one-line change plus seven small test doubles; the predicate must not move.

**Files:**
- Modify: `swingbot/core/scanning/strategy_pass.py:57-62`
- Create: `tests/scanning/test_strategy_pass_dedup_store.py`
- Test: `tests/scanning/test_strategy_pass_frame.py`, `tests/scanning/test_strategy_pass_emit.py`,
  `tests/scanning/test_gate_rejection_hooks.py`, `tests/scanning/test_intraday_strategy_pass.py`,
  `tests/scanning/test_compression_earnings_gate.py`, `tests/backtesting/test_compression_reachability.py`

**Interfaces:**
- Consumes (V281-2): `PlanStore.for_ticker(ticker: str) -> list[TradePlanV2]`, exact match, any status.
- Produces: `already_emitted(store, ticker, strategy, horizon_key, bar_date) -> bool`, signature unchanged.

**Rules:**
- Change only where the plans come from. The predicate stays word for word, `plan.ticker == ticker` included.
- Known and left alone (spec § Out of scope): the store returns `created_at` as a full timestamp, so a bare
  `bar_date` never matches a stored plan. The parity test compares old and new for both forms. Do not fix it here.

- [ ] **Step 1: Write the dedup tests through the real store**

Create `tests/scanning/test_strategy_pass_dedup_store.py`:

```python
"""v281: the strategy pass's dedup reads one ticker's plans through the real store
and answers exactly as it did over the whole table."""
import pytest

from swingbot.core.db.repositories.plans import PlanRepository
from swingbot.core.planning.plan_engine import PlanStatus
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.scanning import strategy_pass as sp
from tests.planning.test_plan_engine_model import _plan

CELL = ("AAPL", "MACD", "3m")


def _old_already_emitted(store, ticker, strategy, horizon_key, bar_date):
    """The predicate as it ran before v281, over every plan."""
    return any(getattr(plan, "source", None) == "strategy"
               and plan.ticker == ticker and plan.strategy == strategy
               and plan.horizon_key == horizon_key and plan.created_at == bar_date
               for plan in store.all())


@pytest.fixture
def store():
    store = PlanStore()
    base = dict(source="strategy", ticker="AAPL", strategy="MACD", horizon_key="3m",
                created_at="2026-09-16", status=PlanStatus.CLOSED)
    store.add(_plan(plan_id="HIT", **base))
    store.add(_plan(plan_id="CONFLUENCE", **{**base, "source": "confluence", "ticker": "NVDA"}))
    store.add(_plan(plan_id="OTHER", **{**base, "ticker": "MSFT", "strategy": "RSI"}))
    return store


def test_the_stored_bar_is_found_whatever_the_plans_status(store):
    stamp = store.get("HIT").created_at
    assert sp.already_emitted(store, *CELL, stamp)
    assert not sp.already_emitted(store, "NVDA", "MACD", "3m", stamp)      # not a strategy plan
    assert not sp.already_emitted(store, "GOOG", "MACD", "3m", stamp)      # no plans at all


@pytest.mark.parametrize("ticker", ["AAPL", "aapl", "MSFT", "NVDA"])
@pytest.mark.parametrize("strategy,horizon", [("MACD", "3m"), ("MACD", "4m"), ("RSI", "3m")])
@pytest.mark.parametrize("form", ["as stored", "bare date"])
def test_every_answer_equals_the_whole_table_read(store, ticker, strategy, horizon, form):
    bar_date = store.get("HIT").created_at if form == "as stored" else "2026-09-16"
    args = (store, ticker, strategy, horizon, bar_date)
    assert sp.already_emitted(*args) == _old_already_emitted(*args)


def test_the_dedup_never_loads_the_whole_table(store, monkeypatch):
    filtered, real = [], PlanRepository.list_all

    def spy(self, **kwargs):
        filtered.append(kwargs.get("where") is not None)
        return real(self, **kwargs)
    stamp = store.get("HIT").created_at
    monkeypatch.setattr(PlanRepository, "list_all", spy)
    assert sp.already_emitted(store, *CELL, stamp)
    assert filtered == [True]
```

- [ ] **Step 2: Run them to see the counting test fail**

Needs the local `swing-db` container. If no task of this session has done it yet, run `/replicate-prod-db` once
first. Do not run another database test in this checkout at the same time.

Run: `python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_dedup_store.py`
Expected: only `test_the_dedup_never_loads_the_whole_table` fails, with `[False] == [True]`. The parity tests pass now
and must pass after Step 3.

- [ ] **Step 3: Ask for one ticker**

```diff
--- a/swingbot/core/scanning/strategy_pass.py
+++ b/swingbot/core/scanning/strategy_pass.py
@@ -59,7 +59,7 @@ def already_emitted(store, ticker: str, strategy: str, horizon_key: str, bar_dat
     return any(getattr(plan, "source", None) == "strategy"
                and plan.ticker == ticker and plan.strategy == strategy
                and plan.horizon_key == horizon_key and plan.created_at == bar_date
-               for plan in store.all())
+               for plan in store.for_ticker(ticker))
 
 
 def strategy_signals(df_completed: pd.DataFrame, horizon_key: str, *, spy_df) -> list[tuple[str, str]]:
```

- [ ] **Step 4: Give the test doubles the new read**

```diff
--- a/tests/scanning/test_strategy_pass_frame.py
+++ b/tests/scanning/test_strategy_pass_frame.py
@@ -21,7 +21,7 @@ def test_completed_frame_and_deduplication():
     class P:
         source, ticker, strategy, horizon_key, created_at = "strategy", "AAPL", "MACD", "3m", "2026-09-16"
     class Store:
-        def all(self): return [P()]
+        def for_ticker(self, ticker): return [P()] if ticker == P.ticker else []
     assert sp.already_emitted(Store(), "AAPL", "MACD", "3m", "2026-09-16")
     assert not sp.already_emitted(Store(), "AAPL", "MACD", "4m", "2026-09-16")
 
@@ -39,7 +39,7 @@ def test_compression_signal_is_stamped_with_mode_and_bar_date_or_rejected():
     from swingbot.core.market.strategy_types import COMPRESSION_SHORT
     frame = _frame_ending(dt.date(2026, 9, 16))
     added = []
-    plan_store = SimpleNamespace(all=lambda: [], add=added.append)
+    plan_store = SimpleNamespace(for_ticker=lambda ticker: [], add=added.append)
     stamp = sp._compression_context("AAPL", COMPRESSION_SHORT, frame,
                                     sp._PassDeps(plan_store, None, "shadow", set(), None,
                                                  compression_of=lambda t, f: ("broad", None),
@@ -67,7 +67,7 @@ def test_compression_rejection_reasons_are_counted():
     from types import SimpleNamespace
     from swingbot.core.market.strategy_types import COMPRESSION_SHORT
     frame = _frame_ending(dt.date(2026, 9, 16))
-    deps = sp._PassDeps(SimpleNamespace(all=lambda: []), None, "shadow", set(), lambda t: 50.0,
+    deps = sp._PassDeps(SimpleNamespace(for_ticker=lambda ticker: []), None, "shadow", set(), lambda t: 50.0,
                         compression_of=lambda t, f: (None, "missing_sector"))
     result = sp.PassResult()
     sp._emit_signal(result, frame, ticker="AAPL", strategy=COMPRESSION_SHORT, direction="bullish",
```

```diff
--- a/tests/scanning/test_strategy_pass_emit.py
+++ b/tests/scanning/test_strategy_pass_emit.py
@@ -13,8 +13,8 @@ class _Store:
     def __init__(self):
         self.plans = []
 
-    def all(self):
-        return list(self.plans)
+    def for_ticker(self, ticker):
+        return [plan for plan in self.plans if plan.ticker == ticker]
 
     def add(self, plan):
         self.plans.append(plan)
```

```diff
--- a/tests/scanning/test_gate_rejection_hooks.py
+++ b/tests/scanning/test_gate_rejection_hooks.py
@@ -61,7 +61,7 @@ def repo(monkeypatch):
 # --- L1 / L2: the strategy pass ---------------------------------------------------------
 
 class _Store:
-    def all(self):
+    def for_ticker(self, ticker):
         return []
 
     def add(self, plan):
```

```diff
--- a/tests/scanning/test_intraday_strategy_pass.py
+++ b/tests/scanning/test_intraday_strategy_pass.py
@@ -25,8 +25,8 @@ class _Store:
     def __init__(self):
         self.plans = []
 
-    def all(self):
-        return list(self.plans)
+    def for_ticker(self, ticker):
+        return [plan for plan in self.plans if plan.ticker == ticker]
 
     def add(self, plan):
         self.plans.append(plan)
```

```diff
--- a/tests/scanning/test_compression_earnings_gate.py
+++ b/tests/scanning/test_compression_earnings_gate.py
@@ -137,7 +137,7 @@ def test_adapter_never_substitutes_an_etf_answer_silently(monkeypatch):
 
 
 def _deps(snapshot, now=SIGNAL):
-    return sp._PassDeps(SimpleNamespace(all=lambda: []), None, "shadow", set(), None,
+    return sp._PassDeps(SimpleNamespace(for_ticker=lambda ticker: []), None, "shadow", set(), None,
                         compression_of=lambda t, f: ("broad", None),
                         earnings_of=(lambda t: snapshot) if snapshot is not False else None, now=now)
 
```

```diff
--- a/tests/backtesting/test_compression_reachability.py
+++ b/tests/backtesting/test_compression_reachability.py
@@ -132,8 +132,8 @@ class _Store:
     def __init__(self):
         self.rows = []
 
-    def all(self):
-        return list(self.rows)
+    def for_ticker(self, ticker):
+        return [plan for plan in self.rows if plan.ticker == ticker]
 
     def add(self, plan):
         self.rows.append(plan)
```

- [ ] **Step 5: Run the tests to see them pass**

```bash
python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_dedup_store.py
python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_frame.py
python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_emit.py
python scripts/dev/testrun.py file tests/scanning/test_gate_rejection_hooks.py
python scripts/dev/testrun.py file tests/scanning/test_intraday_strategy_pass.py
python scripts/dev/testrun.py file tests/scanning/test_compression_earnings_gate.py
python scripts/dev/testrun.py file tests/backtesting/test_compression_reachability.py
```

Then the other files that run the strategy pass, unedited:

```bash
python scripts/dev/testrun.py file tests/scanning/test_strategy_pass_heat.py
python scripts/dev/testrun.py file tests/scanning/test_headroom_live.py
python scripts/dev/testrun.py file tests/scanning/test_pullback_dryup_live.py
python scripts/dev/testrun.py file tests/regime/test_regime_wiring.py
```

Expected: `0 failed`, no skips. An `AttributeError: ... has no attribute 'for_ticker'` names a double that was missed:
give it the same method.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/strategy_pass.py tests/scanning/test_strategy_pass_dedup_store.py tests/scanning/test_strategy_pass_frame.py tests/scanning/test_strategy_pass_emit.py tests/scanning/test_gate_rejection_hooks.py tests/scanning/test_intraday_strategy_pass.py tests/scanning/test_compression_earnings_gate.py tests/backtesting/test_compression_reachability.py
git commit -m "perf(v281): the strategy dedup reads one ticker's plans"
```

The author and committer must be `caominhgiahuy@gmail.com`. End the message with the attribution line from your
session's system reminder.

