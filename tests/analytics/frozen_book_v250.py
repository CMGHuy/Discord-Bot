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


_BOOK_R = (2.0, 1.5, 0.5, 0.0, -0.3, -1.0, -1.0, -1.0, 1.0, -0.5, 3.0, -1.0)


def _closed(index: int, day: dt.date, r: float) -> dict:
    return {"id": f"f{index}", "ticker": "AAPL", "direction": "bullish",
            "entry": 100.0, "stop_loss": 95.0, "exit_price": 100.0 + 5.0 * r,
            "status": "win" if r > 0 else ("loss" if r < 0 else "closed"),
            "closed_at": f"{day.isoformat()}T15:00:00+00:00",
            "plan_id": f"p{index}", "shares": 10.0, "horizon_key": "4w", "ledger": "main"}


def frozen_closed_book(book_r: tuple[float, ...] = _BOOK_R) -> list[dict]:
    """300 closed trades on 225 weekdays from Mon 2025-06-02 (45 ISO weeks): one trade a
    weekday, two on every third, R cycling through ``book_r``. Every trade has a plan_id,
    so variance_band pools "v2"."""
    out, day, weekday = [], dt.date(2025, 6, 2), 0
    while len(out) < 300:
        if day.weekday() < 5:
            for k in range(1 + (weekday % 3 == 0)):
                out.append(_closed(len(out), day, book_r[(weekday * 7 + k * 7) % len(book_r)]))
            weekday += 1
        day += dt.timedelta(days=1)
    return out
