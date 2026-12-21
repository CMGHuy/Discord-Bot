"""v172: GET /api/v1/equity/candles -- the Dashboard's equity candlestick chart.

Candles are built on request from raw rows (spec v172, approach A):
- `basis=mtm` (default): `equity_samples` rows, live and backfill for 1D/1W,
  live only for 1H/4H (intraday history starts at deploy, by design);
- `basis=realized`: one step per realized leg of the main book
  (`swingbot.core.tracking.equity.realized_legs`), never the samples.
Bucketing (Berlin weekdays 08-22), flat fill and `change` live in `swingbot.core.tracking.equity_candles`.
`limit` keeps the most recent candles after `change` is computed over the
whole series, so the first returned candle still compares with its real
predecessor. `currency_symbol` is `config.CURRENCY_SYMBOL`, the symbol the
Dashboard already shows (no ISO code exists in config).

v181 § 6: `before=<t>` pages older history. It accepts exactly the `t` the
endpoint emits for that `tf` (`equity_candles.parse_bucket_label`) and keeps
candles whose bucket starts strictly before it, compared as instants. The
full series is built and `change`d first, then filtered and sliced, so a
page's `o`/`change` are the full-history values; `has_more` says whether
the slice cut older candles. Paging at the database is out of scope.

v250 § B5/B7.4: the built series (before `fill_flat`) is memoised in-process,
bounded to the 32 most recently used keys. `basis=mtm` keys on
`fingerprints.equity_samples_fp` over the sources the timeframe reads (the
table is not append-only); `basis=realized` on the closed-book and account
fingerprints plus the trades version and NOTIFY generation, which cover open
trades' banked legs. The key is read before the build, and a realized miss
reads its trades past the v218 store snapshot (`store_snapshot.read_direct()`;
the mtm build never reads it), so a write during a build can only make the
stored series newer than its key, never older.
`fill_flat(now)`, paging and `as_of` run per request after the memo.
`ADMIN_PREBUILT_VIEWS=off` bypasses it (V250-18), and so does a key that cannot be
read (final fix F5: built and served as in Phase A, never a 500). The realized key
stays on the trades version and generation: a banked leg's amount reads the open
trade's `shares`, which the `open_trades` fingerprint does not cover.
"""
from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from datetime import datetime, timezone

from flask import jsonify, request

from swingbot import config
from swingbot.core.analytics import fingerprints
from swingbot.core.db.repositories.equity_samples import equity_samples_repo
from swingbot.core.db.repositories.trades import trades_repo
from swingbot.core.infra import store_generation, store_snapshot
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.tracking import equity, equity_candles

from . import ApiError, api_v1, iso, money
from .auth import require_auth
from .read_scope import read_scope

log = logging.getLogger(__name__)

DEFAULT_LIMIT = 120
MAX_LIMIT = 500
BASES = ("mtm", "realized")
_INTRADAY = ("1H", "4H")
_CANDLE_MEMO_SIZE = 32
_CANDLE_MEMO: OrderedDict[tuple, tuple[dict, ...]] = OrderedDict()
_CANDLE_LOCK = threading.Lock()


def reset_candle_memo() -> None:
    with _CANDLE_LOCK:
        _CANDLE_MEMO.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _choice(name: str, allowed: tuple[str, ...], default: str) -> str:
    raw = request.args.get(name)
    if raw is None:
        return default
    if raw not in allowed:
        raise ApiError("invalid", f"{name} must be one of {', '.join(allowed)}", 400)
    return raw


def _limit() -> int:
    raw = request.args.get("limit")
    if raw is None:
        return DEFAULT_LIMIT
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 0
    if not 1 <= value <= MAX_LIMIT:
        raise ApiError("invalid", f"limit must be one of 1..{MAX_LIMIT}", 400)
    return value


def _before(tf: str) -> datetime | None:
    raw = request.args.get("before")
    if raw is None:
        return None
    try:
        return equity_candles.parse_bucket_label(raw, tf)
    except ValueError:
        form = "an ISO datetime with offset" if tf in _INTRADAY else "an ISO date"
        raise ApiError("invalid", f"before must be {form}, the t of a {tf} candle",
                       400) from None


def _page(candles: list[dict], tf: str, before: datetime | None,
          limit: int) -> tuple[list[dict], bool]:
    """The newest `limit` candles older than `before` (all when None), and
    whether older ones remain. Instants, not wall clock: same-zone aware
    datetimes ignore `fold`, which would merge the two fall-back hours."""
    if before is not None:
        cutoff = before.timestamp()
        candles = [c for c in candles
                   if equity_candles.parse_bucket_label(c["t"], tf).timestamp() < cutoff]
    return candles[-limit:], len(candles) > limit


def _sources(tf: str) -> tuple[str, ...]:
    return ("live",) if tf in _INTRADAY else ("live", "backfill")


def _mtm(tf: str) -> list[dict]:
    return equity_candles.mtm_candles(equity_samples_repo().list_rows(sources=_sources(tf)), tf)


def _realized(tf: str) -> list[dict]:
    from swingbot.core.tracking.performance import TradeLog
    trades = TradeLog().get_trades(status=None, limit=None, sort_by="opened_at") or []
    # In the account currency, leg by leg, exactly as the Realised card sums it.
    legs = equity.realized_legs(trades, convert=money.to_account_currency)
    return equity_candles.realized_candles(legs, equity.starting_balance(), tf)


def _candle_memo_key(tf: str, basis: str) -> tuple:
    if basis == "mtm":
        return ("mtm", tf, fingerprints.equity_samples_fp(_sources(tf)))
    live = fingerprints.read_all()
    return ("realized", tf, live["trades"], live["account"],
            *trades_repo().version(), store_generation.generation("trades"))


def _built_candles(tf: str, basis: str) -> list[dict]:
    """The built series before flat fill, memoised under `_candle_memo_key`."""
    build = _mtm if basis == "mtm" else _realized
    if not fingerprints.prebuilt_on():
        return build(tf)
    try:
        key = _candle_memo_key(tf, basis)
    except Exception as exc:  # noqa: BLE001 - an unreadable key bypasses the memo, as Phase A serves
        swallowed(log, "ops.admin.equity.candle_key", exc)
        return build(tf)
    with _CANDLE_LOCK:
        hit = _CANDLE_MEMO.get(key)
        if hit is not None:                   # an empty series is a stored (), still a hit
            _CANDLE_MEMO.move_to_end(key)
            return list(hit)
    if basis == "realized":
        store_snapshot.read_direct()          # never file an older snapshot book under this key
    candles = build(tf)                       # outside the lock: never blocks another hit
    with _CANDLE_LOCK:
        _CANDLE_MEMO[key] = tuple(candles)
        _CANDLE_MEMO.move_to_end(key)
        while len(_CANDLE_MEMO) > _CANDLE_MEMO_SIZE:
            _CANDLE_MEMO.popitem(last=False)
    return candles


@api_v1.route("/equity/candles", methods=["GET"])
@require_auth
@read_scope
def equity_candles_view():
    tf = _choice("tf", equity_candles.TIMEFRAMES, "1D")
    basis = _choice("basis", BASES, "mtm")
    limit = _limit()
    before = _before(tf)
    candles = equity_candles.fill_flat(_built_candles(tf, basis), tf, _now())
    page, has_more = _page(candles, tf, before, limit)
    return jsonify({
        "tf": tf,
        "basis": basis,
        "currency_symbol": config.CURRENCY_SYMBOL,
        "candles": page,
        "has_more": has_more,
        "recording_since": iso(equity_samples_repo().earliest_at("live")),
        "as_of": iso(_now()),
    })
