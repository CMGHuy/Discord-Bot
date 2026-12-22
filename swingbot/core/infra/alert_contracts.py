"""v276: the three wire contracts, loaded from the repo-root ``contracts/`` directory.

The schema files there are the single source for Python and Java. ``contracts/``
ships in the bot image through ``COPY . .``.
"""
import functools
import json
from pathlib import Path

import jsonschema

CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"
SCHEMAS = ("alert-event.v1", "plan-event.v1", "delivery-result.v1")

_validators: dict = {}


@functools.lru_cache(maxsize=None)
def schema(name: str) -> dict:
    """The parsed schema for `name`; the same object on every call."""
    if name not in SCHEMAS:
        raise ValueError(f"unknown contract {name!r}")
    return json.loads((CONTRACTS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))


def validate(name: str, doc: dict) -> None:
    """Raise jsonschema.ValidationError when `doc` does not match contract `name`."""
    validator = _validators.get(name)
    if validator is None:
        validator = _validators[name] = jsonschema.Draft202012Validator(schema(name))
    validator.validate(doc)
