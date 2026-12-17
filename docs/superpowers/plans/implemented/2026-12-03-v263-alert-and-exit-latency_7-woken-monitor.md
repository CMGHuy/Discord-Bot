# v263 — Alert and exit latency, part 7: woken monitor

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part B (a touch is a wake-up, the shared lock, debounce, the poll stays, monitors off spawned processes), § Goals and measurement, § Testing (Part B), § Error handling
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part connects part 6's touch queue to the monitors that already exist.
V263-18 puts the 60 s `trade_monitor` tick under one `asyncio.Lock`, moves
everything the tick does after its checks into `_publish_monitor_results`
so a woken pass can reuse it, and gives plan exits their own
`exit.detected` events, recorded with `source="poll"` from the tick.
V263-19 adds `swingbot/commands/scanning/stream_monitor.py`: a 1 s loop that
starts the watcher when `STREAM_MONITOR=on`, feeds it levels, drains its
touches, debounces them per symbol, and runs a woken pass under the same
lock. The pass sends non-plan trades through `_check_open_ticker` with a
fresh quote and plan trades through `run_manager_tick`. It also posts one ops
notice when the stream has been down for more than 5 minutes. V263-20 moves
`plan_manager.monitor_quotes` onto v262's `md_loop` when
`MARKETDATA_ASYNC=on`, so a woken pass does not pay a spawned interpreter.

Binding from the index Handoff:
- **Item 1 (quiet hours).** A woken plan check obeys quiet hours exactly
  like the poll, because `PlanManager.poll` returns `[]` before it reads a
  store or a price. V263-19 pins this with
  `test_quiet_hours_woken_pass_closes_nothing`.
- **Item 17 (levels).** Levels are re-read when `take_dirty()` is True and
  otherwise every 60 s.
- **Item 18 (plan scope).** The woken pass runs the whole manager tick. A
  plan exit on a symbol that was not touched is recorded as `source="poll"`.
- **Item 19 (spot metals).** Only `monitor_quotes` moves to `md_loop`, and
  spot metals keep their spawned worker.
- **Item 24 (watcher shape).** `down_since` is set only by a failure, so the
  down notice never fires after 20:00 ET or after a switch to `off`.

**Review focus for this part.** These are inputs the spec implies, and each
one has a test in the task that owns it:

1. The stream connected after 17:00 ET with quiet hours on. A touch wakes the
   pass, the manager returns `[]` and nothing closes (V263-19
   `test_quiet_hours_woken_pass_closes_nothing`).
2. A stale watcher level whose plan already moved its stop. The woken pass
   wakes the manager, which re-reads its own plan and quote, so nothing
   closes (V263-19 `test_a_stale_level_wakes_the_manager_and_closes_nothing`).
3. A non-plan trade touched by a print at the stop while the fresh quote is
   back above it. The close is decided on the quote, never on the print
   (V263-19 `test_a_non_plan_trade_is_checked_on_the_fresh_quote_never_the_print`).
4. A woken pass that fires while the 60 s tick is running waits for the
   tick, and the two never overlap (V263-19
   `test_a_woken_pass_waits_for_a_running_tick`).
5. `MARKETDATA_ASYNC=on` but `md_loop` has fallen back to sync after two
   restarts in a scan. `async_on()` is then False and the monitor stays on
   `_run_bounded` (V263-20 `test_sync_fallback_keeps_the_spawned_worker`).

---

# Phase 7 — Woken monitor

### Task V263-18: Monitor lock, `_publish_monitor_results`, plan-exit events with `source=poll`

**Model:** sonnet — an extraction inside one loop file plus a reason-to-kind table, with every value fixed by the index Contracts and the existing close reasons.

**Before you start:** V261-12 (`loops._EXIT_KINDS`, `loops._emit_exits` and its two calls in `_check_open_ticker`) and V263-2 (`_emit_exits(..., *, source, touch_to_detect_s)`, `event_catalogue.EXIT_SOURCES`) must be merged, and V263-17 (`stream_levels.mark_dirty`) too. Check with `git grep -n "def _emit_exits" swingbot/commands/scanning/loops.py` and `git grep -n "def mark_dirty" swingbot/core/planning/stream_levels.py`. If either is missing, stop: this task needs sibling work that is not merged yet.

**Files:**
- Modify: `swingbot/commands/scanning/loops.py`. Add `_MONITOR_LOCK` beside `_ready_announcement_sent` (l.33). Wrap the `_monitor_tick` call in `trade_monitor` (l.756-760) in the lock. In `_monitor_tick` (l.763-787), replace the block from `if plan_events:` through the closes notice with one `_publish_monitor_results` call. Add `_PLAN_EXIT_KINDS`, `plan_exit_kind`, `_plan_ticker`, `_exit_source`, `_emit_plan_exits` and `_publish_monitor_results` between `_run_plan_manager_tick` and `trade_monitor`.
- Modify: `tests/planning/test_plan_manager_exit_retry.py`. Re-point the source pin `test_trade_monitor_posts_the_drained_failures_after_the_manager_tick` (l.252-257).
- Create: `tests/commands/test_monitor_publish.py`. It sits in the `discord` suite (`tests/commands/`), so no suite change is needed.

**Interfaces:**
- Consumes: V261-12/V263-2 `loops._emit_exits(ticker: str, trades: list, kind: str | None = None, *, source: str = "poll", touch_to_detect_s: float | None = None) -> None`, which emits one `exit.detected` per item in `trades`. V261-2 `event_catalogue.EXIT_KINDS = ("stop", "target", "time")` and `events.emit`. V263-17 `stream_levels.mark_dirty() -> None`. Existing code: `plan_manager.EXIT_TRANSITIONS = frozenset({"closed", "tp1_partial"})` (l.76), `plan_manager._STOPPED_REASONS` (l.205), `plan_manager.drain_exit_failures()`, `PlanStore().get(plan_id) -> TradePlanV2 | None` (`plan_store.py:113`), `loops._post_plan_events`, `loops._post_exit_failures`, `swingbot.core.scanning.embeds.notify_closed_trades(bot, closed)`, `presence._refresh_presence()`.
- Produces (index Contracts, V263-18; consumed by V263-19):
  - `_MONITOR_LOCK: asyncio.Lock` at module level. Callers read it as `loops._MONITOR_LOCK` at call time, never `from loops import _MONITOR_LOCK`, so a test can swap it.
  - `async def _publish_monitor_results(closed: list, plan_events: list, *, source: str, touches: dict | None = None, decided_at: float | None = None) -> None`. `touches` is `{symbol: print_ts}` (epoch seconds) and `decided_at` is wall epoch `time.time()`.
  - `plan_exit_kind(reason: str | None) -> str | None` and `_PLAN_EXIT_KINDS: dict[str, str]`.
  - `_emit_plan_exits(plan_events: list, *, source: str, touches: dict | None = None, decided_at: float | None = None) -> None`. It is sync and does one store read per exit event, so `_publish_monitor_results` runs it with `asyncio.to_thread`.
  - `_plan_ticker(plan_id: str) -> str | None`, the seam the tests patch.

**Rules the tests pin:**
- **Reason to kind.** `loss`, `scratch`, `tp1_runner_be` and `tp1_runner_trail` (exactly `plan_manager._STOPPED_REASONS`, which a test pins against drift) map to `stop`. `tp1` (the `tp1_partial` event's leg reason), `tp1_runner_tp2` and `gap_target` map to `target`. `time_exit`, `stall_exit` and `tp1_runner_progress_stall` map to `time`. Any other reason, `None` included, gives `None`, and that event emits nothing.
- **Which events.** Only `event.transition in plan_manager.EXIT_TRANSITIONS`. A `filled`, `be_moved` or cancel event emits nothing.
- **Source per event** (index Handoff 18). `"stream"` with `touch_to_detect_s = round(decided_at - touches[ticker], 3)` only when `source == "stream"`, the plan's ticker is in `touches` and `decided_at` is set. Every other exit is `"poll"` with `None`. So a plan close on an untouched symbol during a woken pass is recorded as `poll`.
- **Never breaks the monitor.** A `_plan_ticker` raise is swallowed (`swallowed(log, "scan.loops.plan_exit_event", exc, "trade_monitor: no exit event for plan %s: %s", event.plan_id, exc, level=logging.DEBUG, exc_info=True)`) and that event is skipped. A plan that is gone (`None`) is skipped.
- **Publisher order.** It runs `_post_plan_events(plan_events)` when there are any, then `_post_exit_failures(plan_manager.drain_exit_failures())` always (a woken pass drains too). Then it runs `_emit_plan_exits` in a thread when there are plan events. When anything closed, it runs `notify_closed_trades` (failure logged as today) and then `presence._refresh_presence()`. Last, it calls `stream_levels.mark_dirty()` when `closed or plan_events` (index Handoff 17).
- **The tick.** `trade_monitor` runs `_monitor_tick` inside `async with _MONITOR_LOCK:`, and `monitor_liveness.stamp_tick` stays in the `finally`, outside the lock. `_monitor_tick` calls `_publish_monitor_results(all_newly_closed, plan_events, source="poll")`, then `_record_equity_sample` and `_retry_notifications`. The one order change from today is that the closed-trade notice and presence now run before the equity sample. Both happen after every close is written, so the sample still sees this tick's closes.
- `_monitor_tick` gains no branch: its complexity falls.

- [ ] **Step 1: Write the failing tests** in `tests/commands/test_monitor_publish.py`

```python
"""v263 Part B: the monitor lock, the shared publisher and plan-exit events (V263-18).

No pytest-asyncio in this repo: coroutines are driven with asyncio.run()."""
import asyncio

import pytest

from swingbot.commands.scanning import loops
from swingbot.core.infra import event_catalogue, events
from swingbot.core.planning import plan_manager, stream_levels
from swingbot.core.planning.plan_manager import PlanEvent


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


@pytest.fixture
def tickers(monkeypatch):
    table = {"p1": "AAPL", "p2": "MSFT", "p3": "NVDA"}
    monkeypatch.setattr(loops, "_plan_ticker", table.get)
    return table


@pytest.fixture
def fresh_lock(monkeypatch):
    # asyncio.Lock binds to the first loop that contends it; each asyncio.run is a new loop.
    lock = asyncio.Lock()
    monkeypatch.setattr(loops, "_MONITOR_LOCK", lock)
    return lock


def _exit(kind, ticker, touch=None, source="poll"):
    return ("exit.detected", {"ticker": ticker, "kind": kind,
                              "touch_to_detect_s": touch, "source": source})


# --- reason -> kind -------------------------------------------------------------

@pytest.mark.parametrize("reason, kind", [
    ("loss", "stop"), ("scratch", "stop"), ("tp1_runner_be", "stop"), ("tp1_runner_trail", "stop"),
    ("tp1", "target"), ("tp1_runner_tp2", "target"), ("gap_target", "target"),
    ("time_exit", "time"), ("stall_exit", "time"), ("tp1_runner_progress_stall", "time"),
    (None, None), ("some_future_reason", None),
])
def test_plan_exit_kind_maps_the_close_reasons(reason, kind):
    assert loops.plan_exit_kind(reason) == kind


def test_the_stop_rows_are_the_managers_stopped_set_and_every_kind_is_catalogued():
    stops = {r for r, k in loops._PLAN_EXIT_KINDS.items() if k == "stop"}
    assert stops == set(plan_manager._STOPPED_REASONS)
    assert set(loops._PLAN_EXIT_KINDS.values()) <= set(event_catalogue.EXIT_KINDS)


# --- plan-exit events -------------------------------------------------------------

def test_poll_exits_report_poll_with_a_null_touch(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"}),
                            PlanEvent("p2", "filled", {"fill_price": 10.0}),
                            PlanEvent("p3", "tp1_partial", {"reason": "tp1", "fraction": 0.5})],
                           source="poll")
    assert emitted == [_exit("stop", "AAPL"), _exit("target", "NVDA")]


def test_a_stream_pass_credits_only_the_touched_symbols(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "tp1_runner_tp2"}),
                            PlanEvent("p2", "closed", {"reason": "loss"})],
                           source="stream", touches={"AAPL": 1000.0}, decided_at=1001.25)
    assert emitted == [_exit("target", "AAPL", 1.25, "stream"), _exit("stop", "MSFT")]


def test_a_stream_source_without_a_decision_time_reports_poll(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"})],
                           source="stream", touches={"AAPL": 1000.0})
    assert emitted == [_exit("stop", "AAPL")]


def test_an_unknown_plan_or_reason_emits_nothing(emitted, tickers):
    loops._emit_plan_exits([PlanEvent("gone", "closed", {"reason": "loss"}),
                            PlanEvent("p1", "closed", {"reason": "some_future_reason"}),
                            PlanEvent("p2", "closed", {})], source="poll")
    assert emitted == []


def test_a_failing_plan_lookup_never_breaks_the_monitor(emitted, monkeypatch):
    def boom(plan_id):
        raise RuntimeError("db down")

    monkeypatch.setattr(loops, "_plan_ticker", boom)
    loops._emit_plan_exits([PlanEvent("p1", "closed", {"reason": "loss"})], source="poll")
    assert emitted == []


# --- the publisher -------------------------------------------------------------------

@pytest.fixture
def spies(monkeypatch):
    calls = []

    async def post_events(evts):
        calls.append(("events", [e.plan_id for e in evts]))

    async def post_failures(failures):
        calls.append(("failures", failures))

    async def notify_closed(bot, closed):
        calls.append(("closed", [t["id"] for t in closed]))

    async def refresh():
        calls.append(("presence",))

    monkeypatch.setattr(loops, "_post_plan_events", post_events)
    monkeypatch.setattr(loops, "_post_exit_failures", post_failures)
    monkeypatch.setattr(plan_manager, "drain_exit_failures", lambda: ["f1"])
    monkeypatch.setattr("swingbot.core.scanning.embeds.notify_closed_trades", notify_closed)
    monkeypatch.setattr(loops.presence, "_refresh_presence", refresh)
    monkeypatch.setattr(loops, "_emit_plan_exits", lambda evts, **kw: calls.append(("emit", kw)))
    monkeypatch.setattr(stream_levels, "mark_dirty", lambda: calls.append(("dirty",)))
    return calls


def test_the_publisher_runs_every_step_in_order(spies):
    asyncio.run(loops._publish_monitor_results(
        [{"id": "t1"}], [PlanEvent("p1", "closed", {"reason": "loss"})],
        source="stream", touches={"AAPL": 1.0}, decided_at=2.0))
    assert spies == [("events", ["p1"]), ("failures", ["f1"]),
                     ("emit", {"source": "stream", "touches": {"AAPL": 1.0}, "decided_at": 2.0}),
                     ("closed", ["t1"]), ("presence",), ("dirty",)]


def test_a_quiet_publish_only_drains_the_failures(spies):
    asyncio.run(loops._publish_monitor_results([], [], source="poll"))
    assert spies == [("failures", ["f1"])]


def test_a_failing_close_notice_still_marks_the_levels_dirty(spies, monkeypatch):
    async def boom(bot, closed):
        raise RuntimeError("discord down")

    monkeypatch.setattr("swingbot.core.scanning.embeds.notify_closed_trades", boom)
    asyncio.run(loops._publish_monitor_results([{"id": "t1"}], [], source="poll"))
    assert spies == [("failures", ["f1"]), ("presence",), ("dirty",)]


# --- the 60 s tick ----------------------------------------------------------------------

def test_the_tick_runs_under_the_monitor_lock_and_stamps_outside_it(monkeypatch, fresh_lock):
    seen = []

    async def tick(rec):
        seen.append(("tick", fresh_lock.locked()))

    async def stamp(rec):
        seen.append(("stamp", fresh_lock.locked(), rec.outcome))

    monkeypatch.setattr(loops, "_monitor_tick", tick)
    monkeypatch.setattr(loops.monitor_liveness, "stamp_tick", stamp)
    asyncio.run(loops.trade_monitor.coro())
    assert seen == [("tick", True), ("stamp", False, "ok")]


def test_the_tick_publishes_with_source_poll(monkeypatch):
    got = {}

    async def publish(closed, plan_events, **kw):
        got.update(closed=closed, events=[e.plan_id for e in plan_events], **kw)

    async def manager_tick():
        return [PlanEvent("p1", "closed", {"reason": "loss"})], False

    async def nothing(*a, **k):
        return None

    monkeypatch.setattr(loops, "_publish_monitor_results", publish)
    monkeypatch.setattr(loops.trade_log, "get_trades", lambda status=None, limit=None: [])
    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)
    monkeypatch.setattr(loops, "_record_equity_sample", nothing)
    monkeypatch.setattr(loops, "_retry_notifications", nothing)
    asyncio.run(loops._monitor_tick(loops.monitor_liveness.TickRecord()))
    assert got == {"closed": [], "events": ["p1"], "source": "poll"}
```

In `tests/planning/test_plan_manager_exit_retry.py`, replace the body of `test_trade_monitor_posts_the_drained_failures_after_the_manager_tick` (l.252-257) with:

```python
def test_trade_monitor_posts_the_drained_failures_after_the_manager_tick():
    # trade_monitor's body lives in _monitor_tick (v184); v263 moved the posting
    # into _publish_monitor_results, which the woken stream pass shares.
    tick_src = inspect.getsource(loops_mod._monitor_tick)
    assert tick_src.index("await _run_plan_manager_tick()") < tick_src.index(
        "await _publish_monitor_results(")
    publish_src = inspect.getsource(loops_mod._publish_monitor_results)
    assert "await _post_exit_failures(plan_manager.drain_exit_failures())" in publish_src
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_monitor_publish.py`
Expected: FAIL. The cause is `AttributeError: module 'swingbot.commands.scanning.loops' has no attribute 'plan_exit_kind'`, and likewise for `_PLAN_EXIT_KINDS`, `_MONITOR_LOCK` and `_publish_monitor_results`.

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_exit_retry.py`
Expected: FAIL in `test_trade_monitor_posts_the_drained_failures_after_the_manager_tick` only, with `ValueError: substring not found`.

- [ ] **Step 3: Implement** in `swingbot/commands/scanning/loops.py`

- Module level, under `_ready_announcement_sent = False`:

```python
#: v263: the 60 s trade_monitor tick and every stream-woken pass run under this
#: one lock, so they never overlap and a level is acted on once (spec Part B).
#: Read as loops._MONITOR_LOCK at call time (tests swap it per event loop).
_MONITOR_LOCK = asyncio.Lock()
```

- The kind table is a literal, placed above `plan_exit_kind`. `loops.py` imports `plan_manager` only inside functions, so it does not read `_STOPPED_REASONS` at import time. The drift test does that instead:

```python
#: v263: a plan exit event's close reason -> exit.detected kind (EXIT_KINDS).
#: The stop rows are plan_manager._STOPPED_REASONS (pinned by a test).
_PLAN_EXIT_KINDS: dict[str, str] = {
    "loss": "stop", "scratch": "stop", "tp1_runner_be": "stop", "tp1_runner_trail": "stop",
    "tp1": "target", "tp1_runner_tp2": "target", "gap_target": "target",
    "time_exit": "time", "stall_exit": "time", "tp1_runner_progress_stall": "time",
}
```

- `plan_exit_kind(reason)`: `_PLAN_EXIT_KINDS.get(reason) if reason else None`.
- `_plan_ticker(plan_id) -> str | None`: `from swingbot.core.planning.plan_store import PlanStore` inside, `plan = PlanStore().get(plan_id)`, return `plan.ticker if plan is not None else None`.
- `_exit_source(ticker, source, touches, decided_at) -> tuple[str, float | None]`: returns `("stream", round(decided_at - touches[ticker], 3))` when `source == "stream"`, `decided_at is not None` and `ticker in (touches or {})`. Otherwise it returns `("poll", None)`.
- `_emit_plan_exits(plan_events, *, source, touches=None, decided_at=None)`: walk the events and skip any whose transition is not in `plan_manager.EXIT_TRANSITIONS` or whose `plan_exit_kind(event.detail.get("reason"))` is `None`. Look up the ticker under `try`, with the swallow rule above. Skip a `None` ticker. Then call `src, latency = _exit_source(...)` and `_emit_exits(ticker, [event.detail], kind=kind, source=src, touch_to_detect_s=latency)`. Docstring: one `exit.detected` per plan stop/target/time exit. `source="stream"` only for a symbol this pass was woken for (index Handoff 18).
- `_publish_monitor_results(...)`: the order under **Rules**. The closed-trade notice keeps today's `try`/`log.warning("trade_monitor: failed to post close notifications: %s", ...)` and is followed by `await presence._refresh_presence()`. The dirty mark is a lazy `from swingbot.core.planning import stream_levels` then `stream_levels.mark_dirty()`. The emit hop is `await asyncio.to_thread(_emit_plan_exits, plan_events, source=source, touches=touches, decided_at=decided_at)`. Docstring: everything a monitor pass does after its checks, shared by the 60 s tick (`source="poll"`) and stream-woken passes (`source="stream"`).
- `trade_monitor`: its body becomes

```python
    rec = monitor_liveness.TickRecord()
    try:
        async with _MONITOR_LOCK:
            await _monitor_tick(rec)
        rec.outcome = "ok"
    finally:
        await monitor_liveness.stamp_tick(rec)
```

  Add one paragraph to its docstring: "v263: the tick holds `_MONITOR_LOCK`, which stream-woken passes (stream_monitor.woken_pass) share, so the two never overlap. The liveness stamp stays outside the lock."
- `_monitor_tick`: after `rec.fetch_failed = plan_manager.monitor_batch_failed()`, its tail is exactly

```python
    await _publish_monitor_results(all_newly_closed, plan_events, source="poll")
    await _record_equity_sample(live_prices)
    await _retry_notifications()
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_monitor_publish.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/planning/test_plan_manager_exit_retry.py`
Expected: PASS. This file builds a real `TradeLog`, so run `/replicate-prod-db` first if this session has not synced the shared `swing-db` replica.

Run each of `python scripts/dev/testrun.py file tests/commands/test_trade_monitor_task.py`, `... file tests/commands/test_trade_monitor_checks.py`, `... file tests/commands/test_trade_monitor_liveness.py`, `... file tests/commands/test_latency_events.py` and `... file tests/commands/test_latency_events_v263.py`.
Expected: PASS, unchanged. They patch the same callees that `_publish_monitor_results` now calls.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, and no new line for `trade_monitor`, `_monitor_tick`, `_emit_plan_exits`, `_exit_source` or `_publish_monitor_results`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/loops.py tests/commands/test_monitor_publish.py tests/planning/test_plan_manager_exit_retry.py
git commit -m "feat(v263): monitor lock, shared result publisher, plan-exit events with source=poll (V263-18)"
```

### Task V263-19: `stream_monitor`: debounce and the woken pass

**Model:** opus — the pass that lets a websocket print reach the close paths. It has to keep "a touch is a wake-up, never a fill", the shared lock and quiet hours exactly, and a mistake here closes a real paper position on the wrong price.

**Before you start:** V263-18 (`loops._MONITOR_LOCK`, `loops._publish_monitor_results`) and V263-15 (`stream_watch.Touch`) must be merged. Check with `git grep -n "_MONITOR_LOCK = \|class Touch" swingbot/`. If either is missing, stop.

**Files:**
- Create: `swingbot/commands/scanning/stream_monitor.py`. This task writes the module docstring, the constants, `_wall`, `debounce`, `_touch_map`, `_check_non_plan` and `woken_pass`. V263-19b appends the loop.
- Modify: `swingbot/commands/scanning/loops.py`. `_check_open_ticker` (l.638-670) gains the keyword-only `source` and `touch_to_detect_s`, forwarded to both of its `_emit_exits` calls (V261-12).
- Create: `tests/commands/test_stream_monitor.py`. It is in the `discord` suite, so no suite change is needed.

**Interfaces:**
- Consumes: V263-15 `Touch(symbol: str, price: float, print_ts: float)` (frozen, epoch seconds) from `swingbot.core.marketdata.stream_watch`. V263-18 `loops._MONITOR_LOCK` and `loops._publish_monitor_results(closed, plan_events, *, source, touches=None, decided_at=None)`. V263-2 `loops._emit_exits(..., *, source, touch_to_detect_s)`. Existing code: `loops._run_plan_manager_tick() -> tuple[list, bool]`, `loops.trade_log.get_trades(status="open", limit=200)` (trade dicts carry `ticker`, `plan_id` which is `None` for a non-plan trade), and `plan_manager.monitor_quotes(tickers: list) -> dict[str, QuoteDetail]`. `run_manager_tick` returns `[]` in quiet hours: `PlanManager.poll` l.752 checks `config.INTRADAY_RTH_ONLY and is_quiet_hours(now)` before it reads a store or a price.
- Produces (index Contracts, V263-19; consumed by V263-19b):
  - `DEBOUNCE_S = 2.0`, `DOWN_NOTICE_S = 300.0`.
  - `_wall = time.time`, a module seam for the decision clock (tests patch it).
  - `debounce(touches: list, last: dict[str, float], now: float) -> list`.
  - `async woken_pass(touches: list) -> None`.
  - `loops._check_open_ticker(ticker: str, live: float, *, source: str = "poll", touch_to_detect_s: float | None = None) -> tuple[list, bool]`.

**Rules the tests pin:**
- **Debounce.** Touches are walked in queue order, which is print order. A touch is kept when `now - last.get(symbol, -inf) >= DEBOUNCE_S`, and then `last[symbol] = now`. Others are dropped. `last` is updated in place, and `now` is a monotonic clock. So a burst of prints on one symbol gives one pass, and the same symbol can wake again 2 s later.
- **Touch map.** `_touch_map(touches) -> dict[str, float]` gives the earliest `print_ts` per symbol. That print is the one `touch_to_detect_s` is measured from.
- **Inside the lock.** `woken_pass` returns at once on an empty list. Otherwise everything runs in one `async with loops._MONITOR_LOCK:` block, so a pass that arrives while a 60 s tick runs waits for it.
- **Non-plan trades** (`_check_non_plan(touched) -> list`). Read the open trades in a thread. Keep the tickers of trades with no `plan_id` that were touched, sorted and de-duplicated. With none, make no quote call. Otherwise make one `plan_manager.monitor_quotes(tickers)` call in a thread. Each ticker with a quote price that is truthy and above 0 goes to `loops._check_open_ticker(ticker, quote.price, source="stream", touch_to_detect_s=round(_wall() - touched[ticker], 3))`. The print's price is never passed to it (spec: "with the manager's fresh quote for that symbol, not the print"). A ticker with no usable quote is skipped, and the poll covers it.
- **Plan trades and pending entries.** `await loops._run_plan_manager_tick()` runs once per pass, whole (index Handoff 18). It runs whether or not a touched symbol has a plan: the manager re-reads its own plans and quotes, so a stale level costs one extra tick and never a false close.
- **Publish.** `decided_at = _wall()` is taken after the manager tick returns. Then `await loops._publish_monitor_results(closed, plan_events, source="stream", touches=touched, decided_at=decided_at)` runs, still inside the lock.
- **Quiet hours** (index Handoff 1, partner 2026-12-03). The woken pass adds no session rule of its own. In quiet hours with `INTRADAY_RTH_ONLY`, `run_manager_tick` returns `[]`, so no plan closes and no `exit.detected` is written. The non-plan path behaves exactly like the poll's `_check_open_ticker`.
- **Errors.** `woken_pass` catches nothing. Its caller in V263-19b swallows and logs, and the 60 s poll covers the miss (spec § Error handling: stream exceptions never touch trade state). The lock is always released by `async with`.

- [ ] **Step 1: Write the failing tests** in `tests/commands/test_stream_monitor.py`

```python
"""v263 Part B: the stream-woken monitor pass (V263-19) and its loop (V263-19b).

No pytest-asyncio in this repo: coroutines are driven with asyncio.run().
No test opens a socket: the watcher is always a fake."""
import asyncio
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.commands.scanning import loops, stream_monitor
from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.marketdata.stream_watch import Touch
from swingbot.core.planning import plan_manager, stream_levels
from swingbot.core.planning.plan_manager import PlanManager

AT = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    # asyncio.Lock binds to the first loop that contends it; each asyncio.run is a new loop.
    monkeypatch.setattr(loops, "_MONITOR_LOCK", asyncio.Lock())
    monkeypatch.setattr(stream_monitor, "_wall", lambda: 1002.0)


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


def _quote(symbol, price):
    return QuoteDetail(symbol=symbol, price=price, trade_at=AT, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


OPEN = [{"ticker": "AAPL", "id": "t1", "status": "open", "plan_id": None},
        {"ticker": "MSFT", "id": "t2", "status": "open", "plan_id": "p2"},
        {"ticker": "NVDA", "id": "t3", "status": "open", "plan_id": None}]


@pytest.fixture
def wired(monkeypatch):
    """Every callee of woken_pass recorded; nothing closes unless a test says so."""
    seen = {"quotes": [], "checks": [], "ticks": 0, "published": []}

    def quotes(tickers):
        seen["quotes"].append(list(tickers))
        return {"AAPL": _quote("AAPL", 96.5)}

    async def check(ticker, live, **kw):
        seen["checks"].append((ticker, live, kw))
        return [], False

    async def manager_tick():
        seen["ticks"] += 1
        return [], False

    async def publish(closed, plan_events, **kw):
        seen["published"].append((closed, plan_events, kw))

    monkeypatch.setattr(loops.trade_log, "get_trades", lambda status=None, limit=None: OPEN)
    monkeypatch.setattr(plan_manager, "monitor_quotes", quotes)
    monkeypatch.setattr(loops, "_check_open_ticker", check)
    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)
    monkeypatch.setattr(loops, "_publish_monitor_results", publish)
    return seen


# --- debounce ----------------------------------------------------------------------

def test_debounce_keeps_one_pass_per_symbol_per_two_seconds():
    last = {}
    aapl, msft = Touch("AAPL", 94.0, 1000.0), Touch("MSFT", 50.0, 1000.5)
    assert stream_monitor.debounce([aapl, Touch("AAPL", 93.9, 1000.2), msft], last, 100.0) == [aapl, msft]
    assert stream_monitor.debounce([aapl], last, 101.9) == []
    assert stream_monitor.debounce([aapl], last, 102.0) == [aapl]
    assert last == {"AAPL": 102.0, "MSFT": 100.0}


def test_debounce_of_nothing_is_nothing():
    assert stream_monitor.debounce([], {}, 5.0) == []


# --- the woken pass ---------------------------------------------------------------------

def test_a_non_plan_trade_is_checked_on_the_fresh_quote_never_the_print(wired):
    asyncio.run(stream_monitor.woken_pass([Touch("AAPL", 94.0, 1000.0), Touch("AAPL", 93.0, 1000.4),
                                           Touch("MSFT", 50.0, 1001.0)]))
    assert wired["quotes"] == [["AAPL"]]                 # MSFT is plan-linked, NVDA untouched
    assert wired["checks"] == [("AAPL", 96.5, {"source": "stream", "touch_to_detect_s": 2.0})]
    assert wired["ticks"] == 1
    (closed, plan_events, kw), = wired["published"]
    assert closed == [] and plan_events == []
    assert kw == {"source": "stream", "touches": {"AAPL": 1000.0, "MSFT": 1001.0}, "decided_at": 1002.0}


def test_plan_trades_go_only_through_the_manager_tick(wired):
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 50.0, 1000.0)]))
    assert wired["quotes"] == [] and wired["checks"] == []
    assert wired["ticks"] == 1


def test_a_ticker_without_a_usable_quote_is_left_to_the_poll(wired, monkeypatch):
    monkeypatch.setattr(plan_manager, "monitor_quotes",
                        lambda tickers: {"AAPL": _quote("AAPL", None)})
    asyncio.run(stream_monitor.woken_pass([Touch("AAPL", 94.0, 1000.0)]))
    assert wired["checks"] == [] and wired["ticks"] == 1


def test_an_empty_touch_list_does_nothing(wired):
    asyncio.run(stream_monitor.woken_pass([]))
    assert wired == {"quotes": [], "checks": [], "ticks": 0, "published": []}


def test_a_woken_pass_waits_for_a_running_tick(wired, monkeypatch):
    order = []

    async def manager_tick():
        order.append("pass")
        return [], False

    monkeypatch.setattr(loops, "_run_plan_manager_tick", manager_tick)

    async def scenario():
        await loops._MONITOR_LOCK.acquire()                  # a 60 s tick is running
        task = asyncio.create_task(stream_monitor.woken_pass([Touch("MSFT", 50.0, 1000.0)]))
        for _ in range(5):
            await asyncio.sleep(0)
        order.append("tick done")
        loops._MONITOR_LOCK.release()
        await task

    asyncio.run(scenario())
    assert order == ["tick done", "pass"]


@pytest.fixture
def real_publish(monkeypatch):
    """The real publisher, with Discord and the levels flag recorded."""
    calls = []

    async def failures(items):
        calls.append(("failures", items))

    monkeypatch.setattr(loops, "_post_exit_failures", failures)
    monkeypatch.setattr(plan_manager, "drain_exit_failures", lambda: [])
    monkeypatch.setattr(stream_levels, "mark_dirty", lambda: calls.append(("dirty",)))
    monkeypatch.setattr(loops.trade_log, "get_trades",
                        lambda status=None, limit=None: [OPEN[1]])          # MSFT, plan-linked
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda t, live: pytest.fail("a plan trade never reaches the non-plan close"))
    return calls


def test_a_stale_level_wakes_the_manager_and_closes_nothing(real_publish, emitted, monkeypatch):
    # The watcher still holds the old stop; the manager re-reads its plan and quote, finds no hit.
    monkeypatch.setattr(plan_manager, "run_manager_tick", lambda: [])
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 49.0, 1000.0)]))
    assert emitted == []
    assert real_publish == [("failures", [])]                 # nothing changed: levels stay clean


def test_quiet_hours_woken_pass_closes_nothing(real_publish, emitted, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_MANAGER_V2", True)
    monkeypatch.setattr(config, "INTRADAY_RTH_ONLY", True)
    monkeypatch.setattr(plan_manager, "is_quiet_hours", lambda now=None: True)

    class Untouchable:
        def __getattr__(self, name):
            pytest.fail(f"quiet hours read the plan store ({name})")

    manager = PlanManager(Untouchable(), lambda t: pytest.fail("quiet hours priced a plan"))
    monkeypatch.setattr(plan_manager, "_MANAGER", manager)
    asyncio.run(stream_monitor.woken_pass([Touch("MSFT", 49.0, 1000.0)]))
    assert emitted == []
    assert real_publish == [("failures", [])]


# --- _check_open_ticker carries the stream source ---------------------------------------

def test_check_open_ticker_forwards_the_source_to_both_exit_events(emitted, monkeypatch):
    monkeypatch.setattr(loops.trade_log, "close_if_live_price_hit",
                        lambda t, live: [{"id": "t1", "status": "loss"}])
    monkeypatch.setattr(loops.trade_log, "check_near_tp_timeout",
                        lambda t, live: [{"id": "t9", "status": "win"}])
    closed, errored = asyncio.run(loops._check_open_ticker("AAPL", 96.0, source="stream",
                                                           touch_to_detect_s=1.5))
    assert [t["id"] for t in closed] == ["t1", "t9"] and errored is False
    assert emitted == [
        ("exit.detected", {"ticker": "AAPL", "kind": "stop", "touch_to_detect_s": 1.5, "source": "stream"}),
        ("exit.detected", {"ticker": "AAPL", "kind": "time", "touch_to_detect_s": 1.5, "source": "stream"}),
    ]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py`
Expected: FAIL at collection with `ImportError: cannot import name 'stream_monitor' from 'swingbot.commands.scanning'`.

- [ ] **Step 3: Implement**

`swingbot/commands/scanning/loops.py`: `_check_open_ticker(ticker: str, live: float, *, source: str = "poll", touch_to_detect_s: float | None = None)`. Both `_emit_exits` calls pass `source=source, touch_to_detect_s=touch_to_detect_s`. Add one docstring line: "v263: a stream-woken pass passes `source="stream"` and the print-to-decision time; the 60 s tick keeps the defaults." `_check_open_tickers` stays unchanged and keeps the defaults.

`swingbot/commands/scanning/stream_monitor.py`. Write the module docstring in three short paragraphs:

1. v263 Part B: each qualifying IEX print that crosses a level (`stream_watch`) becomes a wake-up here, never a fill.
2. A woken pass runs the existing monitors early under `loops._MONITOR_LOCK`: non-plan trades go through `_check_open_ticker` on a fresh `monitor_quotes` price, and plan trades and pending entries go through `run_manager_tick`, the only path allowed to close them. Close rules, fill prices and quiet hours are therefore exactly the poll's. Only how soon a touch is checked changes.
3. The 60 s `trade_monitor` stays the backstop.

Imports: `asyncio`, `logging`, `math`, `time`, `from swingbot.core.planning import plan_manager` and `from . import loops`. V263-19b adds the rest. `loops` imports this module lazily (V263-19b), so the top-level `from . import loops` here makes no cycle.

```python
DEBOUNCE_S = 2.0          # one woken pass per symbol per 2 s (spec Part B)
DOWN_NOTICE_S = 300.0     # one ops notice once the stream has been down > 5 min in session
_wall = time.time         # decision clock (wall epoch, same base as Touch.print_ts)
```

- `debounce`: the rule above, with `-math.inf` as the default for an unseen symbol.
- `_touch_map(touches) -> dict[str, float]`: `out[t.symbol] = min(out.get(t.symbol, t.print_ts), t.print_ts)`.
- `async _check_non_plan(touched: dict[str, float]) -> list`: the rule above. Read the trades with `await asyncio.to_thread(loops.trade_log.get_trades, status="open", limit=200)` and the quotes with `await asyncio.to_thread(plan_manager.monitor_quotes, tickers)`. Collect the closed trades from each `_check_open_ticker` result. Its `errored` flag is ignored here, because the poll re-checks that ticker within 60 s.
- `async woken_pass(touches: list) -> None`:

```python
    if not touches:
        return
    touched = _touch_map(touches)
    async with loops._MONITOR_LOCK:
        closed = await _check_non_plan(touched)
        plan_events, _ = await loops._run_plan_manager_tick()
        await loops._publish_monitor_results(closed, plan_events, source="stream",
                                             touches=touched, decided_at=_wall())
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/commands/test_trade_monitor_checks.py`, then `... file tests/commands/test_latency_events_v263.py`
Expected: PASS, unchanged. The 60 s path keeps `source="poll"`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, and no new line for `_check_open_ticker`, `debounce`, `_touch_map`, `_check_non_plan` or `woken_pass`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/stream_monitor.py swingbot/commands/scanning/loops.py tests/commands/test_stream_monitor.py
git commit -m "feat(v263): stream-woken monitor pass -- debounce, fresh-quote non-plan check, manager tick under the monitor lock (V263-19)"
```

### Task V263-19b: `stream_wake` loop: watcher start, level sync, down notice, registration

**Model:** opus — a 1 s Discord loop that starts a cross-thread watcher, re-reads levels on a dirty flag or a 60 s resync, and must never die on an exception, because a dead loop silently turns the stream off.

**Before you start:** V263-19 (`stream_monitor.woken_pass`, `debounce`, `_wall`), V263-16b (`stream_watch.get_watcher`, `StreamWatcher.start`) and V263-17 (`stream_levels.current_levels`, `take_dirty`) must be merged. Check with `git grep -n "def woken_pass\|def get_watcher\|def take_dirty" swingbot/`. If any is missing, stop.

**Files:**
- Modify: `swingbot/commands/scanning/stream_monitor.py` (V263-19's file). Add the imports, `_clock`, the module state, `_active`, `_read_levels`, `_sync_levels`, `_notice_if_down`, `_wake_once` and `stream_wake`.
- Modify: `swingbot/commands/scanning/loops.py`. `_always_on_loops` (l.1372-1379) imports `stream_monitor` lazily and appends `stream_monitor.stream_wake` last.
- Modify: `tests/commands/test_stream_monitor.py` (V263-19's file). Append the tests below and add `import logging`, `import math`, `from types import SimpleNamespace` and `from swingbot.core.marketdata.stream_watch import TouchQueue, WatchLevel` to its imports.

**Interfaces:**
- Consumes: V263-16/16b `stream_watch.get_watcher() -> StreamWatcher` (never started by the call), `StreamWatcher.start()` (idempotent while alive), `set_levels(levels: list[WatchLevel])` (thread-safe), `touches: TouchQueue` (`drain() -> list[Touch]`), and `status() -> dict` with keys `connected`, `down_since` (wall epoch of the first failure of the current outage; `None` while connected and after a planned close), `symbols`, `dropped` and `reconnects`. Also `stream_watch.RESYNC_S = 60.0` and `stream_watch.SYMBOL_CAP = 30`. V263-15 `WatchLevel(symbol, price, side, priority, distance_pct)`, where priority 1 is a pending entry. V263-17 `stream_levels.current_levels(prices: dict | None = None) -> list[WatchLevel]` (a store error propagates) and `stream_levels.take_dirty() -> bool` (starts True). V263-1 `config.STREAM_MONITOR`, V261-1 `config.PROCESS_ROLE`. `plan_manager.monitor_quotes`, and `loops._ops_channel()` (`None` when no channel is configured).
- Produces (index Contracts, V263-19): `@tasks.loop(seconds=1) stream_wake`, which `loops._always_on_loops()` includes as its last item. Also `_read_levels() -> list[WatchLevel]`, `async _notice_if_down(status: dict, now_wall: float) -> None` and `async _wake_once(watcher) -> None`, which are internal and tested directly.

**Rules the tests pin:**
- **Active only in the bot with the switch on.** `_active()` is `config.STREAM_MONITOR == "on" and config.PROCESS_ROLE == "bot"`, read on every tick, so a SIGHUP applies within 1 s. When inactive, a tick does nothing: no watcher call, no drain, no pass. A watcher that is already running closes its own socket at its next resync, because its gate reads the same two values (V263-16). So a dev box with production's `.env` never starts the thread at all.
- **One wake** (`_wake_once`), in this order: `watcher.start()`, then `now = _clock()` (monotonic), then `_sync_levels(watcher, now)`, then `_notice_if_down(watcher.status(), _wall())`, then `woken_pass(debounce(watcher.touches.drain(), _last_pass, now))`.
- **Level sync** (index Handoff 17). `stream_levels.take_dirty()` is called exactly once per wake. Levels are read when it returns True or when `now - _levels_read_at >= stream_watch.RESYNC_S`. `_levels_read_at = now` is set before the read. The read runs in a thread (`asyncio.to_thread(_read_levels)`). A read error is swallowed (`swallowed(log, "scan.stream_monitor.levels", exc, "stream monitor: could not read levels; keeping the previous set: %s", exc, level=logging.WARNING, exc_info=True)`): the watcher keeps its previous levels, the retry comes at the next resync, and the wake carries on to the touches.
- **Pending entries nearest their entry** (spec symbol set). `_read_levels()` calls `current_levels()` with no prices. Only when its distinct symbols number more than `SYMBOL_CAP` does it make one `plan_manager.monitor_quotes(sorted pending symbols)` call and return `current_levels({t: q.price for t, q in quotes.items() if q.price})`. At or under the cap the order cannot matter, so no quote is fetched.
- **Down notice** (spec: "one Discord ops notice if down > 5 min in session"). This needs `status["down_since"]` not `None`, different from `_noticed_outage`, and `now_wall - down_since >= DOWN_NOTICE_S`. Then set `_noticed_outage = down_since` and send `f"Stream monitor down for {int((now_wall - down_since) // 60)} min ({status.get('reconnects', 0)} failed connects); the 60 s poll covers every symbol."` to `loops._ops_channel()`. With no channel, `log.error("stream monitor: %s (no ops channel)", text)`. A send failure is a `log.warning`. One notice per outage: a new outage has a new `down_since`. The ops channel is deliberately not wrapped in `silence()`, as `_ops_channel`'s docstring says.
- **The loop never dies.** `stream_wake` wraps `_wake_once(stream_watch.get_watcher())` in `try`/`except Exception` → `swallowed(log, "scan.stream_monitor.wake", exc, "stream monitor: woken pass failed; the 60 s poll covers it: %s", exc, level=logging.WARNING, exc_info=True)`. A `tasks.loop` whose body raises stops for good.
- **Registration.** `loops._always_on_loops()` returns its existing tuple plus `stream_monitor.stream_wake` last. `from . import stream_monitor` sits inside the function, because `stream_monitor` imports `loops` at the top.

- [ ] **Step 1: Append the failing tests** to `tests/commands/test_stream_monitor.py`

```python
# --- V263-19b: the stream_wake loop -------------------------------------------------------

LEVEL = WatchLevel("AAPL", 95.0, "at_or_below", 0, 1.0)


class FakeWatcher:
    def __init__(self, status=None):
        self.started, self.levels, self.touches = 0, [], TouchQueue()
        self._status = status or {"connected": True, "down_since": None, "symbols": [],
                                  "dropped": 0, "reconnects": 0}

    def start(self):
        self.started += 1

    def set_levels(self, levels):
        self.levels.append(list(levels))

    def status(self):
        return dict(self._status)


@pytest.fixture
def loop_env(monkeypatch):
    env = SimpleNamespace(watcher=FakeWatcher(), now=100.0, passes=[], dirty=[True])

    async def woken(touches):
        env.passes.append(list(touches))

    monkeypatch.setattr(config, "STREAM_MONITOR", "on")
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    monkeypatch.setattr(stream_monitor.stream_watch, "get_watcher", lambda: env.watcher)
    monkeypatch.setattr(stream_monitor, "_clock", lambda: env.now)
    monkeypatch.setattr(stream_monitor, "_last_pass", {})
    monkeypatch.setattr(stream_monitor, "_levels_read_at", -math.inf)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    monkeypatch.setattr(stream_monitor, "_read_levels", lambda: [LEVEL])
    monkeypatch.setattr(stream_monitor, "woken_pass", woken)
    monkeypatch.setattr(stream_levels, "take_dirty", lambda: env.dirty.pop(0) if env.dirty else False)
    return env


def _tick():
    asyncio.run(stream_monitor.stream_wake.coro())


def test_one_wake_starts_the_watcher_loads_levels_and_runs_one_debounced_pass(loop_env):
    first = Touch("AAPL", 94.9, 1000.0)
    loop_env.watcher.touches.put(first)
    loop_env.watcher.touches.put(Touch("AAPL", 94.8, 1000.1))
    _tick()
    assert loop_env.watcher.started == 1
    assert loop_env.watcher.levels == [[LEVEL]]
    assert loop_env.passes == [[first]]


def test_levels_are_reread_when_dirty_or_every_60_s(loop_env):
    loop_env.dirty = [True, False, False, True]
    counts = []
    for now in (100.0, 130.0, 160.0, 161.0):
        loop_env.now = now
        _tick()
        counts.append(len(loop_env.watcher.levels))
    assert counts == [1, 1, 2, 3]


def test_a_levels_read_error_keeps_the_previous_set_and_still_runs_the_pass(loop_env, monkeypatch, caplog):
    def boom():
        raise RuntimeError("db down")

    monkeypatch.setattr(stream_monitor, "_read_levels", boom)
    loop_env.watcher.touches.put(Touch("AAPL", 94.9, 1000.0))
    with caplog.at_level(logging.WARNING):
        _tick()
    assert loop_env.watcher.levels == []
    assert len(loop_env.passes) == 1
    assert any("could not read levels" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("switch, role", [("off", "bot"), ("on", "local"), ("on", "admin")])
def test_nothing_runs_unless_on_in_the_bot_container(loop_env, monkeypatch, switch, role):
    monkeypatch.setattr(config, "STREAM_MONITOR", switch)
    monkeypatch.setattr(config, "PROCESS_ROLE", role)
    monkeypatch.setattr(stream_monitor.stream_watch, "get_watcher",
                        lambda: pytest.fail("the watcher was touched while inactive"))
    _tick()
    assert loop_env.passes == []


def test_a_raising_pass_never_stops_the_loop(loop_env, monkeypatch, caplog):
    async def boom(touches):
        raise RuntimeError("store down")

    monkeypatch.setattr(stream_monitor, "woken_pass", boom)
    with caplog.at_level(logging.WARNING):
        _tick()                                             # returns: the loop survives
    assert any("woken pass failed" in r.getMessage() for r in caplog.records)


# --- the down notice -----------------------------------------------------------------------

class Chan:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(text)


def test_the_down_notice_fires_once_per_outage_after_five_minutes(monkeypatch):
    chan = Chan()
    monkeypatch.setattr(loops, "_ops_channel", lambda: chan)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    down = {"connected": False, "down_since": 1000.0, "symbols": [], "dropped": 0, "reconnects": 4}
    asyncio.run(stream_monitor._notice_if_down(down, 1299.0))
    assert chan.sent == []
    asyncio.run(stream_monitor._notice_if_down(down, 1300.0))
    assert chan.sent == ["Stream monitor down for 5 min (4 failed connects); "
                         "the 60 s poll covers every symbol."]
    asyncio.run(stream_monitor._notice_if_down(down, 1900.0))
    assert len(chan.sent) == 1                               # same outage: no second notice
    asyncio.run(stream_monitor._notice_if_down({**down, "down_since": 2000.0}, 2301.0))
    assert len(chan.sent) == 2                               # a new outage notices again
    asyncio.run(stream_monitor._notice_if_down({**down, "down_since": None}, 9999.0))
    assert len(chan.sent) == 2                               # up, or closed by plan (20:00 ET, off)


def test_without_an_ops_channel_the_outage_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(loops, "_ops_channel", lambda: None)
    monkeypatch.setattr(stream_monitor, "_noticed_outage", None)
    with caplog.at_level(logging.ERROR):
        asyncio.run(stream_monitor._notice_if_down(
            {"connected": False, "down_since": 1000.0, "symbols": [], "dropped": 0, "reconnects": 1},
            1400.0))
    assert any("no ops channel" in r.getMessage() for r in caplog.records)


# --- levels for the watcher -----------------------------------------------------------------

def _levels(n_open, pending):
    return ([WatchLevel(f"O{i}", 10.0, "at_or_below", 0, math.inf) for i in range(n_open)]
            + [WatchLevel(s, 10.0, "at_or_above", 1, math.inf) for s in pending])


def test_read_levels_prices_pending_entries_only_over_the_cap(monkeypatch):
    calls, asked = [], []

    def current(prices=None):
        calls.append(prices)
        return _levels(29, ["P2", "P1"])

    def quotes(tickers):
        asked.append(list(tickers))
        return {"P1": _quote("P1", 9.0), "P2": _quote("P2", None)}

    monkeypatch.setattr(stream_levels, "current_levels", current)
    monkeypatch.setattr(plan_manager, "monitor_quotes", quotes)
    stream_monitor._read_levels()
    assert asked == [["P1", "P2"]]
    assert calls == [None, {"P1": 9.0}]


def test_read_levels_at_the_cap_fetches_no_quote(monkeypatch):
    calls = []

    def current(prices=None):
        calls.append(prices)
        return _levels(29, ["P1"])

    monkeypatch.setattr(stream_levels, "current_levels", current)
    monkeypatch.setattr(plan_manager, "monitor_quotes", lambda t: pytest.fail("priced under the cap"))
    assert stream_monitor._read_levels() == _levels(29, ["P1"])
    assert calls == [None]


def test_the_wake_loop_is_always_on_and_ticks_every_second():
    assert loops._always_on_loops()[-1] is stream_monitor.stream_wake
    assert stream_monitor.stream_wake.seconds == 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py`
Expected: FAIL. The V263-19b tests fail with `AttributeError: module 'swingbot.commands.scanning.stream_monitor' has no attribute 'stream_wake'` (likewise `_clock`, `_read_levels` and `_notice_if_down`). The V263-19 tests still pass.

- [ ] **Step 3: Implement**

`swingbot/commands/scanning/stream_monitor.py`. Add these imports: `from discord.ext import tasks`, `from swingbot import config`, `from swingbot.core.infra.swallowed import swallowed`, `from swingbot.core.marketdata import stream_watch` and `from swingbot.core.planning import stream_levels`. Add this module state under the constants:

```python
_clock = time.monotonic                  # debounce and resync clock
_last_pass: dict[str, float] = {}        # symbol -> _clock() of its last woken pass
_levels_read_at = -math.inf              # _clock() of the last level read
_noticed_outage: float | None = None     # down_since of the outage already noticed
```

- `_active() -> bool`: the rule above.
- `_read_levels() -> list`: the rule above. Pending symbols are `sorted({lv.symbol for lv in levels if lv.priority == 1})`.
- `async _sync_levels(watcher, now: float) -> None`: the rule above, with `global _levels_read_at`.
- `async _notice_if_down(status: dict, now_wall: float) -> None`: the rule above, with `global _noticed_outage`.
- `async _wake_once(watcher) -> None`: the order above.
- `stream_wake`:

```python
@tasks.loop(seconds=1)
async def stream_wake():
    """v263 Part B: drain the stream watcher's touches once a second and run a
    woken pass for them (debounced per symbol). Does nothing unless
    STREAM_MONITOR=on in the bot container. Never raises: a tasks.loop whose
    body raises stops for good, and the 60 s trade_monitor covers any miss."""
    if not _active():
        return
    try:
        await _wake_once(stream_watch.get_watcher())
    except Exception as exc:  # noqa: BLE001 -- the loop must outlive any one pass
        swallowed(log, "scan.stream_monitor.wake", exc,
                  "stream monitor: woken pass failed; the 60 s poll covers it: %s", exc,
                  level=logging.WARNING, exc_info=True)
```

`swingbot/commands/scanning/loops.py`, `_always_on_loops`:

```python
def _always_on_loops() -> tuple:
    """Loops on_ready starts unconditionally, in start order."""
    from . import stream_monitor   # v263; imports loops at its top, so imported here
    return (session_scan, heartbeat, config_watcher, trade_monitor, daily_recap,
            weekend_deep_scan_task, weekly_earnings_refresh, daily_short_interest_refresh,
            gate_counterfactual_resolve,
            pitr_watch_loop, ops_watch.scan_watchdog, ops_watch.held_price_watch,
            next_session_scan,
            next_session_wrapup, override_verdict_check, daily_reanchor, tape_feed,
            stream_monitor.stream_wake)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_stream_monitor.py`
Expected: PASS (`0 failed`).

Run each of `python scripts/dev/testrun.py file tests/commands/test_scheduled_jobs.py`, `... file tests/commands/test_daily_reanchor_loop.py`, `... file tests/commands/test_tape_feed_loop.py`, `... file tests/commands/test_override_verdict_loop.py`, `... file tests/commands/test_outlook_loops.py`, `... file tests/commands/test_gate_resolver_loop.py` and `... file tests/commands/test_pitr_watch_loop.py`.
Expected: PASS. Each of them reads `_always_on_loops()` by membership or by count. If one asserts an exact count or an exact last item, update that assertion to include `stream_monitor.stream_wake` and say so in the commit.

Run: `python -c "import swingbot.commands.scanning.loops, swingbot.commands.scanning.stream_monitor"`
Expected: no output (no import cycle).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, and no new line for `_read_levels`, `_sync_levels`, `_notice_if_down`, `_wake_once`, `stream_wake` or `_always_on_loops`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/stream_monitor.py swingbot/commands/scanning/loops.py tests/commands/test_stream_monitor.py
git commit -m "feat(v263): stream_wake loop -- watcher start, level sync and resync, down notice, always-on (V263-19b)"
```

### Task V263-20: Monitor quotes on the md_loop under `MARKETDATA_ASYNC=on`

**Model:** opus — this moves the only quote fetch that feeds stop and target decisions across a process boundary. The spot-metal split, the D9 counter flush and the failure flag must each keep their exact meaning.

**Before you start:** V262-6 (`md_loop.sync_fallback`), V262-8 (`data._hook_kwargs`, `_marked_quotes(..., ask=None, yf_fetch=None)`), V262-9 (`fetch_async.async_on`, `ask_quotes`) and V262-9b (`fetch_async.bounded_yf_quotes`) must be merged. Check with `git grep -n "def sync_fallback\|def _hook_kwargs\|def async_on\|def bounded_yf_quotes" swingbot/`. If any is missing, stop: this task needs sibling work that is not merged yet (index § Parallelisation, Cross-plan).

**Files:**
- Modify: `swingbot/core/marketdata/data.py`. `get_quote_batch` (l.189-193) gains `ask=None, yf_fetch=None` and forwards them with `_hook_kwargs`.
- Modify: `swingbot/core/planning/plan_manager.py`. `monitor_quotes` (l.2052-2076) splits into `_monitor_quotes_bounded` (today's body after the layer-off branch, unchanged), `_flush_monitor_counters` (today's flush block) and the new `_monitor_quotes_async`. `monitor_quotes` picks between them.
- Create: `tests/planning/test_monitor_quotes_async.py`. `test_m*` is in the `planning` suite (`tests/planning/test_[a-o]*.py`), so no suite change is needed.

**Interfaces:**
- Consumes: V262-8 `data._hook_kwargs(ask, yf_fetch) -> dict` (drops `None`s, keys `ask`/`yf_fetch`) and `data._marked_quotes(tickers, *, asker, max_age_s=None, ask=None, yf_fetch=None) -> {ticker: (QuoteDetail, fresh)}`. V262-9 `fetch_async.async_on() -> bool` (`effective_mode() == "on" and not md_loop.sync_fallback()`; effective mode is `off` unless `MARKETDATA_LAYER == "on"`) and `fetch_async.ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN) -> tuple[dict, frozenset]`. V262-9b `fetch_async.bounded_yf_quotes(tickers: list[str]) -> dict[str, QuoteDetail]` (spawned process, merges its counter rows, `{}` on failure). Existing code: `spot_metals.split_spot(tickers) -> (spot, rest)` (`swingbot.core.marketdata.spot_metals`), `plan_manager._monitor_quote_worker`, `_usable_price`, `mark_monitor_batch_failed`, `fetch._run_bounded`, `counters.merge`/`flush`.
- Produces (index Contracts, V263-20):
  - `data.get_quote_batch(tickers, *, asker, max_age_s=None, fresh_only=False, ask=None, yf_fetch=None) -> dict`. A call without hooks is today's call, byte for byte.
  - `plan_manager._monitor_quotes_async(tickers: list) -> dict[str, QuoteDetail]`, with `monitor_quotes` calling it when `fetch_async.async_on()`.
  - `plan_manager._monitor_quotes_bounded(tickers: list) -> dict[str, QuoteDetail]` and `plan_manager._flush_monitor_counters() -> None`, which are internal.

**Rules the tests pin:**
- **Routing.** `monitor_quotes(tickers)`: an empty list returns `{}`, and `MARKETDATA_LAYER == "off"` keeps the legacy branch untouched (index Handoff 19). Otherwise, `_monitor_quotes_async(list(tickers))` runs when `fetch_async.async_on()`, and `_monitor_quotes_bounded(list(tickers))` runs when it does not. So `MARKETDATA_ASYNC=off` and an md_loop that fell back to sync both keep the spawned worker.
- **Async path.** Split with `spot_metals.split_spot`. Spot metals go to `_monitor_quotes_bounded(spot)`, the spawned worker (Global Constraints: spot metals keep it). The rest go to one in-process call: `get_quote_batch(plain, asker=Asker.STOP_MONITOR, fresh_only=True, ask=functools.partial(fetch_async.ask_quotes, asker=Asker.STOP_MONITOR), yf_fetch=fetch_async.bounded_yf_quotes)`. Alpaca runs on `md_loop` at the stop monitor's tier, and yfinance stays process-bounded. Only quotes with `_usable_price(q.price)` are kept, the same filter the worker applies. Then `_flush_monitor_counters()` runs once, because the stop monitor's D9 rows must be persisted off-session (today's reason).
- **Async failure.** If the in-process call raises, it is swallowed (`swallowed(log, "scan.plan_manager.monitor_quotes_async", exc, "stop monitor: async quote batch failed: %s", exc, level=logging.WARNING, exc_info=True)`). Then `mark_monitor_batch_failed()` runs, and the spot quotes already fetched are returned. The v184 liveness stamp therefore sees the failure, as it does for a `_run_bounded` `None`.
- **Never `md_loop` in the stream.** This task changes only who fetches the monitor's quotes. `stream_watch` is untouched.
- `plan_manager` imports `fetch_async`, `spot_metals`, `functools` and `get_quote_batch` inside the functions, as it already does for `fetch`, so no import cycle can form.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_monitor_quotes_async.py`

```python
"""v263 Part B: the stop monitor's quote batch on v262's md_loop when
MARKETDATA_ASYNC=on; spawned worker otherwise and for spot metals (V263-20)."""
import functools
from datetime import datetime, timezone

import pytest

from swingbot import config
from swingbot.core.marketdata import data, md_loop
from swingbot.core.marketdata.shared import counters
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.scanning import fetch, fetch_async

AT = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


def _quote(symbol, price):
    return QuoteDetail(symbol=symbol, price=price, trade_at=AT, bid=None, ask=None,
                       quote_at=None, source="alpaca-iex")


@pytest.fixture
def modes(monkeypatch):
    """Layer on, async on, no sync fallback; counter flushes recorded (no DB)."""
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "on")
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "on")
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: False)
    flushed = []
    monkeypatch.setattr(counters, "flush", lambda: flushed.append(1))
    plan_manager.reset_monitor_batch_status()
    return flushed


@pytest.fixture
def bounded(monkeypatch):
    """fetch._run_bounded recorded; answers like the worker (docs, counter rows)."""
    calls = []

    def run_bounded(fn, args, timeout, label):
        calls.append((fn, list(args[0])))
        return ({t: _quote(t, 2400.0).to_doc() for t in args[0]}, [])

    monkeypatch.setattr(fetch, "_run_bounded", run_bounded)
    return calls


@pytest.fixture
def batch(monkeypatch):
    seen = []

    def fake(tickers, **kw):
        seen.append((list(tickers), kw))
        return {"AAPL": _quote("AAPL", 190.0), "MSFT": _quote("MSFT", float("nan"))}

    monkeypatch.setattr(data, "get_quote_batch", fake)
    return seen


def test_async_on_fetches_in_process_through_the_md_loop_hooks(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["AAPL", "MSFT"])
    assert bounded == []                                    # no spawned interpreter
    (tickers, kw), = batch
    assert tickers == ["AAPL", "MSFT"]
    assert kw["asker"] is Asker.STOP_MONITOR and kw["fresh_only"] is True
    assert isinstance(kw["ask"], functools.partial)
    assert kw["ask"].func is fetch_async.ask_quotes
    assert kw["ask"].keywords == {"asker": Asker.STOP_MONITOR}
    assert kw["yf_fetch"] is fetch_async.bounded_yf_quotes
    assert set(got) == {"AAPL"}                             # a NaN price is never usable
    assert modes == [1]                                     # D9 rows flushed once


def test_spot_metals_keep_the_spawned_worker(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    assert bounded == [(plan_manager._monitor_quote_worker, ["XAUUSD"])]
    assert batch[0][0] == ["AAPL"]
    assert got["XAUUSD"].price == 2400.0 and got["AAPL"].price == 190.0


def test_only_spot_makes_no_in_process_batch(modes, bounded, batch):
    got = plan_manager.monitor_quotes(["XAGUSD"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["XAGUSD"])]
    assert set(got) == {"XAGUSD"}


def test_async_off_keeps_the_spawned_worker(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "off")
    got = plan_manager.monitor_quotes(["AAPL"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["AAPL"])]
    assert got["AAPL"].price == 2400.0


def test_sync_fallback_keeps_the_spawned_worker(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: True)   # two md_loop restarts this scan
    plan_manager.monitor_quotes(["AAPL"])
    assert batch == []
    assert bounded == [(plan_manager._monitor_quote_worker, ["AAPL"])]


def test_an_async_failure_marks_the_batch_failed_and_keeps_the_spot_quotes(modes, bounded, monkeypatch):
    def boom(tickers, **kw):
        raise RuntimeError("md_loop wedged")

    monkeypatch.setattr(data, "get_quote_batch", boom)
    got = plan_manager.monitor_quotes(["XAUUSD", "AAPL"])
    assert set(got) == {"XAUUSD"}
    assert plan_manager.monitor_batch_failed() is True


def test_layer_off_is_the_legacy_branch_untouched(modes, bounded, batch, monkeypatch):
    monkeypatch.setattr(config, "MARKETDATA_LAYER", "off")
    monkeypatch.setattr(plan_manager, "_legacy_price_batch", lambda tickers: {"AAPL": 1.5})
    monkeypatch.setattr(fetch_async, "async_on", lambda: pytest.fail("layer off never asks"))
    got = plan_manager.monitor_quotes(["AAPL"])
    assert got["AAPL"].price == 1.5 and got["AAPL"].source == "legacy"
    assert batch == [] and bounded == []


def test_get_quote_batch_forwards_given_hooks_only(monkeypatch):
    seen = []

    def marked(tickers, *, asker, max_age_s=None, **hooks):
        seen.append(hooks)
        return {"AAPL": (_quote("AAPL", 1.0), True), "OLD": (_quote("OLD", 2.0), False)}

    monkeypatch.setattr(data, "_marked_quotes", marked)
    ask, yf_fetch = object(), object()
    got = data.get_quote_batch(["AAPL", "OLD"], asker=Asker.STOP_MONITOR, fresh_only=True,
                               ask=ask, yf_fetch=yf_fetch)
    assert set(got) == {"AAPL"}
    assert set(data.get_quote_batch(["AAPL", "OLD"], asker=Asker.SCAN)) == {"AAPL", "OLD"}
    assert seen == [{"ask": ask, "yf_fetch": yf_fetch}, {}]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_monitor_quotes_async.py`
Expected: FAIL. `test_async_on_fetches_in_process_through_the_md_loop_hooks`, `test_spot_metals_keep_the_spawned_worker`, `test_only_spot_makes_no_in_process_batch` and `test_an_async_failure_...` fail, because today's path always calls `_run_bounded`. `test_get_quote_batch_forwards_given_hooks_only` fails with `TypeError: get_quote_batch() got an unexpected keyword argument 'ask'`. The off, fallback and layer-off tests already pass.

- [ ] **Step 3: Implement**

`swingbot/core/marketdata/data.py`:

```python
def get_quote_batch(tickers, *, asker, max_age_s=None, fresh_only=False,
                    ask=None, yf_fetch=None) -> dict:
    """v171: timestamped quotes through the shared layer at `asker`'s window
    and tier. Spot metals keep spot_metals' own path and are never cached.
    v263: ask / yf_fetch (V262-8 hooks, layer path only) swap the Alpaca and
    yfinance calls; a call without them is unchanged."""
    marked = _marked_quotes(tickers, asker=asker, max_age_s=max_age_s,
                            **_hook_kwargs(ask, yf_fetch))
    return {t: q for t, (q, fresh) in marked.items() if fresh or not fresh_only}
```

`swingbot/core/planning/plan_manager.py`:
- `_flush_monitor_counters() -> None`: today's `try: counters.flush()` / `except Exception as exc: swallowed(log, "scan.plan_manager.counter_flush", ...)` block, moved verbatim, with `from swingbot.core.marketdata.shared import counters` inside.
- `_monitor_quotes_bounded(tickers: list) -> dict`: today's `monitor_quotes` body from `from swingbot.core.marketdata.shared import counters` down to the return. It is unchanged except that the flush block becomes `_flush_monitor_counters()`. Docstring: "Process-bounded like every live-price path (_run_bounded's docstring); also the spot-metal leg of the async path."
- `_monitor_quotes_async(tickers: list) -> dict`: the async-path and async-failure rules above. Docstring: "v263: MARKETDATA_ASYNC=on. Alpaca on v262's md_loop at STOP_MONITOR, yfinance and spot metals in a spawned process, so a stream-woken pass pays no interpreter start (spec Part B)."
- `monitor_quotes`:

```python
def monitor_quotes(tickers: list) -> dict:
    """v171 D8: the one quote fetch trade_monitor and the plan manager share.
    v263: on v262's md_loop when fetch_async.async_on(); process-bounded
    otherwise, exactly as before (_monitor_quotes_bounded)."""
    if not tickers:
        return {}
    if config.MARKETDATA_LAYER == "off":
        return {t: QuoteDetail(symbol=t, price=p, trade_at=None, bid=None, ask=None,
                               quote_at=None, source="legacy")
                for t, p in _legacy_price_batch(tickers).items()}
    from swingbot.core.scanning import fetch_async
    if fetch_async.async_on():
        return _monitor_quotes_async(list(tickers))
    return _monitor_quotes_bounded(list(tickers))
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_monitor_quotes_async.py`
Expected: PASS (`0 failed`).

Run: `python scripts/dev/testrun.py file tests/commands/test_trade_monitor_shared_quote.py`
Expected: PASS, unchanged. `MARKETDATA_ASYNC` defaults to `off`, so it stays on the patched `_run_bounded`. Its `shared_db` tests use the shared `swing-db`, so run `/replicate-prod-db` first if this session has not synced it.

Run each of `python scripts/dev/testrun.py file tests/marketdata/test_quote_layer.py` and `... file tests/scanning/test_fetch_async.py`.
Expected: PASS, unchanged. Their `_marked_quotes` fakes with a fixed signature still match, because a call without hooks forwards nothing new.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, and no new line for `get_quote_batch`, `monitor_quotes`, `_monitor_quotes_bounded`, `_monitor_quotes_async` or `_flush_monitor_counters`.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/data.py swingbot/core/planning/plan_manager.py tests/planning/test_monitor_quotes_async.py
git commit -m "feat(v263): stop-monitor quotes on md_loop under MARKETDATA_ASYNC=on; spot metals keep the spawned worker (V263-20)"
```

