"""scripts/ops/v250_churn_probe.py: digests only, and the four verdicts (v250 V250-2)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "ops"))
import v250_churn_probe as probe  # noqa: E402


def _plan(pid, status="ACTIVE", stop=95.0, filled=True, **extra):
    history = [{"status": "ACTIVE", "at": "2026-11-02T15:00:00+00:00"}] if filled else []
    return {"plan_id": pid, "ticker": "AAPL", "status": status, "stop_loss": stop, "tp1": 120.0,
            "status_history": history, "quality_breakdown": [], **extra}


def _snap(open_d="o1", filled=None, trades=None, bars=None):
    return {"taken_at": "t", "open_plans": open_d, "filled": filled or {}, "trades": trades or {},
            "bars": bars or {}}


def test_digest_is_stable_projected_and_key_order_free():
    a = probe.churn_digest([{"x": 1, "y": 2}])
    assert a == probe.churn_digest([{"y": 2, "x": 1}]) and len(a) == 64
    assert probe.churn_digest([{"x": 1, "y": 2}], ("x",)) == probe.churn_digest([{"x": 1, "y": 9}], ("x",))
    assert probe.churn_digest([{"x": 1}]) != probe.churn_digest([{"x": 2}])


def test_filled_digests_cover_filled_plans_on_the_read_fields_only():
    out = probe.filled_digests([_plan("a"), _plan("b", filled=False, status="PENDING")])
    assert set(out) == {"a"} and out["a"][0] == "ACTIVE"
    moved = probe.filled_digests([_plan("a", quality_breakdown=["x"])])
    assert moved["a"] == out["a"]                                # an unread field is ignored
    assert probe.filled_digests([_plan("a", stop=96.0)])["a"] != out["a"]


def test_no_change_gives_no_churn():
    s = _snap(filled={"a": ["ACTIVE", "d"]}, trades={"t": ["win", "d"]})
    v = probe.compare(s, _snap(open_d="o2", filled={"a": ["ACTIVE", "d"]}, trades={"t": ["win", "d"]}))
    assert v["scan between snapshots"] == "yes"
    assert (v["filled-plans churn"], v["non-open trades churn"]) == ("no", "no")
    assert v["bar writes move mtime_ns"] == "unknown"


def test_a_same_status_change_is_churn_a_status_change_is_not():
    a = _snap(filled={"p": ["ACTIVE", "d1"], "q": ["ACTIVE", "d1"]})
    b = _snap(filled={"p": ["ACTIVE", "d2"], "q": ["CLOSED", "d3"]})
    assert probe.compare(a, b)["filled-plans churn"] == "yes"
    assert probe.compare(a, _snap(filled={"q": ["CLOSED", "d3"]}))["filled-plans churn"] == "no"


def test_a_newly_closed_trade_is_not_churn_a_rewritten_one_is():
    a = _snap(trades={"t1": ["win", "d"]})
    assert probe.compare(a, _snap(trades={"t1": ["win", "d"], "t2": ["loss", "e"]}))["non-open trades churn"] == "no"
    assert probe.compare(a, _snap(trades={"t1": ["win", "d2"]}))["non-open trades churn"] == "yes"


def test_bar_verdicts():
    a = _snap(bars={"f": [1, 10, "h1"], "g": [5, 10, "h1"]})
    assert probe.compare(a, _snap(bars={"f": [2, 11, "h2"], "g": [5, 10, "h1"]}))["bar writes move mtime_ns"] == "yes"
    assert probe.compare(a, _snap(bars={"f": [1, 10, "h2"]}))["bar writes move mtime_ns"] == "no"


def test_snapshot_holds_digests_never_values(monkeypatch, tmp_path):
    bar = tmp_path / "AAPL.csv"
    bar.write_text("Date,Close\n2026-11-03,104.0\n", encoding="utf-8")
    monkeypatch.setattr(probe, "_plan_records", lambda: [_plan("a", stop=123.456)])
    monkeypatch.setattr(probe, "_closed_trade_bodies", lambda: [("t1", "win", '{"exit_price": 987.65}')])
    monkeypatch.setattr(probe, "_bar_paths", lambda tickers: [str(bar), str(tmp_path / "missing.json")])
    text = json.dumps(probe.snapshot())
    assert "123.456" not in text and "987.65" not in text and "104.0" not in text
    snap = json.loads(text)
    assert set(snap["filled"]) == {"a"} and snap["trades"]["t1"][0] == "win"
    assert snap["bars"][str(tmp_path / "missing.json")] is None


def test_compare_cli_prints_the_exact_verdict_lines(tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(_snap(trades={"t": ["win", "d"]})), encoding="utf-8")
    b.write_text(json.dumps(_snap(open_d="o2", trades={"t": ["win", "d"]})), encoding="utf-8")
    assert probe.main(["--compare", str(a), str(b)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "filled-plans churn: no" in lines and "non-open trades churn: no" in lines
    assert "scan between snapshots: yes" in lines and "bar writes move mtime_ns: unknown" in lines
