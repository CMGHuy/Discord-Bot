# v250 — Part 4: fingerprints, the view registry and the refresher poll

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B1, § B2, § B6 (Fingerprint inputs, Build correctness, Load and rollback), § B7.1, .5, .6, .8, .9.
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 5, 6, 8, 9, 10, 18) bind every task here.

Tasks: V250-11 (fingerprint SQL and the switch), V250-12 (view registry, builders, snapshot keys), V250-13 (daily-bars signature row and the worker's stale discard), V250-14 (fingerprint poll on the refresher's inner tick). Created by earlier tasks and used here: `swingbot/core/analytics/view_bodies.py` (V250-8/9: `by_dimension_body`, `heat_grid_body`, `variance_band_body`, `exit_quality_body`, `cancel_precision_body`, `bar_loader`) and `swingbot/core/analytics/dashboard_ledger.py` (V250-10: `LEDGER_MODES`, `ledger_blocks`).

Three decisions this part takes inside the ledger's contracts (recorded for the controller):

1. **`combine` also hashes a code token.** Both containers run one image, but a deploy that changes a body without changing any data input would otherwise leave old-code rows with matching fingerprints. `fingerprints.code_token()` hashes `VERSION.json`, the badge registry JSON and every `.py` under `swingbot/core/analytics/` and `swingbot/core/tracking/`; it is part of every view fingerprint, never an entry of `FINGERPRINTS`.
2. **The `fx` fingerprint covers `fx_daily_rates` rows and `quote_currencies` `(symbol, code)` pairs** (the two tables `fx_convert.to_account_currency` reads with the refresher on), not only `fx_daily_rate_repo().version()`. `checked_at`/`retry_after` are left out so the refresher's re-checks of unknown symbols do not churn it.
3. **Preset scopes resolve on the Berlin date** (spec § B6). The SPA resolves `30d`/`90d`/`ytd` on the browser's UTC date (`analytics.store.ts` `presetRange`), so between Berlin midnight and UTC midnight a preset request does not equal the stored scope and takes the miss path: exact, just not fast for that hour.

---

# Phase B — fingerprints, registry and refresher

### Task V250-11: Fingerprints in SQL and the `ADMIN_PREBUILT_VIEWS` switch

**Model:** opus — one SQL statement carries the whole Phase B exactness guarantee.

**Review amendment (V250-11 task review, 2026-11-30):** done at `c87aa944`, tests in `tests/admin_snapshots/`; not re-run. The fixes are V250-11b and V250-11c (Part 4b); spec § B7.14, Handoff 24.

**Files:**
- Create: `swingbot/core/analytics/fingerprints.py`
- Modify: `swingbot/config.py` (Field after `ADMIN_STORE_SNAPSHOT` ~:1078; options dict ~:1832; `_MODE_FALLBACK` ~:1839)
- Modify: `.env.example` (after `ADMIN_STORE_SNAPSHOT=on`, ~line 560)
- Modify: `swingbot/core/db/schema.py` (`PROMOTION_REASONS["admin_snapshots"]["inputs"]` reason text only, ~line 779)
- Test: `tests/analytics/test_fingerprints_db.py` (create), `tests/analytics/test_prebuilt_switch.py` (create)

**Interfaces:**
- Consumes: `PlanStatus` (`core/planning/plan_types.py:6`), `fx_convert.berlin_today()` (`core/marketdata/fx_convert.py:40`), `engine.get_engine()`, frozen `BookScope` (`core/analytics/scope.py:30`).
- Produces (ledger contract, V250-12..18): `FINGERPRINTS`, `read_all(*, conn=None) -> dict[str, str]`, `combine(inputs: Iterable[str], live: Mapping[str, str], scope_token: str = "") -> str`, `scope_token(scope: BookScope | None, *, berlin_date: str) -> str`, `equity_samples_fp(sources: tuple[str, ...], *, conn=None) -> str` (V250-18), `FILLED_PLAN_FIELDS`, `CONFIG_KEYS`, `prebuilt_on() -> bool`; plus `BARS_ROW_KEY = "sig.daily_bars"` (V250-12 pins it equal to `admin_refresh.SIG_DAILY_BARS`), `code_token() -> str`, `FP_LEN = 16`. Semantics in Step 5.

Rules (Handoff 6, spec § B6, B7.1, B7.8): trades = whole rows with `status <> 'open'` minus `updated_at` (never `max(updated_at)`: V218-1); plans = whole `CLOSED`/`CANCELLED` rows plus `FILLED_PLAN_FIELDS` of `ACTIVE`/`PARTIAL` rows (statuses bound from `PlanStatus`); journal = whole rows; account = `account` + `account_balance_history` rows + `CONFIG_KEYS` values. FX: part header, decision 2. An empty table still has a stable value.

- [ ] **Step 0: Sync the replica and confirm the status spelling**

Run `/replicate-prod-db`, then read-only on the replica: `SELECT DISTINCT status FROM plans` must be a subset of `ACTIVE, CANCELLED, CLOSED, PARTIAL, PENDING` and `SELECT DISTINCT status FROM trades` of `closed, loss, open, win`. Anything else: return `BLOCKED:` with both lists.

- [ ] **Step 1: Write the failing switch tests**

`tests/analytics/test_prebuilt_switch.py` (pattern: `tests/test_config_v218_keys.py`):

```python
"""v250 V250-11: the ADMIN_PREBUILT_VIEWS rollback switch and the derived field lists."""
import inspect
import pathlib
import re

from swingbot import config
from swingbot.core.analytics import fingerprints as fp

REPO = pathlib.Path(__file__).resolve().parents[2]
ATTR = "ADMIN_PREBUILT_VIEWS"


def _field():
    return next(f for f in config.FIELDS if f.attr == ATTR)


def test_is_a_hot_reloadable_admin_ui_on_off_select_after_the_store_snapshot():
    field = _field()
    assert (field.key, field.section, field.type, field.default) == (ATTR, "Admin UI", "select", "on")
    assert [o[0] if isinstance(o, (tuple, list)) else o for o in field.options] == ["on", "off"]
    assert field.hot_reloadable is True
    assert field.help.startswith("v250. ")
    attrs = [f.attr for f in config.FIELDS]
    assert attrs.index(ATTR) == attrs.index("ADMIN_STORE_SNAPSHOT") + 1


def test_a_typo_falls_back_to_on_and_off_is_case_blind():
    assert config._cast(_field(), "OFF") == "off"
    assert config._cast(_field(), "maybe") == "on"


def test_env_example_lists_it_with_its_default():
    assert f"\n{ATTR}=on\n" in (REPO / ".env.example").read_text(encoding="utf-8")


def test_prebuilt_on_reads_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, ATTR, "on")
    assert fp.prebuilt_on() is True
    monkeypatch.setattr(config, ATTR, "off")
    assert fp.prebuilt_on() is False


def test_config_keys_cover_every_setting_the_account_defaults_read():
    from swingbot.core.planning import account
    read = set(re.findall(r"app_config\.([A-Z_]+)", inspect.getsource(account.load_account_config)))
    assert read <= set(fp.CONFIG_KEYS)
    assert {"CURRENCY_SYMBOL", "ALPACA_ENABLED"} <= set(fp.CONFIG_KEYS)
    assert list(fp.CONFIG_KEYS) == sorted(fp.CONFIG_KEYS)
    assert all(hasattr(config, name) for name in fp.CONFIG_KEYS)


def _perturb(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    return f"{value}~"


def test_filled_plan_fields_cover_what_filled_rows_reads():
    """Perturb every field outside FILLED_PLAN_FIELDS on a filled plan: the rows never move."""
    from swingbot.core.analytics import cancel_rows
    from swingbot.core.planning.plan_engine import plan_to_dict
    from tests.analytics.test_cancel_rows import _filled, _frame, _loader
    base = plan_to_dict(_filled())
    loader = _loader(_frame())
    want = cancel_rows.filled_rows([base], loader)
    for key, value in base.items():
        if key in fp.FILLED_PLAN_FIELDS or value is None or isinstance(value, (list, dict)):
            continue
        try:
            got = cancel_rows.filled_rows([{**base, key: _perturb(value)}], loader)
        except Exception as exc:            # a crash means the field is read
            raise AssertionError(f"filled_rows reads {key!r}: {exc!r}") from exc
        assert got == want, f"filled_rows reads {key!r}; add it to FILLED_PLAN_FIELDS"
```

- [ ] **Step 2: Write the failing DB tests**

`tests/analytics/test_fingerprints_db.py`. Seeds go through `tests.store_seed.seed_store` (per-test DB cleanup is the suite's autouse fixture, as `tests/analytics/test_journal_db.py` relies on); mutations are raw SQL so `updated_at` and the status filters are exercised exactly.

```python
"""v250 V250-11: each fingerprint moves with exactly the inputs it covers (spec B1/B6, B7.1, B7.8)."""
import datetime as dt

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics.journal import JournalStore
from swingbot.core.analytics.scope import BookScope
from swingbot.core.db import engine
from swingbot.core.marketdata import fx_convert
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin_snapshots.golden_book import _closed, _open_trades
from tests.analytics.test_cancel_rows import LONG, _cancelled, _filled
from tests.planning.test_plan_engine_model import _plan
from tests.store_seed import seed_store

OPENED = dt.datetime(2026, 9, 1, 15, 0, tzinfo=dt.timezone.utc)


def _with_id(plan, plan_id):
    plan.plan_id = plan_id
    return plan_to_dict(plan)


@pytest.fixture
def book(monkeypatch):
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: dt.date(2026, 11, 2))
    seed_store("trades", _open_trades() + [_closed("C1", "AAPL", OPENED, True, "main")])
    seed_store("plans", [_with_id(_plan(**LONG), "pend"), _with_id(_cancelled(), "canc"),
                         _with_id(_filled(), "fill")])


def _sql(statement, **params):
    with engine.get_engine().begin() as conn:
        conn.execute(sa.text(statement), params)


def _moved(mutate) -> set[str]:
    before = fp.read_all()
    mutate()
    after = fp.read_all()
    return {name for name in fp.FINGERPRINTS if before[name] != after[name]}


def test_read_all_is_one_statement_and_names_every_fingerprint(book):
    seen = []

    def listener(conn, cursor, statement, *rest):
        seen.append(statement)
    sa.event.listen(engine.get_engine(), "before_cursor_execute", listener)
    try:
        live = fp.read_all()
    finally:
        sa.event.remove(engine.get_engine(), "before_cursor_execute", listener)
    assert len(seen) == 1
    assert tuple(live) == fp.FINGERPRINTS
    assert live["bars"] == "none" and live["berlin_date"] == "2026-11-02"


@pytest.mark.parametrize("statement, moved", [
    ("UPDATE trades SET doc = doc || '{\"near_tp\": 1}'::jsonb WHERE status = 'open'", set()),
    ("UPDATE trades SET updated_at = now() - interval '1 day' WHERE status <> 'open'", set()),
    ("UPDATE trades SET doc = doc || '{\"exit_reason\": \"x\"}'::jsonb WHERE status <> 'open'", {"trades"}),
    ("UPDATE plans SET doc = doc || '{\"trigger_price\": 1}'::jsonb WHERE plan_id = 'pend'", set()),
    ("UPDATE plans SET doc = doc || '{\"note\": \"requote\"}'::jsonb WHERE plan_id = 'fill'", set()),
    ("UPDATE plans SET doc = doc || '{\"stop_loss\": 90}'::jsonb WHERE plan_id = 'fill'", {"plans"}),
    ("UPDATE plans SET doc = doc || '{\"note\": \"x\"}'::jsonb WHERE plan_id = 'canc'", {"plans"}),
    ("UPDATE quote_currencies SET checked_at = now()", set()),
])
def test_requotes_move_nothing_and_closed_inputs_move_their_fingerprint(book, statement, moved):
    assert _moved(lambda: _sql(statement)) == moved


def test_journal_account_config_fx_bars_and_date_each_move_only_themselves(book, monkeypatch):
    assert _moved(lambda: JournalStore().add({"trade_id": "C1", "strategy": "RSI", "outcome": "win",
                                              "closed_at": "2026-09-03T15:00:00+00:00"})) == {"journal"}
    assert _moved(lambda: monkeypatch.setattr(config, "ACCOUNT_BALANCE", 12345.0)) == {"account"}
    assert _moved(lambda: _sql(
        "INSERT INTO fx_daily_rates (base, account, day, rate, bar_date, snapped_at, source) "
        "VALUES ('EUR', 'USD', '2026-11-02', 1.1, '2026-10-30', now(), 'test')")) == {"fx"}
    assert _moved(lambda: _sql(
        "INSERT INTO admin_snapshots (key, computed_at, inputs, doc) "
        "VALUES (:k, now(), '{\"signature\": \"abc\"}'::jsonb, '{}'::jsonb)", k=fp.BARS_ROW_KEY)) == {"bars"}
    assert fp.read_all()["bars"] == "abc"
    assert _moved(lambda: monkeypatch.setattr(fx_convert, "berlin_today",
                                              lambda: dt.date(2026, 11, 3))) == {"berlin_date"}


def test_combine_reads_only_the_declared_inputs_and_the_scope(book):
    live = fp.read_all()
    key = fp.combine({"trades"}, live)
    assert len(key) == fp.FP_LEN and key == fp.combine(["trades"], {**live, "journal": "other"})
    assert key != fp.combine({"trades"}, {**live, "trades": "other"})
    assert key != fp.combine({"trades"}, live, "scope")
    with pytest.raises(ValueError):
        fp.combine({"quotes"}, live)


def test_combine_changes_with_the_code_token(book, monkeypatch):
    live = fp.read_all()
    before = fp.combine({"trades"}, live)
    monkeypatch.setattr(fp, "code_token", lambda: "another-build")
    assert fp.combine({"trades"}, live) != before


def test_scope_token_carries_the_berlin_date_only_for_a_dated_window():
    assert fp.scope_token(None, berlin_date="2026-11-02") == ""
    assert fp.scope_token(BookScope(), berlin_date="a") == fp.scope_token(BookScope(), berlin_date="b")
    dated = BookScope(start="2026-10-04", end="2026-11-02", ledger="weak")
    assert fp.scope_token(dated, berlin_date="2026-11-02") != fp.scope_token(dated, berlin_date="2026-11-03")
    assert fp.scope_token(dated, berlin_date="d") != fp.scope_token(BookScope(ledger="weak"), berlin_date="d")


def test_equity_samples_fp_moves_on_an_update_of_its_sources_only(book):
    def insert(source, at):
        _sql("INSERT INTO equity_samples (at, realized_balance, unrealized_pnl, equity, open_n, skipped_n, "
             "source, kind) VALUES (:at, 1000, 0, 1000, 0, 0, :s, 'sample')", at=at, s=source)
    insert("live", "2026-11-02T15:00:00+00:00")
    before = fp.equity_samples_fp(("live",))
    insert("backfill", "2026-10-01T15:00:00+00:00")
    assert fp.equity_samples_fp(("live",)) == before
    _sql("UPDATE equity_samples SET open_notional = 5 WHERE source = 'live'")     # same count
    assert fp.equity_samples_fp(("live",)) != before


def test_code_token_follows_a_body_module_edit(tmp_path, monkeypatch):
    (tmp_path / "swingbot/core/analytics").mkdir(parents=True)
    body = tmp_path / "swingbot/core/analytics/view_bodies.py"
    body.write_text("A = 1\n", encoding="utf-8")
    monkeypatch.setattr(config, "_PROJECT_ROOT", str(tmp_path))
    fp.code_token.cache_clear()
    first = fp.code_token()
    body.write_text("A = 2\n", encoding="utf-8")
    fp.code_token.cache_clear()
    assert fp.code_token() != first
    fp.code_token.cache_clear()
```

Helpers exist: `golden_book.py:71,86`, `test_cancel_rows.py:19-41`.

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/analytics/test_prebuilt_switch.py` and `python scripts/dev/testrun.py file tests/analytics/test_fingerprints_db.py`
Expected: FAIL — `ModuleNotFoundError: swingbot.core.analytics.fingerprints`, no `ADMIN_PREBUILT_VIEWS` Field.

- [ ] **Step 4: Add the switch**

`swingbot/config.py`, right after the `ADMIN_STORE_SNAPSHOT` Field:

```python
    Field("ADMIN_PREBUILT_VIEWS", "ADMIN_PREBUILT_VIEWS", "Admin UI", "Admin prebuilt views",
          type="select", default="on", options=["on", "off"],
          help="v250. 'on' = the refresher stores the common Analytics views, rebuilt when their "
               "inputs change; the admin serves one only while its fingerprint equals the live data. "
               "'off' = every request computes, as before v250. Read at call time: no restart."),
```

Add `"ADMIN_PREBUILT_VIEWS": ("on", "off"),` to the mode-options dict and `"ADMIN_PREBUILT_VIEWS": "on"` to `_MODE_FALLBACK`. In `.env.example`, after `ADMIN_STORE_SNAPSHOT=on`:

```
# v250: 'off' stops the refresher's prebuilt Analytics/Dashboard views and the admin's stored-view reads (rollback switch).
ADMIN_PREBUILT_VIEWS=on
```

`schema.py` reason text for `admin_snapshots.inputs`: `"recorded inputs (quotes, FX, bar fingerprints, thresholds, code version; v250 prebuilt views add fingerprint and fingerprints), apart from doc"`.

- [ ] **Step 5: Write `swingbot/core/analytics/fingerprints.py`**

Docstring: the Rules paragraph; imports nothing from `swingbot.admin`/`swingbot.refresher`. Constants:

```python
FINGERPRINTS = ("trades", "plans", "journal", "account", "fx", "bars", "berlin_date")
FP_LEN = 16
BARS_ROW_KEY = "sig.daily_bars"
TERMINAL_PLAN_STATUSES = (PlanStatus.CLOSED, PlanStatus.CANCELLED)
FILLED_PLAN_STATUSES = (PlanStatus.ACTIVE, PlanStatus.PARTIAL)
#: What cancel_rows.filled_rows reads of a filled plan (pinned by test_prebuilt_switch).
FILLED_PLAN_FIELDS = ("badge", "created_at", "direction", "horizon_key", "origin", "plan_id", "source",
                      "status", "status_history", "stop_ceiling_pct", "stop_loss", "strategy", "ticker",
                      "tp1", "trigger_price")
#: Settings a prebuilt body reads: account defaults, account currency, bar basis.
CONFIG_KEYS = ("ACCOUNT_BALANCE", "ALPACA_ENABLED", "CURRENCY_SYMBOL", "MAX_OPEN_POSITIONS",
               "MAX_POSITION_SIZE_PCT", "MAX_POSITION_VALUE_ABSOLUTE", "MAX_RISK_AMOUNT_ABSOLUTE",
               "POSITION_SIZE_PCT_OF_ACCOUNT", "POSITION_SIZING_MODE", "RISK_PER_TRADE_PCT")
CODE_FILES = ("VERSION.json", "swingbot/core/backtesting/validation_registry.json")
CODE_DIRS = ("swingbot/core/analytics", "swingbot/core/tracking")
```

The one statement (module-level `sa.text`, bound with `terminal`, `filled`, `fields`, `bars_key`; pass Python lists so psycopg sends arrays):

```sql
WITH tr AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(t) - 'updated_at')::text, '|'
                ORDER BY t.trade_id), '')) AS h FROM trades t WHERE t.status <> 'open'),
     pt AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(p) - 'updated_at')::text, '|'
                ORDER BY p.plan_id), '')) AS h FROM plans p WHERE p.status = ANY(:terminal)),
     pf AS (SELECT count(*) AS n, md5(coalesce(string_agg(
                (SELECT coalesce(jsonb_object_agg(e.key, e.value), '{}'::jsonb)
                   FROM jsonb_each((to_jsonb(p) - 'doc' - 'updated_at' - 'id') || p.doc) e
                  WHERE e.key = ANY(:fields))::text, '|' ORDER BY p.plan_id), '')) AS h
              FROM plans p WHERE p.status = ANY(:filled)),
     jn AS (SELECT count(*) AS n, md5(coalesce(string_agg((to_jsonb(j) - 'updated_at')::text, '|'
                ORDER BY j.trade_id), '')) AS h FROM journal_entries j),
     ac AS (SELECT md5(coalesce((SELECT string_agg((to_jsonb(a) - 'updated_at')::text, '|' ORDER BY a.key)
                                   FROM account a), '') || '#' ||
                       coalesce((SELECT string_agg((to_jsonb(b) - 'updated_at')::text, '|' ORDER BY b.ts)
                                   FROM account_balance_history b), '')) AS h),
     fx AS (SELECT md5(coalesce((SELECT string_agg(r.base || '/' || r.account || '/' || r.day::text || '='
                                   || r.rate::text, '|' ORDER BY r.base, r.account, r.day)
                                   FROM fx_daily_rates r), '') || '#' ||
                       coalesce((SELECT string_agg(q.symbol || '=' || coalesce(q.code, ''), '|'
                                   ORDER BY q.symbol) FROM quote_currencies q), '')) AS h)
SELECT tr.n, tr.h, pt.n, pt.h, pf.n, pf.h, jn.n, jn.h, ac.h, fx.h,
       (SELECT s.inputs ->> 'signature' FROM admin_snapshots s WHERE s.key = :bars_key) AS bars
  FROM tr, pt, pf, jn, ac, fx
```

Functions (each well under complexity 15):

- `prebuilt_on() -> bool`: `str(getattr(config, "ADMIN_PREBUILT_VIEWS", "on")).lower() == "on"`.
- `_config_json() -> str`: `json.dumps({k: getattr(config, k, None) for k in CONFIG_KEYS}, sort_keys=True, default=str)`.
- `read_all(*, conn=None) -> dict[str, str]`: run it (on `conn`, else a fresh connection), map the row to `{"trades": f"{n}:{h}", "plans": f"{n}:{h}/{n}:{h}", "journal": f"{n}:{h}", "account": md5(ac_h + "#" + _config_json()), "fx": fx_h, "bars": bars or "none", "berlin_date": fx_convert.berlin_today().isoformat()}` in `FINGERPRINTS` order. Errors propagate.
- `code_token() -> str`: `functools.cache`; sha256 fed, in sorted relative-path order, with each `CODE_FILES` file and every `*.py` under `CODE_DIRS` (recursive, `__pycache__` skipped), paths relative to `config._PROJECT_ROOT`, as `path + "\0" + bytes`; a missing file feeds `path + "\0missing"`. First `FP_LEN` hex chars.
- `combine(inputs, live, scope_token="") -> str`: names = `sorted(set(inputs))`; `ValueError(f"unknown fingerprint {name!r}")` for a name outside `FINGERPRINTS`; sha256 over `"\n".join([f"{n}={live[n]}" for n in names] + [f"scope={scope_token}", f"code={code_token()}"])`, first `FP_LEN` chars.
- `scope_token(scope, *, berlin_date) -> str`: `""` for `None`; else `json.dumps(dataclasses.asdict(scope), sort_keys=True)`, plus `"@" + berlin_date` when `scope.start or scope.end`.
- `equity_samples_fp(sources, *, conn=None) -> str`: `SELECT count(*), md5(coalesce(string_agg((to_jsonb(s) - 'updated_at')::text, '|' ORDER BY s.id), '')) FROM equity_samples s WHERE s.source = ANY(:sources)` → `f"{n}:{h}"`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/analytics/test_prebuilt_switch.py`, `python scripts/dev/testrun.py file tests/analytics/test_fingerprints_db.py`, `python scripts/dev/testrun.py file tests/test_config_v218_keys.py`, `python -m pytest tests/infra/test_env_example_sync.py tests/db/test_schema_contract.py -q`
Expected: all PASS. A field named by the filled-fields test is added to `FILLED_PLAN_FIELDS` (wider only rebuilds more often). `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 7: Commit**

```bash
git add swingbot/config.py .env.example swingbot/core/db/schema.py tests/analytics/test_prebuilt_switch.py
git commit -m "feat(v250): ADMIN_PREBUILT_VIEWS rollback switch"
git add swingbot/core/analytics/fingerprints.py tests/analytics/test_fingerprints_db.py
git commit -m "feat(v250): one-statement fingerprints over the inputs of prebuilt views"
```

### Task V250-12: View registry, builders and snapshot keys

**Model:** opus — a wrong declared input serves a wrong figure.

**Files:**
- Create: `swingbot/core/analytics/prebuilt_views.py`
- Modify: `swingbot/core/analytics/admin_snapshots.py` (`SNAPSHOT_ROUTES` :43, `builders()` :236, new `_view_builders()`)
- Modify: `swingbot/core/marketdata/shared/admin_refresh.py` (`_SNAPSHOT_KEY` :84, new `PRESETS`, `_DIMS`, `_MODES`, `SIG_DAILY_BARS`, `view_key`)
- Modify: `docs/superpowers/results/2026-10-29-v204-measure-first.md` (verdict lines for the new routes, Handoff 8)
- Test: `tests/admin_snapshots/test_build_analytics.py` (modify), `tests/admin_snapshots/test_prebuilt_views.py` (create), `tests/admin_snapshots/test_fingerprint_coverage.py` (create)

**Interfaces:**
- Consumes: V250-11/11b/11c `fingerprints` (`FINGERPRINTS` includes `open_trades`); V250-8/9 `view_bodies` bodies; V250-10 `dashboard_ledger.ledger_blocks/LEDGER_MODES`; existing `page_bodies.performance_body/equity_curve_body`, `admin_snapshots.SnapshotResult/build_inputs/_ledger_inputs/_now`, `read_memo.scope()`.
- Produces (ledger contract; V250-13..17 rely on it):
  - `ViewSpec(key: str, route: str, variant: str, inputs: frozenset[str], build: Callable[[], dict], cost_rank: int, scope: BookScope | None)`, frozen; `build` is `field(compare=False)`.
  - `views() -> list[ViewSpec]` — cheapest first (stable sort on `cost_rank`); `[]` when `prebuilt_on()` is false; only routes in `admin_snapshots.SNAPSHOT_ROUTES`.
  - `view_for(route: str, *, scope: BookScope | None = None, variant: str = "") -> ViewSpec | None` — first spec with equal `route` and `scope` and, if `variant` is non-empty, equal `variant`. Performance/equity-curve: the parsed scope alone identifies the view; by-dimension passes `variant=dim`; the Dashboard `variant=mode`, `scope=None`.
  - `build_view(spec: ViewSpec, *, read=fingerprints.read_all) -> SnapshotResult`; `class StaleBuild(Exception)` with `.key: str`, `.moved: tuple[str, ...]`.
  - `CANCEL_PRECISION_PREBUILT: bool` = `"analytics.cancel_precision" in admin_snapshots.SNAPSHOT_ROUTES`.
  - `admin_refresh.view_key(route: str, variant: str = "") -> str` (`ValueError` unless `is_snapshot_key`), `admin_refresh.SIG_DAILY_BARS = "sig.daily_bars"`, `admin_refresh.PRESETS = ("30d", "90d", "ytd")`.

The registry (Handoff 8 keys; inputs are spec § B1 per view, Handoff 18 builders):

| Route (`ViewSpec.route`) | Variants → key | Scope | Inputs | Build | Rank |
|---|---|---|---|---|---|
| `dashboard.ledger` | `active`/`today`/`all` → `dashboard.ledger:<mode>` | `None` | trades, fx, berlin_date | `partial(dashboard_ledger.ledger_blocks, mode)` | 10 |
| `analytics.heat_grid` | `""` → `analytics.heat_grid` | `BookScope()` | trades | `partial(view_bodies.heat_grid_body, BookScope())` | 20 |
| `analytics.by_dimension` | `horizon`/`direction`/`dow` | `BookScope()` | trades, fx | `partial(view_bodies.by_dimension_body, BookScope(), dim)` | 30 |
| `analytics.by_dimension` | `strategy` | `BookScope()` | trades, fx, plans, berlin_date | same, `"strategy"` | 40 |
| `analytics.exit_quality` | `""` | `BookScope()` | trades, journal | `view_bodies.exit_quality_body` | 50 |
| `analytics.equity_curve` | `<ledger>` → `analytics.equity_curve:<ledger>` | `BookScope(ledger=l)` | trades, account, fx | `partial(page_bodies.equity_curve_body, scope)` | 60 |
| `analytics.equity_curve` | `<ledger>:<preset>` | `preset_scope(l, p, day)` | + berlin_date | same | 61 |
| `analytics.performance` | `<ledger>` | `BookScope(ledger=l)` | trades, open_trades, account, fx | `partial(page_bodies.performance_body, scope)` | 70 |
| `analytics.performance` | `<ledger>:<preset>` | `preset_scope(l, p, day)` | + berlin_date | same | 71 |
| `analytics.variance_band` | `""` | `None` | trades | `view_bodies.variance_band_body` | 80 |
| `analytics.cancel_precision` | `""` (only if `CANCEL_PRECISION_PREBUILT`) | `None` | plans, bars, account | `_cancel_precision` | 90 |

Review amendment (2026-11-30): performance declares `open_trades`, cancel-precision `account`; V250-12b adds the FX-memo reset and the tests (Part 4b, Handoff 24).

Ledgers: `scope.LEDGERS`; presets: `admin_refresh.PRESETS`; `day = fx_convert.berlin_today()` once per `views()` call. `preset_scope(ledger, preset, day) -> BookScope`: `30d` → `start = day - 29 days`, `90d` → `day - 89 days`, `ytd` → `f"{day.year}-01-01"`; `end = day.isoformat()` (the SPA's `presetRange` arithmetic). `by_dimension:strategy` declares `berlin_date` because badge decay is date-relative (`registry.decay_for`). `_cancel_precision()` returns `view_bodies.cancel_precision_body(generated_at=admin_snapshots._now().isoformat())`.

**Cancel-precision membership (Handoff 5).** Spec `## Results (Phase A)` line `filled-plans churn:` (V250-2b): `no` → `analytics.cancel_precision` joins `SNAPSHOT_ROUTES`, verdict `snapshot`; `yes` → left out, verdict `request`. `non-open trades churn: yes`, or no verdict line yet → `BLOCKED:`.

- [ ] **Step 1: Write the failing registry tests**

`tests/admin_snapshots/test_prebuilt_views.py`:

```python
"""v250 V250-12: the prebuilt view registry, its keys and the build stamp (spec B2, B6, B7)."""
import datetime as dt

import pytest

from swingbot import config
from swingbot.core.analytics import aggregate, dashboard_ledger
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics.scope import BookScope
from swingbot.core.marketdata import fx_convert
from swingbot.core.marketdata.shared import admin_refresh as ar

DAY = dt.date(2026, 11, 2)
LIVE = {**{n: f"{n}-1" for n in fp.FINGERPRINTS}, "berlin_date": DAY.isoformat()}


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    monkeypatch.setattr(fx_convert, "berlin_today", lambda: DAY)


def _expected_keys():
    ledgers = ("main", "weak", "both")
    keys = [f"dashboard.ledger:{m}" for m in ("active", "today", "all")]
    keys += ["analytics.heat_grid", *[f"analytics.by_dimension:{d}" for d in ("horizon", "direction", "dow")],
             "analytics.by_dimension:strategy", "analytics.exit_quality"]
    for route in ("analytics.equity_curve", "analytics.performance"):
        keys += [f"{route}:{l}" for l in ledgers]
        keys += [f"{route}:{l}:{p}" for l in ledgers for p in ("30d", "90d", "ytd")]
    keys.append("analytics.variance_band")
    return keys + (["analytics.cancel_precision"] if pv.CANCEL_PRECISION_PREBUILT else [])


def test_registry_holds_exactly_the_spec_views_cheapest_first():
    specs = pv.views()
    assert [s.key for s in specs] == _expected_keys()
    assert [s.cost_rank for s in specs] == sorted(s.cost_rank for s in specs)
    assert all(ar.is_snapshot_key(s.key) and s.inputs <= set(fp.FINGERPRINTS) for s in specs)
    by_key = {s.key: s for s in specs}
    assert by_key["analytics.by_dimension:strategy"].inputs == {"trades", "fx", "plans", "berlin_date"}
    assert by_key["analytics.performance:weak:30d"].inputs == {"trades", "open_trades", "account", "fx",
                                                               "berlin_date"}
    assert by_key["dashboard.ledger:today"].scope is None


def test_the_switch_off_empties_the_registry(monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off")
    assert pv.views() == []


def test_preset_scopes_resolve_on_the_berlin_date():
    assert pv.preset_scope("main", "30d", DAY) == BookScope(start="2026-10-04", end="2026-11-02")
    assert pv.preset_scope("weak", "90d", DAY) == BookScope(start="2026-08-05", end="2026-11-02", ledger="weak")
    assert pv.preset_scope("both", "ytd", DAY) == BookScope(start="2026-01-01", end="2026-11-02", ledger="both")


def test_view_for_matches_route_scope_and_variant():
    assert pv.view_for("analytics.performance", scope=BookScope(ledger="weak")).key == "analytics.performance:weak"
    dated = BookScope(start="2026-10-04", end="2026-11-02")
    assert pv.view_for("analytics.equity_curve", scope=dated).key == "analytics.equity_curve:main:30d"
    assert pv.view_for("analytics.by_dimension", scope=BookScope(), variant="dow").key == "analytics.by_dimension:dow"
    assert pv.view_for("dashboard.ledger", variant="all").key == "dashboard.ledger:all"
    assert pv.view_for("analytics.performance", scope=BookScope(strategy="RSI")) is None
    assert pv.view_for("analytics.partials", scope=BookScope()) is None


def _spec(inputs, doc):
    return pv.ViewSpec(key="analytics.heat_grid", route="analytics.heat_grid", variant="",
                       inputs=frozenset(inputs), build=lambda: dict(doc), cost_rank=1, scope=None)


def _reads(*seq):
    it = iter(seq)
    return lambda: next(it)


def test_build_view_stamps_the_fingerprint_and_the_build_time():
    spec = _spec({"journal", "bars"}, {"generated_at": "clock", "v": 1})
    res = pv.build_view(spec, read=_reads(LIVE, LIVE))
    assert res.inputs["fingerprint"] == fp.combine(spec.inputs, LIVE, "")
    assert res.inputs["fingerprints"] == {"bars": "bars-1", "journal": "journal-1"}
    assert res.inputs["tickers"] == [] and res.inputs["view"] == "analytics.heat_grid"
    assert res.doc == {"generated_at": res.inputs["computed_at"], "v": 1}
    assert res.stale_inputs is False


def test_a_build_whose_declared_input_moved_is_discarded_and_an_undeclared_one_is_ignored():
    spec = _spec({"journal"}, {"v": 1})
    with pytest.raises(pv.StaleBuild) as caught:
        pv.build_view(spec, read=_reads(LIVE, {**LIVE, "journal": "journal-2"}))
    assert (caught.value.key, caught.value.moved) == ("analytics.heat_grid", ("journal",))
    assert pv.build_view(spec, read=_reads(LIVE, {**LIVE, "plans": "plans-2"})).doc == {"v": 1}


def test_keys_and_restated_vocabularies():
    assert ar.SIG_DAILY_BARS == fp.BARS_ROW_KEY and ar.is_snapshot_key(ar.SIG_DAILY_BARS)
    assert set(ar._DIMS) <= set(aggregate.DIMENSIONS)
    assert ar._MODES == dashboard_ledger.LEDGER_MODES and ar.PRESETS == ("30d", "90d", "ytd")
    assert ar.view_key("analytics.performance", "main:ytd") == "analytics.performance:main:ytd"
    assert ar.view_key("analytics.variance_band") == "analytics.variance_band"
    for bad in (("analytics.by_dimension", "tier"), ("dashboard.ledger", "range"),
                ("analytics.performance", "main:7d"), ("analytics.partials", "")):
        with pytest.raises(ValueError):
            ar.view_key(*bad)
```

- [ ] **Step 2: Write the failing coverage test**

`tests/admin_snapshots/test_fingerprint_coverage.py` (spec § B6 recording fake): SQL tables map to inputs, FX/bar/clock seams are wrapped; an unknown table records as `table:<name>`, which no view declares.

```python
"""v250 V250-12: every prebuilt builder reads only what its ViewSpec declares (spec B6 coverage)."""
import contextlib
import re

import pytest
import sqlalchemy as sa

from swingbot import config
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics.journal import JournalStore
from swingbot.core.db import engine
from swingbot.core.infra import read_memo
from swingbot.core.marketdata import daily_delta, fx, fx_convert
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.admin_snapshots.golden_book import (  # noqa: F401
    _clear_login_limiter, admin_app, client, golden_book)
from tests.analytics.test_cancel_rows import _cancelled, _filled
from tests.store_seed import seed_store

TABLE_INPUTS = {"trades": "trades", "plans": "plans", "journal_entries": "journal", "account": "account",
                "account_balance_history": "account", "fx_daily_rates": "fx", "quote_currencies": "fx"}
SEAMS = ((fx, "fx_rate", "fx"), (fx, "quote_currency_code", "fx"), (fx, "stored_codes", "fx"),
         (daily_delta, "read_daily", "bars"), (fx_convert, "berlin_today", "berlin_date"))
_TABLE = re.compile(r"\b(?:FROM|JOIN)\s+([a-z_]+)", re.IGNORECASE)


@contextlib.contextmanager
def recording(monkeypatch):
    seen: set[str] = set()

    def on_sql(conn, cursor, statement, *rest):
        seen.update(TABLE_INPUTS.get(t, f"table:{t}") for t in _TABLE.findall(statement))

    def wrap(real, name):
        def recorded(*args, **kwargs):
            seen.add(name)
            return real(*args, **kwargs)
        return recorded
    eng = engine.get_engine()
    sa.event.listen(eng, "before_cursor_execute", on_sql)
    try:
        with monkeypatch.context() as m:
            for module, attr, name in SEAMS:
                m.setattr(module, attr, wrap(getattr(module, attr), name))
            with read_memo.scope():
                yield seen
    finally:
        sa.event.remove(eng, "before_cursor_execute", on_sql)


@pytest.fixture
def book(golden_book, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    seed_store("plans", [plan_to_dict(_cancelled()), plan_to_dict(_filled())])
    return golden_book


KEYS = [s.key for s in pv.views()] if config.ADMIN_PREBUILT_VIEWS == "on" else []


@pytest.mark.parametrize("key", KEYS)
def test_every_prebuilt_view_declares_what_its_builder_reads(key, book, monkeypatch):
    spec = next(s for s in pv.views() if s.key == key)
    with recording(monkeypatch) as seen:
        spec.build()
    assert seen <= spec.inputs, f"{key} reads {sorted(seen - spec.inputs)} it does not declare"


def test_the_recorder_catches_an_undeclared_read(book, monkeypatch):
    with recording(monkeypatch) as seen:
        JournalStore().entries()
    assert "journal" in seen


def test_build_view_records_the_closed_tickers_the_admin_reports(book):
    from swingbot.admin.api_v1 import analytics
    spec = next(s for s in pv.views() if s.key == "analytics.performance:main")
    res = pv.build_view(spec)
    assert res.inputs["tickers"] == analytics._closed_tickers()
    assert res.inputs["ledger"] == "main" and res.inputs["trade_ids"]
```

- [ ] **Step 3: Update the builder pins**

`test_build_analytics.py`: `ROUTES` becomes `("analytics.performance", "analytics.equity_curve", "calendar.pnl", "analytics.by_dimension", "analytics.heat_grid", "analytics.variance_band", "analytics.exit_quality", "analytics.cancel_precision", "dashboard.ledger")`; `test_builders_order_with_every_route_snapshotted` sets `config.ADMIN_PREBUILT_VIEWS` `off` (import `swingbot.config`; today's list stays pinned); add:

```python
def test_builders_add_every_prebuilt_view_after_todays_keys(monkeypatch):
    from swingbot.core.analytics import prebuilt_views as pv
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on")
    keys = list(snaps.builders(NOW))
    legacy = ["risk", "analytics.snapshot", *[f"analytics.{r}:{l}" for l in ("main", "weak", "both")
              for r in ("performance", "equity_curve")], *[ar.calendar_key(m) for m in ar.calendar_months(NOW)]]
    view_keys = [s.key for s in pv.views()]
    assert keys == legacy + [k for k in view_keys if k not in legacy]
    built = snaps.builders(NOW)["analytics.performance:main"]
    assert built.func is pv.build_view and built.args[0].key == "analytics.performance:main"
```

Append to the results doc:

```markdown
## v250 prebuilt views (plan `2026-11-25-v250-admin-server-cost-and-prebuilt-views`, V250-12)

- `analytics.by_dimension`: **snapshot**
- `analytics.heat_grid`: **snapshot**
- `analytics.variance_band`: **snapshot**
- `analytics.exit_quality`: **snapshot**
- `analytics.cancel_precision`: **snapshot** (V250-2b `filled-plans churn: no`; write **request** if `yes`)
- `dashboard.ledger`: **snapshot**
```

- [ ] **Step 4: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file` on each of the three files.
Expected: FAIL — no `prebuilt_views`, no `view_key`, verdicts differ from `SNAPSHOT_ROUTES`.

- [ ] **Step 5: Extend the keys** (`admin_refresh.py`)

```python
PRESETS = ("30d", "90d", "ytd")
#: aggregate.DIMENSIONS' prebuilt subset and dashboard_ledger.LEDGER_MODES, restated (pinned by test).
_DIMS = ("strategy", "horizon", "direction", "dow")
_MODES = ("active", "today", "all")
SIG_DAILY_BARS = "sig.daily_bars"
_SNAPSHOT_KEY = re.compile(
    rf"(?:risk|analytics\.snapshot"
    rf"|analytics\.(?:performance|equity_curve):(?:{_LEDGER})(?::(?:{'|'.join(PRESETS)}))?"
    rf"|analytics\.by_dimension:(?:{'|'.join(_DIMS)})"
    rf"|analytics\.(?:heat_grid|variance_band|exit_quality|cancel_precision)"
    rf"|dashboard\.ledger:(?:{'|'.join(_MODES)})|sig\.daily_bars|calendar\.pnl:{_MONTH})")
```

`view_key(route, variant="")`: `f"{route}:{variant}" if variant else route`, `ValueError(f"not a prebuilt view key: {key!r}")` unless `is_snapshot_key(key)`. Existing helpers and keys are unchanged.

- [ ] **Step 6: Write `prebuilt_views.py` and wire `builders()`**

Docstring: the table in prose; only the refresher writes these rows. `build_view` (`_inputs` split out, each < 15):

1. `with read_memo.scope():` `before = read()`; `doc = spec.build()`; `raw = page_bodies._all_trades(TradeLog())` if `"trades" in spec.inputs` else `[]` (a memo hit, no second load); `after = read()`.
2. `moved = tuple(n for n in sorted(spec.inputs) if before.get(n) != after.get(n))`; non-empty → `raise StaleBuild(spec.key, moved)` (message `f"{key}: {', '.join(moved)} moved during the build"`).
3. `_inputs(spec, raw)`: `closed = closed_only(raw)`; when `spec.scope` is set and `raw` is non-empty, `admin_snapshots._ledger_inputs(select(closed, spec.scope), ledger=spec.scope.ledger)` (keeps what today's `_stored_view` reads), else `admin_snapshots.build_inputs(computed_at=admin_snapshots._now())`; then `tickers = sorted({t["ticker"] for t in closed if t.get("ticker")})`.
4. Stamp `inputs["fingerprint"] = fingerprints.combine(spec.inputs, before, fingerprints.scope_token(spec.scope, berlin_date=before["berlin_date"]))`, `inputs["fingerprints"] = {n: before[n] for n in sorted(spec.inputs)}`, `inputs["view"] = spec.key`; when `"generated_at" in doc`, `doc = {**doc, "generated_at": inputs["computed_at"]}` (Handoff 10).
5. Return `SnapshotResult(doc=doc, inputs=inputs, stale_inputs=False)`.

`admin_snapshots.py`: `SNAPSHOT_ROUTES` gains `"analytics.by_dimension"`, `"analytics.heat_grid"`, `"analytics.variance_band"`, `"analytics.exit_quality"`, `"dashboard.ledger"` and, per the membership rule, `"analytics.cancel_precision"`. New `_view_builders()` imports `prebuilt_views` inside the function (it imports this module) and returns `{s.key: functools.partial(prebuilt_views.build_view, s) for s in prebuilt_views.views()}`; `builders()` calls `out.update(_view_builders())` last, so today's ledger keys keep their position and switch to `build_view`, and new keys follow the calendar keys. With the switch off, `builders()` is exactly today's.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_views.py`, `... file tests/admin_snapshots/test_fingerprint_coverage.py`, `... file tests/admin_snapshots/test_build_analytics.py`, `... file tests/admin_snapshots/test_snapshot_contract.py`
Expected: PASS. A coverage failure naming a `FINGERPRINTS` input: add it to that registry row (declaring more is safe). A `table:<name>` failure: no fingerprint covers it — return `BLOCKED:` naming table and view. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/marketdata/shared/admin_refresh.py
git commit -m "feat(v250): snapshot keys for prebuilt views"
git add swingbot/core/analytics/prebuilt_views.py swingbot/core/analytics/admin_snapshots.py docs/superpowers/results/2026-10-29-v204-measure-first.md tests/admin_snapshots/test_prebuilt_views.py tests/admin_snapshots/test_fingerprint_coverage.py tests/admin_snapshots/test_build_analytics.py
git commit -m "feat(v250): prebuilt view registry with fingerprint-stamped builds"
```

### Task V250-13: Daily-bars signature row and the worker's stale-build discard

**Model:** opus — the read-before/re-check-after race is the panel's BLOCKING quant-engineer 2 finding; the file identity decides cancel-precision's exactness.

**Files:**
- Modify: `swingbot/core/analytics/fingerprints.py` (V250-11)
- Modify: `swingbot/refresher/snapshot_job.py` (`SnapshotWorker._run_one`, `_build_and_put`; new `_finish`, `_log_prebuilt`)
- Test: `tests/admin_snapshots/test_bars_signature.py` (create), `tests/admin_snapshots/test_snapshot_worker.py` (modify: append tests)

**Interfaces:**
- Consumes: V250-11 `fingerprints.FP_LEN`, `BARS_ROW_KEY`, `FILLED_PLAN_STATUSES`, `TERMINAL_PLAN_STATUSES`, `read_all`; V250-12 `prebuilt_views.ViewSpec`, `build_view`, `StaleBuild`; existing `daily_delta.basis_for(ticker)` (:98), `cache_file(ticker, basis)` (:105), `meta_path(ticker, basis)` (:111), `spot_metals.is_spot_metal`, `admin_snapshot_repo()` (`put`/`read`).
- Produces (ledger contract; V250-14 calls these):
  - `fingerprints.bars_tickers(*, conn=None) -> list[str]` — sorted distinct `ticker` of plans whose status is `CANCELLED`, `CLOSED`, `ACTIVE` or `PARTIAL` (every plan `cancel_rows`/`filled_rows` can load bars for; never `PENDING`).
  - `fingerprints.bars_signature(tickers: Iterable[str]) -> str` — per ticker (sorted, unique, spot metals skipped: `bar_loader` reads no file for them) `[ticker, basis_for(ticker), id(cache_file), id(meta_path)]`, where `id(path) = [basename, st_mtime_ns, st_size]` (+ `st_ctime_ns` when `BARS_USE_CTIME`), `[basename, None, None]` for a missing file; sha256 of `json.dumps(parts)`, first `FP_LEN` chars. Paths are looked up as `daily_delta.cache_file(...)` at call time (tests patch the module attributes).
  - `fingerprints.write_bars_signature(repo=None, *, now: datetime | None = None) -> bool` — computes `bars_signature(bars_tickers())`; when the stored `sig.daily_bars` row's `inputs["signature"]` equals it, returns `False` without writing; else `repo.put(BARS_ROW_KEY, {"tickers": n}, {"computed_at": now.isoformat(), "signature": sig, "tickers": n}, computed_at=now, stale_inputs=False)` and returns its result. `now` defaults to `datetime.now(timezone.utc)`.
  - `fingerprints.BARS_USE_CTIME: bool`.
  - Worker: a `StaleBuild` from a builder is discarded (no `put`, mark cleared with no error, outcome `"kept"`); every build whose result carries `inputs["fingerprint"]`, and every stale discard, logs one INFO line `prebuilt view=%s ms=%d fingerprint=%s outcome=<landed|stale|rejected>` (`rejected` = compare-and-set refused; fingerprint `-` on a stale discard).

**`BARS_USE_CTIME` (Handoff 5).** Spec `## Results (Phase A)` line `bar writes move mtime_ns:` (V250-2b): `yes` → `False`; `no` → `True` (`data_store._frame_signature` already reads `st_ctime_ns`). No verdict line → `BLOCKED:`.

- [ ] **Step 1: Write the failing signature tests**

`tests/admin_snapshots/test_bars_signature.py` (DB-backed parts use the suite's per-test cleanup; run `/replicate-prod-db` first):

```python
"""v250 V250-13: the daily-bars signature covers exactly the files cancel-precision reads (spec B6)."""
import datetime as dt
import os

import pytest

from swingbot.core.analytics import fingerprints as fp
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.marketdata import daily_delta
from swingbot.core.planning.plan_engine import plan_to_dict
from tests.analytics.test_cancel_rows import LONG, _cancelled, _filled
from tests.planning.test_plan_engine_model import _plan
from tests.store_seed import seed_store

T0 = dt.datetime(2026, 11, 2, 15, 0, tzinfo=dt.timezone.utc)


@pytest.fixture
def files(tmp_path, monkeypatch):
    basis = {"AAPL": "yf", "MSFT": "yf"}
    monkeypatch.setattr(daily_delta, "basis_for", lambda t: basis.get(t, "yf"))
    monkeypatch.setattr(daily_delta, "cache_file", lambda t, b: str(tmp_path / f"{t}_{b}.csv"))
    monkeypatch.setattr(daily_delta, "meta_path", lambda t, b: str(tmp_path / f"{t}_{b}.meta.json"))
    for name in ("AAPL_yf.csv", "AAPL_yf.meta.json"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    return tmp_path, basis


def _bump(path, ns=1_000_000_000):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + ns))


def test_signature_is_stable_and_moves_with_each_file_and_the_basis(files):
    tmp, basis = files
    sig = fp.bars_signature(["AAPL"])
    assert sig == fp.bars_signature(["AAPL", "AAPL"]) and len(sig) == fp.FP_LEN
    _bump(tmp / "AAPL_yf.csv")
    after_csv = fp.bars_signature(["AAPL"])
    assert after_csv != sig
    _bump(tmp / "AAPL_yf.meta.json")
    after_meta = fp.bars_signature(["AAPL"])
    assert after_meta != after_csv
    (tmp / "AAPL_yf.csv").write_text("xy", encoding="utf-8")          # size
    assert fp.bars_signature(["AAPL"]) != after_meta
    before_flip = fp.bars_signature(["AAPL"])
    basis["AAPL"] = "alpaca"                                           # an ALPACA_ENABLED flip
    assert fp.bars_signature(["AAPL"]) != before_flip


def test_missing_files_and_spot_metals_have_a_stable_identity(files):
    assert fp.bars_signature(["MSFT"]) == fp.bars_signature(["MSFT"])
    assert fp.bars_signature(["AAPL", "XAUUSD"]) == fp.bars_signature(["AAPL"])
    assert fp.bars_signature([]) == fp.bars_signature([])


def test_bars_tickers_are_the_plans_cancel_precision_can_replay():
    def plan(ticker, build):
        p = build()
        p.ticker = ticker
        return plan_to_dict(p)
    seed_store("plans", [plan("PEND", lambda: _plan(**LONG)), plan("CANC", _cancelled), plan("FILL", _filled),
                         plan("CANC", _cancelled)])
    assert fp.bars_tickers() == ["CANC", "FILL"]


def test_the_row_is_written_once_per_change_and_read_back_by_read_all(files, monkeypatch):
    tmp, _ = files
    monkeypatch.setattr(fp, "bars_tickers", lambda **_kw: ["AAPL"])
    assert fp.write_bars_signature(now=T0) is True
    assert fp.write_bars_signature(now=T0 + dt.timedelta(seconds=5)) is False
    row = admin_snapshot_repo().read(fp.BARS_ROW_KEY)
    assert row["inputs"]["signature"] == fp.bars_signature(["AAPL"]) == fp.read_all()["bars"]
    _bump(tmp / "AAPL_yf.csv")
    assert fp.write_bars_signature(now=T0 + dt.timedelta(seconds=10)) is True
    assert fp.read_all()["bars"] == fp.bars_signature(["AAPL"])
```

If `_plan`'s plan lacks a settable `ticker`, set it through `plan_to_dict(...)["ticker"]` instead.

- [ ] **Step 2: Write the failing worker tests**

Append to `tests/admin_snapshots/test_snapshot_worker.py` (reuses its `make`, `Rows`, `T0`, `result`; `Rows.put` is compare-and-set):

```python
import logging

from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.marketdata import daily_delta

VIEW = "analytics.cancel_precision"
LIVE = {**{n: f"{n}-1" for n in fp.FINGERPRINTS}, "berlin_date": "2026-11-02"}


def _bar_spec(build):
    return pv.ViewSpec(key=VIEW, route=VIEW, variant="", inputs=frozenset({"plans", "bars"}),
                       build=build, cost_rank=90, scope=None)


def test_a_bar_file_rewritten_during_a_build_leaves_no_row(tmp_path, monkeypatch, caplog):
    csv = tmp_path / "AAPL_yf.csv"
    csv.write_text("x", encoding="utf-8")
    monkeypatch.setattr(daily_delta, "basis_for", lambda t: "yf")
    monkeypatch.setattr(daily_delta, "cache_file", lambda t, b: str(csv))
    monkeypatch.setattr(daily_delta, "meta_path", lambda t, b: str(tmp_path / "AAPL_yf.meta.json"))

    def rewrite_mid_build():
        csv.write_text("a new bar day", encoding="utf-8")
        return {"headline": 1}
    read = lambda: {**LIVE, "bars": fp.bars_signature(["AAPL"])}          # noqa: E731
    env = make()
    env.builders = {VIEW: functools.partial(pv.build_view, _bar_spec(rewrite_mid_build), read=read)}
    with caplog.at_level(logging.INFO, logger="swingbot.refresher.snapshot_job"):
        assert env.w.run_batch([VIEW]) == []
    assert VIEW not in env.rows.rows
    assert ("clear", (ar.snapshot_mark_key(VIEW),), None) in env.marks.calls
    assert f"prebuilt view={VIEW} " in caplog.text and "fingerprint=- outcome=stale" in caplog.text


def test_a_steady_build_lands_with_its_fingerprint_and_a_replay_is_rejected(monkeypatch, caplog):
    env = make()
    env.builders = {VIEW: functools.partial(pv.build_view, _bar_spec(lambda: {"headline": 1}),
                                            read=lambda: LIVE)}
    with caplog.at_level(logging.INFO, logger="swingbot.refresher.snapshot_job"):
        assert env.w.run_batch([VIEW]) == [VIEW]
    stamped = pv.build_view(_bar_spec(lambda: {}), read=lambda: LIVE).inputs["fingerprint"]
    assert f"fingerprint={stamped} outcome=landed" in caplog.text
    replay = SnapshotResult(doc={}, inputs={"computed_at": T0.isoformat(), "fingerprint": "f1"},
                            stale_inputs=False)
    env.builders = {"risk": lambda: replay}
    env.w.run_batch(["risk"])
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="swingbot.refresher.snapshot_job"):
        assert env.w.run_batch(["risk"]) == []
    assert "prebuilt view=risk " in caplog.text and "fingerprint=f1 outcome=rejected" in caplog.text


def test_a_build_without_a_fingerprint_logs_no_prebuilt_line(caplog):
    env = make()
    env.builders = {"risk": lambda: result({"a": 1})}
    with caplog.at_level(logging.INFO, logger="swingbot.refresher.snapshot_job"):
        env.w.run_batch(["risk"])
    assert "prebuilt view=" not in caplog.text
```

(`functools` joins the file's imports. The stamped fingerprint does not depend on the body, so building the spec again with an empty body gives the same value.)

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_bars_signature.py` and `python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py`
Expected: FAIL — `bars_signature`/`bars_tickers`/`write_bars_signature` missing; the stale build raises `StaleBuild` into `box["exc"]` and is logged as an error instead of discarded; no `prebuilt view=` line.

- [ ] **Step 4: Add the signature to `fingerprints.py`**

Add `BARS_USE_CTIME` (per the verdict), `_BARS_PLAN_STATUSES = TERMINAL_PLAN_STATUSES + FILLED_PLAN_STATUSES`, and:

- `_file_identity(path: str) -> list`: `os.stat` → `[os.path.basename(path), st.st_mtime_ns, st.st_size]` (+ `st.st_ctime_ns` when `BARS_USE_CTIME`); `FileNotFoundError` → `[basename, None, None]`.
- `bars_signature(tickers)`: as in Interfaces; imports `daily_delta` and `spot_metals` inside the function (module stays light) and calls `daily_delta.basis_for`, `daily_delta.cache_file`, `daily_delta.meta_path` by attribute.
- `bars_tickers(*, conn=None)`: `SELECT DISTINCT ticker FROM plans WHERE status = ANY(:statuses) ORDER BY ticker` with `list(_BARS_PLAN_STATUSES)`.
- `write_bars_signature(repo=None, *, now=None)`: as in Interfaces; `repo = repo or admin_snapshot_repo()` (import inside the function).

- [ ] **Step 5: Discard stale builds in the worker**

In `snapshot_job.py` import `time` and `from swingbot.core.analytics.prebuilt_views import StaleBuild`. `_build_and_put` records `box["ms"]` (`time.monotonic()` around the build and put), `box["fingerprint"] = res.inputs.get("fingerprint")` after the put, and catches `StaleBuild` before the generic `Exception` as `box["stale"] = exc`. Move everything after the thread join's alive check into `_finish(self, key: str, box: dict) -> str`:

```python
    def _finish(self, key: str, box: dict) -> str:
        if "stale" in box:                    # inputs moved during the build: the next poll rebuilds
            self._clear(key)
            _log_prebuilt(key, box, "stale")
            return "kept"
        if "exc" in box:
            exc = box["exc"]
            self._clear(key, error=_describe(exc))
            swallowed(log, "ops.refresher.snapshot.build", exc, level=logging.WARNING)
            return "error"
        self._clear(key)
        if box.get("fingerprint"):
            _log_prebuilt(key, box, "landed" if box.get("written") else "rejected")
        return "landed" if box.get("written") else "kept"
```

and the module-level helper:

```python
def _log_prebuilt(key: str, box: dict, outcome: str) -> None:
    fingerprint = "-" if outcome == "stale" else box.get("fingerprint") or "-"
    log.info("prebuilt view=%s ms=%d fingerprint=%s outcome=%s", key, box.get("ms", 0), fingerprint, outcome)
```

`_run_one` keeps its builder-missing and budget branches, then `return self._finish(key, box)`. The budget path is unchanged (an abandoned build is still an error; its late `put` is still refused by compare-and-set).

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_bars_signature.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_fingerprints_db.py`
Expected: PASS (the earlier worker tests unchanged). `python scripts/dev/complexity_gate.py` passes (`_run_one` and `_finish` well under 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/analytics/fingerprints.py tests/admin_snapshots/test_bars_signature.py
git commit -m "feat(v250): daily-bars signature over the files cancel-precision reads"
git add swingbot/refresher/snapshot_job.py tests/admin_snapshots/test_snapshot_worker.py
git commit -m "feat(v250): snapshot worker discards builds whose inputs moved"
```

### Task V250-14: Fingerprint poll on the refresher's inner tick

**Model:** sonnet — scheduling glue over V250-11..13's contracts, fully pinned by fake-driven tests.

**Files:**
- Modify: `swingbot/refresher/snapshot_job.py` (new `changed_views`, `poll_prebuilt`, `_view_fingerprints`, `_stored_fingerprints`, `_write_bars`, `_only_stale_views`; state `_prebuilt_live`, `_prebuilt_seen`; `snapshot_step` filters registry views)
- Modify: `swingbot/refresher/loop.py` (new `_inner_tick`; `_sleep_until_due` :182 calls it)
- Test: `tests/admin_snapshots/test_prebuilt_poll.py` (create)

**Interfaces:**
- Consumes: V250-11 `fingerprints.read_all()`, `combine`, `scope_token`, `prebuilt_on()`; V250-12 `prebuilt_views.views()`, `ViewSpec`, `CANCEL_PRECISION_PREBUILT`; V250-13 `fingerprints.write_bars_signature()`; existing `admin_snapshot_repo().read_many(keys) -> dict[str, dict]` (rows carry `inputs`), `worker().submit(keys) -> list[str]` (accepted keys; busy keys are refused), `admin_refresh.refresher_on()`.
- Produces (ledger contract; V250-19 measures it):
  - `snapshot_job.changed_views(live: dict[str, str], stored: dict[str, str | None]) -> list[str]` — keys of `live` (view key → live view fingerprint) whose stored fingerprint differs or is missing, in `live`'s order (cheapest first, since `views()` is).
  - `snapshot_job.poll_prebuilt(now: datetime | None = None) -> list[str]` — the keys it submitted.
  - `loop._inner_tick() -> None`, called from `_sleep_until_due` on every `QUEUE_POLL_S` tick.
  - State `_prebuilt_live: dict[str, str]` (the live fingerprints last fully submitted) and `_prebuilt_seen: dict[str, str]` (last tick's reading).

**The poll (spec § B2 trigger, § B6 Load and rollback, § B7.5).** Every 5 s tick:

1. Refresher off (`refresher_on()` false) or switch off (`prebuilt_on()` false): reset both states to `{}`, return `[]` without any SQL.
2. `_write_bars()`: when `prebuilt_views.CANCEL_PRECISION_PREBUILT`, `fingerprints.write_bars_signature()` (errors swallowed as `ops.refresher.prebuilt.bars`), so a new bar day is in the same tick's reading.
3. `live = fingerprints.read_all()`. **Settle window:** if `live != _prebuilt_seen`, store it and return `[]` — a burst of closes inside one tick, or across consecutive ticks, rebuilds once, one tick after it stops (spec Testing B2 "one rebuild after the settle window").
4. `live == _prebuilt_live` → `[]` (a scan's requotes never move `read_all`, so this is the common path: one SQL statement, no row reads).
5. Otherwise per-view fingerprints for `views()`, stored fingerprints from one `read_many`, `changed_views(...)`, and `worker().submit(changed)` only when `changed` is non-empty; the worker builds the batch in order on its one thread (cheapest first, one at a time). Each accepted key's `_last_runs[key] = now`. `_prebuilt_live = live` only when every changed key was accepted, so a busy key is retried on the next tick (a key still building is refused by `submit` again, never built twice).

**Cadence safety net (Handoff 9).** `snapshot_step` keeps `due_keys` as is, then `_only_stale_views(due, now)`: when the switch is on, a registry view key is kept only if `changed_views` names it; a fresh one gets `_last_runs[key] = now` (waits a full cadence) and is dropped. Non-view keys (`risk`, `analytics.snapshot`, `calendar.pnl:*`) pass unchanged. If `read_all` fails, `due` passes unchanged (fail open: a build re-reads and fails on its own). So `trades_changed` from a scan's requotes no longer rebuilds every view.

- [ ] **Step 1: Write the failing tests**

`tests/admin_snapshots/test_prebuilt_poll.py`:

```python
"""v250 V250-14: the fingerprint poll on the refresher's inner tick (spec B2, B6, B7.5; Handoff 9)."""
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from swingbot import config
from swingbot.core.analytics import fingerprints as fp
from swingbot.core.analytics import prebuilt_views as pv
from swingbot.core.analytics import admin_snapshots
from swingbot.refresher import loop, snapshot_job

NOW = datetime(2026, 11, 2, 15, 0, tzinfo=timezone.utc)
SPECS = [pv.ViewSpec(key=k, route=k.split(":")[0], variant="", inputs=frozenset(i), build=dict,
                     cost_rank=r, scope=None)
         for k, i, r in (("dashboard.ledger:all", {"trades", "berlin_date"}, 10),
                         ("analytics.exit_quality", {"trades", "journal"}, 50),
                         ("analytics.cancel_precision", {"plans", "bars"}, 90))]
KEYS = [s.key for s in SPECS]


class FakeWorker:
    def __init__(self):
        self.submitted, self.busy = [], set()

    def submit(self, keys):
        keys = list(keys)
        self.submitted.append(keys)
        return [k for k in keys if k not in self.busy]

    def drain_landed(self):
        return []


class FakeRepo:
    def __init__(self):
        self.stored: dict[str, str] = {}

    def read_many(self, keys):
        return {k: {"inputs": {"fingerprint": self.stored[k]}} for k in keys if k in self.stored}

    def prune(self, prefix, keep):
        pass


@pytest.fixture
def env(monkeypatch):
    e = SimpleNamespace(live={**{n: f"{n}-1" for n in fp.FINGERPRINTS}, "berlin_date": "2026-11-02"},
                        worker=FakeWorker(), repo=FakeRepo(), calls=[])
    for attr, value in (("ADMIN_REFRESHER", "on"), ("MARKETDATA_LAYER", "on"), ("ADMIN_PREBUILT_VIEWS", "on")):
        monkeypatch.setattr(config, attr, value)
    monkeypatch.setattr(pv, "views", lambda: list(SPECS))
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", True)

    def read_all(**_kw):
        e.calls.append("read")
        return dict(e.live)
    monkeypatch.setattr(fp, "read_all", read_all)
    monkeypatch.setattr(fp, "write_bars_signature", lambda *a, **kw: e.calls.append("bars") or False)
    monkeypatch.setattr(snapshot_job, "worker", lambda: e.worker)
    monkeypatch.setattr(snapshot_job, "admin_snapshot_repo", lambda: e.repo)
    monkeypatch.setattr(snapshot_job, "_prebuilt_live", {})
    monkeypatch.setattr(snapshot_job, "_prebuilt_seen", {})
    monkeypatch.setattr(snapshot_job, "_last_runs", {})
    e.land = lambda keys=KEYS: e.repo.stored.update(
        {k: v for k, v in snapshot_job._view_fingerprints(SPECS, e.live).items() if k in keys})
    return e


def tick(n=1):
    return [snapshot_job.poll_prebuilt(NOW) for _ in range(n)][-1]


def test_changed_views_keeps_live_order_and_counts_a_missing_row():
    assert snapshot_job.changed_views({"a": "1", "b": "2", "c": "3"}, {"a": "1", "b": "x"}) == ["b", "c"]
    assert snapshot_job.changed_views({}, {"a": "1"}) == []


def test_the_first_reading_settles_then_every_stale_view_goes_cheapest_first(env):
    assert tick() == []
    assert tick() == KEYS
    env.land()
    assert tick(3) == [] and env.worker.submitted == [KEYS]


def test_a_requote_burst_reads_one_statement_per_tick_and_submits_nothing(env):
    env.land()
    tick(2)
    env.calls.clear()
    assert tick(10) == []
    assert env.calls == ["bars", "read"] * 10 and env.worker.submitted == []


def test_a_close_rebuilds_the_views_reading_trades_once_after_it_settles(env):
    env.land()
    tick(2)
    env.live["trades"] = "trades-2"
    assert tick() == []                                   # settling
    assert tick() == ["dashboard.ledger:all", "analytics.exit_quality"]
    env.land()
    assert tick(3) == [] and len(env.worker.submitted) == 1


def test_a_burst_of_closes_across_ticks_rebuilds_once(env):
    env.land()
    tick(2)
    for n in range(2, 6):
        env.live["trades"] = f"trades-{n}"
        assert tick() == []
    assert tick() == ["dashboard.ledger:all", "analytics.exit_quality"]
    assert len(env.worker.submitted) == 1


def test_a_busy_view_is_retried_on_the_next_tick(env):
    tick()
    env.worker.busy = {"analytics.exit_quality"}
    assert tick() == ["dashboard.ledger:all", "analytics.cancel_precision"]
    env.land(["dashboard.ledger:all", "analytics.cancel_precision"])
    env.worker.busy = set()
    assert tick() == ["analytics.exit_quality"]
    assert snapshot_job._last_runs["analytics.exit_quality"] == NOW


@pytest.mark.parametrize("attr", ["ADMIN_PREBUILT_VIEWS", "ADMIN_REFRESHER"])
def test_the_switch_or_the_refresher_off_polls_nothing(env, monkeypatch, attr):
    tick()
    monkeypatch.setattr(config, attr, "off")
    env.calls.clear()
    assert tick(2) == [] and env.calls == []
    assert snapshot_job._prebuilt_seen == {} and snapshot_job._prebuilt_live == {}


def test_the_bars_row_is_written_only_while_cancel_precision_is_prebuilt(env, monkeypatch):
    tick()
    assert env.calls[:2] == ["bars", "read"]
    monkeypatch.setattr(pv, "CANCEL_PRECISION_PREBUILT", False)
    env.calls.clear()
    tick()
    assert env.calls == ["read"]


def test_cadence_submits_registry_views_only_when_stale(env, monkeypatch):
    monkeypatch.setattr(admin_snapshots, "builders", lambda now=None: dict.fromkeys(["risk", *KEYS]))
    monkeypatch.setattr(snapshot_job, "_trades_fingerprint", lambda: None)
    env.land(["analytics.exit_quality"])
    report = loop.CycleReport(session="regular", cadence_s=30.0)
    ctx = loop.CycleContext(now=NOW, session="regular", symbols=None, queued_quotes=[],
                            queued_snapshots=[], scan_running=False, report=report)
    snapshot_job.snapshot_step(ctx)
    assert env.worker.submitted == [["risk", "dashboard.ledger:all", "analytics.cancel_precision"]]
    assert snapshot_job._last_runs["analytics.exit_quality"] == NOW


def test_the_inner_tick_polls_every_tick_and_swallows_a_failure(monkeypatch):
    polls = []

    def poll(now=None):
        polls.append(now)
        if len(polls) == 1:
            raise RuntimeError("db down")
        return []
    monkeypatch.setattr(snapshot_job, "poll_prebuilt", poll)
    monkeypatch.setattr(loop, "_wait", lambda stop, s: None)
    monkeypatch.setattr(loop, "_reload_if_env_changed", lambda: None)
    monkeypatch.setattr(loop, "_cadence_now", lambda: 3600.0)
    pending = iter([False, True])
    monkeypatch.setattr(loop, "_queue_pending", lambda: next(pending))
    loop._sleep_until_due(threading.Event(), time.monotonic())
    assert len(polls) == 2
```

- [ ] **Step 2: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_poll.py`
Expected: FAIL — `AttributeError: module 'swingbot.refresher.snapshot_job' has no attribute 'poll_prebuilt'` (and `changed_views`, `_view_fingerprints`, `loop._inner_tick`).

- [ ] **Step 3: Implement the poll in `snapshot_job.py`**

Import `fingerprints` and `prebuilt_views` from `swingbot.core.analytics` and call them by module attribute (the tests patch `fp.read_all`, `pv.views`, `pv.CANCEL_PRECISION_PREBUILT`). New functions, each well under complexity 15:

- `_view_fingerprints(specs, live) -> dict[str, str]`: `{s.key: fingerprints.combine(s.inputs, live, fingerprints.scope_token(s.scope, berlin_date=live["berlin_date"])) for s in specs}` — the same value `build_view` stamps, so a landed row matches until an input moves.
- `_stored_fingerprints(keys: list[str]) -> dict[str, str | None]`: one `admin_snapshot_repo().read_many(keys)`; `(row.get("inputs") or {}).get("fingerprint")` per key, `None` when absent.
- `changed_views(live, stored)`: `[k for k, f in live.items() if stored.get(k) != f]`.
- `_write_bars()`: step 2 of the poll.
- `poll_prebuilt(now=None)`: steps 1–5 above, `now = now or datetime.now(timezone.utc)`.
- `_only_stale_views(due: list[str], now: datetime) -> list[str]`: the cadence rule above (errors from `read_all` swallowed as `ops.refresher.prebuilt.cadence` at DEBUG, returning `due`).

In `snapshot_step`, right after `due = due_keys(...)`: `due = _only_stale_views(due, ctx.now)`.

- [ ] **Step 4: Hook the inner tick in `loop.py`**

```python
def _inner_tick() -> None:
    """v250: the prebuilt-view fingerprint poll, every QUEUE_POLL_S tick (spec B6, B7.5)."""
    try:
        snapshot_job.poll_prebuilt()
    except Exception as exc:  # noqa: BLE001 - a failed poll retries on the next tick
        swallowed(log, "ops.refresher.prebuilt_poll", exc, level=logging.WARNING)
```

`_sleep_until_due` calls `_inner_tick()` right after `_reload_if_env_changed()` (so a saved `ADMIN_PREBUILT_VIEWS=off` applies on the same tick), before the `_queue_pending()` check. Docstring of `_sleep_until_due` gains "run the prebuilt poll". Cycles, cadences and `STEPS` are unchanged.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_snapshots/test_prebuilt_poll.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_schedule.py`, `python scripts/dev/testrun.py file tests/admin_snapshots/test_snapshot_worker.py`
Expected: PASS. `test_snapshot_schedule.py` keeps passing because its `env` fixture stubs `admin_snapshots.builders` to non-view keys (`risk`, `analytics.snapshot`), which `_only_stale_views` passes unchanged; if a test there now trips over `fingerprints.read_all` (no DB in that fixture), set `config.ADMIN_PREBUILT_VIEWS = "off"` in that fixture rather than weakening the filter. `python scripts/dev/complexity_gate.py` passes.

- [ ] **Step 6: Commit**

```bash
git add swingbot/refresher/snapshot_job.py swingbot/refresher/loop.py tests/admin_snapshots/test_prebuilt_poll.py
git commit -m "feat(v250): refresher polls view fingerprints on its inner tick"
```

If `test_snapshot_schedule.py` needed the switch line, add it to the same commit.

