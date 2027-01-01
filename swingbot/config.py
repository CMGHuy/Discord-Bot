"""
All environment-driven configuration in one place.

FIELDS below is the single source of truth for every .env-driven
setting: name, type, default, which module-level global it populates,
and metadata the admin UI uses to render one input field per parameter
(section grouping, label, help text, min/max/step for numbers, options
for selects). Adding a new setting means adding one entry here -- the
admin UI picks it up automatically, nothing to change on that side.

Hot reload: `reload()` re-reads .env and updates this module's globals
in place (same module object, so every `config.XXX` reference anywhere
in the codebase sees the new value on its next read -- no re-import
needed). The bot process listens for SIGHUP (see bot_core.py) and calls
reload() when it receives one; the admin UI's "Update settings" button
saves .env and then asks the bot container to reload via the same
mechanism used for "Restart bot container" (needs the Docker socket
mount), just with a signal instead of a full restart.

Two settings can't actually hot-reload their real-world effect no
matter what:
  - DISCORD_TOKEN: changing it updates config.TOKEN in memory, but the
    bot's already-open Discord Gateway connection was made with the old
    token and won't reconnect using the new one until the process
    restarts.
  - ADMIN_USERNAME / ADMIN_PASSWORD / ADMIN_PORT: these configure the
    *admin* process itself, not the bot -- Flask can't rebind its own
    port live, and the admin UI only re-reads its own credentials at
    its own startup. Changing these needs the ADMIN container restarted,
    not the bot.
Both are flagged via `hot_reloadable=False` in FIELDS below so the UI
can say so accurately instead of over-promising.
"""
import logging
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from dotenv import load_dotenv

# Explicit path resolution: load .env from the PROJECT ROOT (one level up
# from this file -- config.py lives at swingbot/config.py, but .env lives
# next to bot.py/admin_ui.py/docker-compose.yml at the repo root) so
# `python bot.py` picks up its values no matter where it's launched from.
#
# override=True is required here: python-dotenv's default is to NOT
# overwrite a variable that's already set in the process environment.
# Without this, a value that got exported into your shell once (or set
# by whatever launched this process) would silently keep winning over
# .env forever, even after editing .env. override=True makes .env the
# actual source of truth every time it's (re)loaded, matching what
# you'd expect -- both at startup and on every reload() call.
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_PACKAGE_DIR)
ENV_PATH = os.path.join(_PROJECT_ROOT, ".env")

log = logging.getLogger(__name__)

# All runtime state (trades.json, state.json, account.json, watchlist.json)
# and generated chart images live under the project root, not inside the
# swingbot/ package -- so they survive `pip install`-style reorganization,
# are trivial to bind-mount as a single directory in Docker, and don't get
# bundled if the package is ever packaged up for distribution. Not
# .env-driven, so not part of FIELDS/reload().
DATA_DIR = os.path.join(_PROJECT_ROOT, "data")
EXPORT_DIR = os.path.join(_PROJECT_ROOT, "exports")
TRADE_CHART_DIR = os.path.join(EXPORT_DIR, "trade_charts")
LOG_DIR = os.path.join(_PROJECT_ROOT, "logs")
LOG_FILE = os.path.join(LOG_DIR, "bot.log")
ADMIN_LOG_FILE = os.path.join(LOG_DIR, "admin.log")
EVENTS_DIR = os.path.join(LOG_DIR, "events")              # v261 daily event files
REFRESHER_LOG_FILE = os.path.join(LOG_DIR, "refresher.log")
# v261: which container this process is (compose sets SWINGBOT_CONTAINER on
# bot/admin/refresher). Not a setting: read once at import, never hot-reloaded.
# v260's pool sizing treats "local" like "bot" (plan index § Handoff).
def _process_role(environ) -> str:
    return environ.get("SWINGBOT_CONTAINER", "").strip().lower() or "local"

PROCESS_ROLE = _process_role(os.environ)
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(LOG_DIR, exist_ok=True)


@dataclass
class Field:
    key: str                      # .env variable name
    attr: str                     # module-level global this populates (config.<attr>)
    section: str                  # grouping used by the admin UI
    label: str
    type: str = "text"            # text | number | float | checkbox | select | password
    default: str = ""
    help: str = ""
    min: float | None = None
    max: float | None = None
    step: float | None = None
    options: list = field(default_factory=list)   # for type="select" -- plain strings or (value, label) tuples
    sensitive: bool = False        # masked in logs / password input in the UI
    hot_reloadable: bool = True     # see module docstring
    # v74 search classification. Excluded is the safe default: an omitted
    # knob is visible in neither search nor results, while a false searchable
    # knob creates grid cells that differ only by noise.
    search_class: str = "excluded"

    def __post_init__(self):
        # Normalize plain-string options to (value, label) tuples so the
        # UI template only ever has to deal with one shape.
        self.options = [(o, o) if not isinstance(o, tuple) else o for o in self.options]


FIELDS: list[Field] = [
    # --- Discord connection ---
    Field("DISCORD_TOKEN", "TOKEN", "Discord Connection", "Bot token",
          type="password", sensitive=True, hot_reloadable=False,
          help="From the Discord Developer Portal. Changing this requires a full bot restart -- "
               "the Gateway connection can't be swapped to a new token live."),
    Field("DISCORD_CHANNEL_TRADES_ID", "DISCORD_CHANNEL_TRADES_ID", "Discord Connection", "Alerts channel ID",
          help="Channel where new trade alerts are posted. Everything the bot posts here is sent with "
               "Discord's @silent flag: delivered and rendered in full, marks the channel unread, but "
               "raises no push or desktop notification. Use the simple-alerts channel below if you want "
               "to be pinged."),
    Field("DISCORD_CHANNEL_TRADES_SIMPLE_ID", "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "Discord Connection", "Simple-alerts channel ID",
          help="Mirrors every alert from the alerts channel as a short text message -- ticker, direction, "
               "confidence, horizon, setup, entry, TP1, TP2, SL -- with no chart image. This is the channel "
               "that notifies, since the main alerts channel is always silent. Empty = off."),
    Field("DISCORD_CHANNEL_TRADES_HISTORY_ID", "DISCORD_CHANNEL_TRADES_HISTORY_ID", "Discord Connection", "Closed-trades channel ID",
          help="Channel for WIN/LOSS and near-SL/TP notifications. Separate from the alerts channel so results don't get lost among new signals."),
    Field("DISCORD_CHANNEL_RETROSPECTIVE_ID", "DISCORD_CHANNEL_RETROSPECTIVE_ID", "Discord Connection", "Daily retrospective channel ID",
          help="Channel where the end-of-session retrospective is posted on weekdays. Leave blank to post to the closed-trades channel instead."),
    Field("DISCORD_CHANNEL_FIREHOSE_ID", "DISCORD_CHANNEL_FIREHOSE_ID", "Discord Connection", "Firehose channel ID",
          help="Channel for alerts below top confidence level (5). Empty = everything goes to the main alerts channel (no change)."),
    Field("DISCORD_CHANNEL_OPS_ID", "DISCORD_CHANNEL_OPS_ID", "Discord Connection", "Ops/health channel ID",
          help="Where bot-health alerts are posted when the scan tick keeps failing. "
               "Empty = falls back to the alerts channel, so the safety net is armed "
               "without any configuration. Set this to keep health notices out of the "
               "alert stream. Unlike the alerts channel, health notices are NOT silent."),
    Field("DISCORD_CHANNEL_NOTIFY_ID", "DISCORD_CHANNEL_NOTIFY_ID", "Discord Connection", "Plan-updates channel ID",
          help="Channel for factual paper-plan updates on plans people follow: near stop, TP1, TP2, "
               "stopped, expired, and closed/cancelled for Following followers only. Each message "
               "mentions the users who follow the plan (Watch or Following), so this channel is NOT "
               "silent; /notify sets each user's mentions. Empty = off: nothing is posted or recorded."),

    # --- eToro paper trading (credentials only; nothing consumes them yet) ---
    Field("ETORO_USER_KEY", "ETORO_USER_KEY", "eToro Paper Trading", "eToro user key",
          type="password", sensitive=True, default="",
          help="Personal x-user-key from eToro's Public API settings. Reserved for issuing "
               "trade plans to an eToro DEMO account alongside the bomeo-capital.com page; "
               "no code reads it yet. Real-money trading is a later roadmap stage, never "
               "enabled by this key alone."),
    Field("ETORO_API_KEY", "ETORO_API_KEY", "eToro Paper Trading", "eToro application API key",
          type="password", sensitive=True, default="",
          help="x-api-key, paired with ETORO_USER_KEY. Leave blank until the eToro paper "
               "integration is built."),

    # --- Scanning & session ---
    Field("SESSION_START_HOUR", "SESSION_START_HOUR", "Scanning & Session", "Session start hour",
          type="number", default="8", min=0, max=23, step=1,
          help="Europe/Berlin, 24h clock. The bot only scans automatically inside this window."),
    Field("SESSION_END_HOUR", "SESSION_END_HOUR", "Scanning & Session", "Session end hour",
          type="number", default="23", min=0, max=23, step=1,
          help="Europe/Berlin, 24h clock. Automatic scanning stops for the day at this hour (exclusive)."),
    Field("SCAN_INTERVAL_MINUTES", "SCAN_INTERVAL_MINUTES", "Scanning & Session", "Scan interval (minutes)",
          type="number", default="5", min=1, max=120, step=1,
          help="Every scan both looks for new trades and checks all open trades for near-close proximity."),
    Field("SIGNAL_CONFIRMATION_SCANS", "SIGNAL_CONFIRMATION_SCANS", "Scanning & Session", "Confirmation scans",
          type="number", default="1", min=1, max=10, step=1,
          help="A signal must appear the same way this many consecutive scans before it's confirmed and alerted -- filters intraday flicker."),
    Field("NEXT_SESSION_SCAN_ENABLED", "NEXT_SESSION_SCAN_ENABLED", "Scanning & Session",
          "Next-session outlook scan", type="checkbox", default="false",
          help="v144: at NEXT_SESSION_SCAN_TIME (Berlin), Sunday to Thursday, scan the watchlist on "
               "the last closed daily bar and post tomorrow's stop-entry plans, each valid for that "
               "one NYSE session only. They are a separate cohort (origin next_session), never "
               "pooled into ExpR, win rate or badges. A wrap-up posts 15 minutes after the close."),
    Field("NEXT_SESSION_SCAN_TIME", "NEXT_SESSION_SCAN_TIME", "Scanning & Session",
          "Outlook scan time (Berlin, HH:MM)", default="23:30",
          help="Europe/Berlin, 24h HH:MM. A malformed value falls back to 23:30 with a warning. "
               "A run missed while the bot was down still fires late, but never after the RTH "
               "open of the session it targets."),
    Field("LOG_LEVEL", "LOG_LEVEL", "Scanning & Session", "Log level",
          type="select", default="INFO", options=["DEBUG", "INFO", "WARNING", "ERROR"],
          help="DEBUG shows every signal/strategy combo evaluated; INFO shows per-scan progress and trade decisions."),
    Field("EVENTS_ENABLED", "EVENTS_ENABLED", "Scanning & Session", "Event log (logs/events)",
          type="checkbox", default="true", hot_reloadable=True,
          help="v261: every container appends one JSON line per notable event (provider calls, "
               "rate limits, scan end, alerts, errors) to logs/events/events-YYYY-MM-DD.jsonl, "
               "New York date, weekdays only; the bot keeps the newest 10 files. Off makes the "
               "writer a no-op without a redeploy."),
    Field("HEALTH_ALERT_AFTER_FAILURES", "HEALTH_ALERT_AFTER_FAILURES", "Scanning & Session",
          "Health alert after N failed ticks",
          type="number", default="3", min=1, max=100, step=1,
          help="Consecutive failed scan ticks before a health alert is posted to Discord. "
               "At the default 5-minute interval, 3 is about 15 minutes. One alert per "
               "outage, plus one when it recovers."),
    Field("ALERT_EARLY_POST", "ALERT_EARLY_POST", "Scanning & Session",
          "Post alerts as each ticker finishes", type="select", default="off",
          options=["off", "on"],
          help="v263. 'off' = alerts post once the whole scan finishes (today). 'on' = the scheduled "
               "session scan posts each alert as soon as its ticker is analysed, through the durable "
               "alert outbox; manual /scan, recap, the admin-UI scan, strategy-pass and short-universe "
               "alerts keep the end-of-scan path. Read once per scan; a SIGHUP never changes it mid-scan."),
    Field("ALERT_SIMPLE_FIRST", "ALERT_SIMPLE_FIRST", "Scanning & Session",
          "Post the simple alert before the chart", type="select", default="off",
          options=["off", "on"],
          help="v273. Needs ALERT_EARLY_POST=on (alone it does nothing and each config load "
               "logs one warning). 'on' = once the plan is stored and the paper trade logged, the "
               "simple alert posts at once; the full alert with its chart follows from the same "
               "stored plan, silent. A full part not filled within ALERT_FULL_HOLD_S posts the "
               "plan's fallback embed without a chart. Read once per scan."),
    Field("ALERT_FULL_HOLD_S", "ALERT_FULL_HOLD_S", "Scanning & Session",
          "Seconds the full alert may wait for its chart", type="number", default="120",
          min=30, max=900, step=10,
          help="v273. With ALERT_SIMPLE_FIRST=on, how long the outbox row waits for the chart and "
               "the full embed after the simple post before the fallback embed posts. A value "
               "below 2 x CHART_RENDER_TIMEOUT_S + 30 is rejected: the hold becomes the larger of "
               "120 and that floor, with a warning."),
    Field("CHART_RENDER_PROCESS", "CHART_RENDER_PROCESS", "Scanning & Session",
          "Render alert charts in a worker process", type="select", default="off",
          options=["off", "on"],
          help="v273. 'on' = every alert chart (early and end-of-scan) renders in one persistent "
               "spawn-context worker process, off the scan's GIL. A render that runs past "
               "CHART_RENDER_TIMEOUT_S is killed and redone in-thread; after 3 worker failures in "
               "one scan the rest of that scan renders in-thread. Read per render; turning it off "
               "with a SIGHUP shuts the worker down."),
    Field("CHART_RENDER_TIMEOUT_S", "CHART_RENDER_TIMEOUT_S", "Scanning & Session",
          "Chart worker timeout (seconds)", type="number", default="20",
          min=5, max=120, step=1,
          help="v273. Seconds one chart may render in the worker process, counted from the "
               "moment it starts (time queued behind another chart does not count). "
               "ALERT_FULL_HOLD_S must be at least 2 x this + 30."),
    Field("INTRADAY_TREND_MODE", "INTRADAY_TREND_MODE", "Scanning & Session",
          "Intraday market trend gate (v259)",
          type="select", default="off",
          options=[("off", "Off -- no fetch, no stamp, no row, no notice; behaviour as before"),
                   ("shadow", "Shadow -- read SPY 15-minute trend, stamp, record and show "
                              "would-holds, notify flips; hold nothing"),
                   ("on", "On -- hold new entries against the trend, per enabled direction")],
          help="v259. Every scan pass reads SPY's 15-minute bars and classifies the session "
               "Up / Down / Neutral (close vs session VWAP, EMA 9 vs EMA 21, two closed bars "
               "to confirm). shadow: every new plan's entry_context gains intraday_trend, "
               "would-holds are recorded in intraday_trend_holds, flips in "
               "intraday_trend_flips, flips post to the simple channel (at most 3 per "
               "session) and the site shows the trend -- no plan is held. on: a new long is "
               "held while SPY is Down when INTRADAY_TREND_LONG is true, a new short while "
               "SPY is Up when INTRADAY_TREND_SHORT is true; a direction whose switch is "
               "false behaves as shadow. Open trades and sent alerts are never touched. off: "
               "a byte-identical kill switch. An unknown value falls back to off."),
    Field("INTRADAY_TREND_LONG", "INTRADAY_TREND_LONG", "Scanning & Session",
          "Hold new longs while SPY trends down", type="checkbox", default="false",
          help="v259. Acts only with INTRADAY_TREND_MODE=on; otherwise longs are shadowed "
               "(stamped and recorded, never held). Stays off until the pre-registered "
               "intraday replay shot passes for longs."),
    Field("INTRADAY_TREND_SHORT", "INTRADAY_TREND_SHORT", "Scanning & Session",
          "Hold new shorts while SPY trends up", type="checkbox", default="false",
          help="v259. Acts only with INTRADAY_TREND_MODE=on; otherwise shorts are shadowed "
               "(stamped and recorded, never held). Independent of INTRADAY_TREND_LONG. Stays "
               "off until the pre-registered intraday replay shot passes for shorts."),

    # --- Trade filters & risk ---
    Field("MIN_REWARD_PCT", "MIN_REWARD_PCT", "Trade Filters & Risk", "Min reward %",
          type="float", default="3.0", min=0, step=0.5,
          help="Hard filter, enforced exactly as set: a scenario is dropped entirely (not shown, not scored) "
               "unless its target is at least this far from today's price. No exceptions for a close miss."),
    Field("MIN_STOP_DISTANCE_PCT", "MIN_STOP_DISTANCE_PCT", "Trade Filters & Risk", "Min stop distance %",
          type="float", default="1.75", min=0, step=0.25,
          help="Hard filter, enforced exactly as set: dropped entirely if the stop sits closer than this -- "
               "too exposed to ordinary daily noise. No exceptions for a close miss."),
    Field("MAX_STOP_LOSS_PCT", "MAX_STOP_LOSS_PCT", "Trade Filters & Risk", "Max stop-loss %",
          type="float", default="2.0", min=0, max=2.0, step=0.5,
          help="Hard filter: a plan may never carry more than 2% price risk from entry to its initial stop. "
               "A market gap can still execute beyond that stop; realised fills remain reported honestly."),
    Field("CLAMP_STOP_TO_HARD_CAP", "CLAMP_STOP_TO_HARD_CAP", "Trade Filters & Risk",
          "Clamp wide confluence stops to the 2% cap",
          type="checkbox", default="true",
          help="v115. A confluence setup whose natural stop sits further than 2% from the entry "
               "is still issued, with its stop moved to 1.75% from the entry (0.25% inside the "
               "cap, so a fill a little past the trigger is not cancelled). The target is "
               "then chosen against that tighter risk, and the setup is dropped if no level pays "
               "the min reward:risk ratio. Off: the stop stays where the levels put it and any plan "
               "beyond 2% is rejected (risk_cap), which at a 2.0% stop floor posts almost nothing. "
               "Historical replay clamps too. An unmeasured live change (v115, Edge: volume)."),
    Field("CONFLUENCE_STRUCTURAL_STOP_PCT", "CONFLUENCE_STRUCTURAL_STOP_PCT", "Trade Filters & Risk",
          "Confluence structural-stop ceiling % (v139 arm S)",
          type="float", default="0", min=0, max=11, step=0.5,
          help="v139 arm S. 0 = off: today's 1.75% clamp. Above 0, a confluence stop the clamp "
               "would move stays at its level when that level is within this ceiling less 0.25% "
               "headroom; the target is re-chosen against the wider risk, the plan stores this "
               "ceiling, and the position must be sized to fixed dollar risk (risk_pct). No target "
               "inside the reward:risk band rolls the plan back to the clamp. Closed: "
               "NO_ELIGIBLE_CELL at Stage 1 (every cell lost ExpR) -- see the v139 closed row in "
               "docs/claude/backtest-methodology.md. Keep 0."),
    Field("CONFLUENCE_STOP_DROP_PCT", "CONFLUENCE_STOP_DROP_PCT", "Trade Filters & Risk",
          "Confluence stop drop ceiling % (v139 arm D)",
          type="float", default="0", min=0, max=11, step=0.5,
          help="v139 arm D. 0 = off. Above 0, a confluence setup whose structural stop sits "
               "further than this from the entry gets no plan (stop_beyond_confluence_ceiling) "
               "instead of the 1.75% clamp. Closed: REFUSED at Stage 0 in every cell (effect below "
               "MDE) -- see the v139 closed row in docs/claude/backtest-methodology.md. Keep 0."),
    Field("CONFLUENCE_ATR_STOP_FLOOR", "CONFLUENCE_ATR_STOP_FLOOR", "Trade Filters & Risk",
          "Confluence ATR stop floor k (v191)",
          type="float", default="0", min=0, max=1.5, step=0.25,
          help="v191 pre-registration. 0 = off: today's 1.75-2% stop band. Above 0, a confluence "
               "plan's stop sits no closer than k x ATR14 and no further than 2 x ATR14 (rounded to "
               "the tick away from entry), the percent stop gates and the 2% clamp step aside for "
               "that plan, and shares are sized so the worst accepted fill to the stop, plus the "
               "p99 gap allowance, never loses more than the per-trade risk. Honoured live only "
               "with LONG_GAP_SIZING and SHORT_GAP_SIZING both on -- otherwise treated as 0 and "
               "logged as an error. Closed (v191: arm K NO-LIFT, arm R NO-LIFT) -- see the v191 "
               "rows in docs/claude/backtest-methodology.md. Keep 0."),
    Field("CONFLUENCE_ATR_TARGET_MODE", "CONFLUENCE_ATR_TARGET_MODE", "Trade Filters & Risk",
          "Confluence ATR-band target mode (v191)",
          type="select", default="rechoose", options=["rechoose", "keep"],
          help="v191. Read only when CONFLUENCE_ATR_STOP_FLOOR is above 0. rechoose (arm R): TP1 "
               "is picked again against the band stop's risk. keep (arm K): TP1 stays where "
               "today's 1.75-2% stop put it and the plan is dropped when its reward:risk against "
               "the band stop falls under the minimum. v191 verdicts: keep (arm K) NO-LIFT, "
               "rechoose (arm R) NO-LIFT."),
    Field("CONFLUENCE_LIMIT_ENTRY_F", "CONFLUENCE_LIMIT_ENTRY_F", "Trade Filters & Risk",
          "Confluence limit entry fraction f (v212)",
          type="float", default="0", min=0, max=0.9, step=0.01,
          help="v212 pre-registration. 0 = off: confluence plans enter at market as today. "
               "Above 0, a confluence market plan whose level sits more than 2% from the "
               "price rests a limit at price - f x (price - level) instead, with its stop "
               "0.25% beyond the level, TP1/TP2 unchanged, valid through the close of the "
               "3rd full session (3 sessions) after the alert and cancelled if TP1 trades "
               "first. A plan whose stop would sit more than 2% from the limit is dropped "
               "(limit_stop_beyond_cap). Unmeasured -- see "
               "docs/superpowers/specs/implemented/2026-11-06-v212-confluence-limit-entry.md. Keep 0."),
    Field("MIN_RISK_REWARD_RATIO", "MIN_RISK_REWARD_RATIO", "Trade Filters & Risk", "Min reward:risk ratio",
          type="float", default="1.5", min=0, step=0.1,
          help="Hard filter, enforced exactly as set: dropped entirely unless the reward:risk to target 1 "
               "clears this bar. No exceptions for a close miss."),
    Field("MAX_RISK_REWARD_RATIO", "MAX_RISK_REWARD_RATIO", "Trade Filters & Risk",
          "Max reward:risk ratio",
          type="float", default="2.5", min=0, step=0.1,
          help="The ceiling on how far a target may sit, as a multiple of the plan's own risk. "
               "A real level further out than this does not disqualify the setup -- the target "
               "is simply placed AT the ceiling instead, and that further level becomes TP2. "
               "Together with 'Min reward:risk ratio' this is the band every trade plan's "
               "target is chosen inside, for every strategy and every horizon."),
    Field("CONFLUENCE_DEVIATION_PCT", "CONFLUENCE_DEVIATION_PCT", "Trade Filters & Risk", "Confluence deviation %",
          type="float", default="5.0", min=0.5, step=0.5,
          help="How close (as a %) an independent strategy's own predicted level has to land to the scenario's "
               "actual target/stop price to count as confirming it, for the 'min strategies confirmed' filter "
               "below. Independent of the (tighter) clustering tolerance levels.py uses internally to merge raw "
               "levels into one displayed price -- this is a looser, separate pass over EVERY supported "
               "strategy's own simulated level, counting distinct strategies (not raw sub-levels -- 5 Fibonacci "
               "ratios only ever count as one 'Fibonacci' vote) within this deviation of the final price."),
    Field("MIN_TARGET_CONFLUENCE_COUNT", "MIN_TARGET_CONFLUENCE_COUNT", "Trade Filters & Risk", "Min strategies confirmed",
          type="number", default="2", min=1, max=10, step=1,
          help="A scenario is dropped -- before its confidence level is even calculated -- unless at least this "
               "many DISTINCT strategies (EMA, VWAP, Fibonacci, rolling structure, zigzag pivots, Bollinger "
               "Bands, Donchian Channel, floor pivots, trendlines, Fair Value Gaps -- 10 total) land within "
               "'Confluence deviation %' of the target/stop price. 1 disables this filter (any single "
               "confirming strategy is enough). Can also be overridden per-run with `!check <horizon> <min_strategies>`."),
    Field("RSI_DIV_MIN_CONSECUTIVE_TURN", "RSI_DIV_MIN_CONSECUTIVE_TURN",
          "Trade Filters & Risk", "RSI Divergence: consecutive RSI turn bars",
          type="number", default="1", min=1, max=6, step=1,
          help="How many consecutive bars RSI must move in the trade direction "
               "before a hidden-divergence reclaim counts as confirmed. 1 keeps "
               "the original single-uptick behaviour."),
    Field("MA_RIBBON_CONFIRM_BARS", "MA_RIBBON_CONFIRM_BARS",
          "Trade Filters & Risk", "MA Ribbon: alignment confirmation bars",
          type="number", default="1", min=1, max=6, step=1,
          help="How many consecutive bars the fast and mid EMAs must hold "
               "their side of the slow SMA, ending at the crossover bar, "
               "before an entry fires. 1 keeps same-bar firing."),
    Field("SR_MIN_LEVEL_TOUCHES", "SR_MIN_LEVEL_TOUCHES",
          "Trade Filters & Risk", "S/R: minimum prior level rejections",
          type="number", default="0", min=0, max=5, step=1,
          help="How many times price must have approached the level (within "
               "half an ATR) and closed back on the wrong side of it before a "
               "breakout through it counts as a tested ceiling. 0 disables the "
               "check, treating any rolling-window extreme as a level."),
    Field("FIB_TARGET_1_0_EXTENSION", "FIB_TARGET_1_0_EXTENSION", "Trade Filters & Risk",
          "Fibonacci 1.0 extension as a target candidate",
          type="checkbox", default="false",
          help="Adds the 1.0 (measured-move) extension of the anchoring swing to the "
               "Fibonacci strategy's target candidates, filling the gap between the swing "
               "high/low and the 1.272 extension. Ships OFF: it is a pre-registered "
               "measurement (v84), not a demonstrated edge, and flips on only if its one "
               "VALIDATION shot passes."),
    Field("PULLBACK_DRYUP_SCOPE", "PULLBACK_DRYUP_SCOPE", "Trade Filters & Risk",
          "Pullback volume dry-up gate: scope (v122)",
          type="select", default="off",
          options=[("off", "Off"),
                   ("strategy", "Strategy entries -- Fibonacci, EMA Crossover (pullback mode), "
                                "Break & Retest, RSI, RSI Divergence, MA Ribbon, VWAP"),
                   ("confluence", "Confluence entries (level touches)")],
          help="v122. Rejects a pullback entry whose pullback leg averaged more than "
               "PULLBACK_DRYUP_MAX_RATIO x its impulse leg's volume "
               "(market/structure.py:pullback_vol_ratio). An undefined ratio always passes. "
               "Ships OFF: each scope is its own pre-registered measurement and flips on only "
               "if its one VALIDATION shot passes."),
    Field("PULLBACK_DRYUP_MAX_RATIO", "PULLBACK_DRYUP_MAX_RATIO", "Trade Filters & Risk",
          "Pullback volume dry-up gate: max pullback/impulse volume ratio",
          type="float", default="0", min=0, max=2, step=0.05,
          help="The gate rejects when the ratio is strictly above this value. 0 turns the "
               "gate off whatever the scope. v122's frozen grid is 0.60 / 0.75 / 0.90."),
    Field("HEADROOM_SCOPE", "HEADROOM_SCOPE", "Trade Filters & Risk",
          "Headroom veto: scope (v135)",
          type="select", default="off",
          options=[("off", "Off"),
                   ("strategy", "Strategy entries -- EMA Crossover, VWAP, Fibonacci, "
                                "Support/Resistance, RSI, Elliott Wave, MA Ribbon, "
                                "Break & Retest, RSI Divergence"),
                   ("confluence", "Confluence entries (both directions)")],
          help="v135. Skips a plan when an opposing level confirmed by at least two "
               "detector families sits beyond entry and nearer than HEADROOM_MIN_R x the "
               "plan's own risk. Targets and stops are never moved. Ships OFF: each scope "
               "is its own pre-registered measurement and flips on only if its one "
               "VALIDATION shot passes."),
    Field("HEADROOM_MIN_R", "HEADROOM_MIN_R", "Trade Filters & Risk",
          "Headroom veto: minimum clear room to the nearest confirmed opposing level (x risk)",
          type="float", default="0", min=0, max=1, step=0.25,
          help="The veto rejects when a confirmed opposing level is strictly nearer than "
               "this multiple of the plan's risk. 0 turns the veto off whatever the scope. "
               "v135's frozen grid is 0.5 / 0.75 / 1.0; the field stops at 1.0 so a plan's "
               "own first target can never be its blocker."),
    Field("MARKET_ENTRY_NEXT_OPEN", "MARKET_ENTRY_NEXT_OPEN", "Trade Filters & Risk",
          "Market plans wait for the next open (v192)",
          type="checkbox", default="false",
          help="v192. When on, every market plan is built PENDING and the alert reads "
               "'Enter at the open (market-on-open)': at the next session's open it fills "
               "at the open, or cancels when the open is at or through the stop or the "
               "stop sits past the 2% ceiling from the open. Stop-entry, limit and v180 "
               "Turtle Soup plans are untouched. Ships OFF: it changes every market "
               "plan's fill and needs its own non-inferiority pre-registration before "
               "it can go live."),
    Field("GAP_RECLAIM_ATR", "GAP_RECLAIM_ATR", "Trade Filters & Risk",
          "Gap-toward-stop reclaim threshold g x ATR14 (v192)",
          type="float", default="0", min=0, max=1.0, step=0.05,
          help="v192. With MARKET_ENTRY_NEXT_OPEN on: when the next open sits at or "
               "beyond entry -/+ g x ATR14 toward the stop, the plan does not fill at "
               "the open but rests as a DAY buy-stop (sell-stop for a short) at the "
               "planned entry and cancels at the close without a reclaim. 0 turns it "
               "off. Honoured only with MARKET_ENTRY_NEXT_OPEN on -- otherwise it is "
               "set to 0 at load with an error in the log. Frozen grid 0.10 / 0.25 / 0.50. "
               "v192 result: NO-LIFT at Stage 1 (docs/superpowers/results/2026-10-24-v192-gap-reclaim.md); "
               "stays 0 until the partner decides."),
    Field("FIB_SR_CONFLUENCE_ATR", "FIB_SR_CONFLUENCE_ATR", "Trade Filters & Risk",
          "Fibonacci: Rolling S/R confluence tolerance (x ATR)",
          type="float", default="0.0", min=0.0, max=2.0, step=0.25,
          help="Keeps a Fibonacci entry only when the tested retracement level sits "
               "within this many ATRs of the bar's rolling support or resistance -- "
               "the one level family nearly independent of Fibonacci (v49). 0 disables "
               "the filter. Ships OFF: a pre-registered measurement (v102), not a "
               "demonstrated edge; it changes only if its VALIDATION shot passes."),
    Field("FIB_LEVEL_STOP_ATR", "FIB_LEVEL_STOP_ATR", "Trade Filters & Risk",
          "Fibonacci: stop past the tested level (x ATR)",
          type="float", default="0.0", min=0.0, max=1.0, step=0.05,
          help="v103 mechanism A. Puts a Fibonacci plan's stop this many ATRs past the "
               "retracement level being tested, and DROPS the signal when that stop would "
               "exceed the 2% planned-loss cap (never caps it). 0 disables. Applies only to "
               "the directions in FIB_LEVEL_STOP_DIRECTIONS. Ships OFF: a pre-registered "
               "measurement, not a demonstrated edge."),
    Field("FIB_LEVEL_STOP_DIRECTIONS", "FIB_LEVEL_STOP_DIRECTIONS", "Trade Filters & Risk",
          "Fibonacci level-stop directions",
          type="text", default="",
          help="v103. Comma-separated: bullish, bearish, or both. Empty disables "
               "FIB_LEVEL_STOP_ATR entirely, so it can ship for only the direction(s) whose "
               "VALIDATION shot passed."),
    Field("STRUCTURAL_STOP_SCOPE", "STRUCTURAL_STOP_SCOPE", "Trade Filters & Risk",
          "Structural stops (Strategy:direction list)",
          type="text", default="",
          help="v104. Comma-separated Strategy:direction pairs (e.g. 'Fibonacci:bullish') whose "
               "plans keep their structural stop up to the horizon's max_risk_pct and are sized to "
               "a fixed dollar risk, instead of being capped at the 2% price cap. A stop beyond that "
               "ceiling drops the signal. Empty = every strategy uses the 2% cap. A pair is added "
               "only after its pre-registered 2026 holdout shot passes."),
    Field("MIN_ALERT_CONFIDENCE_LEVEL", "MIN_ALERT_CONFIDENCE_LEVEL", "Trade Filters & Risk", "Min confidence level to alert",
          type="select", default="4", options=["1", "2", "3", "4", "5"],
          help="Only this level and above are shown as alerts (quality over quantity)."),
    Field("UNIFIED_CONFIDENCE", "UNIFIED_CONFIDENCE", "Trade Filters & Risk",
          "Unified confidence score (v32)",
          type="checkbox", default="false",
          help="Score alerts with the merged factor registry, so relative strength, "
               "multi-timeframe alignment and market breadth affect which alerts fire. "
               "Off = the legacy 1-5 score. Enable only after VALIDATION."),
    Field("DEDUP_TOLERANCE_PCT", "DEDUP_TOLERANCE_PCT", "Trade Filters & Risk", "Dedup tolerance %",
          type="float", default="2.0", min=0, step=0.5,
          help="Two signals on the same ticker/direction are merged into one alert if entry/SL/TP are all within this % of each other."),
    Field("NEAR_CLOSE_ALERTS_ENABLED", "NEAR_CLOSE_ALERTS_ENABLED", "Trade Filters & Risk",
          "Approaching SL/TP notifications enabled",
          type="checkbox", default="false",
          help="Post a warning to the closed-trades channel when an open trade's price gets within "
               "'Near-close threshold %' (below) of its stop-loss or target. Turn off here to temporarily "
               "silence these without losing the threshold setting -- SL/TP hits themselves (and the trade "
               "actually closing) are unaffected either way; this only controls the early warning."),
    Field("NEAR_CLOSE_THRESHOLD_PCT", "NEAR_CLOSE_THRESHOLD_PCT", "Trade Filters & Risk", "Near-close threshold %",
          type="float", default="2.0", min=0, step=0.5,
          help="How close price must get to a trade's SL/TP before a near-close warning posts."),
    Field("REVERSAL_ENABLED", "REVERSAL_ENABLED", "Trade Filters & Risk", "Reverse into the opposite setup",
          type="checkbox", default="true",
          help="The bot holds at most one trade per ticker. With this on, an open trade whose thesis has "
               "flipped can be closed early at the live price and replaced by the opposite trade, instead "
               "of riding down to its stop while the better setup goes untaken. The opposite setup must "
               "still meet every requirement any new trade does, plus the four guards below. The early "
               "close books as a scratch, not a loss, so win rate is not distorted."),
    Field("REVERSAL_MIN_HOLD_HOURS", "REVERSAL_MIN_HOLD_HOURS", "Trade Filters & Risk",
          "Reversal: minimum hold before flipping (hours)",
          type="float", default="24.0", min=0, step=1,
          help="A trade must have been open at least this long before it can be flipped. Stops a position "
               "being reversed out minutes after it was opened on one contrary bar."),
    Field("REVERSAL_COOLDOWN_HOURS", "REVERSAL_COOLDOWN_HOURS", "Trade Filters & Risk",
          "Reversal: cooldown after a flip (hours)",
          type="float", default="48.0", min=0, step=1,
          help="After reversing a ticker, no further reversal on it for this long. The single most "
               "effective brake on whipsaw -- without it a choppy market can flip the same ticker back "
               "and forth, paying the spread and booking a scratch each time."),
    Field("REVERSAL_MIN_CONF_MARGIN", "REVERSAL_MIN_CONF_MARGIN", "Trade Filters & Risk",
          "Reversal: confidence margin required",
          type="float", default="10.0", min=0, step=1,
          help="How much better the opposite setup's confidence score must be than the open trade's before "
               "it can flip it. 0 means merely qualifying is enough; higher values demand the inverse be "
               "clearly better, not marginally."),
    Field("REVERSAL_MAX_PER_DAY", "REVERSAL_MAX_PER_DAY", "Trade Filters & Risk",
          "Reversal: max flips per ticker per day",
          type="number", default="1", min=0, max=20, step=1,
          help="Hard ceiling on reversals per ticker per calendar day, regardless of how good the signals "
               "look. 0 disables reversals entirely, same as unticking the box above."),
    Field("NEAR_TP_TIMEOUT_ENABLED", "NEAR_TP_TIMEOUT_ENABLED", "Trade Filters & Risk", "Near-TP timeout exit enabled",
          type="checkbox", default="true",
          help="If a trade gets most of the way to its target and then goes sideways there instead of "
               "actually tapping it, close it early at the live price to lock in the profit already made "
               "rather than risk giving it all back waiting for the exact target price."),
    Field("NEAR_TP_TIMEOUT_THRESHOLD_PCT", "NEAR_TP_TIMEOUT_THRESHOLD_PCT", "Trade Filters & Risk",
          "Near-TP timeout progress threshold %",
          type="float", default="80.0", min=1, max=99, step=1,
          help="How far toward the target (as a % of entry -> target 1 distance) price has to have travelled "
               "before the timeout-exit clock (below) starts. 80% means price is most of the way there but "
               "hasn't actually touched the target yet. Dropping back below this threshold resets the clock."),
    Field("NEAR_TP_TIMEOUT_MINUTES", "NEAR_TP_TIMEOUT_MINUTES", "Trade Filters & Risk",
          "Near-TP timeout duration (minutes)",
          type="number", default="10", min=1, max=1440, step=1,
          help="Once price has been at or above the progress threshold continuously for this many minutes "
               "without actually reaching the target, the trade is closed at the live price as a win. Only "
               "checked by the 60s trade_monitor loop, so real-world timing is accurate to within about a minute."),
    Field("NEAR_TP_STALL_CHECK_MINUTES", "NEAR_TP_STALL_CHECK_MINUTES", "Trade Filters & Risk",
          "Near-TP stall check window (minutes)",
          type="number", default="5", min=1, max=1439, step=1,
          help="A faster exit than the full timeout above: once price has been at or above the progress "
               "threshold, check the trailing window of this many minutes -- if price hasn't moved by more "
               "than 'Near-TP stall max fluctuation %' (below) in that window, the trade is closed early as a "
               "stall instead of waiting out the full 'Near-TP timeout duration'. Must be less than the timeout "
               "duration (e.g. 5 minutes when the timeout is 15) since it's meant to catch a stall sooner, not "
               "replace the full timeout."),
    Field("NEAR_TP_STALL_MAX_FLUCTUATION_PCT", "NEAR_TP_STALL_MAX_FLUCTUATION_PCT", "Trade Filters & Risk",
          "Near-TP stall max fluctuation %",
          type="float", default="0.5", min=0, max=20, step=0.1,
          help="If price moves less than this % (relative to entry) over the trailing stall-check window "
               "while sitting near the target, it's considered 'stalled' and the trade closes early to lock "
               "in the profit rather than waiting out the full timeout."),
    Field("RETROSPECTIVE_HISTORY_DAYS", "RETROSPECTIVE_HISTORY_DAYS", "Trade Filters & Risk",
          "Retrospective memory window (days)",
          type="number", default="60", min=5, max=365, step=1,
          help="How many past trading days the daily retrospective remembers (data/retrospective_history.json) "
               "in order to notice repeating problems (e.g. 'this is the 3rd day in a row VWAP has lost') instead "
               "of re-stating the same observation from scratch every day with no memory of yesterday."),
    Field("RS_GATE", "RS_GATE", "Trade Filters & Risk", "Relative strength gate",
          type="checkbox", default="true",
          help="Require bearish setups to sit in the bottom quartile of combined "
               "relative strength versus SPY. FX, futures and indices are exempt, "
               "and so is any scan where the RS benchmark itself failed to "
               "compute (SPY/RS-cache failure) -- an exemption is never counted "
               "as a pass. A single ticker with too little history for its own "
               "RS reading is NOT exempt: it gets the ambiguous 50.0 sentinel "
               "and is judged as if it were a real median (see docs/strategy/strategy-gates.md). "
               "The bullish half is disabled (RS_LEADER_PERCENTILE=0) because it "
               "measured negative. ON by default since v34's one-shot VALIDATION: "
               "48.50% -> 49.66% win rate (+1.17pp) for 4.07% of alert volume, on "
               "overlapping confidence intervals -- a small improvement, not a "
               "proven edge."),
    # Both defaults are FROZEN from the v34 TRAIN sweep
    # (docs/superpowers/plans/implemented/v34-train-preregistration.md) and must not be
    # changed without a new pre-registration and its own VALIDATION shot.
    Field("RS_LEADER_PERCENTILE", "RS_LEADER_PERCENTILE", "Trade Filters & Risk",
          "RS leader percentile", type="float", default="0", min=0, max=100, step=5,
          help="Bullish setups need combined RS at or above this percentile. "
               "0 disables the bullish half of the gate (a percentile is never "
               "negative, so every bullish setup passes). It ships at 0 because "
               "v34's TRAIN sweep found a bullish gate NEGATIVE at every "
               "threshold measured -- 55/60/65/70/75 cost 28.6%-58.3% of alert "
               "volume for -0.16 to -3.80pp of win rate."),
    Field("RS_LAGGARD_PERCENTILE", "RS_LAGGARD_PERCENTILE", "Trade Filters & Risk",
          "RS laggard percentile", type="float", default="25", min=0, max=50, step=5,
          help="Bearish setups need combined RS at or below this percentile. "
               "25 is v34's TRAIN-frozen value: the bearish arm's win rate ran "
               "monotonically with the threshold and only the bottom quartile "
               "separated on Wilson intervals (32.1% -> 50.0%), for 8.6% of "
               "total alert volume."),

    # --- Options / Opex ---
    # Two tiers. Monthly (the third-Friday expiration, when every listed
    # equity and index option expires together) is when pinning and unwind
    # whipsaw are worst, so it takes all four behaviours. A plain weekly
    # Friday takes only the confluence bump, which is what makes it "light".
    Field("OPEX_CAUTION_ENABLED", "OPEX_CAUTION_ENABLED", "Options / Opex",
          "Opex-day caution enabled",
          type="checkbox", default="false",
          help="Trade more cautiously on options-expiration days: a higher bar to alert, "
               "no new entries into the US close, a wider ATR stop and a smaller position. "
               "Off = every day is treated identically, exactly as before. Enable only "
               "after VALIDATION."),
    Field("OPEX_MONTHLY_CONFIDENCE_BUMP", "OPEX_MONTHLY_CONFIDENCE_BUMP", "Options / Opex",
          "Monthly opex: confidence levels added",
          type="number", default="1", min=0, max=4, step=1,
          help="Added to 'Min confidence level to alert' on a monthly (third-Friday) expiration, "
               "capped at Lv5. 0 disables this tightening. Weekly expirations never take it."),
    Field("OPEX_MONTHLY_CONFLUENCE_BUMP", "OPEX_MONTHLY_CONFLUENCE_BUMP", "Options / Opex",
          "Monthly opex: strategies added",
          type="number", default="1", min=0, max=9, step=1,
          help="Added to 'Min strategies confirmed' on a monthly expiration, capped at 10."),
    Field("OPEX_WEEKLY_CONFLUENCE_BUMP", "OPEX_WEEKLY_CONFLUENCE_BUMP", "Options / Opex",
          "Weekly opex: strategies added",
          type="number", default="1", min=0, max=9, step=1,
          help="Added to 'Min strategies confirmed' on any other Friday expiration, capped at 10. "
               "This is the only tightening a weekly expiration applies."),
    Field("OPEX_NEAR_CLOSE_SUPPRESS_MINUTES", "OPEX_NEAR_CLOSE_SUPPRESS_MINUTES", "Options / Opex",
          "Monthly opex: no new entries within (minutes of the US close)",
          type="number", default="60", min=0, max=390, step=15,
          help="On a monthly expiration, stop opening new trades this many minutes before "
               "16:00 US/Eastern, when pinning and unwind volatility peak. 0 disables the window. "
               "Open trades are still monitored and can still close normally."),
    Field("OPEX_STOP_WIDEN_PCT", "OPEX_STOP_WIDEN_PCT", "Options / Opex",
          "Monthly opex: ATR stop widened by %",
          type="float", default="10.0", min=0, max=100, step=5,
          help="Widens the ATR-derived stop distance on a monthly expiration, to survive "
               "expiration-day whipsaw. Structure-derived stops (Fibonacci, Elliott, "
               "support/resistance) are deliberately NOT widened -- scaling those slides the "
               "stop off the level it exists to sit behind."),
    Field("OPEX_SIZE_REDUCTION_PCT", "OPEX_SIZE_REDUCTION_PCT", "Options / Opex",
          "Monthly opex: position size reduced by %",
          type="float", default="25.0", min=0, max=90, step=5,
          help="Cuts the suggested position size on a monthly expiration. Applies to both "
               "sizing modes: it scales risk-per-trade in 'risk_pct' mode and the allocation "
               "in 'account_pct' mode."),

    # --- Data & display ---
    Field("DEFAULT_HISTORY_PERIOD", "DEFAULT_HISTORY_PERIOD", "Data & Display", "History period",
          default="10y", help="How much daily history to pull for live scanning, e.g. 10y, 5y, 2y, 1y."),
    Field("CURRENCY_SYMBOL", "CURRENCY_SYMBOL", "Data & Display", "Fallback currency symbol",
          type="select", default="€",
          options=[("€", "EUR (€)"), ("$", "USD ($)"), ("£", "GBP (£)")],
          help="Used only when a ticker's real trading currency can't be detected."),
    Field("MARKET_REGIME_TICKER", "MARKET_REGIME_TICKER", "Data & Display", "Market regime benchmark ticker",
          default="SPY", help="Benchmark index used to gauge the overall market trend."),

    # --- Account (informational sizing defaults) ---
    Field("ACCOUNT_BALANCE", "ACCOUNT_BALANCE", "Account Defaults", "Account balance",
          type="float", default="1000000", min=0, step=100,
          help="Seed value the first time data/account.json is created. Edit anytime with !account balance -- not read from .env after that."),
    Field("RISK_PER_TRADE_PCT", "RISK_PER_TRADE_PCT", "Account Defaults", "Risk per trade %",
          type="float", default="1.0", min=0, max=2, step=0.01,
          help="The % of account balance a single trade loses if its stop-loss is hit (1% means a full "
               "stop-out costs 1% of the account). Seeds the account's risk-per-trade the first time the "
               "account is created; that setting sizes the suggested position on every alert, capped at "
               "2%. Edit anytime with !account risk PCT (administrators only)."),
    Field("MAX_OPEN_POSITIONS", "MAX_OPEN_POSITIONS", "Account Defaults", "Max open positions",
          type="number", default="30", min=1, step=1,
          help="Seeds the account's open-position limit. It never blocks an alert: once this many paper "
               "trades are open, new alerts still post but the Discord embed shows a position-limit "
               "warning. Edit anytime with !account maxpositions N (administrators only)."),
    Field("MAX_POSITION_SIZE_PCT", "MAX_POSITION_SIZE_PCT", "Account Defaults", "Max position size % of account",
          type="float", default="0.1", min=0.01, max=100, step=0.01,
          help="Position-size cap: the suggested share count is clipped so shares × entry never exceeds "
               "this % of the account balance. Prevents a very tight stop on a cheap stock from implying "
               "a position that's a large fraction of the account (e.g. at 1% risk, a 0.50 stop on a "
               "$5 stock suggests 10× as many shares as a $5 stop on a $50 stock). 20% is a sensible "
               "ceiling for a single position; lower if you want more diversification headroom."),
    Field("POSITION_SIZING_MODE", "POSITION_SIZING_MODE", "Account Defaults", "Position sizing mode",
          type="select", default="risk_pct",
          options=[("risk_pct", "Fixed risk % per trade"),
                   ("account_pct", "Fixed % of account"),
                   ("kelly", "Quarter-Kelly of strategy stats (capped 2%)"),
                   ("vol_target", "Volatility-targeted (portfolio vol budget)"),
                   ("min_of_all", "Minimum of all estimates (most conservative)")],
          help="<b>Risk %</b> (the original model): size so a full stop-out costs exactly Risk per trade % of "
               "the account -- position size varies with how tight the stop is. <b>Account %</b>: size so the "
               "position itself is always exactly Position size % of account (below) of the account balance, "
               "regardless of stop distance -- e.g. a €1,000,000 account at 0.1% always opens a €1,000 "
               "position. <b>kelly/vol_target/min_of_all</b> are Edge-plan modes: they can only ever REDUCE "
               "risk below your risk % (hard ceiling 2%, quarter-Kelly cap frozen) -- see `!growth` for what "
               "each mode does to the compounding ETA. Live-editable per account via `!account sizing "
               "risk|account|kelly|vol_target|min_of_all`, same as the other Account Defaults below -- this "
               ".env value only seeds a brand-new data/account.json."),
    Field("PORTFOLIO_TARGET_DAILY_VOL_PCT", "PORTFOLIO_TARGET_DAILY_VOL_PCT", "Account Defaults",
          "Portfolio daily vol target (%)", type="float", default="0.7",
          min=0.1, max=3.0, step=0.1,
          help="Only used in 'vol_target'/'min_of_all' sizing mode. Keeps estimated portfolio daily "
               "volatility near this. 0.7% daily ≈ 11% annualized -- calm enough to hold through."),
    Field("PORTFOLIO_HEAT_CAP_PCT", "PORTFOLIO_HEAT_CAP_PCT", "Account Defaults",
          "Portfolio heat cap (%)", type="float", default="6.0",
          min=1, max=20, step=0.5,
          help="Sum of risk-to-stop across every open position never alerts a new entry past this % "
               "of equity. Blocking is flagged, not hidden -- a blocked plan still alerts, labeled "
               "'⛔ heat cap', with suggested size 0, so you can free heat deliberately."),
    Field("HEAT_EARLY_RESERVE_PCT", "HEAT_EARLY_RESERVE_PCT", "Account Defaults",
          "Heat reserve for the end-of-scan pass (%)", type="float", default="25",
          min=0, max=90, step=5,
          help="v263. With ALERT_EARLY_POST=on, early posts may fill portfolio heat only up to the cap "
               "minus this share of it (25 = early posts stop at 75 % of PORTFOLIO_HEAT_CAP_PCT). A plan "
               "that would dip into the reserve is held and decided best-first at scan end. Clamped to "
               "0-90. Ignored when ALERT_EARLY_POST=off."),
    Field("CORRELATED_HEAT_CAP_PCT", "CORRELATED_HEAT_CAP_PCT", "Account Defaults",
          "Correlated cluster heat cap (%)", type="float", default="3.0",
          min=0.5, max=10, step=0.5,
          help="Open positions whose 90-day returns correlate above 0.75 with a new candidate (or "
               "share its sector when price history is too thin to correlate) count their heat "
               "against this separate, tighter budget -- three 'different' 0.9-correlated trades are "
               "really one trade at 3x size. Blocking is flagged, not hidden, same as the portfolio "
               "heat cap above."),
    Field("SECTOR_HEAT_CAP_PCT", "SECTOR_HEAT_CAP_PCT", "Account Defaults",
          "Sector heat cap (%)", type="float", default="3.0",
          min=0.5, max=10, step=0.5,
          help="Sum of risk-to-stop across every open position in the same sector never alerts a new entry "
               "in that sector past this % of equity. Prevents overconcentration in a single sector. Blocking "
               "is flagged, not hidden -- a blocked plan still alerts, labeled with the sector name and heat, "
               "so you can diversify deliberately."),
    Field("SHORT_GAP_SIZING", "SHORT_GAP_SIZING", "Account Defaults",
          "SHORT gap-aware sizing (v183)", type="checkbox", default="true",
          help="v183. On (default): a SHORT plan is sized on max(stop distance, entry x the ticker's "
               "p99 up-gap over 250 completed bars), so a routine bad squeeze gap stays inside the per-trade "
               "dollar risk. The stop never moves and R stays measured on the stop; only the share count can "
               "shrink. The rule in force is stamped on each plan when it is created, so flipping this never "
               "changes an alerted plan. Off: every new short is sized on the stop, byte-for-byte as before "
               "v183. Longs follow LONG_GAP_SIZING."),
    Field("LONG_GAP_SIZING", "LONG_GAP_SIZING", "Account Defaults",
          "LONG gap-aware sizing (v191)", type="checkbox", default="false",
          help="v191 Part B. On: a LONG plan is sized on max(stop distance, entry x the ticker's "
               "p99 down-gap over 250 completed bars), the mirror of SHORT_GAP_SIZING, so a "
               "routine bad gap through the stop stays inside the per-trade dollar risk. A gap "
               "beyond the ticker's own p99 still can exceed it. The stop never moves and R stays "
               "measured on the stop; only the share count can shrink. Stamped on each plan at "
               "creation, so flipping this never resizes an alerted plan. Off (default): every "
               "long is sized on the stop, byte-for-byte as before v191."),
    Field("MAX_OPEN_PER_HORIZON", "MAX_OPEN_PER_HORIZON", "Account Defaults",
          "Max open trades per horizon",
          type="number", default="4", min=1, max=20, step=1,
          help="Caps how many open positions can share one swing horizon (e.g. all '4w' trades), "
               "so capital doesn't concentrate in a single horizon's regime. Same flagged-not-hidden "
               "treatment as the heat caps above -- a blocked plan still alerts, labeled, size 0."),
    Field("POSITION_SIZE_PCT_OF_ACCOUNT", "POSITION_SIZE_PCT_OF_ACCOUNT", "Account Defaults",
          "Position size % of account",
          type="float", default="0.1", min=0.001, max=100, step=0.01,
          help="Only used when Position sizing mode above is 'Account %'. The position's total value (shares "
               "× entry) is sized to exactly this % of the account balance -- e.g. 0.1% on a €1,000,000 "
               "account opens a €1,000 position on every trade. Live-editable with `!account positionpct PCT`."),
    Field("MAX_POSITION_VALUE_ABSOLUTE", "MAX_POSITION_VALUE_ABSOLUTE", "Account Defaults",
          "Max position size (absolute $)",
          type="float", default="1000", min=0, step=10,
          help="Hard currency cap: a trade's position value (shares × entry) never exceeds this many currency "
               "units, full stop -- applied ON TOP OF (and independent of) the %-based caps above. Unlike a "
               "%-only cap, this holds regardless of what the account balance grows or shrinks to, so \"every "
               "trade costs at most $1,000\" stays true even if the balance changes. Set to 0 to disable and "
               "rely on the %-based cap alone. Live-editable with `!account maxposition <amount>`."),
    Field("MAX_RISK_AMOUNT_ABSOLUTE", "MAX_RISK_AMOUNT_ABSOLUTE", "Account Defaults",
          "Max loss per trade (absolute $)",
          type="float", default="100", min=0, step=10,
          help="Hard currency cap: the REAL risk if a trade's stop-loss is hit (final shares × stop distance) "
               "never exceeds this many currency units, regardless of sizing mode, Risk per trade %, or account "
               "balance. This is what actually guarantees a fixed max loss per trade -- a %-only risk setting "
               "silently stops meaning that the moment the balance changes. Set to 0 to disable. Live-editable "
               "with `!account maxrisk <amount>`."),
    Field("DD_THROTTLE_ENABLED", "DD_THROTTLE_ENABLED", "Account Defaults",
          "Drawdown throttle ladder enabled",
          type="checkbox", default="false",
          help="Enable a mechanical drawdown-based risk multiplier that cuts position size as equity "
               "drawdown deepens: no cut at 0-8% DD, 0.75x at 8-12%, 0.50x at 12-16%, 0.25x at 16-20%, "
               "and 0.0x (new entries paused) above 20%. Once paused, entries resume only after DD recovers "
               "below 15% (hysteresis prevents flapping at the 20% line)."),
    Field("KILLSWITCH_DEFAULT_ON", "KILLSWITCH_DEFAULT_ON", "Account Defaults",
          "Kill switch engaged by default",
          type="checkbox", default="false",
          help="Whether the new-entry kill switch (E47, swingbot/core/edge/throttle.py) starts ENGAGED "
               "the first time data/killswitch.json is created -- a fresh install, or after that file is "
               "deleted. Once the file exists, its own stored 'on' value is the source of truth and this "
               "setting has no further effect; toggle the switch itself with `!killswitch on|off` or the "
               "admin Risk page. OFF by default so the bot is always free to open new positions as "
               "qualifying setups appear -- flip to true only if you want new installs to start paused "
               "pending manual review."),

    # --- Secondary alerts (email + push, fires only on high-confidence qualifying setups) ---
    Field("SECONDARY_ALERT_MIN_CONFIDENCE", "SECONDARY_ALERT_MIN_CONFIDENCE", "Secondary Alerts",
          "Min confidence level for secondary alerts",
          type="select", default="4", options=["1", "2", "3", "4", "5"],
          help="Secondary channels (email, push) only fire for setups at this confidence level or above. "
               "Default 4 (High) avoids spam on marginal signals -- you still see everything in Discord."),
    Field("ALERT_EMAIL_ENABLED", "ALERT_EMAIL_ENABLED", "Secondary Alerts", "Email alerts enabled",
          type="checkbox", default="false",
          help="Send an email for every qualifying alert above the min confidence level. "
               "Requires SMTP_HOST, SMTP_USER, SMTP_PASSWORD, and ALERT_EMAIL_TO to be configured."),
    Field("ALERT_EMAIL_TO", "ALERT_EMAIL_TO", "Secondary Alerts", "Alert recipient email address",
          help="Where alert emails are sent. Can be the same as SMTP_USER (send to yourself) or different."),
    Field("SMTP_HOST", "SMTP_HOST", "Secondary Alerts", "SMTP server host",
          default="smtp.gmail.com",
          help="SMTP server for sending alert emails. Gmail: smtp.gmail.com. Outlook: smtp.office365.com."),
    Field("SMTP_PORT", "SMTP_PORT", "Secondary Alerts", "SMTP server port",
          type="number", default="587", min=1, max=65535, step=1,
          help="587 for STARTTLS (recommended). 465 for SSL. 25 for unencrypted (not recommended)."),
    Field("SMTP_USER", "SMTP_USER", "Secondary Alerts", "SMTP username / sender address",
          help="Email address the alerts are sent FROM. For Gmail use an App Password (not your account password)."),
    Field("SMTP_PASSWORD", "SMTP_PASSWORD", "Secondary Alerts", "SMTP password",
          type="password", sensitive=True,
          help="SMTP login password. For Gmail, create an App Password at myaccount.google.com/apppasswords "
               "(requires 2FA). Never use your real account password here."),
    Field("ALERT_PUSH_ENABLED", "ALERT_PUSH_ENABLED", "Secondary Alerts", "Push notifications enabled (ntfy.sh)",
          type="checkbox", default="false",
          help="Send a push notification via ntfy.sh for every qualifying alert. Free, no account needed -- "
               "pick a unique topic name, set it below, and subscribe via the ntfy app on iOS/Android."),
    Field("NTFY_TOPIC", "NTFY_TOPIC", "Secondary Alerts", "ntfy.sh topic name",
          help="Your unique ntfy.sh topic -- the URL will be https://ntfy.sh/<topic>. Choose something "
               "hard to guess (e.g. swingbot-yourname-abc123) since anyone who knows the topic can subscribe."),

    # --- Multi-timeframe confluence ---
    Field("HTF_CONFLUENCE_ENABLED", "HTF_CONFLUENCE_ENABLED", "Multi-Timeframe Confluence",
          "Higher-timeframe bias filter enabled",
          type="checkbox", default="true",
          help="Check each ticker's own higher-timeframe EMA bias (50-day for short horizons, 200-day for "
               "longer ones) before accepting a signal. Counter-trend signals are flagged in the embed "
               "and in the plan-quality score's htf component -- the filter is informational only and "
               "does not suppress or reduce the confidence score."),
    Field("MTF_ADJACENT_GATE", "MTF_ADJACENT_GATE", "Multi-Timeframe Confluence",
          "Adjacent-horizon hard gate",
          type="checkbox", default="false",
          help="Drop a scenario when the next horizon up trends against it "
               "(e.g. a 2w bullish setup while the 4w trend is bearish). "
               "The longest horizon is exempt. Enable only after VALIDATION."),

    # --- Plan Engine v2 (rollout flags, spec 2026-07-11-v2-unified-plan-engine-design) ---
    Field("PLAN_ENGINE_V2", "PLAN_ENGINE_V2", "Plan Engine v2", "Plan engine v2 mode",
          type="select", default="on", options=["off", "shadow", "on"],
          help="off = legacy behavior. shadow = v2 plans are computed and logged to "
               "data/shadow_plans.jsonl during scans but NOT posted (parity evidence for cutover). "
               "on = scan alerts price and emit v2 plans (badges, TP1/TP2, entry triggers). "
               "Defaults to 'on' for immediate deployment; set to 'shadow' first if you'd rather "
               "compare against legacy numbers for a few sessions before trusting it live."),
    Field("SCALE_OUT_ENABLED", "SCALE_OUT_ENABLED", "Plan Engine v2", "Scale-out exits enabled",
          type="checkbox", default="true",
          help="At TP1, close 50% and move the stop to the runner floor -- entry plus 2/3 of "
               "the entry-to-TP1 move (v39, was plain break-even) -- while the runner rides "
               "toward TP2 behind a chandelier ATR trail that only ever ratchets that floor "
               "further into profit. STALE NUMBERS: the win-rate/expectancy figures in README's "
               "Plan Engine v2 section were measured under the pre-v39 break-even floor and have "
               "not been re-measured against this one. v39 is strictly more protective of realized "
               "gains, never less, so it shipped without a fresh pre-registration; a TRAIN/"
               "VALIDATION run against the new floor is future work, not a gate this shipped behind."),
    Field("INTRADAY_MANAGER_V2", "INTRADAY_MANAGER_V2", "Plan Engine v2", "Intraday plan manager enabled",
          type="checkbox", default="true",
          help="The 60s monitor manages the full plan lifecycle: pending entry triggers, break-even "
               "moves, TP1 partials, runner trail, invalidation - with a Discord alert per transition."),
    Field("INTRADAY_RTH_ONLY", "INTRADAY_RTH_ONLY", "Plan Engine v2",
          "Manage plans only during regular US trading hours", type="checkbox", default="true",
          help="The 60s plan manager ticks only Mon-Fri 09:30-16:00 America/New_York. "
               "Set false only to reproduce pre-v64 24/7 behaviour."),
    Field("EXTENDED_HOURS_EXIT_CHECK", "EXTENDED_HOURS_EXIT_CHECK", "Plan Engine v2",
          "Close on stop/target hits during premarket and after-hours", type="checkbox",
          default="true",
          help="Outside regular hours but outside the quiet window below, check open plans "
               "for a confirmed stop-loss or final-target hit and close immediately -- no "
               "break-even arming, TP1 partial-banking or trailing-stop updates outside "
               "regular hours, only a terminal close. Set false to reproduce pre-v70 "
               "behaviour (fully dark outside 09:30-16:00 ET)."),
    Field("QUIET_HOURS_START_BERLIN", "QUIET_HOURS_START_BERLIN", "Plan Engine v2",
          "Quiet hours start (Berlin time, 24h)", type="number", default="23", min=0, max=23, step=1,
          help="No plan monitoring at all from this hour (Europe/Berlin) through "
               "QUIET_HOURS_END_BERLIN, and none at all on Saturday/Sunday (also Berlin-local). "
               "Deliberately the operator's own clock, not the market's -- see "
               "is_quiet_hours()'s docstring."),
    Field("QUIET_HOURS_END_BERLIN", "QUIET_HOURS_END_BERLIN", "Plan Engine v2",
          "Quiet hours end (Berlin time, 24h)", type="number", default="8", min=0, max=23, step=1,
          help="Extended-hours exit checks resume at this hour (Europe/Berlin)."),
    Field("EXTENDED_HOURS_DEBOUNCE_TICKS", "EXTENDED_HOURS_DEBOUNCE_TICKS", "Plan Engine v2",
          "Extended-hours confirmation ticks", type="number", default="2", min=1, max=5, step=1,
          help="Consecutive 60s extended-hours polls that must confirm a stop/target breach "
               "before closing -- guards against a single thin premarket/after-hours print "
               "(see v64's Divergence B) triggering a close a liquid market never would have."),
    Field("TRAIL_NOTIFY_MIN_R", "TRAIL_NOTIFY_MIN_R", "Plan Engine v2",
          "Stop-move ping threshold (R)", type="float", default="0.25",
          min=0.01, max=1.0, step=0.05,
          help="The execution feed (simple-alerts channel) sends MOVE STOP once a plan's "
               "resting stop has moved at least this many R -- of the plan's initial risk -- "
               "from the stop last delivered. Values outside 0.01-1 are clamped: break-even "
               "is a 1R move, so a threshold above 1 would stop a failed break-even ping "
               "from ever being re-sent."),
    # v267 (spec 2026-12-04-v267-23h-plan-lifecycle-design): extended-hours resting orders.
    Field("EXT_ENTRIES", "EXT_ENTRIES", "Plan Engine v2",
          "Extended-hours entries and targets (23h)", type="select", default="on",
          options=["on", "off"],
          help="on = new plans rest their entry limit and target through the 23-hour session "
               "(pre-market, after-hours, overnight) like the broker's GTC extended-hours orders. "
               "off = entries and targets fill in regular hours only. Stops rest 23h in both modes. "
               "A flip applies only to plans issued after it; resting plans keep the order line "
               "they were issued with. The loss-streak brake (EXT_LOSS_STREAK) can force off "
               "without editing this value. v267."),
    Field("EXT_PRINT_BAND_R", "EXT_PRINT_BAND_R", "Plan Engine v2",
          "Extended-hours print band (R)", type="float", default="0.10", min=0, max=1, step=0.01,
          help="Outside regular hours a print or minute bar counts for any leg only inside the "
               "current NBBO widened by max(1 tick, this many R). Rejects bad ticks a real "
               "resting order would never fill on. v267."),
    Field("EXT_QUOTE_MAX_AGE_S", "EXT_QUOTE_MAX_AGE_S", "Plan Engine v2",
          "Extended-hours quote max age (s)", type="number", default="60", min=5, max=600, step=1,
          help="A quote older than this does not vouch for an extended-hours print; the leg then "
               "needs poll confirmation (PREMARKET_STOP_CONFIRM_POLLS consecutive polls beyond "
               "the level). v267."),
    Field("EXT_LOSS_STREAK", "EXT_LOSS_STREAK", "Plan Engine v2",
          "Extended-hours loss-streak brake", type="number", default="4", min=1, max=20, step=1,
          help="This many consecutive stop-outs whose crossing print came outside regular hours "
               "set the extended-hours brake: new plans are issued with regular-hours entries "
               "only and a Discord notice is posted. The admin clears the brake on the Risk "
               "page; it never rewrites EXT_ENTRIES. A safety brake, not a reading of the "
               "pre-registration. v267."),

    # --- Data sources (optional external market-data APIs) ---
    Field("FMP_API_KEY", "FMP_API_KEY", "Data Sources", "Financial Modeling Prep API key",
          type="password", sensitive=True, default="",
          help="Optional. API key for Financial Modeling Prep (financialmodelingprep.com), used by "
               "the FMP data crawler (scripts/data/fmp_crawl.py, core/fmp_client.py) to pull prices, "
               "fundamentals, earnings, transcripts, and more. Works on the free tier -- endpoints "
               "your tier can't reach are skipped, not fatal -- and on any paid tier with no code "
               "change. Leave blank to disable FMP crawling."),
    Field("ALPACA_ENABLED", "ALPACA_ENABLED", "Data Sources",
          "Use Alpaca for live US bars/quotes",
          type="checkbox", default="true",
          help="v106. When on, live-path daily bars, 1h bars and last-trade prices for "
               "US equities/ETFs come from Alpaca (SIP bars >=15 min old, IEX last "
               "trade), falling back per symbol to yfinance. Off = exact pre-v106 "
               "yfinance behaviour. Backtests read Alpaca only through the v162 history store (TRAINING_DATA_SOURCE). Harmless with no "
               "ALPACA_API_KEY_ID/SECRET set -- the router falls back to yfinance "
               "for everything until keys are added."),
    Field("ALPACA_API_KEY_ID", "ALPACA_API_KEY_ID", "Data Sources", "Alpaca API key ID",
          type="password", sensitive=True, default="",
          help="From the Alpaca dashboard (paper or live account; market data is the same)."),
    Field("ALPACA_API_SECRET_KEY", "ALPACA_API_SECRET_KEY", "Data Sources",
          "Alpaca API secret key", type="password", sensitive=True, default="",
          help="Paired with ALPACA_API_KEY_ID."),
    Field("ALPACA_DATA_FEED_LIVE", "ALPACA_DATA_FEED_LIVE", "Data Sources",
          "Alpaca live-price feed", default="iex",
          help="'iex' on the free plan, 'sip' on a paid plan. Bars always use SIP."),
    Field("STREAM_MONITOR", "STREAM_MONITOR", "Data Sources",
          "Stream open and pending symbols (Alpaca IEX)", type="select", default="off",
          options=["off", "on"],
          help="v263. 'on' = open positions and pending entries (max 30 symbols) are watched on Alpaca's "
               "IEX trade stream; a print at a stop, target or entry wakes the existing monitors at once "
               "instead of waiting for the 60 s poll. A touch is a wake-up, never a fill. Connects only in "
               "the bot container (SWINGBOT_CONTAINER=bot), 04:00-20:00 ET on trading days; Alpaca allows "
               "one stream per account, so a dev instance never connects. 'off' closes the socket at the "
               "next 60 s resync."),
    Field("ALPACA_TIMEOUT_SECONDS", "ALPACA_TIMEOUT_SECONDS", "Data Sources",
          "Alpaca call timeout (s)", type="number", default="5", min=1, max=30, step=1,
          help="Past this an Alpaca call is abandoned and the symbols fall back to yfinance."),
    Field("ALPACA_BARS_TIMEOUT_SECONDS", "ALPACA_BARS_TIMEOUT_SECONDS", "Data Sources",
          "Alpaca bulk-bars timeout (s)", type="number", default="20", min=1, max=120, step=1,
          help="Shared deadline for one bulk bars call (daily bars across all batches, 1h bars). "
               "A 19-symbol 2y daily batch takes ~2 s, so the 5 s quote timeout is far too tight "
               "for it. ALPACA_TIMEOUT_SECONDS stays the deadline for quotes. Past this the "
               "missed symbols fall back to yfinance."),
    Field("ADMIN_YF_LOCK_TIMEOUT_SECONDS", "ADMIN_YF_LOCK_TIMEOUT_SECONDS", "Data Sources",
          "Admin: yfinance wait limit (s)", type="number", default="10", min=1, max=120, step=1,
          help="How long an admin page request waits for the shared yfinance download lock "
               "before rendering without that data. Stops slow Yahoo responses queueing "
               "requests until the admin runs out of connections. Admin web process only; "
               "the scanner always waits. Read at admin start -- restart the admin to apply."),
    Field("ALPACA_MAX_TRADE_AGE_SECONDS", "ALPACA_MAX_TRADE_AGE_SECONDS", "Data Sources",
          "Max IEX last-trade age in session (s)", type="number", default="300",
          min=30, max=3600, step=30,
          help="During the regular session an older IEX print is treated as a miss so a "
               "lagging print never reaches a trading caller."),
    Field("ALPACA_BREAKER_FAILURES", "ALPACA_BREAKER_FAILURES", "Data Sources",
          "Alpaca breaker: consecutive failures", type="number", default="3",
          min=1, max=20, step=1, help="Failed calls in a row before Alpaca is skipped."),
    Field("ALPACA_BREAKER_COOLDOWN_SECONDS", "ALPACA_BREAKER_COOLDOWN_SECONDS",
          "Data Sources", "Alpaca breaker cool-down (s)", type="number", default="300",
          min=30, max=3600, step=30, help="How long Alpaca is skipped once the breaker opens."),
    Field("TRAINING_DATA_SOURCE", "TRAINING_DATA_SOURCE", "Data Sources",
          "Training data source", type="select", default="alpaca",
          options=["alpaca", "yfinance"],
          help="v162. Which daily bars every backtest, grid and the admin Tuning page train on. "
               "'alpaca' = the history store data/market_data/ (Alpaca SIP, all adjustments, "
               "from 2016; built by scripts/data/fetch_alpaca_history.py). 'yfinance' = the "
               "legacy data/backtest_cache/. With 'alpaca' and no store a run stops with an "
               "error naming the missing manifest -- never a zero-ticker run. A script's "
               "--data-source overrides this; a set BACKTEST_CACHE_DIR means yfinance. Rollback "
               "is this one line set to yfinance. The live scan and alerts never read it."),
    Field("SPOT_QUOTE_MAX_AGE_SECONDS", "SPOT_QUOTE_MAX_AGE_SECONDS", "Data Sources",
          "Max spot metals quote age (s)", type="number", default="900",
          min=60, max=86400, step=60,
          help="v109. XAUUSD/XAGUSD are priced off gold-api.com's spot quote. A quote whose "
               "updatedAt is older than this is treated exactly like a missing one: the scan "
               "skips new signals for that metal and open plans are not stepped until a fresh "
               "quote arrives. Never falls back to unscaled futures prices."),
    Field("MARKETDATA_LAYER", "MARKETDATA_LAYER", "Data Sources",
          "Shared market-data layer", type="select", default="off",
          options=["off", "count", "on"],
          help="v171. 'off' = exact pre-v171 fetch paths, no layer code runs. 'count' = every "
               "Alpaca/yfinance call is made exactly as today and counted per hour by provider, "
               "kind, asker and outcome (the baseline week). 'on' = one shared, Postgres-"
               "coordinated cache with per-asker freshness windows, cross-process single-flight "
               "and one money-first budget. Production runs 'on' since 2026-10-29."),
    Field("DAILY_DELTA_FETCH", "DAILY_DELTA_FETCH", "Data Sources",
          "Daily bars: delta fetch + write-back", type="checkbox", default="false",
          help="v171 D3/D4. On: the scan keeps closed daily bars on disk (Alpaca-basis "
               "market_data/daily_alpaca for Alpaca symbols, market_data/daily for the rest), "
               "fetches only a short recent window per scan and full-refetches on any "
               "adjustment change. Off: today's crawl."),
    Field("PLAN_REBUILD_ENABLED", "PLAN_REBUILD_ENABLED", "Data Sources",
          "Rebuild plans from a last-second quote", type="checkbox", default="false",
          help="v171 D5. On: every main-scan and SHORT-lane plan is re-priced from a quote "
               "(a trade or bid/ask midpoint under 60 s old; the quote-to-persist clock is 5 s) right before it posts, and its price gates re-run."),
    Field("TAPE_SHARED_ENABLED", "TAPE_SHARED_ENABLED", "Data Sources",
          "Admin tape from the bot's shared copy", type="checkbox", default="false",
          help="v171 D7. On: the bot fetches the index tape once a minute into the shared "
               "cache, with labelled ETF change-% proxies when Yahoo is blank; the admin reads "
               "that copy."),
    Field("MARKETDATA_PG_TIMEOUT_MS", "MARKETDATA_PG_TIMEOUT_MS", "Data Sources",
          "Layer: Postgres timeout (ms)", type="number", default="250", min=50, max=5000, step=50,
          help="v171. Statement timeout for every shared-cache read, lease and budget call. "
               "Past it the asker fetches directly (fail open)."),
    # v260 B4: side-pool sizes per container role (SWINGBOT_CONTAINER via config.PROCESS_ROLE, v261) -- built once, so restart-only.
    Field("MARKETDATA_PG_POOL_TIMEOUT_MS", "MARKETDATA_PG_POOL_TIMEOUT_MS", "Data Sources",
          "Layer: pool wait (ms)", type="number", default="1000", min=100, max=10000, step=50,
          hot_reloadable=False,
          help="v260. Restart-only. How long a shared-cache call waits for a free side-pool "
               "connection before it fails open; separate from the statement timeout above."),
    Field("MARKETDATA_PG_POOL_BOT_SIZE", "MARKETDATA_PG_POOL_BOT_SIZE", "Data Sources",
          "Layer pool: bot size", type="number", default="2", min=1, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Side-pool connections the bot process keeps open (pool_size)."),
    Field("MARKETDATA_PG_POOL_BOT_OVERFLOW", "MARKETDATA_PG_POOL_BOT_OVERFLOW", "Data Sources",
          "Layer pool: bot overflow", type="number", default="3", min=0, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Extra side-pool connections the bot process may open under "
               "load (max_overflow)."),
    Field("MARKETDATA_PG_POOL_ADMIN_SIZE", "MARKETDATA_PG_POOL_ADMIN_SIZE", "Data Sources",
          "Layer pool: admin size", type="number", default="1", min=1, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Side-pool connections the admin process keeps open (pool_size; "
               "one gunicorn worker, 16 threads)."),
    Field("MARKETDATA_PG_POOL_ADMIN_OVERFLOW", "MARKETDATA_PG_POOL_ADMIN_OVERFLOW", "Data Sources",
          "Layer pool: admin overflow", type="number", default="3", min=0, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Extra side-pool connections the admin process may open under "
               "load (max_overflow; one gunicorn worker, 16 threads)."),
    Field("MARKETDATA_PG_POOL_REFRESHER_SIZE", "MARKETDATA_PG_POOL_REFRESHER_SIZE", "Data Sources",
          "Layer pool: refresher size", type="number", default="1", min=1, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Side-pool connections the refresher process keeps open (pool_size)."),
    Field("MARKETDATA_PG_POOL_REFRESHER_OVERFLOW", "MARKETDATA_PG_POOL_REFRESHER_OVERFLOW", "Data Sources",
          "Layer pool: refresher overflow", type="number", default="1", min=0, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Extra side-pool connections the refresher process may open "
               "under load (max_overflow)."),
    Field("MARKETDATA_PG_POOL_WORKER_SIZE", "MARKETDATA_PG_POOL_WORKER_SIZE", "Data Sources",
          "Layer pool: worker size", type="number", default="1", min=1, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Side-pool connections each spawned scan or quote worker keeps "
               "open (pool_size)."),
    Field("MARKETDATA_PG_POOL_WORKER_OVERFLOW", "MARKETDATA_PG_POOL_WORKER_OVERFLOW", "Data Sources",
          "Layer pool: worker overflow", type="number", default="1", min=0, max=10, step=1,
          hot_reloadable=False,
          help="v260. Restart-only. Extra side-pool connections each spawned scan or quote worker "
               "may open under load (max_overflow)."),
    Field("MARKETDATA_LEASE_SECONDS", "MARKETDATA_LEASE_SECONDS", "Data Sources",
          "Layer: fetch lease (s)", type="number", default="30", min=5, max=300, step=5,
          help="v171. How long one process's claim on a key lasts; a dead holder's claim "
               "expires after this."),
    Field("QUOTE_MAX_AGE_REQUOTE_S", "QUOTE_MAX_AGE_REQUOTE_S", "Data Sources",
          "Max quote age: pre-post re-quote (s)", type="number", default="5", min=1, max=60, step=1,
          help="v171 D2/D5. The re-quote right before a plan posts."),
    Field("QUOTE_MAX_AGE_MONITOR_S", "QUOTE_MAX_AGE_MONITOR_S", "Data Sources",
          "Max quote age: stop monitor (s)", type="number", default="15", min=1, max=120, step=1,
          help="v171 D2. Trade monitor and plan manager."),
    Field("QUOTE_MAX_AGE_SCAN_S", "QUOTE_MAX_AGE_SCAN_S", "Data Sources",
          "Max quote age: scan (s)", type="number", default="15", min=1, max=120, step=1,
          help="v171 D2. The scan's live-prices phase and the SHORT lane."),
    Field("QUOTE_MAX_AGE_DASHBOARD_S", "QUOTE_MAX_AGE_DASHBOARD_S", "Data Sources",
          "Max quote age: admin Dashboard (s)", type="number", default="15", min=1, max=300, step=1,
          help="v171 D2. The admin page that always shows the latest price."),
    Field("QUOTE_MAX_AGE_ADMIN_S", "QUOTE_MAX_AGE_ADMIN_S", "Data Sources",
          "Max quote age: other admin pages (s)", type="number", default="60", min=5, max=600, step=5,
          help="v171 D2. Watchlist, Trades, Risk, Charts; shown with its age."),
    Field("INDEX_QUOTE_MAX_AGE_S", "INDEX_QUOTE_MAX_AGE_S", "Data Sources",
          "Max index-tape quote age (s)", type="number", default="60", min=5, max=600, step=5,
          help="v171 D2/D7."),
    Field("EARNINGS_MAX_AGE_S", "EARNINGS_MAX_AGE_S", "Data Sources",
          "Max earnings-date age (s)", type="number", default="21600", min=600, max=172800, step=600,
          help="v171 D2. Earnings dates for the alert path and the admin (6 h)."),
    Field("REBUILD_PRICE_MAX_AGE_S", "REBUILD_PRICE_MAX_AGE_S", "Data Sources",
          "Rebuild: max trade/quote age (s)", type="number", default="60", min=5, max=600, step=5,
          help="v171 D5. A last trade, then a bid/ask midpoint, younger than this re-prices "
               "the plan; otherwise the scan price is kept and flagged 'price not confirmed live'."),
    Field("TAPE_STALE_FALLBACK_S", "TAPE_STALE_FALLBACK_S", "Data Sources",
          "Tape: admin self-fetch after (s)", type="number", default="180", min=60, max=1800, step=30,
          help="v171 D7. When the bot's shared tape entry is older than this, the admin "
               "fetches the tape itself at admin priority."),
    Field("ALPACA_BUDGET_PER_MINUTE", "ALPACA_BUDGET_PER_MINUTE", "Data Sources",
          "Shared Alpaca budget (calls/min)", type="number", default="150", min=10, max=10000, step=10,
          help="v171 D6. One bucket for every process on the Alpaca account. Stop monitoring, "
               "the re-quote and the scan never wait behind background or admin calls."
               " v262 headroom table (spec Results): twice the worst minute at 150 tickers, never above 180."),
    Field("YF_BUDGET_PER_MINUTE", "YF_BUDGET_PER_MINUTE", "Data Sources",
          "Shared yfinance budget (calls/min)", type="number", default="60", min=5, max=2000, step=5,
          help="v171 D6. One bucket for the VM's egress IP (bot and admin)."
               " v262 headroom table: yfinance publishes no limit, so 60 stays the cap."),
    Field("MARKETDATA_ASYNC", "MARKETDATA_ASYNC", "Data Sources",
          "Async fetch path (scan)", type="select", default="off",
          options=["off", "shadow", "on"],
          help="v262. 'off' = the scan fetches frames and live prices in spawned worker "
               "processes, as before. 'shadow' = that path still serves the scan; the async "
               "path refetches the same symbols on the market-data loop afterwards and logs "
               "differences to logs/async_shadow.jsonl. 'on' = the async path serves the scan "
               "(yfinance stays in a spawned process). 'shadow' and 'on' need "
               "MARKETDATA_LAYER=on (the shared budget); otherwise they log an ERROR and run "
               "'off'. Rollback: set 'off' and SIGHUP."),
    Field("MARKETDATA_ASYNC_CONCURRENCY", "MARKETDATA_ASYNC_CONCURRENCY", "Data Sources",
          "Async fetch: requests in flight", type="number", default="4", min=1, max=8, step=1,
          help="v262. Most Alpaca requests the market-data loop has open at once, per process. "
               "Every request also takes a shared budget token first. A change applies on the "
               "next fetch after a SIGHUP; requests already in flight finish under the old limit."),
    Field("QUOTE_STALE_SESSION_S", "QUOTE_STALE_SESSION_S", "Data Sources",
          "Stale quote at alert time: regular session (s)", type="float", default="60",
          min=10, max=600, step=5,
          help="v262. In the regular session, an alert whose quote (print or bid/ask time) is "
               "older than this gets one targeted refetch before it posts; still stale after "
               "it, the alert says how old its price is."),
    Field("QUOTE_STALE_EXTENDED_S", "QUOTE_STALE_EXTENDED_S", "Data Sources",
          "Stale quote at alert time: pre-market/after-hours (s)", type="float", default="300",
          min=30, max=3600, step=30,
          help="v262. Same rule as QUOTE_STALE_SESSION_S for pre-market and after-hours. "
               "A closed session never refetches and shows 'last close, <day>'."),
    Field("DELTA_WINDOW_MAX_DAYS", "DELTA_WINDOW_MAX_DAYS", "Data Sources",
          "Delta fetch: max window (days)", type="number", default="30", min=7, max=120, step=1,
          help="v171 D4. A longer gap since the last verified bar means a full refetch."),
    Field("ALPACA_ANCHOR_DATE", "ALPACA_ANCHOR_DATE", "Data Sources",
          "Alpaca cache: anchor bar date", default="2017-01-03",
          help="v171 D4. The Alpaca-basis cache's adjustment fingerprint is the first bar on "
               "or after this date; any change in its adjusted close forces a full refetch."),
    Field("REANCHOR_WEEKDAY", "REANCHOR_WEEKDAY", "Data Sources",
          "Weekly re-anchor: weekday (0=Mon)", type="number", default="6", min=0, max=6, step=1,
          help="v171 D4. Weekly full refetch of every watchlist symbol, outside session."),
    Field("REANCHOR_HOUR", "REANCHOR_HOUR", "Data Sources",
          "Weekly re-anchor: hour (Berlin)", type="number", default="4", min=0, max=23, step=1,
          help="v171 D4."),
    Field("TAPE_PROXY_SYMBOLS", "TAPE_PROXY_SYMBOLS", "Data Sources",
          "Tape ETF proxies (index=ETF,...)",
          default="^GSPC=SPY,^NDX=QQQ,^DJI=DIA,^VIX=VIXY,SI=F=SLV",
          help="v171 D7. Shown as change % only, labelled as a proxy, when Yahoo is blank for "
               "the index. The last '=' separates the ETF (so 'SI=F=SLV' maps SI=F to SLV)."),
    # v201: admin market refresher (compose service "refresher").
    Field("ADMIN_REFRESHER", "ADMIN_REFRESHER", "Data Sources",
          "Admin market refresher", type="select", default="on", options=["on", "off"],
          help="v201. 'on' (with MARKETDATA_LAYER=on) = admin pages read prices and FX only "
               "from what the refresher service stored; no page load fetches. "
               "'off' = the pre-v201 request-time fetch paths, exactly."),
    Field("ADMIN_REFRESH_REGULAR_S", "ADMIN_REFRESH_REGULAR_S", "Data Sources",
          "Refresher cadence: regular hours (s)", type="number", default="30",
          min=10, max=300, step=1,
          help="v201. Seconds between refresher quote cycles during the NYSE regular session."),
    Field("ADMIN_REFRESH_EXTENDED_S", "ADMIN_REFRESH_EXTENDED_S", "Data Sources",
          "Refresher cadence: pre/after hours (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v201. Seconds between refresher quote cycles in pre-market and after-hours."
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."),
    Field("ADMIN_REFRESH_CLOSED_S", "ADMIN_REFRESH_CLOSED_S", "Data Sources",
          "Refresher cadence: market closed (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v201. Seconds between refresher quote cycles while the market is closed."),
    Field("ADMIN_REFRESH_YF_FALLBACK_CAP", "ADMIN_REFRESH_YF_FALLBACK_CAP", "Data Sources",
          "Refresher: yfinance fallback cap per cycle", type="number", default="150",
          min=0, max=500, step=1,
          help="v201. Most symbols one refresher cycle may fetch from yfinance when Alpaca has no quote."),
    Field("ADMIN_REFRESH_MARK_TIMEOUT_S", "ADMIN_REFRESH_MARK_TIMEOUT_S", "Data Sources",
          "Refresher: in-flight mark timeout (s)", type="number", default="120",
          min=30, max=900, step=1,
          help="v201. An in-flight refresh mark older than this is treated as abandoned."),
    Field("ADMIN_REFRESH_FX_UNKNOWN_RETRY_S", "ADMIN_REFRESH_FX_UNKNOWN_RETRY_S", "Data Sources",
          "Refresher: retry an unknown quote currency after (s)", type="number", default="21600",
          min=600, max=604800, step=60,
          help="v201. A symbol whose quote currency could not be resolved is retried after this long."),
    Field("ADMIN_STALE_PRICE_REGULAR_S", "ADMIN_STALE_PRICE_REGULAR_S", "Data Sources",
          "Price stale after: regular hours (s)", type="number", default="120",
          min=30, max=1800, step=1,
          help="v201. A stored price older than this is labelled stale during the regular session."),
    Field("ADMIN_STALE_PRICE_EXTENDED_S", "ADMIN_STALE_PRICE_EXTENDED_S", "Data Sources",
          "Price stale after: pre/after hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v201. A stored price older than this is labelled stale in pre-market and after-hours."
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."),
    Field("ADMIN_SNAPSHOT_REGULAR_S", "ADMIN_SNAPSHOT_REGULAR_S", "Data Sources",
          "Snapshot cadence: regular hours (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v204. Seconds between admin snapshot rebuilds (risk, analytics, calendar) "
               "during the NYSE regular session."),
    Field("ADMIN_SNAPSHOT_EXTENDED_S", "ADMIN_SNAPSHOT_EXTENDED_S", "Data Sources",
          "Snapshot cadence: pre/after hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v204. Seconds between admin snapshot rebuilds in pre-market and after-hours."
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."),
    Field("ADMIN_SNAPSHOT_CLOSED_S", "ADMIN_SNAPSHOT_CLOSED_S", "Data Sources",
          "Snapshot cadence: market closed (s)", type="number", default="3600",
          min=300, max=21600, step=1,
          help="v204. Seconds between admin snapshot rebuilds while the market is closed."),
    Field("ADMIN_SNAPSHOT_BUDGET_S", "ADMIN_SNAPSHOT_BUDGET_S", "Data Sources",
          "Snapshot build budget (s)", type="number", default="90",
          min=10, max=600, step=1,
          help="v204. Most seconds one snapshot build may take. An in-flight snapshot "
               "mark is treated as abandoned after this budget + 30 s."),
    Field("ADMIN_STALE_SNAPSHOT_REGULAR_S", "ADMIN_STALE_SNAPSHOT_REGULAR_S", "Data Sources",
          "Snapshot stale after: regular hours (s)", type="number", default="600",
          min=60, max=3600, step=1,
          help="v204. A snapshot older than this is labelled stale during the regular "
               "session. While the market is closed, a snapshot is stale when it was built "
               "before the last regular close, or when its inputs are stale."),
    Field("ADMIN_STALE_SNAPSHOT_EXTENDED_S", "ADMIN_STALE_SNAPSHOT_EXTENDED_S", "Data Sources",
          "Snapshot stale after: pre/after hours (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v204. A snapshot older than this is labelled stale in pre-market and "
               "after-hours. While the market is closed, a snapshot is stale when it was "
               "built before the last regular close, or when its inputs are stale."
               " v266: the refresher and the admin read the per-phase PREMARKET / AFTERHOURS / "
               "OVERNIGHT keys; this key serves only a caller passing the three-state 'extended'."),
    Field("BENCHMARK_PROXY_SYMBOLS", "BENCHMARK_PROXY_SYMBOLS", "Data Sources",
          "Benchmark ETF proxies (index=ETF,...)", default="^IXIC=ONEQ,^DJI=DIA",
          help="v208. Analytics Benchmark tab uses the ETF's daily change when Yahoo has no "
               "daily bars for the index. The row is flagged as a proxy. The last '=' separates the ETF."),
    # v266: one 23/5 session clock and RTH-only daily bars (spec § 1, § 3).
    Field("SESSION_MODEL", "SESSION_MODEL", "Data Sources",
          "Session clock model", type="select", default="23x5",
          options=["23x5", "rth"],
          help="v266. Selects the phase table behind session.session_phase / trade_date / "
               "is_market_live. '23x5' = the exchanges' overnight session: 21:00-04:00 New "
               "York is 'overnight' (dated the next trading day) and 20:00-21:00 is the "
               "maintenance 'pause'. 'rth' = the pre-v266 clock: 20:00-04:00 is 'closed', so "
               "every phase maps 1:1 onto session_state. Read per call; set 'rth' if the "
               "exchanges slip the overnight launch. Never touches daily bars "
               "(that is RTH_BAR_SOURCE). A bad value falls back to 23x5."),
    Field("RTH_BAR_SOURCE", "RTH_BAR_SOURCE", "Data Sources",
          "Daily bars: RTH source", type="select", default="provider",
          options=["provider", "rebuild"],
          help="v266. Bar-side kill switch. 'provider' = Alpaca's own daily bars, screened "
               "by the RTH guard before they are cached. 'rebuild' = the Alpaca provider "
               "builds each daily bar from 30-minute RTH bins (09:30 open through the "
               "closing cross) under the cache basis 'alpaca-rth' "
               "(market_data/daily_alpaca_rth/, one full refetch per symbol on the switch). "
               "Set 'rebuild' if overnight prints leak into the SIP daily bars. Read per "
               "call. A bad value falls back to provider."),
    # v266 § 2: admin refresher, price-staleness and snapshot knobs per session phase
    # (New York: premarket 04:00-09:30, afterhours close-20:00, overnight 21:00-04:00,
    # pause 20:00-21:00). Defaults copy the EXTENDED keys (live phases) / CLOSED keys (pause).
    Field("ADMIN_REFRESH_PREMARKET_S", "ADMIN_REFRESH_PREMARKET_S", "Data Sources",
          "Refresher cadence: pre-market (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles in pre-market (04:00-09:30 New York)."),
    Field("ADMIN_REFRESH_AFTERHOURS_S", "ADMIN_REFRESH_AFTERHOURS_S", "Data Sources",
          "Refresher cadence: after-hours (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles after the regular close until 20:00 New York."),
    Field("ADMIN_REFRESH_OVERNIGHT_S", "ADMIN_REFRESH_OVERNIGHT_S", "Data Sources",
          "Refresher cadence: overnight session (s)", type="number", default="300",
          min=60, max=3600, step=1,
          help="v266. Seconds between refresher quote cycles in the overnight session "
               "(21:00-04:00 New York, SESSION_MODEL=23x5)."),
    Field("ADMIN_REFRESH_PAUSE_S", "ADMIN_REFRESH_PAUSE_S", "Data Sources",
          "Refresher cadence: maintenance pause (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. Seconds between refresher quote cycles in the 20:00-21:00 New York "
               "maintenance pause (SESSION_MODEL=23x5). Prices are never labelled stale then."),
    Field("ADMIN_STALE_PRICE_PREMARKET_S", "ADMIN_STALE_PRICE_PREMARKET_S", "Data Sources",
          "Price stale after: pre-market (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in pre-market."),
    Field("ADMIN_STALE_PRICE_AFTERHOURS_S", "ADMIN_STALE_PRICE_AFTERHOURS_S", "Data Sources",
          "Price stale after: after-hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in after-hours."),
    Field("ADMIN_STALE_PRICE_OVERNIGHT_S", "ADMIN_STALE_PRICE_OVERNIGHT_S", "Data Sources",
          "Price stale after: overnight session (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. A stored price older than this is labelled stale in the overnight session."),
    Field("ADMIN_SNAPSHOT_PREMARKET_S", "ADMIN_SNAPSHOT_PREMARKET_S", "Data Sources",
          "Snapshot cadence: pre-market (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in pre-market."),
    Field("ADMIN_SNAPSHOT_AFTERHOURS_S", "ADMIN_SNAPSHOT_AFTERHOURS_S", "Data Sources",
          "Snapshot cadence: after-hours (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in after-hours."),
    Field("ADMIN_SNAPSHOT_OVERNIGHT_S", "ADMIN_SNAPSHOT_OVERNIGHT_S", "Data Sources",
          "Snapshot cadence: overnight session (s)", type="number", default="900",
          min=60, max=7200, step=1,
          help="v266. Seconds between admin snapshot rebuilds in the overnight session."),
    Field("ADMIN_SNAPSHOT_PAUSE_S", "ADMIN_SNAPSHOT_PAUSE_S", "Data Sources",
          "Snapshot cadence: maintenance pause (s)", type="number", default="3600",
          min=300, max=21600, step=1,
          help="v266. Seconds between admin snapshot rebuilds in the 20:00-21:00 New York "
               "maintenance pause. A snapshot is judged then like while the market is closed."),
    Field("ADMIN_STALE_SNAPSHOT_PREMARKET_S", "ADMIN_STALE_SNAPSHOT_PREMARKET_S", "Data Sources",
          "Snapshot stale after: pre-market (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in pre-market."),
    Field("ADMIN_STALE_SNAPSHOT_AFTERHOURS_S", "ADMIN_STALE_SNAPSHOT_AFTERHOURS_S", "Data Sources",
          "Snapshot stale after: after-hours (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in after-hours."),
    Field("ADMIN_STALE_SNAPSHOT_OVERNIGHT_S", "ADMIN_STALE_SNAPSHOT_OVERNIGHT_S", "Data Sources",
          "Snapshot stale after: overnight session (s)", type="number", default="1800",
          min=300, max=7200, step=1,
          help="v266. A snapshot older than this is labelled stale in the overnight session."),
    # v148: ops alerts (spec O3/O4).
    Field("PROVIDER_FALLBACK_ALERT_PCT", "PROVIDER_FALLBACK_ALERT_PCT", "Data Sources",
          "Ops alert: provider fallback above (%)", type="number", default="20",
          min=1, max=100, step=1,
          help="v148. A scheduled scan whose Alpaca-to-yfinance fallback rate "
               "(yfinance-fallback / (alpaca + yfinance-fallback)) exceeds this posts a "
               "provider-degraded notice to the ops channel, once per incident, and a "
               "recovery notice when a later scan is back under both thresholds."),
    Field("EMPTY_SYMBOLS_ALERT_PCT", "EMPTY_SYMBOLS_ALERT_PCT", "Data Sources",
          "Ops alert: empty symbols above (%)", type="number", default="5",
          min=1, max=100, step=1,
          help="v148. A scheduled scan in which more than this share of tickers came back "
               "with no price frame, or an empty one, posts the same provider-degraded notice."),
    # v271: plan data freshness (spec § 1, § 2).
    Field("STALE_FRAME_GUARD", "STALE_FRAME_GUARD", "Data Sources",
          "Stale daily frame guard (live scan)", type="select", default="on",
          options=["on", "log", "off"],
          help="v271. on: the live scan skips new signals for a ticker whose daily frame "
               "misses a session it should contain (open trades are still monitored). "
               "log: log it, scan anyway. off: no skip (the stale-frame ops notice still fires; "
               "silence it with STALE_FRAME_ALERT_PCT=100)."),
    Field("STALE_FRAME_ALERT_PCT", "STALE_FRAME_ALERT_PCT", "Data Sources",
          "Ops alert: stale daily frames above (%)", type="number", default="10",
          min=1, max=100, step=1,
          help="v271. Two scans in a row with more than this share of tickers on a stale "
               "daily frame post one ops-channel notice, and one when a scan is back under."),
    Field("FRESHNESS_BY_DATE", "FRESHNESS_BY_DATE", "Data Sources",
          "Refresher: judge daily files by data date", type="select", default="on",
          options=["on", "off"],
          help="v271. on: the hourly refresher and the scan's legacy cache gate also treat "
               "a daily file whose last bar misses a session as stale, so an empty provider "
               "reply no longer makes it look fresh. off: mtime only."),
    Field("EMPTY_REPLY_RETRY_MINUTES", "EMPTY_REPLY_RETRY_MINUTES", "Data Sources",
          "Refresher: retry a date-stale daily file after (min)", type="number",
          default="30", min=5, max=720, step=5,
          help="v271. A daily file missing a session is asked again after this many "
               "minutes; after 3 empty replies in a row it waits the normal daily cadence."),
    # v248: held-position price watch (spec § 4, § 5).
    Field("HELD_PRICE_STALE_ALERT_MIN", "HELD_PRICE_STALE_ALERT_MIN", "Data Sources",
          "Ops alert: held price stale after (min)", type="number", default="10",
          min=1, max=120, step=1,
          help="v248. During the regular session, an open trade whose last trade price is "
               "older than this, or that has no price at all, posts one ops-channel notice "
               "per ticker per session day, plus one recovery line. It also caps the "
               "yfinance per-ticker backoff for a held ticker in the regular session. "
               "Deliberately longer than ADMIN_STALE_PRICE_REGULAR_S (the panel's stale "
               "colour): the panel turns red first, Discord is paged only if it stays stale."),
    Field("OPS_ALERT_WEBHOOK_URL", "OPS_ALERT_WEBHOOK_URL", "Data Sources",
          "Ops alert webhook URL (heartbeat cron)", type="password", default="",
          sensitive=True, hot_reloadable=False,
          help="Read from .env by the heartbeat_watch cron on the VM "
               "(scripts/ops/heartbeat_watch.sh), not by the bot or the admin; the cron "
               "picks a change up on its next run."),

    # --- Admin UI (affects the admin container, not the bot -- see docstring) ---
    Field("ADMIN_USERNAME", "ADMIN_USERNAME", "Admin UI", "Admin username",
          default="admin", hot_reloadable=False,
          help="Requires restarting the ADMIN container to take effect, not the bot."),
    Field("ADMIN_PASSWORD", "ADMIN_PASSWORD", "Admin UI", "Admin password",
          type="password", default="admin", sensitive=True, hot_reloadable=False,
          help="Requires restarting the ADMIN container to take effect, not the bot. Change this from the default."),
    Field("ADMIN_PORT", "ADMIN_PORT", "Admin UI", "Admin UI port",
          type="number", default="1234", min=1, max=65535, step=1, hot_reloadable=False,
          help="Requires restarting the ADMIN container (Flask can't rebind its own port live)."),
    Field("DASHBOARD_REFRESH_SECONDS", "DASHBOARD_REFRESH_SECONDS", "Admin UI", "Dashboard auto-refresh (seconds)",
          type="number", default="15", min=2, max=300, step=1,
          help="How often the Dashboard page's open-trades table auto-refreshes while the 'Auto-refresh' "
               "checkbox is on. Takes effect on your next Dashboard page load -- no restart needed."),
    Field("LOGS_REFRESH_SECONDS", "LOGS_REFRESH_SECONDS", "Admin UI", "Logs auto-refresh (seconds)",
          type="number", default="10", min=2, max=300, step=1,
          help="How often the Logs page auto-refreshes while its own 'Auto-refresh' checkbox is on. "
               "Takes effect on your next Logs page load -- no restart needed."),
    Field("ADMIN_SLOW_REQUEST_MS", "ADMIN_SLOW_REQUEST_MS", "Admin UI", "Slow admin request log threshold (ms)",
          type="number", default="2000", min=100, max=60000, step=100,
          help="v205. An /api/v1 request slower than this logs one 'slow request' line in the admin log "
               "(path, total, db time, statement count). Read on every request: a saved .env applies "
               "on the next request, no restart."),
    Field("ADMIN_STORE_SNAPSHOT", "ADMIN_STORE_SNAPSHOT", "Admin UI", "Admin store snapshot",
          type="select", default="on", options=["on", "off"],
          help="v218. 'on' = the admin keeps trades, plans and journal notes in memory between "
               "requests, invalidated by database notifications, and sends ETags on the closed "
               "Trades view. 'off' = every request reads the database, exactly as before v218. "
               "Read on every request: a saved .env applies on the next request, no restart."),
    Field("ADMIN_PREBUILT_VIEWS", "ADMIN_PREBUILT_VIEWS", "Admin UI", "Admin prebuilt views",
          type="select", default="on", options=["on", "off"],
          help="v250. 'on' = the refresher stores the common Analytics views, rebuilt when their "
               "inputs change; the admin serves one only while its fingerprint equals the live data. "
               "'off' = every request computes, as before v250. Read at call time: no restart."),

    # --- Discord Alerts (Cockpit v3 / Plan B) ---
    Field("ALERT_EMBED_LAYOUT", "ALERT_EMBED_LAYOUT", "Discord Alerts", "Alert embed layout",
          type="select", default="detailed", options=["detailed", "compact"],
          help="'detailed' (default) shows every section this bot has always shown. 'compact' shows "
               "just the headline, trade plan table, and a one-line quality summary -- confluence/"
               "what-changed/branch sections are dropped to fit more alerts on screen at once. "
               "Purely a rendering choice; no scoring or filtering changes."),
    # v151: the plan-detail link on every plan-carrying embed. Bot-side on
    # purpose -- the Admin UI group configures the admin container, while this
    # one is read by the bot at embed-build time (apply_chrome's link_base).
    Field("ADMIN_PUBLIC_URL", "ADMIN_PUBLIC_URL", "Discord Alerts", "Admin UI public URL (plan links)",
          type="text", default="", hot_reloadable=True,
          help="Read by the bot each time it builds an alert embed — SIGHUP applies a change, no "
               "restart. The admin UI's base URL as reached from the device you open Discord on "
               "(e.g. the Cloudflare tunnel hostname); empty = no link."),
    Field("DAILY_DIGEST_ENABLED", "DAILY_DIGEST_ENABLED", "Discord Alerts", "Daily top-plans digest enabled",
          type="checkbox", default="false",
          help="Post a curated 'Top plans today' digest (VALIDATED plans only, ranked by follow score) "
               "to the alerts channel right after the trading session closes for the day. WEAK plans stay "
               "visible everywhere else (!plans, live alerts) -- the digest is deliberately the curated "
               "shortlist, not the full picture."),
    Field("DIGEST_MAX_PLANS", "DIGEST_MAX_PLANS", "Discord Alerts", "Default plan count for !top / daily digest",
          type="number", default="3", min=1, max=10, step=1,
          help="Default number of plans shown by `!top` when no explicit count is given, and the "
               "daily Top-Plans digest's plan count (Task B37). Purely a display cap."),
    Field("ALERT_SYMBOL_COOLDOWN_HOURS", "ALERT_SYMBOL_COOLDOWN_HOURS", "Discord Alerts",
          "Per-symbol alert cooldown (hours)",
          type="float", default="24", min=0, step=1,
          help="On the scheduled session scan only, an alert for the same ticker, direction and "
               "horizon is not posted when one was posted within this many hours. The plan is still "
               "built, managed and in the book -- only the Discord post is held, and the ops channel "
               "says how many. !check and the admin-UI scan are never held. 0 = off."),
    Field("FEED_POSTS_ENABLED", "FEED_POSTS_ENABLED", "Discord Alerts",
          "Record simple-channel posts for voice notifications (v227)",
          type="checkbox", default="true",
          help="v227. On (default): every post the simple trades channel accepts is also written "
               "to the feed_posts table, and an open bomeo-capital.com tab speaks its headline. "
               "Off: nothing is recorded and the site stays silent; Discord is unaffected."),

    # --- Execution Realism (Edge plan Task E11) ---
    Field("SLIPPAGE_BPS", "SLIPPAGE_BPS", "Execution Realism", "Slippage (bps per side)",
          type="float", default="5", min=0, max=50, step=1,
          help="Every backtest v1 entry/exit fill is worsened by this many basis points -- buys fill "
               "higher, sells fill lower. 5 bps is a conservative-for-liquid-names default (the E12 "
               "liquidity screen is what makes that assumption defensible). Only affects "
               "`run_backtest(..., exit_model='v1')`; the v2 exit simulator (live Plan Engine) is "
               "untouched."),
    Field("COMMISSION_PER_TRADE", "COMMISSION_PER_TRADE", "Execution Realism", "Commission per side ($)",
          type="float", default="1.0", min=0, max=20, step=0.5,
          help="Flat commission charged per fill (entry and exit each pay this once, so a round trip "
               "pays it twice). Converted to an R deduction against COMMISSION_RISK_BASIS and "
               "subtracted from every v1 backtest trade's r_multiple."),
    Field("COMMISSION_RISK_BASIS", "COMMISSION_RISK_BASIS", "Execution Realism", "Commission risk basis ($)",
          type="float", default="100.0",
          help="Dollar risk-per-trade assumed when converting commission into an R deduction (default "
               "$100 risked/trade = 1% of a $10k account). Purely a unit-conversion constant for the "
               "unit-less backtest -- it does not change position sizing."),

    # --- Universe & Scanning (Edge plan Task E12) ---
    Field("UNIVERSE_MIN_DOLLAR_VOL", "UNIVERSE_MIN_DOLLAR_VOL", "Universe & Scanning", "Min avg dollar volume ($/day)",
          type="float", default="20000000",
          help="20-day average of Close x Volume must clear this floor or the ticker is skipped for NEW "
               "signals this scan (existing open trades keep being monitored regardless -- see "
               "swingbot/core/marketdata/universe.py). $20M/day is what makes the E11 slippage assumption (5 bps) "
               "defensible; thinner names would see much worse real-world fills than that models."),
    Field("UNIVERSE_MIN_PRICE", "UNIVERSE_MIN_PRICE", "Universe & Scanning", "Min last close price ($)",
          type="float", default="5.0", min=0, step=0.5,
          help="Last close below this floor skips the ticker for new signals this scan -- filters penny "
               "stocks, whose price action/spreads behave differently from the swing-trade universe this "
               "bot is tuned for."),
    Field("LIQUIDITY_EXEMPT_NON_EQUITY", "LIQUIDITY_EXEMPT_NON_EQUITY", "Universe & Scanning",
          "Exempt futures/FX/indices from the dollar-volume floor",
          type="checkbox", default="false",
          help="v115. On: futures, FX and indices skip the average dollar-volume floor, because "
               "Yahoo reports their volume in contracts or as 0, so Close x Volume understates "
               "them. Off (default, the 09-22 behaviour): they must clear UNIVERSE_MIN_DOLLAR_VOL, "
               "so a thin-contract future such as SI=F is skipped for new signals. Spot metals "
               "(XAUUSD, XAGUSD) are exempt either way. History and price floors always apply."),
    # SR5 renamed the admin UI's Universe workspace to Watchlist, end to end.
    # This key and its section are deliberately NOT part of that rename, and
    # this note exists so nobody "finishes the job" later: *watchlist* is the
    # UI workspace and the bot's `!watchlist`-managed ticker list; *universe*
    # survives as the name of the scan-BREADTH setting, which is a different
    # thing -- note that "watchlist" is one of this field's own values. It is
    # also a live `.env` key on a deployed server, so renaming it would be a
    # config migration for no gain.
    Field("SCAN_UNIVERSE", "SCAN_UNIVERSE", "Universe & Scanning", "Scan universe",
          type="select", default="watchlist",
          options=["watchlist", "sp500", "sp500_top150", "etfs", "sp500+etfs"],
          help="What the scanner covers. The watchlist is ALWAYS included on top of any "
               "universe. Flip beyond watchlist only after the E77 rollout checklist."),
    Field("SHORT_UNIVERSE_ENABLED", "SHORT_UNIVERSE_ENABLED", "Universe & Scanning",
          "SHORT extra-universe lane (v118)",
          type="checkbox", default="false",
          help="v118. On: S&P 500 members outside the base universe are scanned for BEARISH "
               "confluence only (broad weakness in a bearish SPY regime, isolated weakness "
               "otherwise). Extra symbols never enter base breadth, the base RS cache, the base "
               "strategy pass or a bullish alert. No broker order is ever placed and borrow "
               "availability is not checked -- confirm a borrow before acting on an alert. "
               "Off (default): the scan is unchanged."),
    Field("SHORT_UNIVERSE_BROAD_ENABLED", "SHORT_UNIVERSE_BROAD_ENABLED", "Universe & Scanning",
          "SHORT extra lane: admit broad-weakness mode (v118)", type="checkbox", default="false",
          help="v118 per-mode admission. Needs SHORT_UNIVERSE_ENABLED. Off (default): no broad-weakness "
               "candidate can reach an alert. Flip only after the pre-registered v118 gate passes for "
               "this mode on its own."),
    Field("SHORT_UNIVERSE_ISOLATED_ENABLED", "SHORT_UNIVERSE_ISOLATED_ENABLED", "Universe & Scanning",
          "SHORT extra lane: admit isolated-weakness mode (v118)", type="checkbox", default="false",
          help="v118 per-mode admission. Needs SHORT_UNIVERSE_ENABLED. Off (default): no isolated-weakness "
               "candidate can reach an alert. Flip only after the pre-registered v118 gate passes for "
               "this mode on its own."),
    Field("SHORT_UNIVERSE_RESEARCH_MODE", "SHORT_UNIVERSE_RESEARCH_MODE", "Universe & Scanning",
          "SHORT extra lane: research replay mode (v118)", type="select", default="off",
          options=["off", "broad", "isolated"],
          help="v118 research-only measurement knob: the historical replay "
               "(scripts/backtest/measure_arms.py) adds the extra lane in this one weakness mode. "
               "Nothing in the live bot reads it -- SHORT_UNIVERSE_ENABLED alone turns the live "
               "lane on. Off (default): the replay is the base lane only."),
    Field("COMPRESSION_SHORT_RESEARCH_MODE", "COMPRESSION_SHORT_RESEARCH_MODE", "Universe & Scanning",
          "Compression short: research replay mode (v119)", type="select", default="off",
          options=["off", "broad", "isolated"],
          help="v119 research-only measurement knob: the historical replay "
               "(scripts/backtest/measure_arms.py, StrategyEngine) adds the masked First Bearish "
               "Compression Release short in its bearish 2w research cell, admitting only this one "
               "weakness mode. Nothing in the live bot reads it -- the live strategy mask stays "
               "closed. Off (default): the replay runs without the compression short."),
    Field("TURTLE_SOUP_RESEARCH_MODE", "TURTLE_SOUP_RESEARCH_MODE", "Universe & Scanning",
          "Turtle Soup: research replay mode (v180)", type="select", default="off",
          options=["off", "structural"],
          help="v180 research-only measurement knob: the historical replay "
               "(scripts/backtest/measure_arms.py, StrategyEngine) adds the masked Turtle Soup long "
               "in its bullish 2w research cell, with the structural stop and level-map target. "
               "Nothing in the live bot reads it -- the live strategy mask stays closed. "
               "Off (default): the replay runs without Turtle Soup."),
    Field("SHORT_UNIVERSE_MAX_SYMBOLS", "SHORT_UNIVERSE_MAX_SYMBOLS", "Universe & Scanning",
          "SHORT extra lane: max symbols per scan", type="number", default="50", min=1, max=500, step=1,
          help="v118 operational safeguard (not a search knob): the extra lane fetches at most this many "
               "symbols per scan, in snapshot order, after the base alerts have been sent."),
    Field("SHORT_UNIVERSE_FETCH_BUDGET_SECONDS", "SHORT_UNIVERSE_FETCH_BUDGET_SECONDS",
          "Universe & Scanning", "SHORT extra lane: fetch budget (seconds)",
          type="number", default="120", min=10, max=1800, step=10,
          help="v118 operational safeguard (not a search knob): the extra lane stops fetching further "
               "chunks once this much time has passed and records budget_exhausted. Base scan unaffected."),
    Field("SHORT_RISK_NOTICE", "SHORT_RISK_NOTICE", "Universe & Scanning",
          "SHORT squeeze/event notice (v183)", type="checkbox", default="true",
          help="v183. On (default): every SHORT alert and plan page shows short interest, days to cover and "
               "float (with their report date), any earnings and ex-dividend date inside the planned hold. "
               "Display only -- never a filter, score or gate. Off: short alerts are byte-for-byte as before v183."),
    Field("SHORT_SQUEEZE_SI_PCT", "SHORT_SQUEEZE_SI_PCT", "Universe & Scanning",
          "SHORT squeeze warning: short interest (% of float)", type="float", default="10.0",
          min=1, max=100, step=0.5,
          help="v183. The notice line is prefixed with the squeeze-risk warning when short interest is at "
               "least this % of the float (or days to cover reaches the threshold below). Display only."),
    Field("SHORT_SQUEEZE_DTC", "SHORT_SQUEEZE_DTC", "Universe & Scanning",
          "SHORT squeeze warning: days to cover", type="float", default="5.0",
          min=0.5, max=30, step=0.5,
          help="v183. The notice line is prefixed with the squeeze-risk warning when days to cover is at "
               "least this many days (or short interest reaches the threshold above). Display only."),
    Field("EARNINGS_BLACKOUT_SESSIONS", "EARNINGS_BLACKOUT_SESSIONS", "Universe & Scanning",
          "Earnings blackout (sessions before the reaction)", type="number", default="0", min=0, max=5, step=1,
          help="Blocks a setup when the next earnings reaction is 1 to this many trading sessions away (0 = off). "
               "ETFs never block. Pre-registered by spec v82; stays 0 unless VALIDATION passes."),
    Field("SCAN_WORKERS", "SCAN_WORKERS", "Universe & Scanning", "Scan thread-pool size",
          type="number", default="1", min=1, max=16, step=1,
          help="Thread-pool size for per-ticker scanning. Was 4, changed to 1 (v56): "
               "measured directly against the 78-ticker watchlist, cpu-time/wall-time stayed "
               "~1.0x at every worker count from 1-8 -- per-ticker work (collect_candidate_levels "
               "et al.) is dominated by pure-Python list/set/dict/sort glue around small pandas "
               "calls, not big enough vectorized ops to release the GIL for a useful stretch, so "
               "more threads bought zero real parallelism and 4 was measurably slower than 1 "
               "(pure thread/GIL contention overhead). Only raise this with real multi-core "
               "speedup confirmed (e.g. after moving analyze to a process pool) or a much larger "
               "SCAN_UNIVERSE, watched with the E82 telemetry."),
    Field("ANALYSIS_CACHE", "ANALYSIS_CACHE", "Universe & Scanning", "Analysis prefix cache",
          type="select", default="off", options=["off", "on"],
          help="v245. on = work that is a pure function of the frame minus its last bar is "
               "cached per ticker; the last bar and the live price are recomputed every scan, so "
               "alerts are byte-identical to off. off is the rollback switch (same alerts, slower)."),
    Field("STRUCTURE_CACHE_MAX", "STRUCTURE_CACHE_MAX", "Universe & Scanning",
          "Analysis cache entries",
          type="number", default="320", min=0, max=20000, step=10,
          help="v245. Most entries the analysis cache keeps (LRU; three per ticker, so 320 holds "
               "106). Raise it before the watchlist outgrows that; watch rss_mb in scan telemetry."),
    Field("SCAN_CACHE_MAX_AGE_HOURS", "SCAN_CACHE_MAX_AGE_HOURS", "Universe & Scanning",
          "Scan cache max age (hours)",
          type="number", default="6", min=1, max=48, step=1,
          help="How old market_data/daily/{TICKER}.csv may be before a scan treats the "
               "ticker as cold and refetches it. Deliberately below data_refresh's own 12h "
               "daily window so the scan's freshness bar is independent of the background "
               "refresh loop's refetch cadence. Swing horizons run 2w-9m, so only today's "
               "daily bar matters -- a warm ticker costs no network at all."),
    Field("FETCH_WORKERS", "FETCH_WORKERS", "Universe & Scanning",
          "Offline replay process-pool size",
          type="number", default="0", min=0, max=32, step=1,
          help="Process-pool size for the offline scenario replay (backtest_scenarios.py). "
               "0 means auto: max(1, cpu_count() - 1). No longer consulted by the live scan's "
               "cold-ticker fetch (v55: that path is one batched call per chunk, not one "
               "process per ticker) -- see BATCH_FETCH_CHUNK_SIZE."),
    Field("BATCH_FETCH_CHUNK_SIZE", "BATCH_FETCH_CHUNK_SIZE", "Universe & Scanning",
          "Batched fetch chunk size (tickers)",
          type="number", default="100", min=10, max=500, step=10,
          help="Tickers per batched yf.download() call, for both the cold-ticker OHLCV "
               "fetch and the live-price fetch (v55). One chunk covers today's whole "
               "watchlist; a larger watchlist splits into multiple chunks, each an "
               "independent bounded call so one bad chunk can't sink the rest."),
    Field("COLD_FETCH_TIMEOUT_SECONDS", "COLD_FETCH_TIMEOUT_SECONDS", "Universe & Scanning",
          "Cold-fetch batch wall-clock budget (seconds)",
          type="number", default="180", min=30, max=1800, step=15,
          help="Hard cap on how long one batched cold-ticker fetch (one chunk of "
               "BATCH_FETCH_CHUNK_SIZE tickers) waits before giving up. yf.download()'s own "
               "timeout=10 default is not a reliable ceiling -- a stalled DNS lookup or a "
               "fork-inherited lock can wedge a worker past it with no exception and no CPU "
               "use. Without this budget the whole crawl (and every session_scan tick behind "
               "it, since discord.ext.tasks.Loop will not start the next tick until this one "
               "returns) can hang indefinitely: production incident 2026-08-24, bot appeared "
               "offline for 2+ hours behind one stuck ticker. Past the budget, whatever "
               "hasn't resolved is logged and treated as a failed fetch."),
    Field("LIVE_PRICE_TIMEOUT_SECONDS", "LIVE_PRICE_TIMEOUT_SECONDS", "Universe & Scanning",
          "Live-price batch wall-clock budget (seconds)",
          type="number", default="60", min=15, max=600, step=15,
          help="Hard cap on how long one batched live-price fetch (one chunk of "
               "BATCH_FETCH_CHUNK_SIZE tickers, fetched every scan for the whole watchlist -- "
               "see _fetch_live_prices) waits before giving up. Same rationale as "
               "COLD_FETCH_TIMEOUT_SECONDS; a smaller default because this call is 1-day/"
               "1-minute data, not up to 2 years of daily bars."),
    Field("MARKET_DATA_AUTO_REFRESH", "MARKET_DATA_AUTO_REFRESH", "Universe & Scanning",
          "Auto-refresh market data cache",
          type="checkbox", default="true",
          help="While the bot runs, keep market_data/{timeframe}/{TICKER}.csv current for the "
               "training timeframes (monthly, weekly, daily, hourly). Incremental: only bars "
               "newer than each CSV's last row are fetched, and each timeframe is re-checked "
               "on its own schedule (hourly every 4h, daily 12h, weekly/monthly 24h), so a "
               "typical wake-up costs no network at all."),
    Field("MARKET_DATA_REFRESH_MINUTES", "MARKET_DATA_REFRESH_MINUTES", "Universe & Scanning",
          "Market data refresh check (minutes)",
          type="number", default="60", min=15, max=1440, step=15,
          help="How often the auto-refresh loop WAKES UP. It does not fetch on every wake -- "
               "the per-timeframe staleness rule decides that. Lower this only if you want "
               "new hourly candles picked up sooner."),
    Field("MARKET_DATA_REFRESH_BUDGET_SECONDS", "MARKET_DATA_REFRESH_BUDGET_SECONDS",
          "Universe & Scanning", "Market data refresh time budget (seconds)",
          type="number", default="120", min=15, max=3600, step=15,
          help="Hard cap on one refresh sweep's wall-clock time. Once hit, the sweep stops "
               "starting new fetches and picks up whatever it didn't reach on the next wake -- "
               "nothing is lost, staleness just carries over. Exists because an unbounded sweep "
               "(a large stale backlog after downtime, or a slow/rate-limited provider) can run "
               "long enough on a small box to starve the Discord gateway heartbeat and drop the "
               "bot's connection -- this is what happened in production on 2026-08-24."),
    Field("MARKET_DATA_TIMEFRAMES", "MARKET_DATA_TIMEFRAMES", "Universe & Scanning",
          "Auto-refreshed timeframes",
          type="text", default="monthly,weekly,daily,hourly,15min,5min",
          help="Comma-separated timeframe folders to keep current. Names come from "
               "swingbot/core/marketdata/data_store.py:TIMEFRAMES. 15min and 5min are archived "
               "FORWARD (v87): Yahoo serves them for ~60 days only, so the archive is only as "
               "deep as the day it started, and removing them here stops the archive -- bars "
               "that age out meanwhile are gone for good. They refresh every 24h, after hourly. "
               "1min is accepted but not archived by default (~600 MB/year, little use at swing horizons)."),
    Field("REGIME_GATES_ENABLED", "REGIME_GATES_ENABLED", "Universe & Scanning",
          "Per-strategy regime gates enabled",
          type="checkbox", default="false",
          help="Restricts each strategy's entries to the market regimes listed for it in "
               "swingbot/core/market/strategy_types.py:REGIME_ALLOW (entry_filters.apply_regime_gate). "
               "The market-context channel that feeds this is wired in both the live scan "
               "and the backtest (swingbot/core/market/market_context.py), so the gate DOES bite -- but "
               "REGIME_ALLOW ships empty BY EVIDENCE, not as a placeholder: the v17 P2a fold ran "
               "the pre-registered rule on TRAIN and no cell cleared it (see "
               "docs/superpowers/results/2026-08-08-regime-allow-train.md). Enabling this today "
               "therefore changes no entry decision. Do not hand-fill that table to make the flag "
               "do something -- that reopens a closed pre-registration. NOTE: this flag is also what makes market context "
               "fail closed -- with it on and the benchmark unavailable, entries are blocked "
               "rather than silently passed."),
    Field("STRATEGY_ALERTS_MODE", "STRATEGY_ALERTS_MODE", "Universe & Scanning",
          "Strategy-sourced alerts (v93)",
          type="select", default="off",
          options=[("off", "Off"),
                   ("shadow", "Shadow -- build and store strategy plans, no alert, no paper trade"),
                   ("live", "Live -- alerts + paper trades")],
          help="v93. Runs the per-strategy entry rules (entry_filters.entries_for, the same "
               "functions the backtest and the registry badges are measured with) on the last "
               "COMPLETED daily bar of every scanned ticker/horizon, after the confluence pass. "
               "off: the scan is byte-identical to before v93. shadow: every strategy plan is "
               "built, badge- and ledger-stamped and walked through the plan lifecycle so the "
               "soak rule (!soak) can compare live to backtest -- but nothing posts and no paper "
               "trade opens. live: alerts post and paper trades open; VALIDATED plans book to the "
               "main ledger, WEAK plans to the separate weak ledger (never summed). Flip a "
               "strategy to live only when !soak reports all three clauses PASS."),
    Field("STRATEGY_ALERTS_LIVE_STRATEGIES", "STRATEGY_ALERTS_LIVE_STRATEGIES",
          "Universe & Scanning", "Strategies allowed to go live",
          type="text", default="",
          help="v93. Comma-separated exact strategy names (e.g. 'MACD,Volume Profile'). While "
               "STRATEGY_ALERTS_MODE=live, only these strategies post alerts and open paper "
               "trades; every other strategy stays in shadow. Empty = all strategies. Lets the "
               "soak rule be applied one strategy at a time."),
    Field("LEVEL_LIFECYCLE_STOPS_ENABLED", "LEVEL_LIFECYCLE_STOPS_ENABLED", "Universe & Scanning",
          "Anchor stops behind tested levels",
          type="checkbox", default="true",
          help="Moves a stop out beyond a support/resistance level that price has actually "
               "tested and held, instead of leaving it at the ATR default inside that noise "
               "(swingbot/core/market/levels_lifecycle.py). Only ever widens, never tightens, is "
               "capped by the plan's stop ceiling (the 2% hard cap, or the horizon's max_risk_pct "
               "for STRUCTURAL_STOP_SCOPE pairs), and re-selects the target against the new "
               "risk from the same candidate levels the plan was built from -- rolling the "
               "widening back entirely if nothing still clears the min reward:risk ratio at the "
               "new stop. Costs a level build per entry bar in backtests. "
               "DEFAULT-ON since 2026-08-08 -- and the evidence behind that is deliberately "
               "modest: it PASSED the TRAIN fold gate (pooled +0.0056R, carried by the 2022 "
               "bear fold) and then cleared every clause of its one VALIDATION shot, but at "
               "+0.0037R -- below the strength threshold fixed in advance, i.e. NO MEASURABLE "
               "out-of-sample effect. It is on because it degrades nothing (0 standing-gate "
               "flips across 11 strategies, trade count -0.5%) and the mechanism is sound, "
               "NOT because an edge was measured. Its validation budget is spent; see "
               "docs/superpowers/results/2026-08-08-level-lifecycle-stops-validation.md."),
    Field("AVWAP_LEVELS_ENABLED", "AVWAP_LEVELS_ENABLED", "Universe & Scanning",
          "Anchored VWAP level source enabled",
          type="checkbox", default="true",
          help="Adds anchored-VWAP levels (swing-pivot, highest-volume and 52-week-extreme "
               "anchors, swingbot/core/edge/factors.py:avwap_anchors) to the candidate level "
               "map as a 12th price-producing strategy family. Unlike a pure annotation this "
               "SHIFTS every confluence count -- a scenario can gain a confirming family and "
               "clear MIN_CONFLUENCE it would previously have failed. "
               "DEFAULT-ON since 2026-08-20 (plan v35), and the evidence is deliberately "
               "stated as NON-INFERIORITY, not edge: its pre-registered one-shot VALIDATION "
               "(2024-2025) moved pooled win rate 48.80% -> 48.72% (-0.084pp), expectancy "
               "-0.00037R and trade count -1, with WILDLY OVERLAPPING Wilson intervals. It is "
               "on because it degrades nothing and the mechanism is sound, NOT because an edge "
               "was measured. "
               "THIS IS THE SECOND SHOT AND THE BUDGET IS SPENT. The first, Task E33's "
               "walk-forward folds on 2026-07-26, FAILED it (pooled -0.0001R, improving 0 of 3 "
               "folds) -- see docs/superpowers/results/2026-07-26-edge-folds.md. That result "
               "was not overturned; it was re-asked. E33 gated on IMPROVEMENT, v35 pre-registered "
               "a NON-DEGRADATION rule, and both runs agree AVWAP moves almost nothing. v35 "
               "earned a fresh shot only because the component itself changed: 52-week extreme "
               "anchors did not exist at E33, when all anchors collapsed into one price cluster. "
               "Do NOT re-run this question -- reopening it needs a new mechanism, not another "
               "grid. E40's shadow forward-gate never produced an AVWAP verdict and is not "
               "pending on one. "
               "Caveat on record: AVWAP lands within 5% of 48.5% of all candidate targets, so "
               "it is a weak discriminator feeding MIN_CONFLUENCE and the confidence score; the "
               "per-anchor labels DO fold to one 'AVWAP' family (verified on 264,595 real "
               "targets, zero inflation). Full record: "
               "docs/superpowers/plans/implemented/v35-avwap-preregistration.md."),
    Field("FVG_LEVELS_MODE", "FVG_LEVELS_MODE", "Universe & Scanning",
          "Fair value gap level source mode",
          type="select", default="all", options=["all", "displacement", "off"],
          help="Which unfilled 3-candle fair value gaps (swingbot/core/market/fvg.py) reach the "
               "candidate level map -- and with it both the FVG confluence vote and the candidate "
               "entry/stop/target prices. all (default): every unfilled gap, unchanged from before "
               "v128. displacement: only gaps whose middle candle's body is at least "
               "FVG_DISPLACEMENT_ATR_K x ATR14 and closes in the gap-side third of its range. "
               "off: no FVG candidates. Charts draw every unfilled gap whatever this says. "
               "The default moves only if the v128 pre-registered one-shot VALIDATION passes both "
               "the v72 and v92 gates (docs/superpowers/results/2026-10-02-v128-fvg-preregistration.md). "
               "An unknown value falls back to all, never to off."),
    Field("FVG_DISPLACEMENT_ATR_K", "FVG_DISPLACEMENT_ATR_K", "Universe & Scanning",
          "FVG displacement body (x ATR14)",
          type="float", default="1.5", min=0.1, max=5.0, step=0.25,
          help="Read only when FVG_LEVELS_MODE=displacement: the middle candle's |close - open| must "
               "be at least this many ATR14. v128's grid is frozen at {1.0, 1.5, 2.0}. Must be a "
               "finite number > 0; anything else falls back to 1.5."),
    Field("PYRAMIDING_ENABLED", "PYRAMIDING_ENABLED", "Universe & Scanning",
          "Pyramid-add suggestions enabled",
          type="checkbox", default="false",
          help="Once per plan, at PARTIAL and +1R, posts a SUGGESTION to add size with the "
               "add's stop at the original entry (swingbot/core/planning/plan_manager.py:maybe_pyramid). "
               "Never sizes money and never moves a stop. The add fraction is DERIVED from the "
               "plan's own banked TP1 (tp1_fraction x TP1 distance / 1R, capped at 0.50) so a "
               "clean stop-out always nets at or above breakeven -- a fixed half-size add would "
               "not, at this project's R:R. A gap beyond the original stop remains unbounded, "
               "as for any stop. Off until the fold harness judges it."),
    Field("VOLUME_PROFILE_NODES_ENABLED", "VOLUME_PROFILE_NODES_ENABLED", "Universe & Scanning",
          "Volume-profile HVN/LVN levels enabled",
          type="checkbox", default="false",
          help="Adds every high- and low-volume node of the 180-day volume-at-price histogram "
               "(swingbot/core/market/levels.py:volume_profile_nodes) to the candidate level map, on "
               "top of the single highest-volume node already used. They register under the "
               "existing Volume Profile strategy family, so confluence COUNTS don't inflate -- "
               "but the extra candidates do move clustered level prices. Off until the E33 "
               "walk-forward folds judge it."),
    Field("DECISION_CHART_ENABLED", "DECISION_CHART_ENABLED", "Universe & Scanning",
          "One-pager decision chart on alerts",
          type="checkbox", default="false",
          help="Replaces the legacy per-alert trade chart with the composed decision one-pager "
               "(swingbot/core/charts/decision_chart.py:render_decision_chart -- main panel, "
               "weekly/RS/sizing/quality side panels) built by build_decision_context. Every "
               "context piece degrades to an absent key on its own failure, never the alert -- "
               "off leaves the legacy chart path byte-for-byte unchanged."),
    Field("MAX_ALERTS_PER_SCAN", "MAX_ALERTS_PER_SCAN", "Universe & Scanning",
          "Max full alerts posted per scan",
          type="number", default="10", min=1, max=50, step=1,
          help="Alert-flood control for large universes: the best MAX_ALERTS_PER_SCAN alerts "
               "(by follow score, commands/scanning.py:_ordered_alerts' existing ranking) post "
               "in full; the rest collapse into one digest line on the last alert instead of "
               "flooding the channel."),
    Field("DATA_DRIVEN_STOPS_ENABLED", "DATA_DRIVEN_STOPS_ENABLED", "Universe & Scanning",
          "MAE-informed stop sizing enabled",
          type="checkbox", default="false",
          help="Scales the ATR-multiple stop distance by the P90 maximum adverse excursion of "
               "that strategy's own journaled WINNERS (swingbot/core/edge/stops.py:"
               "mae_informed_stop_mult, clamped to 0.8-1.3x). Needs 40+ journaled winners for "
               "the strategy or it does nothing. Structure-derived stops (Fibonacci, Elliott "
               "Wave, Support/Resistance) are never scaled. R:R is preserved -- the same "
               "distance feeds stop and target. Off until the E33 walk-forward folds judge it."),
    Field("ADAPTIVE_RUNNER_TRAIL_ENABLED", "ADAPTIVE_RUNNER_TRAIL_ENABLED",
          "Exit quality", "Tighten the runner trail once R clears a threshold",
          type="checkbox", default="false",
          help="Once the runner leg's own extreme-close-since-TP1 has banked "
               "TIGHTEN_TRIGGER_R since entry, the chandelier trail multiplier "
               "switches from the strategy's base value to TIGHTEN_ATR_MULT "
               "(never looser). Cannot move win rate -- TP1 already decided "
               "win/loss before the runner leg starts (v92 Hypothesis 1). Off "
               "until its TRAIN/VALIDATION shots judge it. CLOSED on TRAIN, no "
               "lift (docs/superpowers/results/2026-09-16-v92-adaptive-trail-"
               "train.md) -- stays default false. Wired into the backtest walk "
               "only (exit_sim.py's _effective_trail_mult); plan_manager.py's "
               "live poll path still calls chandelier_stop with the plan's raw "
               "trail_atr_mult, so flipping this true would diverge live from "
               "backtest -- do not flip it without wiring the live path too."),
    Field("TIGHTEN_TRIGGER_R", "TIGHTEN_TRIGGER_R", "Exit quality",
          "Runner R that triggers a tighter trail",
          type="float", default="2.0", min=0.5, max=5.0, step=0.25,
          help="One of v92 Hypothesis 1's two TRAIN grid dimensions."),
    Field("TIGHTEN_ATR_MULT", "TIGHTEN_ATR_MULT", "Exit quality",
          "Tightened chandelier ATR multiplier",
          type="float", default="1.75", min=0.5, max=2.5, step=0.25,
          help="Applied once TIGHTEN_TRIGGER_R clears; always <= the base "
               "trail_atr_mult by construction (min() in exit_sim.py). The "
               "other of v92 Hypothesis 1's two TRAIN grid dimensions."),
    Field("RUNNER_GIVEBACK_ENABLED", "RUNNER_GIVEBACK_ENABLED", "Exit quality",
          "Close the runner on a give-back from its best price",
          type="checkbox", default="true",
          help="v176: after TP1, the runner's stop is also held at "
               "RUNNER_GIVEBACK_PCT percent back from its best price since TP1 "
               "(long: best x (1 - p), short: best x (1 + p)); the tightest of "
               "the floor, the ATR chandelier and this level wins. Live and "
               "backtest share exit_sim.giveback_stop. Turning it off stops NEW "
               "tightening only -- a stop already tightened is never widened. "
               "On by the partner's decision, not by a backtest "
               "(docs/superpowers/specs/2026-10-19-v176-runner-giveback-exit-design.md)."),
    Field("RUNNER_GIVEBACK_PCT", "RUNNER_GIVEBACK_PCT", "Exit quality",
          "Runner give-back (% of the best price since TP1)",
          type="float", default="5.0", min=0.5, max=49.0, step=0.5,
          help="Percent of the runner's best price since TP1 it may give back "
               "before the give-back stop closes it. Read through a clamp to "
               "0.5-49 at every tick (exit_sim.runner_giveback_pct). Changing "
               "it is the partner's call; a re-tuned value is a new "
               "pre-registration, not a tweak."),
    Field("STALL_EXIT_ENABLED", "STALL_EXIT_ENABLED", "Exit quality",
          "Close stalled pre-TP1 positions early",
          type="checkbox", default="false",
          help="If a plan is still open past its strategy's "
               "optimal_time_stop_days (edge/stops.py, needs 40+ journaled "
               "winners for that strategy) and has not yet reached +0.5R, "
               "closes it at market instead of continuing to hold. Pre-TP1 "
               "only -- v92 Hypothesis 2, independent of the older, closed "
               "DATA_DRIVEN_STOPS_ENABLED flag (see the spec's provenance "
               "note). Off until its own TRAIN/VALIDATION shots judge it."),
    Field("ACCEPTANCE_EXIT_ENABLED", "ACCEPTANCE_EXIT_ENABLED", "Exit quality",
          "Exit level trades on a daily close beyond the level (v129)",
          type="checkbox", default="false",
          help="Judges a confluence / Break & Retest trade by acceptance -- a "
               "daily CLOSE beyond its level -- instead of an intrabar touch. "
               "Off until its one VALIDATION shot per arm passes. NOTE: live "
               "position management (plan_manager) does not read the close "
               "exit yet; do not flip without wiring it (v129 plan, V129-16). "
               "CLOSED, no lift: v129 arm Z NO_ELIGIBLE_CELL at Stage 1, arm B "
               "UNDERPOWERED at Stage 0, VALIDATION unspent; see "
               "backtest-methodology.md."),
    Field("ACCEPTANCE_EXIT_ARMS", "ACCEPTANCE_EXIT_ARMS", "Exit quality",
          "Acceptance-exit arms in force",
          type="text", default="Z,B",
          help="Comma list of Z (confluence: disaster stop + close exit) and B "
               "(Break & Retest: close exit only). Read only when "
               "ACCEPTANCE_EXIT_ENABLED is on; unknown letters are ignored."),
    Field("ACCEPTANCE_DISASTER_ATR_M", "ACCEPTANCE_DISASTER_ATR_M", "Exit quality",
          "Arm Z disaster stop (ATR beyond the level)",
          type="float", default="1.0", min=0.25, max=3.0, step=0.25,
          help="Interim value; replaced by the Stage 3-selected cell. Never "
               "read while ACCEPTANCE_EXIT_ENABLED is off."),
    Field("ACCEPTANCE_CLOSE_BUFFER_ATR", "ACCEPTANCE_CLOSE_BUFFER_ATR", "Exit quality",
          "Close-exit buffer (ATR beyond the level)",
          type="float", default="0.0", min=0.0, max=1.0, step=0.05,
          help="A close beyond level -/+ this many ATR14 ends the trade. "
               "Interim value; replaced by the Stage 3-selected cell. Never "
               "read while ACCEPTANCE_EXIT_ENABLED is off."),
    Field("RUNNER_STRUCTURE_EXIT", "RUNNER_STRUCTURE_EXIT", "Exit quality",
          "Structure-aware runner exit (v123)",
          type="select", default="off",
          options=[("off", "Off -- chandelier trail, runner floor, TP2, timeout only"),
                   ("hl_trail", "Higher-low trail -- stop follows the last confirmed post-entry swing low"),
                   ("progress_stall", "Progress stall -- exit next open on a failed higher high, contracting range and cooling volume")],
          help="v123. Post-TP1 runner only; cannot move win rate. Evaluated on completed "
               "daily bars (exit_sim.runner_structure_step, shared with plan_manager). "
               "Closed: hl_trail at Stage 0 (MDE-refused), progress_stall at Stage -1 "
               "(zero-diff) -- see docs/claude/backtest-methodology.md closed row (v123). Keep off."),
    Field("RUNNER_HL_TRAIL_ATR_BUFFER", "RUNNER_HL_TRAIL_ATR_BUFFER", "Exit quality",
          "Higher-low trail ATR buffer (b)",
          type="float", default="0.0", min=0.0, max=1.0, step=0.25,
          help="v123 hl_trail: stop = last confirmed swing low - b x ATR(14). Grid {0, 0.25, 0.5}. "
               "Closed at Stage 0 -- see the v123 closed row in docs/claude/backtest-methodology.md."),
    Field("RUNNER_STALL_RANGE_MAX", "RUNNER_STALL_RANGE_MAX", "Exit quality",
          "Progress-stall range ratio ceiling (c)",
          type="float", default="1.0", min=0.5, max=1.5, step=0.05,
          help="v123 progress_stall: fires only when mean TR(10)/mean TR(50) <= c. Grid {0.70, 0.85, 1.00}. "
               "Closed at Stage -1 -- see the v123 closed row in docs/claude/backtest-methodology.md."),

    # --- Chart patterns ---
    Field("DEAD_CAT_BOUNCE_VETO", "DEAD_CAT_BOUNCE_VETO", "Chart patterns",
          "Veto bullish setups in a dead cat bounce",
          type="checkbox", default="false",
          help="Blocks a bullish confluence scenario when price sits in a weak "
               "bounce after a hard decline. Ships OFF: it is a pre-registered "
               "measurement (v68), not a demonstrated edge, and flips on only "
               "if its one VALIDATION shot passes."),
    Field("DCB_DECLINE_PCT", "DCB_DECLINE_PCT", "Chart patterns", "Minimum decline (%)",
          type="float", default="20", min=5, max=60, step=1,
          help="How far price must have fallen from its recent peak for the "
               "drop to count. One of three grid dimensions in v68's TRAIN "
               "run; the other four parameters are fixed in code on purpose."),
    Field("DCB_GAP_REQUIRED", "DCB_GAP_REQUIRED", "Chart patterns", "Require a breakaway gap",
          type="checkbox", default="false",
          help="When on, the decline must include a bar that opened at least "
               "5% below the prior close. More faithful to the classic "
               "pattern, and a much narrower filter."),
    Field("DCB_VOLUME_RATIO", "DCB_VOLUME_RATIO", "Chart patterns",
          "Maximum bounce/decline volume ratio",
          type="float", default="0", min=0, max=3, step=0.1,
          help="When above 0, the bounce must be quieter than the decline by "
               "this ratio -- a conviction test. 0 turns the arm off."),
    # --- Market Shock (v209) ---
    Field("MARKET_SHOCK_MODE", "MARKET_SHOCK_MODE", "Market Shock",
          "Market-shock detector (v209)",
          type="select", default="shadow",
          options=[("off", "Off -- no reading, no state, no notice, no shock_state stamp"),
                   ("shadow", "Shadow -- measure, record, notify; change no trade"),
                   ("live", "Live -- identical to shadow until a screened follow-on spec")],
          help="v209. Each scheduled scan pass in US regular hours takes one reading of the "
               "watchlist (share of names down >= SHOCK_ATR_K ATR from the prior close, sectors "
               "down, the speed of that drop, SPY/QQQ ATR moves, VIX) and steps a NORMAL -> "
               "SHOCK -> RECOVERY -> NORMAL state machine. shadow: readings and state are "
               "stored, every new plan's entry_context gains shock_state, and a notice goes to "
               "the ops channel on each transition -- no long is blocked, no short issued, no "
               "stop moved. live: in v209 exactly the same as shadow. off: a byte-identical "
               "kill switch. An unknown value falls back to off."),
    Field("SHOCK_ATR_K", "SHOCK_ATR_K", "Market Shock", "Down-move size, in ATR14",
          type="float", default="1.0", min=0.25, max=5.0, step=0.25,
          help="v209. A name counts as 'down' when (last - prior close) / ATR14 <= -this."),
    Field("SHOCK_BREADTH_ENTER", "SHOCK_BREADTH_ENTER", "Market Shock",
          "Breadth to enter SHOCK (with weighted depth)",
          type="float", default="0.40", min=0.05, max=1.0, step=0.05,
          help="v209 A1. NORMAL -> SHOCK when this share of watchlist equities is down and at "
               "least SHOCK_DEPTH_FRAC of the sectored names sit in down sectors, on two "
               "consecutive readings."),
    Field("SHOCK_DEPTH_FRAC", "SHOCK_DEPTH_FRAC", "Market Shock",
          "Share of sectored names in down sectors",
          type="float", default="0.50", min=0.05, max=1.0, step=0.05,
          help="v209 A1. Names in sectors with >= 2 contributing members whose median move is "
               "down, over all names in such sectors. Frozen at 0.50 by the A1 pre-registration."),
    Field("SHOCK_BREADTH_MAJORITY", "SHOCK_BREADTH_MAJORITY", "Market Shock",
          "Breadth to enter SHOCK on its own",
          type="float", default="0.50", min=0.05, max=1.0, step=0.05,
          help="v209 A1. NORMAL -> SHOCK when this share of watchlist equities is down on two "
               "consecutive readings, with no depth or speed needed. Frozen at 0.50 by A1."),
    Field("SHOCK_BREADTH_FAST", "SHOCK_BREADTH_FAST", "Market Shock",
          "Breadth to enter SHOCK (fast path)",
          type="float", default="0.25", min=0.05, max=1.0, step=0.05,
          help="v209. NORMAL -> SHOCK when this share is down and breadth rose by at least "
               "SHOCK_SPEED_ENTER since the previous reading of the same session."),
    Field("SHOCK_SPEED_ENTER", "SHOCK_SPEED_ENTER", "Market Shock",
          "Breadth speed for the fast path, per reading",
          type="float", default="0.10", min=0.01, max=1.0, step=0.01,
          help="v209. Rise in breadth since the previous same-session reading."),
    Field("SHOCK_VIX_SPIKE_PCT", "SHOCK_VIX_SPIKE_PCT", "Market Shock",
          "VIX day change that eases entry (%)",
          type="float", default="15.0", min=0, max=200, step=1,
          help="v209. A ^VIX day change at or above this lowers every entry breadth bar by "
               "SHOCK_VIX_RELIEF. VIX never triggers SHOCK on its own."),
    Field("SHOCK_VIX_RELIEF", "SHOCK_VIX_RELIEF", "Market Shock",
          "Breadth relief on a VIX spike",
          type="float", default="0.05", min=0, max=0.5, step=0.01,
          help="v209. Subtracted from SHOCK_BREADTH_ENTER, SHOCK_BREADTH_MAJORITY and SHOCK_BREADTH_FAST on a VIX spike (never from SHOCK_DEPTH_FRAC)."),
    Field("SHOCK_BREADTH_REENTER", "SHOCK_BREADTH_REENTER", "Market Shock",
          "Breadth to re-enter SHOCK from RECOVERY",
          type="float", default="0.30", min=0.05, max=1.0, step=0.05,
          help="v209. RECOVERY -> SHOCK (second leg) on one reading at or above this with "
               "breadth rising since the previous reading, or on a new SPY session low."),
    Field("SHOCK_BREADTH_EXIT", "SHOCK_BREADTH_EXIT", "Market Shock",
          "Breadth at or below which SHOCK can end",
          type="float", default="0.20", min=0, max=1.0, step=0.05,
          help="v209. One of the SHOCK -> RECOVERY clauses (with dwell, VIX and SPY retrace)."),
    Field("RECOVERY_VIX_OFF_HIGH_PCT", "RECOVERY_VIX_OFF_HIGH_PCT", "Market Shock",
          "VIX off its session high for RECOVERY (%)",
          type="float", default="5.0", min=0, max=100, step=0.5,
          help="v209. The VIX clause holds when VIX is this far below its session high, or "
               "below its prior close. A missing VIX leaves the clause unmet."),
    Field("RECOVERY_SPY_RETRACE", "RECOVERY_SPY_RETRACE", "Market Shock",
          "Share of SPY's session drop regained",
          type="float", default="0.5", min=0, max=1.0, step=0.05,
          help="v209. SPY must regain this share of its drop from the prior close to the "
               "session low."),
    Field("SHOCK_MIN_DWELL_MIN", "SHOCK_MIN_DWELL_MIN", "Market Shock",
          "Minimum minutes in SHOCK; notice rate limit",
          type="number", default="45", min=0, max=600, step=5,
          help="v209. SHOCK cannot end sooner; also at most one notice per this many minutes, "
               "except a transition into SHOCK, which is always sent."),
    Field("RECOVERY_MIN_DWELL_MIN", "RECOVERY_MIN_DWELL_MIN", "Market Shock",
          "Minutes RECOVERY must hold before NORMAL",
          type="number", default="30", min=0, max=600, step=5,
          help="v209. The RECOVERY conditions must hold on every reading for this long."),
    Field("SHOCK_MIN_NAMES", "SHOCK_MIN_NAMES", "Market Shock",
          "Minimum contributing names per reading",
          type="number", default="20", min=1, max=1000, step=1,
          help="v209. Below this a reading is 'insufficient' and the state holds."),
    Field("SHOCK_VIX_MAX_AGE_S", "SHOCK_VIX_MAX_AGE_S", "Market Shock",
          "Oldest usable ^VIX tape row (seconds)",
          type="number", default="600", min=30, max=86400, step=30,
          help="v209. An older or missing ^VIX row leaves every VIX field empty."),
    Field("SHOCK_OPEN_SETTLE_MIN", "SHOCK_OPEN_SETTLE_MIN", "Market Shock",
          "Minutes after the US open before entry counts",
          type="number", default="15", min=0, max=120, step=1,
          help="v209. Readings earlier than this never count toward entering or re-entering "
               "SHOCK."),
    Field("SHOCK_QUOTE_MAX_AGE_S", "SHOCK_QUOTE_MAX_AGE_S", "Market Shock",
          "Oldest usable live quote (seconds)",
          type="number", default="300", min=10, max=3600, step=10,
          help="v209. When the pass's live quotes are older than this, no name contributes."),
    Field("SHOCK_READINGS_KEEP_DAYS", "SHOCK_READINGS_KEEP_DAYS", "Market Shock",
          "Days of readings to keep",
          type="number", default="180", min=1, max=3650, step=1,
          help="v209. The nightly recap prunes market_shock_readings older than this."),
    # --- Bear Regime (v239) ---
    Field("BEAR_REGIME_MODE", "BEAR_REGIME_MODE", "Bear Regime",
          "Bear-regime engine (v239)",
          type="select", default="shadow",
          options=[("off", "Off -- no fetch, no row, no stamp, no alert line, no notice, no banner"),
                   ("shadow", "Shadow -- label, record, show, notify; change no trade"),
                   ("live", "Live -- identical to shadow until a screened follow-on spec")],
          help="v239. Once per NYSE session the first scan pass labels the coming session from "
               "completed daily SPY and ^VIX bars: BEAR, CORRECTION, NORMAL or UNKNOWN, plus a "
               "VIX stress flag and a pullback trigger. shadow: one row per session in "
               "market_regime_days, every new plan's entry_context gains bear_regime and "
               "regime_action (what the engine would do), every alert carries a Trend line, a "
               "confirmed change posts one ops notice and the site shows a Trend banner -- no "
               "long is blocked, no short issued, no plan cancelled. live: in v239 identical to "
               "shadow. off: a byte-identical kill switch. An unknown value falls back to off."),

    # --- Alert Dispatcher (v276) ---
    Field("ALERT_DELIVERY", "ALERT_DELIVERY", "Alert Dispatcher", "Alert delivery mode",
          type="select", default="python",
          options=[("python", "Python -- the bot posts, no Kafka traffic"),
                   ("shadow", "Shadow -- the bot posts; Java re-posts a copy to the shadow channel"),
                   ("java", "Java -- the bot hands every row to the dispatcher")],
          help="v276. Who posts notify_queue rows to Discord. shadow and java need "
               "ALERT_SIGNING_SECRET; without it the value is refused and treated as python "
               "(logged at ERROR)."),
    Field("ALERT_HANDOFF_DEADLINE_S", "ALERT_HANDOFF_DEADLINE_S", "Alert Dispatcher",
          "Handoff deadline (seconds)", type="number", default="20", min=5, max=120, step=1,
          help="v276. How long the bot waits for the dispatcher to claim a handed-off row "
               "before it posts the row itself."),
    Field("ALERT_HELD_MAX_S", "ALERT_HELD_MAX_S", "Alert Dispatcher",
          "Maximum hold (seconds)", type="number", default="300", min=60, max=3600, step=1,
          help="v276. The longest a handed-off row waits for a stalled result consumer before "
               "the bot re-checks the plan and posts it itself (a trade alert gets a 'Delayed "
               "N min' banner). Also the longest a row waits behind an earlier undelivered row "
               "of its plan before the bot posts it itself (no banner)."),
    Field("ALERT_SHADOW_CHANNEL_ID", "ALERT_SHADOW_CHANNEL_ID", "Alert Dispatcher",
          "Shadow channel ID", type="text", default="",
          help="v276. The Discord channel the dispatcher posts its shadow copies to."),
    Field("KAFKA_BOOTSTRAP", "KAFKA_BOOTSTRAP", "Alert Dispatcher",
          "Kafka bootstrap servers", type="text", default="kafka:9092",
          help="v276. The broker the bot publishes alerts.v1 and plan-events.v1 to."),
    Field("PLAN_EVENTS_PUBLISH", "PLAN_EVENTS_PUBLISH", "Alert Dispatcher",
          "Publish plan events", type="select", default="off", options=["off", "on"],
          help="v276. on publishes plan-events.v1 in every delivery mode. Needs "
               "PLAN_EVENTS_SINCE as an ISO-8601 UTC timestamp with an offset; without it the "
               "value is refused and treated as off."),
    Field("PLAN_EVENTS_SINCE", "PLAN_EVENTS_SINCE", "Alert Dispatcher",
          "Publish plan events since", type="text", default="",
          help="v276. Plan events are published only for rows queued at or after this "
               "ISO-8601 timestamp with an offset."),
    Field("ALERT_SIGNING_SECRET", "ALERT_SIGNING_SECRET", "Alert Dispatcher",
          "Envelope signing secret", type="password", sensitive=True, default="",
          help="v276. HMAC master secret for alerts.v1 envelopes, shared with the dispatcher."),
    Field("ALERT_SIGNING_SECRET_PREVIOUS", "ALERT_SIGNING_SECRET_PREVIOUS", "Alert Dispatcher",
          "Previous signing secret", type="password", sensitive=True, default="",
          help="v276. The old secret during a rotation, still accepted by the dispatcher; "
               "clear it after one deploy."),
    Field("ALERT_SHADOW_DISCORD_TOKEN", "ALERT_SHADOW_DISCORD_TOKEN", "Alert Dispatcher",
          "Shadow bot token", type="password", sensitive=True, hot_reloadable=False, default="",
          help="v276. Token of the separate Discord application for shadow posts. Read by the "
               "alert-dispatcher container at start; a change needs "
               "`docker compose up -d alert-dispatcher` (SIGHUP does not reach it)."),
    Field("KAFKA_TEST_BOOTSTRAP", "KAFKA_TEST_BOOTSTRAP", "Alert Dispatcher",
          "Test broker", type="text", default="",
          help="v276. Tests only: the broker the @pytest.mark.kafka tests use (localhost:29092 "
               "with the documented override). Empty skips them."),

    # --- Database ---
    Field("DATABASE_URL", "DATABASE_URL", "Database", "Postgres connection URL",
          type="password", sensitive=True, hot_reloadable=False,
          default="postgresql+psycopg://swingbot:swingbot@db:5432/swingbot",
          help="SQLAlchemy URL for Postgres. It must use the "
               "postgresql+psycopg:// driver prefix; changing it requires a "
               "container restart because the connection pool is process-local."),
    Field("POSTGRES_PASSWORD", "POSTGRES_PASSWORD", "Database", "Postgres password",
          type="password", sensitive=True, hot_reloadable=False,
          help="Consumed only when the Postgres container first initializes. "
               "It must match DATABASE_URL; changing it later requires ALTER ROLE "
               "or a controlled database rebuild."),
]

_SEARCH_CLASSES = {
    "searchable": {
        "MIN_REWARD_PCT", "MIN_STOP_DISTANCE_PCT", "MAX_STOP_LOSS_PCT",
        "CONFLUENCE_DEVIATION_PCT", "MIN_TARGET_CONFLUENCE_COUNT",
        "MIN_ALERT_CONFIDENCE_LEVEL", "UNIFIED_CONFIDENCE",
        "DEDUP_TOLERANCE_PCT", "RS_GATE", "RS_LEADER_PERCENTILE",
        "RS_LAGGARD_PERCENTILE", "OPEX_CAUTION_ENABLED",
        "OPEX_MONTHLY_CONFIDENCE_BUMP", "OPEX_MONTHLY_CONFLUENCE_BUMP",
        "OPEX_WEEKLY_CONFLUENCE_BUMP", "OPEX_STOP_WIDEN_PCT",
        "OPEX_SIZE_REDUCTION_PCT", "HTF_CONFLUENCE_ENABLED",
        "MTF_ADJACENT_GATE", "PLAN_ENGINE_V2", "SCALE_OUT_ENABLED",
        "UNIVERSE_MIN_DOLLAR_VOL", "UNIVERSE_MIN_PRICE",
        "REGIME_GATES_ENABLED",
        "LEVEL_LIFECYCLE_STOPS_ENABLED", "AVWAP_LEVELS_ENABLED",
        "PYRAMIDING_ENABLED", "VOLUME_PROFILE_NODES_ENABLED",
        "MAX_ALERTS_PER_SCAN", "DATA_DRIVEN_STOPS_ENABLED",
        "ADAPTIVE_RUNNER_TRAIL_ENABLED", "TIGHTEN_TRIGGER_R", "TIGHTEN_ATR_MULT",
        "STALL_EXIT_ENABLED",
        "RUNNER_STRUCTURE_EXIT", "RUNNER_HL_TRAIL_ATR_BUFFER", "RUNNER_STALL_RANGE_MAX",
        "DEAD_CAT_BOUNCE_VETO", "DCB_DECLINE_PCT", "DCB_GAP_REQUIRED",
        "DCB_VOLUME_RATIO", "RSI_DIV_MIN_CONSECUTIVE_TURN",
        "MA_RIBBON_CONFIRM_BARS", "SR_MIN_LEVEL_TOUCHES",
        "FIB_TARGET_1_0_EXTENSION", "PULLBACK_DRYUP_SCOPE", "PULLBACK_DRYUP_MAX_RATIO",
        "HEADROOM_SCOPE", "HEADROOM_MIN_R",
        "MARKET_ENTRY_NEXT_OPEN", "GAP_RECLAIM_ATR",
        "SHORT_UNIVERSE_RESEARCH_MODE",
        "COMPRESSION_SHORT_RESEARCH_MODE",
        "TURTLE_SOUP_RESEARCH_MODE",
        "FVG_LEVELS_MODE", "FVG_DISPLACEMENT_ATR_K",
        "CONFLUENCE_STRUCTURAL_STOP_PCT", "CONFLUENCE_STOP_DROP_PCT",
        "CONFLUENCE_ATR_STOP_FLOOR", "CONFLUENCE_ATR_TARGET_MODE",
        "CONFLUENCE_LIMIT_ENTRY_F",
    },
    "frozen": {"MIN_RISK_REWARD_RATIO", "MAX_RISK_REWARD_RATIO", "EARNINGS_BLACKOUT_SESSIONS"},
    "live_only": {
        "SESSION_START_HOUR", "SESSION_END_HOUR", "SCAN_INTERVAL_MINUTES",
        "NEXT_SESSION_SCAN_ENABLED", "NEXT_SESSION_SCAN_TIME",
        "SIGNAL_CONFIRMATION_SCANS", "NEAR_CLOSE_ALERTS_ENABLED",
        "NEAR_CLOSE_THRESHOLD_PCT", "REVERSAL_ENABLED", "REVERSAL_MIN_HOLD_HOURS",
        "REVERSAL_COOLDOWN_HOURS", "REVERSAL_MIN_CONF_MARGIN",
        "REVERSAL_MAX_PER_DAY", "NEAR_TP_TIMEOUT_ENABLED",
        "NEAR_TP_TIMEOUT_THRESHOLD_PCT", "NEAR_TP_TIMEOUT_MINUTES",
        "NEAR_TP_STALL_CHECK_MINUTES", "NEAR_TP_STALL_MAX_FLUCTUATION_PCT",
        "OPEX_NEAR_CLOSE_SUPPRESS_MINUTES", "INTRADAY_MANAGER_V2",
        "INTRADAY_RTH_ONLY", "EXTENDED_HOURS_EXIT_CHECK",
        "QUIET_HOURS_START_BERLIN", "QUIET_HOURS_END_BERLIN",
        "EXTENDED_HOURS_DEBOUNCE_TICKS",
        "SHORT_UNIVERSE_MAX_SYMBOLS", "SHORT_UNIVERSE_FETCH_BUDGET_SECONDS",
        "ALERT_SYMBOL_COOLDOWN_HOURS",
        "SHORT_GAP_SIZING", "LONG_GAP_SIZING", "SHORT_RISK_NOTICE", "SHORT_SQUEEZE_SI_PCT", "SHORT_SQUEEZE_DTC",
        "EXT_ENTRIES", "EXT_PRINT_BAND_R", "EXT_QUOTE_MAX_AGE_S", "EXT_LOSS_STREAK",
    },
    "never": {"SLIPPAGE_BPS", "COMMISSION_PER_TRADE", "COMMISSION_RISK_BASIS"},
}

for _search_class, _attrs in _SEARCH_CLASSES.items():
    for _field in FIELDS:
        if _field.attr in _attrs:
            _field.search_class = _search_class


def searchable_attrs() -> tuple[str, ...]:
    """Return the decision knobs the v75 search engine may vary."""
    return tuple(field.attr for field in FIELDS if field.search_class == "searchable")

_CASTERS = {
    "number": lambda v: int(v),
    "float": lambda v: float(v),
    "checkbox": lambda v: str(v).lower() == "true",
}


#: v276: who posts notify_queue rows to Discord.
DELIVERY_MODES = ("python", "shadow", "java")

# Lower-cased mode selects; an unknown value falls back to _MODE_FALLBACK's
# entry (default "off") with a warning.
_MODE_VALUES = {
    "CONFLUENCE_ATR_TARGET_MODE": ("rechoose", "keep"),
    "PLAN_ENGINE_V2": ("off", "shadow", "on"),
    "ANALYSIS_CACHE": ("off", "on"),
    "MARKETDATA_LAYER": ("off", "count", "on"),
    "MARKETDATA_ASYNC": ("off", "shadow", "on"),
    "RUNNER_STRUCTURE_EXIT": ("off", "hl_trail", "progress_stall"),
    "STRATEGY_ALERTS_MODE": ("off", "shadow", "live"),
    "PULLBACK_DRYUP_SCOPE": ("off", "strategy", "confluence"),
    "HEADROOM_SCOPE": ("off", "strategy", "confluence"),
    "SHORT_UNIVERSE_RESEARCH_MODE": ("off", "broad", "isolated"),
    "COMPRESSION_SHORT_RESEARCH_MODE": ("off", "broad", "isolated"),
    "TURTLE_SOUP_RESEARCH_MODE": ("off", "structural"),
    "FVG_LEVELS_MODE": ("all", "displacement", "off"),
    "TRAINING_DATA_SOURCE": ("alpaca", "yfinance"),
    "ADMIN_REFRESHER": ("on", "off"),
    "ADMIN_STORE_SNAPSHOT": ("on", "off"),
    "ADMIN_PREBUILT_VIEWS": ("on", "off"),
    "MARKET_SHOCK_MODE": ("off", "shadow", "live"),
    "BEAR_REGIME_MODE": ("off", "shadow", "live"),
    "INTRADAY_TREND_MODE": ("off", "shadow", "on"),
    "ALERT_EARLY_POST": ("off", "on"),
    "ALERT_SIMPLE_FIRST": ("off", "on"),
    "CHART_RENDER_PROCESS": ("off", "on"),
    "STREAM_MONITOR": ("off", "on"),
    "STALE_FRAME_GUARD": ("on", "log", "off"),
    "FRESHNESS_BY_DATE": ("on", "off"),
    "SESSION_MODEL": ("23x5", "rth"),
    "RTH_BAR_SOURCE": ("provider", "rebuild"),
    "EXT_ENTRIES": ("on", "off"),
    "ALERT_DELIVERY": DELIVERY_MODES,
    "PLAN_EVENTS_PUBLISH": ("off", "on"),
}

# v128: "off" is a signal change for FVG_LEVELS_MODE (it removes a level
# source), so a typo must land on the pre-v128 behaviour instead.
_MODE_FALLBACK = {"CONFLUENCE_ATR_TARGET_MODE": "rechoose", "FVG_LEVELS_MODE": "all", "TRAINING_DATA_SOURCE": "alpaca",
                  "ADMIN_STORE_SNAPSHOT": "on", "ADMIN_PREBUILT_VIEWS": "on",
                  "STALE_FRAME_GUARD": "on", "FRESHNESS_BY_DATE": "on",
                  # v266: "off" is not a value of either switch; a typo keeps the default.
                  "SESSION_MODEL": "23x5", "RTH_BAR_SOURCE": "provider",
                  # v267: a typo must keep 23h on, the partner's default.
                  "EXT_ENTRIES": "on",
                  # v276: a typo must keep the bot posting itself.
                  "ALERT_DELIVERY": "python"}

# Floats that must be finite and > 0. Anything else is a parse failure, so
# _apply_env falls back to the field default and knobs.parse_knob refuses the arm.
_POSITIVE_FLOATS = {"FVG_DISPLACEMENT_ATR_K"}

# v263: floats clamped into [lo, hi]; a non-finite value is a parse failure, so
# _apply_env falls back to the field default exactly as for _POSITIVE_FLOATS.
_CLAMPED_FLOATS = {"HEAT_EARLY_RESERVE_PCT": (0.0, 90.0)}


def _cast_mode(f: Field, raw: str) -> str:
    v = str(raw).lower()
    if v in _MODE_VALUES[f.attr]:
        return v
    fallback = _MODE_FALLBACK.get(f.attr, "off")
    log.warning("invalid %s=%r, falling back to %r", f.attr, raw, fallback)
    return fallback


def _cast_positive_float(raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"must be a finite number > 0, got {raw!r}")
    return value


def _cast_clamped_float(attr: str, raw: str) -> float:
    value = float(raw)
    if not math.isfinite(value):
        raise ValueError(f"must be a finite number, got {raw!r}")
    lo, hi = _CLAMPED_FLOATS[attr]
    return min(max(value, lo), hi)


def _cast(f: Field, raw: str):
    # A couple of "select" fields need a specific underlying type rather
    # than the raw string the <select> posts back -- handled by attr name
    # so it doesn't matter whether the field is rendered as select/text/etc.
    if f.attr == "LOG_LEVEL":
        return raw.upper()
    if f.attr in ("MIN_ALERT_CONFIDENCE_LEVEL", "SECONDARY_ALERT_MIN_CONFIDENCE"):
        return int(raw)
    if f.attr in _MODE_VALUES:
        return _cast_mode(f, raw)
    if f.attr in _POSITIVE_FLOATS:
        return _cast_positive_float(raw)
    if f.attr in _CLAMPED_FLOATS:
        return _cast_clamped_float(f.attr, raw)
    caster = _CASTERS.get(f.type)
    return caster(raw) if caster else raw


def enforce_atr_band_coupling() -> bool:
    """Require both gap-sizing switches for a live v191 ATR stop floor.

    Import and reload call this through _apply_env; replay's apply_knobs
    bypasses it so measurement remains uncoupled. Return whether the floor
    was zeroed, logging a broken live combination at ERROR.
    """
    g = globals()
    floor = g.get("CONFLUENCE_ATR_STOP_FLOOR", 0.0)
    long_on = g.get("LONG_GAP_SIZING", False)
    short_on = g.get("SHORT_GAP_SIZING", False)
    if floor <= 0 or (long_on and short_on):
        return False
    log.error("CONFLUENCE_ATR_STOP_FLOOR=%s needs LONG_GAP_SIZING and SHORT_GAP_SIZING "
              "both on (LONG_GAP_SIZING=%s, SHORT_GAP_SIZING=%s) -- treated as 0 "
              "(v191 coupling)", floor, long_on, short_on)
    g["CONFLUENCE_ATR_STOP_FLOOR"] = 0.0
    return True


def _note_floor_change(changed: dict, before) -> None:
    """Restate the floor change after coupling zeroed it."""
    changed.pop("CONFLUENCE_ATR_STOP_FLOOR", None)
    if before != 0.0:
        changed["CONFLUENCE_ATR_STOP_FLOOR"] = (before, 0.0)


def enforce_gap_reclaim_coupling() -> bool:
    """v192: GAP_RECLAIM_ATR > 0 is honoured only with MARKET_ENTRY_NEXT_OPEN on
    (the veto decides at the next open, which only that knob creates). Otherwise
    set it to 0.0 and log at ERROR. True when it zeroed the value."""
    g = globals()
    if g.get("GAP_RECLAIM_ATR", 0.0) > 0 and not g.get("MARKET_ENTRY_NEXT_OPEN", False):
        log.error("GAP_RECLAIM_ATR=%r needs MARKET_ENTRY_NEXT_OPEN on -- treated as 0",
                  g["GAP_RECLAIM_ATR"])
        g["GAP_RECLAIM_ATR"] = 0.0
        return True
    return False


def plan_events_since() -> datetime | None:
    """v276: PLAN_EVENTS_SINCE as an aware UTC datetime; None when empty,
    unparseable, or without a UTC offset (a naive value is refused, never guessed)."""
    raw = str(globals().get("PLAN_EVENTS_SINCE", "") or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def enforce_plan_events_cutoff() -> bool:
    """v276: PLAN_EVENTS_PUBLISH=on needs a parseable PLAN_EVENTS_SINCE.
    Otherwise set it to off and log at ERROR. True when it reset the value."""
    g = globals()
    if g.get("PLAN_EVENTS_PUBLISH") == "on" and plan_events_since() is None:
        log.error("PLAN_EVENTS_PUBLISH=on needs an ISO-8601 UTC PLAN_EVENTS_SINCE "
                  "(got %r) -- treated as off", g.get("PLAN_EVENTS_SINCE"))
        g["PLAN_EVENTS_PUBLISH"] = "off"
        return True
    return False


def enforce_alert_delivery_secret() -> bool:
    """v276: ALERT_DELIVERY shadow/java needs ALERT_SIGNING_SECRET. Otherwise set
    it to python and log at ERROR (never a secret). True when it reset the value."""
    g = globals()
    mode = g.get("ALERT_DELIVERY")
    if mode in ("shadow", "java") and not g.get("ALERT_SIGNING_SECRET"):
        log.error("ALERT_DELIVERY=%r needs ALERT_SIGNING_SECRET -- treated as python", mode)
        g["ALERT_DELIVERY"] = "python"
        return True
    return False


def full_hold_floor() -> int:
    """v273: the smallest ALERT_FULL_HOLD_S that leaves room for one worker
    timeout, one in-thread re-render and the embed build."""
    return 2 * int(globals().get("CHART_RENDER_TIMEOUT_S", 20)) + 30


def enforce_full_hold_floor() -> None:
    """v273: an ALERT_FULL_HOLD_S below the floor is rejected -- the hold
    becomes max(120, floor), with one warning naming the floor."""
    g = globals()
    floor = full_hold_floor()
    hold = g.get("ALERT_FULL_HOLD_S", 120)
    if hold >= floor:
        return
    g["ALERT_FULL_HOLD_S"] = max(120, floor)
    log.warning("ALERT_FULL_HOLD_S=%s is below its floor %s (2 x CHART_RENDER_TIMEOUT_S + 30) "
                "-- using %s (v273)", hold, floor, g["ALERT_FULL_HOLD_S"])


def warn_simple_first_without_early() -> bool:
    """v273: ALERT_SIMPLE_FIRST=on needs ALERT_EARLY_POST=on; alone it does
    nothing. One warning per config load; True when it warned."""
    g = globals()
    if g.get("ALERT_SIMPLE_FIRST") != "on" or g.get("ALERT_EARLY_POST") == "on":
        return False
    log.warning("ALERT_SIMPLE_FIRST=on needs ALERT_EARLY_POST=on -- it does nothing "
                "while early post is off (v273)")
    return True


def _settle_change(changed: dict, attr: str, before) -> None:
    """Rewrite `changed[attr]` after a coupling rule moved the value the loop set."""
    now = globals()[attr]
    if before == now:
        changed.pop(attr, None)
    else:
        changed[attr] = (before, now)


def _apply_env() -> dict:
    """
    Reads every FIELDS entry from the current environment (after
    load_dotenv has populated os.environ) and sets the corresponding
    module global. Returns {attr: (old_value, new_value)} for anything
    that actually changed, so reload() can log what happened.
    """
    changed = {}
    g = globals()
    floor_before = g.get("CONFLUENCE_ATR_STOP_FLOOR")
    gap_before = g.get("GAP_RECLAIM_ATR")
    hold_before = g.get("ALERT_FULL_HOLD_S")
    publish_before = g.get("PLAN_EVENTS_PUBLISH")
    delivery_before = g.get("ALERT_DELIVERY")
    for f in FIELDS:
        raw = os.getenv(f.key, f.default)
        try:
            new_value = _cast(f, raw)
        except (ValueError, TypeError):
            # A malformed value in .env must not leave the global entirely
            # undefined -- on the very first load (module import time)
            # there IS no "previous value" to keep, so g.get(f.attr) would
            # be None and the `continue` below used to skip setting the
            # attribute at all, leaving any later `config.SOME_ATTR` access
            # raise AttributeError instead of falling back to the
            # documented default. Fall back to the field's own default
            # instead, which is guaranteed well-formed.
            log.warning("Could not parse %s=%r as %s -- falling back to default %r",
                        f.key, raw, f.type, f.default)
            try:
                new_value = _cast(f, f.default)
            except (ValueError, TypeError):
                log.error("Field %s has an invalid default %r; leaving unset", f.key, f.default)
                continue
        old_value = g.get(f.attr)
        g[f.attr] = new_value
        if old_value != new_value:
            changed[f.attr] = (old_value, new_value)
    if enforce_atr_band_coupling():
        _note_floor_change(changed, floor_before)
    if enforce_gap_reclaim_coupling():
        _settle_change(changed, "GAP_RECLAIM_ATR", gap_before)
    if enforce_plan_events_cutoff():
        _settle_change(changed, "PLAN_EVENTS_PUBLISH", publish_before)
    if enforce_alert_delivery_secret():
        _settle_change(changed, "ALERT_DELIVERY", delivery_before)
    enforce_full_hold_floor()
    _settle_change(changed, "ALERT_FULL_HOLD_S", hold_before)
    warn_simple_first_without_early()
    return changed


def _load_dotenv_file() -> tuple:
    """
    Returns (loaded, used_canonical_path). Tries the project's own ENV_PATH
    first; if that file doesn't exist, falls back to python-dotenv's default
    upward search from the current working directory -- which can find a
    completely different, unrelated .env file. Callers need to know WHICH
    happened so startup logging doesn't claim the canonical path was used
    when it actually wasn't.
    """
    if load_dotenv(dotenv_path=ENV_PATH, override=True):
        return True, True
    if load_dotenv(override=True):
        return True, False
    return False, False


_DOTENV_LOADED, _DOTENV_FROM_CANONICAL_PATH = _load_dotenv_file()
_apply_env()
def _env_signature() -> tuple[int, int] | None:
    try:
        stat = os.stat(ENV_PATH)
        return stat.st_mtime_ns, stat.st_size
    except OSError:
        return None


_ENV_MTIME = _env_signature()


def reload() -> dict:
    """
    Re-reads .env from disk and updates every FIELDS-backed global in
    place. Returns {attr: (old, new)} for whatever actually changed.
    Safe to call repeatedly (e.g. on every SIGHUP) -- a no-op env
    produces an empty dict.
    """
    global _DOTENV_LOADED, _DOTENV_FROM_CANONICAL_PATH, _ENV_MTIME
    _DOTENV_LOADED, _DOTENV_FROM_CANONICAL_PATH = _load_dotenv_file()
    _ENV_MTIME = _env_signature()
    changed = _apply_env()
    if changed:
        # v218: the admin's snapshot and ETags key on this; the admin reloads by
        # .env mtime per request (admin/app.py), never by SIGHUP.
        from swingbot.core.infra import store_generation
        store_generation.bump("settings")
        log.info("Config reloaded from %s -- %d value(s) changed:", ENV_PATH, len(changed))
        for attr, (old, new) in changed.items():
            f = next((f for f in FIELDS if f.attr == attr), None)
            display_old = "***" if f and f.sensitive else old
            display_new = "***" if f and f.sensitive else new
            log.info("  %s: %r -> %r", attr, display_old, display_new)
    else:
        log.debug("Config reloaded from %s -- no changes.", ENV_PATH)
    return changed


def auto_reload_if_changed() -> dict:
    """
    Checks if .env has been modified on disk since the last load/reload.
    If so, calls reload() and returns the changed values; otherwise a
    no-op that returns {}. Cheap enough to call at the start of every
    scan -- the mtime check is a single stat() call with no file I/O
    unless something actually changed.
    """
    current_signature = _env_signature()
    if current_signature is None or current_signature == _ENV_MTIME:
        return {}
    log.info(".env modified on disk (mtime changed) -- auto-reloading config before this scan")
    return reload()


def _mask(value: str | None) -> str:
    """Shows just enough of a secret to confirm it loaded, never the full value."""
    if not value:
        return "NOT SET"
    if len(value) <= 8:
        return "*" * len(value)
    return f"{value[:4]}...{value[-4:]} ({len(value)} chars)"


def log_startup_config() -> None:
    """
    Logs exactly what config.py picked up from the environment, so a
    misconfigured or missing .env fails loudly at startup instead of
    silently falling back to defaults. Call this once, right after
    `import config`, before the bot connects to Discord.
    """
    if _DOTENV_LOADED and _DOTENV_FROM_CANONICAL_PATH:
        log.info("Loaded .env from %s", ENV_PATH)
    elif _DOTENV_LOADED:
        log.warning(
            "No .env found at the expected path %s -- loaded a DIFFERENT .env "
            "found via the current working directory instead. Settings below "
            "may not be what you expect; consider moving your .env to %s.",
            ENV_PATH, ENV_PATH,
        )
    else:
        log.warning(
            "No .env file found at %s (or the current directory) -- "
            "falling back to whatever is already in the process environment "
            "and the hardcoded defaults below.", ENV_PATH
        )

    log.info("---- Configuration in effect ----")
    g = globals()
    for f in FIELDS:
        value = g.get(f.attr)
        log.info("%s=%s", f.key, _mask(value) if f.sensitive else value)
    log.info("----------------------------------")

    # The admin web UI has no other authentication layer -- if it's still on
    # the documented default admin/admin (unlike DISCORD_TOKEN, there's no
    # SystemExit gate for this since the bot itself doesn't need it to run),
    # make sure that's loud and impossible to miss in the logs rather than a
    # silent security footgun.
    if g.get("ADMIN_USERNAME") == "admin" and g.get("ADMIN_PASSWORD") == "admin":
        log.warning(
            "SECURITY: the admin UI is using the DEFAULT credentials (admin/admin). "
            "Anyone who can reach it can view and control the bot. Set ADMIN_USERNAME "
            "and ADMIN_PASSWORD in .env before exposing it beyond localhost."
        )
