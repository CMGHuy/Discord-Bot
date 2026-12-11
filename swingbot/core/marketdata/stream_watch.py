"""v263 Part B: the stream watcher -- its pure parts and the `StreamWatcher` client.

A touch is a wake-up, never a fill. This module knows prices and levels only,
never trades or plans: levels arrive as `WatchLevel` data from
`core/planning/stream_levels.py`. The print handler must stay cheap (one dict
lookup, one comparison, one non-blocking put).

`StreamWatcher` holds one Alpaca IEX trade-stream socket: auth, subscription
diffs, backoff on failure, and a session/config gate re-checked every
`RESYNC_S`. It never touches trade or plan state.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import math
import re
import threading
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from swingbot import config
from swingbot.core.infra import events
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

STREAM_URL = "wss://stream.data.alpaca.markets/v2/iex"
SYMBOL_CAP = 30
ROUND_LOT = 100
QUEUE_MAX = 256
BACKOFF_S = (1, 2, 4, 8, 16, 30)
RESYNC_S = 60.0
HANDSHAKE_TIMEOUT_S = 10.0
RECV_POLL_S = 1.0
SIDES = ("at_or_above", "at_or_below")
# "@", "F" and "T" stay eligible: without Form T every pre-market print is ignored.
INELIGIBLE_CONDITIONS: frozenset[str] = frozenset(
    {"B", "C", "H", "I", "M", "N", "P", "Q", "R", "U", "V", "W", "Z", "4", "7", "9"}
)

_TS_RE = re.compile(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)?")


@dataclass(frozen=True)
class WatchLevel:
    symbol: str
    price: float
    side: str            # one of SIDES
    priority: int        # 0 = open position, 1 = pending entry
    distance_pct: float  # from the last known price, in %; math.inf when unknown


@dataclass(frozen=True)
class Touch:
    symbol: str
    price: float
    print_ts: float      # epoch seconds


def _is_price(value: object) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:   # an int too large for a float
        return False


def _eligible(msg: dict) -> bool:
    """Round lot or better, and no ineligible condition code (none = regular sale)."""
    try:
        if not msg.get("s") >= ROUND_LOT:
            return False
        return not any(str(c).strip() in INELIGIBLE_CONDITIONS for c in msg.get("c") or ())
    except (TypeError, ValueError):
        return False


def qualifies(msg: dict) -> bool:
    """True when an Alpaca message is a round-lot trade print that may touch a level.

    Never raises: a malformed message is False.
    """
    if not isinstance(msg, dict) or msg.get("T") != "t":
        return False
    symbol = msg.get("S")
    if not isinstance(symbol, str) or not symbol:
        return False
    return _is_price(msg.get("p")) and _eligible(msg)


def _crossed(level: WatchLevel, price: float) -> bool:
    if level.side == "at_or_above":
        return price >= level.price
    return level.side == "at_or_below" and price <= level.price


def touched(levels: Iterable[WatchLevel], price: float) -> bool:
    """True when `price` meets or crosses any of the levels."""
    return any(_crossed(level, price) for level in levels)


def select_symbols(levels: Iterable[WatchLevel], cap: int = SYMBOL_CAP) -> list[str]:
    """The first `cap` symbols, ranked by each symbol's best (priority, distance)."""
    best: dict[str, tuple[int, float]] = {}
    for lvl in levels:
        key = (lvl.priority, lvl.distance_pct)
        if lvl.symbol not in best or key < best[lvl.symbol]:
            best[lvl.symbol] = key
    ranked = sorted(best, key=lambda sym: (*best[sym], sym))
    return ranked[:cap]


def parse_print_ts(raw: str) -> float:
    """RFC 3339 print time to epoch seconds, truncated to the microsecond.

    No offset means UTC. Anything else raises ValueError.
    """
    match = _TS_RE.fullmatch(raw) if isinstance(raw, str) else None
    if match is None:
        raise ValueError(f"unparseable print timestamp {raw!r}")
    whole, frac, offset = match.groups()
    frac = (frac or "")[:6].ljust(6, "0")
    offset = "+00:00" if offset in (None, "Z") else offset
    return datetime.fromisoformat(f"{whole}.{frac}{offset}").timestamp()


class TouchQueue:
    """Bounded, thread-safe hand-off of touches. `put` never blocks."""

    def __init__(self, maxsize: int = QUEUE_MAX):
        self.dropped = 0  # cumulative, never reset
        self._maxsize = maxsize
        self._items: deque[Touch] = deque()
        self._lock = threading.Lock()

    def put(self, t: Touch) -> bool:
        with self._lock:
            if len(self._items) >= self._maxsize:
                self.dropped += 1
                return False
            self._items.append(t)
            return True

    def drain(self) -> list[Touch]:
        """Every waiting touch in arrival order; empties the queue."""
        with self._lock:
            items = list(self._items)
            self._items.clear()
            return items


class StreamError(Exception):
    """An Alpaca stream protocol error (`{"T": "error"}`) or an unexpected handshake frame."""


async def _ws_connect(url: str):
    from websockets.asyncio.client import connect
    return await connect(url, open_timeout=HANDSHAKE_TIMEOUT_S)


def _enabled_from_config() -> bool:
    return config.STREAM_MONITOR == "on" and config.PROCESS_ROLE == "bot"


def _config_credentials() -> tuple[str, str]:
    return (config.ALPACA_API_KEY_ID or "", config.ALPACA_API_SECRET_KEY or "")


def _tape_open() -> bool:
    from swingbot.core.market import session
    return session.is_tape_open()


def _messages(raw) -> list:
    """A frame's messages: a JSON array, or a lone object as a one-element list.

    Raises ValueError (or TypeError) when the frame is not JSON.
    """
    data = json.loads(raw)
    if isinstance(data, dict):
        return [data]
    return data if isinstance(data, list) else []


def _error_of(msg: dict) -> StreamError:
    return StreamError(f"{msg.get('code')} {msg.get('msg')}")


class StreamWatcher:
    """One Alpaca IEX trade-stream client. Touches land in `touches`; nothing else is written."""

    def __init__(self, *, connect=None, sleep=None, clock=time.monotonic, now_fn=None,
                 enabled=None, in_window=None, credentials=None):
        self._connect = connect or _ws_connect
        self._sleep = sleep or asyncio.sleep
        self._clock = clock
        self._now_fn = now_fn or time.time
        self._enabled = enabled or _enabled_from_config
        self._in_window = in_window or _tape_open
        self._credentials = credentials or _config_credentials
        self.touches = TouchQueue()
        self._state: tuple[tuple[WatchLevel, ...], dict[str, tuple[WatchLevel, ...]]] = ((), {})
        self._levels_changed = threading.Event()
        self._stopping = threading.Event()
        self._subscribed: set[str] = set()
        self._connected = False
        self._down_since: float | None = None
        self._failures = 0
        self._reconnects = 0
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._thread_lock = threading.Lock()

    # -- called from other threads ------------------------------------------------
    def set_levels(self, levels: list[WatchLevel]) -> None:
        """Swap the watched levels whole; the watcher re-diffs within RECV_POLL_S."""
        ordered = tuple(levels)
        by_symbol: dict[str, list[WatchLevel]] = {}
        for lvl in ordered:
            by_symbol.setdefault(lvl.symbol, []).append(lvl)
        self._state = (ordered, {sym: tuple(lvls) for sym, lvls in by_symbol.items()})
        self._levels_changed.set()

    def status(self) -> dict:
        return {"connected": self._connected, "down_since": self._down_since,
                "symbols": sorted(self._subscribed), "dropped": self.touches.dropped,
                "reconnects": self._reconnects}

    def start(self) -> None:
        """Run `serve` on a daemon thread with its own event loop; a no-op while one is alive."""
        with self._thread_lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping.clear()
            self._thread = threading.Thread(target=self._run, name="stream-watch", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Stop the watcher thread; safe before `start()` and when called twice."""
        self._stopping.set()
        loop, task = self._loop, self._task      # `_run` clears `_loop` on its own thread
        if loop is not None and task is not None:
            with contextlib.suppress(RuntimeError):          # the loop may have just closed
                loop.call_soon_threadsafe(task.cancel)
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            self._task = loop.create_task(self.serve())
            loop.run_until_complete(self._task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:                 # a crashed watcher never takes the bot down
            swallowed(log, "marketdata.stream_watch.run", exc,
                      "stream watcher stopped; the 60 s poll covers every symbol",
                      level=logging.ERROR, exc_info=True)
        finally:
            self._task = None
            loop.close()
            self._loop = None
            self._reset_connection()

    def _reset_connection(self) -> None:
        """A cancel inside `_session`'s `await conn.close()` skips its cleanup: settle it here."""
        if self._connected:
            self._closed_cleanly("stopped")
        else:
            self._drop_subscriptions()

    # -- the watcher loop ---------------------------------------------------------
    async def serve(self, *, max_cycles: int | None = None) -> None:
        cycles = 0
        while not self._stopping.is_set() and (max_cycles is None or cycles < max_cycles):
            cycles += 1
            if self._gate() is not None:
                self._down_since, self._failures = None, 0   # idle by choice ends any outage
                await self._sleep(RESYNC_S)
                continue
            try:
                reason = await self._session()
            except asyncio.CancelledError:
                raise
            except Exception as exc:                 # every stream failure backs off; trade state untouched
                swallowed(log, "marketdata.stream_watch.serve", exc, "stream failed: %s", exc)
                await self._fail(exc)
            else:
                self._closed_cleanly(reason)

    def _gate(self) -> str | None:
        if not self._enabled():
            return "disabled"
        key, secret = self._credentials()
        if not key or not secret:
            return "no_credentials"
        if not self._in_window():
            return "session_closed"
        return None

    async def _session(self) -> str:
        conn = None
        try:
            conn = await self._connect(STREAM_URL)
            await self._handshake(conn)
            self._mark_up()
            return await self._pump(conn)
        except asyncio.CancelledError:
            if self._connected:
                self._closed_cleanly("stopped")
            raise
        finally:
            if conn is not None:
                with contextlib.suppress(Exception):
                    await conn.close()
            self._connected = False

    async def _handshake(self, conn) -> None:
        await self._expect(conn, "connected")
        key, secret = self._credentials()
        await conn.send(json.dumps({"action": "auth", "key": key, "secret": secret}))
        await self._expect(conn, "authenticated")

    async def _expect(self, conn, want: str) -> None:
        raw = await asyncio.wait_for(conn.recv(), timeout=HANDSHAKE_TIMEOUT_S)
        for msg in _messages(raw):
            if not isinstance(msg, dict):
                continue
            if msg.get("T") == "error":
                raise _error_of(msg)
            if msg.get("T") == "success" and msg.get("msg") == want:
                return
        raise StreamError(f"handshake: expected {want!r}, got {str(raw)[:120]!r}")

    def _mark_up(self) -> None:
        down_since = self._down_since
        self._failures = 0
        self._connected = True
        self._down_since = None
        down_s = round(self._now_fn() - down_since, 3) if down_since is not None else None
        events.emit("stream.up", down_s=down_s, symbols=len(select_symbols(self._state[0])))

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

    async def _sync_subscriptions(self, conn) -> None:
        self._levels_changed.clear()
        wanted = select_symbols(self._state[0])
        current = self._subscribed
        removed = current - set(wanted)
        added = [sym for sym in wanted if sym not in current]
        if removed:
            await conn.send(json.dumps({"action": "unsubscribe", "trades": sorted(removed)}))
        if added:
            await conn.send(json.dumps({"action": "subscribe", "trades": added}))
        self._subscribed = set(wanted)   # a new set: status() may be sorting the old one

    def _handle_frame(self, raw) -> None:
        try:
            msgs = _messages(raw)
        except (ValueError, TypeError):
            log.debug("stream frame is not JSON, skipped: %.120r", raw)
            return
        for msg in msgs:
            if not isinstance(msg, dict):
                continue
            kind = msg.get("T")
            if kind == "t":
                self._on_trade(msg)
            elif kind == "error":
                raise _error_of(msg)

    def _on_trade(self, msg: dict) -> None:
        if not qualifies(msg):
            return
        symbol, price = msg["S"], float(msg["p"])
        levels = self._state[1].get(symbol)
        if not levels or not touched(levels, price):
            return
        try:
            ts = parse_print_ts(msg.get("t"))
        except ValueError:
            ts = self._now_fn()
        self.touches.put(Touch(symbol, price, ts))

    # -- outcomes -----------------------------------------------------------------
    def _drop_subscriptions(self) -> int:
        count = len(self._subscribed)
        self._subscribed = set()
        self._connected = False
        return count

    async def _fail(self, exc: Exception) -> None:
        count = self._drop_subscriptions()
        self._reconnects += 1
        if self._down_since is None:
            self._down_since = self._now_fn()
            events.emit("stream.down", reason=f"{type(exc).__name__}: {exc}"[:200], symbols=count)
        await self._sleep(BACKOFF_S[min(self._failures, len(BACKOFF_S) - 1)])
        self._failures += 1

    def _closed_cleanly(self, reason: str) -> None:
        count = self._drop_subscriptions()
        events.emit("stream.down", reason=reason, symbols=count)


_WATCHER: StreamWatcher | None = None
_WATCHER_LOCK = threading.Lock()


def get_watcher() -> StreamWatcher:
    """The process's one watcher, built with every default; the call never starts it."""
    global _WATCHER
    with _WATCHER_LOCK:
        if _WATCHER is None:
            _WATCHER = StreamWatcher()
        return _WATCHER
