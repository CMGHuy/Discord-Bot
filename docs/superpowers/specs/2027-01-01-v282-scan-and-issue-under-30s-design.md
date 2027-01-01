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
| Analysis p50 by scenarios found, same scans: 0-1 / 10-11 / 18-19 | 12.7 / 36.6 / 53.5 s |

These came from one-off scripts over `scan_telemetry.jsonl` and the event log (fit: ordinary least squares on
115-ticker scans with 0 cache hits, scans over 400 s excluded). The plan's first task commits
`scripts/perf/scan_goal_report.py`, which reads every acceptance bar, and records the "before" column again
with it. Those recorded numbers, not the ones above, are the baseline.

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
- Adding tickers does not hold up the scan of the others.
- Same trades, levels, scores and sizes as before.

**Not goals:** the full alert within 30 s; analysis on more than one core; a larger server.

## Approaches

| Decision | Picked | Rejected |
|---|---|---|
| Alert order | Simple text first, chart follows (partner) | Full alert in 30 s: more memory for a chart process, late alerts still miss. Scan only: a late alert can still miss |
| Trade figures | In-memory digest, refreshed by row version | Once per scan: misses a trade closed mid-scan. Narrower SQL: still about 250 ms per call, every document is unpacked |
| Yahoo | One helper process per scan | Permanent helper: about 130 MB that v276 needs |
| Cache size | Derived from the watchlist | A larger constant: breaks again as the list grows |
| New tickers | Linear guard **and** first load in the refresher | Linear guard alone: the scan still waits for every new ticker. Loading in the bot: shares the scan's core, and a hung Yahoo download can block the stop monitor |

## Design

### 1. Trade digest (`swingbot/core/tracking/trade_digest.py`, new)

- Holds one slim record per trade in the bot process. Fields: `id`, `status`, `confidence_level`, `ledger`,
  `origin`, `strategy`, `legs`, `shares`, `entry`, `stop_loss`, `direction`, `exit_price`, `closed_at`. The
  plan checks this list against what `get_stats`, `expand_trade_legs`, `ledger.is_main` and `r_multiple`
  read. Rows pass through `_json_record`, so types equal the direct read's. Large fields are never kept.
- **Refresh on every use.** One query reads `(trade_id, xmin)` for all rows and compares it with the held
  versions. Only new or changed rows are read and parsed; missing ids are dropped. `xmin` changes on every
  update and is visible only after commit, so a close from the admin process, a late commit and a delete are
  all seen. A maximum of `updated_at` would miss a late commit. `analytics/fingerprints.py` already uses `xmin`.
- Both queries run in one read-only `REPEATABLE READ` transaction. The isolation level is set per transaction,
  so a pooled connection goes back unchanged. A 2 s statement timeout and a 2 s lock wait both lead to the
  fallback, so one hung query cannot hold every caller.
- **One accessor, off by default.** `bot.py` installs the digest at start, the way the admin installs
  `store_snapshot`. Without the install, or inside a `read_memo` scope, every caller takes today's read.
- **Consumers:** `_live_track_record`, `_shadow_sizing`, and every alert's `get_stats(level)`: base lane, SHORT
  lane and outlook. They call the existing functions over the slim records, so no rule is written twice. The
  level read skips rows without a `confidence_level`, as `settled_trades` does. `_shadow_sizing` runs inside
  `log_trade` before the new row exists, as today.
- **Failure:** any error drops the digest and that call takes today's direct read, counted through `swallowed`.
  It never answers from data it could not check.
- **Left alone:** `update_open_trades` and `mark_near_close` also read every trade, but only when a trade closes
  or nears its level, and they write. `log_trade`'s balance sum (`realized_rows`) reads
  every row but only four narrow fields. All three are measured after release A.

### 2. Simple alert first

- Uses v273's existing `ALERT_SIMPLE_FIRST=on` path; `CHART_RENDER_PROCESS` stays `off`.
- `alert.simple_posted` gains `scan_start_to_simple_s`, measured from the start of the alert's own scan. The
  existing `seconds_since_scan_start` measures from the last scan started, which can be a later one.
- v273's trial of 2026-12-22 failed its rule (37.1 s p50 from analysed to posted, limit 15 s). The switch is
  therefore turned on only after this release has run one session and the stage timings are read.
- v273's pre-registered rules are judged again in that session, unchanged, beside this spec's own clock. If
  this spec's bar passes and v273's rule fails, v273's rule still turns the switch off, and the partner
  decides with both sets of numbers.

### 3. One Yahoo helper per scan (`fetch.py`, `fetch_async.py`)

- Builds on V281-12 (one worker for both spot metals), which must be on `main` first.
- The helper process starts at scan start, in the spawn context, so its imports run while Alpaca's daily
  window is fetched. **Requests keep today's order:** spot frames last in the crawl, then quote fallbacks and
  spot quotes. The spot ratio is therefore no older than today when analysis uses it.
- It also serves the base crawl's other Yahoo requests (daily windows and cold batches on the yfinance basis),
  which each start an interpreter today.
- It is stopped before analysis begins, so its memory is not held during the heaviest phase.
- It starts only when the watchlist holds a spot metal or the previous scan needed a Yahoo fallback. Otherwise
  the first fallback starts it.
- **Selected explicitly.** The scan passes its helper down; there is no module-level "current helper". The stop
  monitor, the SHORT lane and the analysis-phase re-quote stay on `_run_bounded`.
- One request at a time: yfinance 0.2.66 is not safe for concurrent downloads. A request's timeout starts when
  it is sent.
- **Each request starts clean,** as in a fresh worker: the spot quote cache, last-good prices and miss reasons
  are reset, and swallowed counts are returned and cleared, or they would be added twice. Production resets for
  the last-good prices and the swallowed counts do not exist yet; the plan adds them, and resets only the
  router's miss reasons, not the whole router.
- A crash sends that scan's later requests to today's `_run_bounded` path. A timeout kills the helper and is
  final for that request, as V281-12 decided; later requests use `_run_bounded`.
- A stop request and every exit path of the scan end the helper.
- The scan adds no new in-process yfinance use. The stop monitor and the guard's second opinion already
  download in the bot process today, and that does not change.

### 4. Cache sized from the watchlist (`structure.py`, `scan_run.py`, `short_run.py`)

- One function computes the capacity: the larger of `STRUCTURE_CACHE_MAX` and three entries per base ticker
  plus three per SHORT-lane symbol, plus 10 %. It follows `data_store.frame_cache_capacity`.
- `cache_for_mode`, `sync_config` and the reload hook all apply that value. Today each of them resizes back to
  `STRUCTURE_CACHE_MAX`, which would bring the thrash back after every SHORT lane run.
- A ceiling bounds memory. The plan measures bytes per entry on real frames and must show that 200 tickers fit
  under 150 MB; if they do not, the numbers go to the partner.
- **At the ceiling the cache stops admitting new keys** instead of evicting, so the tickers that fit keep
  hitting. Stale versions of a held ticker's entries are still replaced. One warning per process names the
  ticker count covered.
- The ceiling also caps `STRUCTURE_CACHE_MAX`. `STRUCTURE_CACHE_MAX=0` still means no cache.

### 5. New tickers (`rth_guard.py`, `fetch.py`, `swingbot/refresher/`)

- **Linear guard.** One screening call sorts and converts the bins once and judges each day on that day's
  slice, from 20:00 on the calendar day before to midnight. Public functions keep their signatures and verdicts.
- **New means no usable daily file:** neither the ticker's own basis nor the yfinance basis has one. The second
  half matters: a ticker Alpaca does not serve only ever gets the yfinance file, and must not stay "new".
  A yfinance file counts only with its delta sidecar: the bot's `market_data_refresh` writes the same file
  without one, before the Alpaca file exists.
- **The refresher does the first load.** It has its own process, CPU share (0.5) and download lock, mounts the
  same files and uses the same write lease. Every 30 s it compares the watchlist with the files and loads
  missing tickers one at a time through `delta_update` at the background budget tier. There is no stored queue:
  a removed ticker or a restart needs no handling. A failing ticker is retried with growing gaps, up to 30 min.
- **The base scan's crawl leaves new tickers out** and logs them as `warming`. They join the first scan after
  their file exists.
- **Safety net.** A ticker still without a file 15 minutes after the scan first saw it is fetched inline, two
  per scan at most. A stopped refresher therefore slows new tickers down but never loses one.

| Caller of `_crawl_latest_data` or its parts | New tickers |
|---|---|
| Base scan crawl | left out; an open trade's ticker is fetched inline |
| SHORT lane's repeat crawl of the base tickers | left out, same rule |
| SHORT-universe symbols, stranded open trades, heat-gate frames | fetched inline, as today |
| Aliased tickers, spot metals, `DAILY_DELTA_FETCH` off, the outlook's own cold fetch | as today |
| `SCAN_UNIVERSE` extras that are not on the watchlist | fetched inline, as today: the refresher loads the watchlist only |
| Split, dividend, basis or `basis-switch` refetch of a known ticker | inline, as today: old prices would be wrong |

- **Warming is not a data fault.** These tickers are removed before analysis, so they count in neither side of
  the kill switch's 20 % data-quality check, nor in `errors`, `empty_symbols` or the provider health rate. The
  scan row gains `warming`. A scan where every ticker is warming logs a warning and posts an ops notice.
- Breadth and relative strength are computed without warming tickers, so other tickers' scores can differ
  slightly from today's until the new ones have loaded.

## Error handling

Every new part falls back to today's behaviour and counts the failure through `swallowed`. None may end a
scan, and none may post a trade from unchecked data.

## Testing

- **Digest in use:** after warm-up, each consumer is answered with no `settled_rows` or unfiltered `list_all`
  call and no swallowed count. A digest that always falls back, or a consumer moved off it, fails here.
- **Digest parity:** win rate, closed count, level statistics and shadow sizing equal the direct read (floats
  within 1e-9, since the direct read has no row order) for every level and strategy, over both ledgers,
  scaled-out legs, manual closes, missing levels and an empty table.
- **Digest freshness:** insert, update, delete, a second connection's commit, and a transaction that starts
  first but commits last. Error, timeout and not-installed cases take the direct read.
- **Same decisions on the live path:** identical frames and trade table through `_sync_run_scan` with the digest
  and cache on and off give equal plans, scores, shares and `shadow_sizing`, LONG and SHORT. Replay fixtures do
  not read the trade log, so they cannot show this.
- **Helper:** one process for a scan with spot and fallbacks; requests never overlap; two failing requests count
  twice, not three times; results equal the per-call path with the real spot caches; crash, timeout, stop and a
  scan error leave no process; a monitor call during a scan does not use it.
- **Cache:** base scan, SHORT lane, base scan again at 115 and 200 tickers gives hits and no evictions; a reload
  keeps the size; above the ceiling the admitted tickers still hit.
- **Guard parity:** old and new verdicts are identical on randomised bins, including both daylight-saving
  changes, half days, Mondays, missing, unsorted and duplicate bins. A test counts conversions, not time.
- **New tickers:** 40 added to 115 do not engage the kill switch; an Alpaca-miss ticker leaves `warming`; every
  row of the caller table; the 15-minute net; removal; load failure; an all-warming scan.

**Existing tests that change:** `test_crawl_delta_path.py` (cold tickers inline), `test_frames_async.py` and
`test_crawl_spot.py` (spawn fakes must also catch the helper), `test_short_qualify.py` (`settled_trades` stub),
`test_build_alert.py` (`get_stats` fake), and `test_latency_events_v273.py` and `test_event_catalogue.py` (the
exact fields of `alert.simple_posted`). `scripts/dev/profile_scan_phases.py` must count helper requests. Every
other scan test passes unedited.

`_sync_run_scan` is baselined at complexity 25 and may not rise; `_shadow_sizing` and `log_trade` are at 14. New
steps there are helper calls, and the digest fallback lives in the one accessor.

Tests that need the database run against the shared local container after `/replicate-prod-db`.

## Rollout

Each step is its own push, after the US close. It is read for one full regular session that starts with at least
24 h of uptime; no other deploy lands in that window.

1. Wait for v281 to finish: release 1's reading, phase 2, the V281-19 verdict, and V281-20 if it runs. Then
   record this spec's "before" column again, because the heap trim changes the memory figure.
2. Release A: digest, cache size, linear guard, new-ticker loading.
3. Release B: the Yahoo helper.
4. `ALERT_SIMPLE_FIRST=on` through `mirror-prod`.

**Order with other plans.** v282 merges before v280's tasks that rewrite the same functions (V280-24 and
V280-33b); v280 re-anchors them afterwards. If v280 has already landed them, this plan re-anchors instead. v283's
refresher views are not released inside a measurement window of this spec.

No migration. Code rollback is `scripts/ops/rollback_code.sh`; step 4 follows v273's own rollback order.

## Acceptance (fixed before any data)

Regular session, 115 tickers or more, read from scan telemetry and the event log. `MemAvailable` is in neither:
it is read the way V281-19 reads it.

| Bar | Before | Pass |
|---|---|---|
| Scan duration p50 / p95 | 42.9 / 69.5 s | at most 25 / 30 s |
| Crawl p50 | 19.0 s | at most 8 s |
| Live prices p50 | 7.8 s | at most 4 s |
| Analysis p50 of scans with 10 or more scenarios, minus p50 of scans with none | about 30 s | at most 4 s; needs 5 scans of each kind, else the next session |
| Cache hit share after the first scan | 0 % | at least 90 % |
| Scan start to simple alert p50 / p90 | no comparable figure | at most 25 / 30 s |
| Lowest `MemAvailable` | 1,047 MB (2026-12-31) | at least 1.0 GB, v281's own bar; the cache's growth is reported beside it |
| Scan duration with 10 tickers added in session | 3,019.6 s with 23 | within 5 s of the session p50 |

Too few busy scans after release A does not hold back release B, which changes no analysis code. The bar stays open
and is read again in later sessions; a bar that is still waiting never counts as passed.

The "before" p95 is nearest-rank. The goal report interpolates and reads 57.1 s for the same scans; the plan
records the "before" column again with that report. The pass marks do not change.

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

## Panel review

Reviewed at `8f99d76da`. Every finding was accepted.

- staff-engineer, quant-engineer: warming tickers can engage the kill switch (BLOCKING) -- applied: removed before analysis.
- staff-engineer: an Alpaca-miss ticker stays cold for ever (BLOCKING) -- applied: the yfinance file counts.
- staff-engineer, quant-engineer, senior-engineer: a loader in the bot downloads in process and can block the stop monitor (BLOCKING) -- applied: loads in the refresher.
- staff-engineer, senior-engineer: callers of the crawl not named (BLOCKING) -- applied: caller table.
- quant-engineer: scan start to simple alert is not recorded (BLOCKING) -- applied: new event field.
- quant-engineer: baseline figures without a script or window (BLOCKING) -- applied: report script, baseline recorded again, a median difference replaces the fit.
- staff-engineer, quant-engineer, senior-engineer: the derived cache size is undone by `sync_config` (BLOCKING) -- applied: one function, every caller.
- senior-engineer: no test fails when the digest is unused (BLOCKING) -- applied: "digest in use" test.
- quant-engineer, senior-engineer: `strategy` missing from the slim record (BLOCKING) -- applied: explicit field list.
- staff-engineer: memory bar below v281's -- applied: 1.0 GB floor.
- staff-engineer: release order spoils readings -- applied: waits for V281-19, 24 h uptime.
- staff-engineer: the cache hits the same cliff at its ceiling -- applied: stops admitting.
- staff-engineer: a loader shares the scan's core -- applied: refresher.
- staff-engineer, senior-engineer: digest scope, isolation and lock unspecified -- applied.
- staff-engineer: a spot timeout must stay final -- applied.
- staff-engineer: order with v280, and a v273 rule failure, left open -- applied.
- quant-engineer: helper counters double count -- applied: cleared per request.
- quant-engineer: a reused helper keeps spot state -- applied: reset per request.
- quant-engineer: spot frames fetched earlier are older -- applied: today's request order kept.
- quant-engineer: breadth and relative strength change during warm-up -- applied: stated.
- quant-engineer: replay fixtures cannot show parity -- applied: live-path test.
- senior-engineer: health figures and the all-warming case -- applied.
- senior-engineer: existing tests and fakes affected -- applied: listed.
- senior-engineer: other full trade reads -- applied: SHORT and outlook in, two writers named and left alone.
- senior-engineer: helper routing unspecified -- applied: passed explicitly.
- senior-engineer: no complexity headroom at the edit sites -- applied.
