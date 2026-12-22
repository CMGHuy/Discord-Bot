import asyncio
import functools
import logging
import time

from swingbot import config
from swingbot.bot_core import bot
from swingbot.core import presentation as ui
from swingbot.core.scanning import engine as scan_engine
from swingbot.core.scanning import scan_events
from swingbot.core.scanning.short_candidates import admitted_short_modes
from swingbot.core.infra import events
from swingbot.core.infra.feed_posts import record_feed_post
from swingbot.core.infra.posted_log import log_posted
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.presentation import kinds
from swingbot.core.presentation.kinds import Kind
from swingbot.core.analytics.rank import rank_plans
from swingbot.core.market.session import market_today
from . import cooldown, prepared_posts
from .prepared_posts import MessageRef, PreparedPost, channel_id_of

log =logging.getLogger(__name__)

def _ordered_alerts(alerts: list, today=None) -> list:
    """Splits `alerts` (each a (embed, chart_path, plan_or_none) tuple)
    into plan-carrying and legacy groups, ranks the plan-carrying group
    by analytics.rank.rank_plans (THE shared ordering -- see Plan A
    Task A18), and returns plan-carrying alerts first (highest
    follow_score first), then every legacy (no-plan) alert in its
    original scan order, unchanged. rank_plans is given the plan
    objects directly and returns them in ranked order; this function
    re-derives the alert tuple order from that ranked plan-object list
    rather than re-scoring anything itself, so there is exactly one
    place (analytics.rank) that ever computes follow_score."""
    plan_alerts = [a for a in alerts if a[2] is not None]
    legacy_alerts = [a for a in alerts if a[2] is None]

    ranked_plans = rank_plans([a[2] for a in plan_alerts], today=today)
    by_plan_id = {id(a[2]): a for a in plan_alerts}
    ranked_alert_tuples = [by_plan_id[id(p)] for p in ranked_plans]

    return ranked_alert_tuples + legacy_alerts


def digest_payload(plans: list, today, max_n: int) -> list:
    """VALIDATED-only, follow_score-ranked, capped at max_n -- the exact
    same top_plans() ranking (Task B17) with one extra filter: WEAK
    plans never appear in the curated digest even though they stay
    fully visible in !plans and in live alerts (this Part's Global
    Constraint: 'never suppress WEAK plans' applies to the FULL
    surface, not to this one deliberately-curated shortlist)."""
    from swingbot.commands.stats import top_plans

    validated_only = [p for p in plans if p.badge == "VALIDATED"]
    return top_plans(validated_only, max_n, today=today)


def _held_line(held: int) -> str:
    """v152 D3: the digest's held-alert suffix; empty when nothing was held."""
    return f" · {held} alert(s) held by the symbol cooldown today" if held > 0 else ""


async def _post_daily_digest(channel) -> None:
    """Posts the curated 'Top plans today' digest right after the
    trading session closes for the day (see _check_session_transition's
    'session just closed' edge) -- gated on config.DAILY_DIGEST_ENABLED,
    default off. Reuses _fake_item_from_plan/build_embed exactly like
    !top (Task B17) so the digest embeds are pixel-identical to what a
    user would see running !top themselves."""

    from swingbot.core.planning.plan_store import PlanStore
    from swingbot.commands.stats import _fake_item_from_plan
    from swingbot.core.scanning.embeds import build_embed
    from swingbot.commands.views import PlanActionView

    plans = PlanStore().all()
    top = digest_payload(plans, market_today(), config.DIGEST_MAX_PLANS)
    held_line = _held_line(await asyncio.to_thread(cooldown.held_today))
    if not top:
        await channel.send(content=kinds.content_line(
            Kind.DIGEST, "", detail="no VALIDATED plans qualified today") + held_line)
        return

    # v110 §4: one registry content line for the whole batch, on its first
    # embed -- it replaces the separate "📌 Top plans today" header message.
    header = kinds.content_line(
        Kind.DIGEST, "", detail=f"{len(top)} VALIDATED plan(s), ranked by follow score") + held_line
    for index, plan in enumerate(top):
        item = _fake_item_from_plan(plan)
        embed = build_embed(item, "", {"closed": 0}, None, None, layout="compact")
        view = PlanActionView(plan.plan_id, author_id=None)
        kwargs = {"embed": embed, "view": view}
        if index == 0:
            kwargs["content"] = header
        view.message = await channel.send(**kwargs)
        log_posted(embed, getattr(plan, "ticker", None), channel, kind=Kind.DIGEST)


def cap_alerts(items: list, max_alerts: int | None = None) -> tuple:
    """Alert-flood control for big universes: full alerts for the best
    `max_alerts` by follow score, a digest line for the rest -- ranked,
    not truncated arbitrarily."""
    cap = max_alerts if max_alerts is not None else getattr(config, "MAX_ALERTS_PER_SCAN", 10)
    ranked = sorted(items, key=lambda i: (getattr(i, "follow_score", None)
                                          or getattr(i, "quality_score", 0) or 0),
                    reverse=True)
    return ranked[:cap], ranked[cap:]


def route_channel_id(item) -> str:
    """Task E86: top-confidence VALIDATED plans stay in the main alerts
    channel; everything else goes to the firehose channel when one is
    configured (empty DISCORD_CHANNEL_FIREHOSE_ID = no behavior change).

    v32 Task 11: was tier-A (quality.py's own top quality_score band,
    score >= 75); tier is retired, replaced by confidence LEVEL 5 (the top
    of the 1-5 legacy scale -- UNIFIED_CONFIDENCE stayed default-off after
    v32's VALIDATION FAIL, see docs/superpowers/plans/
    v32-train-preregistration.md) -- the number that actually gates
    whether an alert fires, which tier never did."""
    firehose = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    plan = getattr(item, "plan", None)
    top_level = plan is not None and getattr(plan, "confidence_level", None) == 5 \
        and getattr(plan, "badge", "") == "VALIDATED"
    if top_level or not firehose:
        return config.DISCORD_CHANNEL_TRADES_ID
    return firehose


def _simple_alert_channel():
    """The channel object for DISCORD_CHANNEL_TRADES_SIMPLE_ID, or None.

    Optional by design, exactly like DISCORD_CHANNEL_FIREHOSE_ID: leaving the
    var blank is the supported way to turn the simple mirror off, so an unset
    value is a debug line, not a warning. A set-but-unresolvable id IS worth a
    warning -- that's a misconfiguration, not a choice. Resolved once per
    batch rather than per alert since get_channel is a cache lookup that
    cannot change mid-batch.
    """
    chan_id = getattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "") or ""
    if not chan_id:
        log.debug("DISCORD_CHANNEL_TRADES_SIMPLE_ID not set; simple alerts disabled.")
        return None
    try:
        channel = bot.get_channel(int(chan_id))
    except (TypeError, ValueError):
        log.warning("DISCORD_CHANNEL_TRADES_SIMPLE_ID=%r is not a valid channel id; "
                    "simple alerts disabled for this batch.", chan_id)
        return None
    if channel is None:
        log.warning("Simple-alerts channel %s not found (is the bot in that guild, "
                    "and can it see the channel?); simple alerts skipped.", chan_id)
    return channel


DEEP_SCAN_NOTE = ("Watchlist candidates for Monday -- forming setups at relaxed "
                  "thresholds (NOT alerts, NOT validated signals)")


def deep_scan_report(items: list) -> str:
    """Task E87: renders the Saturday weekend-deep-scan candidate list --
    NOT alerts, just a curated heads-up for Monday. Pure formatting; see
    weekend_deep_scan() for how `items` gets built from a relaxed-threshold
    scan pass. v110: the 🔭 header is the SYSTEM embed's title (recap.py),
    and each candidate leads with its ▲/▼."""
    lines = [DEEP_SCAN_NOTE]
    for it in sorted(items, key=lambda i: -(i.quality_score or 0))[:15]:
        glyph = ui.direction_glyph(getattr(it.plan, "direction", ""))
        lines.append(f"{glyph} {it.ticker:<6} {it.plan.strategy:<18} "
                     f"q{it.quality_score} — {ui.fmt_pct(it.trigger_distance_pct)} from trigger")
    return "\n".join(lines)


def _append_overflow_digest(to_send: list, overflow: list, follow_score) -> None:
    """Name every capped-out plan in the last posted alert's footer.

    Index rather than unpack: engine.py emits 4-tuples, and a fixed 3-name
    unpack once raised before any send, losing every alert."""
    overflow_plans = [a[2] for a in overflow if len(a) > 2 and a[2] is not None]
    digest_items = [(p.ticker, round(follow_score(p))) for p in overflow_plans]
    if not digest_items:
        return
    digest = "+%d more: %s" % (len(digest_items),
                               ", ".join(f"{t} ({s})" for t, s in digest_items))
    if not to_send:  # v263: early posts spent the cap, so no embed carries the digest
        log.info("alert cap used by early posts; %d plan(s) not posted: %s",
                 len(digest_items), digest)
        return
    last_embed = to_send[-1][0]
    existing_footer = last_embed.footer.text if last_embed.footer else None
    last_embed.set_footer(text=f"{existing_footer} | {digest}" if existing_footer else digest)


def _destination(destination, firehose_channel, firehose_id: str, plan, route_by_confidence: bool):
    """The channel one alert posts to: the caller's, or the firehose (Task E86)."""
    if not (route_by_confidence and firehose_channel is not None and plan is not None):
        return destination
    target_id = route_channel_id(type("I", (), {"plan": plan})())
    return firehose_channel if target_id == firehose_id else destination


#: v170 A7: the feed panel rides only on the plan-backed v2 ticket.
_TICKET_KINDS = frozenset({Kind.TICKET_PLACE, Kind.TICKET_DO_NOT_PLACE})


def _ticket_view(simple_embed, plan):
    """The feed panel for a v2 ticket mirror, else None: a strategy-signal or
    legacy mirror has no plan for the buttons to answer for. Never raises: a
    panel that cannot be built posts the ticket without buttons rather than
    costing the mirror its ping."""
    try:
        if plan is None or getattr(simple_embed, "kind", None) not in _TICKET_KINDS:
            return None
        from swingbot.commands.views import feed_view
        view = feed_view(plan.plan_id)
    except Exception as exc:
        swallowed(log, "scan.ticket_view", exc, "simple ticket for %s: posting without buttons",
                  getattr(plan, "ticker", "?"), exc_info=True)
        return None
    return view if view.children else None


def prepare_mirror(simple_channel, simple_embed, plan) -> PreparedPost | None:
    """v276: the mirror's send, built and not sent; None when nothing posts."""
    if simple_channel is None or not simple_embed:
        return None
    return PreparedPost(
        role="mirror", channel=simple_channel, channel_id=channel_id_of(simple_channel),
        kwargs=ui.push_kwargs(simple_embed, view=_ticket_view(simple_embed, plan)),
        after=functools.partial(after_mirror_post, plan, embed=simple_embed,
                                channel=simple_channel))


async def after_mirror_post(plan, message_ref, acked_at, *, embed, channel) -> None:
    """v276: what follows the mirror's ack (the result consumer may run it)."""
    log_posted(embed, getattr(plan, "ticker", None), channel)
    # v227: the site speaks it
    await asyncio.to_thread(record_feed_post, embed, getattr(plan, "ticker", None))


async def _mirror(simple_channel, simple_embed, plan) -> bool:
    """Post the simple-channel mirror with its content line; True once it
    landed. A failure never costs the real alert -- it keeps its ping."""
    if simple_channel is None or not simple_embed:
        return False
    try:
        post = prepare_mirror(simple_channel, simple_embed, plan)
        sent = await prepared_posts.send_post(post)
        await post.after(sent.ref, sent.acked_at)
    except Exception as exc:
        log.warning("Could not post simple alert for %s to channel %s: %s "
                    "-- full alert will notify instead.",
                    getattr(plan, "ticker", "?"),
                    getattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", ""), exc,
                    exc_info=True)
        return False
    return True


#: v273: alert.posted's per-stage timings, measured with time.monotonic() in one
#: process (simple_to_full_s is two time.time() acks in the bot). Null when absent.
POSTED_STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s",
                     "simple_to_full_s")


def _signal_clock(plan, analysed_at: float | None,
                  now: float | None = None) -> tuple[float | None, bool]:
    """(seconds from "frame analysed" to now, clamped). The passed stamp, else the
    registry's, else (None, False). A wall clock that stepped back gives (0.0, True)."""
    at = analysed_at
    if at is None:
        at = scan_events.analysed_at(getattr(plan, "plan_id", None))
    if at is None:
        return None, False
    raw = (time.time() if now is None else now) - at
    return round(max(0.0, raw), 3), raw < 0


def _signal_to_post_s(plan, analysed_at: float | None) -> float | None:
    """Seconds from "frame analysed" to now: the passed stamp, else the registry's,
    else None. Never negative (a wall clock can step backwards)."""
    return _signal_clock(plan, analysed_at)[0]


def _emit_alert_posted(plan, *, analysed_at: float | None = None,
                       stages: dict | None = None,
                       acked_at: float | None = None) -> None:
    """One `alert.posted` per full alert Discord accepted. signal_to_post_s is
    frame analysed -> Discord ack (None with no stamp); scan_start_to_post_s is
    time since the last scan started. v273: the POSTED_STAGE_KEYS from `stages`
    (None when absent), `clamped`, and any other `stages` key as an extra field
    (fallback, level_mismatch). Plan-less legacy alerts emit nothing.
    acked_at (v276) is the Discord ack, so signal_to_post_s keeps measuring
    signal -> ack when the dispatcher sends the post."""
    if plan is None:
        return
    stages = stages or {}
    seconds, clamped = _signal_clock(plan, analysed_at, now=acked_at)
    base = {"ticker": getattr(plan, "ticker", None),
            "horizon": getattr(plan, "horizon_key", None),
            "direction": getattr(plan, "direction", None),
            "signal_to_post_s": seconds,
            "scan_start_to_post_s": scan_events.seconds_since_scan_start(),
            "clamped": clamped,
            **{key: stages.get(key) for key in POSTED_STAGE_KEYS}}
    events.emit("alert.posted", **{**stages, **base})


def _emit_simple_posted(plan, *, analysed_at: float | None,
                        acked_at: float | None = None) -> None:
    """v273: one `alert.simple_posted` per simple-first mirror Discord accepted;
    simple_signal_to_post_s is frame analysed -> that ack (`acked_at`, v276, when
    the hook runs later than the ack; else now). Plan-less: nothing."""
    if plan is None:
        return
    seconds, clamped = _signal_clock(plan, analysed_at, now=acked_at)
    events.emit("alert.simple_posted", ticker=getattr(plan, "ticker", None),
                horizon=getattr(plan, "horizon_key", None),
                direction=getattr(plan, "direction", None),
                simple_signal_to_post_s=seconds, clamped=clamped)


def prepare_alert_post(send_to, embed, chart_path, plan, mirrored: bool, view_cls, *,
                       record_post: bool = False, analysed_at: float | None = None,
                       stages: dict | None = None) -> PreparedPost:
    """v276: one full alert's send, built and not sent: content line, plan
    buttons, silent=True only once the mirror landed (the alerts channel
    forces it regardless). The chart rides as `attachment_path`."""
    view = view_cls(plan.plan_id, author_id=None) if plan is not None else None
    kwargs = {**ui.push_kwargs(embed), "silent": mirrored}
    if view is not None:
        kwargs["view"] = view
    return PreparedPost(
        role="full", channel=send_to, channel_id=channel_id_of(send_to), kwargs=kwargs,
        attachment_path=chart_path or None,
        after=functools.partial(after_alert_post, plan, embed=embed, channel=send_to,
                                view=view, record_post=record_post,
                                analysed_at=analysed_at, stages=stages))


def _bind_view(view, message_id: int) -> None:
    """v276: bind the plan panel to its posted message. Never raises: a post
    Discord accepted must not turn into a failure that gets re-posted."""
    try:
        bot.add_view(view, message_id=message_id)
    except Exception as exc:
        swallowed(log, "ops.alert_view_bind", exc,
                  "plan panel for message %s not bound; its buttons still route by custom_id",
                  message_id, level=logging.WARNING)


async def after_alert_post(plan, message_ref, acked_at, *, embed, channel, view,
                           record_post, analysed_at, stages) -> None:
    """v276: what follows the full alert's ack, in today's order."""
    log_posted(embed, getattr(plan, "ticker", None), channel)
    emitted = {"analysed_at": analysed_at, "acked_at": acked_at}
    if stages is not None:
        emitted["stages"] = stages
    _emit_alert_posted(plan, **emitted)   # v261; v273 stages; v276 ack time
    if view is not None:
        _bind_view(view, message_ref.message_id)
    if record_post and plan is not None:
        await asyncio.to_thread(cooldown.record, plan, "posted")


async def _post_alert(send_to, embed, chart_path, plan, mirrored: bool, view_cls,
                      *, record_post: bool = False,
                      analysed_at: float | None = None,
                      stages: dict | None = None) -> MessageRef:
    """Send one full alert and run what follows its ack.
    record_post (v152 D3, scheduled path only): write the 'posted' cooldown
    row once Discord accepted the send -- a failed send records nothing.
    Returns the sent MessageRef; analysed_at (v263) stamps `alert.posted`;
    stages (v273) carries the simple-first row's stage timings into alert.posted."""
    post = prepare_alert_post(send_to, embed, chart_path, plan, mirrored, view_cls,
                              record_post=record_post, analysed_at=analysed_at,
                              stages=stages)
    sent = await prepared_posts.send_post(post)
    await post.after(sent.ref, sent.acked_at)
    return sent.ref


async def _deliver_alert(destination, alert: tuple, *, simple_channel, firehose_channel,
                         firehose_id: str, route_by_confidence: bool, apply_cooldown: bool,
                         analysed_at: float | None = None, mirror_landed: bool = False,
                         on_mirrored=None, reraise: bool = False,
                         stages: dict | None = None) -> "MessageRef | None":
    """Deliver one alert: pick the channel, mirror, post. Called by _send_alerts
    (the scan batch) and by the alert outbox sender (alert_delivery, v263).
    Returns the full alert's MessageRef (`.id` is the message id), or None when
    the post raised (logged).

    The outbox sender alone passes the last three (v263): `mirror_landed`
    (an earlier attempt's mirror landed: post none, keep the full alert
    silent), `on_mirrored` (awaited once this attempt's mirror landed) and
    `reraise` (the post's error is raised, not returned as None); `stages` (v273)
    is handed to `alert.posted`.

    PlanActionView is imported lazily here rather than at module top to avoid
    a circular import: views.py imports from
    swingbot.core.planning.plan_store, and scanning.py is imported very early
    during bot startup (bot_core.py registers commands from every
    swingbot/commands/* module) -- a top-level import is safe today (no
    cycle exists), but the lazy import documents the intent and costs
    nothing at this call frequency (once per alert message, not per scan
    tick)."""
    from swingbot.commands.views import PlanActionView

    # Tolerant unpack: engine.py emits 4-tuples (..., simple_embed), but the
    # legacy 3-tuple shape is still built by hand in tests. A missing 4th
    # element just means "no simple mirror for this one".
    embed, chart_path, plan = alert[0], alert[1], alert[2]
    simple_embed = alert[3] if len(alert) > 3 else None
    send_to = _destination(destination, firehose_channel, firehose_id, plan,
                           route_by_confidence)
    # ONE ping per signal, from the simple channel: the mirror goes FIRST
    # and its success decides whether the full alert is silenced.
    mirrored = mirror_landed or await _mirror(simple_channel, simple_embed, plan)
    if mirrored and not mirror_landed and on_mirrored is not None:
        await on_mirrored()
    # v110 s6.2: each send is isolated -- one failure is logged with its
    # traceback and the rest of the batch still posts.
    try:
        return await _post_alert(send_to, embed, chart_path, plan, mirrored, PlanActionView,
                                 record_post=apply_cooldown, analysed_at=analysed_at,
                                 stages=stages)
    except Exception:
        log.warning("Could not post alert for %s -- the rest of the batch still posts.",
                    getattr(plan, "ticker", None) or getattr(embed, "title", "?"),
                    exc_info=True)
        if reraise:
            raise
        return None


async def _hold_by_cooldown(alerts: list) -> tuple[list, list]:
    """v152 D3: split a scheduled batch into (kept alerts, held plans).

    Runs before ranking and the cap, so a held alert sends neither its full
    alert nor its simple mirror and the overflow footer names only what
    survived. A legacy (plan-less) alert always passes. A held plan is
    recorded 'suppressed'. Both cooldown calls fail open and never raise."""
    kept, held = [], []
    for alert in alerts:
        plan = alert[2]
        if plan is not None and await asyncio.to_thread(cooldown.suppressed, plan):
            held.append(plan)
            await asyncio.to_thread(cooldown.record, plan, "suppressed")
            continue
        kept.append(alert)
    return kept, held


async def _send_alerts(destination, alerts, route_by_confidence: bool = False, *,
                       apply_cooldown: bool = False, cap_used: int = 0) -> list:
    """alerts: list of (embed, chart_path, plan_or_none, simple_text_or_none)
    tuples; the 4th element is optional (see the unpack below).

    Notification policy: the alerts channel (DISCORD_CHANNEL_TRADES_ID)
    never notifies at all -- it is resolved through silence()
    (swingbot/core/infra/silent_channel.py), which forces silent=True on every
    send regardless of the `silent` kwarg built below. Alerts are still
    delivered and still rendered in full there; they just don't ping.

    The `mirrored` flag below therefore only governs destinations that are
    NOT the alerts channel -- the firehose, and the `ctx` a user ran
    `!check` in: those are silenced only once the signal has actually been
    mirrored to DISCORD_CHANNEL_TRADES_SIMPLE_ID, so a missing or failed
    mirror can never leave a signal unannounced everywhere at once.

    Every plan-carrying alert gets a PlanActionView(plan.plan_id,
    author_id=None) attached (any user may click); legacy (no-plan) alerts
    get no view. Each alert is delivered by _deliver_alert.

    `route_by_confidence` (Task E86) is opt-in and OFF by default: it re-routes
    below-top-confidence alerts to DISCORD_CHANNEL_FIREHOSE_ID (when configured) via
    route_channel_id(). Only the automatic scheduled/UI-triggered scan
    paths pass True -- a user's own `!check`/`!scan` command result must
    keep posting back to wherever they invoked it (`ctx`), never get
    silently redirected mid-command.

    `apply_cooldown` (v152 D3) is passed True by the scheduled session scan
    only: an alert whose (ticker, direction, horizon_key) was posted within
    ALERT_SYMBOL_COOLDOWN_HOURS is held -- before the cap -- and every post
    that lands is recorded. Returns the held plans ([] when the flag is off).
    The plan and its trade are already in the book; only the post is held.

    `cap_used` (v263) is the number of MAX_ALERTS_PER_SCAN slots this scan's
    early posts already took; this pass sends at most what is left.
    """
    from swingbot.core.analytics.rank import follow_score

    # Alert-flood control (Task E77): _ordered_alerts already ranks by
    # follow_score (rank_plans, THE shared ordering), so the cap is applied
    # directly to that ranked list.
    held: list = []
    if apply_cooldown:
        alerts, held = await _hold_by_cooldown(alerts)
    ordered = _ordered_alerts(alerts)
    cap = max(0, getattr(config, "MAX_ALERTS_PER_SCAN", 10) - cap_used)
    to_send, overflow = ordered[:cap], ordered[cap:]
    if overflow:
        _append_overflow_digest(to_send, overflow, follow_score)

    firehose_id = getattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "") or ""
    firehose_channel = bot.get_channel(int(firehose_id)) if route_by_confidence and firehose_id else None
    simple_channel = _simple_alert_channel()

    for alert in to_send:
        await _deliver_alert(destination, alert, simple_channel=simple_channel,
                             firehose_channel=firehose_channel, firehose_id=firehose_id,
                             route_by_confidence=route_by_confidence,
                             apply_cooldown=apply_cooldown)
    return held


async def post_short_universe(destination, *, bot=None, require_confirmation: bool = True,
                              route_by_confidence: bool = False, apply_cooldown: bool = False,
                              held: list | None = None) -> list:
    """V118-4: the SHORT extra-universe pass and its alerts.

    Only ever called AFTER the base alerts were sent, so a cold extra fetch
    cannot hold back a ready watchlist alert. Off (default): returns [] with
    no fetch. A recap/display-only caller never calls this and stays base-only.
    v152 D3: `apply_cooldown` is forwarded to _send_alerts; the plans it held
    are appended to `held` when one is given. Returns the short alerts.
    """
    if not admitted_short_modes(config):
        return []
    short_alerts = await scan_engine.run_short_universe_scan(
        require_confirmation=require_confirmation, bot=bot,
        progress=scan_engine.ScanProgress())
    short_held = await _send_alerts(destination, short_alerts,
                                    route_by_confidence=route_by_confidence,
                                    apply_cooldown=apply_cooldown)
    if held is not None:
        held.extend(short_held)
    return short_alerts


async def send_then_short(destination, base_alerts, *, bot=None, require_confirmation: bool = True,
                          route_by_confidence: bool = False, apply_cooldown: bool = False,
                          cap_used: int = 0) -> list:
    """Send the base alerts, THEN run the extra lane (the scheduled-path invariant).
    Returns every plan the v152 cooldown held across both ([] without it).
    cap_used (v263) credits the base alerts only: the short lane never posts early."""
    credit = {"cap_used": cap_used} if cap_used else {}
    held = list(await _send_alerts(destination, base_alerts,
                                   route_by_confidence=route_by_confidence,
                                   apply_cooldown=apply_cooldown, **credit))
    await post_short_universe(destination, bot=bot, require_confirmation=require_confirmation,
                              route_by_confidence=route_by_confidence,
                              apply_cooldown=apply_cooldown, held=held)
    return held
