# Lifecycle notification delivery

Admin close/cancel actions commit their recorded state and notification together. Discord delivery is at least once: a process or database failure after acceptance may repeat a notice. The same Event ID in the footer identifies the repeat; delivery does not recalculate fills or alter trading rules.

## Inspect health

System → Providers → Lifecycle notifications shows pending count, blocked count and oldest pending age. Pending includes leased and blocked work. A null health response or failed refresh means unavailable, never zero backlog. The panel warns when any event is blocked or oldest pending age exceeds 15 minutes. A blocked record is retained and retried; fixing permissions or restoring the same channel permits later delivery.

The watcher claims one event immediately before sending. Each send has a 30-second bound, each lease lasts 120 seconds, and one tick attempts at most 20 events. Retry delays are 5, 15, 60, 300, then 900 seconds indefinitely. Blocked events retry at 900 seconds; a longer numeric Discord retry_after takes precedence. Acknowledgements are retained seven days. Only records with delivery time and message ID are eligible for pruning.

Logs separate attempted, acknowledged, retried and blocked counts. An acknowledgement storage failure means Discord may have accepted the notice; intent remains leased until expiry. A zero acknowledged count is not evidence of no Discord message. Blocked state changes emit an ERROR with event ID, kind, age and safe cause; credentials and payloads are not logged.

## Rollout prerequisites

Obtain explicit deployment authorization and follow DEPLOY_HETZNER.md. Use scripts/ops/ssh-hetzner.sh for every production connection. Take and verify the normal database backup before migration, and record pending row count and event identities. deploy/deploy.sh does the stop for you: it stops bot and admin, runs `alembic upgrade head` with the new image via `docker compose run --rm --no-deps`, and only then starts the services. No old DELETE-drain consumer may run during or after the upgrade.

Confirm one Alembic head and inspect the v197 revision against that head. Upgrade to the reviewed application/schema pair while consumers remain stopped. For existing queue rows, pass the reviewed historical destination explicitly with Alembic's -x lifecycle_channel_id argument; do not silently copy a future configuration value. The invocation shape is: python -m alembic -x lifecycle_channel_id=123456789012345678 upgrade head (the number is an example, not a deploy target). An empty queue needs no destination argument. Without a valid destination, legacy rows stay pending and blocked for explicit retargeting.

Inspect the upgraded queue before resuming consumers: no original pending row disappeared; canonical event IDs and immutable payloads were retained; incomplete snapshots are visibly blocked instead of filled from current trades. Resume only the new consumer, then observe the health panel and acknowledged receipts. Validate one separately approved administrative action if a live action is needed; do not close or cancel real tracked positions merely to smoke-test delivery.

## Explicit audited retarget

Delivery always uses the event's recorded target_channel_id. Editing the global channel setting does not reroute queued work. For an undelivered event requiring a different channel, use the repository retarget operation in the authorized application environment, with the exact event ID, reviewed channel ID, named operator and incident reason. The API is:

repo.retarget(event_id, channel_id, actor=operator, reason=incident_reason, now=datetime.now(timezone.utc))

Import notify_queue_repo from swingbot.core.db.repositories.notify_queue and datetime/timezone from datetime; repo is notify_queue_repo(). Provide those values as local Python variables without exposing secrets. True means the audited row transaction committed. False means the row does not exist, is already delivered or has an active lease; inspect the record and wait for a live lease to expire instead of forcing ownership. Empty actor/reason or invalid channel raises ValueError. The history records timestamp, actor, reason and old/new channel; rendering payload and event ID do not change. Snapshot errors remain blocked after retarget, requiring a separately reviewed data repair. Never clear delivered_at or delete pending rows to force another attempt.

## Alert rows (v263)

With `ALERT_EARLY_POST=on`, the scheduled scan writes each early alert to
this queue as kind `alert`, in two phases. The stub (plan id, ticker,
analysed time) is written before the trade is logged and is due only after
120 seconds. The fill (the built embed, the simple embed and the chart path)
makes the row due at once and wakes delivery. Delivery sends through the
same per-alert body as an end-of-scan alert (cooldown, simple-channel
mirror, firehose routing). An alert the symbol cooldown holds is
acknowledged with message ID `held`. A stub never filled (a crash between
the phases) is sent after its hold with the plan's fallback embed. Alert
rows count in the health panel's pending, blocked and oldest-age figures
like any other row. The 30-second watcher tick re-sends them after a restart
or a Discord outage, at least once and with the same Event ID.

## Alert rows with simple-first (v273)

With `ALERT_SIMPLE_FIRST=on` (and `ALERT_EARLY_POST=on`) an `alert` row has
three phases. The stub is written as in v263. The simple fill stores the
simple embed and sets `full_pending: true`, which makes the row due at once.
Delivery then posts only the simple alert, records the symbol cooldown, and
re-holds the row (outcome `reheld` in the tick log) with `simple_done_at` set
and its attempt count lowered by one, so the hold never counts toward
`ALERT_MAX_ATTEMPTS`. The full fill stores the full embed and the chart path
and clears `full_pending`. The next claim posts the full alert silently, with
no second simple post and no second cooldown record. A row still
`full_pending` when its `ALERT_FULL_HOLD_S` hold expires posts the plan's
fallback embed without a chart. A plan that ends between the two posts is
acknowledged stale; its own lifecycle message is delivered as usual. A
re-held row counts as pending in the health panel, so an oldest-pending age
up to `ALERT_FULL_HOLD_S` is normal while this switch is on. A row without
`full_pending` (any v263 row) takes the v263 path unchanged.

## Delivery modes (v276)

`ALERT_DELIVERY` decides who posts a claimed row. With `python`, the default,
nothing above changes. With `shadow`, the bot posts as before, and a copy of
each posted row also goes through Kafka to the Java dispatcher, which posts it
to a test channel for comparison. With `java`, the bot still claims the row and
runs every gate and renderer, then hands the rendered posts to the dispatcher
instead of calling Discord:

- A handed-off row's lease is its deadline plus 15 s (35 s by default) instead
  of 120 s. The dispatcher never starts a post after the deadline.
- Every post carries a per-role Discord nonce, so a re-post by either side
  returns the existing message instead of a second one.
- The dispatcher's result is applied to the row by a consumer inside the bot.
  While that consumer is unhealthy, handed-off rows are held, not reclaimed,
  for at most `ALERT_HELD_MAX_S` (300 s). After that they post directly, and
  an `alert` row carries the banner
  `⚠ Delayed {minutes} min — re-check the entry before placing the order`.
- A broker outage costs one 2 s timeout and then 60 s of direct posting.
- Health counts handed-off rows as pending. The tick's log line adds
  `handed_off=`, `deferred=` and `mode=`. The ops channel pings for a held row
  and warns for a row due for more than 3 minutes.

Retries, backoff and attempt limits are unchanged: a hand-off is not an attempt,
and a failed result is one. Rollout, switches and the signing-secret rotation:
DEPLOY_HETZNER.md § v276 alert dispatcher rollout.

## Rollback

Prefer a forward repair. If rollback is required, stop the new consumer and pause admin close/cancel writes first; take and verify a database backup and record the pending queue. Application and schema rollback must be planned together. The downgrade copies promoted delivery fields into doc and preserves every queue row and immutable snapshot; a later re-upgrade preserves canonical identity.

**Image-only rollback is forbidden.** `deploy.sh` with an older image aborts at the pre-start migration ("Can't locate revision") with bot, admin and refresher stopped (restore with `unset SWING_BOT_IMAGE; docker compose up -d --no-build --wait bot admin refresher`); were it forced past that, the old image would start the old DELETE-drain consumer against the preserved v197 queue: it would re-post every acknowledged notice kept for seven days and fail on the nested payload, and old admin closes would fail their queue insert against the NOT NULL v197 columns and silently drop the notice. The only supported rollback is the point-in-time restore through `scripts/ops/rollback_to.sh` / DB_RESTORE.md, which returns schema and queue together with the image.

An old application still contains destructive draining and cannot safely consume this preserved queue. Do not start it against new pending records without an explicitly reviewed compatibility conversion and inspection. Keep delivery stopped while deciding the recovery path; queue preservation takes precedence over a nominal application restart. Use DB_RESTORE.md for a separately authorized point-in-time restore, including its scanning-paused recovery state. No rollback action is authorized merely by this document.

**v263 `alert` rows.** An image older than the v263 release does not know the
`alert` kind and blocks those rows as `malformed_payload`. Roll the image back
to the v263 release or newer only. To stop new rows, set
`ALERT_EARLY_POST=off` (DEPLOY_HETZNER.md § v263 early alerts and stream
monitor rollout); rows already queued are still delivered by this release.

**v273 `full_pending` rows.** Before any image rollback, set
`ALERT_SIMPLE_FIRST=off` and wait until no undelivered `alert` row has
`full_pending: true` (DEPLOY_HETZNER.md § v273 simple-first alerts and chart
render process rollout gives the read-only count). A v263-era image that
meets such a row posts its stored simple embed and the plan's fallback full
embed without a chart.

**v276 hand-offs.** An image older than v276 knows neither `handed_off_at` nor
the nonces. Never roll back past v276 while a row is handed off: the rollback
scripts drain first (`ALERT_DELIVERY=python`, `PLAN_EVENTS_PUBLISH=off`, wait
up to 60 s plus a 35 s settle window) and stop for the partner if a row is still out.
