"""v262: the effective MARKETDATA_ASYNC mode.

`shadow` and `on` put async Alpaca requests on the network; each must take a
token from the shared Postgres budget first, and that budget is enforced only
with MARKETDATA_LAYER=on (budget.py: `take` answers True otherwise). So a
non-`on` layer refuses both: one ERROR per (mode, layer) pair, then `off`.
Read at call time, so a SIGHUP reload applies on the next call.
"""
from __future__ import annotations

import logging

from swingbot import config

log = logging.getLogger(__name__)

MODES = ("off", "shadow", "on")
_warned: set = set()


def effective_mode() -> str:
    mode = str(getattr(config, "MARKETDATA_ASYNC", "off")).lower()
    if mode not in MODES or mode == "off":
        return "off"
    layer = getattr(config, "MARKETDATA_LAYER", "off")
    if layer == "on":
        _warned.clear()
        return mode
    if (mode, layer) not in _warned:
        _warned.add((mode, layer))
        log.error("MARKETDATA_ASYNC=%s refused: MARKETDATA_LAYER=%s, and the shared budget is "
                  "enforced only with MARKETDATA_LAYER=on -- running 'off'", mode, layer)
    return "off"


def reset_warned() -> None:
    """Tests: forget which refusals were already logged."""
    _warned.clear()
