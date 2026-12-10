"""v260 B4: the market-data side pool's queue wait and per-role sizes --
restart-only schema keys (index "Contracts: config")."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract


#: attr -> (default, min, max, step). Dict order is the FIELDS order.
V260_FIELDS = {
    "MARKETDATA_PG_POOL_TIMEOUT_MS": ("1000", 100, 10000, 50),
    "MARKETDATA_PG_POOL_BOT_SIZE": ("2", 1, 10, 1),
    "MARKETDATA_PG_POOL_BOT_OVERFLOW": ("3", 0, 10, 1),
    "MARKETDATA_PG_POOL_ADMIN_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_ADMIN_OVERFLOW": ("3", 0, 10, 1),
    "MARKETDATA_PG_POOL_REFRESHER_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_REFRESHER_OVERFLOW": ("1", 0, 10, 1),
    "MARKETDATA_PG_POOL_WORKER_SIZE": ("1", 1, 10, 1),
    "MARKETDATA_PG_POOL_WORKER_OVERFLOW": ("1", 0, 10, 1),
}


def _field(attr):
    return next(f for f in config.FIELDS if f.attr == attr)


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_field_is_a_restart_only_data_sources_number(attr):
    field = _field(attr)
    default, low, high, step = V260_FIELDS[attr]
    assert (field.key, field.section, field.type, field.default) == (
        attr, "Data Sources", "number", default)
    assert (field.min, field.max, field.step) == (low, high, step)
    assert field.hot_reloadable is False
    assert field.search_class == "excluded"
    assert field.help.startswith("v260. Restart-only.")


def test_fields_sit_together_right_after_the_statement_timeout():
    attrs = [f.attr for f in config.FIELDS]
    start = attrs.index("MARKETDATA_PG_TIMEOUT_MS") + 1
    assert attrs[start:start + len(V260_FIELDS)] == list(V260_FIELDS)
    assert attrs[start + len(V260_FIELDS)] == "MARKETDATA_LEASE_SECONDS"


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_default_casts_to_the_documented_int(attr):
    assert config._cast(_field(attr), _field(attr).default) == int(V260_FIELDS[attr][0])


@pytest.mark.parametrize("attr", sorted(V260_FIELDS))
def test_the_module_attribute_is_an_int(attr):
    assert isinstance(getattr(config, attr), int)


def test_pool_wait_is_its_own_key_not_the_statement_timeout():
    assert _field("MARKETDATA_PG_POOL_TIMEOUT_MS").default != _field("MARKETDATA_PG_TIMEOUT_MS").default


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params(sorted(V260_FIELDS)))
    def env_line(self, request):
        return f"{request.param}={V260_FIELDS[request.param][0]}"
