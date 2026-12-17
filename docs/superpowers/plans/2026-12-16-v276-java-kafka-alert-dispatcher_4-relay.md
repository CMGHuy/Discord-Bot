# v276 — Java 25 + Kafka alert dispatcher, part 4: the relay

**Spec:** [2026-12-16-v276-java-kafka-alert-dispatcher-design.md](../specs/2026-12-16-v276-java-kafka-alert-dispatcher-design.md)
**Index:** [2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md](2026-12-16-v276-java-kafka-alert-dispatcher_0-index.md) — Global Constraints, Review Focus, Parallelisation, the task ledger and `## Handoff` live there and bind every task below.

Tasks V276-12..V276-15b (V276-15 is split at the 20 KB cap: 15 = the shadow copy and the conftest pins, 15b = the tick). The Python half of the hand-off: V276-12 turns a `Prepared` (part 3) into the signed `alert-event.v1` envelope's bytes, V276-13 publishes bytes on a worker thread behind a 60 s breaker, V276-14 runs one claimed row through the ordering gate, the gates, sign, publish and `hand_off`, V276-15 publishes the shadow copy, and V276-15b makes the delivery tick choose per `ALERT_DELIVERY` (`python`, `shadow`, `java`), re-read every tick so SIGHUP switches it.

Module abbreviations (index): `ENV` = `swingbot/commands/scanning/kafka_envelope.py`, `KC` = `swingbot/commands/scanning/kafka_client.py`, `RL` = `swingbot/commands/scanning/kafka_relay.py`, `LD` = `swingbot/commands/scanning/lifecycle_delivery.py`.

Every test here is a unit test with fakes (suite `discord`, `tests/commands/`); none needs a broker or the database. Coroutines run with `asyncio.run` (no pytest-asyncio). Every task verifies with `python scripts/dev/testrun.py file <test>`; no task runs the full suite. The controller commits; the commit steps name the files and message only.

**Part-3 contracts these tasks consume (ledger, V276-9..V276-11; part 3 is written in parallel, so rely on these names, not on its text):** `prepared_posts.PreparedPost(role, channel, channel_id: int, kwargs: dict, after=None, attachment_path=None, already_posted_message_id=None)`, `Prepared(event, phase, posts, plan=None)`, `Sent(post, ref, acked_at)`, `MessageRef(channel_id, message_id)`, `nonce_for(event_id, role)`, `is_silent(post)`, `delivery_context(**fields)`, `current()`, `async send_post(post) -> Sent`; `alert_delivery.envelope_phase(payload)`; `async lifecycle_delivery.prepare_event(bot, event, *, gates=True) -> Prepared | str`. `PreparedPost.kwargs` are the `channel.send` kwargs the sender would pass without v276: only `content`, `embed`, `embeds`, `view`, `file`, `silent` (`components.push_kwargs` plus `_post_alert`'s `silent`/`file`). `send_post` sends a copy of `kwargs` (adding `nonce` only under `use_nonces`) and never mutates `post.kwargs`, so a `Sent.post` can be put on the wire after the send (V276-15).

**Swallowed-error tags** use an area `TAG_RE` accepts (`scan|marketdata|earnings|runstate|ops|infra`, `tests/infra/test_swallowed_ratchet.py:45`); the index's `dispatch.<module>.<function>` shape fails that test, so this part tags `ops.<name>`, as part 3 does. Each new tag is checked unique with `git grep -n`.

# Phase 4 — Relay

### Task V276-12: Envelope builder, wire bytes, digest, shadow log

**Model:** sonnet — pure functions against a pinned schema; every byte rule is in Global Constraints.

**Files:**
- Create: `swingbot/commands/scanning/kafka_envelope.py`
- Create: `tests/commands/test_kafka_envelope.py`

**Interfaces:**
- Consumes: `prepared_posts.PreparedPost`, `nonce_for`, `is_silent` (V276-9); `alert_contracts.validate` (V276-4); `envelope_signing` is **not** used here (the relay signs, V276-14).
- Produces (ledger, final):
  - constants `TOPIC_ALERTS = "alerts.v1"`, `TOPIC_RESULTS = "delivery-results.v1"`, `TOPIC_PLAN_EVENTS = "plan-events.v1"`, `OVERSIZE_BYTES = 1_992_294`, `SHADOW_LOG = "logs/alert_dispatcher_shadow.jsonl"`, `ENVELOPE_PHASES = ("single", "simple", "full")`, `SEND_KWARGS = frozenset({"content", "embed", "embeds", "view", "file", "silent"})`
  - `post_to_wire(post: PreparedPost, *, event_id: str) -> dict` — one schema `post` object
  - `build_envelope(event: dict, phase: str, posts: Sequence[PreparedPost], *, lease_token: str, deadline: datetime, handed_off_at: datetime, shadow: bool = False) -> dict`
  - `shadow_copy(envelope: dict, channel_id: str) -> dict` (a deep copy; never mutates its input)
  - `encode(doc: dict) -> bytes`, `is_oversize(value: bytes) -> bool`, `record_key(envelope: dict) -> str`
  - `post_digest(post_wire: dict) -> str` (64 lowercase hex)
  - `append_shadow_log(line: dict, path: str | None = None) -> None` (never raises on `OSError`)
  - private `_utc_iso(value) -> str | None`, reused by V276-15's `publish_shadow` through `build_envelope` only.

**Decisions this task pins:**
- `post_to_wire` reads only `SEND_KWARGS`. Any other key raises `ValueError("unsupported_send_kwarg:<key>")`, so a kwarg the Java side cannot reproduce fails loudly in tests rather than being dropped on the wire. `silent` is not copied: it becomes `flags` through `is_silent(post)` (which also sees a `SilentChannel`, Handoff trap). `file` becomes `attachment`: `filename` from the `discord.File`'s `.filename`, bytes read from `post.attachment_path` (a `file` kwarg with no `attachment_path` raises `ValueError("attachment_path_missing")`).
- `embeds` = `[e.to_dict() for e in kwargs["embeds"]]`, or `[kwargs["embed"].to_dict()]`, or `[]`. `components` = `kwargs["view"].to_components()` when a view is present, else `None`. `content` = `kwargs.get("content")`.
- `channel_id` is always `str(int(post.channel_id))` (a string of digits, Review Focus: snowflake precision).
- `build_envelope` takes `plan_id` from `event["payload"].get("plan_id")` (None for the status kinds) and `analysed_at` from `event["payload"].get("analysed_at")` (epoch seconds on `alert` rows, Handoff trap), both normalised by `_utc_iso`. `_utc_iso` accepts an aware `datetime`, an ISO string with an offset, epoch seconds (`int`/`float`, not `bool`) or None, and returns `datetime.astimezone(timezone.utc).isoformat()`; a naive datetime or offset-less string raises `ValueError("naive_timestamp")`.
- `build_envelope` raises `ValueError("invalid_phase")` outside `ENVELOPE_PHASES` and `ValueError("invalid_post_count")` outside 1..3 posts, then calls `alert_contracts.validate("alert-event.v1", doc)` before returning: a document that leaves this module always matches the schema.
- `post_digest` hashes the canonical JSON (the `encode` rule) of `{"attachment": None | {"filename": ..., "sha256": sha256(b64decode(png_base64)).hexdigest()}, "components": ..., "content": ..., "embeds": ..., "flags": ...}`: never `role`, `channel_id`, `nonce` or `already_posted_message_id`, so a shadow post and its live twin hash equal.
- `append_shadow_log` writes `json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n"` in append mode (UTF-8), creating the parent directory. An `OSError` is logged at WARNING with `swallowed(log, "ops.kafka_shadow_log", exc, ...)` and dropped: the parity log never costs a delivery.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_kafka_envelope.py`:

```python
"""v276: the alert-event.v1 envelope, its wire bytes, the parity digest and the
shadow log (spec § The envelope; index Global Constraints)."""
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning.prepared_posts import PreparedPost, nonce_for
from swingbot.core.infra import alert_contracts

AT = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
CHANNEL = 123456789012345678          # past 2**53: must travel as a string
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")


def _view(components=None):
    rows = components or [{"type": 1, "components": [
        {"type": 2, "style": 1, "label": "Took it", "custom_id": "plan:took:p-1"}]}]
    return SimpleNamespace(to_components=lambda: rows)


def _post(role="single", channel_id=CHANNEL, **kwargs):
    kwargs.setdefault("embed", discord.Embed(title="AAPL"))
    attachment_path = kwargs.pop("attachment_path", None)
    return PreparedPost(role=role, channel=SimpleNamespace(), channel_id=channel_id,
                        kwargs=kwargs, attachment_path=attachment_path)


def _event(kind="alert", **payload):
    base = {"plan_id": "p-1", "analysed_at": AT.timestamp() - 30} if kind == "alert" else {}
    return {"event_id": "e-1", "kind": kind, "queued_at": (AT - timedelta(seconds=5)).isoformat(),
            "payload": {**base, **payload}, "lease_token": "tok"}


def _envelope(event=None, phase="single", posts=None, **kw):
    return env.build_envelope(event or _event(), phase,
                              posts or [_post("mirror"), _post("full")],
                              lease_token="tok", deadline=AT + timedelta(seconds=20),
                              handed_off_at=AT, **kw)


def test_the_topic_and_size_constants():
    assert (env.TOPIC_ALERTS, env.TOPIC_RESULTS, env.TOPIC_PLAN_EVENTS) == (
        "alerts.v1", "delivery-results.v1", "plan-events.v1")
    assert env.OVERSIZE_BYTES == 1_992_294
    assert env.SHADOW_LOG == "logs/alert_dispatcher_shadow.jsonl"


def test_a_plain_post_on_the_wire():
    embed = discord.Embed(title="AAPL", description="long 101.5")
    wire = env.post_to_wire(_post(embed=embed, content="AAPL long"), event_id="e-1")
    assert wire == {
        "role": "single", "channel_id": "123456789012345678", "content": "AAPL long",
        "embeds": [embed.to_dict()], "components": None, "flags": 0, "attachment": None,
        "nonce": hashlib.sha1(b"e-1:single").hexdigest()[:25],
        "already_posted_message_id": None}
    assert wire["nonce"] == nonce_for("e-1", "single")


def test_silent_view_and_chart_become_flags_components_and_attachment(tmp_path):
    chart = tmp_path / "AAPL_chart.png"
    chart.write_bytes(PNG)
    post = _post("full", silent=True, view=_view(), attachment_path=str(chart),
                 file=discord.File(str(chart), filename="AAPL_chart.png"))
    wire = env.post_to_wire(post, event_id="e-1")
    assert wire["flags"] == 4096
    assert wire["components"] == _view().to_components()
    assert wire["attachment"] == {"filename": "AAPL_chart.png",
                                  "png_base64": base64.b64encode(PNG).decode("ascii")}
    assert wire["nonce"] != nonce_for("e-1", "mirror")


def test_an_audible_post_and_a_list_of_embeds():
    embeds = [discord.Embed(title="A"), discord.Embed(title="B")]
    wire = env.post_to_wire(_post(embed=None, embeds=embeds, silent=False), event_id="e-2")
    assert wire["flags"] == 0
    assert wire["embeds"] == [e.to_dict() for e in embeds]


@pytest.mark.parametrize("kwargs, error", [
    ({"allowed_mentions": object()}, "unsupported_send_kwarg:allowed_mentions"),
    ({"nonce": "x"}, "unsupported_send_kwarg:nonce"),
    ({"file": SimpleNamespace(filename="c.png")}, "attachment_path_missing"),
])
def test_a_send_the_wire_cannot_carry_fails_loudly(kwargs, error):
    with pytest.raises(ValueError, match=error):
        env.post_to_wire(_post(**kwargs), event_id="e-1")


def test_an_alert_envelope_matches_the_schema_and_carries_every_field():
    doc = _envelope()
    alert_contracts.validate("alert-event.v1", doc)
    assert doc["schema_version"] == 1 and doc["kind"] == "alert" and doc["plan_id"] == "p-1"
    assert doc["lease_token"] == "tok" and doc["shadow"] is False and doc["phase"] == "single"
    assert doc["handed_off_at"] == "2026-12-16T10:00:00+00:00"
    assert doc["deadline"] == "2026-12-16T10:00:20+00:00"
    assert doc["queued_at"] == "2026-12-16T09:59:55+00:00"
    assert doc["analysed_at"] == "2026-12-16T09:59:30+00:00"
    assert [p["role"] for p in doc["posts"]] == ["mirror", "full"]
    assert len({p["nonce"] for p in doc["posts"]}) == 2


def test_a_status_notice_has_no_plan_and_is_keyed_by_kind():
    doc = _envelope(_event("market_shock"), posts=[_post()])
    assert doc["plan_id"] is None and doc["analysed_at"] is None
    assert env.record_key(doc) == "market_shock"
    assert env.record_key(_envelope()) == "p-1"


def test_an_already_posted_mirror_is_echoed_as_a_string():
    mirror = PreparedPost(role="mirror", channel=SimpleNamespace(), channel_id=CHANNEL,
                          kwargs={"embed": discord.Embed(title="AAPL")},
                          already_posted_message_id="998877665544332211")
    doc = _envelope(posts=[mirror, _post("full")])
    assert doc["posts"][0]["already_posted_message_id"] == "998877665544332211"


@pytest.mark.parametrize("phase, posts, error", [
    ("two_phase", 1, "invalid_phase"),
    ("single", 0, "invalid_post_count"),
    ("single", 4, "invalid_post_count"),
])
def test_a_bad_phase_or_post_count_is_refused(phase, posts, error):
    with pytest.raises(ValueError, match=error):
        env.build_envelope(_event(), phase, [_post()] * posts, lease_token="tok",
                           deadline=AT + timedelta(seconds=20), handed_off_at=AT)


def test_a_naive_timestamp_is_refused():
    with pytest.raises(ValueError, match="naive_timestamp"):
        env.build_envelope(_event(), "single", [_post()], lease_token="tok",
                           deadline=datetime(2026, 12, 16, 10, 0, 20), handed_off_at=AT)


def test_encode_is_canonical_utf8():
    value = env.encode({"b": 1, "a": "⚠ Delayed"})
    assert value == '{"a":"⚠ Delayed","b":1}'.encode("utf-8")
    assert env.encode(_envelope()) == env.encode(json.loads(env.encode(_envelope())))


def test_the_oversize_boundary():
    assert not env.is_oversize(b"x" * 1_992_293)
    assert env.is_oversize(b"x" * 1_992_294)


def test_the_digest_covers_what_discord_receives_and_nothing_else(tmp_path):
    chart = tmp_path / "c.png"
    chart.write_bytes(PNG)
    wire = env.post_to_wire(_post("full", silent=True, attachment_path=str(chart),
                                  file=discord.File(str(chart), filename="c.png")),
                            event_id="e-1")
    expected = hashlib.sha256(env.encode({
        "attachment": {"filename": "c.png", "sha256": hashlib.sha256(PNG).hexdigest()},
        "components": None, "content": None, "embeds": wire["embeds"], "flags": 4096,
    })).hexdigest()
    assert env.post_digest(wire) == expected
    moved = {**wire, "channel_id": "1", "nonce": "f" * 25, "role": "single"}
    assert env.post_digest(moved) == expected
    assert env.post_digest({**wire, "flags": 0}) != expected


def test_shadow_copy_rewrites_every_channel_and_leaves_the_original():
    live = _envelope()
    shadow = env.shadow_copy(live, "555000111")
    assert shadow["shadow"] is True
    assert {p["channel_id"] for p in shadow["posts"]} == {"555000111"}
    assert live["shadow"] is False
    assert {p["channel_id"] for p in live["posts"]} == {"123456789012345678"}
    alert_contracts.validate("alert-event.v1", shadow)


@pytest.mark.parametrize("channel", ["", "  ", "abc"])
def test_shadow_copy_refuses_a_missing_or_bad_channel(channel):
    with pytest.raises(ValueError, match="invalid_shadow_channel"):
        env.shadow_copy(_envelope(), channel)


def test_the_shadow_log_appends_one_line_per_call(tmp_path):
    path = tmp_path / "logs" / "shadow.jsonl"
    env.append_shadow_log({"type": "shadow_sent", "event_id": "e-1"}, str(path))
    env.append_shadow_log({"type": "shadow_result", "event_id": "e-1"}, str(path))
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["type"] for line in lines] == ["shadow_sent", "shadow_result"]


def test_an_unwritable_shadow_log_never_raises(tmp_path, caplog):
    env.append_shadow_log({"type": "shadow_sent"}, str(tmp_path))   # a directory
    assert "not written" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_envelope.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.commands.scanning.kafka_envelope'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/kafka_envelope.py`**

Module docstring: `"""v276: the alert-event.v1 envelope the relay hands to the Java dispatcher (spec § The envelope)."""`. Imports: `base64`, `copy`, `hashlib`, `json`, `logging`, `os`, `collections.abc.Sequence`, `datetime.datetime, timezone`; `from swingbot.core.infra.alert_contracts import validate`; `from swingbot.core.infra.swallowed import swallowed`; `from .prepared_posts import PreparedPost, is_silent, nonce_for`. Constants as in Interfaces.

Signatures and bodies the tests do not fully determine:

```python
def _utc_iso(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("invalid_timestamp")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    when = datetime.fromisoformat(value) if isinstance(value, str) else value
    if when.tzinfo is None:
        raise ValueError("naive_timestamp")
    return when.astimezone(timezone.utc).isoformat()


def _attachment(post: PreparedPost) -> dict | None:
    file = post.kwargs.get("file")
    if file is None:
        return None
    if not post.attachment_path:
        raise ValueError("attachment_path_missing")
    with open(post.attachment_path, "rb") as handle:
        data = handle.read()
    return {"filename": file.filename, "png_base64": base64.b64encode(data).decode("ascii")}


def _embeds(kwargs: dict) -> list[dict]:
    if kwargs.get("embeds"):
        return [embed.to_dict() for embed in kwargs["embeds"]]
    embed = kwargs.get("embed")
    return [] if embed is None else [embed.to_dict()]
```

`post_to_wire`: reject unknown keys first (`for key in sorted(post.kwargs): if key not in SEND_KWARGS: raise ValueError(f"unsupported_send_kwarg:{key}")`), then return the eleven-key dict of the first test (`view = post.kwargs.get("view")`; `components = None if view is None else view.to_components()`; `flags = 4096 if is_silent(post) else 0`; `already_posted_message_id = None if post.already_posted_message_id is None else str(post.already_posted_message_id)`).

`build_envelope`: the two `ValueError` checks, then

```python
    payload = event.get("payload") or {}
    doc = {"schema_version": 1, "event_id": event["event_id"], "kind": event["kind"],
           "plan_id": payload.get("plan_id") or None, "lease_token": lease_token,
           "deadline": _utc_iso(deadline), "queued_at": _utc_iso(event["queued_at"]),
           "analysed_at": _utc_iso(payload.get("analysed_at")),
           "handed_off_at": _utc_iso(handed_off_at), "shadow": bool(shadow), "phase": phase,
           "posts": [post_to_wire(post, event_id=event["event_id"]) for post in posts]}
    validate("alert-event.v1", doc)
    return doc
```

`shadow_copy`: `channel = str(channel_id).strip()`; `if not channel.isdecimal(): raise ValueError("invalid_shadow_channel")`; `doc = copy.deepcopy(envelope)`; set `doc["shadow"] = True` and every `post["channel_id"] = channel`; return it.

`encode(doc)`: `json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")`. `is_oversize(value)`: `len(value) >= OVERSIZE_BYTES` (read the module global at call time, so the relay test can lower it). `record_key(envelope)`: `envelope["plan_id"] or envelope["kind"]`.

`post_digest(post_wire)`: build the five-key dict of the Decisions (attachment hashed from `base64.b64decode(post_wire["attachment"]["png_base64"])`) and return `hashlib.sha256(encode(doc)).hexdigest()`.

`append_shadow_log(line, path=None)`: `target = path or SHADOW_LOG`; inside `try`: `os.makedirs(os.path.dirname(target) or ".", exist_ok=True)` and `open(target, "a", encoding="utf-8")` writing the line; `except OSError as exc: swallowed(log, "ops.kafka_shadow_log", exc, "kafka_envelope shadow log %s not written", target)`. Confirm the tag is new: `git grep -n "ops.kafka_shadow_log"` shows only this line.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_envelope.py`
Expected: PASS (23 tests).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS (the new tag is unique; it is an `except OSError`, so the ratchet's `except Exception` count does not move).

Run: `python scripts/dev/complexity_gate.py`
Expected: no function in `kafka_envelope.py` reported.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_envelope.py tests/commands/test_kafka_envelope.py
git commit -m "feat(v276): alert-event.v1 envelope builder, wire bytes, parity digest, shadow log"
```

### Task V276-13: Kafka producer on a worker thread, and the breaker

**Model:** sonnet — a thin `confluent-kafka` wrapper whose timing and thread rules are pinned by fakes.

**Files:**
- Create: `swingbot/commands/scanning/kafka_client.py`
- Create: `tests/commands/test_kafka_client.py`

**Interfaces:**
- Consumes: `confluent-kafka` (pinned by V276-2 in `requirements.txt`); `config.KAFKA_BOOTSTRAP` (V276-1).
- Produces (ledger, final):
  - `PublishError(Exception)` — every publish failure (produce refused, delivery error, no ack within the timeout).
  - `PRODUCER_CONFIG: dict` (below), merged under `{"bootstrap.servers": bootstrap}`.
  - `Breaker(open_s: float = 60.0, clock=time.monotonic)` with `is_open() -> bool` and `trip() -> None`.
  - `Publisher(bootstrap: str, *, factory=None)` with `async publish(topic: str, key: str, value: bytes, headers: dict[str, str], *, timeout_s: float = 2.0) -> None` and `close() -> None`.
  - `publisher() -> Publisher` — the module singleton, rebuilt (old one closed) when `config.KAFKA_BOOTSTRAP` changes; V276-14, V276-15 and V276-20 use it.
  - private `_default_factory(conf: dict)` — `confluent_kafka.Producer(conf)`, imported inside the function so `python` mode never loads librdkafka.

**Decisions this task pins (index Handoff decision 11):**
- `PRODUCER_CONFIG = {"enable.idempotence": True, "acks": "all", "message.timeout.ms": 5000, "socket.timeout.ms": 2000, "queue.buffering.max.kbytes": 4096, "message.max.bytes": 2097152, "client.id": "swingbot-bot"}`. `queue.buffering.max.kbytes` 4096 is librdkafka's form of the Global Constraints' `buffer.memory=4194304`. `message.max.bytes` 2097152 matches the topic's `max.message.bytes`: librdkafka's default (1 000 000) would refuse every envelope between 1 MB and the 1.9 MiB oversize line.
- The producer is built lazily on the first `publish`, in the worker thread, and reused. `publish` runs `_produce_and_wait` through `asyncio.to_thread` (spec: never on the discord.py loop). `_produce_and_wait` calls `producer.produce(topic, key=key.encode("utf-8"), value=value, headers=[(name, text.encode("utf-8")) for name, text in headers.items()], on_delivery=callback)`, then polls `producer.poll(0.05)` until the callback has fired or `timeout_s` has passed (`time.monotonic()`). A callback `err` raises `PublishError(f"delivery_failed:{err}")`; no callback in time raises `PublishError("publish_timeout")`; any exception from `produce` (`BufferError`, `KafkaException`, `ValueError`) is re-raised as `PublishError(f"produce_failed:{type(exc).__name__}")` (`raise ... from exc`), so callers catch one type.
- A message whose wait timed out stays in librdkafka's queue until `message.timeout.ms` (5 s). It may still reach the broker, and Java posts it before its 20 s deadline. That is why the relay's direct fallback always posts with the envelope's nonces (V276-14/V276-15): Discord collapses the two into one message.
- `Breaker` keeps `open_s` and `clock` as public attributes (V276-14 checks `BREAKER.open_s`). `Breaker.trip()` sets `opened_until = clock() + open_s` and logs one WARNING `kafka breaker open for %.0f s`. `is_open()` is `clock() < opened_until`. A fresh breaker is closed.
- `close()` calls `producer.flush(1.0)` when a producer was built, then forgets it. `publisher()` guards the singleton with a `threading.Lock`.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_kafka_client.py`:

```python
"""v276: the bot's Kafka producer (off the event loop, 2 s ack wait) and the 60 s
breaker (spec § Python side, § Error handling summary)."""
import asyncio
import threading

import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_client as kc


class FakeProducer:
    """Records produce calls; delivers on poll() per `outcome`: None = ok,
    a string = a delivery error, "never" = no callback at all."""

    def __init__(self, conf, outcome=None, refuse=None):
        self.conf, self.outcome, self.refuse = conf, outcome, refuse
        self.produced, self.pending, self.flushed = [], [], []
        self.threads = []

    def produce(self, topic, *, key, value, headers, on_delivery):
        self.threads.append(threading.get_ident())
        if self.refuse is not None:
            raise self.refuse
        self.produced.append((topic, key, value, headers))
        self.pending.append(on_delivery)

    def poll(self, timeout):
        if self.outcome == "never":
            return 0
        while self.pending:
            self.pending.pop(0)(self.outcome, object())
        return 1

    def flush(self, timeout):
        self.flushed.append(timeout)
        return 0


def _publisher(**fake):
    built = []

    def factory(conf):
        built.append(FakeProducer(conf, **fake))
        return built[-1]

    return kc.Publisher("kafka:9092", factory=factory), built


def _publish(publisher, **kw):
    return asyncio.run(publisher.publish("alerts.v1", "p-1", b"{}", {"x-sig": "ab"}, **kw))


def test_the_producer_settings():
    assert kc.PRODUCER_CONFIG == {
        "enable.idempotence": True, "acks": "all", "message.timeout.ms": 5000,
        "socket.timeout.ms": 2000, "queue.buffering.max.kbytes": 4096,
        "message.max.bytes": 2097152, "client.id": "swingbot-bot"}


def test_a_publish_waits_for_the_ack_and_sends_bytes():
    publisher, built = _publisher()
    _publish(publisher)
    (producer,) = built
    assert producer.conf == {"bootstrap.servers": "kafka:9092", **kc.PRODUCER_CONFIG}
    assert producer.produced == [("alerts.v1", b"p-1", b"{}", [("x-sig", b"ab")])]


def test_the_producer_is_built_once_and_reused():
    publisher, built = _publisher()
    _publish(publisher)
    _publish(publisher)
    assert len(built) == 1 and len(built[0].produced) == 2


def test_the_publish_runs_off_the_event_loop_thread():
    publisher, built = _publisher()
    loop_thread = []

    async def run():
        loop_thread.append(threading.get_ident())
        await publisher.publish("alerts.v1", "p-1", b"{}", {})

    asyncio.run(run())
    assert built[0].threads and built[0].threads[0] != loop_thread[0]


def test_a_delivery_error_is_a_publish_error():
    publisher, _ = _publisher(outcome="Broker: Not enough in-sync replicas")
    with pytest.raises(kc.PublishError, match="delivery_failed"):
        _publish(publisher)


def test_no_ack_in_time_is_a_publish_error():
    publisher, _ = _publisher(outcome="never")
    with pytest.raises(kc.PublishError, match="publish_timeout"):
        _publish(publisher, timeout_s=0.1)


@pytest.mark.parametrize("refusal", [BufferError("queue full"), ValueError("bad header")])
def test_a_refused_produce_is_a_publish_error(refusal):
    publisher, _ = _publisher(refuse=refusal)
    with pytest.raises(kc.PublishError, match="produce_failed") as caught:
        _publish(publisher)
    assert caught.value.__cause__ is refusal


def test_close_flushes_a_built_producer_only():
    publisher, built = _publisher()
    publisher.close()                    # nothing built yet: no error
    _publish(publisher)
    publisher.close()
    assert built[0].flushed == [1.0]


def test_the_breaker_opens_for_sixty_seconds(caplog):
    now = [100.0]
    breaker = kc.Breaker(clock=lambda: now[0])
    assert not breaker.is_open()
    breaker.trip()
    assert breaker.is_open()
    assert "kafka breaker open for 60 s" in caplog.text
    now[0] = 159.9
    assert breaker.is_open()
    now[0] = 160.0
    assert not breaker.is_open()


def test_the_singleton_follows_the_bootstrap(monkeypatch):
    built = []
    monkeypatch.setattr(kc, "_default_factory",
                        lambda conf: built.append(FakeProducer(conf)) or built[-1])
    monkeypatch.setattr(kc, "_PUBLISHER", None)
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka:9092")
    first = kc.publisher()
    assert kc.publisher() is first
    asyncio.run(first.publish("alerts.v1", "p-1", b"{}", {}))
    monkeypatch.setattr(config, "KAFKA_BOOTSTRAP", "kafka-2:9092")
    second = kc.publisher()
    assert second is not first
    assert built[0].flushed == [1.0]      # the old producer was closed
    asyncio.run(second.publish("alerts.v1", "p-1", b"{}", {}))
    assert built[1].conf["bootstrap.servers"] == "kafka-2:9092"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_client.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.commands.scanning.kafka_client'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/kafka_client.py`**

Module docstring: `"""v276: the bot's one Kafka producer (spec § Python side): publishes on a worker thread, waits for the broker ack, and a breaker that sends rows direct for 60 s after a failure."""`. Imports: `asyncio`, `logging`, `threading`, `time`; `from swingbot import config`. Module state: `_PUBLISHER: "Publisher | None" = None`, `_LOCK = threading.Lock()`.

`Publisher.__init__(self, bootstrap, *, factory=None)` stores `self.bootstrap`, `self._factory = factory or _default_factory` (look `_default_factory` up at construction, so the singleton test's patch applies), `self._producer = None`, `self._build_lock = threading.Lock()`.

The wait loop the Decisions describe, the only body the tests do not determine:

```python
    def _produce_and_wait(self, topic, key, value, headers, timeout_s):
        outcome = {}
        done = threading.Event()

        def on_delivery(err, msg):
            outcome["err"] = err
            done.set()

        producer = self._producer_now()
        try:
            producer.produce(topic, key=key.encode("utf-8"), value=value,
                             headers=[(name, text.encode("utf-8")) for name, text in headers.items()],
                             on_delivery=on_delivery)
        except Exception as exc:                        # BufferError, KafkaException, ValueError
            raise PublishError(f"produce_failed:{type(exc).__name__}") from exc
        until = time.monotonic() + timeout_s
        while not done.is_set() and time.monotonic() < until:
            producer.poll(0.05)
        if not done.is_set():
            raise PublishError("publish_timeout")
        if outcome["err"] is not None:
            raise PublishError(f"delivery_failed:{outcome['err']}")
```

The `except Exception` re-raises, so it needs no `swallowed` tag (`tests/infra/test_swallowed_ratchet.py` counts only handlers that swallow; check with `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` below).

`_producer_now()` builds under `self._build_lock` on first use: `self._factory({"bootstrap.servers": self.bootstrap, **PRODUCER_CONFIG})`. `async publish(...)`: `await asyncio.to_thread(self._produce_and_wait, topic, key, value, headers, timeout_s)`. `close()`: flush(1.0) when built, then `self._producer = None`.

`publisher()`:

```python
def publisher() -> Publisher:
    global _PUBLISHER
    with _LOCK:
        if _PUBLISHER is None or _PUBLISHER.bootstrap != config.KAFKA_BOOTSTRAP:
            if _PUBLISHER is not None:
                _PUBLISHER.close()
            _PUBLISHER = Publisher(config.KAFKA_BOOTSTRAP)
        return _PUBLISHER
```

`Breaker` as the Decisions; `self.opened_until = float("-inf")` at construction.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_client.py`
Expected: PASS (11 tests).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: no function in `kafka_client.py` reported.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_client.py tests/commands/test_kafka_client.py
git commit -m "feat(v276): Kafka producer on a worker thread with a 60 s breaker"
```

### Task V276-14: Relay: ordering gate, sign, publish, hand off, fall back

**Model:** opus — the fencing path: what happens between the claim and `hand_off` decides whether an alert can be lost or doubled.

**Files:**
- Create: `swingbot/commands/scanning/kafka_relay.py`
- Create: `tests/commands/test_kafka_relay.py`

**Interfaces:**
- Consumes: `NotifyQueueRepository.earlier_undelivered(event)`, `defer(event_id, token, *, now, delay_s)`, `hand_off(event_id, token, *, now, deadline, held_max_s)` (V276-5/V276-6), `mark_payload(event_id, updates)` (exists), `notify_queue.DIRECT_ONCE` (V276-5); `kafka_envelope.build_envelope`, `encode`, `is_oversize`, `record_key`, `TOPIC_ALERTS` (V276-12); `kafka_client.Breaker`, `PublishError`, `publisher()` (V276-13); `envelope_signing.sign`, `SIG_HEADER` (V276-3); `lifecycle_delivery.prepare_event` (V276-11) and `prepared_posts.Prepared` (V276-9); `config.ALERT_SIGNING_SECRET`, `ALERT_HANDOFF_DEADLINE_S`, `ALERT_HELD_MAX_S` (V276-1).
- Produces (ledger, final):
  - `HANDED_OFF = "handed_off"`, `DEFERRED = "deferred"`, `DIRECT = "direct"` (the first two equal the tick's count keys, V276-15), `ORDER_DEFER_S = 1.0`, `PUBLISH_TIMEOUT_S = 2.0`
  - `BREAKER: kafka_client.Breaker` (the process's one breaker, `open_s` 60)
  - `async relay_one(bot, repo, event: dict, clock, *, publisher=None, breaker=None) -> str` — `HANDED_OFF`, `DEFERRED`, `DIRECT`, or the gate sentinel (`alert_delivery.HELD` / `STALE`) that `prepare_event` returned. It raises whatever `prepare_event`, `build_envelope` or the gate's storage calls raise; the tick treats that as a failed send (V276-15).
  - one INFO line per hand-off: `kafka_relay handed_off event=<id> relay_ms=<int>` (relay_ms = `handed_off_at − clock()` at `relay_one` entry, which the tick calls right after the claim; V276-50/V276-51 read it).
  - private `async _prepare(bot, event)` — imports `prepare_event` from `.lifecycle_delivery` **inside the call** (V276-15 makes `lifecycle_delivery` import this module; a module-top import back would be a cycle). Tests patch `kafka_relay._prepare`.

**Decisions this task pins:**
- **Order of checks:** (1) the ordering gate, (2) the breaker and a payload `direct_once`, (3) `prepare_event` (the cooldown/stale gates), (4) build, size, sign, publish, `hand_off`. The ordering gate comes first even for a row that will go direct, so a cancel never overtakes its plan's alert while that alert is in Java's hands.
- **Ordering gate:** `repo.earlier_undelivered(event)` True → `repo.defer(event_id, lease_token, now=clock(), delay_s=ORDER_DEFER_S)` → `DEFERRED`. `defer` returning False (stale lease) logs WARNING `kafka_relay event=%s cause=stale_defer` and still returns `DEFERRED` (nothing was sent).
- **`DIRECT` means "post this row now, in Python, with the envelope's nonces".** `relay_one` never posts itself; V276-15 does. Causes: the breaker is open, the payload carries `direct_once` (a result asked for it, V276-17), the envelope is oversize (`kafka_relay oversize event=%s bytes=%d`, WARNING, no breaker trip, no mark), or the publish failed.
- **Publish failure** (`PublishError`): `breaker.trip()`; WARNING `kafka_relay publish_failed event=%s cause=%s`; the payload gains `direct_once: True` both in the event dict and through `repo.mark_payload(event_id, {DIRECT_ONCE: True})` (a storage error there is swallowed as `ops.kafka_relay_direct_mark`: the direct post uses nonces either way); returns `DIRECT`. `hand_off` is never called without a broker ack.
- **Times:** `handed_off_at = clock()` after `prepare_event` returns (so a slow chart load does not eat Java's 20 s); `deadline = handed_off_at + ALERT_HANDOFF_DEADLINE_S`; `hand_off(..., now=handed_off_at, deadline=deadline, held_max_s=config.ALERT_HELD_MAX_S)`.
- **`hand_off` after the ack:** returning False (lease lost) logs ERROR `kafka_relay event=%s cause=stale_handoff`, and an exception is swallowed as `ops.kafka_relay_hand_off` at ERROR. Both still return `HANDED_OFF`: the envelope is on the topic and Java owns the post. The row is then reclaimed after its 120 s claim lease with no `handed_off_at`. In `java` mode the direct path posts it with the same nonces (V276-15), so Discord collapses the two posts while the nonce is still live. This is the bot-crash-between-ack-and-write case too.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_kafka_relay.py`:

```python
"""v276: one claimed row through the relay (spec § Python side, § Fencing,
§ Error handling summary): ordering gate, gates, sign, publish, hand off, and
every fall-back to a direct post."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import alert_delivery, kafka_client
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_relay as relay
from swingbot.commands.scanning.prepared_posts import Prepared, PreparedPost
from swingbot.core.db.repositories.notify_queue import DIRECT_ONCE
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.envelope_signing import SIG_HEADER, verify
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery

T0 = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(milliseconds=750)


class Clock:
    """Returns the given times in order, then repeats the last."""

    def __init__(self, *times):
        self.times = list(times)

    def __call__(self):
        return self.times.pop(0) if len(self.times) > 1 else self.times[0]


class Repo:
    def __init__(self, *, earlier=False, defer=True, hand_off=True):
        self.earlier, self.defer_result, self.hand_off_result = earlier, defer, hand_off
        self.trace = []

    def earlier_undelivered(self, event):
        self.trace.append(("earlier", event["event_id"]))
        return self.earlier

    def defer(self, event_id, token, *, now, delay_s):
        self.trace.append(("defer", event_id, token, now, delay_s))
        return self.defer_result

    def hand_off(self, event_id, token, *, now, deadline, held_max_s):
        self.trace.append(("hand_off", event_id, token, now, deadline, held_max_s))
        if isinstance(self.hand_off_result, Exception):
            raise self.hand_off_result
        return self.hand_off_result

    def mark_payload(self, event_id, updates):
        self.trace.append(("mark", event_id, updates))
        return True


class Pub:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    async def publish(self, topic, key, value, headers, *, timeout_s=2.0):
        self.sent.append((topic, key, value, headers, timeout_s))
        if self.error is not None:
            raise self.error


def _event(kind="alert", **payload):
    base = {"plan_id": "p-1", "analysed_at": T0.timestamp() - 30} if kind == "alert" else {}
    return {"event_id": "e-1", "kind": kind, "queued_at": (T0 - timedelta(seconds=2)).isoformat(),
            "payload": {**base, **payload}, "lease_token": "tok", "attempt_count": 1}


def _prepared(event, phase="single"):
    posts = [PreparedPost(role=role, channel=SimpleNamespace(), channel_id=123456789012345678,
                          kwargs={"embed": discord.Embed(title=role)})
             for role in (("mirror", "full") if event["kind"] == "alert" else ("single",))]
    return Prepared(event=event, phase=phase, posts=posts)


@pytest.fixture
def wired(monkeypatch):
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", "test-secret")
    monkeypatch.setattr(config, "ALERT_HANDOFF_DEADLINE_S", 20)
    monkeypatch.setattr(config, "ALERT_HELD_MAX_S", 300)
    calls = []

    def use(result):
        async def prepare(bot, event):
            calls.append(event["event_id"])
            if isinstance(result, Exception):
                raise result
            return result(event) if callable(result) else result
        monkeypatch.setattr(relay, "_prepare", prepare)
        return calls

    return use


def _breaker(open_=False):
    now = [0.0]
    breaker = kafka_client.Breaker(clock=lambda: now[0])
    if open_:
        breaker.trip()
    return breaker


def _relay(repo, event, *, pub=None, breaker=None, clock=None):
    return asyncio.run(relay.relay_one(None, repo, event, clock or Clock(T0, T1),
                                       publisher=pub or Pub(), breaker=breaker or _breaker()))


def test_the_outcome_names_and_the_one_breaker():
    assert (relay.HANDED_OFF, relay.DEFERRED, relay.DIRECT) == ("handed_off", "deferred", "direct")
    assert (relay.ORDER_DEFER_S, relay.PUBLISH_TIMEOUT_S) == (1.0, 2.0)
    assert isinstance(relay.BREAKER, kafka_client.Breaker) and relay.BREAKER.open_s == 60.0


def test_a_row_is_signed_published_and_handed_off(wired, caplog):
    caplog.set_level(logging.INFO)
    calls = wired(_prepared)
    repo, pub, event = Repo(), Pub(), _event()
    assert _relay(repo, event, pub=pub) == relay.HANDED_OFF
    assert calls == ["e-1"]
    ((topic, key, value, headers, timeout_s),) = pub.sent
    assert (topic, key, timeout_s) == ("alerts.v1", "p-1", 2.0)
    doc = json.loads(value)
    alert_contracts.validate("alert-event.v1", doc)
    assert value == env.encode(doc)
    assert doc["handed_off_at"] == T1.isoformat()
    assert doc["deadline"] == (T1 + timedelta(seconds=20)).isoformat()
    assert doc["lease_token"] == "tok" and doc["phase"] == "single" and doc["shadow"] is False
    assert verify(value, headers[SIG_HEADER], ["test-secret"])
    assert not verify(value, headers[SIG_HEADER], ["another-secret"])
    assert repo.trace == [("earlier", "e-1"),
                          ("hand_off", "e-1", "tok", T1, T1 + timedelta(seconds=20), 300)]
    assert "kafka_relay handed_off event=e-1 relay_ms=750" in caplog.text


def test_a_status_notice_is_keyed_by_kind(wired):
    wired(_prepared)
    pub = Pub()
    assert _relay(Repo(), _event("market_shock"), pub=pub) == relay.HANDED_OFF
    assert pub.sent[0][1] == "market_shock"


def test_an_earlier_undelivered_row_defers_this_one_by_a_second(wired):
    calls = wired(_prepared)
    repo, pub = Repo(earlier=True), Pub()
    assert _relay(repo, _event(), pub=pub) == relay.DEFERRED
    assert repo.trace == [("earlier", "e-1"), ("defer", "e-1", "tok", T1, 1.0)]
    assert calls == [] and pub.sent == []


def test_a_stale_defer_is_logged_and_still_deferred(wired, caplog):
    wired(_prepared)
    assert _relay(Repo(earlier=True, defer=False), _event()) == relay.DEFERRED
    assert "cause=stale_defer" in caplog.text


@pytest.mark.parametrize("sentinel", [alert_delivery.HELD, alert_delivery.STALE])
def test_a_withheld_row_publishes_nothing(wired, sentinel):
    wired(sentinel)
    repo, pub = Repo(), Pub()
    assert _relay(repo, _event(), pub=pub) == sentinel
    assert pub.sent == [] and repo.trace == [("earlier", "e-1")]


def test_an_open_breaker_goes_direct_after_the_ordering_gate(wired):
    calls = wired(_prepared)
    repo, pub = Repo(), Pub()
    assert _relay(repo, _event(), pub=pub, breaker=_breaker(open_=True)) == relay.DIRECT
    assert repo.trace == [("earlier", "e-1")] and calls == [] and pub.sent == []


def test_an_open_breaker_still_defers_a_later_row(wired):
    wired(_prepared)
    assert _relay(Repo(earlier=True), _event(), breaker=_breaker(open_=True)) == relay.DEFERRED


def test_a_direct_once_row_goes_direct(wired):
    calls = wired(_prepared)
    pub = Pub()
    assert _relay(Repo(), _event(**{DIRECT_ONCE: True}), pub=pub) == relay.DIRECT
    assert calls == [] and pub.sent == []


def test_a_publish_failure_trips_the_breaker_and_marks_the_row(wired, caplog):
    wired(_prepared)
    repo, breaker, event = Repo(), _breaker(), _event()
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert _relay(repo, event, pub=pub, breaker=breaker) == relay.DIRECT
    assert breaker.is_open()
    assert repo.trace == [("earlier", "e-1"), ("mark", "e-1", {DIRECT_ONCE: True})]
    assert event["payload"][DIRECT_ONCE] is True
    assert "kafka_relay publish_failed event=e-1 cause=publish_timeout" in caplog.text


def test_an_oversize_envelope_goes_direct_without_tripping(wired, monkeypatch, caplog):
    wired(_prepared)
    monkeypatch.setattr(env, "OVERSIZE_BYTES", 10)
    repo, pub, breaker = Repo(), Pub(), _breaker()
    assert _relay(repo, _event(), pub=pub, breaker=breaker) == relay.DIRECT
    assert pub.sent == [] and not breaker.is_open()
    assert repo.trace == [("earlier", "e-1")]
    assert "kafka_relay oversize event=e-1" in caplog.text


@pytest.mark.parametrize("result, text", [
    (False, "cause=stale_handoff"),
    (RuntimeError("db down"), "db down"),
])
def test_a_lost_hand_off_write_still_counts_as_handed_off(wired, caplog, result, text):
    wired(_prepared)
    pub = Pub()
    assert _relay(Repo(hand_off=result), _event(), pub=pub) == relay.HANDED_OFF
    assert len(pub.sent) == 1
    assert text in caplog.text


def test_a_failing_gate_propagates_to_the_tick(wired):
    wired(BlockedDelivery("channel_unavailable"))
    with pytest.raises(BlockedDelivery):
        _relay(Repo(), _event())


def test_the_default_publisher_and_breaker(wired, monkeypatch):
    wired(_prepared)
    pub = Pub()
    monkeypatch.setattr(kafka_client, "publisher", lambda: pub)
    monkeypatch.setattr(relay, "BREAKER", _breaker())
    outcome = asyncio.run(relay.relay_one(None, Repo(), _event(), Clock(T0, T1)))
    assert outcome == relay.HANDED_OFF and len(pub.sent) == 1


def test_prepare_resolves_lifecycle_delivery_at_call_time(monkeypatch):
    from swingbot.commands.scanning import lifecycle_delivery

    async def fake(bot, event, *, gates=True):
        return "seen:" + event["event_id"]

    monkeypatch.setattr(lifecycle_delivery, "prepare_event", fake)
    assert asyncio.run(relay._prepare(None, _event())) == "seen:e-1"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_relay.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'swingbot.commands.scanning.kafka_relay'`.

- [ ] **Step 3: Implement `swingbot/commands/scanning/kafka_relay.py`**

Module docstring: `"""v276: the relay (spec § Python side): in java mode a claimed row is gated, signed and published on alerts.v1 instead of posted, then handed off; anything that stops the publish sends the row direct."""`. Imports: `logging`, `datetime.timedelta`; `from swingbot import config`; `from swingbot.core.db.repositories.notify_queue import DIRECT_ONCE`; `from swingbot.core.infra.envelope_signing import SIG_HEADER, sign`; `from swingbot.core.infra.swallowed import swallowed`; `from . import kafka_client`; `from . import kafka_envelope as envelope`. Look `kafka_client.publisher` and `envelope.is_oversize` up through the module at call time (the tests patch them). `BREAKER = kafka_client.Breaker(open_s=60.0)`.

```python
async def _prepare(bot, event):
    from .lifecycle_delivery import prepare_event   # call-time: lifecycle_delivery imports us
    return await prepare_event(bot, event)


async def relay_one(bot, repo, event: dict, clock, *, publisher=None, breaker=None) -> str:
    breaker = BREAKER if breaker is None else breaker
    start = clock()
    if repo.earlier_undelivered(event):
        _defer(repo, event, clock)
        return DEFERRED
    if breaker.is_open() or (event.get("payload") or {}).get(DIRECT_ONCE) is True:
        return DIRECT
    prepared = await _prepare(bot, event)
    if isinstance(prepared, str):
        return prepared
    return await _publish(repo, event, prepared, clock, start,
                          publisher or kafka_client.publisher(), breaker)
```

`_defer(repo, event, clock)`: calls `repo.defer(event["event_id"], event["lease_token"], now=clock(), delay_s=ORDER_DEFER_S)` and logs the stale warning when it returns False. A storage exception propagates to the tick.

`async _publish(repo, event, prepared, clock, start, publisher, breaker) -> str`: the Decisions' times; `doc = envelope.build_envelope(event, prepared.phase, prepared.posts, lease_token=event["lease_token"], deadline=deadline, handed_off_at=handed_off_at)`; `value = envelope.encode(doc)`; the oversize branch; `headers = {SIG_HEADER: sign(value, config.ALERT_SIGNING_SECRET)}`; `await publisher.publish(envelope.TOPIC_ALERTS, envelope.record_key(doc), value, headers, timeout_s=PUBLISH_TIMEOUT_S)` inside `try` / `except kafka_client.PublishError as exc` (the failure branch, through `_mark_direct_once(repo, event)`); then `_record_hand_off(repo, event, handed_off_at, deadline)`; then `log.info("kafka_relay handed_off event=%s relay_ms=%d", event["event_id"], int((handed_off_at - start).total_seconds() * 1000))`; return `HANDED_OFF`.

`_mark_direct_once(repo, event)`: `event["payload"] = {**(event.get("payload") or {}), DIRECT_ONCE: True}`, then `repo.mark_payload(...)` in `try` / `except Exception as exc: swallowed(log, "ops.kafka_relay_direct_mark", exc, "kafka_relay event=%s cause=direct_mark_failed", event["event_id"])`.

`_record_hand_off(repo, event, handed_off_at, deadline)`: `try: committed = repo.hand_off(...)` / `except Exception as exc: swallowed(log, "ops.kafka_relay_hand_off", exc, "kafka_relay event=%s cause=hand_off_storage_failed: %s", event["event_id"], exc, level=logging.ERROR); return`; then `if not committed: log.error("kafka_relay event=%s cause=stale_handoff: published, the row may be re-posted with the same nonces", event["event_id"])`.

Confirm both tags are new: `git grep -n "ops.kafka_relay_direct_mark\|ops.kafka_relay_hand_off"` shows only these lines.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_relay.py`
Expected: PASS (17 tests).

Run: `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py`
Expected: PASS — both new handlers are tagged, so the untagged `BASELINE` (223) does not move.

Run: `python scripts/dev/complexity_gate.py`
Expected: no function in `kafka_relay.py` reported.

- [ ] **Step 5: Commit**

```bash
git add swingbot/commands/scanning/kafka_relay.py tests/commands/test_kafka_relay.py
git commit -m "feat(v276): relay one row: ordering gate, sign, publish, hand off, direct fall-back"
```

### Task V276-15: Shadow copy publisher and the suite's delivery pins

**Model:** opus — the shadow copy must never carry a live channel id or cost the live post, and its parity line is the rollout's evidence.

This is the first half of the ledger row V276-15 (split at the 20 KB cap): `publish_shadow` in `kafka_relay.py` and the `tests/conftest.py` pins. V276-15b wires the tick that calls it.

**Files:**
- Modify: `swingbot/commands/scanning/kafka_relay.py` (after `relay_one`)
- Modify: `tests/conftest.py` (`_pin_dotenv_settings`, after the v271 pins)
- Create: `tests/commands/test_lifecycle_delivery_modes.py` (its `publish_shadow` and pin tests; V276-15b appends the tick tests)

**Interfaces:**
- Consumes: `kafka_envelope.build_envelope`, `shadow_copy`, `encode`, `is_oversize`, `record_key`, `post_digest`, `append_shadow_log`, `TOPIC_ALERTS` (V276-12); `kafka_client.PublishError`, `publisher()` (V276-13); `kafka_relay.BREAKER`, `PUBLISH_TIMEOUT_S` (V276-14); `prepared_posts.Sent`, `MessageRef`, `PreparedPost` (V276-9); `config.ALERT_SHADOW_CHANNEL_ID`, `ALERT_SIGNING_SECRET`, `ALERT_HANDOFF_DEADLINE_S` (V276-1).
- Produces (ledger, final):
  - `async kafka_relay.publish_shadow(event: dict, phase: str, sent: Sequence[Sent], *, claimed_at: datetime, publisher=None) -> bool` — True once the copy is on `alerts.v1` and its line is in the shadow log; False otherwise; **never raises**.
  - the shadow log line `{"type": "shadow_sent", "event_id", "kind", "phase", "claimed_at", "relay_started_at", "published_at", "broker_acked_at", "posts": [{"role", "digest"}]}` (ISO-8601 UTC times; `published_at` equals the envelope's `handed_off_at`; `relay_started_at` is `_now()` when `publish_shadow` starts building the copy and `broker_acked_at` is `_now()` after the publish returns, so `broker_acked_at - relay_started_at` is the relay's own cost without the live Python post that precedes it; V276-43 reads it).
  - private `kafka_relay._now() -> datetime` (aware UTC; tests patch it) and `_warn_no_shadow_channel() -> None`.
  - `tests/conftest.py::_pin_dotenv_settings` pins `config.ALERT_DELIVERY = "python"` and `config.PLAN_EVENTS_PUBLISH = "off"` (index Handoff, part 1 writer).

**Decisions this task pins:**
- **Empty `ALERT_SHADOW_CHANNEL_ID`** (Review Focus, index Handoff decision 12): no envelope is built; one WARNING `kafka_relay shadow mode with ALERT_SHADOW_CHANNEL_ID empty: no shadow copy is published` per config load. A config load is identified by `config._ENV_MTIME` (set by every `config.reload()`); the module remembers the last value it warned for.
- **Breaker:** shadow copies share `BREAKER` with the relay. An open breaker returns False without a publish, and a `PublishError` trips it, because each failed copy costs a 2 s wait on the one delivery loop. A broker outage in `shadow` mode costs one timeout per 60 s, never one per alert.
- **Times:** `published_at = _now()`; the copy's `handed_off_at = published_at` and `deadline = published_at + ALERT_HANDOFF_DEADLINE_S`, so Java treats a shadow copy exactly like a live one.
- Built with `shadow=True` from `[s.post for s in sent]` (only the posts that landed, in order), then `shadow_copy(doc, channel)`; signed with `ALERT_SIGNING_SECRET` like a live envelope. Oversize: WARNING `kafka_relay shadow oversize event=%s`, False. Any other exception (a chart file gone, a kwarg the wire cannot carry): `swallowed(log, "ops.kafka_shadow_publish", exc, "kafka_relay shadow event=%s not published", event_id)`, False.
- The line is appended only after the broker ack, so every `shadow_sent` line has a copy Java received.

- [ ] **Step 1: Write the failing tests**

Create `tests/commands/test_lifecycle_delivery_modes.py`:

```python
"""v276: delivery per ALERT_DELIVERY (spec § Delivery mode flag and config): the
shadow copy (V276-15) and the tick per mode (V276-15b)."""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import discord
import pytest

from swingbot import config
from swingbot.commands.scanning import kafka_client
from swingbot.commands.scanning import kafka_envelope as env
from swingbot.commands.scanning import kafka_relay as relay
from swingbot.commands.scanning.prepared_posts import MessageRef, PreparedPost, Sent
from swingbot.core.infra import alert_contracts
from swingbot.core.infra.envelope_signing import SIG_HEADER, verify

AT = datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc)
SHADOW_CHANNEL = "555000111222333444"


class Pub:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    async def publish(self, topic, key, value, headers, *, timeout_s=2.0):
        self.sent.append((topic, key, value, headers, timeout_s))
        if self.error is not None:
            raise self.error


def _event(n=0, kind="plan_transition", **payload):
    return {"event_id": f"E{n}", "kind": kind, "lease_token": f"tok{n}", "attempt_count": 1,
            "queued_at": (AT - timedelta(seconds=3)).isoformat(),
            "payload": {"plan_id": "p-1", **payload}}


def _sent(role="single", **kwargs):
    kwargs.setdefault("embed", discord.Embed(title="AAPL closed"))
    post = PreparedPost(role=role, channel=SimpleNamespace(), channel_id=123456789012345678,
                        kwargs=kwargs)
    return Sent(post=post, ref=MessageRef(123456789012345678, 901), acked_at=AT.timestamp())


@pytest.fixture
def shadow(monkeypatch, tmp_path):
    log_path = tmp_path / "shadow.jsonl"
    monkeypatch.setattr(config, "ALERT_SHADOW_CHANNEL_ID", SHADOW_CHANNEL)
    monkeypatch.setattr(config, "ALERT_SIGNING_SECRET", "test-secret")
    monkeypatch.setattr(config, "ALERT_HANDOFF_DEADLINE_S", 20)
    monkeypatch.setattr(env, "SHADOW_LOG", str(log_path))
    monkeypatch.setattr(relay, "BREAKER", kafka_client.Breaker(clock=lambda: 0.0))
    monkeypatch.setattr(relay, "_now", lambda: AT + timedelta(seconds=2))
    return log_path


def _publish(pub, sent=None, event=None, phase="single"):
    return asyncio.run(relay.publish_shadow(event or _event(), phase, sent or [_sent()],
                                            claimed_at=AT, publisher=pub))


def _lines(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_the_suite_pins_python_delivery_and_no_event_publishing():
    assert config.ALERT_DELIVERY == "python"
    assert config.PLAN_EVENTS_PUBLISH == "off"


def test_a_shadow_copy_goes_only_to_the_shadow_channel(shadow):
    pub = Pub()
    assert _publish(pub, sent=[_sent("mirror"), _sent("full", silent=True)],
                    event=_event(kind="alert", analysed_at=AT.timestamp()))
    ((topic, key, value, headers, timeout_s),) = pub.sent
    doc = json.loads(value)
    alert_contracts.validate("alert-event.v1", doc)
    assert (topic, key, timeout_s) == ("alerts.v1", "p-1", 2.0)
    assert doc["shadow"] is True
    assert {post["channel_id"] for post in doc["posts"]} == {SHADOW_CHANNEL}
    assert [post["role"] for post in doc["posts"]] == ["mirror", "full"]
    assert [post["flags"] for post in doc["posts"]] == [0, 4096]
    assert doc["handed_off_at"] == (AT + timedelta(seconds=2)).isoformat()
    assert doc["deadline"] == (AT + timedelta(seconds=22)).isoformat()
    assert verify(value, headers[SIG_HEADER], ["test-secret"])


def test_the_parity_line_follows_the_ack(shadow):
    pub = Pub()
    assert _publish(pub)
    doc = json.loads(pub.sent[0][2])
    [line] = _lines(shadow)
    started, acked = line.pop("relay_started_at"), line.pop("broker_acked_at")
    assert started <= doc["handed_off_at"] <= acked      # same-offset ISO strings sort by time
    assert line == {
        "type": "shadow_sent", "event_id": "E0", "kind": "plan_transition", "phase": "single",
        "claimed_at": AT.isoformat(), "published_at": doc["handed_off_at"],
        "posts": [{"role": "single", "digest": env.post_digest(doc["posts"][0])}]}


def test_an_empty_shadow_channel_publishes_nothing_and_warns_once_per_load(
        shadow, monkeypatch, caplog):
    monkeypatch.setattr(config, "ALERT_SHADOW_CHANNEL_ID", "")
    monkeypatch.setattr(config, "_ENV_MTIME", (1.0, 10), raising=False)
    monkeypatch.setattr(relay, "_shadow_warned_for", relay._UNSET)
    pub = Pub()
    assert not _publish(pub)
    assert not _publish(pub)
    monkeypatch.setattr(config, "_ENV_MTIME", (2.0, 10), raising=False)
    assert not _publish(pub)
    assert pub.sent == [] and _lines(shadow) == []
    assert caplog.text.count("ALERT_SHADOW_CHANNEL_ID empty") == 2


def test_an_open_breaker_skips_the_copy(shadow):
    relay.BREAKER.trip()
    pub = Pub()
    assert not _publish(pub)
    assert pub.sent == [] and _lines(shadow) == []


def test_a_failed_copy_trips_the_breaker_and_writes_no_line(shadow, caplog):
    pub = Pub(error=kafka_client.PublishError("publish_timeout"))
    assert not _publish(pub)
    assert relay.BREAKER.is_open()
    assert _lines(shadow) == []
    assert "kafka_relay shadow publish_failed event=E0" in caplog.text


def test_an_oversize_copy_is_skipped(shadow, monkeypatch, caplog):
    monkeypatch.setattr(env, "OVERSIZE_BYTES", 10)
    pub = Pub()
    assert not _publish(pub)
    assert pub.sent == [] and not relay.BREAKER.is_open()
    assert "kafka_relay shadow oversize event=E0" in caplog.text


def test_an_unexpected_error_never_reaches_the_live_path(shadow, caplog):
    pub = Pub()
    assert not _publish(pub, sent=[_sent(allowed_mentions=object())])
    assert pub.sent == [] and _lines(shadow) == []
    assert "kafka_relay shadow event=E0 not published" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_modes.py`
Expected: FAIL — `AttributeError: module 'swingbot.commands.scanning.kafka_relay' has no attribute 'publish_shadow'` (and `_now`), and the pin test fails wherever `.env` sets another `ALERT_DELIVERY`.

- [ ] **Step 3: Pin the two flags for every test**

In `tests/conftest.py::_pin_dotenv_settings`, directly after `monkeypatch.setattr(config, "FRESHNESS_BY_DATE", "off")`, add:

```python
    # v276: a developer .env may run shadow/java delivery or publish plan events
    # against a local broker; every test starts in python mode with publishing off,
    # and the v276 tests switch them on themselves.
    monkeypatch.setattr(config, "ALERT_DELIVERY", "python")
    monkeypatch.setattr(config, "PLAN_EVENTS_PUBLISH", "off")
```

- [ ] **Step 4: Implement `publish_shadow` in `swingbot/commands/scanning/kafka_relay.py`**

Add the imports `from collections.abc import Sequence` and `from datetime import datetime, timedelta, timezone` (replacing the bare `timedelta` import). Module state: `_UNSET = object()` and `_shadow_warned_for = _UNSET`.

```python
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _warn_no_shadow_channel() -> None:
    global _shadow_warned_for
    load = getattr(config, "_ENV_MTIME", None)
    if load == _shadow_warned_for:
        return
    _shadow_warned_for = load
    log.warning("kafka_relay shadow mode with ALERT_SHADOW_CHANNEL_ID empty: "
                "no shadow copy is published")


def _shadow_envelope(event: dict, phase: str, sent: Sequence, channel: str) -> dict:
    published_at = _now()
    doc = envelope.build_envelope(
        event, phase, [item.post for item in sent], lease_token=event["lease_token"],
        deadline=published_at + timedelta(seconds=config.ALERT_HANDOFF_DEADLINE_S),
        handed_off_at=published_at, shadow=True)
    return envelope.shadow_copy(doc, channel)
```

`publish_shadow` follows the Decisions in this order: channel check (`str(config.ALERT_SHADOW_CHANNEL_ID or "").strip()`, empty → `_warn_no_shadow_channel()`, False); `BREAKER.is_open()` → False; then one `try` that builds `doc = _shadow_envelope(...)`, `value = envelope.encode(doc)`, returns False on oversize (WARNING with `len(value)`), and awaits `(publisher or kafka_client.publisher()).publish(envelope.TOPIC_ALERTS, envelope.record_key(doc), value, {SIG_HEADER: sign(value, config.ALERT_SIGNING_SECRET)}, timeout_s=PUBLISH_TIMEOUT_S)`. Then `except kafka_client.PublishError as exc` → `BREAKER.trip()`, WARNING `kafka_relay shadow publish_failed event=%s cause=%s`, False; and `except Exception as exc` → the `ops.kafka_shadow_publish` swallow, False. Take `started = _now()` just before `_shadow_envelope(...)` and `acked = _now()` right after the publish await returns. After the `try`: `envelope.append_shadow_log(_shadow_line(event, phase, doc, claimed_at, started, acked))`, True. Read `BREAKER` as the module global at call time (the tests replace it).

```python
def _shadow_line(event: dict, phase: str, doc: dict, claimed_at: datetime,
                 started: datetime, acked: datetime) -> dict:
    return {"type": "shadow_sent", "event_id": event["event_id"], "kind": event["kind"],
            "phase": phase, "claimed_at": claimed_at.astimezone(timezone.utc).isoformat(),
            "relay_started_at": started.isoformat(),
            "published_at": doc["handed_off_at"],
            "broker_acked_at": acked.isoformat(),
            "posts": [{"role": post["role"], "digest": envelope.post_digest(post)}
                      for post in doc["posts"]]}
```

Confirm the tag is new: `git grep -n "ops.kafka_shadow_publish"` shows only this line.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_modes.py`
Expected: PASS (8 tests).

Run: `python scripts/dev/testrun.py file tests/commands/test_kafka_relay.py`
Expected: PASS (the relay is untouched).

Run: `python scripts/dev/complexity_gate.py`
Expected: no function in `kafka_relay.py` reported.

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/kafka_relay.py tests/conftest.py tests/commands/test_lifecycle_delivery_modes.py
git commit -m "feat(v276): shadow copy publisher and the suite's python-delivery pins"
```

### Task V276-15b: Tick per mode: `java` relay, direct path with nonces, `shadow` copy, hot reload

**Model:** opus — the tick decides, per row, who posts and with which nonces; a wrong branch doubles or loses an alert.

Second half of ledger row V276-15 (split at the 20 KB cap); it consumes V276-15's `publish_shadow`.

**Files:**
- Modify: `swingbot/commands/scanning/lifecycle_delivery.py` (imports; `_deliver_one`; `deliver_lifecycle_tick`; new helpers after `_deliver_one`)
- Modify: `tests/commands/test_lifecycle_delivery.py`, `tests/commands/test_lifecycle_delivery_integration.py`, `tests/commands/test_lifecycle_rehold.py` (exact count dicts gain `handed_off=0, deferred=0`)
- Modify: `tests/commands/test_lifecycle_delivery_modes.py` (append the tick tests)

**Interfaces:**
- Consumes: `kafka_relay.relay_one`, `HANDED_OFF`, `DEFERRED`, `DIRECT` (V276-14), `kafka_relay.publish_shadow` (V276-15); `prepared_posts.delivery_context`, `send_post`, `nonce_for` (V276-9); `alert_delivery.envelope_phase` (V276-10); `notify_queue.HANDED_OFF_AT`, `DIRECT_ONCE` (V276-5); `config.ALERT_DELIVERY`, `config.DELIVERY_MODES` (V276-1); v273's `_rehold`, `REHOLD` and the `reheld` count.
- Produces (ledger, final):
  - `lifecycle_delivery._mode() -> str` — `config.ALERT_DELIVERY` when it is in `config.DELIVERY_MODES`, else `"python"`; read once per tick, so a SIGHUP reload applies from the next tick.
  - `lifecycle_delivery._ever_handed_off(event) -> bool` — the payload has a non-null `handed_off_at` **or** `direct_once is True` (the row has entered the Kafka path; its direct posts must carry the envelope's nonces).
  - tick counts gain `handed_off` and `deferred` (always present, 0 by default); the summary log line ends `reheld=%d handed_off=%d deferred=%d mode=%s`.
  - private `_fail(repo, event, error, clock)` (the `_deliver_one` failure branch, extracted unchanged), `async _direct(bot, repo, event, clock, *, use_nonces: bool, sent: list | None = None)`, `async _relay(...)`, `async _shadow(...)`, `_shadow_phase(event) -> str`, `async _dispatch(bot, repo, event, clock, mode) -> str | None`. V276-16 extends `_direct`'s context with the delay banner; V276-18 extends `_claim`.

**Decisions this task pins:**
- **`python`:** `_direct(..., use_nonces=_ever_handed_off(event))`. A fresh row posts exactly as today: no `nonce` kwarg, byte-identical to the V276-8 golden. A row handed off before a flip `java` → `python` (Review Focus) posts with its nonces. It is never claimed before `lease_until` (claim filter, V276-5/V276-6), so Java has had its 20 s.
- **`java`:** `asyncio.wait_for(kafka_relay.relay_one(bot, repo, event, clock), timeout=30)`. `HANDED_OFF` and `DEFERRED` are counted under their own names, with no ack and no reschedule. `DIRECT` → `_direct(..., use_nonces=True)`, always with nonces in `java` mode, which covers the lost-`hand_off`-write and late-broker-delivery cases (V276-13, V276-14). Any other string (`HELD`/`STALE`) → `_acknowledge(repo, event, outcome, clock)`, as `_deliver_one` does today. An exception → `swallowed(log, "ops.lifecycle_relay", error, "lifecycle delivery event=%s relay failed", event_id)` then `_fail` (abandon when out of attempts, else reschedule), exactly like a failed send.
- **`shadow`:** the live post runs as in `python` with a collector list. When the outcome is `acknowledged` or `reheld` and the collector is non-empty, `await kafka_relay.publish_shadow(event, _shadow_phase(event), sent, claimed_at=<clock() taken before the send>)`; its result never changes the outcome or the counts. `_shadow_phase(event)` is `alert_delivery.envelope_phase(event["payload"])` for `alert` rows, else `"single"`, computed **before** the send.
- `_direct` wraps the existing `_deliver_one` in `prepared_posts.delivery_context(event_id=event["event_id"], use_nonces=use_nonces, sent=sent)`. `asyncio.wait_for` copies the context into its task, and the collector list is shared by reference (index Handoff decision 8).

- [ ] **Step 1: Write the failing tests**

Append to `tests/commands/test_lifecycle_delivery_modes.py`:

```python
from swingbot.commands.scanning import alert_delivery
from swingbot.commands.scanning import lifecycle_delivery as delivery
from swingbot.commands.scanning.prepared_posts import nonce_for, send_post
from swingbot.core.scanning.lifecycle_notifications import BlockedDelivery

ZERO = dict(attempted=0, acknowledged=0, retried=0, blocked=0, reheld=0, handed_off=0,
            deferred=0)


class Repo:
    def __init__(self, *events):
        self.events, self.acks, self.retries = list(events), [], []

    def prune_delivered(self, *, now, publish_since=None):
        return 0

    def claim_one(self, owner, *, now):
        return self.events.pop(0) if self.events else None

    def acknowledge(self, event_id, token, message_id, *, now):
        self.acks.append((event_id, message_id))
        return True

    def reschedule(self, event_id, token, *, now, delay_s, error_code, blocked):
        self.retries.append((event_id, error_code, blocked))
        return True


class Chan:
    def __init__(self):
        self.sent = []

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(id=900 + len(self.sent))


@pytest.fixture
def tick(monkeypatch):
    """Sends every lifecycle row through the real send_post to one fake channel."""
    chan = Chan()

    async def send(bot, event):
        post = PreparedPost(role="single", channel=chan, channel_id=55,
                            kwargs={"embed": discord.Embed(title=event["event_id"])})
        return str((await send_post(post)).ref.message_id)

    monkeypatch.setattr(delivery, "send_lifecycle_notification", send)

    def run(mode, repo):
        monkeypatch.setattr(config, "ALERT_DELIVERY", mode)
        return asyncio.run(delivery.deliver_lifecycle_tick(None, repo=repo, now=lambda: AT))

    run.chan = chan
    return run


def _relay_returns(monkeypatch, *outcomes):
    seen, queue = [], list(outcomes)

    async def relay_one(bot, repo, event, clock, *, publisher=None, breaker=None):
        seen.append((event["event_id"], clock()))
        outcome = queue.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(relay, "relay_one", relay_one)
    return seen


def _no_shadow(monkeypatch):
    calls = []

    async def publish_shadow(event, phase, sent, *, claimed_at, publisher=None):
        calls.append((event["event_id"], phase, [s.ref.message_id for s in sent], claimed_at))
        return True

    monkeypatch.setattr(relay, "publish_shadow", publish_shadow)
    return calls


@pytest.mark.parametrize("flag, mode", [("python", "python"), ("shadow", "shadow"),
                                        ("java", "java"), ("kafka", "python"), ("", "python")])
def test_the_mode_is_the_flag_or_python(monkeypatch, flag, mode):
    monkeypatch.setattr(config, "ALERT_DELIVERY", flag)
    assert delivery._mode() == mode


@pytest.mark.parametrize("payload, expected", [
    ({}, False), ({"handed_off_at": None}, False), ({"direct_once": False}, False),
    ({"handed_off_at": AT.isoformat()}, True), ({"direct_once": True}, True)])
def test_ever_handed_off(payload, expected):
    assert delivery._ever_handed_off(_event(**payload)) is expected


def test_python_mode_posts_as_today_without_nonces(tick, monkeypatch):
    _relay_returns(monkeypatch)                 # any call would pop an empty queue
    repo = Repo(_event())
    assert tick("python", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    assert "nonce" not in tick.chan.sent[0]
    assert repo.acks == [("E0", "901")]


def test_a_row_handed_off_before_a_flip_to_python_posts_with_its_nonces(tick):
    tick("python", Repo(_event(handed_off_at=AT.isoformat())))
    assert tick.chan.sent[0]["nonce"] == nonce_for("E0", "single")


def test_java_mode_counts_hand_offs_and_deferrals(tick, monkeypatch):
    seen = _relay_returns(monkeypatch, relay.HANDED_OFF, relay.DEFERRED)
    repo = Repo(_event(0), _event(1))
    counts = tick("java", repo)
    assert counts == {**ZERO, "attempted": 2, "handed_off": 1, "deferred": 1}
    assert seen == [("E0", AT), ("E1", AT)]
    assert tick.chan.sent == [] and repo.acks == [] and repo.retries == []


def test_java_direct_posts_now_with_the_envelope_nonces(tick, monkeypatch):
    _relay_returns(monkeypatch, relay.DIRECT)
    repo = Repo(_event())
    assert tick("java", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    assert tick.chan.sent[0]["nonce"] == nonce_for("E0", "single")
    assert repo.acks == [("E0", "901")]


@pytest.mark.parametrize("sentinel", [alert_delivery.HELD, alert_delivery.STALE])
def test_java_withheld_row_is_acknowledged_as_today(tick, monkeypatch, sentinel):
    _relay_returns(monkeypatch, sentinel)
    repo = Repo(_event())
    assert tick("java", repo)["acknowledged"] == 1
    assert repo.acks == [("E0", sentinel)] and tick.chan.sent == []


def test_java_relay_failure_is_a_failed_send(tick, monkeypatch, caplog):
    _relay_returns(monkeypatch, BlockedDelivery("channel_unavailable"))
    repo = Repo(_event())
    assert tick("java", repo) == {**ZERO, "attempted": 1, "blocked": 1}
    assert repo.retries == [("E0", "channel_unavailable", True)]
    assert "relay failed" in caplog.text


def test_java_relay_failure_abandons_an_alert_out_of_attempts(tick, monkeypatch):
    _relay_returns(monkeypatch, RuntimeError("alert_in_flight"))
    event = {**_event(kind="alert"), "attempt_count": 6}
    repo = Repo(event)
    assert tick("java", repo)["acknowledged"] == 1
    assert repo.acks == [("E0", "abandoned")]


def test_shadow_posts_live_exactly_as_python_then_publishes_a_copy(tick, monkeypatch):
    calls = _no_shadow(monkeypatch)
    tick("python", Repo(_event()))
    live = tick.chan.sent.pop()
    repo = Repo(_event())
    assert tick("shadow", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}
    shadowed = tick.chan.sent.pop()
    assert sorted(shadowed) == sorted(live) and "nonce" not in shadowed
    assert shadowed["embed"].to_dict() == live["embed"].to_dict()
    assert calls == [("E0", "single", [901], AT)]
    assert repo.acks == [("E0", "901")]


def test_shadow_publishes_nothing_for_a_failed_or_withheld_send(tick, monkeypatch):
    calls = _no_shadow(monkeypatch)

    async def fails(bot, event):
        raise OSError("network down")

    monkeypatch.setattr(delivery, "send_lifecycle_notification", fails)
    assert tick("shadow", Repo(_event()))["retried"] == 1

    async def withheld(bot, event):
        return alert_delivery.HELD

    monkeypatch.setattr(delivery, "send_lifecycle_notification", withheld)
    assert tick("shadow", Repo(_event()))["acknowledged"] == 1
    assert calls == []


def test_a_failed_shadow_copy_never_changes_the_live_outcome(tick, monkeypatch):
    async def publish_shadow(event, phase, sent, *, claimed_at, publisher=None):
        return False

    monkeypatch.setattr(relay, "publish_shadow", publish_shadow)
    repo = Repo(_event())
    assert tick("shadow", repo) == {**ZERO, "attempted": 1, "acknowledged": 1}


def test_the_flag_is_reread_every_tick(tick, monkeypatch):
    seen = _relay_returns(monkeypatch, relay.HANDED_OFF)
    assert tick("python", Repo(_event(0)))["acknowledged"] == 1
    assert tick("java", Repo(_event(1)))["handed_off"] == 1
    assert [event_id for event_id, _ in seen] == ["E1"]


def test_the_summary_line_carries_the_new_counts(tick, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _relay_returns(monkeypatch, relay.HANDED_OFF)
    tick("java", Repo(_event()))
    assert "reheld=0 handed_off=1 deferred=0 mode=java" in caplog.text
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_modes.py`
Expected: FAIL — `AttributeError: module '...lifecycle_delivery' has no attribute '_mode'`; the count dicts lack `handed_off`/`deferred`.

- [ ] **Step 3: Implement the mode dispatch in `swingbot/commands/scanning/lifecycle_delivery.py`**

Imports: change the `notify_queue` import to `from swingbot.core.db.repositories.notify_queue import DIRECT_ONCE, HANDED_OFF_AT, notify_queue_repo`; add `from . import kafka_relay, prepared_posts`; add `envelope_phase` to the existing `from .alert_delivery import ...` line. `kafka_relay` never imports this module at its top (V276-14), so there is no cycle.

Extract `_deliver_one`'s `except Exception as error:` body after its `swallowed(...)` call into `_fail(repo, event, error, clock)` (the `_out_of_attempts` → `_abandon`, else `_reschedule` lines, unchanged) and call it there. The new helpers:

```python
def _mode() -> str:
    mode = getattr(config, "ALERT_DELIVERY", "python")
    return mode if mode in config.DELIVERY_MODES else "python"


def _ever_handed_off(event) -> bool:
    payload = event.get("payload") or {}
    return payload.get(HANDED_OFF_AT) is not None or payload.get(DIRECT_ONCE) is True


async def _direct(bot, repo, event, clock, *, use_nonces: bool, sent: list | None = None):
    with prepared_posts.delivery_context(event_id=event["event_id"], use_nonces=use_nonces,
                                         sent=sent):
        return await _deliver_one(bot, repo, event, clock)


async def _relay(bot, repo, event, clock):
    try:
        outcome = await asyncio.wait_for(kafka_relay.relay_one(bot, repo, event, clock), timeout=30)
    except asyncio.CancelledError:
        raise
    except Exception as error:
        swallowed(log, "ops.lifecycle_relay", error, "lifecycle delivery event=%s relay failed",
                  event["event_id"])
        return _fail(repo, event, error, clock)
    if outcome in (kafka_relay.HANDED_OFF, kafka_relay.DEFERRED):
        return outcome
    if outcome == kafka_relay.DIRECT:
        return await _direct(bot, repo, event, clock, use_nonces=True)
    return _acknowledge(repo, event, outcome, clock)
```

`_shadow_phase(event)` and `async _shadow(bot, repo, event, clock)` as the Decisions (`claimed_at = clock()` and the phase first, then `_direct(..., use_nonces=_ever_handed_off(event), sent=sent)`, then the conditional `publish_shadow`). `async _dispatch(bot, repo, event, clock, mode)`: `java` → `_relay`, `shadow` → `_shadow`, else `_direct(..., use_nonces=_ever_handed_off(event))`.

In `deliver_lifecycle_tick`: `mode = _mode()` after `owner`; the counts dict gains `handed_off=0, deferred=0`; the loop calls `outcome = await _dispatch(bot, queue, event, clock, mode)`; the `finally` log becomes:

```python
        log.info("lifecycle delivery attempted=%d acknowledged=%d retried=%d blocked=%d "
                 "reheld=%d handed_off=%d deferred=%d mode=%s", counts["attempted"],
                 counts["acknowledged"], counts["retried"], counts["blocked"], counts["reheld"],
                 counts["handed_off"], counts["deferred"], mode)
```

Confirm the tag is new: `git grep -n "ops.lifecycle_relay"` shows only the line above.

- [ ] **Step 4: Add the two keys to the existing exact count dicts**

```bash
sed -i 's/reheld=\([0-9]\))/reheld=\1, handed_off=0, deferred=0)/' tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py tests/commands/test_lifecycle_rehold.py
git grep -n "reheld=[0-9])" -- tests
```

Expected: the `git grep` prints nothing. The substring log assertions (`"attempted=0 acknowledged=0 retried=0 blocked=0"`, `"... reheld=0"`) still match the longer line, so leave them.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_modes.py`
Expected: PASS (31 tests: V276-15's 8 and this task's 23).

Run: `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery.py`, then `tests/commands/test_lifecycle_rehold.py`, then `tests/commands/test_delivery_characterisation.py` (the golden: `python` mode must stay byte-identical).
Expected: PASS each.

Run (after `/replicate-prod-db`; it reaches Postgres): `python scripts/dev/testrun.py file tests/commands/test_lifecycle_delivery_integration.py`
Expected: PASS.

Run: `python scripts/dev/complexity_gate.py`
Expected: no function in `lifecycle_delivery.py` reported (`deliver_lifecycle_tick` stays at 6 with the dispatch moved into `_dispatch`).

- [ ] **Step 6: Commit**

```bash
git add swingbot/commands/scanning/lifecycle_delivery.py tests/commands/test_lifecycle_delivery_modes.py tests/commands/test_lifecycle_delivery.py tests/commands/test_lifecycle_delivery_integration.py tests/commands/test_lifecycle_rehold.py
git commit -m "feat(v276): delivery tick per ALERT_DELIVERY: java relay, direct nonces, shadow copy"
```

