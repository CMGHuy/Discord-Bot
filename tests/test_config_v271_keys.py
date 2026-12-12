"""v271: plan data freshness switches (spec § 1, § 2, Rollout)."""
import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract

#: attr -> (type, default), in FIELDS order. Key == attr.
V271_FIELDS = {
    "STALE_FRAME_GUARD": ("select", "on"),
    "STALE_FRAME_ALERT_PCT": ("number", "10"),
    "FRESHNESS_BY_DATE": ("select", "on"),
    "EMPTY_REPLY_RETRY_MINUTES": ("number", "30"),
}
CAST_DEFAULTS = {"STALE_FRAME_GUARD": "on", "STALE_FRAME_ALERT_PCT": 10,
                 "FRESHNESS_BY_DATE": "on", "EMPTY_REPLY_RETRY_MINUTES": 30}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V271_FIELDS))
def test_field_is_a_hot_reloadable_data_sources_knob(attr):
    field = _field(attr)
    kind, default = V271_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", kind, default)
    assert field.hot_reloadable is True
    assert field.sensitive is False
    assert attr not in config.searchable_attrs()
    assert "v271" in field.help


def test_fields_sit_together_after_the_provider_alert_keys():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("EMPTY_SYMBOLS_ALERT_PCT") + 1
    assert attrs[start:start + len(V271_FIELDS)] == list(V271_FIELDS)


def test_guard_modes_and_a_typo_lands_on_the_shipped_default():
    field = _field("STALE_FRAME_GUARD")
    assert [value for value, _label in field.options] == ["on", "log", "off"]
    assert config._MODE_VALUES["STALE_FRAME_GUARD"] == ("on", "log", "off")
    assert config._MODE_FALLBACK["STALE_FRAME_GUARD"] == "on"
    assert config._cast(field, "LOG") == "log"
    assert config._cast(field, "offf") == "on"


def test_freshness_modes_and_a_typo_lands_on_the_shipped_default():
    field = _field("FRESHNESS_BY_DATE")
    assert [value for value, _label in field.options] == ["on", "off"]
    assert config._MODE_VALUES["FRESHNESS_BY_DATE"] == ("on", "off")
    assert config._MODE_FALLBACK["FRESHNESS_BY_DATE"] == "on"
    assert config._cast(field, "nope") == "on"


@pytest.mark.parametrize("attr, lo, hi", [("STALE_FRAME_ALERT_PCT", 1, 100),
                                          ("EMPTY_REPLY_RETRY_MINUTES", 5, 720)])
def test_number_bounds(attr, lo, hi):
    field = _field(attr)
    assert (field.min, field.max) == (lo, hi)


def test_the_test_session_runs_with_both_switches_off():
    # tests/conftest.py::_pin_dotenv_settings: the live-lane scan tests feed
    # old-dated make_ohlcv frames; the guard and refresher tests switch on.
    assert config.STALE_FRAME_GUARD == "off"
    assert config.FRESHNESS_BY_DATE == "off"


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V271_FIELDS)))
    def default_cast(self, request):
        return (request.param, CAST_DEFAULTS[request.param])


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V271_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V271_FIELDS[request.param][1]}"
