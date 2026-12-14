"""v270 V270-17/18: the intraday trend audit script on synthetic 15-minute bars."""
from __future__ import annotations

import dataclasses
import json
import sys
import types
from datetime import date, datetime, time

import pandas as pd
import pytest

from scripts.research import trend_audit_general as gs
from scripts.research import trend_audit_intraday as isx
from swingbot.core.backtesting import trend_audit as ta
from swingbot.core.backtesting.trend_audit import intraday_detectors as idet
from swingbot.core.backtesting.trend_audit import sessions as tas
from tests.market.test_intraday_trend_bars import EARLY, TODAY, day_bars, history
from tests.regime.test_regime_base_rates import _cache
from tests.trend_audit.test_intraday_d0 import GAP_DAY, intraday_fixture, wave


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(isx, "PARITY_SESSIONS", 3)
    monkeypatch.setattr(isx, "CUTS", 2)
    return intraday_fixture()


def test_constants():
    assert isx.WORK_DIR == gs.ROOT / "data" / "research" / "v270" / "intraday"
    assert (isx.PARITY_START, isx.PARITY_SESSIONS, isx.CUTS) == (date(2019, 11, 18), 20, 12)
    assert isx.LAST_BAR == datetime(2023, 12, 31, 15, 45)


def test_load_inputs_cuts_at_end_and_takes_sessions_from_spy_daily(tmp_path, monkeypatch):
    days = [date(2023, 12, 27), date(2023, 12, 28), date(2023, 12, 29), date(2024, 1, 2)]
    raw = pd.concat([day_bars(d, [100.0 + i for i in range(26)]) for d in days])
    monkeypatch.setattr(isx.hs, "load", lambda t, tf, s, *, store=None: raw)
    bars_rth, bars, sessions = isx.load_inputs(None, _cache(tmp_path, 300, "2023-01-02"))
    assert bars_rth.index[-1] == pd.Timestamp("2023-12-29 15:45")
    assert [s.day for s in sessions] == days[:3] and all(s.bars == 26 for s in sessions)
    assert set(bars["session"]) == set(days[:3])


def test_load_inputs_without_a_store_file_names_it(tmp_path, monkeypatch):
    monkeypatch.setattr(isx.hs, "load", lambda *a, **k: None)
    with pytest.raises(FileNotFoundError, match="SPY"):
        isx.load_inputs(None, _cache(tmp_path, 300, "2023-01-02"))


def test_check_store_records_then_enforces(tmp_path):
    store = tmp_path / "SPY.csv"
    assert "missing" in isx.check_store(store, tmp_path / "w")
    store.write_text("a\n", encoding="utf-8")
    assert isx.check_store(store, tmp_path / "w") is None
    assert isx.check_store(store, tmp_path / "w") is None
    store.write_text("b\n", encoding="utf-8")
    assert "refusing" in isx.check_store(store, tmp_path / "w")


def test_stage0_passes_on_the_fixture_and_lists_short_sessions(tmp_path, small):
    raw, sessions, bars = small
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert out["ok"] is True, out["problems"]
    short = {d for row in out["coverage"] for d, _ in row["short"]}
    assert {TODAY.isoformat(), GAP_DAY.isoformat()} <= short
    assert out["half_day"] == [] and out["d0_parity"]["mismatch_count"] == 0
    assert len(out["d0_parity"]["sample"]) == 3
    assert out["lookahead"] == {det: [] for det in idet.INTRADAY_DETECTORS}
    assert json.loads((tmp_path / "stage0.json").read_text(encoding="utf-8")) == out


def test_stage0_stops_on_three_missing_sessions_in_a_year(tmp_path, small):
    raw, sessions, bars = small
    holes = [date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 5)]
    out = isx.stage0(raw, bars, sessions, tmp_path,
                     expected_days=sorted([s.day for s in sessions] + holes))
    assert "coverage 2026: 3 sessions missing (max 2)" in out["problems"]


def test_stage0_stops_on_a_half_day_count_mismatch(tmp_path, small):
    raw, _, _ = small
    raw = raw.drop(pd.Timestamp(datetime.combine(EARLY, time(9, 30))))
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    out = isx.stage0(raw, tas.session_bars(raw, sessions), sessions, tmp_path,
                     expected_days=[s.day for s in sessions])
    assert any(p.startswith(f"half day {EARLY.isoformat()}") for p in out["problems"])


def test_stage0_stops_on_parity_or_a_short_sample(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx.idet, "d0_parity", lambda *a: ["2026-11-25 10:00: d0 UP != classify NEUTRAL"])
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert any(p.startswith("D0 parity: 1 mismatches") for p in out["problems"])
    monkeypatch.setattr(isx, "PARITY_SESSIONS", 99)
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert any(p.startswith("D0 parity: only ") for p in out["problems"])


def _two_months():
    raw = history(30, date(2026, 11, 24), wave)
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return raw, sessions, tas.session_bars(raw, sessions)


def test_states_checkpointed_equal_whole_frame_states_and_resume(tmp_path, monkeypatch, capsys):
    _, sessions, bars = _two_months()
    assert isx.months(sessions) == ["2026-10", "2026-11"]
    got = isx.states_checkpointed(bars, sessions, tmp_path)
    for det in idet.INTRADAY_DETECTORS:
        want = idet.intraday_states(det, bars, sessions)
        assert got[det].index.equals(bars.index) and got[det].tolist() == want.tolist()
    assert "(8/8, 100%)" in capsys.readouterr().out
    monkeypatch.setattr(isx.idet, "intraday_states", lambda *a: pytest.fail("recomputed a unit"))
    again = isx.states_checkpointed(bars, sessions, tmp_path)
    assert all(again[d].tolist() == got[d].tolist() for d in got)


@dataclasses.dataclass
class _Score:
    detector: str

    def to_dict(self):
        return {"detector": self.detector}


def test_stage1_wires_scores_and_gate(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx.im, "score_intraday", lambda det, st, truth, table: _Score(det))
    monkeypatch.setattr(isx.im, "stage1_intraday_gate",
                        lambda c, b: (c.detector == "D2", [] if c.detector == "D2" else ["lag"]))
    gs.write_outputs(tmp_path, 0, {"ok": True, "problems": []}, "")
    out = isx.stage1(bars, sessions, tmp_path)
    assert out["passers"] == ["D2"] and out["gate"]["D0"]["status"] == "baseline"
    assert set(out["unknown"]) == set(idet.INTRADAY_DETECTORS)
    assert (tmp_path / "stage1.md").exists()


def test_stage1_refuses_without_stage0(tmp_path, small):
    _, sessions, bars = small
    with pytest.raises(SystemExit):
        isx.stage1(bars, sessions, tmp_path)


def test_main_pins_both_inputs_and_runs_stage0(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    store = tmp_path / "SPY.csv"
    store.write_text("x\n", encoding="utf-8")
    monkeypatch.setattr(isx.hs, "file_path", lambda *a, **k: store)
    monkeypatch.setattr(isx, "load_inputs", lambda s, c: (raw, bars, sessions))
    monkeypatch.setattr(isx, "expected_days", lambda daily: [s.day for s in sessions])
    cache, work = _cache(tmp_path, 300, "2023-01-02"), tmp_path / "w"
    args = ["--cache-dir", str(cache), "--work-dir", str(work), "stage0"]
    assert isx.main(args) == 0
    assert (work / "hashes.json").exists() and (work / isx.STORE_HASHES).exists()
    store.write_text("y\n", encoding="utf-8")
    assert isx.main(args) == 2


def test_exit_code_reads_ok_and_blocked():
    assert isx.exit_code({"ok": True}) == 0
    assert isx.exit_code({"ok": False, "status": "blocked"}) == 3
    assert isx.exit_code({"ok": False}) == 2


def test_states_recompute_rows_from_other_detector_code(tmp_path, monkeypatch, capsys):
    _, sessions, bars = _two_months()
    first = isx.states_checkpointed(bars, sessions, tmp_path)
    capsys.readouterr()
    monkeypatch.setattr(isx, "states_fingerprint", lambda: "other-code")
    again = isx.states_checkpointed(bars, sessions, tmp_path)
    assert "(8/8, 100%)" in capsys.readouterr().out
    assert all(again[d].tolist() == first[d].tolist() for d in first)
    rows = [json.loads(x)["row"] for x in
            (tmp_path / isx.STATES_CHECKPOINT).read_text(encoding="utf-8").splitlines()]
    assert {r["fp"] for r in rows} == {isx.fp.code_fingerprint(isx.STATE_MODULES), "other-code"}


def test_assemble_refuses_a_bar_without_a_state():
    index = pd.DatetimeIndex(["2026-11-24 09:30", "2026-11-24 09:45", "2026-11-24 10:00"])
    rows = [{"det": d, "t": ["2026-11-24T09:30:00", "2026-11-24T10:00:00"], "s": ["UP", "UP"]}
            for d in idet.INTRADAY_DETECTORS]
    with pytest.raises(ValueError, match="D0 has no state for 1 bar.*2026-11-24 09:45"):
        isx._assemble(rows, index)


def _project_imports(module) -> set[str]:
    """Names of the swingbot modules ``module`` binds, as modules or via from-imports."""
    names = {v.__name__ if isinstance(v, types.ModuleType) else getattr(v, "__module__", None)
             for v in vars(module).values()}
    return {n for n in names if isinstance(n, str) and n.startswith("swingbot") and n in sys.modules}


def test_state_modules_cover_every_project_module_intraday_detectors_reaches():
    seen, todo = set(), [idet.__name__]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += _project_imports(sys.modules[name])
    covered = {m.__name__ for m in isx.STATE_MODULES} | set(isx.STATE_EXEMPT)
    assert seen - covered == set()
    assert {"swingbot.core.market.intraday_trend", "swingbot.core.market.session",
            "swingbot.core.backtesting.trend_audit.sessions"} <= {m.__name__ for m in isx.STATE_MODULES}


def _thin_before_second_month():
    """30 sessions over Oct-Nov 2026; the nine sessions before November's first keep
    only six bars, so that session's opening bar reads 9 x 6 + 26 = 80 closed bars
    over ten sessions (not short) but only 54 over nine (short, UNKNOWN)."""
    raw = history(30, date(2026, 11, 24), wave)
    days = sorted(set(raw.index.date))
    k0 = next(k for k, d in enumerate(days) if d.month == 11)
    thin = set(days[k0 - 9:k0])
    keep = [d not in thin or t.time() < time(11, 0) for d, t in zip(raw.index.date, raw.index)]
    raw = raw[keep]
    counts = tas.bar_counts(raw)
    sessions = tas.audit_sessions(sorted(counts), counts)
    return sessions, tas.session_bars(raw, sessions)


@pytest.mark.parametrize("context, equal", [(9, False), (None, True)])
def test_month_context_must_cover_d0_ten_session_lookback(tmp_path, monkeypatch, context, equal):
    sessions, bars = _thin_before_second_month()
    if context is not None:
        monkeypatch.setattr(isx.la, "CONTEXT_SESSIONS", context)
    got = isx.states_checkpointed(bars, sessions, tmp_path)["D0"]
    assert (got.tolist() == idet.intraday_states("D0", bars, sessions).tolist()) is equal


def test_stage0_stops_on_a_lookahead_failure(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx.la, "intraday_failures",
                        lambda det, *a: ["cut 2026-11-25 10:00 state moved"] if det == "D2" else [])
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert out["ok"] is False
    assert [p for p in out["problems"] if p.startswith("lookahead")] == [
        "lookahead D2: cut 2026-11-25 10:00 state moved"]


def test_stage0_fails_closed_without_enough_sessions_for_cuts(tmp_path, small, monkeypatch):
    raw, sessions, bars = small
    monkeypatch.setattr(isx, "CUTS", len(sessions) - 10 + 1)
    out = isx.stage0(raw, bars, sessions, tmp_path, expected_days=[s.day for s in sessions])
    assert out["ok"] is False
    assert all(any(p.startswith(f"lookahead {det}: no cuts: ") for p in out["problems"])
               for det in idet.INTRADAY_DETECTORS)
