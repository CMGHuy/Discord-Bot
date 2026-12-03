# v263 — Alert and exit latency, part 4: the early path in the scan and in the Discord loop

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v263-alert-and-exit-latency-design.md](../specs/2026-12-02-v263-alert-and-exit-latency-design.md) § Part A: post each alert as soon as it is built, § Error handling
**Index:** [2026-12-03-v263-alert-and-exit-latency_0-index.md](2026-12-03-v263-alert-and-exit-latency_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

This part connects the pieces parts 1–3 built. V263-11 wires the early-post
consumer into `_sync_run_scan`: when a wake callable is given and
`ALERT_EARLY_POST=on`, pool workers only submit their result, the one
`early-post` thread merges, dedups per ticker, re-quotes and builds each
alert through the outbox, and the end pass afterwards runs today's
best-first loop over what was held or left undecided. V263-11b adds the
routing rules that send an item to the end pass instead (sector-stamped,
over the per-scan cap, a stop request, an error after the merge). V263-12
gives the scheduled tick, and only it, a waker bound to the Discord loop,
credits early alerts to the per-scan cap, counts them in the summary and
posts the mid-scan kill listing.

**Shapes from parts 1–3 (committed).** After V263-5 the merge counters live
on `tally: _MergeTally`, the merge context is `mctx: _MergeCtx`, and
`_merge_ticker(per_ticker, mctx, tally) -> list` stamps `item.analysed_at`.
After V263-6/V263-7 the alert body is `_build_alert(item, ap, requote) -> str`
over `ap: _AlertPass`; the early order runs iff `ap.sink is not None` and the
item has a live v2 plan, early alerts go to `ap.sink.fill` (never
`ap.alerts`), `ap.posted` holds the tickers posted early, and an end pass with
`sink=None` flags cluster conflicts as today. V263-8 left at today's kill
position `dd_pct, spy_move_pct = _kill_inputs(spy_df)`,
`kill_watch = _KillWatch(dd_pct, spy_move_pct, len(tickers))`,
`kill_watch.check(tally.data_quality_failed)`. V263-9 made `_rebuild_stats`
accept a list and `iter_fresh` re-quote at most once per call (index Handoff
22). V263-10 built `EarlyPoster` (fallback on any non-halting raise from
`process`; Handoff 23) and `EarlySink` (`alerts=[]` on a fill halt).

**`off` is byte-identical** (index Handoff 2). Every edit to `_sync_run_scan`
below keeps the `off` scan's calls, order and outputs: the same one
`map_tickers` → merge loop → dedup → sort → one batch `Requote` → loop.

### Task V263-11: Wire the early path into `_sync_run_scan`: consumer, end pass, progress fields

**Model:** opus — rewires the legacy complexity-94 scan function around a consumer thread on the issuance path, with a byte-identical `off` scan.

**Needs:** V263-1 (`config.ALERT_EARLY_POST`, `config.HEAT_EARLY_RESERVE_PCT`), V263-7, V263-8, V263-9, V263-10. Cross-plan (index § Parallelisation): V261-11, V262-10, V262-13 and V262-22 merged first; carry their `_sync_run_scan` edits over untouched.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — `ScanProgress.__init__`; `_sync_run_scan` (signature, the config read, the `tally`/`mctx`/`ap` construction moved above the ANALYZE phase, the `map_tickers` call, the kill lines, the dedup lines, the alert loop, the telemetry dict); new `_early_reserve_cap`, `_EarlyCtx`, `_early_ctx`, `_analyse`, `_submit_early`, `_early_process`, `_early_item`, `_watch_kill`, `_kill_watch_for`, `_end_candidates`, `_rebuild_fn`, `_fresh_in_order`, `_end_pass`, placed right above `_sync_run_scan`
- Modify: `scripts/dev/complexity_baseline.json` (`--update` only, downward)
- Create: `tests/scanning/test_early_post_scan.py` (`tests/scanning/` is already the `scanning` suite)

**Interfaces:**
- Consumes: `EarlyPoster` and `EarlySink` (V263-10); `_merge_ticker`, `_MergeTally`, `_MergeCtx` (V263-5); `_AlertPass.reserve_cap_pct/posted/sink` and `_build_alert`'s four outcomes (V263-7); `_kill_inputs`, `_KillWatch` (V263-8); `Requote`, `_rebuild_stats(list)` (V263-9) — signatures in the index Contracts. `dedup.dedup_scan_items(items)` groups by `(ticker, trend)`, so on one ticker's items it is exactly the within-ticker dedup (index Handoff 7).
- Produces (index Contracts, V263-11):
  - `_sync_run_scan(..., step_shock=False, early_post_wake: Callable[[], None] | None = None)`. V263-12 makes `run_scan` and `_run_scan_in_context` forward it.
  - `ScanProgress.early_alerts: list` (the `EarlySink.posted` list itself, alert tuples), `ScanProgress.posted_before_kill: list[str]` (filled by V263-11b), `ScanProgress.held: int`. Defaults `[]`, `[]`, `0`.
  - `_early_process(per_ticker, analysed_at, ectx: "_EarlyCtx") -> None` and `_end_pass(items: list, ap: _AlertPass, fresh_data, *, ectx: "_EarlyCtx | None", requotes: list) -> None`. Internal; V263-11b changes `_early_process`, `_early_item` and `_watch_kill`; V263-13/14 drive them only through `_sync_run_scan`.

**Design.**

- **The switch, read once** (index Handoff 3, 8). Right after `_reload_config_before_scan()`: `reserve_cap = _early_reserve_cap(early_post_wake)`. It returns `None` (the end-of-scan path) unless `early_post_wake is not None and config.ALERT_EARLY_POST == "on"`; otherwise the reduced cap in % of balance, `config.PORTFOLIO_HEAT_CAP_PCT * (1.0 - config.HEAT_EARLY_RESERVE_PCT / 100.0)` (part 2: `_AlertPass.reserve_cap_pct` is the reduced cap itself). Nothing later re-reads the switch.
- **Move three constructions up.** `tally = _MergeTally()`, `mctx = _MergeCtx(...)` and `ap = _AlertPass(...)` move, unchanged, from their V263-5/V263-6 places to just above the ANALYZE-phase comment. Every input already exists there, so the `off` scan sees the same values. Then one line, no branch: `ectx = _early_ctx(scan_items, mctx, tally, ap, spy_df, len(tickers), early_post_wake, reserve_cap)`.
- **`_early_ctx`** returns `None` when `reserve_cap is None`. Otherwise it builds `sink = early_post.EarlySink(config.DISCORD_CHANNEL_TRADES_ID, wake)` (the scheduled tick's alerts channel), sets `ap.sink, ap.reserve_cap_pct = sink, reserve_cap`, builds `kill = _KillWatch(*_kill_inputs(spy_df), total)` and the `_EarlyCtx`, and calls `_watch_kill(kill, tally, ap)` once, so drawdown and the SPY move engage the switch **before any ticker** (spec § Kill switch). It sets `ap.progress.early_alerts = sink.posted` when `ap.progress` is set (the same list, live even if the scan halts).
- **`_EarlyCtx`** (`@dataclass`): `mctx: _MergeCtx`, `tally: _MergeTally`, `ap: _AlertPass`, `sink`, `kill: _KillWatch`, `rebuild: Callable`, `merged: list` (the scan's own `scan_items` list, so every raw item the merge kept is counted where the funnel log, `qualifying_found` and `record_dedup` read it), then defaults `deduped: list` (per-ticker representatives), `end_items: list` (representatives left for the end pass), `held: list` (`(item, its Requote)` pairs), `requotes: list` (every per-ticker `Requote`), `consumed: int = 0` (`len(merged)` when the consumer finished) and `fallback: int = 0`. Docstring: only the consumer thread touches it until `EarlyPoster.finish()` returns, then only the scan thread.
- **`_analyse(tickers, fresh_data, scan_kwargs, analysis_ctx, ectx) -> list`** replaces the `per_ticker_results = fetch.map_tickers(lambda t: _scan_ticker(...), tickers)` statement. Keep the long ANALYZE comment above the call site and add one point: on an early scan the merge runs on the `early-post` thread in arrival order, which is safe because each debounce key's transitions are independent of every other key's. An inner `scan(t)` returns `_scan_ticker(t, fresh_data.get(t), scan_kwargs, analysis_ctx)`.
  - `ectx is None`: `return fetch.map_tickers(scan, tickers)`, today's call.
  - Early: `poster = early_post.EarlyPoster(functools.partial(_early_process, ectx=ectx))`, `poster.start()`, then `try: fetch.map_tickers(lambda t: _submit_early(poster, scan(t)), tickers)` / `finally: poster.finish()`. `finish()` re-raises the consumer's `StoreWriteHalt` after `map_tickers` returns (Global Constraints). Then `ectx.consumed, ectx.fallback = len(ectx.merged), len(poster.fallback)`, one INFO line `"Early post: %d posted, %d held, %d left for the end pass, %d ticker(s) fell back"`, and `return list(poster.fallback)`. The unchanged merge loop in `_sync_run_scan` then merges those fallback results in the scan thread.
  - `_submit_early(poster, per_ticker: dict) -> None`: `poster.submit(per_ticker, per_ticker.get("analysed_at") or time.time())`. A worker returns `None`, so `map_tickers`' result list is never merged on the early path.
- **`_early_process(per_ticker, analysed_at, ectx)`** (V263-11b adds the error routing): `items = _merge_ticker(per_ticker, ectx.mctx, ectx.tally)`; `reps = dedup.dedup_scan_items(items)`; `ectx.merged.extend(items)`; `ectx.deduped.extend(reps)`; `reps.sort(key=lambda item: (item.all_requirements_met, item.conf.score), reverse=True)`; `_watch_kill(ectx.kill, ectx.tally, ectx.ap)`; then `_early_item(item, ectx)` for each rep. `analysed_at` is unused, because every item already carries `item.analysed_at` from `_merge_ticker`. The parameter keeps `EarlyPoster`'s `process(per_ticker, analysed_at)` shape.
- **`_early_item(item, ectx) -> None`**: `rq = Requote([item])`; `ectx.requotes.append(rq)`; `for fresh in rq.iter_fresh([item], rebuild=ectx.rebuild):` call `_build_alert(fresh, ectx.ap, rq)`. On `"held"`, append `(fresh, rq)` to `ectx.held` and, when `ectx.ap.progress` is set, add 1 to `progress.held`. A rebuild drop yields nothing (already revoked, as today).
- **`_watch_kill(kill, tally, ap) -> None`** is `kill.check(tally.data_quality_failed)` in this task. V263-11b adds the listing of alerts posted before a mid-scan engagement.
- **`_kill_watch_for(ectx, spy_df, total) -> _KillWatch`** returns `ectx.kill` on an early scan (one engagement per scan), else `_KillWatch(*_kill_inputs(spy_df), total)`. V263-8's three kill lines become one: `_watch_kill(_kill_watch_for(ectx, spy_df, len(tickers)), tally, ap)`. This final check also covers the fallback tickers merged in the scan thread.
- **`_end_candidates(scan_items, ectx) -> tuple[list, list]`** returns `(deduped, end_items)`.
  - `ectx is None`: `deduped = dedup.dedup_scan_items(scan_items)` and `return deduped, deduped`. It is the same list, so sorting `end_items` sorts `deduped` as today.
  - Early: `late = dedup.dedup_scan_items(scan_items[ectx.consumed:])` dedups only the fallback tickers' raw items. The consumer's representatives are never deduped again, which would reset `combined_from` and `cluster_siblings`. Then `held = [item for item, _ in ectx.held]` and `return ectx.deduped + late, ectx.end_items + held + late`.
  - In `_sync_run_scan` the dedup lines become `deduped, end_items = _end_candidates(scan_items, ectx)`, `funnel.record_dedup(scan_items, deduped)` (unchanged) and `end_items.sort(key=..., reverse=True)` with today's key.
- **`_end_pass(items, ap, fresh_data, *, ectx, requotes)`** is today's loop moved out of `_sync_run_scan`. `held = {id(item): rq for item, rq in ectx.held}` (empty when `ectx is None`); `batch = Requote([item for item in items if id(item) not in held])`; `requotes.append(batch)`; when `ectx` is set, `requotes.extend(ectx.requotes)`. Then `for item, requote in _fresh_in_order(items, batch, held, _rebuild_fn(ap, fresh_data)):` runs today's stop-request branch verbatim and then `_build_alert(item, ap, requote)`. The branch logs `"Alert building: stop requested -- ending early (%d/%d alert(s) built so far)"` with `len(ap.alerts), len(items)`, sets `progress.stopped = True` through `ap.progress`, and breaks.
  - `_fresh_in_order(items, batch, held, rebuild)` is a generator of `(item, requote)` pairs. With `held` empty it runs `for item in batch.iter_fresh(items, rebuild=rebuild): yield item, batch`: one generator over one batch `Requote`, today's iteration. Otherwise, per item in order, it takes `rq = held.get(id(item), batch)` and runs `for fresh in rq.iter_fresh([item], rebuild=rebuild): yield fresh, rq`. A held item thus keeps its per-ticker quote and is re-quoted only past `QUOTE_MAX_AGE_REQUOTE_S` (index Handoff 15), while the first undecided item's call makes the one batch fetch.
  - `_rebuild_fn(ap, fresh_data)` returns today's `functools.partial(_rebuild_item, fresh_data=fresh_data, regimes=ap.regimes, regime=ap.regime, require_confirmation=ap.require_confirmation, shock_state=ap.shock_state, regime_day=ap.regime_day)`. `_early_ctx` builds `rebuild` with it too.
- **In `_sync_run_scan`, before the loop**, set `ap.sink, ap.reserve_cap_pct = None, None`. The end pass is today's order at the full cap. `ap.posted` stays, but only the early order reads it. Keep `log.info("Scan pass: ...")` as is. Replace the loop with `requotes = []` and `_end_pass(end_items, ap, fresh_data, ectx=ectx, requotes=requotes)`.
  - In the progress block, set `progress.alerts_done = len(progress.early_alerts)` instead of `0` (still `0` on an `off` scan).
  - Telemetry: `**_rebuild_stats(requotes)` replaces `**_rebuild_stats(requote)`.
- Imports: `from typing import Callable` (if absent), and `early_post` added to the `from . import (...)` list. `early_post` never imports `scan_run` (V263-10).
- **Complexity.** `_sync_run_scan` gains no branch (each conditional sits in a helper) and loses the loop and its stop branch, so `--update` writes a lower number.

- [ ] **Step 1: Write the failing tests** in `tests/scanning/test_early_post_scan.py`

```python
"""v263 V263-11: the early path wired into _sync_run_scan. DB-backed (a real
TradeLog through _scan_env): run /replicate-prod-db first. The outbox calls
are monkeypatched; the consumer thread is real."""
import threading

import pytest

import swingbot.config as config
from swingbot.core.db.write_failure import StoreWriteHalt
from swingbot.core.scanning import alert_outbox, engine, scan_run
from tests.scanning.test_scan_rebuild_wiring import _Store, _scan_env

pytestmark = pytest.mark.usefixtures("no_short_interest_queue")


@pytest.fixture
def outbox(monkeypatch):
    rows = {"stub": [], "fill": [], "threads": []}

    def stub(plan, *, analysed_at, channel_id, repo=None, now=None):
        rows["stub"].append((plan.plan_id, analysed_at, channel_id))
        rows["threads"].append(threading.current_thread().name)
        return "ev-" + plan.plan_id

    def fill(event_id, alert, *, repo=None, now=None):
        rows["fill"].append(event_id)
        return True

    monkeypatch.setattr(alert_outbox, "stub_alert", stub)
    monkeypatch.setattr(alert_outbox, "fill_alert", fill)
    return rows


@pytest.fixture
def early(monkeypatch, stub_batch_fetch, outbox):
    """One alerting T0 item per scan, the switch on, a wide heat cap."""
    _log, seen = _scan_env(monkeypatch, rebuild_on=True)
    real_merge = scan_run._merge_ticker
    monkeypatch.setattr(scan_run, "_merge_ticker", lambda pt, ctx, tally: [
        i for i in real_merge(pt, ctx, tally) if i.all_requirements_met][:1])
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
    monkeypatch.setattr(config, "HEAT_EARLY_RESERVE_PCT", 25.0)
    monkeypatch.setattr(config, "PORTFOLIO_HEAT_CAP_PCT", 100.0)
    monkeypatch.setattr(config, "DISCORD_CHANNEL_TRADES_ID", "42")
    return seen


def _run(wake, progress=None):
    return engine._sync_run_scan("4w", require_confirmation=False, progress=progress,
                                 min_confluence=0, early_post_wake=wake)


def _spy(monkeypatch, *, early_result=None, early_raise=None):
    """Record (thread, sink set, reserve cap) per _build_alert call. On the early
    order it returns `early_result` or raises `early_raise`; else the real body."""
    calls, real = [], scan_run._build_alert

    def spy(item, ap, requote):
        calls.append((threading.current_thread().name, ap.sink is not None, ap.reserve_cap_pct))
        if ap.sink is not None and early_raise is not None:
            raise early_raise
        if ap.sink is not None and early_result is not None:
            return early_result
        return real(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", spy)
    return calls


def test_progress_starts_with_no_early_state():
    p = scan_run.ScanProgress()
    assert (p.early_alerts, p.posted_before_kill, p.held) == ([], [], 0)


def test_without_a_wake_the_scan_is_the_end_of_scan_path(early, outbox):
    alerts, _, _ = _run(None)
    assert len(alerts) == 1 and outbox["stub"] == []


def test_a_wake_with_the_switch_off_is_the_end_of_scan_path(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")
    alerts, _, _ = _run(lambda: None)
    assert len(alerts) == 1 and outbox["stub"] == []


def test_on_posts_through_the_outbox_from_the_consumer_thread(early, outbox):
    wakes, progress = [], scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: wakes.append(1), progress)
    assert alerts == []                                   # early alerts never ride the return
    assert len(progress.early_alerts) == len(outbox["stub"]) == len(outbox["fill"]) == 1
    assert wakes == [1] and outbox["threads"] == ["early-post"]
    plan_id, analysed_at, channel = outbox["stub"][0]
    assert channel == "42" and isinstance(analysed_at, float)
    assert [p.plan_id for p in _Store.plans] == [plan_id]
    assert progress.held == 0 and progress.posted_before_kill == []
    assert progress.alerts_done == 1


def test_the_switch_is_read_once_right_after_the_reload(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")

    def reload():
        monkeypatch.setattr(config, "ALERT_EARLY_POST", "on")
        return {}

    monkeypatch.setattr(scan_run, "_reload_config_before_scan", reload)
    calls, real = [], scan_run._build_alert

    def flip(item, ap, requote):
        monkeypatch.setattr(config, "ALERT_EARLY_POST", "off")   # a SIGHUP mid-scan
        calls.append(ap.sink is not None)
        return real(item, ap, requote)

    monkeypatch.setattr(scan_run, "_build_alert", flip)
    _run(lambda: None)
    assert calls == [True] and len(outbox["stub"]) == 1


def test_a_held_plan_goes_to_the_end_pass_at_the_full_cap(early, outbox, monkeypatch):
    calls = _spy(monkeypatch, early_result="held")
    progress = scan_run.ScanProgress()
    alerts, _, _ = _run(lambda: None, progress)
    assert calls[0] == ("early-post", True, pytest.approx(75.0))       # 100 x (1 - 25 %)
    assert calls[1][1:] == (False, None) and calls[1][0] != "early-post"
    assert progress.held == 1 and len(alerts) == 1 and outbox["stub"] == []
    assert early["quotes"] == [["T0"]]        # still fresh at the end pass: no second quote


def test_a_consumer_halt_is_raised_after_the_analysis(early, outbox, monkeypatch):
    calls = _spy(monkeypatch, early_raise=StoreWriteHalt("plan p-1 could not be stored"))
    with pytest.raises(StoreWriteHalt):
        _run(lambda: None)
    assert [c for c in calls if not c[1]] == []                         # no end pass ran
```

`_scan_env`'s frame yields more than one T0 item. The `early` fixture keeps the first fully-qualifying one, so every count above is exact. The merge loop and the consumer both look `_merge_ticker` and `_build_alert` up in `scan_run`'s globals, so the monkeypatches reach both paths.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Expected: FAIL. `test_progress_starts_with_no_early_state` fails on `AttributeError: 'ScanProgress' object has no attribute 'early_alerts'`, and the scan tests fail on `TypeError: _sync_run_scan() got an unexpected keyword argument 'early_post_wake'`.

- [ ] **Step 3: Implement in `swingbot/core/scanning/scan_run.py`** as in Design. Add the three `ScanProgress` fields (one comment each) and the kwarg (one docstring paragraph: the scheduled tick's waker; `None` keeps the end-of-scan path whatever the switch says). Add the helpers, then make the `_sync_run_scan` edits in this order: config read, the moved constructions plus `ectx`, `_analyse`, the kill line, `_end_candidates`, the `ap` reset and `_end_pass`, `alerts_done`, the telemetry `requotes`. `return alerts, tally.newly_closed, tally.near_close_warnings` stays unchanged, as does everything from `_maybe_run_strategy_pass` on (`alerts = ap.alerts`, end-pass alerts only).

- [ ] **Step 4: Run the new tests and every end-to-end scan driver**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_build_alert.py tests/scanning/test_build_alert_checks.py tests/scanning/test_kill_split.py tests/scanning/test_engine_v2_plans.py tests/scanning/test_reversal_placeholder.py tests/edge/test_risk_of_loss.py`
Expected: PASS, `0 failed`, `0 xfailed`. Run `/replicate-prod-db` first if this session has not. The `off` drivers pass unchanged. If a source pin names the old position of the `ap = _AlertPass(` or `tally = _MergeTally()` line, re-point it at the line's new place in `_sync_run_scan` in this commit.

- [ ] **Step 5: Complexity**

Run: `python -m radon cc -s swingbot/core/scanning/scan_run.py | grep -E "_sync_run_scan|_early|_end_|_analyse|_kill_watch_for|_fresh_in_order"` then `python scripts/dev/complexity_gate.py --update` and `git diff scripts/dev/complexity_baseline.json`
Expected: `_sync_run_scan` is below its baseline entry, the diff only lowers that number, and every new helper is under 10. A raised number means a branch landed in `_sync_run_scan`: move it into its helper.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py scripts/dev/complexity_baseline.json tests/scanning/test_early_post_scan.py
git commit -m "feat(v263): wire the early-post consumer and the end pass into the scan"
```

### Task V263-11b: End-pass routing on the early path, the pre-kill listing, early telemetry

**Model:** opus — error routing on the consumer thread decides whether a ticker is merged once or twice and whether a halt is swallowed; the rules come from the index Handoff 7, 13 and 23.

**Needs:** V263-11 (same file, same test file).

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — `_early_process` (error routing), `_early_item` (skip rules), `_watch_kill` (the listing), the telemetry dict in `_sync_run_scan` (one `**` entry); new `_early_skip`, `_early_telemetry`
- Modify: `tests/scanning/test_early_post_scan.py` (append; add `from types import SimpleNamespace`, `from swingbot.core.edge import throttle` and `runstate` to the `from swingbot.core.scanning import ...` line at the top)

**Interfaces:**
- Consumes: V263-11's `_EarlyCtx`, `_early_process`, `_early_item`, `_watch_kill`, `_end_candidates` (which already reads `ectx.end_items`), and the test file's `early`, `outbox`, `_run`, `_spy`. `write_failure.halts_issuance(exc) -> bool` (`StoreWriteHalt` itself counts as halting). `swallowed(log, tag, exc, msg, *args, level=..., exc_info=...)`.
- Produces (consumed by V263-12 and V263-13):
  - `ScanProgress.posted_before_kill` is filled: the tickers in `ap.posted`, in post order, at the moment a mid-scan check first engages the switch (index Handoff 13). It stays `[]` when the switch engaged before the first post or never engaged.
  - `_early_skip(item, ap) -> bool`.
  - Scan telemetry gains `early_post: {"posted", "held", "end_pass", "fallback"}` (ints) on an early scan only. An `off` scan's telemetry row is unchanged.

**Rules.**
- **Skip early posting** (`_early_skip`, checked first in `_early_item`): when `runstate.is_stop_requested()` is true (the end pass then stops at once, as today); when `getattr(item, "sector", None)` is truthy (spec § Cross-ticker rules: a sector-stamped item goes to the end pass, so `dedup_sector_items` would still see it there; index Handoff 7); or when `len(ap.sink.posted) >= getattr(config, "MAX_ALERTS_PER_SCAN", 10)` (Global Constraints: early posts stop at the cap). A skipped item is appended to `ectx.end_items` untouched. It gets no `Requote` and no `_build_alert` call on the consumer.
- **Error contract** (index Handoff 23). A raise inside `_merge_ticker` or the per-ticker `dedup_scan_items` reaches `EarlyPoster`, which puts the result in `fallback`, and the end pass merges it again in the scan thread. Everything after `ectx.deduped.extend(reps)` is caught in `_early_process`. A halting exception (`write_failure.halts_issuance(exc)`) is re-raised, so the scan halts. Any other exception sends **this ticker's representatives not yet handed to `_early_item` successfully, the failing one included**, to `ectx.end_items`. The tag is `"scan.early_post.item"`, logged at ERROR with `exc_info=True`, message `"Early post failed after the merge for %s; %d item(s) go to the end pass"`. The ticker is therefore never merged twice: its confirmation is not stepped twice and the tally is not counted twice. A rep that failed after its `log_trade` meets `_already_open` in the end pass, as any open ticker does.
  - Shape: keep the merge, dedup and `extend` lines first. Then `try:` `_watch_kill(...)`, `while reps: _early_item(reps[0], ectx); reps.pop(0)`. `except Exception as exc:` re-raise when halting, else `swallowed(...)` and `ectx.end_items.extend(reps)`. The kill check sits inside the `try` because `throttle.set_kill` writes to the database. A non-halting failure there must not let the ticker reach the fallback merge a second time.
  - A merge-step raise that recurs (a bug, not a blip) raises again in the scan thread's merge loop and ends the scan, as a merge raise does today.
- **`_watch_kill(kill, tally, ap)`**: `was = kill.engaged`, then `kill.check(tally.data_quality_failed)`. If `kill.engaged and not was and ap.posted and ap.progress is not None`, it sets `ap.progress.posted_before_kill = list(ap.posted)`. On an `off` scan `ap.posted == {}`, so this is still exactly `kill_watch.check(...)`. The scan-thread call after the fallback merges (V263-11's `_kill_watch_for` line) covers a crossing that only the fallback tickers cause. The spec's "first crosses only at scan end" case therefore lists the same alerts.
- **`_early_telemetry(ectx) -> dict`** returns `{}` when `ectx is None`, else `{"early_post": {"posted": len(ectx.sink.posted), "held": len(ectx.held), "end_pass": len(ectx.end_items), "fallback": ectx.fallback}}`. In `_sync_run_scan`'s `scan_stats` it goes right after `**_rebuild_stats(requotes)`.

- [ ] **Step 1: Append the failing tests** to `tests/scanning/test_early_post_scan.py`

```python
@pytest.mark.parametrize("stop, sector, posted, cap, expected", [
    (False, None, 0, 10, False),
    (True, None, 0, 10, True),                    # a stop request: the end pass stops at once
    (False, "Technology", 0, 10, True),           # sector-stamped: the end pass decides
    (False, None, 2, 2, True),                    # the per-scan cap is reached
    (False, None, 1, 2, False),
])
def test_early_skip_rules(monkeypatch, stop, sector, posted, cap, expected):
    monkeypatch.setattr(runstate, "is_stop_requested", lambda: stop)
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", cap)
    ap = SimpleNamespace(sink=SimpleNamespace(posted=[("embed", None, None, None)] * posted))
    assert scan_run._early_skip(SimpleNamespace(sector=sector), ap) is expected


def test_a_sector_stamped_item_is_built_only_by_the_end_pass(early, outbox, monkeypatch):
    stamped = scan_run._merge_ticker

    def merge(pt, ctx, tally):
        items = stamped(pt, ctx, tally)
        for item in items:
            item.sector = "Technology"
        return items

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    calls = _spy(monkeypatch)
    alerts, _, _ = _run(lambda: None)
    assert [c[1] for c in calls] == [False] and len(alerts) == 1 and outbox["stub"] == []


def test_early_posts_stop_at_the_per_scan_cap(early, outbox, monkeypatch):
    monkeypatch.setattr(config, "MAX_ALERTS_PER_SCAN", 0)
    calls = _spy(monkeypatch)
    alerts, _, _ = _run(lambda: None)
    assert [c[1] for c in calls] == [False] and len(alerts) == 1 and outbox["stub"] == []


def _count_merges(monkeypatch, *, fail_first=False):
    threads, inner = [], scan_run._merge_ticker

    def merge(pt, ctx, tally):
        threads.append(threading.current_thread().name)
        if fail_first and len(threads) == 1:
            raise RuntimeError("merge blew up")
        return inner(pt, ctx, tally)

    monkeypatch.setattr(scan_run, "_merge_ticker", merge)
    return threads


def test_an_error_after_the_merge_sends_the_ticker_to_the_end_pass_once(
        early, outbox, monkeypatch, caplog):
    threads = _count_merges(monkeypatch)
    calls = _spy(monkeypatch, early_raise=RuntimeError("chart blew up"))
    alerts, _, _ = _run(lambda: None)
    assert threads == ["early-post"]                    # merged once, on the consumer
    assert [c[1] for c in calls] == [True, False]       # tried early, built by the end pass
    assert len(alerts) == 1 and outbox["stub"] == []
    assert "Early post failed after the merge for T0" in caplog.text


def test_a_merge_error_falls_back_and_is_merged_in_the_scan_thread(early, outbox, monkeypatch):
    stats = []
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", stats.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    threads = _count_merges(monkeypatch, fail_first=True)
    alerts, _, _ = _run(lambda: None)
    assert threads[0] == "early-post" and len(threads) == 2 and threads[1] != "early-post"
    assert len(alerts) == 1 and outbox["stub"] == []
    assert stats[0]["early_post"] == {"posted": 0, "held": 0, "end_pass": 0, "fallback": 1}


def test_scan_telemetry_counts_the_early_path_only_when_early(early, outbox, monkeypatch):
    stats = []
    monkeypatch.setattr(scan_run.telemetry, "log_scan_telemetry", stats.append)
    monkeypatch.setattr(scan_run.telemetry, "scan_slowdown", lambda: False)
    _run(lambda: None)
    _run(None)                         # T0 is open now; the off run still logs one row
    assert stats[0]["early_post"] == {"posted": 1, "held": 0, "end_pass": 0, "fallback": 0}
    assert "rebuild" in stats[0] and "early_post" not in stats[1]


def test_a_drawdown_kill_engages_before_the_first_early_alert(early, outbox, monkeypatch):
    order = []
    monkeypatch.setattr(scan_run, "_kill_inputs", lambda spy_df: (25.0, 0.0))
    monkeypatch.setattr(throttle, "set_kill",
                        lambda on, reason="manual": order.append("kill") or {})
    real = scan_run._build_alert
    monkeypatch.setattr(scan_run, "_build_alert",
                        lambda item, ap, rq: order.append("build") or real(item, ap, rq))
    progress = scan_run.ScanProgress()
    _run(lambda: None, progress)
    assert order == ["kill", "build"] and progress.posted_before_kill == []


class _Watch:
    def __init__(self, engage_at, engaged=False):
        self.engage_at, self.engaged = engage_at, engaged

    def check(self, failed):
        if failed >= self.engage_at:
            self.engaged = True
            return "21% of universe failed data quality"
        return None


def _pass(posted, progress):
    return SimpleNamespace(posted=posted, progress=progress)


@pytest.mark.parametrize("watch, posted, expected", [
    (_Watch(3), {"AAPL": 72, "MSFT": 65}, ["AAPL", "MSFT"]),   # engages now, after two posts
    (_Watch(3, engaged=True), {"AAPL": 72}, []),             # engaged before them
    (_Watch(3), {}, []),                                     # nothing posted yet
    (_Watch(9), {"AAPL": 72}, []),                           # never engages
])
def test_watch_kill_lists_only_posts_made_before_this_engagement(watch, posted, expected):
    progress = scan_run.ScanProgress()
    scan_run._watch_kill(watch, SimpleNamespace(data_quality_failed=3), _pass(posted, progress))
    assert progress.posted_before_kill == expected


def test_watch_kill_without_progress_never_raises():
    scan_run._watch_kill(_Watch(0), SimpleNamespace(data_quality_failed=1),
                         _pass({"AAPL": 72}, None))
```

V263-11's `test_a_consumer_halt_is_raised_after_the_analysis` keeps pinning the halt rule: a `StoreWriteHalt` from `_build_alert` must pass through the new `except`. `_count_merges` wraps the `early` fixture's one-item `_merge_ticker`. The failing first call raises before it, so the tally and the confirmation are untouched when the scan thread merges again.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py`
Expected: FAIL. `test_early_skip_rules` fails on `AttributeError: module ... has no attribute '_early_skip'`. The sector, cap and post-merge tests fail because the item is built early (`[True]`, or the `RuntimeError` reaches `EarlyPoster` and the ticker is merged twice). The telemetry tests fail on `KeyError: 'early_post'`, and the first `_watch_kill` case fails with `[] != ['AAPL', 'MSFT']`. The drawdown test may already pass.

- [ ] **Step 3: Implement** the Rules in `swingbot/core/scanning/scan_run.py`: `_early_skip`, the skip branch at the top of `_early_item`, the `try`/`except` in `_early_process`, the listing in `_watch_kill`, and `_early_telemetry` with its one `scan_stats` entry. Give `_early_process` one docstring sentence on the error contract (merge-step raises fall back through `EarlyPoster`; later raises are routed here; halts pass through).

- [ ] **Step 4: Run the tests, the swallow ratchet and the scan drivers**

Run: `python scripts/dev/testrun.py file tests/scanning/test_early_post_scan.py tests/scanning/test_early_post.py tests/infra/test_swallowed_ratchet.py tests/scanning/test_scan_rebuild_wiring.py tests/scanning/test_kill_split.py`
Expected: PASS, `0 failed`, `0 xfailed`. If the ratchet counts swallow sites per module, add the new `"scan.early_post.item"` site the way its docstring says (a new site is allowed with a unique tag).

- [ ] **Step 5: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0, with no baseline change. `_early_process`, `_early_item`, `_early_skip` and `_watch_kill` are each under 10, and `_sync_run_scan` is unchanged (one `**` entry adds no branch).

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py tests/scanning/test_early_post_scan.py
git commit -m "feat(v263): route skipped and failed early items to the end pass; pre-kill listing; early telemetry"
```

### Task V263-12: Scheduled-only kwarg, waker, `_scan_and_send`, kill listing, summary counts

**Model:** opus — the only switch between the early and end-of-scan paths sits here, across the async/thread boundary, and a slip makes manual `/scan` or the admin-UI scan post early or breaks the per-scan cap.

**Needs:** V263-4 and V263-4b (`alert_delivery.waker`, `send_then_short(..., cap_used=)`), V263-11 and V263-11b (`early_post_wake`, `ScanProgress.early_alerts/posted_before_kill`). Cross-plan: V260-13 (its `_session_scan_tick` off-loop reads and baseline edit) merged first; carry its edits over. `loops.py` order (index § Parallelisation): V263-2 → V263-12 → V263-18 → V263-19.

**Files:**
- Modify: `swingbot/core/scanning/scan_run.py` — `run_scan` and `_run_scan_in_context` (forward the kwarg; one log suffix)
- Modify: `swingbot/commands/scanning/loops.py` — imports, `_run_scan_posting_partial`, `_session_scan_tick`; new `_scan_and_send`, `_kill_listing_text`, `_post_kill_listing`
- Modify: `tests/commands/test_loops_cooldown.py` — the `send_then_short` kwargs at l.79-80 gain `"cap_used": 0`, and the pin at l.123 moves from `_session_scan_tick` to `_scan_and_send`
- Check, no edit expected: `tests/commands/test_book_status_latch.py:230-235`, `tests/scanning/test_ops_watch.py:307-311`, `tests/infra/test_silent_alerts_channel.py`. Their pinned lines (`check_provider_health`, `post_book_status(channel)`, `_refresh_snapshot_safely`, `f = progress.funnel`) stay in `_session_scan_tick`. Re-point one only if V260-13 moved it.
- Modify: `scripts/dev/complexity_baseline.json` (only if `--update` lowers an entry)
- Create: `tests/commands/test_early_post_loops.py` (`tests/commands/` is already a suite)

**Interfaces:**
- Consumes: `alert_delivery.waker(bot, loop) -> Callable[[], None]` (V263-4b); `send_then_short(destination, base_alerts, *, bot=None, require_confirmation=True, route_by_confidence=False, apply_cooldown=False, cap_used: int = 0) -> list` (V263-4); `_sync_run_scan(..., early_post_wake=None)`, `ScanProgress.early_alerts: list`, `ScanProgress.posted_before_kill: list[str]` (V263-11, V263-11b); `_ops_channel()` (`loops.py:56`).
- Produces (index Contracts, V263-12):
  - `run_scan(horizon_filter="all", require_confirmation=True, bot=None, progress=None, min_confluence=None, *, step_shock=False, early_post_wake=None) -> list` and `_run_scan_in_context(..., step_shock=False, early_post_wake=None)`, which pass it to `_sync_run_scan`.
  - `_run_scan_posting_partial(channel, *, early_post: bool = False, **scan_kwargs) -> list`.
  - `_scan_and_send(channel, progress) -> tuple[list, list]` returns `(early alerts + end-pass alerts, held plans)`.
  - `_kill_listing_text(tickers: list[str]) -> str` and `async _post_kill_listing(tickers: list[str]) -> None`.

**Design.**

- **Scheduled only** (index Handoff 3). `_run_scan_posting_partial` takes `early_post: bool = False` as keyword-only. When it is True, it sets `scan_kwargs["early_post_wake"] = alert_delivery.waker(bot, asyncio.get_running_loop())` before the `try`, with the module's `bot` and the loop the tick runs on. Everything else is unchanged, and the halt re-post stays `_send_alerts(channel, halt.alerts, route_by_confidence=True)`. Early alerts never ride a halt (V263-10 sets `alerts=[]` on a fill halt, and early tuples never join `ap.alerts`), so this re-post cannot post one twice. Add one docstring paragraph: only `_scan_and_send` passes `early_post=True`; whether the scan posts early is `ALERT_EARLY_POST`'s call, read once by the scan. The admin-UI scan (`loops.py:495`), `!check`/`/scan` and the recap call without it and stay on the end-of-scan path.
- **`_scan_and_send(channel, progress)`** takes the two statements out of `_session_scan_tick`, with their comments (v209 shock step, v152 D3 cooldown):

```python
    alerts = await _run_scan_posting_partial(
        channel, early_post=True, require_confirmation=True, bot=bot, progress=progress,
        step_shock=True)
    early = list(progress.early_alerts)
    held = await send_then_short(channel, alerts, bot=bot, require_confirmation=True,
                                 route_by_confidence=True, apply_cooldown=True,
                                 cap_used=len(early))
    await _post_kill_listing(progress.posted_before_kill)
    return early + alerts, held
```

  `cap_used` caps the end-pass alerts at `MAX_ALERTS_PER_SCAN − early` and digests the rest (Global Constraints; index Handoff 11). The returned list feeds the summary, `notices.has_priority` and the "nothing new" branch, so a scan that posted only early alerts posts the summary and never the healthcheck (index Handoff 12). Early alerts the outbox drain holds by cooldown are acknowledged `"held"` (V263-4b) after this function returns. They are not in `held` and are not added to the cooldown note: the drain may still be running when the note posts, and `cooldown.record(plan, "suppressed")` already records each one.
- **`_session_scan_tick`**: the two statements become `alerts, held = await _scan_and_send(channel, progress)`. `await _post_cooldown_note(held)` and everything after it stay as they are. This adds no branch, so the tick's complexity is unchanged.
- **Kill listing** (spec § Kill switch on the early path; index Handoff 13). `_kill_listing_text(tickers)` returns `"⚠️ Kill switch engaged mid-scan. Posted before it engaged, not withdrawn: AAPL, MSFT. Every alert after it carries the kill label."`. `_post_kill_listing(tickers)` follows `_post_cooldown_note`'s shape: an empty list returns before looking up a channel. Otherwise `channel = _ops_channel()` and, when it is not None, `await channel.send(content=_kill_listing_text(tickers))`. The notice is **not silent**: `_ops_channel` must notify. Any exception is one `log.warning("kill switch: could not post the posted-before-kill listing", exc_info=True)` and never raises into the tick. A store-write halt skips the listing (the halt notice posts instead).
- **`scan_run.run_scan` / `_run_scan_in_context`** forward `early_post_wake=early_post_wake` to `_run_scan_in_context` and on to `asyncio.to_thread(_sync_run_scan, ..., step_shock=step_shock, early_post_wake=early_post_wake)`. Add one `run_scan` docstring paragraph: v263, only the scheduled tick passes a waker. The "Scan finished" log gains `early_bit = f" (+{len(progress.early_alerts)} posted early)" if progress is not None and progress.early_alerts else ""` after `stopped_bit`. It is empty on every `off` scan.
- Imports in `loops.py`: `alert_delivery` added to the `from . import (...)` line. `alert_delivery` imports `lifecycle_delivery` only inside the waker (V263-4b), so this adds no cycle.

- [ ] **Step 1: Write the failing tests** in `tests/commands/test_early_post_loops.py`

```python
"""v263 V263-12: only the scheduled tick hands the scan a waker; early alerts
count against the per-scan cap and in the summary; the pre-kill listing."""
import asyncio
import contextlib
import inspect
import logging
import types

from swingbot.commands.scanning import loops as loops_mod, presence
from swingbot.core.scanning import engine as scan_engine, scan_run
from tests.commands.test_loops_cooldown import FakeChannel, _scan_tick_env

END = (types.SimpleNamespace(title="AAPL setup", footer=None), None, None, None)
EARLY = (types.SimpleNamespace(title="MSFT setup", footer=None), None, None, None)


def _env(monkeypatch, *, early=(), before_kill=(), funnel=None, returns=(END,)):
    seen = {"scan": [], "send": [], "listing": [], "wakers": []}

    async def fake_run_scan(**kwargs):
        seen["scan"].append(dict(kwargs, loop=asyncio.get_running_loop()))
        progress = kwargs.get("progress")
        if progress is not None:
            progress.early_alerts.extend(early)
            progress.posted_before_kill = list(before_kill)
            progress.funnel = funnel
        return list(returns)

    async def fake_send(channel, alerts, **kwargs):
        seen["send"].append((list(alerts), kwargs))
        return ["held-plan"]

    async def fake_listing(tickers):
        seen["listing"].append(list(tickers))

    _scan_tick_env(monkeypatch, fake_send)
    monkeypatch.setattr(scan_engine, "run_scan", fake_run_scan, raising=False)
    monkeypatch.setattr(loops_mod.alert_delivery, "waker",
                        lambda bot, loop: seen["wakers"].append((bot, loop)) or "WAKE")
    monkeypatch.setattr(loops_mod, "_post_kill_listing", fake_listing)
    return seen


def test_the_scheduled_tick_hands_the_scan_a_waker_on_its_own_loop(monkeypatch):
    seen = _env(monkeypatch)
    asyncio.run(loops_mod._session_scan_tick())
    scan = seen["scan"][0]
    assert scan["early_post_wake"] == "WAKE" and scan["step_shock"] is True
    assert seen["wakers"] == [(loops_mod.bot, scan["loop"])]


def test_every_other_caller_scans_without_a_waker(monkeypatch):
    seen = _env(monkeypatch)
    asyncio.run(loops_mod._run_scan_posting_partial("chan", require_confirmation=False))
    assert "early_post_wake" not in seen["scan"][0] and seen["wakers"] == []
    source = inspect.getsource(loops_mod)
    assert source.count("early_post=True") == 1
    assert "early_post=True" in inspect.getsource(loops_mod._scan_and_send)


def test_early_alerts_count_against_the_cap_and_join_the_summary(monkeypatch):
    seen = _env(monkeypatch, early=(EARLY, EARLY))
    progress = scan_engine.ScanProgress()
    out = asyncio.run(loops_mod._scan_and_send("chan", progress))
    assert out == ([EARLY, EARLY, END], ["held-plan"])
    alerts, kwargs = seen["send"][0]
    assert alerts == [END] and kwargs["cap_used"] == 2 and kwargs["apply_cooldown"] is True


def test_the_posted_before_kill_tickers_are_listed(monkeypatch):
    seen = _env(monkeypatch, before_kill=("AAPL", "MSFT"))
    asyncio.run(loops_mod._scan_and_send("chan", scan_engine.ScanProgress()))
    assert seen["listing"] == [["AAPL", "MSFT"]]


def test_an_early_only_scan_posts_the_summary_and_no_healthcheck(monkeypatch):
    healthchecks = []
    _env(monkeypatch, early=(EARLY,), returns=(), funnel={"tickers": 1, "scenarios_found": 1})

    async def record_healthcheck(channel, text):
        healthchecks.append(text)

    monkeypatch.setattr(presence, "_post_healthcheck", record_healthcheck, raising=False)
    summaries = []
    monkeypatch.setattr(loops_mod.notices, "scan_gap_note", lambda f: "")
    monkeypatch.setattr(loops_mod.notices, "scan_summary_embed",
                        lambda now, f, n, gap, prio: summaries.append(n) or "summary")
    monkeypatch.setattr(loops_mod.ui, "push_kwargs", lambda e: {"content": e})
    asyncio.run(loops_mod._session_scan_tick())
    assert summaries == [1] and healthchecks == []


def test_the_kill_listing_is_one_notifying_ops_line(monkeypatch):
    chan = FakeChannel()
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: chan)
    asyncio.run(loops_mod._post_kill_listing(["AAPL", "MSFT"]))
    assert chan.sent == [{"content": loops_mod._kill_listing_text(["AAPL", "MSFT"])}]
    assert "AAPL, MSFT" in chan.sent[0]["content"] and "not withdrawn" in chan.sent[0]["content"]


def test_no_tickers_post_no_listing(monkeypatch):
    looked_up = []
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: looked_up.append(1))
    asyncio.run(loops_mod._post_kill_listing([]))
    assert looked_up == []


def test_a_failing_listing_warns_and_never_raises(monkeypatch, caplog):
    monkeypatch.setattr(loops_mod, "_ops_channel", lambda: FakeChannel(fail=True))
    with caplog.at_level(logging.WARNING):
        asyncio.run(loops_mod._post_kill_listing(["AAPL"]))
    assert any("posted-before-kill listing" in r.getMessage() for r in caplog.records)


def test_run_scan_forwards_the_wake_to_the_scan_thread(monkeypatch):
    got = []

    def fake_sync(horizon, require_confirmation, progress, min_confluence, *,
                  step_shock=False, early_post_wake=None):
        got.append(early_post_wake)
        return [], [], []

    monkeypatch.setattr(scan_run, "_sync_run_scan", fake_sync)
    monkeypatch.setattr(scan_run.runstate, "_mark_running", lambda running: None)
    monkeypatch.setattr(scan_run.runstate, "_clear_stop", lambda: None)
    monkeypatch.setattr(scan_run.progress_store, "publishing",
                        lambda progress: contextlib.nullcontext())
    wake = object()
    asyncio.run(scan_run.run_scan(early_post_wake=wake))
    asyncio.run(scan_run.run_scan())
    assert got == [wake, None]
```

`_scan_tick_env` (from `test_loops_cooldown.py`) already stubs the channel, the session gates, presence and the snapshot refresh. `_env` then replaces its `run_scan` with a recording one. If `runstate` or `progress_store` is not a module attribute of `scan_run` under those names, patch the names `_run_scan_in_context` actually calls.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python scripts/dev/testrun.py file tests/commands/test_early_post_loops.py`
Expected: FAIL. The waker and cap tests fail on `AttributeError` for `loops_mod.alert_delivery`, `_scan_and_send` or `_post_kill_listing`, and the forwarding test fails with `TypeError: run_scan() got an unexpected keyword argument 'early_post_wake'`.

- [ ] **Step 3: Implement** the Design in `scan_run.py` (forwarding and log suffix) and `loops.py` (`_run_scan_posting_partial`, `_scan_and_send`, `_kill_listing_text`, `_post_kill_listing`, the one-line change in `_session_scan_tick`). In `tests/commands/test_loops_cooldown.py`, change the expected kwargs at l.79-80 to `{"bot": loops_mod.bot, "require_confirmation": True, "route_by_confidence": True, "apply_cooldown": True, "cap_used": 0}` and l.123 to `assert "apply_cooldown=True" in inspect.getsource(loops_mod._scan_and_send)`.

- [ ] **Step 4: Run the new tests and every test that drives or pins the tick**

Run: `python scripts/dev/testrun.py file tests/commands/test_early_post_loops.py tests/commands/test_loops_cooldown.py tests/commands/test_book_status_latch.py tests/commands/test_store_write_halt.py tests/infra/test_silent_alerts_channel.py tests/scanning/test_ops_watch.py tests/scanning/test_heartbeat_outcome.py tests/commands/test_send_alerts_cooldown.py`
Expected: PASS, `0 failed`, `0 xfailed`.

- [ ] **Step 5: Complexity**

Run: `python scripts/dev/complexity_gate.py`
Expected: exit 0. `_session_scan_tick` is at or below its baseline (it gained no branch), and `_scan_and_send`, `_post_kill_listing` and `_run_scan_posting_partial` are each under 5. Only if the gate reports an entry now lower, run `python scripts/dev/complexity_gate.py --update` and keep the downward diff.

- [ ] **Step 6: Commit**

```bash
git add swingbot/core/scanning/scan_run.py swingbot/commands/scanning/loops.py tests/commands/test_early_post_loops.py tests/commands/test_loops_cooldown.py scripts/dev/complexity_baseline.json
git commit -m "feat(v263): scheduled tick posts early -- waker, cap credit, summary count, kill listing"
```

