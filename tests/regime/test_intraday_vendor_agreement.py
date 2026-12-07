"""v259 V259-4: Yahoo vs v162-store intraday trend agreement (spec § 1 Live input)."""
from __future__ import annotations

import json
from datetime import date, datetime

import pandas as pd
import pytest

from scripts.reports import intraday_vendor_agreement as iva
from swingbot.core.market import intraday_trend as it
from tests.market.test_intraday_trend_bars import TODAY, day_bars, flat_history, session_days

YESTERDAY = date(2026, 11, 24)
RISING = [100 + 0.25 * b for b in range(26)]
FALLING = [100 - 0.25 * b for b in range(26)]


def with_today(closes):
    return pd.concat([flat_history(10, YESTERDAY), day_bars(TODAY, closes)])   # 11 sessions


def test_constants():
    assert iva.AGREEMENT_FLOOR == 0.95
    assert iva.YAHOO_PERIOD_DAYS == 60
    assert iva.WARMUP_SESSIONS == it.HISTORY_SESSIONS - 1


def test_identical_vendors_agree_on_every_compared_bar():
    frame = with_today(RISING)
    result = iva.agreement(frame, frame.copy())
    compared = [d.isoformat() for d in session_days(2, TODAY)]          # sessions 10 and 11
    assert (result.sessions, result.bars, result.agreeing, result.share) == (2, 50, 50, 1.0)
    assert result.by_session == {day: 1.0 for day in compared}


def test_a_session_where_the_vendors_disagree_is_counted():
    result = iva.agreement(with_today(RISING), with_today(FALLING))
    assert result.by_session[YESTERDAY.isoformat()] == 1.0
    assert result.by_session[TODAY.isoformat()] == pytest.approx(3 / 25)   # only the opening reads agree
    assert result.share == pytest.approx((25 + 3) / 50)


def test_only_bars_both_vendors_hold_are_compared():
    yahoo = flat_history(11, TODAY)
    store = yahoo.drop(pd.Timestamp(datetime(2026, 11, 25, 12, 0)))
    result = iva.agreement(yahoo, store)
    assert (result.bars, result.share) == (49, 1.0)


def test_warmup_sessions_and_both_unknown_bars_are_not_compared():
    short = flat_history(3, TODAY)                 # inside the warm-up: nothing to compare
    assert iva.agreement(short, short.copy()) == iva.Agreement(0, 0, 0, None, {})


def test_no_overlap_or_empty_frames_compare_nothing():
    yahoo = flat_history(11, TODAY)
    store = flat_history(11, date(2026, 9, 30))
    assert iva.agreement(yahoo, store).share is None
    empty = yahoo.iloc[0:0]
    assert iva.agreement(empty, yahoo).bars == 0


def _write_store(root, frame):
    path = root / "15min" / "SPY.csv"
    path.parent.mkdir(parents=True)
    out = frame.copy()
    out.index.name = "Datetime"
    out.to_csv(path)


def _patch_yahoo(monkeypatch, frame):
    asked = []

    def fake(period_days, **kwargs):
        asked.append(period_days)
        return frame
    monkeypatch.setattr(iva.spy_intraday, "download_spy_15m", fake)
    return asked


def test_main_writes_the_json_and_passes(tmp_path, monkeypatch, capsys):
    frame = with_today(RISING)
    _write_store(tmp_path / "store", frame)
    asked = _patch_yahoo(monkeypatch, frame)
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert set(payload) == {"sessions", "bars", "agreeing", "share", "floor", "passes",
                            "computed_at"}
    assert (payload["sessions"], payload["bars"], payload["share"]) == (2, 50, 1.0)
    assert (payload["floor"], payload["passes"]) == (0.95, True)
    assert datetime.fromisoformat(payload["computed_at"]).tzinfo is not None
    assert asked == [60]
    assert "PASS" in capsys.readouterr().out


def test_main_below_the_floor_says_so(tmp_path, monkeypatch, capsys):
    _write_store(tmp_path / "store", with_today(FALLING))
    _patch_yahoo(monkeypatch, with_today(RISING))
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["passes"] is False
    assert "BELOW FLOOR" in capsys.readouterr().out


@pytest.mark.parametrize("yahoo_missing", [True, False])
def test_main_with_a_missing_input_writes_an_unmeasured_json(tmp_path, monkeypatch, yahoo_missing):
    frame = flat_history(11, TODAY)
    if not yahoo_missing:
        _patch_yahoo(monkeypatch, frame)               # store root left empty
    else:
        _write_store(tmp_path / "store", frame)
        _patch_yahoo(monkeypatch, None)
    out = tmp_path / "agreement.json"
    assert iva.main(["--json", str(out), "--store", str(tmp_path / "store")]) == 2
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert (payload["sessions"], payload["share"], payload["passes"]) == (0, None, False)


def test_json_path_is_required():
    with pytest.raises(SystemExit):
        iva.main([])
