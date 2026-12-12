"""v263: the early-post, heat-reserve and stream-monitor switches (spec § Switch, § Heat reserve)."""
import math
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (section, type, default, anchor field it follows).
V263_FIELDS = {
    "ALERT_EARLY_POST": ("Scanning & Session", "select", "off", "HEALTH_ALERT_AFTER_FAILURES"),
    "HEAT_EARLY_RESERVE_PCT": ("Account Defaults", "float", "25", "PORTFOLIO_HEAT_CAP_PCT"),
    "STREAM_MONITOR": ("Data Sources", "select", "off", "ALPACA_DATA_FEED_LIVE"),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_field_is_a_hot_reloadable_excluded_knob(attr):
    field = _field(attr)
    section, kind, default, _anchor = V263_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (attr, section, kind, default)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert field.help.startswith("v263.")


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_field_sits_directly_after_its_anchor(attr):
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index(V263_FIELDS[attr][3]) + 1] == attr


@pytest.mark.parametrize("attr", ["ALERT_EARLY_POST", "STREAM_MONITOR"])
def test_switch_is_off_or_on_and_a_typo_falls_back_to_off(attr):
    field = _field(attr)
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._MODE_VALUES[attr] == ("off", "on")
    assert config._cast(field, "ON") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "shadow") == "off"
    assert config._cast(field, "") == "off"


def test_reserve_casts_to_a_float_and_is_clamped_to_0_90():
    field = _field("HEAT_EARLY_RESERVE_PCT")
    assert (field.min, field.max, field.step) == (0, 90, 5)
    assert config._cast(field, "25") == 25.0
    assert isinstance(config._cast(field, "25"), float)
    assert config._cast(field, "0") == 0.0
    assert config._cast(field, "90") == 90.0
    assert config._cast(field, "150") == 90.0
    assert config._cast(field, "-5") == 0.0


@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "abc"])
def test_a_non_finite_or_garbage_reserve_is_a_parse_failure(raw):
    with pytest.raises(ValueError):
        config._cast(_field("HEAT_EARLY_RESERVE_PCT"), raw)


@pytest.mark.parametrize("attr", sorted(V263_FIELDS))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V263_FIELDS[attr][2]}\n" in text


def test_module_attributes_hold_valid_values():
    for attr in V263_FIELDS:
        assert hasattr(config, attr), attr
    assert config.ALERT_EARLY_POST in ("off", "on")
    assert config.STREAM_MONITOR in ("off", "on")
    assert isinstance(config.HEAT_EARLY_RESERVE_PCT, float)
    assert not math.isnan(config.HEAT_EARLY_RESERVE_PCT)
    assert 0.0 <= config.HEAT_EARLY_RESERVE_PCT <= 90.0
