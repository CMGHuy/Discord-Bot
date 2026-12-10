"""The shared market-data layer's own tiny, fail-fast connection pool (v171 D1).

The layer never borrows the main pool: a cache read, lease or budget take must
cost at most ``MARKETDATA_PG_TIMEOUT_MS`` and must fail open, so it runs on this
separate engine with ``statement_timeout``/``lock_timeout`` set per connection,
autocommit (one statement per call, no transaction held) and no pre-ping.

Pool sizes come per role from the ``MARKETDATA_PG_POOL_*`` keys (bot 2+3, admin
1+3, refresher 1+1, spawned workers 1+1 by default; the role is
``config.PROCESS_ROLE``, unset = bot). A busy pool queues for its own wait
(``MARKETDATA_PG_POOL_TIMEOUT_MS``, 1000 ms) instead of failing open. Both are
restart-only; the bot checks the sum at startup (``check_connection_budget``,
V260-11). Opened lazily.

After a refused connect the engine backs off for ``_DOWN_BACKOFF_S`` and raises
``DatabaseUnavailable`` at once, so a down database costs one connect timeout,
not one per call. Nothing outside ``swingbot/core/db`` imports this module's
SQLAlchemy objects: callers only enter ``side_connection()`` and pass the
``conn`` back to the repository.

v262: md_loop's budget executor (``md_loop.MD_BUDGET_THREADS`` = 2 threads)
draws on this same role-sized pool -- it opens no pool of its own, so
``connection_budget`` counts it already. ``checkout_timeout_s()`` is how long
md_loop lets one budget take run before it counts as a denial.
"""
from __future__ import annotations

import logging
import multiprocessing
import threading
import time
from contextlib import contextmanager
from typing import Callable, Iterator

import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from swingbot import config
from swingbot.core.db import engine as _main_engine
from swingbot.core.db.engine import DatabaseUnavailable
from swingbot.core.infra.swallowed import swallowed

log = logging.getLogger(__name__)

MAIN_POOL_PER_PROCESS = _main_engine._POOL_SIZE + _main_engine._MAX_OVERFLOW
_BUDGET_SHARE = 0.8
_CONTAINER_ROLES = ("bot", "admin", "refresher")
_ASSUMPTION = "assumes bot, admin and refresher read the same .env"
_CONNECT_TIMEOUT_S = 2
_DOWN_BACKOFF_S = 30.0

_engine: Engine | None = None
_engine_sig: tuple | None = None
_down_until = 0.0
_lock = threading.Lock()


ROLE_KEYS = {"bot": "BOT", "admin": "ADMIN", "refresher": "REFRESHER", "worker": "WORKER"}


def role_limits(role: str) -> tuple[int, int]:
    """``(pool_size, max_overflow)`` for a role; an unknown role (incl. local) sizes like the bot."""
    key = ROLE_KEYS.get(str(role), "BOT")
    return (int(getattr(config, f"MARKETDATA_PG_POOL_{key}_SIZE")),
            int(getattr(config, f"MARKETDATA_PG_POOL_{key}_OVERFLOW")))


def pool_limits() -> tuple[int, int]:
    """This process's ``(pool_size, max_overflow)``: worker sizes in a spawned worker, else its role's."""
    if multiprocessing.parent_process() is not None:
        return role_limits("worker")
    return role_limits(getattr(config, "PROCESS_ROLE", "local"))


def checkout_timeout_s() -> float:
    """The longest one healthy side-pool call takes: pool wait + connect + one statement.

    v262: md_loop runs ``budget.take`` on its two-thread executor and counts a
    take slower than this as a denial for that one request.
    """
    pool_ms = float(config.MARKETDATA_PG_POOL_TIMEOUT_MS)
    statement_ms = float(config.MARKETDATA_PG_TIMEOUT_MS)
    return (pool_ms + statement_ms) / 1000.0 + _CONNECT_TIMEOUT_S


def connection_budget(scan_workers: int) -> int:
    """Worst-case Postgres connections: three main engines, every container's side pool and
    ``scan_workers + 1`` spawned workers' side pools."""
    containers = sum(sum(role_limits(r)) for r in _CONTAINER_ROLES)
    workers = (scan_workers + 1) * sum(role_limits("worker"))
    return 3 * MAIN_POOL_PER_PROCESS + containers + workers


def check_connection_budget(show_max_connections: Callable[[], int], *, scan_workers: int) -> bool:
    """Log whether the budget fits in 80 % of ``max_connections``; True when it does not."""
    budget = connection_budget(scan_workers)
    try:
        max_connections = int(show_max_connections())
    except Exception as exc:
        swallowed(log, "ops.side_engine_budget", exc,
                  "Postgres connection budget not checked: %s", exc)
        return False
    if budget > _BUDGET_SHARE * max_connections:
        log.warning("Postgres connection budget %d exceeds 80%% of max_connections %d "
                    "(main engines + side pools for every role, %d scan workers; %s)",
                    budget, max_connections, scan_workers, _ASSUMPTION)
        return True
    log.info("Postgres connection budget %d within 80%% of max_connections %d (%s)",
             budget, max_connections, _ASSUMPTION)
    return False


def _url() -> str:
    url = (config.DATABASE_URL or "").strip()
    if not url:
        raise DatabaseUnavailable("DATABASE_URL is not set")
    if not url.startswith("postgresql+psycopg://"):
        raise DatabaseUnavailable("DATABASE_URL must start with postgresql+psycopg://")
    return url


def _build(url: str, ms: int, size: int, overflow: int, pool_timeout_ms: int) -> Engine:
    return create_engine(
        url, pool_size=size, max_overflow=overflow,
        # v260: a busy pool queues this long (MARKETDATA_PG_POOL_TIMEOUT_MS), then raises sa.exc.TimeoutError
        pool_timeout=pool_timeout_ms / 1000.0,
        pool_pre_ping=False,                   # one statement per cache hit, no ping
        pool_recycle=300, isolation_level="AUTOCOMMIT", future=True,
        connect_args={"connect_timeout": _CONNECT_TIMEOUT_S,
                      "options": f"-c statement_timeout={ms} -c lock_timeout={ms}"})


def _get() -> Engine:
    """The engine for the current (url, statement timeout); rebuilt when either changes.

    Pool sizes and the pool wait are restart-only (read at build).
    """
    global _engine, _engine_sig
    url = _url()
    ms = int(config.MARKETDATA_PG_TIMEOUT_MS)
    sig = (url, ms)
    with _lock:
        if _engine is None or _engine_sig != sig:
            if _engine is not None:
                _engine.dispose()
            _engine = _build(url, ms, *pool_limits(), int(config.MARKETDATA_PG_POOL_TIMEOUT_MS))
            _engine_sig = sig
        return _engine


@contextmanager
def side_connection() -> Iterator[sa.Connection]:
    """An autocommit connection with the layer's statement timeout; fails fast when down.

    Only the connect is guarded: a statement error propagates to the caller,
    which fails open. A pool wait past MARKETDATA_PG_POOL_TIMEOUT_MS raises
    sqlalchemy.exc.TimeoutError and does not start the down back-off -- the
    database is up, only busy.
    """
    global _down_until
    if time.monotonic() < _down_until:
        raise DatabaseUnavailable("side engine backing off")
    engine = _get()
    try:
        conn = engine.connect()
    except (sa.exc.OperationalError, sa.exc.InterfaceError):
        _down_until = time.monotonic() + _DOWN_BACKOFF_S
        raise
    with conn:
        yield conn


def reset() -> None:
    """Dispose the engine and forget the back-off (tests, config reload)."""
    global _engine, _engine_sig, _down_until
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _engine_sig = None
        _down_until = 0.0
