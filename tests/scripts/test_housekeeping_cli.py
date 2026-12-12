"""scripts/ops/housekeeping.py: dry run only, prints the plan, never applies."""
import importlib.util
from pathlib import Path

import pytest

from swingbot.core.infra.retention import Action
from swingbot.refresher import housekeeping

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("housekeeping_cli", ROOT / "scripts" / "ops" / "housekeeping.py")
cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cli)

PLAN = {"plan": {"chart_cache": [Action("chart_cache", "/x/exports/chart_cache/a.png", 10),
                                 Action("chart_cache", "/x/exports/chart_cache/b.png", 5)],
                 "market_fetch_counts": [Action("market_fetch_counts", "2026-09-05T21:30:00+00:00", 0,
                                                "12 row(s) with hour < 2026-09-05T21:30:00+00:00")],
                 "trade_charts": []},
        "errors": {}}


def test_format_plan_lists_every_rule_with_counts_and_bytes():
    lines = cli.format_plan(PLAN)
    assert lines[0] == "chart_cache: 2 action(s), 15 bytes"
    assert "  /x/exports/chart_cache/a.png" in lines
    assert any("12 row(s)" in line for line in lines)
    assert "trade_charts: 0 action(s), 0 bytes" in lines


def test_dry_run_prints_the_plan_and_exits_0(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(housekeeping, "run_housekeeping",
                        lambda now=None, *, dry_run=False, rules=None: seen.append(dry_run) or PLAN)
    assert cli.main(["--dry-run"]) == 0
    assert seen == [True]
    assert "chart_cache: 2 action(s), 15 bytes" in capsys.readouterr().out


def test_a_failing_rule_exits_1_and_is_printed(monkeypatch, capsys):
    failing = {"plan": {"telemetry": []}, "errors": {"telemetry": "ValueError: bad archive"}}
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: failing)
    assert cli.main(["--dry-run"]) == 1
    assert "telemetry: ERROR ValueError: bad archive" in capsys.readouterr().out


@pytest.mark.parametrize("argv", [[], ["--apply"]])
def test_there_is_no_apply_path(argv, monkeypatch):
    monkeypatch.setattr(housekeeping, "run_housekeeping", lambda *a, **k: pytest.fail("ran"))
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 2
