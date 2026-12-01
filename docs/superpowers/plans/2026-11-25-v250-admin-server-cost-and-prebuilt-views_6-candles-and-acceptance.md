# v250 — Part 6: equity candle memo and Phase B acceptance

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B5, § B6 (Load and rollback), § B7.4, § Goals 3 and 4, § Ops, § Testing B5, § Measurement.
**Index:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md](2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md) — `## Global Constraints`, `## Parallelisation`, `## Task ledger` and `## Handoff` (items 3, 13, 14, 19, 20, 21) bind every task here.

Tasks: V250-18 (equity candle memo), V250-19 (Phase B acceptance on production); V250-18b (Part 6b) runs between them. Created by earlier tasks and used here:

- `swingbot/core/analytics/fingerprints.py` (V250-11): `read_all(*, conn=None) -> dict[str, str]` (keys `trades`, `open_trades`, `plans`, `journal`, `account`, `fx`, `bars`, `berlin_date`; `open_trades` and the account currency in `fx` from V250-11b), `equity_samples_fp(sources: tuple[str, ...], *, conn=None) -> str` (`"<count>:<md5 over the rows, updated_at excluded>"`), `prebuilt_on() -> bool`.
- `swingbot/core/analytics/prebuilt_views.py` (V250-12): `views() -> list[ViewSpec]`; refresher log line (V250-13) `prebuilt view=%s ms=%d fingerprint=%s outcome=<landed|stale|rejected>`; the inner-tick poll (V250-14) with its one-tick settle window.
- `scripts/ops/admin_endpoint_timing.py` (V250-2): `--set all --runs 3`, summary header `| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |`, `view` from Server-Timing `view;desc=<hit|miss|off>` (V250-15 emits it; `-` when the route never reaches `serve`).
- `@read_scope` on `equity_candles_view` (V250-3).

Three decisions this part takes inside the ledger's contracts (recorded for the controller):

1. **The candle memo key follows spec § B7.4, not § B5's `max(id)`.** `basis=mtm` keys on `fingerprints.equity_samples_fp(<the sources the timeframe reads>)`, which moves on an update or a same-count delete and reinsert. `basis=realized` reads every trade (open PARTIAL trades' banked legs included, `equity.realized_legs`) and the account's `base_balance`: it keys on `read_all()["trades"]` and `read_all()["account"]` (exact for the closed book and the account) plus `trades_repo().version()` and `store_generation.generation("trades")`, the v218 pair `cancel_precision._memo_key` already uses, for open trades' legs, which the closed-book fingerprint deliberately ignores. `limit` and `before` are not in the key: the memo holds the full built series before `fill_flat`, and `fill_flat(now)`, paging and `as_of` run per request after it.
2. **`ADMIN_PREBUILT_VIEWS=off` also bypasses the candle memo**, so the switch rolls the whole of Phase B back to the Phase A request path (spec § Ops: `off` falls back to the Phase A path).
3. **A `basis=realized` miss reads the database, not the v218 store snapshot** (partner 2026-12-01, index Handoff 27): `store_snapshot.read_direct()` before the build, so a series is never filed under a key newer than the rows it was built from (a V218-1 write whose NOTIFY has not arrived leaves the snapshot's trades older than the key's `read_all()` fingerprint). Switch off, mtm and memo hits are unchanged. Checked in code that the call is enough: `@read_scope` sits under `@require_auth`, so the read memo opens empty at the view; nothing before the build (`_choice`, `_limit`, `_before`, the key's direct-SQL `read_all` and `trades_repo().version()`, in-process `store_generation.generation`) loads a memo key; `_realized`'s first `TRADES` load goes `read_memo._stored` -> `store_snapshot.read`, which checks `_DIRECT` first. Server-Timing: a realized miss now says `snap;desc=off` (today `hit`/`miss`); a memo hit and mtm say `off` (no snapshot key read); switch off keeps today's value. No test pins the candle route's `snap` (`test_server_timing.py` uses `/api/v1/trades`) and V250-19 reports `view`, not `snap`.

---

# Phase B — equity candles and acceptance

### Task V250-18: Equity candles memo

**Model:** sonnet — one bounded in-process memo in one route module, with a key the ledger and spec § B7.4 fix and DB-backed route tests.

**Files:**
- Modify: `swingbot/admin/api_v1/equity.py` (module docstring, imports, `_mtm` :91, `equity_candles_view` :106; new `_sources`, `_candle_memo_key`, `_built_candles`, `reset_candle_memo`, `_CANDLE_MEMO`, `_CANDLE_MEMO_SIZE`, `_CANDLE_LOCK`)
- Test: `tests/admin_perf/test_equity_candle_memo.py` (create; suite `admin-perf`, no `max_tests`)

**Interfaces:**
- Consumes: V250-11 `fingerprints.equity_samples_fp(sources, *, conn=None) -> str`, `fingerprints.read_all(*, conn=None) -> dict[str, str]`, `fingerprints.prebuilt_on() -> bool`; existing `trades_repo().version() -> tuple[int, str | None]` (`swingbot/core/db/repositories/trades.py:67`), `store_generation.generation("trades") -> int` (`swingbot/core/infra/store_generation.py:55`), `EquitySampleRepository().upsert_many` (ON CONFLICT (at, source, kind) DO UPDATE), `tests.store_seed.seed_store`; V250-17c `store_snapshot.read_direct() -> None` (`store_snapshot.py:80`); fixtures `admin_app`, `logged_in`, `snapshot_on` (`tests/admin_perf/conftest.py`); V250-1's `test_route_matches_its_characterization_golden[equity_candles_mtm|equity_candles_realized]` in `tests/admin_perf/test_analytics_goldens.py`.
- Produces (ledger contract): `_candle_memo_key(tf: str, basis: str) -> tuple`; `_CANDLE_MEMO: collections.OrderedDict[tuple, tuple[dict, ...]]` bounded at `_CANDLE_MEMO_SIZE = 32` (least recently used evicted); `reset_candle_memo() -> None`. Plus `_sources(tf: str) -> tuple[str, ...]` and `_built_candles(tf: str, basis: str) -> list[dict]`. No other task imports them; V250-19 measures the route.

Why: spec § B5 (memoise the candle build; `as_of` and `fill_flat(now)` per request after the memo), § B7.4 (`equity_samples` is not append-only: `upsert_many`, `replace_backfill`, `update_realized`, `update_open_notional`; key on an md5 over the rows the timeframe reads, and `basis=realized` on the trades fingerprint), § Testing B5 ("memo hit with a new `now` changes only `as_of`/flat fill"). `/equity/candles` measured 6.7 s on production before v250; a memo hit runs one fingerprint statement instead of a full samples or trades load and the bucketing. Part decisions 1 and 2 above fix the key and the switch. The response body is byte-identical to today's: V250-1's two candle goldens must pass unchanged.

Run `/replicate-prod-db` first (the tests write `equity_samples`, `trades` and `account` rows and `read_all` reads every fingerprinted table), against the shared `swing-db` container.

- [ ] **Step 1: Write the failing tests**

Create `tests/admin_perf/test_equity_candle_memo.py`:

```python
"""v250 V250-18: /equity/candles memoises its candle build (spec B5, B7.4; Testing B5).

The memo holds the built series before fill_flat; fill_flat(now), limit/before
paging and as_of run per request. mtm keys on the md5 of the samples rows the
timeframe reads; realized on the closed-book and account fingerprints plus the
trades version and NOTIFY generation (open trades' banked legs). A realized miss
reads its trades past the v218 store snapshot (partner 2026-12-01)."""
import copy
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from swingbot import config
from swingbot.core.analytics import fingerprints
from swingbot.core.db.repositories.equity_samples import EquitySampleRepository
from swingbot.core.infra import store_generation, store_snapshot
from tests.store_seed import seed_store

URL = "/api/v1/equity/candles"
BASE = 10000.0


def _at(day, hour, minute=0):
    return datetime(2026, 10, day, hour, minute, tzinfo=timezone.utc)


def _row(at, value, *, source="live", kind="point"):
    return {"at": at, "realized_balance": Decimal(str(value)), "unrealized_pnl": Decimal("0"),
            "equity": Decimal(str(value)), "open_n": 0, "skipped_n": 0, "source": source,
            "kind": kind, "backfill_run": "r1@bars-asof-2026-10-13" if source == "backfill" else None}


def _live_days():
    """Wed 14 and Thu 15 Oct 2026, New York session hours (as tests/admin/test_api_v1_equity.py)."""
    EquitySampleRepository().upsert_many([
        _row(_at(14, 13, 35), 10000), _row(_at(14, 15), 10100), _row(_at(14, 19, 55), 10050),
        _row(_at(15, 13, 35), 10080), _row(_at(15, 19, 55), 10200),
    ])


def _trade(tid, pnl, closed_at, status=None):
    return {"id": tid, "ticker": "AAPL", "direction": "bullish",
            "status": status or ("win" if pnl > 0 else "loss"),
            "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + pnl / 10, "shares": 10.0,
            "opened_at": "2026-10-13T14:00:00+00:00", "closed_at": closed_at,
            "realized_pnl_amount": pnl, "ledger": "main", "horizon_key": "1m", "strategy": "RSI"}


def _account(base=BASE):
    seed_store("account", {"base_balance": base, "balance": base, "risk_pct": 1.0,
                           "max_position_pct": 20.0, "sizing_mode": "risk_pct",
                           "balance_history": []})


@pytest.fixture
def eq(admin_app, monkeypatch):
    """The equity module after admin_app's reloads, its memo empty, now pinned to Thu 15 Oct."""
    from swingbot.admin.api_v1 import equity
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    monkeypatch.setattr(equity, "_now", lambda: _at(15, 20, 30))
    equity.reset_candle_memo()
    _account()
    yield equity
    equity.reset_candle_memo()


@pytest.fixture
def builds(eq, monkeypatch):
    """Counts real builds: one entry per _mtm or _realized call."""
    calls = []
    real_mtm, real_realized = eq._mtm, eq._realized
    monkeypatch.setattr(eq, "_mtm", lambda tf: calls.append(("mtm", tf)) or real_mtm(tf))
    monkeypatch.setattr(eq, "_realized", lambda tf: calls.append(("realized", tf)) or real_realized(tf))
    return calls


def test_a_second_request_with_unchanged_samples_is_a_memo_hit(eq, builds, logged_in):
    _live_days()
    first = logged_in.get(URL).get_json()
    second = logged_in.get(URL).get_json()
    assert first == second
    assert builds == [("mtm", "1D")]


def test_a_memo_hit_with_a_later_now_changes_only_as_of_and_the_flat_fill(eq, builds, logged_in,
                                                                           monkeypatch):
    _live_days()
    before = logged_in.get(URL).get_json()
    monkeypatch.setattr(eq, "_now", lambda: _at(19, 20, 30))          # Mon 19 Oct, two weekdays later
    after = logged_in.get(URL).get_json()
    assert builds == [("mtm", "1D")]
    assert after["as_of"] != before["as_of"]
    assert after["candles"][:len(before["candles"])] == before["candles"]
    extra = after["candles"][len(before["candles"]):]
    close = before["candles"][-1]["c"]
    assert extra and all((c["o"], c["h"], c["l"], c["c"], c["change"], c["samples"])
                         == (close, close, close, close, 0.0, 0) for c in extra)
    rest = lambda body: {k: v for k, v in body.items() if k not in ("as_of", "candles")}  # noqa: E731
    assert rest(after) == rest(before)


def test_limit_and_before_page_the_memoised_series(eq, builds, logged_in):
    _live_days()
    full = logged_in.get(URL).get_json()["candles"]
    (latest,) = logged_in.get(URL + "?limit=1").get_json()["candles"]
    older = logged_in.get(URL, query_string={"before": full[-1]["t"]}).get_json()["candles"]
    assert builds == [("mtm", "1D")]
    assert latest == full[-1] and older == full[:-1]


def test_an_updated_sample_with_the_same_count_rebuilds(eq, builds, logged_in):
    _live_days()
    first = logged_in.get(URL).get_json()["candles"]
    EquitySampleRepository().upsert_many([_row(_at(15, 19, 55), 10300)])   # same (at, source, kind)
    second = logged_in.get(URL).get_json()["candles"]
    assert len(builds) == 2
    assert second[-1]["c"] == 10300.0 and first[-1]["c"] == 10200.0


def test_backfill_rows_move_the_daily_key_but_never_the_intraday_one(eq, logged_in):
    _live_days()
    hourly, daily = eq._candle_memo_key("1H", "mtm"), eq._candle_memo_key("1D", "mtm")
    EquitySampleRepository().upsert_many([_row(_at(13, 20), 9920, source="backfill")])
    assert eq._candle_memo_key("1H", "mtm") == hourly
    assert eq._candle_memo_key("1D", "mtm") != daily
    assert hourly[:2] == ("mtm", "1H") and eq._sources("1H") == ("live",)
    assert eq._sources("1D") == ("live", "backfill")


def test_the_realized_key_moves_on_a_close(eq, logged_in):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    key = eq._candle_memo_key("1D", "realized")
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00"),
                          _trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    assert eq._candle_memo_key("1D", "realized") != key


def test_the_realized_key_moves_on_an_open_trades_edit_the_closed_book_ignores(eq, logged_in):
    closed = _trade("t1", 50.0, "2026-10-14T15:00:00+00:00")
    seed_store("trades", [closed, _trade("t9", 0.0, None, status="open")])
    key, book = eq._candle_memo_key("1D", "realized"), fingerprints.read_all()["trades"]
    seed_store("trades", [closed, {**_trade("t9", 0.0, None, status="open"), "shares": 5.0}])
    assert fingerprints.read_all()["trades"] == book          # the closed book did not move ...
    assert eq._candle_memo_key("1D", "realized") != key        # ... the realized key still does


def test_the_realized_key_moves_on_a_base_balance_edit(eq, logged_in):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    key = eq._candle_memo_key("1D", "realized")
    _account(base=12000.0)
    assert eq._candle_memo_key("1D", "realized") != key


def test_a_realized_hit_equals_the_unmemoised_body(eq, builds, logged_in, monkeypatch):
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00"),
                          _trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    logged_in.get(URL + "?basis=realized")
    hit = logged_in.get(URL + "?basis=realized").get_json()
    assert builds == [("realized", "1D")]
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    assert logged_in.get(URL + "?basis=realized").get_json() == hit


def test_the_switch_off_bypasses_the_memo(eq, builds, logged_in, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    monkeypatch.setattr(eq, "_candle_memo_key", lambda tf, basis: pytest.fail("key read while off"))
    _live_days()
    logged_in.get(URL)
    logged_in.get(URL)
    assert builds == [("mtm", "1D"), ("mtm", "1D")] and not eq._CANDLE_MEMO


def test_no_request_writes_into_a_memoised_candle(eq, logged_in, monkeypatch):
    _live_days()
    logged_in.get(URL)
    (stored,) = eq._CANDLE_MEMO.values()
    snapshot = copy.deepcopy(stored)
    monkeypatch.setattr(eq, "_now", lambda: _at(19, 20, 30))
    logged_in.get(URL + "?limit=2")
    logged_in.get(URL, query_string={"before": stored[-1]["t"]})
    (after,) = eq._CANDLE_MEMO.values()
    assert after == snapshot


def test_the_memo_keeps_the_32_most_recently_used_entries(eq, monkeypatch):
    current = {"k": 0}
    monkeypatch.setattr(eq, "_candle_memo_key", lambda tf, basis: ("k", current["k"]))
    monkeypatch.setattr(eq, "_mtm", lambda tf: [{"t": f"c{current['k']}"}])
    for k in range(32):                                              # keys 0..31 fill the memo
        current["k"] = k
        eq._built_candles("1D", "mtm")
    current["k"] = 0
    assert eq._built_candles("1D", "mtm") == [{"t": "c0"}]          # a hit makes 0 the newest
    current["k"] = 32                                                # the 33rd key evicts 1
    eq._built_candles("1D", "mtm")
    assert len(eq._CANDLE_MEMO) == eq._CANDLE_MEMO_SIZE == 32
    assert ("k", 0) in eq._CANDLE_MEMO and ("k", 1) not in eq._CANDLE_MEMO


def test_reset_empties_the_memo(eq, logged_in):
    _live_days()
    logged_in.get(URL)
    assert eq._CANDLE_MEMO
    eq.reset_candle_memo()
    assert not eq._CANDLE_MEMO


@pytest.fixture
def stale_snapshot(eq, snapshot_on, monkeypatch):
    """As V250-17c's notify_late: the snapshot vouches for rows a V218-1 write replaced."""
    monkeypatch.setattr(store_generation, "token", lambda: (0, 0, 0))
    monkeypatch.setattr(store_snapshot, "_query_versions", lambda: ("v218-1", "unmoved"))
    store_snapshot.reset()
    return eq


def test_a_realized_miss_reads_past_a_snapshot_the_notify_has_not_reached(stale_snapshot, logged_in,
                                                                          monkeypatch):
    one = [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")]
    seed_store("trades", one)
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    stale = logged_in.get(URL + "?basis=realized").get_json()      # the snapshot holds one trade
    seed_store("trades", one + [_trade("t2", -20.0, "2026-10-14T18:00:00+00:00")])
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "on", raising=False)
    miss = logged_in.get(URL + "?basis=realized")                  # new key: a memo miss
    assert "snap;desc=off" in miss.headers["Server-Timing"]
    monkeypatch.setattr(config, "ADMIN_STORE_SNAPSHOT", "off", raising=False)
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    truth = logged_in.get(URL + "?basis=realized").get_json()      # straight from the database
    assert truth["candles"] != stale["candles"]
    assert miss.get_json() == truth, "a stale snapshot book was filed under the new key"


def test_the_switch_off_never_reads_past_the_snapshot(eq, builds, logged_in, monkeypatch):
    direct = []
    monkeypatch.setattr(eq.store_snapshot, "read_direct", lambda: direct.append(1))
    monkeypatch.setattr(config, "ADMIN_PREBUILT_VIEWS", "off", raising=False)
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    assert logged_in.get(URL + "?basis=realized").status_code == 200
    assert builds == [("realized", "1D")] and direct == [] and not eq._CANDLE_MEMO


def test_only_a_realized_miss_reads_past_the_snapshot(eq, builds, logged_in, monkeypatch):
    direct = []
    monkeypatch.setattr(eq.store_snapshot, "read_direct", lambda: direct.append(1))
    _live_days()
    seed_store("trades", [_trade("t1", 50.0, "2026-10-14T15:00:00+00:00")])
    logged_in.get(URL)                                             # mtm miss
    logged_in.get(URL + "?basis=realized")                         # realized miss
    logged_in.get(URL + "?basis=realized")                         # realized hit: loads no trades
    assert builds == [("mtm", "1D"), ("realized", "1D")] and direct == [1]
```

`seed_store("trades", rows)` upserts each row (`tests/store_seed.py:56`, it never deletes), so the second seed in the open-trade test rewrites `t9` with a different `shares` and moves `updated_at` while the closed rows stay byte-equal.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_equity_candle_memo.py`
Expected: FAIL — `AttributeError: module 'swingbot.admin.api_v1.equity' has no attribute 'reset_candle_memo'` (every test errors in the `eq` fixture).

- [ ] **Step 3: Implement the memo in `swingbot/admin/api_v1/equity.py`**

Imports (module level, so tests patch them by attribute): `import threading`, `from collections import OrderedDict`, `from swingbot.core.analytics import fingerprints`, `from swingbot.core.db.repositories.trades import trades_repo`, `from swingbot.core.infra import store_generation, store_snapshot`.

Module docstring: append this paragraph:

```text
v250 § B5/B7.4: the built series (before `fill_flat`) is memoised in-process,
bounded to the 32 most recently used keys. `basis=mtm` keys on
`fingerprints.equity_samples_fp` over the sources the timeframe reads (the
table is not append-only); `basis=realized` on the closed-book and account
fingerprints plus the trades version and NOTIFY generation, which cover open
trades' banked legs. The key is read before the build, and a realized miss
reads its trades past the v218 store snapshot (`store_snapshot.read_direct()`;
the mtm build never reads it), so a write during a build can only make the
stored series newer than its key, never older.
`fill_flat(now)`, paging and `as_of` run per request after the memo.
`ADMIN_PREBUILT_VIEWS=off` bypasses it (V250-18).
```

Module state and the two trivial helpers:

```python
_CANDLE_MEMO_SIZE = 32
_CANDLE_MEMO: OrderedDict[tuple, tuple[dict, ...]] = OrderedDict()
_CANDLE_LOCK = threading.Lock()


def reset_candle_memo() -> None:
    with _CANDLE_LOCK:
        _CANDLE_MEMO.clear()


def _sources(tf: str) -> tuple[str, ...]:
    return ("live",) if tf in _INTRADAY else ("live", "backfill")
```

The rest (each well under complexity 15):

- `_mtm(tf)`: use `_sources(tf)` instead of its inline tuple (behaviour unchanged).
- `_candle_memo_key(tf: str, basis: str) -> tuple`: for `"mtm"` return `("mtm", tf, fingerprints.equity_samples_fp(_sources(tf)))`; otherwise `live = fingerprints.read_all()` and return `("realized", tf, live["trades"], live["account"], *trades_repo().version(), store_generation.generation("trades"))`.
- `_built_candles(tf: str, basis: str) -> list[dict]`: `build = _mtm if basis == "mtm" else _realized` (looked up at call time, so the test spies see it). When `not fingerprints.prebuilt_on()`, return `build(tf)` without reading the key or touching the memo. Else `key = _candle_memo_key(tf, basis)`; under `_CANDLE_LOCK`, on a hit `move_to_end(key)` and return `list(hit)` (a hit loads no trades or samples). On a realized miss, call `store_snapshot.read_direct()` before the build (part decision 3). Then build **outside** the lock (a slow build never blocks other threads' hits), then under the lock store `tuple(candles)`, `move_to_end(key)` and `popitem(last=False)` while `len(_CANDLE_MEMO) > _CANDLE_MEMO_SIZE`; return `candles`. Two concurrent misses on one key both build and store equal series; that is accepted (the route is not under single-flight, and the ledger adds none).
- `equity_candles_view`: replace `candles = _mtm(tf) if basis == "mtm" else _realized(tf)` with `candles = _built_candles(tf, basis)`; `fill_flat`, `_page` and the `jsonify` body (`recording_since`, `as_of`) are unchanged. `fill_flat` and `_page` build new lists and never write into a candle dict, which `test_no_request_writes_into_a_memoised_candle` pins.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/admin_perf/test_equity_candle_memo.py`
Expected: PASS (16 tests).

Then the route's existing contract and the characterization goldens, unchanged:

Run: `python scripts/dev/testrun.py file tests/admin/test_api_v1_equity.py`
Expected: PASS with no test edited. `admin_app` does **not** reload `api_v1.equity` (`api_v1.*` stays out of `_RELOAD_MODULES`; do not add it), so the memo persists across a worker's tests. Safe: an entry is served only under an equal key, i.e. equal build inputs, and those tests patch only `_now` (applied after the memo).

Run: `python -m pytest tests/admin_perf/test_analytics_goldens.py -k "equity_candles" -q`
Expected: PASS — `equity_candles_mtm` and `equity_candles_realized` byte-identical to V250-1's goldens. A failure means the code is fixed, never the golden.

Run: `python -m pytest tests/admin_perf/test_read_scope_routes.py -q` and `python scripts/dev/complexity_gate.py`
Expected: PASS (the route still carries `@read_scope`; every new function < 15).

- [ ] **Step 5: Commit (on the plan's worktree branch; the controller reviews and merges)**

The subject carries the task id: V250-19 finds the deployed Phase B by it.

```bash
git add swingbot/admin/api_v1/equity.py tests/admin_perf/test_equity_candle_memo.py
git commit -m "perf(v250): memoise the equity candle build on its sample and trade fingerprints (V250-18)"
```

### Task V250-19: Phase B acceptance on production

**Model:** sonnet — scripted read-only production measurement and a results write-up; no product code.

**Files:**
- Modify: `docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md` (new `## Results (Phase B)` section at the end, after `## Results (Phase A)`)
- Modify: `docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md` (`## Handoff`: one closing item appended; nothing else)
- Local only, never committed (`logs/` and `.superpowers/` are git-ignored): `logs/v250-acceptance/{views.txt,refresher-prebuilt.log,started_at.txt,fp_time.py,fp_time.txt,closes.py,closes.csv,passes.py,passes.md,timing.md,verdicts.py,verdicts.md}`, `.superpowers/v249-timing/v250-after/`

**Interfaces:**
- Consumes: V250-2's `scripts/ops/admin_endpoint_timing.py` (`--set all --runs 3`; summary `| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |`); V250-12 `prebuilt_views.views()` (`.key`); V250-13's refresher log line `prebuilt view=<key> ms=<n> fingerprint=<fp> outcome=<landed|stale|rejected>` (logging format `%(asctime)s %(levelname)s %(name)s: %(message)s`, `swingbot/refresher/__main__.py:12`); V250-14's poll (`QUEUE_POLL_S = 5.0`, one-tick settle); V250-15's `view;desc` token; V250-18b's commit subject `(V250-18b)` (V250-18b runs after V250-18, so its presence implies V250-18's); `scripts/dev/admin_data_layer_timing.py` (v249, on `main`: `--base-url --out --runs`, `summary.md` rows `| Step | Time to content ms | ... |`, cells `phone / desktop`); `swingbot.core.db.engine.get_engine()`.
- Produces (ledger contract): spec lines `phase B deployed: <sha>`, `full pass: <s>`, `close-to-rebuilt: <s>`, `dropped keys: none` (or the dropped list), the Goal 3 and Goal 4 verdicts, and the release-note sentence `/close-out` copies (Handoff 14). These numbers are v249's new "before" baseline (spec § Measurement).

Why: spec Goals 3 and 4, § B6 Load and rollback (measure a full pass; if it exceeds 2 minutes, the 30d/90d/ytd × weak/both keys are dropped first and the miss recorded), § Measurement (v249's Playwright script, off-hours, read-only, after deploy), Handoff 13 (run v249's script only if it is on `main`; it is now, `scripts/dev/admin_data_layer_timing.py`, but Step 5 re-checks) and Handoff 14 (the release note). As with V250-7 (Handoff 3), this task starts only after the controller has merged V250-8..V250-18b to `main`, pushed, watched CI to green and deployed, and at least one US session has passed since that deploy, so a close has happened; it runs in the plan's worktree brought level with `main`. Production access is read-only, through `scripts/ops/ssh-hetzner.sh` only. Never print `.env` values.

- [ ] **Step 1: Confirm Phase B is what production runs, with the switch on**

```bash
git fetch origin
SHA=$(git log origin/main --format=%H --grep='(V250-18b)' -1); echo "${SHA:-none}"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose ps --format '{{.Service}} {{.Image}}'"
```
Expected: a sha, and the `admin` and `refresher` images tagged `sha-<12 hex>` (the same tag). Then:

```bash
git merge-base --is-ancestor "$SHA" <the 12 hex from the admin tag> && echo "phase B deployed"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -c \"from swingbot.core.analytics import fingerprints as f; print('views on' if f.prebuilt_on() else 'views off')\""
```
Expected: `phase B deployed` and `views on`. Anything else: stop and return `BLOCKED: production <admin tag> lacks V250-18b` or `BLOCKED: ADMIN_PREBUILT_VIEWS is off on production`; never deploy or edit `.env` from this task.

- [ ] **Step 1b: Time the deployed fingerprint read (read-only; V250-18b)**

Create `logs/v250-acceptance/fp_time.py`:

```python
"""v250 V250-19: time the deployed fingerprints.read_all (read-only; prints ms only)."""
import time

from swingbot.core.analytics import fingerprints

for _ in range(3):
    t0 = time.perf_counter()
    fingerprints.read_all()
    print(f"read_all ms={(time.perf_counter() - t0) * 1000:.0f}")
```

```bash
mkdir -p logs/v250-acceptance
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -" < logs/v250-acceptance/fp_time.py > logs/v250-acceptance/fp_time.txt
cat logs/v250-acceptance/fp_time.txt
```
Expected: three `read_all ms=<n>` lines (V250-18b measured this statement at 94–156 ms). Their median goes into Step 6 as `fingerprint read:`. Every stored hit and 304 pays this read, so a median of 300 ms or more is named in the Goal 3 verdict; it is not tuned in this task.

- [ ] **Step 2: Collect the registry, the refresher's build lines and the closes (read-only)**

```bash
mkdir -p logs/v250-acceptance
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python -c \"from swingbot.core.analytics import prebuilt_views as p; print('\n'.join(s.key for s in p.views()))\"" > logs/v250-acceptance/views.txt
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker inspect -f '{{.State.StartedAt}}' \$(docker compose ps -q refresher)" > logs/v250-acceptance/started_at.txt
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs -t --no-log-prefix refresher 2>&1 | grep 'prebuilt view='" > logs/v250-acceptance/refresher-prebuilt.log
wc -l logs/v250-acceptance/views.txt logs/v250-acceptance/refresher-prebuilt.log; cat logs/v250-acceptance/started_at.txt
```
Expected: one key per registry view (the ledger and preset keys, the four dimensions, heat-grid, variance-band, exit-quality, the three Dashboard modes, and `analytics.cancel_precision` when `CANCEL_PRECISION_PREBUILT`), at least that many log lines, and an RFC 3339 start time.

Create `logs/v250-acceptance/closes.py` (a single read-only SELECT; prints trade ids and times only):

```python
"""v250 V250-19: closed-book writes since the refresher started (read-only)."""
import sys

import sqlalchemy as sa

from swingbot.core.db.engine import get_engine

SQL = sa.text("SELECT trade_id, status, closed_at, updated_at FROM trades "
              "WHERE status <> 'open' AND updated_at >= CAST(:since AS timestamptz) ORDER BY updated_at")
with get_engine().connect() as conn:
    for row in conn.execute(SQL, {"since": sys.argv[1]}):
        print(",".join(str(value) for value in row))
```

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - '$(cat logs/v250-acceptance/started_at.txt)'" \
  < logs/v250-acceptance/closes.py > logs/v250-acceptance/closes.csv
wc -l logs/v250-acceptance/closes.csv
```
Expected: exit 0. Zero rows: stop and return `BLOCKED: no closed-book write since the Phase B deploy; re-dispatch V250-19 after the next close` (nothing is written to the spec).

- [ ] **Step 3: Measure the full pass and close-to-rebuilt**

Create `logs/v250-acceptance/passes.py`:

```python
"""v250 V250-19: full pass after the deploy and close-to-rebuilt, from refresher log lines (local)."""
import re
from datetime import datetime, timedelta
from pathlib import Path

DIR = Path("logs/v250-acceptance")
LINE = re.compile(r"^(\S+) .*prebuilt view=(\S+) ms=(\d+) fingerprint=(\S+) outcome=(\w+)")
GAP_S = 15.0           # one 5 s poll tick plus the settle tick, with slack
WINDOW_S = 600.0       # a rebuild burst must start within 10 min of the write
GOAL_S = 120.0         # spec Goal 4


def ts(text: str) -> datetime:
    """RFC 3339 with up to nanoseconds (docker -t, Postgres) -> aware datetime."""
    text = text.strip().replace(" ", "T").replace("Z", "+00:00")
    head, _, tail = text.partition(".")
    if not tail:
        return datetime.fromisoformat(text)
    digits = re.match(r"\d+", tail).group()
    return datetime.fromisoformat(f"{head}.{digits[:6]:0<6}{tail[len(digits):]}")


def builds() -> list[dict]:
    out = []
    for line in (DIR / "refresher-prebuilt.log").read_text(encoding="utf-8").splitlines():
        m = LINE.match(line)
        if m:
            end, ms = ts(m[1]), int(m[3])
            out.append({"end": end, "start": end - timedelta(milliseconds=ms), "key": m[2],
                        "ms": ms, "outcome": m[5]})
    return sorted(out, key=lambda b: b["end"])


def bursts(rows: list[dict]) -> list[list[dict]]:
    groups: list[list[dict]] = []
    for row in rows:
        if groups and (row["end"] - groups[-1][-1]["end"]).total_seconds() <= row["ms"] / 1000 + GAP_S:
            groups[-1].append(row)
        else:
            groups.append([row])
    return groups


def full_pass(rows: list[dict], keys: set[str], started: datetime) -> str:
    after = [r for r in rows if r["start"] >= started]
    landed: dict[str, datetime] = {}
    for row in after:
        if row["outcome"] == "landed":
            landed.setdefault(row["key"], row["end"])
    missing = sorted(keys - set(landed))
    if not after or missing:
        return f"full pass: not complete (never landed: {', '.join(missing) or 'all'})"
    span = (max(landed.values()) - after[0]["start"]).total_seconds()
    work = sum(r["ms"] for r in after if r["end"] <= max(landed.values())) / 1000
    return f"full pass: {span:.0f} s (build time {work:.0f} s, {len(keys)} views)"


def close_to_rebuilt(groups: list[list[dict]], writes: list[tuple[str, datetime, str]]) -> str:
    for trade_id, wrote, closed_at in writes:
        for group in groups:
            lag = (group[0]["start"] - wrote).total_seconds()
            if -1.0 <= lag <= WINDOW_S:
                total = (group[-1]["end"] - wrote).total_seconds()
                verdict = "met" if total <= GOAL_S else "missed"
                return (f"close-to-rebuilt: {total:.0f} s ({verdict}; trade {trade_id}, written "
                        f"{wrote.isoformat()}, closed_at {closed_at}, {len(group)} builds)")
    return "close-to-rebuilt: not observed (no rebuild burst within 10 min of any close)"


def main() -> None:
    rows = builds()
    keys = {k.strip() for k in (DIR / "views.txt").read_text(encoding="utf-8").splitlines() if k.strip()}
    started = ts((DIR / "started_at.txt").read_text(encoding="utf-8"))
    writes = []
    for line in (DIR / "closes.csv").read_text(encoding="utf-8").splitlines():
        trade_id, _status, closed_at, updated_at = line.split(",")
        writes.append((trade_id, ts(updated_at), closed_at))
    pass_line = full_pass(rows, keys, started)
    print(pass_line)
    print(close_to_rebuilt(bursts(rows), writes))
    print(f"outcomes: {sum(r['outcome'] == 'stale' for r in rows)} stale, "
          f"{sum(r['outcome'] == 'rejected' for r in rows)} rejected of {len(rows)}")


if __name__ == "__main__":
    main()
```

Run: `python logs/v250-acceptance/passes.py > logs/v250-acceptance/passes.md && cat logs/v250-acceptance/passes.md`
Expected: a `full pass:` line in seconds, a `close-to-rebuilt:` line and an outcomes line. The write time is the trade row's `updated_at` (the moment the fingerprint can move); `closed_at` is printed beside it for the record.

**The drop rule (spec § B6).** When the full pass exceeds 120 s, the keys to drop are the presets of the non-main ledgers: `analytics.performance:{weak,both}:{30d,90d,ytd}` and `analytics.equity_curve:{weak,both}:{30d,90d,ytd}` (12 keys, those present in `views.txt`). Dropping them is a registry change outside this task's files: record them in Step 6 as `dropped keys: <list> (pending a registry change)` and, after the commit, return `BLOCKED: full pass <s> s exceeds 120 s; spec § B6 drops <n> preset keys -- a prebuilt_views change outside V250-19`. Under 120 s: `dropped keys: none`.

- [ ] **Step 4: Server time of stored views, off-hours (read-only)**

Off-hours = US market closed (after 22:30 Berlin, or a weekend); compute Berlin time from `date -u` (Git Bash has no timezone data). First check no rebuild is running:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose logs --no-log-prefix --since 3m refresher 2>&1 | grep -c 'prebuilt view='"
```
Expected: `0` (otherwise wait three minutes and check again). Then, with the Bash tool's `timeout: 600000`:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T admin python - --set all --runs 3" \
  < scripts/ops/admin_endpoint_timing.py > logs/v250-acceptance/timing.md
tail -n 30 logs/v250-acceptance/timing.md
```
Expected: exit 0, every status 200 (one 503 `busy`: wait five minutes and re-run once; a second is recorded as such), and the summary table with a `view` column.

Create `logs/v250-acceptance/verdicts.py`:

```python
"""v250 V250-19: Goal 3 server verdicts from the timing summary (local)."""
from pathlib import Path

HEADER = "| Endpoint | Runs | median ms |"
GOAL_MS = 200
PREBUILT = {"analytics_performance", "analytics_equity_curve", "analytics_by_dimension_strategy",
            "analytics_by_dimension_horizon", "analytics_by_dimension_direction",
            "analytics_by_dimension_dow", "analytics_heat_grid", "analytics_variance_band",
            "analytics_exit_quality", "cancel_precision", "dashboard"}


def rows(text: str):
    inside = False
    for line in text.splitlines():
        if line.startswith(HEADER):
            inside = True
        elif inside and line.startswith("| ") and not line.startswith("|---"):
            yield [cell.strip() for cell in line.strip().strip("|").split("|")]
        elif inside and not line.startswith("|"):
            return


def verdict(name: str, median: str, view: str) -> str:
    if name not in PREBUILT:
        return "-"
    if view != "hit":
        return f"not served stored (view={view})"
    return "met" if float(median) < GOAL_MS else "missed"


def main() -> None:
    print("| Endpoint | median ms | view | Goal 3 (< 200 ms stored) |")
    print("|---|---|---|---|")
    for cells in rows(Path("logs/v250-acceptance/timing.md").read_text(encoding="utf-8")):
        name, median, view = cells[0], cells[2], cells[6]
        print(f"| {name} | {median} | {view} | {verdict(name, median, view)} |")


if __name__ == "__main__":
    main()
```

Run: `python logs/v250-acceptance/verdicts.py > logs/v250-acceptance/verdicts.md && cat logs/v250-acceptance/verdicts.md`
Expected: `met`/`missed` on each prebuilt endpoint served `hit`. Drop `cancel_precision` from the verdicts (`-`) when `views.txt` has no `analytics.cancel_precision`. Any prebuilt endpoint `not served stored`: find its key's last line in `refresher-prebuilt.log` and note its outcome in Step 6.

- [ ] **Step 5: Client page loads with v249's script (Handoff 13)**

```bash
git cat-file -e origin/main:scripts/dev/admin_data_layer_timing.py && echo present
```
Absent: skip to Step 6 and record `client page loads: not measured (v249 script not on main; V249-1b re-baselines)`. Present: off-hours on a weekday (the script refuses 07:00-23:15 UTC against production), with the Bash tool's `timeout: 600000`:

```bash
python scripts/dev/admin_data_layer_timing.py --base-url https://bomeo-capital.com \
  --out .superpowers/v249-timing/v250-after --runs 3
cat .superpowers/v249-timing/v250-after/summary.md
```
Expected: exit 0 and a summary table. A timeout is not a failure: the script appends each finished (width, run) to `runs.jsonl` and skips it on restart, so run the same command again until it exits 0. Goal 3's page verdict: `cold-dashboard` and `analytics-overview` time to content under 1000 ms at both widths (`phone / desktop` cells).

- [ ] **Step 6: Record the results in the spec**

Append at the end of the spec:

```markdown
## Results (Phase B)

phase B deployed: <12-hex sha of the admin image>
full pass: <s from passes.md, with its build time and view count>
close-to-rebuilt: <s from passes.md, with the trade id and verdict>
dropped keys: <none | the list, "(pending a registry change)">
fingerprint read: <median ms of logs/v250-acceptance/fp_time.txt, of 3>

Release note: the confidence bands of variance-band and cancel-precision were re-drawn once (vectorised resampling, fixed seed per call); every other figure is unchanged.

### Stored views (V250-19, <YYYY-MM-DD HH:MM> Berlin, production, off-hours, in-process server time, median of 3)

<paste the summary table from logs/v250-acceptance/timing.md>

### Goal 3 verdicts

<paste logs/v250-acceptance/verdicts.md>

<one sentence: how many prebuilt endpoints were served stored under 200 ms; each `not served stored` with its key's last refresher outcome>

### Client page loads (v249 script)

<paste .superpowers/v249-timing/v250-after/summary.md, then one line: cold Dashboard and Analytics Overview time to content met / missed against 1 s; or "not measured (...)">

These numbers are v249's new "before" baseline (spec § Measurement; v249 § 7).

### Goal 4 verdict

<met | missed | not observed>, from the close-to-rebuilt line; refresher outcomes: <the outcomes line from passes.md>.
```

- [ ] **Step 7: Close the index's Handoff**

Append one item at the end of the index's `## Handoff` (the next number after the last item):

```markdown
22. **Phase B accepted on production (V250-19, <YYYY-MM-DD>).** Results in the spec's `## Results (Phase B)`: full pass <s>, close-to-rebuilt <s>, <n> of <m> prebuilt endpoints stored under 200 ms, dropped keys <none | list>. Next: `/close-out` (bot patch; copy the spec's release-note sentence into the bump note), then v249's plan re-baselines from `.superpowers/v249-timing/v250-after/`.
```

Run: `python scripts/dev/plan_lint.py docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md`
Expected: `PASS`.

- [ ] **Step 8: Commit (on the plan's worktree branch; the controller reviews and merges)**

```bash
git add docs/superpowers/specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md
git commit -m "docs(v250): Phase B acceptance on production -- stored views, full pass, close-to-rebuilt (V250-19)"
git add docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md
git commit -m "docs(v250): index handoff -- Phase B accepted, close-out next"
```

Then, only if Step 3's drop rule applied, return the `BLOCKED:` line it names.
