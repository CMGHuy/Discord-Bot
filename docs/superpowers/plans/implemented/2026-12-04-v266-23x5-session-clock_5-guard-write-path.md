# v266 — One 23/5 session clock, RTH-only daily bars — Part 5: heartbeat counters and the guard in the write path

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-04-v266-23x5-session-clock-design.md](../../specs/2026-12-04-v266-23x5-session-clock-design.md)
**Index:** [2026-12-04-v266-23x5-session-clock_0-index.md](2026-12-04-v266-23x5-session-clock_0-index.md) — Global Constraints, Parallelisation, the task ledger and the Handoff apply to every task below.

Tasks: V266-11 (heartbeat counters, Alembic `v266_001`), V266-12 (rewritten
bars in `rth_guard`, all or nothing, one fetch per write), V266-12b
(`record_result`: log lines and counters), V266-12c (`write_daily` runs the
screen before the lease).

Controller decisions for this part (2026-12-04):

- **(a)** Unexplained fields are logged at INFO as
  `rth_guard unexplained <ticker> <YYYY-MM-DD> <Field,Field>` and counted in a
  separate heartbeat column `rth_guard_unexplained`, added by V266-11's
  revision next to `rth_guard_mismatches`. Only held fields hold bars.
- **(b)** A full refetch or an overlap-mismatch refetch that rewrites an
  already-cached bar inside the guard's reach (`INTRADAY_DAYS`) re-screens
  every rewritten bar whose values differ from the cache; unchanged bars are
  not re-screened. **Amended:** if any rewritten bar of a write is held, the
  whole cached frame stays for that write (all or nothing, never a mix of
  re-adjusted and unadjusted bars); one `rth_guard mismatch ... (rewrite,
  cached bar kept)` line per held day plus one summary line, held days counted.
- **(c)** V266-12's tests build clean frames on the `FLAT_GUARD` basis.

# Phase 1 — Pre-launch set (guard write path)

### Task V266-11: Heartbeat columns `rth_guard_mismatches` and `rth_guard_unexplained` (Alembic `v266_001`)

**Model:** opus — a schema change on a live production table: Alembic revision, promoted-column contract, a repository write path that must never insert or reset; the schema-parity and round-trip tests guard it.

Independent of every other task (db package only). Read `docs/claude/schema-evolution.md` (adding a column) before starting. **Run `/replicate-prod-db` first** (the shared `swing-db` container, port 56789, `.env` credentials never printed): every test below reaches Postgres.

**Files:**
- Create: `swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py`
- Modify: `swingbot/core/db/schema.py` (`refresher_heartbeat` table at :431-439; `PROMOTION_REASONS["refresher_heartbeat"]` at :765-772)
- Modify: `swingbot/core/db/repositories/market_refresh.py` (`RefresherHeartbeatRepository`, :212-231)
- Modify: `tests/db/test_market_refresh_repos.py`
- Modify: `tests/db/test_v201_tables.py` (`TABLES["refresher_heartbeat"]`, the promoted tuple)

**Interfaces:**
- Consumes: `HEARTBEAT_KEY = "refresher"`, `Repository._tx`, `refresher_heartbeat` (all exist); the `db_conn` and `db_engine_empty` fixtures (`tests/db/conftest.py:105,135`).
- Produces (final; V266-12 and V266-17 rely on them):
  - columns `refresher_heartbeat.rth_guard_mismatches` and `refresher_heartbeat.rth_guard_unexplained`, both `Integer NOT NULL server_default 0`, promoted.
  - `RefresherHeartbeatRepository.add_rth_guard_mismatches(self, n: int, *, conn=None) -> None` and `RefresherHeartbeatRepository.add_rth_guard_unexplained(self, n: int, *, conn=None) -> None`: `UPDATE ... SET col = col + n WHERE key = 'refresher'`; a no-op for `n <= 0`; never inserts (a count made before the refresher's first beat is dropped, by design).
  - `RefresherHeartbeatRepository.read()` returns keys `beat_at, cadence_s, session, cycle_ms, last_error, rth_guard_mismatches, rth_guard_unexplained`.
  - `beat()` is unchanged: its upsert names neither counter, so it never resets them (cumulative since the columns were added, index Handoff).

- [ ] **Step 1: Write the failing tests**

In `tests/db/test_market_refresh_repos.py`, change the imports at the top to:

```python
"""v201: the refresher's stores -- quote currencies, queue, marks, heartbeat."""
import pathlib
from datetime import datetime, timedelta, timezone

import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.script import ScriptDirectory

from swingbot.core.db.repositories import market_refresh as mr

REPO = pathlib.Path(__file__).resolve().parents[2]
```

(keep `UTC`, `T0`, `EPOCH` below as they are). Replace the final assertion
block of `test_heartbeat_is_one_upserted_row` so the read carries both
counters at zero:

```python
    assert h.read(conn=db_conn) == {"beat_at": T0 + timedelta(seconds=30), "cadence_s": 300.0,
                                    "session": "extended", "cycle_ms": None, "last_error": "boom",
                                    "rth_guard_mismatches": 0, "rth_guard_unexplained": 0}
    assert db_conn.execute(sa.text("select count(*) from refresher_heartbeat")).scalar() == 1
```

Then append at the end of the file:

```python


#: --- v266 V266-11: the RTH guard's heartbeat counters ------------------------------------

def _counters(h, conn):
    row = h.read(conn=conn)
    return row["rth_guard_mismatches"], row["rth_guard_unexplained"]


def test_rth_guard_mismatches_accumulate_across_beats(db_conn):
    h = mr.RefresherHeartbeatRepository()
    h.add_rth_guard_mismatches(2, conn=db_conn)          # no row yet: dropped, never inserted
    h.add_rth_guard_unexplained(5, conn=db_conn)
    assert h.read(conn=db_conn) is None
    h.beat(cadence_s=30, session="regular", cycle_ms=1, last_error=None, now=T0, conn=db_conn)
    assert _counters(h, db_conn) == (0, 0)
    h.add_rth_guard_mismatches(2, conn=db_conn)
    h.add_rth_guard_unexplained(3, conn=db_conn)
    h.beat(cadence_s=60, session="afterhours", cycle_ms=2, last_error=None,
           now=T0 + timedelta(seconds=30), conn=db_conn)   # a beat never resets them
    h.add_rth_guard_mismatches(1, conn=db_conn)
    assert _counters(h, db_conn) == (3, 3)


def test_rth_guard_counters_ignore_zero_and_negative(db_conn):
    h = mr.RefresherHeartbeatRepository()
    h.beat(cadence_s=30, session="regular", cycle_ms=1, last_error=None, now=T0, conn=db_conn)
    h.add_rth_guard_mismatches(4, conn=db_conn)
    for n in (0, -3):
        h.add_rth_guard_mismatches(n, conn=db_conn)
        h.add_rth_guard_unexplained(n, conn=db_conn)
    assert _counters(h, db_conn) == (4, 0)


def test_rth_guard_counters_are_not_null_with_a_zero_default(db_conn):
    db_conn.execute(sa.text(
        "insert into refresher_heartbeat (key, beat_at, cadence_s, session) "
        "values ('other', now(), 30, 'regular')"))
    row = db_conn.execute(sa.text(
        "select rth_guard_mismatches, rth_guard_unexplained from refresher_heartbeat "
        "where key = 'other'")).one()
    assert tuple(row) == (0, 0)


def _heartbeat_columns(connection) -> set[str]:
    return {c["name"] for c in sa.inspect(connection).get_columns("refresher_heartbeat")}


def test_v266_001_downgrade_drops_both_counters_and_upgrade_restores_them(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    names = {"rth_guard_mismatches", "rth_guard_unexplained"}
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        assert names <= _heartbeat_columns(connection)
        downgrade(cfg, ScriptDirectory.from_config(cfg).get_revision("v266_001").down_revision)
        remaining = _heartbeat_columns(connection)
        assert not names & remaining and "cadence_s" in remaining
        upgrade(cfg, "head")    # leave the shared empty-schema engine at head
        assert names <= _heartbeat_columns(connection)
```

In `tests/db/test_v201_tables.py`, change the `refresher_heartbeat` entry of `TABLES` to:

```python
    "refresher_heartbeat": ("key", "beat_at", "cadence_s", "session", "cycle_ms", "last_error",
                            "rth_guard_mismatches", "rth_guard_unexplained"),
```

(`NULLABLE` is unchanged: both counters are `NOT NULL`.)

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/db/test_market_refresh_repos.py tests/db/test_v201_tables.py`
Expected: FAIL — `AttributeError: 'RefresherHeartbeatRepository' object has no attribute 'add_rth_guard_mismatches'`; the round-trip dict lacks the two keys; the raw insert's select fails with `column "rth_guard_mismatches" does not exist`; `get_revision("v266_001")` raises; `test_registered_with_reasons_contract_and_no_sse[refresher_heartbeat]` fails on the promoted tuple. A run that *skips* these tests means the database is not reachable: start `swing-db` per `/replicate-prod-db`, never accept the skip.

- [ ] **Step 3: Add the Alembic revision**

First confirm the head: `python -m alembic heads` (expected at plan time: `v239_001 (head)`; if a v260-v265 revision landed first, use that id as `down_revision` and in the docstring's `Revises:` line).

Create `swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py`:

```python
"""refresher_heartbeat.rth_guard_mismatches / rth_guard_unexplained: the RTH guard's counters

v266 V266-11. The write-path RTH guard (V266-12) counts, on the refresher's
one heartbeat row and from whichever container writes daily bars, the daily
bars it held (rth_guard_mismatches) and the daily bars with a field it could
not explain (rth_guard_unexplained). Both are cumulative since this revision:
the refresher's beat() upsert names neither column, so it never resets them.

Additive: older code never reads the columns, and its heartbeat upsert leaves
them to the server default. Rollback is this revision's downgrade (drop both
columns); leaving them after a code rollback is also safe.

Revision ID: v266_001
Revises: v239_001
"""
import sqlalchemy as sa
from alembic import op

revision = "v266_001"
down_revision = "v239_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
depends_on = None
ROLLBACK_SAFE = ("Older code does not read rth_guard_mismatches or rth_guard_unexplained; "
                 "its heartbeat upsert leaves both to the server default 0.")

COLUMNS = ("rth_guard_mismatches", "rth_guard_unexplained")


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("refresher_heartbeat",
                      sa.Column(name, sa.Integer, nullable=False, server_default=sa.text("0")))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("refresher_heartbeat", name)
```

- [ ] **Step 4: Declare the columns in `schema.py`**

Replace the `refresher_heartbeat` table (`swingbot/core/db/schema.py:431-439`) with:

```python
refresher_heartbeat = register(sa.Table("refresher_heartbeat", METADATA,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("beat_at", sa.TIMESTAMP(timezone=True), nullable=False),
    sa.Column("cadence_s", sa.Float(53), nullable=False),
    sa.Column("session", sa.Text, nullable=False),
    sa.Column("cycle_ms", sa.Integer),
    sa.Column("last_error", sa.Text),
    # v266: the RTH guard's cumulative counters (held bars, unexplained bars);
    # incremented by UPDATE from any container, never reset by beat().
    sa.Column("rth_guard_mismatches", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column("rth_guard_unexplained", sa.Integer, nullable=False, server_default=sa.text("0")),
    *standard_columns()),
    ("key", "beat_at", "cadence_s", "session", "cycle_ms", "last_error",
     "rth_guard_mismatches", "rth_guard_unexplained"))
```

and add two lines to `PROMOTION_REASONS["refresher_heartbeat"]` (after `"last_error"`):

```python
        "rth_guard_mismatches": "NOT NULL v266 count of daily bars the RTH guard held; /market/updates",
        "rth_guard_unexplained": "NOT NULL v266 count of bars with an unexplained field; /market/updates",
```

(each reason is one line under 100 characters, `tests/db/test_schema_contract.py`).

- [ ] **Step 5: Add the repository methods**

In `swingbot/core/db/repositories/market_refresh.py`, replace `RefresherHeartbeatRepository.read` and add the counters below it (`beat` stays byte-identical):

```python
    def read(self, *, conn=None) -> dict | None:
        t = self.table
        stmt = sa.select(t.c.beat_at, t.c.cadence_s, t.c.session, t.c.cycle_ms,
                         t.c.last_error, t.c.rth_guard_mismatches,
                         t.c.rth_guard_unexplained).where(t.c.key == HEARTBEAT_KEY)
        with self._tx(conn) as c:
            row = c.execute(stmt).first()
        return None if row is None else dict(row._mapping)

    def _add(self, column: str, n: int, conn) -> None:
        """v266: ``column += n`` on the one heartbeat row; never inserts, so a
        count made before the refresher's first beat is dropped."""
        if n <= 0:
            return
        col = self.table.c[column]
        stmt = sa.update(self.table).where(self.table.c.key == HEARTBEAT_KEY).values({col: col + int(n)})
        with self._tx(conn) as c:
            c.execute(stmt)

    def add_rth_guard_mismatches(self, n: int, *, conn=None) -> None:
        """v266: count daily bars the RTH guard held out of the cache."""
        self._add("rth_guard_mismatches", n, conn)

    def add_rth_guard_unexplained(self, n: int, *, conn=None) -> None:
        """v266: count daily bars carrying a field the RTH guard could not explain."""
        self._add("rth_guard_unexplained", n, conn)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/db/test_market_refresh_repos.py tests/db/test_v201_tables.py tests/db/test_migrations.py tests/db/test_schema_contract.py tests/db/test_unknown_field_round_trip.py`
Expected: PASS, `0 failed`, `0 xfailed`, nothing skipped for want of a database. `test_migrations_produce_exactly_the_declared_schema` proves `schema.py` and `v266_001` agree; `test_exactly_one_head` proves the revision did not branch.

Run: `python scripts/dev/testrun.py file tests/admin_market/test_market_updates.py tests/refresher/test_loop.py`
Expected: PASS (their fakes stand in for the repository; the new `read()` keys are additive).

- [ ] **Step 7: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/db/schema.py swingbot/core/db/repositories/market_refresh.py swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`_add` is complexity 2).

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/db/migrations/versions/v266_001_rth_guard_mismatches.py swingbot/core/db/schema.py swingbot/core/db/repositories/market_refresh.py tests/db/test_market_refresh_repos.py tests/db/test_v201_tables.py
git commit -m "feat(v266): refresher_heartbeat rth_guard_mismatches and rth_guard_unexplained counters (alembic v266_001)"
```

### Task V266-12: Rewritten bars in `rth_guard`: `screen_rewritten_bars` and `screen_write` (one fetch per write)

**Model:** opus — the hold rules the cache depends on: a tail cut for new bars, all-or-nothing for rewrites (never mix re-adjusted and unadjusted bars), one shared fetch.

First of three tasks from the V266-12 row (split at 20 KB: V266-12b logs and counts, V266-12c wires `write_daily`). Needs V266-8b. **V266-10 must have recorded case A (zero held) before this task merges** (index Parallelisation).

**Rules (controller decision b, amended 2026-12-04):**
- A **rewritten** bar is a row of the write already in the cache, dated inside the guard's reach (`INTRADAY_DAYS`), whose OHLCV differ from the cached bar beyond `REWRITE_RTOL` (float noise; the CSV round-trips exactly). Unchanged bars are not re-screened.
- **All or nothing:** if any rewritten day is held, has no bins, or the fetch failed, `kept` is empty: the write persists nothing (new bars included), and the whole cached frame stays. A re-adjustment (dividend, split) rewrites every bar, so a partial restore would mix bases; this is the rewrite form of `screen_new_bars`' "hold from the first held day".
- No active provider: the rewrite lands unchecked, like new bars.
- `screen_write` fetches bins **once** over the union of new and rewritten days, then runs `screen_new_bars` and `screen_rewritten_bars` (over `new.kept`) on that one answer.

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (append)
- Modify: `tests/marketdata/test_rth_guard.py` (append)

**Interfaces:**
- Consumes: `attribute_bar`, `FIELDS` (V266-7b, V266-7); `screen_new_bars`, `GuardResult`, `Mismatch`, `UNCHECKED_NO_PROVIDER`, `UNCHECKED_FETCH_FAILED`, `_checkable_days`, `_reach`, `_default_fetch` (V266-8b). Test helpers in the same file: `D1, D2, D3, NOW, _daily, _week_bins, _Fetch, _clean` (V266-8b), `FLAT_GUARD` (V266-7b), `_bins`, `_set` (V266-7).
- Produces (final; V266-12b and V266-12c use them):
  - `rth_guard.REWRITE_RTOL = 1e-9`.
  - `rth_guard.RewriteResult(GuardResult)` — frozen dataclass, `eq=False`, one more field `rewritten: int = 0` (changed cached bars screened). `kept` empty with `rewritten > 0` means every one of them stays cached.
  - `rth_guard.screen_rewritten_bars(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *, now: datetime, fetch=None) -> RewriteResult` (`mismatches` = every held day).
  - `rth_guard.screen_write(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *, now: datetime, fetch=None) -> tuple[GuardResult, RewriteResult]` — `(new, rewritten)`; persist `rewritten.kept`. No new and no changed day: no fetch.
  - Frames are naive-`Date`-indexed yf OHLCV (the writer passes `daily_delta._ohlcv` frames).

- [ ] **Step 1: Write the failing tests**

Append to `tests/marketdata/test_rth_guard.py`:

```python
#: --- the write path: rewritten bars, one fetch (V266-12) ----------------------------------

def _changed(**rows):
    """_clean() with some days' fields replaced: _changed(D2={"Volume": 32100.0})."""
    days = {D1: "D1", D2: "D2", D3: "D3"}
    return _daily({d: {**FLAT_GUARD, **rows.get(name, {})} for d, name in days.items()})


#: A dividend-style re-adjustment: every price 1 % lower, the bins re-adjusted alike.
REBASED = {"Open": 99.0, "High": 99.5, "Low": 98.5, "Close": 99.0, "Volume": 32000.0}


def _rebased_bins():
    return pd.concat([_bins(d, price=99.0) for d in (D1, D2, D3)])


def test_rewritten_days_are_the_changed_cached_bars_inside_the_reach():
    old = date(2024, 10, 15)                                   # > INTRADAY_DAYS before NOW
    cached = _daily({old: FLAT_GUARD, D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _daily({old: {**FLAT_GUARD, "High": 120.0}, D1: FLAT_GUARD,
                     D2: {**FLAT_GUARD, "Volume": 32100.0}, D3: FLAT_GUARD})
    assert g._rewritten_days(closed, cached, NOW) == [D2]     # old: out of reach; D1 same; D3 new
    assert g._rewritten_days(closed, None, NOW) == []
    noise = _daily({D1: {**FLAT_GUARD, "Close": 100.0 + 1e-12}})
    assert g._rewritten_days(noise, cached, NOW) == []         # float noise is not a rewrite


def test_a_clean_rewrite_lands_and_fetches_only_the_changed_span():
    closed = _changed(D2={"Volume": 32100.0})
    fetch = _Fetch({"AAPL": _week_bins()})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=fetch)
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == () and res.unchecked is None
    assert res.rewritten == 1 and fetch.calls == [(["AAPL"], D2, D2)]


def test_a_clean_re_adjustment_of_every_bar_lands():
    closed = _daily({d: REBASED for d in (D1, D2, D3)})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _rebased_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.rewritten == 3 and res.mismatches == () and res.unexplained == ()


def test_one_held_bar_of_a_re_adjustment_keeps_all_three_cached():
    closed = _daily({D1: REBASED, D2: {**REBASED, "High": 104.0}, D3: REBASED})
    bins = _set(_rebased_bins(), "02:00", D2, High=104.0)     # D2's night explains the High
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert res.kept.empty                                       # all or nothing: never mix bases
    assert res.mismatches == (g.Mismatch("AAPL", D2, ("High",)),)
    assert res.rewritten == 3 and res.unchecked is None


def test_an_unexplained_rewrite_lands_and_is_reported():
    closed = _changed(D2={"High": 105.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _week_bins()}))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.mismatches == () and res.unexplained == (g.Mismatch("AAPL", D2, ("High",)),)


@pytest.mark.parametrize("answer", [{}, {"MSFT": _week_bins()}, {"AAPL": _week_bins().iloc[0:0]}])
def test_a_failed_fetch_keeps_the_whole_cached_frame(answer):
    closed = _changed(D2={"Volume": 32100.0}, D3={"Low": 99.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch(answer))
    assert res.kept.empty and res.rewritten == 2
    assert res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_a_rewrite_without_a_provider_lands_unchecked():
    closed = _changed(D2={"Volume": 32100.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch(None))
    pd.testing.assert_frame_equal(res.kept, closed)
    assert res.unchecked == g.UNCHECKED_NO_PROVIDER


def test_a_rewritten_day_the_bins_miss_keeps_the_whole_cached_frame():
    closed = _changed(D1={"Volume": 32100.0}, D2={"Volume": 32100.0})
    res = g.screen_rewritten_bars("AAPL", closed, _clean(), now=NOW, fetch=_Fetch({"AAPL": _week_bins((D2,))}))
    assert res.kept.empty and res.unchecked == g.UNCHECKED_FETCH_FAILED and res.mismatches == ()


def test_screen_write_fetches_once_for_new_and_rewritten_bars():
    cached = _daily({D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _changed(D1={"Volume": 32100.0})                   # D1 rewritten, D3 new
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", closed, cached, now=NOW, fetch=fetch)
    assert fetch.calls == [(["AAPL"], D1, D3)]
    pd.testing.assert_frame_equal(rewritten.kept, closed)
    assert new.mismatches == rewritten.mismatches == ()
    assert new.unchecked is None and rewritten.unchecked is None


def test_screen_write_a_held_rewrite_also_holds_the_new_bars():
    cached = _daily({D1: FLAT_GUARD, D2: FLAT_GUARD})
    closed = _changed(D1={"High": 105.0})                       # D3 is new and clean
    bins = _set(_week_bins(), "02:00", D1, High=105.0)
    new, rewritten = g.screen_write("AAPL", closed, cached, now=NOW, fetch=_Fetch({"AAPL": bins}))
    assert new.mismatches == () and list(new.kept.index) == list(closed.index)
    assert rewritten.kept.empty and rewritten.mismatches == (g.Mismatch("AAPL", D1, ("High",)),)


def test_screen_write_with_nothing_new_or_changed_does_not_fetch():
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", _clean(), _clean(), now=NOW, fetch=fetch)
    assert fetch.calls == []
    pd.testing.assert_frame_equal(rewritten.kept, _clean())
    assert new.unchecked is None and rewritten.unchecked is None


def test_screen_write_on_a_cold_cache_screens_every_reachable_row():
    fetch = _Fetch({"AAPL": _week_bins()})
    new, rewritten = g.screen_write("AAPL", _clean(), None, now=NOW, fetch=fetch)
    assert fetch.calls == [(["AAPL"], D1, D3)]
    pd.testing.assert_frame_equal(rewritten.kept, _clean())
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — the new tests with `AttributeError: ... no attribute '_rewritten_days'` (also `screen_rewritten_bars`, `screen_write`); earlier tests still pass.

- [ ] **Step 3: Append the rewrite screen**

Append at the end of `swingbot/core/marketdata/rth_guard.py` (no import changes: `dataclass`, `Callable`, `pd` and `dt` are imported since V266-8b):

```python
#: --- v266 V266-12: the write path's screen (rewritten bars, one fetch) -------------------

REWRITE_RTOL = 1e-9     # a cached bar is "rewritten" past float noise (the CSV round-trips exactly)


@dataclass(frozen=True, eq=False)       # holds a DataFrame: no field-wise ==
class RewriteResult(GuardResult):
    rewritten: int = 0      # changed cached bars screened; when kept is empty, all stay cached


def _rewritten_days(closed: pd.DataFrame, cached: pd.DataFrame | None, now: dt.datetime) -> list[dt.date]:
    """Days of ``closed`` already in ``cached``, inside the reach, whose OHLCV
    differ from the cached bar (unchanged bars are not re-screened)."""
    if closed is None or closed.empty or cached is None or cached.empty:
        return []
    common = closed.index.intersection(cached.index).sort_values()
    common = common[common >= pd.Timestamp(_reach(now))]
    if common.empty:
        return []
    new = closed.loc[common, list(FIELDS)].astype(float)
    old = cached.loc[common, list(FIELDS)].astype(float)
    same = ((new - old).abs() <= REWRITE_RTOL * (1.0 + old.abs())) | (new.isna() & old.isna())
    return [ts.date() for ts in common[~same.all(axis=1).to_numpy()]]


def _judge_rewrites(ticker: str, closed: pd.DataFrame, bins: pd.DataFrame, days: list[dt.date]):
    """(held, unexplained, unchecked) over the rewritten ``days``."""
    held, odd, unchecked = [], [], None
    for day in days:
        verdict = attribute_bar(closed.loc[pd.Timestamp(day)], bins, day)
        if verdict is None:
            unchecked = UNCHECKED_FETCH_FAILED
            continue
        hold, unexplained = verdict
        if unexplained:
            odd.append(Mismatch(ticker, day, unexplained))
        if hold:
            held.append(Mismatch(ticker, day, hold))
    return tuple(held), tuple(odd), unchecked


def screen_rewritten_bars(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                          now: dt.datetime,
                          fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                          ) -> RewriteResult:
    """Re-screen the rows of ``closed`` that rewrite a cached bar inside the
    reach with different values (a full or overlap-mismatch refetch). All or
    nothing: one held day, one day without bins, or a failed fetch empties
    ``kept``, so the write persists nothing and the whole cached frame stays;
    re-adjusted and unadjusted bars never mix. No provider: the rewrite lands."""
    days = _rewritten_days(closed, cached, now)
    if not days:
        return RewriteResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], days[0], days[-1])
    if got is None:
        return RewriteResult(kept=closed, unchecked=UNCHECKED_NO_PROVIDER, rewritten=len(days))
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return RewriteResult(kept=closed.iloc[0:0], unchecked=UNCHECKED_FETCH_FAILED, rewritten=len(days))
    held, odd, unchecked = _judge_rewrites(ticker, closed, bins, days)
    kept = closed.iloc[0:0] if held or unchecked else closed
    return RewriteResult(kept=kept, mismatches=held, unchecked=unchecked, unexplained=odd,
                         rewritten=len(days))


def screen_write(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                 now: dt.datetime,
                 fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                 ) -> tuple[GuardResult, RewriteResult]:
    """(new, rewritten) for one write, from one fetch: new bars are the rows
    after ``cached``'s last bar (screen_new_bars), rewritten bars the changed
    cached ones (screen_rewritten_bars over new.kept). Persist ``rewritten.kept``."""
    after = None if cached is None or cached.empty else pd.DatetimeIndex(cached.index).max()
    days = _checkable_days(closed, after, now) + _rewritten_days(closed, cached, now)
    if not days:
        return GuardResult(kept=closed), RewriteResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], min(days), max(days))

    def once(_tickers, _start, _end):
        return got

    new = screen_new_bars(ticker, closed, after=after, now=now, fetch=once)
    return new, screen_rewritten_bars(ticker, new.kept, cached, now=now, fetch=once)
```

Extend the module docstring's last lines (V266-8b's `The screen (screen_new_bars) lives below the rules; its default fetch is` / `router.halfhour_bins, imported lazily.`) with:
`The write path (screen_write) also re-screens rewritten cached bars, all or nothing.`

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py tests/scripts/test_rth_guard_check.py`
Expected: PASS, `0 failed`, `0 xfailed` (checked at plan time in a scratch harness assembled from V266-7, V266-7b, V266-8b and this task).

- [ ] **Step 5: Import contract, syntax and complexity**

Run: `git grep -n "^from swingbot\|^import swingbot" swingbot/core/marketdata/rth_guard.py`
Expected: exactly one line, the `swingbot.core.market.session` import.

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; no regression (radon at plan time: `screen_rewritten_bars` 8, `_rewritten_days` 7, `_judge_rewrites` 5, `screen_write` 5).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard re-screens rewritten cached bars, all or nothing, one fetch per write"
```

### Task V266-12b: `rth_guard.record_result`: log lines and heartbeat counters

**Model:** sonnet — one logging/counting function on a fixed message contract (verbatim lines below) with a swallowed counter; every line is pinned by a test.

Second of three tasks from the V266-12 row. Needs V266-12 (`RewriteResult`) and V266-11 (`add_rth_guard_mismatches`, `add_rth_guard_unexplained`).

**Lines (index Global Constraints; controller decision a; amendment 2026-12-04):**
- per held day, WARNING: `rth_guard mismatch <ticker> <YYYY-MM-DD> <Field,Field>`; from a rewrite screen the line ends ` (rewrite, cached bar kept)`.
- per unexplained day, INFO: `rth_guard unexplained <ticker> <YYYY-MM-DD> <Field,Field>`.
- failed fetch, WARNING: `rth_guard fetch-failed <ticker>: new bars held until the next write` (rewrite: `...: rewritten bars keep their cached values`).
- a rewrite kept from the cache, one WARNING summary: `rth_guard rewrite held <ticker>: <N> rewritten bar(s) kept from the cache, nothing written`.
- counters: held days into `rth_guard_mismatches`, unexplained days into `rth_guard_unexplained`, each only when > 0; a failed fetch counts nothing; any exception is swallowed under tag `marketdata.rth_guard.count` and never blocks a write. `no-provider` is silent.

**Files:**
- Modify: `swingbot/core/marketdata/rth_guard.py` (add `import logging` and the module logger; append)
- Modify: `tests/marketdata/test_rth_guard.py` (append)

**Interfaces:**
- Consumes: `GuardResult`, `RewriteResult`, `Mismatch`, `UNCHECKED_FETCH_FAILED`, `UNCHECKED_NO_PROVIDER` (V266-8b, V266-12); `market_refresh.refresher_heartbeat_repo()` with `add_rth_guard_mismatches(n)` / `add_rth_guard_unexplained(n)` (V266-11, imported lazily); `swingbot.core.infra.swallowed.swallowed` (exists, imported lazily). Test helpers `D1, D2, D3, _clean` (V266-8b).
- Produces (final; V266-12c calls it twice per write): `rth_guard.record_result(result: GuardResult, ticker: str, *, rewrite: bool = False) -> None`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/marketdata/test_rth_guard.py`:

```python
#: --- record_result: log lines and heartbeat counters (V266-12b) -------------------------
import logging


class _Repo:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []

    def add_rth_guard_mismatches(self, n, *, conn=None):
        if self.exc is not None:
            raise self.exc
        self.calls.append(("held", n))

    def add_rth_guard_unexplained(self, n, *, conn=None):
        self.calls.append(("unexplained", n))


@pytest.fixture
def repo(monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    fake = _Repo()
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo", lambda: fake)
    return fake


def _guard_lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == g.__name__]


def test_record_result_logs_held_at_warning_and_unexplained_at_info(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    res = g.GuardResult(kept=_clean(), mismatches=(g.Mismatch("AAPL", D2, ("High", "Volume")),),
                        unexplained=(g.Mismatch("AAPL", D1, ("Volume",)), g.Mismatch("AAPL", D3, ("Open",))))
    g.record_result(res, "AAPL")
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High,Volume"),
        (logging.INFO, "rth_guard unexplained AAPL 2026-10-13 Volume"),
        (logging.INFO, "rth_guard unexplained AAPL 2026-10-15 Open")]
    assert repo.calls == [("held", 1), ("unexplained", 2)]


def test_record_result_of_a_held_rewrite_adds_one_summary_line(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    res = g.RewriteResult(kept=_clean().iloc[0:0], rewritten=3,
                          mismatches=(g.Mismatch("AAPL", D1, ("Low",)), g.Mismatch("AAPL", D3, ("High",))))
    g.record_result(res, "AAPL", rewrite=True)
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-13 Low (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-15 High (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 3 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == [("held", 2)]


def test_record_result_marks_a_failed_fetch(repo, caplog):
    caplog.set_level(logging.INFO, logger=g.__name__)
    g.record_result(g.GuardResult(kept=_clean(), unchecked=g.UNCHECKED_FETCH_FAILED), "AAPL")
    g.record_result(g.RewriteResult(kept=_clean().iloc[0:0], unchecked=g.UNCHECKED_FETCH_FAILED, rewritten=2),
                    "AAPL", rewrite=True)
    assert _guard_lines(caplog) == [
        (logging.WARNING, "rth_guard fetch-failed AAPL: new bars held until the next write"),
        (logging.WARNING, "rth_guard fetch-failed AAPL: rewritten bars keep their cached values"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 2 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == []                                     # a failed fetch is not a held field


def test_record_result_of_a_clean_or_unchecked_screen_is_silent(repo, caplog):
    caplog.set_level(logging.DEBUG, logger=g.__name__)
    for res in (g.GuardResult(kept=_clean()), g.RewriteResult(kept=_clean(), rewritten=2),
                g.GuardResult(kept=_clean(), unchecked=g.UNCHECKED_NO_PROVIDER)):
        g.record_result(res, "AAPL", rewrite=isinstance(res, g.RewriteResult))
    assert [line for line in _guard_lines(caplog) if line[0] >= logging.INFO] == []
    assert repo.calls == []


def test_a_counter_failure_is_swallowed(monkeypatch, caplog):
    from swingbot.core.db.repositories import market_refresh
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo",
                        lambda: _Repo(exc=RuntimeError("db down")))
    g.record_result(g.GuardResult(kept=_clean(), mismatches=(g.Mismatch("AAPL", D2, ("High",)),)), "AAPL")
    assert any(getattr(r, "swallowed_tag", None) == "marketdata.rth_guard.count" for r in caplog.records)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: FAIL — the new tests with `AttributeError: ... no attribute 'record_result'`; earlier tests still pass.

- [ ] **Step 3: Add the logger**

In `swingbot/core/marketdata/rth_guard.py`, add `import logging` to the stdlib imports (after `import datetime as dt`) and, directly below the `from swingbot.core.market.session import (...)` block:

```python
log = logging.getLogger(__name__)
```

- [ ] **Step 4: Append `record_result`**

Append at the end of `swingbot/core/marketdata/rth_guard.py`:

```python
#: --- v266 V266-12b: log and count one screen ---------------------------------------------

def _count_on_heartbeat(held: int, unexplained: int) -> None:
    """Add to the heartbeat counters; a failure never blocks a write."""
    if held <= 0 and unexplained <= 0:
        return
    try:
        from swingbot.core.db.repositories.market_refresh import refresher_heartbeat_repo
        repo = refresher_heartbeat_repo()
        if held > 0:
            repo.add_rth_guard_mismatches(held)
        if unexplained > 0:
            repo.add_rth_guard_unexplained(unexplained)
    except Exception as exc:  # noqa: BLE001 -- a counter must never block a daily write
        from swingbot.core.infra.swallowed import swallowed
        swallowed(log, "marketdata.rth_guard.count", exc, "rth_guard count not recorded: %s", exc)


def _kept_from_cache(result: GuardResult) -> int:
    """Changed cached bars a rewrite screen kept from the cache (0 when it landed)."""
    if isinstance(result, RewriteResult) and result.rewritten and result.kept.empty:
        return result.rewritten
    return 0


def record_result(result: GuardResult, ticker: str, *, rewrite: bool = False) -> None:
    """Log and count one screen (spec section 3, controller decision a): held
    days at WARNING, unexplained days at INFO, a failed fetch at WARNING, and a
    rewrite kept from the cache as one summary line; held days count in
    rth_guard_mismatches, unexplained days in rth_guard_unexplained."""
    suffix = " (rewrite, cached bar kept)" if rewrite else ""
    for m in result.mismatches:
        log.warning("rth_guard mismatch %s %s %s%s", ticker, m.day.isoformat(), ",".join(m.fields), suffix)
    for m in result.unexplained:
        log.info("rth_guard unexplained %s %s %s", ticker, m.day.isoformat(), ",".join(m.fields))
    if result.unchecked == UNCHECKED_FETCH_FAILED:
        what = "rewritten bars keep their cached values" if rewrite else "new bars held until the next write"
        log.warning("rth_guard fetch-failed %s: %s", ticker, what)
    kept = _kept_from_cache(result)
    if kept:
        log.warning("rth_guard rewrite held %s: %d rewritten bar(s) kept from the cache, nothing written",
                    ticker, kept)
    _count_on_heartbeat(len(result.mismatches), len(result.unexplained))
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py tests/scripts/test_rth_guard_check.py`
Expected: PASS, `0 failed`, `0 xfailed` (checked in the plan-time harness; V266-9b's import-contract test still passes: the new imports are lazy).

- [ ] **Step 6: Import contract, syntax and complexity**

Run: `git grep -n "^from swingbot\|^import swingbot" swingbot/core/marketdata/rth_guard.py`
Expected: exactly one line, the `swingbot.core.market.session` import.

Run: `python -m py_compile swingbot/core/marketdata/rth_guard.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; no regression (radon at plan time: `record_result` 7, `_count_on_heartbeat` 6, `_kept_from_cache` 4).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/rth_guard.py tests/marketdata/test_rth_guard.py
git commit -m "feat(v266): rth_guard.record_result logs held, unexplained and rewrite-held lines and counts on the heartbeat"
```

### Task V266-12c: `write_daily` screens `alpaca-all` bars before the lease

**Model:** opus — wires the guard into the one writer of both daily caches: cut order (persist rule, guard, lease), the all-held early return and the lease boundary are what keep the cache hole-free; integration tests pin each against a real temp cache.

Third of three tasks from the V266-12 row. Needs V266-12 (`screen_write`), V266-12b (`record_result`), V266-3 (`write_daily(now=)`, `_clock`, `_utc_now`, `last_persistable`) and V266-3b (callers pass `now`).

**What changes for the cache (index Global Constraints, Guard placement; controller decision b, amended 2026-12-04):**
- Basis `alpaca-all` only; `yfinance-auto_adjust` is never screened (the Handoff's same-adjustment rule).
- Order inside `write_daily`: persist-rule cut, then the guard (it reads the cached file and runs the 30-minute fetch **outside** the lease), then the lease, merge and sidecar as before.
- A new bar with a held field and every later bar of that write are not persisted (no hole). A held rewritten bar (or a rewrite without bins) keeps the **whole** cached frame: nothing of that write is persisted, so re-adjusted and unadjusted bars never mix. A failed fetch holds every new bar and, when bars were rewritten, the whole write. No active Alpaca provider passes everything unchecked (this is why every pre-existing `write_daily` test stays green: `tests/conftest.py:132` blanks `ALPACA_API_KEY_ID`).
- The guard held everything the write would persist: `write_daily` returns the cached frame and touches neither CSV nor sidecar, so the next cycle retries.
- Known limit (index Handoff): a write at 16:16 ET cannot see the day's own 20:00-24:00 bins; a later full refetch re-screens that bar only if its values changed, which is exactly when an evening print reached it.

**Files:**
- Modify: `swingbot/core/marketdata/daily_delta.py` (import `rth_guard`; module docstring; new `_guarded`; `write_daily`)
- Create: `tests/marketdata/test_daily_delta_guard.py`

**Interfaces:**
- Consumes: `rth_guard.screen_write(ticker, closed, cached, *, now, fetch=None) -> (GuardResult, RewriteResult)` (V266-12) and `rth_guard.record_result(result, ticker, *, rewrite=False)` (V266-12b); `router.halfhour_bins` (V266-8, the guard's lazy default fetch, monkeypatched in tests); `write_daily(..., now=)`, `_clock`, `_utc_now` (V266-3); `read_daily`, `_ohlcv`, `BASIS_ALPACA`, `BASIS_YF` (exist). Test helpers `FLAT_GUARD`, `FLAT_RTH`, `_Fetch`, `_bins`, `_set` from `tests/marketdata/test_rth_guard.py` (V266-7, V266-7b, V266-8b).
- Produces: `daily_delta._guarded(ticker: str, closed: pd.DataFrame, basis: str, now: datetime | None) -> pd.DataFrame` (the frame to persist); `write_daily` signature unchanged from V266-3.

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_daily_delta_guard.py`:

```python
"""v266 V266-12c: write_daily runs the RTH guard on alpaca-all bars after the
persist-rule cut and before the lease. Frames are on the guard's FLAT_GUARD
basis (rth prices, 04:00-20:00 volume of the flat all-day bins), so a clean
bar is clean by construction (controller decision c)."""
import contextlib
import logging
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from swingbot import config
from swingbot.core.marketdata import daily_delta as dd, data_store
from swingbot.core.marketdata.providers import router
from tests.marketdata.test_rth_guard import FLAT_GUARD, FLAT_RTH, _Fetch, _bins, _set

D1, D2, D3, D4 = date(2026, 10, 13), date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16)
NOW = datetime(2026, 10, 15, 21, 0, tzinfo=timezone.utc)     # Thu 17:00 ET: D3 persistable, D4 not
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
GUARD_LOG = "swingbot.core.marketdata.rth_guard"


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "ALPACA_ANCHOR_DATE", "2026-01-05")
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    data_store.clear_normalized_frame_cache()


class _Repo:
    def __init__(self, exc=None):
        self.exc, self.calls = exc, []

    def add_rth_guard_mismatches(self, n, *, conn=None):
        if self.exc is not None:
            raise self.exc
        self.calls.append(("held", n))

    def add_rth_guard_unexplained(self, n, *, conn=None):
        self.calls.append(("unexplained", n))


@pytest.fixture
def repo(monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    fake = _Repo()
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo", lambda: fake)
    return fake


@pytest.fixture
def bins(monkeypatch):
    """bins(answer) installs a fake router.halfhour_bins and returns it."""
    def install(answer):
        fake = _Fetch(answer)
        monkeypatch.setattr(router, "halfhour_bins", fake)
        return fake
    return install


def _week(days=(D1, D2, D3)):
    return pd.concat([_bins(d) for d in days])


def _frame(rows, source="alpaca"):
    df = pd.DataFrame(list(rows.values()), columns=OHLCV,
                      index=pd.DatetimeIndex([pd.Timestamp(d) for d in rows], name="Date"))
    df.attrs["source"] = source
    return df


def _seed(rows):
    data_store.atomic_write_csv(_frame(rows), dd.cache_file("AAPL", dd.BASIS_ALPACA))
    data_store.clear_normalized_frame_cache()


def _cached():
    return dd.read_daily("AAPL", dd.BASIS_ALPACA)


def _days(df):
    return [ts.date() for ts in pd.DatetimeIndex(df.index)]


def _lines(caplog):
    return [(r.levelno, r.getMessage()) for r in caplog.records if r.name == GUARD_LOG]


def test_clean_new_bars_are_screened_once_after_the_persist_cut(bins, repo, caplog):
    fetch = bins({"AAPL": _week()})
    fresh = _frame({d: FLAT_GUARD for d in (D1, D2, D3, D4)})        # D4 is not persistable yet
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2, D3]
    assert fetch.calls == [(["AAPL"], D1, D3)]
    assert repo.calls == [] and _lines(caplog) == []


def test_a_held_new_bar_and_every_later_one_stay_out_of_the_cache(bins, repo, caplog):
    _seed({D1: FLAT_GUARD})
    fetch = bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})   # D2's night print
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(out) == [D1] and _days(_cached()) == [D1]
    assert fetch.calls == [(["AAPL"], D2, D3)]                        # D1 unchanged: not re-screened
    assert (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High") in _lines(caplog)
    assert repo.calls == [("held", 1)]


def test_an_unexplained_field_is_logged_counted_and_persisted(bins, repo, caplog):
    caplog.set_level(logging.INFO, logger=GUARD_LOG)
    bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: FLAT_GUARD, D3: FLAT_RTH})   # RTH-only volume: unexplained
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2, D3]
    assert _lines(caplog) == [(logging.INFO, "rth_guard unexplained AAPL 2026-10-15 Volume")]
    assert repo.calls == [("unexplained", 1)]


def test_a_failed_fetch_writes_no_new_bar(bins, repo, caplog):
    _seed({D1: FLAT_GUARD})
    bins({})
    fresh = _frame({d: FLAT_GUARD for d in (D1, D2, D3)})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1]
    assert (logging.WARNING, "rth_guard fetch-failed AAPL: new bars held until the next write") in _lines(caplog)
    assert repo.calls == []


def test_when_every_bar_is_held_nothing_is_written(bins, repo):
    bins({})
    out = dd.write_daily("AAPL", _frame({d: FLAT_GUARD for d in (D1, D2, D3)}),
                         basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert out is None and _cached() is None
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) is None


def test_a_held_rewrite_keeps_the_whole_cached_frame_and_writes_nothing(bins, repo, caplog):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    path = dd.cache_file("AAPL", dd.BASIS_ALPACA)
    before = open(path, "rb").read()
    fetch = bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    out = dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert _days(out) == [D1, D2, D3] and open(path, "rb").read() == before
    assert dd.read_meta("AAPL", dd.BASIS_ALPACA) is None              # no sidecar written either
    assert fetch.calls == [(["AAPL"], D2, D2)]
    assert _lines(caplog) == [
        (logging.WARNING, "rth_guard mismatch AAPL 2026-10-14 High (rewrite, cached bar kept)"),
        (logging.WARNING, "rth_guard rewrite held AAPL: 1 rewritten bar(s) kept from the cache, nothing written")]
    assert repo.calls == [("held", 1)]


def test_one_held_bar_of_a_dividend_re_adjustment_keeps_all_three_cached(bins, repo, caplog):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    rebased = {"Open": 99.0, "High": 99.5, "Low": 98.5, "Close": 99.0, "Volume": 32000.0}
    week = pd.concat([_bins(d, price=99.0) for d in (D1, D2, D3)])      # bins re-adjusted alike
    bins({"AAPL": _set(week, "02:00", D2, High=104.0)})
    fresh = _frame({D1: rebased, D2: {**rebased, "High": 104.0}, D3: rebased, D4: rebased})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    cached = _cached()
    assert _days(cached) == [D1, D2, D3]
    assert list(cached["Close"]) == [100.0, 100.0, 100.0]               # never a mix of bases
    assert (logging.WARNING, "rth_guard rewrite held AAPL: 3 rewritten bar(s) kept from the cache, "
            "nothing written") in _lines(caplog)
    assert repo.calls == [("held", 1)]


def test_a_clean_rewrite_lands_and_only_changed_bars_are_screened(bins, repo):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    fetch = bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "Volume": 32100.0}, D3: FLAT_GUARD})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert _cached().loc[pd.Timestamp(D2), "Volume"] == 32100.0
    assert fetch.calls == [(["AAPL"], D2, D2)] and repo.calls == []


def test_an_unchanged_full_refetch_fetches_no_bins(bins, repo):
    _seed({d: FLAT_GUARD for d in (D1, D2, D3)})
    fetch = bins({"AAPL": _week()})
    dd.write_daily("AAPL", _frame({d: FLAT_GUARD for d in (D1, D2, D3)}),
                   basis=dd.BASIS_ALPACA, full=True, now=NOW)
    assert fetch.calls == [] and _days(_cached()) == [D1, D2, D3]


def test_the_yfinance_basis_is_never_screened(bins, repo):
    fetch = bins({"AAPL": _week()})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 999.0}}, source="yfinance")
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_YF, full=False, now=NOW)
    assert fetch.calls == [] and _days(dd.read_daily("AAPL", dd.BASIS_YF)) == [D1, D2]


def test_without_a_provider_bars_pass_unchecked_and_silently(bins, repo, caplog):
    caplog.set_level(logging.INFO, logger=GUARD_LOG)
    bins(None)
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1, D2]
    assert _lines(caplog) == [] and repo.calls == []


def test_the_guard_fetch_runs_before_the_lease(monkeypatch, repo):
    events = []

    def fetch(tickers, start, end):
        events.append("fetch")
        return {"AAPL": _week()}

    @contextlib.contextmanager
    def lease(*args, **kwargs):
        events.append("lease")
        yield True
        events.append("release")

    monkeypatch.setattr(router, "halfhour_bins", fetch)
    monkeypatch.setattr(dd.layer, "lease", lease)
    dd.write_daily("AAPL", _frame({D1: FLAT_GUARD}), basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert events == ["fetch", "lease", "release"]


def test_a_counter_failure_never_blocks_the_write(bins, monkeypatch):
    from swingbot.core.db.repositories import market_refresh
    monkeypatch.setattr(market_refresh, "refresher_heartbeat_repo",
                        lambda: _Repo(exc=RuntimeError("db down")))
    _seed({D1: FLAT_GUARD})
    bins({"AAPL": _set(_week(), "02:00", D2, High=105.0)})
    fresh = _frame({D1: FLAT_GUARD, D2: {**FLAT_GUARD, "High": 105.0}, D3: FLAT_GUARD})
    dd.write_daily("AAPL", fresh, basis=dd.BASIS_ALPACA, full=False, now=NOW)
    assert _days(_cached()) == [D1]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_guard.py`
Expected: FAIL — the screened tests persist every bar (`assert [D1, D2, D3] == [D1]`), `fetch.calls == []` where a call is expected, no `rth_guard` log lines. `test_the_yfinance_basis_is_never_screened` and `test_an_unchanged_full_refetch_fetches_no_bins` already pass (nothing screens yet).

- [ ] **Step 3: Import the guard and document the rule**

In `swingbot/core/marketdata/daily_delta.py`, change the marketdata import line to:

```python
from swingbot.core.marketdata import data_store, rth_guard, spot_metals, yf_safe
```

(`rth_guard` imports only `swingbot.core.market.session` at module level, so there is no cycle.) In the module docstring, directly after the `write` rule lines (as V266-3 left them), add:

```text
  guard    alpaca-all only, after the write cut and before the lease (v266):
           rth_guard.screen_write holds a new bar with a held field and every
           later bar, keeps the whole cached frame for a held rewrite, and
           record_result logs and counts on the refresher heartbeat.
```

- [ ] **Step 4: Add `_guarded` and call it from `write_daily`**

Add directly above `write_daily`:

```python
def _guarded(ticker: str, closed: pd.DataFrame, basis: str, now: datetime | None) -> pd.DataFrame:
    """v266: the RTH guard, before the lease (its 30-minute fetch never runs
    under it). alpaca-all only: new bars from the first held field on are
    dropped; a held rewrite empties the frame, so the whole cached frame
    stays. Logs and counts."""
    if basis != BASIS_ALPACA or closed.empty:
        return closed
    cached = read_daily(ticker, basis)
    cached = _ohlcv(cached) if cached is not None and not cached.empty else None
    new, rewritten = rth_guard.screen_write(ticker, closed, cached, now=now or _utc_now())
    rth_guard.record_result(new, ticker)
    rth_guard.record_result(rewritten, ticker, rewrite=True)
    return rewritten.kept
```

In `write_daily` (as V266-3 left it), replace

```python
    closed = closed[closed.index <= pd.Timestamp(through)]
    if closed.empty and not full:
        return read_daily(ticker, basis)
```

with

```python
    closed = closed[closed.index <= pd.Timestamp(through)]
    if closed.empty and not full:
        return read_daily(ticker, basis)
    screened = _guarded(ticker, closed, basis, now)
    if screened.empty and not closed.empty:
        return read_daily(ticker, basis)      # the guard held every bar: write nothing, retry next cycle
    closed = screened
```

Everything from `with layer.lease(...)` on is unchanged (the merge and `_next_meta(..., vendor=closed, through=through)` now see the screened frame). Also add one sentence to the `write_daily` docstring: `alpaca-all bars pass rth_guard first (v266), outside the lease.`

- [ ] **Step 5: Run the tests to verify they pass, with the writer's existing tests**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_daily_delta_guard.py tests/marketdata/test_daily_delta.py tests/marketdata/test_persist_rule.py tests/marketdata/test_daily_delta_parity.py tests/scanning/test_crawl_delta_path.py`
Expected: PASS, `0 failed`, `0 xfailed` (`test_daily_delta_guard.py`: 13 tests; checked in the plan-time harness). The existing writer tests pass unchanged because no Alpaca provider is active under `tests/conftest.py`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_rth_guard.py`
Expected: PASS (importing its helpers from another module changes nothing).

- [ ] **Step 6: Syntax and complexity check**

Run: `python -m py_compile swingbot/core/marketdata/daily_delta.py && python scripts/dev/complexity_gate.py`
Expected: no output from `py_compile`; the gate reports no regression (`write_daily` gains one `if` with an `and`; radon at plan time: `write_daily` 10, `_guarded` 6).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/daily_delta.py tests/marketdata/test_daily_delta_guard.py
git commit -m "feat(v266): write_daily screens alpaca-all bars through rth_guard before the lease"
```

