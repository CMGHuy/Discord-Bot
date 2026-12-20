"""v270 Stage 2: forward returns, block bootstrap, spread against the baseline
on the same sessions, abstention cap, gate. Pure; reads no file."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import timedelta

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import RESAMPLES, SEED
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UNKNOWN, UP

GENERAL_HORIZON = 20
INTRADAY_HORIZON = 4
BLOCK_GENERAL = 20
MAX_ABSTAIN = 0.50
CI = (2.5, 97.5)
_CHUNK = 1_000
_BAR = timedelta(minutes=15)
_GATED = ("G1", "G3", "G4", "D1", "D2", "D3")
_TOL = 1e-9   # inclusive bounds: a float-rounding tie passes


def general_forward(closes: pd.Series, horizon: int = GENERAL_HORIZON) -> pd.Series:
    values = closes.to_numpy(dtype="float64")
    out = np.full(len(values), np.nan)
    s = np.arange(len(values)) - 1
    ok = (s >= 0) & (s + horizon < len(values))
    out[ok] = 100.0 * (values[s[ok] + horizon] / values[s[ok]] - 1.0)
    return pd.Series(out, index=closes.index, name="fwd")


def intraday_forward(bars: pd.DataFrame, horizon: int = INTRADAY_HORIZON) -> pd.Series:
    close = bars["Close"].to_numpy(dtype="float64")
    starts = pd.DatetimeIndex(bars.index)
    session = bars["session"].to_numpy(dtype=object)
    out = np.full(len(close), np.nan)
    i = np.arange(1, max(len(close) - horizon + 1, 1))
    a, b = i - 1, i + horizon - 1
    ok = (session[a] == session[b]) & np.asarray(starts[b] - starts[a] == horizon * _BAR)
    out[i[ok]] = 100.0 * (close[b[ok]] / close[a[ok]] - 1.0)
    return pd.Series(out, index=bars.index, name="fwd")


def general_blocks(index: pd.DatetimeIndex, size: int = BLOCK_GENERAL) -> pd.Series:
    return pd.Series(np.arange(len(index)) // size, index=index, name="block")


def intraday_blocks(bars: pd.DataFrame) -> pd.Series:
    return pd.Series(bars["session"].to_numpy(dtype=object), index=bars.index, name="block")


def _rows(states: pd.Series, fwd: pd.Series, up: str, down: str,
          blocks: pd.Series | None = None) -> pd.DataFrame:
    data = pd.DataFrame({"state": states.reindex(fwd.index, fill_value=UNKNOWN), "fwd": fwd})
    if blocks is not None:
        data["block"] = blocks.reindex(fwd.index)
    return data[np.isfinite(data["fwd"]) & data["state"].isin([up, down])]


def spread(states: pd.Series, fwd: pd.Series, *, up: str, down: str) -> float | None:
    data = _rows(states, fwd, up, down)
    ups, downs = data.loc[data["state"] == up, "fwd"], data.loc[data["state"] == down, "fwd"]
    if ups.empty or downs.empty:
        return None
    return float(ups.mean() - downs.mean())


def _block_sums(data: pd.DataFrame, up: str) -> np.ndarray:
    """One row per block: (sum up, count up, sum down, count down)."""
    is_up = (data["state"] == up).to_numpy()
    f = data["fwd"].to_numpy(dtype="float64")
    cols = pd.DataFrame({"su": np.where(is_up, f, 0.0), "cu": is_up.astype(float),
                         "sd": np.where(is_up, 0.0, f), "cd": (~is_up).astype(float)},
                        index=data["block"].to_numpy())
    return cols.groupby(level=0, sort=True).sum().to_numpy()


def _chunk_spreads(rng: np.random.Generator, sums: np.ndarray, rows: int) -> np.ndarray:
    n = len(sums)
    picks = rng.integers(0, n, size=(rows, n))
    flat = (np.arange(rows)[:, None] * n + picks).ravel()
    totals = np.bincount(flat, minlength=rows * n).reshape(rows, n) @ sums
    kept = totals[(totals[:, 1] > 0) & (totals[:, 3] > 0)]
    return kept[:, 0] / kept[:, 1] - kept[:, 2] / kept[:, 3]


def block_bootstrap(states: pd.Series, fwd: pd.Series, blocks: pd.Series, *, up: str, down: str,
                    n_resamples: int = RESAMPLES, seed: int = SEED) -> np.ndarray:
    sums = _block_sums(_rows(states, fwd, up, down, blocks), up)
    if len(sums) == 0:
        return np.array([])
    rng = np.random.default_rng(seed)
    parts = [_chunk_spreads(rng, sums, min(_CHUNK, n_resamples - start))
             for start in range(0, n_resamples, _CHUNK)]
    return np.concatenate(parts)


def one_sided_p(draws: np.ndarray, *, null_at_or_above: bool) -> float | None:
    if len(draws) == 0:
        return None
    null = draws >= 0 if null_at_or_above else draws <= 0
    return (1 + int(np.sum(null))) / (len(draws) + 1)


@dataclass
class ForecastResult:
    detector: str
    has_up: bool
    up: str
    down: str
    n: int                         # rows with a finite forward return
    n_up: int
    n_down: int
    abstain_share: float | None
    mean_up: float | None
    mean_down: float | None
    spread: float | None
    ci_low: float | None
    ci_high: float | None
    draws: int                     # kept bootstrap draws
    p: float | None
    n_same: int
    spread_same: float | None
    baseline_spread_same: float | None

    def to_dict(self) -> dict:
        return asdict(self)


def _pair(has_up: bool) -> tuple[str, str]:
    return (UP, DOWN) if has_up else (NEUTRAL, DOWN)


def _mean(fwd: pd.Series, labels: pd.Series, state: str) -> float | None:
    picked = fwd[labels == state]
    return float(picked.mean()) if len(picked) else None


def _same(labels: pd.Series, base: pd.Series, pair: tuple, base_pair: tuple) -> pd.Index:
    return labels.index[labels.isin(pair).to_numpy() & base.isin(base_pair).to_numpy()]


def _interval(draws: np.ndarray) -> tuple[float | None, float | None]:
    if len(draws) == 0:
        return None, None
    lo, hi = np.percentile(draws, CI)
    return float(lo), float(hi)


def forecast(detector: str, states: pd.Series, baseline_states: pd.Series, fwd: pd.Series,
             blocks: pd.Series, *, has_up: bool, baseline_has_up: bool = False) -> ForecastResult:
    up, down = _pair(has_up)
    finite = fwd[np.isfinite(fwd)]
    labels = states.reindex(finite.index, fill_value=UNKNOWN)
    base = baseline_states.reindex(finite.index, fill_value=UNKNOWN)
    n_up, n_down = int((labels == up).sum()), int((labels == down).sum())
    draws = block_bootstrap(states, fwd, blocks, up=up, down=down)
    ci_low, ci_high = _interval(draws)
    same = finite.loc[_same(labels, base, (up, down), _pair(baseline_has_up))]
    b_up, b_down = _pair(baseline_has_up)
    return ForecastResult(
        detector=detector, has_up=has_up, up=up, down=down, n=len(finite),
        n_up=n_up, n_down=n_down,
        abstain_share=(len(finite) - n_up - n_down) / len(finite) if len(finite) else None,
        mean_up=_mean(finite, labels, up), mean_down=_mean(finite, labels, down),
        spread=spread(states, fwd, up=up, down=down), ci_low=ci_low, ci_high=ci_high,
        draws=len(draws), p=one_sided_p(draws, null_at_or_above=False), n_same=len(same),
        spread_same=spread(states, same, up=up, down=down),
        baseline_spread_same=spread(baseline_states, same, up=b_up, down=b_down))


def _short(value, bound) -> bool:
    return value is None or bound is None or value < bound - _TOL * max(1.0, abs(bound))


def stage2_gate(result: ForecastResult) -> tuple[bool, list[str]]:
    if result.detector not in _GATED:
        return False, [f"not gated: {result.detector} is a baseline or reference"]
    reasons = []
    if result.spread is None or result.spread <= 0:
        reasons.append(f"spread: {result.spread} is not above 0")
    if result.ci_low is None or result.ci_low <= 0:
        reasons.append(f"interval: lower bound {result.ci_low} does not exclude 0")
    if _short(result.spread_same, result.baseline_spread_same):
        reasons.append(f"baseline: {result.spread_same} < baseline {result.baseline_spread_same} "
                       f"on {result.n_same} shared rows")
    if result.abstain_share is None or result.abstain_share > MAX_ABSTAIN + _TOL:
        reasons.append(f"abstain: {result.abstain_share} > {MAX_ABSTAIN}")
    return not reasons, reasons
