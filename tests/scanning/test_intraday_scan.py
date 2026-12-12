"""v259: the intraday trend pass -- off builds nothing, flips once, never raises."""
from datetime import date, datetime, timezone

import pytest

from swingbot import config
from swingbot.core.infra import swallowed as swallowed_mod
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


# --- V259-10b: hold lineage ------------------------------------------------------------

from dataclasses import replace                                   # noqa: E402
from types import SimpleNamespace                                 # noqa: E402

from swingbot.core.scanning import qualify                        # noqa: E402

KEY = ("AAPL", "bullish", "Confluence")
T1120 = datetime(2026, 12, 1, 16, 20, tzinfo=timezone.utc)


def _hold(ticker, minute, *, reason="intraday_trend_down", mode="on", entry=142.1,
          direction="bullish", strategy="Confluence"):
    at = datetime(2026, 12, 1, 16, minute, tzinfo=timezone.utc)
    return dict(session_date=DAY, held_at=at, ticker=ticker, direction=direction,
                strategy=strategy, horizon="4w", reason=reason, mode=mode, sector=None,
                entry=entry, stop=139.5, computed_at=at)


def _plan(direction="bullish", entry=142.1, stop=139.5):
    return SimpleNamespace(ticker="AAPL", direction=direction, strategy="Confluence",
                           horizon_key="4w", trigger_price=entry, stop_loss=stop,
                           entry_context={"atr": 1.0})


def _ctx(state=it.DOWN, mode="shadow", long_on=False, short_on=False, prior=None,
         session_date=DAY):
    return ig.IntradayContext(trend=replace(TREND, state=state), mode=mode, long_on=long_on,
                              short_on=short_on, now=NOW, session_date=session_date,
                              prior_holds=prior or {})


def _row(reason, mode, entry=142.1, sector="Technology"):
    return dict(session_date=DAY, held_at=NOW, ticker="AAPL", direction="bullish",
                strategy="Confluence", horizon="4w", reason=reason, mode=mode, sector=sector,
                entry=entry, stop=139.5, computed_at=NOW)


def test_prior_holds_are_the_first_on_hold_of_each_unreleased_key(shadow, trend_down):
    rows = [_hold("AAPL", 20), _hold("AAPL", 25, entry=143.0),
            _hold("MSFT", 21, mode="shadow"),
            _hold("NVDA", 22), _hold("NVDA", 30, reason="released", entry=150.0),
            _hold("AMD", 23), _hold("AMD", 31, reason="released"), _hold("AMD", 40, entry=99.0),
            _hold("TSLA", 24, direction="bearish", reason="intraday_trend_up")]
    holds = FakeHolds(rows)
    ctx = _pass(holds_repo=holds)
    assert dict(ctx.prior_holds) == {
        KEY: ig.HoldRef(T1120, 142.1, 139.5),
        ("AMD", "bullish", "Confluence"): ig.HoldRef(T1120.replace(minute=23), 142.1, 139.5),
        ("TSLA", "bearish", "Confluence"): ig.HoldRef(T1120.replace(minute=24), 142.1, 139.5)}
    assert holds.reads == [DAY]


def test_a_holds_store_failure_gives_no_prior_holds(shadow, trend_down):
    ctx = _pass(holds_repo=FakeHolds(fail=True))
    assert ctx is not None and dict(ctx.prior_holds) == {}


def _raise_timeout(now_et):
    raise TimeoutError("yahoo")


def _raise_flips(bars, session):
    raise RuntimeError("flips")


@pytest.mark.parametrize("tag, over, broken_flips", [
    ("scan.intraday.fetch", {"fetch": _raise_timeout}, False),
    ("scan.intraday.flips_found", {}, True),
    ("scan.intraday.flips", {"flips_repo": FakeFlips(fail=True)}, False),
    ("scan.intraday.holds", {"holds_repo": FakeHolds(fail=True)}, False),
])
def test_each_guarded_step_degrades_alone_under_its_own_literal_tag(
        shadow, trend_down, two_flips, monkeypatch, tag, over, broken_flips):
    if broken_flips:
        monkeypatch.setattr(it, "flips", _raise_flips)
    def count(name):
        return swallowed_mod.snapshot().get(name, {}).get("count", 0)
    before, pass_before = count(tag), count("scan.intraday.pass")
    ctx = _pass(**over)
    assert ctx is not None and ctx.trend is TREND
    assert (count(tag), count("scan.intraday.pass")) == (before + 1, pass_before)


def test_a_flips_found_failure_still_loads_prior_holds(shadow, trend_down, monkeypatch):
    monkeypatch.setattr(it, "flips", _raise_flips)
    monkeypatch.setattr(it, "usable_bars", lambda bars, *, now_et: bars)
    flips = FakeFlips()
    ctx = _pass(flips_repo=flips)
    assert ctx is not None and flips.rows == {} and ctx.session_date == DAY


def test_a_non_session_day_reads_no_holds(shadow):
    holds = FakeHolds([_hold("AAPL", 20)])
    isc.context_for_pass(datetime(2026, 12, 5, 16, 20, tzinfo=timezone.utc),
                         fetch=lambda now_et: None, flips_repo=FakeFlips(), holds_repo=holds)
    assert holds.reads == []


def test_gate_plan_without_a_context_passes_and_touches_nothing():
    plan = _plan()
    assert isc.gate_plan(plan, None, sector="Technology", repo=Boom()) == ig.Decision(
        ig.PASS, False, None)
    assert plan.entry_context == {"atr": 1.0}


@pytest.mark.parametrize("mode, long_on, action, row_mode", [
    ("shadow", False, ig.PASS, "shadow"),
    ("shadow", True, ig.PASS, "shadow"),
    ("on", True, ig.HOLD, "on"),
    ("on", False, ig.PASS, "shadow"),
])
def test_a_long_against_a_down_trend_is_stamped_and_recorded(mode, long_on, action, row_mode):
    holds, plan = FakeHolds(), _plan()
    decision = isc.gate_plan(plan, _ctx(mode=mode, long_on=long_on), sector="Technology",
                             repo=holds)
    assert (decision.action, decision.would_hold) == (action, True)
    assert plan.entry_context[ig.STAMP_KEY]["would_hold"] is True
    assert plan.entry_context["atr"] == 1.0
    assert holds.rows == [_row("intraday_trend_down", row_mode)]


def test_a_release_is_stamped_and_recorded_once_per_pass():
    holds, plan = FakeHolds(), _plan(entry=143.05)
    ctx = _ctx(state=it.NEUTRAL, mode="on", long_on=True, prior={KEY: ig.HoldRef(T1120, 142.1, 139.5)})
    decision = isc.gate_plan(plan, ctx, sector="Technology", repo=holds)
    assert decision == ig.Decision(ig.PASS, False, None)
    stamp = plan.entry_context[ig.STAMP_KEY]
    assert (stamp["first_entry"], stamp["released_at"]) == (142.1, NOW.isoformat())
    isc.gate_plan(plan, ctx, sector="Technology", repo=holds)      # requote, same pass
    assert holds.rows == [_row("released", "on", entry=143.05)]


def test_a_pass_without_a_prior_hold_stamps_but_writes_nothing():
    holds, plan = FakeHolds(), _plan()
    isc.gate_plan(plan, _ctx(state=it.NEUTRAL), sector=None, repo=holds)
    assert plan.entry_context[ig.STAMP_KEY]["state"] == it.NEUTRAL and holds.rows == []


def test_a_short_against_an_up_trend_records_the_up_reason():
    holds, plan = FakeHolds(), _plan(direction="bearish")
    isc.gate_plan(plan, _ctx(state=it.UP), sector=None, repo=holds)
    assert [(r["direction"], r["reason"], r["mode"]) for r in holds.rows] == [
        ("bearish", "intraday_trend_up", "shadow")]


def test_no_session_date_no_row():
    holds = FakeHolds()
    isc.gate_plan(_plan(), _ctx(session_date=None), sector=None, repo=holds)
    assert holds.rows == []


def test_a_store_failure_never_changes_the_decision():
    decision = isc.gate_plan(_plan(), _ctx(mode="on", long_on=True), sector=None,
                             repo=FakeHolds(fail=True))
    assert decision.action == ig.HOLD


@pytest.fixture
def default_holds(monkeypatch):
    holds = FakeHolds()
    monkeypatch.setattr(isc, "intraday_holds_repo", lambda: holds)
    return holds


def test_gate_plan_defaults_to_the_holds_singleton(default_holds):
    isc.gate_plan(_plan(), _ctx(), sector="Technology")
    assert default_holds.rows == [_row("intraday_trend_down", "shadow")]


def _item(decision, plan=None):
    return SimpleNamespace(plan_v2=plan or _plan(), intraday_decision=decision)


HOLD_DOWN = ig.Decision(ig.HOLD, True, ig.REASON_DOWN)
WOULD_DOWN = ig.Decision(ig.PASS, True, ig.REASON_DOWN)
PLAIN = ig.Decision(ig.PASS, False, None)
PRIOR = {KEY: ig.HoldRef(T1120, 142.1, 139.5)}


@pytest.mark.parametrize("verdict, prior, row", [
    (lambda: qualify.Rejected(_item(HOLD_DOWN), "intraday_trend", ig.REASON_DOWN), None,
     ("intraday_trend_down", "on")),
    (lambda: qualify.Accepted(_item(WOULD_DOWN)), None, ("intraday_trend_down", "shadow")),
    (lambda: qualify.Accepted(_item(PLAIN)), PRIOR, ("released", "on")),
    (lambda: qualify.Accepted(_item(PLAIN)), None, None),
    (lambda: qualify.Rejected(_item(WOULD_DOWN), "trade_decision", "existing_trade"), None,
     ("intraday_trend_down", "shadow")),
    (lambda: qualify.Rejected(_item(PLAIN), "trade_decision", "existing_trade"), PRIOR,
     ("released", "on")),
    (lambda: qualify.Rejected(_item(PLAIN), "trade_decision", "existing_trade"), None, None),
    (lambda: qualify.Rejected(SimpleNamespace(plan_v2=_plan()), "trade_decision",
                              "existing_trade"), None, None),
    (lambda: qualify.Rejected(_item(WOULD_DOWN), "rs", "rs_blocked"), None, None),
    (lambda: qualify.Accepted(SimpleNamespace(plan_v2=_plan())), None, None),
    (lambda: qualify.Accepted(SimpleNamespace(plan_v2=None, intraday_decision=WOULD_DOWN)),
     None, None),
])
def test_record_verdict_writes_the_row_the_verdict_earned(default_holds, verdict, prior, row):
    ctx = _ctx(mode="on", long_on=True, prior=prior)
    written = isc.record_verdict(verdict(), ctx, sector_of={"AAPL": "Technology"})
    assert written is (row is not None)
    assert default_holds.rows == ([] if row is None else [_row(*row)])


@pytest.mark.parametrize(("bars", "stage", "reason"), [
    pytest.param(HOLD_DOWN, "intraday_trend", ig.REASON_DOWN, id="without_a_context_does_nothing"),
    pytest.param(WOULD_DOWN, "trade_decision", "existing_trade", id="under_off_writes_no_trade_decision_row"),
])
def test_record_verdict_without_a_context_writes_nothing(monkeypatch, bars, stage, reason):
    """Merged (v268) from test_record_verdict_without_a_context_does_nothing and
    test_record_verdict_under_off_writes_no_trade_decision_row."""
    monkeypatch.setattr(isc, "intraday_holds_repo", Boom)
    verdict = qualify.Rejected(_item(bars), stage, reason)
    assert isc.record_verdict(verdict, None, sector_of={}) is False


def test_record_verdict_reads_the_sector_or_none(default_holds):
    isc.record_verdict(qualify.Accepted(_item(WOULD_DOWN)), _ctx(), sector_of={})
    assert default_holds.rows[0]["sector"] is None
