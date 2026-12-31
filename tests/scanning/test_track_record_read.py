"""v281: the live track record reads one level's finished trades and stays the same number.

`score_confidence` turns this (win rate, sample) into a level shift of at most one, so a
different number here would re-tier live alerts."""
import pytest

from swingbot.core.scanning import analyze
from swingbot.core.tracking.performance import TradeLog
from tests.tracking.test_trade_log_narrow_reads import (LOSS_LEG, WIN_LEG, full_reads,  # noqa: F401
                                                        seed_book, seed_trade)


def _old_track_record(level):
    """What `_live_track_record` computed before v281: from the whole table."""
    stats = TradeLog().get_stats(level, expand=False)
    return (stats["win_rate"], stats["closed"])


def test_every_level_gives_the_old_track_record():
    seed_book()
    records = {level: analyze._live_track_record(level) for level in range(1, 6)}
    assert records == {level: _old_track_record(level) for level in range(1, 6)}
    # Level 3: win, loss, closed and the scaled manual close. Not the weak trade, not
    # the outlook trade, not the open ones. Level 5: the scaled winner is ONE win.
    assert records[3] == (25.0, 4)
    assert records[5] == (50.0, 4)
    assert records[2] == records[4] == (None, 0)


def test_an_empty_table_has_no_track_record():
    assert analyze._live_track_record(3) == (None, 0) == _old_track_record(3)


def test_a_scaled_out_position_is_one_outcome():
    seed_trade("SCALED", legs=[WIN_LEG, LOSS_LEG])
    assert analyze._live_track_record(3) == (100.0, 1) == _old_track_record(3)


def test_a_trade_that_closes_mid_scan_counts_at_once():
    seed_trade("T1", status="win")
    seed_trade("T2", status="open")
    assert analyze._live_track_record(3) == (100.0, 1)
    seed_trade("T2", status="loss")
    assert analyze._live_track_record(3) == (50.0, 2)


def test_a_trade_without_a_level_is_skipped_not_fatal():
    """The one intended difference: the old full read raised KeyError here."""
    from swingbot.core.db.repositories.trades import TradeRepository
    seed_trade("T1", status="win")
    row = TradeRepository().get("T1")
    row.pop("confidence_level")
    TradeRepository().upsert({**row, "trade_id": "NO-LEVEL"})
    with pytest.raises(KeyError):
        _old_track_record(3)
    assert analyze._live_track_record(3) == (100.0, 1)


def test_the_track_record_never_loads_the_table_whole(full_reads):  # noqa: F811
    seed_book()
    assert analyze._live_track_record(3) == (25.0, 4)
    assert full_reads == []
