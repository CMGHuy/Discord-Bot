# v262 — Async fetch path and quote freshness (scale the non-analysis phases to ~150 tickers)

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot minor · ui patch
**Edge:** volume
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

**Edge: volume.** More tickers inside the interval means more qualifying
setups seen per day; nothing here changes how a setup is judged.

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
- Responses go through the existing `_frames_from_raw` and the existing
  snapshot verdict code (`_price_verdict`, `_detail`), so the framing and
  freshness rules are shared, not re-implemented.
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
  bot, admin and refresher.
- **Hang safety.** Per-request timeouts plus the batch deadline replace
  the process kill. A blocking DNS lookup can still occupy a resolver
  thread, but the deadline returns on time; such cases emit
  `provider.call outcome=timeout` (v261) and a counter, so a leak shows.
  Spawned worker processes now run only the yfinance fallback below.

### yfinance stays a fallback, in a process

yfinance is not thread-safe (`_run_bounded`'s docstring: the shared
`_DFS` global once swapped two tickers' data). It remains behind
`_run_bounded` and is reached only for symbols Alpaca cannot price
(futures, metals, the rare miss). v260 already skips its 1-minute
fallback outside the extended session.

### Switch and shadow soak

- `MARKETDATA_ASYNC=off|shadow|on` (default `off`, hot-reloadable).
- `shadow`: the sync path serves the scan; the async path fetches the same
  request on the market-data loop afterwards, and frames are compared by
  content hash (index, columns, values) and prices by value and source.
  Differences go to a rotating `logs/async_shadow.jsonl` (same pattern as
  `cache_shadow.py`) and a telemetry field `async_diffs`.
- **Switch criteria:** 5 full weekday sessions with 0 frame diffs and
  0 price diffs outside the time-of-fetch window (a price may legitimately
  differ between two fetches seconds apart; a diff counts only when both
  answers carry the same `quote_at`). Then `on`; the sync Alpaca path is
  deleted one release later.

### Quote freshness

- Every live price carries `(price, source, quote_at)` end to end; age is
  `now − quote_at`, never cache-write time. v261's `quotes.summary`
  records age p50/p95/max per scan.
- **Refetch at alert time.** Before an alert or plan is posted, if its
  entry ticker's quote is older than **60 s in the regular session** or
  **5 min in pre/post-market** (`QUOTE_STALE_SESSION_S`,
  `QUOTE_STALE_EXTENDED_S`), one targeted refetch runs: Alpaca snapshot,
  then yfinance. At most one refetch per ticker per scan; each spends one
  budget token.
- If the quote is still stale, the alert posts with an **"as of hh:mm ET
  · Ns old"** line in the Discord embed and on the site's plan view; plan
  maths uses the freshest price available, as today.
- Futures and metals (GC=F, SI=F, XAUUSD, XAGUSD) keep their existing
  spot logic and are labelled with their true source; no extra refetch.

### Enrichment: profile first

Same method as v245 Task 0. Profile one production scan's enrichment
phase, then fix hot spots **without changing output**. Expected candidates
from the code (`scan_run.py:740-824`): `market_context.attach` recomputes
SPY-derived context once per frame (compute it once per scan and join);
sector ETF frames go through the async path; `regime_series` once per
scan is already right. Any change is proven byte-identical by the existing
tests plus a frame-hash comparison test on a recorded scan.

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
- Market-data loop dead (thread died) → `md_loop.run` restarts it once
  and logs ERROR; if that fails the router uses the sync path for the rest
  of the scan (only while the sync path still exists).
- Refetch failure → the alert posts with the age label; never blocks.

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
- Enrichment: frame-hash equality before and after on a recorded scan.

## Rollout

1. Worktree; tasks: async client → md_loop → shadow wiring → freshness
   and labels → enrichment profiling and fixes → headroom table.
2. Release with `MARKETDATA_ASYNC=shadow`; soak 5 weekday sessions; read
   the shadow report; switch `on` via `mirror-prod` (the `.env` change is
   mirrored into the repo's documented defaults and committed).
3. Measure goals 1–2 at 92 tickers, then the partner grows the watchlist
   toward 150 in steps; record each step in `## Results`.
4. Next release deletes the sync Alpaca path.

## Out of scope

- Analysis cost (v245).
- Alert timing and exit monitoring (spec 4).
- A bigger VM or paid data feed (partner: fit the current VM).

## Results

_Filled after the soak and each watchlist step._
