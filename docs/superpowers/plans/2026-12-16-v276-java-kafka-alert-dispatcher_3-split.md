# v276 — Java 25 + Kafka alert dispatcher, part 3: the prepare/send split

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-9..V276-11. Each Discord sender is cut at its `send` into a
`prepare_*` half (what the relay may run), one `send_post` (the only place a
message goes to Discord, where nonces, the delay banner and the shadow
collector are applied) and an `after_*_post` half (what the result consumer
may run). In `python` mode the three halves run back to back, so V276-8's
golden (`tests/commands/delivery_characterisation.json`) must pass
**unchanged** after every task here; no task edits the golden.

All three tasks are written against merged v273 (`_phase`, `_gates(plan,
posted)`, `_stale_outcome`, `_routing`, `_full_stages`, `_note_full`,
`_recovered_marks`, `REHOLD`, `REHOLD_UPDATES`, `SIMPLE_DONE_AT`,
`alert_outbox.FULL_PENDING`, `alerts._emit_simple_posted`,
`alerts._signal_clock`, `stages=` on `_post_alert`/`_deliver_alert`). A name
V276-0 recorded differently in `## Handoff` is used as recorded.

Two rules every task keeps:

- `swingbot/core/` imports `swingbot.commands.scanning.prepared_posts`
  **inside functions only**: `swingbot/commands/scanning/__init__.py` imports
  `alerts`, `commands` and `loops`, so a module-top import would drag the
  bot into every process that imports core.
- Swallowed-error tags use an area `TAG_RE` accepts
  (`scan|marketdata|earnings|runstate|ops|infra`,
  `tests/infra/test_swallowed_ratchet.py:45`). The index's
  `dispatch.<module>.<function>` shape fails that test, so this part tags
  `ops.<name>`, like its neighbour `ops.alert_mirror_mark`.

Every task verifies with `python scripts/dev/testrun.py file <test>`; no task
runs the full suite. The controller commits; the commit steps name the files
and message only.

# Phase 3 — The prepare/send split

### Task V276-9: `prepared_posts`: the prepared-post values, the delivery context and `send_post`

**Model:** sonnet — a new value module with one async send and a `ContextVar`, fully pinned by its tests; no existing behaviour moves yet.

**Files:**
- Create: `swingbot/commands/scanning/prepared_posts.py`
- Create: `tests/commands/test_prepared_posts.py` (suite `discord`)

V276-9b moves the alert senders onto this module. The ledger row's
`alerts.py` symbols are delivered there (`SPLIT: V276-9 -> V276-9b`).

**Interfaces:**
- Consumes: `swingbot.core.infra.silent_channel.SilentChannel`, `silence`.
- Produces (ledger, final):
  - `ROLES = ("mirror", "full", "single")`, `PHASES = ("single", "simple", "full")` (envelope phases), `SILENT_FLAG = 4096`, `DELAY_BANNER = "⚠ Delayed {minutes} min — re-check the entry before placing the order"`.
  - `MessageRef(channel_id: int, message_id: int)`: a NamedTuple with an `id` property (= `message_id`). It stands in for the `discord.Message` the senders used to return; `.id` is all any caller reads (`alert_delivery.send_alert_event`, the tests).
  - `PreparedPost(role, channel, channel_id: int, kwargs: dict, after=None, attachment_path=None, already_posted_message_id=None)` (dataclass). `kwargs` never holds `file` or `nonce`; the file is built from `attachment_path` at send time, because a `discord.File` is single-use.
  - `Prepared(event: dict, phase: str, posts: list[PreparedPost], plan=None)` (dataclass); `phase` is one of `PHASES`.
  - `Sent(post, ref: MessageRef, acked_at: float)` (NamedTuple; `acked_at` is epoch seconds, `time.time()` when `send` returned).
  - `nonce_for(event_id, role) -> str`; `is_silent(post) -> bool`; `delay_banner(minutes) -> str`; `channel_id_of(channel) -> int` (the channel's int `id`, else 0; test fakes have none).
  - `DeliveryContext(event_id, use_nonces=False, banner=None, sent=None)` (dataclass); `delivery_context(**fields)` (context manager over a `ContextVar`, yields the context); `current() -> DeliveryContext | None`.
  - `async send_post(post) -> Sent`: the one Discord send. Under a context it adds `nonce` (with `use_nonces` and a non-empty `event_id`), puts the banner as the first content line, and appends the `Sent` to `sent` when that is a list. It raises `RuntimeError("missing_message_id")` when Discord returns no id. It never runs `post.after`; the caller does.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_prepared_posts.py`:

```python
"""v276: prepared posts, the delivery context and send_post (spec § Python side,
§ Fencing rule 3). No pytest-asyncio here -- coroutines run with asyncio.run()."""
import asyncio
import types

import pytest

from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.infra.silent_channel import silence


class Chan:
    def __init__(self, channel_id=42, message_id=777):
        self.id, self.sent, self._message_id = channel_id, [], message_id

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return types.SimpleNamespace(id=self._message_id)


def _post(chan=None, **over):
    fields = dict(role="full", channel=chan or Chan(), channel_id=42,
                  kwargs={"embed": "E", "content": "AAPL long"})
    fields.update(over)
    return pp.PreparedPost(**fields)


@pytest.fixture
def clock(monkeypatch):
    monkeypatch.setattr(pp.time, "time", lambda: 1234.5)


def test_the_constants():
    assert pp.ROLES == ("mirror", "full", "single")
    assert pp.PHASES == ("single", "simple", "full")
    assert pp.SILENT_FLAG == 4096
    assert pp.delay_banner(7) == "⚠ Delayed 7 min — re-check the entry before placing the order"


def test_the_nonce_is_sha1_of_event_and_role_cut_to_25():
    assert pp.nonce_for("E1", "mirror") == "aa0c34e760b68fe732d58ae59"
    assert pp.nonce_for("E1", "full") == "2c134aab40457a3e23e47459d"
    assert pp.nonce_for("E1", "single") == "5dbb54ac0704ae83056ab9fa2"


@pytest.mark.parametrize("kwargs, wrap, silent", [
    ({"silent": True}, False, True), ({"silent": False}, False, False),
    ({}, False, False), ({"silent": False}, True, True), ({}, True, True)])
def test_silence_is_the_flag_or_the_silenced_channel(kwargs, wrap, silent):
    chan = Chan()
    assert pp.is_silent(_post(silence(chan) if wrap else chan, kwargs=kwargs)) is silent


def test_channel_id_of_reads_an_int_id_only():
    assert pp.channel_id_of(Chan(channel_id=9)) == 9
    assert pp.channel_id_of(silence(Chan(channel_id=9))) == 9
    assert pp.channel_id_of(types.SimpleNamespace()) == 0
    assert pp.channel_id_of(types.SimpleNamespace(id="9")) == 0
    assert pp.channel_id_of(types.SimpleNamespace(id=True)) == 0


def test_outside_a_context_the_kwargs_go_out_as_built(clock):
    chan = Chan()
    sent = asyncio.run(pp.send_post(_post(chan)))
    assert chan.sent == [{"embed": "E", "content": "AAPL long"}]
    assert sent.ref == pp.MessageRef(42, 777) and sent.ref.id == 777
    assert sent.acked_at == 1234.5
    assert pp.current() is None


def test_the_file_is_built_at_send_time_and_never_stored(tmp_path):
    chart = tmp_path / "AAPL_2w.png"
    chart.write_bytes(b"png")
    chan = Chan()
    post = _post(chan, attachment_path=str(chart))
    asyncio.run(pp.send_post(post))
    asyncio.run(pp.send_post(post))                  # a retry gets a fresh File
    assert [sent["file"].filename for sent in chan.sent] == ["AAPL_2w.png"] * 2
    assert chan.sent[0]["file"] is not chan.sent[1]["file"]
    assert "file" not in post.kwargs


@pytest.mark.parametrize("use_nonces", [True, False])
def test_the_nonce_rides_only_when_asked(use_nonces):
    chan = Chan()
    with pp.delivery_context(event_id="E1", use_nonces=use_nonces):
        asyncio.run(pp.send_post(_post(chan)))
    assert chan.sent[0].get("nonce") == (pp.nonce_for("E1", "full") if use_nonces else None)


def test_no_event_id_means_no_nonce():
    chan = Chan()
    with pp.delivery_context(event_id=None, use_nonces=True):
        asyncio.run(pp.send_post(_post(chan)))
    assert "nonce" not in chan.sent[0]


@pytest.mark.parametrize("content, shown", [
    ("AAPL long", "BANNER\nAAPL long"), (None, "BANNER")])
def test_the_banner_is_the_first_content_line(content, shown):
    chan = Chan()
    kwargs = {"embed": "E"} if content is None else {"embed": "E", "content": content}
    post = _post(chan, kwargs=kwargs)
    with pp.delivery_context(event_id="E1", banner="BANNER"):
        asyncio.run(pp.send_post(post))
    assert chan.sent[0]["content"] == shown
    assert "nonce" not in chan.sent[0]
    assert post.kwargs == kwargs                     # the prepared post is not mutated


def test_the_collector_gets_every_sent_in_order_and_the_context_resets(clock):
    collected = []
    with pp.delivery_context(event_id="E1", sent=collected) as ctx:
        assert pp.current() is ctx
        first = asyncio.run(pp.send_post(_post(role="mirror")))
        second = asyncio.run(pp.send_post(_post()))
    assert collected == [first, second]
    assert pp.current() is None


def test_the_context_reaches_a_task_started_inside_it():
    async def inner():
        return pp.current().event_id

    async def outer():
        return await asyncio.wait_for(inner(), timeout=1)

    with pp.delivery_context(event_id="E9"):
        assert asyncio.run(outer()) == "E9"


def test_send_post_never_runs_the_after_hook():
    ran = []

    async def after(ref, acked_at):
        ran.append(ref)

    asyncio.run(pp.send_post(_post(after=after)))
    assert ran == []


@pytest.mark.parametrize("message", [None, types.SimpleNamespace(),
                                     types.SimpleNamespace(id=None), types.SimpleNamespace(id="")])
def test_a_send_without_a_message_id_is_not_success(message):
    chan = Chan()

    async def send(**kwargs):
        return message

    chan.send = send
    collected = []
    with pp.delivery_context(event_id="E1", sent=collected):
        with pytest.raises(RuntimeError, match="missing_message_id"):
            asyncio.run(pp.send_post(_post(chan)))
    assert collected == []
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_prepared_posts.py`
Expected: FAIL at collection: `ImportError: cannot import name 'prepared_posts' from 'swingbot.commands.scanning'`.

- [ ] **Step 3: Create `swingbot/commands/scanning/prepared_posts.py`**

Module docstring: the v276 prepare/send split (spec § Python side, § Fencing rule 3). The context is a `ContextVar` (index Handoff 8), so no gate signature changes; `asyncio.wait_for` and `ensure_future` copy it into their task, and the `sent` list is shared by reference. Imports: `contextlib`, `contextvars`, `hashlib`, `os`, `time`, `dataclasses.dataclass`, `typing` (`Any`, `Awaitable`, `Callable`, `NamedTuple`), `discord`, and `SilentChannel` from `swingbot.core.infra.silent_channel`. **Nothing from `swingbot.commands`**: core imports this module lazily, and it must stay a leaf.

The constants, `MessageRef`, `Sent`, `PreparedPost`, `Prepared` and `DeliveryContext` are exactly as in Interfaces (`Prepared.posts` is a required field; `DeliveryContext.sent` defaults to None). The helpers whose bodies the tests do not fully fix:

```python
def nonce_for(event_id: str, role: str) -> str:
    return hashlib.sha1(f"{event_id}:{role}".encode("utf-8")).hexdigest()[:25]


def is_silent(post: PreparedPost) -> bool:
    """The flag Discord will see: the post's own `silent`, or a channel that
    forces it (the alerts channel is a SilentChannel)."""
    return post.kwargs.get("silent") is True or isinstance(post.channel, SilentChannel)


_CURRENT: contextvars.ContextVar["DeliveryContext | None"] = contextvars.ContextVar(
    "v276_delivery_context", default=None)


@contextlib.contextmanager
def delivery_context(**fields):
    context = DeliveryContext(**fields)
    token = _CURRENT.set(context)
    try:
        yield context
    finally:
        _CURRENT.reset(token)
```

`send_post(post)`: copy `post.kwargs`. When `attachment_path` is set, add `file=discord.File(path, filename=os.path.basename(path))`. Apply the context through a helper `_with_context(kwargs, post, context) -> dict`: the banner gives `banner if not content else f"{banner}\n{content}"`, and the nonce `nonce_for(context.event_id, post.role)` is added only with `use_nonces` and a non-empty `event_id`. Await `post.channel.send(**kwargs)` and read `getattr(message, "id", None)`. When that is None or `str(...)` is blank, raise `RuntimeError("missing_message_id")`. Otherwise build `Sent(post, MessageRef(post.channel_id, int(message_id)), time.time())`, append it to `context.sent` when that is not None, and return it. Call `time.time()` through the module so tests can patch `pp.time.time`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_prepared_posts.py`
Expected: PASS.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`send_post` ≤ 4, `_with_context` ≤ 5).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/prepared_posts.py tests/commands/test_prepared_posts.py
git commit -m "feat(v276): prepared posts, delivery context and the one send_post"
```

### Task V276-9b: `alerts.py` senders on the split: `prepare_*`, `after_*_post`, `acked_at`

**Model:** sonnet — a behaviour-preserving refactor of two senders onto V276-9's module, pinned by V276-8's golden and its two re-aimed mutation checks.

**Files:**
- Modify: `swingbot/commands/scanning/alerts.py` (imports; `_signal_clock`, `_emit_alert_posted`, `_mirror`, `_post_alert`, the `_deliver_alert` docstring and annotation; new `prepare_mirror`, `after_mirror_post`, `prepare_alert_post`, `after_alert_post`, `_bind_view`)
- Modify: `tests/commands/test_prepared_posts.py` (append the alerts-half tests)
- Modify: `tests/commands/test_alert_delivery.py` (the four `_emit_alert_posted` fakes take `acked_at`; `quiet`'s bot gains `add_view`)
- Modify: every other `_emit_alert_posted` fake that `git grep -n "_emit_alert_posted" tests` finds (v273's `tests/commands/test_latency_events_v273.py` among them)
- Modify: `tests/commands/test_delivery_characterisation.py` (the two mutation tests re-aimed at the split, per part 2 Handoff; the golden JSON is not touched)

**Interfaces:**
- Consumes: V276-9 `prepared_posts` (`PreparedPost`, `MessageRef`, `send_post`, `channel_id_of`); V276-8 `tests/commands/delivery_capture.py` and its golden; v273 `alerts._signal_clock(plan, analysed_at)`, `_emit_alert_posted(plan, *, analysed_at=None, stages=None)`, `stages=` on `_post_alert` / `_deliver_alert`; `alerts.bot` (`swingbot.bot_core.bot`).
- Produces (ledger, final):
  - `alerts.prepare_mirror(simple_channel, simple_embed, plan) -> PreparedPost | None` (role `mirror`; None with no channel or no embed).
  - `async alerts.after_mirror_post(plan, message_ref, acked_at, *, embed, channel) -> None`: `log_posted`, then `record_feed_post`.
  - `alerts.prepare_alert_post(send_to, embed, chart_path, plan, mirrored: bool, view_cls, *, record_post=False, analysed_at=None, stages=None) -> PreparedPost` (role `full`).
  - `async alerts.after_alert_post(plan, message_ref, acked_at, *, embed, channel, view, record_post, analysed_at, stages) -> None`: `log_posted`, then `_emit_alert_posted(acked_at=)`, then `bot.add_view(view, message_id=)`, then `cooldown.record(plan, "posted")`.
  - `alerts._emit_alert_posted(plan, *, analysed_at=None, stages=None, acked_at: float | None = None)`: `signal_to_post_s` = `acked_at` − stamp (`time.time()` when `acked_at` is None).
  - `_post_alert` / `_deliver_alert` return the `MessageRef` (or None, as before).

`view.message = msg` goes. `PlanActionView` never reads `self.message`:
`views.py:365` only initialises it, and the `on_timeout` at `views.py:535`
belongs to another view, one that has a timeout. The bind is wrapped because
`Client.add_view` raises on a non-`View` or a non-persistent view. A post
Discord already accepted must never turn into a failure the drain would
re-post.

- [ ] **Step 1: Write the failing tests**

Append to `tests/commands/test_prepared_posts.py` (add `import logging` and `alerts` to its imports: `from swingbot.commands.scanning import alerts, prepared_posts as pp`):

```python
# --- the alerts.py halves (V276-9b) ----------------------------------------------

@pytest.fixture
def hooks(monkeypatch):
    calls = []
    monkeypatch.setattr(alerts, "log_posted", lambda embed, ticker, channel: calls.append(
        ("log_posted", embed, ticker)))
    monkeypatch.setattr(alerts, "record_feed_post", lambda embed, ticker: calls.append(
        ("feed", embed, ticker)))
    monkeypatch.setattr(alerts, "_emit_alert_posted", lambda plan, **kw: calls.append(
        ("emit", kw)))
    monkeypatch.setattr(alerts.cooldown, "record", lambda plan, outcome: calls.append(
        ("cooldown", outcome)))
    monkeypatch.setattr(alerts.ui, "push_kwargs", lambda embed, **kw: {"embed": embed, **kw})
    monkeypatch.setattr(alerts, "bot", types.SimpleNamespace(
        add_view=lambda view, *, message_id=None: calls.append(("bind", message_id))),
        raising=False)
    return calls


class View:
    def __init__(self, plan_id, author_id=None):
        self.plan_id = plan_id


PLAN = types.SimpleNamespace(plan_id="p-AAPL", ticker="AAPL", horizon_key="2w",
                             direction="bullish")


@pytest.mark.parametrize("channel, embed", [(None, "M"), (Chan(), None), (Chan(), "")])
def test_no_mirror_is_prepared_without_a_channel_or_an_embed(channel, embed):
    assert alerts.prepare_mirror(channel, embed, PLAN) is None


def test_preparing_sends_nothing_and_runs_no_hook(hooks):
    chan, simple = Chan(), Chan(channel_id=9)
    mirror = alerts.prepare_mirror(simple, "M", None)
    full = alerts.prepare_alert_post(chan, "F", "/charts/AAPL_2w.png", PLAN, True, View,
                                     record_post=True, analysed_at=1000.0)
    assert (mirror.role, mirror.channel_id, pp.is_silent(mirror)) == ("mirror", 9, False)
    assert (full.role, full.channel_id, pp.is_silent(full)) == ("full", 42, True)
    assert full.attachment_path == "/charts/AAPL_2w.png"
    assert isinstance(full.kwargs["view"], View) and "file" not in full.kwargs
    assert chan.sent == simple.sent == [] and hooks == []


def test_a_plan_less_alert_has_no_view_and_no_chart(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", "", None, False, View)
    assert "view" not in post.kwargs and post.attachment_path is None


def test_an_unmirrored_post_on_the_trades_channel_is_still_silent(hooks):
    post = alerts.prepare_alert_post(silence(Chan()), "F", None, PLAN, False, View)
    assert post.kwargs["silent"] is False and pp.is_silent(post) is True


def test_the_mirror_hooks_run_after_the_send(hooks):
    post = alerts.prepare_mirror(Chan(), "M", PLAN)
    asyncio.run(post.after(pp.MessageRef(9, 5), 1234.5))
    assert hooks == [("log_posted", "M", "AAPL"), ("feed", "M", "AAPL")]


def test_the_full_hooks_run_in_todays_order_with_the_ack_time(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View, record_post=True,
                                     analysed_at=1000.0)
    asyncio.run(post.after(pp.MessageRef(42, 777), 1234.5))
    assert hooks == [("log_posted", "F", "AAPL"),
                     ("emit", {"analysed_at": 1000.0, "acked_at": 1234.5}),
                     ("bind", 777), ("cooldown", "posted")]


def test_stages_reach_the_emitter_only_when_given(hooks):
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View,
                                     stages={"fallback": False})
    asyncio.run(post.after(pp.MessageRef(42, 777), 1.0))
    assert ("emit", {"analysed_at": None, "acked_at": 1.0,
                     "stages": {"fallback": False}}) in hooks


def test_a_failed_bind_never_fails_the_landed_post(hooks, monkeypatch, caplog):
    def refuse(view, *, message_id=None):
        raise TypeError("not a View")

    monkeypatch.setattr(alerts.bot, "add_view", refuse)
    post = alerts.prepare_alert_post(Chan(), "F", None, PLAN, True, View, record_post=True)
    with caplog.at_level(logging.WARNING):
        asyncio.run(post.after(pp.MessageRef(42, 777), 1.0))
    assert hooks[-1] == ("cooldown", "posted")
    assert any("not bound" in record.getMessage() for record in caplog.records)


def test_post_alert_returns_the_ref_and_runs_the_hooks_once(hooks):
    chan = Chan()
    ref = asyncio.run(alerts._post_alert(chan, "F", None, PLAN, False, View))
    assert ref == pp.MessageRef(42, 777) and ref.id == 777
    assert [name for name, *_ in hooks] == ["log_posted", "emit", "bind"]
    assert chan.sent[0]["silent"] is False and "nonce" not in chan.sent[0]


def test_the_python_path_feeds_the_shadow_collector(hooks):
    simple, main, collected = Chan(channel_id=9, message_id=5), Chan(), []
    with pp.delivery_context(event_id="E1", sent=collected):
        asyncio.run(alerts._deliver_alert(
            main, ("F", None, PLAN, "M"), simple_channel=simple, firehose_channel=None,
            firehose_id="", route_by_confidence=False, apply_cooldown=False))
    assert [(s.post.role, s.ref) for s in collected] == [
        ("mirror", pp.MessageRef(9, 5)), ("full", pp.MessageRef(42, 777))]


def test_signal_to_post_runs_to_the_discord_ack(monkeypatch):
    emitted = []
    monkeypatch.setattr(alerts.events, "emit", lambda name, **fields: emitted.append(fields))
    monkeypatch.setattr(alerts.scan_events, "seconds_since_scan_start", lambda now=None: 1.0)
    monkeypatch.setattr(alerts.time, "time", lambda: 9999.0)
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0, acked_at=1004.5)
    alerts._emit_alert_posted(PLAN, analysed_at=1000.0)
    assert [fields["signal_to_post_s"] for fields in emitted] == [4.5, 8999.0]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_prepared_posts.py`
Expected: FAIL: `AttributeError: module 'swingbot.commands.scanning.alerts' has no attribute 'prepare_mirror'` (and `prepare_alert_post`). The V276-9 tests still pass.

- [ ] **Step 3: Split the senders in `swingbot/commands/scanning/alerts.py`**

1. Imports: add `import functools`; change `from . import cooldown` to `from . import cooldown, prepared_posts`, and add `from .prepared_posts import MessageRef, PreparedPost, channel_id_of`.
2. `_signal_clock(plan, analysed_at, now: float | None = None)`: `raw = (time.time() if now is None else now) - at`. Nothing else changes.
3. `_emit_alert_posted(plan, *, analysed_at=None, stages=None, acked_at: float | None = None)` passes `now=acked_at` to `_signal_clock`. Add to the docstring: `acked_at (v276) is the Discord ack, so signal_to_post_s keeps measuring signal -> ack when the dispatcher sends the post.`
4. Replace `_mirror`. Keep its one `except Exception` handler and log line exactly as they are, so the swallowed ratchet's untagged count does not move:

```python
def prepare_mirror(simple_channel, simple_embed, plan) -> PreparedPost | None:
    """v276: the mirror's send, built and not sent; None when nothing posts."""
    if simple_channel is None or not simple_embed:
        return None
    return PreparedPost(
        role="mirror", channel=simple_channel, channel_id=channel_id_of(simple_channel),
        kwargs=ui.push_kwargs(simple_embed, view=_ticket_view(simple_embed, plan)),
        after=functools.partial(after_mirror_post, plan, embed=simple_embed,
                                channel=simple_channel))


async def after_mirror_post(plan, message_ref, acked_at, *, embed, channel) -> None:
    """v276: what follows the mirror's ack (the result consumer may run it)."""
    log_posted(embed, getattr(plan, "ticker", None), channel)
    # v227: the site speaks it
    await asyncio.to_thread(record_feed_post, embed, getattr(plan, "ticker", None))


async def _mirror(simple_channel, simple_embed, plan) -> bool:
    """Post the simple-channel mirror with its content line; True once it
    landed. A failure never costs the real alert -- it keeps its ping."""
    if simple_channel is None or not simple_embed:
        return False
    try:
        post = prepare_mirror(simple_channel, simple_embed, plan)
        sent = await prepared_posts.send_post(post)
        await post.after(sent.ref, sent.acked_at)
    except Exception as exc:
        ...   # today's log.warning(...) and `return False`, unchanged
    return True
```

5. Replace `_post_alert` with `prepare_alert_post`, `after_alert_post`, `_bind_view` and a short `_post_alert`:

```python
def prepare_alert_post(send_to, embed, chart_path, plan, mirrored: bool, view_cls, *,
                       record_post: bool = False, analysed_at: float | None = None,
                       stages: dict | None = None) -> PreparedPost:
    """v276: one full alert's send, built and not sent: content line, plan
    buttons, silent=True only once the mirror landed (the alerts channel
    forces it regardless). The chart rides as `attachment_path`."""
    view = view_cls(plan.plan_id, author_id=None) if plan is not None else None
    kwargs = {**ui.push_kwargs(embed), "silent": mirrored}
    if view is not None:
        kwargs["view"] = view
    return PreparedPost(
        role="full", channel=send_to, channel_id=channel_id_of(send_to), kwargs=kwargs,
        attachment_path=chart_path or None,
        after=functools.partial(after_alert_post, plan, embed=embed, channel=send_to,
                                view=view, record_post=record_post,
                                analysed_at=analysed_at, stages=stages))


async def after_alert_post(plan, message_ref, acked_at, *, embed, channel, view,
                           record_post, analysed_at, stages) -> None:
    """v276: what follows the full alert's ack, in today's order."""
    log_posted(embed, getattr(plan, "ticker", None), channel)
    emitted = {"analysed_at": analysed_at, "acked_at": acked_at}
    if stages is not None:
        emitted["stages"] = stages
    _emit_alert_posted(plan, **emitted)   # v261; v273 stages; v276 ack time
    if view is not None:
        _bind_view(view, message_ref.message_id)
    if record_post and plan is not None:
        await asyncio.to_thread(cooldown.record, plan, "posted")
```

`_bind_view(view, message_id: int) -> None` calls `bot.add_view(view, message_id=message_id)` inside a `try`. On `Exception` it calls `swallowed(log, "ops.alert_view_bind", exc, "plan panel for message %s not bound; its buttons still route by custom_id", message_id, level=logging.WARNING)`. `_post_alert` keeps its signature (`stages` included). It builds the post with `prepare_alert_post`, then runs `sent = await prepared_posts.send_post(post)` and `await post.after(sent.ref, sent.acked_at)`, and returns `sent.ref`. Its return annotation becomes `MessageRef`, and its docstring says so. Both senders reach `send_post` through the module (`prepared_posts.send_post`), so a test can patch it.

6. `_deliver_alert`: annotation `-> "MessageRef | None"`; "Returns the full alert's message" becomes "Returns the full alert's MessageRef (`.id` is the message id)". No logic changes.

- [ ] **Step 4: Update the emitter fakes and re-aim the mutation checks**

In `tests/commands/test_alert_delivery.py`, the four fakes (in `quiet` and in the tests at :73, :84 and :132) become `lambda plan, analysed_at=None, acked_at=None: ...`, with the same bodies. `quiet`'s bot becomes `types.SimpleNamespace(get_channel=lambda _id: None, add_view=lambda view, *, message_id=None: None)`. Run `git grep -n "_emit_alert_posted" tests` and give every other fake an `acked_at=None` keyword (or `**kw`) the same way. Calls of the real function need no edit.

In `tests/commands/test_delivery_characterisation.py`, import `prepared_posts` beside `alerts` and re-aim the two mutants at the split. Everything after the patch lines, and the golden, stays byte-identical:

```python
def test_a_full_alert_that_loses_its_silence_fails_the_golden(monkeypatch):
    original = alerts.prepare_alert_post

    def loud(send_to, embed, chart_path, plan, mirrored, *rest, **kwargs):
        return original(send_to, embed, chart_path, plan, False, *rest, **kwargs)

    monkeypatch.setattr(alerts, "prepare_alert_post", loud)
    # the trace / expected assertions below are unchanged


def test_posting_the_full_alert_before_the_mirror_fails_the_golden(monkeypatch):
    original_post, pending = alerts._post_alert, []

    async def late_mirror(simple_channel, simple_embed, plan):
        pending.append(alerts.prepare_mirror(simple_channel, simple_embed, plan))
        return True

    async def post_then_mirror(*args, **kwargs):
        ref = await original_post(*args, **kwargs)
        for post in pending:
            sent = await prepared_posts.send_post(post)
            await post.after(sent.ref, sent.acked_at)
        return ref

    monkeypatch.setattr(alerts, "_mirror", late_mirror)
    monkeypatch.setattr(alerts, "_post_alert", post_then_mirror)
    # the trace assertions below are unchanged
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_prepared_posts.py`
Expected: PASS.
Run: `python scripts/dev/testrun.py file tests/commands/test_delivery_characterisation.py`
Expected: PASS, both mutation tests included. Then `git diff --exit-code tests/commands/delivery_characterisation.json` exits 0: the golden did not move.
Run `python scripts/dev/testrun.py file <path>` on each of these. Expected: PASS for every one:
`tests/commands/test_alert_delivery.py`, `tests/commands/test_alert_delivery_retry.py`, `tests/commands/test_alert_delivery_simple_first.py`, `tests/commands/test_alert_delivery_full_phase.py`, `tests/commands/test_alert_delivery_recovery.py`, `tests/commands/test_latency_events.py`, `tests/commands/test_latency_events_v263.py`, `tests/commands/test_latency_events_v273.py`, `tests/infra/test_feed_posts_call_sites.py`, `tests/infra/test_posted_log.py`, `tests/infra/test_side_connection_audit.py`, `tests/scanning/test_feed_buttons_attach.py`, `tests/scanning/test_alert_outbox.py`, `tests/infra/test_swallowed_ratchet.py`.
`tests/commands/test_latency_events.py` posts through the real bot with a stub view. Its bind is swallowed (a WARNING) and its assertions are unchanged.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (each new alerts helper ≤ 3; `_post_alert` drops to 1).

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/alerts.py tests/commands/test_prepared_posts.py \
        tests/commands/test_alert_delivery.py tests/commands/test_delivery_characterisation.py
# plus every other test file Step 4's grep changed
git commit -m "refactor(v276): alert senders run prepare, send_post and after-post hooks"
```

### Task V276-10: `prepare_alert_event`: the gates, then the phase's posts, without sending

**Model:** opus — re-derives the three v273 phases, the recovery branch and the mirror/silence rules as data, and a mistake here posts a loud or doubled alert in `java` mode only, where the golden cannot see it.

**Files:**
- Modify: `swingbot/commands/scanning/alert_delivery.py` (imports; new `ENVELOPE_PHASE`, `envelope_phase`, `prepare_alert_event` and the helpers below; `_recover_simple` shares its log line through `_log_recovered`)
- Create: `tests/commands/test_alert_prepare.py` (suite `discord`)

**Interfaces:**
- Consumes: V276-9 `prepared_posts.Prepared`, `PreparedPost`, `send_post`, `is_silent`; V276-9b `alerts.prepare_mirror`, `alerts.prepare_alert_post`; V276-8 `delivery_capture` (`_Trace`, `CaptureChannel`, `CaptureBot`, `_patch`, `_row`, `ALERT_CASES`, `MAIN_ID`, `golden()`); v273 `_phase`, `_gates(plan, posted)`, `_stale_outcome`, `_routing(bot, simple_channel)`, `_full_stages(payload, *, now)`, `_note_full`, `_recovered_marks`, `REHOLD`, `REHOLD_UPDATES`, `SIMPLE_DONE_AT`, `alert_outbox.FULL_PENDING`, `alerts._emit_simple_posted`; existing `_alert_tuple`, `_resolve_channel`, `_load_plan`, `_IN_FLIGHT`, `MIRROR_POSTED`, `alerts._destination`, `alerts._simple_alert_channel`.
- Produces (ledger, final):
  - `alert_delivery.ENVELOPE_PHASE = {"two_phase": "single", "simple": "simple", "full_after_simple": "full"}`.
  - `alert_delivery.envelope_phase(payload: dict) -> str`.
  - `async alert_delivery.prepare_alert_event(bot, event: dict, *, gates: bool = True) -> Prepared | str`. The str is the sentinel `send_alert_event` would have returned without posting: `HELD`, `STALE`, or `REHOLD` (with `event[REHOLD_UPDATES]` set) for the two v273 cases that post nothing (a simple phase with no mirror to post, and a recovered simple post whose full part is still pending). `gates=False` (the result consumer) skips the in-flight check, the cooldown reads and every record, and rebuilds the posts and their `after` hooks from the stored row.

What `prepare_alert_event` builds, per envelope phase (each matches `send_alert_event`'s python path, which V276-8's golden pins):

| Phase | Posts | Silence of the full post | `after` |
|---|---|---|---|
| `single` (v273 `two_phase`) | `mirror` (omitted once `MIRROR_POSTED` is truthy, unless it holds a message id, then echoed through `already_posted_message_id`), then `full` | `MIRROR_POSTED` truthy, or a mirror is in the envelope (Java stops at the first failed post, so a silent full alert never goes out alone) | mirror: `after_mirror_post`; full: `after_alert_post` with `record_post=True` |
| `simple` | `mirror` only; no target-channel lookup (v273's simple phase never resolves it) | — | `after_mirror_post`, then `cooldown.record(plan, "posted")`, then `alerts._emit_simple_posted` (v273 `_simple_post` order) |
| `full` (v273 `full_after_simple`) | `full` only, no simple channel | `MIRROR_POSTED` truthy | `after_alert_post` with `record_post=False` and `stages=_full_stages(...)` |

A message id in `MIRROR_POSTED` is a decimal string, which V276-17 stores from
a `partial` result. Python's own mark stays `True`, and `True` is never an id.
In `python` mode a truthy value of either kind still means "mirror landed"
(`bool(payload.get(MIRROR_POSTED))`, unchanged).

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_alert_prepare.py`:

```python
"""v276: prepare_alert_event -- the alert gates, then the phase's posts, without a
send. Prepare + send_post + after must replay V276-8's golden for every v273 phase.
No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import types

import pytest

from swingbot.commands.scanning import alert_delivery as ad
from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.planning.plan_types import PlanStatus
from swingbot.core.scanning.alert_outbox import FULL_PENDING
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery
from tests.commands import delivery_capture as cap
from tests.commands.test_alert_delivery import _plan


def _run(coro):
    return asyncio.run(coro)


def _setup(case, monkeypatch):
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    main = cap.CaptureChannel("main", cap.MAIN_ID, trace, ids)
    simple = (None if case == "two_phase_no_simple_channel"
              else cap.CaptureChannel("simple", 9, trace, ids))
    bot = cap.CaptureBot({cap.MAIN_ID: main}, trace)
    cap._patch(monkeypatch, case, trace, bot, simple)
    return trace, bot


async def _send_all(prepared):
    for post in prepared.posts:
        sent = await pp.send_post(post)
        if post.after is not None:
            await post.after(sent.ref, sent.acked_at)


def test_the_phase_map():
    assert ad.ENVELOPE_PHASE == {"two_phase": "single", "simple": "simple",
                                 "full_after_simple": "full"}
    assert ad.envelope_phase({}) == "single"
    assert ad.envelope_phase({FULL_PENDING: True}) == "simple"
    assert ad.envelope_phase({FULL_PENDING: False, ad.SIMPLE_DONE_AT: 1.0}) == "full"


@pytest.mark.parametrize("case", cap.ALERT_CASES)
def test_prepare_send_and_after_replay_the_golden(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    prepared = _run(ad.prepare_alert_event(bot, cap._row(case)))
    assert isinstance(prepared, pp.Prepared) and trace == []   # nothing sent, no hook ran
    _run(_send_all(prepared))
    expected = [entry for entry in cap.golden()[case]
                if entry[1] != "mark_mirror" and not entry[1].startswith("repo.")]
    assert trace == expected


@pytest.mark.parametrize("case, phase, roles, silent", [
    ("two_phase", "single", ["mirror", "full"], [False, True]),
    ("two_phase_mirror_landed", "single", ["full"], [True]),
    ("two_phase_no_simple_channel", "single", ["full"], [True]),   # the trades channel
    ("simple", "simple", ["mirror"], [False]),
    ("full_after_simple", "full", ["full"], [True]),
])
def test_each_phase_prepares_its_posts(case, phase, roles, silent, monkeypatch):
    _trace, bot = _setup(case, monkeypatch)
    row = cap._row(case)
    prepared = _run(ad.prepare_alert_event(bot, row))
    assert (prepared.phase, ad.envelope_phase(row["payload"])) == (phase, phase)
    assert [post.role for post in prepared.posts] == roles
    assert [pp.is_silent(post) for post in prepared.posts] == silent
    assert prepared.plan.plan_id == "p-AAPL" and prepared.event is row
    assert all(post.already_posted_message_id is None for post in prepared.posts)


def test_a_mirror_id_from_a_partial_result_is_echoed(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    row = cap._row("two_phase")
    row["payload"][ad.MIRROR_POSTED] = "123456789012345678"
    mirror, full = _run(ad.prepare_alert_event(bot, row)).posts
    assert (mirror.role, mirror.already_posted_message_id) == ("mirror", "123456789012345678")
    assert pp.is_silent(full)


def test_the_simple_phase_never_resolves_the_target_channel(monkeypatch):
    _trace, bot = _setup("simple", monkeypatch)
    row = cap._row("simple")
    row["target_channel_id"] = "not-a-channel"
    assert [post.role for post in _run(ad.prepare_alert_event(bot, row)).posts] == ["mirror"]


def test_already_posted_is_held_and_records_nothing(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    assert _run(ad.prepare_alert_event(bot, cap._row("two_phase"))) == ad.HELD
    assert trace == []


def test_a_cooldown_hold_records_suppressed(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "suppressed", lambda plan: True)
    assert _run(ad.prepare_alert_event(bot, cap._row("two_phase"))) == ad.HELD
    assert [entry[1] for entry in trace] == ["cooldown.record"]


@pytest.mark.parametrize("case", ["two_phase", "full_after_simple"])
def test_an_ended_plan_is_stale(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    ended = types.SimpleNamespace(**vars(_plan("AAPL")), status=PlanStatus.CLOSED)
    monkeypatch.setattr(ad, "_load_plan", lambda plan_id: ended)
    assert _run(ad.prepare_alert_event(bot, cap._row(case))) == ad.STALE
    assert trace == []


def test_a_missing_plan_is_blocked_and_one_in_flight_backs_off(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    ad._IN_FLIGHT.add("p-AAPL")
    try:
        with pytest.raises(RuntimeError, match="alert_in_flight"):
            _run(ad.prepare_alert_event(bot, cap._row("two_phase")))
    finally:
        ad._IN_FLIGHT.discard("p-AAPL")
    monkeypatch.setattr(ad, "_load_plan", lambda plan_id: None)
    with pytest.raises(BlockedDelivery, match="malformed_payload"):
        _run(ad.prepare_alert_event(bot, cap._row("two_phase")))


def test_a_simple_phase_with_nothing_to_post_reholds_as_today(monkeypatch):
    trace, bot = _setup("two_phase_no_simple_channel", monkeypatch)   # no simple channel
    monkeypatch.setattr(ad.time, "time", lambda: 5000.0)
    row = cap._row("simple")
    assert _run(ad.prepare_alert_event(bot, row)) == ad.REHOLD
    assert row[ad.REHOLD_UPDATES] == {ad.SIMPLE_DONE_AT: 5000.0}
    assert [entry[1] for entry in trace] == ["cooldown.record"]
    assert _run(ad.prepare_alert_event(bot, cap._row("simple"), gates=False)).posts == []


def test_a_recovered_simple_post_reholds_while_the_full_part_is_pending(monkeypatch):
    trace, bot = _setup("simple", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    row = cap._row("simple")
    assert _run(ad.prepare_alert_event(bot, row)) == ad.REHOLD
    assert set(row[ad.REHOLD_UPDATES]) == {ad.SIMPLE_DONE_AT, ad.MIRROR_POSTED}
    assert trace == []


def test_a_recovered_simple_post_prepares_the_landed_full_part(monkeypatch):
    _trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    row = cap._row("two_phase")
    row["payload"][FULL_PENDING] = False
    prepared = _run(ad.prepare_alert_event(bot, row))
    assert (prepared.phase, [post.role for post in prepared.posts]) == ("full", ["full"])
    assert pp.is_silent(prepared.posts[0])
    assert ad.SIMPLE_DONE_AT in prepared.event["payload"]
    assert ad.SIMPLE_DONE_AT not in row["payload"]            # the stored row is not touched


def test_the_result_path_rebuilds_past_every_gate(monkeypatch):
    trace, bot = _setup("two_phase", monkeypatch)
    monkeypatch.setattr(ad.cooldown, "already_posted", lambda plan: True)
    monkeypatch.setattr(ad.cooldown, "suppressed", lambda plan: pytest.fail("suppressed read"))
    ad._IN_FLIGHT.add("p-AAPL")
    try:
        prepared = _run(ad.prepare_alert_event(bot, cap._row("two_phase"), gates=False))
    finally:
        ad._IN_FLIGHT.discard("p-AAPL")
    assert [post.role for post in prepared.posts] == ["mirror", "full"]
    assert trace == []


@pytest.mark.parametrize("gates, noted", [(True, 1), (False, 0)])
def test_the_full_phase_logs_its_note_only_when_gated(gates, noted, monkeypatch):
    _trace, bot = _setup("full_after_simple", monkeypatch)
    seen = []
    monkeypatch.setattr(ad, "_note_full", lambda plan, stages: seen.append(stages))
    _run(ad.prepare_alert_event(bot, cap._row("full_after_simple"), gates=gates))
    assert len(seen) == noted
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_prepare.py`
Expected: FAIL: `AttributeError: module 'swingbot.commands.scanning.alert_delivery' has no attribute 'ENVELOPE_PHASE'` (and `prepare_alert_event` in every other test).

- [ ] **Step 3: Implement `prepare_alert_event` in `swingbot/commands/scanning/alert_delivery.py`**

1. Imports: add `import dataclasses` (and `import time` if v273 did not add it), and `from .prepared_posts import Prepared`.
2. Module docstring, a new bullet: `- v276: prepare_alert_event runs the same gates and builds the phase's posts without sending them (the Kafka relay publishes them; the result consumer rebuilds them with gates=False to run their after-post hooks).`
3. After `_phase` (v273), add `ENVELOPE_PHASE` and `envelope_phase(payload) -> str` (`ENVELOPE_PHASE[_phase(payload)]`).
4. Extract the warning line of `_recover_simple` into `_log_recovered(plan) -> None` and call it from `_recover_simple`; its text does not change.
5. Add, after `_recover_simple`:

```python
def _echoed_mirror(payload: dict) -> str | None:
    """A mirror message id a `partial` result stored (V276-17); Python's own True is none."""
    value = payload.get(MIRROR_POSTED)
    return value if isinstance(value, str) and value.isdecimal() else None


def _two_phase_posts(bot, destination, event: dict, plan) -> list:
    from swingbot.commands.views import PlanActionView

    payload = event["payload"]
    embed, chart, plan, simple_embed = _alert_tuple(payload, plan)
    routing = _routing(bot, alerts._simple_alert_channel())
    send_to = alerts._destination(destination, routing["firehose_channel"],
                                  routing["firehose_id"], plan, True)
    landed, echoed = bool(payload.get(MIRROR_POSTED)), _echoed_mirror(payload)
    mirror = None
    if echoed or not landed:
        mirror = alerts.prepare_mirror(routing["simple_channel"], simple_embed, plan)
    if mirror is not None and echoed:
        mirror = dataclasses.replace(mirror, already_posted_message_id=echoed)
    full = alerts.prepare_alert_post(send_to, embed, chart, plan, landed or mirror is not None,
                                     PlanActionView, record_post=True,
                                     analysed_at=payload.get("analysed_at"))
    return [post for post in (mirror, full) if post is not None]


async def _after_simple(plan, analysed_at, mirror_after, message_ref, acked_at) -> None:
    """The simple phase's bookkeeping after its ack, in `_simple_post`'s order."""
    await mirror_after(message_ref, acked_at)
    await asyncio.to_thread(cooldown.record, plan, "posted")
    alerts._emit_simple_posted(plan, analysed_at=analysed_at)


def _simple_posts(event: dict, plan) -> list:
    payload = event["payload"]
    mirror = alerts.prepare_mirror(alerts._simple_alert_channel(),
                                   embed_from_doc(payload.get("simple_embed")), plan)
    if mirror is None:
        return []
    return [dataclasses.replace(mirror, after=functools.partial(
        _after_simple, plan, payload.get("analysed_at"), mirror.after))]


def _full_posts(bot, destination, event: dict, plan, stages: dict) -> list:
    from swingbot.commands.views import PlanActionView

    payload = event["payload"]
    embed, chart, _plan, _simple = _alert_tuple(payload, plan)
    routing = _routing(bot, None)
    send_to = alerts._destination(destination, routing["firehose_channel"],
                                  routing["firehose_id"], plan, True)
    return [alerts.prepare_alert_post(send_to, embed, chart, plan,
                                      bool(payload.get(MIRROR_POSTED)), PlanActionView,
                                      analysed_at=payload.get("analysed_at"), stages=stages)]
```

6. Then the assembly and the gates:

```python
async def _prepared(bot, event: dict, plan, *, note: bool) -> Prepared:
    """The row's posts for its envelope phase. The full phase computes its stages
    (and logs its note when gated) before the channel lookup, as the python path does."""
    phase = envelope_phase(event["payload"])
    if phase == "simple":
        return Prepared(event=event, phase=phase, posts=_simple_posts(event, plan), plan=plan)
    stages = None
    if phase == "full":
        stages = _full_stages(event["payload"], now=time.time())
        if note:
            _note_full(plan, stages)
    destination = await _resolve_channel(bot, event)
    posts = (_full_posts(bot, destination, event, plan, stages) if phase == "full"
             else _two_phase_posts(bot, destination, event, plan))
    return Prepared(event=event, phase=phase, posts=posts, plan=plan)


async def _nothing_to_post(event: dict, plan) -> str:
    """A simple phase with no simple channel or embed: the python path posts
    nothing, records 'posted' and re-holds with `simple_done_at` only."""
    await asyncio.to_thread(cooldown.record, plan, "posted")
    event[REHOLD_UPDATES] = {SIMPLE_DONE_AT: time.time()}
    return REHOLD


async def _prepare_recovered(bot, event: dict, plan):
    """`_recover_simple` without the send: re-hold, or prepare the landed full part."""
    _log_recovered(plan)
    marks = _recovered_marks(event["payload"])
    if event["payload"].get(FULL_PENDING) is True:
        event[REHOLD_UPDATES] = marks
        return REHOLD
    recovered = {**event, "payload": {**event["payload"], **marks}}
    return _stale_outcome(plan) or await _prepared(bot, recovered, plan, note=True)


async def _prepare_gated(bot, event: dict, plan):
    payload = event["payload"]
    if _phase(payload) == "full_after_simple":
        return _stale_outcome(plan) or await _prepared(bot, event, plan, note=True)
    posted = await asyncio.to_thread(cooldown.already_posted, plan)
    if posted and FULL_PENDING in payload:
        return await _prepare_recovered(bot, event, plan)
    gate = await _gates(plan, posted)
    if gate is not None:
        return gate
    prepared = await _prepared(bot, event, plan, note=True)
    if prepared.phase == "simple" and not prepared.posts:
        return await _nothing_to_post(event, plan)
    return prepared


async def prepare_alert_event(bot, event: dict, *, gates: bool = True) -> "Prepared | str":
    """v276: `send_alert_event` up to, and not including, the send. A str is
    the sentinel the python path would have returned (HELD, STALE, REHOLD
    with REHOLD_UPDATES set). gates=False (the result consumer) skips the
    in-flight check, the cooldown reads and every record."""
    plan = await asyncio.to_thread(_load_plan, event["payload"]["plan_id"])
    if plan is None:
        raise BlockedDelivery("malformed_payload")
    if not gates:
        return await _prepared(bot, event, plan, note=False)
    if plan.plan_id in _IN_FLIGHT:
        raise RuntimeError("alert_in_flight")
    return await _prepare_gated(bot, event, plan)
```

`send_alert_event` and every v273 helper keep their behaviour; only `_recover_simple`'s log line moves into `_log_recovered`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_prepare.py`
Expected: PASS.
Run `python scripts/dev/testrun.py file <path>` on each of these. Expected: PASS for every one: `tests/commands/test_delivery_characterisation.py`, `tests/commands/test_alert_delivery.py`, `tests/commands/test_alert_delivery_retry.py`, `tests/commands/test_alert_delivery_simple_first.py`, `tests/commands/test_alert_delivery_full_phase.py`, `tests/commands/test_alert_delivery_recovery.py`.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`_prepare_gated` 6, `_two_phase_posts` 6, `_prepared` 5, the rest ≤ 3).

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py tests/commands/test_alert_prepare.py
git commit -m "feat(v276): prepare_alert_event builds a row's posts and gates without sending"
```

### Task V276-11: Lifecycle split and `prepare_event`

**Model:** sonnet — one sender cut at its send with its error mapping kept, and a two-branch dispatcher, both pinned by the golden's five lifecycle cases.

**Files:**
- Modify: `swingbot/core/scanning/lifecycle_notifications.py` (new `prepare_lifecycle_notification`, `_notice_channel`; `send_lifecycle_notification` becomes prepare + `send_post`)
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (imports; new `prepare_event`)
- Create: `tests/commands/test_lifecycle_prepare.py` (suite `discord`)

**Interfaces:**
- Consumes: V276-9 `prepared_posts.PreparedPost`, `Prepared`, `send_post`, `delivery_context`, `nonce_for`, `MessageRef`; V276-10 `alert_delivery.prepare_alert_event(bot, event, *, gates=True)`; V276-7's `_prune` cutoff in `lifecycle_delivery.py` (already merged: this task edits the same file after it); V276-8 `delivery_capture` (`_Trace`, `CaptureChannel`, `CaptureBot`, `_patch`, `_row`, `LIFECYCLE_CASES`, `NOTICE_ID`, `STATUS_ID`, `golden()`).
- Produces (ledger, final):
  - `async lifecycle_notifications.prepare_lifecycle_notification(bot, event: dict) -> PreparedPost`: role `single`, `after=None` (the sender has no post-send bookkeeping, so none is invented; brief Traps), `channel_id` = `_channel_id(event)`, `kwargs = ui.push_kwargs(embed)`. It raises exactly what today's sender raises before its send: `BlockedDelivery` `malformed_payload` / `destination_unresolved` / `channel_unavailable` / `permission_denied` (with `retry_after`).
  - `send_lifecycle_notification(bot, event) -> str` is prepare + `send_post`, with the same errors: a `Forbidden` / `NotFound` from the send maps as today, and a missing id is `RuntimeError("missing_message_id")`.
  - `async lifecycle_delivery.prepare_event(bot, event: dict, *, gates: bool = True) -> Prepared | str`: an `alert` row goes to `prepare_alert_event(bot, event, gates=gates)`; any other kind is `Prepared(event, "single", [post])`. A lifecycle notice has no gate, so `gates` does not change it.

`lifecycle_notifications.py` lives in `swingbot/core/` and imports
`prepared_posts` **inside the two functions** (this part's header rule). A
test pins that importing it does not import `swingbot.commands`.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_lifecycle_prepare.py`:

```python
"""v276: the lifecycle sender split (prepare + send_post) and prepare_event, the
relay's and the result consumer's one entry point for any claimed row.
No pytest-asyncio in this repo -- coroutines run with asyncio.run()."""
import asyncio
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import lifecycle_delivery
from swingbot.commands.scanning import prepared_posts as pp
from swingbot.core.scanning import lifecycle_notifications as notices
from tests.commands import delivery_capture as cap
from tests.scanning.test_lifecycle_notifications import event

ROOT = Path(__file__).resolve().parents[2]


def _run(coro):
    return asyncio.run(coro)


def _setup(case, monkeypatch):
    trace, ids = cap._Trace(), iter(range(900001, 900100))
    notice_channels = {cid: cap.CaptureChannel("lifecycle", cid, trace, ids)
                       for cid in (cap.NOTICE_ID, cap.STATUS_ID)}
    bot = cap.CaptureBot(notice_channels, trace)
    cap._patch(monkeypatch, case, trace, bot, None)
    return trace, bot


@pytest.fixture
def history(monkeypatch):
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_HISTORY_ID", "999")


@pytest.mark.parametrize("case", cap.LIFECYCLE_CASES)
def test_prepare_then_send_replays_the_golden(case, monkeypatch):
    trace, bot = _setup(case, monkeypatch)
    prepared = _run(lifecycle_delivery.prepare_event(bot, cap._row(case)))
    assert isinstance(prepared, pp.Prepared) and prepared.phase == "single"
    [post] = prepared.posts
    assert (post.role, post.after, post.attachment_path) == ("single", None, None)
    assert trace == []                                   # nothing sent yet
    _run(pp.send_post(post))
    assert trace == [entry for entry in cap.golden()[case] if not entry[1].startswith("repo.")]


@pytest.mark.parametrize("case", cap.LIFECYCLE_CASES)
def test_a_notice_prepares_the_same_with_or_without_gates(case, monkeypatch):
    _trace, bot = _setup(case, monkeypatch)
    gated = _run(lifecycle_delivery.prepare_event(bot, cap._row(case)))
    ungated = _run(lifecycle_delivery.prepare_event(bot, cap._row(case), gates=False))
    assert cap.normalise_send(gated.posts[0].kwargs) == cap.normalise_send(ungated.posts[0].kwargs)
    assert gated.posts[0].channel_id == ungated.posts[0].channel_id


@pytest.mark.parametrize("gates", [True, False])
def test_an_alert_row_goes_to_prepare_alert_event(gates, monkeypatch):
    seen = []

    async def prepare(bot, row, *, gates=True):
        seen.append((row["event_id"], gates))
        return "held"

    monkeypatch.setattr(lifecycle_delivery, "prepare_alert_event", prepare)
    row = {"event_id": "E1", "kind": "alert", "payload": {}}
    assert _run(lifecycle_delivery.prepare_event(object(), row, gates=gates)) == "held"
    assert seen == [("E1", gates)]


def test_the_notice_post_carries_its_frozen_channel(history):
    channel = SimpleNamespace(send=AsyncMock())
    bot = SimpleNamespace(get_channel=Mock(return_value=channel), fetch_channel=AsyncMock())
    post = _run(notices.prepare_lifecycle_notification(bot, event()))
    assert (post.role, post.channel, post.channel_id) == ("single", channel, 5)
    assert post.kwargs["content"] == post.kwargs["embed"].push_text
    assert "view" not in post.kwargs and "silent" not in post.kwargs
    channel.send.assert_not_awaited()


@pytest.mark.parametrize("channel_id", [None, "", "abc", "0"])
def test_an_unresolved_destination_is_blocked_before_any_lookup(channel_id):
    notice = event()
    notice["target_channel_id"] = channel_id
    bot = SimpleNamespace(get_channel=Mock())
    with pytest.raises(notices.BlockedDelivery, match="destination_unresolved"):
        _run(notices.prepare_lifecycle_notification(bot, notice))
    bot.get_channel.assert_not_called()


@pytest.mark.parametrize("error_type, code, status", [
    (discord.Forbidden, "permission_denied", 403), (discord.NotFound, "channel_unavailable", 404)])
def test_a_refused_channel_lookup_is_blocked_with_its_retry_hint(error_type, code, status):
    error = error_type(SimpleNamespace(status=status, reason="hidden"), "private detail")
    error.retry_after = 1200
    bot = SimpleNamespace(get_channel=lambda value: None, fetch_channel=AsyncMock(side_effect=error))
    with pytest.raises(notices.BlockedDelivery) as caught:
        _run(notices.prepare_lifecycle_notification(bot, event()))
    assert (caught.value.code, caught.value.retry_after) == (code, 1200)


@pytest.mark.parametrize("channel", [None, SimpleNamespace()])
def test_a_channel_that_cannot_send_is_blocked(channel):
    bot = SimpleNamespace(get_channel=lambda value: None, fetch_channel=AsyncMock(return_value=channel))
    with pytest.raises(notices.BlockedDelivery, match="channel_unavailable"):
        _run(notices.prepare_lifecycle_notification(bot, event()))


def test_a_malformed_notice_is_blocked_before_any_lookup():
    notice = event()
    notice["payload"]["new_status"] = None
    bot = SimpleNamespace(get_channel=Mock())
    with pytest.raises(notices.BlockedDelivery, match="malformed_payload"):
        _run(notices.prepare_lifecycle_notification(bot, notice))
    bot.get_channel.assert_not_called()


def test_a_handed_off_notice_is_sent_with_its_nonce_and_collected(history):
    channel = SimpleNamespace(send=AsyncMock(return_value=SimpleNamespace(id=123)))
    bot = SimpleNamespace(get_channel=Mock(return_value=channel), fetch_channel=AsyncMock())
    collected = []
    with pp.delivery_context(event_id="E7", use_nonces=True, sent=collected):
        assert _run(notices.send_lifecycle_notification(bot, event())) == "123"
    assert channel.send.call_args.kwargs["nonce"] == pp.nonce_for("E7", "single")
    assert [(sent.post.role, sent.ref) for sent in collected] == [("single", pp.MessageRef(5, 123))]


def test_a_refused_send_is_still_mapped(history):
    error = discord.Forbidden(SimpleNamespace(status=403, reason="hidden"), "private detail")
    channel = SimpleNamespace(send=AsyncMock(side_effect=error))
    bot = SimpleNamespace(get_channel=lambda value: channel)
    with pytest.raises(notices.BlockedDelivery, match="permission_denied"):
        _run(notices.send_lifecycle_notification(bot, event()))


def test_core_does_not_import_the_command_layer():
    code = ("import sys, swingbot.core.scanning.lifecycle_notifications; "
            "print('swingbot.commands' in sys.modules)")
    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True,
                            text=True, timeout=60, check=True)
    assert result.stdout.strip() == "False"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_prepare.py`
Expected: FAIL: `AttributeError: module 'swingbot.commands.scanning.lifecycle_delivery' has no attribute 'prepare_event'`, and `... lifecycle_notifications' has no attribute 'prepare_lifecycle_notification'`. `test_core_does_not_import_the_command_layer` passes already.

- [ ] **Step 3: Split `swingbot/core/scanning/lifecycle_notifications.py`**

Replace `send_lifecycle_notification` (lines 107-124) with:

```python
async def _notice_channel(bot, channel_id: int):
    """The notice's channel, or the BlockedDelivery today's sender raised."""
    try:
        channel = bot.get_channel(channel_id)
        if channel is None:
            channel = await bot.fetch_channel(channel_id)
    except discord.Forbidden as error:
        raise _blocked_from_discord(error, "permission_denied") from None
    except discord.NotFound as error:
        raise _blocked_from_discord(error, "channel_unavailable") from None
    if not callable(getattr(channel, "send", None)):
        raise BlockedDelivery("channel_unavailable")
    return channel


async def prepare_lifecycle_notification(bot, event: dict):
    """v276: the notice's send, built and not sent: role `single`, no after
    hook (this sender has no post-send bookkeeping). The import is local:
    core never imports the command layer at module load."""
    from swingbot.commands.scanning.prepared_posts import PreparedPost

    embed = build_lifecycle_notification(event)
    channel_id = _channel_id(event)
    channel = await _notice_channel(bot, channel_id)
    return PreparedPost(role="single", channel=channel, channel_id=channel_id,
                        kwargs=ui.push_kwargs(embed))


async def send_lifecycle_notification(bot, event: dict) -> str:
    from swingbot.commands.scanning import prepared_posts

    post = await prepare_lifecycle_notification(bot, event)
    try:
        sent = await prepared_posts.send_post(post)   # raises missing_message_id itself
    except discord.Forbidden as error:
        raise _blocked_from_discord(error, "permission_denied") from None
    except discord.NotFound as error:
        raise _blocked_from_discord(error, "channel_unavailable") from None
    return str(sent.ref.message_id)
```

The checks run in today's order (render, then destination, then lookup, then send).

- [ ] **Step 4: Add `prepare_event` to `swingbot/commands/scanning/lifecycle_delivery.py`**

1. Imports: the `lifecycle_notifications` import gains `prepare_lifecycle_notification`; `from .alert_delivery import send_alert_event` becomes `from .alert_delivery import prepare_alert_event, send_alert_event`; add `from .prepared_posts import Prepared`.
2. Module docstring, add: `v276: prepare_event builds any claimed row's posts without sending them (the Kafka relay publishes them; the result consumer rebuilds them with gates=False).`
3. After `_SENDERS`, add:

```python
async def prepare_event(bot, event: dict, *, gates: bool = True) -> "Prepared | str":
    """v276: a claimed row's posts, not sent. An `alert` row runs its gates (a
    str is the sentinel the python path would have returned); a lifecycle
    notice has none, so `gates` does not change it."""
    if event.get("kind") == "alert":
        return await prepare_alert_event(bot, event, gates=gates)
    post = await prepare_lifecycle_notification(bot, event)
    return Prepared(event=event, phase="single", posts=[post])
```

`_deliver_one`, `_SENDERS` and the tick do not change: in `python` mode a notice still goes through `send_lifecycle_notification`, now prepare + `send_post`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_prepare.py`
Expected: PASS.
Run `python scripts/dev/testrun.py file <path>` on each of these. Expected: PASS for every one, with no edits: `tests/commands/test_delivery_characterisation.py` (then `git diff --exit-code tests/commands/delivery_characterisation.json` exits 0), `tests/scanning/test_lifecycle_notifications.py`, `tests/scanning/test_shock_notice_render.py`, `tests/commands/test_lifecycle_delivery.py`, `tests/commands/test_lifecycle_delivery_integration.py`, `tests/commands/test_alert_delivery_retry.py`.
Run: `python scripts/dev/complexity_gate.py`
Expected: no new offender (`_notice_channel` 5, `send_lifecycle_notification` 3, `prepare_event` 2).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/lifecycle_notifications.py \
        swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_lifecycle_prepare.py
git commit -m "refactor(v276): lifecycle notices prepare then send_post; prepare_event for any row"
```
