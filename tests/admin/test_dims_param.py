"""v269 V269-1: the one `?dims=` parser (spec § 1)."""
from __future__ import annotations

import pytest
from werkzeug.datastructures import MultiDict

from swingbot.admin.api_v1.dims_param import DimsInvalid, parse_dims
from swingbot.core.analytics.aggregate import DIMENSIONS


def test_absent_dims_is_none():
    assert parse_dims(MultiDict()) is None
    assert parse_dims(MultiDict({"dim": "strategy"})) is None


def test_names_keep_request_order_and_collapse_duplicates():
    assert parse_dims(MultiDict({"dims": "dow, strategy,dow,,strategy "})) == ["dow", "strategy"]


@pytest.mark.parametrize("args, message", [
    ({"dim": "strategy", "dims": "horizon"}, "pass dim or dims, not both"),
    ({"dims": ""}, f"dims must name at least one of {list(DIMENSIONS)}"),
    ({"dims": " , "}, f"dims must name at least one of {list(DIMENSIONS)}"),
    ({"dims": "strategy,tier"}, f"dims must be from {list(DIMENSIONS)}, got 'tier'"),
])
def test_invalid_dims_is_a_marker_with_the_routes_message(args, message):
    result = parse_dims(MultiDict(args))
    assert result == DimsInvalid(message)


def test_the_marker_is_frozen():
    marker = DimsInvalid("x")
    with pytest.raises(Exception):
        marker.message = "y"  # type: ignore[misc]


def test_the_module_imports_neither_analytics_nor_prebuilt_read():
    import ast
    import pathlib

    from swingbot.admin.api_v1 import dims_param
    tree = ast.parse(pathlib.Path(dims_param.__file__).read_text(encoding="utf-8"))
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [n for n in names if n.endswith(("analytics", "prebuilt_read")) and "core" not in n], names
