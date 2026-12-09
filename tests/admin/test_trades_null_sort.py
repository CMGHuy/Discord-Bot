"""v73 runners with no TP2 retain nulls-last sorting in both directions."""
import pytest

import swingbot.admin.app

from swingbot.admin.api_v1.trades import _sorted_rows


def rows():
    return [{"id": "a", "target": 140.0}, {"id": "b", "target": None},
            {"id": "c", "target": 120.0}]


@pytest.mark.parametrize("descending, expected", [
    pytest.param(False, ["c", "a", "b"], id="ascending"),
    pytest.param(True, ["a", "c", "b"], id="descending_too"),
])
def test_nulls_sort_last(descending, expected):
    """Merged (v268) from test_nulls_sort_last_ascending and
    test_nulls_sort_last_descending_too."""
    assert [row["id"] for row in _sorted_rows(rows(), "target", descending)] == expected


def test_all_null_column_does_not_raise():
    only_nulls = [{"id": "a", "target": None}, {"id": "b", "target": None}]
    assert len(_sorted_rows(only_nulls, "target", True)) == 2
