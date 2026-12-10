"""v171: the shared market-data layer's flags and knobs (spec D2, D6, Rollout)."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract


#: attr -> (type, default). Key == attr for every v171 field. Dict order is the FIELDS order.
V171_FIELDS = {
    "MARKETDATA_LAYER": ("select", "off"),
    "DAILY_DELTA_FETCH": ("checkbox", "false"),
    "PLAN_REBUILD_ENABLED": ("checkbox", "false"),
    "TAPE_SHARED_ENABLED": ("checkbox", "false"),
    "MARKETDATA_PG_TIMEOUT_MS": ("number", "250"),
    "MARKETDATA_LEASE_SECONDS": ("number", "30"),
    "QUOTE_MAX_AGE_REQUOTE_S": ("number", "5"),
    "QUOTE_MAX_AGE_MONITOR_S": ("number", "15"),
    "QUOTE_MAX_AGE_SCAN_S": ("number", "15"),
    "QUOTE_MAX_AGE_DASHBOARD_S": ("number", "15"),
    "QUOTE_MAX_AGE_ADMIN_S": ("number", "60"),
    "INDEX_QUOTE_MAX_AGE_S": ("number", "60"),
    "EARNINGS_MAX_AGE_S": ("number", "21600"),
    "REBUILD_PRICE_MAX_AGE_S": ("number", "60"),
    "TAPE_STALE_FALLBACK_S": ("number", "180"),
    "ALPACA_BUDGET_PER_MINUTE": ("number", "150"),
    "YF_BUDGET_PER_MINUTE": ("number", "60"),
    "DELTA_WINDOW_MAX_DAYS": ("number", "30"),
    "ALPACA_ANCHOR_DATE": ("text", "2017-01-03"),
    "REANCHOR_WEEKDAY": ("number", "6"),
    "REANCHOR_HOUR": ("number", "4"),
    "TAPE_PROXY_SYMBOLS": ("text", "^GSPC=SPY,^NDX=QQQ,^DJI=DIA,^VIX=VIXY,SI=F=SLV"),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V171_FIELDS))
def test_field_is_a_hot_reloadable_excluded_data_sources_knob(attr):
    field = _field(attr)
    kind, default = V171_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", kind, default)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert attr not in config.searchable_attrs()
    assert "v171" in field.help


def test_fields_sit_together_after_the_spot_quote_age():
    # v260 inserts the MARKETDATA_PG_POOL_* block after MARKETDATA_PG_TIMEOUT_MS
    # v262 inserts its four fields after YF_BUDGET_PER_MINUTE
    v262 = {"MARKETDATA_ASYNC", "MARKETDATA_ASYNC_CONCURRENCY",
            "QUOTE_STALE_SESSION_S", "QUOTE_STALE_EXTENDED_S"}
    attrs = [f.attr for f in config.FIELDS
             if not f.attr.startswith("MARKETDATA_PG_POOL_") and f.attr not in v262]
    start = attrs.index("SPOT_QUOTE_MAX_AGE_SECONDS") + 1
    assert attrs[start:start + len(V171_FIELDS)] == list(V171_FIELDS)


def test_layer_mode_is_off_count_on_and_a_typo_falls_back_to_off():
    field = _field("MARKETDATA_LAYER")
    assert [value for value, _label in field.options] == ["off", "count", "on"]
    assert config._MODE_VALUES["MARKETDATA_LAYER"] == ("off", "count", "on")
    assert config._cast(field, "COUNT") == "count"
    assert config._cast(field, "on") == "on"
    assert config._cast(field, "shadow") == "off"


def _expected(kind, default):
    return {"number": int, "checkbox": lambda v: v == "true"}.get(kind, str)(default)


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V171_FIELDS)))
    def default_cast(self, request):
        return (request.param, _expected(*V171_FIELDS[request.param]))


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V171_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V171_FIELDS[request.param][1]}"


def test_module_attributes_exist():
    for attr in V171_FIELDS:
        assert hasattr(config, attr), attr
