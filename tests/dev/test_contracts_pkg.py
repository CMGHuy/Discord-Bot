"""v268: the shared contract helper package tests/_contracts/ (spec section 2, CONTRACT bucket)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests._contracts import assert_registry_complete, registry_params

REPO = Path(__file__).resolve().parents[2]
CONTRACTS = REPO / "tests" / "_contracts"


def test_registry_params_one_param_per_distinct_name_sorted_with_the_name_as_id():
    params = registry_params(["sr", "fib", "rsi", "fib"])
    assert [p.values for p in params] == [("fib",), ("rsi",), ("sr",)]
    assert [p.id for p in params] == ["fib", "rsi", "sr"]


def test_registry_params_accepts_any_iterable_such_as_registry_keys():
    registry = {"vwap": object(), "macd": object()}
    assert [p.id for p in registry_params(registry)] == ["macd", "vwap"]
    assert [p.id for p in registry_params(n for n in ("b", "a"))] == ["a", "b"]


def test_registry_params_refuses_an_empty_registry():
    """An empty parameter set would make pytest skip the contract: a guard over nothing."""
    with pytest.raises(ValueError, match="empty registry"):
        registry_params([])


def test_assert_registry_complete_passes_when_every_entry_is_covered():
    assert_registry_complete(["a", "b"], ["b", "a", "extra"], what="edge modules")


def test_assert_registry_complete_names_the_missing_entries_sorted():
    with pytest.raises(AssertionError) as exc:
        assert_registry_complete(["c", "a", "b"], ["b"], what="stores")
    assert str(exc.value) == "stores: registry entries with no contract case: a, c"


class _DemoContract:
    """The documented pattern: a base class not named Test*, run only where subclassed."""

    @pytest.fixture(params=registry_params(["alpha", "beta"]))
    def impl(self, request):
        return request.param

    def test_contract_case_id_names_the_implementation(self, impl, request):
        assert request.node.name == f"test_contract_case_id_names_the_implementation[{impl}]"


class TestDemoContract(_DemoContract):
    pass


def test_contract_modules_are_helpers_never_test_files():
    names = sorted(p.name for p in CONTRACTS.glob("*.py"))
    assert "__init__.py" in names
    assert [n for n in names if n != "__init__.py" and not n.endswith("_contract.py")] == []
    assert list(CONTRACTS.rglob("test_*.py")) == []


def test_contracts_dir_belongs_to_no_suite_and_the_manifest_stays_sound():
    sys.path.insert(0, str(REPO / "scripts" / "dev"))
    import suites

    assert suites.test_files("tests/_contracts") == []
    assert [p for p in suites.problems() if "_contracts" in p] == []
