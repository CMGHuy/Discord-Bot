"""v268 audit: suite collection with checkpoint, skips and tool versions (spec section 1, collect)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import suites  # noqa: E402
import test_audit  # noqa: E402
from testaudit import collect, shapes  # noqa: E402

JUNIT = ('<?xml version="1.0"?><testsuites><testsuite name="pytest" tests="9" failures="1" '
         'errors="1" skipped="3"/></testsuites>')


@pytest.fixture
def audit_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "AUDIT_DIR", tmp_path / "audit")
    monkeypatch.setattr(collect, "BASELINE_DIR", tmp_path / "audit" / "baseline")
    monkeypatch.setattr(collect, "records_for_suite", lambda suite, repo=REPO: [
        shapes.TestRecord(f"tests/x/test_{suite}.py::test_a", "tests/x", "test_a", None, 1, "s",
                          frozenset(), frozenset(), frozenset(), frozenset())])
    return tmp_path / "audit"


@pytest.fixture
def fake_runs(monkeypatch):
    calls = []

    def fake(suite, cov_file, junit, *, ci=False):
        calls.append((suite, cov_file, ci))
        if cov_file is not None:
            cov_file.write_bytes(f"run{len(calls)}".encode())
        return collect.RunResult(0, 5, 2 + ci, 0, 1.5)
    monkeypatch.setattr(collect, "run_suite", fake)
    return calls


def test_collect_command_is_the_pinned_coverage_run():
    cmd = collect.collect_command("config", Path("j.xml"))
    for flag in ("--cov=swingbot", "--cov=scripts", "--cov-branch", "--cov-context=test",
                 "--cov-report=", "--dist", "worksteal", "no:cacheprovider", "addopts=", "--junitxml=j.xml"):
        assert flag in cmd
    assert cmd[cmd.index("-n") + 1] == "4"
    assert cmd[cmd.index("--deselect") + 1] == "tests/analytics/test_analytics_perf.py"
    assert cmd[-len(suites.paths_for("config")):] == suites.paths_for("config")
    assert not [a for a in collect.collect_command("config", Path("j.xml"), coverage=False) if "--cov" in a]


def test_collect_env_pins_the_seed_and_ci_mode_makes_the_db_unreachable():
    base = {"TEST_DATABASE_URL": "postgresql://local", "DATABASE_URL": "x", "COV_CORE_SOURCE": "s",
            "PYTEST_XDIST_WORKER": "gw0", "PYTEST_ADDOPTS": "-x", "PATH": "p"}
    local = collect.collect_env(Path("a.coverage"), base=base)
    assert local == {"TEST_DATABASE_URL": "postgresql://local", "DATABASE_URL": "x", "PATH": "p",
                     "PYTHONHASHSEED": "0", "COVERAGE_FILE": "a.coverage"}
    ci = collect.collect_env(None, ci=True, base=base)
    assert ci["TEST_DATABASE_URL"] == collect.CI_DB_URL and ":9/" in collect.CI_DB_URL
    assert "DATABASE_URL" not in ci and "COVERAGE_FILE" not in ci
    assert base["TEST_DATABASE_URL"] == "postgresql://local"  # caller's mapping untouched


@pytest.mark.parametrize("xml", [JUNIT, JUNIT.replace("<testsuites>", "").replace("</testsuites>", "")],
                         ids=["testsuites-root", "testsuite-root"])
def test_skipped_count_reads_junit(tmp_path, xml):
    (tmp_path / "j.xml").write_text(xml)
    assert collect.skipped_count(tmp_path / "j.xml") == 3


def test_collect_suite_checkpoints_and_never_overwrites_the_baseline(audit_dir, fake_runs):
    first = collect.collect_suite("config")
    assert first.rc == 0 and len(fake_runs) == 1
    assert json.loads((audit_dir / "config.tests.json").read_text()) == {
        "suite": "config", "tests": ["tests/x/test_config.py::test_a"]}
    assert collect.load_test_ids(audit_dir / "config.tests.json") == ["tests/x/test_config.py::test_a"]
    assert (audit_dir / "baseline" / "config.coverage").read_bytes() == b"run1"
    assert collect.collect_suite("config") == first and len(fake_runs) == 1  # checkpoint
    collect.collect_suite("config", force=True)
    assert (audit_dir / "config.coverage").read_bytes() == b"run2"
    assert (audit_dir / "baseline" / "config.coverage").read_bytes() == b"run1"


def test_a_frozen_baseline_is_not_seeded_with_a_suite_split_out_later(audit_dir, fake_runs):
    collect.collect_suite("config")
    (audit_dir / "baseline" / collect.FROZEN_MARKER).write_text("phase 0 complete\n", encoding="utf-8")
    collect.collect_suite("scout")
    assert not (audit_dir / "baseline" / "scout.coverage").exists()
    assert not (audit_dir / "baseline" / "scout.tests.json").exists()
    assert (audit_dir / "scout.coverage").is_file()  # the working collection is still written
    assert (audit_dir / "baseline" / "config.coverage").read_bytes() == b"run1"


def test_a_failing_suite_leaves_no_checkpoint(audit_dir, monkeypatch):
    monkeypatch.setattr(collect, "run_suite", lambda *a, **k: collect.RunResult(1, 3, 0, 1, 2.0))
    assert collect.collect_suite("config").rc == 1
    assert not (audit_dir / "config.done.json").exists()
    assert not (audit_dir / "baseline").exists()


def test_record_skips_reuses_the_local_junit_and_runs_the_ci_env(audit_dir, fake_runs):
    audit_dir.mkdir(parents=True)
    (audit_dir / "config.junit.xml").write_text(JUNIT)
    assert collect.record_skips("config") == {"local": 3, "ci": 3}
    assert fake_runs == [("config", None, True)]
    assert json.loads((audit_dir / "config.skips.json").read_text()) == {"local": 3, "ci": 3}


def test_tool_versions_name_the_tools_and_the_command():
    found = collect.tool_versions()
    assert {"python", "pytest", "pytest-cov", "coverage", "pytest-xdist", "command"} <= set(found)
    assert "PYTHONHASHSEED=0" in found["command"] and "--cov-context=test" in found["command"]


def test_cli_registers_collect_and_skips_and_refuses_an_unknown_suite(capsys):
    args = test_audit.build_parser().parse_args(["collect", "--all", "--force"])
    assert args.all and args.force and args.suites == []
    assert test_audit.build_parser().parse_args(["skips", "config"]).suites == ["config"]
    assert test_audit.main(["collect", "no-such-suite"]) == 2
    assert "unknown suite(s): no-such-suite" in capsys.readouterr().out
