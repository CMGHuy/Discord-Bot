"""Shared contract: a shell script stops at its first failure (v268 CONTRACT bucket)."""
from __future__ import annotations

import re


class ShellScriptFailFastContract:
    """Run by a ``Test*`` subclass that provides the ``script_source`` fixture (the script's text).

    A script that continues after a failed command can write a truncated file over a good one and
    report success, so ``set -euo pipefail`` must open a line.

    Merged (v268) from these tests:
    tests/scripts/test_backup_db.py::test_it_fails_fast (a dump script that continues after a
    failed pg_dump writes a truncated file over a good one and reports success),
    tests/scripts/test_replicate_prod_db.py::test_it_fails_fast (no docstring),
    tests/scripts/test_restore_db.py::test_it_fails_fast (no docstring).
    """

    def test_it_fails_fast(self, script_source):
        assert re.search(r"^set -euo pipefail", script_source, re.M)
