"""v113 §1-§2: the 1w horizon ships masked for every strategy; `cells` admits exact pairs."""
import pytest

from swingbot.core.market import entry_filters as ef
from swingbot.core.market import strategy_types as st

LEGACY = ("2w", "4w", "2m", "3m", "4m", "5m", "6m", "7m", "8m", "9m")


def _pre_v113_allowed(strategy, direction, horizon_key):
    """Verbatim copy of the nested rule entries_for carried before v113."""
    gates = st.STRATEGY_GATES.get(strategy)
    if not gates:
        return True
    horizons = gates.get("horizons")
    by_direction = gates.get("horizons_by_direction") or {}
    directions = gates.get("directions")
    if directions is not None and direction not in directions:
        return False
    permitted = by_direction.get(direction, horizons)
    return permitted is None or horizon_key in permitted


@pytest.mark.invariant
def test_admits_equals_the_pre_v113_rule_on_every_legacy_pair():
    for strategy in ef.ENTRY_FUNCS:
        for direction in ("bullish", "bearish"):
            for horizon in LEGACY:
                assert st.admits(strategy, direction, horizon) == _pre_v113_allowed(
                    strategy, direction, horizon), (strategy, direction, horizon)
