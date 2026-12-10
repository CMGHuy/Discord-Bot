"""v255 §3: the R distribution and daily-R bodies, fed `all_raw` (no database)."""
from __future__ import annotations

import statistics

import pytest

from swingbot.core.analytics import metrics
from swingbot.core.analytics.journal import build_entry
from swingbot.core.analytics.page_bodies import (
    R_BIN_HI, R_BIN_LO, R_BIN_WIDTH, daily_r_body, r_histogram_body,
)
from swingbot.core.analytics.scope import BookScope


def _t(i, r, *, day="2026-04-01", hour=16, ledger="main", strategy="RSI",
       direction="bullish", horizon="1m", status=None):
    """Closed trade, entry 100, risk 5, whose metrics.r_multiple is exactly `r`;
    r=None builds a zero-risk trade (R not computable)."""
    entry, sign = 100.0, 1.0 if direction == "bullish" else -1.0
    stop = entry if r is None else entry - sign * 5.0
    exit_price = entry if r is None else entry + sign * r * 5.0
    return {"id": f"t{i}", "ticker": f"T{i}", "strategy": strategy, "horizon_key": horizon,
            "direction": direction, "status": status or ("win" if (r or 0) > 0 else "loss"),
            "entry": entry, "stop_loss": stop, "exit_price": exit_price, "legs": [],
            "opened_at": f"{day}T14:00:00+00:00", "closed_at": f"{day}T{hour:02d}:00:00+00:00",
            "ledger": ledger}


def _book(rs, **kw):
    return [_t(i, r, **kw) for i, r in enumerate(rs)]


def _hist(trades, **scope):
    return r_histogram_body(BookScope(**scope), all_raw=trades)


def _daily(trades, **scope):
    return daily_r_body(BookScope(**scope), all_raw=trades)


def test_bin_constants():
    assert (R_BIN_WIDTH, R_BIN_LO, R_BIN_HI) == (0.5, -2.0, 4.0)


def test_fourteen_bins_with_open_ends_that_sum_to_n():
    body = _hist(_book([-3.0, -1.0, 0.25, 1.0, 2.0, 5.5]))
    bins = body["bins"]
    assert len(bins) == 14
    assert (bins[0]["lo"], bins[0]["hi"]) == (None, -2.0)
    assert (bins[1]["lo"], bins[1]["hi"]) == (-2.0, -1.5)
    assert (bins[12]["lo"], bins[12]["hi"]) == (3.5, 4.0)
    assert (bins[13]["lo"], bins[13]["hi"]) == (4.0, None)
    assert sum(b["n"] for b in bins) == body["n"] == 6
    assert bins[0]["n"] == 1 and bins[13]["n"] == 1


@pytest.mark.parametrize("r,index", [(-2.01, 0), (-2.0, 1), (-1.5, 2), (-0.01, 4), (0.0, 5),
                                     (0.49, 5), (0.5, 6), (3.99, 12), (4.0, 13), (9.0, 13)])
def test_bins_are_half_open_lo_inclusive(r, index):
    bins = _hist(_book([r]))["bins"]
    assert [i for i, b in enumerate(bins) if b["n"]] == [index]


def test_mean_median_and_the_mean_without_the_top_trade():
    body = _hist(_book([3.0, -1.0, -1.0, 0.5, 2.0]))
    assert body["mean_r"] == pytest.approx(0.7)
    assert body["median_r"] == pytest.approx(0.5)
    assert body["mean_r_ex_top"] == pytest.approx(0.125)     # 3.0 dropped: 0.5 / 4


def test_the_ex_top_mean_drops_exactly_one_of_two_tied_best_trades():
    assert _hist(_book([2.0, 2.0, -1.0]))["mean_r_ex_top"] == pytest.approx(0.5)


def test_one_trade_has_no_ex_top_mean():
    body = _hist(_book([1.5]))
    assert (body["mean_r"], body["median_r"], body["mean_r_ex_top"]) == (1.5, 1.5, None)


def test_an_empty_scope_is_an_answer_not_an_error():
    body = _hist([])
    assert body["bins"] == [] and body["n"] == 0 and body["skipped_n"] == 0
    assert (body["mean_r"], body["median_r"], body["mean_r_ex_top"], body["as_of"]) == (None,) * 4
    assert body["scope"]["ledger"] == "main"


def test_trades_without_a_computable_r_are_skipped_and_counted():
    body = _hist(_book([1.0, None, -1.0]))
    assert body["n"] == 2 and body["skipped_n"] == 1
    assert sum(b["n"] for b in body["bins"]) == 2


def test_open_trades_are_not_in_the_distribution():
    trades = _book([1.0]) + [_t(9, 2.0, status="open")]
    assert _hist(trades)["n"] == 1


def test_the_default_ledger_is_main_and_both_adds_weak():
    trades = _book([1.0]) + [_t(9, -1.0, ledger="weak")]
    assert _hist(trades)["n"] == 1
    assert _hist(trades, ledger="weak")["n"] == 1
    assert _hist(trades, ledger="both")["n"] == 2


def test_scope_filters_reach_the_distribution():
    trades = [_t(0, 1.0, strategy="RSI"), _t(1, -1.0, strategy="Fibonacci"),
              _t(2, 2.0, direction="bearish", day="2026-05-02")]
    assert _hist(trades, strategy="Fibonacci")["n"] == 1
    assert _hist(trades, direction="bearish")["mean_r"] == pytest.approx(2.0)
    assert _hist(trades, start="2026-05-01", end="2026-05-31")["n"] == 1


def test_mean_and_median_match_the_journal_r_realized():
    trades = _book([1.25, -1.0, 0.4, 2.6])
    realized = [build_entry(t, None)["r_realized"] for t in trades]
    body = _hist(trades)
    assert body["mean_r"] == pytest.approx(round(statistics.mean(realized), 4))
    assert body["median_r"] == pytest.approx(round(statistics.median(realized), 4))
    assert realized == [metrics.r_multiple(t) for t in trades]


def test_as_of_is_the_latest_counted_close_day():
    trades = [_t(0, 1.0, day="2026-04-01"), _t(1, -1.0, day="2026-04-03"), _t(2, None, day="2026-04-09")]
    assert _hist(trades)["as_of"] == "2026-04-03"


def test_daily_r_sums_each_close_day_in_date_order():
    trades = [_t(0, 2.0, day="2026-04-02", hour=15), _t(1, -1.0, day="2026-04-01"),
              _t(2, 0.5, day="2026-04-02", hour=19)]
    body = _daily(trades)
    assert [d["date"] for d in body["days"]] == ["2026-04-01", "2026-04-02"]
    day2 = body["days"][1]
    assert (day2["r"], day2["n"]) == (2.5, 2)
    assert [t["trade_id"] for t in day2["trades"]] == ["t0", "t2"]
    assert day2["trades"][0] == {"trade_id": "t0", "ticker": "T0", "strategy": "RSI", "r": 2.0}
    assert body["closing_days"] == 2 and body["n"] == 3 and body["as_of"] == "2026-04-02"
    assert sum(d["n"] for d in body["days"]) == body["n"]


def test_daily_r_buckets_by_the_utc_close_date_string():
    late = _t(0, 1.0, day="2026-04-01", hour=23)        # 01:00 next day in Berlin
    assert [d["date"] for d in _daily([late])["days"]] == ["2026-04-01"]


def test_daily_r_skips_uncomputable_r_and_honours_scope():
    trades = [_t(0, 1.0), _t(1, None), _t(2, -1.0, ledger="weak"), _t(3, 0.5, strategy="Fibonacci")]
    body = _daily(trades)
    assert body["n"] == 2 and body["skipped_n"] == 1 and body["days"][0]["r"] == 1.5
    assert _daily(trades, ledger="both")["n"] == 3
    assert _daily(trades, strategy="Fibonacci")["days"][0]["n"] == 1


def test_daily_r_empty_scope():
    body = _daily([])
    assert body["days"] == [] and body["closing_days"] == 0 and body["n"] == 0
    assert body["as_of"] is None and body["skipped_n"] == 0


def test_daily_r_counts_a_trade_without_a_close_day_as_skipped():
    undated = {**_t(1, 2.0), "closed_at": None}          # R computable, no day to put it on
    body = _daily([_t(0, 1.0), undated])
    assert [t["trade_id"] for d in body["days"] for t in d["trades"]] == ["t0"]
    assert body["n"] == 1 and body["skipped_n"] == 1


def test_daily_r_shows_the_primary_source_label_not_the_raw_strategy():
    trade = {**_t(0, 1.0, strategy="RSI"), "target_sources": ["Fibonacci 61.8%"]}
    assert _daily([trade])["days"][0]["trades"][0]["strategy"] == "Fibonacci 61.8%"
