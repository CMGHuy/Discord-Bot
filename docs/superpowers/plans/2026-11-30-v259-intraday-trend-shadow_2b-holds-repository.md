# v259 Plan A, part 2b: holds repository

**Spec:** [2026-11-30-v259-intraday-market-trend-gate-design.md](../specs/2026-11-30-v259-intraday-market-trend-gate-design.md)
**Index:** [2026-11-30-v259-intraday-trend-shadow_0-index.md](2026-11-30-v259-intraday-trend-shadow_0-index.md) -- Global Constraints, Contracts and Parallelisation apply to every task here.

Task V259-8 (part 2, [2026-11-30-v259-intraday-trend-shadow_2-config-gate-storage.md](2026-11-30-v259-intraday-trend-shadow_2-config-gate-storage.md)) passed the 20 KB task cap and was split into V259-8 (flips repository) and V259-8b (holds repository). V259-8b lives in this file only because part 2 would otherwise pass the 1500-line cap. It runs directly after V259-8 (same module, same test file) and before V259-9.

# Phase 4 (continued): Storage

### Task V259-8b: Holds repository

**Model:** sonnet — a second write-once repository in the same module, reusing V259-8's row checks; the care is the six-column conflict key

**Files:**
- Modify: `swingbot/core/db/repositories/intraday_trend.py` (created by V259-8)
- Modify: `tests/db/test_intraday_trend_repository.py` (created by V259-8; append)

**Interfaces:**
- Consumes: `schema.intraday_trend_holds` (V259-7); from V259-8 in the same module: `REASONS`, `MODES`, `DIRECTIONS`, `HOLD_COLUMNS`, `_number(value, name, *, required)`, `_one_of(value, allowed, name)`, `_common(row, values, instants)`, `_read(row, columns)`, `Repository`.
- Produces (index Contracts, final):
  - `IntradayHoldsRepository.insert(row: dict, *, conn=None) -> bool` — write-once; `True` when this call stored the row. It overrides the base `Repository.insert` (which returns a dict); nothing else calls the base method on this table.
  - `IntradayHoldsRepository.holds_on(day: date, *, conn=None) -> list[dict]` — ordered by `held_at`, then ticker, direction, strategy, horizon.
  - `intraday_holds_repo() -> IntradayHoldsRepository` (process singleton).
  - Row dict on write: `session_date`, `held_at` (aware), `ticker`, `direction` (`bullish`/`bearish`), `strategy`, `horizon`, `reason` (`intraday_trend_down`/`intraday_trend_up`/`released`), `mode` (`shadow`/`on`), `sector` (or None), `entry`, `stop`, `computed_at` (aware), optional `doc`. Reads return the same keys plus `"doc"`.

One row per hold (mode `on`), would-hold (mode `shadow`, reason still `intraday_trend_down`/`_up`: the mode column tells them apart) or release (reason `released`, the entry and stop the setup re-issued at). The key is `(session_date, ticker, direction, strategy, horizon, held_at)`, so the same setup held on five scan passes is five rows, and a repeated write of one pass (a retry) is refused. Part 3 reads `holds_on(today)` to build `IntradayContext.prior_holds` (earliest mode-`on` hold per key) and the admin endpoint (part 5) groups the rows per setup. An empty `ticker`, `strategy` or `horizon` is refused before the database: they are key columns and an empty string would silently merge setups.

Run `/replicate-prod-db` first if this session has not already (shared `swing-db`, port 56789).

- [ ] **Step 1: Write the failing test**

Append to `tests/db/test_intraday_trend_repository.py`:

```python
def _hold(at=T0, day=D0, ticker="AAPL", reason="intraday_trend_down", **over) -> dict:
    base = dict(session_date=day, held_at=at, ticker=ticker, direction="bullish",
                strategy="Confluence", horizon="4w", reason=reason, mode="shadow",
                sector="Technology", entry=142.10, stop=139.5, computed_at=at)
    return {**base, **over}


@pytest.fixture
def holds():
    return itr.IntradayHoldsRepository()


def test_the_holds_singleton_is_reused():
    assert itr.intraday_holds_repo() is itr.intraday_holds_repo()


def test_an_empty_holds_table_reads_as_nothing(holds, db_conn):
    assert holds.holds_on(D0, conn=db_conn) == []


def test_a_hold_round_trips_with_its_doc(holds, db_conn):
    assert holds.insert({**_hold(), "doc": {"_probe": PROBE}}, conn=db_conn) is True
    [got] = holds.holds_on(D0, conn=db_conn)
    assert {k: got[k] for k in itr.HOLD_COLUMNS} == _hold()
    assert got["doc"] == {"_probe": PROBE}


def test_iso_strings_are_accepted_for_a_hold(holds, db_conn):
    holds.insert(_hold(day="2026-11-27", at=T0.isoformat(), computed_at=T0.isoformat()),
                 conn=db_conn)
    [got] = holds.holds_on(D0, conn=db_conn)
    assert (got["session_date"], got["held_at"]) == (D0, T0)


def test_a_hold_without_a_sector_and_a_release_row(holds, db_conn):
    holds.insert(_hold(sector=None, mode="on"), conn=db_conn)
    holds.insert(_hold(T0 + timedelta(hours=3), mode="on", reason="released", entry=143.05,
                       stop=140.2), conn=db_conn)
    rows = holds.holds_on(D0, conn=db_conn)
    assert [(r["reason"], r["mode"], r["sector"], r["entry"]) for r in rows] == [
        ("intraday_trend_down", "on", None, 142.10), ("released", "on", "Technology", 143.05)]


@pytest.mark.parametrize("over, error", [
    ({"reason": "would_hold_down"}, "unknown reason"),
    ({"mode": "off"}, "unknown mode"),
    ({"direction": "long"}, "unknown direction"),
    ({"held_at": datetime(2026, 11, 27, 11, 15)}, "timezone_required"),
    ({"held_at": None}, "held_at_required"),
    ({"computed_at": None}, "computed_at_required"),
    ({"session_date": None}, "session_date_required"),
    ({"entry": None}, "entry_required"),
    ({"stop": math.inf}, "stop_required"),
    ({"ticker": ""}, "ticker_required"),
    ({"strategy": None}, "strategy_required"),
    ({"horizon": ""}, "horizon_required"),
])
def test_a_bad_hold_is_refused_before_the_database(holds, over, error):
    with pytest.raises(ValueError, match=error):
        holds.insert(_hold(**over), conn=object())   # never reached: not a connection


def test_holds_are_write_once_per_setup_and_instant(holds, db_conn):
    assert holds.insert(_hold(), conn=db_conn) is True
    assert holds.insert(_hold(entry=1.0), conn=db_conn) is False          # same key: refused
    assert holds.insert(_hold(horizon="8w"), conn=db_conn) is True        # another horizon
    assert holds.insert(_hold(direction="bearish", reason="intraday_trend_up"),
                        conn=db_conn) is True                             # another direction
    assert holds.insert(_hold(T0 + timedelta(minutes=5)), conn=db_conn) is True   # next pass
    rows = holds.holds_on(D0, conn=db_conn)
    assert len(rows) == 4 and {r["entry"] for r in rows} == {142.10}


def test_holds_on_is_one_session_in_time_order(holds, db_conn):
    holds.insert(_hold(T0 + timedelta(minutes=30), ticker="MSFT"), conn=db_conn)
    holds.insert(_hold(T0, ticker="NVDA"), conn=db_conn)
    holds.insert(_hold(T0, ticker="AMD"), conn=db_conn)
    holds.insert(_hold(T0 - timedelta(days=1), day=D0 - timedelta(days=1)), conn=db_conn)
    assert [r["ticker"] for r in holds.holds_on(D0, conn=db_conn)] == ["AMD", "NVDA", "MSFT"]


def test_numpy_style_numbers_are_stored_as_floats(holds, db_conn):
    import numpy as np
    holds.insert(_hold(entry=np.float32(142.5), stop=np.float64(139.25)), conn=db_conn)
    [got] = holds.holds_on(D0, conn=db_conn)
    assert (got["entry"], got["stop"]) == (142.5, 139.25)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python scripts/dev/testrun.py file tests/db/test_intraday_trend_repository.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.db.repositories.intraday_trend' has no attribute 'IntradayHoldsRepository'` (the V259-8 flips tests still pass).

- [ ] **Step 3: Add the holds repository**

In `swingbot/core/db/repositories/intraday_trend.py`:

1. Next to the flips import, add:

```python
from swingbot.core.db.schema import intraday_trend_holds as holds
```

2. After `HOLD_COLUMNS`, add:

```python
_HOLD_KEY = ("session_date", "ticker", "direction", "strategy", "horizon", "held_at")
_HOLD_TEXT = ("ticker", "strategy", "horizon")
```

3. After `_flip_values`, add:

```python
def _hold_values(row: dict) -> dict:
    values = {"direction": _one_of(row.get("direction"), DIRECTIONS, "direction"),
              "reason": _one_of(row.get("reason"), REASONS, "reason"),
              "mode": _one_of(row.get("mode"), MODES, "mode"),
              "sector": row.get("sector") or None}
    for name in _HOLD_TEXT:
        if not row.get(name):
            raise ValueError(f"{name}_required")
        values[name] = str(row[name])
    for name in ("entry", "stop"):
        values[name] = _number(row.get(name), name, required=True)
    return _common(row, values, ("held_at", "computed_at"))
```

4. After `IntradayFlipsRepository` (before the singletons), add:

```python
class IntradayHoldsRepository(Repository):
    def __init__(self):
        super().__init__(holds, key="session_date")

    def insert(self, row: dict, *, conn=None) -> bool:
        """Insert the hold/would-hold/release row unless its key exists. Never updates."""
        values = _hold_values(row)
        statement = (pg_insert(holds).values(**values)
                     .on_conflict_do_nothing(index_elements=[holds.c[name] for name in _HOLD_KEY])
                     .returning(holds.c.session_date))
        with self._tx(conn) as connection:
            return connection.execute(statement).scalar_one_or_none() is not None

    def holds_on(self, day: dt.date, *, conn=None) -> list[dict]:
        order = [holds.c.held_at, holds.c.ticker, holds.c.direction, holds.c.strategy,
                 holds.c.horizon]
        statement = sa.select(holds).where(holds.c.session_date == _day(day)).order_by(*order)
        with self._tx(conn) as connection:
            rows = connection.execute(statement).all()
        return [_read(row, HOLD_COLUMNS) for row in rows]
```

5. After `intraday_flips_repo`, add:

```python
_holds_repo: IntradayHoldsRepository | None = None


def intraday_holds_repo() -> IntradayHoldsRepository:
    global _holds_repo
    if _holds_repo is None:
        _holds_repo = IntradayHoldsRepository()
    return _holds_repo
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_intraday_trend_repository.py`
Expected: PASS (flips and holds tests, none skipped).

Run: `python scripts/dev/testrun.py file tests/db/test_unknown_field_round_trip.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (`_hold_values` is the largest function, well under 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/db/repositories/intraday_trend.py tests/db/test_intraday_trend_repository.py
git commit -m "feat(v259): intraday trend holds repository -- write-once per setup and pass"
```
