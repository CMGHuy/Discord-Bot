"""v266: the session-model and RTH-bar-source switches (spec § 1, § 3)."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (option values, default == typo fallback). Dict order is the FIELDS order.
V266_MODES = {
    "SESSION_MODEL": (("23x5", "rth"), "23x5"),
    "RTH_BAR_SOURCE": (("provider", "rebuild"), "provider"),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_field_is_a_hot_reloadable_data_sources_select(attr):
    field = _field(attr)
    options, default = V266_MODES[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "select", default)
    assert [value for value, _label in field.options] == list(options)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert "v266" in field.help


def test_fields_sit_together_after_the_benchmark_proxies():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("BENCHMARK_PROXY_SYMBOLS") + 1
    assert attrs[start:start + len(V266_MODES)] == list(V266_MODES)


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_mode_values_and_fallback_are_registered(attr):
    options, default = V266_MODES[attr]
    assert config._MODE_VALUES[attr] == options
    assert config._MODE_FALLBACK[attr] == default


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_a_bad_value_falls_back_to_the_default_never_to_off(attr):
    field = _field(attr)
    options, default = V266_MODES[attr]
    assert config._cast(field, "off") == default
    assert config._cast(field, "bogus") == default
    assert config._cast(field, "") == default
    assert config._cast(field, options[1].upper()) == options[1]
    assert config._cast(field, field.default) == default


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V266_MODES[attr][1]}\n" in text


@pytest.mark.parametrize("attr", sorted(V266_MODES))
def test_the_module_attribute_exists_after_import(attr):
    # _apply_env sets every FIELDS entry as a module global at import, so the
    # per-call readers in session.py and providers/base.py always find it.
    assert getattr(config, attr) in V266_MODES[attr][0]


#: v266 § 2: attr -> (default, min, max). Dict order is the FIELDS order,
#: directly after RTH_BAR_SOURCE.
V266_PHASE_FIELDS = {
    "ADMIN_REFRESH_PREMARKET_S": ("300", 60, 3600),
    "ADMIN_REFRESH_AFTERHOURS_S": ("300", 60, 3600),
    "ADMIN_REFRESH_OVERNIGHT_S": ("300", 60, 3600),
    "ADMIN_REFRESH_PAUSE_S": ("1800", 300, 7200),
    "ADMIN_STALE_PRICE_PREMARKET_S": ("900", 60, 7200),
    "ADMIN_STALE_PRICE_AFTERHOURS_S": ("900", 60, 7200),
    "ADMIN_STALE_PRICE_OVERNIGHT_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_PREMARKET_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_AFTERHOURS_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_OVERNIGHT_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_PAUSE_S": ("3600", 300, 21600),
    "ADMIN_STALE_SNAPSHOT_PREMARKET_S": ("1800", 300, 7200),
    "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S": ("1800", 300, 7200),
    "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S": ("1800", 300, 7200),
}


def _legacy_of(attr):
    """The pre-v266 key a phase key mirrors: live phases -> EXTENDED, pause -> CLOSED."""
    for phase in ("PREMARKET", "AFTERHOURS", "OVERNIGHT"):
        attr = attr.replace(f"_{phase}_", "_EXTENDED_")
    return attr.replace("_PAUSE_", "_CLOSED_")


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_phase_cadence_fields(attr):
    field = _field(attr)
    default, low, high = V266_PHASE_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "number", default)
    assert (field.min, field.max, field.step) == (low, high, 1)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert field.help.startswith("v266. ")
    assert config._cast(field, field.default) == int(default)


def test_phase_fields_sit_together_after_the_rth_bar_source():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("RTH_BAR_SOURCE") + 1
    assert attrs[start:start + len(V266_PHASE_FIELDS)] == list(V266_PHASE_FIELDS)
    # V266-1's pair stays adjacent: nothing lands between the two switches.
    assert attrs.index("RTH_BAR_SOURCE") == attrs.index("SESSION_MODEL") + 1


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_phase_default_and_range_equal_the_legacy_key(attr):
    field, legacy = _field(attr), _field(_legacy_of(attr))
    assert (field.default, field.min, field.max) == (legacy.default, legacy.min, legacy.max)


@pytest.mark.parametrize("attr", sorted(V266_PHASE_FIELDS))
def test_env_example_lists_the_phase_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V266_PHASE_FIELDS[attr][0]}\n" in text


@pytest.mark.parametrize("attr", ["ADMIN_REFRESH_EXTENDED_S", "ADMIN_STALE_PRICE_EXTENDED_S",
                                  "ADMIN_SNAPSHOT_EXTENDED_S", "ADMIN_STALE_SNAPSHOT_EXTENDED_S"])
def test_legacy_extended_help_points_at_the_phase_keys(attr):
    assert "v266" in _field(attr).help and "PREMARKET" in _field(attr).help
