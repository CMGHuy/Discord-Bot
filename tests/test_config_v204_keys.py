"""v204: the snapshot worker's cadence, budget and staleness knobs (index "Config fields")."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_default_cast_contract import ConfigKeyDefaultCastContract
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract


#: attr -> (default, min, max). Dict order is the FIELDS order.
V204_FIELDS = {
    "ADMIN_SNAPSHOT_REGULAR_S": ("300", 60, 3600),
    "ADMIN_SNAPSHOT_EXTENDED_S": ("900", 60, 7200),
    "ADMIN_SNAPSHOT_CLOSED_S": ("3600", 300, 21600),
    "ADMIN_SNAPSHOT_BUDGET_S": ("90", 10, 600),
    "ADMIN_STALE_SNAPSHOT_REGULAR_S": ("600", 60, 3600),
    "ADMIN_STALE_SNAPSHOT_EXTENDED_S": ("1800", 300, 7200),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V204_FIELDS))
def test_field_is_a_hot_reloadable_data_sources_number(attr):
    field = _field(attr)
    default, low, high = V204_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "number", default)
    assert (field.min, field.max, field.step) == (low, high, 1)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert field.help.startswith("v204. ")


def test_fields_sit_together_after_the_v201_price_knobs():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("ADMIN_STALE_PRICE_EXTENDED_S") + 1
    assert attrs[start:start + len(V204_FIELDS)] == list(V204_FIELDS)


class TestConfigKeyDefaultCastContract(ConfigKeyDefaultCastContract):
    @pytest.fixture(params=registry_params(sorted(V204_FIELDS)))
    def default_cast(self, request):
        return (request.param, int(V204_FIELDS[request.param][0]))


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V204_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V204_FIELDS[request.param][0]}"
