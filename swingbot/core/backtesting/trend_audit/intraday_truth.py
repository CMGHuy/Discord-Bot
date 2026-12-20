"""Hindsight intraday truth: a 0.4% zigzag on 15-minute closes per session,
seeded at the prior session's close so an opening gap is the first leg; no leg
runs past the close. Imported by the metrics and scripts, never by a detector."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

import pandas as pd

from swingbot.core.backtesting.trend_audit import zigzag
from swingbot.core.backtesting.trend_audit.states import DOWN, NEUTRAL, UP

ZIGZAG_PCT = 0.004
VOL_GROUPS = ("low", "mid", "high")
TRUTH_COLUMNS = ["truth", "leg_id", "leg_len", "turn", "session", "bar_no"]
TABLE_COLUMNS = ["range_pct", "vol_group", "coarse", "open_to_close", "legs"]


def session_legs(closes: Sequence[float], prior_close: float,
                 pct: float = ZIGZAG_PCT) -> list[zigzag.Leg]:
    return zigzag.zigzag_legs([float(prior_close), *(float(c) for c in closes)], pct)


def _direction(start: float, end: float) -> str:
    return UP if end > start else DOWN if end < start else NEUTRAL


def prior_closes(bars: pd.DataFrame) -> dict[date, float]:
    last = bars.groupby("session", sort=True)["Close"].last()
    return {last.index[k]: float(last.iloc[k - 1]) for k in range(1, len(last))}


def _session_truth(group: pd.DataFrame, seed: float, first_id: int):
    legs = session_legs(group["Close"].to_numpy(), seed)
    pos = zigzag.leg_positions(legs, len(group) + 1)[1:]
    # pos is non-decreasing from leg 0, so a change marks a new leg's first bar;
    # the session's first bar (i == 0) is never a turn.
    turn = [i > 0 and pos[i - 1] != k for i, k in enumerate(pos)]
    part = pd.DataFrame({
        "truth": [legs[k].direction for k in pos],
        "leg_id": [first_id + k for k in pos],
        "leg_len": [legs[k].end - legs[k].start for k in pos],
        "turn": turn,
        "session": group["session"].to_numpy(),
        "bar_no": group["bar_no"].to_numpy(),
    }, index=group.index)
    return part, first_id + len(legs)


def _empty_truth() -> pd.DataFrame:
    return pd.DataFrame({"truth": pd.Series(dtype=object), "leg_id": pd.Series(dtype="int64"),
                         "leg_len": pd.Series(dtype="int64"), "turn": pd.Series(dtype=bool),
                         "session": pd.Series(dtype=object), "bar_no": pd.Series(dtype="int64")},
                        index=pd.DatetimeIndex([]))


def truth_frame(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame:
    parts, next_id = [], 0
    for day, group in bars.groupby("session", sort=True):
        if day in prior_close:
            part, next_id = _session_truth(group.sort_index(), prior_close[day], next_id)
            parts.append(part)
    if not parts:
        return _empty_truth()
    out = pd.concat(parts).sort_index()
    return out.astype({"leg_id": "int64", "leg_len": "int64", "turn": bool, "bar_no": "int64"})


def _vol_groups(range_pct: pd.Series) -> list:
    if len(range_pct) < 3:
        return [None] * len(range_pct)
    bins = pd.qcut(range_pct.rank(method="first"), 3, labels=list(VOL_GROUPS))
    return [str(v) for v in bins]


def session_table(bars: pd.DataFrame, prior_close: Mapping[date, float]) -> pd.DataFrame:
    rows = []
    for day, g in bars.groupby("session", sort=True):
        if day not in prior_close:
            continue
        seed = float(prior_close[day])
        rows.append({"session": day,
                     "range_pct": float(g["High"].max() - g["Low"].min()) / seed,
                     "coarse": _direction(seed, float(g["Close"].iloc[-1])),
                     "open_to_close": _direction(float(g["Open"].iloc[0]),
                                                 float(g["Close"].iloc[-1])),
                     "legs": len(session_legs(g["Close"].to_numpy(), seed))})
    if not rows:
        return pd.DataFrame(columns=TABLE_COLUMNS, index=pd.Index([], name="session"))
    table = pd.DataFrame(rows).set_index("session")
    table["vol_group"] = pd.Series(_vol_groups(table["range_pct"]), index=table.index, dtype=object)
    table["legs"] = table["legs"].astype("int64")
    return table[TABLE_COLUMNS]
