"""v205 V205-3: the slow-request threshold (index "Config field")."""

import pytest

from swingbot import config
from tests._contracts import registry_params
from tests._contracts.config_key_env_example_contract import ConfigKeyEnvExampleContract
from tests._contracts.config_key_position_contract import ConfigKeyPositionContract

ATTR = "ADMIN_SLOW_REQUEST_MS"


def _field():
    return next(f for f in config.FIELDS if f.attr == ATTR)


def test_is_a_hot_reloadable_admin_ui_number():
    field = _field()
    assert (field.key, field.section, field.type, field.default) == (ATTR, "Admin UI", "number", "2000")
    assert (field.min, field.max, field.step) == (100, 60000, 100)
    assert field.hot_reloadable is True
    assert field.search_class == "excluded"
    assert "v205" in field.help


class TestConfigKeyPositionContract(ConfigKeyPositionContract):
    @pytest.fixture(params=registry_params([ATTR]))
    def position(self, request):
        return (request.param, "LOGS_REFRESH_SECONDS")


def test_default_casts_to_2000():
    assert config._cast(_field(), _field().default) == 2000


class TestConfigKeyEnvExampleContract(ConfigKeyEnvExampleContract):
    @pytest.fixture(params=registry_params([ATTR]))
    def env_line(self, request):
        return f"{request.param}=2000"
