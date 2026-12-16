# v263 — Alert and exit latency (index)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Bump:** bot minor
**Edge:** none (integrity)
**Screen:** exempt (integrity)
**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md)
**Brief:** `.superpowers/briefs/2026-12-03-v263-alert-and-exit-latency.md`
**Depends on:** v260 (V260-13), v261 (V261-1, V261-2, V261-11, V261-12) and v262 (V262-6, V262-9, V262-9b, V262-10, V262-13, V262-16, V262-22). All were unimplemented on 2026-12-03. Every task that names one in `## Parallelisation` (Cross-plan) is written against that task's code shape after it lands (see `## Handoff`).

## Goal

The partner places resting orders from the bot's alerts, and two kinds of
delay cost fills. First, an alert waits for the whole scan. A setup found on
the third ticker is built, logged and posted only after all 92 tickers are
analysed, deduplicated and sorted: 356 s p50 and 423 s p90 today. Second, a
stop, target or entry touch waits for the 60 s `trade_monitor` poll, so
detection runs 10–66 s behind the print. The partner chose two targets: post
each alert within about 15 s of its frame being analysed, and notice a touch
on an open or pending symbol within 10 s.

Once this ships, the scheduled scan can post early. With
`ALERT_EARLY_POST=on`, each pool worker hands its finished ticker to one
consumer thread. That thread runs today's per-item alert body for that
ticker: dedup, plan build, requote, reversal, the heat, cluster and kill
labels, persist, then `log_trade`. It writes each alert to the durable
`notify_queue` as a new `alert` kind, which the Discord loop sends right
away. A heat reserve (25 % of the cap by default) keeps part of the risk
budget for the scan's strongest plans, which today's best-first pass still
allocates at scan end. With `STREAM_MONITOR=on`, a separate thread holds
one Alpaca IEX trade websocket for every open position and pending entry. A
qualifying print at a level wakes the existing monitors out of cycle. The
print never fills or closes anything: `run_manager_tick` and
`close_if_live_price_hit` decide on their own fresh quotes, under the same
lock as the 60 s tick.

Some things stay the same. The manual `/scan`, recap, strategy-pass and
short-universe scans keep today's end-of-scan path. Embed content, chart,
plan fields and the stored plan are unchanged for every alert the end-of-scan
path would also have posted. Fill and close rules, session rules, quiet
hours and fill prices are unchanged, and the 60 s poll stays as the backstop
and the only path for futures and metals. Both switches default to `off`,
and `off` is today's behaviour byte for byte. On the early path only, the
heat, cluster and kill labels are evaluated before `log_trade`, as the
risk-manager panel asked; `off` keeps today's order (partner, 2026-12-03;
see `## Handoff` item 2).

Success is measured from v261 events over one weekday session per switch:
`alert.posted signal_to_post_s` p50 ≤ 15 s and p90 ≤ 30 s. Fewer than 5 %
of a session's alerts may be ones the end-of-scan shadow set would not have
posted, and heat at scan end must never exceed the cap. For the stream,
`exit.detected touch_to_detect_s` p90 ≤ 10 s on stream-covered symbols,
stream uptime ≥ 99 % in session, and the poll-first share is reported.

## Architecture

**Part A (scan side, `swingbot/core/scanning/`).** The alert loop in
`_sync_run_scan` is first split, behaviour-preserving, into two functions in
`scan_run.py`: `_merge_ticker` (the per-ticker body of the merge loop) and
`_build_alert` (the per-item body of the alert loop). Both stay in
`scan_run.py` so the many tests that monkeypatch `scan_run.build_embed`,
`scan_run.PlanStore`, `scan_run.notify_secondary` and the rest keep working.
`_build_alert` then gains, on the early path only, the label order before persist, the reserve hold,
cross-ticker suppression and an outbox sink. `early_post.EarlyPoster` owns the
consumer thread and the bounded queue. The worker callback that `map_tickers`
runs only analyses and calls `EarlyPoster.submit`. `_early_process` (in
`scan_run.py`) is the consumer's per-ticker body, and `_end_pass` runs
today's best-first pass over held and undecided items. The outbox is
two-phase. `alert_outbox.stub_alert` writes a row held back 120 s before
`log_trade`. `alert_outbox.fill_alert` stores the rendered embed and makes
the row due after the embed is built, and `alert_delivery.waker` kicks the
Discord drain. `early_shadow` writes the end-of-scan dry run that the rollout
compares against.

**Part B (stream side).** `swingbot/core/marketdata/stream_watch.py` holds
the pure parts (print filter, level test, symbol selection, bounded touch
queue) and `StreamWatcher`, which runs its own daemon thread and asyncio
loop. It never imports `planning` and never uses v262's `md_loop`.
`swingbot/core/planning/stream_levels.py` turns open trades and pending plans
into `WatchLevel` data. `swingbot/commands/scanning/stream_monitor.py` runs
the 1 s `stream_wake` loop on the Discord loop: it pushes levels to the
watcher, drains touches, debounces, and runs the woken pass under
`loops._MONITOR_LOCK`, the same lock `trade_monitor` holds. `monitor_quotes`
moves to the md_loop when `fetch_async.async_on()`.

```
pool worker ── analyse ──► EarlyPoster.submit ──► consumer thread ── _early_process
                                                    │  _merge_ticker → dedup → Requote([..]) → _build_alert
                                                    │     persist plan → stub_alert → log_trade → embed → fill_alert → wake
                                                    ▼
                         Discord loop: deliver_lifecycle_tick → _SENDERS["alert"] = send_alert_event
scan end: finish() → _end_pass(held + undecided, best-first, full cap) → early_shadow.append_shadow

Alpaca IEX ws ─► StreamWatcher thread (filter, compare) ─► TouchQueue ─► stream_wake (1 s, Discord loop)
                    ▲ set_levels(stream_levels.current_levels())          └► woken_pass under _MONITOR_LOCK
                                                                             run_manager_tick / monitor_quotes + _check_open_ticker
```

## Global Constraints

- `ALERT_EARLY_POST` choices `off|on`, default `off`. Read once per scan, right after `_reload_config_before_scan()`, and only on the scheduled path (`early_post_wake` given). A SIGHUP never changes it mid-scan.
- `HEAT_EARLY_RESERVE_PCT` default `25` (% of the heat cap), range 0–90. Early posting may fill heat only up to `cap × (1 − reserve/100)`. A plan that would dip into the reserve is **held**: not persisted, not logged, not posted.
- `STREAM_MONITOR` choices `off|on`, default `off`. The watcher connects only when `STREAM_MONITOR == "on"` **and** `config.PROCESS_ROLE == "bot"` (V261-1; `SWINGBOT_CONTAINER` set explicitly). Tests never open a socket.
- Early posting is scheduled-scan only. Manual `/scan`, recap, the admin-UI scan, strategy-pass alerts and `short_run` never early-post.
- One consumer thread does every heat check and every store write of an early scan. Pool threads only analyse and enqueue.
- Order per early item: requote → reversal settlement → heat (reserve cap) → cluster → kill label → persist plan → outbox stub → `log_trade` → chart and embed → outbox fill → wake.
- **A posted alert is never withdrawn.** A later cluster sibling that conflicts with a plan posted this scan is suppressed (not persisted, not logged, not posted) and emits `alert.suppressed(ticker, by_ticker, score, by_score)`.
- `StoreWriteHalt` on the consumer is never swallowed. It stops the drain and is raised by `_sync_run_scan` after `map_tickers` returns.
- Running `data_fail_frac` = failed tickers so far / `len(tickers)` (the scan's full denominator), so it engages the switch exactly when the end-of-scan check would and never earlier.
- Early posts per scan stop at `MAX_ALERTS_PER_SCAN`. Further items go to the end pass, which sends at most `MAX_ALERTS_PER_SCAN − early_count` and digests the rest.
- Outbox stub hold `ALERT_STUB_HOLD_S = 120`. A stub never filled is sent after the hold with `build_strategy_alert_embed(plan)` as the embed.
- Stream: Alpaca IEX `wss://stream.data.alpaca.markets/v2/iex`, trades only. At most 30 symbols: open positions first, then pending entries nearest their entry. Round lot 100. Ineligible conditions are ignored. Bounded touch queue of 256 (a drop is counted, never blocking). Backoff 1, 2, 4, 8, 16, 30 s. Resync every 60 s. Connected only while `session.is_tape_open()` (04:00–20:00 ET on trading days).
- A touch is a wake-up, never a fill. Plan-linked trades and pending entries go only through `run_manager_tick`. Non-plan trades go through `_check_open_ticker` with the `monitor_quotes` fresh price for that symbol, never the print.
- Woken passes and the 60 s tick share `loops._MONITOR_LOCK`. Woken passes are debounced to one per symbol per 2 s.
- Quiet hours: a woken plan check obeys them exactly like the poll (`PlanManager.poll` returns `[]`). Partner, 2026-12-03.
- `exit.detected` gains `source` ∈ `("poll", "stream")`. Stream exits carry `touch_to_detect_s` = decision time − print time. Poll exits carry `null`.
- `md_loop` is never used by the stream. `monitor_quotes` uses it only when `fetch_async.async_on()`. Spot metals keep the spawned worker.
- No task edits `VERSION.json`; `/close-out` does. No task runs the full suite. Every touched function ends at cyclomatic complexity < 15, and the legacy `_sync_run_scan` (F, 94) only shrinks. `--update` the baseline only downward.
- DB-backed tests (`notify_queue`, `TradeLog`, `PlanStore`) run `/replicate-prod-db` first in the shared `swing-db` container.

## Review Focus

1. A Discord outage during an early scan: rows stay in `notify_queue` and are delivered once when Discord returns, never twice. (V263-4 test `test_a_claimed_unacked_row_is_resent_once`.)
2. Two tickers finishing in the same instant near the reserve: only one passes. (V263-10 serialises; V263-14 `test_two_tickers_together_never_both_pass_the_reserve`.)
3. A process restart between the outbox stub and the fill: after 120 s the plan's fallback embed posts once, and the trade, if logged, is not duplicated. (V263-4 `test_an_unfilled_stub_posts_the_plan_fallback_after_the_hold`.)
4. The stream connected after 17:00 ET with quiet hours on: a touch wakes the pass, `run_manager_tick` returns `[]` and nothing closes. That is a known limit. (V263-19 `test_quiet_hours_woken_pass_closes_nothing`; V263-23 records it.)
5. A dev instance with `STREAM_MONITOR=on` copied from production `.env`: no socket opens because `PROCESS_ROLE` is `local`. (V263-16b `test_no_connection_without_bot_role`.)

## Contracts

Final names and shapes. A part writer that finds one wrong returns
`BLOCKED:` rather than changing it.

**V263-1 (config)**
- `Field("ALERT_EARLY_POST", "ALERT_EARLY_POST", "Scanning & Session", "Post alerts as each ticker finishes", type="select", default="off", options=["off","on"], help=...)` → `config.ALERT_EARLY_POST: str`; `_MODE_VALUES["ALERT_EARLY_POST"] = ("off", "on")`.
- `Field("HEAT_EARLY_RESERVE_PCT", ..., "Account Defaults", "Heat reserve for the end-of-scan pass (%)", type="float", default="25", min=0, max=90, step=5)` → `config.HEAT_EARLY_RESERVE_PCT: float`.
- `Field("STREAM_MONITOR", ..., "Data Sources", "Stream open and pending symbols (Alpaca IEX)", type="select", default="off", options=["off","on"])` → `config.STREAM_MONITOR: str`; `_MODE_VALUES["STREAM_MONITOR"] = ("off", "on")`.
- All three are hot-reloadable and listed in `.env.example`.

**V263-2 (events; edits V261-2 / V261-11 / V261-12 code)**
- `event_catalogue.CATALOGUE`: `alert.posted` → `{ticker, horizon, direction, signal_to_post_s, scan_start_to_post_s}`; `exit.detected` → `{ticker, kind, touch_to_detect_s, source}`; new `alert.suppressed` → `{ticker, by_ticker, score, by_score}`; new `stream.down` → `{reason, symbols}`; new `stream.up` → `{down_s, symbols}`. `event_catalogue.EXIT_SOURCES = ("poll", "stream")`.
- `scan_events.note_analysed(plan_id: str, at: float) -> None` and `scan_events.analysed_at(plan_id: str) -> float | None`. These take wall-clock `time.time()`, are thread-safe, and keep at most 500 entries (oldest evicted).
- `alerts._emit_alert_posted(plan, *, analysed_at: float | None = None) -> None`. `signal_to_post_s` = `time.time() − (analysed_at or scan_events.analysed_at(plan_id))`, rounded to 3 dp, or `None` when neither is known. `scan_start_to_post_s` = `scan_events.seconds_since_scan_start()` (the old interim value).
- `loops._emit_exits(ticker: str, trades: list, kind: str | None = None, *, source: str = "poll", touch_to_detect_s: float | None = None) -> None`.

**V263-3 (outbox kind, core)**
- `lifecycle_events.KINDS` gains `"alert"`. `_STATUS_VALIDATORS["alert"] = _validate_alert_payload`, which requires `plan_id`, `ticker` (non-empty str), `occurred_at` (aware ISO), `analysed_at` (float or None), `embed` and `simple_embed` (dict or None), and `chart_path` (str or None).
- `swingbot/core/scanning/alert_outbox.py`: `ALERT_KIND = "alert"`, `ALERT_STUB_HOLD_S = 120`. `stub_alert(plan, *, analysed_at: float | None, channel_id, repo=None, now: datetime | None = None) -> str` returns the event_id. The row's transition_id is `plan.plan_id`, `next_attempt_at = now + 120 s`, and `embed`/`simple_embed`/`chart_path` are `None`. `fill_alert(event_id: str, alert: tuple, *, repo=None, now=None) -> bool` takes `alert` = `(embed, chart_path, plan, simple_embed)`, stores `embed.to_dict()`, `simple_embed.to_dict()` or None and `chart_path`, and sets `next_attempt_at = now`. It returns False when the row was already claimed or delivered.
- `NotifyQueueRepository.fill_payload(event_id: str, updates: dict, *, now, conn=None) -> bool`. It merges `updates` into the payload of an undelivered, unleased row and sets `next_attempt_at = now`. No schema change: `kind` lives in the `doc` JSON and has no constraint.

**V263-4 (delivery, Discord side)**
- `swingbot/commands/scanning/alert_delivery.py`: `async def send_alert_event(bot, event: dict) -> str` returns the Discord message id, or `"held"` when the symbol cooldown held it. Then `def waker(bot, loop: asyncio.AbstractEventLoop) -> Callable[[], None]`. The returned callable is thread-safe and coalescing: at most one `deliver_lifecycle_tick(bot)` runs and at most one more is queued.
- `lifecycle_delivery._SENDERS: dict[str, Callable] = {"alert": send_alert_event}`. `_deliver_one` sends through `_SENDERS.get(event["kind"], send_lifecycle_notification)`.
- `alerts._post_alert(send_to, embed, chart_path, plan, mirrored, view_cls, *, record_post=False, analysed_at: float | None = None)` returns the sent `discord.Message`.
- `alerts._deliver_alert(destination, alert: tuple, *, simple_channel, firehose_channel, firehose_id: str, route_by_confidence: bool, apply_cooldown: bool, analysed_at: float | None = None) -> discord.Message | None` is the per-alert body of `_send_alerts` (mirror, destination, post) and is shared by both paths.
- `alerts._send_alerts(..., *, apply_cooldown=False, cap_used: int = 0)` and `send_then_short(..., cap_used: int = 0)`, where cap = `max(0, MAX_ALERTS_PER_SCAN − cap_used)`. `cap_used` applies to the base alerts only.

**V263-5 (merge extraction, `scan_run.py`)**
- `@dataclass class _MergeTally` holds every counter and list the merge loop keeps today, with the same initial values and key sets: `checked`, `no_entry_point`, `scenarios_found`, `fully_qualifying`, `mtf_misaligned`, `data_quality_failed`, `failed_counts`, `conf_level_counts`, `filtered_by_confirmation`, `filtered_by_rr`, `rs_blocked`, `newly_closed`, `near_close_warnings`.
- `@dataclass(frozen=True) class _MergeCtx`: `require_confirmation`, `fresh_data`, `spy_df`, `breadth`, `regimes`, `regime`, `shock_state`, `regime_day`, `sector_of_ticker`, `etf_symbol_of_sector`, `sector_etf_frames`, `funnel`.
- `_merge_ticker(per_ticker: dict | None, ctx: _MergeCtx, tally: _MergeTally) -> list` returns the ticker's kept ScanItems and stamps `item.analysed_at = per_ticker.get("analysed_at")` on each. `_scan_ticker` adds `"analysed_at": time.time()` to its result dict.

**V263-6 / V263-7 (alert body, `scan_run.py`)**
- `@dataclass class _AlertPass`: `trade_log`, `fresh_data`, `spy_df`, `regimes`, `regime`, `require_confirmation`, `shock_state`, `regime_day`, `account_cfg: dict`, `progress`, `funnel`, `alerts: list`, `skipped_already_open: int = 0`, `reversed_count: int = 0`. V263-7 adds `reserve_cap_pct: float | None = None`, `posted: dict[str, float]` (ticker → score of plans posted this scan, used only on early scans), `suppressed: list[dict]`, `sink: "early_post.EarlySink | None" = None`.
- `_build_alert(item, ap: _AlertPass, requote) -> str` returns an outcome from `ALERT_OUTCOMES = ("alerted", "skipped", "held", "suppressed")`. V263-6 returns only `alerted`/`skipped`. It calls `scan_events.note_analysed(plan_id, item.analysed_at)` when both are set (V263-7).

**V263-8 (kill switch split, `scan_run.py`)**
- `_kill_inputs(spy_df) -> tuple[float, float]` returns `(dd_pct, spy_move_pct)`, computed exactly as today.
- `class _KillWatch: __init__(self, dd_pct, spy_move_pct, total_tickers: int)`; `check(failed_so_far: int) -> str | None` (engages through `throttle.set_kill` the first time a reason appears and logs today's warning); `engaged: bool`.

**V263-9 (requote)**
- `requote.sum_stats(stats: Iterable[dict]) -> dict`: a key-wise sum of numeric values over the union of keys. `scan_run._rebuild_stats(requotes: Requote | list[Requote]) -> dict`.

**V263-10 (`swingbot/core/scanning/early_post.py`)**
- `class EarlyPoster: __init__(self, process: Callable[[dict | None, float], None], *, maxsize: int = 256)`; `start() -> None`, which starts thread `early-post` inside `contextvars.copy_context()`; `submit(per_ticker: dict | None, analysed_at: float) -> None`, a blocking put that drops once halted; `finish() -> None`, which sends a sentinel, joins, and re-raises the captured `StoreWriteHalt`. Attributes: `halted: StoreWriteHalt | None`, `fallback: list[dict]` (per-ticker results whose `process` raised before merge), `processed: int`.
- `class EarlySink: __init__(self, channel_id, wake: Callable[[], None] | None)`; `stub(plan, analysed_at: float | None) -> str`, which maps a storage error through `write_failure.halts_issuance` to `StoreWriteHalt`; `fill(event_id: str, alert: tuple) -> None` (then wakes); `posted: list[tuple]` (alert tuples, for the summary).

**V263-11 (scan wiring)**
- `_sync_run_scan(..., step_shock=False, early_post_wake: Callable[[], None] | None = None)`. `run_scan(..., step_shock=False, early_post_wake=None)` and `_run_scan_in_context(..., step_shock=False, early_post_wake=None)` forward it.
- `ScanProgress.early_alerts: list` (the alert tuples posted early this scan), `ScanProgress.posted_before_kill: list[str]` (tickers posted before a mid-scan kill engagement), `ScanProgress.held: int`.
- `_early_process(per_ticker, analysed_at, ectx: "_EarlyCtx") -> None` and `_end_pass(items: list, ap: _AlertPass, fresh_data, ...) -> None`. These are internal, and V263-13/14 tests drive them only through `_sync_run_scan`.

**V263-12 (Discord loop plumbing, `loops.py`)**
- `_run_scan_posting_partial(channel, *, early_post: bool = False, **scan_kwargs) -> list`. When `early_post` is True it passes `early_post_wake=alert_delivery.waker(bot, asyncio.get_running_loop())`.
- `_scan_and_send(channel, progress) -> tuple[list, list]` returns `(alerts for the summary, held plans)`. It is extracted from `_session_scan_tick`, which keeps complexity ≤ 15.
- `_post_kill_listing(tickers: list[str]) -> None` posts one ops notice.

**V263-13 (`swingbot/core/scanning/early_shadow.py`, `scripts/reports/early_post_report.py`)**
- `SHADOW_PATH = os.path.join(config.LOG_DIR, "early_post_shadow.jsonl")`.
- `dry_run_selection(items: list, *, open_tickers_at_start: set[str], open_trades_at_start: list, balance: float, risk_pct: float, cap_pct: float, max_alerts: int) -> list[dict]` returns rows `{ticker, horizon, direction, score, heat_blocked}`. It works on shallow copies and makes no store, network or Discord call.
- `append_shadow(row: dict, path: str | None = None) -> None`, where `row` = `{ts, posted_early, held, end_pass, suppressed, shadow, heat_end_pct, cap_pct}`. Each list holds `{ticker, horizon, direction, score}`.
- Report: `compare(rows: list[dict]) -> dict` with keys `scans`, `alerts`, `early_not_in_shadow`, `early_not_in_shadow_pct`, `shadow_not_posted`, `max_heat_end_pct`, `cap_pct`, `heat_over_cap_scans`; `main(argv: list[str] | None = None) -> int`.

**V263-15 / V263-16 (`swingbot/core/marketdata/stream_watch.py`)**
- `STREAM_URL = "wss://stream.data.alpaca.markets/v2/iex"`, `SYMBOL_CAP = 30`, `ROUND_LOT = 100`, `QUEUE_MAX = 256`, `INELIGIBLE_CONDITIONS: frozenset[str]` (at least `{"B","C","H","I","M","N","P","Q","R","U","V","W","Z","4","7","9"}`; `"@"`, `"F"`, `"T"` stay eligible), `BACKOFF_S = (1, 2, 4, 8, 16, 30)`, `RESYNC_S = 60.0`.
- `@dataclass(frozen=True) WatchLevel(symbol: str, price: float, side: str, priority: int, distance_pct: float)`, where `side` ∈ `("at_or_above", "at_or_below")` and `priority` is 0 for an open position and 1 for a pending entry.
- `@dataclass(frozen=True) Touch(symbol: str, price: float, print_ts: float)`, with `print_ts` in epoch seconds.
- `qualifies(msg: dict) -> bool`; `touched(levels: Iterable[WatchLevel], price: float) -> bool`; `select_symbols(levels: Iterable[WatchLevel], cap: int = SYMBOL_CAP) -> list[str]`; `parse_print_ts(raw: str) -> float`.
- `class TouchQueue: __init__(self, maxsize: int = QUEUE_MAX)`; `put(t: Touch) -> bool`; `drain() -> list[Touch]`; `dropped: int`.
- V263-16: `class StreamWatcher: __init__(self, *, connect=None, sleep=None, clock=time.monotonic, now_fn=None, enabled=None, in_window=None, credentials=None)`; `set_levels(levels: list[WatchLevel]) -> None`; `touches: TouchQueue`; `start() -> None` (daemon thread `stream-watch` with its own loop, idempotent); `stop(timeout: float = 5.0) -> None`; `async serve(*, max_cycles: int | None = None) -> None`; `status() -> dict` with keys `connected`, `down_since`, `symbols`, `dropped`, `reconnects`. `connect(url) -> Awaitable[Conn]`, where `Conn` has `async send(str)`, `async recv() -> str`, `async close()`. Module accessor `get_watcher() -> StreamWatcher`.

**V263-17 (`swingbot/core/planning/stream_levels.py`)**
- `streamable(ticker: str) -> bool` is False for futures and spot metals.
- `build_levels(open_trades: list[dict], plans: list, prices: dict | None = None) -> list[WatchLevel]`; `current_levels(prices: dict | None = None) -> list[WatchLevel]`; `mark_dirty() -> None`; `take_dirty() -> bool`.

**V263-18 (monitor lock and publisher, `loops.py`)**
- `_MONITOR_LOCK: asyncio.Lock`. `trade_monitor` runs `_monitor_tick` under it.
- `async def _publish_monitor_results(closed: list, plan_events: list, *, source: str, touches: dict | None = None, decided_at: float | None = None) -> None` (a coroutine: it posts to Discord; `_emit_plan_exits` stays sync and runs in `asyncio.to_thread`): plan events, exit failures, close notices and presence, plus `_emit_plan_exits` and `stream_levels.mark_dirty()` when anything changed.
- `plan_exit_kind(reason: str | None) -> str | None` maps to `EXIT_KINDS`. `_emit_plan_exits(plan_events: list, *, source: str, touches: dict | None = None, decided_at: float | None = None) -> None`.

**V263-19 (`swingbot/commands/scanning/stream_monitor.py`)**
- `DEBOUNCE_S = 2.0`, `DOWN_NOTICE_S = 300.0`. `@tasks.loop(seconds=1) stream_wake`; `debounce(touches: list, last: dict[str, float], now: float) -> list`; `async woken_pass(touches: list) -> None`.
- `loops._check_open_ticker(ticker, live, *, source: str = "poll", touch_to_detect_s: float | None = None)`. `loops._always_on_loops()` gains `stream_monitor.stream_wake`.

**V263-20 (monitor quotes on md_loop)**
- `data.get_quote_batch(tickers, *, asker, max_age_s=None, fresh_only=False, ask=None, yf_fetch=None)`.
- `plan_manager._monitor_quotes_async(tickers: list) -> dict[str, QuoteDetail]`. `monitor_quotes` calls it when `fetch_async.async_on()`.

## Parallelisation

- **Spine A (scan restructure, all in `scan_run.py`):** V263-5 → V263-6 → V263-7 → V263-8 → V263-11 → V263-13 → V263-14. Same file, each on the previous task's shape.
- **Outbox chain:** V263-3 → V263-4 → V263-12 (V263-4 and V263-12 both edit `alerts.py`/`loops.py` users). V263-10 needs V263-3 (`stub_alert`/`fill_alert`).
- **Events:** V263-2 first among the emit users: V263-4 (`_emit_alert_posted(analysed_at=)`), V263-7 (`alert.suppressed`), V263-16 (`stream.*`) and V263-18 (`source`).
- **Independent starters:** V263-1 (config), V263-9 (`requote.py`), V263-15 (new file) and V263-20 (`data.py`, `plan_manager.py`) can run beside the spine from the start.
- **Spine B:** V263-15 → V263-16 → V263-17 → V263-18 → V263-19. V263-18 and V263-19 both edit `loops.py`, as do V263-2 and V263-12, so the `loops.py` order is V263-2 → V263-12 → V263-18 → V263-19.
- **Sequential edges by file:** `config.py`: V263-1 only. `requirements.txt`: V263-16 only. `scripts/dev/complexity_baseline.json`: V263-5, V263-6, V263-11 and V263-12, in id order.
- **Tail:** V263-21 needs V263-14, V263-19 and V263-20. V263-22 needs the release (V263-21 merged and deployed with both switches `off`). V263-23 follows V263-22 (rollout steps 2 then 3). V263-24 needs V263-22's verdict plus one release.
- **Cross-plan.** `plan_lint.py` accepts only same-plan ids under `needs:`, so these edges live here and in each task's text. An implementer starting a task before its sibling task is merged stops.
  - V263-1 needs V261-1 (`config.PROCESS_ROLE`, compose `SWINGBOT_CONTAINER`).
  - V263-2 needs V261-2 (catalogue, `events.emit`), V261-11 (`scan_events`) and V261-12 (`_emit_alert_posted`, `_emit_exits`).
  - V263-5, V263-6, V263-8 and V263-11 need V261-11 (the scan-start marks in `_sync_run_scan`), V262-10 and V262-13 (their `_sync_run_scan` edits) and V262-22 (the `attach` callers in `_sync_run_scan`).
  - V263-9 needs V262-16 (`Requote.stats()` keys, stale refetch).
  - V263-12 needs V260-13 (the `_session_scan_tick` off-loop reads and its baseline edit).
  - V263-16 needs V261-1 (`PROCESS_ROLE`).
  - V263-18 needs V261-12 (`_emit_exits` in `_check_open_ticker`).
  - V263-20 needs V262-6 (`md_loop`), V262-9 (`fetch_async.ask_quotes`, `async_on`) and V262-9b (`bounded_yf_quotes`).
- **Parallel groups once their edges hold:** {V263-15, V263-16, V263-17} beside Spine A; {V263-13} beside {V263-12}.

## Task ledger

| ID | Title | Part | Model | Files (C = create, M = modify) | Creates for later tasks |
|---|---|---|---|---|---|
| V263-1 | Config keys `ALERT_EARLY_POST`, `HEAT_EARLY_RESERVE_PCT`, `STREAM_MONITOR` | 1 | haiku | M `swingbot/config.py`, M `.env.example`, C `tests/test_config_v263_keys.py` | `config.ALERT_EARLY_POST`, `config.HEAT_EARLY_RESERVE_PCT`, `config.STREAM_MONITOR` |
| V263-2 | Catalogue rows and fields; analysed-at clock; `source` on exits | 1 | sonnet | M `swingbot/core/infra/event_catalogue.py` (V261-2), M `swingbot/core/scanning/scan_events.py` (V261-11), M `swingbot/commands/scanning/alerts.py`, M `swingbot/commands/scanning/loops.py`, M `tests/commands/test_latency_events.py` (V261-12), M `tests/infra/test_event_catalogue.py` (V261-2), C `tests/commands/test_latency_events_v263.py` | catalogue rows, `EXIT_SOURCES`, `note_analysed`, `analysed_at`, `_emit_alert_posted(plan, *, analysed_at=None)`, `_emit_exits(..., *, source, touch_to_detect_s)` |
| V263-3 | Outbox `alert` kind: validator, repository `fill_payload` | 1 | sonnet | M `swingbot/core/infra/lifecycle_events.py`, M `swingbot/core/db/repositories/notify_queue.py`, C `tests/scanning/test_alert_outbox.py`, C `tests/db/test_notify_queue_alert_kind.py` | `ALERT_KIND`, `ALERT_STUB_HOLD_S`, `stub_alert`, `fill_alert`, `NotifyQueueRepository.fill_payload` |
| V263-3b | `alert_outbox`: held stub, fill, `PushEmbed` round trip | 1 | sonnet | C `swingbot/core/scanning/alert_outbox.py`, M `tests/scanning/test_alert_outbox.py`, M `tests/db/test_notify_queue_alert_kind.py` | `stub_alert`, `fill_alert`, `ALERT_STUB_HOLD_S`, `embed_to_doc`, `embed_from_doc` |
| V263-4 | `_deliver_alert`; `_post_alert` returns the message; per-scan cap credit | 1 | sonnet | M `swingbot/commands/scanning/alerts.py`, C `tests/commands/test_alert_delivery.py` | `send_alert_event`, `waker`, `_SENDERS`, `_deliver_alert`, `_post_alert -> Message`, `cap_used` |
| V263-4b | Send `alert` rows from the lifecycle drain; coalescing waker | 1b | sonnet | C `swingbot/commands/scanning/alert_delivery.py`, M `swingbot/commands/scanning/lifecycle_delivery.py`, M `tests/commands/test_alert_delivery.py`, M `tests/commands/test_lifecycle_delivery.py` | `send_alert_event`, `waker`, `_SENDERS` |
| V263-5 | Extract `_merge_ticker` from the merge loop (behaviour-preserving); stamp `analysed_at` | 2 | opus | M `swingbot/core/scanning/scan_run.py`, M `scripts/dev/complexity_baseline.json`, M `tests/scanning/test_shock_step_gate.py`, M `tests/scanning/test_shock_state_stamp.py`, M `tests/regime/test_regime_wiring.py`, C `tests/scanning/test_scan_merge.py` | `_MergeTally`, `_MergeCtx`, `_merge_ticker`, result key `analysed_at` |
| V263-6 | Extract `_build_alert` from the alert loop (behaviour-preserving); re-point source pins | 2 | opus | M `swingbot/core/scanning/scan_run.py`, M `tests/scanning/test_reversal_placeholder.py`, M `tests/scanning/test_lane_overlap.py`, M `tests/charts/test_trade_chart_stored_fit.py`, M `tests/edge/test_risk_of_loss.py`, M `tests/tracking/test_log_trade_confidence_points.py`, M `scripts/dev/complexity_baseline.json`, C `tests/scanning/test_build_alert.py` | `_AlertPass`, `_build_alert`, `ALERT_OUTCOMES` |
| V263-6b | Pin `_build_alert`'s manual-check, unmet, reversal and progress branches | 2 | sonnet | M `tests/scanning/test_build_alert.py` | - |
| V263-7 | Labels before persist; reserve hold; suppression; outbox sink hook | 2 | opus | M `swingbot/core/scanning/scan_run.py`, M `tests/edge/test_risk_of_loss.py`, C `tests/scanning/test_build_alert_checks.py` | `_AlertPass.reserve_cap_pct/posted/suppressed/sink`; outcomes `held`, `suppressed` |
| V263-8 | Kill switch split: pre-analysis inputs and running watch | 3 | sonnet | M `swingbot/core/scanning/scan_run.py`, C `tests/scanning/test_kill_split.py` | `_kill_inputs`, `_KillWatch` |
| V263-9 | Per-ticker `Requote` and summed rebuild stats | 3 | sonnet | M `swingbot/core/scanning/requote.py`, M `swingbot/core/scanning/scan_run.py` (`_rebuild_stats` only), C `tests/scanning/test_requote_per_ticker.py` | `sum_stats`, `_rebuild_stats(list)` |
| V263-10 | `EarlyPoster` consumer thread and `EarlySink` | 3 | opus | C `swingbot/core/scanning/early_post.py`, C `tests/scanning/test_early_post.py` | `EarlyPoster`, `EarlySink` |
| V263-11 | Wire the early path into `_sync_run_scan`: consumer, end pass, progress fields | 4 | opus | M `swingbot/core/scanning/scan_run.py`, M `scripts/dev/complexity_baseline.json`, C `tests/scanning/test_early_post_scan.py` | `early_post_wake` kwarg, `_early_process`, `_end_pass`, `ScanProgress.early_alerts/posted_before_kill/held` |
| V263-11b | Early-path skip, kill-listing (`posted_before_kill`) and `early_post` telemetry | 4 | opus | M `swingbot/core/scanning/scan_run.py`, M `tests/scanning/test_early_post_scan.py` | `_early_skip(item, ap) -> bool`, `ScanProgress.posted_before_kill`, telemetry `early_post: {posted, held, end_pass, fallback}` |
| V263-12 | Scheduled-only kwarg, waker, `_scan_and_send`, kill listing, summary counts | 4 | opus | M `swingbot/core/scanning/scan_run.py` (`run_scan`, `_run_scan_in_context`), M `swingbot/commands/scanning/loops.py`, M `tests/commands/test_loops_cooldown.py`, M `tests/commands/test_book_status_latch.py`, M `scripts/dev/complexity_baseline.json`, C `tests/commands/test_early_post_loops.py` | `_run_scan_posting_partial(early_post=)`, `_scan_and_send`, `_post_kill_listing` |
| V263-13 | Shadow dry run, `early_post_shadow.jsonl`, comparison report | 5 | sonnet | C `swingbot/core/scanning/early_shadow.py`, M `swingbot/core/scanning/scan_run.py`, C `scripts/reports/early_post_report.py`, C `tests/scanning/test_early_shadow.py`, C `tests/scanning/test_early_post_report.py`, M `tests/scanning/test_early_post_scan.py` | `SHADOW_PATH`, `dry_run_selection`, `append_shadow`, `compare` |
| V263-14 | Part A scenario tests: parity, binding cap, suppression, kill, halt, other callers | 5 | opus | C `tests/scanning/test_early_post_scenarios.py` | — |
| V263-15 | `stream_watch` pure parts: filter, levels, selection, touch queue | 6 | sonnet | C `swingbot/core/marketdata/stream_watch.py`, C `tests/marketdata/test_stream_watch.py` | `WatchLevel`, `Touch`, `qualifies`, `touched`, `select_symbols`, `parse_print_ts`, `TouchQueue`, constants |
| V263-16 | `StreamWatcher`: own thread and loop, auth/subscribe, backoff, session window, resync, events | 6 | opus | M `swingbot/core/marketdata/stream_watch.py`, M `requirements.txt` (pin `websockets==16.0`), C `tests/marketdata/test_stream_watcher_conn.py` | `StreamWatcher`, `get_watcher`, `BACKOFF_S`, `RESYNC_S` |
| V263-16b | `StreamWatcher.start`/`stop`/`_run`, `get_watcher`; role, credentials and import-guard tests | 6 | opus | M `swingbot/core/marketdata/stream_watch.py`, M `tests/marketdata/test_stream_watcher_conn.py` | `StreamWatcher.start`, `StreamWatcher.stop`, `get_watcher` |
| V263-17 | `stream_levels`: levels from open trades and pending plans; dirty flag | 6 | sonnet | C `swingbot/core/planning/stream_levels.py`, C `tests/planning/test_stream_levels.py`, M `swingbot/core/scanning/scan_run.py` (`_persist_plan_v2`: one `mark_dirty()` after a successful add) | `streamable`, `build_levels`, `current_levels`, `mark_dirty`, `take_dirty` |
| V263-18 | Monitor lock, `_publish_monitor_results`, plan-exit events with `source=poll` | 7 | sonnet | M `swingbot/commands/scanning/loops.py`, M `tests/planning/test_plan_manager_exit_retry.py`, C `tests/commands/test_monitor_publish.py` | `_MONITOR_LOCK`, `_publish_monitor_results`, `plan_exit_kind`, `_emit_plan_exits` |
| V263-19 | `stream_wake` loop and the woken pass | 7 | opus | C `swingbot/commands/scanning/stream_monitor.py`, M `swingbot/commands/scanning/loops.py`, C `tests/commands/test_stream_monitor.py` | `stream_wake`, `woken_pass`, `debounce`, `_check_open_ticker(source=, touch_to_detect_s=)` |
| V263-19b | Stream-woken monitor pass: `stream_wake`, levels read, registration in `_always_on_loops` | 7 | opus | M `swingbot/commands/scanning/stream_monitor.py`, M `swingbot/commands/scanning/loops.py`, M `tests/commands/test_stream_monitor.py` | `stream_wake`, `stream_monitor._read_levels` |
| V263-20 | Monitor quotes on the md_loop under `MARKETDATA_ASYNC=on` | 7 | opus | M `swingbot/core/marketdata/data.py`, M `swingbot/core/planning/plan_manager.py`, C `tests/planning/test_monitor_quotes_async.py` | `get_quote_batch(ask=, yf_fetch=)`, `_monitor_quotes_async` |
| V263-21 | Docs, traps, deploy notes, skill alignment, Codex mirror | 8 | haiku | M `docs/claude/architecture.md`, M `docs/claude/known-traps.md`, M `AGENTS.md`, M `docs/deploy/DEPLOY_HETZNER.md`, M `docs/deploy/LIFECYCLE_NOTIFICATIONS.md`, M `.claude/skills/alert-surface/SKILL.md` (+ `sync_codex.py`) | — |
| V263-22 | Rollout step 2: `ALERT_EARLY_POST=on` session, report, verdict | 8 | opus | M spec `## Results`, M this index `## Handoff`, M `docs/deploy/DEPLOY_HETZNER.md` (flag row) | — |
| V263-23 | Rollout step 3: `STREAM_MONITOR=on` session, report, quiet-hours limit | 8 | opus | M spec `## Results`, M this index `## Handoff`, M `docs/deploy/DEPLOY_HETZNER.md` (flag row) | — |
| V263-24 | Remove the shadow dry run and its file (one release after the verdict) | 8 | sonnet | M `swingbot/core/scanning/scan_run.py`, D `swingbot/core/scanning/early_shadow.py`, D `tests/scanning/test_early_shadow.py`, D `scripts/reports/early_post_report.py`, D `tests/scanning/test_early_post_report.py`, M `tests/scanning/test_early_post_scan.py`, M `docs/deploy/DEPLOY_HETZNER.md` | — |

## Context refs

```text
V263-1 | part: 1 | code: swingbot/config.py, swingbot/config.py::Field, .env.example, tests/infra/test_env_example_sync.py, tests/test_config_v171_keys.py, +tests/test_config_v263_keys.py | spec: Part A: post each alert as soon as it is built; Part B: streaming monitor for open positions and pending entries | needs: -
V263-2 | part: 1 | code: swingbot/commands/scanning/alerts.py::_post_alert, swingbot/commands/scanning/loops.py::_check_open_ticker, +tests/commands/test_latency_events_v263.py | spec: Goals and measurement; Part A: post each alert as soon as it is built; Part B: streaming monitor for open positions and pending entries | needs: -
V263-3 | part: 1 | code: swingbot/core/infra/lifecycle_events.py::KINDS, swingbot/core/infra/lifecycle_events.py::_validate_payload, swingbot/core/infra/lifecycle_events.py::validate_event, swingbot/core/infra/lifecycle_events.py::make_event, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository, swingbot/core/db/repositories/notify_queue.py::+NotifyQueueRepository.fill_payload, swingbot/core/db/write_failure.py, tests/commands/test_lifecycle_delivery.py, +swingbot/core/scanning/alert_outbox.py, +tests/scanning/test_alert_outbox.py, +tests/db/test_notify_queue_alert_kind.py | spec: Part A: post each alert as soon as it is built; Error handling; Rollout | needs: -
V263-3b | part: 1 | code: swingbot/core/infra/lifecycle_events.py::make_event, swingbot/core/db/repositories/notify_queue.py::NotifyQueueRepository, +swingbot/core/scanning/alert_outbox.py, tests/scanning/test_alert_outbox.py, tests/db/test_notify_queue_alert_kind.py | spec: Part A: post each alert as soon as it is built; Error handling | needs: V263-3
V263-4 | part: 1 | code: swingbot/commands/scanning/alerts.py::_send_alerts, swingbot/commands/scanning/alerts.py::_post_alert, swingbot/commands/scanning/alerts.py::send_then_short, swingbot/commands/scanning/alerts.py::_mirror, swingbot/commands/scanning/alerts.py::_destination, swingbot/commands/scanning/alerts.py::_hold_by_cooldown, swingbot/commands/scanning/alerts.py::+_deliver_alert, swingbot/commands/scanning/lifecycle_delivery.py::_deliver_one, swingbot/commands/scanning/lifecycle_delivery.py::deliver_lifecycle_tick, swingbot/core/scanning/lifecycle_notifications.py::send_lifecycle_notification, swingbot/core/scanning/alert_embeds.py::build_strategy_alert_embed, swingbot/core/planning/plan_store.py::PlanStore.get, tests/commands/test_lifecycle_delivery.py, tests/commands/test_send_alerts_v110.py, +swingbot/commands/scanning/alert_delivery.py, +tests/commands/test_alert_delivery.py | spec: Part A: post each alert as soon as it is built; Error handling; Testing | needs: V263-2, V263-3
V263-4b | part: 1b | code: swingbot/commands/scanning/lifecycle_delivery.py::_deliver_one, swingbot/commands/scanning/lifecycle_delivery.py::deliver_lifecycle_tick, swingbot/core/planning/plan_store.py::PlanStore.get, tests/commands/test_lifecycle_delivery.py, tests/commands/test_alert_delivery.py, +swingbot/commands/scanning/alert_delivery.py | spec: Part A: post each alert as soon as it is built; Error handling; Testing | needs: V263-4, V263-3b
V263-5 | part: 2 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::_scan_ticker, swingbot/core/scanning/scan_run.py::_attach_item_plan, swingbot/core/scanning/scan_run.py::_skip_rejected_plan, swingbot/core/scanning/scan_run.py::+_merge_ticker, swingbot/core/scanning/scan_run.py::+_MergeTally, swingbot/core/scanning/scan_run.py::+_MergeCtx, scripts/dev/complexity_baseline.json, tests/scanning/test_scan_rebuild_wiring.py, tests/scanning/test_shock_step_gate.py, tests/scanning/test_shock_state_stamp.py, tests/regime/test_regime_wiring.py, +tests/scanning/test_scan_merge.py | spec: Part A: post each alert as soon as it is built | needs: -
V263-6 | part: 2 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::_settle_reversal, swingbot/core/scanning/scan_run.py::_persist_plan_v2, swingbot/core/scanning/scan_run.py::_trade_quote, swingbot/core/scanning/scan_run.py::+_build_alert, swingbot/core/scanning/scan_run.py::+_AlertPass, tests/scanning/test_reversal_placeholder.py, tests/scanning/test_lane_overlap.py, tests/charts/test_trade_chart_stored_fit.py, tests/scanning/test_scan_rebuild_wiring.py, tests/edge/test_risk_of_loss.py, tests/tracking/test_log_trade_confidence_points.py, scripts/dev/complexity_baseline.json, +tests/scanning/test_build_alert.py | spec: Part A: post each alert as soon as it is built | needs: V263-5
V263-6b | part: 2 | code: tests/scanning/test_build_alert.py | spec: Part A: post each alert as soon as it is built | needs: V263-6
V263-7 | part: 2 | code: swingbot/core/scanning/scan_run.py::_build_alert, swingbot/core/scanning/scan_run.py::_log_heat_block, swingbot/core/scanning/scan_run.py::_revoke_cluster_siblings, swingbot/core/scanning/scan_run.py::_skip_rejected_plan, swingbot/core/edge/heat.py::heat_check, swingbot/core/edge/correlation.py::cluster_exposure, swingbot/core/edge/correlation.py::cluster_check, swingbot/core/edge/throttle.py::kill_state, tests/edge/test_risk_of_loss.py, tests/scanning/test_gap_sizing_cap_invariants.py, +tests/scanning/test_build_alert_checks.py | spec: Part A: post each alert as soon as it is built; Panel review | needs: V263-6, V263-2
V263-8 | part: 3 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/edge/throttle.py::check_kill_triggers, swingbot/core/edge/throttle.py::drawdown_pct, swingbot/core/edge/throttle.py::set_kill, swingbot/core/scanning/scan_run.py::+_kill_inputs, swingbot/core/scanning/scan_run.py::+_KillWatch, +tests/scanning/test_kill_split.py | spec: Part A: post each alert as soon as it is built | needs: V263-7
V263-9 | part: 3 | code: swingbot/core/scanning/requote.py::Requote, swingbot/core/scanning/requote.py::+sum_stats, swingbot/core/scanning/scan_run.py::_rebuild_stats, tests/scanning/test_requote.py, +tests/scanning/test_requote_per_ticker.py | spec: Part A: post each alert as soon as it is built | needs: -
V263-10 | part: 3 | code: swingbot/core/scanning/fetch.py::map_tickers, swingbot/core/infra/logsetup.py::with_current_context, swingbot/core/db/write_failure.py::StoreWriteHalt, swingbot/core/db/write_failure.py::halts_issuance, swingbot/core/scanning/alert_outbox.py, +swingbot/core/scanning/early_post.py, +tests/scanning/test_early_post.py | spec: Part A: post each alert as soon as it is built; Error handling | needs: V263-3, V263-3b
V263-11 | part: 4 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::ScanProgress, swingbot/core/scanning/scan_run.py::_reload_config_before_scan, swingbot/core/scanning/scan_run.py::+_early_process, swingbot/core/scanning/scan_run.py::+_end_pass, swingbot/core/scanning/dedup.py::dedup_scan_items, swingbot/core/scanning/early_post.py, swingbot/core/scanning/alert_outbox.py, tests/scanning/test_scan_rebuild_wiring.py, scripts/dev/complexity_baseline.json, +tests/scanning/test_early_post_scan.py | spec: Part A: post each alert as soon as it is built; Error handling | needs: V263-1, V263-7, V263-8, V263-9, V263-10
V263-11b | part: 4 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/scan_run.py::ScanProgress, tests/scanning/test_early_post_scan.py | spec: Part A: post each alert as soon as it is built; Error handling | needs: V263-11
V263-12 | part: 4 | code: swingbot/core/scanning/scan_run.py::run_scan, swingbot/core/scanning/scan_run.py::_run_scan_in_context, swingbot/commands/scanning/loops.py::_run_scan_posting_partial, swingbot/commands/scanning/loops.py::_session_scan_tick, swingbot/commands/scanning/loops.py::_ops_channel, swingbot/commands/scanning/loops.py::+_scan_and_send, swingbot/commands/scanning/loops.py::+_post_kill_listing, swingbot/commands/scanning/alert_delivery.py, tests/commands/test_loops_cooldown.py, tests/commands/test_book_status_latch.py, scripts/dev/complexity_baseline.json, +tests/commands/test_early_post_loops.py | spec: Part A: post each alert as soon as it is built | needs: V263-4, V263-11
V263-13 | part: 5 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/dedup.py::dedup_scan_items, swingbot/core/edge/heat.py::heat_check, +swingbot/core/scanning/early_shadow.py, +scripts/reports/early_post_report.py, +tests/scanning/test_early_shadow.py, +tests/scanning/test_early_post_report.py, tests/scanning/test_early_post_scan.py | spec: Part A: post each alert as soon as it is built; Goals and measurement; Rollout | needs: V263-11
V263-14 | part: 5 | code: tests/scanning/test_early_post_scan.py, tests/scanning/test_scan_rebuild_wiring.py, swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/short_run.py, swingbot/commands/scanning/recap.py, swingbot/commands/scanning/commands.py, +tests/scanning/test_early_post_scenarios.py | spec: Testing; Part A: post each alert as soon as it is built | needs: V263-12, V263-13
V263-15 | part: 6 | code: +swingbot/core/marketdata/stream_watch.py, +tests/marketdata/test_stream_watch.py | spec: Part B: streaming monitor for open positions and pending entries; Testing | needs: -
V263-16 | part: 6 | code: swingbot/core/marketdata/stream_watch.py, swingbot/core/market/session.py::is_tape_open, swingbot/config.py, requirements.txt, +tests/marketdata/test_stream_watcher_conn.py | spec: Part B: streaming monitor for open positions and pending entries; Testing; Error handling | needs: V263-1, V263-2, V263-15
V263-16b | part: 6 | code: swingbot/core/marketdata/stream_watch.py, swingbot/config.py, tests/marketdata/test_stream_watcher_conn.py | spec: Part B: streaming monitor for open positions and pending entries; Testing; Error handling | needs: V263-16
V263-17 | part: 6 | code: swingbot/core/scanning/scan_run.py::_persist_plan_v2, swingbot/core/planning/plan_types.py::TradePlanV2, swingbot/core/planning/plan_store.py::PlanStore.open_plans, swingbot/core/marketdata/asset_class.py::classify, swingbot/core/tracking/performance.py::TradeLog.get_trades, swingbot/core/marketdata/stream_watch.py, +swingbot/core/planning/stream_levels.py, +tests/planning/test_stream_levels.py | spec: Part B: streaming monitor for open positions and pending entries | needs: V263-15
V263-18 | part: 7 | code: swingbot/commands/scanning/loops.py::trade_monitor, swingbot/commands/scanning/loops.py::_monitor_tick, swingbot/commands/scanning/loops.py::_post_plan_events, swingbot/commands/scanning/loops.py::+_publish_monitor_results, swingbot/commands/scanning/loops.py::+_emit_plan_exits, swingbot/commands/scanning/loops.py::+plan_exit_kind, swingbot/core/planning/plan_manager.py::PlanEvent, tests/planning/test_plan_manager_exit_retry.py, tests/commands/test_trade_monitor_task.py, +tests/commands/test_monitor_publish.py | spec: Part B: streaming monitor for open positions and pending entries; Goals and measurement | needs: V263-2, V263-17
V263-19 | part: 7 | code: swingbot/commands/scanning/loops.py::_check_open_ticker, swingbot/commands/scanning/loops.py::_always_on_loops, swingbot/commands/scanning/loops.py::_ops_channel, swingbot/core/planning/plan_manager.py::run_manager_tick, swingbot/core/planning/plan_manager.py::monitor_quotes, swingbot/core/marketdata/stream_watch.py, swingbot/core/planning/stream_levels.py, swingbot/core/market/session.py::is_quiet_hours, tests/commands/test_trade_monitor_task.py, +swingbot/commands/scanning/stream_monitor.py, +tests/commands/test_stream_monitor.py | spec: Part B: streaming monitor for open positions and pending entries; Testing; Error handling | needs: V263-16, V263-17, V263-18
V263-19b | part: 7 | code: swingbot/commands/scanning/stream_monitor.py, swingbot/commands/scanning/loops.py::_always_on_loops, tests/commands/test_stream_monitor.py | spec: Part B: streaming monitor for open positions and pending entries; Testing | needs: V263-19, V263-16b, V263-17
V263-20 | part: 7 | code: swingbot/core/planning/plan_manager.py::monitor_quotes, swingbot/core/planning/plan_manager.py::_monitor_quote_worker, swingbot/core/planning/plan_manager.py::+_monitor_quotes_async, swingbot/core/marketdata/data.py::get_quote_batch, swingbot/core/marketdata/data.py::_marked_quotes, tests/commands/test_trade_monitor_shared_quote.py, +tests/planning/test_monitor_quotes_async.py | spec: Part B: streaming monitor for open positions and pending entries; Testing | needs: -
V263-21 | part: 8 | code: docs/claude/architecture.md, docs/claude/known-traps.md, AGENTS.md, docs/deploy/DEPLOY_HETZNER.md, docs/deploy/LIFECYCLE_NOTIFICATIONS.md, .claude/skills/alert-surface/SKILL.md | spec: Rollout; Error handling | needs: V263-14, V263-19, V263-20
V263-22 | part: 8 | code: scripts/reports/early_post_report.py | spec: Rollout; Goals and measurement; Results | needs: V263-21
V263-23 | part: 8 | code: - | spec: Rollout; Goals and measurement; Results | needs: V263-22
V263-24 | part: 8 | code: swingbot/core/scanning/scan_run.py::_sync_run_scan, swingbot/core/scanning/early_shadow.py, scripts/reports/early_post_report.py, tests/scanning/test_early_shadow.py, tests/scanning/test_early_post_report.py, tests/scanning/test_early_post_scan.py | spec: Part A: post each alert as soon as it is built; Rollout | needs: V263-22
```

## Parts

| Part | File | Tasks | Scope |
|---|---|---|---|
| 1 | `2026-12-03-v263-alert-and-exit-latency_1-config-outbox.md` | V263-1..V263-4 | Switches, event catalogue, outbox `alert` kind, `_deliver_alert` |
| 1b | `2026-12-03-v263-alert-and-exit-latency_1b-alert-sender.md` | V263-4b | Lifecycle-drain sender for `alert` rows, waker |
| 2 | `2026-12-03-v263-alert-and-exit-latency_2-scan-extraction.md` | V263-5..V263-7 | `_merge_ticker`, `_build_alert`, label order, hold, suppression |
| 3 | `2026-12-03-v263-alert-and-exit-latency_3-kill-requote-consumer.md` | V263-8..V263-10 | Kill split, per-ticker requote, consumer thread |
| 4 | `2026-12-03-v263-alert-and-exit-latency_4-scan-wiring.md` | V263-11..V263-12 | Early path in the scan and in the Discord loop |
| 5 | `2026-12-03-v263-alert-and-exit-latency_5-shadow-scenarios.md` | V263-13..V263-14 | Shadow dry run, report, Part A scenario tests |
| 6 | `2026-12-03-v263-alert-and-exit-latency_6-stream-watcher.md` | V263-15..V263-17 | Stream watcher and levels |
| 7 | `2026-12-03-v263-alert-and-exit-latency_7-woken-monitor.md` | V263-18..V263-20 | Monitor lock, woken pass, monitor quotes on md_loop |
| 8 | `2026-12-03-v263-alert-and-exit-latency_8-docs-rollout.md` | V263-21..V263-24 | Docs, two switch-on sessions, shadow removal |

## Spec coverage

| Spec section | Tasks |
|---|---|
| Part A: scope (scheduled only) | V263-11, V263-12, V263-14 |
| Part A: one consumer thread | V263-10, V263-11 |
| Part A: per-item body steps 1–6 | V263-5, V263-6, V263-7, V263-9, V263-11 |
| Part A: `StoreWriteHalt` on the consumer | V263-10, V263-11, V263-14 |
| Part A: durable alert outbox | V263-3, V263-4 |
| Part A: kill switch on the early path | V263-8, V263-11, V263-12 |
| Part A: heat reserve | V263-1, V263-7, V263-11 |
| Part A: cross-ticker rules, `alert.suppressed` | V263-2, V263-7, V263-14 |
| Part A: sector-stamped items skip | V263-11 |
| Part A: unchanged content | V263-6, V263-14 |
| Part A: shadow end-of-scan set | V263-13, V263-24 |
| Part A: switch | V263-1, V263-11 |
| Part B: own thread and loop, handler | V263-15, V263-16 |
| Part B: one connection per account | V263-16 |
| Part B: symbol set, print filter | V263-15, V263-17 |
| Part B: touch is a wake-up; lock; debounce | V263-18, V263-19 |
| Part B: subscriptions, reconnect, session window, ops notice | V263-16, V263-17, V263-19 |
| Part B: poll stays; `source=poll` | V263-18 |
| Part B: monitors off spawned processes | V263-20 |
| Goals and measurement | V263-2, V263-13, V263-18, V263-19, V263-22, V263-23 |
| Rollout, Results | V263-21, V263-22, V263-23, V263-24 |

## Handoff

Partner decisions (2026-12-03), binding:

1. **Quiet hours.** The stream stays connected 04:00–20:00 ET, but a woken
   plan check obeys quiet hours exactly like the 60 s poll
   (`PlanManager.poll` returns `[]` when `INTRADAY_RTH_ONLY` and
   `is_quiet_hours`). With default settings (quiet hours 23:00–08:00 Berlin,
   i.e. 17:00–02:00 ET), after-hours touches between 17:00 and 20:00 ET are
   picked up after quiet hours end, which is today's behaviour. V263-19 pins
   this with a test. V263-23 records it in the spec's `## Results` as a known
   limit.
2. **Label order (partner, 2026-12-03: `off` stays byte-identical).** On
   the early path (`ap.sink` set) the heat, cluster and kill labels are
   evaluated before persist and `log_trade`, as the spec intends
   (risk-manager panel). On the `off` path (`ap.sink is None`) the old order
   is kept exactly: labels after `log_trade` and the chart, so the
   candidate's own risk is still counted twice at the cap's edge (once in
   `open_trades`, once as `candidate_risk_pct`), today's behaviour. Rollback
   to `off` is therefore a true rollback. V263-7 pins the `off` order and
   the cap-edge outcome as today's, and pins the early path's single count.
   Removing the double count on `off` is a separate follow-up, not this
   plan.
3. **Scheduled-only kwarg.** `loops.py:116` is the `run_scan` call inside
   `_run_scan_posting_partial`, which the scheduled loop (l.271) and the
   admin-UI scan (l.495, `require_confirmation=False`) share. A new
   `early_post: bool = False` kwarg on `_run_scan_posting_partial` is set
   only by `_session_scan_tick`. It becomes `early_post_wake=<waker>` on
   `run_scan` → `_run_scan_in_context` → `_sync_run_scan`. The effective
   switch is `early_post_wake is not None and config.ALERT_EARLY_POST == "on"`.
4. **Sibling `needs:`.** These are V260-13, V261-1, V261-2, V261-11, V261-12,
   V262-6, V262-9, V262-9b, V262-10, V262-13, V262-16 and V262-22, mapped per
   task in `## Parallelisation` (Cross-plan). `plan_lint.py` rejects foreign
   ids in `## Context refs` `needs:`, so they are not there. Files those
   tasks create (`event_catalogue.py`, `events.py`, `scan_events.py`,
   `md_loop.py`, `fetch_async.py`, `tests/commands/test_latency_events.py`,
   `tests/infra/test_event_catalogue.py`) are named in the ledger and task
   text, not in `code:`. A part writer reads their contracts in the v261/v262
   index `## Contracts`.

Brief findings resolved here (the code wins over the spec):

5. **Throttle path.** `throttle` is `swingbot/core/edge/throttle.py`, not
   `core/scanning/throttle.py` (the brief's guess). `check_kill_triggers`,
   `drawdown_pct`, `set_kill` and `kill_state` all live there.
6. **`trade_monitor`** is at `loops.py:705-706`. `dedup_sector_items` is at
   `dedup.py:65`. The spec's line numbers are off by one or two. Behaviour is
   as the spec says (a no-op today).
7. **Within-ticker dedup.** No separable function exists. The consumer calls
   `dedup.dedup_scan_items(items_of_one_ticker)`, which groups by
   `(ticker, trend)`, so on one ticker's items it is exactly the within-ticker
   part. `dedup_sector_items` stays a no-op. An item with a truthy
   `getattr(item, "sector", None)` skips early posting and goes to the end
   pass (V263-11).
8. **"Read once per scan".** No scan-level config snapshot exists.
   `_sync_run_scan` reads `config.ALERT_EARLY_POST` and
   `config.HEAT_EARLY_RESERVE_PCT` into locals right after
   `_reload_config_before_scan()`.
9. **Outbox and the embed.** The embed needs `trade_id` (chart file name),
   the post-log stats and the open count, so it cannot exist before
   `log_trade`. The outbox is therefore two-phase. The stub (plan id, ticker,
   analysed time) is written before `log_trade` and held 120 s. The fill
   (`embed.to_dict()`, simple embed, chart path) is written after the embed is
   built and makes the row due. Sending rebuilds with
   `discord.Embed.from_dict`, so content is identical. Only a stub never
   filled (a crash between the phases) is "rebuilt from the stored plan",
   using `alert_embeds.build_strategy_alert_embed(plan)`, the only existing
   plan-only alert builder. The `kind` sits in the `doc` JSON and has no
   CHECK constraint, so no Alembic revision is needed (`schema-evolution.md`:
   a new value in an unconstrained field). An older image blocks an `alert`
   row as `malformed_payload`. Rollback therefore goes to this release or
   newer (the spec's Rollout 5), and V263-21 records that in
   `LIFECYCLE_NOTIFICATIONS.md`.
10. **Drain cadence.** `deliver_lifecycle_tick` runs from `config_watcher`
    every 30 s, which is too slow for p50 ≤ 15 s. The consumer therefore
    calls `EarlySink.fill` → `wake()`, and the waker schedules
    `deliver_lifecycle_tick(bot)` on the Discord loop with
    `asyncio.run_coroutine_threadsafe` (coalesced). The 30 s call stays as
    the restart and retry path. Claim leases already prevent a double send
    when both run.
11. **Delivery features.** Cooldown hold, simple-channel mirror, firehose
    routing, view and file live only in `_send_alerts`. V263-4 extracts the
    per-alert body into `_deliver_alert`, used by both `_send_alerts` and
    `send_alert_event`. Early rows apply the cooldown (scheduled path), and
    a held row is acknowledged with message id `"held"`. The per-scan cap
    is kept by stopping early posts at `MAX_ALERTS_PER_SCAN` and passing
    `cap_used = len(progress.early_alerts)` to `send_then_short` for the
    end-pass alerts. The cap's best-first ranking among early alerts is
    lost: they post in arrival order, which is the accepted cost of
    posting early.
12. **Summary and healthcheck.** `_session_scan_tick` built its summary from
    the returned `alerts`. `_scan_and_send` returns
    `progress.early_alerts + end_alerts` for the summary and
    `has_priority`, so an early scan never posts the "nothing new"
    healthcheck when it posted early.
13. **Running `data_fail_frac`.** The numerator is failed tickers seen so
    far. The denominator is `len(tickers)`, not the count seen so far. A
    seen-so-far denominator would let one failure among the first two
    tickers read as 50 % and engage a switch that only a manual
    `!killswitch off` releases. With the full denominator the running value
    crosses the threshold exactly when the end-of-scan value would, at the
    ticker that makes it cross. Alerts posted before that ticker are listed
    in one ops notice after the scan (`progress.posted_before_kill`).
14. **Suppression rule.** "Conflicts with a posted plan" means
    `cluster_check` fails and `cluster_chk["cluster"]` contains a ticker
    posted earlier in this scan (`ap.posted`). Such an item is suppressed.
    `by_ticker` is the posted cluster member with the highest score, and
    `by_score` is its score. The suppressed item gets `_skip_rejected_plan`
    and `_revoke_cluster_siblings` (exactly as a drop is revoked today). A
    cluster cap that fails only because of trades open from earlier scans
    flags the alert as today. On an `off` scan `ap.posted` stays empty, so
    nothing is ever suppressed.
15. **Held items at the end pass** keep their per-ticker `Requote`, so
    `iter_fresh` re-quotes them only past `QUOTE_MAX_AGE_REQUOTE_S`.
    Undecided items (sector-stamped, over the early cap, or from a ticker
    whose consumer step raised) get one new batch `Requote` as today.
16. **`signal_to_post_s` clock.** "Frame analysed" is a wall-clock
    `time.time()` stamped when `_scan_ticker` returns (both paths).
    `_build_alert` registers it with `scan_events.note_analysed(plan_id, at)`.
    The outbox payload carries it across a restart. Alerts with no stamp
    (strategy pass, short scan) report `null`, not the old interim value.
    The scan-start figure moves to the new `scan_start_to_post_s` field
    (goals table row 2).
17. **Subscription updates.** There is no listener hook on `log_trade`,
    the close paths or `PlanStore.add`/`update`, and the admin container
    also writes plans. `stream_levels.mark_dirty()` is called from
    `_persist_plan_v2` on success (new plan, added by V263-17) and from
    `_publish_monitor_results` when anything closed or transitioned
    (V263-18). `stream_wake` re-reads the levels when dirty and
    otherwise every 60 s (the spec's resync), which also catches admin-side
    writes. No hook goes into `performance.py` or `plan_store.py`.
18. **Woken plan pass scope.** `PlanManager.poll` takes no symbol and steps
    every open plan. The woken pass calls `run_manager_tick()` whole. That
    is safe because the manager re-reads its plans and fetches its own fresh
    quotes. A plan close for a symbol that was not touched is recorded as
    `source="poll"` with `touch_to_detect_s=None`.
19. **Monitor hand-over scope.** v262 refuses `MARKETDATA_ASYNC=on` unless
    `MARKETDATA_LAYER=on`, so the two layer-off paths
    (`plan_manager._legacy_price_batch`,
    `loops._legacy_live_price_batch`) can never be on the async path and
    stay on `_run_bounded`. Only `monitor_quotes` moves (V263-20). Spot
    metals inside it keep the spawned worker, as v262 does for the scan.
20. **Stream client.** The watcher uses `websockets` directly (Alpaca's
    JSON protocol: `{"action":"auth",...}`, `{"action":"subscribe","trades":[...]}`).
    It does not use alpaca-py's `StockDataStream`, which owns its own
    reconnect loop and cannot take an injected connect factory or backoff.
    `websockets==16.0` (installed transitively today) is pinned in
    `requirements.txt` by V263-16.
21. **Condition codes.** The ineligible set follows the UTP/CTA
    "update last" columns. `T` (Form T, extended hours) stays eligible:
    otherwise every pre-market print would be ignored, and a touch only
    wakes the manager, which decides on its own quote.
22. **Requote once per pass (part 3, V263-9).** `Requote.iter_fresh` clears
    `_requoted` at the start of each call, so a symbol is re-quoted at most
    once per pass, not once per object. A held item keeping its per-ticker
    Requote can be re-quoted again at the end pass. An `off` scan is
    unaffected (its Requote is always new). Part 4 always passes the end-pass
    batch Requote to `_rebuild_stats`.
23. **Early-process error contract (part 3, V263-10 -> part 4, V263-11).**
    `EarlyPoster` puts a ticker in `fallback` on any non-halt exception from
    `process`. `_early_process` must therefore catch its own errors after the
    merge step and route those items to the end pass itself, or they would be
    merged twice. On a DB failure in `EarlySink.fill` the halt carries
    `alerts=[]`: the outbox stub posts the fallback embed later, and carrying
    the alert would post it twice.
24. **Stream levels and events (part 6 -> V263-18, V263-19).** Exit levels
    come from ACTIVE and PARTIAL plans, never from a plan-linked trade's
    frozen `take_profit`/`stop_loss`; non-plan trades use `stop_loss` and
    `take_profit` (what `close_if_live_price_hit` compares). `take_dirty()`
    starts True, so the first read after start-up loads the levels.
    `stream.down` fires once per outage, and on a planned close with reason
    `disabled`, `no_credentials`, `session_closed` or `stopped`;
    `down_since` is set only by a failure, so the down-over-5-minutes notice
    never fires at 20:00 ET or after a switch to off. `symbols` in both
    events is a count.
25. **End pass and early context (part 4 -> part 5).** `_end_pass(items, ap,
    fresh_data, *, ectx, requotes) -> None`; V263-13's shadow reads the
    end-pass state from `_EarlyCtx` (`merged`, `deduped`, `end_items`,
    `held`, `requotes`, `consumed`, `fallback`, `sink`), defined in V263-11.
    With early posting off, every early helper returns today's objects and
    `_sync_run_scan` gains no branch. Cooldown-held early alerts are not
    folded into `_post_cooldown_note` (V263-12 gives the reason).
26. **Woken monitor (part 7).** `_publish_monitor_results` is `async def`
    (V263-19 awaits it). V263-18 reorders the 60 s tick: closed-trade notice
    and presence now run before the equity sample, still after every close is
    written. Each woken pass runs the whole manager tick (item 18). Helpers
    outside the ledger: `loops._plan_ticker`, `loops._exit_source`,
    `stream_monitor._read_levels` (fetches pending-entry quotes only when
    more than 30 symbols are wanted, to rank pending entries by distance).
27. **Shadow (part 5).** `dry_run_selection` works on copies, mirrors the
    `off` double count, and does not model the requote rebuild or reversal
    settlement (both show as report differences). `_write_shadow` runs after
    `_end_pass`; a failed write logs `scan.early_post.shadow` and never stops
    the scan. V263-13 points `early_shadow.SHADOW_PATH` at `tmp_path` in the
    `early` fixture of `test_early_post_scan.py`.
28. **Plan complete (2026-12-03).** All parts 1-8 (incl. 1b) are written
    and committed. Part 8: V263-22 does not judge a session with zero alerts
    (the switch stays on and the next weekday is the session); V263-24 runs
    after a FAIL verdict too, as the spec says (a retry reverts its commit to
    restore the shadow). V263-22/23 append Handoff items 29/30 with their
    verdicts.
29. **V263-22 verdict (2026-12-14): PASS (partner decision).** `ALERT_EARLY_POST`
    has been on in production since 2026-12-12 15:00 UTC. `signal_to_post_s` p50 is 44.6 s,
    p90 54.4 s (n=14; baseline p50 117 s): rule 3's 15 s bar was missed and the partner waived it.
    0 of 14 early alerts fell outside the shadow set, and 0 scans went over the heat cap. Chart
    rendering (~19 s) and the early-post queue wait (~15 s) dominate. A follow-up spec
    (simple alert first, chart later) targets 15 s. V263-23 is next. V263-24 may
    start one release after 2026-12-14.
30. **V263-24 done (2026-12-15), Steps 1-7.** Commit dc2577435, merged to `main` in
    b8391b4a2 (releases 2.24.0/2.24.1 came after the verdict). `early_shadow.py`,
    `early_post_report.py` and their tests are deleted; V273-14 therefore creates the
    report fresh. The local replica sync before the tests failed (incremental MISMATCH on
    four pruned tables; `--full` blocked by another session's open connection), and the
    tests ran on their own test databases. Deployed 2026-12-15 (image sha-a6b117c59,
    bot 2.24.2). Step 8 done: partner chose delete, and the VM file (296 lines) was removed
    2026-12-15. Left: V263-23 and `/close-out`.
31. **V263-23 in progress.** Steps 1-4 done 2026-12-15. The dry run on 12-14 gave
    uptime 0.0 %, n 0 and switch off, as expected. Production quiet hours are 23-08 Berlin,
    17:00-02:00 ET. The partner chose the 2026-12-16 session. `STREAM_MONITOR=on` since
    19:27 UTC (mirror 786f31c58); the first `stream.up` had 8 symbols and the SIGHUP
    reload was clean. Next: Step 5 around 15:30 UTC 12-16, then Step 6 after 01:00 UTC
    12-17, then Steps 7-8. Step 8 writes its own item (number it 32). No deploy to
    production during the 12-16 session.
32. **V263-23 (2026-12-16): `STREAM_MONITOR` turned off by the partner.** touch_to_detect_s p90 30.1 s (n 6), uptime 99.93 %, poll share not measured (coverage filter matched none). Read at about 17:12 ET, before the window closed. Quiet-hours gap recorded in the spec's Results as a known limit. A follow-up on the stream's detect latency is owed. Left: `/close-out`.

Open for the controller to check (resolved 2026-12-03):

- Item 2: resolved, partner chose `off` byte-identical (see item 2).
- Item 11's cap credit: early alerts are capped in arrival order, not by
  follow score.
