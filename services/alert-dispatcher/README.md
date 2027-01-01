# alert-dispatcher

A Java 25 / Spring Boot 4 service that takes Discord delivery of every trade-alert row out of the
Python bot, over Kafka. The bot still decides what to say and renders it; this service posts it and
reports what happened. Postgres stays the source of truth: the service holds no database connection
and no trading rule. The system is paper trades only, and no consumer places an order.

## Shape

```text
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

Kafka carries two kinds of stream, kept apart on purpose: **commands**
(`alerts.v1`: "post exactly these messages", rendered, consumed once by the
dispatcher) and **domain events** (`plan-events.v1`: "this happened to this
plan", raw facts, replayable, any number of consumer groups). New consumers
join the event stream without touching the bot.

## Why Kafka here

- **The scan no longer waits on Discord.** Producing a record is quick; Discord's rate limits and
  retries happen in another process.
- **A closed loop: outbox, `alerts.v1`, `delivery-results.v1`.** The dispatcher consumes, posts and
  produces inside one Kafka transaction, so the result record and the consumed offset commit together
  (exactly-once consume-process-produce). The Discord post sits outside that transaction; a replay is
  covered by the fencing rules below.
- **Commands and domain events are kept apart.** One says "post this", the other "this happened".
- **Kafka Streams projections** serve plan state and delivery stats, read-only.
- **The event stream gains consumers without touching the bot.** The `etoro-demo-executor` consumer
  group is reserved, and no consumer for it ships.

## Topology

| Topic | Kind | Key | Partitions | Retention / policy | Producer → consumers |
|---|---|---|---|---|---|
| `alerts.v1` | command | plan id | 3 | 7 d, delete, 2 MiB max | bot relay → `alert-dispatcher` |
| `delivery-results.v1` | result | event id | 3 | 7 d | dispatcher (txn) → `swingbot-bot`, `dispatcher-streams` |
| `alerts.v1.dlq` | dead letter | as source | 1 | 30 d | dispatcher → `ReplayDlq` (manual) |
| `plan-events.v1` | domain event | plan id | 3 | 30 d | bot publisher → `dispatcher-streams`, reserved `etoro-demo-executor` |
| `plan-state.v1` | projection | plan id | 3 | **compact** | Streams → readers (replayable latest state) |
| `delivery-stats.v1` | projection | window start | 1 | 7 d | Streams → readers; one **final** record per closed window |

## Java 25 feature map

| Feature (JEP) | Where | The job it does |
|---|---|---|
| Records (JEP 395) | [`AlertEvent`](app/src/main/java/capital/bomeo/dispatcher/envelope/AlertEvent.java), [`Post`](app/src/main/java/capital/bomeo/dispatcher/envelope/Post.java), [`PlanState`](app/src/main/java/capital/bomeo/dispatcher/streams/PlanState.java), [`DeliveryStats`](app/src/main/java/capital/bomeo/dispatcher/streams/DeliveryStats.java) | immutable wire and state types |
| Sealed interfaces (JEP 409) | [`DiscordResponse`](app/src/main/java/capital/bomeo/dispatcher/discord/DiscordResponse.java), [`DeliveryResult`](app/src/main/java/capital/bomeo/dispatcher/result/DeliveryResult.java), [`PlanEvent`](app/src/main/java/capital/bomeo/dispatcher/streams/PlanEvent.java) | closed hierarchies the compiler checks |
| Pattern-matching `switch` + record patterns (JEP 441, 440) | [`ResultCodec`](app/src/main/java/capital/bomeo/dispatcher/result/ResultCodec.java), [`Dispatcher`](app/src/main/java/capital/bomeo/dispatcher/dispatch/Dispatcher.java), [`PlanState.apply`](app/src/main/java/capital/bomeo/dispatcher/streams/PlanState.java) | exhaustive dispatch; a new case fails compilation |
| Unnamed variables and patterns (JEP 456) | the same switches | ignore components a branch does not read |
| Sequenced collections (JEP 431) | [`StatsController`](app/src/main/java/capital/bomeo/dispatcher/web/StatsController.java) | first and last without index arithmetic |
| Virtual threads (JEP 444) | [`application.yml`](app/src/main/resources/application.yml) | Spring runs its tasks, web requests and listeners on cheap threads |
| Scoped values (JEP 506) | [`LogContext`](app/src/main/java/capital/bomeo/dispatcher/dispatch/LogContext.java), [`ScopedValueConverter`](app/src/main/java/capital/bomeo/dispatcher/dispatch/ScopedValueConverter.java) | log correlation that ends with its scope |
| Flexible constructor bodies (JEP 513) | [`PlanState(PlanCreated)`](app/src/main/java/capital/bomeo/dispatcher/streams/PlanState.java), [`DeliveryStats(Instant)`](app/src/main/java/capital/bomeo/dispatcher/streams/DeliveryStats.java) | validate and derive before `this(...)` |
| Key Derivation Function API (JEP 510) | [`EnvelopeVerifier`](app/src/main/java/capital/bomeo/dispatcher/envelope/EnvelopeVerifier.java) | HKDF key for the envelope HMAC |
| Stream gatherers (JEP 485) | [`StatsController`](app/src/main/java/capital/bomeo/dispatcher/web/StatsController.java), [`ReplayDlq`](tools/ReplayDlq.java) | moving p95 over minute buckets; CLI pages |
| Module import declarations (JEP 511) | [`ReplayDlq`](tools/ReplayDlq.java) | short imports in a single-file tool |
| Compact source files + instance `main` (JEP 512), source launcher (JEP 458) | [`ReplayDlq`](tools/ReplayDlq.java) | an ops CLI with no build step |
| Markdown doc comments (JEP 467) | every public type | readable `///` docs |
| AOT cache, ergonomics, method profiling (JEP 483, 514, 515) | [`Dockerfile`](Dockerfile), [`entrypoint.sh`](entrypoint.sh) | fast start, warm JIT after a deploy |
| Compact object headers (JEP 519) | [`entrypoint.sh`](entrypoint.sh) | a smaller heap on a tight box |
| JFR cooperative sampling (JEP 518), method timing (JEP 520) | [`entrypoint.sh`](entrypoint.sh), [`smoke-test.sh`](smoke-test.sh) | latency evidence without attaching a profiler |
| *Experimental:* JFR CPU-time profiling (JEP 509) | [`Dockerfile`](Dockerfile) `profiling` target, [`app/pom.xml`](app/pom.xml) `profiling` profile | dev machines only, never production |
| *Preview:* structured concurrency (JEP 505), stable values (JEP 502) | [`ReplayDlq`](tools/ReplayDlq.java) | `show`'s three lookups fail together; clients built only when needed |

**Not used, on purpose:**

- Foreign Function & Memory API: no native library to call.
- Class-File API: no bytecode to generate.
- Vector API: incubator, nothing to vectorise.
- Generational Shenandoah: SerialGC is the right collector for a heap this small (72 MB).
- Primitive types in patterns (JEP 507): nothing switches over primitives in a way that reads better
  with it.

Previews stay out of production: production runs final features only, and preview class files would
not load without `--enable-preview`, so previews live in the CLI and its tests, where the flag costs
nothing (`FeatureMapTest` checks the class-file versions).

## Fencing in five lines

1. Java never starts a post after the event's `deadline`, checked per post against the same host clock.
2. Python never reclaims a handed-off row before `deadline + 15 s`, which covers the longest Discord call.
3. Both senders use the post's `nonce` with `enforce_nonce`, so a repeat inside Discord's window returns the existing message.
4. A `delivered` result always wins: it ignores the lease, and an unhealthy or lagging result consumer blocks every reclaim.
5. If the result consumer stalls, the row is held at most `ALERT_HELD_MAX_S` (300 s); then the bot re-checks the plan and posts it, a still-valid trade alert with a "Delayed N min" banner.

While the consumer is healthy there is no such hold: a row still without a result at `deadline + 15 s` is reclaimed, re-checked and posted by the bot, with no banner.

## Footprint and why

The target is one small VM: 2 vCPU, 3814 MiB RAM, no swap, 1.14 GB minimum `MemAvailable`, next to
the bot, admin UI, data refresher and Postgres. The first capacity gate (1.2 GB free, 0.5 vCPU idle)
failed on both counts. The answer was to slim the new services rather than buy a bigger box:

- Tuned HotSpot rather than a native image: `-Xmx72m` with SerialGC, compact object headers and an
  AOT cache trained inside the image.
- Capped native memory: a smaller NIO buffer cache, one C1 and one C2 compiler thread with a
  per-method memory limit, a small JFR buffer, two glibc arenas trimmed every 5 s. The consumer takes
  one alert per fetch, and charts are decoded while the envelope is read.
- A 280 MiB RSS bar under a 320m container cap, and the broker capped at 512m. Under the burst test
  (`MemoryBudgetIT`) the built image last peaked at 276 MiB, and sat at 232 to 237 MiB idle. Both were
  measured on a dev machine under the memory cap but without the CPU limit.
- The rollout adds a 2 GB swap file on the VM as a safety net, not working memory.

The gate runs in two passes over a full New York session: a baseline, then the new services running
idle. Shadow mode starts only if minimum `MemAvailable` is at least 300 MB, swap in use is at most
200 MB, and the scan's p95 duration is at most baseline x 1.10, with no restart or OOM kill.

## Run it locally

Set these in `.env` at the repository root:

```bash
ALERT_DELIVERY=shadow                      # the bot still posts; Java re-posts a copy
ALERT_SIGNING_SECRET=<any random string>
ALERT_SHADOW_CHANNEL_ID=<a test channel>
ALERT_SHADOW_DISCORD_TOKEN=<a test bot's token>
```

Then, from the repository root:

```bash
docker build -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:local .
docker compose --profile dispatcher up
```

For host-side Kafka tests, publish the broker's host listener in your own untracked
`docker-compose.override.yml` and set `KAFKA_TEST_BOOTSTRAP=localhost:29092`:

```yaml
services:
  kafka:
    ports: ["127.0.0.1:29092:29092"]
```

## Build, test, inspect

```bash
# JDK 25 build on any host with Docker; PMD fails a method at cyclomatic complexity 15
bash services/alert-dispatcher/mvn-docker.sh -B verify

# JVM evidence (AOT cache, flags, JFR, idle RSS, CLI usage), then the memory burst
bash services/alert-dispatcher/smoke-test.sh swing-alert-dispatcher:local

# JEP 509 CPU-time profiling: a dev machine only, never production
docker build --target profiling -f services/alert-dispatcher/Dockerfile -t swing-alert-dispatcher:profiling .
```

The dead-letter topic `alerts.v1.dlq` is read with [`ReplayDlq`](tools/ReplayDlq.java), in a
short-lived container of its own (the running service's memory cap has no room for a second JVM):

```bash
docker compose run --rm --entrypoint java alert-dispatcher -Xmx48m -XX:-FlightRecorder \
  --enable-preview --source 25 -cp '/app/lib/*' tools/ReplayDlq.java \
  list | show <offset> | export <offset> | replay-shadow <offset>
```

| Subcommand | What it does |
|---|---|
| `list` | one line per dead-lettered record, 20 to a page |
| `show <offset>` | the record with its signature check, delivery result and plan state |
| `export <offset>` | the same as JSON |
| `replay-shadow <offset>` | re-queues the record, freshly signed; only ever posts to the shadow channel |
