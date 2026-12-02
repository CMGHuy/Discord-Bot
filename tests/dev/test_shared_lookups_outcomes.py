"""shared_lookups: lint failures, BLOCKED returns and fix rounds (V258-3)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "shared_lookups.py"
_SPEC = importlib.util.spec_from_file_location("shared_lookups", SCRIPT)
shared_lookups = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = shared_lookups
_SPEC.loader.exec_module(shared_lookups)

LINT = "python scripts/dev/plan_lint.py docs/superpowers/plans/x.md"
WAITING = "  ledger: no ### Task yet for V900-2\n"
REAL = "  x.md: Task V900-1 appears twice\n"


def fail(count):
    return f"PLAN LINT: FAIL  2 file(s), {count} problem(s)\n"


def assistant(msg_id, block):
    return json.dumps({"type": "assistant", "message": {
        "id": msg_id, "role": "assistant", "content": [block], "usage": {"output_tokens": 1}}})


def call(tool_id, name, **tool_input):
    return assistant(f"m-{tool_id}", {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input})


def result(tool_id, text):
    return json.dumps({"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_id, "content": text}]}})


def report(text):
    return call("end", "SubagentHandback", message=text)


def outcomes(*lines, agent="plan-writer"):
    cost = shared_lookups.agent_cost
    return shared_lookups.count_outcomes(cost.dedup(cost.iter_events(lines)), agent)


@pytest.mark.parametrize("output, failures", [
    ("PLAN LINT: PASS  2 file(s), 0 problem(s)\n", 0),
    (WAITING + fail(1), 0),
    (REAL + fail(1), 1),
    (WAITING + REAL + fail(2), 1),
    (REAL + WAITING + fail(2), 1),
    (fail(1), 1),                                    # cut by `tail -1`: unknown counts
    (REAL + fail(1) + WAITING + fail(1), 1),
    (REAL + fail(1) + REAL + fail(1), 2),
    ("  a file listing\n" + WAITING + fail(1), 0),
    ("print('PLAN LINT: FAIL  2 file(s), 1 problem(s)')\n", 0),
    ("", 0),
])
def test_lint_failures(output, failures):
    assert outcomes(call("a", "Bash", command=LINT), result("a", output)).lint_failures == failures


def test_a_verdict_in_any_other_call_is_not_a_lint_run():
    assert outcomes(call("a", "Bash", command="cat log.txt"), result("a", REAL + fail(1)),
                    call("b", "Read", file_path="plan_lint.log"),
                    result("b", REAL + fail(1))).lint_failures == 0


@pytest.mark.parametrize("text, agent, expected", [
    ("STATUS: DONE", "plan-writer", (0, 0)),
    ("STATUS: BLOCKED: which table?", "plan-writer", (1, 0)),
    ("**STATUS: BLOCKED: which table?**", "task-implementer", (1, 0)),
    ("VERDICT: BLOCKED: no diff", "task-reviewer", (1, 0)),
    ("STATUS: DONE\nNOTES: V900-1 was BLOCKED: earlier", "task-implementer", (0, 0)),
    ("VERDICT: FINDINGS\nD1 done", "task-reviewer", (0, 1)),
    ("VERDICT: FINDINGS (minor only)", "task-reviewer", (0, 1)),
    ("**VERDICT: FINDINGS**", "task-reviewer", (0, 1)),
    ("VERDICT: FINDINGS-FREE", "task-reviewer", (0, 0)),
    ("VERDICT: CLEAN", "task-reviewer", (0, 0)),
    ("VERDICT: FINDINGS", "expert-reviewer", (0, 0)),
])
def test_the_final_report_decides_blocked_and_findings(text, agent, expected):
    found = outcomes(report(text), agent=agent)
    assert (found.blocked, found.findings) == expected


def test_a_report_in_plain_text_counts_and_an_empty_run_is_zero():
    text = assistant("m1", {"type": "text", "text": "VERDICT: FINDINGS\n"})
    assert outcomes(text, agent="task-reviewer").findings == 1
    assert outcomes() == (0, 0, 0)


def test_read_run_fills_outcomes(tmp_path):
    path = tmp_path / "agent-x.jsonl"
    path.write_text("\n".join([call("a", "Bash", command=LINT), result("a", REAL + fail(1)),
                               report("STATUS: BLOCKED: why")]), encoding="utf-8")
    run = shared_lookups.read_run(shared_lookups.agent_cost.RunFile(path, "plan-writer"))
    assert run.outcomes == (1, 1, 0)


def run(task, findings, plan="p1"):
    return shared_lookups.Run("r", "task-reviewer", "-", plan, task, "", (), 0, frozenset(), 0,
                              shared_lookups.Outcomes(findings=findings))


def test_a_task_counts_once_however_many_rounds():
    runs = [run("V1-1", 1), run("V1-1", 1), run("V1-1", 0), run("V1-2", 0), run("", 1),
            run("V2-1", 1, plan="p2")]
    assert shared_lookups.fix_round_tasks(runs) == {"p1": {"V1-1"}, "p2": {"V2-1"}}
    assert shared_lookups.fix_round_tasks([]) == {}
