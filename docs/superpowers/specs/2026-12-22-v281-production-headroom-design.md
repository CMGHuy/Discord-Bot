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
   all trades; `account._sum_realized_pnl` reads all of them for one sum.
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
  `PlanManager._ordered` still puts stop-bearing plans first. The existing
  `plans_repo().open_plans()` sorts newest first and is not reused as is.
- `resend_notices` reads a new `PlanStore.owed_notices()`: only plans whose
  `pending_notice` is set or whose `pending_time_notices` is not empty,
  whatever their status, in the same pinned order. The Python checks after it
  are unchanged. Production had 0 such plans of 1,546.
- `strategy_pass.already_emitted` asks for one ticker's plans, not all.

Reports and one-a-day jobs that need every plan keep `all()` / `records()`.

### Trade reads (`performance.py`, `account.py`)

- `open_trade_for_ticker` filters `_open_trades(ticker)` with the same
  `origin` rule.
- A new `TradeLog.open_count()` returns exactly `get_stats()["open"]`,
  computed by the same leg expansion and main-ledger rule over open trades
  only. The callers that read only `["open"]` move to it.
- `_sum_realized_pnl` reads only the fields it needs, and loads the full row
  only for a settled trade with legs and no `realized_pnl_amount`. The result
  is equal to the cent. The path with a caller's `conn` keeps its transaction.

### Spot metals share one worker (`fetch.py`)

`_crawl_spot` sends all spot symbols to **one** `_run_bounded` worker, which
returns `{ticker: (frame, reason)}` and isolates each symbol's exception. The
spawn context, timeout and kill behaviour of `_run_bounded` are untouched, and
yfinance stays out of the bot process.

If the shared worker times out or fails, each symbol without an answer runs
once through today's per-symbol path, so one bad metal cannot take the other
down. The stop request is checked before the shared worker and before each
fallback. The live-price worker for spot stays separate: merging it would make
the spot quote older by the time analysis uses it.

### No rewrite when nothing changed (`daily_delta.py`)

`write_daily` compares the merged frame with the file's frame under the lease.
Equal content means no CSV write; the sidecar is written only when its own
content differs, so a real `anchor_checked` change is still recorded. The
comparison covers index, columns and values, with NaN equal to NaN.

`cancel_precision` also gets a **minimum gap of 30 minutes** between builds,
so closes and cancels in a busy session do not rebuild it each time. A skipped
build stays due and runs at the first tick after the gap. The page already
shows when the figure was generated. An explicit Refresh ignores the gap. No
other view gets one.

### Memory

1. **Measure.** A helper `swingbot/core/infra/heap_trim.py` calls glibc's
   `malloc_trim(0)` and logs RSS before, RSS after and the duration. It is a
   no-op where the symbol is missing (Windows, musl) and never raises.
2. **Where it runs.** The bot after each scan, off the event loop; the
   refresher after each snapshot batch; the admin from a daemon thread every
   10 minutes. Knob `HEAP_TRIM` (`on`/`off`, default `on`), hot-reloaded.
3. **Decide from the log after 24 h of uptime.** If trimming returns under
   50 MB in a process, the hypothesis is wrong for that process: remove the
   call there and report what was found.
4. **Fallback, only if the memory bar is missed:** a VM cron restarts `admin`
   and `refresher` once a day at 09:30 UTC, between the overnight session's
   end and the busiest hours. **Never the bot**, which watches open stops.
   It is installed through `mirror-prod` and needs the partner's yes first.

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
  an empty table. `open_count()` equals `get_stats()["open"]` with scaled-out,
  weak-ledger and outlook trades. The realised sum matches, including the
  rederived-legs case.
- **Load budget:** one `poll` with 9 open plans performs no unfiltered
  `list_all` on `plans`, pinned by a counting repository.
- **Freshness:** a plan closed by another connection between `open_plans()`
  and its step is not stepped and not resurrected.
- **Same decisions:** the existing plan-manager, monitor and scan suites pass
  unedited except where a test patches a replaced read. LONG and SHORT
  replay fixtures give identical events in identical order.
- **Spot:** one worker call for two metals; one raising symbol leaves the
  other's frame; a timeout falls back per symbol; a stop request ends it.
- **No-change write:** a held bar scanned twice leaves mtime and signature
  unmoved; a genuinely new bar still writes; an anchor check still lands.
- **Gap:** a second change inside 30 minutes waits, then builds; Refresh
  ignores it.
- **Trim:** missing symbol, raising call and `HEAP_TRIM=off` are all no-ops.

Database tests need the local container: CI skips them
(`/replicate-prod-db` first).

## Rollout

Deploy in two pushes so an effect can be traced: plan and trade reads first,
then spot, no-change write, gap and trim. Every part is code-only with no
migration, so rollback is redeploying the previous image. Pushes wait until
after the US close.

## Acceptance

Read-only, over one full regular session (14:30-21:00 UTC) with at least 24 h
of uptime for the memory row:

| Bar | Before | Pass |
|---|---|---|
| Bot CPU between scans | 0.19 of a core over 55 s; about 0.25 in the traced tick | ≤ 0.05 of a core |
| Crawl p50 | 20-27 s | ≤ 14 s |
| `cancel_precision` build time per day | 2,932 s | ≤ 600 s |
| Minimum `MemAvailable` | 602-890 MB | ≥ 1.0 GB |
| Alerts and exits | — | same decisions in the parity tests; no new monitor check errors |

Scan p95 is recorded as v276's pass A baseline. A missed CPU bar goes to the
partner with the numbers; a missed memory bar triggers the fallback question.
v276's own gate is unchanged and still decides whether it goes to shadow.

## Out of scope

- **The four held tickers' stale history.** Their daily history has been held
  since at least 2026-12-15 and the 2026-12-22 scan skipped them as stale.
  Deciding when a held bar may be accepted is a data-trust question with its
  own fix. This spec only stops the pointless rewrites.
- Scan analysis (44-101 s p50). Re-measure once the monitor stops competing
  for the same capped core.
- A resident fetch process (about 130 MB, which v276 needs), an in-memory plan
  cache in the bot, a larger VM.

## Results

Filled at close-out.
