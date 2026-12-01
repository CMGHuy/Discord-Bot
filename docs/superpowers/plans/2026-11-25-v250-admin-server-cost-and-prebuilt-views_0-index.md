# v250 — Admin server: cut per-request cost, then exact prebuilt views (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md](../specs/2026-11-25-v250-admin-server-cost-and-prebuilt-views-design.md) — § B6 overrides B1–B5, § B7 overrides A1–B6.
**Brief:** `.superpowers/briefs/2026-11-25-v250-admin-server-cost-and-prebuilt-views.md` (gathered on `7a1d0e9b`; main has since gained v248/v251, so `swingbot/config.py` and `swingbot/core/db/schema.py` line numbers have shifted — re-find by `git grep -n`, the symbols are unchanged). Its §0 findings are folded into spec § B7 and the Handoff below.

## Goal

The admin pages are slow on first load because the server is slow, not the
browser: v249's production baseline measured `/analytics/performance` at a
20.8 s median, `variance-band` and `cancel-precision` at 17 s, and a
`/dashboard` that is polled five to six times a minute at 5.8 s median. The
time is Python CPU on the one gunicorn worker's GIL. Analytics routes run
without a read memo, so one request re-parses the whole trades table about
eight times; the strategy breakdown reloads every plan once per strategy row;
two admin views run 10,000-draw bootstraps in Python loops; and a page boot
fires several identical cold builds at once. The partner put this spec ahead
of v249 (the client data layer), because no client cache can hide a 20 s
first answer.

Once Phase A ships, every analytics route, `cancel-precision` and
`/equity/candles` loads each table at most once per request, the strategy
view loads plans once, the admin's two bootstraps run vectorised with a
fixed seed per call, and concurrent requests for the same body wait for one
build instead of each computing it (at most two cold builds at once, a 503
with `Retry-After` past 25 s). Once Phase B ships, the refresher keeps a
stored copy of the common views — performance and equity curve per ledger
and preset, the four by-dimension views, heat-grid, variance-band,
exit-quality, cancel-precision and the Dashboard's ledger blocks — and
rebuilds only the ones whose inputs changed, within seconds of the change.
The admin serves a stored view only when its fingerprint equals the live
fingerprint, so the answer is the one the request would have computed;
otherwise it computes on request exactly as Phase A does. Unchanged views
answer a browser re-request with a 304, and equity candles are memoised on
a hash of the rows they read.

The idea that keeps it exact: a fingerprint is a short hash over precisely
the inputs a view reads — the closed book (every trade whose status is not
`open`, whole row minus `updated_at`), terminal and filled plans, journal
entries, account and config thresholds, the FX daily table, a daily-bars
signature the refresher computes from file `(name, mtime_ns, size)`, and the
Berlin date for relative presets. A scan's requotes of open plans and open
trades touch none of these, so they trigger no rebuild. Each view declares
its inputs, and a coverage test records what its builder actually reads, so
an undeclared input fails the build. A build reads the fingerprints before
and after it runs and throws its result away if they moved. Only the
refresher writes stored rows; the admin never does.

What it leaves alone: no entry, exit, stop, sizing or alert rule; no SPA
change; `/risk`, `/live`, `/trades` and the calendar routes keep their
current paths; live figures (open P&L, `market_meta`, today's FX, lifecycle
counts, realized legs of still-open trades, `equity_30d`) are always
computed per request and laid over the stored part; `partials`,
`override-fidelity`, `calibration` and `strategies` stay on the Phase A
request path. The existing `stats.week_cluster_bootstrap` keeps its exact
draws, because about twenty closed pre-registrations depend on them.
Success is measured, not asserted: a per-endpoint server-time profile on
production before and after Phase A (target `/analytics/performance` and
`/dashboard` under 2 s cold, every other § Why endpoint under 4 s), stored
hits under 200 ms, every prebuilt view rebuilt within 2 minutes of a close,
the eight frozen goldens and the new characterization goldens byte-identical
except the named band-edge paths, and sample statistics (means, ExpR, win
rate, counts) exactly equal.

## Architecture

- **Characterization first (V250-1, V250-2).** New goldens for every route
  this plan touches, recorded from unchanged code, and a production profile
  plus a read-only churn probe that settles the spec's "measure first"
  questions (filled-plan churn, non-open-trade churn, bar-write `mtime_ns`).
- **Phase A request path (V250-3..V250-7).** `@read_scope` on every
  analytics GET, `cancel-precision` and `/equity/candles`; `_soak_for`
  takes a plan list. A new `stats.week_cluster_bootstrap_sums` beside the
  untouched old function (per-week column sums, same pick matrix); admin
  callers switch to it; `variance_band._outer_p95s` vectorised in chunks.
  `swingbot/admin/api_v1/single_flight.py` wraps every analytics body
  build. Phase A deploys before V250-7's after-profile (Handoff 3).
- **Bodies into core (V250-8..V250-10).** The refresher may not import
  `swingbot.admin`, so the by-dimension, heat-grid, exit-quality,
  variance-band and cancel-precision bodies and the Dashboard's ledger
  blocks move into `swingbot/core/analytics/view_bodies.py` and
  `dashboard_ledger.py`; the routes call them; every golden is unchanged.
- **Fingerprints and registry (V250-11, V250-12).**
  `swingbot/core/analytics/fingerprints.py` (one SQL statement for all
  fingerprints) and `swingbot/core/analytics/prebuilt_views.py` (key →
  builder, declared inputs, cost rank, pre/post fingerprint check).
  `admin_refresh._SNAPSHOT_KEY` and `admin_snapshots.builders()` are
  extended deliberately. The fingerprint lives in `admin_snapshots.inputs`
  JSONB under `fingerprint`: no column, no Alembic revision.
- **Refresher (V250-13, V250-14).** The `sig.daily_bars` row and the
  worker's stale-build discard; a fingerprint poll on the inner
  `QUEUE_POLL_S` tick that submits only changed views, cheapest first, one
  at a time.
- **Admin reads (V250-15..V250-18).** `swingbot/admin/api_v1/prebuilt_read.py`
  serves a hit with zero table loads, else the Phase A compute;
  the Dashboard composes stored ledger blocks with its live overlay;
  fingerprint ETags on the prebuilt analytics routes; the candle memo.
- **Acceptance (V250-19).** Production measurements after the Phase B
  deploy, recorded in the spec.

## Global Constraints

- Python 3.11+; Flask + gunicorn `gthread`, `workers = 1`, `threads = 16` (8 request threads + the SSE broker's 8). No new infrastructure (no Redis, no second worker), no new dependency.
- **Figures stay exact.** Means, medians, ExpR, win rate, counts and every non-resampled figure are byte-identical before and after (spec Goal 5). Only band edges of variance-band and cancel-precision may move, within `max(0.01 R, 2 % of the band width)` or the spread of five old-loop seeds on the frozen book, whichever is wider (spec § B6 Resampling).
- **The eight frozen goldens under `tests/admin_perf/golden/` stay byte-identical**, and so do the characterization goldens V250-1 records, except the JSON pointers listed in `tests/admin_perf/analytics_endpoints.py` `BAND_EDGE_POINTERS` and `CLOCK_POINTERS`. A failing golden means the code is fixed, never the golden (`record_golden.write_golden` never overwrites).
- `stats.week_cluster_bootstrap` is **never edited**; its draws are pinned by V250-4's test. Every new resampling call site creates its own `numpy.random.Generator` per call (never module-level) and keeps `WEEK_BOOTSTRAP_SEED = 42` or the call site's existing seed.
- `swingbot/core/**` never imports `swingbot.admin` or `swingbot.refresher`. Fingerprints, the view registry and every prebuilt body live in `swingbot/core/analytics/`.
- **Only the refresher writes `admin_snapshots` rows.** The admin's miss path computes and returns, never writes. Stored-view reads use `admin_snapshot_repo().read(key)`, never `market_values.read_snapshot` (which enqueues refreshes as a side effect).
- The fingerprint lives in the existing `admin_snapshots.inputs` JSONB under the key `fingerprint` (plus `fingerprints`, the per-input values). **No new column, no Alembic revision.**
- Trade statuses are `open | win | loss | closed`; plan statuses are `PENDING | ACTIVE | PARTIAL | CLOSED | CANCELLED` (`core/planning/plan_types.py`). Never mix the vocabularies.
- `ADMIN_PREBUILT_VIEWS` (`on|off`, default `on`, select Field mirroring `ADMIN_STORE_SNAPSHOT`, hot-reloaded via SIGHUP, read as `config.ADMIN_PREBUILT_VIEWS` at call time): `off` stops the refresher's prebuilt builders and poll **and** the admin's stored-view reads and fingerprint ETags. Phase A has no switch.
- Single-flight keys on route + full normalised query string + principal, plus `#fresh` when `X-Swingbot-Fresh: 1` is sent (a forced-fresh request never joins a normal build); a failed build releases the key and re-raises to every waiter; failures are never cached; at most `MAX_COLD_BUILDS = 2` builds run at once; at most `MAX_HELD_REQUESTS = 7` requests are held at once (builders, requests waiting for a slot and waiters together: seven of the eight request threads, one always free), and the next request gets HTTP 503, code `busy`, header `Retry-After: 5` at once; a request that cannot start or finish waiting within `WAIT_S = 25.0` gets the same 503 (V250-6, V250-6b).
- Complexity: every new or changed function < 15 (`scripts/dev/complexity_gate.py`, baseline `scripts/dev/complexity_baseline.json`). Legacy entries never grow: `analytics_by_dimension` 33, `performance_body` 17, `analytics_heat_grid` 16, `analytics_strategies` 15; when a task shrinks one it runs `python scripts/dev/complexity_gate.py --update` and commits the baseline.
- New tests join existing suites (`tests/suites.toml`): route and golden tests in `tests/admin_perf/` (suite `admin-perf`; `tests/admin/` is at its cap — edit its existing files only), refresher and registry tests in `tests/admin_snapshots/`, resampling and body tests in `tests/analytics/`, the old-bootstrap pin in `tests/backtesting/`, timing-script tests in `tests/scripts/`. A suite past `max_tests` is split by feature, never raised.
- A task whose tests reach Postgres (fingerprint SQL, store paths, goldens seeded through stores) runs `/replicate-prod-db` first, against the one shared `swing-db` container (port 56789, `.env` credentials read in-script, never printed).
- Production access is **read-only** and only through `bash scripts/ops/ssh-hetzner.sh "<cmd>"` (stdin-piped scripts: `... "cd /opt/swing-bot && docker compose exec -T admin python - <args>" < script.py`). Any production change goes through `mirror-prod`. Never print `.env` values.
- Per-task verification is narrow: `python scripts/dev/testrun.py file <test>` (or `python -m pytest <path>::<test> -v`). **No task runs the full suite; CI does.**
- No lookahead territory is touched; no entry, exit, stop, sizing or alert code changes.
- Each task commits in scoped commits on the plan's worktree branch; the controller reviews and merges.

## Parallelisation

Run in id order, one task at a time (the partner's standing rule: at most
one subagent at a time). The sequential edges are real in any case:

- V250-1 → every later task: the characterization goldens must be recorded from unchanged code before any route changes.
- V250-2, V250-2b → V250-7, V250-11, V250-12: the before-profile is the Phase A baseline; the churn probe decides whether `cancel-precision` is prebuilt (Handoff 5) and confirms the trades fingerprint's churn premise.
- V250-3 → V250-6: single-flight wraps the bodies inside the read scope V250-3 adds; both edit `admin/api_v1/analytics.py` and `cancel_precision.py`.
- V250-4 → V250-5: V250-5 uses `week_cluster_bootstrap_sums` and the frozen book helpers.
- V250-5 → V250-5b: V250-5b appends to V250-5's test module and gates the ladder on V250-5's code (Handoff 17).
- V250-6 → V250-6b: V250-6b replaces V250-6's `single_flight.py` and appends to its test module (the V250-6 task review amendment).
- V250-6b → V250-15: V250-15's forced-fresh miss relies on V250-6b's `#fresh` flight key and no longer edits `single_flight.py`.
- V250-4, V250-5, V250-5b, V250-6, V250-6b → V250-7: the after-profile measures the deployed Phase A (Handoff 3) and copies V250-5b's pass rate and kept rung.
- V250-3 → V250-8: the extracted `by_dimension_body` carries V250-3's single plan load.
- V250-8, V250-9, V250-10 → V250-12: the registry's builders are the core bodies.
- V250-11 → V250-12 → V250-13 → V250-14: registry uses fingerprints; the worker's stale discard uses `build_view`; the poll uses both.
- V250-12 → V250-15 → V250-16 → V250-17: the read path, then the Dashboard on it, then ETags over its fingerprints; V250-15..V250-17 all edit `admin/api_v1/analytics.py` or `dashboard.py`.
- V250-11 → V250-18: the candle memo keys on `fingerprints.equity_samples_fp`.
- V250-14..V250-18 → V250-19: acceptance measures the deployed Phase B.

V250-8, V250-9 and V250-10 touch disjoint files and share no contract with
each other; they are listed in order only because of the one-subagent rule.
The same holds for V250-18 against V250-15..V250-17.

## Task ledger

| ID | Title | Part | Model | Files (C create, M modify) | Symbols for later tasks |
|---|---|---|---|---|---|
| V250-1 | Characterization goldens for every route the plan touches | 1 | sonnet | C `tests/admin_perf/analytics_endpoints.py`, C `tests/admin_perf/test_analytics_goldens.py`, C `tests/admin_perf/golden/<name>.json` (one per `ANALYTICS_ENDPOINTS` entry) | `ANALYTICS_ENDPOINTS: dict[str, str]` (name → URL incl. query; names `analytics_performance`, `analytics_performance_30d`, `analytics_equity_curve`, `analytics_by_dimension_{strategy,horizon,direction,dow}`, `analytics_heat_grid`, `analytics_strategies`, `analytics_calibration`, `analytics_exit_quality`, `analytics_partials`, `analytics_override_fidelity`, `analytics_variance_band`, `cancel_precision`, `equity_candles_mtm`, `equity_candles_realized`); `BAND_EDGE_POINTERS: dict[str, tuple[str, ...]]`; `CLOCK_POINTERS: dict[str, tuple[str, ...]]`; fixture `analytics_seed` (golden book + bar loader + variance-band book) |
| V250-2 | Timing-script extension and production before-profile | 1 | sonnet | M `scripts/ops/admin_endpoint_timing.py`, M `tests/scripts/test_admin_endpoint_timing.py`, M spec (`## Results (Phase A)`: before table) | `analytics_endpoints() -> dict[str, str]` (same names as `ANALYTICS_ENDPOINTS` minus the `_30d`/`_realized` variants, plus `dashboard`); CLI `--set {pinned,analytics,all}`; column `view` from Server-Timing `view;desc=<hit\|miss\|off>` (`-` when absent) |
| V250-2b | Churn probe on production | 1 | sonnet | C `scripts/ops/v250_churn_probe.py`, C `tests/scripts/test_v250_churn_probe.py`, M spec (`## Results (Phase A)`: churn verdicts) | `churn_digest(rows: Iterable[dict], fields: tuple[str, ...] \| None) -> str`; spec verdict lines `filled-plans churn: yes\|no`, `non-open trades churn: yes\|no`, `bar writes move mtime_ns: yes\|no` |
| V250-3 | Read scope on every analytics route; by-dimension loads plans once | 1 | sonnet | M `swingbot/admin/api_v1/analytics.py`, M `swingbot/admin/api_v1/cancel_precision.py`, M `swingbot/admin/api_v1/equity.py`, M `tests/admin_perf/test_read_scope_routes.py`, M `tests/admin_perf/test_conditional_routes.py` (imports only, if `_api_rules` changes), C `tests/admin_perf/test_analytics_loads.py` | `_soak_for(strategy: str, plans: list \| None = None)`; `SCOPED` = the six views + every `/api/v1/analytics/*` GET + `api_v1.cancel_precision` + `api_v1.equity_candles_view`; test `test_every_analytics_get_carries_read_scope` |
| V250-4 | Vectorised week-cluster bootstrap beside the old one; cancel-precision switches | 2 | opus | M `swingbot/core/backtesting/instrument/stats.py`, M `swingbot/core/analytics/cancel_precision.py`, C `tests/backtesting/test_week_bootstrap_pin.py`, C `tests/analytics/frozen_book_v250.py`, C `tests/analytics/test_week_bootstrap_sums.py`, C `tests/analytics/test_cancel_precision_resampling.py` | `week_cluster_bootstrap_sums(week_sums: np.ndarray, statistic: Callable[[np.ndarray], np.ndarray], *, n_resamples: int = WEEK_BOOTSTRAP_RESAMPLES, seed: int = WEEK_BOOTSTRAP_SEED) -> np.ndarray` (rows = sorted ISO weeks, columns = per-week sums; `statistic` maps `(n_resamples, k)` totals to `(n_resamples,)`, NaN = dropped draw); `week_sums(items, columns: Callable[[Any], tuple[float, ...]]) -> np.ndarray`; `frozen_closed_book() -> list[dict]`, `frozen_cancel_rows() -> list`, `old_loop_spread(fn, seeds=(1, 2, 3, 4, 5))`; `tests/analytics/frozen_book_v250.py` holds `frozen_cancel_rows`, `old_loop_spread`, `allowed_shift`, `edge_misses` |
| V250-5 | Variance-band: vectorised outer resamples and ExpR interval | 2 | opus | M `swingbot/core/analytics/variance_band.py`, M `tests/analytics/frozen_book_v250.py` (appends `frozen_closed_book()`), C `tests/analytics/test_variance_band_resampling.py` | `_outer_p95s(blocks, h, outer, outer_paths, rng, *, chunk: int = OUTER_CHUNK)` vectorised, `OUTER_CHUNK = 25`; `_expr_ci` on `week_cluster_bootstrap_sums`; `_lay_out`, `_nested_picks`, `_chunk_p95s`; `frozen_closed_book(book_r=_BOOK_R)`; test-module `_FAST`, `_old_outer_p95s`, `_blocks()` |
| V250-5b | Variance-band distribution and mutation checks, the spec gate on the pinned book, its pass rate and the draw ladder | 2b | opus | M `swingbot/core/analytics/variance_band.py`, M `tests/analytics/test_variance_band_resampling.py` | `OUTER_FACTOR` (1, 2 or 4; `outer` default of `horizon_band`/`variance_band` = `OUTER_RESAMPLES * OUTER_FACTOR`, spec § A3 ≤ 4×); test-module `pass_rate(trials=30, out=None) -> dict`, `_tolerance_misses(h, seed, spread=None)`; commit-message lines (rungs, pass rate, kept rung) read by V250-7 |
| V250-6 | Generic single-flight around every analytics body build | 2 | sonnet | C `swingbot/admin/api_v1/single_flight.py`, M `swingbot/admin/api_v1/__init__.py` (`ApiError(..., headers=None)` + handler applies them), M `swingbot/admin/api_v1/analytics.py`, M `swingbot/admin/api_v1/cancel_precision.py`, C `tests/admin_perf/test_single_flight.py` | `run(key: str, compute: Callable[[], T]) -> T` (waiters get `copy.deepcopy`); `request_key() -> str`; `MAX_COLD_BUILDS = 2`; `WAIT_S = 25.0`; `RETRY_AFTER_S = 5`; `class Busy(ApiError)` (503, `busy`); `reset() -> None` |
| V250-6b | Single-flight holds at most seven request threads; a forced-fresh request builds alone (V250-6 task review amendment, 2026-11-30) | 2c | sonnet | M `swingbot/admin/api_v1/single_flight.py`, M `tests/admin_perf/test_single_flight.py` | `MAX_HELD_REQUESTS = 7` (builders, slot-waiters and waiters together; the next request 503 `busy` at once); `held() -> int`; `request_key()` appends `#fresh` when `X-Swingbot-Fresh: 1` is sent |
| V250-7 | Phase A after-profile and results | 2 | sonnet | M spec (`## Results (Phase A)`: after table, Goal 2 verdict per endpoint, misses with their profile) | spec line `phase A deployed: <sha>`; per-endpoint before/after medians |
| V250-8 | By-dimension and heat-grid bodies move into core | 3 | opus | C `swingbot/core/analytics/view_bodies.py`, M `swingbot/admin/api_v1/analytics.py`, M `scripts/dev/complexity_baseline.json`, C `tests/analytics/test_view_bodies_dimension.py` | `by_dimension_body(scope: BookScope, dim: str, *, all_raw: list[dict] \| None = None, plans: list \| None = None) -> dict`; `heat_grid_body(scope: BookScope, *, all_raw: list[dict] \| None = None) -> dict`; `soak_for(strategy: str, plans: list) -> tuple[dict, Any]` (core home of `_soak_for`; the admin name stays as a thin alias) |
| V250-9 | Variance-band, exit-quality and cancel-precision bodies move into core | 3 | sonnet | M `swingbot/core/analytics/view_bodies.py`, M `swingbot/admin/api_v1/analytics.py`, M `swingbot/admin/api_v1/cancel_precision.py`, M `tests/admin/test_api_v1_cancel_precision.py` (patch target only), C `tests/analytics/test_view_bodies_misc.py` | `variance_band_body(*, all_raw: list[dict] \| None = None) -> dict`; `exit_quality_body() -> dict`; `cancel_precision_body(*, generated_at: str) -> dict`; `bar_loader(ticker: str)` (core home of `_bar_loader`; `cancel_precision._bar_loader` stays the patchable seam and delegates) |
| V250-10 | Dashboard splits into stored ledger blocks and a live overlay | 3 | opus | C `swingbot/core/analytics/dashboard_ledger.py`, M `swingbot/admin/api_v1/dashboard.py`, C `tests/analytics/test_dashboard_ledger.py`, C `tests/admin_perf/test_dashboard_compose.py`, M `tests/admin/test_api_v1_dashboard.py` (deletes the two tests of the removed `stats` path) | `LEDGER_MODES = ("active", "today", "all")`; `ledger_blocks(mode: str, *, all_raw: list[dict] \| None = None, now: datetime \| None = None) -> dict`; `realized_closed(trades: list[dict]) -> dict`; admin `live_overlay(mode: str, all_raw: list[dict]) -> dict`; admin `compose(ledger: dict, overlay: dict) -> dict` (key order = today's body) |
| V250-11 | Fingerprints in SQL and the `ADMIN_PREBUILT_VIEWS` switch | 4 | opus | C `swingbot/core/analytics/fingerprints.py`, M `swingbot/config.py`, M `.env.example`, M `swingbot/core/db/schema.py` (reason text for `admin_snapshots.inputs` only), C `tests/analytics/test_fingerprints_db.py`, C `tests/analytics/test_prebuilt_switch.py` | `FINGERPRINTS = ("trades", "plans", "journal", "account", "fx", "bars", "berlin_date")`; `read_all(*, conn=None) -> dict[str, str]` (one statement; `bars` from row `sig.daily_bars`, `"none"` when absent); `combine(inputs: Iterable[str], live: Mapping[str, str], scope_token: str = "") -> str` (sha256 hex, 16 chars); `scope_token(scope: BookScope \| None, *, berlin_date: str) -> str`; `equity_samples_fp(sources: tuple[str, ...], *, conn=None) -> str`; `FILLED_PLAN_FIELDS: tuple[str, ...]`; `CONFIG_KEYS: tuple[str, ...]`; `prebuilt_on() -> bool` |
| V250-12 | View registry, builders and snapshot keys | 4 | opus | C `swingbot/core/analytics/prebuilt_views.py`, M `swingbot/core/analytics/admin_snapshots.py`, M `swingbot/core/marketdata/shared/admin_refresh.py`, M `tests/admin_snapshots/test_build_analytics.py`, C `tests/admin_snapshots/test_prebuilt_views.py`, C `tests/admin_snapshots/test_fingerprint_coverage.py` | `ViewSpec(key: str, route: str, variant: str, inputs: frozenset[str], build: Callable[[], dict], cost_rank: int, scope: BookScope \| None)` frozen; `views() -> list[ViewSpec]` (cheapest first; `[]` when switch off); `view_for(route: str, *, scope: BookScope \| None = None, variant: str = "") -> ViewSpec \| None`; `build_view(spec: ViewSpec, *, read=fingerprints.read_all) -> SnapshotResult` (stamps `inputs["fingerprint"]`, `inputs["fingerprints"]`, `inputs["tickers"]`, `doc["generated_at"]` if the body has one); `class StaleBuild(Exception)`; `CANCEL_PRECISION_PREBUILT: bool`; key helpers `admin_refresh.view_key(route: str, variant: str = "") -> str`, `SIG_DAILY_BARS = "sig.daily_bars"` |
| V250-13 | Daily-bars signature row and the worker's stale-build discard | 4 | opus | M `swingbot/core/analytics/fingerprints.py`, M `swingbot/refresher/snapshot_job.py`, C `tests/admin_snapshots/test_bars_signature.py`, M `tests/admin_snapshots/test_snapshot_worker.py` | `bars_signature(tickers: Iterable[str]) -> str` (per ticker `basis_for`, `cache_file` + `meta_path`, each `(name, mtime_ns, size)`); `bars_tickers() -> list[str]`; `write_bars_signature(repo=None, *, now=None) -> bool`; worker treats `StaleBuild` as discarded (no put, no error); log line `prebuilt view=%s ms=%d fingerprint=%s outcome=<landed\|stale\|rejected>` |
| V250-14 | Fingerprint poll on the refresher's inner tick | 4 | sonnet | M `swingbot/refresher/loop.py`, M `swingbot/refresher/snapshot_job.py`, C `tests/admin_snapshots/test_prebuilt_poll.py` | `snapshot_job.poll_prebuilt(now: datetime \| None = None) -> list[str]` (submitted keys); `snapshot_job.changed_views(live: dict[str, str], stored: dict[str, str \| None]) -> list[str]`; `loop._inner_tick()` called from `_sleep_until_due`; state `_prebuilt_live: dict[str, str]` |
| V250-15 | Admin serves stored views by fingerprint | 5 | sonnet | C `swingbot/admin/api_v1/prebuilt_read.py`, M `swingbot/admin/api_v1/analytics.py`, M `swingbot/admin/api_v1/cancel_precision.py`, M `swingbot/admin/request_timing.py`, M `scripts/ops/admin_endpoint_timing.py` (only if V250-2's `view` parse needs the final token), C `tests/admin_perf/test_prebuilt_read.py` (the `#fresh` flight key is V250-6b's) | `serve(route: str, compute: Callable[[], dict], *, scope: BookScope \| None = None, variant: str = "") -> dict`; `live_view_fingerprint(spec: ViewSpec) -> str` (memoised per request on `flask.g`); `request_view_state() -> str` (`hit\|miss\|off`); Server-Timing gains `view;desc=<hit\|miss\|off>`; request header `X-Swingbot-Fresh: 1` forces the miss path |
| V250-16 | Dashboard composes stored ledger blocks with the live overlay | 5 | sonnet | M `swingbot/admin/api_v1/dashboard.py`, M `tests/admin_perf/test_dashboard_compose.py`, C `tests/admin_perf/test_dashboard_prebuilt.py` | none new (uses `prebuilt_read.serve`, `dashboard_ledger.ledger_blocks`, `live_overlay`, `compose`) |
| V250-17 | Fingerprint ETags and 304s on the prebuilt analytics routes | 5 | sonnet | M `swingbot/admin/api_v1/conditional.py`, M `swingbot/admin/api_v1/prebuilt_read.py`, M `swingbot/admin/api_v1/analytics.py`, M `swingbot/admin/api_v1/cancel_precision.py`, M `tests/admin_perf/test_conditional_routes.py`, C `tests/admin_perf/test_prebuilt_etag.py` | `conditional(route_key, admit, *, inputs_fn: Callable[[str, Mapping], tuple] \| None = None)`; `prebuilt_read.etag_inputs(route_key: str, args: Mapping) -> tuple`; Dashboard excluded (documented in `EXCLUDED`) |
| V250-18 | Equity candles memo | 6 | sonnet | M `swingbot/admin/api_v1/equity.py`, C `tests/admin_perf/test_equity_candle_memo.py` | `_candle_memo_key(tf: str, basis: str) -> tuple`; `_CANDLE_MEMO` (bounded, 32 entries); `reset_candle_memo() -> None` |
| V250-19 | Phase B acceptance on production | 6 | sonnet | M spec (`## Results (Phase B)`), M `docs/superpowers/plans/2026-11-25-v250-admin-server-cost-and-prebuilt-views_0-index.md` (`## Handoff` closing note only) | spec lines `phase B deployed: <sha>`, `full pass: <s>`, `close-to-rebuilt: <s>`, dropped keys (if any) |

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_1-baseline-and-read-scope.md` | V250-1, V250-2, V250-2b, V250-3 | Characterization goldens, production before-profile and churn probe, read scope on every analytics route, one plan load in by-dimension |
| 2 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_2-resampling-and-single-flight.md` | V250-4, V250-5, V250-6, V250-7 | New vectorised bootstrap and its two admin call sites, single-flight, Phase A after-profile |
| 2b | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_2b-variance-band-gate.md` | V250-5b | Variance-band distribution and mutation checks, spec gate on the pinned book, pass rate, draw ladder (split out of V250-5, 2026-11-30) |
| 2c | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_2c-single-flight-review.md` | V250-6b | Single-flight held-request cap (7) and `#fresh` flight key, with the review's two test strengthenings (split out of V250-6's review amendment, 2026-11-30) |
| 3 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_3-bodies-into-core.md` | V250-8, V250-9, V250-10 | By-dimension/heat-grid, variance-band/exit-quality/cancel-precision bodies and Dashboard ledger blocks move into `core/analytics` |
| 4 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_4-fingerprints-and-refresher.md` | V250-11, V250-12, V250-13, V250-14 | Fingerprint SQL and switch, view registry and keys, bars signature and stale discard, inner-tick poll |
| 5 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_5-admin-reads.md` | V250-15, V250-16, V250-17 | Stored-view read path, Dashboard composition, fingerprint ETags |
| 6 | `2026-11-25-v250-admin-server-cost-and-prebuilt-views_6-candles-and-acceptance.md` | V250-18, V250-19 | Equity candle memo, Phase B production acceptance |

## Handoff

Decisions the index writer took from the spec and brief (2026-11-26); every part honours them.

1. **The ledger is at 20 of 20 rows (V250-2b used the one split).** Any further split would breach the cap and is a `SCOPE` return, never a raised cap. Part writers keep tasks near 14 KB.
2. **Characterization goldens (V250-1).** `golden_seed` alone may not reach variance-band's `MIN_DAYS = 100` / `MIN_WEEKS = 20`; V250-1's `analytics_seed` fixture monkeypatches `analytics._closed_book` with a deterministic book of at least 130 trading days (the `_book` shape in `tests/admin/test_api_v1_analytics_variance_band.py`) and `cancel_precision._bar_loader` with `golden_book.bars()`, so band edges are actually exercised. Recorded with `ADMIN_PERF_RECORD=1` on the unchanged tree, committed before V250-3 starts.
3. **Phase A deploys on its own (partner confirmed 2026-11-26).** V250-7 needs production numbers for the deployed Phase A. The controller merges V250-1..V250-6b to `main`, pushes, watches CI and deploys (no `VERSION.json` bump; `/close-out` bumps bot patch once at the end), then dispatches V250-7. V250-7 returns `BLOCKED:` if the production image lacks V250-6 or V250-6b; there is no local-only fallback.
4. **`week_cluster_bootstrap_sums` reproduces the old pick matrix.** It draws `rng.integers(0, n_weeks, size=(n_resamples, n_weeks))` from `default_rng(seed)` exactly as the old function, then sums per-week columns, so with the same seed the draws are the same weeks; only float summation order differs, and the sample statistics (computed outside the bootstrap) are untouched. Statistics that need item order (none of the two admin call sites do) are out of scope for the new function.
5. **Cancel-precision's prebuilt membership** follows V250-2's verdict `filled-plans churn`: `no` → `CANCEL_PRECISION_PREBUILT = True`; `yes` → `False` and it stays on the Phase A path (spec § B7.8). `non-open trades churn: yes` is a `BLOCKED:` back to the partner (the trades fingerprint premise fails). `bar writes move mtime_ns: no` makes V250-13 add `st_ctime_ns` to each file tuple (`data_store._frame_signature` already reads it).
6. **Fingerprint SQL shape.** Trades: `count(*)` and `md5(coalesce(string_agg((to_jsonb(t) - 'updated_at')::text, '|' ORDER BY trade_id), ''))` over `status <> 'open'` (whole row, `updated_at` excluded: V218-1). Plans: the same over `status IN ('CLOSED','CANCELLED')` whole rows, plus `FILLED_PLAN_FIELDS` of `ACTIVE`/`PARTIAL` plans (the fields `cancel_rows.filled_rows` reads — V250-11 derives the list from that function). Journal: whole rows. Account: all `account` rows plus `json.dumps` of `CONFIG_KEYS` values, sorted. FX: `fx_daily_rate_repo().version()`. V250-11 confirms the exact DB spelling of plan statuses before writing the SQL.
7. **`benchmark.spy_cum` is never produced** (`git grep spy_cum` finds only the reader in `page_bodies.py`), so performance has no benchmark input. V250-10 checks whether the Dashboard's `get_extended_stats` call reads any market data; if it does, that block goes to the live overlay.
8. **Stored-key format.** Existing keys stay: `analytics.performance:<ledger>` and `analytics.equity_curve:<ledger>` are the `scope=all` views. New: `analytics.performance:<ledger>:<preset>` and `analytics.equity_curve:<ledger>:<preset>` (preset `30d|90d|ytd`), `analytics.by_dimension:<dim>`, `analytics.heat_grid`, `analytics.variance_band`, `analytics.exit_quality`, `analytics.cancel_precision`, `dashboard.ledger:<mode>`, `sig.daily_bars`. `_SNAPSHOT_KEY` gains exactly these; `SNAPSHOT_ROUTES` and `test_snapshot_routes_follow_the_measured_verdicts` are extended in the same commit with a line in the v204 results doc citing this plan.
9. **Safety-net cadence submits only stale views.** `due_keys` on cadence still runs, but for registry views it submits a key only when its stored fingerprint differs from live or the row is missing; the old non-view keys (`risk`, `analytics.snapshot`, `calendar.pnl:*`) keep today's behaviour.
10. **Market meta on a hit.** A stored row carries `inputs["tickers"]` (the closed tickers); a hit builds `market_meta` with `request_market_meta(fx_missing=doc["fx_missing_count"], tickers=inputs["tickers"])`, so a hit loads no table. `generated_at` on a hit is the row's `computed_at`; on a miss, the compute time. Any clock-derived `asof` is computed live (V250-15 pins each route).
11. **Dashboard realized.** Closed-trade realized is a ledger block; scale-out legs of still-open trades are live overlay (spec § B7.1). The composition must equal today's body byte for byte on the golden book; if float summation order makes that impossible, V250-10 sums legs in today's order inside `compose` from per-leg lists the ledger block keeps, and records the choice.
12. **ETags.** Fingerprint ETags apply to the prebuilt analytics routes only; eligibility is `config.ADMIN_PREBUILT_VIEWS == "on"` and no `X-Swingbot-Fresh: 1`, independent of the store-snapshot listener. The Dashboard is excluded (its overlay changes with every quote); `test_conditional_routes.py`'s `CONDITIONAL` set is extended in the same commit.
13. **Client-side measurement.** v249's Playwright script (`scripts/dev/admin_data_layer_timing.py`, v249 V249-1/1b) is not built yet. V250-19 runs it only if it exists on `main`; otherwise it records server-side numbers only and leaves Goal 3's page-load number to V249-1b, whose ledger row already re-baselines after v250.
14. **Release note.** `/close-out`'s bump note must say the confidence bands of variance-band and cancel-precision were re-drawn once; V250-19 writes that sentence into the spec's `## Results (Phase B)` for close-out to copy.
15. **Skills to align at close-out** (`/close-out` Step 5b): any skill citing `default_view_body`, `_stored_view`, `market_values.read_snapshot` for analytics, `_soak_for`, or the admin snapshot key list.
16. **Single-flight decorator order (set by V250-6).** `@api_v1.route` / `@require_auth` / `@conditional` (V250-17) / `@single_flight.flight` / `@read_scope`, on all 16 analytics GETs and cancel-precision. A V250-15 stored-view hit also passes through the flight (it only merges identical concurrent requests). `ApiError` takes `headers=`. The flight key omitted `X-Swingbot-Fresh`; resolved as recommended (a forced-fresh request never joins a normal build) and, after the V250-6 task review, implemented by V250-6b, not V250-15 (Handoff 23).
17. **Variance-band tolerance test uses a chosen frozen book (panel point).** Prototyped on 48ca87c6: the chunked outer loop matches the old distribution (12-seed means, max z 1.94), but on 4 of 6 natural book variants one p95 edge fell outside the five-old-seed spread; V250-5 pins the passing variant (300 trades, 45 weeks). Picking the book after seeing results is a selection effect, so V250-5 also carries a distribution-equality test and keeps spec § A3's fallback ladder (2x, 4x draws, then the old loop). The quant-engineer panel seat should review this before V250-5 is implemented. Local gain is modest (3.71 s to 2.74 s); cancel-precision intervals are exactly equal and its `figure()` is about 18x faster. **Reviewed 2026-11-30 (quant-engineer panel; partner: strengthen the tests, keep the speed-up, tolerance numbers and pinned book).** The 4-of-6 claim recorded no variants, parameters or command and is withdrawn. V250-5 now carries deterministic tests (picks stay in their set, distinct sets per chunk, `_lay_out` equals concatenation, per-chunk p95) and an exact `expr.ci` case on a book straddling zero; the task passed 20 KB and was split: V250-5b (Part 2b) carries the 20-seed distribution test with two required mutation checks (shared week set per chunk, no outer resampling), then the tolerance test as the spec gate on one pinned book, not correctness evidence, a re-runnable `pass_rate(30)` (panel: h=20 69 %, h=50 78 %, both 54 %; scratch on the plan code: 80 %, 73 %, 60 %), and the 2x/4x ladder with `OUTER_FACTOR` reaching the new call while the reference stays at 200 and the 5 s CPU bound holds.
18. **Part 3 outputs (V250-8..10) for parts 4-6.** Widened, backward-compatible signatures: `exit_quality_body(scope=None, *, all_raw=None)`, `cancel_precision_body(*, generated_at, plans=None, loader=None)`, admin `live_overlay(mode, all_raw, *, window=None)`. Builders (V250-11/12) call `view_bodies.by_dimension_body(BookScope(), dim)`, `heat_grid_body(BookScope())`, `variance_band_body()`, `exit_quality_body()`, `cancel_precision_body(generated_at=...)` and `dashboard_ledger.ledger_blocks(mode)` per `LEDGER_MODES`; store `ledger_blocks` exactly as returned (one record per realized leg, never sums). Dashboard and day-scoped blocks put `berlin_date(now)` in their inputs; only cancel-precision returns a `generated_at`. Coverage (V250-12): by-dimension `strategy` reads `PlanStore().all()`, exit-quality reads `JournalStore().entries`, cancel-precision reads `PlanStore().records()` plus bar files via `bar_loader`. V250-16: `/dashboard` goes through `_ledger(mode, window, all_raw)`; swap in the stored block only when `window is None` (`range` is never stored); `compose(stored_ledger, live_overlay(mode, all_raw))` needs same-mode inputs, the overlay carries `_order`, and a hit still loads trades (served from the store snapshot). V250-10 deletes the dead `get_stats`/`get_extended_stats`/`_scope_trades` path. By-dimension and heat-grid leave the complexity baseline in V250-8, so Phase B keeps them under 15.
19. **Part 4 choices (V250-11..14, 2026-11-27).** `fingerprints.combine` also hashes a `code_token()` (VERSION.json, the badge registry JSON, every `.py` under `core/analytics` and `core/tracking`), so a deploy invalidates every stored view. The `fx` fingerprint covers `fx_daily_rates` plus `quote_currencies` (symbol, code). Preset scopes resolve on the Berlin date: between Berlin and UTC midnight a SPA preset request (UTC date) takes the miss path -- accepted, correct but slower. `CANCEL_PRECISION_PREBUILT` is `"analytics.cancel_precision" in SNAPSHOT_ROUTES`. V250-12 also edits `docs/superpowers/results/2026-10-29-v204-measure-first.md` (Handoff 8's verdict lines). V250-12/13 return `BLOCKED:` until V250-2b's verdict lines are in the spec.
20. **Switch defaults to `on` (spec § B, `.env` schema).** The real `builders()` then return the prebuilt keys, so any admin_snapshots test that runs every real builder may need `ADMIN_PREBUILT_VIEWS=off` in its fixture (V250-14 does this for `test_snapshot_schedule.py`); implementers of V250-12..14 check the other admin_snapshots test files for the same.
21. **Part 5 choices (V250-15..17, 2026-11-27).** Handoff 16 resolved as recommended: a forced-fresh request never joins a normal build (`request_key()` gets a `#fresh` suffix; moved to V250-6b on 2026-11-30, so V250-15 no longer edits `single_flight.py` -- Handoff 23). `view;desc`: `off` = switch off or no matching view (e.g. a filtered scope), `miss` = view exists but its row is missing, stale, unreadable or bypassed by the fresh header; requests that never reach `serve` carry no token. With the switch `off` every route reads exactly as today (v204 `default_view_body` included). The ETag hashes `build_version()` with the fingerprint. V250-16 returns `BLOCKED:` rather than raising `test_budgets.py`'s statement budget if the Dashboard's two extra statements exceed it.
22. **Part 6 choices (V250-18..19, 2026-11-27).** Candle memo keys follow spec § B7.4: mtm on `equity_samples_fp(<sources>)`; realized on `read_all()["trades"]`, `["account"]`, `trades_repo().version()` and `store_generation.generation("trades")` (open trades' banked legs are outside the closed-book fingerprint); `limit`/`before` stay out of the key. `ADMIN_PREBUILT_VIEWS=off` also bypasses the memo, so the switch rolls back all of Phase B (spec § Load and rollback; controller accepted). V250-18's commit subject must carry `(V250-18)` (V250-19 checks the production image by it). If the full pass exceeds 120 s, V250-19 records the 12 `{performance,equity_curve}:{weak,both}:{30d,90d,ytd}` keys as `dropped keys: ... (pending a registry change)` and returns `BLOCKED:` -- the `prebuilt_views` change is a controller follow-up. Handoff 13 is superseded: v249's `scripts/dev/admin_data_layer_timing.py` is on `main`, and V250-19 runs it.
23. **V250-6 task review amendment (2026-11-30; partner: "Fix both now", before the Phase A deploy).** (1) Single-flight capped builds but not the requests blocked on them: a slot-waiting leader or a waiter holds a request thread for up to 25 s, so eight cold requests could hold all eight ordinary threads. V250-6b adds `MAX_HELD_REQUESTS = 7` and answers the next request 503 `busy` at once. Seven is the most single-flight GETs one cold page load or tab switch fires (`frontend/src/app/stores/analytics.store.ts`, Attribution tab: by-dimension x4, heat-grid, strategies, performance) and leaves one thread free; the partner accepted that, with no auto-retry in the web app, a concurrent tab or user can see a 503 in a panel. (2) The `#fresh` flight key moves from V250-15 to V250-6b. (3) Two test strengthenings: failing builds free their slots; two waiters get distinct copies. V250-6 is not re-run; dispatch V250-6b next.
