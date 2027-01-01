# v281 — Production headroom — Part 2: trade reads

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Index:** [2026-12-22-v281-production-headroom_0-index.md](2026-12-22-v281-production-headroom_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope: the scan, the presence line and the account balance stop reading the whole `trades` table. V281-5 adds the
narrow queries and V281-5b the `TradeLog` reads over them. V281-6 moves the eight "N open trades" texts, V281-7 the track
record and the reversal check, V281-8 the realised sum.

Order: V281-5 (after V281-1), V281-5b, then V281-6 and V281-8 (disjoint files, but both need the database: one at a time, or
in two worktrees), then V281-7. V281-8 also needs V281-2. A diff block shows the exact change; line numbers are of
`3b137e35e`, so find the place by its text when they have moved.

# Phase 1 — Plan and trade reads, continued

### Task V281-5: Narrow trade queries

**Model:** opus — these queries decide what the scan's open-trade guard and the account balance see; JSON comparisons are easy to get wrong.

**Files:**
- Modify: `swingbot/core/db/repositories/trades.py:1-50`
- Create: `tests/db/test_trades_narrow_reads.py`

**Interfaces:**
- Consumes: `Repository.list_all(order_by=<tuple>)` (V281-1).
- Produces, raw rows (`trade_id`, `horizon`):
  - `TradeRepository.rows_for_ticker(ticker: str, *, conn=None) -> list[dict]` (exact match, any status, newest
    first) (V281-5b)
  - `TradeRepository.settled_rows(confidence_level: int, *, conn=None) -> list[dict]` (V281-5b)
  - `TradeRepository.realized_rows(*, conn=None) -> list[dict]`, keys `trade_id`, `status`,
    `realized_pnl_amount`, `has_legs: bool` (V281-8)
  - `SETTLED_STATUSES = ("win", "loss", "closed")` in the same module (V281-5b)

**Rules:**
- `confidence_level` is a document key, not a column. Compare it as JSON: `doc["confidence_level"] == 3` alone
  renders `jsonb = integer`, which Postgres rejects. `sa.literal(level, JSONB)` is the working form.
- `has_legs` may only be false for a missing key, JSON `null` and `[]`. An odd value is flagged; V281-8 then reads
  the full row and decides.
- `open_rows`, `by_ticker` and `open_for_ticker` stay as they are. No index and no migration.

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_trades_narrow_reads.py`:

```python
"""v281: the narrow trade queries return exactly the rows a full read would keep."""
import pytest

from swingbot.core.db.repositories.trades import TradeRepository

LEG = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0}
ABSENT = object()


@pytest.fixture
def repo():
    return TradeRepository()


def _trade(trade_id, **over):
    trade = {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon": "2w",
             "direction": "bullish", "status": "win", "opened_at": "2026-01-02T15:00:00+00:00",
             "confidence_level": 3, "realized_pnl_amount": 10.0}
    trade.update(over)
    return {key: value for key, value in trade.items() if value is not ABSENT}


def _ids(rows):
    return [row["trade_id"] for row in rows]


def test_rows_for_ticker_is_exact_covers_every_status_and_is_newest_first(repo, db_conn):
    repo.insert(_trade("OLD", status="open"), conn=db_conn)
    repo.insert(_trade("B", status="closed", opened_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_trade("A", status="loss", opened_at="2026-01-03T15:00:00+00:00"), conn=db_conn)
    repo.insert(_trade("OTHER", ticker="MSFT"), conn=db_conn)
    assert _ids(repo.rows_for_ticker("AAPL", conn=db_conn)) == ["A", "B", "OLD"]
    assert repo.rows_for_ticker("AAPL", conn=db_conn)[0] == repo.get("A", conn=db_conn)
    assert repo.rows_for_ticker("aapl", conn=db_conn) == []


def test_settled_rows_filters_on_status_and_on_the_document_level(repo, db_conn):
    for status in ("open", "win", "loss", "closed"):
        repo.insert(_trade(f"L3-{status}", status=status), conn=db_conn)
    repo.insert(_trade("L4", confidence_level=4), conn=db_conn)
    repo.insert(_trade("FLOAT", confidence_level=3.0), conn=db_conn)     # Python: 3.0 == 3
    repo.insert(_trade("TEXT", confidence_level="3"), conn=db_conn)      # Python: "3" != 3
    repo.insert(_trade("NULL", confidence_level=None), conn=db_conn)
    repo.insert(_trade("NONE", confidence_level=ABSENT), conn=db_conn)
    assert sorted(_ids(repo.settled_rows(3, conn=db_conn))) == ["FLOAT", "L3-closed", "L3-loss", "L3-win"]
    assert _ids(repo.settled_rows(4, conn=db_conn)) == ["L4"]
    assert repo.settled_rows(1, conn=db_conn) == []


def test_realized_rows_carries_every_trade_with_four_fields(repo, db_conn):
    repo.insert(_trade("AMOUNT", realized_pnl_amount=-12.34), conn=db_conn)
    repo.insert(_trade("OPEN", status="open", realized_pnl_amount=ABSENT, legs=[LEG]), conn=db_conn)
    repo.insert(_trade("TEXT", realized_pnl_amount="7.5"), conn=db_conn)
    rows = {row["trade_id"]: row for row in repo.realized_rows(conn=db_conn)}
    assert rows == {
        "AMOUNT": {"trade_id": "AMOUNT", "status": "win", "realized_pnl_amount": -12.34, "has_legs": False},
        "OPEN": {"trade_id": "OPEN", "status": "open", "realized_pnl_amount": None, "has_legs": True},
        "TEXT": {"trade_id": "TEXT", "status": "win", "realized_pnl_amount": "7.5", "has_legs": False},
    }


@pytest.mark.parametrize("legs, flagged", [
    (ABSENT, False), (None, False), ([], False), ([LEG], True), ("", True), ({}, True),
], ids=["absent", "null", "empty", "leg", "text", "object"])
def test_has_legs_drops_only_the_forms_a_trade_is_stored_with(repo, db_conn, legs, flagged):
    """An odd form is flagged: the caller then judges the full row."""
    repo.insert(_trade("T1", realized_pnl_amount=None, legs=legs), conn=db_conn)
    [row] = repo.realized_rows(conn=db_conn)
    assert row["has_legs"] is flagged and row["realized_pnl_amount"] is None


def test_the_narrow_queries_answer_an_empty_table_with_an_empty_list(repo, db_conn):
    assert repo.rows_for_ticker("AAPL", conn=db_conn) == []
    assert repo.settled_rows(3, conn=db_conn) == repo.realized_rows(conn=db_conn) == []
```

- [ ] **Step 2: Run them to see them fail**

Needs the local `swing-db` container. If no task of this session has done it yet, run `/replicate-prod-db` once
first. Do not run another database test in this checkout at the same time.

Run: `python scripts/dev/testrun.py file tests/db/test_trades_narrow_reads.py`
Expected: every test fails with `AttributeError: 'TradeRepository' object has no attribute 'rows_for_ticker'` (or
`settled_rows`, `realized_rows`). "Skipped" means the container is not reachable; that is not a pass.

- [ ] **Step 3: Add the three queries**

```diff
--- a/swingbot/core/db/repositories/trades.py
+++ b/swingbot/core/db/repositories/trades.py
@@ -5,4 +5,5 @@ from datetime import datetime
 
 import sqlalchemy as sa
+from sqlalchemy.dialects.postgresql import JSONB
 
 from swingbot.core.db.repositories.base import Repository
@@ -10,4 +11,10 @@ from swingbot.core.db.schema import trades
 
 OPEN_STATUS = "open"
+#: Every status a finished trade carries.
+SETTLED_STATUSES = ("win", "loss", "closed")
+
+#: v281: the two JSON forms of "no legs" a trade is stored with. Any other value is
+#: flagged as legs and left to the caller, which then reads the full row.
+_NO_LEGS = (sa.literal_column("'null'::jsonb"), sa.literal_column("'[]'::jsonb"))
 
 
@@ -41,4 +48,28 @@ class TradeRepository(Repository):
         )
 
+    def rows_for_ticker(self, ticker: str, *, conn=None) -> list[dict]:
+        """v281: one ticker's trades in any status, matched exactly (`by_ticker` folds
+        case), newest first; a tied opened_at falls to trade_id."""
+        return self.list_all(conn=conn, where=trades.c.ticker == ticker,
+                             order_by=(trades.c.opened_at.desc(), trades.c.trade_id.asc()))
+
+    def settled_rows(self, confidence_level: int, *, conn=None) -> list[dict]:
+        """v281: finished trades of one confidence level. The level lives in the document,
+        so it is compared as JSON: 3 matches 3 and 3.0, never "3" or a missing key."""
+        return self.list_all(conn=conn, where=sa.and_(
+            trades.c.status.in_(SETTLED_STATUSES),
+            trades.c.doc["confidence_level"] == sa.literal(confidence_level, JSONB)))
+
+    def realized_rows(self, *, conn=None) -> list[dict]:
+        """v281: ``{trade_id, status, realized_pnl_amount, has_legs}`` of every trade, what
+        the account's realised sum needs. No filter: an amount counts in any status."""
+        c = trades.c
+        statement = sa.select(
+            c.trade_id, c.status,
+            c.doc["realized_pnl_amount"].label("realized_pnl_amount"),
+            sa.func.coalesce(c.doc["legs"].not_in(_NO_LEGS), sa.false()).label("has_legs"))
+        with self._tx(conn) as connection:
+            return [dict(row._mapping) for row in connection.execute(statement).all()]
+
     def open_for_ticker(self, ticker: str, *, conn=None) -> dict | None:
         rows = self.list_all(
```

- [ ] **Step 4: Run the tests to see them pass**

Run, one after the other:

```bash
python scripts/dev/testrun.py file tests/db/test_trades_narrow_reads.py
python scripts/dev/testrun.py file tests/db/test_trades_repository.py
```

Expected: `0 failed`, no skips.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/trades.py tests/db/test_trades_narrow_reads.py
git commit -m "feat(v281): narrow trade queries"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-5b: `TradeLog` reads only the trades it is asked for

**Model:** opus — this read decides whether a ticker already carries a trade, in the scan and inside the admin's read memo.

**Files:**
- Modify: `swingbot/core/tracking/performance.py:745-835,1289-1300,1495-1519`
- Create: `tests/tracking/test_trade_log_narrow_reads.py`

**Interfaces:**
- Consumes (V281-5): `trades_repo().rows_for_ticker(ticker)`, `.settled_rows(confidence_level)`,
  `SETTLED_STATUSES`; existing `TradeLog._open_trades(ticker)`, `TradeLog.get_stats(level, trades=..., expand=...)`,
  `_json_record(row)`, `read_memo.active()`.
- Produces, in `TradeLog`'s shape (`id`, `horizon_key`):
  - `TradeLog.open_count() -> int` (V281-6)
  - `TradeLog.ticker_trades(ticker: str) -> list[dict]` and
    `TradeLog.settled_trades(confidence_level: int) -> list[dict]` (V281-7)
  - `TradeLog.open_trade_for_ticker(ticker, origin=None)`: same signature, now one ticker's open rows
- Produces for V281-7's tests, in `tests/tracking/test_trade_log_narrow_reads.py`: `seed_trade(trade_id, **over)`,
  `seed_book()`, the fixture `full_reads`, `WIN_LEG`, `LOSS_LEG`.

**Rules:**
- Inside an admin read scope every new read filters the memoised `_all()`. Never store a partial set.
- A failed read raises. Do not catch it: "no open trade" would let a second position through.
- `get_stats` (complexity 21) changes in its docstring only. `open_count()` calls it, so the leg expansion and the
  main-ledger rule exist once.

- [ ] **Step 1: Write the failing tests**

Create `tests/tracking/test_trade_log_narrow_reads.py`:

```python
"""v281: TradeLog fetches only the trades a question needs, and answers as before.

`seed_book` holds every status, both ledgers, both lanes, two tickers and scaled-out
trades. V281-7's tests use `seed_trade` and `seed_book` too."""
import pytest

from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import read_memo
from swingbot.core.tracking import performance
from swingbot.core.tracking.performance import TradeLog

WIN_LEG = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "reason": "tp1"}
LOSS_LEG = {"fraction": 0.5, "exit_price": 95.0, "r": -1.0, "reason": "manual"}
SETTLED = ("win", "loss", "closed")

READS = {
    "open_count": lambda log: log.open_count(),
    "ticker_trades": lambda log: log.ticker_trades("AAPL"),
    "settled_trades": lambda log: log.settled_trades(3),
    "open_trade_for_ticker": lambda log: log.open_trade_for_ticker("AAPL"),
}


def seed_trade(trade_id, **over):
    """One trades row, written straight to the table: no account, no journal."""
    row = {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon": "2w",
           "direction": "bullish", "status": "win", "entry": 100.0, "stop_loss": 95.0,
           "shares": 10, "confidence_level": 3, "opened_at": "2026-01-02T15:00:00+00:00"}
    row.update(over)
    TradeRepository().upsert(row)


def seed_book():
    seed_trade("OPEN", status="open")
    seed_trade("OPEN-SCALED", ticker="MSFT", status="open", legs=[WIN_LEG])
    seed_trade("OPEN-WEAK", ticker="NVDA", status="open", ledger="weak")
    seed_trade("OPEN-OUTLOOK", status="open", origin="next_session")
    for level in (1, 3, 5):
        for status in SETTLED:
            seed_trade(f"{status}-{level}", status=status, confidence_level=level)
    seed_trade("SCALED", confidence_level=5, legs=[WIN_LEG, LOSS_LEG])
    seed_trade("SCALED-MANUAL", ticker="MSFT", status="closed", legs=[WIN_LEG, LOSS_LEG])
    seed_trade("WEAK", ledger="weak")
    seed_trade("OUTLOOK", origin="next_session")


def by_id(trades):
    return {trade["id"]: trade for trade in trades}


@pytest.fixture
def full_reads(monkeypatch):
    """The kwargs of every trades `list_all` that carries no filter."""
    seen, real = [], TradeRepository.list_all

    def spy(self, **kwargs):
        if kwargs.get("where") is None:
            seen.append(kwargs)
        return real(self, **kwargs)
    monkeypatch.setattr(TradeRepository, "list_all", spy)
    return seen


def test_every_narrow_read_equals_the_old_full_read():
    seed_book()
    log = TradeLog()
    whole = log._all()
    assert log.open_count() == log.get_stats()["open"] == 2
    for ticker in ("AAPL", "MSFT", "NVDA", "TSLA"):
        assert by_id(log.ticker_trades(ticker)) == by_id(t for t in whole if t["ticker"] == ticker)
    for level in range(1, 6):
        assert by_id(log.settled_trades(level)) == by_id(
            t for t in whole if t["status"] in SETTLED and t["confidence_level"] == level)
    assert len(log.ticker_trades("MSFT")) == 2 and len(log.settled_trades(3)) == 6


def test_open_count_is_zero_on_an_empty_table_and_on_a_settled_book():
    assert TradeLog().open_count() == 0 == TradeLog().get_stats()["open"]
    seed_trade("DONE", legs=[WIN_LEG, LOSS_LEG])
    assert TradeLog().open_count() == 0 == TradeLog().get_stats()["open"]


@pytest.mark.parametrize("legs", [None, [], [WIN_LEG], [WIN_LEG, LOSS_LEG]],
                         ids=["none", "empty", "tp1", "all-closed"])
def test_an_open_trade_counts_once_however_many_legs_it_banked(legs):
    seed_trade("T1", status="open", legs=legs)
    assert TradeLog().open_count() == 1 == TradeLog().get_stats()["open"]


def test_open_trade_for_ticker_keeps_its_lane_and_its_exact_match():
    seed_book()
    log = TradeLog()
    assert log.open_trade_for_ticker("AAPL")["id"] == "OPEN"
    assert log.open_trade_for_ticker("AAPL", origin="next_session")["id"] == "OPEN-OUTLOOK"
    assert log.open_trade_for_ticker("NVDA")["id"] == "OPEN-WEAK"      # the ledger does not matter here
    assert log.open_trade_for_ticker("MSFT", origin="next_session") is None
    assert log.open_trade_for_ticker("aapl") is None
    assert log.open_trade_for_ticker("TSLA") is None


def test_a_trade_without_a_level_is_in_no_level():
    seed_trade("NO-LEVEL", confidence_level=None)
    log = TradeLog()
    assert [log.settled_trades(level) for level in range(1, 6)] == [[]] * 5
    with read_memo.scope():
        assert [log.settled_trades(level) for level in range(1, 6)] == [[]] * 5


@pytest.mark.parametrize("read", READS.values(), ids=READS)
def test_no_read_loads_the_table_whole(full_reads, read):
    seed_book()
    assert read(TradeLog())
    assert full_reads == []


@pytest.mark.parametrize("read", READS.values(), ids=READS)
def test_inside_a_read_scope_every_read_filters_the_one_memoised_load(full_reads, monkeypatch, read):
    seed_book()
    log = TradeLog()
    direct = read(log)
    for loader in ("_load_open_trade_records", "_load_ticker_trade_records", "_load_settled_trade_records"):
        monkeypatch.setattr(performance, loader,
                            lambda *a, name=loader: pytest.fail(f"{name} ran inside a read scope"))
    with read_memo.scope():
        scoped = read(log)
        assert len(log._all()) == len(read_memo.peek(read_memo.TRADES)) == 17
    if isinstance(direct, list):
        direct, scoped = by_id(direct), by_id(scoped)
    assert scoped == direct
    assert len(full_reads) == 1


def test_a_failed_read_raises_and_is_never_an_empty_answer(monkeypatch):
    def down(self, **kwargs):
        raise RuntimeError("db down")
    monkeypatch.setattr(TradeRepository, "list_all", down)
    for read in READS.values():
        with pytest.raises(RuntimeError, match="db down"):
            read(TradeLog())
```

- [ ] **Step 2: Run them to see them fail**

Needs the local `swing-db` container (`/replicate-prod-db` once per session). Do not run another database test in
this checkout at the same time.

Run: `python scripts/dev/testrun.py file tests/tracking/test_trade_log_narrow_reads.py`
Expected: FAIL with `AttributeError: 'TradeLog' object has no attribute 'open_count'` (and `ticker_trades`,
`settled_trades`). `test_open_trade_for_ticker_keeps_its_lane_and_its_exact_match` already passes: it pins today's
answer. The `open_trade_for_ticker` case of `test_no_read_loads_the_table_whole` fails on a non-empty `full_reads`.

- [ ] **Step 3: Add the `TradeLog` reads**

```diff
--- a/swingbot/core/tracking/performance.py
+++ b/swingbot/core/tracking/performance.py
@@ -750,4 +750,16 @@ def _load_open_trade_records(ticker: str | None = None) -> list[dict]:
 
 
+def _load_ticker_trade_records(ticker: str) -> list[dict]:
+    """v281: one ticker's rows, any status, in the same shape."""
+    from swingbot.core.db.repositories.trades import trades_repo
+    return [_json_record(row) for row in trades_repo().rows_for_ticker(ticker)]
+
+
+def _load_settled_trade_records(confidence_level: int) -> list[dict]:
+    """v281: the finished rows of one confidence level, in the same shape."""
+    from swingbot.core.db.repositories.trades import trades_repo
+    return [_json_record(row) for row in trades_repo().settled_rows(confidence_level)]
+
+
 def _manual_close_quote(ticker: str) -> float | None:
     """The live price a manual close settles at when its caller has none.
@@ -830,4 +842,26 @@ class TradeLog:
                 and (ticker is None or t["ticker"] == ticker)]
 
+    def ticker_trades(self, ticker: str) -> list[dict]:
+        """v281: one ticker's trades in any status, matched exactly. Inside an admin
+        read scope the memoised read is filtered, as in `_open_trades`."""
+        if not read_memo.active():
+            return _load_ticker_trade_records(ticker)
+        return [t for t in self._all() if t["ticker"] == ticker]
+
+    def settled_trades(self, confidence_level: int) -> list[dict]:
+        """v281: the finished trades of one confidence level, read fresh on every call,
+        so a trade closed a moment ago is in. Both ledgers and lanes: `get_stats`
+        applies its own ledger rule."""
+        if not read_memo.active():
+            return _load_settled_trade_records(confidence_level)
+        from swingbot.core.db.repositories.trades import SETTLED_STATUSES
+        return [t for t in self._all() if t["status"] in SETTLED_STATUSES
+                and t.get("confidence_level") == confidence_level]
+
+    def open_count(self) -> int:
+        """v281: exactly `get_stats()["open"]`, from the open rows alone. No finished
+        trade can add an open row: every leg of one expands to a win or a loss."""
+        return self.get_stats(trades=self._open_trades())["open"]
+
     def _listing_base(self, status: str | None) -> list[dict]:
         """What `get_trades` filters: an open listing never needs closed rows."""
@@ -1290,9 +1324,8 @@ class TradeLog:
                   *, expand: bool = True, ledger: str | None = "main") -> dict:
         """
-        `ledger` defaults to "main" (v93 ledger-separation rule). Several
-        Discord command call sites (scanning/loops.py and scanning/presence.py's
-        `open_count = trade_log.get_stats()["open"]`) rely on this default
-        rather than passing `ledger="main"` explicitly -- changing this default
-        would silently reintroduce main+weak pooling at those call sites.
+        `ledger` defaults to "main" (v93 ledger-separation rule). `open_count()`
+        and with it every "N open trades" text rely on this default rather than
+        passing `ledger="main"` explicitly -- changing this default would
+        silently reintroduce main+weak pooling at those call sites.
 
         `trades`, if given, overrides the base trade set the stats are
@@ -1513,9 +1546,5 @@ class TradeLog:
         reverses a regular one; the outlook run passes "next_session".
         """
-        return next(
-            (t for t in self._all()
-             if t["ticker"] == ticker and t["status"] == "open" and t.get("origin") == origin),
-            None,
-        )
+        return next((t for t in self._open_trades(ticker) if t.get("origin") == origin), None)
 
     def close_trade_reversed(self, trade_id: str, exit_price: float) -> dict | None:
```

- [ ] **Step 4: Run the tests to see them pass**

Run, one after the other:

```bash
python scripts/dev/testrun.py file tests/tracking/test_trade_log_narrow_reads.py
python scripts/dev/testrun.py file tests/tracking/test_one_trade_per_ticker.py
python scripts/dev/testrun.py file tests/tracking/test_origin.py
python scripts/dev/testrun.py file tests/tracking/test_origin_pooling.py
python scripts/dev/testrun.py file tests/tracking/test_tradelog_open_reads.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, and the gate reports nothing new.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/tracking/performance.py tests/tracking/test_trade_log_narrow_reads.py
git commit -m "feat(v281): TradeLog reads only the trades it is asked for"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-6: Open-count callers move to `open_count()`

**Model:** sonnet — eight one-line swaps in five files, and every fake log that reaches them.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py:1327`
- Modify: `swingbot/core/scanning/short_run.py:277`
- Modify: `swingbot/commands/scanning/loops.py:378,472,1691`
- Modify: `swingbot/commands/scanning/presence.py:142,225`
- Modify: `swingbot/commands/trades.py:713`
- Create: `tests/commands/test_open_count_callers.py`
- Test: `tests/commands/test_presence_off_loop.py`, `tests/commands/test_loops_notices.py`,
  `tests/commands/parity_cases/trades.py`, `tests/scanning/test_build_alert.py`,
  `tests/scanning/test_short_funnel.py`, `tests/scanning/test_short_lane_scan.py`

**Interfaces:**
- Consumes (V281-5b): `TradeLog.open_count() -> int`, equal to `get_stats()["open"]`.
- Produces: nothing new. The texts keep their wording and their number.

**Rules:**
- The two `asyncio.to_thread` sites stay off the event loop: hand `to_thread` the method, do not call it first.
- Leave every other `get_stats` caller alone: `commands/scanning/commands.py:371`, `commands/trades.py:476,495`,
  `page_bodies.py`, and the per-alert `get_stats(conf.level)` in `scan_run.py`, `short_run.py`, `outlook_run.py`.
  They show more than the open count (index, Handoff 8).
- The fakes keep their `get_stats`, because the per-alert call still uses it.

- [ ] **Step 1: Write the failing caller tests**

Create `tests/commands/test_open_count_callers.py`. It has one test per site, on a log whose `get_stats` fails
the test:

```python
"""v281: every place that only shows "N open trades" asks for the count alone.

`_CountOnlyLog` fails the test when a caller goes back to `get_stats()`, which reads
the whole trades table. That the two async sites stay off the event loop is pinned
in tests/commands/test_presence_off_loop.py."""
import asyncio
import types

import pytest

from swingbot import config
from swingbot.commands import trades as trades_mod
from swingbot.commands.scanning import loops, presence, runstate
from swingbot.core.scanning import scan_run, short_run


class _CountOnlyLog:
    def __init__(self, count=2):
        self.count, self.calls = count, 0

    def open_count(self):
        self.calls += 1
        return self.count

    def get_stats(self, *args, **kwargs):
        pytest.fail("get_stats() reads the whole trades table for one number")

    def get_trades(self, **kwargs):
        return []                              # /summary lists today's trades itself


class _Reply:
    def __init__(self):
        self.embed = None

    async def defer(self):
        return None

    async def send(self, *args, embed=None, **kwargs):
        self.embed = embed


@pytest.fixture
def channel():
    sent = []

    async def send(message=None, **kwargs):
        sent.append(kwargs["embed"].description if "embed" in kwargs else message)
    return types.SimpleNamespace(send=send, sent=sent)


@pytest.fixture
def count_log(monkeypatch):
    log = _CountOnlyLog()
    for module in (loops, presence, trades_mod, short_run):
        monkeypatch.setattr(module, "trade_log", log)
    return log


@pytest.mark.parametrize("count, warned", [(2, True), (1, False)])
def test_the_base_lane_warning(count, warned):
    log = _CountOnlyLog(count)
    ap = types.SimpleNamespace(trade_log=log, account_cfg={"max_open_positions": 2})
    text = scan_run._open_count_warning(ap)
    assert (text is not None and text.startswith("2 paper trades already open (limit 2)")) is warned
    assert warned or text is None
    assert log.calls == 1


def test_the_short_lane_warning(count_log):
    text = short_run._open_positions_warning({"max_open_positions": 2})
    assert text.startswith("2 paper trades already open (limit 2)")
    assert short_run._open_positions_warning({"max_open_positions": 3}) is None
    assert count_log.calls == 2


def test_the_quiet_tick_healthcheck(monkeypatch, count_log):
    posted = []

    async def capture(channel, text):
        posted.append(text)
    monkeypatch.setattr(presence, "_post_healthcheck", capture)
    asyncio.run(loops._post_quiet_tick(None, "10:05", None))
    assert "2 open trade(s)" in posted[0]
    assert count_log.calls == 1


def test_the_heartbeat_line(monkeypatch, count_log, caplog):
    monkeypatch.setattr(loops, "load_watchlist", lambda: ["AAPL"])
    monkeypatch.setattr(loops, "bot", types.SimpleNamespace(latency=None))
    monkeypatch.setattr(loops, "in_session", lambda: True)
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: False)
    with caplog.at_level("INFO", logger=loops.log.name):
        asyncio.run(loops.heartbeat.coro())
    assert "open_trades=2" in caplog.text
    assert count_log.calls == 1


def test_the_bot_online_post(monkeypatch, count_log, channel):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "123")
    monkeypatch.setattr(loops, "bot", types.SimpleNamespace(get_channel=lambda _id: channel))
    asyncio.run(loops._post_bot_online(77))
    assert "open trades: 2" in channel.sent[0]
    assert count_log.calls == 1


def test_the_presence_text(monkeypatch, count_log):
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: True)
    assert presence._presence_text() == "⏸ Paused · 2 open trades"
    count_log.count = 1
    assert presence._presence_text() == "⏸ Paused · 1 open trade"
    assert count_log.calls == 2


def test_the_session_open_message(monkeypatch, count_log, channel):
    monkeypatch.setattr(presence, "_session_was_active", False)
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._check_session_transition(channel))
    assert len(channel.sent) == 1
    assert count_log.calls == 1


def test_the_summary_command(monkeypatch, count_log):
    seen = []
    monkeypatch.setattr(trades_mod.account_module, "get_daily_summary", lambda: {})
    monkeypatch.setattr(trades_mod, "_summary_embed",
                        lambda today, trades, open_count, acct: seen.append(open_count) or "embed")
    reply = _Reply()
    asyncio.run(trades_mod.handle_summary(reply))
    assert seen == [2] and reply.embed == "embed"
    assert count_log.calls == 1
```

- [ ] **Step 2: Run it to see it fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_open_count_callers.py`
Expected: all nine tests FAIL with `get_stats() reads the whole trades table for one number`. This file needs no
database.

- [ ] **Step 3: Swap the eight reads**

```diff
--- a/swingbot/core/scanning/scan_run.py
+++ b/swingbot/core/scanning/scan_run.py
@@ -1325,5 +1325,5 @@ def _log_paper_trade(item, ap: _AlertPass, requote, plan_v2, explanation, nums,
 def _open_count_warning(ap: _AlertPass) -> str | None:
     """The embed's open-position warning, or None under the limit."""
-    open_count = ap.trade_log.get_stats()["open"]
+    open_count = ap.trade_log.open_count()
     max_open = ap.account_cfg.get("max_open_positions", 5)
     warning = None
--- a/swingbot/core/scanning/short_run.py
+++ b/swingbot/core/scanning/short_run.py
@@ -275,5 +275,5 @@ def _should_post(item, require_confirmation) -> bool:
 def _open_positions_warning(account_cfg) -> str | None:
     """The base lane's "N paper trades already open" warning, same wording and limit."""
-    open_count = trade_log.get_stats()["open"]
+    open_count = trade_log.open_count()
     max_open = account_cfg.get("max_open_positions", 5)
     if open_count >= max_open:
--- a/swingbot/commands/scanning/loops.py
+++ b/swingbot/commands/scanning/loops.py
@@ -376,5 +376,5 @@ async def _post_quiet_tick(channel, now_str: str, f: dict | None) -> None:
     # chart) specifically so it doesn't turn into the same noise problem
     # that got this removed the first time.
-    open_count = (await asyncio.to_thread(trade_log.get_stats))["open"]
+    open_count = await asyncio.to_thread(trade_log.open_count)
     healthcheck = notices.healthcheck_text(now_str, f, open_count,
                                            config.SIGNAL_CONFIRMATION_SCANS)
@@ -470,5 +470,5 @@ async def heartbeat():
     log-file-only companion to that, unrelated to anything posted in Discord.
     """
-    open_count = trade_log.get_stats()["open"]
+    open_count = trade_log.open_count()
     watchlist_size = len(load_watchlist())
     latency_ms = round(bot.latency * 1000) if bot.latency else None
@@ -1689,5 +1689,5 @@ async def _post_bot_online(wl_size: int) -> None:
         session_start=config.SESSION_START_HOUR, session_end=config.SESSION_END_HOUR,
         interval=config.SCAN_INTERVAL_MINUTES, watchlist_size=wl_size,
-        open_count=trade_log.get_stats()["open"],
+        open_count=trade_log.open_count(),
         min_level=config.MIN_ALERT_CONFIDENCE_LEVEL)
     await notices.send_guarded(channel, embed, what="bot-online notice")
--- a/swingbot/commands/scanning/presence.py
+++ b/swingbot/commands/scanning/presence.py
@@ -140,5 +140,5 @@ def _presence_text() -> str:
     at all to prove the bot is up right now.
     """
-    open_count = trade_log.get_stats()["open"]
+    open_count = trade_log.open_count()
     plural = "" if open_count == 1 else "s"
     if runstate.is_scan_paused():
@@ -223,5 +223,5 @@ async def _check_session_transition(channel) -> None:
         return
 
-    open_count = (await asyncio.to_thread(trade_log.get_stats))["open"]
+    open_count = await asyncio.to_thread(trade_log.open_count)
     plural = "" if open_count == 1 else "s"
     pool = _WELCOME_MESSAGES if active else _GOODBYE_MESSAGES
--- a/swingbot/commands/trades.py
+++ b/swingbot/commands/trades.py
@@ -711,5 +711,5 @@ async def handle_summary(reply) -> None:
     all_trades = trade_log.get_trades(status="all", limit=None, ledger="main")
     acct = account_module.get_daily_summary()
-    open_count = trade_log.get_stats()["open"]
+    open_count = trade_log.open_count()
     await reply.send(embed=_summary_embed(today, all_trades, open_count, acct))
 
```

- [ ] **Step 4: Give the fake logs the new read**

```diff
--- a/tests/commands/test_presence_off_loop.py
+++ b/tests/commands/test_presence_off_loop.py
@@ -24,7 +24,7 @@ class _TradeLog:
         self.on_loop = []
 
-    def get_stats(self):
+    def open_count(self):
         self.on_loop.append(_on_loop())
-        return {"open": 2}
+        return 2
 
 
--- a/tests/commands/test_loops_notices.py
+++ b/tests/commands/test_loops_notices.py
@@ -22,5 +22,5 @@ def _wire(monkeypatch, chan):
     monkeypatch.setattr(loops, "bot", types.SimpleNamespace(get_channel=lambda _id: chan),
                         raising=False)
-    monkeypatch.setattr(loops, "trade_log", types.SimpleNamespace(get_stats=lambda: {"open": 2}))
+    monkeypatch.setattr(loops, "trade_log", types.SimpleNamespace(open_count=lambda: 2))
 
 
--- a/tests/commands/parity_cases/trades.py
+++ b/tests/commands/parity_cases/trades.py
@@ -69,4 +69,7 @@ class _FakeLog:
                 "win_rate": wins / closed * 100 if closed else None}
 
+    def open_count(self):
+        return self.get_stats()["open"]
+
     def get_stats_by_confidence(self):
         return {lvl: self.get_stats(lvl) for lvl in range(1, 6)}
--- a/tests/scanning/test_build_alert.py
+++ b/tests/scanning/test_build_alert.py
@@ -33,4 +33,7 @@ class TradeLogFake:
         return {"open": len(self.open)}
 
+    def open_count(self):
+        return len(self.open)
+
 
 class Funnel:
--- a/tests/scanning/test_short_funnel.py
+++ b/tests/scanning/test_short_funnel.py
@@ -258,4 +258,7 @@ class _BaseLog:
         return {"win_rate": None, "closed": 0, "open": 1, "n": 0}
 
+    def open_count(self):
+        return 1
+
     def get_trades(self, **k):
         return []
--- a/tests/scanning/test_short_lane_scan.py
+++ b/tests/scanning/test_short_lane_scan.py
@@ -378,4 +378,7 @@ class _FakeLog:
         return {"win_rate": None, "closed": 0, "open": 0, "n": 0}
 
+    def open_count(self):
+        return 0
+
     def get_trades(self, **k):
         return []
@@ -440,6 +443,6 @@ def _capture_embed_args(monkeypatch):
 def test_extra_lane_alert_carries_the_base_open_position_warning(alert_env, monkeypatch):
     class Full(_FakeLog):
-        def get_stats(self, *a, **k):
-            return {"win_rate": None, "closed": 0, "open": 5, "n": 0}
+        def open_count(self):
+            return 5
     monkeypatch.setattr(short_run, "trade_log", Full())
     monkeypatch.setattr(short_run.rs_factors, "intraday_confirms", lambda *a: True)
```

- [ ] **Step 5: Check that no site is left**

Run: `git grep -nE "get_stats\(\)\[|to_thread\(trade_log.get_stats" -- swingbot`
Expected: no output.

- [ ] **Step 6: Run the tests to see them pass**

Run, one after the other:

```bash
python scripts/dev/testrun.py file tests/commands/test_open_count_callers.py
python scripts/dev/testrun.py file tests/commands/test_presence_off_loop.py
python scripts/dev/testrun.py file tests/commands/test_loops_notices.py
python scripts/dev/testrun.py file tests/commands/test_reply_parity.py
python scripts/dev/testrun.py file tests/scanning/test_build_alert.py
python scripts/dev/testrun.py file tests/scanning/test_short_funnel.py
python scripts/dev/testrun.py file tests/scanning/test_short_lane_scan.py
python scripts/dev/testrun.py file tests/scanning/test_v267_issue_rejection.py
```

Expected: `0 failed`. No golden reply changes: `/summary` shows the same text.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py swingbot/commands tests/commands tests/scanning
git commit -m "perf(v281): the open-trade count no longer reads the whole trades table"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-7: Track record and reversal read narrowly

**Model:** opus — the track record moves live confidence levels, and the reversal read closes trades.

**Files:**
- Modify: `swingbot/core/scanning/analyze.py:828-832`
- Modify: `swingbot/core/scanning/scan_run.py:1123-1131` (`_try_reversal`)
- Create: `tests/scanning/test_track_record_read.py`
- Create: `tests/scanning/test_reversal_reads.py`
- Test: `tests/scanning/test_short_funnel.py`, `tests/scanning/test_short_qualify.py`,
  `tests/scanning/test_build_alert.py` (its fake also serves `test_build_alert_checks.py`)

**Interfaces:**
- Consumes (V281-5b): `TradeLog.settled_trades(confidence_level)`, `TradeLog.ticker_trades(ticker)`,
  `TradeLog.open_trade_for_ticker(ticker)`; from `tests/tracking/test_trade_log_narrow_reads.py`: `seed_trade`,
  `seed_book`, `full_reads`, `WIN_LEG`, `LOSS_LEG`.
- Produces: nothing new. `_live_track_record(base_level) -> (win_rate, closed)` and `_try_reversal(...) -> bool` keep
  their signatures.

**Rules:**
- `expand=False` stays written out in the `get_stats` call: `tests/scanning/test_track_record_unexpanded.py` checks it.
- Not a cache. Each scenario reads again, so a trade that closes mid-scan counts at once.
- `get_stats` still applies the main-ledger rule and the level filter. Do not repeat them.
- One difference is intended: a trade without `confidence_level` raised `KeyError` and is now skipped (index,
  Handoff 9). No other result may change.
- `_already_open` and `_reversal_candidate` need no edit: V281-5b changed the read under them. They are tested here.

- [ ] **Step 1: Write the track record tests**

Create `tests/scanning/test_track_record_read.py`:

```python
"""v281: the live track record reads one level's finished trades and stays the same number.

`score_confidence` turns this (win rate, sample) into a level shift of at most one, so a
different number here would re-tier live alerts."""
import pytest

from swingbot.core.scanning import analyze
from swingbot.core.tracking.performance import TradeLog
from tests.tracking.test_trade_log_narrow_reads import (LOSS_LEG, WIN_LEG, full_reads,  # noqa: F401
                                                        seed_book, seed_trade)


def _old_track_record(level):
    """What `_live_track_record` computed before v281: from the whole table."""
    stats = TradeLog().get_stats(level, expand=False)
    return (stats["win_rate"], stats["closed"])


def test_every_level_gives_the_old_track_record():
    seed_book()
    records = {level: analyze._live_track_record(level) for level in range(1, 6)}
    assert records == {level: _old_track_record(level) for level in range(1, 6)}
    # Level 3: win, loss, closed and the scaled manual close. Not the weak trade, not
    # the outlook trade, not the open ones. Level 5: the scaled winner is ONE win.
    assert records[3] == (25.0, 4)
    assert records[5] == (50.0, 4)
    assert records[2] == records[4] == (None, 0)


def test_an_empty_table_has_no_track_record():
    assert analyze._live_track_record(3) == (None, 0) == _old_track_record(3)


def test_a_scaled_out_position_is_one_outcome():
    seed_trade("SCALED", legs=[WIN_LEG, LOSS_LEG])
    assert analyze._live_track_record(3) == (100.0, 1) == _old_track_record(3)


def test_a_trade_that_closes_mid_scan_counts_at_once():
    seed_trade("T1", status="win")
    seed_trade("T2", status="open")
    assert analyze._live_track_record(3) == (100.0, 1)
    seed_trade("T2", status="loss")
    assert analyze._live_track_record(3) == (50.0, 2)


def test_a_trade_without_a_level_is_skipped_not_fatal():
    """The one intended difference: the old full read raised KeyError here."""
    from swingbot.core.db.repositories.trades import TradeRepository
    seed_trade("T1", status="win")
    row = TradeRepository().get("T1")
    row.pop("confidence_level")
    TradeRepository().upsert({**row, "trade_id": "NO-LEVEL"})
    with pytest.raises(KeyError):
        _old_track_record(3)
    assert analyze._live_track_record(3) == (100.0, 1)


def test_the_track_record_never_loads_the_table_whole(full_reads):  # noqa: F811
    seed_book()
    assert analyze._live_track_record(3) == (25.0, 4)
    assert full_reads == []
```

- [ ] **Step 2: Write the reversal tests**

Create `tests/scanning/test_reversal_reads.py`:

```python
"""v281: the reversal path reads one ticker's trades and decides as before."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.market.reversal import reversals_for_ticker
from swingbot.core.scanning import scan_run
from swingbot.core.tracking.performance import TradeLog
from tests.tracking.test_trade_log_narrow_reads import full_reads, seed_trade  # noqa: F401


def _ago(hours):
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def _flip(trade_id, hours, **over):
    seed_trade(trade_id, **{"status": "closed", "close_reason": "reversed", "closed_at": _ago(hours), **over})


def _item(ticker="AAPL", trend="bearish", ok=True):
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, trend=trend),
                           conf=SimpleNamespace(score=90), all_requirements_met=ok)


def _pass(require_confirmation=True):
    return SimpleNamespace(trade_log=TradeLog(), require_confirmation=require_confirmation, reversed_count=0)


@pytest.fixture
def flips(monkeypatch):
    """The `recent_flips` each decision was given; the settlement itself is stubbed."""
    for key, value in {"REVERSAL_ENABLED": True, "REVERSAL_MIN_HOLD_HOURS": 1.0, "REVERSAL_COOLDOWN_HOURS": 24.0,
                       "REVERSAL_MIN_CONF_MARGIN": 5.0, "REVERSAL_MAX_PER_DAY": 1}.items():
        monkeypatch.setattr(config, key, value)
    seen, real = [], scan_run.evaluate_reversal

    def spy(*args, **kwargs):
        seen.append(kwargs["recent_flips"])
        return real(*args, **kwargs)
    monkeypatch.setattr(scan_run, "evaluate_reversal", spy)
    monkeypatch.setattr(scan_run.fetch, "get_current_price", lambda *a, **k: 100.0)
    monkeypatch.setattr(scan_run, "_settle_reversal", lambda log, trade, price: {"id": trade["id"]})
    return seen


def _open_long(ticker="AAPL"):
    seed_trade(f"{ticker}-OPEN", ticker=ticker, status="open", confidence_score=60, opened_at=_ago(48))


def test_the_flip_history_equals_the_old_full_read(flips):
    _open_long()
    _flip("F1", 100)
    _flip("F2", 50)
    _flip("F3", 75, origin="next_session", ledger="weak")      # every lane and ledger, as before
    _flip("OTHER", 60, ticker="MSFT")
    seed_trade("STOPPED", status="loss", closed_at=_ago(10))
    ap = _pass()
    scan_run._try_reversal(_item(), ap, ap.trade_log.open_trade_for_ticker("AAPL"))
    [got] = flips
    assert [trade["id"] for trade in got] == ["F2", "F3", "F1"]
    assert got == reversals_for_ticker(TradeLog().get_trades(status=None, limit=None), "AAPL")


@pytest.mark.parametrize("flipped, reversed_", [("MSFT", True), ("AAPL", False)])
def test_the_cooldown_still_counts_only_this_tickers_flips(flips, flipped, reversed_):
    _open_long()
    _flip("RECENT", 2, ticker=flipped)
    ap = _pass()
    assert scan_run._already_open(_item(), ap) is not reversed_
    assert ap.reversed_count == int(reversed_)


def test_the_guards_answer_without_a_trade_on_the_ticker():
    _open_long("MSFT")
    seed_trade("DONE")
    assert scan_run._already_open(_item(), _pass()) is False
    assert scan_run._reversal_candidate(_item(), _pass()) is False


@pytest.mark.parametrize("trend, candidate", [("bearish", True), ("bullish", False)])
def test_a_reversal_candidate_is_an_open_trade_of_the_other_direction(trend, candidate):
    _open_long()
    assert scan_run._reversal_candidate(_item(trend=trend), _pass()) is candidate
    assert scan_run._reversal_candidate(_item(trend=trend), _pass(require_confirmation=False)) is False


def test_no_step_of_the_reversal_path_loads_the_table_whole(flips, full_reads):  # noqa: F811
    _open_long()
    _flip("OLD", 100)
    ap = _pass()
    assert scan_run._reversal_candidate(_item(), ap) is True
    assert scan_run._already_open(_item(), ap) is False
    assert len(flips) == 1 and ap.reversed_count == 1
    assert full_reads == []
```

- [ ] **Step 3: Run them to see the right ones fail**

Both files need the local `swing-db` container (`/replicate-prod-db` once per session).

Run: `python scripts/dev/testrun.py file tests/scanning/test_track_record_read.py`, then
`python scripts/dev/testrun.py file tests/scanning/test_reversal_reads.py`
Expected, three failures: `test_a_trade_without_a_level_is_skipped_not_fatal` (`KeyError: 'confidence_level'`), and
`test_the_track_record_never_loads_the_table_whole` and `test_no_step_of_the_reversal_path_loads_the_table_whole`
(both `assert [{}] == []`). The others pass already: they pin today's answers.

- [ ] **Step 4: Read narrowly**

```diff
--- a/swingbot/core/scanning/analyze.py
+++ b/swingbot/core/scanning/analyze.py
@@ -828,6 +828,9 @@ def _live_monitor_open(ticker, df, live_price=None):
 def _live_track_record(base_level: int) -> tuple:
     """`expand=False` (v79): ONE outcome per position, not one per scaled-out
-    leg -- see the call site in `_scan_one` and TradeLog.get_stats."""
-    stats = trade_log.get_stats(base_level, expand=False)
+    leg -- see the call site in `_scan_one` and TradeLog.get_stats.
+    v281: read for every scenario, so only this level's finished trades are fetched.
+    A narrower read, not a cache: a trade closed mid-scan counts at once."""
+    stats = trade_log.get_stats(base_level, trades=trade_log.settled_trades(base_level),
+                                expand=False)
     return (stats["win_rate"], stats["closed"])
 
--- a/swingbot/core/scanning/scan_run.py
+++ b/swingbot/core/scanning/scan_run.py
@@ -1128,5 +1128,5 @@ def _try_reversal(item, ap: _AlertPass, existing_trade: dict) -> bool:
         now=datetime.now(timezone.utc),
         recent_flips=reversals_for_ticker(
-            ap.trade_log.get_trades(status=None, limit=None), result.ticker),
+            ap.trade_log.ticker_trades(result.ticker), result.ticker),
         enabled=config.REVERSAL_ENABLED,
         min_hold_hours=config.REVERSAL_MIN_HOLD_HOURS,
```

- [ ] **Step 5: Update the three doubles that reach these reads**

`_BaseLog` and `TradeLogFake` stand in for the whole log in tests that run the real `_try_reversal`.
`test_short_qualify.py` runs without a database and patches only `get_stats`, so the new argument would open one.

```diff
--- a/tests/scanning/test_short_funnel.py
+++ b/tests/scanning/test_short_funnel.py
@@ -264,4 +264,7 @@ class _BaseLog:
         return []
 
+    def ticker_trades(self, ticker):
+        return []
+
 
 def _base_alert_scan(monkeypatch, reversal_allowed):
--- a/tests/scanning/test_short_qualify.py
+++ b/tests/scanning/test_short_qualify.py
@@ -67,4 +67,5 @@ def offline(monkeypatch):
     """No journal, no stop flag, no Postgres: the analysis reads only its inputs."""
     monkeypatch.setattr(analyze.trade_log, "update_open_trades", lambda *a, **k: [])
+    monkeypatch.setattr(analyze.trade_log, "settled_trades", lambda level: [])
     monkeypatch.setattr(analyze.trade_log, "get_stats", lambda *a, **k: {"win_rate": None, "closed": 0})
     monkeypatch.setattr(analyze, "_check_near_close", lambda *a, **k: [])
--- a/tests/scanning/test_build_alert.py
+++ b/tests/scanning/test_build_alert.py
@@ -23,4 +23,7 @@ class TradeLogFake:
         return list(self.open)
 
+    def ticker_trades(self, ticker):
+        return [t for t in self.open if t["ticker"] == ticker]
+
     def log_trade(self, **kw):
         self.trace.append("log_trade")
```

- [ ] **Step 6: Run the tests to see them pass**

Run, one after the other:

```bash
python scripts/dev/testrun.py file tests/scanning/test_track_record_read.py
python scripts/dev/testrun.py file tests/scanning/test_reversal_reads.py
python scripts/dev/testrun.py file tests/scanning/test_track_record_unexpanded.py
python scripts/dev/testrun.py file tests/scanning/test_short_qualify.py
python scripts/dev/testrun.py file tests/scanning/test_short_funnel.py
python scripts/dev/testrun.py file tests/scanning/test_build_alert.py
python scripts/dev/testrun.py file tests/scanning/test_build_alert_checks.py
python scripts/dev/testrun.py file tests/scanning/test_reversal_placeholder.py
python scripts/dev/testrun.py file tests/scanning/test_early_post_scenarios.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, and the gate reports nothing new.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/analyze.py tests/scanning/test_track_record_read.py tests/scanning/test_short_qualify.py
git commit -m "perf(v281): the live track record reads one level's finished trades"
git add swingbot/core/scanning/scan_run.py tests/scanning/test_reversal_reads.py tests/scanning/test_short_funnel.py tests/scanning/test_build_alert.py
git commit -m "perf(v281): the reversal check reads one ticker's trades"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.

### Task V281-8: The realised sum reads only its fields

**Model:** sonnet — one function split into three helpers; the parity test holds it to the cent.

**Files:**
- Modify: `swingbot/core/planning/account.py:75-126`
- Test: `tests/planning/test_sum_realized_pnl_db.py`, `tests/infra/test_read_memo_stores.py`

**Interfaces:**
- Consumes (V281-5): `TradeRepository.realized_rows(*, conn=None) -> list[dict]`, rows of `trade_id`, `status`,
  `realized_pnl_amount`, `has_legs`; existing `Repository.get(key, *, conn=None)`, `settle_legs(trade)`,
  `read_memo.records`, `read_memo.TRADE_ROWS`. From V281-2: the test double `_Repo.get(key, **kwargs)`, which records
  `(key, kwargs)` in `.gets`.
- Produces: `_sum_realized_pnl(*, conn=None) -> float`, same signature and same value. The private `_trade_rows(conn)`
  is gone; nothing else used it.

**Rules:**
- With a `conn` both reads run on it: `account_reset` sums before and after its own deletes in one transaction.
- Inside an admin read scope, and without a `conn`, the memoised full rows are used and no single row is read.
- The `float()` loop that skips a bad amount stays in Python. Do not sum in SQL.
- These are raw rows (`trade_id`, `horizon`), not `TradeLog`'s shape.
- `_with_conn` stays, and its two callers with it: tests replace `_sum_realized_pnl` with a zero-argument double.

- [ ] **Step 1: Write the parity and load tests**

In `tests/planning/test_sum_realized_pnl_db.py`, replace the import block (keep the module docstring and `_closed`):

```python
import pytest

from swingbot.core.db.codec import normalise
from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import read_memo
from swingbot.core.planning.account import _sum_realized_pnl
from swingbot.core.tracking.performance import settle_legs

LEGS = [{"fraction": 0.5, "exit_price": 103.33, "r": 0.67, "reason": "tp1"},
        {"fraction": 0.5, "exit_price": 98.01, "r": -0.4, "reason": "manual"}]
```

Append at the end of the file:

```python
# ---- v281: the narrow read ----------------------------------------------------

def _seed(trade_id, **over):
    TradeRepository().upsert({**_closed(trade_id, None), "entry": 100.0, "stop_loss": 95.0,
                              "shares": 7, **over})


def _book():
    """Amounts, rederived legs, open trades, and values the loop has to skip."""
    _seed("AMOUNT", realized_pnl_amount=100.10)
    _seed("AMOUNT-AND-LEGS", realized_pnl_amount=-40.33, legs=LEGS)
    _seed("LEGS-WIN", legs=LEGS)
    _seed("LEGS-LOSS", status="loss", direction="bearish", legs=LEGS)
    _seed("LEGS-CLOSED", status="closed", legs=LEGS)
    _seed("LEGS-NO-SHARES", shares=None, legs=LEGS)
    _seed("EMPTY-LEGS", legs=[])
    _seed("MANUAL", status="closed")
    _seed("OPEN", status="open", closed_at=None)
    _seed("OPEN-SCALED", status="open", closed_at=None, legs=LEGS[:1])
    _seed("TEXT", realized_pnl_amount="12.5")
    _seed("NOT-A-NUMBER", realized_pnl_amount="n/a")
    _seed("ODD", realized_pnl_amount=[1.0])


def _old_sum():
    """The replaced read: every row, whole, filtered in Python."""
    total = 0.0
    for trade in normalise(TradeRepository().list_all()):
        pnl = trade.get("realized_pnl_amount")
        if pnl is None and trade.get("legs") and trade.get("status") in ("win", "loss", "closed"):
            pnl = settle_legs(trade)
        try:
            total += float(pnl) if pnl is not None else 0.0
        except (TypeError, ValueError):
            pass
    return round(total, 2)


@pytest.fixture
def reads(monkeypatch):
    """Each full-table read, and the id of each single row read."""
    seen = {"all": 0, "get": []}
    real_all, real_get = TradeRepository.list_all, TradeRepository.get

    def list_all(self, **kwargs):
        seen["all"] += 1
        return real_all(self, **kwargs)

    def get(self, key_value, **kwargs):
        seen["get"].append(key_value)
        return real_get(self, key_value, **kwargs)
    monkeypatch.setattr(TradeRepository, "list_all", list_all)
    monkeypatch.setattr(TradeRepository, "get", get)
    return seen


def test_narrow_sum_equals_the_full_read_sum():
    _book()
    # 100.10 - 40.33 + 12.5, and the legs: +4.69 long, -4.69 short, +4.69 long.
    assert _sum_realized_pnl() == _old_sum() == 76.96
    with read_memo.scope():
        assert _sum_realized_pnl() == 76.96


def test_an_empty_table_sums_to_zero():
    assert _sum_realized_pnl() == 0.0 == _old_sum()


def test_only_a_settled_trade_without_an_amount_is_read_whole(reads):
    _book()
    _sum_realized_pnl()
    assert reads["all"] == 0
    assert sorted(reads["get"]) == ["LEGS-CLOSED", "LEGS-LOSS", "LEGS-NO-SHARES", "LEGS-WIN"]


def test_a_read_scope_loads_the_whole_rows_once_and_no_single_row(reads):
    _book()
    with read_memo.scope():
        assert _sum_realized_pnl() == _sum_realized_pnl()
        assert len(read_memo.peek(read_memo.TRADE_ROWS)) == 13
    assert reads == {"all": 1, "get": []}


def test_a_trade_settled_between_the_two_reads_counts_once(monkeypatch):
    """The narrow row still owes its legs; by the full read the amount is stored."""
    _seed("T1", legs=LEGS)
    real_get = TradeRepository.get

    def settle_first(self, key_value, **kwargs):
        monkeypatch.setattr(TradeRepository, "get", real_get)
        _seed("T1", legs=LEGS, realized_pnl_amount=50.0)
        return real_get(self, key_value, **kwargs)
    monkeypatch.setattr(TradeRepository, "get", settle_first)
    assert _sum_realized_pnl() == 50.0


def test_a_trade_deleted_between_the_two_reads_counts_nothing(monkeypatch):
    _seed("T1", legs=LEGS)
    _seed("T2", realized_pnl_amount=5.0)
    monkeypatch.setattr(TradeRepository, "get", lambda self, key_value, **kwargs: None)
    assert _sum_realized_pnl() == 5.0


def test_a_callers_transaction_sees_its_own_uncommitted_rows(db_conn):
    """account_reset sums before and after its deletes on one connection: the leg
    fallback must run there too, or it would not find the row."""
    TradeRepository().insert({**_closed("T1", None), "entry": 100.0, "shares": 7, "legs": LEGS}, conn=db_conn)
    TradeRepository().insert(_closed("T2", 5.0), conn=db_conn)
    with read_memo.scope():
        assert _sum_realized_pnl(conn=db_conn) == 9.69
        assert read_memo.peek(read_memo.TRADE_ROWS) is None
    assert _sum_realized_pnl() == 0.0


def test_a_failed_read_raises_and_is_never_a_zero_sum(monkeypatch):
    def down(self, **kwargs):
        raise RuntimeError("db down")
    monkeypatch.setattr(TradeRepository, "realized_rows", down)
    with pytest.raises(RuntimeError, match="db down"):
        _sum_realized_pnl()
```

- [ ] **Step 2: Update the memo double and its expectations**

```diff
--- a/tests/infra/test_read_memo_stores.py
+++ b/tests/infra/test_read_memo_stores.py
@@ -37,8 +37,15 @@ REALIZED = 40.0          # 50.0 + (-10.0); T3 is open
 class _Repo:
     """A repository double: fresh nested rows per call. `calls` holds each list_all's
-    kwargs, `gets` each single-row read's (key, kwargs)."""
+    kwargs, `realized_calls` each realized_rows', `gets` each single-row read's
+    (key, kwargs)."""
 
     def __init__(self, rows):
-        self.rows, self.calls, self.gets = rows, [], []
+        self.rows, self.calls, self.gets, self.realized_calls = rows, [], [], []
+
+    def realized_rows(self, **kwargs):
+        self.realized_calls.append(kwargs)
+        return [{"trade_id": row["trade_id"], "status": row["status"],
+                 "realized_pnl_amount": row["realized_pnl_amount"], "has_legs": bool(row["legs"])}
+                for row in self.rows]
 
     def get(self, key, **kwargs):
@@ -73,5 +80,8 @@ def test_outside_a_scope_every_read_is_a_fresh_query(trades, plans):
     PlanStore().records()
     assert PlanStore().get_record("P1")["created_at"] == "2026-01-02T08:00:00+00:00"
-    assert trades.calls == [{}, {}, {}, {}]           # list_all() with no arguments, as today
+    assert trades.calls == [{}, {}]                   # the two TradeLog reads, as before
+    # v281: each sum reads four fields per trade, plus T2's full row for its legs.
+    assert trades.realized_calls == [{"conn": None}] * 2
+    assert trades.gets == [("T2", {"conn": None})] * 2
     assert plans.calls == [{}]
     assert plans.gets == [("P1", {"conn": None})]     # v281: one row, not the table
@@ -87,4 +97,5 @@ def test_inside_a_scope_each_key_loads_once(trades, plans):
         assert account._sum_realized_pnl() == REALIZED
         assert len(trades.calls) == 2                  # TRADE_ROWS is its own key
+        assert trades.realized_calls == trades.gets == []
         PlanStore().records()
         PlanStore().get_record("P1")
@@ -120,5 +131,7 @@ def test_a_transaction_never_reads_through_the_memo(trades):
         assert account._sum_realized_pnl() == REALIZED
         assert read_memo.peek(read_memo.TRADE_ROWS) is not None
-    assert trades.calls == [{"conn": conn}, {"conn": conn}, {}]
+    assert trades.calls == [{}]                       # only the last call, through the memo
+    assert trades.realized_calls == [{"conn": conn}] * 2
+    assert trades.gets == [("T2", {"conn": conn})] * 2
 
 
@@ -139,6 +152,7 @@ def test_the_stores_call_the_memo_through_its_module(trades, plans, monkeypatch)
     monkeypatch.setattr(read_memo, "records", lambda key, loader: seen.append(key) or real_records(key, loader))
     monkeypatch.setattr(read_memo, "mapping", lambda key, loader: seen.append(key) or real_mapping(key, loader))
-    TradeLog()._all()
-    account._sum_realized_pnl()
-    PlanStore().records()
+    with read_memo.scope():
+        TradeLog()._all()
+        account._sum_realized_pnl()
+        PlanStore().records()
     assert seen == [read_memo.TRADES, read_memo.TRADE_ROWS, read_memo.PLANS]
```

- [ ] **Step 3: Run them to see the right ones fail**

The first file needs the local `swing-db` container (`/replicate-prod-db` once per session); the second does not.

Run: `python scripts/dev/testrun.py file tests/planning/test_sum_realized_pnl_db.py`, then
`python scripts/dev/testrun.py file tests/infra/test_read_memo_stores.py`
Expected: in the first file `test_only_a_settled_trade_without_an_amount_is_read_whole`, the two
`..._between_the_two_reads_...` tests and `test_a_failed_read_raises_and_is_never_a_zero_sum` fail; the parity tests
pass already. In the second, `test_outside_a_scope_every_read_is_a_fresh_query` and
`test_a_transaction_never_reads_through_the_memo` fail on the recorded calls.

- [ ] **Step 4: Read four fields per trade**

```diff
--- a/swingbot/core/planning/account.py
+++ b/swingbot/core/planning/account.py
@@ -77,4 +77,7 @@ log = logging.getLogger(__name__)
 _MAX_BALANCE_HISTORY = 5000
 
+# The trade statuses whose legs are final, so an amount may be rederived from them.
+_SETTLED_STATUSES = ("win", "loss", "closed")
+
 
 def _with_conn(conn) -> dict:
@@ -85,13 +88,37 @@ def _with_conn(conn) -> dict:
 
 
-def _trade_rows(conn) -> list[dict]:
-    """Every trades row, normalised. Inside a caller's transaction (``conn``): read
-    on it and never memoised. Standalone: through the v205 read memo, which outside
-    an admin read scope is today's direct ``list_all()``."""
+def _realized_rows(conn) -> list[dict]:
+    """One row per trade for the realised sum. Inside an admin read scope: the scope's
+    memoised full rows. Everywhere else, and always inside a caller's transaction
+    (``conn``): v281's narrow read, whose rows say only whether a trade has legs."""
     from swingbot.core.db.codec import normalise
     from swingbot.core.db.repositories.trades import trades_repo
-    if conn is not None:
-        return normalise(trades_repo().list_all(conn=conn))
-    return read_memo.records(read_memo.TRADE_ROWS, lambda: normalise(trades_repo().list_all()))
+    if conn is None and read_memo.active():
+        return read_memo.records(read_memo.TRADE_ROWS, lambda: normalise(trades_repo().list_all()))
+    return trades_repo().realized_rows(conn=conn)
+
+
+def _settled_amount(row: dict) -> float | None:
+    """The row's realised P&L, or None while nothing is settled."""
+    pnl = row.get("realized_pnl_amount")
+    if pnl is None and row.get("legs") and row.get("status") in _SETTLED_STATUSES:
+        # v2 two-leg trade whose realized_pnl_amount never got written
+        # (e.g. a crash between leg append and settle) -- rederive it
+        # from the legs themselves rather than treating it as unsettled.
+        from swingbot.core.tracking.performance import settle_legs
+        return settle_legs(row)
+    return pnl
+
+
+def _with_legs(row: dict, conn) -> dict:
+    """The trade's full row when a narrow row says its amount must come from its legs,
+    else ``row``. The full row is judged from scratch, so a trade settled between the
+    two reads counts once, by its stored amount."""
+    if not row.get("has_legs") or row["realized_pnl_amount"] is not None \
+            or row["status"] not in _SETTLED_STATUSES:
+        return row
+    from swingbot.core.db.codec import normalise
+    from swingbot.core.db.repositories.trades import trades_repo
+    return normalise(trades_repo().get(row["trade_id"], conn=conn) or {})
 
 
@@ -109,14 +136,7 @@ def _sum_realized_pnl(*, conn=None) -> float:
     banked scale-out leg.
     """
-    trades = _trade_rows(conn)
     total = 0.0
-    for t in trades:
-        pnl = t.get("realized_pnl_amount")
-        if pnl is None and t.get("legs") and t.get("status") in ("win", "loss", "closed"):
-            # v2 two-leg trade whose realized_pnl_amount never got written
-            # (e.g. a crash between leg append and settle) -- rederive it
-            # from the legs themselves rather than treating it as unsettled.
-            from swingbot.core.tracking.performance import settle_legs
-            pnl = settle_legs(t)
+    for row in _realized_rows(conn):
+        pnl = _settled_amount(_with_legs(row, conn))
         if pnl is not None:
             try:
```

- [ ] **Step 5: Run the tests to see them pass**

Run, one after the other:

```bash
python scripts/dev/testrun.py file tests/planning/test_sum_realized_pnl_db.py
python scripts/dev/testrun.py file tests/infra/test_read_memo_stores.py
python scripts/dev/testrun.py file tests/planning/test_account_legs.py
python scripts/dev/testrun.py file tests/planning/test_account_seed_validation.py
python scripts/dev/testrun.py file tests/tracking/test_account_reset.py
python scripts/dev/testrun.py file tests/tracking/test_tradelog_conn.py
python scripts/dev/testrun.py file tests/admin_perf/test_analytics_loads.py
python scripts/dev/testrun.py file tests/admin_perf/test_read_scope_routes.py
python scripts/dev/complexity_gate.py
```

Expected: `0 failed`, no skips, and the gate reports nothing new.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/account.py tests/planning/test_sum_realized_pnl_db.py tests/infra/test_read_memo_stores.py
git commit -m "perf(v281): the realised sum reads four fields per trade"
```

The author and committer must be `caominhgiahuy@gmail.com`. The message is the subject line only.
