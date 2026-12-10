import sys
from pathlib import Path
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts" / "dev"))


def test_undefined_names_flags_a_broken_module(tmp_path):
    import testrun

    bad = tmp_path / "bad_module.py"
    bad.write_text("def go():\n    return not_a_real_name\n")

    found = testrun.undefined_names([str(bad)])

    assert len(found) == 1
    assert "not_a_real_name" in found[0]


@pytest.mark.parametrize(("name", "source"), [
    pytest.param("good_module.py", "import os\n\n\ndef go():\n    return os.getcwd()\n",
                 id="is_clean_on_a_good_module"),
    pytest.param("unused_import.py", "import os\n", id="ignores_unused_import_only"),
])
def test_undefined_names_finds_nothing(tmp_path, name, source):
    """Merged (v268) from test_undefined_names_is_clean_on_a_good_module and
    test_undefined_names_ignores_unused_import_only (an unused-import-only finding exits 1 with an
    empty stderr -- the common case a naive returncode-only fix would have broken)."""
    import testrun

    module = tmp_path / name
    module.write_text(source)

    assert testrun.undefined_names([str(module)]) == []


def test_the_repo_itself_has_no_undefined_names():
    """The gate must be green on the tree it is about to police."""
    import testrun

    assert testrun.undefined_names() == []


def test_undefined_names_raises_on_syntax_error(tmp_path):
    """A syntax error goes to pyflakes' stderr, not stdout -- without the
    stderr check this silently returns [] (falsely clean)."""
    import testrun

    broken = tmp_path / "broken_syntax.py"
    broken.write_text("def broken(:\n    pass\n")

    with pytest.raises(RuntimeError):
        testrun.undefined_names([str(broken)])


def test_undefined_names_empty_paths_returns_immediately():
    """Zero paths must short-circuit rather than invoke pyflakes with no
    arguments, which reads from stdin and blocks."""
    import testrun

    assert testrun.undefined_names([]) == []


def run_main(monkeypatch, profile, target=None):
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", profile] + ([target] if target else []))
    return testrun.main()


@pytest.mark.parametrize("profile", ["file", "lf", "fast"])
def test_narrow_profiles_skip_undefined_name_gate(monkeypatch, profile):
    import testrun

    called = []
    monkeypatch.setattr(testrun, "should_escalate", lambda: (False, ""))
    monkeypatch.setattr(testrun, "undefined_names", lambda: called.append(True) or [])
    monkeypatch.setattr(testrun, "run", lambda args: ({"passed": 1}, [], 0.1, 0))

    assert run_main(monkeypatch, profile, "tests/scripts/test_testrun_lint_gate.py" if profile == "file" else None) == 0
    assert called == []


def test_full_gate_runs_before_pytest(monkeypatch, capsys):
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", "full"])
    monkeypatch.setattr(testrun, "undefined_names", lambda: ["swingbot/x.py:2: undefined name 'x'"])
    monkeypatch.setattr(testrun, "run", lambda args: pytest.fail("pytest must not run"))

    assert testrun.main() == 1
    assert "undefined name(s)" in capsys.readouterr().out


def test_escalated_fast_runs_full_gate(monkeypatch):
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", "fast"])
    monkeypatch.setattr(testrun, "should_escalate", lambda: (True, "probe touched"))
    calls = []
    monkeypatch.setattr(testrun, "undefined_names", lambda: calls.append(True) or [])
    monkeypatch.setattr(testrun, "run", lambda args: ({"passed": 1}, [], 0.1, 0))

    assert testrun.main() == 0
    assert calls == [True]


def test_git_listing_failure_fails_closed(monkeypatch, capsys):
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", "full"])
    monkeypatch.setattr(testrun, "undefined_names", lambda: (_ for _ in ()).throw(RuntimeError("git ls-files failed; undefined-name gate unavailable")))
    monkeypatch.setattr(testrun, "run", lambda args: pytest.fail("pytest must not run"))

    assert testrun.main() == 1
    assert "gate unavailable" in capsys.readouterr().out


def test_git_listing_exception_fails_closed(monkeypatch, capsys):
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", "full"])
    monkeypatch.setattr(testrun.subprocess, "run", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("git unavailable")))
    monkeypatch.setattr(testrun, "run", lambda args: pytest.fail("pytest must not run"))

    assert testrun.main() == 1
    assert "gate unavailable" in capsys.readouterr().out


def test_skip_lint_gate_flag_skips_the_gate(monkeypatch):
    """CI's backend-test-* shards pass this -- the gate scans the whole repo
    regardless of shard, so only one shard needs to run it."""
    import testrun

    monkeypatch.setattr(sys, "argv", ["testrun.py", "full", "--skip-lint-gate"])
    called = []
    monkeypatch.setattr(testrun, "undefined_names", lambda: called.append(True) or [])
    monkeypatch.setattr(testrun, "run", lambda args: ({"passed": 1}, [], 0.1, 0))

    assert testrun.main() == 0
    assert called == []


def test_full_profile_shards_to_given_paths():
    """CI shards pass specific directories instead of running all of tests/."""
    import testrun

    args = testrun.build_args("full", ["tests/charts/", "tests/admin/"])
    assert args[-2:] == ["tests/charts/", "tests/admin/"]
    assert "tests/" not in args[:-2]


def test_full_profile_defaults_to_tests_dir_with_no_target():
    import testrun

    assert testrun.build_args("full", [])[-1] == "tests/"


def test_undefined_names_chunks_a_path_list_past_the_windows_command_limit(tmp_path):
    """The tracked-file list outgrew Windows' ~32k command line; it is chunked."""
    import testrun

    paths = []
    for i in range(400):
        mod = tmp_path / f"{'long_directory_name_' * 4}{i:04d}.py"
        mod.write_text("import os\n\n\ndef go():\n    return os.getcwd()\n")
        paths.append(str(mod))
    bad = tmp_path / "bad_module_last.py"
    bad.write_text("def go():\n    return not_a_real_name\n")
    paths.append(str(bad))
    assert sum(len(p) + 1 for p in paths) > 32767

    found = testrun.undefined_names(paths)

    assert len(found) == 1 and "not_a_real_name" in found[0]
