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

**The convention is UTC (panel, 2026-12-02).** The root `market_data/`
intraday cache is a UTC store: Alpaca-written files hold `+00:00` rows (the
local cache: `2026-11-30 14:30:00+00:00`), and its consumers assume it --
`session_expiry._et_index` (`session_expiry.py:63-67`, "the hourly cache is
written in UTC"), `mfe_mae._naive_index` (`mfe_mae.py:91-95`), and
`adjustments._as_datetime_index` (`adjustments.py:49-58`, naive UTC when
`like` is naive). The naive-New-York convention of `history_store.py:9` and
`providers/base.py:75` belongs to the separate v162 history store under
`data/market_data/`, not to this cache. The defect is that yfinance-written
frames reach this cache in New York offsets (`-04:00`/`-05:00`) and the
merges keep them, so one file mixes clocks.

**Fix.**
- One helper, `to_utc_index(index) -> DatetimeIndex` (tz-aware UTC), and
  its naive twin `to_naive_utc(index)`, in `swingbot/core/marketdata/`:
  `pd.to_datetime(index, utc=True)` for any input carrying offsets,
  object-dtype mixed-offset indexes included; a naive input passes through
  as UTC (the cache's convention). When `like` is tz-aware,
  `_as_datetime_index` keeps returning `like`'s timezone (unchanged).
- Every path that writes an intraday file to this cache converts through
  `to_utc_index` just before `atomic_write_csv` (`data_store.py:218`) -- the three
  merge paths (`data_refresh.py:240-244`, `data_store.py:473-475`, `:565`)
  and `save_to_disk` -- so a file holds `+00:00` rows only. The two copies
  of `_align_tz` (`data_store.py:484`, `data_refresh.py:150-162`) collapse
  into one that converts both frames to UTC before the union (instead of
  `tz_localize(None)`, which keeps each frame's own wall time); no third copy.
- Readers: `_normalize_cached` (`data_store.py:366`) and raw
  `load_from_disk` (`data_store.py:240-245`, read directly by
  `session_expiry` via `plan_manager.py:453` and by `mfe_mae`) both parse
  through the helper, so a not-yet-repaired mixed file reads correctly
  rather than raising or returning an object index.
- `scripts/ops/repair_hourly_tz.py --dry-run | --apply`: lists every cached
  intraday CSV under `market_data/` that is not uniformly UTC -- an index
  that fails the plain parse, **or** one that parses but carries non-zero
  offsets -- and on `--apply` rewrites it through the helper, keeping
  `<file>.bak` beside it. Prints counts only. The cache glob and the
  freshness scan already match `*.csv` only; a test pins that `.bak` files
  are ignored. The `.bak` files are deleted by the same script's
  `--purge-bak` once the production check below passes (owner: this plan's
  final task).

**Consumers checked (each gets a test on a mixed-offset fixture).**

| Consumer | Reads | Assumes | After the fix |
|---|---|---|---|
| `session_expiry._et_index` / `hourly_session_bar` | raw `load_from_disk` via `plan_manager.py:453` | naive = UTC | unchanged; RTH mask still lands on 09:30-16:00 ET |
| `mfe_mae._naive_index` | raw frame | tz-aware → naive UTC | unchanged |
| `adjustments._as_datetime_index` | merge input | naive UTC | unchanged |
| `analyze.py:452`, `telemetry.py:112`, `daily_delta.py:190` | `_normalize_cached` | naive, clock-agnostic (daily resample / last bar) | the plan's brief confirms each; any that compares to an ET wall time converts explicitly |

**No-lookahead note.** Bars keep their own instants; only the stored
offset changes for yfinance-sourced rows. Converting a `-05:00` row to UTC
moves no bar across a session boundary.

**Rollback.** The previous image reads a uniform-UTC file the way it reads
an Alpaca-written one today (`+00:00` parses with plain `to_datetime`), so
rolling back the code needs no file step; the `.bak` files are a second
line only for a bad `--apply`.

**Tests.** A fixture CSV spanning 2026-11-01 with mixed `-04:00/-05:00`
offsets loads through `_normalize_cached` and `load_from_disk` without
warning; a merge of a naive-UTC `existing` with a tz-aware New-York `fresh`
interleaves nothing (one row per instant); write→read round-trips
byte-stable; the 09:30 ET bar before and after the change both map to
09:30 ET through `session_expiry._et_index`; an already-UTC file is
unchanged; reverting the `utc=True` makes the DST fixture fail; the repair
dry run on a temp tree lists exactly the mixed files (unparseable and
parseable-but-offset alike) and `--apply` leaves a `.bak` per file.

### B2: price-source telemetry counts cache hits as "none"

**Root cause.** `swingbot/core/scanning/fetch.py:85` labels each price with
`router.last_source(t)`. `_last_source` is written only inside the
router's fetch functions (`router.py:385-386, 504, 545`). Quotes served
from the shared Postgres cache (`data.py:241-260`, `_marked_quotes` →
`layer.get`), from `_stale_batch_fallback` (`data.py:290`), or in a freshly
spawned worker never touch it. So `old_print_rate` and the fallback rate
are computed over almost nothing, and nobody can see how fresh live
prices are.

**Fix.** The label comes from the layer `Entry` (`shared/kinds.py:90`:
`source`, `outcome`): an entry whose `outcome` is not `"fetched"`
(`layer.py:171`) was served without a fetch and is labelled `cache`; a
fetched entry keeps `router.last_source(t)` (set in this process by that
fetch, so it still tells Alpaca from a yfinance fallback or old print).
`_marked_quotes` gains a sibling, `_quote_sources(entries)`, rather than
changing its `(QuoteDetail, fresh)` return, so its other callers
(`data.py:278-290, 367, 478`) are untouched. `_price_batch_layer` reports
`stale` for tickers answered by `_stale_batch_fallback` (`data.py:290`).
The map travels back from the worker inside the existing `sources` dict
that `_price_batch_with_sources` (`fetch.py:76-87`, the one call site --
it *is* the worker body) already returns beside `__counts__`, so nothing
new crosses the process boundary. `_PRICE_SOURCE_KEYS` gains `cache` and
`stale`; `none` then means "no price at all".

**Rates are unchanged by construction.** `fallback_rate` and
`old_print_rate` (`telemetry.py:64-90`) sum only `alpaca`,
`yfinance-fallback` and `yfinance-old-print`; cache hits were counted as
`none` before and as `cache` after, in neither term. So the Risk page's
pooled rate (`admin/api_v1/risk.py:72-75`) does not shift when old and new
telemetry rows mix in its window; the page lists the two new buckets
beside the existing ones.

**Tests.** A layer hit counts as `cache`; a miss answered by Alpaca counts
`alpaca`; a stale fallback counts `stale`; a 92-hit batch no longer reads
`none`; the only `none` is a ticker with no price; `old_print_rate` over a
cache-only scan returns `None`; the worker path (`_price_batch_with_sources`
→ `_record_price_sources`) carries `cache`/`stale` through
`_merge_worker_counts` intact.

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
  Today the list is in memory only (`presence.py:255-276`, module globals).
  **No new store:** on the first tick after a start, the bot reads the
  channel's recent history (`limit=25`, its own messages carrying the
  healthcheck marker), adopts the newest as this hour's message if it
  belongs to the current hour, and queues the rest for the one-per-tick
  delete. A restart therefore neither duplicates nor orphans them, with no
  schema change.
- Every synchronous store or DB read reached from an `async def` goes
  through `asyncio.to_thread`: `presence.py`, the scan-loop tick, and
  **every `side_connection` caller reachable from the event loop**
  (`commands/scanning/ops_watch.py:356,410`, `admin/events/broker.py`,
  `shared/counters.py` and any other the plan's brief finds with
  `git grep -n side_connection`), since B4 lengthens the pool wait.
- `_post_healthcheck` and the tick stay under complexity 15: the adopt,
  edit and delete steps are named helpers.

**Tests.** A fake channel across a simulated hour change sees ≤ 1 delete
per tick and exactly one live healthcheck per hour; a restart mid-hour
with a fake history adopts the existing message and edits it; leftover
healthchecks from before the restart are deleted one per tick; `get_stats`,
the presence read and each audited `side_connection` caller are called via
`to_thread` (patched), never directly on the loop.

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
- **Process role.** `pool_limits()` today can only tell a parent from a
  spawned worker (`multiprocessing.parent_process()`, `side_engine.py:45`).
  `docker-compose.yml` gains `SWINGBOT_CONTAINER=bot|admin|refresher` on
  each service (`:122, :183, :256`); a spawned worker is still detected by
  `parent_process()`. Unset (dev, tests) means `bot`. It is a compose-level
  identity, not an `.env` key, so it is a deliberate exception to "config
  comes from `config.py`": `config.py` exposes it read-only as
  `PROCESS_ROLE` so nothing else reads `os.environ`. v261 reuses it.
- Pool sizes move into `swingbot/config.py` (schema): bot `(2, 3)`, admin
  `(1, 3)` (gunicorn runs 16 threads, `deploy/gunicorn.conf.py:20,24`),
  refresher `(1, 1)`, workers `(1, 1)`. The engine is built once
  (`side_engine.py:43-47`), so these keys are **restart-only**, documented
  as such in the schema; SIGHUP does not resize a live pool.
- `pool_timeout` becomes its own key, default 1000 ms, separate from the
  250 ms statement timeout: a short queue wait is cheaper than failing
  open. This reverses `side_engine.py:62`'s "fails open, never queues"
  on purpose; the B3 audit is what makes it safe, since no event-loop
  caller waits on the pool after it.
- A startup check, run by the `bot` role only, sums the configured maxima
  for every role (all three containers read the same `.env`, an assumption
  the check's log line states) times their process counts (scan workers
  from config, admin's one gunicorn worker) plus the main engines, and logs
  a WARNING if it exceeds 80 % of Postgres `max_connections`. The
  `SHOW max_connections` read is an injected callable.

**Tests.** Config keys parse with defaults and bounds; each role builds its
engine with its own sizes; an unset role means `bot`; ten threads doing a
cache read each through the side pool all succeed with no fail-open inside
the timeout; the budget check, with a fake `max_connections`, warns over
80 % and stays quiet under it.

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
  weekdays; holidays and early closes from `nyse_calendar()`,
  `swingbot/core/market/session.py:275`, the after-hours session ending
  17:00 on an early-close day) is closed; the daily close path is
  unchanged. Side effect, named: after hours the scan's `old_print_rate`
  falls, because fewer old prints are re-asked; it is display only and no
  lookahead is involved (the fallback can only use bars already printed).
- A `logging.Filter` on the `yfinance` logger drops exactly two message
  shapes -- `possibly delisted` and the blank failed-downloads summary --
  and lets every other yfinance error through (rate limits included), so
  daily downloads and `yf_safe` keep their visibility. We record each miss
  **once** in our own log: `yfinance fallback: no 1m data for <tickers>
  (<period>, session=<open|closed>)` at INFO, from a helper called by
  `_yf_download_quotes`, which stays under complexity 15.

**Tests.** Off-session the downloader is not called; in session it is; an
early-close afternoon after 17:00 counts as closed; a yfinance miss
produces exactly one INFO line from us and nothing at ERROR; any other
yfinance ERROR record still passes the filter.

### B6: CI skips every DB-backed test

**Root cause.** `.github/workflows/deploy.yml:60-68` starts the `db-test`
service on `55432:5432`, but nothing in `.github/` sets
`TEST_DATABASE_URL`. `scripts/dev/swing_db.py:26` assumes CI sets it; with
no `.env`, `local_url` (`:63-68`) returns `FALLBACK_URL` on port 56789
(`:24`, `:27`), which `tests/db/conftest.py:27` and `testrun.py:67` use, so
every DB test skips and CI reports green.

**Fix.**
- The per-suite test job CI builds from `tests/suites.toml` sets
  `TEST_DATABASE_URL` to the service on port 55432. Every suite gets it:
  the workflow already treats every suite as needing the database
  (`deploy.yml:59`), so no new `suites.toml` key is added. The plan's brief
  lists every workflow job that runs pytest; the grep today finds only
  `deploy.yml`.
- A guard in the CI test step fails the job when a suite reports more than
  5 % of its tests skipped for a database reason. Skip reasons come from
  pytest's built-in `--junitxml` report (no new dependency); a database
  skip is one whose message contains `test database unreachable`
  (`tests/db/conftest.py:97-100`).
- Tests this newly exposes as failing are fixed on the plan's branch, each
  in its own commit, with the cause named in the commit message; a test
  that is wrong (not the code) is corrected, never deleted or skipped.
  **Main never goes red for this:** the branch merges only once its own CI
  run is green, so deploys and the v245 soak track are not gated on the
  cleanup. **Bound:** if the exposed failures exceed 15, or any needs a
  design decision, the plan stops and asks the partner whether to split
  them into a follow-up plan before B1-B5 proceed.

**Tests.** The guard is unit-tested on sample JUnit XML reports (database
skips over and under 5 %, and non-database skips that never count); the
branch's first CI run is the real proof (DB suites report passes).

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
   thing to mirror is the run's result in `## Results`. Once the
   production check passes, `--purge-bak` removes the `.bak` files.
4. Rollback: the previous image via `scripts/ops/rollback_to.sh`. It reads
   uniform-UTC files as it reads Alpaca-written ones today, the
   `SWINGBOT_CONTAINER` compose line is inert to it, and the new config
   keys are ignored; no data step is needed.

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

Checked 2026-12-10 07:27 UTC, read-only, on the Hetzner VM.

- **Release:** `bot` version pending close-out. `DEPLOY_AT` = `2026-12-09T11:21:26+00:00` (CI run 48289747503, merge `dbc03177a`). The VM has since moved to `3f196e897` (run 48412927654), which contains it.
- **V261-1 gate:** passed. `PROCESS_ROLE` and the three `SWINGBOT_CONTAINER` lines were on `main`.
- **Connection budget:** INFO, `Postgres connection budget 45 within 80% of max_connections 100` at both bot starts since the release.
- **Hourly repair:** `repair_hourly_tz.py --dry-run` reported `non-UTC intraday files: 0`, so `--apply` and `--purge-bak` were **not run** (no `.csv.bak` exists). A direct scan agrees: hourly 99, 15min 92, 5min 92 files, all `+00:00`, none `-04:00`/`-05:00`. The release's writers store UTC on every merge.
- **Window:** log lines from `2026-12-09 11:21:21` to the check. This is not one whole session: Dec 9 pre-market before 06:21 ET ran on the old release. Regular and after hours are fully covered.

| Check | Measured | Verdict |
|---|---|---|
| `unparseable index` | 0 (log count) | pass |
| `price_sources`, 133 scans | `cache` 5506, `alpaca` 2490, `yfinance-old-print` 3628, `yfinance-fallback` 13, `stale` 0, `none` 865 | pass: `cache` + `alpaca` are 64% |
| `none` against live-price misses | 133 of 133 scans within ±2, each paired to a log line within 150 s | pass |
| `discord DELETE 429` | 0 | pass |
| `gateway cannot keep up` | 0 (re-checked 2026-12-15 16:19 UTC, all `bot.log*` since `2026-12-09 11:21:21`; limit was 2) | pass |
| `QueuePool limit` | 0 | pass |
| `possibly delisted` / `YFPricesMissingError` | 0 / 0; off-session skip line seen 6 times | pass |
| CI | run 48289747503 green, DB skip guard steps print `db_skips=0` | pass |

**Open:** none. The six-day gateway re-check passed (0 `keep up, shard` lines, limit 2).

## Panel review

Panel 2026-12-02 (senior-engineer, staff-engineer, quant-engineer). The
quant-engineer's four BLOCKING findings changed B1's convention from naive
New York to UTC after checking the cache's actual files and consumers.

- quant-engineer (BLOCKING): hourly consumers assume naive = UTC (`session_expiry.py:63-67`, `mfe_mae.py:91-95`); a naive-NY rewrite shifts plan-expiry RTH masks -- applied: convention is UTC (the cache's real convention; naive NY belongs to the v162 history store), consumer table added
- quant-engineer (BLOCKING): raw `load_from_disk` (`data_store.py:240-245`) read by `session_expiry`/`mfe_mae` was not fixed -- applied: it parses through the helper
- quant-engineer (BLOCKING): three merge paths and two `_align_tz` copies keep each frame's wall time -- applied: convert at every write, one `_align_tz` converting to UTC, mixed-convention merge test
- quant-engineer (BLOCKING): `cache` label needs a served-from-cache signal that may not exist; rate denominators -- applied: `Entry.outcome` (`kinds.py:90`, `layer.py:171`) exists and is used; rates shown unchanged by construction (`telemetry.py:64-90` sum only explicit keys)
- senior-engineer + staff-engineer: healthcheck ids are in memory only, "persist" has no home -- applied: adopt from channel history on start, no new store
- senior-engineer: B2 worker path at `fetch.py:~86` is a second site -- rejected: `_price_batch_with_sources` *is* the worker body and `fetch.py:85` its only labelling line; worker-path test added
- senior-engineer + staff-engineer: pool sizes not hot-reloadable; `pool_limits()` can't tell bot/admin/refresher; refresher unsized -- applied: `SWINGBOT_CONTAINER` role, refresher size, restart-only keys
- senior-engineer + staff-engineer: startup sum sees only own config; needs process counts; injectable `SHOW` -- applied
- staff-engineer: 1000 ms `pool_timeout` reverses fail-open and blocks event-loop `side_connection` callers -- applied: B3 audit widened to every loop-reachable caller, reversal named
- senior-engineer: pin `adjustments.py` behaviour, mutation check, mixed-offset object index -- applied (tests)
- quant-engineer: `_as_datetime_index` output when `like` is tz-aware -- applied: unchanged, stays in `like`'s tz
- quant-engineer: repair must also catch parseable-but-offset files; `.bak` excluded from globs -- applied
- senior-engineer + staff-engineer: global `yfinance` CRITICAL hides real errors -- applied: narrow filter for two message shapes
- quant-engineer: name the calendar helper, early closes, `old_print_rate` side effect -- applied
- senior-engineer + staff-engineer: no DB-backed flag in `suites.toml`, no JSON-report dependency, cite the skip marker, enumerate CI jobs -- applied: every suite, `--junitxml`, marker cited
- senior-engineer + staff-engineer: exposed-failure fixes unbounded and would turn main red -- applied: fixed on branch before merge, stop-and-ask above 15
- staff-engineer: no rollback for B1, `.bak` owner -- applied: rollback step, `--purge-bak`
- staff-engineer: Risk page pools old and new telemetry rows -- applied: shown inert (neither bucket is in the formula)
- quant-engineer: test that the only `none` is a priceless ticker; `_marked_quotes` callers; stale across process -- applied: sibling helper, existing `sources` dict
- senior-engineer: cap `_post_healthcheck` / tick complexity -- applied

### Pre-close-out panel 2026-12-15 (senior-engineer, staff-engineer, quant-engineer)

0 BLOCKING, 14 ADVISORY, no lookahead found. Carried, not applied (the work is merged and live; none changes a verdict):

- senior-engineer: `_yf_batch_prices` docstring still says "unchanged" though B5 gate now applies (`data.py:556`); B5 gate also skips 24h crypto/futures tickers (`data.py:455-508`); duplicate `_yf_session_closed` guard; `side_engine` reads `_main_engine` private pool constants; `_utc_intraday` swallow is unlogged for raw `load_from_disk` callers; `_batch_labels` is thread-local -- rejected for now: no behaviour defect
- staff-engineer: `ci_skip_guard.py:13,41` 5% share lets a small DB-test suite skip all and pass; SIGHUP engine rebuild picks up edited pool sizes (`side_engine.py:126,131`); no pool-wait signal for the 1000 ms queue (`side_engine.py:140-143`); `repair_hourly_tz.py` found 0 files and was never applied -- keep as the documented re-run tool until a yfinance-written backfill is ruled out
- quant-engineer: naive intraday trusted as UTC with no guard (`data_store.py:257-258`); `async_shadow._naive_ny` assumes naive = New York (`async_shadow.py:65-85`); `intraday_confirms` groups by UTC date (`factors.py:108-115`); `mfe_mae.py:135-136` end bound includes the bar open at close (pre-existing)
