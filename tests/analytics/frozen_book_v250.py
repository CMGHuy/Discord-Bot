"""v250 V250-4/V250-5: frozen books for the resampling rewrite and the spec § B6 tolerance
(a band edge may move from the old loop's same-seed value by the five-seed spread or
max(0.01 R, 2 % of width), whichever is wider). Deterministic."""
from __future__ import annotations

import datetime as dt
from typing import Callable, Sequence

from swingbot.core.analytics.cancel_replay import Replay
from swingbot.core.analytics.cancel_rows import OTHER, REASONS, CancelRow
from swingbot.core.market.strategy_types import LEGACY_HORIZONS

OLD_LOOP_SEEDS = (1, 2, 3, 4, 5)
_OUTCOMES = ("right", "wrong", "right", "unresolved", "right", "wrong",
             "untriggered_after_cancel")


def _replay(i: int, day: dt.date) -> Replay:
    outcome = _OUTCOMES[i % len(_OUTCOMES)]
    r = {"right": -1.0, "wrong": round(1.2 + (i % 5) * 0.35, 2),
         "unresolved": round((i % 7 - 3) * 0.2, 2)}.get(outcome)
    return Replay(outcome=outcome, r=r, tie=i % 11 == 0, touch_day=day,
                  exit_day=day + dt.timedelta(days=3), until=day + dt.timedelta(days=10),
                  elapsed=True)


def frozen_cancel_rows() -> list[CancelRow]:
    """150 cancel rows, ~45 ISO weeks, cycling every reason/origin/direction/horizon/model."""
    rows, start = [], dt.date(2026, 1, 5)
    for i in range(150):
        day = start + dt.timedelta(days=i * 2 + i % 3)
        rows.append(CancelRow(
            plan_id=f"p{i:03d}", ticker=("AAPL", "MSFT", "NVDA", "SPY")[i % 4],
            strategy=("Fibonacci", "RSI", "Support/Resistance")[i % 3],
            horizon_key=LEGACY_HORIZONS[i % len(LEGACY_HORIZONS)],
            direction="short" if i % 2 == 1 and i % 5 == 0 else "long",
            origin="next_session" if i % 4 == 3 else "regular",
            reason=(REASONS + (OTHER,))[i % 4], raw_reason="x", cancel_day=day,
            entry_model="cancel_fill" if i % 6 == 5 else "trigger", entry_source=None,
            entry=100.0, stop=95.0, tp1=110.0, badge=None, stop_ceiling_pct=None,
            cap_size_pct=None, replay=_replay(i, day),
            excluded="no_bars" if i % 13 == 12 else None))
    return rows


def old_loop_spread(fn: Callable[[int], Sequence[float]],
                    seeds: Sequence[int] = OLD_LOOP_SEEDS) -> list[float]:
    """Per edge, max minus min of ``fn(seed)`` over ``seeds`` (the old loop's noise)."""
    runs = [list(fn(seed)) for seed in seeds]
    return [max(values) - min(values) for values in zip(*runs)]


def allowed_shift(spread: float, width: float) -> float:
    """Spec § B6: the five-seed spread or max(0.01 R, 2 % of the band width), whichever is wider."""
    return max(spread, 0.01, 0.02 * abs(width))


def edge_misses(new: Sequence[float], ref: Sequence[float], spreads: Sequence[float],
                widths: Sequence[float]) -> list[int]:
    return [i for i, (n, r, s, w) in enumerate(zip(new, ref, spreads, widths))
            if abs(n - r) > allowed_shift(s, w) + 1e-9]
