"""shared_lookups: config roots and checkpointed loading (V258-4)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

SLUG = "E--repo"
PLAN = "2026-11-30-v900-demo"
CODE = "def build_row(snapshot, plan, horizon):"
DAY = "2026-11-20"


def transcript(config, run_id, folder=SLUG, agent="plan-writer", day=DAY, prompt=None, code=CODE):
    prompt = prompt or f"mode=part 1 docs/superpowers/plans/{PLAN}_0-index.md"
    stamp = f"{day}T09:00:00Z"
    events = [
        {"type": "user", "timestamp": stamp, "message": {"role": "user", "content": prompt}},
        {"type": "assistant", "timestamp": stamp, "message": {
            "id": "m1", "role": "assistant", "usage": {}, "content": [
                {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "x.py"}}]}},
        {"type": "user", "timestamp": stamp, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": code}]}},
    ]
    path = config / "projects" / folder / "session" / "subagents" / f"{run_id}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    path.with_suffix(".meta.json").write_text(json.dumps({"agentType": agent}), encoding="utf-8")
    return path


def load(*roots, since=None, until=None, cache=None):
    return shared_lookups.load_runs(list(roots), SLUG, since, until, cache)


@pytest.fixture
def reads(monkeypatch):
    seen, original = [], shared_lookups.read_run

    def spy(run):
        seen.append(run.path.stem)
        return original(run)
    monkeypatch.setattr(shared_lookups, "read_run", spy)
    return seen


def test_project_roots_are_the_checkout_and_its_worktrees(tmp_path):
    names = [SLUG, f"{SLUG}--claude-worktrees-b", f"{SLUG}--claude-worktrees-a", f"{SLUG}-fork", "other"]
    for name in names:
        (tmp_path / "projects" / name).mkdir(parents=True)
    assert [p.name for p in shared_lookups.project_roots(tmp_path, SLUG)] == [names[0], names[2], names[1]]
    assert shared_lookups.project_roots(tmp_path / "none", SLUG) == []


def test_two_roots_are_summed_and_a_shared_run_counts_once(tmp_path, reads):
    a, b = tmp_path / "bo", tmp_path / "meo"
    transcript(a, "agent-1")
    transcript(a, "agent-2", folder=f"{SLUG}--claude-worktrees-x")
    transcript(b, "agent-1")
    transcript(b, "agent-3")
    assert sorted(run.run_id for run in load(a, b)) == ["agent-1", "agent-2", "agent-3"]
    assert sorted(reads) == ["agent-1", "agent-2", "agent-3"]


def test_the_window_is_inclusive_on_the_first_timestamp(tmp_path):
    for day in ("2026-10-31", "2026-11-01", "2026-11-30", "2026-12-01"):
        transcript(tmp_path, f"agent-{day}", day=day)
    found = load(tmp_path, since=date(2026, 11, 1), until=date(2026, 11, 30))
    assert [run.started[:10] for run in found] == ["2026-11-01", "2026-11-30"]


def test_a_file_last_written_before_the_window_is_not_read(tmp_path, reads):
    path = transcript(tmp_path, "agent-old", day="2026-09-01")
    old = 1_788_220_800  # 2026-09-01 UTC
    os.utime(path, (old, old))
    assert load(tmp_path, since=date(2026, 11, 1)) == []
    assert reads == []


def test_a_restart_reads_only_what_is_not_cached(tmp_path, reads):
    cache = tmp_path / "cache"
    transcript(tmp_path, "agent-1")
    first = load(tmp_path, cache=cache)
    transcript(tmp_path, "agent-2")
    second = load(tmp_path, cache=cache)
    assert reads == ["agent-1", "agent-2"]
    assert second[0] == first[0]
    assert not list(cache.glob("*.tmp"))


def test_each_run_is_stored_before_the_next_is_read(tmp_path, monkeypatch):
    cache, original = tmp_path / "cache", shared_lookups.read_run
    transcript(tmp_path, "agent-1")
    transcript(tmp_path, "agent-2")

    def broken(run):
        if run.path.stem == "agent-2":
            raise RuntimeError("stopped")
        return original(run)
    monkeypatch.setattr(shared_lookups, "read_run", broken)
    with pytest.raises(RuntimeError):
        load(tmp_path, cache=cache)
    assert len(list(cache.glob("*.json"))) == 1


def test_the_cache_holds_no_transcript_text(tmp_path):
    transcript(tmp_path, "agent-1")
    load(tmp_path, cache=tmp_path / "cache")
    stored = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "cache").glob("*.json"))
    assert stored and CODE not in stored


@pytest.mark.parametrize("change", ["grown", "corrupt", "version"])
def test_a_stale_or_broken_entry_is_read_again(tmp_path, reads, monkeypatch, change):
    cache = tmp_path / "cache"
    path = transcript(tmp_path, "agent-1")
    load(tmp_path, cache=cache)
    if change == "grown":
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    elif change == "corrupt":
        next(cache.glob("*.json")).write_text("{", encoding="utf-8")
    else:
        monkeypatch.setattr(shared_lookups, "CACHE_VERSION", shared_lookups.CACHE_VERSION + 1)
    load(tmp_path, cache=cache)
    assert reads == ["agent-1", "agent-1"]


def test_progress_goes_to_stderr(tmp_path, capsys):
    transcript(tmp_path, "agent-1")
    load(tmp_path)
    out, err = capsys.readouterr()
    assert out == "" and "100% (1/1)" in err
