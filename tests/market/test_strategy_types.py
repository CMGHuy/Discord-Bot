"""strategy_types: the horizon mask rule (admits, "cells") and the live horizon vocabulary."""
from swingbot.core.market import entry_filters as ef
from swingbot.core.market import strategy_types as st

LEGACY = ("2w", "4w", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m")


def test_every_registered_strategy_is_masked_on_1w_by_default():
    """From the v113 no-lift witness: no registered strategy is admitted on 1w by default."""
    for strategy in ef.ENTRY_FUNCS:
        for direction in ("bullish", "bearish"):
            assert not st.admits(strategy, direction, "1w"), (strategy, direction)


def test_a_cell_admits_exactly_one_pair(monkeypatch):
    """From the v113 no-lift witness: a cell admits exactly its own (direction, horizon) pair."""
    monkeypatch.setitem(st.STRATEGY_GATES, "MACD", {
        "directions": ("bullish",), "horizons": ("3m",), "cells": {("bearish", "1w")}})
    assert st.admits("MACD", "bearish", "1w")
    assert not st.admits("MACD", "bullish", "1w")
    assert not st.admits("MACD", "bearish", "3m")
    assert st.admits("MACD", "bullish", "3m")
    assert not st.admits("MACD", "bullish", "4m")


def test_a_cell_on_a_legacy_horizon_adds_to_the_axes(monkeypatch):
    """From the v113 no-lift witness: a cell on a legacy horizon adds to the legacy axes."""
    monkeypatch.setitem(st.STRATEGY_GATES, "VWAP", {
        "directions": ("bullish",), "horizons": ("4w",), "cells": {("bullish", "2w")}})
    assert st.admits("VWAP", "bullish", "2w") and st.admits("VWAP", "bullish", "4w")
    assert not st.admits("VWAP", "bearish", "2w") and not st.admits("VWAP", "bullish", "2m")


def test_cells_work_on_a_fully_masked_strategy(monkeypatch):
    """From the v113 no-lift witness: cells admit pairs on a fully masked strategy."""
    monkeypatch.setitem(st.STRATEGY_GATES, "Probe", {"directions": (), "cells": {("bearish", "1w")}})
    assert st.admits("Probe", "bearish", "1w")
    assert not st.admits("Probe", "bearish", "2w") and not st.admits("Probe", "bullish", "1w")


def test_live_horizons_is_legacy_until_a_cell_admits_1w(monkeypatch):
    """From the v113 no-lift witness: live_horizons() is the legacy vocabulary until a cell admits 1w."""
    assert st.live_horizons() == LEGACY
    monkeypatch.setitem(st.STRATEGY_GATES, "Probe", {"directions": (), "cells": {("bearish", "1w")}})
    assert st.live_horizons() == ("1w", *LEGACY)
