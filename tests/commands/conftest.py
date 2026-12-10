"""Shared fixtures for tests/commands/ (v268: moved from test files)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture
def run_coro():
    """Factory (v268: moved from 5 test files): drive one coroutine to completion."""
    return _run


def _interaction(user_id: int) -> MagicMock:
    interaction = MagicMock()
    interaction.user.id = user_id
    interaction.response = AsyncMock()
    interaction.followup = AsyncMock()
    return interaction


@pytest.fixture
def make_interaction():
    """Factory (v268: moved from test_views.py, test_views_following.py, test_views_persistent.py)."""
    return _interaction
