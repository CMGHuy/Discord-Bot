"""v270 Stage 3: label split of the bot's own trades, week-cluster interval, gate.
Descriptive with a fixed pass rule; licenses nothing live."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from swingbot.core.backtesting.trend_audit import END
from swingbot.core.backtesting.trend_audit.states import DOWN, UNKNOWN, UP

MIN_AGAINST = 30
Q_MAX = 0.10
CI = (2.5, 97.5)
LONG, SHORT = "bullish", "bearish"
DROP_KEYS = ("no_r", "no_time", "after_end")
_AGAINST = {LONG: DOWN, SHORT: UP}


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
