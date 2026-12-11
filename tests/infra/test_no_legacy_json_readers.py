"""v264: no code path opens the legacy JSON files (trades/journal/account.json).

Every store has been Postgres-only since v116; the loose files are archived
once by scripts/ops/archive_legacy_data.py. Before they go, this proves nothing
reads them except the importers that do so by design (they keep working
against the tarball if it is ever unpacked). Comments, docstrings and prose
that only mentions a name are ignored; see legacy_reads.
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
LEGACY_NAMES = ("trades.json", "journal.json", "account.json")
SCAN_DIRS = ("swingbot", "scripts")
SCAN_FILES = ("admin_ui.py",)
#: Importers that read the legacy files by design, and the one-shot archiver that
#: names them to archive and delete them (spec "Legacy files, once").
ALLOWLIST = (
    "scripts/db/import_trades.py",
    "scripts/db/import_journal.py",
    "scripts/db/import_account.py",
    "scripts/db/parity_report.py",
    "scripts/ops/archive_legacy_data.py",
)


def _names_a_legacy_file(text: str) -> bool:
    tail = text.replace("\\", "/").rsplit("/", 1)[-1]
    return tail in LEGACY_NAMES


def _bare_string_ids(tree: ast.AST) -> set[int]:
    """ids of string constants that are whole statements: docstrings and no-op strings."""
    return {id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)}


def legacy_reads(path: Path) -> list[tuple[int, str]]:
    """(line, literal) of every code string literal that is a path to a legacy file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    skip = _bare_string_ids(tree)
    return sorted((node.lineno, node.value) for node in ast.walk(tree)
                  if isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and id(node) not in skip and _names_a_legacy_file(node.value))


def _scanned_files() -> list[Path]:
    files = [p for d in SCAN_DIRS for p in sorted((REPO / d).rglob("*.py"))]
    return files + [REPO / name for name in SCAN_FILES]


def _rel(path: Path) -> str:
    return path.relative_to(REPO).as_posix()


def _sample(tmp_path: Path, source: str) -> Path:
    path = tmp_path / "sample.py"
    path.write_text(textwrap.dedent(source), encoding="utf-8")
    return path


@pytest.mark.parametrize("source", [
    'open("data/trades.json")\n',
    'import os\np = os.path.join(DATA_DIR, "journal.json")\n',
    'from pathlib import Path\np = Path(DATA_DIR) / "account.json"\n',
    'p = f"{DATA_DIR}/trades.json"\n',
    'NAME = "journal.json"\n',
    'p = "C:\\\\data\\\\account.json"\n',
])
def test_a_path_literal_is_found(tmp_path, source):
    assert len(legacy_reads(_sample(tmp_path, source))) == 1


@pytest.mark.parametrize("source", [
    '"""Reads data/trades.json once."""\n',
    'def f():\n    """journal.json"""\n    return 1\n',
    'class C:\n    """account.json"""\n',
    '# open("data/trades.json")\nx = 1\n',
    'help_text = "Seed value the first time data/account.json is created."\n',
    'x = "trades.json.bak"\n',
    'x = "mytrades.json"\n',
    'x = "plans.json"\n',
])
def test_docstrings_comments_and_prose_are_ignored(tmp_path, source):
    assert legacy_reads(_sample(tmp_path, source)) == []


def test_every_scanned_path_and_allowlisted_importer_exists():
    for path in _scanned_files():
        assert path.is_file(), path
    for rel in ALLOWLIST:
        assert (REPO / rel).is_file(), rel


def test_the_allowlisted_importers_are_what_the_rule_finds():
    """Keeps the allowlist honest: an importer that stops reading the file leaves it."""
    for rel in ALLOWLIST:
        assert legacy_reads(REPO / rel), f"{rel} no longer reads a legacy file; drop it from ALLOWLIST"


def test_no_code_path_opens_a_legacy_json_file():
    found = {_rel(path): reads for path in _scanned_files()
             if _rel(path) not in ALLOWLIST and (reads := legacy_reads(path))}
    assert found == {}, (
        "code reads a legacy JSON file the archiver is about to remove; read the store's "
        f"repository instead, or (an importer only) add it to ALLOWLIST: {found}")
