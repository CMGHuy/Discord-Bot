import ast
import pathlib


import pytest


@pytest.mark.parametrize("module_path", [
    pytest.param("swingbot/commands/slash.py", id="slash"),
    pytest.param("swingbot/commands/info.py", id="info"),
])
def test_no_direct_colour(module_path):
    """Merged (v268) from test_slash_commands.py::test_slash_has_no_direct_colour and
    test_views.py::test_info_has_no_direct_colour."""
    tree = ast.parse(pathlib.Path(module_path).read_text(encoding="utf-8"))
    assert not [node.lineno for node in ast.walk(tree)
                if isinstance(node, ast.Attribute) and node.attr in ("Color", "Colour")]
