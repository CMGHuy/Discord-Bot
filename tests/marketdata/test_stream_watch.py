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
    assert sw.SIDES == ("at_or_above", "at_or_below")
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
    (_trade(price=10**400), False),                # int too large for a float: never raises
    (_trade(sym=""), False),
    ({"T": "q", "S": "AAPL", "bp": 1.0, "bs": 100}, False),   # a quote, not a trade
    ({"T": "t"}, False),                           # malformed: never raises
    ({}, False),
    (None, False),
    ([_trade()], False),                           # not a message dict
    (_trade(size="100"), False),
    ({**_trade(), "c": 7}, False),                 # conditions not a list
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
    for bad in ("", "not a time", "2026-12-03", None, "2026-12-03T14:30:00Z\n"):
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
