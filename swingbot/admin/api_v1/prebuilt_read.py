"""v250: the admin's read of a prebuilt view (spec B3).

A request that a prebuilt view serves gets the stored `admin_snapshots` body
when the row's fingerprint equals the live one. Otherwise the body is computed
on this request, as it is today, and nothing is stored.

``request_view_state`` names which of three states a request was in:

- ``hit``: the stored body was served;
- ``miss``: a view covers the request, but it was computed (no row, a moved
  input, a forced-fresh request or a failing read);
- ``off``: the switch is off or no view covers the request.

Only the refresher writes `admin_snapshots` rows; this module never writes. It
reads with `admin_snapshot_repo().read_if_fingerprint`, never `market_values.read_snapshot`,
which enqueues refreshes (spec B7.7).

``etagged`` tags a request a view serves with that view's live fingerprint
(spec B4), so an unchanged view answers 304 without reading or building it.

v250 V250-17b: ``read_all`` runs at most once per request, a failure included
(``FingerprintUnavailable`` afterwards), and ``etag_inputs`` records the
fingerprint its tag hashes, which ``single_flight.request_key`` and the
cancel-precision memo key reuse.

A miss on a request that carries a fingerprint tag reads the database past the
cross-request store snapshot (V250-17c), so its body is never older than its tag.

Final fix F3: a ``META_ROUTES`` tag also hashes the ``market_meta.as_of`` its body
carries (the oldest FX pair-file date, which no fingerprint covers). It is computed
once per request (``meta_as_of``) from the tickers the body uses -- the live row's
on a hit, the closed book's otherwise -- and the body carries that same value; the
stored row is read once per request too, for the tag and ``serve`` alike.

v269: a ``?dims=`` request is tagged over every named dim's view fingerprint joined
with ``+`` in request order; any unreadable view leaves it untagged; its flight key
and miss reads follow from ``tag_fingerprint()`` as for a single view.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from flask import g, request

from swingbot.admin import build_identity
from swingbot.admin.api_v1 import conditional
from swingbot.admin.api_v1.dims_param import parse_dims
from swingbot.admin.api_v1.read_scope import read_scope
from swingbot.admin.freshness import FRESH_HEADER
from swingbot.core.analytics import fingerprints, prebuilt_views
from swingbot.core.analytics.aggregate import DIMENSIONS
from swingbot.core.analytics.prebuilt_views import ViewSpec
from swingbot.core.analytics.scope import BookScope, ScopeError, parse_scope, reject_unknown
from swingbot.core.db.repositories.admin_snapshots import admin_snapshot_repo
from swingbot.core.infra import store_snapshot
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

#: The routes whose body carries a request ``market_meta``.
META_ROUTES = frozenset({"analytics.performance", "analytics.equity_curve"})

#: The prebuilt routes whose view takes no query at all, and those whose view is scoped.
_NO_ARG_ROUTES = frozenset({"analytics.variance_band", "analytics.cancel_precision"})
_SCOPED_ROUTES = frozenset({"analytics.performance", "analytics.equity_curve",
                            "analytics.by_dimension", "analytics.heat_grid",
                            "analytics.exit_quality"})

_G_LIVE = "_v250_live_fingerprints"
_G_VIEWS = "_v250_view_fingerprints"
_G_STATE = "_v250_view_state"
_G_FAILED = "_v250_live_failed"
_G_TAG_FP = "_v250_tag_fingerprint"
_G_ROWS = "_v250_stored_rows"
_G_AS_OF = "_v250_meta_as_of"


class FingerprintUnavailable(RuntimeError):
    """This request's one fingerprint read already failed; it is not retried in the request."""


def _live() -> dict[str, str]:
    """This request's live fingerprints: one ``read_all`` per request, a failure remembered too."""
    live = g.get(_G_LIVE)
    if live is not None:
        return live
    if g.get(_G_FAILED):
        raise FingerprintUnavailable("the live fingerprints failed to read earlier in this request")
    try:
        live = fingerprints.read_all()
    except Exception:
        setattr(g, _G_FAILED, True)
        raise
    setattr(g, _G_LIVE, live)
    return live


def live_view_fingerprint(spec: ViewSpec) -> str:
    """The view's live fingerprint: the value ``build_view`` stamps. Read once per request."""
    memo = g.setdefault(_G_VIEWS, {})
    if spec.key not in memo:
        live = _live()
        memo[spec.key] = fingerprints.combine(
            spec.inputs, live, fingerprints.scope_token(spec.scope, berlin_date=live["berlin_date"]))
    return memo[spec.key]


def fingerprint_or_none(spec: ViewSpec | None) -> str | None:
    """``live_view_fingerprint(spec)``; None for no view or an unreadable fingerprint. Never raises."""
    if spec is None:
        return None
    try:
        return live_view_fingerprint(spec)
    except Exception as exc:
        swallowed(log, "ops.admin.prebuilt.fingerprint", exc)
        return None


def tag_fingerprint() -> str | None:
    """The fingerprint this request's ETag hashed (``etag_inputs``), else None."""
    return g.get(_G_TAG_FP)


def _request_view(route_key: str, args) -> ViewSpec | None:
    """The registry view this request's route and query name, as the route resolves it."""
    if route_key in _NO_ARG_ROUTES:
        return None if args else prebuilt_views.view_for(route_key)
    if route_key not in _SCOPED_ROUTES:
        return None
    dim = (args.get("dim") or "").strip() if route_key == "analytics.by_dimension" else ""
    if route_key == "analytics.by_dimension" and dim not in DIMENSIONS:
        return None                      # view_for("", ...) would match the first dim's view
    try:
        reject_unknown(args, ("dim",) if dim else ())
        scope = parse_scope(args)
    except ScopeError:
        return None
    return prebuilt_views.view_for(route_key, scope=scope, variant=dim)


def _request_views(route_key: str, args) -> tuple[ViewSpec, ...] | None:
    """The registry views a ``?dims=`` request names, in request order; None when the query is
    invalid, carries an unknown or unscoped argument, or any named dim has no view."""
    names = parse_dims(args)
    if not isinstance(names, list):
        return None
    try:
        reject_unknown(args, ("dims",))
        scope = parse_scope(args)
    except ScopeError:
        return None
    specs = tuple(prebuilt_views.view_for(route_key, scope=scope, variant=name) for name in names)
    return None if any(spec is None for spec in specs) else specs


def _joined_fingerprint(specs: tuple[ViewSpec, ...] | None) -> str | None:
    """Every view's live fingerprint joined with ``+`` in order; None when there are no views or
    any fingerprint is unreadable. Not ``fingerprints.combine``: it sorts and validates fingerprint
    *names*, while order is part of this tag. ``+`` is safe: a hex fingerprint never contains it."""
    if specs is None:
        return None
    parts = [fingerprint_or_none(spec) for spec in specs]
    return None if any(part is None for part in parts) else "+".join(parts)


def _dims_inputs(route_key: str, args) -> tuple:
    """The composite tag's inputs for a ``?dims=`` request, or ``()`` (``g`` untouched)."""
    joined = _joined_fingerprint(_request_views(route_key, args))
    if joined is None:
        return ()
    setattr(g, _G_TAG_FP, joined)
    return (route_key, build_identity.build_version(), joined,
            conditional.normalised_query(args), conditional._principal())


def etag_inputs(route_key: str, args) -> tuple:
    """The prebuilt tag's inputs, or ``()`` when no registry view serves the request; a
    ``META_ROUTES`` tag also hashes the ``market_meta.as_of`` its body will carry."""
    if route_key == "analytics.by_dimension" and "dims" in args:
        return _dims_inputs(route_key, args)
    spec = _request_view(route_key, args)
    if spec is None:
        return ()
    fingerprint = live_view_fingerprint(spec)
    inputs = (route_key, build_identity.build_version(), fingerprint,
              conditional.normalised_query(args), conditional._principal())
    if route_key in META_ROUTES:
        as_of = meta_as_of(spec)
        inputs += (as_of,)
        fingerprint = f"{fingerprint}@{as_of}"   # a flight joins only a body with the same as_of
    setattr(g, _G_TAG_FP, fingerprint)      # V250-17b: the flight key carries what the tag hashes
    return inputs


def meta_as_of(spec: ViewSpec) -> str | None:
    """The ``market_meta.as_of`` this request's body carries, computed once per request from
    the live row's tickers, else the closed book's (what the computed body converts)."""
    if hasattr(g, _G_AS_OF):
        return getattr(g, _G_AS_OF)
    from swingbot.admin.api_v1 import analytics  # lazy: analytics imports this module

    row = None if _fresh() else _row(spec)
    if row is None:
        store_snapshot.read_direct()     # V250-17c: the tagged miss body reuses this load
    tickers = (row["inputs"].get("tickers") or []) if row is not None else analytics._closed_tickers()
    as_of = analytics._fx_as_of(tickers)
    setattr(g, _G_AS_OF, as_of)
    return as_of


def request_as_of(compute: Callable[[], str | None]) -> str | None:
    """The ``as_of`` a request body's ``market_meta`` carries: the one its tag hashed, else
    ``compute()`` (no tag: switch off, no view, forced fresh)."""
    if hasattr(g, _G_AS_OF):
        return getattr(g, _G_AS_OF)
    return compute()


def admit_all(_args) -> bool:
    """Every query is admitted; ``etag_inputs`` is what withholds a tag."""
    return True


def etagged(route_key: str):
    """``conditional`` for a prebuilt route; under ``@require_auth``, above the flight. One
    read scope covers the tag and the view, so a store the tag loads is not loaded again."""
    tagged = conditional.conditional(route_key, admit_all, inputs_fn=etag_inputs)
    return lambda view: read_scope(tagged(view))


def request_view_state() -> str:
    """``hit`` | ``miss`` | ``off``, or ``""`` when the request never called ``serve``."""
    return g.get(_G_STATE, "")


def take_view_state() -> str:
    """This request's view state so far, cleared: a route calling ``serve`` once per
    block (v249 ``dims=``) reads each block's state on its own."""
    return g.pop(_G_STATE, "")


def combine_view_states(states: Iterable[str]) -> str:
    """Set (and return) one request state from several ``serve`` calls (v249 ``dims=``).

    ``hit`` only when every block was a hit, ``off`` only when every block was off;
    any other mix -- a miss anywhere, or hits beside off blocks -- is ``miss``,
    because part of the response was computed on this request while a view could
    serve the rest. A block that never reached ``serve`` (``""``) says nothing;
    none reached at all leaves the state ``""``."""
    seen = {s for s in states if s}
    combined = seen.pop() if len(seen) == 1 else ("miss" if seen else "")
    if combined:
        setattr(g, _G_STATE, combined)
    else:
        g.pop(_G_STATE, None)
    return combined


def _stored(spec: ViewSpec) -> dict | None:
    """The row when its fingerprint is live, else None; a failing read is a miss. One
    conditional read: a stale row's doc is never loaded."""
    try:
        return admin_snapshot_repo().read_if_fingerprint(spec.key, live_view_fingerprint(spec))
    except Exception as exc:
        swallowed(log, "ops.admin.prebuilt.read", exc)
        return None


def _fresh() -> bool:
    return request.headers.get(FRESH_HEADER) == "1"


def _row(spec: ViewSpec) -> dict | None:
    """``_stored(spec)``, read once per request (the tag's ``meta_as_of`` and ``serve`` share it)."""
    rows = g.setdefault(_G_ROWS, {})
    if spec.key not in rows:
        rows[spec.key] = _stored(spec)
    return rows[spec.key]


def _legacy(route: str, scope: BookScope | None, compute: Callable[[], dict]) -> dict:
    """The read with the switch off: v204's stored default view for a META route."""
    if route not in META_ROUTES:
        return compute()
    from swingbot.admin.api_v1 import analytics  # lazy: analytics imports this module

    return analytics.default_view_body(route, analytics._ledger_default_key(route, scope), compute)


def _computed(route: str, compute: Callable[[], dict]) -> dict:
    """The body computed on this request; no key, so v204's stored read is skipped."""
    if route not in META_ROUTES:
        return compute()
    from swingbot.admin.api_v1 import analytics

    return analytics.default_view_body(route, None, compute)


def _served(route: str, row: dict) -> dict:
    """The stored body; a META route's ``market_meta`` is computed now from the row's
    tickers, so a hit loads no table."""
    doc = row["doc"]
    if route not in META_ROUTES:
        return doc
    from swingbot.admin.api_v1 import analytics

    meta = analytics.request_market_meta(fx_missing=int(doc.get("fx_missing_count") or 0),
                                         tickers=row["inputs"].get("tickers") or [])
    return {**doc, "market_meta": meta}


def _servable(spec: ViewSpec | None, usable: Callable[[dict], bool] | None) -> dict | None:
    """The live stored row ``serve`` may serve: none without a view, on a forced-fresh
    request, or when ``usable`` rejects its doc."""
    if spec is None or _fresh():
        return None
    row = _row(spec)
    if row is None or (usable is not None and not usable(row["doc"])):
        return None
    return row


def serve(route: str, compute: Callable[[], dict], *, scope: BookScope | None = None,
          variant: str = "", usable: Callable[[dict], bool] | None = None) -> dict:
    """``route``'s body: the stored view when its fingerprint is live (and ``usable(doc)``,
    when given, says the caller can compose it), else ``compute()``."""
    if not fingerprints.prebuilt_on():
        setattr(g, _G_STATE, "off")
        return _legacy(route, scope, compute)
    spec = prebuilt_views.view_for(route, scope=scope, variant=variant)
    row = _servable(spec, usable)
    if row is None:
        setattr(g, _G_STATE, "off" if spec is None else "miss")
        if spec is not None and tag_fingerprint() is not None:
            store_snapshot.read_direct()     # V250-17c: the tagged body is read past the snapshot
        return _computed(route, compute)
    setattr(g, _G_STATE, "hit")
    return _served(route, row)
