"""v270 no-lookahead perturbation (spec Stage 0 check 3): every bar at and
after a cut becomes noise; no label at or before the cut may change. A test in
the deliverables and a precondition of every stage run."""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit.sessions import AuditSession
from swingbot.core.market import intraday_trend as it

NOISE_SEED = 42
NOISE_SIGMA = 0.05
CONTEXT_SESSIONS = it.HISTORY_SESSIONS + 1
_WICK = 0.01
_MAX_VOLUME = 2_000_000


def _noise_values(base: float, n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    close = base * np.exp(rng.normal(0.0, NOISE_SIGMA, n))
    open_ = base * np.exp(rng.normal(0.0, NOISE_SIGMA, n))
    wick = np.abs(rng.normal(0.0, _WICK, (2, n)))
    return {"Open": open_, "Close": close,
            "High": np.maximum(open_, close) * (1.0 + wick[0]),
            "Low": np.minimum(open_, close) * (1.0 - wick[1]),
            "Volume": rng.integers(0, _MAX_VOLUME, n).astype("float64")}


def noise_after(frame: pd.DataFrame, cut: pd.Timestamp, *, inclusive: bool,
                seed: int = NOISE_SEED) -> pd.DataFrame:
    """``frame`` with the OHLCV of every row after ``cut`` (at or after when
    ``inclusive``) replaced by seeded noise around the kept rows' median close."""
    hit = np.asarray(frame.index >= cut if inclusive else frame.index > cut)
    out = frame.copy()
    if not hit.any():
        return out
    kept = pd.to_numeric(frame["Close"], errors="coerce")[~hit].dropna()
    base = float(kept.median()) if len(kept) else 100.0
    for col, values in _noise_values(base, int(hit.sum()), np.random.default_rng(seed)).items():
        if col in out.columns:
            out[col] = out[col].astype("float64")
            out.loc[hit, col] = values
    return out


def general_cuts(index: pd.DatetimeIndex, n: int = 12, *,
                 seed: int = NOISE_SEED) -> list[pd.Timestamp]:
    """``n`` distinct sorted sessions drawn from ``[WINDOW_BARS, len(index))``."""
    candidates = np.arange(gd.WINDOW_BARS, len(index))
    if len(candidates) < n:
        raise ValueError(f"{len(candidates)} cut candidates past {gd.WINDOW_BARS} bars; need {n}")
    picks = np.sort(np.random.default_rng(seed).choice(candidates, n, replace=False))
    return [index[p] for p in picks]


def _bar_starts(session: AuditSession) -> list[pd.Timestamp]:
    """Every scheduled bar start of the session, open to the last before close."""
    count = (session.close - session.open) // it.INTERVAL
    return [pd.Timestamp(session.open + k * it.INTERVAL) for k in range(count)]


def intraday_cuts(sessions: Sequence[AuditSession], n: int = 12, *,
                  seed: int = NOISE_SEED) -> list[pd.Timestamp]:
    """Every bar start of ``n`` distinct sessions drawn after the history window
    (an off-by-one leak shows only at the bar where a state confirms)."""
    pool = list(sessions[it.HISTORY_SESSIONS:])
    if len(pool) < n:
        raise ValueError(f"{len(pool)} sessions after {it.HISTORY_SESSIONS} of history; need {n}")
    rng = np.random.default_rng(seed)
    chosen = [pool[i] for i in sorted(rng.choice(len(pool), n, replace=False))]
    return [cut for s in chosen for cut in _bar_starts(s)]


def _changes(a: pd.Series, b: pd.Series, head: str, kind: str, fmt: str) -> list[str]:
    differ = a != b
    return [f"{head}: {kind} at {ts:{fmt}} changed {a[ts]} -> {b[ts]}"
            for ts in a.index[differ.to_numpy()]]


def general_failures(detector: str, spy: pd.DataFrame, vix: pd.DataFrame | None,
                     cuts: Sequence[pd.Timestamp], *, lookback: int = 30,
                     seed: int = NOISE_SEED) -> list[str]:
    """Raw labels and confirmed states over the ``lookback`` sessions ending at
    each cut that move once every bar at or after the cut is noise."""
    out: list[str] = []
    for cut in cuts:
        c = spy.index.get_loc(cut)
        window = spy.index[max(1, c - lookback + 1):c + 1]
        noisy_spy = noise_after(spy, cut, inclusive=True, seed=seed)
        noisy_vix = None if vix is None else noise_after(vix, cut, inclusive=True, seed=seed + 1)
        before = gd.raw_labels(detector, spy, vix, sessions=window)
        after = gd.raw_labels(detector, noisy_spy, noisy_vix, sessions=window)
        head = f"{detector} cut {cut:%Y-%m-%d}"
        out += _changes(before, after, head, "raw label", "%Y-%m-%d")
        out += _changes(gd.confirmed(detector, before), gd.confirmed(detector, after),
                        head, "state", "%Y-%m-%d")
    return out


def _context(bars: pd.DataFrame, sessions: Sequence[AuditSession],
             cut: pd.Timestamp) -> tuple[pd.DataFrame, list[AuditSession]]:
    days = list(dict.fromkeys(bars["session"]))
    day = cut.date()
    if day not in days:
        raise ValueError(f"cut {cut} falls on no session in bars")
    k = days.index(day)
    keep = days[max(0, k - CONTEXT_SESSIONS):k + 2]
    wanted = set(keep)
    return bars[bars["session"].isin(keep)], [s for s in sessions if s.day in wanted]


def intraday_failures(detector: str, bars: pd.DataFrame, sessions: Sequence[AuditSession],
                      cuts: Sequence[pd.Timestamp], *, seed: int = NOISE_SEED) -> list[str]:
    """States at every bar starting at or before each cut that move once every
    bar at or after the cut is noise (both sides read the same session slice;
    the clean side runs once per cut session)."""
    out: list[str] = []
    clean: dict[object, tuple[pd.DataFrame, list[AuditSession], pd.Series]] = {}
    for cut in cuts:
        if cut.date() not in clean:  # one clean run per session context
            part, sess = _context(bars, sessions, cut)
            clean[cut.date()] = (part, sess, idet.intraday_states(detector, part, sess))
        part, sess, a = clean[cut.date()]
        b = idet.intraday_states(detector, noise_after(part, cut, inclusive=True, seed=seed), sess)
        upto = a.index <= cut
        out += _changes(a[upto], b[upto], f"{detector} cut {cut:%Y-%m-%d %H:%M}", "state",
                        "%Y-%m-%d %H:%M")
    return out
