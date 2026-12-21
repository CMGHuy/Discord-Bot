"""v259: INTRADAY_TREND_MODE / _LONG / _SHORT (spec § 2 "Mode switch")."""
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]
MODE, LONG, SHORT = "INTRADAY_TREND_MODE", "INTRADAY_TREND_LONG", "INTRADAY_TREND_SHORT"
ATTRS = (MODE, LONG, SHORT)


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


def test_the_mode_is_a_hot_reloadable_excluded_select_in_scanning_and_session():
    field = _field(MODE)
    assert (field.key, field.section, field.type, field.default) == (
        MODE, "Scanning & Session", "select", "off")
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert field.search_class == "excluded"
    assert "v259" in field.help
    assert "falls back to off" in field.help


@pytest.mark.parametrize("attr", [LONG, SHORT])
def test_the_direction_switches_are_checkboxes_defaulting_to_false(attr):
    field = _field(attr)
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Scanning & Session", "checkbox", "false")
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert "v259" in field.help
    assert "INTRADAY_TREND_MODE=on" in field.help


def test_none_of_the_three_is_a_search_knob():
    assert not set(ATTRS) & set(config.searchable_attrs())


def test_the_three_sit_together_after_the_alert_keys_and_close_the_section():
    # v273 places its four keys directly after ALERT_EARLY_POST (test_config_v273_keys.py),
    # so they sit between the early-post switch and this trio.
    attrs = [f.attr for f in config.FIELDS]
    at = attrs.index(MODE)
    assert attrs[at - 6:at] == ["HEALTH_ALERT_AFTER_FAILURES", "ALERT_EARLY_POST",
                                "ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S",
                                "CHART_RENDER_PROCESS", "CHART_RENDER_TIMEOUT_S"]
    assert attrs[at:at + 3] == list(ATTRS)
    assert attrs[at + 3] == "MIN_REWARD_PCT"


def test_mode_is_off_shadow_on_and_a_typo_falls_back_to_off():
    field = _field(MODE)
    assert [value for value, _label in field.options] == ["off", "shadow", "on"]
    assert config._MODE_VALUES[MODE] == ("off", "shadow", "on")
    assert MODE not in config._MODE_FALLBACK
    assert config._cast(field, "SHADOW") == "shadow"
    assert config._cast(field, "on") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "live") == "off"
    assert config._cast(field, "") == "off"


@pytest.mark.parametrize("raw, value", [("true", True), ("TRUE", True), ("false", False),
                                        ("", False), ("yes", False)])
def test_direction_switches_cast_to_bool(raw, value):
    assert config._cast(_field(LONG), raw) is value
    assert config._cast(_field(SHORT), raw) is value


def test_module_attrs_on_a_clean_env(monkeypatch):
    for attr in ATTRS:
        monkeypatch.delenv(attr, raising=False)
    try:
        config._apply_env()
        assert (config.INTRADAY_TREND_MODE, config.INTRADAY_TREND_LONG,
                config.INTRADAY_TREND_SHORT) == ("off", False, False)
    finally:
        monkeypatch.undo()
        config._apply_env()


def test_the_autouse_pin_keeps_every_test_off():
    assert (config.INTRADAY_TREND_MODE, config.INTRADAY_TREND_LONG,
            config.INTRADAY_TREND_SHORT) == ("off", False, False)


def test_env_example_lists_the_keys_with_their_defaults():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    for line in (f"\n{MODE}=off\n", f"\n{LONG}=false\n", f"\n{SHORT}=false\n"):
        assert line in text


def test_deploy_doc_names_the_flags_the_tables_the_kind_and_the_rollback():
    text = (REPO / "docs/deploy/DEPLOY_HETZNER.md").read_text(encoding="utf-8")
    heading = "### v259: intraday trend gate (`intraday_trend_flips`, `intraday_trend_holds`)"
    assert heading in text
    assert text.index(heading) < text.index("### v239: bear-regime engine")
    assert f"python3 scripts/ops/env_set.py {MODE} shadow" in text
    assert f"python3 scripts/ops/env_set.py {MODE} off" in text
    assert "alembic downgrade v239_001" in text
    assert "%intraday_trend%" in text
    assert "intraday_vendor_agreement.py" in text
