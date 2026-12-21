"""Primary scan alert embed renderers."""
import logging
from collections.abc import Mapping
from datetime import datetime, timezone

import discord

from swingbot import config
from swingbot.core.analytics.rank import follow_breakdown, follow_score
from swingbot.core.market import opex
from swingbot.core import presentation as ui
from swingbot.core.planning import freshness
from swingbot.core.presentation import intraday_text, kinds, regime_text
from swingbot.core.presentation.instructions import market_on_open_lines
from swingbot.core.presentation.kinds import Kind
from swingbot.core.presentation.short_notice import FIELD_NAME as SHORT_FIELD, alert_notice
from swingbot.core.scanning.intraday_gate import STAMP_KEY as INTRADAY_STAMP_KEY


def strategy_plan_line(plan) -> str:
    """``Fibonacci · 4w · LONG · VALIDATED`` -- a v2 plan in one line, no raw
    ``bullish`` and no ✅ (outcome-only glyph)."""
    return (f"{plan.strategy} · {plan.horizon_key} · {kinds.side_word(plan.direction)} · "
            f"{kinds.plan_badge_text(plan.badge)}")


#: v192: the full alert's field for a market plan waiting for its next open.
MARKET_ON_OPEN_FIELD = "At the open"


def _market_on_open_fields(plan) -> list:
    lines = market_on_open_lines(plan) if plan is not None else []
    return [(MARKET_ON_OPEN_FIELD, "\n".join(lines), False)] if lines else []


#: v239: the alert's regime line (shadow): what the engine WOULD do, never an order.
REGIME_FIELD = "Trend"


def regime_fields(plan) -> list:
    """``[("Trend", line, False)]`` from the plan's OWN entry_context stamp, else [].

    Never today's state: an old plan keeps the regime it was issued under. A plan
    without the keys (BEAR_REGIME_MODE off, or a record from before v239) gets
    nothing, so every builder renders exactly as before."""
    ctx = getattr(plan, "entry_context", None)
    if not isinstance(ctx, Mapping):
        return []
    line = regime_text.alert_line(ctx.get("bear_regime"), ctx.get("regime_action"))
    return [(REGIME_FIELD, line, False)] if line else []


def _add_regime_field(embed, plan) -> None:
    for name, value, inline in regime_fields(plan):
        embed.add_field(name=name, value=value, inline=inline)


#: v259: the alert's intraday line, read from the plan's own stamp (spec § 3).
INTRADAY_FIELD = "Intraday"


def intraday_fields(plan) -> list:
    """``[("Intraday", value, False)]`` from the plan's OWN intraday stamp, else [].

    The value is "Intraday market: Up since 10:45 ET", plus a second line
    "held back 11:20–14:35 while the market trend was down · first qualified at
    142.10 · expiry counts from now" when the stamp carries a release. Never
    today's state; a plan without the stamp (INTRADAY_TREND_MODE off, or a
    record from before v259) gets nothing, so every builder renders as before."""
    ctx = getattr(plan, "entry_context", None)
    stamp = ctx.get(INTRADAY_STAMP_KEY) if isinstance(ctx, Mapping) else None
    line = intraday_text.alert_line(stamp)
    if line is None:
        return []
    held = intraday_text.held_line(stamp, direction=getattr(plan, "direction", None))
    return [(INTRADAY_FIELD, f"{line}\n{held}" if held else line, False)]


def _add_intraday_field(embed, plan) -> None:
    for name, value, inline in intraday_fields(plan):
        embed.add_field(name=name, value=value, inline=inline)


def _strategy_levels(plan) -> str:
    return ui.levels_block(direction=plan.direction, entry=plan.trigger_price,
                           stop=plan.stop_loss, tp1=plan.tp1, tp2=plan.tp2)


def build_strategy_alert_embed(plan) -> "discord.Embed":
    """Render a strategy-sourced plan with its frozen badge and ledger."""
    embed = ui.push_embed(Kind.STRATEGY_SIGNAL, plan.ticker, plan.direction, plan.strategy,
                          description=_strategy_levels(plan))
    ui.apply_chrome(embed, kind=Kind.STRATEGY_SIGNAL,
                    level=getattr(plan, "confidence_level", None), plan_id=plan.plan_id,
                    link_base=config.ADMIN_PUBLIC_URL)
    embed.add_field(name="Plan (v2)", value=strategy_plan_line(plan), inline=False)
    for name, value, inline in _market_on_open_fields(plan):
        embed.add_field(name=name, value=value, inline=inline)
    for name, value in (("Entry", plan.trigger_price), ("Stop", plan.stop_loss), ("TP1", plan.tp1)):
        embed.add_field(name=name, value=f"{value:.2f}")
    if plan.tp2 is not None:
        embed.add_field(name="TP2", value=f"{plan.tp2:.2f}")
    embed.add_field(name="Ledger", value=("main" if plan.ledger == "main" else
                    "weak — P&L tracked separately, never summed into main"), inline=False)
    _add_regime_field(embed, plan)   # v239: after the ledger
    _add_intraday_field(embed, plan)   # v259: after the regime line
    return embed


def build_strategy_simple_embed(plan) -> "discord.Embed":
    """The simple-channel mirror of a strategy signal (v110 §6.1): the same
    identity as the full embed, with the levels block and one context line,
    and no fields, so it reads on a phone. Replaces the plain ``str`` that
    `_send_alerts` could never send as ``embed=``."""
    description = f"{_strategy_levels(plan)}\n{strategy_plan_line(plan)} · ledger {plan.ledger}"
    description = "\n".join([description, *market_on_open_lines(plan),
                             *(line for _, line, _ in regime_fields(plan)),
                             *(value for _, value, _ in intraday_fields(plan))])   # v259
    embed = ui.push_embed(Kind.STRATEGY_SIGNAL, plan.ticker, plan.direction, plan.strategy,
                          description=description)
    ui.apply_chrome(embed, kind=Kind.STRATEGY_SIGNAL,
                    level=getattr(plan, "confidence_level", None), plan_id=plan.plan_id,
                    link_base=config.ADMIN_PUBLIC_URL)
    embed.entry_price = plan.trigger_price    # v227: spoken "buy at <entry>"
    return embed


def _alert_detail(level: int, all_ok: bool) -> str:
    """``Lv4 ⭐`` for a clean top setup, ``Lv3 ⚠️ review`` when a gate failed."""
    if not all_ok:
        return f"Lv{level} ⚠️ review"
    return f"Lv{level} ⭐" if level >= 4 else f"Lv{level}"


from .snapshots import _snapshot_and_diff
from .requirements import _sources_str
from .plan_table import (_v2_plan, plan_numbers_for_display, leg_rows, cohort_line,
                         stop_figures_for_display)
from .execution_embeds import build_ticket_embed, ticket_band_line, ticket_gap_line


log = logging.getLogger(__name__)


def _branches_field(plan, is_bull: bool, stop: float, stop_pct: float) -> tuple:
    """The "If it gets there" field: the stretch target from the scenario
    (target text is out of v115's scope), the stop from the display funnel."""
    level_word = "resistance" if is_bull else "support"
    opposite_word = "support" if is_bull else "resistance"
    if plan.target2_price is not None:
        first = (f"Continues past {level_word} 1 → next stop {plan.target2_price:.2f} "
                 f"(+{plan.target2_distance_pct:.1f}%)")
    else:
        first = f"Continues past {level_word} 1 → no further level found for a stretch target"
    second = (f"Reverses at {level_word} 1 → pulls back toward {opposite_word} at "
              f"{stop:.2f} ({stop_pct:.1f}%)")
    return ("🔀 If it gets there", f"{first}\n{second}", False)


def _short_notice_text(item, nums, plan_v2) -> str:
    """The extra-lane execution notice for this item ("" for a base alert), from the
    same plan_numbers_for_display values the rest of the alert quotes."""
    return alert_notice(plan_v2, getattr(item, "candidate_context", None), nums,
                        currency=config.CURRENCY_SYMBOL)


def _short_notice_fields(item, nums, plan_v2) -> list:
    notice = _short_notice_text(item, nums, plan_v2)
    return [(SHORT_FIELD, notice, False)] if notice else []


QUOTE_FIELD = "Quote"
_KIND_WORDS = {"trade": "live trade", "mid": "bid/ask mid", "yf-1m": "Yahoo 1-min bar"}


def _print_age_s(plan) -> "float | None":
    """Seconds from the quote's timestamp to the plan's issue; None unless both parse."""
    try:
        seconds = (datetime.fromisoformat(plan.issued_at)
                   - datetime.fromisoformat(plan.quote_at)).total_seconds()
    except (AttributeError, TypeError, ValueError):
        return None
    return max(0.0, seconds)


def _quote_head(plan, kind: str) -> str:
    """The v171 line: which price, its age to issue and the session."""
    if not getattr(plan, "price_confirmed", None) or kind == "scan":
        text = "Price not confirmed live (scan price)"
    else:
        text = f"Price: {_KIND_WORDS.get(kind, kind)}"
        age = _print_age_s(plan)
        if age is not None:
            text += f", {age:.0f} s"
    session = getattr(plan, "quote_session", None)
    if session and session != "regular":
        text += f", {session}"
    return text


def _quote_label(plan, kind: str, ticker: "str | None") -> "str | None":
    """v262: the freshness line from the plan's stamped fields."""
    return freshness.label_line(
        ticker=ticker or getattr(plan, "ticker", None) or "", kind=kind,
        confirmed=getattr(plan, "price_confirmed", None),
        session=getattr(plan, "quote_session", None),
        quote_at=getattr(plan, "quote_at", None), issued_at=getattr(plan, "issued_at", None))


def quote_line(plan, ticker: "str | None" = None) -> "str | None":
    """v171 D5: which price this plan was built from, its age and session; None
    for an unstamped plan, so pre-v171 rendering is unchanged. v262: plus one
    freshness line below (still-stale age, last close, delayed feed) when the
    stamped fields call for one."""
    kind = getattr(plan, "quote_kind", None)
    if kind is None:
        return None
    text = _quote_head(plan, kind)
    label = _quote_label(plan, kind, ticker)
    return text if label is None else f"{text}\n{label}"


def _quote_target(item):
    return item.plan_v2 if getattr(item, "plan_v2", None) is not None else item.plan


GAP_RISK_FIELD = "Position risk"
BAND_STOP_FIELD = "Stop band"


def _gap_risk_fields(item) -> list:
    plan = _v2_plan(item)
    lines = ((BAND_STOP_FIELD, ticket_band_line(plan)), (GAP_RISK_FIELD, ticket_gap_line(plan)))
    return [(name, line, False) for name, line in lines if line is not None]


def _quote_fields(item) -> list:
    ticker = getattr(getattr(item, "result", None), "ticker", None)
    line = quote_line(_quote_target(item), ticker)
    return [(QUOTE_FIELD, line, False)] if line else []


def _add_quote_field(embed, item) -> None:
    for name, value, inline in _quote_fields(item):
        embed.add_field(name=name, value=value, inline=inline)


def build_embed(item, explanation, perf_stats, open_positions_warning, chart_filename,
                htf_info: dict = None, layout: str = "detailed") -> discord.Embed:
    """
    htf_info, when provided, is the dict analyze._scan_one builds from regime.get_htf_bias():
        {"htf_bias": "bullish"|"bearish", "counter_trend": bool, "ema_period": int, "horizon_key": str}
    Counter-trend setups get a ⚠️ warning field added to the embed.

    Fields are accumulated into `sections` (keyed by
    presentation.SECTION_ORDER) as (name, value, inline) tuples as they're
    computed, then flushed in that fixed order at the end -- so the field
    ORDER on the embed is always the same regardless of which optional
    fields happen to apply to this particular item.

    layout: "detailed" (default) shows every section this bot has always
    shown. "compact" drops the "Confirmed by" line, counter-trend warning,
    "what changed" section, "if it gets there" branches, track record, and
    position-limit warning -- keeping only a shortened headline, the trade
    plan table, and (in place of B2's two separate pedigree fields) a single
    one-line quality summary -- to fit more alerts on screen at once. Purely
    a rendering choice; no scoring or filtering changes.
    """
    result, plan, conf = item.result, item.plan, item.conf
    is_bull = result.trend == "bullish"
    all_ok = item.all_requirements_met
    compact = layout == "compact"
    plan_v2 = _v2_plan(item)
    # v110: title, push line, stripe and footer all come from the registry.
    # The ⭐ stays in the title: the scan summary's ✨ looks for it.
    embed = ui.push_embed(Kind.SETUP_ALERT, result.ticker, result.trend,
                          _alert_detail(conf.level, all_ok))

    sections: dict[str, list[tuple]] = {k: [] for k in ui.SECTION_ORDER}
    # v62 D4: the plan is the first thing on the first screenful.  Keep all
    # price selection behind the established legacy/v2 cutover funnel, and
    # every stop figure with it -- a v115-clamped v2 stop must read the same
    # in the headline and the branches.
    nums = plan_numbers_for_display(plan_v2, {
        "entry": plan.entry,
        "stop_loss": plan.stop_loss,
        "take_profit": plan.take_profit,
        "target2": plan.target2_price,
    })
    stop_pct, stop_r = stop_figures_for_display(plan_v2, nums, plan)
    sections["headline"].extend(_short_notice_fields(item, nums, plan_v2))
    sections["plan"].extend(_quote_fields(item))
    sections["plan"].extend(_gap_risk_fields(item))
    sections["plan"].extend(_market_on_open_fields(plan_v2))
    sections["plan"].extend(regime_fields(plan_v2))   # v239
    sections["plan"].extend(intraday_fields(plan_v2))   # v259: the last plan-table field

    unmet = [(requirement.label, requirement.detail)
             for requirement in item.requirements if not requirement.passed]
    blocked = ui.blocked_by_field(unmet)
    if blocked is not None:
        sections["blocked"].append(blocked)

    heat_blocked = getattr(item, "heat_blocked", None)
    if heat_blocked is not None:
        # Blocking is FLAGGED, never hidden (Edge plan E7) -- the alert
        # still posts with this headline field, suggested size 0, so the
        # operator always sees what the cap cost them.
        sections["headline"].append((
            "⛔ ENTRY BLOCKED — portfolio heat cap",
            (f"Open heat {heat_blocked['open_heat']}% / cap {heat_blocked['cap']}% — "
             f"suggested size **0 shares**. Close or trim a position to free heat."),
            False,
        ))

    # Flagged on every alert that day, exactly like heat_blocked above: the
    # tightened gates already decided what posts, and this tells the reader
    # what kind of day the survivors were found on so they can apply their
    # own judgement to entry timing.
    opex_note = opex.badge()
    if opex_note is not None:
        sections["headline"].append((opex_note[0], opex_note[1], False))

    cluster_blocked = getattr(item, "cluster_blocked", None)
    if cluster_blocked is not None:
        # Same flagged-not-hidden pattern as the portfolio heat cap above
        # (Edge plan E8).
        tickers_str = ", ".join(cluster_blocked.get("cluster", [])) or "—"
        sections["headline"].append((
            "⛔ ENTRY BLOCKED — correlated cluster",
            (f"Correlated with {tickers_str} (cluster heat {cluster_blocked['correlated_heat']}% / "
             f"cap {cluster_blocked['cap']}%) — suggested size **0 shares**."),
            False,
        ))

    kill_blocked = getattr(item, "kill_switch_blocked", None)
    if kill_blocked is not None:
        # Kill switch (Edge plan E47): same flagged-not-hidden pattern as
        # the E7/E8 blocks above -- informed, not blind. Unlike those two,
        # release is manual-only (`!killswitch off`), never automatic.
        sections["headline"].append((
            f"⛔ ENTRIES PAUSED (kill switch: {kill_blocked.get('reason')})",
            "Suggested size **0 shares** — a human needs to review before this re-engages (`!killswitch off`).",
            False,
        ))

    intraday = getattr(item, "intraday", None)
    if intraday is not None:
        # Edge plan E29: a LIVE-ONLY annotation. The stop-entry trigger is
        # still the daily one -- this only tells the operator whether the
        # 1h tape is currently on the plan's side. It is deliberately NOT a
        # backtest filter (no honest intraday history to fold-test it), so
        # it must never be presented as validated, and `None` (no data)
        # renders nothing at all rather than a misleading "against".
        sections["headline"].append((
            "⏱ Intraday timing",
            ("✔ confirms — last 1h close is on the plan's side of today's VWAP"
             if intraday else
             "⚠️ against — last 1h close is on the wrong side of today's VWAP; "
             "the daily trigger is unchanged, but entering now fights the tape"),
            False,
        ))

    sections["quality"].append(ui.confidence_field(conf.level, conf.score))

    line = cohort_line(plan_v2) if plan_v2 is not None else None
    if line:
        sections["quality"].append(("Cohort", line, False))

    # "Why follow this" (Task B6) -- always added (both compact and detailed
    # layouts) when a v2 plan exists, regardless of which branch above fired,
    # so the follow_score composite and its component breakdown are visible
    # even in compact mode where the two-field pedigree pair is dropped.
    if plan_v2 is not None:
        today = datetime.now(timezone.utc).date()
        score = follow_score(plan_v2, today=today)
        breakdown = follow_breakdown(plan_v2, today)
        breakdown_line = " · ".join(
            f"{label} +{pts:.0f}" if "quality" not in label else label
            for label, pts in breakdown
        )
        sections["quality"].append(ui.follow_field(score, breakdown_line))

    # combined_from always has at least the representative's own entry (set
    # during dedup), so the confirming strategy/horizon combo(s) are always
    # shown -- not just when more than one merged in.
    if not compact:
        confirmations = ", ".join(f"{c['strategy']} ({c['horizon_key']})" for c in item.combined_from)
        extra = f"  +{len(item.combined_from)-1} more horizon(s)" if len(item.combined_from) > 1 else ""
        sections["headline"].append(("Setup", f"{result.strategy}{extra}", True))
        sections["headline"].append(("Confirmed by", confirmations, False))
    else:
        sections["headline"].append(("Setup", result.strategy, True))
    sections["headline"].append(("Swing type", result.horizon_label, True))

    if htf_info and htf_info.get("counter_trend") and not compact:
        ema_p = htf_info["ema_period"]
        htf_bias_word = htf_info["htf_bias"].capitalize()
        signal_word = "Bullish" if is_bull else "Bearish"
        sections["warnings"].append((
            "📉 Counter-trend signal",
            (
                f"{signal_word} setup, but this ticker's own {ema_p}-day EMA trend is **{htf_bias_word}** "
                f"(higher-timeframe bias for {htf_info['horizon_key']} horizon). "
                "Counter-trend setups have a lower base probability of following through."
            ),
            False,
        ))

    # Always run -- this is the snapshot WRITE (updates the on-disk "last
    # seen" numbers for this ticker/horizon/direction combo), not just a
    # read, so the NEXT scan/!check of this same combo still diffs
    # correctly even when this particular embed is rendered compact.
    what_changed = _snapshot_and_diff(item)
    if not compact and what_changed:
        sections["changes"].append(("🔄 What changed since last scan", what_changed, False))

    if not compact:
        sections["branches"].append(_branches_field(plan, is_bull, nums["stop_loss"], stop_pct))

        if perf_stats["closed"] > 0:
            wr = perf_stats["win_rate"]
            sections["track_record"].append((
                f"Track record @ Lv{conf.level}",
                f"{wr:.0f}% win rate ({perf_stats['wins']}W/{perf_stats['losses']}L, {perf_stats['closed']} closed)",
                True,
            ))
        else:
            sections["track_record"].append((f"Track record @ Lv{conf.level}", "No closed trades yet at this level", True))

        if open_positions_warning:
            sections["warnings"].append(("⚠️ Position limit", open_positions_warning, False))

    for key in ui.SECTION_ORDER:
        for name, value, inline in sections[key]:
            embed.add_field(name=name, value=value, inline=inline)

    headline = ui.plan_headline(
        direction=result.trend,
        entry=nums["entry"],
        target=nums["take_profit"],
        stop=nums["stop_loss"],
        target_pct=plan.target_distance_pct,
        stop_pct=-abs(stop_pct),
        r=stop_r,
    )
    embed.description = f"{headline}\n{explanation[:3500]}"
    if chart_filename:
        embed.set_image(url=f"attachment://{chart_filename}")
    ui.apply_chrome(embed, kind=Kind.SETUP_ALERT, level=conf.level, blocked=blocked is not None,
                    plan_id=plan_v2.plan_id if plan_v2 else None,
                    link_base=config.ADMIN_PUBLIC_URL)
    embed.entry_price = nums["entry"]    # v273: the level check compares it with the simple embed's
    return embed


def build_simple_alert(item) -> discord.Embed:
    """Build the execution-feed ticket for a live v2 plan, else the legacy mirror."""
    plan_v2 = _v2_plan(item)
    if plan_v2 is not None and config.PLAN_ENGINE_V2 == "on":
        embed = build_ticket_embed(item, plan_v2)
    else:
        embed = _legacy_simple_alert(item)
    nums = plan_numbers_for_display(plan_v2, {
        "entry": item.plan.entry, "stop_loss": item.plan.stop_loss,
        "take_profit": item.plan.take_profit, "target2": item.plan.target2_price})
    notice = _short_notice_text(item, nums, plan_v2)
    if notice:
        embed.add_field(name=SHORT_FIELD, value=notice, inline=False)
    _add_quote_field(embed, item)
    _add_regime_field(embed, plan_v2)   # v239: both branches
    _add_intraday_field(embed, plan_v2)   # v259: both branches, after the regime line
    return embed


def _legacy_simple_alert(item) -> discord.Embed:
    """The DISCORD_CHANNEL_TRADES_SIMPLE_ID mirror of a full alert: the same
    signal stripped to the fields needed to act on it -- ticker, direction,
    confidence level + score, horizon, setup, entry, TP1, TP2, SL. No chart is
    generated or attached (that is the point: this channel stays readable on a
    phone and costs no render time), no track record, no sizing, no
    requirement annotations, no plan buttons.

    A coloured embed rather than a plain string. Its accent reports confidence;
    direction stays explicit in the title and shared ANSI headline. Entry/TP1/TP2/SL are packed onto ONE line, each carrying its
    own emoji label (🎯/💰/💰/🛑) so which number is which stays unambiguous
    even without the old one-per-line layout.

    Prices come from plan_numbers_for_display() -- the SAME funnel
    _build_trade_plan_table() feeds the full embed from -- so the two channels
    can never quote different numbers for one signal. Anything that moves
    pricing (the PLAN_ENGINE_V2 cutover included) moves both at once.
    """
    result, plan, conf = item.result, item.plan, item.conf
    plan_v2 = _v2_plan(item)

    nums = plan_numbers_for_display(plan_v2, {
        "entry": plan.entry, "stop_loss": plan.stop_loss,
        "take_profit": plan.take_profit, "target2": plan.target2_price})
    stop_pct, stop_r = stop_figures_for_display(plan_v2, nums, plan)

    # "Setup" is the full embed's Setup field (the generating strategy) plus
    # the confluence methods that confirmed the target -- Fib, VWAP, EMA,
    # structure, ... -- which is the part that says WHY the level is there.
    # The full embed splits these across two places ("Setup" in the headline,
    # "Target confirmed by" in the plan table); one line is enough here.
    setup = result.strategy
    sources = _sources_str(plan.target_sources)
    if sources != "n/a":
        setup = f"{setup} · {sources}"

    plan_line = f"🎯 Entry **{nums['entry']:.2f}**  ·  💰 TP1 **{nums['take_profit']:.2f}**"
    tp2 = nums["target2"]
    if tp2 is not None:
        plan_line += f"  ·  💰 TP2 **{tp2:.2f}**"
    elif plan_v2 is not None:
        # v2 scale-out plans manage the runner to a trailing stop instead of
        # a fixed second target -- say so rather than silently dropping the
        # field, same convention as the full embed's leg_rows().
        plan_line += "  ·  💰 TP2 **trail**"
    plan_line += f"  ·  🛑 SL **{nums['stop_loss']:.2f}**"

    headline = ui.plan_headline(
        direction=result.trend, entry=nums["entry"], target=nums["take_profit"],
        stop=nums["stop_loss"], target_pct=plan.target_distance_pct,
        stop_pct=-abs(stop_pct), r=stop_r,
    )
    embed = ui.push_embed(
        Kind.SETUP_SIMPLE, result.ticker, result.trend, f"Lv{conf.level}",
        description=(
            f"{headline}\n"
            f"Confidence: {ui.confidence_label(conf.level, conf.score)}\n"
            f"Horizon: {result.horizon_label}\n"
            f"Setup: {setup}\n\n"
            f"{plan_line}"
        ),
    )
    ui.apply_chrome(embed, kind=Kind.SETUP_SIMPLE, level=conf.level,
                    plan_id=plan_v2.plan_id if plan_v2 else None,
                    link_base=config.ADMIN_PUBLIC_URL)
    embed.entry_price = nums["entry"]    # v227: the entry the plan line prints
    return embed
