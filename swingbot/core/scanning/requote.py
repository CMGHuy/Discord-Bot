"""v171 D5: the pre-post re-quote. One batched fresh quote for the symbols
about to alert, a re-quote once per symbol per `iter_fresh` call whose quote
aged past QUOTE_MAX_AGE_REQUOTE_S, the 5 s clock from fetch completion to persist, and
(v262) one refetch of a quote past its session's stale limit."""
from __future__ import annotations

import dataclasses
import logging
import time
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, Iterator

from swingbot import config
from swingbot.core.infra.swallowed import swallowed
from swingbot.core.marketdata.shared.kinds import Asker, QuoteDetail
from swingbot.core.planning import freshness
from swingbot.core.planning.rebuild import (RebuildOutcome, RebuildPrice, choose_rebuild_price,
                                            with_quote_time)
from . import alert_timing

log = logging.getLogger(__name__)


def _wants_quote(item) -> bool:
    """Only an item meeting every requirement can alert, so only it is quoted."""
    return getattr(item, "all_requirements_met", True)


def _ticker(item) -> str:
    return item.result.ticker


def _scan_price(item) -> float:
    return getattr(item, "scan_price", None) or item.result.close


def _default_quote_fn(tickers: list[str]) -> dict[str, QuoteDetail]:
    """A fresh fetch at tier 2: a 0 s window is never served from cache."""
    from swingbot.core.marketdata import data
    return data.get_quote_batch(tickers, asker=Asker.REQUOTE, max_age_s=0.0)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _in_session(ticker: str, session: str, now: datetime) -> bool:
    """Equities: any session but closed (and the 23x5 pause, v267). Futures and
    spot metals: Globex open."""
    if freshness.is_spot_or_future(ticker):
        return freshness.futures_market_open(now)
    return session not in ("closed", "pause")


def _issue_at_post(item, price: RebuildPrice, now: datetime) -> None:
    """v262: a kept unconfirmed price that carries a `quote_at` (an in-session
    quote older than REBUILD_PRICE_MAX_AGE_S at the decision; `with_quote_time`
    stamps none in a closed session) moves the plan's `issued_at` to the
    post-time decision's clock (a confirmed rebuild re-attaches, which already
    stamps post time). The refetched quote can be newer than the analysis-time
    stamp, so the label's age (`quote_at` to `issued_at`) is measured at post
    and stays reproducible from stamped fields; the label itself still applies
    the session limit. Only an existing stamp is moved."""
    if price.confirmed or price.quote_at is None:
        return
    plan = item.plan_v2 if getattr(item, "plan_v2", None) is not None else getattr(item, "plan", None)
    if getattr(plan, "issued_at", None):
        plan.issued_at = now.isoformat()


def sum_stats(stats: Iterable[dict]) -> dict:
    """Key-wise sum of `Requote.stats()` dicts over the union of their keys, in
    first-seen order; non-numeric values (bools included) are skipped. `kept`
    and `dropped` count rebuilds, so a held item that passes both the early and
    the end pass counts `kept` twice."""
    total: dict = {}
    for block in stats:
        for key, value in block.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0) + value
    return total


class Requote:
    """Re-quote and rebuild alerting items, flag-gated. May be iterated again."""

    def __init__(self, items, *,
                 quote_fn: Callable[[list[str]], dict[str, QuoteDetail]] | None = None,
                 clock=time.monotonic, now_fn=None):
        self.enabled = bool(config.PLAN_REBUILD_ENABLED)
        self._tickers = list(dict.fromkeys(_ticker(i) for i in items if _wants_quote(i)))
        self._quote_fn = quote_fn if quote_fn is not None else _default_quote_fn
        self._clock = clock
        self._now_fn = now_fn if now_fn is not None else _utc_now
        self._quotes: dict[str, QuoteDetail] = {}
        self._fetched_at: dict[str, float] = {}
        self._ages: dict[str, float] = {}
        self._prices: dict[str, RebuildPrice] = {}
        self._requoted: set[str] = set()
        self._batched = False
        self.kept = 0
        self.dropped = 0
        self._misses = 0
        self._stale_refetches = 0
        self._stale_after = 0

    def _fetch(self, tickers: list[str]) -> None:
        try:
            got = self._quote_fn(list(tickers)) or {}
        except Exception as exc:
            swallowed(log, "scan.requote.fetch", exc, "Re-quote failed for %d symbol(s): %s",
                      len(tickers), exc, exc_info=True)
            got = {}
        done = self._clock()
        for ticker in tickers:
            quote = got.get(ticker)
            if quote is not None:
                self._quotes[ticker] = quote
                self._fetched_at[ticker] = done
            else:
                self._fetched_at.setdefault(ticker, done)

    def _ensure_fresh(self, ticker: str) -> None:
        if not self._batched:
            self._batched = True
            self._fetch(self._tickers)
            return
        if ticker in self._requoted:
            return
        age = self._clock() - self._fetched_at.get(ticker, float("-inf"))
        if age > config.QUOTE_MAX_AGE_REQUOTE_S:
            self._requoted.add(ticker)
            self._fetch([ticker])

    def _refetch_if_stale(self, ticker: str) -> None:
        """v262: one refetch for a quote past its session's stale limit.
        Shares `_requoted` with the 5 s re-quote (one per ticker per `iter_fresh`
        call);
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

    def _price(self, item, ticker: str, now: datetime) -> RebuildPrice:
        quote = self._quotes.get(ticker)
        price = choose_rebuild_price(quote, _scan_price(item), now)
        if _in_session(ticker, price.session, now):
            price = with_quote_time(price, freshness.quote_time(quote))
        return dataclasses.replace(price, fetched_at=self._fetched_at.get(ticker))

    def _rebuild(self, item, rebuild: Callable[[Any, RebuildPrice], RebuildOutcome]) -> RebuildOutcome:
        ticker = _ticker(item)
        self._ensure_fresh(ticker)
        self._refetch_if_stale(ticker)
        alert_timing.stamp(item, "quoted")
        now = self._now_fn()
        outcome = rebuild(item, self._price(item, ticker, now))
        if outcome.kept:
            self._prices[ticker] = outcome.price
            _issue_at_post(item, outcome.price, now)
        return outcome

    def iter_fresh(self, items, *,
                   rebuild: Callable[[Any, RebuildPrice], RebuildOutcome]) -> Iterator:
        """Yield the items to post, each rebuilt at its fresh price; a dropped
        item is logged and never yielded. Flag off: the items, untouched."""
        if not self.enabled:
            yield from items
            return
        self._requoted.clear()          # v263: the re-quote guard is per pass
        for item in items:
            if not _wants_quote(item):
                yield item
                continue
            outcome = self._rebuild(item, rebuild)
            if outcome.kept:
                self.kept += 1
                yield item
                continue
            self.dropped += 1
            result = item.result
            log.info("%s (%s, %s): not posted -- %s (rebuild at %.2f, %s)",
                     result.ticker, result.horizon_key, result.trend, outcome.reason,
                     outcome.price.price, outcome.price.kind)

    def age_at_persist(self, ticker: str) -> float | None:
        """Seconds from the symbol's quote fetch to now, frozen at the first
        call (the persist); a first reading over the limit counts a miss."""
        if ticker in self._ages:
            return self._ages[ticker]
        fetched_at = self._fetched_at.get(ticker)
        if fetched_at is None:
            return None
        age = round(self._clock() - fetched_at, 2)
        self._ages[ticker] = age
        if age > config.QUOTE_MAX_AGE_REQUOTE_S:
            self._misses += 1
        return age

    def price_for(self, ticker: str) -> RebuildPrice | None:
        """The price the symbol's last kept item was built from."""
        return self._prices.get(ticker)

    @property
    def misses(self) -> int:
        return self._misses

    def stats(self) -> dict:
        return {"kept": self.kept, "dropped": self.dropped, "misses": self._misses,
                "stale_refetches": self._stale_refetches, "stale_after": self._stale_after}
