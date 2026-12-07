"""Gate runner (v268 spec section 3 step 1; section 1, gate).

Re-runs one suite after a batch, with coverage locally and without coverage in
the CI-equivalent env (collect.collect_env(ci=True): the test database is
unreachable, as in CI), then hands both to gate.evaluate. Lines the batch's
vanished tests covered may still be covered by another suite: every other
suite's stored .test-audit/<other>.coverage joins the union. --promote turns a
passing after-run into the suite's new working state; baseline/ is never
written here.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Iterable

from testaudit import collect, footprint, gate
from testaudit.gate import GateResult
from testaudit.shapes import records_for_suite

import suites  # scripts/dev, put on sys.path by the testaudit package

SKIPS_MISSING = ("no {name}.skips.json under .test-audit/: run `python scripts/dev/test_audit.py skips {name}` "
                 "on the pre-batch tree first")


def read_exempt(path: Path | None) -> list[str]:
    return [] if path is None else gate.parse_exempt(path.read_text(encoding="utf-8"))


def _failed(message: str) -> GateResult:
    return GateResult(False, footprint.EMPTY, [message])


def _other_coverage(suite: str) -> list[Path]:
    files = (collect.suite_file(name, ".coverage") for name in suites.names() if name != suite)
    return [path for path in files if path.is_file()]


def _load_skips(suite: str) -> dict[str, int] | None:
    path = collect.suite_file(suite, ".skips.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def _rerun(suite: str) -> tuple[collect.RunResult, collect.RunResult]:
    local = collect.run_suite(suite, collect.suite_file(suite, ".after.coverage"),
                              collect.suite_file(suite, ".after.junit.xml"))
    ci = collect.run_suite(suite, None, collect.suite_file(suite, ".after.ci.junit.xml"), ci=True)
    return local, ci


def _red_run(suite: str, local: collect.RunResult, ci: collect.RunResult) -> str | None:
    for label, log, run in (("local", ".after.junit.log", local), ("CI-env", ".after.ci.junit.log", ci)):
        if run.rc != 0:
            return f"{label} re-run of {suite} failed (rc {run.rc}); see {collect.suite_file(suite, log)}"
    return None


def _promote(suite: str, after_tests: list[str], skips_after: dict[str, int]) -> None:
    shutil.copy2(collect.suite_file(suite, ".after.coverage"), collect.suite_file(suite, ".coverage"))
    shutil.copy2(collect.suite_file(suite, ".after.junit.xml"), collect.suite_file(suite, ".junit.xml"))
    collect.suite_file(suite, ".tests.json").write_text(
        json.dumps({"suite": suite, "tests": after_tests}, indent=1) + "\n", encoding="utf-8")
    collect.suite_file(suite, ".skips.json").write_text(json.dumps(skips_after) + "\n", encoding="utf-8")


def _before_footprints(before: Path, before_tests: list[str]) -> dict[str, footprint.Footprint]:
    """Footprints of exactly the before test list: gate.evaluate derives survivors from them."""
    wanted = set(before_tests)
    return {key: fp for key, fp in footprint.load_footprints(before).items() if key in wanted}


def run_gate(suite: str, before: Path, *, exempt: Iterable[str] = (), promote: bool = False) -> GateResult:
    tests_file = before.with_name(f"{suite}.tests.json")
    if not before.is_file() or not tests_file.is_file():
        return _failed(f"missing {before} or {tests_file}: run `python scripts/dev/test_audit.py collect {suite}` first")
    skips_before = _load_skips(suite)
    if skips_before is None:
        return _failed(SKIPS_MISSING.format(name=suite))
    local, ci = _rerun(suite)
    red = _red_run(suite, local, ci)
    if red:
        return _failed(red)
    before_tests = collect.load_test_ids(tests_file)
    after_tests = sorted({rec.nodeid for rec in records_for_suite(suite)})
    still = footprint.suite_union(collect.suite_file(suite, ".after.coverage"))
    still = still.union(footprint.union_of(_other_coverage(suite)))
    skips_after = {"local": local.skipped, "ci": ci.skipped}
    result = gate.evaluate(_before_footprints(before, before_tests), before_tests, after_tests,
                           still, skips_before, skips_after, exempt)
    if result.ok and promote:
        _promote(suite, after_tests, skips_after)
        result.messages.append(f"promoted the after-run to {collect.suite_file(suite, '.coverage')}")
    return result


def _suite_files(directory: Path) -> list[Path]:
    return sorted(p for p in directory.glob("*.coverage") if not p.name.endswith(".after.coverage"))


def coverage_diff(before_dir: Path, after_dir: Path) -> dict[str, tuple[int, int]]:
    """Per module, lines/arcs the before side covered that the after side does not."""
    before = _suite_files(before_dir)
    if not before:
        raise FileNotFoundError(f"no *.coverage under {before_dir}")
    return gate.coverage_drop(footprint.union_of(before), footprint.union_of(_suite_files(after_dir)))
