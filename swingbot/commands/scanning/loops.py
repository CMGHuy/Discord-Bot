import asyncio
import datetime as dt
import functools
import logging
import time

import discord
from discord.ext import tasks

from swingbot import config
from swingbot.config import auto_reload_if_changed
from swingbot.core.scanning import engine as scan_engine
from swingbot.bot_core import bot, in_session, SESSION_TZ, install_reload_signal_handler, on_config_reload
from swingbot.core.marketdata.data import get_current_price_batch
from swingbot.core.scanning.fetch import _run_bounded
from swingbot.core.infra.silent_channel import silence
from swingbot.core.infra.logsetup import apply_log_level
from swingbot.core.db import write_failure
from swingbot.core.db.repositories.market_shock import market_shock_repo
from swingbot.core.infra import event_catalogue
from swingbot.core.infra import events as event_log
from swingbot.core.infra import pitr_watch
from swingbot.core.infra.swallowed import swallowed
from swingbot.core import presentation as ui
from swingbot.core.marketdata.watchlist import load_watchlist
from swingbot.core.scanning import outlook_session
from swingbot.core.scanning import structure as analysis_structure
from swingbot.core.tracking import live_loss_watch as loss_watch
from . import loop_guard
from . import alert_delivery, book_status, cooldown, equity_recorder, monitor_liveness, notices, ops_watch, outlook, presence, recap, runstate
from .alerts import _send_alerts, send_then_short

log = logging.getLogger(__name__)

trade_log = scan_engine.trade_log
_ready_announcement_sent = False

#: v263: the 60 s trade_monitor tick and every stream-woken pass run under this
#: one lock, so they never overlap and a level is acted on once (spec Part B).
#: Read as loops._MONITOR_LOCK at call time (tests swap it per event loop).
_MONITOR_LOCK = asyncio.Lock()


def _refresh_priority_tickers() -> list[str]:
    """Tickers whose market data is operationally urgent during a backlog."""
    tickers: list[str] = []
    try:
        from swingbot.core.planning.plan_store import PlanStore
        tickers.extend(plan.ticker for plan in PlanStore().open_plans())
    except Exception as exc:
        log.debug("market_data_refresh: could not read open plans for priority: %s", exc)
    try:
        # Construct a short-lived reader so this projection cannot use a
        # stale scan-engine TradeLog snapshot.
        from swingbot.core.tracking.performance import TradeLog
        tickers.extend(trade.get("ticker") for trade in TradeLog().get_trades(
            status="open", limit=None
        ))
    except Exception as exc:
        log.debug("market_data_refresh: could not read open trades for priority: %s", exc)
    return [ticker for ticker in tickers if ticker]


def _ops_channel():
    """Where health notices go. Falls back to the alerts channel when no
    dedicated ops channel is configured -- a safety net that needs
    configuring before it works is one that will not be armed when it
    matters. Deliberately NOT wrapped in silence(): this must notify."""
    chan_id = config.DISCORD_CHANNEL_OPS_ID or config.DISCORD_CHANNEL_TRADES_ID
    if not chan_id:
        return None
    return bot.get_channel(int(chan_id))


async def _maybe_escalate_health(failures: int, exc: Exception) -> None:
    """One alert per outage, once the failure streak crosses the threshold."""
    if failures < int(config.HEALTH_ALERT_AFTER_FAILURES):
        return
    if runstate.get_alert_active():
        return
    channel = _ops_channel()
    if channel is None:
        return
    last = runstate.last_success_iso() or "never"
    # Unguarded on purpose: a failed send must leave the alert inactive so the
    # next failing tick retries it (session_scan logs the exception).
    await channel.send(**ui.push_kwargs(notices.health_alert_embed(failures, last, exc)))
    runstate.set_alert_active(True)


async def _post_health_recovered() -> None:
    channel = _ops_channel()
    if channel is None:
        return
    await channel.send(**ui.push_kwargs(notices.health_recovered_embed()))


async def _halt_on_store_failure(exc: Exception) -> None:
    """v116: the book could not record what the scan was issuing. Pause the
    scheduled scan (the partner unpauses from the admin UI), tell ops now --
    not after HEALTH_ALERT_AFTER_FAILURES ticks -- and mark the heartbeat so
    the admin's health signal shows it."""
    try:
        runstate.set_scan_paused(True)
    except Exception:
        log.exception("store-write halt: could not set the pause flag; the database is "
                      "likely down, and every tick fails until it is back")
    runstate.record_store_write_failure(exc)
    channel = _ops_channel()
    if channel is not None:
        await notices.send_guarded(channel, notices.store_write_halt_embed(exc),
                                   what="store-write halt notice")


async def _run_scan_posting_partial(channel, *, early_post: bool = False, **scan_kwargs) -> list:
    """run_scan + post its alerts; a store-write halt still posts what it built.

    Trades logged before the halting plan write are in the book, and the next
    scan would skip them as already open -- so their alerts go out now, then
    the halt propagates to pause scanning. On success the alerts are
    returned for the caller to post, as before.

    v263: only `_scan_and_send` turns `early_post` on, handing the scan a
    waker bound to this tick's loop; whether the scan then posts early is
    ALERT_EARLY_POST's call, read once by the scan. The admin-UI scan,
    !check / /scan and the recap leave it off and stay on the end-of-scan
    path. Early alerts never ride a halt, so the re-post below cannot post
    one twice; it sends at most the MAX_ALERTS_PER_SCAN slots they left.
    """
    if early_post:
        scan_kwargs["early_post_wake"] = alert_delivery.waker(bot, asyncio.get_running_loop())
    try:
        return await scan_engine.run_scan(**scan_kwargs)
    except write_failure.StoreWriteHalt as halt:
        if halt.alerts:
            credit = {"cap_used": _early_posted(scan_kwargs)} if early_post else {}
            await _send_alerts(channel, halt.alerts, route_by_confidence=True, **credit)
        raise


def _early_posted(scan_kwargs: dict) -> int:
    """How many alerts this scan already posted early (v263)."""
    return len(getattr(scan_kwargs.get("progress"), "early_alerts", None) or ())


async def _post_cooldown_note(held: list) -> None:
    """v152 D3: one silent line on the ops channel (else the alerts channel)
    when the scheduled scan held >= 1 alert -- the held count stays visible
    with the digest off. Guarded like notices.send_guarded: any failure is
    one WARNING and never raises into the scan."""
    if not held:
        return
    try:
        note = cooldown.held_note(held)
        channel = _ops_channel()
        if channel is not None:
            await channel.send(content=note, silent=True)
    except Exception:
        log.warning("cooldown: could not post the held-alerts note", exc_info=True)


async def _scan_and_send(channel, progress) -> tuple[list, list]:
    """The scheduled tick's scan and post: returns (early + end-pass alerts, held plans).

    v263: early alerts already posted count against MAX_ALERTS_PER_SCAN, so
    the end pass is capped at the remainder. The returned list feeds the
    summary and the "nothing new" branch, so an early-only scan still posts
    its summary."""
    # v209: the only caller that steps the market-shock state (spec § Gating).
    alerts = await _run_scan_posting_partial(
        channel, early_post=True, require_confirmation=True, bot=bot, progress=progress,
        step_shock=True)
    early = list(progress.early_alerts)
    # v152 D3: the only caller that applies the per-symbol cooldown -- the
    # admin-UI scan, !check and the store-write-halt re-post never do.
    held = await send_then_short(channel, alerts, bot=bot, require_confirmation=True,
                                 route_by_confidence=True, apply_cooldown=True,
                                 cap_used=len(early))
    await _post_kill_listing(progress.posted_before_kill)
    return early + alerts, held


def _kill_listing_text(tickers: list[str]) -> str:
    return ("⚠️ Kill switch engaged mid-scan. Posted before it engaged, not withdrawn: "
            f"{', '.join(tickers)}. Every alert after it carries the kill label.")


async def _post_kill_listing(tickers: list[str]) -> None:
    """v263: one notifying line on the ops channel (else the alerts channel)
    naming the tickers posted early before the kill switch engaged. Any
    failure is one WARNING and never raises into the scan."""
    if not tickers:
        return
    try:
        channel = _ops_channel()
        if channel is not None:
            await channel.send(content=_kill_listing_text(tickers))
    except Exception as exc:
        swallowed(log, "scan.loops.kill_listing", exc,
                  "kill switch: could not post the posted-before-kill listing", exc_info=True)


def _exit_failure_text(failure: dict) -> str:
    return (f"⚠️ Exit not recorded: {failure['ticker']} plan `{failure['plan_id']}` -- "
            f"observed {failure['reason']} exit at {failure['exit_price']:.2f}. "
            "The book still shows the position open; check it by hand.")


async def _post_ext_notices(notices: list[str]) -> None:
    """v267 § 4: every EXT_ENTRIES flip (the brake's trip, a manual change, the
    admin clear) posts one line on the ops channel (else the trades channel).
    Never raises into the monitor tick."""
    if not notices:
        return
    channel = _ops_channel()
    if channel is None:
        log.error("extended-hours notice(s) not posted and no ops channel is configured: %s",
                  " | ".join(notices))
        return
    for notice in notices:
        try:
            await channel.send(content=notice)
        except Exception as exc:
            swallowed(log, "scan.loops.ext_notice", exc,
                      "could not post the extended-hours notice", exc_info=True)


async def _post_exit_failures(failures: list[dict]) -> None:
    """v189 D3.3: an exit the plan manager could not record after one retry is
    never silent -- one line per plan on the ops channel (else the trades
    channel). Not silent(): it must notify. A failed send is one WARNING and
    never raises into the monitor tick."""
    if not failures:
        return
    channel = _ops_channel()
    if channel is None:
        log.error("exit not recorded for %d plan(s) and no ops channel is configured: %s",
                  len(failures), ", ".join(f["plan_id"] for f in failures))
        return
    for failure in failures:
        try:
            await channel.send(content=_exit_failure_text(failure))
        except Exception as exc:
            swallowed(log, "scan.loops.exit_failure_notice", exc,
                      "could not post the exit-failure notice for plan %s",
                      failure.get("plan_id"), exc_info=True)


#: v267 § 7: the overnight feed status last copied onto the bot heartbeat row,
#: and when (time.monotonic()).
_overnight_feed_stamped: dict | None = None
_overnight_feed_stamped_s: float = 0.0
#: A read whose verdicts match the stamp only refreshes `at` this often.
_FEED_RESTAMP_S = 60.0
_FEED_VERDICTS = ("quotes", "minute_bars")


def _feed_stamp_due(status: dict, now_s: float) -> bool:
    """A first read, a changed verdict, or a stale `at` (once a minute)."""
    stamped = _overnight_feed_stamped
    if stamped is None or any(status.get(k) != stamped.get(k) for k in _FEED_VERDICTS):
        return True
    return status != stamped and now_s - _overnight_feed_stamped_s >= _FEED_RESTAMP_S


def _stamp_overnight_feed(now_s: float | None = None) -> None:
    """v267 § 7: copy this process's overnight feed read onto the bot
    heartbeat row for the admin's status block (the admin never polls): at
    once when quotes / minute_bars change, else at most once a minute to keep
    `at` current, since every read stamps a new `at`. Nothing before the
    first read; a failed write is retried next pass; never raises."""
    global _overnight_feed_stamped, _overnight_feed_stamped_s
    from swingbot.core.planning import plan_manager
    status = plan_manager.overnight_feed_status()
    now_s = time.monotonic() if now_s is None else now_s
    if status.get("at") is None or not _feed_stamp_due(status, now_s):
        return
    if runstate._update_heartbeat({"overnight_feed": status}):
        _overnight_feed_stamped, _overnight_feed_stamped_s = status, now_s


async def _prune_alert_posts() -> None:
    """v152 D3: the nightly alert_posts trim (keeps max(window, 7 days));
    a failure is logged, never raised."""
    try:
        removed = await asyncio.to_thread(cooldown.prune)
        log.info("daily_recap: pruned %d alert_posts row(s)", removed)
    except Exception:
        log.warning("daily_recap: could not prune alert_posts", exc_info=True)


async def _prune_shock_readings() -> None:
    """v209: drop market_shock_readings older than SHOCK_READINGS_KEEP_DAYS. Retention,
    not detector behaviour, so it runs in every MARKET_SHOCK_MODE; idempotent when a
    recap is skipped. A failure is logged, never raised."""
    try:
        cutoff = (dt.datetime.now(dt.timezone.utc)
                  - dt.timedelta(days=int(config.SHOCK_READINGS_KEEP_DAYS)))
        removed = await asyncio.to_thread(market_shock_repo().prune_before, cutoff)
        log.info("daily_recap: pruned %d market_shock_readings row(s)", removed)
    except Exception as exc:
        swallowed(log, "ops.prune_shock_readings", exc,
                  "daily_recap: could not prune market_shock_readings", exc_info=True)


@tasks.loop(minutes=config.SCAN_INTERVAL_MINUTES)
async def session_scan():
    # The entire tick's real work is wrapped in a try/except (see below) so
    # ONE bad tick -- a transient network error, a malformed price bar, any
    # unhandled exception anywhere inside run_scan()'s pandas/network-heavy
    # pipeline -- can never take the whole loop down. Without this,
    # discord.py's tasks.Loop logs the traceback once and then just STOPS
    # calling this function forever (reconnect=True only auto-retries
    # discord-connection-related errors, not a generic exception raised by
    # our own scan code) -- silently, with no further log lines at all,
    # which is exactly the "bot went quiet and never scanned again" failure
    # mode seen before. Catching everything here guarantees a scan attempt
    # every SCAN_INTERVAL_MINUTES no matter what happened on the last one.
    try:
        await _session_scan_tick()
    except Exception as exc:
        log.exception("session_scan tick failed -- will retry on the next scheduled tick "
                       "(every %d min) instead of stopping the loop entirely", config.SCAN_INTERVAL_MINUTES)
        failures = runstate.record_tick_failure(exc)
        if write_failure.halts_issuance(exc):
            await _halt_on_store_failure(exc)
        try:
            await _maybe_escalate_health(failures, exc)
        except Exception:
            log.exception("session_scan: health escalation itself failed")
    else:
        if runstate.record_tick_success():
            try:
                await _post_health_recovered()
            except Exception:
                log.exception("session_scan: health recovery notice failed")


def _refresh_snapshot_safely() -> None:
    try:
        from swingbot.core.analytics.snapshots import refresh_snapshot
        refresh_snapshot()
    except Exception:
        log.warning("post-scan snapshot refresh failed", exc_info=True)


def _log_not_ready(now_str: str, f: dict | None) -> None:
    not_ready_parts = []
    if f and (f["scenarios_found"] > 0 or f["tickers"] > 0):
        if f.get("failed_min_confluence", 0):
            not_ready_parts.append(f"{f['failed_min_confluence']} below min strategies")
        if f.get("failed_min_confidence", 0):
            not_ready_parts.append(f"{f['failed_min_confidence']} below min confidence")
        if f.get("awaiting_confirmation", 0):
            not_ready_parts.append(f"{f['awaiting_confirmation']} awaiting confirmation")
        not_ready_log_str = (", ".join(not_ready_parts) + " — ") if not_ready_parts else ""
        log.info(
            "Scan detail (%s): %d tickers -> %d scenario(s) found (%d qualifying), %snothing new to post",
            now_str, f["tickers"], f["scenarios_found"], f["fully_qualifying"], not_ready_log_str,
        )


async def _post_quiet_tick(channel, now_str: str, f: dict | None) -> None:
    log.info("Session scan complete at %s — nothing new to post.", now_str)
    _log_not_ready(now_str, f)

    # Healthcheck post -- one short message every scan tick (every
    # SCAN_INTERVAL_MINUTES), even when nothing qualified. Earlier this
    # branch deliberately posted NOTHING to avoid channel noise (see
    # _presence_text()'s docstring -- the bot's Discord presence dot was
    # meant to be the liveness signal instead). Brought back on request:
    # a live presence dot is easy to miss, and watching a message land
    # in the channel every 5 minutes is a much more obvious "yes, it's
    # still alive and actually scanning" signal than checking a status
    # dot next to the bot's name. Kept to one compact line (no embed, no
    # chart) specifically so it doesn't turn into the same noise problem
    # that got this removed the first time.
    open_count = await asyncio.to_thread(trade_log.open_count)
    healthcheck = notices.healthcheck_text(now_str, f, open_count,
                                           config.SIGNAL_CONFIRMATION_SCANS)
    await presence._post_healthcheck(channel, healthcheck)


async def _session_scan_tick():
    # Always refresh the live-status presence first, even on the early-return
    # paths below (paused / outside session / missing channel config) -- the
    # whole point is that this reflects the bot's real current state at least
    # once every SCAN_INTERVAL_MINUTES no matter what else happens this tick.
    await presence._refresh_presence()
    # Write heartbeat file so the admin dashboard can show a live green/red
    # status dot even when the bot is paused or outside the session window.
    await asyncio.to_thread(runstate._write_heartbeat)
    # v261 § Retention: one listdir a tick; deletes only when the NY date changed.
    await asyncio.to_thread(event_log.prune_if_new_day)

    # Resolved once, up front, so the session welcome/goodbye check below
    # can run regardless of pause state (the session boundary is about
    # market hours, not whether scanning itself is paused) -- the rest of
    # the tick still early-returns on paused/off-session/missing-config
    # exactly as before.
    channel = None
    if config.DISCORD_CHANNEL_TRADES_ID:
        # silence() -> nothing posted to the alerts channel notifies; see
        # swingbot/core/infra/silent_channel.py. Wrapped here, at the single place
        # this tick resolves the channel, so the session transition, the
        # healthcheck and every alert below inherit it.
        channel = silence(bot.get_channel(int(config.DISCORD_CHANNEL_TRADES_ID)))
    if channel is not None:
        await presence._check_session_transition(channel)

    if await asyncio.to_thread(runstate.is_scan_paused):
        log.debug("session_scan tick skipped -- scanning is paused")
        return
    if not in_session():
        log.debug("session_scan tick skipped -- outside the session window")
        return
    if channel is None:
        log.warning("DISCORD_CHANNEL_TRADES_ID not set or channel not found; skipping scheduled post.")
        return

    now_str = dt.datetime.now(SESSION_TZ).strftime("%H:%M")
    log.info("Running session scan at %s…", now_str)
    runstate.record_tick_start("scan")
    progress = scan_engine.ScanProgress()
    alerts, held = await _scan_and_send(channel, progress)
    await _post_cooldown_note(held)

    from swingbot.core.charts.cache import purge
    await asyncio.to_thread(purge)

    # Off the event loop: build_snapshot bootstraps every live-loss-watch row
    # (seconds of pure Python). The trade-close paths already run it in worker
    # threads (close_if_live_price_hit / check_near_tp_timeout via to_thread).
    await asyncio.to_thread(_refresh_snapshot_safely)
    await ops_watch.check_missing_days()
    await ops_watch.check_stale_frames()
    await ops_watch.check_provider_health()
    await book_status.post_book_status(channel)

    f = progress.funnel
    if alerts:
        log.info("Posted %d new confirmed signal(s).", len(alerts))
        if f:
            # v110 §5: a SYSTEM embed. "qualifying" and "alerts posted" can
            # legitimately differ (merged duplicates, already-open tickers);
            # scan_gap_note spells that out. ✨ = a ⭐ priority setup posted.
            summary = notices.scan_summary_embed(
                now_str, f, len(alerts), notices.scan_gap_note(f), notices.has_priority(alerts))
            await channel.send(**ui.push_kwargs(summary))
    else:
        await _post_quiet_tick(channel, now_str, f)

    # Refresh again now that this tick's own scan may have changed the open-
    # trade count (a trade closing mid-scan shouldn't have to wait for next
    # tick's presence update to be reflected).
    await presence._refresh_presence()


@tasks.loop(minutes=15)
async def heartbeat():
    """
    Periodic "still alive and here's the state" LOG line only (never posted
    to Discord) -- makes it easy to confirm from the logs alone (Discord UI
    or the admin UI's Logs page) that the process is actually running and
    see its basic status at a glance, without needing to correlate scan-tick
    timestamps. The user-visible "is the bot alive" signal lives on the
    bot's own Discord presence instead (see _refresh_presence(), refreshed
    every session_scan tick -- i.e. at least every SCAN_INTERVAL_MINUTES),
    not in a channel message; this log-only heartbeat is a slower (15 min),
    log-file-only companion to that, unrelated to anything posted in Discord.
    """
    open_count = trade_log.open_count()
    watchlist_size = len(load_watchlist())
    latency_ms = round(bot.latency * 1000) if bot.latency else None
    log.info(
        "Heartbeat -- session=%s scan=%s watchlist=%d open_trades=%d gateway_latency=%sms",
        "active" if in_session() else "inactive", "paused" if runstate.is_scan_paused() else "running",
        watchlist_size, open_count,
        latency_ms if latency_ms is not None else "n/a",
    )

#: Settings whose hot-reload is announced in Discord -> (detail, note) for the
#: CONFIG embed (v110 §5).
_CONFIG_NOTICES = {
    "MIN_ALERT_CONFIDENCE_LEVEL": lambda old, new: (
        f"Min confidence level Lv{old} → Lv{new}",
        f"Next `!check` and scheduled scans will use Lv{new}+."),
    "MIN_TARGET_CONFLUENCE_COUNT": lambda old, new: (
        f"Min strategies confirmed {old} → {new}", ""),
    "SCAN_INTERVAL_MINUTES": lambda old, new: (
        f"Scan interval every {old} min → every {new} min", ""),
    "MIN_RISK_REWARD_RATIO": lambda old, new: (f"Min R:R ratio {old} → {new}", ""),
}


async def _post_config_notices(changed: dict) -> None:
    """One CONFIG embed per announced key that changed; each send guarded."""
    if not config.DISCORD_CHANNEL_TRADES_ID:
        return
    channel = silence(bot.get_channel(int(config.DISCORD_CHANNEL_TRADES_ID)))
    if not channel:
        return
    for key, describe in _CONFIG_NOTICES.items():
        if key in changed:
            detail, note = describe(*changed[key])
            await notices.send_guarded(channel, notices.config_notice_embed(detail, note),
                                       what=f"config-change notice for {key}")


async def _post_manual_close_queue() -> None:
    from swingbot.commands.scanning.lifecycle_delivery import deliver_lifecycle_tick
    await deliver_lifecycle_tick(bot)


@tasks.loop(seconds=30)
async def config_watcher():
    """
    Polls .env mtime every 30 seconds so settings saved via the admin UI
    apply quickly even when the Docker socket isn't mounted (which would
    have allowed an immediate SIGHUP). Without this, changes would only
    take effect at the next scan tick (up to SCAN_INTERVAL_MINUTES away).
    The mtime check is a single stat() syscall -- no file I/O -- so the
    overhead is negligible.

    Also watches for a trigger file written by the admin UI's "Run !check now"
    button. When found, runs a full scan immediately (same as !check all) and
    deletes the trigger file so it doesn't fire again next tick.
    """
    changed = await asyncio.to_thread(auto_reload_if_changed)
    if changed:
        # config.reload() already logged what changed (masked); SIGHUP and
        # this watcher share the one interval/market-data path below.
        if "LOG_LEVEL" in changed:
            apply_log_level(config.LOG_LEVEL)
        _apply_scan_interval_change(changed)
        _apply_structure_cache_change(changed)

        # Notify Discord about key setting changes (v110: CONFIG embeds).
        await _post_config_notices(changed)

    # --- Admin UI manual-close notification queue ---
    await _post_manual_close_queue()

    # --- Admin UI "Run !check now" trigger ---
    if runstate.is_trigger_requested():
        runstate.clear_trigger()
        log.info("Admin UI triggered a manual !check scan.")
        if not config.DISCORD_CHANNEL_TRADES_ID:
            log.warning("DISCORD_CHANNEL_TRADES_ID not set; cannot post scan results.")
            return
        channel = silence(bot.get_channel(int(config.DISCORD_CHANNEL_TRADES_ID)))
        if channel is None:
            try:
                channel = silence(await bot.fetch_channel(int(config.DISCORD_CHANNEL_TRADES_ID)))
            except Exception as _ce:
                log.warning("Could not resolve channel %s for triggered scan: %s", config.DISCORD_CHANNEL_TRADES_ID, _ce, exc_info=True)
                return
        min_lv = config.MIN_ALERT_CONFIDENCE_LEVEL
        # Post a live-updating progress message — same UX as the Discord
        # !check command so the user sees per-ticker progress in real time.
        progress_msg = await channel.send(
            f"🔍 **Manual scan triggered from admin UI** · min confidence Lv{min_lv}"
            f" · crawling data… 0%"
        )
        progress = scan_engine.ScanProgress()

        async def _ui_poll_progress():
            last_shown = None
            while True:
                await asyncio.sleep(2.0)
                if progress.stage == "starting":
                    # Same fix as check_cmd's own poller (v56) -- the
                    # default stage before _sync_run_scan's thread has
                    # done anything, most commonly while queued behind
                    # another scan holding _scan_lock. Without this
                    # branch the generic "Analyzing" label below fires
                    # with a literal 0/0 (0%), indistinguishable from
                    # a genuinely stuck scan.
                    label = "⏳ **Waiting to start** (UI trigger) — queued behind another scan"
                elif progress.stage == "crawling data":
                    pct = round(progress.done / progress.total * 100) if progress.total else 0
                    ticker_bit = f" `{progress.current_ticker}`" if progress.current_ticker else ""
                    label = (
                        f"📡 **Crawling** (UI trigger) — {progress.done}/{progress.total} "
                        f"ticker(s) fetched ({pct}%){ticker_bit}"
                    )
                elif progress.stage == "building alerts":
                    if progress.alerts_total:
                        label = (
                            f"📊 **Building alerts** (UI trigger) — "
                            f"{progress.alerts_done}/{progress.alerts_total} done (generating charts…)"
                        )
                    else:
                        label = (
                            f"📊 **Deduplicating** (UI trigger) — "
                            f"{progress.qualifying_found} qualifying scenario(s) found, merging…"
                        )
                else:
                    ticker_bit = f" `{progress.current_ticker}`" if progress.current_ticker else ""
                    found_bit = (
                        f" · **{progress.qualifying_found} qualifying** so far"
                        if progress.qualifying_found else ""
                    )
                    label = (
                        f"🔬 **Analyzing** (UI trigger) — {progress.done}/{progress.total} "
                        f"ticker·horizon combo(s) ({progress.pct}%){ticker_bit}{found_bit}"
                    )
                if label != last_shown:
                    try:
                        await progress_msg.edit(content=label)
                    except discord.NotFound:
                        return
                    last_shown = label

        poller = asyncio.create_task(_ui_poll_progress())
        try:
            alerts = await _run_scan_posting_partial(
                channel, require_confirmation=False, bot=bot, progress=progress)
        finally:
            poller.cancel()

        await send_then_short(channel, alerts, bot=bot, require_confirmation=False,
                              route_by_confidence=True)
        f = progress.funnel
        if progress.stopped:
            summary = (
                f"🛑 **Triggered scan stopped early** (by the admin UI's Stop button or `!stop`) — "
                f"**{len(alerts)} alert(s)** built from what completed before the stop."
            )
        elif f:
            lv_counts = f.get("conf_level_counts", {})
            lv_breakdown = (
                "  ".join(f"Lv{lv}:{cnt}" for lv, cnt in sorted(lv_counts.items()))
                if lv_counts else "none"
            )
            summary = (
                f"✅ **Triggered scan complete** — {f['tickers']} ticker(s) · "
                f"{f['fully_qualifying']} fully qualifying → **{len(alerts)} alert(s)**\n"
                f"Confidence breakdown: {lv_breakdown}  (min Lv{min_lv})"
            )
        else:
            summary = f"✅ **Triggered scan complete** — {len(alerts)} alert(s) found (min confidence: Lv{min_lv})."
        try:
            await progress_msg.edit(content=summary)
        except discord.NotFound:
            await channel.send(summary)
        log.info("Triggered scan complete — %d alert(s) posted%s.", len(alerts),
                  " (stopped early)" if progress.stopped else "")


async def _post_feed(plan_events) -> list:
    """Return only the plan-event deliveries that reached the Discord feed."""
    from swingbot.core.scanning.embeds import notify_plan_events
    try:
        return await notify_plan_events(bot, plan_events)
    except Exception as exc:
        log.warning("trade_monitor: failed to post plan events: %s", exc, exc_info=True)
        return []


async def _post_plan_events(plan_events) -> None:
    """Deliver feed and follower notices independently, then acknowledge the feed."""
    from swingbot.core.planning import plan_manager
    from . import follow_notify
    deliveries = await _post_feed(plan_events)
    try:
        await follow_notify.notify_followers(bot, plan_events)
    except Exception as exc:
        log.warning("trade_monitor: follower notifications failed: %s", exc, exc_info=True)
    if not deliveries:
        return
    try:
        await asyncio.to_thread(plan_manager.ack_notified, deliveries)
    except Exception as exc:
        log.warning("trade_monitor: could not record feed deliveries (they will be re-sent): %s", exc, exc_info=True)


async def _retry_notifications() -> None:
    """Sweep pending follower notices even when this tick produced no events."""
    from . import follow_notify
    try:
        await follow_notify.retry_pending_notifications(bot)
    except Exception as exc:
        log.warning("trade_monitor: follower notification retry failed: %s", exc, exc_info=True)


async def _resend_plan_notices() -> None:
    """Re-send outstanding notices without fetching prices when no trade is open."""
    from swingbot.core.planning import plan_manager
    try:
        events = await asyncio.to_thread(plan_manager.run_notice_sweep)
    except Exception as exc:
        log.warning("trade_monitor: notice sweep failed: %s", exc, exc_info=True)
        return
    if events:
        await _post_plan_events(events)


async def _live_price_batch(tickers: list) -> dict:
    """Fresh-only live prices for the trade monitor, or {} on failure (see
    _legacy_live_price_batch). v171: count/on use plan_manager.monitor_quotes,
    the fetch the plan manager's tick then reuses from the shared cache."""
    if not tickers:
        return {}
    if config.MARKETDATA_LAYER == "off":
        return await _legacy_live_price_batch(tickers)
    from swingbot.core.planning import plan_manager
    try:
        quotes = await asyncio.to_thread(plan_manager.monitor_quotes, tickers)
    except Exception as exc:
        swallowed(log, "scan.loops.monitor_prices", exc,
                  "trade_monitor: batch price fetch failed: %s", exc, exc_info=True)
        plan_manager.mark_monitor_batch_failed()
        return {}
    return {t: q.price for t, q in quotes.items() if q.price}


async def _legacy_live_price_batch(tickers: list) -> dict:
    """Fresh-only live prices for the trade monitor, or {} on failure.

    One Yahoo request for the whole open book avoids a serial minute-history
    request per ticker. Fresh-only (allow_stale=False): acting on an old
    print could falsely close a trade or satisfy an exit transition.
    Routed through scanning.fetch._run_bounded, not a bare asyncio.to_thread
    (2026-09-17 incident): a hung yfinance call would otherwise wedge this
    @tasks.loop forever. A PROCESS, deliberately -- see _run_bounded.

    A failure is a WARNING (was DEBUG until v111): while it lasts, no open
    trade is checked against its stop or target."""
    if not tickers:
        return {}
    from swingbot.core.planning import plan_manager
    try:
        result = await asyncio.to_thread(
            _run_bounded, functools.partial(get_current_price_batch, allow_stale=False),
            (tickers,), float(getattr(config, "LIVE_PRICE_TIMEOUT_SECONDS", 60)),
            f"trade_monitor: live-price batch of {len(tickers)} ticker(s)")
    except Exception as exc:
        log.warning("trade_monitor: batch price fetch failed: %s", exc, exc_info=True)
        plan_manager.mark_monitor_batch_failed()
        return {}
    if result is None:  # v184: _run_bounded failed or timed out, not merely empty
        plan_manager.mark_monitor_batch_failed()
    return result or {}


async def _record_equity_sample(live_prices: dict) -> None:
    """v172: one equity sample after this tick's closes (see equity_recorder).

    `record_sample` already swallows its own failures; this guard covers the
    thread hand-off itself, so recording can never break the monitor."""
    try:
        await asyncio.to_thread(equity_recorder.record_sample, live_prices)
    except Exception as exc:  # noqa: BLE001 -- recording must never break the monitor
        swallowed(log, "ops.equity_sample_handoff", exc,
                  "trade_monitor: equity sample failed: %s", exc,
                  level=logging.WARNING, exc_info=True)


#: v261: close_if_live_price_hit's trade status -> exit.detected kind. The
#: near-TP timeout/stall close is kind "time"; anything else is not classified.
_EXIT_KINDS = {"loss": "stop", "win": "target"}


def _emit_exits(ticker: str, trades: list, kind: str | None = None, *,
                source: str = "poll", touch_to_detect_s: float | None = None) -> None:
    """One `exit.detected` per closed trade. touch_to_detect_s is the
    print-to-decision time for stream exits and None for poll exits. A `source`
    outside EXIT_SOURCES raises before anything is emitted."""
    if source not in event_catalogue.EXIT_SOURCES:
        raise ValueError(f"unknown exit source {source!r}")
    for trade in trades:
        exit_kind = kind or _EXIT_KINDS.get(trade.get("status"))
        if exit_kind is not None:
            event_log.emit("exit.detected", ticker=ticker, kind=exit_kind,
                           touch_to_detect_s=touch_to_detect_s, source=source)


async def _check_open_ticker(ticker: str, live: float, *, source: str = "poll",
                             touch_to_detect_s: float | None = None) -> tuple[list, bool]:
    """Exact SL/TP check, then the near-TP timeout, for one priced ticker.

    Returns (trades closed, errored). `errored` is True when either call
    raised: that ticker's stops were not (fully) checked this tick (v184).
    A raising close skips the near-TP check, as the loop always did.
    v263: a stream-woken pass passes `source="stream"` and the print-to-decision time; the 60 s tick keeps the defaults."""
    closed_all: list = []
    try:
        closed = await asyncio.to_thread(trade_log.close_if_live_price_hit, ticker, live)
    except Exception as exc:
        log.warning("trade_monitor: close_if_live_price_hit failed for %s: %s", ticker, exc, exc_info=True)
        return closed_all, True
    if closed:
        log.info("trade_monitor: %d trade(s) closed for %s (live=%.4f)", len(closed), ticker, live)
        closed_all.extend(closed)
        _emit_exits(ticker, closed, source=source, touch_to_detect_s=touch_to_detect_s)

    # Near-TP timeout exit: for whatever's STILL open on this ticker
    # after the exact SL/TP check above (a trade that just tapped its
    # real target this same tick is already gone from "open" status by
    # the time this runs) -- locks in profit on a trade that got most
    # of the way to target and then stalled instead of actually
    # touching it. See config.NEAR_TP_TIMEOUT_* / performance.py's
    # check_near_tp_timeout docstring for the exact rule.
    try:
        near_tp_closed = await asyncio.to_thread(trade_log.check_near_tp_timeout, ticker, live)
    except Exception as exc:
        log.warning("trade_monitor: check_near_tp_timeout failed for %s: %s", ticker, exc, exc_info=True)
        return closed_all, True
    if near_tp_closed:
        log.info("trade_monitor: %d trade(s) closed for %s via near-TP timeout (live=%.4f)",
                 len(near_tp_closed), ticker, live)
        closed_all.extend(near_tp_closed)
        _emit_exits(ticker, near_tp_closed, kind="time", source=source,
                    touch_to_detect_s=touch_to_detect_s)
    return closed_all, False


async def _check_open_tickers(tickers: list, live_prices: dict) -> tuple[list, list[str]]:
    """Run `_check_open_ticker` for every ticker with a usable price.

    The skip rule is the close call's own filter (`not live or live <= 0`):
    v184's `unquoted` field reuses it, so it must never drift. Returns
    (all newly closed trades, tickers whose check raised)."""
    all_newly_closed: list = []
    check_errors: list[str] = []
    for ticker in tickers:
        live = live_prices.get(ticker)
        if not live or live <= 0:
            continue
        closed, errored = await _check_open_ticker(ticker, live)
        all_newly_closed.extend(closed)
        if errored:
            check_errors.append(ticker)
    return all_newly_closed, check_errors


async def _run_plan_manager_tick(*, woken: bool = False) -> tuple[list, bool]:
    """v2 plan lifecycle tick (flag-gated; no-op while INTRADAY_MANAGER_V2=false).

    Returns (plan events, raised); a raise is logged and yields no events.
    `woken` (v263): the stream-woken pass; the 60 s tick's call is unchanged."""
    from swingbot.core.planning import plan_manager
    kwargs = {"woken": True} if woken else {}
    try:
        plan_events = await asyncio.to_thread(plan_manager.run_manager_tick, **kwargs)
    except Exception as exc:
        log.warning("trade_monitor: plan manager tick failed: %s", exc, exc_info=True)
        return [], True
    return plan_events, False


#: v263: a plan exit event's close reason -> exit.detected kind (EXIT_KINDS).
#: The stop rows are plan_manager._STOPPED_REASONS (pinned by a test).
_PLAN_EXIT_KINDS: dict[str, str] = {
    "loss": "stop", "scratch": "stop", "tp1_runner_be": "stop", "tp1_runner_trail": "stop",
    "tp1": "target", "tp1_runner_tp2": "target", "gap_target": "target",
    "time_exit": "time", "stall_exit": "time", "tp1_runner_progress_stall": "time",
}


def plan_exit_kind(reason: str | None) -> str | None:
    """The exit.detected kind for a plan close reason; None when unclassified."""
    return _PLAN_EXIT_KINDS.get(reason) if reason else None


def _plan_ticker(plan_id: str) -> str | None:
    from swingbot.core.planning.plan_store import PlanStore
    plan = PlanStore().get(plan_id)
    return plan.ticker if plan is not None else None


def _exit_source(ticker: str, source: str, touches: dict | None,
                 decided_at: float | None) -> tuple[str, float | None]:
    """("stream", latency) only for a symbol this pass was woken for."""
    if source == "stream" and decided_at is not None and ticker in (touches or {}):
        return "stream", round(decided_at - touches[ticker], 3)
    return "poll", None


def _emit_plan_exits(plan_events: list, *, source: str, touches: dict | None = None,
                     decided_at: float | None = None) -> None:
    """One `exit.detected` per plan stop/target/time exit (the legacy emitter
    never sees plan-linked trades). source="stream" only for a symbol this pass
    was woken for (index Handoff 18). Never raises."""
    from swingbot.core.planning import plan_manager
    for event in plan_events:
        if getattr(event, "transition", None) not in plan_manager.EXIT_TRANSITIONS:
            continue
        # A resend was already emitted; one first surfaced by a resend after a restart is lost (accepted).
        kind = None if event.detail.get("_resend") else plan_exit_kind(event.detail.get("reason"))
        if kind is None:
            continue
        try:
            ticker = _plan_ticker(event.plan_id)
        except Exception as exc:  # noqa: BLE001 -- an event must never break the monitor
            swallowed(log, "scan.loops.plan_exit_event", exc,
                      "trade_monitor: no exit event for plan %s: %s", event.plan_id, exc,
                      level=logging.DEBUG, exc_info=True)
            continue
        if ticker is None:
            continue
        src, latency = _exit_source(ticker, source, touches, decided_at)
        _emit_exits(ticker, [event.detail], kind=kind, source=src, touch_to_detect_s=latency)


async def _publish_monitor_results(closed: list, plan_events: list, *, source: str,
                                   touches: dict | None = None,
                                   decided_at: float | None = None) -> None:
    """Everything a monitor pass does after its checks, shared by the 60 s tick
    (source="poll") and stream-woken passes (source="stream"). `touches` is
    {symbol: print epoch seconds}; `decided_at` is wall epoch time.time()."""
    from swingbot.core.planning import plan_manager
    if plan_events:
        await _post_plan_events(plan_events)
    await _post_exit_failures(plan_manager.drain_exit_failures())
    await _post_ext_notices(await asyncio.to_thread(plan_manager.drain_ext_notices))
    await asyncio.to_thread(_stamp_overnight_feed)
    if plan_events:
        await asyncio.to_thread(_emit_plan_exits, plan_events, source=source,
                                touches=touches, decided_at=decided_at)
    if closed:
        from swingbot.core.scanning.embeds import notify_closed_trades
        try:
            await notify_closed_trades(bot, closed)
        except Exception as exc:
            log.warning("trade_monitor: failed to post close notifications: %s", exc, exc_info=True)
        await presence._refresh_presence()
    if closed or plan_events:
        from swingbot.core.planning import stream_levels
        stream_levels.mark_dirty()


@tasks.loop(seconds=60)
async def trade_monitor():
    """
    Lightweight SL/TP price monitor — runs every 60 seconds, entirely
    separate from the full scan cycle.  For every open trade it fetches
    the live price (incl. premarket/aftermarket via get_current_price),
    calls close_if_live_price_hit() for an exact SL/TP hit, and then
    check_near_tp_timeout() for whatever's still open -- closing early,
    as a win at the live price, any trade that's gotten most of the way
    to its target and then stalled there instead of actually tapping it
    (see config.NEAR_TP_TIMEOUT_*). If any trade closes either way, a
    notification is posted to DISCORD_CHANNEL_TRADES_HISTORY_ID immediately,
    without waiting for the next scheduled scan.

    Runs regardless of whether a full scan is in progress. It used to skip
    whenever scan_engine.is_scan_running() was true, on the theory that the
    full scan's own SL/TP check (TradeLog.update_open_trades) already
    covered this tick -- but that function deliberately EXCLUDES every
    trade with a plan_id (see its own docstring: a v2 plan's real stop/
    target moves after TP1 and update_open_trades only ever sees the
    stale original levels), which is every trade once PLAN_ENGINE_V2 is
    on. With scans now taking minutes, the skip left plan-linked trades'
    stops and targets unmonitored for most of the day -- production
    incident, 2026-08-24: two trades sat "open" for hours after clearly
    breaching their stop. close_if_live_price_hit() and run_manager_tick()
    both write through their own store's lock (TradeLog._LOCK,
    plan_store._LOCK) and no-op on a trade/plan a concurrent scan already
    closed, so running alongside a scan is safe, not just tolerated.

    With no open trade rows the batched quote lookup below has nothing to fetch,
    but the plan-manager tick still runs: a plan can be open with no open
    trade row (`!trades clear` / the admin's clear-open delete rows and leave
    plans ACTIVE), and returning early here left those positions' stops and
    targets unmonitored until some unrelated trade opened.

    After the closes, one equity sample is recorded (v172, equity_recorder): it
    reuses this tick's prices and never raises.

    v184: every tick ends by stamping the `monitor` key into the heartbeat row
    (monitor_liveness), in a `finally` so a tick that raises is stamped too.
    The record starts "unknown" and becomes "ok" only when the work returned;
    scripts/ops/heartbeat_watch.sh alerts when the stamp ages past 300 s or
    the stops go unchecked during the regular session. The stamp makes no
    quote call and never raises.

    v263: the tick holds `_MONITOR_LOCK`, which stream-woken passes
    (stream_monitor.woken_pass) share, so the two never overlap. The liveness
    stamp stays outside the lock.
    """
    rec = monitor_liveness.TickRecord()
    try:
        async with _MONITOR_LOCK:
            await _monitor_tick(rec)
        rec.outcome = "ok"
    finally:
        await monitor_liveness.stamp_tick(rec)


async def _monitor_tick(rec: "monitor_liveness.TickRecord") -> None:
    """One monitor tick's work (the pre-v184 body of trade_monitor), filling
    `rec` as each step completes so a raise part-way leaves the rest unknown."""
    from swingbot.core.planning import plan_manager
    plan_manager.reset_monitor_batch_status()
    open_trades = trade_log.get_trades(status="open", limit=200)
    tickers = list({t["ticker"] for t in open_trades})
    rec.trade_tickers = tickers

    live_prices = await _live_price_batch(tickers)
    rec.live_prices = live_prices
    all_newly_closed, rec.check_errors = await _check_open_tickers(tickers, live_prices)

    plan_events, rec.manager_raised = await _run_plan_manager_tick()
    rec.plan_demand = plan_manager.last_poll_demand()
    rec.check_errors.extend(plan_manager.last_poll_check_errors())
    rec.fetch_failed = plan_manager.monitor_batch_failed()
    await _publish_monitor_results(all_newly_closed, plan_events, source="poll")
    await _record_equity_sample(live_prices)
    await _retry_notifications()



_recap_fired_date: dt.date | None = None   # process-local fast path; persisted below for restart safety
_weekend_scan_fired_date: dt.date | None = None
_earnings_refresh_fired_date: dt.date | None = None
_short_interest_refresh_fired_date: dt.date | None = None
_reanchor_fired_date: dt.date | None = None
_REANCHOR_CHUNK = 30       # 10 Alpaca requests of 3 symbols per chunk
_REANCHOR_PAUSE_S = 10.0   # one chunk per 10 s stays inside the 150/min budget at tier 4's 25 % reserve
_gate_resolve_fired_date: dt.date | None = None
_override_verdict_fired_date: dt.date | None = None


def _scheduled_job_already_fired(job: str, today: dt.date) -> bool:
    from swingbot.core.db.repositories.scheduled import scheduled_repo
    return scheduled_repo().fired_on(job) == today.isoformat()


def _mark_scheduled_job_fired(job: str, today: dt.date) -> None:
    from swingbot.core.db.repositories.scheduled import scheduled_repo
    scheduled_repo().mark(job, today.isoformat())


async def _send_live_loss_flags(today: dt.date) -> int:
    watch = await asyncio.to_thread(loss_watch.load_watch)
    pending = [row for row in watch.get("rows") or []
               if row.get("alert") and not loss_watch.is_latched(row)]
    if not pending:
        return 0
    channel = _ops_channel()
    if channel is None:
        log.warning("daily_recap: %d live loss flag(s) pending but no ops channel resolved",
                    len(pending))
        return 0
    sent = 0
    for row in pending:
        message = await notices.send_guarded(
            channel, notices.live_loss_flag_embed(row), what="live loss watch flag")
        if message is not None:            # send_guarded swallows failures: latch only on success
            loss_watch.mark_latched(row, today)
            sent += 1
    return sent


async def _post_live_loss_flags(today: dt.date) -> int:
    """v164 D3: one ops-channel post per alerting live-loss-watch row with no
    open latch, latched once the send returned a message. Called only from
    daily_recap, after the retrospective (whose Sunday Part 11 clears
    recovered latches). Report-only, and never raises: a raise inside a
    tasks.loop body would stop the loop."""
    try:
        return await _send_live_loss_flags(today)
    except Exception as exc:
        swallowed(log, "scan.post_live_loss_flags", exc,
                  "daily_recap: live loss watch flags failed, none posted",
                  level=logging.ERROR, exc_info=True)
        return 0


@tasks.loop(minutes=1)
async def daily_recap():
    """
    Posts the end-of-session retrospective once per weekday, at SESSION_END_HOUR
    (Europe/Berlin) + 15 minutes, so it runs right after the trading session closes.
    Guards against duplicate posts within the same calendar day. After the retrospective it posts any new live-loss-watch flags (v164) to the ops channel.
    """
    global _recap_fired_date
    now = dt.datetime.now(SESSION_TZ)

    # Mon-Fri (0-4): normal end-of-session retrospective. Sunday (6): the
    # retrospective still fires -- its Parts 1-7 (trade tables, lessons)
    # will mostly be empty on a non-trading day, which is expected, and its
    # Sunday-gated Parts 8-10 (weekly risk report E53, RS rotation E81,
    # scan health E82) exist SPECIFICALLY to post here. Excluding weekday()
    # > 4 entirely (the original guard) meant those three already-shipped
    # features could never actually fire from this scheduled loop -- caught
    # while wiring E87's separate Saturday deep-scan job alongside this one.
    # Saturday (5) is deliberately still excluded from THIS loop: it has its
    # own separate job (weekend_deep_scan, Task E87), not a retrospective.
    if now.weekday() == 5:
        return

    today = now.date()
    if _recap_fired_date == today or _scheduled_job_already_fired('daily_recap', today):
        return  # already posted today, including before a process restart

    # Fire at SESSION_END_HOUR:15 Berlin time (15-min grace after session closes)
    trigger_hour   = config.SESSION_END_HOUR
    trigger_minute = 15
    if now.hour != trigger_hour or now.minute < trigger_minute:
        return

    log.info("daily_recap: posting end-of-session retrospective for %s", today)
    _recap_fired_date = today
    _mark_scheduled_job_fired('daily_recap', today)
    try:
        await recap._post_retrospective()
    except Exception:
        log.exception("daily_recap: failed to post retrospective")
    await _post_live_loss_flags(today)
    await _prune_alert_posts()
    await _prune_shock_readings()



@tasks.loop(minutes=1)
async def weekend_deep_scan_task():
    """Task E87: Saturday-only sibling of daily_recap, same minute-resolution
    poll + SESSION_END_HOUR:15 trigger + duplicate-post guard shape, kept as
    its own loop rather than a branch inside daily_recap so a slow/failing
    deep scan can never affect the weekday/Sunday retrospective's own timing."""
    global _weekend_scan_fired_date
    now = dt.datetime.now(SESSION_TZ)

    if now.weekday() != 5:   # Saturday only
        return

    today = now.date()
    if _weekend_scan_fired_date == today or _scheduled_job_already_fired('weekend_deep_scan', today):
        return

    trigger_hour   = config.SESSION_END_HOUR
    trigger_minute = 15
    if now.hour != trigger_hour or now.minute < trigger_minute:
        return

    log.info("weekend_deep_scan_task: running relaxed-threshold deep scan for %s", today)
    _weekend_scan_fired_date = today
    _mark_scheduled_job_fired('weekend_deep_scan', today)
    try:
        await recap.weekend_deep_scan()
    except Exception:
        log.exception("weekend_deep_scan_task: deep scan failed")


_next_session_fired_date: dt.date | None = None   # process-local fast path; persisted below


def _outlook_now() -> dt.datetime:
    """v144: the outlook loops' Berlin clock. A function so tests can set it
    without replacing datetime.datetime for every module."""
    return dt.datetime.now(SESSION_TZ)


def _scheduled_job_fired_since(job: str, day: dt.date) -> bool:
    """v144: True when `job` already fired for `day` or a later one (ISO dates
    order lexically). Lets one job own a run date that is not today."""
    from swingbot.core.db.repositories.scheduled import scheduled_repo
    fired = scheduled_repo().fired_on(job)
    return fired is not None and fired >= day.isoformat()


@tasks.loop(minutes=1)
async def next_session_scan():
    """v144: the 23:30 outlook, Sunday-Thursday, same minute-poll + persisted
    fired-once guard as weekend_deep_scan_task. A slot missed while the bot was
    down fires late, but never after the RTH open of the session it targets:
    then it is marked done and logged, so it is skipped exactly once. A failing
    tick is logged and retried next minute -- it never stops the loop."""
    try:
        await _next_session_scan_tick()
    except Exception:
        log.exception("next_session_scan tick failed -- will retry next minute")


async def _next_session_scan_tick():
    global _next_session_fired_date
    if not config.NEXT_SESSION_SCAN_ENABLED:
        return
    now = _outlook_now()
    run_date = outlook_session.latest_slot_date(now, outlook_session.parse_slot(config.NEXT_SESSION_SCAN_TIME))
    if (run_date is None or _next_session_fired_date == run_date
            or _scheduled_job_fired_since('next_session_scan', run_date)):
        return
    if runstate.is_scan_paused():
        # Not marked: the slot stays retryable after an unpause, until its session's RTH open.
        log.info("next_session_scan: scanning is paused -- %s's outlook waits", run_date)
        return
    _next_session_fired_date = run_date
    _mark_scheduled_job_fired('next_session_scan', run_date)
    if not outlook_session.fire_allowed(now, run_date):
        log.warning("next_session_scan: %s's outlook skipped -- its session's RTH open has passed", run_date)
        return
    log.info("next_session_scan: starting %s", run_date)
    await _run_outlook_slot(run_date)


async def _run_outlook_slot(run_date: dt.date) -> None:
    try:
        result = await outlook.run_next_session_outlook(run_date)
    except Exception:
        log.exception("next_session_scan: outlook failed")
        return
    if result is None:
        log.warning("next_session_scan: %s's slot is marked fired but nothing was posted (no alerts channel)",
                    run_date)
    elif result.halted is not None:
        await _halt_on_store_failure(result.halted)


_wrapup_settled: set = set()   # process-local: days whose wrap-up is done, so no per-minute DB read


@tasks.loop(minutes=1)
async def next_session_wrapup():
    """v144: the outlook wrap-up, 15 minutes after each session's official close
    (ET, half-day aware), posted once every outlook plan of that session is
    terminal. A session still owing one after a restart is retried each minute.
    A failing tick is logged and retried -- it never stops the loop."""
    try:
        await _next_session_wrapup_tick()
    except Exception:
        log.exception("next_session_wrapup tick failed -- will retry next minute")


async def _wrapup_finished(day: dt.date) -> bool:
    try:
        return await outlook.post_wrapup_when_terminal(day)
    except Exception:
        log.exception("next_session_wrapup: wrap-up for %s failed", day)
        return False


async def _next_session_wrapup_tick():
    now = _outlook_now()
    for day in outlook_session.wrapup_candidates(now):
        if day in _wrapup_settled:
            continue
        if not outlook_session.wrapup_due(now, day):
            continue
        if _scheduled_job_fired_since('next_session_wrapup', day):
            _wrapup_settled.add(day)
            continue
        if not await _wrapup_finished(day):
            break   # never mark a later day past an unfinished earlier one: ">=" would retire it silently
        _mark_scheduled_job_fired('next_session_wrapup', day)
        _wrapup_settled.add(day)


@tasks.loop(minutes=1)
async def weekly_earnings_refresh():
    """Refresh the watchlist earnings ledger every Saturday at 03:00 Berlin.

    The persisted scheduler marker makes a restart at 03:01 safe: it cannot
    produce a second provider sweep or duplicate historical entries.
    """
    global _earnings_refresh_fired_date
    now = dt.datetime.now(SESSION_TZ)
    if now.weekday() != 5 or now.hour != 3 or now.minute != 0:
        return
    today = now.date()
    if _earnings_refresh_fired_date == today or _scheduled_job_already_fired('weekly_earnings_refresh', today):
        return

    _earnings_refresh_fired_date = today
    _mark_scheduled_job_fired('weekly_earnings_refresh', today)
    try:
        from swingbot.core.market.earnings_history import refresh_watchlist_earnings
        snapshot = await asyncio.to_thread(refresh_watchlist_earnings, load_watchlist())
        log.info("weekly_earnings_refresh: updated %d watchlist earnings entries", len(snapshot["symbols"]))
    except Exception:
        log.exception("weekly_earnings_refresh: refresh failed")


_SHORT_INTEREST_REFRESH_AT = (23, 40)   # Berlin; always after the 16:00 ET close


@tasks.loop(minutes=1)
async def daily_short_interest_refresh():
    """v183 Part B: refresh the short-interest / float / ex-div cache once per
    weekday after the US close, off the scan path. The alert only reads the
    cache (short_interest.cached_short_interest); a failure here leaves the
    old entries and every short's notice degrades to "not checked"."""
    global _short_interest_refresh_fired_date
    now = dt.datetime.now(SESSION_TZ)
    if now.weekday() >= 5 or (now.hour, now.minute) != _SHORT_INTEREST_REFRESH_AT:
        return
    today = now.date()
    if (_short_interest_refresh_fired_date == today
            or _scheduled_job_already_fired('daily_short_interest_refresh', today)):
        return
    _short_interest_refresh_fired_date = today
    _mark_scheduled_job_fired('daily_short_interest_refresh', today)
    if not config.SHORT_RISK_NOTICE:
        log.info("daily_short_interest_refresh: SHORT_RISK_NOTICE is off -- skipped")
        return
    try:
        from swingbot.core.market import short_interest
        symbols = await asyncio.to_thread(short_interest.refresh_symbols)
        result = await asyncio.to_thread(short_interest.refresh_short_interest, symbols)
        level, text = short_interest.summary_line(result, len(symbols))
        log.log(level, "daily_short_interest_refresh: %s", text)
    except Exception as exc:
        swallowed(log, "ops.daily_short_interest_refresh", exc,
                  "daily_short_interest_refresh: refresh failed",
                  level=logging.ERROR, exc_info=True)


@tasks.loop(minutes=1)
async def daily_reanchor():
    """v171 D4 backstop: weekly full re-fetch of both daily caches, outside session.

    Catches an adjustment (split, dividend) the daily anchor somehow missed. Runs
    on the VM in the first tick of REANCHOR_HOUR on REANCHOR_WEEKDAY (Berlin); a
    restart inside that hour still runs it, once per date. Stays after the
    per-part flags are removed (spec Rollout)."""
    global _reanchor_fired_date
    if not config.DAILY_DELTA_FETCH:
        return
    now = dt.datetime.now(SESSION_TZ)
    if now.weekday() != config.REANCHOR_WEEKDAY or now.hour != config.REANCHOR_HOUR:
        return
    today = now.date()
    if _reanchor_fired_date == today or _scheduled_job_already_fired('daily_reanchor', today):
        return
    _reanchor_fired_date = today
    _mark_scheduled_job_fired('daily_reanchor', today)
    await _run_reanchor()


async def _run_reanchor() -> None:
    from swingbot.core.marketdata import daily_delta, spot_metals
    from swingbot.core.marketdata.shared.kinds import Asker
    symbols = spot_metals.cache_symbols(load_watchlist())
    chunks = [symbols[i:i + _REANCHOR_CHUNK] for i in range(0, len(symbols), _REANCHOR_CHUNK)]
    done = 0
    for n, chunk in enumerate(chunks):
        if n:
            await asyncio.sleep(_REANCHOR_PAUSE_S)
        try:
            await asyncio.to_thread(daily_delta.full_refetch, chunk, asker=Asker.BACKGROUND)
            done += len(chunk)
        except Exception as exc:
            swallowed(log, "scan.loops.reanchor_chunk", exc, "daily_reanchor: chunk %d/%d failed",
                      n + 1, len(chunks), level=logging.ERROR, exc_info=True)
    log.info("daily_reanchor: re-anchored %d/%d symbol(s)", done, len(symbols))


@tasks.loop(minutes=1)
async def gate_counterfactual_resolve():
    """v147: resolve expired `gate_rejections` rows once per weekday at SESSION_END_HOUR:45 Berlin.

    Off the event loop (`asyncio.to_thread`) under gate_resolver's per-night batch
    cap; reads the live market_data cache only. The persisted scheduler marker
    makes a restart inside the slot safe."""
    global _gate_resolve_fired_date
    now = dt.datetime.now(SESSION_TZ)
    if now.weekday() > 4 or now.hour != config.SESSION_END_HOUR or now.minute < 45:
        return
    today = now.date()
    if _gate_resolve_fired_date == today or _scheduled_job_already_fired('gate_counterfactual_resolve', today):
        return
    _gate_resolve_fired_date = today
    _mark_scheduled_job_fired('gate_counterfactual_resolve', today)
    try:
        from swingbot.core.backtesting import gate_resolver
        from swingbot.core.market.session import session_date
        counts = await asyncio.to_thread(gate_resolver.resolve_due, session_date(now))
        log.info("gate_counterfactual_resolve: %s", counts or "nothing due")
    except Exception:
        log.exception("gate_counterfactual_resolve: resolver failed")


@tasks.loop(minutes=1)
async def override_verdict_check():
    """v173: the one evaluation of the override-fidelity pre-registration, checked
    once per weekday at SESSION_END_HOUR:50 Berlin (after the US close and the
    resolver's :45 slot). Off the event loop (`asyncio.to_thread`).

    The scheduled_jobs marker is written before the work (as in
    gate_counterfactual_resolve), so a failure is not retried until the next
    weekday. It only throttles this tick: whether a verdict is written twice is
    decided by the preregistration_verdicts primary key inside run_daily_check,
    which returns "already recorded" before any replay once a row exists. The
    marker calls sit inside the try so a database outage is logged, never raised
    (an escaping exception would stop this loop until a restart)."""
    global _override_verdict_fired_date
    now = dt.datetime.now(SESSION_TZ)
    if now.weekday() > 4 or now.hour != config.SESSION_END_HOUR or now.minute < 50:
        return
    today = now.date()
    if _override_verdict_fired_date == today:
        return
    try:
        if _scheduled_job_already_fired('override_verdict_check', today):
            _override_verdict_fired_date = today
            return
        _override_verdict_fired_date = today
        _mark_scheduled_job_fired('override_verdict_check', today)
        from swingbot.core.analytics import override_io
        result = await asyncio.to_thread(override_io.run_daily_check, now)
        log.info("override_verdict_check: %s", result)
    except Exception as exc:
        swallowed(log, "ops.override_verdict_check", exc,
                  "override_verdict_check: daily check failed",
                  level=logging.ERROR, exc_info=True)


#: v228: how far back the excursion upgrade pass looks, and how long it may run.
#: An entry that cannot reach a finer source is re-read once a day for this many
#: days, then left to the operator backfill (scripts/ops/backfill_excursions.py).
EXCURSION_PASS_DAYS = 7
EXCURSION_PASS_BUDGET_S = 60.0
#: UTC date the pass last started on; a restart clears it (harmless: every
#: upgrade is a conditional, idempotent patch).
_EXCURSION_PASS_DATE: dt.date | None = None


async def _run_excursion_pass(today: dt.date | None = None) -> None:
    """Upgrade recent journal excursions to the finest archived bars.

    Fenced three ways (spec v228 § 3): at most once per UTC date (stamped
    before the work, so a failure or a budget hit is not retried every
    wake), off the event loop through ``asyncio.to_thread``, and inside an
    ``EXCURSION_PASS_BUDGET_S`` budget enforced by ``upgrade_excursions``.
    Any exception is logged and swallowed: the pass never fails the refresh.
    """
    global _EXCURSION_PASS_DATE
    today = today or dt.datetime.now(dt.timezone.utc).date()
    if _EXCURSION_PASS_DATE == today:
        return
    _EXCURSION_PASS_DATE = today
    since = dt.datetime.combine(today - dt.timedelta(days=EXCURSION_PASS_DAYS),
                                dt.time(), tzinfo=dt.timezone.utc).isoformat()
    try:
        from swingbot.core.analytics.excursion_upgrade import upgrade_excursions
        report = await asyncio.to_thread(upgrade_excursions, since,
                                         budget_seconds=EXCURSION_PASS_BUDGET_S)
    except Exception as exc:
        swallowed(log, "ops.excursion_upgrade", exc,
                  "market_data_refresh: excursion upgrade failed",
                  level=logging.ERROR, exc_info=True)
        return
    log.info("market_data_refresh: %s", report.line())


@tasks.loop(minutes=config.MARKET_DATA_REFRESH_MINUTES)
async def market_data_refresh():
    """
    Keeps market_data/{timeframe}/{TICKER}.csv current for the training
    timeframes while the bot runs.

    Cheap by construction: each timeframe carries its own staleness window
    (hourly 4h, daily 12h, weekly/monthly 24h), so most wake-ups fetch
    nothing and return immediately. The actual fetching runs off the event
    loop via asyncio.to_thread -- yfinance is blocking, and a full sweep can
    take minutes under Yahoo throttling, which would otherwise stall every
    Discord command for the duration.

    Time-budgeted (MARKET_DATA_REFRESH_BUDGET_SECONDS) on top of that: a
    large stale backlog (after extended downtime) or a slow/rate-limited
    provider can make even the to_thread-offloaded sweep run long enough to
    starve the Discord gateway heartbeat on a small box and drop the bot's
    connection -- production incident, 2026-08-24. Whatever the budget
    doesn't reach this tick carries its staleness into the next one; nothing
    is lost, the sweep just degrades to "less done per wake" instead of
    "unbounded."

    Failures are logged and counted, never raised: a rate-limited window or
    a single delisted symbol must not kill the loop.

    After the sweep, once per UTC date, the v228 excursion upgrade pass
    re-measures the last week's journal MFE/MAE on the finest archived bars
    (``_run_excursion_pass``); it has its own budget and never fails the loop.
    """
    if not config.MARKET_DATA_AUTO_REFRESH:
        return

    timeframes = [t.strip() for t in
                  str(config.MARKET_DATA_TIMEFRAMES).split(",") if t.strip()]
    symbols = load_watchlist()
    if not timeframes or not symbols:
        return

    try:
        from swingbot.core.marketdata.data_refresh import (
            FAILED_RETRY_HOURS, REFRESH_HOURS, pending_gaps, prioritise_symbols,
            refresh_all, summary_line, timeframe_name,
        )
        # Hourly data expires first, and positions/plans need fresh context
        # before a broad watchlist catch-up.  This only matters when the
        # deadline is binding; refresh_all still covers every remaining pair
        # on later ticks.
        timeframes.sort(key=lambda tf: REFRESH_HOURS.get(
            timeframe_name(tf), float("inf")
        ))
        symbols = prioritise_symbols(symbols, _refresh_priority_tickers())
        result = await asyncio.to_thread(
            refresh_all, symbols, timeframes, sleep_seconds=0.3,
            deadline_seconds=config.MARKET_DATA_REFRESH_BUDGET_SECONDS,
        )
    except Exception:
        log.exception("market_data_refresh: refresh failed")
        return

    line = summary_line(result)
    if result["failures"]:
        sample = ", ".join(f"{s}/{tf}" for s, tf, _ in result["failures"][:5])
        log.warning("market_data_refresh: %s | %d failure(s): %s%s",
                    line, len(result["failures"]), sample,
                    " ..." if len(result["failures"]) > 5 else "")
    elif line != "all timeframes already fresh":
        log.info("market_data_refresh: %s", line)

    if result.get("deadline_hit"):
        log.warning(
            "market_data_refresh: hit its %ds time budget and stopped early -- "
            "remaining pairs carry over to the next wake.",
            config.MARKET_DATA_REFRESH_BUDGET_SECONDS,
        )

    # Anything still unresolved stays on the books and is re-attempted on the
    # next tick (failed pairs go stale after FAILED_RETRY_HOURS instead of
    # their normal window), so gaps keep being chipped at for as long as the
    # bot runs. Note this covers RECOVERABLE gaps only -- a provider depth cap
    # is a refusal, not a gap, and is never queued for retry.
    gaps = pending_gaps(result.get("state"))
    if gaps:
        worst = sorted(gaps, key=lambda g: -g[2])[:3]
        log.info("market_data_refresh: %d gap(s) queued for retry (~%.1fh): %s",
                 len(gaps), FAILED_RETRY_HOURS,
                 ", ".join(f"{s}/{tf} x{n}" for s, tf, n, _ in worst))

    # v228: the archives this tick refreshed are on disk now; upgrade the
    # last week's journal excursions from them (once per UTC date).
    await _run_excursion_pass()


@market_data_refresh.before_loop
async def _before_market_data_refresh():
    # Don't compete with startup: let the bot connect and the first scan
    # settle before a potentially minutes-long network sweep begins.
    await bot.wait_until_ready()
    await asyncio.sleep(60)


_PITR_WATCH = pitr_watch.PitrWatch()


@tasks.loop(minutes=15)
async def pitr_watch_loop():
    """v116: WAL-archiver and backups-disk alarms, once per episode, to ops."""
    try:
        sample = await asyncio.to_thread(pitr_watch.read_archiver)
        due = _PITR_WATCH.tick(sample, pitr_watch.disk_used_pct(config.DATA_DIR))
    except Exception:
        log.exception("pitr watch tick failed")
        return
    channel = _ops_channel()
    if channel is None:
        return
    for notice in due:
        await notices.send_guarded(channel, notices.pitr_notice_embed(notice), what="PITR alarm")


_TAPE_FEED_MAX_AGE_S = 30.0


def _tape_feed_tick() -> None:
    from swingbot.core.marketdata.shared import tape
    from swingbot.core.marketdata.shared.kinds import Asker
    now = dt.datetime.now(dt.timezone.utc)
    tape.refresh_tape(tape.demanded_symbols(now), asker=Asker.BACKGROUND,
                      max_age_s=_TAPE_FEED_MAX_AGE_S)


def _tape_feed_due(now: dt.datetime) -> bool:
    """v267 § 5: in session as before; in the overnight phase only while the
    last plan poll demanded a ticker (a plan resting or open); nothing
    otherwise, as when the market is closed."""
    from swingbot.core.market import session
    from swingbot.core.marketdata import data
    if not data.is_us_market_active(now):
        return False
    if session.session_phase(now) != session.PHASE_OVERNIGHT:
        return True
    from swingbot.core.planning import plan_manager
    demand = plan_manager.last_poll_demand()
    return bool(demand and demand.demanded)


@tasks.loop(seconds=60)
async def tape_feed():
    """v171 D7: feeds the admin's index tape from one shared copy, once a minute in
    session. The admin self-fetches only when that copy is older than
    TAPE_STALE_FALLBACK_S. Max age is half the period: each tick refetches, and a
    second process ticking at once shares the fetch. v267: overnight only while
    a plan rests or is open."""
    if not (config.TAPE_SHARED_ENABLED and config.MARKETDATA_LAYER == "on"
            and _tape_feed_due(dt.datetime.now(dt.timezone.utc))):
        return
    try:
        await asyncio.to_thread(_tape_feed_tick)
    except Exception as exc:
        swallowed(log, "scan.loops.tape_feed", exc, "tape_feed: refresh failed",
                  level=logging.ERROR, exc_info=True)


def _always_on_loops() -> tuple:
    """Loops on_ready starts unconditionally, in start order."""
    from . import stream_monitor   # v263; imports loops at its top, so imported here
    from . import plan_event_publisher   # v276; imported here like stream_monitor
    from . import ops_watch_dispatcher   # v276; imported here like stream_monitor
    return (session_scan, heartbeat, config_watcher, trade_monitor, daily_recap,
            weekend_deep_scan_task, weekly_earnings_refresh, daily_short_interest_refresh,
            gate_counterfactual_resolve,
            pitr_watch_loop, ops_watch.scan_watchdog, ops_watch.held_price_watch,
            plan_event_publisher.publish_loop,
            ops_watch_dispatcher.dispatcher_watch,
            next_session_scan,
            next_session_wrapup, override_verdict_check, daily_reanchor, tape_feed,
            stream_monitor.stream_wake)


def _start_background_loops() -> None:
    for loop in _always_on_loops():
        if not loop.is_running():
            loop.start()
    if config.MARKET_DATA_AUTO_REFRESH and not market_data_refresh.is_running():
        market_data_refresh.start()


def _apply_market_data_refresh_config(changed: dict) -> None:
    if "MARKET_DATA_REFRESH_MINUTES" in changed and market_data_refresh.is_running():
        market_data_refresh.change_interval(minutes=config.MARKET_DATA_REFRESH_MINUTES)
        log.info("Market-data refresh interval hot-reloaded to every %d minute(s).",
                 config.MARKET_DATA_REFRESH_MINUTES)
    if "MARKET_DATA_AUTO_REFRESH" in changed:
        if config.MARKET_DATA_AUTO_REFRESH and not market_data_refresh.is_running():
            market_data_refresh.start()
            log.info("Market-data auto-refresh enabled and started.")
        elif not config.MARKET_DATA_AUTO_REFRESH and market_data_refresh.is_running():
            market_data_refresh.cancel()
            log.info("Market-data auto-refresh disabled and stopped.")


@on_config_reload
def _apply_scan_interval_change(changed: dict):
    """SCAN_INTERVAL_MINUTES is baked into @tasks.loop() at decoration time
    (discord.ext.tasks doesn't re-read it live), so a hot reload needs to
    explicitly push the new interval onto the running loop."""
    if "SCAN_INTERVAL_MINUTES" in changed and session_scan.is_running():
        new_minutes = config.SCAN_INTERVAL_MINUTES
        session_scan.change_interval(minutes=new_minutes)
        log.info("Scan interval hot-reloaded to every %d minute(s) (takes effect next tick).", new_minutes)
    _apply_market_data_refresh_config(changed)


@on_config_reload
def _apply_structure_cache_change(changed: dict):
    """v245: any config change clears the analysis prefix cache (resized when
    STRUCTURE_CACHE_MAX changed), so no scan reads a prefix built under the
    previous config."""
    analysis_structure.apply_config_change(changed)


# Every background loop logs its traceback and restarts when its body raises
# past its own handling; without this a single DB hiccup in e.g. heartbeat or
# a scheduled job ended that loop until the next container restart.
for _loop_name, _loop in (
        ("session_scan", session_scan), ("heartbeat", heartbeat),
        ("config_watcher", config_watcher), ("trade_monitor", trade_monitor),
        ("daily_recap", daily_recap), ("weekend_deep_scan", weekend_deep_scan_task),
        ("next_session_scan", next_session_scan), ("next_session_wrapup", next_session_wrapup),
        ("weekly_earnings_refresh", weekly_earnings_refresh),
        ("daily_short_interest_refresh", daily_short_interest_refresh),
        ("daily_reanchor", daily_reanchor), ("gate_counterfactual_resolve", gate_counterfactual_resolve),
        ("override_verdict_check", override_verdict_check), ("market_data_refresh", market_data_refresh),
        ("pitr_watch", pitr_watch_loop), ("tape_feed", tape_feed)):
    loop_guard.restart_on_error(_loop, _loop_name)

async def _post_bot_online(wl_size: int) -> None:
    """Startup notice (v110 §5): a SYSTEM embed, send guarded (§6.3)."""
    if not config.DISCORD_CHANNEL_TRADES_ID:
        return
    channel = silence(bot.get_channel(int(config.DISCORD_CHANNEL_TRADES_ID)))
    if not channel:
        return
    embed = notices.bot_online_embed(
        now_text=dt.datetime.now(SESSION_TZ).strftime("%Y-%m-%d %H:%M %Z"),
        session_start=config.SESSION_START_HOUR, session_end=config.SESSION_END_HOUR,
        interval=config.SCAN_INTERVAL_MINUTES, watchlist_size=wl_size,
        open_count=trade_log.open_count(),
        min_level=config.MIN_ALERT_CONFIDENCE_LEVEL)
    await notices.send_guarded(channel, embed, what="bot-online notice")


@bot.event
async def on_ready():
    global _ready_announcement_sent
    log.info("Logged in as %s (id=%s)", bot.user, bot.user.id if bot.user else "n/a")
    log.info("Watching %d guild(s): %s", len(bot.guilds), ", ".join(g.name for g in bot.guilds) or "none")
    wl_size = len(load_watchlist())
    log.info(
        "Session window: %02d:00-%02d:00 Europe/Berlin (Mon-Fri), scanning every %d min, "
        "%d-scan confirmation, min confidence Lv%d, min %d strategies confirmed (within %.1f%% deviation), "
        "watchlist size %d",
        config.SESSION_START_HOUR, config.SESSION_END_HOUR, config.SCAN_INTERVAL_MINUTES,
        config.SIGNAL_CONFIRMATION_SCANS, config.MIN_ALERT_CONFIDENCE_LEVEL, config.MIN_TARGET_CONFLUENCE_COUNT,
        config.CONFLUENCE_DEVIATION_PCT, wl_size,
    )
    install_reload_signal_handler()
    _start_background_loops()
    await presence._refresh_presence()

    if _ready_announcement_sent:
        return
    _ready_announcement_sent = True

    # Sync slash commands and announce only once per process startup.
    try:
        synced = await bot.tree.sync()
        log.info("Synced %d slash command(s) to Discord.", len(synced))
    except Exception as e:
        log.warning("Failed to sync slash commands: %s", e, exc_info=True)

    # A visible timestamp in Discord for when the bot came (back) online.
    await _post_bot_online(wl_size)
