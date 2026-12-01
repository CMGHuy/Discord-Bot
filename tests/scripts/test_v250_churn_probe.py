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
    assert probe.compare(a, b)["filled-plans churn"] == "yes"             # observed, even with no scan seen
    moved = _snap(open_d="o2", filled={"p": ["ACTIVE", "d1"], "q": ["CLOSED", "d3"]})
    assert probe.compare(a, moved)["filled-plans churn"] == "no"


def test_a_newly_closed_trade_is_not_churn_a_rewritten_one_is():
    a = _snap(trades={"t1": ["win", "d"]})
    added = _snap(open_d="o2", trades={"t1": ["win", "d"], "t2": ["loss", "e"]})
    assert probe.compare(a, added)["non-open trades churn"] == "no"
    assert probe.compare(a, _snap(trades={"t1": ["win", "d2"]}))["non-open trades churn"] == "yes"


def _churn(a, b):
    verdicts = probe.compare(a, b)
    return verdicts["filled-plans churn"], verdicts["non-open trades churn"]


def test_no_scan_between_snapshots_gives_unknown_not_no():
    s = _snap(filled={"p": ["ACTIVE", "d"]}, trades={"t": ["win", "d"]})
    assert probe.compare(s, s)["scan between snapshots"] == "no"
    assert _churn(s, s) == ("unknown", "unknown")


def test_nothing_comparable_gives_unknown_not_no():
    assert _churn(_snap(), _snap(open_d="o2")) == ("unknown", "unknown")
    a = _snap(filled={"q": ["ACTIVE", "d1"]})
    b = _snap(open_d="o2", filled={"q": ["CLOSED", "d3"]}, trades={"new": ["win", "d"]})
    assert _churn(a, b) == ("unknown", "unknown")


def test_a_row_gone_from_b_is_churn():
    a = _snap(filled={"p": ["ACTIVE", "d"], "q": ["CLOSED", "d"]},
              trades={"t1": ["win", "d"], "t2": ["loss", "d"]})
    b = _snap(open_d="o2", filled={"p": ["ACTIVE", "d"]}, trades={"t1": ["win", "d"]})
    assert _churn(a, b) == ("yes", "yes")
    assert _churn(a, _snap()) == ("yes", "yes")


def test_detail_counts_the_changed_and_the_compared_rows():
    a = _snap(filled={"p": ["ACTIVE", "d"], "q": ["ACTIVE", "d"], "r": ["CLOSED", "d"]},
              trades={"t1": ["win", "d"], "t2": ["loss", "d"]})
    b = _snap(open_d="o2", filled={"p": ["ACTIVE", "d2"], "q": ["CLOSED", "e"]},
              trades={"t1": ["win", "d"], "t2": ["loss", "d"]})
    assert probe.compare(a, b)["detail"] == ("2 filled plans changed or gone (1 compared); "
                                            "0 non-open trades changed or gone (2 compared)")


def test_bar_verdicts():
    a = _snap(bars={"f.csv": [1, 10, "h1"], "g.csv": [5, 10, "h1"], "f.meta.json": [3, 4, "m1"]})

    def verdict(bars):
        return probe.compare(a, _snap(bars=bars))["bar writes move mtime_ns"]

    assert verdict({"f.csv": [2, 11, "h2"], "g.csv": [5, 10, "h1"]}) == "yes"
    assert verdict({"f.csv": [1, 10, "h2"]}) == "no"
    assert verdict({"f.csv": [2, 11, "h2"], "g.csv": [5, 10, "h2"]}) == "no"
    assert verdict({"f.csv": [1, 10, "h1"], "f.meta.json": [9, 4, "m2"]}) == "unknown"     # sidecar only
    assert verdict({"f.csv": [2, 11, "h2"], "f.meta.json": [3, 4, "m2"]}) == "no"          # every rewrite counts


def test_open_digest_follows_open_plans_only():
    live, part, done = _plan("a"), _plan("p", status="PARTIAL"), _plan("b", status="CLOSED")
    base = probe.open_digest([live, part, done])
    assert probe.open_digest([done, part, live]) == base                  # two open rows, reversed
    assert probe.open_digest([live, part, _plan("b", status="CLOSED", stop=80.0)]) == base
    assert probe.open_digest([_plan("a", stop=96.0), part, done]) != base
    assert probe.open_digest([live, _plan("p", status="PARTIAL", stop=96.0), done]) != base
    assert probe.open_digest([live, part, done, _plan("c", status="PENDING", filled=False)]) != base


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
    rows = {"filled": {"p": ["ACTIVE", "d"]}, "trades": {"t": ["win", "d"]}}
    a.write_text(json.dumps(_snap(**rows)), encoding="utf-8")
    b.write_text(json.dumps(_snap(open_d="o2", **rows)), encoding="utf-8")
    assert probe.main(["--compare", str(a), str(b)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "filled-plans churn: no" in lines and "non-open trades churn: no" in lines
    assert "scan between snapshots: yes" in lines and "bar writes move mtime_ns: unknown" in lines
