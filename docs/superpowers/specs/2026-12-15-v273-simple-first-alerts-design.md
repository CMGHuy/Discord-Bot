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

| Clock | Today (2026-12-14) | Target (session p50) |
|---|---|---|
| `simple_signal_to_post_s` (new): analysed → simple alert acked | ~42 s (posted ~1 s before the full) | **≤ 15 s** |
| `signal_to_post_s` (existing): analysed → full alert acked | 44.6 s | **≤ 30 s** |

Non-goals: no change to what is posted (same simple embed, same full embed,
same chart), to which plans post, to the posting gate, the heat reserve or
the cluster suppression. `!check` and the flag-off end-of-scan path stay
byte-identical.

## Design

### Flow (early order with an outbox sink)

```
labels -> persist plan -> stub outbox row -> log paper trade
  -> build_simple_alert(item)            (string formatting, no chart)
  -> fill_simple(event_id, simple)       row due now, full part still pending
  -> wake delivery                       posts the simple alert, sets MIRROR_POSTED, re-holds the row
  -> chart render (spawn worker)         persistent process, its own CPU
  -> build_embed -> fill_alert(full)     row due again
  -> wake delivery                       posts the full alert, silent (existing mirror_landed path)
```

The integrity order is unchanged: no alert, simple or full, posts before the
plan is stored and the paper trade is logged (partner, 2026-12-15).

### Three-phase outbox (`ALERT_SIMPLE_FIRST`)

`swingbot/core/scanning/alert_outbox.py` gains `fill_simple(event_id,
simple_embed)`: it stores `simple_embed` on the stub, sets a payload marker
`full_pending: True`, and makes the row due now. `fill_alert` is unchanged
apart from clearing `full_pending`. `EarlyOutboxSink` gains `fill_simple`,
with the same halt contract as `fill`: a storage error halts with no alerts,
and an already-claimed row only logs.

Delivery (`alert_delivery.py`), for a row with `full_pending`:

- posts the simple mirror only (`alerts._mirror`), marks `MIRROR_POSTED`
  (existing `_mark_mirror`) and emits `alert.simple_posted`;
- puts the row back on hold for `ALERT_FULL_HOLD_S` (default 90 s) without
  counting an attempt;
- when the full fill lands, the existing `mirror_landed=True` path posts the
  full alert only, silent;
- when the hold expires with the full part still pending, it posts the plan's
  fallback embed with no chart (`_alert_tuple`'s `embed is None` branch),
  silent, and counts a `fallback` in the report.

A simple post that fails at Discord leaves `MIRROR_POSTED` unset, so the full
phase posts both, as a retry does today. A plan that ends between the two
posts is skipped by `_stale_reason`, the simple alert stays up, and the plan's
normal lifecycle message follows.

`ALERT_SIMPLE_FIRST` needs `ALERT_EARLY_POST=on`. With early post off it
does nothing, and the config reload logs one warning.

### Chart render process (`CHART_RENDER_PROCESS`)

A new module `swingbot/core/scanning/chart_worker.py` owns one persistent
spawn-context `ProcessPoolExecutor(max_workers=1)` (the `_SPAWN_CTX` pattern
from `fetch.py:239-322`), started lazily on the first render and shut down on
SIGTERM and bot stop. No orphan worker may outlive the bot (cf. the 2026-11-06
probe-orphan incident).

`_render_alert_chart` sends plain, picklable inputs: the frame slice, `nums`,
sources, horizon dict, market price, trendline fit, currency symbol, and the
`TradePlanV2` plus decision context for `render_decision_chart`. It gets back
the PNG path. On a timeout (`CHART_RENDER_TIMEOUT_S`, default 20 s), a worker
crash or a pickle error, it renders in-thread once and logs through
`swallowed(log, "scan.chart_worker.*", ...)`, never halting. After 3 failures
in one scan, the rest of that scan renders in-thread.

The switch works on both the early and the end-of-scan path. Off, the call is
byte-identical to today.

### Telemetry

- New event `alert.simple_posted`: `ticker`, `horizon`, `direction`,
  `simple_signal_to_post_s` (same `analysed_at` stamp as `signal_to_post_s`),
  registered in `event_catalogue.py`.
- `alert.posted` gains `render_s`, `embed_s` and `simple_to_full_s`, all
  nullable.
- `scripts/reports/early_post_report.py` reports both clocks (p50/p90/n), the
  fallback count and scan duration p50.

## Rollout

One switch per full NYSE weekday session, through `mirror-prod`, mirrored in
the `DEPLOY_HETZNER.md` v263/v273 switch table, read after 02:00 Berlin, with
Results recorded in this spec:

1. Release with both switches `off`.
2. `ALERT_SIMPLE_FIRST=on` for one session → verdict on rules 1, 3, 4, 5.
3. `CHART_RENDER_PROCESS=on` for one session → verdict on rules 2, 3, 4, 5.

**Pass rules (pre-registered 2026-12-15, before any data).** A session with
fewer than 5 alerts is not judged, and the next weekday is the session.

1. `simple_signal_to_post_s` p50 ≤ **15 s**.
2. `signal_to_post_s` p50 ≤ **30 s**, judged with both switches on.
3. Integrity: **0** alerts posted without a stored plan and paper trade, and
   **0** rows with two simple posts.
4. Fallback-embed posts (full part never filled) ≤ **5 %** of the session's alerts.
5. Scan duration p50 no more than **10 %** above the previous full weekday's.

A FAIL turns that switch back `off` (via `mirror-prod`), and the Results
record why.

## Error handling summary

| Failure | Behaviour |
|---|---|
| `fill_simple` storage error | halt with no alerts; the stub's 120 s hold posts the fallback |
| row already claimed at `fill_simple` | no-op, logged |
| simple post rejected or failed | `MIRROR_POSTED` unset; the full phase posts both |
| full part never filled within `ALERT_FULL_HOLD_S` | fallback embed, no chart, silent |
| plan ended between the posts | full post skipped (`_stale_reason`) |
| render worker timeout, crash or pickle error | one in-thread render, `swallowed()`; 3 per scan → in-thread for the rest |
| bot stop or SIGTERM | worker shut down, no orphan |

## Testing

Every item below is new or updated pytest in the same work, and joins its
existing suite in `tests/suites.toml`:

- **Outbox:** stub → simple → full transitions, claimed-row no-op,
  `full_pending` re-hold without an attempt count, fallback after
  `ALERT_FULL_HOLD_S`.
- **Delivery:** a simple-only row posts the mirror, emits
  `alert.simple_posted` and re-holds. The full phase posts silent with no
  second mirror. A failed simple post means both post. A stale plan skips
  the full post.
- **Order:** on the early order, `fill_simple` is called after `log_trade`
  and before the render (a call-order test).
- **Chart worker:** the worker's PNG is byte-identical to the in-thread
  render for fixed fixtures (legacy `generate_trade_chart` and
  `render_decision_chart`). Timeout, crash and pickle-error fallbacks are
  tested, as are the 3-per-scan cut-over and the shutdown that leaves no
  process alive.
- **Switches off:** the existing early-post and end-of-scan tests stay
  byte-identical with both switches off.
- **Telemetry:** the `alert.simple_posted` fields, the new `alert.posted`
  fields in the catalogue, and the report computing both clocks and the
  fallback count.

Every touched function stays under complexity 15.

## Open for the panel

- Whether `ALERT_FULL_HOLD_S` = 90 s is long enough for the worst render under
  load (2026-12-14 max signal_to_post was 67 s).
- Whether the spawn worker's import time (first render of a session) needs a
  warm-up at scan start.

## Results

_Filled after each switch-on session._
