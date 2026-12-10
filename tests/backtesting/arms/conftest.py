"""Shared fixtures for tests/backtesting/arms/ (v268: moved from 3 test files)."""
import pytest

from tests.backtesting.test_v74_fixture import load_v74_fixture


@pytest.fixture(scope="module")
def frame():
    return load_v74_fixture()["AAPL"]
