"""v110 §5-§6: SYSTEM notices as registry-styled embeds, and the guarded send.

The builders are pure (no bot import), so they are testable alone; loops.py and
recap.py only resolve channels and send. send_guarded is the one place an
unprompted push swallows its own failure: it is logged with its traceback,
never raised, so one bad send cannot abort a batch or a startup.
"""
import logging

from swingbot.core import presentation as ui
from swingbot.core.presentation import kinds
from swingbot.core.presentation.kinds import Kind
from swingbot.core.analytics import calibration

log = logging.getLogger(__name__)

#: The old 2000-char message chunk size. Each chunk is now an embed
#: description (4096 limit), so the same split still fits.
RETRO_CHUNK = 1990
HEALTHCHECK_BADGE = kinds.badge(Kind.HEALTHCHECK)

_FAIL_LABELS = (
    ("failed_min_confluence", "below min strategies"),
    ("failed_min_confidence", "below min confidence"),
    ("rs_blocked", "blocked by RS gate"),
)


def system_embed(kind: Kind, detail: str = "", description: str | None = None):
    """A SYSTEM PushEmbed: registry title, push line, stripe and footer."""
    embed = ui.push_embed(kind, "", None, detail, description=description)
    ui.apply_chrome(embed, kind=kind)
    return embed


async def send_guarded(channel, embed, *, what: str):
    """Send one pushed embed; a failure is logged with exc_info and swallowed."""
    try:
        return await channel.send(**ui.push_kwargs(embed))
    except Exception:
        log.warning("Could not post %s -- continuing", what, exc_info=True)
        return None


def health_alert_embed(failures: int, last_success: str, exc: Exception):
    return system_embed(Kind.HEALTH_ALERT, f"{failures} failed tick(s) in a row", (
        f"• Last successful tick: {last_success}\n"
        f"• Latest error: `{type(exc).__name__}: {str(exc)[:400]}`\n"
        "No alerts are being produced until this clears."))


def health_recovered_embed():
    return system_embed(Kind.HEALTH_RECOVERED, "scan tick healthy again",
                        "The scan tick completed successfully again.")


def pitr_notice_embed(notice):
    """v116: a PITR alarm or its recovery, in the existing HEALTH kinds."""
    kind = Kind.HEALTH_RECOVERED if notice.recovered else Kind.HEALTH_ALERT
    return system_embed(kind, notice.detail, notice.description)


def store_write_halt_embed(exc: Exception):
    """v116: issuance stopped because the book could not store a record."""
    return system_embed(Kind.HEALTH_ALERT, "alerting paused: a record could not be stored", (
        f"• Error: `{type(exc).__name__}: {str(exc)[:400]}`\n"
        "• The scan stopped before posting, so no alert went out for a trade or plan "
        "the book did not record.\n"
        "Scheduled scanning is paused. Fix the database, then unpause from the admin UI."))


def bot_online_embed(*, now_text: str, session_start: int, session_end: int, interval: int,
                     watchlist_size: int, open_count: int, min_level: int):
    return system_embed(Kind.BOT_ONLINE, now_text, (
        f"Session: {session_start:02d}:00–{session_end:02d}:00 Berlin · "
        f"scan every {interval} min\n"
        f"Watchlist: {watchlist_size} ticker(s) · open trades: {open_count} · "
        f"min confidence: Lv{min_level}"))


def config_notice_embed(detail: str, note: str = ""):
    return system_embed(Kind.CONFIG_CHANGE, detail, note or None)


def _r_text(value) -> str:
    return "—" if value is None else f"{value:+.2f}R"


def live_loss_flag_embed(row: dict):
    """v164 D3: the instant flag for one live-loss-watch row (posted once per
    episode, latched in scheduled_jobs). Rides the RETROSPECTIVE kind with
    detail ``live loss watch`` -- no new Kind, so no registry change."""
    wr = row.get("live_wr")
    wr_text = "—" if wr is None else f"{wr:.0f}%"
    horizon = row.get("horizon") or "pooled"
    body = (
        f"**{row['source']} / {row['strategy']} / {horizon}**\n"
        f"• Live N {row.get('live_n', 0)} · WR {wr_text} · ExpR {_r_text(row.get('live_expr'))} · "
        f"90% upper bound {_r_text(row.get('bound_upper'))}\n"
        f"• Meaning: {calibration.LIVE_LOSS_MEANING}.\n"
        f"• {calibration.REGISTRY_CONTEXT_LABEL}: {row.get('registry_status') or '—'} · "
        f"{row.get('registry_window_kind') or '—'} · ExpR {_r_text(row.get('registry_expr'))} "
        f"(run {row.get('registry_run_date') or '—'})\n"
        "• Posted once per episode; the Sunday retrospective re-arms it once the "
        "upper bound is back at or above zero."
    )
    return system_embed(Kind.RETROSPECTIVE, "live loss watch", body)


def scan_gap_note(funnel: dict) -> str:
    """Why "qualifying" and "alerts posted" can differ: merged duplicates and
    tickers that already have an open trade."""
    parts = []
    qualifying = funnel.get("fully_qualifying", 0)
    merged = max(0, qualifying - funnel.get("deduped", qualifying))
    if merged:
        parts.append(f"{merged} merged as duplicate setup(s)")
    if funnel.get("skipped_already_open", 0):
        parts.append(f"{funnel['skipped_already_open']} already open")
    return f" ({', '.join(parts)})" if parts else ""


def has_priority(alerts: list) -> bool:
    """True when any posted alert's title carries the ⭐ priority mark."""
    return any("⭐" in (getattr(alert[0], "title", None) or "") for alert in alerts)


def scan_summary_embed(now_str: str, funnel: dict, alert_count: int,
                       gap_note: str = "", priority: bool = False):
    detail = f"{now_str} · {alert_count} new alert(s)" + (" ✨" if priority else "")
    return system_embed(Kind.SCAN_SUMMARY, detail, (
        f"📡 {funnel['tickers']} tickers, {funnel['checked']} combos checked\n"
        f"🧮 {funnel['scenarios_found']} scenario(s) found "
        f"(✔ {funnel['fully_qualifying']} qualifying)\n"
        f"**{alert_count} new alert(s) posted above**{gap_note}"))


def _fail_bits(funnel: dict) -> list[str]:
    return [f"{funnel[key]} {label}" for key, label in _FAIL_LABELS if funnel.get(key, 0)]


def healthcheck_text(now_str: str, funnel: dict | None, open_count: int,
                     confirmation_scans: int) -> str:
    """The per-tick healthcheck: a plain, silent text line (v110 §5), 🩺-prefixed.

    "qualifying" = passed every hard requirement; "awaiting confirmation" is
    a SUBSET of it (passed, but not yet seen SIGNAL_CONFIRMATION_SCANS scans in
    a row). The failure tallies are not a partition -- one scenario can fail
    more than one requirement, so they can sum past the scenario count."""
    if not funnel:
        return (f"{HEALTHCHECK_BADGE} **Healthcheck** ({now_str}) — scan complete, nothing new\n"
                f"• 📂 {open_count} open trade(s)")
    awaiting = funnel.get("awaiting_confirmation", 0)
    if confirmation_scans <= 1:
        # One scan confirms on first sight, so "awaiting" can only be a repeat of
        # a signal that already posted with the same value.
        confirm_note = " (unchanged since it last posted, so it won't post again)" if awaiting else ""
    else:
        confirm_note = (f" (needs to reappear {confirmation_scans} scan(s) in a row before it posts)"
                        if awaiting else "")
    bullets = [
        f"📡 {funnel['tickers']} tickers scanned",
        f"🧮 {funnel['scenarios_found']} scenario(s) found",
        (f"✔ {funnel['fully_qualifying']} fully qualifying "
         f"(⏳ {awaiting} still awaiting confirmation{confirm_note})"),
    ]
    fail_bits = _fail_bits(funnel)
    if fail_bits:
        bullets.append(f"✖ failed a requirement: {', '.join(fail_bits)}")
    bullets.append(f"📂 {open_count} open trade(s)")
    return (f"{HEALTHCHECK_BADGE} **Healthcheck** ({now_str}) — nothing new this tick\n"
            + "\n".join(f"• {bullet}" for bullet in bullets))


_HEALTHCHECK_PREFIX = f"{HEALTHCHECK_BADGE} **Healthcheck**"


def is_healthcheck_text(content) -> bool:
    """True for a message body that healthcheck_text produced (either form)."""
    return isinstance(content, str) and content.startswith(_HEALTHCHECK_PREFIX)


def deep_scan_embed(report: str, count: int):
    return system_embed(Kind.DEEP_SCAN, f"{count} candidate(s)", report)


def chunk_text(text: str, limit: int = RETRO_CHUNK) -> list[str]:
    """Split at the last newline before ``limit`` (hard at ``limit`` when a
    line is longer), exactly as the pre-v110 retrospective loop did; blank
    chunks are dropped."""
    chunks = []
    while len(text) > limit:
        split_at = text.rfind("\n", 0, limit)
        if split_at <= 0:
            split_at = limit
        chunks.append(text[:split_at])
        text = text[split_at:]
    chunks.append(text)
    return [chunk for chunk in chunks if chunk.strip()]


def retrospective_embeds(messages: list[str]) -> list:
    """One RETROSPECTIVE embed per chunk, numbered ``i/n`` when there is more than one."""
    chunks = [chunk for message in messages for chunk in chunk_text(message)]
    total = len(chunks)
    return [system_embed(Kind.RETROSPECTIVE, f"{index}/{total}" if total > 1 else "", chunk)
            for index, chunk in enumerate(chunks, 1)]


# --- v148 O3/O4: ops-watch notices --------------------------------------------

def _rate(rate) -> str:
    return "—" if rate is None else f"{rate * 100:.1f}%"


def _value(value) -> str:
    return "—" if value is None else str(value)


_STALE_DEFAULT_CAUSE = "• The bot is up, but its scheduled scan has not finished a tick."


def stale_scan_embed(age_min: int, last_success: str, cause: str | None = None):
    """v148 O3: the bot is up but no scan tick has completed -- a wedged tick.
    A dead bot cannot post this; the VM's heartbeat_watch cron reports that.
    `cause` is the watchdog's reading of the heartbeat (a long tick still
    running, a failed tick, or no tick started); absent, the generic line."""
    return system_embed(Kind.HEALTH_ALERT, f"no completed scan tick for {age_min} min", (
        f"• Last successful tick: {last_success}\n"
        f"{cause or _STALE_DEFAULT_CAUSE}\n"
        "No new alerts are produced until a tick completes."))


def stale_scan_recovered_embed(last_success: str, detail: str | None = None):
    lines = f"• Last successful tick: {last_success}"
    return system_embed(Kind.HEALTH_RECOVERED, "scan ticks completing again",
                        f"{lines}\n{detail}" if detail else lines)


def _provider_lines(row: dict) -> tuple[str, str]:
    fallback = f"• Alpaca fallback: {_rate(row.get('provider_fallback_rate'))}"
    empty = (f"• Empty symbols: {_value(row.get('empty_symbols'))} of "
             f"{_value(row.get('tickers'))} ({_rate(row.get('empty_rate'))})")
    return fallback, empty


def _old_print_line(row: dict) -> str:
    """v223: display only -- old IEX prints outside regular hours, re-asked
    from yfinance. A pre-v223 row has no field and reads "—"."""
    return f"• Old IEX prints: {_rate(row.get('old_print_rate'))} of live-price asks"


def _stale_tickers_line(row: dict) -> str:
    tickers = row.get("stale_frame_tickers")
    if not isinstance(tickers, list):
        return "• Tickers: —"
    more = f" (+{len(tickers) - 10} more)" if len(tickers) > 10 else ""
    return f"• Tickers: {', '.join(tickers[:10])}{more}"


def _stale_count_line(row: dict, pct: float | None = None) -> str:
    line = f"• Stale daily frames: {_value(row.get('stale_symbols'))} of {_value(row.get('tickers'))} tickers"
    return line if pct is None else f"{line}, alert above {pct:g}%"


def stale_frames_embed(row: dict, pct: float):
    """v271 § 1: two scans running with many stale daily frames."""
    skipped = row.get("stale_skipped")
    skipped_n = len(skipped) if isinstance(skipped, list) else "—"
    return system_embed(Kind.HEALTH_ALERT, "stale daily frames", (
        f"{_stale_count_line(row, pct)}\n"
        f"{_stale_tickers_line(row)}\n"
        f"• Skipped for new signals: {skipped_n}\n"
        f"• Scan at: {_value(row.get('at'))}\n"
        "Open trades are still monitored. Check the refresher and the delta crawl."))


def stale_frames_recovered_embed(row: dict):
    return system_embed(Kind.HEALTH_RECOVERED, "daily frames fresh again", (
        f"{_stale_count_line(row)}\n"
        f"• Scan at: {_value(row.get('at'))}"))


def _cut_at_ten(items: list[str]) -> list[str]:
    return items if len(items) <= 10 else [*items[:10], f"+{len(items) - 10} more"]


def missing_days_embed(tickers: list[str], since: dict[str, str]):
    """Tickers whose daily history misses two sessions or more."""
    lines = _cut_at_ten([f"{t}: since {_value(since.get(t))}" for t in tickers])
    return system_embed(Kind.HEALTH_ALERT, "daily history has missing days", (
        "\n".join(f"• {line}" for line in lines)
        + "\nNo new signals for these until the days fill in. Open trades are still monitored. "
          "Check the bot log for `rth_guard mismatch`."))


def missing_days_recovered_embed(tickers: list[str]):
    return system_embed(Kind.HEALTH_RECOVERED, "daily history complete again",
                        f"• Tickers: {', '.join(_cut_at_ten(tickers))}")


def provider_degraded_embed(row: dict, fallback_pct: float, empty_pct: float):
    """v148 O4: the newest scan breached a provider threshold."""
    fallback, empty = _provider_lines(row)
    return system_embed(Kind.HEALTH_ALERT, "market-data provider degraded", (
        f"{fallback}, alert above {fallback_pct:g}%\n"
        f"{empty}, alert above {empty_pct:g}%\n"
        f"• Stale symbols: {_value(row.get('stale_symbols'))}\n"
        f"{_old_print_line(row)}\n"
        f"• Scan at: {_value(row.get('at'))}\n"
        "Scans continue: fallback tickers ran on yfinance data, empty ones were skipped."))


def provider_recovered_embed(row: dict):
    """v148 O4: a scan is back under both provider thresholds."""
    fallback, empty = _provider_lines(row)
    return system_embed(Kind.HEALTH_RECOVERED, "market-data provider healthy again",
                        f"{fallback}\n{empty}\n{_old_print_line(row)}\n"
                        f"• Scan at: {_value(row.get('at'))}")


_HELD_PRICE_FOOTNOTE = ("No trade is changed: the panel shows the last trade or the previous "
                        "close. Check the refresher and the Alpaca feed.")


def held_price_embed(lines: list[str], *, recovery: bool):
    """v248 § 5: held tickers whose live price is stale or missing in the session,
    or their one recovery. `lines` come from ops_watch.held_price_lines."""
    body = "\n".join(lines)
    if recovery:
        return system_embed(Kind.HEALTH_RECOVERED, "held position price live again", body)
    return system_embed(Kind.HEALTH_ALERT, "held position price stale",
                        f"{body}\n{_HELD_PRICE_FOOTNOTE}")
