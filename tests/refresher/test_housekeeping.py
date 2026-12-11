"""v264: the housekeeping table wired to this deployment (paths, DB rules, status)."""
import json
import logging
import os
import sys
import types
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from swingbot import config
from swingbot.core.infra import retention, telemetry_archive
from swingbot.refresher import housekeeping

UTC = timezone.utc
NOW = datetime(2026, 12, 4, 21, 30, tzinfo=UTC)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(config, "LOG_DIR", str(tmp_path / "logs"))
    (tmp_path / "data").mkdir()
    return tmp_path


@contextmanager
def fake_connect():
    yield "conn"


class FakeCounts:
    def __init__(self, older=0):
        self.older, self.calls = older, []

    def count_older(self, before, *, conn):
        self.calls.append(("count", before, conn))
        return self.older

    def prune_counts(self, before, *, conn):
        self.calls.append(("prune", before, conn))
        return self.older


class FakeTrades:
    def __init__(self, rows=()):
        self.rows, self.since = list(rows), []

    def chart_trades(self, since, *, conn=None):
        self.since.append(since)
        return self.rows


@pytest.fixture
def repos(monkeypatch):
    counts, trades = FakeCounts(), FakeTrades()
    monkeypatch.setattr(housekeeping, "market_shared_repo", lambda: counts)
    monkeypatch.setattr(housekeeping, "trades_repo", lambda: trades)
    return types.SimpleNamespace(counts=counts, trades=trades)


def _old(path: Path, days: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 8)
    stamp = (NOW - timedelta(days=days)).timestamp()
    os.utime(path, (stamp, stamp))
    return path


def test_paths_follow_config(tree):
    assert housekeeping.project_root() == tree
    assert Path(config.DATA_DIR) == housekeeping.project_root() / "data"
    assert housekeeping.status_path() == os.path.join(str(tree / "logs"), "housekeeping_status.json")


def test_default_rules_are_the_spec_table_in_order(tree, repos):
    names = [r.name for r in housekeeping.default_rules(NOW, connect=fake_connect)]
    assert names == ["telemetry", "chart_cache", "full_history", "growth_sims",
                     "trade_charts", "market_fetch_counts"]


def test_telemetry_rule_plans_nothing_for_a_current_live_file(tree):
    live = tree / "data" / telemetry_archive.LIVE_NAME
    live.write_text(json.dumps({"at": "2026-12-01T10:00:00+00:00"}) + "\n", encoding="utf-8")
    assert housekeeping.telemetry_rule().plan(NOW, tree) == []


def test_telemetry_rule_rotates_closed_months_with_the_planned_now(tree):
    data = tree / "data"
    rows = [{"at": "2026-10-15T12:00:00+00:00", "duration_s": 1.0},
            {"at": "2026-12-02T12:00:00+00:00", "duration_s": 2.0}]
    (data / telemetry_archive.LIVE_NAME).write_text(
        "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    results = retention.run_rules([housekeeping.telemetry_rule(settle_s=0)], NOW, tree)
    assert results["telemetry"].removed == 1 and results["telemetry"].error is None
    assert os.path.exists(telemetry_archive.archive_path(str(data), "2026-10"))
    live = (data / telemetry_archive.LIVE_NAME).read_text(encoding="utf-8")
    assert "2026-12-02" in live and "2026-10-15" not in live


def test_fetch_counts_cutoff_is_exactly_90_days_before_now(repos):
    repos.counts.older = 3
    rule = housekeeping.fetch_counts_rule(fake_connect)
    [action] = rule.plan(NOW, Path("."))
    cutoff = NOW - timedelta(days=90)
    assert action.target == cutoff.isoformat() and "3 row(s)" in action.detail
    rule.apply(action)
    assert repos.counts.calls == [("count", cutoff, "conn"), ("prune", cutoff, "conn")]


def test_fetch_counts_plans_nothing_without_old_rows(repos):
    assert housekeeping.fetch_counts_rule(fake_connect).plan(NOW, Path(".")) == []


def test_referenced_names_cover_the_scan_and_view_charts(repos):
    repos.trades.rows = [{"ticker": "AAPL", "trade_id": "T1"}]
    names = housekeeping.referenced_chart_names(NOW, conn="conn")
    assert names == {"AAPL_T1.png", "AAPL_T1_view.png"}
    assert repos.trades.since == [NOW - timedelta(days=365)]


def _chart_rule(now):
    return [r for r in housekeeping.default_rules(now, connect=fake_connect) if r.name == "trade_charts"]


def test_table_keeps_referenced_old_charts_and_deletes_the_rest(tree, repos):
    charts = tree / "exports" / "trade_charts"
    kept = [_old(charts / "AAPL_T1.png", 400), _old(charts / "AAPL_T1_view.png", 400),
            _old(charts / "MSFT_T2.png", 30)]
    gone = _old(charts / "MSFT_T9.png", 400)
    repos.trades.rows = [{"ticker": "AAPL", "trade_id": "T1"}]
    results = retention.run_rules(_chart_rule(NOW), NOW, tree)
    assert all(p.exists() for p in kept) and not gone.exists()
    assert results["trade_charts"].removed == 1


def test_no_expired_chart_never_queries_the_trades(tree, repos):
    _old(tree / "exports" / "trade_charts" / "AAPL_T1.png", 10)
    retention.run_rules(_chart_rule(NOW), NOW, tree)
    assert repos.trades.since == []


def test_fetch_counts_reads_a_naive_now_as_utc(repos):
    repos.counts.older = 1
    [action] = housekeeping.fetch_counts_rule(fake_connect).plan(NOW.replace(tzinfo=None), Path("."))
    assert action.target == (NOW - timedelta(days=90)).isoformat()
    assert repos.counts.calls == [("count", NOW - timedelta(days=90), "conn")]


def _rule(name, actions=(), boom=None):
    def plan(now, root):
        if boom:
            raise boom
        return [retention.Action(name, t, 3) for t in actions]
    return retention.Rule(name, plan, lambda action: None)


def test_the_table_never_touches_data_backups_or_market_data(tree, repos):
    keep = [_old(tree / "data" / "watchlist.json", 400), _old(tree / "backups" / "x.tar.gz", 400),
            _old(tree / "market_data" / "AAPL.csv", 400), _old(tree / "logs" / "bot.log", 400)]
    housekeeping.run_housekeeping(NOW, rules=housekeeping.default_rules(NOW, connect=fake_connect))
    assert all(p.exists() for p in keep)


def test_run_writes_the_status_file_and_one_summary_line(tree, caplog):
    caplog.set_level(logging.INFO, logger="swingbot.refresher.housekeeping")
    record = housekeeping.run_housekeeping(
        NOW, rules=[_rule("ok_rule", ["a", "b"]), _rule("bad_rule", boom=OSError("disk"))])
    on_disk = json.loads(Path(housekeeping.status_path()).read_text(encoding="utf-8"))
    assert on_disk == record and record["outcome"] == "error"
    assert record["rules"]["ok_rule"] == {"removed": 2, "bytes": 6, "error": None}
    assert "OSError" in record["rules"]["bad_rule"]["error"]
    assert record["started"] == NOW.isoformat() and record["finished"] >= record["started"]
    summaries = [r.getMessage() for r in caplog.records
                 if r.name == "swingbot.refresher.housekeeping" and r.getMessage().startswith("housekeeping ")]
    assert len(summaries) == 1 and "ok_rule removed=2" in summaries[0]


def test_dry_run_writes_nothing_and_returns_the_plan(tree):
    result = housekeeping.run_housekeeping(
        NOW, dry_run=True, rules=[_rule("ok_rule", ["a"]), _rule("bad_rule", boom=ValueError("x"))])
    assert not os.path.exists(housekeeping.status_path())
    assert [a.target for a in result["plan"]["ok_rule"]] == ["a"]
    assert result["plan"]["bad_rule"] == [] and "ValueError" in result["errors"]["bad_rule"]


def _fake_events(monkeypatch):
    from swingbot.core import infra
    seen = []
    fake = types.SimpleNamespace(emit=lambda name, **fields: seen.append((name, fields)))
    monkeypatch.setitem(sys.modules, "swingbot.core.infra.events", fake)
    monkeypatch.setattr(infra, "events", fake, raising=False)
    return seen


def test_a_run_emits_one_refresher_job_event(tree, monkeypatch):
    seen = _fake_events(monkeypatch)
    housekeeping.run_housekeeping(NOW, rules=[_rule("ok_rule", ["a", "b"])])
    [(name, fields)] = seen
    assert name == "refresher.job" and fields["job"] == "housekeeping"
    assert fields["outcome"] == "ok" and fields["items"] == 2 and fields["duration_s"] >= 0


def test_no_event_writer_is_silent(tree, monkeypatch):
    from swingbot.core import infra
    monkeypatch.delattr(infra, "events", raising=False)
    monkeypatch.setitem(sys.modules, "swingbot.core.infra.events", None)
    record = housekeeping.run_housekeeping(NOW, rules=[_rule("ok_rule")])
    assert record["outcome"] == "ok"


def test_read_status_missing_corrupt_and_valid(tree):
    assert housekeeping.read_status() is None
    path = Path(housekeeping.status_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json", encoding="utf-8")
    assert housekeeping.read_status() is None
    path.write_text(json.dumps({"outcome": "ok"}), encoding="utf-8")
    assert housekeeping.read_status() == {"outcome": "ok"}
    assert housekeeping.read_status(str(path)) == {"outcome": "ok"}


def test_a_raising_event_writer_still_records_the_run(tree, monkeypatch):
    from swingbot.core import infra
    calls = []

    def emit(name, **fields):
        calls.append(name)
        raise RuntimeError("writer down")

    fake = types.SimpleNamespace(emit=emit)
    monkeypatch.setitem(sys.modules, "swingbot.core.infra.events", fake)
    monkeypatch.setattr(infra, "events", fake, raising=False)
    record = housekeeping.run_housekeeping(NOW, rules=[_rule("ok_rule", ["a"])])
    assert calls == ["refresher.job"] and record["outcome"] == "ok"
    assert housekeeping.read_status() == record


def test_a_run_without_rules_uses_the_default_table(tree, monkeypatch):
    asked = []

    def table(now):
        asked.append(now)
        return [_rule("default_rule", ["a"])]

    monkeypatch.setattr(housekeeping, "default_rules", table)
    record = housekeeping.run_housekeeping(NOW)
    assert asked == [NOW]
    assert record["rules"]["default_rule"]["removed"] == 1


def test_read_status_rejects_a_record_that_is_not_an_object(tree):
    path = Path(housekeeping.status_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[1]", encoding="utf-8")
    assert housekeeping.read_status() is None

