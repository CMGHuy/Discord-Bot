"""v261: the ``provider.call`` and ``ratelimit.hit`` events.

A ``provider.call`` is one network round trip to a market-data provider; a
``ratelimit.hit`` is one 429 from a service. The helpers here classify an
outcome and emit; they never raise (the event writer swallows its own
failures, only strict mode raises, and that is under pytest).
"""
from __future__ import annotations

import time

from swingbot.core.infra import events


def _chain(exc: BaseException | None) -> list:
    """The exception and its direct cause, without Nones."""
    if exc is None:
        return []
    cause = getattr(exc, "__cause__", None)
    return [exc] if cause is None else [exc, cause]


def _own_status(e: BaseException) -> int | None:
    for attr in ("status_code", "status"):
        value = getattr(e, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def http_status(exc: BaseException | None) -> int | None:
    """The HTTP status of the exception, or of its cause; None when absent."""
    for e in _chain(exc):
        status = _own_status(e)
        if status is not None:
            return status
    return None


def _response(e: BaseException):
    response = getattr(e, "response", None)
    if response is None:
        response = getattr(getattr(e, "_http_error", None), "response", None)
    return response


def _header_seconds(e: BaseException) -> float | None:
    headers = getattr(_response(e), "headers", None)
    if not headers:
        return None
    try:
        return float(headers.get("Retry-After"))
    except (TypeError, ValueError):
        return None


def retry_after(exc: BaseException | None) -> float | None:
    """The Retry-After header (seconds) of the exception's or its cause's response."""
    for e in _chain(exc):
        seconds = _header_seconds(e)
        if seconds is not None:
            return seconds
    return None


def _is_ratelimit(exc: BaseException | None) -> bool:
    if http_status(exc) == 429:
        return True
    return any("RateLimit" in type(e).__name__ for e in _chain(exc))


def _is_timeout(exc: BaseException | None) -> bool:
    return any(isinstance(e, TimeoutError) or "Timeout" in type(e).__name__
               for e in _chain(exc))


def _is_empty(result: object) -> bool:
    if result is None:
        return True
    if isinstance(result, tuple) and result:
        return _is_empty(result[0])
    if getattr(result, "empty", None) is True:
        return True
    try:
        return len(result) == 0
    except TypeError:
        return False


def outcome_of(exc: BaseException | None, result: object, *, late: bool) -> str:
    """One of event_catalogue.CALL_OUTCOMES; first matching rule wins."""
    if _is_ratelimit(exc):
        return "ratelimited"
    if late or _is_timeout(exc):
        return "timeout"
    if exc is not None:
        return "error"
    return "empty" if _is_empty(result) else "ok"


def emit_call(provider: str, kind: str, symbols: int, started: float,
              outcome: str, status: int | None) -> None:
    events.emit("provider.call", provider=provider, kind=kind, symbols=int(symbols),
                latency_ms=round((time.monotonic() - started) * 1000.0, 1),
                outcome=outcome, http_status=status)


def emit_ratelimit(service: str, endpoint: str, retry_after_s: float | None) -> None:
    events.emit("ratelimit.hit", service=service, endpoint=endpoint,
                retry_after_s=retry_after_s)
