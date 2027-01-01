"""Scan orchestration and async notification delivery."""
import asyncio
import functools
import logging
import math
import hashlib
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Callable

from swingbot import config
from swingbot.config import auto_reload_if_changed
from swingbot.core.charts.decision_chart import render_decision_chart
from swingbot.core.charts.trade_chart import DEFAULT_TRENDLINE_LOOKBACK_DAYS, generate_trade_chart
from swingbot.core.charts.trendline_fit import fit_trendline
from swingbot.core.db import write_failure
from swingbot.core.edge import correlation as corr_mod
from swingbot.core.edge import factors as rs_factors
from swingbot.core.edge import heat as heat_mod
from swingbot.core.edge import issue_gate
from swingbot.core.edge import regime2
from swingbot.core.edge import throttle
from swingbot.core.edge.rs_gate import rs_verdict
from swingbot.core.infra import events
from swingbot.core.infra.logsetup import apply_log_level, new_scan_id, scan_context
from swingbot.core.infra.notifier import notify_secondary
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import market_context, opex
from swingbot.core.market.events import earnings_within_window
from swingbot.core.market.explain import build_explanation
from swingbot.core.market.market_events import get_market_events
from swingbot.core.market.reversal import evaluate_reversal, reversals_for_ticker
from swingbot.core.market.session import market_today
from swingbot.core.market.strategy import HORIZONS, LEGACY_HORIZONS, live_horizons
from swingbot.core.marketdata.providers.base import SOURCE_ALPACA, SOURCE_FALLBACK, SOURCE_YF
from swingbot.core.marketdata.data import get_currency_symbol
from swingbot.core.marketdata import data_store, md_loop, universe
from swingbot.core.marketdata.watchlist import load_watchlist
from swingbot.core.planning import account as account_module
from swingbot.core.planning.account import UnrealizedPnL, compute_unrealized_pnl, load_account_config
from swingbot.core.planning.params import regime_asof, shock_asof
from swingbot.core.planning.plan_manager import log_plan_armed
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import PlanStatus, record_transition
from swingbot.core.planning import rebuild
from swingbot.core.planning import stream_levels
from swingbot.core.db.engine import LockTimeout
from swingbot.core.tracking import plan_links
from swingbot.core.tracking.performance import TradeLog
from swingbot.scan_params import ScanParams

from . import (alert_timing, analyze, chart_worker, dedup, early_post, fetch, fetch_async, intraday_gate, intraday_scan, lane_overlap,
               progress_store, regime_scan, rejection_recorder, runstate, scan_events, shock_scan,
               short_funnel, strategy_pass, telemetry)
from . import structure as analysis_structure
from .short_candidates import ShortReference, build_reference_rels, extra_candidates
from .short_reference import completed_frame as _completed, etf_for_sector
from .analyze import paper_trade_decision
from .embeds import (
    build_embed, build_simple_alert, notify_closed_trades, notify_near_close,
    plan_numbers_for_display,
)
from .singletons import state, trade_log
from .regime import get_market_regime
from .requote import Requote, sum_stats


log = logging.getLogger(__name__)

#: Daily frames only: the daily path has no freshness rule, so it never emits
#: SOURCE_OLD_PRINT (v223) -- that tag is live-price only.
_SOURCE_BUCKETS = (SOURCE_ALPACA, SOURCE_YF, SOURCE_FALLBACK)


def _count_sources(frames) -> dict:
    """v106 telemetry: how many of this scan's daily frames each provider
    served. A frame with no source tag came off the on-disk cache."""
    counts = dict.fromkeys(_SOURCE_BUCKETS, 0)
    counts["cache"] = 0
    for df in frames.values():
        source = df.attrs.get("source") if df is not None else None
        counts[source if source in counts else "cache"] += 1
    return counts


def _provider_health_fields(tickers: list, frames: dict, stats: dict) -> dict:
    """v148 O4: the provider-degradation fields for this scan's telemetry
    row, from the source counts already in `stats`. Guarded here, not by the
    row's own try: a failure costs these fields, never the row."""
    try:
        return telemetry.provider_health(tickers, frames, stats.get("data_sources"),
                                         stats.get("price_sources"), market_today())
    except Exception as exc:
        swallowed(log, "scan.provider_health", exc, "provider health metrics failed",
                  exc_info=True)
        return {}


def _stale_skipped(tickers: list, per_ticker_results: list) -> list[str]:
    """v271 § 1: the tickers whose new-signal scan the stale frame guard
    skipped this scan, sorted. None entries (failed tickers) are ignored."""
    return sorted(t for t, r in zip(tickers, per_ticker_results) if r and r.get("stale_frame"))


def _stale_tickers(tickers: list, per_ticker_results: list, ectx) -> list[str]:
    """The scan's `stale_skipped` telemetry on either path. On an early-post
    scan `per_ticker_results` holds only the consumer's fallback slots, not
    one per ticker, so the analysis wrapper's own record is read instead."""
    if ectx is None:
        return _stale_skipped(tickers, per_ticker_results)
    return sorted(ectx.stale)


def _skip_rejected_plan(item, require_confirmation: bool) -> None:
    """Log a confirmed setup whose plan was rejected at build, and revoke its
    confirmation: nothing was posted, so the setup must stay able to confirm
    and alert on a later scan (e.g. once its stop fits the 2% cap). Left
    confirmed, it stayed silent for good (production, 2026-09-28/29)."""
    scenario = item.plan
    log.info("%s (%s, %s): plan rejected (%s, stop %.2f%% from entry) -- not posted",
             item.result.ticker, item.result.horizon_key, item.result.trend,
             item.plan_v2_rejected, getattr(scenario, "stop_distance_pct", float("nan")))
    if require_confirmation:
        state.revoke_confirmation(item.result.state_key, item.result.state_value,
                                  item.previous_confirmed)


def _revoke_hold(item, require_confirmation: bool) -> None:
    """v259: a held setup gives its confirmation back, so it re-confirms -- and can issue
    on current prices -- once the intraday trend is no longer against it (spec § 2).
    Never `_skip_rejected_plan`: a hold is not a plan rejection."""
    log.info("%s (%s, %s): held back -- intraday market trend %s; re-confirms later",
             item.result.ticker, item.result.horizon_key, item.result.trend,
             item.intraday_decision.reason)
    if require_confirmation:
        state.revoke_confirmation(item.result.state_key, item.result.state_value,
                                  item.previous_confirmed)


def _intraday_decision(item, intraday, sector_of):
    """Gate the item's attached plan (decide, stamp, row); None when off or when the item
    has no plan (unmet under `!check`, never attached)."""
    if intraday is None:
        return None
    plan = getattr(item, "plan_v2", None)
    if plan is None:
        item.intraday_decision = None
        return None
    sector = (sector_of or {}).get(item.result.ticker)
    item.intraday_decision = intraday_scan.gate_plan(plan, intraday, sector=sector)
    return item.intraday_decision


def _keep_unless_held(scan_items: list, item, intraday, *, funnel, require_confirmation: bool,
                      sector_of: Mapping) -> None:
    """v259: the merge loop's last step -- keep the item unless the intraday gate holds it.

    One call, in `_merge_ticker` (v263; it was inline in `_sync_run_scan`). Off
    (`intraday` None) appends exactly as before: nothing decided, stamped, counted or
    stored. A hold or would-hold records its `intraday_trend` funnel row; a HOLD gives
    the confirmation back and never reaches dedup or the alert loop."""
    decision = _intraday_decision(item, intraday, sector_of)
    reason = None if decision is None else intraday_gate.funnel_reason(decision)
    if reason is not None:
        funnel.record_item(item, intraday_scan.STAGE, reason)
    if decision is not None and decision.action == intraday_gate.HOLD:
        _revoke_hold(item, require_confirmation)
        return
    scan_items.append(item)


def _maybe_run_strategy_pass(*,tickers, fresh_data, spy_df, regimes, rs_cache, sector_of_ticker,
                             etf_symbol_of_sector, sector_etf_frames, trade_log, alerts,
                             require_confirmation, shock_state: str | None = None,
                             regime_day=None, intraday=None) -> dict:
    """Run v93's opt-in path; manual checks are strictly shadow-only.

    The compression short's shadow evidence (compression_shadow.jsonl, scan-level reasons) accrues ONLY
    while STRATEGY_ALERTS_MODE is "shadow" or "live"; with the default "off" this returns before any of
    it runs. V119-10's evidence gate therefore depends on the global mode being "shadow".
    `intraday` is the pass's v259 snapshot (None under off); the strategy pass gates with it (V259-14)."""
    mode = config.STRATEGY_ALERTS_MODE
    if mode == "off":
        return {"strategy_plans": 0, "strategy_opened": 0,
                "compression_shadow": 0, "compression_rejected": 0,
                "strategy_pullback_volume": 0, "strategy_headroom": 0}
    if not require_confirmation:
        mode = "shadow"
    live_allow = {value.strip() for value in (config.STRATEGY_ALERTS_LIVE_STRATEGIES or "").split(",") if value.strip()}

    def rs_asof(ticker):
        if rs_cache is None or spy_df is None or fresh_data.get(ticker) is None:
            return {}
        pct = rs_factors.rs_percentile(fresh_data[ticker], spy_df, universe_rels=rs_cache.get("rels"))
        sector = sector_of_ticker.get(ticker)
        sector_pct = None
        if sector and sector_etf_frames and etf_symbol_of_sector.get(sector) in sector_etf_frames:
            sector_pct = rs_factors.sector_rs_percentile(
                sector, sector_etf_frames, spy_df,
                sector_of_etf={symbol: name for name, symbol in etf_symbol_of_sector.items()})
        return {"rs_pctile": pct, "sector_pctile": sector_pct,
                "rs_combined": rs_factors.rs_score(pct, sector_pct) if sector_pct is not None else pct}

    def asof_of(ticker):
        # v209/v239: the scan's shock label and regime day ride on every strategy plan's asof.
        return {**rs_asof(ticker), **shock_asof(shock_state), **regime_asof(regime_day)}

    def rs_combined_of(ticker):
        return rs_asof(ticker).get("rs_combined")

    now = datetime.now(timezone.utc)
    compression_of, earnings_of = _compression_hooks(
        now, spy_df, sector_of_ticker, etf_symbol_of_sector, sector_etf_frames)
    result = strategy_pass.run_strategy_pass(
        tickers, fresh_data, now=now, horizons=list(live_horizons()), spy_df=spy_df,
        regimes=regimes, rs_combined_of=rs_combined_of, mode=mode, live_allow=live_allow,
        trade_log=trade_log, plan_store=PlanStore(), asof_of=asof_of,
        compression_of=compression_of, earnings_of=earnings_of,
        shadow_seen=_compression_seen(), intraday=intraday, sector_of=sector_of_ticker,
        account_cfg=load_account_config())
    alerts.extend(result.alerts)
    _record_compression_shadow(result)
    return {"strategy_plans": len(result.plans), "strategy_opened": result.opened,
            "compression_shadow": len(result.compression_shadow),
            "compression_rejected": result.compression_rejected,
            "strategy_pullback_volume": result.pullback_volume,
            "strategy_headroom": result.headroom}


def _compression_seen() -> set:
    """Keys of compression shadow records already on disk; an unreadable log means 'none seen'."""
    from swingbot.core.backtesting import shadow_log
    try:
        return shadow_log.compression_recorded_keys()
    except Exception as exc:    # noqa: BLE001 -- a damaged audit log must never stop a scan or its Discord alerts
        swallowed(log, "scan.compression_seen", exc,
                  "compression shadow log unreadable -- dedup disabled this scan", exc_info=True)
        return set()


def _compression_hooks(now, spy_df, sector_of_ticker, etf_symbol_of_sector, sector_etf_frames):
    """The compression short's live context: market mode from SPY plus the dated sector ETF frame, and a
    typed earnings snapshot per candidate at the scan tier (called only when the raw signal fires;
    in `on` mode it can be up to the 6 h earnings window old)."""
    from swingbot.core.market.events import earnings_snapshot
    from swingbot.core.marketdata.shared.kinds import Asker
    from swingbot.core.scanning import compression_context as cc

    def sector_frame(ticker):
        etf = etf_symbol_of_sector.get(sector_of_ticker.get(ticker)) if sector_of_ticker else None
        return (sector_etf_frames or {}).get(etf)

    def compression_of(ticker, frame):
        return cc.compression_mode_for(frame, spy_df, sector_frame(ticker), now=now)

    return compression_of, lambda ticker: earnings_snapshot(ticker, now=now, asker=Asker.SCAN)


def _record_compression_shadow(result) -> None:
    """Persist the shadow records (own JSONL, never an alert) and log the scan-level reasons by mode."""
    from swingbot.core.backtesting import shadow_log
    for record in result.compression_shadow:
        try:
            shadow_log.append_compression(record)
        except OSError:
            log.warning("compression shadow record not written for %s", record.get("ticker"), exc_info=True)
    if result.compression_shadow or result.compression_rejected:
        log.info("compression short (shadow): %d raw signal(s), %d rejected; reasons by mode %s",
                 len(result.compression_shadow), result.compression_rejected,
                 dict(result.compression_reasons_by_mode))

def _short_now():
    return datetime.now(timezone.utc)


def build_extra_candidates(base_tickers, *, decision_date, snapshot, reference, rejected=None) -> list:
    """SHORT extra-lane candidates for `decision_date`, or [] with a logged reason.

    Pure over its arguments: base_tickers is only read (a symbol the base lane
    scans is never an extra candidate) and no base structure is touched.
    """
    found, reason = extra_candidates(base_tickers, snapshot, reference, rejected)
    if reason is not None:
        log.info("SHORT extra lane skipped for %s: %s", decision_date, reason)
    return found


def _short_reference_id(day, snapshot, rels) -> str:
    digest = hashlib.sha1(
        f"{day}|{snapshot.membership_asof}|{[round(r, 6) for r in rels]}".encode()).hexdigest()
    return f"short-{day}-{digest[:8]}"


def _short_reference(day, snapshot, extra_frames, base_frames, spy_df, now, sector_frames=None):
    """Immutable context for the extra lane; the regime is the completed SPY bar's.

    `sector_frames` (V118-7): a historical replay supplies the as-of sector ETF
    frames it holds; None fetches them (the live scan)."""
    spy_done = _completed(spy_df, now)
    etfs = sorted({etf_for_sector(snapshot.sector_of.get(s)) for s in extra_frames} - {None})
    rels = tuple(build_reference_rels({**base_frames, **extra_frames}, spy_df, now))
    sectors = fetch._fetch_frames(etfs) if sector_frames is None else {
        etf: sector_frames[etf] for etf in etfs if etf in sector_frames}
    return ShortReference(
        frames=extra_frames, spy=spy_df, sector_frames=sectors,
        spy_regime=get_regime(spy_done), reference_rels=rels, now=now,
        reference_id=_short_reference_id(day, snapshot, rels))


# Ensures only one scan (automatic or !check) runs its heavy work at a time --
# without this, an automatic scan and a manual !check could both write to
# trades.json/state.json from different threads simultaneously.
_scan_lock = asyncio.Lock()
class ScanProgress:
    """
    Thread-safe-enough (simple attribute writes under the GIL) progress
    tracker shared between the background scan thread and the async
    Discord layer, so commands like `!check` can show a live % complete
    -- and what's actually happening -- instead of going silent or
    sitting on one static message until the whole scan finishes.
    """
    def __init__(self):
        self.total = 0
        self.done = 0
        self.current_ticker = None
        self.stage = "starting"
        self.qualifying_found = 0     # scenarios that passed every filter so far, pre-dedup
        self.alerts_total = 0          # set once dedup is known, for the "building alerts" phase
        self.alerts_done = 0
        self.funnel = None             # filled in at the very end with the full funnel summary dict
        self.stopped = False           # True if a stop request cut this scan short (see request_stop())
        self.early_alerts = []         # v263: alerts posted early through the outbox (EarlySink.posted itself)
        self.posted_before_kill = []   # v263: tickers posted early before a mid-scan kill engagement
        self.held = 0                  # v263: early plans held back for the end-of-scan pass

    @property
    def pct(self) -> int:
        return round(self.done / self.total * 100) if self.total else 0


def get_regime(regime_df=None):
    """Classify the market regime from a supplied/cached benchmark frame."""
    ticker = config.MARKET_REGIME_TICKER
    try:
        if regime_df is None:
            regime_df = fetch._daily_frame_for(ticker)
        if regime_df is None:
            return None
        return get_market_regime(regime_df, ticker)
    except Exception as e:
        swallowed(log, "scan.get_regime", e, "Could not fetch market regime: %s", e, exc_info=True)
        return None

def _confidence_point_kwargs(conf) -> dict:
    """v146 I1: the two log_trade kwargs carrying the scorer's numeric points.

    Read with a None default: a stand-in `conf` that has no `points` (the
    stats-command placeholder, test doubles) is a trade without factor
    points, which the record spells as None."""
    return {"confidence_points": getattr(conf, "points", None),
            "confidence_unevaluated": getattr(conf, "unevaluated", None)}


def _logged_plan_fields(plan_v2, scenario, level_map, direction: str) -> tuple[list, float]:
    """Attribution and R:R for the exact prices persisted to a trade row."""
    if plan_v2 is None:
        return list(dict.fromkeys(scenario.target_sources)), scenario.risk_reward_ratio

    target_levels = []
    if level_map is not None:
        supports, resistances = level_map
        target_levels = resistances if direction == "bullish" else supports
    sources = []
    for level in target_levels:
        if math.isclose(float(level.price), float(plan_v2.tp1), rel_tol=0.0, abs_tol=1e-8):
            sources.extend(level.sources)
    if not sources:
        sources = ["V2 structural target"]
    risk = abs(float(plan_v2.trigger_price) - float(plan_v2.stop_loss))
    rr = abs(float(plan_v2.tp1) - float(plan_v2.trigger_price)) / risk if risk else 0.0
    return list(dict.fromkeys(sources)), rr


def _scan_tickers() -> list:
    """The base lane's symbols: the watchlist plus any configured universe."""
    tickers = load_watchlist()
    if config.SCAN_UNIVERSE != "watchlist":
        extra = [s for s in universe.universe_symbols(config.SCAN_UNIVERSE)
                 if s not in set(tickers)]
        tickers = tickers + extra
    return tickers


def _size_frame_cache(tickers: list) -> None:
    """v264: size the parsed-frame cache to this scan's symbols (3 per ticker, floor 256)."""
    capacity = data_store.frame_cache_capacity(len(tickers))
    evicted = data_store.set_normalized_frame_cache_capacity(capacity)
    if evicted:
        log.info("Frame cache capacity %d: evicted %d least-recently-used frame(s)", capacity, evicted)


def _analysis_cache() -> tuple[str, "analysis_structure.StructureCache | None"]:
    """ANALYSIS_CACHE and the cache it selects, read once per scan (v245)."""
    mode = analysis_structure.analysis_cache_mode()
    return mode, analysis_structure.cache_for_mode(mode)


_CACHE_COUNTERS = ("cache_hits", "cache_misses", "cache_evictions", "cache_entries")


def _start_analysis_cache() -> tuple[str, "analysis_structure.StructureCache | None"]:
    """The base lane's `_analysis_cache()` at the start of its analysis phase:
    counters and the build timer restart at zero, so the telemetry row reports
    this scan only (v245 V245-12). The SHORT lane keeps `_analysis_cache()`."""
    mode, cache = _analysis_cache()
    if cache is not None:
        cache.reset_counters()
    return mode, cache


def _analysis_prefix_s(cache) -> float:
    """Seconds the analysis phase spent building cache entries; 0.0 without a cache."""
    return round(cache.prefix_build_s, 3) if cache is not None else 0.0


def _cache_summary(mode: str, cache) -> str:
    """The analysis-cache clause of the INFO "Scan pass:" line."""
    if cache is None:
        return f"analysis cache {mode}"
    counts = cache.stats()
    return f"analysis cache {mode}: {counts['cache_hits']} hit(s), {counts['cache_misses']} miss(es)"


def _cache_telemetry(mode: str, cache) -> dict:
    """scan_telemetry fields (v245 V245-12): the mode, the counters since the
    scan start (None without a cache) and the bot's resident memory now."""
    counters = cache.stats() if cache is not None else dict.fromkeys(_CACHE_COUNTERS)
    return {"cache_mode": mode, **counters, "rss_mb": analysis_structure.rss_mb()}


@dataclass
class _AnalysisCtx:
    """The base lane's analysis settings for one scan (v245): the cache mode
    and cache read once, and one clock for every ticker."""
    mode: str
    cache: object
    scan_now: datetime


def _scan_ticker(ticker: str, df, scan_kwargs: dict, ctx: _AnalysisCtx) -> dict:
    """One base-lane `_scan_one` (v245) with the scan's cache and clock. The result
    carries the wall-clock time its frame was analysed (v263: where
    `signal_to_post_s` starts), on a new dict."""
    stats = analyze._scan_one(ticker, df, **scan_kwargs, structure=ctx.cache, now=ctx.scan_now)
    return dict(stats, analysed_at=time.time())


def _hard_filters_snapshot(params: ScanParams | None = None) -> dict:
    """Capture every per-ticker hard filter before worker threads start."""
    if params is None:
        params = ScanParams.from_config()
    return {
        "min_reward_pct": params.min_reward_pct,
        "max_stop_loss_pct": params.max_stop_loss_pct,
        "min_stop_distance_pct": params.min_stop_distance_pct,
        "min_risk_reward_ratio": params.min_risk_reward_ratio,
        "mtf_adjacent_gate": params.mtf_adjacent_gate,
        "confluence_deviation_pct": params.confluence_deviation_pct,
        "confluence_atr_stop_floor": params.confluence_atr_stop_floor,
    }


def _reload_config_before_scan() -> dict:
    """Pick up .env edits saved since the last scan (e.g. via the admin UI).
    This works even without Docker socket / SIGHUP -- settings saved in the
    UI take effect on the next scan.

    config.reload() already logs every changed value (masked for secrets),
    so nothing is logged here; this only applies what a reload alone cannot."""
    changed = auto_reload_if_changed()
    if "LOG_LEVEL" in changed:
        apply_log_level(config.LOG_LEVEL)
    return changed


def _earnings_in_window(ticker: str, max_holding_days: int):
    """Earnings inside the holding window. INFO, not WARNING: it is routine on
    alerts and the explanation already flags it (v111 §4)."""
    try:
        earnings_info = earnings_within_window(ticker, max_holding_days)
    except Exception as e:
        swallowed(log, "scan.earnings_in_window", e, "Earnings check failed for %s: %s", ticker, e,
                  level=logging.DEBUG)
        return None
    if earnings_info:
        log.info("%s has earnings %s (%dd away) inside this trade's holding window -- "
                 "volatility spike risk, will flag in explanation", ticker, *earnings_info)
    else:
        log.debug("%s: no earnings inside the %dd holding window", ticker, max_holding_days)
    return earnings_info


def _persist_plan_v2(plan_v2, alerts=(), requote=None) -> bool:
    """Add the plan to PlanStore; log it as armed only once that succeeded.
    True when stored; False after a logged, non-halting failure (v263: the
    early order then hands the item to the end pass).

    v116: a failed database write is not swallowed. The
    alert for this plan would otherwise post with no plan behind it, so the
    scan stops (session_scan then pauses). Called BEFORE the trade is logged,
    so the halting result has neither a trade nor an alert; `alerts` (those
    already built, each with its trade and plan stored) ride on the halt so
    the caller still posts them.

    v171: `requote` stamps the plan's fetch-to-persist quote age (and counts a
    miss) right before the write.

    v267: stamps `ext_eligible` at issue (issue_gate.stamp_issue).
    """
    _stamp_persist_age(plan_v2, requote)
    issue_gate.stamp_issue(plan_v2)
    try:
        PlanStore().add(plan_v2)
    except Exception as exc:
        if write_failure.halts_issuance(exc):
            raise write_failure.StoreWriteHalt(
                f"plan {plan_v2.plan_id} could not be stored", alerts=alerts) from exc
        log.warning("Failed to persist plan_v2 %s to PlanStore",
                    plan_v2.plan_id, exc_info=True)
        return False
    stream_levels.mark_dirty()
    log_plan_armed(plan_v2)
    return True


class _PlanNotStored(RuntimeError):
    """v263: an early plan write failed without halting. Raised before the
    stub and log_trade, so `_early_failed` hands the item to the end pass,
    which builds it today's way (no trade is ever logged without its alert)."""


def _stamp_persist_age(plan_v2, requote) -> None:
    """v171 D5: the 5 s clock ends here, at the plan write."""
    if requote is None or not requote.enabled:
        return
    plan_v2.quote_age_s = requote.age_at_persist(plan_v2.ticker)


def _trade_quote(requote, ticker: str) -> dict | None:
    """The trade record's `quote` dict, or None with the rebuild off."""
    if requote is None or not requote.enabled:
        return None
    price = requote.price_for(ticker)
    if price is None:
        return None
    return rebuild.quote_record(price, requote.age_at_persist(ticker))


def _attach_item_plan(item, scenario, df, regimes, regime, shock_state=None,
                      regime_day=None, price=None) -> None:
    """Attach the v2 plan for `scenario` at the frame's last bar's regime;
    shared by the merge loop and the v171 pre-post rebuild. `shock_state` is
    the scan's market-shock label (v209), None under MARKET_SHOCK_MODE=off.
    `regime_day` is the pass's RegimeDay (v239), None under BEAR_REGIME_MODE=off.
    `price` (v271) is the price the plan is built at; it moves only the quality
    score's trigger distance, None keeps the frame close."""
    regime2_state = analyze._regime_at(regimes, df.index[-1] if df is not None and len(df) > 0 else None)
    analyze.attach_plan_v2(item, scenario, df,
                           item.result.ticker, item.result.horizon_key,
                           level_map=item.level_map, regime=regime,
                           rs_percentile=item.rs_percentile, breadth=item.breadth,
                           regime2_state=regime2_state, shock_state=shock_state,
                           regime_day=regime_day, price=price)
    if item.plan_v2 is not None:
        item.plan_v2.regime_aligned = not (
            item.htf_info and item.htf_info.get("counter_trend", False)
        )


def _gate_rebuilt(item, outcome, intraday, *, require_confirmation: bool, sector_of):
    """v259: the rebuild replaced the stamped plan -- gate (and re-stamp) the rebuilt one.
    A HOLD revokes the item and its dedup siblings; off or a drop returns the outcome."""
    plan = getattr(item, "plan_v2", None)
    if not outcome.kept or plan is None or intraday is None:
        return outcome
    sector = (sector_of or {}).get(item.result.ticker)
    decision = intraday_scan.gate_plan(plan, intraday, sector=sector)
    item.intraday_decision = decision
    if decision.action != intraday_gate.HOLD:
        return outcome
    _revoke_hold(item, require_confirmation)
    _revoke_cluster_siblings(item, require_confirmation)
    return rebuild.RebuildOutcome(False, decision.reason, outcome.price)


def _rebuild_item(item, price, *, fresh_data, regimes, regime, require_confirmation,
                  shock_state=None, regime_day=None, intraday=None, sector_of=None):
    """v171 D5: rebuild `item` at `price` from the scan's own frame. A drop
    revokes the confirmation, so it consumes no cooldown and no dedup.
    v259: a kept rebuild passes the intraday gate again (`_gate_rebuilt`)."""
    df = fresh_data.get(item.result.ticker)
    outcome = rebuild.rebuild_before_post(
        item, price,
        rescenario=lambda p: analyze.rescenario(item, df, p),
        attach=lambda s: _attach_item_plan(item, s, df, regimes, regime, shock_state,
                                           regime_day, price=price.price))
    if not outcome.kept:
        item.plan_v2_rejected = outcome.reason
        _skip_rejected_plan(item, require_confirmation)
        _revoke_cluster_siblings(item, require_confirmation)
        return outcome
    return _gate_rebuilt(item, outcome, intraday, require_confirmation=require_confirmation,
                         sector_of=sector_of)


def _revoke_cluster_siblings(item, require_confirmation: bool) -> None:
    """The dedup siblings of a dropped representative were confirmed in the
    merge loop and never post either: revoke each, so the drop consumes no
    dedup (before v171 a rejected plan left before dedup and a sibling won)."""
    if not require_confirmation:
        return
    for sib in getattr(item, "cluster_siblings", ()):
        state.revoke_confirmation(sib.result.state_key, sib.result.state_value,
                                  getattr(sib, "previous_confirmed", None))


def _rebuild_stats(requotes) -> dict:
    """The scan telemetry's `rebuild` block, present only with the flag on;
    v263: summed over the per-ticker Requotes of an early scan."""
    group = requotes if isinstance(requotes, list) else [requotes]
    live = [r for r in group if r.enabled]
    if not live:
        return {}
    return {"rebuild": sum_stats(r.stats() for r in live)}


def _kill_inputs(spy_df) -> tuple[float, float]:
    """`(dd_pct, spy_move_pct)` for the kill switch (E47). Reads no ticker
    result, so it may run before analysis."""
    spy_move_pct = 0.0
    if spy_df is not None and len(spy_df) >= 2:
        spy_move_pct = (float(spy_df["Close"].iloc[-1]) / float(spy_df["Close"].iloc[-2]) - 1.0) * 100.0
    equity_points = [bal for _, bal in account_module.get_balance_history_points()]
    dd_pct = throttle.drawdown_pct(equity_points) if equity_points else 0.0
    return dd_pct, spy_move_pct


class _KillWatch:
    """The kill-switch triggers, checked against a running data-quality count.
    Engages at most once per scan; release stays manual. No lock: only one
    thread (the scan thread, or the early path's consumer) ever calls it."""

    def __init__(self, dd_pct: float, spy_move_pct: float, total_tickers: int):
        self.dd_pct = dd_pct
        self.spy_move_pct = spy_move_pct
        self.total = total_tickers
        self.engaged = False

    def check(self, failed_so_far: int) -> str | None:
        """The trigger reason, or None. The fraction is over the whole
        universe, never the tickers seen so far, so a running check crosses
        the limit at the same ticker the end-of-scan value would."""
        data_fail_frac = failed_so_far / self.total if self.total else 0.0
        reason = throttle.check_kill_triggers(self.dd_pct, self.spy_move_pct, data_fail_frac)
        if reason and not self.engaged:
            throttle.set_kill(True, reason)
            log.warning("Kill switch engaged: %s (dd=%.1f%% spy_move=%.1f%% data_fail=%.0f%%)",
                        reason, self.dd_pct, self.spy_move_pct, data_fail_frac * 100.0)
            self.engaged = True
        return reason


def _usable_reversal_price(price) -> bool:
    """A live quote a reversal may settle at: finite and positive."""
    return price is not None and math.isfinite(price) and price > 0


def _settle_reversal(trade_log, existing_trade: dict, live_price: float | None) -> dict | None:
    """Settle the open trade an opposite setup is reversing (v189 A1).

    A trade whose plan never filled is a placeholder for a resting order, not
    a position: plan_links.cancel_if_unfilled cancels the plan and discards
    the placeholder under the plan row lock -- no P&L, no price needed.
    Anything else closes at the live price through close_trade_reversed,
    which re-checks the plan under the same lock (a fill recorded meanwhile
    makes it the real position it is).

    Returns the closed trade, the discarded placeholder (status "discarded"),
    or None when nothing was settled: no usable price for a real position,
    already closed, or the plan row held by another writer (logged; the next
    scan tries again)."""
    plan_id = existing_trade.get("plan_id")
    try:
        if plan_id and plan_links.cancel_if_unfilled(plan_id, "reversed"):
            log.info("%s: reversal cancelled unfilled plan %s; its placeholder booked nothing",
                     existing_trade.get("ticker"), plan_id)
            return dict(existing_trade, status="discarded")
        if not _usable_reversal_price(live_price):
            return None
        return trade_log.close_trade_reversed(existing_trade["id"], live_price)
    except LockTimeout:
        log.info("%s: reversal deferred -- plan %s is locked by another writer",
                 existing_trade.get("ticker"), plan_id)
        return None


def _log_heat_block(ticker: str, enforced_pct: float, add_pct: float, cap_pct: float) -> None:
    """v189 B4: name the ENFORCED heat whenever the portfolio cap flags an
    alert, so the log never reads as headroom the dashboard's risk-of-loss
    figure might suggest."""
    log.info("heat blocked (enforced %.2f%% + %.2f%% > cap %.2f%%) %s",
             enforced_pct, add_pct, cap_pct, ticker)


def _issue_blocked(item, frames: dict, account_cfg: dict, *, trade_log, confirmations=None) -> bool:
    """v267 spec § 3: True when issuing this item's plan would breach portfolio
    or correlated heat with resting plans counted (issue_gate). Then nothing is
    stored or posted, the rejection is logged, and a confirmed setup is revoked
    so it can alert once heat frees (same rule as _skip_rejected_plan). Only an
    item that would store a live v2 plan is gated: a !check snapshot and a
    legacy-engine item keep today's flag-only labels."""
    plan_v2 = getattr(item, "plan_v2", None)
    if not getattr(item, "paper_logged", False) or plan_v2 is None or config.PLAN_ENGINE_V2 != "on":
        return False
    ticker = item.result.ticker
    reason = issue_gate.issue_rejection(
        ticker, frames, account_cfg,
        open_trades=trade_log.get_trades(status="open", limit=None),
        plans=PlanStore().open_plans())
    if reason is None:
        return False
    issue_gate.log_rejection(ticker, reason)
    if confirmations is not None:
        confirmations.revoke_confirmation(item.result.state_key, item.result.state_value,
                                          getattr(item, "previous_confirmed", None))
    return True


def _without_own_row(open_trades: list[dict], item) -> list[dict]:
    """The open-trade rows minus the candidate's own placeholder trade (logged
    just before the `off` order's labels): that row is the candidate itself,
    already counted as `candidate_risk_pct`; counting it again flagged
    gate-passed plans at size 0 (controller decision 2026-12-06). A copy of
    every row when the item has no v2 plan or no plan_id."""
    own = getattr(getattr(item, "plan_v2", None), "plan_id", None)
    return list(open_trades) if own is None else [t for t in open_trades if t.get("plan_id") != own]


def _shock_state_for_pass(**kwargs) -> str | None:
    """v209: the shock pass's label for this scan. run_shock_pass swallows its own
    failures; this wrapper is belt and braces so a raise can never stop the scan
    (LONG issuing unchanged): the pass then stamps no shock_state key."""
    try:
        return shock_scan.run_shock_pass(**kwargs)
    except Exception as exc:
        swallowed(log, "scan.shock.call", exc,
                  "shock pass raised; scanning without a label: %s", exc, exc_info=True)
        return None


def _attach_market_context(fresh_data: dict, spy_df) -> int:
    """P0: stamp every non-empty crawled frame with the ctx_* block, in place.

    v262: the SPY series come from market_context.block_for, computed on the
    first frame and reused for the rest (was once per frame); the output is
    identical bit for bit. A frame whose attach fails keeps its raw frame and
    is logged loudly -- with REGIME_GATES_ENABLED on, entries_for() then
    raises MissingContextError for it, the intended fail-closed path.
    Returns the number of frames stamped."""
    stamped = 0
    for ticker, df in list(fresh_data.items()):
        if df is None or getattr(df, "empty", True):
            continue
        try:
            fresh_data[ticker] = market_context.attach(
                df, spy_df=spy_df, ctx=market_context.block_for(spy_df))
            stamped += 1
        except Exception as exc:
            swallowed(log, "scan.run_scan.market_context", exc,
                      "market_context.attach failed for %s", ticker,
                      level=logging.ERROR, exc_info=True)
    return stamped


@dataclass
class _MergeTally:
    """The merge loop's funnel counters (v263), summed serially after the join."""
    checked: int = 0
    no_entry_point: int = 0
    scenarios_found: int = 0
    fully_qualifying: int = 0
    mtf_misaligned: int = 0   # v33 Task 4: dropped by the adjacent-horizon hard gate
    data_quality_failed: int = 0   # E47: feeds check_kill_triggers' data_fail_frac
    failed_counts: dict = field(default_factory=lambda: {
        "min_reward": 0, "min_stop_distance": 0, "max_stop_distance": 0,
        "min_risk_reward": 0, "min_confluence": 0, "min_confidence": 0, "opex_close_window": 0, "pullback_volume": 0, "headroom": 0,
    })
    conf_level_counts: dict = field(default_factory=dict)   # {1..5: number of scenarios scored at that level}
    filtered_by_confirmation: int = 0
    filtered_by_rr: int = 0  # v31 Task 6: no level cleared MIN_RISK_REWARD_RATIO (plan_v2_rejected)
    rs_blocked: int = 0   # v34 Task 6: dropped by the relative-strength gate
    newly_closed: list = field(default_factory=list)
    near_close_warnings: list = field(default_factory=list)

    def add_ticker(self, per_ticker: dict) -> None:
        """Fold one ticker's `_scan_one` stats into the totals."""
        self.newly_closed.extend(per_ticker["newly_closed"])
        self.near_close_warnings.extend(per_ticker["near_close_warnings"])
        self.checked += per_ticker["checked"]
        self.no_entry_point += per_ticker["no_entry_point"]
        self.scenarios_found += per_ticker["scenarios_found"]
        self.fully_qualifying += per_ticker["fully_qualifying"]
        self.mtf_misaligned += per_ticker["mtf_misaligned"]
        if per_ticker.get("data_quality_failed"):
            self.data_quality_failed += 1
        for key, count in per_ticker["failed_counts"].items():
            self.failed_counts[key] += count
        for level, count in per_ticker["conf_level_counts"].items():
            self.conf_level_counts[level] = self.conf_level_counts.get(level, 0) + count


@dataclass(frozen=True)
class _MergeCtx:
    """The scan-wide inputs the merge loop reads for every item (v263)."""
    require_confirmation: bool
    fresh_data: dict
    spy_df: object
    breadth: float | None
    regimes: object
    regime: object
    shock_state: str | None
    regime_day: object
    sector_of_ticker: dict
    etf_symbol_of_sector: dict
    sector_etf_frames: dict
    funnel: object
    intraday: object = None   # v259: the pass's intraday snapshot, None when off


def _confirmed(item, tally: _MergeTally) -> bool:
    """The confirmation gate of an automatic scan: True once the item may go on."""
    # Automatic background scan: only debounce-track (and
    # eventually post) a scenario once EVERY requirement is
    # met -- `!check` (require_confirmation=False) also only
    # POSTS fully-qualifying scenarios (see the alert-
    # building loop below), it just skips the confirmation
    # debounce below since it's a one-off on-demand look,
    # not a repeating alert. A scenario that isn't all_ok
    # never reaches state.confirm_or_update at all -- same as
    # the old inline loop, which never even built it.
    if not item.all_requirements_met:
        return False
    item.previous_confirmed = state.confirmed_value(item.result.state_key)
    confirmed = state.confirm_or_update(
        item.result.state_key, item.result.state_value,
        required_confirmations=config.SIGNAL_CONFIRMATION_SCANS,
    )
    if not confirmed:
        tally.filtered_by_confirmation += 1
        log.debug("%s (%s, %s): awaiting confirmation (needs %d consecutive scans)",
                   item.result.ticker, item.result.horizon_key, item.result.trend,
                   config.SIGNAL_CONFIRMATION_SCANS)
        return False
    return True


def _rs_blocked(item, ctx: _MergeCtx, tally: _MergeTally) -> bool:
    """The relative-strength gate: True after recording a block."""
    # Relative-strength gate (v34 Task 6): drop this scenario before
    # confidence scoring (attach_plan_v2 below) if the ticker isn't a
    # relative laggard for a bearish setup, using item.rs_combined
    # (the 70% ticker / 30% sector blend from _apply_sector_rs just
    # above) -- NOT the bare ticker-only rs_percentile. In practice
    # only bearish setups are gated: RS_LEADER_PERCENTILE ships at 0
    # and a percentile is never negative, so rs_verdict()'s bullish
    # branch always passes (v34 Task 7 measured a bullish gate
    # NEGATIVE at every threshold). rs_verdict() already returns
    # "exempt" (never "block") for RS-ineligible symbols (FX, futures,
    # indices, crypto) and when the RS benchmark itself failed to
    # compute this scan (rs_combined is None, a scan-wide SPY/RS-cache
    # failure); only a genuine "block" verdict drops the scenario here.
    # Known gap (final-review Finding 2): this rs_available signal is
    # structurally blind to the PER-TICKER case -- a ticker with too
    # little history gets rs_percentile()'s synthetic 50.0 sentinel
    # (edge/factors.py), which reaches here as an *available* reading
    # indistinguishable from a genuine median, so it's judged as one.
    # See docs/strategy/strategy-gates.md's RS gate section for the full writeup; not
    # fixed here because it's a decision-making behavior change the
    # v34 VALIDATION run never measured. Default ON (config.RS_GATE)
    # since v34 Task 8's one-shot VALIDATION PASS -- 48.50% -> 49.66%
    # win rate for a 4.07% alert-volume cut, on OVERLAPPING intervals,
    # so this is a measured small improvement and not a demonstrated
    # edge (docs/superpowers/plans/implemented/v34-train-preregistration.md).
    if config.RS_GATE:
        rs_result = rs_verdict(
            item.result.ticker, item.result.trend,
            item.rs_combined if item.rs_combined is not None else 50.0,
            rs_available=item.rs_combined is not None,
        )
        if rs_result["status"] == "block":
            log.debug("%s %s dropped by RS gate: %s", item.result.ticker,
                      item.result.trend, rs_result["reason"])
            tally.rs_blocked += 1
            ctx.funnel.record_item(item, "rs", "rs_blocked")
            rejection_recorder.record_item_block(item, ctx.fresh_data, "rs", "rs_blocked",
                                                 source="confluence")
            return True
    return False


def _attach_merged_plan(item, ctx: _MergeCtx, tally: _MergeTally) -> bool:
    """Attach the v2 plan to a surviving item: False when the plan was rejected."""
    # Deferred from _scan_one (fix for a task-review finding): only
    # build the v2 plan for a scenario that actually survives the
    # confirmation gate above, matching the pre-parallelization
    # timing exactly -- a still-debouncing scenario no longer pays
    # for plan construction on every scan pass.
    _attach_item_plan(item, item.plan, ctx.fresh_data.get(item.result.ticker),
                      ctx.regimes, ctx.regime, shock_state=ctx.shock_state,
                      regime_day=ctx.regime_day, price=item.scan_price)
    if (config.PLAN_ENGINE_V2 == "on"
            and getattr(item, "plan_v2_rejected", None)):
        tally.filtered_by_rr += 1
        ctx.funnel.record_item(item, "plan", item.plan_v2_rejected)
        _skip_rejected_plan(item, ctx.require_confirmation)
        rejection_recorder.record_item_block(item, ctx.fresh_data, "plan_rejected",
                                             item.plan_v2_rejected, source="confluence")
        return False          # never reaches scan_items -> never alerts
    ctx.funnel.record_item(item, "plan")
    return True


def _merge_item(item, ctx: _MergeCtx, tally: _MergeTally) -> bool:
    """One item of the merge loop: True when it goes on to the intraday keep step."""
    if ctx.require_confirmation and not _confirmed(item, tally):
        return False
    # item.rs_percentile is already set (Task E37 wiring fix requires
    # it be available before attach_plan_v2 below, for quality
    # scoring) -- _scan_one computed it once per ticker (rs_pctile,
    # the same rs_cache/spy_df, identical for every item from that
    # ticker regardless of horizon/scenario) and stamped it onto
    # every ScanItem it built, so recomputing rs_percentile() here --
    # an O(universe size) pass over rs_cache["rels"] -- for every
    # surviving item was pure redundant work (v56).
    # Sector RS (v34 Task 5): combine into item.rs_combined right
    # after rs_percentile above, same "before attach_plan_v2" timing
    # for the same reason -- so quality scoring/plan building could
    # see it if a later task wires it in. Never blocks: an unknown
    # sector or missing ETF frame falls back to rs_percentile alone.
    analyze._apply_sector_rs(item, item.result.ticker, ctx.sector_of_ticker,
                             ctx.etf_symbol_of_sector, ctx.sector_etf_frames, ctx.spy_df)
    item.breadth = ctx.breadth  # Task E28: one scan-wide reading, same for every item
    if _rs_blocked(item, ctx, tally):
        return False
    ctx.funnel.record_item(item, "rs")
    if item.all_requirements_met:
        return _attach_merged_plan(item, ctx, tally)
    return True


def _merge_ticker(per_ticker: dict | None, ctx: _MergeCtx, tally: _MergeTally) -> list:
    """One ticker's slot of the merge loop (v263: shared by the end-of-scan
    loop and the early-post consumer). Folds its counters into `tally` and
    returns the items that reach scan_items, each stamped with the result's
    `analysed_at`. A None slot (map_tickers already logged the exception)
    contributes nothing."""
    if per_ticker is None:
        # map_tickers()'s own error-isolation contract: an exception
        # inside _scan_one for this ticker was already logged there
        # (log.exception, inside map_tickers' safe() wrapper) --
        # treat it exactly like "this ticker contributed nothing",
        # never let one bad ticker's None slot crash the merge.
        return []
    ctx.funnel.merge(per_ticker.get("funnel_events", ()))
    tally.add_ticker(per_ticker)
    kept: list = []
    for item in per_ticker["items"]:
        if _merge_item(item, ctx, tally):
            _keep_unless_held(kept, item, ctx.intraday, funnel=ctx.funnel,
                              require_confirmation=ctx.require_confirmation,
                              sector_of=ctx.sector_of_ticker)
    for item in kept:
        item.analysed_at = per_ticker.get("analysed_at")
    return kept


# ---------------------------------------------------------------------------
# Alert loop body (v263): one item at a time, shared by the end-of-scan pass
# and the early-post consumer.
# ---------------------------------------------------------------------------

ALERT_OUTCOMES = ("alerted", "skipped", "held", "suppressed")


@dataclass
class _AlertPass:
    """The scan-wide state the alert loop body reads and the counters it bumps."""
    trade_log: object
    fresh_data: dict
    spy_df: object
    regimes: object
    regime: object
    require_confirmation: bool
    shock_state: object
    regime_day: object
    account_cfg: dict
    progress: object
    funnel: object
    alerts: list
    skipped_already_open: int = 0
    reversed_count: int = 0
    # v263 early order: the reduced heat cap (% of balance; None = full cap,
    # no hold), ticker -> conf.score of plans posted early this scan, one
    # row per suppression, and the outbox sink (None = today's order).
    reserve_cap_pct: float | None = None
    posted: dict = field(default_factory=dict)
    suppressed: list = field(default_factory=list)
    sink: "early_post.EarlySink | None" = None
    # v273 simple-first: the scan's alert finisher (None = ALERT_SIMPLE_FIRST
    # off, or no early order). Set by _analyse; only _build_alert reads it.
    finisher: "early_post.AlertFinisher | None" = None
    # v259 inputs of the pre-post rebuild (_rebuild_fn): the pass's intraday
    # snapshot and the ticker -> sector map.
    intraday: object = None
    sector_of: dict = field(default_factory=dict)


def _early_order(item, ap: _AlertPass) -> bool:
    """v263: labels before persist, outbox before log_trade -- only with a sink
    (scheduled early-post scan) and a plan the outbox row can name."""
    return ap.sink is not None and _live_plan(item) is not None


def _posted_conflict(cluster_chk: dict, ap: _AlertPass) -> tuple[str, float] | None:
    """The highest-scored cluster member posted earlier this scan, if any."""
    posted = [t for t in cluster_chk.get("cluster", ()) if t in ap.posted]
    if not posted:
        return None
    by = max(posted, key=ap.posted.__getitem__)
    return by, ap.posted[by]


def _note_analysed(item, plan_v2) -> None:
    """Register the persisted plan's analysis time (v263 latency telemetry)."""
    at = getattr(item, "analysed_at", None)
    if plan_v2 is not None and at is not None:
        scan_events.note_analysed(plan_v2.plan_id, at)


def _log_reserve_hold(ticker: str, enforced_pct: float, add_pct: float,
                      reserve_cap_pct: float, score) -> None:
    """v263: name the ENFORCED heat and the reduced cap whenever an early
    post is held back for the end-of-scan pass."""
    log.info("heat reserve hold (enforced %.2f%% + %.2f%% > reserve cap %.2f%%) %s score=%s",
             enforced_pct, add_pct, reserve_cap_pct, ticker, score)


def _suppress(item, ap: _AlertPass, by_ticker: str, by_score: float) -> str:
    """Drop a cluster sibling of a plan posted earlier this scan: revoke it and
    its dedup siblings (as a rebuild drop does), record and emit the row."""
    result, score = item.result, item.conf.score
    log.info("%s (%s, %s): suppressed -- cluster conflict with %s posted this scan (score %s vs %s)",
             result.ticker, result.horizon_key, result.trend, by_ticker, score, by_score)
    item.plan_v2_rejected = "cluster_suppressed"
    _skip_rejected_plan(item, ap.require_confirmation)
    _revoke_cluster_siblings(item, ap.require_confirmation)
    row = {"ticker": result.ticker, "by_ticker": by_ticker, "score": score, "by_score": by_score}
    ap.suppressed.append(row)
    events.emit("alert.suppressed", **row)
    return "suppressed"


def _hand_over(item, ap: _AlertPass, alert: tuple, event_id: str | None) -> None:
    """Queue the alert for the end-of-scan send, or (early order) fill its
    outbox row and mark the ticker posted."""
    if event_id is None:
        ap.alerts.append(alert)
        return
    result = item.result
    ap.sink.fill(event_id, alert)
    alert_timing.log_queued(item)
    ap.posted[result.ticker] = item.conf.score
    log.info("early post: %s (%s, %s) score=%s",
             result.ticker, result.horizon_key, result.trend, item.conf.score)


def _hand_over_simple(item, ap: _AlertPass, simple_embed, event_id: str) -> None:
    """v273: store the simple alert on its outbox row (due at once) and mark the
    ticker posted, so MAX_ALERTS_PER_SCAN and cluster suppression count it from
    here. A storage error halts before any render is submitted; the stub's hold
    posts the fallback embed."""
    result = item.result
    ap.sink.fill_simple(event_id, simple_embed, item.plan_v2)
    alert_timing.log_queued(item)
    ap.posted[result.ticker] = item.conf.score
    log.info("early post (simple first): %s (%s, %s) score=%s",
             result.ticker, result.horizon_key, result.trend, item.conf.score)


def _already_open(item, ap: _AlertPass) -> bool:
    """True when the ticker already carries an open trade that was not reversed."""
    result = item.result
    # ONE open trade per ticker, full stop -- no matter the strategy,
    # horizon, entry price or direction. The old guard was scoped to a
    # matching direction plus near-identical levels, so a different
    # strategy/horizon or a far enough entry still logged a second
    # position, and an opposite-direction trade was never blocked at all
    # (one ticker could carry a long AND a short).
    existing_trade = ap.trade_log.open_trade_for_ticker(result.ticker)
    already_open = existing_trade is not None

    # ...unless the opposite setup has taken over. Then close the old
    # trade early at the live price rather than let it ride to its stop,
    # and let the inverse through the normal opening path below. Guarded
    # by cooldown / minimum hold / confidence margin / daily cap --
    # see core/reversal.py. Automatic scans only: `!check` is an
    # on-demand snapshot and must never mutate positions.
    if already_open and ap.require_confirmation and result.trend != existing_trade["direction"]:
        already_open = not _try_reversal(item, ap, existing_trade)
    return already_open


def _try_reversal(item, ap: _AlertPass, existing_trade: dict) -> bool:
    """Settle `existing_trade` for an approved opposite setup; True when settled."""
    result, conf = item.result, item.conf
    decision = evaluate_reversal(
        existing_trade, result.trend, conf.score,
        now=datetime.now(timezone.utc),
        recent_flips=reversals_for_ticker(
            ap.trade_log.ticker_trades(result.ticker), result.ticker),
        enabled=config.REVERSAL_ENABLED,
        min_hold_hours=config.REVERSAL_MIN_HOLD_HOURS,
        cooldown_hours=config.REVERSAL_COOLDOWN_HOURS,
        min_conf_margin=config.REVERSAL_MIN_CONF_MARGIN,
        max_per_day=config.REVERSAL_MAX_PER_DAY,
    )
    if decision.allowed and item.all_requirements_met:
        # No df in scope this deep in the alert loop; this is the same
        # live-quote call the scan already uses for SL/TP checks. Only
        # runs when a flip is otherwise approved, so it costs one quote
        # on a genuinely rare path, not one per scanned ticker.
        live_price = fetch.get_current_price(result.ticker, allow_stale=False)
        closed = _settle_reversal(ap.trade_log, existing_trade, live_price)
        if closed is not None:
            ap.reversed_count += 1
            log.info("%s: reversed %s -> %s at %s (%s)",
                     result.ticker, existing_trade["direction"],
                     result.trend, live_price, decision.reason)
            return True
    else:
        log.debug("%s: opposite %s setup not reversing -- %s",
                  result.ticker, result.trend, decision.reason)
    return False


def _alert_frame(ticker: str, fresh_data: dict):
    """The frame the alert charts from: the scan's own, else one fetch."""
    # Reuse the frame this scan already crawled. A cache miss here is
    # advisory (it only costs the alert its chart), so a transient fetch
    # failure must not discard alerts that are otherwise ready to post.
    df = fresh_data.get(ticker)
    if df is None:
        try:
            df = fetch.get_daily_data(ticker, period=config.DEFAULT_HISTORY_PERIOD)
        except Exception as exc:
            swallowed(log, "scan.run_scan.chart_data", exc,
                      "Could not fetch chart data for %s; posting without chart: %s",
                      ticker, exc, exc_info=True)
    return df


def _alert_explanation(item) -> tuple[dict, str]:
    """Log the entry line; return the horizon and the alert's explanation."""
    result, plan, conf = item.result, item.plan, item.conf
    log.info(
        "%s %s (%s): entry=%.2f stop=%.2f target1=%.2f (+%.1f%%)%s conf=Lv%d(%d/100) all_requirements_met=%s",
        result.ticker, result.strategy, result.horizon_key,
        plan.entry, plan.stop_loss, plan.take_profit, plan.target_distance_pct,
        f" target2={plan.target2_price:.2f}(+{plan.target2_distance_pct:.1f}%%)" if plan.target2_price else "",
        conf.level, conf.score, item.all_requirements_met,
    )

    h = HORIZONS[result.horizon_key]

    earnings_info = _earnings_in_window(result.ticker, h["max_holding_days"])

    macro_events = get_market_events(h["max_holding_days"])
    if macro_events:
        preview = ", ".join(f"{e.name} {e.date}" for e in macro_events[:4])
        more = f" (+{len(macro_events)-4} more)" if len(macro_events) > 4 else ""
        log.info("%d macro event(s) inside %s's holding window: %s%s",
                  len(macro_events), result.ticker, preview, more)

    explanation = build_explanation(
        result, earnings_info=earnings_info,
        target_confluence=item.target_confluence, stop_confluence=item.stop_confluence,
        confirmed_by=item.combined_from,
        # Same cutover gate as plan_numbers_for_display/v2_priced elsewhere:
        # in "shadow" mode item.plan_v2 exists but isn't the priced plan,
        # so the wording must not describe it either.
        plan=item.plan_v2 if config.PLAN_ENGINE_V2 == "on" else None,
    )
    return h, explanation


def _live_plan(item):
    """The v2 plan when it is the live, priced one; None in shadow/off."""
    # v2 plan pedigree (tier/badge/quality/source) rides along with
    # plan_id -- same cutover guard: only a live "on" plan is real
    # pedigree, "shadow"/"off" trades log as legacy (None) rows.
    return (item.plan_v2
            if config.PLAN_ENGINE_V2 == "on" and item.plan_v2 is not None
            else None)


def _fit_stored_trendline(item, df, h) -> dict | None:
    """The trendline fit stored on the trade, or None (no frame, or failed)."""
    result, plan = item.result, item.plan
    # Fit the trendline ONCE, here, against the frame the decision was
    # made on, and store it on the trade. The PNG and the chart
    # endpoint both read this; neither fits again.
    #
    # The two arguments match generate_trade_chart()'s own call
    # (trade_chart.py:268) exactly -- the horizon's fib_lookback, and
    # the ENTRY price rather than the last close. A fit taken with
    # different arguments would be a different line from the one the
    # PNG draws, which is the whole failure this consolidation exists
    # to end.
    if df is None:
        return None
    try:
        return fit_trendline(
            df,
            lookback=h.get("fib_lookback", DEFAULT_TRENDLINE_LOOKBACK_DAYS),
            current_price=plan.entry,
            is_bull=result.trend == "bullish",
        )
    except Exception as exc:
        swallowed(log, "scan.run_scan.trendline_fit", exc,
                  "Trendline fit failed for %s (%s) -- trade stores no fit",
                  result.ticker, result.horizon_key, exc_info=True)
        return None


def _record_paper_trade(item, ap: _AlertPass, requote, df, h, explanation, nums,
                        already_open, *, early: bool = False
                        ) -> tuple[str | None, dict | None, str | None]:
    """Decide, persist and log the paper trade; return (trade_id,
    trendline_fit, event_id). On the early order the outbox stub is written
    after the plan and before log_trade, so a halting stub logs no trade."""
    result = item.result
    # v81: ticket PLACE / DO NOT PLACE mirrors this exact decision.
    item.paper_logged, item.not_logged_reason = paper_trade_decision(item, already_open)
    ap.funnel.record_decision(item)
    if not item.paper_logged:
        # Both stay None: the chart is rendered further down for EVERY
        # alert -- including the snapshot ones that log no trade.
        log.info("%s (%s) already has an open trade -- not logging a duplicate", result.ticker, result.horizon_key)
        return None, None, None
    plan_v2 = _live_plan(item)
    # Read before the fit and the plan write, as the loop always did: a raise
    # here must leave no stored plan without a trade and an alert.
    logged_fields = _logged_plan_fields(plan_v2, item.plan, item.level_map, result.trend)
    trendline_fit = _fit_stored_trendline(item, df, h)
    alert_timing.stamp(item, "fitted")

    if plan_v2 is not None:
        # Task-review fix: attach_plan_v2() builds the plan and the
        # scanning loop uses it for the alert/chart/trade-log row below,
        # but nothing previously persisted it into PlanStore -- the one
        # store the admin Plans page and the intraday PlanManager
        # (INTRADAY_MANAGER_V2) both read from. Without this, plans.json
        # never gained an entry: the Plans page stayed at 0/0/0 forever
        # and the intraday manager's poll() had nothing to ever act on.
        # v116: BEFORE log_trade, so a halting plan write leaves no
        # trade without an alert (earlier results ride on the halt).
        if not _persist_plan_v2(plan_v2, ap.alerts, requote) and early:
            raise _PlanNotStored(f"plan {plan_v2.plan_id} was not stored")
        item.stored_plan_id = plan_v2.plan_id   # v263: an early failure past here is never retried
        _note_analysed(item, plan_v2)
    event_id = ap.sink.stub(plan_v2, getattr(item, "analysed_at", None)) if early else None
    alert_timing.stamp(item, "planned")

    trade_id = _log_paper_trade(item, ap, requote, plan_v2, explanation, nums, trendline_fit,
                                logged_fields)
    alert_timing.stamp(item, "logged")
    if early:
        item.early_trade_id = trade_id   # v263: _early_failed keeps a plan with a trade
    log.info("Logged new paper trade %s for %s", trade_id, result.ticker)
    return trade_id, trendline_fit, event_id


def _log_paper_trade(item, ap: _AlertPass, requote, plan_v2, explanation, nums,
                     trendline_fit, logged_fields: tuple) -> str:
    """The `log_trade` call for one alert; returns the trade id.
    `logged_fields` is `_logged_plan_fields`' (target_sources, rr), read by
    the caller before the plan write."""
    result, plan, conf = item.result, item.plan, item.conf
    logged_target_sources, logged_rr = logged_fields
    return ap.trade_log.log_trade(
        ticker=result.ticker, strategy=result.strategy, horizon_key=result.horizon_key,
        direction=result.trend, confidence_level=conf.level, confidence_label=conf.label,
        entry=nums["entry"], stop_loss=nums["stop_loss"], take_profit=nums["take_profit"],
        target2=nums["target2"],
        confidence_score=conf.score, confidence_breakdown=conf.breakdown,
        target_sources=logged_target_sources,
        stop_sources=list(dict.fromkeys(plan.stop_sources)),
        target2_sources=list(dict.fromkeys(plan.target2_sources)) if plan.target2_sources else [],
        risk_reward_ratio=logged_rr,
        explanation=explanation,
        confirmed_by=item.combined_from,
        plan_id=plan_v2.plan_id if plan_v2 is not None else None,
        badge=plan_v2.badge if plan_v2 is not None else None,
        quality_score=plan_v2.quality_score if plan_v2 is not None else None,
        source=plan_v2.source if plan_v2 is not None else None,
        trendline_fit=trendline_fit,
        cohort_label=plan_v2.cohort_label if plan_v2 is not None else None,
        cohort_stats=plan_v2.cohort_stats if plan_v2 is not None else None,
        risk_features=plan_v2.risk_features if plan_v2 is not None else None,
        entry_context=plan_v2.entry_context if plan_v2 is not None else None,
        gap_sizing=getattr(plan_v2, "gap_sizing", None),
        risk_notice=getattr(plan_v2, "risk_notice", None),
        **_confidence_point_kwargs(conf),
        quote=_trade_quote(requote, result.ticker),
    )


def _open_count_warning(ap: _AlertPass) -> str | None:
    """The embed's open-position warning, or None under the limit."""
    open_count = ap.trade_log.open_count()
    max_open = ap.account_cfg.get("max_open_positions", 5)
    warning = None
    if open_count >= max_open:
        warning = f"{open_count} paper trades already open (limit {max_open}) — consider skipping new size here."
    return warning


def _chart_job(item, ap: _AlertPass, df, h, nums, trade_id,
               trendline_fit) -> "chart_worker.ChartJob | None":
    """v273: the alert's render call as data; None without a frame.

    Exactly the call `_render_alert_chart` used to make in-thread. The decision
    chart's context is built here, in the bot, so the job never carries
    `ap.fresh_data` or `ap.spy_df` (a spawned worker never needs them).
    """
    if df is None:
        return None
    result, plan = item.result, item.plan
    chart_filename = f"{result.ticker}_{trade_id or 'snapshot'}.png"
    if config.DECISION_CHART_ENABLED and item.plan_v2 is not None:
        # One-pager decision chart (Task E67): only when a v2 plan
        # exists -- render_decision_chart reads TradePlanV2's own
        # field names (trigger_price/tp1/tp2/...), which the legacy
        # `plan` object here does not share. Flag off, or no v2
        # plan yet, leaves the legacy path below byte-for-byte
        # unchanged. It writes {ticker}_decision.png; chart_filename
        # keeps the alert's own name, as before v273.
        ctx = analyze.build_decision_context(item, ap.fresh_data, ap.spy_df)
        return chart_worker.ChartJob(render_decision_chart,
                                     (result.ticker, df, item.plan_v2, ctx, config.TRADE_CHART_DIR),
                                     {}, result.ticker, chart_filename)
    kwargs = dict(
        filename=chart_filename,
        currency_symbol=get_currency_symbol(result.ticker, config.CURRENCY_SYMBOL), target2=nums["target2"],
        trendline_lookback=h.get("fib_lookback", DEFAULT_TRENDLINE_LOOKBACK_DAYS),
        target_sources=list(dict.fromkeys(plan.target_sources)),
        stop_sources=list(dict.fromkeys(plan.stop_sources)),
        horizon=h,
        market_price=plan.market_price,
        # The fit taken above, drawn rather than recomputed. This
        # is the point of storing it: the PNG and the chart
        # endpoint now read the same numbers. None here (fit
        # failed, or no line exists) simply restores the old
        # behaviour of fitting inline.
        trendline_fit=trendline_fit,
    )
    args = (result.ticker, df, nums["entry"], nums["stop_loss"], nums["take_profit"], result.trend,
            result.strategy, result.horizon_label, config.TRADE_CHART_DIR)
    return chart_worker.ChartJob(generate_trade_chart, args, kwargs, result.ticker, chart_filename)


def _render_alert_chart(item, ap: _AlertPass, df, h, nums, trade_id,
                        trendline_fit) -> tuple[str | None, str | None]:
    """Render the alert's PNG; return (chart_path, chart_filename), Nones on failure."""
    ticker = item.result.ticker
    log.debug("%s: generating trade chart (%s)", ticker, f"{ticker}_{trade_id or 'snapshot'}.png")
    try:
        chart_path, chart_filename = None, None
        job = _chart_job(item, ap, df, h, nums, trade_id, trendline_fit)
        if job is not None:
            outcome = chart_worker.render(job)   # v273: in the worker when CHART_RENDER_PROCESS=on
            chart_path, chart_filename = outcome.chart_path, outcome.chart_filename
        log.info("Chart generated for %s -> %s", ticker, chart_filename)
    except Exception as e:
        swallowed(log, "scan.run_scan.trade_chart", e,
                  "Could not generate trade chart for %s: %s", ticker, e, exc_info=True)
        chart_path, chart_filename = None, None
    return chart_path, chart_filename


def _full_alert_builder(item, explanation, perf_stats, warning) -> Callable:
    """The full alert as a function of its chart (v273): `build(chart_path,
    chart_filename)` returns the 4-tuple `_hand_over` and `EarlySink.fill_full`
    take. The switch-off path calls it inline right after the render, as before;
    the simple-first path calls it on the alert-finisher thread, which reads
    `item` only after the consumer is done with it."""
    def build(chart_path, chart_filename) -> tuple:
        embed = build_embed(item, explanation, perf_stats, warning, chart_filename,
                            htf_info=item.htf_info, layout=config.ALERT_EMBED_LAYOUT)
        lane_overlap.append_overlap_field(embed, item.result.ticker)   # v144: display only
        # 4th element: the stripped-down text mirror for
        # DISCORD_CHANNEL_TRADES_SIMPLE_ID. Built here, alongside the embed,
        # because this is the only frame where the full `item` (result, conf,
        # legacy plan AND plan_v2) is in scope -- the alert tuple itself only
        # carries plan_v2. Rendered unconditionally and cheaply (string
        # formatting, no chart); _send_alerts decides whether a simple channel
        # is configured to receive it.
        return (embed, chart_path, item.plan_v2, build_simple_alert(item))
    return build


def _alert_builder(item, ap: _AlertPass, explanation) -> Callable:
    """`_full_alert_builder` with the track record and the open-count warning
    read now. Both read the whole trade table, so the simple-first order calls
    this only after the simple alert is stored."""
    perf_stats = ap.trade_log.get_stats(item.conf.level)
    return _full_alert_builder(item, explanation, perf_stats, _open_count_warning(ap))


class _NoChart:
    """The render handle of an alert without a chart (no frame, or no job)."""

    def result(self) -> "chart_worker.RenderOutcome":
        return chart_worker.RenderOutcome(None, None, chart_worker.stages())


def _simple_first(ap: _AlertPass, event_id: str | None) -> bool:
    """v273: the simple-first order -- an early-order outbox row on a scan
    whose finisher runs (ALERT_SIMPLE_FIRST=on, read once in _analyse)."""
    return event_id is not None and ap.finisher is not None


def _safe_chart_job(item, ap: _AlertPass, df, h, nums, trade_id, trendline_fit):
    """`_chart_job`, or None when building it raised (the decision context):
    the full alert then posts without a chart, as the in-thread path does."""
    try:
        return _chart_job(item, ap, df, h, nums, trade_id, trendline_fit)
    except Exception as exc:
        swallowed(log, "scan.run_scan.chart_job", exc,
                  "Could not prepare the trade chart for %s: %s", item.result.ticker, exc,
                  exc_info=True)
        return None


def _queue_full_alert(item, ap: _AlertPass, job, event_id: str, build) -> None:
    """v273: submit the render (returns at once) and hand the full part to the
    alert finisher; the consumer never waits on the chart."""
    handle = _NoChart() if job is None else chart_worker.submit(job)
    ap.finisher.submit(early_post.FullJob(event_id, item.result.ticker, handle, build))


def _issue_simple_first(item, ap: _AlertPass, chart_args: tuple, event_id: str,
                        explanation) -> None:
    """v273 consumer side, after the trade is logged: store the simple alert,
    then queue the chart and the full alert. Labels already ran (the early
    order), so nothing between the two posts can withdraw the alert."""
    _hand_over_simple(item, ap, build_simple_alert(item), event_id)
    _intraday_annotation(item)   # full embed only; mutates item: before the finisher
    build = _alert_builder(item, ap, explanation)
    _queue_full_alert(item, ap, _safe_chart_job(item, ap, *chart_args), event_id, build)


def _apply_alert_labels(item, ap: _AlertPass, *, early: bool = False) -> str | None:
    """Flag (never hide) the heat, cluster and kill-switch blocks on the item.
    On the early order (v263) this runs before persist, so the candidate's
    risk is counted once, and it may return "held" (heat over the reserve
    cap) or "suppressed" (cluster sibling of a plan posted this scan); the
    `off` order calls it after log_trade and it always returns None.
    v267 stops counting the candidate's own placeholder row
    (_without_own_row), so a plan the issue gate passed is never flagged
    by itself."""
    result = item.result
    account_cfg = ap.account_cfg
    # Portfolio heat cap (Edge plan E7): flagged, never hidden -- the
    # alert still posts, labeled, with build_embed showing suggested
    # size 0, so the operator always sees what the cap cost them.
    # open_trades re-read per item (not once per scan) so heat from
    # trades logged earlier in THIS same scan pass is accounted for.
    open_trades = _without_own_row(ap.trade_log.get_trades(status="open", limit=None), item)
    heat_chk = heat_mod.heat_check(open_trades, account_cfg.get("balance", 0.0),
                                   candidate_risk_pct=account_cfg.get("risk_pct", 1.0),
                                   cap_pct=ap.reserve_cap_pct if early else None)
    if not heat_chk["allowed"]:
        if early and ap.reserve_cap_pct is not None:
            # v263: an early post may not dip into the reserve -- hold it,
            # unlabelled and still confirmed, for the end-of-scan pass.
            _log_reserve_hold(result.ticker, heat_chk["open_heat"],
                              account_cfg.get("risk_pct", 1.0), ap.reserve_cap_pct,
                              item.conf.score)
            return "held"
        item.heat_blocked = heat_chk
        _log_heat_block(result.ticker, heat_chk["open_heat"],
                        account_cfg.get("risk_pct", 1.0), heat_chk["cap"])

    # Correlation-aware cluster cap (Edge plan E8): same flagged-not-
    # hidden pattern as E7. `dfs` reuses `fresh_data` -- every ticker's
    # OHLCV was already crawled once at the top of this scan pass (see
    # _crawl_latest_data's docstring: analysis code never re-fetches
    # its own data) -- so this costs zero extra network calls.
    # `sectors` stays None until the universe file (E13) lands with
    # sector tags; until then this only ever uses price correlation.
    cluster_exp = corr_mod.cluster_exposure(open_trades, result.ticker, ap.fresh_data,
                                            account_cfg.get("balance", 0.0))
    cluster_chk = corr_mod.cluster_check(cluster_exp, account_cfg.get("risk_pct", 1.0))
    if not cluster_chk["allowed"]:
        conflict = _posted_conflict(cluster_chk, ap) if early else None
        if conflict is not None:
            return _suppress(item, ap, *conflict)
        item.cluster_blocked = cluster_chk

    # Kill switch (E47): same flagged-not-hidden pattern as E7/E8 above,
    # but ENTRIES-WIDE rather than per-ticker -- re-read per item (cheap
    # file read) so a switch engaged mid-scan (right after the merge
    # loop) still labels every alert built afterward this pass.
    kill_st = throttle.kill_state()
    if kill_st.get("on"):
        item.kill_switch_blocked = kill_st
    return None


def _intraday_annotation(item) -> None:
    """Stamp `item.intraday` (advisory; None on any failure)."""
    result = item.result
    # Intraday entry-timing annotation (Edge plan E29). Live-only and
    # advisory: it never gates, resizes, or reprices anything -- the
    # plan's daily stop-entry trigger is untouched. Computed here, in
    # the alert loop, so it costs one lookup per POSTED alert (a
    # handful per scan) rather than one per scanned ticker; the E19
    # cache makes repeats free for 4h. Any failure leaves it None,
    # which renders as no field at all -- an annotation must never be
    # able to take down an alert.
    try:
        item.intraday = rs_factors.intraday_confirms(result.ticker, result.trend)
    except Exception as e:
        swallowed(log, "scan.run_scan.intraday", e,
                  "Intraday confirmation unavailable for %s: %s", result.ticker, e,
                  level=logging.DEBUG)
        item.intraday = None


def _rejected_at_issue(item, ap: _AlertPass, already_open: bool) -> bool:
    """True when the issue gate rejects this item (v267). Settles
    `item.paper_logged` first (pure; _record_paper_trade sets it again to
    the same value), so a !check snapshot is never gated; a rejection also
    revokes its dedup siblings, as a rebuild drop or a suppression does."""
    item.paper_logged = paper_trade_decision(item, already_open)[0]
    if not _issue_blocked(item, ap.fresh_data, ap.account_cfg, trade_log=ap.trade_log,
                          confirmations=state if ap.require_confirmation else None):
        return False
    _revoke_cluster_siblings(item, ap.require_confirmation)
    ap.funnel.record_item(item, "trade_decision", "issue_heat")
    return True


def _build_alert(item, ap: _AlertPass, requote) -> str:
    """One alert-loop item (v263: shared by the end-of-scan pass and the
    early-post consumer; v273: on the simple-first order the chart and the full
    alert are left to the alert finisher). Returns an ALERT_OUTCOMES value."""
    result, plan, conf = item.result, item.plan, item.conf
    already_open = _already_open(item, ap)
    if already_open and ap.require_confirmation:
        # Automatic/scheduled scan: this exact setup is already being
        # tracked as an open paper trade -- don't re-fire an alert for
        # it every 5 minutes just because it's still qualifying. Only
        # genuinely new trades get posted here; `!check` (require_
        # confirmation=False) still shows it, since that's an
        # on-demand snapshot request, not a repeating alert.
        ap.skipped_already_open += 1
        ap.funnel.record_item(item, "trade_decision", "existing_trade")
        log.debug("%s (%s, %s): already has an open trade -- skipping re-alert (use !check to see current state)",
                   result.ticker, result.horizon_key, result.trend)
        return "skipped"

    if not item.all_requirements_met:
        # `!check`/"Run !check now" (require_confirmation=False) never
        # filtered scan_items by all_ok the way the automatic scan does
        # (see the require_confirmation branch above, in the loop that
        # builds scan_items) -- so without this check, EVERY scenario
        # with a real entry point, including ones below
        # MIN_ALERT_CONFIDENCE_LEVEL or failing any other requirement,
        # got a full embed built and POSTED to the real alerts channel
        # here, indistinguishable at a glance from a genuine qualifying
        # alert. That's the bug: a manual check could post a trade
        # "below the min confidence to alert" setting straight into the
        # shared channel. The funnel summary line built at the end of
        # this scan already reports how many scenarios were found vs.
        # fully qualifying, so "why didn't X show up" is still
        # answerable without spamming the channel with a full alert
        # for every non-qualifying scenario too.
        log.debug("%s (%s, %s): found but doesn't meet every requirement -- not posted (see funnel summary for counts)",
                   result.ticker, result.horizon_key, result.trend)
        return "skipped"

    alert_timing.stamp(item, "requoted")
    early = _early_order(item, ap)
    if early:
        verdict = _apply_alert_labels(item, ap, early=True)
        if verdict is not None:
            return verdict
    # v267 spec § 3: heat counts resting plans at issue and a breach is a
    # rejection -- nothing stored, stubbed, logged or posted (issue_gate).
    # After the early labels, so the v263 hold and suppression return first.
    if _rejected_at_issue(item, ap, already_open):
        return "skipped"
    alert_timing.stamp(item, "gated")

    df = _alert_frame(result.ticker, ap.fresh_data)
    h, explanation = _alert_explanation(item)

    # By this point item.all_requirements_met is always True -- the
    # return above already filtered out anything that doesn't meet
    # every requirement, for BOTH scan modes -- so the paper-trade
    # decision is really just "not already_open", kept explicit as a
    # safety net in case that invariant ever changes upstream.
    # The cutover funnel (Task 89): every consumer below -- trade log,
    # chart, embed table -- shows the same numbers, legacy or v2,
    # decided in exactly one place.
    nums = plan_numbers_for_display(getattr(item, "plan_v2", None), {
        "entry": plan.entry, "stop_loss": plan.stop_loss,
        "take_profit": plan.take_profit, "target2": plan.target2_price})

    trade_id, trendline_fit, event_id = _record_paper_trade(item, ap, requote, df, h, explanation,
                                                            nums, already_open, early=early)

    if _simple_first(ap, event_id):
        # v273: the simple alert is stored now; the chart and the full alert
        # follow on the alert-finisher thread.
        _issue_simple_first(item, ap, (df, h, nums, trade_id, trendline_fit), event_id,
                            explanation)
    else:
        build = _alert_builder(item, ap, explanation)
        chart_path, chart_filename = _render_alert_chart(item, ap, df, h, nums, trade_id,
                                                         trendline_fit)
        if not early:
            _apply_alert_labels(item, ap)
        _intraday_annotation(item)
        _hand_over(item, ap, build(chart_path, chart_filename), event_id)
    ap.funnel.record_item(item, "send")

    # Secondary alerting (email / push) -- fires only for high-confidence,
    # fully-qualifying alerts when enabled. Blocking I/O but we're already
    # in the background thread (_sync_run_scan), so it won't block Discord.
    notify_secondary(item, plan, conf)

    if ap.progress is not None:
        ap.progress.alerts_done += 1
    return "alerted"


# ---------------------------------------------------------------------------
# Early-post wiring (v263): the consumer side of _sync_run_scan's ANALYZE
# phase, and the end-of-scan pass both paths share.
# ---------------------------------------------------------------------------

def _early_reserve_cap(early_post_wake) -> float | None:
    """The reduced heat cap (% of balance) of an early-post scan, or None for
    the end-of-scan path. Read once per scan, right after the config reload."""
    if early_post_wake is None or config.ALERT_EARLY_POST != "on":
        return None
    return config.PORTFOLIO_HEAT_CAP_PCT * (1.0 - config.HEAT_EARLY_RESERVE_PCT / 100.0)


@dataclass
class _EarlyCtx:
    """One early-post scan's state. Only the consumer thread touches it until
    `EarlyPoster.finish()` returns, then only the scan thread. One exception:
    the pool workers append to `stale` (list.append), read after the join.

    `merged` is the scan's own `scan_items` list, so every raw item the
    consumer's merge kept is counted where the funnel log, `qualifying_found`
    and `record_dedup` read it."""
    mctx: _MergeCtx
    tally: _MergeTally
    ap: _AlertPass
    sink: object
    kill: _KillWatch
    rebuild: Callable
    merged: list
    deduped: list = field(default_factory=list)     # per-ticker dedup representatives
    end_items: list = field(default_factory=list)   # representatives left for the end pass
    held: list = field(default_factory=list)        # (item, its per-ticker Requote) pairs
    requotes: list = field(default_factory=list)    # every per-ticker Requote
    consumed: int = 0                               # len(merged) when the consumer finished
    fallback: int = 0                               # tickers the consumer handed back
    stale: list = field(default_factory=list)       # v271: tickers the stale frame guard skipped


def _rebuild_fn(ap: _AlertPass, fresh_data) -> Callable:
    """The pre-post rebuild (v171 D5) with the pass's scan-wide inputs."""
    return functools.partial(
        _rebuild_item, fresh_data=fresh_data, regimes=ap.regimes, regime=ap.regime,
        require_confirmation=ap.require_confirmation, shock_state=ap.shock_state,
        regime_day=ap.regime_day, intraday=ap.intraday, sector_of=ap.sector_of)


def _watch_kill(kill: _KillWatch, tally: _MergeTally, ap: _AlertPass) -> None:
    """One kill-switch check against the running data-quality count. When this
    check first engages the switch after early posts, it lists those tickers
    (in post order) on the progress for the kill notice."""
    was = kill.engaged
    kill.check(tally.data_quality_failed)
    if kill.engaged and not was and ap.posted and ap.progress is not None:
        ap.progress.posted_before_kill = list(ap.posted)


def _early_ctx(scan_items: list, mctx: _MergeCtx, tally: _MergeTally, ap: _AlertPass,
               spy_df, total: int, wake, reserve_cap: float | None) -> "_EarlyCtx | None":
    """The early-post context, or None (end-of-scan path) without a reserve cap.
    Arms `ap` with the outbox sink and the reduced cap, and checks the kill
    switch once so drawdown and the SPY move engage it before any ticker."""
    if reserve_cap is None:
        return None
    sink = early_post.EarlySink(config.DISCORD_CHANNEL_TRADES_ID, wake)
    ap.sink, ap.reserve_cap_pct = sink, reserve_cap
    kill = _KillWatch(*_kill_inputs(spy_df), total)
    ectx = _EarlyCtx(mctx=mctx, tally=tally, ap=ap, sink=sink, kill=kill,
                     rebuild=_rebuild_fn(ap, ap.fresh_data), merged=scan_items)
    _watch_kill(kill, tally, ap)
    if ap.progress is not None:
        ap.progress.early_alerts = sink.posted   # the same list: live even if the scan halts
    return ectx


def _submit_early(poster, per_ticker: dict | None) -> None:
    """A pool worker's hand-off to the consumer; returns None, so map_tickers'
    result list is never merged on the early path."""
    poster.submit(per_ticker, (per_ticker or {}).get("analysed_at") or time.time())


def _finisher_for(ectx: _EarlyCtx) -> "early_post.AlertFinisher | None":
    """v273: the scan's alert finisher when ALERT_SIMPLE_FIRST is on (read here,
    once per scan); None keeps the render and the fill inline, as before."""
    if config.ALERT_SIMPLE_FIRST != "on":
        return None
    finisher = early_post.AlertFinisher(ectx.sink)
    ectx.ap.finisher = finisher
    return finisher


def _analyse(tickers: list, fresh_data: dict, scan_kwargs: dict, analysis_ctx,
             ectx: "_EarlyCtx | None") -> list:
    """The ANALYZE phase. Returns the per-ticker results the scan thread
    merges: every ticker's (end-of-scan path), or only the tickers the
    early-post consumer handed back."""
    def scan(t):
        return _scan_ticker(t, fresh_data.get(t), scan_kwargs, analysis_ctx)

    if ectx is None:
        return fetch.map_tickers(scan, tickers)
    def scan_early(t):
        per_ticker = scan(t)
        if per_ticker and per_ticker.get("stale_frame"):
            ectx.stale.append(t)   # pool threads append; read only after the join
        _submit_early(poster, per_ticker)

    poster = early_post.EarlyPoster(functools.partial(_early_process, ectx=ectx),
                                    finisher=_finisher_for(ectx))
    poster.start()
    try:
        fetch.map_tickers(scan_early, tickers)
    finally:
        poster.finish()   # after the pool joined; re-raises the consumer's halt
    ectx.consumed, ectx.fallback = len(ectx.merged), len(poster.fallback)
    log.info("Early post: %d posted, %d held, %d left for the end pass, %d ticker(s) fell back",
             len(ectx.sink.posted), len(ectx.held), len(ectx.end_items), ectx.fallback)
    return list(poster.fallback)


def _early_process(per_ticker, analysed_at, ectx: _EarlyCtx) -> None:
    """The consumer's work for one ticker: merge, within-ticker dedup, then the
    early order per representative, best first. `analysed_at` is unused (each
    item carries it from `_merge_ticker`); it keeps EarlyPoster's shape. A raise
    in the merge reaches EarlyPoster (the ticker falls back); later raises are
    routed by `_early_reps` (dedup, sort, kill check: the whole ticker goes to
    the end pass) or per item by `_early_item_safe`; halts pass through. After
    the merge nothing but a halt leaves here, so a ticker is never merged twice."""
    items = _merge_ticker(per_ticker, ectx.mctx, ectx.tally)
    ectx.merged.extend(items)
    reps = _early_reps(per_ticker, items, ectx)
    for item in reps or ():
        _early_item_safe(item, ectx)


def _early_reps(per_ticker, items: list, ectx: _EarlyCtx) -> list | None:
    """The merged ticker's representatives, best first, after the kill check
    (`throttle.set_kill` writes to the database). None when a non-halting
    raise sent the ticker to the end pass: its representatives, or its raw
    items when the dedup itself failed. A halting raise propagates."""
    reps = None
    try:
        reps = dedup.dedup_scan_items(items)
        ectx.deduped.extend(reps)
        reps.sort(key=lambda item: (item.all_requirements_met, item.conf.score), reverse=True)
        _watch_kill(ectx.kill, ectx.tally, ectx.ap)
    except Exception as exc:
        if write_failure.halts_issuance(exc):
            raise
        if reps is None:              # the dedup failed: its raw items stand in
            reps = [_as_own_rep(item) for item in items]
            ectx.deduped.extend(reps)
        ticker = reps[0].result.ticker if reps else early_post._ticker_of(per_ticker)
        swallowed(log, "scan.early_post.reps", exc,
                  "Early post failed after the merge for %s; %d item(s) go to the end pass",
                  ticker, len(reps), level=logging.ERROR, exc_info=True)
        ectx.end_items.extend(reps)
        return None
    return reps


def _as_own_rep(item):
    """A raw item standing in for its own dedup representative: an empty
    `combined_from` gets the one entry dedup would give a single-item cluster
    (an empty one renders a "" embed field, which Discord rejects)."""
    if not item.combined_from:
        item.combined_from = [{"strategy": item.result.strategy,
                               "horizon_key": item.result.horizon_key,
                               "level": item.conf.level}]
    return item


def _early_skip(item, ap: _AlertPass) -> bool:
    """True when this item is left to the end pass untouched: a stop request
    (the end pass then stops at once), a sector-stamped item (the end pass's
    cross-ticker rules decide it), or the per-scan alert cap already reached."""
    if runstate.is_stop_requested() or getattr(item, "sector", None):
        return True
    return len(ap.sink.posted) >= getattr(config, "MAX_ALERTS_PER_SCAN", 10)


def _reversal_candidate(item, ap: _AlertPass) -> bool:
    """True when the ticker carries an open trade of the other direction on a
    scheduled scan: a possible reversal. `_try_reversal` closes that trade
    BEFORE the early heat hold and cluster suppression could block the flip,
    so the item goes to the end pass, today's order, where labels never block."""
    if not ap.require_confirmation:
        return False
    existing = ap.trade_log.open_trade_for_ticker(item.result.ticker)
    return existing is not None and existing.get("direction") != item.result.trend


def _early_telemetry(ectx: "_EarlyCtx | None") -> dict:
    """The scan telemetry's `early_post` counts; empty on an end-of-scan run."""
    if ectx is None:
        return {}
    return {"early_post": {"posted": len(ectx.sink.posted), "held": len(ectx.held),
                           "end_pass": len(ectx.end_items), "fallback": ectx.fallback}}


def _early_item(item, ectx: _EarlyCtx) -> None:
    """Re-quote and build one representative on the early order; a held plan
    waits for the end pass with its per-ticker quote. A skipped item goes to
    the end pass untouched (no quote, no build)."""
    if _early_skip(item, ectx.ap) or _reversal_candidate(item, ectx.ap):
        ectx.end_items.append(item)
        return
    alert_timing.stamp(item, "picked")
    rq = Requote([item])
    ectx.requotes.append(rq)
    for fresh in rq.iter_fresh([item], rebuild=ectx.rebuild):
        if _build_alert(fresh, ectx.ap, rq) == "held":
            ectx.held.append((fresh, rq))
            _count_held(ectx.ap.progress)


def _count_held(progress) -> None:
    if progress is not None:
        progress.held += 1


def _early_item_safe(item, ectx: _EarlyCtx) -> None:
    """`_early_item`, with a non-halting raise routed here rather than to
    EarlyPoster's fallback (a fallback re-merges the whole ticker: its
    counters and confirmations twice). A halting raise propagates."""
    try:
        _early_item(item, ectx)
    except Exception as exc:
        if write_failure.halts_issuance(exc):
            raise
        _early_failed(item, ectx, exc)


def _early_failed(item, ectx: _EarlyCtx, exc: Exception) -> None:
    """A failed early build: retried by the end pass unless its plan was
    already stored. A stored plan may already have an outbox stub, a trade or
    a filled alert, so a retry would store or post it twice -- it is logged
    loudly instead, never dropped in silence."""
    result = item.result
    plan_id = getattr(item, "stored_plan_id", None)
    if plan_id is None:
        swallowed(log, "scan.early_post.item", exc,
                  "Early post failed for %s (%s, %s); it falls back to the end pass",
                  result.ticker, result.horizon_key, result.trend,
                  level=logging.ERROR, exc_info=True)
        ectx.end_items.append(item)
        return
    swallowed(log, "scan.early_post.stored", exc,
              "Early post failed for %s (%s, %s) after plan %s was stored; not retried "
              "(a retry would post it twice) -- check its outbox row and trade",
              result.ticker, result.horizon_key, result.trend, plan_id,
              level=logging.ERROR, exc_info=True)
    if getattr(item, "early_trade_id", None) is None:
        _cancel_unalerted(plan_id)


def _cancel_unalerted(plan_id: str) -> None:
    """Cancel a plan an early post stored but never logged a trade for, so the
    manager never fills a plan nobody was alerted about (its outbox stub, if
    any, is then acknowledged unposted). Only a PENDING plan; anything else
    is left as it is and logged. Never raises."""
    try:
        store = PlanStore()
        plan = store.get(plan_id)
        if plan is None or plan.status != PlanStatus.PENDING:
            log.error("Early post: plan %s has no trade and no alert but is %s; left as is",
                      plan_id, getattr(plan, "status", "missing"))
            return
        record_transition(plan, PlanStatus.CANCELLED, reason="early_post_failed",
                          at=datetime.now(timezone.utc).isoformat())
        store.update(plan)
        stream_levels.mark_dirty()
        log.error("Early post: plan %s cancelled -- stored with no trade and no alert", plan_id)
    except Exception as exc:
        swallowed(log, "scan.early_post.cancel", exc,
                  "Early post: plan %s has no trade and no alert and could not be cancelled",
                  plan_id, level=logging.ERROR, exc_info=True)


def _kill_watch_for(ectx: "_EarlyCtx | None", spy_df, total: int) -> _KillWatch:
    """The scan's kill watch: the early scan's own (one engagement per scan),
    else a fresh one."""
    if ectx is not None:
        return ectx.kill
    return _KillWatch(*_kill_inputs(spy_df), total)


def _end_candidates(scan_items: list, ectx: "_EarlyCtx | None") -> tuple[list, list]:
    """`(deduped, end_items)`. End-of-scan path: one dedup, the same list
    twice. Early: the consumer's representatives are never deduped again
    (that would reset combined_from and cluster_siblings); only the fallback
    tickers' raw items are."""
    if ectx is None:
        deduped = dedup.dedup_scan_items(scan_items)
        return deduped, deduped
    late = dedup.dedup_scan_items(scan_items[ectx.consumed:])
    held = [item for item, _ in ectx.held]
    return ectx.deduped + late, ectx.end_items + held + late


def _fresh_in_order(items: list, batch, held: dict, rebuild):
    """`(item, requote)` pairs to build, in order. No held items: one batch
    iteration (today's). Otherwise a held item keeps its per-ticker quote and
    the first undecided item makes the one batch fetch."""
    if not held:
        for item in batch.iter_fresh(items, rebuild=rebuild):
            yield item, batch
        return
    for item in items:
        rq = held.get(id(item), batch)
        for fresh in rq.iter_fresh([item], rebuild=rebuild):
            yield fresh, rq


def _end_pass(items: list, ap: _AlertPass, fresh_data, *, ectx: "_EarlyCtx | None",
              requotes: list) -> None:
    """The end-of-scan alert loop at the full cap, today's order. Appends the
    pass's Requotes (and an early scan's per-ticker ones) to `requotes`."""
    held = {id(item): rq for item, rq in ectx.held} if ectx is not None else {}
    batch = Requote([item for item in items if id(item) not in held])
    requotes.append(batch)
    if ectx is not None:
        requotes.extend(ectx.requotes)
    for item, requote in _fresh_in_order(items, batch, held, _rebuild_fn(ap, fresh_data)):
        if runstate.is_stop_requested():
            log.info("Alert building: stop requested -- ending early (%d/%d alert(s) built so far)",
                      len(ap.alerts), len(items))
            if ap.progress is not None:
                ap.progress.stopped = True
            break
        _raise_late_finisher_halt(ap)
        _build_alert(item, ap, requote)


def _raise_late_finisher_halt(ap: _AlertPass) -> None:
    """v273: a halt the alert finisher hit after EarlyPoster.finish stopped
    waiting for it (its join timed out) stops the end pass before its next
    build, carrying the alerts already built, as any issuance halt does."""
    late = ap.finisher.halted if ap.finisher is not None else None
    if late is None:
        return
    raise write_failure.StoreWriteHalt(
        f"alert finisher halted after the early-post join: {late}"[:300],
        alerts=list(ap.alerts)) from late


def _render_extras() -> dict:
    """v273: `scan.finished` extras -- the scan pool size and the chart worker's RSS, read once."""
    rss = chart_worker.worker_rss_mb()
    if rss is not None:
        log.info("Chart worker RSS: %.1f MB", rss)
    return {"scan_workers": config.SCAN_WORKERS, "render_worker_rss_mb": rss}


def _sync_run_scan(horizon_filter: str, require_confirmation: bool, progress: "ScanProgress" = None,
                    min_confluence: int = None, params: ScanParams | None = None,
                    step_shock: bool = False,
                    early_post_wake: Callable[[], None] | None = None) -> tuple:
    """
    All the heavy synchronous work -- network fetches, pandas computation,
    matplotlib chart rendering -- lives here with NO async/await, so it can
    run in a background thread via asyncio.to_thread() and never block the
    Discord event loop's heartbeat.
    Returns (alerts, newly_closed_trades) -- notification sending happens
    back in the async caller, since that's real async I/O to Discord.

    `min_confluence` overrides config.MIN_TARGET_CONFLUENCE_COUNT for this
    run only (used by `!check`'s optional argument); pass None (the
    default) to just use whatever's currently configured.

    `step_shock` (v209) is run_scan's flag: True only for the scheduled
    session scan, which may then write a market-shock reading.

    `early_post_wake` (v263) is the scheduled tick's waker for the outbox
    delivery side. With it and ALERT_EARLY_POST=on, alerts post through the
    outbox while the analysis runs; None keeps the end-of-scan path whatever
    the switch says.
    """
    _scan_started = time.monotonic()   # Task E82: feeds log_scan_telemetry's duration_s
    fetch.reset_fetch_stats()          # v106: cold_fetch_s / price_sources for this scan
    md_loop.begin_scan()               # v262: a fresh restart count for this scan's sync fallback
    chart_worker.begin_scan(warm=step_shock)   # v273: fresh failure count; the session scan warms the worker
    scan_events.mark_scan_started()          # v261: alert.posted's scan_start_to_post_s
    _phase_started = _scan_started
    phase_durations: dict[str, float] = {}

    def _finish_phase(name: str) -> None:
        nonlocal _phase_started
        now = time.monotonic()
        phase_durations[name] = round(now - _phase_started, 3)
        _phase_started = now

    _reload_config_before_scan()
    reserve_cap = _early_reserve_cap(early_post_wake)   # v263: the switch, read once per scan
    if params is None:
        params = ScanParams.from_config()

    tickers = _scan_tickers()
    _size_frame_cache(tickers)
    # One calendar lookup per scan, passed down rather than re-derived per
    # ticker per horizon. `None` off an opex day (and whenever the feature is
    # off) leaves both thresholds exactly as configured.
    opex_tier_today = opex.current_tier()
    effective_min_confluence = params.min_target_confluence_count if min_confluence is None else min_confluence
    effective_min_confluence = opex.effective_min_confluence(
        effective_min_confluence, opex_tier_today)
    effective_min_confidence = opex.effective_min_confidence_level(opex_tier_today)
    # Replay expands two bounds by horizon; live scan's per-ticker helper owns
    # a separate hard-filter snapshot and OPEX/!check adjustments. Preserve
    # that established behavior; D2 records the measurement divergence.
    hard_filters = _hard_filters_snapshot(params)
    log.info("Scan starting: horizon_filter=%s require_confirmation=%s watchlist=%d ticker(s) min_confluence=%d",
              horizon_filter, require_confirmation, len(tickers), effective_min_confluence)

    # Phase 1: crawl -- fetch every ticker's latest data up front,
    # sequentially, before any analysis runs. See _crawl_latest_data()
    # and the module docstring for why this is a separate phase (and why
    # it's sequential, not concurrent).
    crawl_at = datetime.now(timezone.utc)   # v262: the shadow's earlier fetch time
    fresh_data = fetch._crawl_latest_data(tickers, progress)
    fetch_async.shadow_crawl(tickers, fresh_data, crawl_at)   # v262: no-op unless MARKETDATA_ASYNC=shadow
    _finish_phase("crawl")

    # Phase 1b: one batched live-price fetch for the whole watchlist (v55),
    # still inside the crawl phase so the ANALYZE phase below stays pure
    # dict lookups -- see _fetch_live_prices and _scan_one's use of it.
    shock_prices = fetch._fetch_live_prices(shock_scan.quote_tickers(tickers, step_shock), progress)
    live_prices = shock_scan.scan_quotes(shock_prices, tickers)   # v209: SPY/QQQ extras feed the shock pass only
    quotes_at = datetime.now(timezone.utc)   # v209: live_prices carry no per-quote time
    _finish_phase("live_prices")
    scan_events.emit_quotes_summary(fetch.fetch_stats()["price_sources"], fetch.live_quote_ages())   # v262: quote ages

    # Market breadth (Task E28): % of the just-crawled universe trading above
    # its own 50-EMA, computed once per scan from data already in hand -- no
    # extra fetch. Pure pandas math over local frames, so no try/except
    # needed (unlike the network-bound regime/RS lookups below); returns
    # None on a too-small universe and every downstream consumer treats
    # None as "no reading" already.
    breadth = rs_factors.breadth_pct_above_50ema(fresh_data)

    # Progress is tracked per (ticker, horizon) pair, not per ticker --
    # analyzing a single ticker means scoring it across up to 10 horizons
    # (2w through 9m), each running ~10 strategies' confluence counts plus
    # the full confidence quality/expectancy scoring (ADX/MACD/RSI/squeeze/
    # candlestick checks, HTF bias, track-record lookups). That's genuinely
    # slow per ticker, so counting progress.done only once per ticker left
    # the %/Discord message pinned at "0%" for however long the very FIRST
    # ticker took to finish ALL its horizons -- which could be a long,
    # visually-stuck stretch on a big watchlist. Counting each horizon as
    # its own unit makes the % actually move within a single ticker.
    # v113: the confluence scan never runs a masked-by-default horizon (1w).
    horizons_to_scan = [hk for hk in LEGACY_HORIZONS if horizon_filter == "all" or hk == horizon_filter]
    if progress is not None:
        progress.stage = "analyzing"
        progress.total = len(tickers) * max(1, len(horizons_to_scan))
        progress.done = 0
        progress.current_ticker = None

    # Relative-strength factor (Task E25): fetch the benchmark once per scan
    # (same try/except pattern as get_regime() above -- an RS failure must
    # never break the scan) and build the whole universe's relative-return
    # cache once, so every item's rs_percentile below is a cheap lookup
    # against `rs_cache["rels"].values()` instead of a per-ticker refetch.
    # One benchmark frame powers both the regime classifier and the RS cache.
    # If the benchmark is already in the crawl, do not even consult the cache
    # layer; otherwise its normal cache-first resolver supplies it once.
    spy_df = fresh_data.get(config.MARKET_REGIME_TICKER)
    rs_cache = None
    try:
        if spy_df is None:
            spy_df = fetch._daily_frame_for(config.MARKET_REGIME_TICKER)
        if spy_df is not None:
            rs_cache = rs_factors.refresh_rs_cache(fresh_data, spy_df)
    except Exception as e:
        swallowed(log, "scan.run_scan.rs_cache", e,
                  "Could not compute relative-strength cache: %s", e, exc_info=True)
        spy_df = None
        rs_cache = None

    regime = get_regime(spy_df)
    if regime:
        log.info("Market regime: %s (%s vs 200EMA %+.1f%%)",
                 regime.label, regime.ticker, regime.pct_above_ema)

    # Sector-relative RS (v34 Task 5): fetch the distinct sector ETFs this
    # watchlist touches alongside SPY -- first live activation of
    # sector_rs_percentile()/rs_score() (edge/factors.py), dormant with
    # zero callers since E26. Same try/except-must-never-break-the-scan
    # pattern as the RS cache just above; a fetch failure leaves
    # sector_etf_frames empty, which _apply_sector_rs below treats as
    # "unavailable this scan" and falls back to the ticker-only RS.
    sector_of_ticker: dict = {}
    etf_symbol_of_sector: dict = {}
    sector_etf_frames: dict = {}
    try:
        etf_symbol_of_sector = fetch._etf_symbol_of_sector()
        sector_of_ticker, needed_sector_etfs = fetch._sector_etfs_for_tickers(tickers)
        if needed_sector_etfs:
            sector_etf_frames = fetch._fetch_frames(needed_sector_etfs)
    except Exception as e:
        swallowed(log, "scan.run_scan.sector_etfs", e,
                  "Could not fetch sector ETFs for relative-strength: %s", e, exc_info=True)
        sector_of_ticker = {}
        etf_symbol_of_sector = {}
        sector_etf_frames = {}

    # v209: one market-shock reading per scheduled pass (shock_scan owns the
    # NYSE-regular-hours gate and swallows its own failures); the returned
    # label is stamped on this pass's plans. None under MARKET_SHOCK_MODE=off.
    shock_state = _shock_state_for_pass(
        step_shock=step_shock, frames=fresh_data, live_prices=shock_prices,
        sector_of=sector_of_ticker, quotes_at=quotes_at, spy_df=spy_df)
    # v239: the bear-regime day for the next session (compute or read, written once,
    # notice only from the winning insert). Never raises; None under
    # BEAR_REGIME_MODE=off or on any failure, and then no plan carries the keys.
    regime_day = regime_scan.regime_for_pass()
    # v259: the intraday trend snapshot for this pass (SPY 15-minute bars; flips written
    # once). Never raises; None under INTRADAY_TREND_MODE=off (no fetch) or on failure.
    intraday = intraday_scan.context_for_pass()

    # Market context (P0): stamp every crawled frame with the ctx_* block so
    # entry_filters.entries_for() can read the regime straight off `df`. This
    # is the live half of the channel that leaves apply_regime_gate inert
    # otherwise -- see swingbot/core/market/market_context.py's module docstring.
    #
    # Reuses the spy_df already fetched above; adds no network call. With
    # REGIME_GATES_ENABLED off this is inert decoration, so a failure here
    # must not break a scan that wasn't going to gate anything anyway --
    # but with the flag ON, leaving frames unstamped would make every
    # entries_for() call raise MissingContextError, which is the intended
    # fail-closed behaviour and is logged loudly rather than swallowed.
    if spy_df is not None:
        stamped = _attach_market_context(fresh_data, spy_df)
        log.info("Market context attached to %d/%d frames", stamped, len(fresh_data))
    elif getattr(config, "REGIME_GATES_ENABLED", False):
        log.error(
            "REGIME_GATES_ENABLED is on but %s could not be fetched -- no market "
            "context this scan, so every entry will be blocked (fail-closed).",
            config.MARKET_REGIME_TICKER,
        )

    # v86: compute regime_series for risk_features stamping (one per scan, reused for every item)
    regimes = None
    if spy_df is not None:
        try:
            regimes = regime2.regime_series(spy_df)
        except Exception as exc:
            swallowed(log, "scan.run_scan.regime_series", exc, "regime_series computation failed",
                      level=logging.DEBUG, exc_info=True)

    account_cfg = load_account_config()
    # V118-4: the SHORT extra lane is NOT part of this scan: it runs afterwards
    # (short_run.run_short_universe_scan) once these alerts have been sent, so a
    # cold extra crawl cannot delay, reorder or be counted in these phases.
    _finish_phase("enrichment")

    scan_items = []
    funnel = short_funnel.ShortFunnel()   # V118-5: merged serially below, never touched by workers

    tally = _MergeTally()
    mctx = _MergeCtx(require_confirmation=require_confirmation, fresh_data=fresh_data,
                     spy_df=spy_df, breadth=breadth, regimes=regimes, regime=regime,
                     shock_state=shock_state, regime_day=regime_day,
                     sector_of_ticker=sector_of_ticker, etf_symbol_of_sector=etf_symbol_of_sector,
                     sector_etf_frames=sector_etf_frames, funnel=funnel, intraday=intraday)
    ap = _AlertPass(trade_log=trade_log, fresh_data=fresh_data, spy_df=spy_df, regimes=regimes,
                    regime=regime, require_confirmation=require_confirmation,
                    shock_state=shock_state, regime_day=regime_day, account_cfg=account_cfg,
                    progress=progress, funnel=funnel, alerts=[], intraday=intraday,
                    sector_of=sector_of_ticker)
    ectx = _early_ctx(scan_items, mctx, tally, ap, spy_df, len(tickers), early_post_wake, reserve_cap)

    # ANALYZE phase (Task E20): the per-ticker candidate-building work
    # (_scan_one) runs in a bounded thread pool via map_tickers() -- it's
    # pandas/numpy-heavy and releases the GIL in C, so real tickers see
    # real speedup. Two things stay strictly serial, in the main thread,
    # AFTER the join below, on purpose:
    #   1. state.confirm_or_update() -- the debounce counter's scan-to-
    #      scan transitions need a fixed, thread-scheduling-independent
    #      order (see _scan_one's own docstring for the full rationale;
    #      StateStore's lock makes this safe from corruption but not
    #      deterministic).
    #   2. the funnel counters (checked, no_entry_point, ...,
    #      conf_level_counts, failed_counts) -- bare ints/dicts with no
    #      lock, so concurrent in-place mutation from worker threads would
    #      be a real race; _scan_one returns its own per-ticker stats
    #      instead, summed into _MergeTally after the join (v263).
    #   3. attach_plan_v2() itself -- deferred here too (Task E20 fix), for
    #      the same reason it must happen only once confirmation is known:
    #      calling it inside _scan_one built a full v2 plan (sizing, badge
    #      stamping, quality scoring) for every all_ok scenario on every
    #      scan pass, even ones still debouncing under require_confirmation.
    #      _scan_one only stages the level map (item.level_map); the actual
    #      attach_plan_v2 call lives in the merge loop below (v263:
    #      _merge_ticker -> _attach_merged_plan), gated on the same
    #      all_requirements_met check that decides whether an item
    #      reaches scan_items -- do not move it back into
    #      _scan_one.
    # _scan_one always builds and returns every scenario it finds,
    # qualifying or not -- the require_confirmation gate below is applied
    # uniformly to the aggregated candidates, not decided per-ticker.
    # v263: on an early-post scan the merge runs on the `early-post` consumer
    # thread instead, in arrival order -- still one thread, and safe because
    # each debounce key's transitions are independent of every other key's.
    cache_mode, analysis_cache = _start_analysis_cache()
    analysis_ctx = _AnalysisCtx(cache_mode, analysis_cache, datetime.now(timezone.utc))  # one clock per scan (v245)
    log.debug("analysis cache: %s", cache_mode)
    scan_kwargs = dict(horizons_to_scan=horizons_to_scan, progress=progress, regime=regime,
                       effective_min_confluence=effective_min_confluence,
                       effective_min_confidence=effective_min_confidence, rs_cache=rs_cache,
                       spy_df=spy_df, breadth=breadth, live_prices=live_prices,
                       hard_filters=hard_filters, opex_tier_today=opex_tier_today)
    per_ticker_results = _analyse(tickers, fresh_data, scan_kwargs, analysis_ctx, ectx)
    _finish_phase("analysis")
    phase_durations["analysis_prefix"] = _analysis_prefix_s(analysis_cache)   # v245: a sub-total of "analysis"

    for per_ticker in per_ticker_results:
        scan_items.extend(_merge_ticker(per_ticker, mctx, tally))
    failed_counts = tally.failed_counts   # the funnel dict below reads it by this name

    # Kill switch (E47): `_kill_inputs` reads the scan-wide drawdown and SPY
    # move, `_KillWatch` adds the data-quality fraction. Checked once here --
    # AFTER the merge loop above (tally.data_quality_failed only exists once
    # every per_ticker result has been folded in) and BEFORE the alert-building
    # loop below (never inside it). A firing trigger only *engages* the switch
    # -- release is manual-only (`!killswitch off`), see throttle.py's module
    # docstring for why. v263: an early scan reuses its own watch (one
    # engagement per scan); this check also covers its fallback tickers.
    _watch_kill(_kill_watch_for(ectx, spy_df, len(tickers)), tally, ap)

    if progress is not None:
        # Replaces the old live "progress.qualifying_found = len(scan_items)"
        # update that used to fire after every scenario appended inside the
        # (now-parallel) per-ticker loop -- scan_items isn't assembled until
        # after the join above, so there's no equivalent mid-scan running
        # count to update from in-thread anymore. Set once, to the final
        # count, after the confirmation gate above has decided what's
        # actually in scan_items -- cosmetic (progress UI granularity)
        # only, not a correctness concern.
        progress.qualifying_found = len(scan_items)
        if progress.stopped:
            log.info("Analyze: stop requested -- scan ended early (%d ticker/horizon combo(s) "
                      "checked, %d scenario(s) found before the stop)", tally.checked, len(scan_items))

    log.info(
        "Signal funnel: %d ticker/horizon combo(s) checked -> %d had no qualifying entry point (no real "
        "support/resistance, or didn't meet min reward/stop/risk-reward requirements) -> %d scenario(s) found, "
        "%d fully qualifying (min strategies confirmed failed %d, min confidence failed %d) -> "
        "%d still awaiting confirmation (automatic scan only) -> %d rejected at plan build (no reward:risk target, or stop beyond the 2%% cap) -> "
        "%d shown/posted",
        tally.checked, tally.no_entry_point, tally.scenarios_found, tally.fully_qualifying,
        failed_counts["min_confluence"], failed_counts["min_confidence"],
        tally.filtered_by_confirmation, tally.filtered_by_rr, len(scan_items),
    )

    deduped, end_items = _end_candidates(scan_items, ectx)
    funnel.record_dedup(scan_items, deduped)
    end_items.sort(key=lambda item: (item.all_requirements_met, item.conf.score), reverse=True)

    if progress is not None:
        progress.stage = "building alerts"
        progress.current_ticker = None
        progress.alerts_total = len(deduped)
        progress.alerts_done = len(progress.early_alerts)
        progress.funnel = {
            "tickers": len(tickers),
            "checked": tally.checked,
            "no_entry_point": tally.no_entry_point,
            "scenarios_found": tally.scenarios_found,
            "fully_qualifying": tally.fully_qualifying,
            "failed_min_reward": failed_counts["min_reward"],
            "failed_min_stop_distance": failed_counts["min_stop_distance"],
            "failed_max_stop_distance": failed_counts["max_stop_distance"],
            "failed_min_risk_reward": failed_counts["min_risk_reward"],
            "failed_min_confluence": failed_counts["min_confluence"],
            "failed_min_confidence": failed_counts["min_confidence"],
            "failed_opex_close_window": failed_counts["opex_close_window"],
            "failed_pullback_volume": failed_counts["pullback_volume"],
            "failed_headroom": failed_counts["headroom"],
            "awaiting_confirmation": tally.filtered_by_confirmation,
            "mtf_misaligned": tally.mtf_misaligned,
            "rs_blocked": tally.rs_blocked,
            "shown": len(deduped),
            "min_confidence_level": config.MIN_ALERT_CONFIDENCE_LEVEL,
            "conf_level_counts": tally.conf_level_counts,  # {1..5: count} across ALL found scenarios
            "breadth": breadth,  # % of universe above its own 50-EMA at scan time (Task E28)
        }

    ap.sink, ap.reserve_cap_pct = None, None   # v263: the end pass is today's order, full cap
    log.info("Scan pass: %d ticker(s) evaluated, %d scenario(s) shown, %d after dedup; %s",
              len(tickers), len(scan_items), len(deduped), _cache_summary(cache_mode, analysis_cache))
    requotes: list = []
    _end_pass(end_items, ap, fresh_data, ectx=ectx, requotes=requotes)
    alerts = ap.alerts

    log.info("Scan pass complete: %d alert(s) built, %d skipped (already open), %d reversed",
              len(alerts), ap.skipped_already_open, ap.reversed_count)

    strategy_counts = _maybe_run_strategy_pass(
        tickers=tickers, fresh_data=fresh_data, spy_df=spy_df, regimes=regimes,
        rs_cache=rs_cache, sector_of_ticker=sector_of_ticker,
        etf_symbol_of_sector=etf_symbol_of_sector, sector_etf_frames=sector_etf_frames,
        trade_log=trade_log, alerts=alerts, require_confirmation=require_confirmation,
        shock_state=shock_state, regime_day=regime_day, intraday=intraday)

    # Filled in only now that the alert-building loop (which is what actually
    # computes it) has finished -- lets callers explain gaps like "2
    # qualifying -> 1 alert posted" (a dedup merge, an already-open skip, or
    # both) instead of just the pre-dedup fully_qualifying count vs. the
    # final alerts count with nothing in between. See dedup_scan_items() for
    # why 2 fully-qualifying scenarios can legitimately become 1 alert: they
    # were for the same ticker+trend with a near-identical entry/stop/target,
    # so they're the same real setup surfaced by more than one
    # strategy/horizon, not two independent trade ideas.
    if progress is not None and progress.funnel is not None:
        progress.funnel.update(strategy_counts)
        progress.funnel["deduped"] = len(deduped)
        progress.funnel["skipped_already_open"] = ap.skipped_already_open
        progress.funnel["reversed"] = ap.reversed_count

    # Scan health telemetry (Task E82): logged unconditionally, wrapped so a
    # telemetry failure (disk full, bad path, whatever) never takes down the
    # scan return it's observing. open_trades/balance re-fetched fresh here
    # rather than reusing `_apply_alert_labels`' per-item `open_trades` (only
    # read when `deduped` is non-empty -- a quiet scan with zero alerts
    # still needs the number).
    try:
        _finish_phase("finalize")
        scan_stats = {
            "duration_s": round(time.monotonic() - _scan_started, 1),
            "tickers": len(tickers),
            "errors": len(tickers) - len(fresh_data),
            "data_skips": tally.data_quality_failed,
            "stale_skipped": _stale_tickers(tickers, per_ticker_results, ectx),
            "signals": tally.scenarios_found,
            "alerts": len(alerts),
            "open_heat": heat_mod.open_heat(TradeLog().get_trades(status="open", limit=None),
                                            account_cfg.get("balance", 0.0)),
            "phases_s": phase_durations,
            "normalized_frame_cache": data_store.normalized_frame_cache_stats(),
            "data_sources": _count_sources(fresh_data),
            "short_funnel": funnel.snapshot(),
            **fetch.fetch_stats(),
            **_rebuild_stats(requotes),
            **_early_telemetry(ectx),
            **_cache_telemetry(cache_mode, analysis_cache),
            **fetch_async.shadow_telemetry(),   # v262: async_diffs, shadow mode only
        }
        scan_stats.update(_provider_health_fields(tickers, fresh_data, scan_stats))
        telemetry.log_scan_telemetry(scan_stats)
        scan_events.emit_scan_finished(scan_stats, extra=_render_extras())   # v261 row; v273 extras
        if telemetry.scan_slowdown():
            log.warning("Scan health: latest scan took %.1fs, more than 2x the median of "
                        "the prior 20 -- possible slowdown (network, cache, or universe "
                        "size growth).", scan_stats["duration_s"])
    except Exception as exc:
        swallowed(log, "scan.run_scan.telemetry", exc,
                  "Scan health telemetry failed -- not blocking the scan result",
                  level=logging.ERROR, exc_info=True)

    return alerts, tally.newly_closed, tally.near_close_warnings


async def run_scan(horizon_filter: str = "all", require_confirmation: bool = True, bot=None, progress: "ScanProgress" = None,
                    min_confluence: int = None, *, step_shock: bool = False,
                    early_post_wake=None) -> list:
    """
    Thin async wrapper: runs the entire synchronous scan pipeline in a
    background thread (so it never blocks the gateway heartbeat), then
    handles the genuinely-async parts -- sending Discord notifications for
    any trades that closed, and warnings for any trades nearing their
    stop-loss or take-profit, during this scan.

    `min_confluence` is an optional per-run override (see _sync_run_scan)
    -- None means "use whatever's currently configured".

    Also owns the stop/running flags used by request_stop()/is_scan_running():
    cleared and set right after acquiring _scan_lock (i.e. once this call has
    exclusive ownership of the scan, so it can't stomp on a still-running
    previous scan's own pending stop request), and always cleared again in a
    finally block so a scan that errors out doesn't leave "running" stuck on.

    v111: every line this scan logs -- here, in the _sync_run_scan worker
    thread (asyncio.to_thread copies the context) and in map_tickers' pool
    (which submits through with_current_context) -- carries one scan id, so
    `grep s-1405k3 logs/bot.log` shows the scan end to end.

    v209: `step_shock` (keyword only) lets this pass take a market-shock
    reading and step the state. Only the scheduled session scan sets it;
    `!check`, the recap and the admin-UI scan leave it False and only read
    the stored label for their plans.

    v263: `early_post_wake` (keyword only) is the waker the scan thread calls
    after each early alert lands in the outbox. Only the scheduled session
    tick passes one; every other caller leaves it None and posts at the end.
    """
    with scan_context(new_scan_id()):
        return await _run_scan_in_context(horizon_filter, require_confirmation, bot,
                                          progress, min_confluence, step_shock=step_shock,
                                          early_post_wake=early_post_wake)


async def _run_scan_in_context(horizon_filter, require_confirmation, bot, progress,
                               min_confluence, step_shock=False, early_post_wake=None) -> list:
    """run_scan's body, run inside the scan id set by run_scan."""
    started = time.monotonic()
    async with _scan_lock:
        runstate._clear_stop()
        runstate._mark_running(True)
        try:
            # Inside the lock and inside _mark_running, so the published
            # record exists for exactly the window the admin reports the scan
            # as running -- a bar that outlives its flag, or vice versa, is
            # the one thing a progress indicator must never do.
            with progress_store.publishing(progress):
                alerts, newly_closed, near_close_warnings = await asyncio.to_thread(
                    _sync_run_scan, horizon_filter, require_confirmation, progress, min_confluence,
                    step_shock=step_shock, early_post_wake=early_post_wake
                )
        finally:
            runstate._mark_running(False)
    elapsed = time.monotonic() - started
    stopped_bit = " (stopped early by request)" if (progress is not None and progress.stopped) else ""
    early_bit = (f" (+{len(progress.early_alerts)} posted early)"
                 if progress is not None and progress.early_alerts else "")
    log.info("Scan finished in %.1fs%s%s: %d alert(s), %d newly-closed trade(s), %d near-close warning(s)",
              elapsed, stopped_bit, early_bit, len(alerts), len(newly_closed), len(near_close_warnings))

    if bot is not None:
        if newly_closed:
            await notify_closed_trades(bot, newly_closed)
        if near_close_warnings:
            await notify_near_close(bot, near_close_warnings)

    return alerts


@dataclass(frozen=True)
class TradeQuote:
    """The price one open trade is marked at, and where it came from: a live
    batch quote (``daily_close`` None) or the last daily bar's close
    (``daily_close`` = that bar's date). ``price`` None = no price at all.
    No price helper returns a quote timestamp, so this is the only as-of the
    data layer can give (v170 A6)."""

    price: float | None
    daily_close: date | None = None


def _batch_prices(tickers: list) -> dict:
    """One live-price request for every ticker; {} when it fails.

    This backs a display/report command, not a fill decision, so the batch
    helper's short resilient cache is appropriate. More importantly, it turns
    N serial Yahoo calls into one request for all open positions."""
    try:
        return fetch.get_current_price_batch(tickers)
    except Exception as exc:
        swallowed(log, "scan.unrealized_pnl.batch", exc,
                  "get_all_unrealized_pnl: batch price fetch failed: %s", exc, exc_info=True)
        return {}


def _daily_close(ticker: str) -> tuple[float | None, date | None]:
    """The last daily close and its bar date: the fallback when the batch has
    no live price (incl. premarket/aftermarket) for ``ticker``."""
    try:
        df = fetch.get_daily_data(ticker, period="5d")
        if df is None or df.empty:
            return None, None
        last = df.index[-1]
        return float(df["Close"].iloc[-1]), (last.date() if hasattr(last, "date") else None)
    except Exception as exc:
        swallowed(log, "scan.unrealized_pnl.ticker", exc,
                  "get_all_unrealized_pnl: could not fetch price for %s: %s", ticker, exc,
                  exc_info=True)
        return None, None


def unrealized_for_trade(trade: dict, price_cache: dict,
                         daily_dates: dict) -> tuple[TradeQuote, UnrealizedPnL | None]:
    """!pnl's per-trade body: the trade's price (live from ``price_cache``,
    else the last daily close) and its unrealised % move. ``price_cache`` and
    ``daily_dates`` are shared across one batch and filled in place, so a
    second trade on the same ticker never refetches. ``pnl`` is None when
    there is no price."""
    ticker = trade["ticker"]
    if not price_cache.get(ticker):
        price_cache[ticker], daily_dates[ticker] = _daily_close(ticker)
    quote = TradeQuote(price_cache[ticker], daily_dates.get(ticker))
    if quote.price is None:
        return quote, None
    return quote, compute_unrealized_pnl(
        entry=trade["entry"],
        stop_loss=trade["stop_loss"],
        take_profit=trade["take_profit"],
        direction=trade["direction"],
        current_price=quote.price,
    )


def quote_trade(trade: dict) -> tuple[TradeQuote, UnrealizedPnL | None]:
    """One trade marked exactly as !pnl marks it, through a one-ticker batch
    (the v170 P&L-now button). A price failure is a quote with no price."""
    return unrealized_for_trade(trade, _batch_prices([trade["ticker"]]), {})


def get_all_unrealized_pnl() -> list:
    open_trades = trade_log.get_trades(status="open", limit=100)
    log.info("Computing unrealized P/L for %d open trade(s)", len(open_trades))
    tickers = list(dict.fromkeys(
        trade.get("ticker") for trade in open_trades if trade.get("ticker")
    ))
    price_cache = _batch_prices(tickers)
    daily_dates: dict = {}
    results = []
    for t in open_trades:
        _quote, pnl = unrealized_for_trade(t, price_cache, daily_dates)
        if pnl is not None:
            results.append({"trade": t, "pnl": pnl})
    return results

