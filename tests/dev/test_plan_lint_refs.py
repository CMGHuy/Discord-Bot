"""plan_lint checks `## Context refs` for plans numbered above 258 (V258-11)."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "dev" / "plan_lint.py"
USAGE = "python scripts/dev/plan_lint.py [--resolve-refs] docs/superpowers/plans/<any file of the plan>"

HEAD = ("# Demo\n\n**Bump:** none\n**Edge:** none (integrity)\n**Spec:** [spec](../specs/demo-design.md)\n\n"
        "## Parallelisation\n\nSerial.\n\n## Task ledger\n\n| Id | Title |\n|---|---|\n| V900-1 | a |\n| V900-2 | b |\n\n")
TASKS = "".join(f"### Task V900-{n}: t\n\n**Model:** sonnet — mechanical\n\n" for n in (1, 2))
GOOD = ("V900-1 | part: 0 | code: pkg/x.py::f, +pkg/new.py | spec: Data flow | needs: -",
        "V900-2 | part: 0 | code: pkg/new.py::g | spec: - | needs: V900-1")


def _refs(*rows: str) -> str:
    return "## Context refs\n\n```text\n" + "\n".join(rows) + "\n```\n\n"


@pytest.fixture
def repo(tmp_path):
    """A checkout with one Python file, one spec and an empty plans folder."""
    for rel, text in {"pkg/x.py": "def f():\n    pass\n",
                      "docs/superpowers/specs/demo-design.md": "# Spec\n\n## Data flow\n"}.items():
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    (tmp_path / "docs/superpowers/plans").mkdir()
    subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], capture_output=True, check=True)
    return tmp_path


def _plan(repo: Path, text: str, number: str = "259") -> Path:
    plan = repo / "docs/superpowers/plans" / f"2026-12-01-v{number}-demo.md"
    plan.write_text(text, encoding="utf-8")
    return plan


def _run(*args: object, script: Path = SCRIPT) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-X", "utf8", str(script), *map(str, args)],
                          capture_output=True, encoding="utf-8", cwd=ROOT, timeout=60)
    return done.returncode, done.stdout


@pytest.mark.parametrize("flags", [(), ("--resolve-refs",)])
def test_a_good_block_passes_with_and_without_resolution(repo, flags):
    code, out = _run(*flags, _plan(repo, HEAD + _refs(*GOOD) + TASKS))
    assert code == 0, out
    assert "PLAN LINT: PASS  1 file(s), 0 problem(s)" in out


@pytest.mark.parametrize("number", ["145", "196", "257", "258"])
def test_plan_258_and_older_need_no_refs(repo, number):
    code, out = _run("--resolve-refs", _plan(repo, HEAD + TASKS, number))
    assert code == 0, out


def test_a_plan_above_258_needs_the_section(repo):
    code, out = _run(_plan(repo, HEAD + TASKS))
    assert code == 1
    assert "context refs: no `## Context refs` section" in out and "1 problem(s)" in out


@pytest.mark.parametrize(("rows", "problem"), [
    (GOOD[:1], "context refs: no row for V900-2"),
    ((*GOOD, "V900-3 | part: 0 | code: - | spec: - | needs: -"), "context refs: row V900-3 is not in the ledger"),
    ((GOOD[0], GOOD[1].replace("V900-1", "V900-7")), "context refs: V900-2 needs unknown task V900-7"),
    ((*GOOD, GOOD[0]), "context refs: duplicate row for V900-1"),
    ((*GOOD, "V900-1 | junk"), "context refs: expected an id and 4 fields: V900-1 | junk"),
])
def test_grammar_is_always_checked(repo, rows, problem):
    code, out = _run(_plan(repo, HEAD + _refs(*rows) + TASKS))
    assert code == 1
    assert f"  {problem}" in out and "1 problem(s)" in out


def test_a_split_b_task_needs_no_row(repo):
    head = HEAD.replace("| V900-2 | b |\n", "| V900-1b | a2 |\n| V900-2 | b |\n")
    tasks = TASKS + "### Task V900-1b: t\n\n**Model:** sonnet — mechanical\n"
    code, out = _run(_plan(repo, head + _refs(*GOOD) + tasks))
    assert code == 0, out


@pytest.mark.parametrize(("old", "new", "needle"), [
    ("pkg/x.py::f", "pkg/gone.py", "V900-1: pkg/gone.py: no such file in the checkout"),
    ("pkg/x.py::f", "pkg/x.py::h", "V900-1: pkg/x.py::h: no such symbol"),
    ("spec: Data flow", "spec: Data flows", "V900-1: spec has no heading `Data flows`"),
])
def test_resolution_is_checked_only_when_asked(repo, old, new, needle):
    plan = _plan(repo, HEAD + _refs(*(row.replace(old, new) for row in GOOD)) + TASKS)
    assert _run(plan)[0] == 0
    code, out = _run("--resolve-refs", plan)
    assert code == 1
    assert needle in out and "1 problem(s)" in out


def test_the_flag_may_stand_after_the_file(repo):
    plan = _plan(repo, HEAD + _refs(GOOD[0].replace("pkg/x.py::f", "pkg/gone.py"), GOOD[1]) + TASKS)
    assert _run(plan, "--resolve-refs")[0] == 1


def test_resolution_reads_the_index_and_spec_of_a_split_plan(repo):
    plans = repo / "docs/superpowers/plans"
    (plans / "2026-12-01-v259-demo_0-index.md").write_text(HEAD + _refs(*GOOD), encoding="utf-8")
    part = plans / "2026-12-01-v259-demo_1-a.md"
    part.write_text(TASKS, encoding="utf-8")
    code, out = _run("--resolve-refs", part)
    assert code == 0, out


def test_an_unreadable_spec_is_one_problem_and_paths_are_still_checked(repo):
    rows = (GOOD[0].replace("pkg/x.py::f", "pkg/gone.py"), GOOD[1])
    text = (HEAD + _refs(*rows) + TASKS).replace("demo-design.md", "nope.md")
    code, out = _run("--resolve-refs", _plan(repo, text))
    assert code == 1
    assert "context refs: the spec named in **Spec:** cannot be read" in out
    assert "pkg/gone.py: no such file" in out and "2 problem(s)" in out


def test_resolution_outside_a_checkout_is_a_problem_not_a_crash(tmp_path):
    plan = tmp_path / "2026-12-01-v259-demo.md"
    plan.write_text(HEAD + _refs(*GOOD) + TASKS, encoding="utf-8")
    code, out = _run("--resolve-refs", plan)
    assert code == 1
    assert "context refs: not a git checkout" in out


@pytest.mark.parametrize("module", [None, "raise RuntimeError('boom')\n", "def broken(:\n"])
def test_a_failed_import_leaves_every_other_check_running(repo, tmp_path, module):
    alone = tmp_path / "alone"
    alone.mkdir()
    script = alone / "plan_lint.py"
    shutil.copy(SCRIPT, script)
    if module is not None:
        (alone / "context_refs.py").write_text(module, encoding="utf-8")
    text = (HEAD + _refs(*GOOD) + TASKS).replace("**Edge:** none (integrity)", "**Edge:** vibes")
    code, out = _run(_plan(repo, text), script=script)
    assert code == 1
    assert "context refs: not checked, cannot import context_refs" in out
    assert "Edge 'vibes'" in out and "2 problem(s)" in out


_STUB = ("import re\nSPEC_LINK_RE = re.compile(r'\\]\\(([^)]+)')\n"
         "def parse_refs(text):\n    return [], []\n"
         "def check_grammar(head, ids):\n    {grammar}\n"
         "def check_resolution(rows, root, spec):\n    {resolution}\n")
_OK = "return ['context refs: kept']"
_BOOM = "raise RuntimeError('boom')"


@pytest.mark.parametrize(("grammar", "resolution", "kept", "count"), [
    (_BOOM, _OK, "context refs: kept", 3),
    (_OK, _BOOM, "context refs: kept", 3),
    (_BOOM, _BOOM, "", 3),
])
def test_a_check_that_raises_is_one_problem_line(repo, tmp_path, grammar, resolution, kept, count):
    alone = tmp_path / "alone"
    alone.mkdir()
    script = alone / "plan_lint.py"
    shutil.copy(SCRIPT, script)
    (alone / "context_refs.py").write_text(
        _STUB.format(grammar=grammar, resolution=resolution), encoding="utf-8")
    text = (HEAD + _refs(*GOOD) + TASKS).replace("**Edge:** none (integrity)", "**Edge:** vibes")
    code, out = _run("--resolve-refs", _plan(repo, text), script=script)
    assert code == 1
    assert "context refs: check failed: RuntimeError: boom" in out
    assert "Edge 'vibes'" in out and kept in out and f"{count} problem(s)" in out


@pytest.mark.parametrize("args", [(), ("--resolve-refs",), ("nope.md",), ("a.md", "b.md")])
def test_usage_names_the_flag(args):
    code, out = _run(*args)
    assert code == 2 and out.strip() == USAGE
