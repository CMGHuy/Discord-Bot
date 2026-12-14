"""v270 Stage 1, intraday side: agreement, turn lag, whipsaw, first hour,
session direction, volatility groups and the gate. Pure functions over a
confirmed state series (index = bar start t, value reads bars closed before t)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import time

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit.intraday_truth import VOL_GROUPS
from swingbot.core.backtesting.trend_audit.states import NEUTRAL, UNKNOWN
from swingbot.core.backtesting.trend_audit.zigzag import EPS

LAG_MARGIN_BARS = 1
WHIPSAW_RATIO = 1.5
FIRST_HOUR_STARTS = (time(9, 30), time(10, 15))
NOON = time(12, 0)
_GATED = ("D1", "D2", "D3")


def _summary(values) -> dict:
    vals = [float(v) for v in values]
    if not vals:
        return {"median": None, "q1": None, "q3": None, "n": 0}
    q1, med, q3 = np.percentile(vals, [25, 50, 75])
    return {"median": float(med), "q1": float(q1), "q3": float(q3), "n": len(vals)}


def _labels(states: pd.Series, index) -> np.ndarray:
    return states.reindex(index, fill_value=UNKNOWN).to_numpy(dtype=object)


def _credits(labels: np.ndarray, truths: np.ndarray) -> np.ndarray:
    return np.where(labels == truths, 1.0, np.where(labels == NEUTRAL, 0.5, 0.0))


def _scored(labels: np.ndarray, truths: np.ndarray) -> dict:
    known = labels != UNKNOWN
    n, total = int(known.sum()), len(labels)
    credit = _credits(labels[known], truths[known])
    return {"share": float(credit.mean()) if n else None, "n": n, "unknown": total - n,
            "unknown_share": (total - n) / total if total else None}


def agreement(states: pd.Series, truth: pd.DataFrame, *, mask: pd.Series | None = None) -> dict:
    labels = _labels(states, truth.index)
    truths = truth["truth"].to_numpy(dtype=object)
    if mask is not None:
        keep = mask.reindex(truth.index, fill_value=False).to_numpy(dtype=bool)
        labels, truths = labels[keep], truths[keep]
    return _scored(labels, truths)


@dataclass(frozen=True)
class TurnLag:
    at: pd.Timestamp
    direction: str
    lag: int
    hit: bool


def _lag(labels: np.ndarray, i: int, stop: int, at: pd.Timestamp, direction: str) -> TurnLag:
    for j in range(i, stop):
        if labels[j] == direction:
            return TurnLag(at, direction, j - i, True)
    return TurnLag(at, direction, stop - i, False)


def turn_lags(states: pd.Series, truth: pd.DataFrame) -> list[TurnLag]:
    labels = _labels(states, truth.index)
    legs = truth["leg_id"].to_numpy()
    directions = truth["truth"].to_numpy(dtype=object)
    out = []
    for i in map(int, np.flatnonzero(truth["turn"].to_numpy(dtype=bool))):
        stop = i + 1
        while stop < len(legs) and legs[stop] == legs[i]:
            stop += 1
        out.append(_lag(labels, i, stop, truth.index[i], directions[i]))
    return out


def flips(states: pd.Series, truth: pd.DataFrame) -> int:
    labels = _labels(states, truth.index)
    sessions = truth["session"].to_numpy(dtype=object)
    before, after = labels[:-1], labels[1:]
    changed = (sessions[:-1] == sessions[1:]) & (before != after)
    known = (before != UNKNOWN) & (after != UNKNOWN)
    return int((changed & known).sum())


def whipsaw(states: pd.Series, truth: pd.DataFrame) -> float | None:
    legs = int(truth["leg_id"].nunique())
    return flips(states, truth) / legs if legs else None


def first_hour(states: pd.Series, truth: pd.DataFrame) -> dict:
    lo, hi = FIRST_HOUR_STARTS
    mask = pd.Series([lo <= t <= hi for t in pd.DatetimeIndex(truth.index).time], index=truth.index)
    return agreement(states, truth, mask=mask)


def session_direction(states: pd.Series, table: pd.DataFrame, *, column: str = "open_to_close") -> dict:
    index = pd.DatetimeIndex(states.index)
    noon = states[index.time == NOON]
    by_day = pd.Series(noon.to_numpy(dtype=object), index=pd.Index(index[index.time == NOON].date, dtype=object))
    present = by_day.reindex(table.index).dropna()
    out = _scored(present.to_numpy(dtype=object), table.loc[present.index, column].to_numpy(dtype=object))
    return {"share": out["share"], "n": out["n"], "unknown": out["unknown"],
            "missing": len(table) - len(present)}


@dataclass
class IntradayScore:
    detector: str
    turn_lag: dict                        # summary + "misses"
    whipsaw: float | None
    agreement: dict = field(default_factory=dict)
    flips: int = 0
    legs: int = 0
    first_hour: dict = field(default_factory=dict)
    session_direction: dict = field(default_factory=dict)
    coarse_direction: dict = field(default_factory=dict)
    by_vol: dict = field(default_factory=dict)
    unknown_bars: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "IntradayScore":
        return cls(**data)


def _lag_summary(lags: list[TurnLag]) -> dict:
    return {**_summary(t.lag for t in lags), "misses": sum(1 for t in lags if not t.hit)}


def _by_vol(states: pd.Series, truth: pd.DataFrame, table: pd.DataFrame) -> dict:
    out = {}
    for group in VOL_GROUPS:
        days = list(table.index[table["vol_group"] == group])
        part = truth[truth["session"].isin(days)]
        out[group] = {"agreement": agreement(states, part),
                      "lag": _lag_summary(turn_lags(states, part)),
                      "whipsaw": whipsaw(states, part)}
    return out


def score_intraday(detector: str, states: pd.Series, truth: pd.DataFrame,
                   table: pd.DataFrame) -> IntradayScore:
    return IntradayScore(
        detector=detector, turn_lag=_lag_summary(turn_lags(states, truth)),
        whipsaw=whipsaw(states, truth), agreement=agreement(states, truth),
        flips=flips(states, truth), legs=int(truth["leg_id"].nunique()),
        first_hour=first_hour(states, truth),
        session_direction=session_direction(states, table),
        coarse_direction=session_direction(states, table, column="coarse"),
        by_vol=_by_vol(states, truth, table),
        unknown_bars=int((_labels(states, truth.index) == UNKNOWN).sum()))


def stage1_intraday_gate(challenger: IntradayScore, baseline: IntradayScore) -> tuple[bool, list[str]]:
    if challenger.detector not in _GATED:
        return False, [f"not gated: {challenger.detector} is the baseline"]
    if challenger.turn_lag["n"] != baseline.turn_lag["n"]:
        raise ValueError(f"{challenger.detector} scored {challenger.turn_lag['n']} turns, "
                         f"{baseline.detector} {baseline.turn_lag['n']}")
    reasons = []
    lag, base = challenger.turn_lag["median"], baseline.turn_lag["median"]
    if lag is None or base is None or lag > base - LAG_MARGIN_BARS + EPS:
        reasons.append(f"lag: median {lag} is not {LAG_MARGIN_BARS} bar below {baseline.detector}'s {base}")
    whip, base_whip = challenger.whipsaw, baseline.whipsaw
    if whip is None or base_whip is None or whip > WHIPSAW_RATIO * base_whip + EPS:
        reasons.append(f"whipsaw: {whip} > {WHIPSAW_RATIO} x {base_whip}")
    return not reasons, reasons
