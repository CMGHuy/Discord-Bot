# v282 — Scan and issue a trade in under 30 seconds

**Version:** ui 1.66.1 · bot 2.26.4
**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, senior-engineer

## Why

The partner will keep adding tickers and wants a scan to find a trade and post it in under 30 seconds
(2027-01-01). Decided the same day: the 30 seconds cover the **simple alert** (the plan as text). The full
alert with its chart follows. Production is not changed before this release.

## Measured on production (read-only, 2027-01-01)

| Reading | Value |
|---|---|
| Regular-session scans since 2026-12-28 under 30 s | 0 of 312 |
| Regular session 2026-12-31, 115 tickers, p50 / p95 / max | 42.9 / 69.5 / 103.6 s |
| Phase p50 that session: crawl, live prices, enrichment, analysis | 19.0, 7.8, 3.2, 13.2 s |
| Scan start to alert posted, 77 alerts, p50 / p90 | 103.8 / 140.9 s |
| Analysis time fitted on scenarios and posted alerts (384 scans, R2 0.89) | 14.5 s + 2.2 s per scenario + 25.6 s per alert |

## Causes

1. **Per-scenario trade reads.** `analyze._live_track_record` runs for every scenario. v281 narrowed it to
   one level's finished trades, but levels 4 and 5 hold 1,872 of 1,899 trades: 1.0-1.2 s on an idle server
   against 1.2-1.6 s for the full read. About two thirds is `codec.normalise` over whole documents.
2. **Full-table reads while issuing.** `TradeLog._shadow_sizing` (inside `log_trade`) and `get_stats(level)`
   in `scan_run._alert_builder` each read every trade. The one alert with stage timings (LRCX, 2026-12-31)
   took 32.6 s from analysed to queued: logged 7.3 s, queued (chart included) 13.3 s.
3. **One interpreter per Yahoo request.** Each spawned worker takes about 3 s alone to import
   `scanning.fetch`, 6-7 s during a scan, for a request of about 0.4 s. Two spot metals cost about 14 s of
   the crawl; quote fallbacks and spot quotes spawn more.
4. **The analysis cache thrashes.** `STRUCTURE_CACHE_MAX` is 320 and 115 tickers need 327 entries. An LRU
   read in a fixed order then never hits: 0 hits in every scan on 2026-12-30 and 2026-12-31. Prefix work
   went from about 0 to 3.0 s per scan.
5. **New tickers stall the scan.** `rth_guard._wall` converts the whole 30-minute history to New York time 11
   times per judged day, so the cost grows with the square of the history (4x the days took 13x as long
   in a local test). 23 tickers added on 2026-12-29 made one scan take 3,019.6 s.

## Goals

- Scan start to simple alert: p50 at most 25 s, p90 at most 30 s, at 115 tickers.
- Scan duration p50 at most 25 s, p95 at most 30 s, at 115 tickers, whatever the scenario count.
- Adding any number of tickers never delays the scan of the others.
- Same trades, levels, scores and sizes as before.

**Not goals:** the full alert within 30 s; analysis on more than one core; a larger server.

## Approaches

| Decision | Picked | Rejected |
|---|---|---|
| Alert order | Simple text first, chart follows (partner) | Full alert in 30 s: more memory for a chart process, late alerts still miss. Scan only: a late alert can still miss |
| Trade figures | In-memory digest, refreshed by row version | Once per scan: misses a trade closed mid-scan. Narrower SQL: still about 250 ms per call, every document is unpacked |
| Yahoo | One helper process per scan | Permanent helper: about 130 MB that v276 needs |
| Cache size | Derived from the watchlist | A larger constant: breaks again as the list grows |
| New tickers | Linear guard **and** loading outside the scan | Linear guard alone: the scan still waits for every new ticker |

## Design

### 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new)

- Holds one slim record per trade in the bot process: exactly the fields that `get_stats`,
  `expand_trade_legs`, the ledger rule and `r_multiple` read. Large fields (`confidence_breakdown`,
  `entry_context`, `trendline_fit`, `explanation`, `confidence_points`, `risk_features`) are never kept.
- **Refresh on every use.** One query reads `(trade_id, xmin)` for all rows and compares it with the held
  versions. Only new or changed rows are then read and parsed; missing ids are dropped. `xmin` changes on
  every update and becomes visible only at commit, so a close from the admin process, a late commit and a
  delete are all seen. A maximum of `updated_at` would miss a late commit.
- Both queries run in one `REPEATABLE READ` read-only transaction, under the digest's lock.
- Consumers: `_live_track_record`, `_alert_builder`'s statistics, `_shadow_sizing`. They call the **existing**
  functions over the slim records, so no rule is written twice. `_shadow_sizing` runs inside `log_trade`
  before the new row exists, as today.
- **Failure:** any error drops the digest and that call takes today's direct read. Counted through
  `swallowed`. It never answers from data it could not check.
- The admin process does not use it: `read_memo` scopes keep their rules.

### 2. Simple alert first

- Uses v273's existing `ALERT_SIMPLE_FIRST=on` path; `CHART_RENDER_PROCESS` stays `off`. No new posting code.
- v273's trial of 2026-12-22 failed its rule (37.1 s p50 from analysed to posted, limit 15 s). The switch is
  therefore turned on only after this release has run one session and the stage timings are read.
- v273's pre-registered rules stay as they are and are judged again in that session. This spec adds its own
  clock, scan start to simple alert, and does not replace theirs.

### 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`)

- Builds on V281-12 (one worker for both spot metals), which must be on `main` first.
- The helper starts at scan start, in the spawn context, and fetches the spot frames **while** the Alpaca
  daily window runs. It then serves that scan's Yahoo quote fallbacks and spot quotes, and is stopped before
  analysis begins, so its memory is not held during the heaviest phase.
- One request at a time: yfinance 0.2.66 is not safe for concurrent downloads. yfinance stays out of the bot
  process.
- Each request keeps today's timeout. A timeout or crash kills the helper; later requests of that scan take
  today's `_run_bounded` path. Worker counters, quote times, miss reasons and the scan id travel back as now.
- No helper starts when a scan needs no Yahoo data up front; the first fallback starts it.
- A stop request and every exit path of the scan end the helper.

### 4. Cache sized from the watchlist (`scan_run.py`, `structure.py`, `config.py`)

- At scan start the capacity becomes the larger of `STRUCTURE_CACHE_MAX` and the entries this scan needs:
  three per ticker, plus the SHORT lane's bounded symbols, which share the cache, plus 10 %.
- A ceiling keeps memory bounded. The plan measures bytes per entry on real frames and sets the ceiling so
  the cache stays under 150 MB. At the ceiling one warning per process names the ticker count it covers.
- `STRUCTURE_CACHE_MAX=0` still means no cache.

### 5. New tickers (`rth_guard.py`, `daily_delta.py`, `fetch.py`)

- **Linear guard.** One screening call sorts and converts the bins once and judges each day on that day's
  slice (the evening before to midnight). Public functions keep their signatures and verdicts.
- **Loading outside the scan.** In the scan's crawl, a ticker with no daily file (reason `cold`) is not
  fetched inline. It is queued for one background loader in the bot, which uses the same `delta_update`
  path in small batches at the background budget tier. The scan logs it as `warming` and skips it, as it
  skips any ticker without a frame. It joins the first scan after its file exists.
- Only `cold` moves. A split, dividend or basis refetch of a known ticker stays inline: analysing it on old
  prices would be wrong. `basis-switch` stays inline too.
- A failed load is retried with growing gaps and logged once per ticker and day. A removed ticker leaves the
  queue. A restart needs no stored queue: the next scan finds the missing file again.
- `warming` tickers are reported apart from `errors` in the scan row, so the health figures stay honest.
- Open trades are still monitored: a cold ticker with an open trade is fetched inline.

## Error handling

Every new part falls back to today's behaviour and counts the failure through `swallowed`. None may end a
scan, and none may post a trade from unchecked data.

## Testing

- **Digest parity:** win rate, closed count, level statistics and shadow sizing equal the direct read for
  every level and strategy, over main and weak ledgers, scaled-out legs, manual closes, missing levels and an
  empty table.
- **Digest freshness:** insert, update, delete, a commit from a second connection, and a transaction that
  starts first but commits last. A failed query falls back.
- **Load budget:** a scan with 20 scenarios and one alert makes no unfiltered read of `trades`.
- **Helper:** one process for a scan with spot and fallbacks; requests never overlap; timeout, crash, stop
  and a scan error leave no process; results equal the per-call path.
- **Cache:** a second scan over 115 and over 200 tickers has no evictions and hits; the ceiling holds;
  analysis results are identical with and without the cache.
- **Guard parity:** old and new verdicts are identical on randomised bins, including both daylight-saving
  changes, half days, missing bins and held, unexplained and confirmed fields. A test counts conversions, so
  it does not depend on timing.
- **New tickers:** the scan returns without them, the loader writes them, the next scan includes them; open
  trade, removal, failure and restart cases.
- **Same decisions:** LONG and SHORT replay fixtures give byte-identical plans. Existing scan suites pass
  unedited except where a test patches a replaced read.

Tests that need the database run against the shared local container after `/replicate-prod-db`.

## Rollout

Each step is its own push, after the US close, and is read for one full regular session before the next.

1. Wait for v281: release 1's reading (session of 2027-01-04), then its phase 2 on `main`.
2. Release A: digest, cache size, linear guard, new-ticker loading.
3. Release B: the Yahoo helper.
4. `ALERT_SIMPLE_FIRST=on` through `mirror-prod`.

No migration. Code rollback is `scripts/ops/rollback_code.sh`; step 4 follows v273's own rollback order.
v280 plans to fold some of these switches: its plan is re-checked against this one before either merges.

## Acceptance (fixed before any data)

Regular session, 115 tickers or more, read from scan telemetry and the event log:

| Bar | Before | Pass |
|---|---|---|
| Scan duration p50 / p95 | 42.9 / 69.5 s | at most 25 / 30 s |
| Crawl p50 | 19.0 s | at most 7 s |
| Live prices p50 | 7.8 s | at most 4 s |
| Added analysis time per scenario (fit) | 2.2 s | at most 0.2 s |
| Cache hit share after the first scan | 0 % | at least 90 % |
| Scan start to simple alert p50 / p90 | no comparable figure | at most 25 / 30 s |
| Lowest `MemAvailable` | 1,047 MB (2026-12-31) | no more than 100 MB lower |
| Scan duration with 10 tickers added in session | 3,019.6 s with 23 | within 5 s of the session p50 |

Fewer than 5 alerts in a session: the alert bar waits for the next one. A missed bar goes to the partner with
the numbers.

**Growth limit (estimate).** Warm analysis costs about 0.09 s per ticker, so about 200 tickers fit in 30 s.
The closing report states the measured limit. Beyond it, analysis on more than one core is its own spec.

## Out of scope

- **Gold and silver had no usable price on 2026-12-31**, so every scan that day skipped both. That is a
  data fault with its own fix; this spec only stops it from costing 14 s.
- The re-quote, gating and planning stages of an alert (8.1 s in the one sample). They share the core with
  analysis, so they are measured again after release A.
- Sector and context enrichment (3.2 s).
