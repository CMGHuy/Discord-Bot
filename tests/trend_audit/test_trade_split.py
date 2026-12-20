import json
from datetime import date

import pandas as pd
import pytest

from swingbot.core.backtesting.instrument import stats
from swingbot.core.backtesting.trend_audit import family, states
from swingbot.core.backtesting.trend_audit import trade_split as ts

U, D, N, X = states.UP, states.DOWN, states.NEUTRAL, states.UNKNOWN
LONG, SHORT = ts.LONG, ts.SHORT


def test_constants_are_the_spec():
    assert (ts.MIN_AGAINST, ts.Q_MAX, ts.CI) == (30, 0.10, (2.5, 97.5))
    assert (LONG, SHORT) == ("bullish", "bearish")
    assert ts.DROP_KEYS == ("no_r", "no_time", "after_end")
    assert ts._AGAINST == {LONG: D, SHORT: U}


def _row(signal, r, direction=LONG, entry=None, **extra):
    return {"ticker": "AAA", "strategy": "S", "horizon_key": "swing", "entry_date": entry or signal,
            "signal_date": signal, "direction": direction, "r_multiple": r, **extra}


def _write(tmp_path, rows):
    path = tmp_path / "trades.jsonl"
    text = "\n".join(json.dumps(r) for r in rows) + "\n\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_load_drops_and_counts_null_r_missing_time_and_rows_after_end(tmp_path):
    path = _write(tmp_path, [_row("2023-12-29", 1.0), _row("2023-12-31", -1.0),
                             _row("2023-12-28", None), _row("2023-12-28", float("nan")),
                             _row(None, 1.0), _row("2024-01-02", 2.0), _row("2024-01-03", None)])
    kept, drops = ts.load_trade_rows(path)
    assert [r["signal_date"] for r in kept] == ["2023-12-29", "2023-12-31"]
    assert drops == {"no_r": 3, "no_time": 1, "after_end": 1}


@pytest.mark.parametrize("r", ["abc", float("inf"), float("-inf"), [1.0]])
def test_load_drops_non_numeric_and_non_finite_r(tmp_path, r):
    row = _row("2023-12-29", 1.0)
    row["r_multiple"] = r
    kept, drops = ts.load_trade_rows(_write(tmp_path, [row]))
    assert kept == [] and drops == {"no_r": 1, "no_time": 0, "after_end": 0}


@pytest.mark.parametrize("signal", ["", "   ", "garbage"])
def test_load_drops_blank_or_unparseable_time(tmp_path, signal):
    row = _row("2023-12-29", 1.0)
    row["signal_date"] = signal
    kept, drops = ts.load_trade_rows(_write(tmp_path, [row]))
    assert kept == [] and drops == {"no_r": 0, "no_time": 1, "after_end": 0}


def test_load_drops_a_row_missing_the_time_field(tmp_path):
    row = _row("2023-12-29", 1.0)
    del row["signal_date"]
    kept, drops = ts.load_trade_rows(_write(tmp_path, [row]))
    assert kept == [] and drops == {"no_r": 0, "no_time": 1, "after_end": 0}


def test_load_checks_r_before_time(tmp_path):
    kept, drops = ts.load_trade_rows(_write(tmp_path, [_row(None, None)]))
    assert kept == [] and drops == {"no_r": 1, "no_time": 0, "after_end": 0}


def test_load_honours_end_and_r_field_arguments(tmp_path):
    rows = [_row("2022-06-30", None, pnl=1.0), _row("2022-07-01", 2.0, pnl=0.5),
            _row("2022-06-29", 1.0, pnl=None)]
    kept, drops = ts.load_trade_rows(_write(tmp_path, rows), end=date(2022, 6, 30), r_field="pnl")
    assert [r["signal_date"] for r in kept] == ["2022-06-30"]       # end is inclusive
    assert drops == {"no_r": 1, "no_time": 0, "after_end": 1}


def test_load_reads_an_intraday_fill_bar_field(tmp_path):
    rows = [_row("2023-12-29", 1.0, fill_bar="2023-12-29 10:15:00"),
            _row("2024-01-02", 1.0, fill_bar="2024-01-02 09:45:00"),
            _row("2023-12-29", 1.0, fill_bar="not a time")]
    kept, drops = ts.load_trade_rows(_write(tmp_path, rows), time_field="fill_bar")
    assert len(kept) == 1 and drops == {"no_r": 0, "no_time": 1, "after_end": 1}
    assert kept[0]["fill_bar"] == "2023-12-29 10:15:00"


def test_load_of_an_empty_file_keeps_nothing(tmp_path):
    path = tmp_path / "trades.jsonl"
    path.write_text("\n\n", encoding="utf-8")
    assert ts.load_trade_rows(path) == ([], {"no_r": 0, "no_time": 0, "after_end": 0})


IDX = pd.bdate_range("2021-03-01", periods=5)
GENERAL = pd.Series([N, D, D, U, N], index=IDX, dtype=object)


def test_tag_reads_the_label_of_the_signal_session():
    trades = ts.tag([_row("2021-03-02", -1.0, entry="2021-03-03"),
                     _row("2021-03-06", 1.0, SHORT)], GENERAL)
    assert trades[0] == ts.TaggedTrade("2021-03-03", "2021-03-02", LONG, -1.0, D)
    assert trades[1].label == X                              # a Saturday is not a session


def test_tag_reads_the_signal_bar_not_a_shifted_one():
    trades = ts.tag([_row(day, 1.0) for day in ("2021-03-01", "2021-03-04", "2021-03-05")], GENERAL)
    assert [t.label for t in trades] == [N, U, N]


def test_tag_reads_unknown_for_a_non_string_state():
    states_with_nan = pd.Series([float("nan")], index=IDX[:1], dtype=object)
    [trade] = ts.tag([_row("2021-03-01", 1.0)], states_with_nan)
    assert trade.label == X


def test_tag_reads_an_intraday_state_at_the_fill_bar():
    bars = pd.date_range("2021-03-02 09:30", periods=4, freq="15min")
    intraday = pd.Series([N, N, U, U], index=bars, dtype=object)
    row = {"fill_bar": "2021-03-02 10:00:00", "direction": SHORT, "r_multiple": 0.5}
    [trade] = ts.tag([row], intraday, time_field="fill_bar")
    assert (trade.label, trade.entry_date, trade.r_multiple) == (U, "2021-03-02", 0.5)
    assert trade.signal_date == "2021-03-02 10:00:00"


def test_tag_honours_the_r_field_argument():
    [trade] = ts.tag([_row("2021-03-02", None, pnl="1.5")], GENERAL, r_field="pnl")
    assert trade.r_multiple == 1.5 and isinstance(trade.r_multiple, float)


def test_tag_refuses_an_unknown_direction():
    with pytest.raises(ValueError):
        ts.tag([_row("2021-03-02", 1.0, "long")], GENERAL)


def test_tag_of_no_rows_is_empty():
    assert ts.tag([], GENERAL) == []


def T(day, r, label, direction=LONG):
    return ts.TaggedTrade(day, day, direction, r, label)


@pytest.mark.parametrize("trade, expected", [
    (T("2021-01-04", 1.0, D), True), (T("2021-01-04", 1.0, U), False),
    (T("2021-01-04", 1.0, U, SHORT), True), (T("2021-01-04", 1.0, D, SHORT), False),
    (T("2021-01-04", 1.0, X), False), (T("2021-01-04", 1.0, N, SHORT), False),
    (T("2021-01-04", 1.0, N), False), (T("2021-01-04", 1.0, X, SHORT), False),
])
def test_against(trade, expected):
    assert ts.against(trade) is expected


def test_comparison_ids():
    assert family.PARTS == ("general", "intraday") and family.STAGES == (2, 3)
    assert family.comparison_id("general", 2, "G1") == "v270-general-s2-G1"
    assert family.comparison_id("intraday", 3, "D2") == "v270-intraday-s3-D2"
    for bad in (("weekly", 2, "G1"), ("general", 1, "G1"), ("intraday", 4, "D2")):
        with pytest.raises(ValueError):
            family.comparison_id(*bad)


def test_qvalues_are_benjamini_hochberg_in_memory_and_never_touch_the_ledger(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setattr(stats, "LEDGER_PATH", ledger)
    comps = [{"id": "a", "p": 0.01}, {"id": "b", "p": 0.04}, {"id": "c", "p": None},
             {"id": "d", "p": 0.03, "stage": 2}]
    q = family.qvalues(comps)
    assert q == {"a": pytest.approx(0.03), "b": pytest.approx(0.04), "c": None,
                 "d": pytest.approx(0.04)}
    assert not ledger.exists()
    with pytest.raises(ValueError):
        family.qvalues([{"id": "a", "p": 0.1}, {"id": "a", "p": 0.2}])


def test_qvalues_of_an_empty_family_is_empty():
    assert family.qvalues([]) == {}
