"""v250: the prebuilt Analytics/Dashboard views the refresher stores (spec B2, B6, B7).

Each `ViewSpec` names one snapshot key, the route and variant it serves, the
book scope it was computed for, the fingerprints (`fingerprints.FINGERPRINTS`)
its builder reads and a cost rank; `views()` lists them cheapest first:

- the Dashboard ledger, one view per mode (`active`, `today`, `all`), unscoped,
  reading trades, FX and the Berlin date;
- the heat grid over the whole main book, reading trades;
- by-dimension for horizon, direction and weekday (trades, FX), then strategy,
  which also reads plans and the Berlin date (badge decay is date-relative);
- exit quality, reading trades and the journal;
- the equity curve per ledger (trades, account, FX), then the main ledger per
  date preset (`30d`, `90d`, `ytd`, resolved on today's Berlin date, which it
  also declares); the `weak` and `both` presets are computed on request, because
  a full pass with them took 176 s against the 120 s goal (spec B6, V250-19);
- performance per ledger and per main-ledger preset, as the equity curve but
  also reading the open trades;
- the variance band, unscoped, reading trades;
- cancel precision, only when V250-2b measured filled plans as quiet enough to
  snapshot (`CANCEL_PRECISION_PREBUILT`), reading plans, bars and account.

A view reading `bars` is listed only while the refresher runs (`bars_kept`): only
it rewrites the bars signature row, so with it off a stored body would keep serving
old bars under a live-looking fingerprint (final fix F7b; Phase A serves instead).

Only routes in `admin_snapshots.SNAPSHOT_ROUTES` are listed, and nothing when
`ADMIN_PREBUILT_VIEWS` is off. Only the refresher writes these rows:
`build_view` drops the FX memos (they may predate the fingerprint), then reads
the fingerprints before and after the build and discards a build that swallowed
an FX store read, or a
build whose declared inputs moved (`StaleBuild`); the stored inputs carry the
combined fingerprint the admin compares with the live one. With sharing on (the
refresher), a build reuses the trades table the previous builds loaded while
`fingerprints.trades_table_token()` is unchanged (V250-22, spec § B7.16).
"""
from __future__ import annotations

import datetime as dt
import functools
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from swingbot.core.analytics import admin_snapshots, dashboard_ledger, fingerprints, page_bodies, view_bodies
from swingbot.core.analytics.scope import LEDGERS, BookScope, closed_only, select
from swingbot.core.infra import read_memo
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata import fx, fx_convert, fx_daily
from swingbot.core.marketdata.shared import admin_refresh
from swingbot.core.tracking.performance import TradeLog

CANCEL_PRECISION_PREBUILT: bool = "analytics.cancel_precision" in admin_snapshots.SNAPSHOT_ROUTES
log = logging.getLogger(__name__)

_LEDGER_INPUTS = {"analytics.equity_curve": frozenset({"trades", "account", "fx"}),
                  "analytics.performance": frozenset({"trades", "open_trades", "account", "fx"})}
_LEDGER_BODIES = {"analytics.equity_curve": page_bodies.equity_curve_body,
                  "analytics.performance": page_bodies.performance_body}
_LEDGER_RANKS = {"analytics.equity_curve": 60, "analytics.performance": 70}
_PRESET_DAYS = {"30d": 29, "90d": 89}
_PRESET_LEDGERS = ("main",)      # spec B6 drop rule: the other ledgers' presets miss


@dataclass(frozen=True)
class ViewSpec:
    key: str
    route: str
    variant: str
    inputs: frozenset[str]
    build: Callable[[], dict] = field(compare=False)
    cost_rank: int
    scope: BookScope | None


class StaleBuild(Exception):
    """A declared input's fingerprint moved while the view was being built."""

    def __init__(self, key: str, moved: tuple[str, ...]):
        super().__init__(f"{key}: {', '.join(moved)} moved during the build")
        self.key = key
        self.moved = moved


def preset_scope(ledger: str, preset: str, day: dt.date) -> BookScope:
    """The SPA's `presetRange` window ending on `day` (the Berlin date)."""
    if preset == "ytd":
        start = f"{day.year}-01-01"
    else:
        start = (day - dt.timedelta(days=_PRESET_DAYS[preset])).isoformat()
    return BookScope(start=start, end=day.isoformat(), ledger=ledger)


def _spec(route: str, variant: str, inputs, build, rank: int, scope: BookScope | None) -> ViewSpec:
    return ViewSpec(key=admin_refresh.view_key(route, variant), route=route, variant=variant,
                    inputs=frozenset(inputs), build=build, cost_rank=rank, scope=scope)


def _cancel_precision() -> dict:
    return view_bodies.cancel_precision_body(generated_at=admin_snapshots._now().isoformat())


def _book_views() -> list[ViewSpec]:
    """The Dashboard ledger and the unscoped-book Analytics views."""
    book = BookScope()
    route = "analytics.by_dimension"
    out = [_spec("dashboard.ledger", mode, {"trades", "fx", "berlin_date"},
                 functools.partial(dashboard_ledger.ledger_blocks, mode), 10, None)
           for mode in dashboard_ledger.LEDGER_MODES]
    out.append(_spec("analytics.heat_grid", "", {"trades"},
                     functools.partial(view_bodies.heat_grid_body, book), 20, book))
    out += [_spec(route, dim, {"trades", "fx"}, functools.partial(view_bodies.by_dimension_body, book, dim),
                  30, book) for dim in ("horizon", "direction", "dow")]
    out.append(_spec(route, "strategy", {"trades", "fx", "plans", "berlin_date"},
                     functools.partial(view_bodies.by_dimension_body, book, "strategy"), 40, book))
    out.append(_spec("analytics.exit_quality", "", {"trades", "journal"},
                     view_bodies.exit_quality_body, 50, book))
    return out


def _ledger_views(route: str, day: dt.date) -> list[ViewSpec]:
    """One route's per-ledger views, then the date-preset views of `_PRESET_LEDGERS`."""
    inputs, body, rank = _LEDGER_INPUTS[route], _LEDGER_BODIES[route], _LEDGER_RANKS[route]
    out = [_spec(route, ledger, inputs, functools.partial(body, BookScope(ledger=ledger)), rank,
                 BookScope(ledger=ledger)) for ledger in LEDGERS]
    for ledger in _PRESET_LEDGERS:
        for preset in admin_refresh.PRESETS:
            scope = preset_scope(ledger, preset, day)
            out.append(_spec(route, f"{ledger}:{preset}", inputs | {"berlin_date"},
                             functools.partial(body, scope), rank + 1, scope))
    return out


def bars_kept() -> bool:
    """Whether the refresher keeps the bars signature row current (it polls only when on)."""
    return admin_refresh.refresher_on()


def views() -> list[ViewSpec]:
    """Every prebuilt view, cheapest first; empty when the switch is off, and without the
    views reading bars while the refresher is off."""
    if not fingerprints.prebuilt_on():
        return []
    day = fx_convert.berlin_today()
    out = _book_views()
    out += _ledger_views("analytics.equity_curve", day) + _ledger_views("analytics.performance", day)
    out.append(_spec("analytics.variance_band", "", {"trades"}, view_bodies.variance_band_body, 80, None))
    if CANCEL_PRECISION_PREBUILT:
        out.append(_spec("analytics.cancel_precision", "", {"plans", "bars", "account"},
                         _cancel_precision, 90, None))
    routes = admin_snapshots.SNAPSHOT_ROUTES
    kept = bars_kept()
    return sorted((s for s in out if s.route in routes and (kept or "bars" not in s.inputs)),
                  key=lambda s: s.cost_rank)


def view_for(route: str, *, scope: BookScope | None = None, variant: str = "") -> ViewSpec | None:
    """The first view of `route` built for `scope` (and `variant`, when given)."""
    for spec in views():
        if spec.route == route and spec.scope == scope and (not variant or spec.variant == variant):
            return spec
    return None


def _inputs(spec: ViewSpec, raw: list[dict]) -> dict:
    """The snapshot inputs contract of one build, plus the closed book's tickers."""
    closed = closed_only(raw)
    if spec.scope is not None and raw:
        inputs = admin_snapshots._ledger_inputs(select(closed, spec.scope), ledger=spec.scope.ledger)
    else:
        inputs = admin_snapshots.build_inputs(computed_at=admin_snapshots._now())
    inputs["tickers"] = sorted({t["ticker"] for t in closed if t.get("ticker")})
    return inputs


#: v250 V250-22 (spec § B7.16): the trades table as earlier builds loaded it -- TradeLog's
#: records and the account balance's normalised rows -- filed under the
#: `fingerprints.trades_table_token()` read before the load. A build reuses them only while the
#: live token equals it, i.e. while the table is exactly what they were loaded from. Off unless
#: the refresher turns it on (`swingbot/refresher/__main__.py`); the admin never builds views.
SHARED_KEYS = (read_memo.TRADES, read_memo.TRADE_ROWS)
_shared_lock = threading.Lock()
_shared_on = False
_shared_token: str | None = None
_shared_values: dict[str, object] = {}


def share_trades_across_builds(on: bool = True) -> None:
    """Turn sharing on (the refresher's entry point) or off (tests)."""
    global _shared_on
    _shared_on = on


def sharing_trades() -> bool:
    return _shared_on


def forget_shared_trades() -> None:
    """Drop the shared copy (tests)."""
    global _shared_token
    with _shared_lock:
        _shared_token = None
        _shared_values.clear()


def shared_trades() -> dict[str, object]:
    """Test seam: the filed values by memo key (never loads)."""
    with _shared_lock:
        return dict(_shared_values)


def _live_token() -> str | None:
    """The live trades token; None while sharing is off or the token cannot be read."""
    if not _shared_on:
        return None
    try:
        return fingerprints.trades_table_token()
    except Exception as exc:
        swallowed(log, "ops.prebuilt.seed_shared", exc, level=logging.DEBUG)
        return None


def _seed_shared() -> str | None:
    """The live trades token, read after ``before`` and before any load, with this scope's memo
    seeded from earlier builds when they were filed under the same token. A copy filed under
    another token is dropped before the reload, so two copies of the table are never held."""
    global _shared_token
    token = _live_token()
    if token is None:
        return None
    with _shared_lock:
        if token != _shared_token:
            _shared_token = None
            _shared_values.clear()
        for key, value in _shared_values.items():
            read_memo.seed(key, value)
    return token


def _file_shared(token: str | None) -> None:
    """File what this scope holds for ``SHARED_KEYS`` under ``token``, only if the table still
    has it after the build: a row inserted during the load and deleted later would otherwise
    bring the token back over a copy that still holds it."""
    global _shared_token
    if token is None or _live_token() != token:
        return
    held = {key: value for key in SHARED_KEYS if (value := read_memo.peek(key)) is not None}
    with _shared_lock:
        if token != _shared_token:
            _shared_token = token
            _shared_values.clear()
        _shared_values.update(held)


def _forget_fx_memos() -> None:
    """The FX memos may predate the fingerprint a build reads (60 s / 300 s): drop them first."""
    fx_daily.reset_memo()
    fx.reset_quote_memo()


def build_view(spec: ViewSpec, *, read=fingerprints.read_all) -> admin_snapshots.SnapshotResult:
    """Build `spec`, stamped with the fingerprints it was built from: drops the FX memos, then
    reads the fingerprints before and after the build; `StaleBuild` when a declared input moved
    during the build, or ("fx") when an FX store read failed and left a figure missing."""
    _forget_fx_memos()
    failed = fx.store_read_failures()
    with read_memo.scope():
        before = read()
        token = _seed_shared()
        doc = spec.build()
        raw = page_bodies._all_trades(TradeLog()) if "trades" in spec.inputs else []
        after = read()
        _file_shared(token)
    inputs = _inputs(spec, raw)                     # scoped inputs read the FX store too
    if fx.store_read_failures() != failed:
        after = {**after, "fx": object()}           # a hidden failure counts as fx moving
    moved = tuple(n for n in sorted(spec.inputs) if before.get(n) != after.get(n))
    if moved:
        raise StaleBuild(spec.key, moved)
    token = fingerprints.scope_token(spec.scope, berlin_date=before["berlin_date"])
    inputs["fingerprint"] = fingerprints.combine(spec.inputs, before, token)
    inputs["fingerprints"] = {n: before[n] for n in sorted(spec.inputs)}
    inputs["view"] = spec.key
    if "generated_at" in doc:
        doc = {**doc, "generated_at": inputs["computed_at"]}
    return admin_snapshots.SnapshotResult(doc=doc, inputs=inputs, stale_inputs=False)
