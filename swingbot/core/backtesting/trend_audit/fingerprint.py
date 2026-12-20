"""v270: a SHA-256 over the source of the modules that produce checkpointed labels.

A resumed audit stage reuses a checkpointed unit only when its row carries the
fingerprint of the code running now, so editing a detector (a constant, a raw
rule, the G0 window) recomputes the units instead of silently reusing stale
labels. Used by scripts/research/trend_audit_general.py and the intraday script.
"""
from __future__ import annotations

import hashlib
import inspect
from collections.abc import Iterable
from types import ModuleType


def _source(module: ModuleType) -> str:
    return inspect.getsource(module)


def code_fingerprint(modules: Iterable[ModuleType]) -> str:
    """Hex SHA-256 over (name, source) of ``modules``, independent of their order."""
    digest = hashlib.sha256()
    for module in sorted(modules, key=lambda m: m.__name__):
        digest.update(module.__name__.encode("utf-8") + b"\0")
        digest.update(_source(module).encode("utf-8") + b"\0")
    return digest.hexdigest()
