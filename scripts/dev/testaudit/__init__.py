"""v268 test audit: read-only analysis of the backend test tree.

Paths shared by every module. Nothing in this package edits a test; humans act
on its report in gated batches (spec docs/superpowers/specs/2026-12-07-v268-...).
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DEV_DIR = REPO / "scripts" / "dev"
AUDIT_DIR = REPO / ".test-audit"
BASELINE_DIR = AUDIT_DIR / "baseline"
KEEP_FILE = REPO / "tests" / ".audit-keep.toml"

if str(DEV_DIR) not in sys.path:  # suites.py lives beside this package
    sys.path.insert(0, str(DEV_DIR))
