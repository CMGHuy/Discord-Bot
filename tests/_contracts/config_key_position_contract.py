"""Shared contract: a config key sits right after a named neighbour in FIELDS (v268 CONTRACT bucket)."""
from __future__ import annotations

from swingbot import config


class ConfigKeyPositionContract:
    """Run by a Test* subclass that provides the ``position`` fixture (``(attr, after)``).

    Merged (v268) from tests/test_config_v205_keys.py::test_sits_right_after_the_logs_refresh_knob,
    tests/test_config_v208_keys.py::test_sits_after_the_v204_snapshot_knobs and
    tests/test_config_v218_keys.py::test_sits_right_after_the_slow_request_threshold
    (none carries a docstring).
    """

    def test_sits_right_after_its_neighbour(self, position):
        attr, after = position
        attrs = [f.attr for f in config.FIELDS]
        assert attrs.index(attr) == attrs.index(after) + 1
