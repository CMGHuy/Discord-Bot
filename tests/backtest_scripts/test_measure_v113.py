"""v113 funnel logic -- no market data: synthetic rows and fake backtests."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "backtest"))
import measure_v113 as mv  # noqa: E402

from swingbot.core.backtesting.backtest import ALL_STRATEGIES  # noqa: E402
from swingbot.core.market.strategy_types import LEGACY_HORIZONS, STRATEGY_GATES  # noqa: E402

FAST = dict(n_resamples=200, seed=42)
YEARS = (2013, 2014, 2015, 2016)


def _rows(years, per_year, win_share, *, direction="bearish", tickers=8, risk_pct=2.0, strategy=None):
    rows = []
    for year in years:
        wins = round(per_year * win_share)
        for i in range(per_year):
            win = i < wins
            row = {"ticker": f"T{i % tickers}", "horizon_key": "1w", "direction": direction,
                   "entry_date": f"{year}-06-01", "outcome": "win" if win else "loss",
                   "r_multiple": 1.0 if win else -1.0, "risk_pct": risk_pct}
            if strategy:
                row["strategy"] = strategy
            rows.append(row)
    return rows


def _trade(direction="bullish", date="2015-01-05"):
    return SimpleNamespace(direction=direction, entry_date=date, outcome="win", r_multiple=1.0,
                           entry=100.0, stop_loss=98.0, context=None)


@pytest.mark.invariant
def test_d_cells_are_todays_live_bullish_masks():
    cells = set(mv.d_cells())
    assert ("VWAP", "4w") in cells and ("VWAP", "2w") not in cells
    assert ("MACD", "3m") in cells and ("MACD", "2w") not in cells
    assert {("EMA Crossover", hk) for hk in LEGACY_HORIZONS} <= cells
    assert all(hk != "1w" for _, hk in cells)
    assert {strategy for strategy, _ in cells} <= set(ALL_STRATEGIES)


def test_collect_d_runs_every_live_bullish_cell_and_tags_the_strategy():
    rows = mv.collect_d({"SH": None}, {}, mv.TRAIN,
                        run_fn=lambda ticker, frame, strategy, horizon, **kw: SimpleNamespace(trades=[_trade()]))
    assert len(rows) == len(mv.d_cells())
    assert {(row["strategy"], row["horizon_key"]) for row in rows} == set(mv.d_cells())


# --- V113-11: holdout and registry ---------------------------------------------

import json  # noqa: E402


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(mv, "RESULTS", tmp_path)
    monkeypatch.setattr(mv, "HOLDOUT_END", "2026-09-25")
    return tmp_path


def _prior(results, name, status):
    (results / name).write_text(json.dumps({"status": status}), encoding="utf-8")


@pytest.mark.invariant
def test_holdout_first_shot_is_allowed(results):
    mv.check_shot_allowed("a-fade", results / "2026-09-30-v113-holdout-a-fade.json")


@pytest.mark.invariant
def test_holdout_refuses_a_spent_shot_under_any_date(results):
    _prior(results, "2026-09-30-v113-holdout-a-fade.json", "scored")
    with pytest.raises(SystemExit):
        mv.check_shot_allowed("a-fade", results / "2027-03-01-v113-holdout-a-fade.json")


@pytest.mark.invariant
def test_holdout_refuses_the_thin_retry_before_twelve_months(results):
    _prior(results, "2026-09-30-v113-holdout-d-inverse-etfs.json", "sealed-thin")
    with pytest.raises(SystemExit):
        mv.check_shot_allowed("d-inverse-etfs", results / "2026-10-30-v113-holdout-d-inverse-etfs.json")


@pytest.mark.invariant
def test_holdout_allows_exactly_one_thin_retry_after_twelve_months(results, monkeypatch):
    _prior(results, "2026-09-30-v113-holdout-d-inverse-etfs.json", "sealed-thin")
    monkeypatch.setattr(mv, "HOLDOUT_END", "2026-12-31")
    mv.check_shot_allowed("d-inverse-etfs", results / "2027-01-05-v113-holdout-d-inverse-etfs.json")
    _prior(results, "2027-01-05-v113-holdout-d-inverse-etfs.json", "sealed-thin")
    with pytest.raises(SystemExit):
        mv.check_shot_allowed("d-inverse-etfs", results / "2027-02-01-v113-holdout-d-inverse-etfs.json")


@pytest.mark.invariant
def test_holdout_refuses_an_existing_output(results):
    out = results / "2026-09-30-v113-holdout-a-fade.json"
    out.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        mv.check_shot_allowed("a-fade", out)


@pytest.mark.invariant
def test_holdout_window_refuses_until_frozen(monkeypatch):
    monkeypatch.setattr(mv, "HOLDOUT_END", None)
    with pytest.raises(SystemExit):
        mv.holdout_window()
    monkeypatch.setattr(mv, "HOLDOUT_END", "2026-09-25")
    assert mv.holdout_window() == ("2026-01-01", "2026-09-25")


def _payload(tmp_path, name, **kw):
    base = {"status": "scored", "passes": True, "part": "B", "strategy": "MACD", "direction": "bearish",
            "tier": 1, "window": ["2026-01-01", "2026-09-25"], "rows": _rows((2026,), 20, 0.75),
            "preregistration": "prereg.md"}
    base.update(kw)
    path = tmp_path / name
    path.write_text(json.dumps(base), encoding="utf-8")
    return str(path)


@pytest.fixture(autouse=True)
def committed(monkeypatch):
    seen = []
    monkeypatch.setattr(mv, "require_committed", seen.append)
    return seen


def _emit(tmp_path, *paths):
    registry = tmp_path / "reg.json"
    mv._cmd_emit(SimpleNamespace(holdout_json=list(paths), registry=str(registry), run_date="2026-10-01"))
    return json.loads(registry.read_text(encoding="utf-8"))


@pytest.mark.invariant
def test_emit_requires_holdout_json_and_preregistration_committed(tmp_path, monkeypatch, committed):
    monkeypatch.setitem(STRATEGY_GATES, "MACD", {**STRATEGY_GATES["MACD"], "cells": {("bearish", "1w")}})
    path = _payload(tmp_path, "h.json")
    _emit(tmp_path, path)
    assert path in committed and "prereg.md" in committed


