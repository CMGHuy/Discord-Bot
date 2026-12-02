"""shared_lookups: the table, the proof measures and the CLI (V258-4b)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

# the transcript builder of the loading tests, and the module they loaded
_SPEC = importlib.util.spec_from_file_location(
    "shared_lookups_cli_tests", Path(__file__).with_name("test_shared_lookups_cli.py"))
cli = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = cli
_SPEC.loader.exec_module(cli)
shared_lookups, transcript = cli.shared_lookups, cli.transcript
CODE, DAY, PLAN = cli.CODE, cli.DAY, cli.PLAN
OTHER = "2026-11-29-v899-other"


def run(run_id, agent="plan-writer", mode="part", plan=PLAN, task="", lines=(CODE,), outcomes=()):
    lookups = tuple(shared_lookups.Lookup(shared_lookups.line_keys(t), 500) for t in lines)
    return shared_lookups.Run(run_id, agent, mode, plan, task, "", lookups, 2, frozenset(), 1,
                              shared_lookups.Outcomes(*outcomes))


def test_table_totals_come_first_then_plans():
    rows = shared_lookups.table([
        run("a", outcomes=(2, 1)), run("b", lines=(CODE, CODE)),
        run("c", plan=shared_lookups.UNATTRIBUTED), run("d", mode="index")])
    assert [(r.plan, r.mode, r.runs) for r in rows] == [
        ("(all)", "index", 1), ("(all)", "part", 3),
        (PLAN, "index", 1), (PLAN, "part", 2), ("unattributed", "part", 1)]
    total, per_plan = rows[1], rows[3]
    assert (total.lookups_per_run, total.doc_reads_per_run) == (4 / 3, 2)
    assert (per_plan.kb_per_run, per_plan.lint_failures, per_plan.blocked, per_plan.unparsed) == (0.75, 2, 1, 2)
    # run a looked the line up first, run b twice after it; c has no plan to compare with
    assert total.repeated_share == per_plan.repeated_share == pytest.approx(2 / 3)


def test_fix_rounds_stand_on_the_reviewer_row_and_empty_is_empty():
    rows = shared_lookups.table([
        run("a", "task-reviewer", "-", task="V900-1", lines=(), outcomes=(0, 0, 1)),
        run("b", "task-reviewer", "-", task="V900-1", lines=(), outcomes=(0, 0, 1)),
        run("c", "task-implementer", "-", task="V900-1", lines=())])
    assert {r.agent: r.fix_rounds for r in rows if r.plan == PLAN} == {
        "task-reviewer": 1, "task-implementer": 0}
    assert all(r.repeated_share == 0 for r in rows)
    assert shared_lookups.table([]) == []


def test_measures_are_over_attributed_runs():
    runs = [
        run("a", outcomes=(3, 1)), run("b", lines=(CODE, CODE)),
        run("z", plan=shared_lookups.UNATTRIBUTED, outcomes=(9, 1)),
        run("r", "task-reviewer", "-", task="V900-1", outcomes=(0, 0, 1)),
        run("i", "task-implementer", "-", task="V900-1", outcomes=(0, 1))]
    lines = shared_lookups._measures(runs, shared_lookups.repeats(runs))
    assert lines[0].endswith("lookups per run: 1.5 (2 runs)")
    assert lines[1].endswith("66.7%")
    assert "3.00 lint failures, 1.00 BLOCKED (1 plans)" in lines[2]
    assert "1.00 tasks with a fix round, 1.00 implementer BLOCKED (1 plans)" in lines[3]


@pytest.mark.parametrize("built, measure", [
    (True, "1.00 tasks with a fix round, 0.00 implementer BLOCKED (1 plans)"),
    (False, "0.00 tasks with a fix round, 0.00 implementer BLOCKED (0 plans)"),
])
def test_fix_rounds_count_only_plans_with_implementer_runs(built, measure):
    runs = [run("r", "task-reviewer", "-", task="V900-1", outcomes=(0, 0, 1)),
            run("o", "task-reviewer", "-", plan=OTHER, task="V899-1", outcomes=(0, 0, 1))]
    if built:
        runs.append(run("i", "task-implementer", "-", task="V900-1"))
    assert measure in shared_lookups._measures(runs, shared_lookups.repeats(runs))[3]


@pytest.fixture
def slug(monkeypatch):
    monkeypatch.setattr(shared_lookups.agent_cost, "_main_checkout", lambda: Path("repo"))
    return shared_lookups.agent_cost.repo_slug(Path("repo"))


def test_main_prints_the_table_and_the_unattributed_share(tmp_path, slug, capsysbinary):
    a, b = tmp_path / "a", tmp_path / "b"
    transcript(a, "agent-1", folder=slug)
    transcript(b, "agent-2", folder=slug, prompt="mode=part of v900")
    argv = ["--root", str(a), "--root", str(b), "--since", DAY, "--until", DAY]
    assert shared_lookups.main([*argv, "--cache", str(tmp_path / "cache")]) == 0
    out = capsysbinary.readouterr().out.decode("utf-8")
    assert "Runs: 2; unattributed: 1 (50.0%); unparsed events: 0" in out
    assert "| (all) | plan-writer | part | 2 | 1.0 |" in out


@pytest.mark.parametrize("argv, reason", [
    (["--root", "missing"], "no transcripts of this repo under"),
    (["--root", "a", "--since", "2030-01-01"], "no run in the given dates"),
])
def test_main_gives_one_reason_when_there_is_nothing(tmp_path, slug, capsys, monkeypatch, argv, reason):
    transcript(tmp_path / "a", "agent-1", folder=slug)
    monkeypatch.chdir(tmp_path)
    assert shared_lookups.main(argv) == 1
    assert reason in capsys.readouterr().err


def test_the_root_defaults_to_the_config_folder(tmp_path, slug, monkeypatch, capsysbinary):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    transcript(tmp_path, "agent-1", folder=slug)
    assert shared_lookups.main([]) == 0
    assert b"Runs: 1;" in capsysbinary.readouterr().out


@pytest.fixture
def report(tmp_path, slug, capsysbinary):
    for run_id, plan in (("agent-1", PLAN), ("agent-2", PLAN), ("agent-3", OTHER), ("agent-4", "v900")):
        transcript(tmp_path, run_id, folder=slug, prompt=f"mode=part docs/superpowers/plans/{plan}.md")

    def call(*plans):
        argv = ["--root", str(tmp_path)] + [arg for plan in plans for arg in ("--plan", plan)]
        code = shared_lookups.main(argv)
        out, err = capsysbinary.readouterr()
        return code, out.decode("utf-8"), err.decode("utf-8")
    return call


@pytest.mark.parametrize("plans, runs, counted, share", [
    ((), 4, 3, "33.3%"),
    ((PLAN,), 2, 2, "50.0%"),
    ((OTHER,), 1, 1, "0.0%"),
    ((PLAN, OTHER), 3, 3, "33.3%"),
])
def test_plan_filters_rows_and_measures(report, plans, runs, counted, share):
    code, out, _ = report(*plans)
    assert code == 0
    assert f"Runs: {runs}; unattributed: {runs - counted} " in out
    assert f"lookups per run: 1.0 ({counted} runs)" in out
    assert f"- B. Repeated share, writers: {share}" in out
    assert f"| (all) | plan-writer | part | {runs} |" in out
    shown = {line.split(" | ")[0][2:] for line in out.splitlines() if " | plan-writer | " in line}
    assert shown == {"(all)", *(plans or (PLAN, OTHER, "unattributed"))}
    every = report()[1].splitlines()
    assert all(line in every for line in out.splitlines() if line.startswith("| 2026-"))


@pytest.mark.parametrize("plans", [("v900",), (PLAN, "2026-01-01-v1-none")])
def test_an_unknown_plan_exits_2_with_one_reason(report, plans):
    code, out, err = report(*plans)
    assert (code, out) == (2, "")
    assert err.splitlines()[-1] == f"shared_lookups: no run of plan {plans[-1]} in the given dates"
