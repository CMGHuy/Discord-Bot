# v262 — Async fetch path and quote freshness (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor · ui patch
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md)
**Brief:** `.superpowers/briefs/2026-12-03-v262-async-fetch-and-quote-freshness.md`
**Depends on:** v260 (V260-7, V260-8, V260-11, V260-15) and v261 (V261-1, V261-8, V261-10, V261-11), all unimplemented on 2026-12-03. Every task naming one under `needs:` is written against that task's post-implementation code shape (see `## Handoff`).

## Goal

The partner wants the watchlist to grow from 92 to about 150 tickers on the
current VM, with every scan still finishing inside the 5-minute interval and
every price an alert shows being visibly current. Analysis cost is v245's
track. This plan handles the other three scan phases (crawl, live prices,
enrichment), about 90 s at 92 tickers today and on course for about 145 s at
150. It also covers the gap that a live price can quietly fall back to an old
print or the daily close and still look live.

Once this ships, the scan's network fetches for frames and live prices run on
one market-data asyncio loop per process (a daemon thread, never the Discord
loop). That loop runs an HTTP/2 Alpaca client with at most four requests in
flight, and every request takes a token from the shared Postgres budget first.
yfinance stays in a spawned process, called by the scan only for the symbols
Alpaca could not price. The provider router keeps its one routing logic: the
scan passes it async-backed `ask` hooks in place of the sync Alpaca call, so
old-print handling, fallback labels and counters stay the same code. A
switch `MARKETDATA_ASYNC=off|shadow|on` gates all of it. In `shadow` mode the
sync path still serves the scan, and the async path refetches the same
symbols from the network afterwards, at a new tier-5 shadow asker. A
comparator logs completed-bar and quote differences until a 5-session soak
with enough statistical power says the paths match.

At alert time the existing re-quote (`Requote`, v171 D5) gains one targeted
refetch per ticker when its quote is older than 60 s in the regular session
or 5 min in the extended session. A plan still stale after that shows one
line in Discord and on the site: quote time in ET and Berlin, age, and how
far the entry sits from the last quote. A closed-session plan reads "last
close, <day>". Enrichment stops recomputing SPY context once per frame
(`market_context.context_block`, a byte-identical change proven on a recorded
scan). A headroom table sets the per-minute provider budgets.

What it leaves alone: how a setup is judged (no strategy, gate or threshold
changes), the live-price loop and the stop monitor (both stay on
`_run_bounded`; v263 moves them), the backtest cache, and replay. Success is
measured from production: crawl + live_prices + enrichment ≤ 60 s p50 at 150
tickers (`phases_s`), peak Alpaca use ≤ 50 % of 200 requests/min with
`budget.failed_open` = 0 (v261 events), every in-session alert knowing its
quote age, and a clean shadow soak before `on`.

## Architecture

- **`swingbot/core/marketdata/providers/alpaca_async.py`** (new): `AsyncAlpaca` on
  `httpx.AsyncClient(http2=True)` with `/v2/stocks/bars` (paginated by
  `next_page_token`, concatenated per symbol across pages, one `end` clamp
  per batch) and `/v2/stocks/snapshots` (JSON parsed into alpaca-py
  `Snapshot` models, then the unchanged `AlpacaProvider._detail` /
  `_price_verdict`). It has two injected callables: `gate(kind)` (budget) and
  `slot()` (concurrency). It emits v261 `provider.call` per HTTP request.
- **`swingbot/core/marketdata/md_loop.py`** (new): one lazily started daemon
  thread per process running an asyncio loop. `run(fn, deadline_s, label)`
  blocks with a hard deadline, while `submit(fn, label)` returns a future
  without blocking. A 1 s heartbeat feeds a stuck-loop watchdog (10 s) that
  restarts the loop, and two restarts inside one scan turn on the sync
  fallback. `slot()` is the `MARKETDATA_ASYNC_CONCURRENCY` semaphore, rebuilt
  after a SIGHUP. `take()` runs the blocking `budget.take` on a 2-thread
  executor, and a timeout counts as a denial.
- **`swingbot/core/marketdata/async_mode.py`** (new): `effective_mode()`
  refuses `shadow`/`on` (logs ERROR, answers `off`) unless
  `MARKETDATA_LAYER == "on"`.
- **Router and data hooks** (`router.latest_quotes(..., ask=None)`,
  `router.daily_bars(..., ask_bars=None)`, threaded through
  `data.get_current_price_batch` / `_price_batch_layer` / `_marked_quotes` /
  `get_daily_data_batch`, and the scan's yfinance passed in as `yf_fetch`).
  Defaults keep today's behaviour byte for byte. `marketdata` never imports
  `scanning`.
- **`swingbot/core/scanning/fetch_async.py`** (new): the scan-side glue. It
  holds the md_loop-backed `ask`/`ask_bars` hooks and the bounded yfinance
  callables (`_run_bounded` on top-level workers). `fetch.py` routes
  `_fetch_live_prices`, `_crawl_delta`/`_fetch_cold_frames` and
  `_fetch_frames` (both sector call sites) through it when async is on.
- **`swingbot/core/scanning/async_shadow.py`** (new): comparator (frame rule:
  completed-bar hash + in-progress containment; price rule: same `quote_at`
  exact, else same source class within 0.5 %; `trade_at` fallback;
  uncomparable). It also runs the rotating `logs/async_shadow.jsonl`, the
  per-scan `async_diffs` counts and the daily 15:00 ET cold sample.
  `scripts/reports/async_shadow_report.py` applies the switch criteria.
- **`swingbot/core/planning/freshness.py`** (new, pure): staleness rules per
  session and per asset clock (futures/metals), and the label text. Used by
  `Requote` (refetch decision), `alert_embeds.quote_line` and the trades API
  (`quote.label`). The site renders the server's label.
- **`market_context.context_block` / `attach(..., ctx=None)` / `block_for`**:
  SPY series computed once per scan, with all three callers passing the block.

## Global Constraints

- `MARKETDATA_ASYNC` choices `off|shadow|on`, default `off`, hot-reloadable (SIGHUP).
- `MARKETDATA_ASYNC_CONCURRENCY` 1-8, default 4. `QUOTE_STALE_SESSION_S` default 60. `QUOTE_STALE_EXTENDED_S` default 300.
- `shadow`/`on` refuse (ERROR log, behave as `off`) unless `MARKETDATA_LAYER=on`.
- httpx client: HTTP/2, keep-alive, connect timeout 3 s, read timeout 10 s; SIP feed for bars, the configured live feed (`ALPACA_LIVE_FEED` as the sync provider uses it) for snapshots.
- New image dependency `httpx[http2]` pinned in `requirements.txt` (httpx and h2 both pinned).
- The md_loop is **never** the Discord loop. `budget.take` **never** runs on the loop thread.
- yfinance is never called in-process on the md_loop or in the bot process's scan thread when async is on: it goes through `fetch._run_bounded` (spawned process).
- The async path writes only the live `market_data/` cache through the existing store functions and never touches `data/backtest_cache/` (`known-traps.md`, two caches).
- Shadow requests use `Asker.SCAN_SHADOW` (tier 5, reserve 0.50). A denied shadow request is skipped and counted, never retried. Shadow fetches bypass the shared cache read.
- Frame rule: hash completed bars only (interval ended before the earlier fetch time). The in-progress bar is checked for containment (later high ≥ earlier high, low ≤, volume ≥).
- Price rule: same `quote_at` → exact price and source. Different `quote_at` → same source class and ≤ 0.5 %. `quote_at=None` → compare `trade_at`. Both missing → uncomparable, never a match.
- Switch criteria: 5 full weekday sessions with 0 completed-bar diffs, 0 containment violations, 0 same-`quote_at` price diffs, 0 divergent diffs, at least 200 fetched frame pairs and 200 same-`quote_at` price pairs, plus one forced cold sample per session at 15:00 ET.
- Quote age = `now - quote_at` (print or quote time), never cache-write time. A quote with no timestamp has unknown age, which counts as stale.
- Refetch: at most one per ticker per scan (shared with the existing 5 s re-quote), at `Asker.REQUOTE`. A budget denial or failure labels the plan and never blocks the post.
- Closed session: no refetch, no stale warning, label `last close, <Ddd D Mon>` (e.g. `last close, Fri 28 Nov`).
- Still-stale label text: `as of 15:42 ET (21:42 Berlin) · 7 min old` (no drift text: partner, 2026-12-03). Age in s under 2 min, then min, then h. A delayed-feed price reads `yfinance, delayed`, never live.
- Futures and metals (GC=F, SI=F, XAUUSD, XAGUSD): no refetch. They use their own near-24 h clock and are labelled only when older than 5 min while their market is open.
- Refetch and label are live-only. Replay and backtest carry no `quote_at`.
- Enrichment changes are output-identical: `attach(ctx=...)` equals `attach(...)` bit for bit, `test_attach_is_truncation_invariant` keeps passing, and a recorded-scan frame-hash fixture (copied from live `market_data/`, never `data/backtest_cache/`) proves the scan path.
- Every function stays under cyclomatic complexity 15. `scan_run._sync_run_scan` (F, 94, legacy) must not get worse: wire phases through extracted helpers only.
- Per-task verification is the narrow run (`python scripts/dev/testrun.py file <test>`); no task runs the full suite. A task touching Postgres-backed tests runs `/replicate-prod-db` first.
- A new `tests/` directory joins exactly one suite in `tests/suites.toml` in the same commit.

## Contracts

Names, signatures and shapes later tasks consume. Final; a part writer that
finds one wrong returns `BLOCKED:` rather than changing it.

**V262-2 (config, mode, dependency)**
- `config.MARKETDATA_ASYNC: str` — `Field("MARKETDATA_ASYNC", ..., "Data Sources", type="select", default="off", options=["off","shadow","on"])`; `_MODE_VALUES["MARKETDATA_ASYNC"] = ("off", "shadow", "on")`.
- `config.MARKETDATA_ASYNC_CONCURRENCY: int` — `type="number", default="4", min=1, max=8, step=1`.
- `config.QUOTE_STALE_SESSION_S: float` — default `"60"`, min 10, max 600. `config.QUOTE_STALE_EXTENDED_S: float` — default `"300"`, min 30, max 3600.
- `swingbot/core/marketdata/async_mode.py`: `effective_mode() -> str` (`"off"|"shadow"|"on"`); `reset_warned() -> None` (tests).

**V262-3 (shadow asker)**
- `Asker.SCAN_SHADOW = "scan_shadow"`; `_PRIORITY[Asker.SCAN_SHADOW] = 5`; `_QUOTE_ATTR[Asker.SCAN_SHADOW] = "QUOTE_MAX_AGE_SCAN_S"`.

**V262-4 / V262-5 (`swingbot/core/marketdata/providers/alpaca_async.py`)**
- `DATA_URL = "https://data.alpaca.markets"`, `CONNECT_TIMEOUT_S = 3.0`, `READ_TIMEOUT_S = 10.0`.
- `class BudgetDenied(AlpacaMiss)`.
- `class AsyncAlpaca: __init__(self, key_id: str, secret: str, live_feed: str = "iex", *, client: httpx.AsyncClient | None = None, now: Callable[[], datetime] | None = None, gate: Callable[[str], Awaitable[bool]] | None = None, slot: Callable[[], AsyncContextManager] | None = None)`. `gate(kind)` (`kind` ∈ `"bars"`, `"snapshots"`) runs before each HTTP request; False raises `BudgetDenied`. `slot()` wraps each HTTP request. A 401/403 raises `AlpacaAuthError`; timeouts, transport errors and other statuses raise `AlpacaMiss`.
- `async def aclose(self) -> None`.
- `async def daily_bars(self, tickers: list[str], period: str) -> dict[str, pd.DataFrame]` — same keys, columns and values as `AlpacaProvider.daily_bars` (V262-4).
- `def snapshot_from_json(symbol: str, raw: dict) -> alpaca.data.models.snapshots.Snapshot` (V262-5).
- `async def latest_quote_answers(self, tickers: list[str], max_trade_age_s: float) -> tuple[dict[str, QuoteDetail], frozenset[str]]` and `async def latest_price_answers(...) -> tuple[dict[str, float], frozenset[str]]` — same shapes as the sync methods (V262-5).
- `def from_config(*, gate=None, slot=None, client=None) -> AsyncAlpaca | None` — None when the sync router has no active Alpaca provider (V262-4).

**V262-6 / V262-7 (`swingbot/core/marketdata/md_loop.py`)**
- `HEARTBEAT_S = 1.0`, `STUCK_AFTER_S = 10.0`, `MAX_RESTARTS_PER_SCAN = 2`.
- `run(fn: Callable[[], Awaitable[T]], deadline_s: float, label: str) -> T | None` — None on deadline (future cancelled, `stats()["timeouts"] += 1`, `swallowed(..., "marketdata.md_loop.run", ...)`) or on an exception raised by `fn` (logged, counted `errors`).
- `submit(fn: Callable[[], Awaitable[T]], label: str) -> concurrent.futures.Future`.
- `begin_scan() -> None`; `sync_fallback() -> bool` (True after `MAX_RESTARTS_PER_SCAN` restarts in the current scan); `generation() -> int` (bumps on each restart); `stats() -> dict` with keys `timeouts`, `errors`, `restarts`, `denied`, `budget_timeouts`, `in_flight_max`; `shutdown() -> None` (tests).
- V262-7: `MD_BUDGET_THREADS = 2`; `BUDGET_TAKE_TIMEOUT_S: float` (the side pool's checkout timeout); `slot() -> AsyncContextManager` (semaphore sized by `config.MARKETDATA_ASYNC_CONCURRENCY`, rebuilt by `run`/`submit` when the value changed); `async take(provider: str, asker: Asker) -> bool`; `gate_for(provider: str, asker: Asker) -> Callable[[str], Awaitable[bool]]`.

**V262-8 (router and data hooks; defaults unchanged)**
- `router.latest_quotes(tickers, yf_fetch, *, ask: Callable[[str, list], tuple[dict, frozenset]] | None = None)` — `ask(kind, wanted)` replaces `_ask_alpaca(kind, wanted)`.
- `router.daily_bars(tickers, period, yf_fetch, *, ask_bars: Callable[[list[list[str]], str], list[dict | None]] | None = None)` — replaces `_attempt_many("daily_bars", batches, period)`.
- `router.split_alpaca(tickers: list[str]) -> tuple[list[str], list[str]]` — public `_split`.
- `data.get_daily_data_batch(tickers, period="2y", *, ask_bars=None, yf_fetch=None)`; `data.get_current_price_batch(tickers, *, allow_stale=True, asker=Asker.SCAN, ask=None, yf_fetch=None)` (hooks used only on the layer path); `_price_batch_layer(..., ask=None, yf_fetch=None)`; `_marked_quotes(..., ask=None, yf_fetch=None)`.
- `data.price_batch_quote_times() -> dict[str, datetime | None]` — thread-local, like V260-7's `price_batch_sources()`: per ticker the served quote's `trade_at or quote_at`, reset at the start of each `_price_batch_layer` call.

**V262-9 (`swingbot/core/scanning/fetch_async.py`)**
- `def async_on() -> bool` — `effective_mode() == "on" and not md_loop.sync_fallback()`; `def shadow_on() -> bool` — `effective_mode() == "shadow"`.
- `def ask_quotes(kind: str, wanted: list[str], *, asker: Asker = Asker.SCAN) -> tuple[dict, frozenset]` (md_loop `run` on `AsyncAlpaca.latest_<kind>_answers`, `({}, frozenset())` on None).
- `def ask_bars(batches: list[list[str]], period: str, *, asker: Asker = Asker.SCAN) -> list[dict | None]` (batches gathered concurrently on the loop).
- `def bounded_yf_quotes(tickers: list[str]) -> dict[str, QuoteDetail]` and `def bounded_yf_daily(tickers: list[str], period: str) -> dict` — `fetch._run_bounded` over the top-level workers `_yf_quote_worker(tickers)` / `_yf_daily_worker(tickers, period)`.
- `def live_prices(tickers: list[str]) -> tuple[dict[str, float], dict[str, str], dict[str, datetime | None]]` (prices, source labels, quote times) and `def daily_frames(tickers: list[str], period: str) -> dict`.
- Test fixture `inline_md_loop` in `tests/scanning/conftest.py`: replaces `md_loop.run`/`submit` with in-thread `asyncio.run` and `fetch_async.bounded_*` with direct calls.

**V262-10 (live prices)**
- `fetch.live_quote_ages() -> list[float]` — ages (s) of the last `_fetch_live_prices` call's timestamped quotes. The sync worker returns its times under `sources["__quote_at__"]` (`{ticker: iso | None}`).

**V262-12 (`swingbot/core/scanning/async_shadow.py`)**
- `SHADOW_LOG_PATH = os.path.join(config.LOG_DIR, "async_shadow.jsonl")`; `PRICE_TOLERANCE = 0.005`.
- `completed_bars(df: pd.DataFrame, cutoff: datetime, interval: str) -> pd.DataFrame`; `frame_hash(df: pd.DataFrame) -> str`; `compare_frames(ticker, sync_df, async_df, *, sync_at, async_at, interval, sync_source) -> list[dict]`; `compare_quotes(ticker, sync: QuotePoint, shadow: QuotePoint) -> dict | None`; `@dataclass(frozen=True) QuotePoint(price: float | None, source: str | None, quote_at: datetime | None, trade_at: datetime | None)`.
- `class ShadowTally` with `record(diff_or_pair: dict)`, `snapshot_and_clear() -> dict` (keys: `frame_pairs_cache`, `frame_pairs_fetched`, `frame_diffs`, `containment`, `price_pairs_same`, `price_diffs`, `divergent`, `uncomparable`, `denied`).
- `append_log(rows: list[dict]) -> None` (rotating, same pattern as `cache_shadow.py`); `cold_sample_due(now: datetime, last_session: str | None) -> bool`.

**V262-13 (shadow wiring)**
- `fetch_async.shadow_quotes(sync_points: dict[str, QuotePoint]) -> None` and `fetch_async.shadow_frames(sync_frames: dict, sync_sources: dict, period: str, sync_at: datetime) -> None` — non-blocking (`md_loop.submit`), `Asker.SCAN_SHADOW`, cache bypassed.
- Scan telemetry key `async_diffs` (dict, `ShadowTally.snapshot_and_clear()`), present only when the mode is `shadow`.

**V262-15 (`swingbot/core/planning/freshness.py`)**
- `FUTURES_STALE_S = 300.0`; `is_spot_or_future(ticker: str) -> bool`; `futures_market_open(now: datetime) -> bool` (CME Globex: Sun 18:00 ET to Fri 17:00 ET, daily 17:00-18:00 ET break).
- `quote_age_s(quote: QuoteDetail | None, now: datetime) -> float | None` (freshest of `trade_at`/`quote_at`); `stale_limit_s(session: str) -> float | None` (`None` for `closed`); `is_stale(ticker: str, quote: QuoteDetail | None, now: datetime) -> bool`.
- `age_text(seconds: float) -> str`; `label_line(*, ticker: str, kind: str | None, confirmed: bool | None, session: str | None, quote_at: str | None, issued_at: str | None) -> str | None`. No `drift_text` (partner, 2026-12-03).

**V262-16 (refetch and stamping)**
- No new stored field: no `RebuildPrice.last`, no `quote_last`, no `quote_record["last"]` (partner, 2026-12-03). An unconfirmed in-session plan stamps `quote_at` with the stale quote's own time.
- `Requote.stats()` gains `stale_refetches` and `stale_after`.

**V262-18 (API)**
- `_QUOTE_PLAN_FIELDS` unchanged; `_quote_stamp` adds `"label"` (from `freshness.label_line`). `QuoteStamp` (frontend) gains `label: string | null`.

**V262-21 (`swingbot/core/market/market_context.py`)**
- `@dataclass(frozen=True) ContextBlock(series: tuple[tuple[str, pd.Series], ...])`; `context_block(spy_df: pd.DataFrame) -> ContextBlock`; `block_for(spy_df: pd.DataFrame) -> ContextBlock` (one-entry memo keyed by `(id(spy_df), len(spy_df), spy_df.index[-1])`, holding a strong reference); `attach(df, *, spy_df, cot_df=None, ctx: ContextBlock | None = None)`.

## Parallelisation

- **Sequential spine (async path):** V262-2 → V262-4 → V262-5 → V262-6 → V262-7 → V262-8 → V262-8b → V262-9 → V262-9b → V262-10 → V262-11 → V262-11b → V262-13 → V262-13b. Each consumes the previous task's contract (config → client → loop → hooks → glue → phases → shadow).
- **Independent starters:** V262-1 (new script, spec Results), V262-3 (`kinds.py`), V262-20 (fixture script and fixture dir). These can run beside the spine from the start.
- **Group A (parallel after V262-2):** V262-12 (`async_shadow.py`, pure), V262-15 (`freshness.py`, pure). Disjoint files from the spine.
- **Sequential edges:**
  - V262-10, V262-11, V262-13, V262-22, V262-26 all edit `swingbot/core/scanning/fetch.py` and/or `scan_run.py`, so they run in that order.
  - V262-13 needs V262-3 (`SCAN_SHADOW`), V262-12 (comparator) and V262-11b (frames and delta path).
  - V262-14 needs V262-12 (reads the log format).
  - V262-16 needs V262-15 (`is_stale`, `quote_age_s`). V262-17 and V262-18 need V262-16 (stamped `quote_at`, `label_line` inputs). V262-19 needs V262-18 (same `quote-line.ts`/`models.ts`).
  - V262-21 needs V262-20 (golden hashes are recorded before the change). V262-22 needs V262-21, V262-11 and V262-13b (`scan_run.py`).
  - V262-23 edits `swingbot/config.py` after V262-2 and needs V262-11b (call counts per kind). V262-26 also deletes the sync delta branch in `fetch.py`, and the shadow names V262-13/13b add (`shadow_quotes`, `shadow_frames`, `shadow_telemetry`, `reset_shadow`, `shadow_crawl`, `fetch._shadow_points`).
  - V262-24 needs every code task. V262-25 needs the release plus the 5-session soak. V262-26 needs V262-25 plus 10 clean weekday sessions on `on`; V262-26 → V262-26b (same release; 26b edits `fetch.py` after 26). V262-23 needs V262-14 (`tests/reports/` and its suite entry).
  - Cross-plan: V262-6 needs V261-1. V262-4 needs V261-8. V262-7 needs V260-11 and V261-10. V262-8b needs V260-7; V262-8 needs V261-8. V262-10 needs V260-8 and V261-11. V262-16 needs V260-15.
- **Group B (parallel):** V262-17 (Python embed) and V262-18 (API + frontend) touch disjoint files once V262-16 is in.

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V262-1 | Profile crawl, live-price and enrichment phases (which calls spawn) | 1 | sonnet | C `scripts/dev/profile_scan_phases.py`, C `tests/dev/test_profile_scan_phases.py`, M spec `## Results` | `summarize_profile(stats, *, top=25) -> dict` (results only; no runtime consumer) |
| V262-2 | Config keys, async mode refusal, `httpx[http2]` dependency | 1 | sonnet | M `swingbot/config.py`, M `.env.example`, M `requirements.txt`, C `swingbot/core/marketdata/async_mode.py`, C `tests/test_config_v262_keys.py`, C `tests/marketdata/test_async_mode.py` | `config.MARKETDATA_ASYNC`, `config.MARKETDATA_ASYNC_CONCURRENCY`, `config.QUOTE_STALE_SESSION_S`, `config.QUOTE_STALE_EXTENDED_S`, `effective_mode`, `reset_warned` |
| V262-3 | `Asker.SCAN_SHADOW` at tier 5 | 1 | haiku | M `swingbot/core/marketdata/shared/kinds.py`, M `tests/marketdata/test_shared_budget.py`, M `tests/marketdata/test_shared_kinds.py`, C `tests/marketdata/test_scan_shadow_asker.py` | `Asker.SCAN_SHADOW` |
| V262-4 | Async Alpaca client core (`_get`, errors, budget, `provider.call`) | 1 | sonnet | C `swingbot/core/marketdata/providers/alpaca_async.py`, C `tests/marketdata/test_alpaca_async_bars.py` | `AsyncAlpaca`, `_get`, `BudgetDenied`, `from_config`, `DATA_URL`, timeouts |
| V262-4b | Async Alpaca client: daily bars (pagination, per-symbol concat, end clamp) | 1 | sonnet | M `swingbot/core/marketdata/providers/alpaca_async.py`, M `tests/marketdata/test_alpaca_async_bars.py`, C `tests/marketdata/fixtures/alpaca_bars_page1.json`, C `tests/marketdata/fixtures/alpaca_bars_page2.json` | `MAX_PAGES`, `daily_bars` |
| V262-5 | Async Alpaca client: snapshots via alpaca-py models and the sync verdict code | 1b | sonnet | M `swingbot/core/marketdata/providers/alpaca_async.py`, C `tests/marketdata/test_alpaca_async_snapshots.py`, C `tests/marketdata/fixtures/alpaca_snapshots.json` | `snapshot_from_json`, `latest_quote_answers`, `latest_price_answers` |
| V262-6 | md_loop: daemon loop, `run`/`submit` with deadline, heartbeat watchdog, restarts | 2 | opus | C `swingbot/core/marketdata/md_loop.py`, C `tests/marketdata/test_md_loop.py` | `run`, `submit`, `begin_scan`, `sync_fallback`, `generation`, `stats`, `shutdown`, constants |
| V262-7 | md_loop: concurrency slot (SIGHUP rebuild) and budget take on an executor | 2 | sonnet | M `swingbot/core/marketdata/md_loop.py`, M `swingbot/core/db/side_engine.py`, C `tests/marketdata/test_md_loop_budget.py` | `slot`, `take`, `gate_for`, `MD_BUDGET_THREADS`, `BUDGET_TAKE_TIMEOUT_S` |
| V262-8 | Router accepts `ask` / `ask_bars` hooks | 2 | sonnet | M `swingbot/core/marketdata/providers/router.py`, C `tests/marketdata/test_router_ask_hooks.py` | `router.split_alpaca`, hook kwargs `ask=`/`ask_bars=` |
| V262-8b | Data threads `ask` / `ask_bars` / `yf_fetch` to the router; per-quote times | 2b | sonnet | M `swingbot/core/marketdata/data.py`, C `tests/marketdata/test_price_batch_quote_times.py` | data hook kwargs, `data.price_batch_quote_times` |
| V262-9 | `fetch_async`: md_loop-backed hooks, client, deadline, test fixture | 3 | opus | C `swingbot/core/scanning/fetch_async.py`, M `tests/scanning/conftest.py`, C `tests/scanning/test_fetch_async.py` | `async_on`, `shadow_on`, `ask_quotes`, `ask_bars`, `reset_clients`, `_client`, `_deadline`, `_batch_results`, fixture `inline_md_loop` |
| V262-9b | `fetch_async`: bounded yfinance workers, `live_prices`, `daily_frames` | 3 | opus | M `swingbot/core/scanning/fetch_async.py`, M `tests/scanning/conftest.py`, M `tests/scanning/test_fetch_async.py` | `bounded_yf_quotes`, `bounded_yf_daily`, `_yf_quote_worker`, `_yf_daily_worker`, `live_prices`, `daily_frames`; fixture swaps `bounded_*` |
| V262-10 | Live-price phase on the async path; quote ages into `quotes.summary`; `begin_scan` | 3 | opus | M `swingbot/core/scanning/fetch.py`, M `swingbot/core/scanning/scan_run.py`, M `tests/scanning/test_scan_events.py`, C `tests/scanning/test_live_prices_async.py` | `fetch.live_quote_ages`, worker `__quote_at__` key |
| V262-11 | Cold chunks and both sector `_fetch_frames` sites on the async path | 3 | opus | M `swingbot/core/scanning/fetch.py`, C `tests/scanning/test_frames_async.py` | — |
| V262-11b | Delta crawl on the async path (ranged async bars, alpaca-all window and full fetch) | 3b | opus | M `swingbot/core/marketdata/providers/alpaca_async.py`, M `tests/marketdata/test_alpaca_async_bars.py`, M `swingbot/core/scanning/fetch_async.py`, M `swingbot/core/scanning/fetch.py`, C `tests/scanning/test_delta_async.py` | `AsyncAlpaca.daily_bars_between(tickers, start: date, end: date)`, `fetch_async.delta_window(tickers, start, end, *, asker=Asker.SCAN)`, `fetch_async.delta_full(tickers, *, asker=Asker.SCAN)` |
| V262-12 | Shadow comparator, frame rule: completed-bar hash, live-bar containment, buckets | 4 | opus | C `swingbot/core/scanning/async_shadow.py`, C `tests/scanning/test_async_shadow.py` | `completed_bars`, `frame_hash`, `compare_frames`, `SHADOW_LOG_PATH` |
| V262-12b | Shadow comparator: price rule, tally, rotating log, cold-sample clock | 4 | opus | M `swingbot/core/scanning/async_shadow.py`, M `tests/scanning/test_async_shadow.py` | `QuotePoint`, `compare_quotes`, `ShadowTally`, `append_log`, `cold_sample_due`, `session_key`, `source_class`, `TALLY_KEYS`, `LOGGED_VERDICTS`, `SHADOW_BACKUPS`, `close_writers` |
| V262-13 | Shadow wiring: cache-bypassing refetch of quotes and frames at tier 5, `async_diffs` counts | 4 | opus | M `swingbot/core/scanning/fetch_async.py`, C `tests/scanning/test_shadow_wiring.py` | `shadow_quotes`, `shadow_frames`, `shadow_telemetry`, `reset_shadow`, telemetry `async_diffs` |
| V262-13b | Shadow wiring: daily cold sample, live-price hand-over, base-crawl and telemetry hooks in the scan | 4 | opus | M `swingbot/core/scanning/fetch_async.py`, M `swingbot/core/scanning/fetch.py`, M `swingbot/core/scanning/scan_run.py`, M `tests/scanning/test_shadow_wiring.py` | `fetch_async.shadow_crawl(tickers, frames, sync_at, *, now=None)`, `fetch._shadow_points` |
| V262-14 | Shadow soak report with the switch criteria and power floor | 4b | opus | C `scripts/reports/async_shadow_report.py`, C `tests/reports/__init__.py`, C `tests/reports/test_async_shadow_report.py`, M `tests/suites.toml` | `evaluate(rows, *, min_sessions=5, min_pairs=200) -> dict`; `tests/reports/` in the `tooling` suite |
| V262-15 | Freshness rules and label text (pure) | 5 | sonnet | C `swingbot/core/planning/freshness.py`, C `tests/planning/test_freshness.py` | `quote_age_s`, `stale_limit_s`, `is_stale`, `is_spot_or_future`, `futures_market_open`, `age_text`, `label_line`, `FUTURES_STALE_S`, `quote_time(quote)`, `DELAYED_LABEL`, `stale_text`, `close_text` |
| V262-16 | One stale refetch per ticker in `Requote`; stamp the stale quote's time | 5 | opus | M `swingbot/core/scanning/requote.py`, M `swingbot/core/planning/rebuild.py`, M `swingbot/core/planning/plan_types.py`, M `tests/scanning/test_requote.py`, M `tests/planning/test_rebuild.py`, C `tests/scanning/test_requote_stale.py` | `Requote.stats()` keys, `rebuild.with_quote_time(price, at)` |
| V262-17 | Discord quote line: stale label, closed-session close, delayed feed | 5 | sonnet | M `swingbot/core/scanning/alert_embeds.py`, M `tests/scanning/test_embed_quote_line.py` | — |
| V262-18 | Trades API `quote.label`; `quoteLine` renders it; plan detail page at three widths | 5 | sonnet | M `swingbot/admin/api_v1/trades.py`, M `frontend/src/app/api/models.ts`, M `frontend/src/app/workspaces/trades/quote-line.ts`, M `frontend/src/app/workspaces/trades/quote-line.spec.ts`, M `frontend/src/app/workspaces/plans/plan-detail.ts`, M `frontend/src/app/workspaces/plans/plan-detail.component.scss`, M `tests/admin/test_api_quote_fields.py`, C `tests/admin/test_quote_stamp_label.py` | API key `"label"`, `QuoteStamp.label`, `quoteLabel(q)` |
| V262-19 | Trade detail and position card: the label at three widths | 5 | sonnet | M `frontend/src/app/workspaces/trades/trade-detail.ts`, M `frontend/src/app/workspaces/trades/position-card.ts`, C `frontend/src/app/workspaces/trades/quote-label-layout.spec.ts` | — |
| V262-20 | Recorded-scan fixture and golden enrichment hashes | 6 | sonnet | C `scripts/dev/record_scan_fixture.py`, C `tests/fixtures/v262_recorded_scan/` (frames + `manifest.json` + `golden_hashes.json`), C `tests/scanning/test_enrichment_golden.py`, M `tests/suites.toml` (split `scanning`: new `scanning-short-shock` takes `test_sh*.py`) | `enrich_frames(frames, spy_df) -> dict`, `hash_frames(frames) -> dict[str, str]` (in the test module) |
| V262-21 | `context_block` and `attach(ctx=)` bit for bit | 6 | opus | M `swingbot/core/market/market_context.py`, M `tests/market/test_market_context.py` | `ContextBlock`, `context_block`, `block_for`, `attach(..., ctx=)` |
| V262-22 | The three `attach` callers pass the block | 6 | opus | M `swingbot/core/scanning/scan_run.py`, M `swingbot/core/scanning/short_run.py`, M `swingbot/core/scanning/strategy_pass.py`, C `tests/scanning/test_context_block_callers.py` | — |
| V262-23 | Headroom table and provider budget defaults | 6 | sonnet | C `scripts/reports/alpaca_headroom.py`, C `tests/reports/test_alpaca_headroom.py`, M `swingbot/config.py`, M `.env.example`, M spec `## Results` | `headroom(calls_per_scan: dict[str, float], scans_per_min: float, tickers: int, limit: int) -> dict` |
| V262-24 | Docs and runbook: architecture, known traps, deploy with `shadow`, Codex mirror | 6 | haiku | M `docs/claude/architecture.md`, M `docs/claude/known-traps.md`, M `AGENTS.md`, M `docs/deploy/DEPLOY_HETZNER.md` | — |
| V262-25 | Soak readback, switch `on` via mirror-prod, goals 1-2, refresher retune, watchlist steps | 6b | opus | M spec `## Results`, M `docs/deploy/DEPLOY_HETZNER.md`, M `.env.example` (documented default stays `off`), M this index `## Handoff` | — |
| V262-26 | Delete the shadow artifacts: comparator, report, log, `async_diffs`, the `shadow` mode | 6b | opus | D `swingbot/core/scanning/async_shadow.py`, D `scripts/reports/async_shadow_report.py`, D `tests/scanning/test_async_shadow.py`, D `tests/scanning/test_shadow_wiring.py`, D `tests/reports/test_async_shadow_report.py`, M `swingbot/core/scanning/fetch_async.py`, M `swingbot/core/scanning/fetch.py`, M `swingbot/core/scanning/scan_run.py`, M `swingbot/config.py`, M `swingbot/core/marketdata/async_mode.py`, M `.env.example`, M `tests/test_config_v262_keys.py`, M `tests/marketdata/test_async_mode.py`, M `tests/scanning/test_fetch_async.py`, M `docs/claude/architecture.md`, M `docs/claude/known-traps.md`, M `docs/deploy/DEPLOY_HETZNER.md` | `MARKETDATA_ASYNC` choices `off|on` |
| V262-26b | Delete the scan's sync Alpaca branches (live prices, cold batches, delta crawl) | 6b | opus | M `swingbot/core/scanning/fetch.py`, M `tests/conftest.py`, M `pytest.ini`, M `tests/scanning/test_live_prices_async.py`, M `tests/scanning/test_frames_async.py`, M `tests/scanning/test_delta_async.py`, M `tests/scanning/test_fetch_async.py`, M `docs/claude/known-traps.md` | test marker `real_fetch_async` |

## Context refs

```text
V262-1 | part: 1 | code: +scripts/dev/profile_scan_phases.py, +tests/dev/test_profile_scan_phases.py, swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/fetch.py::_crawl_delta, swingbot/core/scanning/fetch.py::_fetch_cold_frames, swingbot/core/scanning/fetch.py::_fetch_live_prices, swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/scanning/fetch.py::_fetch_frames, swingbot/core/scanning/scan_run.py::_sync_run_scan | spec: Why; Enrichment: profile first; Results | needs: -
V262-2 | part: 1 | code: swingbot/config.py, .env.example, requirements.txt, tests/infra/test_env_example_sync.py, tests/test_config_v171_keys.py, swingbot/core/marketdata/shared/budget.py::_on, +swingbot/core/marketdata/async_mode.py, +tests/test_config_v262_keys.py, +tests/marketdata/test_async_mode.py | spec: Market-data loop; Switch and shadow soak; Async Alpaca client | needs: -
V262-3 | part: 1 | code: swingbot/core/marketdata/shared/kinds.py::Asker, swingbot/core/marketdata/shared/budget.py::take, tests/marketdata/test_shared_budget.py, +tests/marketdata/test_scan_shadow_asker.py | spec: Switch and shadow soak | needs: -
V262-4 | part: 1 | code: swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider, swingbot/core/marketdata/providers/alpaca_provider.py::_frames_from_raw, swingbot/core/marketdata/providers/alpaca_provider.py::symbols_per_request, swingbot/core/marketdata/providers/router.py::_active_provider, tests/marketdata/test_alpaca_provider.py, +swingbot/core/marketdata/providers/alpaca_async.py, +tests/marketdata/test_alpaca_async_bars.py, +tests/marketdata/fixtures/alpaca_bars_page1.json, +tests/marketdata/fixtures/alpaca_bars_page2.json | spec: Async Alpaca client; Error handling; Testing | needs: V262-2
V262-5 | part: 1 | code: swingbot/core/marketdata/providers/alpaca_async.py, swingbot/core/marketdata/providers/alpaca_provider.py::AlpacaProvider, swingbot/core/marketdata/shared/kinds.py::QuoteDetail, tests/marketdata/test_alpaca_provider.py, +tests/marketdata/test_alpaca_async_snapshots.py, +tests/marketdata/fixtures/alpaca_snapshots.json | spec: Async Alpaca client; Testing | needs: V262-4
V262-6 | part: 2 | code: swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/infra/swallowed.py::swallowed, +swingbot/core/marketdata/md_loop.py, +tests/marketdata/test_md_loop.py | spec: Market-data loop; Error handling; Testing | needs: V262-2
V262-7 | part: 2 | code: swingbot/core/marketdata/md_loop.py, swingbot/core/marketdata/shared/budget.py::take, swingbot/core/db/side_engine.py, tests/marketdata/test_shared_budget.py, +tests/marketdata/test_md_loop_budget.py | spec: Market-data loop; Testing | needs: V262-6
V262-8 | part: 2 | code: swingbot/core/marketdata/providers/router.py::latest_quotes, swingbot/core/marketdata/providers/router.py::daily_bars, swingbot/core/marketdata/providers/router.py::_ask_alpaca, swingbot/core/marketdata/providers/router.py::_split, swingbot/core/marketdata/providers/router.py::_attempt_many, tests/marketdata/test_provider_router.py, +tests/marketdata/test_router_ask_hooks.py | spec: yfinance stays a fallback, in a process; Async Alpaca client | needs: V262-5
V262-8b | part: 2b | code: swingbot/core/marketdata/data.py::get_current_price_batch, swingbot/core/marketdata/data.py::_price_batch_layer, swingbot/core/marketdata/data.py::_marked_quotes, swingbot/core/marketdata/data.py::get_daily_data_batch, tests/marketdata/test_quote_layer.py, +tests/marketdata/test_price_batch_quote_times.py | spec: yfinance stays a fallback, in a process; Quote freshness | needs: V262-8
V262-9 | part: 3 | code: swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/scanning/fetch.py::_price_batch_with_sources, swingbot/core/marketdata/data.py::_yf_daily_batch, swingbot/core/marketdata/md_loop.py, swingbot/core/marketdata/providers/alpaca_async.py, swingbot/core/marketdata/async_mode.py, tests/scanning/conftest.py, +swingbot/core/scanning/fetch_async.py, +tests/scanning/test_fetch_async.py | spec: Market-data loop; yfinance stays a fallback, in a process; Who still spawns processes | needs: V262-7, V262-8, V262-8b
V262-9b | part: 3 | code: swingbot/core/scanning/fetch_async.py, swingbot/core/scanning/fetch.py::_run_bounded, swingbot/core/marketdata/data.py::_yf_quote_details, swingbot/core/marketdata/data.py::_yf_daily_batch, tests/scanning/conftest.py, tests/scanning/test_fetch_async.py | spec: yfinance stays a fallback, in a process; Who still spawns processes | needs: V262-9
V262-10 | part: 3 | code: swingbot/core/scanning/fetch.py::_fetch_live_prices, swingbot/core/scanning/fetch.py::_price_batch_with_sources, swingbot/core/scanning/fetch.py::_record_price_sources, swingbot/core/scanning/fetch.py::_merge_worker_counts, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/fetch_async.py, tests/scanning/test_scan_events.py, tests/scanning/test_scan_telemetry_sources.py, +tests/scanning/test_live_prices_async.py | spec: Market-data loop; Quote freshness; Goals | needs: V262-9b
V262-11 | part: 3 | code: swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/fetch.py::_crawl_delta, swingbot/core/scanning/fetch.py::_fetch_cold_frames, swingbot/core/scanning/fetch.py::_cold_chunk, swingbot/core/scanning/fetch.py::_fetch_frames, swingbot/core/scanning/scan_run.py::_short_reference, swingbot/core/scanning/fetch_async.py, +tests/scanning/test_frames_async.py | spec: Market-data loop; Enrichment: profile first; Who still spawns processes | needs: V262-10, V262-1
V262-11b | part: 3b | code: swingbot/core/marketdata/providers/alpaca_async.py, swingbot/core/marketdata/daily_delta.py::provider_window, swingbot/core/marketdata/daily_delta.py::provider_full, swingbot/core/marketdata/providers/router.py::daily_bars_between, swingbot/core/scanning/fetch.py::_delta_window_fetch, swingbot/core/scanning/fetch.py::_delta_full_fetch, swingbot/core/scanning/fetch_async.py, tests/marketdata/test_alpaca_async_bars.py, +tests/scanning/test_delta_async.py | spec: Market-data loop; Who still spawns processes | needs: V262-11
V262-12 | part: 4 | code: swingbot/core/scanning/cache_shadow.py, swingbot/core/marketdata/providers/base.py, +swingbot/core/scanning/async_shadow.py, +tests/scanning/test_async_shadow.py | spec: Switch and shadow soak; Testing | needs: V262-2
V262-12b | part: 4 | code: swingbot/core/scanning/async_shadow.py, tests/scanning/test_async_shadow.py | spec: Switch and shadow soak; Testing | needs: V262-12
V262-13 | part: 4 | code: swingbot/core/scanning/fetch_async.py, swingbot/core/scanning/async_shadow.py, swingbot/core/scanning/fetch.py::_fetch_live_prices, swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/telemetry.py::log_scan_telemetry, +tests/scanning/test_shadow_wiring.py | spec: Switch and shadow soak; Market-data loop | needs: V262-11b, V262-12b, V262-3
V262-13b | part: 4 | code: swingbot/core/scanning/fetch_async.py, swingbot/core/scanning/fetch.py::_fetch_live_prices, swingbot/core/scanning/fetch.py::_crawl_latest_data, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/telemetry.py::log_scan_telemetry, tests/scanning/test_shadow_wiring.py | spec: Switch and shadow soak; Market-data loop | needs: V262-13
V262-14 | part: 4b | code: swingbot/core/scanning/async_shadow.py, +scripts/reports/async_shadow_report.py, +tests/reports/__init__.py, +tests/reports/test_async_shadow_report.py, tests/suites.toml | spec: Switch and shadow soak; Rollout | needs: V262-12b
V262-15 | part: 5 | code: swingbot/core/planning/rebuild.py::session_label, swingbot/core/market/session.py::now_et, swingbot/core/market/session.py::now_berlin, swingbot/core/market/session.py::last_regular_close, swingbot/core/marketdata/spot_metals.py, swingbot/core/marketdata/asset_class.py::classify, swingbot/core/marketdata/shared/kinds.py::QuoteDetail, +swingbot/core/planning/freshness.py, +tests/planning/test_freshness.py | spec: Quote freshness; Testing | needs: V262-2
V262-16 | part: 5 | code: swingbot/core/scanning/requote.py::Requote, swingbot/core/scanning/requote.py::_default_quote_fn, swingbot/core/planning/rebuild.py::RebuildPrice, swingbot/core/planning/rebuild.py::choose_rebuild_price, swingbot/core/planning/rebuild.py::stamp_quote, swingbot/core/planning/rebuild.py::quote_record, swingbot/core/planning/plan_types.py::TradePlanV2, swingbot/core/planning/plan_types.py::plan_to_dict, swingbot/core/planning/freshness.py, tests/scanning/test_requote.py, tests/planning/test_rebuild.py, +tests/scanning/test_requote_stale.py | spec: Quote freshness; Error handling | needs: V262-15
V262-17 | part: 5 | code: swingbot/core/scanning/alert_embeds.py::quote_line, swingbot/core/scanning/alert_embeds.py::_print_age_s, swingbot/core/scanning/alert_embeds.py::_quote_fields, swingbot/core/planning/freshness.py, tests/scanning/test_embed_quote_line.py | spec: Quote freshness | needs: V262-16
V262-18 | part: 5 | code: swingbot/admin/api_v1/trades.py::_quote_stamp, swingbot/admin/api_v1/trades.py::+_quote_label, tests/admin/test_api_quote_fields.py, frontend/src/app/workspaces/plans/plan-detail.component.scss, swingbot/core/planning/freshness.py, frontend/src/app/api/models.ts, frontend/src/app/workspaces/trades/quote-line.ts, frontend/src/app/workspaces/trades/quote-line.spec.ts, frontend/src/app/workspaces/plans/plan-detail.ts, +tests/admin/test_quote_stamp_label.py | spec: Quote freshness; Testing | needs: V262-16
V262-19 | part: 5 | code: frontend/src/app/workspaces/trades/trade-detail.ts, frontend/src/app/workspaces/trades/position-card.ts, frontend/src/app/workspaces/trades/quote-line.ts, +frontend/src/app/workspaces/trades/quote-label-layout.spec.ts | spec: Quote freshness; Testing | needs: V262-18
V262-20 | part: 6 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/market/market_context.py::attach, swingbot/core/scanning/fetch.py::_load_cached_daily, tests/suites.toml, +scripts/dev/record_scan_fixture.py, +tests/fixtures/v262_recorded_scan, +tests/scanning/test_enrichment_golden.py | spec: Enrichment: profile first; Testing | needs: -
V262-21 | part: 6 | code: swingbot/core/market/market_context.py::attach, swingbot/core/market/market_context.py::_rv_percentile, swingbot/core/market/market_context.py::_spy_down, swingbot/core/market/market_context.py::_spy_ret63, tests/market/test_market_context.py, tests/market/test_market_context.py::+test_attach_ctx_equals_per_frame | spec: Enrichment: profile first; Testing | needs: V262-20
V262-22 | part: 6 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/short_run.py, swingbot/core/scanning/strategy_pass.py, swingbot/core/market/market_context.py, tests/scanning/test_enrichment_golden.py, +tests/scanning/test_context_block_callers.py | spec: Enrichment: profile first | needs: V262-21, V262-13b
V262-23 | part: 6 | code: swingbot/config.py, .env.example, swingbot/core/marketdata/shared/budget.py::take, +scripts/reports/alpaca_headroom.py, +tests/reports/test_alpaca_headroom.py | spec: Refresh budget and rate-limit headroom; Goals | needs: V262-2, V262-11b, V262-14
V262-24 | part: 6 | code: docs/claude/architecture.md, docs/claude/known-traps.md, AGENTS.md, docs/deploy/DEPLOY_HETZNER.md | spec: Rollout; Error handling; Who still spawns processes | needs: V262-22, V262-23, V262-19, V262-14
V262-25 | part: 6b | code: scripts/reports/async_shadow_report.py | spec: Rollout; Goals; Refresh budget and rate-limit headroom; Results | needs: V262-24
V262-26 | part: 6b | code: swingbot/core/scanning/fetch.py, swingbot/core/scanning/fetch_async.py, swingbot/core/scanning/async_shadow.py, swingbot/core/scanning/scan_run.py::_sync_run_scan, scripts/reports/async_shadow_report.py, swingbot/config.py, swingbot/core/marketdata/async_mode.py, .env.example, tests/marketdata/test_async_mode.py, tests/scanning/test_fetch_async.py, docs/claude/architecture.md, docs/claude/known-traps.md, docs/deploy/DEPLOY_HETZNER.md | spec: Switch and shadow soak; Rollout; Error handling | needs: V262-25
V262-26b | part: 6b | code: swingbot/core/scanning/fetch.py, tests/conftest.py, pytest.ini, tests/scanning/test_live_prices_async.py, tests/scanning/test_frames_async.py, tests/scanning/test_delta_async.py, tests/scanning/test_fetch_async.py, docs/claude/known-traps.md | spec: Rollout; Who still spawns processes | needs: V262-26
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-03-v262-async-fetch-and-quote-freshness_1-async-client.md` | V262-1..V262-4b | Profile, config and mode refusal, shadow asker, async Alpaca client core and bars |
| 1b | `2026-12-03-v262-async-fetch-and-quote-freshness_1b-async-snapshots.md` | V262-5 | Async Alpaca snapshots |
| 2 | `2026-12-03-v262-async-fetch-and-quote-freshness_2-md-loop.md` | V262-6..V262-8 | Market-data loop (deadline, watchdog, slot, budget) and router hooks |
| 2b | `2026-12-03-v262-async-fetch-and-quote-freshness_2b-data-hooks.md` | V262-8b | Data hooks and per-quote times |
| 3 | `2026-12-03-v262-async-fetch-and-quote-freshness_3-scan-phases.md` | V262-9..V262-11 | Scan glue, live prices and frames on the async path |
| 3b | `2026-12-03-v262-async-fetch-and-quote-freshness_3b-delta-crawl.md` | V262-11b | Delta crawl window/full fetches on the async path |
| 4 | `2026-12-03-v262-async-fetch-and-quote-freshness_4-shadow-soak.md` | V262-12..V262-13b | Comparator and shadow wiring |
| 4b | `2026-12-03-v262-async-fetch-and-quote-freshness_4b-soak-report.md` | V262-14 | Soak report |
| 5 | `2026-12-03-v262-async-fetch-and-quote-freshness_5-quote-freshness.md` | V262-15..V262-19 | Freshness rules, stale refetch, Discord and site labels |
| 6 | `2026-12-03-v262-async-fetch-and-quote-freshness_6-enrichment-release.md` | V262-20..V262-24 | Recorded-scan golden, context block, headroom, docs |
| 6b | `2026-12-03-v262-async-fetch-and-quote-freshness_6b-release.md` | V262-25..V262-26b | Soak readback, switch on, shadow and sync deletion |

## Spec coverage

| Spec section | Tasks |
|---|---|
| Goals 1-2 (phase p50, Alpaca use, `budget.failed_open`) | V262-23 (budgets), V262-25 (measured) |
| Goal 3 (quote age, refetch, label) | V262-10 (ages), V262-15..V262-19 |
| Goal 4 (byte-identical, shadow) | V262-12..V262-14, V262-25 |
| Async Alpaca client | V262-2 (dependency), V262-4, V262-5 |
| Market-data loop | V262-2 (config), V262-6, V262-7, V262-9 |
| Who still spawns processes | V262-9..V262-11 (scan only); V262-24 (documented) |
| yfinance stays a fallback, in a process | V262-8 (hooks), V262-9 (bounded workers) |
| Switch and shadow soak | V262-2, V262-3, V262-12..V262-14, V262-25, V262-26, V262-26b |
| Quote freshness | V262-15..V262-19 |
| Enrichment: profile first | V262-1, V262-20..V262-22, V262-11 (sector frames) |
| Refresh budget and rate-limit headroom | V262-23, V262-25 (refresher retune) |
| Error handling / blast radius / rollback | V262-6, V262-9, V262-16, V262-24 |
| Rollout 1-4 | V262-24..V262-26b |

## Handoff

Brief findings resolved here (the code wins over the spec where they disagree):

1. **Refetch site.** The stale-quote refetch lives in `Requote._rebuild`
   (`swingbot/core/scanning/requote.py`), right after `_ensure_fresh` and
   before `choose_rebuild_price`. It does not go inside `rebuild_before_post`,
   which receives a ready `RebuildPrice`. The refetch reuses `Requote._fetch`
   (`data.get_quote_batch` at `Asker.REQUOTE`, `max_age_s=0`, whose chain is
   Alpaca snapshot then yfinance 1-minute). "At most one refetch per ticker
   per scan" shares `Requote._requoted` with the existing 5 s re-quote: a
   ticker already re-quoted is not refetched again. Thresholds are
   `QUOTE_STALE_SESSION_S` (60 s, regular) and `QUOTE_STALE_EXTENDED_S` (5 min,
   pre-market/after-hours), applied to the quote's print age
   (`freshness.quote_age_s`), not to the fetch age the 5 s rule uses.
   `choose_rebuild_price` and `REBUILD_PRICE_MAX_AGE_S` are unchanged, so D5's
   confirmed/unconfirmed outcome is exactly today's. "The alert asker's tier"
   is `Asker.REQUOTE` (tier 2).
2. **Shadow asker.** No scan-side tier-5 asker existed. V262-3 adds
   `Asker.SCAN_SHADOW` (priority 5, reserve 0.50, quote window
   `QUOTE_MAX_AGE_SCAN_S`). Shadow fetches bypass the cache, so the window is
   moot for them.
3. **Crawl spawn claim.** `_crawl_latest_data` is cache-first, so the "46 s is
   process spawn" claim is unproven. V262-1 profiles which crawl sub-calls
   reach `_run_bounded` (delta, cold chunks, sector `_fetch_frames`) and records
   the split in the spec's `## Results`. V262-11 routes every network sub-call
   of the crawl through the async path regardless (the spec's design), but no
   task claims a crawl saving before V262-1's numbers exist. The live-price
   chunk is the confirmed `_run_bounded` user (V262-10).
4. **Line drift.** `plan_types.py` quote fields sit at 196-200 (spec cites 186-197).
5. **Sibling plans.** v260 and v261 are unimplemented. Tasks declare `needs:`
   on V260-7/8/11/15 and V261-1/8/10/11 and are written against their
   post-task shapes, as recorded in the v260/v261 indexes' Contracts:
   `price_batch_sources()`, `SOURCE_CACHE`/`SOURCE_STALE`, `_PRICE_SOURCE_KEYS`
   with `cache`/`stale` (V260-7/8); `connection_budget` (V260-11);
   `is_extended_session_open` and no 1-minute yfinance off-session (V260-15);
   `config.PROCESS_ROLE` (V261-1);
   `call_events.emit_call(provider, kind, symbols, started, outcome, status)`
   and `outcome_of(exc, result, *, late)` (V261-8); `budget.failed_open`
   (V261-10); `scan_events.emit_quotes_summary(sources, ages_s=())` (V261-11).
   `plan_lint.py` accepts only same-plan ids under `needs:`, so the cross-plan
   edges live in `## Parallelisation` ("Cross-plan") and in each task's text;
   an implementer starting a v262 task before those sibling tasks are merged
   stops.
6. **Dependency.** `httpx[http2]` is not in `requirements.txt`. V262-2 pins
   `httpx[http2]==0.28.1` (the locally installed httpx) plus an explicit `h2`
   pin at the version that install resolves.

Decisions made while writing the index (controller, check these):

- **Router hooks rather than a second routing path.** The async path plugs
  into the router (`ask=`, `ask_bars=`) and the layer (`data.*` kwargs), so
  cache reads, leases, writes, old-print handling, fallback labels and
  counters stay one code path. Only the network call and the yfinance call
  are swapped. In `on` mode, spot metals still go through the existing spawned
  worker (`_price_batch_with_sources`), because spot quotes can reach yfinance
  in-process.
- **No new stored field (partner, 2026-12-03).** The index writer proposed
  `TradePlanV2.quote_last` for a drift phrase ("entry 1.8 % above last"); the
  partner dropped the drift text instead. The still-stale label shows only
  the quote time and age. For an unconfirmed in-session plan V262-16 stamps
  the existing `quote_at` with the stale quote's own time, so the label is
  reproducible from stamped fields; the spec's "adds no stored field" holds.
- **The label is computed server-side.** `freshness.label_line` renders it
  for the embed, and the trades API returns it as `quote.label`. The site
  shows `label` when present (so ET/Berlin formatting is not duplicated in
  TypeScript) and falls back to today's `quoteLine` text.
- **Shadow comparisons are non-blocking.** They are submitted on the md_loop
  after the sync phase, and their counts are drained into the next telemetry
  row's `async_diffs`, so shadow mode adds no scan latency.
- **What V262-26 deletes.** The "sync Alpaca path" it deletes is the scan's
  `off`/`shadow` branches in `fetch.py`, plus the comparator, report, log and
  `async_diffs`. `alpaca_provider.py` stays, because the router still serves
  the live-price loop, the stop monitor and admin through it until v263.
- **Headroom table location.** It goes in the spec's `## Results`
  (generated by `scripts/reports/alpaca_headroom.py`), not in a new doc.

V262-25: phase D (goals 1-2, refresher) done at 2026-12-29T18:05:43Z; phase E step 1 (92 to 115) added 2026-12-29T18:15:57Z, readout from about 2027-01-05; V262-26 due from 2027-01-06 (10 clean weekday sessions on `on`).
