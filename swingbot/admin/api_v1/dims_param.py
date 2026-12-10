"""v269 § 1: the one owner of `?dims=` parsing.

Shared by the route (`analytics._dims_param`, which raises a 400) and the
freshness tag (`prebuilt_read._request_views`, which must never raise), so the
two cannot disagree on what a valid `dims=` is."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from swingbot.core.analytics.aggregate import DIMENSIONS


@dataclass(frozen=True)
class DimsInvalid:
    """A `?dims=` the route answers with a 400; `message` is its text."""

    message: str


def parse_dims(args: Mapping[str, str]) -> list[str] | None | DimsInvalid:
    """Names in request order, duplicates collapsed; None when `dims` is absent.

    An unknown name, an empty list, or `dim` beside it is a `DimsInvalid`.
    Never raises."""
    if "dims" not in args:
        return None
    if "dim" in args:
        return DimsInvalid("pass dim or dims, not both")
    names = list(dict.fromkeys(n.strip() for n in args.get("dims", "").split(",") if n.strip()))
    if not names:
        return DimsInvalid(f"dims must name at least one of {list(DIMENSIONS)}")
    unknown = [n for n in names if n not in DIMENSIONS]
    if unknown:
        return DimsInvalid(f"dims must be from {list(DIMENSIONS)}, got {unknown[0]!r}")
    return names
