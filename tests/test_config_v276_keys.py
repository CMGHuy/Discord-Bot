"""v276: the "Alert Dispatcher" config section and its two refusals (spec § Delivery mode flag and config)."""
import logging
from datetime import datetime, timedelta, timezone

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract

#: attr -> (type, default, sensitive, hot_reloadable), in FIELDS order. Key == attr.
V276_FIELDS = {
    "ALERT_DELIVERY": ("select", "python", False, True),
    "ALERT_HANDOFF_DEADLINE_S": ("number", "20", False, True),
    "ALERT_HELD_MAX_S": ("number", "300", False, True),
    "ALERT_SHADOW_CHANNEL_ID": ("text", "", False, True),
    "KAFKA_BOOTSTRAP": ("text", "kafka:9092", False, True),
    "PLAN_EVENTS_PUBLISH": ("select", "off", False, True),
    "PLAN_EVENTS_SINCE": ("text", "", False, True),
    "ALERT_SIGNING_SECRET": ("password", "", True, True),
    "ALERT_SIGNING_SECRET_PREVIOUS": ("password", "", True, True),
    "ALERT_SHADOW_DISCORD_TOKEN": ("password", "", True, False),
    "KAFKA_TEST_BOOTSTRAP": ("text", "", False, True),
}
CAST_DEFAULTS = {"ALERT_DELIVERY": "python", "ALERT_HANDOFF_DEADLINE_S": 20,
                 "ALERT_HELD_MAX_S": 300, "ALERT_SHADOW_CHANNEL_ID": "",
                 "KAFKA_BOOTSTRAP": "kafka:9092", "PLAN_EVENTS_PUBLISH": "off",
                 "PLAN_EVENTS_SINCE": "", "ALERT_SIGNING_SECRET": "",
                 "ALERT_SIGNING_SECRET_PREVIOUS": "", "ALERT_SHADOW_DISCORD_TOKEN": "",
                 "KAFKA_TEST_BOOTSTRAP": ""}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V276_FIELDS))
def test_field_shape(attr):
    field = _field(attr)
    kind, default, sensitive, hot = V276_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Alert Dispatcher", kind, default)
    assert field.sensitive is sensitive
    assert field.hot_reloadable is hot
    assert field.help.startswith("v276. ")
    assert attr not in config.searchable_attrs()


def test_section_sits_after_bear_regime_and_before_the_database():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("BEAR_REGIME_MODE") + 1
    assert attrs[start:start + len(V276_FIELDS)] == list(V276_FIELDS)
    assert attrs[start + len(V276_FIELDS)] == "DATABASE_URL"


def test_delivery_modes_and_a_typo_falls_back_to_python():
    field = _field("ALERT_DELIVERY")
    assert config.DELIVERY_MODES == ("python", "shadow", "java")
    assert [value for value, _label in field.options] == list(config.DELIVERY_MODES)
    assert config._MODE_VALUES["ALERT_DELIVERY"] == config.DELIVERY_MODES
    assert config._cast(field, "JAVA") == "java"
    assert config._cast(field, "kafka") == "python"


def test_publish_switch_and_a_typo_stays_off():
    field = _field("PLAN_EVENTS_PUBLISH")
    assert [value for value, _label in field.options] == ["off", "on"]
    assert config._cast(field, "yes") == "off"


@pytest.mark.parametrize("attr, lo, hi", [("ALERT_HANDOFF_DEADLINE_S", 5, 120),
                                          ("ALERT_HELD_MAX_S", 60, 3600)])
def test_number_bounds(attr, lo, hi):
    field = _field(attr)
    assert (field.min, field.max, field.step) == (lo, hi, 1)


@pytest.mark.parametrize("raw, expected", [
    ("", None),
    ("not-a-date", None),
    ("2026-12-20T00:00:00", None),  # no offset: refused, never guessed
    ("2026-12-20T00:00:00Z", datetime(2026, 12, 20, tzinfo=timezone.utc)),
    ("2026-12-20T01:30:00+01:00", datetime(2026, 12, 20, 0, 30, tzinfo=timezone.utc)),
    ("9999-12-31T23:59:59-01:00", None),  # past datetime.max once in UTC
])
def test_plan_events_since(monkeypatch, raw, expected):
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", raw)
    got = config.plan_events_since()
    assert got == expected
    if got is not None:
        assert got.utcoffset() == timedelta(0)


@pytest.mark.parametrize("publish, since, refused", [
    ("on", "", True), ("on", "garbage", True), ("on", "2026-12-20T00:00:00Z", False),
    ("off", "", False),
])
def test_cutoff_enforcer(monkeypatch, caplog, publish, since, refused):
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", publish)
    monkeypatch.setattr(config, "PLAN_EVENTS_SINCE", since)
    with caplog.at_level(logging.ERROR, logger=config.log.name):
        assert config.enforce_plan_events_cutoff() is refused
    assert config.PLAN_EVENTS_PUBLISH == ("off" if refused else publish)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == (1 if refused else 0)


@pytest.mark.parametrize("mode, secret, refused", [
    ("shadow", "", True), ("java", "", True), ("java", "s3cret", False),
    ("shadow", "s3cret", False), ("python", "", False),
])
def test_secret_enforcer(monkeypatch, caplog, mode, secret, refused):
    monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", secret)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET_PREVIOUS", "old-s3cret-value")
    with caplog.at_level(logging.ERROR, logger=config.log.name):
        assert config.enforce_alert_delivery_secret() is refused
    assert config.ALERT_DELIVERY == ("python" if refused else mode)
    assert "old-s3cret-value" not in caplog.text
    assert len([r for r in caplog.records if r.levelno == logging.ERROR]) == (1 if refused else 0)


def test_apply_env_runs_both_refusals_and_settles_the_change_log(monkeypatch):
    for attr in ("ALERT_DELIVERY", "ALERT_SIGNING_SECRET", "PLAN_EVENTS_PUBLISH",
                 "PLAN_EVENTS_SINCE"):
        monkeypatch.setattr(config, attr, CAST_DEFAULTS[attr])
    monkeypatch.setenv("ALERT_DELIVERY", "java")
    monkeypatch.setenv("ALERT_SIGNING_SECRET", "")
    monkeypatch.setenv("PLAN_EVENTS_PUBLISH", "on")
    monkeypatch.setenv("PLAN_EVENTS_SINCE", "")
    changed = config._apply_env()
    assert config.ALERT_DELIVERY == "python"
    assert config.PLAN_EVENTS_PUBLISH == "off"
    assert "ALERT_DELIVERY" not in changed
    assert "PLAN_EVENTS_PUBLISH" not in changed


def test_apply_env_keeps_a_valid_java_mode(monkeypatch):
    for attr in ("ALERT_DELIVERY", "ALERT_SIGNING_SECRET"):
        monkeypatch.setattr(config, attr, CAST_DEFAULTS[attr])
    monkeypatch.setenv("ALERT_DELIVERY", "java")
    monkeypatch.setenv("ALERT_SIGNING_SECRET", "s3cret")
    changed = config._apply_env()
    assert config.ALERT_DELIVERY == "java"
    assert changed["ALERT_DELIVERY"] == ("python", "java")


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V276_FIELDS)))
    def default_cast(self, request):
        return (request.param, CAST_DEFAULTS[request.param])


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V276_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V276_FIELDS[request.param][1]}"
