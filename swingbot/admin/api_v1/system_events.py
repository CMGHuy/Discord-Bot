"""GET /api/v1/system/events/summary -- the events summary for System > Events.

The route reads event files only, never the database. ``days`` is restricted
to ``events_summary.ALLOWED_DAYS`` because a cold 10-day summary is CPU work on
the single admin worker (``deploy/gunicorn.conf.py``) and the tab never
auto-polls; the operator CLI (``scripts/reports/events_report.py``) takes any
positive integer instead. ``/api/v1/system*`` is admin-only by
``swingbot/admin/access.py``, so the route needs no access code of its own.
"""
from __future__ import annotations

import logging

from flask import jsonify, request

from swingbot import config
from swingbot.core.infra import events_summary
from swingbot.core.infra.swallowed import swallowed

from . import api_v1, error
from .auth import require_auth

log = logging.getLogger(__name__)


def _days(raw: str | None) -> int | None:
    """The requested day count, or None when it is not an allowed value."""
    if raw is None:
        return 1
    try:
        days = int(raw)
    except ValueError:
        return None
    return days if days in events_summary.ALLOWED_DAYS else None


@api_v1.route("/system/events/summary", methods=["GET"])
@require_auth
def get_events_summary():
    days = _days(request.args.get("days"))
    if days is None:
        allowed = list(events_summary.ALLOWED_DAYS)
        return error("invalid", f"days must be one of {allowed}", 400)
    try:
        summary = events_summary.summarize(config.EVENTS_DIR, days=days)
    except Exception as exc:
        swallowed(log, "infra.events_summary.route", exc, level=logging.ERROR, exc_info=True)
        return error("unavailable", "Could not read the event files", 500)
    return jsonify(summary)
