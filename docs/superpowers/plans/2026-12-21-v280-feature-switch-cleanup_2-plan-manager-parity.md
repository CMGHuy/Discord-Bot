# v280 — Feature-switch cleanup — Part 2: plan-engine and manager parity

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Spec:** [2026-12-21-v280-feature-switch-cleanup-design.md](../specs/2026-12-21-v280-feature-switch-cleanup-design.md)
**Index:** [2026-12-21-v280-feature-switch-cleanup_0-index.md](2026-12-21-v280-feature-switch-cleanup_0-index.md) — Goal, Architecture, Global Constraints, Parallelisation, Task ledger and Handoff live there and bind every task below.

Scope of this part: the parity net under the plan engine and the plan manager. V280-9 and V280-9b run one fake scan
through both lanes and freeze its plans, sizes, trades, embeds and drops. V280-10 pins both halves of the failed-build
path. V280-11 and V280-11b run one scripted trading session through the live manager and freeze its events, notices,
demand and book. Only test files are created; no line under `swingbot/` changes.

Order: V280-9 → V280-9b → V280-10, and V280-11 → V280-11b. The two chains share no file. V280-10 needs only V280-9.

Rules for every task here:

- **Database.** The harnesses use the real `PlanStore` and `TradeLog` on `tests/conftest.py`'s test database in the
  shared `swing-db` container, and truncate it. Run `/replicate-prod-db` once per session before the first run, run
  these files one at a time per checkout, and never create another container. Never print a database URL.
- **A coverage test that fails on the first run** means a merge since 2026-12-29 (v281 above all) changed a decision.
  Read the difference, confirm the merge meant it, then correct the expectation. Never loosen it to make it pass.
- **A golden is recorded once**, while every switch it guards still exists. Handoff call 7 is the only way to record
  it again.

# Phase 4 — Plan-engine parity

### Task V280-9: Plan-engine parity: a fake scan, LONG and SHORT

**Model:** opus — the net under every plan-engine removal; a hole in it lets a changed level or size through.

**Files:**
- Create: `tests/scanning/parity_scan.py`
- Create: `tests/scanning/test_plan_engine_parity.py`

**Interfaces:**
- Consumes (V280-7): `tests.parity.pin_production(monkeypatch, **over)`. Existing: `tests/admin_perf/golden_book.py`
  (`freeze`, `FROZEN_NOW`), `tests/scanning/v245_golden_cases.py::_wave_frame`.
- Produces: `parity_scan.run_parity_scan(monkeypatch, *, quotes="confirmed", plan_failure=False) -> dict` with keys
  `plans`, `sizes`, `trades`, `embeds`, `simple_embeds`, `dropped`. For V280-12 also: `arm(monkeypatch, tmp, *,
  quotes, plan_failure, **over) -> (dropped, network calls)`, `base_lane(require_confirmation=True, **kwargs)`,
  `short_lane()`, `snapshot(alerts, dropped)`, `frame(ticker)`, `BASE`, `LANE`, `OVER`, `ACCOUNT`, `NOW`.

What the scan holds. Base lane: PLONG (LONG, buy stop), PBOTH and PLMKT (LONG, market), PSHRT (SHORT, market), PMOVE
(its quote left the setup) and PTWIN (same prices as PLONG, so over the correlated-heat cap). SHORT lane: PLANA posts,
PLANB is dropped by the rebuild, PLANC is over the cap. The clock is frozen at Wednesday 2026-10-07 11:00 New York.
Random plan and trade ids are replaced by ticker names after the run, so a removal may build fewer plans without
moving the payload.

- [ ] **Step 1: Write the failing tests**

Create `tests/scanning/test_plan_engine_parity.py`:

```python
"""v280: what one scan decides, sizes, stores and posts, in both lanes.
"""
import copy

from swingbot.core.edge import issue_gate
from tests.scanning import parity_scan

_SEEN: dict = {}


def _scan(monkeypatch, quotes: str = "confirmed") -> dict:
    """One scan per mode and process: the tests below read the same payload."""
    if quotes not in _SEEN:
        _SEEN[quotes] = parity_scan.run_parity_scan(monkeypatch, quotes=quotes)
    return copy.deepcopy(_SEEN[quotes])


def test_the_fake_scan_covers_what_the_removals_touch(monkeypatch):
    """The golden is worth nothing if the scan goes quiet: name what must be in it."""
    scan = _scan(monkeypatch)
    sides = {plan["ticker"]: plan["direction"] for plan in scan["plans"]}
    assert sides == {"PLONG": "bullish", "PLMKT": "bullish", "PBOTH": "bullish",
                     "PSHRT": "bearish", "PLANA": "bearish"}
    assert {plan["entry_type"] for plan in scan["plans"]} == {"stop_entry", "market"}
    assert set(scan["sizes"]) == set(sides)
    assert all(size["shares"] > 0 for size in scan["sizes"].values())
    assert [embed["title"].split()[3] for embed in scan["embeds"]] == [
        "PLONG", "PBOTH", "PLMKT", "PSHRT", "PLANA"]
    assert len(scan["simple_embeds"]) == len(scan["embeds"])
    assert {(d[0], d[-1]) for d in scan["dropped"]} == {
        ("PMOVE", "rebuild:no_scenario"), ("PLANB", "rebuild:no_scenario"),
        ("PTWIN", issue_gate.CORRELATED_HEAT), ("PLANC", issue_gate.CORRELATED_HEAT)}


def test_an_unconfirmed_price_posts_the_scan_time_plans(monkeypatch):
    scan = _scan(monkeypatch, "unconfirmed")
    assert {"PMOVE", "PLANB"} <= {plan["ticker"] for plan in scan["plans"]}
    assert {plan["price_confirmed"] for plan in scan["plans"]} == {False}
    assert "Price not confirmed live" in str(scan["embeds"])


def test_two_runs_are_equal(monkeypatch):
    assert parity_scan.run_parity_scan(monkeypatch) == _scan(monkeypatch)
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
```

Expected: `ImportError: cannot import name 'parity_scan'`.

- [ ] **Step 3: Write the harness**

Create `tests/scanning/parity_scan.py`:

```python
"""v280: one fake scan at production's switch values, base lane then SHORT lane.

Real: levels, scenarios, confidence, dedup, the pre-post rebuild, the plan
builder, sizing, the issue-time heat gate, PlanStore, TradeLog (on this
worker's test database) and both embed builders. Faked: frames, quotes, the
clock, and whatever would reach the network, a chart renderer or data/.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

import discord
import sqlalchemy as sa
import yfinance

from swingbot import config
from swingbot.core.db import engine as engine_module
from swingbot.core.db import side_engine
from swingbot.core.db.repositories.account import AccountRepository
from swingbot.core.db.schema import METADATA
from swingbot.core.edge import issue_gate
from swingbot.core.marketdata import data, data_store, universe
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import rebuild
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import plan_to_dict
from swingbot.core.scanning import (analyze, chart_worker, fetch, requote, runstate, scan_run,
                                    short_run)
from swingbot.core.scanning.short_candidates import ShortCandidate, ShortReference
from swingbot.core.tracking.performance import TradeLog
from tests import parity
from tests.admin_perf import golden_book
from tests.scanning.v245_golden_cases import _wave_frame

NOW = dt.datetime(2026, 10, 7, 15, 0, tzinfo=dt.timezone.utc)      # Wednesday, 11:00 New York
LAST_BAR = "2026-10-07"

#: ticker -> (seed, drift) of its _wave_frame. PLONG rests a buy stop, PLMKT and
#: PSHRT enter at market, PBOTH sets up in both directions, PMOVE's quote has left,
#: PTWIN moves with PLONG, so the issue-time heat gate rejects it.
BASE = {"PLONG": (1, 0.0006), "PLMKT": (22, -0.0008), "PSHRT": (12, -0.0008),
        "PBOTH": (2, 0.0006), "PMOVE": (24, 0.0006), "PTWIN": (1, 0.0006)}
#: The SHORT lane: PLANA posts, PLANB is dropped by the rebuild at a confirmed price,
#: PLANC moves with PLANA.
LANE = {"PLANA": (32, -0.0008), "PLANB": (23, -0.0008), "PLANC": (32, -0.0008)}
SPY = (1, 0.0003)
#: quote / last close
MOVED = {"PMOVE": 1.05}
QUOTE_AGE_S = {"confirmed": 1, "unconfirmed": 600}

#: On top of production's values. The first four let short synthetic frames set up;
#: the caps and the account make shares follow the stop distance; the Discord
#: section is not pinned by pin_production, so a local .env would reach the embeds.
OVER = {"MIN_REWARD_PCT": 1.0, "MIN_STOP_DISTANCE_PCT": 0.5, "MAX_STOP_LOSS_PCT": 50.0,
        "SHORT_UNIVERSE_ENABLED": True, "SHORT_UNIVERSE_BROAD_ENABLED": True,
        "MAX_POSITION_VALUE_ABSOLUTE": 1e9, "MAX_RISK_AMOUNT_ABSOLUTE": 1e9,
        "CORRELATED_HEAT_CAP_PCT": 0.6,
        "ADMIN_PUBLIC_URL": "", "ALERT_EMBED_LAYOUT": "detailed",
        "ALERT_SYMBOL_COOLDOWN_HOURS": 24}
ACCOUNT = {"balance": 10000.0, "base_balance": 10000.0, "risk_pct": 0.4,
           "max_position_pct": 100.0, "sizing_mode": "risk_pct", "balance_history": []}


def frame(ticker: str):
    seed, drift = {**BASE, **LANE, "SPY": SPY}[ticker]
    return _wave_frame(300, seed=seed, drift=drift, end=LAST_BAR)


# --- isolation -------------------------------------------------------------------

def _swingbot_modules() -> list:
    return [m for name, m in list(sys.modules.items()) if m and name.startswith("swingbot.")]


def freeze_clock(monkeypatch, now: dt.datetime) -> None:
    """Every loaded swingbot module reads `now`. Move it by setting
    ``golden_book.FROZEN_NOW`` again: the frozen classes read it per call."""
    monkeypatch.setattr(golden_book, "FROZEN_NOW", now)
    golden_book.freeze(monkeypatch, _swingbot_modules())
    monkeypatch.setattr(discord.utils, "utcnow", lambda: golden_book.FROZEN_NOW)


def isolate_data_dir(monkeypatch, tmp) -> None:
    """config.DATA_DIR and every path constant a module built from it move to `tmp`:
    no run reads or writes the checkout's data/ (snapshots, telemetry, RS cache)."""
    old = config.DATA_DIR
    for module in _swingbot_modules():
        for name, value in list(vars(module).items()):
            if isinstance(value, (str, Path)) and str(value).startswith(old + os.sep):
                monkeypatch.setattr(module, name, type(value)(str(tmp) + str(value)[len(old):]))
    monkeypatch.setattr(config, "DATA_DIR", str(tmp))


def clean_test_database(monkeypatch) -> None:
    """Empty tables, and the shared market-data layer on the same test database."""
    engine = engine_module.get_engine()           # tests/conftest.py's test engine
    assert "_test" in engine.url.database, "parity runs truncate: test database only"
    with engine.begin() as conn:
        conn.execute(sa.text("TRUNCATE " + ", ".join(t.name for t in METADATA.sorted_tables)
                             + " RESTART IDENTITY CASCADE"))
    monkeypatch.setattr(config, "DATABASE_URL", engine.url.render_as_string(hide_password=False))
    side_engine.reset()


def forbid_network(monkeypatch) -> list:
    """yfinance calls are recorded and raise; the caller asserts the list is empty
    (the scan swallows most provider errors, so raising alone would hide one)."""
    calls: list = []

    def refuse(*args, **kwargs):
        calls.append(repr(args)[:120])
        raise AssertionError(f"network call in a parity run: {args!r}"[:200])

    monkeypatch.setattr(yfinance, "Ticker", refuse)
    monkeypatch.setattr(yfinance, "download", refuse)
    return calls


# --- the fake market ---------------------------------------------------------------

def _quote_fn(quotes: str):
    def fetch_quotes(tickers):
        at = golden_book.FROZEN_NOW - dt.timedelta(seconds=QUOTE_AGE_S[quotes])
        return {t: QuoteDetail(t, round(float(frame(t)["Close"].iloc[-1]) * MOVED.get(t, 1.0005), 4),
                               at, None, None, None, "alpaca-iex") for t in tickers}
    return fetch_quotes


def _lane_inputs(base_tickers, now, funnel=None) -> tuple:
    """(candidates, reference, extra frames, snapshot): short_run._lane_inputs' shape."""
    frames = {t: frame(t) for t in LANE}
    candidates = [ShortCandidate(t, "broad", "short_universe", LAST_BAR, "2026-10-01", "ref-1")
                  for t in LANE]
    reference = ShortReference(frames=frames, spy=frame("SPY"), sector_frames={}, spy_regime=None,
                               reference_rels=(0.0, 0.05), now=golden_book.FROZEN_NOW,
                               reference_id="ref-1")
    return candidates, reference, frames, universe.ShortSnapshot(tuple(LANE), "2026-10-01", {})


def _chart_label(entry, stop, target, target2) -> str:
    """Stands in for the PNG path, so the levels a chart is drawn from are compared too."""
    return f"chart entry={entry:.6f} stop={stop:.6f} target={target:.6f} target2={target2 or 0:.6f}"


def _render_job(job):
    label = _chart_label(*job.args[2:5], job.kwargs["target2"])
    return chart_worker.RenderOutcome(label, job.chart_filename, chart_worker.stages())


def _lane_chart(ticker, df, entry, stop, target, *args, target2=None, **kwargs) -> str:
    return _chart_label(entry, stop, target, target2)


def _fake_market(monkeypatch, quotes: str) -> None:
    everything = {t: frame(t) for t in {**BASE, **LANE}}
    for horizon in scan_run.LEGACY_HORIZONS:
        monkeypatch.setitem(scan_run.HORIZONS[horizon], "sr_target_min_pct", 2.0)
    for ticker in everything:
        monkeypatch.setitem(data._currency_cache, ticker, "$")
    for target, name, fake in (
            (scan_run, "_reload_config_before_scan", lambda: {}),        # would re-read .env
            (scan_run, "load_watchlist", lambda: list(BASE)),
            (scan_run, "earnings_within_window", lambda ticker, days: None),
            (fetch, "_crawl_latest_data", lambda tickers, progress=None: {
                t: everything[t].copy() for t in tickers if t in everything}),
            (fetch, "_fetch_live_prices", lambda tickers, progress=None: {}),
            (fetch, "_daily_frame_for", lambda ticker: frame("SPY")),
            (fetch, "_sector_etfs_for_tickers", lambda tickers: ({}, [])),
            (fetch, "_etf_symbol_of_sector", lambda: {}),
            (data_store, "get_intraday", lambda *args, **kwargs: None),
            (runstate, "is_stop_requested", lambda: False),
            (chart_worker, "render", _render_job),
            (short_run, "generate_trade_chart", _lane_chart),
            (short_run, "_lane_inputs", _lane_inputs),
            (requote, "_default_quote_fn", _quote_fn(quotes))):
        monkeypatch.setattr(target, name, fake)
    # Requote binds time.monotonic as a default argument; a slow machine would move quote_age_s.
    monkeypatch.setitem(requote.Requote.__init__.__kwdefaults__, "clock", lambda: 1000.0)


def _record_drops(monkeypatch) -> list:
    """[ticker, horizon, direction, reason] per rebuild drop and issue-gate rejection."""
    dropped: list = []
    real_rebuild, real_log = rebuild.rebuild_before_post, issue_gate.log_rejection

    def rebuild_spy(item, price, **kwargs):
        outcome = real_rebuild(item, price, **kwargs)
        if not outcome.kept:
            result = item.result
            dropped.append([result.ticker, result.horizon_key, result.trend, outcome.reason])
        return outcome

    def gate_spy(ticker, reason):
        dropped.append([ticker, None, None, reason])
        real_log(ticker, reason)

    monkeypatch.setattr(rebuild, "rebuild_before_post", rebuild_spy)
    monkeypatch.setattr(issue_gate, "log_rejection", gate_spy)
    return dropped


def _failing_builder(*args, **kwargs):
    raise RuntimeError("parity: the v2 plan builder failed")


def arm(monkeypatch, tmp, *, quotes: str = "confirmed", plan_failure: bool = False,
        **over) -> tuple[list, list]:
    """Everything a scan needs, patched. Returns (dropped, network calls)."""
    parity.pin_production(monkeypatch, **{**OVER, **over})
    isolate_data_dir(monkeypatch, tmp)
    clean_test_database(monkeypatch)
    freeze_clock(monkeypatch, NOW)
    calls = forbid_network(monkeypatch)
    _fake_market(monkeypatch, quotes)
    AccountRepository().save(dict(ACCOUNT))
    if plan_failure:
        monkeypatch.setattr(analyze, "build_confluence_plan", _failing_builder)
    return _record_drops(monkeypatch), calls


# --- the payload ---------------------------------------------------------------------

def _plain(value):
    """JSON data with floats at 9 decimals: a last-bit difference between two
    machines is not a changed level."""
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _named_ids(payload: dict, plans: list, trades: list) -> dict:
    """Random ids replaced by ticker names, the 8-character form in footers too."""
    text = json.dumps(payload, ensure_ascii=False)
    for plan in plans:
        name = f"plan-{plan['ticker']}"
        text = text.replace(plan["plan_id"], name).replace(plan["plan_id"][:8], name)
    for trade in trades:
        text = text.replace(trade["id"], f"trade-{trade['ticker']}")
    return json.loads(text)


def _by_setup(records: list) -> list:
    return sorted(records, key=lambda r: (r["ticker"], r["direction"], r["horizon_key"]))


SIZE_KEYS = ("shares", "position_value", "sizing_mode", "shadow_sizing", "gap_sizing")


def snapshot(alerts: list, dropped: list) -> dict:
    """What the scan decided, stored and posted, as plain data. `alerts` is the
    lanes' own tuples (embed, chart, plan_v2, simple embed), in post order."""
    plans = _by_setup([plan_to_dict(plan) for plan in PlanStore().all()])
    trades = _by_setup(TradeLog().get_trades(status=None, limit=None))
    payload = _plain({
        "plans": plans,
        "sizes": {t["ticker"]: {key: t.get(key) for key in SIZE_KEYS} for t in trades},
        "trades": trades,
        "embeds": [dict(embed.to_dict(), chart=chart) for embed, chart, _, _ in alerts],
        "simple_embeds": [simple.to_dict() for *_, simple in alerts],
        "dropped": dropped,
    })
    return _named_ids(payload, plans, trades)


def base_lane(require_confirmation: bool = True, **kwargs) -> list:
    return scan_run._sync_run_scan("all", require_confirmation, **kwargs)[0]


def short_lane(require_confirmation: bool = True) -> list:
    return short_run._sync_run_short_scan(require_confirmation)[0]


def run_parity_scan(monkeypatch, *, quotes: str = "confirmed", plan_failure: bool = False) -> dict:
    """One scheduled scan and its SHORT lane on an empty book, as plain data.
    Every patch is undone before it returns, so a test may run it twice."""
    with monkeypatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        dropped, network = arm(mp, tmp, quotes=quotes, plan_failure=plan_failure)
        try:
            alerts = base_lane() + short_lane()
            payload = snapshot(alerts, dropped)
        finally:
            side_engine.reset()
    assert not network, f"the parity scan reached the network: {network}"
    return payload
```

- [ ] **Step 4: Run the tests, and check that nothing leaked**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python scripts/dev/testrun.py file tests/dev/test_suites.py
git status --short
```

Expected: `0 failed`, about 30 s for the first file. `git status` lists only the two new files. `data/` is ignored by
git, so also check that `data/scan_snapshots.json` names no `PLONG`.

- [ ] **Step 5: Commit**

```bash
git add tests/scanning/parity_scan.py tests/scanning/test_plan_engine_parity.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): one deterministic scan through both lanes at production's switch values (V280-9)"
```

### Task V280-9b: Freeze the scan golden and prove it is sensitive

**Model:** opus — decides what counts as "nothing changed" for every later removal in the plan engine.

**Files:**
- Modify: `tests/scanning/parity_scan.py`, `tests/scanning/test_plan_engine_parity.py`
- Create: `tests/scanning/golden/plan_engine_parity.json` (recorded, about 200 KB)

**Interfaces:**
- Consumes: V280-9's harness; `tests.parity.assert_golden(path, payload)`, `write_golden(path, payload, *, guards)` (V280-7).
- Produces: `python -m tests.scanning.parity_scan --record`; `parity_scan.GOLDEN`, `RECORD_ENV`, `GUARDS`.
  V280-19..V280-28 run `test_plan_engine_parity.py` unedited.

- [ ] **Step 1: Write the golden test and the sensitivity tests**

In `tests/scanning/test_plan_engine_parity.py`, replace the docstring and the imports with:

```python
"""v280: what one scan decides, sizes, stores and posts, frozen before the removals.

The golden was recorded by V280-9b on the code with every switch still in it. A
removal that moves it changed live behaviour: fix the code, never the golden.
"""
import copy
import os

import pytest

from swingbot.core.edge import issue_gate
from swingbot.core.scanning import scan_run
from tests import parity
from tests.scanning import parity_scan

QUOTES = ("confirmed", "unconfirmed")
```

Add below `_scan`:

```python
def test_the_scan_matches_its_golden(monkeypatch):
    payload = {quotes: _scan(monkeypatch, quotes) for quotes in QUOTES}
    if os.environ.get(parity_scan.RECORD_ENV):
        parity.write_golden(parity_scan.GOLDEN, payload, guards=parity_scan.GUARDS)
    parity.assert_golden(parity_scan.GOLDEN, payload)
```

Append at the end of the file:

```python
# --- the net has no holes: each kind of change moves the payload ----------------------



def _tighter_heat(monkeypatch):
    monkeypatch.setitem(parity_scan.OVER, "CORRELATED_HEAT_CAP_PCT", 100.0)


def _bigger_risk(monkeypatch):
    monkeypatch.setitem(parity_scan.ACCOUNT, "risk_pct", 0.3)


def _stop_moved(monkeypatch):
    real = parity_scan.analyze.build_confluence_plan

    def moved(*args, **kwargs):
        plan = real(*args, **kwargs)
        if plan is not None:
            plan.stop_loss = round(plan.stop_loss * 1.0001, 6)
        return plan
    monkeypatch.setattr(parity_scan.analyze, "build_confluence_plan", moved)


def _embed_text(monkeypatch):
    real = scan_run.build_embed

    def reworded(*args, **kwargs):
        embed = real(*args, **kwargs)
        embed.description = (embed.description or "") + "."
        return embed
    monkeypatch.setattr(scan_run, "build_embed", reworded)


@pytest.mark.parametrize("change, keys", [
    (_tighter_heat, {"dropped", "plans", "embeds"}),
    (_bigger_risk, {"sizes", "trades", "embeds"}),
    (_stop_moved, {"plans", "sizes", "embeds"}),
    (_embed_text, {"embeds"}),
])
def test_a_changed_decision_level_size_or_text_moves_the_payload(monkeypatch, change, keys):
    before = _scan(monkeypatch)
    change(monkeypatch)
    after = parity_scan.run_parity_scan(monkeypatch)
    moved = {key for key in before if before[key] != after[key]}
    assert keys <= moved
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
```

Expected: `test_the_scan_matches_its_golden` fails with `AttributeError: ... has no attribute 'RECORD_ENV'`; the four
sensitivity cases pass already. If one of those fails, the harness is blind to that kind of change: fix the harness
before anything is recorded.

- [ ] **Step 3: Add the recorder**

In `tests/scanning/parity_scan.py`: add `import pytest` between `import discord` and `import sqlalchemy as sa`, add these two lines
to the end of the module docstring:

```
Record the golden once, before the first removal:
    python -m tests.scanning.parity_scan --record
```

add directly below `LAST_BAR = "2026-10-07"`:

```python
GOLDEN = Path(__file__).with_name("golden") / "plan_engine_parity.json"
RECORD_ENV = "V280_PARITY_RECORD"
#: The switches the golden stands guard for: it can only be recorded while all exist.
GUARDS = ("PLAN_ENGINE_V2", "PLAN_REBUILD_ENABLED", "ANALYSIS_CACHE")
```

and append at the end of the file:

```python
def main() -> int:
    if GOLDEN.exists():
        print(f"{GOLDEN.name} exists; nothing recorded (it is frozen)")
        return 0
    os.environ[RECORD_ENV] = "1"
    test = Path(__file__).with_name("test_plan_engine_parity.py")
    return int(pytest.main(["-q", "-n", "0", "-p", "no:cacheprovider",
                            f"{test}::test_the_scan_matches_its_golden"]))


if __name__ == "__main__":
    raise SystemExit(main())
```

It records through pytest because `tests/conftest.py` supplies the test database and `tests/scanning/conftest.py` the
empty earnings calendar.

- [ ] **Step 4: Record once, then run against the file**

```bash
python -m tests.scanning.parity_scan --record
python scripts/dev/testrun.py file tests/scanning/test_plan_engine_parity.py
python -m tests.scanning.parity_scan --record
```

Expected: the first command reports `1 passed` and writes the golden; the second reports `0 failed` (about 60 s); the
third prints `plan_engine_parity.json exists; nothing recorded (it is frozen)`.

- [ ] **Step 5: Read the golden before trusting it**

```bash
git grep --no-index -nE "https?://|postgres|password|token" -- tests/scanning/golden/plan_engine_parity.json
git grep --no-index -c "2026-10-07" -- tests/scanning/golden/plan_engine_parity.json
git grep --no-index -n "$(date +%Y-%m-%d)" -- tests/scanning/golden/plan_engine_parity.json
```

Expected: no line from the first (no address, no secret), a count from the second, and no line from the third (a
wall-clock date would fail tomorrow). If the third finds one, freeze the module that wrote it, delete the uncommitted
golden and record again. This is the last moment that is allowed.

- [ ] **Step 6: Commit**

```bash
git add tests/scanning/parity_scan.py tests/scanning/test_plan_engine_parity.py tests/scanning/golden/plan_engine_parity.json
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze the scan golden before the plan-engine removals (V280-9b)"
```

### Task V280-10: Pin both halves of the failed-build path

**Model:** sonnet — tests only, on an existing harness, but they fix a money-path rule in both directions.

**Files:**
- Create: `tests/scanning/test_no_plan_fallback.py`

**Interfaces:**
- Consumes (V280-9): `parity_scan.run_parity_scan(monkeypatch, *, quotes, plan_failure)`, `parity_scan.frame(ticker)`,
  `parity_scan.analyze`.
- Produces: nothing. V280-20, V280-23, V280-24 and V280-28 run this file unedited.

The rule (index § Handoff, controller's resolutions). When the v2 builder raises, `attach_plan_v2` logs a warning and
leaves `plan_v2` at `None`. A confirmed live price then rebuilds the item, the builder fails again and
`rebuild._rejection` answers `no_plan`: dropped, nothing stored, nothing posted. An unconfirmed price rebuilds nothing:
the alert posts the scenario's own numbers, and `_issue_blocked` returns before the heat gate because there is no
plan. That second half is a known gap, kept on purpose; closing it is a follow-up. No product code changes here.

- [ ] **Step 1: Write the tests**

Create `tests/scanning/test_no_plan_fallback.py`:

```python
"""v280: a scenario whose v2 plan could not be built, pinned in both directions.

Confirmed price: the pre-post rebuild cannot rebuild a plan either and drops the
alert (`rebuild:no_plan`). Unconfirmed price: nothing is rebuilt, and the alert
posts on the scenario's own numbers, without a plan and without the issue-time
heat gate. Both are today's behaviour (controller resolution, 2026-12-21): the
failed-build branch outlives PLAN_ENGINE_V2, and no removal may change it.
"""
import copy

import pytest

from swingbot.core.edge import issue_gate
from tests.scanning import parity_scan

LONGS = {"PLONG", "PTWIN", "PBOTH", "PMOVE", "PLMKT"}
SHORTS = {"PSHRT", "PLANA", "PLANB", "PLANC"}


def _reasons(scan: dict) -> dict:
    return {ticker: (side, reason) for ticker, _horizon, side, reason in scan["dropped"]}


def test_a_confirmed_price_drops_the_alert_and_stores_nothing(monkeypatch):
    scan = parity_scan.run_parity_scan(monkeypatch, quotes="confirmed", plan_failure=True)
    reasons = _reasons(scan)
    assert {t: r for t, r in reasons.items() if r[1] == "rebuild:no_plan"} == {
        "PLONG": ("bullish", "rebuild:no_plan"), "PTWIN": ("bullish", "rebuild:no_plan"),
        "PBOTH": ("bullish", "rebuild:no_plan"), "PLMKT": ("bullish", "rebuild:no_plan"),
        "PSHRT": ("bearish", "rebuild:no_plan"), "PLANA": ("bearish", "rebuild:no_plan"),
        "PLANC": ("bearish", "rebuild:no_plan")}
    # These two left the setup, so there was no scenario to build a plan from.
    assert reasons["PMOVE"] == ("bullish", "rebuild:no_scenario")
    assert reasons["PLANB"] == ("bearish", "rebuild:no_scenario")
    for key in ("plans", "sizes", "trades", "embeds", "simple_embeds"):
        assert not scan[key], key


_SEEN: dict = {}


@pytest.fixture
def unconfirmed(monkeypatch) -> dict:
    """The unconfirmed scan with a failing builder; one run serves three tests."""
    if not _SEEN:
        _SEEN.update(parity_scan.run_parity_scan(monkeypatch, quotes="unconfirmed",
                                                 plan_failure=True))
    return copy.deepcopy(_SEEN)


def test_an_unconfirmed_price_posts_the_scenarios_numbers(unconfirmed):
    trades = {trade["ticker"]: trade for trade in unconfirmed["trades"]}
    assert set(trades) == LONGS | SHORTS
    assert {t for t, trade in trades.items() if trade["direction"] == "bearish"} == SHORTS
    for ticker, trade in trades.items():
        close = round(float(parity_scan.frame(ticker)["Close"].iloc[-1]), 6)
        assert trade["entry"] == pytest.approx(close, abs=1e-3), ticker    # the scan price
        assert (trade["stop_loss"] < trade["entry"] < trade["take_profit"]) is (ticker in LONGS)
        assert unconfirmed["sizes"][ticker]["shares"] > 0


def test_the_fallback_alert_stores_no_plan_and_names_none(unconfirmed):
    assert unconfirmed["plans"] == []
    assert {trade["plan_id"] for trade in unconfirmed["trades"]} == {None}
    assert len(unconfirmed["embeds"]) == len(LONGS | SHORTS)
    for embed in unconfirmed["embeds"]:
        assert "plan " not in embed["footer"]["text"].lower()
        assert "Price not confirmed live" in str(embed)


def test_the_fallback_alert_skips_the_issue_time_heat_gate(monkeypatch, unconfirmed):
    """PTWIN and PLANC are over the correlated cap: with a plan the gate rejects
    them, without one it is not asked."""
    assert unconfirmed["dropped"] == []
    assert {"PTWIN", "PLANC"} <= {trade["ticker"] for trade in unconfirmed["trades"]}
    with_plans = parity_scan.run_parity_scan(monkeypatch, quotes="unconfirmed")
    assert _reasons(with_plans) == {"PTWIN": (None, issue_gate.CORRELATED_HEAT),
                                    "PLANC": (None, issue_gate.CORRELATED_HEAT)}


def test_a_single_failing_build_costs_only_its_own_alert(monkeypatch):
    """One ticker's failure is not the scan's: the others keep their plans."""
    real = parity_scan.analyze.build_confluence_plan
    failing = {"PLONG", "PSHRT"}

    def sometimes(*args, **kwargs):
        if failing & {str(a) for a in (*args, *kwargs.values()) if isinstance(a, str)}:
            raise RuntimeError("parity: this ticker's builder failed")
        return real(*args, **kwargs)

    monkeypatch.setattr(parity_scan.analyze, "build_confluence_plan", sometimes)
    scan = parity_scan.run_parity_scan(monkeypatch)
    reasons = _reasons(scan)
    assert {t for t, r in reasons.items() if r[1] == "rebuild:no_plan"} == failing
    assert {plan["ticker"] for plan in scan["plans"]} >= {"PBOTH", "PLMKT", "PLANA"}
```

- [ ] **Step 2: Run them**

```bash
python scripts/dev/testrun.py file tests/scanning/test_no_plan_fallback.py
```

Expected: `0 failed`, about 30 s. These tests describe today's code, so they pass at once.

- [ ] **Step 3: Prove that they bite**

Make each edit below by hand in the working tree, run the file, and undo it with `git checkout -- <file>`:

1. `swingbot/core/scanning/scan_run.py::_issue_blocked`: below `plan_v2 = getattr(item, "plan_v2", None)` insert
   `if plan_v2 is None: return True`. Expected: the three fallback tests fail (posted numbers, no plan named, heat gate).
2. `swingbot/core/planning/rebuild.py::_rejection`: replace the last line with `return None`.
   Expected: the confirmed-price test and the single-failing-build test fail.

Afterwards `git status --short` shows only the new test file.

- [ ] **Step 4: Commit**

```bash
git add tests/scanning/test_no_plan_fallback.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): pin the failed-build path, dropped on a confirmed price and posted without a plan otherwise (V280-10)"
```

# Phase 5 — Manager session parity

### Task V280-11: Manager parity: one scripted session

**Model:** opus — a moving clock over six session phases; it is the only proof for the manager clock seam (V280-15).

**Files:**
- Create: `tests/planning/parity_session.py`
- Create: `tests/planning/test_parity_manager_session.py`

**Interfaces:**
- Consumes (V280-7): `tests.parity.pin_production`. Existing: `tests/admin_perf/golden_book.py` (`freeze`,
  `FROZEN_NOW`), `tests/planning/test_plan_engine_model.py::_plan`.
- Produces: `parity_session.run_session(monkeypatch) -> dict` with keys `events`, `plans`, `demand`, `notices`, and
  beyond the ledger `trades` and `balance` (the booked money). V280-15, V280-19 and V280-20 prove themselves
  with it.

Each tick runs what `trade_monitor` runs: `run_manager_tick`, `last_poll_demand`, the real `notify_plan_events` into two
recording channels, then `ack_notified`. A tick with `feed_down` delivers nothing, so its notices stay owed and the
sweep in the pause or on Saturday re-sends them. The production manager builds itself (`_manager()`); only its five
data seams are replaced. Prices of a SHORT are the LONG's mirrored around 100. Nothing here counts store reads.

- [ ] **Step 1: Write the failing test**

Create `tests/planning/test_parity_manager_session.py`:

```python
"""v280: one scripted session through the live plan manager."""
from tests.planning import parity_session


def test_two_runs_are_equal_and_every_phase_is_reached(monkeypatch):
    first = parity_session.run_session(monkeypatch)
    assert parity_session.run_session(monkeypatch) == first
    assert {tick["phase"] for tick in first["events"]} == {
        "premarket", "regular", "afterhours", "pause", "overnight", "closed"}
    assert {plan["direction"] for plan in first["plans"]} == {"bullish", "bearish"}
    assert not [row for row in first["demand"] if row["check_errors"]]
```

- [ ] **Step 2: Run it; it must fail**

```bash
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
```

Expected: `ImportError: cannot import name 'parity_session'`.

- [ ] **Step 3: Write the harness**

Create `tests/planning/parity_session.py`:

```python
"""v280: one scripted trading session through the live plan manager.

run_manager_tick -> notify_plan_events -> ack_notified, exactly as trade_monitor
chains them, on the real PlanStore and TradeLog (this worker's test database),
with a moving frozen clock and a scripted tape. Every role runs LONG and SHORT:
the SHORT's prices are the LONG's mirrored around 100.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

import discord
import pandas as pd
import sqlalchemy as sa
import yfinance

from swingbot import config
from swingbot.core.analytics import runner_path
from swingbot.core.db import engine as engine_module
from swingbot.core.db import side_engine
from swingbot.core.db.repositories.account import AccountRepository
from swingbot.core.db.schema import METADATA
from swingbot.core.market.session import US_MARKET_TZ, session_phase
from swingbot.core.marketdata import data
from swingbot.core.marketdata.shared.kinds import QuoteDetail
from swingbot.core.planning import plan_manager
from swingbot.core.planning.account import load_account_config
from swingbot.core.planning.plan_engine import PlanStatus, record_transition
from swingbot.core.planning.plan_store import PlanStore
from swingbot.core.planning.plan_types import plan_to_dict
from swingbot.core.scanning import lifecycle_embeds
from swingbot.core.tracking.performance import TradeLog
from tests import parity
from tests.admin_perf import golden_book
from tests.planning.test_plan_engine_model import _plan


MIRROR = 200.0
FEED, HISTORY = 1, 2
OVER = {"ADMIN_PUBLIC_URL": "", "DISCORD_CHANNEL_TRADES_SIMPLE_ID": str(FEED),
        "DISCORD_CHANNEL_TRADES_HISTORY_ID": str(HISTORY)}
ACCOUNT = {"balance": 10000.0, "base_balance": 10000.0, "risk_pct": 1.0,
           "max_position_pct": 100.0, "sizing_mode": "risk_pct", "balance_history": []}


def et(day: int, hour: int, minute: int = 0) -> dt.datetime:
    """An October 2026 New York time; the 7th is a Wednesday."""
    return dt.datetime(2026, 10, day, hour, minute, tzinfo=US_MARKET_TZ).astimezone(dt.timezone.utc)


ISSUED = et(6, 16, 5)
_MARKET = {"entry_type": "market", "waits_next_open": True, "issued_at": ISSUED.isoformat(),
           "reclaim_atr": 1.0, "reclaim_level": 99.4}
#: role -> plan fields that differ from the base (entry 100, stop 98.5, TP1 103, TP2 106).
ROLES = {
    "RUN": {"active": True},                     # break-even, TP1, trail, runner close
    "STOP": {"active": True},                    # an unquoted premarket stop: second print books
    "PEND": {"entry_type": "stop_entry"},        # regular fill, near-stop, after-hours scratch
    "LIM": {"entry_type": "limit", "ext_eligible": True},      # rests outside regular
    "INV": {"entry_type": "stop_entry"},         # invalidated before entry
    "EXP": {"entry_type": "stop_entry", "expiry_bars": 1},     # last session ends 20:00
    "HOLD": {"active": True},                    # not resting: no target outside regular
    "BAR": {"active": True, "ext_eligible": True},             # a minute bar touching both legs
    "MKT": dict(_MARKET),                        # fills at the next open
    "RECL": dict(_MARKET),                       # opens below the reclaim level, then fills at E
    "CAP": dict(_MARKET),                        # opens too far from its stop: risk cap
    "DARK": {"active": True},                    # never priced
}
SIDES = {"L": "bullish", "S": "bearish"}


class Print(NamedTuple):
    """One LONG price; `quote` is (bid, ask) or None, `bar` an (open, high, low, close)."""
    price: float
    quote: tuple | None = None
    bar: tuple | None = None


class Tick(NamedTuple):
    name: str
    at: dt.datetime
    prints: dict
    woken: bool = False
    feed_down: bool = False


def q(price: float) -> Print:
    return Print(price, (price - 0.05, price + 0.05))


#: A role a tick does not name prints the role's IDLE price, unquoted.
IDLE = {"RUN": 100.8, "STOP": 100.2, "PEND": 99.4, "LIM": 100.6, "INV": 99.4, "EXP": 99.4,
        "HOLD": 100.6, "BAR": 100.4, "MKT": 100.3, "RECL": 99.6, "CAP": 100.3}
SCRIPT = (
    Tick("premarket-1", et(7, 8, 0), {"STOP": Print(98.4), "PEND": Print(100.4)}),
    Tick("premarket-2", et(7, 8, 1), {"STOP": Print(98.3), "LIM": q(99.9)}),
    Tick("premarket-woken", et(7, 8, 2), {"HOLD": Print(98.4)}, woken=True),
    Tick("premarket-3", et(7, 8, 3), {}),
    Tick("regular-1", et(7, 10, 0), {"RUN": q(101.6), "PEND": q(100.2),
                                           "RECL": q(99.2), "CAP": q(101.4)}),
    Tick("regular-2", et(7, 10, 1), {"RUN": q(103.2), "PEND": q(98.7), "INV": q(98.4)}),
    Tick("regular-3", et(7, 10, 2), {"RUN": q(105.0), "PEND": q(101.6), "RECL": q(100.2)}),
    Tick("regular-4", et(7, 10, 3), {"RUN": q(103.2), "PEND": q(101.2)}),
    Tick("afterhours-1", et(7, 16, 30), {"PEND": q(99.9), "LIM": q(103.2), "HOLD": q(103.2)}),
    Tick("afterhours-2", et(7, 16, 31), {
        "LIM": q(106.1), "HOLD": Print(98.0, (100.4, 100.6)),
        "BAR": Print(98.4, (98.3, 98.5), bar=(100.4, 103.5, 98.2, 98.4))}, feed_down=True),
    Tick("pause", et(7, 20, 30), {}),
    Tick("overnight", et(7, 21, 5), {"HOLD": q(100.5)}),
    Tick("next-regular", et(8, 10, 0), {"HOLD": q(103.3), "MKT": q(98.4), "RECL": q(100.4)},
         feed_down=True),
    Tick("closed", et(10, 12, 0), {}),
)
#: With no open position trade_monitor only sweeps the owed notices.
SWEEP_AFTER = {"pause", "closed"}


# --- the book --------------------------------------------------------------------------

def _mirrored(value, side: str):
    return value if side == "L" or value is None else round(MIRROR - value, 6)


def _build(role: str, side: str, created: dt.datetime):
    fields = {"trigger_price": 100.0, "stop_loss": 98.5, "tp1": 103.0, "tp2": 106.0,
              "entry_type": "market", "expiry_bars": 5, **ROLES[role]}
    active = fields.pop("active", False)
    for key in ("trigger_price", "stop_loss", "tp1", "tp2", "reclaim_level"):
        if key in fields:
            fields[key] = _mirrored(fields[key], side)
    ticker = f"{side}{role}"
    plan = _plan(plan_id=f"{ticker.lower()}-0000-plan", ticker=ticker, direction=SIDES[side],
                 created_at=created.isoformat(), **fields)
    if active:
        plan.entry_price = plan.trigger_price
        plan.activated_at = created.isoformat()
        record_transition(plan, PlanStatus.ACTIVE, reason="market_entry", at=created.isoformat())
    return plan


def seed_book() -> None:
    """Every role in both directions, each with the trade its alert logged."""
    AccountRepository().save(dict(ACCOUNT))
    store, log = PlanStore(), TradeLog()
    for index, (role, side) in enumerate((r, s) for r in ROLES for s in SIDES):
        plan = _build(role, side, ISSUED + dt.timedelta(seconds=index))
        store.add(plan)
        log.log_trade(ticker=plan.ticker, strategy=plan.strategy, horizon_key=plan.horizon_key,
                      direction=plan.direction, confidence_level=3, confidence_label="Medium",
                      entry=plan.trigger_price, stop_loss=plan.stop_loss, take_profit=plan.tp1,
                      target2=plan.tp2, plan_id=plan.plan_id, badge=plan.badge, source=plan.source)


# --- the tape ----------------------------------------------------------------------------

class Tape:
    """The scripted quotes and minute bars at the current tick."""

    def __init__(self):
        self.tick = None

    def _print(self, ticker: str):
        side, role = ticker[0], ticker[1:]
        print_ = self.tick.prints.get(role) or (Print(IDLE[role]) if role in IDLE else None)
        return side, print_

    def quotes(self, tickers) -> dict:
        stamp = golden_book.FROZEN_NOW - dt.timedelta(seconds=5)
        out = {}
        for ticker in tickers:
            side, print_ = self._print(ticker)
            if print_ is None:
                continue
            legs = sorted(_mirrored(leg, side) for leg in print_.quote or ())
            bid, ask = legs or (None, None)
            out[ticker] = QuoteDetail(ticker, _mirrored(print_.price, side), stamp, bid, ask,
                                      stamp if legs else None, "alpaca-iex")
        return out

    def minute_bars(self, ticker, since, now):
        side, print_ = self._print(ticker)
        if print_ is None or print_.bar is None:
            return None
        first, *middle, last = (_mirrored(value, side) for value in print_.bar)
        row = {"open": first, "high": max(middle), "low": min(middle), "close": last, "volume": 100.0}
        return pd.DataFrame([row], index=pd.DatetimeIndex([now - dt.timedelta(minutes=1)]))


def _daily(ticker: str) -> pd.DataFrame:
    """Sixty flat sessions up to the issue day; a daily range of 0.6 makes ATR(14) 0.6."""
    index = pd.bdate_range(end="2026-10-06", periods=60)
    return pd.DataFrame({"Open": 100.0, "High": 100.3, "Low": 99.7, "Close": 100.0,
                         "Volume": 1e6}, index=index)


# --- Discord -------------------------------------------------------------------------------

class _Channel:
    def __init__(self, name: str, posts: list):
        self.name, self.id, self.posts = name, name, posts

    async def send(self, content=None, *, embed=None, embeds=(), silent=False, **_):
        for one in ([embed] if embed is not None else list(embeds)) or [None]:
            self.posts.append({"channel": self.name, "silent": bool(silent), "content": content,
                               "embed": one.to_dict() if one is not None else None})


class _Bot:
    """Both execution channels, or neither (`down`): nothing delivered, nothing acknowledged."""

    def __init__(self, posts: list, down: bool):
        self.channels = {} if down else {FEED: _Channel("feed", posts),
                                         HISTORY: _Channel("history", posts)}

    def get_channel(self, channel_id):
        return self.channels.get(channel_id)


def _deliver(events: list, down: bool) -> list:
    """trade_monitor's _post_plan_events: post, then acknowledge what arrived."""
    posts: list = []
    delivered = asyncio.run(lifecycle_embeds.notify_plan_events(_Bot(posts, down), events))
    plan_manager.ack_notified(delivered)
    return posts


# --- isolation (the same rules as tests/scanning/parity_scan.py, which is written in parallel) ---

def _swingbot_modules() -> list:
    return [m for name, m in list(sys.modules.items()) if m and name.startswith("swingbot.")]


def _isolate_data_dir(monkeypatch, tmp: str) -> None:
    old = config.DATA_DIR
    for module in _swingbot_modules():
        for name, value in list(vars(module).items()):
            if isinstance(value, (str, Path)) and str(value).startswith(old + os.sep):
                monkeypatch.setattr(module, name, type(value)(tmp + str(value)[len(old):]))
    monkeypatch.setattr(config, "DATA_DIR", tmp)


def _clean_test_database(monkeypatch) -> None:
    engine = engine_module.get_engine()           # tests/conftest.py's test engine
    assert "_test" in engine.url.database, "parity runs truncate: test database only"
    with engine.begin() as conn:
        conn.execute(sa.text("TRUNCATE " + ", ".join(t.name for t in METADATA.sorted_tables)
                             + " RESTART IDENTITY CASCADE"))
    monkeypatch.setattr(config, "DATABASE_URL", engine.url.render_as_string(hide_password=False))
    side_engine.reset()


def _forbid_network(monkeypatch) -> list:
    calls: list = []

    def refuse(*args, **kwargs):
        calls.append(repr(args)[:120])
        raise AssertionError(f"network call in a parity run: {args!r}"[:200])

    monkeypatch.setattr(yfinance, "Ticker", refuse)
    monkeypatch.setattr(yfinance, "download", refuse)
    return calls


def _arm(monkeypatch, tmp: str) -> tuple[Tape, list]:
    parity.pin_production(monkeypatch, **OVER)
    _isolate_data_dir(monkeypatch, tmp)
    _clean_test_database(monkeypatch)
    monkeypatch.setattr(golden_book, "FROZEN_NOW", ISSUED)
    golden_book.freeze(monkeypatch, _swingbot_modules())
    monkeypatch.setattr(discord.utils, "utcnow", lambda: golden_book.FROZEN_NOW)
    calls, tape = _forbid_network(monkeypatch), Tape()
    for name, fake in (("_MANAGER", None),              # production builds its own on first use
                       ("monitor_quotes", tape.quotes),
                       ("_minute_bars_since", tape.minute_bars),
                       ("_manager_daily", _daily),
                       ("_cached_hourly", lambda ticker: None)):
        monkeypatch.setattr(plan_manager, name, fake)
    monkeypatch.setattr(runner_path, "cached_daily_bars", _daily)
    monkeypatch.setattr(data, "get_daily_data", lambda ticker, *args, **kwargs: _daily(ticker))  # the journal
    for role in ROLES:
        for side in SIDES:
            monkeypatch.setitem(data._currency_cache, f"{side}{role}", "$")
    return tape, calls


# --- the session -----------------------------------------------------------------------------

def _plain(value):
    if isinstance(value, float):
        return round(value, 9)
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    return value


def _named(value, names: dict):
    """The random trade ids replaced by the trade's ticker."""
    if isinstance(value, dict):
        return {k: _named(v, names) for k, v in value.items()}
    if isinstance(value, list):
        return [_named(v, names) for v in value]
    return names.get(value, value) if isinstance(value, str) else value


def _trades() -> list:
    """The trades without their running balance: two closes in one tick write it in
    the store's row order. The final balance is in the payload instead."""
    trades = sorted(TradeLog().get_trades(status=None, limit=None), key=lambda t: t["ticker"])
    return [{k: v for k, v in trade.items() if k != "account_balance_after"} for trade in trades]


def _demand() -> dict | None:
    demand = plan_manager.last_poll_demand()
    if demand is None:
        return None
    return {"demanded": sorted(demand.demanded), "priced": demand.priced, "unpriced": sorted(demand.unpriced)}


def _by_plan(events: list) -> list:
    """Grouped by plan, each plan's own order kept: the store's row order is not
    what this golden pins (v281 changed it once already)."""
    return sorted(events, key=lambda event: event.plan_id)


def _event_docs(events: list) -> list:
    return [{"plan_id": e.plan_id, "transition": e.transition, "detail": dict(e.detail)}
            for e in events]


def _run_tick(tick: Tick, tape: Tape, out: dict) -> None:
    golden_book.FROZEN_NOW, tape.tick = tick.at, tick
    events = _by_plan(plan_manager.run_manager_tick(woken=tick.woken))
    phase = session_phase(tick.at)
    out["events"].append({"tick": tick.name, "phase": phase, "events": _event_docs(events)})
    out["demand"].append({"tick": tick.name, "demand": _demand(),
                          "check_errors": plan_manager.last_poll_check_errors()})
    notices = {"tick": tick.name, "posts": _deliver(events, tick.feed_down),
               "ext": plan_manager.drain_ext_notices(),
               "exit_failures": plan_manager.drain_exit_failures(), "swept": None}
    if tick.name in SWEEP_AFTER:
        swept = _by_plan(plan_manager.run_notice_sweep())
        notices["swept"] = _event_docs(swept)
        notices["posts"] += _deliver(swept, tick.feed_down)
    out["notices"].append(notices)


def run_session(monkeypatch) -> dict:
    """The scripted session as plain data: events, demand and notices per tick, then
    the final plans, trades and account balance. Every patch is undone before it returns."""
    out: dict = {"events": [], "demand": [], "notices": []}
    with monkeypatch.context() as mp, tempfile.TemporaryDirectory() as tmp:
        tape, network = _arm(mp, tmp)
        try:
            seed_book()
            for tick in SCRIPT:
                _run_tick(tick, tape, out)
            out["plans"] = sorted((plan_to_dict(p) for p in PlanStore().all()),
                                  key=lambda doc: doc["plan_id"])
            out["trades"] = _trades()
            out["balance"] = load_account_config()["balance"]
        finally:
            side_engine.reset()
    assert not network, f"the parity session reached the network: {network}"
    names = {trade["id"]: f"trade-{trade['ticker']}" for trade in out["trades"]}
    return _named(_plain(out), names)
```

- [ ] **Step 4: Run the test**

```bash
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
```

Expected: `0 failed`, about 20 s.

- [ ] **Step 5: Commit**

```bash
git add tests/planning/parity_session.py tests/planning/test_parity_manager_session.py
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): one scripted session through the live plan manager, LONG and SHORT (V280-11)"
```

### Task V280-11b: Freeze the session golden and prove it is sensitive

**Model:** opus — decides what counts as "nothing changed" for every later removal in the plan manager.

**Files:**
- Modify: `tests/planning/parity_session.py`, `tests/planning/test_parity_manager_session.py`
- Create: `tests/planning/golden/manager_session.json` (recorded, about 170 KB)

**Interfaces:**
- Consumes: V280-11's harness; `tests.parity.assert_golden(path, payload)`, `write_golden(path, payload, *, guards)` (V280-7).
- Produces: `python -m tests.planning.parity_session --record`; `parity_session.GOLDEN`, `RECORD_ENV`, `GUARDS`.
  V280-15, V280-19 and V280-20 run `test_parity_manager_session.py` unedited.

- [ ] **Step 1: Write the golden, coverage and sensitivity tests**

Replace the whole of `tests/planning/test_parity_manager_session.py` (its two assertions move into the tests below):

```python
"""v280: one scripted session through the live plan manager, frozen before the removals.

The golden was recorded by V280-11b on the code with every switch still in it. A
removal that moves it changed when a plan is stepped, what it does, or what the
reader is told: fix the code, never the golden.
"""
import copy
import os

import pytest

from swingbot.core.planning import plan_manager
from swingbot.core.scanning import execution_embeds
from tests import parity
from tests.planning import parity_session

_SEEN: dict = {}


def _session(monkeypatch) -> dict:
    """One run per process: the tests below read the same payload."""
    if not _SEEN:
        _SEEN.update(parity_session.run_session(monkeypatch))
    return copy.deepcopy(_SEEN)


def _transitions(session: dict) -> dict:
    """tick -> {(role, transition)}; both directions must agree."""
    out = {}
    for tick in session["events"]:
        sides = {side: {(e["plan_id"].split("-")[0][1:].upper(), e["transition"])
                        for e in tick["events"] if e["plan_id"][0] == side} for side in "ls"}
        assert sides["l"] == sides["s"], f"{tick['tick']}: LONG and SHORT differ"
        out[tick["tick"]] = sides["l"]
    return out


def test_the_session_matches_its_golden(monkeypatch):
    payload = _session(monkeypatch)
    if os.environ.get(parity_session.RECORD_ENV):
        parity.write_golden(parity_session.GOLDEN, payload, guards=parity_session.GUARDS)
    parity.assert_golden(parity_session.GOLDEN, payload)


def test_the_script_reaches_every_phase_and_leg(monkeypatch):
    """The golden is worth nothing if the script goes quiet: name what must happen."""
    session = _session(monkeypatch)
    assert {t["phase"] for t in session["events"]} == {
        "premarket", "regular", "afterhours", "pause", "overnight", "closed"}
    assert _transitions(session) == {
        "premarket-1": set(),
        "premarket-2": {("STOP", "closed"), ("LIM", "filled")},
        "premarket-woken": set(),
        "premarket-3": set(),
        "regular-1": {("RUN", "be_moved"), ("PEND", "filled"), ("MKT", "filled"),
                      ("RECL", "gap_reclaim_order"), ("CAP", "cancelled_risk_cap")},
        "regular-2": {("RUN", "tp1_partial"), ("PEND", "near_stop"),
                      ("INV", "cancelled_invalidated")},
        "regular-3": {("RUN", "stop_moved"), ("PEND", "be_moved"), ("RECL", "filled")},
        "regular-4": {("RUN", "closed")},
        "afterhours-1": {("PEND", "closed"), ("LIM", "tp1_partial"), ("HOLD", "be_moved")},
        "afterhours-2": {("BAR", "closed"), ("LIM", "closed")},
        "pause": set(),
        "overnight": set(),
        "next-regular": {("HOLD", "tp1_partial"), ("MKT", "closed"), ("EXP", "cancelled_expired")},
        "closed": set(),
    }


def test_a_dark_phase_demands_no_quotes_and_still_sweeps_notices(monkeypatch):
    session = _session(monkeypatch)
    demand = {row["tick"]: row["demand"] for row in session["demand"]}
    assert demand["pause"] is None and demand["closed"] is None
    assert demand["overnight"]["unpriced"] == ["LDARK", "SDARK"]
    assert {e for row in session["demand"] for e in row["check_errors"]} == set()
    notices = {row["tick"]: row for row in session["notices"]}
    for tick, plans in (("pause", {"lbar", "llim", "sbar", "slim"}),
                        ("closed", {"lmkt", "lexp", "smkt", "sexp"})):
        assert {e["plan_id"].split("-")[0] for e in notices[tick]["swept"]} == plans
        assert {post["channel"] for post in notices[tick]["posts"]} == {"feed", "history"}


def test_two_runs_are_equal(monkeypatch):
    assert parity_session.run_session(monkeypatch) == _session(monkeypatch)


# --- the net has no holes: each kind of change moves the payload -------------------------

def _no_poll_outside_regular(monkeypatch):
    monkeypatch.setitem(parity_session.OVER, "SESSION_MODEL", "rth")


def _looser_near_stop(monkeypatch):
    monkeypatch.setattr(plan_manager, "NEAR_STOP_R", 0.05)


def _reworded_notice(monkeypatch):
    real = execution_embeds.build_instruction_embed

    def reworded(plan, event):
        embed = real(plan, event)
        embed.title = f"{embed.title}."
        return embed
    monkeypatch.setattr(execution_embeds, "build_instruction_embed", reworded)


@pytest.mark.parametrize("change, keys", [
    (_no_poll_outside_regular, {"events", "plans", "demand", "notices", "trades", "balance"}),
    (_looser_near_stop, {"events"}),
    (_reworded_notice, {"notices"}),
])
def test_a_changed_window_rule_or_text_moves_the_payload(monkeypatch, change, keys):
    before = _session(monkeypatch)
    change(monkeypatch)
    after = parity_session.run_session(monkeypatch)
    assert {key for key in before if before[key] != after[key]} == keys
```

- [ ] **Step 2: Run them; they must fail**

```bash
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
```

Expected: `test_the_session_matches_its_golden` fails with `AttributeError: ... has no attribute 'RECORD_ENV'`; the
others pass. If a sensitivity case fails, the harness is blind to that kind of change: fix the harness before
anything is recorded.

- [ ] **Step 3: Add the recorder**

In `tests/planning/parity_session.py`: add `import pytest` between `import pandas as pd` and `import sqlalchemy as sa`, add these
two lines to the end of the module docstring:

```
Record the golden once, before the first removal:
    python -m tests.planning.parity_session --record
```

add directly above `MIRROR = 200.0`:

```python
GOLDEN = Path(__file__).with_name("golden") / "manager_session.json"
RECORD_ENV = "V280_PARITY_RECORD"
#: The switches the golden stands guard for: it can only be recorded while all exist.
GUARDS = ("INTRADAY_MANAGER_V2", "INTRADAY_RTH_ONLY")
```

and append at the end of the file:

```python
def main() -> int:
    if GOLDEN.exists():
        print(f"{GOLDEN.name} exists; nothing recorded (it is frozen)")
        return 0
    os.environ[RECORD_ENV] = "1"
    test = Path(__file__).with_name("test_parity_manager_session.py")
    return int(pytest.main(["-q", "-n", "0", "-p", "no:cacheprovider",
                            f"{test}::test_the_session_matches_its_golden"]))


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Record once, then run against the file**

```bash
python -m tests.planning.parity_session --record
python scripts/dev/testrun.py file tests/planning/test_parity_manager_session.py
python -m tests.planning.parity_session --record
```

Expected: the first command reports `1 passed` and writes the golden; the second reports `0 failed` (about 45 s); the
third prints `manager_session.json exists; nothing recorded (it is frozen)`.

- [ ] **Step 5: Read the golden before trusting it**

```bash
git grep --no-index -nE "https?://|postgres|password|token" -- tests/planning/golden/manager_session.json
git grep --no-index -n "$(date +%Y-%m-%d)" -- tests/planning/golden/manager_session.json
git grep --no-index -cE "FILLED|near_stop|cancelled_expired" -- tests/planning/golden/manager_session.json
```

Expected: no line from the first two (no address, no secret, no wall-clock date) and a count from the third. If the
second finds one, freeze the module that wrote it, delete the uncommitted golden and record again. This is the last
moment that is allowed.

- [ ] **Step 6: Commit**

```bash
git add tests/planning/parity_session.py tests/planning/test_parity_manager_session.py tests/planning/golden/manager_session.json
git -c user.email=caominhgiahuy@gmail.com commit -m "test(v280): freeze the manager session golden before the manager removals (V280-11b)"
```
