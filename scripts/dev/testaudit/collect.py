"""Per-suite collection (v268 spec section 1, collect).

Runs one suite under pytest-cov with per-test contexts. pytest-cov gives each
xdist worker its own data file and combines them into COVERAGE_FILE. A finished
suite writes <suite>.done.json and a restart skips it (long-run checkpoint
rule); the first coverage and test list of each suite are copied once into
baseline/ and never overwritten (until a `.frozen` marker there stops seeding). Dispatched one suite at a time through the
test-runner agent; DB suites after /replicate-prod-db.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from importlib import metadata
from pathlib import Path

from testaudit import AUDIT_DIR, BASELINE_DIR, REPO
from testaudit.shapes import records_for_suite

import suites  # scripts/dev, put on sys.path by the testaudit package

PERF_DESELECT = ("tests/analytics/test_analytics_perf.py",)
WORKERS = "4"
COV_SOURCES = ("swingbot", "scripts")
# CI has no test database: without TEST_DATABASE_URL, scripts/dev/swing_db.py
# reads .env here, so CI mode points it at a closed port and the DB tests skip.
CI_DB_URL = "postgresql+psycopg://ci:ci@127.0.0.1:9/swingbot_test"
TOOLS = ("pytest", "pytest-cov", "coverage", "pytest-xdist")
FROZEN_MARKER = ".frozen"
_DROP_PREFIXES = ("COV_CORE_", "PYTEST_XDIST_")
_DROP_KEYS = ("PYTEST_ADDOPTS", "COVERAGE_FILE", "COVERAGE_PROCESS_START")


@dataclass
class RunResult:
    rc: int
    passed: int
    skipped: int
    failed: int
    seconds: float


def suite_file(suite: str, suffix: str) -> Path:
    return AUDIT_DIR / f"{suite}{suffix}"


def _base_command(junit: Path, coverage: bool) -> list[str]:
    cmd = [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-q",
           "--tb=short", "-n", WORKERS, "--dist", "worksteal", f"--junitxml={junit}"]
    if coverage:
        cmd += [*(f"--cov={src}" for src in COV_SOURCES), "--cov-branch", "--cov-context=test",
                "--cov-report="]
    for path in PERF_DESELECT:
        cmd += ["--deselect", path]
    return cmd


def collect_command(suite: str, junit: Path, *, coverage: bool = True) -> list[str]:
    return _base_command(junit, coverage) + suites.paths_for(suite)


def collect_env(cov_file: Path | None, *, ci: bool = False,
                base: dict[str, str] | None = None) -> dict[str, str]:
    source = os.environ if base is None else base
    env = {k: v for k, v in source.items() if not k.startswith(_DROP_PREFIXES) and k not in _DROP_KEYS}
    env["PYTHONHASHSEED"] = "0"
    if cov_file is not None:
        env["COVERAGE_FILE"] = str(cov_file)
    if ci:
        env["TEST_DATABASE_URL"] = CI_DB_URL
        env.pop("DATABASE_URL", None)
    return env


def _totals(junit: Path) -> dict[str, int]:
    root = ET.parse(junit).getroot()
    nodes = [root] if root.tag == "testsuite" else root.findall("testsuite")
    return {key: sum(int(n.get(key, 0)) for n in nodes) for key in ("tests", "failures", "errors", "skipped")}


def skipped_count(junit: Path) -> int:
    return _totals(junit)["skipped"]


def run_suite(suite: str, cov_file: Path | None, junit: Path, *, ci: bool = False) -> RunResult:
    """One pytest run; output to <junit>.log, counts from the JUnit XML."""
    junit.parent.mkdir(parents=True, exist_ok=True)
    for stale in (junit, cov_file):
        if stale is not None and stale.exists():
            stale.unlink()
    start = time.monotonic()
    with junit.with_suffix(".log").open("w", encoding="utf-8") as log:
        rc = subprocess.run(collect_command(suite, junit, coverage=cov_file is not None), cwd=REPO,
                            env=collect_env(cov_file, ci=ci), stdout=log, stderr=subprocess.STDOUT).returncode
    seconds = round(time.monotonic() - start, 1)
    if not junit.is_file():
        return RunResult(rc, 0, 0, 0, seconds)
    t = _totals(junit)
    failed = t["failures"] + t["errors"]
    return RunResult(rc, t["tests"] - failed - t["skipped"], t["skipped"], failed, seconds)


def load_test_ids(path: Path) -> list[str]:
    return json.loads(path.read_text(encoding="utf-8"))["tests"]


def _write_test_ids(suite: str, path: Path) -> None:
    ids = sorted({rec.nodeid for rec in records_for_suite(suite, REPO)})
    path.write_text(json.dumps({"suite": suite, "tests": ids}, indent=1) + "\n", encoding="utf-8")


def _seed_baseline(suite: str) -> None:
    """Copy a suite's first collection into baseline/, until baseline/ carries FROZEN_MARKER.

    The marker is written by hand once Phase 0 is complete: a suite split out of another later has no
    Phase 0 coverage of its own, and seeding it from a post-merge run would mix line numbering into
    the comparison (the unsplit parent baseline already holds its lines).
    """
    BASELINE_DIR.mkdir(parents=True, exist_ok=True)
    if (BASELINE_DIR / FROZEN_MARKER).exists():
        return
    for suffix in (".coverage", ".tests.json"):
        target = BASELINE_DIR / f"{suite}{suffix}"
        if not target.exists():
            shutil.copy2(suite_file(suite, suffix), target)


def collect_suite(suite: str, *, force: bool = False) -> RunResult:
    done = suite_file(suite, ".done.json")
    if done.is_file() and not force:
        return RunResult(**json.loads(done.read_text(encoding="utf-8"))["result"])
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    cov = suite_file(suite, ".coverage")
    result = run_suite(suite, cov, suite_file(suite, ".junit.xml"))
    if result.rc != 0 or not cov.is_file():
        return result
    _write_test_ids(suite, suite_file(suite, ".tests.json"))
    _seed_baseline(suite)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    done.write_text(json.dumps({"suite": suite, "finished": stamp, "result": asdict(result)}, indent=1) + "\n",
                    encoding="utf-8")
    return result


def _checked(result: RunResult, what: str) -> RunResult:
    if result.rc != 0:
        raise RuntimeError(f"{what} run failed (rc {result.rc}); see its .junit.log under {AUDIT_DIR}")
    return result


def record_skips(suite: str) -> dict[str, int]:
    """Skipped counts locally (the collect run's JUnit when present) and in the CI env."""
    local_junit = suite_file(suite, ".junit.xml")
    if local_junit.is_file():
        local = skipped_count(local_junit)
    else:
        local = _checked(run_suite(suite, None, local_junit), "local").skipped
    ci = _checked(run_suite(suite, None, suite_file(suite, ".ci.junit.xml"), ci=True), "CI-env").skipped
    counts = {"local": local, "ci": ci}
    suite_file(suite, ".skips.json").write_text(json.dumps(counts) + "\n", encoding="utf-8")
    return counts


def tool_versions() -> dict[str, str]:
    found = {"python": sys.version.split()[0]}
    for name in TOOLS:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            found[name] = "missing"
    cmd = ["python", *_base_command(Path(".test-audit/<suite>.junit.xml"), True)[1:], "<suite paths>"]
    found["command"] = "PYTHONHASHSEED=0 COVERAGE_FILE=.test-audit/<suite>.coverage " + " ".join(cmd)
    return found


def write_versions() -> Path:
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    path = AUDIT_DIR / "versions.json"
    path.write_text(json.dumps(tool_versions(), indent=1) + "\n", encoding="utf-8")
    return path
