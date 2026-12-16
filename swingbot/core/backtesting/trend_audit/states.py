"""State vocabulary and the 2-bar / 2-session confirmation shared by every
detector adapter. The strings and CONFIRM come from v259's intraday_trend so
the audit can never drift from the live vocabulary."""
from __future__ import annotations

from collections.abc import Sequence

import pandas as pd

from swingbot.core.market import intraday_trend as _it

UP, DOWN, NEUTRAL, UNKNOWN = _it.UP, _it.DOWN, _it.NEUTRAL, _it.UNKNOWN
CONFIRM = _it.CONFIRM_BARS


def confirm(raw: Sequence[str], *, bars: int = CONFIRM, start: str = UNKNOWN,
            unknown_resets: bool = True) -> list[str]:
    """Confirmed state after each raw value (see the module rule above)."""
    confirmed, run_state, run, out = start, None, 0, []
    for value in raw:
        run = run + 1 if value == run_state else 1
        run_state = value
        if value == UNKNOWN and unknown_resets:
            confirmed = UNKNOWN
        elif run >= bars and value != confirmed:
            confirmed = value
        out.append(confirmed)
    return out


def _by_session(series: pd.Series, session: pd.Series, fn) -> pd.Series:
    parts = [fn(group) for _, group in series.groupby(session.to_numpy(), sort=False)]
    if not parts:
        return pd.Series([], index=series.index, dtype=object)
    return pd.concat(parts).reindex(series.index).astype(object)


def confirm_by_session(raw: pd.Series, session: pd.Series, *,
                       bars: int = CONFIRM) -> pd.Series:
    """`confirm` restarted at NEUTRAL at each session's first bar."""
    return _by_session(raw, session, lambda g: pd.Series(
        confirm(list(g), bars=bars, start=NEUTRAL, unknown_resets=False),
        index=g.index, dtype=object))


def state_before(after: pd.Series, session: pd.Series, *,
                 first: str = NEUTRAL) -> pd.Series:
    """The state known at bar t's start: the confirmed state after bar t-1 of
    the same session; a session's first bar reads `first`."""
    return _by_session(after, session, lambda g: g.shift(1, fill_value=first))
