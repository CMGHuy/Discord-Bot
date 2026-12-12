"""Frozen v2 exit parameters, adaptive resolvers, and badge/quality helpers."""
from __future__ import annotations

import logging

from swingbot import config
from swingbot.core.backtesting.registry import Badge, decay_note, get_badge
from swingbot.core.market import bear_regime
from swingbot.core.market.strategy_types import BREAKEVEN_TRIGGER_FRACTION, FIB_LIMIT, TURTLE_SOUP
from .plan_types import TradePlanV2

log = logging.getLogger(__name__)
# Same numbers backtest.py used before the extraction (parity-critical).
STRUCTURE_BUFFER_ATR = 0.25   # cushion beyond swing high/low, in ATR units
SR_VOLUME_STRENGTH_CEILING = 3.0
TRAIL_ATR_MULT = 2.5          # chandelier default; finalized by the Task 30 TRAIN grid
TP1_FRACTION = 0.5            # fixed by spec §5
RUNNER_FLOOR_FRACTION = 2.0 / 3.0   # v39: the runner's stop the instant TP1 fires locks
                                    # in this fraction of the entry->TP1 move (was 0.0,
                                    # i.e. plain breakeven). Spec:
                                    # docs/superpowers/specs/implemented/2026-08-20-v39-runner-floor-protection-design.md
DEFAULT_EXPIRY_BARS = 5

# Per-strategy exit-v2 overrides chosen by the Task 30 TRAIN grid under the
# pre-registered rule "WR>=80 and ExpR>0 and N>=30 and excl<=50%; max ExpR
# wins; else keep defaults" (docs/superpowers/results/2026-07-exit-v2-train-grid.txt).
# Missing key = defaults (trail 2.5, tp2 on). NEVER edit from validation data.
# Support/Resistance's winner (trail=2.5, tp2=levels) equals the defaults;
# EMA Crossover and Elliott Wave had no qualifying config. stop_entry won for
# no breakout-class strategy, so STRATEGY_ENTRY_TYPE stays empty.
# Applies to strategy-source plans only: the confluence pipeline ran its
# one-shot OOS validation (Task 41) with the defaults, so its behavior is
# pinned — build_confluence_plan deliberately does not read this table.
EXIT_V2_PARAMS: dict[str, dict] = {
    "VWAP":           {"trail_atr_mult": 2.5, "tp2": False},  # N=136  WR=83.1 ExpR=+0.216
    "Fibonacci":      {"trail_atr_mult": 3.0, "tp2": False},  # N=279  WR=81.7 ExpR=+0.183
    "RSI":            {"trail_atr_mult": 2.0, "tp2": False},  # N=608  WR=85.2 ExpR=+0.218
    "MACD":           {"trail_atr_mult": 2.0, "tp2": True},   # N=145  WR=83.4 ExpR=+0.090
    "MA Ribbon":      {"trail_atr_mult": 2.5, "tp2": False},  # N=259  WR=81.1 ExpR=+0.186
    "Break & Retest": {"trail_atr_mult": 3.0, "tp2": False},  # N=355  WR=80.3 ExpR=+0.085
    "RSI Divergence": {"trail_atr_mult": 2.0, "tp2": False},  # N=1702 WR=81.0 ExpR=+0.218
    "Volume Profile": {"trail_atr_mult": 3.0, "tp2": False},  # N=73   WR=82.2 ExpR=+0.180
    "Fibonacci Continuation": {"trail_atr_mult": 2.5, "tp2": True},
    # v104 Part B shorts: fixed by spec §3 (not a TRAIN-grid result).
    "Bull Trap":               {"trail_atr_mult": 2.5, "tp2": False},
    "Vol Expansion Breakdown": {"trail_atr_mult": 2.5, "tp2": False},
    "Earnings Gap Drift":      {"trail_atr_mult": 2.5, "tp2": False},
    # v113 Part A: one whole-position target, no runner, fixed by spec §3.
    "Downtrend Overbought Fade": {"trail_atr_mult": 2.5, "tp2": False},
    # v119: one whole-position support target, no runner, fixed by spec.
    "First Bearish Compression Release": {"trail_atr_mult": 2.5, "tp2": False},
    # v131: today's Fibonacci exits, unchanged (spec "The order and the plan").
    FIB_LIMIT: {"trail_atr_mult": 3.0, "tp2": False},
    # v180: one whole-position target, no runner, fixed by spec § 3 (not a TRAIN-grid result).
    TURTLE_SOUP: {"trail_atr_mult": 2.5, "tp2": False},
}

# v113: the shape of a plan whose strategy is traded as resting orders placed at
# alert time -- entry type, how long the entry order lives, how much of the
# position TP1 closes, and the break-even trigger (1.0 = never before TP1,
# because a resting bracket is never edited). A strategy not listed gets
# today's shape (builders.plan_shape_for). Read by the live builder and the
# backtest alike.
# v131: an optional "limit_price" key names a builders.LIMIT_PRICERS entry. With
# it, entry is the pricer's frozen limit price and stop and targets are sized
# from that price (builders.plan_entry_reference, backtest._limit_plan_at);
# without it, nothing about the plan changes.
PLAN_SHAPES: dict[str, dict] = {
    # v113 §3: sell limit at the signal close, good for one bar; one target for
    # the whole position; no break-even move (amendment 3).
    "Downtrend Overbought Fade": {"entry_type": "limit", "expiry_bars": 1,
                                  "tp1_fraction": 1.0, "breakeven_trigger_fraction": 1.0},
    # v119: resting sell-stop one tick below the release low, good for the next
    # session only; one whole-position target; no break-even move.
    "First Bearish Compression Release": {"entry_type": "stop_entry", "expiry_bars": 1,
                                          "tp1_fraction": 1.0, "breakeven_trigger_fraction": 1.0,
                                          "hold_cap_bars": 10},   # hard exit 10 sessions after the fill
    # v131: buy limit inside the retracement zone, live expiry_bars (= the
    # setup's N, entry_filters.DEFAULT_PARAMS) bars after the arming bar;
    # Fibonacci's own TP1 fraction and break-even trigger.
    FIB_LIMIT: {"entry_type": "limit", "expiry_bars": 5, "tp1_fraction": TP1_FRACTION,
                "breakeven_trigger_fraction": BREAKEVEN_TRIGGER_FRACTION,
                "limit_price": "fib_zone"},
    # v180 § 3: market-on-open the next session (exit_sim's next-open fill, V180-5); one
    # whole-position target; no break-even move; hard exit 10 sessions with the fill as
    # session 1 (exit_sim.SESSION_ONE_HOLD_CAP).
    TURTLE_SOUP: {"entry_type": "market", "expiry_bars": 1, "tp1_fraction": 1.0,
                  "breakeven_trigger_fraction": 1.0, "hold_cap_bars": 10},
}


def exit_params_for(strategy: str) -> dict:
    p = EXIT_V2_PARAMS.get(strategy, {})
    return {"trail_atr_mult": p.get("trail_atr_mult", TRAIL_ATR_MULT),
            "tp2": p.get("tp2", True)}


def _journal_entries() -> list:
    """Every journal entry, for the MAE-informed stop lookup (edge E31).
    Split out as a module-level seam so the lookup can be stubbed in tests
    without touching disk, and so the import stays lazy -- plan_engine has
    no business depending on the analytics package at import time."""
    from swingbot.core.analytics.journal import JournalStore
    return JournalStore().entries()


def _resolve_stop_mult(strategy: str) -> float | None:
    """Live-path resolution of E31's MAE-informed stop factor. Returns None
    -- meaning "size exactly as before" -- when the flag is off, when the
    strategy has fewer than stops.MIN_SAMPLE journaled winners, or when
    reading the journal fails at all. Sizing must never depend on an
    analytics file being readable."""
    if not config.DATA_DRIVEN_STOPS_ENABLED:
        return None
    try:
        from swingbot.core.edge.stops import mae_informed_stop_mult
        return mae_informed_stop_mult(_journal_entries(), strategy)
    except Exception as exc:
        log.warning("MAE-informed stop lookup failed for %s: %s -- sizing unchanged",
                    strategy, exc, exc_info=True)
        return None


def _resolve_tp2_r(strategy: str) -> float | None:
    """Live-path resolution of E32's MFE-informed TP2 R-multiple. Same
    flag, same degrade-to-None contract as _resolve_stop_mult."""
    if not config.DATA_DRIVEN_STOPS_ENABLED:
        return None
    try:
        from swingbot.core.edge.stops import mfe_informed_tp2_r
        return mfe_informed_tp2_r(_journal_entries(), strategy)
    except Exception as exc:
        log.warning("MFE-informed TP2 lookup failed for %s: %s -- TP2 unchanged",
                    strategy, exc, exc_info=True)
        return None


def _resolve_time_stop_days(strategy: str) -> int | None:
    """Live-path resolution of E32's time stop. Recorded on the plan for
    E48's recycler; it closes nothing by itself."""
    if not config.DATA_DRIVEN_STOPS_ENABLED:
        return None
    try:
        from swingbot.core.edge.stops import optimal_time_stop_days
        return optimal_time_stop_days(_journal_entries(), strategy)
    except Exception as exc:
        log.warning("Time-stop lookup failed for %s: %s -- not recorded", strategy, exc, exc_info=True)
        return None


def _resolve_stall_exit_day(strategy: str) -> int | None:
    """Live-path resolution of v92 Hypothesis 2's stall-exit day. Deliberately
    its own flag (STALL_EXIT_ENABLED), never DATA_DRIVEN_STOPS_ENABLED --
    see the spec's provenance note. Same degrade-to-None contract as
    _resolve_time_stop_days: off, thin journal, or a read failure all mean
    'do nothing', never an exception reaching plan construction."""
    if not config.STALL_EXIT_ENABLED:
        return None
    try:
        from swingbot.core.edge.stops import optimal_time_stop_days
        return optimal_time_stop_days(_journal_entries(), strategy)
    except Exception as exc:
        log.warning("Stall-exit lookup failed for %s: %s -- not recorded", strategy, exc, exc_info=True)
        return None


def _apply_quality(plan: TradePlanV2, quality_inputs: dict | None) -> None:
    if quality_inputs is None:
        return
    from swingbot.core.planning.quality import score_plan
    # confidence_level rides along in quality_inputs (set by
    # _build_quality_inputs from the live scan's item.conf.level) but is
    # not one of score_plan()'s own kwargs -- pop it before the **spread,
    # a plain dict passthrough would raise TypeError otherwise.
    quality_inputs = dict(quality_inputs)
    plan.confidence_level = quality_inputs.pop("confidence_level", None)
    # v146 I1: the same ride-along, for the same reason -- neither is a
    # score_plan() kwarg.
    plan.confidence_points = quality_inputs.pop("confidence_points", None)
    plan.confidence_unevaluated = quality_inputs.pop("confidence_unevaluated", None)
    # v271 § 3: the frame-close trigger distance rides along too; stored on
    # the plan, never a score_plan() kwarg.
    plan.trigger_distance_bar_pct = quality_inputs.pop("trigger_distance_bar_pct", None)
    q = score_plan(direction=plan.direction, badge_status=plan.badge, **quality_inputs)
    plan.quality_score = q.score
    plan.quality_breakdown = q.breakdown


def stamp_badge(plan: TradePlanV2) -> None:
    """Set badge + badge_stats from the committed validation registry."""
    b = get_badge(plan.source, plan.strategy, plan.horizon_key)
    plan.badge = b.status
    # run_date only -- badge_stats is persisted to plans.json, and a stored
    # decay verdict is wrong the day after it is written. Nothing here branches
    # on staleness: a stale badge and a fresh one with identical numbers build
    # byte-identical plans (tests/admin/test_badge_decay_surface.py).
    plan.badge_stats = {"status": b.status, "n": b.n, "win_rate": b.win_rate,
                        "expectancy_r": b.expectancy_r, "window": b.window,
                        "run_date": b.run_date}


def stamp_cohort(plan: TradePlanV2, regime2_state: str | None) -> None:
    """Stamp the plan with the frozen cohort lookup for its creation bar.

    The caller supplies the regime rather than this function deriving a
    current value.  That preserves causal attribution in historical replay
    and catch-up scans.
    """
    from swingbot.core.backtesting.cohort_registry import get_cohort

    cohort = get_cohort(plan.direction, regime2_state)
    plan.cohort_label = cohort.label
    plan.cohort_stats = {
        "label": cohort.label,
        "regime2_state": regime2_state,
        "n_live": cohort.n_live,
        "n_backtest": cohort.n_backtest,
        "win_rate": cohort.win_rate,
        "expectancy_r": cohort.expectancy_r,
        "window": cohort.window,
        "run_date": cohort.run_date,
    }


def shock_asof(shock_state: str | None) -> dict:
    """v209: the asof fragment carrying the market-shock label. Empty for None,
    so an `off` pass hands stamp_entry_context exactly the pre-v209 dict."""
    return {} if shock_state is None else {"shock_state": shock_state}


#: v239: the asof key carrying the pass's RegimeDay. entry_context() reads only
#: FEATURE_KEYS from the asof, so the object itself never reaches a record.
REGIME_ASOF_KEY = "bear_regime_day"


def regime_asof(day: "bear_regime.RegimeDay | None") -> dict:
    """v239: the asof fragment carrying the bear-regime day. Empty for None, so an
    `off` pass hands stamp_entry_context exactly the pre-v239 dict."""
    return {} if day is None else {REGIME_ASOF_KEY: day}


def stamp_entry_context(plan: TradePlanV2, df, asof: dict | None) -> None:
    from swingbot.core.edge.context import entry_context
    try:
        plan.entry_context = entry_context(df, direction=plan.direction, horizon_key=plan.horizon_key,
                                            stop=plan.stop_loss, target=plan.tp1, asof=asof,
                                            entry=getattr(plan, "trigger_price", None))
    except Exception:
        plan.entry_context = {}
    _merge_shock_state(plan, asof)
    _merge_regime(plan, asof)


def _merge_shock_state(plan: TradePlanV2, asof: dict | None) -> None:
    """v209: shock_state rides beside the feature dict (never in FEATURE_KEYS) and
    survives a feature-build failure; absent, not None, when the pass stamped none."""
    label = (asof or {}).get("shock_state")
    if label is not None:
        plan.entry_context = {**(plan.entry_context or {}), "shock_state": label}


def _merge_regime(plan: TradePlanV2, asof: dict | None) -> None:
    """v239 shadow: the day's state and what the engine WOULD do with a plan of this
    direction. Beside the feature dict like shock_state; absent when no day."""
    day = (asof or {}).get(REGIME_ASOF_KEY)
    if day is None:
        return
    action = bear_regime.shadow_action(day.state, day.stress, day.pullback_trigger, plan.direction)
    plan.entry_context = {**(plan.entry_context or {}), "bear_regime": day.state,
                          "regime_action": action}


def badge_stats_line(badge: Badge) -> str:
    window = badge.window.replace("-01-01..", "-").replace("-12-31", "") or "n/a"
    return (f"OOS {window}: N={badge.n}, WR {badge.win_rate:.1f}%, "
            f"ExpR {badge.expectancy_r:+.3f}{decay_note(badge.decay)}")



