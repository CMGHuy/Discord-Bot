"""scripts/ops/rth_guard_check.py: comparison, checkpoint and summary logic --
no network (fetch and eligibility are injected)."""
import ast
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from swingbot.core.marketdata import rth_guard as g

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import rth_guard_check as chk  # noqa: E402

NY = "America/New_York"
WED, THU, FRI, SUN = date(2026, 10, 14), date(2026, 10, 15), date(2026, 10, 16), date(2026, 10, 18)


def _bins(*days, start="04:00", end="19:30"):
    frames = []
    for d in days:
        idx = pd.date_range(f"{d} {start}", f"{d} {end}", freq="30min", tz=NY)
        frames.append(pd.DataFrame({"Open": 100.0, "High": 100.5, "Low": 99.5,
                                    "Close": 100.0, "Volume": 1000.0}, index=idx))
    return pd.concat(frames)


def _daily(bars):
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in bars], name="Date")
    return pd.DataFrame(list(bars.values()), index=idx, columns=list(g.FIELDS), dtype="float64")


def _clean(bins, *days):
    return _daily({d: g.guard_bar(bins, d) for d in days})


def _overnight_high(price=105.0):
    """THU bins plus WED 20:00-23:30 (THU's trade-date overnight), one print at ``price``."""
    bins = pd.concat([_bins(WED, start="20:00", end="23:30"), _bins(THU)])
    bins.loc[pd.Timestamp(f"{WED} 22:00", tz=NY), "High"] = price
    return bins


def test_clean_days_are_checked_and_match():
    bins = _bins(THU, FRI)
    assert chk.check_ticker("AAPL", _clean(bins, THU, FRI), bins, source="alpaca", since=None) == {
        "ticker": "AAPL", "source": "alpaca", "checked": 2, "held": [], "unexplained": [],
        "non_trading_dates": [], "unchecked": []}


def test_an_overnight_high_is_held():
    bins = _overnight_high()
    daily = _daily({THU: {**g.guard_bar(bins, THU), "High": 105.0}})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["unexplained"] == []
    assert row["held"] == [{"date": "2026-10-15", "fields": ["High"], "bucketing": "unexplained",
                            "field_windows": {"High": "trade_date"}}]


def test_an_evening_high_is_unexplained_not_held():
    bins = _bins(THU)
    bins.loc[pd.Timestamp(f"{THU} 18:00", tz=NY), "High"] = 105.0
    daily = _daily({THU: g.rebuild_bar(bins, THU, window="extended")})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == []
    assert row["unexplained"] == [{"date": "2026-10-15", "fields": ["High"], "bucketing": "extended",
                                   "field_windows": {"High": "extended"}}]


def test_the_official_close_inside_the_range_is_clean_and_outside_it_unexplained():
    bins = _bins(THU)
    daily = _clean(bins, THU)
    daily.loc[pd.Timestamp(THU), "Close"] = 100.4         # off the 16:00 cross print, inside 99.5-100.5
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == [] and row["unexplained"] == []
    daily.loc[pd.Timestamp(THU), "Close"] = 103.0
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["held"] == [] and [m["fields"] for m in row["unexplained"]] == [["Close"]]


def test_held_and_unexplained_fields_of_one_day_are_reported_separately():
    bins = _overnight_high()
    guard = g.guard_bar(bins, THU)
    daily = _daily({THU: {**guard, "High": 105.0, "Volume": guard["Volume"] * 1.04}})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert [m["fields"] for m in row["held"]] == [["High"]]
    assert [m["fields"] for m in row["unexplained"]] == [["Volume"]]
    assert row["unexplained"][0]["field_windows"] == {"Volume": "unexplained"}


def test_a_sunday_row_is_listed_not_checked():
    bins = _bins(THU, FRI)
    daily = pd.concat([_clean(bins, THU), _daily({SUN: g.guard_bar(bins, THU)})])
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1 and row["non_trading_dates"] == ["2026-10-18"]


def test_since_and_the_bins_reach_limit_the_checked_days():
    bins = _bins(THU, FRI)
    daily = _daily({WED: g.guard_bar(_bins(WED), WED), **{d: g.guard_bar(bins, d) for d in (THU, FRI)}})
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)["checked"] == 2
    assert chk.check_ticker("AAPL", daily, bins, source="alpaca", since=FRI)["checked"] == 1


def test_a_bin_from_2000_the_evening_before_opens_that_days_reach():
    bins = pd.concat([_bins(WED, start="20:00", end="20:00"), _bins(THU)])
    assert chk._first_day(bins) == THU


def test_a_day_without_regular_bins_is_unchecked():
    bins = pd.concat([_bins(THU), _bins(FRI, end="09:00")])
    daily = _daily({THU: g.guard_bar(bins, THU), FRI: g.guard_bar(bins, THU)})
    row = chk.check_ticker("AAPL", daily, bins, source="alpaca", since=None)
    assert row["checked"] == 1
    assert row["unchecked"] == [{"date": "2026-10-16", "reason": "no-rth-bins"}]


@pytest.mark.parametrize("daily, bins, reason", [
    (None, "bins", "no-daily"), ("empty", "bins", "no-daily"), ("daily", None, "no-bins")])
def test_missing_daily_or_bins_leaves_the_pair_unchecked(daily, bins, reason):
    b = _bins(THU)
    frames = {"bins": b, "daily": _clean(b, THU), "empty": _clean(b, THU).iloc[0:0], None: None}
    row = chk.check_ticker("AAPL", frames[daily], frames[bins], source="alpaca", since=None)
    assert row["checked"] == 0 and row["unchecked"] == [{"date": None, "reason": reason}]


def _r(ticker, source, checked, held=(), unexplained=(), non_trading=(), unchecked=()):
    return {"ticker": ticker, "source": source, "checked": checked, "held": list(held),
            "unexplained": list(unexplained), "non_trading_dates": list(non_trading),
            "unchecked": list(unchecked)}


def test_summarise_counts_held_and_unexplained_per_source():
    rows = [
        _r("A", "alpaca", 10,
           held=[{"date": "2026-10-15", "fields": ["High"], "bucketing": "unexplained",
                  "field_windows": {"High": "trade_date"}}],
           unexplained=[{"date": "2026-10-16", "fields": ["Volume"], "bucketing": "unexplained",
                         "field_windows": {"Volume": "unexplained"}}],
           non_trading=["2026-10-18"]),
        _r("B", "alpaca", 5, unchecked=[{"date": None, "reason": "not-alpaca-eligible"}]),
        _r("A", "yfinance", 9, unexplained=[{"date": "2026-10-16", "fields": ["Open"],
                                             "bucketing": "unexplained"}]),
    ]
    out = chk.summarise(rows)
    assert out["clean"] is False and set(out) == {"sources", "clean"}
    assert out["sources"]["alpaca"] == {
        "pairs": 2, "checked": 15,
        "held": {"days": 1, "tickers": ["A"], "fields": {"High": 1}, "bucketing": {"unexplained": 1},
                 "field_windows": {"High": {"trade_date": 1}}, "last": "2026-10-15"},
        "unexplained": {"days": 1, "tickers": ["A"], "fields": {"Volume": 1},
                        "bucketing": {"unexplained": 1},
                        "field_windows": {"Volume": {"unexplained": 1}}, "last": "2026-10-16"},
        "non_trading_dates": 1, "unchecked": {"not-alpaca-eligible": 1}}
    assert out["sources"]["yfinance"]["held"]["days"] == 0
    assert out["sources"]["yfinance"]["unexplained"]["fields"] == {"Open": 1}


def test_clean_needs_a_checked_day_and_ignores_unexplained_fields():
    assert chk.summarise([])["clean"] is False
    assert chk.summarise([_r("A", "alpaca", 3)])["clean"] is True
    odd = [{"date": "2026-10-16", "fields": ["Volume"], "bucketing": "unexplained"}]
    assert chk.summarise([_r("A", "alpaca", 3, unexplained=odd)])["clean"] is True


class _Fetch:
    def __init__(self, fail=()):
        self.calls, self.fail = [], set(fail)

    def __call__(self, ticker, source):
        self.calls.append((ticker, source))
        if ticker in self.fail:
            raise RuntimeError("boom")
        bins = _bins(THU)
        return _clean(bins, THU), bins


def test_run_checkpoints_each_pair_and_a_restart_skips_finished_ones(tmp_path):
    out, lines, fetch = tmp_path / "rows.jsonl", [], _Fetch()
    rows = chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, fetch,
                   eligible=lambda t: True, log=lines.append)
    assert len(rows) == 4 and len(out.read_text().splitlines()) == 4
    assert lines[-1].startswith("[4/4 100%] MSFT yfinance")
    again = _Fetch()
    assert len(chk.run(["AAPL", "MSFT"], ["alpaca", "yfinance"], out, again,
                       eligible=lambda t: True, log=lines.append)) == 4
    assert again.calls == []


def test_a_failed_fetch_is_retried_and_an_ineligible_ticker_is_not(tmp_path):
    out = tmp_path / "rows.jsonl"
    first = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, _Fetch(fail={"MSFT"}),
                    eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    failed = next(r for r in first if r["ticker"] == "MSFT")
    assert failed["unchecked"] == [{"date": None, "reason": "fetch-failed", "error": "RuntimeError: boom"}]
    retry = _Fetch()
    rows = chk.run(["AAPL", "MSFT", "SAP.DE"], ["alpaca"], out, retry,
                   eligible=lambda t: t != "SAP.DE", log=lambda _m: None)
    assert retry.calls == [("MSFT", "alpaca")]
    by = {r["ticker"]: r for r in rows}
    assert by["MSFT"]["checked"] == 1
    assert by["SAP.DE"]["unchecked"] == [{"date": None, "reason": "not-alpaca-eligible"}]


def test_a_line_cut_by_a_kill_is_ignored(tmp_path):
    out = tmp_path / "rows.jsonl"
    out.write_text(json.dumps(_r("A", "alpaca", 3)) + "\n" + '{"ticker": "MS', encoding="utf-8")
    assert chk.load_rows(out) == [_r("A", "alpaca", 3)]
    assert chk.load_rows(tmp_path / "missing.jsonl") == []


@pytest.mark.parametrize("now, since, expected", [
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), None, (date(2026, 10, 6), FRI)),
    (datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc), date(2026, 10, 12), (date(2026, 10, 12), FRI)),
    (datetime(2026, 10, 16, 15, 0, tzinfo=timezone.utc), None, (date(2026, 10, 5), THU)),
])
def test_check_window_ends_at_the_last_completed_session(now, since, expected):
    assert chk.check_window(now, 10, since) == expected


def test_main_writes_the_summary_and_exits_1_on_a_held_field(tmp_path, capsys):
    bins = _overnight_high()
    bad = _daily({THU: {**g.guard_bar(bins, THU), "High": 105.0}})
    out, summary = tmp_path / "rows.jsonl", tmp_path / "summary.json"
    code = chk.main(["--tickers", "aapl", "--sources", "alpaca", "--days", "10",
                     "--out", str(out), "--summary", str(summary)],
                    fetch=lambda t, s: (bad, bins), now=datetime(2026, 10, 17, 16, 0, tzinfo=timezone.utc))
    data = json.loads(summary.read_text())
    assert code == 1 and data["sources"]["alpaca"]["held"]["days"] == 1
    assert data["window"] == ["2026-10-06", "2026-10-16"] and data["tickers"] == 1
    assert "HELD" in capsys.readouterr().out


def test_main_rejects_an_unknown_source(tmp_path):
    with pytest.raises(SystemExit):
        chk.main(["--sources", "iex", "--out", str(tmp_path / "x.jsonl")], fetch=lambda t, s: (None, None))


def test_frame_adapters_give_yf_columns_on_a_naive_date_index():
    idx = pd.DatetimeIndex(["2026-10-15", "2026-10-16"])
    cols = pd.MultiIndex.from_product([["Adj Close", *g.FIELDS], ["AAPL"]])
    yf = chk._yf_frame(pd.DataFrame(1.0, index=idx, columns=cols))
    assert list(yf.columns) == list(g.FIELDS) and yf.index.name == "Date"
    assert chk._yf_frame(None) is None and chk._yf_frame(pd.DataFrame()) is None
    raw = pd.DataFrame({"open": [1], "high": [2], "low": [0], "close": [1], "volume": [5],
                        "trade_count": [3]}, index=pd.DatetimeIndex(["2026-10-15 13:30"], tz="UTC"))
    assert list(chk._bins_frame(raw).columns) == list(g.FIELDS)
    assert chk._bins_frame(None) is None


ALLOWED = {
    ("swingbot.core.market.session", "NYSE_HOLIDAYS"), ("swingbot.core.market.session", "US_MARKET_TZ"),
    ("swingbot.core.market.session", "last_regular_close"), ("swingbot.core.marketdata", "rth_guard"),
    ("swingbot.core.marketdata", "yf_safe"), ("swingbot", "config"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "AlpacaProvider"),
    ("swingbot.core.marketdata.providers.alpaca_provider", "INTRADAY_DAYS"),
    ("swingbot.core.marketdata.providers.base", "is_alpaca_eligible"),
    ("swingbot.core.marketdata.providers.base", "to_yf_daily"),
    ("swingbot.core.marketdata.watchlist", "load_watchlist"),
}


def test_the_script_imports_only_pre_v266_names_and_the_pure_guard():
    tree = ast.parse((ROOT / "scripts" / "ops" / "rth_guard_check.py").read_text(encoding="utf-8"))
    used = {(n.module, a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)
            and (n.module or "").startswith("swingbot") for a in n.names}
    assert used and used <= ALLOWED
