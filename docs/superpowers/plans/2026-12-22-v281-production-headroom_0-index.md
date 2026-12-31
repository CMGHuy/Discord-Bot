# v281 — Production headroom (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-22-v281-production-headroom-design.md](../specs/2026-12-22-v281-production-headroom-design.md)
**Brief:** `.superpowers/briefs/2026-12-22-v281-production-headroom.md` (gathered at `3d8b6efe1`, bot 2.26.1)

## Goal

v276 will add a Kafka broker and a JVM to the production VM (2 vCPU, 3814 MB RAM, no swap). It needs
650-700 MB, and its own gate asks for 300 MB still free with those services running. The VM cannot promise
that today: `MemAvailable` fell to 602 MB on 21 December. The bot also hits its one-core cap in 46 % of its
active periods, and part of that work helps nobody. Each monitor tick reads the whole `plans` table once per
open plan, each analysed scenario reads the whole `trades` table, and each spot metal starts its own Python
interpreter. One admin view is rebuilt after nearly every scan because a bar file was rewritten with the same
content.

Once this ships, the bot asks the database only for the rows a question needs: one plan by id, the open
plans, one ticker's trades, the settled trades of one confidence level. The two spot metals share one worker
process. A daily-bar write that changes nothing leaves the file alone, so `cancel_precision` rebuilds only
when its inputs really move. The bot, the refresher and the admin hand freed memory back to the system after
their heavy work, behind a switch (`HEAP_TRIM`), and the log shows how much each one returned.

Each cause is fixed where it is. There is no new cache in the bot, because the admin closes plans from another
process and the monitor must see that before it steps a plan. Narrow reads keep today's Python rules and only
fetch fewer rows, and parity tests compare them with the old reads. The memory part starts as a measurement:
where trimming returns under 50 MB in a process, its call is removed again.

No alert, exit, size or level may change. The plan does not touch the analysis algorithm, the database schema,
the live-price worker, the rule for accepting a held bar, or v276's own capacity gate.

It worked if one full regular session on production shows: bot CPU between scans at most 0.05 of a core
(0.19-0.25 before), crawl p50 at most 14 s (20-27 s before), `cancel_precision` builds at most 600 s a day
(2,932 s before), and minimum `MemAvailable` at least 1.0 GB (602-890 MB before) after 24 h of uptime, with
no new monitor check errors.

## Architecture

- **Database reads:** new narrow queries in `PlanRepository` and `TradeRepository`; `PlanStore` and `TradeLog`
  use them outside an admin read scope and filter the memoised rows inside one (`read_memo.active()`). The
  callers then change one line each. Status, ledger, origin and truthiness rules stay in Python.
- **Spot:** `fetch._crawl_spot` makes one `_run_bounded` call with a new module-level worker
  `_spot_batch_worker`; today's `_spot_daily_worker` stays as the per-symbol path inside it and as the fallback
  after a crash.
- **Bar writes:** `daily_delta.write_daily` hands its write to a helper that compares with the file first,
  for the Alpaca bases only.
- **Memory:** `swingbot/core/infra/heap_trim.py` (glibc `malloc_trim(0)` through `ctypes`), started in the background at the end
  of `scan_run.run_scan`, in `SnapshotWorker._loop` after `run_batch`, and from an admin daemon thread.
- **Reading the result:** `scripts/perf/headroom_report.py`, read-only, piped into the containers over SSH.

## Global Constraints

- **Same decisions.** No alert, exit, stop, size, level or notice text changes. Existing plan-manager, monitor
  and scan suites pass unedited, except where a test patches or fakes a replaced read.
- **A failed plan read raises.** It never becomes an empty list: "no open plans" would stop stop-loss checks.
- **`read_memo`:** inside a scope, every new read filters the memoised rows (`_all()`, `_trade_rows`); outside,
  it runs the narrow query. A partial set is never stored under `PLANS`, `TRADES` or `TRADE_ROWS`. A call with
  a `conn` never uses the memo.
- **No plan or trade cache in the bot.** `poll` keeps re-reading each plan just before its step.
- **Plan order:** `created_at` ascending, then `plan_id`, for `open_plans()` and `owed_notices()`
  outside a read scope. Inside one they filter the memoised rows and keep the memo's order, as today.
- **SQL narrows, Python decides.** A row in doubt is read, never dropped.
- **Two trade shapes:** `TradeLog` rows go through `_json_record` (`id`, `horizon_key`); `account` uses raw
  normalised rows (`trade_id`, `horizon`). Never mix them.
- **Complexity:** `PlanManager.poll` (17), `TradeLog.get_stats` (21) and `scan_run._sync_run_scan` (25) gain no
  branch; every other touched function stays under 15 (`python scripts/dev/complexity_gate.py`).
- **Untouched:** `_SPAWN_CTX`, `_run_bounded` and its kill path, the live-price spot worker, the yfinance-basis
  file (always written: `data_refresh.is_stale` and `admin/freshness._daily_stale` read its mtime).
- **Equal bars:** same index, same columns, every value within `abs(new - old) <= 1e-9 * (1 + abs(old))`, NaN
  equal to NaN (`rth_guard.REWRITE_RTOL`).
- **`HEAP_TRIM`:** `on`/`off`, default `on`, in `config.FIELDS` and `.env.example`. Owner: the partner. Removed
  at v276's close-out, or earlier where a call returns under 50 MB. It never raises and never starts under
  `testing`.
- **`swallowed()`:** every new `except Exception` goes through it with a new unique literal tag.
- **No migration.** If `owed_notices` takes over 50 ms on the replica, stop and ask the partner about an index.
- **Nothing billed; no new dependency.**
- **Production:** every push, `.env` change and cron needs the partner's go-ahead in that session; tasks list the
  commands and never run them unattended. Read-only checks through `scripts/ops/ssh-hetzner.sh` are allowed.
  Pushes wait until after the US close (21:00 UTC in winter).
- **Tests:** per task, only `python scripts/dev/testrun.py file <test>`. No full suite; CI runs it. CI skips
  database tests, so run them locally after one `/replicate-prod-db` per session.
- **Commits:** author and committer `caominhgiahuy@gmail.com`; several scoped commits; each message is a
  single subject line, with no body and no attribution trailer.

## Parallelisation

At most two implementers at once. **Database tests share one database per checkout**, and each test truncates
the tables it used, so two database runs at the same time in one worktree break each other. Give the second
implementer its own worktree (its database name differs) or run the two test commands one after the other.
The last column is read from the fixtures, not from a run: a task whose test does open a store counts as "yes".

| Wave | Tasks | Why this order | Tests need the database |
|---|---|---|---|
| A1 | V281-1, V281-9 | disjoint files | 1 yes · 9 no: safe together |
| A2 | V281-2, V281-9b | 2 uses V281-1's queries; 9b edits V281-9's two files | 2 yes · 9b no: safe together |
| A3 | V281-3, V281-4 | both use V281-2; disjoint files | 3 yes · 4 yes: one at a time |
| A4 | V281-5 → V281-5b | 5 uses V281-1's tuple `order_by`, 5b uses 5's queries; may also run beside V281-3 or V281-4 (disjoint files) | yes |
| A5 | V281-6, V281-8 | both use V281-5b; disjoint files | 6 yes · 8 yes: one at a time |
| A6 | V281-7 | `scan_run.py` after V281-6 | yes |
| A7 | V281-10 | measures V281-1's query on the replica | yes |
| A8 | V281-11 | release 1: everything in phase 1 merged | no |
| B1 | V281-12, V281-13 | disjoint files | 12 no · 13 no: safe together |
| B2 | V281-14 | independent of 12 and 13; may join B1 | no |
| B3 | V281-15, V281-16 | both use V281-14; disjoint files | 15 no · 16 no: safe together |
| B4 | V281-17 | documents the finished code | no |
| B5 | V281-18 → V281-19 → V281-20 | release 2, then the 24 h reading, then the fallback only if it is needed | no |

Phase 2 may be **built** while release 1 is being measured, on its own branch. It is **not merged or pushed**
until V281-11 has recorded its session: the two pushes exist so that an effect can be traced.

Sequential edges by shared file: `tests/infra/test_read_memo_stores.py` (2 → 8), `scan_run.py` (6 → 7 → 15),
`DEPLOY_HETZNER.md` (17 → 20), `VERSION.json` and the spec's Results (10 → 11 → 18 → 19).

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-22-v281-production-headroom_1-plan-reads.md` | V281-1..V281-4 | plan queries, `PlanStore`, the monitor's reads, strategy dedup |
| 2 | `2026-12-22-v281-production-headroom_2-trade-reads.md` | V281-5..V281-8 | trade queries, `open_count`, track record and reversal, realised sum |
| 3 | `2026-12-22-v281-production-headroom_3-release-1.md` | V281-9..V281-11 | the report script, replica timing, release 1 and its reading |
| 4 | `2026-12-22-v281-production-headroom_4-spot-and-bars.md` | V281-12..V281-13 | one spot worker, no rewrite when nothing changed |
| 5 | `2026-12-22-v281-production-headroom_5-memory.md` | V281-14..V281-16 | `HEAP_TRIM`, the helper, its three call sites |
| 6 | `2026-12-22-v281-production-headroom_6-release-2.md` | V281-17..V281-20 | docs, release 2, acceptance, trim decision, conditional cron |

**Phase 1 = parts 1-3 = push 1. Phase 2 = parts 4-6 = push 2.** Each phase merges to `main` as one unit and
works without the other. Phase 2 needs no code from phase 1 except `headroom_report.py`.

## Handoff

Controller decisions (2026-12-23), fixed for part writers and implementers:

1. **Bot 2.26.1 merged after the spec.** Its guard fix lets a held bar through when Yahoo agrees. A bar that
   **stays** held still makes `_apply_delta` rewrite identical content every scan, so the no-change write
   (V281-13) stays in scope. Whether EBAY, HIMS, MSTR or QCOM are still held is **not verified**: do not state
   it anywhere. Fixtures use invented held bars.
2. **`run_short_universe_scan` does not pass through `run_scan`** and shares no place with it, so it gets no
   trim of its own. The next `run_scan` returns whatever it left. V281-15 says so in the code comment.
3. **`_reversal_candidate` (`scan_run.py:1833`) also calls `open_trade_for_ticker`:** V281-7 covers it in the
   parity and counting tests.
4. **Two pushes, as in the spec;** production steps are listed for the partner's go-ahead.

Author's calls (plan-writer, index phase), for the controller to check:

5. **Each push takes its own `bot patch`,** so the deploy marker and the readings name a version. The header
   still states the level; numbers come from `VERSION.json` at release time.
6. **`Repository.list_all(order_by=...)` also accepts a tuple** (one expression keeps working), because the
   pinned plan order has two keys.
7. **The bot's trim never delays an alert (controller, 2026-12-23, replaces the author's awaited trim).**
   `run_scan` starts it as a background task once the scan's result is ready and returns at once; the task
   holds a module-level reference until it ends, and a trim still running makes the next one skip. Its `ms`
   is logged and V281-19 reports the p95. The spec's only removal rule stays "under 50 MB returned".
8. **`get_stats` callers that need more than `["open"]` stay as they are:** `scanning/commands.handle_status`,
   `commands/trades.py:476,495`, `page_bodies.py`, and the per-alert `get_stats(conf.level)` in `scan_run.py`,
   `short_run.py` and `outlook_run.py` (once per posted alert, whole stats block shown).
9. **`_live_track_record`:** today a trade without `confidence_level` raises `KeyError`; the narrowed read
   skips it. No other difference is allowed.
10. **`has_legs` and the full-row load (V281-5, V281-8):** a row flagged by the narrow read is loaded in full by
    id and judged again from that full row, so a trade settled between the two reads is still counted once.
11. **V281-20 is conditional.** If the memory bar is met, mark it `SKIPPED: memory bar met` in the ledger and
    close out. If it is missed, it still needs the partner's yes before anything is installed.
12. **Branches in flight touch the same files:** v272 (`scan_run.py`, `loops.py`, `config.py`, `app.py`,
    `.env.example`, `DEPLOY_HETZNER.md`) and v276 (`loops.py`, `config.py`, `.env.example`). Edits here are
    small and local on purpose. Re-check line numbers with `git grep` when a task starts.
13. **Choose a full NYSE day for every reading.** 24 December 2026 closes early and 25 December is a holiday.
14. **`git log --oneline origin/main..main` before each push:** other sessions commit to `main`, and a push
    carries their commits too. Show the list to the partner with the go-ahead question.
15. **Release 1 deployed (2026-12-31, bot 2.26.4).** Phase 1 is on `main`, pushed, containers healthy. Open: V281-11
    Steps 7-10. Start the CPU sampler at 14:30 UTC on 2027-01-04 (V281-11 Step 1, `--cpu-file
    /tmp/headroom_v281_release1.jsonl`), read the rest after 21:00 UTC, fill the spec's table. Phase 2 (V281-12..17,
    built and reviewed, not merged) is on `2026-12-22-v281-production-headroom-phase2`. Deferred: an index for
    `owing_notices` (137.7 ms on the loaded replica; re-time after v259); final-review minors 3-5 (a failed scan
    drops later CPU windows; pass a new `--cpu-file` per reading; settled statuses defined three times).
    v280 starts after V281-16 is on `main`.

## Task ledger

| Id | Title | Part | Model | Files | Creates (contract for later tasks) |
|---|---|---|---|---|---|
| V281-1 | Ordered and filtered plan queries | 1 | sonnet | `swingbot/core/db/repositories/base.py`, `swingbot/core/db/repositories/plans.py`, `tests/db/test_plans_repository.py` | `Repository.list_all(order_by=<expr or tuple of exprs>)`; `PlanRepository.open_ordered(*, conn=None) -> list[dict]`; `PlanRepository.owing_notices(*, conn=None) -> list[dict]` (excludes only absent, `null`, `{}`, `[]`, `""`); `PlanRepository.for_ticker(ticker: str, *, conn=None) -> list[dict]` (exact match). All three order by `created_at` asc, `plan_id` asc. Existing `open_plans` and `by_ticker` unchanged |
| V281-2 | `PlanStore` reads only the rows it needs | 1 | opus | `swingbot/core/planning/plan_store.py`, `swingbot/core/infra/rollback_smoke.py`, new `tests/planning/test_plan_store_narrow_reads.py`, `tests/infra/test_read_memo_stores.py`, `tests/planning/test_plan_store_records.py` (`FakePlansRepo` gains `get`), `tests/db/test_rollback_smoke.py` | `PlanStore.get_record(plan_id)` without `conn` = one row through `plans_repo().get`, normalised; `PlanStore.open_plans() -> list[TradePlanV2]`; `PlanStore.owed_notices() -> list[TradePlanV2]`; `PlanStore.for_ticker(ticker: str) -> list[TradePlanV2]`; the same two new methods on `ReadOnlyPlanStore`. Test double `_Repo` in `test_read_memo_stores.py` gains `get(key, **kwargs)` |
| V281-3 | The monitor's notice read, load budget and freshness | 1 | sonnet | `swingbot/core/planning/plan_manager.py`, new `tests/planning/test_poll_load_budget.py`, `tests/planning/test_poll_demand.py` | `PlanManager.resend_notices` reads `store.owed_notices()`; a counting test: one `poll` with 9 open plans, 0 unfiltered `list_all` on `plans`; LONG and SHORT events per plan equal under old and new reads; a plan closed on another connection is neither stepped nor resurrected |
| V281-4 | Strategy dedup asks for one ticker | 1 | sonnet | `swingbot/core/scanning/strategy_pass.py`, new `tests/scanning/test_strategy_pass_dedup_store.py`, `tests/scanning/test_strategy_pass_frame.py`, `tests/scanning/test_strategy_pass_emit.py`, `tests/scanning/test_gate_rejection_hooks.py`, `tests/scanning/test_intraday_strategy_pass.py`, `tests/scanning/test_compression_earnings_gate.py`, `tests/backtesting/test_compression_reachability.py` | `already_emitted(store, ticker, strategy, horizon_key, bar_date) -> bool` over `store.for_ticker(ticker)`, predicate unchanged (the dormant date mismatch stays, spec § Out of scope) |
| V281-5 | Narrow trade queries | 2 | opus | `swingbot/core/db/repositories/trades.py`, new `tests/db/test_trades_narrow_reads.py` | `TradeRepository.rows_for_ticker(ticker: str, *, conn=None) -> list[dict]` (exact, any status); `TradeRepository.settled_rows(confidence_level: int, *, conn=None) -> list[dict]` (status `win`/`loss`/`closed`); `TradeRepository.realized_rows(*, conn=None) -> list[dict]` with keys `trade_id`, `status`, `realized_pnl_amount`, `has_legs: bool`; `SETTLED_STATUSES` |
| V281-5b | `TradeLog` reads only the trades it is asked for | 2 | opus | `swingbot/core/tracking/performance.py`, new `tests/tracking/test_trade_log_narrow_reads.py` | `TradeLog.open_count() -> int`; `TradeLog.ticker_trades(ticker: str) -> list[dict]`; `TradeLog.settled_trades(confidence_level: int) -> list[dict]`; `TradeLog.open_trade_for_ticker(ticker, origin=None)` over `_open_trades(ticker)` |
| V281-6 | Open-count callers move to `open_count()` | 2 | sonnet | `swingbot/core/scanning/scan_run.py`, `swingbot/core/scanning/short_run.py`, `swingbot/commands/scanning/loops.py`, `swingbot/commands/scanning/presence.py`, `swingbot/commands/trades.py`, new `tests/commands/test_open_count_callers.py`, `tests/commands/test_presence_off_loop.py`, `tests/commands/parity_cases/trades.py`, `tests/scanning/test_build_alert.py`, `tests/scanning/test_short_funnel.py`, `tests/scanning/test_short_lane_scan.py` | the eight `get_stats()["open"]` sites call `open_count()`; the two `asyncio.to_thread` sites keep reading off the event loop |
| V281-7 | Track record and reversal read narrowly | 2 | opus | `swingbot/core/scanning/analyze.py`, `swingbot/core/scanning/scan_run.py`, new `tests/scanning/test_track_record_read.py`, new `tests/scanning/test_reversal_reads.py` | `_live_track_record(base_level)` = `get_stats(base_level, trades=trade_log.settled_trades(base_level), expand=False)`; `_try_reversal` passes `ap.trade_log.ticker_trades(result.ticker)`; counting and parity tests for both, plus `_already_open` and `_reversal_candidate` |
| V281-8 | The realised sum reads only its fields | 2 | sonnet | `swingbot/core/planning/account.py`, `tests/planning/test_sum_realized_pnl_db.py`, `tests/infra/test_read_memo_stores.py` | `_sum_realized_pnl(*, conn=None) -> float` over `realized_rows`; the full row by `trades_repo().get(trade_id, conn=conn)` only for a settled trade with legs and no amount; memoised rows inside a read scope |
| V281-9 | `headroom_report.py`: one read-only report for every bar | 3 | sonnet | new `scripts/perf/headroom_report.py`, new `tests/scripts/test_headroom_report.py` | CLI `--since ISO --until ISO` (crawl p50, analysis p50, scan p50 and p95 from scan telemetry; `cancel_precision` builds and summed ms from the refresher log; per-process heap-trim n, median MB returned, p95 ms). Prints one JSON object, with `deploys` and `log_starts` to judge the range. Parses V281-14's log line: `heap trim process=<name> before_mb=<f> after_mb=<f> returned_mb=<f> ms=<d>` |
| V281-9b | `headroom_report.py`: the bot's CPU between scans | 3 | sonnet | `scripts/perf/headroom_report.py`, `tests/scripts/test_headroom_report.py` | `--cpu-minutes N` and `--cpu-file PATH` (55 s windows of cgroup `cpu.stat`, each kept on file as it ends; windows that overlap a scan dropped, windows with a 5-minute equity sample reported apart). Acceptance figure: `cpu.between_scans.cores_mean`. One new `--cpu-file` per reading |
| V281-10 | `owed_notices` timed on the replica | 3 | sonnet | `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md` | the `EXPLAIN (ANALYZE, BUFFERS)` numbers in the spec's Results; over 50 ms = stop and ask the partner |
| V281-11 | Release 1: plan and trade reads | 3 | sonnet | `VERSION.json`, `swingbot/admin/version_history.json`, `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md`, `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md` | baseline reading, `bot patch`, push 1 after the partner's go-ahead, CI watch, one full session read back: CPU between scans, scan p50 and p95, monitor check errors |
| V281-12 | Spot metals share one worker | 4 | sonnet | `swingbot/core/scanning/fetch.py`, `tests/scanning/test_crawl_spot.py`, `tests/scanning/test_frames_async.py` | `fetch._spot_batch_worker(tickers: tuple[str, ...], period: str) -> dict[str, tuple]` (`{ticker: (frame or None, reason)}`); per-symbol fallback only after a crash, never after a timeout |
| V281-13 | No bar rewrite when nothing changed | 4 | sonnet | `swingbot/core/marketdata/daily_delta.py`, new `tests/marketdata/test_daily_delta_no_change.py` | `daily_delta._same_bars(existing, merged) -> bool`; `daily_delta._persist(ticker, basis, existing, merged) -> None` (always writes for `BASIS_YF`); the sidecar is written only when it differs from the stored one |
| V281-14 | `HEAP_TRIM` and the trim helper | 5 | sonnet | `swingbot/config.py`, `.env.example`, new `swingbot/core/infra/heap_trim.py`, `tests/conftest.py` (pins the switch off), new `tests/test_config_v281_keys.py`, new `tests/infra/test_heap_trim.py` | `config.HEAP_TRIM: str`; `heap_trim.trim(process: str) -> float or None` (MB returned; None when off, unsupported or failed; never raises); log line at INFO exactly as in V281-9's row; process names `bot`, `refresher`, `admin` |
| V281-15 | The bot and the refresher trim after their heavy work | 5 | sonnet | `swingbot/core/scanning/scan_run.py`, `swingbot/refresher/snapshot_job.py`, new `tests/scanning/test_run_scan_trim.py`, `tests/admin_snapshots/test_snapshot_worker.py` | `run_scan` starts `asyncio.to_thread(heap_trim.trim, "bot")` as a referenced background task and returns without awaiting it (Handoff 7); a test proves `run_scan` returns while the trim is still blocked; `SnapshotWorker._loop` calls `heap_trim.trim("refresher")` after `run_batch`, in the worker thread |
| V281-16 | The admin trims every ten minutes | 5 | sonnet | new `swingbot/admin/heap_trim_job.py`, `swingbot/admin/app.py`, new `tests/admin/test_heap_trim_job.py` | `heap_trim_job.install(app) -> None`, `ensure_started() -> None`, `stop() -> None`, `INTERVAL_S = 600`; one daemon thread per process, started on the first non-testing request |
| V281-17 | Docs: the switch, the reads, the traps | 6 | haiku | `docs/deploy/DEPLOY_HETZNER.md`, `docs/claude/known-traps.md`, `docs/claude/architecture.md`, `AGENTS.md` | `### v281 production headroom` section in `DEPLOY_HETZNER.md` (switch, log line, off command, removal at v276's close-out) |
| V281-18 | Release 2: spot, bar writes, trim | 6 | sonnet | `VERSION.json`, `swingbot/admin/version_history.json`, `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md`, `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md` | `bot patch`, push 2 after the partner's go-ahead, CI watch, first-hour check |
| V281-19 | Acceptance reading and the trim decision | 6 | sonnet | `docs/superpowers/specs/2026-12-22-v281-production-headroom-design.md`, `docs/superpowers/plans/2026-12-22-v281-production-headroom_0-index.md`; only where a call fails its rule: `swingbot/core/scanning/scan_run.py`, `swingbot/refresher/snapshot_job.py`, `swingbot/admin/app.py`, `swingbot/admin/heap_trim_job.py`, their trim tests, `docs/deploy/DEPLOY_HETZNER.md`, `VERSION.json` and `swingbot/admin/version_history.json` | every acceptance row with a verdict; scan p95 as v276's pass A baseline; the keep or remove decision per process; the 1.0-1.15 GB margin told to the partner |
| V281-20 | Conditional: daily restart of admin and refresher | 6 | sonnet | new `scripts/ops/install_v281_restart_cron.sh`, new `tests/scripts/test_install_v281_restart_cron.py`, `docs/deploy/DEPLOY_HETZNER.md` | only after a missed memory bar **and** the partner's yes: cron at 09:30 UTC restarting `admin` and `refresher`, never `bot`; `--remove` undoes it; ships through `mirror-prod` |

## Context refs

```text
V281-1 | part: 1 | code: swingbot/core/db/repositories/base.py::Repository.list_all, swingbot/core/db/repositories/plans.py::PlanRepository, swingbot/core/planning/plan_store.py::_OPEN_STATUSES, tests/db/test_plans_repository.py, tests/db/test_plans_repository.py::+test_open_ordered_is_oldest_first_then_plan_id, tests/db/test_plans_repository.py::+test_owing_notices_drops_only_the_empty_forms | spec: Plan reads (`plan_store.py`, `repositories/plans.py`); Testing | needs: -
V281-2 | part: 1 | code: swingbot/core/planning/plan_store.py::PlanStore, swingbot/core/planning/plan_store.py::_normalised, swingbot/core/infra/rollback_smoke.py::ReadOnlyPlanStore, swingbot/core/infra/read_memo.py::active, swingbot/core/infra/read_memo.py::mapping, +tests/planning/test_plan_store_narrow_reads.py, tests/planning/test_plan_store_db_reads.py, tests/infra/test_read_memo_stores.py, tests/db/test_rollback_smoke.py::test_read_only_store_absorbs_every_write, tests/db/test_rollback_smoke.py::+test_read_surface_matches_plan_store | spec: Plan reads (`plan_store.py`, `repositories/plans.py`); Error handling; Testing | needs: V281-1
V281-3 | part: 1 | code: swingbot/core/planning/plan_manager.py::PlanManager.resend_notices, swingbot/core/planning/plan_manager.py::PlanManager._resend_time_notices, swingbot/core/planning/plan_manager.py::PlanManager._resend_pending, swingbot/core/planning/plan_manager.py::PlanManager.poll, swingbot/core/planning/plan_manager.py::PlanManager._ordered, +tests/planning/test_poll_load_budget.py, tests/planning/test_poll_demand.py::_Store | spec: Plan reads (`plan_store.py`, `repositories/plans.py`); Testing | needs: V281-2
V281-4 | part: 1 | code: swingbot/core/scanning/strategy_pass.py::already_emitted, +tests/scanning/test_strategy_pass_dedup_store.py, tests/scanning/test_strategy_pass_frame.py, tests/scanning/test_strategy_pass_emit.py, tests/scanning/test_gate_rejection_hooks.py::_Store, tests/scanning/test_intraday_strategy_pass.py, tests/backtesting/test_compression_reachability.py | spec: Plan reads (`plan_store.py`, `repositories/plans.py`); Testing; Out of scope | needs: V281-2
V281-5 | part: 2 | code: swingbot/core/db/repositories/trades.py::TradeRepository, +tests/db/test_trades_narrow_reads.py | spec: Trade reads (`performance.py`, `account.py`); Testing | needs: V281-1
V281-5b | part: 2 | code: swingbot/core/tracking/performance.py::_json_record, swingbot/core/tracking/performance.py::_load_open_trade_records, swingbot/core/tracking/performance.py::TradeLog._open_trades, swingbot/core/tracking/performance.py::TradeLog.get_stats, swingbot/core/tracking/performance.py::TradeLog.open_trade_for_ticker, swingbot/core/tracking/performance.py::expand_trade_legs, swingbot/core/tracking/ledger.py::is_main, +tests/tracking/test_trade_log_narrow_reads.py, tests/tracking/test_one_trade_per_ticker.py, tests/tracking/test_origin.py | spec: Trade reads (`performance.py`, `account.py`); Testing | needs: V281-5
V281-6 | part: 2 | code: swingbot/core/scanning/scan_run.py::_open_count_warning, swingbot/core/scanning/short_run.py::_open_positions_warning, swingbot/commands/scanning/loops.py::_post_quiet_tick, swingbot/commands/scanning/loops.py::heartbeat, swingbot/commands/scanning/loops.py::_post_bot_online, swingbot/commands/scanning/presence.py::_presence_text, swingbot/commands/scanning/presence.py::_check_session_transition, swingbot/commands/trades.py::handle_summary, +tests/commands/test_open_count_callers.py, tests/commands/test_presence_off_loop.py, tests/commands/parity_cases/trades.py, tests/scanning/test_build_alert.py, tests/scanning/test_short_funnel.py, tests/scanning/test_short_lane_scan.py | spec: Trade reads (`performance.py`, `account.py`); Testing | needs: V281-5b
V281-7 | part: 2 | code: swingbot/core/scanning/analyze.py::_live_track_record, swingbot/core/scanning/scan_run.py::_try_reversal, swingbot/core/scanning/scan_run.py::_already_open, swingbot/core/scanning/scan_run.py::_reversal_candidate, swingbot/core/market/reversal.py::reversals_for_ticker, +tests/scanning/test_track_record_read.py, +tests/scanning/test_reversal_reads.py, tests/scanning/test_reversal_placeholder.py | spec: Trade reads (`performance.py`, `account.py`); Testing | needs: V281-5b, V281-6
V281-8 | part: 2 | code: swingbot/core/planning/account.py::_trade_rows, swingbot/core/planning/account.py::_sum_realized_pnl, swingbot/core/planning/account.py::_with_conn, swingbot/core/tracking/performance.py::settle_legs, tests/planning/test_sum_realized_pnl_db.py, tests/planning/test_sum_realized_pnl_db.py::+test_narrow_sum_equals_the_full_read_sum, tests/planning/test_account_legs.py, tests/infra/test_read_memo_stores.py | spec: Trade reads (`performance.py`, `account.py`); Testing | needs: V281-2, V281-5b
V281-9 | part: 3 | code: +scripts/perf/headroom_report.py, +tests/scripts/test_headroom_report.py, scripts/perf/analysis_phase_report.py, tests/scripts/test_analysis_phase_report.py, swingbot/refresher/snapshot_job.py::_log_prebuilt, swingbot/commands/scanning/equity_recorder.py::record_sample | spec: Measured on production (2026-12-22, read-only); Acceptance; Memory | needs: -
V281-9b | part: 3 | code: scripts/perf/headroom_report.py, tests/scripts/test_headroom_report.py, swingbot/commands/scanning/equity_recorder.py::record_sample | spec: Measured on production (2026-12-22, read-only); Acceptance | needs: V281-9
V281-10 | part: 3 | code: swingbot/core/db/repositories/plans.py::PlanRepository | spec: Plan reads (`plan_store.py`, `repositories/plans.py`); Results | needs: V281-1
V281-11 | part: 3 | code: VERSION.json, scripts/dev/build_version_matrix.py, scripts/perf/headroom_report.py | spec: Rollout; Acceptance; Results | needs: V281-2, V281-3, V281-4, V281-5b, V281-6, V281-7, V281-8, V281-9, V281-9b, V281-10
V281-12 | part: 4 | code: swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/scanning/fetch.py::_counted_call, swingbot/core/scanning/fetch.py::_spot_daily_worker, swingbot/core/scanning/fetch.py::_log_spot_outcome, swingbot/core/scanning/fetch.py::_crawl_spot, tests/scanning/test_crawl_spot.py, tests/scanning/test_frames_async.py | spec: Spot metals share one worker (`fetch.py`); Testing | needs: -
V281-13 | part: 4 | code: swingbot/core/marketdata/daily_delta.py::write_daily, swingbot/core/marketdata/daily_delta.py::_next_meta, swingbot/core/marketdata/daily_delta.py::_apply_delta, swingbot/core/marketdata/daily_delta.py::_write_meta, swingbot/core/marketdata/daily_delta.py::read_daily, swingbot/core/marketdata/rth_guard.py::REWRITE_RTOL, swingbot/core/analytics/fingerprints.py::bars_signature, +tests/marketdata/test_daily_delta_no_change.py, tests/marketdata/test_daily_delta_guard.py, tests/marketdata/test_daily_delta.py | spec: No rewrite when nothing changed (`daily_delta.py`); Error handling; Testing | needs: -
V281-14 | part: 5 | code: swingbot/config.py::Field, swingbot/config.py::_MODE_VALUES, swingbot/config.py::_MODE_FALLBACK, swingbot/config.py::_cast_mode, .env.example, +swingbot/core/infra/heap_trim.py, swingbot/core/infra/swallowed.py::swallowed, tests/conftest.py::_pin_dotenv_settings, +tests/test_config_v281_keys.py, tests/test_config_v271_keys.py, +tests/infra/test_heap_trim.py | spec: Memory; Error handling; Testing | needs: V281-9
V281-15 | part: 5 | code: swingbot/core/scanning/scan_run.py::run_scan, swingbot/core/scanning/scan_run.py::_run_scan_in_context, swingbot/core/scanning/short_run.py::run_short_universe_scan, swingbot/refresher/snapshot_job.py::SnapshotWorker._loop, +tests/scanning/test_run_scan_trim.py, tests/scanning/test_run_scan_scan_id.py, tests/admin_snapshots/test_snapshot_worker.py | spec: Memory; Testing | needs: V281-7, V281-14
V281-16 | part: 5 | code: +swingbot/admin/heap_trim_job.py, swingbot/admin/app.py, swingbot/admin/events/snapshot_listener.py, +tests/admin/test_heap_trim_job.py, tests/admin/test_snapshot_listener.py | spec: Memory; Testing | needs: V281-14
V281-17 | part: 6 | code: docs/deploy/DEPLOY_HETZNER.md, docs/claude/known-traps.md, docs/claude/architecture.md, AGENTS.md | spec: Memory; Rollout | needs: V281-2, V281-5, V281-12, V281-13, V281-14, V281-15, V281-16
V281-18 | part: 6 | code: VERSION.json, scripts/dev/build_version_matrix.py, scripts/perf/headroom_report.py, scripts/ops/rollback_code.sh | spec: Rollout; Acceptance; Results | needs: V281-11, V281-12, V281-13, V281-15, V281-16, V281-17
V281-19 | part: 6 | code: scripts/perf/headroom_report.py, swingbot/core/scanning/scan_run.py::run_scan, swingbot/refresher/snapshot_job.py::SnapshotWorker._loop, swingbot/admin/app.py | spec: Memory; Acceptance; Results | needs: V281-9, V281-9b, V281-18
V281-20 | part: 6 | code: +scripts/ops/install_v281_restart_cron.sh, +tests/scripts/test_install_v281_restart_cron.py, scripts/ops/install_pitr_crons.sh, docs/deploy/DEPLOY_HETZNER.md | spec: Memory; Rollout | needs: V281-19
```
