"""Shared fixtures for tests/infra/ (v268: moved from test files)."""
import json

import pytest


def _lines(edir):
    path = edir / "events-2026-12-02.jsonl"
    return [json.loads(r) for r in path.read_bytes().splitlines()] if path.exists() else []


@pytest.fixture
def event_lines():
    """Factory (v268: moved from test_event_discord_handler.py, test_event_error_handler.py,
    test_events_failures.py)."""
    return _lines
