# v262 — Async fetch path and quote freshness, part 5: quote freshness

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md) § Quote freshness, § Error handling, § Testing
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part makes a stale live price visible and gives it one more chance. V262-15
writes the rules as pure functions (stale limits per session, the futures clock,
the label text). V262-16 uses them in `Requote` for one refetch per ticker and
stamps an unconfirmed in-session plan's existing `quote_at` with the stale
quote's own time. V262-17 shows the label in Discord, V262-18 returns it from
the trades API and shows it on the plan page, and V262-19 shows it on the trade
page's position card.

Partner decision (2026-12-03, index Handoff): **no drift text and no new stored
field.** The still-stale label is only `as of HH:MM ET (HH:MM Berlin) · N min old`.
The label is rendered server-side (`freshness.label_line`) and the site shows the
server's string; TypeScript never formats ET/Berlin times.

How the label sits next to today's quote line, everywhere: the existing first
line (`quote_line` / `quoteLine`) is unchanged, and the label is one extra line
below it (Discord: a second line in the `Quote` field; plan page: a second span;
trade page: the `Alert price` row's sub line). The label is one of:

| Case | Label |
|---|---|
| Unstamped plan, or no `issued_at` | none |
| Equity, `quote_session == "closed"` | `last close, Fri 16 Oct` (the latest NYSE close at or before `issued_at`, ET date) |
| Equity, confirmed, kind `yf-1m` | `yfinance, delayed` |
| Equity, confirmed, any other kind | none |
| Equity, unconfirmed, `quote_at` older than the session limit at `issued_at` | `as of 11:35 ET (17:35 Berlin) · 7 min old` |
| Equity, unconfirmed, `quote_at` missing or within the limit | none (today's "Price not confirmed live" line stands) |
| Future / spot metal, Globex open at `issued_at`, `quote_at` older than 5 min | `as of …` |
| Future / spot metal, otherwise | `yfinance, delayed` when confirmed `yf-1m`, else none |

---

# Phase 5: Quote freshness

### Task V262-15: Freshness rules and label text (pure)

**Model:** sonnet — a new pure module with explicit rules and a table of cases; no I/O, no wiring.

**Files:**
- Create: `swingbot/core/planning/freshness.py`
- Create: `tests/planning/test_freshness.py` (`tests/planning/` already belongs to the `planning` suite)

**Interfaces:**
- Consumes: `config.QUOTE_STALE_SESSION_S`, `config.QUOTE_STALE_EXTENDED_S` (V262-2, defaults 60 / 300); `rebuild.session_label(now)` and `rebuild.KIND_YF` (`swingbot/core/planning/rebuild.py:50`, `:26`); `session.now_et`, `session.now_berlin`, `session.last_regular_close` (`swingbot/core/market/session.py:30`, `:39`, `:261`); `spot_metals.is_spot_metal`; `asset_class.classify` (returns `"future"` / `"spot_metal"` for the instruments here); `QuoteDetail` (`swingbot/core/marketdata/shared/kinds.py:110`, fields `trade_at`, `quote_at`).
- Produces (index Contracts, V262-15): `FUTURES_STALE_S = 300.0`; `is_spot_or_future(ticker: str) -> bool`; `futures_market_open(now: datetime) -> bool`; `quote_age_s(quote: QuoteDetail | None, now: datetime) -> float | None`; `stale_limit_s(session: str) -> float | None`; `is_stale(ticker: str, quote: QuoteDetail | None, now: datetime) -> bool`; `age_text(seconds: float) -> str`; `label_line(*, ticker, kind, confirmed, session, quote_at, issued_at) -> str | None`. Also, used by V262-16: `quote_time(quote: QuoteDetail | None) -> datetime | None` (the freshest of `trade_at` / `quote_at`); and `DELAYED_LABEL = "yfinance, delayed"`, `stale_text(at, age_s) -> str`, `close_text(issued) -> str`.

**Rules** (spec § Quote freshness; Global Constraints):
- Age is `now - quote_time(quote)`, never cache-write time and never negative. A quote with neither timestamp (or no quote) has unknown age (`None`), which `is_stale` counts as stale.
- Equities: regular session stale above `QUOTE_STALE_SESSION_S`; pre-market / after-hours above `QUOTE_STALE_EXTENDED_S`; `closed` is never stale. "Above" is strict: 60 s exactly is fresh.
- Futures and spot metals (`=F` suffix, `XAUUSD`, `XAGUSD`, anything `classify` reads as `future`/`spot_metal`): stale only above `FUTURES_STALE_S` while the CME Globex clock is open (Sun 18:00 ET to Fri 17:00 ET, closed daily 17:00-18:00 ET; exchange holidays are not modelled). The equity session plays no part.
- `freshness.py` must never be imported by `rebuild.py` (it imports `rebuild.session_label`; a cycle otherwise).
- Day and month names come from fixed English tuples, never `strftime("%a")` (locale-dependent).
- The label table in this part's header is the contract for `label_line`.

- [ ] **Step 1: Write the failing tests** — create `tests/planning/test_freshness.py`

```python
"""v262: quote staleness rules and the label text (pure)."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import freshness
from swingbot.core.planning.freshness import (FUTURES_STALE_S, age_text, futures_market_open,
                                              is_spot_or_future, is_stale, label_line,
                                              quote_age_s, quote_time, stale_limit_s)

ET = ZoneInfo("America/New_York")


def _et(y, mo, d, h, mi=0, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=ET).astimezone(timezone.utc)


REG = _et(2026, 10, 15, 11, 0)      # Thursday, regular session
PRE = _et(2026, 10, 15, 8, 0)       # pre-market
AH = _et(2026, 10, 15, 17, 0)       # after-hours
SAT = _et(2026, 10, 17, 12, 0)      # Saturday: equities and futures closed
SUN_EVE = _et(2026, 10, 18, 19, 0)  # Sunday 19:00 ET: equities closed, Globex open


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _q(now, trade_age=None, quote_age=None, symbol="AAPL", source="alpaca-iex"):
    return QuoteDetail(symbol=symbol, price=101.0,
                       trade_at=None if trade_age is None else now - timedelta(seconds=trade_age),
                       bid=100.9, ask=101.1,
                       quote_at=None if quote_age is None else now - timedelta(seconds=quote_age),
                       source=source)


def test_age_is_the_freshest_timestamp_and_never_negative():
    assert quote_age_s(_q(REG, trade_age=90, quote_age=5), REG) == 5.0
    assert quote_age_s(_q(REG, trade_age=7), REG) == 7.0
    assert quote_age_s(_q(REG, quote_age=-3), REG) == 0.0
    assert quote_time(_q(REG, trade_age=90, quote_age=5)) == REG - timedelta(seconds=5)


def test_unknown_age_is_none():
    assert quote_age_s(None, REG) is None
    assert quote_age_s(_q(REG), REG) is None
    assert quote_time(None) is None


@pytest.mark.parametrize("session, limit", [
    ("regular", 60.0), ("pre-market", 300.0), ("after-hours", 300.0), ("closed", None), ("", None),
])
def test_stale_limit_per_session(session, limit):
    assert stale_limit_s(session) == limit


def test_stale_limit_reads_config_live(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 30.0)
    assert stale_limit_s("regular") == 30.0


@pytest.mark.parametrize("now, age, stale", [
    (REG, 59, False), (REG, 61, True), (REG, 60, False),
    (PRE, 240, False), (PRE, 360, True),
    (AH, 240, False), (AH, 360, True),
    (SAT, 100_000, False),
])
def test_equity_staleness_per_session(now, age, stale):
    assert is_stale("AAPL", _q(now, trade_age=age), now) is stale


@pytest.mark.parametrize("now, stale", [(REG, True), (PRE, True), (SAT, False)])
def test_unknown_age_is_stale_only_in_a_session(now, stale):
    assert is_stale("AAPL", None, now) is stale
    assert is_stale("AAPL", _q(now), now) is stale


@pytest.mark.parametrize("ticker", ["GC=F", "SI=F", "XAUUSD", "XAGUSD", "xauusd"])
def test_futures_and_spot_metals_are_recognised(ticker):
    assert is_spot_or_future(ticker)


@pytest.mark.parametrize("ticker", ["AAPL", "SPY", "", None])
def test_equities_are_not_futures(ticker):
    assert not is_spot_or_future(ticker)


@pytest.mark.parametrize("now, is_open", [
    (_et(2026, 10, 17, 12, 0), False),   # Saturday
    (_et(2026, 10, 18, 17, 59), False),  # Sunday before the open
    (_et(2026, 10, 18, 18, 0), True),    # Sunday open
    (_et(2026, 10, 19, 16, 59), True),   # Monday
    (_et(2026, 10, 19, 17, 30), False),  # daily break
    (_et(2026, 10, 19, 18, 0), True),    # after the break
    (_et(2026, 10, 23, 16, 59), True),   # Friday before the close
    (_et(2026, 10, 23, 17, 0), False),   # Friday close
])
def test_globex_clock(now, is_open):
    assert futures_market_open(now) is is_open


def test_futures_use_their_own_clock_and_five_minutes():
    assert FUTURES_STALE_S == 300.0
    assert is_stale("GC=F", _q(REG, trade_age=360, symbol="GC=F"), REG)
    assert not is_stale("GC=F", _q(REG, trade_age=240, symbol="GC=F"), REG)
    assert not is_stale("XAUUSD", _q(SAT, trade_age=10_000, symbol="XAUUSD"), SAT)
    assert is_stale("XAGUSD", _q(SUN_EVE, trade_age=600, symbol="XAGUSD"), SUN_EVE)
    assert not is_stale("AAPL", _q(SUN_EVE, trade_age=600), SUN_EVE)   # equities closed


@pytest.mark.parametrize("seconds, text", [
    (0, "0 s"), (59.9, "59 s"), (119, "119 s"), (120, "2 min"), (420, "7 min"),
    (7199, "119 min"), (7200, "2 h"), (11_000, "3 h"), (-5, "0 s"),
])
def test_age_units(seconds, text):
    assert age_text(seconds) == text


def _label(ticker="AAPL", kind="scan", confirmed=False, session="regular",
           quote_at="2026-10-15T15:35:00+00:00", issued_at="2026-10-15T15:42:00+00:00"):
    return label_line(ticker=ticker, kind=kind, confirmed=confirmed, session=session,
                      quote_at=quote_at, issued_at=issued_at)


def test_still_stale_label_names_et_berlin_and_age():
    assert _label() == "as of 11:35 ET (17:35 Berlin) · 7 min old"


def test_label_follows_each_zone_across_the_dst_gap():
    # 5 Nov 2026: New York is back on EST (UTC-5), Berlin on CET (UTC+1).
    assert _label(quote_at="2026-11-05T15:00:00+00:00", issued_at="2026-11-05T15:03:30+00:00") \
        == "as of 10:00 ET (16:00 Berlin) · 3 min old"


@pytest.mark.parametrize("kwargs", [
    {"kind": None},
    {"issued_at": None},
    {"issued_at": "not a time"},
    {"quote_at": None},                                     # unknown time: today's line stands
    {"quote_at": "2026-10-15T15:41:10+00:00"},              # 50 s: within the limit
    {"confirmed": True, "kind": "trade"},
    {"confirmed": True, "kind": "mid"},
])
def test_no_label(kwargs):
    assert _label(**kwargs) is None


def test_extended_session_uses_five_minutes():
    assert _label(session="pre-market", quote_at="2026-10-15T15:38:00+00:00") is None
    assert _label(session="pre-market", quote_at="2026-10-15T15:36:00+00:00") \
        == "as of 11:36 ET (17:36 Berlin) · 6 min old"


def test_hours_old():
    assert _label(session="after-hours", quote_at="2026-10-15T21:00:00+00:00",
                  issued_at="2026-10-16T00:05:00+00:00") == "as of 17:00 ET (23:00 Berlin) · 3 h old"


def test_delayed_feed_is_never_shown_as_live():
    assert _label(kind="yf-1m", confirmed=True) == "yfinance, delayed"
    assert freshness.DELAYED_LABEL == "yfinance, delayed"


@pytest.mark.parametrize("issued_at, text", [
    ("2026-10-17T16:00:00+00:00", "last close, Fri 16 Oct"),    # Saturday
    ("2026-10-16T01:30:00+00:00", "last close, Thu 15 Oct"),    # Thursday 21:30 ET
    ("2026-11-28T15:00:00+00:00", "last close, Fri 27 Nov"),    # after the early-close day
])
def test_closed_session_reads_last_close(issued_at, text):
    assert _label(session="closed", issued_at=issued_at) == text
    assert _label(session="closed", issued_at=issued_at, confirmed=True, kind="trade") == text


def test_futures_label_on_their_own_clock():
    assert _label(ticker="GC=F", quote_at="2026-10-15T15:35:00+00:00") \
        == "as of 11:35 ET (17:35 Berlin) · 7 min old"
    assert _label(ticker="GC=F", quote_at="2026-10-15T15:38:30+00:00") is None    # 3.5 min
    assert _label(ticker="GC=F", session="closed", quote_at="2026-10-17T15:00:00+00:00",
                  issued_at="2026-10-17T16:00:00+00:00") is None                  # Saturday
    # Sunday evening: equities closed, Globex open -- never "last close".
    assert _label(ticker="XAUUSD", session="closed", quote_at="2026-10-18T22:50:00+00:00",
                  issued_at="2026-10-18T23:00:00+00:00") == "as of 18:50 ET (00:50 Berlin) · 10 min old"
    assert _label(ticker="GC=F", kind="yf-1m", confirmed=True,
                  quote_at="2026-10-15T15:41:30+00:00") == "yfinance, delayed"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/planning/test_freshness.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.planning.freshness'`.

- [ ] **Step 3: Implement** — create `swingbot/core/planning/freshness.py`

```python
"""v262: quote staleness rules and the label text (pure, no I/O).

Age is `now - quote time` (the print or bid/ask time, so a delayed feed's
delay counts toward it), never cache-write time. A quote with no timestamp
has unknown age, which counts as stale. Equities use the NYSE session
(regular: QUOTE_STALE_SESSION_S; pre-market / after-hours:
QUOTE_STALE_EXTENDED_S; closed: never stale). Futures and spot metals use the
CME Globex clock and FUTURES_STALE_S. Live-only: replay and backtest carry
no `quote_at`, so they never get a label.

`rebuild.py` must never import this module (it imports `session_label`).
"""
from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from swingbot import config
from swingbot.core.market.session import last_regular_close, now_berlin, now_et
from swingbot.core.planning.rebuild import KIND_YF, session_label

if TYPE_CHECKING:
    from swingbot.core.marketdata.shared.kinds import QuoteDetail

FUTURES_STALE_S = 300.0
#: CME Globex: opens Sunday 18:00 ET, closes Friday 17:00 ET, and pauses
#: 17:00-18:00 ET each weekday. Exchange holidays are not modelled.
FUTURES_OPEN = dt.time(18, 0)
FUTURES_BREAK = dt.time(17, 0)
DELAYED_LABEL = "yfinance, delayed"

_FUTURE_CLASSES = frozenset({"future", "spot_metal"})
_LIMIT_ATTR = {"regular": "QUOTE_STALE_SESSION_S",
               "pre-market": "QUOTE_STALE_EXTENDED_S",
               "after-hours": "QUOTE_STALE_EXTENDED_S"}
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def is_spot_or_future(ticker: str) -> bool:
    """A future or spot metal: its own near-24 h clock, no equity session."""
    sym = (ticker or "").strip().upper()
    if not sym:
        return False
    from swingbot.core.marketdata.spot_metals import is_spot_metal
    if sym.endswith("=F") or is_spot_metal(sym):
        return True
    from swingbot.core.marketdata.asset_class import classify
    return classify(sym) in _FUTURE_CLASSES


def futures_market_open(now: dt.datetime) -> bool:
    """Whether CME Globex trades at `now` (Sun 18:00 ET to Fri 17:00 ET)."""
    et = now_et(now)
    day, t = et.weekday(), et.time()
    if day == 5:
        return False
    if day == 6:
        return t >= FUTURES_OPEN
    if day == 4:
        return t < FUTURES_BREAK
    return not FUTURES_BREAK <= t < FUTURES_OPEN


def quote_time(quote: QuoteDetail | None) -> dt.datetime | None:
    """The freshest of the quote's print time and bid/ask time."""
    if quote is None:
        return None
    stamps = [ts for ts in (quote.trade_at, quote.quote_at) if ts is not None]
    return max(stamps) if stamps else None


def quote_age_s(quote: QuoteDetail | None, now: dt.datetime) -> float | None:
    """Seconds from the quote's own time to `now`; None when it has no time."""
    at = quote_time(quote)
    return None if at is None else max(0.0, (now - at).total_seconds())


def stale_limit_s(session: str) -> float | None:
    """The equity stale limit for a session label; None when closed (never stale)."""
    attr = _LIMIT_ATTR.get(session or "")
    return None if attr is None else float(getattr(config, attr))


def is_stale(ticker: str, quote: QuoteDetail | None, now: dt.datetime) -> bool:
    """Whether the quote is past its limit at `now`; unknown age counts as stale."""
    age = quote_age_s(quote, now)
    if is_spot_or_future(ticker):
        return futures_market_open(now) and (age is None or age > FUTURES_STALE_S)
    limit = stale_limit_s(session_label(now))
    if limit is None:
        return False
    return age is None or age > limit


def age_text(seconds: float) -> str:
    """Seconds under 2 min, minutes under 2 h, then hours (whole units)."""
    s = int(max(0.0, seconds))
    if s < 120:
        return f"{s} s"
    if s < 7200:
        return f"{s // 60} min"
    return f"{s // 3600} h"


def stale_text(at: dt.datetime, age_s: float) -> str:
    """`as of 15:42 ET (21:42 Berlin) · 7 min old`."""
    et, berlin = now_et(at), now_berlin(at)
    return f"as of {et:%H:%M} ET ({berlin:%H:%M} Berlin) · {age_text(age_s)} old"


def close_text(issued: dt.datetime) -> str:
    """`last close, Fri 28 Nov`: the latest NYSE close at or before `issued`."""
    day = now_et(last_regular_close(issued)).date()
    return f"last close, {_DAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]}"


def _parse(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


def _old_quote_text(quote_at: str | None, issued: dt.datetime, limit: float | None) -> str | None:
    at = _parse(quote_at)
    if at is None or limit is None:
        return None
    age = max(0.0, (issued - at).total_seconds())
    return stale_text(at, age) if age > limit else None


def _delayed(kind: str | None, confirmed: bool | None) -> str | None:
    return DELAYED_LABEL if confirmed and kind == KIND_YF else None


def _futures_label(kind: str | None, confirmed: bool | None, quote_at: str | None,
                   issued: dt.datetime) -> str | None:
    if futures_market_open(issued):
        old = _old_quote_text(quote_at, issued, FUTURES_STALE_S)
        if old is not None:
            return old
    return _delayed(kind, confirmed)


def label_line(*, ticker: str, kind: str | None, confirmed: bool | None, session: str | None,
               quote_at: str | None, issued_at: str | None) -> str | None:
    """The one freshness line under a plan's quote line, from its stamped fields
    (reproducible); None when there is nothing to say. No drift text (partner,
    2026-12-03)."""
    if kind is None:
        return None
    issued = _parse(issued_at)
    if issued is None:
        return None
    if is_spot_or_future(ticker):
        return _futures_label(kind, confirmed, quote_at, issued)
    if session == "closed":
        return close_text(issued)
    if confirmed:
        return _delayed(kind, confirmed)
    return _old_quote_text(quote_at, issued, stale_limit_s(session))
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/planning/test_freshness.py` — Expected: PASS (all cases).
- `python scripts/dev/complexity_gate.py` — Expected: no function in `freshness.py` at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/planning/freshness.py tests/planning/test_freshness.py
git commit -m "feat(planning): v262 quote freshness rules and label text (V262-15)"
```

### Task V262-16: One stale refetch per ticker in `Requote`; stamp the stale quote's time

**Model:** opus — it changes the price every live alert is built on, inside the v171 D5 re-quote loop; a wrong session, futures or once-per-ticker rule silently burns budget or posts a stale plan as confirmed.

**Files:**
- Modify: `swingbot/core/scanning/requote.py` (`Requote.__init__`, `_rebuild`, `stats`; new `_refetch_if_stale`, `_price`, module `_in_session`)
- Modify: `swingbot/core/planning/rebuild.py` (new `with_quote_time`)
- Modify: `swingbot/core/planning/plan_types.py:186-199` (the quote-field comment only; no field added or changed)
- Modify: `tests/scanning/test_requote.py` (the two exact `rq.stats()` asserts at lines 106 and 120)
- Modify: `tests/planning/test_rebuild.py` (append two tests)
- Create: `tests/scanning/test_requote_stale.py`

**Interfaces:**
- Consumes (V262-15, `swingbot/core/planning/freshness.py`): `is_stale(ticker, quote, now) -> bool`, `is_spot_or_future(ticker) -> bool`, `futures_market_open(now) -> bool`, `quote_time(quote) -> datetime | None`. Existing: `Requote._fetch`, `_ensure_fresh`, `_requoted` (`swingbot/core/scanning/requote.py`); `choose_rebuild_price`, `RebuildPrice` (frozen dataclass), `stamp_quote`, `quote_record` (`swingbot/core/planning/rebuild.py:80`, `:36`, `:91`, `:101`); `config.QUOTE_STALE_SESSION_S` / `QUOTE_STALE_EXTENDED_S` (V262-2).
- Produces: `rebuild.with_quote_time(price: RebuildPrice, at: datetime | None) -> RebuildPrice`; `Requote.stats()` keys `kept`, `dropped`, `misses`, `stale_refetches`, `stale_after` (index Contracts, V262-16; they flow into the scan telemetry's `rebuild` block through `scan_run._rebuild_stats` unchanged). V262-17 and V262-18 read the stamped `quote_at` of an unconfirmed in-session plan.
- Cross-plan: needs V260-15 merged (no one-minute yfinance off-session, so the refetch's yfinance leg is session-gated); stop if it is not.

**Rules** (index Handoff 1; spec § Quote freshness, § Error handling):
- The refetch runs in `Requote._rebuild`, after `_ensure_fresh` and before `choose_rebuild_price`, through the same `_fetch` (`data.get_quote_batch` at `Asker.REQUOTE`, `max_age_s=0`: Alpaca snapshot, then yfinance 1-minute).
- At most one refetch per ticker per scan, shared with the 5 s re-quote: a ticker in `_requoted` is never refetched; a refetched ticker joins `_requoted`.
- Refetch only when `freshness.is_stale` is true at `now` (regular above 60 s, extended above 5 min, unknown age stale, closed never). Futures and spot metals are never refetched.
- A failed or denied refetch keeps the old quote (`_fetch` already swallows the error); the item is still yielded and labelled downstream, never blocked. `stale_after` counts refetched tickers still stale afterwards.
- `choose_rebuild_price` and `REBUILD_PRICE_MAX_AGE_S` are unchanged, so D5's confirmed/unconfirmed outcome is exactly today's for the quote it gets.
- **No new stored field** (partner, 2026-12-03): an unconfirmed price, in session (equities: session not `closed`; futures/metals: Globex open), gets `quote_at` = the stale quote's own time (`freshness.quote_time`). `kind` stays `"scan"`, `confirmed` stays False, `age_s` stays None. In a closed session or with no quote time, `quote_at` stays None as today.

- [ ] **Step 1: Write the failing tests** — create `tests/scanning/test_requote_stale.py`

```python
"""v262: one stale-quote refetch per ticker in Requote; an unconfirmed
in-session plan stamps the stale quote's own time."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from swingbot import config
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning.rebuild import RebuildOutcome
from swingbot.core.scanning.requote import Requote

ET = ZoneInfo("America/New_York")
REG = datetime(2026, 10, 15, 11, 0, tzinfo=ET).astimezone(timezone.utc)   # Thursday, regular
PRE = datetime(2026, 10, 15, 8, 0, tzinfo=ET).astimezone(timezone.utc)    # pre-market
SAT = datetime(2026, 10, 17, 12, 0, tzinfo=ET).astimezone(timezone.utc)   # closed


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


def _item(ticker, scan_price=100.0, horizon="4w"):
    return SimpleNamespace(result=SimpleNamespace(ticker=ticker, close=scan_price,
                                                  horizon_key=horizon, trend="bullish"),
                           all_requirements_met=True, scan_price=scan_price)


def _quote(ticker, now, age):
    return QuoteDetail(symbol=ticker, price=101.0, trade_at=now - timedelta(seconds=age),
                       bid=None, ask=None, quote_at=None, source="alpaca-iex")


class Script:
    """Call n answers with ages[n] (the last entry repeats): a number is the
    print age in seconds, None returns no quote, "raise" fails the fetch (a
    budget denial or timeout)."""

    def __init__(self, now, *ages):
        self.now, self.ages, self.calls = now, list(ages), []

    def __call__(self, tickers):
        self.calls.append(list(tickers))
        age = self.ages[min(len(self.calls), len(self.ages)) - 1]
        if age == "raise":
            raise TimeoutError("budget denied")
        if age is None:
            return {}
        return {t: _quote(t, self.now, age) for t in tickers}


def _keep(seen, clock=None, step=0.0):
    def rebuild(item, price):
        seen.append((item.result.ticker, price))
        if clock is not None:
            clock.t += step
        return RebuildOutcome(True, None, price)
    return rebuild


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", True)
    monkeypatch.setattr(config, "QUOTE_MAX_AGE_REQUOTE_S", 5)
    monkeypatch.setattr(config, "REBUILD_PRICE_MAX_AGE_S", 60)
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _run(now, script, tickers=("AAPL",)):
    items = [_item(t) for t in tickers]
    seen = []
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: now)
    out = list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert out == items                       # never blocks the post
    return rq, seen


def test_a_quote_61s_old_in_session_is_refetched_once():
    script = Script(REG, 61, 1)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.price, price.confirmed) == ("trade", 101.0, True)
    assert rq.stats() == {"kept": 1, "dropped": 0, "misses": 0,
                          "stale_refetches": 1, "stale_after": 0}


def test_a_quote_59s_old_is_not_refetched():
    script = Script(REG, 59)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"]]
    assert seen[0][1].confirmed is True and rq.stats()["stale_refetches"] == 0


def test_extended_hours_wait_five_minutes():
    script = Script(PRE, 240)
    rq, seen = _run(PRE, script)
    assert script.calls == [["AAPL"]]
    price = seen[0][1]                        # D5: 240 s is past its 60 s limit
    assert (price.kind, price.confirmed) == ("scan", False)
    assert price.quote_at == (PRE - timedelta(seconds=240)).isoformat()
    script = Script(PRE, 360, 2)
    rq, seen = _run(PRE, script)
    assert script.calls == [["AAPL"], ["AAPL"]] and seen[0][1].confirmed is True


def test_closed_session_never_refetches_and_stamps_no_time():
    script = Script(SAT, 100_000)
    rq, seen = _run(SAT, script)
    assert script.calls == [["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.confirmed, price.quote_at) == ("scan", False, None)
    assert rq.stats()["stale_refetches"] == 0


def test_still_stale_keeps_d5_outcome_and_the_stale_quote_time():
    script = Script(REG, 420, 420)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert (price.kind, price.price, price.confirmed, price.age_s) == ("scan", 100.0, False, None)
    assert price.quote_at == (REG - timedelta(seconds=420)).isoformat()
    assert rq.stats()["stale_refetches"] == 1 and rq.stats()["stale_after"] == 1


def test_a_denied_refetch_keeps_the_old_quote_and_posts():
    script = Script(REG, 420, "raise")
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]]
    price = seen[0][1]
    assert price.confirmed is False
    assert price.quote_at == (REG - timedelta(seconds=420)).isoformat()
    assert rq.stats()["stale_after"] == 1


def test_a_missing_quote_has_unknown_age_and_is_refetched():
    script = Script(REG, None, 2)
    rq, seen = _run(REG, script)
    assert script.calls == [["AAPL"], ["AAPL"]] and seen[0][1].confirmed is True


def test_no_quote_at_all_stays_unconfirmed_without_a_time():
    script = Script(REG, None, None)
    rq, seen = _run(REG, script)
    price = seen[0][1]
    assert (price.kind, price.confirmed, price.quote_at) == ("scan", False, None)
    assert rq.stats()["stale_after"] == 1


def test_one_refetch_per_ticker_per_scan():
    items = [_item("AAPL"), _item("AAPL", horizon="2w")]
    script, seen = Script(REG, 420, 420), []
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: REG)
    list(rq.iter_fresh(items, rebuild=_keep(seen)))
    assert script.calls == [["AAPL"], ["AAPL"]]
    assert rq.stats()["stale_refetches"] == 1


def test_the_refetch_is_shared_with_the_5s_requote():
    items = [_item("AAPL"), _item("NVDA")]
    clock, script, seen = Clock(), Script(REG, 420, 420), []
    rq = Requote(items, quote_fn=script, clock=clock, now_fn=lambda: REG)
    list(rq.iter_fresh(items, rebuild=_keep(seen, clock, step=10.0)))
    # AAPL: stale refetch. NVDA: aged 10 s since the batch, so the 5 s re-quote
    # runs and the still-stale answer gets no second refetch.
    assert script.calls == [["AAPL", "NVDA"], ["AAPL"], ["NVDA"]]
    assert rq.stats()["stale_refetches"] == 1


@pytest.mark.parametrize("now, stamped", [(REG, True), (SAT, False)])
def test_futures_are_never_refetched_and_stamp_on_their_clock(now, stamped):
    script = Script(now, 420)
    rq, seen = _run(now, script, tickers=("GC=F",))
    assert script.calls == [["GC=F"]]
    price = seen[0][1]
    assert price.confirmed is False
    expected = (now - timedelta(seconds=420)).isoformat() if stamped else None
    assert price.quote_at == expected
    assert rq.stats()["stale_refetches"] == 0


def test_flag_off_still_fetches_nothing(monkeypatch):
    monkeypatch.setattr(config, "PLAN_REBUILD_ENABLED", False)
    items, script = [_item("AAPL")], Script(REG, 420)
    rq = Requote(items, quote_fn=script, clock=Clock(), now_fn=lambda: REG)
    assert list(rq.iter_fresh(items, rebuild=_keep([]))) == items
    assert script.calls == []
```

Append to `tests/planning/test_rebuild.py`:

```python
def test_with_quote_time_stamps_only_an_unconfirmed_price():
    at = _ago(REG, 420)
    unconfirmed = choose_rebuild_price(None, 99.0, REG)
    stamped = rebuild.with_quote_time(unconfirmed, at)
    assert stamped.quote_at == at.isoformat()
    assert (stamped.kind, stamped.confirmed, stamped.price, stamped.age_s) == ("scan", False, 99.0, None)
    assert rebuild.with_quote_time(unconfirmed, None) is unconfirmed
    confirmed = choose_rebuild_price(_q(trade_age=2.0), 99.0, REG)
    assert rebuild.with_quote_time(confirmed, at) is confirmed


def test_an_unconfirmed_plan_keeps_the_stale_quote_time_on_record():
    at = _ago(REG, 420)
    price = rebuild.with_quote_time(choose_rebuild_price(None, 99.0, REG), at)
    plan = SimpleNamespace()
    stamp_quote(plan, price)
    assert (plan.quote_at, plan.quote_kind, plan.price_confirmed) == (at.isoformat(), "scan", False)
    assert quote_record(price, 1.5)["at"] == at.isoformat()
```

In `tests/scanning/test_requote.py`, the two exact stats asserts become:

```python
    assert rq.stats() == {"kept": 2, "dropped": 0, "misses": 1,
                          "stale_refetches": 0, "stale_after": 0}
```

(line 106) and

```python
    assert rq.stats() == {"kept": 1, "dropped": 1, "misses": 0,
                          "stale_refetches": 0, "stale_after": 0}
```

(line 120). Their quotes are 1 s old, so no stale refetch runs and every other assertion in that file stays as is.

- [ ] **Step 2: Run the tests to verify they fail**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_requote_stale.py` — Expected: FAIL (`stale_refetches` missing from `stats()`; `test_a_quote_61s_old_in_session_is_refetched_once` sees one call; `quote_at` None on unconfirmed prices).
- `python scripts/dev/testrun.py file tests/planning/test_rebuild.py` — Expected: FAIL (`AttributeError: module ... has no attribute 'with_quote_time'`).

- [ ] **Step 3: Implement**

In `swingbot/core/planning/rebuild.py`, change `from dataclasses import dataclass` to `from dataclasses import dataclass, replace` and add after `choose_rebuild_price`:

```python
def with_quote_time(price: RebuildPrice, at: datetime | None) -> RebuildPrice:
    """v262: an unconfirmed price carries the stale quote's own time in
    `quote_at`, so the plan's age label is reproducible from its stamped
    fields (no new stored field). A confirmed price, or no quote time, is
    returned unchanged; kind, confirmed and age_s never change."""
    if price.confirmed or at is None:
        return price
    return replace(price, quote_at=at.isoformat())
```

In `swingbot/core/scanning/requote.py`:

1. Imports: add `from swingbot.core.planning import freshness` and extend the rebuild import to `from swingbot.core.planning.rebuild import (RebuildOutcome, RebuildPrice, choose_rebuild_price, with_quote_time)`.

2. Add a module function after `_utc_now`:

```python
def _in_session(ticker: str, session: str, now: datetime) -> bool:
    """Equities: any session but closed. Futures and spot metals: Globex open."""
    if freshness.is_spot_or_future(ticker):
        return freshness.futures_market_open(now)
    return session != "closed"
```

3. In `Requote.__init__`, after `self._misses = 0`:

```python
        self._stale_refetches = 0
        self._stale_after = 0
```

4. Add after `_ensure_fresh`, and replace `_rebuild`:

```python
    def _refetch_if_stale(self, ticker: str) -> None:
        """v262: one refetch for a quote past its session's stale limit.
        Shares `_requoted` with the 5 s re-quote (one per ticker per scan);
        futures and spot metals are never refetched. A failed or denied
        refetch keeps the old quote: the plan is labelled, never blocked."""
        if ticker in self._requoted or freshness.is_spot_or_future(ticker):
            return
        if not freshness.is_stale(ticker, self._quotes.get(ticker), self._now_fn()):
            return
        self._requoted.add(ticker)
        self._stale_refetches += 1
        self._fetch([ticker])
        if freshness.is_stale(ticker, self._quotes.get(ticker), self._now_fn()):
            self._stale_after += 1

    def _price(self, item, ticker: str) -> RebuildPrice:
        now = self._now_fn()
        quote = self._quotes.get(ticker)
        price = choose_rebuild_price(quote, _scan_price(item), now)
        if _in_session(ticker, price.session, now):
            price = with_quote_time(price, freshness.quote_time(quote))
        return dataclasses.replace(price, fetched_at=self._fetched_at.get(ticker))

    def _rebuild(self, item, rebuild: Callable[[Any, RebuildPrice], RebuildOutcome]) -> RebuildOutcome:
        ticker = _ticker(item)
        self._ensure_fresh(ticker)
        self._refetch_if_stale(ticker)
        outcome = rebuild(item, self._price(item, ticker))
        if outcome.kept:
            self._prices[ticker] = outcome.price
        return outcome
```

5. Replace `stats`:

```python
    def stats(self) -> dict:
        return {"kept": self.kept, "dropped": self.dropped, "misses": self._misses,
                "stale_refetches": self._stale_refetches, "stale_after": self._stale_after}
```

6. Update the module docstring's first sentence to end: "..., the 5 s clock from fetch completion to persist, and (v262) one refetch of a quote past its session's stale limit."

In `swingbot/core/planning/plan_types.py`, extend the quote-field comment (lines 186-194) so the `quote_at` sentence reads:

```python
    # before the first post). quote_at: ISO time of the print or bid/ask quote;
    # v262: on an unconfirmed in-session plan, the stale quote's own time
    # (None when it had none, or in a closed session);
```

No field is added, renamed or retyped (`docs/claude/schema-evolution.md`: none of this is a shape change).

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_requote_stale.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_requote.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/planning/test_rebuild.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_scan_rebuild_wiring.py` — Expected: PASS (its fake `stats()` is unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_short_lane_rebuild.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/dev/test_suites.py` — Expected: PASS (the `scanning` suite stays within `max_tests`; if this new file pushes it over, stop and report: the suite is split by feature, never the limit raised).
- `python scripts/dev/complexity_gate.py` — Expected: no new function at or above 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/requote.py swingbot/core/planning/rebuild.py swingbot/core/planning/plan_types.py tests/scanning/test_requote.py tests/scanning/test_requote_stale.py tests/planning/test_rebuild.py
git commit -m "feat(scanning): v262 one stale-quote refetch per ticker; unconfirmed plans keep the stale quote time (V262-16)"
```

### Task V262-17: Discord quote line: stale label, closed-session close, delayed feed

**Model:** sonnet — one rendering function on the alert surface gains a second line from V262-15's pure `label_line`; the copy is fixed by the spec.

**Files:**
- Modify: `swingbot/core/scanning/alert_embeds.py` (`quote_line`, `_quote_fields`; new `_quote_head`, `_quote_label`)
- Modify: `tests/scanning/test_embed_quote_line.py`

**Interfaces:**
- Consumes: `freshness.label_line(*, ticker, kind, confirmed, session, quote_at, issued_at) -> str | None` (V262-15); the stamped plan fields `quote_at`, `quote_kind`, `quote_session`, `price_confirmed`, `issued_at`, `ticker` (`swingbot/core/planning/plan_types.py:24`, `:131`, `:195-199`), with V262-16's `quote_at` on an unconfirmed in-session plan.
- Produces: `quote_line(plan, ticker: str | None = None) -> str | None` — today's line, plus `"\n" + label` when `label_line` returns one. `ticker` defaults to `plan.ticker` (a legacy Scenario has none; `_quote_fields` passes `item.result.ticker`). No other module calls `quote_line`.

**Rules** (spec § Quote freshness; this part's header table):
- The first line is byte-identical to today's for every stamp; the label is a second line inside the same `Quote` field. No new embed field, no field reordering (alert-surface gate: rendered before/after differ only in that value).
- An unstamped plan still gets no `Quote` field (`quote_line` returns None).
- Closed session: `last close, <Ddd D Mon>`, no age warning. Still stale in session: `as of HH:MM ET (HH:MM Berlin) · N min old`. Confirmed `yf-1m`: `yfinance, delayed`.
- Load the `alert-surface` skill before editing `alert_embeds.py`.

- [ ] **Step 1: Write the failing tests** — in `tests/scanning/test_embed_quote_line.py`

Replace the `yf-1m` case in the `test_quote_line_copy` parametrize list with:

```python
    ({"kind": "yf-1m", "age": 20, "session": "after-hours"},
     "Price: Yahoo 1-min bar, 20 s, after-hours\nyfinance, delayed"),
```

and append:

```python
def _stale(plan=None, *, issued="2026-10-15T15:42:00+00:00", quote_at="2026-10-15T15:35:00+00:00",
           session="regular", kind="scan", confirmed=False):
    plan = plan or make_plan_v2()
    plan.issued_at, plan.quote_at, plan.quote_kind = issued, quote_at, kind
    plan.quote_session, plan.price_confirmed = session, confirmed
    return plan


def test_still_stale_plan_shows_the_quote_time_and_age(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    assert quote_line(_stale()) == ("Price not confirmed live (scan price)\n"
                                    "as of 11:35 ET (17:35 Berlin) · 7 min old")


def test_within_the_limit_shows_no_age_line(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    assert quote_line(_stale(quote_at="2026-10-15T15:41:30+00:00")) \
        == "Price not confirmed live (scan price)"


def test_closed_session_names_the_last_close():
    plan = _stale(issued="2026-10-17T16:00:00+00:00", quote_at=None, session="closed")
    assert quote_line(plan) == "Price not confirmed live (scan price), closed\nlast close, Fri 16 Oct"


def test_futures_use_their_clock_and_the_passed_ticker(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 600.0)    # equity rule would say fresh
    plan = _stale()
    assert quote_line(plan) == "Price not confirmed live (scan price)"            # NVDA
    assert quote_line(plan, "GC=F") == ("Price not confirmed live (scan price)\n"
                                        "as of 11:35 ET (17:35 Berlin) · 7 min old")


def test_quote_fields_pass_the_item_ticker(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 600.0)
    item = make_item(plan_v2=_stale())
    item.result.ticker = "XAUUSD"
    assert alert_embeds._quote_fields(item) == [
        ("Quote", "Price not confirmed live (scan price)\nas of 11:35 ET (17:35 Berlin) · 7 min old",
         False)]


def test_full_embed_carries_the_label_in_the_one_quote_field(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "PLAN_ENGINE_V2", "on")
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    plain = build_embed(make_item(plan_v2=make_plan_v2()), "why", PERF_STATS_EMPTY, None, None)
    monkeypatch.setattr(snapshots, "_SNAPSHOT_PATH", str(tmp_path / "second.json"))  # no diff field
    stamped = build_embed(make_item(plan_v2=_stale()), "why", PERF_STATS_EMPTY, None, None)
    before, after = _fields(plain), _fields(stamped)
    assert [f for f in after if f not in before] == [
        ("Quote", "Price not confirmed live (scan price)\nas of 11:35 ET (17:35 Berlin) · 7 min old")]
    assert [f for f in after if f[0] != "Quote"] == before
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_embed_quote_line.py`
Expected: FAIL — the `yf-1m` case and the new tests see the first line only; `quote_line(plan, "GC=F")` raises `TypeError` (unexpected argument).

- [ ] **Step 3: Implement** — in `swingbot/core/scanning/alert_embeds.py`

Add the import next to the other `swingbot.core` imports:

```python
from swingbot.core.planning import freshness
```

Replace `quote_line` with:

```python
def _quote_head(plan, kind: str) -> str:
    """The v171 line: which price, its age to issue and the session."""
    if not getattr(plan, "price_confirmed", None) or kind == "scan":
        text = "Price not confirmed live (scan price)"
    else:
        text = f"Price: {_KIND_WORDS.get(kind, kind)}"
        age = _print_age_s(plan)
        if age is not None:
            text += f", {age:.0f} s"
    session = getattr(plan, "quote_session", None)
    if session and session != "regular":
        text += f", {session}"
    return text


def _quote_label(plan, kind: str, ticker: str | None) -> "str | None":
    """v262: the freshness line from the plan's stamped fields."""
    return freshness.label_line(
        ticker=ticker or getattr(plan, "ticker", None) or "", kind=kind,
        confirmed=getattr(plan, "price_confirmed", None),
        session=getattr(plan, "quote_session", None),
        quote_at=getattr(plan, "quote_at", None), issued_at=getattr(plan, "issued_at", None))


def quote_line(plan, ticker: "str | None" = None) -> "str | None":
    """v171 D5: which price this plan was built from, its age and session; None
    for an unstamped plan, so pre-v171 rendering is unchanged. v262: plus one
    freshness line below (still-stale age, last close, delayed feed) when the
    stamped fields call for one."""
    kind = getattr(plan, "quote_kind", None)
    if kind is None:
        return None
    text = _quote_head(plan, kind)
    label = _quote_label(plan, kind, ticker)
    return text if label is None else f"{text}\n{label}"
```

Replace `_quote_fields` with:

```python
def _quote_fields(item) -> list:
    ticker = getattr(getattr(item, "result", None), "ticker", None)
    line = quote_line(_quote_target(item), ticker)
    return [(QUOTE_FIELD, line, False)] if line else []
```

- [ ] **Step 4: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_embed_quote_line.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_embeds_v3.py` — Expected: PASS (no other field changes).
- `python scripts/dev/complexity_gate.py` — Expected: `quote_line`, `_quote_head`, `_quote_label` all below 15.

- [ ] **Step 5: Commit**

```bash
git add swingbot/core/scanning/alert_embeds.py tests/scanning/test_embed_quote_line.py
git commit -m "feat(alerts): v262 quote line shows still-stale age, last close and delayed feed (V262-17)"
```

### Task V262-18: Trades API `quote.label`; `quoteLabel` and the plan detail page at three widths

**Model:** sonnet — a server field from V262-15's pure function, one TypeScript helper and one template line; the copy and layout rules are fixed.

**Files:**
- Modify: `swingbot/admin/api_v1/trades.py` (`_quote_stamp`; new `_quote_label`; one import)
- Create: `tests/admin/test_quote_stamp_label.py`
- Modify: `tests/admin/test_api_quote_fields.py` (exact quote dicts gain `"label": None`)
- Modify: `frontend/src/app/api/models.ts` (`QuoteStamp`)
- Modify: `frontend/src/app/workspaces/trades/quote-line.ts` (new `quoteLabel`)
- Modify: `frontend/src/app/workspaces/trades/quote-line.spec.ts`
- Modify: `frontend/src/app/workspaces/plans/plan-detail.ts` (one `@if` span, import, class field)
- Modify: `frontend/src/app/workspaces/plans/plan-detail.component.scss` (`.quote-label`)

**Interfaces:**
- Consumes: `freshness.label_line(*, ticker, kind, confirmed, session, quote_at, issued_at) -> str | None` (V262-15); the plan's stamped `quote_at` from V262-16; `_QUOTE_PLAN_FIELDS` and `_quote_stamp(plan, trade)` (`swingbot/admin/api_v1/trades.py:874-891`; called at `:986` with the plan and its trade, at `:1028` with `None` and a legacy trade).
- Produces: the detail's `quote` dict gains `"label": str | None` (index Contracts, V262-18; `_QUOTE_PLAN_FIELDS` unchanged; no `last` key, partner 2026-12-03). Frontend: `QuoteStamp.label: string | null`; `quoteLabel(q: QuoteStamp | null | undefined): string | null` in `quote-line.ts`, which V262-19 uses on the trade page.

**Rules** (spec § Quote freshness; index Handoff "The label is computed server-side"; `docs/claude/ui-design.md`):
- The server renders the label; the SPA shows `quote.label` as given and never formats ET/Berlin times itself.
- The label's inputs come from the stamp the API returns (the trade record's `quote` wins, as today) plus the plan's `ticker` / `issued_at` (falling back to the trade's). A legacy trade with no plan and no `issued_at` gets `label: null`. A pre-v171 row still answers `quote: null`.
- `quoteLine` (the first line) does not change. The label is a second, separate line.
- Plan page (`/plans/:id`): the label is its own span under "Alert price", on its own row in the `.tags` flex row at every width (`flex-basis: 100%`), wrapping inside the panel (`overflow-wrap: anywhere`) so nothing overflows at 390 px.
- `tests/admin/test_api_quote_fields.py` reads the store: run `/replicate-prod-db` first (Global Constraints). The new `test_quote_stamp_label.py` calls `_quote_stamp` directly and needs no database.

- [ ] **Step 1: Write the failing server tests**

Create `tests/admin/test_quote_stamp_label.py`:

```python
"""v262: the trade/plan detail's quote carries the server-rendered freshness label."""
import pytest

from swingbot import config
from swingbot.admin.api_v1 import trades as trades_api

_ISSUED = "2026-10-15T15:42:00+00:00"          # Thursday 11:42 ET
_STALE_AT = "2026-10-15T15:35:00+00:00"        # 7 min before issue


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(config, "QUOTE_STALE_SESSION_S", 60.0)
    monkeypatch.setattr(config, "QUOTE_STALE_EXTENDED_S", 300.0)


def _plan(**fields):
    base = {"ticker": "AAPL", "issued_at": _ISSUED, "quote_at": _STALE_AT, "quote_kind": "scan",
            "quote_age_s": None, "quote_session": "regular", "price_confirmed": False}
    return {**base, **fields}


def test_a_still_stale_plan_carries_the_age_label():
    stamp = trades_api._quote_stamp(_plan(), None)
    assert stamp == {"at": _STALE_AT, "kind": "scan", "age_s": None, "session": "regular",
                     "confirmed": False, "label": "as of 11:35 ET (17:35 Berlin) · 7 min old"}


def test_a_confirmed_live_price_has_no_label():
    stamp = trades_api._quote_stamp(_plan(quote_kind="trade", price_confirmed=True,
                                          quote_at="2026-10-15T15:41:58+00:00"), None)
    assert stamp["label"] is None


def test_a_delayed_feed_is_labelled():
    stamp = trades_api._quote_stamp(_plan(quote_kind="yf-1m", price_confirmed=True,
                                          quote_at="2026-10-15T15:41:30+00:00"), None)
    assert stamp["label"] == "yfinance, delayed"


def test_closed_session_reads_last_close():
    plan = _plan(issued_at="2026-10-17T16:00:00+00:00", quote_at=None, quote_session="closed")
    assert trades_api._quote_stamp(plan, None)["label"] == "last close, Fri 16 Oct"


def test_the_trade_record_quote_feeds_the_label_with_the_plan_ticker_and_issue():
    trade = {"ticker": "AAPL", "quote": {"at": _STALE_AT, "kind": "scan", "age_s": 1.2,
                                         "session": "regular", "confirmed": False}}
    plan = _plan(quote_at=None, quote_kind="trade", price_confirmed=True)   # the trade's quote wins
    stamp = trades_api._quote_stamp(plan, trade)
    assert stamp["kind"] == "scan" and stamp["age_s"] == 1.2
    assert stamp["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"


def test_futures_use_their_own_clock():
    plan = _plan(ticker="GC=F", quote_at="2026-10-15T15:38:30+00:00")          # 3.5 min
    assert trades_api._quote_stamp(plan, None)["label"] is None
    plan = _plan(ticker="GC=F")                                                  # 7 min
    assert trades_api._quote_stamp(plan, None)["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"


def test_a_legacy_trade_without_an_issue_time_has_no_label():
    trade = {"ticker": "AAPL", "quote": {"at": _STALE_AT, "kind": "scan", "age_s": None,
                                         "session": "regular", "confirmed": False}}
    assert trades_api._quote_stamp(None, trade)["label"] is None


def test_pre_v171_rows_still_answer_none():
    assert trades_api._quote_stamp({"ticker": "AAPL"}, None) is None
    assert trades_api._quote_stamp(None, {"ticker": "AAPL"}) is None
    assert trades_api._quote_stamp(None, None) is None
```

In `tests/admin/test_api_quote_fields.py`, make the exact-dict asserts carry the new key (their rows have no `issued_at`, so the label is None):

```python
def test_plan_without_a_trade_row_reads_the_plan_fields(seed, logged_in):
    seed(plans=[{**_plan(_PLAN_ID), **_PLAN_QUOTE}])
    assert _quote(logged_in, _PLAN_ID) == {"at": _AT, "kind": "mid", "age_s": 1.7,
                                           "session": "pre-market", "confirmed": True,
                                           "label": None}


def test_the_trade_record_quote_wins_over_the_plan_fields(seed, logged_in):
    seed(plans=[{**_plan(_PLAN_ID, status="ACTIVE"), **_PLAN_QUOTE}],
         trades=[{**_trade(_TRADE_ID, plan_id=_PLAN_ID), "quote": _TRADE_QUOTE}])
    assert _quote(logged_in, _PLAN_ID) == {**_TRADE_QUOTE, "label": None}


def test_legacy_trade_carries_its_quote(seed, logged_in):
    seed(trades=[{**_trade(_TRADE_ID), "quote": _TRADE_QUOTE}])
    assert _quote(logged_in, _TRADE_ID) == {**_TRADE_QUOTE, "label": None}
```

and append one end-to-end case through the route:

```python
def test_the_detail_route_returns_the_label(seed, logged_in, monkeypatch):
    monkeypatch.setattr(trades_api.config, "QUOTE_STALE_SESSION_S", 60.0)
    seed(plans=[{**_plan(_PLAN_ID), "issued_at": "2026-10-15T15:42:00+00:00",
                 "quote_at": "2026-10-15T15:35:00+00:00", "quote_kind": "scan",
                 "quote_age_s": None, "quote_session": "regular", "price_confirmed": False}])
    assert _quote(logged_in, _PLAN_ID)["label"] == "as of 11:35 ET (17:35 Berlin) · 7 min old"
```

- [ ] **Step 2: Run the server tests to verify they fail**

Run `/replicate-prod-db` first (shared `swing-db` container), then, one at a time:
- `python scripts/dev/testrun.py file tests/admin/test_quote_stamp_label.py` — Expected: FAIL (`KeyError: 'label'` / dict mismatch).
- `python scripts/dev/testrun.py file tests/admin/test_api_quote_fields.py` — Expected: FAIL on the four edited/added tests.

- [ ] **Step 3: Implement the server side** — in `swingbot/admin/api_v1/trades.py`

Add with the other `swingbot.core.planning` imports:

```python
from swingbot.core.planning.freshness import label_line
```

Replace `_quote_stamp` (lines 878-891) with:

```python
def _quote_label(stamp: dict, plan: dict | None, trade: dict | None) -> str | None:
    """v262: the freshness line (`freshness.label_line`) from the stamp shown,
    the plan's ticker and its issue time. The SPA renders it as given."""
    p, t = plan or {}, trade or {}
    return label_line(ticker=p.get("ticker") or t.get("ticker") or "", kind=stamp.get("kind"),
                      confirmed=stamp.get("confirmed"), session=stamp.get("session"),
                      quote_at=stamp.get("at"), issued_at=p.get("issued_at") or t.get("issued_at"))


def _quote_stamp(plan: dict | None, trade: dict | None) -> dict | None:
    """The quote a posted plan was built from (v171 D2), or None before v171.

    The trade record's `quote` is written with the trade (V171-20) and wins;
    a plan with no trade row carries the same values as flat fields. No
    read-time upcasting: a row without them answers None and the SPA shows
    n/a (docs/claude/schema-evolution.md). v262 adds `label`, computed from
    those stamped fields (not stored).
    """
    quote = (trade or {}).get("quote")
    if isinstance(quote, dict):
        stamp = {key: quote.get(key) for key, _ in _QUOTE_PLAN_FIELDS}
    elif not plan or plan.get("quote_kind") is None:
        return None
    else:
        stamp = {key: plan.get(field) for key, field in _QUOTE_PLAN_FIELDS}
    return {**stamp, "label": _quote_label(stamp, plan, trade)}
```

- [ ] **Step 4: Run the server tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/admin/test_quote_stamp_label.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/admin/test_api_quote_fields.py` — Expected: PASS.

- [ ] **Step 5: Write the failing frontend tests** — in `frontend/src/app/workspaces/trades/quote-line.spec.ts`

Change the import and the `stamp` factory:

```ts
import { quoteLabel, quoteLine } from './quote-line';

const stamp = (patch: Partial<QuoteStamp> = {}): QuoteStamp => ({
  at: '2026-10-15T13:00:01+00:00', kind: 'trade', age_s: 2.4, session: 'regular', confirmed: true,
  label: null, ...patch,
});
```

Append inside the file (after the `quoteLine` describe block, before the source pins):

```ts
describe('quoteLabel (v262)', () => {
  it('is null before v171, before v262 and when the server has nothing to say', () => {
    expect(quoteLabel(null)).toBeNull();
    expect(quoteLabel(undefined)).toBeNull();
    expect(quoteLabel(stamp())).toBeNull();
    expect(quoteLabel({ ...stamp(), label: undefined } as unknown as QuoteStamp)).toBeNull();
  });
  it('passes the server label through untouched', () => {
    const label = 'as of 11:35 ET (17:35 Berlin) · 7 min old';
    expect(quoteLabel(stamp({ kind: 'scan', confirmed: false, label }))).toBe(label);
    expect(quoteLabel(stamp({ label: 'last close, Fri 16 Oct' }))).toBe('last close, Fri 16 Oct');
    expect(quoteLabel(stamp({ kind: 'yf-1m', label: 'yfinance, delayed' }))).toBe('yfinance, delayed');
  });
  it('never folds the label into the first line', () => {
    expect(quoteLine(stamp({ kind: 'scan', confirmed: false, label: 'as of 11:35 ET (17:35 Berlin) · 7 min old' })))
      .toBe('Price not confirmed live');
  });
});
```

and add to the `v171 page wiring` describe block:

```ts
  it('plan page shows the freshness label on its own wrapping row (v262)', () => {
    const page = src('workspaces/plans/plan-detail.ts');
    expect(page).toContain('@if (quoteLabel(store.detail()?.quote ?? null); as label)');
    expect(page).toContain('<span class="created quote-label">{{ label }}</span>');
    const css = src('workspaces/plans/plan-detail.component.scss');
    const rule = css.match(/\.quote-label\s*\{([^}]*)\}/);
    expect(rule?.[1]).toContain('flex-basis: 100%');
    expect(rule?.[1]).toContain('overflow-wrap: anywhere');
    expect(rule?.[1]).toContain('min-width: 0');
  });
```

- [ ] **Step 6: Run the frontend test to verify it fails**

Run (in `frontend/`): `npx ng test --watch=false --include src/app/workspaces/trades/quote-line.spec.ts`
Expected: FAIL — `quoteLabel` is not exported; `label` is not a `QuoteStamp` key; the plan-page pins do not match.

- [ ] **Step 7: Implement the frontend side**

In `frontend/src/app/api/models.ts`, extend `QuoteStamp` (line 338):

```ts
export interface QuoteStamp {
  at: string | null;
  kind: string | null;
  age_s: number | null;
  session: string | null;
  confirmed: boolean | null;
  /** v262: the server's freshness line (`freshness.label_line`): still-stale
   *  age, last close or delayed feed; null when there is nothing to say. */
  label: string | null;
}
```

In `frontend/src/app/workspaces/trades/quote-line.ts`, append:

```ts
/** v262: the freshness line under the quote line, rendered server-side
 *  (`quote.label`); null before v262 or when there is nothing to say. */
export function quoteLabel(q: QuoteStamp | null | undefined): string | null {
  return q?.label ?? null;
}
```

In `frontend/src/app/workspaces/plans/plan-detail.ts`:
- change the import to `import { quoteLabel, quoteLine } from '../trades/quote-line';`
- directly after the `Alert price` span (line 170) add:

```html
              @if (quoteLabel(store.detail()?.quote ?? null); as label) {
                <span class="created quote-label">{{ label }}</span>
              }
```

- next to `protected readonly quoteLine = quoteLine;` add `protected readonly quoteLabel = quoteLabel;`

In `frontend/src/app/workspaces/plans/plan-detail.component.scss`, after the `.created, .timing` rule add:

```scss
/* v262: the quote's freshness line gets its own row under "Alert price" at
   every width and wraps inside the panel, so nothing overflows at 390 px. */
.quote-label {
  flex-basis: 100%;
  min-width: 0;
  overflow-wrap: anywhere;
}
```

- [ ] **Step 8: Run the frontend tests to verify they pass**

Run (in `frontend/`), one at a time:
- `npx ng test --watch=false --include src/app/workspaces/trades/quote-line.spec.ts` — Expected: PASS.
- `npx ng test --watch=false --include src/app/workspaces/plans/plan-detail.spec.ts` — Expected: PASS (if that spec builds a `QuoteStamp` literal, add `label: null` to it).

- [ ] **Step 9: Check the plan page at three widths** (`docs/claude/ui-design.md` § UI tasks)

With the local instance running on `http://localhost:1234` (built from `.env` credentials, never `admin`/`admin`), pick a plan from the local replica whose stamped `quote_session` is `closed` (it now carries `last close, …`):
- `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` — Expected: exit 0 at 390, 768 and 1440.
- `node frontend/scripts/browse.mjs shots --path /plans/<that plan id> --widths 390,768,1440 --clip .quote-label` — read at most these three clipped images: the label sits on its own row under "Alert price" and wraps with no horizontal overflow at 390.

- [ ] **Step 10: Commit**

```bash
git add swingbot/admin/api_v1/trades.py tests/admin/test_quote_stamp_label.py tests/admin/test_api_quote_fields.py
git commit -m "feat(admin): v262 trades API returns the server-rendered quote freshness label (V262-18)"
git add frontend/src/app/api/models.ts frontend/src/app/workspaces/trades/quote-line.ts frontend/src/app/workspaces/trades/quote-line.spec.ts frontend/src/app/workspaces/plans/plan-detail.ts frontend/src/app/workspaces/plans/plan-detail.component.scss
git commit -m "feat(ui): v262 plan page shows the quote freshness label on its own row (V262-18)"
```

### Task V262-19: Trade detail and position card: the label at three widths

**Model:** sonnet — one optional figure threaded from the page into an existing card row's sub line, plus layout pins and a three-width check.

**Files:**
- Modify: `frontend/src/app/workspaces/trades/position-card.ts` (`PositionFigures.alertPriceLabel`, `positionRows`)
- Modify: `frontend/src/app/workspaces/trades/trade-detail.ts` (import, `positionFigures`)
- Create: `frontend/src/app/workspaces/trades/quote-label-layout.spec.ts`

**Interfaces:**
- Consumes (V262-18): `quoteLabel(q: QuoteStamp | null | undefined): string | null` from `frontend/src/app/workspaces/trades/quote-line.ts`; `QuoteStamp.label`. Existing: `PositionFigures`, `positionRows`, `PositionRow.sub` (`position-card.ts:8-44`); `TradeDetail.positionFigures` (`trade-detail.ts:531-543`), which already passes `alertPrice: quoteLine(...)`.
- Produces: `PositionFigures.alertPriceLabel?: string | null` (optional, so existing fixtures stay valid). Nothing later consumes it.

**Rules** (spec § Quote freshness; `docs/claude/ui-design.md`):
- Trade page (`/trades/:id`, Position card): the label is the `Alert price` row's sub line (`.row-sub`, `display: block`), under the quote line. No new row, no new chip; the row stays hidden when the page passes no `alertPrice`.
- The card already wraps (`:host { overflow-wrap: anywhere; min-width: 0 }`, `dt, dd { min-width: 0 }`); the spec pins those rules so a later style change cannot make the label overflow at 390 px. The card's two-column grid at container width ≥ 640 px is unchanged.
- The label text is the server's (`quote.label`); no TypeScript formatting.

- [ ] **Step 1: Write the failing test** — create `frontend/src/app/workspaces/trades/quote-label-layout.spec.ts`

```ts
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { provideZonelessChangeDetection } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { beforeEach, describe, expect, it } from 'vitest';

import { PositionCard, PositionFigures, positionRows } from './position-card';

const LABEL = 'as of 11:35 ET (17:35 Berlin) · 7 min old';
const base: PositionFigures = { status: 'ACTIVE', shares: 3, positionValue: 300, riskOfLoss: 7.47, openProfitToStop: 12.5,
  sizingMode: 'risk', gapP90Pct: 1.25, gapFragile: false, tp1Pct: 50, breakevenTriggerPct: 60,
  trailAtrMult: 1.5, expiresOn: '2026-10-20', timeExitOn: '2026-10-21', holdCapBars: 10,
  alertPrice: 'Price not confirmed live' };

const alertRow = (f: PositionFigures) => positionRows(f).find(r => r.label === 'Alert price');

describe('position card: quote freshness label (v262)', () => {
  beforeEach(() => TestBed.configureTestingModule({ providers: [provideZonelessChangeDetection()] }));

  it('puts the label under the alert price', () => {
    expect(alertRow({ ...base, alertPriceLabel: LABEL })).toMatchObject({ value: 'Price not confirmed live', sub: LABEL });
    expect(alertRow({ ...base, alertPriceLabel: 'last close, Fri 16 Oct' })?.sub).toBe('last close, Fri 16 Oct');
  });

  it('shows no sub line without a label', () => {
    expect(alertRow(base)?.sub).toBeNull();
    expect(alertRow({ ...base, alertPriceLabel: null })?.sub).toBeNull();
  });

  it('never shows a label without the alert price row', () => {
    const { alertPrice: _unused, ...noPrice } = base;
    expect(alertRow({ ...noPrice, alertPriceLabel: LABEL } as PositionFigures)).toBeUndefined();
  });

  it('renders the label as the row sub line', () => {
    const f = TestBed.createComponent(PositionCard);
    f.componentRef.setInput('figures', { ...base, alertPriceLabel: LABEL });
    f.detectChanges();
    const row = (f.nativeElement as HTMLElement).querySelector('[data-row="Alert price"]')!;
    expect(row.querySelector('.num')!.textContent!.trim()).toBe('Price not confirmed live');
    expect(row.querySelector('.row-sub')!.textContent!.trim()).toBe(LABEL);
  });
});

/* Source pins: jsdom does not lay the page out; Step 4 checks it rendered at 390, 768 and 1440. */
const src = (path: string) => readFileSync(join(process.cwd(), 'src/app', path), 'utf8');

describe('trade page wiring and wrap rules (v262)', () => {
  it('the trade page passes the server label to the position card', () => {
    const page = src('workspaces/trades/trade-detail.ts');
    expect(page).toContain('alertPrice: quoteLine(this.store.detail()?.quote ?? null)');
    expect(page).toContain('alertPriceLabel: quoteLabel(this.store.detail()?.quote ?? null)');
  });

  it('the card wraps long sub lines instead of overflowing', () => {
    const css = src('workspaces/trades/position-card.component.scss');
    expect(css.match(/:host\s*\{([^}]*)\}/)?.[1]).toContain('overflow-wrap: anywhere');
    expect(css.match(/:host\s*\{([^}]*)\}/)?.[1]).toContain('min-width: 0');
    expect(css.match(/\.row-sub\s*\{([^}]*)\}/)?.[1]).toContain('display: block');
    expect(css.match(/dt,\s*dd\s*\{([^}]*)\}/)?.[1]).toContain('min-width: 0');
  });
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run (in `frontend/`): `npx ng test --watch=false --include src/app/workspaces/trades/quote-label-layout.spec.ts`
Expected: FAIL — `alertPriceLabel` is not a `PositionFigures` key (type error), the sub line is null, and the trade-page pin does not match.

- [ ] **Step 3: Implement**

In `frontend/src/app/workspaces/trades/position-card.ts`, add to `PositionFigures` after `alertPrice`:

```ts
  /** v262: the quote's freshness line (`quoteLabel`), shown as the Alert price
   *  row's sub line; null or undefined shows none. */
  alertPriceLabel?: string | null;
```

and change the last `add` call in `positionRows` to:

```ts
  add('Alert price', f.alertPrice ?? null, f.alertPrice ?? '', f.alertPriceLabel ?? null);
```

In `frontend/src/app/workspaces/trades/trade-detail.ts`:
- change the import (line 59) to `import { quoteLabel, quoteLine } from './quote-line';`
- in `positionFigures`, directly after `alertPrice: quoteLine(this.store.detail()?.quote ?? null),` add:

```ts
      alertPriceLabel: quoteLabel(this.store.detail()?.quote ?? null),
```

- [ ] **Step 4: Run the tests and check the trade page at three widths**

Run (in `frontend/`), one at a time:
- `npx ng test --watch=false --include src/app/workspaces/trades/quote-label-layout.spec.ts` — Expected: PASS.
- `npx ng test --watch=false --include src/app/workspaces/trades/position-card.spec.ts` — Expected: PASS (its fixtures carry no label; the Alert price row's `sub` stays null).
- `npx ng test --watch=false --include src/app/workspaces/trades/trade-detail.spec.ts` — Expected: PASS.
- `npx ng test --watch=false --include src/app/workspaces/trades/quote-line.spec.ts` — Expected: PASS (its page pin still finds `alertPrice: quoteLine(...)`).

Then, with the local instance on `http://localhost:1234` (built from `.env` credentials, never `admin`/`admin`), pick a trade whose plan was stamped in a `closed` session (it carries `last close, …`):
- `node frontend/scripts/layout-audit.mjs --base http://localhost:1234` — Expected: exit 0 at 390, 768 and 1440.
- `node frontend/scripts/browse.mjs shots --path /trades/<that id> --widths 390,768,1440 --clip '[data-row="Alert price"]'` — read at most these three clipped images: the label sits under the quote line in the Alert price row, right-aligned with it, and wraps without horizontal overflow at 390.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/app/workspaces/trades/position-card.ts frontend/src/app/workspaces/trades/trade-detail.ts frontend/src/app/workspaces/trades/quote-label-layout.spec.ts
git commit -m "feat(ui): v262 trade page position card shows the quote freshness label (V262-19)"
```

