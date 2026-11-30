"""v250 V250-6 (spec § A4, § B6): one build per identical analytics request.

Concurrent requests with one key (endpoint + normalised query + principal) wait for
the first request's build. A failed build releases the key and raises to every
waiter; failures are never cached and a finished flight is forgotten at once, so
this coalesces, it does not cache. At most MAX_COLD_BUILDS builds run at once, so
cold builds never hold all eight request threads (deploy/gunicorn.conf.py); a
request that cannot start its build, or whose wait does not end, within WAIT_S
gets 503 ``busy`` with ``Retry-After``. /risk's ``_cached`` was the starting shape.

Order: ``@api_v1.route`` / ``@require_auth`` / (``@conditional``) / ``@flight`` /
``@read_scope``; only the leader opens the read scope, and ``functools.wraps``
carries READ_SCOPE_ATTR and SINGLE_FLIGHT_ATTR out to the registered view."""
from __future__ import annotations

import copy
import functools
import threading
from typing import Callable, TypeVar

from flask import current_app, request

from . import ApiError
from .conditional import _principal, normalised_query

T = TypeVar("T")

MAX_COLD_BUILDS = 2
WAIT_S = 25.0
RETRY_AFTER_S = 5
SINGLE_FLIGHT_ATTR = "__single_flight__"


class Busy(ApiError):
    """503 ``busy``: no build slot freed, or the leader's build outlasted WAIT_S."""

    def __init__(self) -> None:
        super().__init__("busy", "this view is being built for other requests; retry shortly",
                         503, headers={"Retry-After": str(RETRY_AFTER_S)})


class _Flight:
    def __init__(self) -> None:
        self.done = threading.Event()
        self.value = None
        self.error: BaseException | None = None
        self.waiters = 0


_lock = threading.Lock()
_inflight: dict[str, _Flight] = {}
_slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)


def reset() -> None:
    """Forget every flight and free every slot (tests)."""
    global _slots
    with _lock:
        _inflight.clear()
        _slots = threading.BoundedSemaphore(MAX_COLD_BUILDS)


def _join(key: str) -> tuple[_Flight, bool]:
    """The key's flight and whether this caller leads it."""
    with _lock:
        flight = _inflight.get(key)
        if flight is not None:
            flight.waiters += 1
            return flight, False
        flight = _inflight[key] = _Flight()
        return flight, True


def _wait(flight: _Flight):
    if not flight.done.wait(WAIT_S):
        raise Busy()
    if flight.error is not None:
        raise flight.error
    return copy.deepcopy(flight.value)


def _lead(key: str, flight: _Flight, compute: Callable[[], T]) -> T:
    slots = _slots
    try:
        if not slots.acquire(timeout=WAIT_S):
            raise Busy()
        try:
            value = compute()
        finally:
            slots.release()
        flight.value = copy.deepcopy(value)
        return value
    except BaseException as exc:
        flight.error = exc
        raise
    finally:
        with _lock:
            _inflight.pop(key, None)
        flight.done.set()


def run(key: str, compute: Callable[[], T]) -> T:
    """``compute()`` once for every concurrent caller of ``key``."""
    flight, leader = _join(key)
    return _lead(key, flight, compute) if leader else _wait(flight)


def request_key() -> str:
    return f"{request.endpoint}?{normalised_query(request.args)}#{_principal()!r}"


def _frozen(view, args, kwargs) -> tuple[bytes, int, list[tuple[str, str]]]:
    response = current_app.make_response(view(*args, **kwargs))
    headers = [(k, v) for k, v in response.headers.items() if k.lower() != "content-length"]
    return response.get_data(), response.status_code, headers


def flight(view):
    """Run ``view`` through ``run(request_key(), ...)``; every caller gets a fresh response."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        data, status, headers = run(request_key(), lambda: _frozen(view, args, kwargs))
        return current_app.response_class(data, status=status, headers=headers)

    setattr(wrapper, SINGLE_FLIGHT_ATTR, True)
    return wrapper
