"""Plan v2 builders for strategy and confluence sources."""
from __future__ import annotations

import copy
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from typing import NamedTuple

import numpy as np

from swingbot import config
from swingbot.core.market import atr_band, levels, opex
from swingbot.core.market.strategy_types import (BREAKEVEN_TRIGGER_FRACTION, COMPRESSION_SHORT,
                                                  FIB_LIMIT, HORIZONS, SHORT_STRATEGIES,
                                                  TURTLE_SOUP)
from swingbot.core.risk_limits import (HARD_MAX_PLANNED_LOSS_PCT, capped_planned_loss_pct,
                                       planned_loss_pct)
from .acceptance_levels import stamp_confluence_acceptance, stamp_strategy_acceptance
from .plan_types import PlanStatus, TradePlanV2, record_transition
from . import params as plan_params
from . import reward_floor
from . import gap_reclaim
from .lifecycle import apply_level_lifecycle
from .stop_scope import DROP, stop_ceiling
from .params import (DEFAULT_EXPIRY_BARS, STRUCTURE_BUFFER_ATR, TP1_FRACTION,
                     TRAIL_ATR_MULT)
from .targets import (_safe_atr_value, _tp2_from_r, atr_target_candidates,
                      elliott_target_candidates, fib_target_candidates,
                      fib_continuation_targets,
                      select_structural_target, select_tp2,
                      sr_target_candidates)


def _bounded_stop(entry, stop_loss, is_bull, strategy, direction, horizon_key):
    """Return a compliant stop, capping or dropping by the scope's mode."""
    ceiling_pct, mode = stop_ceiling(strategy, direction, horizon_key)
    max_risk_amount = entry * (ceiling_pct / 100)
    if abs(entry - stop_loss) <= max_risk_amount:
        return stop_loss
    if mode == DROP:
        return None
    return entry - max_risk_amount if is_bull else entry + max_risk_amount


def _atr_plan(entry, atr_val, direction, horizon_key, strategy, stop_mult=None,
             candidate_levels=None, params=None):
    """Default volatility sizing: ATR-multiple stop; target is the nearest
    ATR-ladder candidate (atr_target_candidates) that pays at least
    MIN_RISK_REWARD_RATIO, capped at MAX_RISK_REWARD_RATIO (v31). Returns
    None when nothing clears the floor.
    `stop_mult` (edge E31) is an INJECTED MAE-informed adjustment factor,
    never looked up here. That is deliberate: this function is the shared
    sizing source for both live plans (build_strategy_plan) and the
    backtest (backtest._v1_plan_levels), so a journal read hidden in here
    would silently price 2020 backtest trades off today's live journal.
    Callers that legitimately have a multiplier pass it in; the E33 fold
    harness will pass its own fold-train-derived value.

    Scaling `risk_distance` (rather than the stop price) keeps the stop's
    ATR-multiple exact -- the same distance feeds both the stop and, via
    select_structural_target's own risk argument, the target floor/cap.
    `strategy` selects the stop ceiling (v104 stop_scope); the ladder is identical for all
    eight fallback strategies (kept for call-site signature parity, not
    because a per-strategy R:R table survives here -- that table is
    deleted in Task 14).
    """
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    h = HORIZONS[horizon_key]
    is_bull = direction == "bullish"
    risk_distance = h["atr_stop_multiple"] * atr_val
    if stop_mult is not None:
        risk_distance *= stop_mult
    stop_loss = entry - risk_distance if is_bull else entry + risk_distance
    stop_loss = _bounded_stop(entry, stop_loss, is_bull, strategy, direction, horizon_key)
    if stop_loss is None:
        return None

    take_profit = select_structural_target(
        entry, stop_loss, is_bull, candidate_levels or [],
        params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    if take_profit is None:
        return None
    return stop_loss, take_profit


# --- level lifecycle (P1) ---------------------------------------------------
#
# Deliberately lives HERE, next to the sizing builders, and not in either
# caller. backtest._v1_plan_levels (the frozen v1 backtest instrument) and
# build_strategy_plan are two separate plan paths, and edge-engine-v4's
# DATA_DRIVEN_STOPS_ENABLED scored exactly 0.0000 -- burning its one
# pre-registered validation shot -- because it reached only
# build_strategy_plan while the backtest sized through the v1 path. Under the
# v2 instrument (v137) every replay builds through build_strategy_plan; until
# the v136 cutover anything that touches stop/target must still be shared by
# both or the v1 numbers cannot see it.


@dataclass(frozen=True)
class _BranchInputs:
    """Values shared by one strategy-sizing branch."""

    df: object
    index: int
    strategy: str
    horizon_key: str
    direction: str
    close: float
    atr_val: float
    stop_mult: float | None
    scan_params: object
    level_map: object = None


def strategy_entry_reference(df, index, strategy) -> float:
    """The price a strategy's plan is sized and triggered from. Every strategy
    but the v119 compression short uses the signal close; that one rests a
    sell-stop one valid $0.01 tick below the release bar's low (the screened
    universe is US shares, minimum tick $0.01), so risk, RR and the reward
    floor all measure from that trigger."""
    if strategy != COMPRESSION_SHORT:
        return float(df["Close"].iloc[index])
    low_cents = math.floor(float(df["Low"].iloc[index]) * 100 + 1e-6)
    return round((low_cents - 1) / 100, 2)


def _compression_branch(inputs):
    """v119: stop above the release high, the nearest confirmed lower support."""
    from .short_builders import compression_structure

    params = inputs.scan_params
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    picked = compression_structure(
        inputs.df, inputs.index, trigger=inputs.close, atr_val=inputs.atr_val,
        horizon_key=inputs.horizon_key, level_map=inputs.level_map, scan_params=params)
    if picked is None:
        return None
    return picked[0], picked[1], [picked[1]], None


def _branch_result(result, candidates, applied_stop_mult=None):
    """Attach target candidates to a successful structural sizing result."""
    if result is None:
        return None
    return result[0], result[1], candidates, applied_stop_mult


def _fib_branch(inputs):
    """Size Fibonacci from its trailing swing structure."""
    from swingbot.core.market.entry_filters import fib_level_stop_at

    horizon = HORIZONS[inputs.horizon_key]
    lookback = horizon["fib_lookback"]
    swing_high = float(inputs.df["High"].rolling(lookback).max().iloc[inputs.index])
    swing_low = float(inputs.df["Low"].rolling(lookback).min().iloc[inputs.index])
    if not (np.isfinite(swing_high) and np.isfinite(swing_low)):
        return None
    candidates = fib_target_candidates(inputs.df, inputs.index, horizon, inputs.close)
    result = _fibonacci_plan(
        inputs.close, inputs.atr_val, swing_high, swing_low, inputs.direction,
        inputs.horizon_key, candidate_levels=candidates, params=inputs.scan_params,
        level_stop=fib_level_stop_at(
            inputs.df, inputs.index, inputs.horizon_key, inputs.direction,
        ),
    )
    return _branch_result(result, candidates)


def _sr_branch(inputs):
    """Size Support/Resistance from its volume-qualified shelf."""
    horizon = HORIZONS[inputs.horizon_key]
    volume_average = inputs.df["Volume"].rolling(20).mean()
    volume_ratio = float((inputs.df["Volume"] / volume_average).iloc[inputs.index])
    candidates = sr_target_candidates(
        inputs.df, inputs.index, horizon, inputs.close, volume_ratio,
    )
    result = _sr_plan(
        inputs.close, volume_ratio, inputs.direction, inputs.horizon_key,
        candidate_levels=candidates, params=inputs.scan_params,
    )
    return _branch_result(result, candidates)


def _elliott_branch(inputs):
    """Size an Elliott Wave plan only when its wave-two structure is known."""
    from swingbot.core.market.indicators import elliott_wave3_entries

    horizon = HORIZONS[inputs.horizon_key]
    _, _, entry_levels = elliott_wave3_entries(inputs.df, horizon["max_risk_pct"])
    if not entry_levels or inputs.index not in entry_levels:
        return None
    candidates = elliott_target_candidates(entry_levels[inputs.index], inputs.direction)
    result = _elliott_plan(
        inputs.close, inputs.atr_val, entry_levels[inputs.index]["wave2"],
        inputs.direction, inputs.horizon_key, candidate_levels=candidates,
        params=inputs.scan_params,
    )
    return _branch_result(result, candidates)


def _fib_continuation_branch(inputs):
    """Size an enabled Fibonacci Continuation from its signal-bar structure."""
    from swingbot.core.market.entry_filters import fib_continuation_at

    structure = fib_continuation_at(
        inputs.df, inputs.index, inputs.horizon_key, inputs.direction,
    )
    if structure is None:
        return None
    candidates = fib_continuation_targets(
        structure["level"], structure["impulse"], structure["retrace"], inputs.direction,
    )
    result = _fib_continuation_plan(
        inputs.close, structure, inputs.direction, inputs.horizon_key, candidates,
        params=inputs.scan_params,
    )
    return _branch_result(result, candidates)


def _fib_limit_plan(entry, atr_val, swing_low, direction, horizon_key, candidate_levels,
                    params=None):
    """v131: (stop, tp1) priced from the limit `entry`. Stop = swing_low -
    STRUCTURE_BUFFER_ATR x ATR14 through _bounded_stop under FIB_LIMIT's own
    ceiling (capped at 2% below the limit out of STRUCTURAL_STOP_SCOPE, dropped
    inside it); TP1 = select_structural_target over the Fibonacci candidates,
    R measured from the limit. None when bearish, dropped, or no candidate
    reaches the floor -- no order is placed."""
    if direction != "bullish":
        return None
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    stop_loss = _bounded_stop(entry, swing_low - STRUCTURE_BUFFER_ATR * atr_val, True,
                              FIB_LIMIT, direction, horizon_key)
    if stop_loss is None:
        return None
    take_profit = select_structural_target(
        entry, stop_loss, True, candidate_levels,
        params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    return None if take_profit is None else (stop_loss, take_profit)


def _fib_limit_branch(inputs):
    """Size a v131 Fibonacci Limit order from its frozen swing low; inputs.close
    is the limit price (plan_entry_reference)."""
    from swingbot.core.market.entry_filters import fib_limit_anchors

    horizon = HORIZONS[inputs.horizon_key]
    window = inputs.df.iloc[max(0, inputs.index + 1 - horizon["fib_lookback"]):inputs.index + 1]
    swing_low = float(fib_limit_anchors(window, inputs.horizon_key)["swing_low"].iloc[-1])
    if not np.isfinite(swing_low):
        return None
    candidates = fib_target_candidates(inputs.df, inputs.index, horizon, inputs.close)
    result = _fib_limit_plan(inputs.close, inputs.atr_val, swing_low, inputs.direction,
                             inputs.horizon_key, candidates, params=inputs.scan_params)
    return _branch_result(result, candidates)


def _atr_branch(inputs):
    """Size all non-structural strategies from the ATR target ladder."""
    applied_stop_mult = (
        inputs.stop_mult if inputs.stop_mult is not None
        else plan_params._resolve_stop_mult(inputs.strategy)
    )
    opex_stop_mult = opex.stop_mult()
    if opex_stop_mult != 1.0:
        applied_stop_mult = (applied_stop_mult or 1.0) * opex_stop_mult
    candidates = atr_target_candidates(inputs.close, inputs.atr_val, inputs.direction)
    result = _atr_plan(
        inputs.close, inputs.atr_val, inputs.direction, inputs.horizon_key,
        inputs.strategy, stop_mult=applied_stop_mult, candidate_levels=candidates,
        params=inputs.scan_params,
    )
    return _branch_result(result, candidates, applied_stop_mult)


def _short_branch(inputs):
    """v104 Part B shorts: planning/short_builders.py."""
    from .short_builders import plan_short

    picked = plan_short(inputs.df, inputs.index, inputs.strategy, inputs.horizon_key,
                        inputs.direction, entry=inputs.close, atr_val=inputs.atr_val,
                        scan_params=inputs.scan_params)
    if picked is None:
        return None
    return _branch_result(picked[:2], picked[2])


def _turtle_soup_branch(inputs):
    """v180: planning/turtle_soup_plan.py (imported lazily: it imports _bounded_stop from here)."""
    from .turtle_soup_plan import turtle_soup_branch

    return turtle_soup_branch(inputs)


_STRUCTURAL_BRANCHES = {
    "Fibonacci": _fib_branch,
    "Support/Resistance": _sr_branch,
    "Elliott Wave": _elliott_branch,
    "Fibonacci Continuation": _fib_continuation_branch,
}
_STRUCTURAL_BRANCHES.update({name: _short_branch for name in SHORT_STRATEGIES})
_STRUCTURAL_BRANCHES[COMPRESSION_SHORT] = _compression_branch
_STRUCTURAL_BRANCHES[FIB_LIMIT] = _fib_limit_branch
_STRUCTURAL_BRANCHES[TURTLE_SOUP] = _turtle_soup_branch


# --- v131: resting-limit pricing (PLAN_SHAPES' optional "limit_price") ------
#
# A strategy whose PLAN_SHAPES entry names a registered pricer is traded as a
# resting limit order priced at its alert bar: entry is the pricer's price, and
# stop and targets are sized from it by the strategy's own branch. A strategy
# without the key resolves to None everywhere below and builds exactly the
# plan it always built (tests/backtesting/test_v131_witness.py).


@dataclass(frozen=True)
class LimitPricer:
    """`price` and `cancel_level` are (df, index, horizon_key, direction) ->
    float | None, frozen at bar `index` from bars <= index only. A None price
    means no order. `strict_fill`: the limit fills only on a strict
    trade-through, never on an exact touch."""
    price: Callable
    cancel_level: Callable
    strict_fill: bool = True


def _fib_zone_price(df, index, horizon_key, direction):
    from swingbot.core.market.entry_filters import fib_limit_price_at
    return fib_limit_price_at(df, index, horizon_key, direction)


def _fib_zone_cancel(df, index, horizon_key, direction):
    from swingbot.core.market.entry_filters import fib_limit_cancel_at
    return fib_limit_cancel_at(df, index, horizon_key, direction)


LIMIT_PRICERS: dict[str, LimitPricer] = {
    # v131 Fibonacci Limit: swing_high - L x leg, cancelled above the swing high.
    "fib_zone": LimitPricer(price=_fib_zone_price, cancel_level=_fib_zone_cancel),
}


def limit_pricer_for(strategy: str) -> LimitPricer | None:
    """The strategy's registered pricer, or None when its shape names none. A
    name with no registered pricer is a configuration error and raises."""
    name = plan_shape_for(strategy).get("limit_price")
    return None if name is None else LIMIT_PRICERS[name]


def plan_entry_reference(df, index, strategy, horizon_key, direction) -> float | None:
    """The price a strategy plan is sized and triggered from: the registered
    limit price for a resting-limit strategy (None = no order at this bar),
    otherwise strategy_entry_reference, unchanged."""
    pricer = limit_pricer_for(strategy)
    if pricer is None:
        return strategy_entry_reference(df, index, strategy)
    price = pricer.price(df, index, horizon_key, direction)
    return None if price is None else float(price)


def limit_order_fields(df, index, strategy, horizon_key, direction) -> dict:
    """TradePlanV2 keyword overrides for a resting-limit strategy: the frozen
    cancel level and the strict-fill flag. Empty for every other strategy,
    so the plan keeps its dataclass defaults."""
    pricer = limit_pricer_for(strategy)
    if pricer is None:
        return {}
    level = pricer.cancel_level(df, index, horizon_key, direction)
    return {"limit_cancel_level": None if level is None else float(level),
            "limit_strict_fill": pricer.strict_fill}


def size_strategy_plan(df, index, strategy, horizon_key, direction, entry, atr_val):
    """(stop, tp1, candidates) from the strategy's own sizing branch, priced
    from `entry`, or None. backtest._limit_plan_at sizes resting-limit plans
    through this, the same branch build_strategy_plan dispatches to."""
    branch = _STRUCTURAL_BRANCHES.get(strategy, _atr_branch)
    picked = branch(_BranchInputs(df, index, strategy, horizon_key, direction, entry,
                                  atr_val, None, None))
    return None if picked is None else picked[:3]


def _geometry_ok(close, stop, tp1, strategy, horizon_key) -> bool:
    """A plan needs a real stop distance and (v113 §1) must clear its horizon's
    strategy-plan reward floor -- the same check backtest._v1_plan_levels runs."""
    return abs(close - stop) > 0 and reward_floor.clears(close, tp1, strategy, horizon_key)


# Strategies whose stop and target are exact structure the level-lifecycle adjuster's
# re-selection may not move: the v119 compression short and the v180 Turtle Soup.
_LIFECYCLE_EXEMPT = frozenset({COMPRESSION_SHORT, TURTLE_SOUP})


def _lifecycle_pair(df, index, entry, stop, tp1, atr_val, direction, strategy,
                    horizon_key, level_map, candidates):
    """(stop, tp1) after the level lifecycle. _LIFECYCLE_EXEMPT strategies keep their own
    structural stop and in-band target unchanged."""
    if strategy in _LIFECYCLE_EXEMPT:
        return stop, tp1
    stop, tp1, _meta = apply_level_lifecycle(
        df, index, entry=entry, stop=stop, tp1=tp1, atr_val=atr_val,
        direction=direction, strategy=strategy, horizon_key=horizon_key,
        level_map=level_map, candidate_levels=candidates)
    return stop, tp1


def _settle_market_entry(plan: TradePlanV2, df, index: int, created_at: str) -> None:
    """A market plan's entry state. v192: with MARKET_ENTRY_NEXT_OPEN on (Turtle Soup
    waits for its 09:30 auction under 23x5 without a reclaim level, v267) the plan stays PENDING, waiting for
    the next open, with a_t and X stamped from bars through ``index``; otherwise it
    is filled at build, exactly as before. Stop-entry and limit plans pass through."""
    if plan.entry_type != "market":
        return
    if gap_reclaim.auction_entry_applies(plan):
        gap_reclaim.stamp_auction_open(plan)        # v267: the 09:30 auction
        return
    if gap_reclaim.next_open_applies(plan):
        gap_reclaim.stamp_next_open(plan, df, index)
        return
    record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at=created_at)


def build_strategy_plan(df, index, *, ticker, strategy, horizon_key,
                        direction, level_map=None, quality_inputs=None,
                        stop_mult=None, tp2_r=None,
                        time_stop_days=None, scan_params=None) -> TradePlanV2 | None:
    """THE constructor for strategy-source plans. Returns None when the
    strategy has no valid structure at this bar (same conditions as the
    backtest reference).

    `stop_mult` (edge E31), `tp2_r` and `time_stop_days` (edge E32): the
    MAE/MFE-derived overrides. Left None, each is resolved from the live
    journal iff config.DATA_DRIVEN_STOPS_ENABLED -- so the flag-off path
    is bit-identical to before and never opens the journal at all."""
    from swingbot.core.market.indicators import atr as atr_indicator
    close = plan_entry_reference(df, index, strategy, horizon_key, direction)
    if close is None:
        return None                     # v131: a resting-limit strategy with no order here
    atr_series = atr_indicator(df, 14)
    atr_val = _safe_atr_value(close, float(atr_series.iloc[index]))
    branch = _STRUCTURAL_BRANCHES.get(strategy, _atr_branch)
    picked = branch(_BranchInputs(
        df, index, strategy, horizon_key, direction, close, atr_val, stop_mult,
        scan_params, level_map,
    ))
    if picked is None:
        return None
    stop, tp1, candidates, applied_stop_mult = picked

    # P1: the same adjuster backtest._v1_plan_levels calls, with the level_map
    # this path already has (so it costs no extra level build here).
    # meta is intentionally unused for now: surfacing which level drove the
    # plan means a TradePlanV2 field, which is a persisted-schema change and a
    # separate piece of work from wiring the adjuster in.
    stop, tp1 = _lifecycle_pair(
        df, index, close, stop, tp1, atr_val, direction, strategy, horizon_key,
        level_map, candidates)

    if not _geometry_ok(close, stop, tp1, strategy, horizon_key):
        return None

    shape = plan_shape_for(strategy)
    entry_type = shape["entry_type"]
    created_at = df.index[index].date().isoformat()
    exit_params = plan_params.exit_params_for(strategy)
    tp2 = None
    applied_tp2_r = None
    if exit_params["tp2"]:
        if level_map is not None:
            supports, resistances = level_map
            levels_above = [lv.price for lv in resistances]
            levels_below = [lv.price for lv in supports]
            tp2 = select_tp2(levels_above, levels_below, direction, close, tp1)
        # MFE-informed TP2 (edge E32): re-price the runner target at the
        # R-multiple this strategy's winners actually reached, when that
        # produces a valid TP2. Deliberately does NOT switch TP2 on for a
        # strategy whose exit params have none -- that on/off table is a
        # frozen TRAIN-grid result, and forcing it would be a different
        # exit model than E33 is set up to judge.
        resolved_tp2_r = tp2_r if tp2_r is not None else plan_params._resolve_tp2_r(strategy)
        if resolved_tp2_r is not None:
            candidate = _tp2_from_r(close, stop, tp1, direction, resolved_tp2_r)
            if candidate is not None:
                tp2, applied_tp2_r = candidate, resolved_tp2_r
    plan = TradePlanV2(
        plan_id=str(uuid.uuid4()), ticker=ticker, created_at=created_at,
        source="strategy", strategy=strategy, horizon_key=horizon_key,
        direction=direction, entry_type=entry_type, trigger_price=close,
        entry_price=close if entry_type == "market" else None,
        expiry_bars=shape["expiry_bars"], stop_loss=stop, tp1=tp1,
        tp1_fraction=shape["tp1_fraction"], tp2=tp2,
        breakeven_trigger_fraction=shape["breakeven_trigger_fraction"],
        trail_atr_mult=exit_params["trail_atr_mult"],
        quality_score=0, quality_breakdown=[],
        badge="WEAK", badge_stats={}, status=PlanStatus.PENDING,
        hold_cap_bars=shape.get("hold_cap_bars"),
        **limit_order_fields(df, index, strategy, horizon_key, direction),
    )
    _settle_market_entry(plan, df, index, created_at)
    plan_params.stamp_badge(plan)
    plan_params._apply_quality(plan, quality_inputs)
    plan.stop_mult_applied = applied_stop_mult
    plan.tp2_r_applied = applied_tp2_r
    plan.time_stop_days = (time_stop_days if time_stop_days is not None
                           else plan_params._resolve_time_stop_days(strategy))
    plan.stall_exit_day = plan_params._resolve_stall_exit_day(strategy)
    stamp_strategy_acceptance(plan, df, index)
    return plan


# ---------------------------------------------------------------------------
# Confluence-source plans — built from a levels.build_scenarios() Scenario
# rather than a per-bar strategy signal.
# ---------------------------------------------------------------------------

CONFLUENCE_BREAKOUT_LOOKBACK = 20  # same fixed window levels.py's own Donchian candidate uses


def scenario_is_breakout(scenario, df) -> bool:
    """
    True when hitting the scenario's own target requires price to make a
    new local extreme -- i.e. the target sits beyond the recent N-bar
    trading range (the same 20-bar Donchian-style window levels.py already
    sources a candidate level from; see collect_candidate_levels), rather
    than just completing a move inside a range that already contains it.
    Breakout-direction scenarios get a stop-entry trigger instead of an
    immediate market fill (see build_confluence_plan).

    The lookback excludes the in-progress last bar (`.shift(1)`), matching
    collect_candidate_levels's own Donchian computation.
    """
    is_bull = scenario.direction == "bullish"
    if is_bull:
        recent_extreme = df["High"].rolling(CONFLUENCE_BREAKOUT_LOOKBACK).max().shift(1).iloc[-1]
        if not np.isfinite(recent_extreme):
            return False
        return scenario.take_profit > float(recent_extreme)
    recent_extreme = df["Low"].rolling(CONFLUENCE_BREAKOUT_LOOKBACK).min().shift(1).iloc[-1]
    if not np.isfinite(recent_extreme):
        return False
    return scenario.take_profit < float(recent_extreme)


def primary_strategy_for(scenario) -> str:
    """Real strategy attribution for a confluence scenario: the highest-
    priority confirming method behind its target (falling back to the stop's
    methods, then the legacy literal). Delegates the ranking to
    chart_geometry._pick_primary_source -- ONE priority list for charts,
    trade rows, and plan attribution. Imported lazily (matplotlib chain)."""
    from swingbot.core.charts.chart_geometry import _pick_primary_source
    sources = list(getattr(scenario, "target_sources", []) or []) \
        + list(getattr(scenario, "stop_sources", []) or [])
    return _pick_primary_source(sources) or "S/R Confluence"


# v115: the clamp lands this far inside the hard cap, so a stop-entry fill a
# little past the trigger (plan_manager._step_pending checks the FILL price
# against the cap with no tolerance) still passes the risk_cap guard.
CLAMP_HEADROOM_PCT = 0.25


def _clamp_stop_to_hard_cap(entry: float, stop_loss: float, is_bull: bool) -> float:
    """v115: a confluence stop further than HARD_MAX_PLANNED_LOSS_PCT from the
    trigger moves to HARD_MAX_PLANNED_LOSS_PCT - CLAMP_HEADROOM_PCT from it
    (entry -/+ entry * 1.75 / 100), so the setup is issued instead of being
    rejected by attach_plan_v2's risk_cap safety net, with headroom for a fill
    slightly past the trigger. Gated by CLAMP_STOP_TO_HARD_CAP (default on). A
    stop within the cap, a missing stop, a stop on the wrong side of the entry
    or an invalid entry is returned unchanged."""
    if not config.CLAMP_STOP_TO_HARD_CAP or stop_loss is None:
        return stop_loss
    if entry is None or entry <= 0 or (stop_loss >= entry if is_bull else stop_loss <= entry):
        return stop_loss
    if planned_loss_pct(entry, stop_loss) <= HARD_MAX_PLANNED_LOSS_PCT:
        return stop_loss
    offset = entry * (HARD_MAX_PLANNED_LOSS_PCT - CLAMP_HEADROOM_PCT) / 100.0
    return entry - offset if is_bull else entry + offset


# v139: float tolerance on the two ceiling boundaries (entry_filters' 1e-9), so
# d exactly at c - CLAMP_HEADROOM_PCT is arm S and d exactly at c is kept by arm D.
STOP_GEOMETRY_TOL = 1e-9


def clamped_distance(entry, level, is_bull) -> float | None:
    """v139: the structural distance d (planned-loss %) of a stop that
    _clamp_stop_to_hard_cap moves -- on the stop side of a valid entry and
    beyond HARD_MAX_PLANNED_LOSS_PCT -- else None. It ignores
    CLAMP_STOP_TO_HARD_CAP: the arms key on geometry, and only their
    fallback (today's plan) reads the flag."""
    if level is None or entry is None or entry <= 0:
        return None
    if (level >= entry) if is_bull else (level <= entry):
        return None
    d = planned_loss_pct(entry, level)
    return d if d > HARD_MAX_PLANNED_LOSS_PCT else None


def _arm_s_stop(entry, level, is_bull, d, candidates, params):
    """(level, c) when arm S keeps the structural stop, else None: the knob is
    off, d is past c - CLAMP_HEADROOM_PCT, or no candidate clears the
    reward:risk band at the structural risk (the rollback)."""
    c = params.confluence_structural_stop_pct
    if c <= 0 or d > c - CLAMP_HEADROOM_PCT + STOP_GEOMETRY_TOL:
        return None
    tp1 = select_structural_target(entry, level, is_bull, candidates,
                                   params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    return None if tp1 is None else (float(level), float(c))


def confluence_stop_geometry(entry, level, is_bull, candidates, params):
    """v139: (stop_loss, stop_ceiling_pct) for a confluence plan, or None to
    issue no plan (arm D).

    With both knobs at 0 this is exactly (_clamp_stop_to_hard_cap(...), None).
    Only a clamped plan (clamped_distance is not None) is ever changed:
    arm S (CONFLUENCE_STRUCTURAL_STOP_PCT = c > 0) keeps the level when
    d <= c - CLAMP_HEADROOM_PCT and a candidate clears the reward:risk band at
    that risk, storing c as the plan's ceiling; otherwise the plan is today's.
    Arm D (CONFLUENCE_STOP_DROP_PCT = c > 0) then drops what is beyond c.
    Arm S applies first when both are set."""
    today = _clamp_stop_to_hard_cap(entry, level, is_bull)
    d = clamped_distance(entry, level, is_bull)
    if d is None:
        return today, None
    structural = _arm_s_stop(entry, level, is_bull, d, candidates, params)
    if structural is not None:
        return structural
    drop = params.confluence_stop_drop_pct
    if drop > 0 and d > drop + STOP_GEOMETRY_TOL:
        return None
    return today, None


# v212 confluence limit entry (spec § The rule 1-5). A clamped confluence
# market plan (clamped_distance is not None) rests a limit f of the way from
# the price to the level, its stop LIMIT_STOP_BUFFER beyond the level, for
# LIMIT_EXPIRY_BARS bars. Shared by live (build_confluence_plan, V212-3) and
# the replay module (V212-11).
LIMIT_STOP_BUFFER = 0.0025
LIMIT_EXPIRY_BARS = 3
LIMIT_DROP_REASONS = ("limit_scope", "limit_stop_beyond_cap", "limit_rr_fail")


class LimitGeometry(NamedTuple):
    limit: float
    stop_loss: float
    level_distance_pct: float


def _round_toward_entry(price: float, entry: float, is_bull: bool) -> float:
    """v212: round on the entry's tick toward entry -- longs ceil, shorts
    floor. Nine decimals first, as atr_band.round_away_from_entry."""
    tick = Decimal(str(atr_band.tick_size(entry)))
    exact = Decimal(repr(round(float(price), 9)))
    steps = (exact / tick).to_integral_value(rounding=ROUND_CEILING if is_bull else ROUND_FLOOR)
    return float(steps * tick)


def _limit_stop(level: float, limit: float, is_bull: bool) -> float:
    """v212: the stop LIMIT_STOP_BUFFER beyond the level, rounded away from
    the limit."""
    factor = (1.0 - LIMIT_STOP_BUFFER) if is_bull else (1.0 + LIMIT_STOP_BUFFER)
    return atr_band.round_away_from_entry(float(level) * factor, limit, is_bull)


def _limit_reward_ok(limit, stop, tp1, is_bull, min_rr) -> bool:
    """v212: tp1 lies beyond the limit on the reward side and clears min_rr
    against the limit's risk."""
    if tp1 is None:
        return False
    reward = (tp1 - limit) if is_bull else (limit - tp1)
    if reward <= 0:
        return False
    return reward / abs(limit - stop) >= min_rr - STOP_GEOMETRY_TOL


def _limit_degenerate(entry, limit, stop, is_bull) -> bool:
    """v212: True unless stop < limit < entry (short: entry < limit < stop)."""
    return not (stop < limit < entry) if is_bull else not (entry < limit < stop)


def confluence_limit_geometry(entry: float, level: float | None, is_bull: bool,
                              tp1: float | None, f: float,
                              min_rr: float) -> LimitGeometry | str | None:
    """v212 (spec § The rule): the limit geometry of a confluence plan.

    None = out of scope, today's plan (f <= 0, or the level is not on the
    stop side strictly beyond HARD_MAX_PLANNED_LOSS_PCT of entry); a str =
    one of LIMIT_DROP_REASONS (degenerate rounded geometry, stop past the
    hard cap from the limit, tp1 failing min_rr from the limit); else the
    LimitGeometry. MIN_STOP_DISTANCE_PCT is deliberately not consulted
    (spec rule 3). Shared by live (V212-3) and replay (V212-11)."""
    if f <= 0:
        return None
    d = clamped_distance(entry, level, is_bull)
    if d is None:
        return None
    limit = _round_toward_entry(entry - f * (entry - level), entry, is_bull)
    stop = _limit_stop(level, limit, is_bull)
    if _limit_degenerate(entry, limit, stop, is_bull):
        return "limit_scope"
    if planned_loss_pct(limit, stop) > HARD_MAX_PLANNED_LOSS_PCT + STOP_GEOMETRY_TOL:
        return "limit_stop_beyond_cap"
    if not _limit_reward_ok(limit, stop, tp1, is_bull, min_rr):
        return "limit_rr_fail"
    return LimitGeometry(limit, stop, d)


def to_limit_plan(plan: TradePlanV2, geom: LimitGeometry, f: float) -> TradePlanV2:
    """v212 (spec § The rule): a deep copy of `plan` resting as a limit at
    geom; `plan` is never mutated. Status and history reset to a fresh
    PENDING plan so the replay module (V212-11) can derive an arm from a
    settled knob-0 reference plan; acceptance_level (the pre-clamp level)
    is kept. Shared by live (V212-3) and replay (V212-11)."""
    out = copy.deepcopy(plan)
    out.entry_type = "limit"
    out.trigger_price = geom.limit
    out.entry_price = None
    out.stop_loss = geom.stop_loss
    out.status = PlanStatus.PENDING
    out.status_history = []
    out.working_stop = None
    out.expiry_bars = LIMIT_EXPIRY_BARS
    out.limit_cancel_level = plan.tp1
    out.limit_strict_fill = True
    out.limit_entry_f = f
    out.stop_ceiling_pct = None
    out.reclaim_atr = None
    out.reclaim_level = None
    out.reclaim_session = None
    out.waits_next_open = None
    return out


def apply_confluence_limit(plan: TradePlanV2, level: float | None, f: float,
                           min_rr: float) -> TradePlanV2 | str:
    """v212 (spec § The rule): `plan` itself when out of scope (f <= 0, not a
    confluence market plan, or confluence_limit_geometry says None), the drop
    reason string, or the converted limit plan (to_limit_plan). Shared by
    live (build_confluence_plan, V212-3) and replay (V212-11)."""
    if f <= 0 or plan.source != "confluence" or plan.entry_type != "market":
        return plan
    geom = confluence_limit_geometry(plan.trigger_price, level, plan.direction == "bullish",
                                     plan.tp1, f, min_rr)
    if geom is None:
        return plan
    if isinstance(geom, str):
        return geom
    return to_limit_plan(plan, geom, f)


# Today's percent band as arm K reads it: the v115 clamp target.
TODAY_BAND_FLOOR_PCT = HARD_MAX_PLANNED_LOSS_PCT - CLAMP_HEADROOM_PCT


class PlanGeometry(NamedTuple):
    stop_loss: float | None
    stop_ceiling_pct: float | None
    moved_by: str | None
    tp1: float | None
    reason: str | None


def confluence_atr_band_stop(entry, level, is_bull, atr_pct, params) -> tuple[float, float, str] | None:
    """The band stop, its stored ceiling with fill headroom, and move reason."""
    band = atr_band.band_stop(entry, level, is_bull, atr_pct, params.confluence_atr_stop_floor)
    if band is None:
        return None
    return band.stop, band.distance_pct + CLAMP_HEADROOM_PCT, band.moved_by


def arm_k_today_stop(entry, level, is_bull) -> float:
    """The level within today's 1.75-2% band, or the v115 clamp target."""
    d = planned_loss_pct(entry, level)
    if TODAY_BAND_FLOOR_PCT - STOP_GEOMETRY_TOL <= d <= HARD_MAX_PLANNED_LOSS_PCT + STOP_GEOMETRY_TOL:
        return float(level)
    offset = entry * TODAY_BAND_FLOOR_PCT / 100.0
    return entry - offset if is_bull else entry + offset


def _arm_k_tp1(entry, level, is_bull, stop, candidates, params):
    lo_rr, hi_rr = params.min_risk_reward_ratio, params.max_risk_reward_ratio
    today = select_structural_target(entry, arm_k_today_stop(entry, level, is_bull), is_bull,
                                     candidates, lo_rr, hi_rr)
    if today is None:
        return None, atr_band.REASON_NO_TARGET
    rr = abs(today - entry) / abs(entry - stop)
    if rr + STOP_GEOMETRY_TOL < lo_rr:
        return None, atr_band.REASON_RR_DROP
    return today, None


def _band_tp1(entry, level, is_bull, stop, candidates, params):
    """TP1 and rejection reason: arm K keeps; arm R re-chooses."""
    if params.confluence_atr_target_mode == "keep":
        return _arm_k_tp1(entry, level, is_bull, stop, candidates, params)
    tp1 = select_structural_target(entry, stop, is_bull, candidates,
                                   params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    return tp1, (None if tp1 is not None else atr_band.REASON_NO_TARGET)


def _plan_geometry(scenario, candidates, params) -> PlanGeometry | None:
    """Band stop and TP1 from the supplied ATR; otherwise today's geometry.

    None means v139 arm D dropped the plan. A band rejection is carried as
    a reason alongside its geometry so issuance and census share one rule.
    """
    entry, level = scenario.entry, scenario.stop_loss
    is_bull = scenario.direction == "bullish"
    band = confluence_atr_band_stop(entry, level, is_bull,
                                    getattr(scenario, "atr14_pct", None), params)
    if band is not None:
        stop, ceiling, moved_by = band
        tp1, reason = _band_tp1(entry, level, is_bull, stop, candidates, params)
        return PlanGeometry(stop, ceiling, moved_by, tp1, reason)
    geometry = confluence_stop_geometry(entry, level, is_bull, candidates, params)
    if geometry is None:
        return None
    stop, ceiling = geometry
    tp1 = select_structural_target(entry, stop, is_bull, candidates,
                                   params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    return PlanGeometry(stop, ceiling, None, tp1, None)


def _confluence_candidates(scenario, level_map) -> list:
    """TP candidates for a confluence plan: the unified level map's when one is
    supplied, else the scenario's own real target (or nothing)."""
    if level_map is not None:
        return levels.target_candidates(*level_map, scenario.direction)
    return [scenario.take_profit] if scenario.take_profit is not None else []


def band_no_plan_reason(scenario, level_map=None, params=None) -> str | None:
    """Name a band rejection using the same geometry as the plan builder."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    geometry = _plan_geometry(scenario, _confluence_candidates(scenario, level_map), params)
    return geometry.reason if geometry is not None else None


def confluence_stop_dropped(scenario, level_map=None, params=None) -> bool:
    """v139: True when build_confluence_plan returns None because arm D drops
    the scenario (its structural stop is beyond CONFLUENCE_STOP_DROP_PCT and
    arm S did not keep it). Same inputs, same geometry call as the builder, so
    analyze.attach_plan_v2 can name the reason without a second rule."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    candidates = _confluence_candidates(scenario, level_map)
    return confluence_stop_geometry(scenario.entry, scenario.stop_loss,
                                    scenario.direction == "bullish", candidates, params) is None


def confluence_limit_dropped(scenario, df, level_map=None, params=None) -> str | None:
    """v212: the LIMIT_DROP_REASONS token build_confluence_plan returned None
    for, else None. Same inputs and geometry as the builder, so
    analyze.attach_plan_v2 names the reason without a second rule."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    f = getattr(params, "confluence_limit_entry_f", 0.0)
    if f <= 0 or scenario_is_breakout(scenario, df):
        return None
    geometry = _plan_geometry(scenario, _confluence_candidates(scenario, level_map), params)
    if geometry is None or geometry.tp1 is None:
        return None
    reason = confluence_limit_geometry(scenario.entry, scenario.stop_loss,
                                       scenario.direction == "bullish", geometry.tp1, f,
                                       params.min_risk_reward_ratio)
    return reason if isinstance(reason, str) else None


def _confluence_tp2(scenario, level_map, entry: float, tp1: float, is_bull: bool) -> float | None:
    """TP2 of a confluence plan: select_tp2 over the level map when one is
    supplied, else the scenario's own target when it lies beyond tp1."""
    if level_map is not None:
        supports, resistances = level_map
        resistances_prices = [float(lv.price) for lv in resistances]
        supports_prices = [float(lv.price) for lv in supports]
        tp2 = select_tp2(resistances_prices, supports_prices, scenario.direction, entry, tp1)
    else:
        tp2 = None
        if scenario.take_profit is not None:
            beyond_tp1 = scenario.take_profit > tp1 if is_bull else scenario.take_profit < tp1
            if beyond_tp1:
                tp2 = scenario.take_profit
    return tp2


def build_confluence_plan(scenario, df, *, ticker, horizon_key,
                          primary_strategy, level_map=None,
                          quality_inputs=None, params=None,
                          regime2_state=None) -> TradePlanV2 | None:
    """THE constructor for confluence-source plans (a levels.build_scenarios
    Scenario). TP1 is a real structural level -- select_structural_target
    picks the nearest candidate that pays at least MIN_RISK_REWARD_RATIO,
    capped at MAX_RISK_REWARD_RATIO (v31). Returns None when nothing
    qualifies: there is deliberately no fallback to a fixed fraction of
    risk, since that arithmetic is exactly the bug this plan fixes.
    `primary_strategy` is the real per-scenario attribution (see
    primary_strategy_for). `level_map` is an optional (supports, resistances)
    pair from levels.build_level_map -- when absent, the only honest
    candidate is the scenario's own real target. v115: a stop beyond the 2% hard
    cap is first clamped to 1.75% (_clamp_stop_to_hard_cap), so tp1/tp2 and the plan
    use the clamped risk.
    v139: the stop comes from confluence_stop_geometry -- the clamp with both
    knobs at 0; arm S keeps a structural stop up to
    CONFLUENCE_STRUCTURAL_STOP_PCT (tp1/tp2 against that risk, the ceiling
    stored as stop_ceiling_pct); arm D returns None beyond
    CONFLUENCE_STOP_DROP_PCT. v191: _plan_geometry uses the ATR band when the
    floor is on and the scenario carries atr14_pct, else v139's geometry.
    v212: with CONFLUENCE_LIMIT_ENTRY_F above 0 a clamped market plan becomes a
    resting limit (apply_confluence_limit), or None when the limit is dropped."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    entry = scenario.entry
    is_bull = scenario.direction == "bullish"
    level = scenario.stop_loss   # v129: the pre-clamp level the trade leans on
    candidates = _confluence_candidates(scenario, level_map)
    geometry = _plan_geometry(scenario, candidates, params)
    if geometry is None or geometry.tp1 is None:
        return None              # v139 arm D, no target, or a v191 band reason
    stop_loss, stop_ceiling_pct, tp1 = geometry.stop_loss, geometry.stop_ceiling_pct, geometry.tp1
    tp2 = _confluence_tp2(scenario, level_map, entry, tp1, is_bull)

    entry_type = "stop_entry" if scenario_is_breakout(scenario, df) else "market"
    created_at = df.index[-1].date().isoformat()

    plan = TradePlanV2(
        plan_id=str(uuid.uuid4()), ticker=ticker, created_at=created_at,
        source="confluence", strategy=primary_strategy, horizon_key=horizon_key,
        direction=scenario.direction, entry_type=entry_type, trigger_price=entry,
        entry_price=entry if entry_type == "market" else None,
        expiry_bars=DEFAULT_EXPIRY_BARS, stop_loss=stop_loss, tp1=tp1,
        tp1_fraction=TP1_FRACTION, tp2=tp2,
        breakeven_trigger_fraction=BREAKEVEN_TRIGGER_FRACTION,
        trail_atr_mult=TRAIL_ATR_MULT, quality_score=0, quality_breakdown=[],
        badge="WEAK", badge_stats={}, status=PlanStatus.PENDING,
        stop_ceiling_pct=stop_ceiling_pct,
        stop_moved_by=geometry.moved_by,
    )
    plan = apply_confluence_limit(plan, level, getattr(params, "confluence_limit_entry_f", 0.0),
                                  params.min_risk_reward_ratio)
    if isinstance(plan, str):
        return None          # v212 drop; confluence_limit_dropped names the reason
    _settle_market_entry(plan, df, len(df) - 1, created_at)
    plan_params.stamp_badge(plan)
    plan_params.stamp_cohort(plan, regime2_state)
    plan_params._apply_quality(plan, quality_inputs)
    # Last, after targets, badge, cohort and quality were set from today's
    # stop: v129 never changes entries or targets (spec § Out of scope).
    stamp_confluence_acceptance(plan, df, level)
    return plan


# Strategy-source plans enter at the signal close ("market") — this is the
# entry the round-1 validation measured. Task 30's TRAIN grid may flip
# breakout-class strategies to stop_entry iff it clears the acceptance gates.
STRATEGY_ENTRY_TYPE: dict[str, str] = {}

# Rendered verbatim by embeds for plans whose source failed the 80% OOS bar.
WEAK_CAUTION_TEXT = (
    "⚠️ WEAK: this setup did not reach 80% win rate out-of-sample "
    "(WR {win_rate:.1f}%, N={n}). Treat with extra care — reduced size, "
    "manual confirmation recommended."
)


def entry_type_for(strategy: str, source: str) -> str:
    if source == "confluence":
        return "stop_entry"
    return STRATEGY_ENTRY_TYPE.get(strategy, "market")


def plan_shape_for(strategy: str) -> dict:
    """Entry type, entry-order life, TP1 fraction and break-even trigger for a
    strategy-source plan, plus the optional v131 "limit_price" pricer name.
    build_strategy_plan and backtest._bt_plan both read this, so the two
    cannot diverge. Unlisted strategies get today's shape."""
    shape = {"entry_type": entry_type_for(strategy, "strategy"),
             "expiry_bars": DEFAULT_EXPIRY_BARS, "tp1_fraction": TP1_FRACTION,
             "breakeven_trigger_fraction": BREAKEVEN_TRIGGER_FRACTION}
    shape.update(plan_params.PLAN_SHAPES.get(strategy, {}))
    return shape


def _level_stop_or_none(entry, level_stop, is_bull, horizon):
    """Return an eligible v103 level stop, or None without capping it."""
    if not np.isfinite(level_stop):
        return None
    if (level_stop >= entry) if is_bull else (level_stop <= entry):
        return None
    cap = capped_planned_loss_pct(horizon["max_risk_pct"])
    if planned_loss_pct(entry, level_stop) > cap + 1e-9:
        return None
    return float(level_stop)


def _fib_continuation_plan(entry, structure, direction, horizon_key, candidate_levels,
                           params=None):
    """Size v103 continuation with its structure stop, or reject the plan."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    is_bull = direction == "bullish"
    stop_loss = _level_stop_or_none(
        entry, structure["stop"], is_bull, HORIZONS[horizon_key],
    )
    if stop_loss is None:
        return None
    take_profit = select_structural_target(
        entry, stop_loss, is_bull, candidate_levels,
        params.min_risk_reward_ratio, params.max_risk_reward_ratio,
    )
    if take_profit is None:
        return None
    return stop_loss, take_profit


def _fibonacci_plan(entry, atr_val, swing_high, swing_low, direction, horizon_key,
                    candidate_levels=None, params=None, level_stop=None):
    """Size Fibonacci from its swing or an eligible v103 level stop.

    A supplied level stop is used verbatim or rejects the plan. The legacy
    swing stop remains risk-capped for the default-off path.
    """
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    h = HORIZONS[horizon_key]
    is_bull = direction == "bullish"
    if level_stop is not None:
        stop_loss = _level_stop_or_none(entry, level_stop, is_bull, h)
        if stop_loss is None:
            return None
    else:
        buffer = STRUCTURE_BUFFER_ATR * atr_val
        stop_loss = _bounded_stop(
            entry, swing_low - buffer if is_bull else swing_high + buffer,
            is_bull, "Fibonacci", direction, horizon_key)
        if stop_loss is None:
            return None

    take_profit = select_structural_target(
        entry, stop_loss, is_bull, candidate_levels or [],
        params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    if take_profit is None:
        return None
    return stop_loss, take_profit

def _sr_plan(entry, volume_ratio, direction, horizon_key, candidate_levels=None, params=None):
    """Fixed-percent stop, risk-capped. Target is the nearest real S/R
    candidate (sr_target_candidates) that pays at least MIN_RISK_REWARD_RATIO,
    capped at MAX_RISK_REWARD_RATIO (v31). Returns None when no candidate
    clears the floor."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    h = HORIZONS[horizon_key]
    is_bull = direction == "bullish"
    # min(sr_stop_pct, ceiling) is exactly capped_planned_loss_pct out of scope
    # (ceiling 2.0), and sr_stop_pct itself in scope (sr_stop_pct == max_risk_pct
    # in every horizon, so it never needs dropping).
    stop_pct = min(float(h["sr_stop_pct"]), stop_ceiling(
        "Support/Resistance", direction, horizon_key)[0])
    stop_loss = entry * (1 - stop_pct / 100) if is_bull else entry * (1 + stop_pct / 100)

    take_profit = select_structural_target(
        entry, stop_loss, is_bull, candidate_levels or [],
        params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    if take_profit is None:
        return None
    return stop_loss, take_profit



def _elliott_plan(entry, atr_val, wave2, direction, horizon_key, candidate_levels=None, params=None):
    """Stop beyond wave-2 (buffered, risk-capped). Target is the nearest
    real wave-3 projection (elliott_target_candidates) that pays at least
    MIN_RISK_REWARD_RATIO, capped at MAX_RISK_REWARD_RATIO (v31). Returns
    None when no candidate clears the floor."""
    if params is None:
        from swingbot.scan_params import ScanParams
        params = ScanParams.from_config()
    is_bull = direction == "bullish"
    buffer = STRUCTURE_BUFFER_ATR * atr_val
    stop_loss = _bounded_stop(
        entry, wave2 - buffer if is_bull else wave2 + buffer,
        is_bull, "Elliott Wave", direction, horizon_key)
    if stop_loss is None:
        return None

    take_profit = select_structural_target(
        entry, stop_loss, is_bull, candidate_levels or [],
        params.min_risk_reward_ratio, params.max_risk_reward_ratio)
    if take_profit is None:
        return None
    return stop_loss, take_profit
