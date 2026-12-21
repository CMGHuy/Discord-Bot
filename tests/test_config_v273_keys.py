"""v273: the simple-first and chart-render-process switches, the full-hold floor and
the simple-first-without-early-post warning (spec § Configuration, § Three-phase outbox)."""
import logging
import os
import pathlib

import pytest

from swingbot import config

REPO = pathlib.Path(__file__).resolve().parents[1]

#: attr -> (section, type, default, anchor field it follows).
V273_FIELDS = {
    "ALERT_SIMPLE_FIRST": ("Scanning & Session", "select", "off", "ALERT_EARLY_POST"),
    "ALERT_FULL_HOLD_S": ("Scanning & Session", "number", "120", "ALERT_SIMPLE_FIRST"),
    "CHART_RENDER_PROCESS": ("Scanning & Session", "select", "off", "ALERT_FULL_HOLD_S"),
    "CHART_RENDER_TIMEOUT_S": ("Scanning & Session", "number", "20", "CHART_RENDER_PROCESS"),
}
_ENV_KEYS = ("ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S", "CHART_RENDER_PROCESS",
             "CHART_RENDER_TIMEOUT_S", "ALERT_EARLY_POST")


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.fixture
def env(monkeypatch):
    """Set .env keys, run _apply_env, then put every FIELDS global and the env back."""
    saved = {f.attr: getattr(config, f.attr) for f in config.FIELDS}
    saved_env = {key: os.environ.get(key) for key in _ENV_KEYS}

    def apply(**values):
        for key, value in values.items():
            os.environ[key] = value
        return config._apply_env()

    yield apply
    for key, value in saved_env.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    for attr, value in saved.items():
        setattr(config, attr, value)


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_field_is_a_hot_reloadable_excluded_knob(attr):
    field = _field(attr)
    section, kind, default, _anchor = V273_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (attr, section, kind, default)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert field.help.startswith("v273.")


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_field_sits_directly_after_its_anchor(attr):
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index(V273_FIELDS[attr][3]) + 1] == attr


def test_the_v263_anchor_order_is_unchanged():
    attrs = [f.attr for f in config.FIELDS]
    assert attrs[attrs.index("HEALTH_ALERT_AFTER_FAILURES") + 1] == "ALERT_EARLY_POST"
    assert attrs[attrs.index("CHART_RENDER_TIMEOUT_S") + 1] == "INTRADAY_TREND_MODE"


@pytest.mark.parametrize("attr", ["ALERT_SIMPLE_FIRST", "CHART_RENDER_PROCESS"])
def test_switch_is_off_or_on_and_a_typo_falls_back_to_off(attr):
    field = _field(attr)
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._MODE_VALUES[attr] == ("off", "on")
    assert config._cast(field, "ON") == "on"
    assert config._cast(field, "off") == "off"
    assert config._cast(field, "shadow") == "off"
    assert config._cast(field, "") == "off"


@pytest.mark.parametrize("attr,raw,expected", [
    ("ALERT_FULL_HOLD_S", "120", 120), ("ALERT_FULL_HOLD_S", "300", 300),
    ("CHART_RENDER_TIMEOUT_S", "20", 20), ("CHART_RENDER_TIMEOUT_S", "45", 45),
])
def test_the_seconds_keys_cast_to_int(attr, raw, expected):
    value = config._cast(_field(attr), raw)
    assert value == expected and isinstance(value, int)


@pytest.mark.parametrize("attr", sorted(V273_FIELDS))
def test_env_example_lists_the_key_with_its_default(attr):
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    assert f"\n{attr}={V273_FIELDS[attr][2]}\n" in text


def test_the_env_example_keys_follow_alert_early_post_in_order():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    spots = [text.index(f"\n{key}=") for key in
             ("ALERT_EARLY_POST", "ALERT_SIMPLE_FIRST", "ALERT_FULL_HOLD_S",
              "CHART_RENDER_PROCESS", "CHART_RENDER_TIMEOUT_S", "INTRADAY_TREND_MODE")]
    assert spots == sorted(spots)


def test_module_attributes_hold_valid_values():
    assert config.ALERT_SIMPLE_FIRST in ("off", "on")
    assert config.CHART_RENDER_PROCESS in ("off", "on")
    assert isinstance(config.ALERT_FULL_HOLD_S, int)
    assert isinstance(config.CHART_RENDER_TIMEOUT_S, int)
    assert config.ALERT_FULL_HOLD_S >= config.full_hold_floor()


# --- the full-hold floor -------------------------------------------------------

@pytest.mark.parametrize("timeout,floor", [(20, 70), (45, 120), (60, 150)])
def test_the_floor_is_twice_the_render_timeout_plus_30(monkeypatch, timeout, floor):
    monkeypatch.setattr(config, "CHART_RENDER_TIMEOUT_S", timeout)
    assert config.full_hold_floor() == floor


def test_the_defaults_pass_the_floor_untouched(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="120", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 120
    assert "ALERT_FULL_HOLD_S" not in caplog.text


def test_a_hold_exactly_at_the_floor_is_kept(env):
    env(ALERT_FULL_HOLD_S="70", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 70


def test_a_hold_below_the_floor_becomes_120_when_the_floor_is_lower(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="60", CHART_RENDER_TIMEOUT_S="20")
    assert config.ALERT_FULL_HOLD_S == 120
    floor_lines = [r for r in caplog.records if "ALERT_FULL_HOLD_S" in r.getMessage()]
    assert len(floor_lines) == 1 and "70" in floor_lines[0].getMessage()


def test_a_hold_below_a_floor_above_120_becomes_the_floor(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_FULL_HOLD_S="100", CHART_RENDER_TIMEOUT_S="50")
    assert config.ALERT_FULL_HOLD_S == 130
    assert "130" in caplog.text


def test_changed_reports_the_effective_hold(env):
    env(ALERT_FULL_HOLD_S="200", CHART_RENDER_TIMEOUT_S="20")
    changed = env(ALERT_FULL_HOLD_S="60")
    assert changed["ALERT_FULL_HOLD_S"] == (200, 120)


def test_a_rejected_value_reapplied_reports_no_change(env):
    env(ALERT_FULL_HOLD_S="60", CHART_RENDER_TIMEOUT_S="20")
    changed = env(ALERT_FULL_HOLD_S="60")
    assert "ALERT_FULL_HOLD_S" not in changed and config.ALERT_FULL_HOLD_S == 120


def test_raising_the_render_timeout_on_reload_lifts_the_hold(env):
    env(ALERT_FULL_HOLD_S="120", CHART_RENDER_TIMEOUT_S="20")
    env(CHART_RENDER_TIMEOUT_S="60")
    assert config.ALERT_FULL_HOLD_S == 150


# --- simple-first without early post -------------------------------------------

def test_simple_first_alone_warns_once_per_load(env, caplog):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_SIMPLE_FIRST="on", ALERT_EARLY_POST="off")
    lines = [r for r in caplog.records if "ALERT_SIMPLE_FIRST" in r.getMessage()]
    assert len(lines) == 1 and "ALERT_EARLY_POST" in lines[0].getMessage()
    assert config.ALERT_SIMPLE_FIRST == "on"          # the value is kept; it simply does nothing


@pytest.mark.parametrize("simple,early", [("on", "on"), ("off", "off"), ("off", "on")])
def test_no_warning_for_a_coherent_pair(env, caplog, simple, early):
    with caplog.at_level(logging.WARNING, logger=config.log.name):
        env(ALERT_SIMPLE_FIRST=simple, ALERT_EARLY_POST=early)
    assert "ALERT_SIMPLE_FIRST" not in caplog.text


def test_the_warning_helper_answers_whether_it_warned(monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")
    monkeypatch.setattr(config, "ALERT_SIMPLE_FIRST", "on")
    assert config.warn_simple_first_without_early() is True
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
    assert config.warn_simple_first_without_early() is False
