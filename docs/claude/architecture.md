# Architecture

Referenced from the root `CLAUDE.md`. Read this before touching
`swingbot/core`, `plan_engine`, or the scanning pipeline.

## Module map

- `swingbot/core/` is business logic with **no Discord dependency**;
  `swingbot/commands/` is the Discord command layer; `swingbot/admin/` is the
  Flask **API** (`admin/api_v1/`) plus the server side of the Angular SPA
  (`admin/spa.py`), whose source lives in `frontend/` and is built by a Node
  stage in the Dockerfile. The Jinja UI `admin/` used to render was deleted
  2026-08-14; `admin/queries.py` holds the read-side helpers the API kept
  using when `pages.py` went. `bot_core.py` owns the shared bot instance and
  hot-reload handler.
  `core/` is fully packaged (v27 repo restructure, 2026-08-15) — no flat
  `.py` modules remain under it, only ten subpackages: `core/marketdata/`
  (fetching and caching: both OHLCV caches, the v162 Alpaca history store
  `history_store.py`, the training-data switch `training_data.py`, and since
  v190 the PIT store's integrity reader `pit_integrity.py`; instrument v3
  selects that store through `training_data.select(name, store, until)`;
  v205 `fx_daily.py`, the admin's one FX rate per pair per Berlin day: the
  rule `rate_before` and the `fx_daily_rates` memo), `core/market/`
  (everything computed from bars — indicators, levels, strategies, entry
  filters; v191 `atr_band.py` is the pure ATR-band stop arithmetic shared by
  admission, the builder, the live scan and the replay), `core/planning/`
  (plan construction, lifecycle and sizing —
  `plan_engine.py`, `plan_manager.py`, `plan_store.py`), `core/backtesting/`
  (offline replay, walk-forward and the validation registry —
  `backtest.py`, `backtest_wf.py`, `backtest_scenarios.py`, `registry.py`,
  `shadow_log.py`), `core/tracking/` (the trade log's write path —
  `performance.py`, `retrospective.py`, `risk_metrics.py`; v172 `equity.py`
  sits here but is a read model, not part of that write path: the one equity
  definition — main-book realized legs walk plus open-position unrealized —
  shared by the equity recorder, the backfill and the admin), `core/infra/`
  (JSON, locks and delivery channels — `jsonio.py`, `state.py`,
  `notifier.py`, `silent_channel.py`; v205 `read_memo.py`, the opt-in
  `contextvars` memo that loads each store once per admin GET request,
  switched on only by `@read_scope`; v218 `store_generation.py` and `store_snapshot.py`,
  the admin-only per-process snapshot behind that memo, see `ADMIN_STORE_SNAPSHOT`), plus the four that predate the
  restructure: `core/edge/`, `core/scanning/`, `core/analytics/`,
  `core/charts/`, and `core/presentation/`. `presentation/` owns every
  Discord colour, glyph, number format and embed part: pure `tokens.py`,
  the v110 notification registry `kinds.py` (six families, one `Kind` per
  pushed event, the stripe ramps — the only styling path for pushed
  messages), phone-safe `ansi.py`, then whole embed parts in `components.py`
  (including `PushEmbed`, whose push line every sender passes as `content`). Nothing
  outside it may touch `discord.Color`; its AST guard enforces that boundary.
- **Frontend (`frontend/`, the admin SPA).** **Spacing between panels (v89):**
  one token, `--section-gap`; workspaces stack panels in `.sb-stack`/host
  grids; panels never own outer margins, bar the v252 phone inline bleed that
  runs `sb-panel` edge to edge (never a vertical margin). Component styles
  live in `<base>.component.scss` (`@use 'sb' as *;` for the mixins in
  `src/styles/`); control corners read `--panel-inner-radius`. Enforced by
  `frontend/src/app/ui/spacing.spec.ts` and
  `frontend/src/app/workspaces/workspace-gaps.spec.ts`; measured live with
  `scripts/dev/ui_spacing_audit.js`.
- **`swingbot/core/db/`** is the PostgreSQL persistence boundary (v67, made the
  only store by v116). Its SQLAlchemy Core repositories (`repositories/`) split
  flat store records into promoted columns and a `doc JSONB` payload
  (`codec.py`, `doc_fields.py` for rename/drop of doc fields), then merge them
  back so callers keep their existing dict contract. Nothing outside this
  package imports SQLAlchemy. **Every table registered in `schema.PROMOTED`
  is Postgres-only**: no JSON file backs a trading or operational store, there
  are no stages or dual writes, and a database write failure raises instead of
  falling back (`write_failure.py`: `StoreWriteHalt` pauses scanning at
  issuance). Live updates to the admin SPA are LISTEN/NOTIFY triggers
  (`notify.py`, table-to-concern map in `events.py`); the four sources that
  stay files (`analytics_snapshot.json`, `scan_snapshots.json`,
  `scan_telemetry.jsonl`, `.env`) call `notify.publish` themselves
  (`events.FILE_PUBLISHERS`). Rollback is point-in-time
  (`scripts/ops/rollback_to.sh`, `docs/deploy/DEPLOY_HETZNER.md`); shape
  changes are Alembic revisions (`docs/claude/schema-evolution.md`). Alembic
  revisions are explicit, part-prefixed ids.
- **`swingbot/core/edge/`** (edge-engine-v4, current active work area) is
  growth/risk math, mostly pure functions: `sizing.py` (fractional-Kelly, vol
  targeting), `heat.py` (portfolio heat cap), `correlation.py` (cluster
  exposure), `ruin.py` (Monte Carlo), `growth.py` (log-scale growth path),
  `regime2.py` (4-state classifier), `factors.py` (RS percentile, sector RS),
  `gates.py` (gap model, earnings blackout), `frictions.py` (slippage +
  commission). Many ship **deliberately unwired** — tested pure functions
  landed ahead of the task that wires them into the scan path. Before "fixing"
  a seemingly-dead edge function, grep the plan for its wiring task.

## Shared market-data layer (v171)

Every Alpaca and yfinance request in `swingbot/` (bot, spawned `_run_bounded` workers, admin) goes through `swingbot/core/marketdata/shared/`: `kinds.py` (data kinds; askers with priority 1-5 and freshness windows), `layer.py` (`get`: Postgres cache, cross-process lease single-flight, batching; `lease`: bar writers), `budget.py` (one token bucket per provider shared by every process, tier reserves 0/0/0/25 %/50 %, shared breaker), `counters.py` (D9 hourly counts in `market_fetch_counts`) and `tape.py` (the bot's index tape feed). Its tables (`market_cache`, `provider_budget`, `market_fetch_counts`) are reached only through `core/db/repositories/market_shared.py` over `core/db/side_engine.py` (autocommit, 250 ms statement timeout), and every touch fails open. Provider calls stay in provider functions (`providers/`, `yf_safe.py`, `data.py`, `data_store.py`, `data_refresh.py`, `daily_delta.py`, `events.py`), which take their budget token at the call site at `router.current_asker()`; `tests/marketdata/test_fetch_layer_guard.py` fails any direct use elsewhere. The D5 rebuild is `core/planning/rebuild.py`, fed by `core/scanning/requote.py`. The admin's reload mark and page readers are `swingbot/admin/freshness.py`. Flags: `MARKETDATA_LAYER` (`off`/`count`/`on`), `DAILY_DELTA_FETCH`, `PLAN_REBUILD_ENABLED`, `TAPE_SHARED_ENABLED`; each off restores the pre-v171 path. Traps: `known-traps.md` § Shared market-data layer.

**Async scan fetches (v262).** With `MARKETDATA_ASYNC=on` the scan's network fetches (live prices, cold and delta daily bars, sector frames) run on `core/marketdata/md_loop.py`: one daemon thread per process with an asyncio loop, never the Discord loop. `md_loop.run(fn, deadline_s, label)` blocks with a hard deadline (None on timeout), `submit` does not block; a 1 s heartbeat feeds a 10 s stuck-loop watchdog that restarts the loop, and two restarts in one scan switch the rest of that scan to the sync path (`md_loop.sync_fallback()`). On the loop, `providers/alpaca_async.py` (`AsyncAlpaca`, HTTP/2 httpx, at most `MARKETDATA_ASYNC_CONCURRENCY` requests in flight) takes one shared budget token per request through `md_loop.take`, which runs `budget.take` on a 2-thread executor, never on the loop thread. The router keeps its one routing logic: the scan passes `ask=`/`ask_bars=` hooks (`core/scanning/fetch_async.py`) instead of the sync Alpaca call, and yfinance stays in a spawned process (`fetch._run_bounded`). `marketdata` never imports `scanning`. `shadow` (soak only) serves the scan from the sync path and refetches on the loop at `Asker.SCAN_SHADOW` (tier 5), compared by `core/scanning/async_shadow.py`; `scripts/reports/async_shadow_report.py` gives the switch verdict. The stop monitor and the live-price loop stay on `_run_bounded` until v263. At alert time `core/planning/freshness.py` decides staleness (60 s regular, 5 min extended, futures on their own clock) for `Requote`'s one refetch per ticker and renders the label Discord and the trades API show. `market_context.block_for(spy_df)` computes the SPY context once per scan for every `attach` caller.

## Entry-signal single source

- **Entry signals have a single source:** `swingbot/core/market/entry_filters.py`
  is consumed by BOTH the backtest (`backtest._vectorized_entries`) and the
  live scanner (`signals.py`). Change a filter there and both worlds change
  together — that is the point. Per-strategy tunables live in its
  `DEFAULT_PARAMS`; direction/horizon restrictions in
  `strategy_types.STRATEGY_GATES`.

## NO-LOOKAHEAD

- **NO-LOOKAHEAD RULE (law):** entry conditions may reference only the current
  bar and earlier (`shift(+n)`, trailing rolling windows). Every boolean gate
  is `.fillna(False)` — a gate that cannot be computed yet blocks entries,
  never passes. New gates need a truncation test (`full.iloc[:-1] == trunc`).

## Plan engine, registry and scan pipeline

- **Plan Engine v2** (`swingbot/core/planning/plan_engine.py`): `TradePlanV2`
  with lifecycle `PENDING → ACTIVE → PARTIAL → CLOSED/CANCELLED`, per-strategy
  sizing builders, and the exit simulator (TP1 = win; scale-out banks 50% at
  TP1, stop to break-even, runner rides to TP2 with a chandelier ATR trail).
  `swingbot/core/backtesting/backtest.py run_backtest(..., exit_model="v2",
  scale_out=True)` uses the same simulator, so live behavior equals
  backtested behavior. That is an **invariant this repo maintains, not one the code structure guarantees**: the live path polls a tape every 60s while the simulator walks daily bars, and v64 fixed extended-hours prints and sampled-tick stop fills. Any new live-path exit rule must name the simulator line it matches.
  Plans: under `instrument=resolve("v2")`
  (`backtesting/instrument/contract.py`, v136/v137) every plan is built by
  `builders.build_strategy_plan` on the frame truncated at the signal bar; the
  v1 instrument (the default until the v136 cutover) keeps its frozen
  `_v1_plan_levels` path, pinned by `tests/backtesting/instrument/test_v1_golden.py`.
  **Exception, by explicit trader decision (2026-09-10):** the runner's stop
  and TP2 checks in `_step_partial`/`_extended_candidate_partial` no longer
  wait for the session after TP1 fires (v64's `runner_floor_session` guard,
  "same-session moved stops") — they fire the instant price crosses, same
  session or not. A production runner (NBIS, 2026-09-08) spiked through TP2
  and back within the TP1 session and had to be closed manually, giving back
  real gains; the trader chose to accept the resulting live/backtest
  divergence on this one rule rather than keep eating that cost. The
  simulator (`plan_engine._scale_out_exit_walk`) was deliberately NOT
  changed to match — re-measuring its numbers is a backtest re-registration,
  not a quick edit; see `backtest-methodology.md`.
  v70 then reopened exactly one capability outside those hours: `poll()` gates
  three ways (quiet window → nothing; regular → the full `_step()`; otherwise
  → `_step_extended()`), and the extended branch may only close a plan that
  has finished — a confirmed stop breach, or the last remaining target — after
  `EXTENDED_HOURS_DEBOUNCE_TICKS` consecutive polls agree. Break-even arming,
  TP1 partials, the chandelier ratchet and pending fills stay regular-hours
  only, so the simulator still has nothing to match outside 09:30–16:00 ET.
  `planning/plan_manager.py` +
  `planning/plan_store.py` drive the live lifecycle from the 60s monitor;
  after each tick `trade_monitor` hands its own live prices to
  `commands/scanning/equity_recorder.py` (v172: one equity sample per 5 min in
  the regular session, no market-data call of its own, skipped when open
  positions have no prices);
  `backtesting/backtest_scenarios.py` replays the confluence scan
  historically.
- **Confluence ATR-band path (v191, off by default).** With
  `CONFLUENCE_ATR_STOP_FLOOR` above 0, `levels.build_scenarios(..., band=)`
  drops the percent stop gates and stamps `Scenario.atr14_pct`;
  `builders.build_confluence_plan` asks `_plan_geometry` for the band stop
  (arm R re-selects TP1, arm K keeps today's TP1 and drops under the minimum
  R:R); `analyze.attach_plan_v2` stamps the band sizing before its dollar
  check (`_sizing_reject_reason`). Trap list and coupling:
  `known-traps.md` § Confluence ATR-band stops (v191).
- **Badges/registry:** `swingbot/core/backtesting/validation_registry.json`
  (loader: `backtesting/registry.py`) stamps every v2 plan ✅ VALIDATED or
  ⚠️ WEAK with real out-of-sample stats. It is regenerated ONLY via
  `run_backtest_range.py --emit-registry` (or `--from-json` replay of a saved
  run) — never hand-edited. WEAK strategies are **never suppressed**; they
  emit plans with a caution block (user requirement).
- **Scan pipeline:** `swingbot/core/scanning/engine.py` (crawl → analyze →
  dedup → alert) and `scanning/embeds.py` (pure presentation).
  `plan_numbers_for_display()` in embeds.py is THE cutover switch deciding
  whether alerts show legacy scenario numbers or v2 plan numbers — route any
  new consumer of plan prices through it. Rollout flags (`PLAN_ENGINE_V2`
  off/shadow/on, `SCALE_OUT_ENABLED`, `INTRADAY_MANAGER_V2`) are documented in
  the README; `shadow` mode logs to `data/shadow_plans.jsonl` via
  `backtesting/shadow_log.py`.
- **Market-on-open path (v192, off by default).** With
  `MARKET_ENTRY_NEXT_OPEN` on, the builders build market plans PENDING
  (`gap_reclaim.stamp_next_open`); `planning/gap_reclaim.py` is the one pure
  rule (tick, `a_t`, `X`, `decide_at_open`) shared by the replay
  (`planning/market_next_open.py`, dispatched from `exit_sim._market_exit`)
  and the live step (`planning/market_open.py` session timing,
  `PlanManager._step_market_open`). `GAP_RECLAIM_ATR` adds the reclaim
  veto. Traps and coupling: `known-traps.md` § Market-on-open and the
  gap-reclaim veto (v192).
- **23h plan lifecycle (v267).** Under v266's `SESSION_MODEL=23x5` every plan
  is modelled as the orders the broker rests through the night.
  `planning/ext_prints.py` (pure: print filter, `PrintObs`, minute-bar
  observations, fill prices) and `planning/ext_feed.py` (`ExtFeedMixin`, the
  outside-regular feeder over `router.minute_bars_since`) feed
  `PlanManager._stop_hit` / `_stop_fill` / `_target_hit` / `_target_fill`;
  `plan_manager.ext_phase` and `plan_manager.resting_model` are the only two
  predicates. `planning/net_r.py` books R once, net of frictions;
  `edge/issue_gate.py` rejects on heat (resting plans included) on every
  issue path and stamps `ext_eligible`; `edge/ext_brake.py` is the DB brake
  on extended-hours entries; `presentation/order_line.py` is the order line
  of the ticket and the trades API. Outside regular the live path diverges
  from the daily-bar simulator **by design**: `analytics/rth_counterfactual.py`
  (refresher `rth_cf.py`) replays each plan on RTH bars into `plan_rth_cf`,
  and `analytics/rth_pairs.py` pairs the arms for the one-shot N = 100
  verdict. The half-tick and strict-limit rules stay one copy in
  `backtesting/instrument/fills.py`. Traps: `known-traps.md` § 23h plan
  lifecycle (v267).
- **Opex-day caution (v44):** `swingbot/core/market/opex.py` holds both the
  US options-expiration calendar (`opex_tier` -> `"monthly"`/`"weekly"`/None,
  stdlib only) and the policy built on it — effective confidence/confluence
  thresholds, the near-close suppression window, the ATR stop and position-size
  multipliers, and the embed badge. Behind `OPEX_CAUTION_ENABLED`, default off,
  and the flag is re-checked in `_resolve()` so passing an explicit tier cannot
  bypass it. Deliberately **not** a `market_context` CTX column: `market_context.get()`
  returns None whenever `REGIME_GATES_ENABLED` is off, which would let an
  unrelated flag silently disable this one.
- **Bear-regime shadow (v239).** `core/market/bear_regime.py` (pure
  `classify` -> `RegimeDay`, frozen `Final` constants, `shadow_action`) and
  `core/market/regime_episodes.py` (two-session confirmed episodes) label the
  coming NYSE session `D` from completed daily SPY and ^VIX bars dated `<= s`.
  `scanning/regime_calendar.py` gives the half-day-aware `(s, D)` pair and
  the completed-bar cut; `scanning/regime_scan.regime_for_pass` computes or
  reads `D` once per pass, writes `market_regime_days` once
  (`MarketRegimeRepository.insert_once`) and only the winning insert enqueues
  the `bear_regime` notice (`scanning/regime_notices.py`).
  `planning/params.regime_asof` + `stamp_entry_context` stamp `bear_regime` /
  `regime_action`; `presentation/regime_text.py` is the one vocabulary for
  the alert `Trend` line, the notice, `GET /api/v1/market/regime` and the SPA
  banner/chip. Shadow only: nothing blocks, sizes, scores or cancels a plan.
  `BEAR_REGIME_MODE=off` is byte-identical (no fetch, row, stamp, line,
  notice or banner). Drift guard: `scripts/reports/regime_parity.py`.
  The alert `Trend` line is one helper, `alert_embeds.regime_fields(plan)`,
  called once in `build_embed` (inside `sections["plan"]`), `build_simple_alert`
  (both branches), `build_strategy_alert_embed` (after Ledger) and
  `build_strategy_simple_embed` (in the description); the execution ticket
  (`build_ticket_embed`) carries none. It reads only the stamped
  `entry_context` keys `bear_regime` / `regime_action`; with the mode off every
  embed is byte-identical (`tests/regime/test_regime_embeds.py`,
  `tests/regime/test_regime_off_byte_identical.py`).
  Evidence (v244): `scripts/research/regime_base_rates.py` labels SPY
  1993 → 2026-11-20 on a hash-pinned cache and reports episode durations,
  CORRECTION → BEAR conversion and forward returns (a DESCRIPTION, results in
  `docs/superpowers/results/2026-11-23-v244-regime-base-rates.md`);
  `scripts/reports/regime_shadow_report.py` prints N/WR/ExpR per stamped
  `regime_action` on closed main-ledger trades, `too few` under 30. Both are
  monitoring and description: neither is a screen or licenses B7–B9.
- **Early alerts and the stream monitor (v263).** Two switches, both `off`
  by default and both hot-reloadable. With `ALERT_EARLY_POST=on`, only the
  scheduled scan (`_session_scan_tick` → `_scan_and_send` → `_run_scan_posting_partial(early_post=True)`
  → `run_scan(early_post_wake=...)`) posts each alert as soon as its ticker
  is analysed. Manual `/scan`, recap, the admin-UI scan, the strategy pass and
  `short_run` keep the end-of-scan path. The switch is read once per scan,
  right after `_reload_config_before_scan()`. Pool threads only analyse and
  enqueue. One consumer thread (`early_post.EarlyPoster`, thread
  `early-post`) runs `_early_process` per ticker: `_merge_ticker`, then the
  shared per-item body `_build_alert` in the order requote → reversal
  settlement → heat against `cap × (1 − HEAT_EARLY_RESERVE_PCT/100)` →
  cluster → kill label → persist plan → outbox stub → `log_trade` → chart
  and embed → outbox fill → wake. After `map_tickers` returns, `_end_pass`
  runs today's best-first pass over held and undecided items at the full
  cap. An item whose ticker has an open trade of the other direction is a
  possible reversal: the consumer neither quotes nor builds it, and the end
  pass does both, so a held or suppressed flip never closes a trade. Alerts reach Discord through the durable `notify_queue` (kind
  `alert`, `alert_outbox.stub_alert`/`fill_alert`), drained by
  `deliver_lifecycle_tick` through `alert_delivery.send_alert_event` →
  `alerts._deliver_alert`, the same per-alert body `_send_alerts` uses. The
  consumer's `EarlySink.fill` calls `alert_delivery.waker`, which drains at
  once; the 30 s `config_watcher` call is the restart and retry path. With
  `STREAM_MONITOR=on` in the bot container only (`config.PROCESS_ROLE ==
  "bot"`), `stream_watch.StreamWatcher` holds one Alpaca IEX trades socket on
  its own thread and loop, 04:00–20:00 ET, over at most 30 symbols from
  `stream_levels.current_levels()`. A qualifying print that touches a level
  is a wake-up for `stream_monitor.stream_wake`. It runs `woken_pass` under
  `loops._MONITOR_LOCK`, the lock the 60 s `trade_monitor` tick also takes:
  the whole `run_manager_tick()` for plans, `_check_open_ticker` with a
  `monitor_quotes` price for non-plan trades. The 60 s poll stays as the
  backstop. Under `MARKETDATA_ASYNC=on`, `monitor_quotes` asks the v262
  `md_loop` (`plan_manager._monitor_quotes_async`) instead of a spawned
  process; spot metals keep the spawned worker. Traps:
  `known-traps.md` § Early alert path and the stream monitor (v263).
- Tests build OHLCV frames with `tests/conftest.py:make_ohlcv` /
  `make_trend_df` (columns `Open,High,Low,Close,Volume`, business-day
  DatetimeIndex) and `tests/helpers.py`. Read conftest before writing new
  entry/exit tests. Synthetic fixtures for entry filters usually need
  REPL-tuning until the ungated function actually fires — freeze the shape in
  the test with a comment once it does.
