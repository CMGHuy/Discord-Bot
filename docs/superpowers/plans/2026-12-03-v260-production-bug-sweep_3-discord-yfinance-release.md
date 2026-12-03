# v260 — Production bug sweep, part 3: Discord healthcheck, off-loop reads, yfinance fallback, release

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v260-production-bug-sweep-design.md](../specs/2026-12-02-v260-production-bug-sweep-design.md)
**Index:** [2026-12-03-v260-production-bug-sweep_0-index.md](2026-12-03-v260-production-bug-sweep_0-index.md) — Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

Tasks V260-12..V260-17: B3 (one healthcheck message per clock hour, edited
in place, with at most one delete per tick and restart adoption from channel
history; the presence and tick reads plus every event-loop `side_connection`
caller moved off the loop), B5 (the yfinance one-minute fallback skipped
outside the US extended session, two yfinance noise shapes filtered, one INFO
line of our own per miss), and the release: deploy, the production hourly-file
repair, the read-only production check and `## Results`.

Facts found while writing this part (they shape the tasks; each is pinned by a
test below):

- `ops_watch.held_price_tick` already runs `_held_tickers`, `_read_held_view`
  and `_mark_held` through `asyncio.to_thread` (v248). V260-14 pins it; the
  loop-side caller the audit finds unwrapped is `feed_posts.record_feed_post`,
  called on the loop from `alerts._mirror` and
  `lifecycle_embeds._send_instruction`.
- `runstate.is_scan_paused()` is a DB read (`flags_repo`), called on the loop
  by `_refresh_presence`, `_presence_text` and `_session_scan_tick`; V260-13
  moves it with `get_stats`.
- `_yf_quote_details` records a backoff miss for every ticker a download
  leaves unanswered (`yf_backoff.record`), so V260-15's off-session gate sits
  **before** `yf_backoff.partition`; otherwise a night of skips would push the
  whole watchlist into backoff by the open.
- About twenty test files fake `yf_safe.download` and reach the gated
  functions; an autouse fixture in `tests/conftest.py` pins the gate open so
  they do not depend on the wall clock.

# Phase B3 — Discord healthcheck and event-loop reads

### Task V260-12: One healthcheck per hour: adopt, edit, one delete per tick

**Model:** sonnet — module-state rework of one async function into three named helpers against fixed contract names; the fake channel is the only design work and it is given here.

**Files:**
- Modify: `swingbot/commands/scanning/notices.py` (add `is_healthcheck_text` after `healthcheck_text`, ~line 172)
- Modify: `swingbot/commands/scanning/presence.py:117-119` (module state), `:251-287` (`_post_healthcheck`), new helpers beside `_delete_healthcheck` (`:238`)
- Modify: `tests/commands/test_healthcheck_cleanup.py` (two `_delete_one_pending` tests)
- Create: `tests/commands/test_healthcheck_hourly.py` (suite `discord`)

**Interfaces:**
- Consumes: `notices.HEALTHCHECK_BADGE` (`notices.py:20`), `presence._delete_healthcheck(msg)` (unchanged), `presence.bot` (`from swingbot.bot_core import ... bot`), `SESSION_TZ` (Europe/Berlin).
- Produces (index § Contracts, healthcheck):
  - `notices.is_healthcheck_text(content: str) -> bool` — True when `content` starts with `f"{HEALTHCHECK_BADGE} **Healthcheck**"`; False for `None` or a non-str.
  - `presence` module state: `_healthcheck_current` (message or `None`), `_healthcheck_hour_bucket: tuple | None`, `_healthcheck_pending: list`, `_healthcheck_adopted: bool`. `_healthcheck_msgs` is removed (`git grep -n _healthcheck_msgs` finds presence.py only).
  - `presence._healthcheck_now() -> dt.datetime` — `dt.datetime.now(SESSION_TZ)`; the one clock the helpers read (tests patch it).
  - `presence._hour_bucket(moment: dt.datetime) -> tuple` — `(local.date(), local.hour)` of `moment.astimezone(SESSION_TZ)`.
  - `async presence._adopt_healthchecks(channel) -> None`, `async presence._edit_or_post(channel, text: str) -> None`, `async presence._delete_one_pending() -> None`.
  - `async presence._post_healthcheck(channel, text: str) -> None` — signature unchanged.

Behaviour (spec § B3): one healthcheck message per clock hour, edited in place every tick. When the hour changes, the old message joins `_healthcheck_pending` and a new one is posted. Each tick deletes **at most one** pending message, never a loop. On the first tick after a start, the bot reads `channel.history(limit=25)` (newest first), keeps its own messages (`author.id == bot.user.id`) whose content passes `is_healthcheck_text`, adopts the newest one **of the current hour** as `_healthcheck_current`, and queues every other one (an older-hour message is never adopted, Review Focus). A failed history read (`discord.HTTPException`) logs one WARNING and the tick posts normally; adoption is tried once per process (`_healthcheck_adopted` is set before the read). The channel is the `SilentChannel` proxy (`silent_channel.py`); `history` reaches the real channel through its `__getattr__`.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_healthcheck_hourly.py`:

```python
"""v260 B3: one healthcheck per clock hour, edited in place; at most one
delete per tick; a restart adopts this hour's message from channel history
and queues the rest for the one-per-tick delete."""
import asyncio
import datetime as dt
import itertools
from types import SimpleNamespace

import discord
import pytest

from swingbot.commands.scanning import notices, presence

BOT_ID = 7
UTC = dt.timezone.utc
_ids = itertools.count(100)


def _at(hour, minute=0):
    return dt.datetime(2026, 12, 3, hour, minute, tzinfo=presence.SESSION_TZ)


def _text(at):
    return f"{notices.HEALTHCHECK_BADGE} **Healthcheck** ({at:%H:%M}) — nothing new this tick"


def _http_error(cls, status):
    return cls(SimpleNamespace(status=status, reason="x"), "boom")


class _Msg:
    def __init__(self, channel, content, at, author_id=BOT_ID):
        self.id = next(_ids)
        self.channel, self.content = channel, content
        self.created_at = at.astimezone(UTC)
        self.author = SimpleNamespace(id=author_id)
        self.edits = []

    async def edit(self, *, content):
        if self.channel.edit_exc is not None:
            raise self.channel.edit_exc
        self.content = content
        self.edits.append(content)

    async def delete(self):
        self.channel.deleted.append(self.id)


class _Channel:
    def __init__(self, history_exc=None):
        self.sent, self.deleted, self.history_calls = [], [], []
        self.history_msgs, self.history_exc, self.edit_exc = [], history_exc, None
        self.now = None

    def old(self, at, content=None, author_id=BOT_ID):
        """A message already in the channel before this process started."""
        msg = _Msg(self, content if content is not None else _text(at), at, author_id)
        self.history_msgs.append(msg)
        return msg

    async def send(self, text, **kwargs):
        msg = _Msg(self, text, self.now)
        self.sent.append((msg, kwargs))
        return msg

    def history(self, *, limit):
        self.history_calls.append(limit)
        return self._iter()

    async def _iter(self):
        if self.history_exc is not None:
            raise self.history_exc
        for msg in sorted(self.history_msgs, key=lambda m: m.created_at, reverse=True):
            yield msg

    def live(self):
        """Own healthchecks still visible: history plus sent, minus deleted."""
        msgs = [m for m in self.history_msgs if m.author.id == BOT_ID
                and notices.is_healthcheck_text(m.content)] + [m for m, _ in self.sent]
        return [m for m in msgs if m.id not in self.deleted]


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(presence, "_healthcheck_current", None)
    monkeypatch.setattr(presence, "_healthcheck_hour_bucket", None)
    monkeypatch.setattr(presence, "_healthcheck_pending", [])
    monkeypatch.setattr(presence, "_healthcheck_adopted", False)
    monkeypatch.setattr(presence, "bot", SimpleNamespace(user=SimpleNamespace(id=BOT_ID)))


@pytest.fixture
def tick(monkeypatch):
    clock = {"now": None}
    monkeypatch.setattr(presence, "_healthcheck_now", lambda: clock["now"])

    def run(channel, at):
        clock["now"] = channel.now = at
        before = len(channel.deleted)
        asyncio.run(presence._post_healthcheck(channel, _text(at)))
        return len(channel.deleted) - before      # deletes made by this tick
    return run


def test_ticks_inside_one_hour_post_once_then_edit(tick):
    ch = _Channel()
    for minute in (0, 5, 10):
        assert tick(ch, _at(10, minute)) == 0
    [(msg, kwargs)] = ch.sent
    assert kwargs == {"silent": True}
    assert msg.edits == [_text(_at(10, 5)), _text(_at(10, 10))]
    assert ch.history_calls == [25]


def test_an_hour_change_posts_a_new_message_and_deletes_the_old_one(tick):
    ch = _Channel()
    tick(ch, _at(10, 0))
    tick(ch, _at(10, 55))
    assert tick(ch, _at(11, 0)) == 1
    first, second = (m for m, _ in ch.sent)
    assert ch.deleted == [first.id]
    assert ch.live() == [second]


def test_every_tick_across_a_day_deletes_at_most_one_and_leaves_one_live(tick):
    ch = _Channel()
    for hour in range(8, 22):
        for minute in (0, 20, 40):
            assert tick(ch, _at(hour, minute)) <= 1
            assert len(ch.live()) == 1


def test_a_restart_mid_hour_adopts_this_hours_message_and_edits_it(tick):
    ch = _Channel()
    current = ch.old(_at(10, 20))
    earlier = ch.old(_at(9, 50))
    foreign = ch.old(_at(10, 21), author_id=99)
    chatter = ch.old(_at(10, 22), content="🟢 something else entirely")
    assert tick(ch, _at(10, 25)) == 1
    assert ch.sent == []
    assert current.edits == [_text(_at(10, 25))]
    assert ch.deleted == [earlier.id]
    assert foreign.id not in ch.deleted and chatter.id not in ch.deleted
    assert presence._healthcheck_current is current


def test_a_previous_hour_message_in_history_is_queued_never_adopted(tick):
    ch = _Channel()
    last_hour = ch.old(_at(9, 59))
    assert tick(ch, _at(10, 1)) == 1
    [(fresh, _)] = ch.sent
    assert last_hour.edits == [] and ch.deleted == [last_hour.id]
    assert ch.live() == [fresh]


def test_leftovers_from_before_a_restart_go_one_per_tick(tick):
    ch = _Channel()
    olds = [ch.old(_at(9, m)) for m in (10, 30, 50)]
    deletes = [tick(ch, _at(10, m)) for m in (0, 5, 10, 15)]
    assert deletes == [1, 1, 1, 0]
    assert sorted(ch.deleted) == sorted(m.id for m in olds)
    assert len(ch.sent) == 1 and ch.history_calls == [25]


def test_a_failed_history_read_still_posts_and_is_not_retried(tick):
    ch = _Channel(history_exc=_http_error(discord.Forbidden, 403))
    tick(ch, _at(10, 0))
    tick(ch, _at(10, 5))
    assert len(ch.sent) == 1 and ch.history_calls == [25]


def test_an_edit_on_a_message_already_gone_posts_a_new_one(tick):
    ch = _Channel()
    tick(ch, _at(10, 0))
    ch.edit_exc = _http_error(discord.NotFound, 404)
    tick(ch, _at(10, 5))
    assert len(ch.sent) == 2 and ch.deleted == []


def test_without_a_logged_in_user_nothing_is_adopted(tick, monkeypatch):
    monkeypatch.setattr(presence, "bot", SimpleNamespace(user=None))
    ch = _Channel()
    ch.old(_at(10, 0))
    tick(ch, _at(10, 5))
    assert ch.history_calls == [] and len(ch.sent) == 1


@pytest.mark.parametrize("funnel", [None, {"tickers": 3, "scenarios_found": 1,
                                           "fully_qualifying": 0, "awaiting_confirmation": 0}])
def test_every_healthcheck_text_is_recognised(funnel):
    assert notices.is_healthcheck_text(notices.healthcheck_text("10:00", funnel, 2, 1))


@pytest.mark.parametrize("content", ["", "Healthcheck", "🟢 Active", None,
                                     f"x {notices.HEALTHCHECK_BADGE} **Healthcheck**"])
def test_other_messages_are_not_healthchecks(content):
    assert notices.is_healthcheck_text(content) is False
```

Append to `tests/commands/test_healthcheck_cleanup.py`:

```python
def test_delete_one_pending_deletes_exactly_one(monkeypatch):
    deleted = []

    class _Rec(_Msg):
        def __init__(self, n):
            super().__init__()
            self.id = n

        async def delete(self):
            deleted.append(self.id)

    monkeypatch.setattr(presence, "_healthcheck_pending", [_Rec(1), _Rec(2), _Rec(3)])
    asyncio.run(presence._delete_one_pending())
    assert len(deleted) == 1 and len(presence._healthcheck_pending) == 2


def test_delete_one_pending_with_nothing_queued_is_a_no_op(monkeypatch):
    monkeypatch.setattr(presence, "_healthcheck_pending", [])
    asyncio.run(presence._delete_one_pending())
    assert presence._healthcheck_pending == []
```

A pending message that raises `NotFound` is dropped, not retried: `_delete_healthcheck` already absorbs it, and `_delete_one_pending` pops before it awaits.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_healthcheck_hourly.py`
Expected: FAIL — `AttributeError: ... has no attribute '_healthcheck_now'` / `'is_healthcheck_text'`.

- [ ] **Step 3: Add `is_healthcheck_text` to `notices.py`**

After `healthcheck_text`: a module constant `_HEALTHCHECK_PREFIX = f"{HEALTHCHECK_BADGE} **Healthcheck**"` and `is_healthcheck_text(content) -> bool` returning `isinstance(content, str) and content.startswith(_HEALTHCHECK_PREFIX)`. Both `healthcheck_text` branches already begin with that prefix (`notices.py:151,171`); do not change their text.

- [ ] **Step 4: Rework the healthcheck state in `presence.py`**

Replace the two globals at `:118-119` with the four contract globals (`_healthcheck_current = None`, `_healthcheck_hour_bucket: tuple | None = None`, `_healthcheck_pending: list = []`, `_healthcheck_adopted = False`), add `_healthcheck_now` and `_hour_bucket`, and import the predicate with `from .notices import is_healthcheck_text`.

`_adopt_healthchecks(channel)`: set `_healthcheck_adopted = True` first; return when `getattr(getattr(bot, "user", None), "id", None)` is `None`; read `[m async for m in channel.history(limit=25)]` inside `try/except discord.HTTPException` (WARNING `"Could not read healthcheck history; starting a fresh hour"`, `exc_info=True`, return); keep messages whose `author.id` is the bot's and whose `content` passes `is_healthcheck_text`; walking newest first, the first one with `_hour_bucket(m.created_at) == _hour_bucket(_healthcheck_now())` becomes `_healthcheck_current` (and sets `_healthcheck_hour_bucket`), every other one is appended to `_healthcheck_pending`.

`_edit_or_post(channel, text)`: when `_healthcheck_current` is set, `await _healthcheck_current.edit(content=text)` and return; on `discord.NotFound` clear it and fall through to a post; on any other `discord.HTTPException` log WARNING `"Could not edit healthcheck message %s"` with `exc_info=True` and return (the next tick tries again). The post is today's `channel.send(text, silent=True)` with its **existing** `except Exception` → `log.warning(...)` handler moved unchanged (a moved handler, not a new one: the swallowed ratchet's `BASELINE` must not move), storing the result in `_healthcheck_current`.

`_delete_one_pending()`: when `_healthcheck_pending` is non-empty, `msg = _healthcheck_pending.pop()` then `await _delete_healthcheck(msg)` — one call, no loop.

`_post_healthcheck(channel, text)` body, in order:

```python
    global _healthcheck_current, _healthcheck_hour_bucket
    if not _healthcheck_adopted:
        await _adopt_healthchecks(channel)
    bucket = _hour_bucket(_healthcheck_now())
    if bucket != _healthcheck_hour_bucket:
        if _healthcheck_current is not None:
            _healthcheck_pending.append(_healthcheck_current)
        _healthcheck_current, _healthcheck_hour_bucket = None, bucket
    await _edit_or_post(channel, text)
    await _delete_one_pending()
```

Rewrite its docstring: one message per clock hour (Europe/Berlin), edited each tick; the previous hour's message deleted on a later tick, one delete per tick at most (the v260 fix for the DELETE 429 burst); restart adoption from `history(limit=25)`, no store.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_healthcheck_hourly.py`
Expected: PASS (16 tests)
Run: `python scripts/dev/testrun.py file tests/commands/test_healthcheck_cleanup.py`
Expected: PASS (6 tests)
Run: `python scripts/dev/testrun.py file tests/infra/test_silent_alerts_channel.py`
Expected: PASS
Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (`BASELINE` unchanged)

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/commands/scanning/presence.py swingbot/commands/scanning/notices.py`
Expected: none of `_post_healthcheck`, `_adopt_healthchecks`, `_edit_or_post`, `_delete_one_pending`, `is_healthcheck_text` listed at 15 or more.

- [ ] **Step 7: Commit**

```bash
git add swingbot/commands/scanning/notices.py swingbot/commands/scanning/presence.py tests/commands/test_healthcheck_hourly.py tests/commands/test_healthcheck_cleanup.py
git commit -m "fix(v260): one healthcheck per hour, edited in place, one delete per tick"
```

### Task V260-13: Presence and scan-tick reads off the event loop

**Model:** sonnet — mechanical `asyncio.to_thread` wraps plus one behaviour-preserving extraction that brings a legacy complexity-15 function under the limit.

**Files:**
- Modify: `swingbot/commands/scanning/presence.py:123-181` (`_presence_text` unchanged; `_refresh_presence` and `_check_session_transition` read through `to_thread`; new `_presence_status`)
- Modify: `swingbot/commands/scanning/loops.py:231-334` (`_session_scan_tick`; new `_log_not_ready`, `_post_quiet_tick`)
- Modify: `scripts/dev/complexity_baseline.json` (`--update` drops `loops:_session_scan_tick`, now below 15)
- Create: `tests/commands/test_presence_off_loop.py` (suite `discord`)

**Interfaces:**
- Consumes: `presence._post_healthcheck(channel, text)` (V260-12, signature unchanged), `notices.healthcheck_text(now_str, funnel, open_count, confirmation_scans)`, `runstate.is_scan_paused()` (a DB read through `flags_repo`), `runstate._write_heartbeat()`, `trade_log.get_stats()`.
- Produces (index § Contracts, off-loop reads):
  - `presence._refresh_presence` awaits `asyncio.to_thread(_presence_status)` and `asyncio.to_thread(_presence_text)`.
  - `presence._presence_status() -> discord.Status` — the existing three-way choice (`dnd` paused, `idle` off-session, `online` otherwise), moved out of `_refresh_presence` unchanged.
  - `presence._check_session_transition` awaits `asyncio.to_thread(trade_log.get_stats)`.
  - `loops._session_scan_tick` awaits `asyncio.to_thread` for `runstate._write_heartbeat`, `runstate.is_scan_paused` and `trade_log.get_stats`.
  - `loops._log_not_ready(now_str: str, funnel: dict | None) -> None` — today's `not_ready_parts` block and its `Scan detail (...)` INFO line, moved verbatim.
  - `async loops._post_quiet_tick(channel, now_str: str, funnel: dict | None) -> None` — today's `else:` branch: the `Session scan complete ... nothing new to post.` INFO line, `_log_not_ready`, the off-loop `get_stats`, `healthcheck_text`, `presence._post_healthcheck`.

Scope is the spec's list (presence.py and the scan tick). `loops.heartbeat` (`:350`) and the reads at `loops.py:763,1450` stay as they are (noted in the commit body as out of scope; no plan edit).

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_presence_off_loop.py`:

```python
"""v260 B3: the presence refresh, the session-transition check and the scan
tick read the trade log, the pause flag and the heartbeat file off the event
loop (asyncio.run drives the loop on the main thread; to_thread work runs on
an executor thread)."""
import asyncio
import threading
import types

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import loops as loops_mod
from swingbot.commands.scanning import presence, runstate
from swingbot.core.scanning import engine as scan_engine


def _on_loop() -> bool:
    return threading.current_thread() is threading.main_thread()


class _TradeLog:
    def __init__(self):
        self.on_loop = []

    def get_stats(self):
        self.on_loop.append(_on_loop())
        return {"open": 2}


@pytest.fixture
def stats(monkeypatch):
    rec = _TradeLog()
    monkeypatch.setattr(presence, "trade_log", rec)
    monkeypatch.setattr(loops_mod, "trade_log", rec)
    return rec


@pytest.fixture
def paused_reads(monkeypatch):
    seen = []

    def is_scan_paused():
        seen.append(_on_loop())
        return False
    monkeypatch.setattr(runstate, "is_scan_paused", is_scan_paused)
    return seen


def test_refresh_presence_reads_stats_and_pause_flag_off_the_loop(monkeypatch, stats, paused_reads):
    seen = {}

    async def change_presence(**kwargs):
        seen.update(kwargs)
    monkeypatch.setattr(presence, "bot", types.SimpleNamespace(change_presence=change_presence))
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._refresh_presence())
    assert stats.on_loop == [False]
    assert paused_reads and not any(paused_reads)
    assert seen["status"] == discord.Status.online
    assert "2 open trades" in seen["activity"].name


@pytest.mark.parametrize("paused,active,status", [
    (True, True, discord.Status.dnd),
    (False, False, discord.Status.idle),
    (False, True, discord.Status.online),
])
def test_presence_status_keeps_its_three_states(monkeypatch, paused, active, status):
    monkeypatch.setattr(runstate, "is_scan_paused", lambda: paused)
    monkeypatch.setattr(presence, "in_session", lambda: active)
    assert presence._presence_status() == status


def test_session_transition_reads_stats_off_the_loop(monkeypatch, stats):
    sent = []

    class _Ch:
        async def send(self, message, **kwargs):
            sent.append(message)
    monkeypatch.setattr(presence, "_session_was_active", False)
    monkeypatch.setattr(presence, "in_session", lambda: True)
    asyncio.run(presence._check_session_transition(_Ch()))
    assert stats.on_loop == [False] and len(sent) == 1


def _quiet_tick_env(monkeypatch):
    """The scan tick with a scan that finds nothing, so the healthcheck branch runs."""
    hb, posted = [], []

    async def _noop(*args, **kwargs):
        return []

    raw = types.SimpleNamespace(send=_noop)

    async def fake_run_scan(**kwargs):
        return []

    async def capture_healthcheck(channel, text):
        posted.append(text)

    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "123", raising=False)
    monkeypatch.setattr(loops_mod, "bot", types.SimpleNamespace(get_channel=lambda _id: raw),
                        raising=False)
    monkeypatch.setattr(loops_mod, "in_session", lambda: True, raising=False)
    monkeypatch.setattr(runstate, "_write_heartbeat", lambda: hb.append(_on_loop()))
    monkeypatch.setattr(presence, "_check_session_transition", _noop, raising=False)
    monkeypatch.setattr(presence, "_refresh_presence", _noop, raising=False)
    monkeypatch.setattr(presence, "_post_healthcheck", capture_healthcheck, raising=False)
    monkeypatch.setattr(loops_mod, "_refresh_snapshot_safely", lambda: None, raising=False)
    monkeypatch.setattr(loops_mod, "send_then_short", _noop)
    monkeypatch.setattr(loops_mod, "_post_cooldown_note", _noop)
    monkeypatch.setattr(loops_mod.ops_watch, "check_provider_health", _noop)
    monkeypatch.setattr(loops_mod.book_status, "post_book_status", _noop)
    monkeypatch.setattr(scan_engine, "run_scan", fake_run_scan, raising=False)
    return hb, posted


def test_the_quiet_scan_tick_reads_everything_off_the_loop(monkeypatch, stats, paused_reads):
    hb, posted = _quiet_tick_env(monkeypatch)
    asyncio.run(loops_mod._session_scan_tick())
    assert hb == [False]
    assert paused_reads == [False]
    assert stats.on_loop == [False]
    [text] = posted
    assert "2 open trade(s)" in text


def test_log_not_ready_names_each_shortfall(caplog):
    funnel = {"tickers": 4, "scenarios_found": 3, "fully_qualifying": 1,
              "failed_min_confluence": 1, "failed_min_confidence": 2, "awaiting_confirmation": 1}
    with caplog.at_level("INFO", logger=loops_mod.log.name):
        loops_mod._log_not_ready("10:05", funnel)
    [line] = [r.getMessage() for r in caplog.records if r.name == loops_mod.log.name]
    assert ("1 below min strategies, 2 below min confidence, 1 awaiting confirmation — "
            "nothing new to post") in line


def test_log_not_ready_is_silent_without_a_funnel(caplog):
    with caplog.at_level("INFO", logger=loops_mod.log.name):
        loops_mod._log_not_ready("10:05", None)
    assert [r for r in caplog.records if r.name == loops_mod.log.name] == []
```

`_quiet_tick_env` stubs `ops_watch.check_provider_health` and `book_status.post_book_status` (both async, both called after the scan) so the test reaches the healthcheck branch with no DB. If `_run_scan_posting_partial` needs another stub to run with an empty scan, copy it from `tests/commands/test_loops_cooldown.py::_scan_tick_env` (`:43-62`), never from a DB fixture.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_presence_off_loop.py`
Expected: FAIL — `stats.on_loop == [True]` (read on the loop) and `AttributeError: ... '_presence_status'` / `'_log_not_ready'`.

- [ ] **Step 3: Move the presence reads off the loop**

In `presence.py`: `import asyncio`; extract `_presence_status()` from `_refresh_presence`'s `if/elif/else`; `_refresh_presence` becomes `status = await asyncio.to_thread(_presence_status)`, `name = await asyncio.to_thread(_presence_text)`, then the existing `bot.change_presence(...)` inside the existing `try/except Exception` → `log.debug` (handler unchanged). In `_check_session_transition` replace `trade_log.get_stats()["open"]` with `(await asyncio.to_thread(trade_log.get_stats))["open"]`. `_presence_text` itself is unchanged (sync, now only ever run on a worker thread).

- [ ] **Step 4: Split and wrap the scan tick**

In `loops.py`:
- `runstate._write_heartbeat()` → `await asyncio.to_thread(runstate._write_heartbeat)`.
- `if runstate.is_scan_paused():` → `if await asyncio.to_thread(runstate.is_scan_paused):`.
- Move the `not_ready_parts` block (`:301-314`) verbatim into `_log_not_ready(now_str, f)`.
- Move the whole `else:` branch (`:298-329`) into `async _post_quiet_tick(channel, now_str, f)`: the `Session scan complete` INFO line, `_log_not_ready(now_str, f)`, `open_count = (await asyncio.to_thread(trade_log.get_stats))["open"]`, `notices.healthcheck_text(...)`, `await presence._post_healthcheck(channel, healthcheck)`. Keep the long "Healthcheck post" comment with it.
- The tick's `else:` becomes `await _post_quiet_tick(channel, now_str, f)`.

Log text, call order and early returns are unchanged (a refactor never changes behaviour).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_presence_off_loop.py`
Expected: PASS (8 tests)
Run: `python scripts/dev/testrun.py file tests/commands/test_loops_cooldown.py`
Expected: PASS
Run: `python scripts/dev/testrun.py file tests/infra/test_silent_alerts_channel.py`
Expected: PASS
Run: `python scripts/dev/testrun.py file tests/commands/test_healthcheck_hourly.py`
Expected: PASS

- [ ] **Step 6: Complexity check and baseline shrink**

Run: `python -m radon cc -s swingbot/commands/scanning/loops.py swingbot/commands/scanning/presence.py | grep -E "_session_scan_tick|_post_quiet_tick|_log_not_ready|_refresh_presence|_presence_status|_check_session_transition"`
Expected: every score below 15 (`_session_scan_tick` drops from 15 to about 9).
Run: `python scripts/dev/complexity_gate.py`
Expected: one line `improved swingbot.commands.scanning.loops:_session_scan_tick 15 -> ...` or a `gone` line; nothing new or risen.
Run: `python scripts/dev/complexity_gate.py --update`
Expected: the `_session_scan_tick` key leaves `scripts/dev/complexity_baseline.json`; a second `python scripts/dev/complexity_gate.py` reports none new, risen, improved or gone.

- [ ] **Step 7: Commit**

```bash
git add swingbot/commands/scanning/presence.py swingbot/commands/scanning/loops.py scripts/dev/complexity_baseline.json tests/commands/test_presence_off_loop.py
git commit -m "fix(v260): presence, session transition and scan tick read the DB off the event loop"
```

### Task V260-14: `side_connection` caller audit: event-loop callers via `to_thread`

**Model:** sonnet — a source-scan test with a written verdict per module, two one-line `to_thread` wraps, and regression pins; the audit verdicts are made here.

**Files:**
- Create: `tests/infra/test_side_connection_audit.py` (suite `infra`)
- Create: `tests/commands/test_ops_watch_off_loop.py` (suite `discord`)
- Modify: `swingbot/commands/scanning/alerts.py:227` (`_mirror`: `record_feed_post` through `to_thread`)
- Modify: `swingbot/core/scanning/lifecycle_embeds.py:1-5` (`import asyncio`), `:579` (`_send_instruction`: `record_feed_post` through `to_thread`)
- `swingbot/commands/scanning/ops_watch.py`: **no change expected** — `held_price_tick` already runs `_held_tickers`, `_read_held_view` and `_mark_held` through `asyncio.to_thread` (`:440,443,424`, v248); this task pins it. Change it only if Step 2's pins fail.

**Interfaces:**
- Consumes: `side_engine.side_connection()` (V260-10 makes a pool wait raise `sa.exc.TimeoutError` after `MARKETDATA_PG_POOL_TIMEOUT_MS`, 1000 ms, without the 30 s back-off); `ops_watch._STORE_BUSY = (DatabaseUnavailable, sa.exc.TimeoutError)`; `feed_posts.record_feed_post(embed, ticker, kind=None)` (never raises).
- Produces: `tests/infra/test_side_connection_audit.py::AUDIT: dict[str, str]` — every non-test module under `swingbot/` whose source contains `side_connection()` (the definition in `swingbot/core/db/side_engine.py` excluded) mapped to `"to_thread"` or `"sync-only"`, the reason in a comment on its line.

The audit, done at plan time (`git grep -n side_connection -- swingbot`, 2026-12-03):

| Module | Verdict | Why |
|---|---|---|
| `swingbot/commands/scanning/ops_watch.py` | `to_thread` | `held_price_tick` wraps both readers and the marker (v248) |
| `swingbot/core/infra/feed_posts.py` | `to_thread` | `record_feed_post` was called **on the loop** from `alerts._mirror` and `lifecycle_embeds._send_instruction`; this task wraps both |
| `swingbot/admin/api_v1/feed_posts.py`, `swingbot/admin/api_v1/market_updates.py` | `sync-only` | Flask request threads (gunicorn), no event loop |
| `swingbot/admin/events/broker.py` | `sync-only` | `_default_progress_reader` runs on the `db_listener` thread |
| `swingbot/core/marketdata/shared/{budget,counters,layer,tape}.py`, `swingbot/core/marketdata/yf_backoff.py` | `sync-only` | reached through `data`/`router`/`fetch` on scan threads, `_run_bounded` children, and `loops.tape_feed` via `to_thread` |

- [ ] **Step 1: Write the failing tests**

Create `tests/infra/test_side_connection_audit.py`:

```python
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
```

Create `tests/commands/test_ops_watch_off_loop.py`:

```python
"""v260 B3: the held-price watch reads and marks the shared store off the
event loop, and a pool-wait timeout reads as a busy store (tick skipped)."""
import asyncio
import contextlib
import datetime as dt
import threading
from types import SimpleNamespace

import pytest
import sqlalchemy as sa

from swingbot.commands.scanning import notices, ops_watch

NOW = dt.datetime(2026, 12, 3, 15, 0, tzinfo=dt.timezone.utc)


def _on_loop() -> bool:
    return threading.current_thread() is threading.main_thread()


@pytest.fixture
def held(monkeypatch):
    seen: dict[str, list[bool]] = {}

    def rec(name, value):
        def fn(*args, **kwargs):
            seen.setdefault(name, []).append(_on_loop())
            return value
        return fn

    async def post(embed):
        return True
    monkeypatch.setattr(ops_watch.admin_refresh, "refresher_on", lambda: True)
    monkeypatch.setattr(ops_watch, "in_pre_open_window", lambda now: False)
    monkeypatch.setattr(ops_watch.session, "session_state", lambda now: ops_watch._REGULAR)
    monkeypatch.setattr(ops_watch, "_held_tickers", rec("tickers", ["AAPL"]))
    monkeypatch.setattr(ops_watch, "_read_held_view", rec("view", SimpleNamespace()))
    monkeypatch.setattr(ops_watch, "_judge",
                        lambda *a: {"alert": [SimpleNamespace(symbol="AAPL")], "recover": []})
    monkeypatch.setattr(ops_watch, "_mark_held", rec("mark", None))
    monkeypatch.setattr(ops_watch, "held_price_lines", lambda items: ["AAPL"])
    monkeypatch.setattr(notices, "held_price_embed", lambda lines, recovery: object())
    monkeypatch.setattr(ops_watch, "_post", post)
    return seen


def test_held_price_tick_reads_and_marks_off_the_loop(held):
    assert asyncio.run(ops_watch.held_price_tick(NOW)) == {"alert": ["AAPL"], "recover": []}
    assert held == {"tickers": [False], "view": [False], "mark": [False]}


def test_a_busy_store_skips_the_tick_and_marks_nothing(held, monkeypatch):
    monkeypatch.setattr(ops_watch, "_read_held_view", lambda *a: None)
    assert asyncio.run(ops_watch.held_price_tick(NOW)) == {"alert": [], "recover": []}
    assert "mark" not in held


def test_a_pool_wait_timeout_reads_as_a_busy_store(monkeypatch):
    from swingbot.admin import market_values

    @contextlib.contextmanager
    def pool_exhausted():
        raise sa.exc.TimeoutError("QueuePool limit of size 2 overflow 3 reached")
        yield  # pragma: no cover

    monkeypatch.setattr(market_values, "read_quotes", lambda symbols, enqueue, now: {})
    monkeypatch.setattr(market_values, "last_close_fields", lambda blind: {})
    monkeypatch.setattr(ops_watch, "side_connection", pool_exhausted)
    assert ops_watch._read_held_view(["AAPL"], NOW) is None
```

- [ ] **Step 2: Run the tests to verify which fail**

Run: `python scripts/dev/testrun.py file tests/infra/test_side_connection_audit.py`
Expected: the two audit-table tests PASS; the two feed-post tests FAIL with `assert [True] == [False]` (recorded on the loop).
Run: `python scripts/dev/testrun.py file tests/commands/test_ops_watch_off_loop.py`
Expected: PASS (3 tests) — v248 already wraps the watch; these are regression pins. If one fails, wrap the failing call with `asyncio.to_thread` in `held_price_tick` / `_post_verdict` and keep the verdict `to_thread`.

- [ ] **Step 3: Wrap the two feed-post calls**

`alerts.py:227`: `await asyncio.to_thread(record_feed_post, simple_embed, getattr(plan, "ticker", None))` (the module already imports `asyncio`). `lifecycle_embeds.py`: add `import asyncio` to the stdlib imports; `:579`: `await asyncio.to_thread(record_feed_post, embed, plan.ticker)`. Both stay inside their existing `try`; `record_feed_post` never raises, so the send's outcome is unchanged.

- [ ] **Step 4: Check for event-loop callers the module table missed**

Run: `git grep -n "get_current_price\b\|get_current_price_batch\|get_daily_data\|refresh_tape\|read_tape\|record_feed_post\|counters.flush" -- swingbot/commands swingbot/bot_core.py bot.py`
Expected: every hit is inside a sync function, or passed to `asyncio.to_thread` / `_run_bounded` / `run_in_executor`, or is the two wrapped calls above. A direct call inside an `async def` is wrapped with `asyncio.to_thread` in this task, and its file is named in the commit message (and reported to the controller as a ledger-row file addition).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/infra/test_side_connection_audit.py`
Expected: PASS (4 tests)
Run: `python scripts/dev/testrun.py file tests/infra/test_feed_posts_call_sites.py`
Expected: PASS (the recorder fake now runs on a worker thread; its assertions are unchanged)
Run: `python scripts/dev/testrun.py file tests/commands/test_ops_watch_off_loop.py`
Expected: PASS (3 tests)

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s -n C swingbot/commands/scanning/alerts.py swingbot/core/scanning/lifecycle_embeds.py`
Expected: `_mirror` and `_send_instruction` not listed at 15 or more (the wrap adds no branch).

- [ ] **Step 7: Commit**

```bash
git add tests/infra/test_side_connection_audit.py tests/commands/test_ops_watch_off_loop.py swingbot/commands/scanning/alerts.py swingbot/core/scanning/lifecycle_embeds.py
git commit -m "fix(v260): audit side_connection callers; feed posts recorded off the event loop"
```

# Phase B5 — yfinance one-minute fallback

### Task V260-15: Extended-session helper; skip the 1m fallback off-session

**Model:** sonnet — a calendar predicate plus a guard at three entry points against a fixed contract; the one trap (backoff misses off-session) is resolved in this task's text.

**Files:**
- Modify: `swingbot/core/market/session.py` (`EARLY_CLOSE_TAPE_CLOSE` and `is_extended_session_open` beside `is_tape_open`, `:56-78`)
- Modify: `swingbot/core/marketdata/data.py:399-462` (`_yf_quote_details`, `_yf_download_quotes`, `_yf_batch_prices`; new `_log_yf_miss`, `_yf_session_closed`, `_last_closes`)
- Modify: `tests/conftest.py` (one autouse fixture pinning the gate open for every existing test that fakes `yf_safe.download`)
- Create: `tests/market/test_extended_session.py` (suite of `tests/market/`)
- Create: `tests/marketdata/test_yf_fallback_session.py` (suite `market-data`)

**Interfaces:**
- Consumes: `session.now_et`, `session.TAPE_OPEN` (04:00), `session.TAPE_CLOSE` (20:00), `session.is_early_close(d)`, `session.nyse_calendar().is_session(d)`; `yf_backoff.partition`/`record`; `yf_safe.download`.
- Produces (index § Contracts, session / yfinance):
  - `session.EARLY_CLOSE_TAPE_CLOSE = dt.time(17, 0)`.
  - `session.is_extended_session_open(now: dt.datetime | None = None) -> bool` — False on weekends and on non-sessions of `nyse_calendar()`; else `TAPE_OPEN <= et.time() < (EARLY_CLOSE_TAPE_CLOSE if is_early_close(d) else TAPE_CLOSE)`. `is_tape_open` is unchanged (its callers `alpaca_provider.py:83`, `session.py:256` keep the no-early-close rule).
  - `data._log_yf_miss(tickers: list, period: str, session_open: bool) -> None` — one INFO line `yfinance fallback: no 1m data for <tickers> (<period>, session=<open|closed>)`, tickers joined with `", "`; nothing for an empty list.
  - `data._yf_session_closed(tickers: list) -> bool` — True (after one `_log_yf_miss(tickers, "1d", False)`) when `is_extended_session_open()` is False.
  - `data.is_extended_session_open` — imported by name (`from swingbot.core.market.session import is_extended_session_open`), the seam tests patch.
  - `_yf_download_quotes` and `_yf_batch_prices` return `{}` without calling `yf_safe.download` off-session; in session they log once (`session=open`) for the tickers the download left without a bar.

`_yf_quote_details` checks the gate **before** `yf_backoff.partition`: a `{}` from the download is recorded as a miss for every asked ticker (`yf_backoff.record`), so gating only inside `_yf_download_quotes` would push the whole watchlist into backoff overnight. Off-session therefore makes no backoff read and no backoff write. The spec's named side effect: after hours the scan's `old_print_rate` falls because fewer old prints are re-asked; display only, no lookahead (the fallback only ever reads bars already printed).

- [ ] **Step 1: Write the failing tests**

Create `tests/market/test_extended_session.py`:

```python
"""v260 B5: the US extended session (04:00-20:00 ET on NYSE sessions; the
after-hours session ends 17:00 on an early-close day)."""
import datetime as dt

import pytest

from swingbot.core.market import session

ET = session.US_MARKET_TZ


def _et(y, m, d, h, mi=0):
    return dt.datetime(y, m, d, h, mi, tzinfo=ET)


@pytest.mark.parametrize("now,expected", [
    (_et(2026, 12, 2, 3, 59), False),     # Wednesday, before pre-market
    (_et(2026, 12, 2, 4, 0), True),
    (_et(2026, 12, 2, 19, 59), True),
    (_et(2026, 12, 2, 20, 0), False),
    (_et(2026, 12, 5, 12, 0), False),     # Saturday
    (_et(2026, 11, 26, 12, 0), False),    # Thanksgiving, full holiday
    (_et(2026, 12, 25, 12, 0), False),    # Christmas, full holiday
    (_et(2026, 11, 27, 16, 59), True),    # day after Thanksgiving, early close
    (_et(2026, 11, 27, 17, 0), False),
    (_et(2026, 12, 24, 9, 0), True),      # Christmas Eve, early close
    (_et(2026, 12, 24, 18, 0), False),
])
def test_extended_session_window(now, expected):
    assert session.is_extended_session_open(now) is expected


def test_a_utc_instant_is_read_in_new_york_time():
    # 22:00 UTC on 2026-11-27 is 17:00 EST, after an early close's after-hours.
    assert session.is_extended_session_open(dt.datetime(2026, 11, 27, 22, 0, tzinfo=dt.timezone.utc)) is False
    assert session.is_extended_session_open(dt.datetime(2026, 11, 27, 21, 59, tzinfo=dt.timezone.utc)) is True


def test_is_tape_open_keeps_ignoring_early_closes():
    assert session.is_tape_open(_et(2026, 11, 27, 18, 0)) is True
    assert session.EARLY_CLOSE_TAPE_CLOSE == dt.time(17, 0)
```

Create `tests/marketdata/test_yf_fallback_session.py`:

```python
"""v260 B5: the 1m yfinance fallback is not asked outside the US extended
session; each miss is one INFO line of ours."""
import datetime as dt
import logging

import pandas as pd
import pytest

from swingbot.core.market import session
from swingbot.core.marketdata import data, yf_backoff, yf_safe


@pytest.fixture
def downloads(monkeypatch):
    calls = {"tickers": [], "frame": pd.DataFrame()}

    def fake(tickers, **kwargs):
        calls["tickers"].append(tickers)
        return calls["frame"]
    monkeypatch.setattr(yf_safe, "download", fake)
    return calls


def _gate(monkeypatch, is_open: bool):
    monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: is_open)


def _frame(prices: dict) -> pd.DataFrame:
    idx = pd.DatetimeIndex([pd.Timestamp("2026-12-03 15:30", tz="UTC")])
    cols = pd.MultiIndex.from_tuples([(t, "Close") for t in prices])
    return pd.DataFrame([list(prices.values())], index=idx, columns=cols)


def _ours(caplog):
    return [r for r in caplog.records if r.name == data.log.name]


def test_off_session_the_quote_download_is_not_called(monkeypatch, downloads):
    _gate(monkeypatch, False)
    assert data._yf_download_quotes(["AAPL", "MSFT"]) == {}
    assert downloads["tickers"] == []


def test_off_session_the_price_download_is_not_called(monkeypatch, downloads):
    _gate(monkeypatch, False)
    assert data._yf_batch_prices(["AAPL"]) == {}
    assert downloads["tickers"] == []


def test_off_session_quote_details_never_touch_the_backoff(monkeypatch, downloads):
    _gate(monkeypatch, False)
    monkeypatch.setattr(yf_backoff, "partition", lambda t: pytest.fail("backoff read off-session"))
    monkeypatch.setattr(yf_backoff, "record", lambda *a, **k: pytest.fail("backoff write off-session"))
    assert data._yf_quote_details(["AAPL"]) == {}


def test_in_session_the_download_runs(monkeypatch, downloads):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0, "MSFT": 410.0})
    assert data._yf_batch_prices(["AAPL", "MSFT"]) == {"AAPL": 190.0, "MSFT": 410.0}
    assert downloads["tickers"] == ["AAPL MSFT"]


def test_an_off_session_skip_logs_one_info_line(monkeypatch, downloads, caplog):
    _gate(monkeypatch, False)
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._yf_download_quotes(["AAPL", "MSFT"])
    [record] = _ours(caplog)
    assert record.levelno == logging.INFO
    assert record.getMessage() == "yfinance fallback: no 1m data for AAPL, MSFT (1d, session=closed)"


def test_an_in_session_miss_names_only_the_unanswered_tickers(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0})
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        got = data._yf_download_quotes(["AAPL", "MSFT"])
    assert set(got) == {"AAPL"}
    [record] = _ours(caplog)
    assert record.levelno == logging.INFO
    assert record.getMessage() == "yfinance fallback: no 1m data for MSFT (1d, session=open)"


def test_an_empty_in_session_frame_is_one_line_for_every_ticker(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        assert data._yf_batch_prices(["AAPL", "MSFT"]) == {}
    [record] = _ours(caplog)
    assert record.getMessage() == "yfinance fallback: no 1m data for AAPL, MSFT (1d, session=open)"


def test_a_full_answer_logs_nothing(monkeypatch, downloads, caplog):
    _gate(monkeypatch, True)
    downloads["frame"] = _frame({"AAPL": 190.0})
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._yf_batch_prices(["AAPL"])
    assert _ours(caplog) == []


def test_an_early_close_afternoon_after_17_is_closed_end_to_end(monkeypatch, downloads):
    monkeypatch.setattr(data, "is_extended_session_open", session.is_extended_session_open)
    monkeypatch.setattr(session, "now_et",
                        lambda now=None: dt.datetime(2026, 11, 27, 17, 30, tzinfo=session.US_MARKET_TZ))
    assert data._yf_batch_prices(["AAPL"]) == {}
    assert downloads["tickers"] == []


def test_log_yf_miss_with_no_tickers_is_silent(caplog):
    with caplog.at_level(logging.DEBUG, logger=data.log.name):
        data._log_yf_miss([], "1d", True)
    assert _ours(caplog) == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/market/test_extended_session.py`
Expected: FAIL — `AttributeError: module 'swingbot.core.market.session' has no attribute 'is_extended_session_open'`
Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_fallback_session.py`
Expected: FAIL — `AttributeError: ... 'is_extended_session_open'` (monkeypatch `raising=True` on a missing attribute)

- [ ] **Step 3: Add the session helper**

In `session.py`, directly after `is_tape_open`: `EARLY_CLOSE_TAPE_CLOSE = dt.time(17, 0)` and `is_extended_session_open(now=None)` per the contract (`et = now_et(now)`, `d = et.date()`; `et.weekday() >= 5 or not nyse_calendar().is_session(d)` → False). `nyse_calendar` is defined further down the module; it is resolved at call time, so no move is needed. Docstring: the window the yfinance 1m fallback can answer in; holiday- and early-close-aware, unlike `is_tape_open`; the calendar covers sessions through `NYSE_LAST_YEAR_COVERED`.

- [ ] **Step 4: Gate the three fallback entry points in `data.py`**

Add the import and `_log_yf_miss` / `_yf_session_closed` per Interfaces. Then:
- `_yf_quote_details`: first statement `if _yf_session_closed(tickers): return {}` (before `yf_backoff.partition`).
- `_yf_download_quotes`: first statement `if _yf_session_closed(tickers): return {}`. After a download that returned (the two `except` paths unchanged), compute `got` (`{}` for a `None`/empty frame, else today's comprehension), call `_log_yf_miss([t for t in tickers if t not in got], "1d", True)`, return `got`.
- `_yf_batch_prices`: same gate first; move the per-ticker loop into `_last_closes(raw, tickers: list) -> dict` (unchanged rules: last non-NaN `Close` > 0, a missing column skipped); after a download that returned, `out = {} if raw is None or raw.empty else _last_closes(raw, tickers)`, `_log_yf_miss([t for t in tickers if t not in out], "1d", True)`, return `out`.

- [ ] **Step 5: Pin the gate open for the existing download fakes**

About twenty test files fake `yf_safe.download` and reach these functions (`tests/marketdata/test_data.py:388-428`, `test_provider_router.py:244-272`, `test_swallowed_tags_oh12.py:31`, `test_refresh_quote_batch.py:80`, …); with the real gate they would pass or fail by the wall clock. Add to `tests/conftest.py`:

```python
@pytest.fixture(autouse=True)
def _yf_fallback_session_open(monkeypatch):
    """v260 B5: the 1m yfinance fallback is skipped outside the US extended
    session. Tests fake the download and must not depend on the wall clock,
    so the gate reads open unless a test patches it itself."""
    data = sys.modules.get("swingbot.core.marketdata.data")
    if data is not None and hasattr(data, "is_extended_session_open"):
        monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: True)
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/market/test_extended_session.py`
Expected: PASS (13 tests)
Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_fallback_session.py`
Expected: PASS (10 tests)
Run: `python scripts/dev/testrun.py suite market-data`
Expected: `0 failed`, `0 xfailed` (the existing download fakes run with the gate pinned open)

- [ ] **Step 7: Complexity check**

Run: `python -m radon cc -s swingbot/core/marketdata/data.py swingbot/core/market/session.py | grep -E "_yf_|_log_yf_miss|_last_closes|is_extended_session_open"`
Expected: every score below 15.

- [ ] **Step 8: Commit**

```bash
git add swingbot/core/market/session.py swingbot/core/marketdata/data.py tests/conftest.py tests/market/test_extended_session.py tests/marketdata/test_yf_fallback_session.py
git commit -m "fix(v260): skip the yfinance 1m fallback outside the US extended session"
```

### Task V260-16: yfinance noise filter and our one INFO line

**Model:** sonnet — a small `logging.Filter` with an exact two-shape rule taken from the pinned yfinance source, installed once at import, and an end-to-end pin over V260-15's INFO line.

**Files:**
- Create: `swingbot/core/marketdata/yf_log_filter.py`
- Modify: `swingbot/core/marketdata/yf_safe.py:20-30` (import and call `install_yf_noise_filter()` at module import, after `log = ...`)
- `swingbot/core/marketdata/data.py`: **no edit expected** — V260-15's `_log_yf_miss` already is "our one INFO line"; this task's end-to-end test drives `data._yf_download_quotes` and pins it together with the filter. Edit it only if that test fails.
- Create: `tests/marketdata/test_yf_log_filter.py` (suite `market-data`)

**Interfaces:**
- Consumes: `data._yf_download_quotes(tickers)` and `data.is_extended_session_open` (V260-15); `yf_safe.download`.
- Produces (index § Contracts, session / yfinance):
  - `class YfNoiseFilter(logging.Filter)` — `filter(record) -> bool` returns False for exactly two message shapes and True for everything else.
  - `install_yf_noise_filter() -> None` — adds one `YfNoiseFilter` to `logging.getLogger("yfinance")`; a second call adds nothing.

The two shapes, from the pinned yfinance 0.2.66 source (`requirements` pin; `yfinance/exceptions.py:17`, `yfinance/multi.py:185-197`):
1. any message containing `possibly delisted` — `YFPricesMissingError`'s text `"$AAPL: possibly delisted; no price data found  (period=1d)"`, and the per-error summary line `"['AAPL', 'MSFT']: possibly delisted; ..."` that follows the summary header;
2. the failed-downloads header, which begins with a newline: `"\n1 Failed download:"` / `"\n2 Failed downloads:"` — dropped when the message starts with `"\n"` and contains `"Failed download"`.

Every other yfinance record passes, rate limits included (`YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')`), so daily downloads and `yf_safe` keep their visibility. yfinance logs on `logging.getLogger("yfinance")` itself (`utils.get_yf_logger`), and a logger's filters see every record created on it, so one filter there covers both shapes. Read the message with `record.getMessage()`; a record whose `%`-args do not format (`TypeError`/`ValueError`) passes unfiltered (no new `except Exception`).

- [ ] **Step 1: Write the failing tests**

Create `tests/marketdata/test_yf_log_filter.py`:

```python
"""v260 B5: the yfinance logger drops exactly two noise shapes (a missing-price
'possibly delisted' line and the newline-led failed-downloads header); every
other yfinance record passes; a fallback miss is one INFO line of ours."""
import logging

import pandas as pd
import pytest

from swingbot.core.marketdata import data, yf_safe
from swingbot.core.marketdata.yf_log_filter import YfNoiseFilter, install_yf_noise_filter

YF = logging.getLogger("yfinance")


def _record(msg, *args, level=logging.ERROR):
    return logging.LogRecord("yfinance", level, __file__, 1, msg, args, None)


@pytest.mark.parametrize("msg,args", [
    ("$AAPL: possibly delisted; no price data found  (period=1d)", ()),
    ("['AAPL', 'MSFT']: possibly delisted; no price data found  (period=1d)", ()),
    ("\n%.f Failed download%s:", (1, "")),
    ("\n%.f Failed download%s:", (2, "s")),
])
def test_the_two_noise_shapes_are_dropped(msg, args):
    assert YfNoiseFilter().filter(_record(msg, *args)) is False


@pytest.mark.parametrize("msg", [
    "['AAPL']: YFRateLimitError('Too Many Requests. Rate limited. Try after a while.')",
    "1 Failed download:",                       # no leading newline: not the summary shape
    "AAPL: No timezone found, symbol may be delisted",
    "",
])
def test_every_other_yfinance_record_passes(msg):
    assert YfNoiseFilter().filter(_record(msg)) is True


def test_a_record_whose_args_do_not_format_passes():
    assert YfNoiseFilter().filter(_record("%d tickers", "not-a-number")) is True


def test_install_is_idempotent_and_on_the_yfinance_logger():
    install_yf_noise_filter()
    install_yf_noise_filter()
    assert sum(isinstance(f, YfNoiseFilter) for f in YF.filters) == 1


def test_importing_yf_safe_installs_the_filter():
    assert yf_safe is not None
    assert any(isinstance(f, YfNoiseFilter) for f in YF.filters)


def test_a_filtered_line_never_reaches_a_handler(caplog):
    with caplog.at_level(logging.DEBUG):
        YF.error("$AAPL: possibly delisted; no price data found  (period=1d)")
        YF.error("['AAPL']: YFRateLimitError('Too Many Requests.')")
    assert [r.getMessage() for r in caplog.records if r.name == "yfinance"] == [
        "['AAPL']: YFRateLimitError('Too Many Requests.')"]


def test_a_fallback_miss_is_one_info_line_of_ours_and_nothing_at_error(monkeypatch, caplog):
    def noisy_download(tickers, **kwargs):
        YF.error("$AAPL: possibly delisted; no price data found  (period=1d)")
        YF.error("\n%.f Failed download%s:" % (1, ""))
        YF.error("['AAPL']: possibly delisted; no price data found  (period=1d)")
        return pd.DataFrame()
    monkeypatch.setattr(data, "is_extended_session_open", lambda now=None: True)
    monkeypatch.setattr(yf_safe, "download", noisy_download)
    with caplog.at_level(logging.DEBUG):
        assert data._yf_download_quotes(["AAPL"]) == {}
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    ours = [r for r in caplog.records if r.name == data.log.name]
    assert [(r.levelno, r.getMessage()) for r in ours] == [
        (logging.INFO, "yfinance fallback: no 1m data for AAPL (1d, session=open)")]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_log_filter.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.core.marketdata.yf_log_filter'`

- [ ] **Step 3: Create `yf_log_filter.py`**

Module docstring: v260 B5, the two shapes and why (the fallback's misses are logged once by `data._log_yf_miss`; yfinance's own lines buried real errors), and that nothing else is filtered. Constants `_DELISTED = "possibly delisted"`, `_SUMMARY = "Failed download"`. `YfNoiseFilter.filter`: `msg = record.getMessage()` inside `try/except (TypeError, ValueError): return True`; `return not (_DELISTED in msg or (msg.startswith("\n") and _SUMMARY in msg))`. `install_yf_noise_filter()`: `logger = logging.getLogger("yfinance")`; add `YfNoiseFilter()` unless `any(isinstance(f, YfNoiseFilter) for f in logger.filters)`. Imports: `logging` only.

- [ ] **Step 4: Install it at `yf_safe` import**

In `yf_safe.py`: `from swingbot.core.marketdata.yf_log_filter import install_yf_noise_filter` with the other swingbot imports, and `install_yf_noise_filter()` on the line after `log = logging.getLogger(__name__)`. Every yfinance download in the codebase goes through `yf_safe` (its docstring), and `data.py` imports it at `:18`, so the filter is in place before the first download in every process (bot, admin, refresher, spawned scan workers).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_log_filter.py`
Expected: PASS (13 tests)
Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_safe_lock_timeout.py`
Expected: PASS
Run: `python scripts/dev/testrun.py file tests/marketdata/test_yf_fallback_session.py`
Expected: PASS

- [ ] **Step 6: Complexity check**

Run: `python -m radon cc -s swingbot/core/marketdata/yf_log_filter.py`
Expected: every function grade A (well below 15).

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/marketdata/yf_log_filter.py swingbot/core/marketdata/yf_safe.py tests/marketdata/test_yf_log_filter.py
git commit -m "fix(v260): filter yfinance's possibly-delisted and failed-download noise"
```

# Phase R — release and production check

### Task V260-17: Release, production repair, verification and `## Results`

**Model:** sonnet — an operational checklist with exact commands and pass rules; every production change goes through `mirror-prod`, every judgement call to the partner.

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v260-production-bug-sweep-design.md:376-378` (`## Results`)
- Read only: `swingbot/config.py`, `docker-compose.yml` (V261-1 gate), `scripts/ops/repair_hourly_tz.py` (V260-6)
- Scratch (never committed): `<scratchpad>/v260_prod_check.sh`, `<scratchpad>/v260_price_sources.py`

**Interfaces:**
- Consumes: CLI `repair_hourly_tz.py --dry-run|--apply|--purge-bak [--base-dir]` (V260-6, prints counts only); the INFO line `Postgres connection budget %d within 80%% of max_connections %d (%s)` or its WARNING twin (V260-11, logged once at bot start); `yfinance fallback: no 1m data for ... (1d, session=closed)` (V260-15); `price_sources` buckets incl. `cache`, `stale` (V260-8); the CI skip guard step `DB skip guard (<suite>)` (V260-1).
- Produces: the filled `## Results` section of the spec. Nothing else; no code.

Production is the Hetzner VM. **Every** VM command goes through `bash scripts/ops/ssh-hetzner.sh "<cmd>"`. Read-only commands (logs, `docker ps`, the telemetry read) need no asking; the deploy and the repair script's `--apply` / `--purge-bak` are changes and go through the `mirror-prod` skill (the script is already committed, so what is mirrored is the run's output in `## Results`). Do not bump `VERSION.json` here: `/close-out` resolves `bot patch`.

- [ ] **Step 1: Gate on V261-1 (`PROCESS_ROLE` and the compose lines)**

Run on `main`:
```bash
git grep -n "^PROCESS_ROLE = " swingbot/config.py
git grep -c "SWINGBOT_CONTAINER" docker-compose.yml
```
Expected: one `PROCESS_ROLE = ` line and a count of `3`.
If either is missing, **stop** and ask the partner with `AskUserQuestion` (one question):
- "Implement V261-1 alone first (Recommended)" — a self-contained haiku task in `docs/superpowers/plans/2026-12-03-v261-event-logging_1-writer-core.md`; without it the admin and refresher size their side pools like `bot` and the budget check never runs (index § Handoff).
- "Release v260 now without it" — every container sizes like `bot` `(2, 3)` and no startup budget check runs; record that in `## Results`.
Do not continue until the partner answers.

- [ ] **Step 2: Confirm the branch is complete and CI is green**

Run: `grep -n "^### Task" docs/superpowers/plans/2026-12-03-v260-production-bug-sweep_*.md` and `git log --oneline main..HEAD` in the v260 worktree.
Expected: a commit for every task V260-1..V260-16 (V260-2 may have several, each naming its test).
Run: `gh run list --workflow deploy.yml --branch "$(git branch --show-current)" --limit 1 --json databaseId,conclusion,headSha`
Expected: `conclusion` `success` on the worktree's `HEAD` sha. If the newest run is older than `HEAD`, dispatch one (`gh workflow run deploy.yml --ref "$(git branch --show-current)"`) and watch it (`gh run watch <id>`).
Run: `gh run view <id> --log | grep -E "DB skip guard|database skips"`
Expected: every suite's guard step passed and printed its count line (no URL in it).

- [ ] **Step 3: Merge, push, watch the pipeline**

Use the `worktree-lifecycle` skill to merge the v260 branch into `main` (check for concurrent sessions first), then `git push origin main`. Watch the `deploy.yml` run on `main` until it ends (`gh run watch <id>`); a red job is fixed with a scoped commit and pushed again until green (`working-conventions.md` § Pipeline watch). The CI row of the production table is read from this run.

- [ ] **Step 4: Deploy**

Run the `/deploy` skill (one release, `bot` patch, all three containers). Afterwards note `DEPLOY_AT` = the UTC ISO time the deploy finished (e.g. `2026-12-04T09:10:00+00:00`) and read the start line:
```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && grep -h 'Postgres connection budget' logs/*.log | tail -1"
```
Expected: one line from this deploy's bot start, INFO `within 80%` (a WARNING `exceeds 80%` is not a stop: record it and raise it with the partner after Step 7). `SINCE` = the first 19 characters of that line (the log's asctime, `YYYY-MM-DD HH:MM:SS`).

- [ ] **Step 5: Repair the hourly files on the VM (through `mirror-prod`)**

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/repair_hourly_tz.py --dry-run"
```
Expected: a count of non-UTC intraday files (the DST-straddling hourly files; non-zero on today's production). Then, under `mirror-prod`:
```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/repair_hourly_tz.py --apply"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/repair_hourly_tz.py --dry-run"
```
Expected: `--apply` reports the same count repaired; the second `--dry-run` reports `0`. Keep both outputs for `## Results`. The `.bak` files stay until Step 8.

- [ ] **Step 6: Read-only production check after one full US session**

Wait until one full NYSE session (04:00-20:00 ET) has run on the new release. Write `<scratchpad>/v260_prod_check.sh`:

```bash
#!/usr/bin/env bash
s="$1"  # v260 production check: log counts since $1 (asctime "YYYY-MM-DD HH:MM:SS")
count() {  # lines at/after $s containing every given substring
  awk -v s="$s" -v a="$1" -v b="${2:-}" \
    '/^[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] / && substr($0,1,19) >= s && index($0,a) && index($0,b)' \
    logs/*.log | wc -l
}
echo "unparseable index:            $(count 'unparseable index')"
echo "discord DELETE 429:           $(count 'DELETE ' 'responded with 429')"
echo "gateway cannot keep up:       $(count 'keep up, shard')"
echo "QueuePool limit:              $(count 'QueuePool limit')"
echo "possibly delisted:            $(count 'possibly delisted')"
echo "YFPricesMissingError:         $(count 'YFPricesMissingError')"
echo "our off-session fallback skip: $(count 'yfinance fallback: no 1m data' 'session=closed')"
echo "live-price lines (last 20):"
awk -v s="$s" '/^[0-9][0-9][0-9][0-9]-/ && substr($0,1,19) >= s && /Live-price fetch complete/' logs/bot.log \
  | tail -20 | sed -E 's/^(.{16}).*: ([0-9]+)\/([0-9]+) ticker.*/\1 resolved=\2 asked=\3/'
```

and `<scratchpad>/v260_price_sources.py`:

```python
"""v260 production check: price_sources per scan since argv[1] (UTC ISO)."""
import collections
import sys

from swingbot.core.scanning import telemetry

since = sys.argv[1]
rows = [r for r in telemetry.recent_scan_telemetry(2000) if str(r.get("at", "")) >= since]
total = collections.Counter()
for row in rows:
    total.update(row.get("price_sources") or {})
print(f"{len(rows)} scans since {since}; price_sources total: {dict(total)}")
for row in rows[-20:]:
    print(row["at"][:16], row.get("price_sources"))
```

Run:
```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && bash -s '$SINCE'" < "<scratchpad>/v260_prod_check.sh"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - '$DEPLOY_AT'" < "<scratchpad>/v260_price_sources.py"
```

Pass rules (spec § Verification on production):

| Check | Pass |
|---|---|
| `unparseable index` | 0 |
| `price_sources` | mostly `cache` / `alpaca`; per scan, `none` within ±2 of the live-price misses (`asked - resolved` on the matching `Live-price fetch complete` line, paired by time) |
| `discord DELETE 429` | 0 |
| `gateway cannot keep up` | ≤ 2 per 6 days (was 15): after one session record the count so far; re-run the same script at `DEPLOY_AT` + 6 days for the verdict |
| `QueuePool limit` | 0 |
| `possibly delisted` / `YFPricesMissingError` | 0 (the filter drops them everywhere; the off-session skip line shows the gate working) |
| CI | the Step 3 run: DB-backed suites report passes, every skip guard step green |

A failed row is not fixed here: stop, run the `prod-incident` skill on it, and ask the partner (`AskUserQuestion`) before Step 8.

- [ ] **Step 7: Fill `## Results` in the spec**

Replace `_Filled after the production check._` with: the release (`bot` version from `VERSION.json` after `/close-out`, or "pending close-out"), `DEPLOY_AT`, the V261-1 gate outcome (Step 1), the budget line (Step 4), the repair counts (dry-run, apply, second dry-run), then the check table with three columns — check, measured value (and the exact command from Step 6), pass/fail — and a dated line for the 6-day `cannot keep up` re-check (its result is appended when it runs). Never paste a URL, credential or `.env` value. Commit on `main`:

```bash
git add docs/superpowers/specs/2026-12-02-v260-production-bug-sweep-design.md
git commit -m "docs(v260): production check results"
```

- [ ] **Step 8: Purge the `.bak` files (through `mirror-prod`)**

Only when the `unparseable index` row passed and the partner raised nothing on the hourly frames:
```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/repair_hourly_tz.py --purge-bak"
```
Expected: the count of `.csv.bak` files deleted equals Step 5's repaired count. Append that line to `## Results` and commit:

```bash
git add docs/superpowers/specs/2026-12-02-v260-production-bug-sweep-design.md
git commit -m "docs(v260): hourly repair backups purged"
```

- [ ] **Step 9: Six-day re-check**

At `DEPLOY_AT` + 6 days, re-run the Step 6 log script with the same `SINCE`; record the `gateway cannot keep up` count and its verdict in `## Results` and commit (`docs(v260): six-day gateway check`). Then the plan is ready for `/close-out` (`bot` patch).

