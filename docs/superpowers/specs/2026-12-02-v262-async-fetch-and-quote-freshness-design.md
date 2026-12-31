# v262 — Async fetch path and quote freshness (scale the non-analysis phases to ~150 tickers)

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot minor · ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, veteran-trader

## Why

Program 2026-12-02 (opened by v260), spec 3 of 6, and v245's sub-project B.
The partner's goal (2026-12-02): grow the watchlist from 92 to **~150
tickers** with scans that fit the 5-minute interval, on the current VM
(2 vCPU / 3.8 GB, bot `cpus: 1.0`), and **data that is always up to
date**.

Production, 2026-11-26..12-02 (last 300 scans, 92 tickers, from
`data/scan_telemetry.jsonl`):

| Phase | p50 | p90 |
|---|---|---|
| scan duration | 356 s | 423 s |
| analysis | 257 s | 305 s |
| crawl | 46 s | 51 s |
| enrichment | 27 s | 32 s |
| live_prices | 17 s | 25 s |

Analysis is v245's track (exact cache, switch-on pending its soak). The
other three phases total ~90 s at 92 tickers and scale roughly linearly:
~145 s at 150 tickers before any analysis runs. Crawl costs 46 s although
every one of the 92 frames was served from cache (`data_sources:
{"cache": 92}`), because every bounded fetch spawns a fresh Python
interpreter (`fetch._run_bounded`, `ProcessPoolExecutor(max_workers=1,
mp_context=spawn)`), which imports pandas before doing any work.

Freshness: a live price can fall back to the daily close with no visible
age, and until v260 the source telemetry counted cache hits as `none`.

**Edge: none (integrity).** More tickers inside the interval is expected to
mean more qualifying setups seen per day, but this adds no strategy or filter
and nothing here changes how a setup is judged (reclassified from `volume`,
partner, 2026-12-02).

## Goals

1. At 150 tickers, **crawl + live_prices + enrichment ≤ 60 s p50**,
   measured from production `phases_s`.
2. Peak Alpaca request use **≤ 50 % of the free plan's 200 requests/min**,
   and `budget.failed_open` = 0, measured from v261's events.
3. Every posted alert knows its entry quote's age; a stale quote gets one
   targeted refetch; one still stale after that is labelled.
4. Frames and prices byte-identical to today's path (shadow soak).

## Design

### Async Alpaca client

- `swingbot/core/marketdata/providers/alpaca_async.py`: an
  `httpx.AsyncClient` (HTTP/2, keep-alive, connect timeout 3 s, read
  timeout 10 s) against Alpaca's multi-symbol data endpoints
  (`/v2/stocks/bars`, `/v2/stocks/snapshots`), with pagination
  (`next_page_token`), `symbols_per_request`, the SIP feed for bars and the
  configured live feed for snapshots exactly as `alpaca_provider.py` uses
  them today.
- Bars go through the existing `_frames_from_raw`
  (`alpaca_provider.py:40`), which already takes raw dicts (the sync path
  calls with `raw_data=True`). Snapshots are different: the sync path gets
  alpaca-py model objects and `_price_verdict` / `_detail`
  (`alpaca_provider.py:161, 189`) read their attributes. The async client
  parses snapshot JSON into those same alpaca-py snapshot models (the
  pinned alpaca-py's own model classes), then calls the existing verdict
  code unchanged, so there is one verdict path, not two.
- Batched bars: `/v2/stocks/bars` paginates by total bars across symbols,
  so a symbol can be split across pages; the client concatenates per
  symbol across all pages before framing. The `end` clamp
  (`now - SIP_DELAY`, `alpaca_provider.py:140-156`) is computed once per
  batch and applied to every symbol in it, as the sync path does per call.
- New image dependency: `httpx[http2]` (pins `httpx` and `h2`) in
  `requirements.txt`; the one image shared by `bot`, `admin` and
  `refresher` is rebuilt by the normal `/deploy`.
- The async client writes only the live `market_data/` cache through the
  existing store functions; it never reads or writes `data/backtest_cache/`
  (`known-traps.md`, two caches).
- Auth errors raise the existing `AlpacaAuthError`; empty answers and
  timeouts map onto the existing `AlpacaMiss` paths, so the router's
  fallback logic is unchanged.

### Market-data loop

- `swingbot/core/marketdata/md_loop.py`: one daemon thread per process
  running its own asyncio loop, started lazily. **Never the Discord loop.**
- `md_loop.run(coro, deadline_s) -> result | None`: submits via
  `run_coroutine_threadsafe` and waits with a hard deadline; on expiry the
  future is cancelled and `None` returned, matching `_run_bounded`'s
  contract so callers change minimally.
- Up to 4 requests in flight (`MARKETDATA_ASYNC_CONCURRENCY`, default 4).
  Every request takes a token from the shared Postgres budget
  (`shared/budget.py`) before it is sent, so the limit stays global across
  bot, admin and refresher. **`budget.take` is a blocking Postgres call**
  (`budget.py:58-71`), so it never runs on the loop thread: it runs via
  `loop.run_in_executor` on a small dedicated executor (2 threads), and a
  take that does not return within the side pool's timeout counts as a
  denial for that request. The budget is enforced only when
  `MARKETDATA_LAYER=on` (`budget.py:11, 59-60`); switching to `shadow` or
  `on` refuses (logs ERROR, stays `off`) unless the layer is `on`, so
  Goal 2 measures a real limit.
- **Hang safety.** Per-request timeouts plus the batch deadline replace
  the process kill. A blocking DNS lookup can still occupy a resolver
  thread, but the deadline returns on time; such cases emit
  `provider.call outcome=timeout` (v261) and a counter, so a leak shows.
- **Stuck-loop watchdog.** A loop can be alive but stuck (a blocking call
  on its thread), which "thread died" never catches. The loop runs a 1 s
  heartbeat coroutine; `md_loop.run` checks the heartbeat's age first, and
  if it is older than 10 s treats the loop as dead: logs ERROR, starts a
  fresh loop thread (the stuck one is abandoned as a daemon) and counts a
  restart. Two restarts inside one scan fall back to the sync path for the
  rest of that scan while it exists.
- Config: `MARKETDATA_ASYNC` (choices `off|shadow|on`),
  `MARKETDATA_ASYNC_CONCURRENCY` (1-8), `QUOTE_STALE_SESSION_S` and
  `QUOTE_STALE_EXTENDED_S` get `Field` entries with bounds and choice
  lists in `swingbot/config.py` (pattern at `config.py:868`). The
  concurrency semaphore is rebuilt on the next `md_loop.run` after a SIGHUP
  changes the value; requests already in flight finish under the old one.

### Who still spawns processes

`_run_bounded` (`scanning/fetch.py:185`) has other callers whose spawned
child runs the router, Alpaca included: the live-price loop
(`commands/scanning/loops.py:613`) and the stop monitor
(`planning/plan_manager.py:2033, 2061`). This spec moves **the scan's
crawl, live-price and enrichment phases** to `md_loop`. The live-price loop
and the stop monitor stay on `_run_bounded` here; v263 moves both (it
builds on `md_loop`). Until then "spawned workers run only yfinance" is
true of the scan only.

### yfinance stays a fallback, in a process

yfinance is not thread-safe (`_run_bounded`'s docstring: the shared
`_DFS` global once swapped two tickers' data). It is reached only for
symbols Alpaca cannot price (futures, metals, the rare miss). The bounded
call stays in `scanning`: the scan collects the symbols the async Alpaca
pass left unpriced and calls `_run_bounded` on that yfinance batch itself,
so `marketdata` never imports `scanning` (the router keeps its in-process
yfinance fallback for the non-scan callers above). v260 already skips its
1-minute fallback outside the extended session.

### Switch and shadow soak

- `MARKETDATA_ASYNC=off|shadow|on` (default `off`, hot-reloadable).
- `shadow`: the sync path serves the scan; the async path fetches the same
  request on the market-data loop afterwards, **bypassing the shared cache
  read** (it always goes to the network), so the comparison tests the
  network path, not cache against cache. Shadow requests take budget
  tokens at asker tier 5 (`RESERVE_FRACTION[5] = 0.50`, `budget.py:34`), so
  they never spend the reserve the stop monitor and re-quotes need; a
  denied shadow request is skipped and counted, never retried.
  Differences go to a rotating `logs/async_shadow.jsonl` (same pattern as
  `cache_shadow.py`) and a telemetry field `async_diffs`.
- **Frame rule.** Each frame is hashed over its **completed bars only**:
  bars whose interval ended before the earlier of the two fetch times, so
  the in-progress daily or hourly bar is excluded. The in-progress bar is
  checked separately for OHLC containment only (the later fetch's high >=
  the earlier's, low <=, volume >=), never equality. Frames the sync path
  served from cache and frames it fetched are counted in separate buckets,
  and the sync side's source is recorded beside each diff.
- **Price rule.** Pairs with the same `quote_at` must match exactly in
  price and source. Pairs with different `quote_at` must share a source
  class and differ by at most 0.5 % (else a "divergent" diff). A side with
  `quote_at=None` (a last trade with no quote, `alpaca_provider.py:193-198`)
  is compared on `trade_at` instead; both missing counts as
  "uncomparable", never as a match.
- **Switch criteria:** 5 full weekday sessions with 0 completed-bar frame
  diffs, 0 containment violations, 0 same-`quote_at` price diffs and
  0 divergent diffs, **with power**: at least 200 fetched frame pairs and
  200 same-`quote_at` price pairs over the soak (else the soak extends),
  plus one forced cold sample per session (a full uncached crawl compared
  once at 15:00 ET). Then `on`. The release that deletes the sync Alpaca
  path also removes `logs/async_shadow.jsonl`, `async_diffs` and the
  comparator (owner: this spec's final task).

**Amendment 2026-12-11 (partner).** The frame-diff criterion judges the
**fetched** bucket only. On the first soak day every diff was in the cache
bucket: a cached daily bar differed from the vendor's bar today (volume, one
price in the 5th decimal), while uncached sync and async fetches of the same
5 tickers over 2y were identical. Cache-bucket diffs are still logged and
counted (`frame_diffs_cache`), never blocking. The other criteria and the
power floor are unchanged. The cold sample does not cover the ranged
(`daily_bars_between`) request, which no shadow bucket ever compared.

**Amendment 2026-12-12 (partner, decided after seeing the data).** A pair
with different `quote_at` is "uncomparable", not judged, when the sync side
fell back to yfinance (`yfinance-fallback`, `yfinance-old-print`) or the two
times are over 5 s apart. The 2026-12-11 session logged 63 divergent pairs:
57 fallback answers against an Alpaca quote (54 in the 14:30 UTC scan) and 6
Alpaca quotes 11 s to about 2 min apart. Same-`quote_at` pairs (7120, 0
diffs) and the other criteria are unchanged. Logged verdicts are not
rewritten, so the count restarts with `--since 2026-12-14`.

### Quote freshness

**Builds on v171 D5, not beside it.** The pre-post rebuild
(`planning/rebuild.py`: `rebuild_before_post`, `choose_rebuild_price`)
already picks trade, then mid, then yfinance-1m, each younger than
`REBUILD_PRICE_MAX_AGE_S`, else the scan price with
`price_confirmed=False`; re-runs the scenario at that price (levels
re-derived, same frame, no lookahead); and stamps `quote_at`, `quote_kind`,
`quote_age_s`, `quote_session` on the plan (`plan_types.py:186-197`;
`quote_at` is the print or bid/ask time). This spec adds no stored field.

- Every live price carries `(price, source, quote_at)` end to end; age is
  `now - quote_at` (the print or quote time, so a delayed feed's delay
  counts toward age), never cache-write time. A source with no timestamp
  (the daily close) has **unknown** age, treated as stale, never 0. v261's
  `quotes.summary` records age p50/p95/max per scan.
- **Refetch at alert time**, inside `rebuild_before_post` before
  `choose_rebuild_price`: when `quote_session` is `regular` and the quote
  is older than **60 s**, or `pre-market`/`after-hours` and older than
  **5 min** (`QUOTE_STALE_SESSION_S`, `QUOTE_STALE_EXTENDED_S`), one
  targeted refetch runs: Alpaca snapshot, then yfinance-1m. At most one
  refetch per ticker per scan, each one budget token at the alert asker's
  tier; a denied token skips the refetch and the plan is labelled. A fresh
  refetch feeds `choose_rebuild_price`, so entry, stop and targets are
  re-derived from it exactly as D5 does today.
- **Closed session** (`quote_session == "closed"`: overnight, weekends,
  holidays, the partner's main resting-order window): no refetch and no
  stale warning. The label reads **"last close, Fri 28 Nov"** and the plan
  is built on that close as today.
- **Still stale after the refetch** (in a session): D5's existing outcome
  holds (built on the scan price, `price_confirmed=False`) and the embed
  and the site's plan view add one line: **"as of 15:42 ET (21:42 Berlin)
  · 7 min old"**. Age reads in s under 2 min, then min, then h. No drift
  text (partner, 2026-12-03: it would need a new stored field for the last
  quote's price; dropped rather than add one). A
  yfinance or other delayed-feed price is labelled with its source
  ("yfinance, delayed"), never shown as live.
- Futures and metals (GC=F, SI=F, XAUUSD, XAGUSD) keep their existing spot
  logic and true source label, with no refetch. Their age uses their own
  clock (near-24 h futures session, spot), not the equity session, and
  they are labelled only when the quote is older than 5 min while their
  market is open. Futures skipped for dollar volume stay skipped
  (`known-traps.md`).
- Replay and backtest carry no `quote_at`; the refetch and label are
  live-only, and what was shown is reproducible from the plan's stamped
  fields.

### Enrichment: profile first

Same method as v245 Task 0. Profile one production scan's enrichment
phase, then fix hot spots **without changing output**. Expected candidates
from the code (`scan_run.py:740-824`): `market_context.attach` recomputes
SPY-derived context once per frame. The fix: a new `context_block(spy_df)`
computes the four series once per scan, and `attach(df, spy_df, *,
ctx=None)` with `ctx` given only does the existing
`series.reindex(out.index, method="ffill")` per column
(`market_context.py:102-107`): ffill only, NaN before SPY's first bar,
same dtypes. The old signature still works. All three callers pass the
block: `scan_run.py:797`, `short_run.py:58`, `strategy_pass.py:56`.
`tests/test_market_context.py::test_attach_is_truncation_invariant` keeps
passing, and a new test asserts the `ctx` path equals the per-frame path
bit for bit on a ticker with index holes and on one starting before SPY.
Sector ETF frames go through the async path at both `_fetch_frames`
(`fetch.py:774`) call sites, enrichment and `_short_reference`
(`scan_run.py:238`), so one scan never mixes paths. `regime_series` once
per scan is already right. Any change is proven byte-identical by the
existing tests plus a frame-hash test on a recorded scan: frames copied
from the live `market_data/` cache into a committed fixture directory
(never `data/backtest_cache/`), with the clock frozen.

### Refresh budget and rate-limit headroom

- After the switch, re-measure `market_data_refresh` budget overruns (11
  in 6 days today). If they persist, retune the refresher's batch size in
  this spec (a config change, recorded).
- The spec's plan computes and commits a headroom table: calls per scan
  by kind × scans per minute × 150 tickers, against the free limit, and
  sets `ALPACA_BUDGET_PER_MINUTE` and `YF_BUDGET_PER_MINUTE` defaults
  from it.

## Error handling

- Async request failure → the existing `AlpacaMiss` fallback chain.
- Market-data loop dead or stuck: the watchdog above; while the sync path
  exists, a second restart in one scan falls back to it.
- **Blast radius:** a broken `md_loop` stalls scan frames, scan live
  prices and enrichment in the bot, and the admin quote pages that read
  through it; the stop monitor and the live-price loop are untouched in
  this spec. Rollback during the soak and the first `on` release:
  `MARKETDATA_ASYNC=off` (SIGHUP). After the sync path is deleted, the only
  rollback is the previous image via `scripts/ops/rollback_to.sh`, so the
  deletion release waits for 10 clean weekday sessions on `on`.
- Refetch failure or budget denial: the alert posts with the age label;
  never blocks.

## Testing

- `alpaca_async`: recorded JSON responses (bars with pagination,
  snapshots with old prints and missing symbols) produce the same frames
  and verdicts as the sync provider fed the same JSON.
- `md_loop`: deadline returns `None` and cancels; concurrency never
  exceeds the limit; budget token taken per request; loop restart.
- Shadow comparator: equal frames → no diff; changed value → one diff;
  same price with different `quote_at` → not a diff.
- Freshness: quote at 59 s/61 s in session, 4/6 min extended; one refetch
  max per ticker per scan; still stale → label rendered in the embed and
  the plan view (frontend spec for the label, all three widths).
- Enrichment: frame-hash equality before and after on a recorded scan;
  `attach(ctx=...)` equals per-frame `attach` bit for bit (holes, pre-SPY
  start); truncation invariance still holds.
- `alpaca_async`: a symbol split across two pages frames identically to
  the single-symbol sync result; snapshot JSON to model to verdict equals
  the sync verdict.
- `md_loop`: a blocked loop thread trips the heartbeat watchdog;
  `budget.take` never runs on the loop thread; `shadow` refuses with the
  layer off.
- Shadow comparator: the in-progress bar is excluded from the hash; a
  containment violation is flagged; `quote_at=None` uses `trade_at`;
  uncomparable never counts as a match; the power floor extends the soak.
- Freshness: closed session gives "last close" and no refetch; budget
  denial gives the label; a delayed feed is labelled; unknown age is
  stale; age units.

## Rollout

1. Worktree; tasks: async client → md_loop → shadow wiring → freshness
   and labels → enrichment profiling and fixes → headroom table.
2. Release with `MARKETDATA_ASYNC=shadow`; soak 5 weekday sessions; read
   the shadow report; switch `on` via `mirror-prod` (the `.env` change is
   mirrored into the repo's documented defaults and committed).
3. Measure goals 1-2 at 92 tickers (Goal 2 with shadow requests
   excluded), then the partner grows the watchlist toward 150 in steps.
   Each step records in `## Results`: scan p50/p90, quote age p95,
   refetch rate, share of in-session alerts posted with a stale label,
   alerts per day, and for the added names median dollar volume and
   spread. **Abort a step** (revert to the previous list) if scan p90
   exceeds the 300 s interval, in-session quote age p95 exceeds 60 s, or
   more than 20 % of in-session alerts post stale.
4. After 10 clean weekday sessions on `on`, the next release deletes the
   sync Alpaca path and the shadow artifacts.

## Out of scope

- Analysis cost (v245).
- Alert timing and exit monitoring (spec 4).
- A bigger VM or paid data feed (partner: fit the current VM).

## Results

_Filled after the soak and each watchlist step._

### Shadow soak (V262-25, 2026-12-21)

First read, `--since 2026-12-11`: FAIL, 63 divergent, all on 2026-12-11. Root cause: the comparator counted a sync answer labelled `yfinance-old-print` against a fresh Alpaca print as `divergent` (`source_class`). Fixed 2026-12-12 in f3d84f51d (`_SYNC_FELL_BACK`, quotes over 5 s apart are uncomparable); the 12-11 session ran before it. Thresholds unchanged.

```text
Async shadow soak: FAIL
  - divergent = 63
session     full  fr.cache fr.fetch  fr.diff  fr.cdif  contain  px.same  px.diff   diverg   uncomp   denied     cold
2026-12-11  yes      16179       73        0    10061        0     7120        0       63     7783        0       71
2026-12-12  no          90        0        0       87        0       90        0        0        0        0        0
2026-12-14  yes      16052       91        0        0        0     4798        0        0     7973        0       90
2026-12-15  yes      16115       90        0    14549        0     5402        0        0     7106        0       90
2026-12-16  yes      16124       90        0    13614        0     4959        0        0     8123        0       90
2026-12-17  yes      15981       91        0    13637        0     5004        0        0     8181        0       90
2026-12-18  yes      15963       71        0    13537        0     5220        0        0     7720        0       71
2026-12-19  no          90        0        0        4        0       90        0        0        0        0        0
2026-12-21  no        4059        1        0      184        0        0        0        0     1533        0        0
total       6       100653      507        0    65673        0    32683        0       63    48419        0        0
```

Re-read after the fix, `--since 2026-12-14` (5 full sessions): SWITCH.

```text
Async shadow soak: SWITCH
session     full  fr.cache fr.fetch  fr.diff  fr.cdif  contain  px.same  px.diff   diverg   uncomp   denied     cold
2026-12-14  yes      16052       91        0        0        0     4798        0        0     7973        0       90
2026-12-15  yes      16115       90        0    14549        0     5402        0        0     7106        0       90
2026-12-16  yes      16124       90        0    13614        0     4959        0        0     8123        0       90
2026-12-17  yes      15981       91        0    13637        0     5004        0        0     8181        0       90
2026-12-18  yes      15963       71        0    13537        0     5220        0        0     7720        0       71
2026-12-19  no          90        0        0        4        0       90        0        0        0        0        0
2026-12-21  no        4059        1        0      184        0        0        0        0     1533        0        0
total       5        84384      434        0    55525        0    25473        0        0    40636        0        0
```

### Switch (V262-25)

2026-12-21T11:04:24Z: `MARKETDATA_ASYNC=on` on production (shadow since 2026-12-10T20:32:25Z), partner-confirmed, via `env_set.py` plus SIGHUP. Read-back after the next scan (11:08Z): no `async_diffs` key, phases present (crawl 26.4 s, live_prices 21.5 s), 0 `marketdata.md_loop` log lines, containers healthy. Soak totals: 5 sessions, 84,384 cached and 434 fetched frame pairs, 25,473 price pairs, 0 diffs. Next: phase D after 5 weekday sessions on `on`.

### Rate-limit headroom (V262-23, 2026-12-10, measured on the sync path at 92 tickers, scaled to 150)

Headroom at 150 tickers, 1.0 scan(s)/min (from 110 scans)

| Provider | Kind | Calls/min | Limit | Use |
|---|---|---|---|---|
| alpaca | bars | 5.1 | | |
| alpaca | intraday | 0.0 | | |
| alpaca | quotes | 4.2 | | |
| alpaca | total | 9.3 | 200 | 4.7 % |
| yfinance | bars | 3.7 | | |
| yfinance | intraday | 3.0 | | |
| yfinance | total | 6.7 | 60 | 11.2 % |

Measured peak in any 60 s: alpaca 12, yfinance 10. Goal 2 (<= 50 %): met.
Defaults: ALPACA_BUDGET_PER_MINUTE=150, YF_BUDGET_PER_MINUTE=60

Basis: the event files cover 2 days (2026-12-09 to 2026-12-10), not the 5 the plan expected. Calls/min is one scan's per-ticker rate, measured on the 92-ticker watchlist and scaled linearly to 150 tickers at an assumed 1.0 scan/min (an upper bound); the 60 s peaks are measured account-wide (every container), unscaled.

### V262-1 phase profile (2026-12-10 09:52 UTC, production, 92 tickers)

| Phase | Wall s | `_run_bounded` calls (worker: count, s) | Top cumulative function |
|---|---|---|---|
| crawl | 11.973 | _delta_provider_worker: 1, 3.3352; _spot_daily_worker: 2, 6.3176 | `v262_profile.py:155(<lambda>)` |
| live_prices | 11.525 | _price_batch_with_sources: 1, 11.5153 | `v262_profile.py:156(<lambda>)` |
| enrichment | 14.489 | _timed_daily_batch: 1, 7.1862 | `v262_profile.py:157(<lambda>)` |

Enrichment sub-steps (s): spy_frame: 0.805, rs_relative_returns: 0.091, sector_lookup: 0.005, sector_frames: 7.193, market_context_attach: 6.375, regime_series: 0.015.
Spawn claim: 81% of the crawl's wall time was spent in `_run_bounded`, and a fully cached crawl still spawns (delta and spot-daily workers). One run in the US pre-market, so a regular-session scan may split differently.

### Goals at 92 tickers (V262-25, 2026-12-29)

Telemetry since the switch (2026-12-21T11:04:24Z to 2026-12-29 about 18:00 UTC): 983 scans, 92 tickers.

| Measure | Value |
|---|---|
| Scan duration p50 / p90 (s) | 67.5 / 101.0 (max 242.5, none over 300) |
| crawl + live_prices + enrichment p50 / p90 (s) | 34.6 / 42.9 |
| crawl / live_prices / enrichment p50 (s) | 20.6 / 10.2 / 2.8 |
| Quote age p50 / p95 (s), all sessions, 672 scans | 49.2 / 225.4 |
| Stale refetches / still stale | 1 / 1 |
| `budget.failed_open`, rate limits | none, none |
| `marketdata.md_loop` log lines | 0 |

Goal 1 (at most 60 s at 150 tickers): baseline at 92 is 34.6 s. Goal 2: `budget.failed_open` 0, met; scaled average 22.3 calls/min (11.2 %), met; measured peak 103 calls in one rolling 60 s window against at most 100, **missed by 3**. Calendar minutes over 100 since the event files began: 2026-12-18 07:05 (102, on `shadow`) and 2026-12-23 07:03 (102).

Note for the watchlist steps: the telemetry `alerts` field summed to 0 over these 983 scans while `early_post.posted` summed to 67, so "per alert" ratios need `early_post.posted` as the denominator.

```text
Headroom at 150 tickers, 1.0 scan(s)/min (from 672 scans)

| Provider | Kind | Calls/min | Limit | Use |
|---|---|---|---|---|
| alpaca | bars | 12.3 | | |
| alpaca | intraday | 0.0 | | |
| alpaca | quotes | 10.0 | | |
| alpaca | total | 22.3 | 200 | 11.2 % |
| yfinance | bars | 4.2 | | |
| yfinance | intraday | 5.3 | | |
| yfinance | total | 9.5 | 60 | 15.8 % |

Measured peak in any 60 s: alpaca 103, yfinance 27.
```

Refresher: `market_data_refresh: hit its` lines per day 2026-12-21..28 were 4, 2, 1, 3, 1, 1, 1, 2 (15 in 8 days; 11 in 6 days before v262). Partner raised `MARKET_DATA_REFRESH_BUDGET_SECONDS` 120 to 180 on 2026-12-29T18:05:43Z; containers healthy afterwards.

### Watchlist steps (V262-25)

| Step | Start (UTC) | Tickers | Scan p50 / p90 (s) | 3-phase p50 (s) | Quote age p95 (s) | Refetches per alert | Stale-labelled share (upper bound) | Alerts/day | Added: median $ vol / spread (bps) | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-12-29T18:15:57 | 115 | pending | pending | pending | pending | pending | pending | $846M / not usable | pending, readout from about 2027-01-05 |

Step 1 added TSM, ANET, NET, ZS, MDB, RDDT, MS, BAC, MA, AXP, ABBV, MRK, VRTX, CAT, LMT, RTX, XOM, NEM, COST, DASH, CMG, OKLO, NRG (partner's picks). The spread readings (median 148 bps, several large caps over 400 bps) are not credible as market spreads and are left out.

**The first scan after the add took 3019.6 s** (18:20:58 to 19:11:17 UTC, crawl 2985.8 s, 0 errors). No scan completed between 18:16 and 19:11, so no new alerts were posted for any ticker; the stale-scan watchdog alerted at 18:27 and cleared at 19:11. The partner chose to let it finish. The next scans ran at 31 to 65 s. Exclude that one scan from the step's p50 / p90.

## Panel review

Panel 2026-12-02 (staff-engineer, quant-engineer, veteran-trader).

- staff-engineer (BLOCKING): `budget.take` is a blocking Postgres call on the loop; an alive-but-stuck loop never trips "thread died" -- applied: take on an executor, heartbeat watchdog
- quant-engineer (BLOCKING) + staff-engineer: "0 frame diffs" is unmeetable for the in-progress bar; cache against cache proves nothing -- applied: completed-bar hash, containment for the live bar, shadow bypasses the cache, cache/fetched buckets, forced cold sample
- quant-engineer (BLOCKING): price rule vacuous when `quote_at` differs, undefined for None, "0 diffs" without power -- applied: same-source 0.5 % bound, `trade_at` fallback, 200-pair floor
- quant-engineer (BLOCKING): `market_context.attach` has three callers and an ffill contract -- applied: `ctx=` parameter, all three callers, bit-for-bit and truncation tests
- veteran-trader (BLOCKING): stale plans' levels and drift unstated -- applied: builds on v171 D5 (levels re-derived on a fresh refetch, D5's unconfirmed outcome otherwise); the label shows drift
- veteran-trader (BLOCKING): no closed-session rule for the resting-order window -- applied: closed gives "last close, <day>", no refetch or warning
- staff-engineer: snapshot verdict code reads alpaca-py models -- applied: JSON parsed into the same models
- staff-engineer: `httpx[http2]` is a new image dependency -- applied
- staff-engineer: live-price loop and stop monitor also spawn the router -- applied: scope stated; both move in v263
- staff-engineer: a router-level bounded yfinance call would import `scanning` -- applied: the scan calls `_run_bounded` on the yfinance batch
- staff-engineer: blast radius and rollback -- applied
- staff-engineer + quant-engineer: shadow fetches double budget use -- applied: tier 5, Goal 2 measured without them
- staff-engineer: config `Field`s and SIGHUP on the semaphore -- applied
- staff-engineer: build on the existing plan quote fields -- applied: no new stored field
- staff-engineer: shadow artifacts need an owner and removal -- applied
- staff-engineer: budget enforced only with `MARKETDATA_LAYER=on` -- applied: `shadow`/`on` refuse otherwise
- quant-engineer: name the recorded-scan fixture and cache -- applied
- quant-engineer: multi-symbol pagination and the `end` clamp -- applied
- quant-engineer: no-timestamp sources; live-only labels -- applied: unknown age is stale; live-only, reproducible from stamped fields
- quant-engineer: `_short_reference` also calls `_fetch_frames` -- applied
- veteran-trader: label units, Berlin time, session -- applied
- veteran-trader: refetch burst and budget denial -- applied: a denial labels, never blocks
- veteran-trader: a delayed feed must not read as live -- applied
- veteran-trader: futures and metals age clock -- applied
- veteran-trader: alerts per day and liquidity per watchlist step -- applied (recorded per step; sizing stays with the 2 % cap)
- veteran-trader: abort criterion for growth -- applied
- veteran-trader: soak criterion on the stale-labelled share -- applied as a per-step abort criterion instead (the shadow compares fetch paths; staleness is measured after `on`)
