"""Hindsight drawdown truth on SPY closes: bear (>= 20%) and correction
(>= 10%, < 20%) episodes from a running peak that re-arms after a 20% rally
(primary) or from the all-time high (descriptive sensitivity table)."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import peaks

BEAR_DEPTH = 0.20
CORRECTION_DEPTH = 0.10
ANCHORS = ("rearm", "ath")


@dataclass(frozen=True)
class TruthEpisode:
    kind: str
    peak: date
    trough: date
    end: date | None
    peak_close: float
    trough_close: float
    depth: float
    sessions: int

    def to_dict(self) -> dict:
        return {"kind": self.kind, "peak": self.peak.isoformat(),
                "trough": self.trough.isoformat(),
                "end": self.end.isoformat() if self.end else None,
                "peak_close": self.peak_close, "trough_close": self.trough_close,
                "depth": self.depth, "sessions": self.sessions}


def _kind(depth: float) -> str | None:
    if depth >= BEAR_DEPTH - peaks.EPS:
        return "bear"
    if depth >= CORRECTION_DEPTH - peaks.EPS:
        return "correction"
    return None


def _segment_starts(values: np.ndarray, peak: np.ndarray) -> list[int]:
    return [0] + [i for i in range(1, len(values))
                  if values[i] >= peak[i - 1] or peak[i] != peak[i - 1]]


def drawdown_episodes(closes: pd.Series, *, anchor: str = "rearm") -> list[TruthEpisode]:
    if anchor not in ANCHORS:
        raise ValueError(f"anchor must be one of {ANCHORS}, got {anchor!r}")
    if closes.empty:
        return []
    values = closes.to_numpy(dtype="float64")
    peak = peaks.running_peak(closes, rearm=peaks.REARM if anchor == "rearm" else None)
    days = list(pd.DatetimeIndex(closes.index).date)
    starts = _segment_starts(values, peak.to_numpy())
    out = []
    for k, s in enumerate(starts):
        e = starts[k + 1] if k + 1 < len(starts) else len(values)
        t = s + int(np.argmin(values[s:e]))
        depth = 1.0 - values[t] / values[s]
        kind = _kind(depth)
        if kind:
            out.append(TruthEpisode(kind, days[s], days[t], days[e] if e < len(values) else None,
                                    float(values[s]), float(values[t]), float(depth), t - s))
    return out


def scored_episodes(episodes: Sequence[TruthEpisode], start: date, end: date) -> list[TruthEpisode]:
    return [e for e in episodes if e.end is not None and e.peak >= start and e.trough <= end]
