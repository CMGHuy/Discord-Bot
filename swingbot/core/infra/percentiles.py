"""Percentile maths: linear interpolation between closest ranks (numpy's default
``linear`` method). Used by ``scan_events`` and the events summariser (V261-15)."""
import math
from collections.abc import Iterable


def percentile(values: Iterable, q: float) -> float | None:
    if not isinstance(q, (int, float)) or not math.isfinite(q) or not 0 <= q <= 100:
        raise ValueError(f"q must be in 0..100, got {q!r}")
    xs = sorted(v for v in values
                if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v))
    if not xs:
        return None
    n = len(xs)
    pos = (n - 1) * q / 100
    lo = math.floor(pos)
    hi = min(lo + 1, n - 1)
    return round(float(xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)), 3)
