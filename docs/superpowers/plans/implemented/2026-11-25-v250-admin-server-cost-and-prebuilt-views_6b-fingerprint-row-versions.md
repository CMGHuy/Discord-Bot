# v250 — Part 6b: row versions for the trades, terminal-plans and journal fingerprints (final review amendment)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B1, § B6 (Fingerprint inputs), § B7.1, § B7.14 and § B7.15 (which supersedes the whole-row wording of the other four for these three sets).
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 6, 24, 27 and 28) bind the task here.

Task: V250-18b, from finding #1 of the whole-branch final review (`.superpowers/sdd/2026-11-25-v250-admin-server-cost-and-prebuilt-views/final-review-report.md`; partner 2026-12-01: "Use row versions"; index Handoff 28). It runs after V250-18 and before V250-19, in the plan's worktree, before any Phase B deploy. Findings #2–#7 and the deferred minors other than (c) go to a separate fix pass and are not planned here.

Created by earlier tasks and used here:

- `swingbot/core/analytics/fingerprints.py` (V250-11, V250-11b, V250-11c): `_READ_ALL` (one `sa.text` statement, CTEs `tr`, `ot`, `pt`, `pf`, `jn`, `ac`, `fx`), `read_all(*, conn=None) -> dict[str, str]` (keys in `FINGERPRINTS` order; `trades`/`open_trades`/`journal` are `"<count>:<md5>"`, `plans` is `"<count>:<md5>/<count>:<md5>"`), `TERMINAL_PLAN_STATUSES`, `FILLED_PLAN_STATUSES`.
- `tests/admin_snapshots/test_fingerprints_db.py` (V250-11, V250-11c): fixture `book`, helpers `_sql(statement, **params)` (one committed transaction per call, `engine.get_engine().begin()`), `_moved(mutate) -> set[str]` (reads `read_all()` on fresh connections before and after), `_with_id`, `_partial`, `_closed_plan`, constants `OPENED`, `OPEN_1`, `REQUOTE`.
- `tests/admin_perf/test_equity_candle_memo.py` (V250-18) and `tests/admin_perf/test_dashboard_prebuilt.py` (V250-16): two tests that re-seed unchanged closed trades and expect the closed-book fingerprint to stay.

---

# Phase B — fingerprint cost (amendment)

### Task V250-18b: Row versions for the trades, terminal-plans and journal fingerprints

**Model:** opus — changes the exactness contract of the one fingerprint statement every prebuilt hit, 304 and rebuild trusts, and its tests rest on Postgres MVCC (`xmin`) semantics across transactions.

**Files:**
- Modify: `swingbot/core/analytics/fingerprints.py` (module docstring lines 1–22; the `tr`, `pt` and `jn` CTEs of `_READ_ALL`, lines 70–86; nothing else)
- Modify: `tests/admin_snapshots/test_fingerprints_db.py` (four existing cases re-pinned, deferred cases added, five new tests at the end)
- Modify: `tests/admin_perf/test_equity_candle_memo.py` (`test_the_realized_key_moves_on_an_open_trades_edit_the_closed_book_ignores`, one line)
- Modify: `tests/admin_perf/test_dashboard_prebuilt.py` (`test_a_new_scale_out_leg_of_an_open_trade_shows_on_a_hit`, one line)
- Local only, never committed (`logs/` is git-ignored): `logs/v250-18b/time_tail.py`, `logs/v250-18b/prod_read_all.txt`, `logs/v250-18b/<test module>.txt`

**Interfaces:**
- Consumes: see the part header (`_READ_ALL`, `read_all`, the `book` fixture, `_sql`, `_moved`).
- Produces: `read_all()` with the same keys, order and value shapes; only how `tr`, `pt` and `jn` hash changes: `md5(string_agg(<alias>.id::text || ':' || <alias>.xmin::text, '|' ORDER BY <alias>.id))` plus `count(*)`, over the same row sets (`trades.status <> 'open'`, `plans.status = ANY(:terminal)`, every `journal_entries` row). `ot`, `pf`, `ac`, `fx`, `bars`, `berlin_date` and `equity_samples_fp` stay content hashes. V250-19 times the deployed `read_all`.

Why (index Handoff 28, spec § B7.15): the whole-row `to_jsonb(...)::text` hashes made `read_all` cost 1408/1394/1901 ms on production (1554 trades, 1247 plans, 1344 journal rows), and every prebuilt hit, 304, realized candle key and 5 s refresher tick runs it. Hashing each row's primary `id` and Postgres row version (`xmin`, the id of the transaction that wrote the visible version) measured 156/94/96 ms there. Any committed write to a row in a set gives it a new `xmin`, so the fingerprint still moves on every content change; it now also moves on an identical-content rewrite or an `updated_at`-only write (an extra rebuild, never a stale hit), and a dump/restore rebuilds everything once. Both consequences are accepted by the partner. A 6-minute market-hours sample saw 1 new closed trade, 1 rewritten terminal plan and 0 rewritten closed trades or journal rows, so the extra rebuilds are rare. Requotes of open trades and of non-terminal plans write no row in these sets, so they still move nothing. No migration and no new column (`xmin` is a system column every table has). `xmin` survives `VACUUM FREEZE` (Postgres ≥ 9.4 keeps it and sets a hint bit), so freezing never moves a fingerprint.

`xmin` changes only when a write **commits in another transaction** than the one that wrote the previous version. Every test write below therefore runs in its own committed transaction: `_sql` opens `engine.get_engine().begin()` per call, `seed_store` and `JournalStore().add` upsert through `Repository._tx`, which also commits per call, and `_moved` reads on fresh connections. Never batch a before-read and a write in one connection.

Run `/replicate-prod-db` first (Global Constraints: these tests reach Postgres).

- [ ] **Step 1: Re-seed only the rows a test means to change (two helper tests)**

Under row versions, re-seeding an unchanged closed trade rewrites it and moves `trades`. Two tests re-seed the whole book only to add or change an open trade. Make them write just that trade; they pass on the old and the new statement.

In `tests/admin_perf/test_equity_candle_memo.py`, `test_the_realized_key_moves_on_an_open_trades_edit_the_closed_book_ignores`, replace

```python
    seed_store("trades", [closed, {**_trade("t9", 0.0, None, status="open"), "shares": 5.0}])
```

with

```python
    seed_store("trades", [{**_trade("t9", 0.0, None, status="open"), "shares": 5.0}])   # the open row only
```

In `tests/admin_perf/test_dashboard_prebuilt.py`, `test_a_new_scale_out_leg_of_an_open_trade_shows_on_a_hit`, replace

```python
    seed_store("trades", gb.trades() + [_runner(LEG_1, LEG_2)])      # open trade: not fingerprinted
```

with

```python
    seed_store("trades", [_runner(LEG_1, LEG_2)])      # the open runner only: no closed row is rewritten
```

Check that no other test or helper relies on a whole-row hash or on an unchanged closed row surviving a re-seed:

```bash
git grep -n "to_jsonb\|md5" -- swingbot/core/db scripts/db tests | grep -v "test_equity_candle_memo.py:4"
git grep -n 'read_all()\["\(trades\|plans\|journal\)"\]' -- tests swingbot
```

Expected: the first prints only `swingbot/core/db/migrations/versions/v144_001_plans_valid_session.py:27` (a migration's `to_jsonb(valid_session)`, no hash; `codec.py` and the import helpers hash nothing); the second prints only `tests/admin_perf/test_equity_candle_memo.py:150` and `:152` (the test just edited). `swingbot/admin/api_v1/equity.py:134` keys the realized memo on `live = fingerprints.read_all()` and uses the values opaquely, so it needs no change. Any other hit that re-seeds unchanged closed trades, terminal plans or journal rows and expects no move: narrow its seed the same way, never restore the old hash.

```bash
python scripts/dev/testrun.py file tests/admin_perf/test_equity_candle_memo.py
python scripts/dev/testrun.py file tests/admin_perf/test_dashboard_prebuilt.py
```

Expected: both green on the unchanged statement.

```bash
git add tests/admin_perf/test_equity_candle_memo.py tests/admin_perf/test_dashboard_prebuilt.py
git commit -m "test(v250): re-seed only the open trade a candle or dashboard test changes (V250-18b)"
```

- [ ] **Step 2: Re-pin the old cases and add the deferred ones in `test_fingerprints_db.py`**

In `test_requotes_move_nothing_and_closed_inputs_move_their_fingerprint`'s parameter list, replace

```python
    # trades: the closed book, whole rows minus updated_at
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", set()),
```

with

```python
    # trades: the closed book by row id and row version (V250-18b): any committed write moves it
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", {"trades"}),
```

and the comment `# plans: terminal whole rows, filled fields of ACTIVE/PARTIAL, a column beats a stale doc copy` with `# plans: terminal row versions, filled fields of ACTIVE/PARTIAL, a column beats a stale doc copy`.

In `test_every_input_table_moves_only_its_own_fingerprint`'s parameter list, replace

```python
    # PARTIAL and CLOSED plans: filled fields and whole terminal rows; updated_at alone never
```

with

```python
    # PARTIAL and CLOSED plans: filled fields and terminal row versions; updated_at moves terminal rows only
```

replace

```python
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('canc', 'clos', 'fill', 'part')",
     set()),
    # journal: whole rows, never updated_at
    ("UPDATE journal_entries SET updated_at = now() - interval '1 day'", set()),
```

with

```python
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('canc', 'clos')", {"plans"}),
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('fill', 'part')", set()),
    # journal: row versions, so an updated_at-only write moves it too (V250-18b)
    ("UPDATE journal_entries SET updated_at = now() - interval '1 day'", {"journal"}),
```

after `("UPDATE account_balance_history SET balance = 9000", {"account"}),` add

```python
    ("UPDATE account_balance_history SET updated_at = now() - interval '1 day'", set()),
```

and after `("UPDATE fx_daily_rates SET rate = 1.2", {"fx"}),` add

```python
    ("UPDATE fx_daily_rates SET day = day - 1", {"fx"}),
    ("UPDATE fx_daily_rates SET base = 'GBP'", {"fx"}),
    ("UPDATE fx_daily_rates SET account = 'CHF'", {"fx"}),
```

(`account`, `fx`, `open_trades` and the filled-plans projection stay content hashes, so their `updated_at`-only cases keep `set()`.)

- [ ] **Step 3: Add the row-version tests at the end of `test_fingerprints_db.py`**

The module already imports everything used below (`sa`, `engine`, `JournalStore`, `_closed`, `_open_trades`, `_cancelled`, `seed_store`); add no import. Append:

```python
# V250-18b: trades, terminal plans and journal hash each row's id and Postgres row version (xmin).
# xmin moves only when a write commits, so each write below is its own committed transaction
# (_sql, seed_store and JournalStore().add each commit) and _moved reads on fresh connections.
ROW_SETS = {          # fingerprint -> (table, key column, one row inside the set)
    "trades": ("trades", "trade_id", "C1"),
    "plans": ("plans", "plan_id", "canc"),
    "journal": ("journal_entries", "trade_id", "C1"),
}
INSERTS = {
    "trades": lambda: seed_store("trades", [_closed("C2", "MSFT", OPENED, False, "main")]),
    "plans": lambda: seed_store("plans", [_with_id(_cancelled(), "canc2")]),
    "journal": lambda: JournalStore().add({"trade_id": "C2", "strategy": "RSI", "outcome": "loss",
                                           "closed_at": "2026-09-04T15:00:00+00:00"}),
}


@pytest.mark.parametrize("name", sorted(ROW_SETS))
def test_a_row_version_set_moves_on_every_committed_write_to_its_rows(book, name):
    table, key, value = ROW_SETS[name]
    where = f"WHERE {key} = '{value}'"
    assert _moved(INSERTS[name]) == {name}
    assert _moved(lambda: _sql(f"UPDATE {table} SET doc = doc || '{{\"note\": \"edited\"}}'::jsonb {where}")) == {name}
    assert _moved(lambda: _sql(f"UPDATE {table} SET doc = doc {where}")) == {name}             # identical content
    assert _moved(lambda: _sql(f"UPDATE {table} SET updated_at = now() {where}")) == {name}    # updated_at only
    assert _moved(lambda: _sql(f"DELETE FROM {table} {where}")) == {name}


def test_an_edit_reverted_inside_one_transaction_still_moves_the_closed_book(book):
    """Row versions err towards a rebuild: the committed version is new even though its content is not."""
    def edit_and_revert():
        with engine.get_engine().begin() as conn:
            conn.execute(sa.text("UPDATE trades SET doc = doc || '{\"v250_probe\": 1}'::jsonb WHERE trade_id = 'C1'"))
            conn.execute(sa.text("UPDATE trades SET doc = doc - 'v250_probe' WHERE trade_id = 'C1'"))
    assert _moved(edit_and_revert) == {"trades"}


def test_a_rolled_back_write_moves_nothing(book):
    def rolled_back():
        with engine.get_engine().connect() as conn:
            conn.execute(sa.text("UPDATE trades SET doc = doc || '{\"v250_probe\": 1}'::jsonb WHERE status <> 'open'"))
            conn.execute(sa.text("UPDATE journal_entries SET outcome = 'loss'"))
            conn.rollback()
    assert _moved(rolled_back) == set()


@pytest.mark.parametrize("statement", [
    "UPDATE trades SET doc = doc, updated_at = now() WHERE status = 'open'",
    f"UPDATE trades SET doc = doc || '{REQUOTE}'::jsonb WHERE status = 'open'",
    "UPDATE plans SET doc = doc, updated_at = now() WHERE plan_id IN ('pend', 'fill', 'part')",
    "UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id IN ('pend', 'fill', 'part')",
])
def test_rewriting_every_row_outside_the_row_version_sets_moves_nothing(book, statement):
    """Open trades, PENDING plans and the filled-plan projection are content hashes: a requote moves none."""
    assert _moved(lambda: _sql(statement)) == set()


def test_a_store_requote_of_an_open_trade_rewrites_no_closed_row(book):
    """The real writer path: one open trade's upsert leaves every closed row's version alone."""
    requoted = {**_open_trades()[0], "near_tp_since": "2026-11-02T15:00:00+00:00"}
    assert _moved(lambda: seed_store("trades", [requoted])) == set()
```

- [ ] **Step 4: Run them to see the old statement fail**

```bash
python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py
```

Expected: FAIL. The re-pinned `updated_at` cases for trades, terminal plans and journal (`set() != {...}`), the identical-content, `updated_at`-only and reverted-edit assertions of the new tests fail; the new `account_balance_history`/`fx_daily_rates` cases, `test_a_rolled_back_write_moves_nothing`, `test_rewriting_every_row_outside_the_row_version_sets_moves_nothing` and `test_a_store_requote_of_an_open_trade_rewrites_no_closed_row` already pass (they pin behaviour that must not change).

- [ ] **Step 5: Change the three CTEs and the docstring in `fingerprints.py`**

Replace the `tr` CTE (the first two lines inside `_READ_ALL`)

```python
WITH tr AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(t) - 'updated_at')::text, '|'
                ORDER BY t.trade_id), '')) AS h FROM trades t WHERE t.status <> 'open'),
```

with

```python
WITH tr AS (SELECT count(*) AS n, md5(coalesce(string_agg(t.id::text || ':' || t.xmin::text, '|'
                ORDER BY t.id), '')) AS h FROM trades t WHERE t.status <> 'open'),
```

the `pt` CTE

```python
     pt AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(p) - 'updated_at')::text, '|'
                ORDER BY p.plan_id), '')) AS h FROM plans p WHERE p.status = ANY(:terminal)),
```

with

```python
     pt AS (SELECT count(*) AS n, md5(coalesce(string_agg(p.id::text || ':' || p.xmin::text, '|'
                ORDER BY p.id), '')) AS h FROM plans p WHERE p.status = ANY(:terminal)),
```

and the `jn` CTE

```python
     jn AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(j) - 'updated_at')::text, '|'
                ORDER BY j.trade_id), '')) AS h FROM journal_entries j),
```

with

```python
     jn AS (SELECT count(*) AS n, md5(coalesce(string_agg(j.id::text || ':' || j.xmin::text, '|'
                ORDER BY j.id), '')) AS h FROM journal_entries j),
```

In the module docstring, replace the `trades`, `plans` and `journal` bullets

```text
- trades: whole rows with ``status <> 'open'``, minus ``updated_at`` (never
  ``max(updated_at)``: V218-1) -- an open trade's re-quote moves nothing;
```
```text
- plans: whole ``CLOSED``/``CANCELLED`` rows, plus only ``FILLED_PLAN_FIELDS``
  of ``ACTIVE``/``PARTIAL`` rows (statuses bound from ``PlanStatus``);
- journal: whole rows;
```

with

```text
- trades: ``id:xmin`` of every row with ``status <> 'open'``, plus the count
  (V250-18b). ``xmin`` is the Postgres row version: any committed write to such
  a row moves it, an identical-content or ``updated_at``-only rewrite included
  (an extra rebuild, never a stale hit; a dump/restore rebuilds every view
  once). Never ``max(updated_at)`` (V218-1). An open trade's re-quote writes no
  such row and moves nothing. Whole-row jsonb text cost ~1.4 s a read on
  production; row versions ~0.1 s;
```
```text
- plans: ``id:xmin`` of ``CLOSED``/``CANCELLED`` rows (as trades), plus only
  ``FILLED_PLAN_FIELDS`` of ``ACTIVE``/``PARTIAL`` rows, a content hash a
  requote never moves (statuses bound from ``PlanStatus``);
- journal: ``id:xmin`` of every row (as trades);
```

leaving the `open_trades`, `account`, `fx`, `bars` and `berlin_date` bullets as they are, and add one sentence to the paragraph that starts `Projections merge like codec.merge_doc`: `Content hashes (open_trades, the filled-plan projection, account, fx) stay content hashes, so a rewrite that leaves their fields alone moves nothing.`

Check that only the three CTEs moved off `to_jsonb`:

```bash
git grep -n "to_jsonb\|xmin" -- swingbot/core/analytics/fingerprints.py
```

Expected: `xmin` on the `tr`, `pt`, `jn` lines and in the docstring; `to_jsonb` only in `ot`, `pf`, `ac` (twice) and `_EQUITY_SAMPLES`.

- [ ] **Step 6: Run the fingerprint tests and every module that reads the statement**

```bash
python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py
mkdir -p logs/v250-18b
for f in tests/admin_snapshots/test_prebuilt_views.py tests/admin_snapshots/test_fingerprint_coverage.py \
         tests/admin_snapshots/test_prebuilt_poll.py tests/admin_snapshots/test_snapshot_worker.py \
         tests/admin_perf/test_prebuilt_read.py tests/admin_perf/test_prebuilt_etag.py \
         tests/admin_perf/test_dashboard_prebuilt.py tests/admin_perf/test_dashboard_compose.py \
         tests/admin_perf/test_equity_candle_memo.py; do
  python scripts/dev/testrun.py file "$f" > "logs/v250-18b/$(basename "$f" .py).txt" 2>&1; echo "$f exit=$?"
done
```

Expected: `0 failed` in the first run, and `exit=0` for every module. A failure that re-seeds unchanged closed trades, terminal plans or journal rows and expects a hit or an unmoved fingerprint gets Step 1's fix (seed only the changed row); any other failure is a regression in the statement: fix the SQL, never an expectation.

```bash
python scripts/dev/complexity_gate.py
```

Expected: PASS (no function changed).

- [ ] **Step 7: Time `read_all` with the new statement on production (read-only)**

The worktree's tests use per-worker test databases, and the deployed image still runs the old statement, so time the new one by piping this worktree's module source, followed by a timing tail, into the production admin container. It runs one `SELECT` three times and prints milliseconds and the closed-trade count only (standing read-only permission; nothing is written). Create `logs/v250-18b/time_tail.py`:

```python
"""v250 V250-18b: time read_all from the module source piped ahead of this tail (read-only)."""
import time as _time

for _run in range(3):
    _t0 = _time.perf_counter()
    _live = read_all()
    print(f"read_all ms={(_time.perf_counter() - _t0) * 1000:.0f} trades_n={_live['trades'].split(':')[0]}")
```

```bash
cat swingbot/core/analytics/fingerprints.py logs/v250-18b/time_tail.py \
  | bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" \
  > logs/v250-18b/prod_read_all.txt 2>&1
cat logs/v250-18b/prod_read_all.txt
```

Expected: three `read_all ms=<n> trades_n=<n>` lines, each well under the old 1100–1900 ms (the partner's measurement of this variant: 156/94/96 ms). Put the three numbers in the task report. If any run is 500 ms or more, report the numbers and stop; do not tune the statement in this task. If the SSH call fails, report `production timing not run: <reason>`; the deployed measurement is V250-19's either way (its Step 1b).

- [ ] **Step 8: Commit (on the plan's worktree branch; the controller reviews and merges)**

```bash
git add swingbot/core/analytics/fingerprints.py tests/admin_snapshots/test_fingerprints_db.py
git commit -m "perf(v250): row versions for the trades, terminal-plans and journal fingerprints (V250-18b)"
```

