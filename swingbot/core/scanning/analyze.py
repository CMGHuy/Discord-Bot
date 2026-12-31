"""Pure analysis-phase helpers for scanning.

This module only reads frames fetched during the preceding crawl phase.
The named `trade_log` import is intentional: it is a process-wide singleton
(`.singletons`) that analysis consumes for trade state and monitoring --
imported from `.singletons` rather than from `.engine`, which re-exports
this very module and would otherwise close a circular import.
"""
import logging
import math
import os
from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Any, NamedTuple

if TYPE_CHECKING:
    from .scan_run import ScanProgress

from dataclasses import dataclass, field

from swingbot import config
from swingbot.core.edge import correlation as corr_mod
from swingbot.core.edge import factors as rs_factors
from swingbot.core.edge import gates as gates_mod
from swingbot.core.edge import heat as heat_mod
from swingbot.core.edge import regime2
from swingbot.core.infra.jsonio import read_json
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import atr_band, earnings_calendar, levels, trendlines
from swingbot.core.market import frame_memo
from swingbot.core.market.mtf import adjacent_aligned, macro_aligned
from swingbot.core.market.chart_patterns import dead_cat_bounce, params_from_config
from swingbot.core.market.strategy import HORIZONS, MIN_BARS
from swingbot.core.marketdata import freshness_dates, universe
from swingbot.core.planning.account import load_account_config
from swingbot.core.planning.plan_engine import build_confluence_plan, primary_strategy_for
from swingbot.core.planning.quality import atr_percentile as _atr_percentile
from swingbot.core.planning.params import regime_asof, shock_asof, stamp_entry_context
from swingbot.core.planning.gap_sizing import size_for_plan, stamp_gap_sizing
from swingbot.core.planning import gap_reclaim
from swingbot.core.scanning.risk_notice import stamp_risk_notice
from swingbot.core.planning.builders import (band_no_plan_reason, confluence_limit_dropped,
                                             confluence_stop_dropped)
from swingbot.core.planning.stop_scope import band_sizing_verdict, plan_stop_ceiling, risk_sizing_ok
from swingbot.core.risk_limits import planned_loss_pct
from swingbot.core.market.indicators import atr
from swingbot.core.market.session import now_et

from . import runstate, short_funnel
from .short_reference import align_completed
from .confidence import score_confidence
from .embeds import _build_requirement_checks
from .regime import get_htf_bias
from .singletons import trade_log
from . import risk_features
from . import structure as analysis_structure


log = logging.getLogger(__name__)


def veto_bullish_for(df) -> bool:
    """Should bullish scenarios be blocked for this frame? (v68)

    A named function rather than an inline expression, for two reasons: the
    test above can monkeypatch the detector through it, and the short-circuit
    when the flag is off is visible in one place rather than implied.

    Never raises. A detector fault degrades to "no veto" -- the pattern check
    is an accelerator, and losing a whole ticker's scan to a malformed frame
    would be a far worse failure than missing one block.
    """
    if not getattr(config, "DEAD_CAT_BOUNCE_VETO", False):
        return False
    try:
        return bool(dead_cat_bounce(df, params_from_config())["detected"])
    except Exception as exc:
        swallowed(log, "scan.veto_bullish_for", exc, "dead-cat-bounce check failed; not vetoing",
                  level=logging.DEBUG, exc_info=True)
        return False


@dataclass
class ScanItem:
    result: object
    plan: object
    conf: object
    requirements: list = field(default_factory=list)
    target_confluence: tuple = None   # (count, family_names) from levels.count_confirming_strategies
    stop_confluence: tuple = None
    combined_from: list = field(default_factory=list)
    htf_info: dict = None             # from get_htf_bias() -- None when HTF check is off or inconclusive
    previous_confirmed: str = None    # state's confirmed value before this scan confirmed the item
    htf_bias: str | None = None       # "bullish"/"bearish" from the same get_htf_bias() call, always stored (not just on counter-trend like htf_info) so attach_plan_v2/_build_quality_inputs can reuse it instead of recomputing
    plan_v2: object = None            # TradePlanV2 | None
    plan_v2_rejected: str | None = None  # e.g. "no_qualifying_target" (v31 Task 6) -- distinguishes a real "no trade here" from a builder exception
    plan_v2_rejected_plan: dict | None = None     # v147: plan_to_dict of a risk_cap-rejected plan, for gate_rejections
    plan_v2_rejected_margin: float | None = None  # v147: planned loss % past plan_stop_ceiling (risk_cap only)
    level_map: tuple = None           # (supports, resistances); staged in _scan_one for attach_plan_v2, called later in _sync_run_scan once confirmation is decided (Task E20 fix)
    rs_percentile: float | None = None  # percentile (0-100) of relative return vs the scanned universe; None when the RS benchmark fetch fails (Task E25)
    sector_rs_percentile: float | None = None  # percentile (0-100) of this ticker's sector ETF vs SPY; None when the sector is unknown or its ETF frame wasn't fetched this scan (v34 Task 5)
    rs_combined: float | None = None  # rs_score(rs_percentile, sector_rs_percentile) -- 70/30 ticker/sector blend; falls back to rs_percentile alone when sector_rs_percentile is unavailable (v34 Task 5)
    breadth: float | None = None      # % of scanned universe above its own 50-EMA at scan time; None on a too-small universe (Task E28)
    intraday: bool | None = None      # 1h close vs today's VWAP on this plan's side; None = no reading = neutral, never blocks (Task E29)
    # v81: the paper-trade decision mirrored by the order ticket.
    paper_logged: bool = False
    not_logged_reason: str | None = None
    candidate_context: dict | None = None   # V118-5: source/mode/reference of the extra-lane candidate; None = base lane
    # v171 D5: what the pre-post rebuild needs to re-run this item's scenario
    # build at a re-quoted price from the same frame (analyze.rescenario).
    trendline_candidates: object = None   # the scan's per-ticker trendline levels
    scan_price: float | None = None       # current_price this item was built at
    hard_filters: dict | None = None      # the scan's hard-filter snapshot
    prefix_results: dict | None = None    # v245: the prefix-cache values this item was built from

    @property
    def all_requirements_met(self) -> bool:
        """True if every requirement was checked and passed. True (not False) when there's nothing to check,
        so older/lightweight ScanItems built without requirements don't get treated as failing by default."""
        return all(r.passed for r in self.requirements) if self.requirements else True


def _decision_for(item: ScanItem, already_open: bool) -> tuple[bool, str | None]:
    if already_open:
        return False, "already open"
    unmet = [f"{requirement.label}: {requirement.detail}"
             for requirement in item.requirements if not requirement.passed]
    if unmet:
        return False, "unmet: " + "; ".join(unmet)
    return True, None


def paper_trade_decision(item: ScanItem, already_open: bool) -> tuple[bool, str | None]:
    """Whether this item is logged, and the ticket's explanation when not."""
    allowed, reason = _decision_for(item, already_open)
    if not allowed:
        log.debug("gate: %s (%s) not logged -- %s", getattr(item.result, "ticker", "?"),
                  getattr(item.result, "horizon_key", "?"), reason)
    return allowed, reason


def _plan_snapshot(plan) -> dict | None:
    """v147: plan_to_dict for the gate-rejection record (None without a plan); a failure costs
    the snapshot only."""
    if plan is None:
        return None
    try:
        from swingbot.core.planning.plan_types import plan_to_dict
        return plan_to_dict(plan)
    except Exception as exc:   # noqa: BLE001 -- measurement only, never the rejection itself
        swallowed(log, "scan.plan_snapshot", exc, "gate: plan snapshot failed",
                  level=logging.DEBUG, exc_info=True)
        return None


def _reject_plan(item, reason: str, ticker: str, horizon_key: str, *, plan=None,
                 margin: float | None = None) -> None:
    """Record why no v2 plan was attached; say so at DEBUG (per symbol, per scan).

    v147: also stamp the rejected plan (when one was built) and its margin past
    the gate, which the v147 gate-rejection recorder stores. Both are reset
    on every rejection, so no stale stamp survives."""
    item.plan_v2_rejected = reason
    item.plan_v2_rejected_plan = _plan_snapshot(plan)
    item.plan_v2_rejected_margin = margin
    log.debug("gate: %s (%s) plan rejected -- %s", ticker, horizon_key, reason)


# Points-per-component ceiling for the decision chart's quality box (E66),
# read off each component_* function's own max return in quality.py --
# quality_breakdown itself only carries (name, points) pairs, no max, so
# this is derived once here rather than plumbed through score_plan's
# return type just for a display bar. "gap" is a penalty-only row (always
# <= 0) and deliberately excluded: the bar math assumes 0 <= points <= max.
_QUALITY_COMPONENT_MAX = {
    "regime": 15, "htf": 15, "confluence": 20, "volume": 10,
    "atr_percentile": 10, "trigger_distance": 10, "badge": 20,
    "rs": 10, "breadth": 5, "candle": 5,
}


def build_decision_context(item: "ScanItem", dfs: dict, spy_df) -> dict:
    """Assembles every swingbot.core.charts.decision_chart context key this
    scan pass can honestly supply. Each block is independently try/excepted
    to an absent key -- render_decision_chart's panels already degrade to a
    placeholder on a missing key, so a bad reading here must never be able
    to cost the alert itself (Task E67)."""
    ctx: dict = {}
    plan = getattr(item, "plan_v2", None) or getattr(item, "plan", None)
    ticker = getattr(getattr(item, "result", None), "ticker", None) or getattr(item, "ticker", None)
    df = dfs.get(ticker) if ticker else None

    try:
        pivots = [p for p in (plan.stop_loss, plan.trigger_price, plan.tp1) if p]
        ctx["weekly"] = {"df": rs_factors.weekly_frame(df), "pivots": pivots}
    except Exception as exc:
        swallowed(log, "scan.decision_context.weekly", exc, level=logging.DEBUG)

    try:
        # Cap at 3 overlay lines -- v35 Task 2 added 52-week extreme anchors
        # to avwap_anchors, so an uncapped chart can now draw up to 7 lines
        # instead of the pre-v35 3 this cap originally held it to.
        #
        # avwap_anchors() returns anchors sorted ASCENDING by bar index, and
        # the 52-week extremes draw from a 252-bar window vs. 120 for swing
        # pivots -- so slicing [:3] (oldest-first) systematically favours
        # the 52-week anchors and can crowd out the volume spike and every
        # swing pivot, none of which was the intent of the original cap.
        # [-3:] keeps the most recent 3 events instead, which is the more
        # useful default for a chart meant to show current structure.
        ctx["avwaps"] = [{"series": rs_factors.anchored_vwap(df, idx),
                          "anchor_label": label}
                         for idx, label in rs_factors.avwap_anchors(df)[-3:]]
    except Exception as exc:
        swallowed(log, "scan.decision_context.avwaps", exc, level=logging.DEBUG)

    try:
        rel = (df["Close"].pct_change(rs_factors.RS_WINDOW)
               - spy_df["Close"].pct_change(rs_factors.RS_WINDOW)).dropna()
        ctx["rs"] = {"rel_series": rel, "percentile": getattr(item, "rs_percentile", None)}
    except Exception as exc:
        swallowed(log, "scan.decision_context.rs", exc, level=logging.DEBUG)

    try:
        ctx["regimes"] = regime2.regime_series(spy_df)
    except Exception as exc:
        swallowed(log, "scan.decision_context.regimes", exc, level=logging.DEBUG)

    try:
        gstats = gates_mod.gap_stats(df)
        entry_px = plan.trigger_price or plan.entry_price
        stop_distance_pct = abs(entry_px - plan.stop_loss) / entry_px * 100.0
        fragile = not gates_mod.stop_beyond_gap_noise(stop_distance_pct, gstats["p90_gap_pct"])
        ctx["gap"] = {"p90_gap_pct": gstats["p90_gap_pct"], "gap_fragile": fragile}
    except Exception as exc:
        swallowed(log, "scan.decision_context.gap", exc, level=logging.DEBUG)

    try:
        # E39's fold-trade cache -- doesn't exist yet for any strategy as of
        # this task, so this is a real (documented) no-op until that lands,
        # not a fabricated reading. read_json's own default handles the
        # missing-file case without raising.
        fold_path = os.path.join(config.DATA_DIR, "fold_trades", f"{plan.strategy}.json")
        outcomes = read_json(fold_path, {}).get("outcomes")
        if outcomes:
            ctx["outcomes"] = outcomes
    except Exception as exc:
        swallowed(log, "scan.decision_context.outcomes", exc, level=logging.DEBUG)

    # ev_cone (E32 per-day MFE/MAE trajectory percentiles) has no producer
    # anywhere in this codebase -- E32 only ever shipped single-value
    # percentiles (mae_informed_stop_mult, mfe_informed_tp2_r), never a
    # day-by-day path distribution. Left absent rather than fabricated.

    try:
        account_cfg = load_account_config()
        balance = account_cfg.get("balance", 0.0)
        candidate_risk_pct = account_cfg.get("risk_pct", 1.0)
        open_trades = trade_log.get_trades(status="open", limit=None)
        heat_before = heat_mod.open_heat(open_trades, balance)
        cap = getattr(config, "PORTFOLIO_HEAT_CAP_PCT", 6.0)
        sizing = size_for_plan(plan, account_cfg=account_cfg)
        cluster_note = None
        if ticker:
            cluster_exp = corr_mod.cluster_exposure(open_trades, ticker, dfs, balance)
            if cluster_exp["cluster"]:
                cluster_note = (f"corr {cluster_exp['max_corr']:.2f} with "
                                f"{', '.join(cluster_exp['cluster'])}")
        ctx["sizing"] = {
            "risk_pct": sizing["risk_pct"] if sizing else candidate_risk_pct,
            "risk_source": "config",  # live sizing chain (kelly/vol_target/throttle) not yet wired to this call site
            "shares": sizing["shares"] if sizing else 0,
            "heat_before": heat_before,
            "heat_after": heat_before + candidate_risk_pct,
            "cap": cap,
            "cluster_note": cluster_note,
        }
    except Exception as exc:
        swallowed(log, "scan.decision_context.sizing", exc, level=logging.DEBUG)

    try:
        components = [(name, pts, _QUALITY_COMPONENT_MAX[name])
                      for name, pts in getattr(plan, "quality_breakdown", [])
                      if name in _QUALITY_COMPONENT_MAX]
        ctx["quality"] = {
            "score": plan.quality_score,
            "components": components,
            "follow_score": None,   # no follow-score producer in this codebase yet
            "badge": plan.badge,
            "badge_stats": _format_badge_stats(getattr(plan, "badge_stats", None)),
            "advisor": None,        # no advisory-annotation producer in this codebase
        }
    except Exception as exc:
        swallowed(log, "scan.decision_context.quality", exc, level=logging.DEBUG)

    return ctx

def _price_or_close(price: float | None, df) -> float:
    """v271 § 3: `price` when it is a usable quote (not None, finite, > 0),
    else the frame's last close."""
    if price is not None and math.isfinite(price) and price > 0:
        return float(price)
    return float(df["Close"].iloc[-1])


def _build_quality_inputs(item, scenario, df, horizon_key, *, regime=None,
                          rs_percentile=None, breadth=None, price=None) -> dict:
    """Real inputs for quality.score_plan (Task E37 wiring fix). Before this,
    attach_plan_v2 called build_confluence_plan with no quality_inputs at
    all, so _apply_quality's `if quality_inputs is None: return` made every
    live v2 plan permanently quality_score=0 -- scoring never ran, not
    "scored low". direction/badge_status are NOT included here: plan_
    engine._apply_quality supplies those itself from the plan it just built
    (plan.direction/plan.badge), so putting them in this dict too raises a
    duplicate-keyword TypeError.

    confluence_count/trigger_distance_pct are always real numbers (their
    quality.py components do `int(count)`/`<= 0.5` with no None-guard) --
    everything else degrades to None-safe component defaults on missing data.

    candle_quality and gap_fragile are deliberately left out, not
    fabricated: candle_quality needs a specific touch-bar+level the scan
    loop doesn't track per plan, and gap_fragile has no wired gate anywhere
    in this codebase yet (config.py's own comment confirms
    edge.gates.in_earnings_blackout is defined but never called). Revisit
    both as their own task rather than inventing a value here.

    v271 § 3: trigger_distance_pct is measured at the price the plan is built
    at (`price`, via _price_or_close; None or unusable keeps the frame close,
    as on the replay lane). trigger_distance_bar_pct is always the distance
    from the frame's last close; it rides along to _apply_quality, which
    stores it on the plan so the switch stays measurable (v271 Results). The
    two are equal when `price` is None."""
    close = float(df["Close"].iloc[-1])
    at = _price_or_close(price, df)
    volume_ratio = None
    if len(df) >= 20:
        avg_vol = df["Volume"].rolling(20).mean().iloc[-1]
        if avg_vol:
            volume_ratio = float(df["Volume"].iloc[-1] / avg_vol)
    target_confluence = getattr(item, "target_confluence", None)
    confluence_count = target_confluence[0] if target_confluence else 0
    conf = getattr(item, "conf", None)
    return {
        "regime": regime.trend if regime else None,
        # item.htf_bias was already computed once by _scan_one's own
        # get_htf_bias(df, horizon_key) call for this exact ticker/horizon --
        # same pattern as target_confluence/confidence_level just below,
        # reused off the item instead of calling get_htf_bias a 3rd time.
        "htf_bias": getattr(item, "htf_bias", None),
        "confluence_count": confluence_count,
        "volume_ratio": volume_ratio,
        "atr_pct": _atr_percentile(df),
        "trigger_distance_pct": abs(scenario.entry - at) / at * 100,
        "trigger_distance_bar_pct": abs(scenario.entry - close) / close * 100,
        "rs_percentile": rs_percentile,
        "breadth": breadth,
        # v32 Task 11: rides along to _apply_quality, which pops it before
        # forwarding the rest to score_plan() -- see that function's own
        # comment. item.conf is set in _scan_one, well before attach_plan_v2
        # (and this function) run in _sync_run_scan's later merge loop.
        "confidence_level": item.conf.level if getattr(item, "conf", None) else None,
        # v146 I1: ride along beside confidence_level and are popped with it
        # in _apply_quality. getattr with a None default: a stand-in conf
        # without `points` is a plan without factor points.
        "confidence_points": getattr(conf, "points", None),
        "confidence_unevaluated": getattr(conf, "unevaluated", None),
    }


def _atr_for(df) -> float:
    """Get the latest ATR value from the dataframe."""
    atr_series = atr(df, period=14)
    if atr_series.empty:
        return 0.0
    return float(atr_series.iloc[-1])


# A daily regime row lands only once its session settles, so a scan on TODAY's
# bar finds the series ending the prior session. Up to this many calendar days
# past the series end (a long weekend plus a day) the last settled label is
# the most the bar can know; beyond it the series is stale -- a data fault.
REGIME_LAG_DAYS = 4


def _label_past_series_end(regimes, when):
    """The series' last label when `when` is a bar past its end by at most
    REGIME_LAG_DAYS, else None. Causal: the row returned is dated BEFORE `when`.
    Only the series END is bridged -- a gap inside the span stays unknown."""
    import pandas as pd
    idx = regimes.index.normalize()
    last = idx.max()
    gap = (pd_normalize(when) - last).days
    if gap < 1 or gap > REGIME_LAG_DAYS:
        return None
    return str(regimes[idx == last].iloc[0])


def _regime_at(regimes, when) -> str | None:
    """The regime label for THIS bar, never the latest one. regime_series is
    causal at every bar, so indexing it by the creating bar's timestamp is
    lookahead-free; taking .iloc[-1] instead would stamp a replayed 2024 plan
    with 2026 volatility."""
    if regimes is None or when is None:
        return None
    try:
        hit = regimes[regimes.index.normalize() == pd_normalize(when)]
    except Exception as exc:
        # A real regimes series was supplied but the lookup itself blew up
        # (bad index dtype, tz mismatch, etc.) -- every such miss silently
        # became COHORT_UNKNOWN with no way to tell "no data" apart from
        # "broken lookup" until now.
        if len(regimes) > 0:
            swallowed(log, "scan.regime_at", exc,
                      "_regime_at lookup raised for bar %s (regime series has %d rows)",
                      when, len(regimes), exc_info=True)
        return None
    if hit.empty:
        try:
            lagged = _label_past_series_end(regimes, when) if len(regimes) > 0 else None
        except Exception as exc:       # same stance as the lookup above: never raise into a scan
            swallowed(log, "scan.regime_at.lagged", exc, level=logging.DEBUG)
            lagged = None
        if lagged is not None:
            return lagged
        if len(regimes) > 0:
            log.warning("_regime_at found no regime row for bar %s "
                        "(regime series spans %s..%s) -- plan stamps COHORT_UNKNOWN",
                        when, regimes.index.min(), regimes.index.max())
        return None
    return str(hit.iloc[0])


def pd_normalize(when):
    import pandas as pd
    return pd.Timestamp(when).normalize()


def _no_plan_reason(scenario, level_map, df=None) -> str:
    """Why no plan: a v212 limit drop (limit_scope, limit_stop_beyond_cap,
    limit_rr_fail; needs `df`), band_no_target, band_rr_drop, v139's
    ceiling, or no level paying MIN_RISK_REWARD_RATIO."""
    limit = confluence_limit_dropped(scenario, df, level_map) if df is not None else None
    if limit is not None:
        return limit
    band = band_no_plan_reason(scenario, level_map)
    if band is not None:
        return band
    if confluence_stop_dropped(scenario, level_map):
        return "stop_beyond_confluence_ceiling"
    return "no_qualifying_target"


def _earnings_source():
    """The cache-only earnings calendar (earnings_calendar.CachedSource): the
    fresh in-process events cache, else the weekly on-disk ledger -- never a
    Yahoo call, so the stamp adds no network latency to the scan loop and a
    cold cache (a restart, a ticker outside the ledger) stamps None. A
    function rather than a module constant so tests swap it
    (tests/scanning/conftest.py)."""
    return earnings_calendar.CachedSource()


def _decision_session_date(df) -> date:
    """ET session date of the decision bar -- the frame's last row. A
    tz-aware index is converted to America/New_York first; a naive daily
    index already is the session date."""
    import pandas as pd
    ts = pd.Timestamp(df.index[-1])
    if ts.tzinfo is not None:
        ts = ts.tz_convert("America/New_York")
    return ts.date()


def _days_to_earnings(ticker: str, df) -> int | None:
    """v146 I2: NYSE sessions from the decision bar to the next earnings
    reaction session (earnings_calendar's own unit, the one v82's exposure
    rule uses). Reads already-warmed data only (_earnings_source); None --
    never an exception -- means unknown: not cached, no upcoming report in
    the cache, a fund, a bad frame or anything else. A recorded field must
    never block a plan. NO-LOOKAHEAD: live only; the as-of answer IS today's
    calendar."""
    try:
        return earnings_calendar.sessions_to_reaction(
            ticker, _decision_session_date(df), source=_earnings_source())
    except Exception as exc:
        swallowed(log, "scan.days_to_earnings", exc, "days_to_earnings unavailable for %s",
                  ticker, level=logging.DEBUG, exc_info=True)
        return None


def _stamp_gap_sizing_live(plan, df, now) -> None:
    """v183: stamp the gap-sizing rule from COMPLETED bars (today's forming
    bar dropped during the session). Never raises -- a frame problem leaves a
    short with no p99, which sizes on the stop."""
    from .strategy_pass import completed_frame
    try:
        frame = completed_frame(df, now or datetime.now(timezone.utc))
    except Exception as exc:
        swallowed(log, "scan.analyze.gap_sizing_frame", exc, level=logging.DEBUG)
        frame = None
    stamp_gap_sizing(plan, frame)


def _stamp_risk_notice_live(plan, df, now) -> None:
    """v183 Part B: stamp the short's squeeze/event snapshot from COMPLETED
    bars (signal = last completed bar). Never raises -- a frame problem falls
    back to the plan's creation date."""
    from .strategy_pass import completed_frame
    try:
        frame = completed_frame(df, now or datetime.now(timezone.utc))
    except Exception as exc:
        swallowed(log, "scan.analyze.risk_notice_frame", exc, level=logging.DEBUG)
        frame = None
    stamp_risk_notice(plan, frame)


def _sizing_reject_reason(plan, df, now) -> str | None:
    """Stamp a band plan before its dollar check sizes on the stored distance.
    Every other plan keeps v139's risk-sizing rule."""
    if plan.stop_moved_by is not None:
        _stamp_gap_sizing_live(plan, df, now)
        return band_sizing_verdict(plan)
    if plan.stop_ceiling_pct is not None and not risk_sizing_ok(plan):
        return "risk_sizing"
    return None


def _stamp_next_open_live(plan, df, now) -> None:
    """v192: a plan waiting for its next open takes a_t (and X) from COMPLETED bars
    only -- today's forming bar is dropped during the session, as v183's gap sizing
    does -- so live reads what the replay reads at bar t. Still once, at creation.
    Never raises: a frame problem leaves no veto (the plan fills at the open)."""
    if not gap_reclaim.waits_for_open(plan):
        return
    from .strategy_pass import completed_frame
    plan.reclaim_atr = plan.reclaim_level = None
    try:
        frame = completed_frame(df, now or datetime.now(timezone.utc))
        if frame is not None and len(frame):
            gap_reclaim.stamp_next_open(plan, frame, len(frame) - 1)
    except Exception as exc:
        swallowed(log, "scan.analyze.next_open_frame", exc, level=logging.DEBUG)
        plan.reclaim_atr = plan.reclaim_level = None


def attach_plan_v2(item, scenario, df, ticker, horizon_key, level_map=None,
                    regime=None, rs_percentile=None, breadth=None, regime2_state=None,
                    issued_at=None, now=None, shock_state=None, regime_day=None, price=None):
    """Construct the v2 plan for a qualifying scan item, flag-gated.
    A v2 construction failure must NEVER break the legacy scan -- log and
    move on (shadow mode exists precisely to surface such failures safely).

    regime/rs_percentile/breadth are scan-wide/per-item readings the caller
    already has in scope (Task E37 wiring) -- see _build_quality_inputs.

    `issued_at`/`now` (V118-7) let a historical replay supply the clock; None
    keeps the live wall clock. Neither changes a plan price.

    `shock_state` (v209) is the scan's market-shock label; None (MARKET_SHOCK_MODE
    off) leaves entry_context without the key.
    A missing `regime_day` leaves entry_context without the bear-regime keys.

    `price` (v271) is the price the plan is built at; it changes only the
    quality score's trigger distance; None keeps the frame close (replay).
    """
    if config.PLAN_ENGINE_V2 == "off":
        return
    try:
        quality_inputs = _build_quality_inputs(
            item, scenario, df, horizon_key, regime=regime,
            rs_percentile=rs_percentile, breadth=breadth, price=price)
        plan = build_confluence_plan(
            scenario, df, ticker=ticker, horizon_key=horizon_key,
            primary_strategy=primary_strategy_for(scenario),
            level_map=level_map, quality_inputs=quality_inputs, regime2_state=regime2_state)
        if plan is None:
            # No level beyond entry pays MIN_RISK_REWARD_RATIO against this
            # scenario's own risk. That is a real answer -- "no trade here" --
            # not a failure, so it is recorded rather than logged as a warning,
            # and _sync_run_scan drops the item instead of falling through to
            # the legacy scenario numbers (which is what plan_numbers_for_display
            # does for plan=None, and would silently re-post the very prices
            # this change exists to stop posting).
            _reject_plan(item, _no_plan_reason(scenario, level_map, df), ticker, horizon_key)
            return
        ceiling = plan_stop_ceiling(plan)
        loss_pct = planned_loss_pct(plan.trigger_price, plan.stop_loss)
        if loss_pct > ceiling + 1e-9:
            # Scenario building keeps the horizon's wider stop ceiling so
            # historical replay evaluates the same candidates (90e3ddef), but
            # PlanManager refuses to open any plan beyond its ceiling -- a
            # stop_entry plan is cancelled_risk_cap on fill and a market plan
            # would open in breach of the 2% rule. Posting it only issues an
            # alert the bot then cancels seconds later (GC=F, 2026-09-28).
            # v139: the ceiling is plan_stop_ceiling -- 2% unless arm S stored one.
            _reject_plan(item, "risk_cap", ticker, horizon_key, plan=plan,
                         margin=loss_pct - ceiling)
            return
        reason = _sizing_reject_reason(plan, df, now)
        if reason is not None:
            # v139 arm S: a structural stop past 2% is honest only when the
            # position is sized to fixed dollar risk (spec Arm S). Checked
            # only for such plans: a confluence plan's strategy is its primary
            # attribution, which in_scope() could otherwise match.
            # v191: band plans are stamped before checking their dollar risk.
            _reject_plan(item, reason, ticker, horizon_key, plan=plan)
            return
        # item.plan_v2 is set BEFORE risk_features stamping (below) is even
        # attempted -- a render-only feature's stamping failure must never
        # unset the plan and silently fall the item through to legacy-number
        # rendering (final-review Fix 4).
        if issued_at:
            plan.issued_at = issued_at
        else:
            plan.issued_at = datetime.now(timezone.utc).isoformat()
            plan.issued_at_source = "live"
        _stamp_next_open_live(plan, df, now)
        item.plan_v2 = plan
        stamp_entry_context(plan, df, {
            "regime2_state": regime2_state,
            "rs_pctile": rs_percentile,
            "sector_pctile": getattr(item, "sector_rs_percentile", None),
            "rs_combined": getattr(item, "rs_combined", None),
            **shock_asof(shock_state),
            **regime_asof(regime_day),
        })
        if plan.stop_moved_by is None:
            _stamp_gap_sizing_live(plan, df, now)
        _stamp_risk_notice_live(plan, df, now)
        try:
            plan.risk_features = risk_features.build(
                regime2_state=regime2_state,
                confidence_level=getattr(getattr(item, "conf", None), "level", None),
                htf_bias=getattr(item, "htf_bias", None),
                direction=scenario.direction,
                confluence_count=(item.target_confluence[0] if getattr(item, "target_confluence", None) else None),
                entry=scenario.entry,
                stop_loss=plan.stop_loss,
                # The raw ATR reading, not _safe_atr_value's synthetic
                # entry*0.02 fallback -- risk_features are PERSISTED
                # permanently and a synthetic value would pool undetectably
                # with real ATR-derived ones in the eventual cohort
                # separation analysis (final-review Fix 8). risk_features.py's
                # _ratio()/atr_pct guard a falsy-or-NaN atr_val the same way
                # _safe_atr_value's caller (position sizing) still does.
                atr_val=_atr_for(df),
                close=float(df["Close"].iloc[-1]),
                rs_percentile=rs_percentile,
                # v146 I2: live wall clock only. A historical replay supplies
                # issued_at, and the live calendar would answer for TODAY,
                # not for its decision date -- that replay records None.
                days_to_earnings=(_days_to_earnings(ticker, df) if issued_at is None else None),
                now=now or now_et(),
            )
        except Exception as exc:
            swallowed(log, "scan.attach_plan_v2.risk_features", exc,
                      "risk_features stamping failed for %s/%s -- plan_v2 still posts, "
                      "risk_features left at its default", ticker, horizon_key, exc_info=True)
    except Exception as exc:
        swallowed(log, "scan.attach_plan_v2.build", exc, "plan_v2 construction failed for %s/%s",
                  ticker, horizon_key, exc_info=True)


def _check_near_close(ticker: str, df, current_price: float | None = None) -> list:
    """
    For every open trade on this ticker, checks how close today's price is
    to the stop-loss or take-profit. Returns a list of warning dicts for
    trades that just crossed into the near-close zone (alerts once per
    approach -- the flag resets if price moves back away, so a later
    approach can warn again).

    Gated entirely on config.NEAR_CLOSE_ALERTS_ENABLED (Settings ->
    Trade Filters & Risk) so it can be temporarily switched off without
    losing NEAR_CLOSE_THRESHOLD_PCT -- this only silences the early
    warning; SL/TP hits themselves (and the trade actually closing) go
    through update_open_trades/close_if_live_price_hit and are completely
    unaffected either way.

    `current_price` (v271) is the price the scan used; None keeps the frame's last close.
    """
    if not config.NEAR_CLOSE_ALERTS_ENABLED:
        return []

    warnings = []
    current_price = _price_or_close(current_price, df)
    open_trades = [t for t in trade_log.get_trades(status="open", limit=200) if t["ticker"] == ticker]

    for t in open_trades:
        if current_price <= 0:
            continue
        sl_dist_pct = abs(current_price - t["stop_loss"]) / current_price * 100
        tp_dist_pct = abs(t["take_profit"] - current_price) / current_price * 100
        near = sl_dist_pct <= config.NEAR_CLOSE_THRESHOLD_PCT or tp_dist_pct <= config.NEAR_CLOSE_THRESHOLD_PCT
        already_alerted = t.get("near_close_alerted", False)

        if near and not already_alerted:
            trade_log.mark_near_close(t["id"], True)
            near_which = "stop-loss" if sl_dist_pct <= tp_dist_pct else "take-profit"
            warnings.append({
                "trade": t, "current_price": current_price,
                "sl_dist_pct": sl_dist_pct, "tp_dist_pct": tp_dist_pct, "near_which": near_which,
            })
        elif not near and already_alerted:
            trade_log.mark_near_close(t["id"], False)

    return warnings


def _apply_sector_rs(item: "ScanItem", ticker: str, sector_of_ticker: dict,
                      etf_symbol_of_sector: dict, sector_etf_frames: dict,
                      spy_df) -> None:
    """v34 Task 5: sets item.sector_rs_percentile and item.rs_combined in
    place -- the first live caller of sector_rs_percentile()/rs_score()
    (edge/factors.py, dormant with zero callers since E26/rs_score's
    introduction).

    Must never raise or block an item: an unknown/reclassified ticker (not
    in sp500.json's static sector map) or a sector whose ETF frame wasn't
    fetched this scan (network miss, or simply not in etfs.json) both fall
    back to the ticker-only rs_percentile, logged at debug level rather
    than treated as an error -- this is an expected, routine condition
    (new tickers, a bad sector-ETF fetch), not a bug.

    Task-review fix: the guard used to be `if sector and sector_etf_frames`
    -- true as soon as ANY sector ETF frame was fetched this scan, not
    necessarily THIS ticker's own sector's ETF. With 11 sequential,
    independently try/excepted network fetches, a realistic partial
    failure (most sector ETFs fetched, one missing) let a ticker in the
    failed sector fall through to sector_rs_percentile() anyway, which
    can't tell "this sector's ETF wasn't fetched" from "it was fetched and
    genuinely sits at the median" -- both return its 50.0 sentinel. That
    synthetic 50.0 would then corrupt item.rs_combined instead of falling
    back to item.rs_percentile alone. Resolving the ticker's sector to its
    specific ETF symbol first, and checking THAT symbol's presence in
    sector_etf_frames, makes the guard ticker-specific instead of
    scan-wide.

    Final-review fix (Finding 3): that guard still missed a second sentinel
    trigger inside sector_rs_percentile() itself (edge/factors.py, not
    modified here) -- it also returns the synthetic 50.0 when fewer than 2
    sector ETFs *overall* produced a computable relative-return this scan
    (`mine is None or len(rels) < 2`), even when THIS ticker's own sector
    ETF frame is present. A heavy partial fetch failure (most sector ETFs
    missing, but this ticker's happens to be one of the one or two that
    made it) used to reach sector_rs_percentile() anyway and get its 50.0
    sentinel back, corrupting rs_combined the same way. Requiring at least
    2 sector ETF frames overall closes that second path to the same bug."""
    sector = sector_of_ticker.get(ticker)
    etf_symbol = etf_symbol_of_sector.get(sector) if sector else None
    sector_pctile = None
    if sector and etf_symbol and etf_symbol in sector_etf_frames and len(sector_etf_frames) >= 2:
        sector_pctile = rs_factors.sector_rs_percentile(sector, sector_etf_frames, spy_df)
    elif sector:
        log.debug("Sector RS: this ticker's sector ETF frame wasn't fetched "
                  "this scan (or too few sector ETF frames were fetched overall) "
                  "-- %s (%s) falls back to ticker-only RS", ticker, sector)
    else:
        log.debug("Sector RS: %s has no known sector (unmapped or "
                  "reclassified ticker) -- falls back to ticker-only RS", ticker)
    item.sector_rs_percentile = sector_pctile
    item.rs_combined = (
        rs_factors.rs_score(item.rs_percentile, sector_pctile)
        if sector_pctile is not None and item.rs_percentile is not None
        else item.rs_percentile
    )


def _format_badge_stats(stats: dict | None) -> str:
    """The badge's out-of-sample record, or "" when there is no record.

    win_rate is None whenever the registry entry has no computable rate;
    formatting it directly is the defect this exists to prevent.
    """
    if not stats:
        return ""
    wr = f"{stats['win_rate']:.1f}% OOS" if stats.get("win_rate") is not None else "n/a OOS"
    return f"N={stats['n']} · {wr}"


def _rs_pctile(df, spy_df, rs_cache, rs_frames=None):
    """RS percentile vs the reference universe; None without a cache.

    `rs_frames` (stock, spy) overrides the frames ranked -- the SHORT lane
    passes the completed, date-aligned pair its reference returns used.
    """
    if rs_cache is None:
        return None
    stock, spy = rs_frames or (df, spy_df)
    return rs_factors.rs_percentile(stock, spy, universe_rels=list(rs_cache["rels"].values()))


@dataclass(frozen=True)
class ScanIO:
    """V118-7: the four things `_scan_one` reads beyond its frames, injectable.

    The live scan uses LIVE_IO (the stop flag, open-trade monitoring and the
    journal track record that feeds confidence). A historical replay passes
    its own: no stop flag, no monitoring, a track record it states explicitly.
    """
    stop_requested: object        # () -> bool
    monitor_scan: object          # (ticker, df, current_price) -> (newly_closed, near_close)
    monitor_open: object          # (ticker, df, live_price) -> (newly_closed, near_close)
    track_record: object          # (base_level) -> (win_rate_pct | None, closed_count)


def _live_stop_requested() -> bool:
    return runstate.is_stop_requested()


def _live_monitor_scan(ticker, df, current_price):
    """Existing-trade SL/TP and near-close checks on the already-fetched df."""
    newly_closed = trade_log.update_open_trades(ticker, df, live_price=current_price)
    if newly_closed:
        log.info("%s: %d open trade(s) closed this scan (%s)", ticker, len(newly_closed),
                  ", ".join(f"{t['id']}={t['status']}" for t in newly_closed))
    # Check remaining open trades (that didn't just close) for near-close proximity,
    # reusing this same already-fetched df -- no extra API calls.
    near_close = _check_near_close(ticker, df, current_price)
    if near_close:
        log.info("%s: %d trade(s) newly near their stop-loss/take-profit", ticker, len(near_close))
    return newly_closed, near_close


def _live_monitor_open(ticker, df, live_price=None):
    return monitor_open_only(ticker, df, live_price)


def _live_track_record(base_level: int) -> tuple:
    """`expand=False` (v79): ONE outcome per position, not one per scaled-out
    leg -- see the call site in `_scan_one` and TradeLog.get_stats.
    v281: read for every scenario, so only this level's finished trades are fetched.
    A narrower read, not a cache: a trade closed mid-scan counts at once."""
    stats = trade_log.get_stats(base_level, trades=trade_log.settled_trades(base_level),
                                expand=False)
    return (stats["win_rate"], stats["closed"])


LIVE_IO = ScanIO(_live_stop_requested, _live_monitor_scan, _live_monitor_open, _live_track_record)


def scenarios_for_direction(scenarios, allowed_directions):
    """Keep only scenarios whose direction is allowed; None allows all.

    Applied AFTER levels.build_scenarios so the dead-cat-bounce veto keeps its
    meaning (it blocks bullish scenarios inside build_scenarios) -- the SHORT
    lane filters by direction here and never reuses `block_bullish`.
    """
    if allowed_directions is None:
        return scenarios
    return [s for s in scenarios if s.direction in allowed_directions]


def _apply_headroom(scenarios, supports, resistances, stats, ticker, horizon_key) -> list:
    """v135: drop confluence scenarios whose path to target 1 is blocked, counted in the
    funnel. It reads the very lists the scenarios were built from: no map build, no frame."""
    kept, rejected = gates_mod.filter_headroom(scenarios, supports, resistances)
    stats["failed_counts"]["headroom"] += len(rejected)
    for scenario in rejected:
        log.debug("%s (%s, %s): rejected %s", ticker, horizon_key,
                  scenario.direction, gates_mod.HEADROOM_REASON)
    return kept


def _apply_pullback_dryup(scenarios, df, stats, ticker, horizon_key, now=None) -> list:
    """Filter confluence candidates against completed daily bars and count rejections."""
    from .strategy_pass import completed_frame

    completed = completed_frame(df, now or datetime.now(timezone.utc))
    kept, rejected = gates_mod.filter_pullback_dryup(scenarios, completed)
    stats["failed_counts"]["pullback_volume"] += len(rejected)
    for scenario in rejected:
        log.debug("%s (%s, %s): rejected %s", ticker, horizon_key,
                  scenario.direction, gates_mod.PULLBACK_VOLUME_REASON)
    return kept


class HorizonBuild(NamedTuple):
    candidates: Any
    supports: list
    resistances: list
    scenarios: list


def _default_hard_filters(hard_filters: dict | None = None) -> dict:
    """`hard_filters` when given (truthy), else the config-read filters a scan
    uses when its caller passes none."""
    return hard_filters or {
        'min_reward_pct': config.MIN_REWARD_PCT,
        'max_stop_loss_pct': config.MAX_STOP_LOSS_PCT,
        'min_stop_distance_pct': config.MIN_STOP_DISTANCE_PCT,
        'min_risk_reward_ratio': config.MIN_RISK_REWARD_RATIO,
        'mtf_adjacent_gate': config.MTF_ADJACENT_GATE,
        'confluence_deviation_pct': config.CONFLUENCE_DEVIATION_PCT,
        'confluence_atr_stop_floor': config.CONFLUENCE_ATR_STOP_FLOOR,
    }


def _band_live(df, current_price: float, k: float, now, ticker: str,
               horizon_label: str) -> atr_band.AtrBand | None:
    """Read raw ATR14 only from completed bars; missing ATR keeps legacy gates."""
    if not k or k <= 0:
        return None
    from .strategy_pass import completed_frame
    try:
        frame = completed_frame(df, now or datetime.now(timezone.utc))
    except Exception as exc:
        swallowed(log, "scan.analyze.band_frame", exc, level=logging.DEBUG)
        frame = None
    band = atr_band.band_for(frame, current_price, k)
    if band.atr_pct is None:
        log.info("%s (%s): plan rejected (%s) -- ATR14 unavailable, today's stop band applies",
                 ticker, horizon_label, atr_band.REASON_NO_ATR)
    return band


def _horizon_scenarios(df, h: dict, current_price: float, trendline_candidates,
                       hard_filters: dict, *, ticker: str = "", now=None,
                       atr14: float | None = None,
                       prefix_results: dict | None = None) -> HorizonBuild:
    """One horizon's level map and scenarios at `current_price` (v171 D5 seam:
    `_scan_one` at the scan price, `rescenario` at a re-quoted one).
    `prefix_results` (v245): the ticker's prefix-cache values for horizon-level
    units; None computes everything directly. Trendline units are consumed once
    per ticker in `_scan_one`; the horizon zigzag states here."""
    # Computed once here and threaded through to build_level_map() and
    # every count_confirming_strategies() call below (up to 2 scenarios x
    # 2 calls each) -- all of them run against this exact same
    # (df, h, current_price), so recomputing per call was pure redundant
    # work (every S/R method rerun from scratch each time): up to 5x the
    # necessary CPU per ticker/horizon, the dominant cost of a scan over
    # a large universe. See levels.count_confirming_strategies's docstring.
    candidates = levels.collect_candidate_levels(df, h, current_price,
                                                   trendline_candidates=trendline_candidates,
                                                   prefix_results=prefix_results)
    supports, resistances = levels.build_level_map(df, h, current_price, candidates=candidates)
    floor_pct = levels.atr_floor_pct(df, current_price, h, atr14=atr14)
    # Reward/stop bounds are widened toward this horizon's OWN scale
    # (h["sr_target_min_pct"] / h["max_risk_pct"], defined per-horizon
    # in strategy_types.py -- up to 22%/11% for a 9-month swing)
    # rather than the flat, horizon-blind config.MIN_REWARD_PCT/
    # MAX_STOP_LOSS_PCT (3%/7%) that used to be applied identically to
    # every horizon from 2 weeks to 9 months. That flat floor let a
    # "9-month swing" scenario qualify with just a 3% target and sit
    # inside a 2-7% stop -- small enough for a couple of ordinary
    # trading days' volatility to fully traverse, which is why trades
    # meant to run for weeks/months were actually closing within
    # hours/days.
    #
    # Progressively loosened after each round came back too strict:
    # full sr_target_min_pct (100%) -> too strict (15-22% targets are
    # rare) -> half (50%) -> still too strict -> 30% -> still not
    # enough trade plans. Now at 15% of the horizon's own target-min,
    # e.g. 9m needs only ~3.3% instead of ~6.6%/11%/22%. This is only
    # barely above config.MIN_REWARD_PCT (3%) for most horizons now --
    # still SOME horizon-awareness (longer horizons ask for a little
    # more room than shorter ones) rather than being fully flat again,
    # but the floor itself is no longer doing much of the "stop
    # trades from closing too fast" work on its own. If trades are
    # still closing too quickly after this, the near-TP timeout
    # scaling (performance.py's check_near_tp_timeout) and the
    # confidence/expectancy gate are the other levers actually worth
    # revisiting -- this min-reward floor is close to its practical
    # floor already. The activation guard in PlanManager is the
    # non-bypassable live execution boundary for planned loss; preserve
    # the horizon's scenario ceiling here so scan and historical replay
    # continue to evaluate the same candidates.
    effective_min_reward = max(hard_filters["min_reward_pct"], h.get("sr_target_min_pct", hard_filters["min_reward_pct"]) * 0.15)
    effective_max_stop = max(hard_filters["max_stop_loss_pct"], h.get("max_risk_pct", hard_filters["max_stop_loss_pct"]))
    band = _band_live(df, current_price, hard_filters.get("confluence_atr_stop_floor", 0.0),
                      now, ticker, h.get("label", ""))
    scenarios = levels.build_scenarios(current_price, supports, resistances, effective_min_reward,
                                        atr_floor=floor_pct, min_stop_distance_pct=hard_filters["min_stop_distance_pct"],
                                        max_stop_distance_pct=effective_max_stop,
                                        min_risk_reward=hard_filters["min_risk_reward_ratio"],
                                        block_bullish=veto_bullish_for(df), band=band)
    return HorizonBuild(candidates, supports, resistances, scenarios)


def _stale_frame(ticker: str, df, now):
    """v271 § 1: `(last, expected)` when the live scan's daily frame is stale
    and STALE_FRAME_GUARD is "on". None without `now` (replay, outlook and
    the short lane pass none), in "off" mode, on a fresh frame, and in "log"
    mode, which only logs a WARNING."""
    mode = config.STALE_FRAME_GUARD
    if now is None or mode == "off":
        return None
    dates = freshness_dates.stale_dates(ticker, df, now)
    if dates is None:
        return None
    if mode != "on":
        log.warning("%s: stale daily frame (last bar %s, expected %s) -- STALE_FRAME_GUARD=log, "
                    "scanning anyway", ticker, dates[0], dates[1])
        return None
    return dates


def _missing_days(ticker: str, df, now) -> list:
    """The recent sessions missing from the live scan's daily frame, under the
    same STALE_FRAME_GUARD switch and live-lane rule as `_stale_frame`. A bar
    the RTH guard holds leaves such a hole, with today's forming bar after it."""
    mode = config.STALE_FRAME_GUARD
    if now is None or mode == "off":
        return []
    missing = freshness_dates.missing_sessions(ticker, df, now)
    if missing and mode != "on":
        log.warning("%s: daily history misses %d session(s), first %s -- STALE_FRAME_GUARD=log, "
                    "scanning anyway", ticker, len(missing), missing[0])
        return []
    return missing


def _new_signal_skip_reason(ticker: str, df, stats: dict, now) -> str | None:
    """The reason new-signal scanning skips `ticker`, checked in order: E12
    liquidity, E16 data quality (feeds the E47 kill switch through
    `data_quality_failed`), v271 stale frame, then missing days (both set
    `stale_frame`, never fed to E47). None when nothing gates it."""
    illiquid_reason = universe.liquidity_reason(df, symbol=ticker)
    if illiquid_reason is not None:
        return illiquid_reason
    quality_issues = universe.data_quality_issues(df, ticker)
    if quality_issues:
        stats["data_quality_failed"] = True
        return "data quality: " + "; ".join(quality_issues)
    stale = _stale_frame(ticker, df, now)
    if stale is not None:
        stats["stale_frame"] = True
        return f"stale daily frame (last bar {stale[0]}, expected {stale[1]})"
    missing = _missing_days(ticker, df, now)
    if missing:
        stats["stale_frame"] = True
        return f"daily history misses {len(missing)} session(s), first {missing[0]}"
    return None


def _skip_new_signals(ticker: str, df, horizons_to_scan: list, progress, stats: dict, now) -> bool:
    """Log and account for a new-signal skip; True when `ticker` is skipped."""
    reason = _new_signal_skip_reason(ticker, df, stats, now)
    if reason is None:
        return False
    log.info("%s: skipping new-signal scan -- %s", ticker, reason)
    if progress is not None:
        progress.done += max(1, len(horizons_to_scan))
    return True


@frame_memo.with_ticker_memo
def _scan_one(ticker: str, df, horizons_to_scan: list, progress: "ScanProgress",
              regime, effective_min_confluence: int, effective_min_confidence: int,
              rs_cache: dict = None, spy_df=None, breadth: float = None,
              live_prices: dict = None, hard_filters: dict = None,
              opex_tier_today=None, allowed_directions=None, rs_frames=None,
              funnel_source: str = short_funnel.BASE_SOURCE, funnel_mode: str | None = None,
              io: ScanIO | None = None,
              structure: "analysis_structure.StructureCache | None" = None, now=None) -> dict:
    """
    `structure` (v245): the live prefix cache, passed only by the two live call
    sites; None = compute everything (outlook, replay). `now`: the scan's single
    clock reading for `_band_live` and `_apply_pullback_dryup`; None reads the
    wall clock there, as before.

    Per-ticker analysis body of _sync_run_scan's ANALYZE phase, extracted
    so it can run inside a map_tickers() worker thread (Task E20). Handles
    everything the old inline per-ticker loop did EXCEPT the confirmation
    debounce: existing-trade monitoring (update_open_trades/
    _check_near_close), the E12 liquidity screen, the E16 data-quality
    screen, and -- if the ticker clears both screens -- the full
    per-horizon levels/scenarios/confidence/requirements/ScanItem build.
    plan_v2 construction itself is NOT part of what this function does
    (Task E20 fix): it only stages the level map on the ScanItem
    (`item.level_map`) for the caller to attach v2 plans after the
    confirmation gate, matching pre-parallelization timing.

    Deliberately never calls state.confirm_or_update(): even though
    StateStore's own lock makes that call safe to run concurrently (no
    data corruption), the debounce counter's scan-to-scan transitions need
    a fixed, predictable, serial order across tickers -- not one that
    depends on thread-scheduling. So this function always builds and
    returns EVERY scenario it finds as a ScanItem, qualifying or not --
    exactly like the require_confirmation=False (`!check`) code path used
    to do inline -- and leaves the require_confirmation gate entirely to
    the caller, applied serially after map_tickers()'s join (see
    _sync_run_scan).

    Similarly never mutates the shared funnel counters (checked_count,
    no_entry_point, etc.) or conf_level_counts/failed_counts directly --
    unlike StateStore/TradeLog those are bare ints/dicts with no lock, so
    concurrent in-place mutation from multiple worker threads would be a
    real race. Instead every count this ticker contributes is accumulated
    into the `stats` dict returned below, for the caller to sum/merge
    after the join into the exact same variables the old serial loop used
    to mutate live.

    progress.done/progress.current_ticker writes DO stay as direct
    attribute writes here (worker threads) -- ScanProgress's own docstring
    already documents plain attribute writes as GIL-safe, unlike the bare
    counter mutation above.

    Returns a dict: {"items": [ScanItem, ...], "newly_closed": [...],
    "near_close_warnings": [...], "checked": int, "no_entry_point": int,
    "scenarios_found": int, "fully_qualifying": int,
    "failed_counts": {...}, "conf_level_counts": {...}}.

    `io` (V118-7) supplies the stop flag, existing-trade monitoring and the
    confidence track record; None is LIVE_IO, the live scan's behaviour.
    """
    io = io or LIVE_IO
    hard_filters = _default_hard_filters(hard_filters)

    stats = {
        "items": [],
        "newly_closed": [],
        "near_close_warnings": [],
        "checked": 0,
        "no_entry_point": 0,
        "scenarios_found": 0,
        "fully_qualifying": 0,
        "mtf_misaligned": 0,
        "failed_counts": {
            "min_reward": 0, "min_stop_distance": 0, "max_stop_distance": 0,
            "min_risk_reward": 0, "min_confluence": 0, "min_confidence": 0, "opex_close_window": 0, "pullback_volume": 0, "headroom": 0,
        },
        "conf_level_counts": {},   # {1..5: number of scenarios scored at that level}
        "data_quality_failed": False,   # E47: this ticker tripped the E16 data-quality gate
        "funnel_events": [],   # V118-5: immutable (direction, source, mode, stage, reason) tuples, merged serially by the caller
    }

    if io.stop_requested():
        # Cooperative, checked once per ticker just like the old serial
        # loop did -- see the module-level _STOP_FILE docstring for why
        # this is file-based and only checked at per-ticker checkpoints.
        # Under map_tickers() this only stops tickers that haven't started
        # yet (a worker already mid-flight on another ticker still
        # finishes it); see _sync_run_scan for the post-join summary log.
        if progress is not None:
            progress.stopped = True
        log.debug("Analyze: stop requested -- skipping %s", ticker)
        return stats

    if progress is not None:
        progress.current_ticker = ticker

    if df is None:
        # Already logged by _crawl_latest_data -- this ticker's fetch
        # failed during the crawl phase, so there's nothing to analyze it
        # with. Counts as every one of its horizons at once (none of them
        # can run either) so progress.total still adds up correctly
        # against horizons_to_scan-per-ticker.
        # E47 fix (task-review finding 1): a total fetch failure is the
        # worst case data_fail_frac exists to catch (a broken feed), so it
        # must feed the same flag/denominator as the E16 quality-issues
        # path below -- otherwise a mass outage where most tickers return
        # df=None never raises data_fail_frac at all.
        if progress is not None:
            progress.done += max(1, len(horizons_to_scan))
        stats["data_quality_failed"] = True
        return stats
    log.debug("Fetched %d bars for %s (close=%.2f)", len(df), ticker, float(df["Close"].iloc[-1]))

    # v55: live price (incl. premarket/aftermarket) was fetched for the whole
    # watchlist in ONE batched call back in the crawl phase (_fetch_live_prices)
    # -- this is a dict lookup, not a network call, so the "analyze phase never
    # touches yfinance" invariant this module's docstring claims is actually
    # true now, not aspirational. Used both for SL/TP hit detection and as the
    # current_price for new plans; falls back to today's daily close exactly
    # as a live-price fetch failure always has.
    live = (live_prices or {}).get(ticker)
    current_price = live if (live and live > 0) else float(df["Close"].iloc[-1])

    # Existing-trade SL/TP and near-close monitoring (LIVE_IO: _live_monitor_scan).
    newly_closed, near_close = io.monitor_scan(ticker, df, current_price)
    stats["newly_closed"].extend(newly_closed)
    stats["near_close_warnings"].extend(near_close)

    bars_available = len(df)

    # E12 liquidity screen: gates NEW-SIGNAL scanning only (level maps,
    # confluence, plan building for this ticker/scan) -- deliberately
    # placed AFTER update_open_trades/_check_near_close above, not
    # right after the df fetch. An already-open paper trade must keep
    # being monitored for its own SL/TP every scan regardless of
    # today's liquidity reading; it doesn't stop existing just because
    # dollar volume dipped today. `return` here only skips the
    # horizon loop below (levels/scenarios/confidence/plan-v2), which
    # is the only thing left in this per-ticker analysis.
    #
    # E16 data-quality screen: same placement/rationale as the E12
    # liquidity check -- gates new-signal scanning only, on
    # the same already-fetched df, so an open paper trade still gets
    # monitored every scan regardless of today's data quality reading.
    # v271: the stale daily frame guard follows E16, same placement, so a
    # stale ticker's open trades are still monitored above.
    if _skip_new_signals(ticker, df, horizons_to_scan, progress, stats, now):
        return stats

    # RS percentile (v32 Task 7) depends only on this ticker's df/spy_df/the
    # scan-wide universe cache -- not on horizon or direction -- so it's
    # computed once per ticker here rather than once per horizon-scenario
    # inside the loop below. rs_cache is None when the network-bound SPY/RS
    # lookup failed for this scan (see _sync_run_scan); None propagates
    # through cleanly (factor_rs treats it as absent, not a real reading).
    rs_pctile = _rs_pctile(df, spy_df, rs_cache, rs_frames)

    # Trendline candidates (v56) depend only on this ticker's df/current_price
    # -- not on horizon -- so they're computed once per ticker here rather
    # than once per horizon inside collect_candidate_levels() below.
    # _find_best_trendline's pairwise pivot scan is O(pivots^3); measured
    # live against production's actual cache (tickers with 10+ years of
    # history), a single call ran 6-9 SECONDS, and it was being repeated
    # once per horizon (10x, identical result every time) -- the dominant
    # cost of the whole scan and the direct cause of the CPU pegged at
    # 100% incident this fix responds to. See trendlines.py's
    # MAX_PIVOT_SCAN_BARS and custom_scanner_levels() docstrings.
    prefix_results = analysis_structure.ticker_prefixes(structure, ticker, df)   # v245; None without a cache
    trendline_candidates = trendlines.custom_scanner_levels(
        df, current_price, prefixes=analysis_structure.trendline_prefixes(prefix_results))
    # v245 F1: ATR(14) of this same df, once per ticker rather than once per
    # horizon inside atr_floor_pct (the horizon only scales it afterwards).
    atr14 = levels.atr14_last(df)

    for horizon_key in horizons_to_scan:
        h = HORIZONS[horizon_key]
        if bars_available < MIN_BARS[horizon_key]:
            if progress is not None:
                progress.done += 1
            continue

        log.debug("%s (%s): building levels (price=%.2f, bars=%d)", ticker, horizon_key, current_price, bars_available)
        candidates, supports, resistances, scenarios = _horizon_scenarios(
            df, h, current_price, trendline_candidates, hard_filters, ticker=ticker, atr14=atr14,
            now=now, prefix_results=prefix_results)
        log.debug("%s (%s): %d support level(s), %d resistance level(s) found",
                   ticker, horizon_key, len(supports), len(resistances))
        stats["checked"] += 1
        # Depends only on df/horizon_key, not scenario.direction -- hoisted
        # above the scenario loop (v56) so a horizon with both a bullish and
        # a bearish scenario computes this once instead of twice, instead of
        # once per scenario for no reason. Guarded on `scenarios` itself (not
        # computed unconditionally) so the far more common no-entry-point
        # horizon -- most ticker/horizon pairs never build a scenario at all
        # -- doesn't pay for a call the old per-scenario placement would
        # never have made either.
        htf_result = get_htf_bias(df, horizon_key) if scenarios else None
        if not scenarios:
            # Either no genuine support AND resistance both exist
            # (no strategy found a real entry point at all), or a
            # real entry point exists but doesn't clear one of the
            # hard requirements (min reward %, stop distance bounds,
            # min reward:risk) -- those are enforced exactly as
            # configured, no exceptions, so a scenario failing any
            # of them is never built in the first place. Either way,
            # nothing to show for this ticker/horizon right now.
            stats["no_entry_point"] += 1
            log.debug("%s (%s): no qualifying entry point (either no genuine support/resistance on both "
                       "sides, or the reward/stop/risk-reward requirements weren't met)", ticker, horizon_key)

        scenarios = _apply_pullback_dryup(scenarios, df, stats, ticker, horizon_key, now=now)
        scenarios = _apply_headroom(scenarios, supports, resistances, stats, ticker, horizon_key)
        for scenario in scenarios_for_direction(scenarios, allowed_directions):
            stats["scenarios_found"] += 1
            if scenario.tight_stop:
                log.info("%s (%s, %s): tight stop -- %.1f%% away, below this horizon's normal ATR cushion (%.1f%%)",
                          ticker, horizon_key, scenario.direction, scenario.stop_distance_pct, scenario.atr_floor_pct)

            # v33 Task 4: adjacent-horizon hard gate. Drop this scenario
            # before any scoring work happens for it if the NEXT horizon up
            # trends against it -- e.g. a 2w bullish setup while the 4w
            # trend is bearish. adjacent_aligned() already returns "exempt"
            # (never "opposed") for the longest horizon (no horizon above
            # it) and for an unknowable next-horizon trend, so only a
            # genuine "opposed" verdict drops the scenario here; "exempt"
            # and "aligned" both fall through unchanged. Default OFF
            # (config.MTF_ADJACENT_GATE) -- flips on only after VALIDATION.
            if hard_filters["mtf_adjacent_gate"]:
                mtf_verdict = adjacent_aligned(df, horizon_key, scenario.direction)
                if mtf_verdict["status"] == "opposed":
                    log.debug("%s/%s %s dropped: %s", ticker, horizon_key,
                              scenario.direction, mtf_verdict["reason"])
                    stats["mtf_misaligned"] += 1
                    stats["funnel_events"].append(
                        (scenario.direction, funnel_source, funnel_mode, "scenario", "mtf_opposed"))
                    continue

            # Simulate EVERY supported strategy independently against
            # this ticker (see levels.count_confirming_strategies) and
            # count how many land within CONFLUENCE_DEVIATION_PCT of
            # this scenario's target/stop -- feeds BOTH the "min
            # strategies confirmed" requirement below AND confidence
            # scoring's target/stop confluence factors, so the two
            # can never disagree about what "N strategies agree" means.
            target_confluence = levels.count_confirming_strategies(
                df, h, current_price, scenario.take_profit, tolerance_pct=hard_filters["confluence_deviation_pct"],
                candidates=candidates,
            )
            stop_confluence = levels.count_confirming_strategies(
                df, h, current_price, scenario.stop_loss, tolerance_pct=hard_filters["confluence_deviation_pct"],
                candidates=candidates,
            )

            # Empirical win rate of previously-closed trades that
            # reached this scenario's own base level (strategy count
            # alone, before quality/expectancy adjust it further) --
            # confidence.py's expectancy factor (see confidence.py's
            # docstring, Step 4) uses this plus the scenario's own
            # reward:risk to answer "does this payoff/win-rate combo
            # actually make money", not just "does it look clean".
            #
            # `expand=False` (v79): ONE outcome per position, not one per
            # scaled-out leg. score_confidence's expectancy factor pays every
            # counted win this scenario's full reward:risk, and a TP1 leg
            # banks roughly 1R -- counting legs here would overstate the
            # empirical edge and silently re-tier live alerts. v79 changed
            # what the dashboards count; it must not change what the bot
            # posts. See TradeLog.get_stats' docstring.
            base_level_preview = max(1, min(5, target_confluence[0]))
            track_record = io.track_record(base_level_preview)   # LIVE_IO: the journal

            # htf_result computed once above the scenario loop (v56) --
            # score_confidence's htf_bias input and the htf_counter_trend
            # boolean below both reuse it rather than fetching it again.
            macro_verdict = macro_aligned(df, horizon_key, scenario.direction)

            conf = score_confidence(scenario, regime_trend=(regime.trend if regime else None), df=df,
                                     target_confluence=target_confluence, stop_confluence=stop_confluence,
                                     track_record=track_record,
                                     htf_bias=(htf_result["bias"] if htf_result else None),
                                     rs_percentile=rs_pctile, breadth=breadth,
                                     macro_verdict=macro_verdict)

            # Multi-timeframe confluence: check this ticker's own
            # higher-timeframe EMA bias (50-day for short horizons,
            # 200-day for longer ones) using the already-fetched daily
            # df -- no extra API call. Purely informational: it flags the
            # embed warning and plan_v2.regime_aligned below, but no longer
            # reduces the confidence score (v33: the penalty was an exact
            # duplicate of this boolean, Cramer's V = 1.0 -- see
            # docs/superpowers/plans/implemented/v33-trend-signal-reconciliation.md).
            htf_counter_trend = (
                htf_result is not None
                and htf_result["bias"] != scenario.direction
            )

            log.debug(
                "%s %s (%s): target_confluence=%d(%s) stop_confluence=%d(%s) confidence=Lv%d(%d/100)%s",
                ticker, scenario.direction, horizon_key,
                target_confluence[0], ",".join(target_confluence[1][:3]),
                stop_confluence[0], ",".join(stop_confluence[1][:3]),
                conf.level, conf.score,
                " [HTF counter-trend]" if htf_counter_trend else "",
            )

            stats["conf_level_counts"][conf.level] = stats["conf_level_counts"].get(conf.level, 0) + 1

            # Every requirement is checked and kept, always -- see
            # _build_requirement_checks. A scenario with a real entry
            # point never disappears here just because one number
            # falls short; it's tallied below and shown (marked) by
            # the caller instead of silently dropped.
            requirements = _build_requirement_checks(
                scenario, target_confluence, conf,
                effective_min_confluence, effective_min_confidence,
                opex_tier=opex_tier_today)
            all_ok = True
            for r in requirements:
                if not r.passed:
                    stats["failed_counts"][r.key] += 1
                    all_ok = False
            if all_ok:
                stats["fully_qualifying"] += 1
            stats["funnel_events"].extend(short_funnel.scenario_events(
                scenario.direction, funnel_source, funnel_mode, requirements))

            result = levels.ScenarioSignal(
                ticker=ticker, horizon_key=horizon_key, horizon_label=h["label"],
                trend=scenario.direction, close=current_price, scenario=scenario,
                strategy=primary_strategy_for(scenario),
            )

            # Build htf_info dict for the embed only when counter-trend
            # (so the embed knows to show the warning field); otherwise None.
            htf_info_for_item = None
            if htf_counter_trend and htf_result is not None:
                htf_info_for_item = {
                    "htf_bias": htf_result["bias"],
                    "counter_trend": True,
                    "ema_period": htf_result["ema_period"],
                    "horizon_key": horizon_key,
                    "pct_above_ema": htf_result["pct_above_ema"],
                }

            # Confirmation debounce (require_confirmation) and the final
            # all_ok gate for POSTING an alert are both applied by the
            # caller after the join -- see this function's own docstring.
            # Every scenario, qualifying or not, is built and returned
            # here (mirrors the require_confirmation=False/`!check` path
            # the old inline loop already used unconditionally).
            item = ScanItem(
                result=result, plan=scenario, conf=conf, requirements=requirements,
                target_confluence=target_confluence, stop_confluence=stop_confluence,
                htf_info=htf_info_for_item,
                htf_bias=htf_result["bias"] if htf_result else None,
                rs_percentile=rs_pctile,
                trendline_candidates=trendline_candidates, scan_price=current_price,
                hard_filters=hard_filters,
                prefix_results=prefix_results,
            )
            if all_ok:
                item.level_map = (supports, resistances)
            stats["items"].append(item)

        # One unit of progress per (ticker, horizon) pair -- see the
        # horizons_to_scan comment above for why this moved from once
        # per ticker to once per horizon.
        if progress is not None:
            progress.done += 1

    return stats


def rescenario(item, df, price: float):
    """v171 D5: the item's scenario rebuilt at `price` from the scan's own frame,
    trendline candidates and hard filters; None when that direction no longer
    qualifies. Never touches `df`."""
    if df is None or not price or price <= 0:
        return None
    horizon_key = item.result.horizon_key
    build = _horizon_scenarios(df, HORIZONS[horizon_key], price, item.trendline_candidates,
                               _default_hard_filters(item.hard_filters), ticker=item.result.ticker,
                               prefix_results=item.prefix_results)
    kept = _apply_headroom(build.scenarios, build.supports, build.resistances,
                           {"failed_counts": {"headroom": 0}}, item.result.ticker, horizon_key)
    scenario = next((s for s in kept if s.direction == item.plan.direction), None)
    if scenario is not None:
        item.level_map = (build.supports, build.resistances)
    return scenario


# --- V118-4: the SHORT extra lane's per-symbol analysis ---------------------------

BEARISH_ONLY = ("bearish",)


@dataclass
class ExtraScanContext:
    """Scan-wide inputs for the extra lane, frozen once per extra scan.

    `rs_cache` is the lane's own in-memory {"rels": ...}; `newly_closed` and
    `near_close` collect what monitoring an extra symbol's open trade found.
    """
    regime: object
    min_confluence: int
    min_confidence: int
    rs_cache: dict | None
    spy_df: object
    live_prices: dict
    hard_filters: dict | None
    opex_tier: object
    now: object = None
    io: ScanIO | None = None          # V118-7: None = LIVE_IO; a replay injects its own
    structure: object = None          # v245: the live prefix cache; replay leaves it None
    newly_closed: list = field(default_factory=list)
    near_close: list = field(default_factory=list)
    funnel_events: list = field(default_factory=list)


def scan_extra_candidate(candidate, frame, context: ExtraScanContext, horizons) -> list:
    """Bearish ScanItems for one extra-lane candidate; [] on any screen failure.

    Runs the base per-symbol analysis (same E12 liquidity / E16 data-quality
    screens, levels, scenarios, geometry, quality and RS inputs) with the
    direction filter applied after scenario creation and before any plan or
    confirmation work. Never the strategy pass; breadth is None (the base
    breadth is not this universe's).
    """
    key = (short_funnel.BEARISH, candidate.source, candidate.mode)
    context.funnel_events.append((*key, "candidate", None))
    aligned = align_completed(frame, context.spy_df, None, context.now)
    if aligned is None:
        # An open trade on this symbol must still be monitored for its SL/TP.
        context.funnel_events.append((*key, "aligned", "unaligned"))
        closed, near = (context.io or LIVE_IO).monitor_open(
            candidate.ticker, frame, context.live_prices.get(candidate.ticker))
        context.newly_closed.extend(closed)
        context.near_close.extend(near)
        return []
    context.funnel_events.append((*key, "aligned", None))
    stats = _scan_one(
        candidate.ticker, frame, list(horizons), None, context.regime,
        context.min_confluence, context.min_confidence, rs_cache=context.rs_cache,
        spy_df=context.spy_df, breadth=None, live_prices=context.live_prices,
        hard_filters=context.hard_filters, opex_tier_today=context.opex_tier,
        allowed_directions=BEARISH_ONLY, rs_frames=aligned[:2],
        funnel_source=candidate.source, funnel_mode=candidate.mode, io=context.io,
        structure=context.structure)
    context.newly_closed.extend(stats["newly_closed"])
    context.near_close.extend(stats["near_close_warnings"])
    context.funnel_events.extend(stats["funnel_events"])
    for item in stats["items"]:
        item.candidate_context = short_funnel.candidate_context(candidate)
    return stats["items"]


def monitor_open_only(ticker: str, df, live_price: float | None = None) -> tuple[list, list]:
    """SL/TP monitoring for an open paper trade whose symbol is not scanned for
    new entries today. Returns (newly_closed, near_close_warnings)."""
    if df is None or len(df) == 0:
        return [], []
    price = live_price if live_price and live_price > 0 else float(df["Close"].iloc[-1])
    closed = trade_log.update_open_trades(ticker, df, live_price=price)
    return closed, _check_near_close(ticker, df, price)
