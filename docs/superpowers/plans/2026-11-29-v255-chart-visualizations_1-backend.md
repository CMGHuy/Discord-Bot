# v255 Part 1 — Backend: dependency check and fee basis, stored excursion prices, backfill, two analytics endpoints

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-26-v255-chart-visualizations-design.md](../specs/2026-11-26-v255-chart-visualizations-design.md)
**Index:** [2026-11-29-v255-chart-visualizations_0-index.md](2026-11-29-v255-chart-visualizations_0-index.md) — Goal, Architecture, `## Global Constraints`, `## Review Focus`, `## Parallelisation`, the task ledger and the `## Handoff` decisions all live there and bind every task below.

Tasks V255-1, V255-2, V255-3, V255-3b (V255-3 split at 20 KB; the controller adds the `b` ledger row). Run strictly in id order, one implementer at a time.
Python tests run with `python scripts/dev/testrun.py file <test>`. Tests under
`tests/db/` and `tests/admin/test_api*.py` reach Postgres: run
`/replicate-prod-db` once before the first such run, in the shared
`swing-db` container (port 56789, `.env` credentials, never printed). No task
runs the full suite; CI does.

Names fixed by the ledger and used across tasks:

- `mfe_mae.excursion_prices(entry, risk, is_bull, mfe_r, mae_r) -> tuple[float | None, float | None]` (V255-1).
- Journal doc keys `mfe_price`, `mae_price` (V255-1; backfilled by V255-2; mirrored by V255-4's `JournalEntry`).
- `page_bodies.R_BIN_WIDTH`, `R_BIN_LO`, `R_BIN_HI`, `r_histogram_body`, `daily_r_body`; routes `analytics_r_histogram`, `analytics_daily_r` (V255-3 bodies, V255-3b routes; consumed by V255-4).

# Phase 1 — Stored excursion prices

### Task V255-1: Dependency check, fee basis, excursion prices on journal rows

**Model:** sonnet — two read-only checks, then a pure function plus two writer edits, each pinned by an existing test file; no design choice left open.

**Files:**
- Modify: `swingbot/core/analytics/mfe_mae.py` (module docstring, new `excursion_prices`, `_result`, `compute_excursion`)
- Modify: `swingbot/core/analytics/journal.py` (`build_entry`)
- Modify: `swingbot/core/analytics/excursion_upgrade.py` (module docstring, `_changes`)
- Modify: `tests/analytics/test_mfe_mae.py`
- Modify: `tests/analytics/test_journal.py`
- Modify: `tests/excursion/test_compute_excursion.py`
- Modify: `tests/excursion/test_excursion_upgrade.py`
- Modify: `docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md` (new `## Results` section at the end)

**Interfaces:**
- Consumes: `mfe_mae._Inputs` (frozen dataclass `entry, risk, start, end, is_bull`, mfe_mae.py:60), `mfe_mae._inputs(trade)` (risk = `|entry − stop_loss|`).
- Produces:
  - `excursion_prices(entry: float, risk: float, is_bull: bool, mfe_r: float | None, mae_r: float | None) -> tuple[float | None, float | None]` — bull `(entry + mfe_r*risk, entry − mae_r*risk)`, bear `(entry − mfe_r*risk, entry + mae_r*risk)`, each `round(…, 4)`; a None R gives a None price. V255-2's SQL mirrors this exact arithmetic.
  - `_result(mfe_r, mae_r, trade, source, inputs: _Inputs) -> dict` — keys `mfe_r, mae_r, exit_efficiency, excursion_source, mfe_price, mae_price`. Prices are computed from the **rounded** (4dp) R values, so a backfill from the stored R gives the same price.
  - Journal doc keys `mfe_price: float | None`, `mae_price: float | None`, placed right after `excursion_source`; both None whenever `mfe_r` is None (no frames, or `compute_excursion` returned None).
  - `excursion_upgrade._changes(entry, trade, m) -> dict` returns eight keys: `mfe_r, mae_r, mfe_price, mae_price, exit_efficiency, excursion_source, tags, auto_lesson`.
  - `compute_mfe_mae` keeps its three-key contract (`mfe_r, mae_r, exit_efficiency`) unchanged.

Context: `mfe_mae._inputs` sizes R by the trade record's `stop_loss` (the
spec's Out-of-scope note); prices are computed **inside** `mfe_mae` from the
same `_Inputs`, so a box can never disagree with the stored R (D2, Handoff 9).
`pnl_calendar.ROW_KEYS` and `CalendarTrade` do not change. The Discord PNG's
`lifecycle_embeds._excursion_markers` is not touched.

- [ ] **Step 1: Dependency markers and fee basis (stop with `BLOCKED` on a miss)**

Run from the worktree root:

```bash
check() { git grep -q -F "$2" -- "$1" && echo "OK      $1 :: $2" || echo "MISSING $1 :: $2"; }
check frontend/src/app/ui/testing/component-css.ts "componentCss"          # v252 V252-5
check frontend/src/app/ui/motion/motion.service.ts "REDUCED_MOTION_QUERY"  # v253 V253-4
check frontend/src/styles/_motion.scss "prefers-reduced-motion"            # v253 V253-5
check frontend/src/app/ui/breakpoints.ts "finePointer"                     # v254 V254-2
check frontend/src/app/ui/testing/viewport-stub.ts "viewportStub"          # v254 V254-2
git grep -n -F "<sb-drawer" -- frontend/src/app/workspaces/dashboard/trade-drawer.ts \
  && echo "MISSING V254-16 (trade-drawer still owns an sb-drawer)" || echo "OK      V254-16 trade drawer is split content"
git grep -n -i "fee" -- swingbot/core/analytics/metrics.py || echo "FEE: no hit in metrics.py"
git grep -n "mfe_price" -- swingbot || echo "mfe_price: not in swingbot yet"
```

Expected: every check line `OK`, then `FEE: no hit in metrics.py` and `mfe_price: not in swingbot yet`.

- Any `MISSING` line: stop and report `BLOCKED: v252/v253/v254 marker missing: <line>` (index `**Depends on:**`).
- A `fee` hit in `metrics.py` that applies a fee to `r_multiple`: stop and report `BLOCKED: r_multiple applies fees (<file:line>); the basis label "gross of fees" is wrong` (Handoff 3). A hit in a comment or docstring that does not change `r_multiple` is quoted in the Results and the task continues.
- `mfe_price` already present in `swingbot`: a previous run got further; read `git log --oneline -5` and resume at the first step whose test still fails.

Append the findings to the spec as its last section (it has no `## Results` yet):

```markdown
## Results

### V255-1 — dependency markers and fee basis (<YYYY-MM-DD>)

- v252 `componentCss` (ui/testing/component-css.ts): present.
- v253 `REDUCED_MOTION_QUERY` (ui/motion/motion.service.ts) and the reduced-motion block in `_motion.scss`: present.
- v254 `finePointer` (ui/breakpoints.ts), `viewportStub` (ui/testing/viewport-stub.ts), V254-16 trade drawer as split content: present.
- Fee basis: `git grep -n -i "fee" swingbot/core/analytics/metrics.py` → no hit. `r_realized` = `metrics.r_multiple`, no fee handling; the overview basis label stays `realised, before tax; gross of fees`.
```

Fill in the date; if the fee grep printed a harmless line, quote it in the fee bullet.

- [ ] **Step 2: Write the failing tests**

In `tests/analytics/test_mfe_mae.py`, change the import line and append:

```python
from swingbot.core.analytics.mfe_mae import compute_mfe_mae, excursion_prices


def test_excursion_prices_long():
    # entry 100, risk 2: +2R high is 104, a 0.25R adverse move is 99.5
    assert excursion_prices(100.0, 2.0, True, 2.0, 0.25) == (104.0, 99.5)


def test_excursion_prices_short_mirror():
    assert excursion_prices(100.0, 2.0, False, 2.0, 0.25) == (96.0, 100.5)


def test_excursion_prices_none_in_none_out():
    assert excursion_prices(100.0, 2.0, True, None, 0.5) == (None, 99.0)
    assert excursion_prices(100.0, 2.0, True, 1.0, None) == (102.0, None)
    assert excursion_prices(100.0, 2.0, True, None, None) == (None, None)


def test_excursion_prices_zero_r_is_the_entry_price():
    assert excursion_prices(142.1, 4.3, True, 0.0, 0.0) == (142.1, 142.1)


def test_excursion_prices_round_to_four_places():
    mfe, mae = excursion_prices(101.37, 1.234567, True, 1.3333, 0.1111)
    assert mfe == round(101.37 + 1.3333 * 1.234567, 4)
    assert mae == round(101.37 - 0.1111 * 1.234567, 4)


def test_compute_mfe_mae_keeps_its_three_key_contract():
    df = make_ohlcv([100, 108, 98, 104], spread_pct=0.0, start="2026-03-02")
    t = {"direction": "bullish", "entry": 100.0, "stop_loss": 96.0, "exit_price": 104.0,
         "opened_at": "2026-03-02T15:00:00+00:00", "closed_at": "2026-03-05T15:00:00+00:00",
         "status": "win"}
    assert set(compute_mfe_mae(t, df)) == {"mfe_r", "mae_r", "exit_efficiency"}
```

In `tests/excursion/test_compute_excursion.py`, update the three exact-dict
assertions (they now carry the price pair):

```python
# test_entry_bar_is_dropped_and_exit_bar_is_kept (line ~64): entry 100, stop 98 -> risk 2
    assert m == {"mfe_r": 2.0, "mae_r": 0.25, "exit_efficiency": 0.25, "excursion_source": "5min",
                 "mfe_price": 104.0, "mae_price": 99.5}

# test_a_trade_inside_one_bar_is_answered_from_its_anchors (line ~79)
    assert compute_excursion(loss, {"5min": _spiky_5min()}) == {
        "mfe_r": 0.0, "mae_r": 0.5, "exit_efficiency": None, "excursion_source": "5min",
        "mfe_price": 100.0, "mae_price": 99.0}

# test_daily_keeps_todays_arithmetic_without_anchors (line ~160): entry 100, stop 96 -> risk 4
    assert compute_excursion(t, {"daily": df}) == {
        "mfe_r": 2.0, "mae_r": 0.5, "exit_efficiency": 0.5, "excursion_source": "daily",
        "mfe_price": 108.0, "mae_price": 98.0}
```

and append:

```python
def test_prices_round_trip_through_the_same_stop_as_the_r_values():
    t = _trade()
    m = compute_excursion(t, {"5min": _spiky_5min()})
    risk = abs(t["entry"] - t["stop_loss"])
    assert (m["mfe_price"] - t["entry"]) / risk == pytest.approx(m["mfe_r"])
    assert (t["entry"] - m["mae_price"]) / risk == pytest.approx(m["mae_r"])


def test_a_short_trade_prices_mirror_below_and_above_the_entry():
    """Bearish, entry 100, stop 102 (risk 2). Bars 15:05..15:30 are kept: low 99.5,
    the 15:30 exit bar's high 104. The exit at 99 is an anchor (+0.5R)."""
    short = _trade(direction="bearish", stop_loss=102.0, exit_price=99.0)
    m = compute_excursion(short, {"5min": _spiky_5min()})
    assert (m["mfe_r"], m["mae_r"]) == (0.5, 2.0)
    assert (m["mfe_price"], m["mae_price"]) == (99.0, 104.0)


def test_an_unusable_trade_still_returns_none():
    assert compute_excursion(_trade(stop_loss=100.0), {"5min": _spiky_5min()}) is None
```

In `tests/analytics/test_journal.py`, append (`_same_day_loss` and
`_five_minute_day` already exist at lines ~201-210):

```python
def test_build_entry_stores_the_excursion_prices_after_the_source():
    """Same trade as the finest-source test: entry 100, stop 96 (risk 4), 5min
    MFE 0.125R and MAE 1.0R -> 100.5 and 96.0."""
    e = build_entry(_same_day_loss(), {"5min": _five_minute_day()})
    assert (e["mfe_price"], e["mae_price"]) == (100.5, 96.0)
    keys = list(e)
    assert keys.index("mfe_price") == keys.index("excursion_source") + 1
    assert keys.index("mae_price") == keys.index("mfe_price") + 1


def test_build_entry_without_frames_stores_null_prices():
    e = build_entry(_same_day_loss(), {})
    assert e["mfe_r"] is None
    assert "mfe_price" in e and "mae_price" in e
    assert e["mfe_price"] is None and e["mae_price"] is None


def test_build_entry_with_an_unusable_trade_stores_null_prices():
    """Zero risk: compute_excursion returns None, so R and prices are all null."""
    trade = _base_trade(status="loss", exit_price=100.0, stop_loss=100.0,
                        opened_at="2026-03-02T15:02:00+00:00", closed_at="2026-03-02T15:31:00+00:00")
    e = build_entry(trade, {"5min": _five_minute_day()})
    assert (e["mfe_r"], e["mfe_price"], e["mae_price"]) == (None, None, None)
```

In `tests/excursion/test_excursion_upgrade.py`, append:

```python
def test_the_upgrade_rewrites_the_excursion_prices_with_the_r_values(tmp_path, book):
    """Trade entry 100, stop 96 (risk 4); the 5min pass measures 0.125R / 1.0R,
    so the stale daily prices are replaced by 100.5 and 96.0."""
    JournalStore().add(_entry(mfe_price=104.96, mae_price=95.6))
    book["u1"] = _trade()
    _archive(tmp_path, "5min")
    upgrade_excursions(None, base_dir=str(tmp_path))
    stored = JournalStore().get("u1")
    assert (stored["mfe_r"], stored["mae_r"]) == (0.125, 1.0)
    assert (stored["mfe_price"], stored["mae_price"]) == (100.5, 96.0)
    assert stored["note"] == "partner note"


def test_changes_rewrites_exactly_eight_keys():
    m = {"mfe_r": 1.0, "mae_r": 0.5, "exit_efficiency": 0.2, "excursion_source": "5min",
         "mfe_price": 104.0, "mae_price": 98.0}
    changes = eu._changes(_entry(), _trade(), m)
    assert set(changes) == {"mfe_r", "mae_r", "mfe_price", "mae_price", "exit_efficiency",
                            "excursion_source", "tags", "auto_lesson"}
    assert (changes["mfe_price"], changes["mae_price"]) == (104.0, 98.0)
```

- [ ] **Step 3: Run the tests to verify they fail**

The journal and upgrade tests use `JournalStore`, which reaches Postgres — run `/replicate-prod-db` first if no sibling task has this session.

```bash
python scripts/dev/testrun.py file tests/analytics/test_mfe_mae.py
python scripts/dev/testrun.py file tests/excursion/test_compute_excursion.py
python scripts/dev/testrun.py file tests/analytics/test_journal.py
python scripts/dev/testrun.py file tests/excursion/test_excursion_upgrade.py
```

Expected: FAIL — `ImportError: cannot import name 'excursion_prices'`; the three
exact-dict assertions fail on the missing `mfe_price`/`mae_price` keys;
`KeyError: 'mfe_price'` in the journal and upgrade tests.

- [ ] **Step 4: Implement the price pair in `mfe_mae.py`**

Append to the module docstring (before the `Pure functions, no I/O …` paragraph):

```text
v255 (D2): every result also carries `mfe_price`/`mae_price`, the prices the
rounded R values stand for, on the same entry and risk (`_Inputs`). The chart
draws its MFE/MAE boxes from them, so a box is never re-scaled in the browser.
```

Add the public function directly above `_result`:

```python
def excursion_prices(entry: float, risk: float, is_bull: bool,
                     mfe_r: float | None, mae_r: float | None) -> tuple[float | None, float | None]:
    """(mfe_price, mae_price) for excursion R values measured on `entry`/`risk`.

    MFE is in the trade's favour (above a long's entry, below a short's), MAE
    against it; `mae_r` is a non-negative magnitude. Rounded to 4dp; a None R
    gives a None price. Revision v255_001 mirrors this arithmetic in SQL."""
    sign = 1.0 if is_bull else -1.0
    mfe_price = None if mfe_r is None else round(entry + sign * mfe_r * risk, 4)
    mae_price = None if mae_r is None else round(entry - sign * mae_r * risk, 4)
    return mfe_price, mae_price
```

Replace `_result`:

```python
def _result(mfe_r: float, mae_r: float, trade: dict, source: str, inputs: _Inputs) -> dict:
    r_real = r_multiple(trade)
    exit_efficiency = None
    if r_real is not None and mfe_r > 0:
        exit_efficiency = max(-5.0, min(1.0, r_real / mfe_r))
    mfe_r, mae_r = round(mfe_r, 4), round(mae_r, 4)
    mfe_price, mae_price = excursion_prices(inputs.entry, inputs.risk, inputs.is_bull, mfe_r, mae_r)
    return {"mfe_r": mfe_r, "mae_r": mae_r,
            "exit_efficiency": round(exit_efficiency, 4) if exit_efficiency is not None else None,
            "excursion_source": source, "mfe_price": mfe_price, "mae_price": mae_price}
```

In `compute_excursion`, the last line of the loop body becomes:

```python
        return _result(mfe_r, mae_r, trade, name, inputs)
```

`exit_efficiency` is still computed from the unrounded `mfe_r` (unchanged
behaviour); only the prices read the rounded values. `compute_mfe_mae` is not
touched.

- [ ] **Step 5: Write the prices into the journal doc (`journal.py`)**

In `build_entry`, after `exit_efficiency = m["exit_efficiency"] if m else None`:

```python
    mfe_price, mae_price = (m["mfe_price"], m["mae_price"]) if m else (None, None)
```

and in the returned dict, directly after the `"excursion_source": …` line:

```python
        "mfe_price": mfe_price,   # v255 D2: the box edges the trade chart draws
        "mae_price": mae_price,
```

(`build_entry` goes from complexity 10 to 11.)

- [ ] **Step 6: Rewrite the prices on upgrade (`excursion_upgrade.py`)**

In the module docstring, replace `rewrites six fields (mfe_r,
mae_r, exit_efficiency, excursion_source, tags, auto_lesson)` with
`rewrites eight fields (mfe_r, mae_r, mfe_price, mae_price, exit_efficiency,
excursion_source, tags, auto_lesson; the prices since v255)`. Then:

```python
def _changes(entry: dict, trade: dict, m: dict) -> dict:
    return {"mfe_r": m["mfe_r"], "mae_r": m["mae_r"],
            "mfe_price": m["mfe_price"], "mae_price": m["mae_price"],
            "exit_efficiency": m["exit_efficiency"],
            "excursion_source": m["excursion_source"], "tags": tags_for(trade, m),
            "auto_lesson": _auto_lesson(entry.get("outcome"), m["mfe_r"], m["mae_r"],
                                        m["exit_efficiency"], entry.get("r_realized"))}
```

- [ ] **Step 7: Run the tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/analytics/test_mfe_mae.py
python scripts/dev/testrun.py file tests/excursion/test_compute_excursion.py
python scripts/dev/testrun.py file tests/analytics/test_journal.py
python scripts/dev/testrun.py file tests/excursion/test_excursion_upgrade.py
python scripts/dev/complexity_gate.py
```

Expected: all PASS; the complexity gate reports no function at or above 15
(`build_entry` 11, `_result` 3, `excursion_prices` 3). Then run
`python scripts/dev/testrun.py changed --dry-run` and run, one file at a time,
any other test file it lists that compares a whole `compute_excursion` result
or a whole journal doc.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/analytics/mfe_mae.py tests/analytics/test_mfe_mae.py tests/excursion/test_compute_excursion.py
git commit -m "feat(v255): mfe_mae serves mfe_price/mae_price from the same entry and risk as the R values"
git add swingbot/core/analytics/journal.py swingbot/core/analytics/excursion_upgrade.py tests/analytics/test_journal.py tests/excursion/test_excursion_upgrade.py
git commit -m "feat(v255): journal rows store excursion prices; the upgrade pass rewrites them"
git add docs/superpowers/specs/2026-11-26-v255-chart-visualizations-design.md
git commit -m "docs(v255): record dependency markers and the gross-of-fees finding"
```

### Task V255-2: Backfill revision `v255_001` for `mfe_price`/`mae_price`

**Model:** opus — a one-off data rewrite of every stored journal row in production; the SQL must mirror V255-1's arithmetic exactly, never overwrite a newer value, and stay rollback-safe.

**Files:**
- Create: `swingbot/core/db/migrations/versions/v255_001_excursion_prices.py`
- Create: `tests/db/test_v255_excursion_prices_migration.py` (joins suite `db` through the existing `tests/db/` entry; no `suites.toml` change)

**Interfaces:**
- Consumes: V255-1's journal doc keys `mfe_price`/`mae_price` and its rule `excursion_prices(entry, risk, is_bull, mfe_r, mae_r)` (bull `entry + mfe_r*risk`, `entry − mae_r*risk`; bear mirrored; 4dp); `trades` columns `trade_id`, `direction`, `entry`, `stop_loss` (schema.py:70); `journal_entries.doc` (schema.py:130).
- Produces:
  - revision `v255_001`; `down_revision` = the output of `python -m alembic heads` at implementation time (`v239_001` when planned).
  - `backfill(conn) -> tuple[int, int]` — `(priced rows, nulled rows)`.
  - `ROLLBACK_SAFE: str` naming `mfe_price`/`mae_price`.
  - `downgrade()` — no-op by design.

Partner ruling (Handoff 1): every stored journal row ends with both keys
present — prices where computable, explicit JSON null otherwise — so no reader
upcasts on read (`docs/claude/schema-evolution.md`). Template:
`v228_001_excursion_source.py` and `tests/db/test_v228_excursion_source_migration.py`.

The two statements, in order:

1. **Priced.** A row with neither key, whose `mfe_r` or `mae_r` is a JSON
   number, joined by `trade_id` to a trade with non-null `entry`, `stop_loss`
   and `entry <> stop_loss`: each price = `round(entry ± sign × R × |entry − stop_loss|, 4)`,
   `sign` = +1 when `direction = 'bullish'`, −1 otherwise (the `mfe_mae._inputs`
   rule); a key whose R is not a number gets JSON null.
2. **Nulled.** Every row still missing either key gets the missing key(s) as
   JSON null (`jsonb_build_object(...) || doc`, so a key already present wins).

A row that already carries `mfe_price` (written by V255-1 code before the
revision ran, or by the upgrade pass) is never touched by statement 1.

- [ ] **Step 1: Read the head**

```bash
python -m alembic heads
```

Expected: one head. Use it as `down_revision` below and as `PREVIOUS_HEAD` in
the test (it was `v239_001` when planned; v252–v254 add no revision). Two heads:
stop and report `BLOCKED: alembic has two heads`.

- [ ] **Step 2: Write the failing test**

Create `tests/db/test_v255_excursion_prices_migration.py`:

```python
"""v255_001: backfill journal_entries.doc.mfe_price / mae_price once, from the
stored excursion R and the trade's entry and stop (the basis mfe_mae used).
Every row ends with both keys present; the downgrade is a deliberate no-op."""
from __future__ import annotations

import importlib.util
import logging
import pathlib
import sys

import pytest
import sqlalchemy as sa
from alembic.command import downgrade, upgrade
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

from swingbot.core.analytics.mfe_mae import excursion_prices
from swingbot.core.db.repositories.journal import JournalRepository
from swingbot.core.db.repositories.trades import TradeRepository
from swingbot.core.tracking.performance import _db_record

REPO = pathlib.Path(__file__).resolve().parents[2]
REVISION_FILE = (REPO / "swingbot" / "core" / "db" / "migrations" / "versions"
                 / "v255_001_excursion_prices.py")
PREVIOUS_HEAD = "v239_001"   # `python -m alembic heads` when V255-2 ran

sys.path.insert(0, str(REPO / "scripts" / "ops"))
import rollback_migrations as rm  # noqa: E402


def _load_revision():
    spec = importlib.util.spec_from_file_location("v255_001_excursion_prices", REVISION_FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MIG = _load_revision()


@pytest.fixture
def book(db_conn):
    db_conn.execute(sa.text("DELETE FROM journal_entries"))   # rolled back with the fixture
    db_conn.execute(sa.text("DELETE FROM trades"))
    return db_conn


def _trade(conn, trade_id, *, direction="bullish", entry=100.0, stop_loss=96.0):
    record = {"id": trade_id, "ticker": "AAPL", "strategy": "RSI", "horizon_key": "2w",
              "direction": direction, "status": "loss",
              "opened_at": "2026-10-14T14:00:00+00:00", "closed_at": "2026-10-14T15:00:00+00:00",
              "entry": entry, "stop_loss": stop_loss, "exit_price": stop_loss}
    TradeRepository().insert(_db_record(record), conn=conn)


def _entry(conn, trade_id, **doc):
    record = {"trade_id": trade_id, "strategy": "RSI", "outcome": "loss",
              "closed_at": "2026-10-14T15:00:00+00:00",
              "created_at": "2026-10-14T15:00:01+00:00",
              "mfe_r": 1.25, "mae_r": 0.5, "exit_efficiency": -0.8,
              "excursion_source": "daily", "tags": [], "note": "", "holding_days": 0.04}
    record.update(doc)
    JournalRepository().upsert(record, conn=conn)


def _row(conn, trade_id):
    return JournalRepository().get(trade_id, conn=conn)


def test_a_long_row_is_priced_from_entry_and_stop(book):
    _trade(book, "L1")                       # entry 100, stop 96: risk 4
    _entry(book, "L1")                       # 1.25R / 0.5R
    assert MIG.backfill(book) == (1, 0)
    row = _row(book, "L1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, 98.0)


def test_a_short_row_is_priced_as_the_mirror(book):
    _trade(book, "S1", direction="bearish", entry=100.0, stop_loss=104.0)
    _entry(book, "S1")
    MIG.backfill(book)
    row = _row(book, "S1")
    assert (row["mfe_price"], row["mae_price"]) == (95.0, 102.0)


def test_the_sql_matches_excursion_prices_on_an_untidy_trade(book):
    _trade(book, "U1", entry=142.37, stop_loss=137.81)
    _entry(book, "U1", mfe_r=1.4123, mae_r=0.3071)
    MIG.backfill(book)
    row = _row(book, "U1")
    want = excursion_prices(142.37, abs(142.37 - 137.81), True, 1.4123, 0.3071)
    assert row["mfe_price"] == pytest.approx(want[0], abs=1e-4)
    assert row["mae_price"] == pytest.approx(want[1], abs=1e-4)


def test_a_zero_r_is_priced_at_the_entry(book):
    _trade(book, "Z1")
    _entry(book, "Z1", mfe_r=0.0, mae_r=0.0)
    MIG.backfill(book)
    row = _row(book, "Z1")
    assert (row["mfe_price"], row["mae_price"]) == (100.0, 100.0)


def test_null_r_gives_explicit_null_prices(book):
    _trade(book, "N1")
    _entry(book, "N1", mfe_r=None, mae_r=None, exit_efficiency=None, excursion_source=None)
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "N1")
    assert "mfe_price" in row and "mae_price" in row
    assert row["mfe_price"] is None and row["mae_price"] is None


def test_one_null_r_prices_the_other_side_only(book):
    _trade(book, "H1")
    _entry(book, "H1", mae_r=None)
    assert MIG.backfill(book) == (1, 0)
    row = _row(book, "H1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, None)


@pytest.mark.parametrize("entry,stop", [(None, 96.0), (100.0, None), (100.0, 100.0)])
def test_an_unpriceable_trade_gives_null_prices(book, entry, stop):
    _trade(book, "X1", entry=entry, stop_loss=stop)
    _entry(book, "X1")
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "X1")
    assert row["mfe_price"] is None and row["mae_price"] is None


def test_a_row_without_its_trade_gives_null_prices(book):
    _entry(book, "ORPHAN")
    assert MIG.backfill(book) == (0, 1)
    assert _row(book, "ORPHAN")["mfe_price"] is None


def test_a_row_written_by_v255_code_is_left_alone(book):
    _trade(book, "W1")
    _entry(book, "W1", mfe_r=0.125, mae_r=1.0, excursion_source="5min",
           mfe_price=100.5, mae_price=96.0)
    assert MIG.backfill(book) == (0, 0)
    row = _row(book, "W1")
    assert (row["mfe_price"], row["mae_price"]) == (100.5, 96.0)


def test_a_half_written_row_keeps_its_value_and_gains_the_missing_key(book):
    _trade(book, "P1")
    _entry(book, "P1", mfe_price=105.0)
    assert MIG.backfill(book) == (0, 1)
    row = _row(book, "P1")
    assert (row["mfe_price"], row["mae_price"]) == (105.0, None)


def test_the_backfill_touches_no_other_field(book):
    _trade(book, "L1")
    _entry(book, "L1", note="Should have trailed further.", tags=["near_miss_tp"])
    before = _row(book, "L1")
    MIG.backfill(book)
    after = _row(book, "L1")
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    assert changed <= {"mfe_price", "mae_price", "updated_at"}
    assert after["note"] == "Should have trailed further." and after["tags"] == ["near_miss_tp"]


def test_the_backfill_is_idempotent_and_an_empty_journal_is_fine(book):
    assert MIG.backfill(book) == (0, 0)
    _trade(book, "L1")
    _entry(book, "L1")
    _entry(book, "N1", mfe_r=None, mae_r=None)
    assert MIG.backfill(book) == (1, 1)
    assert MIG.backfill(book) == (0, 0)


def test_upgrade_logs_the_counts_and_downgrade_leaves_the_prices(book, caplog):
    _trade(book, "L1")
    _entry(book, "L1")
    _entry(book, "N1", mfe_r=None, mae_r=None)
    with Operations.context(MigrationContext.configure(book)):
        with caplog.at_level(logging.INFO, logger="alembic.runtime.migration"):
            MIG.upgrade()
        MIG.downgrade()
    assert _row(book, "L1")["mfe_price"] == 105.0
    assert "v255_001: priced 1 journal row(s), nulled 1" in caplog.text


def test_the_revision_is_rollback_safe_by_its_stated_reason():
    verdict = rm.scan_upgrade(REVISION_FILE.read_text(encoding="utf-8"),
                              revision="v255_001", path=str(REVISION_FILE))
    assert verdict.safe is True
    assert verdict.override is not None and "mfe_price" in verdict.override
    assert "reviewed" not in verdict.override.lower()


def test_v255_001_sits_on_the_previous_head_and_keeps_one_head():
    scripts = ScriptDirectory.from_config(Config(str(REPO / "alembic.ini")))
    assert MIG.revision == "v255_001"
    assert scripts.get_revision("v255_001").down_revision == PREVIOUS_HEAD
    heads = scripts.get_heads()
    assert len(heads) == 1
    assert "v255_001" in {r.revision for r in scripts.iterate_revisions(heads[0], "base")}


def test_the_revision_runs_up_down_and_up_again(db_engine_empty):
    cfg = Config(str(REPO / "alembic.ini"))
    with db_engine_empty.begin() as connection:
        cfg.attributes["connection"] = connection
        upgrade(cfg, "head")
        downgrade(cfg, MIG.down_revision)
        upgrade(cfg, "head")
```

`_db_record` (performance.py:699) maps `id`→`trade_id` and `horizon_key`→`horizon`.

- [ ] **Step 3: Run the test to verify it fails**

Run `/replicate-prod-db` first (Postgres, shared `swing-db` container), then:

```bash
python scripts/dev/testrun.py file tests/db/test_v255_excursion_prices_migration.py
```

Expected: FAIL at collection — `FileNotFoundError` for
`v255_001_excursion_prices.py`.

- [ ] **Step 4: Write the revision**

Create `swingbot/core/db/migrations/versions/v255_001_excursion_prices.py`
(replace `v239_001` in `down_revision` and `Revises:` if Step 1 printed another head):

```python
"""journal_entries.doc.mfe_price / mae_price: backfill once from the stored excursion R

v255 V255-2 (partner ruling 2026-11-29). From v255, mfe_mae.excursion_prices
writes `mfe_price`/`mae_price` beside `mfe_r`/`mae_r` on every new journal
entry and the excursion upgrade pass rewrites them. This revision gives every
older row both keys once, so the trade chart can draw MFE/MAE boxes for
closed trades from before v255 and no reader treats a missing key as anything
(docs/claude/schema-evolution.md: no read-time upcasting).

Priced: a row with neither key whose `mfe_r` or `mae_r` is a JSON number,
joined by trade_id to a trade with an entry and a stop at a non-zero distance.
price = round(entry +/- R x |entry - stop_loss|, 4), + for MFE on a long and
- for MAE on a long, mirrored for anything not `bullish` -- the same entry,
stop and direction rule mfe_mae._inputs measured the R on, and the same
arithmetic as mfe_mae.excursion_prices. A key whose R is not a number gets
JSON null.

Nulled: every row still missing either key gets it as JSON null (no stored R,
no trade, no entry or stop, zero risk). A key already present always wins.

Rows that already carry `mfe_price` (written by v255 code before this ran)
are never re-priced.

The downgrade is a no-op: stripping the keys would also strip the prices v255
code writes after this revision. Older code keeps unknown doc fields
(ROLLBACK_SAFE below).

Revision ID: v255_001
Revises: v239_001
"""
from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

revision = "v255_001"
down_revision = "v239_001"   # = python -m alembic heads on the branch at implementation time
branch_labels = None
depends_on = None

ROLLBACK_SAFE = (
    "older code never reads the journal doc fields mfe_price and mae_price and "
    "keeps unknown doc fields on read and patch (v116 unknown-field round-trip); "
    "the one loss is that older code re-journaling or upgrading an entry leaves "
    "stale prices beside new R values until v255 code rewrites them"
)

log = logging.getLogger("alembic.runtime.migration")

_SIGN = "(CASE WHEN t.direction = 'bullish' THEN 1 ELSE -1 END)"
_RISK = "abs(t.entry - t.stop_loss)::numeric"


def _price(r_key: str, op_sign: str) -> str:
    """SQL for one price: entry <op> sign x R x risk, null when R is not a number."""
    return (f"CASE WHEN jsonb_typeof(j.doc->'{r_key}') = 'number' "
            f"THEN round(t.entry::numeric {op_sign} {_SIGN} * (j.doc->>'{r_key}')::numeric * {_RISK}, 4) "
            f"END")


_PRICE = sa.text(
    "UPDATE journal_entries AS j "
    "SET doc = j.doc || jsonb_build_object("
    f"'mfe_price', {_price('mfe_r', '+')}, "
    f"'mae_price', {_price('mae_r', '-')}) "
    "FROM trades AS t "
    "WHERE t.trade_id = j.trade_id "
    "AND j.doc->'mfe_price' IS NULL AND j.doc->'mae_price' IS NULL "
    "AND t.entry IS NOT NULL AND t.stop_loss IS NOT NULL AND t.entry <> t.stop_loss "
    "AND (jsonb_typeof(j.doc->'mfe_r') = 'number' OR jsonb_typeof(j.doc->'mae_r') = 'number')")

_NULL = sa.text(
    "UPDATE journal_entries "
    "SET doc = jsonb_build_object('mfe_price', NULL::text, 'mae_price', NULL::text) || doc "
    "WHERE doc->'mfe_price' IS NULL OR doc->'mae_price' IS NULL")


def backfill(conn) -> tuple[int, int]:
    """Price every priceable row, then null the rest; (priced, nulled) row counts."""
    priced = conn.execute(_PRICE).rowcount
    nulled = conn.execute(_NULL).rowcount
    return priced, nulled


def upgrade() -> None:
    priced, nulled = backfill(op.get_bind())
    log.info("v255_001: priced %d journal row(s), nulled %d", priced, nulled)


def downgrade() -> None:
    """No-op by design: see the module docstring and ROLLBACK_SAFE."""
```

Notes for the implementer:
- `jsonb_build_object('k', NULL::text)` stores JSON `null`; `doc->'k' IS NULL`
  is true only for a **missing** key (a stored JSON null is the jsonb value
  `'null'`, not SQL NULL), so statement 2 skips rows already nulled and the
  revision is idempotent.
- `round(numeric, 4)` rounds half away from zero, Python's `round` half to
  even; on a float price the two differ only on an exact 4dp tie, which is why
  the untidy-trade test compares with `abs=1e-4`.
- `::numeric` casts are safe inside `sa.text` (SQLAlchemy does not read `::x`
  as a bind parameter).

- [ ] **Step 5: Run the test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/db/test_v255_excursion_prices_migration.py
python scripts/dev/testrun.py file tests/scripts/test_rollback_migrations.py
python scripts/dev/testrun.py file tests/db/test_v239_market_regime_schema.py
python scripts/dev/complexity_gate.py
```

Expected: all PASS (`test_head_matches_alembic` sees `v255_001`; the v239 test
still finds `v239_001` below the single head). No function at or above 15.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/db/migrations/versions/v255_001_excursion_prices.py tests/db/test_v255_excursion_prices_migration.py
git commit -m "feat(v255): revision v255_001 backfills journal mfe_price/mae_price once"
```

# Phase 2 — Analytics endpoints

### Task V255-3: `/analytics/r-histogram` and `/analytics/daily-r` — the two bodies

**Model:** sonnet — two read-only bodies over the existing `BookScope` selection, copying `equity_curve_body`'s loop; every edge case is listed.

Split from the ledger row V255-3 at 20 KB: this task writes the bodies in
`page_bodies.py`; V255-3b adds the routes and the access contract rows.

**Files:**
- Modify: `swingbot/core/analytics/page_bodies.py` (imports, constants, helpers, `r_histogram_body`, `daily_r_body`)
- Create: `tests/analytics/test_page_bodies_r_views.py` (suite `analytics`)

**Interfaces:**
- Consumes: `scope.BookScope` (default `ledger="main"`), `scope.closed_only`, `scope.select`, `scope.echo(scope, n) -> {"scope": {...}, "n": n}`; `metrics.r_multiple(trade) -> float | None`; `pnl_calendar.day_of(closed_at) -> str | None` (UTC string slice); `page_bodies._all_trades(tl)`.
- Produces (V255-4 mirrors these payloads in `models.ts`):
  - `R_BIN_WIDTH = 0.5`, `R_BIN_LO = -2.0`, `R_BIN_HI = 4.0`.
  - `r_histogram_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict` → `{"bins": [{"lo": float | None, "hi": float | None, "n": int}], "mean_r": float | None, "median_r": float | None, "mean_r_ex_top": float | None, "skipped_n": int, "as_of": str | None, "scope": {...}, "n": int}`. 14 bins whenever `n > 0` (open `(None, -2.0)`, twelve half-open `[lo, hi)` of 0.5R, open `(4.0, None)`); `[]` when `n == 0`. `n` = scoped closed trades with a computable R, so bins sum to `n`; `skipped_n` = scoped closed trades without one. `mean_r_ex_top` drops exactly one occurrence of the largest R; None when `n < 2`. Figures rounded 4dp. `as_of` = latest close day among counted trades.
  - `daily_r_body(scope: BookScope, *, all_raw: list[dict] | None = None) -> dict` → `{"days": [{"date": "YYYY-MM-DD", "r": float, "n": int, "trades": [{"trade_id": str, "ticker": str, "strategy": str, "r": float}]}], "closing_days": int, "skipped_n": int, "as_of": str | None, "scope": {...}, "n": int}`. Days ascending by `day_of(closed_at)`; trades within a day by `closed_at`; `n` = sum of day `n`; a trade without a computable R or a close day is in `skipped_n`.
  - Consumed by V255-3b: `page_bodies.r_histogram_body`, `page_bodies.daily_r_body`.

Decisions this task implements (Handoff 10, 11): the population is `TradeLog`
closed trades through `select(closed_only(...), scope)`, R from
`metrics.r_multiple` (the same value as the journal's `r_realized`); **no
`to_account_currency`** (R only, so no FX fetch); no snapshot route, no
`default_view_body`; the `(scope, *, all_raw=None)` signature matches v250's
view registry, so registering them there later is a one-line follow-up, not
v255 work. `TradeLog()` is constructed only when `all_raw` is None, so the body
tests need no database. `pnl_calendar.day_summary` is **not** reused (it is
leg-level and month-scoped).

- [ ] **Step 1: Write the failing body tests**

Create `tests/analytics/test_page_bodies_r_views.py`:

```python
"""v255 §3: the R distribution and daily-R bodies, fed `all_raw` (no database)."""
from __future__ import annotations

import statistics

import pytest

from swingbot.core.analytics import metrics
from swingbot.core.analytics.journal import build_entry
from swingbot.core.analytics.page_bodies import (
    R_BIN_HI, R_BIN_LO, R_BIN_WIDTH, daily_r_body, r_histogram_body,
)
from swingbot.core.analytics.scope import BookScope


def _t(i, r, *, day="2026-04-01", hour=16, ledger="main", strategy="RSI",
       direction="bullish", horizon="1m", status=None):
    """Closed trade, entry 100, risk 5, whose metrics.r_multiple is exactly `r`;
    r=None builds a zero-risk trade (R not computable)."""
    entry, sign = 100.0, 1.0 if direction == "bullish" else -1.0
    stop = entry if r is None else entry - sign * 5.0
    exit_price = entry if r is None else entry + sign * r * 5.0
    return {"id": f"t{i}", "ticker": f"T{i}", "strategy": strategy, "horizon_key": horizon,
            "direction": direction, "status": status or ("win" if (r or 0) > 0 else "loss"),
            "entry": entry, "stop_loss": stop, "exit_price": exit_price, "legs": [],
            "opened_at": f"{day}T14:00:00+00:00", "closed_at": f"{day}T{hour:02d}:00:00+00:00",
            "ledger": ledger}


def _book(rs, **kw):
    return [_t(i, r, **kw) for i, r in enumerate(rs)]


def _hist(trades, **scope):
    return r_histogram_body(BookScope(**scope), all_raw=trades)


def _daily(trades, **scope):
    return daily_r_body(BookScope(**scope), all_raw=trades)


def test_bin_constants():
    assert (R_BIN_WIDTH, R_BIN_LO, R_BIN_HI) == (0.5, -2.0, 4.0)


def test_fourteen_bins_with_open_ends_that_sum_to_n():
    body = _hist(_book([-3.0, -1.0, 0.25, 1.0, 2.0, 5.5]))
    bins = body["bins"]
    assert len(bins) == 14
    assert (bins[0]["lo"], bins[0]["hi"]) == (None, -2.0)
    assert (bins[1]["lo"], bins[1]["hi"]) == (-2.0, -1.5)
    assert (bins[12]["lo"], bins[12]["hi"]) == (3.5, 4.0)
    assert (bins[13]["lo"], bins[13]["hi"]) == (4.0, None)
    assert sum(b["n"] for b in bins) == body["n"] == 6
    assert bins[0]["n"] == 1 and bins[13]["n"] == 1


@pytest.mark.parametrize("r,index", [(-2.01, 0), (-2.0, 1), (-1.5, 2), (-0.01, 4), (0.0, 5),
                                     (0.49, 5), (0.5, 6), (3.99, 12), (4.0, 13), (9.0, 13)])
def test_bins_are_half_open_lo_inclusive(r, index):
    bins = _hist(_book([r]))["bins"]
    assert [i for i, b in enumerate(bins) if b["n"]] == [index]


def test_mean_median_and_the_mean_without_the_top_trade():
    body = _hist(_book([3.0, -1.0, -1.0, 0.5, 2.0]))
    assert body["mean_r"] == pytest.approx(0.7)
    assert body["median_r"] == pytest.approx(0.5)
    assert body["mean_r_ex_top"] == pytest.approx(0.125)     # 3.0 dropped: 0.5 / 4


def test_the_ex_top_mean_drops_exactly_one_of_two_tied_best_trades():
    assert _hist(_book([2.0, 2.0, -1.0]))["mean_r_ex_top"] == pytest.approx(0.5)


def test_one_trade_has_no_ex_top_mean():
    body = _hist(_book([1.5]))
    assert (body["mean_r"], body["median_r"], body["mean_r_ex_top"]) == (1.5, 1.5, None)


def test_an_empty_scope_is_an_answer_not_an_error():
    body = _hist([])
    assert body["bins"] == [] and body["n"] == 0 and body["skipped_n"] == 0
    assert (body["mean_r"], body["median_r"], body["mean_r_ex_top"], body["as_of"]) == (None,) * 4
    assert body["scope"]["ledger"] == "main"


def test_trades_without_a_computable_r_are_skipped_and_counted():
    body = _hist(_book([1.0, None, -1.0]))
    assert body["n"] == 2 and body["skipped_n"] == 1
    assert sum(b["n"] for b in body["bins"]) == 2


def test_open_trades_are_not_in_the_distribution():
    trades = _book([1.0]) + [_t(9, 2.0, status="open")]
    assert _hist(trades)["n"] == 1


def test_the_default_ledger_is_main_and_both_adds_weak():
    trades = _book([1.0]) + [_t(9, -1.0, ledger="weak")]
    assert _hist(trades)["n"] == 1
    assert _hist(trades, ledger="weak")["n"] == 1
    assert _hist(trades, ledger="both")["n"] == 2


def test_scope_filters_reach_the_distribution():
    trades = [_t(0, 1.0, strategy="RSI"), _t(1, -1.0, strategy="Fibonacci"),
              _t(2, 2.0, direction="bearish", day="2026-05-02")]
    assert _hist(trades, strategy="Fibonacci")["n"] == 1
    assert _hist(trades, direction="bearish")["mean_r"] == pytest.approx(2.0)
    assert _hist(trades, start="2026-05-01", end="2026-05-31")["n"] == 1


def test_mean_and_median_match_the_journal_r_realized():
    trades = _book([1.25, -1.0, 0.4, 2.6])
    realized = [build_entry(t, None)["r_realized"] for t in trades]
    body = _hist(trades)
    assert body["mean_r"] == pytest.approx(round(statistics.mean(realized), 4))
    assert body["median_r"] == pytest.approx(round(statistics.median(realized), 4))
    assert realized == [metrics.r_multiple(t) for t in trades]


def test_as_of_is_the_latest_counted_close_day():
    trades = [_t(0, 1.0, day="2026-04-01"), _t(1, -1.0, day="2026-04-03"), _t(2, None, day="2026-04-09")]
    assert _hist(trades)["as_of"] == "2026-04-03"


def test_daily_r_sums_each_close_day_in_date_order():
    trades = [_t(0, 2.0, day="2026-04-02", hour=15), _t(1, -1.0, day="2026-04-01"),
              _t(2, 0.5, day="2026-04-02", hour=19)]
    body = _daily(trades)
    assert [d["date"] for d in body["days"]] == ["2026-04-01", "2026-04-02"]
    day2 = body["days"][1]
    assert (day2["r"], day2["n"]) == (2.5, 2)
    assert [t["trade_id"] for t in day2["trades"]] == ["t0", "t2"]
    assert day2["trades"][0] == {"trade_id": "t0", "ticker": "T0", "strategy": "RSI", "r": 2.0}
    assert body["closing_days"] == 2 and body["n"] == 3 and body["as_of"] == "2026-04-02"
    assert sum(d["n"] for d in body["days"]) == body["n"]


def test_daily_r_buckets_by_the_utc_close_date_string():
    late = _t(0, 1.0, day="2026-04-01", hour=23)        # 01:00 next day in Berlin
    assert [d["date"] for d in _daily([late])["days"]] == ["2026-04-01"]


def test_daily_r_skips_uncomputable_r_and_honours_scope():
    trades = [_t(0, 1.0), _t(1, None), _t(2, -1.0, ledger="weak"), _t(3, 0.5, strategy="Fibonacci")]
    body = _daily(trades)
    assert body["n"] == 2 and body["skipped_n"] == 1 and body["days"][0]["r"] == 1.5
    assert _daily(trades, ledger="both")["n"] == 3
    assert _daily(trades, strategy="Fibonacci")["days"][0]["n"] == 1


def test_daily_r_empty_scope():
    body = _daily([])
    assert body["days"] == [] and body["closing_days"] == 0 and body["n"] == 0
    assert body["as_of"] is None and body["skipped_n"] == 0
```

- [ ] **Step 2: Run it to verify it fails**

```bash
python scripts/dev/testrun.py file tests/analytics/test_page_bodies_r_views.py
```

Expected: FAIL — `ImportError: cannot import name 'R_BIN_HI' from 'swingbot.core.analytics.page_bodies'`.

- [ ] **Step 3: Implement the bodies in `page_bodies.py`**

Add `import math` and `import statistics` beside `import datetime as dt`, and
`from swingbot.core.analytics.pnl_calendar import day_of` beside the other
`swingbot` imports (pnl_calendar imports only `metrics` and `performance`, no
cycle), and widen the existing performance import to
`from swingbot.core.tracking.performance import TradeLog, closed_pnl_pct, primary_strategy_label`
(the day panel shows the display label the scope bar's strategy filter matches;
it falls back to `t["strategy"]` when a trade has no sources). Append at the end of the module:

```python
#: v255 §2.2: the R distribution's grid. Values below R_BIN_LO and at or above
#: R_BIN_HI fall in the two open bins; inner bins are [lo, hi).
R_BIN_WIDTH = 0.5
R_BIN_LO = -2.0
R_BIN_HI = 4.0


def _scoped_r(scope, all_raw: list[dict] | None) -> tuple[list[dict], list[tuple[dict, float]]]:
    """(scoped closed trades, [(trade, R)] for those with a computable R).

    R only, so no account-currency conversion and no FX fetch (v255 Handoff 10)."""
    from swingbot.core.analytics import metrics as m
    from swingbot.core.analytics.scope import closed_only, select

    rows = _all_trades(TradeLog()) if all_raw is None else all_raw
    scoped = select(closed_only(rows), scope)
    pairs = [(t, r) for t in scoped if (r := m.r_multiple(t)) is not None]
    return scoped, pairs


def _bin_edges() -> list[tuple[float | None, float | None]]:
    steps = round((R_BIN_HI - R_BIN_LO) / R_BIN_WIDTH)
    inner = [(round(R_BIN_LO + i * R_BIN_WIDTH, 2), round(R_BIN_LO + (i + 1) * R_BIN_WIDTH, 2))
             for i in range(steps)]
    return [(None, R_BIN_LO), *inner, (R_BIN_HI, None)]


def _bin_index(r: float, inner_n: int) -> int:
    if r < R_BIN_LO:
        return 0
    if r >= R_BIN_HI:
        return inner_n + 1
    return 1 + min(inner_n - 1, math.floor((r - R_BIN_LO) / R_BIN_WIDTH))


def r_bins(rs: list[float]) -> list[dict]:
    """Counts on the fixed grid; [] for no values (an empty answer, not zeros)."""
    if not rs:
        return []
    edges = _bin_edges()
    counts = [0] * len(edges)
    for r in rs:
        counts[_bin_index(r, len(edges) - 2)] += 1
    return [{"lo": lo, "hi": hi, "n": n} for (lo, hi), n in zip(edges, counts)]


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _r_stats(rs: list[float]) -> dict:
    """Mean, median and the mean without the single best trade (one occurrence)."""
    return {"mean_r": _mean(rs),
            "median_r": round(statistics.median(rs), 4) if rs else None,
            "mean_r_ex_top": _mean(sorted(rs)[:-1])}


def _last_close_day(trades: list[dict]) -> str | None:
    days = [d for t in trades if (d := day_of(t.get("closed_at")))]
    return max(days) if days else None


def r_histogram_body(scope, *, all_raw: list[dict] | None = None) -> dict:
    """v255 §2.2/§3: closed trades' R on 0.5R bins with open ends, plus mean,
    median and the mean without the top trade.

    `n` is the count of trades with a computable R (the bins sum to it), not
    the scoped count; trades whose R is not computable are left out and
    counted in `skipped_n`, never folded in as 0R."""
    from swingbot.core.analytics.scope import echo

    scoped, pairs = _scoped_r(scope, all_raw)
    rs = [r for _, r in pairs]
    return {
        "bins": r_bins(rs),
        **_r_stats(rs),
        "skipped_n": len(scoped) - len(rs),
        "as_of": _last_close_day([t for t, _ in pairs]),
        **echo(scope, len(rs)),
    }


def _by_close_day(pairs: list[tuple[dict, float]]) -> dict[str, list[tuple[dict, float]]]:
    days: dict[str, list[tuple[dict, float]]] = {}
    for t, r in sorted(pairs, key=lambda p: p[0].get("closed_at") or ""):
        day = day_of(t.get("closed_at"))
        if day:
            days.setdefault(day, []).append((t, r))
    return days


def _day_row(day: str, rows: list[tuple[dict, float]]) -> dict:
    return {"date": day, "r": round(sum(r for _, r in rows), 4), "n": len(rows),
            "trades": [{"trade_id": t.get("id"), "ticker": t.get("ticker"),
                        "strategy": primary_strategy_label(t), "r": round(r, 4)} for t, r in rows]}


def daily_r_body(scope, *, all_raw: list[dict] | None = None) -> dict:
    """v255 §2.3/§3: realised R summed per close day (`pnl_calendar.day_of`, a
    UTC string slice), each day with its trades for the day panel.

    Trade-level and multi-month, scoped by `BookScope` -- not
    `pnl_calendar.day_summary`, which is leg-level and month-scoped.
    `closing_days` drives the heatmap's colour-cap rule."""
    from swingbot.core.analytics.scope import echo

    scoped, pairs = _scoped_r(scope, all_raw)
    days = [_day_row(day, rows) for day, rows in sorted(_by_close_day(pairs).items())]
    n = sum(d["n"] for d in days)
    return {
        "days": days,
        "closing_days": len(days),
        "skipped_n": len(scoped) - n,
        "as_of": days[-1]["date"] if days else None,
        **echo(scope, n),
    }
```

- [ ] **Step 4: Run the body tests to verify they pass**

```bash
python scripts/dev/testrun.py file tests/analytics/test_page_bodies_r_views.py
```

Expected: PASS (26 tests, 10 of them the parametrised bin cases).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/page_bodies.py tests/analytics/test_page_bodies_r_views.py
git commit -m "feat(v255): r_histogram_body and daily_r_body over the BookScope closed trades"
```


### Task V255-3b: `/analytics/r-histogram` and `/analytics/daily-r` — routes and access contract

**Model:** sonnet — two thin routes mirroring `analytics_equity_curve`'s scope handling plus contract-list rows; no logic beyond V255-3's bodies.

Split from the ledger row V255-3 at 20 KB: V255-3 wrote the bodies; this task
serves them.

**Files:**
- Modify: `swingbot/admin/api_v1/analytics.py` (two routes after `analytics_equity_curve`)
- Modify: `tests/admin/access_expectations.py` (`_VIEWER_GET`)
- Modify: `tests/admin_market/test_page_loads_never_fetch.py` (`PAGE_LOAD_ENDPOINTS`)
- Create: `tests/admin/test_api_analytics_r_views.py` (suite `admin`, glob `tests/admin/test_api*.py`)

**Interfaces:**
- Consumes: V255-3's `page_bodies.r_histogram_body(scope, *, all_raw=None)` and `page_bodies.daily_r_body(scope, *, all_raw=None)` (payload keys in V255-3's Interfaces); `analytics._scope()` (BookScope from the query, unknown parameter → `ApiError` 400 `invalid`); `tests.admin.test_api_analytics._closed_r(trade_id, *, closed_at, r, ...)` (entry 100, stop 95, exit `100 + 5r`; `r=None` → zero risk).
- Produces: routes `analytics_r_histogram` (`GET /api/v1/analytics/r-histogram`) and `analytics_daily_r` (`GET /api/v1/analytics/daily-r`), both `@require_auth`, not snapshot routes, computed on request. V255-4's `ApiClient.analyticsRHistogram`/`analyticsDailyR` call them with `scopeParams(scope)`.

- [ ] **Step 1: Write the failing route tests and contract rows**

Create `tests/admin/test_api_analytics_r_views.py`:

```python
"""v255 §3: GET /analytics/r-histogram and /analytics/daily-r through Flask."""
import pytest

from tests.admin.api_v1_contract import assert_error
from tests.admin.test_api_analytics import _closed_r
from tests.store_seed import seed_store

_LOGIN = {"username": "admin", "password": "admin"}
_HIST = "/api/v1/analytics/r-histogram"
_DAILY = "/api/v1/analytics/daily-r"
_HIST_KEYS = {"bins", "mean_r", "median_r", "mean_r_ex_top", "skipped_n", "as_of", "scope", "n"}
_DAILY_KEYS = {"days", "closing_days", "skipped_n", "as_of", "scope", "n"}


@pytest.fixture
def seed(admin_app, tmp_path):
    def _seed(trades=()):
        seed_store("trades", list(trades))
        seed_store("account", {"base_balance": 1000.0, "balance": 1150.0, "risk_pct": 1.0,
                               "max_position_pct": 20.0, "sizing_mode": "risk_pct",
                               "balance_history": []})
    return _seed


@pytest.fixture
def logged_in(client):
    client.post("/api/v1/session", json=_LOGIN)
    return client


def _book():
    weak = _closed_r("d" * 16, closed_at="2026-04-02T18:00:00+00:00", r=-1.5)
    weak["ledger"] = "weak"
    return [
        _closed_r("a" * 16, closed_at="2026-04-01T16:00:00+00:00", r=3.0),
        _closed_r("b" * 16, closed_at="2026-04-02T16:00:00+00:00", r=-1.0),
        _closed_r("c" * 16, closed_at="2026-04-02T17:00:00+00:00", r=None),
        weak,
    ]


@pytest.mark.parametrize("url", [_HIST, _DAILY])
def test_both_routes_require_auth(client, url):
    assert client.get(url).status_code == 401


@pytest.mark.parametrize("url", [_HIST, _DAILY])
def test_an_unknown_parameter_is_rejected(logged_in, url):
    assert_error(logged_in.get(url + "?strat=RSI"), "invalid", 400)


def test_r_histogram_shape_default_ledger_and_skips(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_HIST).get_json()
    assert set(body) == _HIST_KEYS
    assert body["scope"]["ledger"] == "main"
    assert body["n"] == 2 and body["skipped_n"] == 1
    assert sum(b["n"] for b in body["bins"]) == 2 and len(body["bins"]) == 14
    assert body["mean_r"] == pytest.approx(1.0) and body["mean_r_ex_top"] == pytest.approx(-1.0)
    assert body["as_of"] == "2026-04-02"


def test_r_histogram_ledger_both_adds_the_weak_trade(seed, logged_in):
    """-1.5 sits in [-1.5, -1.0) (index 2): bins are lo-inclusive."""
    seed(trades=_book())
    body = logged_in.get(_HIST + "?ledger=both").get_json()
    assert body["n"] == 3
    assert body["bins"][2] == {"lo": -1.5, "hi": -1.0, "n": 1}
    assert body["scope"]["ledger"] == "both"


def test_an_empty_scope_is_200_with_no_bins(seed, logged_in):
    seed(trades=[])
    resp = logged_in.get(_HIST)
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["bins"] == [] and body["n"] == 0 and body["mean_r"] is None


def test_daily_r_shape_sums_and_dates(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_DAILY).get_json()
    assert set(body) == _DAILY_KEYS
    assert [(d["date"], d["r"], d["n"]) for d in body["days"]] == [
        ("2026-04-01", 3.0, 1), ("2026-04-02", -1.0, 1)]
    assert body["closing_days"] == 2 and body["n"] == 2 and body["skipped_n"] == 1
    assert body["days"][0]["trades"][0]["trade_id"] == "a" * 16


def test_daily_r_honours_the_date_scope(seed, logged_in):
    seed(trades=_book())
    body = logged_in.get(_DAILY + "?from=2026-04-02&to=2026-04-02").get_json()
    assert [d["date"] for d in body["days"]] == ["2026-04-02"]
    assert body["scope"]["from"] == "2026-04-02"


def test_daily_r_empty_scope(seed, logged_in):
    seed(trades=[])
    body = logged_in.get(_DAILY).get_json()
    assert body["days"] == [] and body["closing_days"] == 0 and body["as_of"] is None
```

In `tests/admin/access_expectations.py`, add both paths to `_VIEWER_GET` in
alphabetical order (`"/analytics/daily-r"` after `"/analytics/cohort"`,
`"/analytics/r-histogram"` after `"/analytics/plans"`):

```python
_VIEWER_GET = [
    "/analytics/benchmark", "/analytics/by-dimension", "/analytics/calibration", "/analytics/cohort",
    "/analytics/daily-r", "/analytics/equity-curve", "/analytics/exit-quality", "/analytics/heat-grid",
    "/analytics/journal", "/analytics/override-fidelity", "/analytics/partials",
    "/analytics/performance", "/analytics/plans", "/analytics/r-histogram", "/analytics/registry",
    # ... rest unchanged
```

In `tests/admin_market/test_page_loads_never_fetch.py`, append to
`PAGE_LOAD_ENDPOINTS` after `"/api/v1/analytics/equity-curve"`:

```python
    "/api/v1/analytics/r-histogram",
    "/api/v1/analytics/daily-r",
```

- [ ] **Step 2: Run them to verify they fail**

Postgres-backed (`seed_store`): `/replicate-prod-db` first if not yet run this session.

```bash
python scripts/dev/testrun.py file tests/admin/test_api_analytics_r_views.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
```

Expected: FAIL — the route tests get 404 (the auth tests 404, not 401); the
access contract fails on two expected rules that are not served.

- [ ] **Step 3: Add the routes in `api_v1/analytics.py`**

Directly after `analytics_equity_curve`:

```python
@api_v1.route("/analytics/r-histogram", methods=["GET"])
@require_auth
def analytics_r_histogram():
    """v255 §2.2: closed trades' R on 0.5R bins with open ends, mean, median and
    the mean without the top trade, over the scope bar's BookScope (default:
    main ledger). Computed on request, R only (no FX); an empty scope is a 200
    with `bins: []`."""
    return jsonify(page_bodies.r_histogram_body(_scope()))


@api_v1.route("/analytics/daily-r", methods=["GET"])
@require_auth
def analytics_daily_r():
    """v255 §2.3: realised R per close day with that day's trades, for the
    review heatmap and its day panel; same scope and posture as r-histogram."""
    return jsonify(page_bodies.daily_r_body(_scope()))
```

- [ ] **Step 4: Run every touched test to verify it passes**

```bash
python scripts/dev/testrun.py file tests/admin/test_api_analytics_r_views.py
python scripts/dev/testrun.py file tests/admin/test_access_contract.py
python scripts/dev/testrun.py file tests/admin_market/test_page_loads_never_fetch.py
python scripts/dev/complexity_gate.py
```

Expected: all PASS; the page-load test records no forbidden call for the two
new endpoints; no function at or above 15 (`performance_body` 17 is untouched).

- [ ] **Step 5: Commit**

```bash
git add swingbot/admin/api_v1/analytics.py tests/admin/test_api_analytics_r_views.py tests/admin/access_expectations.py tests/admin_market/test_page_loads_never_fetch.py
git commit -m "feat(v255): GET /analytics/r-histogram and /analytics/daily-r"
```
