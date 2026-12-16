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
 relay ──hand_off + idempotent produce──▶ Kafka alerts.v1
                                 (key = plan id)     │ validate envelope
                                                     │ send posts in order, before deadline
                                                     │ Discord REST (rate-limit aware, nonce)
 result consumer ◀── Kafka delivery-results.v1 ◀─────┘  (consume-process-produce in one Kafka txn)
   │ record_delivered / reschedule + after-post hooks (existing code)
   ▼                                      poison ──▶ alerts.v1.dlq
 notify_queue
```

The Java service holds **no database connection and no trading rule**. Python
keeps the gates, the rendering and all bookkeeping; Java owns transport:
consume, validate, send to Discord under rate limits, report the outcome.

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
  without bumping `attempt_count`. So "filled" always precedes "stopped" or
  "TP", and the full alert never precedes its mirror.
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

**Domain** — the Java 25 features are used where they do work:

- `AlertEvent`, `Post`, `Attachment` are **records**; `AlertEvent`'s canonical
  constructor normalises the `posts` list (sorted by role, mirror first) and
  validates it *before* delegating, which is exactly what **flexible
  constructor bodies** (JEP 513) allow.
- `DiscordResponse` is a **sealed interface** — `Ok(messageId)`,
  `RateLimited(retryAfter, global)`, `ServerError(status)`,
  `ClientError(status, code)`, `Timeout` — and `DeliveryResult` is sealed —
  `Delivered`, `Partial`, `Retryable`, `Expired`, `Rejected`. The send loop
  and the result mapping are exhaustive **pattern-matching `switch`es with
  record patterns**; an unhandled case fails compilation.
- `event_id` and `plan_id` are bound with **`ScopedValue`** (JEP 506) around
  each record's processing; a Logback converter reads them. It replaces paired
  `MDC.put`/`MDC.remove` calls that leak across pooled virtual threads when a
  `remove` is missed.
- Listener and HTTP run on **virtual threads**
  (`spring.threads.virtual.enabled=true`).

**Adapters:**

- `kafka/`: `@KafkaListener` on `alerts.v1`, group `alert-dispatcher`,
  concurrency 3, inside a `KafkaTransactionManager`, so the result record and
  the consumed offset commit in one transaction (`sendOffsetsToTransaction`).
  A crash before the commit replays the event; the deadline and nonce absorb
  it. Deserialisation or schema failure → `DeadLetterPublishingRecoverer` to
  `alerts.v1.dlq` and a `rejected` result.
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

**Footprint:** `-XX:+UseSerialGC -Xmx128m -XX:+UseCompactObjectHeaders
-XX:AOTCache=app.aot` (AOT cache built in the Docker build, JEPs 483/514/515),
compose `mem_limit: 320m`, `cpus: "0.25"`, `oom_score_adj: 300`.

### Kafka broker

`apache/kafka` (4.x, KRaft, single node), service `kafka`, internal compose
network only (`docker-compose.override.yml` publishes 9092 for local dev).
`KAFKA_HEAP_OPTS=-Xmx256m -Xms256m`, `mem_limit: 600m`, `cpus: "0.5"`,
`oom_score_adj: 300`, named volume `kafkadata`. Topics come from a one-shot
`kafka-init` service running a checked-in script (partitions,
`max.message.bytes`, retention), `auto.create.topics.enable=false`.
Replication factor 1 is accepted: the durable copy of every event is
`notify_queue`; a lost broker volume loses no alert.

`db` gets `oom_score_adj: -500`, so under memory pressure the kernel kills the
new services before Postgres.

### Capacity gate

The production VM is a CX22 (2 vCPU / 4 GB); existing compose memory caps
already total ~4.27 GB before cloudflared, and CPU caps would reach bot 1.0 +
refresher 0.5 + kafka 0.5 + dispatcher 0.25 on 2 vCPU. Caps are not usage, so
the gate measures usage: **before rollout step 1 turns the services on**, a
read-only sampler through `scripts/ops/ssh-hetzner.sh` records `free -m` and
`docker stats --no-stream` every 60 s across one full NY session. Go only if
the session's **minimum** `MemAvailable` is ≥ 1.2 GB (920 MB of new caps +
280 MB margin) and the 5-minute CPU average at scan peak leaves ≥ 0.5 vCPU
idle. A miss stops the rollout and goes to the partner; this spec proposes no
VM resize (billed).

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

**Ops watch** (`ops_watch.py`) gains two rules in `java` mode: a held
handed-off row pings the ops channel at once; any `notify_queue` row due and
undelivered for more than 3 minutes posts one warning per 15 minutes.

## Rollback

`scripts/ops/rollback_to.sh` and `scripts/ops/rollback_code.sh` learn the new
services:

1. **Drain first.** Both scripts set `ALERT_DELIVERY=python`, SIGHUP the bot,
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
- **Contract:** committed deterministic fixtures, validated by pytest and
  JUnit against the one schema.
- **Java:** JUnit 5 unit tests (envelope validation, constructor
  normalisation, every `DiscordResponse` → `DeliveryResult` mapping, deadline,
  rate limiter seed/bucket/global with an injected clock, mirror skip);
  **Testcontainers** (Kafka) + **WireMock** (Discord) integration tests:
  per-key ordering, 429 with `Retry-After`, 5xx retry then `expired`, lost
  response + nonce replay, DLQ on a bad payload, crash-before-commit replay
  under the transaction manager, components and flags passed through.
- **CI:** one new job, `alert-dispatcher`, runs `mvn -B verify` (tests + PMD)
  and builds and pushes the image to GHCR next to the bot image;
  `deploy/deploy.sh` pulls it by digest like the others; a monthly scheduled
  run rebuilds it.

## Rollout

1. Deploy `kafka`, `kafka-init` and `alert-dispatcher` with
   `ALERT_DELIVERY=python` (nothing published), after the capacity gate passed.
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
loop with exactly-once consume-process-produce), a table of each Java 25
feature and the file that uses it, the fencing argument in five lines, and a
one-command local run (`docker compose --profile dispatcher up` with a test
channel and the shadow token).

## Out of scope

- Slash commands, replies, recaps, presence and ops notices stay in discord.py.
- Paper-trade tracking, rendering and gates stay in Python.
- Schema Registry / Avro (another JVM on a 4 GB box; the JSON Schema contract
  covers the need), Kafka Connect / Debezium, multi-broker replication.
- A phase 2 that moves rendering to Java is not planned.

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
