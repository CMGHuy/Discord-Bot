"""v260 B6: the CI guard that fails a suite whose DB tests silently skipped."""
import importlib.util
import pathlib
import sys

REPO = pathlib.Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "ci_skip_guard", REPO / "scripts" / "dev" / "ci_skip_guard.py")
guard = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(guard)

SECRET_URL = "postgresql+psycopg://user:hunter2@127.0.0.1:56789/swingbot_test"
DB_SKIP = f"test database unreachable at {SECRET_URL}: connection refused"


def _case(i: int, skip: str | None = None, in_text: bool = False) -> str:
    if skip is None:
        return f'<testcase classname="tests.t" name="test_{i}" time="0.01"/>'
    if in_text:
        return (f'<testcase classname="tests.t" name="test_{i}">'
                f'<skipped type="pytest.skip">{skip}</skipped></testcase>')
    return (f'<testcase classname="tests.t" name="test_{i}">'
            f'<skipped type="pytest.skip" message="{skip}"/></testcase>')


def _report(tmp_path, cases: list[str]) -> str:
    xml = ('<?xml version="1.0" encoding="utf-8"?><testsuites>'
           f'<testsuite name="pytest" tests="{len(cases)}">{"".join(cases)}</testsuite></testsuites>')
    path = tmp_path / "junit.xml"
    path.write_text(xml, encoding="utf-8")
    return str(path)


def test_constants_are_the_contract():
    assert guard.DB_SKIP_MARKER == "test database unreachable"
    assert guard.THRESHOLD == 0.05


def test_counts_database_skips_and_every_testcase(tmp_path):
    cases = ([_case(i) for i in range(17)]
             + [_case(17, DB_SKIP), _case(18, DB_SKIP, in_text=True), _case(19, "needs yaml")])
    assert guard.db_skip_counts(_report(tmp_path, cases)) == (2, 20)


def test_over_five_percent_database_skips_fails(tmp_path):
    cases = [_case(i) for i in range(18)] + [_case(18, DB_SKIP), _case(19, DB_SKIP)]  # 10 %
    assert guard.main([_report(tmp_path, cases), "--suite", "storage"]) == 1


def test_exactly_five_percent_passes(tmp_path):
    cases = [_case(i) for i in range(19)] + [_case(19, DB_SKIP)]  # 1 / 20 == 5 %
    assert guard.main([_report(tmp_path, cases)]) == 0


def test_non_database_skips_never_count(tmp_path):
    cases = [_case(i) for i in range(5)] + [_case(i, "optional dependency missing") for i in range(5, 20)]
    assert guard.db_skip_counts(_report(tmp_path, cases)) == (0, 20)
    assert guard.main([_report(tmp_path, cases)]) == 0


def test_an_empty_report_passes(tmp_path):
    assert guard.db_skip_counts(_report(tmp_path, [])) == (0, 0)
    assert guard.main([_report(tmp_path, [])]) == 0


def test_a_missing_report_is_an_error_not_a_pass(tmp_path):
    assert guard.main([str(tmp_path / "absent.xml")]) == 2


def test_output_is_counts_only_and_never_the_url(tmp_path, capsys):
    guard.main([_report(tmp_path, [_case(0, DB_SKIP), _case(1)]), "--suite", "storage"])
    out = capsys.readouterr()
    text = out.out + out.err
    assert "suite=storage" in text and "db_skips=1" in text and "total=2" in text
    assert "hunter2" not in text and "56789" not in text and "postgresql" not in text


def _testrun(monkeypatch):
    sys.path.insert(0, str(REPO / "scripts" / "dev"))
    import testrun

    seen: dict = {}

    def fake_run(pytest_args):
        seen["args"] = pytest_args
        return {}, [], 0.0, 0

    monkeypatch.setattr(testrun, "db_preflight", lambda: None)
    monkeypatch.setattr(testrun, "run", fake_run)
    monkeypatch.setattr(testrun, "report", lambda *a, **k: 0)
    return testrun, seen


def test_testrun_passes_junitxml_through_to_pytest(monkeypatch):
    testrun, seen = _testrun(monkeypatch)
    args = testrun.build_parser().parse_args(["file", "tests/dev/x.py", "--junitxml", "out.xml"])
    assert testrun.run_pytest_profile(args) == 0
    assert seen["args"][-1] == "--junitxml=out.xml"


def test_testrun_without_junitxml_adds_nothing(monkeypatch):
    testrun, seen = _testrun(monkeypatch)
    testrun.run_pytest_profile(testrun.build_parser().parse_args(["file", "tests/dev/x.py"]))
    assert not any(a.startswith("--junitxml") for a in seen["args"])
