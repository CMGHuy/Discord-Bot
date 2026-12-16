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
bar, not the showcase.

## What exists today (the outbox is already built)

v263 made delivery durable. `notify_queue`
(`swingbot/core/db/repositories/notify_queue.py`) holds one row per event with
a deterministic `event_id` (`lifecycle_events._identity`, uuid5), and fenced,
expiring leases: `claim_one(owner, now)` sets `lease_token`, `lease_owner`,
`lease_until = now + 120 s` and bumps `attempt_count`; `acknowledge(event_id,
token, message_id)` and `reschedule(event_id, token, delay_s, error_code,
blocked)` only act for the current token. `lifecycle_delivery.py` is the
one-at-a-time consumer: `_SENDERS = {"alert": send_alert_event}`, everything
else goes through `send_lifecycle_notification`; backoff `_DELAYS = (5, 15,
60, 300, 900)`, `ALERT_MAX_ATTEMPTS = 6`, then `abandoned`.

An `alert` row is the two-phase alert outbox (`alert_outbox.py`: `stub_alert`
then `fill_alert`); v273 (spec committed, unimplemented) makes it three-phase
(stub → simple → full, `fill_full_payload`, `rehold`). `send_alert_event`
runs gates at send time — `already_posted` / `suppressed` cooldowns
(`alert_posts`), `_stale_reason`, `_IN_FLIGHT` — and posts a mirror to the
simple channel (`MIRROR_POSTED` via `mark_payload`) before the full alert.

**This spec builds on that queue and changes none of its gates.** It depends
on **v273 being merged first**; the relay below handles v273's phases as they
are by then. If v273 is closed `no-lift` or reshaped, the relay section is
re-checked against the merged code before this plan's relay task starts.

## Design

### Shape

```
bot (Python)                                   alert-dispatcher (Java 25, Spring Boot 4)
 notify_queue ──claim_one(owner="kafka-relay")      │
   │ existing gates + render (unchanged code)        │
   ▼                                                 │
 relay ──idempotent produce──▶ Kafka  alerts.v1 ─────┤ validate envelope
                                (key = transition id)│ send posts in order, before deadline
                                                     │ Discord REST (rate-limit aware, nonce)
 result consumer ◀── Kafka  delivery-results.v1 ◀────┘
   │ acknowledge / reschedule / mark_payload / alert_posts (existing code)
   ▼                                      poison ──▶ alerts.v1.dlq
 notify_queue
```

The Java service holds **no database connection and no trading rule**. Python
keeps the gates, the rendering and all bookkeeping; Java owns transport:
consume, validate, send to Discord under rate limits, report the outcome.

### Delivery mode flag

`ALERT_DELIVERY=python|shadow|java` in `.env` (schema `swingbot/config.py`,
hot-reloaded on SIGHUP, default `python`).

| Mode | Real posts by | Kafka traffic |
|---|---|---|
| `python` | the existing loop, unchanged | none |
| `shadow` | the existing loop, unchanged | the relay publishes a copy of every delivered row with every `channel_id` rewritten to `ALERT_SHADOW_CHANNEL_ID` and `shadow: true`; results only feed the parity log |
| `java` | the dispatcher | the relay publishes instead of posting |

Rollback from `java` is the flag set back to `python` plus SIGHUP. A handed-off
row whose deadline passes is reclaimed by the Python loop (below), so rows
in flight at the flip are not lost.

### The envelope (`contracts/alert-event.v1.schema.json`)

One JSON Schema file, the single source for both sides. Fields:

- `schema_version` (`1`), `event_id`, `kind` (one of `lifecycle_events.KINDS`),
  `transition_id` (the Kafka key: per-plan ordering), `lease_token`,
  `deadline` (ISO-8601 UTC), `queued_at`, `analysed_at` (nullable, for
  latency), `shadow` (bool), `phase` (`single` | `simple` | `full`, from v273).
- `posts`: ordered, 1–3 items. Each: `channel_id`, `content` (nullable),
  `embeds` (Discord embed JSON as `Embed.to_dict()` produces it),
  `attachment` (nullable: `filename`, `png_base64`), `nonce` (≤ 25 chars,
  `sha1(event_id + ":" + index)` truncated), `already_posted_message_id`
  (nullable: the relay sets it for a mirror recorded as `MIRROR_POSTED` on an
  earlier attempt; Java skips that post and echoes the id).

Topic `alerts.v1`: 3 partitions, `max.message.bytes` 2 MiB (charts are
~100–300 KB; the relay rejects an envelope over 1.9 MiB as `oversize`, which
the Python loop then posts itself), retention 7 days.

Golden fixtures (`contracts/fixtures/*.json`, one per kind and phase) are
generated by a Python script from real renderers; pytest and JUnit both
validate them against the schema, and JUnit parses each into the domain types.
Either side drifting fails its own CI job.

### Python side

**Relay** (`swingbot/commands/scanning/kafka_relay.py`), inside the bot process
because the chart files and the discord.py `Embed` objects live there. In
`java` mode the delivery loop claims with owner `kafka-relay` and, instead of
`channel.send`, runs the same sender code up to the point of sending (gates,
`_stale_reason`, render, mirror bookkeeping), builds the envelope, and
publishes with `confluent-kafka` (`enable.idempotence=true`, `acks=all`),
waiting for the broker ack (`flush` with a 5 s timeout). Success → the row
keeps its lease and is marked `handed_off_at` via `mark_payload`; the lease is
extended so `lease_until = deadline + 15 s`, with `deadline = now +
ALERT_HANDOFF_DEADLINE_S` (default 45). Publish failure → `reschedule` with
`error_code="kafka_unavailable"` and delay 0 **and a one-cycle mode override
to direct posting** for that row, so a down broker costs one publish timeout,
not an alert.

A gate that withholds the row (cooldown, stale) acts exactly as today and
nothing is published. The refactor that splits each sender into "prepare"
and "send" halves is behaviour-preserving and is proven first with the mode
at `python` (byte-identical posts in the existing tests).

**Result consumer** (`swingbot/commands/scanning/kafka_results.py`): a
consumer thread on `delivery-results.v1` (group `swingbot-bot`), manual
commit after the DB write. Per result kind:

| Result | Python action |
|---|---|
| `delivered(message_ids)` | `acknowledge(event_id, token, message_ids[-1])`, then the existing post-send hooks (`alert_posts` row, `MIRROR_POSTED`, links) |
| `partial(message_ids, error)` | `mark_payload` the posted mirror id, `reschedule` with the error's backoff |
| `retryable(error, retry_after)` | `reschedule(delay_s = max(retry_after, next backoff))` |
| `expired` | `reschedule(delay_s=0)`: the Python loop reclaims and posts it |
| `rejected(reason)` | DLQ'd by Java; `reschedule(delay_s=0)` with a one-cycle direct-post override, plus an ops-channel note |

An ack with a stale token returns False (the row was reclaimed); the result is
logged and dropped. Shadow results are written only to
`logs/alert_dispatcher_shadow.jsonl`.

**Fencing (no double post).** A doubled new-plan alert can mean a doubled
order, so the design prefers a late alert to a second one. Four rules:

1. Java never starts a post after `deadline` (checked per post, same host
   clock).
2. Python never reclaims a handed-off row before `lease_until = deadline +
   15 s`; the 15 s covers the longest single Discord call (Java's read timeout
   is 10 s).
3. **Both senders use the envelope's per-post `nonce` with `enforce_nonce:
   true`**: Java on every send, and the Python loop on every direct post of a
   row that was ever handed off. Discord then returns the existing message
   instead of creating a second one for a repeated nonce within its window
   ("the past few minutes"), which covers the two cases the deadline cannot:
   a lost Discord response, and Java posting but its result never reaching
   Python (Java crash between the Discord ack and the result commit, or the
   result consumer stalled). The reclaim at ~60 s falls well inside that
   window. The plan's first relay task verifies how discord.py exposes
   `enforce_nonce`; if its `send` does not, the direct post of a handed-off
   row goes through discord.py's HTTP client route with the flag set.
4. **A handed-off row is reclaimed only while the result consumer is healthy
   and caught up** (heartbeat < 30 s, lag 0 on `delivery-results.v1`), so a
   `delivered` result still in the topic always wins. A stalled consumer holds
   the reclaim and trips the ops-watch rule: the alert waits, it is not
   doubled.

The residual case — the consumer stalled for longer than Discord's nonce
window *and* Java's result lost — delays the row until the consumer recovers;
it never posts twice.

### Java side (`services/alert-dispatcher/`)

Maven, Java 25, Spring Boot 4 + Spring Kafka (exact versions pinned in the
plan's first task from the then-current releases; the plan task verifies
Java 25 support before writing code).

**Domain** — the Java 25 showcase is in code that does work, not in a demo:

- `AlertEvent` is a **record** with compact-constructor validation using
  **flexible constructor bodies** (JEP 513); `Post` and `Attachment` are
  records. `Kind` is an enum mirrored from `lifecycle_events.KINDS` and pinned
  by a contract test.
- `DiscordResponse` is a **sealed interface** — `Ok(messageId)`,
  `RateLimited(retryAfter, global)`, `ServerError(status)`,
  `ClientError(status, code)`, `Timeout` — and `DeliveryResult` is sealed —
  `Delivered`, `Partial`, `Retryable`, `Expired`, `Rejected`. The send loop
  and the result mapping are exhaustive **pattern-matching `switch`es with
  record patterns**; adding a case without handling it fails compilation.
- `event_id` and `transition_id` are bound with **`ScopedValue`** (JEP 506)
  for log correlation (a Logback converter reads them).
- Listener and HTTP run on **virtual threads**
  (`spring.threads.virtual.enabled=true`).

**Adapters:**

- `kafka/`: `@KafkaListener` on `alerts.v1`, group `alert-dispatcher`,
  concurrency 3, manual ack after the result is produced (transactional
  producer, `read_committed` on the Python side), so a crash between sending
  and reporting replays the event and the nonce/deadline fencing absorbs it.
  Deserialisation or schema failure → `DeadLetterPublishingRecoverer` to
  `alerts.v1.dlq` and a `rejected` result.
- `discord/`: Spring `RestClient` (JDK HTTP client, 3 s connect / 10 s read),
  `POST /channels/{id}/messages`, JSON or multipart with the PNG, `nonce`,
  `enforce_nonce: true`. A per-bucket limiter keyed on
  `X-RateLimit-Bucket` honours `Retry-After` and the global flag. Inside the
  deadline a 429 or 5xx is retried in place (exponential, jittered); past it,
  `expired`. The bot token comes from the environment (`DISCORD_TOKEN`, the
  same `.env` value) and is never logged; the `Authorization` header is
  masked in HTTP logging.
- `ops/`: Actuator `health` (Kafka admin ping + a cached `GET /users/@me`
  every 5 min) is the compose healthcheck; Micrometer counters and timers:
  `dispatch.latency` (`queued_at` → Discord ack), `dispatch.result{kind}`,
  `dispatch.dlq`, consumer lag. Prometheus scrape is not added (no scraper
  exists); the admin UI reads nothing from the service in this spec.

**Footprint:** `-XX:+UseSerialGC -Xmx128m -XX:+UseCompactObjectHeaders
-XX:AOTCache=app.aot` (AOT cache built in the Docker build, JEPs 483/514/515),
compose `mem_limit: 320m`, `cpus: "0.25"`.

### Kafka broker

`apache/kafka` (4.x, KRaft, single node, no ZooKeeper), service `kafka`,
internal compose network only (no published port in production;
`docker-compose.override.yml` publishes 9092 for local dev).
`KAFKA_HEAP_OPTS=-Xmx256m -Xms256m`, `mem_limit: 600m`, `cpus: "0.5"`, named
volume `kafkadata`. Topics are created by a one-shot `kafka-init` service
from a checked-in script (partitions, `max.message.bytes`, retention), never
by auto-create (`auto.create.topics.enable=false`). Replication factor 1 is
accepted: the durable copy of every event is `notify_queue`, so a lost broker
volume loses no alert — rows reclaim on lease expiry.

### Capacity gate

The production VM is a CX22 (2 vCPU / 4 GB); existing compose caps total
~4.2 GB (db 768m, bot 1.4g, admin 1.1g, refresher 1g) but caps are not usage.
The new services add up to 920 MB of caps. **Before rollout step 1 turns the
services on**, a read-only check through `scripts/ops/ssh-hetzner.sh`
(`free -m`, `docker stats --no-stream`) during a scan: go only if
`MemAvailable` at scan peak is ≥ 1.2 GB (920 MB caps + 280 MB margin). A miss
stops the rollout and goes to the partner; no VM resize is proposed by this
spec (billed).

## Error handling summary

| Failure | Outcome |
|---|---|
| Broker down at publish | 5 s timeout, then the row posts directly this cycle |
| Dispatcher down | row reclaimed by the Python loop at `deadline + 15 s` (~60 s), posted with the same nonces |
| Discord 429 / 5xx | retried by Java inside the deadline, then `retryable` → Python backoff |
| Lost Discord response | Java retry with the same nonce; Discord returns the same message |
| Java crashes after the Discord ack, before the result | Python reclaims at ~60 s and posts with the same nonces; Discord returns the existing message, so the ack records it once |
| Result consumer stalled | handed-off rows are not reclaimed (fencing rule 4); ops-watch warns; rows resume when it catches up |
| Bad envelope | DLQ + `rejected`; Python posts it directly; ops-channel note |
| Oversize envelope | relay posts directly, logs `oversize` |

Ops watch (`ops_watch.py`) gains one rule: in `java` mode, a `notify_queue`
row due and undelivered for more than 3 minutes posts one ops-channel warning
per 15 minutes.

## Testing

- **Python** (new files join the suite that owns `tests/` scanning delivery in
  `tests/suites.toml`): prepare/send split byte-identical at `python`;
  relay envelope per kind and per v273 phase; publish failure → direct post;
  lease extension and deadline; result consumer per result kind including
  stale token; direct post of a handed-off row carries the same nonces with
  `enforce_nonce`; reclaim held while the consumer is stale or lagging; shadow channel rewrite; mode hot-reload; ops-watch rule. The
  producer and consumer are injected fakes; one `kafka`-marked test runs
  against a real broker when `KAFKA_TEST_BOOTSTRAP` is set.
- **Contract:** fixtures generated from real renderers, validated by pytest
  and JUnit against the one schema; JUnit pins `Kind` to the fixture set.
- **Java:** JUnit 5 unit tests (envelope validation, every `DiscordResponse` →
  `DeliveryResult` mapping, deadline, rate limiter with a fake clock, mirror
  skip); **Testcontainers** (Kafka) + **WireMock** (Discord) integration tests:
  per-key ordering, 429 with `Retry-After`, 5xx retry then `expired`, lost
  response + nonce replay, DLQ on a bad payload, crash-before-ack replay.
- **CI:** one new job, `alert-dispatcher`, runs `mvn -B verify` and builds and
  pushes the image to GHCR next to the bot image; `deploy/deploy.sh` pulls it
  by digest like the others. Every function stays under complexity 15 (the
  Python gate); the Java side gets the same bar via a PMD
  `CyclomaticComplexity` rule at 15 in `mvn verify`.

## Rollout

1. Deploy `kafka`, `kafka-init` and `alert-dispatcher` with
   `ALERT_DELIVERY=python` (nothing published). Run the capacity gate.
2. `shadow` for **5 NY sessions**. `scripts/reports/alert_dispatcher_parity.py`
   reads the shadow log and `notify_queue`: **PASS** when 100 % of rows the
   Python loop delivered have a `delivered` shadow result with identical
   post count, content, embeds and attachment hash, zero DLQ, and shadow
   `queued_at → ack` p95 ≤ the Python loop's p95 + 2 s.
3. `java`. After **10 NY sessions** with zero abandoned rows caused by the
   relay or dispatcher and the same latency bar from the live log, record
   `## Results` and run `/close-out`.

## Recruiter-facing README

`services/alert-dispatcher/README.md`: the shape diagram, why Kafka here
(decoupling the scan from Discord's rate limits; the outbox → topic →
result-topic loop), a table of each Java 25 feature and the file that uses
it, the fencing argument in five lines, and a one-command local run
(`docker compose --profile dispatcher up` with a test channel).

## Out of scope

- Slash commands, replies, recaps, presence and ops notices stay in discord.py.
- Paper-trade tracking, rendering and gates stay in Python.
- Schema Registry / Avro (another JVM on a 4 GB box; the JSON Schema contract
  covers the need), Kafka Connect / Debezium, multi-broker replication.
- A phase 2 that moves rendering to Java is not planned.
