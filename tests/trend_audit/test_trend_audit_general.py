"""v270 V270-14..16: the general trend audit script on synthetic frames."""
from __future__ import annotations

import dataclasses
import json
import sys
import types
from datetime import date
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from scripts.research import trend_audit_general as gs
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import general_detectors as gd
from swingbot.core.backtesting.trend_audit import states  # noqa: F401
from swingbot.core.market import bear_regime as br
from swingbot.core.market import regime_episodes as ep
from tests.regime.test_regime_base_rates import _cache, _frames

# 221 business days ending 1993-12-13: index[MIN_BARS] is the window start.
START93 = pd.bdate_range(end="1993-12-13", periods=br.MIN_BARS + 1)[0].date().isoformat()


def frames93(n=300):
    return _frames(n, START93)


def run(cache, work, *args):
    return gs.main(["--cache-dir", str(cache), "--work-dir", str(work), *args])


def test_constants():
    assert gs.WORK_DIR == gs.ROOT / "data" / "research" / "v270" / "general"
    assert (gs.CUTS, gs.MAX_LINES, gs.V244_DIR) == (12, 20, "v244")
    assert gs.WINDOW_2008 == (date(2007, 6, 1), date(2009, 6, 30))


def test_frames93_start_at_the_window_start():
    spy, _ = frames93()
    assert gs.sessions_of(spy)[0].date() == ta.GENERAL_START


def test_load_inputs_cuts_at_end(tmp_path):
    spy, vix = gs.load_inputs(_cache(tmp_path, 300, "2023-01-02"))
    assert spy.index[-1].date() == date(2023, 12, 29) == vix.index[-1].date()


def test_write_outputs_round_trips_dates_and_numpy(tmp_path):
    payload = {"ok": True, "problems": [], "day": date(2008, 1, 2), "n": np.int64(3)}
    gs.write_outputs(tmp_path / "w", 0, gs.native(payload), "# s0\n")
    stored = json.loads((tmp_path / "w" / "stage0.json").read_text(encoding="utf-8"))
    assert stored == {"ok": True, "problems": [], "day": "2008-01-02", "n": 3}
    assert (tmp_path / "w" / "stage0.md").read_bytes() == b"# s0\n"
    assert gs.require_ok(tmp_path / "w", 0) == stored


def test_require_ok_refuses_a_missing_or_failed_stage(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        gs.require_ok(tmp_path, 1)
    assert exc.value.code == 2 and "stage1.json" in capsys.readouterr().err
    gs.write_outputs(tmp_path, 1, {"ok": False, "problems": ["1994: 3 sessions missing (max 2)"]}, "")
    with pytest.raises(SystemExit) as exc:
        gs.require_ok(tmp_path, 1)
    assert exc.value.code == 2 and "3 sessions missing" in capsys.readouterr().err


def test_md_table_prints_na_for_none():
    assert gs.md_table(["A", "B"], [[1, None]]) == ["| A | B |", "| --- | --- |", "| 1 | n/a |", ""]


def _e(key, start, end, n):
    return ep.Episode(key, start, end, n)


def test_episode_diff_reports_count_then_positions():
    a = [_e(ep.NORMAL_KEY, date(2007, 1, 2), date(2007, 7, 1), 120)]
    b = [_e(ep.NORMAL_KEY, date(2007, 1, 2), date(2007, 7, 2), 121), a[0]]
    out = gs.episode_diff(a, b)
    assert out[0] == "count 1 != 2" and out[1].startswith("#0: v244 ")
    assert gs.episode_diff(a, list(a)) == []


def test_reading_2008():
    corr = _e(ep.CORRECTION_KEY, date(2007, 11, 1), date(2008, 1, 21), 55)
    bear = _e(ep.BEAR_KEY, date(2008, 1, 22), date(2009, 4, 1), 300)
    normal = _e(ep.NORMAL_KEY, date(2007, 1, 2), date(2009, 6, 30), 600)
    late = _e(ep.CORRECTION_STRESS_KEY, date(2008, 3, 3), date(2008, 5, 1), 40)
    assert gs.reading_2008([corr, bear], has_2008=True) == "reporting artifact"
    assert gs.reading_2008([normal, late], has_2008=True) == "correction confirmed in 2008"
    assert gs.reading_2008([normal], has_2008=True) == "detector miss"
    assert gs.reading_2008([], has_2008=False) == "not in frame"


@pytest.fixture(scope="module")
def stage0_run(tmp_path_factory):
    spy, vix = frames93()
    work = tmp_path_factory.mktemp("s0")
    return work, gs.stage0(spy, vix, work)


def test_stage0_passes_on_clean_synthetic_data(stage0_run):
    work, out = stage0_run
    assert out["ok"] is True and out["problems"] == []
    assert out["first_label"] == "1993-12-13"
    assert out["g0_parity"]["mismatch_count"] == 0 and out["g0_parity"]["episodes"] >= 1
    assert out["lookahead"] == {det: [] for det in gd.GENERAL_DETECTORS}
    assert out["episodes_2008"]["reading"] == "not in frame"
    assert json.loads((work / "stage0.json").read_text(encoding="utf-8")) == out
    text = (work / "stage0.md").read_text(encoding="utf-8")
    for head in ("## Inputs", "## Coverage", "## G0 parity", "## Lookahead", "## Problems"):
        assert head in text


def test_stage0_coverage_rows_cover_spy_and_vix(stage0_run):
    _, out = stage0_run
    assert {r["series"] for r in out["coverage"]} == {"SPY", "^VIX"}
    assert all(r["missing"] == [] for r in out["coverage"])


def test_stage0_stops_on_a_vix_year_missing_three_sessions(tmp_path):
    spy, vix = frames93()
    out = gs.stage0(spy, vix.drop(vix.index[vix.index.year == 1994][:3]), tmp_path)
    assert out["ok"] is False
    assert "^VIX 1994: 3 sessions missing (max 2)" in out["problems"]


def test_stage0_stops_when_g0_differs_from_v244(tmp_path, monkeypatch):
    real = gd.g0_episodes
    monkeypatch.setattr(gs.gd, "g0_episodes", lambda keys: real(keys)[1:])
    out = gs.stage0(*frames93(), tmp_path)
    assert out["ok"] is False and out["g0_parity"]["mismatch_count"] >= 1
    assert any(p.startswith("G0 parity: ") for p in out["problems"])


def test_stage0_stops_on_a_lookahead_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(gs.la, "general_failures",
                        lambda det, spy, vix, cuts, **kw: ["leak at 1994-01-03"] if det == "G3" else [])
    out = gs.stage0(*frames93(), tmp_path)
    assert out["ok"] is False and "lookahead G3: leak at 1994-01-03" in out["problems"]


def test_stage0_stops_when_the_first_label_is_not_the_window_start(tmp_path):
    out = gs.stage0(*_frames(300, "1994-01-03"), tmp_path)
    assert any(p.startswith("first labelled session ") for p in out["problems"])


def test_stage0_stops_on_a_spy_year_missing_three_closes(tmp_path):
    spy, vix = frames93()
    spy.loc[spy.index[spy.index.year == 1994][-3:], "Close"] = np.nan
    out = gs.stage0(spy, vix, tmp_path)
    assert "SPY 1994: 3 sessions missing (max 2)" in out["problems"]


def test_stage0_stops_on_a_frame_too_short_to_label(tmp_path):
    out = gs.stage0(*frames93(br.MIN_BARS), tmp_path)
    assert out["ok"] is False and out["first_label"] is None
    assert "no session to label: fewer than 221 SPY bars" in out["problems"]


def test_stage0_stops_when_no_down_episode_overlaps_2008(tmp_path):
    idx = pd.bdate_range("2007-01-02", "2008-12-31", name="Date")
    close = np.linspace(100, 160, len(idx))
    spy = pd.DataFrame({"Open": close, "High": close + 1.0, "Low": close - 1.0, "Close": close,
                        "Volume": 1e6}, index=idx)
    vix = pd.DataFrame({c: 15.0 for c in ("Open", "High", "Low", "Close")} | {"Volume": 0.0}, index=idx)
    out = gs.stage0(spy, vix, tmp_path)
    assert out["episodes_2008"]["reading"] == "detector miss"
    assert "2008: no BEAR or CORRECTION episode overlaps 2008" in out["problems"]


def test_main_stage0_pins_hashes_and_refuses_a_changed_cache(tmp_path, capsys):
    cache, work = _cache(tmp_path, 300, START93), tmp_path / "work"
    assert run(cache, work, "stage0") == 0
    assert (work / "hashes.json").exists()
    assert json.loads((work / "stage0.json").read_text(encoding="utf-8"))["inputs"]["SPY"]["sha256"]
    path = gs.frd.csv_path(cache, br.SPY)
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert run(cache, work, "stage0") == 2
    assert "refusing" in capsys.readouterr().err


def test_main_returns_2_when_stage0_is_not_ok(tmp_path, monkeypatch):
    monkeypatch.setattr(gs.la, "general_failures", lambda det, *a, **k: ["leak"])
    assert run(_cache(tmp_path, 300, START93), tmp_path / "work", "stage0") == 2


# ---------------------------------------------------------------- Stage 1


def _ok0(work):
    gs.write_outputs(work, 0, {"ok": True, "problems": []}, "")


def test_raw_labels_checkpointed_equal_a_plain_run_and_resume(tmp_path, monkeypatch, capsys):
    spy, vix = frames93()
    got = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    days = gs.sessions_of(spy)
    assert list(got) == list(gd.GENERAL_DETECTORS)
    for det, series in got.items():
        want = gd.raw_labels(det, spy, vix, sessions=days)
        assert list(series.index) == list(days) and series.tolist() == want.tolist()
        assert series.name == det and series.dtype == object
    lines = (tmp_path / gs.RAW_CHECKPOINT).read_text(encoding="utf-8").splitlines()
    assert {json.loads(x)["key"] for x in lines} == {f"{d}:{y}" for d in gd.GENERAL_DETECTORS
                                                     for y in (1993, 1994)}
    assert "(10/10, 100%)" in capsys.readouterr().out
    monkeypatch.setattr(gs.gd, "raw_labels", lambda *a, **k: pytest.fail("recomputed a finished unit"))
    again = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    assert all(again[d].tolist() == got[d].tolist() for d in got)


def test_gate_table_and_passers():
    judge = lambda c, b: (c > b, [] if c > b else [f"{c} <= {b}"])  # noqa: E731
    gate = gs.gate_table({"G0": 5, "G1": 7, "G2": 9, "G3": 4}, baseline="G0",
                         reference=("G2",), gated=("G1", "G3"), judge=judge)
    assert gate == {"G0": {"status": "baseline", "reasons": []},
                    "G2": {"status": "reference", "reasons": []},
                    "G1": {"status": "pass", "reasons": []},
                    "G3": {"status": "fail", "reasons": ["4 <= 5"]}}
    assert gs.passers_of(gate, ("G1", "G3")) == ["G1"]


def test_flat_table_puts_scalars_in_columns_and_nested_values_below():
    out = gs.flat_table({"G0": {"n": 3, "lag": 1.23456, "groups": {"a": 1}},
                         "G1": {"n": 2, "lag": None}})
    assert out == ["| Detector | n | lag |", "| --- | --- | --- |", "| G0 | 3 | 1.235 |",
                   "| G1 | 2 | n/a |", "", '- G0 groups: {"a": 1}', ""]


def test_stage1_refuses_without_an_ok_stage0(tmp_path):
    with pytest.raises(SystemExit) as exc:
        gs.stage1(*frames93(), tmp_path)
    assert exc.value.code == 2


@dataclasses.dataclass
class _Score:
    detector: str
    has_up: bool
    n_truth: int

    def to_dict(self):
        return dataclasses.asdict(self)


@pytest.fixture
def stage1_stubbed(tmp_path, monkeypatch):
    calls = []

    def score(det, st, eps, closes, swings, *, has_up, all_episodes):
        calls.append((det, len(all_episodes), list(swings.index) == list(st.index)))
        return _Score(det, has_up, len(eps))

    monkeypatch.setattr(gs.gm, "score_general", score)
    monkeypatch.setattr(gs.gm, "stage1_general_gate",
                        lambda c, b: (c.detector == "G4", [] if c.detector == "G4" else ["lag"]))
    _ok0(tmp_path)
    return gs.stage1(*frames93(), tmp_path), calls, tmp_path


def test_stage1_wires_truth_scores_gate_and_ath(stage1_stubbed):
    out, calls, _ = stage1_stubbed
    assert out["ok"] is True and out["passers"] == ["G4"]
    assert out["gate"]["G0"]["status"] == "baseline" and out["gate"]["G2"]["status"] == "reference"
    assert out["gate"]["G1"] == {"status": "fail", "reasons": ["lag"]}
    assert set(out["scores"]) == set(out["ath_scores"]) == set(gd.GENERAL_DETECTORS)
    assert out["scores"]["G0"]["has_up"] is False and out["scores"]["G1"]["has_up"] is True
    assert len(calls) == 10 and all(aligned for *_, aligned in calls)
    assert set(out["unknown"]) == set(gd.GENERAL_DETECTORS)
    assert {"rearm", "ath", "scored_rearm", "scored_ath"} <= set(out["truth"])


def test_stage1_writes_json_equal_to_its_return_and_markdown_sections(stage1_stubbed):
    out, _, work = stage1_stubbed
    assert json.loads((work / "stage1.json").read_text(encoding="utf-8")) == out
    text = (work / "stage1.md").read_text(encoding="utf-8")
    for head in ("## Truth episodes (re-arm)", "## Scores", "## ATH sensitivity (descriptive)",
                 "## Gate", "## UNKNOWN sessions"):
        assert head in text


def test_stage1_runs_on_the_real_metrics(tmp_path):
    _ok0(tmp_path)
    out = gs.stage1(*frames93(), tmp_path)
    assert set(out["scores"]) == set(gd.GENERAL_DETECTORS)
    assert set(out["passers"]) <= set(gd.GATED_GENERAL)
    assert all(out["gate"][d]["status"] in ("pass", "fail") for d in gd.GATED_GENERAL)


def test_main_stage1_refuses_until_stage0_ran(tmp_path):
    cache, work = _cache(tmp_path, 300, START93), tmp_path / "work"
    with pytest.raises(SystemExit) as exc:
        run(cache, work, "stage1")
    assert exc.value.code == 2
    assert run(cache, work, "stage0") == 0 and run(cache, work, "stage1") == 0
    assert (work / "stage1.json").exists()


def test_raw_labels_recompute_rows_from_other_detector_code(tmp_path, monkeypatch, capsys):
    spy, vix = frames93()
    first = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    capsys.readouterr()
    monkeypatch.setattr(gs, "raw_fingerprint", lambda: "other-code")
    again = gs.raw_labels_checkpointed(spy, vix, tmp_path)
    assert "(10/10, 100%)" in capsys.readouterr().out
    assert all(again[d].tolist() == first[d].tolist() for d in first)
    rows = [json.loads(x)["row"] for x in
            (tmp_path / gs.RAW_CHECKPOINT).read_text(encoding="utf-8").splitlines()]
    assert {r["fp"] for r in rows} == {gs.fp.code_fingerprint(gs.RAW_MODULES), "other-code"}


def test_assemble_refuses_a_session_without_a_label():
    days = pd.DatetimeIndex(["1994-01-03", "1994-01-04", "1994-01-05"])
    rows = [{"det": d, "d": ["1994-01-03", "1994-01-05"], "v": ["UP", "UP"]}
            for d in gd.GENERAL_DETECTORS]
    with pytest.raises(ValueError, match="G0 has no raw label for 1 session.*1994-01-04"):
        gs._assemble(rows, days)


def _project_imports(module) -> set[str]:
    """Names of the swingbot modules ``module`` binds, as modules or via from-imports."""
    names = {v.__name__ if isinstance(v, types.ModuleType) else getattr(v, "__module__", None)
             for v in vars(module).values()}
    return {n for n in names if isinstance(n, str) and n.startswith("swingbot") and n in sys.modules}


def test_raw_modules_cover_every_project_module_general_detectors_reaches():
    seen, todo = set(), [gd.__name__]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += _project_imports(sys.modules[name])
    covered = {m.__name__ for m in gs.RAW_MODULES} | set(gs.RAW_EXEMPT)
    assert seen - covered == set()
    assert "swingbot.core.market.intraday_trend" in {m.__name__ for m in gs.RAW_MODULES}


# ---------------------------------------------------------------- V270-16: Stages 2-3, family

def _result(det, p):
    return SimpleNamespace(det=det, to_dict=lambda: {"detector": det, "p": p})


def _ok1(work, passers):
    gs.write_outputs(work, 0, {"ok": True, "problems": []}, "")
    gs.write_outputs(work, 1, {"ok": True, "problems": [], "passers": passers}, "")


def test_comparisons_skip_a_missing_p():
    got, untested = gs.comparisons("general", 2, {"G1": {"p": 0.01}, "G3": {"p": None}})
    assert got == [{"id": "v270-general-s2-G1", "p": 0.01}] and untested == ["v270-general-s2-G3"]


def test_stage2_runs_baseline_reference_and_stage1_passers_only(tmp_path, monkeypatch):
    seen = []

    def forecast(det, st, base, fwd, blocks, *, has_up, baseline_has_up):
        seen.append((det, has_up, baseline_has_up))
        return _result(det, 0.02 if det == "G4" else 0.4)

    monkeypatch.setattr(gs.fc, "forecast", forecast)
    monkeypatch.setattr(gs.fc, "stage2_gate", lambda r: (r.det == "G4", [] if r.det == "G4" else ["ci"]))
    _ok1(tmp_path, ["G1", "G4"])
    out = gs.stage2(*frames93(), tmp_path)
    assert [d for d, *_ in seen] == ["G0", "G2", "G1", "G4"]
    assert seen[0] == ("G0", False, False) and seen[2] == ("G1", True, False)
    assert out["passers"] == ["G4"] and out["gate"]["G1"] == {"status": "fail", "reasons": ["ci"]}
    assert out["comparisons"] == [{"id": "v270-general-s2-G1", "p": 0.4},
                                  {"id": "v270-general-s2-G4", "p": 0.02}]
    assert json.loads((tmp_path / "stage2.json").read_text(encoding="utf-8")) == out
    md = (tmp_path / "stage2.md").read_text(encoding="utf-8")
    assert all(h in md for h in ("## Forecast", "## Gate", "## Comparisons"))


def test_stage2_without_stage1_passers_keeps_the_baseline_rows(tmp_path):
    _ok1(tmp_path, [])
    out = gs.stage2(*frames93(), tmp_path)
    assert set(out["results"]) == {"G0", "G2"} and out["passers"] == []
    assert out["comparisons"] == [] and out["notes"]


def test_stage2_refuses_without_an_ok_stage1(tmp_path):
    gs.write_outputs(tmp_path, 0, {"ok": True, "problems": []}, "")
    with pytest.raises(SystemExit) as exc:
        gs.stage2(*frames93(), tmp_path)
    assert exc.value.code == 2 and not (tmp_path / "stage2.json").exists()


def test_stage2_refuses_a_failed_stage1(tmp_path):
    gs.write_outputs(tmp_path, 1, {"ok": False, "problems": ["x"], "passers": ["G4"]}, "")
    with pytest.raises(SystemExit) as exc:
        gs.stage2(*frames93(), tmp_path)
    assert exc.value.code == 2


def _ok2(work, passers):
    _ok1(work, passers)
    gs.write_outputs(work, 2, {"ok": True, "problems": [], "passers": passers, "comparisons": []}, "")


def test_stage3_without_stage2_passers_is_not_run_and_needs_no_trades(tmp_path):
    _ok2(tmp_path, [])
    out = gs.stage3(*frames93(), tmp_path, None)
    assert out["ok"] is True and out["status"] == "not run: no Stage-2 passer"
    assert out["trades_sha256"] is None and (tmp_path / "stage3.json").exists()
    assert "not run: no Stage-2 passer" in (tmp_path / "stage3.md").read_text(encoding="utf-8")


def test_stage3_refuses_a_missing_trade_file(tmp_path):
    _ok2(tmp_path, ["G4"])
    with pytest.raises(SystemExit) as exc:
        gs.stage3(*frames93(), tmp_path, tmp_path / "absent.jsonl")
    assert exc.value.code == 2


def test_stage3_with_passers_refuses_without_a_trade_path(tmp_path):
    _ok2(tmp_path, ["G4"])
    with pytest.raises(SystemExit) as exc:
        gs.stage3(*frames93(), tmp_path, None)
    assert exc.value.code == 2 and not (tmp_path / "stage3.json").exists()


def test_stage3_refuses_without_an_ok_stage2(tmp_path):
    _ok1(tmp_path, ["G4"])
    with pytest.raises(SystemExit) as exc:
        gs.stage3(*frames93(), tmp_path, None)
    assert exc.value.code == 2 and not (tmp_path / "stage3.json").exists()


def test_stage3_tags_splits_and_records_a_pre_q_gate(tmp_path, monkeypatch):
    trades = tmp_path / "trades.jsonl"
    trades.write_text('{"signal_date": "1994-02-01"}\n', encoding="utf-8", newline="\n")
    monkeypatch.setattr(gs.ts, "load_trade_rows", lambda path, **k: ([{"row": 1}], {"r_null": 2}))
    monkeypatch.setattr(gs.ts, "tag", lambda rows, st, *, time_field, r_field: [(st.name, time_field)])
    monkeypatch.setattr(gs.ts, "split",
                        lambda det, tagged, direction: _result(f"{det}/{direction}", 0.01))
    qs = []
    monkeypatch.setattr(gs.ts, "stage3_gate",
                        lambda r, b, q: (qs.append(q) or r.det == "G4/bullish", ["n"]))
    _ok2(tmp_path, ["G4"])
    out = gs.stage3(*frames93(), tmp_path, trades)
    assert out["status"] == "ran" and out["rows"] == 1 and out["drops"] == {"r_null": 2}
    assert out["trades_sha256"] == gs.frd.sha256_file(trades) and qs == [0.0]
    assert set(out["results"]) == {"G0", "G2", "G4"}
    assert set(out["results"]["G4"]) == set(gs.DIRECTIONS)
    assert out["gate"]["G4"]["status"] == "pre-q pass" and out["passers"] == ["G4"]
    assert out["comparisons"] == [{"id": "v270-general-s3-G4", "p": 0.01}]
    md = (tmp_path / "stage3.md").read_text(encoding="utf-8")
    assert all(h in md for h in ("## Bullish", "## Bearish (reported, not gated)",
                                 "## Gate (before q)", "## Comparisons", "r_null"))


def _stage(folder, n, payload):
    gs.write_outputs(folder, n, {"ok": True, "problems": [], **payload}, "")


def test_family_pools_both_parts_and_gates_stage3_on_q(tmp_path):
    gen, intra = tmp_path / "g", tmp_path / "i"
    _stage(gen, 2, {"comparisons": [{"id": "v270-general-s2-G4", "p": 0.5}]})
    _stage(gen, 3, {"comparisons": [{"id": "v270-general-s3-G4", "p": 0.001},
                                    {"id": "v270-general-s3-G1", "p": 0.4}],
                    "gate": {"G0": {"status": "baseline", "reasons": []},
                             "G4": {"status": "pre-q pass", "reasons": []},
                             "G1": {"status": "pre-q pass", "reasons": []}}})
    _stage(intra, 2, {"comparisons": [{"id": "v270-intraday-s2-D2", "p": 0.3}]})
    gs.write_outputs(intra, 3, {"ok": False, "status": "blocked", "problems": []}, "")
    out = gs.family(gen, intra, tmp_path / "out")
    assert out["count"] == 4 and out["q_max"] == 0.10
    assert out["missing"] == ["intraday stage3: blocked"]
    assert out["verdicts"]["general"]["G4"]["final"] == "pass"
    g1 = out["verdicts"]["general"]["G1"]
    assert g1["final"] == "fail" and g1["reasons"][-1].startswith("q ")
    assert "G0" not in out["verdicts"]["general"]
    assert (tmp_path / "out" / "family.json").exists() and (tmp_path / "out" / "family.md").exists()


def test_family_refuses_without_general_stage2(tmp_path):
    with pytest.raises(SystemExit):
        gs.family(tmp_path / "g", tmp_path / "i", tmp_path / "o")


def test_main_family_needs_no_cache(tmp_path):
    gen = tmp_path / "g"
    _stage(gen, 2, {"comparisons": []})
    assert gs.main(["--cache-dir", str(tmp_path / "nocache"), "--work-dir", str(gen),
                    "family", "--intraday-dir", str(tmp_path / "i")]) == 0
    assert json.loads((gen / "family.json").read_text(encoding="utf-8"))["count"] == 0


def _verdict(status, q):
    gate = {"G4": {"status": status, "reasons": ["r"] if status == "fail" else []}}
    qmap = {} if q is None else {"v270-general-s3-G4": q}
    return gs._final(gate, "general", qmap)["G4"]


def test_final_q_at_the_bound_passes_within_eps():
    assert _verdict("pre-q pass", 0.10)["final"] == "pass"
    assert _verdict("pre-q pass", 0.10 + 1e-13)["final"] == "pass"


def test_final_q_above_the_bound_fails_with_its_reason():
    got = _verdict("pre-q pass", 0.10 + 1e-6)
    assert got["final"] == "fail" and got["reasons"] == ["q 0.100 > 0.10"]


def test_final_missing_q_fails():
    got = _verdict("pre-q pass", None)
    assert got["final"] == "fail" and got["q"] is None and got["reasons"] == ["q missing"]


def test_final_pre_q_fail_stays_fail_without_a_q_reason():
    got = _verdict("fail", 0.001)
    assert got == {"pre_q": "fail", "q": 0.001, "final": "fail", "reasons": ["r"]}


def test_family_lists_absent_stages_and_skips_not_run_stage3(tmp_path):
    gen = tmp_path / "g"
    _stage(gen, 2, {"comparisons": []})
    _stage(gen, 3, {"status": "not run: no Stage-2 passer", "gate": {}, "comparisons": []})
    out = gs.family(gen, tmp_path / "i", tmp_path / "o")
    assert out["missing"] == ["intraday stage2: absent", "intraday stage3: absent"]
    assert out["verdicts"] == {} and out["comparisons"] == []
