"""v273 V273-14: one NY session's alert clocks from the v261 events file."""
import inspect
import json
from datetime import date

import pytest

from scripts.reports import early_post_report as rep
from swingbot.core.infra import events

DAY = date(2026, 12, 16)      # a Wednesday; New York is UTC-5 in December
PREV = date(2026, 12, 15)


def _line(event, ts, **fields):
    return {"ts": ts, "event": event, "container": "bot", "pid": 1, "scan_id": "s1", **fields}


def _simple(ts, ticker, seconds, *, clamped=False, horizon="2w"):
    return _line("alert.simple_posted", ts, ticker=ticker, horizon=horizon, direction="bullish",
                 simple_signal_to_post_s=seconds, clamped=clamped)


def _posted(ts, ticker, seconds, *, clamped=False, fallback=False, level_mismatch=False, **stages):
    return _line("alert.posted", ts, ticker=ticker, horizon="2w", direction="bullish",
                 signal_to_post_s=seconds, scan_start_to_post_s=seconds + 60.0,
                 clamped=clamped, fallback=fallback, level_mismatch=level_mismatch, **stages)


def _scan(ts, duration, **extra):
    return _line("scan.finished", ts, duration_s=duration, tickers=92, phases_s={},
                 alerts=1, errors=0, **extra)


LINES = [
    _scan("2026-12-16T14:20:00.000+00:00", 100.0, scan_workers=4, render_worker_rss_mb=210.5),
    _simple("2026-12-16T14:35:00.000+00:00", "AAPL", 6.0),          # 09:35 ET: open window
    _posted("2026-12-16T14:36:00.000+00:00", "AAPL", 25.0, render_queue_s=1.0, render_s=8.0,
            render_pickle_s=0.2, embed_s=1.0, simple_to_full_s=19.0),
    _simple("2026-12-16T15:10:00.000+00:00", "MSFT", 12.0),         # 10:10 ET: outside it
    _posted("2026-12-16T15:11:00.000+00:00", "MSFT", 28.0, fallback=True, render_queue_s=3.0,
            render_s=10.0, render_pickle_s=0.4, embed_s=1.0, simple_to_full_s=16.0),
    _scan("2026-12-16T15:40:00.000+00:00", 120.0, scan_workers=4, render_worker_rss_mb=230.0),
    _simple("2026-12-16T16:00:00.000+00:00", "NVDA", 20.0),
    _posted("2026-12-16T16:01:00.000+00:00", "NVDA", 40.0, clamped=True),   # no stage fields
    _scan("2026-12-16T16:40:00.000+00:00", 110.0),                          # no v273 extras
    _line("scan.started", "2026-12-16T16:41:00.000+00:00"),
]


def test_both_clocks_carry_n_p50_and_p90():
    out = rep.session_report(LINES)
    assert out["simple_signal_to_post_s"] == {"n": 3, "p50": 12.0, "p90": 18.4}
    assert out["signal_to_post_s"] == {"n": 3, "p50": 28.0, "p90": 37.6}
    assert (out["alerts"], out["simple_posts"]) == (3, 3)


def test_the_open_window_keeps_0930_to_1000_et_only():
    assert rep.session_report(LINES)["open_window"] == {
        "simple_signal_to_post_s": {"n": 1, "p50": 6.0, "p90": 6.0},
        "signal_to_post_s": {"n": 1, "p50": 25.0, "p90": 25.0}}


@pytest.mark.parametrize("ts, inside", [
    ("2026-12-16T14:30:00.000+00:00", True), ("2026-12-16T14:59:59.999+00:00", True),
    ("2026-12-16T15:00:00.000+00:00", False), ("2026-12-16T14:29:59.999+00:00", False),
    ("not a time", False), (None, False)])
def test_the_open_window_bounds(ts, inside):
    assert rep._in_open_window({"ts": ts}) is inside


def test_stages_counts_and_scan_numbers():
    out = rep.session_report(LINES)
    assert out["stages_p50"] == {"render_queue_s": 2.0, "render_s": 9.0, "render_pickle_s": 0.3,
                                 "embed_s": 1.0, "simple_to_full_s": 17.5}
    assert (out["clamped"], out["fallback"], out["fallback_pct"]) == (1, 1, 33.33)
    assert (out["level_mismatch"], out["duplicate_simple_keys"]) == (0, 0)
    assert (out["scans"], out["scan_duration_s_p50"]) == (3, 110.0)
    assert (out["scan_workers"], out["render_worker_rss_mb_max"]) == (4, 230.0)


def test_the_stage_keys_are_the_alert_posted_stage_keys():
    from swingbot.commands.scanning import alerts
    assert rep.STAGE_KEYS == alerts.POSTED_STAGE_KEYS


def test_a_second_simple_post_for_one_key_and_a_level_mismatch_are_counted():
    lines = LINES + [_simple("2026-12-16T17:00:00.000+00:00", "AAPL", 5.0),
                     _simple("2026-12-16T17:00:00.000+00:00", "MSFT", 5.0, horizon="4w"),
                     _posted("2026-12-16T17:01:00.000+00:00", "TSLA", 9.0, level_mismatch=True)]
    out = rep.session_report(lines)
    assert (out["duplicate_simple_keys"], out["level_mismatch"]) == (1, 1)   # AAPL 2w only


def test_an_empty_session():
    out = rep.session_report([])
    assert (out["alerts"], out["fallback_pct"], out["scans"]) == (0, 0.0, 0)
    assert out["signal_to_post_s"] == {"n": 0, "p50": None, "p90": None}
    assert out["scan_duration_s_p50"] is None and out["scan_workers"] is None
    assert out["render_worker_rss_mb_max"] is None


def _write(tmp_path, day, lines, head=""):
    path = tmp_path / events.file_name(day)
    path.write_text(head + "".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return str(tmp_path)


def test_load_session_reads_the_ny_day_file_and_skips_bad_lines(tmp_path):
    folder = _write(tmp_path, DAY, LINES[:2], head="not json\n\n[1, 2]\n")
    assert rep.load_session(folder, DAY) == LINES[:2]
    assert rep.load_session(folder, PREV) == []


def test_main_prints_json_for_the_day(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["date"] == "2026-12-16" and out["alerts"] == 3
    assert out["signal_to_post_s"] == {"n": 3, "p50": 28.0, "p90": 37.6}


def test_main_prints_the_text_report(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16"]) == 0
    text = capsys.readouterr().out.splitlines()
    assert "simple_signal_to_post_s: p50 12.0 s, p90 18.4 s (n=3)" in text
    assert "signal_to_post_s: p50 28.0 s, p90 37.6 s (n=3)" in text
    assert "open window 09:30-10:00 ET: simple p50 6.0 s (n=1); full p50 25.0 s (n=1)" in text
    assert "fallback: 1 of 3 (33.33%)" in text


def test_main_without_a_file_returns_1(tmp_path, capsys):
    assert rep.main(["--events-dir", str(tmp_path), "--date", "2026-12-16"]) == 1
    assert "no events for 2026-12-16" in capsys.readouterr().out


def test_a_malformed_date_is_an_argparse_error(tmp_path):
    with pytest.raises(SystemExit):
        rep.main(["--events-dir", str(tmp_path), "--date", "16.12.2026"])


def test_the_report_never_reads_the_v263_shadow_file():
    source = inspect.getsource(rep)
    assert "early_shadow" not in source and "SHADOW_PATH" not in source


def _judged(**over):
    base = {"alerts": 6, "simple_signal_to_post_s": {"n": 6, "p50": 15.0, "p90": 30.0},
            "signal_to_post_s": {"n": 6, "p50": 30.0, "p90": 50.0}, "level_mismatch": 0,
            "duplicate_simple_keys": 0, "fallback_pct": 5.0, "scan_duration_s_p50": 110.0,
            "previous_scan_duration_s_p50": 100.0}
    return {**base, **over}


def test_the_pass_rules_hold_at_their_exact_limits():
    assert rep.verdicts(_judged()) == {"rule_1": "PASS", "rule_2": "PASS", "rule_3_events": "PASS",
                                       "rule_4": "PASS", "rule_5": "PASS (+10.00 %)"}


@pytest.mark.parametrize("over, rule, verdict", [
    ({"simple_signal_to_post_s": {"n": 6, "p50": 15.1, "p90": 20.0}}, "rule_1", "FAIL"),
    ({"simple_signal_to_post_s": {"n": 6, "p50": 10.0, "p90": 30.5}}, "rule_1", "FAIL"),
    ({"simple_signal_to_post_s": {"n": 0, "p50": None, "p90": None}}, "rule_1", "FAIL"),
    ({"signal_to_post_s": {"n": 6, "p50": 30.2, "p90": 40.0}}, "rule_2", "FAIL"),
    ({"signal_to_post_s": {"n": 0, "p50": None, "p90": None}}, "rule_2", "FAIL"),
    ({"level_mismatch": 1}, "rule_3_events", "FAIL"),
    ({"duplicate_simple_keys": 1}, "rule_3_events", "FAIL"),
    ({"fallback_pct": 5.01}, "rule_4", "FAIL"),
    ({"scan_duration_s_p50": 111.0}, "rule_5", "FAIL (+11.00 %)"),
    ({"scan_duration_s_p50": 90.0}, "rule_5", "PASS (-10.00 %)"),
    ({"previous_scan_duration_s_p50": None}, "rule_5", "n/a (no --previous session)"),
    ({"scan_duration_s_p50": None}, "rule_5", "n/a (no --previous session)"),
])
def test_each_rule_fails_on_its_own_number(over, rule, verdict):
    assert rep.verdicts(_judged(**over))[rule] == verdict


def test_fewer_than_five_alerts_is_not_judged():
    assert rep.verdicts(_judged(alerts=4)) == {"session": "NOT JUDGED (4 alerts, fewer than 5)"}


def test_main_reads_the_previous_session_for_rule_5(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    _write(tmp_path, PREV, [_scan("2026-12-15T15:00:00.000+00:00", 100.0)])
    argv = ["--events-dir", folder, "--date", "2026-12-16", "--previous", "2026-12-15", "--json"]
    assert rep.main(argv) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["previous_scan_duration_s_p50"] == 100.0
    assert out["verdicts"] == {"session": "NOT JUDGED (3 alerts, fewer than 5)"}


def test_main_without_previous_reports_none(tmp_path, capsys):
    folder = _write(tmp_path, DAY, LINES)
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["previous_scan_duration_s_p50"] is None


def test_the_text_report_prints_each_rule_and_the_psql_pointer(tmp_path, capsys):
    six = LINES + [_line("alert.posted", f"2026-12-16T18:0{i}:00.000+00:00", ticker=f"T{i}",
                         horizon="2w", direction="bullish", signal_to_post_s=20.0,
                         scan_start_to_post_s=80.0, clamped=False) for i in range(3)]
    folder = _write(tmp_path, DAY, six)
    _write(tmp_path, PREV, [_scan("2026-12-15T15:00:00.000+00:00", 100.0)])
    assert rep.main(["--events-dir", folder, "--date", "2026-12-16", "--previous", "2026-12-15"]) == 0
    text = capsys.readouterr().out.splitlines()
    assert "scan duration p50: 110.0 s (previous 100.0 s); SCAN_WORKERS 4; worker RSS max 230.0 MB" in text
    assert "rule_1: PASS" in text            # simple p50 12.0 s, p90 18.4 s
    assert "rule_4: FAIL" in text            # 1 fallback of 6 alerts = 16.67 %
    assert "rule_5: PASS (+10.00 %)" in text
    assert "rule 3 (stored plan and paper trade): read-only psql check, not in the events" in text
