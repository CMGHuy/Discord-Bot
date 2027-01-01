# v281 — Production headroom: stop the wasted CPU and give memory back before v276

**Version:** ui 1.63.0 · bot 2.26.0
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, senior-engineer

## Why

v276 adds a Kafka broker and a JVM to the production VM (2 vCPU, 3814 MB RAM,
no swap). It expects 650-700 MB of real use and its capacity gate requires at
least 300 MB `MemAvailable` left with those services running. Today the VM
cannot promise that, and a good part of its CPU does work nobody needs.

The partner chose (2026-12-22) to remove the CPU waste and trim memory first,
each cause fixed where it is, with no change to any alert or exit.

## Measured on production (2026-12-22, read-only)

| Reading | Value |
|---|---|
| Regular-session CPU busy, 16/17/18/21 Dec (`sar`, mean) | 46 / 58 / 44 / 45 % of 2 vCPU; worst 10-minute windows 61-91 % |
| Bot at its `cpus: 1.0` cap | throttled in 96,907 of 208,703 active periods (46 %) |
| Bot network in, 12.7 h | 38 GB, almost all from Postgres |
| One monitor tick with no scan running | about 15 s near one core, about 60 MB read, 9 open plans |
| `plans` / `trades` | 1,546 rows, 4.9 MB of JSON / 1,842 rows, 9.2 MB as text |
| Session scan p50, 16-21 Dec | 76-151 s: crawl 20-27 s, analysis 44-101 s |
| Each spot metal in the crawl | 7-9 s, one spawned interpreter each |
| `analytics.cancel_precision`, 21 Dec | 227 builds, 220 distinct fingerprints, 2,932 s: 61 % of logged build time |
| `MemAvailable` | about 1.75 GB after a restart, 1.1 GB some 14 h later, flat at 850-960 MB over 19-20 Dec; low 602 MB on 21 Dec |
| Main processes (PSS) | admin 665 MB, bot 604 MB, refresher 487 MB; a spawned fetch worker 133 MB while it lives |

The shares attributed to each cause below are inferred from these readings and
the code. No fix has been timed: the local database probed had no `plans`
table. § Acceptance therefore judges the result on production.

## Causes

1. **Whole-table plan reads.** `PlanStore.get(id)` and `open_plans()`
   (`swingbot/core/planning/plan_store.py`) go through `_all()`, which loads
   and parses every plan ever made. `PlanManager.poll` does it once in
   `resend_notices`, once in `open_plans`, then once **per open plan**. The
   cost grows with every closed plan.
2. **Whole-table trade reads for open-only questions.**
   `TradeLog.open_trade_for_ticker` and the `get_stats()["open"]` callers read
   all trades; `account._sum_realized_pnl` reads all of them for one sum. In
   scan analysis `_live_track_record` reads them all **once per scenario**, and
   `scan_run._try_reversal` once per reversal candidate. A one-minute sample
   on 22 Dec (all containers) counted 44 full reads of `plans`, 24 of `trades`.
3. **One interpreter per spot metal.** `fetch._crawl_spot` calls
   `_run_bounded` once per symbol, and each call spawns a fresh process that
   imports pandas and yfinance.
4. **`cancel_precision` rebuilds once per scan.** Its `bars` input hashes file
   mtimes (`fingerprints._file_identity`). EBAY, HIMS, MSTR and QCOM each have
   a daily bar the RTH guard holds, so `daily_delta._apply_delta` keeps seeing
   a "newer" bar, calls `write_daily`, and rewrites identical content every
   scan. The mtime moves, the signature moves, and the view is rebuilt.
5. **Memory that is not handed back.** Resident size climbs for hours after a
   restart and then levels off, which fits freed heap kept by glibc rather
   than a leak. **This is a hypothesis**; § Memory measures it first.

## Design

### Plan reads (`plan_store.py`, `repositories/plans.py`)

- `get()` / `get_record()` without a connection read one row through
  `plans_repo().get(plan_id)`. `open_plans()` reads through a status filter
  (`plans_status_idx`).
- **Inside an admin read scope nothing changes:** when `read_memo.active()`,
  both keep using the memoised `_all()`, so a request still loads the table
  once and still sees one consistent picture.
- **No cache in the bot.** `poll` re-reads each plan just before stepping it
  because the admin closes plans from another process. That re-read stays; it
  becomes one indexed row.
- **Order is pinned.** Today's order is whatever Postgres returns with no
  `ORDER BY`. The new read orders by `created_at` ascending, then `plan_id`.
  Same-day builder plans share a date-only `created_at`, so ties fall to the
  id: this is a new fixed rule, not a copy of the old order.
  `PlanManager._ordered` still puts stop-bearing plans first. The existing
  `plans_repo().open_plans()` sorts newest first and is not reused as is.
- `resend_notices` reads a new `PlanStore.owed_notices()`: only plans whose
  `pending_notice` is set or whose `pending_time_notices` is not empty,
  whatever their status, in the same pinned order. Production had 0 such
  plans of 1,546. The SQL test only excludes the empty forms (key absent, JSON
  `null`, `{}`, `[]`, `""`); today's Python truthiness check still decides, so
  a doubtful row is read, never dropped. No index serves it: Postgres still
  reads each `doc`, so that cost stays and grows slowly. The plan records
  `EXPLAIN ANALYZE` on the replica; above 50 ms it comes back as a question
  about a partial index (a migration).
- `strategy_pass.already_emitted` asks for one ticker's plans and keeps its
  exact Python predicate.
- `rollback_smoke.ReadOnlyPlanStore` gains every new read, with a test that
  its read surface matches `PlanStore`.
- The change adds no branch to `PlanManager.poll` (already complexity 17).

Reports and one-a-day jobs that need every plan keep `all()` / `records()`.

### Trade reads (`performance.py`, `account.py`)

- `open_trade_for_ticker` filters `_open_trades(ticker)` with the same
  `origin` rule.
- A new `TradeLog.open_count()` returns exactly `get_stats()["open"]`,
  computed by the same leg expansion and main-ledger rule over open trades
  only. The callers that read only `["open"]` move to it.
- `_sum_realized_pnl` reads only the fields it needs, and loads the full row
  only for a settled trade with legs and no `realized_pnl_amount`. The result
  is equal to the cent: the sum stays in Python with today's `float()` and
  skip-on-error loop. With a caller's `conn` every read, the legs fallback
  included, uses it; inside an admin read scope it keeps the memoised rows.
- `_live_track_record` reads only settled trades of the asked confidence
  level, then applies the same main-ledger rule with `expand=False`. It is a
  narrower read, not a cache, so a trade closed mid-scan still counts at once.
- `_try_reversal` reads one ticker's trades.

The equity sample (`equity_recorder`, every 5 minutes in the regular session)
keeps its full read: it needs the whole book. It is excluded from the
"between scans" CPU bar and reported beside it.

### Spot metals share one worker (`fetch.py`)

`_crawl_spot` sends all spot symbols to **one** `_run_bounded` worker, which
returns `{ticker: (frame, reason)}`. Each symbol's exception is caught in the
worker, counted through `swallowed`, and returned as its reason; that symbol
counts as answered. The miss reason is read right after each symbol's fetch.
No spot symbols means no worker. The spawn context, timeout and kill behaviour
of `_run_bounded` are untouched, and yfinance stays out of the bot process.

If the worker **crashes**, each symbol runs once through today's per-symbol
path. If it **times out**, there is no fallback: both metals are skipped for
that scan. `_run_bounded` returns `None` for both, so `_crawl_spot` tells them
apart by elapsed time against the timeout. Skipping both is the accepted cost of sharing, and it lowers the worst case
from 360 s to 180 s. The stop request is checked before the worker and before
each fallback. The live-price worker for spot stays separate: merging it would
make the spot quote older by the time analysis uses it.

### No rewrite when nothing changed (`daily_delta.py`)

For the Alpaca bases, `write_daily` compares the merged frame with the file's
frame under the lease. Equal content means no CSV write; the sidecar is
written only when its own content differs, so a real `anchor_checked` change
is still recorded. Equal means same index and columns, and values within a
relative 1e-9 with NaN equal to NaN (`rth_guard`'s rule), because an unrounded
float does not always survive a CSV round trip. The comparison lives in a
named helper so `write_daily` stays under complexity 15.

**The yfinance-basis file is always written**: `data_refresh.is_stale` and the
admin's freshness label read its mtime.

`cancel_precision` then rebuilds only for a real close, cancel, settings
change or new bar. A minimum gap between builds was considered and dropped:
inside the gap the admin would miss the stored row and compute the view itself
(about 13 s, in the largest process). If the build-time bar is missed, that
question comes back with the numbers.

### Memory

1. **Measure.** A helper `swingbot/core/infra/heap_trim.py` calls glibc's
   `malloc_trim(0)` and logs RSS before, RSS after and the duration. It is a
   no-op where the symbol is missing (Windows, musl) and never raises.
2. **Where it runs.** The bot: one shared place all `run_scan` call sites pass
   through, via `asyncio.to_thread`. The refresher: inside the
   `SnapshotWorker` thread after `run_batch`, not after `submit`. The admin: a
   daemon thread every 10 minutes, started once in the gunicorn worker the way
   `snapshot_listener.install` is, never under testing.
   Knob `HEAP_TRIM` (`on`/`off`, default `on`), declared in `config.FIELDS`
   and `.env.example`. Owner: the partner. It is removed at v276's close-out,
   or earlier with the calls if step 3 fails.
3. **Decide from the log after 24 h of uptime.** If trimming returns under
   50 MB in a process, the hypothesis is wrong for that process: remove the
   call there and report what was found.
4. **Fallback, only if the memory bar is missed:** a VM cron restarts `admin`
   and `refresher` once a day at 09:30 UTC, between the overnight session's
   end and the busiest hours. **Never the bot**, which watches open stops.
   It needs the partner's yes first, and ships through `mirror-prod` with an
   install script and a removal step in `docs/deploy/DEPLOY_HETZNER.md`,
   because an image rollback does not remove a cron.

The v276 swap file stays in v276.

## Error handling

- A failed plan read raises as it does today. It never falls back to an empty
  list: "no open plans" would silently stop stop-loss checks.
- An unknown plan id returns `None`, as now.
- An unreadable existing CSV is treated as different, so it is written.
- Trim failures are counted through `swallowed` and logged once per process.

## Testing

- **Parity:** old and new reads give the same plans on a fixture book with
  every status, a missing plan, notices owed on open and terminal plans, and
  an empty table; every empty form of the two notice fields. `open_count()` equals `get_stats()["open"]` with scaled-out,
  weak-ledger and outlook trades. The realised sum matches, including the
  rederived-legs case, and the track record matches at every level. Plans are
  compared as sets and per-plan events; the new order has its own test.
- **Load budget:** one `poll` with 9 open plans performs no unfiltered
  `list_all` on `plans`. **Every** replaced read has its own counting
  assertion, so reverting any one of them fails a test.
- **Fakes:** the four test plan stores that only implement `all()` gain the
  new read. A dedup test runs through the real store.
- **Freshness:** a plan closed by another connection between `open_plans()`
  and its step is not stepped and not resurrected.
- **Same decisions:** the existing plan-manager, monitor and scan suites pass
  unedited except where a test patches a replaced read. LONG and SHORT
  replay fixtures give identical events per plan.
- **Spot:** one worker call for two metals, asserted by the new worker's name;
  one raising symbol leaves the other's frame; a crash falls back per symbol
  (in its own test); a timeout does not; an empty list spawns nothing; a stop
  request ends it.
- **No-change write:** a held bar scanned twice leaves mtime and signature
  unmoved, with unrounded floats too; a genuinely new bar still writes; an
  anchor check still lands; the yfinance file is still written.
- **Trim:** missing symbol, raising call and `HEAP_TRIM=off` are all no-ops.

Database tests need the local container: CI skips them
(`/replicate-prod-db` first).

## Rollout

Deploy in two pushes so an effect can be traced: plan and trade reads first,
then spot, no-change write and trim. Every part is code-only with no
migration, so rollback is `scripts/ops/rollback_code.sh`. Pushes wait until
after the US close.

## Acceptance

Read-only, over one full regular session (14:30-21:00 UTC) with at least 24 h
of uptime for the memory row:

| Bar | Before | Pass |
|---|---|---|
| Bot CPU between scans | 0.19 of a core over 55 s; about 0.25 in the traced tick | ≤ 0.05 of a core |
| Crawl p50 | 20-27 s | ≤ 14 s |
| `cancel_precision` build time per day, refresher log | 2,932 s | ≤ 600 s |
| Minimum `MemAvailable` | 602-890 MB | ≥ 1.0 GB |
| Alerts and exits | — | same decisions in the parity tests; no new monitor check errors |

**1.0 GB is a marginal pass for v276**: minus 650-700 MB it leaves 324-374 MB
against the required 300 MB, less than one more fetch worker (133 MB) needs.
At 1.15 GB or more the margin is comfortable; between the two the partner is
told so. Scan p95 is recorded as v276's pass A baseline, and analysis p50 is
recorded without a bar because the track-record saving is not measured yet. A missed CPU bar goes to the
partner with the numbers; a missed memory bar triggers the fallback question.
v276's own gate is unchanged and still decides whether it goes to shadow.

## Out of scope

- **The four held tickers' stale history.** Their daily history has been held
  since at least 2026-12-15 and the 2026-12-22 scan skipped them as stale.
  Deciding when a held bar may be accepted is a data-trust question with its
  own fix. This spec only stops the pointless rewrites.
- **A dormant dedup bug.** `already_emitted` compares a full timestamp with a
  date, so from the code it never matches a stored strategy plan. Production
  has 0 such plans (checked 2026-12-22), so nothing was duplicated. It needs
  fixing before strategy plans are stored, in its own change.
- The analysis algorithm (44-101 s p50). Re-measure once the monitor stops competing
  for the same capped core.
- A resident fetch process (about 130 MB, which v276 needs), an in-memory plan
  cache in the bot, a larger VM.

## Panel review

Reviewed at `982858c2b`; no BLOCKING findings.

- staff-engineer: the 30-minute gap moves the build into the admin -- applied: gap dropped.
- staff-engineer: the gap must cover both scheduling paths -- applied: gap dropped.
- staff-engineer: explicit Refresh path unnamed -- applied: gap dropped, today's path stands.
- staff-engineer: `owed_notices` has no index -- applied: cost stated, measured, 50 ms limit.
- staff-engineer: empty notice forms undefined -- applied: listed; Python check still decides.
- staff-engineer: `ReadOnlyPlanStore` lacks the new reads -- applied.
- staff-engineer: spot worst case 540 s -- applied: no fallback after a timeout.
- staff-engineer: exact float equality fails after a CSV round trip -- applied: relative 1e-9.
- staff-engineer: `HEAP_TRIM` undeclared, no owner or end -- applied.
- staff-engineer: fallback cron survives a rollback -- applied: install and removal steps.
- staff-engineer: 1.0 GB leaves almost no margin -- applied: called marginal, 1.15 GB named.
- quant-engineer: yfinance file mtime drives staleness -- applied: Alpaca bases only.
- quant-engineer: `already_emitted` never matches -- applied: recorded out of scope, production checked.
- quant-engineer: `_sum_realized_pnl` memo and `conn` rules unstated -- applied.
- quant-engineer: identical order cannot be asserted -- applied: sets and per-plan events.
- senior-engineer: the track record reads every trade per scenario -- applied: narrowed read.
- senior-engineer: equity sample and reversal reads unnamed -- applied: reversal narrowed, sample kept and reported.
- senior-engineer: only `poll` has a load assertion -- applied: one per replaced read.
- senior-engineer: fake stores would hide a missing read -- applied.
- senior-engineer: an empty spot list would spawn a worker -- applied.
- senior-engineer: the async-frames fake could hide the new worker -- applied.
- senior-engineer: refresher trim must run in the worker thread -- applied.
- senior-engineer: admin trim start point unnamed -- applied.
- senior-engineer: several `run_scan` call sites -- applied: one shared place.
- senior-engineer: complexity of `write_daily` and `poll` -- applied.

## Results

### `owed_notices` on the replica

Measured 2026-12-31 on the local replica (development machine, not the VM), `EXPLAIN (ANALYZE, BUFFERS)`:
1606 plans, 5030 kB of JSON text, 0 rows returned.

| Reading | Value |
|---|---|
| Execution, first run | 92.6 ms |
| Execution, slowest of four warm runs | 137.7 ms (limit 50 ms) |
| Buffers, last run | 7048 hit, 0 read |
| Decision | partner accepted release 1 without an index; re-time after the v259 backtest ends; index is a follow-up |

The replica's last sync verdict was `MISMATCH` (it holds extra local rows, so the timing errs high).
A backtest was running on the machine, so this was measured under load. Warm runs 2 to 5 took
75.0, 93.5, 137.7 and 86.6 ms.

### Release 1: plan and trade reads

Bot 2.26.4, deployed 2026-12-31 after 23:00 UTC. Full regular sessions, `scripts/perf/headroom_report.py`.
The "before" CPU figure is the 2026-12-22 measurement (no live sample was taken on 31 December).

| Reading | Before (2026-12-31) | After (2027-01-04) |
|---|---|---|
| Bot CPU between scans, mean cores (windows) | 0.19-0.25 (2026-12-22) | pending |
| Same, windows with an equity sample | not sampled | pending |
| Scans | 78 | pending |
| Scan p50 / p95 | 42.9 s / 69.5 s | pending |
| Crawl p50 | 18.97 s | pending |
| Analysis p50 | 13.15 s | pending |
| `cancel_precision`, session only: builds / seconds | 82 / 1089 | pending |
| Lowest `MemAvailable` | 1047 MB | pending |
| Kinds of monitor warning not seen before | none that day | pending |
