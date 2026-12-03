# v262 — Async fetch path and quote freshness, part 6b: release, switch and sync deletion

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-02-v262-async-fetch-and-quote-freshness-design.md](../specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md) § Rollout, § Switch and shadow soak, § Refresh budget and rate-limit headroom, § Error handling, § Results
**Index:** [2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md](2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md) — Goal, Global Constraints, Contracts, Parallelisation and Handoff live there and bind every task below.

Split from part 6 for the 1500-line cap. V262-25 is the production step: the
`shadow` switch, the soak readback, the switch to `on` through `mirror-prod`,
goals 1-2, the refresher check and the watchlist steps toward 150 tickers.
After 10 clean weekday sessions on `on`, one release deletes what the soak
needed: V262-26 removes every shadow artifact and the `shadow` mode, and V262-26b
removes the scan's sync Alpaca branches. After that release only the previous
image rolls back.

---

# Phase 6b: Release, switch and sync deletion

### Task V262-25: Soak readback, switch `on` via mirror-prod, goals 1-2, refresher retune, watchlist steps

**Model:** opus — production changes in sequence over weeks, each gated on a measured verdict and the partner's confirmation; a wrong read switches a live trading bot onto an unproven path.

**Gate:** needs V262-24 merged, the whole plan on `main`, pushed, the CI pipeline green and the release deployed (check: `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python -c 'import httpx, h2; print(httpx.__version__)'"` prints `0.28.1`). Every production change below goes through the `mirror-prod` skill, and each one is confirmed by the partner with `AskUserQuestion` first (one question, recommended option first). Read-only production commands need no confirmation (standing permission).

**Files:**
- Modify: `docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md` (`## Results`: soak verdict, switch, goals 1-2, refresher, watchlist steps)
- Modify: `.env.example` (a comment above `MARKETDATA_ASYNC=off`; the documented default stays `off`)
- Modify: `docs/deploy/DEPLOY_HETZNER.md` (the v262 rollout table, written by V262-24: production value and timestamps)
- Modify: `docs/superpowers/plans/2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md` (`## Handoff`: the resume line)

**Interfaces:**
- Consumes: `scripts/reports/async_shadow_report.py` (`--since`, `--json`; exit 0 switch / 1 extend / 2 fail, V262-14); `scripts/reports/alpaca_headroom.py` (`--days`, V262-23); v261's `scripts/ops/events_report.py` (`--days`; `freshness.age_s_p95`, `budget_failed_open`, V261-15/16); `scripts/ops/env_set.py <KEY> <value>`; the telemetry row (`data/scan_telemetry.jsonl`: `at`, `duration_s`, `tickers`, `alerts`, `phases_s`, `rebuild.stale_refetches`, `rebuild.stale_after`, `async_diffs`); `data.get_quote_batch(tickers, *, asker, max_age_s=None)`; `data_store.load_normalized_file(path, label)`.
- Produces: production `MARKETDATA_ASYNC=on`; the Results rows V262-26 waits on (10 clean weekday sessions on `on`).

**Design notes:**
- **Resume line.** This task spans weeks. After each phase, replace the index's `## Handoff` resume line (add it at the end of `## Handoff` the first time) with `V262-25: <phase done> at <UTC timestamp>; next: <phase> due <date>`, and commit it on `main` with the Results edit. A later session starts at the phase that line names.
- **Thresholds are the spec's.** The soak criteria and the step abort rule are never relaxed or re-run with a smaller `N` (`backtest-methodology.md`); `EXTEND` means keep soaking.
- **Goal 2 without shadow.** Goals are measured only on `on` sessions, so no tier-5 shadow request is in the counts.

- [ ] **Step 1: Phase A — set `shadow`** (production change)

Ask the partner (`AskUserQuestion`): "Set MARKETDATA_ASYNC=shadow on production now?" — options: "Yes, set shadow now (recommended)", "Not yet". On yes, invoke `mirror-prod`, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py MARKETDATA_ASYNC shadow && docker compose kill -s HUP bot"
```

Read back after the next scan (read-only): the last telemetry row carries `async_diffs`, and no refusal was logged:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && tail -n 1 data/scan_telemetry.jsonl | grep -c async_diffs; grep -c 'MARKETDATA_ASYNC=shadow refused' logs/bot.log"
```

Expected: `1` then `0`. Mirror: in `docs/deploy/DEPLOY_HETZNER.md`'s v262 table set the row to `` | `MARKETDATA_ASYNC` | `shadow` | <UTC timestamp> (V262-25 phase A) | ``. Write the resume line (next: phase B, due after 5 full weekday sessions). Commit:

```bash
git add docs/deploy/DEPLOY_HETZNER.md docs/superpowers/plans/2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md
git commit -m "ops(v262): MARKETDATA_ASYNC=shadow on production (V262-25 phase A)"
```

- [ ] **Step 2: Phase B — soak readback** (read-only, after 5 full weekday sessions)

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/async_shadow_report.py --since <first full ET session, YYYY-MM-DD>" > "$SCRATCH/v262_soak.txt"; echo "exit $?"
```

Paste the report under `## Results` as `### Shadow soak (V262-25, <date>)` in a `text` fence. Then:
- `SWITCH` (exit 0): go to Step 3.
- `EXTEND` (exit 1): keep soaking; update the resume line with the next readback date (one more full session at least); stop here for now.
- `FAIL` (exit 2): do not switch. Leave `shadow` on, record the `examples` rows under the report, run `superpowers:systematic-debugging` on the first diff, and report to the partner; a fix is its own task, after which the count restarts with `--since`.

- [ ] **Step 3: Phase C — switch `on`** (production change)

Ask the partner: "The soak says SWITCH (<sessions> sessions, <n> frame pairs, <m> price pairs, 0 diffs). Switch MARKETDATA_ASYNC to on?" — options: "Yes, switch on now (recommended)", "Keep shadow longer". On yes, invoke `mirror-prod`, then:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && python3 scripts/ops/env_set.py MARKETDATA_ASYNC on && docker compose kill -s HUP bot"
```

Read back after the next scan: no `async_diffs` key, no new error lines from the market-data loop, phases present:

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && tail -n 1 data/scan_telemetry.jsonl | grep -c async_diffs; tail -n 1 data/scan_telemetry.jsonl | grep -o '\"phases_s\": {[^}]*}'; grep -c 'marketdata.md_loop' logs/bot.log"
```

Expected: `0`, the phase timings, and an unchanged md_loop count from before the switch (note it first). Rollback, if a scan fails or the count grows: `python3 scripts/ops/env_set.py MARKETDATA_ASYNC off` plus `docker compose kill -s HUP bot`, record why, and report.

Mirror: the DEPLOY table row becomes `` | `MARKETDATA_ASYNC` | `on` | <UTC timestamp> (V262-25 phase C; shadow from <phase A timestamp>) | ``. In `.env.example`, directly above `MARKETDATA_ASYNC=off`, add the comment line `# Production runs on since <date> (V262-25); a fresh install starts off, then shadow, then on (docs/deploy/DEPLOY_HETZNER.md).`

Record `### Switch (V262-25)` in Results (timestamp, soak totals). Update the resume line (next: phase D, due after 5 weekday sessions on `on`). Commit:

```bash
git add .env.example docs/deploy/DEPLOY_HETZNER.md docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md docs/superpowers/plans/2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md
git commit -m "ops(v262): MARKETDATA_ASYNC=on on production after a clean shadow soak (V262-25 phase C)"
```

- [ ] **Step 4: Phase D — goals 1-2 at 92 tickers and the refresher** (read-only, after 5 weekday sessions on `on`)

Save this readout as `$SCRATCH/v262_readout.py` (scratch only, never committed):

```python
"""v262 V262-25 readout over data/scan_telemetry.jsonl since argv[1] (ISO UTC)."""
import json
import sys
from datetime import datetime


def pct(values, q):
    xs = sorted(v for v in values if v is not None)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 1) if xs else None


since = datetime.fromisoformat(sys.argv[1])
rows = []
with open("data/scan_telemetry.jsonl", encoding="utf-8") as fh:
    for line in fh:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if "duration_s" in row and datetime.fromisoformat(row["at"]) >= since:
            rows.append(row)
phases = [row.get("phases_s") or {} for row in rows]
three = [sum(p.get(k) or 0.0 for k in ("crawl", "live_prices", "enrichment")) for p in phases]
rebuild = [row.get("rebuild") or {} for row in rows]
alerts = sum(row.get("alerts") or 0 for row in rows)
days = len({row["at"][:10] for row in rows})
print(json.dumps({
    "scans": len(rows), "days": days, "tickers_max": max((row["tickers"] for row in rows), default=None),
    "duration_p50": pct([row["duration_s"] for row in rows], 0.5),
    "duration_p90": pct([row["duration_s"] for row in rows], 0.9),
    "three_phase_p50": pct(three, 0.5), "three_phase_p90": pct(three, 0.9),
    **{f"{k}_p50": pct([p.get(k) for p in phases], 0.5) for k in ("crawl", "live_prices", "enrichment")},
    "alerts": alerts, "alerts_per_day": round(alerts / days, 1) if days else None,
    "stale_refetches": sum(b.get("stale_refetches") or 0 for b in rebuild),
    "stale_after": sum(b.get("stale_after") or 0 for b in rebuild),
}, indent=2))
```

Run (read-only):

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <phase C timestamp>" < "$SCRATCH/v262_readout.py" > "$SCRATCH/v262_goals.json"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/reports/alpaca_headroom.py --days 5" > "$SCRATCH/v262_headroom_on.md"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python scripts/ops/events_report.py --days 5" > "$SCRATCH/v262_events.txt"
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot/logs && grep -h 'market_data_refresh: hit its' bot.log* refresher.log* 2>/dev/null | cut -c1-10 | sort | uniq -c"
```

Record `### Goals at 92 tickers (V262-25, <date>)` in Results: `three_phase_p50`/`p90` and the three phase p50s (Goal 1's target, 60 s, applies at 150 tickers; at 92 this is the baseline the steps scale from), the headroom table on `on` with `within_goal` and the measured peak (Goal 2: at most 100 calls/min), `budget_failed_open` from the events report (Goal 2: 0), and the quote age p95. The last command counts refresher budget overruns per day (11 in 6 days before v262).

Refresher retune (spec § Refresh budget and rate-limit headroom): the code has no refresher batch-size setting; its knob is `MARKET_DATA_REFRESH_BUDGET_SECONDS` (default 120). If overruns persist on 2 or more of the 5 days, ask the partner: "market_data_refresh still hits its time budget (<n> times in 5 days). Raise MARKET_DATA_REFRESH_BUDGET_SECONDS from <current> to <current + 60>?" — options: "Raise it (recommended)", "Leave it and record". A raise goes through `mirror-prod` (`env_set.py` plus `docker compose restart refresher bot`; the `.env` change is mirrored into `docs/deploy/DEPLOY_HETZNER.md`'s v262 table as a new row). Record the count and the decision either way. Commit Results (and DEPLOY if changed) with the resume line (next: phase E):

```bash
git add docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md docs/deploy/DEPLOY_HETZNER.md docs/superpowers/plans/2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md
git commit -m "docs(v262): goals 1-2 at 92 tickers on the async path, refresher check (V262-25 phase D)"
```

- [ ] **Step 5: Phase E — watchlist steps toward 150** (the partner's list; this task records)

Ask the partner for each step: "Grow the watchlist by the next step?" — options: "Add 20 tickers (recommended)", "Add 10 tickers", "Stop at the current list". The partner names the tickers and edits the watchlist (admin UI or `!watchlist`). For the added names, save as `$SCRATCH/v262_added.py` and run during a regular session:

```python
"""v262 V262-25: 20-day median dollar volume and current spread of the added names (argv[1], comma list)."""
import json
import statistics
import sys

from swingbot.core.marketdata import data_store
from swingbot.core.marketdata.data import get_quote_batch
from swingbot.core.marketdata.shared.kinds import Asker

names = [t.strip().upper() for t in sys.argv[1].split(",") if t.strip()]
out = {}
for t in names:
    df = data_store.load_normalized_file(f"market_data/daily_alpaca/{t}.csv", label=t)
    out[t] = {"dollar_volume_20d": None if df is None else round(float((df["Close"] * df["Volume"]).tail(20).median()))}
for t, q in get_quote_batch(names, asker=Asker.ADMIN_PAGE, max_age_s=0).items():
    if q is not None and q.bid and q.ask and q.ask >= q.bid > 0:
        out.setdefault(t, {})["spread_bps"] = round((q.ask - q.bid) / ((q.ask + q.bid) / 2) * 1e4, 1)
dv = [v["dollar_volume_20d"] for v in out.values() if v.get("dollar_volume_20d")]
sp = [v["spread_bps"] for v in out.values() if v.get("spread_bps") is not None]
print(json.dumps({"names": out, "median_dollar_volume": statistics.median(dv) if dv else None,
                  "median_spread_bps": statistics.median(sp) if sp else None}, indent=2))
```

```bash
bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && docker compose exec -T bot python - <comma list>" < "$SCRATCH/v262_added.py"
```

After at least 3 weekday sessions on the new list, rerun the readout (Step 4's first and third commands, `--days 3`, since the step's start) and add one row to a `### Watchlist steps (V262-25)` table in Results:

```markdown
| Step | Start (UTC) | Tickers | Scan p50 / p90 (s) | 3-phase p50 (s) | Quote age p95 (s) | Refetches per alert | Stale-labelled share (upper bound) | Alerts/day | Added: median $ vol / spread (bps) | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
```

Refetches per alert is `stale_refetches / alerts`; the stale-labelled share is `stale_after / alerts` (an upper bound: a refetched ticker still stale). **Abort the step** (ask the partner to revert to the previous list, then record `aborted`) if scan p90 is above 300 s, in-session quote age p95 is above 60 s, or the stale share is above 20 %. Otherwise record `kept` and repeat the step question. The phase ends at about 150 tickers or when the partner stops; record Goal 1 (`three_phase_p50` at most 60 s at the largest kept list) as met or not met, update the resume line (`V262-25: done <date>; V262-26 due after 10 clean weekday sessions on on, counted from <phase C date>`), and commit:

```bash
git add docs/superpowers/specs/2026-12-02-v262-async-fetch-and-quote-freshness-design.md docs/superpowers/plans/2026-12-03-v262-async-fetch-and-quote-freshness_0-index.md
git commit -m "docs(v262): watchlist steps and goal 1 at <n> tickers (V262-25 phase E)"
```

A "clean" weekday session on `on`, for V262-26: no `md_loop` sync fallback, no scan above 300 s, and no rollback to `off`.

### Task V262-26: Delete the shadow artifacts: comparator, report, log, `async_diffs`, the `shadow` mode

**Model:** opus — deletes code spread over five modules and three test files in one release; a missed caller breaks every scan, and the deletion removes the soak's evidence trail on purpose.

**Gate:** V262-25 is done and the spec's `## Results` record at least 10 clean weekday sessions on `on` (no `md_loop` sync fallback, no scan above 300 s, no rollback to `off`), counted from the phase C switch; the index `## Handoff` resume line names this task. Ask the partner first (`AskUserQuestion`): "10 clean weekday sessions on MARKETDATA_ASYNC=on are recorded. Start the release that deletes the shadow artifacts and the sync scan branches (rollback afterwards is the previous image only)?" — options: "Yes, start the deletion release (recommended)", "Wait longer". V262-26 and V262-26b ship in the same release.

**Files:**
- Delete: `swingbot/core/scanning/async_shadow.py`, `scripts/reports/async_shadow_report.py`, `tests/scanning/test_async_shadow.py`, `tests/scanning/test_shadow_wiring.py`, `tests/reports/test_async_shadow_report.py`
- Modify: `swingbot/core/scanning/fetch_async.py` (the shadow section V262-13/13b appended; `shadow_on`)
- Modify: `swingbot/core/scanning/fetch.py` (`_shadow_points` and the hand-over in `_fetch_live_prices`, V262-13b)
- Modify: `swingbot/core/scanning/scan_run.py` (`crawl_at`, `shadow_crawl`, `shadow_telemetry`, V262-13b)
- Modify: `swingbot/config.py` (`MARKETDATA_ASYNC` options and help; `_MODE_VALUES`)
- Modify: `swingbot/core/marketdata/async_mode.py` (`MODES`, docstring)
- Modify: `.env.example` (the v262 comment above `MARKETDATA_ASYNC=off`)
- Modify: `tests/test_config_v262_keys.py`, `tests/marketdata/test_async_mode.py`, `tests/scanning/test_fetch_async.py`
- Modify: `docs/claude/architecture.md`, `docs/claude/known-traps.md`, `docs/deploy/DEPLOY_HETZNER.md` (the v262 text V262-24 wrote)

**Interfaces:**
- Consumes: the shadow names V262-12..V262-14 created (index Parallelisation lists them): `async_shadow.*`, `fetch_async.shadow_on`, `shadow_quotes`, `shadow_frames`, `shadow_telemetry`, `reset_shadow`, `shadow_crawl`, `_tally`, `_COMPARABLE`, `_record`, `_logged`, `_submit`, `_guarded`, `_shadow_point`, `_quote_rows`, `_frame_sources`, `_frame_jobs`, `_shadow_bars`, `_frame_rows`, `_cold_row`, `_cold_lock`, `_cold_state`, `_spawn_cold`, `_cold_sample`, `_claim_cold_sample`; `fetch._shadow_points`.
- Produces: `MARKETDATA_ASYNC` choices `off|on` (`async_mode.MODES = ("off", "on")`); a leftover `shadow` in an `.env` falls back to `off` through `config._cast_mode`'s existing warning. `fetch_async.async_on()` stays (v263's monitor path gates on it). `Asker.SCAN_SHADOW` stays in `kinds.py` (a tier entry with no caller; removing it would reshape the D9 counter tables for nothing).

**Design notes:**
- Shadow goes first, so the `off`/`on` paths are untouched while it is removed; V262-26b then deletes the sync branches.
- `scan_run.py` loses its `fetch_async` import with the two hooks (no other `scan_run` line uses it); check with `git grep -n "fetch_async" -- swingbot/core/scanning/scan_run.py` after the edit (no hit).
- The rotating log on production (`logs/async_shadow.jsonl*`) is removed after this release is live (Step 7).

- [ ] **Step 1: Update the tests that name the shadow mode**

`tests/test_config_v262_keys.py`: in `V262_FIELDS`, `"MARKETDATA_ASYNC"`'s options become `["off", "on"]`; replace `test_async_mode_is_a_validated_mode_select` with:

```python
def test_async_mode_is_a_validated_mode_select():
    assert config._MODE_VALUES["MARKETDATA_ASYNC"] == ("off", "on")
    field = _field("MARKETDATA_ASYNC")
    assert config._cast_mode(field, "ON") == "on"
    assert config._cast_mode(field, "shadow") == "off"      # V262-26: the soak mode is gone
    assert config._cast_mode(field, "bogus") == "off"
```

`tests/marketdata/test_async_mode.py`: `test_layer_on_passes_the_mode_through` parametrizes `["off", "on"]`; `test_layer_not_on_refuses_with_one_error` parametrizes `mode` over `["on"]`; in `test_mode_is_read_at_call_time` both `"shadow"` become `"on"`. Append:

```python
def test_the_retired_shadow_mode_is_off(monkeypatch, caplog):
    monkeypatch.setattr(config, "MARKETDATA_ASYNC", "shadow")
    with caplog.at_level(logging.ERROR, logger=async_mode.log.name):
        assert async_mode.effective_mode() == "off"
    assert caplog.records == []
```

`tests/scanning/test_fetch_async.py`: replace the parametrized `test_async_on_and_shadow_on_follow_the_effective_mode` with:

```python
@pytest.mark.parametrize("value,layer,on", [
    ("off", "on", False), ("on", "on", True), ("shadow", "on", False), ("on", "off", False)])
def test_async_on_follows_the_effective_mode(mode, value, layer, on):
    mode(value, layer)
    assert fetch_async.async_on() is on


def test_the_shadow_section_is_gone():
    for name in ("shadow_on", "shadow_quotes", "shadow_frames", "shadow_telemetry",
                 "reset_shadow", "shadow_crawl"):
        assert not hasattr(fetch_async, name), name
    from swingbot.core.scanning import fetch, scan_run
    assert not hasattr(fetch, "_shadow_points")
    src = inspect.getsource(scan_run._sync_run_scan)
    assert "shadow_crawl" not in src and "fetch_async.shadow_telemetry" not in src   # v245's _shadow_telemetry stays
```

(add `import inspect` to its imports if V262-9b's edit did not).

- [ ] **Step 2: Run them to verify they fail**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/test_config_v262_keys.py` — Expected: FAIL (`("off", "shadow", "on") != ("off", "on")`).
- `python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py` — Expected: FAIL (`test_the_retired_shadow_mode_is_off`: `'shadow' != 'off'`).
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: FAIL (`test_the_shadow_section_is_gone`: `shadow_on`).

- [ ] **Step 3: Delete the shadow modules and their tests**

```bash
git rm swingbot/core/scanning/async_shadow.py scripts/reports/async_shadow_report.py tests/scanning/test_async_shadow.py tests/scanning/test_shadow_wiring.py tests/reports/test_async_shadow_report.py
```

- [ ] **Step 4: Remove the shadow code from the scan modules**

`swingbot/core/scanning/fetch_async.py`:
1. Delete `shadow_on()` (V262-9) and everything V262-13 and V262-13b appended: from the line `#: Counts since the last scan telemetry row; drained by shadow_telemetry().` (with `_tally`) to the end of the module, i.e. every name listed under **Consumes** above.
2. Imports: delete `from swingbot.core.scanning import async_shadow`; `from swingbot.core.marketdata.providers.alpaca_provider import ROWS_PER_PAGE, symbols_per_request` becomes `... import ROWS_PER_PAGE`; delete `import threading`, and `datetime`/`timezone` from the datetime import, each only when `git grep -n "threading\.\|datetime\|timezone" -- swingbot/core/scanning/fetch_async.py` shows no remaining use.
3. The module docstring loses its shadow sentences (if any); `async_on()`'s docstring stays.

`swingbot/core/scanning/fetch.py`:
1. `from . import async_shadow, fetch_async, runstate` becomes `from . import fetch_async, runstate`.
2. Delete `_shadow_points`.
3. In `_fetch_live_prices`: delete `points: dict = {}`, the `points.update(_shadow_points(result, sources, times))` line and the `fetch_async.shadow_quotes(points)   # v262: no-op unless shadow` line; drop the docstring sentence that starts `v262: in MARKETDATA_ASYNC=shadow`.

`swingbot/core/scanning/scan_run.py`:
1. In `_sync_run_scan`, the three crawl lines become the original one:

```python
    fresh_data = fetch._crawl_latest_data(tickers, progress)
```

2. Delete `            **fetch_async.shadow_telemetry(),   # v262: async_diffs, shadow mode only` from the `scan_stats` literal.
3. Remove `fetch_async` from the `from . import (...)` block:

```python
from . import (analyze, dedup, fetch, lane_overlap, progress_store, regime_scan,
               rejection_recorder, runstate, shock_scan, short_funnel, strategy_pass, telemetry)
```

(keep any name another task added to that block since; only `fetch_async` goes).

- [ ] **Step 5: Retire the `shadow` choice**

`swingbot/config.py`: in `Field("MARKETDATA_ASYNC", ...)` set `options=["off", "on"]` and replace its `help` with:

```python
          help="v262. 'off' = the stop monitor and live-price loop keep their spawned "
               "worker processes (v263 moves them under 'on'). The scan always uses the "
               "async path since V262-26b. 'on' needs MARKETDATA_LAYER=on (the shared "
               "budget); otherwise it logs an ERROR and runs 'off'. The v262 soak mode "
               "'shadow' was retired by V262-26 and reads as 'off'."),
```

In `_MODE_VALUES`, `"MARKETDATA_ASYNC": ("off", "shadow", "on"),` becomes `"MARKETDATA_ASYNC": ("off", "on"),`.

`swingbot/core/marketdata/async_mode.py`: `MODES = ("off", "shadow", "on")` becomes `MODES = ("off", "on")`; the docstring's first paragraph becomes: "`on` puts async Alpaca requests on the network; each must take a token from the shared Postgres budget first, and that budget is enforced only with MARKETDATA_LAYER=on (budget.py: `take` answers True otherwise). So a non-`on` layer refuses it: one ERROR per (mode, layer) pair, then `off`. `shadow` (the v262 soak) was retired by V262-26 and reads as `off`."

`.env.example`: the two comment lines above `MARKETDATA_ASYNC=off` become `# off = the stop monitor and live-price loop keep spawned workers; on = they move to the market-data loop (v263).` and `# The scan always fetches on the async path (V262-26b). on needs MARKETDATA_LAYER=on.` (two lines, in that order).

(keep the `# --- v262 ...` header line and the V262-25 production comment).

- [ ] **Step 6: Update the docs V262-24 wrote**

- `docs/claude/architecture.md`, the **Async scan fetches (v262)** paragraph: delete the sentence that starts `` `shadow` (soak only) serves the scan``, and change `two restarts in one scan switch the rest of that scan to the sync path (\`md_loop.sync_fallback()\`)` to `two restarts in one scan are counted in \`md_loop.stats()\`; there is no sync path to fall back to since V262-26b`.
- `docs/claude/known-traps.md` § Async market-data path (v262): change the second bullet to `- **\`on\` needs \`MARKETDATA_LAYER=on\`.** Otherwise \`async_mode.effective_mode()\` logs an ERROR and answers \`off\` (the shared budget is only enforced with the layer on). A leftover \`shadow\` reads as \`off\`.` and delete the **Shadow requests bypass the cache and spend tier 5.** bullet.
- `docs/deploy/DEPLOY_HETZNER.md` § v262 async market-data rollout: add below the table: `Shadow retired and sync scan branches deleted in the V262-26/26b release (<date>); the soak verdict stays in the spec's Results. Rollback is the previous image only.`

- [ ] **Step 7: After the release is live — remove the shadow log on production** (production change)

Ask the partner: "Delete logs/async_shadow.jsonl and its rotated copies on production (the soak verdict is already in the spec's Results)?" — options: "Yes, delete them (recommended)", "Keep them". On yes, invoke `mirror-prod`, then `bash scripts/ops/ssh-hetzner.sh "cd /opt/swing-bot && rm -f logs/async_shadow.jsonl logs/async_shadow.jsonl.1 logs/async_shadow.jsonl.2 logs/async_shadow.jsonl.3 && ls logs | grep -c async_shadow"` — Expected: `0`. Record it in the DEPLOY sentence from Step 6 (`log removed <date>`), committed with V262-26b's docs or on its own.

- [ ] **Step 8: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/test_config_v262_keys.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/marketdata/test_async_mode.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py` — Expected: PASS (the hand-over is gone, the chunks are unchanged).
- `python scripts/dev/testrun.py file tests/scanning/test_scan_events.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/infra/test_env_example_sync.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/dev/test_suites.py` — Expected: PASS (`tests/reports/` still holds `test_alpaca_headroom.py`).
- `python scripts/dev/testrun.py file tests/infra/test_swallowed_ratchet.py` — Expected: PASS.
- `git grep -n "async_shadow\|shadow_telemetry\|shadow_crawl\|_shadow_points\|async_diffs" -- swingbot scripts tests` — Expected: no hit.
- `python scripts/dev/complexity_gate.py` — Expected: `_sync_run_scan` and `_fetch_live_prices` at or below their baselines.

- [ ] **Step 9: Commit**

```bash
git add -A swingbot/core/scanning/fetch_async.py swingbot/core/scanning/fetch.py swingbot/core/scanning/scan_run.py swingbot/config.py swingbot/core/marketdata/async_mode.py .env.example tests/test_config_v262_keys.py tests/marketdata/test_async_mode.py tests/scanning/test_fetch_async.py docs/claude/architecture.md docs/claude/known-traps.md docs/deploy/DEPLOY_HETZNER.md
git commit -m "refactor(scanning): v262 delete the shadow comparator, report, log, async_diffs and the shadow mode (V262-26)"
```

(The `git rm` of Step 3 is staged already and lands in the same commit.)

### Task V262-26b: Delete the scan's sync Alpaca branches (live prices, cold batches, delta crawl)

**Model:** opus — removes the scan's fallback path and rewires how the whole test suite reaches scan data; a gap here sends tests to the network or a live scan to an empty answer.

**Gate:** needs V262-26 merged (the shadow callers are gone, so the only branch left in `fetch.py` is `off` against `on`). Same release as V262-26, same partner confirmation (V262-26's gate).

**Files:**
- Modify: `swingbot/core/scanning/fetch.py` (`_live_chunk`/`_async_live_chunk`, `_cold_chunk`/`_async_cold_chunk`, `_async_alpaca_basis`, `_delta_window_fetch`, `_delta_full_fetch`, `_timed_daily_batch`)
- Modify: `tests/conftest.py` (autouse fixture routing `fetch_async`'s scan entry points through `fetch`'s names)
- Modify: `pytest.ini` (marker `real_fetch_async`)
- Modify: `tests/scanning/test_live_prices_async.py`, `tests/scanning/test_frames_async.py`, `tests/scanning/test_delta_async.py`, `tests/scanning/test_fetch_async.py`
- Modify: `docs/claude/known-traps.md` (§ Async market-data path (v262): the tests bullet)

**Interfaces:**
- Consumes: `fetch_async.live_prices(tickers) -> (prices, labels, times)`, `daily_frames(tickers, period) -> dict` (V262-9b); `fetch_async.delta_window(tickers, start, end, *, asker=...)`, `delta_full(tickers, *, asker=...)` (V262-11b); `fetch._sync_live_chunk`, `_take_quote_times`, `_merge_worker_counts`, `_price_batch_with_sources` (V262-10 / V260-8); `fetch._bounded_delta_call(op, tickers, start, end, basis)`, `_async_delta_full(tickers)` (V262-11b); `daily_delta.BASIS_ALPACA`.
- Produces: the scan's frames and live prices always take the async path; `MARKETDATA_ASYNC` no longer changes the scan. Test marker `real_fetch_async` (opt out of the routing below).

**Design notes:**
- **What stays spawned.** Spot metals' live prices (`_sync_live_chunk`, the worker body `_price_batch_with_sources`), the yfinance delta basis (`_bounded_delta_call`), and every yfinance call the async path makes (`fetch_async.bounded_yf_*`). Only the sync **Alpaca** branches go (index Handoff, "What V262-26 deletes"); `alpaca_provider.py` stays for the live-price loop, the stop monitor and admin until v263.
- **A stuck loop after this release.** `md_loop.run` still returns None at its deadline, so the router treats Alpaca as unanswered and yfinance (spawned) prices or frames the rest; the scan is slower but complete. There is no sync fallback any more; `md_loop.sync_fallback()` and `fetch_async.async_on()` stay for v263's monitor path.
- **Tests.** About 40 test files control scan data by patching `fetch.get_daily_data_batch`, `fetch.get_current_price_batch` or `fetch._run_bounded`. An autouse fixture in `tests/conftest.py` (beside the existing `real_engine` opt-out) points `fetch_async.daily_frames`, `live_prices`, `delta_window` and `delta_full` at those `fetch` names, in this process, so every such patch keeps controlling the data and nothing reaches the network. Modules that test `fetch_async` itself set `pytestmark = pytest.mark.real_fetch_async`; a test's own `monkeypatch.setattr(fetch_async, ...)` runs after the autouse fixture and wins.
- `fetch.get_daily_data_batch` stays imported in `fetch.py` even if `_timed_daily_batch` was its last caller: the tests above patch it by that name (`monkeypatch.setattr` fails on a missing attribute). Mark the import line `# noqa: F401 -- tests route fetch_async.daily_frames through this name (tests/conftest.py)` in that case.

- [ ] **Step 1: Rewrite the tests that asserted the sync branch**

`tests/scanning/test_live_prices_async.py`: replace `test_a_sync_fallback_sends_the_whole_chunk_to_the_worker` and `test_off_mode_keeps_the_worker_and_reads_its_quote_times` with:

```python
@pytest.mark.parametrize("value,fallback", [("off", False), ("on", False), ("on", True)])
def test_every_mode_and_a_sync_fallback_price_plain_tickers_on_the_async_path(
        mode, worker, live, monkeypatch, value, fallback):
    mode(value)
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: fallback)
    fetch.reset_fetch_stats()
    assert fetch._fetch_live_prices(["AAPL", "XAUUSD", "MSFT"]) == {"AAPL": 1.0, "MSFT": 2.0, "XAUUSD": 2400.0}
    assert live == [["AAPL", "MSFT"]]
    assert worker == [(fetch._price_batch_with_sources, ["XAUUSD"])]
```

and replace `test_ages_reset_on_every_call_and_skip_unknown_times` with:

```python
def test_ages_reset_on_every_call_and_skip_unknown_times(mode, live):
    mode("off")
    fetch._fetch_live_prices(["AAPL", "MSFT"])
    assert fetch.live_quote_ages() == [30.0]
    assert fetch._fetch_live_prices([]) == {}
    assert fetch.live_quote_ages() == []
    assert fetch._ages({"A": None, "B": T0 + timedelta(seconds=5), "C": T0 - timedelta(seconds=2)},
                       T0) == [0.0, 2.0]
```

`tests/scanning/test_frames_async.py`: replace `test_off_shadow_and_a_sync_fallback_keep_the_spawned_batch` with:

```python
@pytest.mark.parametrize("value,fallback", [("off", False), ("on", False), ("on", True)])
def test_every_mode_and_a_sync_fallback_take_the_async_batch(mode, frames, spawned, monkeypatch,
                                                             value, fallback):
    mode(value)
    monkeypatch.setattr(md_loop, "sync_fallback", lambda: fallback)
    fetch._fetch_cold_frames(["AAPL", "MSFT"])
    assert frames == [(["AAPL", "MSFT"], config.DEFAULT_HISTORY_PERIOD)]
    assert spawned == []
    assert len(fetch.fetch_stats()["cold_fetch_s"]) == 1


def test_the_spawned_sync_batch_is_gone():
    assert not hasattr(fetch, "_timed_daily_batch")
    assert "async_on" not in inspect.getsource(fetch._cold_chunk)
```

(add `import inspect` to its imports if missing).

`tests/scanning/test_delta_async.py`: add `pytestmark = pytest.mark.real_fetch_async` below the imports, and replace `test_window_routing_by_mode_and_basis` with:

```python
@pytest.mark.parametrize("value", ["off", "on"])
@pytest.mark.parametrize("basis,async_path", [(daily_delta.BASIS_ALPACA, True), (daily_delta.BASIS_YF, False)])
def test_delta_routing_follows_the_basis_only(mode, monkeypatch, value, basis, async_path):
    mode(value)
    fetch.reset_fetch_stats()
    seen = []
    monkeypatch.setattr(fetch_async, "delta_window", lambda ts, s, e: seen.append("async") or {})
    monkeypatch.setattr(fetch_async, "delta_full", lambda ts: seen.append("async") or {})
    monkeypatch.setattr(fetch, "_run_bounded",
                        lambda fn, args, timeout, label: seen.append(fn.__name__) or ({}, [], 0.1))
    fetch._delta_window_fetch(["A"], START, END, basis)
    fetch._delta_full_fetch(["A"], basis)
    expected = "async" if async_path else "_delta_provider_worker"
    assert seen == [expected, expected]
```

`tests/scanning/test_fetch_async.py`: add `pytestmark = pytest.mark.real_fetch_async` below the imports.

- [ ] **Step 2: Register the marker and the routing fixture**

`pytest.ini`, under `markers =`, after the `real_engine:` line:

```ini
    real_fetch_async: exercises swingbot.core.scanning.fetch_async's scan entry points itself; opts out of the autouse routing through fetch's names (tests/conftest.py)
```

`tests/conftest.py`, append:

```python
@pytest.fixture(autouse=True)
def _scan_fetches_through_fetch_names(request, monkeypatch):
    """V262-26b: the scan's only fetch path is fetch_async. Tests written for the
    deleted sync branches control scan data by patching fetch.get_daily_data_batch,
    fetch.get_current_price_batch or fetch._run_bounded; this points fetch_async's
    scan entry points at those names, in this process, so the patches keep
    working and nothing reaches the network. Tests of fetch_async itself opt out
    with @pytest.mark.real_fetch_async; a test's own monkeypatch wins anyway."""
    if request.node.get_closest_marker("real_fetch_async"):
        return
    from swingbot.core.marketdata import daily_delta, spot_metals
    from swingbot.core.scanning import fetch, fetch_async

    def daily_frames(tickers, period):
        return fetch.get_daily_data_batch(list(tickers), period) or {}

    def live_prices(tickers):
        _, plain = spot_metals.split_spot(list(tickers))
        if not plain:
            return {}, {}, {}
        prices, sources = fetch._price_batch_with_sources(plain)
        fetch._merge_worker_counts(sources)
        return prices or {}, sources, fetch._take_quote_times(sources)

    def delta_window(tickers, start, end, **_):
        return fetch._bounded_delta_call("window", tickers, start, end, daily_delta.BASIS_ALPACA)

    def delta_full(tickers, **_):
        return fetch._bounded_delta_call("full", tickers, None, None, daily_delta.BASIS_ALPACA)

    for name, fake in (("daily_frames", daily_frames), ("live_prices", live_prices),
                       ("delta_window", delta_window), ("delta_full", delta_full)):
        monkeypatch.setattr(fetch_async, name, fake)
```

- [ ] **Step 3: Run the rewritten tests to verify they fail**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py` — Expected: FAIL (`off` and the fallback case still send the whole chunk to the worker).
- `python scripts/dev/testrun.py file tests/scanning/test_frames_async.py` — Expected: FAIL (`off` still spawns `_timed_daily_batch`; `_timed_daily_batch` still exists).
- `python scripts/dev/testrun.py file tests/scanning/test_delta_async.py` — Expected: FAIL (`off` with the Alpaca basis still spawns).

- [ ] **Step 4: Delete the branches** — `swingbot/core/scanning/fetch.py`

Replace `_async_live_chunk` and `_live_chunk` with one function:

```python
def _live_chunk(chunk: list, timeout: int) -> tuple:
    """(prices, {ticker: label}, {ticker: quote time}) for one chunk. The
    non-spot tickers take the async path (this thread, md_loop for Alpaca,
    yfinance in a spawned process); spot keeps the spawned worker, since a
    spot quote can reach yfinance in-process. v262: the sync branch was
    deleted by V262-26b."""
    spot, plain = spot_metals.split_spot(chunk)
    prices, sources, times = (dict(part) for part in fetch_async.live_prices(plain))
    if spot:
        more = _sync_live_chunk(spot, timeout)
        for into, part in zip((prices, sources, times), more):
            into.update(part)
    return prices, sources, times
```

and change `_sync_live_chunk`'s docstring to `"""The spawned worker's live-price chunk (spot metals only since V262-26b)."""`.

Replace `_cold_chunk` and `_async_cold_chunk` with:

```python
def _cold_chunk(chunk: list, period: str, timeout: int) -> dict:
    """One cold batch through fetch_async.daily_frames (Alpaca on md_loop,
    yfinance for the rest in a spawned process), timed in this thread. Every
    cold batch of the scan passes here -- the crawl, the delta chunk's failure
    fallback and both _fetch_frames sites. v262: the spawned sync batch was
    deleted by V262-26b; `timeout` stays in the signature for the callers."""
    started = time.monotonic()
    frames = fetch_async.daily_frames(chunk, period)
    _fetch_stats["cold_fetch_s"].append(round(time.monotonic() - started, 3))
    return frames or {}
```

Delete `_timed_daily_batch` after `git grep -n "_timed_daily_batch" -- swingbot scripts` shows no other caller (V262-26 removed the cold sample, its other user). Delete `_async_alpaca_basis` and replace the two delta fetchers with:

```python
def _delta_window_fetch(tickers, start: date, end: date, basis: str) -> dict:
    """v262: the alpaca-all basis on the async path; the yfinance basis keeps
    the spawned worker (yfinance never runs in this process)."""
    if basis == daily_delta.BASIS_ALPACA:
        return fetch_async.delta_window(list(tickers), start, end)
    return _bounded_delta_call("window", tickers, start, end, basis)


def _delta_full_fetch(tickers, basis: str) -> dict:
    if basis == daily_delta.BASIS_ALPACA:
        return _async_delta_full(tickers)
    return _bounded_delta_call("full", tickers, None, None, basis)
```

In `_fetch_live_prices`'s docstring, `v262: with MARKETDATA_ASYNC=on each chunk's non-spot tickers are priced on the async path` becomes `v262: each chunk's non-spot tickers are priced on the async path`. If `get_daily_data_batch` now has no caller in `fetch.py`, keep its import with the `# noqa: F401` reason from the design notes.

- [ ] **Step 5: The tests bullet in the traps** — `docs/claude/known-traps.md`

In § Async market-data path (v262), replace the bullet that starts `- **Tests that reach the async path use \`inline_md_loop\`**` with:

```markdown
- **Tests reach scan data through `fetch`'s names.** Since V262-26b the scan's only fetch path is `fetch_async`; `tests/conftest.py` routes `fetch_async.daily_frames`, `live_prices`, `delta_window` and `delta_full` through `fetch.get_daily_data_batch`, `fetch._price_batch_with_sources` and `fetch._bounded_delta_call`, so patching those keeps working. A test of `fetch_async` itself is marked `real_fetch_async` and uses `inline_md_loop` (`tests/scanning/conftest.py`); a real md_loop thread would leak across tests.
```

- [ ] **Step 6: Run the tests to verify they pass**

Run, one at a time:
- `python scripts/dev/testrun.py file tests/scanning/test_live_prices_async.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_frames_async.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_delta_async.py` — Expected: PASS.
- `python scripts/dev/testrun.py file tests/scanning/test_fetch_async.py` — Expected: PASS.
- `python scripts/dev/testrun.py suite scanning` — Expected: `0 failed` (the tests that drive the crawl through `stub_batch_fetch` or patched `fetch` names now go through the routing fixture).
- `python scripts/dev/testrun.py suite scanning-short-shock` — Expected: `0 failed`.
- `python scripts/dev/testrun.py suite analysis-cache` — Expected: `0 failed`.
- `python scripts/dev/complexity_gate.py` — Expected: no function in `fetch.py` above its baseline.

A failure in those suites is a test still asserting the deleted sync batch (a `_timed_daily_batch` worker, or a whole chunk reaching the live-price worker): rewrite it to the async path as in Step 1, re-run that file alone, and never restore a sync branch.

- [ ] **Step 7: Commit**

```bash
git add swingbot/core/scanning/fetch.py tests/conftest.py pytest.ini tests/scanning/test_live_prices_async.py tests/scanning/test_frames_async.py tests/scanning/test_delta_async.py tests/scanning/test_fetch_async.py docs/claude/known-traps.md
git commit -m "refactor(scanning): v262 delete the scan's sync Alpaca branches after 10 clean sessions on on (V262-26b)"
```

Add any other test file Step 6 made you rewrite to the same `git add`.

