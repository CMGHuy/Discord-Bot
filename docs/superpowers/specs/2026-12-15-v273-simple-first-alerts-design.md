# v273 — Simple-first alerts: the simple alert posts before the chart, the chart renders off the GIL

**Version:** ui 1.60.1 · bot 2.23.4
**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** veteran-trader, staff-engineer, quant-engineer

## Why

v263's early post (`ALERT_EARLY_POST=on`) was judged on the 2026-12-14 NY
session (v263 spec `## Results`, Rollout step 2). `signal_to_post_s` p50 fell
from 117 s (flag off, 2026-12-11, n=25) to **44.6 s** (p90 54.4 s, n=14). That
missed the pre-registered 15 s bar, and the partner waived it and recorded a PASS
(2026-12-15), asking for a follow-up that reaches 15 s. The direction was theirs:
**plan and post the simple alert first, with no chart, and issue the full alert
afterwards, reusing the same plan and rendering its chart then.**

Where the 44 s goes (bot.log, MU, scan `s-1230r0`, 2026-12-14 UTC):

| Stage | Wall clock | Seconds |
|---|---|---|
| frame analysed → plan armed (`Plan armed: MU`) | 12:31:48 → 12:31:56 | ~8 |
| plan armed → chart generated (`Chart generated for MU`) | 12:31:56 → 12:32:15 | ~19 |
| chart → `early post: MU` (embed build, outbox fill) | 12:32:15 → 12:32:30 | ~15 |
| early post → Discord ack (`alert posted ... simple-alerts`, then full) | 12:32:30 → 12:32:33 | ~3 |

The other 13 alerts ran 29–67 s. Two causes:

1. **The simple alert waits for the chart.** `_build_alert`
   (`swingbot/core/scanning/scan_run.py:1400`) persists the plan, logs the
   paper trade, renders the chart (`_render_alert_chart`), builds the embed and
   `build_simple_alert(item)` (`alert_embeds.py:456`), and only then hands the
   whole 4-tuple to `_hand_over` → `EarlyOutboxSink.fill`
   (`early_post.py:186`). Delivery (`alert_delivery._deliver` →
   `alerts._deliver_alert`) posts the simple mirror first, then the full alert.
   The simple text is cheap string formatting, but it rides behind ~34 s of
   chart and embed work.
2. **The chart and embed time is mostly GIL contention.** Analysis runs on
   `map_tickers`' thread pool (`fetch.py:940`, `SCAN_WORKERS`). The early-post
   consumer is one more thread under the same GIL, so a ~19 s "render" is
   largely waiting for CPU while the remaining tickers are analysed.

Reordering fixes the simple alert. The full alert also needs its render off
the GIL, or it stays near 40 s.

**Edge: none (integrity).** As in v263: earlier alerts should give earlier,
better resting-order placement, but no expectancy lift is claimed or measured.
The work is latency, judged on latency.

## Goals

| Clock | Today (2026-12-14) | Target (session) |
|---|---|---|
| `simple_signal_to_post_s` (new): analysed → simple alert acked | ~42 s (posted ~1 s before the full) | **p50 ≤ 15 s, p90 ≤ 30 s** |
| `signal_to_post_s` (existing): analysed → full alert acked | p50 44.6 s | **p50 ≤ 30 s** |

Both clocks start at the same `analysed_at` stamp (`scan_run.py:455`, the
wall-clock time a ticker's frame finished analysis), the stamp the
2026-12-14 baseline used. The ~8 s "analysed → plan armed" stage is not
changed by this spec. That leaves the simple target ~7 s for persist, the
paper-trade log and the Discord ack, so per-stage timings are recorded (§
Telemetry) to show where any miss lands.

Non-goals: no change to what is posted (same simple embed, same full embed,
same chart), to which plans post, to the posting gate, the heat reserve or
the cluster suppression. `!check` and the flag-off end-of-scan path stay
byte-identical.

## Design

### Flow (early order with an outbox sink)

```
early-post consumer thread (one, as today):
  labels (heat reserve, cluster suppression: may return held/suppressed)
  -> persist plan -> stub outbox row -> log paper trade
  -> build_simple_alert(item)            (string formatting, no chart)
  -> fill_simple(event_id, simple)       row due now, full part pending
  -> wake delivery                       next ticker starts here: the consumer does not wait for the chart
  -> submit render job                   returns a future at once

delivery (bot loop):
  simple phase: cooldown checks -> post simple -> record cooldown 'posted' -> MIRROR_POSTED -> re-hold

full-alert finisher thread (new, one):
  render future done -> build_embed -> fill_full(event_id, full) -> wake delivery

delivery (bot loop):
  full phase: no cooldown re-check -> post full alert, silent (existing mirror_landed path)
```

The integrity order is unchanged: no alert, simple or full, posts before the
plan is stored and the paper trade is logged (partner, 2026-12-15). The heat
reserve and cluster suppression (`_apply_alert_labels(..., early=True)`)
still run first on the early order, so a plan they hold or suppress never
reaches `fill_simple`. No gate runs between the simple and the full post
that can withdraw an alert. The one exception is the plan ending (`_stale_reason`), and that is
covered by its own lifecycle message (§ Error handling).

### Three-phase outbox (`ALERT_SIMPLE_FIRST`)

**Repository** (`swingbot/core/db/repositories/notify_queue.py`):

- `fill_payload` stays as it is (unleased rows only).
- New `fill_full_payload(event_id, updates, *, now)`. It merges the full
  part into a row whose payload carries `full_pending: True`, **whatever its
  lease**, clears `full_pending`, and sets `full_ready_at`. It never changes
  `lease_*` or `attempt_count`. It returns False only for a delivered row or
  one without `full_pending`. This removes the lease race (panel, staff
  BLOCKING): a render that finishes while the simple post holds the lease
  still lands.
- New `rehold(event_id, token, *, now, hold_s)`, used by the simple phase
  after the mirror post. Under the owned-row lock it clears the lease and
  **decrements `attempt_count`**, because the simple phase is not a failed
  attempt and `ALERT_MAX_ATTEMPTS` keeps its meaning. It sets
  `next_attempt_at` = now when `full_pending` is already False (the full part
  landed during the post), else now + `hold_s`.

**Outbox** (`alert_outbox.py`): `fill_simple(event_id, simple_embed)` stores
`simple_embed`, sets `full_pending: True` and makes the row due now (through
`fill_payload`, because the stub is unleased at that point). `fill_full(event_id, alert)`
wraps `fill_full_payload`. `fill_alert` (both parts at once) stays for the
switch-off path. `analysed_at` stays in the payload through all three phases
and is never overwritten.

**Sink** (`EarlySink`, `early_post.py:168`): gains `fill_simple` with the
same halt contract as `fill`. A storage error halts with no alerts, and a
claimed or delivered row only logs.

**Delivery** (`alert_delivery.send_alert_event`), for a row with
`full_pending` and no `MIRROR_POSTED`:

- runs the existing cooldown checks (`already_posted`, `suppressed`),
  `_stale_reason` and `_IN_FLIGHT`. These are the same gates, moved to the
  first post the partner sees;
- posts the simple mirror only (`alerts._mirror`), records cooldown
  `posted` (today written by the full post in `_post_alert`), marks
  `MIRROR_POSTED` and emits `alert.simple_posted`;
- returns a new sender outcome `REHOLD`. `lifecycle_delivery._deliver_one`
  maps it to `rehold(..., hold_s=ALERT_FULL_HOLD_S)`.

For a row with `MIRROR_POSTED`, the full phase skips the cooldown checks
(the simple phase recorded the post, and re-checking would hold its own
alert), keeps `_stale_reason`, and posts the full alert through the existing
`mirror_landed=True` path, silent.

When the hold expires with the full part still pending, the row posts the
plan's fallback embed with no chart (`_alert_tuple`'s `embed is None`
branch), silent, and the report counts a `fallback`. `ALERT_FULL_HOLD_S`
defaults to **120 s**. It must exceed `CHART_RENDER_TIMEOUT_S` + one
in-thread render under load (~40 s on 2026-12-14) + embed build, and config
validation rejects a value below 2 × `CHART_RENDER_TIMEOUT_S` + 30.

**Levels never change between the posts.** The simple embed, the full embed
and the fallback embed are all built from the one stored plan (`plan_id` in
the payload). The full phase compares the full embed's `entry_price` extra
with the simple embed's. A mismatch is logged as an error and counted as
`level_mismatch` in the report, and it is a pass-rule failure (rule 3).

`ALERT_SIMPLE_FIRST` needs `ALERT_EARLY_POST=on`. With early post off it
does nothing, and the config reload logs one warning.

### Full-alert finisher

A new single daemon thread, `alert-finisher` in `early_post.py`, takes
`(item, event_id, future)` jobs from a bounded queue (maxsize 64). For each
job it waits on the render future, builds the embed (`build_embed` +
`lane_overlap`) and calls `EarlySink.fill_full`. The consumer thread never
waits on a render, so ticker N+1's simple alert does not queue behind ticker
N's chart (panel, staff advisory 2).

Halt contract: a halting storage error in the finisher sets a halt flag on
the `EarlyPoster`. The consumer checks the flag before every item and raises
the same `StoreWriteHalt` it raises today. The finisher's row stays
`full_pending`, so the hold posts the fallback once the database returns.
`EarlyPoster.finish()` joins the finisher after the consumer, with the same
timeout handling as the consumer, so the scan's end pass never starts
before the early alerts are filled. With `ALERT_SIMPLE_FIRST=off` the
finisher is never started, and render + embed + `fill_alert` run inline as
today.

### Chart render process (`CHART_RENDER_PROCESS`)

New module `swingbot/core/scanning/chart_worker.py`:

- One spawn-context `ProcessPoolExecutor(max_workers=1)` (the `_SPAWN_CTX`
  of `fetch.py:239-322`). Its **initializer imports
  `swingbot.core.charts.chart_style`, the trade-chart and decision-chart
  modules**, so the Agg backend, the Inter TTF `rcParams` and the mplfinance
  styles match the bot (`chart_style.py:14-27`).
- **Warm-up:** at the start of every scheduled scan that has the switch on,
  a no-op job is submitted, so the import cost never lands on the session's
  first alert.
- **Timeout from task start, not submit:** the job records its start time in
  the worker, and the bot waits `CHART_RENDER_TIMEOUT_S` (default 20 s)
  measured from that start. Time spent queued behind an earlier render is
  reported as `render_queue_s`, not counted against the timeout.
- **A timeout kills the worker:** the pool's process is terminated and the
  pool recreated (the per-call-kill lesson of `fetch._run_bounded`), so a
  hung render never blocks later ones and never outlives the bot. That
  render falls back in-thread once. After 3 failures in one scan, the rest
  of that scan renders in-thread.
- **Lifecycle:** started lazily, only from `_render_alert_chart`, which runs
  in the `bot` container's scan. `admin` and `refresher` never import the
  module's pool. It is shut down on SIGTERM and bot stop. A SIGHUP that turns
  the switch off shuts it down after the in-flight job, and renders from then
  on go in-thread.
- **Inputs:** the bot builds everything and sends it pickled: `df` exactly
  as the in-thread call receives it (no trimming, the same tz-aware index
  and the same last bar), `nums`, sources, the horizon dict, market price,
  trendline fit, currency symbol, and for the decision chart the
  `TradePlanV2` plus the context `analyze.build_decision_context` already
  built in the bot. The worker never receives `fresh_data` or `spy_df`.
  Pickle time is measured as `render_pickle_s`. If a session's p50 exceeds
  1 s, the plan's Results record it as a cost.
- **Cost:** the worker's RSS is read once per scan (`VmRSS` from the child's
  `/proc/<pid>/status`, no new dependency) and logged. The rollout records it. Above 400 MB, the next spec owns
  it.

The switch works on both the early and the end-of-scan path. Off, the call is
byte-identical to today.

### Configuration

Four new fields in `swingbot/config.py`, beside `ALERT_EARLY_POST`
(`config.py:192`), and in `.env.example`, all hot-reloaded on SIGHUP:
`ALERT_SIMPLE_FIRST` (`off`), `ALERT_FULL_HOLD_S` (120),
`CHART_RENDER_PROCESS` (`off`), `CHART_RENDER_TIMEOUT_S` (20).

### Telemetry

- New event `alert.simple_posted`: `ticker`, `horizon`, `direction`,
  `simple_signal_to_post_s`, and `clamped` (True when the wall clock stepped
  back and the value was clamped to 0). Registered in `event_catalogue.py`.
- `alert.posted` gains `render_queue_s`, `render_s`, `render_pickle_s`,
  `embed_s`, `simple_to_full_s` and `clamped`, all nullable. The stage
  durations are measured with `time.monotonic()` inside one process. Only
  the two `*_signal_to_post_s` clocks use the wall-clock `analysed_at`.
  `simple_to_full_s` is the difference of two `time.time()` acks in the bot
  process.
- `scripts/reports/early_post_report.py` reports, per NY session: both
  clocks (p50/p90/n), the same split for the first 30 minutes after the open
  (09:30–10:00 ET, the burst when resting orders are placed), the clamped
  count, fallback count, `level_mismatch` count, scan duration p50,
  `SCAN_WORKERS` and the worker RSS.

## Rollout

One switch per full NYSE weekday session, through `mirror-prod`, mirrored in
the `DEPLOY_HETZNER.md` v263/v273 switch table, read after 02:00 Berlin, with
Results recorded in this spec. Every verdict records n, scan-duration p50,
`SCAN_WORKERS` and the worker RSS beside it:

1. Release with both switches `off`.
2. `ALERT_SIMPLE_FIRST=on` for one session → verdict on rules 1, 3, 4, 5.
3. `CHART_RENDER_PROCESS=on` for one session → verdict on rules 2, 3, 4, 5.

**Pass rules (pre-registered 2026-12-15, before any data).** A session with
fewer than 5 alerts is not judged, and the next weekday is the session.

1. `simple_signal_to_post_s` p50 ≤ **15 s** and p90 ≤ **30 s**.
2. `signal_to_post_s` p50 ≤ **30 s**, judged with both switches on.
3. Integrity: **0** alerts posted without a stored plan and paper trade,
   **0** rows with two simple posts, **0** `level_mismatch`.
4. Fallback-embed posts (full part never filled) ≤ **5 %** of the session's alerts.
5. Scan duration p50 no more than **10 %** above the previous full weekday's.

A FAIL turns that switch back `off` (via `mirror-prod`), and the Results
record why. The open-window split is reported, not judged.

### Rollback

1. Both switches `off` first (`env_set.py` + SIGHUP). New rows then go
   through the two-phase path.
2. Wait until no `alert` row has `full_pending: True` undelivered, which
   takes at most `ALERT_FULL_HOLD_S` after the last early scan (read-only
   `psql` count).
3. Only then roll back with `scripts/ops/rollback_code.sh` (code-only, v220) to a v263-or-newer
   image (older images block `alert` rows, `alert_outbox.py:13-14`). A
   v263-era image that meets a leftover `full_pending` row posts its stored
   simple embed and the plan's fallback full embed (no chart): degraded, not
   lost. Step 2 exists to avoid that.

## Error handling summary

| Failure | Behaviour |
|---|---|
| `fill_simple` storage error | halt with no alerts; the stub's 120 s hold posts the fallback |
| row already claimed or delivered at `fill_simple` | no-op, logged |
| simple post rejected or failed | `MIRROR_POSTED` unset, normal retry; once the full part lands, a retry posts both |
| full part lands while the simple post holds the lease | `fill_full_payload` ignores the lease; `rehold` makes the row due at once |
| finisher storage error | halt flag → consumer raises `StoreWriteHalt`; the row's hold posts the fallback |
| full part never filled within `ALERT_FULL_HOLD_S` | fallback embed, no chart, silent; counted |
| plan ended between the posts | full post skipped (`_stale_reason`); the plan's lifecycle message (cancelled/closed/expired) posts as for any plan with a posted alert, and a test pins it |
| render worker timeout (from task start) | worker killed, pool recreated, one in-thread render, `swallowed()` |
| worker crash or pickle error | one in-thread render, `swallowed()`; 3 per scan → in-thread for the rest |
| SIGHUP switch off / bot stop / SIGTERM | worker shut down after the in-flight job; no orphan |

## Testing

Every item below is new or updated pytest in the same work, and joins its
existing suite in `tests/suites.toml`:

- **Repository:** `fill_full_payload` lands on a leased `full_pending` row,
  refuses a delivered row and one without `full_pending`, and never touches
  the lease or the attempt count. `rehold` decrements the attempt count, and
  is due now when the full part already landed or at the hold otherwise.
  These run against the shared `swing-db` (`/replicate-prod-db` first).
- **Outbox and sink:** stub → simple → full transitions, `analysed_at` kept
  through all three, claimed-row no-op, and the `fill_simple` halt contract.
- **Delivery:** the simple phase runs the cooldown checks, posts the mirror,
  records cooldown `posted`, emits `alert.simple_posted` and returns
  `REHOLD`. The full phase skips the cooldown checks, posts silently and
  posts no second mirror. A failed simple post means both post later. A
  stale plan skips the full post, and its lifecycle message still posts. A
  level mismatch is logged and counted. A fallback is posted after the hold.
- **Order:** on the early order, `fill_simple` is called after `log_trade`
  and before the render job is submitted, and the consumer returns before
  the render future completes (call-order tests with a blocking fake
  render).
- **Finisher:** fills the full part, sets the halt flag on a storage error
  (the consumer then raises), and `finish()` joins it.
- **Chart worker:** parity with the in-thread render on fixed fixtures
  (legacy `generate_trade_chart` and `render_decision_chart`), with the
  Inter TTF present and absent and a tz-aware index. `savefig` metadata is
  fixed and the test compares decoded pixel arrays, not file bytes. Also
  covered: timeout measured from task start (a queued job does not time
  out), a timeout that kills and recreates the pool, crash and pickle-error
  fallbacks, the 3-per-scan cut-over, warm-up, and shutdown that leaves no
  child process alive.
- **Config:** the four fields, their defaults, the `ALERT_FULL_HOLD_S`
  floor, and the warning for `ALERT_SIMPLE_FIRST=on` with early post off.
- **Switches off:** the existing early-post and end-of-scan tests stay
  byte-identical with both switches off.
- **Telemetry:** the `alert.simple_posted` fields, the new `alert.posted`
  fields in the catalogue, and the report computing both clocks, the
  open-window split, clamped, fallback and `level_mismatch` counts.

Every touched function stays under complexity 15.

## Panel review

Panel 2026-12-15 (veteran-trader, staff-engineer, quant-engineer). No seat
returned CLEAN.

- staff-engineer (BLOCKING): `fill_payload` refuses a leased row, so a full fill racing the simple post is dropped to the fallback -- applied (`fill_full_payload` ignores the lease; `rehold` makes the row due at once).
- staff-engineer: one consumer thread serialises simple posts behind renders -- applied (render future plus the `alert-finisher` thread; the halt contract moves with it).
- staff-engineer + quant-engineer: a hung render blocks the persistent pool, and queue wait trips the timeout -- applied (timeout from task start, a timeout kills and recreates the pool, `render_queue_s`).
- staff-engineer: re-hold needs a new outcome and repo method, and `ALERT_MAX_ATTEMPTS` semantics -- applied (`REHOLD` outcome, `rehold` decrements the attempt count).
- staff-engineer + veteran-trader: cooldown recorded only by the full post; gates could withdraw an alert after the simple post -- applied (cooldown checked and recorded in the simple phase; labels run before `fill_simple`; only plan end can intervene).
- staff-engineer: four `.env` keys undeclared; SIGHUP behaviour -- applied (§ Configuration; SIGHUP off shuts the worker down).
- staff-engineer: no rollback section -- applied (§ Rollback).
- staff-engineer: worker RSS and container ownership unstated -- applied (bot only, RSS logged, 400 MB line).
- staff-engineer: `EarlyOutboxSink` is `EarlySink` -- applied.
- veteran-trader: full or fallback levels may differ from the simple post -- applied (one stored plan; `level_mismatch` counted; rule 3).
- veteran-trader: p50 alone hides the open burst -- applied (simple p90 ≤ 30 s in rule 1; the open window reported).
- veteran-trader: a 90 s hold is close to the worst render path -- applied (120 s default, a config floor of 2 × timeout + 30).
- veteran-trader: confirm the lifecycle message for a plan that ends between the posts -- applied (error table, test).
- veteran-trader: risk-manager absent from the panel -- rejected: no sizing, cap or heat logic changes; the heat reserve runs unchanged before `fill_simple`.
- quant-engineer: the worker needs the bot's chart setup (Agg, Inter TTF) -- applied (initializer imports the chart modules; parity with the TTF present and absent).
- quant-engineer: where the decision context is built, and pickle cost -- applied (built in the bot, `fresh_data`/`spy_df` never sent, `render_pickle_s`).
- quant-engineer: "frame slice" undefined -- applied (the exact `df`, tz-aware test).
- quant-engineer: clamp bias and the clock sources -- applied (`clamped` flag counted; monotonic stage timings; `analysed_at` kept through all phases).
- quant-engineer: record n, scan duration and `SCAN_WORKERS` with each verdict; per-stage fields -- applied.
- quant-engineer: warm-up for the first render -- applied.
- quant-engineer: the PNG byte comparison is flaky -- applied (fixed metadata, pixel-array compare).

## Results

### Rollout step 2: `ALERT_SIMPLE_FIRST=on`, 2026-12-22 (V273-17)

Switch on 2026-12-21 15:19 UTC (mirror commit ec3446c38), NY session 2026-12-22, bot 2.26.0.
`ALERT_FULL_HOLD_S` 120 (read 2026-12-21); `SCAN_WORKERS` 1; worker RSS n/a (`CHART_RENDER_PROCESS=off`).
Read 2026-12-23 with `early_post_report.py --date 2026-12-22 --previous 2026-12-18`, run by the
partner. 12-18 is the comparison day because the switch went on during the 12-21 session.

| Measure | Value | Target | Result |
|---|---|---|---|
| `simple_signal_to_post_s` p50 / p90 (n) | 37.1 s / 41.7 s (13) | p50 <= 15 s and p90 <= 30 s (rule 1) | FAIL |
| `signal_to_post_s` p50 / p90 (n) | 49.7 s / 60.8 s (13) | p50 <= 30 s (rule 2, judged in V273-18) | - |
| Open window 09:30-10:00 ET: simple p50 (n); full p50 (n) | 38.7 s (3); 49.7 s (3) | reported, not judged | - |
| Stage p50s: render_queue / render / render_pickle / embed / simple_to_full | n/a / 6.5 / n/a / 4.7 / 9.7 s | reported | - |
| Posted without stored plan; without paper trade | not read | 0; 0 (rule 3) | not read |
| Two simple posts for one key; `level_mismatch` | 0; 0 | 0; 0 (rule 3) | PASS |
| Fallback posts | 0 of 13 (0.0 %) | <= 5 % (rule 4) | PASS |
| Scan duration p50 against 2026-12-18 | 72.8 s vs 109.3 s (-33.4 %) | <= +10 % (rule 5) | PASS |
| Clamped clocks | 0 | reported | - |
| Finisher / simple-phase log lines | not read | 0 expected | - |

**Verdict: FAIL.** Rule 1 missed by 22.1 s at p50 and 11.7 s at p90. The open-window simple p50
(38.7 s, n=3) was close to the session's 37.1 s. The simple clock starts at `analysed_at`, and the
recorded stages do not cover that phase, so this report does not show where the time goes.
The scan-duration drop is not attributed to v273: other releases landed between 12-18 and 12-22.
The stored-plan and paper-trade query and the log count were not run; they cannot change a FAIL.

Switched back `off` 2026-12-23 17:30 UTC (partner-confirmed), read back `on off off`; 0 alert rows
waiting for their full part afterwards.

#### Where the simple alert's delay went (read 2026-12-23)

From `bot.log` and the events file for 2026-12-22, 13 alerts, median per segment:

| Segment | Median | Range |
|---|---|---|
| Frame analysed -> paper trade logged | 19.7 s | 10.1 - 26.2 s |
| Paper trade logged -> simple alert queued | 15.1 s | 5.3 - 19.2 s |
| Queued -> Discord ack | 3.5 s | 2.3 - 6.6 s |

- The second segment holds work the simple alert does not use: two full reads of the trade table
  (`get_stats`, about 1 s each on production) and `_intraday_annotation` (`item.intraday` is read
  only by the full embed; a stale cache makes it fetch 700 days of hourly bars). How the 15 s splits
  between them is not measured.
- Removing the whole second segment would leave a median of 23.1 s and a 12th-of-13 value of
  26.1 s: rule 1's p90 would pass, its 15 s p50 would still fail. The first segment needs its own
  stage timings.
- `CHART_RENDER_PROCESS` does not act on these segments: an alert's render starts after its simple
  alert is queued.
