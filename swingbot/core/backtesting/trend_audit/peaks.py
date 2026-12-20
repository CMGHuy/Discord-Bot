"""The causal running peak shared by the drawdown truth and G2. The value at
t reads closes <= t only, so a detector may call it on bars <= s."""
from __future__ import annotations

import numpy as np
import pandas as pd

TRIGGER = 0.10
REARM = 0.20
EPS = 1e-12


def _step(v: float, peak, trough, in_episode: bool, rearm: float, trigger: float):
    if peak is None or v >= peak:
        return v, v, False
    trough = min(trough, v)
    if in_episode and v / trough - 1.0 >= rearm - EPS:
        return v, v, False
    # The trough only falls while the peak holds, so the drop never shrinks:
    # once the trigger is met the episode stays open without an extra flag test.
    return peak, trough, 1.0 - trough / peak >= trigger - EPS


def running_peak(closes: pd.Series, *, rearm: float | None = REARM,
                 trigger: float = TRIGGER) -> pd.Series:
    values = closes.to_numpy(dtype="float64")
    if np.isnan(values).any():
        raise ValueError("running_peak: NaN close in the series")
    if rearm is None:
        return pd.Series(np.maximum.accumulate(values), index=closes.index, dtype="float64")
    out = np.empty_like(values)
    peak, trough, in_episode = None, None, False
    for i, v in enumerate(values):
        peak, trough, in_episode = _step(float(v), peak, trough, in_episode, rearm, trigger)
        out[i] = peak
    return pd.Series(out, index=closes.index, dtype="float64")
