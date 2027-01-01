# v273 — Simple-first alerts: the simple alert posts before the chart, the chart renders off the GIL (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-15-v273-simple-first-alerts-design.md](../specs/2026-12-15-v273-simple-first-alerts-design.md)
**Brief:** `.superpowers/briefs/2026-12-15-v273-simple-first-alerts.md` (line numbers at `c3f51da95`)

## Goal

**Why.** v263's early post brought the time from "frame analysed" to "alert on
Discord" down from 117 s to a 44.6 s median on the 2026-12-14 NY session. The
partner recorded that as a PASS and asked for a follow-up that reaches 15 s. The
log of that session shows where the time goes: the simple alert is cheap string
formatting, but it rides behind ~19 s of chart render and ~15 s of embed build
and outbox fill, and most of that "render" is the early-post consumer thread
waiting for the GIL while the scan's thread pool analyses the remaining
tickers. The partner's direction: plan the alert and post the simple version
first, with no chart, then post the full alert from the same stored plan once
its chart is rendered.

**What changes.** Two switches, both `off` at release and turned on one NY
session at a time. `ALERT_SIMPLE_FIRST=on` splits the early order's outbox row
into three phases. The consumer still runs the labels, persists the plan,
writes the stub row and logs the paper trade first (the integrity order is
untouched), then fills only the simple embed and wakes delivery; the bot loop
runs the cooldown gates, posts the simple mirror, records the cooldown, and
re-holds the row. A new `alert-finisher` thread waits for the chart, builds the
full embed and fills the full part; the bot posts the full alert silently.
`CHART_RENDER_PROCESS=on` moves every chart render (early and end-of-scan
paths) into one persistent spawn-context worker process, so a render no longer
competes with analysis for the GIL. A render that hangs is killed from its own
start time, the pool recreated, and that chart falls back to an in-thread
render.

**What it leaves alone.** What is posted (same simple embed, same full embed,
same chart), which plans post, the posting gate, the heat reserve, cluster
suppression, `!check`, and the flag-off end-of-scan path. With both switches
off every existing early-post and end-of-scan test passes unchanged. No `alert`
table shape changes: the new keys (`full_pending`, `full_ready_at`,
`simple_done_at`, `stages`) live in the payload JSON, which validates only its
six fixed keys.

**How success is measured.** A new `alert.simple_posted` event carries
`simple_signal_to_post_s`; `alert.posted` gains per-stage timings. The rewritten
`scripts/reports/early_post_report.py` reads the v261 events files and prints,
per NY session, both clocks, the 09:30–10:00 ET split, clamped, fallback and
`level_mismatch` counts, scan duration, `SCAN_WORKERS` and the worker RSS. The
pre-registered pass rules (spec § Rollout): simple p50 ≤ 15 s and p90 ≤ 30 s;
full p50 ≤ 30 s with both switches on; zero integrity breaches; fallback posts
≤ 5 %; scan duration p50 no more than 10 % above the previous full weekday's.

## Architecture

```
consumer thread "early-post" (one, as today)          finisher thread "alert-finisher" (new, one)
  labels -> persist -> stub -> log_trade                 FullJob from a bounded queue (maxsize 64)
  -> perf stats, warning, intraday annotation            -> handle.result()  (chart_worker RenderOutcome)
  -> build_simple_alert(item)                            -> build(chart_path, chart_filename) = full alert
  -> sink.fill_simple(event_id, simple, plan)            -> sink.fill_full(event_id, alert, stages)
  -> chart_worker.submit(job) -> handle (no wait)        -> wake delivery
  -> finisher.submit(FullJob(...))

bot loop, alert_delivery.send_alert_event -- phase from the payload:
  "simple"            full_pending and no simple_done_at: cooldown gates, stale, post mirror,
                      record 'posted', emit alert.simple_posted, return REHOLD
                      (lifecycle_delivery -> repo.rehold(updates={mirror_posted, simple_done_at}))
  "full_after_simple" simple_done_at present: stale only, post full silent (mirror_landed),
                      no cooldown record; full_pending still True = fallback embed (hold expired)
  "two_phase"         no simple_done_at: today's path, unchanged

chart_worker (core/scanning): ChartJob -> submit() -> RenderHandle | InlineHandle -> RenderOutcome
  persistent spawn ProcessPoolExecutor(max_workers=1), initializer imports chart_style + chart modules,
  timeout measured from task start (previous job's completion), kill + recreate on timeout,
  in-thread fallback, 3 failures per scan -> in-thread for the rest of the scan
```

- **Repository** (`notify_queue.py`): `fill_full_payload` merges into a
  `full_pending` row whatever its lease; `rehold` clears the lease, decrements
  `attempt_count`, merges the simple phase's payload marks under the owned-row
  lock, and makes the row due now (full part landed) or at `hold_s`.
- **Outbox / sink** (`alert_outbox.py`, `early_post.py`): `fill_simple` /
  `fill_full` beside `fill_alert`; `EarlySink.fill_simple` appends a placeholder
  `(None, None, plan, simple_embed)` to `posted` and `fill_full` swaps in the
  full tuple at the same index, so `MAX_ALERTS_PER_SCAN`, cluster suppression
  and the scan summary keep counting from the first fill.
- **Telemetry** (`alerts.py`, `event_catalogue.py`, `scan_events.py`): stage
  timings travel in the payload's `stages` dict from the finisher to the full
  post's `alert.posted`; `scan.finished` gains optional `scan_workers` and
  `render_worker_rss_mb`.

## Global Constraints

- Switch defaults, verbatim: `ALERT_SIMPLE_FIRST` `off`, `ALERT_FULL_HOLD_S` `120`, `CHART_RENDER_PROCESS` `off`, `CHART_RENDER_TIMEOUT_S` `20`; all four are `.env` keys in `.env.example`, hot-reloadable, help text starting `v273.`.
- `ALERT_FULL_HOLD_S` below `2 × CHART_RENDER_TIMEOUT_S + 30` is rejected: the effective value becomes `max(120, floor)` with one warning naming the floor.
- `ALERT_SIMPLE_FIRST=on` with `ALERT_EARLY_POST=off` does nothing and logs one warning per config load.
- `ALERT_SIMPLE_FIRST` is read once per scan (when `_analyse` builds the poster); `CHART_RENDER_PROCESS` is read per render call.
- Integrity order: no alert, simple or full, posts before the plan is stored and the paper trade is logged. Labels (`_apply_alert_labels(..., early=True)`) run before `fill_simple`.
- Levels never change between posts: simple, full and fallback embeds come from the one stored plan (`plan_id` in the payload); `analysed_at` is never overwritten.
- `fill_payload` keeps its contract (unleased rows only); `fill_full_payload` never touches `lease_*` or `attempt_count`; `rehold` decrements `attempt_count` (floor 0).
- Finisher queue `maxsize=64`; finisher join timeout `ALERT_FULL_HOLD_S` seconds; render queue-wait cap `ALERT_FULL_HOLD_S` seconds.
- Chart worker: one spawn-context `ProcessPoolExecutor(max_workers=1)` (`fetch._SPAWN_CTX`, never fork), started lazily from the render path only, `MAX_FAILURES_PER_SCAN = 3`, RSS from `/proc/<pid>/status` `VmRSS` (no new dependency), the 400 MB line belongs to the next spec.
- The worker never receives `fresh_data` or `spy_df`; `df` is exactly the in-thread call's frame (same tz-aware index, same last bar).
- Switches off = byte-identical: existing tests in `tests/scanning/test_early*.py`, `test_build_alert*.py`, `test_alert_outbox.py`, `tests/commands/test_alert_delivery*.py` pass without edits.
- Every new `except Exception` under `swingbot/core/scanning/` calls `swallowed(log, "<area>.<function>", exc, ...)` with a tag unique in the ratchet, or re-raises (`tests/infra/test_swallowed_ratchet.py`).
- Every touched function ends at cyclomatic complexity < 15 (`scripts/dev/complexity_gate.py`); `_build_alert` (8 today) grows only by helper calls.
- New test files must land in an existing suite by name: scanning early-post tests are `tests/scanning/test_early*.py` or `test_build_alert*.py`; other scanning tests start `test_c*`/`test_[!abeis]*`; root config tests are `tests/test_*.py`; DB tests under `tests/db/`; delivery tests under `tests/commands/`; parity tests under `tests/charts/` (`pytest.mark.slow`).
- DB tests run against the shared `swing-db` after `/replicate-prod-db` (CI skips them); every other per-task run is `python scripts/dev/testrun.py file <test>`. No task runs the full suite.
- Production changes only through `mirror-prod` and `scripts/ops/ssh-hetzner.sh`; read-only checks need no asking.

## Parallelisation

Waves (tasks in a wave share no file and no unmet contract):

| Wave | Tasks | Notes |
|---|---|---|
| 1 | V273-1, V273-2, V273-4, V273-8 | config / repository / telemetry / chart-job seam: disjoint files |
| 2 | V273-3, V273-5, V273-9 | V273-3 needs V273-2's `fill_full_payload`; V273-5 needs V273-2's `rehold`; V273-9 needs V273-8's `ChartJob` and V273-1's config keys |
| 3 | V273-6, V273-9b, V273-12 | V273-6 needs V273-5 + V273-4; V273-9b needs V273-9; V273-12 needs V273-3 |
| 3c | V273-10, V273-11 | both need V273-9b (`shutdown`, `begin_scan`, `warm_up`, the initializer) |
| 4 | V273-7, V273-12b, V273-13 | V273-7 needs V273-6; V273-12b needs V273-12; V273-13 needs V273-10 + V273-12 |
| 4b | V273-7b, V273-13b | V273-7b needs V273-7's `_full_after_simple`; V273-13b needs V273-12b + V273-13 |
| 5 | V273-14 → V273-14b | needs V273-4 and V273-10's event fields; and the V263-24 edge below |
| 6 | V273-15 → V273-16 → V273-17 → V273-18 | strictly sequential |

Sequential edges and why:

- **`swingbot/commands/scanning/alert_delivery.py`**: V273-5 → V273-6 → V273-7 → V273-7b (same function `send_alert_event`, then its phases, then the lost-marks recovery).
- **`swingbot/core/scanning/scan_run.py`**: V273-8 → V273-10 → V273-13 (`_render_alert_chart`, then the render switch and warm-up site, then `_build_alert` / `_analyse`).
- **`swingbot/core/scanning/early_post.py`**: V273-3 → V273-12 (`EarlySink` methods, then `AlertFinisher` and `EarlyPoster` wiring).
- **`swingbot/core/scanning/chart_worker.py`**: V273-8 → V273-9 → V273-9b → V273-10 (module created, pool, set-up and scan lifecycle, render switch).
- **`swingbot/commands/scanning/alerts.py`**: only V273-4 edits it; V273-6/V273-7 consume its new helpers.
- **V263-24 ordering edge.** V263-24 (pending, v263 part 8) deletes `scripts/reports/early_post_report.py` and `tests/scanning/test_early_post_report.py` with the shadow dry run. V273-14 rewrites both files whole as an events reader that never touches the shadow file. Either order works only if the second one adapts: **preferred order is V263-24 first, then V273-14** (V273-14's full-file `Write` recreates the files). If V273-14 merges first, the controller drops the two report deletions from V263-24 before it runs (its absence grep then excludes `early_post_report`). Neither task may run in the same worktree batch as the other.
- **Release and rollout**: V273-16 needs every code task merged (V273-1..V273-15); V273-17 needs V273-16 deployed with both switches `off`; V273-18 needs V273-17's verdict recorded. V273-17 and V273-18 run on `main` after deploy (like v263 part 8), never in a worktree.

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-15-v273-simple-first-alerts_1-config-outbox.md` | V273-1..V273-4 | config keys, repository methods, outbox + sink fills, telemetry fields |
| 2 | `2026-12-15-v273-simple-first-alerts_2-delivery.md` | V273-5..V273-7b | `REHOLD` mapping, simple phase, full-after-simple phase, lost-marks recovery |
| 3 | `2026-12-15-v273-simple-first-alerts_3-chart-worker.md` | V273-8..V273-10 (incl. V273-9b) | chart-job seam, worker pool, set-up + scan lifecycle, render switch |
| 3b | `2026-12-15-v273-simple-first-alerts_3b-chart-worker-parity.md` | V273-11 | parity and process tests |
| 4 | `2026-12-15-v273-simple-first-alerts_4-scan-wiring.md` | V273-12..V273-13b | `alert-finisher` thread, `EarlyPoster` wiring, simple-first order in `_build_alert`, `_analyse` finisher start |
| 5 | `2026-12-15-v273-simple-first-alerts_5-report-rollout.md` | V273-14..V273-18 | events report, docs, release, two switch-on sessions |

## Handoff

- 2026-12-15, partner (design approved in the brainstorming session, then the spec and its panel):
  - Simple alert first, chart later, reusing the same stored plan; issue the simple alert immediately.
  - Integrity order holds: plan stored and paper trade logged before any post, simple or full.
  - Two targets: simple p50 ≤ 15 s / p90 ≤ 30 s, full p50 ≤ 30 s.
  - Render in a spawned process ("Render in a spawned process (Recommended)").
  - Rollout one switch per full NYSE session through `mirror-prod`, verdicts read after 02:00 Berlin.
- 2026-12-15, plan writer (index; author's calls, check in review):
  1. **Phase marker `simple_done_at`.** The simple phase is recognised by `full_pending` without `simple_done_at`; a row with `simple_done_at` is past its simple post (it skips the cooldown gates). A row without either key is a v263 row and takes today's path unchanged. `MIRROR_POSTED` alone cannot mark it: a v263 retry also sets it.
  2. **The simple phase's marks are written by `rehold`, atomically with the lease release** (`rehold(..., updates={MIRROR_POSTED: True, "simple_done_at": <ack time>})`), carried from the sender to `_deliver_one` in the event dict under `alert_delivery.REHOLD_UPDATES`. The spec's `rehold(event_id, token, *, now, hold_s)` gains an optional `updates=None`. Residual: a lost rehold write (lease expired after 120 s) makes the next claim HELD by its own cooldown row, so the full alert of that row is lost (the simple one was seen); logged at ERROR.
  3. **No simple channel configured**: the simple phase posts nothing, still records cooldown `posted` and returns REHOLD with only `simple_done_at` set; the full post then notifies (not silent), as today without a simple channel. No `alert.simple_posted` is emitted for it.
  4. **Simple post failed** (`_mirror` returned False with a channel): raise `RuntimeError("simple_send_failed")`, normal reschedule; no cooldown record. A retry after the full part landed takes the two-phase path and posts both.
  5. **Timeout from task start without IPC**: a job's start is `max(submit time, previous job's completion time)` (done-callback on the previous future, `time.monotonic()`); the pool has one worker and handles resolve in FIFO order. Queue wait beyond `ALERT_FULL_HOLD_S` is treated as a timeout (the row would fall back anyway).
  6. **Finisher join timeout = `ALERT_FULL_HOLD_S`** (the controller asked for a designed one). On timeout the daemon finisher is left running, an ERROR is logged via `swallowed(..., "scan.early_post.finisher_join", ...)`, and any unfilled row posts its fallback when the hold expires. The consumer's own join stays as it is.
  7. **`fallback` and `level_mismatch`** are extra (not required) `alert.posted` fields; the six spec fields (`render_queue_s`, `render_s`, `render_pickle_s`, `embed_s`, `simple_to_full_s`, `clamped`) join its required set. Worker RSS and `SCAN_WORKERS` ride on `scan.finished` as optional extras (`render_worker_rss_mb`, `scan_workers`), so no new catalogue row beyond `alert.simple_posted`.
  8. **SIGTERM**: a handler installed next to SIGHUP kills the worker, restores the default handler and re-sends SIGTERM to the bot process, so today's stop behaviour is unchanged; `bot.py` also shuts the worker down after `bot.run` returns, and the pool registers an `atexit` kill.
  9. **Sink accounting**: `fill_simple` appends `(None, None, plan, simple_embed)` to `EarlySink.posted` and `ap.posted[ticker]`; `fill_full` replaces that index with the full tuple, so `notices.has_priority` sees the full embed's ⭐ once the finisher has joined (it joins before `_analyse` returns).
  10. **Lifecycle message for a plan ended between posts** is pinned through `deliver_lifecycle_tick` with a `plan_transition` row for the same plan (V273-7); no lifecycle code changes.
  11. **Lost simple marks are recovered, never HELD (controller, 2026-12-15; V273-7b).** A shielded simple post that outlives the drain's 30 s `wait_for` records cooldown `posted` but never reaches `rehold`. `already_posted` is per `plan_id` (`cooldown.py:52-61`). On a row whose payload has the `full_pending` key, it therefore means "this row's own simple post landed". The marks are rebuilt and the row goes on to the full phase. Every other row keeps `already_posted` → HELD. V273-7 was split to V273-7b for the 20 KB cap.
  12. **`_post_alert` without `stages` calls `_emit_alert_posted` exactly as today (controller, V273-4).** `tests/commands/test_alert_delivery.py` patches the emitter with a two-argument lambda and is on the byte-identical list.
  13. **Part 3 split (writer, 2026-12-15).** V273-9 → V273-9b (`shutdown`, `begin_scan`, `warm_up`, the initializer moved there; signatures unchanged), and V273-11 → part 3b (1500-line cap). Warm-up fires on `begin_scan(warm=step_shock)`, which is the scheduled session scan only. A job broken by another job's timeout-kill renders in-thread but does not count toward the 3-failure cap. A render that raises inside the worker falls back once and keeps the pool. The SIGTERM handler uses `try/finally`, so the swallowed-error ratchet count is unchanged. V273-10 also edits `tests/scanning/test_scan_events.py:163`.
  14. **Part 4 split (writer, 2026-12-15).** V273-12 → V273-12b (`EarlyPoster` wiring moved there) and V273-13 → V273-13b (`_finisher_for`, end-to-end sink accounting), for the 20 KB cap. New `swallowed` tags: `scan.early_post.finisher_render`, `scan.early_post.finisher`, `scan.early_post.finisher_join`, `scan.run_scan.chart_job`. The switch-off `_build_alert` calls `_full_alert_builder` inline (trace order unchanged). The builder rebuilds `build_simple_alert(item)` for the tuple's 4th element. That is harmless, because `fill_full` never rewrites the stored simple embed (V273-3).
- Controller notes carried: `deliver_lifecycle_tick` counts gain a `reheld` key (V273-5); `MAX_ALERTS_PER_SCAN` / `ap.posted` / `sink.posted` accounting moves to the first fill (V273-3 + V273-13); the report never reads the shadow file (V273-14).
- 2026-12-21, controller (V273-16): the release was already made on `main` (bot 2.26.0, commits c1b3530c6 and 2d7fd1f1b, guide re-stamp 29ef8f69c); `/close-out` must not bump again. Production runs both v273 switches at their `off` default (neither is in `.env`) and `ALERT_EARLY_POST=on` (live config read `on off off 120 1` on 2026-12-21), so V273-17's precondition holds.
- 2026-12-23, **V273-17 verdict (session 2026-12-22): FAIL.** Simple p50/p90 37.1 / 41.7 s against 15 / 30 s; fallback 0 of 13; scan p50 -33.4 % vs 12-18; duplicates and `level_mismatch` 0; stored-plan/paper-trade query not run. `ALERT_SIMPLE_FIRST` is `off` in production since 2026-12-23 17:30 UTC (partner-confirmed; 0 pending-full rows). V273-18 waits for the partner's decision.
- 2026-12-23, after the FAIL: on branch `2026-12-15-v273-simple-first-alerts`, the track-record reads and the intraday check now run after the simple alert is stored, and early alerts log `early timing <TICKER>: ...` (both switch positions; `alert_timing.py`). Not merged or deployed. Next: merge, release, read one session of timing lines, then decide on the first segment and on repeating V273-17.
- 2026-12-31: merged and released as bot 2.26.3; in production since about 12:16 UTC (image `sha-b86c4fff3f60`, run 52962135454). The first deploy (52959850474) failed on `chmod 700 backups/env`, owned by uid 10001 since the v272 ownership step; fixed in `a916a41af` and `b86c4fff3`. `ALERT_SIMPLE_FIRST` stays `off`. Next: after the 2026-12-31 session, read the `early timing` log lines. At close-out record `guide: no reader-visible change` for this change.
- 2027-01-01, `early timing` read for session 2026-12-31 (production, read-only): **1 line** (the only alert after the 12:16 UTC deploy; the 09:09 UTC QCOM post predates it), so it is not a judged sample. LRCX: picked 4.0, requoted 4.5, gated 1.4, planned 2.2, logged 7.3, queued 13.3 (includes the chart render, switch off), total 32.6 s. Analysed -> logged is 19.4 s, already over rule 1's 15 s p50; with the 12-22 median ack (3.5 s) a simple-first post would be about 23 s (estimate). Seen in code, cost not measured: `log_trade` reads the whole trades table in `TradeLog._shadow_sizing`. The partner's decision on the first segment and on repeating V273-17 is open.
- 2027-01-01, partner chose **speed up first, then repeat V273-17 under the same 15 s / 30 s rules**. On branch `2026-12-15-v273-simple-first-alerts`: new `early timing` stages `quoted` and `fitted`, plus a `log_trade timing` line (sizing, shadow, write). Replica synced (full), affected tests green; merged and pushed 2027-01-01, no version bump (log lines only; `guide: no reader-visible change`). Still to do: read the 2027-01-04 session's `early timing` and `log_trade timing` lines, then cut the slow steps (`_shadow_sizing`'s full trades read is the first candidate).

## Task ledger

Paths: `CFG` = `swingbot/config.py`, `NQ` = `swingbot/core/db/repositories/notify_queue.py`, `OB` = `swingbot/core/scanning/alert_outbox.py`,
`EP` = `swingbot/core/scanning/early_post.py`, `SR` = `swingbot/core/scanning/scan_run.py`, `CW` = `swingbot/core/scanning/chart_worker.py`,
`AD` = `swingbot/commands/scanning/alert_delivery.py`, `LD` = `swingbot/commands/scanning/lifecycle_delivery.py`, `AL` = `swingbot/commands/scanning/alerts.py`,
`EC` = `swingbot/core/infra/event_catalogue.py`, `SE` = `swingbot/core/scanning/scan_events.py`, `BC` = `swingbot/bot_core.py`, `RPT` = `scripts/reports/early_post_report.py`.

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates (consumed later) |
|---|---|---|---|---|---|
| V273-1 | Config: four v273 keys, hold floor, simple-first warning | 1 | sonnet | M `CFG`, M `.env.example`, C `tests/test_config_v273_keys.py` | `config.ALERT_SIMPLE_FIRST: str` (`"off"`/`"on"`), `config.ALERT_FULL_HOLD_S: int`, `config.CHART_RENDER_PROCESS: str`, `config.CHART_RENDER_TIMEOUT_S: int`; `config.full_hold_floor() -> int`; `config.enforce_full_hold_floor() -> None`; `config.warn_simple_first_without_early() -> bool` (both called at the end of `_apply_env`) |
| V273-2 | Repository: `fill_full_payload` and `rehold` | 1 | sonnet | M `NQ`, C `tests/db/test_notify_queue_simple_first.py` | `NotifyQueueRepository.fill_full_payload(self, event_id: str, updates: dict, *, now: datetime, conn=None) -> bool` (sets payload `full_pending=False`, `full_ready_at=now.isoformat()`; False for a delivered row or one without `full_pending` True); `NotifyQueueRepository.rehold(self, event_id: str, token: str, *, now: datetime, hold_s: float, updates: dict \| None = None, conn=None) -> bool` |
| V273-3 | Outbox `fill_simple`/`fill_full` and `EarlySink` fills | 1 | sonnet | M `OB`, M `EP`, C `tests/scanning/test_early_simple_first_outbox.py` | `alert_outbox.FULL_PENDING = "full_pending"`, `alert_outbox.STAGES = "stages"`; `alert_outbox.fill_simple(event_id: str, simple_embed, *, repo=None, now=None) -> bool`; `alert_outbox.fill_full(event_id: str, alert: tuple, *, stages: dict \| None = None, repo=None, now=None) -> bool`; `EarlySink.fill_simple(self, event_id: str, simple_embed, plan) -> None`; `EarlySink.fill_full(self, event_id: str, alert: tuple, stages: dict \| None = None) -> None` |
| V273-4 | Telemetry: `alert.simple_posted`, `alert.posted` stage fields | 1 | sonnet | M `EC`, M `AL`, M `tests/infra/test_event_catalogue.py`, C `tests/commands/test_latency_events_v273.py` | `alerts.POSTED_STAGE_KEYS = ("render_queue_s", "render_s", "render_pickle_s", "embed_s", "simple_to_full_s")`; `alerts._signal_clock(plan, analysed_at: float \| None) -> tuple[float \| None, bool]`; `alerts._emit_alert_posted(plan, *, analysed_at=None, stages: dict \| None = None) -> None`; `alerts._emit_simple_posted(plan, *, analysed_at: float \| None) -> None`; `_post_alert(..., stages: dict \| None = None)`; `_deliver_alert(..., stages: dict \| None = None)` |
| V273-5 | Delivery: `REHOLD` outcome mapped to `repo.rehold` | 2 | sonnet | M `AD`, M `LD`, C `tests/commands/test_lifecycle_rehold.py` | `alert_delivery.REHOLD = "rehold"`, `alert_delivery.REHOLD_UPDATES = "rehold_updates"` (event-dict key), `alert_delivery.SIMPLE_DONE_AT = "simple_done_at"` (payload key); `lifecycle_delivery._rehold(repo, event, clock) -> str` (returns `"reheld"`); tick counts gain `reheld` |
| V273-6 | Delivery: the simple phase | 2 | sonnet | M `AD`, C `tests/commands/test_alert_delivery_simple_first.py` | `alert_delivery._phase(payload: dict) -> str` (`"simple"`, `"full_after_simple"`, `"two_phase"`); `async alert_delivery._simple_phase(bot, event: dict, plan) -> str`; `async alert_delivery._send_simple(plan, simple_embed) -> bool` |
| V273-7 | Delivery: full-after-simple phase, fallback, level mismatch | 2 | sonnet | M `AD`, C `tests/commands/test_alert_delivery_full_phase.py` | `async alert_delivery._full_after_simple(bot, event: dict, plan) -> str`; `alert_delivery._full_stages(payload: dict, *, now: float) -> dict`; `alert_delivery._level_mismatch(payload: dict) -> bool` |
| V273-7b | Delivery: a simple post whose marks were lost is recovered, never HELD | 2 | sonnet | M `AD`, M `tests/commands/test_alert_delivery_simple_first.py`, C `tests/commands/test_alert_delivery_recovery.py` | `alert_delivery._recovered_marks(payload: dict, *, now) -> dict`; `async alert_delivery._recover_simple(bot, event: dict, plan) -> str` |
| V273-8 | Chart-job seam: `ChartJob`, `run_inline`, `_chart_job` | 3 | sonnet | C `CW`, M `SR`, C `tests/scanning/test_chart_job.py` | `chart_worker.ChartJob(fn, args: tuple, kwargs: dict, ticker: str, chart_filename: str \| None)` (frozen dataclass); `chart_worker.RenderOutcome(chart_path: str \| None, chart_filename: str \| None, stages: dict)`; `chart_worker.run_inline(job: ChartJob) -> RenderOutcome`; `scan_run._chart_job(item, ap, df, h, nums, trade_id, trendline_fit) -> chart_worker.ChartJob \| None` |
| V273-9 | Chart worker pool: submit, timeout from start, kill, fallback | 3 | opus | M `CW`, C `tests/scanning/test_chart_worker.py` | `chart_worker.MAX_FAILURES_PER_SCAN = 3`; `chart_worker.InlineHandle(job)`, `chart_worker.RenderHandle` — both `.result() -> RenderOutcome`; `chart_worker.submit(job: ChartJob) -> InlineHandle \| RenderHandle`; `chart_worker.render(job: ChartJob) -> RenderOutcome`; `chart_worker.begin_scan(*, warm: bool = False) -> None`; `chart_worker.shutdown(*, kill: bool = False) -> None`; `chart_worker.enabled() -> bool` |
| V273-9b | Chart worker set-up and scan lifecycle: initializer, warm-up, cut-over, shutdown | 3 | sonnet | M `CW`, M `tests/scanning/test_chart_worker.py`, C `tests/scanning/test_chart_worker_scan.py` | `chart_worker.shutdown(*, kill=False)`, `begin_scan(*, warm=False)`, `warm_up()`, `_init_worker(ttf, font_family)`, `_font_state()` |
| V273-10 | Worker lifecycle: render switch, warm-up, SIGHUP/SIGTERM, RSS | 3 | sonnet | M `CW`, M `SR`, M `SE`, M `BC`, M `bot.py`, C `tests/scanning/test_chart_worker_lifecycle.py` | `chart_worker.warm_up() -> None`; `chart_worker.worker_rss_mb() -> float \| None`; `chart_worker.on_reload(changed: dict) -> None`; `scan_events.emit_scan_finished(scan_stats, *, extra: dict \| None = None)`; `scan.finished` extras `scan_workers`, `render_worker_rss_mb` |
| V273-11 | Chart worker parity and process tests (slow) | 3 | sonnet | C `tests/charts/test_chart_worker_parity.py` | — |
| V273-12 | `alert-finisher` thread: `FullJob`, `AlertFinisher` | 4 | opus | M `EP`, C `tests/scanning/test_early_finisher.py` | `early_post.FullJob(event_id: str, ticker: str, render, build)` (frozen dataclass; `render.result() -> RenderOutcome`, `build(chart_path, chart_filename) -> tuple`); `early_post.AlertFinisher(sink: EarlySink, *, maxsize: int = 64)` with `start()`, `submit(job: FullJob) -> None`, `stop(timeout_s: float) -> bool`, attrs `halted`, `filled` |
| V273-12b | `EarlyPoster` finisher wiring: halt hand-off and join | 4 | opus | M `EP`, M `tests/scanning/test_early_finisher.py` | `early_post.EarlyPoster(process, *, maxsize=256, finisher: AlertFinisher \| None = None)` |
| V273-13 | Simple-first order in `_build_alert` and `_analyse` | 4 | opus | M `SR`, C `tests/scanning/test_build_alert_simple_first.py` | `_AlertPass.finisher: early_post.AlertFinisher \| None = None`; `scan_run._hand_over_simple(item, ap, simple_embed, event_id: str) -> None`; `scan_run._queue_full_alert(item, ap, job, event_id: str, build) -> None`; `scan_run._full_alert_builder(item, explanation, perf_stats, warning)` returning `build(chart_path, chart_filename) -> tuple` |
| V273-13b | `_analyse` starts the finisher; sink accounting end to end | 4 | sonnet | M `SR`, M `tests/scanning/test_build_alert_simple_first.py` | private `scan_run._finisher_for(ectx)` |
| V273-14 | Events report: both clocks per NY session | 5 | sonnet | M/C `RPT` (whole file), M/C `tests/scanning/test_early_post_report.py` (whole file) | `early_post_report.load_session(events_dir: str, day: date) -> list[dict]`; `early_post_report.session_report(lines: list[dict]) -> dict`; `early_post_report.main(argv=None) -> int` |
| V273-14b | Events report: the pre-registered pass rules and the previous session | 5 | sonnet | M `RPT`, M `tests/scanning/test_early_post_report.py` | `early_post_report.verdicts(report) -> dict[str, str]`; `early_post_report.main` gains `--previous` |
| V273-15 | Docs: switch table, rollback order, lifecycle notes | 5 | haiku | M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/deploy/LIFECYCLE_NOTIFICATIONS.md` | — |
| V273-16 | Release: bump per `Bump:`, deploy with both switches off | 5 | haiku | M `VERSION.json`, M `version_history.json` | — |
| V273-17 | Rollout 1: `ALERT_SIMPLE_FIRST=on`, verdict on rules 1, 3, 4, 5 | 5 | sonnet | M spec `## Results`, M `docs/deploy/DEPLOY_HETZNER.md` | — |
| V273-18 | Rollout 2: `CHART_RENDER_PROCESS=on`, verdict on rules 2, 3, 4, 5 | 5 | sonnet | M spec `## Results`, M `docs/deploy/DEPLOY_HETZNER.md` | — |

## Context refs

```text
V273-1 | part: 1 | code: swingbot/config.py::Field, swingbot/config.py::_cast_mode, swingbot/config.py::_cast, swingbot/config.py::enforce_atr_band_coupling, swingbot/config.py::_apply_env, swingbot/config.py::reload, swingbot/config.py::+enforce_full_hold_floor, swingbot/config.py::+warn_simple_first_without_early, swingbot/config.py::+full_hold_floor, .env.example, tests/test_config_v263_keys.py, +tests/test_config_v273_keys.py | spec: Configuration; Three-phase outbox (`ALERT_SIMPLE_FIRST`); Testing | needs: -
V273-2 | part: 1 | code: swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository.fill_payload, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository.mark_payload, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository._owned, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository.reschedule, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository.claim_one, swingbot/core/db/repositories/notify_queue.py::_clear_lease, swingbot/core/db/repositories/notify_queue.py::+NotifyQueueRepository.fill_full_payload, swingbot/core/db/repositories/notify_queue.py::+NotifyQueueRepository.rehold, tests/db/test_notify_queue_alert_kind.py, tests/db/test_notify_queue_delivery.py, +tests/db/test_notify_queue_simple_first.py | spec: Three-phase outbox (`ALERT_SIMPLE_FIRST`); Testing | needs: -
V273-3 | part: 1 | code: swingbot/core/scanning/alert_outbox.py::fill_alert, swingbot/core/scanning/alert_outbox.py::stub_alert, swingbot/core/scanning/alert_outbox.py::embed_to_doc, swingbot/core/scanning/alert_outbox.py::+fill_simple, swingbot/core/scanning/alert_outbox.py::+fill_full, swingbot/core/scanning/early_post.py::EarlySink, swingbot/core/scanning/early_post.py::_as_halt, swingbot/core/scanning/early_post.py::+EarlySink.fill_simple, swingbot/core/scanning/early_post.py::+EarlySink.fill_full, tests/scanning/test_early_post.py, tests/scanning/test_alert_outbox.py, +tests/scanning/test_early_simple_first_outbox.py | spec: Three-phase outbox (`ALERT_SIMPLE_FIRST`); Error handling summary; Testing | needs: V273-2
V273-4 | part: 1 | code: swingbot/core/infra/event_catalogue.py, swingbot/commands/scanning/alerts.py::_signal_to_post_s, swingbot/commands/scanning/alerts.py::_emit_alert_posted, swingbot/commands/scanning/alerts.py::_post_alert, swingbot/commands/scanning/alerts.py::_deliver_alert, swingbot/commands/scanning/alerts.py::+_signal_clock, swingbot/commands/scanning/alerts.py::+_emit_simple_posted, tests/infra/test_event_catalogue.py, tests/commands/test_latency_events_v263.py, +tests/commands/test_latency_events_v273.py | spec: Telemetry; Testing | needs: -
V273-5 | part: 2 | code: swingbot/commands/scanning/lifecycle_delivery.py::_deliver_one, swingbot/commands/scanning/lifecycle_delivery.py::_acknowledge, swingbot/commands/scanning/lifecycle_delivery.py::_reschedule, swingbot/commands/scanning/lifecycle_delivery.py::deliver_lifecycle_tick, swingbot/commands/scanning/lifecycle_delivery.py::+_rehold, swingbot/commands/scanning/alert_delivery.py, tests/commands/test_lifecycle_delivery_integration.py, tests/commands/test_lifecycle_delivery.py, +tests/commands/test_lifecycle_rehold.py | spec: Three-phase outbox (`ALERT_SIMPLE_FIRST`); Testing | needs: V273-1, V273-2
V273-6 | part: 2 | code: swingbot/commands/scanning/alert_delivery.py::send_alert_event, swingbot/commands/scanning/alert_delivery.py::_send_once, swingbot/commands/scanning/alert_delivery.py::_forget, swingbot/commands/scanning/alert_delivery.py::_stale_reason, swingbot/commands/scanning/alert_delivery.py::+_phase, swingbot/commands/scanning/alert_delivery.py::+_simple_phase, swingbot/commands/scanning/alert_delivery.py::+_send_simple, swingbot/commands/scanning/alerts.py::_mirror, swingbot/commands/scanning/cooldown.py::record, tests/commands/test_alert_delivery.py, +tests/commands/test_alert_delivery_simple_first.py | spec: Flow (early order with an outbox sink); Three-phase outbox (`ALERT_SIMPLE_FIRST`); Error handling summary; Testing | needs: V273-3, V273-4, V273-5
V273-7 | part: 2 | code: swingbot/commands/scanning/alert_delivery.py::send_alert_event, swingbot/commands/scanning/alert_delivery.py::_deliver, swingbot/commands/scanning/alert_delivery.py::_alert_tuple, swingbot/commands/scanning/alert_delivery.py::+_full_after_simple, swingbot/commands/scanning/alert_delivery.py::+_full_stages, swingbot/commands/scanning/alert_delivery.py::+_level_mismatch, swingbot/core/scanning/lifecycle_notifications.py::send_lifecycle_notification, tests/commands/test_alert_delivery.py, tests/commands/test_lifecycle_delivery.py, +tests/commands/test_alert_delivery_full_phase.py | spec: Three-phase outbox (`ALERT_SIMPLE_FIRST`); Error handling summary; Telemetry; Testing | needs: V273-6
V273-7b | part: 2 | code: swingbot/commands/scanning/alert_delivery.py::send_alert_event, swingbot/commands/scanning/cooldown.py::already_posted, swingbot/commands/scanning/alert_delivery.py::+_recover_simple, swingbot/commands/scanning/alert_delivery.py::+_recovered_marks, tests/commands/test_alert_delivery_retry.py, +tests/commands/test_alert_delivery_recovery.py | spec: Three-phase outbox (`ALERT_SIMPLE_FIRST`); Error handling summary | needs: V273-7
V273-8 | part: 3 | code: swingbot/core/scanning/scan_run.py::_render_alert_chart, swingbot/core/scanning/scan_run.py::+_chart_job, +swingbot/core/scanning/chart_worker.py, swingbot/core/charts/trade_chart.py::generate_trade_chart, swingbot/core/charts/decision_chart.py::render_decision_chart, swingbot/core/scanning/analyze.py::build_decision_context, tests/scanning/test_build_alert.py, +tests/scanning/test_chart_job.py | spec: Chart render process (`CHART_RENDER_PROCESS`); Testing | needs: -
V273-9 | part: 3 | code: swingbot/core/scanning/chart_worker.py, swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/scanning/fetch.py::_counted_call, swingbot/core/charts/chart_style.py, tests/scanning/test_cold_fetch_pool.py, +tests/scanning/test_chart_worker.py | spec: Chart render process (`CHART_RENDER_PROCESS`); Error handling summary; Testing | needs: V273-1, V273-8
V273-9b | part: 3 | code: swingbot/core/scanning/chart_worker.py, swingbot/core/charts/chart_style.py, tests/scanning/test_chart_worker.py, +tests/scanning/test_chart_worker_scan.py | spec: Chart render process (`CHART_RENDER_PROCESS`); Error handling summary; Testing | needs: V273-9
V273-10 | part: 3 | code: swingbot/core/scanning/chart_worker.py, swingbot/core/scanning/scan_run.py::_render_alert_chart, swingbot/core/scanning/scan_run.py::run_scan, swingbot/core/scanning/scan_events.py::emit_scan_finished, swingbot/bot_core.py::on_config_reload, swingbot/bot_core.py::install_reload_signal_handler, bot.py, +tests/scanning/test_chart_worker_lifecycle.py | spec: Chart render process (`CHART_RENDER_PROCESS`); Telemetry; Error handling summary | needs: V273-9b
V273-11 | part: 3b | code: swingbot/core/scanning/chart_worker.py, tests/charts/test_decision_chart.py, tests/charts/conftest.py, +tests/charts/test_chart_worker_parity.py | spec: Chart render process (`CHART_RENDER_PROCESS`); Testing | needs: V273-9b
V273-12 | part: 4 | code: swingbot/core/scanning/early_post.py::EarlyPoster, swingbot/core/scanning/early_post.py::EarlySink, swingbot/core/scanning/early_post.py::+AlertFinisher, swingbot/core/scanning/early_post.py::+FullJob, tests/scanning/test_early_post.py, +tests/scanning/test_early_finisher.py | spec: Full-alert finisher; Error handling summary; Testing | needs: V273-1, V273-3, V273-9
V273-12b | part: 4 | code: swingbot/core/scanning/early_post.py::EarlyPoster, swingbot/core/scanning/early_post.py::AlertFinisher, tests/scanning/test_early_finisher.py | spec: Full-alert finisher | needs: V273-12
V273-13 | part: 4 | code: swingbot/core/scanning/scan_run.py::_AlertPass, swingbot/core/scanning/scan_run.py::_build_alert, swingbot/core/scanning/scan_run.py::_hand_over, swingbot/core/scanning/scan_run.py::_record_paper_trade, swingbot/core/scanning/scan_run.py::_intraday_annotation, swingbot/core/scanning/scan_run.py::_analyse, swingbot/core/scanning/scan_run.py::_early_ctx, swingbot/core/scanning/scan_run.py::+_hand_over_simple, swingbot/core/scanning/scan_run.py::+_queue_full_alert, swingbot/core/scanning/scan_run.py::+_full_alert_builder, tests/scanning/test_build_alert.py, tests/scanning/test_build_alert_checks.py, +tests/scanning/test_build_alert_simple_first.py | spec: Flow (early order with an outbox sink); Full-alert finisher; Testing | needs: V273-8, V273-10, V273-12
V273-13b | part: 4 | code: swingbot/core/scanning/scan_run.py::_analyse, swingbot/core/scanning/scan_run.py::_early_ctx, tests/scanning/test_build_alert_simple_first.py | spec: Full-alert finisher; Flow (early order with an outbox sink) | needs: V273-12b, V273-13
V273-14 | part: 5 | code: scripts/reports/early_post_report.py, tests/scanning/test_early_post_report.py, scripts/ops/events_report.py, swingbot/core/infra/events.py::file_name, swingbot/core/infra/events.py::ny_date | spec: Telemetry; Rollout | needs: V273-4, V273-10
V273-14b | part: 5 | code: scripts/reports/early_post_report.py | spec: Rollout; Telemetry | needs: V273-14
V273-15 | part: 5 | code: docs/deploy/DEPLOY_HETZNER.md, docs/deploy/LIFECYCLE_NOTIFICATIONS.md | spec: Rollout; Rollback; Configuration | needs: V273-13, V273-14
V273-16 | part: 5 | code: VERSION.json | spec: Rollout | needs: V273-15
V273-17 | part: 5 | code: scripts/reports/early_post_report.py, docs/deploy/DEPLOY_HETZNER.md | spec: Rollout; Goals | needs: V273-16
V273-18 | part: 5 | code: scripts/reports/early_post_report.py, docs/deploy/DEPLOY_HETZNER.md | spec: Rollout; Goals | needs: V273-17
```
