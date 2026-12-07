"""v259: the intraday trend pass -- off builds nothing, flips once, never raises."""
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.market import intraday_trend as it
from swingbot.core.scanning import intraday_gate as ig
from swingbot.core.scanning import intraday_scan as isc

NOW = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)          # Tuesday 11:20 ET
NOW_ET = datetime(2026, 12, 1, 11, 20)
DAY = date(2026, 12, 1)
FRAME = object()                                                  # stands in for the bars
TREND = it.IntradayTrend(state=it.DOWN, since=datetime(2026, 12, 1, 11, 15),
                         last_bar_close=datetime(2026, 12, 1, 11, 15), vwap=651.25,
                         ema_fast=650.5, ema_slow=651.0, raw_state=it.DOWN, reason=None)
FLIPS = [it.Flip(datetime(2026, 12, 1, 10, 45), it.NEUTRAL, it.UP, 652.0, 651.5, 652.2, 651.9),
         it.Flip(datetime(2026, 12, 1, 11, 15), it.UP, it.DOWN, 650.5, 651.25, 650.5, 651.0)]


class Boom:
    def __getattr__(self, name):
        raise AssertionError(f"touched under off: {name}")


class FakeFlips:
    """insert_flip as V259-8: write-once on (session_date, flipped_at), counted notice."""

    def __init__(self, fail=False):
        self.rows, self.events, self.fail = {}, [], fail

    def insert_flip(self, row, *, notice_for=None):
        if self.fail:
            raise RuntimeError("db down")
        key = (row["session_date"], row["flipped_at"])
        if key in self.rows:
            return False
        self.rows[key] = row
        count = sum(1 for day, _ in self.rows if day == row["session_date"])
        event = notice_for(count) if notice_for is not None else None
        if event is not None:
            self.events.append(event)
        return True


class FakeHolds:
    """holds_on / insert as V259-8b, over a list."""

    KEY = ("session_date", "ticker", "direction", "strategy", "horizon", "held_at")

    def __init__(self, rows=(), fail=False):
        self.rows, self.fail, self.reads = list(rows), fail, []

    def holds_on(self, day):
        self.reads.append(day)
        if self.fail:
            raise RuntimeError("db down")
        return [dict(row, doc={}) for row in self.rows if row["session_date"] == day]

    def insert(self, row):
        if self.fail:
            raise RuntimeError("db down")
        key = tuple(row[k] for k in self.KEY)
        if any(tuple(r[k] for k in self.KEY) == key for r in self.rows):
            return False
        self.rows.append(dict(row))
        return True


@pytest.fixture
def shadow(monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", "shadow")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_SIMPLE_ID", "555")


@pytest.fixture
def trend_down(monkeypatch):
    seen = {}

    def classify(bars, *, now_et, session):
        seen.update(bars=bars, now_et=now_et, session=session)
        return TREND
    monkeypatch.setattr(it, "classify", classify)
    return seen


@pytest.fixture
def two_flips(monkeypatch):
    seen = {}

    def usable(bars, *, now_et):
        seen.update(bars=bars, now_et=now_et)
        return "USABLE"

    def flips(bars, session):
        assert bars == "USABLE"            # never the raw frame: a forming bar must not count
        seen["session"] = session
        return list(FLIPS)
    monkeypatch.setattr(it, "usable_bars", usable)
    monkeypatch.setattr(it, "flips", flips)
    return seen


def _pass(**over):
    kwargs = dict(fetch=lambda now_et: FRAME, flips_repo=FakeFlips(), holds_repo=FakeHolds())
    kwargs.update(over)
    return isc.context_for_pass(NOW, **kwargs)


@pytest.mark.parametrize("raw, mode", [("off", "off"), ("bogus", "off"), ("", "off"),
                                       (None, "off"), (" SHADOW ", "shadow"), ("on", "on")])
def test_mode_is_normalised_and_unknown_is_off(monkeypatch, raw, mode):
    monkeypatch.setattr(config, "INTRADAY_TREND_MODE", raw)
    assert isc.intraday_mode() == mode


def test_off_builds_nothing_and_fetches_nothing():
    assert config.INTRADAY_TREND_MODE == "off"       # the autouse pin (V259-5)

    def fetch(now_et):
        raise AssertionError("fetched under off")
    assert isc.context_for_pass(NOW, fetch=fetch, flips_repo=Boom(), holds_repo=Boom()) is None


def test_the_shadow_context_is_one_snapshot(shadow, trend_down, monkeypatch):
    monkeypatch.setattr(config, "INTRADAY_TREND_LONG", True)
    ctx = _pass()
    assert (ctx.trend, ctx.mode, ctx.long_on, ctx.short_on) == (TREND, "shadow", True, False)
    assert (ctx.now, ctx.session_date, dict(ctx.prior_holds)) == (NOW, DAY, {})
    assert trend_down["bars"] is FRAME and trend_down["now_et"] == NOW_ET
    assert trend_down["now_et"].tzinfo is None and trend_down["session"].day == DAY


def test_a_failed_fetch_reads_unknown_and_writes_no_flip(shadow):
    flips = FakeFlips()

    def fetch(now_et):
        raise TimeoutError("yahoo")
    ctx = _pass(fetch=fetch, flips_repo=flips)
    assert ctx.trend.state == it.UNKNOWN and ctx.trend.reason == it.REASON_STALE
    assert flips.rows == {}


def test_flips_are_cut_to_closed_bars_stored_in_utc_and_noticed_once(shadow, trend_down,
                                                                     two_flips):
    flips = FakeFlips()
    _pass(flips_repo=flips)
    assert two_flips["bars"] is FRAME and two_flips["now_et"] == NOW_ET
    assert two_flips["session"].day == DAY
    rows = list(flips.rows.values())
    assert [r["flipped_at"] for r in rows] == [datetime(2026, 12, 1, 15, 45, tzinfo=timezone.utc),
                                               datetime(2026, 12, 1, 16, 15, tzinfo=timezone.utc)]
    assert rows[1] == {"session_date": DAY, "flipped_at": datetime(2026, 12, 1, 16, 15,
                                                                   tzinfo=timezone.utc),
                       "from_state": "UP", "to_state": "DOWN", "spy_close": 650.5,
                       "vwap": 651.25, "ema_fast": 650.5, "ema_slow": 651.0, "computed_at": NOW}
    assert [(e["payload"]["count"], e["payload"]["mode"]) for e in flips.events] == [
        (1, "shadow"), (2, "shadow")]
    assert {e["target_channel_id"] for e in flips.events} == {"555"}
    _pass(flips_repo=flips)                                     # next pass, same flips
    assert len(flips.events) == 2                               # a lost insert never reposts


@pytest.mark.parametrize("to_state, long_on, short_on, mode, words", [
    (it.DOWN, True, False, "on", "on"), (it.DOWN, False, True, "on", "shadow"),
    (it.UP, False, True, "on", "on"), (it.UP, True, False, "on", "shadow"),
    (it.NEUTRAL, True, False, "on", "on"), (it.NEUTRAL, False, False, "on", "shadow"),
    (it.DOWN, True, True, "shadow", "shadow"),
])
def test_the_notice_words_the_mode_its_direction_runs_in(to_state, long_on, short_on, mode,
                                                         words):
    assert isc._notice_mode(to_state, mode, long_on, short_on) == words


def test_a_flips_store_failure_keeps_the_trend(shadow, trend_down, two_flips):
    ctx = _pass(flips_repo=FakeFlips(fail=True))
    assert ctx is not None and ctx.trend is TREND


def test_a_non_session_day_reads_no_store_and_has_no_session(shadow):
    saturday = datetime(2026, 12, 5, 16, 20, tzinfo=timezone.utc)
    flips, holds = FakeFlips(), FakeHolds()
    ctx = isc.context_for_pass(saturday, fetch=lambda now_et: None, flips_repo=flips,
                               holds_repo=holds)
    assert ctx.trend.state == it.OFF_HOURS and ctx.session_date is None
    assert flips.rows == {} and dict(ctx.prior_holds) == {}


def test_pre_market_is_off_hours_with_the_day_known(shadow):
    early = datetime(2026, 12, 1, 8, 9, tzinfo=timezone.utc)      # 03:09 ET
    ctx = isc.context_for_pass(early, fetch=lambda now_et: None, flips_repo=FakeFlips(),
                               holds_repo=FakeHolds())
    assert ctx.trend.state == it.OFF_HOURS and ctx.session_date == DAY


def test_any_other_failure_is_none_never_raised(shadow, monkeypatch):
    def broken(day):
        raise RuntimeError("calendar")
    monkeypatch.setattr(it, "session_hours", broken)
    assert _pass() is None


def test_a_naive_clock_is_refused_as_none(shadow, trend_down):
    assert isc.context_for_pass(datetime(2026, 12, 1, 16, 20), fetch=lambda now_et: FRAME,
                                flips_repo=FakeFlips(), holds_repo=FakeHolds()) is None
