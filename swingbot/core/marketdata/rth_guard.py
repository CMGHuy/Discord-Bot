"""v266 RTH guard: rebuild a day's bar from 30-minute bins and compare it with
the provider's daily bar, so a daily bar carrying overnight or evening prints
never reaches the alpaca-all cache.

The guard asks attribution, not reconstruction (spec section 3): SIP daily
bars cannot be rebuilt exactly from bins (official open and close, volume the
bins exclude), so a field is held only when prints from outside its baseline
window explain its discrepancy (attribute_bar, ATTRIBUTION_SPANS); any other
discrepancy is unexplained: logged and counted, never held. A High or Low is
explained only by a span whose own extreme it equals: a leaked bar carries the
night's extreme, while a night that merely traded further proves nothing (it
held three correct bars on 2026-12-14). A held bar may still be released by
``confirm``, another provider's bar for that day that agrees on every held field.

The rth rebuild keeps the bin stamped at the official close (16:00, 13:00 on
an early close): its Open is the closing-cross print, where ETFs often set
their extreme. base.to_yf_hourly drops that bin (between_time 09:30-15:59),
so it is never used here. The windows also serve measurement
(scripts/ops/rth_guard_check.py) and name how a provider bucketed its prints.

This module imports only pandas, the stdlib and session names that exist on
the image deployed before v266, so the check script runs before the deploy.
The screen (screen_new_bars) lives below the rules; its default fetch is
router.halfhour_bins, imported lazily.
The write path (screen_write) also re-screens rewritten cached bars, all or nothing."""
from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import pandas as pd

from swingbot.core.market.session import (
    NYSE_HOLIDAYS, RTH_OPEN, TAPE_CLOSE, TAPE_OPEN, US_MARKET_TZ, now_et, session_close)

log = logging.getLogger(__name__)

TICK = 0.01
PRICE_TOL_PCT = 0.0005
VOLUME_TOL_PCT = 0.02
WINDOWS = ("rth", "extended", "calendar", "trade_date")
FIELDS = ("Open", "High", "Low", "Close", "Volume")

_MIDNIGHT = dt.time(0, 0)
#: window -> (start day offset, start time, end day offset, end time), New York
#: wall clock relative to ``day``; start inclusive, end exclusive.
_SPANS = {
    "extended": (0, TAPE_OPEN, 0, TAPE_CLOSE),
    "calendar": (0, _MIDNIGHT, 1, _MIDNIGHT),
    "trade_date": (-1, TAPE_CLOSE, 0, TAPE_CLOSE),
}
#: Wall-clock shift that puts every bin of a window on its day's date when
#: grouping (trade_date: 20:00 the evening before belongs to the next day).
_GROUP_SHIFT = {"trade_date": pd.Timedelta(hours=4)}


def _is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def _check_window(window: str) -> None:
    if window not in WINDOWS:
        raise ValueError(f"unknown rth_guard window {window!r}; expected one of {WINDOWS}")


def price_tolerance(price: float) -> float:
    """One tick or 0.05 % of the price, whichever is larger."""
    return max(TICK, PRICE_TOL_PCT * abs(float(price)))


def _wall(bins: pd.DataFrame) -> pd.DatetimeIndex:
    """The bins' stamps as naive New York wall-clock times (DST-safe)."""
    idx = pd.DatetimeIndex(bins.index)
    return idx.tz_convert(US_MARKET_TZ).tz_localize(None) if idx.tz is not None else idx


def _at(day: dt.date, offset: int, t: dt.time) -> pd.Timestamp:
    return pd.Timestamp(dt.datetime.combine(day + dt.timedelta(days=offset), t))


def _ohlcv(frame: pd.DataFrame) -> dict[str, float] | None:
    if frame.empty:
        return None
    return {"Open": float(frame["Open"].iloc[0]), "High": float(frame["High"].max()),
            "Low": float(frame["Low"].min()), "Close": float(frame["Close"].iloc[-1]),
            "Volume": float(frame["Volume"].sum())}


def _rebuild_rth(frame: pd.DataFrame, wall: pd.DatetimeIndex, day: dt.date) -> dict[str, float] | None:
    close_at = _at(day, 0, session_close(day))
    body = frame.loc[(wall >= _at(day, 0, RTH_OPEN)) & (wall < close_at)]
    if body.empty:
        return None
    cross = frame.loc[wall == close_at]
    close = float(cross["Open"].iloc[0]) if not cross.empty else float(body["Close"].iloc[-1])
    return {"Open": float(body["Open"].iloc[0]),
            "High": max(float(body["High"].max()), close),
            "Low": min(float(body["Low"].min()), close),
            "Close": close,
            "Volume": float(body["Volume"].sum()) + float(cross["Volume"].sum())}


def rebuild_bar(bins: pd.DataFrame, day: dt.date, *, window: str = "rth") -> dict[str, float] | None:
    """``day``'s bar rebuilt from 30-minute ``bins`` in ``window``; None when the
    window holds no bin (rth: no bin from 09:30 to the close)."""
    _check_window(window)
    if bins is None or bins.empty:
        return None
    frame = bins.sort_index()
    wall = _wall(frame)
    if window == "rth":
        return _rebuild_rth(frame, wall, day)
    d0, t0, d1, t1 = _SPANS[window]
    return _ohlcv(frame.loc[(wall >= _at(day, d0, t0)) & (wall < _at(day, d1, t1))])


def _off(field: str, provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> bool:
    want, got = float(rebuilt[field]), float(provider[field])
    tol = VOLUME_TOL_PCT * abs(want) if field == "Volume" else price_tolerance(want)
    return not abs(got - want) <= tol          # NaN on either side fails


def compare_bar(provider: Mapping[str, float], rebuilt: Mapping[str, float]) -> tuple[str, ...]:
    """Exact compare: the fields of ``provider`` outside tolerance of ``rebuilt``,
    in FIELDS order. Measurement only (bucketing, the check script's per-field
    windows); the guard attributes instead (attribute_bar, below)."""
    return tuple(field for field in FIELDS if _off(field, provider, rebuilt))


def _frame(rows: dict) -> pd.DataFrame:
    return pd.DataFrame(list(rows.values()), index=pd.DatetimeIndex(list(rows), name="Date"),
                        columns=list(FIELDS), dtype="float64").sort_index()


def rebuild_frame(bins: pd.DataFrame, *, window: str = "rth") -> pd.DataFrame:
    """One rebuilt row per trading day the bins reach, naive Date index."""
    _check_window(window)
    if bins is None or bins.empty:
        return _frame({})
    frame = bins.sort_index()
    keys = (_wall(frame) + _GROUP_SHIFT.get(window, pd.Timedelta(0))).normalize()
    rows = {}
    for key, group in frame.groupby(keys):
        day = key.date()
        bar = rebuild_bar(group, day, window=window) if _is_trading_day(day) else None
        if bar is not None:
            rows[pd.Timestamp(day)] = bar
    return _frame(rows)


def bucketing(provider: Mapping[str, float], bins: pd.DataFrame, day: dt.date) -> str:
    """The first window (WINDOWS order) whose rebuild explains ``provider``
    exactly (compare_bar), else "unexplained"."""
    for window in WINDOWS:
        rebuilt = rebuild_bar(bins, day, window=window)
        if rebuilt is not None and not compare_bar(provider, rebuilt):
            return window
    return "unexplained"


#: --- the guard: attribute each field's discrepancy (V266-7b) ------------------------------

HELD = "held"
UNEXPLAINED = "unexplained"
#: Volume is held only past this surplus over the 04:00-20:00 sum (and past half
#: the 20:00-04:00 bins' volume, which must carry the surplus).
VOLUME_HOLD_PCT = 0.05
#: field -> the spans whose prints, when one of them explains the field's
#: discrepancy, hold the bar. A span is (start day offset, start time, end day
#: offset, end time), New York wall clock relative to the day; start inclusive,
#: end exclusive. High, Low and Volume take both spans outside 04:00-20:00
#: because Alpaca's bucketing is unmeasured (spec section 3).
_TRADE_DATE_NIGHT = (-1, TAPE_CLOSE, 0, TAPE_OPEN)    # 20:00 the evening before -> 04:00
_SAME_DAY_EVENING = (0, TAPE_CLOSE, 1, _MIDNIGHT)     # the calendar day's own 20:00-24:00
ATTRIBUTION_SPANS = {
    "Open": ((-1, TAPE_CLOSE, 0, RTH_OPEN),),         # overnight and premarket
    "High": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
    "Low": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
    "Close": (_SAME_DAY_EVENING,),                    # after 20:00: a calendar-day late print
    "Volume": (_TRADE_DATE_NIGHT, _SAME_DAY_EVENING),
}


def guard_bar(bins: pd.DataFrame, day: dt.date) -> dict[str, float] | None:
    """The baseline bar for ``day``: the rth rebuild with Volume summed over
    04:00-20:00 (today's SIP basis). None without a regular-session bin. Its
    Close is the approximate close (the cross print), the value the rebuild
    kill switch falls back to."""
    rth = rebuild_bar(bins, day)
    if rth is None:
        return None
    return {**rth, "Volume": rebuild_bar(bins, day, window="extended")["Volume"]}


def _in_range(value: float, low: float, high: float) -> bool:
    return low - price_tolerance(low) <= value <= high + price_tolerance(high)


def close_in_range(close: float, reference: Mapping[str, float]) -> bool:
    """True when ``close`` lies inside the reference bar's Low-High range, each
    edge widened by its price tolerance. NaN is never in range."""
    return _in_range(float(close), float(reference["Low"]), float(reference["High"]))


def _offset(t: dt.time) -> pd.Timedelta:
    return pd.Timedelta(hours=t.hour, minutes=t.minute)


def _keyed(frame: pd.DataFrame, keys: pd.DatetimeIndex, mask, keep: str) -> pd.DataFrame:
    """One row per key among the masked rows of the sorted ``frame``: the
    first (keep="first") or the last (keep="last"), indexed by its key."""
    sub, k = frame.loc[mask], keys[mask]
    pick = ~k.duplicated(keep=keep)
    out = sub.loc[pick]
    out.index = k[pick]
    return out


def guard_frame(bins: pd.DataFrame | None) -> pd.DataFrame:
    """guard_bar for every trading day the bins reach, in one vectorised pass:
    naive ``Date`` index, FIELDS columns, a row only for a day with a
    regular-session bin. Equal to guard_bar(bins, day) day by day (finite
    bins); the rebuild kill switch runs it over years of bins, where one
    guard_bar call per day is too slow."""
    if bins is None or bins.empty:
        return _frame({})
    frame = bins.sort_index()
    wall = _wall(frame)
    days = wall.normalize()
    tod = wall - days
    closes = {d: _offset(session_close(d.date())) for d in days.unique()}
    close_at = pd.TimedeltaIndex(days.map(closes))
    body = (tod >= _offset(RTH_OPEN)) & (tod < close_at)
    extended = (tod >= _offset(TAPE_OPEN)) & (tod < _offset(TAPE_CLOSE))
    grouped = frame.loc[body].groupby(days[body])
    out = pd.DataFrame({"Open": _keyed(frame, days, body, "first")["Open"],
                        "High": grouped["High"].max(), "Low": grouped["Low"].min()})
    last = _keyed(frame, days, body, "last")["Close"]
    cross = _keyed(frame, days, tod == close_at, "first")["Open"].reindex(out.index)
    close = cross.where(cross.notna(), last)
    out["High"] = out["High"].where(out["High"] >= close, close)
    out["Low"] = out["Low"].where(out["Low"] <= close, close)
    out["Close"] = close
    out["Volume"] = frame.loc[extended].groupby(days[extended])["Volume"].sum().reindex(out.index)
    out = out.loc[[_is_trading_day(d.date()) for d in out.index], list(FIELDS)].astype("float64")
    out.index = pd.DatetimeIndex(out.index, name="Date")
    return out


def _span(frame: pd.DataFrame, day: dt.date, span: tuple) -> pd.DataFrame:
    d0, t0, d1, t1 = span
    wall = _wall(frame)
    return frame.loc[(wall >= _at(day, d0, t0)) & (wall < _at(day, d1, t1))]


def _traded_at(value: float, outside: pd.DataFrame) -> bool:
    """Some bin of ``outside`` traded at ``value``, within tolerance (NaN never)."""
    tol = price_tolerance(value)
    return bool(((outside["Low"] - tol <= value) & (value <= outside["High"] + tol)).any())


def _open_verdict(value, reference, frame, day, outside: list) -> str | None:
    wall = _wall(frame)
    body = frame.loc[(wall >= _at(day, 0, RTH_OPEN)) & (wall < _at(day, 0, session_close(day)))]
    first = body.iloc[0]
    if _in_range(value, float(first["Low"]), float(first["High"])):
        return None
    return HELD if any(_traded_at(value, span) for span in outside) else UNEXPLAINED


def _at_extreme(value: float, extreme: float) -> bool:
    """``value`` is the span's extreme, within tolerance (an empty span's NaN never is)."""
    return abs(value - float(extreme)) <= price_tolerance(value)


def _high_verdict(value, reference, frame, day, outside) -> str | None:
    high = float(reference["High"])
    if abs(value - high) <= price_tolerance(high):
        return None
    leaked = value > high and any(_at_extreme(value, span["High"].max()) for span in outside)
    return HELD if leaked else UNEXPLAINED


def _low_verdict(value, reference, frame, day, outside) -> str | None:
    low = float(reference["Low"])
    if abs(value - low) <= price_tolerance(low):
        return None
    leaked = value < low and any(_at_extreme(value, span["Low"].min()) for span in outside)
    return HELD if leaked else UNEXPLAINED


def _close_verdict(value, reference, frame, day, outside) -> str | None:
    if close_in_range(value, reference):
        return None
    return HELD if any(_traded_at(value, span) for span in outside) else UNEXPLAINED


def _volume_verdict(value, reference, frame, day, outside) -> str | None:
    base = float(reference["Volume"])
    if abs(value - base) <= VOLUME_TOL_PCT * abs(base):
        return None
    surplus = value - base
    nights = (float(span["Volume"].sum()) for span in outside)     # each span on its own
    held = any(surplus > max(VOLUME_HOLD_PCT * base, 0.5 * night) and night >= surplus
               for night in nights)
    return HELD if held else UNEXPLAINED


_VERDICTS = {"Open": _open_verdict, "High": _high_verdict, "Low": _low_verdict,
             "Close": _close_verdict, "Volume": _volume_verdict}


def attribute_bar(provider: Mapping[str, float], bins: pd.DataFrame,
                  day: dt.date) -> tuple[tuple[str, ...], tuple[str, ...]] | None:
    """``(held, unexplained)`` fields of ``provider``'s bar for ``day``, each in
    FIELDS order: held when prints from one of the field's ATTRIBUTION_SPANS
    explain its discrepancy, unexplained for any other discrepancy. None when
    ``bins`` hold no regular-session bin for ``day``."""
    reference = guard_bar(bins, day)
    if reference is None:
        return None
    frame = bins.sort_index()
    verdicts = {f: _VERDICTS[f](float(provider[f]), reference, frame, day,
                                [_span(frame, day, s) for s in ATTRIBUTION_SPANS[f]])
                for f in FIELDS}
    return (tuple(f for f in FIELDS if verdicts[f] == HELD),
            tuple(f for f in FIELDS if verdicts[f] == UNEXPLAINED))


#: --- v266 V266-8b: the screen the write path runs --------------------------------------

UNCHECKED_NO_PROVIDER = "no-provider"
UNCHECKED_FETCH_FAILED = "fetch-failed"


@dataclass(frozen=True)
class Mismatch:
    ticker: str
    day: dt.date
    fields: tuple[str, ...]


@dataclass(frozen=True, eq=False)       # holds a DataFrame: no field-wise ==
class GuardResult:
    kept: pd.DataFrame
    mismatches: tuple[Mismatch, ...] = ()       # held fields only: at most one day
    unchecked: str | None = None
    unexplained: tuple[Mismatch, ...] = ()      # logged and counted, never held
    confirmed: tuple[Mismatch, ...] = ()        # held fields a second provider agreed with: kept


#: (ticker, day, agrees) -> True when another provider's bar for the day satisfies
#: ``agrees``. The caller owns where that bar comes from; it is compared, never stored.
Confirm = Callable[[str, dt.date, Callable[[Mapping[str, float]], bool]], bool]


def _field_agrees(field: str, value: float, other: float) -> bool:
    tol = VOLUME_TOL_PCT * abs(other) if field == "Volume" else price_tolerance(other)
    return abs(value - other) <= tol        # NaN never agrees


def bars_agree(bar: Mapping[str, float], other: Mapping[str, float], fields: tuple[str, ...]) -> bool:
    """True when both bars hold the same value, within tolerance, in every one of ``fields``."""
    return all(f in other and _field_agrees(f, float(bar[f]), float(other[f])) for f in fields)


def _judge(ticker: str, bar: Mapping[str, float], bins: pd.DataFrame, day: dt.date,
           confirm: Confirm | None):
    """attribute_bar plus the second opinion: ``(held, unexplained, confirmed)``
    fields, or None without bins. Held fields move to ``confirmed`` together."""
    verdict = attribute_bar(bar, bins, day)
    if verdict is None:
        return None
    held, odd = verdict
    if held and confirm is not None and confirm(ticker, day, lambda other: bars_agree(bar, other, held)):
        return (), odd, held
    return held, odd, ()


def _default_fetch(tickers: list[str], start: dt.date, end: dt.date) -> dict | None:
    # Lazy: the rules above stay importable without the router (check script).
    from swingbot.core.marketdata.providers import router
    return router.halfhour_bins(tickers, start, end)


def _reach(now: dt.datetime) -> dt.date:
    """The oldest date the guard can check: Alpaca's intraday reach."""
    from swingbot.core.marketdata.providers.alpaca_provider import INTRADAY_DAYS
    return now_et(now).date() - dt.timedelta(days=INTRADAY_DAYS)


def _checkable_days(closed: pd.DataFrame, after, now: dt.datetime) -> list[dt.date]:
    if closed is None or closed.empty:
        return []
    idx = pd.DatetimeIndex(closed.index)
    mask = idx >= pd.Timestamp(_reach(now))
    if after is not None:
        mask &= idx > pd.Timestamp(after)
    return [ts.date() for ts in idx[mask]]


def _before(closed: pd.DataFrame, day: dt.date) -> pd.DataFrame:
    return closed.loc[pd.DatetimeIndex(closed.index) < pd.Timestamp(day)]


def _screen_days(ticker: str, closed: pd.DataFrame, bins: pd.DataFrame,
                 days: list[dt.date], confirm: Confirm | None = None) -> GuardResult:
    unexplained, confirmed = [], []
    for day in days:
        verdict = _judge(ticker, closed.loc[pd.Timestamp(day)], bins, day, confirm)
        if verdict is None:
            return GuardResult(kept=_before(closed, day), unchecked=UNCHECKED_FETCH_FAILED,
                               unexplained=tuple(unexplained), confirmed=tuple(confirmed))
        held, odd, agreed = verdict
        if odd:
            unexplained.append(Mismatch(ticker, day, odd))
        if agreed:
            confirmed.append(Mismatch(ticker, day, agreed))
        if held:
            return GuardResult(kept=_before(closed, day), mismatches=(Mismatch(ticker, day, held),),
                               unexplained=tuple(unexplained), confirmed=tuple(confirmed))
    return GuardResult(kept=closed, unexplained=tuple(unexplained), confirmed=tuple(confirmed))


def screen_new_bars(ticker: str, closed: pd.DataFrame, *, after: pd.Timestamp | None,
                    now: dt.datetime,
                    fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                    confirm: Confirm | None = None) -> GuardResult:
    """Screen the rows of ``closed`` dated after ``after`` by attribute_bar: the
    first day with a held field (or no bins) and every later row are held out
    of ``kept``, so the cache never gains a hole; unexplained fields are only
    reported, and a held day ``confirm`` agrees with is kept. Rows older than
    Alpaca's intraday reach pass unchecked."""
    days = _checkable_days(closed, after, now)
    if not days:
        return GuardResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], days[0], days[-1])
    if got is None:
        return GuardResult(kept=closed, unchecked=UNCHECKED_NO_PROVIDER)
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return GuardResult(kept=_before(closed, days[0]), unchecked=UNCHECKED_FETCH_FAILED)
    return _screen_days(ticker, closed, bins, days, confirm)


#: --- v266 V266-12: the write path's screen (rewritten bars, one fetch) -------------------

REWRITE_RTOL = 1e-9     # a cached bar is "rewritten" past float noise (the CSV round-trips exactly)


@dataclass(frozen=True, eq=False)       # holds a DataFrame: no field-wise ==
class RewriteResult(GuardResult):
    rewritten: int = 0      # changed cached bars screened; when kept is empty, all stay cached


def _rewritten_days(closed: pd.DataFrame, cached: pd.DataFrame | None, now: dt.datetime) -> list[dt.date]:
    """Days of ``closed`` already in ``cached``, inside the reach, whose OHLCV
    differ from the cached bar (unchanged bars are not re-screened)."""
    if closed is None or closed.empty or cached is None or cached.empty:
        return []
    common = closed.index.intersection(cached.index).sort_values()
    common = common[common >= pd.Timestamp(_reach(now))]
    if common.empty:
        return []
    new = closed.loc[common, list(FIELDS)].astype(float)
    old = cached.loc[common, list(FIELDS)].astype(float)
    same = ((new - old).abs() <= REWRITE_RTOL * (1.0 + old.abs())) | (new.isna() & old.isna())
    return [ts.date() for ts in common[~same.all(axis=1).to_numpy()]]


def _judge_rewrites(ticker: str, closed: pd.DataFrame, bins: pd.DataFrame, days: list[dt.date],
                    confirm: Confirm | None = None):
    """(held, unexplained, confirmed, unchecked) over the rewritten ``days``."""
    held, odd, confirmed, unchecked = [], [], [], None
    for day in days:
        verdict = _judge(ticker, closed.loc[pd.Timestamp(day)], bins, day, confirm)
        if verdict is None:
            unchecked = UNCHECKED_FETCH_FAILED
            continue
        hold, unexplained, agreed = verdict
        if unexplained:
            odd.append(Mismatch(ticker, day, unexplained))
        if hold:
            held.append(Mismatch(ticker, day, hold))
        if agreed:
            confirmed.append(Mismatch(ticker, day, agreed))
    return tuple(held), tuple(odd), tuple(confirmed), unchecked


def screen_rewritten_bars(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                          now: dt.datetime,
                          fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                          confirm: Confirm | None = None) -> RewriteResult:
    """Re-screen the rows of ``closed`` that rewrite a cached bar inside the
    reach with different values (a full or overlap-mismatch refetch). All or
    nothing: one held day, one day without bins, or a failed fetch empties
    ``kept``, so the write persists nothing and the whole cached frame stays;
    re-adjusted and unadjusted bars never mix. No provider: the rewrite lands."""
    days = _rewritten_days(closed, cached, now)
    if not days:
        return RewriteResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], days[0], days[-1])
    if got is None:
        return RewriteResult(kept=closed, unchecked=UNCHECKED_NO_PROVIDER, rewritten=len(days))
    bins = got.get(ticker)
    if bins is None or bins.empty:
        return RewriteResult(kept=closed.iloc[0:0], unchecked=UNCHECKED_FETCH_FAILED, rewritten=len(days))
    held, odd, confirmed, unchecked = _judge_rewrites(ticker, closed, bins, days, confirm)
    kept = closed.iloc[0:0] if held or unchecked else closed
    return RewriteResult(kept=kept, mismatches=held, unchecked=unchecked, unexplained=odd,
                         confirmed=confirmed, rewritten=len(days))


def screen_write(ticker: str, closed: pd.DataFrame, cached: pd.DataFrame | None, *,
                 now: dt.datetime,
                 fetch: Callable[[list[str], dt.date, dt.date], dict | None] | None = None,
                 confirm: Confirm | None = None) -> tuple[GuardResult, RewriteResult]:
    """(new, rewritten) for one write, from one fetch: new bars are the rows
    after ``cached``'s last bar (screen_new_bars), rewritten bars the changed
    cached ones (screen_rewritten_bars over new.kept). Persist ``rewritten.kept``."""
    after = None if cached is None or cached.empty else pd.DatetimeIndex(cached.index).max()
    days = _checkable_days(closed, after, now) + _rewritten_days(closed, cached, now)
    if not days:
        return GuardResult(kept=closed), RewriteResult(kept=closed)
    got = (fetch or _default_fetch)([ticker], min(days), max(days))

    def once(_tickers, _start, _end):
        return got

    new = screen_new_bars(ticker, closed, after=after, now=now, fetch=once, confirm=confirm)
    return new, screen_rewritten_bars(ticker, new.kept, cached, now=now, fetch=once, confirm=confirm)


#: --- v266 V266-12b: log and count one screen ---------------------------------------------

def _count_on_heartbeat(held: int, unexplained: int) -> None:
    """Add to the heartbeat counters; a failure never blocks a write."""
    if held <= 0 and unexplained <= 0:
        return
    try:
        from swingbot.core.db.repositories.market_refresh import refresher_heartbeat_repo
        repo = refresher_heartbeat_repo()
        if held > 0:
            repo.add_rth_guard_mismatches(held)
        if unexplained > 0:
            repo.add_rth_guard_unexplained(unexplained)
    except Exception as exc:  # noqa: BLE001 -- a counter must never block a daily write
        from swingbot.core.infra.swallowed import swallowed
        swallowed(log, "marketdata.rth_guard.count", exc, "rth_guard count not recorded: %s", exc)


def _kept_from_cache(result: GuardResult) -> int:
    """Changed cached bars a rewrite screen kept from the cache (0 when it landed)."""
    if isinstance(result, RewriteResult) and result.rewritten and result.kept.empty:
        return result.rewritten
    return 0


def record_result(result: GuardResult, ticker: str, *, rewrite: bool = False) -> None:
    """Log and count one screen (spec section 3, controller decision a): held
    days at WARNING, unexplained and confirmed days at INFO, a failed fetch at WARNING, and a
    rewrite kept from the cache as one summary line; held days count in
    rth_guard_mismatches, unexplained days in rth_guard_unexplained."""
    suffix = " (rewrite, cached bar kept)" if rewrite else ""
    for m in result.mismatches:
        log.warning("rth_guard mismatch %s %s %s%s", ticker, m.day.isoformat(), ",".join(m.fields), suffix)
    for m in result.unexplained:
        log.info("rth_guard unexplained %s %s %s", ticker, m.day.isoformat(), ",".join(m.fields))
    for m in result.confirmed:
        log.info("rth_guard confirmed %s %s %s (second provider agrees, bar kept)",
                 ticker, m.day.isoformat(), ",".join(m.fields))
    if result.unchecked == UNCHECKED_FETCH_FAILED:
        what = "rewritten bars keep their cached values" if rewrite else "new bars held until the next write"
        log.warning("rth_guard fetch-failed %s: %s", ticker, what)
    kept = _kept_from_cache(result)
    if kept:
        log.warning("rth_guard rewrite held %s: %d rewritten bar(s) kept from the cache, nothing written",
                    ticker, kept)
    _count_on_heartbeat(len(result.mismatches), len(result.unexplained))
