"""Shared contract: a config key default casts to its documented value (v268 CONTRACT bucket)."""
from __future__ import annotations

from swingbot import config


class ConfigKeyDefaultCastContract:
    """Run by a Test* subclass that provides the ``default_cast`` fixture (``(attr, expected)``).

    Merged (v268) from tests/test_config_v171_keys.py::test_default_casts_to_the_documented_value,
    tests/test_config_v201_keys.py::test_default_casts_to_the_documented_value,
    tests/test_config_v204_keys.py::test_default_casts_to_the_documented_value and
    tests/test_config_v209_keys.py::test_default_casts_to_the_documented_value
    (none carries a docstring).
    """

    def test_default_casts_to_the_documented_value(self, default_cast):
        attr, expected = default_cast
        field = next(f for f in config.FIELDS if f.attr == attr)
        value = config._cast(field, field.default)
        assert value == expected
        assert type(value) is type(expected)
