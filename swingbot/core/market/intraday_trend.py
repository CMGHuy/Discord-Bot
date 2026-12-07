"""v259: the intraday market trend reader (spec § 1).

Pure: no network, store or wall clock. Bars arrive as SPY 15-minute bars with
a naive America/New_York bar-START index (the v162 store convention); only the
live adapter (`marketdata/spy_intraday.py`) converts timezones. The live scan
and the Plan B replay call the same functions, so they read the same trend.

The frozen constants below are pinned by tests/market/test_intraday_trend_bars.py;
changing any is not a new idea (spec § 4.4).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from swingbot.core.market import session as _session

INTERVAL = timedelta(minutes=15)
EMA_FAST = 9
EMA_SLOW = 21
CONFIRM_BARS = 2
OPENING_BARS = 2
STALE_MINUTES = 30
HISTORY_SESSIONS = 10
#: Fewer closed bars than this -> UNKNOWN, reason short_history (rule 5).
MIN_HISTORY_BARS = EMA_SLOW * 3

UP, DOWN, NEUTRAL, UNKNOWN, OFF_HOURS = "UP", "DOWN", "NEUTRAL", "UNKNOWN", "OFF_HOURS"
REASON_SHORT_HISTORY, REASON_STALE, REASON_OFF_HOURS = "short_history", "stale", "off_hours"

OHLCV = ("Open", "High", "Low", "Close", "Volume")


@dataclass(frozen=True)
class SessionHours:
    day: date
    open: datetime            # naive America/New_York
    close: datetime           # naive America/New_York; 13:00 on an early close


@dataclass(frozen=True)
class IntradayTrend:
    state: str                # UP | DOWN | NEUTRAL | UNKNOWN | OFF_HOURS
    since: datetime | None    # naive NY bar close the current state was confirmed
    last_bar_close: datetime | None
    vwap: float | None
    ema_fast: float | None
    ema_slow: float | None
    raw_state: str | None     # this bar's unconfirmed reading
    reason: str | None        # None, or REASON_*


@dataclass(frozen=True)
class Flip:
    at: datetime              # naive NY close of the confirming bar
    from_state: str
    to_state: str
    close: float
    vwap: float | None
    ema_fast: float
    ema_slow: float


def session_hours(day: date) -> SessionHours | None:
    """The NYSE regular session of ``day`` (early closes end at 13:00), or None
    on a weekend or a full-day holiday."""
    if day.weekday() >= 5 or day in _session.NYSE_HOLIDAYS:
        return None
    return SessionHours(day=day,
                        open=datetime.combine(day, _session.RTH_OPEN),
                        close=datetime.combine(day, _session.session_close(day)))


def _require_naive(index, now_et: datetime) -> None:
    if getattr(index, "tz", None) is not None:
        raise ValueError("bars_15m must carry a naive America/New_York index; "
                         "the live adapter converts, the reader never does")
    if getattr(now_et, "tzinfo", None) is not None:
        raise ValueError("now_et must be a naive America/New_York datetime")


def _frame(bars_15m: pd.DataFrame | None) -> pd.DataFrame:
    """OHLCV floats on a sorted, de-duplicated DatetimeIndex; None -> empty."""
    if bars_15m is None:
        return pd.DataFrame({c: pd.Series(dtype="float64") for c in OHLCV},
                            index=pd.DatetimeIndex([]))
    out = bars_15m[list(OHLCV)].astype("float64")
    out.index = pd.DatetimeIndex(out.index)
    out = out[~out.index.duplicated(keep="last")]
    return out.sort_index()


def _session_mask(index: pd.DatetimeIndex) -> np.ndarray:
    """True for bars that open at or after their session's open and close at or
    before its close; False on non-session days."""
    days = index.normalize()
    hours = {d: session_hours(d.date()) for d in days.unique()}
    opens = pd.DatetimeIndex(days.map({d: h.open if h else pd.NaT for d, h in hours.items()}))
    closes = pd.DatetimeIndex(days.map({d: h.close if h else pd.NaT for d, h in hours.items()}))
    return np.asarray((index >= opens) & (index + INTERVAL <= closes))


def _last_sessions(frame: pd.DataFrame) -> pd.DataFrame:
    days = frame.index.normalize()
    keep = days.unique()[-HISTORY_SESSIONS:]
    return frame[days.isin(keep)]


def usable_bars(bars_15m: pd.DataFrame | None, *, now_et: datetime) -> pd.DataFrame:
    """Closed bars only (rule 1), inside each session's open-close (rule 2),
    from the last HISTORY_SESSIONS sessions present (rule 3)."""
    frame = _frame(bars_15m)
    _require_naive(frame.index, now_et)
    if frame.empty:
        return frame
    frame = frame[frame.index + INTERVAL <= now_et]
    frame = frame[_session_mask(frame.index)]
    return _last_sessions(frame)


def _raw_states(table: pd.DataFrame) -> pd.Series:
    """Rule 6: UP when close > VWAP and fast > slow, DOWN when both below,
    else NEUTRAL; the first OPENING_BARS bars of a session are NEUTRAL.
    A missing VWAP compares False both ways, so it reads NEUTRAL."""
    up = (table["Close"] > table["vwap"]) & (table["ema_fast"] > table["ema_slow"])
    down = (table["Close"] < table["vwap"]) & (table["ema_fast"] < table["ema_slow"])
    opening = table["bar_no"] < OPENING_BARS
    raw = np.select([opening.to_numpy(), up.to_numpy(), down.to_numpy()],
                    [NEUTRAL, UP, DOWN], default=NEUTRAL)
    return pd.Series(raw, index=table.index, dtype=object)


def bar_table(bars: pd.DataFrame) -> pd.DataFrame:
    """``usable_bars`` output plus session, vwap (rule 4), ema_fast/ema_slow
    (rule 5), bar_no (0-based inside its session) and raw (rule 6)."""
    out = bars.copy()
    days = out.index.normalize()
    out["session"] = pd.Series(out.index.date, index=out.index, dtype=object)
    typical = (out["High"] + out["Low"] + out["Close"]) / 3.0
    cum_pv = (typical * out["Volume"]).groupby(days).cumsum()
    cum_v = out["Volume"].groupby(days).cumsum()
    out["vwap"] = (cum_pv / cum_v.where(cum_v > 0)).astype("float64")
    out["ema_fast"] = out["Close"].ewm(span=EMA_FAST, adjust=False).mean()
    out["ema_slow"] = out["Close"].ewm(span=EMA_SLOW, adjust=False).mean()
    out["bar_no"] = out.groupby(days).cumcount().astype("int64")
    out["raw"] = _raw_states(out)
    return out


def _num(value) -> float | None:
    return None if value is None or pd.isna(value) else float(value)


def _bar_close(table: pd.DataFrame, i: int) -> datetime:
    return (table.index[i] + INTERVAL).to_pydatetime()


def _changes(raws: list[str]) -> list[tuple[int, str, str]]:
    """Rule 7 over one session's raw states: (bar position, from, to) each time
    a raw state has held CONFIRM_BARS consecutive bars and differs from the
    confirmed state. The confirmed state starts the session NEUTRAL."""
    confirmed, run_state, run, out = NEUTRAL, None, 0, []
    for i, raw in enumerate(raws):
        run = run + 1 if raw == run_state else 1
        run_state = raw
        if run >= CONFIRM_BARS and raw != confirmed:
            out.append((i, confirmed, raw))
            confirmed = raw
    return out


def _quiet(state: str, reason: str, table: pd.DataFrame | None = None) -> IntradayTrend:
    last = None if table is None or table.empty else _bar_close(table, -1)
    return IntradayTrend(state, None, last, None, None, None, None, reason)


def _is_off_hours(now_et: datetime, session: SessionHours | None) -> bool:
    return session is None or not session.open <= now_et < session.close


def _stale(today: pd.DataFrame, now_et: datetime, session: SessionHours) -> bool:
    """Rule 9. No bar for today is stale only once the opening window has passed."""
    if today.empty:
        return now_et >= session.open + OPENING_BARS * INTERVAL
    return now_et - _bar_close(today, -1) > timedelta(minutes=STALE_MINUTES)


def _confirmed(table: pd.DataFrame, today: pd.DataFrame) -> IntradayTrend:
    changes = _changes(list(today["raw"]))
    state, since = NEUTRAL, None
    if changes:
        i, _, state = changes[-1]
        since = _bar_close(today, i)
    last = table.iloc[-1]
    current = today.iloc[-1] if len(today) else None
    return IntradayTrend(
        state=state, since=since, last_bar_close=_bar_close(table, -1),
        vwap=None if current is None else _num(current["vwap"]),
        ema_fast=float(last["ema_fast"]), ema_slow=float(last["ema_slow"]),
        raw_state=None if current is None else str(current["raw"]), reason=None)


def classify(bars_15m: pd.DataFrame | None, *, now_et: datetime,
             session: SessionHours | None) -> IntradayTrend:
    """The confirmed intraday trend at ``now_et`` (spec § 1). ``None`` bars --
    the live adapter's failure value -- read as stale inside the session."""
    _require_naive(getattr(bars_15m, "index", None), now_et)
    if _is_off_hours(now_et, session):
        return _quiet(OFF_HOURS, REASON_OFF_HOURS)
    table = bar_table(usable_bars(bars_15m, now_et=now_et))
    today = table[table["session"] == session.day]
    if _stale(today, now_et, session):
        return _quiet(UNKNOWN, REASON_STALE, table)
    if len(table) < MIN_HISTORY_BARS:
        return _quiet(UNKNOWN, REASON_SHORT_HISTORY, table)
    return _confirmed(table, today)


def _flip(today: pd.DataFrame, i: int, before: str, after: str) -> Flip:
    row = today.iloc[i]
    return Flip(at=_bar_close(today, i), from_state=before, to_state=after,
                close=float(row["Close"]), vwap=_num(row["vwap"]),
                ema_fast=float(row["ema_fast"]), ema_slow=float(row["ema_slow"]))


def flips(bars_15m: pd.DataFrame, session: SessionHours) -> list[Flip]:
    """Every confirmed change in ``session``, as ``classify`` would have seen
    it at each bar close. Skips a change confirmed under short history or by
    the bar closing at the session close (classify reads UNKNOWN / OFF_HOURS
    there). The clock is the session close: a live caller passes
    ``usable_bars(frame, now_et=now)`` so a still-forming bar never counts."""
    table = bar_table(usable_bars(bars_15m, now_et=session.close))
    today = table[table["session"] == session.day]
    offset = len(table) - len(today)
    out = []
    for i, before, after in _changes(list(today["raw"])):
        if offset + i + 1 < MIN_HISTORY_BARS or _bar_close(today, i) >= session.close:
            continue
        out.append(_flip(today, i, before, after))
    return out
