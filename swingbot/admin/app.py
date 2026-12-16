"""
Admin web API for the swing bot -- runs as its own container alongside the
bot (see docker-compose.yml), sharing the same project directory (and
therefore the same .env, data/, and logs/ directories).

**This module renders no HTML.** Release B (2026-08-14) deleted the Jinja UI,
so what is left here is the Flask app object, the auth layer, and the handful
of payload builders that `/api/v1/*` imports back out of this module. The
browser-facing surface is the Angular SPA in `frontend/`, served as static
assets by `spa.py`; `/` redirects into the SPA's router and every data route
lives under `/api/v1/`.

This is meant for trusted, private use (e.g. behind your own firewall/VPN, or
just on localhost) -- it's protected by a single ADMIN_USERNAME/ADMIN_PASSWORD
from the environment, not a full user/permissions system. Don't expose it to
the open internet without putting a reverse proxy with real auth in front of
it.

Two ways in, both checked against the same ADMIN_USERNAME/ADMIN_PASSWORD: a
browser gets the SPA, which renders its own login form and sets a long-lived
(90-day) signed session cookie on success -- see the Auth section below.
Anything that sends an HTTP Basic Auth header (scripts, this project's own
test suite) is still checked the old way, untouched. Changing ADMIN_PASSWORD
(and restarting, same as today) invalidates existing sessions immediately.

Hot reload: saving settings sends the bot container a SIGHUP (via the Docker
socket, same mechanism as "Restart bot container" but without actually
stopping/starting anything); the bot's signal handler re-reads .env and
updates its live config in place. A few settings genuinely can't apply without
a real restart (the Discord token, and the admin UI's own
username/password/port) -- `/api/v1/system/settings` flags those rather than
claiming a success it didn't achieve. This process picks up .env changes via
the `_reload_env_if_changed` before-request hook further down.
"""
import gzip
import hashlib
import hmac
import os
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Flask, Response, g, redirect, request, session, url_for

from swingbot import config
from swingbot.core.infra import store_snapshot
from swingbot.core.scanning import progress_store
from swingbot.core.scanning.engine import is_scan_running
# `docker_sdk` is re-exported: api_v1/system.py imports it from here rather
# than from helpers, so it is used even though nothing in this file calls it.
from .helpers import docker_sdk, _load_or_create_secret_key  # noqa: F401
from . import login_limiter
from . import principals
from . import freshness
from . import request_timing
from .events import snapshot_listener

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")
# The scan trigger and pause flags are owned by
# swingbot.commands.scanning.runstate, which stage-branches them between
# data/ files and the runtime_flags table. This module keeps no paths of its
# own: a second definition is a flag the bot stops reading at `flags:db`.

# Section headings for the Settings screen, keyed by the section name in
# swingbot.config.FIELDS. Consumed by api_v1/system.py, which imports this
# from here.
_SECTION_META = {
    "Discord Connection":    ("🔗", "Token and channel IDs for the Discord bot."),
    "Scanning & Session":    ("⏱", "When the bot scans automatically and how often."),
    "Trade Filters & Risk":  ("🎯", "Hard constraints every scenario must meet before being scored or alerted."),
    "Data & Display":        ("📊", "Data history, currency, and market benchmark settings."),
    "Account Defaults":      ("💰", "Starting account values seeded into data/account.json on first run."),
    "Admin UI":              ("🔐", "Credentials and port for this web UI (requires admin container restart to take effect)."),
    "Secondary Alerts":       ("🔔", "Email and push (ntfy.sh) notifications for high-confidence signals."),
    "Multi-Timeframe Confluence": ("📈", "Higher-timeframe EMA bias filter applied as a per-ticker gate during scans."),
}

app = Flask(__name__)
# Signed session cookie for the /login page (see below) -- Basic Auth (the
# require_auth check further down) still works independently of this, so
# scripts/tests hitting routes with an Authorization header are unaffected.
app.secret_key = _load_or_create_secret_key()
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=90)
# Lax (not the Flask/Werkzeug default of no attribute at all) means the
# browser never attaches this cookie to a cross-site POST/PUT/DELETE -- the
# session cookie can't be ridden by a CSRF attempt from another origin.
# Basic Auth's cached-credentials path had this same class of exposure
# already (out of scope here); this closes it for the new session-cookie
# path specifically. Not forcing Secure=True: this app is documented as
# often run over plain HTTP on a private network/localhost (see module
# docstring), and Secure=True would silently break the cookie there.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# v275 (spec v274 B6, reorder branch): a 2 MiB cap on every request body
# (multipart envelope included). The CV upload's own file cap (1.9 MiB,
# credit_rules.CV_MAX_BYTES) sits under it so a borderline CV gets the view's
# message; the .env import, the only other upload, is far smaller. Werkzeug
# raises 413 when a view reads a larger body; api_v1.register() turns that into
# the v1 JSON error on /api/v1. v272 (V272-4) takes this line over and deletes
# this copy when it lands.
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024


@app.after_request
def _gzip_response(response):
    """Hand-rolled response gzip -- no flask-compress dependency (the plan's
    "no new pip dependencies" constraint). Only compresses text/html and
    application/json bodies over 4 KB when the client advertises gzip
    support; send_file responses (chart PNGs, CSV export) are always
    direct_passthrough and are left completely alone, both because they're
    usually already-compressed binary and because rewriting a passthrough
    response's body would break Flask's streaming path."""
    accept_encoding = request.headers.get("Accept-Encoding", "")
    if "gzip" not in accept_encoding:
        return response
    if response.direct_passthrough or response.content_encoding:
        return response
    if response.mimetype not in ("text/html", "application/json"):
        return response
    body = response.get_data()
    if len(body) < 4096:
        return response
    compressed = gzip.compress(body, compresslevel=6)
    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    response.headers.add("Vary", "Accept-Encoding")
    return response


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
def _password_hash() -> str:
    """Pinned into the session at login time and re-checked on every
    request (see _session_authenticated) -- so if ADMIN_USERNAME/PASSWORD
    change (Settings page) and the admin container restarts, any session
    logged in under the old credentials stops working immediately, the same
    way a stale Basic Auth header already does today. Without this, a
    session cookie would otherwise keep working indefinitely: its secret
    key is persisted (_load_or_create_secret_key) specifically so 90-day
    sessions survive a restart, so it can't double as the "did the password
    change" signal on its own.

    Keyed HMAC, not a plain hash: Flask's session cookie is signed but not
    encrypted, so a plain sha256(username:password) would sit in every
    session cookie as an offline-crackable, unsalted password hash anyone
    holding the cookie could brute-force. HMAC-ing it with the same secret
    that signs the cookie means the value is meaningless without also
    holding that server-side secret."""
    return hmac.new(
        app.secret_key.encode("utf-8"),
        f"{ADMIN_USERNAME}:{ADMIN_PASSWORD}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


_PRINCIPAL_G = "v207_principal"
_UNRESOLVED = object()


def _admin_principal() -> dict:
    return {"role": "admin", "username": ADMIN_USERNAME, "user_id": None}


def _admin_session_valid(data: Mapping) -> bool:
    return data.get("admin_authed") is True and hmac.compare_digest(
        str(data.get("pw_hash", "")), _password_hash()
    )


def principal_from_session(data: Mapping) -> dict | None:
    """Who a session's fields name, re-checked against today's credentials.

    v207. Admin: `admin_authed` + the current `_password_hash()`; a session
    with no `role` key was issued before v207 and is the admin. Viewer: the
    `admin_users` row must exist, be enabled and carry the same
    `credential_version` (principals.viewer_principal), so disable, reset and
    delete end the session on its next request. A viewer session is never
    checked as the admin, whatever else it carries. Needs no request context:
    the SSE stream calls it on a snapshot (events/stream.py)."""
    role = data.get("role", "admin")
    if role == "admin":
        return _admin_principal() if _admin_session_valid(data) else None
    if role == "viewer":
        return principals.viewer_principal(data.get("user_id"),
                                           data.get("credential_version"))
    return None


def resolve_principal() -> dict | None:
    """The request's principal, or None. The one place every auth path asks:
    `_session_authenticated`, `/session`, the api_v1 access hook, `/events`.
    Cached on `flask.g`: a viewer costs one row read per request, not one per
    caller."""
    cached = g.get(_PRINCIPAL_G, _UNRESOLVED)
    if cached is _UNRESOLVED:
        cached = principal_from_session(session)
        setattr(g, _PRINCIPAL_G, cached)
    return cached


def forget_principal() -> None:
    """Drop the cached principal after the session changed in this request."""
    g.pop(_PRINCIPAL_G, None)


def _session_authenticated() -> bool:
    return resolve_principal() is not None


def credentials_match(username: str, password: str) -> bool:
    """Constant-time check of a username/password pair (v148, spec O2).

    Both fields are always compared, with no short-circuit on a wrong
    username, so the response time does not say which one was wrong. Read
    ADMIN_USERNAME/ADMIN_PASSWORD at call time: the conftest reloads this
    module per test, and api_v1 reaches this function as
    `_app.credentials_match`."""
    user_ok = hmac.compare_digest(username.encode("utf-8"), ADMIN_USERNAME.encode("utf-8"))
    pass_ok = hmac.compare_digest(password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
    return user_ok and pass_ok


def login_session_fields(username: str, password: str) -> dict | None:
    """The session fields a successful sign-in stores, or None (v207).

    The `.env` admin is tried first with the constant-time `credentials_match`
    and never touches `admin_users`, so the admin can sign in even before the
    table exists. Then the table: principals.authenticate_viewer runs exactly
    one hash check for unknown, disabled and wrong-password cases alike."""
    if credentials_match(username, password):
        return {"admin_authed": True, "pw_hash": _password_hash(), "role": "admin"}
    row = principals.authenticate_viewer(username, password)
    if row is None:
        return None
    return {"role": "viewer", "user_id": row["id"],
            "credential_version": row["credential_version"], "username": row["username"]}


def require_auth(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if _session_authenticated():
            return view(*args, **kwargs)
        auth = request.authorization
        if auth:
            # Client explicitly attempted Basic Auth (e.g. a script, or this
            # suite's `auth` fixture) -- keep the original challenge behavior
            # for that path rather than redirecting it to an HTML login page.
            # v148: constant-time, and gated by the shared login limiter.
            outcome = login_limiter.attempt(auth.username or "", auth.password or "",
                                            credentials_match)
            if outcome.ok:
                return view(*args, **kwargs)
            if outcome.retry_after is not None:
                return Response(
                    login_limiter.rate_limited_message(outcome.retry_after), 429,
                    {"Retry-After": str(outcome.retry_after)}, mimetype="text/plain",
                )
            return Response(
                "Authentication required.", 401,
                {"WWW-Authenticate": 'Basic realm="Swing Bot Admin"'},
            )
        # Release B: there is no Jinja login page to redirect to any more.
        # An unauthenticated browser gets the SPA, which renders its OWN login
        # form instead of the shell (`App` branches on `session`), and asks
        # `/api/v1/session` — the one v1 route that is deliberately NOT
        # auth-guarded, precisely so "am I logged in" is answerable.
        #
        # Guarding the HTML here would be theatre: the SPA bundle is static
        # assets, and what actually protects data is `/api/v1/*` being
        # guarded, which it is.
        return redirect(url_for("spa_dashboard"))
    return wrapped


@app.before_request
def _reload_env_if_changed():
    """Pick up .env edits without restarting the admin container.

    The admin process never otherwise re-reads .env on its own (only the BOT
    process's scan loop calls this) -- without it, a value changed via the
    Settings page, or by hand, wouldn't show up here until the container
    itself restarted. Cheap (a single stat() call) unless .env actually
    changed, so safe to run per request.

    This lived in the Jinja `_render()` helper and so covered page renders
    only. Release B deleted the last route that called it, which silently
    dropped admin-side hot reload altogether -- the API kept serving whatever
    config was loaded at import. Moving it here restores the documented
    behaviour and widens it to `/api/v1/*`, which is the only thing serving
    config-derived values now.
    """
    config.auto_reload_if_changed()


# v171 D2: `X-Swingbot-Fresh: 1` marks one request's market-data calls fresh.
freshness.install(app)
# v205 L1-d: Server-Timing (total, db time, statement count) on every /api/v1
# response, the ADMIN_SLOW_REQUEST_MS log line, and the SQL counter on the
# admin's engines only -- the bot and the refresher never import this module.
request_timing.install(app)
# v218: the admin snapshot's own LISTEN connection (trades, journal), started on
# the first non-testing request so its thread lives in the gunicorn worker.
snapshot_listener.install(app)
# v218: read_memo's per-request loads of trades, plans and journal notes read
# through the cross-request snapshot, served only while it can vouch for it.
store_snapshot.install()


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    """The front door. Release B: the SPA owns it unconditionally.

    The `ADMIN_UI` flag is gone with the Jinja UI it used to select, so this
    no longer asks `spa.serves_root()` -- there is nothing to fall back to.

    A redirect rather than serving index.html here, so the URL in the address
    bar is one the SPA's router actually owns; landing on "/" and having the
    router rewrite it is the version that breaks the back button.

    `index` stays the endpoint `url_for` resolves to `/`. The endpoint it
    redirects to is bare `spa_dashboard` because `spa.register()` adds the
    workspace rules to the app directly, not to a blueprint.

    **Not `@require_auth`.** It was, and that shipped a 500: the decorator
    redirected an unauthenticated browser to `url_for("login_page")`, a Jinja
    endpoint Release B deleted, so every logged-out request to `/` raised
    BuildError. Guarding it was never the thing protecting anything anyway —
    the SPA renders its own login form, and `/api/v1/*` is what is guarded.
    """
    return redirect(url_for("spa_dashboard"))


def _live_daily(ticker: str):
    """The chart's live daily frame: the shared layer's file when on, else today's fetch."""
    if freshness.layer_on():
        return freshness.page_daily([ticker]).get(ticker.upper().strip())
    from swingbot.core.marketdata.data import get_daily_data
    return get_daily_data(ticker)


def _ohlcv_frame(ticker: str):
    """Daily OHLCV for the interactive chart: live fetch first, falling back
    to the backtest CSV cache so the chart still renders offline. Split out
    of the route for testability (tests monkeypatch this)."""
    try:
        df = _live_daily(ticker)
        if df is not None and len(df):
            return df
    except Exception:
        pass
    import pandas as pd
    safe = ticker.replace("=", "_").replace("^", "_").replace("/", "_")
    p = os.path.join(config.DATA_DIR, "backtest_cache", f"{safe}.csv")
    if os.path.exists(p):
        try:
            return pd.read_csv(p, index_col="Date", parse_dates=True)
        except Exception:
            return None
    return None


def _trade_for_levels(trade_id: str):
    """Look up a trade record by id for the ohlcv payload's optional
    `levels` block. Split out of the route for testability (tests
    monkeypatch this), same pattern as `_ohlcv_frame`.

    `trade_id` here is whatever the SPA's row carried as `id` -- and for any
    plan-backed position that is the PLAN id (`_row_from_plan`'s
    `"id": plan["plan_id"]`), a 36-char dashed uuid4, not a trades.json id.
    `get_trade_by_id` only ever matches the latter, so every plan-backed
    trade -- which is to say essentially every trade, since a legacy
    plan-less record is the exception -- 404'd here even though
    `GET /api/v1/trades/<id>` resolves the exact same id fine one call away.
    Mirrors that route's `_looks_like_a_plan_id` branch in
    `api_v1/trades.py` rather than sharing it: that module imports from this
    one's package at call time, and importing it back would be the circular
    dependency the package docstring already warns about.
    """
    from swingbot.core.planning.plan_store import PlanStore
    from swingbot.core.tracking.performance import TradeLog

    log = TradeLog()
    if len(trade_id) == 36 and trade_id.count("-") == 4:
        trade = next(
            (t for t in log.get_trades(status=None, limit=None) or []
             if t.get("plan_id") == trade_id),
            None,
        )
    else:
        trade = log.get_trade_by_id(trade_id)
    if trade is None:
        return None

    # `working_stop` -- the live breakeven/trail floor `chart()` reads for the
    # levels block -- is a PLAN field (`plan_manager.py`'s breakeven/trail
    # steps write `plan.working_stop`; the trade record never carries it), so
    # a trade dict alone can never supply it. Every plan-backed trade names
    # its plan in `plan_id`; a legacy trade has none and simply keeps no
    # working-stop line, same as before this lookup existed.
    plan_id = trade.get("plan_id")
    plan = PlanStore().get_record(plan_id) if plan_id else None
    if plan is not None:
        trade = {**trade, "working_stop": plan.get("working_stop")}
    return trade


# `trade_levels` and `ohlcv_bars` lived here so the Jinja chart and
# /api/v1/market/ohlcv could not disagree about rounding or about which key a
# take-profit line reads. Release B deleted the Jinja UI and v25 deleted the
# ohlcv route, leaving both with no callers -- and a `tp1`/`tp2` mapping that
# the surviving payload deliberately does not use (it carries Decision 10's
# names). Kept as dead code they would be a second mapping waiting to be
# picked up by mistake, which is the exact failure they were written against.


def _parse_iso(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None
    if parsed is not None and parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _heartbeat_snapshot() -> tuple[dict, datetime | None]:
    """(heartbeat fields, when last seen): the row and its `timestamp` field."""
    from swingbot.commands.scanning import runstate
    fields = runstate._read_heartbeat()
    return fields, _parse_iso(fields.get("timestamp"))


def _heartbeat_status(hb: dict, seen: datetime | None, threshold: float) -> dict:
    now = datetime.now(timezone.utc)
    last_success = hb.get("last_success")
    success_at = _parse_iso(last_success)
    healthy = None if success_at is None else (now - success_at).total_seconds() < threshold
    halted = hb.get("store_write_failure")
    return {
        "bot_alive": seen is not None and (now - seen).total_seconds() < threshold,
        "bot_last_seen": seen.isoformat() if seen else None,
        "bot_session_active": hb.get("session_active"),
        "bot_scan_paused": hb.get("scan_paused"),
        # v116: a store-write halt is unhealthy until the partner unpauses.
        "bot_healthy": False if halted else healthy,
        "bot_last_success": last_success,
        "bot_consecutive_failures": int(hb.get("consecutive_failures") or 0),
        "bot_store_write_failure": halted,
    }


def scan_status_payload() -> dict:
    """Whether a scan trigger is pending, whether the automatic background
    scan loop is paused, whether a scan is running right now, and whether the
    bot process appears alive (from the heartbeat file session_scan writes on
    every tick -- see commands/scanning.py).

    A plain dict rather than a Response so /api/v1/system/scan can serve the
    same payload (NG16). The trigger and pause state come from the bot's own
    runstate module, so the admin and the bot read the same flag at every
    storage stage; a second copy of the paths here once meant a UI showing
    "not paused" forever. tests/admin/test_scan_flags_stage.py pins it.
    """
    from swingbot.commands.scanning import runstate

    pending = runstate.is_trigger_requested()
    mtime = runstate.trigger_requested_at() if pending else None
    paused = runstate.is_scan_paused()
    paused_at = runstate.scan_paused_at() if paused else None
    running = is_scan_running()

    # Bot liveness: written on every session_scan tick (every
    # SCAN_INTERVAL_MINUTES). Older than 2x that interval means the bot
    # process is likely hung or offline.
    threshold = config.SCAN_INTERVAL_MINUTES * 60 * 2
    hb, seen = _heartbeat_snapshot()
    return {
        "pending": pending, "triggered_at": mtime, "paused": paused, "paused_at": paused_at,
        "running": running,
        # None whenever no scan is publishing, which the SPA must render as
        # "no bar" rather than as 0% -- see progress_store for why the
        # percentage in here is not ScanProgress.pct.
        "progress": progress_store.read(),
        **_heartbeat_status(hb, seen, threshold),
    }


def main():
    host = os.getenv("ADMIN_HOST", "0.0.0.0")
    port = int(os.getenv("ADMIN_PORT", "1234"))
    # v132: only this process bounds its wait for the yfinance download lock.
    # A page request that cannot get the lock renders without that data
    # instead of holding its socket in a queue (the 2026-10-05 exhaustion).
    from swingbot.core.marketdata import yf_safe
    yf_safe.set_default_lock_timeout(float(config.ADMIN_YF_LOCK_TIMEOUT_SECONDS))
    app.run(host=host, port=port, debug=False)


# ---------------------------------------------------------------------------
# Blueprints -- registered at the BOTTOM of this module, after every name
# they import from here (app, ADMIN_USERNAME, ADMIN_PASSWORD, require_auth,
# _SECTION_META, the payload builders above, ...) already exists in this
# module's namespace. Importing them any earlier (e.g. alongside the
# top-of-file imports) would deadlock on the circular reference: the api_v1
# endpoint modules reach back into `.app` for those names.
# ---------------------------------------------------------------------------
# api_v1 registers itself (blueprint + its two error handlers) rather than
# exposing a blueprint to register here: its 404 handler must be app-level,
# because an unmatched URL never reaches a blueprint.
from . import api_v1 as _api_v1  # noqa: E402
_api_v1.register(app)
# The SPA's own routes -- an allow-list of workspace prefixes plus its asset
# directory. Registered last so a workspace name can never shadow an API
# route; /dashboard and /api/v1/dashboard are different rules, but the
# ordering makes that a property of this file rather than of Werkzeug's
# matcher.
from . import spa as _spa  # noqa: E402
_spa.register(app)
