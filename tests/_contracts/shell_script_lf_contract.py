"""Shared contract: a shell script under version control is LF-only (v268 CONTRACT bucket)."""
from __future__ import annotations


class ShellScriptLfContract:
    """Run by a ``Test*`` subclass that provides the ``script_path`` fixture.

    A CRLF checkout breaks ``#!/usr/bin/env bash`` on the VM, so no carriage return may appear.

    Merged (v268) from these tests (none carried a docstring):
    tests/scripts/test_backup_db.py::test_it_uses_lf_line_endings,
    tests/scripts/test_deploy_records.py::test_lf_line_endings,
    tests/scripts/test_replicate_prod_db.py::test_it_uses_lf_line_endings,
    tests/scripts/test_restore_db.py::test_it_uses_lf_line_endings.
    """

    def test_it_uses_lf_line_endings(self, script_path):
        assert b"\r" not in script_path.read_bytes()
