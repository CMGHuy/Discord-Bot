"""v262 V262-14: the async shadow soak report -- switch criteria, power floor,
full sessions, rotated logs, exit codes."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from swingbot.core.scanning import async_shadow as sh

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("async_shadow_report",
                                               ROOT / "scripts/reports/async_shadow_report.py")
rpt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rpt)

WEEK = (7, 8, 9, 10, 11)                     # Mon 7 .. Fri 11 Dec 2026 (EST, UTC-5)


def _at(day, hhmm_utc):
    return f"2026-12-{day:02d}T{hhmm_utc}:00+00:00"


def _tally(day, hhmm_utc, **counts):
    return {"at": _at(day, hhmm_utc), "kind": "tally", **dict.fromkeys(sh.TALLY_KEYS, 0), **counts}


def _session(day, fetched=45, same=25, cold_pairs=90, first="14:40", last="20:50", **extra):
    """Two tallies (09:40 and 15:50 ET by default) and the 15:02 ET cold sample."""
    return [_tally(day, first, frame_pairs_fetched=fetched, price_pairs_same=same, **extra),
            _tally(day, last, frame_pairs_fetched=fetched, price_pairs_same=same),
            {"at": _at(day, "20:02"), "kind": "cold_sample", "session": f"2026-12-{day:02d}",
             "tickers": 90, "pairs": cold_pairs, "diffs": 0}]


def _soak(days=WEEK, **kw):
    return [row for day in days for row in _session(day, **kw)]


def test_five_clean_powered_full_sessions_switch():
    result = rpt.evaluate(_soak())
    assert result["verdict"] == "switch" and result["reasons"] == []
    assert result["full_sessions"] == [f"2026-12-{d:02d}" for d in WEEK]
    assert (result["totals"]["frame_pairs_fetched"], result["totals"]["price_pairs_same"]) == (450, 250)


@pytest.mark.parametrize("key", ["frame_diffs", "containment", "price_diffs", "divergent"])
def test_any_diff_fails_however_much_power(key):
    rows = _soak()
    rows[4][key] = 1
    result = rpt.evaluate(rows)
    assert result["verdict"] == "fail" and result["reasons"] == [f"{key} = 1"]


def test_the_power_floor_extends_a_clean_soak():
    result = rpt.evaluate(_soak(same=10))                     # 100 same-quote_at pairs
    assert result["verdict"] == "extend"
    assert result["reasons"] == ["same-quote_at price pairs 100 < 200"]


def test_uncomparable_denied_and_cache_pairs_are_never_power():
    rows = _soak(fetched=0, same=0, uncomparable=500, denied=9, frame_pairs_cache=900)
    result = rpt.evaluate(rows)
    assert result["verdict"] == "extend"
    assert result["reasons"] == ["fetched frame pairs 0 < 200", "same-quote_at price pairs 0 < 200"]


def test_only_full_weekday_sessions_with_a_cold_sample_count():
    rows = (_soak(days=(7, 8, 9))
            + _session(10, first="16:00")                     # first tally 11:00 ET
            + _session(11, last="20:20")                      # last tally 15:20 ET
            + _session(14, cold_pairs=0)                      # cold sample answered nothing
            + [r for r in _session(15) if r["kind"] == "tally"]   # no cold sample
            + _session(12))                                   # Saturday
    result = rpt.evaluate(rows)
    assert result["full_sessions"] == ["2026-12-07", "2026-12-08", "2026-12-09"]
    assert result["verdict"] == "extend" and result["reasons"] == ["full sessions 3 < 5"]
    flags = {s["session"]: s["full"] for s in result["sessions"]}
    assert flags["2026-12-10"] is False and flags["2026-12-12"] is False


def test_an_offending_row_not_yet_tallied_still_fails():
    rows = _soak() + [{"at": _at(11, "20:55"), "kind": "frame", "verdict": "diff", "ticker": "AAPL"}]
    result = rpt.evaluate(rows)
    assert result["verdict"] == "fail"
    assert result["reasons"] == ["1 offending row(s) logged but not yet tallied"]
    assert result["examples"][0]["ticker"] == "AAPL"


def test_since_leaves_earlier_sessions_and_their_diffs_out():
    rows = _session(4, frame_diffs=2) + _soak()
    assert rpt.evaluate(rows)["verdict"] == "fail"
    kept = rpt.since_filter(rows, "2026-12-07")
    assert rpt.evaluate(kept)["verdict"] == "switch" and rpt.since_filter(rows, None) == rows


def test_load_rows_reads_the_backups_oldest_first_and_skips_bad_lines(tmp_path):
    path = tmp_path / "async_shadow.jsonl"
    for name, kind in ((f"{path}.2", "a"), (f"{path}.1", "b"), (str(path), "c")):
        Path(name).write_text(json.dumps({"kind": kind}) + "\nnot json\n", encoding="utf-8")
    assert [r["kind"] for r in rpt.load_rows(str(path))] == ["a", "b", "c"]
    assert rpt.load_rows(str(tmp_path / "missing.jsonl")) == []


def test_load_rows_skips_json_lines_that_are_not_objects(tmp_path):
    path = tmp_path / "async_shadow.jsonl"
    path.write_text('3\n["x"]\nnull\n{"kind": "tally"}\n', encoding="utf-8")
    assert rpt.load_rows(str(path)) == [{"kind": "tally"}]


def test_an_empty_log_extends_with_every_shortfall():
    result = rpt.evaluate([])
    assert result["verdict"] == "extend" and result["sessions"] == []
    assert result["reasons"] == ["full sessions 0 < 5", "fetched frame pairs 0 < 200",
                                 "same-quote_at price pairs 0 < 200"]


@pytest.mark.parametrize("rows,code,verdict", [
    (_soak(), 0, "switch"), (_soak(same=10), 1, "extend"), (_soak(divergent=1), 2, "fail")])
def test_main_exit_code_and_json(tmp_path, capsys, rows, code, verdict):
    path = tmp_path / "async_shadow.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert rpt.main(["--log", str(path), "--json"]) == code
    assert json.loads(capsys.readouterr().out)["verdict"] == verdict


def test_render_names_the_verdict_reasons_and_each_session():
    text = rpt.render(rpt.evaluate(_soak(same=10)))
    assert text.splitlines()[0] == "Async shadow soak: EXTEND"
    assert "same-quote_at price pairs 100 < 200" in text
    assert all(f"2026-12-{d:02d}" in text for d in WEEK)


def test_cache_frame_diffs_are_counted_but_never_fail():
    """A cached daily bar the vendor has since revised differs from a fresh
    fetch: that is the cache's age, not the async client."""
    rows = _soak(frame_diffs_cache=40) + [
        {"at": _at(11, "20:55"), "kind": "frame", "verdict": "diff", "bucket": "cache", "ticker": "AAPL"}]
    result = rpt.evaluate(rows)
    assert result["verdict"] == "switch" and result["examples"] == []
    assert result["totals"]["frame_diffs_cache"] == 200
    assert "fr.cdif" in rpt.render(result)


def test_a_tally_written_before_the_split_does_not_fail_on_its_mixed_frame_count():
    rows = _soak()
    del rows[0]["frame_diffs_cache"]
    rows[0]["frame_diffs"] = 90
    assert rpt.evaluate(rows)["verdict"] == "switch"


def test_a_fetched_diff_logged_before_the_split_still_fails():
    rows = _soak() + [
        {"at": _at(11, "20:55"), "kind": "frame", "verdict": "diff", "bucket": "fetched", "ticker": "AAPL"}]
    del rows[0]["frame_diffs_cache"]
    result = rpt.evaluate(rows)
    assert result["verdict"] == "fail" and result["examples"][0]["ticker"] == "AAPL"


def test_a_cache_containment_violation_still_fails():
    rows = _soak() + [
        {"at": _at(11, "20:55"), "kind": "frame", "verdict": "containment", "bucket": "cache", "ticker": "AAPL"}]
    assert rpt.evaluate(rows)["verdict"] == "fail"
