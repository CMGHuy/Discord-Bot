"""v270 Stage 1, general side: episode lags, false alarms, swing agreement, gate.

Pure functions over a confirmed state series (index = session D, value reads
bars <= s) and the hindsight truth. Imports the truth types; no detector."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Callable, Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit.general_truth import TruthEpisode
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UNKNOWN, UP
from swingbot.core.backtesting.trend_audit.zigzag import EPS, LENGTH_GROUPS

LAG_MARGIN = 5
FA_RATIO = 1.5
KINDS = ("bear", "correction")
_GATED = ("G1", "G3", "G4")


@dataclass(frozen=True)
class EpisodeHit:
    episode: TruthEpisode
    hit: bool
    entry_lag: int
    bottom_risk: float | None
    exit_lag: int | None

    def to_dict(self) -> dict:
        return {**self.episode.to_dict(), "hit": self.hit, "entry_lag": self.entry_lag,
                "bottom_risk": self.bottom_risk, "exit_lag": self.exit_lag}


def _summary(values) -> dict:
    vals = [float(v) for v in values]
    if not vals:
        return {"median": None, "q1": None, "q3": None, "n": 0}
    q1, med, q3 = np.percentile(vals, [25, 50, 75])
    return {"median": float(med), "q1": float(q1), "q3": float(q3), "n": len(vals)}


def _aligned(states: pd.Series, index) -> np.ndarray:
    return states.reindex(index, fill_value=UNKNOWN).to_numpy(dtype=object)


def _first(labels: np.ndarray, start: int, stop: int, wanted: tuple) -> int | None:
    for i in range(start, stop):
        if labels[i] in wanted:
            return i
    return None


def _one(labels, values, index, ep: TruthEpisode, has_up: bool) -> EpisodeHit:
    p = index.get_loc(pd.Timestamp(ep.peak))
    t = index.get_loc(pd.Timestamp(ep.trough))
    i = _first(labels, p, t + 1, (DOWN,))
    if i is None:
        return EpisodeHit(ep, False, ep.sessions, None, None)
    risk = 0.0 if i == p else (ep.peak_close - values[i - 1]) / (ep.peak_close - ep.trough_close)
    j = _first(labels, t, len(labels), (UP,) if has_up else (NEUTRAL, UP))
    return EpisodeHit(ep, True, i - p, float(risk), None if j is None else j - t)


def score_episodes(states: pd.Series, episodes: Sequence[TruthEpisode], closes: pd.Series,
                   *, has_up: bool) -> list[EpisodeHit]:
    index = pd.DatetimeIndex(closes.index)
    labels = _aligned(states, index)
    values = closes.to_numpy(dtype="float64")
    return [_one(labels, values, index, ep, has_up) for ep in episodes]


def _down_runs(states: pd.Series) -> list[tuple[date, date]]:
    days = list(pd.DatetimeIndex(states.index).date)
    runs, start = [], None
    for k, label in enumerate(states.to_numpy(dtype=object)):
        if label == DOWN and start is None:
            start = k
        elif label != DOWN and start is not None:
            runs.append((days[start], days[k - 1]))
            start = None
    if start is not None:
        runs.append((days[start], days[-1]))
    return runs


def false_alarms(states: pd.Series, episodes: Sequence[TruthEpisode]) -> list[tuple[date, date]]:
    spans = [(e.peak, e.trough) for e in episodes]
    return [(a, b) for a, b in _down_runs(states)
            if not any(a <= trough and peak <= b for peak, trough in spans)]


def _credit(label: str, truth: str) -> float:
    if label == truth:
        return 1.0
    return 0.5 if label == NEUTRAL else 0.0


def _agreement(labels: np.ndarray, truths: np.ndarray) -> dict:
    known = [(lab, tru) for lab, tru in zip(labels, truths) if lab != UNKNOWN]
    n = len(known)
    share = sum(_credit(lab, tru) for lab, tru in known) / n if n else None
    return {"share": share, "n": n, "unknown": len(labels) - n}


def swing_agreement(states: pd.Series, swings: pd.DataFrame) -> dict[str, dict]:
    labels = _aligned(states, swings.index)
    truths = swings["truth"].to_numpy(dtype=object)
    groups = swings["length_group"].to_numpy(dtype=object)
    out = {"all": _agreement(labels, truths)}
    for group in LENGTH_GROUPS:
        mask = groups == group
        out[group] = _agreement(labels[mask], truths[mask])
    return out


@dataclass
class GeneralScore:
    detector: str
    has_up: bool
    n_episodes: int
    pooled_lag: dict
    misses: int
    false_alarms: list                     # [[first iso, last iso], ...]
    lag_by_kind: dict = field(default_factory=dict)
    bottom_risk_by_kind: dict = field(default_factory=dict)
    exit_lag_by_kind: dict = field(default_factory=dict)
    misses_by_kind: dict = field(default_factory=dict)
    swing: dict = field(default_factory=dict)
    unknown_sessions: int = 0
    episodes: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "GeneralScore":
        return cls(**data)


def _by_kind(hits: Sequence[EpisodeHit], value: Callable[[EpisodeHit], float | None]) -> dict:
    return {kind: _summary(value(h) for h in hits
                           if h.episode.kind == kind and value(h) is not None) for kind in KINDS}


def _exits(found: Sequence[EpisodeHit]) -> dict:
    out = _by_kind(found, lambda h: h.exit_lag)
    for kind in KINDS:
        out[kind]["never"] = sum(1 for h in found if h.episode.kind == kind and h.exit_lag is None)
    return out


def score_general(detector: str, states: pd.Series, episodes: Sequence[TruthEpisode],
                  closes: pd.Series, swings: pd.DataFrame, *, has_up: bool,
                  all_episodes: Sequence[TruthEpisode]) -> GeneralScore:
    hits = score_episodes(states, episodes, closes, has_up=has_up)
    found = [h for h in hits if h.hit]
    return GeneralScore(
        detector=detector, has_up=has_up, n_episodes=len(hits),
        pooled_lag=_summary(h.entry_lag for h in hits),
        misses=len(hits) - len(found),
        false_alarms=[[a.isoformat(), b.isoformat()] for a, b in false_alarms(states, all_episodes)],
        lag_by_kind=_by_kind(hits, lambda h: h.entry_lag),
        bottom_risk_by_kind=_by_kind(found, lambda h: h.bottom_risk),
        exit_lag_by_kind=_exits(found),
        misses_by_kind={k: sum(1 for h in hits if not h.hit and h.episode.kind == k) for k in KINDS},
        swing=swing_agreement(states, swings),
        unknown_sessions=int((states == UNKNOWN).sum()),
        episodes=[h.to_dict() for h in hits])


def stage1_general_gate(challenger: GeneralScore, baseline: GeneralScore) -> tuple[bool, list[str]]:
    if challenger.detector not in _GATED:
        return False, [f"not gated: {challenger.detector} is a baseline or reference"]
    if challenger.n_episodes != baseline.n_episodes:
        raise ValueError(f"{challenger.detector} scored {challenger.n_episodes} episodes, "
                         f"{baseline.detector} {baseline.n_episodes}")
    reasons = []
    lag, base = challenger.pooled_lag["median"], baseline.pooled_lag["median"]
    if lag is None or base is None or lag > base - LAG_MARGIN + EPS:
        reasons.append(f"lag: median {lag} is not {LAG_MARGIN} sessions below "
                       f"{baseline.detector}'s {base}")
    fa, base_fa = len(challenger.false_alarms), len(baseline.false_alarms)
    if fa > FA_RATIO * base_fa:
        reasons.append(f"false alarms: {fa} > {FA_RATIO} x {base_fa}")
    if challenger.misses > baseline.misses:
        reasons.append(f"misses: {challenger.misses} > {baseline.misses}")
    return not reasons, reasons
