# v260 — Production bug sweep (DST hourly frames, price-source telemetry, Discord delete burst, DB pool, yfinance noise, CI DB tests)

**Version:** ui 1.52.0 · bot 2.20.3
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** senior-engineer, staff-engineer, quant-engineer

## Why

The 2026-12-02 backend brainstorm ("faster scanning, data always fresh,
backups fresh, no rate limiting, fix bugs") read production logs and
telemetry (bot.log + bot.log.1, 2026-11-26 10:55Z .. 2026-12-02 15:19Z,
92 watchlist tickers) and found six defects. This spec fixes them **first**,
before the performance program, for two reasons: two of them blind the
measurements the later specs depend on (B2 telemetry, B6 CI), and the rest
add noise to every baseline.

The program this spec opens, in the order the partner approved
(2026-12-02):

1. **v260 production bug sweep** (this spec)
2. event logging (v245's sub-project D, full spec)
3. fetch path and quote freshness for ~150 tickers (sub-project B):
   measure source and age, one targeted refetch at alert time when stale
4. alert and exit latency: post each alert as soon as its ticker is built;
   Alpaca websocket for open positions, ≤ 10 s exit detection
5. resource guardrails (sub-project C): retention table, soft memory
   limits with an 80 % warning
6. backup resilience: scheduled pull of the VM backup set to the partner's
   PC, staleness warning, monthly automated restore drill

Constraints the partner fixed for the whole program: everything fits the
current VM (2 vCPU / 3.8 GB, bot `cpus: 1.0`); the v245 analysis-cache
switch proceeds on its own track (soak verdict earliest 2026-12-03).

## Evidence

| # | Symptom on production (6 days) | Count |
|---|---|---|
| B1 | `data_store: cached frame for VRT/hourly has an unparseable index: Tz-aware datetime.datetime cannot be converted to datetime64 unless utc=True` (also IREN, VST, SNDK, RIOT, INTC) | 8 tracebacks |
| B2 | telemetry `price_sources` = `{"alpaca": 2, "none": 92}` on a scan whose log says `Live-price fetch complete ... 88/94 ticker(s) resolved` | every scan |
| B3 | `discord.http: We are being rate limited. DELETE .../messages/N` and `discord.gateway: Can't keep up, shard ID None websocket is Ns behind` | 136 and 15 |
| B4 | `market-data layer: cache read/write/budget take failed open (TimeoutError: QueuePool limit of size N overflow N reached ...)` | 8 |
| B5 | `[ERROR] yfinance: ['NOV', 'GD']: YFPricesMissingError('possibly delisted ...')` for live tickers, plus 75 blank `[ERROR] yfinance:` lines | ~110 |
| B6 | CI's DB-backed suites skip (admin-perf on 7e6000e7: 137 passed, 418 skipped; locally 549 passed) | every run |

## Design

### B1: hourly frames that span a DST change

**Root cause.** `swingbot/core/marketdata/data_store.py:366`
(`_normalize_cached`) calls `pd.to_datetime(df.index)` without `utc=True`.
Merges keep the fresh frame's timezone (`data_refresh.py:240-244`,
`data_store.py:473-475`, `:565`), so since the 2026-11-01 DST change one
hourly CSV holds both `-04:00` and `-05:00` rows. `read_csv(parse_dates=True)`
(`:245`) returns an object index of tz-aware datetimes and the plain
`to_datetime` raises. `adjustments.py:49` already names this case ("an
hourly archive spanning a DST change"); only the reader lacks the fix.
Side defect: `adjustments._as_datetime_index` parses with `utc=True` and
then `tz_localize(None)`, which yields naive **UTC**, not the naive
**New York** convention `history_store.py:9` and `providers/base.py:75`
use.

**Fix.**
- One helper, `to_naive_ny(index) -> DatetimeIndex`, in the marketdata
  package: `pd.to_datetime(index, utc=True).tz_convert("America/New_York")
  .tz_localize(None)` when the input carries offsets; an already-naive
  index passes through unchanged (it is New York by convention).
- `_normalize_cached`, `_as_datetime_index` and the write path before
  `atomic_write_csv` all use it, so new files hold one convention.
- `scripts/ops/repair_hourly_tz.py --dry-run | --apply`: lists every cached
  intraday CSV under `market_data/` whose index fails the old parse, and on
  `--apply` rewrites it through the helper, keeping `<file>.bak` beside
  it. Prints counts only.

**No-lookahead note.** Converting to New York wall time is what the rest
of the stack already assumes; bars stay on their own timestamps. The
`_as_datetime_index` change moves affected rows from UTC wall time to New
York wall time, so a reader that was silently using the wrong clock now
lines up. The quant-engineer panel seat checks every consumer of hourly
frames for an implicit UTC assumption.

**Tests.** A fixture CSV spanning 2026-11-01 with mixed `-04:00/-05:00`
offsets loads without warning; write→read round-trips byte-stable; the
09:30 bar before and after the change both read 09:30; an already-naive
file is unchanged; the repair script's dry run on a temp tree lists exactly
the broken files and `--apply` leaves a `.bak` per file.

### B2: price-source telemetry counts cache hits as "none"

**Root cause.** `swingbot/core/scanning/fetch.py:85` labels each price with
`router.last_source(t)`. `_last_source` is written only inside the
router's fetch functions (`router.py:385-386, 504, 545`). Quotes served
from the shared Postgres cache (`data.py:241-260`, `_marked_quotes` →
`layer.get`), from `_stale_batch_fallback` (`data.py:290`), or in a freshly
spawned worker never touch it. So `old_print_rate` and the fallback rate
are computed over almost nothing, and nobody can see how fresh live
prices are.

**Fix.** `_marked_quotes` returns each quote's source taken from the layer
entry (`entry.source` / provider, or the outcome when served from cache),
and `_price_batch_with_sources` uses that map instead of
`router.last_source`. `_PRICE_SOURCE_KEYS` gains `cache` and `stale`
(served by `_stale_batch_fallback`). `old_print_rate` and `fallback_rate`
treat `cache` as neutral (excluded from both numerator and denominator,
since the provider was judged when the entry was written). The admin risk
panel that reads `price_sources` (`admin/api_v1/risk.py:74`) shows the new
buckets.

**Tests.** A layer hit counts as `cache`; a miss answered by Alpaca counts
`alpaca`; a stale fallback counts `stale`; a 92-hit batch no longer reads
`none`; `old_print_rate` over a cache-only scan returns `None`, not `1.0`.

### B3: Discord delete burst and event-loop blocking

**Root cause.** The only Discord delete in the codebase is
`swingbot/commands/scanning/presence.py:243`. `_post_healthcheck`
(`:272-275`) runs on every scan tick (`loops.py:329`) and, at each clock
hour change, awaits `msg.delete()` serially over every healthcheck from the
previous hour, which empties the per-channel delete bucket. Separately,
`trade_log.get_stats()` is a synchronous DB call made on the event loop
(`loops.py:326`, `presence.py:217`), and so is likely `_presence_text()`;
with the GIL already busy from `to_thread` refresh work on a 2-vCPU box,
these stall the gateway heartbeat ("Can't keep up").

**Fix.**
- Healthcheck: keep **one** message per clock hour and edit it in place on
  each tick; when the hour changes, post a new one and delete at most one
  old message per tick (the previous hour's), never a loop of deletes.
  Message ids persist where the current list lives, so a restart neither
  loses nor duplicates them.
- Every synchronous store or DB read reached from an `async def` in
  `presence.py` and the scan-loop tick goes through `asyncio.to_thread`.

**Tests.** A fake channel across a simulated hour change sees ≤ 1 delete
per tick and exactly one live healthcheck per hour; a restart mid-hour
edits the existing message; `get_stats` and the presence read are called
via `to_thread` (patched), never directly on the loop.

**Not claimed.** Moving these calls off the loop removes the blocking we
can see; it does not promise zero "Can't keep up" warnings while the bot
runs at ~87 % of its CPU cap. The production check below asks for a drop
(15 → ≤ 2 per 6 days), and spec 3/the v245 switch remove the CPU pressure.

### B4: market-data DB pool too small for its callers

**Root cause.** `swingbot/core/db/side_engine.py:43-47` sizes the side pool
`(1, 1)` in the bot and admin processes and `(1, 0)` in workers, with
`pool_timeout` = `MARKETDATA_PG_TIMEOUT_MS` (250 ms, `config.py:891-892`).
Connections are autocommit and short, but about ten concurrent users
compete for them: router `_pool` (4) and `_quote_pool` (2)
(`router.py:34-42`), `refresh_all` and other `to_thread` callers,
`yf_safe._take_yf_token`, `counters.flush`, `tape`, `yf_backoff`,
`layer.lease`. A wait past 250 ms fails open by design: the cache is
skipped and a budget take passes unchecked, which is how a rate-limit
budget can quietly leak.

**Fix.**
- Pool sizes move into `swingbot/config.py` (schema, hot-reload-safe read
  at engine creation): bot `(2, 3)`, admin `(1, 1)`, workers `(1, 1)`.
- `pool_timeout` becomes its own key, default 1000 ms, separate from the
  250 ms statement timeout: a short queue wait is cheaper than failing
  open.
- A startup check sums the configured maxima across the three containers
  plus the main engines and logs a WARNING if it exceeds 80 % of Postgres
  `max_connections` (read once with `SHOW max_connections`).

**Tests.** Config keys parse with defaults and bounds; the engine is built
with them; ten threads doing a cache read each through the side pool all
succeed with no fail-open inside the timeout; the budget check warns when
the sum is over 80 %.

### B5: yfinance one-minute fallback outside the session

**Root cause.** `data.py:418` (`_yf_download_quotes`) and `data.py:440`
fetch `period="1d", interval="1m", prepost=True` as the fallback for
tickers Alpaca left unpriced or answered with an old print. Outside the
extended session yfinance returns nothing and logs
`YFPricesMissingError('possibly delisted')` itself; the blank `[ERROR]
yfinance:` lines are its failed-downloads summary, which begins with a
newline. The only effect on results is a missing fallback price (the scan
already uses the daily close), but each call spends yfinance budget and
the errors bury real ones.

**Fix.**
- Skip the 1m fallback when the US extended session (04:00–20:00 New York,
  weekdays, exchange holidays excluded via the existing calendar helper)
  is closed; the daily close path is unchanged.
- Set the `yfinance` logger to `CRITICAL` at logging setup and record each
  miss **once** in our own log: `yfinance fallback: no 1m data for
  <tickers> (<period>, session=<open|closed>)` at INFO.

**Tests.** Off-session the downloader is not called; in session it is; a
yfinance miss produces exactly one INFO line from us and nothing at ERROR.

### B6: CI skips every DB-backed test

**Root cause.** `.github/workflows/deploy.yml:60-68` starts the `db-test`
service on `55432:5432`, but nothing in `.github/` sets
`TEST_DATABASE_URL`. `scripts/dev/swing_db.py:26` assumes CI sets it; with
no `.env`, `local_url` (`:63-68`) returns `FALLBACK_URL` on port 56789
(`:24`, `:27`), which `tests/db/conftest.py:27` and `testrun.py:67` use, so
every DB test skips and CI reports green.

**Fix.**
- Every CI job that runs a suite reaching Postgres sets
  `TEST_DATABASE_URL` to the service on port 55432.
- A guard in the CI test step fails the job when a suite listed as
  DB-backed in `tests/suites.toml` reports more than 5 % of its tests
  skipped for a database reason (skip reason contains the DB-unavailable
  marker the conftest already uses).
- Tests this newly exposes as failing are fixed inside this spec, each in
  its own commit, with the cause named in the commit message. A test that
  is wrong (not the code) is corrected, never deleted or skipped.

**Tests.** The guard is unit-tested on a sample pytest JSON report (skips
over and under 5 %); the first CI run after the change is the real proof
(DB suites report passes).

## Out of scope

- The scan watchdog STALE alerts (4 in 6 days). They fire when the last
  successful scan is older than 2 × `SCAN_INTERVAL_MINUTES`; scans run
  356 s median / 423 s p90 against a 300 s interval, so they are a symptom
  the performance specs remove, not a defect here.
- `market_data_refresh` hitting its 120 s budget (11 times): spec 3.
- The silver spot-ratio sanity check rejecting XAGUSD (12 times): the
  guard works as designed; whether its band is right belongs to spec 3's
  quote review.
- Docker memory limits, retention: spec 5.

## Rollout

1. One worktree, tasks in this order: **B6** first (so every later fix is
   tested in CI against the database), then B1 (helper, readers, writer,
   repair script), B2, B4, B3, B5. Each fix is its own scoped commit with
   its tests.
2. One release, `bot` patch, deployed with `/deploy`.
3. After the deploy, through `mirror-prod`: `repair_hourly_tz.py --dry-run`
   then `--apply` on the VM; the script is already committed, so the only
   thing to mirror is the run's result in `## Results`.

## Verification on production (after one full session, read-only)

| Check | Pass |
|---|---|
| `unparseable index` warnings | 0 |
| `price_sources` | mostly `cache` / `alpaca`; `none` within ±2 of the live-price misses the log reports |
| `discord.http` DELETE 429s | 0 |
| `discord.gateway` "Can't keep up" | ≤ 2 per 6 days (was 15) |
| `QueuePool limit` fail-opens | 0 |
| `YFPricesMissingError` lines outside the extended session | 0 |
| CI | DB-backed suites report passes, skip guard green |

Results, with the commands used, go into `## Results` below.

## Testing

Each section names its tests. All new tests join the existing suites that
own the touched modules (`tests/suites.toml`); no new `tests/` directory is
expected. DB-backed tests run locally against the shared `swing-db`
container after `/replicate-prod-db`, until B6 lands and CI runs them too.

## Results

_Filled after the production check._
