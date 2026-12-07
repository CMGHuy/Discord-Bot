"""v259 V259-18: the intraday trend shadow readback -- live monitoring, never a screen."""
import json

import pytest

from scripts.reports import intraday_trend_shadow_report as itr

STAMP = {"state": "DOWN", "since": "2026-12-01T11:15:00", "would_hold": True,
         "vwap": 650.25, "ema_fast": 651.5, "ema_slow": 650.75}


def _trade(direction="bullish", would_hold=True, r=1.0, *, stamp=True, **extra):
    """A closed trade whose closed_r_multiple is exactly ``r`` (risk = 5)."""
    long = direction == "bullish"
    ctx = {"intraday_trend": {**STAMP, "would_hold": would_hold}} if stamp else {"atr_pct": 3.1}
    trade = {"direction": direction, "entry": 100.0, "stop_loss": 95.0 if long else 105.0,
             "exit_price": 100.0 + (5.0 * r if long else -5.0 * r),
             "status": "closed", "entry_context": ctx}
    trade.update(extra)
    return trade


def _row(rows, direction, group):
    return next(r for r in rows if (r["direction"], r["group"]) == (direction, group))


def _side(rows, direction):
    return next(r for r in rows if r["direction"] == direction)


def _text(trades):
    return itr.render(itr.window(trades), itr.summarise(trades), itr.coverage(trades))


def test_rows_and_floor_are_the_spec():
    assert itr.MIN_N == 30 and itr.SIDES == ("LONG", "SHORT")
    assert itr.ROWS == (("LONG", "would_hold"), ("LONG", "rest"),
                        ("SHORT", "would_hold"), ("SHORT", "rest"))


def test_the_window_counts_every_status_and_skips_unstamped():
    trades = ([_trade()] * 3 + [_trade(would_hold=False)] * 5 + [_trade(status="open")]
              + [_trade(stamp=False)] * 4 + [_trade("bearish", would_hold=False)] * 2
              + [_trade("sideways")])
    rows = itr.window(trades)
    assert _side(rows, "LONG") == {"direction": "LONG", "stamped": 9, "would_hold": 4,
                                   "share": round(4 / 9, 4)}
    assert _side(rows, "SHORT") == {"direction": "SHORT", "stamped": 2, "would_hold": 0,
                                    "share": 0.0}


def test_an_empty_window_has_no_share():
    assert itr.window([]) == [{"direction": side, "stamped": 0, "would_hold": 0, "share": None}
                              for side in itr.SIDES]


@pytest.mark.parametrize("ctx", [None, {}, {"intraday_trend": None}, {"intraday_trend": "DOWN"},
                                 "intraday_trend"])
def test_an_unreadable_stamp_is_not_stamped(ctx):
    trade = _trade()
    trade["entry_context"] = ctx
    assert all(row["stamped"] == 0 for row in itr.window([trade]))


def test_only_a_true_would_hold_is_a_would_hold():
    trade = _trade()
    trade["entry_context"]["intraday_trend"]["would_hold"] = "yes"
    assert _side(itr.window([trade]), "LONG")["would_hold"] == 0


def test_every_outcome_row_is_present_even_when_empty():
    rows = itr.summarise([])
    assert [(r["direction"], r["group"]) for r in rows] == list(itr.ROWS)
    assert all(r["n"] == 0 and r["too_few"] and r["sum_r"] == 0.0 for r in rows)


def test_outcomes_compare_would_hold_with_the_rest_on_closed_trades_only():
    trades = ([_trade(r=2.0)] * 10 + [_trade(r=-1.0)] * 20 + [_trade(r=5.0, status="open")] * 4
              + [_trade(would_hold=False, r=1.0)] * 30 + [_trade("bearish", True, 1.5)] * 2)
    rows = itr.summarise(trades)
    held = _row(rows, "LONG", "would_hold")
    assert (held["n"], held["win_rate"], held["expectancy_r"], held["sum_r"], held["too_few"]) == (
        30, 33.33, 0.0, 0.0, False)
    rest = _row(rows, "LONG", "rest")
    assert (rest["n"], rest["expectancy_r"], rest["win_rate"]) == (30, 1.0, 100.0)
    assert _row(rows, "SHORT", "would_hold")["n"] == 2


def test_every_closed_status_counts_and_an_unpriced_trade_does_not():
    trades = [_trade(status=s) for s in ("win", "loss", "closed")] + [_trade(exit_price=None)]
    assert _row(itr.summarise(trades), "LONG", "would_hold")["n"] == 3


def test_coverage():
    trades = [_trade(), _trade(status="open"), _trade(stamp=False), _trade(exit_price=None)]
    assert itr.coverage(trades) == {"records": 4, "stamped": 3, "closed_stamped": 2, "no_r": 1}


def test_below_thirty_prints_too_few_instead_of_stats():
    line = next(l for l in _text([_trade()] * 29).splitlines() if l.startswith("LONG  would_hold"))
    assert "too few" in line and "29" in line and "ExpR" not in line


def test_thirty_prints_the_stats():
    line = next(l for l in _text([_trade()] * 30).splitlines() if l.startswith("LONG  would_hold"))
    assert "too few" not in line and "ExpR +1.00R" in line and "WR 100.00%" in line


def test_render_says_it_is_not_a_screen_and_shows_the_window():
    text = _text([_trade()] * 3 + [_trade(would_hold=False)])
    assert "live monitoring, not a screen" in text and "licenses" in text
    assert "LONG  stamped 4 · would hold 3 (75.0%)" in text
    assert "SHORT stamped 0 · would hold 0" in text
    assert "records 4 · stamped 4 · closed stamped 4 · no R 0" in text


def test_no_stamps_yet_says_so():
    assert itr.NO_STAMPS in _text([_trade(stamp=False)] * 3)
    assert itr.NO_STAMPS not in _text([_trade()])


def test_main_reads_a_trades_file_and_keeps_the_main_ledger(tmp_path, capsys):
    trades = [_trade()] * 3 + [_trade(ledger="weak")] * 5 + [_trade(status="open")] * 2
    path = tmp_path / "trades.json"
    path.write_text(json.dumps(trades), encoding="utf-8")
    assert itr.main(["--trades", str(path)]) == 0
    assert "records 5 · stamped 5 · closed stamped 3" in capsys.readouterr().out


def test_main_on_an_empty_trades_file_exits_zero(tmp_path, capsys):
    path = tmp_path / "trades.json"
    path.write_text("[]", encoding="utf-8")
    assert itr.main(["--trades", str(path)]) == 0
    assert itr.NO_STAMPS in capsys.readouterr().out


def test_the_table_read_keeps_every_status_of_the_main_ledger(monkeypatch, capsys):
    from swingbot.core.tracking import performance
    seen = {}

    class FakeLog:
        def get_trades(self, **kwargs):
            seen.update(kwargs)
            return [_trade(status=s) for s in ("win", "loss", "closed", "open", "cancelled")]

    monkeypatch.setattr(performance, "TradeLog", FakeLog)
    assert itr.main([]) == 0
    assert seen == {"status": None, "limit": None, "ledger": "main"}
    assert "records 5 · stamped 5 · closed stamped 3" in capsys.readouterr().out


PASSING = {"sessions": 45, "bars": 1100, "agreeing": 1067, "share": 0.97, "floor": 0.95,
           "passes": True, "computed_at": "2026-12-01T22:00:00+00:00"}


def test_the_default_agreement_path_is_where_the_vendor_check_writes():
    assert itr.DEFAULT_AGREEMENT.parts[-2:] == ("logs", "v259-vendor-agreement.json")


@pytest.mark.parametrize("doc, words", [
    (None, "not measured"),
    ({**PASSING, "share": None, "passes": False, "sessions": 0}, "unmeasured"),
    ({**PASSING, "share": None, "passes": True}, "unmeasured"),
    ({**PASSING, "share": 0.91, "passes": False}, "91.0% below the 95% floor over 45 sessions"),
    ({**PASSING, "floor": None}, "97.0% >= 95% over 45 sessions"),
    (PASSING, "97.0% >= 95% over 45 sessions"),
])
def test_the_agreement_line(doc, words):
    line = itr.agreement_line(doc)
    assert line.startswith("Vendor agreement: ") and words in line
    counts = doc is not None and doc.get("passes") is True and doc.get("share") is not None
    assert ("count as monitoring evidence" in line) is counts
    assert ("not monitoring evidence" in line) is (not counts)


def test_load_agreement(tmp_path):
    path = tmp_path / "agreement.json"
    assert itr.load_agreement(path) is None
    path.write_text("{not json", encoding="utf-8")
    assert itr.load_agreement(path) is None
    path.write_text("[1, 2]", encoding="utf-8")
    assert itr.load_agreement(path) is None
    path.write_text(json.dumps(PASSING), encoding="utf-8")
    assert itr.load_agreement(path) == PASSING


def test_render_prints_the_verdict_under_the_header():
    trades = [_trade()]
    text = itr.render(itr.window(trades), itr.summarise(trades), itr.coverage(trades),
                      agreement=PASSING)
    lines = text.splitlines()
    assert lines[3].startswith("Vendor agreement: 97.0%")
    assert lines.index(lines[3]) < next(i for i, l in enumerate(lines) if l.startswith("records"))


def test_render_without_an_agreement_says_not_measured():
    assert "Vendor agreement: not measured" in _text([_trade()])


def test_main_reads_the_agreement_file(tmp_path, capsys):
    path, agreement = tmp_path / "trades.json", tmp_path / "agreement.json"
    path.write_text(json.dumps([_trade()]), encoding="utf-8")
    agreement.write_text(json.dumps(PASSING), encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(agreement)]) == 0
    assert "count as monitoring evidence" in capsys.readouterr().out


def test_main_with_an_unmeasured_agreement_says_so(tmp_path, capsys):
    path, agreement = tmp_path / "trades.json", tmp_path / "agreement.json"
    path.write_text("[]", encoding="utf-8")
    agreement.write_text(json.dumps({**PASSING, "share": None, "passes": False}), encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(agreement)]) == 0
    out = capsys.readouterr().out
    assert "unmeasured" in out and "count as monitoring evidence" not in out


def test_main_without_an_agreement_file_says_not_measured(tmp_path, capsys):
    path = tmp_path / "trades.json"
    path.write_text("[]", encoding="utf-8")
    assert itr.main(["--trades", str(path), "--agreement", str(tmp_path / "none.json")]) == 0
    assert "not measured" in capsys.readouterr().out


@pytest.mark.parametrize("share", [0.5, 0.9499, True, "0.99"])
def test_a_passes_flag_alone_never_makes_stamps_evidence(share):
    line = itr.agreement_line({**PASSING, "share": share, "passes": True})
    assert "count as monitoring evidence" not in line
    assert "not monitoring evidence" in line


def test_window_distinct_sessions_and_no_mode_caveat():
    # 3 ET sessions (Dec 1, 2, 4), several trades per session; 03:00Z is the prior ET evening
    opened = ["2026-12-01T15:00:00+00:00", "2026-12-01T18:00:00+00:00",
              "2026-12-02T15:00:00+00:00", "2026-12-02T16:00:00+00:00",
              "2026-12-05T03:00:00+00:00", "2026-12-04T20:00:00+00:00"]
    trades = [_trade(opened_at=o) for o in opened] + [_trade(would_hold=False)]
    span = itr.spans(trades)
    assert span[("LONG", "would_hold")] == {"first": "2026-12-01", "last": "2026-12-04",
                                            "sessions": 3}
    assert span[("LONG", "rest")] == {"first": None, "last": None, "sessions": 0}
    text = itr.render(itr.window(trades), itr.summarise(trades), itr.coverage(trades),
                      span_rows=span)
    assert "2026-12-01 .. 2026-12-04 ET · 3 distinct sessions" in text
    assert "LONG  rest        window n/a · 0 sessions" in text
    assert itr.NO_MODE_CAVEAT in text and "no mode" in text and "monitoring only" in text
    assert itr.MIN_N == 30


def test_the_caveat_prints_even_without_spans():
    assert itr.NO_MODE_CAVEAT in _text([_trade()])
