"""v267: the extended-hours switch, print-filter knobs and loss-streak brake threshold."""
import logging
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]
SECTION = "Plan Engine v2"
EXPECTED = {
    # attr: (type, default, cast default, min, max, step)
    "EXT_ENTRIES": ("select", "on", "on", None, None, None),
    "EXT_PRINT_BAND_R": ("float", "0.10", 0.10, 0, 1, 0.01),
    "EXT_QUOTE_MAX_AGE_S": ("number", "60", 60, 5, 600, 1),
    "EXT_LOSS_STREAK": ("number", "4", 4, 1, 20, 1),
}
ORDER = ["EXT_ENTRIES", "EXT_PRINT_BAND_R", "EXT_QUOTE_MAX_AGE_S", "EXT_LOSS_STREAK"]


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", ORDER)
def test_field_schema(attr):
    ftype, default, cast, lo, hi, step = EXPECTED[attr]
    field = _field(attr)
    assert field.key == attr
    assert (field.section, field.type, field.default) == (SECTION, ftype, default)
    assert (field.min, field.max, field.step) == (lo, hi, step)
    assert config._cast(field, field.default) == cast
    assert field.hot_reloadable is True
    assert field.search_class == "live_only"
    assert attr not in config.searchable_attrs()


@pytest.mark.parametrize("attr", ORDER)
def test_module_attribute_defaults(attr):
    assert getattr(config, attr) == EXPECTED[attr][2]
    assert type(getattr(config, attr)) is type(EXPECTED[attr][2])


def test_the_four_follow_the_stop_move_threshold_in_order():
    attrs = [f.attr for f in config.FIELDS]
    base = attrs.index("TRAIL_NOTIFY_MIN_R")
    assert attrs[base + 1:base + 5] == ORDER


def test_ext_entries_options_and_typo_fallback_keep_23h_on(caplog):
    field = _field("EXT_ENTRIES")
    assert [value for value, _ in field.options] == ["on", "off"]
    assert config._cast(field, "OFF") == "off"
    with caplog.at_level(logging.WARNING):
        assert config._cast(field, "of") == "on"       # a typo never silently turns 23h off
    assert "EXT_ENTRIES" in caplog.text


def test_help_names_the_spec_rules():
    assert "issued after" in _field("EXT_ENTRIES").help
    assert "stops" in _field("EXT_ENTRIES").help.lower()
    assert "NBBO" in _field("EXT_PRINT_BAND_R").help
    assert "poll confirmation" in _field("EXT_QUOTE_MAX_AGE_S").help
    assert "brake" in _field("EXT_LOSS_STREAK").help and "admin" in _field("EXT_LOSS_STREAK").help


def test_env_example_lists_all_four():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    for line in ("EXT_ENTRIES=on", "EXT_PRINT_BAND_R=0.10", "EXT_QUOTE_MAX_AGE_S=60",
                 "EXT_LOSS_STREAK=4"):
        assert f"\n{line}\n" in text, line
