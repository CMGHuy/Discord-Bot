# v276 — Java 25 + Kafka alert dispatcher: Discord delivery moves out of the Python bot

**Version:** ui 1.61.0 · bot 2.24.2
**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, senior-engineer, veteran-trader

## Why

The partner wants a production service that demonstrates **Java 25 and Kafka**
doing one real job inside Bomeo Capital, visible to recruiters, and that job
must genuinely move out of the Python bot (a real split, not a side demo).
The job chosen in the brainstorm (2026-12-16) is **Discord delivery of every
`notify_queue` row**: new-plan alerts (`alert`) and the lifecycle and status
kinds (`plan_transition`, `trade_closed`, `market_shock`, `bear_regime`,
`intraday_trend`).

Paper-trade tracking was rejected for the move: every ExpR and win-rate figure
is computed from it and it must stay identical to the Python replay, so a second
implementation in another language is a parity risk with no edge to pay for it.
Delivery changes no number.

The partner places real orders from these alerts (resting orders at alert
time), so delivery latency and "never lost, never doubled" are the acceptance
bar, not the showcase. **Where the two conflict, a late alert is preferred to
a doubled one, but no alert is held without bound** (§ Fencing).

**Long-run cost, stated.** A second language, a Maven build with PMD, a second
GHCR image, a broker with its own volume, and one more CI job. Owner: the
partner. Removal criterion: if the dispatcher or broker causes two production
incidents in any 30 days, or the partner retires the showcase, set
`ALERT_DELIVERY=python`, run the removal path in § Rollback, and move this plan
to `no-lift/` with the reason. Java 25 and Spring Boot 4 are new; the plan pins
versions and CI rebuilds monthly so a broken dependency is found by CI, not in
production.

## What exists today (the outbox is already built)

v263 made delivery durable. `notify_queue`
(`swingbot/core/db/repositories/notify_queue.py`) holds one row per event with
a deterministic `event_id` (`lifecycle_events._identity`, uuid5), and fenced,
expiring leases: `claim_one(owner, now)` (line 77) sets `lease_token`,
`lease_owner`, `lease_until = now + 120 s` (line 92) and bumps
`attempt_count`; `acknowledge(event_id, token, message_id)` and
`reschedule(...)` act only through `_owned` (line 97), which requires the
current token **and** `lease_until > now`. `lifecycle_delivery.py` is the
one-at-a-time consumer: `_SENDERS = {"alert": send_alert_event}`, everything
else goes through `send_lifecycle_notification`; each tick claims with a fresh
`uuid4()` owner (line 133); backoff `_DELAYS = (5, 15, 60, 300, 900)`,
`ALERT_MAX_ATTEMPTS = 6`, then `abandoned`.

An `alert` row is the two-phase alert outbox (`alert_outbox.py`); v273 (spec
committed, unimplemented) makes it three-phase (stub → simple → full,
`fill_full_payload`, `rehold`). `send_alert_event` runs gates at send time —
`already_posted` / `suppressed` cooldowns (`alert_posts`), `_stale_reason`,
`_IN_FLIGHT` — and `alerts.py` posts the mirror to the simple channel
(`_mirror`: `send` → `log_posted` → `record_feed_post`) and the full alert
(`_post_alert`: `send` → `log_posted` → `_emit_alert_posted` → `view.message =
msg` → `cooldown.record(plan, "posted")`). The full alert carries
`PlanActionView` and the mirror a ticket view; both are **persistent**
(`views.py:355`, `timeout=None`, `DynamicItem`s whose `custom_id` carries the
plan id, registered in `setup_hook`). A post may be `silent`
(`silent_channel.py`, SUPPRESS_NOTIFICATIONS).

**This spec builds on that queue and changes none of its gates.** It depends
on **v273 being merged first**; the relay handles v273's phases as they are by
then. If v273 is closed `no-lift` or reshaped, the relay and result sections
are re-checked against the merged code before the plan's relay task starts.

## Design

### Shape

```
bot (Python)                                   alert-dispatcher (Java 25, Spring Boot 4)
 notify_queue ──claim_one (per-tick owner)          │
   │ existing gates + render (prepare half)          │
   ▼                                                 │
 relay ──hand_off + signed, idempotent produce──▶ alerts.v1        (commands)
                                 (key = plan id)     │ verify HMAC, validate envelope
                                                     │ send posts in order, before deadline
                                                     │ Discord REST (rate-limit aware, nonce)
 result consumer ◀── delivery-results.v1 ◀───────────┤  (consume-process-produce in one Kafka txn)
   │ record_delivered / reschedule + after-post hooks│
   ▼                                                 │    poison ──▶ alerts.v1.dlq ◀── ReplayDlq.java (CLI)
 notify_queue                                        │
   │ event publisher (every mode)                    │ Kafka Streams (same JVM)
   └──────────────▶ plan-events.v1 (domain events) ──┼─▶ plan-state.v1     (compacted KTable)
                         │                           └─▶ delivery-stats.v1 (1-min windows, from results)
                         └─▶ reserved: etoro-demo-executor (future spec)   ▲ REST: /plans/{id}/state, /stats/delivery
                                                                           └── ops_watch.py reads /stats
```

The Java service holds **no database connection and no trading rule**. Python
keeps the gates, the rendering and all bookkeeping; Java owns transport
(consume, verify, send to Discord under rate limits, report the outcome) and
**read-only projections** (plan state, delivery stats) that are never
authoritative: Postgres stays the source of truth for every number.

Kafka carries two kinds of stream, kept apart on purpose: **commands**
(`alerts.v1`: "post exactly these messages", rendered, consumed once by the
dispatcher) and **domain events** (`plan-events.v1`: "this happened to this
plan", raw facts, replayable, any number of consumer groups). New consumers
join the event stream without touching the bot.

### Delivery mode flag and config

New `.env` fields, each a row in the `swingbot/config.py` schema, hot-reloaded
on SIGHUP:

| Field | Default | Meaning |
|---|---|---|
| `ALERT_DELIVERY` | `python` | `python` / `shadow` / `java` |
| `ALERT_HANDOFF_DEADLINE_S` | `20` | Java must not start a post later than this after hand-off |
| `ALERT_HELD_MAX_S` | `300` | longest a handed-off row waits for a stalled result consumer (§ Fencing rule 5) |
| `ALERT_SHADOW_CHANNEL_ID` | empty | test channel for shadow posts |
| `KAFKA_BOOTSTRAP` | `kafka:9092` | broker address for bot and dispatcher |
| `PLAN_EVENTS_PUBLISH` | `off` | `on` publishes `plan-events.v1` in every delivery mode |
| `PLAN_EVENTS_SINCE` | empty | publishing cutoff (§ Domain events); `on` with it empty is refused by config validation |
| `ALERT_SIGNING_SECRET` | empty | master secret for envelope HMAC (§ Envelope integrity); `sensitive=True`, never logged; `shadow`/`java` with it empty is refused by config validation, and the dispatcher reports unhealthy without it |

`ALERT_SHADOW_DISCORD_TOKEN` (a separate, free test application) and
`KAFKA_TEST_BOOTSTRAP` (tests only) are also schema rows. The dispatcher
reads its two tokens from the container environment at start; a token change
needs `docker compose up -d alert-dispatcher`, which § Rollout documents
(SIGHUP does not reach it).

| Mode | Real posts by | Kafka traffic |
|---|---|---|
| `python` | the existing loop, unchanged | none |
| `shadow` | the existing loop, unchanged | the relay publishes a copy of every row the loop delivered, every `channel_id` rewritten to `ALERT_SHADOW_CHANNEL_ID`, `shadow: true`; Java sends shadow posts **with the shadow token**, so their rate limits never touch the live bot's; results only feed the parity log |
| `java` | the dispatcher | the relay publishes instead of posting |

### Repository additions (`notify_queue.py`)

Each is a new fenced write with its own tests; `claim_one` gains one filter.

- `hand_off(event_id, token, *, now, deadline, held_max_s)` — owned row only;
  sets `payload.handed_off_at`, `payload.handoff_deadline`, and `lease_until
  = deadline + 15 s` (this **replaces** the 120 s lease from `claim_one`, it
  does not extend it); decrements `attempt_count` (a hand-off is not a failed
  attempt, so `ALERT_MAX_ATTEMPTS` keeps its meaning).
- `record_delivered(event_id, message_ids, *, now)` — marks an
  **undelivered** row delivered **whatever its lease**, clearing the lease;
  idempotent (a delivered row returns False and changes nothing). This is what
  makes a Java `delivered` result win over an expired lease.
- `record_phase_delivered(event_id, message_ids, *, now, hold_s)` — the v273
  simple phase: merges `MIRROR_POSTED` and the mirror message id, then does
  what `rehold` does (clear lease, decrement `attempt_count`, due at once if
  `full_pending` is already False, else after `hold_s`), whatever its lease;
  False for a delivered row.
- `claim_one` skips a row whose `payload.handed_off_at` is set while
  `now < lease_until`, **and** while the result consumer is not healthy
  (heartbeat ≥ 30 s or lag > 0 on `delivery-results.v1`) up to
  `handed_off_at + ALERT_HELD_MAX_S` (rule 5). The health check is a value the
  loop passes in, so the repository stays free of Kafka.
- `payload.direct_once` (written through `mark_payload`) is the one-cycle
  override: the next claim of that row posts directly in Python and clears
  the key in the same write as its acknowledge or reschedule.

### The envelope (`contracts/alert-event.v1.schema.json`)

One JSON Schema file, the single source for both sides. Fields:

- `schema_version` (`1`), `event_id`, `kind` (one of `lifecycle_events.KINDS`),
  `plan_id` (the Kafka key; status notices with no plan use `kind`),
  `lease_token`, `deadline` (ISO-8601 UTC), `queued_at`, `analysed_at`
  (nullable), `handed_off_at`, `shadow` (bool), `phase` (`single` | `simple` |
  `full`, from v273).
- `posts`: ordered, 1–3 items. Each: `role` (`mirror` | `full` | `single`),
  `channel_id`, `content` (nullable), `embeds` (as `Embed.to_dict()`),
  `components` (nullable: `View.to_components()` output — the persistent
  `custom_id`s route button presses to the bot exactly as for a message it
  posted itself), `flags` (int; `4096` for a silent post), `attachment`
  (nullable: `filename`, `png_base64`), `nonce` (`sha1(event_id + ":" +
  role)` truncated to 25 chars, so the mirror and the full alert can never be
  taken for duplicates of each other), `already_posted_message_id` (nullable:
  a mirror recorded as `MIRROR_POSTED` on an earlier attempt; Java skips it and
  echoes the id).

Topic `alerts.v1`: 3 partitions, `max.message.bytes` 2 MiB, retention 7 days.
The relay posts an envelope over 1.9 MiB directly (`oversize`, logged).

### Envelope integrity

The broker runs on the internal compose network without SASL (another moving
part on a tight box), so anything on that network could otherwise produce a
message the dispatcher would post. The relay therefore signs each envelope:
header `x-sig` = HMAC-SHA256 over the record value with a key derived by
**HKDF-SHA256** from `ALERT_SIGNING_SECRET` (`info = "alerts.v1"`, so a key
can be rotated per topic version). Python implements HKDF in ~10 lines on the
stdlib `hmac` (RFC 5869; no new dependency); Java derives the same key with
the **Key Derivation Function API** (`javax.crypto.KDF`, JEP 510, final in 25).
Pinned parameters on both sides: HKDF-SHA256 with **no salt** (RFC 5869's
zero-filled default), `info` = UTF-8 bytes of `"alerts.v1"`, output length
32 bytes; HMAC-SHA256 over the exact record value bytes; comparison in
constant time (`hmac.compare_digest`, `MessageDigest.isEqual`). A record with
a missing or wrong signature is `rejected` and dead-lettered.

**Rotation, in this order:** (1) set `ALERT_SIGNING_SECRET_PREVIOUS` = old and
`ALERT_SIGNING_SECRET` = new for the dispatcher and restart it (it now accepts
both); (2) SIGHUP the bot, which starts signing with the new secret; (3) after
one deploy, clear `..._PREVIOUS` and restart the dispatcher. Reversing (1) and
(2) would reject every alert into direct posting, which is safe but noisy;
§ Rollout documents the order.

### Domain events (`plan-events.v1`)

**Publisher** (`swingbot/commands/scanning/plan_event_publisher.py`), its own
asyncio task beside the delivery loop (never a step of the delivery tick), on
in every delivery mode when `PLAN_EVENTS_PUBLISH=on`. It reads `notify_queue`
rows with `queued_at >= PLAN_EVENTS_SINCE` whose `doc` has no
`event_published_at`, in `queued_at` order, delivered or not, maps each to a
domain event, publishes it (idempotent producer, `acks=all`,
`max.block.ms=2000`, `delivery.timeout.ms=5000`, on a worker thread) and marks
it with a **new repository method** `mark_event_published(event_id, *, now)`:
it writes `doc.event_published_at` on any row, delivered or not, outside
`payload` and its validator (`mark_payload` matches only undelivered rows and
writes `payload`, so it cannot be used). `PLAN_EVENTS_SINCE` (ISO-8601 UTC,
set at rollout step 1) is the cutoff: older rows are never published and never
block pruning. `prune_delivered` additionally requires `event_published_at`
only for rows at or after the cutoff while publishing is on. Any publisher
error is caught and logged, and the task backs off 60 s; it can never fail or
stall a delivery tick. A row's event is published once its payload is complete (an
`alert` stub waits for its fill); status kinds (`market_shock`, `bear_regime`,
`intraday_trend`) are published to the same topic keyed by kind, as
`MarketStatusChanged`.

| `notify_queue` kind | Event type |
|---|---|
| `alert` (filled) | `PlanCreated` (ticker, direction, strategy, entry, stop, targets, risk R, horizon, `analysed_at`) |
| `plan_transition` | `PlanEnded` (`new_status` `CLOSED`) or `PlanCancelled` (`CANCELLED`), with `reason` — the only two statuses `_validate_plan_transition` (`lifecycle_events.py:65`) admits |
| `trade_closed` | `TradeClosed` (outcome `win`/`loss`/`closed`, entry, exit, realised R from the trade snapshot) |
| status kinds | `MarketStatusChanged` |

Fills, take-profit hits and stop hits never pass through `notify_queue`
today, so v276 does not invent them: the event set is exactly what the queue
carries. Emitting `PlanFilled` / `TakeProfitHit` from the tracking code is a
named follow-up (it is what the eToro consumer would need), not this spec.

Contract `contracts/plan-event.v1.schema.json`, same fixture discipline as the
envelope. Key `plan_id`, 3 partitions, retention 30 days, `event_id` in a
header for consumer dedup. The mapping table above is pinned by a test on each
side. The event carries facts only, never an order instruction.

**Reserved consumer.** Consumer group `etoro-demo-executor` is reserved for
the roadmap's stage 1 (`etoro-roadmap.md`): a future spec may consume
`PlanCreated` / `PlanCancelled` / `PlanEnded` / `TradeClosed` to mirror plans to the eToro
**demo** account behind the `BrokerAdapter` seam. v276 ships no such consumer
and places no order; the reservation is the topic's field set (entry, stop,
targets, direction) plus a README paragraph.

### Kafka topology

| Topic | Kind | Key | Partitions | Retention / policy | Producer → consumers |
|---|---|---|---|---|---|
| `alerts.v1` | command | plan id | 3 | 7 d, delete, 2 MiB max | bot relay → `alert-dispatcher` |
| `delivery-results.v1` | result | event id | 3 | 7 d | dispatcher (txn) → `swingbot-bot`, `dispatcher-streams` |
| `alerts.v1.dlq` | dead letter | as source | 1 | 30 d | dispatcher → `ReplayDlq` (manual) |
| `plan-events.v1` | domain event | plan id | 3 | 30 d | bot publisher → `dispatcher-streams`, reserved `etoro-demo-executor` |
| `plan-state.v1` | projection | plan id | 3 | **compact** | Streams → readers (replayable latest state) |
| `delivery-stats.v1` | projection | window start | 1 | 7 d | Streams → readers; one **final** record per closed window |

Streams' own changelog and repartition topics are created by the Streams app
through the admin API (broker-wide `auto.create.topics.enable=false` does not
block that); `kafka-init` creates the six above.

**Fixtures.** `scripts/dev/gen_alert_fixtures.py` renders one fixture per kind
and per v273 phase from the real renderers under a frozen clock, with a fixed
1×1 PNG in place of the chart; the fixtures are committed under
`contracts/fixtures/` and only change when the generator or a renderer does.
pytest and JUnit both validate them against the schema; JUnit parses each into
the domain types and pins `Kind` to the fixture set.

### Python side

**Prepare/send split (behaviour-preserving, proven before anything else).**
Each sender is split at its `send` call into three named halves:

| Sender | `prepare_*` (relay may run it) | send | `after_*_post(plan, message_ref, acked_at)` (result consumer may run it) |
|---|---|---|---|
| `_mirror` | build content/embeds/view/flags | `simple_channel.send` | `log_posted`, `record_feed_post` |
| `_post_alert` | build content/embeds/view/file/flags | `channel.send` | `log_posted`, `_emit_alert_posted(acked_at)`, `bot.add_view(view, message_id=…)` in place of `view.message = msg`, `cooldown.record(plan, "posted")` |
| `send_lifecycle_notification` | render | `channel.send` | its existing post-send logging |

`message_ref` is `(channel_id, message_id)`; a hook that needs a `Message`
uses `channel.get_partial_message(message_id)`. `_emit_alert_posted` takes
the Discord ack time as an argument, so `signal_to_post_s` keeps measuring
signal → Discord ack in every mode (in `python` mode `acked_at` is the time
`send` returned, exactly as today).

Proof: before the split, a characterisation test captures the `send` kwargs
(content, embed dicts, file bytes, `silent`, view `custom_id`s, no `nonce`)
and the hook calls with their order, for every kind and v273 phase; the split
must reproduce them byte for byte at `python` mode. Two mutation checks keep
the test honest: dropping `silent`, or posting the full alert before the
mirror, must fail it.

**Relay** (`swingbot/commands/scanning/kafka_relay.py`), inside the bot
process because the chart files and the discord.py objects live there. In
`java` mode a delivery tick claims a row as today (per-tick `uuid4()` owner;
the loop already runs one tick at a time, so two relay ticks cannot overlap),
runs the gates and the `prepare_*` half, and:

- **Ordering gate:** a row is not handed off while an earlier-queued,
  undelivered row for the same `plan_id` exists; it is rescheduled by 1 s
  without bumping `attempt_count`. So a plan's alert always precedes its
  cancel/close and trade-closed messages, and the full alert never precedes
  its mirror.
- publishes with `confluent-kafka` (`enable.idempotence=true`, `acks=all`)
  on a dedicated thread (`asyncio.to_thread`), never on the discord.py event
  loop, waiting for the broker ack (2 s timeout);
- on ack, `hand_off(...)`.
- **Circuit breaker:** a publish failure sets the row's `direct_once` and
  opens a 60 s breaker during which every row posts directly in Python, so a
  broker outage during a burst costs one timeout, not one per alert.

A gate that withholds the row (cooldown, stale) acts exactly as today and
nothing is published.

**Result consumer** (`swingbot/commands/scanning/kafka_results.py`): a
consumer thread on `delivery-results.v1` (group `swingbot-bot`,
`isolation.level=read_committed`), commit after the DB write. Its heartbeat
and lag feed `claim_one` (rule 4) and `/health`. The async after-post hooks are
scheduled on the bot loop with `asyncio.run_coroutine_threadsafe` and awaited
before the commit. A supervisor restarts the thread if it dies. Per result:

| Result | Python action |
|---|---|
| `delivered(message_ids, acked_at)`, phase `single` / `full` | `record_delivered`, then the `after_*_post` hooks for each post |
| `delivered`, phase `simple` | `record_phase_delivered` (v273 simple-phase semantics), then the mirror's hooks |
| `partial(message_ids, error)` | `mark_payload` the posted mirror id, `reschedule` with the error's backoff |
| `retryable(error, retry_after)` | `reschedule(delay_s = max(retry_after, next backoff))` |
| `expired` | `reschedule(delay_s=0)` with `direct_once` |
| `rejected(reason)` | DLQ'd by Java; `reschedule(delay_s=0)` with `direct_once`, plus an ops-channel note |

`record_delivered` returning False (already delivered) makes the hooks a no-op
for that result: a replayed result after a crash between the DB write and the
offset commit is harmless. `reschedule` with a stale token is logged and
dropped. Shadow results go only to `logs/alert_dispatcher_shadow.jsonl`.

### Fencing (no double post, bounded wait)

1. Java never starts a post after `deadline` (checked per post, same host
   clock).
2. Python never reclaims a handed-off row before `lease_until = deadline +
   15 s` (35 s at the default); the 15 s covers the longest Discord call
   (Java's read timeout 10 s).
3. Both senders use the envelope's per-post `nonce` with `enforce_nonce:
   true`: Java on every send, the Python loop on every direct post of a row
   that was ever handed off. A repeated nonce within Discord's window returns
   the existing message. The plan's first relay task verifies how discord.py
   exposes `enforce_nonce`; if `send` does not, that direct post goes through
   discord.py's HTTP route with the flag set.
4. A `delivered` result always wins: `record_delivered` ignores the lease, and
   while the result consumer is unhealthy or lagging no handed-off row is
   reclaimed, so a result still in the topic is applied before any reclaim.
5. **The wait is bounded.** A handed-off row held by rule 4 for
   `ALERT_HELD_MAX_S` (300 s) is reclaimed anyway. Before posting, Python
   re-runs `_stale_reason` on the plan (a plan whose entry has passed or that
   has ended is withheld exactly as today); a still-valid alert is posted
   with the nonces and a visible line **"⚠ Delayed N min — re-check the entry
   before placing the order"**. The ops channel is pinged when the hold starts
   (§ Ops watch).

The residual double: Java posted, its result was lost, the consumer stayed
down for more than 300 s, and Discord's nonce window had passed. It requires a
consumer outage the supervisor could not restart for five minutes; the alert
then shows the delayed banner, so the partner sees it is a re-post.

### Java side (`services/alert-dispatcher/`)

Maven, Java 25, Spring Boot 4 + Spring Kafka (exact versions pinned in the
plan's first task, which verifies Java 25 support before writing code).

**Java 25 feature map.** The partner's brief is "as much Java 25 as
possible"; the rule that keeps that honest is **every feature does a job the
service has**, and **production uses final features only** (partner,
2026-12-16). Preview features appear only in the DLQ CLI and tests, where
`--enable-preview` is harmless, and the README says why. The table is
reproduced in the README with file links. Every row with observable
behaviour has a behavioural test (e.g. the KDF test derives the Python
fixture's key; the 513 constructors reject bad input before delegating).
Runtime rows (AOT cache, compact headers, JFR) are checked by the image smoke
test from evidence the JVM itself emits: `-Xlog:aot` reporting the cache
loaded, the JFR file present and containing `jdk.MethodTiming` events, and the
flag set in `jcmd VM.flags`. Unnamed variables need no test.

| Feature (JEP, status in 25) | Where | The job it does |
|---|---|---|
| Records (395) | `AlertEvent`, `Post`, `Attachment`, `PlanEvent` subtypes, `PlanState`, `DeliveryStats` | immutable wire and state types |
| Sealed interfaces (409) | `DiscordResponse`, `DeliveryResult`, `PlanEvent` | closed hierarchies the compiler checks |
| Pattern-matching `switch` + record patterns (441, 440) | send loop, result mapping, `PlanState.apply(PlanEvent)` | exhaustive dispatch; a new case fails compilation |
| Unnamed variables and patterns `_` (456) | the same switches, `catch (… _)` | ignore components a branch does not read |
| Sequenced collections (431) | `posts.getFirst()`, window `getLast()` | first/last without index arithmetic |
| Virtual threads (444) | listener + Discord I/O (`spring.threads.virtual.enabled`) | one cheap thread per in-flight send |
| Scoped values (506, final) | `event_id` / `plan_id` bound around each record's processing; Logback converter | correlation that is unbound by construction when the scope ends, with no `put`/`remove` pairs to forget; logging is synchronous on the bound thread (no async appender), and Kafka client callbacks re-bind explicitly because a binding does not cross threads |
| Flexible constructor bodies (513, final) | `PlanState(PlanCreated created)` and `DeliveryStats(Instant windowStart)`, **non-canonical** constructors that validate their argument and compute derived fields (initial risk, empty histogram) in statements *before* `this(...)` | the one place 513 matters: work before delegating to the canonical constructor (records' own compact constructors need no JEP) |
| Key Derivation Function API (510, final) | `EnvelopeVerifier` | HKDF key for the envelope HMAC |
| Stream gatherers (485) | `/stats/delivery` (`Gatherers.windowSliding` over minute buckets for the moving p95); `ReplayDlq` (`windowFixed` batches) | windowed computation in plain streams |
| Module import declarations (511, final) | `ReplayDlq.java` (`import module java.base;`, `import module java.net.http;`) | short imports in a single-file tool |
| Compact source files + instance `main` (512, final) | `tools/ReplayDlq.java`, run as `java tools/ReplayDlq.java …` (multi-file source launcher, 458) | an ops CLI with no build step |
| Markdown doc comments (467) | all public types | readable `///` Javadoc |
| AOT cache + command-line ergonomics + method profiling (483, 514, 515) | Docker build trains `app.aot`; `-XX:AOTCache` | fast start, warm JIT after a deploy |
| Compact object headers (519, product) | `-XX:+UseCompactObjectHeaders` | smaller heap on a tight box |
| JFR cooperative sampling (518), method timing and tracing (520) | always-on recording, 16 MB ring in `logs/`, `jdk.MethodTiming` on `DiscordClient.send` and the Streams processors | evidence for latency questions without attaching a profiler |
| *Experimental, local only:* JFR CPU-time profiling (509) | the `profiling` Maven/Docker profile used on a dev machine, never the production image | keeps "final features only in production" true |
| *Preview, CLI/tests only:* structured concurrency (505), stable values (502) | `ReplayDlq show`: three independent lookups (the DLQ record, its `delivery-results.v1` record, `/plans/{id}/state`) as subtasks of one scope that fails together; the Kafka consumer and HTTP client as stable values created only when a subcommand needs them | shown where a JDK change costs nothing |

Primitive types in patterns (507) was considered and dropped: nothing in the
service switches over primitives in a way that reads better with it.

Not used, and the README says so rather than forcing them: Foreign Function &
Memory API (no native library to call), Class-File API (no bytecode to
generate), Vector API (incubator; nothing to vectorise), Generational
Shenandoah (SerialGC is the right collector for a 72 MB heap).

**Adapters:**

- `kafka/`: `@KafkaListener` on `alerts.v1`, group `alert-dispatcher`,
  concurrency 3, inside a `KafkaTransactionManager`, so the result record and
  the consumed offset commit in one transaction (`sendOffsetsToTransaction`).
  A crash before the commit replays the event; the deadline and nonce absorb
  it. Deserialisation, schema or signature failure →
  `DeadLetterPublishingRecoverer` to `alerts.v1.dlq` (original headers plus
  the exception class and message) and a `rejected` result.
- `streams/`: one Kafka Streams app (`application.id=dispatcher-streams`,
  `processing.guarantee=exactly_once_v2`, **in-memory** state stores, no
  RocksDB) in the same JVM:
  - **Plan state (Processor API, not the DSL aggregate, because the DSL
    cannot evict):** `plan-events.v1` → `filter` drops `MarketStatusChanged`
    (status events never enter the plan store) → `process(PlanStateProcessor)`
    owning an in-memory `KeyValueStore` `plan-state-store`. Each event goes
    through `PlanState.apply(PlanEvent)` (an exhaustive switch), the new
    state is written to the store and forwarded to `plan-state.v1`
    (compacted). A wall-clock punctuator (every 10 min) **deletes** plans that
    ended more than 7 days ago from that same store and forwards a tombstone,
    so the store and the compacted topic both stay bounded. A second small
    store `ended-plan-ids` keeps only the ids of evicted plans for 30 days
    (the event topic's retention); a late event for one of them is dropped
    and counted, never allowed to resurrect a partial state.
  - **Delivery stats:** `delivery-results.v1` → `selectKey` to one constant
    key (a repartition, so the three input partitions' counts merge) →
    1-minute tumbling windows (grace 30 s) → aggregate `DeliveryStats` (count
    per result kind, latency histogram in fixed buckets) →
    `suppress(untilWindowCloses)` → `delivery-stats.v1`. The topic carries
    one final record per window; a window closes when a later record arrives,
    so on a quiet night the last window lands late, which is acceptable for a
    history topic. The REST endpoint reads the **window store** directly,
    including the open window, so ops never waits on suppression.
  - **Percentiles** are taken from the **sum** of the bucket histograms over
    the requested span (`Gatherers.windowSliding` merges minute buckets), never
    by averaging per-minute percentiles.
  - Interactive queries over HTTP on the internal network:
    `GET /plans/{id}/state` and `GET /stats/delivery?minutes=60`. While a store
    is restoring or rebalancing (`InvalidStateStoreException`) both return
    **503 with `Retry-After`**, never 500; ops-watch ignores a 503 for 2
    minutes after a dispatcher start. A restart rebuilds the in-memory stores
    from their changelogs (seconds at this size).
  - Client budgets fit the 72 MB heap: `num.stream.threads=1`,
    `statestore.cache.max.bytes=2MiB`; every producer (dispatcher result,
    DLQ, Streams) `buffer.memory=4MiB`; consumers `fetch.max.bytes=4MiB`,
    `max.partition.fetch.bytes=2.5MiB` (one 2 MiB alert fits); since
    V276-36b the `alerts.v1` consumer uses 1 MiB for both and
    `max.poll.records=1` (a larger alert still arrives, alone). A test boots
    the full context with `-Xmx72m` and runs the burst test without
    `OutOfMemoryError`.
  - These projections are display and ops data only; Postgres stays the truth.
- `tools/ReplayDlq.java`: a single-file CLI shipped in the image. The image
  holds the app as an **extracted layered jar** (`java -Djarmode=tools -jar
  app.jar extract --layers`), so `/app/lib/` is a real directory of jars;
  the same layout is what the AOT cache is trained on, so training and runtime
  classpaths match. Run as `docker compose exec alert-dispatcher java -Xmx48m
  -XX:-FlightRecorder --enable-preview --source 25 -cp '/app/lib/*'
  tools/ReplayDlq.java list|show|export|replay-shadow …`; the service's own
  JVM flags live in its entrypoint, never in `JAVA_TOOL_OPTIONS`, so the CLI
  does not inherit them, and the 48 MB CLI fits beside the service under the
  320m cap. The source file is never compiled into the production jar (its
  preview class files would not load there); its JUnit tests live in a
  separate Maven module, `tools-test`, that compiles it as a test source with
  `--enable-preview`. Secrets are read from the container environment
  (`ALERT_SIGNING_SECRET`), never from the command line.
  `list`, `show` and `export` (JSON for a bug report) are read-only.
  **A dead-lettered alert is never replayed to a live channel**: the bot
  already posted it directly when the `rejected` result arrived, so a live
  replay would double it. `replay-shadow <offset>` re-publishes the record with
  `shadow: true`, every channel rewritten to the shadow channel and a fresh
  deadline, re-signed with the key derived from the container's
  `ALERT_SIGNING_SECRET`, to reproduce a failure after a fix. Read-only modes are covered by unit tests,
  `replay-shadow` by a Testcontainers test.
- `discord/`: Spring `RestClient` (JDK HTTP client, 3 s connect / 10 s read),
  `POST /channels/{id}/messages`, JSON or multipart with the PNG, `components`,
  `flags`, `nonce`, `enforce_nonce: true`. The rate limiter seeds one bucket
  per `(route, channel_id)` until the first response names its
  `X-RateLimit-Bucket`, honours `Retry-After`, and on a global 429 blocks all
  sends until the reset. Inside the deadline a 429 or 5xx is retried in place
  (exponential, jittered); past it, `expired`. `Clock` and `RandomGenerator`
  are injected so tests never sleep. Tokens are never logged; the
  `Authorization` header is masked in HTTP logging.
- `ops/`: Actuator `health` (Kafka admin ping + a cached `GET /users/@me`
  every 5 min) is the compose healthcheck; Micrometer: `dispatch.latency`
  (`handed_off_at` → Discord ack, per role), `dispatch.result{kind}`,
  `dispatch.dlq`, consumer lag, written to the log every minute (no scraper
  exists).

**Complexity:** PMD `CyclomaticComplexity` with `methodReportLevel=15` (PMD
reports at ≥ 15, the same bar as the Python gate's "< 15") fails `mvn verify`;
one test fixture method at 15 proves the setting.

**Footprint (tuned HotSpot, partner's choice over a native image, 2026-12-16):**
`-XX:+UseSerialGC -Xmx72m -XX:MaxMetaspaceSize=96m -Xss512k
-XX:ReservedCodeCacheSize=32m -XX:+UseCompactObjectHeaders
-XX:AOTCache=app.aot -XX:StartFlightRecording=…maxsize=16m
-XX:+ExitOnOutOfMemoryError`, plus the native-memory flags measured in
V276-36b (`entrypoint.sh` `NATIVE_FLAGS`, `MALLOC_ARENA_MAX=2`) (JFR's native
buffers count against the cap and are inside the 280 MiB RSS bar), Spring Boot
with lazy initialisation off but unused auto-configurations excluded.
Measured idle RSS about 227 MiB (V276-36b); compose `mem_limit: 320m`, `cpus: "0.25"`,
`oom_score_adj: 300`. The plan's first Java task measures RSS idle and under
the Testcontainers burst test and fails if it exceeds 280 MiB (partner, 2026-12-22: raised from 240 MB / cap 288m after idle measured 248–262 MiB).

### Kafka broker

`apache/kafka` (4.x, KRaft, single node), service `kafka`, internal compose
network only (`docker-compose.override.yml` publishes 9092 for local dev).
`KAFKA_HEAP_OPTS=-Xmx256m -Xms256m`, `-XX:+UseSerialGC
-XX:MaxDirectMemorySize=64m`, `num.network.threads=1`, `num.io.threads=2`,
`log.segment.bytes=64MiB`, `mem_limit: 512m`, `cpus: "0.5"`,
`oom_score_adj: 300`, named volume `kafkadata`. Topics come from a one-shot
`kafka-init` service running a checked-in script (partitions,
`max.message.bytes`, retention), `auto.create.topics.enable=false`.
Replication factor 1 is accepted: the durable copy of every event is
`notify_queue`; a lost broker volume loses no alert.

`db` gets `oom_score_adj: -500`, so under memory pressure the kernel kills the
new services before Postgres. It does not ship with the merge: it is a rollout
step taken when the dispatcher is turned on (`DEPLOY_HETZNER.md`, step 1a),
because it recreates `swing-db` and makes `/rollback` refuse pre-v276 releases.

### Capacity gate

**Measured 2026-12-16, 12:47–12:57 UTC (pre-market, read-only, 20 samples at
30 s):** 2 vCPU, 3814 MiB RAM, **no swap**, 18 GB disk free. `MemAvailable`
min 1.14 GB / typical 1.25 GB. Scan peak: bot ~100 % CPU, refresher ≤ 49 %,
db ≤ 27 %, leaving ~0.35–0.4 vCPU idle. Peak memory: admin 726 MiB, bot
719 MiB, refresher 486 MiB, db 149 MiB, cloudflared 29 MiB. No kernel OOM in
14 days. The first draft's gate (≥ 1.2 GB free for 920 MB of caps, ≥ 0.5 vCPU
idle) **failed on both counts**, and the sample did not cover market hours.

The partner chose (2026-12-16) to **slim, add swap and re-measure** rather
than resize (billed; not proposed):

1. **Slimmer services:** dispatcher RSS target ≤ 280 MiB (cap 320m) and broker
   cap 512m, as above: ~650–700 MB of expected real use, 800 MB of caps.
2. **Admin memory first.** Confirm read-only that the 2026-12-15 fix
   (`MALLOC_ARENA_MAX=2`, bot 2.24.1) is live in the admin container; if it is
   not, deploying that fix is its own change (`mirror-prod`) before step 1.
3. **A 2 GB swap file** on the VM (`/swapfile`, `vm.swappiness=10`, in
   `/etc/fstab`), applied through `mirror-prod` with the steps recorded in
   `docs/deploy/DEPLOY_HETZNER.md`. Free, and it turns a spike into slowness
   instead of an OOM kill. `db` gets `oom_score_adj: -500` (step 1a).
4. **CPU is judged by impact, not idle headroom.** The new services are
   idle-cheap (a broker at this volume and a parked JVM use a few percent of a
   core); the existing scan is what could suffer. So the CPU gate is the
   scan's own duration.

**The gate, measured during a full NY session (14:30–21:00 UTC), in two
passes, both read-only through `scripts/ops/ssh-hetzner.sh`:**

- **Pass A — baseline,** before step 1, current services only: `free -m`,
  `docker stats`, `vmstat 1 5` every 60 s, plus the bot's scan durations from
  `bot.log`.
- **Pass B — with the new services running idle** (rollout step 1,
  `ALERT_DELIVERY=python`, `PLAN_EVENTS_PUBLISH=on` so Kafka and Streams do
  real work).
- **Go to shadow only if, in pass B:** minimum `MemAvailable` ≥ 300 MB; swap
  in use ≤ 200 MB with `vmstat` `si` averaging under 50 pages/s (swap as a
  safety net, not working memory); scan duration p95 ≤ pass A's p95 × 1.10;
  no container restart or OOM kill. A miss rolls step 1 back (§ Rollback) and
  goes to the partner with both passes' numbers.
- **Pass C and D repeat the same bars** on the first `shadow` session (pass B
  ran the dispatcher idle, so it never saw real sends or 2 MiB records) and on
  the first `java` session; a miss at either rolls back to the previous mode
  and goes to the partner.

## Error handling summary

| Failure | Outcome |
|---|---|
| Broker down at publish | one 2 s timeout, breaker open 60 s, rows post directly |
| Dispatcher down | rows reclaimed at ~35 s, posted with the same nonces |
| Discord 429 / 5xx | retried by Java inside the deadline, then `retryable` → Python backoff |
| Lost Discord response | Java retry with the same nonce returns the same message |
| Java crashes after the Discord ack, before the result | Python reclaims at ~35 s with the same nonces; Discord returns the existing message |
| Result arrives after the lease expired | `record_delivered` still applies it (rule 4) |
| Result consumer stalled | reclaim held, ops ping; after 300 s, re-run `_stale_reason`, post with the delayed banner (rule 5) |
| Bad envelope | DLQ + `rejected`; Python posts it directly; ops-channel note |
| Oversize envelope | relay posts directly, logs `oversize` |

**Ops watch** (`ops_watch.py`) gains three rules in `java` mode: a held
handed-off row pings the ops channel at once; any `notify_queue` row due and
undelivered for more than 3 minutes posts one warning per 15 minutes; and,
reading `GET /stats/delivery?minutes=5` from the dispatcher, a hop p95 over
5 s or any `rejected` result in the window posts one warning per 15 minutes.
An unreachable stats endpoint is itself a warning, never a crash.

## Rollback

`scripts/ops/rollback_to.sh` and `scripts/ops/rollback_code.sh` learn the new
services:

1. **Drain first.** Both scripts set `ALERT_DELIVERY=python` **and
   `PLAN_EVENTS_PUBLISH=off`**, SIGHUP the bot,
   and wait until no undelivered row has `handed_off_at` (bounded by 60 s; a
   row still handed off at the bound is reported and the script stops for the
   partner). This is needed because an image older than v276 knows neither
   `handed_off_at` nor the nonces.
2. Then stop `alert-dispatcher` and `kafka` with `bot admin refresher`
   (`rollback_to.sh` today stops only those three, line 59/92), restore or
   swap the image, and start the services the target image's compose file
   names.
3. A target image older than v276 starts without the dispatcher; `kafkadata`
   is kept, not deleted.

The removal path (§ Why) is the same drain, then the services and their
compose blocks deleted in a commit.

## Testing

- **Suites.** The Python tests join the suite in `tests/suites.toml` that owns
  `tests/` scanning-delivery tests; the one real-broker test carries a new
  `kafka` marker registered in `pytest.ini`, runs only when
  `KAFKA_TEST_BOOTSTRAP` is set, and is documented in `testing-cost.md` as
  local-only (CI has no broker, as with the DB tests).
- **Python:** the characterisation + mutation tests above;
  `hand_off`/`record_delivered`/`record_phase_delivered` fencing (owned,
  stale, delivered, idempotent); `claim_one` skipping handed-off rows by lease,
  by consumer health, and releasing at `ALERT_HELD_MAX_S`; ordering gate;
  relay envelope per kind and phase (`components`, `flags`, distinct nonces
  per role); oversize at and above 1.9 MiB; breaker opening, posting directly
  and closing after 60 s; `direct_once` set and cleared after one cycle;
  result consumer per result kind and phase, duplicate result, stale token,
  replay after a failed offset commit; direct post of a handed-off row carries
  the nonces with `enforce_nonce`; delayed banner + `_stale_reason` re-check on
  a held row; shadow rewrite; mode hot-reload; both ops-watch rules; rollback
  drain check (script test with a fake queue).
- **Python, events and signing:** each `notify_queue` kind → event type
  (pinned mapping table), stub alert not published until filled, publish
  `mark_event_published` on a delivered and an undelivered row, the cutoff
  (older rows neither published nor blocking prune), prune skipping
  unpublished rows at or after the cutoff, a broker outage leaving the
  delivery tick untouched (publisher backs off), publish off the event loop;
  config refusing `on` without a cutoff and `shadow`/`java` without a secret;
  HKDF against the RFC 5869 test vectors with the pinned parameters, HMAC
  header on every envelope, a tampered value and a wrong key both rejected,
  previous-secret rotation; ops-watch stats rule including an unreachable
  endpoint and a 503 within 2 minutes of a start.
- **Contract:** committed deterministic fixtures for both schemas
  (`alert-event.v1`, `plan-event.v1`), validated by pytest and JUnit; one
  shared signed fixture proves Python's HKDF/HMAC and Java's `KDF` agree.
- **Java:** JUnit 5 unit tests (envelope validation, constructor
  normalisation, every `DiscordResponse` → `DeliveryResult` mapping, deadline,
  rate limiter seed/bucket/global with an injected clock, mirror skip);
  **Testcontainers** (Kafka) + **WireMock** (Discord) integration tests:
  per-key ordering, 429 with `Retry-After`, 5xx retry then `expired`, lost
  response + nonce replay, DLQ on a bad payload, crash-before-commit replay
  under the transaction manager, components and flags passed through, bad
  signature dead-lettered (tampered value, wrong key). **Streams:**
  `TopologyTestDriver` tests for the plan-state processor (every event type,
  out-of-order arrival, `MarketStatusChanged` filtered out, eviction from the
  store plus tombstone after 7 days via the punctuator's wall clock, a late
  event for an evicted plan dropped and counted), the delivery-stats windows
  (three input partitions merged into one count, grace, late record, one final
  record per window after suppression, percentile from the merged histogram,
  never the mean of per-minute percentiles), and one Testcontainers test for
  the interactive-query endpoints returning 503 during restore and then the
  right answer. **Feature map:** one test per
  table row proves the feature is exercised. **CLI:** `ReplayDlq` read-only
  modes, and `replay-shadow` refusing a live channel.
- **CI:** one new job, `alert-dispatcher`, runs `mvn -B verify` (tests + PMD)
  and builds and pushes the image to GHCR next to the bot image;
  `deploy/deploy.sh` pulls it by digest like the others; a monthly scheduled
  run rebuilds it. The bot's `deploy` job runs after that job but does
  not require it: a failed or skipped one leaves the dispatcher pin as it was.

## Rollout

0. Capacity pass A, the admin-memory check and the swap file (§ Capacity
   gate).
1. Deploy `kafka`, `kafka-init` and `alert-dispatcher` with
   `ALERT_DELIVERY=python` and `PLAN_EVENTS_PUBLISH=on`; run capacity pass B.
   Also check the event stream: every `notify_queue` row of the session at or
   after `PLAN_EVENTS_SINCE` has exactly one **distinct `event_id`** in
   `plan-events.v1` (a crash between produce and mark may legitimately
   duplicate a record; consumers dedup on the header), and `/plans/{id}/state` matches
   Postgres for every plan that changed that session.
2. `shadow` for **5 NY sessions that include at least one session open with a
   burst of ≥ 5 alerts inside 5 minutes** (if none occurs, extend until one
   does). `scripts/reports/alert_dispatcher_parity.py` reads the shadow log and
   `notify_queue`. **PASS** when:
   - 100 % of rows the Python loop delivered have a `delivered` shadow result
     with identical post count, roles, content, embeds, components, flags and
     attachment hash, and zero DLQ;
   - **absolute hop latency** (`handed_off_at` → Discord ack), reported
     separately for the mirror (simple) post and the full alert: p95 ≤ 2 s and
     p99 ≤ 5 s overall, and p99 ≤ 8 s inside the busiest 5-minute window;
   - the relay's own cost (claim → `handed_off_at`) p95 ≤ 1 s, so
     `signal_to_post_s` in `java` mode is bounded by today's value + 3 s at
     p95 against v273's ~15 s target.
3. Switch to `java` **outside 09:00–10:30 ET** on a trading day (never at or
   just before the open). After **10 NY sessions** with zero abandoned rows
   caused by the relay or dispatcher, zero delayed-banner posts, and the step-2
   latency bars met on the live log (`signal_to_post_s` from
   `_emit_alert_posted`), record `## Results` and run `/close-out`.

## Recruiter-facing README

`services/alert-dispatcher/README.md`: the shape diagram, why Kafka here
(decoupling the scan from Discord's rate limits; outbox → topic → result-topic
loop with exactly-once consume-process-produce; commands vs domain events;
the Streams projections; the reserved eToro consumer group), the topology
table, the Java 25 feature map with file links (including the features
deliberately not used, and why previews stay out of production), the fencing
argument in five lines, the capacity numbers that shaped the footprint, and a
one-command local run (`docker compose --profile dispatcher up` with a test
channel and the shadow token).

## Out of scope

- Slash commands, replies, recaps, presence and ops notices stay in discord.py.
- Paper-trade tracking, rendering and gates stay in Python.
- Schema Registry / Avro (another JVM on a 4 GB box; the JSON Schema contract
  covers the need), Kafka Connect / Debezium, multi-broker replication.
- A phase 2 that moves rendering to Java is not planned.
- Any consumer that places an order (the eToro demo executor is reserved, not
  built), and new emission points for fills / TP / stop hits.
- Admin UI screens for the projections; they are served on the internal
  network for ops and the README demo only.

## Revision 2026-12-16 (partner: more Java 25, more Kafka, capacity)

After the first panel the partner asked for the widest honest use of Java 25
and of Kafka, and for a capacity check. Decisions: tuned HotSpot over a native
image; final features only in production, previews in the CLI and tests;
all four Kafka additions (domain events, Streams projections, DLQ CLI, eToro
reservation); slim + swap + re-measure for capacity. The capacity measurement
failed the first gate (§ Capacity gate), which is why the footprint shrank and
the gate became a two-pass, impact-based one. Correction found while revising:
`notify_queue` carries no fill / TP / stop events, so the event set is limited
to what it holds.

## Panel review

Run 2026-12-16 on commit 96d7e54ab; findings merged across seats, stricter tag kept.

BLOCKING

- staff-engineer: a `delivered` result after lease expiry was dropped by `_owned` (`notify_queue.py:97`), losing the `alert_posts` row and re-posting -- applied: new lease-independent, idempotent `record_delivered`; fencing rule 4.
- staff-engineer: a delivered `phase: simple` mapped to `acknowledge`, so the full alert never posted (v273 simple-phase contract) -- applied: `record_phase_delivered` and a per-phase result table.
- staff-engineer: rollback scripts don't know the new services, and a pre-v276 image would re-post handed-off rows without nonces -- applied: § Rollback with drain-first and service handling.
- senior-engineer, veteran-trader, staff-engineer (adv.): envelope had no `components`/`flags`, so `java` mode dropped `PlanActionView` buttons and silent posts, and parity wouldn't notice -- applied: `components` (persistent `custom_id`s route presses to the bot), `flags`, both in the parity check.
- senior-engineer: the prepare/send split was unnamed and post-send hooks need the `Message` and the ack time -- applied: three-column split table, `message_ref` + `get_partial_message`, `bot.add_view(message_id=)`, `acked_at` into `_emit_alert_posted`.
- senior-engineer, staff-engineer (adv.): "extend the lease" needs a method that doesn't exist, and 45+15 s shortens the 120 s lease -- applied: `hand_off` named as a fenced write that replaces the lease.
- senior-engineer: "byte-identical in existing tests" proves nothing -- applied: characterisation capture of `send` kwargs + hook order, plus two mutation checks.
- veteran-trader: relative latency bar only; 45 s deadline vs v273's ~15 s target -- applied: absolute p95/p99 hop bars per role, relay cost bar, deadline 20 s.
- veteran-trader: unbounded hold, and a late alert posted without re-checking the entry -- applied: `ALERT_HELD_MAX_S` bound, `_stale_reason` re-run, delayed banner, ops ping.

ADVISORY

- staff-engineer: held reclaims bump `attempt_count` towards `abandoned`; `direct_once` storage unnamed -- applied: filter in `claim_one`, hand-off decrements attempts, `direct_once` via `mark_payload`.
- staff-engineer, senior-engineer: fixed owner string; Kafka calls and hooks on the event loop -- applied: per-tick owner kept, `asyncio.to_thread`, `run_coroutine_threadsafe`.
- staff-engineer: single `free -m` sample; OOM victim could be `db`; CPU caps over 2 vCPU -- applied: session-long sampler with min-memory and CPU-idle bars, `oom_score_adj`.
- staff-engineer: shared token rate limits in shadow; token not SIGHUP-reloadable -- applied: separate shadow application token; restart documented.
- staff-engineer: new fields missing from the config schema -- applied: config table.
- staff-engineer: long-run cost and owner unstated -- applied: § Why cost paragraph with owner and removal criterion.
- staff-engineer, senior-engineer: suite placement and missing edge-case tests -- applied: § Testing suites + expanded case list.
- senior-engineer: nondeterministic fixtures -- applied: frozen clock, fixed PNG, committed fixtures.
- senior-engineer: `ScopedValue` and flexible constructor bodies were showcase over need -- applied: both now do concrete work (MDC leak avoidance; normalise-then-delegate constructor).
- senior-engineer: manual ack + transactional producer don't compose -- applied: `KafkaTransactionManager` with `sendOffsetsToTransaction`.
- senior-engineer: bucket learned only after the first response; tests would sleep -- applied: `(route, channel)` seed, global lock, injected `Clock`/`RandomGenerator`.
- senior-engineer: PMD threshold semantics -- applied: `methodReportLevel=15` stated with a proof fixture.
- veteran-trader: per-plan ordering across separate rows -- applied: relay ordering gate per `plan_id`.
- veteran-trader: shadow may miss the open burst; switch timing -- applied: burst requirement, busiest-window p99, switch outside 09:00–10:30 ET.
- veteran-trader: N×timeout during a broker outage in a burst -- applied: 60 s circuit breaker, 2 s timeout.
- veteran-trader: mirror and full alert must not dedupe each other -- applied: nonce derived from `event_id` + `role`.

## Panel review — revision 2026-12-16 (delta `253a6b5b5..a13becbe3`)

Staff-engineer and senior-engineer seats re-ran on the revision; veteran-trader not re-run (no change to alert timing or content).

BLOCKING

- staff-engineer: the publisher marked through `mark_payload`, which matches only undelivered rows (`notify_queue.py:155`), so delivered rows republished forever and, with the new prune rule, were never pruned -- applied: `mark_event_published` on any row, `PLAN_EVENTS_SINCE` cutoff, prune rule scoped to the cutoff.
- staff-engineer: rollback left `PLAN_EVENTS_PUBLISH` on against a stopped broker, which could stall the tick (60 s default `max.block.ms`) -- applied: rollback turns it off first; publisher is its own task with 2 s/5 s timeouts and a 60 s backoff, never part of the tick.
- senior-engineer: JEP 513 row did no work on records' canonical constructors -- applied: two non-canonical constructors that work before `this(...)`.
- senior-engineer: a DSL aggregate cannot be evicted by a punctuator, and late events could resurrect evicted plans -- applied: Processor API with its own store, eviction plus tombstone, `ended-plan-ids` guard.

ADVISORY

- staff-engineer: pass B ran the dispatcher idle -- applied: passes C and D on the first shadow and java sessions.
- staff-engineer: client buffer defaults exceed a 96 MB heap -- applied: pinned `buffer.memory`, fetch sizes, Streams cache, one stream thread, `-Xmx96m` burst test.
- staff-engineer: always-on JEP 509 contradicted "final only in production" -- applied: 509 moved to a local `profiling` profile; JFR ring cut to 16 MB and counted in the RSS bar.
- staff-engineer: rotation order and empty-secret behaviour -- applied: three-step order; config refuses shadow/java without a secret; dispatcher unhealthy without it.
- staff-engineer, senior-engineer: CLI secret on the command line -- applied: read from the container environment.
- staff-engineer: "exactly one record" unsatisfiable after a crash -- applied: distinct `event_id` count.
- staff-engineer: `MarketStatusChanged` entered the plan store -- applied: filtered before the processor.
- senior-engineer: stats across 3 partitions without a re-key, intermediate updates, idle windows -- applied: constant-key repartition, `suppress(untilWindowCloses)`, endpoint reads the window store.
- senior-engineer: moving p95 must merge histograms -- applied: stated and tested.
- senior-engineer: stores throw during restore -- applied: 503 with `Retry-After`, ops-watch grace.
- senior-engineer: HKDF parameters unpinned, no constant-time compare, Python negative case -- applied.
- senior-engineer: structured concurrency had nothing to fan out over; 507 contrived -- applied: three real lookups in `show`; 507 dropped.
- senior-engineer: CLI JVM in the service's cgroup, fat-jar classpath, preview classes in the prod jar, test reachability -- applied: `-Xmx48m`, flags in the entrypoint not `JAVA_TOOL_OPTIONS`, extracted layered jar (also fixes AOT training classpath), `tools-test` module.
- senior-engineer: ScopedValue rationale -- applied: reworded (scoped unbinding; synchronous logging; callbacks re-bind).
- senior-engineer: "one test per row" untestable for runtime rows -- applied: behavioural tests where observable, JVM-emitted evidence in the image smoke test otherwise.
