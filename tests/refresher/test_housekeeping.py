"""v264: the housekeeping table wired to this deployment (paths, DB rules, status)."""
import json
import os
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
