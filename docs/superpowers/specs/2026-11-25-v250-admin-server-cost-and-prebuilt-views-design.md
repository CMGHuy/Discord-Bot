# v250 — Admin server: cut per-request cost, then exact prebuilt views

**Version:** ui 1.49.0 · bot 2.19.10
**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Panel:** staff-engineer, quant-engineer, senior-engineer

`Edge: none (integrity)`: no entry, exit, stop, sizing or alert rule changes,
and no figure changes meaning. `Bump: bot patch`: the admin API answers the
same bodies faster; the one visible difference is the confidence bands of
variance-band and cancel-precision being re-drawn once (see Design A3). The
SPA is untouched.

Panel: the infra default (staff-engineer, quant-engineer) plus
senior-engineer for the request-path refactors. quant-engineer covers the
resampling rewrite and reproducibility.

## Why

Brainstorm with the partner, 2026-11-25 (same session as v249). The partner's
pains: the same data on many pages, slow pages, a painful phone. v249 (client
data layer) was specified first, then the production baseline in v249 §
Baseline showed first loads are **server-bound**: `/analytics/performance`
20.8 s median, `variance-band` 17.2 s, `cancel-precision` 17.1 s,
`override-fidelity` 13.9 s, `equity-curve` 12.3 s, `by-dimension` 7.0 s,
`/equity/candles` 6.7 s, `/dashboard` 5.8 s (p90 14.6 s) and polled 5–6 times
a minute; bodies are 1–32 KB. The partner then put **this spec before
v249**.

Partner decisions (2026-11-25):

- Figures stay **exact**: a stored answer is reused only while the data it
  was built from is unchanged, and the server **rebuilds the common views
  right after a change**, so the next view is usually already fast.
- Build order: **cost fixes first, then refresher-built views**.
- Faster resampling may re-draw the confidence bands once (third-decimal
  shifts); means, ExpR and win rate must not change.

### Where the time goes (read-only code survey, 2026-11-25)

Mostly Python CPU on the single gunicorn worker's GIL
(`deploy/gunicorn.conf.py`: one worker, 16 threads), not the database:

1. **No read memo on the slow routes.** `@read_scope` is on six views only
   (`/dashboard`, `/trades`, `/live`, the three calendar views —
   `tests/admin_perf/test_read_scope_routes.py`). `store_snapshot.read`
   requires an active read memo (`core/infra/store_snapshot.py`), so every
   `TradeLog._all()` / `PlanStore` call on an analytics route re-loads and
   re-parses the whole table. v205 measured ~1 ms per trade and ~3 ms per
   plan. `performance_body` (`core/analytics/page_bodies.py`) loads the trade
   table about **8 times** per request (`_all_trades`, `weak_summary`,
   `get_stats_by_confidence` ×5, `_closed_tickers`).
2. **10,000-draw bootstraps in pure-Python loops.** `variance_band`
   (10,000 numpy paths plus 200×1,000 nested, per horizon 20 and 50, plus
   `stats.week_cluster_bootstrap`) and `cancel_precision.figure()` (two
   10,000-draw bootstraps per call, called for the headline, baseline, every
   card and every split).
3. **Quadratic plan loads.** `/analytics/by-dimension?dim=strategy` calls
   `_soak_for` per strategy row (`admin/api_v1/analytics.py`), each a full
   `PlanStore().all()`.
4. **No single-flight** on cancel-precision's memo (`api_v1/cancel_precision.py`)
   or any analytics body: concurrent misses each compute, and a page boot
   fires several at once.

### What already exists and is reused

- `admin_snapshots` builders (`core/analytics/admin_snapshots.py`) written by the
  refresher (`refresher/snapshot_job.py`): `analytics.performance:{main,weak,both}`
  and `analytics.equity_curve:*`, rebuilt on cadence, on a trades
  `(count, max(updated_at))` change, or after a scan; compare-and-set writes,
  90 s build budget; read only for the ledger-only scope
  (`admin/api_v1/analytics.py` `default_view_body`). **This is the template
  this spec generalises.**
- `conditional.py` weak ETag/304 (inputs: build, generations, versions, fx
  version, query, Berlin date, principal), used only by `GET /trades`.
- `/risk`'s per-key-lock single-flight TTL (`admin/api_v1/risk.py`): the
  shape for a generic single-flight.
- Change signals: statement-level `pg_notify` triggers (`core/db/events.py`)
  on `trades` (tables trades, plans, starred_plans, manual_close_notify),
  `account`, `journal`; `snapshot_listener` LISTENs on `trades`/`journal`
  and bumps `store_generation`. **Caveat:** the `trades` channel fires on
  every plan requote during a scan and on near-TP snapshot writes
  (`performance.py`), so a key on the generation alone would invalidate
  constantly.

v205's Non-goals ruled out "precomputed payloads in the refresher" because
numbers could drift from the live book. This spec keeps that guarantee a
different way: a stored view is served **only when its fingerprint equals
the live fingerprint**, so it is the same answer the request would compute.

## Goals

1. Each slow route loads each table at most once per request.
2. Cold (no stored view) server time on production, off-hours, median of 3:
   `/analytics/performance` and `/dashboard` under 2 s, every other
   endpoint named in § Why under 4 s. Measured before and after Phase A per
   endpoint (Server-Timing / probe), recorded in this spec. A target, not a
   gate: Phase B proceeds either way, and a miss is recorded with its
   profile.
3. With Phase B, a view whose fingerprint is unchanged is served from storage
   with server time under 200 ms; the Analytics and Dashboard cold page loads
   measured with v249's baseline script reach content in under 1 s.
4. After a change to the closed book, the refresher has rebuilt every
   prebuilt view within 2 minutes (one rebuild per change burst).
5. Means, ExpR, win rate, counts and every non-resampled figure are
   byte-identical before and after; resampled band edges stay within the
   tolerance stated in A3.

## Non-goals

- No client change (v249) and no layout or content change (project 3).
- No change to `/risk`, `/live`, `/trades` or the calendar routes beyond
  Phase A's read memo where missing.
- No new infrastructure (no Redis, no second admin worker).
- Live figures — open P&L, `market_meta`, today's FX, `/risk` — are never
  prebuilt; they are computed per request and laid over the stored part.

## Anti-goals

- **A stored answer that differs from what the request would compute.** The
  fingerprint must change whenever any input of the view changes; a view
  whose inputs the fingerprint does not cover is not prebuilt.
- **Rebuild storms.** A scan's requote churn must not trigger rebuilds; a
  burst of closes triggers one rebuild after it settles.
- **Rebuilds starving the scan.** The refresher's rebuild runs at low
  priority within its existing build budget and never blocks the bot.

## Design

# Phase A — cut the per-request cost

### A1. One load per request

Every analytics route, `/equity/candles`, `cancel-precision`,
`override-fidelity`, `variance-band` and `by-dimension` gains `@read_scope`,
and `tests/admin_perf/test_read_scope_routes.py` pins the full list. A
route-coverage test fails any new `/analytics/*` GET without it.

### A2. No per-strategy plan reload

`_soak_for` takes the plan list loaded once by the handler (or reads it
through the request memo); the by-dimension strategy view loads plans once.
Test: a counting fake `PlanStore` sees one load for N strategies.

### A3. Vectorised resampling, fixed seed

`stats.week_cluster_bootstrap`, `variance_band`'s nested paths and
`cancel_precision`'s bootstrap are rewritten with numpy (`Generator` with a
fixed seed per call site), producing reproducible results run to run.
Tolerance test on a frozen fixture book: every band edge within
`max(0.01 R, 2 % of the band width)` of the pre-change value. "Point
estimates byte-identical" means the **sample** statistics computed from the
trades (mean, median, ExpR, win rate), not bootstrap medians, which move with
the draws. If a band misses the tolerance, raise that call site's draw count
(at most 4×, still far faster than the loop); if it still misses, keep the
old loop for that call site and record why. The release note says the bands
were re-drawn once.

### A4. Single-flight

A small generic single-flight (generalised from `/risk`'s per-key lock) wraps
every analytics body build and cancel-precision's memo: concurrent requests
for the same key wait for one build.

### A5. Profile before and after

Before A1–A4 land, a per-endpoint server-time profile is taken on production
off-hours (read-only, through `scripts/ops/ssh-hetzner.sh`) and recorded
here; it is re-taken after Phase A. This closes v206's unbuilt "Plan 4:
analytics outliers, profiling first" for the endpoints in § Why.

# Phase B — exact prebuilt views

### B1. Fingerprints

A fingerprint is a short hash over exactly the inputs of a view:

- **closed book**: for trades whose status is not open, a hash of
  `(id, status, closed_at, exit fields, R, P&L, ledger fields)` computed in
  SQL (e.g. `md5(string_agg(... ORDER BY id))`), plus `count`. Scan
  requotes of open plans do not change it. `updated_at` alone is not used
  (V218-1: a commit can land under an older stamp). *Superseded by § B7.15:
  per row, the id and Postgres row version (`xmin`), not the row's fields.*
- **terminal plans**: the same over the plan columns a view reads, for
  plans in a terminal state (cancelled, closed, expired) only. Scan requotes
  rewrite live plans and must not change it. A view that needs live plans is
  not prebuilt (see B2). *Terminal rows: superseded by § B7.15 (id and row
  version per row).*
- **journal**: `count` plus a hash over journal entry ids and their edited
  fields, for exit-quality. *Superseded by § B7.15: id and row version per
  row.*
- **account & config**: a hash of `base_balance` and of each config
  threshold a view reads, for views that read them.
- **fx**: `fx_daily` version, for views converting currency.
- **daily bars**: a new signature built from the bar files' names and
  mtimes on the shared mount (`daily_delta.read_daily` has no memo key
  today), so a new bar day rebuilds cancel-precision. It replaces that
  memo's UTC-hour component.
- **scope**: the resolved `BookScope` and, for relative presets
  (30d/90d/ytd), the Berlin date.

**Clock-dependent fields.** A body field that depends on the clock rather
than the inputs (`generated_at`, an `asof`) is either moved into the live
overlay or, for `generated_at`, set to the stored row's build time, which
is the honest time the figures were computed. The B3 byte-equality test
compares bodies with `generated_at` alone excluded.

**Open-state fields.** `performance_body`'s `totals.open` and the
Dashboard's lifecycle counts (PENDING/ACTIVE/PARTIAL) are open state. They
move into the live overlay, computed per request from the request-memoised
load (cheap counts), never stored.

**Amended after the V250-11 task review (2026-11-30), § B7.14 overrides the
list above, and after the final review (2026-12-01), § B7.15 overrides the
closed-book, terminal-plans and journal items:** open trades get their own narrow fingerprint, `fx` also
carries the account currency and every FX column a lookup reads, and
projections merge like the stores read.

Each view declares which fingerprints it depends on; a test per view
asserts that mutating each declared input changes the key and that mutating
an undeclared input does not change the body (the coverage check behind the
first anti-goal). The live fingerprint is computed once per request inside
the read scope (one cheap SQL query each).

### B2. What the refresher prebuilds

Generalising `admin_snapshots.builders`:

- `analytics.performance` and `analytics.equity_curve` for ledger
  `main`/`weak`/`both` × scope `all`/`30d`/`90d`/`ytd`;
- `analytics.by-dimension` for `strategy`, `horizon`, `direction`, `dow`,
  plus `heat-grid` and `strategies`, at the default scope;
- `variance-band`, `cancel-precision`, `calibration`, `exit-quality`;
- the Dashboard's ledger blocks: stats, extended stats, realized, R
  multiples, 30-day equity (lifecycle counts are live overlay, B1).

**Not prebuilt** (inputs outside B1, or live plans): `partials` (its scope
can include live plans) and `override-fidelity` (reads `override_io` inputs,
the verdict table and an `asof`). Both keep Phase A's request path with
single-flight; if their after-Phase-A profile misses Goal 2, a follow-up
adds their fingerprints. (Author's call after the builder check.)

**Trigger: polling, no new LISTEN.** The refresher has no LISTEN connection
today (`refresher/snapshot_job.py` polls `count(*), max(updated_at)` each
cycle). It keeps polling, but polls the B1 fingerprints instead, every
cycle; a changed fingerprint rebuilds the views that depend on it. Polling
is enough for Goal 4 (rebuilt within 2 minutes) as long as the cycle is at
most ~60 s; the plan verifies the production cycle length and, if longer,
adds a fingerprint poll at that cadence. A burst of closes inside one cycle
rebuilds once. The existing cadence stays as a safety net. Each row stores
its fingerprint; writes stay compare-and-set.

### B3. How the admin reads

For a request whose scope matches a prebuilt key: compute the live
fingerprint; if it equals the stored row's, serve the stored body (plus any
live overlay); otherwise compute on request (Phase A path, single-flight)
and return that. A miss is counted in the existing probe so a view that keeps
missing is visible. The Dashboard composes its stored ledger blocks with
per-request open P&L, `market_meta` and today's FX.

### B4. 304 replies

`conditional.py` covers the prebuilt routes, with the view's fingerprint in
place of the generation inputs, so a browser re-request of an unchanged view
gets a 304. (v249's background refreshes rely on this.) Routes with a live
overlay (Dashboard) include the overlay's inputs (quote cache version, FX)
in the tag, or are excluded — builder's call, documented per route.
The performance and equity-curve routes, whose body carries `market_meta.as_of`
(the oldest FX pair-file date, which no fingerprint covers), also hash that exact
value: it is computed once per request from the tickers the body uses (the live
row's on a hit, the closed book's otherwise), and the body carries the same value
(final fix wave F3).

### B5. Equity candles

`/equity/candles` memoises its candle build keyed on
`(max(equity_samples.id), tf, basis, limit, before)`; `as_of` and
`fill_flat(now)` are applied per request after the memo. `equity_samples`
has no NOTIFY trigger; the `max(id)` read is the key.

### B6. Rules added by the panel review

These rules override B1–B5 where they differ.

**Storage and ownership**
- The fingerprint is stored **inside the existing `admin_snapshots.inputs`
  JSONB** (`core/db/schema.py`), under a `fingerprint` key. No new column,
  no Alembic revision, nothing to order on rollback. (staff-engineer 1,
  BLOCKING)
- The fingerprint functions and the view registry (key → builder, declared
  inputs) live in `swingbot/core/analytics/` beside `admin_snapshots.py`.
  Both `refresher/snapshot_job.py` and `admin/api_v1` import them from
  there; nothing in `core` imports `admin` or `refresher`.

**Fingerprint inputs**
- The **trades** fingerprint hashes the whole `doc` of every trade whose
  status is neither PENDING nor ACTIVE (closed, cancelled and PARTIAL), not
  a hand-picked field list. *The status set is corrected by § B7.1 and the
  whole-`doc` hash replaced by each row's id and row version by § B7.15;
  the reasoning "never a hand-picked field list" still holds, since a row
  version covers every field.* PARTIAL is included because the Dashboard's
  realized block counts partial exits. The plan first measures whether
  PARTIAL docs churn during a scan (near-TP snapshot writes); if they do,
  the realized block moves to the live overlay instead and PARTIAL leaves
  the hash.
- **Daily bars** (quant-engineer 1, BLOCKING): the signature covers exactly
  the files cancel-precision reads: for each ticker in its plans,
  `cache_file(ticker, basis_for(ticker))` **and** its `.meta.json` sidecar
  (`core/marketdata/daily_delta.py`), each as `(name, mtime_ns, size)`, plus
  the resolved basis per ticker, so an `ALPACA_ENABLED` flip changes it. The
  plan confirms every bar write moves `mtime_ns`.
- The **refresher computes the daily-bars signature** on its inner tick and
  writes it to a tiny `admin_snapshots` row (`sig.daily_bars`); the admin
  reads it with the other fingerprints in SQL, so no request stats files.
- `equity_samples` is keyed on `(count, max(id))`; the plan confirms the
  table is append-only.
- The poll includes the Berlin date, so 30d/90d/ytd keys rebuild right after
  midnight.

**Build correctness**
- A build reads its fingerprints **before** it starts and re-reads them
  after it finishes; if any changed, the row is discarded and the next poll
  rebuilds (quant-engineer 2, BLOCKING). Test: a bar file rewritten during
  a build leaves no row stamped with the new signature.
- Only the refresher writes stored rows; the admin's on-miss compute never
  writes one.
- On a stored-body hit the admin runs only the fingerprint SQL (no
  memoised table load); test: zero trade/plan loads on a hit.
- The fingerprint-coverage test derives each view's inputs from a
  recording fake of the stores the builder reads, so a new read in a
  builder that its declaration misses fails the test.

**Load and rollback**
- `ADMIN_PREBUILT_VIEWS=off` stops the refresher's B2 builders as well as
  the admin's stored-view reads.
- The refresher polls fingerprints on its inner `QUEUE_POLL_S` tick
  (`refresher/loop.py`) rather than its 5–60 min cycle, and rebuilds only
  the views whose fingerprint changed, one at a time on one thread, cheapest
  first, each within `ADMIN_SNAPSHOT_BUDGET_S`. The plan measures a full
  pass after Phase A; if it exceeds Goal 4's 2 minutes, the 30d/90d/ytd ×
  weak/both keys are dropped first and the miss recorded.
- Single-flight (A4) keys on route + full query string + principal, plus a
  fresh marker when `X-Swingbot-Fresh: 1` is sent, so a forced-fresh request
  never joins a normal request's build. A failed build releases the key and
  raises to every waiter; failures are never cached. At most two cold builds
  run at once (a semaphore), and at most seven requests are held by
  single-flight at once (builders, requests waiting for a build slot and
  waiters together); the next request gets a 503 `busy` with `Retry-After`
  at once, and a request that cannot start its build or finish waiting
  within 25 s gets the same 503. Single-flight therefore never holds more
  than seven of the 8 request threads (`deploy/gunicorn.conf.py`), one is
  always free. Seven is the most single-flight requests one cold page load
  or tab switch fires (Analytics, Attribution tab); the web app does not
  retry, so a concurrent tab or user may see a 503 in a panel (amended after
  the V250-6 task review, 2026-11-30).

**Resampling (A3)**
- The tolerance is calibrated against the spread of five old-loop seeds on
  the frozen book; the new band must lie within that spread or within
  `max(0.01 R, 2 % of width)`, whichever is wider.
- `week_cluster_bootstrap` keeps `WEEK_BOOTSTRAP_SEED`; every call site
  creates its own `numpy.random.Generator` per call, never a shared
  module-level one, so results do not depend on thread or call order.
- An exact-equality golden pins the sample statistics on the frozen book,
  including every per-card and per-split `cancel_precision.figure()` call,
  and the summation order is unchanged.

**Tests and goldens**
- The golden-body comparison masks a named list of JSON paths (the band
  edges only); the list lives next to the golden test.
- Per route, a test pins `generated_at` = the stored row's build time on a
  hit and the compute time on a miss, and that any `asof` is live.
- `performance_body` and `default_view_body` (and any other legacy function
  over complexity 15 the diff touches) get no worse against
  `complexity_baseline.json`.

### B7. Corrections after the code brief

The plan-briefer (2026-11-25) found spec assumptions the code contradicts.
These override A1–B6 where they differ; all are author's calls within the
approved design.

1. **Trade statuses are `open|win|loss|closed`** (PENDING/ACTIVE/PARTIAL are
   *plan* statuses, `core/planning/plan_types.py`). The trades fingerprint
   covers every trade whose status is not `open` (whole `doc` until
   V250-18b; each row's id and row version since, § B7.15).
   Scale-out legs of still-open trades (the Dashboard's realized partials)
   are **live overlay**, computed per request from an open-trades-only load,
   never stored.
2. **`variance_band` is already numpy-vectorised.** A3 touches only its
   `_outer_p95s` loop and `week_cluster_bootstrap`.
3. **`week_cluster_bootstrap` is not rewritten in place.** It has ~20
   research/pre-registration callers whose closed results must stay
   reproducible. A3 adds a new vectorised function beside it; only the admin
   views (variance-band's `expr_block`, cancel-precision) switch to it. A
   test pins the old function's output on a fixture so it can never drift.
4. **`equity_samples` is not append-only** (`upsert_many`,
   `replace_backfill`, `update_realized`, `update_open_notional`). The
   candle memo keys on an SQL `md5` over the samples rows the timeframe
   reads, and `basis=realized` also on the trades fingerprint.
5. **The refresher's inner tick runs no steps** (`refresher/loop.py`
   `_sleep_until_due`). The plan adds a hook there that runs the fingerprint
   poll (cheap SQL plus the bar signature) and triggers rebuilds; cycles stay
   as they are.
6. **Snapshot keys are a closed regex** (`admin_refresh._SNAPSHOT_KEY`) and
   `test_builders_order_with_every_route_snapshotted` pins the builder list;
   both are extended deliberately, not bypassed.
7. **Stored-view reads use `admin_snapshot_repo().read`**, never
   `market_values.read_snapshot`, which enqueues a refresh as a side effect.
8. **Cancel-precision's baseline reads still-ACTIVE filled plans**
   (`filled_rows`). Its plans fingerprint covers terminal plans **and filled
   plans**, over the fields `filled_rows` reads. The plan first checks that a
   scan requote of a PENDING plan does not change it; if filled plans churn,
   cancel-precision leaves the prebuilt set (Phase A only).
9. **`/analytics/calibration` and `/analytics/strategies` read the file
   analytics snapshot and registry badges**, outside B1: they leave the
   prebuilt set (Phase A only). The Dashboard's `equity_30d` already reads a
   stored row; it moves to the live overlay.
10. The complexity baseline is `scripts/dev/complexity_baseline.json`.
    `performance_body` (17) and `analytics_by_dimension` (33) get no worse;
    `default_view_body` (4) stays under 15.
11. **No goldens exist for `/analytics/*`, cancel-precision, variance-band or
    candles.** Phase A's first task records characterization goldens for
    every route it touches, on a frozen fixture book, **before** any change;
    the eight existing frozen goldens stay byte-identical.
12. A4's single-flight is built new (shared failure, semaphore, 503 on
    timeout); `/risk`'s `_cached` is the starting shape, not reused as is.
13. `test_conditional_routes.py` pins the ETag route set exactly; B4 extends
    that set in the same commit.
14. **Corrections after the V250-11 task review (2026-11-30; partner:
    "Fingerprint those fields", "Apply all").** The review reproduced, in a
    test database, figures that changed while no fingerprint moved. These
    override B1 and B6 where they differ.
    - **Open trades.** `performance_body` reads open trades: `totals.total`
      and `relocated.wins`/`losses` count every banked leg of an open trade
      (`get_stats`), and `by_confidence` counts open trades per level
      (`get_stats_by_confidence`). An `open_trades` fingerprint hashes exactly
      the open-trade fields those read (`confidence_level`, `direction`,
      `entry`, `ledger`, `legs`, `origin`, `status`, `trade_id`), and the
      performance views declare it. No other prebuilt view reads an open
      trade. What a scan or the trade monitor rewrites on an open trade
      (`near_tp_since`, `near_tp_snapshots`, `near_close_alerted`,
      `trendline_fit`, `taken_by`) is outside it, so the views rebuild when a
      trade opens, fills, banks a leg or closes, never on a requote. A test
      perturbs every other open-trade field and asserts that no prebuilt body
      moves. `totals.open` stays open state (B1). It is a function of the open
      trades this fingerprint covers, so a stored row carries the live value
      whenever the fingerprint matches, and a hit still loads no table (B6).
    - **fx** carries the account currency (`fx.account_currency_code()`) and
      hashes `fx_daily_rates.bar_date` and `quote_currencies.outcome` beside
      the rate, day, pair and code, so every view converting money
      (`dashboard.ledger` and `by_dimension` included) rebuilds on a currency
      change.
    - **Merge order.** A projection over a table with promoted columns
      merges like `codec.merge_doc`: a non-null column beats a stale doc
      copy.
    - **FX memos.** A build forgets the FX memos (`fx_daily`, re-checked
      every 60 s; quote codes, unknown for 300 s) before it reads its
      fingerprints. Otherwise it could store old-rate figures under a
      fingerprint that already includes the new rows.
    - **Cancel-precision** declares `account` (it reads
      `STRUCTURAL_STOP_SCOPE`, one of the hashed settings).
    - **Code token.** The hashed code also covers the FX, bar, soak, badge
      and bootstrap modules outside `core/analytics` and `core/tracking`.
    - The fingerprint tests fail under each mutation of the statement
      (account and balance history, quote codes, `updated_at`-only bumps,
      PARTIAL and CLOSED plans, deletions, a caller's connection).
15. **Row versions for the closed book, terminal plans and journal (final
    review, 2026-12-01; partner: "Use row versions").** These override B1,
    B6 (Fingerprint inputs), B7.1 and the `updated_at`-only part of B7.14
    for those three sets. The whole-branch final review measured the
    fingerprint read at 1408/1394/1901 ms on production (1554 trades, 1247
    plans, 1344 journal rows), almost all of it spent turning every closed
    trade, terminal plan and journal row into jsonb text; every stored hit,
    304 and refresher tick pays that read, which ruled out Goal 3. The
    trades, terminal-plans and journal parts now hash, per row, the primary
    `id` and the Postgres row version (`xmin`), with the count, ordered by
    `id`: 156/94/96 ms on production. Any committed write to such a row
    gives it a new row version, so the fingerprint still moves on every
    content change and never serves a stale body. Accepted consequences: a
    rewrite with identical content (an `updated_at`-only write included) now
    rebuilds the views that declare the set, and a dump/restore rebuilds
    every view once. A 6-minute market-hours sample saw 1 new closed trade,
    1 rewritten terminal plan and 0 rewritten closed trades or journal rows,
    so the extra rebuilds are rare. The open-trade and filled-plan
    projections, account, FX, bars and the Berlin date stay content hashes,
    so a requote still moves nothing. No migration, no new column (task
    V250-18b; plan index Handoff 28).

16. **Dashboard lifecycle cost and the rebuild pass (V250-19 first complete
    run, 2026-12-03; partner: "Keep v250 open -- fix the Dashboard and
    rebuild time inside v250 with new tasks before closing").** That run
    measured a stored-hit `/dashboard` at 1682 ms (Goal 3: 200 ms) and a
    full rebuild pass at 122 s with close-to-rebuilt 124 s (Goal 4: 120 s;
    full bursts 105-135 s). All 23 views stay (dropping the main-ledger
    presets was offered and not chosen). Every body and stored document stays
    byte-identical, and the fingerprint and stale-build rules are unchanged.
    *Dashboard:* the lifecycle strips counted plans through the Plans board's
    `_plan_rows`, which ranks and serialises every plan, and ran twice with
    the Closed table's full rows for `mode=all`/`range`. They now count plan
    statuses directly, read their inputs once per request, and count each
    Closed-table row's status, close time and today flag through the same
    join and helpers as the rows (a parity test pins the two equal). The
    other live figures are unchanged. *Rebuild pass:* each build parsed the
    whole trades table, twice in the performance and equity-curve views (34
    parses, about two thirds of the pass). Builds in the refresher now share
    one load of the trades table while a token over every trades row's id
    and row version (`xmin`, open rows included) is unchanged. The token is
    read after a build's `before` fingerprints and before any load, and a
    load is filed under the token read before it; so a build reuses rows
    only when no write has landed since they were loaded, and is built from
    the table as it stood between `before` and `after`, exactly as an
    unshared build. This is a cross-build cache, and it is needed: sharing
    within one build removes only the 12 account-balance parses (an
    estimated 95-100 s pass), sharing across builds about 40-50 s. The FX
    memos stay reset per build (§ B7.14; about 6 % of the pass), and
    nothing outside the refresher shares. A requote moves the token, so
    during market hours the next build reloads once. Tasks V250-20..V250-23,
    plan index Handoff 32.

Prebuilt set after these corrections: `analytics.performance`,
`analytics.equity_curve` (ledger × scope keys), `by-dimension`
(strategy/horizon/direction/dow), `heat-grid`, `variance-band`,
`exit-quality`, `cancel-precision` (subject to 8), and the Dashboard's
ledger blocks (stats, extended stats, realized from closed trades,
R multiples).

## Ops

- Refresher builds run in the refresher container, never the admin
  process; the 90 s build budget per row stays, with a log line per build
  (`view`, `ms`, `fingerprint`).
- Rollback: the stored-view read is behind a switch
  (`ADMIN_PREBUILT_VIEWS=on|off`, default `on`, hot-reloaded via SIGHUP);
  `off` falls back to the Phase A request path. Phase A needs no switch; it
  rolls back with the image.
- New `.env` key ships in `.env.example` and `swingbot/config.py`; any change
  made on production is mirrored back per `mirror-prod`.

## Testing

- A1: route list pinned; counting fakes show one load per table per request.
- A2: one plan load for N strategies.
- A3: tolerance test on a frozen book; point estimates byte-identical;
  same seed → same output twice.
- A4: two concurrent requests, one build.
- B1: per view, each declared input changes the fingerprint; scan requote of
  an open plan does not change the closed-book fingerprint.
- B2: a close triggers one rebuild after the settle window; a requote burst
  triggers none; compare-and-set holds under two writers.
- B3: matching fingerprint → stored body byte-equal to the request-computed
  body; mismatch → computed path; Dashboard composition equals today's body
  for the same inputs.
- B4: 304 on unchanged, 200 after a change.
- B5: memo hit with a new `now` changes only `as_of`/flat fill.
- Golden bodies under `tests/admin_perf/golden/` stay byte-identical except
  the documented band edges.
- Every changed function under complexity 15 (`code-complexity.md`); new
  tests join existing suites (`testing-cost.md` § Test suites).

## Measurement

Phase A: per-endpoint server-time profile before and after (A5). Phase B:
v249's Playwright baseline script, off-hours, read-only, after deploy; its
numbers become v249's new "before" baseline (v249 § 7, Ops and ownership).

## What follows

v249 (client data layer) is re-baselined against this spec's after-numbers
and then planned; project 3 (Dashboard "right now" vs Trades history)
follows.

## Panel review

Spec review, 2026-11-25, on 20b33e2b. Three BLOCKING findings, all applied;
every ADVISORY applied in B6 unless noted.

- staff-engineer 1 (BLOCKING): fingerprint storage location unstated, migration/rollback -- applied (inside `inputs` JSONB, no migration)
- staff-engineer 2: ~37 keys vs 2-min goal and refresher duties; "low priority" undefined -- applied (changed-only rebuilds, one thread, cheapest first, measured, drop order named)
- staff-engineer 3: switch doesn't stop builders -- applied
- staff-engineer 4: single-flight waiters can take all 8 threads -- applied (2-build semaphore, 25 s then 503); the V250-6 task review (2026-11-30) found waiters still uncapped: 7-request hold cap added (B6)
- staff-engineer 5: hand-picked doc fields; PARTIAL realized -- applied (whole doc incl. PARTIAL, churn measured first)
- staff-engineer 6: package owner unnamed -- applied (`core/analytics`)
- staff-engineer 7: per-request file stats -- applied (refresher writes the signature row)
- staff-engineer 8: relative scopes at midnight -- applied
- quant-engineer 1 (BLOCKING): daily-bars file set, basis, sidecar -- applied
- quant-engineer 2 (BLOCKING): signature read vs build race -- applied (read before, re-check after, discard on change)
- quant-engineer 3: signature scope and cost -- applied (plan tickers only, refresher-computed)
- quant-engineer 4: mtime-only identity -- applied (`mtime_ns`, size; writes confirmed to move mtime)
- quant-engineer 5: tolerance vs old-loop noise; seeds -- applied
- quant-engineer 6: `generated_at` meaning on miss path -- applied (per-route test; compute time on miss)
- quant-engineer 7: exact golden incl. per-card/per-split -- applied
- senior-engineer 1: single-flight key and error path -- applied
- senior-engineer 2: hit path must not pay the memoised load -- applied
- senior-engineer 3: pin `generated_at`/`asof` per route -- applied
- senior-engineer 4: coverage test needs derived inputs -- applied (recording fake)
- senior-engineer 5: request path must not write rows -- applied
- senior-engineer 6: golden masking mechanism -- applied (named JSON paths)
- senior-engineer 7: legacy complexity functions named -- applied
- senior-engineer 8: equity_samples key ignores rewrites -- applied (`count, max(id)`, append-only confirmed)
## Results (Phase A)

### Before (V250-2, 2026-12-01 08:51 Berlin, production, off-hours, in-process server time, median of 3)

Production at `f9681aca` (no v250 code deployed), refresher on, calendar paths for 2026-11 / 2026-11-30.

| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |
|---|---|---|---|---|---|---|
| dashboard | 3 | 4197.8 | 3402.1 | 15 | 1623 | - |
| dashboard_today | 3 | 1348.5 | 1332.0 | 10 | 1622 | - |
| trades | 3 | 318.3 | 308.2 | 6 | 43692 | - |
| trades_open | 3 | 333.5 | 329.1 | 5 | 25252 | - |
| live | 3 | 100.1 | 92.1 | 6 | 2030 | - |
| calendar_month | 3 | 8.3 | 5.5 | 3 | 4878 | - |
| calendar_day | 3 | 418.0 | 301.7 | 4 | 22348 | - |
| calendar_sparklines | 3 | 398.1 | 348.8 | 4 | 9383 | - |
| analytics_performance | 3 | 43.4 | 32.6 | 3 | 235654 | - |
| analytics_equity_curve | 3 | 33.9 | 25.7 | 3 | 147391 | - |
| analytics_by_dimension_strategy | 3 | 25810.0 | 17481.2 | 54 | 13065 | - |
| analytics_by_dimension_horizon | 3 | 1006.4 | 667.0 | 1 | 2621 | - |
| analytics_by_dimension_direction | 3 | 1021.7 | 832.7 | 1 | 691 | - |
| analytics_by_dimension_dow | 3 | 1042.6 | 833.3 | 1 | 1649 | - |
| analytics_heat_grid | 3 | 1025.6 | 721.5 | 1 | 11795 | - |
| analytics_strategies | 3 | 1132.4 | 752.7 | 4 | 64657 | - |
| analytics_calibration | 3 | 20.8 | 13.2 | 3 | 7678 | - |
| analytics_exit_quality | 3 | 1156.9 | 822.3 | 2 | 228006 | - |
| analytics_partials | 3 | 1479.2 | 1077.6 | 2 | 21557 | - |
| analytics_override_fidelity | 3 | 2240.1 | 1816.5 | 3 | 15994 | - |
| analytics_variance_band | 3 | 5161.6 | 4885.2 | 1 | 865 | - |
| cancel_precision | 3 | 8560.3 | 8391.4 | 2 | 83808 | - |
| equity_candles_mtm | 3 | 146.5 | 123.2 | 2 | 15924 | - |

### Churn probe (V250-2b, A 2026-11-30 11:58 -> B 2026-12-01 08:50 Berlin)

- filled-plans churn: no
- non-open trades churn: no
- bar writes move mtime_ns: yes
- cancel-precision prebuilt: yes (index Handoff 5)
- detail: 0 filled plans changed or gone (1104 compared); 0 non-open trades changed or gone (1503 compared)

phase A deployed: 22143025410f

### After (V250-7, 2026-12-01 09:16 Berlin, production, off-hours, in-process server time, median of 3)

Taken about 6 minutes after the deploy restarted the containers, so run 1 ran on cold process caches (the before-profile ran on containers 10 hours old). Same command and calendar paths as the before table.

| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |
|---|---|---|---|---|---|---|
| dashboard | 3 | 3617.9 | 3043.2 | 13 | 1625 | - |
| dashboard_today | 3 | 1420.5 | 1401.8 | 10 | 1624 | - |
| trades | 3 | 299.3 | 292.8 | 5 | 43695 | - |
| trades_open | 3 | 274.1 | 266.3 | 5 | 25253 | - |
| live | 3 | 106.2 | 96.5 | 6 | 2030 | - |
| calendar_month | 3 | 6.7 | 4.2 | 3 | 4878 | - |
| calendar_day | 3 | 364.8 | 313.9 | 4 | 22348 | - |
| calendar_sparklines | 3 | 495.0 | 447.4 | 4 | 9383 | - |
| analytics_performance | 3 | 46.8 | 37.0 | 3 | 235654 | - |
| analytics_equity_curve | 3 | 31.4 | 24.6 | 3 | 147391 | - |
| analytics_by_dimension_strategy | 3 | 265.9 | 261.8 | 3 | 13065 | - |
| analytics_by_dimension_horizon | 3 | 100.9 | 97.0 | 3 | 2621 | - |
| analytics_by_dimension_direction | 3 | 102.9 | 98.0 | 3 | 691 | - |
| analytics_by_dimension_dow | 3 | 117.3 | 113.5 | 3 | 1649 | - |
| analytics_heat_grid | 3 | 54.3 | 49.7 | 3 | 11795 | - |
| analytics_strategies | 3 | 99.6 | 85.9 | 6 | 64657 | - |
| analytics_calibration | 3 | 31.6 | 20.7 | 3 | 7678 | - |
| analytics_exit_quality | 3 | 364.6 | 307.2 | 4 | 228006 | - |
| analytics_partials | 3 | 209.3 | 205.2 | 3 | 21557 | - |
| analytics_override_fidelity | 3 | 1230.1 | 1223.5 | 4 | 15994 | - |
| analytics_variance_band | 3 | 1924.0 | 1917.1 | 3 | 866 | - |
| cancel_precision | 3 | 12.2 | 9.8 | 1 | 83808 | - |
| equity_candles_mtm | 3 | 151.5 | 116.0 | 2 | 15924 | - |

variance-band tolerance test: the spec § B6 gate on one pinned book, not correctness evidence (correctness: V250-5's deterministic tests, V250-5b's distribution and mutation checks); pass rate over 30 call-site seeds h20 0.80 h50 0.73 both 0.60; kept rung x1

### Goal 2 verdicts

| Endpoint | Before median ms | After median ms | Goal 2 target ms | Goal 2 |
|---|---|---|---|---|
| dashboard | 4197.8 | 3617.9 | 2000 | missed |
| dashboard_today | 1348.5 | 1420.5 | - | - |
| trades | 318.3 | 299.3 | - | - |
| trades_open | 333.5 | 274.1 | - | - |
| live | 100.1 | 106.2 | - | - |
| calendar_month | 8.3 | 6.7 | - | - |
| calendar_day | 418.0 | 364.8 | - | - |
| calendar_sparklines | 398.1 | 495.0 | - | - |
| analytics_performance | 43.4 | 46.8 | 2000 | met |
| analytics_equity_curve | 33.9 | 31.4 | 4000 | met |
| analytics_by_dimension_strategy | 25810.0 | 265.9 | 4000 | met |
| analytics_by_dimension_horizon | 1006.4 | 100.9 | 4000 | met |
| analytics_by_dimension_direction | 1021.7 | 102.9 | 4000 | met |
| analytics_by_dimension_dow | 1042.6 | 117.3 | 4000 | met |
| analytics_heat_grid | 1025.6 | 54.3 | - | - |
| analytics_strategies | 1132.4 | 99.6 | - | - |
| analytics_calibration | 20.8 | 31.6 | - | - |
| analytics_exit_quality | 1156.9 | 364.6 | - | - |
| analytics_partials | 1479.2 | 209.3 | - | - |
| analytics_override_fidelity | 2240.1 | 1230.1 | 4000 | met |
| analytics_variance_band | 5161.6 | 1924.0 | 4000 | met |
| cancel_precision | 8560.3 | 12.2 | 4000 | met |
| equity_candles_mtm | 146.5 | 151.5 | 4000 | met |

Ten of the eleven § Why endpoints met their target by median; `dashboard` missed. `cancel_precision`'s median is a memo hit: its first run took 5108 ms (runs 2 and 3: 12.0 and 12.2 ms), above the 4 s cold target, so it is met by the median-of-3 measure only.

### Misses

- `dashboard`: after median 3617.9 ms (runs 4204.8 / 3617.9 / 1717.0), target 2000 ms. Largest cumulative times in one profiled warm call (6.82 s under cProfile), framework wrappers left out:
  - `admin/api_v1/dashboard.py:dashboard` 6.860 s, 1 call
  - `admin/api_v1/dashboard.py:_lifecycle_counts` 4.291 s, 1 call
  - `admin/queries.py:_plan_rows` 3.641 s, 1 call
  - `admin/queries.py:_ranked_plan_rows` 3.377 s, 1 call
  - `core/planning/plan_types.py:plan_to_dict` 3.310 s, 1224 calls (almost all inside `dataclasses.asdict`)

## Accepted limits (partner, 2026-12-01)

Both concern § B3/§ B4 and need no code; V250-15 and V250-17 build as planned.

- **Miss-path FX memos.** The admin's miss path does not forget the FX memos (only the refresher's `build_view` does, V250-12b), so a body computed on a miss can read daily rates up to `fx_daily.VERSION_CHECK_S` (60 s) behind the table, or a quote code remembered from before the refresher resolved it (an unknown or absent code for `fx.UNKNOWN_MEMO_S`, 300 s; a known code for the life of the process), and V250-17 tags it with the newer fingerprint. A converted figure may then stay slightly old in one browser until the next input change; a stored row that lands later carries the same fingerprint, so it does not end the 304s either.
- **`ADMIN_REFRESHER=off` (not the production setting).** The admin then fetches live FX frames that no fingerprint covers, so a stored view or a 304 can keep old converted figures until an input changes. Phase B stays enabled in that mode. Bars are not accepted the same way (final fix wave F7b): with the refresher off (`ADMIN_REFRESHER` or `MARKETDATA_LAYER` off) nothing rewrites the `sig.daily_bars` row, so `prebuilt_views.views()` lists no view whose inputs include `bars`; such a request (cancel precision) is read as in Phase A, with no fingerprint tag.

### Not accepted: fixed by V250-17b and V250-17c (partner, 2026-12-01: "Fix both", then "Fix it too")

The V250-17 preflight found two more windows of the same kind; the partner chose to close them before any deploy (plan index Handoff 25, task V250-17b, built right after V250-17):

- **Cancel-precision memo.** `cancel_precision._computed` memoises on (plans version, UTC hour, trades generation), not on the `bars` and `account` inputs its view declares, so a miss could serve a body up to an hour old under the newer fingerprint's tag. With `ADMIN_PREBUILT_VIEWS=on` the memo key also carries the view's live fingerprint.
- **Single-flight follower.** The tag is computed before single-flight and the flight key carried no fingerprint, so a request that read a newer fingerprint could join an older leader's build and tag the older body. The flight key of a fingerprint-tagged request now carries the fingerprint its tag hashed; `#fresh` and every untagged key are unchanged.

With the switch off both keys are exactly as before; a failing fingerprint read never fails a request, and no request reads the fingerprints more than once.

- **Store snapshot under a tagged miss (V250-17c, from V250-17's task review).** The tag hashes a direct content fingerprint, but a miss body loads trades and plans through the admin's cross-request store snapshot (valid while the NOTIFY generation and per-store `(count, max(updated_at))` hold). A V218-1 write committed under an older stamp whose NOTIFY has not arrived therefore gave the old body under the new tag. A computed response that carries a fingerprint tag now reads the database directly; the per-request read memo still applies, and hits, 304s, untagged requests, filtered scopes with no view, `X-Swingbot-Fresh: 1` and the switch off read exactly as before. The cancel-precision memo was the same hole (an untagged forced-fresh build read plans through the snapshot under the fingerprint key), so its key also records whether the body was read directly. The other process caches on that path were checked and are not holes: the code token and the badge registry freeze together per process, and the bar-frame memo is re-checked against each file on every read, so a body can be newer than its tag but never older.

## Results (Phase B)

First complete run (V250-19, measured 2026-12-03 evening Berlin, production, off-hours), recorded by the controller from `logs/v250-acceptance/run-2026-12-03/` (Handoff 32).

phase B deployed: 5dd064cb0db8
full pass: 122 s (build time 122 s, 23 views)
close-to-rebuilt: 124 s (missed; trade kS4Y8MZQ3KVn9Z66, written 2026-12-03T14:37:38.647067+00:00, closed_at 2026-12-03 14:37:36.523025+00:00, 23 builds)
dropped keys: the 12 `analytics.{performance,equity_curve}:{weak,both}:{30d,90d,ytd}` keys (dropped 2026-12-02, Handoff 30)
fingerprint read: 63 ms

Release note: the confidence bands of variance-band and cancel-precision were re-drawn once (vectorised resampling, fixed seed per call); every other figure is unchanged.

### Stored views (in-process server time, median of 3)

| Endpoint | Runs | median ms | median app ms | median statements | Bytes | view |
|---|---|---|---|---|---|---|
| dashboard | 3 | 1682.3 | 1565.5 | 12 | 1666 | hit |
| dashboard_today | 3 | 1441.0 | 1384.5 | 12 | 1665 | hit |
| trades | 3 | 309.5 | 303.5 | 5 | 43367 | - |
| trades_open | 3 | 313.3 | 307.6 | 5 | 9268 | - |
| live | 3 | 95.0 | 89.3 | 6 | 2052 | - |
| calendar_month | 3 | 6.9 | 4.2 | 3 | 3038 | - |
| calendar_day | 3 | 395.0 | 334.0 | 4 | 23813 | - |
| calendar_sparklines | 3 | 369.5 | 322.0 | 4 | 6871 | - |
| analytics_performance | 3 | 175.5 | 112.5 | 2 | 246279 | hit |
| analytics_equity_curve | 3 | 135.2 | 67.8 | 2 | 154233 | hit |
| analytics_by_dimension_strategy | 3 | 79.7 | 8.6 | 2 | 13067 | hit |
| analytics_by_dimension_horizon | 3 | 82.4 | 6.3 | 2 | 2637 | hit |
| analytics_by_dimension_direction | 3 | 76.2 | 6.7 | 2 | 691 | hit |
| analytics_by_dimension_dow | 3 | 61.0 | 5.7 | 2 | 1652 | hit |
| analytics_heat_grid | 3 | 72.3 | 8.3 | 2 | 11912 | hit |
| analytics_strategies | 3 | 120.9 | 98.6 | 6 | 67336 | - |
| analytics_calibration | 3 | 37.0 | 19.6 | 3 | 7708 | - |
| analytics_exit_quality | 3 | 86.9 | 29.6 | 2 | 236985 | hit |
| analytics_partials | 3 | 421.6 | 400.0 | 3 | 22583 | - |
| analytics_override_fidelity | 3 | 1378.3 | 1372.2 | 4 | 15843 | - |
| analytics_variance_band | 3 | 87.1 | 9.5 | 2 | 862 | hit |
| cancel_precision | 3 | 99.2 | 18.8 | 2 | 84750 | hit |
| equity_candles_mtm | 3 | 114.3 | 12.0 | 2 | 16226 | - |

### Goal 3 verdicts

| Endpoint | median ms | view | Goal 3 (< 200 ms stored) |
|---|---|---|---|
| dashboard | 1682.3 | hit | missed |
| dashboard_today | 1441.0 | hit | - |
| trades | 309.5 | - | - |
| trades_open | 313.3 | - | - |
| live | 95.0 | - | - |
| calendar_month | 6.9 | - | - |
| calendar_day | 395.0 | - | - |
| calendar_sparklines | 369.5 | - | - |
| analytics_performance | 175.5 | hit | met |
| analytics_equity_curve | 135.2 | hit | met |
| analytics_by_dimension_strategy | 79.7 | hit | met |
| analytics_by_dimension_horizon | 82.4 | hit | met |
| analytics_by_dimension_direction | 76.2 | hit | met |
| analytics_by_dimension_dow | 61.0 | hit | met |
| analytics_heat_grid | 72.3 | hit | met |
| analytics_strategies | 120.9 | - | - |
| analytics_calibration | 37.0 | - | - |
| analytics_exit_quality | 86.9 | hit | met |
| analytics_partials | 421.6 | - | - |
| analytics_override_fidelity | 1378.3 | - | - |
| analytics_variance_band | 87.1 | hit | met |
| cancel_precision | 99.2 | hit | met |
| equity_candles_mtm | 114.3 | - | - |

Every prebuilt endpoint except `dashboard` was served stored under 200 ms.

### Client page loads (v249 script)

Not recorded for this run; v249 re-baselines its own page loads.

### Goal 4 verdict

missed, from the close-to-rebuilt line; refresher outcomes: 3 stale, 0 rejected of 386.

### Re-run after V250-20..V250-22 (V250-23, 2026-12-05 12:10 Berlin, production, off-hours)

deployed: a71af1a63511
full pass: 52 s (build time 52 s, 23 views)
full bursts: 11, build s 44-52 (first run: 12 bursts, 105-135 s)
close-to-rebuilt: 52 s (met; trade IjuFJxPYHqeoIjnI, written 2026-12-04T14:43:46.613524+00:00, closed_at 2026-12-04 14:43:43.956293+00:00, 24 builds) (first run: 124 s, missed)
fingerprint read: 77 ms (first run: 63 ms)
dashboard: 363.5 ms stored hit (first run: 1682 ms); dashboard_today: 361.8 ms (first run: 1441 ms)

| Endpoint | median ms | view | Goal 3 (< 200 ms stored) |
|---|---|---|---|
| dashboard | 363.5 | hit | missed |
| dashboard_today | 361.8 | hit | - |
| trades | 385.3 | - | - |
| trades_open | 312.5 | - | - |
| live | 95.9 | - | - |
| calendar_month | 11.5 | - | - |
| calendar_day | 436.9 | - | - |
| calendar_sparklines | 385.9 | - | - |
| analytics_performance | 187.6 | hit | met |
| analytics_equity_curve | 180.2 | hit | met |
| analytics_by_dimension_strategy | 82.9 | hit | met |
| analytics_by_dimension_horizon | 89.8 | hit | met |
| analytics_by_dimension_direction | 89.9 | hit | met |
| analytics_by_dimension_dow | 80.4 | hit | met |
| analytics_heat_grid | 79.8 | hit | met |
| analytics_strategies | 117.6 | - | - |
| analytics_calibration | 49.8 | - | - |
| analytics_exit_quality | 107.0 | hit | met |
| analytics_partials | 247.1 | - | - |
| analytics_override_fidelity | 912.5 | - | - |
| analytics_variance_band | 75.5 | hit | met |
| cancel_precision | 77.6 | hit | met |
| equity_candles_mtm | 70.1 | - | - |

Goal 3 (server half): missed: `dashboard` (363.5 ms against < 200 ms; estimate was 150-250 ms). Every other prebuilt endpoint was served stored under 200 ms. Goal 4: met; this part's <= 90 s aim: met. Refresher outcomes: 2 stale, 0 rejected of 496.

The timing run exited 1 because `calendar_day` asked for 2026-12-05, a Saturday with no closed trades, which that route answers 404 by design (`swingbot/admin/api_v1/calendar.py`); every other request was 200. Its median is a 404's.

`dashboard` profile (above 300 ms; warm `mode=today` stored hit, cumulative seconds under cProfile; `logs/v250-acceptance/profile_dash.txt`), the largest `swingbot` frames below the route wrappers: `dashboard.live_overlay` 0.255 of 0.355; `dashboard._lifecycle_basis` 0.162; `PlanStore.all` 0.110 (1311 `plan_from_dict` calls, 0.102); `dashboard._ledger` / `prebuilt_read.serve` 0.081; `fingerprints.read_all` 0.063.
