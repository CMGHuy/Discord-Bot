"""v262 V262-1: the phase profiler's pure helpers. The real run against a
watchlist is the task's measurement step, never a unit test."""
from __future__ import annotations

import cProfile
import pathlib
import pstats
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import profile_scan_phases as p  # noqa: E402


def _inner(n):
    return sum(i * i for i in range(n))


def _busy():
    return [_inner(2000) for _ in range(20)]


def _stats():
    prof = cProfile.Profile()
    prof.runcall(_busy)
    return pstats.Stats(prof)


def test_summarize_profile_sorts_by_cumulative_time_and_caps_at_top():
    out = p.summarize_profile(_stats(), top=3)
    assert set(out) == {"total_s", "functions", "top"}
    assert len(out["top"]) == 3 and out["functions"] >= 3
    cums = [row["cumtime_s"] for row in out["top"]]
    assert cums == sorted(cums, reverse=True)
    assert set(out["top"][0]) == {"func", "ncalls", "tottime_s", "cumtime_s"}


def test_summarize_profile_names_functions_by_file_line_and_name():
    out = p.summarize_profile(_stats(), top=50)
    names = [row["func"] for row in out["top"]]
    assert any(n.endswith("(_inner)") and "test_profile_scan_phases.py:" in n for n in names)
    inner = next(row for row in out["top"] if row["func"].endswith("(_inner)"))
    assert inner["ncalls"] == 20


def test_bounded_summary_groups_by_phase_and_worker():
    calls = [("crawl", "_timed_daily_batch", 1.5), ("crawl", "_timed_daily_batch", 0.5),
             ("crawl", "_delta_provider_worker", 2.0), ("live_prices", "_price_batch_with_sources", 3.25)]
    assert p.bounded_summary(calls) == {
        "crawl": {"_timed_daily_batch": {"calls": 2, "seconds": 2.0},
                  "_delta_provider_worker": {"calls": 1, "seconds": 2.0}},
        "live_prices": {"_price_batch_with_sources": {"calls": 1, "seconds": 3.25}},
    }


def test_bounded_summary_of_nothing_is_empty():
    assert p.bounded_summary([]) == {}


def _inline_bounded(fn, args, timeout_seconds, label):
    return fn(*args)


def _worker(x):
    return x * 2


def test_run_phases_attributes_each_bounded_call_to_its_phase(monkeypatch):
    from swingbot.core.scanning import fetch

    monkeypatch.setattr(fetch, "_run_bounded", _inline_bounded)
    phases = {
        "crawl": lambda: fetch._run_bounded(_worker, (1,), 5, "crawl chunk"),
        "live_prices": lambda: [fetch._run_bounded(_worker, (i,), 5, "prices") for i in range(2)],
        "enrichment": lambda: None,
    }
    out = p.run_phases(phases, p.BoundedTally())
    assert list(out["phases_s"]) == ["crawl", "live_prices", "enrichment"]
    assert all(v >= 0 for v in out["phases_s"].values())
    assert out["bounded"]["crawl"]["_worker"]["calls"] == 1
    assert out["bounded"]["live_prices"]["_worker"]["calls"] == 2
    assert "enrichment" not in out["bounded"]
    assert set(out["profiles"]) == {"crawl", "live_prices", "enrichment"}
    assert out["errors"] == {}
    assert fetch._run_bounded is _inline_bounded     # uninstalled afterwards


def test_run_phases_records_a_failed_phase_and_restores_run_bounded(monkeypatch):
    from swingbot.core.scanning import fetch

    monkeypatch.setattr(fetch, "_run_bounded", _inline_bounded)

    def boom():
        raise RuntimeError("phase failed")

    out = p.run_phases({"crawl": boom, "live_prices": lambda: None}, p.BoundedTally())
    assert out["errors"] == {"crawl": "RuntimeError: phase failed"}
    assert set(out["phases_s"]) == {"crawl", "live_prices"}
    assert fetch._run_bounded is _inline_bounded
