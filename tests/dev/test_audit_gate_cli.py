"""v268 audit: the gate runner, promotion and the gate / coverage-diff CLI (spec section 3 step 1)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import coverage
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import test_audit  # noqa: E402
from testaudit import collect, footprint, gate_run, shapes  # noqa: E402

SRC = str(REPO / "swingbot" / "_v268_gate_fixture.py")  # never created: only its path is recorded
REL = "swingbot/_v268_gate_fixture.py"
OLD = "tests/x/test_c.py::test_old"
KEEP = "tests/x/test_c.py::test_keep"
FULL = {(-1, 1), (1, 2), (2, 3)}
SHORT = {(-1, 1), (1, 2)}


def write_cov(path: Path, contexts: dict[str, set]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # CoverageData would open an existing file and add to it
    data = coverage.CoverageData(basename=str(path))
    for context, arcs in contexts.items():
        data.set_context(context)
        data.add_arcs({SRC: set(arcs)})
    data.write()
    return path


def _record(nodeid: str) -> shapes.TestRecord:
    return shapes.TestRecord(nodeid, "tests/x/test_c.py", nodeid.rpartition("::")[2], None, 1, "s",
                             frozenset(), frozenset(), frozenset(), frozenset())


@pytest.fixture
def audit(tmp_path, monkeypatch):
    """Pre-batch state of suite `config`: test_old covers line 3, test_keep does not."""
    root = tmp_path / "audit"
    monkeypatch.setattr(collect, "AUDIT_DIR", root)
    write_cov(root / "config.coverage", {f"{OLD}|run": FULL, f"{KEEP}|run": SHORT})
    (root / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [KEEP, OLD]}))
    (root / "config.skips.json").write_text(json.dumps({"local": 1, "ci": 4}))
    (root / "config.junit.xml").write_text("old junit")
    (root / "baseline").mkdir()
    (root / "baseline" / "config.coverage").write_bytes(b"baseline")
    monkeypatch.setattr(gate_run, "records_for_suite", lambda suite, repo=None: [_record(KEEP)])
    return root


def fake_runs(monkeypatch, after_arcs, skipped=(1, 4), rc=(0, 0)) -> list:
    """collect.run_suite stand-in: the after-run where only test_keep is left."""
    calls = []

    def fake(suite, cov_file, junit, *, ci=False):
        calls.append((suite, ci))
        junit.write_text("new junit")
        if cov_file is not None:
            write_cov(cov_file, {f"{KEEP}|run": after_arcs})
        return collect.RunResult(rc[ci], 5, skipped[ci], 0, 1.0)
    monkeypatch.setattr(collect, "run_suite", fake)
    return calls


def test_gate_passes_and_promote_replaces_the_working_files_never_the_baseline(audit, monkeypatch):
    calls = fake_runs(monkeypatch, FULL)
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert result.ok, result.messages
    assert calls == [("config", False), ("config", True)]
    assert (audit / "config.coverage").read_bytes() == (audit / "config.after.coverage").read_bytes()
    assert collect.load_test_ids(audit / "config.tests.json") == [KEEP]
    assert json.loads((audit / "config.skips.json").read_text()) == {"local": 1, "ci": 4}
    assert (audit / "config.junit.xml").read_text() == "new junit"
    assert (audit / "baseline" / "config.coverage").read_bytes() == b"baseline"


def test_gate_fails_on_a_lost_line_and_promotes_nothing(audit, monkeypatch):
    fake_runs(monkeypatch, SHORT)
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert not result.ok
    assert f"LOST {REL}: 1 line(s), 1 arc(s); lines 3" in result.messages
    assert collect.load_test_ids(audit / "config.tests.json") == [KEEP, OLD]
    assert (audit / "config.junit.xml").read_text() == "old junit"


def test_another_suites_stored_coverage_keeps_the_line_covered(audit, monkeypatch):
    fake_runs(monkeypatch, SHORT)
    write_cov(audit / "infra.coverage", {"tests/y/test_i.py::test_i|run": {(2, 3)}})
    assert gate_run.run_gate("config", audit / "config.coverage").ok


def test_exempted_dead_code_lines_do_not_fail_the_gate(audit, monkeypatch, tmp_path):
    fake_runs(monkeypatch, SHORT)
    exempt_file = tmp_path / "exempt.txt"
    exempt_file.write_text(f"# dead branch of a retired witness\n{REL}:3\n")
    assert gate_run.read_exempt(exempt_file) == [f"{REL}:3"] and gate_run.read_exempt(None) == []
    assert gate_run.run_gate("config", audit / "config.coverage", exempt=gate_run.read_exempt(exempt_file)).ok


def test_a_rise_in_the_ci_env_skip_count_fails(audit, monkeypatch):
    fake_runs(monkeypatch, FULL, skipped=(1, 5))
    result = gate_run.run_gate("config", audit / "config.coverage")
    assert not result.ok and result.messages[-1] == "skipped tests rose in the ci env: 4 -> 5"


def test_without_a_skips_file_the_gate_fails_before_running(audit, monkeypatch):
    calls = fake_runs(monkeypatch, FULL)
    (audit / "config.skips.json").unlink()
    result = gate_run.run_gate("config", audit / "config.coverage")
    assert not result.ok and calls == []
    assert "test_audit.py skips config" in result.messages[0]


def test_a_red_rerun_fails_the_gate(audit, monkeypatch):
    fake_runs(monkeypatch, FULL, rc=(0, 1))
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert not result.ok and result.messages[0].startswith("CI-env re-run of config failed (rc 1)")
    assert (audit / "config.junit.xml").read_text() == "old junit"


def test_a_baseline_coverage_file_reads_its_own_test_list(audit, monkeypatch):
    fake_runs(monkeypatch, FULL)
    base = audit / "baseline"
    write_cov(base / "config.coverage", {f"{OLD}|run": FULL})
    (base / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [OLD]}))
    assert gate_run.run_gate("config", base / "config.coverage").ok


def test_coverage_diff_unions_each_side_and_ignores_after_files(tmp_path):
    before, after = tmp_path / "before", tmp_path / "after"
    write_cov(before / "config.coverage", {f"{OLD}|run": FULL})
    write_cov(before / "config.after.coverage", {f"{OLD}|run": {(7, 8)}})
    write_cov(after / "config.coverage", {f"{KEEP}|run": SHORT})
    assert gate_run.coverage_diff(before, after) == {REL: (1, 1)}
    assert gate_run.coverage_diff(before, before) == {}
    with pytest.raises(FileNotFoundError):
        gate_run.coverage_diff(tmp_path / "empty", after)


def test_cli_parses_gate_and_coverage_diff():
    args = test_audit.build_parser().parse_args(
        ["gate", "config", "--before", ".test-audit/config.coverage", "--exempt", "e.txt", "--promote"])
    assert (args.suite, args.before, args.exempt, args.promote) == (
        "config", Path(".test-audit/config.coverage"), Path("e.txt"), True)
    args = test_audit.build_parser().parse_args(["coverage-diff", "--before-dir", "a", "--after-dir", "b"])
    assert (args.before_dir, args.after_dir) == (Path("a"), Path("b"))


def test_cli_gate_exit_codes(audit, monkeypatch, capsys):
    assert test_audit.main(["gate", "no-such-suite", "--before", str(audit / "config.coverage")]) == 2
    assert test_audit.main(["gate", "config", "--before", str(audit / "absent.coverage")]) == 2
    fake_runs(monkeypatch, FULL)
    assert test_audit.main(["gate", "config", "--before", str(audit / "config.coverage")]) == 0
    assert capsys.readouterr().out.rstrip().endswith("GATE PASS")
    fake_runs(monkeypatch, SHORT)
    assert test_audit.main(["gate", "config", "--before", str(audit / "config.coverage")]) == 1
    assert "GATE FAIL" in capsys.readouterr().out


def test_cli_coverage_diff_exit_codes(tmp_path, capsys):
    write_cov(tmp_path / "b" / "config.coverage", {f"{OLD}|run": FULL})
    write_cov(tmp_path / "a" / "config.coverage", {f"{KEEP}|run": SHORT})
    argv = ["coverage-diff", "--before-dir", str(tmp_path / "b"), "--after-dir"]
    assert test_audit.main([*argv, str(tmp_path / "b")]) == 0
    assert test_audit.main([*argv, str(tmp_path / "a")]) == 1
    assert f"DROP {REL}: 1 line(s), 1 arc(s)" in capsys.readouterr().out
    assert test_audit.main(["coverage-diff", "--before-dir", str(tmp_path / "none"),
                            "--after-dir", str(tmp_path / "a")]) == 2


def test_a_survivor_cut_down_fails_the_gate_with_empty_lost_and_blocks_promote(audit, monkeypatch):
    write_cov(audit / "config.coverage", {f"{KEEP}|run": FULL})
    (audit / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [KEEP]}))
    fake_runs(monkeypatch, SHORT)
    before = (audit / "config.coverage").read_bytes()
    result = gate_run.run_gate("config", audit / "config.coverage", promote=True)
    assert not result.ok
    assert not result.lost.lines
    assert any(m.startswith("LOST (survivors)") for m in result.messages), result.messages
    assert (audit / "config.coverage").read_bytes() == before
    assert collect.load_test_ids(audit / "config.tests.json") == [KEEP]
    assert (audit / "config.junit.xml").read_text() == "old junit"


def test_a_footprint_outside_the_before_test_list_is_ignored(audit, monkeypatch):
    write_cov(audit / "config.coverage", {f"{OLD}|run": FULL, f"{KEEP}|run": SHORT})
    (audit / "config.tests.json").write_text(json.dumps({"suite": "config", "tests": [KEEP]}))
    fake_runs(monkeypatch, SHORT)
    result = gate_run.run_gate("config", audit / "config.coverage")
    assert result.ok, result.messages
    assert not any("LOST" in m for m in result.messages)
