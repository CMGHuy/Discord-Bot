"""v263 V263-13: the shadow end-of-scan set. The scan tests are DB-backed (a real
TradeLog through _scan_env): run /replicate-prod-db first."""
import json
import os
from types import SimpleNamespace

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.scanning import early_shadow, scan_run
from tests.scanning.test_early_post_scan import _run, early, outbox  # noqa: F401 (fixtures)
from tests.scanning.test_scan_rebuild_wiring import _Store

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")


def _item(ticker, score, *, ok=True, trend="bullish", entry=100.0):
    plan = SimpleNamespace(entry=entry, take_profit=entry * 1.1, stop_loss=entry * 0.95,
                           stop_distance_pct=5.0)
    return SimpleNamespace(
        result=SimpleNamespace(ticker=ticker, trend=trend, strategy="RSI", horizon_key="4w"),
        plan=plan, conf=SimpleNamespace(score=score, level=3), all_requirements_met=ok)


def _select(items, *, open_trades=(), cap=6.0, max_alerts=10):
    return early_shadow.dry_run_selection(
        items, open_tickers_at_start={t["ticker"] for t in open_trades},
        open_trades_at_start=list(open_trades), balance=10_000.0, risk_pct=1.0,
        cap_pct=cap, max_alerts=max_alerts)


def _rows():
    with open(early_shadow.SHADOW_PATH, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def test_the_shadow_file_lives_in_the_log_dir():
    assert early_shadow.SHADOW_PATH.endswith("early_post_shadow.jsonl")
    assert os.path.dirname(early_shadow.SHADOW_PATH) == config.LOG_DIR


def test_the_dry_run_is_best_first_and_skips_unmet_and_open_tickers():
    items = [_item("AAPL", 60), _item("MSFT", 90), _item("NVDA", 99, ok=False),
             _item("XOM", 80), _item("MSFT", 70, trend="bearish")]
    rows = _select(items, open_trades=[{"ticker": "XOM", "risk_pct": 1.0}])
    assert [(r["ticker"], r["direction"], r["score"]) for r in rows] == [
        ("MSFT", "bullish", 90), ("AAPL", "bullish", 60)]   # one trade per ticker
    assert rows[0] == {"ticker": "MSFT", "horizon": "4w", "direction": "bullish",
                       "score": 90, "heat_blocked": False}


def test_the_dry_run_counts_the_candidate_like_the_end_of_scan_path():
    rows = _select([_item("AAPL", 90), _item("MSFT", 80)],
                   open_trades=[{"ticker": "XOM", "risk_pct": 3.0}], cap=5.0)
    # AAPL: 3 + 1 in the book, + 1 candidate = 5 <= 5. MSFT: 5 + 1 > 5, flagged.
    assert [(r["ticker"], r["heat_blocked"]) for r in rows] == [("AAPL", False), ("MSFT", True)]


def test_the_dry_run_stops_at_the_per_scan_cap():
    rows = _select([_item(t, s) for t, s in (("A", 50), ("B", 70), ("C", 60))], max_alerts=2)
    assert [r["ticker"] for r in rows] == ["B", "C"]


def test_the_dry_run_leaves_the_scan_items_untouched():
    items = [_item("AAPL", 90), _item("AAPL", 80)]          # one dedup cluster
    _select(items)
    assert not any(hasattr(i, "combined_from") or hasattr(i, "cluster_siblings") for i in items)


def test_rows_for_alerts_items_and_suppressions():
    plan = SimpleNamespace(ticker="AAPL", horizon_key="2w", direction="bearish")
    assert early_shadow.alert_row(("e", None, plan, None), {"AAPL": 72}) == {
        "ticker": "AAPL", "horizon": "2w", "direction": "bearish", "score": 72}
    assert early_shadow.alert_row(("e", None, None, None), {}) is None
    assert early_shadow.suppressed_row(
        {"ticker": "MSFT", "by_ticker": "AAPL", "score": 60, "by_score": 72}) == {
        "ticker": "MSFT", "horizon": None, "direction": None, "score": 60}
    assert early_shadow.best_scores([_item("A", 50), _item("A", 70), _item("B", 10)]) == {
        "A": 70, "B": 10}


def test_append_shadow_writes_one_line_per_call(tmp_path, monkeypatch):
    path = tmp_path / "deep" / "shadow.jsonl"
    early_shadow.append_shadow({"ts": "t1", "shadow": []}, str(path))
    monkeypatch.setattr(early_shadow, "SHADOW_PATH", str(path))
    early_shadow.append_shadow({"ts": "t2", "shadow": []})
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["ts"] for line in lines] == ["t1", "t2"]


def test_an_early_scan_appends_one_row_and_the_dry_run_adds_no_side_effect(early, outbox):
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(_Store.plans) == len(outbox["stub"]) == len(progress.early_alerts) == 1
    assert len(scan_run.trade_log.get_trades(status=None, limit=None)) == 1
    [row] = _rows()
    assert set(row) == {"ts", "posted_early", "held", "end_pass", "suppressed", "shadow",
                        "heat_end_pct", "cap_pct"}
    assert [r["ticker"] for r in row["posted_early"]] == ["T0"]
    assert [r["ticker"] for r in row["shadow"]] == ["T0"]
    assert row["posted_early"][0]["direction"] == row["shadow"][0]["direction"]
    assert row["held"] == row["end_pass"] == row["suppressed"] == []
    assert row["cap_pct"] == 100.0 and row["heat_end_pct"] >= 0.0


@pytest.mark.parametrize("wake, switch", [(None, "on"), (lambda: None, "off")])
def test_an_end_of_scan_scan_writes_no_shadow_row(early, outbox, monkeypatch, wake, switch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", switch)
    _run(wake)
    assert not os.path.exists(early_shadow.SHADOW_PATH)


def test_a_failing_shadow_write_never_breaks_the_scan(early, outbox, monkeypatch, caplog):
    def boom(row, path=None):
        raise OSError("disk full")

    monkeypatch.setattr(early_shadow, "append_shadow", boom)
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert len(progress.early_alerts) == 1
    assert "Early-post shadow row not written" in caplog.text


def _open_read(exc):
    def get_trades(**_kwargs):
        raise exc

    return SimpleNamespace(trade_log=SimpleNamespace(get_trades=get_trades))


def test_a_failing_open_trades_read_skips_the_shadow(early, caplog):
    ap = _open_read(ValueError("bad row"))
    assert scan_run._shadow_open_at_start(object(), ap) is None
    assert "Early-post shadow skipped" in caplog.text
    scan_run._write_shadow(object(), ap, None)
    assert not os.path.exists(early_shadow.SHADOW_PATH)


def test_a_halting_open_trades_read_still_raises(early):
    with pytest.raises(StoreWriteHalt):
        scan_run._shadow_open_at_start(object(), _open_read(StoreWriteHalt("db down")))


def test_the_row_lists_the_held_end_pass_and_suppressed_entries(early):
    held, merged = _item("HLD", 65), _item("END", 75)
    plan = SimpleNamespace(ticker="END", horizon_key="4w", direction="bullish")
    ectx = SimpleNamespace(merged=[held, merged], held=[(held, object())],
                           sink=SimpleNamespace(posted=[]))
    ap = SimpleNamespace(
        account_cfg={"balance": 10_000.0, "risk_pct": 1.0}, posted={},
        alerts=[("embed", None, plan, None)],
        suppressed=[{"ticker": "SUP", "by_ticker": "END", "score": 60, "by_score": 75}],
        trade_log=SimpleNamespace(get_trades=lambda **_kwargs: []))

    scan_run._write_shadow(ectx, ap, [])

    [row] = _rows()
    assert row["held"] == [{"ticker": "HLD", "horizon": "4w", "direction": "bullish", "score": 65}]
    assert row["end_pass"] == [{"ticker": "END", "horizon": "4w", "direction": "bullish", "score": 75}]
    assert row["suppressed"] == [{"ticker": "SUP", "horizon": None, "direction": None, "score": 60}]
