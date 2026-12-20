"""v267 § 2: the outside-regular feeder between the poll and the state machine.

Outside `regular` a fed plan (ACTIVE or PARTIAL, not v192-waiting) is
evaluated against the completed minute bars since its previous poll, then the
poll print, in time order, each bar adverse extreme first, so a bar touching
both legs books the stop. An observation crossing a leg counts when the
poll's quote accepts it, is logged and skipped outside the widened NBBO, and
without a usable quote counts on the second consecutive observation beyond
that leg (that second one is booked). An observation crossing nothing resets
the counts and is stepped only when it is the sampled poll print, so the
once-per-poll rules still run once per poll; the first poll after a restart
reads no bars and has no counts.

PENDING plans are fed only when their entry rests (V267-12, Handoff 8); after
a fill the same observation is stepped again, so a print through entry and
stop books both (the bracket).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from swingbot.core.infra.swallowed import swallowed
from swingbot.core.market.strategy_types import COMPRESSION_SHORT
from swingbot.core.planning import ext_prints, gap_reclaim
from swingbot.core.planning.plan_engine import runner_floor
from swingbot.core.planning.plan_types import PlanStatus

log = logging.getLogger(__name__)

STOP, TARGET, ENTRY = "stop", "target", "entry"
_FED = frozenset({PlanStatus.ACTIVE, PlanStatus.PARTIAL})
_OPEN = frozenset({PlanStatus.PENDING, PlanStatus.ACTIVE, PlanStatus.PARTIAL})
_FEED_STATUS: dict = {"quotes": None, "minute_bars": None, "at": None}
#: Completed bars only: the bar holding the previous poll had not closed yet.
_BAR_SPAN = timedelta(minutes=1)


def feed_status() -> dict:
    """This process's last outside-regular read; every value None before it."""
    return dict(_FEED_STATUS)


def _planned_risk(plan) -> float:
    return abs(plan.trigger_price - plan.stop_loss)


class ExtFeedMixin:
    """PlanManager's outside-regular feeder. The host supplies _quotes,
    _ext_hits, _last_poll_at, _last_bar, _last_stepped_at, minute_bars_fn, _obs,
    _woken_poll and the V267-10
    leg predicates."""

    def _feed_ext(self, plan, price, now):
        """The events of a fed plan's observations; None = not taken, step it as today."""
        from swingbot.core.planning.plan_manager import _poll_clock, ext_phase
        if not ext_phase(now) or not self._fed(plan):
            self._last_bar.pop(plan.plan_id, None)
            self._last_stepped_at.pop(plan.plan_id, None)
            return None
        if plan.status == PlanStatus.PENDING and not self._rests_entry(plan):
            return []                     # its entry stage steps only in regular
        now = _poll_clock(now)
        quote, events = self._quotes.get(plan.ticker), []
        if self._woken_poll:
            return self._feed_woken(plan, price, quote, now)
        observations, read_to = self._ext_observations(plan, price, now)
        for obs in observations:
            if plan.status not in _OPEN:
                break
            events.extend(self._feed_one(plan, obs, quote, now))
        self._commit_feed(plan, observations, read_to)   # only after every step returned
        return events

    def _feed_woken(self, plan, price, quote, now):
        """v263: a stream-woken pass steps only its own poll print: no minute
        bars and no confirmation counting, which stay with the 60 s tick. A
        print it books still moves the stepped cursor, so the tick never
        replays an older bar."""
        if plan.status not in _OPEN:
            return []
        obs = ext_prints.poll_observation(price, self._print_time(quote, now), quote, now)
        events = self._feed_one(plan, obs, quote, now)
        if events:
            self._last_stepped_at[plan.plan_id] = datetime.fromisoformat(obs.at)
        return events

    @staticmethod
    def _print_time(quote, now) -> str:
        trade_at = getattr(quote, "trade_at", None)
        return (trade_at or now).isoformat()

    def _commit_feed(self, plan, observations, read_to) -> None:
        """Advance the bar cursor and the last stepped print time. A step that
        raised (PlanWriteAborted, LockTimeout) never gets here, so the next poll
        reads the same bars again."""
        if read_to is not None:
            self._last_bar[plan.plan_id] = read_to
        if observations:
            self._last_stepped_at[plan.plan_id] = datetime.fromisoformat(observations[-1].at)

    def _fed(self, plan) -> bool:
        if gap_reclaim.waits_for_open(plan):
            return False                                  # v192 keeps market_phase
        return plan.status in _FED or plan.status == PlanStatus.PENDING

    def _rests_entry(self, plan) -> bool:
        """A PENDING plan's entry rests outside regular: a resting-model limit,
        or a resting-model outlook (next-session) stop entry."""
        from swingbot.core.planning.plan_manager import entry_rests_outside
        return entry_rests_outside(plan)

    def _ext_observations(self, plan, price, now) -> list:
        """(observations, newest bar read): the bars since the previous poll (two
        prints each), then the poll print. The cursor is the caller's to commit."""
        quote = self._quotes.get(plan.ticker)
        bars, read_to = self._minute_bars(plan, now)
        _FEED_STATUS.update(
            quotes=ext_prints.quote_verdict(price, quote, now, 0.0) != ext_prints.CONFIRM,
            at=now.isoformat())
        fresh = self._unstepped(plan, bars)
        return (ext_prints.bar_observations(fresh, plan.direction)
                + [ext_prints.poll_observation(price, self._print_time(quote, now), quote, now)]), read_to

    def _unstepped(self, plan, bars):
        """The bars dated after the last print stepped: a backlog that arrives
        late (bars lagged while sampled polls still stepped) never replays a bar
        that ended before a print already stepped. The bar holding that print
        completed after it, so its rest of the minute is still unread."""
        last = self._last_stepped_at.get(plan.plan_id)
        if bars is None or bars.empty or last is None or bars.index.tz is None:
            return bars
        return bars[bars.index + _BAR_SPAN > last]

    def _bars_since(self, plan):
        """The newest consumed bar's start, else the last poll minus one bar; None at first."""
        last_bar = self._last_bar.get(plan.plan_id)
        if last_bar is not None:
            return last_bar
        last_poll = self._last_poll_at.get(plan.plan_id)
        return None if last_poll is None else last_poll - _BAR_SPAN

    def _minute_bars(self, plan, now):
        since = self._bars_since(plan)
        if since is None or self.minute_bars_fn is None:
            return None, None
        try:
            bars = self.minute_bars_fn(plan.ticker, since, now)
        except Exception as exc:
            swallowed(log, "scan.ext_feed.minute_bars", exc,
                      "ext feed: minute bars failed for %s: %s", plan.ticker, exc,
                      level=logging.DEBUG)
            bars = None
        read = bars is not None and not bars.empty
        _FEED_STATUS["minute_bars"] = read
        return bars, (bars.index.max().to_pydatetime() if read else None)

    def _leg_levels(self, plan, now) -> dict:
        if plan.status == PlanStatus.ACTIVE:
            return {STOP: self._active_stop(plan, now)[0], TARGET: plan.tp1}
        if plan.status == PlanStatus.PARTIAL:
            stop = (plan.working_stop if plan.working_stop is not None
                    else runner_floor(plan.entry_price, plan.tp1))
            return {STOP: stop, TARGET: plan.tp2}
        if plan.status == PlanStatus.PENDING:
            return {ENTRY: plan.trigger_price}
        return {}

    def _crossed_legs(self, plan, price, now) -> set:
        levels, crossed = self._leg_levels(plan, now), set()
        stop, target = levels.get(STOP), levels.get(TARGET)
        if stop is not None and self._stop_hit(plan, price, stop, now):
            crossed.add(STOP)
        if target is not None and self._target_hit(plan, price, target, now):
            crossed.add(TARGET)
        if levels.get(ENTRY) is not None and self._entry_hit(plan, price):
            crossed.add(ENTRY)
        return crossed

    def _feed_one(self, plan, obs, quote, now):
        self._obs = obs
        try:
            crossed = self._crossed_legs(plan, obs.price, now)
            if not self._woken_poll:
                self._reset_legs(plan.plan_id, keep=crossed)
            if not crossed:
                return self._step_uncrossed(plan, obs, quote, now)
            self._after_hold = any(self._ext_hits.get((plan.plan_id, leg), 0)
                                   for leg in crossed)    # a held first print precedes this one
            if not self._admitted(plan, obs, quote, crossed, now):
                return self._held(plan, obs, now)
            self._reset_legs(plan.plan_id, keep=set())
            return self._step_obs(plan, obs, now)
        finally:
            self._obs = None
            self._after_hold = False

    def _step_uncrossed(self, plan, obs, quote, now):
        """A print crossing no leg still moves the extreme, the give-back and the
        structure trail -- one-way ratchets -- so a poll print outside the widened
        NBBO is held like a crossing one, never stepped."""
        if not obs.sampled:
            return []
        if ext_prints.quote_verdict(obs.price, quote, now, _planned_risk(plan)) == ext_prints.REJECT_NBBO:
            log.info("plan %s (%s): %s print %.4f at %s ignored (%s)",
                     plan.plan_id, plan.ticker, obs.source, obs.price, obs.at,
                     ext_prints.REJECT_NBBO)
            return self._held(plan, obs, now)
        return self._step_obs(plan, obs, now)

    def _held(self, plan, obs, now):
        """A crossing poll print not admitted books no leg, but the rule _step
        runs that does not read the print -- the compression short's
        ten-session time exit, priced from the official auction -- still runs
        once per poll. A held bar print adds nothing."""
        if not obs.sampled or plan.strategy != COMPRESSION_SHORT:
            return []
        return self._compression_time_events(plan, now)

    def _admitted(self, plan, obs, quote, crossed, now) -> bool:
        verdict = ext_prints.quote_verdict(obs.price, quote, now, _planned_risk(plan))
        if verdict == ext_prints.ACCEPT:
            return True
        if verdict == ext_prints.REJECT_NBBO:
            log.info("plan %s (%s): %s print %.4f at %s ignored (%s)",
                     plan.plan_id, plan.ticker, obs.source, obs.price, obs.at, verdict)
            return False
        return self._confirmed(plan.plan_id, crossed)

    def _confirmed(self, plan_id, crossed) -> bool:
        if self._woken_poll:
            return False                  # v263: only the 60 s tick confirms
        done_any = False
        for leg in crossed:
            count, done = ext_prints.confirm_step(self._ext_hits.get((plan_id, leg), 0), True)
            self._ext_hits[(plan_id, leg)] = count
            done_any = done_any or done
        return done_any

    def _reset_legs(self, plan_id, *, keep) -> None:
        for key in [k for k in self._ext_hits if k[0] == plan_id and k[1] not in keep]:
            del self._ext_hits[key]

    def _step_obs(self, plan, obs, now):
        was_pending = plan.status == PlanStatus.PENDING
        events = self._step(plan, obs.price, now)
        if was_pending and plan.status == PlanStatus.ACTIVE:
            events = events + self._step(plan, obs.price, now)   # bracket: same print
        return events
