"""v262 V262-23: provider headroom from the v261 event files."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from swingbot import config

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("alpaca_headroom", ROOT / "scripts/reports/alpaca_headroom.py")
hr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hr)


def _call(ts, provider="alpaca", kind="bars", container="bot"):
    return {"ts": ts, "event": "provider.call", "container": container, "provider": provider,
            "kind": kind, "symbols": 50, "latency_ms": 200.0, "outcome": "ok", "http_status": 200}


def _scan(ts, duration_s=60.0, tickers=100):
    return {"ts": ts, "event": "scan.finished", "container": "bot", "duration_s": duration_s,
            "tickers": tickers, "phases_s": {}, "alerts": 0, "errors": 0}


def _field(key):
    return next(f for f in config.FIELDS if f.key == key)


def test_headroom_scales_per_ticker_rates_to_the_target_list():
    out = hr.headroom({"bars": 0.02, "quotes": 0.01}, 1.0, 150, 200)
    assert out["by_kind"] == {"bars": 3.0, "quotes": 1.5}
    assert out["per_min"] == 4.5 and out["use_pct"] == 2.2 and out["within_goal"] is True
    assert (out["tickers"], out["scans_per_min"], out["limit"]) == (150, 1.0, 200)


def test_headroom_flags_use_above_half_the_limit():
    out = hr.headroom({"bars": 1.0}, 1.0, 150, 200)
    assert out["use_pct"] == 75.0 and out["within_goal"] is False


def test_rates_count_bot_calls_inside_scan_windows_only():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100),
            _call("2026-12-08T15:00:10+00:00"), _call("2026-12-08T15:00:50+00:00", kind="quotes"),
            _call("2026-12-08T15:00:20+00:00", container="refresher"),
            _call("2026-12-08T15:03:00+00:00"),
            _call("2026-12-08T15:00:30+00:00", provider="yfinance")]
    assert hr.per_ticker_rates(rows, "alpaca") == {"bars": 0.01, "quotes": 0.01}
    assert hr.per_ticker_rates(rows, "yfinance") == {"bars": 0.01}


def test_rates_average_over_every_scan_and_its_list_size():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100), _scan("2026-12-08T15:06:00+00:00", 60.0, 50),
            _call("2026-12-08T15:00:30+00:00"), _call("2026-12-08T15:05:30+00:00"),
            _call("2026-12-08T15:05:40+00:00")]
    assert hr.per_ticker_rates(rows, "alpaca") == {"bars": 0.02}


def test_no_scans_means_no_rates():
    assert hr.per_ticker_rates([_call("2026-12-08T15:00:30+00:00")], "alpaca") == {}


def test_peak_is_the_busiest_sixty_seconds_across_containers():
    rows = [_call(f"2026-12-08T15:00:{s:02d}+00:00") for s in (0, 10, 20)]
    rows += [_call("2026-12-08T15:00:59+00:00", container="admin"), _call("2026-12-08T15:01:05+00:00")]
    assert hr.peak_per_minute(rows, "alpaca") == 4


@pytest.mark.parametrize("worst,current,ceiling,expected", [
    (10.0, 150, 180, 150), (80.0, 150, 180, 160), (120.0, 150, 180, 180), (5.0, 60, 60, 60), (40.0, 60, 60, 60)])
def test_budget_is_twice_the_worst_minute_between_today_and_the_ceiling(worst, current, ceiling, expected):
    assert hr.recommend_budget(worst, current=current, ceiling=ceiling) == expected


def test_load_events_reads_the_last_days_and_skips_bad_lines(tmp_path):
    for day, lines in (("2026-12-07", [_call("2026-12-07T15:00:00+00:00")]),
                       ("2026-12-08", [_scan("2026-12-08T15:01:00+00:00"), {"event": "error"}])):
        path = tmp_path / f"events-{day}.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in lines) + "\nnot json\n", encoding="utf-8")
    rows = hr.load_events(tmp_path, days=1)
    assert [r["event"] for r in rows] == ["scan.finished"]


def test_report_and_render_name_both_providers_and_the_defaults():
    rows = [_scan("2026-12-08T15:01:00+00:00", 60.0, 100), _call("2026-12-08T15:00:30+00:00")]
    rep = hr.report(rows, tickers=150, scans_per_min=1.0)
    assert rep["scans"] == 1 and rep["alpaca"]["budget"] >= 150 and rep["yfinance"]["budget"] == 60
    text = hr.render(rep)
    assert "| alpaca | bars |" in text and "ALPACA_BUDGET_PER_MINUTE=" in text and "YF_BUDGET_PER_MINUTE=60" in text


def test_main_prints_json(tmp_path, capsys):
    (tmp_path / "events-2026-12-08.jsonl").write_text(
        json.dumps(_scan("2026-12-08T15:01:00+00:00")) + "\n", encoding="utf-8")
    assert hr.main(["--events", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["scans"] == 1


def test_main_refuses_an_empty_event_dir(tmp_path):
    assert hr.main(["--events", str(tmp_path)]) == 2


def test_config_defaults_follow_the_headroom_rule():
    alpaca, yf = _field("ALPACA_BUDGET_PER_MINUTE"), _field("YF_BUDGET_PER_MINUTE")
    assert 150 <= int(alpaca.default) <= hr.ALPACA_CEILING and int(alpaca.default) % 10 == 0
    assert int(yf.default) == hr.YF_CEILING
    assert "v262 headroom" in alpaca.help and "v262 headroom" in yf.help
