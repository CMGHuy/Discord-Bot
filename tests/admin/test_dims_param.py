"""v269 V269-1: the one `?dims=` parser (spec § 1)."""
from __future__ import annotations

import ast
import pathlib

import pytest
from werkzeug.datastructures import MultiDict

from swingbot.admin.api_v1 import dims_param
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


def _node_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    prefix = f"{node.module}." if node.module else ""
    return [node.module or ""] + [prefix + a.name for a in node.names]


def _imported_names(source: str) -> list[str]:
    return [name for node in ast.walk(ast.parse(source)) for name in _node_names(node)]


def _forbidden(names: list[str]) -> list[str]:
    return [n for n in names if n.endswith(("analytics", "prebuilt_read")) and "core" not in n]


@pytest.mark.parametrize("source", [
    "from . import prebuilt_read",
    "from . import analytics as a",
    "from swingbot.admin.api_v1 import analytics",
    "from .prebuilt_read import etag_inputs",
    "import swingbot.admin.api_v1.analytics",
])
def test_the_import_check_sees_every_import_style(source):
    assert _forbidden(_imported_names(source))


def test_the_module_imports_neither_analytics_nor_prebuilt_read():
    names = _imported_names(pathlib.Path(dims_param.__file__).read_text(encoding="utf-8"))
    assert not _forbidden(names), names
