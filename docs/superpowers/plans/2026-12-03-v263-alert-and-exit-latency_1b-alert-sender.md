# v263 — Alert and exit latency, part 1b: sending outbox alert rows

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A (durable alert outbox), § Error handling, § Testing
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind the task below.

Split from part 1 at the 1500-line cap. V263-4b is the second half of the
ledger's V263-4: the Discord loop sends `alert` rows from the durable
`notify_queue` through the per-alert body V263-4 extracted, and a coalescing
waker lets the scan's consumer thread kick the drain the moment an alert is
filled (index Handoff 9-11). It needs V263-3b and V263-4 merged.

---

### Task V263-4b: Send `alert` rows from the lifecycle drain; the coalescing waker

**Model:** sonnet — a new sender on the existing claim/ack/retry drain plus a thread-to-loop waker; the concurrency rule (one tick running, one queued) is fixed here and tested.

**Files:**
- Create: `swingbot/commands/scanning/alert_delivery.py`
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` — imports, new `_SENDERS`, `_deliver_one` (l.90-99)
- Modify: `tests/commands/test_alert_delivery.py` (created by V263-4; append the sender and waker tests)
- Modify: `tests/commands/test_lifecycle_delivery.py` — two routing tests appended

**Interfaces:**
- Consumes: V263-4's `alerts._deliver_alert(destination, alert, *, simple_channel, firehose_channel, firehose_id, route_by_confidence, apply_cooldown, analysed_at=None) -> Message | None` and `alerts._simple_alert_channel()`; V263-3b's `alert_outbox.embed_from_doc(doc) -> PushEmbed | None`; `alert_embeds.build_strategy_alert_embed(plan)` (`swingbot/core/scanning/alert_embeds.py:61`); `PlanStore().get(plan_id) -> TradePlanV2 | None` (`swingbot/core/planning/plan_store.py:113`); `cooldown.suppressed(plan) -> bool`, `cooldown.record(plan, outcome)` (`swingbot/commands/scanning/cooldown.py:36,51`); `BlockedDelivery(code)` (`swingbot/core/scanning/lifecycle_notifications.py:23`, codes `destination_unresolved`, `channel_unavailable`, `permission_denied`, `malformed_payload`); `deliver_lifecycle_tick(bot, *, repo=None, now=None)`; `swallowed(log, tag, exc, msg, *args)`.
- Produces (index Contracts, V263-4), consumed by V263-10 (`EarlySink(wake=...)`) and V263-12 (`waker(bot, asyncio.get_running_loop())`):
  - `alert_delivery.HELD = "held"`.
  - `async def send_alert_event(bot, event: dict) -> str` — the Discord message id, or `HELD` when the symbol cooldown held the alert.
  - `def waker(bot, loop: asyncio.AbstractEventLoop) -> Callable[[], None]` — thread-safe, coalescing: at most one `deliver_lifecycle_tick(bot)` runs and at most one more is queued.
  - `lifecycle_delivery._SENDERS: dict[str, Callable] = {"alert": send_alert_event}`; `_deliver_one` sends through `_SENDERS.get(event.get("kind"), send_lifecycle_notification)`.

**Design.**

- **`send_alert_event(bot, event)`** (index Handoff 9, 11):
  1. `plan = await asyncio.to_thread(_load_plan, payload["plan_id"])` where `_load_plan(plan_id)` is `PlanStore().get(plan_id)`. No plan → `raise BlockedDelivery("malformed_payload")` (kept and visible in ops health, never silently dropped).
  2. Cooldown (the early path is the scheduled path, which applies it): `if await asyncio.to_thread(cooldown.suppressed, plan)` → `await asyncio.to_thread(cooldown.record, plan, "suppressed")` and `return HELD`; the drain acknowledges the row with message id `"held"`. This also makes a re-claim after a lost acknowledgement land here instead of posting twice.
  3. `destination = await _resolve_channel(bot, event)`: `target_channel_id` not a positive decimal string → `BlockedDelivery("destination_unresolved")`; `bot.get_channel(id)`, else `await bot.fetch_channel(id)`, mapping `discord.NotFound` → `"channel_unavailable"` and `discord.Forbidden` → `"permission_denied"` (as `send_lifecycle_notification` does).
  4. `alert = _alert_tuple(payload, plan)`: a filled row gives `(embed_from_doc(embed), chart, plan, embed_from_doc(simple_embed))`, where `chart` is the stored path only if `os.path.exists(path)` (a purged chart posts without its image rather than failing every retry). An unfilled stub (crash between the phases, its 120 s hold over) gives `(build_strategy_alert_embed(plan), None, plan, None)` — the only plan-only alert builder (index Handoff 9).
  5. `msg = await alerts._deliver_alert(destination, alert, simple_channel=alerts._simple_alert_channel(), firehose_channel=..., firehose_id=..., route_by_confidence=True, apply_cooldown=True, analysed_at=payload.get("analysed_at"))`, with the firehose resolved exactly as `_send_alerts` does (`config.DISCORD_CHANNEL_FIREHOSE_ID`, `bot.get_channel(int(id))` when set). `route_by_confidence=True, apply_cooldown=True` are the scheduled path's values (`loops.py:275-276`).
  6. `msg is None` (the post raised; `_deliver_alert` logged it) → `raise RuntimeError("alert_send_failed")`, so the drain reschedules with backoff. Otherwise `return str(msg.id)`.
  Known cost, accepted: a retry after a failed full post re-sends the simple-channel mirror. The mirror landed but the alert did not, so a second mirror is the lesser harm next to a lost alert.
- **`_SENDERS`** lives in `lifecycle_delivery` and is read at call time, so the existing tests that monkeypatch `delivery.send_lifecycle_notification` keep working. `lifecycle_delivery` imports `send_alert_event` at module top; `alert_delivery` imports `lifecycle_delivery` only inside the waker (no cycle).
- **`waker(bot, loop)`** returns an instance of a small `_Waker` class with a `threading.Lock` and two flags, `running` and `pending`. `__call__` (any thread): under the lock, if `running`, set `pending = True` and return; else set `running = True`, then `coro = self._drain()` and `asyncio.run_coroutine_threadsafe(coro, loop)`. A `RuntimeError` there (loop closed or stopped) closes `coro` (no "never awaited" warning), resets `running` and is `swallowed(log, "ops.alert_wake_schedule", ...)`. `_drain()` loops: `await lifecycle_delivery.deliver_lifecycle_tick(bot)` (an `Exception` is `swallowed(log, "ops.alert_wake_drain", ...)`; the 30 s `config_watcher` tick stays the retry path), then under the lock: if `pending`, clear it and go again; otherwise set `running = False` and return. Clearing `running` inside the same lock that a waker checks is what prevents a lost wake. A `BaseException` (cancellation) resets both flags and re-raises. Claim leases already stop a double send when the waker's tick and the 30 s tick overlap (index Handoff 10).
- Swallow tags are unique string literals (`tests/infra/test_swallowed_ratchet.py` rule 3).

- [ ] **Step 1: Append the failing sender and waker tests** to `tests/commands/test_alert_delivery.py`

Add to the imports: `import threading`, `from collections import deque`, `from datetime import datetime, timezone`, `import discord`, `from swingbot.commands.scanning import alert_delivery, lifecycle_delivery`, `from swingbot.core import presentation as ui`, `from swingbot.core.presentation.kinds import Kind`, `from swingbot.core.scanning import alert_outbox as ob`, `from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery`. Then append:

```python
AT = datetime(2026, 12, 3, 15, tzinfo=timezone.utc)
FULL = ui.push_embed(Kind.SETUP_ALERT, "AAPL", "bullish", "Lv4")
MIRROR = ui.push_embed(Kind.SETUP_SIMPLE, "AAPL", "bullish", "Lv4")


def _event(*, embed=FULL, simple=MIRROR, chart=None, channel="42", analysed_at=1000.5):
    payload = dict(plan_id="p-AAPL", ticker="AAPL", occurred_at=AT.isoformat(),
                   analysed_at=analysed_at, embed=ob.embed_to_doc(embed),
                   simple_embed=ob.embed_to_doc(simple), chart_path=chart)
    return dict(event_id="E1", kind="alert", lease_token="tok", queued_at=AT.isoformat(),
                attempt_count=1, target_channel_id=channel, payload=payload)


class Bot:
    def __init__(self, channel=None, fetch_error=None):
        self.channel, self.fetch_error, self.fetched = channel, fetch_error, []

    def get_channel(self, channel_id):
        return self.channel

    async def fetch_channel(self, channel_id):
        self.fetched.append(channel_id)
        if self.fetch_error is not None:
            raise self.fetch_error
        return Chan()


@pytest.fixture
def sender(monkeypatch):
    """Records what send_alert_event hands to _deliver_alert."""
    state = {"plan": _plan("AAPL"), "held": False, "recorded": [], "calls": [], "msg_id": 777}
    monkeypatch.setattr(alert_delivery, "_load_plan", lambda plan_id: state["plan"])
    monkeypatch.setattr(alert_delivery.cooldown, "suppressed", lambda plan: state["held"])
    monkeypatch.setattr(alert_delivery.cooldown, "record",
                        lambda plan, outcome: state["recorded"].append(outcome))
    monkeypatch.setattr(alerts, "_simple_alert_channel", lambda: "SIMPLE")
    monkeypatch.setattr(config, "DISCORD_CHANNEL_FIREHOSE_ID", "", raising=False)

    async def fake_deliver(destination, alert, **kwargs):
        state["calls"].append((destination, alert, kwargs))
        return None if state["msg_id"] is None else types.SimpleNamespace(id=state["msg_id"])

    monkeypatch.setattr(alerts, "_deliver_alert", fake_deliver)
    return state


def test_a_filled_row_posts_its_stored_embeds_with_the_scheduled_flags(sender, tmp_path):
    chart = tmp_path / "a.png"
    chart.write_bytes(b"png")
    dest = Chan()
    assert _run(alert_delivery.send_alert_event(Bot(dest), _event(chart=str(chart)))) == "777"
    [(destination, alert, kwargs)] = sender["calls"]
    assert destination is dest
    assert alert[0].to_dict() == FULL.to_dict() and alert[0].push_text == FULL.push_text
    assert alert[1] == str(chart) and alert[2] is sender["plan"]
    assert alert[3].to_dict() == MIRROR.to_dict()
    assert kwargs == dict(simple_channel="SIMPLE", firehose_channel=None, firehose_id="",
                          route_by_confidence=True, apply_cooldown=True, analysed_at=1000.5)


def test_a_purged_chart_posts_without_the_image(sender):
    _run(alert_delivery.send_alert_event(Bot(Chan()), _event(chart="/no/such/chart.png")))
    assert sender["calls"][0][1][1] is None


def test_an_unfilled_stub_posts_the_plan_fallback_after_the_hold(sender, monkeypatch):
    built = []
    monkeypatch.setattr(alert_delivery, "build_strategy_alert_embed",
                        lambda plan: built.append(plan) or "FALLBACK")
    out = _run(alert_delivery.send_alert_event(Bot(Chan()), _event(embed=None, simple=None)))
    assert out == "777" and built == [sender["plan"]]
    [(_, alert, _)] = sender["calls"]
    assert alert == ("FALLBACK", None, sender["plan"], None)


def test_a_cooldown_hold_acknowledges_without_posting(sender):
    sender["held"] = True
    assert _run(alert_delivery.send_alert_event(Bot(Chan()), _event())) == alert_delivery.HELD
    assert sender["recorded"] == ["suppressed"] and sender["calls"] == []


def test_a_missing_plan_is_blocked_not_dropped(sender):
    sender["plan"] = None
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event()))
    assert err.value.code == "malformed_payload"


@pytest.mark.parametrize("channel", [None, "", "abc", "0", "-5"])
def test_an_unresolvable_channel_id_is_blocked(sender, channel):
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event(channel=channel)))
    assert err.value.code == "destination_unresolved"


@pytest.mark.parametrize("error,code", [
    (discord.NotFound(types.SimpleNamespace(status=404, reason="nf"), "gone"), "channel_unavailable"),
    (discord.Forbidden(types.SimpleNamespace(status=403, reason="no"), "denied"), "permission_denied"),
])
def test_an_uncached_channel_is_fetched_and_its_errors_block(sender, error, code):
    bot = Bot(channel=None, fetch_error=error)
    with pytest.raises(BlockedDelivery) as err:
        _run(alert_delivery.send_alert_event(bot, _event()))
    assert err.value.code == code and bot.fetched == [42]


def test_a_failed_post_raises_so_the_drain_retries(sender):
    sender["msg_id"] = None
    with pytest.raises(RuntimeError, match="alert_send_failed"):
        _run(alert_delivery.send_alert_event(Bot(Chan()), _event()))


class Repo:
    def __init__(self, events):
        self.events, self.acks, self.retries = deque(events), [], []

    def claim_one(self, owner, *, now):
        return self.events.popleft() if self.events else None

    def acknowledge(self, event_id, token, message_id, *, now):
        self.acks.append((event_id, message_id))
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked):
        self.retries.append((event_id, error_code))
        return True

    def prune_delivered(self, *, now):
        return 0


def test_a_claimed_unacked_row_is_resent_once(sender):
    """Discord down on the first claim: rescheduled, then delivered once on the next."""
    sender["msg_id"] = None
    repo = Repo([_event()])
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.retries == [("E1", "send_failed")] and repo.acks == []
    sender["msg_id"] = 778
    repo.events.append(_event())
    _run(lifecycle_delivery.deliver_lifecycle_tick(Bot(Chan()), repo=repo, now=lambda: AT))
    assert repo.acks == [("E1", "778")]
    assert len(sender["calls"]) == 2


def test_waker_coalesces_to_one_running_and_one_queued(monkeypatch):
    calls = []

    async def main():
        gate = asyncio.Event()

        async def fake_tick(bot, **kwargs):
            calls.append(bot)
            if len(calls) == 1:
                await gate.wait()
            return {}

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", fake_tick)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        await asyncio.to_thread(wake)
        await asyncio.sleep(0.05)
        for _ in range(3):
            await asyncio.to_thread(wake)
        gate.set()
        await asyncio.sleep(0.1)
        await asyncio.to_thread(wake)            # idle again: a fresh wake runs a fresh tick
        await asyncio.sleep(0.1)

    asyncio.run(main())
    assert calls == ["BOT", "BOT", "BOT"]


def test_a_failing_tick_is_swallowed_and_the_waker_recovers(monkeypatch):
    calls = []

    async def main():
        async def boom(bot, **kwargs):
            calls.append(bot)
            raise RuntimeError("db down")

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", boom)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        wake()
        await asyncio.sleep(0.05)
        wake()
        await asyncio.sleep(0.05)

    asyncio.run(main())
    assert calls == ["BOT", "BOT"]


def test_waking_a_closed_loop_never_raises():
    loop = asyncio.new_event_loop()
    loop.close()
    wake = alert_delivery.waker("BOT", loop)
    wake()
    wake()                                       # running was reset: no stuck flag, no raise


def test_waker_is_safe_from_many_threads(monkeypatch):
    calls = []

    async def main():
        async def fake_tick(bot, **kwargs):
            calls.append(bot)
            await asyncio.sleep(0.2)
            return {}

        monkeypatch.setattr(lifecycle_delivery, "deliver_lifecycle_tick", fake_tick)
        wake = alert_delivery.waker("BOT", asyncio.get_running_loop())
        threads = [threading.Thread(target=wake) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            await asyncio.to_thread(t.join)
        await asyncio.sleep(0.6)

    asyncio.run(main())
    assert 1 <= len(calls) <= 3
```

- [ ] **Step 2: Append the routing tests** to `tests/commands/test_lifecycle_delivery.py`

```python
def test_alert_rows_go_to_the_alert_sender():
    from swingbot.commands.scanning import alert_delivery
    assert delivery._SENDERS == {"alert": alert_delivery.send_alert_event}


def test_each_kind_reaches_its_own_sender(monkeypatch):
    seen = []

    async def lifecycle(bot, event):
        seen.append(("lifecycle", event["event_id"]))
        return "1"

    async def alert(bot, event):
        seen.append(("alert", event["event_id"]))
        return "2"

    monkeypatch.setitem(delivery._SENDERS, "alert", alert)
    alert_event = {**claimed(2), "kind": "alert"}
    repo = Repo([claimed(1), alert_event])
    counts = run(repo, monkeypatch, lifecycle)
    assert counts["acknowledged"] == 2
    assert seen == [("lifecycle", "E1"), ("alert", "E2")]
    assert [a[2] for a in repo.acks] == ["1", "2"]
```

- [ ] **Step 3: Run them to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: FAIL — `ImportError: cannot import name 'alert_delivery'` (collection error).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`
Expected: FAIL — the two new tests (`AttributeError: ... has no attribute '_SENDERS'`).

- [ ] **Step 4: Create `swingbot/commands/scanning/alert_delivery.py`** per the Design. Module docstring: the Discord side of the durable alert outbox (spec § Durable alert outbox; index Handoff 9-11): who writes the rows (the scan's consumer thread), who sends them (this module through the lifecycle drain), the 120 s stub fallback, the `"held"` acknowledgement, and the waker's one-running-one-queued rule. Imports at top: `asyncio`, `logging`, `os`, `threading`, `discord`, `config`, `alerts`, `cooldown`, `PlanStore`, `embed_from_doc`, `build_strategy_alert_embed`, `BlockedDelivery`, `swallowed`. `_load_plan`, `_resolve_channel`, `_alert_tuple`, `_Waker` are module-private helpers.

- [ ] **Step 5: Wire `_SENDERS` into `lifecycle_delivery.py`**: import `send_alert_event`, add `_SENDERS = {"alert": send_alert_event}` with a one-line comment (v263: the alert outbox), and in `_deliver_one` call `_SENDERS.get(event.get("kind"), send_lifecycle_notification)(bot, event)` inside the existing `wait_for(..., timeout=30)`. Update the module docstring: the queue also carries `alert` rows.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_alert_delivery.py`
Expected: PASS (29 passed).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`
Expected: PASS — the existing tests unchanged, plus the two new ones.

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_integration.py`
Expected: PASS (DB-backed: `/replicate-prod-db` first).

Run: `python scripts/dev/testrun.py file tests/commands/test_manual_close_queue_dual.py`
Expected: PASS.

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS — the two new tags are unique literals and no untagged handler was added.

Run: `python -m radon cc -s -n C swingbot/commands/scanning/alert_delivery.py swingbot/commands/scanning/lifecycle_delivery.py`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add swingbot/commands/scanning/alert_delivery.py swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_alert_delivery.py tests/commands/test_lifecycle_delivery.py
git commit -m "feat(v263): deliver alert outbox rows and wake the drain from the scan"
```
