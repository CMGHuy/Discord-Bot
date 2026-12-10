"""Shared contract: every config key is listed in .env.example with its default (v268 CONTRACT bucket)."""
from __future__ import annotations

import pathlib

REPO = pathlib.Path(__file__).resolve().parents[2]


class ConfigKeyEnvExampleContract:
    """Run by a Test* subclass that provides the ``env_line`` fixture (``KEY=default``).

    Merged (v268) from tests/test_config_v162_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v205_keys.py::test_env_example_lists_it_with_its_default,
    tests/test_config_v208_keys.py::test_env_example_lists_it_with_its_default,
    tests/test_config_v218_keys.py::test_env_example_lists_it_with_its_default,
    tests/test_config_v227_keys.py::test_env_example_lists_it_on,
    tests/test_config_v239_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v171_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v201_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v204_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v209_keys.py::test_env_example_lists_the_key_with_its_default,
    tests/test_config_v260_keys.py::test_env_example_lists_the_key_with_its_default
    (none carries a docstring).
    """

    def test_env_example_lists_the_key_with_its_default(self, env_line):
        text = (REPO / ".env.example").read_text(encoding="utf-8")
        assert f"\n{env_line}\n" in text
