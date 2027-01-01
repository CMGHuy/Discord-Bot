# v282 — Scan and issue a trade in under 30 seconds — Part 2: the trade digest

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2027-01-01-v282-scan-and-issue-under-30s-design.md](../specs/2027-01-01-v282-scan-and-issue-under-30s-design.md)
**Index:** [2027-01-01-v282-scan-and-issue-under-30s_0-index.md](2027-01-01-v282-scan-and-issue-under-30s_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the bot stops parsing the whole trade table for each scenario, alert and logged trade. V282-3 adds
the two queries and the snapshot they share, V282-4 the digest, V282-5 moves `TradeLog`'s reads onto it, and V282-5b
moves the three alert builders and switches it on in `bot.py`. Until V282-5b the running bot behaves as today.

Order: V282-3 → V282-4 → V282-5 → V282-5b.

**Database.** Most tests here use `tests/conftest.py`'s test database in the shared `swing-db` container. Run
`/replicate-prod-db` once per session before the first run, and never run two database test files at the same time in
one worktree. A run that reports *skipped* proves nothing: start the container. Never print a database URL.

# Phase A — Release A: the trade digest

### Task V282-3: Row versions and a read snapshot

**Model:** sonnet — two queries and one context manager, but the isolation level must not leak into the pool.

**Files:**
- Create: `tests/db/test_trades_row_versions.py`
- Modify: `swingbot/core/db/engine.py` (append after `transaction`, which ends at :149)
- Modify: `swingbot/core/db/repositories/trades.py` (before `open_for_ticker`)

**Interfaces:**
- Consumes: `engine.get_engine()`, `Repository.list_all(conn=, where=)`, both existing.
- Produces, for V282-4:
  - `engine.read_snapshot(*, statement_timeout_ms: int)`: context manager yielding a read-only `REPEATABLE READ` connection
  - `TradeRepository.row_versions(*, conn=None) -> dict[str, str]`: trade id → `xmin` as text
  - `TradeRepository.rows_by_ids(ids, *, conn=None) -> list[dict]`: the shape of `list_all`

- [ ] **Step 1: Write the failing tests**

Create `tests/db/test_trades_row_versions.py`:

```python
"""v282: every trade's row version, a batch of rows by id, and the read snapshot both run in."""
import pytest
import sqlalchemy as sa
from sqlalchemy import exc as sa_exc

from swingbot.core.db import engine as engine_module
from swingbot.core.db.engine import read_snapshot, transaction
from swingbot.core.db.repositories.trades import TradeRepository


def _trade(trade_id, **over):
    return {"trade_id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon": "2w",
            "direction": "bullish", "status": "open", "opened_at": "2026-01-02T15:00:00+00:00",
            "confidence_level": 3, **over}


def _seed(*trade_ids):
    for trade_id in trade_ids:
        TradeRepository().insert(_trade(trade_id))


def _shown(conn, name):
    return conn.execute(sa.text(f"SHOW {name}")).scalar_one()


def test_only_the_written_row_changes_its_version():
    _seed("T1", "T2")
    repo = TradeRepository()
    before = repo.row_versions()
    assert sorted(before) == ["T1", "T2"] and all(v.isdigit() for v in before.values())
    assert repo.row_versions() == before                       # a read moves nothing
    repo.patch("T1", {"status": "win"})
    after = repo.row_versions()
    assert after["T1"] != before["T1"] and after["T2"] == before["T2"]


def test_a_deleted_trade_has_no_version_and_an_empty_table_has_none():
    assert TradeRepository().row_versions() == {}
    _seed("T1", "T2")
    TradeRepository().delete("T1")
    assert list(TradeRepository().row_versions()) == ["T2"]


def test_rows_by_ids_gives_the_list_all_rows_of_the_known_ids():
    _seed("T1", "T2", "T3")
    repo = TradeRepository()
    whole = {row["trade_id"]: row for row in repo.list_all()}
    got = {row["trade_id"]: row for row in repo.rows_by_ids(["T1", "T3", "GONE"])}
    assert got == {"T1": whole["T1"], "T3": whole["T3"]}


def test_no_ids_run_no_query(monkeypatch):
    monkeypatch.setattr(TradeRepository, "list_all", lambda self, **k: pytest.fail("queried"))
    assert TradeRepository().rows_by_ids([]) == []


def test_every_query_of_a_snapshot_sees_the_same_moment():
    _seed("T1")
    repo = TradeRepository()
    with read_snapshot(statement_timeout_ms=2000) as conn:
        first = repo.row_versions(conn=conn)
        _seed("T2")                                            # another connection commits
        repo.patch("T1", {"status": "win"})
        assert repo.row_versions(conn=conn) == first
        (row,) = repo.rows_by_ids(["T1", "T2"], conn=conn)
        assert (row["trade_id"], row["status"]) == ("T1", "open")
    assert sorted(repo.row_versions()) == ["T1", "T2"]


def test_a_snapshot_refuses_a_write():
    with pytest.raises(sa_exc.DBAPIError, match="read-only transaction"):
        with read_snapshot(statement_timeout_ms=2000) as conn:
            TradeRepository().insert(_trade("T1"), conn=conn)
    assert TradeRepository().row_versions() == {}


def test_the_settings_end_with_the_transaction(monkeypatch, db_engine):
    """One pooled connection, used twice: the second use must see the defaults again."""
    single = sa.create_engine(db_engine.url, pool_size=1, max_overflow=0)
    monkeypatch.setattr(engine_module, "get_engine", lambda: single)
    names = ("transaction_isolation", "transaction_read_only", "statement_timeout")
    try:
        with transaction() as conn:
            defaults = [_shown(conn, name) for name in names]
        with read_snapshot(statement_timeout_ms=1234) as conn:
            assert [_shown(conn, name) for name in names] == ["repeatable read", "on", "1234ms"]
        with transaction() as conn:
            assert [_shown(conn, name) for name in names] == defaults
    finally:
        single.dispose()


def test_a_slow_statement_is_cancelled():
    with pytest.raises(sa_exc.DBAPIError) as caught:
        with read_snapshot(statement_timeout_ms=100) as conn:
            conn.execute(sa.text("SELECT pg_sleep(5)"))
    assert caught.value.orig.sqlstate == "57014"               # query_canceled


@pytest.mark.parametrize("ms", [0, -1])
def test_a_timeout_that_means_no_limit_is_refused(ms):
    with pytest.raises(ValueError, match="statement_timeout_ms"):
        with read_snapshot(statement_timeout_ms=ms):
            pytest.fail("entered")
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/db/test_trades_row_versions.py
```

Expected: `ImportError: cannot import name 'read_snapshot'`.

- [ ] **Step 3: Add the snapshot**

Append to `swingbot/core/db/engine.py`. `SET TRANSACTION` must be the first statement, before any query:

```python
@contextmanager
def read_snapshot(*, statement_timeout_ms: int):
    """v282: yield a read-only connection whose queries all see one moment of the database.

    ``REPEATABLE READ`` and the timeout hold for this transaction only, so a pooled
    connection goes back unchanged. The snapshot is taken by the first query, not on
    entry. A statement past the timeout raises the driver's error; 0 would mean "no
    limit" to Postgres, so it is refused.
    """
    ms = int(statement_timeout_ms)
    if ms <= 0:
        raise ValueError(f"statement_timeout_ms must be positive, got {statement_timeout_ms!r}")
    with get_engine().begin() as conn:
        conn.execute(sa.text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        conn.execute(sa.text(f"SET LOCAL statement_timeout = '{ms}ms'"))
        yield conn
```

- [ ] **Step 4: Add the two queries**

In `swingbot/core/db/repositories/trades.py`, insert above `open_for_ticker`:

```python
    def row_versions(self, *, conn=None) -> dict[str, str]:
        """v282: trade id -> row version (``xmin`` as text) of every trade. Every committed
        write moves a row's version, whatever its ``updated_at`` says; a deleted row is gone."""
        statement = sa.select(trades.c.trade_id, sa.cast(sa.literal_column("trades.xmin"), sa.Text))
        with self._tx(conn) as connection:
            return {trade_id: version for trade_id, version in connection.execute(statement).all()}

    def rows_by_ids(self, ids, *, conn=None) -> list[dict]:
        """v282: the named trades, in ``list_all``'s shape and in no order; an unknown id
        gives no row, and no ids run no query."""
        wanted = list(ids)
        if not wanted:
            return []
        return self.list_all(conn=conn, where=trades.c.trade_id.in_(wanted))
```

`xmin` is a system column, so it is no part of the schema and needs no migration. `analytics/fingerprints.py` reads
it the same way.

- [ ] **Step 5: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/db/test_trades_row_versions.py
python scripts/dev/testrun.py file tests/db/test_lock_timeout.py
python scripts/dev/testrun.py file tests/db/test_trades_narrow_reads.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/engine.py swingbot/core/db/repositories/trades.py tests/db/test_trades_row_versions.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): read trade row versions in one snapshot"
```

### Task V282-4: The trade digest

**Model:** opus — a stale answer here would silently change scores and sizes; every failure must reach the direct read.

**Files:**
- Create: `swingbot/core/tracking/trade_digest.py`
- Create: `tests/tracking/test_trade_digest.py`
- Modify: `tests/infra/test_swallowed_ratchet.py:45` (the tag areas), `:235`, `:270`

**Interfaces:**
- Consumes (V282-3): `read_snapshot(*, statement_timeout_ms)`, `TradeRepository.row_versions(conn=)`,
  `TradeRepository.rows_by_ids(ids, conn=)`. Existing: `performance._json_record`, `read_memo.active()`, `swallowed()`.
- Produces: `FIELDS: tuple[str, ...]`, `LOAD_BATCH = 250`, `install() -> None`, `uninstall() -> None`,
  `installed() -> bool`, `read(direct: Callable[[], list[dict]], keep: Callable[[dict], bool] | None = None) -> list[dict]`,
  `stats() -> dict` (`records`, `refreshes`, `fallbacks`). Swallowed tag `tracking.trade_digest`.

Decisions the code carries:

- The held rows are taken out before a check and put back only after it passes, so any error leaves the digest empty.
- A caller that waits 2 s for the lock falls back but drops nothing: another thread owns that refresh.
- `direct()` runs outside the handler. If the database is down, the caller sees today's error.

- [ ] **Step 1: Write the failing tests**

Create `tests/tracking/test_trade_digest.py`:

```python
"""v282: the trade digest is checked on every use, or the caller reads directly."""
import pytest
import sqlalchemy as sa

from swingbot.core.db import engine as engine_module
from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import read_memo
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.tracking import trade_digest
from swingbot.core.tracking.performance import TradeLog
from tests.tracking.test_trade_log_narrow_reads import by_id, seed_book, seed_trade

DIRECT = [{"id": "DIRECT"}]


def direct():
    return DIRECT


def never():
    pytest.fail("fell back to the direct read")


def swallowed_count():
    return swallowed_mod.snapshot().get("tracking.trade_digest", {}).get("count", 0)


@pytest.fixture
def digest():
    swallowed_mod.reset()
    trade_digest.install()
    yield trade_digest
    trade_digest.uninstall()
    swallowed_mod.reset()


@pytest.fixture
def loads(monkeypatch):
    """The ids of every load query."""
    seen, real = [], TradeRepository.rows_by_ids

    def spy(self, ids, **kwargs):
        seen.append(sorted(ids))
        return real(self, ids, **kwargs)
    monkeypatch.setattr(TradeRepository, "rows_by_ids", spy)
    return seen


# --- off by default -----------------------------------------------------------------

def test_not_installed_every_caller_reads_directly(monkeypatch):
    monkeypatch.setattr(TradeRepository, "row_versions", lambda self, **k: pytest.fail("queried"))
    assert trade_digest.installed() is False
    assert trade_digest.read(direct, keep=lambda t: False) is DIRECT


def test_inside_a_read_scope_the_memo_answers(digest, monkeypatch):
    monkeypatch.setattr(TradeRepository, "row_versions", lambda self, **k: pytest.fail("queried"))
    with read_memo.scope():
        assert digest.read(direct) is DIRECT
    assert swallowed_count() == 0


def test_a_second_install_keeps_what_is_held_and_uninstall_drops_it(digest):
    seed_trade("T1")
    digest.read(never)
    digest.install()
    assert digest.stats() == {"records": 1, "refreshes": 1, "fallbacks": 0}
    digest.uninstall()
    assert digest.stats() == {"records": 0, "refreshes": 0, "fallbacks": 0}


# --- what it holds ------------------------------------------------------------------

def test_a_record_is_the_full_record_cut_to_the_fields(digest):
    seed_book()
    seed_trade("DONE", exit_price=110.0, closed_at="2026-01-05T15:00:00+00:00", note="x" * 50)
    seed_trade("SPARSE", entry=None, confidence_level=None)
    TradeRepository().upsert({key: value for key, value in TradeRepository().get("SPARSE").items()
                              if key not in ("confidence_level", "shares")})
    full = by_id(TradeLog()._all())
    held = by_id(digest.read(never))
    assert held == {trade_id: {name: trade[name] for name in trade_digest.FIELDS if name in trade}
                    for trade_id, trade in full.items()}
    assert "note" in full["DONE"] and "note" not in held["DONE"]
    assert not {"entry", "confidence_level", "shares", "exit_price"} & set(held["SPARSE"])


def test_an_empty_table_is_an_answer_not_a_fallback(digest):
    assert digest.read(never) == [] and digest.stats()["fallbacks"] == 0


def test_keep_filters_the_digest_and_never_the_direct_answer(digest, monkeypatch):
    seed_trade("T1")
    seed_trade("T2", status="loss")
    assert [t["id"] for t in digest.read(never, keep=lambda t: t["status"] == "loss")] == ["T2"]
    monkeypatch.setattr(TradeRepository, "row_versions", lambda self, **k: 1 / 0)
    assert digest.read(direct, keep=lambda t: False) is DIRECT


def test_a_caller_cannot_change_what_is_held(digest):
    seed_trade("T1")
    digest.read(never)[0]["status"] = "loss"
    assert digest.read(never)[0]["status"] == "win"


# --- freshness ----------------------------------------------------------------------

def test_only_new_and_changed_rows_are_loaded_in_batches(digest, loads, monkeypatch):
    monkeypatch.setattr(trade_digest, "LOAD_BATCH", 5)
    seed_book()
    digest.read(never)
    assert [len(ids) for ids in loads] == [5, 5, 5, 2]
    loads.clear()
    digest.read(never)
    assert loads == []
    seed_trade("OPEN", status="loss")
    seed_trade("NEW")
    assert by_id(digest.read(never))["OPEN"]["status"] == "loss"
    assert loads == [["NEW", "OPEN"]]


def test_a_deleted_trade_is_dropped(digest):
    seed_trade("T1")
    seed_trade("T2")
    digest.read(never)
    TradeRepository().delete("T1")
    assert [t["id"] for t in digest.read(never)] == ["T2"]
    assert digest.stats()["records"] == 1


def test_a_transaction_that_starts_first_and_commits_last_is_seen(digest):
    """Its `updated_at` is older than what the digest has read; its version is new."""
    seed_trade("OLD")
    row = TradeRepository().get("OLD")
    with engine_module.get_engine().connect() as other:
        with other.begin():
            TradeRepository().insert({**row, "trade_id": "EARLY"}, conn=other)
            TradeRepository().patch("OLD", {"status": "loss"}, conn=other)
            seed_trade("LATE")                                  # commits before `other` does
            held = by_id(digest.read(never))
            assert sorted(held) == ["LATE", "OLD"] and held["OLD"]["status"] == "win"
    held = by_id(digest.read(never))
    assert sorted(held) == ["EARLY", "LATE", "OLD"] and held["OLD"]["status"] == "loss"


# --- it never answers from data it could not check ------------------------------------

@pytest.mark.parametrize("query", ["row_versions", "rows_by_ids"])
def test_an_error_drops_the_digest_and_the_next_call_loads_it_again(digest, query):
    seed_trade("T1")
    digest.read(never)
    seed_trade("T2")

    def down(self, *args, **kwargs):
        raise RuntimeError("db down")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(TradeRepository, query, down)
        assert digest.read(direct) is DIRECT
    assert digest.stats() == {"records": 0, "refreshes": 1, "fallbacks": 1}
    assert swallowed_count() == 1
    assert sorted(by_id(digest.read(never))) == ["T1", "T2"]


def test_a_row_that_was_not_loaded_is_an_error_not_a_gap(digest, monkeypatch):
    seed_trade("T1")
    monkeypatch.setattr(TradeRepository, "rows_by_ids", lambda self, ids, **k: [])
    assert digest.read(direct) is DIRECT and swallowed_count() == 1


def test_a_hung_query_ends_at_the_statement_timeout(digest, monkeypatch):
    assert trade_digest.STATEMENT_TIMEOUT_MS == 2000
    monkeypatch.setattr(trade_digest, "STATEMENT_TIMEOUT_MS", 200)
    seed_trade("T1")
    with engine_module.get_engine().connect() as other:
        with other.begin():
            other.execute(sa.text("LOCK TABLE trades IN ACCESS EXCLUSIVE MODE"))
            assert digest.read(direct) is DIRECT
    assert "statement timeout" in swallowed_mod.snapshot()["tracking.trade_digest"]["last_error"]
    assert [t["id"] for t in digest.read(never)] == ["T1"]


def test_a_busy_digest_sends_the_caller_to_the_direct_read(digest, monkeypatch):
    assert trade_digest.LOCK_WAIT_S == 2.0
    monkeypatch.setattr(trade_digest, "LOCK_WAIT_S", 0.05)
    with trade_digest._lock:                                   # another thread's refresh
        assert digest.read(direct) is DIRECT
    assert swallowed_count() == 1
    assert digest.read(never) == []


def test_a_failing_direct_read_still_raises(digest, monkeypatch):
    def down(*args, **kwargs):
        raise RuntimeError("db down")
    monkeypatch.setattr(TradeRepository, "row_versions", down)
    with pytest.raises(RuntimeError, match="db down"):
        digest.read(down)
```

- [ ] **Step 2: Allow the tag's area**

`test_every_tag_is_a_valid_literal` accepts a fixed list of areas and `tracking` is not one of them. In
`tests/infra/test_swallowed_ratchet.py` set:

```python
TAG_RE = re.compile(r"^(scan|marketdata|earnings|runstate|ops|infra|tracking)\.[a-z0-9_]+(\.[a-z0-9_]+)*$")
```

In `test_every_tag_is_a_valid_literal`, the last message line becomes
`f"scan, marketdata, earnings, runstate, ops, infra, tracking: {found}")`. Below
`test_the_infra_area_is_a_valid_tag_area` add:

```python
def test_the_tracking_area_is_a_valid_tag_area(tmp_path):
    sample = tmp_path / "tracking.py"
    sample.write_text(textwrap.dedent('''\
        def h(log):
            swallowed(log, "tracking.trade_digest", ValueError())
            swallowed(log, "tracking", ValueError())
        '''), encoding="utf-8")
    assert bad_tags(sample) == [(3, "tracking")]
```

`BASELINE` stays as it is: the new handler is tagged.

- [ ] **Step 3: Run the tests; they must fail**

```bash
python scripts/dev/testrun.py file tests/tracking/test_trade_digest.py
```

Expected: `ImportError: cannot import name 'trade_digest'`.

- [ ] **Step 4: Write the module**

Create `swingbot/core/tracking/trade_digest.py`:

```python
"""v282: a checked, slim copy of every trade, held in the bot process.

Each scenario, alert and logged trade asks the whole trade history for a few small
fields. This module keeps those fields (``FIELDS``) for every trade and **checks them on
every use**: one query reads each row's version (``xmin``) and only new or changed rows
are loaded and parsed. ``xmin`` moves with every committed write, so a close from the
admin process, a transaction that commits late and a delete are all seen; a newest
``updated_at`` would miss the late commit. Both queries share one read-only snapshot.

It never answers from data it could not check. Not installed, inside a
``read_memo.scope()``, or on any error (a 2 s statement timeout and a 2 s wait for the
lock included) the caller's own ``direct`` read runs instead.

Installed by ``bot.py`` only. The admin has ``infra/store_snapshot.py``; spawned workers,
the refresher and scripts read directly.
"""
from __future__ import annotations

import logging
import threading
from typing import Callable

from swingbot.core.infra import read_memo
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

#: Everything ``get_stats``, ``expand_trade_legs``, ``ledger.is_main`` and ``r_multiple``
#: read. A rule that needs another field adds it here first.
FIELDS: tuple[str, ...] = (
    "id", "status", "confidence_level", "ledger", "origin", "strategy", "legs", "shares",
    "entry", "stop_loss", "direction", "exit_price", "closed_at")
_ROW_FIELDS = ("trade_id", *FIELDS)

LOAD_BATCH = 250              # rows per load query, each under its own statement timeout
STATEMENT_TIMEOUT_MS = 2000
LOCK_WAIT_S = 2.0

_lock = threading.Lock()
_installed = False
_held: dict[str, tuple[str, dict]] = {}       # trade id -> (row version, slim record)
_refreshes = 0
_fallbacks = 0


def _clear() -> None:
    global _held, _refreshes, _fallbacks
    _held, _refreshes, _fallbacks = {}, 0, 0


def install() -> None:
    """Answer ``read`` from the digest from now on. The first read loads the table."""
    global _installed
    with _lock:
        if not _installed:
            _clear()
            _installed = True


def uninstall() -> None:
    """Back to direct reads, holding nothing."""
    global _installed
    with _lock:
        _installed = False
        _clear()


def installed() -> bool:
    return _installed


def stats() -> dict:
    """``records`` held now, and the checks that passed or fell back since ``install()``."""
    return {"records": len(_held), "refreshes": _refreshes, "fallbacks": _fallbacks}


def _slim(row: dict) -> dict:
    """One trades row as TradeLog's record, cut to ``FIELDS``. Cut before it is converted:
    the large fields are most of the work. A field missing in the row stays missing."""
    from swingbot.core.tracking.performance import _json_record
    record = _json_record({name: row[name] for name in _ROW_FIELDS if name in row})
    return {name: record[name] for name in FIELDS if name in record}


def _checked(held: dict[str, tuple[str, dict]]) -> dict[str, tuple[str, dict]]:
    """``held`` brought up to this moment: unchanged rows kept, the others loaded."""
    from swingbot.core.db.engine import read_snapshot
    from swingbot.core.db.repositories.trades import trades_repo
    repo = trades_repo()
    with read_snapshot(statement_timeout_ms=STATEMENT_TIMEOUT_MS) as conn:
        versions = repo.row_versions(conn=conn)
        fresh = {trade_id: held[trade_id] for trade_id, version in versions.items()
                 if trade_id in held and held[trade_id][0] == version}
        changed = [trade_id for trade_id in versions if trade_id not in fresh]
        for start in range(0, len(changed), LOAD_BATCH):
            for row in repo.rows_by_ids(changed[start:start + LOAD_BATCH], conn=conn):
                fresh[row["trade_id"]] = (versions[row["trade_id"]], _slim(row))
    if len(fresh) != len(versions):
        raise LookupError(f"{len(versions) - len(fresh)} changed trades were not loaded")
    return fresh


def _current() -> list[dict]:
    """Every record, checked now. Raises when it cannot be checked."""
    global _held, _refreshes
    if not _lock.acquire(timeout=LOCK_WAIT_S):
        raise TimeoutError(f"trade digest busy for {LOCK_WAIT_S} s")
    try:
        held, _held = _held, {}       # an error below leaves the digest dropped
        _held = _checked(held)
        _refreshes += 1
        return [record for _version, record in _held.values()]
    finally:
        _lock.release()


def read(direct: Callable[[], list[dict]],
         keep: Callable[[dict], bool] | None = None) -> list[dict]:
    """The digest's records that pass ``keep``, else ``direct()``'s answer as it is.

    Each caller gets its own top-level copies; nested ``legs`` are shared and read-only."""
    global _fallbacks
    if not _installed or read_memo.active():
        return direct()
    try:
        records = _current()
    except Exception as exc:
        _fallbacks += 1
        swallowed(log, "tracking.trade_digest", exc,
                  "trade digest dropped, reading the trades directly: %s", exc)
        return direct()
    return [dict(record) for record in records if keep is None or keep(record)]
```

`_json_record`, the engine and the repository are imported inside the functions: `performance.py` imports this module
in V282-5, so a top-level import would close a cycle.

- [ ] **Step 5: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/tracking/test_trade_digest.py
python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS`.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/tracking/trade_digest.py tests/tracking/test_trade_digest.py tests/infra/test_swallowed_ratchet.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): a trade digest checked on every use"
```

### Task V282-5: `TradeLog` reads through the digest

**Model:** sonnet — three small edits behind one accessor; the parity test carries the risk.

**Files:**
- Create: `tests/tracking/test_trade_digest_parity.py`
- Modify: `swingbot/core/tracking/performance.py` (imports :30-36, a helper above `_manual_close_quote`,
  `settled_trades` :858-866, `_shadow_sizing` :915)

**Interfaces:**
- Consumes (V282-4): `trade_digest.read(direct, keep=None)`, `FIELDS`, `install`, `uninstall`, `stats`.
- Produces, for V282-5b: `TradeLog.level_stats(self, confidence_level: int) -> dict`, equal to
  `get_stats(confidence_level)`; rows without a level are skipped. `settled_trades` and `_shadow_sizing` keep their
  signatures and their consumers' results. With the digest installed, `settled_trades` returns records that hold only
  `FIELDS`; its one production caller, `analyze._live_track_record`, reads nothing else.

`get_stats` is not edited (complexity 21), and `_shadow_sizing` (14) gains no branch.

- [ ] **Step 1: Write the failing tests**

Create `tests/tracking/test_trade_digest_parity.py`:

```python
"""v282: every consumer of the trade digest answers as it does from the whole table."""
import pytest

from swingbot.core.analytics.metrics import r_multiple
from swingbot.core.edge.sizing import RISK_CEILING_PCT, RISK_FLOOR_PCT
from swingbot.core.infra import read_memo
from swingbot.core.scanning import analyze
from swingbot.core.tracking import ledger, trade_digest
from swingbot.core.tracking.performance import TradeLog, expand_trade_legs
from tests.tracking.test_trade_log_narrow_reads import SETTLED, WIN_LEG, by_id, seed_book, seed_trade

LEVELS = range(1, 6)
#: RSI: `seed_book`'s, mostly without an exit price. MACD: enough trades for a real Kelly number.
STRATEGIES = ("RSI", "MACD", "VWAP", "NEVER-TRADED")
NO_R_LEG = {"fraction": 0.5, "exit_price": 103.0, "reason": "tp1"}


def seed_all():
    """`seed_book` plus SHORTs, legs without a stored R, a manual close without a price, and
    36 MACD trades whose R values do not add up the same in every order."""
    seed_book()
    seed_trade("SHORT-WIN", direction="bearish", stop_loss=105.0, exit_price=91.3, confidence_level=4,
               strategy="VWAP", closed_at="2026-01-05T15:00:00+00:00")
    seed_trade("SHORT-LEGS", direction="bearish", stop_loss=105.0, confidence_level=4, strategy="VWAP",
               legs=[NO_R_LEG, WIN_LEG], ledger="weak")
    seed_trade("OPEN-LEGS", status="open", confidence_level=4, strategy="VWAP", legs=[NO_R_LEG])
    seed_trade("MANUAL", status="closed", confidence_level=2, strategy="VWAP")
    for n in range(36):
        won = n % 2 == 0
        seed_trade(f"MACD-{n}", strategy="MACD", status="win" if won else "loss",
                   confidence_level=n % 5 + 1, ledger="weak" if n % 7 == 0 else "main",
                   exit_price=107.4 + n / 7 if won else 92.9 - n / 9)


def answers():
    log = TradeLog()
    return ({level: analyze._live_track_record(level) for level in LEVELS},
            {level: log.level_stats(level) for level in LEVELS},
            {name: log._shadow_sizing(name) for name in STRATEGIES})


@pytest.fixture
def installed():
    """Call it to switch the digest on."""
    yield trade_digest.install
    trade_digest.uninstall()


def _assert_same(installed):
    track, levels, shadow = answers()
    installed()
    for _ in range(2):                                         # cold, then warm
        got_track, got_levels, got_shadow = answers()
        assert got_track == track and got_levels == levels
        for name in STRATEGIES:                                # summed in another row order
            assert got_shadow[name] == pytest.approx(shadow[name], rel=0, abs=1e-9)
    assert trade_digest.stats()["fallbacks"] == 0
    return track, levels, shadow


def test_every_answer_equals_the_direct_read(installed):
    seed_all()
    _track, levels, shadow = _assert_same(installed)
    assert all(levels[level]["closed"] for level in LEVELS)
    assert RISK_FLOOR_PCT < shadow["MACD"]["kelly"] < RISK_CEILING_PCT      # a number, not a clamp
    assert shadow["VWAP"] is not None and shadow["NEVER-TRADED"] is None


def test_an_empty_table_gives_the_same_empty_answers(installed):
    track, levels, shadow = _assert_same(installed)
    assert set(track.values()) == {(None, 0)} and set(shadow.values()) == {None}
    assert levels[3] == {"total": 0, "open": 0, "closed": 0, "wins": 0, "losses": 0, "win_rate": None}


@pytest.mark.parametrize("on", [False, True], ids=["direct", "digest"])
def test_level_stats_equals_get_stats(installed, on):
    seed_all()
    log = TradeLog()
    whole = {level: log.get_stats(level) for level in LEVELS}
    if on:
        installed()
    assert {level: log.level_stats(level) for level in LEVELS} == whole


@pytest.mark.parametrize("on", [False, True], ids=["direct", "digest"])
def test_a_trade_without_a_level_is_skipped_not_fatal(installed, on):
    """`get_stats` raises KeyError on such a row, so an alert lost its card over it."""
    from swingbot.core.db.repositories.trades import TradeRepository
    seed_trade("T1")
    row = TradeRepository().get("T1")
    row.pop("confidence_level")
    TradeRepository().upsert({**row, "trade_id": "NO-LEVEL"})
    if on:
        installed()
    with pytest.raises(KeyError):
        TradeLog().get_stats(3)
    assert TradeLog().level_stats(3)["total"] == 1
    assert by_id(TradeLog().settled_trades(3)).keys() == {"T1"}


def test_settled_trades_are_the_direct_ones_cut_to_the_fields(installed):
    seed_all()
    log = TradeLog()
    whole = {level: by_id(log.settled_trades(level)) for level in LEVELS}
    installed()
    for level in LEVELS:
        assert by_id(log.settled_trades(level)) == {
            trade_id: {name: trade[name] for name in trade_digest.FIELDS if name in trade}
            for trade_id, trade in whole[level].items()}


def test_inside_a_read_scope_the_memo_still_answers(installed):
    seed_all()
    expected = answers()
    installed()
    with read_memo.scope():
        assert answers() == expected
    assert trade_digest.stats() == {"records": 0, "refreshes": 0, "fallbacks": 0}


class _Seen(dict):
    """A trade that records the fields a rule asks it for."""

    def __init__(self, trade, seen):
        super().__init__(trade)
        self.seen = seen

    def __getitem__(self, key):
        self.seen.add(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        self.seen.add(key)
        return super().get(key, default)


def test_the_rules_read_no_field_the_digest_lacks():
    """A rule that starts reading another field fails here, before it reads None in the bot."""
    seed_all()
    seen = set()
    trades = [_Seen(trade, seen) for trade in TradeLog()._all()]
    for trade in trades:
        expand_trade_legs(trade)
        r_multiple(trade)
        ledger.is_main(trade)
    for level in LEVELS:
        for expand in (True, False):
            TradeLog().get_stats(level, trades=trades, expand=expand)
    assert seen and seen <= set(trade_digest.FIELDS)
    assert {trade["status"] for trade in trades} == {"open", *SETTLED}
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/tracking/test_trade_digest_parity.py
```

Expected: `AttributeError: 'TradeLog' object has no attribute 'level_stats'`. The field test already passes.

- [ ] **Step 3: Edit `performance.py`**

Below the `strategy_types` import add `from swingbot.core.tracking import trade_digest`. Above `_manual_close_quote` add:

```python
def _is_settled_at(trade: dict, confidence_level: int) -> bool:
    """A finished trade of this level; one without a level is in no level."""
    from swingbot.core.db.repositories.trades import SETTLED_STATUSES
    return (trade["status"] in SETTLED_STATUSES
            and trade.get("confidence_level") == confidence_level)
```

Replace `settled_trades` and add `level_stats` below it:

```python
    def settled_trades(self, confidence_level: int) -> list[dict]:
        """v281: the finished trades of one confidence level, read fresh on every call,
        so a trade closed a moment ago is in. Both ledgers and lanes: `get_stats`
        applies its own ledger rule. v282: in the bot they come from the checked
        digest, whose records hold only `trade_digest.FIELDS`."""
        if not read_memo.active():
            return trade_digest.read(lambda: _load_settled_trade_records(confidence_level),
                                     keep=lambda t: _is_settled_at(t, confidence_level))
        return [t for t in self._all() if _is_settled_at(t, confidence_level)]

    def level_stats(self, confidence_level: int) -> dict:
        """v282: `get_stats(confidence_level)` for an alert's "Track record" line, from the
        digest in the bot and the whole table elsewhere. A trade without a level is
        skipped; `get_stats` raises on one."""
        return self.get_stats(confidence_level, trades=[
            t for t in trade_digest.read(self._all) if t.get("confidence_level") == confidence_level])
```

In `_shadow_sizing` change only the source of the rows:

```python
        rs = [r for t in trade_digest.read(self._all) if t.get("strategy") == strategy
              and (r := _r_multiple(t)) is not None]
```

- [ ] **Step 4: Run the tests; they must pass**

```bash
python scripts/dev/testrun.py file tests/tracking/test_trade_digest_parity.py
python scripts/dev/testrun.py file tests/tracking/test_trade_log_narrow_reads.py
python scripts/dev/testrun.py file tests/scanning/test_track_record_read.py
python scripts/dev/testrun.py file tests/edge/test_edge_sizing.py
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped, the last three test files unedited; the gate prints `VERDICT: PASS`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/tracking/performance.py tests/tracking/test_trade_digest_parity.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): level stats, track record and shadow sizing read the digest"
```

### Task V282-5b: The issue paths use it, the bot installs it

**Model:** opus — this switches the live scoring and alert paths over; the install must never reach a spawned child.

**Files:**
- Create: `tests/scanning/test_digest_in_use.py`
- Modify: `swingbot/core/scanning/scan_run.py:1424-1429`, `swingbot/core/scanning/short_run.py:326`
- Modify: `swingbot/core/scanning/outlook_run.py:267`, `bot.py:63-72`
- Modify: `tests/commands/test_bot_entry_imports.py` (append)
- Modify: `tests/scanning/test_build_alert.py:36`, `tests/scanning/test_short_lane_scan.py:378`
- Modify: `tests/scanning/test_short_funnel.py:258` (one fake method in each of these three)

**Interfaces:**
- Consumes: `TradeLog.level_stats(level)` (V282-5); `trade_digest.install()`, `installed()`, `stats()` (V282-4).
- Produces: nothing by name. V282-9 compares whole scans with the digest installed and not.

`analyze._live_track_record` and `log_trade` need no edit: they reach the digest through `settled_trades` and
`_shadow_sizing`. For the same reason `tests/scanning/test_short_qualify.py`, which stubs `settled_trades`, stays green
unedited.

- [ ] **Step 1: Write the failing in-use test**

Create `tests/scanning/test_digest_in_use.py`:

```python
"""v282: once warm, every consumer on the issue paths is answered by the trade digest.

A digest that always falls back, or a consumer moved off it, fails here: the numbers
would still be right, only slow."""
import datetime as dt
from types import SimpleNamespace

import discord
import pytest

from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.infra import swallowed as swallowed_mod
from swingbot.core.scanning import analyze, outlook_run, scan_run, short_run
from swingbot.core.tracking import trade_digest
from swingbot.core.tracking.performance import TradeLog
from tests.scanning.test_build_alert import make_item, make_pass
from tests.scanning.test_short_lane_scan import (_ready_item, alert_env, both_directions, frame,  # noqa: F401
                                                 merge_env)
from tests.tracking.test_trade_log_narrow_reads import seed_book, seed_trade


@pytest.fixture
def warm(monkeypatch):
    """A loaded digest over `seed_book`, and the list of slow trade reads made after it."""
    slow, real_all, real_settled = [], TradeRepository.list_all, TradeRepository.settled_rows

    def list_all(self, **kwargs):
        if kwargs.get("where") is None:
            slow.append("list_all")
        return real_all(self, **kwargs)

    def settled_rows(self, level, **kwargs):
        slow.append("settled_rows")
        return real_settled(self, level, **kwargs)
    monkeypatch.setattr(TradeRepository, "list_all", list_all)
    monkeypatch.setattr(TradeRepository, "settled_rows", settled_rows)
    seed_book()
    swallowed_mod.reset()
    trade_digest.install()
    TradeLog().level_stats(3)
    slow.clear()
    yield slow
    trade_digest.uninstall()
    swallowed_mod.reset()


def _answered_by_the_digest(slow, before):
    """The digest was asked since `before` checks, and nothing read the table around it."""
    stats = trade_digest.stats()
    assert stats["refreshes"] > before and stats["fallbacks"] == 0
    assert slow == []
    assert "tracking.trade_digest" not in swallowed_mod.snapshot()


def _checks():
    return trade_digest.stats()["refreshes"]


def _capture_embed(monkeypatch, module):
    """`build_embed`'s track-record argument, with the card's text builders off."""
    seen = []
    monkeypatch.setattr(module, "build_embed",
                        lambda item, why, perf, *a, **k: seen.append(perf) or discord.Embed(description="x"))
    monkeypatch.setattr(module, "build_simple_alert", lambda item: None)
    return seen


def test_the_live_track_record(warm):
    before = _checks()
    assert analyze._live_track_record(3) == (25.0, 4)
    _answered_by_the_digest(warm, before)
    seed_trade("JUST-CLOSED", status="win")                    # the next scenario counts it
    assert analyze._live_track_record(3) == (40.0, 5)
    _answered_by_the_digest(warm, before + 1)


def test_a_logged_trades_shadow_sizing(warm):
    seed_trade("PRICED", exit_price=110.0)
    before = _checks()
    log = TradeLog()
    trade_id = log.log_trade(ticker="TSLA", strategy="RSI", horizon_key="2w", direction="bullish",
                             confidence_level=3, confidence_label="Medium", entry=100.0,
                             stop_loss=95.0, take_profit=110.0)
    _answered_by_the_digest(warm, before)
    assert log.get_trade_by_id(trade_id)["shadow_sizing"]["kelly"] > 0


def test_a_base_lane_alert(warm, monkeypatch):
    monkeypatch.setattr(scan_run, "_full_alert_builder", lambda item, why, perf, warning: perf)
    before = _checks()
    perf = scan_run._alert_builder(make_item(), make_pass(TradeLog()), "why")
    _answered_by_the_digest(warm, before)
    assert perf == TradeLog().get_stats(3) and perf["closed"] == 6


def test_a_short_lane_alert(warm, alert_env, monkeypatch):  # noqa: F811
    item = _ready_item(monkeypatch)
    monkeypatch.setattr(short_run.trade_log, "log_trade", lambda **kw: "T-1")
    monkeypatch.setattr(short_run.scan_run, "_issue_blocked", lambda *a, **k: False)
    monkeypatch.setattr(short_run, "_stamp_risk_flags", lambda *a: None)
    monkeypatch.setattr(short_run.rs_factors, "intraday_confirms", lambda *a: None)
    seen = _capture_embed(monkeypatch, short_run)
    before = _checks()
    alerts = []
    short_run._alert_for(item, {"AAA": frame()}, frame(), {"balance": 10000.0}, alerts)
    _answered_by_the_digest(warm, before)
    assert len(alerts) == 1 and seen == [TradeLog().get_stats(item.conf.level)]


def test_an_outlook_card(warm, monkeypatch):
    monkeypatch.setattr(outlook_run.short_run, "_render_chart", lambda *a: (None, None))
    monkeypatch.setattr(outlook_run.short_run, "_stamp_risk_flags", lambda *a: None)
    monkeypatch.setattr(outlook_run, "_hourly", lambda ticker: None)
    seen = _capture_embed(monkeypatch, outlook_run)
    item = SimpleNamespace(result=SimpleNamespace(ticker="AAPL"), conf=SimpleNamespace(level=5), htf_info=None)
    before = _checks()
    outlook_run._card(item, SimpleNamespace(direction="bullish"), dt.date(2026, 10, 12), "why",
                      {}, None, {}, None, "T1", None)
    _answered_by_the_digest(warm, before)
    assert seen == [TradeLog().get_stats(5)] and seen[0]["closed"] == 5
```

- [ ] **Step 2: Write the failing install test**

Append to `tests/commands/test_bot_entry_imports.py`:

```python
DIGEST_PROBE = """
import runpy, sys
from swingbot import bot_core, config
from swingbot.core.infra import deploy_marker
from swingbot.core.tracking import trade_digest

def show(*args, **kwargs):
    print("digest installed:", trade_digest.installed())

config.TOKEN = "test-token"
config.log_startup_config = lambda: None
deploy_marker.record_boot = lambda component: None
bot_core.bot.run = show                      # never connects to Discord
runpy.run_path("bot.py", run_name=sys.argv[1])
if sys.argv[1] != "__main__":
    show()
"""


@pytest.mark.parametrize("run_name,expected", [("__main__", True), ("__mp_main__", False), ("bot", False)])
def test_only_the_running_bot_installs_the_trade_digest(run_name, expected):
    """A spawned child re-runs bot.py as `__mp_main__`: it must read the trades directly."""
    result = subprocess.run(
        [sys.executable, "-c", DIGEST_PROBE, run_name], cwd=ROOT, capture_output=True,
        text=True, timeout=120, env={**os.environ, "PYTHONPATH": str(ROOT)})
    assert result.returncode == 0, result.stderr[-2000:]
    shown = [line for line in result.stdout.splitlines() if line.startswith("digest installed:")]
    assert shown == [f"digest installed: {expected}"]
```

- [ ] **Step 3: Run both; they must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_digest_in_use.py
python scripts/dev/testrun.py file tests/commands/test_bot_entry_imports.py
```

Expected: the base, SHORT and outlook alert tests fail (`get_stats` still reads the whole table), and the `__main__`
case prints `digest installed: False`. The track-record and shadow-sizing tests already pass.

- [ ] **Step 4: Switch the three callers**

`swingbot/core/scanning/scan_run.py`:

```python
def _alert_builder(item, ap: _AlertPass, explanation) -> Callable:
    """`_full_alert_builder` with the track record and the open-count warning
    read now. Both query the trade table, so the simple-first order calls this
    only after the simple alert is stored."""
    perf_stats = ap.trade_log.level_stats(item.conf.level)
    return _full_alert_builder(item, explanation, perf_stats, _open_count_warning(ap))
```

`swingbot/core/scanning/short_run.py`, in `_alert_for`:

```python
    embed = build_embed(item, explanation, trade_log.level_stats(conf.level),
```

`swingbot/core/scanning/outlook_run.py`, in `_card`:

```python
    embed = build_embed(item, explanation, trade_log.level_stats(item.conf.level), None, chart_filename,
```

- [ ] **Step 5: Install it in the bot only**

In `bot.py`, under `if __name__ == "__main__":`, between the token check and `try:`:

```python
    if not config.TOKEN:
        raise SystemExit("DISCORD_TOKEN is not set. Create a .env file (see README.md).")
    from swingbot.core.tracking import trade_digest
    trade_digest.install()   # v282: the bot only -- a spawned child, the admin and scripts read directly
```

Nowhere else: a child of `_run_bounded` or the chart worker re-runs this file as `__mp_main__`.

- [ ] **Step 6: Give the three trade-log fakes the new method**

Add it below `get_stats` in `TradeLogFake` (`test_build_alert.py`), `_FakeLog` (`test_short_lane_scan.py`) and
`_BaseLog` (`test_short_funnel.py`). No assertion changes:

```python
    def level_stats(self, level):
        return self.get_stats(level)
```

It goes through `self.get_stats` on purpose: `test_build_alert_simple_first.py` patches that name on the fake to
check the order, and so stays unedited.

- [ ] **Step 7: Run the tests; they must pass**

```bash
for t in tests/scanning/test_digest_in_use.py tests/commands/test_bot_entry_imports.py \
         tests/scanning/test_build_alert.py tests/scanning/test_build_alert_simple_first.py \
         tests/scanning/test_build_alert_checks.py tests/scanning/test_short_lane_scan.py \
         tests/scanning/test_short_funnel.py tests/scanning/test_short_qualify.py \
         tests/scanning/test_outlook_run.py tests/scanning/test_v267_issue_rejection.py \
         tests/scanning/test_track_record_unexpanded.py; do
  python scripts/dev/testrun.py file "$t" || break
done
python scripts/dev/complexity_gate.py
```

Expected: 0 failed, 0 skipped; the gate prints `VERDICT: PASS`. Any other red scan test is a finding to report, not a
test to edit.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/core/scanning/short_run.py swingbot/core/scanning/outlook_run.py \
        tests/scanning/test_digest_in_use.py tests/scanning/test_build_alert.py \
        tests/scanning/test_short_lane_scan.py tests/scanning/test_short_funnel.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): alerts read their level's record from the digest"
git add bot.py tests/commands/test_bot_entry_imports.py
git -c user.email=caominhgiahuy@gmail.com commit --author="caominhgiahuy@gmail.com <caominhgiahuy@gmail.com>" -m "feat(v282): the bot installs the trade digest"
```
