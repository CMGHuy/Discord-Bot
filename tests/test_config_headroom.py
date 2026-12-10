"""v135 knobs: a three-way scope and a minimum-room multiple, both off by default."""

import pytest

from swingbot import config


def _field(key):
    return next(field for field in config.FIELDS if field.key == key)


def test_scope_is_a_three_way_select_defaulting_off():
    field = _field("HEADROOM_SCOPE")
    assert field.type == "select" and field.default == "off" and field.hot_reloadable
    assert [value for value, _ in field.options] == ["off", "strategy", "confluence"]
    assert config.HEADROOM_SCOPE == "off"


@pytest.mark.parametrize("scope_key", [
    pytest.param("HEADROOM_SCOPE", id="headroom-v135"),
    pytest.param("PULLBACK_DRYUP_SCOPE", id="pullback_dryup-v122"),
])
def test_a_malformed_scope_falls_back_to_off(scope_key):
    """Merged (v268) from tests/test_config_headroom.py::test_a_malformed_scope_falls_back_to_off
    and tests/test_config_pullback_dryup.py::test_a_malformed_scope_falls_back_to_off."""
    field = _field(scope_key)
    assert config._cast(field, "Strategy") == "strategy"
    assert config._cast(field, "CONFLUENCE") == "confluence"
    for bad in ("both", "", "strategy,confluence"):
        assert config._cast(field, bad) == "off"


def test_min_r_defaults_to_zero_meaning_off():
    field = _field("HEADROOM_MIN_R")
    assert field.type == "float" and config._cast(field, field.default) == 0.0
    assert config.HEADROOM_MIN_R == 0.0


@pytest.mark.parametrize(("key", "grid"), [
    pytest.param("HEADROOM_MIN_R", (0.5, 0.75, 1.0), id="headroom-v135"),
    pytest.param("PULLBACK_DRYUP_MAX_RATIO", (0.60, 0.75, 0.90), id="pullback_dryup-v122"),
])
def test_the_frozen_grid_fits_inside_the_field_bounds(key, grid):
    """Merged (v268) from tests/test_config_headroom.py::test_the_frozen_grid_fits_inside_the_field_bounds
    and tests/test_config_pullback_dryup.py::test_the_frozen_grid_fits_inside_the_field_bounds."""
    field = _field(key)
    assert all(field.min <= value <= field.max for value in grid)


def test_the_field_cannot_exceed_one_r():
    """Above 1.0 the plan's own TP1 (floor MIN_RISK_REWARD_RATIO = 1.5) could become its blocker."""
    assert _field("HEADROOM_MIN_R").max == 1
