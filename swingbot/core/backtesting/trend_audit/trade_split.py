"""v270 Stage 3: label split of the bot's own trades, week-cluster interval, gate.
Descriptive with a fixed pass rule; licenses nothing live."""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import END, RESAMPLES, SEED
from swingbot.core.backtesting.trend_audit.states import DOWN, UNKNOWN, UP
from swingbot.core.backtesting.trend_audit.zigzag import EPS

MIN_AGAINST = 30
Q_MAX = 0.10
CI = (2.5, 97.5)
LONG, SHORT = "bullish", "bearish"
DROP_KEYS = ("no_r", "no_time", "after_end")
_AGAINST = {LONG: DOWN, SHORT: UP}
_GATED = ("G1", "G3", "G4", "D1", "D2", "D3")


@dataclass(frozen=True)
class TaggedTrade:
    entry_date: str
    signal_date: str
    direction: str
    r_multiple: float
    label: str


def _r(value) -> float | None:
    try:
        r = float(value)
    except (TypeError, ValueError):
        return None
    return r if math.isfinite(r) else None


def _time(value) -> pd.Timestamp | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(stamp) else stamp


def _drop_reason(row: dict, end: date, time_field: str, r_field: str) -> str | None:
    if _r(row.get(r_field)) is None:
        return "no_r"
    stamp = _time(row.get(time_field))
    if stamp is None:
        return "no_time"
    return "after_end" if stamp.date() > end else None


def load_trade_rows(path: Path, *, end: date = END, time_field: str = "signal_date",
                    r_field: str = "r_multiple") -> tuple[list[dict], dict[str, int]]:
    kept, drops = [], dict.fromkeys(DROP_KEYS, 0)
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            reason = _drop_reason(row, end, time_field, r_field)
            if reason:
                drops[reason] += 1
            else:
                kept.append(row)
    return kept, drops


def _label(states: pd.Series, when: pd.Timestamp) -> str:
    value = states.get(when, UNKNOWN)
    return value if isinstance(value, str) else UNKNOWN


def tag(rows, states: pd.Series, *, time_field: str = "signal_date",
        r_field: str = "r_multiple") -> list[TaggedTrade]:
    out = []
    for row in rows:
        if row["direction"] not in _AGAINST:
            raise ValueError(f"unknown trade direction {row['direction']!r}")
        when = pd.Timestamp(row[time_field])
        out.append(TaggedTrade(entry_date=str(row.get("entry_date") or row[time_field])[:10],
                               signal_date=str(row[time_field]), direction=row["direction"],
                               r_multiple=float(row[r_field]), label=_label(states, when)))
    return out


def against(trade: TaggedTrade) -> bool:
    return _AGAINST.get(trade.direction) == trade.label


@dataclass(frozen=True)
class _Arm:
    entry_date: str
    r: float
    a: float                         # 1.0 against, 0.0 not against


def _diff(totals: np.ndarray) -> np.ndarray:
    return totals[:, 0] / totals[:, 1] - totals[:, 2] / totals[:, 3]


def week_draws(not_against: Sequence[TaggedTrade], against_: Sequence[TaggedTrade], *,
               n_resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray:
    arms = ([_Arm(t.entry_date, t.r_multiple, 0.0) for t in not_against]
            + [_Arm(t.entry_date, t.r_multiple, 1.0) for t in against_])
    sums = stats.week_sums(arms, lambda x: (x.r * x.a, x.a, x.r * (1 - x.a), 1 - x.a))
    return stats.week_cluster_bootstrap_sums(sums, _diff, n_resamples=n_resamples, seed=seed)


def _bucket(trades: Sequence[TaggedTrade]) -> dict:
    rs = [t.r_multiple for t in trades]
    wins, n = sum(1 for r in rs if r > 0), len(rs)
    return {"n": n, "wins": wins, "win_rate": wins / n if n else None,
            "exp_r": float(np.mean(rs)) if n else None, "total_r": float(sum(rs))}


def _p(draws: np.ndarray) -> float | None:
    return (1 + int(np.sum(draws >= 0))) / (len(draws) + 1) if len(draws) else None


def _interval(draws: np.ndarray) -> tuple[float | None, float | None]:
    if len(draws) == 0:
        return None, None
    lo, hi = np.percentile(draws, CI)
    return float(lo), float(hi)


@dataclass
class SplitResult:
    detector: str
    direction: str
    n_total: int
    n_unknown: int
    against: dict
    not_against: dict
    removed_share: float | None
    diff: float | None               # ExpR(against) - ExpR(not against)
    ci_low: float | None
    ci_high: float | None
    draws: int
    p: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def _exp_diff(a: dict, b: dict) -> float | None:
    return None if a["exp_r"] is None or b["exp_r"] is None else a["exp_r"] - b["exp_r"]


def _n_unknown(trades: Sequence[TaggedTrade]) -> int:
    return sum(1 for t in trades if t.label == UNKNOWN)


def split(detector: str, trades: Sequence[TaggedTrade], direction: str) -> SplitResult:
    if direction not in _AGAINST:
        raise ValueError(f"unknown trade direction {direction!r}")
    mine = [t for t in trades if t.direction == direction]
    hit = [t for t in mine if against(t)]
    rest = [t for t in mine if not against(t)]
    a, b = _bucket(hit), _bucket(rest)
    draws = week_draws(rest, hit) if direction == LONG else np.array([])
    lo, hi = _interval(draws)
    return SplitResult(detector=detector, direction=direction, n_total=len(mine),
                       n_unknown=_n_unknown(mine), against=a,
                       not_against=b, removed_share=len(hit) / len(mine) if mine else None,
                       diff=_exp_diff(a, b), ci_low=lo, ci_high=hi, draws=len(draws), p=_p(draws))


def _refused(result: SplitResult, baseline: SplitResult) -> list[str] | None:
    if result.detector not in _GATED:
        return [f"not gated: {result.detector} is a baseline or reference"]
    if result.direction != LONG:
        return ["shorts: reported, not gated"]
    if (result.n_total, result.direction) != (baseline.n_total, baseline.direction):
        raise ValueError(f"{result.detector} and {baseline.detector} split different trade sets")
    return None


def _failures(result: SplitResult, baseline: SplitResult, q: float | None) -> list[str]:
    # The two "at most" rules are inclusive: EPS keeps an exact tie passing after rounding.
    n, diff, hi, base = result.against["n"], result.diff, result.ci_high, baseline.diff
    rules = (
        (n < MIN_AGAINST, f"n: {n} against-trades < {MIN_AGAINST}"),
        (diff is None or diff >= 0, f"diff: {diff} is not below 0"),
        (hi is None or hi >= 0, f"interval: upper bound {hi} is not below 0"),
        (diff is None or base is None or diff > base + EPS,
         f"baseline: {diff} is less negative than {baseline.detector}'s {base}"),
        (q is None or q > Q_MAX + EPS, f"q: {q} > {Q_MAX}"),
    )
    return [reason for failed, reason in rules if failed]


def stage3_gate(result: SplitResult, baseline: SplitResult, q: float | None) -> tuple[bool, list[str]]:
    refused = _refused(result, baseline)
    if refused:
        return False, refused
    reasons = _failures(result, baseline, q)
    return not reasons, reasons
