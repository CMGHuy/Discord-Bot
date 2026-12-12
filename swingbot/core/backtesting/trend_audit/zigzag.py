"""Hindsight zigzag legs: the general 10% swing truth on daily closes and the
building block of the intraday 0.4% session truth (intraday_truth.py)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import pandas as pd

from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UP

EPS = 1e-12
GENERAL_PCT = 0.10
LENGTH_GROUPS = ("<20", "20-60", ">60")


@dataclass(frozen=True)
class Leg:
    start: int
    end: int
    direction: str


def _rose(x: float, ref: float, pct: float) -> bool:
    return x / ref - 1.0 >= pct - EPS


def _fell(x: float, ref: float, pct: float) -> bool:
    return 1.0 - x / ref >= pct - EPS


def _first_direction(v: list[float], i: int, pct: float) -> str | None:
    if _rose(v[i], v[0], pct):
        return UP
    if _fell(v[i], v[0], pct):
        return DOWN
    return None


def _in_leg(v, i, pct, pivot, direction, ext, legs):
    """One step inside an established leg; returns (pivot, direction, ext)."""
    x, e = v[i], v[ext]
    beyond = x > e if direction == UP else x < e
    if beyond:
        return pivot, direction, i
    reversed_ = _fell(x, e, pct) if direction == UP else _rose(x, e, pct)
    if reversed_:
        legs.append(Leg(pivot, ext, direction))
        return ext, DOWN if direction == UP else UP, i
    return pivot, direction, ext


def _sign(first: float, last: float) -> str:
    return UP if last > first else DOWN if last < first else NEUTRAL


def zigzag_legs(values: Sequence[float], pct: float) -> list[Leg]:
    v = [float(x) for x in values]
    if len(v) < 2:
        return []
    legs: list[Leg] = []
    pivot, direction, ext = 0, None, 0
    for i in range(1, len(v)):
        if direction is None:
            direction = _first_direction(v, i, pct)
            ext = i
        else:
            pivot, direction, ext = _in_leg(v, i, pct, pivot, direction, ext, legs)
    legs.append(Leg(pivot, len(v) - 1, direction or _sign(v[0], v[-1])))
    return legs


def leg_positions(legs: Sequence[Leg], n: int) -> list[int]:
    out = [0] * n
    for k, leg in enumerate(legs):
        for p in range(leg.start + 1, min(leg.end, n - 1) + 1):
            out[p] = k
    return out


def leg_labels(legs: Sequence[Leg], n: int) -> list[str]:
    if not legs:
        return [NEUTRAL] * n
    return [legs[k].direction for k in leg_positions(legs, n)]


def length_group(n: int) -> str:
    if n < 20:
        return LENGTH_GROUPS[0]
    return LENGTH_GROUPS[1] if n <= 60 else LENGTH_GROUPS[2]


def general_swings(closes: pd.Series, pct: float = GENERAL_PCT) -> pd.DataFrame:
    if len(closes) < 2:
        raise ValueError("general_swings needs at least two closes")
    legs = zigzag_legs(closes.to_numpy(dtype="float64"), pct)
    pos = leg_positions(legs, len(closes))
    lengths = [legs[k].end - legs[k].start for k in pos]
    return pd.DataFrame({"truth": [legs[k].direction for k in pos],
                         "swing_len": pd.Series(lengths, dtype="int64").to_numpy(),
                         "length_group": [length_group(n) for n in lengths]},
                        index=closes.index)
