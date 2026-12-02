"""v253 V253-1: the start gate reads a repo tree and decides pass / blocked."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "v253_start_gate", Path(__file__).resolve().parents[2] / "scripts/dev/v253_start_gate.py")
gate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gate)


def _touch(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _v252_tree(root: Path) -> None:
    for rel in gate.V252_PRESENT:
        _touch(root, rel)
    _touch(root, "frontend/src/app/shell/profile-menu.ts",
           "@Component({ styleUrl: './profile-menu.component.scss' })\n")


def test_a_merged_v252_tree_has_nothing_missing(tmp_path):
    _v252_tree(tmp_path)
    assert gate.v252_missing(tmp_path) == []


def test_an_empty_tree_misses_every_marker(tmp_path):
    missing = gate.v252_missing(tmp_path)
    assert missing == [f"missing {p}" for p in gate.V252_PRESENT]


def test_a_leftover_css_file_blocks(tmp_path):
    _v252_tree(tmp_path)
    _touch(tmp_path, "frontend/src/styles/motion.css")
    assert gate.v252_missing(tmp_path) == ["still present frontend/src/styles/motion.css"]


def test_inline_styles_in_the_profile_menu_block(tmp_path):
    _v252_tree(tmp_path)
    _touch(tmp_path, "frontend/src/app/shell/profile-menu.ts", "@Component({ styles: `x` })\n")
    assert gate.v252_missing(tmp_path) == [
        "inline styles: still in frontend/src/app/shell/profile-menu.ts"]


def test_v249_state_reads_the_as_of_mark(tmp_path):
    assert gate.v249_state(tmp_path) == "unbuilt"
    _touch(tmp_path, gate.V249_MARKER)
    assert gate.v249_state(tmp_path) == "built"


def test_footprint_counts_every_token_per_file_and_skips_clean_files(tmp_path):
    _touch(tmp_path, "frontend/src/app/a.ts",
           "import { MotionService, provideMotion } from './m';\nprovideMotion('off');\n")
    _touch(tmp_path, "frontend/src/index.html", '<html data-motion="pending">')
    _touch(tmp_path, "frontend/src/styles/_tokens.scss", "--motion-scale: 1;\n")
    _touch(tmp_path, "frontend/src/app/clean.ts", "export const x = 1;\n")
    _touch(tmp_path, "frontend/src/app/notes.md", "MotionService")  # not a source suffix
    assert gate.motion_footprint(tmp_path) == {
        "frontend/src/app/a.ts": 3,
        "frontend/src/index.html": 1,
        "frontend/src/styles/_tokens.scss": 1,
    }


def test_footprint_of_a_tree_without_frontend_is_empty(tmp_path):
    assert gate.motion_footprint(tmp_path) == {}


def test_event_sources_report_found_and_not_found(tmp_path):
    _touch(tmp_path, "swingbot/core/planning/plan_manager.py",
           '_STOPPED_REASONS = frozenset({"loss", "scratch", "tp1_runner_be", "tp1_runner_trail"})\n')
    found = dict(gate.event_sources(tmp_path))
    assert found["stop-hit reasons are loss/scratch/tp1_runner_be/tp1_runner_trail"] is True
    assert found["plan ids are uuid4"] is False          # builders.py absent
    assert len(found) == len(gate.EVENT_SOURCES)


def test_main_exits_1_and_still_writes_the_footprint_when_blocked(tmp_path, capsys):
    assert gate.main(["--root", str(tmp_path)]) == 1
    assert (tmp_path / "logs/v253/footprint.txt").is_file()
    assert "BLOCKED" in capsys.readouterr().out


def test_main_exits_0_on_a_merged_tree(tmp_path, capsys):
    _v252_tree(tmp_path)
    assert gate.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "PASS" in out and "v249: unbuilt" in out


def test_the_live_repo_has_every_event_source():
    """The real tree: Handoff 10's map must hold before V253-2/V253-11 use it."""
    root = Path(__file__).resolve().parents[2]
    missing = [label for label, ok in gate.event_sources(root) if not ok]
    assert missing == []
