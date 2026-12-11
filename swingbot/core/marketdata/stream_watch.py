"""v263 Part B: the stream watcher's pure parts.

A touch is a wake-up, never a fill. This module knows prices and levels only,
never trades or plans: levels arrive as `WatchLevel` data from
`core/planning/stream_levels.py`. The print handler must stay cheap (one dict
lookup, one comparison, one non-blocking put).
"""
from __future__ import annotations

import math
import re
import threading
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

STREAM_URL = "wss://stream.data.alpaca.markets/v2/iex"
SYMBOL_CAP = 30
ROUND_LOT = 100
QUEUE_MAX = 256
BACKOFF_S = (1, 2, 4, 8, 16, 30)
RESYNC_S = 60.0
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
    return math.isfinite(value) and value > 0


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
