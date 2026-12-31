"""v268 audit: protected tests and the keep list (spec section 1, "Protected tests").

A protected test is never a candidate in any bucket; a [keep] entry is a reviewed
candidate excluded from later reports. Both are decided here, in code."""
from __future__ import annotations

import configparser
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))

import testaudit  # noqa: E402
from testaudit import protect  # noqa: E402

NONE = frozenset()


def _keep(protected=None, keep=None, renamed=None):
    return protect.KeepList(protected or {}, keep or {}, renamed or {})


def test_package_paths_point_at_this_repo():
    assert testaudit.REPO == REPO
    assert testaudit.AUDIT_DIR == REPO / ".test-audit"
    assert testaudit.BASELINE_DIR == REPO / ".test-audit" / "baseline"
    assert testaudit.KEEP_FILE == REPO / "tests" / ".audit-keep.toml"
    assert str(REPO / "scripts" / "dev") in sys.path


@pytest.mark.parametrize("nodeid", [
    "tests/hooks/test_codex_mirror.py::test_x",
    "tests/dev/test_suites.py::test_y",
    "tests/backtesting/test_preregistration_ledger_file.py::test_every_record_points_at_a_file_in_the_repo",
], ids=["hooks", "dev", "closed-table-ledger-guard"])
def test_allowlisted_paths_are_protected(nodeid):
    assert protect.protection_reason(nodeid, NONE, _keep()).startswith("protected path ")


def test_the_invariant_marker_protects():
    reason = protect.protection_reason("tests/a/test_b.py::test_c", frozenset({"invariant", "slow"}), _keep())
    assert reason == "marker: invariant"


def test_protected_table_reason_wins_over_the_marker():
    keep = _keep(protected={"tests/a/test_b.py": "seed: pins the bootstrap draws"})
    reason = protect.protection_reason("tests/a/test_b.py::test_c", frozenset({"invariant"}), keep)
    assert reason == "protected: seed: pins the bootstrap draws"


@pytest.mark.parametrize("key, nodeid, hit", [
    ("tests/a/test_b.py::test_c", "tests/a/test_b.py::test_c", True),
    ("tests/a/test_b.py::test_c", "tests/a/test_b.py::test_c_more", False),
    ("tests/a/test_b.py::TestX", "tests/a/test_b.py::TestX::test_c", True),
    ("tests/a/test_b.py::TestX", "tests/a/test_b.py::TestXY::test_c", False),
    ("tests/a/test_b.py", "tests/a/test_b.py::TestX::test_c", True),
    ("tests/a/test_override_fidelity_", "tests/a/test_override_fidelity_arms.py::test_c", True),
    ("tests/a/", "tests/b/test_a.py::test_c", False),
], ids=["exact", "longer-name", "class", "longer-class", "file", "prefix", "other-dir"])
def test_key_matching(key, nodeid, hit):
    assert protect.key_matches(nodeid, key) is hit


def test_keep_entry_excludes_but_does_not_protect():
    keep = _keep(keep={"tests/a/test_b.py::test_c": "reviewed: asserts a distinct rounding edge"})
    assert protect.protection_reason("tests/a/test_b.py::test_c", NONE, keep) is None
    assert protect.exclusion_reason("tests/a/test_b.py::test_c", NONE, keep) == \
        "keep: reviewed: asserts a distinct rounding edge"


def test_exclusion_reason_reports_protection_first():
    keep = _keep(keep={"tests/dev/test_x.py::test_y": "reviewed"})
    assert protect.exclusion_reason("tests/dev/test_x.py::test_y", NONE, keep) == "protected path tests/dev/"


def test_an_ordinary_test_has_no_reason():
    assert protect.exclusion_reason("tests/a/test_b.py::test_c", frozenset({"slow"}), _keep()) is None


def test_load_keep_of_a_missing_file_is_empty(tmp_path):
    assert protect.load_keep(tmp_path / "absent.toml") == protect.KeepList()


def test_load_keep_reads_all_three_tables(tmp_path):
    path = tmp_path / "keep.toml"
    path.write_text(
        '[protected]\n"tests/a.py" = "parity: live and replay agree"\n'
        '[keep]\n"tests/b.py::test_x" = "reviewed: distinct edge"\n'
        '[renamed]\n"tests/c.py::test_old" = "tests/c.py::test_new"\n', encoding="utf-8")
    keep = protect.load_keep(path)
    assert keep.protected == {"tests/a.py": "parity: live and replay agree"}
    assert keep.keep == {"tests/b.py::test_x": "reviewed: distinct edge"}
    assert keep.renamed == {"tests/c.py::test_old": "tests/c.py::test_new"}


@pytest.mark.parametrize("body, message", [
    ('[keep]\n"tests/a.py" = ""\n', "needs a one-line reason"),
    ('[keep]\n"tests/a.py" = """two\nlines"""\n', "needs a one-line reason"),
    ('[keep]\n"tests/a.py" = 3\n', "needs a one-line reason"),
    ('[other]\n"tests/a.py" = "x"\n', "unknown table"),
    ('keep = "x"\n', "must be a table"),
], ids=["empty", "multi-line", "not-a-string", "unknown-table", "not-a-table"])
def test_load_keep_rejects_a_malformed_file(tmp_path, body, message):
    path = tmp_path / "keep.toml"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        protect.load_keep(path)


def test_the_repo_keep_file_parses():
    assert isinstance(protect.load_keep(), protect.KeepList)


def test_the_invariant_marker_is_registered():
    ini = configparser.ConfigParser(interpolation=None)  # the slow marker text has a literal %
    ini.read(REPO / "pytest.ini", encoding="utf-8")
    names = [line.split(":")[0].strip() for line in ini["pytest"]["markers"].splitlines() if line.strip()]
    assert "invariant" in names


def test_audit_state_is_gitignored():
    lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".test-audit/" in lines


def test_pytest_cov_is_a_test_dependency():
    lines = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("pytest-cov") for line in lines)


def test_every_frontend_keep_entry_names_a_test_that_exists():
    """v277: an entry for a renamed or removed spec silently excuses nothing."""
    lines = testaudit.KEEP_FILE.read_text(encoding="utf-8").splitlines()
    entries = [line.split('" = ')[0][1:].replace('\\"', '"').split("::", 1)
               for line in lines if line.startswith('"frontend/')]
    gone = []
    for path, title in entries:
        source = (REPO / path).read_text(encoding="utf-8").replace("\\'", "'")
        gone += [f"{path}: {part}" for part in title.split(" > ") if part.strip("`") not in source]
    assert entries and gone == []
