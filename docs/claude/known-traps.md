# Known traps

Referenced from the root `CLAUDE.md`. Each of these has already cost a
session — read this before touching data caching, `scanning/scan_run.py`,
`alert_embeds.py`/`embeds.py`, or the scan loop.

## Two OHLCV caches

- **Two parallel OHLCV cache subsystems — do not conflate them.** Both now
  live in `swingbot/core/marketdata/` (v27 repo restructure, 2026-08-15).
  `marketdata/backtest_cache.py` → `data/backtest_cache/` (flat `TICKER.csv`,
  daily only, ~77 tickers, what every existing backtest/grid script reads).
  `marketdata/data_store.py` → `market_data/` (grouped by candle timeframe:
  `{timeframe}/{TICKER}.csv`, e.g. `market_data/daily/AAPL.csv`, ~521 daily +
  78 hourly, what the edge-engine tasks depend on -- and, since v47, what
  the live scan reads first). Both are gitignored. A third, research-only store joined them in v162
  (next bullet); it is the training data, not a cache.
  Check which one a script reads before pointing it at a path.
- **The Alpaca history store is the third store (v162), and the training data.**
  `data/market_data/{15min,hourly,daily}/{TICKER}.csv` sits under `data/`; it
  is NOT the root `market_data/` live cache, although the folder names match.
  Written only by `scripts/data/fetch_alpaca_history.py` (the VM backfill and
  the Sunday `--mode update` cron, `scripts/ops/install_v162_history_cron.sh`),
  read only through `core/marketdata/history_store.py` and
  `core/marketdata/training_data.py`. The live scan, `data_refresh` and
  `backtest_cache.ensure_cached` never touch it. SIP tape, `Adjustment.ALL`,
  from 2016-01-04 or listing. Intraday index = naive America/New_York
  wall-clock bar start (`Datetime`), daily = naive date (`Date`). `15min`
  stores all sessions and readers keep regular hours unless asked for
  `session="all"`; `hourly` is built from 30-minute bars, 09:30-anchored, and
  its last bar (15:30-16:00) is a half-hour. Each timeframe has a
  `_manifest.json` (per-ticker status, rows, SHA-256, identity check against
  `data/backtest_cache/`); `scripts/data/check_history_store.py` checks row
  counts against SPY's calendar and `--verify-hashes` the files. An update
  that sees any stored daily close move (a new split or dividend rescales the
  whole `Adjustment.ALL` history) refetches all three timeframes of that
  ticker together.
- **Which data a backtest reads is one switch (v162).** `TRAINING_DATA_SOURCE`
  (`alpaca` default, `yfinance`) is read by `fetch_backtest_data.load_cached`
  and `backtest_wf._frame_for`, so every training reader follows it;
  `--data-source` overrides it per run and `TRAINING_DATA_SOURCE=yfinance` in
  `.env` rolls everything back. Two cases mean yfinance without being told:
  env `BACKTEST_CACHE_DIR` set (the ext-cache screens and the v162 snapshot
  legs) and an explicit `--cache-dir`. `alpaca` with no `daily` manifest
  (a worktree, CI, a fresh checkout) **stops with an error naming the path**,
  never a zero-ticker run: pass `--data-source yfinance` or pull the store with
  `scripts/ops/pull_history_store.sh`. Tickers whose manifest status is not
  `ok` are left out, printed and written to the `<out>.provenance.json`
  sidecar next to every `--json` result. A run never mixes sources.
  Live badges (`get_badge`, the embed badge, the quality factor) always use the
  yfinance registry row, whatever the switch says; `merge_registry` refuses an
  alpaca VALIDATION row for a key whose yfinance VALIDATION shot is spent.
  `data/backtest_cache/` stays: it is the live bot's daily cache, the journal
  backfill's source, the `yfinance` training source and the identity-check
  reference.
- **The PIT Alpaca store is a fourth directory, chosen only by instrument v3
  (v190).** `data/market_data_pit/{daily,hourly,15min}/{TICKER}.csv` has the
  v162 store's layout and manifests, holds every `sp500_pit` member (delisted
  names included) from 2016-01-04 plus SPY, the regime ticker and every
  `data/universe/etfs.json` symbol, and lives on this laptop only (never the
  VM, no cron). `history_store.store_root("pit")` never reads
  `HISTORY_STORE_DIR`; `store_root()` (the watchlist store) still does. **No
  universe name and no environment variable selects it:** `sp500_pit` is v2's
  universe too, and `training_data.available_tickers()` feeds about a dozen
  scripts their universe, so a store chosen by name would widen them. Only
  `contract.resolve("v3").store == "pit"` selects it, inside
  `fetch_backtest_data.apply_data_source`, which also cuts every frame
  (SPY and the ETFs included) at `research_end`; pool workers receive the
  choice through `training_data.selection_args()`. **Integrity before use:**
  `scripts/data/check_history_store.py --pit` writes
  `data/market_data_pit/_integrity.json`; selection refuses without it and
  raises `StaleIntegrityError` once the daily manifest's sha256 differs from
  the one frozen in it, so a `--mode update` after a freeze stops every v3 run
  until the report is rebuilt. It carries **frame trims** (a reused symbol's
  foreign bars, MON after mid-2018, removed in `history_store.load` before
  any indicator reads them) and **signal-date cuts** (runs of more than 5
  missing sessions; dates whose trailing 60 sessions hold under 95% of their
  bars), subtracted from the membership spans. `flagged: no-reference` is
  admitted on the PIT store only; the watchlist store's `_manifest_exclusions`
  is unchanged. Renamed members map through `data/universe/symbol_aliases.json`
  (`fetch_alpaca_history.py --universe sp500_pit`). **One fetcher per root at
  a time:** each process rewrites the whole per-timeframe manifest, so two on
  one root lose each other's entries. **Worktrees:** both store roots resolve
  through `history_store.resolve_data_root`, so a worktree without its own
  `data/market_data[_pit]` reads the main checkout's; a directory that exists
  in the worktree wins.
- **The history store holds the same tickers as `data/backtest_cache/`:** the
  watchlist plus `MARKET_REGIME_TICKER`. The sector ETFs of
  `data/universe/etfs.json` (QQQ, IWM, DIA, the XL* funds, GLD, TLT) are in
  it only when they are on the watchlist, exactly as in `data/backtest_cache/`,
  so `run_backtest_range`'s sector-relative context is equally thin on either
  source. The weekly update follows the current watchlist: a ticker dropped
  from it stops updating and `check_history_store.py` reports it as ending
  early; a ticker fetched once with `--tickers` is not kept current unless the
  cron line names it too.
- **Spot metals are never cached under their own name (v109).** `XAUUSD` /
  `XAGUSD` bars are `GC=F` / `SI=F` bars × a live spot ratio
  (`marketdata/spot_metals.py`). Only the raw future is cached (`GC_F.csv`);
  `save_to_disk` and `data_refresh._merge_save` raise on a spot name, and
  `refresh_all`, `update_cache` and `backtest_cache.ensure_cached` map it to
  the future. A cached scaled frame would freeze one day's ratio into later
  levels. The scan crawl skips the disk cache for spot symbols entirely.
- **`market_data/` is timeframe-first, not ticker-first.** Folders are the
  semantic names in `data_store.TIMEFRAMES` (`monthly`, `weekly`, `daily`,
  `hourly`, `15min`, …); filenames are sanitized (`GC=F` → `GC_F.csv`, same
  scheme as `backtest_cache`). Every accessor takes EITHER the semantic name
  or the yfinance code — `load_from_disk(t, "1h")` and
  `load_from_disk(t, "hourly")` resolve to the same file. Go through
  `cache_path()`/`load_from_disk()`; never hand-build the path.
- **The bot self-refreshes this cache while running**
  (`core/marketdata/data_refresh.py`, driven by the `market_data_refresh`
  task loop in `commands/scanning.py`).
  Incremental and staleness-gated per timeframe (hourly 4h, daily 12h,
  weekly/monthly 24h), so most wake-ups cost no network. Flags:
  `MARKET_DATA_AUTO_REFRESH`, `MARKET_DATA_REFRESH_MINUTES`,
  `MARKET_DATA_TIMEFRAMES`.
- **Yahoo's intraday depth is a hard ceiling, not a tuning knob.** 1h serves
  ~730 *trading* days (~3 calendar years, measured); 15m/30m/5m only ~60 days;
  1m ~30 days. "Since IPO" hourly data does not exist from this source at any
  tier — only daily and coarser reach the listing date. Do not write a task
  that assumes otherwise.
  The research way past it is the v162 history store: Alpaca's SIP 15m and
  1h bars back to 2016 (training only, never the live scan).

## Legacy shims and silent no-ops

- **The legacy shims are gone — do not go looking for them.**
  `core/scan_engine.py` (an `import *` shim over `core/scanning/engine.py`)
  and `core/trade_plan.py` (a deprecated adapter over
  `planning/plan_engine.build_strategy_plan`) were both removed 2026-08-15 by
  the v27 repo restructure, alongside the `core/scan_embeds.py`,
  `core/confidence.py` and `core/regime.py` shims that predated them (those
  three had no callers left even before v27). Every call site now imports the
  real module directly — `from swingbot.core.scanning import engine as
  scan_engine` is the live equivalent of the old `scan_engine.py` shim import,
  keeping the `scan_engine.*` vocabulary at usage sites unchanged.
- **Sizing and embed-building happen in `core/scanning/scan_run.py`'s
  alert-building loop** (inside `_sync_run_scan`: the heat / cluster /
  kill-switch stamps, then `build_embed()` and `build_simple_alert()`) —
  *not* in `commands/scanning/alerts.py::_send_alerts`, which only posts
  already-built tuples. Wiring sizing there is a silent no-op. The v2
  ticket's share count comes from `plan_table._sizing_snapshot`, called by
  `execution_embeds.build_ticket_embed`.
- **Add embed fields through the `sections[...]` accumulator** in
  `core/scanning/alert_embeds.py::build_embed`, never a raw
  `embed.add_field()` — the latter breaks `presentation.SECTION_ORDER`
  (`core/presentation/tokens.py`).
- **Every pushed message is styled by `core/presentation/kinds.py` (v110)
  and built as a `PushEmbed`.** Send it with
  `channel.send(**ui.push_kwargs(embed))`. A bare `send(embed=embed)` still
  posts, but silently drops the push-preview `content` line, which is the only
  text a phone notification shows. Command replies call
  `apply_chrome(accent=…)` and are deliberately not registry-styled.
- **Scan-loop ordering invariant:** ticker screens (liquidity, data quality)
  go *after* `update_open_trades`/`_check_near_close` and *before* the
  new-signal horizon loop, so an already-open paper trade keeps being
  monitored for SL/TP even on a day its ticker fails the screen.

## Measured-empty tables

- **An empty config table is not automatically an unfinished one.**
  `strategy_types.REGIME_ALLOW = {}` with `REGIME_GATES_ENABLED` defaulting off
  reads like a stub someone forgot to fill. It is the **measured answer**: the
  v17 P2a harness (`scripts/data/fill_regime_allow.py`) ran the pre-registered rule
  across 78 tickers × 11 strategies × 10 horizons on TRAIN and no cell cleared
  it, recorded in `docs/superpowers/results/2026-08-08-regime-allow-train.md`.
  The spec pre-committed to accepting that outcome. Filling the table by hand,
  or re-running with looser thresholds, undoes a closed pre-registration —
  see `docs/claude/backtest-methodology.md`. **Before "finishing" any empty
  table or default-off flag, grep `docs/superpowers/results/` for its name.**

## Re-exports, stale prices and plan closes

- **An "unused import" here is often a deliberate re-export — check before
  deleting one.** A linter's unused-import list is not a delete list in this
  repo: `core/market/strategy.py` re-exports its `signals`/`strategy_types`
  split so `from swingbot.core.market.strategy import <anything>` keeps
  working, `core/scanning/engine.py` re-exports embeds symbols that callers
  reach directly now that the `core/scan_engine.py` `import *` shim is gone
  (removed 2026-08-15 by v27), and `admin/app.py` re-exports
  `docker_sdk`/`_SECTION_META` purely for `api_v1/system.py`. A
  2026-08-14 cleanup pass found **4 of 29** flagged imports were load-bearing
  this way. Before removing one, grep for both `from <module> import <name>`
  and `<module>.<name>` across `swingbot/`, `tests/` and `scripts/`. The known
  re-export blocks now carry `# noqa: F401` and a comment saying so — leave
  them.
- **`get_current_price()` serves a stale cached price by default — trading
  code must pass `allow_stale=False`.** The last-known-good fallback keeps a
  dashboard from blanking on one failed quote, and returns a price of any
  age. Anything that acts on the answer (the plan manager's `_price_fn`,
  `trade_monitor`, reversal and manual-close fills) passes
  `allow_stale=False` and skips on None: a repeated cached print counts as a
  fresh confirming tick for `EXTENDED_HOURS_DEBOUNCE_TICKS` (2) and fills at a
  price that stopped being current an unknown time ago (fixed 2026-09-11).
- **A trade row and its v2 plan close together, or the plan manager keeps
  managing a position that no longer exists.** `PlanManager.poll()` re-reads
  each plan after its price fetch (the admin closes plans from another
  process), `trade_monitor` ticks the manager even with no open trade rows,
  and `close_trade_reversed` closes the linked plan. A new path that closes
  a plan-linked trade row outside the manager must do the same
  (`performance._close_linked_plan_safely`).
- **Function names that don't exist** (plans and briefs guess wrong at these
  constantly — verify before use): there is no `market_events.days_to_earnings`
  (use `events.get_next_earnings_date` / `earnings_within_window`), no
  `jsonio.write_json` (use `atomic_write_json`), no `TradeLog().all_trades()`
  (use `get_trades(limit=None)`). **A plan file is a design document, not
  ground truth about the current code** — grep the symbol before you call it.
- Scans run through `map_tickers()` (`SCAN_WORKERS`, default 1 as of v56 --
  was 4, but measured directly against the real watchlist: cpu-time/wall-time
  stayed ~1.0x at every worker count 1-8, since the per-ticker work is
  pure-Python-glue-heavy, not vectorized enough to release the GIL for a
  useful stretch, so more threads bought no real parallelism and were
  measurably slower than serial). Anything touching shared state
  (`state.confirm_or_update`, funnel counters) must stay serial/post-join.
- **Every plan write is one guarded call (v189).** `PlanStore.update` takes
  the plan row `FOR UPDATE`, returns `False` instead of overwriting a CLOSED
  or CANCELLED row with a stale copy, and keeps the tighter of the stored and
  incoming stops. Never write a plan document any other way (a raw repository
  upsert brings back the lost update v189 closed). Lock order is plan row,
  then trade row, then account rows; no `threading.Lock` is held while
  waiting on a row, and network calls happen before any lock.
- **A trade's leg, fill and close commit with the plan, or not at all.** The
  plan manager's `_persist_*` helpers pass one `conn` to `TradeLog` and the
  account balance; only the journal and the snapshot refresh run after
  commit (`run_after_commit`). A new close path passes `conn=` through and
  collects its hooks the same way. A failed exit is retried once and then
  posted to the ops channel (`take_exit_failures`), never dropped silently.
- **Deleting a trade ends its plan.** `clear_open` and `delete_trade` end the
  linked plan in the same transaction (`plan_links.end_linked_plan`): a
  PENDING plan is cancelled (`cancelled_trade_deleted`), an ACTIVE/PARTIAL
  one closed with no P&L. A reversal against an unfilled placeholder cancels
  the plan instead of booking P&L.
- **Clearing history is an archived reset.** `account_reset.reset_closed_history`
  writes `data/archives/account-reset-<UTC>.json` first, then deletes closed
  trades, terminal plans and the balance history and reseeds one point at
  `base_balance`. It is refused while the kill switch is tripped unless
  forced, and never releases it. `scripts/ops/restore_account_reset.py`
  undoes the latest reset (`docs/deploy/DEPLOY_HETZNER.md`).
- **Leg sums use the contribution, labels use the net.** Anything that adds
  legs uses `metrics.leg_contribution_r` (fraction × R); a close with two or
  more legs is labelled by `metrics.net_outcome` (live only — the backtest
  still labels a TP1 touch `win`, pinned by a test). Scaled-out labels before
  `metrics.LABEL_BASIS_SINCE` were not backfilled.

## Full-history cache and the live scan read

- **`market_data/daily/{TICKER}.csv` holds each ticker's FULL history since
  listing, not `DEFAULT_HISTORY_PERIOD` (2y)** — `data_store.load_normalized()`
  never trims it, so it grows every incremental refresh (11,500+ daily bars /
  45 years for AAPL on production). Anything in the scan hot path that scales
  worse than linear in `len(df)` will blow up on real data even though it
  looks fine against short synthetic test frames — see
  `trendlines.MAX_PIVOT_SCAN_BARS` (v56: an uncapped O(pivots³) trendline
  scan measured 6–9 SECONDS *per horizon* on AAPL/AMD, the direct cause of a
  production CPU-pegged-at-100% incident) before trusting a "should be fast"
  assumption about full-history algorithms here.
- **The live scan reads `market_data/daily/` now (v47).** `_crawl_latest_data`
  is cache-first: `_load_cached_daily()` serves any ticker whose CSV is fresher
  than `SCAN_CACHE_MAX_AGE_HOURS` (6h), and only the cold remainder is fetched.
  So the two OHLCV caches are no longer "backtest reads one, scan reads
  neither" -- `market_data/` is now on the live path, and a change to
  `data_store.load_normalized()` affects live alerts.
- **Cold fetches use PROCESSES, never threads** (`_fetch_cold_frames`). yfinance
  0.2.66's `download()` writes a shared module global (`_DFS`) non-reentrantly;
  a thread pool here once attributed one ticker's price data to another and
  logged both as open trades with identical values.
  `tests/scanning/test_no_cross_ticker_mixing.py` is the standing guard -- if
  you ever make this concurrent a different way, that test must still pass.

## Trade History, file sources and the write halt

- **Trade History: filtering, sorting and paging must stay on the SAME side.**
  The dashboard's `ct-*` controls used to hide/reorder rows in the DOM while
  the server shipped up to 500 pre-rendered rows. Once paging moved
  server-side (plan v9; the route is `/api/v1/trades` now, the Jinja
  `/api/trade-history` having gone with Release B), any control left in the
  browser would silently operate on *the current page only* — a ticker filter
  would quietly mean "matches among these 25", which is worse than no paging
  at all. All six filters, all 14 sort columns and the pager go through
  `query_closed_trades()`, which survived the Jinja deletion precisely
  because it is builder-level and the v1 API uses it too. If you add a Trade
  History control, add it there too; do not filter or sort rows client-side.
  **The filter dropdown *options* used to be the deliberate exception** — the
  Jinja page built them from the FULL history via
  `dashboard.build_filter_options`, never from the loaded page, because values
  appearing only in older trades would otherwise become unselectable. The SPA
  answered that differently: the ticker filter is a free-text input, so there
  is no option list to go stale. `build_filter_options` had no caller left
  after Release B and was deleted on 2026-08-14. **If you ever reintroduce an
  enumerated filter dropdown, build its options from the full history
  server-side** — deriving them from the loaded page is the original bug.
- **Only four sources are still files, and only one is written atomically.**
  Every trading and operational store is a Postgres table (v116), so there is
  no `data/trades.json` to tear. The four file sources raise their SSE event
  themselves through `notify.publish` (`core/db/events.py` `FILE_PUBLISHERS`):
  `analytics_snapshot.json` (`jsonio.atomic_write_json`, temp file + fsync +
  `os.replace`), `scan_snapshots.json` (`core/scanning/snapshots.py`, plain
  `open(path, "w")` + `json.dump`: truncate, then fill, so a reader inside
  that window sees a torn document), `scan_telemetry.jsonl` (append-only; a
  torn trailing line is the reader's problem) and `.env` (`admin/helpers.py`
  `_write_env_text`, temp file + rename). The SPA refetches through the v1 API
  on the event, which parses; the 250ms trailing debounce puts that refetch
  after the write in practice, so the `scan_snapshots.json` race is narrow, not
  a live bug. Use `atomic_write_json` for any new file under `data/`.
- **A database write failure at issuance pauses scanning (`StoreWriteHalt`).**
  `core/db/write_failure.py` halts the scan loop rather than alert on a plan
  that was never recorded. Unpause from the admin UI after fixing the
  database; the unpause is the acknowledgement.

## `PlanManager.check_bar()` is unwired — do not "fix" it

`check_bar` / `_check_bar_active` / `_check_bar_partial` model overnight gap fills and are tested, but production never calls them. The live bot exits exclusively through `poll()`. Keep the path inert: wiring it would create a second authority for the `plans` table. Change `_step_active` / `_step_partial` for live exits; mirror bar checks only to keep their tests honest.

v189 routed every plan write through the guarded `PlanStore.update` (row lock,
stale-terminal refusal, tighter-stop merge) and the `_persist_fill` /
`_persist_partial` / `_persist_terminal` transactions. `check_bar` shares those
helpers, so it inherits the guards, but it has no dedicated tests and its
exit-retry path is reachable from tests only. Wiring it in is still a design
change, not a fix.

## Scan parameter and replay gate parity (v74)

`ScanParams` is frozen and picklable so process-pool search cells cannot share
mutable config state. Historical replay has a horizon-expanded scenario gate;
the live scan preserves its snapshot plus OPEX and `!check` override path.
Do not silently unify them: v68 deliberately measured `min_confluence=1` and
`min_risk_reward=0.0`, unlike the shipped 2 and 1.5, and its fixture inherits
that population. `tests/backtesting/test_knob_observability.py` documents the
replay harness blind spots explicitly.

## The full state machine now runs across the whole Berlin-local active window

Through v70, `PlanManager.poll()` routed a tick three ways: dark in the
Berlin-local quiet window, the full `_step()` machine only inside true NYSE
RTH (09:30–16:00 ET), and a narrow, debounced `_step_extended()` (terminal
exits only — no break-even arming, no TP1 banking, no trailing ratchet, no
PENDING fills) for everything else. That narrowness existed specifically to
avoid "Divergence B": a single thin premarket/after-hours print once armed
break-even permanently or closed a position outright, on a print the
daily-bar backtest never modeled.

**2026-09-14, on direct request, that boundary is gone.** `poll()` now
treats "regular" as simply "not quiet hours" — `_step()` (the whole state
machine, single tick, no debounce) runs for all of it:

| Clock (with `INTRADAY_RTH_ONLY` on) | Path | What it may do |
|---|---|---|
| Quiet window (`QUIET_HOURS_START_BERLIN`–`QUIET_HOURS_END_BERLIN` Berlin time, all weekend Berlin-local) | none | nothing at all |
| Everything else | `_step()` | the whole state machine — break-even arms, TP1 banks, the trailing ratchet moves, PENDING plans fill, all off any single tick, premarket/after-hours included |

The operator explicitly accepted the Divergence B risk this reopens: a real
resting-order equivalent will now act on a thin extended-hours print exactly
like it acts on an RTH one, with no debounce cushion in between.

**`_step_extended()`, `_extended_candidate_active`/`_extended_candidate_partial`,
and the debounce map (`_eh_breach_streak`) are consequently unreachable from
`poll()` in normal (`INTRADAY_RTH_ONLY` on) operation** — nothing calls them.
Left in place rather than torn out in the same change that stopped calling
them; `tests/planning/test_plan_manager_extended_hours.py`'s direct
`_step_extended()`-calling tests still correctly describe what that function
does, they just no longer describe what `poll()` does. A follow-up should
remove the function and that half of the test file properly.

**The trap this leaves:** a new exit/entry rule only needs to go in
`_step_active`/`_step_partial`/`_step_pending` now — there is no second path
to keep in sync. If you find yourself reaching for
`_extended_candidate_active`/`_partial` to mirror a rule there, stop: that
code is dead weight, not a second call site to maintain.

One more property worth knowing: **`poll()` now records `_last_seen` on
every non-quiet tick**, premarket/after-hours included (previously "regular
branch only"). That map feeds `_continuous()`, which lets a stop fill *at
the stop* instead of at the observed price — an extended-hours print is no
longer the case where "nobody watched the tape cross"; the operator asked
for it to be watched.

**Since v267, under `SESSION_MODEL=23x5`:** the poll gate is v266's
`is_market_live`, not the Berlin quiet window, and outside `regular` a stop is
no longer booked *at the stop* just because the previous poll was on the safe
side: the minute-bar and print-filter rules of § 23h plan lifecycle (v267)
decide. Under `rth` this section still describes the code.

## The dead-cat-bounce veto is invisible to `run_backtest_range.py`

It lives on the confluence path (`build_scenarios`), which the strategy
backtest never reaches. Measuring it needs `backtest_scenarios.py` — the same
split that made v34's `RS_GATE` need its own instrument
(`measure_rs_gate_effect.py`) and that made `DATA_DRIVEN_STOPS_ENABLED`
unmeasurable by construction. v68 built its own instrument
(`scripts/backtest/measure_dcb_veto.py`) for the same reason; it FAILed
VALIDATION (see `docs/claude/backtest-methodology.md`'s closed-pre-registration
table) and ships default-off, but the invisibility trap outlives that
particular result — any future confluence-path-only gate needs its own
purpose-built measurement script, never `run_backtest_range.py`.

## The level-lifecycle stop breaches the 2% cap in the backtest

Every builder caps a strategy stop at `capped_planned_loss_pct(...) = 2%`, but
`apply_level_lifecycle` (`LEVEL_LIFECYCLE_STOPS_ENABLED`, default **on**) runs
afterwards on both paths. It widens the stop behind a tested level, bounded by
the horizon's `max_risk_pct` (3–11%), **not** by 2%. Live, a pending plan whose
fill would exceed 2% is cancelled (`plan_manager.py`, `cancelled_risk_cap`).
The backtest has no such check, so it scores trades live would never open.

Found 2026-09-25 by a spot check: 5 tickers x Fibonacci/MACD/Support-Resistance
x 4w/3m/6m, v2 exits with scale-out.
- **Lifecycle on:** 22 of 83 trades had an initial stop over 2%, the worst at 8.87%.
- **Lifecycle off:** the worst was exactly 2.00%.

Every post-cap TRAIN/VALIDATION figure (v101–v103 included) was measured
with this gap in place. Detail: `docs/strategy-types/shared-mechanics.md` §4a.

**Fixed by v104 Part 0 (V104-2):** the widening ceiling is now
`stop_scope.stop_ceiling(...)` -- 2% out of scope. Numbers measured before
this fix are not comparable to numbers after it.

## Editing production `.env` with `sed -i` changes nothing live

`docker-compose.yml` bind-mounts `.env` as a single file, which tracks the
inode. `sed -i`, and any other tool that writes a temp file and renames it,
leaves both containers reading the old inode. The admin UI then saves into
that orphan, and the bot's reload never fires. Found 2026-09-30, when a
`MIN_STOP_DISTANCE_PCT` edit showed on the host but read 2.0 in the container.

- **Edit in place:** `python3 scripts/ops/env_set.py KEY value` (edits in
  place, then snapshots the file), nano, or `cat new > .env`.
- **Or recreate:** `SWING_BOT_IMAGE=<running sha- image> docker compose up -d
  --force-recreate --no-build --wait bot admin`. Without `SWING_BOT_IMAGE`,
  compose falls back to the non-existent `swing-bot:latest`.
- **Verify:** `docker compose exec -T bot grep <KEY> /app/.env`.

## Stop floor and 2% cap: the empty band, and the v115 clamp

`f01e87e2` rejects any plan with a stop over 2% (`risk_cap` in
`attach_plan_v2`). With `MIN_STOP_DISTANCE_PCT` >= 2.0, only a stop of exactly
2.0% survived, and production posted nothing from Sep 25 to Sep 30. A replay
on live data gave 0 setups at a 2.0 or 1.5 floor and 10 at 1.0, so production
ran 1.0 as a stopgap on 2026-09-30.

**v115 (`CLAMP_STOP_TO_HARD_CAP`, default on)** moves a wider confluence stop
to **1.75%** from the trigger inside `build_confluence_plan`, before target
selection. That is the 2% cap minus `CLAMP_HEADROOM_PCT` (0.25, a constant in
`builders.py`). The floor is back at 2.0 (production back on 2.0 since
2026-09-30 20:44 UTC, when the v115 image was live). The `risk_cap` reject in `attach_plan_v2` stays as a safety net.

- **Why 1.75, not 2.0.** `plan_manager._step_pending` cancels a stop-entry
  fill `risk_cap` when `planned_loss_pct(fill, stop) > 2.0`, with no
  tolerance. A stop at exactly 2% is cancelled on any fill past the trigger,
  and float rounding can tip a stop at exactly 2% over the cap.
  0.25% of headroom absorbs a small gap. A fill more than about 0.25% past
  the trigger is still cancelled `risk_cap`: that is the 2% policy working,
  not a bug.

- **With the clamp off, the empty band comes back.** A funnel of "N checked ->
  N no entry point" or a run of `risk_cap` rejects is this band, not a data
  fault.
- **Replay clamps by default.** `replay_scenarios` and `armed_replay.plan_at`
  call `build_confluence_plan`. Confluence replay numbers produced before
  v115 used the unclamped stop and are not comparable to later ones. To
  reproduce them, set `CLAMP_STOP_TO_HARD_CAP=false`. The backtest has no
  fill guard, so it never models a gap cancel: live can cancel a clamped
  plan that replay fills.
- `armed_replay.plan_at` stores the scenario's **unclamped**
  `stop_distance_pct` while its plan carries the clamped stop. Read the stop
  off the plan, never off that field. This is known and deliberately left
  unchanged.
- A clamped stop sits at no structural level. It reaches an alert only with
  `PLAN_ENGINE_V2=on`, and then the clamped stop shows everywhere in the
  alert: plan table, chart, ticket, headline, simple mirror and explanation.
  The stop % and R come from the v2 plan **only when the stop was clamped**
  (`explain.v2_stop_was_moved`, used by `plan_table.stop_figures_for_display`);
  every other alert, and every target figure, is unchanged. In `shadow`, the
  scenario's unclamped stop is what posts.
- v114 (a 1.5-2.0 band, measured before shipping) was abandoned before any
  build on 2026-09-30 (`no-lift/`), with its VALIDATION shot unspent. It is
  still the measured route if the partner later wants the band instead of
  the clamp.

- **v191 can replace this band on confluence plans.** With
  `CONFLUENCE_ATR_STOP_FLOOR` above 0 the percent band, the admission floor
  and the clamp above all step aside for that plan, and an ATR band plus a
  dollar rule take their place: next section.

## Confluence ATR-band stops (v191): inert by default, coupled to gap sizing

Three knobs, all off by default: `CONFLUENCE_ATR_STOP_FLOOR` (`k`, `"0"`),
`CONFLUENCE_ATR_TARGET_MODE` (`rechoose` = arm R, `keep` = arm K) and
`LONG_GAP_SIZING` (`"false"`). With all three at default, replay rows and
plan dicts are byte-identical to before v191, pinned by the goldens in
`tests/fixtures/v191/`. A golden that moves is a behaviour change, never a
fixture to refresh.

- **The ATR is raw Wilder ATR14 of completed bars**
  (`market/atr_band.raw_atr14_pct`), never `levels.atr_floor_pct` or
  `Scenario.atr_floor_pct`: those are already multiplied by the horizon's
  `atr_stop_multiple` and would make the band 1.5-2x too wide. Live reads
  `strategy_pass.completed_frame(df, now)` (`analyze._band_live`); replay
  reads `window`. The value rides on `Scenario.atr14_pct` from admission to
  the builder, so the two always agree.
- **Band stop:** `d < k x a` moves the stop out to the floor, `d > 2 x a`
  pulls it in to the ceiling, otherwise the level stands
  (`stop_moved_by` = `floor` / `ceiling` / `untouched` on the plan doc).
  Moved stops round away from entry to the tick (0.01, or 0.0001 under $1).
  Computed once at creation: a SIGHUP or knob flip never rewrites an open or
  pending plan.
- **What steps aside for a band plan:** `MIN_STOP_DISTANCE_PCT`, the max-stop
  gate `max(MAX_STOP_LOSS_PCT, horizon max_risk_pct)`, the v115 clamp, and
  the 2% `risk_cap` reject in `attach_plan_v2`. The plan stores
  `stop_ceiling_pct = band distance + 0.25`, which `plan_stop_ceiling` and
  `PlanManager._step_pending` already read. A stop-entry fill past that
  headroom is still cancelled `risk_cap`, as in v115.
- **The dollar rule replaces the price caps.** Shares are sized on
  `gap_sizing.band_sizing_distance`: the larger of the worst accepted fill to
  the stop (`stop x c / (100 - c)` long, `stop x c / (100 + c)` short) and
  the p99 gap allowance, floored to 0.01 shares. A size of 0.00 is
  `band_size_zero`; a non-`risk_pct` sizing mode, a sizing error or an
  overshoot is `risk_sizing`. The distance rides in the `gap_sizing` stamp
  (`band_sizing_distance` key), so alert, engine and paper book share one
  number. A band long gets a stamp even with `LONG_GAP_SIZING` off (rule
  `stop`).
- **Rejections log the usual line.** `band_no_target` (arm R),
  `band_rr_drop` (arm K), `band_size_zero` and `risk_sizing` print
  `plan rejected (<reason>, ...)` through `scan_run._skip_rejected_plan`.
  `band_no_atr` (ATR missing: today's admission and geometry apply) logs its
  own INFO line containing `plan rejected (band_no_atr`. On a quiet day with
  the floor on, grep `plan rejected (band_` before suspecting data.
- **Coupling.** A live floor is honoured only with `LONG_GAP_SIZING` and
  `SHORT_GAP_SIZING` both on. At import and at every SIGHUP reload
  `config.enforce_atr_band_coupling()` sets the floor to 0 and logs an ERROR
  containing `needs LONG_GAP_SIZING and SHORT_GAP_SIZING both on`; the admin
  settings save and preview return 400 `invalid` (`system._coupling_problem`).
  A floor that "does nothing" in production is this guard first.
  Replay and measurement set knobs through `arms.knobs.apply_knobs`, which
  skips the load hook, so measurement is uncoupled by design.
- **Legacy replay gates.** Under `CONFLUENCE_GATES` the replay builds plans
  with `ScanParams.from_config()`, so the band knobs reach the builder only
  through config globals (`apply_knobs`), never through a
  `dataclasses.replace(params, ...)`.
- **Heat is unchanged.** Candidate heat and the correlated cap still count the
  configured `risk_pct`, and open trades count `|entry - stop| x shares`, so
  a wider stop with fewer shares buys no extra heat. Heat does not add the gap
  allowance (disclosed in the spec).
- **v114 is overridden for the measurement only.** The partner decides again
  before any band knob goes live; the verdict is in
  `docs/superpowers/results/2026-10-24-v191-atr-band-stops.md`.
- **Part B (`LONG_GAP_SIZING`)** mirrors v183 for longs with the p99
  *down*-gap (`gap_stats` keys `p99_down_gap_pct`, `n_down`; stamp keys
  `down_gap_p99_pct`, `n_down_gaps`; fewer than 60 down-gaps: sized on the
  stop). R stays measured on the stop; only the share count shrinks. A gap
  beyond the ticker's own p99 can still exceed the budget (accepted by the
  partner). The alert shows `ATR-band stop ...` on band plans and the gap
  line on gap-sized longs.

## Futures skipped for dollar volume is deliberate (v115)

`SI=F: skipping new-signal scan -- avg dollar vol $0.1M < $20M floor` is the
configured behaviour, not a bug. Yahoo reports futures volume in contracts and
FX/index volume as 0. `4a649b36` exempted those classes. v115 put that
exemption behind `LIQUIDITY_EXEMPT_NON_EQUITY`, default **off**, to restore
the 09-22 scan. Turn it on to scan thin-contract futures again. The v109 spot
metals (`spot_metals.SPOT_PAIRS`: XAUUSD, XAGUSD) stay exempt either way
(partner, 2026-09-30). They carry their future's contract volume, so XAGUSD
scans while SI=F, on the same bars, is skipped. That is by design.

## The market_data cache never self-heals (v116 follow-up)

`data_refresh._merge_save` is a UNION that never overwrites bars already on disk, and a warm
refresh fetches only bars newer than the last cached one; `refresh_symbol(force=True)` merges
too. So a single bad full fetch is permanent: around 2026-08-05 16 daily and 5 hourly files
(PLTR, SNOW, SOFI, SBUX, TSLA, ... AVGO, AXON, BA, BKNG, CRM) ended up with another
instrument's older history (SOFI started in 2000, TSLA in 1992, SNOW and PLTR shared one
row count and start date), with correct recent bars appended on top for two months. The
signs: the scan found almost nothing for those tickers, and `history_splice` refused to
splice them ("overlap closes disagree").

- **Audit and repair with `scripts/ops/market_cache_repair.py`** (`plan` is read-only;
  `apply` quarantines each bad file under `market_data/_quarantine/<stamp>/` and refetches it
  cold, only when the fresh frame agrees with Alpaca). Re-run `plan` after any suspicious
  refresh or provider change; it should print only `OK`.
- **Never "fix" one by deleting rows or forcing a refresh**: a forced refresh merges, so the
  wrong older bars survive. Move the file away first, then refetch.
- Weekly/monthly files differ from a fresh yfinance download by a small uniform offset
  (adjustment basis); that is not this problem and is deliberately not repaired.

## Live plans are almost never VALIDATED, and the WEAK ledger is empty — both by design (2026-10-09)

Two things that look broken in the live book but aren't. Don't "fix" either one.

- **Confluence plans can't borrow MACD's or Volume Profile's VALIDATED badge.**
  `get_badge` looks up the plan's `strategy` (`primary_strategy_for` → its highest-priority *level
  source*: "FVG (bearish)", "Fib 23.6%", "Volume Profile HVN", ...). It looks that name up
  against the registry's *entry-signal* rows (`source="strategy"`: MACD, Volume Profile, ...).
  The two vocabularies only overlap by accident. "VWAP" is spelled the same in both, which is
  how the 11 VALIDATED live plans of 2026-07-28..08-13 got their badge. VWAP was then re-scored
  WEAK on 08-17. Mapping "Volume Profile HVN" → "Volume Profile" would put the entry signal's
  ExpR +0.547 (N=32) on a group whose live ExpR was −0.30 (N=55, 2026-10-09). It would also add
  +20 quality points (`quality.component_badge`) and digest eligibility. That changes which
  plans rank and post, so it needs a pre-registration, not a rename. Confluence plans' own
  evidence is the pooled `confluence/ALL` row: WEAK, ExpR −0.171, N 4641.
- **`weak_summary()` returning n=0 is correct.** `ledger.ledger_for` sends only
  `source == "strategy"` WEAK plans to the `weak` ledger (v93 spec §2). Confluence plans stay
  `main` even when their badge is WEAK. The v93 strategy pass is the only writer, and it runs
  only when `STRATEGY_ALERTS_MODE` is `live` (`scan_run._maybe_run_strategy_pass`; with `off` it
  returns at once). Production had zero `source="strategy"` plans on 2026-10-09, so the WEAK
  ledger is empty and every WEAK-badged trade is in the main figures.

## Shared market-data layer: one door, two daily caches (v171)

- **A new provider call goes through the layer**: a provider function the layer's `fetch` calls, or a `layer.lease` around a bar writer. Never `import yfinance`/`alpaca` or call `yf_safe.download` anywhere else in `swingbot/`; the guard test's allowlist needs a reason line per entry.
- **Budget tokens are taken where the provider is called**, at `router.current_asker()`. A contextvar does not cross `_run_bounded`'s spawned process: enter `router.asker_scope(asker)` inside the worker. Unscoped code runs as `SCAN` (tier 3), so admin code always names its asker.
- **`max_age_s=0.0` means never from cache** (test `is not None`, never truthiness). `METADATA` is persistent for every asker, a fresh admin reload included.
- **A `None` in a fetch reply is a miss and is never written**, so a blank reply never overwrites the last good value. A confirmed empty answer is an empty doc, not `None`.
- **Two daily caches, one adjustment basis each.** `market_data/daily_alpaca/` is Alpaca `Adjustment.ALL`, 10 years, written only by `daily_delta.write_daily` under the key's lease; `market_data/daily/` is yfinance `auto_adjust`, full history, written by its existing yfinance writers. Never splice or write a frame across them. The admin reads only the yfinance file (`freshness.page_daily`). Each file has a `.meta.json` sidecar; a failed D4 delta check means a full refetch, never `history_splice`'s shallow live-only path.
- **`count` mode is the D9 baseline**: it must make exactly today's provider calls. Anything that shares or caches belongs behind `on`.
- **The admin's fresh mark** (`X-Swingbot-Fresh: 1`) lasts one request (`freshness.install`); a background thread keeps it only through `contextvars.copy_context()`.

## Async market-data path (v262)

- **The md_loop is never the Discord loop, and nothing blocking runs on it.** `budget.take` (a Postgres round trip) goes through `md_loop.take` on its executor; a timeout there counts as a denial. yfinance is not thread-safe and never runs on the loop or in the scan thread with async on: it goes through `fetch._run_bounded`.
- **`shadow` and `on` need `MARKETDATA_LAYER=on`.** Otherwise `async_mode.effective_mode()` logs an ERROR and answers `off`, because the shared budget is only enforced with the layer on.
- **Context variables cross onto the loop thread only through `md_loop.submit`/`run`.** They copy the caller's context (`contextvars.copy_context()`) into the task, so `router.current_asker()` and the v261 `scan_id` hold inside the coroutine. Anything scheduled on the loop another way (a bare `loop.create_task`, an executor thread) sees defaults: still name the asker explicitly (`gate_for(provider, asker)`, `fetch_async.ask_quotes(..., asker=)`).
- **Shadow requests bypass the cache and spend tier 5.** A denied shadow request is skipped and counted (`denied`), never retried. The comparator hashes completed bars only; the in-progress bar is checked for containment, never equality. Goal 2 is measured with shadow requests excluded.
- **Quote age is the print's time, never the cache-write time.** A quote with no timestamp has unknown age and counts as stale. Refetch and label are live-only; replay and backtest carry no `quote_at`.
- **The label is rendered once, server-side** (`freshness.label_line`); the site shows the API's `quote.label`. Never format ET/Berlin times in TypeScript.
- **`attach(ctx=...)` must stay bit for bit.** `tests/scanning/test_enrichment_golden.py` hashes the enrichment of frames recorded from production's `market_data/daily_alpaca/` (never `data/backtest_cache/`); re-record only with `scripts/dev/record_scan_fixture.py`, and never to make a changed output pass.
- **Tests that reach the async path use `inline_md_loop`** (`tests/scanning/conftest.py`): a real md_loop thread would leak across tests.
- **Rollback.** During the soak and the first `on` release: `MARKETDATA_ASYNC=off` and a SIGHUP. Once V262-26b deletes the sync branches, only the previous image rolls back (`docs/deploy/DEPLOY_HETZNER.md` § Rolling back).

## Market-on-open and the gap-reclaim veto (v192): two knobs, both off

Two knobs, inert by default: `MARKET_ENTRY_NEXT_OPEN` (`"false"`) and
`GAP_RECLAIM_ATR` (`g`, `"0"`). With both at default, replay `ExitResult`s,
arm rows and plan dicts are byte-identical to before v192, pinned by the
goldens in `tests/fixtures/v192/`. A golden that moves is a behaviour
change, never a fixture to refresh.

- **Coupling.** `GAP_RECLAIM_ATR > 0` is honoured only with
  `MARKET_ENTRY_NEXT_OPEN` on. At import and at every SIGHUP reload
  `config.enforce_gap_reclaim_coupling()` sets it to 0 and logs an ERROR; in
  measurement `arms.knobs.apply_knobs` raises
  `ValueError(GAP_RECLAIM_NEEDS_NEXT_OPEN)` on the merged arm config. A veto
  that "does nothing" live is this guard first. `gap_reclaim.effective_g()`
  is the one reader that applies it.
- **What "waiting" means.** With the first knob on, a market plan (v180
  Turtle Soup excepted) is built PENDING with `entry_price=None` and
  `waits_next_open=True`. `gap_reclaim.waits_for_open(plan)` reads that
  marker, not status and entry type alone: about ten test modules build
  PENDING market plans that must keep the close fill. The marker, `a_t`
  (`reclaim_atr`) and `X` (`reclaim_level`) are stamped once at creation
  and never rewritten by a reload, a knob flip or a restart.
- **`a_t` reads bars through `t` only** (Wilder ATR14,
  `market/indicators.atr`). Under 15 bars, NaN or ≤ 0 gives no
  `reclaim_level`: the plan fills at the open like the baseline, never a
  crash. Live re-derives `E`, `a_t`, `X` from the completed frame, and a
  parity test pins them against the replay.
- **One decision for live and replay.** `gap_reclaim.decide_at_open` runs in
  this order: open at or through the stop → `open_through_stop`; `X` set and
  the open at or beyond it → `reclaim_wait`; past the stop ceiling →
  `risk_cap`; else fill at the open. Replay fills a reclaim at `E ± 1 tick`
  (the stop order's slippage; the v1 arm replay applies no other frictions);
  live fills at `E` on the first RTH poll one tick through it.
- **The fill bar is walked in both arms**
  (`market_next_open.next_open_fill_bar`): stop first, then TP1 (scale-out
  plans bank TP1 and continue the runner from the fill bar), so an ambiguous
  reclaim bar is −1R. An open at or beyond TP1 is v180's 0R `gap_target`.
  `_fill_bar_exit`'s 0R `gap_through_stop` scratch is not reused.
- **Live timing.** `market_open.deciding_session(plan)` is the first NYSE
  session whose 09:30 ET open is at or after `issued_at`
  (`strategy_pass._stamp_issued_for_open` stamps it). Extended-hours polls
  before that open run a two-poll stop-cross debounce
  (`PREMARKET_STOP_CONFIRM_POLLS`), new code: the old
  `EXTENDED_HOURS_EXIT_CHECK` / `EXTENDED_HOURS_DEBOUNCE_TICKS` fields are
  still read by nothing. A first RTH poll on a later session cancels
  `cancelled_expired` / `missed_open`; a plan resting for its reclaim
  cancels `gap_no_reclaim` on the first poll after that session's close.
  `PlanManager._step_market_open` runs ahead of `_step_pending`, whose
  stop-entry fill would otherwise fill a waiting market plan at any price.
- **Feed and followers.** `cancelled_open_through_stop`,
  `cancelled_gap_no_reclaim` and `gap_reclaim_order` are `NOTICE_EVENTS`
  (re-sent until acked), have `instructions` builders and the
  `Kind.RECLAIM_ORDER` copy, and the two cancels are in
  `PLACEHOLDER_DISCARD_EVENTS`, so the alert-time placeholder trade never
  sits open after a cancel. A cancel transition added later must join that
  set and `_CANCEL_LEADS`, or `_cancel_why` raises KeyError.
- **Measurement needs a baseline delta.** Both arms run with
  `MARKET_ENTRY_NEXT_OPEN=true`; the component adds `GAP_RECLAIM_ATR=g`
  (`measure_arms.py --baseline-knob`, stamped `baseline_knob_delta`). The
  veto is not a subset feature: the census sidecar
  `<out stem>.gap_reclaim.json` names the re-priced (reclaimed) keys, and
  `gap_reclaim_clauses.strata_split` scores removed / re-priced / added /
  unchanged, with a SKIPPED clause failing. The verdict is in
  `docs/superpowers/results/2026-10-24-v192-gap-reclaim.md`.
- **A pass licenses neither knob.** `MARKET_ENTRY_NEXT_OPEN` changes every
  market plan's fill and needs its own non-inferiority pre-registration
  (next-open vs close fill) before the partner flips both.

## Analysis prefix cache (v245): exact, and rollback by off only before growth

`ANALYSIS_CACHE` (`off` | `on`, hot-reloaded; production `on` since
2026-12-04) caches, per ticker, work that is a pure function of the
frame minus its last bar: the units in
`swingbot/core/scanning/structure.py:PREFIX_UNITS` (the trendline pair
search per side, and any unit the v245 profile added). Alerts are
byte-identical to `off`, pinned by the `_scan_one` golden
`tests/fixtures/scanning/v245_scan_one_golden.json`. A golden that moves is
a behaviour change, never a fixture to refresh.

- **Never cached.** Anything reading the last row, the forming bar, `now`
  or `current_price`: `_apply_pullback_dryup`, `_band_live`, floor pivots,
  rolling S/R, indicator series, `_cluster_levels`, scenarios, confluence,
  confidence, requirements. A new cached unit must be a pure function of
  `frame.iloc[:m]` under `prefix_fingerprint(frame, m)`, frozen (tuples),
  and named per horizon if it depends on one.
- **One code path.** Each refactored function takes an optional prefix
  result and builds it itself when given none. Replay (`scan_replay.py`)
  and the outlook (`outlook_run.py`) pass no cache, so they never see it.
- **Clearing.** Every config-changing SIGHUP clears the whole cache
  (`structure.apply_config_change`); a moved fingerprint is a rebuild,
  never a stale hit. A build or keying failure logs
  `analysis cache: building|keying <unit> failed for <ticker>` at WARNING
  and computes that ticker uncached for the scan.
- **Telemetry.** `scan_telemetry` rows carry `cache_mode`, `cache_hits`,
  `cache_misses`, `cache_evictions`, `cache_entries`, `rss_mb` and
  `phases_s.analysis_prefix`; `scripts/perf/analysis_phase_report.py`
  turns them into seconds per ticker.
- **Rollback.** Before any watchlist growth, `ANALYSIS_CACHE=off` alone is
  a full rollback (same alerts, slower). After growth, `off` must come with
  shrinking the watchlist to the last size whose scan p90 was under 300 s
  without the cache, or scans run back to back past the interval. The
  removed tickers' open trades stay monitored. `off` has not been timed
  since the open-row read fix (bot 2.20.6): measure before sizing from the
  older ~3.2 s per ticker.
- **Cache size.** Three entries per ticker, so `STRUCTURE_CACHE_MAX=320`
  holds 106 tickers (SHORT-lane symbols share it). A sequential scan over an
  overflowing LRU can miss almost every time, with identical alerts and no
  warning. `cache_hits` counts key matches, not entries actually reused.
- **No shadow mode.** `shadow` (the soak's uncached comparison) was removed
  in V245-17; a stale `ANALYSIS_CACHE=shadow` in `.env` reads as `off` with
  an `invalid ANALYSIS_CACHE` warning, so a "slow again" bot after an
  `.env` restore is this first.

## Early alert path and the stream monitor (v263)

- **A posted alert is never withdrawn.** On an early scan, a later cluster
  sibling that conflicts with a plan posted earlier in the same scan is
  *suppressed*: not persisted, not logged, not posted, and it emits
  `alert.suppressed(ticker, by_ticker, score, by_score)`. Nothing goes back
  and revokes the posted plan. The partner accepted this cost on 2026-12-02.
  Do not add a revoke.
- **`ALERT_EARLY_POST=off` is byte-identical to the pre-v263 scan, its heat
  double count included.** On the `off` order the heat label runs after
  `log_trade`, so at the cap's edge the candidate counts twice (once in
  `open_trades`, once as `candidate_risk_pct`). The early order counts it
  once. `tests/scanning/test_build_alert_checks.py` pins both. Removing the
  `off` double count changes `off` and needs its own spec.
- **Early posting is scheduled-scan only.** The kwarg is
  `_run_scan_posting_partial(early_post=True)`, set only by
  `_scan_and_send` (reached from `_session_scan_tick`). The admin-UI scan shares `_run_scan_posting_partial`,
  so never default it to True.
- **One thread writes.** Heat checks and store writes of an early scan run
  only on the `early-post` consumer thread. A pool-thread callback that does
  more than `EarlyPoster.submit` lets two tickers pass the reserve together.
  `map_tickers` swallows every worker exception to `None`, so a bug there is
  silent.
- **`StoreWriteHalt` on the consumer** stops the drain and is raised by
  `_sync_run_scan` after `map_tickers` returns. A `try/except` around the
  consumer that swallows it lets an early scan keep issuing after a write
  failure.
- **Running `data_fail_frac` uses `len(tickers)` as its denominator**, not
  the count seen so far. A seen-so-far denominator engages the kill switch on
  one early failure, and only a manual `!killswitch off` releases it.
- **The `alert` outbox kind and rollback.** Early alerts are `notify_queue`
  rows of kind `alert`: a stub written before `log_trade`, held
  `ALERT_STUB_HOLD_S` (120 s), then filled with the embed. An image older than
  the v263 release blocks `alert` rows as `malformed_payload`, so a rollback
  goes to the v263 release or newer (`docs/deploy/LIFECYCLE_NOTIFICATIONS.md`).
  A stub never filled posts `build_strategy_alert_embed(plan)` after the hold.
  That fallback embed is the only alert embed rebuilt from a stored plan.
- **The per-item body is `_build_alert`, not `_sync_run_scan`.** Source-text
  pins that used `inspect.getsource(_sync_run_scan)` for alert-loop lines
  (reversal settlement, lane overlap, chart call, heat and cluster call
  sites) now read `_build_alert`. A pin moved back to `_sync_run_scan` passes
  vacuously, or fails for the wrong reason.
- **A stream touch is a wake-up, never a fill.** Plan-linked trades and
  pending entries change state only through `run_manager_tick`, which fetches
  its own quotes. Non-plan trades use the `monitor_quotes` price for that
  symbol, never the print. Exit levels come from ACTIVE and PARTIAL plans,
  never from a plan-linked trade's frozen `stop_loss`/`take_profit`.
- **One Alpaca websocket per account.** Dev and production share the `.env`
  keys. The watcher connects only when `STREAM_MONITOR == "on"` **and**
  `config.PROCESS_ROLE == "bot"`. Never gate it on a raw environment read,
  and never open a socket in a test (inject `connect=`).
- **Quiet hours win over the stream.** The socket stays up 04:00–20:00 ET,
  but a woken plan check returns `[]` in quiet hours exactly like the poll
  (partner, 2026-12-03). With the defaults (23:00–08:00 Berlin, 17:00–02:00
  ET) touches between 17:00 and 20:00 ET act only after quiet hours end. The
  spec's Results records this as a known limit, not a bug.
- **`loops._MONITOR_LOCK` is an `asyncio.Lock`.** It binds to the first loop
  that contends it, so a test driving contention under `asyncio.run`
  monkeypatches a fresh Lock. `PlanManager.poll` is baselined at complexity 19,
  so the lock goes around the call, never inside it.
- **`MARKETDATA_ASYNC=on` moves the 60 s stop monitor's quotes onto `md_loop`
  (V263-20), whatever `ALERT_EARLY_POST` and `STREAM_MONITOR` say.** Spot
  metals keep the spawned worker. The v262 shadow soak never measured this
  path, so the v262 `on` step turns it on unmeasured: watch the monitor's
  quote failures and tick time after that flip, and roll back with
  `MARKETDATA_ASYNC=off` (`docs/deploy/DEPLOY_HETZNER.md`, v262 rollout).

## Stale daily frames (v271): one definition, live lane only, tests run with it off

- **One rule.** `swingbot/core/marketdata/freshness_dates.py` is the only
  definition of a stale daily frame. The expected session is the last NYSE
  session strictly before `as_of`'s New York date (an after-close scan may
  still miss today's bar). A US listing is stale one session behind; any
  other ticker gets 3 sessions. Telemetry (`stale_symbols`,
  `stale_frame_tickers`), the delta-crawl warning, the scan guard and the
  refresher all call it. One older copy remains in
  `benchmarks._previous_session` (benchmarks only); never add another, and
  never `.date()` a tz-aware index. The stale-frame ops notice reads
  telemetry, so it fires whatever `STALE_FRAME_GUARD` is set to; only
  `STALE_FRAME_ALERT_PCT=100` silences it.
- **Live lane only.** `_scan_one` checks staleness only when it is given
  `now`, which only `scan_run._scan_ticker` passes. Replay, outlook, the
  extra-candidate lane and the perf script pass none and never skip. Do not
  default `now` to the wall clock.
- **Every test runs with `STALE_FRAME_GUARD=off` and `FRESHNESS_BY_DATE=off`**
  (`tests/conftest.py::_pin_dotenv_settings`), because the live-lane scan
  tests feed `make_ohlcv` frames dated 2024. A new test of the guard or
  the refresher's date rule sets the switch itself with `monkeypatch`. If a
  new live-lane test "finds no items", the pin was undone (`config.reload()`).
- **A stale skip is not a data-quality failure.** It never feeds the E47
  `data_fail_frac` kill switch. Its one alarm is the ops notice
  (`ops_watch.check_stale_frames`, two scans above `STALE_FRAME_ALERT_PCT`).
  Open trades on the ticker are still monitored. That notice needs a share of
  the whole list; a few stuck tickers are named by the missing-days notice.
- **`data_refresh.is_stale(date_check=True)`** reads one CSV tail line for
  daily files only. The admin watchlist keeps `date_check=False`, so a page
  view never reads a tail and never fetches. After 3 empty replies in a row on
  a date-stale file (`empty_replies` in the pair's state record), the date
  rule backs off to the daily cadence.
- **Rollback without a redeploy:** `STALE_FRAME_GUARD=log` (log, keep
  scanning) and/or `FRESHNESS_BY_DATE=off` via `env_set.py`. Mirror the change
  into the repo.
- **Quality score at the plan's price.** `trigger_distance_pct` is measured
  at the price the plan is built at. `trigger_distance_bar_pct` on the plan
  document is the frame-close distance, kept so the change stays measurable.
  Neither one gates posting.

## 23/5 session: the overnight forming bar and the SIP daily basis (v266)

From 2026-12-06 US equities trade 23/5: day session 04:00-20:00 New York,
pause 20:00-21:00, overnight 21:00-04:00, whose prints carry the **next**
trading day's date. `session.session_phase`, `trade_date` and
`is_market_live` (switch `SESSION_MODEL`) describe it; `session_state`,
`is_tape_open`, `session_date` and the other old helpers are unchanged and
still call the night `closed`.

- **A next-day-dated forming bar exists from 00:00 New York.**
  `daily_delta._with_forming` attaches every provider bar dated on or after
  the calendar today, and overnight prints start bar D+1 after midnight.
  `strategy_pass.completed_frame(df, now)` therefore keeps rows up to the New
  York date of `session.last_regular_close(now)` and drops every later row,
  at any hour and under either `SESSION_MODEL`. Never key a closed-bar cut
  on the calendar today, on `is_regular_session`, or on "drop the last row":
  between 00:00 and 09:30 that lets the D+1 bar of partial overnight prints
  reach the strategies, which is lookahead into the next session (`no-lookahead`).
  The persist side has the same rule: `write_daily(now=)` keeps bar D only
  when `D <= last_persistable(now)`, the last session whose extended tape
  (20:00 New York) ended before `now - SIP_DELAY` (16 minutes). Persist waits
  for the **tape** close, not the regular close: Alpaca's daily Volume runs to
  20:00, and a bar written at 16:16 stayed partial until D+1's write.
- **Non-trading-dated rows are dropped in the Alpaca provider, never in
  `to_yf_daily`.** A Sunday-dated bar from the 21:00 open goes in
  `AlpacaProvider.daily_bars` / `daily_bars_between`; `to_yf_daily` stays
  byte-identical because the v162 training store uses it.
- **SIP daily bars cannot be rebuilt from 30-minute bins, field by field.**
  Measured 2026-12-04 (8 tickers, 112 days, `scripts/ops/rth_guard_check.py`):
  Open is the official opening print (inside the 09:30 bin, not that bin's
  Open); Close is the official closing print (off the 16:00 bin's Open beyond
  tolerance on about 8 days in 42); High and Low are the regular-session
  range; Volume is the **04:00-20:00** sum, not the regular session's, and on
  some tickers (AAPL, MSFT, IWM, GLD) 2.1-4.4 % above even that, with no
  print that explains it. So the guard (`rth_guard.attribute_bar`)
  attributes, it does not reconstruct: a field is held only when prints
  outside 04:00-20:00 explain its difference (premarket too, for the Open).
  Anything else is `rth_guard unexplained <ticker> <date> <Fields>` (INFO),
  counted in `refresher_heartbeat.rth_guard_unexplained`, never held. Do not
  "fix" unexplained volume by tightening the check: it is the SIP basis. A
  held field (`rth_guard mismatch ...`, WARNING, `rth_guard_mismatches`) is
  the real signal.
- **"The night traded past it" is not a leak (2026-12-22).** Until then a High
  or Low was held when an overnight print merely reached beyond it. That held
  correct bars for EBAY, HIMS and QCOM (2026-12-14; Yahoo agreed). Now a High or Low is held only
  when it **equals** the night's own extreme, and any would-be hold is first
  compared with Yahoo's bar (`daily_delta._yahoo_agrees`: the cached yfinance
  bar, then one download per 30 minutes). Agreement on every held field keeps
  the bar (`rth_guard confirmed ...`, INFO). The Yahoo bar is compared, never
  written to the Alpaca cache. Known limit: a partial leak that stops short of
  the night's extreme reads as unexplained.
- **Yahoo is no independent witness for Volume.** MSTR (2026-12-07, -15, -21):
  Yahoo's volume equals the 04:00-20:00 sum plus the night's, within 0.6 %, so
  both providers seem to count overnight trades. Agreement releases such a bar
  on purpose: about 5-8 % more volume costs less than a history frozen for days.
- **A held bar holds every later bar of its write**, so the *cache* never gains
  a hole, but the frame the scan gets does: `_with_forming` adds today's bar
  after the held day, and a last-bar check then calls it fresh. The scan guard
  therefore also checks `freshness_dates.missing_sessions` (US listings, last
  20 sessions) and skips new signals; `ops_watch.check_missing_days` posts once
  per ticker from two missing sessions on. The held days fill in by themselves
  once the bar is released. A held rewrite keeps the whole cached frame. The day's own
  20:00-24:00 bins do not exist at a 16:16 write, so an evening leak into a
  written bar is caught only when a later refetch changes that bar.
- **Three daily caches now, one basis each.** `market_data/daily_alpaca_rth/`
  (basis `alpaca-rth`, written only under `RTH_BAR_SOURCE=rebuild`) joins
  `daily_alpaca/` (`alpaca-all`) and `daily/` (yfinance). Each refuses the
  others' frames; never copy a file across. Rebuilt bars are not
  guard-screened (they come from the same bins). `close_approx` lives only
  in the frame's `attrs` and an INFO line: the caches hold OHLCV only.
- **The guard screens `alpaca-all` only.** yfinance daily bars are measured
  by `scripts/ops/rth_guard_check.py`, never screened on write.

## 23h plan lifecycle (v267): resting orders, print filter, brake

Under `SESSION_MODEL=23x5` (v266) the PlanManager steps plans in every live
phase and, outside `regular`, books the orders the broker rests. Under `rth`
every path is byte-identical to before v267, pinned per migrated caller.

- **Two predicates, nowhere else.** `plan_manager.ext_phase(now)` (23x5 and a
  live phase other than `regular`) and `plan_manager.resting_model(plan)`
  (23x5 and `plan.ext_eligible is True`). Outside regular the stop of every
  ACTIVE/PARTIAL plan is evaluated; entry limits and targets only for
  resting-model plans. `ext_eligible` is stamped once at issue
  (`issue_gate.stamp_issue`) and never rewritten; `None` (plans issued before
  v267) behaves as `EXT_ENTRIES=off`. A leg rule that reads the phase itself
  instead of these two is the bug.
- **Not resting.** Stop-entry plans and v192 waiting-market plans keep their
  RTH-only entry stage; outlook (`next_session_scan`) stop entries are the one
  exception and rest from issue. Turtle Soup is built PENDING with
  `waits_next_open=True` and fills at the 09:30 auction.
- **Print filter.** A print counts only inside `[bid, ask]` widened by
  `ext_prints.band(price, r_dollars)` (`EXT_PRINT_BAND_R`, never under a tick),
  with a quote no older than `EXT_QUOTE_MAX_AGE_S`. A crossed, zero-width or
  missing quote falls to `PREMARKET_STOP_CONFIRM_POLLS` consecutive polls
  beyond the level (`ext_prints.confirm_step`; counts in memory, so a restart
  resets them). Every level comparison uses half a tick (`fills.half_tick`);
  the strict limit rule is `fills.limit_through`, shared with the replay. A
  second copy of either is the bug.
- **Closed-loop clock for bar-count plans.** Under 23x5 a bar-count plan ends at
  `session_expiry.last_entry_session(plan)` (holiday calendar) at 20:00 ET, the time
  its order line states -- `_bar_count_expiry`, not the daily-bar count alone, which
  waited for a bar that only exists a session later. Any new place that says "cancel by"
  reads that one function. A print outside the widened NBBO is held even when it
  crosses no leg (`_step_uncrossed`): the extreme and give-back are one-way ratchets.
  A resting plan's tightened runner stop is told when it moves, in every live phase.
- **Minute bars or `sampled`.** `router.minute_bars_since` returns None unless
  Alpaca is the active provider and its newest bar is within
  `router.MINUTE_BARS_MAX_LAG` (120 s). None books the leg `sampled` from the
  poll price, never as a bar fill on stale data; the free SIP feed lags 15 min
  and always reads as None. `plan_manager.overnight_feed_status()` (the admin
  status block's `overnight_feed`) says which applies.
- **Untimed prints are never live.** `plan_manager.live_print(now, trade_at)`:
  a print with no timestamp, or from before the current phase began, is
  neither continuous nor a fill (yfinance `prepost=True` returns yesterday's
  after-hours close at 02:00 ET). `_last_seen` and every day stamp key on
  `plan_manager.bucket_day` (v266 `trade_date`), so a Friday print never makes
  Sunday 21:00 continuous, and a restart makes the next crossing a gap.
- **Fill prices** come from `ext_prints.stop_fill_price` /
  `ext_prints.limit_fill_price` through `PlanManager._stop_fill` /
  `_target_fill`; one minute bar touching stop and target books the stop. The
  booking print is stored (`fill_print`, `exit_print`, event
  `detail["print"]`) and shown by `lifecycle_embeds.session_print_line`.
- **R is booked once.** `net_r.net_r_total(plan, days=...)` sums all legs net
  of frictions through `frictions.net_r_legs` (the measured half-spread
  replaces model slippage on quoted legs) over `net_r.planned_risk(plan)`.
  `record_plan_fill` keeps the issue-time `shares`. Per-leg `r` values stay as
  booked before v267.
- **Heat rejects at issue.** `issue_gate.issue_rejection` runs before the plan
  is persisted on every issue path (`scan_run`, `short_run`, `outlook_run`,
  `strategy_pass`): open trades plus every PENDING plan without a trade row at
  `risk_pct`, a placeholder trade counted once. A breach logs
  `plan rejected (portfolio heat)` or `plan rejected (correlated heat)`; nothing
  is stored or posted. A quiet day is now the 2% cap **or** heat: grep both.
  The flag-only `heat_blocked` / `cluster_blocked` stamps remain for a race.
- **The brake is a DB row, never `.env`.** `ext_brake.BRAKE_KEY`
  (`"ext_brake"`) is a second `killswitch` row. `EXT_LOSS_STREAK` consecutive
  outside-regular stop-outs set it (`ext_brake.record_exit`);
  `ext_brake.ext_entries_effective()` is `EXT_ENTRIES == "on"` and brake off,
  and False when the read fails. Only the admin Risk page clears it
  (`POST /api/v1/risk/ext-brake` with `{"on": false}`). Flips reach only plans
  issued afterwards.
- **Expiry.** One-session plans end at `session_expiry.trade_date_end(D)`:
  20:00 New York on `D` under 23x5, the session close under rth.
- **The counterfactual is write-once.** `rth_counterfactual.run_pending` (the
  refresher's `rth_cf_step`, after the close) replays on completed RTH bars
  only and writes a `plan_rth_cf` row once the walk terminates;
  `PlanRthCfRepository.write_once` refuses a rewrite. `rth_pairs.decisive`
  (N = 100, seed 42) is a one-shot pre-registration:
  `scripts/reports/rth_cf_verdict.py --append` writes its verdict row once.
  Never re-run it, never lower N.
- **Complexity.** `PlanManager.poll` and `PlanManager._step_active` were over
  15 before v267 and may not grow; outside-regular rules live in
  `ext_feed.ExtFeedMixin` and named helpers.

## Bulk watchlist adds stall the scan

Adding 23 tickers during the US session (2026-12-29) made the next scan take 50 minutes instead of under a minute, with no alerts for any ticker meanwhile. The time was all in the crawl phase, at one busy CPU core, while `rth_guard` logged the new names' bar history one ticker at a time (about 2 minutes each); that the guard is the cost is inferred from the logs, not profiled. **Add many tickers only when the US session is closed**, or in small batches.
