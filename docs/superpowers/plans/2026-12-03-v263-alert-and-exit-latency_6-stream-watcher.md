# v263 — Alert and exit latency, part 6: stream watcher and levels

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part B (own thread and loop, one connection per account, symbol set, print filter, subscriptions, reconnect, session window), § Testing (Part B), § Error handling
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part builds the stream side up to the touch queue, and changes no
behaviour on its own: nothing starts the watcher until V263-19 does, and
`STREAM_MONITOR` defaults to `off`. V263-15 writes the pure parts of
`swingbot/core/marketdata/stream_watch.py` (print filter, level test, symbol
selection under the 30 cap, print timestamps, the bounded touch queue).
V263-16 adds `StreamWatcher`, which owns its daemon thread and asyncio loop,
speaks Alpaca's JSON websocket protocol, backs off on failure, resyncs every
60 s and connects only in the bot container inside the tape window. V263-17
turns open trades and open plans into `WatchLevel` data in
`swingbot/core/planning/stream_levels.py` and marks the levels dirty when the
scan stores a plan.

Binding from the index Handoff: the stream stays connected 04:00–20:00 ET,
and a touch-woken plan check obeys quiet hours exactly like the 60 s poll
(item 1; enforced by `PlanManager.poll`, pinned in V263-19, not here). A
touch is a wake-up, never a fill: nothing in this part reads or writes trade
or plan state except `stream_levels`, which only reads. `marketdata` never
imports `planning`, and the watcher never uses v262's `md_loop`.

**Review focus for this part** (inputs the spec implies; each has a test in
the owning task):

1. A print timestamp with nanoseconds (`2026-12-03T14:30:00.123456789Z`),
   which `datetime.fromisoformat` rejects: parsed to the microsecond
   (V263-15 `test_parse_print_ts_handles_nanoseconds_and_offsets`).
2. A stop already breached that the manager has not closed yet: every print
   touches, so the queue fills; drops are counted and `put` never blocks
   (V263-15 `test_a_full_queue_drops_and_counts_never_blocks`).
3. Alpaca answering a second connection with `406 connection limit
   exceeded`: treated as a failure, backed off, never a tight loop
   (V263-16 `test_a_stream_error_frame_is_a_failure_and_backs_off`).
4. A dev instance with `STREAM_MONITOR=on` copied from production: no
   socket because `PROCESS_ROLE` is `local` (V263-16b
   `test_no_connection_without_bot_role`).
5. A pending market-entry plan, or a plan-linked trade whose frozen
   `take_profit` is stale: no level from either (V263-17
   `test_plan_linked_trades_take_levels_from_the_plan_only`,
   `test_a_market_entry_has_no_level`).

---

### Task V263-15: `stream_watch` pure parts: filter, levels, selection, touch queue

**Model:** sonnet — a new module of small pure functions and one thread-safe queue, fully pinned by the contract and the tests below.

**Files:**
- Create: `swingbot/core/marketdata/stream_watch.py`
- Create: `tests/marketdata/test_stream_watch.py` (`tests/marketdata/` is already in the `marketdata` suite, `tests/suites.toml:23`; no suite change)

**Interfaces:**
- Consumes: nothing from this plan. Standard library only (`dataclasses`, `re`, `threading`, `collections.deque`, `datetime`, `math`). The module imports nothing from `swingbot.core.planning` (index Architecture: `marketdata` never imports `planning`).
- Produces (index Contracts, V263-15), all module-level in `swingbot/core/marketdata/stream_watch.py`:
  - `STREAM_URL = "wss://stream.data.alpaca.markets/v2/iex"`, `SYMBOL_CAP = 30`, `ROUND_LOT = 100`, `QUEUE_MAX = 256`, `BACKOFF_S = (1, 2, 4, 8, 16, 30)`, `RESYNC_S = 60.0` (the last two are used by V263-16; they are defined here so the constants sit together), `SIDES = ("at_or_above", "at_or_below")`.
  - `INELIGIBLE_CONDITIONS: frozenset[str] = frozenset({"B", "C", "H", "I", "M", "N", "P", "Q", "R", "U", "V", "W", "Z", "4", "7", "9"})`. `"@"`, `"F"` and `"T"` stay eligible (index Handoff 21: Form T must stay eligible or every pre-market print is ignored).
  - `@dataclass(frozen=True) class WatchLevel: symbol: str; price: float; side: str; priority: int; distance_pct: float`. `side` ∈ `SIDES`; `priority` 0 = open position, 1 = pending entry; `distance_pct` = distance from the last known price in % (`math.inf` when unknown).
  - `@dataclass(frozen=True) class Touch: symbol: str; price: float; print_ts: float` (epoch seconds).
  - `qualifies(msg: dict) -> bool`, `touched(levels: Iterable[WatchLevel], price: float) -> bool`, `select_symbols(levels: Iterable[WatchLevel], cap: int = SYMBOL_CAP) -> list[str]`, `parse_print_ts(raw: str) -> float`.
  - `class TouchQueue: __init__(self, maxsize: int = QUEUE_MAX)`; `put(t: Touch) -> bool`; `drain() -> list[Touch]`; attribute `dropped: int`.

**Rules the tests pin:**
- `qualifies` takes one Alpaca trade message (`{"T": "t", "S": sym, "p": price, "s": size, "c": [codes], "t": ts}`). True only when `T == "t"`, `S` is a non-empty string, `p` is a finite number > 0, `s` ≥ `ROUND_LOT`, and no condition code (each `str(c).strip()`) is in `INELIGIBLE_CONDITIONS`. A missing or empty `c` is a regular sale (eligible). Never raises: a malformed message (missing key, `None`, a string price) is `False`.
- `touched`: True when any level is crossed or met: `at_or_above` → `price >= level.price`, `at_or_below` → `price <= level.price`. Empty levels → False.
- `select_symbols`: one entry per symbol, ranked by that symbol's best `(priority, distance_pct)`, ties broken by symbol name; the first `cap` symbols. A symbol with both an open position and a pending entry ranks as an open position.
- `parse_print_ts`: RFC 3339 with up to nanosecond fractions and `Z` or `±HH:MM`. Fractions longer than 6 digits are truncated to the microsecond (`datetime.fromisoformat` rejects 9 digits). No offset means UTC. Anything else raises `ValueError` (V263-16 falls back to the wall clock).
- `TouchQueue` is safe across threads (one `threading.Lock` around a `deque`). `put` never blocks: when `maxsize` items are waiting it returns `False` and adds 1 to `dropped`. `drain` returns every waiting touch in arrival order and empties the queue. `dropped` is cumulative (never reset by `drain`).

- [ ] **Step 1: Write the failing tests** in `tests/marketdata/test_stream_watch.py`

```python
"""v263 Part B: the stream watcher's pure parts (V263-15)."""
import math
import threading
from datetime import datetime, timezone

import pytest

from swingbot.core.marketdata import stream_watch as sw
from swingbot.core.marketdata.stream_watch import Touch, TouchQueue, WatchLevel


def _trade(sym="AAPL", price=100.0, size=100, conds=("@",), ts="2026-12-03T14:30:00Z"):
    msg = {"T": "t", "S": sym, "p": price, "s": size, "t": ts}
    if conds is not None:
        msg["c"] = list(conds)
    return msg


def test_constants_match_the_contract():
    assert sw.STREAM_URL == "wss://stream.data.alpaca.markets/v2/iex"
    assert (sw.SYMBOL_CAP, sw.ROUND_LOT, sw.QUEUE_MAX) == (30, 100, 256)
    assert sw.BACKOFF_S == (1, 2, 4, 8, 16, 30) and sw.RESYNC_S == 60.0
    assert {"B", "C", "H", "I", "M", "N", "P", "Q", "R", "U", "V", "W", "Z", "4", "7", "9"} <= sw.INELIGIBLE_CONDITIONS
    assert not {"@", "F", "T"} & sw.INELIGIBLE_CONDITIONS


@pytest.mark.parametrize("msg, ok", [
    (_trade(), True),
    (_trade(size=100), True),
    (_trade(size=99), False),                      # odd lot
    (_trade(size=1), False),
    (_trade(conds=None), True),                    # no conditions = regular sale
    (_trade(conds=[]), True),
    (_trade(conds=[" "]), True),
    (_trade(conds=["@", "T"]), True),              # Form T stays eligible
    (_trade(conds=["@", "F"]), True),
    (_trade(conds=["@", "I"]), False),             # odd-lot condition
    (_trade(conds=["Z"]), False),                  # sold out of sequence
    (_trade(conds=["4"]), False),
    (_trade(price=0.0), False),
    (_trade(price=float("nan")), False),
    (_trade(price="100"), False),
    (_trade(sym=""), False),
    ({"T": "q", "S": "AAPL", "bp": 1.0, "bs": 100}, False),   # a quote, not a trade
    ({"T": "t"}, False),                           # malformed: never raises
    ({}, False),
])
def test_qualifies_filters_odd_lots_and_ineligible_conditions(msg, ok):
    assert sw.qualifies(msg) is ok


def _lvl(sym, price, side, priority=0, dist=1.0):
    return WatchLevel(sym, price, side, priority, dist)


def test_touched_meets_or_crosses_on_both_sides():
    stop = _lvl("AAPL", 100.0, "at_or_below")
    target = _lvl("AAPL", 110.0, "at_or_above")
    assert sw.touched([stop, target], 100.0)         # exactly at the stop
    assert sw.touched([stop, target], 99.5)          # through the stop
    assert sw.touched([stop, target], 110.0)
    assert sw.touched([stop, target], 111.0)
    assert not sw.touched([stop, target], 105.0)
    assert not sw.touched([], 105.0)


def test_select_symbols_puts_open_positions_first_then_nearest_pending():
    levels = [
        _lvl("PEND_FAR", 50.0, "at_or_above", priority=1, dist=9.0),
        _lvl("OPEN_B", 10.0, "at_or_below", priority=0, dist=5.0),
        _lvl("PEND_NEAR", 20.0, "at_or_above", priority=1, dist=0.5),
        _lvl("OPEN_A", 10.0, "at_or_below", priority=0, dist=5.0),
        _lvl("PEND_NONE", 30.0, "at_or_below", priority=1, dist=math.inf),
        _lvl("OPEN_A", 12.0, "at_or_above", priority=0, dist=2.0),    # same symbol twice
    ]
    assert sw.select_symbols(levels) == ["OPEN_A", "OPEN_B", "PEND_NEAR", "PEND_FAR", "PEND_NONE"]
    assert sw.select_symbols(levels, cap=3) == ["OPEN_A", "OPEN_B", "PEND_NEAR"]


def test_a_symbol_with_a_position_and_a_pending_entry_ranks_as_open():
    levels = [_lvl("X", 1.0, "at_or_above", priority=1, dist=0.1),
              _lvl("Y", 1.0, "at_or_above", priority=1, dist=0.2),
              _lvl("Y", 1.0, "at_or_below", priority=0, dist=8.0)]
    assert sw.select_symbols(levels) == ["Y", "X"]


def test_select_symbols_caps_at_thirty_open_positions_first():
    opens = [_lvl(f"O{i:02d}", 1.0, "at_or_below", 0, float(i)) for i in range(25)]
    pends = [_lvl(f"P{i:02d}", 1.0, "at_or_above", 1, float(i)) for i in range(10)]
    chosen = sw.select_symbols(pends + opens)
    assert len(chosen) == 30
    assert chosen[:25] == [f"O{i:02d}" for i in range(25)]
    assert chosen[25:] == [f"P{i:02d}" for i in range(5)]


def test_parse_print_ts_handles_nanoseconds_and_offsets():
    base = datetime(2026, 12, 3, 14, 30, tzinfo=timezone.utc).timestamp()
    assert sw.parse_print_ts("2026-12-03T14:30:00Z") == base
    assert sw.parse_print_ts("2026-12-03T14:30:00.123456789Z") == pytest.approx(base + 0.123456, abs=1e-7)
    assert sw.parse_print_ts("2026-12-03T14:30:00.5Z") == pytest.approx(base + 0.5)
    assert sw.parse_print_ts("2026-12-03T09:30:00.000000001-05:00") == pytest.approx(base)
    assert sw.parse_print_ts("2026-12-03T14:30:00") == base                   # no offset = UTC
    for bad in ("", "not a time", "2026-12-03", None):
        with pytest.raises(ValueError):
            sw.parse_print_ts(bad)


def test_touch_queue_drains_in_arrival_order():
    q = TouchQueue(maxsize=4)
    a, b = Touch("AAPL", 99.0, 1.0), Touch("MSFT", 300.0, 2.0)
    assert q.put(a) and q.put(b)
    assert q.drain() == [a, b]
    assert q.drain() == []


def test_a_full_queue_drops_and_counts_never_blocks():
    q = TouchQueue(maxsize=3)
    results = [q.put(Touch("AAPL", 99.0, float(i))) for i in range(10)]
    assert results == [True] * 3 + [False] * 7
    assert q.dropped == 7
    assert [t.print_ts for t in q.drain()] == [0.0, 1.0, 2.0]
    assert q.put(Touch("AAPL", 99.0, 11.0))         # room again after a drain
    assert q.dropped == 7                            # cumulative, not reset


def test_touch_queue_is_safe_across_threads():
    q = TouchQueue(maxsize=10_000)

    def producer(n):
        for i in range(1000):
            q.put(Touch(f"S{n}", 1.0, float(i)))

    threads = [threading.Thread(target=producer, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    drained = []
    while any(t.is_alive() for t in threads):
        drained.extend(q.drain())
    for t in threads:
        t.join()
    drained.extend(q.drain())
    assert len(drained) == 4000 and q.dropped == 0


def test_default_queue_size_is_queue_max():
    q = TouchQueue()
    for i in range(sw.QUEUE_MAX):
        assert q.put(Touch("A", 1.0, float(i)))
    assert not q.put(Touch("A", 1.0, 0.0)) and q.dropped == 1


def test_stream_watch_never_imports_planning():
    import ast, inspect
    tree = ast.parse(inspect.getsource(sw))
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in names if "planning" in m]
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watch.py`
Expected: FAIL at collection with `ModuleNotFoundError: No module named 'swingbot.core.marketdata.stream_watch'`.

- [ ] **Step 3: Write `swingbot/core/marketdata/stream_watch.py`**

Module docstring: v263 Part B; a touch is a wake-up, never a fill; this module knows prices and levels only, never trades or plans (levels arrive as `WatchLevel` data from `core/planning/stream_levels.py`); the print handler must stay cheap (one dict lookup, one comparison, one non-blocking put).

The constants, dataclasses and `TouchQueue` follow the Interfaces block. Two pieces the signatures do not determine:

```python
_TS_RE = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)?$")


def parse_print_ts(raw: str) -> float:
    match = _TS_RE.match(raw) if isinstance(raw, str) else None
    if match is None:
        raise ValueError(f"unparseable print timestamp {raw!r}")
    whole, frac, offset = match.groups()
    frac = (frac or "")[:6].ljust(6, "0")
    offset = "+00:00" if offset in (None, "Z") else offset
    return datetime.fromisoformat(f"{whole}.{frac}{offset}").timestamp()


def select_symbols(levels: Iterable[WatchLevel], cap: int = SYMBOL_CAP) -> list[str]:
    best: dict[str, tuple[int, float]] = {}
    for lvl in levels:
        key = (lvl.priority, lvl.distance_pct)
        if lvl.symbol not in best or key < best[lvl.symbol]:
            best[lvl.symbol] = key
    ranked = sorted(best, key=lambda sym: (*best[sym], sym))
    return ranked[:cap]
```

`qualifies` reads the keys with `.get` inside one `try/except (TypeError, ValueError)` returning `False`; check `isinstance(p, (int, float)) and not isinstance(p, bool)` before `math.isfinite(p)` so a string price is rejected without a cast. Keep it a flat chain of early returns (complexity < 15).

- [ ] **Step 4: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watch.py`
Expected: all passed, `0 failed`.

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0 (every new function < 15).

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/stream_watch.py tests/marketdata/test_stream_watch.py
git commit -m "feat(v263): stream_watch pure parts -- print filter, levels, symbol cap, touch queue (V263-15)"
```

### Task V263-16: `StreamWatcher`: auth/subscribe, print handler, backoff, session window, resync, events

**Model:** opus — a long-lived asyncio client with reconnect state, a thread boundary and a shared one-socket-per-account resource, where a wrong guard takes production's socket and a tight loop floods the event log.

**Files:**
- Modify: `swingbot/core/marketdata/stream_watch.py` (V263-15's module): add `StreamError`, `StreamWatcher` (everything but the thread), `_enabled_from_config`, `_tape_open`, `_config_credentials`, `_ws_connect`, `HANDSHAKE_TIMEOUT_S = 10.0`, `RECV_POLL_S = 1.0`
- Modify: `requirements.txt` — one line `websockets==16.0` directly after `alpaca-py==0.44.0` (l.26), with the comment `# v263: Alpaca IEX trade stream (stream_watch.py); already installed transitively, pinned here`
- Create: `tests/marketdata/test_stream_watcher_conn.py`

**Interfaces:**
- Consumes: V263-15 (`WatchLevel`, `Touch`, `TouchQueue`, `qualifies`, `touched`, `select_symbols`, `parse_print_ts`, `STREAM_URL`, `BACKOFF_S`, `RESYNC_S`). V263-1 `config.STREAM_MONITOR` (`"off"`/`"on"`). V261-1 `config.PROCESS_ROLE` (`"bot"` only in the bot container). `config.ALPACA_API_KEY_ID`, `config.ALPACA_API_SECRET_KEY` (`config.py` l.816-821). V261-2 `swingbot.core.infra.events.emit(name, **fields)` with V263-2's catalogue rows `stream.down → {reason, symbols}` and `stream.up → {down_s, symbols}`. `swingbot.core.market.session.is_tape_open()`.
- Produces (index Contracts, V263-16; consumed by V263-19):
  - `class StreamWatcher: __init__(self, *, connect=None, sleep=None, clock=time.monotonic, now_fn=None, enabled=None, in_window=None, credentials=None)`. Defaults: `connect=_ws_connect`, `sleep=asyncio.sleep`, `now_fn=time.time` (wall epoch, for `down_since` and a print with no usable timestamp), `enabled=_enabled_from_config`, `in_window=_tape_open`, `credentials=_config_credentials` (`() -> tuple[str, str]`).
  - `set_levels(levels: list[WatchLevel]) -> None` — thread-safe (one reference swap), callable from the Discord loop; the watcher re-diffs its subscriptions within `RECV_POLL_S`.
  - `touches: TouchQueue`; `async serve(*, max_cycles: int | None = None) -> None`; `status() -> dict` with exactly the keys `connected: bool`, `down_since: float | None` (wall epoch of the first failure of the current outage; `None` while connected and while idle by choice), `symbols: list[str]` (subscribed, sorted), `dropped: int`, `reconnects: int` (failures since start).
  - `connect(url) -> Awaitable[Conn]`, `Conn` = anything with `async send(str)`, `async recv() -> str`, `async close()`; `websockets.asyncio.client.ClientConnection` is one.
  - `_stopping: threading.Event` (V263-16b's `stop()` sets it; `serve` and `_pump` end when it is set).
  - V263-16b adds `start()`, `stop()` and `get_watcher()` (index Contracts) on top of this.

**Behaviour the tests pin:**
- **Gate** (checked before every connect and at every resync): `enabled()` false → `"disabled"`; empty key or secret → `"no_credentials"`; `in_window()` false → `"session_closed"`; else connect. `_enabled_from_config()` is `config.STREAM_MONITOR == "on" and config.PROCESS_ROLE == "bot"`, read on each call so a SIGHUP applies at the next resync. A closed gate sleeps `RESYNC_S` and never opens a socket.
- **Handshake:** Alpaca's JSON protocol (index Handoff 20). Expect a frame holding `{"T": "success", "msg": "connected"}`, send `{"action": "auth", "key": k, "secret": s}`, expect `{"T": "success", "msg": "authenticated"}`. Each `recv` here waits at most `HANDSHAKE_TIMEOUT_S`. Any `{"T": "error"}` (402 auth failed, 406 connection limit exceeded) raises `StreamError(f"{code} {msg}")`.
- **Subscriptions:** wanted = `select_symbols(levels)` (30 cap). After auth, and whenever `set_levels` was called or the 60 s resync falls due, send `{"action": "unsubscribe", "trades": sorted(removed)}` then `{"action": "subscribe", "trades": [added, in select order]}`; an empty diff sends nothing.
- **Frames:** each frame is a JSON array (a lone object is treated as a one-element array). `"t"` messages go to the print handler; an `"error"` message mid-session raises `StreamError`; anything else (subscription acks) is ignored; a frame that is not JSON is logged at debug and skipped.
- **Print handler** (the only per-print work): `qualifies(msg)` → levels of `msg["S"]` from the current dict → `touched(levels, price)` → `touches.put(Touch(sym, price, ts))` with `ts = parse_print_ts(msg["t"])`, or `now_fn()` when that raises `ValueError`.
- **Failure** (connect raises, handshake error, `recv` raises, `StreamError`): close the conn, `connected = False`, subscriptions cleared, `reconnects += 1`, sleep `BACKOFF_S[min(failures, 5)]` then `failures += 1`. `stream.down(reason=f"{type(exc).__name__}: {exc}"[:200], symbols=<subscribed count before the loss>)` is emitted only on the transition into an outage (`down_since` was `None`); later failures of the same outage only log a warning. Never a tight loop: every failure sleeps.
- **Up:** after auth, `failures = 0`, `connected = True`, `down_since = None`, and `stream.up(down_s=round(now_fn() - down_since, 3) or None when there was no outage, symbols=len(wanted))`.
- **Clean close** (gate closes at a resync, or `stop()`): close the conn, emit `stream.down(reason=<"disabled" | "no_credentials" | "session_closed" | "stopped">, symbols=<count>)`, `down_since` stays `None`, no backoff sleep.
- The watcher never imports `planning`, `tracking` or v262's `md_loop`, and never touches trade or plan state (spec § Error handling; V263-16b pins the imports).
- The defaults (`_enabled_from_config`, `_config_credentials`, `_tape_open`) are built here because `__init__` needs them; V263-16b tests them.

- [ ] **Step 1: Write the failing tests** in `tests/marketdata/test_stream_watcher_conn.py` (no socket ever opens: every test injects `connect`)

```python
"""v263 Part B: StreamWatcher connection behaviour with a fake websocket (V263-16)."""
import asyncio
import json

import pytest

from swingbot.core.infra import event_catalogue, events
from swingbot.core.marketdata import stream_watch as sw
from swingbot.core.marketdata.stream_watch import StreamWatcher, Touch, WatchLevel


def frame(*msgs):
    return json.dumps(list(msgs))


CONNECTED = frame({"T": "success", "msg": "connected"})
AUTHED = frame({"T": "success", "msg": "authenticated"})
NANO_TS = "2026-12-03T14:30:00.123456789Z"


class Closed(Exception):
    pass


class FakeConn:
    """Scripted frames: a str is returned, an Exception raised, a callable called then returned."""

    def __init__(self, *frames):
        self.frames, self.sent, self.closed = list(frames), [], False

    async def send(self, text):
        self.sent.append(json.loads(text))

    async def recv(self):
        if not self.frames:
            raise Closed("end of script")
        item = self.frames.pop(0)
        if isinstance(item, Exception):
            raise item
        return item() if callable(item) else item

    async def close(self):
        self.closed = True


class Connector:
    def __init__(self, *conns):
        self.conns, self.urls = list(conns), []

    async def __call__(self, url):
        self.urls.append(url)
        item = self.conns.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Sleeps:
    def __init__(self):
        self.calls = []

    async def __call__(self, seconds):
        self.calls.append(seconds)


class Clock:
    def __init__(self, t=0.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def emitted(monkeypatch):
    seen = []

    def fake(name, **fields):
        assert event_catalogue.problem(name, fields) is None, event_catalogue.problem(name, fields)
        seen.append((name, fields))

    monkeypatch.setattr(events, "emit", fake)
    return seen


MSFT_STOP = WatchLevel("MSFT", 300.0, "at_or_below", 0, 1.0)
AAPL_ENTRY = WatchLevel("AAPL", 200.0, "at_or_above", 1, 0.5)
NVDA_ENTRY = WatchLevel("NVDA", 150.0, "at_or_above", 1, 3.0)


def _watcher(connect, *, enabled=lambda: True, in_window=lambda: True, clock=None,
             now=None, levels=(MSFT_STOP,)):
    w = StreamWatcher(connect=connect, sleep=Sleeps(), clock=clock or Clock(),
                      now_fn=now or Clock(1000.0), enabled=enabled, in_window=in_window,
                      credentials=lambda: ("KEY", "SECRET"))
    w.set_levels(list(levels))
    return w


def _run(w, cycles):
    asyncio.run(w.serve(max_cycles=cycles))


def _trade(sym, price, size=100, conds=("@",), ts=NANO_TS):
    return {"T": "t", "S": sym, "p": price, "s": size, "c": list(conds), "t": ts}


def test_auth_then_subscribe_in_priority_order(emitted):
    conn = FakeConn(CONNECTED, AUTHED)
    connect = Connector(conn)
    w = _watcher(connect, levels=[NVDA_ENTRY, AAPL_ENTRY, MSFT_STOP])
    _run(w, 1)
    assert connect.urls == [sw.STREAM_URL]
    assert conn.sent == [{"action": "auth", "key": "KEY", "secret": "SECRET"},
                         {"action": "subscribe", "trades": ["MSFT", "AAPL", "NVDA"]}]
    assert conn.closed
    assert ("stream.up", {"down_s": None, "symbols": 3}) in emitted


def test_one_qualifying_print_at_a_level_is_one_touch(emitted):
    conn = FakeConn(CONNECTED, AUTHED,
                    frame(_trade("MSFT", 299.0, size=50),          # odd lot
                          _trade("MSFT", 298.0, conds=("@", "I")),  # ineligible condition
                          _trade("MSFT", 301.0),                    # above the stop: no touch
                          _trade("MSFT", 299.5, size=200)),         # the touch
                    "not json at all",                              # skipped, stream continues
                    frame(_trade("ZZZZ", 1.0)),                     # no level for this symbol
                    frame({"T": "subscription", "trades": ["MSFT"]}))
    w = _watcher(Connector(conn))
    _run(w, 1)
    assert w.touches.drain() == [Touch("MSFT", 299.5, sw.parse_print_ts(NANO_TS))]


def test_a_print_without_a_usable_timestamp_uses_the_wall_clock(emitted):
    conn = FakeConn(CONNECTED, AUTHED, frame(_trade("MSFT", 299.0, ts="garbage")))
    w = _watcher(Connector(conn), now=Clock(1234.5))
    _run(w, 1)
    assert w.touches.drain() == [Touch("MSFT", 299.0, 1234.5)]


def test_a_stream_error_frame_is_a_failure_and_backs_off(emitted):
    limit = frame({"T": "error", "code": 406, "msg": "connection limit exceeded"})
    conns = [FakeConn(CONNECTED, limit) for _ in range(7)]
    w = _watcher(Connector(*conns))
    _run(w, 7)
    assert w._sleep.calls == [1, 2, 4, 8, 16, 30, 30]
    assert all(c.closed and c.sent == [{"action": "auth", "key": "KEY", "secret": "SECRET"}] for c in conns)
    downs = [f for n, f in emitted if n == "stream.down"]
    assert len(downs) == 1 and "406" in downs[0]["reason"]                 # one event per outage
    assert w.status() == {"connected": False, "down_since": 1000.0, "symbols": [],
                          "dropped": 0, "reconnects": 7}


def test_backoff_resets_after_a_good_session_and_up_reports_the_outage(emitted):
    now = Clock(1000.0)
    good = FakeConn(CONNECTED, AUTHED, Closed("server went away"))

    async def connect(url, _seq=[OSError("refused"), good]):
        item = _seq.pop(0)
        if isinstance(item, Exception):
            raise item
        now.t = 1012.25
        return item

    w = _watcher(connect, now=now)
    _run(w, 2)
    assert w._sleep.calls == [1, 1]
    names = [(n, f) for n, f in emitted]
    assert names[0] == ("stream.down", {"reason": "OSError: refused", "symbols": 0})
    assert names[1] == ("stream.up", {"down_s": 12.25, "symbols": 1})
    assert names[2][0] == "stream.down" and "server went away" in names[2][1]["reason"]
    assert names[2][1]["symbols"] == 1


def test_set_levels_resubscribes_and_unsubscribes(emitted):
    holder = {}

    def swap_levels():
        holder["w"].set_levels([MSFT_STOP, NVDA_ENTRY])
        return frame({"T": "subscription", "trades": ["MSFT", "AAPL"]})

    conn = FakeConn(CONNECTED, AUTHED, swap_levels)
    w = holder["w"] = _watcher(Connector(conn), levels=[MSFT_STOP, AAPL_ENTRY])
    _run(w, 1)
    assert conn.sent[1:] == [{"action": "subscribe", "trades": ["MSFT", "AAPL"]},
                             {"action": "unsubscribe", "trades": ["AAPL"]},
                             {"action": "subscribe", "trades": ["NVDA"]}]


@pytest.mark.parametrize("gate, reason", [("enabled", "disabled"), ("in_window", "session_closed")])
def test_a_closed_gate_disconnects_at_the_next_resync(emitted, gate, reason):
    flag, clock = {"open": True}, Clock(0.0)

    def tick():
        flag["open"], clock.t = False, sw.RESYNC_S + 1      # SIGHUP to off, or 20:00 ET
        return frame({"T": "subscription", "trades": ["MSFT"]})

    conn = FakeConn(CONNECTED, AUTHED, tick, frame(_trade("MSFT", 1.0)))
    connect = Connector(conn)
    w = _watcher(connect, clock=clock, **{gate: lambda: flag["open"]})
    _run(w, 2)
    assert conn.closed and conn.frames, "closed at the resync, before reading on"
    assert emitted[-1] == ("stream.down", {"reason": reason, "symbols": 1})
    assert w._sleep.calls == [sw.RESYNC_S]                  # idle wait, no backoff
    assert len(connect.urls) == 1
    assert w.status()["connected"] is False and w.status()["down_since"] is None


def test_outside_the_session_no_socket_opens(emitted):
    connect = Connector()
    w = _watcher(connect, in_window=lambda: False)
    _run(w, 3)
    assert connect.urls == [] and w._sleep.calls == [sw.RESYNC_S] * 3 and emitted == []


```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watcher_conn.py`
Expected: FAIL at import with `ImportError: cannot import name 'StreamWatcher'`.

- [ ] **Step 3: Implement in `swingbot/core/marketdata/stream_watch.py`**

The outer loop and the in-session loop, which the contract does not determine:

```python
    async def serve(self, *, max_cycles: int | None = None) -> None:
        cycles = 0
        while not self._stopping.is_set() and (max_cycles is None or cycles < max_cycles):
            cycles += 1
            if self._gate() is not None:
                await self._sleep(RESYNC_S)
                continue
            try:
                reason = await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:                 # every stream failure backs off; trade state untouched
                await self._fail(exc)
            else:
                self._closed_cleanly(reason)

    async def _pump(self, conn) -> str:
        next_resync = self._clock() + RESYNC_S
        await self._sync_subscriptions(conn)
        while not self._stopping.is_set():
            if self._clock() >= next_resync:
                reason = self._gate()
                if reason is not None:
                    return reason
                next_resync = self._clock() + RESYNC_S
                self._levels_changed.set()
            if self._levels_changed.is_set():
                await self._sync_subscriptions(conn)
            try:
                raw = await asyncio.wait_for(conn.recv(), timeout=RECV_POLL_S)
            except asyncio.TimeoutError:
                continue
            self._handle_frame(raw)
        return "stopped"
```

The rest follows "Behaviour the tests pin", one small method each: `_gate() -> str | None`; `async _session() -> str` (connect, `_handshake`, `_mark_up`, `_pump`; `finally` closes the conn under `contextlib.suppress(Exception)` and sets `connected = False`); `async _handshake(conn)` / `async _expect(conn, want: str)`; `_mark_up()`; `async _fail(exc)`; `_closed_cleanly(reason: str)`; `async _sync_subscriptions(conn)` (clears `_levels_changed` first); `_handle_frame(raw: str)`; `_on_trade(msg: dict)`.

`_session`'s cancellation path (V263-16b's `stop()`) emits `stream.down(reason="stopped", ...)` only when it was connected.

State: `_state: tuple[tuple[WatchLevel, ...], dict[str, tuple[WatchLevel, ...]]]` swapped whole by `set_levels` (the handler reads it once per print, no lock); `_levels_changed: threading.Event`; `_stopping: threading.Event`; `_subscribed: set[str]` (watcher thread only); `_connected`, `_down_since`, `_failures`, `_reconnects`; the injected callables as `_connect`, `_sleep`, `_clock`, `_now_fn`, `_enabled`, `_in_window`, `_credentials` (the tests read `_sleep`). V263-16b adds the thread fields.

Defaults:

```python
async def _ws_connect(url: str):
    from websockets.asyncio.client import connect
    return await connect(url, open_timeout=HANDSHAKE_TIMEOUT_S)


def _enabled_from_config() -> bool:
    return config.STREAM_MONITOR == "on" and config.PROCESS_ROLE == "bot"


def _config_credentials() -> tuple[str, str]:
    return (config.ALPACA_API_KEY_ID or "", config.ALPACA_API_SECRET_KEY or "")
```

`_tape_open() -> bool` imports `swingbot.core.market.session` inside the function and returns `session.is_tape_open()`, so importing `stream_watch` stays cheap. Every method ends under complexity 15.

Then add the `requirements.txt` line from **Files**.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watcher_conn.py`
Expected: all passed, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watch.py`
Expected: all passed (V263-15 unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/stream_watch.py tests/marketdata/test_stream_watcher_conn.py requirements.txt
git commit -m "feat(v263): StreamWatcher -- Alpaca IEX auth/subscribe, print handler, backoff, session gate, resync (V263-16)"
```

### Task V263-16b: `StreamWatcher` thread lifecycle, `get_watcher`, role and import guards

**Model:** opus — a daemon thread with its own event loop stopped from another thread, plus the guard that keeps a dev instance off production's one Alpaca socket.

**Files:**
- Modify: `swingbot/core/marketdata/stream_watch.py` — add `StreamWatcher.start`, `StreamWatcher.stop`, `StreamWatcher._run`, the thread fields, `get_watcher`, `_WATCHER`, `_WATCHER_LOCK`
- Modify: `tests/marketdata/test_stream_watcher_conn.py` (V263-16's file; append the tests below, reusing its `Connector`, `Sleeps`, `_run` and `emitted`)

**Interfaces:**
- Consumes: V263-16 (`StreamWatcher` with `serve`, `_stopping: threading.Event`, `_gate`, the defaults `_enabled_from_config`, `_config_credentials`, `_tape_open`, `_ws_connect`). V263-1 `config.STREAM_MONITOR`, V261-1 `config.PROCESS_ROLE`.
- Produces (index Contracts, V263-16; consumed by V263-19):
  - `StreamWatcher.start() -> None` — under `_thread_lock`: return if `_thread` is alive; clear `_stopping`; start `threading.Thread(target=self._run, name="stream-watch", daemon=True)`. Idempotent while alive.
  - `StreamWatcher.stop(timeout: float = 5.0) -> None` — set `_stopping`; when `_loop` and `_task` both exist, `loop.call_soon_threadsafe(task.cancel)` under `contextlib.suppress(RuntimeError)` (the loop may have just closed); join `_thread` with `timeout`. Safe to call before `start()` and twice.
  - `get_watcher() -> StreamWatcher` — a module singleton (`_WATCHER`), created on first call under `_WATCHER_LOCK` with every default; never started by the call.
  - Thread fields: `_thread: threading.Thread | None`, `_loop: asyncio.AbstractEventLoop | None`, `_task: asyncio.Task | None`, `_thread_lock: threading.Lock` (set in `__init__`).

**Rules the tests pin:**
- `_run()` makes a new event loop with `asyncio.new_event_loop()` (never v262's `md_loop`, never the Discord loop), stores it in `_loop`, runs `_task = loop.create_task(self.serve())` with `run_until_complete`, swallows `asyncio.CancelledError`, logs any other exception with `log.exception("stream watcher stopped; the 60 s poll covers every symbol")` (a crashed watcher never takes the bot down: the poll is the backstop), then closes the loop and sets `_loop = None`.
- No socket opens unless `STREAM_MONITOR == "on"` **and** `PROCESS_ROLE == "bot"` (Global Constraints; the spec's one-connection-per-account rule), and none without both Alpaca keys.
- The module imports nothing from `planning`, `tracking` or `md_loop` (index Architecture; spec § Error handling: stream exceptions never touch trade state).

- [ ] **Step 1: Append the failing tests** to `tests/marketdata/test_stream_watcher_conn.py`, adding `import ast`, `import inspect`, `import threading`, `import time` and `from swingbot import config` to its imports

```python
def test_no_connection_without_bot_role(monkeypatch, emitted):
    async def no_socket(url):
        raise AssertionError("a test must never open a socket")

    monkeypatch.setattr(sw, "_ws_connect", no_socket)
    monkeypatch.setattr(config, "STREAM_MONITOR", "on")
    monkeypatch.setattr(config, "PROCESS_ROLE", "local")      # dev box with production's .env
    w = StreamWatcher(sleep=Sleeps(), in_window=lambda: True, credentials=lambda: ("K", "S"))
    _run(w, 1)
    assert w._sleep.calls == [sw.RESYNC_S] and emitted == []
    assert sw._enabled_from_config() is False
    monkeypatch.setattr(config, "PROCESS_ROLE", "bot")
    assert sw._enabled_from_config() is True
    monkeypatch.setattr(config, "STREAM_MONITOR", "off")
    assert sw._enabled_from_config() is False


def test_missing_credentials_never_connect(monkeypatch, emitted):
    connect = Connector()
    w = StreamWatcher(connect=connect, sleep=Sleeps(), enabled=lambda: True,
                      in_window=lambda: True, credentials=lambda: ("KEY", ""))
    _run(w, 2)
    assert connect.urls == [] and w._sleep.calls == [sw.RESYNC_S] * 2
    monkeypatch.setattr(config, "ALPACA_API_KEY_ID", "")
    monkeypatch.setattr(config, "ALPACA_API_SECRET_KEY", "s")
    assert sw._config_credentials() == ("", "s")


def _wait_for_loop(w):
    deadline = time.monotonic() + 5
    while w._loop is None and time.monotonic() < deadline:
        time.sleep(0.01)
    return w._loop


def test_start_runs_on_its_own_daemon_thread_and_stop_joins():
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.start()
    thread = w._thread
    w.start()                                               # idempotent while alive
    assert w._thread is thread and thread.name == "stream-watch" and thread.daemon
    assert thread is not threading.current_thread()
    assert _wait_for_loop(w) is not None
    w.stop(timeout=5)                                       # cancels the 60 s idle sleep
    assert not thread.is_alive() and w._loop is None


def test_stop_before_start_and_twice_is_harmless():
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.stop(timeout=0.1)
    w.start()
    _wait_for_loop(w)
    w.stop(timeout=5)
    w.stop(timeout=5)
    assert not w._thread.is_alive()


def test_start_after_stop_runs_a_fresh_thread():
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
    w.start()
    _wait_for_loop(w)
    w.stop(timeout=5)
    first = w._thread
    w.start()
    assert w._thread is not first and w._thread.is_alive()
    _wait_for_loop(w)
    w.stop(timeout=5)


def test_a_crashing_serve_ends_the_thread_without_raising(monkeypatch, caplog):
    w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))

    async def boom(**_):
        raise RuntimeError("bug in the watcher")

    monkeypatch.setattr(w, "serve", boom)
    w.start()
    w._thread.join(5)
    assert not w._thread.is_alive()
    assert "stream watcher stopped" in caplog.text


def test_the_watcher_loop_is_not_the_callers_loop():
    seen = {}

    async def caller():
        seen["caller"] = asyncio.get_running_loop()
        w = StreamWatcher(enabled=lambda: False, credentials=lambda: ("K", "S"))
        w.start()
        seen["watcher"] = await asyncio.to_thread(_wait_for_loop, w)
        w.stop(timeout=5)

    asyncio.run(caller())
    assert seen["watcher"] is not None and seen["watcher"] is not seen["caller"]


def test_get_watcher_is_one_unstarted_instance(monkeypatch):
    monkeypatch.setattr(sw, "_WATCHER", None)
    first = sw.get_watcher()
    assert sw.get_watcher() is first and first._thread is None


def test_the_watcher_never_imports_trade_state_or_md_loop():
    tree = ast.parse(inspect.getsource(sw))
    mods = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    mods += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in mods if any(k in m for k in ("planning", "tracking", "md_loop"))]
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watcher_conn.py`
Expected: the V263-16 tests pass; the new thread tests FAIL with `AttributeError: 'StreamWatcher' object has no attribute 'start'` and `get_watcher` is missing. The role and credentials tests may already pass on V263-16's gate: that is expected, they pin it.

- [ ] **Step 3: Implement** `start`, `stop`, `_run`, the thread fields in `__init__`, and `get_watcher` in `swingbot/core/marketdata/stream_watch.py`, as the Interfaces block and the rules above state. `_run` is the only place a loop is created; it never calls `asyncio.get_event_loop()` or `asyncio.set_event_loop()` on another thread's behalf.

- [ ] **Step 4: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_stream_watcher_conn.py`
Expected: all passed, `0 failed`, no thread left running (the file finishes in a few seconds; a hang means `stop()` did not cancel the idle sleep).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/marketdata/stream_watch.py tests/marketdata/test_stream_watcher_conn.py
git commit -m "feat(v263): StreamWatcher thread lifecycle, get_watcher, role and import guards (V263-16b)"
```

### Task V263-17: `stream_levels`: levels from open trades and pending plans; dirty flag

**Model:** sonnet — a pure mapping from trade and plan records to level data, with one module flag and a one-line hook, where the trap is which record owns a plan-linked trade's levels.

**Files:**
- Create: `swingbot/core/planning/stream_levels.py`
- Create: `tests/planning/test_stream_levels.py` (`test_s*` is in the `planning` suite via `tests/planning/test_[q-z]*.py`; no suite change)
- Modify: `swingbot/core/scanning/scan_run.py` — one import beside `from swingbot.core.planning import rebuild` (l.43) and one `stream_levels.mark_dirty()` in `_persist_plan_v2` (l.462-485)

**Interfaces:**
- Consumes: V263-15 `WatchLevel(symbol, price, side, priority, distance_pct)` from `swingbot.core.marketdata.stream_watch`. `swingbot.core.planning.plan_types.PlanStatus` (`PENDING`, `ACTIVE`, `PARTIAL`) and `effective_stop(plan)` (= `working_stop` or `stop_loss`). `swingbot.core.marketdata.asset_class.classify(symbol) -> str` (verdicts `equity`, `etf`, `index`, `fx`, `future`, `crypto`, `spot_metal`). `TradeLog().get_trades(status="open", limit=None)` (`swingbot/core/tracking/performance.py:1411`; trade dicts carry `ticker`, `direction` `"bullish"|"bearish"`, `stop_loss`, `take_profit`, `plan_id` — `None` for a non-plan trade). `PlanStore().open_plans()` (`plan_store.py:142`; PENDING, ACTIVE, PARTIAL plans).
- Produces (index Contracts, V263-17; consumed by V263-18 and V263-19):
  - `streamable(ticker: str) -> bool` — `classify(ticker) in ("equity", "etf")`; False for an empty ticker, futures (`GC=F`, `SI=F`), spot metals (`XAUUSD`, `XAGUSD`), indices, fx and crypto (Alpaca's IEX stream carries US stocks and ETFs only; the rest stays on the poll).
  - `build_levels(open_trades: list[dict], plans: list, prices: dict | None = None) -> list[WatchLevel]`.
  - `current_levels(prices: dict | None = None) -> list[WatchLevel]` — reads both stores (imports `TradeLog` and `PlanStore` inside the function, as `plan_manager.run_manager_tick` does); a store error propagates so the caller keeps its previous levels instead of unsubscribing everything.
  - `mark_dirty() -> None`; `take_dirty() -> bool` — a module flag under a `threading.Lock`; `take_dirty` returns the flag and clears it in one step. The flag starts `True`, so the first read after start-up loads the levels.

**Level rules (the tests pin each):**

| Source | Levels | Priority |
|---|---|---|
| ACTIVE plan | `effective_stop(plan)` and `tp1` | 0 |
| PARTIAL plan | `effective_stop(plan)` and `tp2` (none when `tp2 is None`) | 0 |
| PENDING plan, `entry_type == "stop_entry"` | `trigger_price`: bullish `at_or_above`, bearish `at_or_below` | 1 |
| PENDING plan, `entry_type == "limit"` | `trigger_price`: bullish `at_or_below`, bearish `at_or_above` | 1 |
| PENDING plan, `entry_type == "market"` | none (it fills at the next poll, there is no price to wait for) | — |
| open trade with no `plan_id` | `stop_loss` and `take_profit` (what `close_if_live_price_hit` compares, `performance.py:1842-1849`) | 0 |
| open trade with a `plan_id` | none from the trade: its frozen `take_profit`/`stop_loss` go stale once the manager moves the stop or takes TP1; its levels come from its plan above, and a plan-linked trade whose plan is not open has no level | — |

- Exit sides: bullish stop `at_or_below`, target `at_or_above`; bearish the reverse.
- A level price that is `None`, not finite or ≤ 0 is skipped. A symbol that is not `streamable` gets no level.
- `distance_pct` = `abs(last − level) / last × 100` with `last = prices.get(symbol)` when it is a positive number, else `math.inf`.
- Symbols are upper-cased. A level is data only: nothing here writes a trade or a plan.

- [ ] **Step 1: Write the failing tests** in `tests/planning/test_stream_levels.py`

```python
"""v263 Part B: watcher levels from open trades and open plans (V263-17)."""
import math
from types import SimpleNamespace

import pytest
import sqlalchemy.exc as sa_exc

from swingbot.core.db import write_failure
from swingbot.core.marketdata.stream_watch import WatchLevel
from swingbot.core.planning import stream_levels as sl
from swingbot.core.scanning import scan_run


@pytest.fixture(autouse=True)
def clean_flag(monkeypatch):
    monkeypatch.setattr(sl, "_dirty", False)


def _plan(plan_id="P1", ticker="AAPL", status="ACTIVE", direction="bullish", entry_type="stop_entry",
          trigger=100.0, stop=95.0, working_stop=None, tp1=110.0, tp2=120.0):
    return SimpleNamespace(plan_id=plan_id, ticker=ticker, status=status, direction=direction,
                           entry_type=entry_type, trigger_price=trigger, stop_loss=stop,
                           working_stop=working_stop, tp1=tp1, tp2=tp2)


def _trade(ticker="MSFT", direction="bullish", stop=290.0, tp=320.0, plan_id=None):
    return {"ticker": ticker, "direction": direction, "stop_loss": stop, "take_profit": tp,
            "plan_id": plan_id, "status": "open"}


def _by(levels):
    return sorted((l.symbol, l.price, l.side, l.priority) for l in levels)


@pytest.mark.parametrize("ticker, ok", [
    ("AAPL", True), ("SPY", True), ("GC=F", False), ("SI=F", False),
    ("XAUUSD", False), ("XAGUSD", False), ("^GSPC", False), ("", False),
])
def test_streamable_is_us_stocks_and_etfs_only(ticker, ok):
    assert sl.streamable(ticker) is ok


def test_an_active_plan_watches_its_working_stop_and_tp1():
    plan = _plan(status="ACTIVE", stop=95.0, working_stop=101.0)
    assert _by(sl.build_levels([], [plan])) == [("AAPL", 101.0, "at_or_below", 0),
                                                ("AAPL", 110.0, "at_or_above", 0)]


def test_a_partial_plan_watches_its_stop_and_tp2_and_a_bearish_one_flips_sides():
    partial = _plan(status="PARTIAL", working_stop=100.0, tp2=120.0)
    runner = _plan(plan_id="P2", ticker="NVDA", status="PARTIAL", tp2=None, stop=50.0)
    short = _plan(plan_id="P3", ticker="TSLA", status="ACTIVE", direction="bearish", stop=210.0, tp1=180.0)
    assert _by(sl.build_levels([], [partial, runner, short])) == [
        ("AAPL", 100.0, "at_or_below", 0), ("AAPL", 120.0, "at_or_above", 0),
        ("NVDA", 50.0, "at_or_below", 0),
        ("TSLA", 180.0, "at_or_below", 0), ("TSLA", 210.0, "at_or_above", 0)]


@pytest.mark.parametrize("direction, entry_type, side", [
    ("bullish", "stop_entry", "at_or_above"), ("bearish", "stop_entry", "at_or_below"),
    ("bullish", "limit", "at_or_below"), ("bearish", "limit", "at_or_above"),
])
def test_a_pending_entry_watches_its_trigger(direction, entry_type, side):
    plan = _plan(status="PENDING", direction=direction, entry_type=entry_type, trigger=100.0)
    assert _by(sl.build_levels([], [plan])) == [("AAPL", 100.0, side, 1)]


def test_a_market_entry_has_no_level():
    plan = _plan(status="PENDING", entry_type="market", trigger=100.0)
    assert sl.build_levels([], [plan]) == []


def test_a_non_plan_trade_watches_its_stop_and_take_profit():
    long_, short = _trade(), _trade(ticker="QQQ", direction="bearish", stop=510.0, tp=480.0)
    assert _by(sl.build_levels([long_, short], [])) == [
        ("MSFT", 290.0, "at_or_below", 0), ("MSFT", 320.0, "at_or_above", 0),
        ("QQQ", 480.0, "at_or_below", 0), ("QQQ", 510.0, "at_or_above", 0)]


def test_plan_linked_trades_take_levels_from_the_plan_only():
    plan = _plan(plan_id="P1", ticker="AAPL", status="PARTIAL", working_stop=104.0, tp2=125.0)
    linked = _trade(ticker="AAPL", stop=95.0, tp=110.0, plan_id="P1")     # frozen, stale after TP1
    orphan = _trade(ticker="AMD", stop=90.0, tp=130.0, plan_id="GONE")     # its plan is not open
    assert _by(sl.build_levels([linked, orphan], [plan])) == [
        ("AAPL", 104.0, "at_or_below", 0), ("AAPL", 125.0, "at_or_above", 0)]


def test_futures_metals_and_bad_prices_get_no_level():
    trades = [_trade(ticker="GC=F"), _trade(ticker="XAUUSD"),
              _trade(ticker="IBM", stop=None, tp=float("nan")), _trade(ticker="ORCL", stop=0.0, tp=-1.0)]
    plans = [_plan(ticker="SI=F"), _plan(plan_id="P9", ticker="XAGUSD", status="PENDING")]
    assert sl.build_levels(trades, plans) == []


def test_distance_is_percent_from_the_last_price_or_infinite():
    pending = _plan(status="PENDING", trigger=102.0)
    far = _plan(plan_id="P2", ticker="NVDA", status="PENDING", trigger=150.0)
    levels = {l.symbol: l for l in sl.build_levels([], [pending, far], {"AAPL": 100.0, "NVDA": 0.0})}
    assert levels["AAPL"].distance_pct == pytest.approx(2.0)
    assert math.isinf(levels["NVDA"].distance_pct)
    assert all(isinstance(l, WatchLevel) for l in levels.values())


def test_lower_case_tickers_are_upper_cased():
    assert {l.symbol for l in sl.build_levels([_trade(ticker="msft")], [])} == {"MSFT"}


def test_current_levels_reads_open_trades_and_open_plans(monkeypatch):
    import swingbot.core.planning.plan_store as plan_store_mod
    import swingbot.core.tracking.performance as perf_mod
    calls = {}

    class FakeLog:
        def get_trades(self, **kw):
            calls["trades"] = kw
            return [_trade()]

    class FakeStore:
        def open_plans(self):
            return [_plan(status="PENDING")]

    monkeypatch.setattr(perf_mod, "TradeLog", FakeLog)
    monkeypatch.setattr(plan_store_mod, "PlanStore", FakeStore)
    levels = sl.current_levels({"AAPL": 99.0})
    assert calls["trades"] == {"status": "open", "limit": None}
    assert {l.symbol for l in levels} == {"MSFT", "AAPL"}


def test_current_levels_lets_a_store_error_propagate(monkeypatch):
    import swingbot.core.tracking.performance as perf_mod

    class Broken:
        def get_trades(self, **kw):
            raise RuntimeError("db down")

    monkeypatch.setattr(perf_mod, "TradeLog", Broken)
    with pytest.raises(RuntimeError):
        sl.current_levels()


def test_take_dirty_returns_and_clears_the_flag():
    assert sl.take_dirty() is False
    sl.mark_dirty()
    sl.mark_dirty()
    assert sl.take_dirty() is True
    assert sl.take_dirty() is False


def test_the_flag_starts_dirty_on_import():
    import importlib
    fresh = importlib.reload(sl)
    assert fresh.take_dirty() is True


class _Plan:
    plan_id = "P1"


def test_a_stored_plan_marks_the_levels_dirty(monkeypatch):
    class Store:
        def add(self, plan):
            pass

    monkeypatch.setattr(scan_run, "PlanStore", Store)
    monkeypatch.setattr(scan_run, "log_plan_armed", lambda p: None)
    scan_run._persist_plan_v2(_Plan())
    assert sl.take_dirty() is True


def test_a_failed_store_never_marks_dirty(monkeypatch):
    class Soft:
        def add(self, plan):
            raise ValueError("bad plan")                       # logged, not halting

    class Hard:
        def add(self, plan):
            raise sa_exc.OperationalError("INSERT INTO plans", {}, Exception("server closed"))

    monkeypatch.setattr(scan_run, "log_plan_armed", lambda p: None)
    monkeypatch.setattr(scan_run, "PlanStore", Soft)
    scan_run._persist_plan_v2(_Plan())
    monkeypatch.setattr(scan_run, "PlanStore", Hard)
    with pytest.raises(write_failure.StoreWriteHalt):
        scan_run._persist_plan_v2(_Plan())
    assert sl.take_dirty() is False
```

`test_the_flag_starts_dirty_on_import` reloads the module; `scan_run` imported `stream_levels` as a module object, so the reload rebinds the same object's attributes and later tests still see one flag.

- [ ] **Step 2: Run the tests to see them fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_stream_levels.py`
Expected: FAIL at import with `ImportError: cannot import name 'stream_levels' from 'swingbot.core.planning'`.

- [ ] **Step 3: Write `swingbot/core/planning/stream_levels.py`**

Module docstring: v263 Part B; turns open trades and open plans into `WatchLevel` data for `stream_watch` (which never imports `planning`); a level only wakes the existing monitors, the manager re-reads its own plans and quotes, so a stale level costs at most one extra tick; `mark_dirty` is called after a plan is stored (`scan_run._persist_plan_v2`) and when the monitor closes or transitions anything (V263-18); the 60 s resync in V263-19 catches the rest, admin-side writes included (index Handoff 17).

Table-drive the sides so `build_levels` stays flat (complexity < 15):

```python
_EXIT_SIDES = {"bullish": ("at_or_below", "at_or_above"),      # (stop, target)
               "bearish": ("at_or_above", "at_or_below")}
_ENTRY_SIDES = {("stop_entry", "bullish"): "at_or_above", ("stop_entry", "bearish"): "at_or_below",
                ("limit", "bullish"): "at_or_below", ("limit", "bearish"): "at_or_above"}
```

Helpers, each small: `_level(symbol, price, side, priority, prices) -> WatchLevel | None` (the price and distance rules), `_exit_levels(symbol, direction, stop, target, prices) -> list[WatchLevel]`, `_plan_levels(plan, prices) -> list[WatchLevel]` (by status, per the table), `_trade_levels(trade, prices) -> list[WatchLevel]` (non-plan trades only). `build_levels` walks `plans` through `_plan_levels` and `open_trades` through `_trade_levels`, skipping symbols that are not `streamable`, and drops the `None`s.

- [ ] **Step 4: Hook `_persist_plan_v2`** in `swingbot/core/scanning/scan_run.py`

Add `from swingbot.core.planning import stream_levels` after l.43. In `_persist_plan_v2`, call `stream_levels.mark_dirty()` on the line after the `try/except` block (only reached when `PlanStore().add` succeeded) and before `log_plan_armed(plan_v2)`. Nothing else in the function changes.

- [ ] **Step 5: Run the tests to see them pass**

Run: `python scripts/dev/testrun.py file tests/planning/test_stream_levels.py`
Expected: all passed, `0 failed`.

Run: `python scripts/dev/testrun.py file tests/scanning/test_scan_rebuild_wiring.py`
Expected: all passed (`_persist_plan_v2`'s age stamp unchanged).

Run: `python scripts/dev/testrun.py file tests/commands/test_store_write_halt.py`
Expected: all passed (the halt path unchanged).

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/planning/stream_levels.py tests/planning/test_stream_levels.py swingbot/core/scanning/scan_run.py
git commit -m "feat(v263): stream_levels -- watcher levels from open trades and plans, dirty flag on plan persist (V263-17)"
```

