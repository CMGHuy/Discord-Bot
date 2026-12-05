# v250 — Part 4b: fingerprint review amendment (open trades, FX, merge order, registry exactness)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B1, § B6 (Fingerprint inputs, Build correctness), § B7.14 (the V250-11 task review, 2026-11-30).
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 6, 19, 24) bind every task here.

Tasks: V250-11b (runs right after V250-11, before V250-12) and V250-12b (runs right after V250-12, before V250-13). Order: V250-11 → **V250-11b** → V250-12 → **V250-12b** → V250-13. Both come out of the V250-11 task review (2026-11-30): the review reproduced exactness holes in a test database, and the partner decided "Fingerprint those fields" (open trades) and "Apply all" (the other findings). V250-12's own amendment would have taken it past the 20 KB task cap, so its additions live in V250-12b.

Code facts this part relies on, checked on `c87aa944`:

- `performance_body` (`core/analytics/page_bodies.py:66`) reads **open** trades through `tl.get_stats(trades=all_raw)` (`totals.total`, `relocated.wins`/`losses`: every banked leg of an open trade is a win/loss row after `expand_trade_legs`, `core/tracking/performance.py:455`) and `tl.get_stats_by_confidence()` (`by_confidence`, per level `total/open/closed/wins/losses/win_rate`, over `self._all()`, main ledger). Fields read on an open trade: `status`, `ledger` and `origin` (`ledger.is_main`), `confidence_level`, `legs` (each leg's `r`, `exit_price`, `fraction`), and `entry`/`direction` (`_leg_status`, `performance.py:429`, when a leg has no `r`). `get_extended_stats` reads open `confidence_level` only for `avg_open_confidence`, which the body never emits. `equity_curve_body` reads `closed_only` rows only.
- No other prebuilt view reads an open trade: `by_dimension_body`, `heat_grid_body`, `variance_band_body`, `exit_quality_body` start from `closed_only(...)` (`core/analytics/view_bodies.py`), `cancel_precision_body` reads plans and bars, and `dashboard_ledger.scoped_blocks` keeps `status != "open"` (an open trade's banked legs are the live overlay, spec § B7.1).
- What rewrites an open trade without opening, closing, filling or banking it: `check_near_tp_timeout` (`near_tp_since`, `near_tp_snapshots`, every 60 s tick near the target, `performance.py:1879`), `mark_near_close` (`near_close_alerted`, `:1592`, the scan), `store_trendline_fit` (`trendline_fit`, `:1617`, the admin chart), `mark_taken` (`taken_by`, `:1602`). None is read by any prebuilt body. `record_plan_fill` (`:992`) rewrites `entry`, `shares`, `position_value`, `sizing_mode` once, on the fill: an event, not a requote.
- `codec.merge_doc` (`core/db/codec.py:61`): the `doc` first, then every non-null promoted column over it, `id`/`doc`/`updated_at` dropped. In SQL: `x.doc || jsonb_strip_nulls(to_jsonb(x) - 'doc' - 'updated_at' - 'id')`. Trades' DB names are `trade_id` and `horizon` (`performance._db_record`, `:699`); every other name is TradeLog's.
- FX: `fx_daily._index` keeps `bar_date` per row and `_pick` falls back on it (`core/marketdata/fx_daily.py:93,121`); `fx._ask_store` keeps a code only when `outcome == "known"` (`core/marketdata/fx.py:161`); `fx_convert.to_account_currency` converts into `fx.account_currency_code()` (from `CURRENCY_SYMBOL`). The memos: `fx_daily` re-checks its version every `VERSION_CHECK_S = 60` s, `fx` remembers an unknown code for `UNKNOWN_MEMO_S = 300` s and a known one for the process.

---

# Phase B — fingerprint review amendment

### Task V250-11b: Fingerprints cover open trades, the account currency and every FX column read; projections merge like `merge_doc`

**Model:** opus — each finding served a wrong figure under an unmoved fingerprint in the review's reproduction.

**Files:**
- Modify: `swingbot/core/analytics/fingerprints.py`
- Modify: `tests/admin_snapshots/test_fingerprints_db.py`
- Create: `tests/admin_snapshots/test_open_trade_fields.py`

**Interfaces:**
- Consumes: V250-11's `fingerprints` as committed (`c87aa944`); `fx.account_currency_code()` (`core/marketdata/fx.py:76`); `_open_trades`, `_closed`, `_closed_trades` (`tests/admin_snapshots/golden_book.py:71,86,98`); `AT`, `LONG`, `_cancelled`, `_filled` (`tests/analytics/test_cancel_rows.py:15-41`); `PlanStatus`, `record_transition` (`swingbot.core.planning.plan_engine`).
- Produces (V250-12, V250-12b, V250-14, V250-15, V250-18 read these):
  - `FINGERPRINTS = ("trades", "open_trades", "plans", "journal", "account", "fx", "bars", "berlin_date")`.
  - `OPEN_TRADE_FIELDS = ("confidence_level", "direction", "entry", "ledger", "legs", "origin", "status", "trade_id")` — DB names (TradeLog calls `trade_id` `id`); `read_all()["open_trades"] = "<count>:<md5>"` over those fields of every `status = 'open'` row, merged like `merge_doc`.
  - `read_all()["fx"]` = md5 of the table hash and `fx.account_currency_code()`; the table hash now covers `fx_daily_rates.bar_date` and `quote_currencies.outcome`.

What changes and why (the part header has the code facts):

1. **`open_trades`** (Decision A): a banked leg on an open trade moved `totals.total` 4→7, `relocated.wins` 1→4 and `by_confidence` level 3 with no fingerprint moving. Only the performance views read open trades; V250-12 declares `open_trades` on them alone. A requote never moves it; an open, a fill, a banked leg, a close or a delete does. `totals.open` is a function of the open main trades, so the stored value equals the live one whenever this fingerprint matches.
2. **Account currency in `fx`** (finding 2): a `CURRENCY_SYMBOL` change moved only `account`, but `dashboard.ledger` and `by_dimension` convert money and declare `trades`/`fx`, not `account`.
3. **Merge order** (finding 3): the filled-plans projection was `columns || doc`, so a stale doc copy beat the column — the opposite of `merge_doc`. Now `doc || jsonb_strip_nulls(columns)`; the open-trades projection uses the same expression.
4. **FX columns** (finding 4): `bar_date` and `outcome` are read and were not hashed.
5. **Tests** (findings 6, 7): the fixture below seeds what the hardening needs (a PARTIAL and a CLOSED plan, an account row with history, a journal row, an FX rate and a `quote_currencies` row, so the `checked_at` case is no longer vacuous); V250-11c adds the cases that make every other statement change fail.

- [ ] **Step 0: Sync the replica**

Run `/replicate-prod-db` (the DB tests reach the shared `swing-db` container, port 56789; `.env` credentials read in-script, never printed).

- [ ] **Step 1: Write the failing open-trade field test (no database)**

Create `tests/admin_snapshots/test_open_trade_fields.py`:

```python
"""v250 V250-11b: the open_trades fingerprint holds every open-trade field performance_body reads.

Perturb every other field of each open trade, and add each field a requote writes: the
body never moves. The pattern is test_prebuilt_switch's filled-plans perturbation test."""
import copy
import datetime as dt

import pytest

from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import page_bodies
from swingbot.core.analytics.scope import BookScope
from swingbot.core.planning import account
from swingbot.core.tracking.performance import TradeLog
from tests.admin_snapshots.golden_book import _closed_trades, _open_trades

#: TradeLog's name for a renamed trades column (performance._json_record).
API = {"trade_id": "id"}
#: What the scan, the trade monitor, the admin chart and the follow button write on an open
#: trade without opening, closing, filling or banking it (core/tracking/performance.py).
REQUOTE_FIELDS = {"near_close_alerted": True, "near_tp_since": "2026-10-28T20:00:00+00:00",
                  "near_tp_snapshots": [["2026-10-28T20:00:00+00:00", 101.0]], "taken_by": [1],
                  "trendline_fit": {"slope": 0.1}}
#: A banked leg without its own r: _leg_status falls back on entry and direction.
LEG = {"fraction": 0.5, "exit_price": 110.0, "closed_at": "2026-10-20T15:00:00+00:00"}
SCOPES = (BookScope(), BookScope(ledger="weak"),
          BookScope(start="2026-10-01", end="2026-11-02", ledger="both"))


def _book() -> list[dict]:
    opened = _open_trades()
    opened[0]["legs"] = [dict(LEG)]
    opened[1]["confidence_level"] = 5
    opened[2]["ledger"] = "weak"
    return opened + _closed_trades()


@pytest.fixture
def held(monkeypatch):
    holder: dict = {}
    monkeypatch.setattr(TradeLog, "_all", lambda self: copy.deepcopy(holder["rows"]))
    monkeypatch.setattr(page_bodies, "to_account_currency", lambda rows: [dict(r) for r in rows])
    monkeypatch.setattr(account, "load_account_config", lambda: {"base_balance": 10000.0})
    return holder


def _bodies(holder: dict, rows: list[dict]) -> list[dict]:
    holder["rows"] = rows
    return [page_bodies.performance_body(scope, all_raw=copy.deepcopy(rows)) for scope in SCOPES]


def _bump(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, list):
        return [*value, None]
    if isinstance(value, dict):
        return {**value, "~": 1}
    try:
        return (dt.datetime.fromisoformat(value) + dt.timedelta(days=1)).isoformat()
    except ValueError:
        return f"{value}~"


def test_requote_fields_stay_outside_the_projection():
    assert not set(REQUOTE_FIELDS) & set(fp.OPEN_TRADE_FIELDS)
    assert list(fp.OPEN_TRADE_FIELDS) == sorted(fp.OPEN_TRADE_FIELDS)
    assert fp.FINGERPRINTS.index("open_trades") == fp.FINGERPRINTS.index("trades") + 1


def test_performance_reads_no_open_trade_field_outside_the_projection(held):
    rows = _book()
    want = _bodies(held, rows)
    keep = {API.get(name, name) for name in fp.OPEN_TRADE_FIELDS}
    for i, trade in enumerate(rows):
        if trade["status"] != "open":
            continue
        for key in sorted(set(trade) - keep) + sorted(REQUOTE_FIELDS):
            changed = copy.deepcopy(rows)
            changed[i][key] = _bump(trade[key]) if key in trade else REQUOTE_FIELDS[key]
            try:
                got = _bodies(held, changed)
            except Exception as exc:            # a crash means the field is read
                raise AssertionError(f"performance_body reads open {key!r}: {exc!r}") from exc
            assert got == want, f"performance_body reads open {key!r}; add it to OPEN_TRADE_FIELDS"


@pytest.mark.parametrize("field, value", [
    ("legs", [dict(LEG), dict(LEG)]), ("confidence_level", 4), ("entry", 111.0),
    ("direction", "bearish"), ("ledger", "weak"), ("origin", "next_session"),
])
def test_each_projected_field_does_move_the_body(held, field, value):
    rows = _book()
    want = _bodies(held, rows)
    rows[0][field] = value
    assert _bodies(held, rows) != want
```

- [ ] **Step 2: Strengthen the DB tests**

In `tests/admin_snapshots/test_fingerprints_db.py`: import `PlanStatus, record_transition` beside `plan_to_dict` (`from swingbot.core.planning.plan_engine import PlanStatus, plan_to_dict, record_transition`) and add `AT` to the `tests.analytics.test_cancel_rows` import. Replace the `book` fixture, adding the helpers above it:

```python
OPEN_1 = "o000000000000001"          # golden_book._open_trades ids: f"o{i:015d}", i from 1


def _partial():
    plan = _filled()
    record_transition(plan, PlanStatus.PARTIAL, reason="tp1", at=AT)
    return plan


def _closed_plan():
    plan = _filled()
    record_transition(plan, PlanStatus.CLOSED, reason="stop", at=AT)
    return plan


@pytest.fixture
def book(monkeypatch):
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: dt.date(2026, 11, 2))
    monkeypatch.setattr(config, "CURRENCY_SYMBOL", "€")
    seed_store("trades", _open_trades() + [_closed("C1", "AAPL", OPENED, True, "main")])
    seed_store("plans", [_with_id(_plan(**LONG), "pend"), _with_id(_cancelled(), "canc"),
                         _with_id(_filled(), "fill"), _with_id(_partial(), "part"),
                         _with_id(_closed_plan(), "clos")])
    seed_store("account", {"balance": 10000.0, "base_balance": 10000.0,
                           "balance_history": [{"ts": "2026-11-01T00:00:00+00:00", "balance": 10000.0}]})
    JournalStore().add({"trade_id": "C1", "strategy": "RSI", "outcome": "win",
                        "closed_at": "2026-09-03T15:00:00+00:00"})
    _sql("INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
         "VALUES ('EUR', 'USD', '2026-11-01', 1.1, '2026-10-30', now(), 'test')")
    _sql("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) "
         "VALUES ('SAP.DE', 'EUR', 'known', now())")
```

Replace the parametrize list of `test_requotes_move_nothing_and_closed_inputs_move_their_fingerprint` (its body stays):

```python
REQUOTE = ('{"near_tp_since": "2026-11-02T15:00:00+00:00", "near_tp_snapshots": '
           '[["2026-11-02T15:00:00+00:00", 101.0]], "near_close_alerted": true, '
           '"trendline_fit": {"slope": 0.1}, "taken_by": [1]}')
LEGS = '[{"fraction": 0.5, "exit_price": 110.0, "r": 2.0}]'


@pytest.mark.parametrize("statement, moved", [
    # trades: the closed book, whole rows minus updated_at
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", set()),
    ("UPDATE trades SET doc = doc || '{\"exit_reason\": \"x\"}'::jsonb WHERE status <> 'open'", {"trades"}),
    # open trades: requotes move nothing; legs, fills, confidence, closes and deletes move it
    ("UPDATE trades SET doc = doc || '{\"near_tp\": 1}'::jsonb WHERE status = 'open'", set()),
    (f"UPDATE trades SET doc = doc || '{REQUOTE}'::jsonb WHERE status = 'open'", set()),
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status = 'open'", set()),
    ("UPDATE trades SET doc = doc || '{\"direction\": \"bearish\"}'::jsonb WHERE status = 'open'", set()),
    (f"UPDATE trades SET doc = jsonb_set(doc, '{{legs}}', '{LEGS}'::jsonb) WHERE trade_id = '{OPEN_1}'",
     {"open_trades"}),
    (f"UPDATE trades SET doc = doc || '{{\"confidence_level\": 5}}'::jsonb WHERE trade_id = '{OPEN_1}'",
     {"open_trades"}),
    (f"UPDATE trades SET entry = 101 WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    (f"UPDATE trades SET direction = 'bearish' WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    (f"UPDATE trades SET status = 'win', closed_at = now() WHERE trade_id = '{OPEN_1}'",
     {"trades", "open_trades"}),
    (f"DELETE FROM trades WHERE trade_id = '{OPEN_1}'", {"open_trades"}),
    # plans: terminal whole rows, filled fields of ACTIVE/PARTIAL, a column beats a stale doc copy
    ("UPDATE plans SET doc = doc || '{\"trigger_price\": 1}'::jsonb WHERE plan_id = 'pend'", set()),
    ("UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id IN ('fill', 'part')", set()),
    ("UPDATE plans SET doc = doc || '{\"ticker\": \"STALE\"}'::jsonb WHERE plan_id = 'fill'", set()),
    ("UPDATE plans SET ticker = 'ZZZZ' WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 90}'::jsonb WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'canc'", {"plans"}),
    # fx: every column the rate and code lookups read, never the re-check stamps
    ("UPDATE fx_daily_rates SET bar_date = bar_date - 1", {"fx"}),
    ("UPDATE fx_daily_rates SET snapped_at = now() - interval '1 day'", set()),
    ("UPDATE quote_currencies SET code = 'GBp' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("UPDATE quote_currencies SET outcome = 'unknown' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("UPDATE quote_currencies SET checked_at = now() - interval '1 day', retry_after = now()", set()),
])
```

In `test_journal_account_config_fx_bars_and_date_each_move_only_themselves`, change the journal entry's `"trade_id": "C1"` to `"C2"` (the fixture now holds C1). Append:

```python
def test_an_opened_trade_moves_only_open_trades(book):
    assert _moved(lambda: seed_store("trades", [{**_open_trades()[0], "id": "o-new"}])) == {"open_trades"}


def test_the_account_currency_moves_account_and_fx_and_a_same_code_symbol_only_account(book, monkeypatch):
    assert _moved(lambda: monkeypatch.setattr(config, "CURRENCY_SYMBOL", "EUR")) == {"account"}
    assert _moved(lambda: monkeypatch.setattr(config, "CURRENCY_SYMBOL", "$")) == {"account", "fx"}

```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_open_trade_fields.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py`
Expected: FAIL — `AttributeError: ... 'OPEN_TRADE_FIELDS'`; the open-trade, stale-doc `ticker`, `bar_date`, `outcome` and currency cases report the wrong moved set.

- [ ] **Step 4: Change `swingbot/core/analytics/fingerprints.py`**

Docstring: add after the trades bullet `- open_trades: only ``OPEN_TRADE_FIELDS`` of ``status = 'open'`` rows (what performance_body reads; a requote writes none of them);`, make the fx bullet `- fx: the daily rates (with bar_date), each symbol's quote code and outcome, and the account currency (not ``checked_at``);`, and add the sentence `Projections merge like codec.merge_doc: a non-null column beats a stale doc copy.` Import `from swingbot.core.marketdata import fx` beside `fx_convert`. Constants:

```python
FINGERPRINTS = ("trades", "open_trades", "plans", "journal", "account", "fx", "bars", "berlin_date")
#: What performance_body reads of an open trade (pinned by test_open_trade_fields); DB names.
OPEN_TRADE_FIELDS = ("confidence_level", "direction", "entry", "ledger", "legs", "origin", "status",
                     "trade_id")
```

`_READ_ALL` becomes (`ot` is new; `pf`'s merge, `fx` and the select list change):

```sql
WITH tr AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(t) - 'updated_at')::text, '|'
                ORDER BY t.trade_id), '')) AS h FROM trades t WHERE t.status <> 'open'),
     ot AS (SELECT count(*) AS n, md5(coalesce(string_agg(
                (SELECT coalesce(jsonb_object_agg(e.key, e.value), '{}'::jsonb)
                   FROM jsonb_each(t.doc || jsonb_strip_nulls(to_jsonb(t) - 'doc' - 'updated_at' - 'id')) e
                  WHERE e.key = ANY(:open_fields))::text, '|' ORDER BY t.trade_id), '')) AS h
              FROM trades t WHERE t.status = 'open'),
     pt AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(p) - 'updated_at')::text, '|'
                ORDER BY p.plan_id), '')) AS h FROM plans p WHERE p.status = ANY(:terminal)),
     pf AS (SELECT count(*) AS n, md5(coalesce(string_agg(
                (SELECT coalesce(jsonb_object_agg(e.key, e.value), '{}'::jsonb)
                   FROM jsonb_each(p.doc || jsonb_strip_nulls(to_jsonb(p) - 'doc' - 'updated_at' - 'id')) e
                  WHERE e.key = ANY(:fields))::text, '|' ORDER BY p.plan_id), '')) AS h
              FROM plans p WHERE p.status = ANY(:filled)),
     jn AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(j) - 'updated_at')::text, '|'
                ORDER BY j.trade_id), '')) AS h FROM journal_entries j),
     ac AS (SELECT md5(coalesce((SELECT string_agg((to_jsonb(a) - 'updated_at')::text, '|' ORDER BY a.key)
                                   FROM account a), '') || '#' ||
                       coalesce((SELECT string_agg((to_jsonb(b) - 'updated_at')::text, '|' ORDER BY b.ts)
                                   FROM account_balance_history b), '')) AS h),
     fx AS (SELECT md5(coalesce((SELECT string_agg(r.base || '/' || r.account || '/' || r.day::text || '='
                                   || r.rate::text || '@' || r.bar_date::text, '|'
                                   ORDER BY r.base, r.account, r.day) FROM fx_daily_rates r), '') || '#' ||
                       coalesce((SELECT string_agg(q.symbol || '=' || coalesce(q.code, '') || '/' || q.outcome,
                                   '|' ORDER BY q.symbol) FROM quote_currencies q), '')) AS h)
SELECT tr.n, tr.h, ot.n, ot.h, pt.n, pt.h, pf.n, pf.h, jn.n, jn.h, ac.h, fx.h,
       (SELECT s.inputs ->> 'signature' FROM admin_snapshots s WHERE s.key = :bars_key) AS bars
  FROM tr, ot, pt, pf, jn, ac, fx
```

`read_all`:

```python
def read_all(*, conn=None) -> dict[str, str]:
    """Every live fingerprint, in ``FINGERPRINTS`` order, from one statement."""
    params = {"terminal": list(TERMINAL_PLAN_STATUSES), "filled": list(FILLED_PLAN_STATUSES),
              "fields": list(FILLED_PLAN_FIELDS), "open_fields": list(OPEN_TRADE_FIELDS),
              "bars_key": BARS_ROW_KEY}
    (tr_n, tr_h, ot_n, ot_h, pt_n, pt_h, pf_n, pf_h, jn_n, jn_h, ac_h, fx_h,
     bars) = _execute(_READ_ALL, params, conn)
    return {
        "trades": f"{tr_n}:{tr_h}",
        "open_trades": f"{ot_n}:{ot_h}",
        "plans": f"{pt_n}:{pt_h}/{pf_n}:{pf_h}",
        "journal": f"{jn_n}:{jn_h}",
        "account": _md5(f"{ac_h}#{_config_json()}"),
        "fx": _md5(f"{fx_h}#{fx.account_currency_code()}"),
        "bars": bars or "none",
        "berlin_date": fx_convert.berlin_today().isoformat(),
    }
```

- [ ] **Step 5: Run the tests to verify they pass**

Run the two commands of Step 3, plus `python scripts/dev/testrun.py file tests/marketdata/test_fx.py`.
Expected: all PASS. If the field test names an open-trade field, add it to `OPEN_TRADE_FIELDS` only when no requote writes it (the four writers in the part header); if a requote writes a field a body reads, stop and return `BLOCKED:` naming field, writer and view. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/analytics/fingerprints.py tests/admin_snapshots/test_fingerprints_db.py tests/admin_snapshots/test_open_trade_fields.py
git commit -m "fix(v250): fingerprints cover open trades, the account currency and every FX column read (V250-11b)"
```

### Task V250-11c: Mutant-proof fingerprint cases and a code token over every module the bodies read

**Model:** sonnet — test cases against a fixed statement, a constant extension and a mutation check, no design.

**Files:**
- Modify: `swingbot/core/analytics/fingerprints.py` (`CODE_FILES` only)
- Modify: `tests/admin_snapshots/test_fingerprints_db.py`
- Modify: `tests/admin_snapshots/test_prebuilt_switch.py`

**Interfaces:**
- Consumes: V250-11b's `fingerprints` (`FINGERPRINTS` with `open_trades`, the `book` fixture with plans `pend`/`canc`/`fill`/`part`/`clos`, the account row and its 2026-11-01 history point, journal row `C1`, the EUR/USD rate of 2026-11-01 and the `SAP.DE` quote row; helpers `_sql`, `_moved`, `OPEN_1`); `fingerprints._code_paths(root) -> list[str]` (V250-11).
- Produces: `CODE_FILES` gains `swingbot/core/backtesting/instrument/stats.py`, `swingbot/core/backtesting/registry.py`, `swingbot/core/edge/strategy_soak.py`, `swingbot/core/marketdata/daily_delta.py`, `swingbot/core/marketdata/fx.py`, `swingbot/core/marketdata/fx_convert.py`, `swingbot/core/marketdata/fx_daily.py`. No other contract changes.

Why: the review (findings 6, 7) showed the V250-11 cases would still pass if the statement dropped the balance history, ignored a quote code, hashed `updated_at`, left PARTIAL or CLOSED plans out, ignored deletions or broke the `conn=` path. Each case below fails under one such mutant; Step 4 proves it for four of them. The code token (reviewer's uncounted note, partner: include unless there is a concrete reason not to): `fx_convert`/`fx`/`fx_daily` decide every converted amount, `daily_delta` reads cancel-precision's bars, `strategy_soak` decides by-dimension's soak cell, `instrument/stats.py` holds the bootstrap behind variance-band and cancel-precision bands, and `registry.py` resolves by-dimension's badges. A deploy that edits one of them then re-keys every stored view, which costs one rebuild pass and never serves an old-code body. No concrete reason against was found.

- [ ] **Step 1: Write the hardening cases**

Append to `tests/admin_snapshots/test_fingerprints_db.py`:

```python
@pytest.mark.parametrize("statement, moved", [
    # a deletion moves its fingerprint even when nothing else changed
    ("DELETE FROM trades WHERE trade_id = 'C1'", {"trades"}),
    ("DELETE FROM plans WHERE plan_id = 'canc'", {"plans"}),
    ("DELETE FROM plans WHERE plan_id = 'part'", {"plans"}),
    ("DELETE FROM plans WHERE plan_id = 'pend'", set()),
    # PARTIAL and CLOSED plans: filled fields and whole terminal rows; updated_at alone never
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 91}'::jsonb WHERE plan_id = 'part'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"tp1\": 125}'::jsonb WHERE plan_id = 'part'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'clos'", {"plans"}),
    ("UPDATE plans SET updated_at = now() - interval '1 day' WHERE plan_id IN ('canc', 'clos', 'fill', 'part')",
     set()),
    # journal: whole rows, never updated_at
    ("UPDATE journal_entries SET updated_at = now() - interval '1 day'", set()),
    ("UPDATE journal_entries SET doc = doc || '{\"note\": \"edited\"}'::jsonb", {"journal"}),
    ("UPDATE journal_entries SET outcome = 'loss'", {"journal"}),
    ("DELETE FROM journal_entries", {"journal"}),
    # account: the config row and every balance-history point
    ("UPDATE account SET doc = doc || '{\"base_balance\": 5}'::jsonb", {"account"}),
    ("UPDATE account SET updated_at = now() - interval '1 day'", set()),
    ("UPDATE account_balance_history SET balance = 9000", {"account"}),
    ("INSERT INTO account_balance_history (ts, balance) VALUES ('2026-11-02T00:00:00+00:00', 10100)",
     {"account"}),
    ("DELETE FROM account_balance_history", {"account"}),
    # fx: rate, pair and day of a stored rate; a quote row's code, outcome and deletion
    ("UPDATE fx_daily_rates SET rate = 1.2", {"fx"}),
    ("UPDATE fx_daily_rates SET updated_at = now() - interval '1 day'", set()),
    ("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) VALUES ('7203.T', 'JPY', 'known', now())",
     {"fx"}),
    ("UPDATE quote_currencies SET code = NULL, outcome = 'unknown' WHERE symbol = 'SAP.DE'", {"fx"}),
    ("DELETE FROM quote_currencies", {"fx"}),
])
def test_every_input_table_moves_only_its_own_fingerprint(book, statement, moved):
    assert _moved(lambda: _sql(statement)) == moved


def test_read_all_on_a_callers_connection_equals_a_fresh_read(book):
    with engine.get_engine().connect() as conn:
        on_conn = fp.read_all(conn=conn)
    assert on_conn == fp.read_all()
    _sql("UPDATE account_balance_history SET balance = 9000")
    with engine.get_engine().connect() as conn:
        assert fp.read_all(conn=conn)["account"] != on_conn["account"]
```

Append to `tests/admin_snapshots/test_prebuilt_switch.py`:

```python
BODY_MODULES = ("swingbot/core/backtesting/instrument/stats.py", "swingbot/core/backtesting/registry.py",
                "swingbot/core/edge/strategy_soak.py", "swingbot/core/marketdata/daily_delta.py",
                "swingbot/core/marketdata/fx.py", "swingbot/core/marketdata/fx_convert.py",
                "swingbot/core/marketdata/fx_daily.py")


def test_code_token_hashes_the_modules_bodies_read_outside_the_code_dirs():
    paths = fp._code_paths(REPO)
    for rel in BODY_MODULES:
        assert (REPO / rel).is_file() and rel in paths, rel
```

- [ ] **Step 2: Run them**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_switch.py`
Expected: every new DB case PASSES against V250-11b's statement (they are hardening, not new behaviour); a failing DB case is a statement bug — fix `_READ_ALL`, never the case. The code-token pin FAILS on `swingbot/core/backtesting/instrument/stats.py`.

- [ ] **Step 3: Extend `CODE_FILES`**

In `swingbot/core/analytics/fingerprints.py`:

```python
CODE_FILES = ("VERSION.json", "swingbot/core/backtesting/validation_registry.json",
              "swingbot/core/backtesting/instrument/stats.py", "swingbot/core/backtesting/registry.py",
              "swingbot/core/edge/strategy_soak.py", "swingbot/core/marketdata/daily_delta.py",
              "swingbot/core/marketdata/fx.py", "swingbot/core/marketdata/fx_convert.py",
              "swingbot/core/marketdata/fx_daily.py")
```

Update the `code_token` docstring: `"""A hash of the files the prebuilt bodies depend on (core/analytics, core/tracking and CODE_FILES): an edit re-keys every view."""`. Run the Step 2 commands again: all PASS.

- [ ] **Step 4: Prove four mutants fail (nothing committed)**

Apply each edit to `_READ_ALL` alone, run `python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py`, confirm at least one case FAILS, then `git checkout -- swingbot/core/analytics/fingerprints.py` and re-apply Step 3:

1. In `ac`, replace `FROM account_balance_history b), '')` with `FROM account_balance_history b WHERE false), '')` — the balance-history cases fail.
2. In `pf`, replace `ANY(:filled)` with `ANY(:terminal)` — the PARTIAL and filled cases fail.
3. In `jn`, replace `(to_jsonb(j) - 'updated_at')` with `to_jsonb(j)` — the journal `updated_at` case fails.
4. In `fx`, replace `coalesce(q.code, '') || '/' || q.outcome` with `q.outcome` — the quote-code cases fail.

Record the four outcomes (case id that failed) in the commit message body.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/analytics/fingerprints.py tests/admin_snapshots/test_fingerprints_db.py tests/admin_snapshots/test_prebuilt_switch.py
git commit -m "test(v250): mutant-proof fingerprint cases; code token over the FX, bar, soak, badge and bootstrap modules (V250-11c)"
```

### Task V250-12b: Builds forget the FX memos first; no prebuilt body reads an open-trade field it does not fingerprint

**Model:** opus — a memo older than the fingerprint stores old-rate figures under the new key; the registry-wide field test is the last exactness gate before the poll ships.

**Files:**
- Modify: `swingbot/core/marketdata/fx.py` (new `reset_quote_memo`; memo reads by `.get`)
- Modify: `swingbot/core/marketdata/fx_daily.py` (`reset_memo` docstring only)
- Modify: `swingbot/core/analytics/prebuilt_views.py` (`build_view` first step)
- Test (modify; V250-12 creates it): `tests/admin_snapshots/test_prebuilt_views.py`
- Test (modify; V250-12 creates it): `tests/admin_snapshots/test_fingerprint_coverage.py`
- Modify: `tests/marketdata/test_fx.py`

**Interfaces:**
- Consumes: V250-11b `fingerprints.OPEN_TRADE_FIELDS`, `FINGERPRINTS` (with `open_trades`); V250-12 `prebuilt_views.views/build_view/ViewSpec`, the registry table (performance rows declare `open_trades`, cancel-precision declares `account`), and in its test modules `LIVE`, `_spec`, `KEYS`, the `book` fixture; existing `fx_daily.reset_memo()` (`core/marketdata/fx_daily.py:81`), `fx._quote_codes`, `fx._unknown_until` (`core/marketdata/fx.py:72-73`).
- Produces: `fx.reset_quote_memo() -> None` (forgets known and unknown quote codes); `build_view` calls `fx_daily.reset_memo()` then `fx.reset_quote_memo()` before its first `read()`. V250-13's worker and V250-14's poll call `build_view` unchanged.

Why (review finding 5, partner "Apply all"): `fx_daily` re-checks its table version only every `VERSION_CHECK_S = 60` s and `fx` holds an unknown quote code for `UNKNOWN_MEMO_S = 300` s (a known one for the process). After an FX insert the `fx` fingerprint moves at once while the memo still answers the old state, so a build could store old-rate figures under the new fingerprint, and the before/after check cannot see it (both reads agree). Forgetting both memos before `before` makes every build read the rows its fingerprint was taken from. The refresher builds one view at a time, so the extra cost is one `all_rates()` and one `get_many` per build. Other threads (the refresher's FX jobs) read the same dicts, so every read becomes one `.get` and no check-then-index pair survives a concurrent clear.

Decision A's registry half: V250-11b's field test covers `performance_body`; this task proves the same for every registered builder through the database, so a later body edit that reads an open-trade field fails here.

- [ ] **Step 1: Write the failing tests**

Append to `tests/marketdata/test_fx.py`:

```python
def test_reset_quote_memo_forgets_known_and_unknown_codes():
    fx._quote_codes["AAPL"] = "USD"
    fx._unknown_until["SAP.DE"] = float("inf")
    fx.reset_quote_memo()
    assert fx._quote_codes == {} and fx._unknown_until == {}


def test_a_memo_cleared_between_check_and_read_never_raises(monkeypatch):
    class Vanishing(dict):
        def __contains__(self, key):          # "in" says yes, the entry is already gone
            return True

    class NoRows:
        def get_many(self, keys):
            return {}
    monkeypatch.setattr(fx, "_quote_codes", Vanishing())
    monkeypatch.setattr(fx, "quote_currency_repo", lambda: NoRows())
    assert fx.stored_codes(["AAPL"]) == {"AAPL": None}
    assert fx.quote_currency_code("MSFT", fetch=False) is None
```

Append to `tests/admin_snapshots/test_prebuilt_views.py` (add `import sqlalchemy as sa`, `from swingbot.core.db import engine` and `from swingbot.core.marketdata import fx, fx_daily` to its imports):

```python
def _sql(statement):
    with engine.get_engine().begin() as conn:
        conn.execute(sa.text(statement))


@pytest.fixture
def fresh_memos():
    fx_daily.reset_memo()
    fx.reset_quote_memo()
    yield
    fx_daily.reset_memo()
    fx.reset_quote_memo()


def test_build_view_forgets_the_fx_memos_before_it_reads_the_fingerprints(monkeypatch):
    calls = []
    monkeypatch.setattr(fx_daily, "reset_memo", lambda: calls.append("fx_daily"))
    monkeypatch.setattr(fx, "reset_quote_memo", lambda: calls.append("fx"))

    def read():
        calls.append("read")
        return LIVE
    pv.build_view(_spec({"fx"}, {"v": 1}), read=read)
    assert calls == ["fx_daily", "fx", "read", "read"]


def test_a_build_reads_fx_rows_newer_than_the_memos(fresh_memos):
    def body():
        return {"rate": fx_daily.lookup("EUR", "USD", DAY), "code": fx.stored_codes(["SAP.DE"])["SAP.DE"]}
    assert body() == {"rate": None, "code": None}           # both memos now hold the empty state
    _sql("INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
         "VALUES ('EUR', 'USD', '2026-11-02', 1.1, '2026-10-30', now(), 'test')")
    _sql("INSERT INTO quote_currencies (symbol, code, outcome, checked_at) VALUES ('SAP.DE', 'EUR', 'known', now())")
    assert body() == {"rate": None, "code": None}           # inside 60 s / 300 s the memos still answer
    spec = pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset({"fx"}), build=body, cost_rank=1, scope=None)
    assert pv.build_view(spec).doc == {"rate": 1.1, "code": "EUR"}


def test_only_performance_declares_open_trades_and_cancel_precision_declares_account():
    specs = pv.views()
    assert {s.route for s in specs if "open_trades" in s.inputs} == {"analytics.performance"}
    assert all("open_trades" in s.inputs for s in specs if s.route == "analytics.performance")
    assert all(s.inputs == {"plans", "bars", "account"} for s in specs
               if s.route == "analytics.cancel_precision")
```

Append to `tests/admin_snapshots/test_fingerprint_coverage.py` (add `import datetime as dt`, `from swingbot.core.analytics import fingerprints as fp` and `from swingbot.core.tracking.performance import TradeLog` to its imports):

```python
#: TradeLog's name for a renamed trades column (performance._json_record).
_API = {"trade_id": "id"}
#: Written on an open trade by the scan, the trade monitor, the admin chart and the follow button.
_REQUOTE = {"near_close_alerted": True, "near_tp_since": "2026-10-28T20:00:00+00:00",
            "near_tp_snapshots": [["2026-10-28T20:00:00+00:00", 101.0]], "taken_by": [1],
            "trendline_fit": {"slope": 0.1}}
_BANKED = {"fraction": 0.5, "exit_price": 110.0, "r": 2.0, "closed_at": "2026-10-20T15:00:00+00:00"}


def _bump(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, list):
        return [*value, None]
    if isinstance(value, dict):
        return {**value, "~": 1}
    try:
        return (dt.datetime.fromisoformat(value) + dt.timedelta(days=1)).isoformat()
    except ValueError:
        return f"{value}~"


def _requoted(trade: dict, keep: set) -> dict:
    """Every field outside ``keep`` changed (id and status keep the row open), plus the requote fields."""
    fixed = keep | {"id", "status"}
    return {**{k: v if k in fixed or v is None else _bump(v) for k, v in trade.items()}, **_REQUOTE}


def _body(spec) -> dict:
    return {k: v for k, v in spec.build().items() if k != "generated_at"}


@pytest.mark.parametrize("key", KEYS)
def test_no_body_reads_an_open_trade_field_it_does_not_fingerprint(key, book):
    spec = next(s for s in pv.views() if s.key == key)
    declared = "open_trades" in spec.inputs
    keep = {_API.get(name, name) for name in fp.OPEN_TRADE_FIELDS} if declared else set()
    before = _body(spec)
    opened = [t for t in TradeLog()._all() if t["status"] == "open"]
    assert opened, "the golden book must hold open trades or this test proves nothing"
    rows = [_requoted(t, keep) for t in opened]
    if not declared:                         # opening a trade and banking a leg are open-trade events too
        rows.append({**opened[0], "id": "o-new", "legs": [dict(_BANKED)]})
    seed_store("trades", rows)
    assert _body(spec) == before, f"{key} reads an open-trade field it does not fingerprint"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_fx.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprint_coverage.py`
Expected: FAIL — `AttributeError: module ... fx has no attribute 'reset_quote_memo'`; `KeyError: 'AAPL'` from the check-then-index read; the memo-order test sees `["read", "read"]`; the newer-rows test gets `{"rate": None, "code": None}`. The open-trade field test should already PASS (V250-11b's facts); a failure names the view and is fixed by declaring `open_trades` on it in V250-12's registry — never by loosening the test.

- [ ] **Step 3: Implement**

`swingbot/core/marketdata/fx.py`, after `account_currency_code`:

```python
def reset_quote_memo() -> None:
    """Forget every remembered quote code, known and unknown (v250 V250-12b: a prebuilt build
    reads the store, never a memo older than its fingerprint). Every reader takes one .get,
    so a clear from another thread never raises."""
    _quote_codes.clear()
    _unknown_until.clear()
```

In `quote_currency_code`, replace `if key in _quote_codes:` / `return _quote_codes[key]` with `known = _quote_codes.get(key)` / `if known is not None:` / `return known`, and the tail `_quote_codes[key] = str(code)` / `return _quote_codes[key]` with `known = str(code)` / `_quote_codes[key] = known` / `return known`. In `stored_codes`, read once per key:

```python
    for key in dict.fromkeys(str(k or "").upper().strip() for k in keys):
        if not key:
            continue
        known = _quote_codes.get(key)
        if spot_metals.is_spot_metal(key):
            out[key] = SPOT_METAL_QUOTE   # same rule as quote_currency_code
        elif known is not None:
            out[key] = known
        elif _unknown_until.get(key, 0.0) > now:
            out[key] = None
        else:
            ask.append(key)
```

In `_ask_store`, `code = str(row["code"])`, `_quote_codes[key] = code`, `out[key] = code` (no read back). `fx_daily.reset_memo` docstring: `"""Forget the loaded table (tests, and v250 build_view before it reads its fingerprints)."""`.

`swingbot/core/analytics/prebuilt_views.py`: import `from swingbot.core.marketdata import fx, fx_daily`; add

```python
def _forget_fx_memos() -> None:
    """The FX memos may predate the fingerprint a build reads (60 s / 300 s): drop them first."""
    fx_daily.reset_memo()
    fx.reset_quote_memo()
```

and make it the first statement of `build_view`, before `with read_memo.scope():` and the first `read()`. Update `build_view`'s docstring step list with that step.

- [ ] **Step 4: Run the tests to verify they pass**

Run the three commands of Step 2, plus `python scripts/dev/testrun.py file tests/admin_snapshots/test_build_analytics.py` and `python scripts/dev/testrun.py file tests/admin_perf/test_analytics_goldens.py` (the golden routes convert money through the same memos).
Expected: all PASS. `python scripts/dev/complexity_gate.py` passes (`stored_codes` keeps its branch count).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/fx.py swingbot/core/marketdata/fx_daily.py tests/marketdata/test_fx.py
git commit -m "fix(v250): fx.reset_quote_memo; quote-code memo reads survive a concurrent clear (V250-12b)"
git add swingbot/core/analytics/prebuilt_views.py tests/admin_snapshots/test_prebuilt_views.py tests/admin_snapshots/test_fingerprint_coverage.py
git commit -m "fix(v250): builds forget the FX memos first; no body reads an unfingerprinted open-trade field (V250-12b)"
```
