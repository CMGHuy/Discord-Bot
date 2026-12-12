"""v266 V266-5: truncation parity (NO-LOOKAHEAD). A scan at 22:00 on D, at
02:00 and 08:00 on D+1 (pre-market), and after an early close, each fed the
frame daily_delta._with_forming builds from a provider frame that already
holds a D+1-dated partial overnight bar, sees exactly the bars, the SPY
context and the signals of a replay of the frame cut at D. A failure here is
a lookahead leak: report it, never loosen the test."""
import datetime as dt
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from swingbot import config
from swingbot.core.market import market_context, session
from swingbot.core.marketdata import daily_delta as dd
from swingbot.core.scanning import strategy_pass as sp
from tests.helpers import make_ohlcv
from tests.scanning.test_engine_v2_plans import _structured_df

ET = session.US_MARKET_TZ
OHLCV = ["Open", "High", "Low", "Close", "Volume"]
HORIZON_KEYS = ("2w", "4w", "3m")
REPO = Path(__file__).resolve().parents[2]

#: (D: last completed session, D+1: the next trade date, the scan instant)
CASES = [
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 23, 22, 0, tzinfo=ET), id="22:00-on-D"),
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 24, 2, 0, tzinfo=ET), id="02:00-on-D+1"),
    pytest.param(date(2026, 11, 23), date(2026, 11, 24), dt.datetime(2026, 11, 24, 8, 0, tzinfo=ET), id="08:00-on-D+1"),
    pytest.param(date(2026, 11, 27), date(2026, 11, 30), dt.datetime(2026, 11, 27, 14, 0, tzinfo=ET), id="early-close"),
]


def _on_sessions(values: pd.DataFrame, end: date) -> pd.DataFrame:
    """`values` re-dated onto the NYSE sessions ending on `end` (no holiday rows)."""
    days = session.nyse_calendar().sessions(date(2025, 1, 2), end)[-len(values):]
    out = values[OHLCV].iloc[-len(days):].astype("float64").copy()
    out.index = pd.DatetimeIndex([pd.Timestamp(d) for d in days], name="Date")
    out.attrs = {}
    return out


def _stock(end: date) -> pd.DataFrame:
    return _on_sessions(_structured_df(), end)


def _spy(end: date) -> pd.DataFrame:
    closes = 400.0 * np.cumprod(np.full(180, 1.0005))
    return _on_sessions(make_ohlcv(list(closes), spread=0.006), end)


def _partial(frame: pd.DataFrame, day: date) -> pd.DataFrame:
    """A D+1-dated bar of partial overnight prints, far outside the frame's range:
    if it reached a level, an indicator or the SPY context, the result would move."""
    last = float(frame["Close"].iloc[-1])
    return pd.DataFrame({"Open": [last], "High": [last * 1.2], "Low": [last * 0.8],
                         "Close": [last * 1.15], "Volume": [5e6]},
                        index=pd.DatetimeIndex([pd.Timestamp(day)], name="Date"))


def _live(persisted: pd.DataFrame, nxt: date, now: dt.datetime) -> pd.DataFrame:
    """What the scan is handed: _with_forming over the persisted bars and a provider
    frame that ends in the partial D+1 bar, keyed on the calendar today."""
    provider = pd.concat([persisted, _partial(persisted, nxt)])
    provider.attrs["source"] = "alpaca"
    return dd._with_forming(persisted, provider, now.astimezone(ET).date())


def _old_completed(df, now):
    """The pre-v266 predicate, kept here only to show where it leaked."""
    if df.index[-1].date().isoformat() == session.session_date(now) and session.is_regular_session(now):
        return df.iloc[:-1]
    return df


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_fixture_really_hands_the_scan_a_d_plus_1_bar(d, nxt, now):
    live = _live(_stock(d), nxt, now)
    assert live.index[-1] == pd.Timestamp(nxt)
    assert live.index[-2] == pd.Timestamp(d)


@pytest.mark.parametrize("d, nxt, now", CASES[1:3])
def test_the_old_rule_leaked_the_partial_bar_before_the_open(d, nxt, now):
    assert _old_completed(_live(_stock(d), nxt, now), now).index[-1] == pd.Timestamp(nxt)


@pytest.mark.parametrize("model", ["23x5", "rth"])
@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_completed_live_frame_is_the_replay_frame(monkeypatch, d, nxt, now, model):
    monkeypatch.setattr(config, "SESSION_MODEL", model, raising=False)
    replay = _stock(d)
    pd.testing.assert_frame_equal(sp.completed_frame(_live(replay, nxt, now), now), replay)


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_context_attached_before_the_cut_equals_the_replay_context(d, nxt, now):
    """scan_run attaches SPY context to the raw frame, then the pass cuts it."""
    stock, spy = _stock(d), _spy(d)
    live = sp.completed_frame(market_context.attach(_live(stock, nxt, now), spy_df=_live(spy, nxt, now)), now)
    replay = market_context.attach(stock, spy_df=spy)
    pd.testing.assert_frame_equal(live, replay)


@pytest.mark.parametrize("horizon", HORIZON_KEYS)
@pytest.mark.parametrize("d, nxt, now", CASES)
def test_live_signals_equal_the_replay_signals(d, nxt, now, horizon):
    """The real entry rules over the live inputs (cut stock, raw SPY) and the replay inputs."""
    stock, spy = _stock(d), _spy(d)
    live = sp.strategy_signals(sp.completed_frame(_live(stock, nxt, now), now), horizon,
                               spy_df=_live(spy, nxt, now))
    replay = sp.strategy_signals(stock, horizon, spy_df=spy)
    assert live == replay


def _pass_emits(monkeypatch, frame: pd.DataFrame, spy: pd.DataFrame, now: dt.datetime) -> list:
    seen = []
    monkeypatch.setattr(sp, "_emit_signal", lambda result, df, **kw: seen.append(
        (kw["strategy"], kw["direction"], kw["horizon"], kw["bar_date"], len(df), df.index[-1])))
    monkeypatch.setattr(sp, "_shadow_step", lambda *a, **k: None)
    # A probe signal on every horizon: the real rules fire nothing on this fixture's
    # last bar, and an empty list on both sides would prove nothing.
    monkeypatch.setattr(sp, "strategy_signals", lambda df, horizon, *, spy_df: [("Probe", "bullish")])
    monkeypatch.setattr(sp, "swallowed", lambda *a, **k: pytest.fail(f"strategy pass swallowed: {a[2:]}"))
    sp.run_strategy_pass(["T"], {"T": frame}, now=now, horizons=list(HORIZON_KEYS), spy_df=spy,
                         regimes=None, rs_combined_of=lambda t: None, mode="shadow",
                         live_allow=set(), trade_log=None, plan_store=None)
    return seen


@pytest.mark.parametrize("d, nxt, now", CASES)
def test_the_strategy_pass_emits_what_a_replay_at_d_emits(monkeypatch, d, nxt, now):
    """run_strategy_pass cuts the raw frame itself; every emit must sit on bar D."""
    stock, spy = _stock(d), _spy(d)
    after_close = dt.datetime(d.year, d.month, d.day, 17, 0, tzinfo=ET)    # replay: D is complete, nothing later exists
    live = _pass_emits(monkeypatch, _live(stock, nxt, now), _live(spy, nxt, now), now)
    replay = _pass_emits(monkeypatch, stock, spy, after_close)
    assert live == replay
    assert len(live) == len(HORIZON_KEYS)
    assert all(bar_date == d.isoformat() and last == pd.Timestamp(d) for _, _, _, bar_date, _, last in live)


def test_replay_never_calls_completed_frame():
    """The replay indexes bar t of a frame cut at t; it never needs the live cut."""
    hits = [str(p.relative_to(REPO)) for p in (REPO / "swingbot" / "core" / "backtesting").rglob("*.py")
            if "completed_frame" in p.read_text(encoding="utf-8")]
    assert hits == []
