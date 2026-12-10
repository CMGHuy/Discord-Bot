"""v261: percentile maths shared by the scan's quotes.summary and the summariser."""
import math

import pytest

from swingbot.core.infra.percentiles import percentile


@pytest.mark.parametrize("values, q, expected", [
    ([1, 2, 3, 4], 50, 2.5),
    ([1, 2, 3, 4], 95, 3.85),
    ([1, 2, 3, 4], 90, 3.7),
    ([1, 2, 3, 4], 0, 1.0),
    ([1, 2, 3, 4], 100, 4.0),
    ([4, 1, 3, 2], 50, 2.5),                  # input order does not matter
    ([7], 50, 7.0),
    ([7], 95, 7.0),
    ([0.1, 0.2, 0.4], 50, 0.2),
    ([1, 2], 33.3333, 1.333),                 # rounded to 3 dp
])
def test_linear_interpolation_between_closest_ranks(values, q, expected):
    assert percentile(values, q) == expected


def test_no_values_is_none_not_zero():
    assert percentile([], 50) is None
    assert percentile((), 95) is None


def test_non_finite_and_none_values_are_ignored():
    assert percentile([1, None, float("nan"), 3, float("inf")], 50) == 2.0
    assert percentile([None, float("nan")], 50) is None


def test_a_generator_is_accepted():
    assert percentile((x for x in [10, 20, 30]), 50) == 20.0


@pytest.mark.parametrize("q", [-1, 100.5, float("nan")])
def test_q_outside_0_to_100_raises(q):
    with pytest.raises(ValueError):
        percentile([1, 2, 3], q)


def test_the_result_is_a_plain_float():
    out = percentile([1, 2, 3], 50)
    assert type(out) is float and not math.isnan(out)
