"""Shared contract tests (v268 spec section 2, the CONTRACT bucket).

One module per feature, ``tests/_contracts/<feature>_contract.py``: never
``test_*.py``, so it belongs to no suite and ``suites.count_tests`` does not
count it. It holds a base class whose name does NOT start with ``Test``,
parametrised over the implementations; each feature test file runs it by
subclassing it under a ``Test`` name::

    from tests._contracts.store_contract import StoreContract

    class TestStoreContract(StoreContract):
        pass

Test ids always carry the implementation name (``registry_params``). Where a
registry exists (edge modules, strategies, stores), the implementation list is
derived from it, and the feature file adds one completeness test through
``assert_registry_complete``, so a registry entry can never silently lose its
guard. Every merged test keeps its provenance (bug, plan id or reason) in the
contract's docstring or ids. A change here widens ``testrun.py changed``
(``scripts/dev/select_tests.py::CONTRACT_PREFIXES``).
"""
from __future__ import annotations

from collections.abc import Iterable

import pytest


def registry_params(names: Iterable[str]) -> list:
    """One ``pytest.param(name, id=name)`` per distinct name, sorted.

    Raises ValueError on an empty registry: pytest would skip a contract with an
    empty parameter set, and a guard over nothing guards nothing.
    """
    distinct = sorted(set(names))
    if not distinct:
        raise ValueError("empty registry: a contract needs at least one implementation")
    return [pytest.param(name, id=name) for name in distinct]


def assert_registry_complete(registry: Iterable[str], covered: Iterable[str], *, what: str) -> None:
    """Fail naming every registry entry the contract's parameter list leaves out."""
    missing = sorted(set(registry) - set(covered))
    if missing:
        raise AssertionError(f"{what}: registry entries with no contract case: {', '.join(missing)}")
