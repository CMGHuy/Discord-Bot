"""context_refs.py reads only files of the checkout that git lists and no rule denies (V258-7)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "context_refs", ROOT / "scripts" / "dev" / "context_refs.py")
context_refs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(context_refs)

RefsError = context_refs.RefsError
UNSAFE = ["/etc/passwd", "C:/x.py", "C:\\x.py", "c:x.py", "\\\\host\\share\\x.py", "//host/x.py",
          "../x.py", "a/../../x.py", "a\\..\\..\\x.py", "..", "a/..", "a.py:stream"]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True)


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _write(repo, ".gitignore", "ignored.py\n/.env\n")
    for rel in ("pkg/tracked.py", ".env.example", "pkg/.env.local", "data/universe/all.csv", "logs/kept.txt",
                "scripts/ops/ssh-hetzner.sh", "pkg/data/fine.py", "pkg/non-äscii.py"):
        _write(repo, rel)
    _git(repo, "add", "-f", ".")
    for rel in ("pkg/untracked.py", "ignored.py", ".env"):
        _write(repo, rel)
    return repo


def _safe(root: Path, rel: str) -> Path:
    return context_refs.safe_path(root, rel, context_refs.listed_files(root))


@pytest.mark.parametrize(("raw", "path"), [
    ("a/b.py", "a/b.py"), ("a\\b.py", "a/b.py"), ("./a//b.py", "a/b.py"), (" a/b.py ", "a/b.py"),
    (".claude/x.md", ".claude/x.md"), ("a/..b.py", "a/..b.py"),
])
def test_normalise_path(raw, path):
    assert context_refs.normalise_path(raw) == path


@pytest.mark.parametrize("raw", UNSAFE)
def test_normalise_path_refuses_what_could_leave_the_root(raw):
    with pytest.raises(RefsError, match="not relative to the checkout"):
        context_refs.normalise_path(raw)


@pytest.mark.parametrize("raw", ["", " ", ".", "./"])
def test_normalise_path_refuses_an_empty_path(raw):
    with pytest.raises(RefsError, match="malformed path"):
        context_refs.normalise_path(raw)


@pytest.mark.parametrize("raw", UNSAFE)
def test_the_grammar_refuses_unsafe_paths(raw):
    with pytest.raises(RefsError):
        context_refs.parse_code_item(raw)
    with pytest.raises(RefsError):
        context_refs.parse_code_item("+" + raw + "::f")


def test_code_items_carry_the_normalised_path():
    assert context_refs.parse_code_item(".\\pkg\\\\x.py::f").path == "pkg/x.py"


def test_listed_files_are_tracked_or_untracked_but_never_ignored(root):
    listed = context_refs.listed_files(root)
    assert {"pkg/tracked.py", "pkg/untracked.py", "pkg/non-äscii.py", ".env.example"} <= listed
    assert "ignored.py" not in listed and "" not in listed


def test_listed_files_outside_git_is_an_error(tmp_path):
    with pytest.raises(RefsError, match="not a git checkout"):
        context_refs.listed_files(tmp_path)


@pytest.mark.parametrize("rel", ["pkg/tracked.py", "pkg/untracked.py", "pkg\\tracked.py",
                                 "pkg/data/fine.py", "pkg/non-äscii.py"])
def test_safe_path_allows_listed_files(root, rel):
    target = _safe(root, rel)
    assert target.is_file() and target.is_relative_to(root.resolve())


@pytest.mark.parametrize("rel", [".env", ".env.example", ".ENV", "pkg/.env.local", "data/universe/all.csv",
                                 "DATA/universe/all.csv", "logs/kept.txt", "scripts/ops/ssh-hetzner.sh",
                                 "scripts\\ops\\ssh-hetzner.sh"])
def test_safe_path_denies_by_name_even_when_tracked(root, rel):
    with pytest.raises(RefsError, match="is denied"):
        _safe(root, rel)


@pytest.mark.parametrize("rel", ["ignored.py", "nope.py", "pkg", ".git/config"])
def test_safe_path_refuses_what_git_does_not_list(root, rel):
    with pytest.raises(RefsError, match="is not in the checkout"):
        _safe(root, rel)


@pytest.mark.parametrize("rel", UNSAFE)
def test_safe_path_refuses_unsafe_spellings(root, rel):
    with pytest.raises(RefsError):
        _safe(root, rel)


def test_a_listed_file_deleted_from_disk_is_missing(root):
    (root / "pkg" / "tracked.py").unlink()
    with pytest.raises(RefsError, match="is missing on disk"):
        _safe(root, "pkg/tracked.py")


def _link(link: Path, target: Path, directory: bool = False) -> None:
    try:
        os.symlink(target, link, target_is_directory=directory)
    except (OSError, NotImplementedError):
        pytest.skip("the OS refuses to create a symlink")


def test_a_symlink_out_of_the_root_is_refused(root, tmp_path):
    outside = tmp_path / "secret.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    _link(root / "pkg" / "link.py", outside)
    with pytest.raises(RefsError, match="resolves outside"):
        _safe(root, "pkg/link.py")


def test_a_path_through_a_linked_folder_out_of_the_root_is_refused(root, tmp_path):
    outside = tmp_path / "elsewhere"
    _write(outside, "x.py")
    _link(root / "pkg" / "linked", outside, directory=True)
    listed = context_refs.listed_files(root) | {"pkg/linked/x.py"}
    with pytest.raises(RefsError, match="resolves outside"):
        context_refs.safe_path(root, "pkg/linked/x.py", listed)


@pytest.mark.parametrize("target", [".env", "ignored.py", "data/universe/all.csv"])
def test_a_symlink_inside_the_root_cannot_reach_a_denied_or_ignored_file(root, target):
    _link(root / "pkg" / "link.py", root / target)
    with pytest.raises(RefsError, match="which no pack may read"):
        _safe(root, "pkg/link.py")


def _need_case_sensitive(folder: Path) -> None:
    (folder / "case-probe").write_text("", encoding="utf-8")
    if (folder / "CASE-PROBE").exists():
        pytest.skip("the filesystem ignores case")


def test_a_symlink_to_an_ignored_file_differing_only_by_case_is_refused(root, tmp_path):
    _need_case_sensitive(tmp_path)
    _write(root, ".gitignore", "pkg/a.py\n")
    _write(root, "pkg/a.py")
    _link(root / "pkg" / "A.py", root / "pkg" / "a.py")
    with pytest.raises(RefsError, match="which no pack may read"):
        _safe(root, "pkg/A.py")


def test_a_linked_folder_to_an_ignored_one_differing_only_by_case_is_refused(root, tmp_path):
    _need_case_sensitive(tmp_path)
    _write(root, ".gitignore", "pkg/low/\n")
    _write(root, "pkg/low/x.py")
    _link(root / "pkg" / "LOW", root / "pkg" / "low", directory=True)
    listed = context_refs.listed_files(root) | {"pkg/LOW/x.py"}
    with pytest.raises(RefsError, match="which no pack may read"):
        context_refs.safe_path(root, "pkg/LOW/x.py", listed)


def test_decode():
    assert context_refs.decode("é\r\n".encode("utf-8")) == "é\r\n"
    assert context_refs.decode(b"\xef\xbb\xbfx") == "x"
    assert context_refs.decode(b"") == ""
    with pytest.raises(RefsError, match="not UTF-8"):
        context_refs.decode(b"ab\xff")
