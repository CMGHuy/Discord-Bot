"""v260 B3/B4: every module that enters side_connection() is audited. With a
1000 ms pool wait (V260-10), a caller on the Discord event loop would stall
the gateway heartbeat, so each caller either wraps its async boundary in
asyncio.to_thread or has no event-loop caller at all."""
import asyncio
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from swingbot.commands.scanning import alerts
from swingbot.core import presentation as ui
from swingbot.core.presentation.kinds import Kind
from swingbot.core.scanning import lifecycle_embeds as life

REPO = Path(__file__).resolve().parents[2]
_DEFINITION = "swingbot/core/db/side_engine.py"
_CALL = re.compile(r"\bside_connection\(\)")

AUDIT: dict[str, str] = {
    # Wrapped at the async boundary.
    "swingbot/commands/scanning/ops_watch.py": "to_thread",       # held_price_tick (v248)
    "swingbot/core/infra/feed_posts.py": "to_thread",             # alerts._mirror, lifecycle_embeds._send_instruction
    # No event-loop caller.
    "swingbot/admin/api_v1/feed_posts.py": "sync-only",           # Flask request threads
    "swingbot/admin/api_v1/market_updates.py": "sync-only",       # Flask request threads
    "swingbot/admin/events/broker.py": "sync-only",               # db_listener thread
    "swingbot/core/marketdata/shared/budget.py": "sync-only",     # data/router fetches on scan threads
    "swingbot/core/marketdata/shared/counters.py": "sync-only",   # fetch.py on scan threads
    "swingbot/core/marketdata/shared/layer.py": "sync-only",      # data/router fetches on scan threads
    "swingbot/core/marketdata/shared/tape.py": "sync-only",       # loops.tape_feed via to_thread; shock_scan in the scan
    "swingbot/core/marketdata/yf_backoff.py": "sync-only",        # data._yf_quote_details on scan threads
}


def _callers() -> set[str]:
    found = set()
    for path in (REPO / "swingbot").rglob("*.py"):
        rel = path.relative_to(REPO).as_posix()
        if rel != _DEFINITION and _CALL.search(path.read_text(encoding="utf-8")):
            found.add(rel)
    return found


def test_every_side_connection_caller_is_audited():
    callers = _callers()
    assert callers - set(AUDIT) == set(), "new side_connection caller: audit it here"
    assert set(AUDIT) - callers == set(), "audited module no longer calls side_connection"


def test_every_verdict_is_a_known_one():
    assert set(AUDIT.values()) <= {"to_thread", "sync-only"}


def _on_loop() -> bool:
    return threading.current_thread() is threading.main_thread()


class _Chan:
    async def send(self, *args, **kwargs):
        return SimpleNamespace(id=1)


@pytest.fixture
def feed_calls(monkeypatch):
    """Where each record_feed_post call ran: True = on the event loop's thread."""
    seen: list[bool] = []

    def record(embed, ticker, kind=None):
        seen.append(_on_loop())
    monkeypatch.setattr(alerts, "record_feed_post", record)
    monkeypatch.setattr(life, "record_feed_post", record)
    monkeypatch.setattr(ui, "push_kwargs", lambda embed, view=None: {"embed": embed})
    monkeypatch.setattr(alerts, "_ticket_view", lambda embed, plan: None)
    monkeypatch.setattr(life, "_feed_view", lambda plan_id: None)
    return seen


def test_the_simple_mirror_records_its_feed_post_off_the_loop(feed_calls):
    plan = SimpleNamespace(ticker="NVDA", plan_id="p1")
    assert asyncio.run(alerts._mirror(_Chan(), SimpleNamespace(kind=Kind.SETUP_SIMPLE), plan)) is True
    assert feed_calls == [False]


def test_an_instruction_records_its_feed_post_off_the_loop(feed_calls):
    plan = SimpleNamespace(plan_id="p1", ticker="AMD", direction="bullish")
    event = SimpleNamespace(plan_id="p1", transition="be_moved", detail={})
    embed = SimpleNamespace(kind=Kind.BE_MOVED)
    assert asyncio.run(life._send_instruction(_Chan(), None, embed, plan, event)) is True
    assert feed_calls == [False]
