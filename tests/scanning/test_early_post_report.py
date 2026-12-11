"""v263 V263-13: the rollout comparison over early_post_shadow.jsonl."""
import json

from scripts.reports import early_post_report as rep


def _r(ticker, direction="bullish", score=70):
    return {"ticker": ticker, "horizon": "4w", "direction": direction, "score": score}


ROWS = [
    {"ts": "2026-12-08T15:00:00+00:00", "posted_early": [_r("AAPL"), _r("MSFT")],
     "end_pass": [_r("XOM")], "held": [], "suppressed": [],
     "shadow": [_r("AAPL"), _r("XOM"), _r("NVDA")], "heat_end_pct": 5.5, "cap_pct": 6.0},
    {"ts": "2026-12-09T15:00:00+00:00", "posted_early": [_r("TSLA", "bearish")],
     "end_pass": [], "held": [_r("AMD")], "suppressed": [],
     "shadow": [_r("TSLA", "bullish")], "heat_end_pct": 6.5, "cap_pct": 6.0},
]


def test_compare_counts_both_rollout_numbers_and_the_heat():
    out = rep.compare(ROWS)
    assert out == {"scans": 2, "alerts": 4, "early_not_in_shadow": 2,     # MSFT; TSLA short
                   "early_not_in_shadow_pct": 50.0, "shadow_not_posted": 2,  # NVDA; TSLA long
                   "max_heat_end_pct": 6.5, "cap_pct": 6.0, "heat_over_cap_scans": 1}


def test_compare_on_no_rows():
    assert rep.compare([]) == {"scans": 0, "alerts": 0, "early_not_in_shadow": 0,
                               "early_not_in_shadow_pct": 0.0, "shadow_not_posted": 0,
                               "max_heat_end_pct": None, "cap_pct": None,
                               "heat_over_cap_scans": 0}


def _write(tmp_path, rows):
    path = tmp_path / "shadow.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def test_main_prints_json_for_the_rows_since_a_day(tmp_path, capsys):
    path = _write(tmp_path, ROWS)
    assert rep.main(["--path", path, "--since", "2026-12-09", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["scans"] == 1 and out["early_not_in_shadow"] == 1


def test_main_prints_the_pass_lines(tmp_path, capsys):
    assert rep.main(["--path", _write(tmp_path, ROWS[:1])]) == 0
    text = capsys.readouterr().out
    assert "early posted, not in shadow: 1 of 3 (33.33%) -- FAIL" in text
    assert "heat above the cap: 0 scan(s) -- PASS" in text


def test_main_without_rows_returns_1(tmp_path, capsys):
    assert rep.main(["--path", str(tmp_path / "missing.jsonl")]) == 1
    assert "no early-post shadow rows" in capsys.readouterr().out
