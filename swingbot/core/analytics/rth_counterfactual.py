"""v267 spec § 6: the RTH counterfactual arm of every plan issued under v267.

Each plan is replayed on completed RTH daily bars under today's model end to
end -- ``exit_sim_v2.simulate_exit_v2`` with the net v2 instrument (market
fills at Open[t+1] with their gap cancel, limit and stop entries, breakeven,
chandelier, giveback, time exit), frictions booked once inside
``exit_sim_v2._booked``. No fill rule is copied here.

The walk can outlive the live plan, so a row is written only once the walk
has terminated (one more completed bar could not change it) and is never
rewritten: ``run_pending`` skips plans already in the repository and
``write_once`` refuses a second row.

NO-LOOKAHEAD: ``completed_frame(df, now)`` runs before anything reads the
frame; the forming bar never decides a row.
"""
from __future__ import annotations

import copy
import logging
from datetime import datetime, timezone

import pandas as pd

from swingbot.core.backtesting.instrument.contract import resolve
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.strategy_types import HORIZONS
from swingbot.core.planning import exit_sim_v2
from swingbot.core.planning.exit_sim import ExitResult, _hold_cap_bars
from swingbot.core.planning.params import DEFAULT_EXPIRY_BARS
from swingbot.core.planning.plan_types import PlanStatus

log = logging.getLogger(__name__)

REPLAY_VERSION = "v267-1"
INSTRUMENT = resolve("v2")
_NO_FILL = ("not_triggered",)
_TIMEOUTS = ("timeout",)


def _fresh(plan):
    """A PENDING copy for the replay, as reconcile/records.rehydrate resets one:
    working_stop, legs_realized, status_history, runner_high_close,
    be_armed_session, runner_floor_session cleared; entry_price None unless a
    market plan that does not wait for the open. Returns (copy, scale_out)."""
    fresh = copy.deepcopy(plan)
    fresh.working_stop = None
    fresh.legs_realized = []
    fresh.status_history = []
    fresh.status = PlanStatus.PENDING
    fresh.runner_high_close = None
    fresh.be_armed_session = None
    fresh.runner_floor_session = None
    if fresh.entry_type != "market" or getattr(fresh, "waits_next_open", None) is True:
        fresh.entry_price = None
    return fresh, fresh.tp1_fraction < 1.0


def signal_index(df, plan) -> int | None:
    """Position of the bar dated ``plan.created_at[:10]``; None when absent or empty."""
    if df is None or len(df) == 0:
        return None
    days = pd.DatetimeIndex(df.index).normalize()
    hits = (days == pd.Timestamp(str(plan.created_at)[:10])).nonzero()[0]
    return int(hits[0]) if len(hits) else None


def replay(plan, df) -> ExitResult:
    """``simulate_exit_v2`` on a fresh PENDING copy; the passed plan is never mutated."""
    index = signal_index(df, plan)
    if index is None:
        raise ValueError(f"plan {plan.plan_id}: no signal bar {str(plan.created_at)[:10]}")
    fresh, scale_out = _fresh(plan)
    return exit_sim_v2.simulate_exit_v2(df, index, fresh, INSTRUMENT, scale_out=scale_out)


def _filled(result: ExitResult) -> bool:
    return result.entry_index is not None and result.outcome not in _NO_FILL + ("no_trade",)


def _window(plan) -> int:
    if plan.entry_type == "market":
        return 1
    return int(plan.expiry_bars if plan.expiry_bars is not None else DEFAULT_EXPIRY_BARS)


def cf_terminated(result: ExitResult, n_bars: int, signal_index: int, plan) -> bool:
    """Whether one more completed bar could still change this replay."""
    last = n_bars - 1
    if result.outcome == "no_trade":
        return True
    if not _filled(result):
        return last >= signal_index + _window(plan)
    timed_out = result.outcome in _TIMEOUTS or result.runner_outcome == "runner_timeout"
    if not timed_out:
        return True
    cap = _hold_cap_bars(plan, HORIZONS[plan.horizon_key]["max_holding_days"])
    return result.entry_index + cap <= last


def _doc(result: ExitResult, index: int, frame) -> dict:
    return {
        "signal_index": index,
        "entry_index": result.entry_index,
        "exit_index": result.exit_index,
        "entry_price": result.entry_price,
        "runner_outcome": result.runner_outcome,
        "cancel_reason": result.cancel_reason,
        "legs": [dict(leg) for leg in result.legs],
        "last_bar": pd.Timestamp(frame.index[-1]).date().isoformat(),
    }


def cf_row(plan, df, now: datetime) -> dict | None:
    """The repository row once the replay's walk has terminated, else None.
    Reads ``completed_frame(df, now)`` only."""
    if now.tzinfo is None:
        raise ValueError("cf_row needs a tz-aware clock")
    # Lazy: strategy_pass pulls in discord via alert_embeds; the snapshot job
    # must import with discord unimportable (test_no_notification_guard).
    from swingbot.core.scanning.strategy_pass import completed_frame
    frame = completed_frame(df, now)
    index = signal_index(frame, plan)
    if index is None:
        return None
    result = replay(plan, frame)
    if not cf_terminated(result, len(frame), index, plan):
        return None
    filled = _filled(result)
    return {
        "plan_id": plan.plan_id,
        "rth_cf_filled": filled,
        "rth_cf_outcome": result.outcome,
        "rth_cf_net_r": float(result.r_total) if filled else 0.0,
        "terminated_at": now.astimezone(timezone.utc),
        "replay_version": REPLAY_VERSION,
        "doc": _doc(result, index, frame),
    }


def _default_frame(ticker: str):
    from swingbot.core.marketdata import data
    return data.get_daily_data(ticker)


def _default_store():
    from swingbot.core.planning.plan_store import PlanStore
    return PlanStore()


def _default_repo():
    from swingbot.core.db.repositories.plan_rth_cf import plan_rth_cf_repo
    return plan_rth_cf_repo()


def _write_plan(plan, df, now, repo) -> int:
    try:
        row = cf_row(plan, df, now)
    except Exception as exc:
        swallowed(log, "ops.rth_cf_plan", exc, "rth counterfactual: plan %s failed: %s",
                  plan.plan_id, exc, level=logging.WARNING)
        return 0
    return int(row is not None and repo.write_once(row) is True)


def _run_ticker(ticker: str, plans: list, now: datetime, frame_fn, repo) -> int:
    try:
        df = frame_fn(ticker)
    except Exception as exc:
        swallowed(log, "ops.rth_cf_frame", exc, "rth counterfactual: no frame for %s: %s",
                  ticker, exc, level=logging.WARNING)
        return 0
    return sum(_write_plan(plan, df, now, repo) for plan in plans)


def run_pending(now: datetime, *, frame_fn=None, store=None, repo=None) -> int:
    """Replay every v267 plan without a row; write the terminated walks once."""
    frame_fn = frame_fn or _default_frame
    store = store if store is not None else _default_store()
    repo = repo if repo is not None else _default_repo()
    done = repo.plan_ids()
    by_ticker: dict[str, list] = {}
    for plan in store.all():
        if getattr(plan, "ext_eligible", None) is not None and plan.plan_id not in done:
            by_ticker.setdefault(plan.ticker, []).append(plan)
    return sum(_run_ticker(ticker, plans, now, frame_fn, repo)
               for ticker, plans in sorted(by_ticker.items()))
