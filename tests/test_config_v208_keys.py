"""v208 V208-5: the Benchmark tab's proxy key (index "Global Constraints")."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract
from tests._contracts.config_key_position_contract import ConfigKeyPositionContract

ATTR = "BENCHMARK_PROXY_SYMBOLS"
DEFAULT = "^IXIC=ONEQ,^DJI=DIA"


def _field(attr=ATTR):
    return next(f for f in config.FIELDS if f.attr == attr)


def test_is_a_hot_reloadable_data_sources_text_key():
    field = _field()
    assert (field.key, field.section, field.type, field.default) == (ATTR, "Data Sources", "text", DEFAULT)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert "v208" in field.help


class TestConfigKeyPositionContract(ConfigKeyPositionContract):
    @pytest.fixture(params=registry_params([ATTR]))
    def position(self, request):
        return (request.param, "ADMIN_STALE_SNAPSHOT_EXTENDED_S")


def test_default_casts_to_itself():
    assert config._cast(_field(), _field().default) == DEFAULT


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params([ATTR]))
    def env_line(self, request):
        return f"{request.param}={DEFAULT}"


def test_the_tape_key_is_untouched():
    assert _field("TAPE_PROXY_SYMBOLS").default == "^GSPC=SPY,^NDX=QQQ,^DJI=DIA,^VIX=VIXY,SI=F=SLV"
