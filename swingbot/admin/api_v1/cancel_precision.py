"""GET /api/v1/cancel-precision -- v188 cancelled-plan precision.

Spec: docs/superpowers/specs/2026-10-23-v188-cancelled-plan-precision-design.md.
"UI renders, analytics computes": every figure comes from
`swingbot.core.analytics.cancel_precision`; this route serves the prebuilt
view when its fingerprint is live (`prebuilt_read`), else loads, memoises and
forwards. Bars come from `market_data/` through `daily_delta.read_daily`, which
follows the scan's Alpaca/yfinance basis routing and is kept fresh by the
bot's MARKET_DATA_AUTO_REFRESH; `data/backtest_cache/` is never read (nothing
refreshes it on the VM). Cost per recompute: one PlanStore scan, one
process-cached frame per ticker, the week bootstraps. The memo recomputes at
most hourly, on any plan write, and (with `ADMIN_PREBUILT_VIEWS` on, v250
V250-17b) whenever the view's live fingerprint moves, so a body tagged with a
fingerprint is built from its bars and account inputs; concurrent misses share
one build (v250 single-flight). Runs only in the admin process; a failure is a
500 on this one screen. The body lives in `core/analytics/view_bodies.py` (v250) so the
refresher can prebuild it.
"""
from __future__ import annotations

import datetime as dt

from flask import jsonify, request

from swingbot.core.analytics import fingerprints, prebuilt_views, view_bodies
from swingbot.core.infra import store_snapshot

from . import ApiError, api_v1
from .auth import require_auth
from . import prebuilt_read
from . import single_flight
from .read_scope import read_scope

_MEMO: dict = {}


def _load_plans() -> list[dict]:
    from swingbot.core.planning.plan_store import PlanStore
    return PlanStore().records()


def _bar_loader(ticker: str):
    """The route's patchable seam (tests, V250-1's fixture); v250: ``view_bodies.bar_loader``."""
    return view_bodies.bar_loader(ticker)


def _view_fingerprint() -> tuple:
    """V250-17b/17c: ``()`` with the switch off or no prebuilt cancel-precision view (the key is
    then today's three); else ``(live view fingerprint or None, read past the snapshot)``, so a
    tagged miss never reuses a body an untagged request built from the snapshot's plans."""
    if not fingerprints.prebuilt_on():
        return ()
    spec = prebuilt_views.view_for("analytics.cancel_precision")
    if spec is None:
        return ()
    return (prebuilt_read.fingerprint_or_none(spec), store_snapshot.reading_direct())


def _memo_key() -> tuple:
    """(plans version, UTC hour, trades generation[, view fingerprint, read past the snapshot]).
    The generation moves on every plans NOTIFY, so a write committed under an older updated_at
    stamp, which leaves version() unchanged (v218 V218-1), still invalidates the memo."""
    from swingbot.core.db.repositories.plans import plans_repo
    from swingbot.core.infra import store_generation
    hour = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    return (plans_repo().version(), hour, store_generation.generation("trades")) + _view_fingerprint()


def reset_memo() -> None:
    _MEMO.clear()


def _computed() -> dict:
    """The body computed in this process, memoised under ``_memo_key``."""
    key = _memo_key()
    payload = _MEMO.get(key)
    if payload is None:
        payload = view_bodies.cancel_precision_body(
            plans=_load_plans(), loader=_bar_loader,
            generated_at=dt.datetime.now(dt.timezone.utc).isoformat())
        _MEMO.clear()
        _MEMO[key] = payload
    return payload


@api_v1.route("/cancel-precision", methods=["GET"])
@require_auth
@prebuilt_read.etagged("analytics.cancel_precision")
@single_flight.flight
@read_scope
def cancel_precision():
    if request.args:
        raise ApiError("invalid",
                       f"unknown parameter {sorted(request.args)[0]!r}; this route takes none",
                       400)
    return jsonify(prebuilt_read.serve("analytics.cancel_precision", _computed))
