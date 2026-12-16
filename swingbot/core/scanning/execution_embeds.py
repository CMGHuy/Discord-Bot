"""Discord rendering for the v81 execution feed.

Message wording is projected by presentation.instructions. This module picks
the v110 registry kind for each message, adds the ANSI price block where the
kind carries one (NEW SETUP ticket, ENTRY fill, RESULT close), and applies the
shared chrome.
"""
import dataclasses
import datetime as dt
import logging

import discord

from swingbot import config
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.events import earnings_snapshot
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.core import presentation as ui
from swingbot.core.presentation import kinds, tokens
from swingbot.core.presentation.instructions import (CLOSE_AT_MARKET, DO_NOT_PLACE, Instruction,
                                                     Money, block_warnings, instruction_for,
                                                     money_from, ticket_for, total_r)
from swingbot.core.presentation.band_stop import band_stop_line
from swingbot.core.presentation.gap_risk import gap_risk_line
from swingbot.core.presentation.kinds import Family, Kind

from .plan_table import _sizing_snapshot

log = logging.getLogger(__name__)


#: feed transition -> registry kind; "filled" and "closed" are styled in _event_style.
_EVENT_KINDS = {
    "be_moved": Kind.BE_MOVED,
    "tp1_partial": Kind.TP1_HIT,
    "stop_moved": Kind.MOVE_STOP,
    "cancelled_expired": Kind.EXPIRED,
    "cancelled_invalidated": Kind.INVALIDATED,
    "cancelled_risk_cap": Kind.RISK_CAP,
    "cancelled_limit": Kind.CANCEL,
    "cancelled_gap_through_stop": Kind.CANCEL,
    "cancelled_trade_deleted": Kind.CANCEL,   # v189 A7
    "cancelled_open_through_stop": Kind.INVALIDATED,     # v192
    "cancelled_gap_no_reclaim": Kind.EXPIRED,            # v192
    "gap_reclaim_order": Kind.RECLAIM_ORDER,             # v192
}


def _result_detail(kind: Kind, r: float | None) -> str:
    """Expired / invalidated carry only their grey ⏹️ mark (the label names them);
    a closed trade reads its outcome from R."""
    if kind in (Kind.EXPIRED, Kind.INVALIDATED):
        return kinds.outcome_mark(kind.name.lower())
    return kinds.outcome_detail(kinds.outcome_for_r(r), r)


#: Closes of a filled trade: their title leads with the outcome icon and
#: carries R and the settled money (partner, 2026-11-30).
_TRADE_CLOSE_KINDS = frozenset({Kind.EXITED, Kind.CLOSE_AT_MARKET})


def _settled_money(money: Money | None) -> str | None:
    if money is None or money.realized_amount is None:
        return None
    return tokens.fmt_money(money.realized_amount, money.currency)


def _title_parts(kind: Kind, r: float | None, money: Money | None) -> tuple[str, str | None]:
    """(detail, icon) for the title and push line. A trade close with an R
    reads ``💰 ... · WIN +1.8R · +€35.31``; everything else is unchanged."""
    if kind in _TRADE_CLOSE_KINDS and r is not None:
        outcome = kinds.outcome_for_r(r)
        return kinds.closed_detail(outcome, r, _settled_money(money)), kinds.outcome_badge(outcome)
    return (_result_detail(kind, r) if kind.family is Family.RESULT else ""), None


def render(instruction: Instruction, kind: Kind, *, block: str | None = None,
           r: float | None = None, money: Money | None = None) -> discord.Embed:
    """Registry title and push line; body = ANSI block (if any), warnings,
    bold headline, instruction lines."""
    detail, icon = _title_parts(kind, r, money)
    embed = ui.push_embed(kind, instruction.ticker, instruction.direction, detail, icon=icon)
    body = [*instruction.warnings, f"**{instruction.headline}**", *instruction.lines]
    embed.description = "\n".join([block, *body] if block else body)
    ui.apply_chrome(embed, kind=kind, level=instruction.level, r=r, plan_id=instruction.plan_id,
                    link_base=config.ADMIN_PUBLIC_URL)
    return embed


def _entry(plan) -> float:
    return plan.entry_price if plan.entry_price is not None else plan.trigger_price


def _move_pct(entry: float | None, exit_price: float | None, direction: str) -> float | None:
    if not entry or exit_price is None:
        return None
    sign = 1 if direction == "bullish" else -1
    return (exit_price - entry) / entry * 100 * sign


def plan_levels_block(plan, entry: float | None) -> str:
    """A plan's levels block from ``entry`` (trigger for a ticket, fill for an entry)."""
    return ui.levels_block(direction=plan.direction, entry=entry, stop=plan.stop_loss,
                           tp1=plan.tp1, tp2=plan.tp2)


def plan_result_block(plan, exit_price: float | None, r: float | None) -> str:
    """A plan's RESULT block: entry → exit / stop and the realised R."""
    return ui.result_headline(direction=plan.direction, entry=plan.entry_price,
                              exit_price=exit_price, stop=plan.stop_loss,
                              pct=_move_pct(plan.entry_price, exit_price, plan.direction), r=r)


def _ticket_money(plan) -> Money:
    """The ticket's money: the same sizing snapshot scan_run logs the paper
    trade from in the same scan (v170 §1); unsized when there is none."""
    sizing = _sizing_snapshot(_entry(plan), plan) or {}
    return money_from(sizing.get("shares"), config.CURRENCY_SYMBOL)


def ticket_gap_line(plan) -> str | None:
    """The order block's v183 gap-risk line for a v2 plan, from the same sizing
    snapshot the ticket's share count uses; None for longs, rule-stop and
    pre-v183 plans, so their alerts are unchanged."""
    if plan is None:
        return None
    return gap_risk_line(_sizing_snapshot(_entry(plan), plan), currency=config.CURRENCY_SYMBOL)


def ticket_band_line(plan) -> str | None:
    """The band's shared order-block explanation in the configured currency."""
    return band_stop_line(plan, currency=config.CURRENCY_SYMBOL)


def _with_gap_line(instruction: Instruction, plan) -> Instruction:
    lines = tuple(line for line in (ticket_band_line(plan), ticket_gap_line(plan)) if line is not None)
    return dataclasses.replace(instruction, lines=(*instruction.lines, *lines)) if lines else instruction


def _ticket_earnings(plan) -> tuple:
    """v267 § 4: the report times for the order line's earnings warning. Read only
    with MARKETDATA_LAYER "on", where the scan already warmed the snapshot; in
    off/count the read is a synchronous, timeout-less yfinance call, so no
    warning. () on a failed or unconfirmed query too."""
    if config.MARKETDATA_LAYER != "on":
        return ()
    try:
        snap = earnings_snapshot(plan.ticker, asker=Asker.SCAN)
    except Exception as exc:  # noqa: BLE001 - a warning line must never block the alert
        swallowed(log, "scan.ticket_earnings", exc, "earnings read failed for %s", plan.ticker,
                  level=logging.DEBUG)
        return ()
    return snap.reports if snap.query_ok else ()


def build_ticket_embed(item, plan, *, now: dt.datetime | None = None) -> discord.Embed:
    """Render a new v2 alert's order ticket, posted at ``now`` (default: the clock)."""
    instruction = _with_gap_line(ticket_for(
        plan, logged=item.paper_logged, not_logged_reason=item.not_logged_reason,
        money=_ticket_money(plan),
        warnings=block_warnings(heat=getattr(item, "heat_blocked", None),
                                cluster=getattr(item, "cluster_blocked", None),
                                kill=getattr(item, "kill_switch_blocked", None)),
        level=item.conf.level,
        earnings_reports=_ticket_earnings(plan) if item.paper_logged else (),
        now=now or dt.datetime.now(dt.timezone.utc),
    ), plan)
    kind = Kind.TICKET_DO_NOT_PLACE if instruction.verb == DO_NOT_PLACE else Kind.TICKET_PLACE
    embed = render(instruction, kind, block=plan_levels_block(plan, plan.trigger_price))
    embed.entry_price = plan.trigger_price    # v227: spoken "buy at <entry>"
    return embed


#: v189 A7: a close with no exit behind it (the trade record was deleted) is
#: shown as a withdrawn plan -- no result block, no R stripe.
_NO_EXIT_CLOSE_KINDS = {"trade_deleted": Kind.INVALIDATED}


def _event_style(plan, event, instruction: Instruction) -> tuple:
    """(kind, ANSI block or None, realised R or None) for one feed event."""
    if event.transition == "closed":
        no_exit = _NO_EXIT_CLOSE_KINDS.get(event.detail.get("reason"))
        if no_exit is not None:
            return no_exit, None, None
        exit_price = event.detail.get("exit_price")
        r = total_r(plan, exit_price)
        kind = Kind.CLOSE_AT_MARKET if instruction.verb == CLOSE_AT_MARKET else Kind.EXITED
        return kind, plan_result_block(plan, exit_price, r), r
    if event.transition == "filled":
        return Kind.FILLED, plan_levels_block(plan, event.detail["entry_price"]), None
    return _EVENT_KINDS.get(event.transition, Kind.PLAN_UPDATE), None, None


def _linked_trade(plan_id: str) -> dict | None:
    """The plan's paper-trade record in any status (TradeLog.trade_for_plan),
    or None. Never raises: a failed lookup renders the message without $.
    Imported here, not at module level, to keep scanning's import graph as
    it was."""
    if not plan_id:
        return None
    try:
        from swingbot.core.tracking.performance import TradeLog
        return TradeLog().trade_for_plan(plan_id)
    except Exception as exc:
        swallowed(log, "scan.linked_trade", exc,
                  "execution feed: trade lookup failed for plan %s", plan_id, exc_info=True)
        return None


def _event_money(plan) -> Money:
    """Lifecycle money from the plan's linked paper record (v170 §1): share
    counts and dollars from one record, so a trade opened at one balance is
    never re-sized against a later one. No linked record (or one without
    shares): today's sizing snapshot for the share counts, as before v170,
    and no dollar figure at all."""
    trade = _linked_trade(plan.plan_id)
    if trade and trade.get("shares"):
        return money_from(trade["shares"], config.CURRENCY_SYMBOL,
                          realized_amount=trade.get("realized_pnl_amount"))
    sizing = _sizing_snapshot(_entry(plan), plan) or {}
    return money_from(sizing.get("shares"), config.CURRENCY_SYMBOL, priced=False)


def build_instruction_embed(plan, event) -> discord.Embed:
    """Render one lifecycle event for the execution feed."""
    money = _event_money(plan)
    instruction = instruction_for(plan, event, money=money)
    kind, block, r = _event_style(plan, event, instruction)
    return render(instruction, kind, block=block, r=r, money=money)
