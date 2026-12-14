"""v267 spec § 6: replay the pending RTH counterfactuals once per completed session.

The first cycle after each close runs
``analytics.rth_counterfactual.run_pending``, which writes the walks that
terminated. It is skipped while a scan runs. The guard is process memory and
the run is idempotent, so a restart only repeats harmless work.

Rows are written once, so the replay also waits ``SETTLE`` after the close:
provider requests end ``SIP_DELAY`` in the past, and an earlier run could
judge today's bar without the session's last minutes.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from swingbot.core.analytics import rth_counterfactual
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market import session
from swingbot.core.marketdata.providers import router
from swingbot.core.marketdata.providers.base import SIP_DELAY
from swingbot.core.marketdata.shared.kinds import Asker
from swingbot.refresher.benchmarks import last_completed_session

if TYPE_CHECKING:
    from swingbot.refresher.loop import CycleContext

log = logging.getLogger(__name__)

RETRY_S = 900
SETTLE = SIP_DELAY + timedelta(minutes=4)   # wait after the close for the final bar

_done_for: date | None = None          # the last session whose replay finished
_last_try: datetime | None = None


def reset_state() -> None:
    """Test seam: forget the process-memory guard."""
    global _done_for, _last_try
    _done_for = None
    _last_try = None


def rth_cf_step(ctx: CycleContext) -> None:
    try:
        _run(ctx)
    except Exception as exc:  # noqa: BLE001 - a missed replay never fails the cycle
        swallowed(log, "ops.refresher.rth_cf", exc, "rth counterfactual step failed: %s", exc,
                  level=logging.WARNING)


def _run(ctx: CycleContext) -> None:
    global _done_for, _last_try
    if ctx.scan_running or ctx.now - session.last_regular_close(ctx.now) < SETTLE:
        return
    session_day = last_completed_session(ctx.now)
    if _done_for is not None and _done_for >= session_day:
        return
    if _last_try is not None and (ctx.now - _last_try).total_seconds() < RETRY_S:
        return
    _last_try = ctx.now
    with router.asker_scope(Asker.ADMIN_REFRESH):
        written = rth_counterfactual.run_pending(ctx.now)
    _done_for = session_day
    log.info("rth counterfactual: %d row(s) written after the %s close", written, session_day)
